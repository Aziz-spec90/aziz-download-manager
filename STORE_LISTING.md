# Chrome Web Store / Edge Add-ons listing

Upload **`AzizDM-Extension-ChromeStore.zip`** (the build without video-site
features). Don't upload the full GitHub version: Chrome Web Store policy forbids
extensions that help download YouTube videos, and it would be rejected.

Edge Add-ons (partner.microsoft.com/dashboard/microsoftedge) is free to publish
on. Chrome Web Store charges a one-time US$5 developer registration fee.

## Name
Aziz Download Manager

## Summary (132 characters max)
Sends your browser downloads to the free Aziz Download Manager app for faster, resumable, multi-connection downloads.

## Category
Productivity → Tools

## Single purpose (required field)
The extension hands downloads started in the browser to the Aziz Download Manager
desktop app on the same computer, which downloads them faster and can resume them.

## Description
Aziz Download Manager is a free download manager for Windows. This extension
connects it to your browser:

• Downloads you start in the browser go to Aziz automatically
• Right-click any link → "Download link with Aziz"
• Files behind a sign-in work: the extension passes that site's cookies to the app
• If the app isn't running, the browser downloads as normal
• Choose a minimum file size and file types to leave to the browser

Requires the Aziz Download Manager desktop app (free) from: <your GitHub releases link>

Privacy: nothing is sent anywhere except the Aziz app on your own computer
(127.0.0.1). No accounts, analytics or tracking.

## Permission justifications (asked for in the dashboard)
- **downloads**: to detect downloads and hand them to the desktop app instead of the browser.
- **contextMenus**: for the "Download link with Aziz" right-click option.
- **cookies**: to pass the cookies for the download's own website to the desktop app, so downloads that require sign-in work.
- **storage**: to save the extension's settings.
- **notifications**: to tell the user when the desktop app isn't running.
- **Host permissions (all URLs)**: downloads can come from any website, and the extension talks to the desktop app at http://127.0.0.1.

## Data usage disclosures
The extension handles download addresses and the cookies for the download's website,
but only passes them to the app on the same computer. To be safe, declare more rather
than less:
- Tick **Authentication information** (cookies) and **Web history** (download addresses).
- In the explanation box write: "Used only to hand the download to the Aziz Download
  Manager app on the same computer (127.0.0.1). Never sent to the developer or any server."
- Tick all three certifications: not sold to third parties, not used for unrelated
  purposes, not used for creditworthiness or lending.

## Privacy policy URL
Link to `PRIVACY.md` in your GitHub repository (or the hosted page:
`https://<your-username>.github.io/<repo>/privacy.html`).

## Screenshots (1280×800)
Use a screenshot of the extension popup over a page, and one of the Aziz window
receiving a download.
