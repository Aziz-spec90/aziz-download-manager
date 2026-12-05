"""Small helpers: formatting, file names, categories, platform paths."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse

CATEGORIES: dict[str, set[str]] = {
    "Video": {"mp4", "mkv", "avi", "mov", "wmv", "flv", "webm", "m4v", "mpg", "mpeg", "3gp", "ts"},
    "Music": {"mp3", "wav", "flac", "aac", "ogg", "m4a", "wma", "opus"},
    "Compressed": {"zip", "rar", "7z", "tar", "gz", "bz2", "xz", "iso", "tgz", "zst"},
    "Documents": {"pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "epub", "csv", "odt", "rtf"},
    "Programs": {"exe", "msi", "apk", "dmg", "deb", "rpm", "appimage", "msix", "jar"},
    "Images": {"jpg", "jpeg", "png", "gif", "webp", "bmp", "svg", "tiff", "heic", "ico"},
}
CATEGORY_NAMES = list(CATEGORIES) + ["Other"]

DOWNLOADABLE_EXTS = set().union(*CATEGORIES.values())

_INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def category_for(filename: str) -> str:
    ext = Path(filename).suffix.lower().lstrip(".")
    for name, exts in CATEGORIES.items():
        if ext in exts:
            return name
    return "Other"


def sanitize_filename(name: str) -> str:
    name = _INVALID.sub("_", name).strip().strip(".")
    if not name:
        name = "download"
    stem = name.split(".")[0].upper()
    if stem in _RESERVED:
        name = "_" + name
    return name[:200]


def filename_from_response(url: str, headers) -> str:
    """Pick a file name from Content-Disposition, falling back to the URL path."""
    cd = headers.get("Content-Disposition", "") if headers else ""
    if cd:
        m = re.search(r"filename\*\s*=\s*([^']*)'[^']*'([^;]+)", cd, re.I)
        if m:
            enc = m.group(1) or "utf-8"
            try:
                return sanitize_filename(unquote(m.group(2).strip().strip('"'), encoding=enc))
            except LookupError:
                return sanitize_filename(unquote(m.group(2).strip().strip('"')))
        m = re.search(r'filename\s*=\s*"([^"]+)"', cd, re.I) or re.search(r"filename\s*=\s*([^;]+)", cd, re.I)
        if m:
            return sanitize_filename(m.group(1).strip())
    path = urlparse(url).path
    base = unquote(path.rsplit("/", 1)[-1]) if path else ""
    return sanitize_filename(base or "download")


def unique_path(path: Path, extra_suffixes: tuple[str, ...] = ()) -> Path:
    """Return a path that doesn't clash with an existing file (or its temp siblings)."""

    def taken(p: Path) -> bool:
        return p.exists() or any(Path(str(p) + s).exists() for s in extra_suffixes)

    if not taken(path):
        return path
    stem, suffix = path.stem, path.suffix
    i = 1
    while True:
        candidate = path.with_name(f"{stem} ({i}){suffix}")
        if not taken(candidate):
            return candidate
        i += 1


def looks_like_download_url(text: str) -> bool:
    text = text.strip()
    if not re.match(r"^(https?|ftp)://\S+$", text, re.I):
        return False
    ext = Path(urlparse(text).path).suffix.lower().lstrip(".")
    return ext in DOWNLOADABLE_EXTS


def human_size(n: float | None) -> str:
    if n is None:
        return "Unknown"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.2f} {unit}"
        n /= 1024
    return f"{n:.2f} TB"


def human_speed(bps: float) -> str:
    return "" if bps <= 0 else human_size(bps) + "/s"


def human_time(seconds: float | None) -> str:
    if seconds is None or seconds < 0 or seconds == float("inf"):
        return ""
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h {m:02d}m"
    if m:
        return f"{m}m {s:02d}s"
    return f"{s}s"


def app_data_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    d = base / "AzizDM"
    d.mkdir(parents=True, exist_ok=True)
    return d


def default_download_dir() -> Path:
    return Path.home() / "Downloads" / "Aziz"


def open_path(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def reveal_in_folder(path: Path) -> None:
    if sys.platform == "win32" and path.exists():
        subprocess.Popen(["explorer", "/select,", str(path)])
    elif sys.platform == "darwin" and path.exists():
        subprocess.Popen(["open", "-R", str(path)])
    else:
        open_path(path.parent if path.parent.exists() else Path.home())
