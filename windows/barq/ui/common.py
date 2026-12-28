"""Small pieces shared by the windows of the program."""
import os

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                               QMessageBox, QPushButton, QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from ..i18n import tr
from . import icons

DARK = False


class Dialog(QDialog):
    """A window of the program: centred on its parent, no help button, can't be maximized."""

    def __init__(self, parent=None, title="", modal=False):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowIcon(icons.icon("app"))
        self.setWindowFlags((self.windowFlags() | Qt.WindowCloseButtonHint) & ~Qt.WindowContextHelpButtonHint
                            & ~Qt.WindowMaximizeButtonHint)
        self.setModal(modal)

    def showEvent(self, e):
        super().showEvent(e)
        from .. import winsys
        winsys.dark_titlebar(int(self.winId()), DARK)
        if not getattr(self, "_centred", False):
            self._centred = True
            QTimer.singleShot(0, self.centre)

    def centre(self):
        p = self.parentWidget()
        geo = p.frameGeometry() if p is not None and p.isVisible() else QGuiApplication.primaryScreen().availableGeometry()
        fg = self.frameGeometry()
        fg.moveCenter(geo.center())
        scr = QGuiApplication.screenAt(geo.center()) or QGuiApplication.primaryScreen()
        av = scr.availableGeometry()
        x = max(av.left(), min(fg.left(), av.right() - fg.width()))
        y = max(av.top(), min(fg.top(), av.bottom() - fg.height()))
        self.move(x, y)

    def present(self):
        self.show()
        self.raise_()
        self.activateWindow()


def buttons(*specs):
    """specs: (text, role, callback, primary). Returns (layout, {text: button})."""
    row = QHBoxLayout()
    row.addStretch(1)
    out = {}
    for text, cb, primary in specs:
        b = QPushButton(tr(text))
        if primary:
            b.setDefault(True)
            b.setObjectName("primary")
        b.clicked.connect(cb)
        row.addWidget(b)
        out[text] = b
    return row, out


def hint(text):
    lab = QLabel(text)
    lab.setObjectName("hint")
    lab.setWordWrap(True)
    return lab


def info(parent, text, title=None):
    box = QMessageBox(QMessageBox.Information, title or "Barq Download", text, QMessageBox.Ok, parent)
    box.button(QMessageBox.Ok).setText(tr("OK"))
    box.setWindowIcon(icons.icon("app"))
    box.exec()


def warn(parent, text, title=None):
    box = QMessageBox(QMessageBox.Warning, title or "Barq Download", text, QMessageBox.Ok, parent)
    box.button(QMessageBox.Ok).setText(tr("OK"))
    box.setWindowIcon(icons.icon("app"))
    box.exec()


def ask(parent, text, title=None, yes="Yes", no="No"):
    box = QMessageBox(QMessageBox.Question, title or "Barq Download", text, QMessageBox.Yes | QMessageBox.No, parent)
    box.button(QMessageBox.Yes).setText(tr(yes))
    box.button(QMessageBox.No).setText(tr(no))
    box.setDefaultButton(QMessageBox.Yes)
    box.setWindowIcon(icons.icon("app"))
    return box.exec() == QMessageBox.Yes


def ask_check(parent, text, check_text, title=None, yes="Yes", no="No", checked=False, check2=None):
    """A question with one or two check boxes. Returns (yes, checked, checked2)."""
    d = Dialog(parent, title or "Barq Download", modal=True)
    lay = QVBoxLayout(d)
    lab = QLabel(text)
    lab.setWordWrap(True)
    lab.setMinimumWidth(380)
    lay.addWidget(lab)
    cb = QCheckBox(tr(check_text))
    cb.setChecked(checked)
    lay.addWidget(cb)
    cb2 = None
    if check2:
        cb2 = QCheckBox(tr(check2))
        lay.addWidget(cb2)
    res = {"yes": False}
    row, _b = buttons((yes, lambda: (res.update(yes=True), d.accept()), True), (no, d.reject, False))
    lay.addLayout(row)
    d.exec()
    return res["yes"], cb.isChecked(), (cb2.isChecked() if cb2 else False)


class PathField(QWidget):
    """A text field with a folder (or file) chooser button."""

    def __init__(self, text="", folder=True, filter_="", placeholder=""):
        super().__init__()
        self.folder = folder
        self.filter = filter_
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit(text)
        if placeholder:
            self.edit.setPlaceholderText(placeholder)
        b = QToolButton()
        b.setText("…")
        b.setToolTip(tr("Browse…"))
        b.clicked.connect(self.choose)
        lay.addWidget(self.edit, 1)
        lay.addWidget(b)

    def choose(self):
        start = self.edit.text() or os.path.expanduser("~")
        if self.folder:
            d = QFileDialog.getExistingDirectory(self, tr("Choose a download folder (Save To)"), start)
            if d:
                self.edit.setText(os.path.normpath(d))
        else:
            f, _ = QFileDialog.getOpenFileName(self, tr("Browse…"), os.path.dirname(start) if os.path.isfile(start) else start, self.filter)
            if f:
                self.edit.setText(os.path.normpath(f))

    def text(self):
        return self.edit.text().strip()

    def setText(self, t):
        self.edit.setText(t)


def copy_text(text):
    QGuiApplication.clipboard().setText(text)


def clipboard_text():
    return QGuiApplication.clipboard().text() or ""


def expanding(w):
    w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    return w


from PySide6.QtCore import QObject, Signal as _Signal
import threading as _threading


class _Relay(QObject):
    done = _Signal(object, object, object)

    def __init__(self):
        super().__init__()
        self.done.connect(self.deliver, Qt.QueuedConnection)

    def deliver(self, cb, r, e):
        if cb:
            cb(r, e)


_relay = None
_keep = set()


def run_bg(fn, done=None, *args):
    """Runs fn(*args) in a thread; done(result, error) is called in the window thread."""
    global _relay
    if _relay is None:
        _relay = _Relay()
    token = object()
    _keep.add(token)

    def work():
        try:
            r, e = fn(*args), None
        except Exception as ex:  # noqa
            r, e = None, ex
        _relay.done.emit(done, r, e)
        _keep.discard(token)

    _threading.Thread(target=work, daemon=True).start()
