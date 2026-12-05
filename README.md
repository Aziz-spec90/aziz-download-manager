# Aziz Download Manager

**A fast, free download manager for Windows. No serial key, no ads, no tracking.**

It splits each file across up to 32 connections, resumes after pauses, crashes and
restarts, saves videos from YouTube and about 1,800 other sites, downloads
torrents, and catches downloads from Chrome and Edge.

![Aziz Download Manager](assets/screenshot.png)

## ⬇ Download

**[Download the latest version](../../releases/latest)** (Windows 10 and 11, 64-bit)

| File | What it is |
|---|---|
| `AzizDM-Setup.exe` | **The installer. Most people want this.** |
| `AzizDM-Portable.zip` | No install: unzip anywhere and run `AzizDM.exe` |
| `AzizDM-Extension.zip` | The browser extension for Chrome, Edge and Brave |

The installer sets Aziz up for your Windows account only (no administrator prompt)
and needs nothing else installed.

> **"Windows protected your PC"?** Aziz isn't code-signed yet, so Windows warns
> about it. Click **More info → Run anyway**. The warning goes away as more people
> install this version.

## Add the browser extension

1. Download `AzizDM-Extension.zip` and unzip it into a folder you'll keep.
   The installer also puts a copy in Start Menu → Aziz Download Manager →
   *Browser extension folder*.
2. Open `chrome://extensions` (Edge: `edge://extensions`) and turn on **Developer mode**.
3. Click **Load unpacked** and choose that folder.
4. Pin the Aziz icon. Its popup shows **● Connected** while the app is running.

When Aziz is running, browser downloads go to it automatically. When it's closed,
the browser downloads as usual. Cookies for the download's website are passed
along, so files behind a sign-in still work.

## Features

| | |
|---|---|
| **Fast downloads** | Up to 32 connections per file. When a connection finishes its part, it takes over half of the biggest remaining part, so every connection stays busy to the end. |
| **Pause and resume** | Survives restarts and reboots. Expired links (GitHub, cloud storage, CDNs) are refreshed automatically. If the file changed on the website, the download starts again instead of producing a corrupted file. |
| **YouTube and video sites** | Pick the quality (up to 4K) or audio only (MP3/M4A). Playlists, ordinary pages with a video, and streaming video (HLS/DASH, including encrypted HLS). |
| **Torrents** | Magnet links and .torrent files, choose which files to download, watch videos while they download, optional seeding. |
| **Browser integration** | Chrome/Edge extension, right-click menus, "Download video on this page". |
| **Handles awkward servers** | Backs off when a server limits connections, retries dropped connections, and falls back to one connection when needed. |
| **Correct file types** | Recognises the real type of a file (.mp4, .mp3, .zip…) even when the link doesn't show it. |
| **Organised** | Sorts files into Video, Music, Documents, Programs and other folders. Queue, speed limiter, daily scheduler. |
| **Checksums** | Verify a download's SHA-256 against the one the website publishes. |
| **Clipboard and drag-and-drop** | Copy, paste or drop a link and Aziz offers to download it. |

## YouTube and other video sites

Paste a link into **Add URL**, or click **Download video on this page** in the
browser extension. Choose a quality (Best, 1080p, 720p, 480p, 360p, or audio only).
For a playlist, tick **Download the whole playlist**.

Aziz uses [yt-dlp](https://github.com/yt-dlp/yt-dlp) and keeps it up to date by
itself, because sites like YouTube change often. **Settings → Video sites** shows
whether everything is working and has an **Update now** button.

Only download videos you have the right to save. DRM-protected services (Netflix,
Disney+, Spotify…) can't be downloaded.

## Torrents

Click **Add torrent** (Ctrl+T) and paste a magnet link or open a `.torrent` file.
To open magnet links and `.torrent` files in Aziz when you click them, tick that
option in the installer or in **Settings → Torrents**.

Aziz stops uploading when a torrent finishes unless you set a seed ratio in
Settings. Other people in a torrent can see your IP address. Only download what
you have the right to share.

## Troubleshooting

- **A downloaded file won't open.** Right-click it and choose **Fix file type**.
- **"The link opened a web page instead of a file."** The site sent a page (often
  a sign-in page or an expired link). Start the download again from your browser.
- **YouTube fails.** Open **Settings → Video sites**, click **Update now**, and
  check that every line has a green ✔.
- **Aziz won't start.** Details are saved in `%APPDATA%\AzizDM\error.log`. Please
  attach it when you [report a problem](../../issues).

## Privacy

Aziz collects nothing. See [PRIVACY.md](PRIVACY.md).

## License

Aziz Download Manager is free software under the [MIT License](LICENSE).
It bundles other open-source software (Python, Qt/PySide6, libtorrent, yt-dlp,
FFmpeg, Deno and others), each under its own license. See
[THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt) and the `licenses` folder in the
installed app.

---

## For developers

Run from source (Python 3.13):

```
pip install -r requirements.txt
python main.py
```

Build the Windows installer (from Linux, no Windows needed):

```
sudo apt install gcc-mingw-w64-x86-64 nsis zip unzip
installer/build_windows.sh
```

Pushing a tag like `v1.2.0` makes GitHub Actions build the installer and publish
a release automatically (`.github/workflows/release.yml`).

Tests:

```
python -m tests.test_engine         # multi-connection downloads, resume, retries, speed limit
python -m tests.test_manager        # queue, categories, restart recovery, extension bridge security
python -m tests.test_filetype       # links without extensions, web pages, repairing old files
python -m tests.test_torrent        # magnet + .torrent from a local seeder, file picking, resume
python -m tests.qa_audit            # 33 real-world scenarios: video sites, HLS, expiring links, flaky servers
python -m tests.test_extension_e2e  # the real extension in Chrome, talking to the real engine
```

Code layout: `aziz/engine.py` (HTTP downloads), `aziz/media.py` (video sites),
`aziz/torrent.py` (BitTorrent), `aziz/manager.py` (queue, settings, saving),
`aziz/bridge.py` (local port for the extension), `aziz/updater.py` (keeps yt-dlp
current), `aziz/gui.py` (window), `installer/` (Windows build).
