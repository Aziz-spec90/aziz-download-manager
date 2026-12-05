"""Video-site downloads (YouTube and ~1,800 other sites), built on yt-dlp.

Also handles links the normal engine can't save directly: web pages with an
embedded video, and HLS/DASH streaming playlists (including encrypted HLS).

Bundled helpers (in the installed app's ``tools`` folder):
  * ffmpeg.exe — joins YouTube's separate video and audio for HD, converts to MP3
  * deno.exe   — the JavaScript runtime YouTube's player challenges now require
yt-dlp itself can be updated without reinstalling Aziz (see ``updater``).
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Callable, Optional

from .engine import Status
from .utils import app_data_dir

QUALITIES = [
    ("best", "Best available (up to 4K)"),
    ("1080", "1080p Full HD"),
    ("720", "720p HD"),
    ("480", "480p"),
    ("360", "360p (smallest)"),
    ("mp3", "Audio only — MP3"),
    ("m4a", "Audio only — M4A"),
]
QUALITY_NAMES = dict(QUALITIES)

# quick, import-free check used for the clipboard watcher
POPULAR_SITES = re.compile(
    r"^https?://(?:[\w-]+\.)*(?:youtube\.com/(?:watch|shorts|live|playlist|embed)|youtu\.be/|"
    r"facebook\.com/.+/videos?/|facebook\.com/(?:watch|reel)|fb\.watch/|instagram\.com/(?:p|reel|reels|tv)/|"
    r"tiktok\.com/|vimeo\.com/\d|dailymotion\.com/video/|twitter\.com/.+/status/|x\.com/.+/status/|"
    r"soundcloud\.com/[^/]+/[^/]+|twitch\.tv/videos/|bilibili\.com/video/|reddit\.com/r/.+/comments/)",
    re.I)


# ------------------------------------------------------------------ yt-dlp loading / tools
def _ensure_updated_ytdlp_on_path() -> None:
    """Prefer a newer yt-dlp downloaded by the updater over the bundled one."""
    from . import updater
    p = updater.active_dir()
    if p and str(p) not in sys.path:
        sys.path.insert(0, str(p))


_ytdlp = None
_ytdlp_error = ""


def ytdlp():
    """Import yt-dlp lazily (it's big) and return the module, or None if unavailable."""
    global _ytdlp, _ytdlp_error
    if _ytdlp is None and not _ytdlp_error:
        try:
            _ensure_updated_ytdlp_on_path()
            import yt_dlp  # noqa: F401
            _ytdlp = yt_dlp
        except Exception as e:  # noqa: BLE001
            _ytdlp_error = str(e) or e.__class__.__name__
    return _ytdlp


def available() -> bool:
    return ytdlp() is not None


def ytdlp_version() -> str:
    y = ytdlp()
    return y.version.__version__ if y else ""


def _tools_dirs() -> list[Path]:
    dirs = []
    exe_dir = Path(sys.executable).resolve().parent
    dirs += [exe_dir / "tools", exe_dir]
    root = Path(__file__).resolve().parent.parent
    dirs += [root / "tools", root.parent / "tools"]
    return dirs


def find_tool(name: str) -> Optional[str]:
    exe = name + (".exe" if os.name == "nt" else "")
    for d in _tools_dirs():
        if (d / exe).is_file():
            return str(d / exe)
    found = shutil.which(name)
    if found:
        return found
    if name == "deno":
        try:
            import deno
            return deno.find_deno_bin()
        except Exception:
            return None
    if name == "ffmpeg":
        try:
            import imageio_ffmpeg
            return imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            return None
    return None


_extractors = None


def is_video_site(url: str) -> bool:
    """True if a site-specific yt-dlp extractor handles this link (YouTube, Facebook, …)."""
    global _extractors
    if not url.lower().startswith(("http://", "https://")):
        return False
    if POPULAR_SITES.match(url):
        return True
    y = ytdlp()
    if not y:
        return False
    if _extractors is None:
        from yt_dlp.extractor import gen_extractor_classes
        _extractors = [ie for ie in gen_extractor_classes() if ie.ie_key() not in ("Generic",)]
    for ie in _extractors:
        try:
            if ie.suitable(url):
                return True
        except Exception:
            continue
    return False


def is_playlist_url(url: str) -> bool:
    return bool(re.search(r"[?&]list=|/playlist|/sets/|/channel/|/@[^/]+/?(videos)?$", url))


# ------------------------------------------------------------------ friendly errors
_ANSI = re.compile(r"\x1b\[[0-9;]*m")


def friendly_error(msg: str, page_title: str = "") -> str:
    m = _ANSI.sub("", msg or "").replace("ERROR: ", "").strip()
    low = m.lower()
    if "unsupported url" in low or "no video formats found" in low or "no media found" in low:
        extra = f" (“{page_title}”)" if page_title else ""
        hint = (" The page looks like a sign-in page: start the download from your browser while signed in."
                if re.search(r"sign ?in|log ?in|login", (page_title or "") + low) else "")
        return f"No video or downloadable file was found on this page{extra}.{hint}"
    if "sign in to confirm" in low and "bot" in low:
        return ("YouTube is asking to confirm you're not a robot. Wait a while and try again. If it keeps happening, "
                "use Help → Update video-site support.")
    if "private video" in low:
        return "This video is private."
    if "members-only" in low or "join this channel" in low:
        return "This video is for channel members only."
    if "confirm your age" in low or "age-restricted" in low or "inappropriate for some users" in low:
        return "This video is age-restricted. YouTube needs you to be signed in to watch it."
    if "drm" in low:
        return "This video is DRM-protected (like Netflix), so it can't be downloaded."
    if "video unavailable" in low or "this video has been removed" in low or "not available" in low:
        return "This video is unavailable (removed, blocked in your country, or the link is wrong)."
    if "premieres in" in low or "live event will begin" in low:
        return "This video hasn't started yet (it's a scheduled premiere or live stream)."
    if "http error 403" in low:
        return ("The site refused the download (HTTP 403). Try again; if it keeps failing, use "
                "Help → Update video-site support.")
    if "http error 429" in low or "too many requests" in low:
        return "The site says there have been too many requests. Wait a while and try again."
    if "ffmpeg" in low and ("not found" in low or "not installed" in low):
        return "The video converter (ffmpeg) is missing. Reinstall Aziz to restore it."
    if "unable to download webpage" in low or "getaddrinfo" in low or "timed out" in low or "connection" in low:
        return "Couldn't reach the website. Check your internet connection, then resume."
    if "no space left" in low or "errno 28" in low:
        return "Not enough free disk space. Free up some space, then resume."
    return m.splitlines()[0][:300] if m else "The video couldn't be downloaded."


class _Cancelled(Exception):
    pass


def _cancel_error():
    """yt-dlp's own 'cancelled' exception: it stops cleanly instead of being treated as a failed fragment."""
    y = ytdlp()
    try:
        return y.utils.DownloadCancelled("Paused")
    except Exception:
        return _Cancelled()


class _Log:
    def __init__(self, owner: "MediaDownload"):
        self.owner = owner

    def debug(self, msg):
        if msg.startswith("[download] Destination:") or "Merging formats into" in msg:
            path = msg.split(":", 1)[1].strip() if "Destination" in msg else msg.split("into", 1)[1].strip().strip('"')
            self.owner._temp_files.add(path)

    def info(self, msg):
        pass

    def warning(self, msg):
        self.owner.warnings.append(_ANSI.sub("", msg))

    def error(self, msg):
        self.owner.last_error = _ANSI.sub("", msg)


class MediaDownload:
    kind = "media"

    def __init__(self, url: str, quality: str = "1080", dest_dir: str | None = None, headers: dict | None = None,
                 playlist: bool = False, id: str | None = None, title: str = ""):
        self.id = id or uuid.uuid4().hex[:12]
        self.url = url.strip()
        self.source_url = self.url
        self.quality = quality if quality in QUALITY_NAMES else "1080"
        self.dest_dir = dest_dir
        self.headers = dict(headers or {})
        self.playlist = playlist
        self.filename: Optional[str] = title or None
        self.page_title = title
        self.size: Optional[int] = None
        self._downloaded = 0
        self.status = Status.PAUSED
        self.status_detail = ""
        self.error = ""
        self.notice = ""
        self.created = time.time()
        self.completed_at: Optional[float] = None
        self.final_path: Optional[str] = None
        self.connections = 0
        self.segments: list = []
        self.probed = True
        self.resumable = True
        self.active_connections = 0
        self.warnings: list[str] = []
        self.last_error = ""
        self._temp_files: set[str] = set()
        self._speed = 0.0
        self._eta: Optional[float] = None
        self._part_index = 0
        self._parts_total = 1
        self._done_parts_bytes = 0
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

        # set by the manager
        self.resolve_dir: Callable[[str], str] = lambda name: str(Path.home() / "Downloads")
        self.on_finished: Callable[["MediaDownload"], None] = lambda d: None
        self.on_playlist: Callable[["MediaDownload", list[dict]], None] = lambda d, entries: None
        self.speed_limit: Callable[[], int] = lambda: 0
        self.limiter = None
        self.max_retries = 10

    # ------------------------------------------------------------------ info
    @property
    def display_name(self) -> str:
        if self.filename or self.page_title:
            return self.filename or self.page_title
        m = re.match(r"https?://(?:www\.|m\.)?([^/]+)", self.url)
        site = (m.group(1) if m else "web").replace("youtu.be", "youtube.com")
        return f"{site} video (waiting to start)" if self.status != Status.ERROR else f"{site} video"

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
        return self._eta

    @property
    def is_active(self) -> bool:
        return self.status in Status.ACTIVE

    def sample_speed(self) -> float:
        return self.speed

    # ------------------------------------------------------------------ control
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        if self.status == Status.COMPLETED:
            return
        self._stop.clear()
        self.error = ""
        self.last_error = ""
        self.status = Status.CONNECTING
        self.status_detail = "Getting video info"
        self._thread = threading.Thread(target=self._run, name=f"media-{self.id}", daemon=True)
        self._thread.start()

    def pause(self) -> None:
        self._stop.set()
        if self.status in (Status.QUEUED, Status.ERROR):
            self.status = Status.PAUSED

    def wait(self, timeout: float | None = None) -> None:
        if self._thread:
            self._thread.join(timeout)

    def change_address(self, url: str) -> None:
        self.url = self.source_url = url.strip()

    def leftover_files(self) -> list[Path]:
        out = []
        for f in list(self._temp_files):
            for cand in (f, f + ".part", f + ".ytdl", f + ".part-Frag1"):
                p = Path(cand)
                if p.exists() and str(p) != self.final_path:
                    out.append(p)
            parent = Path(f).parent
            if parent.exists():
                out += [p for p in parent.glob(Path(f).name + ".part-Frag*")]
        return out

    def _clear_stale_fragments(self) -> None:
        """Pieces of a stream that were cut off by a pause can't be continued; fetch them again."""
        for f in list(self._temp_files):
            parent = Path(f).parent
            if parent.exists():
                for p in parent.glob(Path(f).name + ".part-Frag*"):
                    try:
                        p.unlink()
                    except OSError:
                        pass

    # ------------------------------------------------------------------ yt-dlp options
    def _format_options(self) -> dict:
        q = self.quality
        prefer_compatible = ["res", "fps", "vcodec:h264", "acodec:aac"]  # plays in Windows' own player
        if q == "mp3":
            return {"format": "ba/b", "postprocessors": [
                {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"},
                {"key": "FFmpegMetadata"}]}
        if q == "m4a":
            return {"format": "ba[ext=m4a]/ba/b", "postprocessors": [
                {"key": "FFmpegExtractAudio", "preferredcodec": "m4a"}, {"key": "FFmpegMetadata"}]}
        if q == "best":
            return {"format": "bv*+ba/b", "format_sort": prefer_compatible, "merge_output_format": "mp4"}
        h = int(q)
        return {"format": f"bv*[height<={h}]+ba/b[height<={h}]/b", "format_sort": prefer_compatible,
                "merge_output_format": "mp4"}

    def _options(self, out_dir: str) -> dict:
        opts = {
            "paths": {"home": out_dir},
            "outtmpl": {"default": "%(title).150B.%(ext)s", "pl_video": "%(title).150B.%(ext)s"},
            "windowsfilenames": True,
            "restrictfilenames": False,
            "noplaylist": not self.playlist,
            "continuedl": True,
            "overwrites": False,
            "retries": self.max_retries,
            "fragment_retries": self.max_retries,
            "extractor_retries": 3,
            "concurrent_fragment_downloads": 4,
            # never stitch a video together with missing pieces: fail (and resume later) instead
            "skip_unavailable_fragments": False,
            "socket_timeout": 20,
            "quiet": True,
            "noprogress": True,
            "no_color": True,
            "logger": _Log(self),
            "progress_hooks": [self._hook],
            "postprocessor_hooks": [self._pp_hook],
            "http_headers": {k: v for k, v in self.headers.items() if k.lower() != "cookie"},
            "remote_components": ["ejs:github"],  # newer YouTube solver scripts if the bundled ones are outdated
        }
        if self.headers.get("Cookie"):
            opts["http_headers"]["Cookie"] = self.headers["Cookie"]
        ffmpeg = find_tool("ffmpeg")
        if ffmpeg:
            opts["ffmpeg_location"] = ffmpeg
        deno = find_tool("deno")
        if deno:
            opts["js_runtimes"] = {"deno": {"path": deno}}
        limit = self.speed_limit()
        if limit:
            opts["ratelimit"] = limit
        opts.update(self._format_options())
        if not ffmpeg and self.quality not in ("mp3", "m4a"):
            opts["format"] = "b"  # without ffmpeg only single-file formats can be saved
            opts.pop("merge_output_format", None)
        return opts

    # ------------------------------------------------------------------ hooks
    def _hook(self, d: dict) -> None:
        if self._stop.is_set():
            raise _cancel_error()
        st = d.get("status")
        info = d.get("info_dict") or {}
        if d.get("tmpfilename"):
            self._temp_files.add(d["filename"])
        if st == "downloading":
            self.status = Status.DOWNLOADING
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            done = d.get("downloaded_bytes") or 0
            fmts = info.get("requested_formats") or []
            self._parts_total = max(1, len(fmts))
            if fmts:
                # overall size = sum of all parts (video + audio)
                sizes = [f.get("filesize") or f.get("filesize_approx") or 0 for f in fmts]
                if all(sizes):
                    self.size = int(sum(sizes))
                fid = info.get("format_id", "")
                idx = next((i for i, f in enumerate(fmts) if f.get("format_id") == fid), self._part_index)
                self._part_index = idx
                before = int(sum(sizes[:idx])) if all(sizes) else 0
                self._downloaded = before + done
                what = "video" if (fmts[idx].get("vcodec") or "none") != "none" else "audio"
                self.status_detail = f"Downloading {what} ({idx + 1}/{len(fmts)})"
            else:
                if total:
                    self.size = int(total)
                self._downloaded = done
                frag = d.get("fragment_index"), d.get("fragment_count")
                self.status_detail = (f"Downloading (part {frag[0]}/{frag[1]})" if all(frag) else "Downloading")
            self._speed = float(d.get("speed") or 0)
            self._eta = d.get("eta")
        elif st == "finished":
            self._speed = 0.0

    def _pp_hook(self, d: dict) -> None:
        if self._stop.is_set():
            raise _cancel_error()
        if d.get("status") == "started":
            name = d.get("postprocessor", "")
            self.status = Status.DOWNLOADING
            self._speed = 0.0
            self._eta = None
            self.status_detail = {"Merger": "Joining video and audio", "ExtractAudio": "Converting audio",
                                  "FFmpegExtractAudio": "Converting audio"}.get(name, "Finishing")
        elif d.get("status") == "finished":
            fp = (d.get("info_dict") or {}).get("filepath")
            if fp:
                self.final_path = fp

    # ------------------------------------------------------------------ run
    def _run(self) -> None:
        y = ytdlp()
        try:
            if y is None:
                raise RuntimeError(f"Video-site support is missing ({_ytdlp_error}). Reinstall Aziz.")
            out_dir = self.dest_dir or self.resolve_dir(self.filename or "video.mp4")
            self.dest_dir = out_dir
            try:
                Path(out_dir).mkdir(parents=True, exist_ok=True)
            except OSError:
                raise RuntimeError(f"Can't save to the folder {out_dir}. Choose another folder in Settings.")
            self._clear_stale_fragments()
            opts = self._options(out_dir)
            with y.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(self.url, download=False, process=False)
                if self._stop.is_set():
                    raise _Cancelled()
                if not info:
                    raise RuntimeError("No video or downloadable file was found on this page.")
                if info.get("_type") in ("playlist", "multi_video"):
                    entries = [e for e in (info.get("entries") or []) if e]
                    if not entries:
                        raise RuntimeError("No video or downloadable file was found on this page.")
                    linked = all(e.get("url") or e.get("webpage_url") for e in entries)
                    if linked and self.playlist and len(entries) > 1:
                        # a real playlist: one download per video, so each can be paused or retried
                        items = [{"url": e.get("webpage_url") or e.get("url"), "title": e.get("title") or ""}
                                 for e in entries]
                        self.filename = info.get("title") or self.filename
                        self.status = Status.COMPLETED
                        self.status_detail = ""
                        self.completed_at = time.time()
                        self.notice = f"Playlist split into {len(items)} downloads"
                        self.on_playlist(self, items)
                        return
                    if len(entries) == 1:
                        if info.get("title") and not linked:
                            entries[0]["title"] = info["title"]
                        info = entries[0]
                    elif linked:
                        info = entries[0]  # "just this video"
                    # else: several videos embedded in one page: download them all
                elif info.get("extractor_key") in ("Generic", "HTML5MediaEmbed") and \
                        re.search(r" \(1\)$", info.get("title") or ""):
                    info["title"] = info["title"][:-4]  # yt-dlp numbers videos found on ordinary pages
                if info.get("is_live"):
                    raise RuntimeError("This is a live stream. Aziz can download it after the broadcast ends.")
                if re.fullmatch(r"(?i)(master|index|playlist|chunklist\w*|manifest|video|stream)",
                                (info.get("title") or "").strip()):
                    # a bare stream link: name it after the site and time instead of "master.mp4"
                    host = re.sub(r"^www\.", "", (re.match(r"https?://([^/:]+)", self.url) or [None, "web"])[1])
                    info["title"] = f"{self.page_title or host + ' video'} {time.strftime('%Y-%m-%d %H-%M')}"
                self.filename = info.get("title") or self.filename or "video"
                self.status_detail = "Starting download"
                result = ydl.process_ie_result(info, download=True)
                if self._stop.is_set():
                    raise _Cancelled()
                paths = []
                for item in (result.get("entries") or [result]) if result else []:
                    for rd in (item or {}).get("requested_downloads") or []:
                        if rd.get("filepath"):
                            paths.append(rd["filepath"])
                if paths:
                    self.final_path = paths[-1]
                if not self.final_path or not Path(self.final_path).exists():
                    raise RuntimeError(self.last_error or "The video was downloaded but the file couldn't be found.")
                self.filename = Path(self.final_path).name
                total = sum(Path(p).stat().st_size for p in paths if Path(p).exists()) or Path(self.final_path).stat().st_size
                self.size = self._downloaded = total
                if len(paths) > 1:
                    self.notice = f"{len(paths)} videos saved from this page"
                self.status = Status.COMPLETED
                self.status_detail = ""
                self.completed_at = time.time()
        except _Cancelled:
            self.status = Status.PAUSED
            self.status_detail = ""
        except Exception as e:  # noqa: BLE001
            cancelled = isinstance(e, getattr(getattr(y, "utils", None), "DownloadCancelled", ())) or \
                "_Cancelled" in repr(e) or self._stop.is_set()
            if cancelled:
                self.status = Status.PAUSED
                self.status_detail = ""
            else:
                self.status = Status.ERROR
                self.error = friendly_error(self.last_error or str(e), self.page_title)
                self.status_detail = ""
        finally:
            self._speed = 0.0
            self._eta = None
            try:
                self.on_finished(self)
            except Exception:
                pass

    # ------------------------------------------------------------------ persist
    def to_dict(self) -> dict:
        status = self.status
        if status in Status.ACTIVE:
            status = Status.QUEUED
        return {
            "kind": "media", "id": self.id, "url": self.url, "quality": self.quality, "dest_dir": self.dest_dir,
            "headers": self.headers, "playlist": self.playlist, "filename": self.filename,
            "page_title": self.page_title, "size": self.size, "downloaded": self._downloaded, "status": status,
            "error": self.error, "notice": self.notice, "created": self.created,
            "completed_at": self.completed_at, "final_path": self.final_path,
            "temp_files": sorted(self._temp_files),
        }

    @classmethod
    def from_dict(cls, d: dict) -> "MediaDownload":
        m = cls(d["url"], d.get("quality", "1080"), d.get("dest_dir"), d.get("headers"), d.get("playlist", False),
                d.get("id"), d.get("page_title", ""))
        m.filename = d.get("filename")
        m.size = d.get("size")
        m._downloaded = d.get("downloaded", 0)
        m.status = d.get("status", Status.PAUSED)
        m.error = d.get("error", "")
        m.notice = d.get("notice", "")
        m.created = d.get("created", time.time())
        m.completed_at = d.get("completed_at")
        m.final_path = d.get("final_path")
        m._temp_files = set(d.get("temp_files", []))
        return m


def default_media_dir(base: Path, quality: str) -> Path:
    return base / ("Music" if quality in ("mp3", "m4a") else "Video")


__all__ = ["MediaDownload", "QUALITIES", "QUALITY_NAMES", "available", "is_video_site", "is_playlist_url",
           "friendly_error", "find_tool", "ytdlp_version", "app_data_dir", "default_media_dir"]


# ------------------------------------------------------------------ diagnostics
def _run_quiet(args: list[str]) -> str:
    import subprocess
    kw = {}
    if os.name == "nt":
        kw["creationflags"] = 0x08000000  # CREATE_NO_WINDOW: no black console flashing up
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=20, **kw).stdout
    except Exception:
        return ""


def diagnostics() -> dict[str, tuple[bool, str]]:
    """What video-site support needs, and whether each piece works. {name: (ok, detail)}"""
    out: dict[str, tuple[bool, str]] = {}
    y = ytdlp()
    out["yt-dlp"] = (bool(y), ytdlp_version() if y else f"missing: {_ytdlp_error}")
    ffmpeg = find_tool("ffmpeg")
    line = _run_quiet([ffmpeg, "-version"]).splitlines()[:1] if ffmpeg else []
    ver = re.search(r"ffmpeg version (\S+)", line[0]) if line else None
    out["ffmpeg (joins HD video + audio)"] = (bool(line), f"ffmpeg {ver.group(1)[:24]}" if ver else ("found" if line else "missing"))
    deno = find_tool("deno")
    if deno and y:
        try:
            from yt_dlp.utils._jsruntime import DenoJsRuntime
            info = DenoJsRuntime(deno).info
            out["Deno (YouTube player challenges)"] = (bool(info and info.supported),
                                                      f"deno {info.version}" if info else "doesn't start")
        except Exception as e:  # noqa: BLE001
            out["Deno (YouTube player challenges)"] = (False, str(e)[:80])
    else:
        out["Deno (YouTube player challenges)"] = (False, "missing")
    try:
        import yt_dlp_ejs
        from yt_dlp.extractor.youtube.jsc._builtin.ejs import EJSBaseJCP, Script, ScriptSource, ScriptType, ScriptVariant
        ok = True
        for st, fn in ((ScriptType.CORE, yt_dlp_ejs.yt.solver.core), (ScriptType.LIB, yt_dlp_ejs.yt.solver.lib)):
            sc = Script(st, ScriptVariant.MINIFIED, ScriptSource.PYPACKAGE, yt_dlp_ejs.version, fn())
            ok = ok and sc.hash in EJSBaseJCP._ALLOWED_HASHES[st].values()
        out["YouTube solver scripts (yt-dlp-ejs)"] = (ok, f"{yt_dlp_ejs.version}" + ("" if ok else " (version mismatch)"))
    except Exception as e:  # noqa: BLE001
        out["YouTube solver scripts (yt-dlp-ejs)"] = (False, f"missing: {e}"[:80])
    return out
