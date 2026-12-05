# Privacy policy

*Aziz Download Manager (desktop app and browser extension). Last updated: 5 December 2026.*

Aziz Download Manager doesn't collect, store or sell any personal information. It has
no accounts, no analytics, no ads and no tracking. The developer receives no data
from your use of the app or the extension.

## The browser extension

The extension's only job is to hand downloads from your browser to the Aziz
Download Manager app **on the same computer**.

When you start a download, or choose "Download … with Aziz", the extension reads:

- the download's web address and suggested file name;
- the page it came from (the "referrer");
- your browser's user-agent string;
- the cookies your browser holds **for that download's website only**, so files
  behind a sign-in still download.

It sends this information only to the Aziz app running on your own computer, at
`http://127.0.0.1` (a local address that never leaves your machine). It sends
nothing to the developer or to any other server.

The extension stores its own settings (capture on/off, minimum file size, file
types to skip, the app's port) in your browser's extension storage. If you're
signed in to your browser, it may sync them between your devices.

**Why it asks for each permission:**

| Permission | Why |
|---|---|
| Downloads | To notice when a download starts and hand it to the app instead |
| Context menus | For the "Download … with Aziz" right-click options |
| Cookies | So downloads that need you to be signed in keep working in the app |
| Storage | To remember the extension's settings |
| Notifications | To tell you when the app isn't running |
| Tabs *(GitHub version only)* | For "Download video on this page": the page's address is sent to the app |
| Access to all websites | Downloads can come from any website, and the app runs at 127.0.0.1 |

## The desktop app

The app connects only to:

- the websites you download from (and, for torrents, other peers sharing the same
  torrent, who can see your IP address, as with any torrent program);
- `pypi.org`, about once a day, to check for updates to its video-site support
  (yt-dlp). No personal data is sent; turn this off in Settings → Video sites;
- `github.com`, only when YouTube requires newer solver scripts than those built in.

Your download list and settings are stored only on your computer, in
`%APPDATA%\AzizDM`. Uninstalling Aziz offers to delete them.

## Contact

Questions about privacy: open an issue on the project's GitHub page.
