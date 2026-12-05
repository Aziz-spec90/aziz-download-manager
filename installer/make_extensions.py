"""Package the browser extension two ways:
  AzizDM-Extension.zip              full version, for people loading it from GitHub
  AzizDM-Extension-ChromeStore.zip  Chrome Web Store version: ordinary downloads only, no video-site features
usage: make_extensions.py <output dir>
"""
import json
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

src = Path(__file__).resolve().parent.parent / "extension"
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)


def pack(folder: Path, dest: Path) -> None:
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(folder.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(folder).as_posix())


pack(src, out / "AzizDM-Extension.zip")

with tempfile.TemporaryDirectory() as t:
    store = Path(t) / "ext"
    shutil.copytree(src, store)
    bg = store / "background.js"
    bg.write_text(bg.read_text().replace("const STORE_BUILD = false;", "const STORE_BUILD = true;"))
    html = store / "popup.html"
    html.write_text(re.sub(r"<!--VIDEO-->.*?<!--/VIDEO-->", "", html.read_text(), flags=re.S))
    man = json.loads((store / "manifest.json").read_text())
    man["description"] = ("Sends your browser downloads to the Aziz Download Manager desktop app "
                          "for faster, resumable downloads.")
    man["permissions"] = [p for p in man["permissions"] if p != "tabs"]  # only needed for video pages
    (store / "manifest.json").write_text(json.dumps(man, indent=2))
    assert "STORE_BUILD = true" in bg.read_text() and 'id="grab"' not in html.read_text()
    pack(store, out / "AzizDM-Extension-ChromeStore.zip")
print("extensions packed")
