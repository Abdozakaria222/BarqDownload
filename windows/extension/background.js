/* Barq Download – browser extension (background).
   Takes downloads from the browser, sends links, pages and videos to the Barq Download program on this computer.
   The program listens on 127.0.0.1 only; every request is signed with a secret key that the browsers' helper
   (native messaging) gives, or that the program gives once after you allow it. */
"use strict";

const api = chrome;  // Chrome, Edge, Brave, Opera, Vivaldi and Firefox all answer to chrome.* with callbacks
const IS_FIREFOX = typeof browser !== "undefined" && !!browser.runtime && !!browser.runtime.getBrowserInfo;
const HOST = "com.barq.download";
const DEFAULT_PORT = 9616;
const BROWSER = IS_FIREFOX ? "Firefox" : (navigator.userAgent.includes("Edg/") ? "Edge" :
  navigator.userAgent.includes("OPR/") ? "Opera" : navigator.userAgent.includes("Vivaldi") ? "Vivaldi" :
  (navigator.brave ? "Brave" : "Chrome"));

let state = null;           // {port, key}
let status = null;          // settings of the program
let statusTime = 0;
const letBrowser = new Map();   // url -> time (Alt + click: the browser keeps it)
const ours = new Set();         // downloads the extension started again for the browser
const media = new Map();        // tabId -> [{url, type, size, time}]

// ------------------------------------------------------------ storage

function store(get) {
  return new Promise(res => api.storage.local.get(get, r => res(r || {})));
}

function save(obj) {
  return new Promise(res => api.storage.local.set(obj, () => res()));
}

async function settings() {
  const r = await store({paused: false, buttonSize: 30, hideFullscreen: false, look: 1, hiddenSites: []});
  return r;
}

// ------------------------------------------------------------ the link with the program

function nativeHello() {
  return new Promise(res => {
    try {
      api.runtime.sendNativeMessage(HOST, {type: "hello"}, reply => {
        if (api.runtime.lastError || !reply) { res(null); return; }
        res(reply);
      });
    } catch (e) { res(null); }
  });
}

async function connection(force) {
  if (state && !force) return state;
  const saved = await store({port: DEFAULT_PORT, key: ""});
  const hello = await nativeHello();
  if (hello && hello.key) {
    state = {port: hello.port || saved.port, key: hello.key, helper: true};
    await save({port: state.port, key: state.key});
    return state;
  }
  if (saved.key) {
    state = {port: saved.port, key: saved.key, helper: false};
    return state;
  }
  state = {port: saved.port || DEFAULT_PORT, key: "", helper: false};
  return state;
}

async function pair() {
  const c = await connection(true);
  try {
    const r = await fetch(`http://127.0.0.1:${c.port}/pair`, {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({browser: BROWSER})});
    const j = await r.json();
    if (j.key) {
      state = {port: c.port, key: j.key, helper: false};
      await save({key: j.key, port: c.port});
      return true;
    }
  } catch (e) { /* not running */ }
  return false;
}

function hex(buf) {
  return Array.from(new Uint8Array(buf)).map(b => b.toString(16).padStart(2, "0")).join("");
}

function fromHex(h) {
  const a = new Uint8Array(h.length / 2);
  for (let i = 0; i < a.length; i++) a[i] = parseInt(h.substr(i * 2, 2), 16);
  return a;
}

async function call(path, body, timeoutMs) {
  const c = await connection(false);
  if (!c.key) throw new Error("not paired");
  const method = body === undefined ? "GET" : "POST";
  const data = body === undefined ? "" : JSON.stringify(body);
  const enc = new TextEncoder().encode(data);
  const ts = Date.now();
  const nonce = hex(crypto.getRandomValues(new Uint8Array(16)));
  const bodyHash = hex(await crypto.subtle.digest("SHA-256", enc));
  const k = await crypto.subtle.importKey("raw", fromHex(c.key), {name: "HMAC", hash: "SHA-256"}, false, ["sign"]);
  const sig = hex(await crypto.subtle.sign("HMAC", k, new TextEncoder().encode(`${method}\n${path}\n${ts}\n${nonce}\n${bodyHash}`)));
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs || 15000);
  try {
    const r = await fetch(`http://127.0.0.1:${c.port}${path}`, {
      method, body: method === "POST" ? data : undefined, signal: ctl.signal,
      headers: {"Content-Type": "application/json", "X-Barq-Time": String(ts), "X-Barq-Nonce": nonce, "X-Barq-Sig": sig,
                "X-Barq-Browser": BROWSER}
    });
    if (r.status === 401) { state = null; throw new Error("not signed"); }
    return await r.json();
  } finally {
    clearTimeout(timer);
  }
}

// After the program is updated its folder has the new files of this extension too: the browser keeps the old ones
// until the extension is reloaded, so it reloads itself once for each new version of the program.
async function followProgram(st) {
  try {
    const mine = api.runtime.getManifest().version;
    if (!st || !st.version || st.version === mine) return;
    const r = await store({reloadedFor: ""});
    if (r.reloadedFor === st.version) return;
    await save({reloadedFor: st.version});
    api.runtime.reload();
  } catch (e) { /* not now */ }
}

async function getStatus(maxAge) {
  if (status && Date.now() - statusTime < (maxAge || 30000)) return status;
  try {
    status = await call("/status", undefined, 3000);
    statusTime = Date.now();
    followProgram(status);
    return status;
  } catch (e) {
    if (state && state.helper === false) state = null;
    try {
      await connection(true);
      status = await call("/status", undefined, 3000);
      statusTime = Date.now();
      return status;
    } catch (e2) {
      status = null;
      return null;
    }
  }
}

function t(text) {
  return (status && status.strings && status.strings[text]) || text;
}

// ------------------------------------------------------------ deciding which downloads to take

function hostOf(u) {
  try { return new URL(u).hostname.toLowerCase(); } catch (e) { return ""; }
}

function siteMatches(host, pattern) {
  let h = host.replace(/^www\./, "");
  let p = pattern.toLowerCase().replace(/^https?:\/\//, "").split("/")[0].replace(/^www\./, "");
  if (!p) return false;
  if (p.startsWith("*.")) return h.endsWith(p.slice(1)) || h === p.slice(2);
  return h === p || h.endsWith("." + p);
}

function wildcard(pattern, text) {
  const rx = new RegExp("^" + pattern.split("*").map(s => s.replace(/[.+?^${}()|[\]\\]/g, "\\$&")).join(".*") + "$", "i");
  return rx.test(text);
}

function extOf(name) {
  const n = (name || "").split(/[?#]/)[0].split(/[\\/]/).pop();
  const i = n.lastIndexOf(".");
  return i > 0 ? n.slice(i + 1).toLowerCase() : "";
}

function typeWanted(st, ext) {
  if (!ext) return false;
  const types = (st.autoTypes || "").toLowerCase().split(/\s+/).filter(Boolean);
  return types.some(tp => tp === ext || (tp.endsWith("*") && ext.startsWith(tp.slice(0, -1))));
}

function excluded(st, url, referrer) {
  const sites = (st.excludedSites || "").split(/[\s,;]+/).filter(Boolean);
  const hosts = [hostOf(url), hostOf(referrer || "")].filter(Boolean);
  if (sites.some(s => hosts.some(h => siteMatches(h, s)))) return true;
  const addrs = (st.excludedAddresses || "").split(/\r?\n/).map(s => s.trim()).filter(Boolean);
  return addrs.some(a => wildcard(a, url));
}

const MIME_EXT = {"application/pdf": "pdf", "application/zip": "zip", "application/x-zip-compressed": "zip",
  "application/x-rar-compressed": "rar", "application/vnd.rar": "rar", "application/x-7z-compressed": "7z",
  "application/x-msdownload": "exe", "application/x-msi": "msi", "video/mp4": "mp4", "audio/mpeg": "mp3",
  "application/vnd.android.package-archive": "apk", "application/x-bittorrent": "torrent", "video/x-matroska": "mkv",
  "application/octet-stream": ""};

async function cookieHeader(url) {
  try {
    const list = await new Promise(res => api.cookies.getAll({url}, r => res(r || [])));
    return list.map(c => `${c.name}=${c.value}`).join("; ");
  } catch (e) { return ""; }
}

async function cookieList(url) {
  try {
    return await new Promise(res => api.cookies.getAll({url}, r => res((r || []).map(c => ({
      domain: c.domain, path: c.path, secure: c.secure, expirationDate: c.expirationDate, name: c.name, value: c.value})))));
  } catch (e) { return []; }
}

async function shouldTake(item) {
  const s = await settings();
  if (s.paused) return null;
  const url = item.finalUrl || item.url || "";
  if (!/^(https?|ftp):/i.test(url)) return null;
  if (item.byExtensionId && item.byExtensionId === api.runtime.id) return null;
  if (ours.has(url)) { ours.delete(url); return null; }
  for (const [u, tm] of letBrowser) {
    if (Date.now() - tm > 8000) letBrowser.delete(u);
  }
  if (letBrowser.has(url) || letBrowser.has(item.url)) return null;
  const st = await getStatus(5000);
  if (!st) return null;
  if (st.waitingRefresh) return st;
  if (excluded(st, url, item.referrer)) return null;
  const name = (item.filename || "").split(/[\\/]/).pop();
  let ext = extOf(name) || extOf(url) || MIME_EXT[(item.mime || "").toLowerCase()] || "";
  if (ext === "torrent" && !st.torrentMain) return null;
  if (!typeWanted(st, ext) && ext !== "torrent") return null;
  return st;
}

async function send(item, st) {
  const url = item.finalUrl || item.url;
  const name = (item.filename || "").split(/[\\/]/).pop() || "";
  let page = item.referrer || "";
  try {
    if (item.tabId !== undefined && item.tabId >= 0) {
      const tab = await new Promise(res => api.tabs.get(item.tabId, x => res(x)));
      if (tab && tab.url) page = page || tab.url;
    }
  } catch (e) { /* no tab */ }
  const data = {url, referer: item.referrer || page, page, fileName: name, fileSize: item.totalBytes > 0 ? item.totalBytes : (item.fileSize || 0),
                mime: item.mime || "", cookies: await cookieHeader(url), userAgent: navigator.userAgent};
  let r = null;
  try {
    r = await call("/add", data, 16 * 60 * 1000);
  } catch (e) {
    r = {result: "browser"};
  }
  if (r && r.result === "browser") {
    ours.add(url);
    api.downloads.download({url, filename: name || undefined, saveAs: false});
  }
}

if (api.downloads.onDeterminingFilename && !IS_FIREFOX) {
  api.downloads.onDeterminingFilename.addListener((item, suggest) => {
    shouldTake(item).then(st => {
      if (!st) { suggest(); return; }
      api.downloads.cancel(item.id, () => {
        api.downloads.erase({id: item.id});
        send(item, st);
      });
    }).catch(() => suggest());
    return true;
  });
} else {
  api.downloads.onCreated.addListener(item => {
    shouldTake(item).then(st => {
      if (!st) return;
      api.downloads.cancel(item.id, () => {
        void api.runtime.lastError;
        api.downloads.erase({id: item.id}, () => void api.runtime.lastError);
      });
      send(item, st);
    });
  });
}

// ------------------------------------------------------------ menus

function makeMenus() {
  api.contextMenus.removeAll(() => {
    api.contextMenus.create({id: "barq-link", title: t("Download with Barq Download"), contexts: ["link"]});
    api.contextMenus.create({id: "barq-all", title: t("Download all links with Barq Download"), contexts: ["page", "selection", "frame"]});
    api.contextMenus.create({id: "barq-video", title: t("Download this video"), contexts: ["video", "audio"]});
  });
}

api.runtime.onInstalled.addListener(() => { getStatus(0).finally(makeMenus); });
api.runtime.onStartup && api.runtime.onStartup.addListener(() => { getStatus(0).finally(makeMenus); });

function collectLinks() {
  const out = [];
  const sel = window.getSelection && window.getSelection();
  const inSel = sel && !sel.isCollapsed ? sel.getRangeAt(0) : null;
  const add = (u, text) => { if (u && /^(https?|ftp):/i.test(u)) out.push({url: u, text: (text || "").trim().slice(0, 200)}); };
  document.querySelectorAll("a[href], area[href]").forEach(a => {
    if (inSel && !inSel.intersectsNode(a)) return;
    add(a.href, a.textContent || a.title);
  });
  if (!inSel) {
    document.querySelectorAll("img[src], video[src], audio[src], source[src], embed[src]").forEach(e => add(e.src, e.alt || e.title));
    const rx = /https?:\/\/[^\s"'<>]+/g;
    const text = document.body ? document.body.innerText : "";
    (text.match(rx) || []).slice(0, 2000).forEach(u => add(u, ""));
  }
  return {page: location.href, links: out};
}

async function runInTab(tabId, frameId) {
  if (api.scripting && api.scripting.executeScript) {
    const target = {tabId};
    if (frameId) target.frameIds = [frameId];
    const r = await api.scripting.executeScript({target, func: collectLinks});
    return r && r[0] ? r[0].result : null;
  }
  const r = await new Promise(res => api.tabs.executeScript(tabId, {code: "(" + collectLinks.toString() + ")()", frameId: frameId || 0}, x => res(x)));
  return r && r[0] ? r[0] : null;
}

async function sendLinks(tab, frameId) {
  const data = await runInTab(tab.id, frameId);
  if (!data) return;
  data.cookies = await cookieHeader(tab.url);
  try { await call("/links", data); } catch (e) { /* not running */ }
}

api.contextMenus.onClicked.addListener(async (info, tab) => {
  if (info.menuItemId === "barq-link") {
    const url = info.linkUrl;
    try {
      await call("/add", {url, referer: info.pageUrl, page: info.pageUrl, fileName: "", cookies: await cookieHeader(url),
                          userAgent: navigator.userAgent, force: true}, 16 * 60 * 1000);
    } catch (e) { /* not running */ }
  } else if (info.menuItemId === "barq-all") {
    sendLinks(tab, info.frameId);
  } else if (info.menuItemId === "barq-video") {
    const src = info.srcUrl || "";
    if (/^https?:/i.test(src) && !src.startsWith("blob:")) {
      try {
        await call("/add", {url: src, referer: info.pageUrl, page: info.pageUrl, cookies: await cookieHeader(src),
                            userAgent: navigator.userAgent, force: true}, 16 * 60 * 1000);
      } catch (e) { /* not running */ }
    } else if (tab) {
      api.tabs.sendMessage(tab.id, {type: "openPanel"}, {frameId: info.frameId || 0});
    }
  }
});

// ------------------------------------------------------------ videos and streams seen in the tabs

api.webRequest.onHeadersReceived.addListener(d => {
  if (d.tabId < 0) return;
  const h = {};
  (d.responseHeaders || []).forEach(x => { h[x.name.toLowerCase()] = x.value; });
  const ct = (h["content-type"] || "").toLowerCase();
  const size = parseInt(h["content-length"] || "0", 10) || 0;
  const u = d.url;
  let type = null;
  if (ct.includes("mpegurl") || /\.m3u8(\?|$)/i.test(u)) type = "hls";
  else if (ct.includes("dash+xml") || /\.mpd(\?|$)/i.test(u)) type = "dash";
  else if (ct.startsWith("video/")) type = "video";
  else if (ct.startsWith("audio/")) type = "audio";
  if (!type) return;
  const list = media.get(d.tabId) || [];
  if (list.some(m => m.url === u)) return;
  list.push({url: u, type, size, time: Date.now()});
  if (list.length > 60) list.shift();
  media.set(d.tabId, list);
}, {urls: ["<all_urls>"], types: ["media", "xmlhttprequest", "other", "object"]}, ["responseHeaders"]);

api.tabs.onRemoved.addListener(id => media.delete(id));
api.tabs.onUpdated.addListener((id, info) => { if (info.status === "loading" && info.url) media.delete(id); });

// ------------------------------------------------------------ YouTube: the qualities the page's player already knows

function pageVideo(tabId, frameId) {
  return new Promise(res => {
    const viaTabs = () => {
      if (!api.tabs.executeScript) { res(null); return; }
      api.tabs.executeScript(tabId, {file: "ytpage.js", frameId: frameId || 0}, r => {
        void api.runtime.lastError;
        res(r && r[0] ? r[0] : null);
      });
    };
    try {
      if (api.scripting && api.scripting.executeScript) {
        const target = {tabId};
        if (frameId) target.frameIds = [frameId];
        api.scripting.executeScript({target, world: "MAIN", files: ["ytpage.js"]}, r => {
          if (api.runtime.lastError || !r) { void api.runtime.lastError; viaTabs(); return; }
          res(r[0] ? r[0].result : null);
        });
      } else {
        viaTabs();
      }
    } catch (e) { res(null); }
  });
}

// ------------------------------------------------------------ messages from the pages and the popup

api.runtime.onMessage.addListener((msg, sender, reply) => {
  (async () => {
    const tabId = sender.tab ? sender.tab.id : msg.tabId;
    if (msg.type === "letBrowser") {
      letBrowser.set(msg.url, Date.now());
      reply({ok: true});
    } else if (msg.type === "force") {
      try {
        await call("/add", {url: msg.url, referer: msg.page, page: msg.page, cookies: await cookieHeader(msg.url),
                            userAgent: navigator.userAgent, force: true}, 16 * 60 * 1000);
        reply({ok: true});
      } catch (e) { reply({ok: false}); }
    } else if (msg.type === "panelSettings") {
      const st = await getStatus(60000);
      const s = await settings();
      const host = hostOf(msg.page || "");
      const off = !st || !st.videoPanel || s.paused ||
        (st.videoPanelExcluded || "").split(/[\s,;]+/).filter(Boolean).some(p => siteMatches(host, p)) ||
        (s.hiddenSites || []).some(p => siteMatches(host, p));
      reply({show: !off, size: s.buttonSize, hideFullscreen: s.hideFullscreen, look: s.look, strings: st ? st.strings : {},
             rtl: st ? st.rtl : false, minVideoKB: st ? st.minVideoKB : 300,
             keyBrowser: st ? st.keyBrowser : "Alt", keyForce: st ? st.keyForce : "None"});
    } else if (msg.type === "pageVideo") {
      reply({text: await pageVideo(tabId, sender.frameId)});
    } else if (msg.type === "prepareVideo") {
      try {
        const page = msg.page;
        await call("/prepare", {page, cookieList: await cookieList(page), cookies: await cookieHeader(page),
                                referer: msg.referer || page, userAgent: navigator.userAgent}, 5000);
        reply({ok: true});
      } catch (e) { reply({ok: false}); }
    } else if (msg.type === "videoInfo") {
      const page = msg.page;
      const list = (media.get(tabId) || []).filter(m => m.type === "hls" || m.type === "dash" ||
        (m.size === 0 || m.size >= ((status && status.minVideoKB) || 300) * 1024));
      try {
        const info = await call("/video", {page, cookieList: await cookieList(page), cookies: await cookieHeader(page),
                                           referer: msg.referer || page, userAgent: navigator.userAgent}, 120000);
        reply({info, streams: list});
      } catch (e) {
        reply({error: String(e), streams: list});
      }
    } else if (msg.type === "downloadVideo") {
      try {
        const page = msg.page;
        const r = await call("/add", Object.assign({kind: "video", cookies: await cookieHeader(page), cookieList: await cookieList(page),
                                                    userAgent: navigator.userAgent, referer: msg.referer || page}, msg.data), 16 * 60 * 1000);
        reply(r);
      } catch (e) { reply({error: String(e)}); }
    } else if (msg.type === "part") {
      try { await call("/part", {url: msg.page, page: msg.page, cookieList: await cookieList(msg.page), cookies: await cookieHeader(msg.page)}); } catch (e) { /* */ }
      reply({ok: true});
    } else if (msg.type === "playlist") {
      try { await call("/playlist", {url: msg.page, page: msg.page, cookieList: await cookieList(msg.page), cookies: await cookieHeader(msg.page)}); } catch (e) { /* */ }
      reply({ok: true});
    } else if (msg.type === "popupState") {
      const s = await settings();
      const st = await getStatus(0);
      reply({paused: s.paused, connected: !!st, paired: !!(state && state.key), strings: st ? st.strings : {}, rtl: st ? st.rtl : false,
             browser: BROWSER});
    } else if (msg.type === "setPaused") {
      await save({paused: !!msg.paused});
      reply({ok: true});
    } else if (msg.type === "pair") {
      reply({ok: await pair()});
    } else if (msg.type === "allLinks") {
      const tab = await new Promise(res => api.tabs.get(msg.tabId, x => res(x)));
      await sendLinks(tab, 0);
      reply({ok: true});
    } else if (msg.type === "refreshMenus") {
      await getStatus(0);
      makeMenus();
      reply({ok: true});
    } else {
      reply({});
    }
  })();
  return true;
});

getStatus(0).finally(makeMenus);
