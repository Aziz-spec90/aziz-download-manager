"""Write THIRD_PARTY_NOTICES.txt and a licenses/ folder for everything bundled in the Windows build.

usage: gen_notices.py <stage dir> <work dir>

Works from what is actually shipped: every DLL/EXE in the stage is traced back to
the conda-forge package it came from (via conda-meta), every Python package to
its .dist-info, and license texts are copied from the packages themselves.
"""

from __future__ import annotations

import email
import json
import shutil
import sys
from pathlib import Path

stage, work = Path(sys.argv[1]), Path(sys.argv[2])
PKG_CACHE = Path.home() / ".cache" / "rattler" / "cache" / "pkgs"
COMMON = Path("/usr/share/common-licenses")
out_dir = stage / "licenses"
shutil.rmtree(out_dir, ignore_errors=True)
out_dir.mkdir()

entries: list[tuple[str, str, str, str]] = []  # name, version, license, where to get the source


def copy_texts(name: str, files: list[Path]) -> None:
    files = [f for f in files if f.is_file()]
    if not files:
        return
    d = out_dir / name
    d.mkdir(exist_ok=True)
    for f in files:
        shutil.copy(f, d / f.name)


# ---- conda-forge packages (Python runtime and ffmpeg), only those whose files we ship
shipped = {p.name.lower() for p in stage.rglob("*") if p.suffix.lower() in (".dll", ".exe", ".pyd")}
for prefix in (work / "winpy", work / "winff"):
    for meta_file in sorted((prefix / "conda-meta").glob("*.json")):
        meta = json.loads(meta_file.read_text())
        names = {Path(f).name.lower() for f in meta.get("files", [])}
        is_python = meta["name"] == "python" and prefix.name == "winpy"
        if not (names & shipped) and not is_python:
            continue
        if any(e[0] == meta["name"] for e in entries):
            continue
        entries.append((meta["name"], meta["version"], meta.get("license", "see licenses folder"),
                        f"https://github.com/conda-forge/{meta['name']}-feedstock (built by conda-forge; "
                        f"package {Path(meta.get('url', '')).name})"))
        cache = PKG_CACHE / Path(meta.get("url", "")).name.replace(".conda", "").replace(".tar.bz2", "")
        copy_texts(meta["name"], list((cache / "info" / "licenses").rglob("*")) if (cache / "info" / "licenses").exists() else [])

# ---- Python packages
site = stage / "Lib" / "site-packages"
for di in sorted(site.glob("*.dist-info")):
    md = email.message_from_string((di / "METADATA").read_text(encoding="utf-8", errors="replace"))
    name, version = md["Name"], md["Version"]
    lic = md.get("License-Expression") or md.get("License") or ""
    if len(lic) > 80 or not lic:
        lic = next((c.split("::")[-1].strip() for c in md.get_all("Classifier") or [] if c.startswith("License ::")), lic[:80])
    home = ""
    for u in md.get_all("Project-URL") or []:
        if any(k in u.lower() for k in ("source", "repository", "code", "homepage")):
            home = u.split(",", 1)[-1].strip()
            break
    entries.append((name, version, lic, home or md.get("Home-page") or f"https://pypi.org/project/{name}/{version}/"))
    copy_texts(name, [p for p in di.rglob("*") if any(k in p.name.lower() for k in ("licen", "copying", "notice"))])

# ---- bundled programs and libraries without package metadata
deno_v = (work / "deno_version.txt").read_text().strip() if (work / "deno_version.txt").exists() else ""
entries += [
    ("Deno", deno_v, "MIT", "https://github.com/denoland/deno (its third-party notices are listed in that repository)"),
    ("Qt 6 (inside PySide6)", "", "LGPL-3.0-only",
     "https://download.qt.io/official_releases/qt/ and https://download.qt.io/official_releases/QtForPython/"),
]
(out_dir / "Deno").mkdir(exist_ok=True)
(out_dir / "Deno" / "LICENSE.md").write_text("""MIT License

Copyright 2018-2026 the Deno authors

Permission is hereby granted, free of charge, to any person obtaining a copy of
this software and associated documentation files (the "Software"), to deal in
the Software without restriction, including without limitation the rights to
use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of
the Software, and to permit persons to whom the Software is furnished to do so,
subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS
FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER
IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN
CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
""")
(out_dir / "libtorrent").mkdir(exist_ok=True)
(out_dir / "libtorrent" / "LICENSE").write_text("""Copyright (c) 2003-2024, Arvid Norberg
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions
are met:

    * Redistributions of source code must retain the above copyright
      notice, this list of conditions and the following disclaimer.
    * Redistributions in binary form must reproduce the above copyright
      notice, this list of conditions and the following disclaimer in
      the documentation and/or other materials provided with the distribution.
    * Neither the name of the author nor the names of its
      contributors may be used to endorse or promote products derived
      from this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT OWNER OR CONTRIBUTORS BE
LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
POSSIBILITY OF SUCH DAMAGE.
""")
texts = out_dir / "_full-license-texts"
texts.mkdir()
for n in ("LGPL-2.1", "LGPL-3", "GPL-2", "GPL-3", "Apache-2.0", "MPL-2.0"):
    if (COMMON / n).exists():
        shutil.copy(COMMON / n, texts / f"{n}.txt")

# the libtorrent wheel has no license file of its own: point its entry at the upstream project
entries = [(n, v, ("BSD-3-Clause" if n == "libtorrent" else l), ("https://github.com/arvidn/libtorrent" if n == "libtorrent" else src))
           for n, v, l, src in entries]

# ---- the summary
w = max(len(e[0]) for e in entries)
lines = [
    "Aziz Download Manager - third-party software notices",
    "=" * 54,
    "",
    "Aziz Download Manager is free software under the MIT License (see LICENSE.txt).",
    "It includes the programs and libraries listed below, each under its own license.",
    "The license texts are in the 'licenses' folder next to this file.",
    "",
    "LGPL components (Qt/PySide6, FFmpeg, LAME, mpg123, GLib, Cairo, Pango, librsvg,",
    "libiconv and others marked LGPL below) are used unmodified as separate DLLs or",
    "programs. You may replace them with your own builds. Their complete source code is",
    "available from the links below. If a link stops working, open an issue on Aziz",
    "Download Manager's GitHub page and we will provide the source code for at least",
    "three years after the release you received.",
    "",
    "FFmpeg is built without GPL components (LGPL configuration, from conda-forge).",
    "",
    f"{'Component':<{w}}  {'Version':<14}  License / where to get the source",
    f"{'-' * w}  {'-' * 14}  {'-' * 40}",
]
for name, ver, lic, src in sorted(entries, key=lambda e: e[0].lower()):
    lines.append(f"{name:<{w}}  {ver:<14}  {lic}")
    lines.append(f"{'':<{w}}  {'':<14}  {src}")
(stage / "THIRD_PARTY_NOTICES.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

gpl_only = [e for e in entries if "GPL" in e[2] and "LGPL" not in e[2] and "OR" not in e[2] and "or" not in e[2]]
print(f"notices: {len(entries)} components, {sum(1 for _ in out_dir.rglob('*') if _.is_file())} license files")
if gpl_only:
    print("WARNING: GPL-only components shipped:", [e[0] for e in gpl_only])
