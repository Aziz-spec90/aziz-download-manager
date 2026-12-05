"""Manager + bridge tests. Run:  python -m tests.test_manager"""

import tempfile
import time
from pathlib import Path

import requests

from aziz.bridge import Bridge
from aziz.engine import Status
from aziz.manager import DownloadManager
from tests import range_server as rs
from tests.test_engine import check


def wait_all(m, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        if all(d.status in (Status.COMPLETED, Status.ERROR, Status.PAUSED) for d in m.list()):
            return
        time.sleep(0.2)


def main():
    tmp = Path(tempfile.mkdtemp())
    rs.add_file("movie.mp4", 3 * 1024 * 1024)
    rs.add_file("song.mp3", 2 * 1024 * 1024)
    rs.add_file("setup.exe", 1024 * 1024)
    slow = rs.serve(throttle=0.03)
    base = f"http://127.0.0.1:{slow.server_port}"

    m = DownloadManager(tmp / "data")
    m.update_settings(download_dir=str(tmp / "dl"), max_concurrent=2)
    for n in ("movie.mp4", "song.mp3", "setup.exe"):
        m.add(f"{base}/{n}")
    time.sleep(0.5)
    check(m.active_count() == 2, f"only 2 run at once (active={m.active_count()})")
    wait_all(m)
    check(all(d.status == Status.COMPLETED for d in m.list()), "queue drains, all complete")
    check((tmp / "dl/Video/movie.mp4").exists(), "mp4 sorted into Video/")
    check((tmp / "dl/Music/song.mp3").exists(), "mp3 sorted into Music/")
    check((tmp / "dl/Programs/setup.exe").exists(), "exe sorted into Programs/")

    # restart recovery: a running download comes back queued and finishes
    rs.add_file("big.zip", 15 * 1024 * 1024)
    slower = rs.serve(throttle=0.15)
    d = m.add(f"http://127.0.0.1:{slower.server_port}/big.zip")
    time.sleep(1.2)
    m.shutdown()
    m2 = DownloadManager(tmp / "data")
    d2 = m2.get(d.id)
    check(d2.status == Status.QUEUED and d2.downloaded > 0, f"after restart: queued with {d2.downloaded} bytes kept")
    m2.schedule()
    wait_all(m2)
    check(d2.status == Status.COMPLETED, "restored download completes")
    check(Path(d2.final_path).read_bytes() == rs.FILES["big.zip"], "restored file is byte-identical")

    # delete removes the file when asked
    m2.remove(d2.id, delete_file=True)
    check(not Path(d2.final_path).exists() and m2.get(d2.id) is None, "delete with file removes it")

    # bridge security
    got = []
    b = Bridge(6899, got.append, lambda: None)
    check(b.start(), "bridge starts on 127.0.0.1")
    u = "http://127.0.0.1:6899"
    ok = requests.post(f"{u}/add", json={"url": "https://x.com/a.zip"}, headers={"X-Aziz-Client": "ext", "Origin": "chrome-extension://abc"})
    web = requests.post(f"{u}/add", json={"url": "https://x.com/a.zip"}, headers={"X-Aziz-Client": "ext", "Origin": "https://evil.com"})
    nohdr = requests.post(f"{u}/add", json={"url": "https://x.com/a.zip"})
    bad = requests.post(f"{u}/add", json={"url": "file:///etc/passwd"}, headers={"X-Aziz-Client": "ext"})
    check(ok.status_code == 200 and len(got) == 1, "extension request accepted")
    check(web.status_code == 403 and nohdr.status_code == 403, "web pages and header-less requests rejected")
    check(bad.status_code == 400, "non-http URLs rejected")
    b.stop()
    print("\nAll manager/bridge tests passed.")


if __name__ == "__main__":
    main()
