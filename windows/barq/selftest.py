"""Checks a built copy of the program from the command line (used by the build): the engine parts, the helper
programs, a real download, the link for the browser, and pictures of every window in some looks and languages.
BarqDownload.exe --selftest <folder> [--net] [--shots]"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import traceback


def run(args):
    out = os.path.abspath(args[0] if args and not args[0].startswith("--") else "selftest")
    os.makedirs(out, exist_ok=True)
    os.environ["BARQ_DATA"] = os.path.join(out, "data")
    report = {}
    ok = True

    def check(name, fn, soft=False):
        nonlocal ok
        t0 = time.time()
        try:
            r = fn()
            report[name] = {"ok": True, "result": r, "seconds": round(time.time() - t0, 2)}
        except Exception as e:  # noqa
            if not soft:
                ok = False
            report[name] = {"ok": False, "error": f"{e.__class__.__name__}: {e}", "trace": traceback.format_exc()[-1500:]}

    from . import config, tools, torrent, video

    def t_libtorrent():
        import libtorrent as lt
        ses = lt.session({"listen_interfaces": "127.0.0.1:0", "enable_dht": False})
        return lt.__version__ if hasattr(lt, "__version__") else lt.version

    def t_tools():
        res = {}
        found = [("yt-dlp", tools.ytdlp_path()), ("ffmpeg", tools.ffmpeg_path()), ("qjs", tools.qjs_path())]
        if config.IS_WIN:
            found.append(("deno", tools.deno_path()))
        for name, path in found:
            if not path:
                raise IOError(f"{name} is missing")
            arg = "-version" if name == "ffmpeg" else "--version"
            if name == "qjs":
                arg = "-h"
            r = subprocess.run([path, arg], capture_output=True, timeout=120, **tools.popen_flags())
            res[name] = (r.stdout or r.stderr).decode("utf-8", "replace").strip().splitlines()[0][:80] if (r.stdout or r.stderr) else f"rc={r.returncode}"
        # yt-dlp must see the JavaScript engines it is given (it lists them in its report before it starts)
        r = subprocess.run([tools.ytdlp_path(), "-v", "--simulate"] + video.base_args(config.Settings()) + ["http://127.0.0.1:9/"],
                           capture_output=True, timeout=120, **tools.popen_flags())
        text = (r.stdout + r.stderr).decode("utf-8", "replace")
        line = next((x for x in text.splitlines() if "JS runtimes" in x), "")
        res["js runtimes"] = line.split(":", 1)[-1].strip()
        if config.IS_WIN and ("deno" not in line or "quickjs" not in line):
            raise IOError("yt-dlp does not see Deno and QuickJS: " + line)
        return res

    check("libtorrent", t_libtorrent)
    check("tools", t_tools)
    if "--net" in args:
        def t_download():
            from . import manager, model
            s = config.Settings()
            s.main_dir = os.path.join(out, "downloads")
            m = manager.Manager(s)
            it = m.new_item("https://github.com/yt-dlp/yt-dlp/releases/latest/download/SHA2-256SUMS")
            m.add(it, start=True)
            end = time.time() + 120
            while time.time() < end and it.status not in (model.DONE, model.ERROR):
                time.sleep(0.2)
            m.shutdown()
            if it.status != model.DONE:
                raise IOError(it.error or it.status)
            return {"file": it.file_name, "size": it.size}

        def t_video_info():
            from . import video
            s = config.Settings()
            info = video.get_info(s, "https://www.youtube.com/watch?v=jNQXAC9IVRw")
            return {"title": info.get("title"), "formats": len(info.get("formats") or [])}

        check("download", t_download)
        check("video_info", t_video_info, soft=True)

    def t_api():
        from . import api, config as cfgm
        import urllib.request

        class H:
            def status(self):
                return {"ok": True}

        a = api.Api(cfgm.Settings(), H())
        port = a.start()
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=5) as r:
            body = r.read().decode()
        a.stop()
        return body

    check("api", t_api)

    def t_video_local():
        """yt-dlp + FFmpeg from the program folder, on a video served from this computer."""
        import functools
        import http.server
        import threading
        from . import manager, model
        www = os.path.join(out, "www")
        os.makedirs(www, exist_ok=True)
        clip = os.path.join(www, "clip.mp4")
        ff = tools.ffmpeg_path()
        r = subprocess.run([ff, "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25", "-f", "lavfi",
                            "-i", "sine=frequency=440:sample_rate=44100", "-t", "8", "-c:v", "libx264", "-preset", "veryfast",
                            "-g", "25", "-c:a", "aac", "-movflags", "+faststart", clip], capture_output=True, timeout=120,
                           **tools.popen_flags())
        if r.returncode != 0 or not os.path.exists(clip):
            raise IOError("ffmpeg could not make the test video: " + r.stderr.decode("utf-8", "replace")[-300:])
        served = []

        class Part:
            def __init__(self, f, n):
                self.f, self.left = f, n

            def read(self, size=-1):
                if self.left <= 0:
                    return b""
                data = self.f.read(self.left if size is None or size < 0 else min(size, self.left))
                self.left -= len(data)
                return data

            def close(self):
                self.f.close()

        class Handler(http.server.SimpleHTTPRequestHandler):
            def log_message(self, fmt, *a):  # the program has no console, so keep the log here
                served.append(fmt % a)

            def send_head(self):  # with ranges, like the servers of the video sites
                import re
                path = self.translate_path(self.path)
                m = re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
                if not m or not os.path.isfile(path):
                    return super().send_head()
                size = os.path.getsize(path)
                a = int(m.group(1))
                b = min(int(m.group(2)) if m.group(2) else size - 1, size - 1)
                f = open(path, "rb")
                f.seek(a)
                self.send_response(206)
                self.send_header("Content-Type", self.guess_type(path))
                self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
                self.send_header("Content-Length", str(b - a + 1))
                self.send_header("Accept-Ranges", "bytes")
                self.end_headers()
                return Part(f, b - a + 1)

        handler = functools.partial(Handler, directory=www)
        httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        s = config.Settings()
        s.main_dir = os.path.join(out, "downloads")
        m = manager.Manager(s)
        results = {}
        try:
            for name, q, extra in (("v-best.mp4", "best", {}), ("v-audio.mp3", "mp3", {}),
                                   ("v-part.mp4", "best", {"v_start": 2.0, "v_end": 5.0})):
                it = m.new_item(f"{base}/clip.mp4", kind=model.VIDEO, file_name=name, v_quality=q, **extra)
                m.add(it, start=True)
                end = time.time() + 180
                while time.time() < end and it.status not in (model.DONE, model.ERROR):
                    time.sleep(0.3)
                path = os.path.join(it.dir, it.file_name)
                if it.status != model.DONE or not os.path.exists(path):
                    from .i18n import tx
                    job = m.jobs.get(it.id)
                    info = "\nserved: " + repr(served[-10:])
                    if job is not None:
                        info += _video_diag(job, it)
                    raise IOError(f"{name}: {it.status} {tx(it.error)} phase={it.phase} done={it.downloaded}/{it.size}{info}")
                results[name] = os.path.getsize(path)
            # The browser's button asked first (the mouse came to it): the download waits for that look and starts
            # from what it found (--load-info-json), without asking the page again.
            url = f"{base}/clip.mp4?ready=1"
            video.INFO.start(s, url)
            it = m.new_item(url, kind=model.VIDEO, file_name="v-ready.mp4", v_quality="360")
            m.add(it, start=True)
            cmd = None
            end = time.time() + 180
            while time.time() < end and it.status not in (model.DONE, model.ERROR):
                job = m.jobs.get(it.id)
                if job is not None and (job.plan_cmd or job.cmd):
                    cmd = job.plan_cmd or job.cmd
                time.sleep(0.1)
            path = os.path.join(it.dir, it.file_name)
            if it.status != model.DONE or not os.path.exists(path):
                from .i18n import tx
                raise IOError(f"v-ready.mp4: {it.status} {tx(it.error)} phase={it.phase} cmd={cmd}")
            if not cmd or "--load-info-json" not in cmd:
                raise IOError(f"v-ready.mp4 did not start from the information the button got: {cmd}")
            results["v-ready.mp4"] = os.path.getsize(path)
            # A site with the picture and the sound apart (like YouTube): the program downloads both with its own
            # connections (piece by piece), then FFmpeg joins them.
            vpath, apath = os.path.join(www, "v-only.mp4"), os.path.join(www, "a-only.m4a")
            for args in ([ff, "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=25", "-t", "30",
                          "-c:v", "libx264", "-preset", "veryfast", "-b:v", "1M", "-an", vpath],
                         [ff, "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=44100", "-t", "30",
                          "-c:a", "aac", "-vn", apath]):
                subprocess.run(args, capture_output=True, timeout=180, **tools.popen_flags())
            page = f"{base}/watch-joined"
            video.INFO.put(page, {
                "id": "joined", "title": "Joined", "extractor": "generic", "extractor_key": "Generic", "webpage_url": page,
                "duration": 30, "formats": [
                    {"format_id": "v1", "url": f"{base}/v-only.mp4", "ext": "mp4", "protocol": "http", "vcodec": "avc1.64001f",
                     "acodec": "none", "width": 640, "height": 360, "filesize": os.path.getsize(vpath),
                     "http_headers": {"User-Agent": "BarqSelfTest"}, "downloader_options": {"http_chunk_size": 1048576}},
                    {"format_id": "a1", "url": f"{base}/a-only.m4a", "ext": "m4a", "protocol": "http", "vcodec": "none",
                     "acodec": "mp4a.40.2", "abr": 128, "filesize": os.path.getsize(apath), "http_headers": {"User-Agent": "BarqSelfTest"}}]})
            it = m.new_item(page, kind=model.VIDEO, file_name="v-joined.mp4", v_quality="best")
            it.connections = 8
            m.add(it, start=True)
            job = None
            end = time.time() + 180
            while time.time() < end and it.status not in (model.DONE, model.ERROR):
                job = m.jobs.get(it.id) or job
                time.sleep(0.05)
            most = job.parts_used if job is not None else 0
            path = os.path.join(it.dir, it.file_name)
            if it.status != model.DONE or not os.path.exists(path):
                from .i18n import tx
                raise IOError(f"v-joined.mp4: {it.status} {tx(it.error)} phase={it.phase}")
            r = subprocess.run([ff, "-hide_banner", "-i", path], capture_output=True, timeout=60, **tools.popen_flags())
            streams = r.stderr.decode("utf-8", "replace")
            if "Video:" not in streams or "Audio:" not in streams:
                raise IOError("v-joined.mp4 is missing the picture or the sound: " + streams[-400:])
            if most < 2 or not it.resumable:
                raise IOError(f"v-joined.mp4 did not use several connections: {most} parts, resumable={it.resumable}")
            results["v-joined.mp4"] = os.path.getsize(path)
            results["v-joined connections"] = most
            it = m.new_item(f"{base}/clip.mp4", file_name="plain.mp4")
            m.add(it, start=True)
            end = time.time() + 60
            while time.time() < end and it.status not in (model.DONE, model.ERROR):
                time.sleep(0.2)
            if it.status != model.DONE:
                raise IOError(f"plain download: {it.status}")
            results["plain.mp4"] = it.size
        finally:
            m.shutdown()
            httpd.shutdown()
        return results

    check("video_local", t_video_local)

    def t_languages():
        from . import i18n
        found = {}
        for code, _name in i18n.LANGS:
            if code == "en":
                continue
            table = i18n._load(code)
            i18n.set_language(code)
            text = i18n.tr("Start Download")
            if not table or text == "Start Download":
                raise IOError(f"{code}: the texts are missing")
            found[code] = len(table)
        i18n.set_language("en")
        return found

    check("languages", t_languages)

    if getattr(sys, "frozen", False):
        def t_native():
            import struct
            p = subprocess.Popen([sys.executable, "chrome-extension://abcdefghijklmnopabcdefghijklmnop/"], stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=0x08000000)
            msg = json.dumps({"type": "hello"}).encode()
            p.stdin.write(struct.pack("<I", len(msg)) + msg)
            p.stdin.flush()
            head = p.stdout.read(4)
            n = struct.unpack("<I", head)[0]
            reply = json.loads(p.stdout.read(n))
            p.stdin.close()
            p.wait(10)
            if not reply.get("key"):
                raise IOError(f"no key in {reply}")
            return {"port": reply.get("port"), "version": reply.get("version")}

        check("native_host", t_native)

    if "--shots" in args:
        check("windows", lambda: shots(out))

    report["ok"] = ok
    with open(os.path.join(out, "selftest.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1, ensure_ascii=False, default=str)
    print(json.dumps({k: (v if not isinstance(v, dict) else {kk: vv for kk, vv in v.items() if kk != "trace"}) for k, v in report.items()},
                     indent=1, default=str))
    return 0 if ok else 1


def _video_diag(job, it):
    """What a video download that does not finish is doing (for the build report)."""
    from . import tools
    lines = ["", "cmd: " + subprocess.list2cmdline(job.cmd or [])]
    p = job.proc
    lines.append("process: none (not started)" if p is None else f"process: pid {p.pid}, exit code {p.poll()}")
    for t in threading.enumerate():
        if t.name == f"video-{it.id}":
            frame = sys._current_frames().get(t.ident)
            if frame is not None:
                lines.append("thread:\n" + "".join(traceback.format_stack(frame)[-6:]))
    lines.append("out:\n" + "\n".join(list(job.lines)[-25:]))
    if os.name == "nt":
        try:
            r = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, timeout=20, **tools.popen_flags())
            names = ("yt-dlp", "ffmpeg", "qjs", "BarqDownload")
            lines.append("tasks:\n" + "\n".join(x for x in r.stdout.decode("mbcs", "replace").splitlines()
                                                 if any(n.lower() in x.lower() for n in names)))
        except Exception as e:  # noqa
            lines.append(f"tasks: {e}")
    job.stop()
    cmd = list(job.cmd or [])
    if cmd:
        cmd.insert(1, "-v")
        if "-o" in cmd:
            i = cmd.index("-o") + 1
            cmd[i] = os.path.join(os.path.dirname(cmd[i]), "diag.%(ext)s")
        try:
            r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                               timeout=45, **tools.popen_flags())
            text = r.stdout.decode("utf-8", "replace")
            lines.append(f"verbose run (exit {r.returncode}):")
        except subprocess.TimeoutExpired as e:
            text = (e.stdout or b"").decode("utf-8", "replace")
            lines.append("verbose run (still running after 45 s):")
        lines.append("\n".join(text.splitlines()[-40:]))
    return "\n".join(lines)


def shots(out):
    """Pictures of the main window and the other windows."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from . import config, i18n, model, winsys
    shots_dir = os.path.join(out, "shots")
    os.makedirs(shots_dir, exist_ok=True)
    qapp = QApplication.instance() or QApplication(["barq"])
    from .app import App
    made = []
    for lang in ("en", "ar"):
        s = config.Settings()
        s.language = lang
        s.show_tips = False
        s.save()
        i18n.set_language(lang)
        from PySide6.QtCore import Qt
        qapp.setLayoutDirection(Qt.RightToLeft if i18n.is_rtl() else Qt.LeftToRight)
        app = App(qapp, ["--background"], None)
        fill_demo(app)
        app.win.resize(1240, 640)
        app.win.show()
        for tid in (("light", "dark", "3d", "aurora", "clay", "neon", "ocean", "midnight", "forest", "black", "sunset", "teal", "rose")
                    if lang == "en" else ("light", "3d")):
            app.set_theme(tid)
            pump(qapp, 0.4)
            p = os.path.join(shots_dir, f"main-{lang}-{tid}.png")
            app.win.grab().save(p)
            made.append(os.path.basename(p))
        app.set_theme("light")
        windows = []
        from .ui.dialogs_add import AddUrlDialog, BatchDialog
        from .ui.dialogs_misc import (AboutDialog, BrowserDialog, CategoryDialog, ColumnsDialog, CompleteDialog,
                                      CountdownDialog, FindDialog, PropertiesDialog, RefreshDialog, TipDialog, UpdateDialog,
                                      AppearanceDialog)
        from .ui.grabber_ui import GrabberDialog
        from .ui.options import OptionsDialog
        from .ui.progress import ProgressWindow
        from .ui.scheduler_ui import SchedulerDialog
        from .ui.torrent_ui import AddTorrentDialog
        from .ui.video_ui import PartDialog, PlaylistDialog
        items = list(app.m.items.values())
        running = next(it for it in items if it.status == model.RUNNING)
        done = next(it for it in items if it.status == model.DONE)
        windows += [("add", AddUrlDialog(app, "")), ("batch", BatchDialog(app)), ("about", AboutDialog(app)),
                    ("browser", BrowserDialog(app)), ("category", CategoryDialog(app, "video")), ("columns", ColumnsDialog(app)),
                    ("complete", CompleteDialog(app, done)), ("find", FindDialog(app)), ("properties", PropertiesDialog(app, running)),
                    ("tip", TipDialog(app)), ("update", UpdateDialog(app)), ("appearance", AppearanceDialog(app)),
                    ("grabber", GrabberDialog(app)), ("scheduler", SchedulerDialog(app)), ("torrent", AddTorrentDialog(app)),
                    ("playlist", PlaylistDialog(app)), ("part", PartDialog(app))]
        pw = ProgressWindow(app, running)
        pw.set_details(True)
        windows.append(("progress", pw))
        small = ProgressWindow(app, running)
        small.set_details(False)
        windows.append(("progress-small", small))
        opt = OptionsDialog(app)
        for i in range(opt.tabs.count()):
            opt.tabs.setCurrentIndex(i)
            windows.append((f"options-{i}", opt))
            opt.show()
            pump(qapp, 0.25)
            p = os.path.join(shots_dir, f"{lang}-options-{i}.png")
            opt.grab().save(p)
            made.append(os.path.basename(p))
        opt.close()
        cd = CountdownDialog(app, 1, False)
        cd.timer.stop()
        windows.append(("countdown", cd))
        for name, w in windows:
            if name.startswith("options"):
                continue
            w.show()
            pump(qapp, 0.3)
            p = os.path.join(shots_dir, f"{lang}-{name}.png")
            w.grab().save(p)
            made.append(os.path.basename(p))
            if name.startswith("progress"):
                # Windows must give the window the size the program gave it, also after the details are shown
                # and hidden again (else the bottom of the window shows an old picture: the buttons twice)
                for step in ("shown", "details", "hidden"):
                    if step != "shown":
                        w.toggle_details()
                    pump(qapp, 0.8)
                    got = winsys.client_size(int(w.winId()))
                    dpr = w.devicePixelRatioF()
                    want = (round(w.width() * dpr), round(w.height() * dpr))
                    if got is not None and (abs(got[0] - want[0]) > 2 or abs(got[1] - want[1]) > 2):
                        raise IOError(f"{name} ({step}): Windows gives {got}, the program draws {want}")
                    if got is not None and step == "hidden" and lang == "en":
                        scr = w.screen() or qapp.primaryScreen()
                        fg = w.frameGeometry()
                        scr.grabWindow(0, fg.x(), fg.y(), fg.width(), fg.height()).save(
                            os.path.join(shots_dir, f"screen-{name}.png"))
            w.hide()
        for it in list(app.m.items.values()):
            it.status = model.PAUSED if it.status == model.RUNNING else it.status
        app.m.jobs.clear()
        app.quitting = True
        app.api.stop()
        if app.tray is not None:
            app.tray.hide()
        app.m._closing = True
        app.win.hide()
    return {"pictures": len(made)}


def pump(qapp, seconds):
    end = time.time() + seconds
    while time.time() < end:
        qapp.processEvents()
        time.sleep(0.02)


def fill_demo(app):
    """Some downloads to show in the pictures."""
    from . import model
    from .model import Segment
    m = app.m
    m.items.clear()
    m.jobs.clear()
    demo = [
        ("https://download.example.com/ubuntu-24.04-desktop-amd64.iso", "ubuntu-24.04-desktop-amd64.iso", 6_114_656_256, 0.42, model.RUNNING, 8_400_000),
        ("https://cdn.example.org/video/lecture-01.mp4", "lecture-01.mp4", 734_003_200, 1.0, model.DONE, 0),
        ("https://files.example.net/setup/Program-Setup-5.2.exe", "Program-Setup-5.2.exe", 98_566_144, 0.13, model.PAUSED, 0),
        ("https://music.example.com/album/track-07.mp3", "track-07.mp3", 9_437_184, 1.0, model.DONE, 0),
        ("https://docs.example.com/report-2026.pdf", "report-2026.pdf", 2_202_009, 1.0, model.DONE, 0),
        ("https://images.example.com/photo-1080.jpg", "photo-1080.jpg", 1_572_864, 0.0, model.QUEUED, 0),
        ("https://archive.example.com/backup.zip", "backup.zip", 524_288_000, 0.67, model.ERROR, 0),
    ]
    for url, name, size, prog, status, speed in demo:
        it = m.new_item(url, file_name=name)
        it.size = size
        it.downloaded = int(size * prog)
        it.status = status
        it.speed = speed
        it.eta = int((size - it.downloaded) / speed) if speed else -1
        it.last_try = time.time() - 3600
        it.resumable = True
        if status == model.ERROR:
            it.error = "The server stopped answering (timed out). Click Resume to try again."
        if status == model.QUEUED:
            it.queue_id = 0
        if status in (model.RUNNING, model.PAUSED):
            n = 8
            step = size // n
            it.segments = [Segment(i * step, size - 1 if i == n - 1 else (i + 1) * step - 1, int(step * prog * (0.7 + 0.06 * i))) for i in range(n)]
            for sgm in it.segments:
                sgm.state = "Receiving data…"
        m.items[it.id] = it
        if status == model.RUNNING:
            m.jobs[it.id] = object()
    app.win.rebuild_sidebar()
    app.win.rebuild()
