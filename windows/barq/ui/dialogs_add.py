"""Download File Info (adding one download), Add batch download, and the question about a duplicate link."""
import os
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QPlainTextEdit, QPushButton, QRadioButton, QSpinBox, QVBoxLayout,
                               QWidget)

from .. import net, util
from ..i18n import ltr, tr, tx
from ..model import DONE, TORRENT, VIDEO
from . import common

HEX_LENGTHS = (32, 40, 64, 96, 128)


def valid_checksum(v):
    v = (v or "").strip()
    return not v or (len(v) in HEX_LENGTHS and re.fullmatch(r"[0-9a-fA-F]+", v) is not None)


class AddUrlDialog(common.Dialog):
    """Download File Info."""

    def __init__(self, app, url="", data=None, pending=None):
        super().__init__(app.win if app.win.isVisible() else None, tr("Download File Info"))
        self.app = app
        self.m = app.m
        self.data = data or {}
        self.pending = pending
        self.item = None             # the item when it already started (start while showing)
        self.info = None
        self.dir_touched = False
        self.name_touched = False
        self.setMinimumWidth(620)
        lay = QVBoxLayout(self)
        form = QGridLayout()
        form.setColumnStretch(1, 1)
        r = 0
        form.addWidget(QLabel(tr("Address")), r, 0)
        self.url = QLineEdit(url)
        self.url.setPlaceholderText("https://example.com/file")
        self.check_btn = QPushButton(tr("Check"))
        self.check_btn.clicked.connect(self.check)
        row = QHBoxLayout()
        row.addWidget(self.url, 1)
        row.addWidget(self.check_btn)
        form.addLayout(row, r, 1)
        r += 1
        form.addWidget(QLabel(tr("Category")), r, 0)
        self.cat = QComboBox()
        self.cat.addItem(tr("General"), "")
        for c in self.m.categories:
            self.cat.addItem(tr(c["name"]) if c.get("builtin") else c["name"], c["id"])
        self.cat.currentIndexChanged.connect(self.category_changed)
        form.addWidget(self.cat, r, 1)
        r += 1
        form.addWidget(QLabel(tr("File name")), r, 0)
        self.name = QLineEdit()
        self.name.setPlaceholderText(tr("The name the file gets"))
        self.name.textEdited.connect(lambda _t: (setattr(self, "name_touched", True), self.check_exists()))
        form.addWidget(self.name, r, 1)
        r += 1
        form.addWidget(QLabel(tr("Save As")), r, 0)
        self.dir = common.PathField(app.s.main_dir)
        self.dir.edit.textEdited.connect(lambda _t: (setattr(self, "dir_touched", True), self.check_exists()))
        self.dir.edit.textChanged.connect(lambda _t: self.check_exists())
        form.addWidget(self.dir, r, 1)
        r += 1
        self.remember = QCheckBox()
        form.addWidget(self.remember, r, 1)
        r += 1
        self.exists = QFrame()
        ex = QHBoxLayout(self.exists)
        ex.setContentsMargins(6, 4, 6, 4)
        self.exists_label = QLabel()
        self.exists_label.setWordWrap(True)
        self.exists_label.setObjectName("error")
        b1 = QPushButton(tr("Replace it"))
        b1.clicked.connect(self.replace_it)
        b2 = QPushButton(tr("New name (numbered)"))
        b2.clicked.connect(self.numbered)
        ex.addWidget(self.exists_label, 1)
        ex.addWidget(b1)
        ex.addWidget(b2)
        self.exists.hide()
        self.overwrite = False
        form.addWidget(self.exists, r, 0, 1, 2)
        r += 1
        form.addWidget(QLabel(tr("Description")), r, 0)
        self.desc = QLineEdit()
        self.desc.setPlaceholderText(tr("optional note"))
        form.addWidget(self.desc, r, 1)
        r += 1
        form.addWidget(QLabel(tr("Checksum")), r, 0)
        self.checksum = QLineEdit()
        self.checksum.setPlaceholderText(tr("MD5 / SHA-1 / SHA-256 (optional)"))
        form.addWidget(self.checksum, r, 1)
        r += 1
        self.auth = QCheckBox(tr("Use authorization"))
        form.addWidget(self.auth, r, 0, 1, 2)
        r += 1
        aw = QWidget()
        al = QHBoxLayout(aw)
        al.setContentsMargins(20, 0, 0, 0)
        self.login = QLineEdit()
        self.login.setPlaceholderText(tr("Login"))
        self.password = QLineEdit()
        self.password.setPlaceholderText(tr("Password"))
        self.password.setEchoMode(QLineEdit.Password)
        al.addWidget(self.login)
        al.addWidget(self.password)
        aw.setVisible(False)
        self.auth.toggled.connect(aw.setVisible)
        form.addWidget(aw, r, 0, 1, 2)
        r += 1
        lay.addLayout(form)
        self.info_label = common.hint(tr("Paste a link and press Check"))
        lay.addWidget(self.info_label)
        bottom = QHBoxLayout()
        bottom.addWidget(QLabel(tr("Connections")))
        self.conns = QSpinBox()
        self.conns.setRange(1, 64)
        self.conns.setValue(int(app.s.max_connections))
        bottom.addWidget(self.conns)
        bottom.addSpacing(16)
        bottom.addWidget(QLabel(tr("Queue")))
        self.queue = QComboBox()
        for q in self.m.queues:
            self.queue.addItem(tr("Main queue") if q.id == 0 else q.name, q.id)
        bottom.addWidget(self.queue)
        bottom.addStretch(1)
        lay.addLayout(bottom)
        row = QHBoxLayout()
        self.browser_btn = QPushButton(tr("Download with the browser"))
        self.browser_btn.clicked.connect(self.with_browser)
        self.browser_btn.setVisible(pending is not None)
        row.addWidget(self.browser_btn)
        row.addStretch(1)
        self.later_btn = QPushButton(tr("Download Later"))
        self.later_btn.clicked.connect(lambda: self.go(later=True))
        self.start_btn = QPushButton(tr("Start Download"))
        self.start_btn.setObjectName("primary")
        self.start_btn.setDefault(True)
        self.start_btn.clicked.connect(lambda: self.go(later=False))
        cancel = QPushButton(tr("Cancel"))
        cancel.clicked.connect(self.reject)
        row.addWidget(self.later_btn)
        row.addWidget(self.start_btn)
        row.addWidget(cancel)
        lay.addLayout(row)
        self.fill_from_data()
        if self.url.text().strip() and not self.data.get("kind") == "video":
            self.check()

    # ------------------------------------------------------------ filling

    def fill_from_data(self):
        d = self.data
        name = d.get("fileName") or (util.name_from_url(self.url.text()) if self.url.text().strip() else "")
        if d.get("kind") == "video":
            name = name or util.sanitize(d.get("title") or "video") + (".mp3" if d.get("quality") == "mp3" else ".mp4")
            self.check_btn.setEnabled(False)
            parts = []
            if d.get("videoSize") and d.get("audioSize"):
                parts.append(tr("picture {}", ltr(util.fmt_size(d["videoSize"]))))
                parts.append(tr("sound {}", ltr(util.fmt_size(d["audioSize"]))))
            size = d.get("fileSize") or 0
            text = (ltr(util.fmt_size(size)) if size else tr("Unknown size"))
            if d.get("stream"):
                text += "  ·  " + tr("Video stream (HLS)")
            elif d.get("quality") not in ("mp3", "m4a"):
                text += "  ·  " + tr("Video + audio, joined after download")
            if parts:
                text += "  (" + ", ".join(parts) + ")"
            self.info_label.setText(text)
        self.name.setText(util.sanitize(name) if name else "")
        if d.get("description"):
            self.desc.setText(d["description"])
        self.set_category(util.detect_category(self.m.categories, self.name.text(), self.url.text(), d.get("referer")))

    def set_category(self, cid):
        i = max(0, self.cat.findData(cid or ""))
        self.cat.blockSignals(True)
        self.cat.setCurrentIndex(i)
        self.cat.blockSignals(False)
        self.category_changed()

    def category_changed(self, *_a):
        cid = self.cat.currentData() or ""
        if not self.dir_touched:
            self.dir.setText(self.m.folder_for(cid))
        label = self.cat.currentText()
        self.remember.setText(tr('Remember this path for "{}" category', label))
        self.check_exists()

    def check_exists(self):
        name = self.name.text().strip()
        path = os.path.join(self.dir.text(), name) if name else ""
        if path and os.path.exists(path) and not self.overwrite:
            self.exists_label.setText(tr('A file named "{}" is already in this folder. Replace it, save the new one with a numbered name, or change the name above', name))
            self.exists.show()
        else:
            self.exists.hide()

    def replace_it(self):
        self.overwrite = True
        self.exists.hide()

    def numbered(self):
        self.name.setText(util.unique_name(self.dir.text(), self.name.text().strip()))
        self.overwrite = False
        self.check_exists()

    # ------------------------------------------------------------ checking the address

    def check(self):
        url = self.url.text().strip()
        if not url.lower().startswith(("http://", "https://", "ftp://", "ftps://")):
            self.info_label.setText(tr("Please enter a valid http://, https:// or ftp:// address"))
            return
        if url.lower().startswith(("ftp://", "ftps://")):
            if not self.name.text().strip():
                self.name.setText(util.sanitize(util.name_from_url(url)))
            self.info_label.setText(tr("Resume supported"))
            return
        self.info_label.setText(tr("Checking the address…"))
        self.check_btn.setEnabled(False)
        d = self.data
        req = net.Req(url, d.get("referer"), d.get("cookies"), d.get("userAgent"),
                      self.login.text() if self.auth.isChecked() else None,
                      self.password.text() if self.auth.isChecked() else None)
        cfg = self.m.net
        common.run_bg(lambda: net.probe(req, cfg), self.checked)

    def checked(self, info, err):
        try:
            self.check_btn.setEnabled(True)
        except RuntimeError:
            return
        if err is not None:
            msg = tx(self.m.friendly(err))
            if isinstance(err, net.HttpError) and err.code == 403 and self.pending is not None:
                self.app.tray_message(tr("The server refused Barq Download (it lets only the browser in). The link was opened in the browser, which hands it back with the site's sign-in; if the site still refuses, the browser downloads it itself."))
                self.with_browser()
                return
            self.info_label.setText(msg)
            return
        self.info = info
        if info.content_type == "text/html" and util.ext_of(self.name.text()) not in ("html", "htm"):
            self.info_label.setText(tr("This address opens a web page, not a file. The link may have expired or need a login."))
        else:
            size = ltr(util.fmt_size(info.size)) if info.size and info.size > 0 else tr("Unknown size")
            resume = tr("Resume supported") if info.resumable else tr("No resume support")
            self.info_label.setText(f"{size}  ·  {resume}")
        if not self.name_touched:
            name = info.file_name or self.data.get("fileName") or util.name_from_url(info.final_url)
            name = util.sanitize(name)
            if not util.ext_of(name) and info.content_type:
                name = util.with_ext_from_mime(name, info.content_type)
            self.name.setText(name)
            self.set_category(util.detect_category(self.m.categories, name, self.url.text(), self.data.get("referer")))
        self.check_exists()

    # ------------------------------------------------------------ the end

    def with_browser(self):
        if self.pending is not None:
            self.pending.answer("browser")
            self.pending = None
        self.reject_quietly()

    def reject_quietly(self):
        super().reject()

    def reject(self):
        if self.pending is not None:
            self.pending.answer("cancel")
            self.pending = None
        if self.item is not None:
            self.m.remove([self.item])
            self.item = None
        super().reject()

    def go(self, later):
        url = self.url.text().strip()
        if url.lower().startswith("magnet:"):
            self.app.torrent_dialog(url)
            self.reject_quietly()
            return
        if not url.lower().startswith(("http://", "https://", "ftp://", "ftps://")):
            common.warn(self, tr("Please enter a valid http://, https:// or ftp:// address"))
            return
        if not valid_checksum(self.checksum.text()):
            common.warn(self, tr("This is not a checksum: paste its MD5, SHA-1, SHA-256, SHA-384 or SHA-512 value"))
            return
        name = util.sanitize(self.name.text().strip() or util.name_from_url(url))
        folder = self.dir.text() or self.app.s.main_dir
        cid = self.cat.currentData() or ""
        if self.remember.isChecked():
            paths = dict(self.app.s.category_paths or {})
            paths[cid] = folder
            self.app.s.category_paths = paths
            self.app.s.save()
        if self.item is None:
            old = self.m.find_url(url)
            if old is not None:
                choice = self.app.duplicate_choice(old)
                if choice is None:
                    return
                if choice == 3:
                    self.app.show_or_resume(old)
                    if self.pending is not None:
                        self.pending.answer("taken")
                        self.pending = None
                    self.reject_quietly()
                    return
                if choice == 2:
                    self.m.remove([old])
                    self.overwrite = True
                if choice == 1:
                    name = util.unique_name(folder, name, lambda n: any(x.dir == folder and x.file_name == n for x in self.m.items.values()))
        d = self.data
        fields = dict(file_name=name, dir=folder, category=cid, description=self.desc.text().strip() or None,
                      checksum=self.checksum.text().strip() or None, connections=self.conns.value(),
                      referer=d.get("referer"), parent_page=d.get("page"), cookies=d.get("cookies"),
                      user_agent=d.get("userAgent"), name_locked=True, dir_locked=True, overwrite=self.overwrite)
        if self.auth.isChecked():
            fields.update(auth_user=self.login.text(), auth_pass=self.password.text())
        if self.info is not None:
            fields.update(size=self.info.size, resumable=self.info.resumable)
        elif d.get("fileSize"):
            fields["size"] = int(d["fileSize"])
        kind = None
        if d.get("kind") == "video":
            kind = VIDEO
            fields.update(v_quality=d.get("quality") or "best", v_title=d.get("title"), cookie_file=d.get("cookieFile"))
        if later:
            fields["queue_id"] = self.queue.currentData()
        if self.item is not None:
            it = self.item
            for k, v in fields.items():
                if k not in ("size", "resumable"):
                    setattr(it, k, v)
            self.m.touch(it)
        else:
            it = self.m.new_item(url, kind=kind, **fields)
            self.m.add(it, start=not later, later=later)
            if not later:
                self.app.show_progress(it)
        if self.pending is not None:
            self.pending.answer("taken")
            self.pending = None
        self.item = None
        self.accept()


class BatchDialog(common.Dialog):
    """Add batch download: a list of links, or one address with a * for numbered files."""

    def __init__(self, app, text=""):
        super().__init__(app.win, tr("Add batch download"))
        self.app = app
        self.m = app.m
        self.setMinimumWidth(600)
        lay = QVBoxLayout(self)
        self.r_list = QRadioButton(tr("List of links"))
        self.r_pattern = QRadioButton(tr("Address with a pattern (*)"))
        g = QButtonGroup(self)
        g.addButton(self.r_list)
        g.addButton(self.r_pattern)
        lay.addWidget(self.r_list)
        self.list_box = QWidget()
        ll = QVBoxLayout(self.list_box)
        ll.setContentsMargins(20, 0, 0, 0)
        ll.addWidget(common.hint(tr("Paste the links, one per line. They download one after another in the queue you choose.")))
        self.links = QPlainTextEdit(text)
        self.links.setMinimumHeight(140)
        ll.addWidget(self.links)
        pb = QPushButton(tr("Paste from clipboard"))
        pb.clicked.connect(lambda: self.links.setPlainText("\n".join(util.links_from_text(common.clipboard_text())) or self.links.toPlainText()))
        r = QHBoxLayout()
        r.addWidget(pb)
        r.addStretch(1)
        ll.addLayout(r)
        lay.addWidget(self.list_box)
        lay.addWidget(self.r_pattern)
        self.pat_box = QWidget()
        pl = QGridLayout(self.pat_box)
        pl.setContentsMargins(20, 0, 0, 0)
        pl.addWidget(common.hint(tr("Type an address with a * where the number (or letter) goes, for example")), 0, 0, 1, 4)
        self.pattern = QLineEdit()
        self.pattern.setPlaceholderText("https://www.site.com/pictures/img*.jpg")
        pl.addWidget(self.pattern, 1, 0, 1, 4)
        pl.addWidget(QLabel(tr("From")), 2, 0)
        self.p_from = QLineEdit("1")
        pl.addWidget(self.p_from, 2, 1)
        pl.addWidget(QLabel(tr("To")), 2, 2)
        self.p_to = QLineEdit("10")
        pl.addWidget(self.p_to, 2, 3)
        self.letters = QCheckBox(tr("Letters (a-z) instead of numbers"))
        pl.addWidget(self.letters, 3, 0, 1, 2)
        pl.addWidget(QLabel(tr("Wildcard size")), 3, 2)
        self.width = QSpinBox()
        self.width.setRange(1, 10)
        pl.addWidget(self.width, 3, 3)
        pl.addWidget(common.hint(tr("Wildcard size 3 makes 001, 002 … 010.")), 4, 0, 1, 4)
        self.preview = common.hint("")
        pl.addWidget(self.preview, 5, 0, 1, 4)
        lay.addWidget(self.pat_box)
        for w in (self.pattern, self.p_from, self.p_to):
            w.textChanged.connect(self.update_preview)
        self.letters.toggled.connect(self.update_preview)
        self.width.valueChanged.connect(self.update_preview)
        form = QFormLayout()
        self.save = common.PathField("", placeholder=tr("automatic (by file type)"))
        form.addRow(tr("Save all to"), self.save)
        self.queue = QComboBox()
        for q in self.m.queues:
            self.queue.addItem(tr("Main queue") if q.id == 0 else q.name, q.id)
        form.addRow(tr("Queue"), self.queue)
        self.desc = QLineEdit()
        self.desc.setPlaceholderText(tr("optional"))
        form.addRow(tr("Description"), self.desc)
        self.start_now = QCheckBox(tr("Start the queue now"))
        self.start_now.setChecked(True)
        form.addRow("", self.start_now)
        lay.addLayout(form)
        row, _b = common.buttons(("Add", self.add, True), ("Cancel", self.reject, False))
        lay.addLayout(row)
        self.r_list.toggled.connect(self.mode)
        self.r_list.setChecked(True)
        self.mode()

    def mode(self):
        self.list_box.setEnabled(self.r_list.isChecked())
        self.pat_box.setEnabled(self.r_pattern.isChecked())

    def urls(self):
        if self.r_list.isChecked():
            return util.links_from_text(self.links.toPlainText()), None
        pat = self.pattern.text().strip()
        if not pat.lower().startswith(("http://", "https://", "ftp://")):
            return None, tr("The address must start with http:// or https://")
        if "*" not in pat:
            return None, tr("Put a * in the address where the number goes")
        a, b = self.p_from.text().strip(), self.p_to.text().strip()
        if self.letters.isChecked():
            if len(a) != 1 or not a.isalpha():
                return None, tr("From must be a letter")
            if len(b) != 1 or not b.isalpha():
                return None, tr("To must be a letter")
            if a > b:
                return None, tr("From must come before To")
        else:
            if not a.isdigit():
                return None, tr("From must be a number")
            if not b.isdigit():
                return None, tr("To must be a number")
            if int(a) > int(b):
                return None, tr("From must be smaller than To")
            if int(b) - int(a) >= 10000:
                return None, tr("That's more than 10000 files")
        return util.expand_pattern(pat, a, b, self.width.value(), self.letters.isChecked()), None

    def update_preview(self):
        if not self.r_pattern.isChecked():
            return
        urls, err = self.urls()
        if err:
            self.preview.setText(err)
            return
        if not urls:
            self.preview.setText("")
            return
        t = tr("{} files\n\nFirst:  {}", len(urls), urls[0])
        if len(urls) > 1:
            t += tr("\nSecond:  {}", urls[1])
        if len(urls) > 2:
            t += tr("\nLast:  {}", urls[-1])
        self.preview.setText(t)

    def add(self):
        urls, err = self.urls()
        if err:
            common.warn(self, err)
            return
        urls = [u for u in (urls or []) if u.lower().startswith(("http://", "https://", "ftp://", "ftps://", "magnet:"))]
        if not urls:
            common.warn(self, tr("No valid http:// or https:// links"))
            return
        qid = self.queue.currentData()
        folder = self.save.text()
        group = self.app.s.new_id()
        for u in urls:
            fields = dict(queue_id=qid, description=self.desc.text().strip() or None, group=group)
            if folder:
                fields.update(dir=folder, dir_locked=True)
            it = self.m.new_item(u, **fields)
            self.m.add(it, later=True)
        if self.start_now.isChecked():
            self.m.start_queue(qid)
        self.app.win.rebuild()
        self.accept()


class DuplicateDialog(common.Dialog):
    """This address is already in the download list."""

    def __init__(self, parent, item):
        super().__init__(parent, tr("Duplicate download link"), modal=True)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(tr("This address is already in the download list:")))
        u = QLineEdit(item.url)
        u.setReadOnly(True)
        lay.addWidget(u)
        self.r1 = QRadioButton(tr("Add it with a new name (numbered)"))
        self.r2 = QRadioButton(tr("Add it and replace the old download (overwrite the file)"))
        self.r3 = QRadioButton(tr("If it is finished show it, if not resume it"))
        self.r1.setChecked(True)
        for r in (self.r1, self.r2, self.r3):
            lay.addWidget(r)
        self.remember = QCheckBox(tr("Remember my choice (Options > Downloads)"))
        lay.addWidget(self.remember)
        self.choice = None
        row, _b = common.buttons(("OK", self.ok, True), ("Cancel", self.reject, False))
        lay.addLayout(row)

    def ok(self):
        self.choice = 1 if self.r1.isChecked() else 2 if self.r2.isChecked() else 3
        self.accept()
