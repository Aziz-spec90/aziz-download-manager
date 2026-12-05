"""Work out a file's real type, so downloads always get the right extension.

Many links (streaming sites, cloud drives, "download.php?id=…") don't end in
".mp4" or ".mp3". We look at, in order:
  1. the name the browser or server already gave (if it has a real extension),
  2. the file's first bytes ("magic numbers") — the most reliable signal,
  3. the server's Content-Type header.
"""

from __future__ import annotations

import mimetypes
from pathlib import Path

from .utils import DOWNLOADABLE_EXTS, sanitize_filename

MIME_EXT = {
    "video/mp4": "mp4", "video/x-m4v": "m4v", "video/webm": "webm", "video/x-matroska": "mkv",
    "video/quicktime": "mov", "video/x-msvideo": "avi", "video/avi": "avi", "video/x-flv": "flv",
    "video/3gpp": "3gp", "video/mp2t": "ts", "video/mpeg": "mpg", "video/x-ms-wmv": "wmv",
    "audio/mpeg": "mp3", "audio/mp3": "mp3", "audio/mpeg3": "mp3", "audio/x-mpeg-3": "mp3",
    "audio/mp4": "m4a", "audio/x-m4a": "m4a", "audio/m4a": "m4a", "audio/aac": "aac", "audio/aacp": "aac",
    "audio/x-aac": "aac", "audio/ogg": "ogg", "audio/opus": "opus", "audio/webm": "webm",
    "audio/wav": "wav", "audio/x-wav": "wav", "audio/wave": "wav", "audio/flac": "flac", "audio/x-flac": "flac",
    "audio/x-ms-wma": "wma",
    "application/pdf": "pdf", "application/zip": "zip", "application/x-zip-compressed": "zip",
    "application/x-rar-compressed": "rar", "application/vnd.rar": "rar", "application/x-rar": "rar",
    "application/x-7z-compressed": "7z", "application/gzip": "gz", "application/x-gzip": "gz",
    "application/x-tar": "tar", "application/x-iso9660-image": "iso",
    "application/x-msdownload": "exe", "application/x-msdos-program": "exe", "application/vnd.microsoft.portable-executable": "exe",
    "application/x-msi": "msi", "application/x-ms-installer": "msi",
    "application/vnd.android.package-archive": "apk", "application/x-bittorrent": "torrent",
    "application/msword": "doc", "application/vnd.ms-excel": "xls", "application/vnd.ms-powerpoint": "ppt",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
    "application/epub+zip": "epub", "application/json": "json", "text/plain": "txt", "text/csv": "csv",
    "image/jpeg": "jpg", "image/png": "png", "image/gif": "gif", "image/webp": "webp", "image/svg+xml": "svg",
    "image/bmp": "bmp", "image/heic": "heic", "image/x-icon": "ico", "image/vnd.microsoft.icon": "ico",
    "text/vtt": "vtt", "application/x-subrip": "srt",
}

# extensions that are real file types even though they aren't in our category list
OTHER_REAL_EXTS = {"html", "htm", "json", "xml", "srt", "vtt", "ass", "sub", "m3u", "m3u8", "mpd", "bin", "dat",
                   "img", "dmg", "pkg", "cab", "vhd", "vhdx", "ttf", "otf", "woff", "woff2", "psd", "ai", "dll",
                   "sys", "bat", "ps1", "py", "js", "css", "sql", "db", "sqlite", "torrent", "m4v", "weba", "md"}

# extensions that belong to the web page that served the file, not the file itself
SCRIPT_EXTS = {"php", "asp", "aspx", "jsp", "cgi", "pl", "do", "action", "ashx", "axd", "cfm"}

GENERIC_TYPES = {"", "application/octet-stream", "binary/octet-stream", "application/force-download",
                 "application/download", "application/x-download", "application/unknown", "application/binary"}


def _ext(name: str) -> str:
    return Path(name).suffix.lower().lstrip(".")


def has_real_ext(name: str) -> bool:
    e = _ext(name)
    return bool(e) and (e in DOWNLOADABLE_EXTS or e in OTHER_REAL_EXTS or e in MIME_EXT.values())


def sniff(head: bytes) -> str | None:
    """Recognise common file types from their first bytes."""
    h = head
    if len(h) < 4:
        return None
    if h[4:8] == b"ftyp":
        brand = h[8:12]
        if brand in (b"M4A ", b"M4B ", b"M4P "):
            return "m4a"
        if brand == b"qt  ":
            return "mov"
        if brand.startswith(b"3g"):
            return "3gp"
        if brand in (b"heic", b"heix", b"mif1"):
            return "heic"
        return "mp4"
    if h.startswith(b"\x1a\x45\xdf\xa3"):
        return "webm" if b"webm" in h[:64] else "mkv"
    if h.startswith(b"ID3"):
        return "mp3"
    if h[0] == 0xFF and h[1] in (0xF1, 0xF9):
        return "aac"
    if h[0] == 0xFF and (h[1] & 0xE0) == 0xE0:
        return "mp3"
    if h.startswith(b"OggS"):
        return "opus" if b"OpusHead" in h[:128] else "ogg"
    if h.startswith(b"fLaC"):
        return "flac"
    if h.startswith(b"RIFF") and len(h) >= 12:
        return {b"WAVE": "wav", b"AVI ": "avi", b"WEBP": "webp"}.get(h[8:12])
    if h.startswith(b"FLV\x01"):
        return "flv"
    if h.startswith(b"0&\xb2u\x8ef\xcf\x11"):
        return "wmv"
    if len(h) >= 377 and h[0] == 0x47 and h[188] == 0x47 and h[376] == 0x47:
        return "ts"
    if h.startswith(b"%PDF"):
        return "pdf"
    if h.startswith(b"Rar!\x1a\x07"):
        return "rar"
    if h.startswith(b"7z\xbc\xaf\x27\x1c"):
        return "7z"
    if h.startswith(b"PK\x03\x04"):
        if b"AndroidManifest.xml" in h or b"classes.dex" in h:
            return "apk"
        if b"word/" in h:
            return "docx"
        if b"xl/" in h:
            return "xlsx"
        if b"ppt/" in h:
            return "pptx"
        if b"mimetypeapplication/epub+zip" in h:
            return "epub"
        return "zip"
    if h.startswith(b"\x1f\x8b"):
        return "gz"
    if h.startswith(b"MZ"):
        return "exe"
    if h.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return "msi"  # also old .doc/.xls; .msi is by far the most common download
    if h.startswith(b"\x89PNG"):
        return "png"
    if h.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if h.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if h.startswith(b"d8:announce") or h.startswith(b"d4:info") or h.startswith(b"d13:announce-list"):
        return "torrent"
    if h.lstrip().startswith(b"#EXTM3U"):
        return "m3u8"
    if is_html(h):
        return "html"
    return None


def is_html(head: bytes) -> bool:
    start = head[:512].lstrip().lower()
    if start.startswith((b"<!doctype html", b"<html")):
        return True
    return start.startswith((b"<head", b"<!--")) and b"<html" in head[:2048].lower()


def content_type(headers) -> str:
    return (headers.get("Content-Type", "") if headers else "").split(";")[0].strip().lower()


def detect_ext(ctype: str, head: bytes) -> str | None:
    found = sniff(head)
    if found:
        return found
    if ctype in MIME_EXT:
        return MIME_EXT[ctype]
    if ctype and ctype not in GENERIC_TYPES:
        guess = mimetypes.guess_extension(ctype, strict=False)
        if guess:
            return guess.lstrip(".")
    return None


def fix_name(name: str, ctype: str, head: bytes) -> str:
    """Return `name` with the right extension added (or swapped for a script extension like .php)."""
    if has_real_ext(name):
        return name
    ext = detect_ext(ctype, head)
    if not ext:
        return name
    stem = name
    if _ext(name) in SCRIPT_EXTS:
        stem = name[: -(len(_ext(name)) + 1)]
    return sanitize_filename(f"{stem}.{ext}")


def sniff_file(path: Path) -> str | None:
    try:
        with open(path, "rb") as f:
            return sniff(f.read(4096))
    except OSError:
        return None
