"""Download queue, settings and persistence."""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from . import filetype
from . import media
from . import torrent as tor
from .engine import PART_SUFFIX, Download, RateLimiter, Status
from .utils import app_data_dir, category_for, default_download_dir, sanitize_filename, unique_path

DEFAULT_SETTINGS = {
    "download_dir": str(default_download_dir()),
    "use_categories": True,          # Video/, Music/, Compressed/ ... sub-folders
    "max_concurrent": 3,             # downloads running at the same time
    "connections": 8,                # connections per download
    "speed_limit_kbps": 0,           # 0 = unlimited
    "max_retries": 5,
    "clipboard_monitor": True,
    "browser_port": 6801,
    "ask_browser_downloads": True,   # show the Add dialog for browser downloads
    "minimize_to_tray": True,
    "notify_on_complete": True,
    "schedule_enabled": False,       # start the queue at a set time
    "schedule_time": "02:00",
    "theme": "dark",
    "torrent_port": 6881,            # incoming peer connections
    "seed_ratio": 0.0,               # keep uploading after finishing until this ratio (0 = stop)
    "upload_limit_kbps": 0,          # torrent upload limit, 0 = unlimited
    "video_quality": "1080",         # default for YouTube and other video sites
    "auto_update_video_support": True,
}


class DownloadManager:
    def __init__(self, data_dir: Optional[Path] = None):
        self.data_dir = Path(data_dir or app_data_dir())
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.state_file = self.data_dir / "downloads.json"
        self.settings_file = self.data_dir / "settings.json"
        self._lock = threading.RLock()
        self._save_lock = threading.Lock()
        self.downloads: dict[str, Download] = {}
        self.settings = dict(DEFAULT_SETTINGS)
        self.limiter = RateLimiter()
        self.on_completed: Callable[[Download], None] = lambda d: None
        self.on_failed: Callable[[Download], None] = lambda d: None
        self._dirty = False
        self._last_scheduled_day = None
        self._torrent_engine: Optional["tor.TorrentEngine"] = None
        self.torrent_settings_override: dict = {}  # used by tests
        self.load()

    # ------------------------------------------------------------ settings
    def update_settings(self, **changes) -> None:
        with self._lock:
            self.settings.update(changes)
            self._apply_settings()
        self._write_json(self.settings_file, self.settings)
        self.schedule()

    def _apply_settings(self) -> None:
        self.limiter.set_rate(int(self.settings["speed_limit_kbps"]) * 1024)
        for d in self.downloads.values():
            d.max_retries = int(self.settings["max_retries"])
            if isinstance(d, tor.TorrentDownload):
                d.seed_ratio = float(self.settings["seed_ratio"])
        if self._torrent_engine:
            self._torrent_engine.set_limits(int(self.settings["speed_limit_kbps"]) * 1024,
                                            int(self.settings["upload_limit_kbps"]) * 1024)

    # ------------------------------------------------------------ torrents
    def torrent_engine(self) -> "tor.TorrentEngine":
        """Started on first use, so no ports are opened until you add a torrent."""
        if self._torrent_engine is None:
            self._torrent_engine = tor.TorrentEngine(self.data_dir, int(self.settings["torrent_port"]),
                                                     self.torrent_settings_override)
            self._apply_settings()
        return self._torrent_engine

    def resolve_torrent_dir(self, name: str) -> str:
        base = Path(self.settings["download_dir"])
        return str(base / "Torrents") if self.settings["use_categories"] else str(base)

    def find_torrent(self, info_hash: str) -> Optional["tor.TorrentDownload"]:
        for d in self.list():
            if isinstance(d, tor.TorrentDownload) and d.info_hash == info_hash:
                return d
        return None

    def add_torrent(self, magnet: str = "", torrent_bytes: bytes | None = None, dest_dir: str | None = None,
                    file_priorities: list[int] | None = None, sequential: bool = False,
                    start: bool = True) -> "tor.TorrentDownload":
        if not tor.available():
            raise RuntimeError(f"Torrent support is unavailable: {tor.LT_ERROR}")
        ih = tor.info_hash_of(magnet, torrent_bytes)
        if self.find_torrent(ih):
            raise ValueError("This torrent is already in your list.")
        t = tor.TorrentDownload(magnet, torrent_bytes, dest_dir)
        t.info_hash = ih
        t.file_priorities = file_priorities
        t.sequential = sequential
        if torrent_bytes:
            self.torrent_engine().torrent_file(t.id).write_bytes(torrent_bytes)
        self._wire(t)
        with self._lock:
            self.downloads[t.id] = t
            t.status = Status.QUEUED if start else Status.PAUSED
        self.save()
        self.schedule()
        return t

    def poll(self) -> None:
        """Called by the UI about twice a second."""
        if self._torrent_engine:
            self._torrent_engine.poll()

    def resolve_dir(self, filename: str) -> str:
        base = Path(self.settings["download_dir"])
        if self.settings["use_categories"]:
            base = base / category_for(filename)
        return str(base)

    # ------------------------------------------------------------ downloads
    def _wire(self, d) -> None:
        if isinstance(d, media.MediaDownload):
            d.resolve_dir = lambda name, _d=d: self.resolve_media_dir(_d)
            d.on_finished = self._on_finished
            d.on_playlist = self._expand_playlist
            d.speed_limit = lambda: int(self.settings["speed_limit_kbps"]) * 1024
            return
        if isinstance(d, tor.TorrentDownload):
            d.engine = self.torrent_engine
            d.resolve_dir = self.resolve_torrent_dir
            d.on_finished = self._on_finished
            d.seed_ratio = float(self.settings["seed_ratio"])
            return
        d.limiter = self.limiter
        d.max_retries = int(self.settings["max_retries"])
        d.resolve_dir = self.resolve_dir
        d.on_finished = self._on_finished
        d.on_progress_save = lambda _d: self.mark_dirty()

    # ------------------------------------------------------------ video sites
    def resolve_media_dir(self, d) -> str:
        base = Path(self.settings["download_dir"])
        if not self.settings["use_categories"]:
            return str(base)
        return str(media.default_media_dir(base, d.quality))

    def add_media(self, url: str, quality: str | None = None, dest_dir: str | None = None,
                  headers: dict | None = None, playlist: bool = False, start: bool = True,
                  title: str = "", replace_id: str | None = None) -> "media.MediaDownload":
        d = media.MediaDownload(url, quality or self.settings["video_quality"], dest_dir, headers, playlist,
                                id=replace_id, title=title)
        self._wire(d)
        with self._lock:
            if replace_id and replace_id in self.downloads:
                self.downloads = {k: (d if k == replace_id else v) for k, v in self.downloads.items()}
            else:
                self.downloads[d.id] = d
            d.status = Status.QUEUED if start else Status.PAUSED
        self.save()
        self.schedule()
        return d

    def _expand_playlist(self, d, entries: list[dict]) -> None:
        """A playlist download becomes one download per video, in the same place in the list."""
        with self._lock:
            items = list(self.downloads.items())
            idx = next((i for i, (k, _) in enumerate(items) if k == d.id), len(items))
            new = []
            for e in entries:
                m = media.MediaDownload(e["url"], d.quality, d.dest_dir, d.headers, False, title=e.get("title", ""))
                self._wire(m)
                m.status = Status.QUEUED
                new.append((m.id, m))
            items = items[:idx] + new + items[idx + 1:]
            self.downloads = dict(items)
        self.mark_dirty()

    def change_address(self, id: str, url: str) -> None:
        d = self.get(id)
        if d and hasattr(d, "change_address") and not d.is_active:
            d.change_address(url)
            d.error = ""
            self.mark_dirty()

    def add(self, url: str, filename: str | None = None, dest_dir: str | None = None,
            connections: int | None = None, headers: dict | None = None, start: bool = True,
            quality: str | None = None) -> Download:
        if media.is_video_site(url.strip()):
            return self.add_media(url, quality, dest_dir, headers, playlist=False, start=start)
        if filename:
            filename = sanitize_filename(filename.strip())  # names from the browser or typed by hand
        d = Download(url.strip(), filename or None, dest_dir or None,
                     connections or int(self.settings["connections"]), headers)
        d.media_quality = quality
        self._wire(d)
        with self._lock:
            self.downloads[d.id] = d
            d.status = Status.QUEUED if start else Status.PAUSED
        self.save()
        self.schedule()
        return d

    def get(self, id: str) -> Optional[Download]:
        return self.downloads.get(id)

    def list(self) -> list[Download]:
        with self._lock:
            return list(self.downloads.values())

    def find_by_url(self, url: str) -> Optional[Download]:
        for d in self.list():
            if d.url == url and d.status != Status.COMPLETED:
                return d
        return None

    def resume(self, id: str) -> None:
        d = self.get(id)
        if d and d.status in (Status.PAUSED, Status.ERROR):
            d.status = Status.QUEUED
            d.error = ""
            self.schedule()

    def start_now(self, id: str) -> None:
        """Start immediately, even if the queue is full."""
        d = self.get(id)
        if d and d.status in (Status.PAUSED, Status.ERROR, Status.QUEUED):
            d.start()

    def pause(self, id: str) -> None:
        d = self.get(id)
        if d:
            d.pause()
            self.mark_dirty()

    def pause_all(self) -> None:
        for d in self.list():
            if d.status in Status.ACTIVE or d.status == Status.QUEUED:
                d.pause()
        self.mark_dirty()

    def resume_all(self) -> None:
        for d in self.list():
            if d.status in (Status.PAUSED, Status.ERROR):
                d.status = Status.QUEUED
                d.error = ""
        self.schedule()

    def redownload(self, id: str) -> Optional[Download]:
        d = self.get(id)
        if not d or isinstance(d, tor.TorrentDownload):
            return None
        if isinstance(d, media.MediaDownload):
            return self.add_media(d.url, d.quality, None, d.headers)
        return self.add(d.source_url, None, None, d.connections, d.headers)

    def remove(self, id: str, delete_file: bool = False) -> None:
        d = self.get(id)
        if not d:
            return
        d.pause()
        d.wait(5)
        with self._lock:
            self.downloads.pop(id, None)
        if isinstance(d, media.MediaDownload):
            if d.status != Status.COMPLETED:
                for f in d.leftover_files():
                    try:
                        f.unlink()
                    except OSError:
                        pass
            elif delete_file and d.final_path and Path(d.final_path).exists():
                try:
                    Path(d.final_path).unlink()
                except OSError:
                    pass
            self.save()
            self.schedule()
            return
        if isinstance(d, tor.TorrentDownload):
            unfinished = d.status != Status.COMPLETED
            if d.handle is not None or delete_file or unfinished:
                self.torrent_engine().remove(d, delete_files=delete_file or unfinished)
            self.save()
            self.schedule()
            return
        if d.final_path:
            part = Path(d.final_path + PART_SUFFIX)
            try:
                if part.exists():
                    part.unlink()  # unfinished temp data is always cleaned up
                if delete_file and d.status == Status.COMPLETED and Path(d.final_path).exists():
                    Path(d.final_path).unlink()
            except OSError:
                pass
        self.save()
        self.schedule()

    # ------------------------------------------------------------ repair
    def files_missing_type(self) -> list[tuple[Download, str]]:
        """Finished downloads saved without an extension, with the type found from their contents."""
        out = []
        for d in self.list():
            if getattr(d, "kind", "http") != "http" or d.status != Status.COMPLETED or not d.final_path:
                continue
            p = Path(d.final_path)
            if p.is_file() and not filetype.has_real_ext(p.name):
                ext = filetype.sniff_file(p)
                if ext:
                    out.append((d, ext))
        return out

    def fix_file_type(self, d: Download, ext: str) -> Optional[Path]:
        p = Path(d.final_path)
        target = unique_path(p.with_name(f"{p.name}.{ext}"))
        try:
            p.rename(target)
        except OSError:
            return None
        d.final_path = str(target)
        d.filename = target.name
        self.save()
        return target

    def clear_completed(self) -> None:
        with self._lock:
            for id in [i for i, d in self.downloads.items() if d.status == Status.COMPLETED]:
                self.downloads.pop(id)
        self.save()

    def move(self, id: str, offset: int) -> None:
        """Move a download up (-1) or down (+1) in the queue."""
        with self._lock:
            ids = list(self.downloads)
            if id not in ids:
                return
            i = ids.index(id)
            j = max(0, min(len(ids) - 1, i + offset))
            ids.insert(j, ids.pop(i))
            self.downloads = {k: self.downloads[k] for k in ids}
        self.mark_dirty()

    # ------------------------------------------------------------ queue
    def active_count(self) -> int:
        return sum(1 for d in self.list() if d.status in Status.ACTIVE)

    def schedule(self) -> None:
        with self._lock:
            free = int(self.settings["max_concurrent"]) - self.active_count()
            for d in self.downloads.values():
                if free <= 0:
                    break
                if d.status == Status.QUEUED:
                    d.start()
                    free -= 1

    def tick(self) -> None:
        """Called about once a second by the UI: scheduler + autosave."""
        if self.settings.get("schedule_enabled"):
            now = time.localtime()
            hhmm = time.strftime("%H:%M", now)
            if hhmm == self.settings.get("schedule_time") and self._last_scheduled_day != now.tm_yday:
                self._last_scheduled_day = now.tm_yday
                self.resume_all()
        if self._dirty:
            self.save()

    def _on_finished(self, d: Download) -> None:
        self.mark_dirty()
        nm = getattr(d, "needs_media", None)
        if nm is not None and d.status == Status.ERROR and media.available():
            # a web page or a streaming playlist: let the video engine find and save the video
            d.needs_media = None
            self.add_media(d.source_url, getattr(d, "media_quality", None),
                           d.dest_dir if d.dest_dir and Path(d.dest_dir).exists() else None,
                           d.headers, start=True, title=nm.title, replace_id=d.id)
            return
        if d.status == Status.COMPLETED:
            self.on_completed(d)
        elif d.status == Status.ERROR:
            self.on_failed(d)
        self.schedule()

    def total_speed(self) -> float:
        return sum(d.speed for d in self.list())

    # ------------------------------------------------------------ persist
    def mark_dirty(self) -> None:
        self._dirty = True

    def save(self) -> None:
        self._dirty = False
        with self._lock:
            data = [d.to_dict() for d in self.downloads.values()]
        self._write_json(self.state_file, data)

    def _write_json(self, path: Path, data) -> None:
        with self._save_lock:
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, path)

    def load(self) -> None:
        try:
            self.settings.update(json.loads(self.settings_file.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
        self._apply_settings()
        try:
            items = json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            items = []
        for item in items:
            try:
                if item.get("kind") == "media":
                    d = media.MediaDownload.from_dict(item)
                elif item.get("kind") == "torrent":
                    if not tor.available():
                        continue
                    tf = self.data_dir / "torrents" / f"{item['id']}.torrent"
                    d = tor.TorrentDownload.from_dict(item, tf.read_bytes() if tf.exists() else None)
                else:
                    d = Download.from_dict(item)
            except (KeyError, TypeError, ValueError):
                continue
            self._wire(d)
            self.downloads[d.id] = d

    def shutdown(self) -> None:
        running = [d for d in self.list() if d.is_active]
        for d in running:
            if not isinstance(d, tor.TorrentDownload):
                d._stop.set()
        for d in running:
            d.wait(3)
            if d.status != Status.COMPLETED:
                d.status = Status.QUEUED
        if self._torrent_engine:
            self._torrent_engine.shutdown()
        # downloads that were running come back as queued next launch
        with self._lock:
            data = [d.to_dict() for d in self.downloads.values()]
        self._write_json(self.state_file, data)
