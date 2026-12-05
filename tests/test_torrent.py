"""Torrent tests with a local seeder. Run:  python -m tests.test_torrent"""

import os
import tempfile
import time
from pathlib import Path

import libtorrent as lt

from aziz.engine import Status
from aziz.manager import DownloadManager
from tests.test_engine import check

LOCAL = {"enable_dht": False, "enable_lsd": False, "enable_upnp": False, "enable_natpmp": False,
         "allow_multiple_connections_per_ip": True, "listen_interfaces": "127.0.0.1:0"}


def make_torrent(path: Path) -> bytes:
    fs = lt.file_storage()
    import warnings
    warnings.simplefilter("ignore", DeprecationWarning)
    lt.add_files(fs, str(path))
    ct = lt.create_torrent(fs, 256 * 1024)
    lt.set_piece_hashes(ct, str(path.parent))
    return lt.bencode(ct.generate())


class Seeder:
    def __init__(self, upload_limit=0):
        s = dict(LOCAL)
        s["upload_rate_limit"] = upload_limit
        self.ses = lt.session(s)
        if upload_limit:  # local peers are exempt from limits by default; include them for the test
            f = lt.ip_filter()
            f.add_rule("0.0.0.0", "255.255.255.255", 1 << lt.session.global_peer_class_id)
            self.ses.set_peer_class_filter(f)

    def seed(self, torrent: bytes, save_path: Path):
        atp = lt.add_torrent_params()
        atp.ti = lt.torrent_info(lt.bdecode(torrent))
        atp.save_path = str(save_path)
        h = self.ses.add_torrent(atp)
        end = time.time() + 20
        while not h.status().is_seeding and time.time() < end:
            time.sleep(0.1)
        return h

    @property
    def port(self):
        return self.ses.listen_port()


def drive(m, d, seeder, until, timeout=60):
    """Poll the manager and keep the download connected to the local seeder."""
    end = time.time() + timeout
    connected_handle = None
    while time.time() < end:
        m.poll()
        if d.handle is not None and d.handle.is_valid() and d.handle is not connected_handle:
            d.handle.connect_peer(("127.0.0.1", seeder.port))
            connected_handle = d.handle
        if until():
            return True
        time.sleep(0.2)
    return False


def manager(tmp):
    m = DownloadManager(tmp / "data")
    m.torrent_settings_override = LOCAL
    m.update_settings(download_dir=str(tmp / "dl"))
    return m


def main():
    tmp = Path(tempfile.mkdtemp())
    src = tmp / "src"
    (src / "Show S01").mkdir(parents=True)
    ep1 = os.urandom(3 * 1024 * 1024 + 17)
    ep2 = os.urandom(2 * 1024 * 1024)
    (src / "Show S01" / "ep1.mkv").write_bytes(ep1)
    (src / "Show S01" / "ep2.mkv").write_bytes(ep2)
    big = os.urandom(12 * 1024 * 1024)
    (src / "linux.iso").write_bytes(big)
    t_folder = make_torrent(src / "Show S01")
    t_iso = make_torrent(src / "linux.iso")

    seeder = Seeder()
    seeder.seed(t_folder, src)
    iso_handle = seeder.seed(t_iso, src)
    magnet = lt.make_magnet_uri(iso_handle)

    # 1. magnet link -> file info from peers -> full download
    m = manager(tmp)
    d = m.add_torrent(magnet=magnet)
    ok = drive(m, d, seeder, lambda: d.status == Status.COMPLETED)
    check(ok, f"magnet download completes (status={d.status} {d.error})")
    out = tmp / "dl" / "Torrents" / "linux.iso"
    check(out.exists() and out.read_bytes() == big, "magnet file is byte-identical, saved in Torrents/")

    # 2. duplicate magnet rejected
    try:
        m.add_torrent(magnet=magnet)
        check(False, "duplicate rejected")
    except ValueError:
        check(True, "adding the same torrent twice is refused")

    # 3. .torrent file with only one file selected
    from aziz.torrent import priorities_for, read_torrent_file
    info = read_torrent_file(t_folder)
    check([p.split("/")[-1].split("\\")[-1] for _, p, _ in info["files"]] == ["ep1.mkv", "ep2.mkv"],
          f"file list hides padding files ({info['num_files']} entries inside, 2 shown)")
    ep1_index = info["files"][0][0]
    d2 = m.add_torrent(torrent_bytes=t_folder, file_priorities=priorities_for(info["num_files"], {ep1_index}),
                       dest_dir=str(tmp / "picked"))
    check(d2.filename == "Show S01", f".torrent name read before connecting: {d2.filename}")
    ok = drive(m, d2, seeder, lambda: d2.status == Status.COMPLETED)
    files = {p.name for p in (tmp / "picked" / "Show S01").glob("*.mkv")}
    check(ok and (tmp / "picked/Show S01/ep1.mkv").read_bytes() == ep1, "selected file downloaded correctly")
    check("ep2.mkv" not in files, f"unselected file skipped (files on disk: {sorted(files)})")
    check(d2.size == len(ep1), "size counts only the selected file")

    # 4. pause, restart the app, resume from saved state
    m.remove(d.id, delete_file=True)
    check(not out.exists(), "delete with files removes the torrent's data")
    slow = Seeder(upload_limit=2 * 1024 * 1024)
    slow.seed(t_iso, src)
    d3 = m.add_torrent(torrent_bytes=t_iso)
    drive(m, d3, slow, lambda: d3.downloaded > 2 * 1024 * 1024, 30)
    m.shutdown()
    got = d3.downloaded
    check(0 < got < len(big), f"stopped part-way at {got} bytes")
    del m

    m2 = manager(tmp)
    d4 = m2.get(d3.id)
    import json
    saved = [x.get("status") for x in json.loads((tmp / "data" / "downloads.json").read_text())]
    check(d4 is not None and saved[-1] == Status.QUEUED and d4.status in (Status.QUEUED, *Status.ACTIVE),
          f"after restart the torrent is queued to resume ({d4 and d4.status}; saved {saved})")
    m2.schedule()
    ok = drive(m2, d4, slow, lambda: d4.status == Status.COMPLETED, 60)
    check(ok and out.read_bytes() == big, "resumed torrent completes, file is byte-identical")
    check(m2.torrent_engine().resume_file(d4).exists(), "resume data saved for fast restarts")
    m2.shutdown()
    print("\nAll torrent tests passed.")


if __name__ == "__main__":
    main()
