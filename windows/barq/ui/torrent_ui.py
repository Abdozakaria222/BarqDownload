"""Add a torrent: a magnet link or a .torrent file, with the choice of its files."""
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from .. import torrent, util
from ..i18n import ltr, tr
from ..model import TORRENT
from . import common


class AddTorrentDialog(common.Dialog):
    def __init__(self, app, source=""):
        super().__init__(app.win if app.win.isVisible() else None, tr("Add a torrent"))
        self.app = app
        self.ti = None
        self.fetching = False
        self.cancel_fetch = False
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(tr("A magnet link, or a .torrent file:")))
        r = QHBoxLayout()
        self.src = QLineEdit(source)
        self.src.setPlaceholderText("magnet:?xt=urn:btih:…  or  C:\\…\\file.torrent")
        self.src.editingFinished.connect(self.read_source)
        b = QPushButton(tr("Open .torrent file…"))
        b.clicked.connect(self.open_file)
        r.addWidget(self.src, 1)
        r.addWidget(b)
        lay.addLayout(r)
        self.note = common.hint(tr("Paste a magnet link or open a .torrent file: what it shares shows up here."))
        lay.addWidget(self.note)
        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setHeaderLabels([tr("File Name"), tr("Size")])
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.itemChanged.connect(lambda *_a: self.summary())
        lay.addWidget(self.tree, 1)
        self.sum = common.hint("")
        lay.addWidget(self.sum)
        form = QFormLayout()
        self.folder = common.PathField(app.s.main_dir)
        form.addRow(tr("Save To"), self.folder)
        lay.addLayout(form)
        row, _b = common.buttons(("Start Download", self.download, True), ("Cancel", self.reject, False))
        lay.addLayout(row)
        self.resize(700, 520)
        if source:
            self.read_source()

    def open_file(self):
        f, _ = QFileDialog.getOpenFileName(self, tr("Open .torrent file…"), os.path.expanduser("~"), "Torrent (*.torrent)")
        if f:
            self.src.setText(os.path.normpath(f))
            self.read_source()

    def read_source(self):
        text = self.src.text().strip().strip('"')
        if not text or self.fetching:
            return
        if not torrent.available():
            self.note.setText("libtorrent is missing")
            return
        if text.lower().startswith("magnet:?"):
            if not util.magnet_hash(text):
                self.note.setText(tr("This is not a magnet link or a .torrent file"))
                return
            self.note.setText(tr("Getting the list of files from the people who share it… (up to a minute and a half)"))
            self.fetching = True
            engine = self.app.m.torrents
            common.run_bg(lambda: engine.fetch_metadata(text, 90, lambda: self.cancel_fetch), self.got_meta)
            return
        try:
            _atp, ti = torrent.parse_source(text)
        except ValueError as e:
            self.note.setText(tr(str(e)) if "can't be read" not in str(e) else str(e))
            return
        self.show_files(ti)

    def got_meta(self, ti, err):
        self.fetching = False
        try:
            if err is not None:
                self.note.setText(str(err))
                return
            if ti is None:
                self.note.setText(tr("The file list did not come yet: all files will be downloaded (they show once it starts)."))
                return
            self.show_files(ti)
        except RuntimeError:
            pass

    def show_files(self, ti):
        self.ti = ti
        self.tree.blockSignals(True)
        self.tree.clear()
        for path, size in torrent.files_of(ti):
            it = QTreeWidgetItem([path, ltr(util.fmt_size(size))])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(0, Qt.Checked)
            it.setData(0, Qt.UserRole, size)
            self.tree.addTopLevelItem(it)
        self.tree.blockSignals(False)
        self.note.setText(ti.name())
        self.summary()

    def priorities(self):
        return [4 if self.tree.topLevelItem(i).checkState(0) == Qt.Checked else 0 for i in range(self.tree.topLevelItemCount())]

    def summary(self):
        if self.ti is None:
            return
        pr = self.priorities()
        size = sum(self.tree.topLevelItem(i).data(0, Qt.UserRole) for i, p in enumerate(pr) if p)
        self.sum.setText(tr("{} in {} files", ltr(util.fmt_size(size)), sum(1 for p in pr if p)))

    def download(self):
        text = self.src.text().strip().strip('"')
        if not text:
            return
        folder = self.folder.text()
        if not folder:
            common.warn(self, tr("Choose where to save it"))
            return
        m = self.app.m
        fields = dict(dir=folder, dir_locked=True, category="")
        if self.ti is not None:
            pr = self.priorities()
            if not any(pr):
                common.warn(self, tr("Check at least one file"))
                return
            hx = str(self.ti.info_hashes().v1) if hasattr(self.ti, "info_hashes") else str(self.ti.info_hash())
            path = torrent.save_torrent_file(self.ti, hx)
            fields.update(file_name=self.ti.name(), file_priorities=pr, torrent_file=path, info_hash=hx,
                          size=sum(self.tree.topLevelItem(i).data(0, Qt.UserRole) for i, p in enumerate(pr) if p))
        elif not text.lower().startswith("magnet:?"):
            common.warn(self, tr("This is not a magnet link or a .torrent file"))
            return
        url = text if text.lower().startswith("magnet:") else (f"magnet:?xt=urn:btih:{fields.get('info_hash')}" if fields.get("info_hash") else text)
        existing = next((x for x in m.items.values() if x.kind == TORRENT and x.info_hash and x.info_hash == (fields.get("info_hash") or util.magnet_hash(text))), None)
        if existing is not None:
            self.app.show_or_resume(existing)
            self.accept()
            return
        it = m.new_item(url, kind=TORRENT, **fields)
        m.add(it, start=True)
        self.app.show_progress(it)
        self.accept()

    def reject(self):
        self.cancel_fetch = True
        super().reject()
