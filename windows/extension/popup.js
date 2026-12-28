"use strict";
const api = chrome;  // Chrome, Edge, Brave, Opera, Vivaldi and Firefox all answer to chrome.* with callbacks
const $ = id => document.getElementById(id);
function send(msg) { return new Promise(res => api.runtime.sendMessage(msg, r => { void api.runtime.lastError; res(r || {}); })); }

async function activeTab() {
  return new Promise(res => api.tabs.query({active: true, currentWindow: true}, t => res(t && t[0])));
}

async function refresh() {
  const st = await send({type: "popupState"});
  const tr = s => (st.strings && st.strings[s]) || s;
  document.dir = st.rtl ? "rtl" : "ltr";
  const box = $("state");
  if (st.connected) {
    box.className = "ok";
    box.textContent = tr("Connected");
  } else {
    box.className = "bad";
    box.textContent = st.paired ? tr("Barq Download is not running: the browser downloads by itself.") : tr("Not connected to Barq Download");
  }
  $("paused").checked = !!st.paused;
  $("pausedText").textContent = tr("Pause the add-in");
  $("links").textContent = tr("Download all links with Barq Download");
  $("video").textContent = tr("Download this video");
  $("playlist").textContent = tr("Download the playlist");
  $("connect").textContent = tr("Connect");
  $("connect").hidden = !!st.connected;
  $("settings").textContent = tr("Settings");
  for (const id of ["links", "video", "playlist"]) $(id).disabled = !st.connected || st.paused;
}

$("paused").addEventListener("change", async e => { await send({type: "setPaused", paused: e.target.checked}); refresh(); });
$("links").addEventListener("click", async () => { const t = await activeTab(); if (t) await send({type: "allLinks", tabId: t.id}); window.close(); });
$("video").addEventListener("click", async () => {
  const t = await activeTab();
  if (t) api.tabs.sendMessage(t.id, {type: "openPanel"}, {frameId: 0}, () => void api.runtime.lastError);
  window.close();
});
$("playlist").addEventListener("click", async () => { const t = await activeTab(); if (t) await send({type: "playlist", page: t.url}); window.close(); });
$("connect").addEventListener("click", async () => { await send({type: "pair"}); refresh(); });
$("settings").addEventListener("click", () => { api.runtime.openOptionsPage(); window.close(); });
refresh();
