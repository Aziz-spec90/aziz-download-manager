"""BitTorrent support, built on libtorrent (the engine behind qBittorrent and Deluge).

A ``TorrentDownload`` behaves like an HTTP ``Download`` as far as the queue and
the window are concerned (status, size, progress, speed, pause/resume), so
torrents and normal downloads live in the same list.
"""

from __future__ import annotations

import shutil
import time
import uuid
from pathlib import Path
from typing import Callable, Optional

from . import VERSION
from .engine import Status

try:  # libtorrent is optional: the app still works without it
    import libtorrent as lt
    LT_ERROR = ""
except Exception as e:  # ImportError, or a missing Visual C++ runtime DLL
    lt = None
    LT_ERROR = str(e) or e.__class__.__name__


def available() -> bool:
    return lt is not None


def is_magnet(text: str) -> bool:
    return text.strip().lower().startswith("magnet:?")


def _hash_str(ih) -> str:
    v1 = ih.v1
    return str(v1) if not v1.is_all_zeros() else str(ih.v2)


def info_hash_of(magnet: str = "", torrent_bytes: bytes | None = None) -> str:
    if torrent_bytes:
        return _hash_str(lt.torrent_info(lt.bdecode(torrent_bytes)).info_hashes())
    return _hash_str(lt.parse_magnet_uri(magnet).info_hashes)


def read_torrent_file(data: bytes) -> dict:
    """Name, total size and file list of a .torrent file. Raises ValueError if invalid."""
    try:
        decoded = lt.bdecode(data)
        if decoded is None:
            raise ValueError
        ti = lt.torrent_info(decoded)
    except Exception as e:
        raise ValueError("This isn't a valid .torrent file") from e
    fs = ti.files()
    return {"name": ti.name(), "size": ti.total_size(), "num_files": fs.num_files(), "files": _real_files(fs)}


def _real_files(fs) -> list[tuple[int, str, int]]:
    """(index, path, size) of each file, skipping the hidden padding files newer torrents contain."""
    return [(i, fs.file_path(i), fs.file_size(i)) for i in range(fs.num_files()) if not (fs.file_flags(i) & lt.file_storage.flag_pad_file)]


def priorities_for(num_files: int, selected: set[int]) -> list[int]:
    """libtorrent priority list: 4 = normal, 0 = skip."""
    return [4 if i in selected else 0 for i in range(num_files)]


class TorrentDownload:
    kind = "torrent"

    def __init__(self, source: str = "", torrent_bytes: bytes | None = None, dest_dir: str | None = None,
                 id: str | None = None):
        self.id = id or uuid.uuid4().hex[:12]
        self.source = source.strip()            # magnet link ("" for .torrent files)
        self.torrent_bytes = torrent_bytes       # contents of the .torrent file, if any
        self.dest_dir = dest_dir
        self.info_hash = ""
        self.filename: Optional[str] = None
        self.size: Optional[int] = None
        self._downloaded = 0
        self.file_priorities: Optional[list[int]] = None
        self.sequential = False
        self.status = Status.PAUSED
        self.status_detail = ""
        self.error = ""
        self.created = time.time()
        self.completed_at: Optional[float] = None
        self.final_path: Optional[str] = None
        self.seeding = False
        self.uploaded = 0

        # fields shared with HTTP downloads, so the UI and queue treat both alike
        self.connections = 0
        self.headers: dict = {}
        self.segments: list = []
        self.probed = True
        self.resumable = True
        self.active_connections = 0
        self.peers = self.seeds = 0
        self.upload_speed = 0.0
        self._speed = 0.0

        self.handle = None
        self.engine: Callable[[], "TorrentEngine"] = lambda: None
        self.resolve_dir: Callable[[str], str] = lambda name: str(Path.home() / "Downloads")
        self.on_finished: Callable[["TorrentDownload"], None] = lambda d: None
        self.seed_ratio = 0.0
        self.max_retries = 0
        self.limiter = None

        if self.source and not self.filename:
            try:
                self.filename = lt.parse_magnet_uri(self.source).name or None
            except Exception:
                pass
        if torrent_bytes:
            self.filename = read_torrent_file(torrent_bytes)["name"]

    # ------------------------------------------------------------------ info
    @property
    def url(self) -> str:
        if self.source:
            return self.source
        if self.handle is not None and self.handle.is_valid():
            try:
                return lt.make_magnet_uri(self.handle)
            except Exception:
                pass
        return f"torrent: {self.display_name}"

    @property
    def display_name(self) -> str:
        return self.filename or "Torrent (getting file info…)"

    @property
    def downloaded(self) -> int:
        return self._downloaded

    @property
    def progress(self) -> Optional[float]:
        if self.status == Status.COMPLETED:
            return 1.0
        if not self.size:
            return None
        return min(1.0, self._downloaded / self.size)

    @property
    def speed(self) -> float:
        return self._speed if self.status == Status.DOWNLOADING else 0.0

    @property
    def eta(self) -> Optional[float]:
        if not self.size or self._speed <= 0:
            return None
        return (self.size - self._downloaded) / self._speed

    @property
    def is_active(self) -> bool:
        return self.status in Status.ACTIVE

    @property
    def has_metadata(self) -> bool:
        return bool(self.handle is not None and self.handle.is_valid() and self.handle.status().has_metadata)

    def sample_speed(self) -> float:
        return self.speed

    # ------------------------------------------------------------ control
    def start(self) -> None:
        if self.status == Status.COMPLETED:
            return
        eng = self.engine()
        self.error = ""
        try:
            eng.ensure_added(self)
        except Exception as e:  # noqa: BLE001
            self.status = Status.ERROR
            self.error = str(e)
            self.on_finished(self)
            return
        self.handle.unset_flags(lt.torrent_flags.auto_managed)
        self.handle.clear_error()
        self.handle.resume()
        self.status = Status.CONNECTING
        self.status_detail = "Connecting to peers"

    def pause(self) -> None:
        if self.handle is not None and self.handle.is_valid():
            self.handle.unset_flags(lt.torrent_flags.auto_managed)
            self.handle.pause()
            self.engine().request_save(self)
        self.seeding = False
        self._speed = 0.0
        if self.status in Status.ACTIVE or self.status in (Status.QUEUED, Status.ERROR):
            self.status = Status.PAUSED
        self.status_detail = ""

    def wait(self, timeout: float | None = None) -> None:
        pass

    def set_sequential(self, on: bool) -> None:
        self.sequential = on
        if self.handle is not None and self.handle.is_valid():
            if on:
                self.handle.set_flags(lt.torrent_flags.sequential_download)
            else:
                self.handle.unset_flags(lt.torrent_flags.sequential_download)

    def files(self) -> tuple[int, list[tuple[int, str, int, int]]]:
        """(num_files, [(index, path, size, priority)]); empty until file info is known."""
        if not self.has_metadata:
            return 0, []
        fs = self.handle.torrent_file().files()
        prios = self.handle.get_file_priorities()
        return fs.num_files(), [(i, p, sz, prios[i]) for i, p, sz in _real_files(fs)]

    def set_file_priorities(self, prios: list[int]) -> None:
        self.file_priorities = list(prios)
        if self.has_metadata:
            self.handle.prioritize_files(self.file_priorities)
            if self.status == Status.COMPLETED and any(self.file_priorities):
                # new files selected after finishing: continue downloading
                self.status = Status.QUEUED
                self.completed_at = None

    # ------------------------------------------------------------ updates
    def _update(self, st) -> None:
        self.peers, self.seeds = st.num_peers, st.num_seeds
        self.active_connections = st.num_peers
        self._speed = float(st.download_payload_rate)
        self.upload_speed = float(st.upload_payload_rate)
        self.uploaded = st.all_time_upload
        if st.has_metadata:
            self.filename = st.name or self.filename
            self.size = st.total_wanted
            self._downloaded = st.total_wanted_done
            if self.dest_dir and self.filename:
                self.final_path = str(Path(st.save_path) / self.filename)
        if st.errc.value():
            self.status = Status.ERROR
            self.error = st.errc.message()
            return
        if self.status in Status.ACTIVE:
            S = lt.torrent_status.states
            if not st.has_metadata:
                self.status, self.status_detail = Status.CONNECTING, "Getting file info from peers"
            elif st.state in (S.checking_files, S.checking_resume_data, S.queued_for_checking):
                self.status, self.status_detail = Status.CONNECTING, "Checking files"
            elif st.state == S.downloading:
                self.status = Status.DOWNLOADING
                n = st.num_peers
                self.status_detail = f"Downloading ({n} peer{'s' if n != 1 else ''})" if n else "Looking for peers"
        if self.seeding:
            ratio = st.all_time_upload / max(1, st.total_done)
            self.status_detail = f"Seeding ↑ ratio {ratio:.2f}"
            if self.seed_ratio and ratio >= self.seed_ratio:
                self.handle.pause()
                self.seeding = False
                self.status_detail = ""

    def _finished(self) -> None:
        if self.status == Status.COMPLETED:
            return
        self.status = Status.COMPLETED
        self.completed_at = time.time()
        self._speed = 0.0
        if self.size is not None:
            self._downloaded = self.size
        if self.seed_ratio > 0:
            self.seeding = True
        else:
            self.handle.pause()
            self.status_detail = ""
        self.engine().request_save(self)
        self.on_finished(self)

    # ------------------------------------------------------------ persist
    def to_dict(self) -> dict:
        status = self.status
        if status in Status.ACTIVE:
            status = Status.QUEUED
        return {
            "kind": "torrent", "id": self.id, "source": self.source, "dest_dir": self.dest_dir,
            "info_hash": self.info_hash, "filename": self.filename, "size": self.size,
            "downloaded": self._downloaded, "file_priorities": self.file_priorities,
            "sequential": self.sequential, "status": status, "error": self.error,
            "created": self.created, "completed_at": self.completed_at, "final_path": self.final_path,
        }

    @classmethod
    def from_dict(cls, d: dict, torrent_bytes: bytes | None) -> "TorrentDownload":
        t = cls(d.get("source", ""), torrent_bytes, d.get("dest_dir"), d.get("id"))
        t.info_hash = d.get("info_hash", "")
        t.filename = d.get("filename") or t.filename
        t.size = d.get("size")
        t._downloaded = d.get("downloaded", 0)
        t.file_priorities = d.get("file_priorities")
        t.sequential = d.get("sequential", False)
        t.status = d.get("status", Status.PAUSED)
        t.error = d.get("error", "")
        t.created = d.get("created", time.time())
        t.completed_at = d.get("completed_at")
        t.final_path = d.get("final_path")
        return t


class TorrentEngine:
    def __init__(self, data_dir: Path, listen_port: int = 6881, extra_settings: dict | None = None):
        if lt is None:
            raise RuntimeError(f"Torrent support is unavailable: {LT_ERROR}")
        self.dir = Path(data_dir) / "torrents"
        self.dir.mkdir(parents=True, exist_ok=True)
        settings = {
            "user_agent": f"AzizDM/{VERSION} libtorrent/{lt.__version__}",
            "listen_interfaces": f"0.0.0.0:{listen_port},[::]:{listen_port}",
            "alert_mask": lt.alert_category.error | lt.alert_category.status | lt.alert_category.storage,
            "enable_dht": True, "enable_lsd": True, "enable_upnp": True, "enable_natpmp": True,
        }
        settings.update(extra_settings or {})
        self.ses = lt.session(settings)
        self.by_handle: dict = {}
        self._pending_saves = 0
        self._last_periodic_save = time.monotonic()

    # ---- limits
    def set_limits(self, down_bps: int, up_bps: int) -> None:
        self.ses.apply_settings({"download_rate_limit": int(down_bps), "upload_rate_limit": int(up_bps)})

    # ---- torrents
    def resume_file(self, td: TorrentDownload) -> Path:
        return self.dir / f"{td.id}.resume"

    def torrent_file(self, td_id: str) -> Path:
        return self.dir / f"{td_id}.torrent"

    def ensure_added(self, td: TorrentDownload) -> None:
        if td.handle is not None and td.handle.is_valid():
            return
        rf = self.resume_file(td)
        atp = None
        if rf.exists():
            try:
                atp = lt.read_resume_data(rf.read_bytes())
            except Exception:
                atp = None
        if atp is None:
            if td.torrent_bytes:
                atp = lt.add_torrent_params()
                atp.ti = lt.torrent_info(lt.bdecode(td.torrent_bytes))
            elif td.source:
                atp = lt.parse_magnet_uri(td.source)
            else:
                raise RuntimeError("The torrent's file info is missing. Add it again.")
            if td.file_priorities:
                atp.file_priorities = td.file_priorities
        if not td.dest_dir:
            td.dest_dir = td.resolve_dir(td.filename or "")
        Path(td.dest_dir).mkdir(parents=True, exist_ok=True)
        atp.save_path = td.dest_dir
        flags = (atp.flags & ~lt.torrent_flags.auto_managed) | lt.torrent_flags.paused
        if td.sequential:
            flags |= lt.torrent_flags.sequential_download
        atp.flags = flags
        try:
            td.handle = self.ses.add_torrent(atp)
        except RuntimeError as e:
            raise RuntimeError("This torrent is already in your list") from e
        td.info_hash = _hash_str(td.handle.info_hashes())
        self.by_handle[td.handle] = td

    def request_save(self, td: TorrentDownload) -> None:
        h = td.handle
        if h is not None and h.is_valid():
            h.save_resume_data(lt.save_resume_flags_t.save_info_dict)
            self._pending_saves += 1

    def remove(self, td: TorrentDownload, delete_files: bool) -> None:
        h = td.handle
        if h is not None and h.is_valid():
            self.by_handle.pop(h, None)
            self.ses.remove_torrent(h, lt.session.delete_files if delete_files else 0)
            td.handle = None
        elif delete_files and td.final_path:
            p = Path(td.final_path)
            try:
                if p.is_dir():
                    shutil.rmtree(p)
                elif p.exists():
                    p.unlink()
            except OSError:
                pass
        for f in (self.resume_file(td), self.torrent_file(td.id)):
            try:
                f.unlink(missing_ok=True)
            except OSError:
                pass

    def poll(self) -> None:
        for a in self.ses.pop_alerts():
            self._handle_alert(a)
        for h, td in list(self.by_handle.items()):
            if h.is_valid():
                td._update(h.status())
        if time.monotonic() - self._last_periodic_save > 60:
            self._last_periodic_save = time.monotonic()
            for h, td in list(self.by_handle.items()):
                if h.is_valid() and h.need_save_resume_data():
                    self.request_save(td)

    def _handle_alert(self, a) -> None:
        td = self.by_handle.get(getattr(a, "handle", None)) if hasattr(a, "handle") else None
        if isinstance(a, lt.save_resume_data_alert):
            self._pending_saves = max(0, self._pending_saves - 1)
            if td:
                try:
                    self.resume_file(td).write_bytes(lt.write_resume_data_buf(a.params))
                except OSError:
                    pass
        elif isinstance(a, lt.save_resume_data_failed_alert):
            self._pending_saves = max(0, self._pending_saves - 1)
        elif isinstance(a, lt.torrent_finished_alert) and td:
            td._update(a.handle.status())
            td._finished()
        elif isinstance(a, lt.metadata_received_alert) and td:
            self.request_save(td)  # keep the file info so restarts don't need peers again
        elif isinstance(a, (lt.torrent_error_alert, lt.file_error_alert)) and td:
            td.status = Status.ERROR
            td.error = a.message()
            td.on_finished(td)

    def shutdown(self, timeout: float = 5.0) -> None:
        self.ses.pause()
        for h, td in list(self.by_handle.items()):
            if h.is_valid() and h.status().has_metadata:
                self.request_save(td)
        end = time.monotonic() + timeout
        while self._pending_saves > 0 and time.monotonic() < end:
            self.ses.wait_for_alert(200)
            for a in self.ses.pop_alerts():
                self._handle_alert(a)
