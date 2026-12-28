"""Pictures of the Windows program for the promo video: Arabic, every look, the main windows, a download with its
32 connections. Runs on GitHub Actions (Windows) with QT_SCALE_FACTOR=1.5 so the pictures stay sharp in 1080p."""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "windows"))
out = os.path.abspath(sys.argv[1])
os.makedirs(out, exist_ok=True)
os.environ["BARQ_DATA"] = os.path.join(out, "data")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

qapp = QApplication(["barq"])
from barq import config, i18n, model  # noqa: E402

# a plain folder in the pictures (not the build machine's user name)
PLAIN = r"D:\Downloads" if os.name == "nt" else os.path.join(out, "Downloads")
os.makedirs(PLAIN, exist_ok=True)
config.downloads_dir = lambda: PLAIN
from barq.model import Segment  # noqa: E402


class Busy:
    """A download that shows as running in the pictures."""
    own_speed = True

    def stop(self):
        pass

    def set_connections(self, n):
        pass


def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        qapp.processEvents()
        time.sleep(0.02)


def demo(app):
    m = app.m
    m.items.clear()
    m.jobs.clear()
    rows = [
        ("https://github.com/Abdozakaria222/BarqDownload/releases/download/windows/BarqDownload-Setup.exe",
         "BarqDownload-Setup.exe", 121_468_047, 0.64, model.RUNNING, 12_900_000),
        ("https://cdn.example.org/films/nature-documentary-4K.mp4", "nature-documentary-4K.mp4", 2_684_354_560, 0.38,
         model.RUNNING, 11_600_000),
        ("https://download.example.com/ubuntu-24.04-desktop-amd64.iso", "ubuntu-24.04-desktop-amd64.iso", 6_114_656_256,
         0.21, model.RUNNING, 10_400_000),
        ("https://cdn.example.org/video/lecture-01.mp4", "lecture-01.mp4", 734_003_200, 1.0, model.DONE, 0),
        ("https://music.example.com/album/album-2026.zip", "album-2026.zip", 367_001_600, 1.0, model.DONE, 0),
        ("https://music.example.com/album/track-07.mp3", "track-07.mp3", 9_437_184, 1.0, model.DONE, 0),
        ("https://docs.example.com/report-2026.pdf", "report-2026.pdf", 2_202_009, 1.0, model.DONE, 0),
        ("https://images.example.com/photo-1080.jpg", "photo-1080.jpg", 1_572_864, 1.0, model.DONE, 0),
    ]
    for url, name, size, prog, status, speed in rows:
        it = m.new_item(url, file_name=name)
        it.size = size
        it.downloaded = int(size * prog)
        it.status = status
        it.speed = speed
        it.eta = int((size - it.downloaded) / speed) if speed else -1
        it.last_try = time.time() - 600
        it.date_done = time.time() - 300 if status == model.DONE else 0
        it.resumable = True
        it.connections = 32
        if status == model.RUNNING:
            n = 32
            step = size // n
            it.segments = [Segment(i * step, size - 1 if i == n - 1 else (i + 1) * step - 1,
                                   int(step * min(1.0, prog * (0.55 + 0.03 * ((i * 7) % 13)))) ) for i in range(n)]
            for sg in it.segments:
                sg.state = "Finished" if sg.done else "Receiving data…"
            m.jobs[it.id] = Busy()
        m.items[it.id] = it
    app.win.rebuild_sidebar()
    app.win.rebuild()


def save(widget, name):
    widget.grab().save(os.path.join(out, name + ".png"))
    print("picture", name, flush=True)


from barq.app import App  # noqa: E402

for lang in ("ar", "en"):
    s = config.Settings()
    s.language = lang
    s.show_tips = False
    s.save()
    i18n.set_language(lang)
    qapp.setLayoutDirection(Qt.RightToLeft if i18n.is_rtl() else Qt.LeftToRight)
    app = App(qapp, ["--background"], None)
    demo(app)
    app.win.resize(1240, 660)
    app.win.show()
    themes = ("light", "dark", "midnight", "aurora", "neon", "3d", "clay", "ocean", "forest", "black", "sunset", "teal", "rose")
    for tid in (themes if lang == "ar" else ("light", "dark")):
        app.set_theme(tid)
        pump(0.5)
        save(app.win, f"main-{lang}-{tid}")
    for tid in (("light", "midnight") if lang == "ar" else ("light",)):
        app.set_theme(tid)
        pump(0.3)
        from barq.ui.dialogs_add import AddUrlDialog
        from barq.ui.dialogs_misc import BrowserDialog, CompleteDialog
        from barq.ui.grabber_ui import GrabberDialog
        from barq.ui.options import OptionsDialog
        from barq.ui.progress import ProgressWindow
        from barq.ui.scheduler_ui import SchedulerDialog
        from barq.ui.torrent_ui import AddTorrentDialog
        from barq.ui.video_ui import PartDialog, PlaylistDialog
        items = list(app.m.items.values())
        running = next(it for it in items if it.status == model.RUNNING)
        done = next(it for it in items if it.status == model.DONE)
        pw = ProgressWindow(app, running)
        pw.set_details(True)
        pw.show()
        pump(0.6)
        save(pw, f"progress-{lang}-{tid}")
        pw.set_details(False)
        pump(0.4)
        save(pw, f"progress-small-{lang}-{tid}")
        pw.hide()
        add = AddUrlDialog(app, "https://github.com/Abdozakaria222/BarqDownload/releases/download/windows/BarqDownload-Setup.exe")
        add.show()
        pump(4.0)
        save(add, f"add-{lang}-{tid}")
        add.hide()
        for name, w in (("grabber", GrabberDialog(app)), ("scheduler", SchedulerDialog(app)), ("torrent", AddTorrentDialog(app)),
                        ("playlist", PlaylistDialog(app)), ("part", PartDialog(app)), ("browser", BrowserDialog(app)),
                        ("complete", CompleteDialog(app, done))):
            w.show()
            pump(0.4)
            save(w, f"{name}-{lang}-{tid}")
            w.hide()
        opt = OptionsDialog(app)
        for i in range(opt.tabs.count()):
            opt.tabs.setCurrentIndex(i)
            opt.show()
            pump(0.3)
            save(opt, f"options-{i}-{lang}-{tid}")
        opt.close()
    app.set_theme("light")
    app.win.hide()
    app.api.stop()
print("done", flush=True)
