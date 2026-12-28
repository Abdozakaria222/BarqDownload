"""The program's own pictures, drawn in code (toolbar, file types, the lightning icon of the program)."""
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient


def _canvas(size):
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setRenderHint(QPainter.SmoothPixmapTransform, True)
    p.scale(size / 64.0, size / 64.0)
    return pm, p


def _grad(c1, c2, x1=0, y1=0, x2=0, y2=64):
    g = QLinearGradient(x1, y1, x2, y2)
    g.setColorAt(0, QColor(c1))
    g.setColorAt(1, QColor(c2))
    return QBrush(g)


def _circle(p, c1, c2, r=26, cx=32, cy=32):
    p.setPen(QPen(QColor(0, 0, 0, 40), 1.5))
    p.setBrush(_grad(c1, c2, cx, cy - r, cx, cy + r))
    p.drawEllipse(QPointF(cx, cy), r, r)
    hl = QRadialGradient(cx - r * 0.35, cy - r * 0.5, r * 0.9)
    hl.setColorAt(0, QColor(255, 255, 255, 90))
    hl.setColorAt(1, QColor(255, 255, 255, 0))
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(hl))
    p.drawEllipse(QPointF(cx, cy), r - 1, r - 1)


def _white(p, w=0):
    p.setPen(QPen(QColor("white"), w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin) if w else Qt.NoPen)
    p.setBrush(QColor("white") if not w else Qt.NoBrush)


def _plus(p, cx=32, cy=32, s=12, w=7):
    p.setPen(QPen(QColor("white"), w, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(QPointF(cx - s, cy), QPointF(cx + s, cy))
    p.drawLine(QPointF(cx, cy - s), QPointF(cx, cy + s))


def _play(p, cx=34, cy=32, s=13):
    path = QPainterPath()
    path.moveTo(cx - s * 0.7, cy - s)
    path.lineTo(cx + s, cy)
    path.lineTo(cx - s * 0.7, cy + s)
    path.closeSubpath()
    p.setPen(QPen(QColor("white"), 3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(QColor("white"))
    p.drawPath(path)


def _sheet(p, x, y, w, h, fill="#ffffff", edge="#8a96a8"):
    p.setPen(QPen(QColor(edge), 2))
    p.setBrush(QColor(fill))
    p.drawRoundedRect(QRectF(x, y, w, h), 4, 4)


def _stack(p):
    _sheet(p, 10, 8, 34, 42, "#e8edf5")
    _sheet(p, 16, 14, 34, 42, "#ffffff")
    p.setPen(QPen(QColor("#9aa5b6"), 3, Qt.SolidLine, Qt.RoundCap))
    for i, y in enumerate((24, 32, 40)):
        p.drawLine(QPointF(22, y), QPointF(44 - (i == 2) * 8, y))


def _badge(p, c1, c2, cx=46, cy=46, r=14):
    p.setPen(QPen(QColor("white"), 2.5))
    p.setBrush(_grad(c1, c2, cx, cy - r, cx, cy + r))
    p.drawEllipse(QPointF(cx, cy), r, r)


def draw(name, size=32):
    pm, p = _canvas(size)
    try:
        DRAW[name](p)
    finally:
        p.end()
    return pm


def d_add(p):
    _circle(p, "#4f8bff", "#1f56c9")
    _plus(p)


def d_batch(p):
    _stack(p)
    _badge(p, "#46c46e", "#228a45")
    p.setPen(QPen(QColor("white"), 4, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(QPointF(40, 46), QPointF(52, 46))
    p.drawLine(QPointF(46, 40), QPointF(46, 52))


def d_resume(p):
    _circle(p, "#43c86a", "#1f8a42")
    _play(p)


def d_stop(p):
    _circle(p, "#ffb43c", "#e07d0f")
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("white"))
    p.drawRoundedRect(QRectF(22, 19, 8, 26), 2, 2)
    p.drawRoundedRect(QRectF(35, 19, 8, 26), 2, 2)


def d_stop_all(p):
    _circle(p, "#ff6a5f", "#c92f25", r=22, cx=26, cy=26)
    _circle(p, "#ff6a5f", "#c92f25", r=22, cx=38, cy=38)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("white"))
    p.drawRoundedRect(QRectF(29, 29, 18, 18), 3, 3)


def _trash(p, c1="#ff6a5f", c2="#c92f25"):
    p.setPen(QPen(QColor(0, 0, 0, 50), 1.5))
    p.setBrush(_grad(c1, c2))
    body = QPainterPath()
    body.moveTo(16, 20)
    body.lineTo(48, 20)
    body.lineTo(45, 56)
    body.quadTo(44.5, 59, 41, 59)
    body.lineTo(23, 59)
    body.quadTo(19.5, 59, 19, 56)
    body.closeSubpath()
    p.drawPath(body)
    p.drawRoundedRect(QRectF(11, 12, 42, 7), 3, 3)
    p.drawRoundedRect(QRectF(26, 6, 12, 7), 2, 2)
    p.setPen(QPen(QColor(255, 255, 255, 200), 3, Qt.SolidLine, Qt.RoundCap))
    for x in (25, 32, 39):
        p.drawLine(QPointF(x, 27), QPointF(x, 52))


def d_delete(p):
    _trash(p)


def d_delete_done(p):
    _trash(p, "#9aa6b8", "#66738a")
    _badge(p, "#46c46e", "#228a45", 46, 44, 14)
    p.setPen(QPen(QColor("white"), 4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    path = QPainterPath()
    path.moveTo(39, 44)
    path.lineTo(44, 49)
    path.lineTo(53, 39)
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)


def d_options(p):
    import math
    p.setPen(QPen(QColor(0, 0, 0, 50), 1.5))
    p.setBrush(_grad("#8e9bb0", "#56627a"))
    path = QPainterPath()
    teeth = 8
    for i in range(teeth * 2):
        a = math.pi * i / teeth
        r = 28 if i % 2 == 0 else 21
        a1, a2 = a - math.pi / (teeth * 2.6), a + math.pi / (teeth * 2.6)
        pt1 = QPointF(32 + r * math.cos(a1), 32 + r * math.sin(a1))
        pt2 = QPointF(32 + r * math.cos(a2), 32 + r * math.sin(a2))
        if i == 0:
            path.moveTo(pt1)
        else:
            path.lineTo(pt1)
        path.lineTo(pt2)
    path.closeSubpath()
    hole = QPainterPath()
    hole.addEllipse(QPointF(32, 32), 9, 9)
    p.drawPath(path.subtracted(hole))


def d_scheduler(p):
    _circle(p, "#ffffff", "#dfe6f1")
    p.setPen(QPen(QColor("#2c6be0"), 4))
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(32, 32), 24, 24)
    p.setPen(QPen(QColor("#1d2330"), 4.5, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(QPointF(32, 32), QPointF(32, 17))
    p.drawLine(QPointF(32, 32), QPointF(43, 38))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#e8613c"))
    p.drawEllipse(QPointF(32, 32), 3.5, 3.5)


def d_limiter(p):
    import math
    p.setPen(Qt.NoPen)
    for i, col in enumerate(("#46c46e", "#ffc23c", "#ff6a5f")):
        path = QPainterPath()
        start = 180 - i * 60
        path.arcMoveTo(QRectF(6, 10, 52, 52), start)
        path.arcTo(QRectF(6, 10, 52, 52), start, -60)
        path.arcTo(QRectF(18, 22, 28, 28), start - 60, 60)
        path.closeSubpath()
        p.setBrush(QColor(col))
        p.drawPath(path)
    a = math.radians(135)
    p.setPen(QPen(QColor("#1d2330"), 4.5, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(QPointF(32, 36), QPointF(32 + 20 * math.cos(a), 36 - 20 * math.sin(a)))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#1d2330"))
    p.drawEllipse(QPointF(32, 36), 5, 5)


def d_grabber(p):
    _circle(p, "#3fb4ff", "#1468c4", r=24, cx=28, cy=28)
    p.setPen(QPen(QColor(255, 255, 255, 210), 2.5))
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(28, 28), 10, 23)
    p.drawLine(QPointF(5, 28), QPointF(51, 28))
    p.drawLine(QPointF(9, 16), QPointF(47, 16))
    p.drawLine(QPointF(9, 40), QPointF(47, 40))
    _badge(p, "#46c46e", "#228a45", 47, 47, 14)
    p.setPen(QPen(QColor("white"), 4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawLine(QPointF(47, 40), QPointF(47, 53))
    path = QPainterPath()
    path.moveTo(41, 48)
    path.lineTo(47, 54)
    path.lineTo(53, 48)
    p.drawPath(path)


def d_playlist(p):
    p.setPen(QPen(QColor("#56627a"), 5, Qt.SolidLine, Qt.RoundCap))
    for y in (14, 26, 38):
        p.drawLine(QPointF(8, y), QPointF(36, y))
    p.drawLine(QPointF(8, 50), QPointF(24, 50))
    _circle(p, "#ff5a5a", "#c41f1f", r=16, cx=44, cy=44)
    _play(p, 46, 44, 8)


def d_torrent(p):
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor("#d92d2d"), 13, Qt.SolidLine, Qt.FlatCap))
    path = QPainterPath()
    path.moveTo(15, 10)
    path.lineTo(15, 34)
    path.arcTo(QRectF(15, 17, 34, 34), 180, 180)
    path.lineTo(49, 10)
    p.drawPath(path)
    p.setPen(QPen(QColor("#c9d1dd"), 13, Qt.SolidLine, Qt.FlatCap))
    p.drawLine(QPointF(15, 6), QPointF(15, 15))
    p.drawLine(QPointF(49, 6), QPointF(49, 15))


def _queue_base(p):
    _sheet(p, 8, 10, 40, 10, "#e8edf5")
    _sheet(p, 8, 24, 40, 10, "#e8edf5")
    _sheet(p, 8, 38, 26, 10, "#e8edf5")


def d_start_queue(p):
    _queue_base(p)
    _circle(p, "#43c86a", "#1f8a42", r=15, cx=46, cy=46)
    _play(p, 48, 46, 7.5)


def d_stop_queue(p):
    _queue_base(p)
    _circle(p, "#ff6a5f", "#c92f25", r=15, cx=46, cy=46)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("white"))
    p.drawRoundedRect(QRectF(40, 40, 12, 12), 2, 2)


def d_app(p):
    p.setPen(Qt.NoPen)
    p.setBrush(_grad("#3d7bff", "#7b3fe4", 0, 0, 64, 64))
    p.drawRoundedRect(QRectF(2, 2, 60, 60), 14, 14)
    hl = QLinearGradient(0, 0, 0, 34)
    hl.setColorAt(0, QColor(255, 255, 255, 70))
    hl.setColorAt(1, QColor(255, 255, 255, 0))
    p.setBrush(QBrush(hl))
    p.drawRoundedRect(QRectF(3, 3, 58, 30), 13, 13)
    bolt = QPainterPath()
    for i, (x, y) in enumerate([(36, 7), (16, 36), (30, 36), (25, 57), (48, 25), (34, 25), (41, 7)]):
        if i == 0:
            bolt.moveTo(x, y)
        else:
            bolt.lineTo(x, y)
    bolt.closeSubpath()
    p.setBrush(_grad("#fff7c2", "#ffd23f", 0, 7, 0, 57))
    p.setPen(QPen(QColor(120, 60, 0, 120), 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(bolt)


# ------------------------------------------------------------ file types (list)

def _file(p, color, label=None):
    path = QPainterPath()
    path.moveTo(14, 4)
    path.lineTo(40, 4)
    path.lineTo(52, 16)
    path.lineTo(52, 60)
    path.lineTo(14, 60)
    path.closeSubpath()
    p.setPen(QPen(QColor(0, 0, 0, 60), 2))
    p.setBrush(QColor("#ffffff"))
    p.drawPath(path)
    fold = QPainterPath()
    fold.moveTo(40, 4)
    fold.lineTo(40, 16)
    fold.lineTo(52, 16)
    p.setBrush(QColor("#dfe5ee"))
    p.drawPath(fold)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawRoundedRect(QRectF(8, 30, 40, 20), 4, 4)


def ft_video(p):
    _file(p, "#e34b4b")
    _play(p, 29, 40, 6)


def ft_music(p):
    _file(p, "#9b59d0")
    p.setPen(QPen(QColor("white"), 3))
    p.drawLine(QPointF(32, 33), QPointF(32, 45))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("white"))
    p.drawEllipse(QPointF(28, 45), 4, 3.5)


def ft_image(p):
    _file(p, "#2fa86a")
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("white"))
    tri = QPainterPath()
    tri.moveTo(14, 48)
    tri.lineTo(24, 36)
    tri.lineTo(32, 44)
    tri.lineTo(36, 40)
    tri.lineTo(43, 48)
    tri.closeSubpath()
    p.drawPath(tri)
    p.drawEllipse(QPointF(38, 35), 3, 3)


def ft_archive(p):
    _file(p, "#d99a1e")
    p.setPen(QPen(QColor("white"), 3))
    for y in (34, 40, 46):
        p.drawLine(QPointF(26, y), QPointF(30, y))


def ft_program(p):
    _file(p, "#3a6fd8")
    p.setPen(QPen(QColor("white"), 2.5))
    p.setBrush(Qt.NoBrush)
    p.drawRect(QRectF(19, 34, 18, 12))
    p.drawLine(QPointF(19, 37), QPointF(37, 37))


def ft_document(p):
    _file(p, "#2c6be0")
    p.setPen(QPen(QColor("white"), 2.5, Qt.SolidLine, Qt.RoundCap))
    for y in (35, 40, 45):
        p.drawLine(QPointF(15, y), QPointF(41, y))


def ft_page(p):
    _file(p, "#1f9bb8")
    p.setPen(QPen(QColor("white"), 2))
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(28, 40), 7, 7)
    p.drawLine(QPointF(21, 40), QPointF(35, 40))


def ft_other(p):
    _file(p, "#7b8798")


def ft_torrent(p):
    _file(p, "#d92d2d")
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor("white"), 3))
    path = QPainterPath()
    path.moveTo(22, 34)
    path.lineTo(22, 40)
    path.arcTo(QRectF(22, 33, 12, 12), 180, 180)
    path.lineTo(34, 34)
    p.drawPath(path)


DRAW = {
    "add": d_add, "batch": d_batch, "resume": d_resume, "stop": d_stop, "stop_all": d_stop_all, "delete": d_delete,
    "delete_done": d_delete_done, "options": d_options, "scheduler": d_scheduler, "limiter": d_limiter,
    "grabber": d_grabber, "playlist": d_playlist, "torrent": d_torrent, "start_queue": d_start_queue,
    "stop_queue": d_stop_queue, "app": d_app,
    "ft1": ft_image, "ft2": ft_video, "ft3": ft_music, "ft4": ft_archive, "ft5": ft_document, "ft0": ft_page,
    "ft6": ft_other, "ftp": ft_program, "ftt": ft_torrent,
}


@lru_cache(maxsize=None)
def icon(name):
    ic = QIcon()
    for s in (16, 20, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(draw(name, s))
    return ic


def file_icon_name(ext, kind=None):
    from .. import util
    if kind == "torrent":
        return "ftt"
    if ext in ("exe", "msi", "msix", "apk", "apks", "xapk", "dmg", "pkg", "deb", "rpm", "bat", "cmd", "jar"):
        return "ftp"
    return "ft%d" % util.group_of(ext)
