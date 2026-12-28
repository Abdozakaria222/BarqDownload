"""Smaller windows: category, columns, download complete, countdown, find, properties, refresh address,
move / rename, about, tips, what's new, shortcuts, appearance, adding the extension to a browser, updates."""
import os
import time

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFontComboBox, QFormLayout, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QProgressBar, QPushButton, QRadioButton, QSlider,
                               QSpinBox, QTextBrowser, QVBoxLayout, QWidget)

from .. import config, util, winsys
from ..i18n import ltr, tr, tx
from ..model import DONE
from . import common, icons
from .listview import COLUMNS


class CategoryDialog(common.Dialog):
    def __init__(self, app, cid=None):
        super().__init__(app.win, tr("Category properties") if cid else tr("Add category"), modal=True)
        self.app = app
        self.cid = cid
        c = app.m.category(cid) if cid else None
        self.c = c
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(tr(c["name"]) if c and c.get("builtin") else (c["name"] if c else ""))
        self.name.setPlaceholderText(tr("e.g. Courses"))
        self.name.setReadOnly(bool(c and c.get("builtin")))
        form.addRow(tr("Category name"), self.name)
        self.exts = QLineEdit(c["exts"] if c else "")
        self.exts.setPlaceholderText(tr("mp4 mkv avi (separated by spaces)"))
        form.addRow(tr("File types"), self.exts)
        self.sites = QLineEdit(c.get("sites", "") if c else "")
        self.sites.setPlaceholderText(tr("udemy.com *.coursera.org (optional)"))
        form.addRow(tr("Sites"), self.sites)
        self.dir = common.PathField(c.get("dir", "") if c else "",
                                    placeholder=tr("automatic (Downloads\\{})", (c["name"] if c else self.name.text()) or "…"))
        form.addRow(tr("Save files to"), self.dir)
        lay.addLayout(form)
        lay.addWidget(common.hint(tr("Files with these extensions, or from these sites, are put into this category and saved to its folder.")))
        specs = [("OK", self.ok, True), ("Cancel", self.reject, False)]
        row, _b = common.buttons(*specs)
        if c and not c.get("builtin"):
            d = QPushButton(tr("Delete category"))
            d.clicked.connect(lambda: (app.delete_category(cid), self.accept()))
            row.insertWidget(0, d)
        lay.addLayout(row)
        self.setMinimumWidth(480)

    def ok(self):
        name = self.name.text().strip()
        m = self.app.m
        if not name:
            common.warn(self, tr("Give the category a name"))
            return
        if self.c is None:
            if any((tr(x["name"]) if x.get("builtin") else x["name"]).lower() == name.lower() for x in m.categories):
                common.warn(self, tr("A category with this name already exists"))
                return
            cid = "c%d" % self.app.s.new_id()
            m.categories.append({"id": cid, "name": name, "exts": self.exts.text().strip(), "sites": self.sites.text().strip(),
                                 "dir": self.dir.text(), "builtin": False})
        else:
            if not self.c.get("builtin"):
                self.c["name"] = name
            self.c["exts"] = self.exts.text().strip()
            self.c["sites"] = self.sites.text().strip()
            self.c["dir"] = self.dir.text()
        m.save_categories()
        self.app.win.rebuild_sidebar()
        self.accept()


class ColumnsDialog(common.Dialog):
    def __init__(self, app):
        super().__init__(app.win, tr("Columns"), modal=True)
        self.app = app
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(tr("Show these columns in the download list:")))
        self.boxes = {}
        labels = {"name": "File Name (always shown)", "q": "Q (queue number)"}
        for key, text in COLUMNS:
            cb = QCheckBox(tr(labels.get(key, text)))
            cb.setChecked(key == "name" or key in (app.s.columns or []))
            cb.setEnabled(key != "name")
            lay.addWidget(cb)
            self.boxes[key] = cb
        row, _b = common.buttons(("Reset", self.reset, False), ("OK", self.ok, True), ("Cancel", self.reject, False))
        lay.addLayout(row)

    def reset(self):
        for k, cb in self.boxes.items():
            cb.setChecked(k == "name" or k in config.DEFAULT_COLUMNS)

    def ok(self):
        self.app.s.columns = [k for k, cb in self.boxes.items() if k != "name" and cb.isChecked()]
        self.app.s.save()
        self.app.win.apply_columns()
        self.accept()


class CompleteDialog(common.Dialog):
    def __init__(self, app, it):
        super().__init__(None, tr("Download complete"))
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.app = app
        self.it = it
        path = os.path.join(it.dir, it.file_name)
        lay = QVBoxLayout(self)
        t = QLabel(tr("The file was downloaded successfully"))
        t.setObjectName("title")
        lay.addWidget(t)
        form = QFormLayout()
        a = QLineEdit(it.url)
        a.setReadOnly(True)
        form.addRow(tr("Address"), a)
        form.addRow(tr("File size"), QLabel(ltr(util.fmt_size(it.size))))
        p = QLineEdit(path)
        p.setReadOnly(True)
        form.addRow(tr("Saved as"), p)
        lay.addLayout(form)
        row = QHBoxLayout()
        for text, cb in (("Open", lambda: app.open_item(it)), ("Open with…", lambda: app.open_with(it)),
                         ("Open folder", lambda: app.open_folder(it))):
            b = QPushButton(tr(text))
            b.clicked.connect(lambda _=False, cb=cb: (cb(), self.close()))
            row.addWidget(b)
        row.addStretch(1)
        c = QPushButton(tr("Close"))
        c.setDefault(True)
        c.clicked.connect(self.close)
        row.addWidget(c)
        lay.addLayout(row)
        self.dont = QCheckBox(tr("Don't show this again"))
        lay.addWidget(self.dont)
        self.setMinimumWidth(520)

    def done(self, r):
        if self.dont.isChecked():
            self.app.s.show_complete_dialog = False
            self.app.s.save()
        super().done(r)

    def closeEvent(self, e):
        if self.dont.isChecked():
            self.app.s.show_complete_dialog = False
            self.app.s.save()
        super().closeEvent(e)


class CountdownDialog(common.Dialog):
    WHAT = {1: "shut down the computer", 2: "put the computer to sleep", 4: "hibernate the computer"}

    def __init__(self, app, action, force):
        super().__init__(None, "Barq Download")
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.app = app
        self.action = action
        self.force = force
        self.left = 30
        lay = QVBoxLayout(self)
        t = QLabel(tr("All downloads are finished."))
        t.setObjectName("title")
        lay.addWidget(t)
        self.label = QLabel()
        lay.addWidget(self.label)
        self.bar = QProgressBar()
        self.bar.setRange(0, 30)
        self.bar.setTextVisible(False)
        lay.addWidget(self.bar)
        row, _b = common.buttons(("Now", self.now, False), ("Stop", self.reject, True))
        lay.addLayout(row)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.step)
        self.timer.start(1000)
        self.update_text()
        self.setMinimumWidth(420)

    def update_text(self):
        self.label.setText(tr("Barq Download will {} in {} seconds.", tr(self.WHAT.get(self.action, "")), self.left))
        self.bar.setValue(30 - self.left)

    def step(self):
        self.left -= 1
        if self.left <= 0:
            self.now()
        else:
            self.update_text()

    def now(self):
        self.timer.stop()
        self.accept()
        self.app.m.power(self.action, self.force)


class FindDialog(common.Dialog):
    def __init__(self, app):
        super().__init__(app.win, tr("Find file"))
        self.app = app
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.what = QLineEdit()
        form.addRow(tr("Find what"), self.what)
        lay.addLayout(form)
        lay.addWidget(QLabel(tr("Look in")))
        self.in_name = QCheckBox(tr("File name"))
        self.in_name.setChecked(True)
        self.in_addr = QCheckBox(tr("Address, referer and parent web page"))
        lay.addWidget(self.in_name)
        lay.addWidget(self.in_addr)
        self.case = QCheckBox(tr("Match case"))
        self.whole = QCheckBox(tr("Match whole string"))
        lay.addWidget(self.case)
        lay.addWidget(self.whole)
        self.result = common.hint("")
        lay.addWidget(self.result)
        row, _b = common.buttons(("Find Next", self.next, True), ("Cancel", self.close, False))
        lay.addLayout(row)
        self.setMinimumWidth(420)

    def next(self):
        st = (self.what.text(), self.in_name.isChecked(), self.in_addr.isChecked(), self.case.isChecked(), self.whole.isChecked())
        self.app.win.find_state = st
        ok = self.app.find_next(*st)
        self.result.setText("" if ok else tr("Not found"))


class PropertiesDialog(common.Dialog):
    def __init__(self, app, it):
        super().__init__(app.win, tr("File Properties – {}", it.file_name))
        self.app = app
        self.it = it
        lay = QVBoxLayout(self)
        form = QGridLayout()
        form.setColumnStretch(1, 1)
        r = 0

        def add(label, w):
            nonlocal r
            form.addWidget(QLabel(tr(label)), r, 0)
            form.addWidget(w, r, 1)
            r += 1

        self.name = QLineEdit(it.file_name)
        add("File name", self.name)
        self.dir = common.PathField(it.dir)
        add("Save To", self.dir)
        self.url = QLineEdit(it.url)
        add("Address", self.url)
        self.ref = QLineEdit(it.referer or "")
        add("Referer", self.ref)
        pw = QWidget()
        pl = QHBoxLayout(pw)
        pl.setContentsMargins(0, 0, 0, 0)
        self.page = QLineEdit(it.parent_page or "")
        ob = QPushButton(tr("Open the page"))
        ob.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.page.text() or self.ref.text())))
        ob.setEnabled(bool(it.parent_page or it.referer))
        pl.addWidget(self.page, 1)
        pl.addWidget(ob)
        add("Parent web page", pw)
        self.desc = QLineEdit(it.description or "")
        add("Description", self.desc)
        self.checksum = QLineEdit(it.checksum or "")
        self.checksum.setPlaceholderText(tr("MD5 / SHA-1 / SHA-256 (optional)"))
        add("Checksum", self.checksum)
        add("Size", QLabel(ltr(util.fmt_size(it.size)) if it.size and it.size > 0 else tr("Unknown size")))
        from .listview import fmt_date, status_text
        res = status_text(it) + (f" – {tx(it.error)}" if it.error else "")
        lab = QLabel(tr("Result: {}", res))
        lab.setWordWrap(True)
        add("Status", lab)
        add("Date Added", QLabel(fmt_date(it.date_added)))
        add("Last Try Date", QLabel(fmt_date(it.last_try)))
        lay.addLayout(form)
        self.auth = QCheckBox(tr("Use authorization (server login)"))
        self.auth.setChecked(bool(it.auth_user))
        lay.addWidget(self.auth)
        aw = QWidget()
        al = QHBoxLayout(aw)
        al.setContentsMargins(20, 0, 0, 0)
        self.login = QLineEdit(it.auth_user or "")
        self.login.setPlaceholderText(tr("Login"))
        self.password = QLineEdit(it.auth_pass or "")
        self.password.setPlaceholderText(tr("Password"))
        self.password.setEchoMode(QLineEdit.Password)
        al.addWidget(self.login)
        al.addWidget(self.password)
        aw.setVisible(self.auth.isChecked())
        self.auth.toggled.connect(aw.setVisible)
        lay.addWidget(aw)
        row, _b = common.buttons(("OK", self.ok, True), ("Cancel", self.reject, False))
        lay.addLayout(row)
        self.setMinimumWidth(600)

    def ok(self):
        it = self.it
        m = self.app.m
        from .dialogs_add import valid_checksum
        if not valid_checksum(self.checksum.text()):
            common.warn(self, tr("This is not a checksum: paste its MD5, SHA-1, SHA-256, SHA-384 or SHA-512 value"))
            return
        name, folder = self.name.text().strip(), self.dir.text().strip()
        if name and folder and (name != it.file_name or os.path.normcase(folder) != os.path.normcase(it.dir)):
            err = m.move_rename(it, folder, name)
            if err:
                common.warn(self, err)
                return
        url = self.url.text().strip()
        if url and url != it.url:
            m.refresh_address(it, url)
        it.referer = self.ref.text().strip() or None
        it.parent_page = self.page.text().strip() or None
        it.description = self.desc.text().strip() or None
        it.checksum = self.checksum.text().strip() or None
        if self.auth.isChecked():
            it.auth_user, it.auth_pass = self.login.text(), self.password.text()
        else:
            it.auth_user = it.auth_pass = None
        m.touch(it)
        self.accept()


class RefreshDialog(common.Dialog):
    def __init__(self, app, it):
        super().__init__(app.win, tr("Refresh download address"))
        self.app = app
        self.it = it
        lay = QVBoxLayout(self)
        t = QLabel(it.file_name)
        t.setObjectName("title")
        lay.addWidget(t)
        lay.addWidget(QLabel(tr("1. Open the web page where you got this file.")))
        lay.addWidget(QLabel(tr("2. Click its download link again: the new address comes here by itself.")))
        r = QHBoxLayout()
        ob = QPushButton(tr("Open the page"))
        ob.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(it.parent_page or it.referer or it.url)))
        r.addWidget(ob)
        r.addStretch(1)
        lay.addLayout(r)
        self.wait_label = common.hint(tr("Waiting for the new address from the browser…"))
        lay.addWidget(self.wait_label)
        lay.addWidget(QLabel(tr("Or paste the new address here:")))
        row = QHBoxLayout()
        self.url = QLineEdit()
        self.url.setPlaceholderText("https://…")
        use = QPushButton(tr("Use it"))
        use.clicked.connect(self.use)
        row.addWidget(self.url, 1)
        row.addWidget(use)
        lay.addLayout(row)
        row, _b = common.buttons(("Stop waiting", self.reject, False))
        lay.addLayout(row)
        app.m.waiting_refresh = it.id
        self.setMinimumWidth(560)

    def use(self):
        u = self.url.text().strip()
        if not u.lower().startswith(("http://", "https://", "ftp://", "ftps://")):
            common.warn(self, tr("Please enter a valid http://, https:// or ftp:// address"))
            return
        self.app.m.refresh_address(self.it, u)
        self.app.m.waiting_refresh = None
        self.accept()
        self.app.resume(self.it)

    def got(self):
        self.app.m.waiting_refresh = None
        self.accept()

    def done(self, r):
        if self.app.m.waiting_refresh == self.it.id:
            self.app.m.waiting_refresh = None
        super().done(r)


class MoveDialog(common.Dialog):
    def __init__(self, app, it):
        super().__init__(app.win, tr("Move / Rename…").rstrip("…"), modal=True)
        self.app = app
        self.it = it
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(it.file_name)
        form.addRow(tr("File name"), self.name)
        self.dir = common.PathField(it.dir)
        form.addRow(tr("Save To"), self.dir)
        lay.addLayout(form)
        row, _b = common.buttons(("OK", self.ok, True), ("Cancel", self.reject, False))
        lay.addLayout(row)
        self.setMinimumWidth(520)

    def ok(self):
        err = self.app.m.move_rename(self.it, self.dir.text(), self.name.text().strip() or self.it.file_name)
        if err:
            common.warn(self, err)
            return
        self.accept()


class AboutDialog(common.Dialog):
    def __init__(self, app):
        super().__init__(app.win, tr("About Barq Download"), modal=True)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(icons.draw("app", 72))
        top.addWidget(ic)
        col = QVBoxLayout()
        t = QLabel("Barq Download")
        t.setObjectName("title")
        col.addWidget(t)
        col.addWidget(QLabel(tr("Version {}", config.VERSION)))
        link = QLabel(f'<a href="https://github.com/{config.GITHUB_REPO}/releases">{tr("Official download page (GitHub)")}</a>')
        link.setOpenExternalLinks(True)
        col.addWidget(link)
        col.addWidget(common.hint(tr("Download Barq Download only from its official page.")))
        top.addLayout(col, 1)
        lay.addLayout(top)
        row, _b = common.buttons(("Close", self.accept, True))
        lay.addLayout(row)
        self.setMinimumWidth(420)


TIPS = [
    "Turn on Options > General > Watch the clipboard: when you copy a download link anywhere, Barq Download offers to download it.",
    "A download uses several connections at the same time. A server that gets slow with many can be given fewer in Options > Connection > Exceptions.",
    "With the Scheduler a queue can start at night, and the computer can shut down when it is done.",
    "Downloads > When all downloads finish can shut down, sleep or hibernate the computer after the last file.",
    "Turn on the speed limiter on the toolbar to keep the internet usable for other things while you download.",
    "Right click a category in the sidebar > Properties to change its file types and the folder it saves to.",
    "More columns, like Date Added, Save To and Referer, can be shown with View > Columns.",
    "Tasks > Run site grabber collects the pictures, videos or archives of a whole web site.",
    "In the browser, hold Alt while you click a link to let the browser download it itself.",
    "Right-click a video or a song > Play while downloading to start watching or listening before it has finished.",
]


class TipDialog(common.Dialog):
    def __init__(self, app):
        super().__init__(app.win, tr("Tip of the day"))
        self.app = app
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(icons.draw("app", 48))
        top.addWidget(ic, 0, Qt.AlignTop)
        col = QVBoxLayout()
        t = QLabel(tr("Did you know…"))
        t.setObjectName("title")
        col.addWidget(t)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setMinimumHeight(70)
        col.addWidget(self.text)
        self.count = common.hint("")
        col.addWidget(self.count)
        top.addLayout(col, 1)
        lay.addLayout(top)
        self.show_tips = QCheckBox(tr("Show tips at startup"))
        self.show_tips.setChecked(bool(app.s.show_tips))
        self.show_tips.toggled.connect(lambda v: (setattr(app.s, "show_tips", v), app.s.save()))
        lay.addWidget(self.show_tips)
        row, _b = common.buttons(("Next tip", self.next_tip, False), ("Close", self.accept, True))
        lay.addLayout(row)
        self.index = int(app.s.tip_index or 0) % len(TIPS)
        self.show_tip()
        self.setMinimumWidth(500)

    def show_tip(self):
        self.text.setText(tr(TIPS[self.index]))
        self.count.setText(tr("Tip {} of {}", self.index + 1, len(TIPS)))
        self.app.s.tip_index = (self.index + 1) % len(TIPS)
        self.app.s.save()

    def next_tip(self):
        self.index = (self.index + 1) % len(TIPS)
        self.show_tip()


WHATS_NEW = [
    "The first version of Barq Download for Windows.",
    "Downloads in parts with many connections, resume, queues, the scheduler and the speed limiter.",
    "Site Grabber, playlists, parts of videos, MP3 files and subtitles (with yt-dlp and FFmpeg).",
    "Torrents: magnet links and .torrent files, choosing files, sharing after the download.",
    "The browser extension for Chrome, Edge, Brave, Opera, Vivaldi and Firefox.",
    "8 languages and 13 looks.",
]


class TextDialog(common.Dialog):
    def __init__(self, parent, title, html, width=520, height=420):
        super().__init__(parent, title)
        lay = QVBoxLayout(self)
        b = QTextBrowser()
        b.setOpenExternalLinks(True)
        b.setHtml(html)
        lay.addWidget(b)
        row, _b = common.buttons(("Close", self.accept, True))
        lay.addLayout(row)
        self.resize(width, height)


def whats_new_html():
    items = "".join(f"<li>{tr(x)}</li>" for x in WHATS_NEW)
    return f"<h3>{tr('What’s new in Barq Download')} {config.VERSION}</h3><ul>{items}</ul>"


SHORTCUTS = [
    ("Ctrl+N, Ctrl+V", "add a download (a copied address)"),
    ("Ctrl+B", "add several addresses"),
    ("Enter", "open the download (its window, or the file)"),
    ("Alt+Enter", "properties"),
    ("F2", "rename / move the file"),
    ("Ctrl+R", "resume"),
    ("Ctrl+S", "stop"),
    ("Ctrl+O", "open the file"),
    ("Ctrl+E", "open its folder"),
    ("Ctrl+C", "copy the address"),
    ("Delete", "delete"),
    ("↑ ↓, Home, End", "move in the list (with Shift: select)"),
    ("Ctrl+A", "select all"),
    ("Ctrl+F, F3", "find, find the next"),
    ("F1", "this list"),
]


def shortcuts_html():
    rows = "".join(f"<tr><td style='padding:3px 14px 3px 0'><b>{k}</b></td><td>{tr(v)}</td></tr>" for k, v in SHORTCUTS)
    return f"<h3>{tr('Keyboard shortcuts')}</h3><table>{rows}</table>"


class AppearanceDialog(common.Dialog):
    def __init__(self, app):
        super().__init__(app.win, tr("Appearance…").rstrip("…"))
        self.app = app
        s = app.s
        self.saved = dict(picture_visibility=s.picture_visibility, window_opacity=s.window_opacity, text_size=s.text_size,
                          font=s.font, background=s.background)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.pic = QSlider(Qt.Horizontal)
        self.pic.setRange(5, 100)
        self.pic.setValue(int(s.picture_visibility))
        form.addRow(tr("Picture visibility"), self.pic)
        self.op = QSlider(Qt.Horizontal)
        self.op.setRange(30, 100)
        self.op.setValue(int(s.window_opacity))
        form.addRow(tr("Window opacity"), self.op)
        self.size = QSpinBox()
        self.size.setRange(80, 160)
        self.size.setSuffix(" %")
        self.size.setSingleStep(10)
        self.size.setValue(int(s.text_size))
        form.addRow(tr("Text size"), self.size)
        fr = QHBoxLayout()
        self.font_default = QCheckBox(tr("Default (Segoe UI)"))
        self.font_default.setChecked(not s.font)
        self.font = QFontComboBox()
        if s.font:
            self.font.setCurrentFont(QFont(s.font))
        self.font.setEnabled(bool(s.font))
        self.font_default.toggled.connect(lambda v: self.font.setEnabled(not v))
        fr.addWidget(self.font_default)
        fr.addWidget(self.font, 1)
        form.addRow(tr("Font"), fr)
        self.bg = common.PathField(s.background, folder=False, filter_="Images (*.png *.jpg *.jpeg *.bmp *.webp)",
                                   placeholder=tr("none (the theme's colors)"))
        form.addRow(tr("Background picture"), self.bg)
        lay.addLayout(form)
        for w in (self.pic, self.op):
            w.valueChanged.connect(self.apply)
        self.size.valueChanged.connect(self.apply)
        self.font.currentFontChanged.connect(self.apply)
        self.font_default.toggled.connect(self.apply)
        self.bg.edit.textChanged.connect(self.apply)
        row, _b = common.buttons(("OK", self.ok, True), ("Cancel", self.cancel, False))
        lay.addLayout(row)
        self.setMinimumWidth(480)

    def apply(self, *_a):
        s = self.app.s
        s.picture_visibility = self.pic.value()
        s.window_opacity = self.op.value()
        s.text_size = self.size.value()
        s.font = "" if self.font_default.isChecked() else self.font.currentFont().family()
        s.background = self.bg.text()
        self.app.apply_theme()

    def ok(self):
        self.apply()
        self.app.s.save()
        self.accept()

    def cancel(self):
        for k, v in self.saved.items():
            setattr(self.app.s, k, v)
        self.app.apply_theme()
        self.reject()


class BrowserDialog(common.Dialog):
    """Add Barq Download to your browser."""

    def __init__(self, app):
        super().__init__(app.win, tr("Add Barq Download to your browser"))
        self.app = app
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(tr("Click your browser:")))
        grid = QGridLayout()
        for i, (name, exe, page) in enumerate(winsys.BROWSERS):
            path = winsys.browser_path(exe)
            b = QPushButton(name)
            b.setMinimumHeight(34)
            if path:
                b.clicked.connect(lambda _=False, n=name, p=path, pg=page: self.open_browser(n, p, pg))
            else:
                b.setEnabled(False)
                b.setToolTip(tr("Not installed on this computer"))
            grid.addWidget(b, i // 3, i % 3)
        lay.addLayout(grid)
        self.steps = QLabel()
        self.steps.setWordWrap(True)
        self.steps.setMinimumHeight(110)
        lay.addWidget(QLabel(tr("Almost done:")))
        lay.addWidget(self.steps)
        self.folder = QLineEdit(app.extension_folder("Chrome"))
        self.folder.setReadOnly(True)
        lay.addWidget(self.folder)
        row = QHBoxLayout()
        for text, cb in (("Copy folder path", self.copy_path), ("Test the link", self.test), ("Repair the add-in", self.repair)):
            b = QPushButton(tr(text))
            b.clicked.connect(cb)
            row.addWidget(b)
        row.addStretch(1)
        c = QPushButton(tr("Close"))
        c.clicked.connect(self.accept)
        row.addWidget(c)
        lay.addLayout(row)
        self.result = QLabel()
        self.result.setWordWrap(True)
        lay.addWidget(self.result)
        self.setMinimumWidth(600)

    def copy_path(self):
        common.copy_text(self.folder.text())

    def open_browser(self, name, path, page):
        self.app.install_extension_files()
        folder = self.app.extension_folder(name)
        self.folder.setText(folder)
        common.copy_text(folder)
        try:
            winsys.open_in_browser(path, page)
        except OSError as e:
            common.warn(self, str(e))
            return
        if name == "Firefox":
            self.steps.setText(tr("Firefox opened its add-ons debugging page.\n1. Click \"Load Temporary Add-on…\".\n"
                                  "2. Paste the folder path (Ctrl+V, it is already copied) and open the file \"manifest.json\" in it.\n\n"
                                  "Firefox removes add-ons loaded this way when it closes. To keep it, Firefox needs a signed add-on: "
                                  "Firefox Developer Edition and ESR can keep it after setting xpinstall.signatures.required to false in about:config."))
        else:
            self.steps.setText(tr("{} opened its extensions page.\n1. Turn on \"Developer mode\" (a switch on that page).\n"
                                  "2. Click \"Load unpacked\".\n3. Paste the folder path (Ctrl+V – it is already copied) and click "
                                  "\"Select folder\".\n\nThat's all: the Barq Download icon appears next to the address bar.", name))

    def repair(self):
        self.app.install_extension_files(force=True)
        winsys.register_native_host()
        self.result.setText(tr("The add-in's files were put back. It starts again by itself within a minute (or click Reload on it in the browser's extensions page)."))

    def test(self):
        self.result.setText(self.app.diagnose_extension())


class UpdateDialog(common.Dialog):
    def __init__(self, app):
        super().__init__(app.win if app.win.isVisible() else None, tr("Check for updates"))
        self.app = app
        lay = QVBoxLayout(self)
        self.title = QLabel(tr("Checking for updates…"))
        self.title.setObjectName("title")
        lay.addWidget(self.title)
        self.text = QLabel(tr("This is version {}.", config.VERSION))
        self.text.setWordWrap(True)
        lay.addWidget(self.text)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        lay.addWidget(self.bar)
        row, self.btns = common.buttons(("Close", self.accept, True))
        lay.addLayout(row)
        self.setMinimumWidth(460)

    def set_state(self, title, text="", progress=None):
        self.title.setText(title)
        if text:
            self.text.setText(text)
        if progress is None:
            self.bar.hide()
        else:
            self.bar.show()
            if progress < 0:
                self.bar.setRange(0, 0)
            else:
                self.bar.setRange(0, 1000)
                self.bar.setValue(int(progress * 1000))
