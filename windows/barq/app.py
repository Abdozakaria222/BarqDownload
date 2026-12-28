"""The program: starts everything and connects the windows with the download manager and the browser."""
import json
import os
import shutil
import sys
import threading
import time

from PySide6.QtCore import QObject, QProcess, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QGuiApplication
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMenu, QStyleFactory, QSystemTrayIcon

from . import api, config, i18n, manager, selfupdate, tools, torrent, util, video, winsys
from .i18n import tr
from .model import DONE, ERROR, QUEUED, RUNNING, TORRENT, VIDEO
from .ui import common, icons, theme


def log(msg):
    try:
        with open(os.path.join(config.data_dir(), "log.txt"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + str(msg) + "\n")
    except OSError:
        pass


class QtBus(QObject):
    sig = Signal(str, object)

    def emit(self, event, *args):
        self.sig.emit(event, args)


class App:
    def __init__(self, qapp, args, server):
        self.qapp = qapp
        self.server = server
        self.s = config.Settings()
        lang = self.s.language or winsys.setup_language() or winsys.windows_language()
        if not self.s.language:
            self.s.language = lang
        i18n.set_language(lang)
        qapp.setLayoutDirection(Qt.RightToLeft if i18n.is_rtl() else Qt.LeftToRight)
        self.quitting = False
        self.tray = None
        self.progress = {}
        self.dialogs = {}
        self.groups_told = set()
        self._ignore_clip = ""
        self.bus = QtBus()
        self.bus.sig.connect(self.on_event, Qt.QueuedConnection)
        self.m = manager.Manager(self.s, self.bus, log)
        self.taskbar = winsys.TaskbarProgress()
        from .ui.main_window import MainWindow
        self.apply_theme()
        self.win = MainWindow(self)
        self.make_tray()
        self.rebuild_timer = QTimer()
        self.rebuild_timer.setSingleShot(True)
        self.rebuild_timer.timeout.connect(self.win.rebuild)
        self.api = api.Api(self.s, self, log)
        try:
            self.api.start()
        except OSError as e:
            log(f"api: {e}")
        if server is not None:
            server.newConnection.connect(self.new_instance)
        qapp.clipboard().dataChanged.connect(self.clipboard_changed)
        background = "--background" in args
        if not background:
            self.win.show()
        try:
            winsys.register_native_host()
            self.install_extension_files()
        except Exception as e:  # noqa
            log(f"native host: {e}")
        if self.s._fresh and winsys.installed_with_setup():
            self.s.run_at_startup = winsys.run_key_present()
        winsys.set_run_at_startup(self.s.run_at_startup)
        self.m.resume_after_restart()
        self.update_timer = QTimer()
        self.update_timer.timeout.connect(lambda: self.check_updates(manual=False))
        self.update_timer.start(6 * 3600 * 1000)
        QTimer.singleShot(20000, lambda: self.check_updates(manual=False))
        self.tools_timer = QTimer()
        self.tools_timer.timeout.connect(self.daily_tools)
        self.tools_timer.start(24 * 3600 * 1000)
        QTimer.singleShot(30000, self.daily_tools)
        if self.s.last_version and selfupdate.newer(config.VERSION, self.s.last_version):
            QTimer.singleShot(1500, lambda: self.tray_message(tr("Barq Download was updated to version {} by itself.", config.VERSION)))
            QTimer.singleShot(1600, self.whats_new_dialog)
        self.s.last_version = config.VERSION
        self.s.save()
        if self.s.show_tips and not background:
            QTimer.singleShot(1200, self.tip_dialog)
        files = [a for a in args if not a.startswith("--")]
        if files:
            QTimer.singleShot(300, lambda: self.handle_args(files))

    # ------------------------------------------------------------ look

    def apply_theme(self):
        c = theme.colors(self.s.theme)
        self.qapp.setStyle(QStyleFactory.create("Fusion"))
        self.qapp.setPalette(theme.palette(c))
        self.qapp.setStyleSheet(theme.stylesheet(c, self.s.font, int(self.s.text_size or 100)))
        common.DARK = bool(c["dark"])
        if getattr(self, "win", None) is not None:
            self.win.apply_look()
            winsys.dark_titlebar(int(self.win.winId()), c["dark"])
            for w in list(self.progress.values()):
                w.ring.colors = c
                w.segbar.colors = c

    def set_theme(self, tid):
        self.s.theme = tid
        self.s.save()
        self.apply_theme()

    def set_language(self, code):
        if code == i18n.current():
            return
        old_rtl = i18n.is_rtl()
        self.s.language = code
        self.s.save()
        new_rtl = code in i18n.RTL
        if old_rtl != new_rtl:
            i18n.set_language(code)
            if common.ask(self.win, tr("Barq Download will restart now to show its windows in the direction of the new language. Downloads continue after it opens.\n\nRestart now?")):
                self.restart()
            return
        i18n.set_language(code)
        from .ui.main_window import MainWindow
        old = self.win
        geo = old.saveGeometry()
        visible = old.isVisible()
        self.win = MainWindow(self)
        self.win.restoreGeometry(geo)
        self.rebuild_timer.timeout.disconnect()
        self.rebuild_timer.timeout.connect(self.win.rebuild)
        old.hide()
        old.deleteLater()
        if visible:
            self.win.show()
        self.make_tray()

    # ------------------------------------------------------------ tray

    def make_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        if self.tray is None:
            self.tray = QSystemTrayIcon(icons.icon("app"))
            self.tray.activated.connect(self.tray_activated)
            self.tray.show()
        self.tray_changed()

    def tray_changed(self):
        if self.tray is None:
            return
        menu = QMenu()
        menu.addAction(tr("Restore Barq Download"), self.restore)
        hidden = [w for w in self.progress.values() if w.hidden_to_tray]
        for w in hidden:
            menu.addAction(tr("Show download progress") + " – " + w.it.file_name[:40], lambda w=w: self.show_progress(w.it, force=True))
        menu.addSeparator()
        menu.addAction(tr("Add new download…"), lambda: self.add_url_dialog())
        menu.addAction(tr("Resume all downloads"), self.m.resume_all)
        menu.addAction(tr("Stop all downloads"), self.m.stop_all)
        a = QAction(tr("Speed Limiter"), menu, checkable=True)
        a.setChecked(bool(self.s.limiter_on))
        a.triggered.connect(lambda on: self.set_limiter(on))
        menu.addAction(a)
        menu.addSeparator()
        menu.addAction(tr("Scheduler…"), lambda: self.scheduler_dialog())
        menu.addAction(tr("Options…"), lambda: self.options_dialog())
        menu.addAction(tr("About"), self.about_dialog)
        menu.addSeparator()
        menu.addAction(tr("Exit"), self.quit)
        old = self.tray.contextMenu()
        self.tray.setContextMenu(menu)
        self._tray_menu = menu
        if old is not None:
            old.deleteLater()

    def tray_activated(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.restore()

    def restore(self):
        self.win.showNormal()
        self.win.raise_()
        self.win.activateWindow()

    def tray_message(self, text):
        if self.tray is not None and self.tray.isVisible():
            self.tray.showMessage("Barq Download", text, icons.icon("app"), 6000)

    def update_taskbar(self, win):
        running = [it for it in self.m.items.values() if it.id in self.m.jobs and it.size and it.size > 0]
        if self.tray is not None:
            n, speed, _t = self.m.counts()
            self.tray.setToolTip("Barq Download – " + tr("download manager") + (f"\n{n} · {util.fmt_speed(speed)}" if n else ""))
        if not running:
            self.taskbar.set(int(win.winId()), None)
            return
        done = sum(it.downloaded for it in running)
        total = sum(it.size for it in running)
        self.taskbar.set(int(win.winId()), done / total if total else 0)

    def taskbar_for(self, w, it):
        if it.status == RUNNING and it.size and it.size > 0:
            self.taskbar.set(int(w.winId()), it.progress)
        elif it.status == ERROR:
            self.taskbar.set(int(w.winId()), it.progress, winsys.TaskbarProgress.TBPF_ERROR)
        elif it.status != DONE and it.size and it.size > 0:
            self.taskbar.set(int(w.winId()), it.progress, winsys.TaskbarProgress.TBPF_PAUSED)
        else:
            self.taskbar.set(int(w.winId()), None)

    # ------------------------------------------------------------ events from the manager

    def on_event(self, event, args):
        try:
            self._on_event(event, args)
        except Exception as e:  # noqa
            log(f"event {event}: {e}")

    def _on_event(self, event, args):
        if event in ("added", "started", "stopped", "removed", "changed", "failed"):
            self.rebuild_timer.start(80)
        if event == "removed":
            for i in args[0]:
                w = self.progress.pop(i, None)
                if w is not None:
                    w.close()
        elif event == "finished":
            it = args[0]
            w = self.progress.pop(it.id, None)
            if w is not None:
                w.timer.stop()
                w.hide()
                w.deleteLater()
            self.after_finish(it)
        elif event == "failed":
            it = args[0]
            if it.group:
                self.check_group(it.group)
        elif event == "queues":
            self.win.rebuild_sidebar()
            self.win.rebuild()
        elif event == "countdown":
            action, force = args
            if action == 3:
                self.quit()
            elif action in (1, 2, 4):
                from .ui.dialogs_misc import CountdownDialog
                d = CountdownDialog(self, action, force)
                self.dialogs["countdown"] = d
                d.present()
        elif event == "message":
            kind, what = args[0], args[1]
            if what == "quota":
                self.tray_message(tr("The download limit of {} MB every {} hours was reached, so the downloads were stopped.\nThey continue by themselves when the limit allows it again (Options > Connection).", self.s.quota_mb, self.s.quota_hours))
            elif what == "subtitles":
                self.tray_message(tr("Some languages were refused for now (too many requests): {}. Try them again in a few minutes.", args[2]))
        elif event == "exit":
            self.quit()
        elif event == "browser_add":
            self.handle_browser_add(*args)
        elif event == "show_links":
            from .ui.grabber_ui import LinksDialog
            d = LinksDialog(self, args[0])
            self.dialogs[id(d)] = d
            d.present()
        elif event == "show_playlist":
            self.playlist_dialog(args[0].get("url") or args[0].get("page"), args[0])
        elif event == "show_part":
            self.part_dialog(args[0].get("url") or args[0].get("page"), args[0])
        elif event == "pair":
            browser, holder = args
            holder["ok"] = common.ask(None, tr("A browser add-in asks to connect to Barq Download (to send it the downloads and videos of the browser).\n\nSay yes only if you just installed or updated the Barq Download add-in in your browser."), tr("Connect a browser?"))
            holder["event"].set()

    def after_finish(self, it):
        if it.group and not self.s.one_window_per_file:
            self.check_group(it.group)
            return
        if it.queue_id is not None and not it.group:
            return
        if self.s.show_complete_dialog and it.show_complete:
            from .ui.dialogs_misc import CompleteDialog
            d = CompleteDialog(self, it)
            self.dialogs[("complete", it.id)] = d
            d.present()

    def check_group(self, gid):
        members = [x for x in self.m.items.values() if x.group == gid]
        if not members or gid in self.groups_told:
            return
        if any(x.status not in (DONE, ERROR) for x in members):
            return
        self.groups_told.add(gid)
        ok = sum(1 for x in members if x.status == DONE)
        bad = len(members) - ok
        text = tr("All {} finished", ok) if not bad else tr("{} finished, {} could not be downloaded", ok, bad)
        self.tray_message(text)

    # ------------------------------------------------------------ commands

    def add_url_dialog(self, url=None):
        from .ui.dialogs_add import AddUrlDialog
        if url is None:
            clip = common.clipboard_text().strip()
            links = util.links_from_text(clip)
            url = links[0] if len(links) == 1 and links[0].lower().startswith(("http", "ftp")) else ""
        if url.lower().startswith("magnet:"):
            self.torrent_dialog(url)
            return
        d = AddUrlDialog(self, url)
        self.dialogs[id(d)] = d
        d.finished.connect(lambda _r, k=id(d): self.dialogs.pop(k, None))
        d.present()

    def batch_dialog(self, from_clipboard=False):
        from .ui.dialogs_add import BatchDialog
        text = "\n".join(util.links_from_text(common.clipboard_text())) if from_clipboard else ""
        d = BatchDialog(self, text)
        self.dialogs["batch"] = d
        d.present()

    def grabber_dialog(self, url=""):
        from .ui.grabber_ui import GrabberDialog
        d = GrabberDialog(self, url)
        self.dialogs["grabber"] = d
        d.present()

    def playlist_dialog(self, url="", data=None):
        from .ui.video_ui import PlaylistDialog
        d = PlaylistDialog(self, url or "", data)
        self.dialogs[id(d)] = d
        d.present()

    def part_dialog(self, url="", data=None):
        from .ui.video_ui import PartDialog
        d = PartDialog(self, url or "", data)
        self.dialogs[id(d)] = d
        d.present()

    def torrent_dialog(self, source=""):
        from .ui.torrent_ui import AddTorrentDialog
        d = AddTorrentDialog(self, source or "")
        self.dialogs[id(d)] = d
        d.present()

    def scheduler_dialog(self, qid=None):
        from .ui.scheduler_ui import SchedulerDialog
        d = SchedulerDialog(self, qid)
        self.dialogs["scheduler"] = d
        d.present()

    def options_dialog(self, tab=None):
        from .ui.options import OptionsDialog
        d = OptionsDialog(self, tab)
        self.dialogs["options"] = d
        d.present()

    def columns_dialog(self):
        from .ui.dialogs_misc import ColumnsDialog
        ColumnsDialog(self).exec()

    def appearance_dialog(self):
        from .ui.dialogs_misc import AppearanceDialog
        d = AppearanceDialog(self)
        self.dialogs["appearance"] = d
        d.present()

    def browser_dialog(self):
        from .ui.dialogs_misc import BrowserDialog
        d = BrowserDialog(self)
        self.dialogs["browser"] = d
        d.present()

    def tip_dialog(self):
        from .ui.dialogs_misc import TipDialog
        d = TipDialog(self)
        self.dialogs["tip"] = d
        d.present()

    def shortcuts_dialog(self):
        from .ui.dialogs_misc import TextDialog, shortcuts_html
        d = TextDialog(self.win, tr("Keyboard shortcuts"), shortcuts_html(), 460, 470)
        self.dialogs["shortcuts"] = d
        d.present()

    def whats_new_dialog(self):
        from .ui.dialogs_misc import TextDialog, whats_new_html
        d = TextDialog(self.win if self.win.isVisible() else None, tr("What's new"), whats_new_html())
        self.dialogs["whatsnew"] = d
        d.present()

    def about_dialog(self):
        from .ui.dialogs_misc import AboutDialog
        AboutDialog(self).exec()

    def find_dialog(self):
        from .ui.dialogs_misc import FindDialog
        d = FindDialog(self)
        self.dialogs["find"] = d
        d.present()

    def find_next(self, what, in_name, in_addr, case, whole):
        if not what:
            return False
        rows = self.win.model.rows
        n = len(rows)
        if not n:
            return False
        cur = self.win.list.currentIndex().row()
        w = what if case else what.lower()
        for k in range(1, n + 1):
            row = (cur + k) % n
            it = self.m.items.get(rows[row])
            if it is None:
                continue
            fields = []
            if in_name:
                fields.append(it.file_name)
            if in_addr:
                fields += [it.url, it.referer or "", it.parent_page or ""]
            for f in fields:
                f2 = f if case else f.lower()
                if (f2 == w) if whole else (w in f2):
                    idx = self.win.model.index(row, 0)
                    self.win.list.selectRow(row)
                    self.win.list.scrollTo(idx)
                    return True
        return False

    def properties_dialog(self, it):
        from .ui.dialogs_misc import PropertiesDialog
        PropertiesDialog(self, it).exec()

    def refresh_address_dialog(self, it):
        from .ui.dialogs_misc import RefreshDialog
        d = RefreshDialog(self, it)
        self.dialogs["refresh"] = d
        d.present()

    def move_dialog(self, it):
        from .ui.dialogs_misc import MoveDialog
        MoveDialog(self, it).exec()

    def category_dialog(self, cid):
        from .ui.dialogs_misc import CategoryDialog
        CategoryDialog(self, cid).exec()

    def delete_category(self, cid):
        c = self.m.category(cid)
        if not c:
            return
        if c.get("builtin"):
            common.warn(self.win, tr("This category comes with Barq Download and can't be deleted (you can change its file types in Properties)."))
            return
        if not common.ask(self.win, tr("Delete the category “{}”?\nIts files stay where they are and move to their file type's category.", c["name"])):
            return
        self.m.categories = [x for x in self.m.categories if x["id"] != cid]
        for it in self.m.items.values():
            if it.category == cid:
                it.category = util.detect_category(self.m.categories, it.file_name, it.url, it.referer)
        self.m.save_categories()
        self.m.touch()
        self.win.view_key = ("all", None)
        self.win.rebuild_sidebar()
        self.win.rebuild()

    def new_queue(self):
        name, ok = QInputDialog.getText(self.win, tr("New queue"), tr("Queue name"))
        if ok and name.strip():
            self.m.new_queue(name.strip())

    def delete_queue(self, qid):
        if qid == 0:
            common.warn(self.win, tr("The main download queue can't be deleted."))
            return
        q = self.m.queue(qid)
        if q and common.ask(self.win, tr("Delete the queue “{}”?\nIts files move to the main download queue.", q.name)):
            self.m.delete_queue(qid)

    def set_limiter(self, on):
        self.s.limiter_on = bool(on)
        self.s.save()
        self.m.apply_limits()
        self.win.update_checks()
        self.tray_changed()

    def settings_changed(self):
        self.m.settings_changed()
        self.win.update_checks()
        self.tray_changed()

    def open_download_folder(self):
        winsys.open_folder(self.s.main_dir)

    def open_item(self, it):
        if it.status == DONE:
            p = os.path.join(it.dir, it.file_name)
            if not os.path.exists(p):
                common.warn(self.win, tr("Could not read the file: {}", p))
                return
            try:
                winsys.open_file(p)
            except OSError as e:
                common.warn(self.win, tr("Could not open the player: {}", e))
        else:
            self.show_progress(it, force=True)

    def open_with(self, it):
        winsys.open_with(os.path.join(it.dir, it.file_name))

    def open_folder(self, it):
        p = os.path.join(it.dir, it.file_name)
        if it.status != DONE and it.part_path and os.path.exists(it.part_path):
            p = it.part_path
        winsys.show_in_folder(p)

    def play_while_downloading(self, it):
        ext = util.ext_of(it.file_name)
        if util.group_of(ext) not in (2, 3):
            common.info(self.win, tr("Only videos and sound files can be played while they download."))
            return
        path = None
        if it.kind == VIDEO:
            if isinstance(it.phase, list) and "parts" in str(it.phase[0]):
                common.info(self.win, tr("This video comes in many small pieces that are joined at the end: it can be played when the download is done."))
                return
            stem = os.path.join(it.dir, util.base_of(it.file_name))
            import glob
            cands = sorted(glob.glob(glob.escape(stem) + "*.part"), key=os.path.getmtime, reverse=True)
            path = cands[0] if cands else None
        else:
            path = it.part_path if it.part_path and os.path.exists(it.part_path) else None
        if not path or it.downloaded < 256 * 1024:
            common.info(self.win, tr("Nothing to play yet: wait until a part of the file is downloaded, then try again."))
            return
        player = winsys.player_for(ext)
        try:
            if player:
                import subprocess
                subprocess.Popen([player, path])
            else:
                winsys.open_file(path)
        except OSError as e:
            common.warn(self.win, tr("Could not open the player: {}", e))

    def resume(self, it):
        if it.status == DONE:
            return
        self.m.start(it)
        self.show_progress(it)

    def redownload(self, items):
        if not items:
            return
        text = tr("Download “{}” again from the beginning?", items[0].file_name) if len(items) == 1 else \
            tr("Download these {} files again from the beginning?", len(items))
        if not common.ask(self.win, text):
            return
        for it in items:
            threading.Thread(target=self.m.redownload, args=(it,), daemon=True).start()
            QTimer.singleShot(400, lambda it=it: self.show_progress(it))

    def remove_items(self, items):
        delete_files = bool(self.s.remove_deletes_files)
        if self.s.ask_before_remove:
            if len(items) == 1:
                it = items[0]
                if it.status == DONE:
                    text = tr("Remove “{}” from the download list?\n\nOnly the list entry is removed: the file stays on your computer.", it.file_name)
                else:
                    text = tr("Delete the unfinished download “{}”?\nThe partly downloaded data will be removed.", it.file_name)
            else:
                text = tr("Remove these {} downloads from the download list?\n\nOnly the list entries are removed: the downloaded files stay on your computer.\n(Parts of unfinished downloads are cleaned up.)", len(items))
            yes, delete_files, dont_ask = common.ask_check(self.win, text, "Delete the downloaded files from the disk too (be careful)",
                                                           tr("Delete downloads") if len(items) > 1 else tr("Delete download"),
                                                           checked=delete_files, check2="Don't show this question again")
            if not yes:
                return
            self.s.remove_deletes_files = delete_files
            if dont_ask:
                self.s.ask_before_remove = False
            self.s.save()
        threading.Thread(target=self.m.remove, args=(items, delete_files), daemon=True).start()

    def delete_completed(self):
        if not any(it.status == DONE for it in self.m.items.values()):
            return
        if common.ask(self.win, tr("Remove every finished download from the list?\n(The files stay on the disk.)")):
            self.m.remove_finished()

    def check_file(self, it):
        p = os.path.join(it.dir, it.file_name)

        def done(h, err):
            if err is not None:
                common.warn(self.win, tr("Could not read the file: {}", err))
                return
            self._ignore_clip = h
            common.copy_text(h)
            common.info(self.win, tr("SHA-256 of {}:\n\n{}\n\n(copied to the clipboard)", it.file_name, h))

        common.run_bg(lambda: util.file_hash(p, "sha256"), done)

    def duplicate_choice(self, old):
        pol = int(self.s.duplicate_policy or 0)
        if pol:
            return pol
        from .ui.dialogs_add import DuplicateDialog
        d = DuplicateDialog(None, old)
        if d.exec() and d.choice:
            if d.remember.isChecked():
                self.s.duplicate_policy = d.choice
                self.s.save()
            return d.choice
        return None

    def show_or_resume(self, it):
        if it.status == DONE:
            self.restore()
            if it.id in self.win.model.rows:
                row = self.win.model.rows.index(it.id)
                self.win.list.selectRow(row)
                self.win.list.scrollTo(self.win.model.index(row, 0))
        else:
            self.resume(it)

    def show_progress(self, it, force=False):
        if not force and (int(self.s.show_progress or 0) == 2 or (it.queue_id is not None and it.status == QUEUED)):
            return
        if not force and it.group:
            return
        w = self.progress.get(it.id)
        if w is None:
            from .ui.progress import ProgressWindow
            w = ProgressWindow(self, it)
            self.progress[it.id] = w
        w.hidden_to_tray = False
        if int(self.s.show_progress or 0) == 1 and not force:
            w.showMinimized()
        else:
            w.showNormal()
            w.raise_()
            w.activateWindow()
        self.tray_changed()

    def progress_closed(self, iid):
        self.progress.pop(iid, None)
        self.tray_changed()

    # ------------------------------------------------------------ lists

    def export_list(self, kind):
        items = self.win.selected() or list(self.m.items.values())
        ext = "ef2" if kind == "ef2" else "txt"
        path, _ = QFileDialog.getSaveFileName(self.win, tr("Export"), os.path.join(self.s.main_dir, f"downloads.{ext}"),
                                              "EF2 (*.ef2)" if kind == "ef2" else "Text (*.txt)")
        if not path:
            return
        try:
            data = self.m.export_ef2(items) if kind == "ef2" else self.m.export_text(items)
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(data)
        except OSError as e:
            common.warn(self.win, tr("Could not save the list: {}", e))

    def import_list(self, kind):
        path, _ = QFileDialog.getOpenFileName(self.win, tr("Import"), self.s.main_dir,
                                              "EF2 (*.ef2)" if kind == "ef2" else "Text (*.txt);;* (*)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError as e:
            common.warn(self.win, tr("Could not read the file: {}", e))
            return
        entries = util.ef2_parse(text) if kind == "ef2" else [{"url": u} for u in util.links_from_text(text)]
        n = 0
        for e in entries:
            u = e.get("url", "")
            if not u.lower().startswith(("http://", "https://", "ftp://", "ftps://")):
                continue
            fields = {"queue_id": 0}
            for k in ("referer", "file_name", "cookies", "user_agent", "description", "auth_user", "auth_pass"):
                if e.get(k):
                    fields[k] = e[k]
            it = self.m.new_item(u, **fields)
            self.m.add(it, later=True)
            n += 1
        if n:
            common.info(self.win, tr("{} download(s) were added to the main download queue.\nStart them with Start Queue, or one by one with Resume.", n))
        else:
            common.warn(self.win, tr("No download addresses were found in this file."))
        self.win.rebuild()

    # ------------------------------------------------------------ clipboard, drops, command line

    def clipboard_changed(self):
        if not self.s.watch_clipboard:
            return
        text = (common.clipboard_text() or "").strip()
        if not text or text == self._ignore_clip or len(text) > 4000:
            return
        self._ignore_clip = text
        links = [u for u in util.links_from_text(text) if u.lower().startswith(("http://", "https://", "ftp://"))]
        if len(links) != 1:
            return
        u = links[0]
        types = {t.lower().rstrip("*") for t in self.s.auto_types.split()}
        ext = util.ext_of_url(u)
        if not ext or not any(ext == t or (t and ext.startswith(t) and len(t) < len(ext) and t.endswith(("0", "1"))) for t in types):
            return
        if self.m.find_url(u):
            return
        if self.s.clipboard_autostart:
            it = self.m.new_item(u)
            self.m.add(it, start=True)
            self.show_progress(it)
        else:
            self.add_url_dialog(u)

    def dropped(self, things):
        torrents = [t for t in things if t.lower().endswith(".torrent") and os.path.isfile(t) or t.lower().startswith("magnet:")]
        urls = [t for t in things if t.lower().startswith(("http://", "https://", "ftp://", "ftps://"))]
        for t in torrents[:3]:
            self.torrent_dialog(t)
        if len(urls) == 1:
            self.add_url_dialog(urls[0])
        elif len(urls) > 1:
            from .ui.dialogs_add import BatchDialog
            d = BatchDialog(self, "\n".join(urls))
            self.dialogs["batch"] = d
            d.present()

    def handle_args(self, args):
        for a in args:
            a = a.strip().strip('"')
            if a.lower().startswith("magnet:") or (a.lower().endswith(".torrent") and os.path.isfile(a)):
                self.torrent_dialog(a)
            elif a.lower().startswith(("http://", "https://", "ftp://", "ftps://")):
                self.add_url_dialog(a)
        if not args:
            self.restore()

    def new_instance(self):
        sock = self.server.nextPendingConnection()
        if sock is None:
            return

        def read():
            data = bytes(sock.readAll()).decode("utf-8", "replace")
            try:
                args = json.loads(data)
            except ValueError:
                args = []
            sock.write(b"ok")
            sock.flush()
            sock.disconnectFromServer()
            files = [a for a in args if not a.startswith("--")]
            if "--background" in args and not files:
                return
            self.handle_args(files)

        sock.readyRead.connect(read)

    # ------------------------------------------------------------ the browser extension (called from the API thread)

    def _wait_gui(self, event, *args, timeout=600):
        holder = {"event": threading.Event(), "ok": False}
        self.bus.emit(event, *(args + (holder,)))
        holder["event"].wait(timeout)
        return holder

    def pair(self, browser):
        return bool(self._wait_gui("pair", browser).get("ok"))

    def status(self):
        s = self.s
        return {"version": config.VERSION, "language": i18n.current(), "rtl": i18n.is_rtl(),
                "autoTypes": s.auto_types, "excludedSites": s.excluded_sites, "excludedAddresses": s.excluded_addresses,
                "keyBrowser": s.key_browser, "keyForce": s.key_force, "videoPanel": bool(s.video_panel),
                "videoPanelExcluded": s.video_panel_excluded, "minVideoKB": s.min_video_kb, "minAudioKB": s.min_audio_kb,
                "torrentMain": bool(s.torrent_main), "waitingRefresh": self.m.waiting_refresh is not None,
                "strings": self.extension_strings()}

    def extension_strings(self):
        keys = ["Download with Barq Download", "Download all links with Barq Download", "Download this video",
                "Download a part of it…", "Whole video", "A part of it", "Looking at the video… (a few seconds)",
                "No video was found at this address.", "Audio MP3", "Audio only (M4A)", "Best quality (MP4)", "Close",
                "Download", "Barq Download is not running: the browser downloads by itself.", "Connected", "Paused",
                "Pause the add-in", "Turn the add-in on", "Open Barq Download", "Settings", "Size of the video button",
                "Hide the button in full screen", "Look of the button", "Hide it on this site", "Video stream (HLS)",
                "This video is protected by its site (DRM): no download program can save it. It can only be watched on the site.",
                "Not connected to Barq Download", "Connect", "Download the playlist"]
        return {k: tr(k) for k in keys}

    def add(self, data, pending):
        self.bus.emit("browser_add", data, pending)

    def links(self, data):
        self.bus.emit("show_links", data)

    def playlist(self, data):
        data = self._cookie_file(data)
        self.bus.emit("show_playlist", data)

    def part(self, data):
        data = self._cookie_file(data)
        self.bus.emit("show_part", data)

    def prepare(self, data):
        """The browser's video button: the mouse came to it, so the program starts looking at the video now."""
        data = self._cookie_file(data)
        page = data.get("page") or data.get("url")
        if page:
            video.INFO.start(self.s, page, data.get("cookieFile"), data.get("cookies"), data.get("referer"),
                             data.get("userAgent"))
        return {"result": "started"}

    def video(self, data):
        data = self._cookie_file(data)
        page = data.get("page") or data.get("url")
        try:
            info = video.INFO.get(self.s, page, data.get("cookieFile"), data.get("cookies"), data.get("referer"),
                                  data.get("userAgent"))
        except Exception as e:  # noqa
            return {"error": tr(str(e))}
        if any((f.get("has_drm") for f in info.get("formats") or [])) and not video.formats_for_panel(
                {"formats": [f for f in info.get("formats") or [] if not f.get("has_drm")], "duration": info.get("duration")}):
            return {"error": tr("This video is protected by its site (DRM): no download program can save it. It can only be watched on the site."), "drm": True}
        return {"title": info.get("title") or "", "duration": info.get("duration") or 0,
                "thumbnail": info.get("thumbnail") or "", "formats": video.formats_for_panel(info),
                "cookieFile": data.get("cookieFile")}

    def _cookie_file(self, data):
        cl = data.get("cookieList")
        if cl and isinstance(cl, list):
            folder = os.path.join(config.data_dir(), "cookies")
            host = util.host_of(data.get("page") or data.get("url") or "x")
            data["cookieFile"] = video.write_cookie_file(cl, folder, util.sanitize(host) + ".txt")
        return data

    def handle_browser_add(self, d, pending):
        d = self._cookie_file(d)
        url = (d.get("url") or "").strip()
        m = self.m
        if m.waiting_refresh is not None and m.waiting_refresh in m.items and d.get("kind") != "video":
            it = m.items[m.waiting_refresh]
            m.refresh_address(it, url, d.get("cookies"), d.get("referer"), d.get("userAgent"))
            pending.answer("taken")
            dlg = self.dialogs.get("refresh")
            if dlg is not None:
                try:
                    dlg.got()
                except RuntimeError:
                    pass
            m.waiting_refresh = None
            self.resume(it)
            return
        if url.lower().startswith("magnet:"):
            pending.answer("taken")
            self.torrent_dialog(url)
            return
        name = d.get("fileName") or util.name_from_url(url)
        if name.lower().endswith(".torrent") and url.lower().startswith("http"):
            pending.answer("taken")
            self.torrent_from_link(url, d)
            return
        if d.get("kind") == "video":
            d.setdefault("fileName", util.sanitize(d.get("title") or "video") + (".mp3" if d.get("quality") == "mp3" else ".m4a" if d.get("quality") == "m4a" else ".mp4"))
            if not self.s.show_info_for_browser:
                it = m.new_item(d.get("page") or url, kind=VIDEO, file_name=d["fileName"], v_quality=d.get("quality") or "best",
                                v_title=d.get("title"), cookies=d.get("cookies"), cookie_file=d.get("cookieFile"),
                                referer=d.get("referer"), parent_page=d.get("page"), name_locked=True)
                m.add(it, start=True)
                self.show_progress(it)
                pending.answer("taken")
                return
            from .ui.dialogs_add import AddUrlDialog
            dlg = AddUrlDialog(self, d.get("page") or url, d, pending)
            self.dialogs[id(dlg)] = dlg
            dlg.present()
            return
        if not self.s.show_info_for_browser:
            old = m.find_url(url)
            if old is not None:
                choice = self.duplicate_choice(old)
                if choice is None:
                    pending.answer("cancel")
                    return
                if choice == 3:
                    self.show_or_resume(old)
                    pending.answer("taken")
                    return
                if choice == 2:
                    m.remove([old])
            it = m.new_item(url, file_name=name, referer=d.get("referer"), parent_page=d.get("page"),
                            cookies=d.get("cookies"), user_agent=d.get("userAgent"),
                            size=int(d.get("fileSize") or -1) if d.get("fileSize") else -1)
            m.add(it, start=True)
            self.show_progress(it)
            pending.answer("taken")
            return
        from .ui.dialogs_add import AddUrlDialog
        dlg = AddUrlDialog(self, url, d, pending)
        self.dialogs[id(dlg)] = dlg
        if self.s.start_while_showing and not m.find_url(url):
            it = m.new_item(url, file_name=name, referer=d.get("referer"), parent_page=d.get("page"), cookies=d.get("cookies"),
                            user_agent=d.get("userAgent"))
            m.add(it, start=True)
            dlg.item = it
        dlg.present()

    def torrent_from_link(self, url, d):
        from . import net
        cfg = self.m.net

        def fetch():
            import tempfile
            r = net.open_url(net.Req(url, d.get("referer"), d.get("cookies"), d.get("userAgent")), cfg)
            try:
                data = r.read(20 * 1024 * 1024)
            finally:
                r.close()
            p = os.path.join(tempfile.gettempdir(), util.sanitize(util.name_from_url(url)) or "file.torrent")
            with open(p, "wb") as f:
                f.write(data)
            return p

        common.run_bg(fetch, lambda p, e: self.torrent_dialog(p) if e is None else common.warn(None, str(e)))

    def extension_folder(self, browser="Chrome"):
        name = "extension-firefox" if browser == "Firefox" else "extension"
        return os.path.join(config.app_dir(), name)

    def install_extension_files(self, force=False):
        base = getattr(sys, "_MEIPASS", None)
        if not base:
            return
        for name in ("extension", "extension-firefox"):
            src = os.path.join(base, name)
            dst = os.path.join(config.app_dir(), name)
            if os.path.isdir(src) and (force or not os.path.isdir(dst)):
                try:
                    shutil.copytree(src, dst, dirs_exist_ok=True)
                except OSError as e:
                    log(f"extension files: {e}")

    def diagnose_extension(self):
        lines = []
        ok_all = True

        def line(ok, text):
            nonlocal ok_all
            ok_all = ok_all and ok
            lines.append(("✓ " if ok else "✗ ") + text)

        lines.append(tr("Link between the browsers and Barq Download:"))
        line(self.api.self_test(), tr("The program answers the add-in"))
        if self.api.port_was_taken:
            lines.append("• " + tr("Its usual port is kept by another program or by Windows: the add-in uses the program's own port (nothing to do)."))
        line(winsys.native_host_registered("Chrome") or not config.IS_WIN, tr("The browsers' helper is in place"))
        for name, exe, _p in winsys.BROWSERS:
            if winsys.browser_path(exe):
                line(winsys.native_host_registered(name), tr("{} knows the helper", name))
        talked = time.time() - self.api.last_contact < 900
        seen = config.load_json("native_seen.json", {})
        via_helper = any(time.time() - t < 900 for t in seen.values()) if isinstance(seen, dict) else False
        if talked:
            line(True, tr("An add-in talked to the program in the last 15 minutes") + (" " + tr("...through the browsers' helper") if via_helper else ""))
        else:
            ok_all = False
            lines.append("✗ " + tr("No add-in talked lately: open the browser, make sure the Barq Download add-in is on (Extensions page), then click a download link and test again."))
        if ok_all:
            lines.append(tr("Everything works."))
        return "\n".join(lines)

    # ------------------------------------------------------------ updates

    def check_updates(self, manual=False):
        cfg = self.m.net
        dlg = None
        if manual:
            from .ui.dialogs_misc import UpdateDialog
            dlg = UpdateDialog(self)
            self.dialogs["update"] = dlg
            dlg.present()

        def got(info, err):
            if err is not None:
                if dlg is not None:
                    dlg.set_state(tr("Could not check for updates"), str(err))
                return
            ver = info.get("version")
            if not selfupdate.newer(ver, config.VERSION):
                if dlg is not None:
                    dlg.set_state(tr("Barq Download is up to date"), tr("Version {} is the newest version.", config.VERSION))
                return
            if not selfupdate.can_update_itself():
                if dlg is not None:
                    dlg.set_state(tr("Version {} is available", ver), tr("This copy was not installed with the setup, so it cannot update itself."))
                return
            self.download_update(info, dlg)

        common.run_bg(lambda: selfupdate.fetch_info(cfg), got)

    def download_update(self, info, dlg):
        cfg = self.m.net
        ver = info.get("version")
        if dlg is not None:
            dlg.set_state(tr("Downloading version {}…", ver), "", 0)
        else:
            self.tray_message(tr("A new version is being prepared. It is installed by itself when it is ready."))
        state = {"p": 0}

        def prog(done, total):
            state["p"] = done / total if total else -1

        timer = QTimer()
        if dlg is not None:
            timer.timeout.connect(lambda: dlg.set_state(tr("Downloading version {}…", ver), "", state["p"]))
            timer.start(300)

        def got(path, err):
            timer.stop()
            if err is not None:
                if dlg is not None:
                    dlg.set_state(tr("Could not get the update"), str(err))
                return
            if dlg is not None:
                dlg.set_state(tr("Installing version {}…", ver), tr("Barq Download closes now and opens again when it is installed."), -1)
            QTimer.singleShot(1500, lambda: self.install_update(path))

        common.run_bg(lambda: selfupdate.download_setup(cfg, info, prog), got)
        self._update_timer_keep = timer

    def install_update(self, path):
        try:
            self.m.shutdown(restart=True)
            selfupdate.run_setup(path)
        except OSError as e:
            common.warn(None, tr("Could not start the update:\n\n{}", e))
            return
        self.quitting = True
        self.api.stop()
        if self.tray is not None:
            self.tray.hide()
        self.qapp.quit()

    def update_video_tools(self):
        cfg = self.m.net

        def done(res, err):
            if err is not None:
                common.warn(self.win, tr("Could not update yt-dlp:\n\n{}", err))
                return
            _changed, ver = res
            common.info(self.win, tr("Barq Download {}\n\nThe video downloader (yt-dlp) is up to date.\n\n{}", config.VERSION, ver))

        common.run_bg(lambda: tools.update_ytdlp(cfg, force=True), done)

    def daily_tools(self):
        cfg = self.m.net
        common.run_bg(lambda: tools.daily_update(cfg, log), None)

    # ------------------------------------------------------------ the end

    def restart(self):
        self.quitting = True
        for w in list(self.progress.values()):
            w.timer.stop()
        self.m.shutdown(restart=True)
        self.api.stop()
        if self.tray is not None:
            self.tray.hide()
        if self.server is not None:
            self.server.close()
        if getattr(sys, "frozen", False):
            QProcess.startDetached(sys.executable, [])
        else:
            QProcess.startDetached(sys.executable, [os.path.join(config.app_dir(), "main.py")])
        self.qapp.quit()

    def quit(self):
        if self.quitting:
            return
        self.quitting = True
        try:
            self.win.save_columns()
            self.s.window_geometry = bytes(self.win.saveGeometry().toBase64()).decode()
            self.s.splitter = self.win.split.sizes()
            self.s.save()
        except Exception:
            pass
        for w in list(self.progress.values()):
            w.timer.stop()
            w.hide()
        self.m.shutdown()
        self.api.stop()
        if self.tray is not None:
            self.tray.hide()
        self.qapp.quit()


def single_instance(args):
    """Returns the QLocalServer of this (first) copy, or None after handing the arguments to the running copy."""
    name = "BarqDownload-" + (os.environ.get("USERNAME") or os.environ.get("USER") or "user")
    sock = QLocalSocket()
    sock.connectToServer(name)
    if sock.waitForConnected(1500):
        sock.write(json.dumps(args).encode("utf-8"))
        sock.flush()
        if sock.waitForReadyRead(6000) and bytes(sock.readAll()) == b"ok":
            return None
        from PySide6.QtWidgets import QMessageBox
        box = QMessageBox(QMessageBox.Question, "Barq Download",
                          tr("Barq Download is open but does not answer. Close it and start it fresh?"),
                          QMessageBox.Yes | QMessageBox.No)
        box.button(QMessageBox.Yes).setText(tr("Yes"))
        box.button(QMessageBox.No).setText(tr("No"))
        if box.exec() != QMessageBox.Yes:
            return None
        try:
            with open(os.path.join(config.data_dir(), "app.pid")) as f:
                pid = int(f.read().strip())
            if config.IS_WIN:
                import subprocess
                subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True, creationflags=0x08000000)
            else:
                os.kill(pid, 9)
            time.sleep(1)
        except (OSError, ValueError):
            pass
    QLocalServer.removeServer(name)
    server = QLocalServer()
    server.listen(name)
    try:
        with open(os.path.join(config.data_dir(), "app.pid"), "w") as f:
            f.write(str(os.getpid()))
    except OSError:
        pass
    return server


def main(argv):
    args = argv[1:]
    s = config.Settings()
    if s.gpu_drawing:
        os.environ["QT_WIDGETS_RHI"] = "1"
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    qapp = QApplication(argv[:1])
    qapp.setApplicationName("Barq Download")
    qapp.setOrganizationName("Barq")
    qapp.setQuitOnLastWindowClosed(False)
    qapp.setWindowIcon(icons.icon("app"))
    i18n.set_language(s.language or winsys.setup_language() or winsys.windows_language())
    server = single_instance(args)
    if server is None:
        return 0
    app = App(qapp, args, server)
    qapp._barq = app
    return qapp.exec()
