"""Keeps video-site support current without reinstalling Aziz.

YouTube changes often and yt-dlp releases fixes every week or two. This module
downloads the newest yt-dlp wheel (plus the matching yt-dlp-ejs YouTube solver)
from PyPI, verifies their SHA-256 checksums, and unpacks them into
%APPDATA%\\AzizDM\\ytdlp\\<version>. ``media.ytdlp()`` puts that folder first on
the import path, so the update applies the next time Aziz starts.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import sys
import time
import zipfile
from pathlib import Path
from typing import Optional

import requests

from .utils import app_data_dir

PYPI = "https://pypi.org/pypi/{name}/json"
PYPI_VERSION = "https://pypi.org/pypi/{name}/{version}/json"
CHECK_EVERY = 24 * 3600


def base_dir() -> Path:
    d = app_data_dir() / "ytdlp"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _vt(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v or "0"))


def active_dir() -> Optional[Path]:
    try:
        name = (base_dir() / "current.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    p = base_dir() / name
    if (p / "yt_dlp" / "version.py").is_file() and _vt(name) > _vt(bundled_version()):
        return p
    return None


def _version_in(folder: Path) -> str:
    try:
        text = (folder / "yt_dlp" / "version.py").read_text(encoding="utf-8")
        m = re.search(r"__version__\s*=\s*['\"]([^'\"]+)", text)
        return m.group(1) if m else ""
    except OSError:
        return ""


def bundled_version() -> str:
    for p in sys.path:
        if not p or str(base_dir()) in p:
            continue
        v = _version_in(Path(p))
        if v:
            return v
    return ""


def current_version() -> str:
    a = active_dir()
    return _version_in(a) if a else bundled_version()


def _wheel(meta: dict) -> dict:
    for f in meta.get("urls", []):
        if f.get("packagetype") == "bdist_wheel" and f["filename"].endswith("-py3-none-any.whl"):
            return f
    raise RuntimeError("No installable package found on PyPI")


def _fetch(session: requests.Session, f: dict) -> bytes:
    r = session.get(f["url"], timeout=60)
    r.raise_for_status()
    data = r.content
    want = (f.get("digests") or {}).get("sha256")
    if want and hashlib.sha256(data).hexdigest() != want:
        raise RuntimeError("Downloaded update is corrupted (checksum mismatch)")
    return data


def update(force: bool = False) -> tuple[bool, str]:
    """Returns (updated, message). Safe to call from a background thread."""
    stamp = base_dir() / "last_check.txt"
    if not force:
        try:
            if time.time() - float(stamp.read_text()) < CHECK_EVERY:
                return False, "Checked recently"
        except (OSError, ValueError):
            pass
    s = requests.Session()
    s.headers["User-Agent"] = "AzizDM-updater"
    try:
        meta = s.get(PYPI.format(name="yt-dlp"), timeout=20).json()
        latest = meta["info"]["version"]
        have = current_version()
        stamp.write_text(str(time.time()))
        if _vt(latest) <= _vt(have):
            return False, f"Video-site support is up to date ({have})."
        ejs_pin = ""
        for req in meta["info"].get("requires_dist") or []:
            m = re.match(r"yt-dlp-ejs\s*==\s*([\w.]+)", req)
            if m:
                ejs_pin = m.group(1)
                break
        wheels = [_fetch(s, _wheel(meta))]
        if ejs_pin:
            ejs_meta = s.get(PYPI_VERSION.format(name="yt-dlp-ejs", version=ejs_pin), timeout=20).json()
            wheels.append(_fetch(s, _wheel(ejs_meta)))
        tmp = base_dir() / f"{latest}.tmp"
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir()
        for w in wheels:
            with zipfile.ZipFile(io.BytesIO(w)) as z:
                for name in z.namelist():
                    if ".dist-info/" in name or ".data/" in name or name.startswith("/") or ".." in name:
                        continue
                    z.extract(name, tmp)
        final = base_dir() / latest
        shutil.rmtree(final, ignore_errors=True)
        tmp.rename(final)
        (base_dir() / "current.txt").write_text(latest, encoding="utf-8")
        # keep this version and the previous one; remove older copies
        versions = sorted((p for p in base_dir().iterdir() if p.is_dir() and not p.name.endswith(".tmp")),
                          key=lambda p: _vt(p.name))
        for old in versions[:-2]:
            shutil.rmtree(old, ignore_errors=True)
        return True, f"Video-site support updated to {latest}. Restart Aziz to use it."
    except Exception as e:  # noqa: BLE001
        return False, f"Couldn't update video-site support: {e}"
    finally:
        s.close()
