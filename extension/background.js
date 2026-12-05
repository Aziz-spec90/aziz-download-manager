// Aziz Download Manager — browser extension (Chrome / Edge / Brave, Manifest V3)

// The Chrome Web Store build (STORE_BUILD = true) only hands ordinary downloads and links to
// the app. The full build (from GitHub) can also send video pages, for YouTube and other sites.
const STORE_BUILD = false;

const DEFAULTS = {
  port: 6801,
  capture: true,          // take over browser downloads
  minSizeMB: 0,           // only capture files at least this big (0 = all)
  skipExtensions: "",     // e.g. "jpg,png,html"
};

async function settings() {
  return { ...DEFAULTS, ...(await chrome.storage.sync.get(DEFAULTS)) };
}

async function appUrl(path) {
  const { port } = await settings();
  return `http://127.0.0.1:${port}${path}`;
}

async function appRunning() {
  try {
    const ctrl = new AbortController();
    const t = setTimeout(() => ctrl.abort(), 800);
    const r = await fetch(await appUrl("/ping"), { signal: ctrl.signal });
    clearTimeout(t);
    if (!r.ok) return false;
    const j = await r.json();
    return j.app === "Aziz Download Manager";
  } catch {
    return false;
  }
}

async function cookiesFor(url) {
  try {
    const list = await chrome.cookies.getAll({ url });
    return list.map((c) => `${c.name}=${c.value}`).join("; ");
  } catch {
    return "";
  }
}

async function sendToAziz(url, { filename = "", referrer = "", media = false, title = "" } = {}) {
  const isMagnet = /^magnet:/i.test(url);
  const body = isMagnet ? { url } : {
    media,
    title,
    url,
    filename,
    referrer,
    cookies: await cookiesFor(url),
    userAgent: navigator.userAgent,
  };
  const r = await fetch(await appUrl("/add"), {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Aziz-Client": "extension" },
    body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error(`Aziz replied ${r.status}`);
}

function notify(message) {
  chrome.notifications.create({
    type: "basic",
    iconUrl: "icons/icon128.png",
    title: "Aziz Download Manager",
    message,
  });
}

// ---------------------------------------------------------------- context menu
chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({ id: "aziz-link", title: "Download link with Aziz", contexts: ["link"] });
    if (!STORE_BUILD) {
      chrome.contextMenus.create({ id: "aziz-media", title: "Download this video/audio with Aziz", contexts: ["video", "audio"] });
      chrome.contextMenus.create({ id: "aziz-page", title: "Download video on this page with Aziz", contexts: ["page", "frame"] });
    }
    chrome.contextMenus.create({ id: "aziz-image", title: "Download image with Aziz", contexts: ["image"] });
  });
});

async function sendPage(tab) {
  if (STORE_BUILD) return;
  if (!tab || !/^https?:/i.test(tab.url || "")) {
    notify("Open the page with the video first, then try again.");
    return;
  }
  try {
    await sendToAziz(tab.url, { media: true, title: tab.title || "", referrer: tab.url });
  } catch {
    notify("Aziz Download Manager isn't running. Start the app and try again.");
  }
}

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (msg && msg.type === "download-page" && !STORE_BUILD) {
    chrome.tabs.query({ active: true, currentWindow: true }).then(([tab]) => sendPage(tab)).then(() => reply(true));
    return true;
  }
});

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  if (info.menuItemId === "aziz-page") return sendPage(tab);
  let url = info.linkUrl || info.srcUrl;
  if (info.menuItemId === "aziz-media" && (!url || !/^https?:/i.test(url))) {
    // players like YouTube use blob: addresses — hand Aziz the page instead and let it find the video
    return sendPage(tab);
  }
  if (!url) return;
  if (/^magnet:\?/i.test(url)) {
    try {
      await sendToAziz(url);
    } catch {
      notify("Aziz Download Manager isn't running. Start the app and try again.");
    }
    return;
  }
  if (!/^https?:/i.test(url)) {
    notify("This item can't be downloaded by Aziz (it isn't a normal web address — streaming sites often use blob: links).");
    return;
  }
  try {
    await sendToAziz(url, { referrer: info.pageUrl || tab?.url || "" });
  } catch {
    notify("Aziz Download Manager isn't running. Start the app and try again.");
  }
});

// ---------------------------------------------------------------- capture
// We take over at onDeterminingFilename: by then Chrome has worked out the proper
// file name (with the right extension, from the server's headers), and we pass it on.
const handled = new Set();

function extOf(name) {
  const m = /\.([a-z0-9]{1,8})$/i.exec(name || "");
  return m ? m[1].toLowerCase() : "";
}

async function shouldCapture(item) {
  const s = await settings();
  if (!s.capture) return false;
  const url = item.finalUrl || item.url;
  if (!/^https?:/i.test(url)) return false;            // blob:, data:, file: stay in the browser
  if (item.byExtensionId) return false;                 // downloads started by extensions (including us)
  const skip = s.skipExtensions.split(",").map((x) => x.trim().toLowerCase()).filter(Boolean);
  if (skip.includes(extOf(item.filename))) return false;
  if (s.minSizeMB > 0 && item.totalBytes > 0 && item.totalBytes < s.minSizeMB * 1024 * 1024) return false;
  return await appRunning();                            // app closed: let the browser download normally
}

chrome.downloads.onDeterminingFilename.addListener((item, suggest) => {
  if (handled.has(item.id)) return false;
  (async () => {
    let take = false;
    try { take = await shouldCapture(item); } catch { take = false; }
    if (!take) { suggest(); return; }
    handled.add(item.id);
    const url = item.finalUrl || item.url;
    const filename = (item.filename || "").split(/[\\/]/).pop();
    try {
      await chrome.downloads.cancel(item.id);
      await chrome.downloads.erase({ id: item.id });
      await sendToAziz(url, { referrer: item.referrer || "", filename });
    } catch (e) {
      notify("Couldn't hand this download to Aziz: " + e.message);
    }
  })();
  return true; // we answer asynchronously
});
