"""The helper programs of the video downloader: yt-dlp, ffmpeg (joins picture and sound, makes MP3), and Deno and
QuickJS (yt-dlp runs YouTube's checks in a JavaScript engine: Deno does it in a moment, QuickJS is the small engine
it falls back on). They come with the setup, and yt-dlp is updated every day."""
import hashlib
import io
import os
import shutil
import subprocess
import sys
import threading
import time
import zipfile

from . import config, net

YTDLP_ZIP = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp_win.zip"
YTDLP_SUMS = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/SHA2-256SUMS"
FFMPEG_ZIP = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip"
QJS_API = "https://api.github.com/repos/quickjs-ng/quickjs/releases/latest"

CREATE_NO_WINDOW = 0x08000000
_lock = threading.Lock()


def popen_flags():
    return {"creationflags": CREATE_NO_WINDOW} if config.IS_WIN else {}


def _bundled(*parts):
    return os.path.join(config.app_dir(), "tools", *parts)


def _user(*parts):
    return os.path.join(config.tools_dir(), *parts)


def ytdlp_path():
    if config.IS_WIN:
        for p in (_user("yt-dlp", "yt-dlp.exe"), _bundled("yt-dlp", "yt-dlp.exe")):
            if os.path.isfile(p):
                return p
        return None
    p = shutil.which("yt-dlp") or os.path.join(os.path.dirname(sys.executable), "yt-dlp")
    return p if os.path.exists(p) else None


def ffmpeg_path():
    if config.IS_WIN:
        for p in (_bundled("ffmpeg.exe"), _user("ffmpeg.exe")):
            if os.path.isfile(p):
                return p
        return None
    return shutil.which("ffmpeg")


def qjs_path():
    if config.IS_WIN:
        for p in (_user("qjs.exe"), _bundled("qjs.exe")):
            if os.path.isfile(p):
                return p
        return None
    return shutil.which("qjs")


def deno_path():
    if config.IS_WIN:
        p = _bundled("deno.exe")
        return p if os.path.isfile(p) else None
    return shutil.which("deno")


def ytdlp_version():
    p = ytdlp_path()
    if not p:
        return ""
    try:
        r = subprocess.run([p, "--version"], capture_output=True, text=True, timeout=60, **popen_flags())
        return r.stdout.strip()
    except Exception:
        return ""


def _download(url, cfg, limit=400 * 1024 * 1024):
    r = net.open_url(net.Req(url), cfg)
    try:
        if r.status != 200:
            raise net.HttpError(r.status, f"HTTP {r.status}")
        buf = io.BytesIO()
        while True:
            c = r.read(256 * 1024)
            if not c:
                break
            buf.write(c)
            if buf.tell() > limit:
                raise IOError("file too big")
        return buf.getvalue()
    finally:
        r.close()


def _state():
    return config.load_json("tools.json", {})


def _save_state(st):
    config.save_json("tools.json", st)


def update_ytdlp(cfg, force=False):
    """Returns (changed, version). Raises on errors when force is True."""
    if not config.IS_WIN:
        return False, ytdlp_version()
    with _lock:
        st = _state()
        if not force and time.time() - st.get("ytdlp_checked", 0) < 20 * 3600 and ytdlp_path():
            return False, st.get("ytdlp_version", "")
        sums = _download(YTDLP_SUMS, cfg, 1024 * 1024).decode("utf-8", "replace")
        want = None
        for line in sums.splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[1].lstrip("*") == "yt-dlp_win.zip":
                want = parts[0].lower()
        if not want:
            raise IOError("yt-dlp_win.zip is not in SHA2-256SUMS")
        cur = _user("yt-dlp", "current.txt")
        have = open(cur).read().strip() if os.path.isfile(cur) else ""
        if have == want and ytdlp_path():
            st["ytdlp_checked"] = time.time()
            _save_state(st)
            return False, st.get("ytdlp_version") or ytdlp_version()
        data = _download(YTDLP_ZIP, cfg)
        if hashlib.sha256(data).hexdigest() != want:
            raise IOError("the downloaded yt-dlp does not match its SHA-256")
        tmp = _user("yt-dlp.new")
        shutil.rmtree(tmp, ignore_errors=True)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for n in z.namelist():
                if n.startswith("/") or ".." in n.replace("\\", "/").split("/"):
                    raise IOError("bad file name in yt-dlp_win.zip")
            z.extractall(tmp)
        exe = None
        for root, _dirs, files in os.walk(tmp):
            if "yt-dlp.exe" in files:
                exe = root
                break
        if not exe:
            raise IOError("yt-dlp.exe is not in yt-dlp_win.zip")
        with open(os.path.join(exe, "current.txt"), "w") as f:
            f.write(want)
        final = _user("yt-dlp")
        old = _user("yt-dlp.old")
        shutil.rmtree(old, ignore_errors=True)
        if os.path.isdir(final):
            os.replace(final, old)
        os.replace(exe, final)
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.rmtree(old, ignore_errors=True)
        ver = ytdlp_version()
        st.update(ytdlp_checked=time.time(), ytdlp_version=ver)
        _save_state(st)
        return True, ver


def ensure_ffmpeg(cfg):
    """ffmpeg comes with the setup; when an antivirus removed it, it is downloaded again."""
    p = ffmpeg_path()
    if p or not config.IS_WIN:
        return p
    with _lock:
        data = _download(FFMPEG_ZIP, cfg, 600 * 1024 * 1024)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            name = next((n for n in z.namelist() if n.endswith("/bin/ffmpeg.exe")), None)
            if not name:
                raise IOError("ffmpeg.exe is not in the archive")
            tmp = _user("ffmpeg.exe.new")
            with z.open(name) as src, open(tmp, "wb") as dst:
                shutil.copyfileobj(src, dst)
            os.replace(tmp, _user("ffmpeg.exe"))
    return ffmpeg_path()


def update_qjs(cfg):
    if not config.IS_WIN:
        return
    with _lock:
        st = _state()
        if time.time() - st.get("qjs_checked", 0) < 7 * 24 * 3600 and qjs_path():
            return
        import json
        rel = json.loads(_download(QJS_API, cfg, 2 * 1024 * 1024).decode("utf-8"))
        tag = rel.get("tag_name", "")
        if tag and tag == st.get("qjs_tag") and qjs_path():
            st["qjs_checked"] = time.time()
            _save_state(st)
            return
        asset = next((a for a in rel.get("assets", []) if a.get("name") == "qjs-windows-x86_64.exe"), None)
        if not asset:
            return
        data = _download(asset["browser_download_url"], cfg, 64 * 1024 * 1024)
        digest = (asset.get("digest") or "").lower()
        if digest.startswith("sha256:") and hashlib.sha256(data).hexdigest() != digest[7:]:
            raise IOError("qjs.exe does not match its SHA-256")
        tmp = _user("qjs.exe.new")
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, _user("qjs.exe"))
        st.update(qjs_checked=time.time(), qjs_tag=tag)
        _save_state(st)


def daily_update(cfg, log=lambda m: None):
    for fn in (update_ytdlp, update_qjs):
        try:
            fn(cfg)
        except Exception as e:  # noqa
            log(f"{fn.__name__}: {e}")
