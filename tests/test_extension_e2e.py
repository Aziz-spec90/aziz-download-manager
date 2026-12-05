"""End-to-end test of the real browser extension in Chrome, talking to the real Aziz engine.

Run:  python -m tests.test_extension_e2e      (needs Chrome for Testing + Playwright)
"""

import asyncio
import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path

from playwright.async_api import async_playwright

from aziz.bridge import Bridge, headers_from_extension
from aziz.engine import Status
from aziz.manager import DownloadManager
from tests import qa_server as qs
from tests.qa_audit import media_duration
from tests.test_engine import check

EXT = os.environ.get("AZIZ_EXT") or str(Path(__file__).resolve().parent.parent / "extension")
STORE = os.environ.get("AZIZ_STORE") == "1"  # testing the Chrome Web Store build: no video features
MP4 = b"\x00\x00\x00\x20ftypisom\x00\x00\x02\x00isomiso2avc1mp41" + os.urandom(2 * 1024 * 1024)


def main():
    tmp = Path(tempfile.mkdtemp())
    srv = qs.serve()
    base = f"http://127.0.0.1:{srv.server_port}"
    qs.FILES["videoplayback"] = MP4
    qs.FILES["setup.exe"] = b"MZ" + os.urandom(500_000)

    m = DownloadManager(tmp / "data")
    m.update_settings(download_dir=str(tmp / "aziz"))
    received = []

    def on_add(data):  # what the window does with "Show the Add dialog" turned off
        received.append(data)
        h = headers_from_extension(data)
        if data.get("media"):
            m.add_media(data["url"], None, None, h)
        else:
            m.add(data["url"], data.get("filename") or None, None, None, h)

    bridge = Bridge(6801, on_add, lambda: None)
    check(bridge.start(), "Aziz bridge listening on port 6801")

    async def run():
        async with async_playwright() as p:
            browser_dl = tmp / "browser-downloads"
            browser_dl.mkdir()
            prof = tmp / "profile"
            (prof / "Default").mkdir(parents=True)
            (prof / "Default" / "Preferences").write_text(json.dumps(
                {"download": {"default_directory": str(browser_dl), "prompt_for_download": False}}))
            sock = socket.socket(); sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]; sock.close()
            # a normal Chrome (not driven by Playwright's download handling), like the user's browser
            chrome = subprocess.Popen([shutil.which("google-chrome"), "--headless=new", f"--remote-debugging-port={port}",
                                       f"--user-data-dir={prof}", "--no-first-run", "--no-default-browser-check",
                                       f"--disable-extensions-except={EXT}", f"--load-extension={EXT}", "about:blank"],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for _ in range(50):
                try:
                    browser = await p.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
                    break
                except Exception:
                    await asyncio.sleep(0.2)
            ctx = browser.contexts[0]
            # Playwright normally intercepts downloads; give them back to Chrome so extensions see them as usual
            cdp = await browser.new_browser_cdp_session()
            await cdp.send("Browser.setDownloadBehavior", {"behavior": "default"})
            sw = None
            for _ in range(75):
                sw = next((w for w in ctx.service_workers if w.url.endswith("/background.js")), None)
                if sw and await sw.evaluate("typeof sendToAziz") == "function":
                    break
                await asyncio.sleep(0.2)
            check(True, f"extension loaded ({sw.url.split('/')[2][:8]}…)")
            await ctx.add_cookies([{"name": "session", "value": "ok", "domain": "127.0.0.1", "path": "/"}])
            page = await ctx.new_page()
            await page.goto(f"{base}/page/nothing")

            # 1. click a link to a video whose address has no extension
            await page.set_content(f'<a id="v" href="{base}/cookie/videoplayback">Download video</a>')
            await page.click("#v")
            for _ in range(60):
                if received:
                    break
                await asyncio.sleep(0.25)
            check(bool(received), "browser download was handed to Aziz")
            if received:
                got = received[0]
                check(got.get("cookies", "").find("session=ok") >= 0, "site cookies passed along (download behind a sign-in)")
                print("      browser suggested name:", repr(got.get("filename")))
            await asyncio.sleep(1.5)
            leftovers = [f.name for f in browser_dl.glob("*")]
            check(not leftovers, f"browser's own copy was cancelled (browser folder: {leftovers})")

            # 2. app closed -> the browser keeps the download
            bridge.stop()
            await asyncio.sleep(0.5)
            await page.set_content(f'<a id="s" href="{base}/cd/setup.exe">Get setup</a>')
            await page.click("#s")
            done = None
            for _ in range(80):
                done = [f for f in browser_dl.glob("setup*.exe")]
                if done and done[0].stat().st_size == len(qs.FILES["setup.exe"]):
                    break
                await asyncio.sleep(0.25)
            check(bool(done) and done[0].stat().st_size == len(qs.FILES["setup.exe"]),
                  f"with Aziz closed, the browser downloads normally ({[f.name for f in browser_dl.glob('*')]})")
            bridge2 = Bridge(6801, on_add, lambda: None)
            bridge2.start()

            # 3. "Download video on this page" (toolbar button / right-click on the page)
            await page.goto(f"{base}/page/hls")
            n = len(received)
            if STORE:
                menus = await sw.evaluate("typeof STORE_BUILD !== 'undefined' && STORE_BUILD")
                await sw.evaluate("async () => { await sendPage({url: location.href}); }")
                await asyncio.sleep(1)
                check(menus is True and len(received) == n, "store build: video-page sending is switched off")
            else:
                await sw.evaluate("async () => { const tabs = await chrome.tabs.query({}); "
                                  "const tab = tabs.find(x => x.url.includes('/page/hls')); await sendPage(tab); }")
                for _ in range(40):
                    if len(received) > n:
                        break
                    await asyncio.sleep(0.25)
                check(len(received) > n and received[-1].get("media") is True, "page sent to Aziz as a video page")
            await browser.close()
            chrome.terminate()
            bridge2.stop()

    asyncio.run(run())

    # let Aziz finish the downloads it received
    end = time.time() + 120
    while time.time() < end and not all(d.status in (Status.COMPLETED, Status.ERROR) for d in m.list()):
        time.sleep(0.3)
    items = m.list()
    vid = next((d for d in items if "videoplayback" in (d.final_path or "")), None)
    check(vid is not None and vid.status == Status.COMPLETED and vid.final_path.endswith(".mp4")
          and Path(vid.final_path).read_bytes() == MP4, f"extensionless video saved as {Path(vid.final_path).name if vid else None}")
    lec = next((d for d in items if getattr(d, "kind", "") == "media"), None)
    if STORE:
        check(lec is None, "store build sent no video pages")
        print("\nStore-build extension tests passed.")
        return
    check(lec is not None and lec.status == Status.COMPLETED and media_duration(Path(lec.final_path)) > 25,
          f"video page saved as {Path(lec.final_path).name if lec and lec.final_path else None} ({lec.error if lec else ''})")
    print("\nAll extension end-to-end tests passed.")


if __name__ == "__main__":
    main()
