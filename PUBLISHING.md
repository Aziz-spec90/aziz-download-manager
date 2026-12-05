# Publishing Aziz Download Manager

## First time: put the project on GitHub

1. Sign in at github.com (create a free account if needed).
2. Click **+ → New repository**. Name it `aziz-download-manager`, choose **Public**, and
   leave "Add a README" unticked. Click **Create repository**.
3. On the empty repository page, click **uploading an existing file**. Drag in
   **everything inside** the `aziz-download-manager` folder (including the `.github`
   folder), then click **Commit changes**.
4. Turn on the download page: **Settings → Pages → Build and deployment → Source:
   Deploy from a branch → Branch: `main`, folder `/docs` → Save**. After a minute it's
   live at `https://<your-username>.github.io/aziz-download-manager/`.

## Publish a release (version 1.2.0)

1. On the repository page, click **Releases → Draft a new release**.
2. **Choose a tag** → type `v1.2.0` → **Create new tag**.
3. Title: `Aziz Download Manager 1.2.0`. Paste the contents of `RELEASE_NOTES.md`
   into the description.
4. Drag in these files: `AzizDM-Setup.exe`, `AzizDM-Portable.zip`,
   `AzizDM-Extension.zip`, `AzizDM-Extension-ChromeStore.zip`, `SHA256SUMS.txt`.
   Keep the names exactly as they are: the download page links to them by name.
5. Click **Publish release**.

The download page and the README's download link now point to this release.

## Later versions

1. Change `VERSION` in `aziz/__init__.py`, and the version in `extension/manifest.json`.
2. Add a section for the new version at the top of `CHANGELOG.md`.
3. Either build on Linux with `installer/build_windows.sh` and upload the files as above,
   **or** let GitHub build it: on the repository page, go to **Releases → Draft a new
   release**, create the tag (for example `v1.3.0`) and publish. The **Build and release**
   workflow (Actions tab) builds the installer and attaches the files to the release
   within about 15 minutes.

## Browser extension stores (optional)

Use `AzizDM-Extension-ChromeStore.zip`, never the full version (store rules forbid
YouTube downloading). The listing text, permission explanations and privacy answers are
in `STORE_LISTING.md`. The privacy-policy link is
`https://<your-username>.github.io/aziz-download-manager/privacy.html`.

- **Microsoft Edge Add-ons**: free. partner.microsoft.com → Edge → new extension.
- **Chrome Web Store**: one-time US$5 registration. chrome.google.com/webstore/devconsole.

## Code signing (removes the "Windows protected your PC" warning)

Not required. A code-signing certificate costs money each year. Microsoft's cheaper
Artifact Signing service currently accepts individual developers only in a few
countries. Until then, the warning is explained on the download page.
