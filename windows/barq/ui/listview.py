"""The download list of the main window: model, the status column with its progress bar, the card look of the
3D themes, the background picture, and dragging downloads to queues or files to folders."""
import os
import time

from PySide6.QtCore import QAbstractTableModel, QMimeData, QModelIndex, QPoint, QRect, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDrag, QFont, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QStyle, QStyledItemDelegate, QStyleOptionViewItem, QTableView

from .. import util
from ..i18n import ltr, tr, tx
from ..model import DONE, ERROR, PAUSED, QUEUED, RUNNING, TORRENT, VIDEO, WAITING
from . import icons, theme

COLUMNS = [
    ("name", "File Name"), ("q", "Q"), ("size", "Size"), ("status", "Status"), ("eta", "Time left"),
    ("rate", "Transfer rate"), ("last_try", "Last Try Date"), ("date_added", "Date Added"), ("save_to", "Save To"),
    ("referer", "Referer"), ("parent", "Parent web page"), ("description", "Description"),
]
SORT_KEYS = ["added"] + [c[0] for c in COLUMNS]


def fmt_date(t):
    if not t:
        return ""
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(t))


QUICK_PHASES = {"Joining the parts…", "Checking the file", "Joining the picture and the sound", "Making the MP4 file",
                "Making the MP3 file", "Making the M4A file", "Moving the file to its folder", "Cutting the part",
                "Connecting…", "Getting the file list…", "Looking at the video… (a few seconds)"}


def phase_key(ph):
    return ph[0] if isinstance(ph, (list, tuple)) else (ph or "")


def status_text(it):
    pct = ltr(f"{it.progress * 100:.1f}%") if it.size and it.size > 0 else ""
    ph = it.phase
    key = phase_key(ph)
    if it.status == RUNNING:
        if it.kind == TORRENT and it.seeding:
            return tr("Torrent: {} peers", it.peers)
        if key == "{}/{} parts":
            return tx(ph) + (f"  {pct}" if pct else "")
        if key in QUICK_PHASES and (not it.speed or key not in ("Connecting…", "Getting the file list…")):
            return tr(key)
        return pct or tr("Downloading")
    if it.status == PAUSED:
        return tr("Paused") + (f" · {pct}" if pct and it.downloaded else "")
    if it.status in (QUEUED, WAITING):
        if key.startswith("No internet"):
            return tr("Waiting for connection…")
        return tr("Queued")
    if it.status == DONE:
        return tr("Complete")
    if it.status == ERROR:
        return tr("Error")
    return ""


class ListModel(QAbstractTableModel):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.rows = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(COLUMNS)

    def item(self, row):
        if 0 <= row < len(self.rows):
            return self.app.m.items.get(self.rows[row])
        return None

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return tr(COLUMNS[section][1])
        return None

    def flags(self, index):
        if not index.isValid():
            return Qt.ItemIsDropEnabled
        return Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsDragEnabled

    def data(self, index, role=Qt.DisplayRole):
        it = self.item(index.row())
        if it is None:
            return None
        key = COLUMNS[index.column()][0]
        if role == Qt.DisplayRole:
            t = self.text(it, key)
            return ltr(t) if key in ("size", "eta", "rate", "last_try", "date_added", "save_to", "referer", "parent") else t
        if role == Qt.DecorationRole and key == "name":
            return icons.icon(icons.file_icon_name(util.ext_of(it.file_name), it.kind))
        if role == Qt.ToolTipRole:
            if key == "status" and it.error:
                return tx(it.error)
            if key == "status" and it.phase and phase_key(it.phase) not in QUICK_PHASES:
                return tx(it.phase)
            if key == "name":
                return os.path.join(it.dir, it.file_name)
        if role == Qt.TextAlignmentRole and key in ("size", "eta", "rate", "q"):
            return int(Qt.AlignRight | Qt.AlignVCenter) if key != "q" else int(Qt.AlignCenter)
        if role == Qt.UserRole:
            return it
        return None

    def text(self, it, key):
        if key == "name":
            return it.file_name
        if key == "q":
            if it.queue_id is None or it.status == DONE:
                return ""
            q = self.app.m.queue_items(it.queue_id)
            try:
                return str(q.index(it) + 1)
            except ValueError:
                return ""
        if key == "size":
            return util.fmt_size(it.size) if it.size and it.size > 0 else ""
        if key == "status":
            return status_text(it)
        if key == "eta":
            return util.fmt_eta(it.eta) if it.status == RUNNING and it.eta and it.eta > 0 else ""
        if key == "rate":
            if it.status == RUNNING and (it.speed or it.up_speed):
                s = util.fmt_speed(it.speed)
                return s + (f" ↑{util.fmt_speed(it.up_speed)}" if it.kind == TORRENT and it.up_speed else "")
            return ""
        if key == "last_try":
            return fmt_date(it.last_try)
        if key == "date_added":
            return fmt_date(it.date_added)
        if key == "save_to":
            return os.path.join(it.dir, it.file_name)
        if key == "referer":
            return it.referer or ""
        if key == "parent":
            return it.parent_page or ""
        if key == "description":
            return it.description or ""
        return ""

    def sort_value(self, it, key):
        if key == "added":
            return it.id
        if key in ("size",):
            return it.size or 0
        if key == "status":
            return ({RUNNING: 0, QUEUED: 1, WAITING: 1, PAUSED: 2, ERROR: 3, DONE: 4}.get(it.status, 5), -it.progress)
        if key == "eta":
            return it.eta if it.eta and it.eta > 0 else 1e18
        if key == "rate":
            return it.speed
        if key == "last_try":
            return it.last_try or 0
        if key == "date_added":
            return it.date_added or 0
        if key == "q":
            return (it.queue_id is None, it.queue_id or 0, it.queue_pos)
        return (self.text(it, key) or "").lower()

    def set_rows(self, ids):
        if ids == self.rows:
            self.refresh()
            return False
        self.beginResetModel()
        self.rows = ids
        self.endResetModel()
        return True

    def refresh(self):
        if self.rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.rows) - 1, len(COLUMNS) - 1))

    def mimeTypes(self):
        return ["application/x-barq-items", "text/uri-list"]

    def mimeData(self, indexes):
        ids = sorted({self.rows[i.row()] for i in indexes if i.isValid()})
        md = QMimeData()
        md.setData("application/x-barq-items", ",".join(map(str, ids)).encode())
        urls = []
        for i in ids:
            it = self.app.m.items.get(i)
            if it and it.status == DONE:
                p = os.path.join(it.dir, it.file_name)
                if os.path.exists(p):
                    urls.append(QUrl.fromLocalFile(p))
        if urls:
            md.setUrls(urls)
        return md

    def supportedDragActions(self):
        return Qt.CopyAction | Qt.MoveAction


class Delegate(QStyledItemDelegate):
    def __init__(self, view):
        super().__init__(view)
        self.view = view

    def paint(self, p, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        c = self.view.colors
        cards = self.view.cards
        if cards:
            opt.state &= ~QStyle.State_Selected
            opt.state &= ~QStyle.State_HasFocus
            opt.backgroundBrush = Qt.NoBrush
        key = COLUMNS[index.column()][0]
        it = index.data(Qt.UserRole)
        if key == "status" and it is not None and it.size and it.size > 0 and it.status in (RUNNING, PAUSED, QUEUED, ERROR) \
                and it.downloaded > 0:
            if not cards and option.state & QStyle.State_Selected:
                p.fillRect(option.rect, QColor(c["sel"]) if not c["sel"].startswith("rgba") else QColor(80, 160, 140, 90))
            r = QRectF(option.rect.adjusted(4, 4, -4, -4))
            p.save()
            p.setRenderHint(QPainter.Antialiasing)
            bar_bg = QColor(c["bar_bg"]) if not c["bar_bg"].startswith("rgba") else QColor(255, 255, 255, 40)
            p.setPen(Qt.NoPen)
            p.setBrush(bar_bg)
            p.drawRoundedRect(r, 4, 4)
            w = r.width() * it.progress
            if w > 1:
                col = QColor(c["bar"])
                if it.status != RUNNING:
                    col.setAlpha(140)
                if it.status == ERROR:
                    col = QColor("#d64545")
                fill = QRectF(r.left(), r.top(), w, r.height())
                if self.view.layoutDirection() == Qt.RightToLeft:
                    fill.moveRight(r.right())
                p.setBrush(col)
                p.drawRoundedRect(fill, 4, 4)
            p.setPen(QColor(c["text"]) if it.progress < 0.55 else QColor(c["accent_text"]))
            f = QFont(opt.font)
            f.setPointSizeF(max(7.0, f.pointSizeF() - 0.5))
            p.setFont(f)
            p.drawText(r, Qt.AlignCenter, opt.text)
            p.restore()
            return
        if it is not None and it.status == ERROR and key == "status":
            opt.palette.setColor(opt.palette.Text, QColor("#d64545"))
        super().paint(p, opt, index)

    def sizeHint(self, option, index):
        s = super().sizeHint(option, index)
        s.setHeight(self.view.row_height)
        return s


class ListView(QTableView):
    items_dropped_on_queue = Signal(list, int)
    files_dropped = Signal(list)

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.colors = theme.colors(app.s.theme)
        self.cards = False
        self.row_height = 24
        self.background = None
        self.background_opacity = 0.3
        self.empty_text = ""
        self.setItemDelegate(Delegate(self))
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setTextElideMode(Qt.ElideMiddle)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setDefaultDropAction(Qt.CopyAction)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.verticalHeader().hide()
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        h = self.horizontalHeader()
        h.setSectionsMovable(True)
        h.setHighlightSections(False)
        h.setStretchLastSection(True)
        h.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        h.setSectionResizeMode(QHeaderView.Interactive)
        h.setSortIndicatorShown(False)
        h.setContextMenuPolicy(Qt.CustomContextMenu)

    def apply_theme(self, c, picture=None, opacity=0.3):
        self.colors = c
        self.cards = c["style"] != "flat"
        self.row_height = 34 if self.cards else 24
        self.verticalHeader().setDefaultSectionSize(self.row_height)
        self.setAlternatingRowColors(not self.cards)
        self.background = QPixmap(picture) if picture and os.path.isfile(picture) else None
        self.background_opacity = opacity
        self.viewport().update()

    def paintEvent(self, e):
        p = QPainter(self.viewport())
        if self.background is not None and not self.background.isNull():
            vr = self.viewport().rect()
            pm = self.background.scaled(vr.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            p.setOpacity(self.background_opacity)
            p.drawPixmap(vr.center() - pm.rect().center(), pm)
            p.setOpacity(1.0)
        if self.cards:
            self._paint_cards(p)
        model = self.model()
        if model is not None and model.rowCount() == 0 and self.empty_text:
            p.setPen(QColor(self.colors["sub"]))
            p.drawText(self.viewport().rect(), Qt.AlignCenter, self.empty_text)
        p.end()
        super().paintEvent(e)

    def _paint_cards(self, p):
        c = self.colors
        model = self.model()
        if model is None:
            return
        first = self.rowAt(0)
        if first < 0:
            return
        last = self.rowAt(self.viewport().height() - 1)
        last = model.rowCount() - 1 if last < 0 else last
        sel = {i.row() for i in self.selectionModel().selectedRows()} if self.selectionModel() else set()
        width = self.horizontalHeader().length() - self.horizontalHeader().offset()
        p.setRenderHint(QPainter.Antialiasing)
        style = c["style"]
        for row in range(first, last + 1):
            y = self.rowViewportPosition(row)
            r = QRectF(3, y + 3, max(width, self.viewport().width()) - 6, self.rowHeight(row) - 6)
            selected = row in sel
            if style == "glass":
                base = QColor(255, 255, 255, 46 if selected else 20)
                edge = QColor(255, 255, 255, 70)
            elif style == "neon":
                base = QColor("#1c1240") if selected else QColor("#12122a")
                edge = QColor(c["glow"] if selected else c["accent"])
                edge.setAlpha(200 if selected else 90)
            elif style == "clay":
                base = QColor(c["sel"]) if selected else QColor("#f7f2ed")
                edge = QColor("#d8cbbf")
            else:
                base = QColor(c["sel"]) if selected else QColor("#ffffff")
                edge = QColor("#b9c3d3")
            if style in ("3d", "clay"):
                shadow = QColor(0, 0, 0, 38)
                p.setPen(Qt.NoPen)
                p.setBrush(shadow)
                p.drawRoundedRect(r.translated(0, 2), 8, 8)
            p.setPen(QPen(edge, 1))
            p.setBrush(base)
            p.drawRoundedRect(r, 8, 8)

    def startDrag(self, actions):
        idx = self.selectionModel().selectedRows()
        if not idx:
            return
        md = self.model().mimeData(idx)
        drag = QDrag(self)
        drag.setMimeData(md)
        n = len(idx)
        text = tr("{} downloads selected", n) if n > 1 else self.model().item(idx[0].row()).file_name
        fm = self.fontMetrics()
        w = min(360, fm.horizontalAdvance(text) + 40)
        pm = QPixmap(w, 26)
        pm.fill(Qt.transparent)
        pp = QPainter(pm)
        pp.setRenderHint(QPainter.Antialiasing)
        pp.setBrush(QColor(self.colors["accent"]))
        pp.setPen(Qt.NoPen)
        pp.drawRoundedRect(QRectF(0, 0, w, 26), 6, 6)
        pp.setPen(QColor(self.colors["accent_text"]))
        pp.drawText(QRect(10, 0, w - 16, 26), Qt.AlignVCenter, fm.elidedText(text, Qt.ElideMiddle, w - 20))
        pp.end()
        drag.setPixmap(pm)
        drag.setHotSpot(QPoint(-8, -8))
        drag.exec(Qt.CopyAction | Qt.MoveAction, Qt.CopyAction)

    def dragEnterEvent(self, e):
        if e.source() is self:
            e.ignore()
            return
        if e.mimeData().hasUrls() or e.mimeData().hasText():
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        if e.source() is self:
            e.ignore()
            return
        e.acceptProposedAction()

    def dropEvent(self, e):
        md = e.mimeData()
        out = []
        if md.hasUrls():
            for u in md.urls():
                out.append(u.toLocalFile() if u.isLocalFile() else u.toString())
        elif md.hasText():
            out = util.links_from_text(md.text())
        if out:
            self.files_dropped.emit(out)
            e.acceptProposedAction()
