"use strict";
const api = chrome;  // Chrome, Edge, Brave, Opera, Vivaldi and Firefox all answer to chrome.* with callbacks
const $ = id => document.getElementById(id);
function send(msg) { return new Promise(res => api.runtime.sendMessage(msg, r => { void api.runtime.lastError; res(r || {}); })); }
(async () => {
  const st = await send({type: "popupState"});
  const tr = s => (st.strings && st.strings[s]) || s;
  document.dir = st.rtl ? "rtl" : "ltr";
  $("tSize").textContent = tr("Size of the video button");
  $("tFs").textContent = tr("Hide the button in full screen");
  $("tLook").textContent = tr("Look of the button");
  $("tSites").textContent = tr("Hide it on this site");
  $("save").textContent = "OK";
  api.storage.local.get({buttonSize: 30, hideFullscreen: false, look: 1, hiddenSites: []}, s => {
    $("size").value = s.buttonSize; $("sizeV").textContent = s.buttonSize + " px";
    $("fs").checked = s.hideFullscreen; $("look").value = String(s.look);
    $("sites").value = (s.hiddenSites || []).join("\n");
  });
  $("size").addEventListener("input", e => { $("sizeV").textContent = e.target.value + " px"; });
  $("save").addEventListener("click", () => {
    api.storage.local.set({buttonSize: parseInt($("size").value, 10), hideFullscreen: $("fs").checked, look: parseInt($("look").value, 10),
      hiddenSites: $("sites").value.split(/\s+/).filter(Boolean)}, () => { $("saved").textContent = "✓"; });
  });
})();
