"""The main window: menus, toolbar, the sidebar (categories and queues), the download list, the status bar."""
import os

from PySide6.QtCore import QByteArray, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMenu,
                               QSizePolicy, QSplitter, QToolBar, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .. import i18n, util
from ..i18n import ltr, tr, trc
from ..model import DONE, ERROR, PAUSED, QUEUED, RUNNING, TORRENT
from . import common, icons, theme
from .listview import COLUMNS, SORT_KEYS, ListModel, ListView

ALL, UNFINISHED, FINISHED, QUEUES = "all", "unfinished", "finished", "queues"


class Sidebar(QTreeWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setHeaderLabel(tr("Categories"))
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DropOnly)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.setIconSize(QSize(18, 18))
        self.setIndentation(14)

    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat("application/x-barq-items"):
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        it = self.itemAt(e.position().toPoint())
        d = it.data(0, Qt.UserRole) if it else None
        if d and d[0] == QUEUES and d[1] is not None and e.mimeData().hasFormat("application/x-barq-items"):
            e.acceptProposedAction()
        else:
            e.ignore()

    def dropEvent(self, e):
        it = self.itemAt(e.position().toPoint())
        d = it.data(0, Qt.UserRole) if it else None
        if not d or d[0] != QUEUES or d[1] is None:
            return
        ids = [int(x) for x in bytes(e.mimeData().data("application/x-barq-items")).decode().split(",") if x]
        items = [self.win.app.m.items[i] for i in ids if i in self.win.app.m.items]
        self.win.app.m.move_to_queue(items, d[1])
        e.acceptProposedAction()
        self.win.rebuild()


class MainWindow(QMainWindow):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.s = app.s
        self.setWindowTitle("Barq Download")
        self.setWindowIcon(icons.icon("app"))
        self.view_key = (ALL, None)
        self.filter_text = ""
        self.find_state = None
        self._build()
        self.apply_look()
        geo = self.s.window_geometry
        if geo:
            self.restoreGeometry(QByteArray.fromBase64(geo.encode()))
        else:
            self.resize(1240, 640)
        self.rebuild_sidebar()
        self.rebuild()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(500)

    # ------------------------------------------------------------ building

    def _act(self, text, cb, shortcut=None, icon=None, checkable=False, tip=None):
        a = QAction(tr(text), self)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
            a.setShortcutContext(Qt.WindowShortcut)
        if icon:
            a.setIcon(icons.icon(icon))
        if tip:
            a.setToolTip(tr(tip))
            a.setStatusTip(tr(tip))
        a.setCheckable(checkable)
        a.triggered.connect(cb)
        return a

    def _build(self):
        app = self.app
        A = self._act
        self.a_add = A("Add new download…", lambda: app.add_url_dialog(), "Ctrl+N", "add")
        self.a_batch = A("Add batch download…", lambda: app.batch_dialog(), "Ctrl+B", "batch")
        self.a_batch_clip = A("Add batch download from clipboard", lambda: app.batch_dialog(from_clipboard=True))
        self.a_grabber = A("Run site grabber…", lambda: app.grabber_dialog(), None, "grabber")
        self.a_playlist = A("Download a playlist…", lambda: app.playlist_dialog(), None, "playlist")
        self.a_part = A("Download a part of a video…", lambda: app.part_dialog())
        self.a_torrent = A("Add a torrent / magnet link…", lambda: app.torrent_dialog(), None, "torrent")
        self.a_exit = A("Exit", lambda: app.quit())
        self.a_open_dir = A("Open download folder", lambda: app.open_download_folder())

        self.a_open = A("Open", self.open_selected, "Ctrl+O")
        self.a_open_with = A("Open with…", self.open_with_selected)
        self.a_open_folder = A("Open folder", self.open_folder_selected, "Ctrl+E")
        self.a_resume = A("Download now", self.resume_selected, "Ctrl+R", "resume")
        self.a_stop = A("Stop download", self.stop_selected, "Ctrl+S", "stop")
        self.a_redownload = A("Redownload", self.redownload_selected)
        self.a_refresh = A("Refresh download address…", self.refresh_selected)
        self.a_move = A("Move / Rename…", self.move_selected, "F2")
        self.a_copy = A("Copy address", self.copy_selected, "Ctrl+C")
        self.a_check = A("Check file (SHA-256)", self.check_selected)
        self.a_props = A("Properties", self.properties_selected, "Alt+Return")
        self.a_remove = A("Remove", self.remove_selected, "Delete", "delete")
        self.a_select_all = A("Select all", lambda: self.list.selectAll(), "Ctrl+A")

        self.a_resume_all = A("Resume all", lambda: app.m.resume_all())
        self.a_stop_all = A("Stop all", lambda: app.m.stop_all(), None, "stop_all")
        self.a_delete_done = A("Delete all completed", self.delete_completed, None, "delete_done")
        self.a_find = A("Find…   Ctrl+F", self.find, "Ctrl+F")
        self.a_find_next = A("Find next   F3", self.find_next, "F3")
        self.a_lim_on = A("Turn on", lambda: app.set_limiter(True), checkable=True)
        self.a_lim_off = A("Turn off", lambda: app.set_limiter(False), checkable=True)
        g = QActionGroup(self)
        g.addAction(self.a_lim_on)
        g.addAction(self.a_lim_off)
        self.a_lim_settings = A("Settings…", lambda: app.options_dialog("limiter"))
        self.a_scheduler = A("Scheduler…", lambda: app.scheduler_dialog(), None, "scheduler")
        self.a_options = A("Options…", lambda: app.options_dialog(), None, "options")
        self.when_done = []
        g = QActionGroup(self)
        for i, t in enumerate(("Do nothing", "Shut down the computer", "Sleep", "Hibernate", "Exit Barq Download")):
            a = A(t, lambda _=False, i=i: self.set_when_done(i), checkable=True)
            g.addAction(a)
            self.when_done.append(a)

        mb = self.menuBar()
        m = mb.addMenu(tr("Tasks"))
        for a in (self.a_add, self.a_batch, self.a_batch_clip, None, self.a_grabber, self.a_playlist, self.a_part,
                  self.a_torrent, None):
            m.addAction(a) if a else m.addSeparator()
        ex = m.addMenu(tr("Export"))
        ex.addAction(A("To download list file (.ef2)…", lambda: app.export_list("ef2")))
        ex.addAction(A("To text file…", lambda: app.export_list("txt")))
        im = m.addMenu(tr("Import"))
        im.addAction(A("From download list file (.ef2)…", lambda: app.import_list("ef2")))
        im.addAction(A("From text file…", lambda: app.import_list("txt")))
        m.addSeparator()
        m.addAction(self.a_open_dir)
        m.addSeparator()
        m.addAction(self.a_exit)

        m = mb.addMenu(tr("File"))
        for a in (self.a_open, self.a_open_with, self.a_open_folder, None, self.a_resume, self.a_stop, self.a_redownload,
                  self.a_refresh, None, self.a_move, self.a_copy, self.a_check, self.a_props, None, self.a_remove, None,
                  self.a_select_all):
            m.addAction(a) if a else m.addSeparator()
        self.file_menu = m

        m = mb.addMenu(tr("Downloads"))
        for a in (self.a_resume_all, self.a_stop_all, self.a_delete_done, None, self.a_find, self.a_find_next, None):
            m.addAction(a) if a else m.addSeparator()
        lim = m.addMenu(tr("Speed Limiter"))
        lim.addAction(self.a_lim_on)
        lim.addAction(self.a_lim_off)
        lim.addSeparator()
        lim.addAction(self.a_lim_settings)
        wd = m.addMenu(tr("When all downloads finish"))
        for a in self.when_done:
            wd.addAction(a)
        m.addSeparator()
        m.addAction(self.a_scheduler)
        m.addAction(self.a_options)

        m = mb.addMenu(tr("View"))
        self.a_show_cats = A("Show categories", self.toggle_categories, checkable=True)
        self.a_show_cats.setChecked(bool(self.s.show_categories))
        m.addAction(self.a_show_cats)
        ar = m.addMenu(tr("Arrange files"))
        g = QActionGroup(self)
        self.sort_actions = {}
        for key in SORT_KEYS:
            label = "By order of addition" if key == "added" else dict(COLUMNS)[key]
            a = A(label, lambda _=False, k=key: self.sort_by(k), checkable=True)
            g.addAction(a)
            ar.addAction(a)
            self.sort_actions[key] = a
        tb = m.addMenu(tr("Toolbar"))
        g = QActionGroup(self)
        self.a_large = A("Large buttons", lambda: self.set_toolbar(True), checkable=True)
        self.a_small = A("Small buttons", lambda: self.set_toolbar(False), checkable=True)
        for a in (self.a_large, self.a_small):
            g.addAction(a)
            tb.addAction(a)
        m.addAction(A("Columns…", lambda: app.columns_dialog()))
        lm = m.addMenu(tr("Language"))
        g = QActionGroup(self)
        for code, name in i18n.LANGS:
            a = QAction(name, self, checkable=True)
            a.setChecked(code == i18n.current())
            a.triggered.connect(lambda _=False, c=code: app.set_language(c))
            g.addAction(a)
            lm.addAction(a)
        th = m.addMenu(tr("Theme"))
        g = QActionGroup(self)
        self.theme_actions = {}
        for tid, name, _c in theme.THEMES:
            a = A(name, lambda _=False, t=tid: app.set_theme(t), checkable=True)
            g.addAction(a)
            th.addAction(a)
            self.theme_actions[tid] = a
        m.addAction(A("Appearance…", lambda: app.appearance_dialog()))

        m = mb.addMenu(tr("Help"))
        m.addAction(A("Add Barq Download to my browser…", lambda: app.browser_dialog()))
        m.addAction(A("Tip of the day…", lambda: app.tip_dialog()))
        m.addSeparator()
        m.addAction(A("Check for updates", lambda: app.check_updates(manual=True)))
        m.addAction(A("Check for updates (video downloader)", lambda: app.update_video_tools()))
        m.addSeparator()
        m.addAction(A("Keyboard shortcuts", lambda: app.shortcuts_dialog(), "F1"))
        m.addAction(A("What's new", lambda: app.whats_new_dialog()))
        m.addAction(A("About", lambda: app.about_dialog()))

        # toolbar
        self.tb = QToolBar()
        self.tb.setMovable(False)
        self.tb.setContextMenuPolicy(Qt.PreventContextMenu)
        self.addToolBar(self.tb)
        T = self._tool
        T("Add URL", "add", lambda: app.add_url_dialog(), "Download a file from an address you type or paste (Ctrl+N).")
        T("Add Batch", "batch", lambda: app.batch_dialog(), "Download many links at once, or numbered files from one address (Ctrl+B).")
        T("Resume", "resume", self.resume_selected, "Continue the selected downloads from where they stopped.")
        T("Stop", "stop", self.stop_selected, "Pause the selected downloads; they can be resumed later.")
        T("Stop All", "stop_all", lambda: app.m.stop_all(), "Pause every running download.")
        T("Delete", "delete", self.remove_selected, "Remove the selected downloads from the list. The files stay on your computer.")
        T("Delete Done", "delete_done", self.delete_completed, "Remove all finished downloads from the list. The files stay on your computer.")
        self.tb.addSeparator()
        T("Options", "options", lambda: app.options_dialog(), "All the settings of the program.")
        T("Scheduler", "scheduler", lambda: app.scheduler_dialog(), "Start or stop queues at the times you choose.")
        self.t_limiter = T("Limiter: Off", "limiter", lambda: app.set_limiter(not self.s.limiter_on),
                           "Limit the download speed so the internet stays usable for other things.")
        self.tb.addSeparator()
        T("Grabber", "grabber", lambda: app.grabber_dialog(), "Collect the files of a web site: pictures, videos, archives…")
        T("Playlist", "playlist", lambda: app.playlist_dialog(), "Download all or some videos of a playlist.")
        T("Torrent", "torrent", lambda: app.torrent_dialog(), "Download a .torrent file or a magnet link.")
        self.tb.addSeparator()
        T("Start Queue", "start_queue", self.start_queue_menu, "Start the files of a queue, one after another.")
        T("Stop Queue", "stop_queue", self.stop_queue_menu, "Stop the files of a queue.")
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(tr("Filter the list…"))
        self.filter.setClearButtonEnabled(True)
        self.filter.setFixedWidth(230)
        self.filter.textChanged.connect(self.set_filter)

        # centre
        self.sidebar = Sidebar(self)
        self.sidebar.itemSelectionChanged.connect(self.sidebar_changed)
        self.sidebar.customContextMenuRequested.connect(self.sidebar_menu)
        self.model = ListModel(app)
        self.list = ListView(app)
        self.list.setModel(self.model)
        self.list.doubleClicked.connect(self.double_clicked)
        self.list.customContextMenuRequested.connect(self.item_menu)
        self.list.files_dropped.connect(app.dropped)
        self.list.horizontalHeader().customContextMenuRequested.connect(lambda _p: app.columns_dialog())
        self.list.horizontalHeader().sectionClicked.connect(self.header_clicked)
        self.list.horizontalHeader().sectionResized.connect(self.save_columns_later)
        self.list.horizontalHeader().sectionMoved.connect(self.save_columns_later)
        self.split = QSplitter()
        self.split.addWidget(self.sidebar)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(4)
        top = QHBoxLayout()
        top.setContentsMargins(2, 0, 0, 0)
        self.view_title = QLabel()
        self.view_title.setObjectName("title")
        top.addWidget(self.view_title)
        top.addStretch(1)
        top.addWidget(self.filter)
        rl.addLayout(top)
        rl.addWidget(self.list)
        self.split.addWidget(right)
        self.split.setStretchFactor(1, 1)
        self.split.setChildrenCollapsible(False)
        if self.s.splitter:
            self.split.setSizes(self.s.splitter)
        else:
            self.split.setSizes([200, 780])
        central = QWidget()
        central.setObjectName("central")
        lay = QVBoxLayout(central)
        lay.setContentsMargins(4, 4, 4, 0)
        lay.addWidget(self.split)
        self.setCentralWidget(central)
        self.st_left = QLabel()
        self.st_right = QLabel()
        self.statusBar().addWidget(self.st_left, 1)
        self.statusBar().addPermanentWidget(self.st_right)
        for seq in ("Return", "Enter"):
            QShortcut(QKeySequence(seq), self.list, self.open_or_progress, context=Qt.WidgetShortcut)
        QShortcut(QKeySequence("Ctrl+V"), self.list, lambda: app.add_url_dialog(), context=Qt.WidgetShortcut)
        self.columns_timer = QTimer(self)
        self.columns_timer.setSingleShot(True)
        self.columns_timer.timeout.connect(self.save_columns)
        self.apply_columns()
        self.update_checks()

    def _tool(self, text, icon, cb, tip):
        a = QAction(icons.icon(icon), tr(text), self)
        a.setToolTip(tr(tip))
        a.triggered.connect(cb)
        self.tb.addAction(a)
        return a

    # ------------------------------------------------------------ look

    def apply_look(self):
        c = theme.colors(self.s.theme)
        large = bool(self.s.toolbar_large)
        self.tb.setIconSize(QSize(28, 28) if large else QSize(18, 18))
        self.tb.setToolButtonStyle(Qt.ToolButtonTextUnderIcon if large else Qt.ToolButtonTextBesideIcon)
        self.list.apply_theme(c, self.s.background, self.s.picture_visibility / 100.0)
        self.setWindowOpacity(max(0.3, self.s.window_opacity / 100.0))
        self.update_checks()

    def update_checks(self):
        if hasattr(self, "theme_actions") and self.s.theme in self.theme_actions:
            self.theme_actions[self.s.theme].setChecked(True)
        if hasattr(self, "a_large"):
            (self.a_large if self.s.toolbar_large else self.a_small).setChecked(True)
        if hasattr(self, "sort_actions") and self.s.sort_column in self.sort_actions:
            self.sort_actions[self.s.sort_column].setChecked(True)
        if hasattr(self, "a_lim_on"):
            (self.a_lim_on if self.s.limiter_on else self.a_lim_off).setChecked(True)
            self.t_limiter.setText(tr("Limiter: On") if self.s.limiter_on else tr("Limiter: Off"))
        if hasattr(self, "when_done"):
            self.when_done[int(self.s.when_all_done or 0)].setChecked(True)

    def apply_columns(self):
        h = self.list.horizontalHeader()
        visible = set(self.s.columns or [])
        for i, (key, _t) in enumerate(COLUMNS):
            self.list.setColumnHidden(i, key != "name" and key not in visible)
            w = (self.s.column_widths or {}).get(key)
            default = {"name": 300, "q": 34, "size": 80, "status": 130, "eta": 80, "rate": 90}.get(key, 130)
            self.list.setColumnWidth(i, int(w) if w else default)
        order = self.s.column_order or []
        if order:
            for target, key in enumerate(order):
                idx = next((i for i, (k, _t) in enumerate(COLUMNS) if k == key), None)
                if idx is None:
                    continue
                cur = h.visualIndex(idx)
                if cur != target:
                    h.moveSection(cur, target)

    def save_columns_later(self, *_a):
        self.columns_timer.start(800)

    def save_columns(self):
        h = self.list.horizontalHeader()
        self.s.column_widths = {COLUMNS[i][0]: self.list.columnWidth(i) for i in range(len(COLUMNS)) if not self.list.isColumnHidden(i)}
        self.s.column_order = [COLUMNS[h.logicalIndex(v)][0] for v in range(len(COLUMNS))]
        self.s.save()

    # ------------------------------------------------------------ sidebar

    def rebuild_sidebar(self):
        sb = self.sidebar
        keep = self.view_key
        sb.blockSignals(True)
        sb.clear()
        m = self.app.m
        cats = m.categories

        def node(parent, text, key, icon=None):
            it = QTreeWidgetItem(parent, [text])
            it.setData(0, Qt.UserRole, key)
            if icon:
                it.setIcon(0, icons.icon(icon))
            return it

        tops = []
        for key, text, ic in ((ALL, "All Downloads", "ft6"), (UNFINISHED, "Unfinished", "stop"), (FINISHED, "Finished", "delete_done")):
            top = node(sb, trc("sidebar", text), (key, None), ic)
            tops.append(top)
            if self.s.show_categories:
                for c in cats:
                    node(top, tr(c["name"]) if c.get("builtin") else c["name"], (key, c["id"]), self._cat_icon(c))
        qtop = node(sb, tr("Queues"), (QUEUES, None), "start_queue")
        for q in m.queues:
            name = tr("Main queue") if q.id == 0 else q.name
            node(qtop, tr("{} (running)", name) if q.running else name, (QUEUES, q.id), "resume" if q.running else "stop_queue")
        sb.expandAll()
        sel = None
        it = None
        for i in range(sb.topLevelItemCount()):
            stack = [sb.topLevelItem(i)]
            while stack:
                it = stack.pop()
                if it.data(0, Qt.UserRole) == keep:
                    sel = it
                stack += [it.child(j) for j in range(it.childCount())]
        sb.setCurrentItem(sel or sb.topLevelItem(0))
        sb.blockSignals(False)
        self.view_key = sb.currentItem().data(0, Qt.UserRole)

    def _cat_icon(self, c):
        return {"compressed": "ft4", "documents": "ft5", "music": "ft3", "programs": "ftp", "video": "ft2", "images": "ft1"}.get(c["id"], "ft6")

    def sidebar_changed(self):
        it = self.sidebar.currentItem()
        if it is not None:
            self.view_key = it.data(0, Qt.UserRole)
            self.rebuild()

    def sidebar_menu(self, pos):
        it = self.sidebar.itemAt(pos)
        if it is None:
            return
        kind, val = it.data(0, Qt.UserRole)
        menu = QMenu(self)
        app = self.app
        if kind == QUEUES:
            if val is not None:
                q = app.m.queue(val)
                menu.addAction(tr("Start queue"), lambda: app.m.start_queue(val)).setEnabled(not q.running)
                menu.addAction(tr("Stop queue"), lambda: app.m.stop_queue(val)).setEnabled(q.running)
                menu.addSeparator()
                menu.addAction(tr("Edit queue / schedule…"), lambda: app.scheduler_dialog(val))
                menu.addAction(tr("New queue…"), lambda: app.new_queue())
                d = menu.addAction(tr("Delete queue"), lambda: app.delete_queue(val))
                d.setEnabled(val != 0)
            else:
                menu.addAction(tr("New queue…"), lambda: app.new_queue())
        else:
            menu.addAction(tr("Add category…"), lambda: app.category_dialog(None))
            if val is not None:
                c = app.m.category(val)
                menu.addAction(tr("Delete category"), lambda: app.delete_category(val)).setEnabled(not c.get("builtin"))
                menu.addAction(tr("Properties…"), lambda: app.category_dialog(val))
        menu.exec(self.sidebar.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------ the list

    def visible_items(self):
        m = self.app.m
        kind, val = self.view_key
        items = list(m.items.values())
        if kind == UNFINISHED:
            items = [it for it in items if it.status != DONE]
        elif kind == FINISHED:
            items = [it for it in items if it.status == DONE]
        elif kind == QUEUES:
            items = [it for it in items if it.queue_id is not None and it.status != DONE and (val is None or it.queue_id == val)]
        if kind != QUEUES and val is not None:
            items = [it for it in items if it.category == val]
        f = self.filter_text.lower()
        if f:
            items = [it for it in items if f in it.file_name.lower() or f in it.url.lower() or f in (it.description or "").lower()]
        key = self.s.sort_column or "added"
        if kind == QUEUES and val is not None and key == "added":
            items.sort(key=lambda it: it.queue_pos)
        else:
            try:
                items.sort(key=lambda it: self.model.sort_value(it, key), reverse=bool(self.s.sort_desc))
            except TypeError:
                pass
        return items

    def rebuild(self):
        sel = set(self.selected_ids())
        current = self.list.currentIndex().row()
        cur_id = self.model.rows[current] if 0 <= current < len(self.model.rows) else None
        ids = [it.id for it in self.visible_items()]
        changed = self.model.set_rows(ids)
        if changed and sel:
            sm = self.list.selectionModel()
            from PySide6.QtCore import QItemSelection, QItemSelectionModel
            selection = QItemSelection()
            for row, i in enumerate(ids):
                if i in sel:
                    selection.select(self.model.index(row, 0), self.model.index(row, len(COLUMNS) - 1))
            sm.select(selection, QItemSelectionModel.ClearAndSelect)
            if cur_id in ids:
                sm.setCurrentIndex(self.model.index(ids.index(cur_id), 0), QItemSelectionModel.NoUpdate)
        f = self.filter_text
        self.list.empty_text = tr("Nothing matches “{}”.", f) if f else tr("No downloads here.")
        cur = self.sidebar.currentItem()
        if cur is not None:
            self.view_title.setText(cur.text(0))
        self.update_status()

    def tick(self):
        self.model.refresh()
        self.update_status()

    def update_status(self):
        n, speed, total = self.app.m.counts()
        if n:
            self.st_left.setText(tr("{} downloading  ·  {}/s", n, ltr(util.fmt_size(speed))))
        else:
            self.st_left.setText(tr("Ready  ·  {} files in the list", total))
        self.st_right.setText(tr("Speed limiter: on ({} KB/s)", self.s.limiter_kbs) if self.s.limiter_on else tr("Speed limiter: off"))
        self.app.update_taskbar(self)

    def set_filter(self, text):
        self.filter_text = text.strip()
        self.rebuild()

    def header_clicked(self, section):
        key = COLUMNS[section][0]
        if self.s.sort_column == key:
            self.s.sort_desc = not self.s.sort_desc
        else:
            self.s.sort_column = key
            self.s.sort_desc = False
        self.update_checks()
        self.rebuild()

    def sort_by(self, key):
        if self.s.sort_column == key:
            self.s.sort_desc = not self.s.sort_desc
        else:
            self.s.sort_column = key
            self.s.sort_desc = False
        self.rebuild()

    def selected_ids(self):
        sm = self.list.selectionModel()
        if sm is None:
            return []
        return [self.model.rows[i.row()] for i in sm.selectedRows() if 0 <= i.row() < len(self.model.rows)]

    def selected(self):
        m = self.app.m
        return [m.items[i] for i in self.selected_ids() if i in m.items]

    def current(self):
        s = self.selected()
        return s[0] if s else None

    def double_clicked(self, index):
        it = self.model.item(index.row())
        if it is None:
            return
        if self.s.double_click == 1:
            self.app.properties_dialog(it)
        else:
            self.app.open_item(it)

    def open_or_progress(self):
        it = self.current()
        if it:
            self.app.open_item(it)

    def item_menu(self, pos):
        items = self.selected()
        if not items:
            return
        it = items[0]
        app = self.app
        menu = QMenu(self)
        done = it.status == DONE
        running = it.id in app.m.jobs
        if done:
            menu.addAction(tr("Open"), self.open_selected)
            menu.addAction(tr("Open with…"), self.open_with_selected)
            menu.addAction(tr("Open folder"), self.open_folder_selected)
            if util.group_of(util.ext_of(it.file_name)) in (2, 3):
                menu.addAction(tr("Play"), self.open_selected)
        else:
            if running:
                menu.addAction(tr("Show progress"), lambda: app.show_progress(it, force=True))
            menu.addAction(tr("Open folder"), self.open_folder_selected)
        menu.addSeparator()
        if not done:
            menu.addAction(icons.icon("resume"), tr("Resume download"), self.resume_selected).setEnabled(
                any(x.id not in app.m.jobs for x in items))
            menu.addAction(icons.icon("stop"), tr("Stop download"), self.stop_selected).setEnabled(
                any(x.id in app.m.jobs or x.status == QUEUED for x in items))
            if util.group_of(util.ext_of(it.file_name)) in (2, 3) and it.kind != TORRENT:
                menu.addAction(tr("Play while downloading"), lambda: app.play_while_downloading(it))
        menu.addAction(tr("Redownload"), self.redownload_selected)
        if it.kind != TORRENT:
            menu.addAction(tr("Refresh download address…"), self.refresh_selected)
        menu.addSeparator()
        menu.addAction(tr("Move / Rename…"), self.move_selected).setEnabled(len(items) == 1)
        menu.addAction(tr("Copy address"), self.copy_selected)
        if done and it.kind != TORRENT:
            menu.addAction(tr("Check file (SHA-256)"), self.check_selected)
        if it.kind == "video" or util.group_of(util.ext_of(it.file_name)) == 2 and it.kind != TORRENT:
            menu.addAction(tr("Download a part of it…"), lambda: app.part_dialog(it.parent_page or it.url))
        menu.addSeparator()
        qm = menu.addMenu(tr("Move to queue"))
        for q in app.m.queues:
            name = tr("Main queue") if q.id == 0 else q.name
            qm.addAction(name, lambda q=q: (app.m.move_to_queue(items, q.id), self.rebuild()))
        if any(x.queue_id is not None for x in items):
            menu.addAction(tr("Delete from queue"), lambda: (app.m.remove_from_queue(items), self.rebuild()))
        menu.addSeparator()
        menu.addAction(icons.icon("delete"), tr("Remove"), self.remove_selected)
        menu.addSeparator()
        menu.addAction(tr("Properties"), self.properties_selected)
        menu.exec(self.list.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------ commands on the selection

    def open_selected(self):
        it = self.current()
        if it:
            self.app.open_item(it)

    def open_with_selected(self):
        it = self.current()
        if it and it.status == DONE:
            self.app.open_with(it)

    def open_folder_selected(self):
        it = self.current()
        if it:
            self.app.open_folder(it)

    def resume_selected(self):
        for it in self.selected():
            if it.status != DONE:
                self.app.resume(it)

    def stop_selected(self):
        for it in self.selected():
            self.app.m.stop(it)

    def redownload_selected(self):
        self.app.redownload(self.selected())

    def refresh_selected(self):
        it = self.current()
        if it:
            self.app.refresh_address_dialog(it)

    def move_selected(self):
        it = self.current()
        if it:
            self.app.move_dialog(it)

    def copy_selected(self):
        items = self.selected()
        if items:
            common.copy_text("\n".join(it.url for it in items))

    def check_selected(self):
        it = self.current()
        if it and it.status == DONE:
            self.app.check_file(it)

    def properties_selected(self):
        it = self.current()
        if it:
            self.app.properties_dialog(it)

    def remove_selected(self):
        items = self.selected()
        if items:
            self.app.remove_items(items)

    def delete_completed(self):
        self.app.delete_completed()

    def start_queue_menu(self):
        self._queue_menu(True)

    def stop_queue_menu(self):
        self._queue_menu(False)

    def _queue_menu(self, start):
        m = self.app.m
        queues = [q for q in m.queues if q.running != start]
        kind, val = self.view_key
        if kind == QUEUES and val is not None:
            q = m.queue(val)
            if q and q.running != start:
                (m.start_queue if start else m.stop_queue)(q.id)
                return
        if len(m.queues) == 1:
            (m.start_queue if start else m.stop_queue)(0)
            return
        menu = QMenu(self)
        for q in queues:
            name = tr("Main queue") if q.id == 0 else q.name
            menu.addAction(name, lambda q=q: (m.start_queue if start else m.stop_queue)(q.id))
        if not queues:
            menu.addAction(tr("Main queue")).setEnabled(False)
        menu.exec(self.cursor().pos())

    # ------------------------------------------------------------ find

    def find(self):
        self.app.find_dialog()

    def find_next(self):
        if not self.find_state:
            self.find()
            return
        self.app.find_next(*self.find_state)

    def toggle_categories(self, on):
        self.s.show_categories = bool(on)
        self.s.save()
        self.rebuild_sidebar()

    def set_toolbar(self, large):
        self.s.toolbar_large = large
        self.s.save()
        self.apply_look()

    def set_when_done(self, i):
        self.s.when_all_done = i
        self.s.save()

    # ------------------------------------------------------------ window

    def closeEvent(self, e):
        self.s.window_geometry = bytes(self.saveGeometry().toBase64()).decode()
        self.s.splitter = self.split.sizes()
        self.s.save()
        if self.s.keep_in_tray and self.app.tray is not None and not self.app.quitting:
            e.ignore()
            self.hide()
            return
        e.accept()
        self.app.quit()
