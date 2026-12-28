"""The window of one download: its progress, the parts and connections, its own speed limiter, what happens when
it completes, and for torrents the files, the people and the trackers."""
import math
import os

from PySide6.QtCore import QEvent, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QFormLayout, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QProgressBar, QPushButton, QRadioButton, QSizePolicy, QSpinBox, QTabWidget,
                               QTableWidget, QTableWidgetItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .. import util
from ..i18n import is_rtl, ltr, tr, tx
from ..model import DONE, ERROR, PAUSED, QUEUED, RUNNING, TORRENT
from . import common, theme
from .listview import QUICK_PHASES, phase_key, status_text


class SegmentsBar(QWidget):
    """Start positions and download progress by connections."""

    def __init__(self, it):
        super().__init__()
        self.it = it
        self.setMinimumHeight(18)
        self.setMaximumHeight(18)
        self.colors = {}

    def paintEvent(self, e):
        p = QPainter(self)
        c = self.colors
        r = self.rect().adjusted(0, 0, -1, -1)
        p.fillRect(r, QColor(c.get("bar_bg", "#e1e6ef")) if not c.get("bar_bg", "").startswith("rgba") else QColor(255, 255, 255, 40))
        it = self.it
        size = it.seg_size or it.size
        if size and size > 0:
            col = QColor(c.get("bar", "#2c6be0"))
            for s in list(it.segments):
                x = r.width() * s.start / size
                w = r.width() * s.downloaded / size
                if self.layoutDirection() == Qt.RightToLeft:
                    x = r.width() - x - w
                p.fillRect(QRectF(x, 0, max(w, 0.5), r.height()), col)
                p.setPen(QColor(0, 0, 0, 90))
                sx = r.width() * s.start / size
                if self.layoutDirection() == Qt.RightToLeft:
                    sx = r.width() - sx
                p.drawLine(int(sx), 0, int(sx), r.height())
        p.setPen(QColor(c.get("border", "#d5dbe4")) if not c.get("border", "").startswith("rgba") else QColor(255, 255, 255, 60))
        p.drawRect(r)


class Ring(QWidget):
    """The progress ring of the 3D looks, with the speed in the middle."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(132, 132)
        self.value = 0.0
        self.top = ""
        self.bottom = ""
        self.colors = {}

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = self.colors
        side = min(self.width(), self.height()) - 12
        r = QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)
        bg = QColor(c.get("bar_bg", "#dde3ec")) if not c.get("bar_bg", "").startswith("rgba") else QColor(255, 255, 255, 40)
        p.setPen(QPen(bg, 11, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(r, 0, 360 * 16)
        col = QColor(c.get("glow") or c.get("bar", "#2c6be0"))
        p.setPen(QPen(col, 11, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(r, 90 * 16, -int(360 * 16 * max(0.0, min(1.0, self.value))))
        p.setPen(QColor(c.get("text", "#1d2330")))
        f = QFont(self.font())
        f.setPointSizeF(f.pointSizeF() + 6)
        f.setBold(True)
        p.setFont(f)
        p.drawText(r.adjusted(0, -12, 0, -12), Qt.AlignCenter, self.top)
        f.setPointSizeF(max(7.0, f.pointSizeF() - 8))
        f.setBold(False)
        p.setFont(f)
        p.setPen(QColor(c.get("sub", "#5d6676")))
        p.drawText(r.adjusted(0, 26, 0, 26), Qt.AlignCenter, self.bottom)


class ProgressWindow(common.Dialog):
    def __init__(self, app, it):
        super().__init__(None, it.file_name)
        self.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowCloseButtonHint | Qt.WindowMinimizeButtonHint)
        self.app = app
        self.it = it
        self.hidden_to_tray = False
        c = theme.colors(app.s.theme)
        self.ring_style = c["style"] != "flat"
        lay = QVBoxLayout(self)
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs)
        # ---- status
        st = QWidget()
        sl = QVBoxLayout(st)
        top = QHBoxLayout()
        self.ring = Ring()
        self.ring.colors = c
        self.ring.setVisible(self.ring_style)
        top.addWidget(self.ring)
        grid = QFormLayout()
        self.l_url = QLabel()
        self.l_url.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.l_status = QLabel()
        self.l_status.setWordWrap(True)
        self.l_size = QLabel()
        self.l_done = QLabel()
        self.l_rate = QLabel()
        self.l_eta = QLabel()
        self.l_resume = QLabel()
        # numbers and addresses read left to right, but in Arabic they sit next to their names like the rest
        side = Qt.AlignAbsolute | (Qt.AlignRight if is_rtl() else Qt.AlignLeft) | Qt.AlignVCenter
        for lab in (self.l_url, self.l_status, self.l_size, self.l_done, self.l_rate, self.l_eta, self.l_resume):
            lab.setAlignment(side)
        grid.addRow(tr("Address"), self.l_url)
        grid.addRow(tr("Status"), self.l_status)
        grid.addRow(tr("File size"), self.l_size)
        grid.addRow(tr("Downloaded"), self.l_done)
        grid.addRow(tr("Transfer rate"), self.l_rate)
        grid.addRow(tr("Time left"), self.l_eta)
        grid.addRow(tr("Resume capability"), self.l_resume)
        top.addLayout(grid, 1)
        sl.addLayout(top)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setVisible(not self.ring_style)
        sl.addWidget(self.bar)
        self.details = QWidget()
        dl = QVBoxLayout(self.details)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.addWidget(QLabel(tr("Start positions and download progress by connections")))
        self.segbar = SegmentsBar(it)
        self.segbar.colors = c
        dl.addWidget(self.segbar)
        cr = QHBoxLayout()
        cr.addWidget(QLabel(tr("Connections")))
        self.conns = QSpinBox()
        self.conns.setRange(1, 64)
        self.conns.setValue(int(it.connections))
        self.conns.valueChanged.connect(self.set_connections)
        cr.addWidget(self.conns)
        cr.addStretch(1)
        dl.addLayout(cr)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["N.", tr("Downloaded"), tr("Info")])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setMinimumHeight(120)
        dl.addWidget(self.table)
        sl.addWidget(self.details)
        self.tabs.addTab(st, tr("Download status"))
        # ---- torrent
        if it.kind == TORRENT:
            self._torrent_tabs()
        # ---- limiter
        lw = QWidget()
        ll = QVBoxLayout(lw)
        self.lim_on = QCheckBox(tr("Use speed limiter for this download"))
        self.lim_on.setChecked(bool(it.limiter_on))
        ll.addWidget(self.lim_on)
        r = QHBoxLayout()
        r.addWidget(QLabel(tr("Maximum download speed (KB/s)")))
        self.lim_kb = QSpinBox()
        self.lim_kb.setRange(1, 1000000)
        self.lim_kb.setValue(int(it.speed_limit or app.s.limiter_kbs or 500))
        r.addWidget(self.lim_kb)
        r.addStretch(1)
        ll.addLayout(r)
        ll.addWidget(common.hint(tr("Changes apply right away, even while downloading.")))
        ll.addStretch(1)
        self.lim_on.toggled.connect(self.limiter_changed)
        self.lim_kb.valueChanged.connect(self.limiter_changed)
        self.tabs.addTab(lw, tr("Speed Limiter"))
        # ---- on completion
        cw = QWidget()
        cl = QVBoxLayout(cw)
        cl.addWidget(QLabel(tr("When this download completes:")))
        self.done_group = QButtonGroup(self)
        for value, text in ((0, "Do nothing (keep the computer on)"), (1, "Shut down the computer"), (2, "Sleep"),
                            (3, "Exit Barq Download"), (4, "Hibernate")):
            rb = QRadioButton(tr(text))
            rb.setChecked(int(it.on_complete or 0) == value)
            self.done_group.addButton(rb, value)
            cl.addWidget(rb)
        self.done_group.idToggled.connect(self.completion_changed)
        self.force = QCheckBox(tr("Force programs to close when shutting down"))
        self.force.setChecked(bool(it.force_close))
        self.force.toggled.connect(self.completion_changed)
        cl.addWidget(self.force)
        self.show_complete = QCheckBox(tr('Show the "Download complete" window'))
        self.show_complete.setChecked(bool(it.show_complete))
        self.show_complete.toggled.connect(self.completion_changed)
        cl.addWidget(self.show_complete)
        cl.addWidget(common.hint(tr("You get 30 seconds to cancel before the computer shuts down, sleeps or hibernates.")))
        cl.addStretch(1)
        self.tabs.addTab(cw, tr("Options on completion"))
        # ---- buttons
        row = QHBoxLayout()
        self.more = QPushButton()
        self.more.clicked.connect(self.toggle_details)
        row.addWidget(self.more)
        row.addStretch(1)
        self.tray_btn = QPushButton(tr("Next to the clock"))
        self.tray_btn.clicked.connect(self.to_tray)
        row.addWidget(self.tray_btn)
        self.pause = QPushButton(tr("Pause"))
        self.pause.setObjectName("primary")
        self.pause.clicked.connect(self.pause_resume)
        row.addWidget(self.pause)
        lay.addLayout(row)
        self.setMinimumWidth(560)
        self._fitting = False
        saved = list(app.s.progress_size or [])
        self._width = int(saved[0]) if len(saved) > 0 and saved[0] else 0
        self._details_h = int(saved[1]) if len(saved) > 1 and saved[1] else 0
        self.tabs.currentChanged.connect(self._tab_changed)
        self._fit_tabs()
        self.set_details(bool(app.s.progress_details))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(500)
        self.refresh()

    # ------------------------------------------------------------ torrent tabs

    def _torrent_tabs(self):
        fw = QWidget()
        fl = QVBoxLayout(fw)
        self.files = QTreeWidget()
        self.files.setHeaderLabels([tr("File Name"), tr("Size"), "%"])
        self.files.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.files.itemChanged.connect(self.file_checked)
        fl.addWidget(self.files)
        self.files_note = common.hint("")
        fl.addWidget(self.files_note)
        self.tabs.addTab(fw, tr("Files"))
        pw = QWidget()
        pl = QVBoxLayout(pw)
        self.people = QTableWidget(0, 5)
        self.people.setHorizontalHeaderLabels(["IP", tr("Program"), "%", "↓", "↑"])
        self.people.verticalHeader().hide()
        self.people.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.people.setEditTriggers(QTableWidget.NoEditTriggers)
        pl.addWidget(self.people)
        self.tabs.addTab(pw, tr("People"))
        tw = QWidget()
        tl = QVBoxLayout(tw)
        self.trackers = QTableWidget(0, 2)
        self.trackers.setHorizontalHeaderLabels([tr("Address"), tr("Status")])
        self.trackers.verticalHeader().hide()
        self.trackers.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.trackers.setEditTriggers(QTableWidget.NoEditTriggers)
        tl.addWidget(self.trackers)
        r = QHBoxLayout()
        self.tracker_edit = QLineEdit()
        self.tracker_edit.setPlaceholderText("udp://tracker.example.org:1337/announce")
        b = QPushButton(tr("Add tracker"))
        b.clicked.connect(self.add_tracker)
        r.addWidget(self.tracker_edit, 1)
        r.addWidget(b)
        tl.addLayout(r)
        self.tracker_note = common.hint("")
        tl.addWidget(self.tracker_note)
        self.tabs.addTab(tw, tr("Trackers"))
        iw = QWidget()
        il = QVBoxLayout(iw)
        form = QFormLayout()
        self.i_hash = QLabel()
        self.i_hash.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.i_up = QLabel()
        form.addRow("Hash", self.i_hash)
        form.addRow(tr("Sent to others"), self.i_up)
        il.addLayout(form)
        self.first_last = QCheckBox(tr("First and last pieces first"))
        self.first_last.setChecked(bool(self.it.first_last))
        self.first_last.toggled.connect(self.set_first_last)
        il.addWidget(self.first_last)
        r = QHBoxLayout()
        b1 = QPushButton(tr("Check the files again"))
        b1.clicked.connect(self.recheck)
        b2 = QPushButton(tr("Copy magnet link"))
        b2.clicked.connect(self.copy_magnet)
        r.addWidget(b1)
        r.addWidget(b2)
        r.addStretch(1)
        il.addLayout(r)
        self.info_note = common.hint("")
        il.addWidget(self.info_note)
        il.addStretch(1)
        self.tabs.addTab(iw, tr("Info"))
        self._files_filled = False

    def job(self):
        return self.app.m.jobs.get(self.it.id)

    def file_checked(self, item, col):
        if getattr(self, "_filling", False):
            return
        prios = []
        for i in range(self.files.topLevelItemCount()):
            prios.append(4 if self.files.topLevelItem(i).checkState(0) == Qt.Checked else 0)
        if not any(prios):
            self.files_note.setText(tr("Check at least one file"))
            return
        self.it.file_priorities = prios
        j = self.job()
        if j is not None and hasattr(j, "set_priorities"):
            j.set_priorities(prios)
        self.files_note.setText(tr("The torrent goes on with the files checked."))
        self.app.m.touch(self.it)

    def add_tracker(self):
        u = self.tracker_edit.text().strip()
        if not u.lower().startswith(("udp://", "http://", "https://")):
            self.tracker_note.setText(tr("This is not a tracker address (udp://, http:// or https://)."))
            return
        if u not in self.it.extra_trackers:
            self.it.extra_trackers.append(u)
        j = self.job()
        if j is not None and hasattr(j, "add_tracker"):
            j.add_tracker(u)
        self.tracker_edit.clear()
        self.tracker_note.setText(tr("Tracker added."))

    def set_first_last(self, on):
        self.it.first_last = bool(on)
        j = self.job()
        if j is not None and hasattr(j, "apply_first_last"):
            j.apply_first_last(bool(on))

    def recheck(self):
        j = self.job()
        if j is not None and hasattr(j, "recheck"):
            j.recheck()
            self.info_note.setText(tr("Every piece on the disk is checked again, then it goes on."))

    def copy_magnet(self):
        j = self.job()
        link = j.magnet() if j is not None and hasattr(j, "magnet") else None
        if not link and self.it.url.lower().startswith("magnet:"):
            link = self.it.url
        if not link and self.it.info_hash:
            link = f"magnet:?xt=urn:btih:{self.it.info_hash}&dn={self.it.file_name}"
        if link:
            common.copy_text(link)
            self.info_note.setText(tr("The magnet link was copied."))
        else:
            self.info_note.setText(tr("The magnet link could not be made."))

    def refresh_torrent(self):
        j = self.job()
        if j is None or not hasattr(j, "files"):
            return
        files = j.files()
        if files and not self._files_filled:
            self._filling = True
            self.files.clear()
            for path, size, done, prio in files:
                ti = QTreeWidgetItem([path, ltr(util.fmt_size(size)), ""])
                ti.setFlags(ti.flags() | Qt.ItemIsUserCheckable)
                ti.setCheckState(0, Qt.Checked if prio else Qt.Unchecked)
                self.files.addTopLevelItem(ti)
            self._files_filled = True
            self._filling = False
        if files and self.tabs.currentIndex() == 1:
            self._filling = True
            for i, (path, size, done, prio) in enumerate(files):
                ti = self.files.topLevelItem(i)
                if ti is not None:
                    ti.setText(2, f"{(done / size * 100) if size else 100:.0f}%")
            self._filling = False
        if self.tabs.currentIndex() == 2:
            peers = j.peers()
            self.people.setRowCount(len(peers))
            for r, (ip, client, prog, down, up) in enumerate(peers):
                for c, v in enumerate((ip, client, f"{prog * 100:.0f}%", ltr(util.fmt_speed(down)), ltr(util.fmt_speed(up)))):
                    self.people.setItem(r, c, QTableWidgetItem(v))
        if self.tabs.currentIndex() == 3:
            ts = j.trackers()
            self.trackers.setRowCount(len(ts))
            for r, (url, working, msg) in enumerate(ts):
                self.trackers.setItem(r, 0, QTableWidgetItem(url))
                state = "✓" if working else ("✗ " + (msg or "") if working is False else "…")
                self.trackers.setItem(r, 1, QTableWidgetItem(state))
        self.i_hash.setText(self.it.info_hash or "")
        ratio = (self.it.uploaded / self.it.size) if self.it.size and self.it.size > 0 else 0
        self.i_up.setText(ltr(f"{util.fmt_size(self.it.uploaded)} ({ratio:.2f})"))

    # ------------------------------------------------------------ the rest

    def set_connections(self, n):
        j = self.job()
        if j is not None and hasattr(j, "set_connections"):
            j.set_connections(n)
        else:
            self.app.m.set_connections(self.it, n)

    def limiter_changed(self, *_a):
        self.it.limiter_on = self.lim_on.isChecked()
        self.it.speed_limit = self.lim_kb.value()
        self.app.m.set_item_limit(self.it)

    def completion_changed(self, *_a):
        self.it.on_complete = max(0, self.done_group.checkedId())
        self.it.force_close = self.force.isChecked()
        self.it.show_complete = self.show_complete.isChecked()
        self.app.m.touch(self.it)

    # ------------------------------------------------------------ size: only as tall as what it shows

    def _fit_tabs(self):
        """The tabs take the size of the one shown (not of the biggest), so the window stays small."""
        cur = self.tabs.currentIndex()
        for i in range(self.tabs.count()):
            pol = QSizePolicy.Preferred if i == cur else QSizePolicy.Ignored
            self.tabs.widget(i).setSizePolicy(pol, pol)
        self.tabs.updateGeometry()

    def _tab_changed(self, _index):
        self._fit_tabs()
        self._ask_fit()

    def _ask_fit(self):
        # done when the change reached the window's own layout (the inner layouts tell it one after the other)
        self._want_fit = True
        QTimer.singleShot(150, self._fit_if_wanted)

    def _fit_if_wanted(self):
        self._want_fit = False
        if self.isVisible():
            self._fit_height()

    def showEvent(self, e):
        super().showEvent(e)
        self._ask_fit()  # once more when it is on the screen, with the fonts of Windows

    def event(self, e):
        r = super().event(e)
        if e.type() == QEvent.LayoutRequest and getattr(self, "_want_fit", False):
            self._want_fit = False
            self._fit_height()
        return r

    def _fit_height(self):
        """Small with the details hidden; with them, the height the user gave (the width the user gave stays)."""
        page = self.tabs.currentWidget()
        if page is not None and page.layout() is not None:
            page.layout().invalidate()
            page.layout().activate()
        self.tabs.updateGeometry()  # the window's layout keeps the old size of the tabs until told
        lay = self.layout()
        lay.invalidate()
        lay.activate()
        h = self.minimumSizeHint().height()  # (the size hint of tabs counts every tab, the smallest size only the one shown)
        if self.details.isVisible() and self.tabs.currentIndex() == 0:
            h = max(h, self._details_h)
        self._fitting = True
        try:
            self.setMinimumHeight(0)
            self.resize(max(self.minimumWidth(), self._width or self.width()), h)
        finally:
            self._fitting = False

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._fitting or not self.isVisible():
            return
        self._width = self.width()
        if self.details.isVisible() and self.tabs.currentIndex() == 0:
            self._details_h = self.height()
        self.app.s.progress_size = [self._width, self._details_h]

    def set_details(self, on):
        self.details.setVisible(on)
        self.more.setText(tr("<< Hide details") if on else tr("Show details >>"))
        self._ask_fit()

    def toggle_details(self):
        on = not self.details.isVisible()
        self.app.s.progress_details = on
        self.set_details(on)

    def to_tray(self):
        self.hidden_to_tray = True
        self.hide()
        self.app.tray_changed()

    def pause_resume(self):
        if self.it.id in self.app.m.jobs:
            self.app.m.stop(self.it)
        else:
            self.app.resume(self.it)

    def refresh(self):
        it = self.it
        pct = it.progress * 100
        self.setWindowTitle((f"{pct:.0f}% " if it.size and it.size > 0 and it.status != DONE else "") + it.file_name)
        self.l_url.setText(ltr(it.url if len(it.url) <= 90 else it.url[:60] + "…" + it.url[-28:]))
        text = status_text(it)
        key = phase_key(it.phase)
        if it.error:
            text = f"{text} – {tx(it.error)}"
        elif it.phase and it.status == RUNNING and (isinstance(it.phase, list) or len(str(it.phase)) >= 40):
            text = tx(it.phase)
        elif it.status == RUNNING and it.kind != TORRENT and (not key or (key not in QUICK_PHASES) or
                                                              (key == "Connecting…" and it.speed)):
            text = tr("Receiving data…")
        self.l_status.setText(text)
        self.l_size.setText(ltr(util.fmt_size(it.size)) if it.size and it.size > 0 else tr("Unknown size"))
        self.l_done.setText(ltr(f"{util.fmt_size(it.downloaded)}" + (f" ({pct:.2f}%)" if it.size and it.size > 0 else "")))
        running = it.id in self.app.m.jobs
        self.l_rate.setText(ltr(util.fmt_speed(it.speed)) if running else "")
        self.l_eta.setText(ltr(util.fmt_eta(it.eta)) if running and it.eta and it.eta > 0 else "")
        self.l_resume.setText(tr("Unknown") if it.resumable is None else tr("Yes") if it.resumable else tr("No"))
        self.bar.setValue(int(it.progress * 1000))
        self.ring.value = it.progress
        self.ring.top = f"{pct:.0f}%"
        self.ring.bottom = util.fmt_speed(it.speed) if running else status_text(it)
        self.ring.update()
        self.pause.setText(tr("Pause") if running else tr("Resume"))
        self.pause.setEnabled(it.status != DONE)
        self.segbar.update()
        if self.details.isVisible() and it.kind != TORRENT:
            segs = list(it.segments)
            self.table.setRowCount(len(segs))
            for r, s in enumerate(segs):
                self.table.setItem(r, 0, QTableWidgetItem(str(r + 1)))
                self.table.setItem(r, 1, QTableWidgetItem(ltr(util.fmt_size(s.downloaded))))
                state = s.state or ("Finished" if s.done else "Waiting")
                self.table.setItem(r, 2, QTableWidgetItem(tr(state) if running or s.done else ""))
        if it.kind == TORRENT:
            self.refresh_torrent()
        self.app.taskbar_for(self, it)

    def closeEvent(self, e):
        self.timer.stop()
        if self.it.id in self.app.m.jobs and not self.app.quitting:
            self.app.m.stop(self.it)
        self.app.progress_closed(self.it.id)
        super().closeEvent(e)
