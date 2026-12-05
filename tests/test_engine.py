"""Engine tests. Run from the project folder:  python -m tests.test_engine"""

import hashlib
import tempfile
import time
from pathlib import Path

from aziz.engine import Download, RateLimiter, Status
from tests import range_server as rs


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def run(dl: Download, timeout=60):
    dl.start()
    dl.wait(timeout)
    return dl


def check(cond, msg):
    print(("PASS  " if cond else "FAIL  ") + msg)
    if not cond:
        raise SystemExit(1)


def main():
    tmp = Path(tempfile.mkdtemp())
    big = rs.add_file("big.bin", 20 * 1024 * 1024 + 123)
    small = rs.add_file("small.txt", 5000)
    srv = rs.serve()
    base = f"http://127.0.0.1:{srv.server_port}"

    # 1. multi-connection download
    dl = run(Download(f"{base}/big.bin", dest_dir=str(tmp), connections=8))
    out = Path(dl.final_path)
    check(dl.status == Status.COMPLETED, f"multi-connection download completes ({dl.error})")
    check(out.read_bytes() == big, "multi-connection file is byte-identical")
    check(len(dl.segments) >= 8, f"file was split into {len(dl.segments)} segments")

    # 2. same name again -> auto rename
    dl2 = run(Download(f"{base}/big.bin", dest_dir=str(tmp), connections=4))
    check(Path(dl2.final_path).name == "big (1).bin", f"name clash renamed to {Path(dl2.final_path).name}")

    # 3. Content-Disposition file name
    dl3 = run(Download(f"{base}/cd/small.txt", dest_dir=str(tmp)))
    check(dl3.filename == "résumé file.bin", f"Content-Disposition name parsed: {dl3.filename}")
    check(Path(dl3.final_path).read_bytes() == small, "small file correct")

    # 4. pause + resume (also through save/load)
    slow = rs.serve(throttle=0.05)
    url = f"http://127.0.0.1:{slow.server_port}/big.bin"
    d = Download(url, dest_dir=str(tmp / "resume"), connections=6)
    d.start()
    time.sleep(1.0)
    d.pause()
    d.wait(10)
    got = d.downloaded
    check(d.status == Status.PAUSED and 0 < got < len(big), f"paused at {got} bytes")
    restored = Download.from_dict(d.to_dict())
    run(restored)
    check(restored.status == Status.COMPLETED, f"resumed download completes ({restored.error})")
    check(Path(restored.final_path).read_bytes() == big, "resumed file is byte-identical")

    # 5. server without range support -> single connection
    norange = rs.serve(ranges=False)
    d5 = run(Download(f"http://127.0.0.1:{norange.server_port}/big.bin", dest_dir=str(tmp / "nr"), connections=8))
    check(d5.status == Status.COMPLETED and not d5.resumable, "no-range server falls back to one connection")
    check(Path(d5.final_path).read_bytes() == big, "single-connection file is byte-identical")

    # 6. flaky server: random dropped connections are retried
    flaky = rs.serve(drop_rate=0.02)
    d6 = Download(f"http://127.0.0.1:{flaky.server_port}/big.bin", dest_dir=str(tmp / "flaky"), connections=8)
    d6.max_retries = 50
    run(d6, 120)
    check(d6.status == Status.COMPLETED, f"flaky server download completes ({d6.error})")
    check(Path(d6.final_path).read_bytes() == big, "flaky download is byte-identical")

    # 7. 404 -> clear error
    d7 = run(Download(f"{base}/missing.bin", dest_dir=str(tmp)))
    check(d7.status == Status.ERROR and "404" in d7.error, f"404 reported: {d7.error}")

    # 8. speed limit ~2 MiB/s on a 4 MiB file should take ~2 s
    rs.add_file("four.bin", 4 * 1024 * 1024)
    lim = RateLimiter(2 * 1024 * 1024)
    d8 = Download(f"{base}/four.bin", dest_dir=str(tmp / "lim"), connections=4)
    d8.limiter = lim
    t = time.monotonic()
    run(d8)
    el = time.monotonic() - t
    check(d8.status == Status.COMPLETED and 1.4 < el < 3.5, f"speed limit respected ({el:.2f}s for 4 MiB at 2 MiB/s)")

    print("\nAll engine tests passed.")


if __name__ == "__main__":
    main()
