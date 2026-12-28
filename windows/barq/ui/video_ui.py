"""Download a playlist, and Download a part of a video."""
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QPushButton, QRadioButton, QSpinBox, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout)

from .. import util, video, winsys
from ..i18n import tr
from ..model import VIDEO
from . import common


def ext_for(quality):
    return ".mp3" if quality == "mp3" else ".m4a" if quality == "m4a" else ".mp4"


class PlaylistDialog(common.Dialog):
    def __init__(self, app, url="", data=None):
        super().__init__(app.win if app.win.isVisible() else None, tr("Download a playlist"))
        self.app = app
        self.data = data or {}
        self.title = ""
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(tr("Paste the address of a playlist:")))
        r = QHBoxLayout()
        self.url = QLineEdit(url)
        self.url.setPlaceholderText("https://…/playlist?list=…")
        self.get_btn = QPushButton(tr("Get the list"))
        self.get_btn.clicked.connect(self.get_list)
        r.addWidget(self.url, 1)
        r.addWidget(self.get_btn)
        lay.addLayout(r)
        self.status = common.hint(tr("The videos of the playlist show up here."))
        lay.addWidget(self.status)
        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setHeaderLabels(["#", tr("Title"), tr("Length")])
        self.tree.header().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tree.setColumnWidth(0, 50)
        self.tree.itemChanged.connect(lambda *_a: self.count())
        lay.addWidget(self.tree, 1)
        r = QHBoxLayout()
        b1 = QPushButton(tr("Check all"))
        b1.clicked.connect(lambda: self.check_all(True))
        b2 = QPushButton(tr("Uncheck all"))
        b2.clicked.connect(lambda: self.check_all(False))
        self.oldest = QCheckBox(tr("Oldest first"))
        self.oldest.toggled.connect(self.reverse)
        r.addWidget(b1)
        r.addWidget(b2)
        r.addWidget(self.oldest)
        self.counter = common.hint("")
        r.addWidget(self.counter, 1)
        lay.addLayout(r)
        form = QFormLayout()
        self.quality = QComboBox()
        for q, label in video.QUALITIES:
            self.quality.addItem(tr(label), q)
        form.addRow(tr("Quality"), self.quality)
        self.folder = common.PathField(app.m.category_folder("video"))
        form.addRow(tr("Save To"), self.folder)
        o = QHBoxLayout()
        o.addWidget(QLabel(tr("Files at the same time")))
        self.parallel = QSpinBox()
        self.parallel.setRange(1, 8)
        self.parallel.setValue(2)
        o.addWidget(self.parallel)
        o.addSpacing(12)
        self.number = QCheckBox(tr("Number the files"))
        self.subs = QCheckBox(tr("Subtitles too"))
        self.start_now = QCheckBox(tr("Start now"))
        self.start_now.setChecked(True)
        for w in (self.number, self.subs, self.start_now):
            o.addWidget(w)
        o.addStretch(1)
        form.addRow("", o)
        lay.addLayout(form)
        row, _b = common.buttons(("Download", self.download, True), ("Cancel", self.reject, False))
        lay.addLayout(row)
        self.resize(760, 620)
        if url:
            self.get_list()

    def get_list(self):
        u = self.url.text().strip()
        if not u.lower().startswith(("http://", "https://")):
            common.warn(self, tr("Paste the playlist address (https://…/playlist?list=…)"))
            return
        self.get_btn.setEnabled(False)
        self.status.setText(tr("Getting the list of videos… (a few seconds)"))
        self.tree.clear()
        d = self.data
        s = self.app.s
        common.run_bg(lambda: video.get_playlist(s, u, d.get("cookieFile"), d.get("cookies"), d.get("referer")), self.got)

    def got(self, res, err):
        try:
            self.get_btn.setEnabled(True)
        except RuntimeError:
            return
        if err is not None:
            self.status.setText(tr("Could not get the list: {}", tr(str(err))))
            return
        title, entries = res
        self.title = title
        if not entries:
            self.status.setText(tr("No videos were found at this address."))
            return
        self.tree.blockSignals(True)
        for i, e in enumerate(entries):
            ti = QTreeWidgetItem([str(i + 1), e["title"], util.fmt_hms(e["duration"]) if e.get("duration") else ""])
            ti.setFlags(ti.flags() | Qt.ItemIsUserCheckable)
            ti.setCheckState(0, Qt.Checked)
            ti.setData(0, Qt.UserRole, e)
            ti.setTextAlignment(1, Qt.AlignLeading | Qt.AlignVCenter)
            self.tree.addTopLevelItem(ti)
        self.tree.blockSignals(False)
        self.status.setText((title + "  ·  " if title else "") + tr("{} videos", len(entries)))
        if title:
            self.folder.setText(os.path.join(self.app.m.category_folder("video"), util.sanitize(title)))
        self.count()

    def reverse(self, _on):
        items = [self.tree.takeTopLevelItem(0) for _ in range(self.tree.topLevelItemCount())]
        for ti in reversed(items):
            self.tree.addTopLevelItem(ti)

    def check_all(self, on):
        self.tree.blockSignals(True)
        for i in range(self.tree.topLevelItemCount()):
            self.tree.topLevelItem(i).setCheckState(0, Qt.Checked if on else Qt.Unchecked)
        self.tree.blockSignals(False)
        self.count()

    def checked(self):
        return [self.tree.topLevelItem(i).data(0, Qt.UserRole) for i in range(self.tree.topLevelItemCount())
                if self.tree.topLevelItem(i).checkState(0) == Qt.Checked]

    def count(self):
        self.counter.setText(tr("{} of {} videos checked", len(self.checked()), self.tree.topLevelItemCount()))

    def download(self):
        entries = self.checked()
        if not entries:
            common.warn(self, tr("Check the videos you want first"))
            return
        folder = self.folder.text()
        if not folder:
            common.warn(self, tr("Choose where to save the videos"))
            return
        q = self.quality.currentData()
        m = self.app.m
        group = self.app.s.new_id()
        start = self.start_now.isChecked()
        width = max(2, len(str(len(entries))))
        d = self.data
        for i, e in enumerate(entries):
            name = util.sanitize(e["title"])
            if self.number.isChecked():
                name = f"{str(i + 1).zfill(width)} - {name}"
            it = m.new_item(e["url"], kind=VIDEO, file_name=name + ext_for(q), dir=folder, dir_locked=True,
                            name_locked=True, category="video" if q not in ("mp3", "m4a") else "music", v_quality=q,
                            v_title=e["title"], v_subs=self.subs.isChecked(), group=group,
                            group_limit=self.parallel.value(), cookies=d.get("cookies"), cookie_file=d.get("cookieFile"),
                            referer=d.get("referer"), parent_page=self.url.text().strip())
            if start:
                m.add(it, start=True)
            else:
                m.add(it, later=True)
        if not start:
            common.info(self, tr("{} download(s) were added to the main download queue.\nStart them with Start Queue, or one by one with Resume.", len(entries)))
        self.app.win.rebuild()
        self.accept()


class PartDialog(common.Dialog):
    def __init__(self, app, url="", data=None):
        super().__init__(app.win if app.win.isVisible() else None, tr("Download a part of a video"))
        self.app = app
        self.data = data or {}
        self.info = None
        self.duration = 0
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(tr("Paste the address of the video (its page, or a link to the video or stream):")))
        r = QHBoxLayout()
        self.url = QLineEdit(url)
        self.url.setPlaceholderText("https://…")
        self.get_btn = QPushButton(tr("Get the video"))
        self.get_btn.clicked.connect(self.get_video)
        r.addWidget(self.url, 1)
        r.addWidget(self.get_btn)
        lay.addLayout(r)
        self.status = common.hint("")
        lay.addWidget(self.status)
        form = QFormLayout()
        self.quality = QComboBox()
        self.fill_qualities(None)
        form.addRow(tr("Quality:"), self.quality)
        t = QHBoxLayout()
        self.t_from = QLineEdit("00:00:00")
        self.t_to = QLineEdit("00:01:00")
        for w in (self.t_from, self.t_to):
            w.setInputMask("99:99:99")
            w.setMaximumWidth(100)
            w.textChanged.connect(self.update_length)
        t.addWidget(self.t_from)
        t.addWidget(QLabel(tr("To:")))
        t.addWidget(self.t_to)
        t.addSpacing(16)
        t.addWidget(QLabel(tr("Length:")))
        self.length = QLabel()
        t.addWidget(self.length)
        t.addStretch(1)
        form.addRow(tr("From"), t)
        lay.addLayout(form)
        lay.addWidget(QLabel(tr("Cut:")))
        self.quick = QRadioButton(tr("Quick cut (recommended)"))
        self.exact = QRadioButton(tr("Exact cut"))
        self.quick.setChecked(True)
        g = QButtonGroup(self)
        g.addButton(self.quick)
        g.addButton(self.exact)
        lay.addWidget(self.quick)
        lay.addWidget(common.hint(tr("Takes seconds and keeps the quality exactly as it is (nothing is made again). A video can only start on a whole picture, so the part may start a second or two before the time you chose.")))
        lay.addWidget(self.exact)
        lay.addWidget(common.hint(tr("Starts and ends on the very second you chose. The picture of the part is made again, so it takes longer (about as long as the part plays) and the quality may change a little.")))
        folder_row = QFormLayout()
        self.folder = common.PathField(app.m.category_folder("video"))
        folder_row.addRow(tr("Save To"), self.folder)
        lay.addLayout(folder_row)
        row = QHBoxLayout()
        self.preview_btn = QPushButton(tr("Preview the part"))
        self.preview_btn.clicked.connect(self.preview)
        row.addWidget(self.preview_btn)
        row.addStretch(1)
        self.dl_btn = QPushButton(tr("Download the part"))
        self.dl_btn.setObjectName("primary")
        self.dl_btn.clicked.connect(self.download)
        row.addWidget(self.dl_btn)
        c = QPushButton(tr("Close"))
        c.clicked.connect(self.reject)
        row.addWidget(c)
        lay.addLayout(row)
        self.update_length()
        self.setMinimumWidth(620)
        if url:
            self.get_video()

    def fill_qualities(self, info):
        self.quality.clear()
        self.quality.addItem(tr("Best quality (MP4)"), "best")
        if info:
            seen = set()
            for f in video.formats_for_panel(info):
                if f["height"] and f["height"] not in seen:
                    seen.add(f["height"])
                    self.quality.addItem(f"{f['height']}p {video.quality_label(f['height'])}", str(f["height"]))
        else:
            for q, label in video.QUALITIES[1:9]:
                self.quality.addItem(tr(label), q)
        self.quality.addItem(tr("Audio MP3"), "mp3")

    def get_video(self):
        u = self.url.text().strip()
        if not u.lower().startswith(("http://", "https://")):
            common.warn(self, tr("Paste the address of the video (https://…)."))
            return
        self.get_btn.setEnabled(False)
        self.status.setText(tr("Looking at the video… (a few seconds)"))
        d = self.data
        s = self.app.s
        common.run_bg(lambda: video.get_info(s, u, d.get("cookieFile"), d.get("cookies"), d.get("referer")), self.got)

    def got(self, info, err):
        try:
            self.get_btn.setEnabled(True)
        except RuntimeError:
            return
        if err is not None:
            self.status.setText(tr("Could not get the video: {}", tr(str(err))))
            return
        if not info:
            self.status.setText(tr("No video was found at this address."))
            return
        self.info = info
        self.duration = float(info.get("duration") or 0)
        self.fill_qualities(info)
        if self.duration:
            self.status.setText((info.get("title") or "") + "  ·  " + tr("Length of the video: {}", util.fmt_hms(self.duration)))
            if (util.parse_hms(self.t_to.text()) or 0) > self.duration:
                self.t_to.setText(util.fmt_hms(self.duration))
        else:
            self.status.setText((info.get("title") or "") + "  ·  " + tr("The length of this video is not known: type the times."))

    def times(self):
        a = util.parse_hms(self.t_from.text())
        b = util.parse_hms(self.t_to.text())
        if a is None or b is None:
            return None, None, tr("The end must come after the start.")
        if self.duration and a >= self.duration:
            return None, None, tr("The start is after the end of the video.")
        if self.duration and b > self.duration:
            b = self.duration
        if b <= a:
            return None, None, tr("The end must come after the start.")
        if b - a < 0.5:
            return None, None, tr("The part must be at least half a second long.")
        return a, b, None

    def update_length(self, *_a):
        a, b, err = self.times()
        self.length.setText(util.fmt_hms(b - a) if err is None else "")

    def preview(self):
        a, b, err = self.times()
        if err:
            common.warn(self, err)
            return
        u = self.url.text().strip()
        if not u:
            return
        self.preview_btn.setEnabled(False)
        self.status.setText(tr("Preparing the preview…"))
        d = self.data
        s = self.app.s
        common.run_bg(lambda: video.make_preview(s, u, a, min(b, a + 60), d.get("cookieFile"), d.get("cookies"), d.get("referer")),
                      self.previewed)

    def previewed(self, path, err):
        try:
            self.preview_btn.setEnabled(True)
        except RuntimeError:
            return
        if err is not None:
            self.status.setText(tr("Could not prepare the preview: {}", tr(str(err))))
            return
        self.status.setText("")
        try:
            winsys.open_file(path)
        except OSError:
            common.warn(self, tr("No program on this computer plays this kind of file."))

    def download(self):
        a, b, err = self.times()
        if err:
            common.warn(self, err)
            return
        u = self.url.text().strip()
        if not u.lower().startswith(("http://", "https://")):
            common.warn(self, tr("Paste the address of the video (https://…)."))
            return
        q = self.quality.currentData()
        title = (self.info or {}).get("title") or util.base_of(util.name_from_url(u)) or "video"
        part = f"{util.fmt_hms(a).replace(':', '.')}-{util.fmt_hms(b).replace(':', '.')}"
        name = util.sanitize(f"{title} ({part})") + ext_for(q)
        d = self.data
        m = self.app.m
        it = m.new_item(u, kind=VIDEO, file_name=name, dir=self.folder.text() or m.category_folder("video"),
                        dir_locked=True, name_locked=True, v_quality=q, v_title=title, v_start=a, v_end=b,
                        v_exact=self.exact.isChecked(), cookies=d.get("cookies"), cookie_file=d.get("cookieFile"),
                        referer=d.get("referer"), parent_page=u, category="video" if q != "mp3" else "music")
        m.add(it, start=True)
        self.app.show_progress(it)
        self.status.setText(tr("The part {} was added to the list.", part))
