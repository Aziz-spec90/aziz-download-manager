const DEFAULTS = { port: 6801, capture: true, minSizeMB: 0, skipExtensions: "" };
const fields = ["capture", "minSizeMB", "skipExtensions", "port"];

async function checkApp(port) {
  const el = document.getElementById("status");
  try {
    const r = await fetch(`http://127.0.0.1:${port}/ping`);
    const j = await r.json();
    el.textContent = `● Connected — app v${j.version}`;
    el.className = "status on";
  } catch {
    el.textContent = "● App not running";
    el.className = "status off";
  }
}

(async () => {
  const s = { ...DEFAULTS, ...(await chrome.storage.sync.get(DEFAULTS)) };
  for (const f of fields) {
    const el = document.getElementById(f);
    if (el.type === "checkbox") el.checked = s[f];
    else el.value = s[f];
    el.addEventListener("change", save);
  }
  checkApp(s.port);
})();

let timer;
async function save() {
  const v = {
    capture: document.getElementById("capture").checked,
    minSizeMB: Math.max(0, Number(document.getElementById("minSizeMB").value) || 0),
    skipExtensions: document.getElementById("skipExtensions").value.trim(),
    port: Number(document.getElementById("port").value) || 6801,
  };
  await chrome.storage.sync.set(v);
  const el = document.getElementById("saved");
  el.textContent = "Saved";
  clearTimeout(timer);
  timer = setTimeout(() => (el.textContent = ""), 1200);
  checkApp(v.port);
}

document.getElementById("grab")?.addEventListener("click", async () => {
  await chrome.runtime.sendMessage({ type: "download-page" });
  window.close();
});
