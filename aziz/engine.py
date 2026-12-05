"""Download engine: multi-connection segmented HTTP downloads.

How it works
------------
1. Probe the link with a small ``Range`` request: learn the size, whether the
   server supports partial downloads, the file name and the real file type.
2. If partial downloads work, the file is split into segments that several
   connections fetch in parallel into a pre-allocated ``.azpart`` file. When a
   connection finishes, it takes over half of the biggest remaining segment.
3. Progress is saved, so downloads resume after pauses, crashes and restarts.
   Before resuming, the original link is probed again: expired redirect links
   (GitHub, cloud storage, CDNs) are refreshed, and if the file changed on the
   server the download starts over instead of producing a corrupted file.
4. Servers that limit connections (HTTP 429/503) make extra connections back
   off; servers that mishandle partial requests fall back to one connection.
5. Web pages and streaming playlists are flagged so the manager can hand the
   link to the video engine (yt-dlp) instead.
"""

from __future__ import annotations

import errno
import threading
import time
import uuid
from pathlib import Path
from typing import Callable, Optional

import requests

from . import VERSION
from . import filetype
from .utils import filename_from_response, unique_path

CHUNK = 64 * 1024
MIN_SPLIT = 1024 * 1024  # never split a segment into pieces smaller than 1 MiB
PART_SUFFIX = ".azpart"
HEAD_BYTES = 4096  # bytes read while probing, to recognise the file type
DEFAULT_UA = f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AzizDM/{VERSION}"
TIMEOUT = (15, 30)


class DownloadError(Exception):
    pass


class NotAFile(DownloadError):
    """The link is a web page or a streaming playlist, not a downloadable file."""

    def __init__(self, message: str, kind: str, title: str = ""):
        super().__init__(message)
        self.kind = kind  # "page" | "stream"
        self.title = title


class RangeUnsupported(Exception):
    """The server stopped honouring partial requests; switch to one connection."""


class _Busy(Exception):
    """HTTP 429/503: the server wants fewer connections or a pause."""

    def __init__(self, retry_after: float):
        super().__init__(f"server busy, retry after {retry_after}s")
        self.retry_after = retry_after


class _Expired(Exception):
    """HTTP 401/403/404/410 on a link that worked before: probably expired."""

    def __init__(self, code: int):
        super().__init__(f"HTTP {code}")
        self.code = code


class _DiskError(DownloadError):
    pass


def disk_error(e: OSError, where: Path) -> _DiskError:
    folder = where if where.is_dir() else where.parent
    winerr = getattr(e, "winerror", None)
    if e.errno == errno.ENOSPC or winerr in (39, 112):
        return _DiskError(f"Not enough free disk space in {folder}. Free up some space, then resume.")
    if e.errno in (errno.EACCES, errno.EPERM) or winerr == 5:
        return _DiskError(f"Aziz isn't allowed to save files in {folder}. Choose another folder in Settings.")
    if e.errno in (errno.ENOTDIR, errno.ENOENT, errno.EEXIST) or winerr in (3, 123, 267):
        return _DiskError(f"Can't save to the folder {folder}. It doesn't exist or isn't a folder. "
                          "Choose another folder in Settings.")
    if winerr == 32:
        return _DiskError("The file is open in another program. Close it, then resume.")
    return _DiskError(f"Couldn't write the file: {e.strerror or e}")


def friendly_network_error(e: Exception) -> str:
    text = str(e)
    if "IncompleteRead" in text or "Connection broken" in text or "closed early" in text \
            or isinstance(e, requests.exceptions.ChunkedEncodingError):
        return "The connection kept dropping before the download finished. Resume to try again."
    if isinstance(e, requests.exceptions.SSLError):
        return "Secure connection failed (SSL). Check the PC's date and time, or the site may have a certificate problem."
    if isinstance(e, requests.exceptions.ConnectTimeout) or isinstance(e, requests.exceptions.ReadTimeout):
        return "The server stopped responding. Check your internet connection, then resume."
    if isinstance(e, requests.exceptions.ConnectionError):
        if "NameResolution" in text or "getaddrinfo" in text or "Name or service not known" in text:
            return "Couldn't find the server. Check your internet connection and the address."
        if "IncompleteRead" in text or "Connection broken" in text or "closed early" in text:
            return "The connection kept dropping before the download finished."
        return "Couldn't connect to the server. Check your internet connection, then resume."
    if isinstance(e, requests.exceptions.InvalidURL) or isinstance(e, requests.exceptions.MissingSchema):
        return "That address isn't a valid web link."
    return text or e.__class__.__name__


def _retry_after(r: requests.Response, default: float) -> float:
    v = r.headers.get("Retry-After", "")
    try:
        return max(0.5, min(60.0, float(v)))
    except ValueError:
        return default


class RateLimiter:
    """Token-bucket limiter shared by every connection. rate=0 means unlimited."""

    def __init__(self, bytes_per_sec: int = 0):
        self._rate = bytes_per_sec
        self._lock = threading.Lock()
        self._allowance = 0.0
        self._last = time.monotonic()

    @property
    def rate(self) -> int:
        return self._rate

    def set_rate(self, bytes_per_sec: int) -> None:
        with self._lock:
            self._rate = max(0, int(bytes_per_sec))
            self._allowance = 0.0
            self._last = time.monotonic()

    def consume(self, n: int, stop: Optional[threading.Event] = None) -> None:
        while True:
            with self._lock:
                rate = self._rate
                if rate <= 0:
                    return
                now = time.monotonic()
                cap = max(rate, n)
                self._allowance = min(cap, self._allowance + (now - self._last) * rate)
                self._last = now
                if self._allowance >= n:
                    self._allowance -= n
                    return
                wait = (n - self._allowance) / rate
            if stop is not None and stop.wait(min(wait, 0.2)):
                return
            if stop is None:
                time.sleep(min(wait, 0.2))


class Segment:
    __slots__ = ("start", "end", "downloaded", "active")

    def __init__(self, start: int, end: int, downloaded: int = 0):
        self.start = start
        self.end = end  # inclusive
        self.downloaded = downloaded
        self.active = False

    @property
    def pos(self) -> int:
        return self.start + self.downloaded

    @property
    def remaining(self) -> int:
        return max(0, self.end - self.pos + 1)

    @property
    def done(self) -> bool:
        return self.pos > self.end

    def to_list(self) -> list[int]:
        return [self.start, self.end, self.downloaded]


class Status:
    QUEUED = "Queued"
    CONNECTING = "Connecting"
    DOWNLOADING = "Downloading"
    PAUSED = "Paused"
    COMPLETED = "Completed"
    ERROR = "Error"

    ACTIVE = {CONNECTING, DOWNLOADING}
    UNFINISHED = {QUEUED, CONNECTING, DOWNLOADING, PAUSED, ERROR}


class Download:
    kind = "http"

    def __init__(
        self,
        url: str,
        filename: str | None = None,
        dest_dir: str | None = None,
        connections: int = 8,
        headers: dict | None = None,
        id: str | None = None,
    ):
        self.id = id or uuid.uuid4().hex[:12]
        self.source_url = url          # the link as added (kept for refreshing expired redirects)
        self.url = url                 # where the file actually is (after redirects)
        self.filename = filename       # None until probed (unless the user chose one)
        self.dest_dir = dest_dir       # None means "let the manager decide by category"
        self.connections = max(1, min(32, int(connections)))
        self.headers = dict(headers or {})
        self.size: Optional[int] = None
        self.resumable = False
        self.probed = False
        self.etag = ""
        self.last_modified = ""
        self.segments: list[Segment] = []
        self.single_downloaded = 0
        self.status = Status.PAUSED
        self.status_detail = ""
        self.error = ""
        self.notice = ""               # informational note, e.g. "restarted because the file changed"
        self.needs_media: Optional[NotAFile] = None
        self.media_quality: Optional[str] = None  # quality to use if this turns out to be a video page
        self.created = time.time()
        self.completed_at: Optional[float] = None
        self.final_path: Optional[str] = None

        # runtime only
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._speed = 0.0
        self._last_sample: tuple[float, int] | None = None
        self.active_connections = 0

        # set by the manager
        self.limiter: RateLimiter = RateLimiter()
        self.max_retries = 5
        self.resolve_dir: Callable[[str], str] = lambda name: str(Path.home() / "Downloads")
        self.on_finished: Callable[["Download"], None] = lambda d: None
        self.on_progress_save: Callable[["Download"], None] = lambda d: None

    # ------------------------------------------------------------------ info
    @property
    def downloaded(self) -> int:
        if self.segments:
            with self._lock:
                return sum(s.downloaded for s in self.segments)
        return self.single_downloaded

    @property
    def progress(self) -> Optional[float]:
        if self.status == Status.COMPLETED:
            return 1.0
        if not self.size:
            return None
        return min(1.0, self.downloaded / self.size)

    @property
    def part_path(self) -> Optional[Path]:
        return Path(self.final_path + PART_SUFFIX) if self.final_path else None

    @property
    def display_name(self) -> str:
        return self.filename or self.source_url.split("?")[0].rstrip("/").rsplit("/", 1)[-1] or self.source_url

    @property
    def is_active(self) -> bool:
        return self.status in Status.ACTIVE

    def sample_speed(self) -> float:
        """Call periodically (e.g. every 0.5 s) from the UI to update speed."""
        now = time.monotonic()
        total = self.downloaded
        if self.status != Status.DOWNLOADING:
            self._speed = 0.0
            self._last_sample = (now, total)
            return 0.0
        if self._last_sample:
            t0, b0 = self._last_sample
            dt = now - t0
            if dt > 0:
                inst = max(0, total - b0) / dt
                self._speed = inst if self._speed == 0 else 0.7 * self._speed + 0.3 * inst
        self._last_sample = (now, total)
        return self._speed

    @property
    def speed(self) -> float:
        return self._speed if self.status == Status.DOWNLOADING else 0.0

    @property
    def eta(self) -> Optional[float]:
        if not self.size or self._speed <= 0:
            return None
        return (self.size - self.downloaded) / self._speed

    # ------------------------------------------------------------ control
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        if self.status == Status.COMPLETED:
            return
        self._stop.clear()
        self.error = ""
        self.status = Status.CONNECTING
        self.status_detail = ""
        self._thread = threading.Thread(target=self._run, name=f"dl-{self.id}", daemon=True)
        self._thread.start()

    def pause(self) -> None:
        self._stop.set()
        if self.status in (Status.QUEUED, Status.ERROR):
            self.status = Status.PAUSED

    def wait(self, timeout: float | None = None) -> None:
        if self._thread:
            self._thread.join(timeout)

    def change_address(self, url: str) -> None:
        """Point a paused or failed download at a new link (e.g. a fresh link from the website)."""
        self.source_url = self.url = url.strip()

    # --------------------------------------------------------------- run
    def _session(self) -> requests.Session:
        s = requests.Session()
        s.headers["User-Agent"] = DEFAULT_UA
        # ask for the raw bytes: compressed partial responses break multi-part downloads
        s.headers["Accept-Encoding"] = "identity"
        s.headers.update(self.headers)
        return s

    def _run(self) -> None:
        try:
            if not self.probed:
                self._probe()
            else:
                self._revalidate()
            if self._stop.is_set():
                self.status = Status.PAUSED
                return
            try:
                Path(self.final_path).parent.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                raise disk_error(e, Path(self.final_path).parent) from e
            self.status = Status.DOWNLOADING
            if self.resumable and self.size:
                try:
                    self._run_segmented()
                except RangeUnsupported:
                    self._fall_back_to_single()
                    self._run_single()
            else:
                self._run_single()
            if self._stop.is_set():
                self.status = Status.PAUSED
                return
            self._finalize()
            self.status = Status.COMPLETED
            self.status_detail = ""
            self.completed_at = time.time()
        except NotAFile as e:
            self.status = Status.ERROR
            self.error = str(e)
            self.needs_media = e
        except DownloadError as e:
            if self._stop.is_set():
                self.status = Status.PAUSED
            else:
                self.status = Status.ERROR
                self.error = str(e)
        except (requests.RequestException, OSError) as e:
            self.status = Status.ERROR
            self.error = friendly_network_error(e) if isinstance(e, requests.RequestException) else str(disk_error(e, Path(self.final_path or ".")))
        except Exception as e:  # noqa: BLE001 - report any failure to the user
            self.status = Status.ERROR
            self.error = f"Unexpected problem: {e.__class__.__name__}: {e}"
        finally:
            self.active_connections = 0
            self._speed = 0.0
            try:
                self.on_finished(self)
            except Exception:
                pass

    # ---- probing
    def _request_head(self, url: str) -> tuple[requests.Response, bytes]:
        """GET the first bytes of `url`, following redirects. Handles 416/429/503 and retries."""
        last_exc: Exception | None = None
        use_range = True
        for attempt in range(self.max_retries + 1):
            if self._stop.is_set():
                raise DownloadError("stopped")
            try:
                with self._session() as s:
                    hdr = {"Range": f"bytes=0-{HEAD_BYTES - 1}"} if use_range else {}
                    r = s.get(url, headers=hdr, stream=True, timeout=TIMEOUT, allow_redirects=True)
                    try:
                        if r.status_code == 416 and use_range:
                            use_range = False  # server refuses ranges outright: ask for the whole file
                            continue
                        if r.status_code in (429, 503):
                            last_exc = DownloadError(f"The server is busy (HTTP {r.status_code}).")
                            if self._stop.wait(_retry_after(r, min(2 ** attempt, 15))):
                                raise DownloadError("stopped")
                            continue
                        if r.status_code in (401, 403):
                            raise DownloadError(
                                f"Access denied (HTTP {r.status_code}). The link may have expired or need you to be "
                                "signed in. Start the download again from your browser.")
                        if r.status_code in (404, 410):
                            raise DownloadError(f"The file isn't there any more (HTTP {r.status_code}). The link may be "
                                                "out of date.")
                        if r.status_code >= 500:
                            last_exc = DownloadError(f"The server had a problem (HTTP {r.status_code}).")
                            if self._stop.wait(min(2 ** attempt, 15)):
                                raise DownloadError("stopped")
                            continue
                        if r.status_code >= 400:
                            raise DownloadError(f"The server refused the download (HTTP {r.status_code} {r.reason}).")
                        head = b""
                        for chunk in r.iter_content(1024):
                            head += chunk
                            if len(head) >= HEAD_BYTES:
                                break
                        return r, head[:HEAD_BYTES]
                    finally:
                        r.close()
            except DownloadError:
                raise
            except requests.RequestException as e:
                last_exc = e
                if self._stop.wait(min(2 ** attempt, 15)):
                    raise DownloadError("stopped")
        if isinstance(last_exc, requests.RequestException):
            raise DownloadError(friendly_network_error(last_exc))
        raise last_exc or DownloadError("Couldn't connect to the server.")

    @staticmethod
    def _size_and_ranges(r: requests.Response) -> tuple[Optional[int], bool]:
        if r.status_code == 206:
            cr = r.headers.get("Content-Range", "")
            if "/" in cr and cr.rsplit("/", 1)[1].strip().isdigit():
                return int(cr.rsplit("/", 1)[1]), True
            return None, False
        cl = r.headers.get("Content-Length")
        if cl and cl.isdigit() and r.headers.get("Content-Encoding", "identity") == "identity":
            return int(cl), False
        return None, False

    def _probe(self) -> None:
        self.status = Status.CONNECTING
        try:
            r, head = self._request_head(self.source_url)
        except DownloadError as e:
            if str(e) == "stopped":
                return
            raise
        self.url = r.url
        ctype = filetype.content_type(r.headers)
        name = self.filename or filename_from_response(r.url, r.headers)
        self._check_is_file(name, ctype, head)
        name = filetype.fix_name(name, ctype, head)
        size, resumable = self._size_and_ranges(r)
        if size == 0:
            resumable = False
        self.size, self.resumable = size, resumable
        self.etag = r.headers.get("ETag", "")
        self.last_modified = r.headers.get("Last-Modified", "")
        self.filename = name
        directory = Path(self.dest_dir or self.resolve_dir(name))
        self.dest_dir = str(directory)
        self.final_path = str(unique_path(directory / name, (PART_SUFFIX,)))
        self.filename = Path(self.final_path).name
        self.probed = True
        self.on_progress_save(self)

    def _revalidate(self) -> None:
        """Before resuming: refresh the link (it may have expired) and make sure the file hasn't changed."""
        self.status = Status.CONNECTING
        self.status_detail = "Checking the link"
        try:
            r, head = self._request_head(self.source_url)
        except DownloadError as e:
            if str(e) == "stopped":
                return
            raise
        self.url = r.url
        size, resumable = self._size_and_ranges(r)
        etag, lm = r.headers.get("ETag", ""), r.headers.get("Last-Modified", "")
        changed = (
            (self.size is not None and size is not None and size != self.size)
            or (bool(self.etag) and bool(etag) and etag.lstrip("W/") != self.etag.lstrip("W/"))
            or (bool(self.last_modified) and bool(lm) and lm != self.last_modified)
        )
        if changed:
            self._restart_from_zero()
            self.notice = "The file changed on the server, so the download started again."
        self.size, self.etag, self.last_modified = size, etag or self.etag, lm or self.last_modified
        if self.resumable and not resumable:
            self._fall_back_to_single()
        self.status_detail = ""

    def _restart_from_zero(self) -> None:
        with self._lock:
            self.segments = []
        self.single_downloaded = 0
        if self.part_path and self.part_path.exists():
            try:
                self.part_path.unlink()
            except OSError:
                pass

    def _fall_back_to_single(self) -> None:
        self.resumable = False
        self._restart_from_zero()
        self.status_detail = "This server allows only one connection"

    @staticmethod
    def _check_is_file(name: str, ctype: str, head: bytes) -> None:
        """Web pages and streaming playlists go to the video engine instead of being saved."""
        ext = filetype._ext(name)
        if (ctype in ("application/vnd.apple.mpegurl", "application/x-mpegurl", "audio/mpegurl", "audio/x-mpegurl")
                or head.lstrip().startswith(b"#EXTM3U")):
            raise NotAFile("This is a streaming video (HLS).", "stream")
        if ctype == "application/dash+xml" or (head.lstrip().startswith(b"<?xml") and b"<MPD" in head[:1024]):
            raise NotAFile("This is a streaming video (DASH).", "stream")
        if ext not in ("html", "htm") and (ctype in ("text/html", "application/xhtml+xml") or filetype.is_html(head)):
            title = ""
            low = head.lower()
            i = low.find(b"<title>")
            if i >= 0:
                j = low.find(b"</title>", i)
                title = head[i + 7: j if j > 0 else i + 200].decode("utf-8", "replace").strip()
            raise NotAFile("The link opened a web page, not a file.", "page", title)

    # ---- segmented
    def _plan_segments(self) -> None:
        size = self.size or 0
        n = max(1, min(self.connections, size // MIN_SPLIT or 1))
        step = size // n
        self.segments = [
            Segment(i * step, (i + 1) * step - 1 if i < n - 1 else size - 1) for i in range(n)
        ]

    def _next_segment(self) -> Optional[Segment]:
        with self._lock:
            for seg in self.segments:
                if not seg.done and not seg.active:
                    seg.active = True
                    return seg
            busiest = max((s for s in self.segments if s.active), key=lambda s: s.remaining, default=None)
            if busiest and busiest.remaining >= 2 * MIN_SPLIT:
                mid = busiest.pos + busiest.remaining // 2
                new = Segment(mid, busiest.end)
                busiest.end = mid - 1
                new.active = True
                self.segments.insert(self.segments.index(busiest) + 1, new)
                return new
            return None

    def _run_segmented(self) -> None:
        part = self.part_path
        if not self.segments:
            self._plan_segments()
        try:
            if not part.exists():
                for s in self.segments:
                    s.downloaded = 0
                self._plan_segments()
                with open(part, "wb") as f:
                    f.truncate(self.size)
            elif part.stat().st_size != self.size:
                with open(part, "r+b") as f:
                    f.truncate(self.size)
        except OSError as e:
            raise disk_error(e, part) from e
        for s in self.segments:
            s.active = False

        errors: list[BaseException] = []
        halt = threading.Event()
        alive = [0]
        alive_lock = threading.Lock()

        def worker() -> None:
            session = self._session()
            try:
                with open(part, "r+b") as fh:
                    while not self._stop.is_set() and not halt.is_set():
                        seg = self._next_segment()
                        if seg is None:
                            return
                        try:
                            keep_going = self._fetch_segment(session, fh, seg, halt, alive)
                        finally:
                            with self._lock:
                                seg.active = False
                        if not keep_going:
                            return  # server wants fewer connections: this one bows out
            except BaseException as e:  # noqa: BLE001
                errors.append(e)
                halt.set()
            finally:
                session.close()
                with alive_lock:
                    alive[0] -= 1
                with self._lock:
                    self.active_connections = max(0, self.active_connections - 1)

        n = self.connections
        with self._lock:
            self.active_connections = n
        alive[0] = n
        threads = []
        for i in range(n):
            t = threading.Thread(target=worker, daemon=True)
            t.start()
            threads.append(t)
            if i == 0:
                time.sleep(0.05)  # let the first connection start before the rest

        last_save = time.monotonic()
        while any(t.is_alive() for t in threads):
            time.sleep(0.2)
            if time.monotonic() - last_save > 3:
                self.on_progress_save(self)
                last_save = time.monotonic()
        self.on_progress_save(self)

        if errors:
            e = errors[0]
            if isinstance(e, (RangeUnsupported, DownloadError)):
                raise e
            if isinstance(e, OSError) and not isinstance(e, requests.RequestException):
                raise disk_error(e, part) from e
            raise e
        if self._stop.is_set():
            return
        if not all(s.done for s in self.segments):
            # every connection was turned away: resume later with what we have
            raise DownloadError("The server kept refusing connections. Try again later, or lower the number of "
                                "connections in Settings.")
        with self._lock:
            self.segments.sort(key=lambda s: s.start)

    def _fetch_segment(self, session, fh, seg: Segment, halt: threading.Event, alive: list) -> bool:
        """Download one segment. Returns False if this connection should stop (server busy)."""
        attempts = 0
        busy_waits = 0
        refreshed = False
        while not seg.done and not self._stop.is_set() and not halt.is_set():
            try:
                with self._lock:
                    rng = f"bytes={seg.pos}-{seg.end}"
                with session.get(self.url, headers={"Range": rng}, stream=True, timeout=TIMEOUT) as r:
                    code = r.status_code
                    if code in (429, 503):
                        raise _Busy(_retry_after(r, 2.0))
                    if code in (401, 403, 404, 410):
                        raise _Expired(code)
                    if code == 416 or code == 200:
                        raise RangeUnsupported()
                    if code >= 500:
                        raise requests.ConnectionError(f"server error {code}")
                    if code != 206:
                        raise DownloadError(f"The server refused the download (HTTP {code}).")
                    for chunk in r.iter_content(CHUNK):
                        if self._stop.is_set() or halt.is_set():
                            return True
                        if not chunk:
                            continue
                        self.limiter.consume(len(chunk), self._stop)
                        with self._lock:
                            pos = seg.pos
                            allowed = seg.end - pos + 1
                        if allowed <= 0:
                            break
                        chunk = chunk[:allowed]
                        try:
                            fh.seek(pos)
                            fh.write(chunk)
                        except OSError as e:
                            raise disk_error(e, Path(fh.name)) from e
                        with self._lock:
                            seg.downloaded += len(chunk)
                        attempts = 0
                        busy_waits = 0
                        if len(chunk) == allowed:
                            break
                if not seg.done and not self._stop.is_set() and not halt.is_set():
                    raise requests.ConnectionError("Connection closed early")
            except _Busy as b:
                # let other connections carry on; the last one waits politely and keeps trying
                with self._lock:
                    others = self.active_connections > 1
                if others:
                    return False
                busy_waits += 1
                if busy_waits > self.max_retries * 3:
                    raise DownloadError("The server is too busy right now. Try again later.")
                if self._stop.wait(b.retry_after):
                    return True
            except _Expired as x:
                if not refreshed and self.source_url != self.url:
                    refreshed = True  # signed redirect link expired mid-download: get a fresh one
                    r2, _ = self._request_head(self.source_url)
                    self.url = r2.url
                    continue
                raise DownloadError(
                    f"The download link stopped working (HTTP {x.code}). It has probably expired. "
                    "Right-click the download → Change address, or start it again from your browser.")
            except (RangeUnsupported, DownloadError):
                raise
            except requests.RequestException as e:
                attempts += 1
                if attempts > self.max_retries:
                    raise DownloadError(friendly_network_error(e)) from e
                if self._stop.wait(min(2 ** attempts, 20)):
                    return True
        return True

    # ---- single connection
    def _run_single(self) -> None:
        part = self.part_path
        self.segments = []
        self.single_downloaded = 0  # cannot resume without range support
        self.active_connections = 1
        attempts = 0
        while True:
            try:
                with self._session() as s, s.get(self.url, stream=True, timeout=TIMEOUT) as r:
                    if r.status_code in (429, 503):
                        raise _Busy(_retry_after(r, 3.0))
                    if r.status_code in (401, 403):
                        raise DownloadError(f"Access denied (HTTP {r.status_code}). The link may have expired.")
                    if r.status_code >= 400:
                        raise DownloadError(f"The server refused the download (HTTP {r.status_code} {r.reason}).")
                    self.single_downloaded = 0
                    try:
                        fh = open(part, "wb")
                    except OSError as e:
                        raise disk_error(e, part) from e
                    with fh:
                        for chunk in r.iter_content(CHUNK):
                            if self._stop.is_set():
                                self.single_downloaded = 0
                                return
                            if chunk:
                                self.limiter.consume(len(chunk), self._stop)
                                try:
                                    fh.write(chunk)
                                except OSError as e:
                                    raise disk_error(e, part) from e
                                self.single_downloaded += len(chunk)
                if self.size and self.single_downloaded < self.size:
                    raise requests.ConnectionError("Connection closed early")
                if not self.size:
                    self.size = self.single_downloaded
                return
            except _Busy as b:
                attempts += 1
                if attempts > self.max_retries * 2:
                    raise DownloadError("The server is too busy right now. Try again later.")
                if self._stop.wait(b.retry_after):
                    return
            except DownloadError:
                raise
            except requests.RequestException as e:
                attempts += 1
                if attempts > self.max_retries:
                    raise DownloadError(friendly_network_error(e)) from e
                if self._stop.wait(min(2 ** attempts, 20)):
                    return

    def _finalize(self) -> None:
        part = self.part_path
        try:
            if not part.exists() and self.size == 0:
                part.touch()
            if self.size is not None and part.stat().st_size != self.size:
                raise DownloadError("The downloaded file is incomplete (size doesn't match). Resume to try again.")
            target = Path(self.final_path)
            if not filetype.has_real_ext(target.name):
                ext = filetype.sniff_file(part)
                if ext:
                    target = target.with_name(f"{target.name}.{ext}")
            if target.exists():
                target = unique_path(target)
            self.final_path = str(target)
            self.filename = target.name
            part.replace(target)
        except OSError as e:
            raise disk_error(e, part) from e

    # ------------------------------------------------------------ persist
    def to_dict(self) -> dict:
        with self._lock:
            segs = [s.to_list() for s in self.segments]
        status = self.status
        if status in Status.ACTIVE:
            status = Status.QUEUED  # resume automatically next launch
        return {
            "kind": "http", "id": self.id, "source_url": self.source_url, "url": self.url,
            "filename": self.filename, "dest_dir": self.dest_dir, "connections": self.connections,
            "headers": self.headers, "size": self.size, "resumable": self.resumable, "probed": self.probed,
            "etag": self.etag, "last_modified": self.last_modified, "segments": segs,
            "single_downloaded": self.single_downloaded,
            "status": status, "error": self.error, "notice": self.notice, "created": self.created,
            "completed_at": self.completed_at, "final_path": self.final_path,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Download":
        dl = cls(d.get("source_url") or d["url"], d.get("filename"), d.get("dest_dir"), d.get("connections", 8),
                 d.get("headers"), d.get("id"))
        dl.url = d.get("url") or dl.source_url
        dl.size = d.get("size")
        dl.resumable = d.get("resumable", False)
        dl.probed = d.get("probed", False)
        dl.etag = d.get("etag", "")
        dl.last_modified = d.get("last_modified", "")
        dl.segments = [Segment(*s) for s in d.get("segments", [])]
        dl.status = d.get("status", Status.PAUSED)
        dl.error = d.get("error", "")
        dl.notice = d.get("notice", "")
        dl.created = d.get("created", time.time())
        dl.completed_at = d.get("completed_at")
        dl.final_path = d.get("final_path")
        return dl
