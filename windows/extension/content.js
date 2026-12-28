/* Barq Download – in the pages: the keys held while clicking a link, and the "Download this video" button on players. */
(() => {
  "use strict";
  if (window.__barqDownload) return;
  window.__barqDownload = true;
  const api = chrome;  // Chrome, Edge, Brave, Opera, Vivaldi and Firefox all answer to chrome.* with callbacks
  let conf = null;
  let keys = {browser: "Alt", force: "None"};

  function send(msg) {
    return new Promise(res => {
      try { api.runtime.sendMessage(msg, r => { void api.runtime.lastError; res(r); }); } catch (e) { res(null); }
    });
  }

  function held(e, key) {
    return (key === "Alt" && e.altKey) || (key === "Ctrl" && e.ctrlKey) || (key === "Shift" && e.shiftKey);
  }

  // ------------------------------------------------------------ links clicked with a key held
  document.addEventListener("click", e => {
    const a = e.target && e.target.closest ? e.target.closest("a[href]") : null;
    if (!a || !/^(https?|ftp):/i.test(a.href)) return;
    if (keys.force !== "None" && held(e, keys.force)) {
      e.preventDefault();
      e.stopPropagation();
      send({type: "force", url: a.href, page: location.href});
    } else if (keys.browser !== "None" && held(e, keys.browser)) {
      send({type: "letBrowser", url: a.href});
    }
  }, true);

  // ------------------------------------------------------------ the video button
  const tr = s => (conf && conf.strings && conf.strings[s]) || s;
  let host = null, shadow = null, button = null, panel = null, current = null;

  function css() {
    const size = (conf && conf.size) || 30;
    const look = (conf && conf.look) || 1;
    const looks = {
      1: "background:linear-gradient(135deg,#3d7bff,#7b3fe4);color:#fff;border-radius:8px;",
      2: "background:rgba(20,20,30,.72);color:#fff;border-radius:50%;",
      3: "background:#fff;color:#2c6be0;border:2px solid #2c6be0;border-radius:6px;",
    };
    return `
      :host { all: initial; }
      .btn { position: fixed; z-index: 2147483646; width: ${size}px; height: ${size}px; display: flex; align-items: center;
             justify-content: center; cursor: pointer; font: bold ${Math.round(size * 0.55)}px/1 system-ui, sans-serif;
             box-shadow: 0 2px 8px rgba(0,0,0,.35); user-select: none; ${looks[look] || looks[1]} }
      .btn:hover { filter: brightness(1.12); }
      .panel { position: fixed; z-index: 2147483647; min-width: 280px; max-width: 380px; max-height: 420px; overflow: auto;
               background: #fff; color: #1d2330; border-radius: 10px; box-shadow: 0 8px 28px rgba(0,0,0,.35);
               font: 13px/1.4 system-ui, "Segoe UI", sans-serif; direction: ${conf && conf.rtl ? "rtl" : "ltr"}; }
      .head { display: flex; align-items: center; gap: 6px; padding: 8px 10px; background: #f1f4fa; border-radius: 10px 10px 0 0; }
      .head b { flex: 1; }
      .tabs { display: flex; gap: 4px; padding: 6px 8px 0; }
      .tab { padding: 4px 10px; border-radius: 6px 6px 0 0; cursor: pointer; color: #5d6676; }
      .tab.on { background: #e3ebff; color: #10204a; font-weight: bold; }
      .row { padding: 7px 10px; cursor: pointer; border-top: 1px solid #eef1f6; display: flex; gap: 8px; }
      .row:hover { background: #eef4ff; }
      .row .q { font-weight: bold; min-width: 92px; }
      .row .s { color: #5d6676; margin-inline-start: auto; }
      .msg { padding: 10px; color: #5d6676; }
      .x { cursor: pointer; padding: 0 6px; font-size: 16px; color: #5d6676; }
      .act { margin: 10px; padding: 7px 12px; border-radius: 6px; border: 0; background: #2c6be0; color: #fff; cursor: pointer; }
    `;
  }

  function ensureHost() {
    if (host && host.isConnected) return;
    host = document.createElement("barq-download");
    shadow = host.attachShadow({mode: "closed"});
    const style = document.createElement("style");
    style.textContent = css();
    shadow.appendChild(style);
    (document.fullscreenElement || document.documentElement).appendChild(host);
  }

  function sizeText(n) {
    if (!n) return "";
    const u = ["B", "KB", "MB", "GB"];
    let i = 0;
    while (n >= 1024 && i < 3) { n /= 1024; i++; }
    return (n >= 100 ? n.toFixed(0) : n.toFixed(1)) + " " + u[i];
  }

  function place(v) {
    const r = v.getBoundingClientRect();
    if (!button) return;
    const size = (conf && conf.size) || 30;
    button.style.top = Math.max(4, r.top + 8) + "px";
    button.style.left = (conf && conf.rtl ? r.left + 8 : r.right - size - 8) + "px";
  }

  function showButton(v) {
    if (!conf || !conf.show) return;
    if (conf.hideFullscreen && document.fullscreenElement) return;
    ensureHost();
    current = v;
    if (!button) {
      button = document.createElement("div");
      button.className = "btn";
      button.textContent = "⬇";
      button.title = tr("Download this video");
      button.addEventListener("click", e => { e.preventDefault(); e.stopPropagation(); openPanel(); });
      button.addEventListener("mouseenter", prepare);
      shadow.appendChild(button);
    }
    button.style.display = "flex";
    place(v);
  }

  function hideButton() {
    if (button) button.style.display = "none";
  }

  function closePanel() {
    if (panel) { panel.remove(); panel = null; }
  }

  function openPanel() {
    ensureHost();
    closePanel();
    panel = document.createElement("div");
    panel.className = "panel";
    const r = (current || document.body).getBoundingClientRect();
    panel.style.top = Math.max(8, Math.min(window.innerHeight - 200, r.top + 44)) + "px";
    panel.style.left = Math.max(8, Math.min(window.innerWidth - 300, (conf && conf.rtl) ? r.left + 8 : r.right - 300)) + "px";
    panel.innerHTML = `<div class="head"><b>Barq Download</b><span class="x">✕</span></div>
      <div class="tabs"><span class="tab on" data-t="whole"></span><span class="tab" data-t="part"></span></div><div class="body"></div>`;
    panel.querySelector(".x").addEventListener("click", closePanel);
    const tabs = panel.querySelectorAll(".tab");
    tabs[0].textContent = tr("Whole video");
    tabs[1].textContent = tr("A part of it");
    tabs.forEach(tb => tb.addEventListener("click", () => {
      tabs.forEach(x => x.classList.toggle("on", x === tb));
      if (tb.dataset.t === "part") showPart(); else loadFormats();
    }));
    shadow.appendChild(panel);
    loadFormats();
  }

  function body() { return panel.querySelector(".body"); }

  let shown = 0;  // which tab content is on the panel now (an answer that comes late does not cover another tab)

  function showPart() {
    shown++;
    const b = body();
    b.innerHTML = "";
    const btn = document.createElement("button");
    btn.className = "act";
    btn.textContent = tr("Download a part of it…");
    btn.addEventListener("click", () => { send({type: "part", page: location.href}); closePanel(); });
    b.appendChild(btn);
  }

  function row(q, s, onClick) {
    const d = document.createElement("div");
    d.className = "row";
    const a = document.createElement("span");
    a.className = "q";
    a.textContent = q;
    const c = document.createElement("span");
    c.className = "s";
    c.textContent = s;
    d.appendChild(a);
    d.appendChild(c);
    d.addEventListener("click", onClick);
    return d;
  }

  // The program starts looking at the video as soon as the mouse comes to the button: when a quality is chosen,
  // the download starts from what it found instead of asking the site again.
  let prepared = "";
  function prepare() {
    if (prepared === location.href) return;
    prepared = location.href;
    send({type: "prepareVideo", page: location.href, referer: document.referrer || location.href});
  }

  const IS_YOUTUBE = /(^|\.)youtube(-nocookie)?\.com$/i.test(location.hostname);

  function codecOf(mime) {
    const m = (mime || "").toLowerCase();
    if (m.includes("av01")) return "AV1";
    if (/vp0?9/.test(m)) return "VP9";
    if (/hev1|hvc1/.test(m)) return "H.265";
    if (m.includes("avc1")) return "H.264";
    return "";
  }

  function classOf(h) {
    return h >= 2160 ? "4K" : h >= 1440 ? "2K" : h >= 1080 ? "Full HD" : h >= 720 ? "HD" : h ? "SD" : "";
  }

  function bytesOf(f, dur) {
    const n = parseInt(f.contentLength || "0", 10);
    if (n > 0) return n;
    const ms = parseInt(f.approxDurationMs || "0", 10) || dur * 1000;
    const br = f.averageBitrate || f.bitrate || 0;
    return ms && br ? Math.round(br / 8 * ms / 1000) : 0;
  }

  // The qualities of a YouTube video from its page (ytpage.js): one line for each height, sized like the file
  // the program will make (picture + sound in MP4). null when the page does not tell (the program is asked then).
  function quickFormats(text) {
    let j;
    try { j = JSON.parse(text); } catch (e) { return null; }
    const d = j && j.d, sd = j && j.s;
    if (!d || !sd || d.isLive || d.isUpcoming || (j.p && j.p.status && j.p.status !== "OK")) return null;
    const all = [].concat(sd.adaptiveFormats || [], sd.formats || []);
    if (!all.length || sd.drmParams || all.some(f => f.drmFamilies)) return null;
    const dur = parseInt(d.lengthSeconds || "0", 10) || 0;
    const audio = all.filter(f => /^audio\//.test(f.mimeType || "") && !f.isDrc &&
                                  !(f.audioTrack && f.audioTrack.audioIsDefault === false));
    const best = list => list.slice().sort((a, b) => (b.bitrate || 0) - (a.bitrate || 0))[0];
    const m4a = best(audio.filter(f => /^audio\/mp4/.test(f.mimeType))) || best(audio);
    const audioSize = m4a ? bytesOf(m4a, dur) : 0;
    const cmp = (a, b) => { for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return a[i] - b[i]; return 0; };
    const rank = {"AV1": 4, "VP9": 3, "H.265": 2, "H.264": 1};
    const byHeight = new Map();
    for (const f of all) {
      if (!/^video\//.test(f.mimeType || "") || !f.height) continue;
      const codec = codecOf(f.mimeType);
      const hdr = /2084|hlg|arib/i.test((f.colorInfo && f.colorInfo.transferCharacteristics) || "") ? 1 : 0;
      const score = [/^video\/mp4/.test(f.mimeType) ? 1 : 0, f.fps || 0, hdr, rank[codec] || 0, f.bitrate || 0];
      const old = byHeight.get(f.height);
      if (!old || cmp(score, old.score) > 0) byHeight.set(f.height, {f, codec, score});
    }
    const rows = [...byHeight.values()].sort((a, b) => b.f.height - a.f.height).map(({f, codec}) => {
      const short = Math.min(f.width || f.height, f.height);
      const withSound = /mp4a|opus/i.test(f.mimeType);
      return {height: f.height, label: ((f.qualityLabel || short + "p") + " " + classOf(short)).trim(), codec,
              size: bytesOf(f, dur) + (withSound ? 0 : audioSize)};
    });
    return rows.length ? {title: d.title || document.title, rows, audioSize} : null;
  }

  function showQuick(b, page, q) {
    b.innerHTML = "";
    const get = quality => {
      send({type: "downloadVideo", page, data: {page, url: page, quality, title: q.title}});
      closePanel();
    };
    q.rows.forEach(r => b.appendChild(row(r.label, ["MP4", r.codec, sizeText(r.size)].filter(Boolean).join(" · "),
                                          () => get(String(r.height)))));
    b.appendChild(row(tr("Audio MP3"), "", () => get("mp3")));
    b.appendChild(row(tr("Audio only (M4A)"), sizeText(q.audioSize), () => get("m4a")));
  }

  async function loadFormats() {
    const mine = ++shown;
    const b = body();
    b.innerHTML = `<div class="msg"></div>`;
    b.firstChild.textContent = tr("Looking at the video… (a few seconds)");
    const page = location.href;
    prepare();
    if (IS_YOUTUBE) {
      const pv = await send({type: "pageVideo"});
      if (!panel || mine !== shown) return;
      const q = pv && pv.text ? quickFormats(pv.text) : null;
      if (q) {
        showQuick(b, page, q);
        return;
      }
    }
    const r = await send({type: "videoInfo", page, referer: document.referrer || page});
    if (!panel || mine !== shown) return;
    b.innerHTML = "";
    const info = r && r.info;
    if (info && info.formats && info.formats.length) {
      const seen = new Set();
      info.formats.forEach(f => {
        const key = f.height + "-" + f.vcodec;
        if (seen.has(key)) return;
        seen.add(key);
        b.appendChild(row(f.label, [f.ext && f.ext.toUpperCase(), f.vcodec, sizeText(f.size)].filter(Boolean).join(" · "), () => {
          send({type: "downloadVideo", page, data: {page, url: page, quality: "id:" + f.id, title: info.title, fileSize: f.size}});
          closePanel();
        }));
      });
      b.appendChild(row(tr("Audio MP3"), "", () => { send({type: "downloadVideo", page, data: {page, url: page, quality: "mp3", title: info.title}}); closePanel(); }));
      b.appendChild(row(tr("Audio only (M4A)"), "", () => { send({type: "downloadVideo", page, data: {page, url: page, quality: "m4a", title: info.title}}); closePanel(); }));
    }
    const streams = (r && r.streams) || [];
    streams.filter(s => s.type === "hls" || s.type === "dash").forEach(s => {
      b.appendChild(row(tr("Video stream (HLS)"), "", () => {
        send({type: "downloadVideo", page, data: {page, url: s.url, stream: true, quality: "best", title: document.title}});
        closePanel();
      }));
    });
    streams.filter(s => s.type === "video" || s.type === "audio").forEach(s => {
      b.appendChild(row(s.type === "video" ? "MP4" : "Audio", sizeText(s.size), () => {
        send({type: "force", url: s.url, page});
        closePanel();
      }));
    });
    if (!b.children.length) {
      const m = document.createElement("div");
      m.className = "msg";
      m.textContent = (info && info.error) || (r && r.info && r.info.error) || tr("No video was found at this address.");
      b.appendChild(m);
    }
  }

  function bigVideo(v) {
    const r = v.getBoundingClientRect();
    return r.width >= 200 && r.height >= 110 && r.bottom > 0 && r.top < window.innerHeight;
  }

  function watch() {
    document.addEventListener("mouseover", e => {
      const v = e.target && e.target.closest ? e.target.closest("video") : null;
      if (v && bigVideo(v)) showButton(v);
    }, true);
    document.addEventListener("play", e => {
      if (e.target && e.target.tagName === "VIDEO" && bigVideo(e.target)) showButton(e.target);
    }, true);
    window.addEventListener("scroll", () => { if (current && button && button.style.display !== "none") place(current); }, true);
    window.addEventListener("resize", () => { if (current) place(current); });
    document.addEventListener("fullscreenchange", () => {
      if (host) {
        host.remove();
        host = null;
        button = null;
        panel = null;
      }
      if (current && conf && !(conf.hideFullscreen && document.fullscreenElement)) showButton(current);
    });
    document.addEventListener("click", e => {
      if (panel && host && !e.composedPath().includes(host)) closePanel();
    }, true);
  }

  api.runtime.onMessage.addListener((msg, _s, reply) => {
    if (msg.type === "openPanel") {
      const v = document.querySelector("video");
      if (v) current = v;
      if (v || window === window.top) openPanel();  // one panel: in the frame that has the video, else the page
    }
    reply && reply({});
  });

  send({type: "panelSettings", page: location.href}).then(c => {
    conf = c || {show: false};
    if (c && c.keyBrowser) keys = {browser: c.keyBrowser, force: c.keyForce || "None"};
    watch();
  });
})();
