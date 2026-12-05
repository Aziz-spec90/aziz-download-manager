#!/usr/bin/env bash
# Builds the Windows release of Aziz Download Manager from Linux (no Windows machine needed).
#
#   needs: python3 + pip, gcc-mingw-w64-x86-64, nsis, zip, unzip
#   usage: installer/build_windows.sh [output-folder]
#
#   1. Windows Python 3.13 and an LGPL FFmpeg from conda-forge (resolved with py-rattler)
#   2. Windows wheels from PyPI (PySide6-Essentials, libtorrent, requests, yt-dlp) and Deno
#   3. Trims unused parts, adds license notices, compiles the native AzizDM.exe launcher
#   4. Packs a per-user NSIS installer, a portable zip and both browser-extension zips
#
# Output files have fixed names (AzizDM-Setup.exe, …) so that
# https://github.com/<you>/<repo>/releases/latest/download/AzizDM-Setup.exe always
# points at the newest release.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
OUT="${1:-$ROOT/dist}"
W="${WORK:-$ROOT/build-win}"
S="$W/stage/AzizDM"
VERSION="$(python3 -c "import sys; sys.path.insert(0, '$ROOT'); import aziz; print(aziz.VERSION)")"
mkdir -p "$W" "$OUT"
python3 -m pip install -q --break-system-packages py-rattler 2>/dev/null || python3 -m pip install -q py-rattler

conda_fetch() {  # conda_fetch <target> <spec>
  python3 - "$1" "$2" <<'EOF'
import asyncio, shutil, sys
from rattler import solve, install, Platform
async def main(target, spec):
    recs = await solve(["conda-forge"], [spec], platforms=["win-64", "noarch"], virtual_packages=[])
    shutil.rmtree(target, ignore_errors=True)
    await install(recs, target_prefix=target, platform=Platform("win-64"), execute_link_scripts=False, show_progress=False)
asyncio.run(main(sys.argv[1], sys.argv[2]))
EOF
}

echo "== 1/6 Windows Python 3.13 and FFmpeg (LGPL build)"
[ -f "$W/winpy/python313.dll" ] || conda_fetch "$W/winpy" "python 3.13.*"
[ -f "$W/winff/Library/bin/ffmpeg.exe" ] || conda_fetch "$W/winff" "ffmpeg * lgpl*"

echo "== 2/6 Windows packages"
rm -rf "$W/site" "$W/tools-wheels"
python3 -m pip install -q --target "$W/site" --platform win_amd64 --python-version 3.13 \
  --implementation cp --abi cp313 --only-binary=:all: \
  "PySide6-Essentials>=6.6" "requests>=2.31" "libtorrent>=2.0.9" "yt-dlp[default]"
# mutagen (an optional yt-dlp extra) is GPL-licensed and not needed: leave it out
rm -rf "$W/site/mutagen" "$W/site"/mutagen-*.dist-info "$W/site/bin"
python3 -m pip download -q --no-deps --platform win_amd64 --only-binary=:all: --python-version 3.13 \
  -d "$W/tools-wheels" deno

echo "== 3/6 Assemble"
rm -rf "$W/stage" && mkdir -p "$S/DLLs"
cp "$W/winpy/"{python.exe,pythonw.exe,python3.dll,python313.dll,LICENSE_PYTHON.txt} "$S/"
for f in vcruntime140.dll vcruntime140_1.dll msvcp140.dll msvcp140_1.dll msvcp140_2.dll \
         msvcp140_atomic_wait.dll msvcp140_codecvt_ids.dll concrt140.dll; do cp "$W/winpy/$f" "$S/"; done
for f in ffi-8.dll libbz2.dll libcrypto-3-x64.dll libssl-3-x64.dll libexpat.dll liblzma.dll \
         libmpdec-4.dll sqlite3.dll zlib.dll; do cp "$W/winpy/Library/bin/$f" "$S/"; done
for f in "$W/winpy/DLLs/"*.pyd; do
  case "$(basename "$f")" in _test*|xxlimited*|_ctypes_test.pyd|_tkinter.pyd) ;; *) cp "$f" "$S/DLLs/" ;; esac
done
cp -r "$W/winpy/Lib" "$S/Lib"
rm -rf "$S/Lib/site-packages/"* "$S/Lib/"{test,tkinter,idlelib,turtledemo,ensurepip,pydoc_data,turtle.py} "$S/Lib/venv/scripts"
cp -r "$W/site/." "$S/Lib/site-packages/"
P="$S/Lib/site-packages/PySide6"
rm -rf "$P/"*.exe "$P/"*.lib "$P/"{qml,translations,doc,include,lib,metatypes,typesystems,glue,scripts,opengl32sw.dll} \
       "$P/plugins/"{designer,qmltooling,sqldrivers,vectorimageformats,networkinformation,platforminputcontexts,generic,tls} \
       "$P/plugins/imageformats/qpdf.dll" "$P/plugins/platforms/qdirect2d.dll"
keep=" qt6core.dll qt6gui.dll qt6widgets.dll qt6svg.dll pyside6.abi3.dll msvcp140.dll msvcp140_1.dll msvcp140_2.dll vcruntime140.dll vcruntime140_1.dll "
for f in "$P/"*.dll; do b="$(basename "$f" | tr 'A-Z' 'a-z')"; [[ "$keep" == *" $b "* ]] || rm -f "$f"; done
for f in "$P/"*.pyd; do case "$(basename "$f")" in QtCore.pyd|QtGui.pyd|QtWidgets.pyd|QtSvg.pyd) ;; *) rm -f "$f" ;; esac; done
find "$S/Lib" \( -name "*.pyi" -o -name "__pycache__" \) -prune -exec rm -rf {} +
mkdir -p "$S/app"
cp -r "$ROOT/aziz" "$ROOT/main.py" "$ROOT/assets" "$S/app/"
rm -f "$S/app/assets/screenshot.png"
find "$S/app" -name "__pycache__" -prune -exec rm -rf {} +
cp -r "$ROOT/extension" "$S/extension"

# helper programs: Deno, and FFmpeg with only the DLLs it actually loads
mkdir -p "$S/tools"
unzip -q -j -o "$W/tools-wheels"/deno-*.whl '*/scripts/deno.exe' -d "$S/tools"
basename "$W/tools-wheels"/deno-*.whl | cut -d- -f2 > "$W/deno_version.txt"
python3 - "$W/winff" "$S/tools" <<'EOF'
import glob, os, shutil, subprocess, sys
prefix, dest = sys.argv[1], sys.argv[2]
binp = os.path.join(prefix, "Library", "bin")
avail = {os.path.basename(p).lower(): p for p in glob.glob(binp + "/*.dll") + glob.glob(prefix + "/*.dll")}
seen, todo = set(), [os.path.join(binp, "ffmpeg.exe"), os.path.join(binp, "ffprobe.exe")]
while todo:
    out = subprocess.run(["x86_64-w64-mingw32-objdump", "-p", todo.pop()], capture_output=True, text=True).stdout
    for line in out.splitlines():
        if "DLL Name:" in line:
            d = line.split("DLL Name:")[1].strip().lower()
            if d in avail and d not in seen and not d.startswith("api-ms-win"):
                seen.add(d)
                todo.append(avail[d])
shutil.copy(os.path.join(binp, "ffmpeg.exe"), dest)
shutil.copy(os.path.join(binp, "ffprobe.exe"), dest)
for d in seen:
    shutil.copy(avail[d], dest)
print(f"   ffmpeg + ffprobe + {len(seen)} DLLs")
EOF

cp "$ROOT/README.md" "$S/README.md"
cp "$ROOT/LICENSE" "$S/LICENSE.txt"
cp "$ROOT/PRIVACY.md" "$S/PRIVACY.md"
python3 "$HERE/gen_notices.py" "$S" "$W"
cp "$S/THIRD_PARTY_NOTICES.txt" "$ROOT/THIRD_PARTY_NOTICES.txt"

echo "== 4/6 Launcher"
x86_64-w64-mingw32-windres "$HERE/launcher.rc" -O coff -o "$W/launcher_res.o"
x86_64-w64-mingw32-gcc -municode -mwindows -O2 -s -Wall -o "$S/AzizDM.exe" "$HERE/launcher.c" "$W/launcher_res.o" -lshell32

echo "== 5/6 Installer and portable zip"
rm -f "$OUT"/AzizDM-*
makensis -V2 -DSTAGE="$S" -DVERSION="$VERSION" -DOUTFILE="$OUT/AzizDM-Setup.exe" "$HERE/AzizDM.nsi"
(cd "$W/stage" && zip -qr -9 "$OUT/AzizDM-Portable.zip" AzizDM)

echo "== 6/6 Browser extensions"
python3 "$HERE/make_extensions.py" "$OUT"
(cd "$OUT" && sha256sum AzizDM-* > SHA256SUMS.txt)
python3 - "$ROOT/CHANGELOG.md" "$VERSION" "$OUT/RELEASE_NOTES.md" <<'EOF'
import re, sys
log, ver, dest = open(sys.argv[1], encoding="utf-8").read(), sys.argv[2], sys.argv[3]
m = re.search(rf"^## {re.escape(ver)}\b.*?$(.*?)(?=^## |\Z)", log, re.M | re.S)
notes = m.group(1).strip() if m else ""
open(dest, "w", encoding="utf-8").write(f"""## Download

- **AzizDM-Setup.exe**: the installer (Windows 10/11, 64-bit). Most people want this.
- **AzizDM-Portable.zip**: no install needed. Unzip and run `AzizDM.exe`.
- **AzizDM-Extension.zip**: browser extension for Chrome, Edge and Brave (see the README for how to add it).

Windows may say "Windows protected your PC" because Aziz isn't code-signed yet: click **More info → Run anyway**.

## What's new in {ver}

{notes}

SHA-256 checksums are in `SHA256SUMS.txt`.
""")
EOF
echo "Built Aziz Download Manager $VERSION:"
ls -la "$OUT"
