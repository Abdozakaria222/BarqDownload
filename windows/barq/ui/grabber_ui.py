"""Site Grabber, and "Download all links" (the links of a page sent by the browser extension)."""
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QPushButton, QSpinBox, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .. import grabber, util
from ..i18n import tr
from . import common, icons

GROUP_NAMES = {0: "Web pages", 1: "Images", 2: "Videos", 3: "Music", 4: "Archives / programs", 5: "Documents", 6: "Other"}
SHOW = [("All types", None), ("Images", 1), ("Videos", 2), ("Music", 3), ("Archives / programs", 4), ("Documents", 5),
        ("Web pages", 0)]


class _Relay(QObject):
    file = Signal(object)
    progress = Signal(int, int, int, bool, int, int)
    done = Signal(int, bool)


class Results(QWidget):
    """The found links, with filter, check boxes, and Download checked."""

    def __init__(self, app, dialog):
        super().__init__()
        self.app = app
        self.dialog = dialog
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        top.addWidget(QLabel(tr("Show")))
        self.show_combo = QComboBox()
        for text, g in SHOW:
            self.show_combo.addItem(tr(text), g)
        self.show_combo.currentIndexChanged.connect(self.apply_filter)
        top.addWidget(self.show_combo)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(tr("Filter by name or address…"))
        self.filter.textChanged.connect(self.apply_filter)
        top.addWidget(self.filter, 1)
        lay.addLayout(top)
        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setHeaderLabels([tr("File Name"), tr("Type"), tr("Link text"), tr("Address")])
        self.tree.header().setSectionResizeMode(3, QHeaderView.Stretch)
        self.tree.setColumnWidth(0, 230)
        self.tree.setColumnWidth(2, 160)
        self.tree.itemChanged.connect(lambda *_a: self.count())
        lay.addWidget(self.tree, 1)
        r = QHBoxLayout()
        b1 = QPushButton(tr("Check all"))
        b1.clicked.connect(lambda: self.check_all(True))
        b2 = QPushButton(tr("Uncheck all"))
        b2.clicked.connect(lambda: self.check_all(False))
        r.addWidget(b1)
        r.addWidget(b2)
        self.counter = common.hint("")
        r.addWidget(self.counter, 1)
        lay.addLayout(r)
        form = QFormLayout()
        self.use_text = QCheckBox(tr("Use link texts as descriptions"))
        form.addRow("", self.use_text)
        self.save = common.PathField("", placeholder=tr("automatic (by file type)"))
        form.addRow(tr("Save all to"), self.save)
        self.queue = QComboBox()
        for q in app.m.queues:
            self.queue.addItem(tr("Main queue") if q.id == 0 else q.name, q.id)
        form.addRow(tr("Queue"), self.queue)
        self.start_now = QCheckBox(tr("Start the queue now"))
        self.start_now.setChecked(True)
        form.addRow("", self.start_now)
        lay.addLayout(form)
        self.cookies = None
        self.referer = None

    def add(self, f):
        name = f.get("name") or util.name_from_url(f["url"])
        g = f.get("group", util.group_of(util.ext_of(name)))
        ti = QTreeWidgetItem([name, tr(GROUP_NAMES.get(g, "Other")), f.get("text") or "", f["url"]])
        ti.setIcon(0, icons.icon(icons.file_icon_name(util.ext_of(name))))
        ti.setFlags(ti.flags() | Qt.ItemIsUserCheckable)
        ti.setCheckState(0, Qt.Unchecked if g == 0 else Qt.Checked)
        ti.setData(0, Qt.UserRole, f)
        self.tree.addTopLevelItem(ti)
        self.apply_filter_item(ti)
        self.count()

    def apply_filter_item(self, ti):
        f = ti.data(0, Qt.UserRole)
        g = self.show_combo.currentData()
        text = self.filter.text().lower()
        hide = (g is not None and f.get("group") != g) or (text and text not in ti.text(0).lower() and text not in f["url"].lower())
        ti.setHidden(bool(hide))

    def apply_filter(self, *_a):
        for i in range(self.tree.topLevelItemCount()):
            self.apply_filter_item(self.tree.topLevelItem(i))

    def check_all(self, on):
        self.tree.blockSignals(True)
        for i in range(self.tree.topLevelItemCount()):
            ti = self.tree.topLevelItem(i)
            if not ti.isHidden():
                ti.setCheckState(0, Qt.Checked if on else Qt.Unchecked)
        self.tree.blockSignals(False)
        self.count()

    def checked(self):
        out = []
        for i in range(self.tree.topLevelItemCount()):
            ti = self.tree.topLevelItem(i)
            if ti.checkState(0) == Qt.Checked and not ti.isHidden():
                out.append(ti.data(0, Qt.UserRole))
        return out

    def count(self):
        self.counter.setText(tr("{} file(s) checked", len(self.checked())))

    def download(self):
        files = self.checked()
        if not files:
            common.warn(self, tr("Check the files you want first"))
            return False
        m = self.app.m
        qid = self.queue.currentData()
        folder = self.save.text()
        group = self.app.s.new_id()
        for f in files:
            fields = dict(queue_id=qid, referer=f.get("page") or self.referer, parent_page=f.get("page") or self.referer,
                          cookies=self.cookies, group=group)
            if self.use_text.isChecked() and f.get("text"):
                fields["description"] = f["text"]
            if folder:
                fields.update(dir=folder, dir_locked=True)
            it = m.new_item(f["url"], **fields)
            m.add(it, later=True)
        if self.start_now.isChecked():
            m.start_queue(qid)
        self.app.win.rebuild()
        self.app.tray_message(tr("{} file(s) added to the queue", len(files)))
        return True


class GrabberDialog(common.Dialog):
    def __init__(self, app, url=""):
        super().__init__(app.win, tr("Site Grabber"))
        self.app = app
        self.g = None
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.start = QLineEdit(url)
        self.start.setPlaceholderText("https://example.com/gallery/")
        form.addRow(tr("Start page"), self.start)
        kinds = QHBoxLayout()
        self.kind = QComboBox()
        for text, val in (("All files (not web pages)", "all"), ("All images", 1), ("All videos", 2),
                          ("All music / audio", 3), ("Archives and programs", 4), ("Documents (PDF, Office)", 5),
                          ("Custom file types", "custom")):
            self.kind.addItem(tr(text), val)
        self.custom = QLineEdit()
        self.custom.setPlaceholderText(tr("jpg png mp4 (custom types)"))
        self.custom.setEnabled(False)
        self.kind.currentIndexChanged.connect(lambda _i: self.custom.setEnabled(self.kind.currentData() == "custom"))
        kinds.addWidget(self.kind)
        kinds.addWidget(self.custom, 1)
        form.addRow(tr("Get"), kinds)
        opts = QHBoxLayout()
        opts.addWidget(QLabel(tr("Levels to explore")))
        self.levels = QSpinBox()
        self.levels.setRange(1, 6)
        self.levels.setValue(2)
        opts.addWidget(self.levels)
        opts.addSpacing(12)
        opts.addWidget(QLabel(tr("Pages at the same time")))
        self.parallel = QSpinBox()
        self.parallel.setRange(1, 16)
        self.parallel.setValue(4)
        opts.addWidget(self.parallel)
        opts.addStretch(1)
        form.addRow("", opts)
        self.other = QCheckBox(tr("Other sites too"))
        self.no_parent = QCheckBox(tr("Don't go to parent folders"))
        self.no_parent.setChecked(True)
        o2 = QHBoxLayout()
        o2.addWidget(self.other)
        o2.addWidget(self.no_parent)
        o2.addStretch(1)
        form.addRow("", o2)
        lay.addLayout(form)
        lay.addWidget(common.hint(tr('Some pages make their links only in the browser (with scripts, or as plain text). For them: open the page in the browser and use right-click > "Download all links with Barq Download".')))
        r = QHBoxLayout()
        self.go_btn = QPushButton(tr("Start exploring"))
        self.go_btn.setObjectName("primary")
        self.go_btn.clicked.connect(self.explore)
        r.addWidget(self.go_btn)
        self.status = common.hint(tr('Type a start page and click "Start exploring".'))
        r.addWidget(self.status, 1)
        lay.addLayout(r)
        self.results = Results(app, self)
        lay.addWidget(self.results, 1)
        row, _b = common.buttons(("Download checked", self.download, True), ("Close", self.close, False))
        lay.addLayout(row)
        self.relay = _Relay()
        self.relay.file.connect(self.results.add)
        self.relay.progress.connect(self.progress)
        self.relay.done.connect(self.finished)
        self.resize(820, 640)

    def explore(self):
        if self.g is not None:
            self.g.stop()
            self.g = None
            self.go_btn.setText(tr("Start exploring"))
            return
        url = self.start.text().strip()
        if not url.lower().startswith(("http://", "https://")):
            common.warn(self, tr("Type the address of the start page (http:// or https://)"))
            return
        self.results.tree.clear()
        k = self.kind.currentData()
        groups, exts = (set(), None)
        if k == "all":
            groups = {1, 2, 3, 4, 5, 6}
        elif k == "custom":
            exts = [x for x in self.custom.text().replace(",", " ").split() if x]
        else:
            groups = {k}
        self.status.setText(tr("Exploring…"))
        self.go_btn.setText(tr("Stop"))
        r = self.relay
        self.g = grabber.Grabber(self.app.m.net, url, groups=groups, exts=exts, levels=self.levels.value(),
                                 parallel=self.parallel.value(), other_sites=self.other.isChecked(),
                                 no_parent=self.no_parent.isChecked(),
                                 on_progress=lambda a, b, c, d, e, left=0: r.progress.emit(a, b, c, d, e, left),
                                 on_file=lambda f: r.file.emit(f), on_done=lambda n, script: r.done.emit(n, script))
        self.g.run()

    def progress(self, explored, total, found, done, refused, left):
        if left:
            t = tr("Asking the server about the links: {} left", left)
        else:
            t = tr("{} of {} pages explored  ·  {} files found", explored, total, found)
            if done:
                t += tr("  ·  done")
            if refused:
                t += tr("  ·  {} pages refused by the site", refused)
        self.status.setText(t)

    def finished(self, n, script_page):
        self.g = None
        self.go_btn.setText(tr("Start exploring"))
        if n == 0:
            self.status.setText(tr("No links on this page.") + ("  " + tr('This page makes its links in the browser: open it there and use right-click > "Download all links with Barq Download".') if script_page else ""))

    def download(self):
        if self.results.download():
            self.close()

    def closeEvent(self, e):
        if self.g is not None:
            self.g.stop()
        super().closeEvent(e)


class LinksDialog(common.Dialog):
    """Download all links: the links of a web page, sent by the browser extension."""

    def __init__(self, app, data):
        super().__init__(None, tr("Download all links"))
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.app = app
        lay = QVBoxLayout(self)
        page = data.get("page") or ""
        if page:
            lay.addWidget(common.hint(page))
        self.results = Results(app, self)
        self.results.cookies = data.get("cookies")
        self.results.referer = page
        lay.addWidget(self.results, 1)
        seen = set()
        for l in data.get("links") or []:
            u = (l.get("url") or "").strip()
            if not u or u in seen or not u.lower().startswith(("http://", "https://", "ftp://")):
                continue
            seen.add(u)
            name = util.name_from_url(u)
            self.results.add({"url": u, "name": name, "group": util.group_of(util.ext_of_url(u)), "text": l.get("text") or "",
                              "page": page})
        row, _b = common.buttons(("Download checked", self.download, True), ("Close", self.close, False))
        lay.addLayout(row)
        self.resize(820, 560)

    def download(self):
        if self.results.download():
            self.close()
