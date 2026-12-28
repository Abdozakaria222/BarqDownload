"""Video downloads with yt-dlp: the information of a video or a playlist, the qualities, the download itself
(with joining of picture and sound, MP3, a part of a video) and the subtitles."""
import json
import os
import re
import signal
import subprocess
import tempfile
import threading
import time

from . import model, net, tools, util
from .i18n import N_, UserError
from .model import Segment

QUALITIES = [
    ("best", "Best quality (MP4)"),
    ("2160", "2160p 4K"),
    ("1440", "1440p 2K"),
    ("1080", "1080p Full HD"),
    ("720", "720p HD"),
    ("480", "480p SD"),
    ("360", "360p SD"),
    ("240", "240p"),
    ("144", "144p"),
    ("m4a", "Audio only (M4A)"),
    ("mp3", "Audio MP3"),
]


class VideoError(Exception):
    pass


def friendly_error(text):
    t = text or ""
    low = t.lower()
    if "drm" in low:
        return "This video is protected by its site (DRM): no download program can save it. It can only be watched on the site."
    if "sign in to confirm" in low or "login required" in low or "age" in low and "confirm" in low or "private video" in low \
            or "requires authentication" in low or "cookies" in low and "login" in low:
        return ("This video needs a login or an age check. Open it once in the browser where you are signed in "
                "(with the Barq Download extension), then try again.")
    if "unsupported url" in low or "no video formats found" in low or "no media found" in low:
        return "No video was found at this address."
    if "http error 429" in low or "too many requests" in low:
        return "The site is refusing for a moment (too many requests). Try again in a few minutes."
    if "unable to download webpage" in low or "getaddrinfo" in low or "timed out" in low or "connection" in low and "refused" in low:
        return "No internet connection - it will continue by itself when it is back…"
    m = re.search(r"ERROR:\s*(.+)", t)
    return (m.group(1) if m else t).strip()[:400] or "yt-dlp stopped with an error"


def base_args(s, item=None, cookie_file=None, cookies=None, referer=None, user_agent=None):
    a = ["--ignore-config", "--no-colors", "--newline", "--no-warnings", "--encoding", "utf-8"]
    ff = tools.ffmpeg_path()
    if ff:
        a += ["--ffmpeg-location", ff]
    deno = tools.deno_path()  # YouTube's checks take a moment in Deno; QuickJS is the slower engine yt-dlp falls back on
    if deno:
        a += ["--js-runtimes", "deno:" + deno]
    qjs = tools.qjs_path()
    if qjs:
        a += ["--js-runtimes", "quickjs:" + qjs]
    if s.proxy_mode == 2 and s.proxy_host:
        a += ["--proxy", f"http://{s.proxy_host}:{s.proxy_port}"]
    elif s.proxy_mode == 0:
        a += ["--proxy", ""]
    cookie_file = cookie_file or (item.cookie_file if item else None)
    cookies = cookies or (item.cookies if item else None)
    referer = referer or (item.referer if item else None)
    user_agent = user_agent or (item.user_agent if item else None) or s.user_agent
    if cookie_file and os.path.isfile(cookie_file):
        a += ["--cookies", cookie_file]
    elif cookies:
        a += ["--add-header", "Cookie:" + cookies]
    if referer:
        a += ["--referer", referer]
    if user_agent:
        a += ["--user-agent", user_agent]
    return a


def _run_json(args, timeout=180):
    exe = tools.ytdlp_path()
    if not exe:
        raise VideoError("yt-dlp is missing. Use Help > Check for updates (video downloader).")
    try:
        r = subprocess.run([exe] + args, capture_output=True, timeout=timeout, **tools.popen_flags())
    except subprocess.TimeoutExpired:
        raise VideoError("The site did not answer in time.")
    out = r.stdout.decode("utf-8", "replace")
    err = r.stderr.decode("utf-8", "replace")
    if r.returncode != 0 and not out.strip():
        raise VideoError(friendly_error(err))
    try:
        data = json.loads(out.strip().splitlines()[-1] if out.strip() else "{}")
    except ValueError:
        raise VideoError(friendly_error(err or out))
    if not isinstance(data, dict) or not data:
        raise VideoError(friendly_error(err) if err.strip() else "No video was found at this address.")
    return data


def get_info(s, url, cookie_file=None, cookies=None, referer=None, user_agent=None):
    return _run_json(base_args(s, cookie_file=cookie_file, cookies=cookies, referer=referer, user_agent=user_agent)
                     + ["-J", "--no-playlist", url])


class InfoCache:
    """What yt-dlp found on a video page, kept a few minutes. The browser's video button asks for it as soon as the
    mouse comes to the button, and the download then starts from it with --load-info-json instead of asking the
    site a second time (on YouTube every look takes several seconds)."""
    KEEP = 20 * 60

    def __init__(self):
        self._lock = threading.Lock()
        self._items = {}

    @staticmethod
    def key(url):
        u = (url or "").strip()
        m = re.match(r"https?://(?:www\.|m\.|music\.)?youtube(?:-nocookie)?\.com/(?:watch\?(?:[^#]*&)?v=|shorts/|live/|embed/)"
                     r"([\w-]{11})", u) or re.match(r"https?://youtu\.be/([\w-]{11})", u)
        if m:
            return "youtube:" + m.group(1)
        return u.split("#")[0]

    def start(self, s, url, cookie_file=None, cookies=None, referer=None, user_agent=None):
        """Starts looking at the page in the background (once); returns its entry."""
        k = self.key(url)
        now = time.time()
        with self._lock:
            for kk, e in list(self._items.items()):
                if e["state"] != "running" and now - e["time"] > self.KEEP:
                    del self._items[kk]
            e = self._items.get(k)
            if e is not None and e["state"] != "error":
                return e
            e = {"state": "running", "time": now, "info": None, "error": None, "event": threading.Event()}
            self._items[k] = e

        def run():
            try:
                info = get_info(s, url, cookie_file, cookies, referer, user_agent)
                if info.get("_type") == "playlist" and info.get("entries"):
                    info = next((x for x in info["entries"] if x), None) or info
                e["info"] = info
                e["state"] = "done"
            except Exception as x:  # noqa
                e["error"] = str(x)
                e["state"] = "error"
            finally:
                e["time"] = time.time()
                e["event"].set()

        threading.Thread(target=run, daemon=True, name="video-info").start()
        return e

    def get(self, s, url, cookie_file=None, cookies=None, referer=None, user_agent=None, timeout=170):
        e = self.start(s, url, cookie_file, cookies, referer, user_agent)
        e["event"].wait(timeout)
        if e["state"] == "done":
            return e["info"]
        if e["state"] == "error":
            raise VideoError(e["error"])
        raise VideoError("The site did not answer in time.")

    def lookup(self, url):
        """The entry of a page that is being looked at or was looked at a short time ago, else None."""
        with self._lock:
            e = self._items.get(self.key(url))
        if e is None or e["state"] == "error" or (e["state"] == "done" and time.time() - e["time"] > self.KEEP):
            return None
        return e

    def drop(self, url):
        with self._lock:
            self._items.pop(self.key(url), None)

    def put(self, url, info):
        """Keeps what is known about a page (the self-test gives its own)."""
        e = {"state": "done", "time": time.time(), "info": info, "error": None, "event": threading.Event()}
        e["event"].set()
        with self._lock:
            self._items[self.key(url)] = e


INFO = InfoCache()


def get_playlist(s, url, cookie_file=None, cookies=None, referer=None):
    d = _run_json(base_args(s, cookie_file=cookie_file, cookies=cookies, referer=referer)
                  + ["-J", "--flat-playlist", "--yes-playlist", url], timeout=300)
    entries = []
    for e in d.get("entries") or []:
        if not e:
            continue
        u = e.get("url") or e.get("webpage_url")
        if u and not u.startswith("http") and d.get("extractor_key") == "YoutubeTab":
            u = "https://www.youtube.com/watch?v=" + (e.get("id") or u)
        if not u:
            continue
        entries.append({"url": u, "title": e.get("title") or e.get("id") or u, "duration": e.get("duration") or 0})
    if not entries and d.get("webpage_url") and d.get("_type") != "playlist":
        entries.append({"url": d.get("webpage_url"), "title": d.get("title") or url, "duration": d.get("duration") or 0})
    return d.get("title") or "", entries


def format_args(quality, mp3_kbps=192):
    q = quality or "best"
    if q == "mp3":
        return ["-f", "ba/b", "-x", "--audio-format", "mp3", "--audio-quality", f"{int(mp3_kbps)}K"]
    if q == "m4a":
        return ["-f", "ba[ext=m4a]/ba/b", "-x", "--audio-format", "m4a"]
    if q.startswith("id:"):
        fid = q[3:]
        return ["-f", f"{fid}+ba/{fid}", "--merge-output-format", "mp4"]
    if q == "best":
        return ["-f", "bv*+ba/b", "-S", "ext:mp4:m4a", "--merge-output-format", "mp4"]
    h = int(q)
    return ["-f", f"bv*[height<={h}]+ba/b[height<={h}]/wv*+ba/w", "-S", f"res:{h},ext:mp4:m4a", "--merge-output-format", "mp4"]


def quality_label(h):
    if not h:
        return ""
    if h >= 2160:
        return "4K"
    if h >= 1440:
        return "2K"
    if h >= 1080:
        return "Full HD"
    if h >= 720:
        return "HD"
    return "SD"


def formats_for_panel(info):
    """Every quality of a video with its format and size, best first (for the browser's video button)."""
    out = []
    dur = info.get("duration") or 0
    audio = [f for f in info.get("formats") or [] if f.get("vcodec") in (None, "none") and f.get("acodec") not in (None, "none")]
    best_audio = max(audio, key=lambda f: f.get("abr") or f.get("tbr") or 0) if audio else None
    for f in info.get("formats") or []:
        if f.get("vcodec") in (None, "none") or (f.get("protocol") or "").startswith("mhtml"):
            continue
        h = f.get("height") or 0
        size = f.get("filesize") or f.get("filesize_approx") or 0
        if not size and f.get("tbr") and dur:
            size = int(f["tbr"] * 125 * dur)
        has_audio = f.get("acodec") not in (None, "none")
        if not has_audio and best_audio:
            size += best_audio.get("filesize") or best_audio.get("filesize_approx") or int((best_audio.get("abr") or 128) * 125 * dur)
        vc = (f.get("vcodec") or "").split(".")[0]
        out.append({"id": f.get("format_id"), "height": h, "fps": f.get("fps") or 0, "ext": f.get("ext"),
                    "vcodec": {"avc1": "H.264", "vp09": "VP9", "vp9": "VP9", "av01": "AV1", "hev1": "H.265", "hvc1": "H.265"}.get(vc, vc),
                    "size": int(size or 0), "audio": has_audio, "label": f"{h}p {quality_label(h)}".strip() if h else (f.get("format_note") or f.get("format_id"))})
    out.sort(key=lambda x: (x["height"], x["size"]), reverse=True)
    return out


def guess_size(info, quality):
    try:
        if quality in ("mp3", "m4a"):
            a = [f for f in info.get("formats") or [] if f.get("vcodec") in (None, "none")]
            f = max(a, key=lambda f: f.get("abr") or 0)
            return int(f.get("filesize") or f.get("filesize_approx") or 0)
        fs = formats_for_panel(info)
        if quality and quality.startswith("id:"):
            fs = [f for f in fs if f["id"] == quality[3:]]
        elif quality and quality != "best":
            fs = [f for f in fs if f["height"] <= int(quality)]
        return fs[0]["size"] if fs else 0
    except Exception:
        return 0


PROGRESS = ("download:BARQ|%(progress.status)s|%(progress.downloaded_bytes)s|%(progress.total_bytes)s|"
            "%(progress.total_bytes_estimate)s|%(progress.speed)s|%(progress.eta)s|%(progress.fragment_index)s|"
            "%(progress.fragment_count)s|%(info.format_id)s")


def kill_tree(p):
    if p is None or p.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, **tools.popen_flags())
        else:
            os.killpg(os.getpgid(p.pid), signal.SIGTERM)
    except Exception:
        try:
            p.kill()
        except Exception:
            pass


def _num(v):
    try:
        if v in (None, "NA", "None", ""):
            return None
        return float(v)
    except ValueError:
        return None


def _retry(fn, *args):
    """A file an antivirus is still reading can't be moved or removed for a moment: try a few times."""
    for i in range(8):
        try:
            return fn(*args)
        except FileNotFoundError:
            return None
        except OSError:
            if i == 7:
                raise
            time.sleep(0.4)


def _cookie_header(text):
    """The Cookie header from yt-dlp's "cookies" field of a format ("a=1; Domain=...; Path=/; b=2; ...")."""
    attrs = {"domain", "path", "expires", "max-age", "secure", "httponly", "samesite", "comment", "version", "priority"}
    out = []
    for part in (text or "").split(";"):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        if k.strip() and k.strip().lower() not in attrs:
            out.append(f"{k.strip()}={v.strip()}")
    return "; ".join(out) or None


class VideoJob:
    """Downloads one video (or audio, or a part of a video). yt-dlp finds the picture and the sound; when they are
    plain files, the program downloads them itself with all its connections (like any other file), then FFmpeg
    joins them. Streams made of many small pieces (HLS, DASH) and parts of a video are left to yt-dlp."""
    own_speed = True  # yt-dlp tells the speed; with the program's own connections the manager measures it

    def __init__(self, item, settings, rate_kbs, on_phase, on_done, on_fail, on_stop, engine=None):
        self.item = item
        self.engine = engine
        self.dl = None
        self.plan_info = None
        self.plan_cmd = None
        self.parts_used = 0
        self.s = settings
        self.rate_kbs = rate_kbs
        self.on_phase = on_phase
        self.on_done = on_done
        self.on_fail = on_fail
        self.on_stop = on_stop
        self.proc = None
        self.stopped = False
        self.final_path = None
        self.errors = []
        import collections
        self.lines = collections.deque(maxlen=60)
        self.cmd = None
        self._parts_done = 0
        self._cur_fmt = None
        self._part_sizes = {}

    def start(self):
        threading.Thread(target=self._run_safe, daemon=True, name=f"video-{self.item.id}").start()

    def stop(self):
        self.stopped = True
        kill_tree(self.proc)
        dl = self.dl
        if dl is not None:
            dl.stop()

    def set_connections(self, n):
        """The Connections box of the download's window: changes at once, even while it downloads."""
        self.item.connections = max(1, min(64, int(n)))
        dl = self.dl
        if dl is not None:
            dl.set_connections(n)

    def _info_file(self):
        """A file with what the browser's video button already found on this page (if it is still fresh): then
        yt-dlp starts downloading at once instead of looking at the page again."""
        it = self.item
        e = INFO.lookup(it.url)
        if e is None:
            return None
        if e["state"] == "running":
            self.on_phase(N_("Looking at the video… (a few seconds)"))
            end = time.time() + 170
            while not e["event"].wait(0.3) and not self.stopped and time.time() < end:
                pass
        if self.stopped or e["state"] != "done" or not isinstance(e.get("info"), dict) or not e["info"].get("formats"):
            return None
        return self._write_info(e["info"])

    def _write_info(self, info):
        path = os.path.join(tempfile.gettempdir(), f"barq-video-{self.item.id}.info.json")
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(info, f)
        except (OSError, TypeError, ValueError):
            return None
        return path

    def _cmd(self, info_file=None):
        it = self.item
        exe = tools.ytdlp_path()
        if not exe:
            raise VideoError("yt-dlp is missing. Use Help > Check for updates (video downloader).")
        stem = util.base_of(it.file_name) or "video"
        out = os.path.join(it.dir, stem.replace("%", "%%") + ".%(ext)s")
        a = [exe] + base_args(self.s, it)
        a += format_args(it.v_quality, self.s.mp3_kbps)
        a += ["--no-playlist", "--no-simulate", "--continue", "--part",
              "--retries", "infinite", "--fragment-retries", "infinite", "--retry-sleep", "exp=1:20",
              "--socket-timeout", "30", "--concurrent-fragments", str(max(1, min(16, it.connections))),
              "--progress", "--progress-template", PROGRESS, "--print", "after_move:BARQFILE|%(filepath)s",
              "--print", "video:BARQINFO|%(filesize,filesize_approx)s|%(format_id)s|%(ext)s",
              "--windows-filenames", "-o", out]
        if it.v_start is not None and it.v_start >= 0 and it.v_end and it.v_end > 0:
            a += ["--download-sections", f"*{it.v_start:.2f}-{it.v_end:.2f}"]
            if it.v_exact:
                a += ["--force-keyframes-at-cuts"]
        if self.rate_kbs and self.rate_kbs > 0:
            a += ["-r", f"{int(self.rate_kbs)}K"]
        if info_file:
            a += ["--load-info-json", info_file]  # yt-dlp asks the page again by itself if these links stopped working
        else:
            a.append(it.url)
        return a

    def _run_safe(self):
        try:
            self._run()
        except Exception as e:  # noqa
            if self.stopped:
                self.on_stop()
            else:
                self.on_fail(e)

    def _run(self):
        info_file = self._info_file()
        if self.stopped:
            self.on_stop()
            return
        try:
            it = self.item
            part_of_video = it.v_start is not None and it.v_start >= 0 and it.v_end and it.v_end > 0
            plan = self._plan(info_file) if self.engine is not None and not part_of_video else None
            if self.stopped:
                self.on_stop()
                return
            if plan:
                self.own_speed = False
                if self._run_fast(plan) != "yt-dlp":
                    return
                self.own_speed = True
            elif not info_file and self.plan_info:
                info_file = self._write_info(self.plan_info)  # yt-dlp goes on from what it found just now
            self._run_ytdlp(info_file)
        finally:
            if info_file:
                try:
                    os.remove(info_file)
                except OSError:
                    pass

    # ------------------------------------------------------------ the program's own connections

    def _capture(self, cmd, timeout):
        """Runs yt-dlp or FFmpeg and waits (a stop ends it); returns (code, stdout, stderr)."""
        kw = dict(stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
        kw.update(tools.popen_flags())
        if os.name != "nt":
            kw["start_new_session"] = True
        self.proc = p = subprocess.Popen(cmd, **kw)
        try:
            out, err = p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            kill_tree(p)
            out, err = p.communicate()
            return -1, out or b"", (err or b"") + b"\nERROR: timed out"
        finally:
            self.proc = None
        return p.returncode, out or b"", err or b""

    def _plan(self, info_file):
        """The files yt-dlp chose (picture, sound) with their addresses, or None when they are not plain files."""
        it = self.item
        if it.v_streams and time.time() - (it.v_plan_time or 0) < 4 * 3600 and all(x.get("url") for x in it.v_streams):
            return {"streams": it.v_streams}
        exe = tools.ytdlp_path()
        if not exe:
            raise VideoError("yt-dlp is missing. Use Help > Check for updates (video downloader).")
        args = [exe] + base_args(self.s, it) + format_args(it.v_quality, self.s.mp3_kbps) + ["--no-playlist", "-j"]
        data = None
        for src in ((["--load-info-json", info_file]) if info_file else None, [it.url]):
            if src is None:
                continue
            if src[0] != "--load-info-json":
                self.on_phase(N_("Looking at the video… (a few seconds)"))
            self.plan_cmd = args + src
            rc, out, err = self._capture(args + src, 240)
            if self.stopped:
                return None
            lines = [x for x in out.decode("utf-8", "replace").splitlines() if x.strip().startswith("{")]
            try:
                data = json.loads(lines[-1]) if lines else None
            except ValueError:
                data = None
            if isinstance(data, dict):
                break
            if src[0] == "--load-info-json":
                INFO.drop(it.url)
                continue
            raise VideoError(friendly_error(err.decode("utf-8", "replace") or f"yt-dlp stopped (code {rc})"))
        if not isinstance(data, dict):
            return None
        if data.get("_type") == "playlist" and data.get("entries"):
            data = next((x for x in data["entries"] if x), None) or data
        self.plan_info = data
        fmts = data.get("requested_formats") or [data]
        stem = util.base_of(it.file_name) or "video"
        old = {x.get("fid"): x for x in (it.v_streams or [])}
        streams = []
        for f in fmts:
            url = f.get("url")
            if str(f.get("protocol") or "") not in ("http", "https") or not url or f.get("fragments"):
                return None
            fid = util.sanitize(str(f.get("format_id") or len(streams)))
            ext = f.get("ext") or "mp4"
            st = {"fid": fid, "ext": ext, "url": url, "headers": f.get("http_headers") or {}, "cookies": f.get("cookies") or "",
                  "chunk": int((f.get("downloader_options") or {}).get("http_chunk_size") or 0),
                  "size": int(f.get("filesize") or f.get("filesize_approx") or 0), "probed": False,
                  "video": f.get("vcodec") not in (None, "none"), "audio": f.get("acodec") not in (None, "none"),
                  "acodec": str(f.get("acodec") or ""), "done": False, "path": os.path.join(it.dir, f"{stem}.f{fid}.{ext}")}
            o = old.get(fid)
            if o and o.get("path") == st["path"]:
                st.update(done=bool(o.get("done")), probed=bool(o.get("probed")), size=o.get("size") or st["size"])
            streams.append(st)
        if len(streams) > 2:
            return None
        for fid, o in old.items():  # a different choice this time: its old pieces are of no use
            if fid not in {x["fid"] for x in streams}:
                for path in (o.get("path"), (o.get("path") or "") + ".part"):
                    try:
                        if path and os.path.isfile(path):
                            os.remove(path)
                    except OSError:
                        pass
        it.v_streams = streams
        it.v_plan_time = time.time()
        it.v_format = "+".join(x["fid"] for x in streams)
        if data.get("title") and not it.v_title:
            it.v_title = data.get("title")
        return {"streams": streams}

    def _run_fast(self, plan):
        """Downloads the files of the plan one after the other with all the connections, then joins them.
        Returns "done", "stopped", "failed", or "yt-dlp" when the site refused the program's connections."""
        it = self.item
        streams = plan["streams"]
        it.resumable = None
        it.size = sum(max(0, x["size"]) for x in streams) or -1
        for i, st in enumerate(streams):
            if st["done"] and os.path.isfile(st["path"]):
                continue
            st["done"] = False
            r = self._fetch(i, st, streams)
            if r != "done":
                return r
        return self._join(streams)

    def _fetch(self, i, st, streams):
        from .http_dl import SegmentedDownloader
        it = self.item
        e = self.engine
        sub = model.Item(f"{it.id}.{i}", model.HTTP, st["url"])
        headers = dict(st.get("headers") or {})
        sub.user_agent = headers.pop("User-Agent", None) or it.user_agent
        sub.referer = headers.pop("Referer", None)
        sub.cookies = _cookie_header(st.get("cookies"))
        sub.headers = headers
        sub.chunk_size = st.get("chunk") or 0
        sub.connections = it.connections
        part = st["path"] + ".part"
        if it.v_stream_index == i and it.segments and st.get("probed") and os.path.isfile(part):
            sub.segments = it.segments  # go on where it stopped
            sub.size = st["size"]
        else:
            try:
                if os.path.isfile(part):
                    os.remove(part)
            except OSError:
                pass
            sub.segments = []
        it.v_stream_index = i
        before = sum(max(0, x["size"]) for x in streams if x["done"])
        result = {}

        def on_probe(info):
            if (info.content_type or "").startswith("text/html"):
                raise UserError("This address opens a web page, not a file. The link may have expired or need a login.")
            if info.size > 0:
                st["size"] = info.size
            st["probed"] = True
            it.resumable = info.resumable
            it.size = sum(max(0, x["size"]) for x in streams) or -1
            it.phase = None

        dl = SegmentedDownloader(sub, lambda: part, e["cfg"], e["retries"], e["limiter"], e["global_limiter"], e["quota"],
                                 on_probe, lambda: result.setdefault("r", "done"), lambda err: result.setdefault("r", err),
                                 lambda: result.setdefault("r", "stopped"))
        self.dl = dl
        if self.stopped:
            dl.stop()
        ended = threading.Event()

        def mirror():  # the item shows the file being downloaded now
            while not ended.wait(0.3):
                it.segments = sub.segments
                it.seg_size = sub.size if sub.size and sub.size > 0 else 0
                it.downloaded = before + sub.downloaded
                if it.size < it.downloaded:
                    it.size = it.downloaded
                self.on_phase(None)

        threading.Thread(target=mirror, daemon=True, name=f"video-{it.id}-show").start()
        try:
            dl._run_safe()
        finally:
            ended.set()
            self.dl = None
        it.segments = sub.segments
        it.downloaded = before + sub.downloaded
        self.parts_used = max(self.parts_used, len(sub.segments))
        r = result.get("r")
        if r == "done":
            try:
                _retry(os.replace, part, st["path"])
            except OSError as x:
                self.on_fail(UserError("Could not move the file:\n\n{}", x))
                return "failed"
            st["done"] = True
            it.segments = []
            it.seg_size = 0
            return "done"
        if r == "stopped" or self.stopped:
            self.on_stop()
            return "stopped"
        if isinstance(r, net.HttpError) and r.code in (401, 403, 410):
            it.v_plan_time = 0  # these addresses do not work (any more): the next try asks the site again
            if before == 0 and sub.downloaded == 0:
                it.v_streams = None
                it.segments = []
                return "yt-dlp"
        self.on_fail(r if isinstance(r, Exception) else VideoError(str(r)))
        return "failed"

    def _ffmpeg(self, args):
        ff = tools.ffmpeg_path()
        if not ff and self.engine is not None:
            try:
                ff = tools.ensure_ffmpeg(self.engine["cfg"])
            except Exception:  # noqa
                ff = None
        if not ff:
            return False, "FFmpeg is missing"
        rc, _out, err = self._capture([ff, "-y", "-nostdin", "-loglevel", "error"] + args, None)
        return rc == 0 and os.path.isfile(args[-1]) and os.path.getsize(args[-1]) > 0, err.decode("utf-8", "replace")

    def _join(self, streams):
        """The picture and the sound become one file (or the sound becomes MP3 / M4A)."""
        it = self.item
        q = it.v_quality or "best"
        stem = util.base_of(it.file_name) or "video"
        if q in ("mp3", "m4a"):
            ext = q
        elif len(streams) > 1:
            ext = "mp4"
        else:
            ext = streams[0]["ext"]
        name = f"{stem}.{ext}"
        if os.path.exists(os.path.join(it.dir, name)) and not it.overwrite:
            name = util.unique_name(it.dir, name)
        final = os.path.join(it.dir, name)
        tmp = os.path.join(it.dir, f"{stem}.temp.{ext}")
        it.downloaded = it.size = sum(os.path.getsize(x["path"]) for x in streams if os.path.isfile(x["path"])) or it.size
        it.segments = []
        it.seg_size = 0
        ok, err = True, ""
        if q == "mp3":
            self.on_phase(N_("Making the MP3 file"))
            ok, err = self._ffmpeg(["-i", streams[0]["path"], "-vn", "-map", "0:a:0", "-c:a", "libmp3lame",
                                    "-b:a", f"{int(self.s.mp3_kbps or 192)}k", tmp])
        elif q == "m4a":
            self.on_phase(N_("Making the M4A file"))
            aac = streams[0]["acodec"].startswith("mp4a")
            ok, err = self._ffmpeg(["-i", streams[0]["path"], "-vn", "-map", "0:a:0"] +
                                   (["-c:a", "copy"] if aac else ["-c:a", "aac", "-b:a", "192k"]) + [tmp])
        elif len(streams) > 1:
            self.on_phase(N_("Joining the picture and the sound"))
            v = next((x for x in streams if x["video"]), streams[0])
            a = next(x for x in streams if x is not v)
            base = ["-i", v["path"], "-i", a["path"], "-map", "0:v:0", "-map", "1:a:0"]
            ok, err = self._ffmpeg(base + ["-c", "copy", "-movflags", "+faststart", tmp])
            if not ok and not self.stopped:  # a sound MP4 cannot hold as it is: only the sound is made again
                ok, err = self._ffmpeg(base + ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", tmp])
        else:
            try:
                os.replace(streams[0]["path"], tmp)
            except OSError as x:
                ok, err = False, str(x)
        if self.stopped:
            self.on_stop()
            return "stopped"
        if not ok:
            try:
                if os.path.isfile(tmp):
                    os.remove(tmp)
            except OSError:
                pass
            self.on_fail(VideoError("FFmpeg: " + (err.strip().splitlines() or ["?"])[-1][:300]))
            return "failed"
        try:
            _retry(os.replace, tmp, final)
        except OSError as x:
            self.on_fail(UserError("Could not move the file:\n\n{}", x))
            return "failed"
        for x in streams:
            try:
                if os.path.isfile(x["path"]):
                    _retry(os.remove, x["path"])
            except OSError:
                pass
        it.v_streams = None
        it.v_stream_index = 0
        self.final_path = final
        try:
            it.size = it.downloaded = os.path.getsize(final)
        except OSError:
            pass
        it.phase = None
        self.on_done(final)
        return "done"

    # ------------------------------------------------------------ yt-dlp downloads it

    def _run_ytdlp(self, info_file):
        it = self.item
        cmd = self._cmd(info_file)
        self.cmd = cmd
        kw = dict(stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        kw.update(tools.popen_flags())
        if os.name != "nt":
            kw["start_new_session"] = True
        self.on_phase(N_("Connecting…"))
        self.proc = subprocess.Popen(cmd, **kw)
        seg = Segment(0, -1, 0)
        seg.active = True
        it.segments = [seg]
        for raw in self.proc.stdout:
            line = raw.decode("utf-8", "replace").rstrip()
            self.lines.append(line)
            self._line(line, seg)
        rc = self.proc.wait()
        seg.active = False
        if self.stopped:
            self.on_stop()
            return
        if rc != 0 or not self.final_path:
            if info_file:
                INFO.drop(it.url)  # the next try looks at the page again
            raise VideoError(friendly_error("\n".join(self.errors[-5:]) or f"yt-dlp stopped (code {rc})"))
        try:
            it.size = os.path.getsize(self.final_path)
            it.downloaded = it.size
        except OSError:
            pass
        seg.state = "Finished"
        self.on_done(self.final_path)

    def _line(self, line, seg):
        it = self.item
        if line.startswith("BARQ|"):
            p = line.split("|")
            if len(p) < 10:
                return
            fmt = p[9]
            done, total, est, speed, eta = _num(p[2]), _num(p[3]), _num(p[4]), _num(p[5]), _num(p[6])
            fi, fc = _num(p[7]), _num(p[8])
            if fmt != self._cur_fmt:
                if self._cur_fmt is not None:
                    self._parts_done += self._part_sizes.get(self._cur_fmt, 0)
                self._cur_fmt = fmt
            size = total or est
            if size:
                self._part_sizes[fmt] = int(size)
            cur = int(done or 0)
            it.downloaded = self._parts_done + cur
            known = self._parts_done + int(size or 0)
            if it.size <= 0 or known > it.size:
                it.size = known
            it.speed = int(speed or 0)
            it.eta = int(eta) if eta is not None else -1
            seg.downloaded = it.downloaded
            seg.state = "Receiving data…"
            if fc and fc > 1:
                it.phase = [N_("{}/{} parts"), [int(fi or 0), int(fc)]]
            elif "+" in (it.v_format or ""):
                it.phase = None
            else:
                it.phase = None
            self.on_phase(None)
            return
        if line.startswith("BARQINFO|"):
            p = line.split("|")
            sz = _num(p[1]) if len(p) > 1 else None
            if sz and sz > 0:
                it.size = int(sz)
            if len(p) > 2:
                it.v_format = p[2]
            return
        if line.startswith("BARQFILE|"):
            self.final_path = line.split("|", 1)[1].strip()
            return
        if line.startswith("[Merger]"):
            self.on_phase(N_("Joining the picture and the sound"))
        elif line.startswith("[ExtractAudio]"):
            self.on_phase(N_("Making the MP3 file") if (it.v_quality == "mp3") else N_("Making the M4A file"))
        elif line.startswith("[VideoConvertor]") or line.startswith("[VideoRemuxer]") or line.startswith("[FixupM3u8]"):
            self.on_phase(N_("Making the MP4 file"))
        elif line.startswith("[MoveFiles]"):
            self.on_phase(N_("Moving the file to its folder"))
        elif "download-sections" in line or line.startswith("[download] Downloading section") or "[ffmpeg]" in line and it.v_start >= 0:
            self.on_phase(N_("Cutting the part"))
        elif line.startswith("ERROR:") or line.startswith("WARNING: [") and "Unable" in line:
            self.errors.append(line)


def ff_ok():
    return bool(tools.ffmpeg_path())


def download_subtitles(s, item, video_path, langs, cancelled=lambda: False):
    """One language at a time with a short pause; a language refused for a moment (HTTP 429) is asked again.
    Returns the languages that were refused."""
    exe = tools.ytdlp_path()
    if not exe or not langs:
        return []
    refused = []
    stem = os.path.splitext(video_path)[0]
    for i, lang in enumerate(langs):
        if cancelled():
            break
        ok = False
        for attempt in range(3):
            if i or attempt:
                time.sleep(3 + attempt * 10)
            cmd = [exe] + base_args(s, item) + ["--skip-download", "--write-subs", "--write-auto-subs", "--sub-langs", lang,
                                                "--sub-format", "srt/vtt/best", "--convert-subs", "srt", "--no-playlist",
                                                "-o", stem.replace("%", "%%") + ".%(ext)s", item.url]
            try:
                r = subprocess.run(cmd, capture_output=True, timeout=300, **tools.popen_flags())
            except Exception:
                continue
            text = (r.stdout + r.stderr).decode("utf-8", "replace")
            if "429" in text or "Too Many Requests" in text:
                continue
            ok = True
            break
        if not ok:
            refused.append(lang)
    return refused


def make_preview(s, url, start, end, cookie_file=None, cookies=None, referer=None):
    """A small copy of the chosen part, to check it before downloading."""
    exe = tools.ytdlp_path()
    if not exe:
        raise VideoError("yt-dlp is missing.")
    d = tempfile.mkdtemp(prefix="barq-preview-")
    out = os.path.join(d, "preview.%(ext)s")
    cmd = [exe] + base_args(s, cookie_file=cookie_file, cookies=cookies, referer=referer) + [
        "-f", "b[height<=480]/bv*[height<=480]+ba/w", "--merge-output-format", "mp4", "--no-playlist",
        "--download-sections", f"*{start:.2f}-{end:.2f}", "--force-keyframes-at-cuts", "--print", "after_move:%(filepath)s",
        "--no-simulate", "-o", out, url]
    r = subprocess.run(cmd, capture_output=True, timeout=600, **tools.popen_flags())
    path = r.stdout.decode("utf-8", "replace").strip().splitlines()
    if r.returncode != 0 or not path or not os.path.exists(path[-1]):
        raise VideoError(friendly_error(r.stderr.decode("utf-8", "replace")))
    return path[-1]


def write_cookie_file(cookies, folder, name):
    """Cookies of the browser (list of dicts from the extension) as a Netscape cookies.txt for yt-dlp."""
    if not cookies or not isinstance(cookies, list):
        return None
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    lines = ["# Netscape HTTP Cookie File"]
    for c in cookies:
        try:
            dom = c.get("domain", "")
            inc = "TRUE" if dom.startswith(".") else "FALSE"
            exp = int(c.get("expirationDate") or 0)
            lines.append("\t".join([dom, inc, c.get("path", "/"), "TRUE" if c.get("secure") else "FALSE", str(exp),
                                    c.get("name", ""), c.get("value", "")]))
        except Exception:
            continue
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path
