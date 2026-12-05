"""File-type detection tests. Run:  python -m tests.test_filetype"""

import os
import tempfile
from pathlib import Path

from aziz import filetype
from aziz.engine import Download, Status
from tests import range_server as rs
from tests.test_engine import check, run

MP4 = b"\x00\x00\x00\x20ftypisom\x00\x00\x02\x00isomiso2avc1mp41" + os.urandom(3 * 1024 * 1024)
M4A = b"\x00\x00\x00\x20ftypM4A \x00\x00\x00\x00M4A mp42isom" + os.urandom(500_000)
MP3 = b"ID3\x04\x00\x00\x00\x00\x00\x00" + os.urandom(2 * 1024 * 1024)
ZIP = b"PK\x03\x04" + os.urandom(300_000)
MKV = b"\x1a\x45\xdf\xa3\x9f\x42\x86\x81\x01\x42\xf7\x81\x01\x42\x82\x88matroska" + os.urandom(1000)
WEBM = b"\x1a\x45\xdf\xa3\x9f\x42\x86\x81\x01\x42\x82\x84webm" + os.urandom(1000)
HTML = b"<!DOCTYPE html><html><head><title>Sign in</title></head><body>Please log in</body></html>"
M3U8 = b"#EXTM3U\n#EXT-X-VERSION:3\n#EXTINF:10,\nseg0.ts\n"


def serve(name, data, ctype=None):
    rs.FILES[name] = data
    if ctype:
        rs.CTYPES[name] = ctype


def main():
    # unit checks of the byte sniffer
    for data, want in [(MP4, "mp4"), (M4A, "m4a"), (MP3, "mp3"), (ZIP, "zip"), (MKV, "mkv"), (WEBM, "webm"),
                       (b"RIFF\x00\x00\x00\x00WAVEfmt ", "wav"), (b"%PDF-1.7", "pdf"), (b"MZ\x90\x00", "exe"),
                       (b"\xff\xfb\x90\x64" + bytes(100), "mp3"), (b"OggS\x00\x02", "ogg"), (HTML, "html")]:
        check(filetype.sniff(data) == want, f"recognises {want} from its first bytes")

    tmp = Path(tempfile.mkdtemp())
    srv = rs.serve()
    base = f"http://127.0.0.1:{srv.server_port}"

    def dl(path, **kw):
        return run(Download(f"{base}/{path}", dest_dir=str(tmp), connections=4, **kw))

    serve("videoplayback", MP4, "video/mp4")
    d = dl("videoplayback?id=1&sig=abc")
    check(d.status == Status.COMPLETED and d.filename == "videoplayback.mp4",
          f"video link without extension -> {d.filename}")
    check(Path(d.final_path).read_bytes() == MP4, "video content intact")

    serve("stream/12345", MP3, "application/octet-stream")
    d = dl("stream/12345")
    check(d.filename == "12345.mp3", f"song sent as generic binary is recognised -> {d.filename}")

    serve("download.php", ZIP, "application/octet-stream")
    d = dl("download.php?file=7")
    check(d.filename == "download.zip", f".php link gets the real extension -> {d.filename}")

    serve("track", os.urandom(200_000), "audio/mpeg")
    d = dl("track")
    check(d.filename == "track.mp3", f"falls back to the server's Content-Type -> {d.filename}")

    serve("song.mp3", ZIP, "application/octet-stream")
    d = dl("song.mp3")
    check(d.filename == "song.mp3", "a name that already has a real extension is kept")

    serve("get/movie", M4A)
    d = dl("get/movie", filename="My song")
    check(d.filename == "My song.m4a", f"name typed without extension gets one -> {d.filename}")

    serve("file/abc", HTML, "text/html; charset=utf-8")
    d = dl("file/abc")
    check(d.status == Status.ERROR and "web page" in d.error, f"login page is not saved as the file: {d.error[:60]}…")
    check(not any(tmp.glob("abc*")), "no junk file left behind")

    serve("live/index", M3U8, "application/vnd.apple.mpegurl")
    d = dl("live/index")
    check(d.status == Status.ERROR and "streaming" in d.error, "streaming playlist gives a clear message")

    # repair: simulate files saved by the old version (no extension), then restart the app
    from aziz.manager import DownloadManager
    data = tmp / "data"
    m = DownloadManager(data)
    old = []
    for name, content in (("videoplayback", MP4), ("12345", MP3), ("file", HTML)):
        p = tmp / "old" / name
        p.parent.mkdir(exist_ok=True)
        p.write_bytes(content)
        d = m.add(f"{base}/x/{name}", start=False)
        d.status, d.final_path, d.filename, d.probed = Status.COMPLETED, str(p), name, True
        old.append(d)
    m.save()
    m2 = DownloadManager(data)
    broken = m2.files_missing_type()
    check(sorted(e for _, e in broken) == ["html", "mp3", "mp4"], f"finds the 3 old files without a type: {sorted(e for _, e in broken)}")
    for d, ext in broken:
        m2.fix_file_type(d, ext)
    check((tmp / "old/videoplayback.mp4").exists() and (tmp / "old/12345.mp3").exists(), "old files renamed to .mp4 / .mp3")
    check(not DownloadManager(data).files_missing_type(), "after repair nothing is left to fix (also after restart)")

    print("\nAll file-type tests passed.")


if __name__ == "__main__":
    main()
