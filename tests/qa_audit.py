"""QA audit: real-world download scenarios, run through the app's normal add() path.

Run:  python -m tests.qa_audit            (prints a PASS/FAIL table, exit code = failures)
      python -m tests.qa_audit signed     (run scenarios whose name contains "signed")
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

from aziz.engine import Status
from aziz.manager import DownloadManager
from tests import qa_server as qs

FFPROBE = shutil.which("ffprobe")
RESULTS: list[tuple[str, bool, str]] = []
BASE = ""
TMP = Path(tempfile.mkdtemp(prefix="aziz-qa-"))


def media_duration(path: Path) -> float:
    if not FFPROBE or not path or not Path(path).exists():
        return 0.0
    out = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True).stdout
    try:
        return float(json.loads(out)["format"]["duration"])
    except (KeyError, ValueError):
        return 0.0


def new_manager(name: str, **settings) -> DownloadManager:
    m = DownloadManager(TMP / name / "data")
    settings.setdefault("max_retries", 3)
    m.update_settings(download_dir=str(TMP / name / "dl"), **settings)
    return m


def wait(m: DownloadManager, d, timeout=60, until=None):
    """Wait until the download (looked up by id: it may be handed to the video engine) finishes."""
    end = time.time() + timeout
    cur = d
    while time.time() < end:
        m.poll()
        cur = m.get(d.id) or cur
        if (until() if until else cur.status in (Status.COMPLETED, Status.ERROR)):
            return cur
        time.sleep(0.1)
    return cur


def scenario(fn):
    def run():
        name = fn.__name__.replace("s_", "")
        t = time.time()
        try:
            ok, detail = fn()
        except Exception as e:  # noqa: BLE001
            ok, detail = False, f"crashed: {e.__class__.__name__}: {e}"
            traceback.print_exc(limit=3)
        RESULTS.append((name, ok, f"{detail} [{time.time() - t:.1f}s]"))
        print(("PASS " if ok else "FAIL ") + f"{name:28} {detail}", flush=True)
    run.__name__ = fn.__name__
    return run


def final(d) -> Path | None:
    return Path(d.final_path) if getattr(d, "final_path", None) else None


# ------------------------------------------------------------------ video sites
@scenario
def s_youtube_link_recognised():
    m = new_manager("yt")
    d = m.add("https://www.youtube.com/watch?v=dQw4w9WgXcQ", start=False)
    kind = getattr(d, "kind", "http")
    return kind == "media", f"YouTube link handled as '{kind}' download (should be a video-site download)"


@scenario
def s_page_with_video():
    m = new_manager("page")
    d = m.add(f"{BASE}/page/video")
    d = wait(m, d, 60)
    f = final(d)
    dur = media_duration(f)
    return (d.status == Status.COMPLETED and dur > 25,
            f"status={d.status} file={f.name if f else None} duration={dur:.0f}s {d.error[:80]}")


@scenario
def s_hls_page():
    m = new_manager("hlspage")
    d = m.add(f"{BASE}/page/hls")
    d = wait(m, d, 90)
    f = final(d)
    dur = media_duration(f)
    return (d.status == Status.COMPLETED and dur > 25 and f.suffix == ".mp4",
            f"status={d.status} file={f.name if f else None} duration={dur:.0f}s {d.error[:80]}")


@scenario
def s_hls_direct_link():
    m = new_manager("hls")
    d = m.add(f"{BASE}/media/hls/index.m3u8")
    d = wait(m, d, 90)
    f = final(d)
    dur = media_duration(f)
    return (d.status == Status.COMPLETED and dur > 25,
            f"status={d.status} file={f.name if f else None} duration={dur:.0f}s {d.error[:80]}")


@scenario
def s_hls_encrypted():
    m = new_manager("hlsenc")
    d = m.add(f"{BASE}/page/hlsenc")
    d = wait(m, d, 90)
    f = final(d)
    dur = media_duration(f)
    return (d.status == Status.COMPLETED and dur > 25,
            f"status={d.status} file={f.name if f else None} duration={dur:.0f}s {d.error[:80]}")


@scenario
def s_page_without_media():
    m = new_manager("nomedia")
    d = m.add(f"{BASE}/page/nothing")
    d = wait(m, d, 60)
    msg = d.error.lower()
    return (d.status == Status.ERROR and ("no video" in msg or "web page" in msg) and not any((TMP / "nomedia" / "dl").rglob("*.*")),
            f"status={d.status} error='{d.error[:90]}'")


def streams(path: Path) -> list[str]:
    if not FFPROBE or not path or not Path(path).exists():
        return []
    out = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "stream=codec_type,height", "-of", "json", str(path)],
                         capture_output=True, text=True).stdout
    return [f"{s['codec_type']}{s.get('height', '')}" for s in json.loads(out).get("streams", [])]


@scenario
def s_separate_video_and_audio_joined():
    m = new_manager("merge")
    d = m.add(f"{BASE}/media/multi/master.m3u8")
    d = wait(m, d, 120)
    st = streams(final(d))
    return (d.status == Status.COMPLETED and "video720" in st and "audio" in st and final(d).suffix == ".mp4",
            f"status={d.status} file={final(d).name if final(d) else None} streams={st} {d.error[:60]}")


@scenario
def s_quality_choice_360p():
    m = new_manager("q360")
    d = m.add(f"{BASE}/media/multi/master.m3u8", quality="360")
    d = wait(m, d, 120)
    st = streams(final(d))
    return d.status == Status.COMPLETED and "video360" in st and "audio" in st, f"streams={st} {d.error[:60]}"


@scenario
def s_audio_only_mp3():
    m = new_manager("mp3")
    d = m.add(f"{BASE}/page/video", quality="mp3")
    d = wait(m, d, 120)
    f = final(d)
    st = streams(f)
    return (d.status == Status.COMPLETED and f.suffix == ".mp3" and st == ["audio"] and media_duration(f) > 25
            and "Music" in str(f), f"file={f} streams={st} {d.error[:60]}")


@scenario
def s_video_pause_and_resume():
    qs.STATE["media_throttle"] = 0.05
    try:
        m = new_manager("vpause")
        d = m.add(f"{BASE}/page/hls")
        d = wait(m, d, 30, until=lambda: (m.get(d.id).downloaded > 300_000))
        m.pause(d.id)
        d.wait(15)
        paused = d.status == Status.PAUSED
        got = d.downloaded
        m.resume(d.id)
        d = wait(m, d, 180)
        dur = media_duration(final(d))
        return paused and d.status == Status.COMPLETED and dur > 25, f"paused={paused} at {got // 1024} KB, then {d.status}, {dur:.0f}s {d.error[:60]}"
    finally:
        qs.STATE["media_throttle"] = 0.0


@scenario
def s_page_with_two_videos():
    m = new_manager("multi")
    d = m.add(f"{BASE}/page/multi")
    d = wait(m, d, 120)
    files = sorted((TMP / "multi" / "dl").rglob("*.mp4"))
    durs = sorted(round(media_duration(f)) for f in files)
    return d.status == Status.COMPLETED and durs == [8, 30], f"{d.status}: files {[f.name for f in files]} durations {durs} note='{d.notice}'"


@scenario
def s_no_stray_number_in_name():
    m = new_manager("name")
    d = m.add(f"{BASE}/page/video")
    d = wait(m, d, 60)
    return final(d) is not None and final(d).name == "Holiday Clip.mp4", f"saved as {final(d).name if final(d) else None}"


@scenario
def s_playlist_split_into_downloads():
    from aziz import media as md
    m = new_manager("playlist")
    pl = m.add_media(f"{BASE}/page/video", playlist=True, start=False)
    # what a YouTube playlist produces: linked entries -> one download per video, in place
    m._expand_playlist(pl, [{"url": f"{BASE}/page/video", "title": "Holiday Clip"},
                            {"url": f"{BASE}/page/hls", "title": "Live Lecture"}])
    m.schedule()
    end = time.time() + 120
    while time.time() < end and not all(x.status in (Status.COMPLETED, Status.ERROR) for x in m.list()):
        time.sleep(0.2)
    items = m.list()
    durs = [round(media_duration(final(x))) for x in items]
    return (len(items) == 2 and all(isinstance(x, md.MediaDownload) for x in items) and durs == [30, 30],
            f"{len(items)} downloads {[x.display_name for x in items]} durations {durs}")


@scenario
def s_youtube_unreachable_message():
    m = new_manager("ytoffline")
    d = m.add("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    d = wait(m, d, 120)
    msg = d.error
    return d.status == Status.ERROR and "internet" in msg.lower(), f"message: '{msg[:100]}'"


@scenario
def s_video_support_selfcheck():
    from aziz import media as md
    diag = md.diagnostics()
    bad = [k for k, (ok, _) in diag.items() if not ok]
    return not bad, "all pieces working" if not bad else f"broken: {bad}"


@scenario
def s_updater_installs_newer_ytdlp():
    from aziz import updater
    real = updater.bundled_version
    updater.bundled_version = lambda: "2025.01.01"  # pretend the bundled yt-dlp is old
    try:
        ok, msg = updater.update(force=True)
        active = updater.active_dir()
        out = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, r'{active}'); import yt_dlp, yt_dlp_ejs; "
                              "print(yt_dlp.__file__, yt_dlp.version.__version__)"], capture_output=True, text=True).stdout.strip()
        good = ok and active is not None and str(active) in out
        return good, f"{msg} -> loads from update folder: {str(active) in out}"
    finally:
        updater.bundled_version = real


# ------------------------------------------------------------------ links & servers
@scenario
def s_signed_link_expires_during_pause():
    qs.FILES["setup.exe"] = os.urandom(6 * 1024 * 1024)
    qs.STATE["expire"] = 3.0
    m = new_manager("signed")
    d = m.add(f"{BASE}/signed/start/setup.exe?throttle=0.15")
    time.sleep(1.2)
    m.pause(d.id)
    d.wait(5)
    got = d.downloaded
    time.sleep(4)  # the signed URL expires while paused
    m.resume(d.id)
    d = wait(m, d, 60)
    ok = 0 < got < len(qs.FILES["setup.exe"]) and d.status == Status.COMPLETED and final(d).read_bytes() == qs.FILES["setup.exe"]
    return ok, f"paused at {got // 1024} KB; after resume: status={d.status} {d.error[:90]}"


@scenario
def s_server_allows_2_connections():
    qs.FILES["big.zip"] = os.urandom(8 * 1024 * 1024)
    m = new_manager("limited", connections=8)
    d = m.add(f"{BASE}/limited/big.zip")
    d = wait(m, d, 90)
    ok = d.status == Status.COMPLETED and final(d).read_bytes() == qs.FILES["big.zip"]
    return ok, f"status={d.status} {d.error[:100]}"


@scenario
def s_rate_limited_429():
    qs.FILES["doc.pdf"] = b"%PDF-1.7\n" + os.urandom(3 * 1024 * 1024)
    m = new_manager("ratelimit")
    d = m.add(f"{BASE}/ratelimit/doc.pdf")
    d = wait(m, d, 60)
    ok = d.status == Status.COMPLETED and final(d).read_bytes() == qs.FILES["doc.pdf"]
    return ok, f"status={d.status} {d.error[:100]}"


@scenario
def s_gzip_misconfigured_server():
    qs.FILES["data.bin"] = os.urandom(3 * 1024 * 1024)
    m = new_manager("gzip")
    d = m.add(f"{BASE}/gzip/data.bin")
    d = wait(m, d, 60)
    ok = d.status == Status.COMPLETED and final(d).read_bytes() == qs.FILES["data.bin"]
    return ok, f"status={d.status} {d.error[:100]}"


@scenario
def s_file_changed_while_paused():
    qs.FILES["app.zip"] = b"PK\x03\x04" + os.urandom(6 * 1024 * 1024)
    qs.STATE["version"] = 1
    m = new_manager("changing")
    d = m.add(f"{BASE}/changing/app.zip")
    time.sleep(1.0)
    m.pause(d.id)
    d.wait(5)
    qs.STATE["version"] = 2  # the site published a new version
    m.resume(d.id)
    d = wait(m, d, 60)
    new = qs.FILES["app.zip"][::-1] + b"extra"
    if d.status == Status.COMPLETED:
        data = final(d).read_bytes()
        ok = data == new
        detail = "restarted and got the new version" if ok else "MIXED old+new bytes: corrupted file"
    else:
        ok = "changed" in d.error.lower()
        detail = f"error: {d.error[:90]}"
    qs.STATE["version"] = 1
    return ok, detail


@scenario
def s_login_required():
    qs.FILES["private.mp4"] = b"\x00\x00\x00\x20ftypisom" + os.urandom(1024 * 1024)
    m = new_manager("cookie")
    d = m.add(f"{BASE}/cookie/private.mp4")
    d = wait(m, d, 30)
    no_cookie_ok = d.status == Status.ERROR and "sign" in d.error.lower()
    d2 = m.add(f"{BASE}/cookie/private.mp4", headers={"Cookie": "session=ok"})
    d2 = wait(m, d2, 30)
    with_cookie_ok = d2.status == Status.COMPLETED and final(d2).read_bytes() == qs.FILES["private.mp4"]
    return no_cookie_ok and with_cookie_ok, f"without cookie: '{d.error[:60]}'; with cookie: {d2.status}"


@scenario
def s_server_rejects_ranges_416():
    qs.FILES["r416.iso"] = os.urandom(2 * 1024 * 1024)
    m = new_manager("r416")
    d = m.add(f"{BASE}/range416/r416.iso")
    d = wait(m, d, 30)
    ok = d.status == Status.COMPLETED and final(d).read_bytes() == qs.FILES["r416.iso"]
    return ok, f"status={d.status} {d.error[:100]}"


@scenario
def s_inconsistent_range_support():
    qs.FILES["inc.7z"] = b"7z\xbc\xaf\x27\x1c" + os.urandom(4 * 1024 * 1024)
    m = new_manager("inconsistent")
    d = m.add(f"{BASE}/inconsistent/inc.7z")
    d = wait(m, d, 30)
    ok = d.status == Status.COMPLETED and final(d).read_bytes() == qs.FILES["inc.7z"]
    return ok, f"status={d.status} {d.error[:100]}"


@scenario
def s_slow_server():
    qs.FILES["slow.txt"] = b"hello " * 1000
    m = new_manager("slow")
    d = m.add(f"{BASE}/slow/slow.txt")
    d = wait(m, d, 60)
    return d.status == Status.COMPLETED, f"status={d.status} {d.error[:80]}"


@scenario
def s_bangla_filename():
    qs.FILES["r.pdf"] = b"%PDF-1.4\n" + os.urandom(20000)
    m = new_manager("bangla")
    d = m.add(f"{BASE}/cd/r.pdf?name=" + "প্রতিবেদন ২০২৬.pdf")
    d = wait(m, d, 30)
    return final(d) is not None and final(d).name == "প্রতিবেদন ২০২৬.pdf", f"saved as {final(d).name if final(d) else None}"


@scenario
def s_empty_file():
    qs.FILES["empty.txt"] = b""
    m = new_manager("empty")
    d = m.add(f"{BASE}/file/empty.txt")
    d = wait(m, d, 30)
    ok = d.status == Status.COMPLETED and final(d).exists() and final(d).stat().st_size == 0
    return ok, f"status={d.status} {d.error[:80]}"


@scenario
def s_tiny_file():
    qs.FILES["tiny.txt"] = b"0123456789"
    m = new_manager("tiny")
    d = m.add(f"{BASE}/file/tiny.txt")
    d = wait(m, d, 30)
    ok = d.status == Status.COMPLETED and final(d).read_bytes() == b"0123456789"
    return ok, f"status={d.status} {d.error[:80]}"


@scenario
def s_server_always_drops():
    qs.FILES["broken.zip"] = b"PK\x03\x04" + os.urandom(2 * 1024 * 1024)
    m = new_manager("drop", max_retries=2)
    d = m.add(f"{BASE}/drop/broken.zip")
    t = time.time()
    d = wait(m, d, 120)
    el = time.time() - t
    return d.status == Status.ERROR and el < 60, f"gave up after {el:.0f}s: '{d.error[:80]}'"


@scenario
def s_cannot_write_folder():
    qs.FILES["w.zip"] = b"PK\x03\x04" + os.urandom(10000)
    m = new_manager("nowrite")
    blocker = TMP / "nowrite" / "blocked"
    blocker.parent.mkdir(parents=True, exist_ok=True)
    blocker.write_text("I am a file, not a folder")
    d = m.add(f"{BASE}/file/w.zip", dest_dir=str(blocker / "sub"))
    d = wait(m, d, 30)
    msg = d.error.lower()
    friendly = "errno" not in msg and ("folder" in msg or "save" in msg)
    return d.status == Status.ERROR and friendly, f"error='{d.error[:100]}'"


@scenario
def s_pause_while_connecting():
    qs.FILES["pc.bin"] = os.urandom(2 * 1024 * 1024)
    m = new_manager("pausecon")
    d = m.add(f"{BASE}/slow/pc.bin")
    time.sleep(0.3)
    m.pause(d.id)
    d.wait(10)
    paused = d.status == Status.PAUSED
    m.resume(d.id)
    d = wait(m, d, 30)
    return paused and d.status == Status.COMPLETED, f"paused={paused} then {d.status} {d.error[:60]}"


@scenario
def s_delete_while_downloading():
    qs.FILES["del.bin"] = os.urandom(8 * 1024 * 1024)
    m = new_manager("delete")
    d = m.add(f"{BASE}/file/del.bin?throttle=0.3")
    time.sleep(1.0)
    part = Path(d.final_path + ".azpart") if d.final_path else None
    m.remove(d.id)
    time.sleep(0.5)
    left = [p.name for p in (TMP / "delete" / "dl").rglob("*") if p.is_file()]
    return not left, f"files left behind: {left}"


@scenario
def s_speed_limit_live_change():
    qs.FILES["lim.bin"] = os.urandom(6 * 1024 * 1024)
    m = new_manager("limit", speed_limit_kbps=512)
    d = m.add(f"{BASE}/file/lim.bin")
    time.sleep(2)
    slow = d.downloaded
    m.update_settings(speed_limit_kbps=0)
    d = wait(m, d, 30)
    return slow < 1.6 * 1024 * 1024 and d.status == Status.COMPLETED, f"{slow // 1024} KB in 2 s at 512 KB/s, then {d.status}"


def main():
    global BASE
    srv = qs.serve()
    BASE = f"http://127.0.0.1:{srv.server_port}"
    only = sys.argv[1] if len(sys.argv) > 1 else ""
    for fn in [v for k, v in globals().items() if k.startswith("s_")]:
        if only in fn.__name__:
            fn()
    fails = [r for r in RESULTS if not r[1]]
    print(f"\n{len(RESULTS) - len(fails)}/{len(RESULTS)} scenarios passed")
    return len(fails)


if __name__ == "__main__":
    sys.exit(main())
