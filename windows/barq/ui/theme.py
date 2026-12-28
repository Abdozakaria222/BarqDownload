"""The 13 looks of the program (View > Theme), as colors + a style sheet."""
from PySide6.QtGui import QColor, QPalette

# name, colors. style: flat | 3d | glass | clay | neon
THEMES = [
    ("light", "Light", dict(bg="#f3f5f9", panel="#ffffff", alt="#f7f9fc", text="#1d2330", sub="#5d6676", border="#d5dbe4",
                            accent="#2c6be0", accent_text="#ffffff", sel="#d9e6ff", sel_text="#0f1f45", header="#eceff5",
                            bar="#2c6be0", bar_bg="#e1e6ef", tool="#ffffff", dark=False, style="flat")),
    ("dark", "Dark", dict(bg="#1e2127", panel="#262a31", alt="#2a2e36", text="#e6e8ec", sub="#a3a9b5", border="#3a3f49",
                          accent="#4c8dff", accent_text="#ffffff", sel="#2f4a7a", sel_text="#ffffff", header="#2c3038",
                          bar="#4c8dff", bar_bg="#3a3f49", tool="#262a31", dark=True, style="flat")),
    ("ocean", "Ocean blue", dict(bg="#e8f2fb", panel="#f7fbff", alt="#eef6fd", text="#0e2a47", sub="#3f5e7d", border="#bcd5ec",
                                 accent="#0b72c9", accent_text="#ffffff", sel="#c6e2fb", sel_text="#08233d", header="#d9eaf8",
                                 bar="#0b84e3", bar_bg="#cfe3f5", tool="#f7fbff", dark=False, style="flat")),
    ("midnight", "Midnight purple", dict(bg="#1b1730", panel="#241f3d", alt="#2a2447", text="#ece8ff", sub="#b2a9d9", border="#3d3566",
                                         accent="#9d7bff", accent_text="#ffffff", sel="#4a3b85", sel_text="#ffffff", header="#2c2550",
                                         bar="#a586ff", bar_bg="#3d3566", tool="#241f3d", dark=True, style="flat")),
    ("forest", "Forest green", dict(bg="#eaf3ec", panel="#f8fcf8", alt="#eff7f0", text="#173220", sub="#466452", border="#c3dbc9",
                                    accent="#2f8a4b", accent_text="#ffffff", sel="#cde9d5", sel_text="#0f2a17", header="#dcece0",
                                    bar="#34a058", bar_bg="#d0e4d5", tool="#f8fcf8", dark=False, style="flat")),
    ("black", "Black", dict(bg="#000000", panel="#0b0b0b", alt="#121212", text="#f2f2f2", sub="#a0a0a0", border="#2a2a2a",
                            accent="#3d8bff", accent_text="#ffffff", sel="#1f3b66", sel_text="#ffffff", header="#101010",
                            bar="#3d8bff", bar_bg="#262626", tool="#0b0b0b", dark=True, style="flat")),
    ("sunset", "Sunset", dict(bg="#fff1e8", panel="#fffaf6", alt="#fff4ec", text="#3a1d12", sub="#7a5241", border="#f1cdb8",
                              accent="#e8613c", accent_text="#ffffff", sel="#ffd8c4", sel_text="#3a1406", header="#ffe4d4",
                              bar="#f0703f", bar_bg="#f7dccd", tool="#fffaf6", dark=False, style="flat")),
    ("teal", "Teal night", dict(bg="#0f2326", panel="#142e32", alt="#173439", text="#e2f5f4", sub="#9cc5c3", border="#24484d",
                                accent="#26c6b5", accent_text="#05201d", sel="#1f5a5a", sel_text="#ffffff", header="#183a3f",
                                bar="#2bd3c1", bar_bg="#24484d", tool="#142e32", dark=True, style="flat")),
    ("rose", "Rose", dict(bg="#fdf0f4", panel="#fffafc", alt="#fdf3f7", text="#3b1424", sub="#7c4a5e", border="#f0c9d7",
                          accent="#d63f7b", accent_text="#ffffff", sel="#f9d2e2", sel_text="#3a0c1f", header="#fae1eb",
                          bar="#e04d88", bar_bg="#f3d6e2", tool="#fffafc", dark=False, style="flat")),
    ("3d", "3D", dict(bg="#dfe5ee", panel="#eef2f8", alt="#e9eef5", text="#1b2433", sub="#556073", border="#b9c3d3",
                      accent="#2f6be3", accent_text="#ffffff", sel="#cfe0ff", sel_text="#0e1d40", header="#e3e9f2",
                      bar="#2f6be3", bar_bg="#cdd5e2", tool="#eef2f8", dark=False, style="3d")),
    ("aurora", "Aurora glass", dict(bg="#101a33", panel="rgba(255,255,255,0.07)", alt="rgba(255,255,255,0.04)", text="#eef3ff",
                                    sub="#aebbe0", border="rgba(255,255,255,0.16)", accent="#6ee7c8", accent_text="#05231c",
                                    sel="rgba(110,231,200,0.28)", sel_text="#ffffff", header="rgba(255,255,255,0.08)",
                                    bar="#6ee7c8", bar_bg="rgba(255,255,255,0.12)", tool="rgba(255,255,255,0.06)", dark=True,
                                    style="glass", grad=("#0f2a5c", "#3a1d6e", "#0b4a5a"))),
    ("clay", "Soft clay", dict(bg="#ece4dc", panel="#f4eee8", alt="#efe8e1", text="#3b302a", sub="#7b6c62", border="#d8cbbf",
                               accent="#c8775a", accent_text="#ffffff", sel="#f0d6c9", sel_text="#3b1d12", header="#ebe1d7",
                               bar="#c8775a", bar_bg="#dfd2c6", tool="#f4eee8", dark=False, style="clay")),
    ("neon", "Cyber neon", dict(bg="#0a0a14", panel="#11111f", alt="#151527", text="#e8f7ff", sub="#8fa6c4", border="#2a2a55",
                                accent="#00f0ff", accent_text="#001318", sel="#2a1a55", sel_text="#ffffff", header="#14142a",
                                bar="#ff2bd6", bar_bg="#24244a", tool="#11111f", dark=True, style="neon", glow="#ff2bd6")),
]

THEME_IDS = [t[0] for t in THEMES]


def colors(theme_id):
    for tid, _name, c in THEMES:
        if tid == theme_id:
            return c
    return THEMES[0][2]


def palette(c):
    p = QPalette()

    def q(v, fallback="#808080"):
        if v.startswith("rgba"):
            return QColor(fallback)
        return QColor(v)

    base_bg = q(c["bg"])
    panel = q(c["panel"], c["bg"]) if not c["panel"].startswith("rgba") else base_bg.lighter(130)
    p.setColor(QPalette.Window, base_bg)
    p.setColor(QPalette.WindowText, q(c["text"]))
    p.setColor(QPalette.Base, panel)
    p.setColor(QPalette.AlternateBase, panel.darker(104) if not c["dark"] else panel.lighter(108))
    p.setColor(QPalette.Text, q(c["text"]))
    p.setColor(QPalette.Button, panel)
    p.setColor(QPalette.ButtonText, q(c["text"]))
    p.setColor(QPalette.Highlight, q(c["accent"]))
    p.setColor(QPalette.HighlightedText, q(c["accent_text"]))
    p.setColor(QPalette.ToolTipBase, panel)
    p.setColor(QPalette.ToolTipText, q(c["text"]))
    p.setColor(QPalette.PlaceholderText, q(c["sub"]))
    p.setColor(QPalette.Link, q(c["accent"]))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        p.setColor(QPalette.Disabled, role, q(c["sub"]))
    return p


def arrows(color):
    """Small arrow pictures for spin boxes and drop-down lists, in the text color of the look."""
    import os
    import tempfile
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QPainter, QPainterPath, QPixmap
    d = os.path.join(tempfile.gettempdir(), "barq-ui")
    os.makedirs(d, exist_ok=True)
    out = {}
    for name, pts in (("up", [(2, 9), (6, 4), (10, 9)]), ("down", [(2, 4), (6, 9), (10, 4)])):
        path = os.path.join(d, f"{name}-{color.strip('#')}.png")
        if not os.path.exists(path):
            pm = QPixmap(12, 12)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing)
            pp = QPainterPath()
            pp.moveTo(QPointF(*pts[0]))
            for x, y in pts[1:]:
                pp.lineTo(QPointF(x, y))
            from PySide6.QtGui import QColor, QPen
            p.setPen(QPen(QColor(color), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(pp)
            p.end()
            pm.save(path)
        out[name] = path.replace("\\", "/")
    return out


def stylesheet(c, font_family="", text_size=100):
    st = c["style"]
    ar = arrows(c["sub"] if not c["sub"].startswith("rgba") else "#aebbe0")
    pt = round(9 * text_size / 100.0, 1)
    font = f'font-family: "{font_family}";' if font_family else ""
    bg = c["bg"]
    if st == "glass":
        g = c["grad"]
        bg = f"qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {g[0]}, stop:0.55 {g[1]}, stop:1 {g[2]})"
    radius = {"flat": 4, "3d": 6, "glass": 10, "clay": 14, "neon": 3}[st]
    if st == "3d":
        button = (f"background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffffff, stop:1 #d5dce8);"
                  f"border: 1px solid {c['border']}; border-bottom: 3px solid #9aa6ba; border-radius: {radius}px;")
        button_hover = "background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffffff, stop:1 #e3e9f3);"
        button_pressed = "border-bottom: 1px solid #9aa6ba; padding-top: 6px;"
    elif st == "glass":
        button = (f"background: rgba(255,255,255,0.10); border: 1px solid rgba(255,255,255,0.25); border-radius: {radius}px;")
        button_hover = "background: rgba(255,255,255,0.18);"
        button_pressed = "background: rgba(255,255,255,0.26);"
    elif st == "clay":
        button = (f"background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #fbf7f3, stop:1 #e6dbd0);"
                  f"border: 1px solid #d3c4b6; border-radius: {radius}px;")
        button_hover = "background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #fffdfb, stop:1 #ece3da);"
        button_pressed = "background: #e2d6ca;"
    elif st == "neon":
        button = (f"background: #11111f; border: 1px solid {c['accent']}; border-radius: {radius}px; color: {c['accent']};")
        button_hover = f"background: #1a1a33; border: 1px solid {c['glow']}; color: {c['glow']};"
        button_pressed = "background: #23234a;"
    else:
        button = f"background: {c['panel']}; border: 1px solid {c['border']}; border-radius: {radius}px;"
        button_hover = f"border: 1px solid {c['accent']};"
        button_pressed = f"background: {c['sel']};"
    return f"""
* {{ {font} font-size: {pt}pt; color: {c['text']}; }}
QMainWindow, QDialog, QWidget#central {{ background: {bg}; }}
QDialog {{ background: {c['bg'] if st != 'glass' else bg}; }}
QToolTip {{ background: {c['panel'] if not c['panel'].startswith('rgba') else '#1d2a4a'}; color: {c['text']}; border: 1px solid {c['border']}; padding: 4px; }}
QMenuBar {{ background: {c['tool'] if not c['tool'].startswith('rgba') else 'transparent'}; border-bottom: 1px solid {c['border']}; }}
QMenuBar::item {{ padding: 4px 10px; background: transparent; }}
QMenuBar::item:selected {{ background: {c['sel']}; color: {c['sel_text']}; border-radius: 3px; }}
QMenu {{ background: {c['panel'] if not c['panel'].startswith('rgba') else '#18264a'}; border: 1px solid {c['border']}; padding: 4px; }}
QMenu::item {{ padding: 5px 26px 5px 24px; border-radius: 3px; }}
QMenu::item:selected {{ background: {c['sel']}; color: {c['sel_text']}; }}
QMenu::item:disabled {{ color: {c['sub']}; }}
QMenu::separator {{ height: 1px; background: {c['border']}; margin: 4px 8px; }}
QToolBar {{ background: {c['tool'] if not c['tool'].startswith('rgba') else 'rgba(255,255,255,0.05)'}; border: none; border-bottom: 1px solid {c['border']}; spacing: 2px; padding: 3px; }}
QToolBar QToolButton {{ font-weight: bold; font-size: {round(pt - 0.5, 1)}pt; padding: 2px 2px; border-radius: {radius}px; border: 1px solid transparent; }}
QToolBar QToolButton:hover {{ background: {c['sel']}; border: 1px solid {c['border']}; }}
QToolBar QToolButton:pressed, QToolBar QToolButton:checked {{ background: {c['sel']}; border: 1px solid {c['accent']}; }}
QStatusBar {{ background: {c['tool'] if not c['tool'].startswith('rgba') else 'transparent'}; border-top: 1px solid {c['border']}; color: {c['sub']}; }}
QStatusBar QLabel {{ color: {c['sub']}; padding: 0 6px; }}
QTreeView, QTableView, QListView, QListWidget, QTreeWidget, QTableWidget, QPlainTextEdit, QTextEdit, QTextBrowser {{
  background: {c['panel']}; alternate-background-color: {c['alt']}; border: 1px solid {c['border']};
  selection-background-color: {c['sel']}; selection-color: {c['sel_text']}; border-radius: {min(radius, 8)}px; }}
QTreeView::item, QTableView::item {{ padding: 2px 4px; }}
QTreeView::item:selected, QTableView::item:selected, QListView::item:selected {{ background: {c['sel']}; color: {c['sel_text']}; }}
QHeaderView::section {{ background: {c['header']}; color: {c['sub']}; border: none; border-right: 1px solid {c['border']};
  border-bottom: 1px solid {c['border']}; padding: 4px 6px; font-weight: bold; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTimeEdit, QDateEdit {{ background: {c['panel'] if not c['panel'].startswith('rgba') else 'rgba(255,255,255,0.10)'};
  border: 1px solid {c['border']}; border-radius: {min(radius, 6)}px; padding: 3px 6px; min-height: 18px; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border: 1px solid {c['accent']}; }}
QSpinBox, QDoubleSpinBox {{ padding-right: 18px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-origin: border; subcontrol-position: top right; width: 16px; border: none; background: transparent; }}
QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-origin: border; subcontrol-position: bottom right; width: 16px; border: none; background: transparent; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url({ar['up']}); width: 10px; height: 10px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url({ar['down']}); width: 10px; height: 10px; }}
QComboBox {{ padding-right: 20px; }}
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: top right; width: 18px; border: none; background: transparent; }}
QComboBox::down-arrow {{ image: url({ar['down']}); width: 10px; height: 10px; }}
QComboBox QAbstractItemView {{ background: {c['panel'] if not c['panel'].startswith('rgba') else '#18264a'}; selection-background-color: {c['sel']}; selection-color: {c['sel_text']}; }}
QPushButton {{ {button} padding: 5px 14px; min-width: 64px; }}
QPushButton:hover {{ {button_hover} }}
QPushButton:pressed {{ {button_pressed} }}
QPushButton:default {{ border: 1px solid {c['accent']}; }}
QPushButton:disabled {{ color: {c['sub']}; }}
QPushButton#primary {{ background: {c['accent']}; color: {c['accent_text']}; border: 1px solid {c['accent']}; }}
QTabWidget::pane {{ border: 1px solid {c['border']}; border-radius: {min(radius, 6)}px; top: -1px; background: {c['panel'] if not c['panel'].startswith('rgba') else 'rgba(255,255,255,0.05)'}; }}
QTabBar::tab {{ background: {c['header']}; border: 1px solid {c['border']}; padding: 5px 12px; margin-right: 2px;
  border-top-left-radius: {min(radius, 6)}px; border-top-right-radius: {min(radius, 6)}px; color: {c['sub']}; }}
QTabBar::tab:selected {{ background: {c['panel'] if not c['panel'].startswith('rgba') else 'rgba(255,255,255,0.14)'}; color: {c['text']}; border-bottom-color: transparent; font-weight: bold; }}
QProgressBar {{ background: {c['bar_bg']}; border: none; border-radius: {min(radius, 6)}px; text-align: center; min-height: 14px; color: {c['text']}; }}
QProgressBar::chunk {{ background: {c['bar']}; border-radius: {min(radius, 6)}px; }}
QGroupBox {{ border: 1px solid {c['border']}; border-radius: {min(radius, 6)}px; margin-top: 10px; padding-top: 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 8px; padding: 0 4px; color: {c['sub']}; }}
QScrollBar:vertical {{ background: transparent; width: 11px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 5px; min-height: 28px; }}
QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: {c['border']}; border-radius: 5px; min-width: 28px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QSplitter::handle {{ background: {c['border']}; }}
QLabel#hint {{ color: {c['sub']}; }}
QLabel#title {{ font-size: {pt + 3}pt; font-weight: bold; }}
QLabel#error {{ color: #d64545; }}
QCheckBox, QRadioButton {{ spacing: 6px; }}
QSlider::groove:horizontal {{ height: 4px; background: {c['bar_bg']}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {c['accent']}; width: 14px; margin: -6px 0; border-radius: 7px; }}
"""
