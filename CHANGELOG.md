# Changelog

## 1.2.1 (December 2026)

**New**
- New ADM logo for the app, installer, tray, browser extension and website.

## 1.2.0 (December 2026)

**New**
- YouTube and about 1,800 other video sites: choose the quality (up to 4K) or audio only (MP3/M4A); playlists become one download per video.
- Web pages with a video, and streaming video (HLS/DASH, including encrypted HLS), are saved as playable .mp4 files.
- Browser extension: "Download video on this page" button and right-click option.
- Video-site support keeps itself up to date; Settings → Video sites shows its status.
- Right-click → Change address, to give a stuck download a fresh link.
- Settings are now split into General, Torrents and Video sites tabs.

**Fixed**
- Resuming after a file changed on the website could produce a corrupted file; the download now starts again.
- Expired download links (GitHub, cloud storage, CDNs) couldn't be resumed; they're now refreshed automatically.
- Servers that limit connections (HTTP 503) or ask for a slowdown (HTTP 429) made downloads fail.
- Servers that refuse or mishandle partial downloads made downloads fail; Aziz now falls back to one connection.
- Error messages are now in plain English instead of technical codes.

## 1.1.1

**Fixed**
- Files from links without an extension (for example video links) were saved without .mp4/.mp3 and wouldn't open. Aziz now detects the real type and offers to repair files saved by older versions.
- When a link leads to a sign-in or expired-link page, Aziz no longer saves the page as if it were the file.
- The browser extension now passes along the file name the browser chose.

## 1.1.0
- Torrents: magnet links and .torrent files, file selection, download in order, seeding.
- Windows installer with Start Menu and desktop shortcuts and an uninstaller.

## 1.0.0
- First version: multi-connection downloads, pause and resume, queue, categories, speed limiter, scheduler, browser extension.
