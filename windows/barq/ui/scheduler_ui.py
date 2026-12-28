"""Scheduler: the queues, when they start and stop, and the files in each queue."""
import re

from PySide6.QtCore import QLocale, Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QPushButton, QRadioButton, QSpinBox, QSplitter, QTabWidget,
                               QVBoxLayout, QWidget)

from .. import i18n
from ..i18n import tr
from . import common, icons

WHEN_DONE = [(0, "Do nothing"), (1, "Shut down the computer"), (2, "Sleep"), (3, "Exit Barq Download"), (4, "Hibernate")]
LOCALES = {"en": "en_US", "ar": "ar_EG", "fr": "fr_FR", "es": "es_ES", "de": "de_DE", "pt": "pt_BR", "tr": "tr_TR", "ru": "ru_RU"}


class SchedulerDialog(common.Dialog):
    def __init__(self, app, qid=None):
        super().__init__(app.win, tr("Scheduler"))
        self.app = app
        self.m = app.m
        self.qid = None
        lay = QVBoxLayout(self)
        split = QSplitter()
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        self.queues = QListWidget()
        self.queues.currentRowChanged.connect(self.queue_selected)
        ll.addWidget(self.queues)
        r = QHBoxLayout()
        nb = QPushButton(tr("New queue"))
        nb.clicked.connect(self.new_queue)
        db = QPushButton(tr("Delete"))
        db.clicked.connect(self.delete_queue)
        r.addWidget(nb)
        r.addWidget(db)
        ll.addLayout(r)
        split.addWidget(left)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        f = QFormLayout()
        self.name = QLineEdit()
        f.addRow(tr("Queue name"), self.name)
        rl.addLayout(f)
        self.tabs = QTabWidget()
        rl.addWidget(self.tabs, 1)
        split.addWidget(right)
        split.setSizes([180, 520])
        lay.addWidget(split, 1)
        # schedule
        sw = QWidget()
        sl = QVBoxLayout(sw)
        self.start_on = QCheckBox(tr("Start the queue automatically"))
        sl.addWidget(self.start_on)
        g = QGridLayout()
        g.setContentsMargins(20, 0, 0, 0)
        g.addWidget(QLabel(tr("Start time (HH:MM)")), 0, 0)
        self.start_time = QLineEdit()
        self.start_time.setInputMask("99:99")
        self.start_time.setMaximumWidth(80)
        g.addWidget(self.start_time, 0, 1)
        self.daily = QRadioButton(tr("Daily"))
        g.addWidget(self.daily, 1, 0)
        days = QHBoxLayout()
        loc = QLocale(LOCALES.get(i18n.current(), "en_US"))
        self.day_boxes = []
        for i in range(7):
            cb = QCheckBox(loc.dayName(i + 1, QLocale.ShortFormat))
            self.day_boxes.append(cb)
            days.addWidget(cb)
        days.addStretch(1)
        g.addLayout(days, 1, 1)
        self.once = QRadioButton(tr("Once at (YYYY-MM-DD)"))
        g.addWidget(self.once, 2, 0)
        self.once_date = QLineEdit()
        self.once_date.setInputMask("9999-99-99")
        self.once_date.setMaximumWidth(120)
        g.addWidget(self.once_date, 2, 1)
        self.wake = QCheckBox(tr("Wake the computer from sleep to start it"))
        g.addWidget(self.wake, 3, 0, 1, 2)
        sl.addLayout(g)
        self.on_app_start = QCheckBox(tr("Start the queue when Barq Download starts"))
        sl.addWidget(self.on_app_start)
        r = QHBoxLayout()
        self.stop_on = QCheckBox(tr("Stop the queue at"))
        self.stop_time = QLineEdit()
        self.stop_time.setInputMask("99:99")
        self.stop_time.setMaximumWidth(80)
        r.addWidget(self.stop_on)
        r.addWidget(self.stop_time)
        r.addStretch(1)
        sl.addLayout(r)
        r = QHBoxLayout()
        r.addWidget(QLabel(tr("When the queue is done")))
        self.when_done = QComboBox()
        for v, t in WHEN_DONE:
            self.when_done.addItem(tr(t), v)
        r.addWidget(self.when_done)
        r.addStretch(1)
        sl.addLayout(r)
        sl.addWidget(common.hint(tr("For Sleep you may need to allow wake timers in the Windows power options, so the computer can wake up for the next start")))
        sl.addStretch(1)
        self.tabs.addTab(sw, tr("Schedule"))
        # files
        fw = QWidget()
        fl = QVBoxLayout(fw)
        self.files = QListWidget()
        fl.addWidget(self.files, 1)
        r = QHBoxLayout()
        up = QPushButton(tr("Move up"))
        up.clicked.connect(lambda: self.move_file(-1))
        down = QPushButton(tr("Move down"))
        down.clicked.connect(lambda: self.move_file(1))
        rem = QPushButton(tr("Delete from queue"))
        rem.clicked.connect(self.remove_file)
        r.addWidget(up)
        r.addWidget(down)
        r.addWidget(rem)
        r.addStretch(1)
        fl.addLayout(r)
        fl.addWidget(common.hint(tr('Files download in this order. Add files with right click > Move to queue, Add Batch, or "Download Later".')))
        f2 = QFormLayout()
        self.parallel = QSpinBox()
        self.parallel.setRange(1, 20)
        f2.addRow(tr("Files at the same time"), self.parallel)
        self.retries = QSpinBox()
        self.retries.setRange(0, 100)
        f2.addRow(tr("Number of retries for each file if downloading failed"), self.retries)
        self.save_dir = common.PathField("", placeholder=tr("automatic (by file type)"))
        f2.addRow(tr("Save all files of this queue to"), self.save_dir)
        self.open_done = QCheckBox(tr("Open each file when it has finished downloading"))
        f2.addRow("", self.open_done)
        fl.addLayout(f2)
        self.tabs.addTab(fw, tr("Files in the queue"))
        row = QHBoxLayout()
        self.start_btn = QPushButton(icons.icon("start_queue"), tr("Start queue"))
        self.start_btn.clicked.connect(lambda: (self.apply(), self.m.start_queue(self.qid), self.refresh_list()))
        self.stop_btn = QPushButton(icons.icon("stop_queue"), tr("Stop queue"))
        self.stop_btn.clicked.connect(lambda: (self.m.stop_queue(self.qid), self.refresh_list()))
        row.addWidget(self.start_btn)
        row.addWidget(self.stop_btn)
        row.addStretch(1)
        ab = QPushButton(tr("Apply"))
        ab.clicked.connect(self.apply)
        ok = QPushButton(tr("OK"))
        ok.setObjectName("primary")
        ok.clicked.connect(lambda: self.apply() and self.accept())
        cb = QPushButton(tr("Close"))
        cb.clicked.connect(self.reject)
        row.addWidget(ab)
        row.addWidget(ok)
        row.addWidget(cb)
        lay.addLayout(row)
        self.refresh_list(qid)
        self.resize(780, 560)

    def refresh_list(self, select=None):
        cur = select if select is not None else self.qid
        self.queues.blockSignals(True)
        self.queues.clear()
        row = 0
        for i, q in enumerate(self.m.queues):
            name = tr("Main queue") if q.id == 0 else q.name
            it = QListWidgetItem(icons.icon("resume" if q.running else "stop_queue"), tr("{} (running)", name) if q.running else name)
            it.setData(Qt.UserRole, q.id)
            self.queues.addItem(it)
            if q.id == cur:
                row = i
        self.queues.blockSignals(False)
        self.queues.setCurrentRow(row)
        self.queue_selected(row)

    def queue_selected(self, row):
        if row < 0 or row >= len(self.m.queues):
            return
        q = self.m.queues[row]
        self.qid = q.id
        self.name.setText(tr("Main queue") if q.id == 0 else q.name)
        self.name.setReadOnly(q.id == 0)
        self.start_on.setChecked(q.start_enabled)
        self.start_time.setText(q.start_time)
        self.daily.setChecked(q.daily)
        self.once.setChecked(not q.daily)
        for i, cb in enumerate(self.day_boxes):
            cb.setChecked(bool((q.days >> i) & 1))
        self.once_date.setText(q.once_date or "")
        self.wake.setChecked(q.wake)
        self.on_app_start.setChecked(q.start_on_app_start)
        self.stop_on.setChecked(q.stop_enabled)
        self.stop_time.setText(q.stop_time)
        self.when_done.setCurrentIndex(max(0, self.when_done.findData(q.when_done)))
        self.parallel.setValue(q.max_parallel)
        self.retries.setValue(q.retries)
        self.save_dir.setText(q.save_dir or "")
        self.open_done.setChecked(q.open_when_done)
        self.start_btn.setEnabled(not q.running)
        self.stop_btn.setEnabled(q.running)
        self.fill_files()

    def fill_files(self):
        self.files.clear()
        for it in self.m.queue_items(self.qid):
            li = QListWidgetItem(it.file_name)
            li.setData(Qt.UserRole, it.id)
            self.files.addItem(li)

    def move_file(self, d):
        row = self.files.currentRow()
        if row < 0 or not (0 <= row + d < self.files.count()):
            return
        it = self.files.takeItem(row)
        self.files.insertItem(row + d, it)
        self.files.setCurrentRow(row + d)
        self.m.reorder_queue(self.qid, [self.files.item(i).data(Qt.UserRole) for i in range(self.files.count())])
        self.app.win.rebuild()

    def remove_file(self):
        li = self.files.currentItem()
        if li is None:
            return
        it = self.m.items.get(li.data(Qt.UserRole))
        if it:
            self.m.remove_from_queue([it])
        self.fill_files()
        self.app.win.rebuild()

    def valid_time(self, t):
        return re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t or "") is not None

    def apply(self):
        q = self.m.queue(self.qid)
        if q is None:
            return False
        name = self.name.text().strip()
        if q.id != 0 and not name:
            common.warn(self, tr("Give the queue a name"))
            return False
        if self.start_on.isChecked() and not self.valid_time(self.start_time.text()):
            common.warn(self, tr("The start time must look like 02:30"))
            return False
        if self.stop_on.isChecked() and not self.valid_time(self.stop_time.text()):
            common.warn(self, tr("The stop time must look like 08:00"))
            return False
        if self.start_on.isChecked() and self.once.isChecked() and not re.fullmatch(r"\d{4}-\d\d-\d\d", self.once_date.text()):
            common.warn(self, tr("The date must look like 2026-12-31"))
            return False
        if q.id != 0:
            q.name = name
        q.start_enabled = self.start_on.isChecked()
        q.start_time = self.start_time.text()
        q.daily = self.daily.isChecked()
        q.days = sum(1 << i for i, cb in enumerate(self.day_boxes) if cb.isChecked())
        q.once_date = self.once_date.text() if self.once.isChecked() else ""
        q.wake = self.wake.isChecked()
        q.start_on_app_start = self.on_app_start.isChecked()
        q.stop_enabled = self.stop_on.isChecked()
        q.stop_time = self.stop_time.text()
        q.when_done = self.when_done.currentData()
        q.max_parallel = self.parallel.value()
        q.retries = self.retries.value()
        q.save_dir = self.save_dir.text()
        q.open_when_done = self.open_done.isChecked()
        self.m.save_queues()
        self.m.update_wake_timer()
        self.app.win.rebuild_sidebar()
        self.refresh_list(q.id)
        self.m.schedule()
        return True

    def new_queue(self):
        q = self.m.new_queue(tr("New queue"))
        self.refresh_list(q.id)
        self.name.setFocus()
        self.name.selectAll()

    def delete_queue(self):
        if self.qid == 0:
            common.warn(self, tr("The main download queue can't be deleted."))
            return
        q = self.m.queue(self.qid)
        if q and common.ask(self, tr("Delete the queue “{}”?\nIts files move to the main download queue.", q.name)):
            self.m.delete_queue(q.id)
            self.refresh_list(0)
            self.app.win.rebuild_sidebar()
