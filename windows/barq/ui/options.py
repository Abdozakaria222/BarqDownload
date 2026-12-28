"""Options: General, File Types (browser), Save to, Downloads, Connection, Proxy / Server, Site Logins, Sounds,
Speed Limiter, Torrents."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QRadioButton, QScrollArea,
                               QSpinBox, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from .. import config, util, winsys
from ..i18n import ltr, tr
from . import common

KEYS = ["None", "Alt", "Ctrl", "Shift"]


def _page():
    w = QWidget()
    lay = QVBoxLayout(w)
    return w, lay


def _scroll(w):
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(QScrollArea.NoFrame)
    sa.setWidget(w)
    return sa


class OptionsDialog(common.Dialog):
    TABS = ["general", "types", "save", "downloads", "connection", "proxy", "logins", "sounds", "limiter", "torrents"]

    def __init__(self, app, tab=None):
        super().__init__(app.win, tr("Barq Download – Options"))
        self.app = app
        self.s = app.s
        lay = QVBoxLayout(self)
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)
        for name, build, title in (("general", self.tab_general, "General"), ("types", self.tab_types, "File Types"),
                                   ("save", self.tab_save, "Save to"), ("downloads", self.tab_downloads, "Downloads"),
                                   ("connection", self.tab_connection, "Connection"), ("proxy", self.tab_proxy, "Proxy / Server"),
                                   ("logins", self.tab_logins, "Site Logins"), ("sounds", self.tab_sounds, "Sounds"),
                                   ("limiter", self.tab_limiter, "Speed Limiter"), ("torrents", self.tab_torrents, "Torrents")):
            w = build()
            self.tabs.addTab(_scroll(w), tr(title))
        if tab in self.TABS:
            self.tabs.setCurrentIndex(self.TABS.index(tab))
        row, _b = common.buttons(("OK", self.ok, True), ("Cancel", self.reject, False), ("Apply", self.apply, False))
        lay.addLayout(row)
        self.resize(760, 620)

    # ------------------------------------------------------------ tabs

    def tab_general(self):
        s = self.s
        w, lay = _page()
        self.g_startup = QCheckBox(tr("Launch Barq Download on Windows startup"))
        self.g_startup.setChecked(bool(s.run_at_startup))
        self.g_tray = QCheckBox(tr("Keep running next to the clock when the window is closed"))
        self.g_tray.setChecked(bool(s.keep_in_tray))
        self.g_clip = QCheckBox(tr("Watch the clipboard for download links"))
        self.g_clip.setChecked(bool(s.watch_clipboard))
        self.g_clip_auto = QCheckBox(tr("Automatically start downloading links placed in the clipboard"))
        self.g_clip_auto.setChecked(bool(s.clipboard_autostart))
        self.g_clip_auto.setEnabled(self.g_clip.isChecked())
        self.g_clip.toggled.connect(self.g_clip_auto.setEnabled)
        self.g_gpu = QCheckBox(tr("Draw the windows with the graphics card (uses more memory; after a restart)"))
        self.g_gpu.setChecked(bool(s.gpu_drawing))
        self.g_tips = QCheckBox(tr('Show "Tip of the day" at startup'))
        self.g_tips.setChecked(bool(s.show_tips))
        for cb in (self.g_startup, self.g_tray, self.g_clip, self.g_clip_auto, self.g_gpu, self.g_tips):
            lay.addWidget(cb)
        r = QHBoxLayout()
        r.addWidget(QLabel(tr("On double click on a download")))
        self.g_dbl = QComboBox()
        self.g_dbl.addItem(tr("Open the file / progress window"), 0)
        self.g_dbl.addItem(tr("Show properties"), 1)
        self.g_dbl.setCurrentIndex(int(s.double_click or 0))
        r.addWidget(self.g_dbl)
        r.addStretch(1)
        lay.addLayout(r)
        lay.addStretch(1)
        return w

    def tab_types(self):
        s = self.s
        w, lay = _page()
        gb = QGroupBox(tr("Browser integration"))
        gl = QVBoxLayout(gb)
        gl.addWidget(common.hint(tr('Chrome and Edge: load the "extension" folder in chrome://extensions (Developer mode > Load unpacked). Downloads, videos and the links of pages then come to Barq Download.')))
        b = QPushButton(tr("Add Barq Download to my browser…"))
        b.clicked.connect(self.app.browser_dialog)
        r = QHBoxLayout()
        r.addWidget(b)
        r.addStretch(1)
        gl.addLayout(r)
        g = QGridLayout()
        g.addWidget(QLabel(tr("Hold this key to let the browser download by itself")), 0, 0)
        self.t_key_browser = QComboBox()
        self.t_key_force = QComboBox()
        for k in KEYS:
            self.t_key_browser.addItem(tr(k) if k == "None" else k, k)
            self.t_key_force.addItem(tr(k) if k == "None" else k, k)
        self.t_key_browser.setCurrentIndex(max(0, KEYS.index(s.key_browser) if s.key_browser in KEYS else 0))
        self.t_key_force.setCurrentIndex(max(0, KEYS.index(s.key_force) if s.key_force in KEYS else 0))
        g.addWidget(self.t_key_browser, 0, 1)
        g.addWidget(QLabel(tr("Hold this key to force Barq Download to take a link")), 1, 0)
        g.addWidget(self.t_key_force, 1, 1)
        g.addWidget(QLabel(tr("Browser extension port")), 2, 0)
        self.t_port = QSpinBox()
        self.t_port.setRange(1024, 65535)
        self.t_port.setValue(int(s.browser_port))
        g.addWidget(self.t_port, 2, 1)
        gl.addLayout(g)
        lay.addWidget(gb)
        lay.addWidget(QLabel(tr("Automatically start downloading these file types (from the browser):")))
        self.t_types = QPlainTextEdit(s.auto_types)
        self.t_types.setMaximumHeight(80)
        lay.addWidget(self.t_types)
        r = QHBoxLayout()
        d = QPushButton(tr("Default"))
        d.clicked.connect(lambda: self.t_types.setPlainText(config.AUTO_TYPES))
        r.addWidget(d)
        r.addStretch(1)
        lay.addLayout(r)
        lay.addWidget(QLabel(tr("Don't start downloading automatically from these sites:")))
        self.t_sites = QLineEdit(s.excluded_sites)
        lay.addWidget(self.t_sites)
        lay.addWidget(QLabel(tr("Don't start downloading these addresses (one per line, * allowed):")))
        self.t_addrs = QPlainTextEdit(s.excluded_addresses)
        self.t_addrs.setMaximumHeight(70)
        lay.addWidget(self.t_addrs)
        self.t_panel = QCheckBox(tr('Show the "Download this video" panel on web players'))
        self.t_panel.setChecked(bool(s.video_panel))
        lay.addWidget(self.t_panel)
        f = QFormLayout()
        self.t_panel_sites = QLineEdit(s.video_panel_excluded)
        f.addRow(tr("Don't show it on these sites"), self.t_panel_sites)
        self.t_min_video = QSpinBox()
        self.t_min_video.setRange(0, 1000000)
        self.t_min_video.setValue(int(s.min_video_kb))
        f.addRow(tr("Smallest video (KB)"), self.t_min_video)
        self.t_min_audio = QSpinBox()
        self.t_min_audio.setRange(0, 1000000)
        self.t_min_audio.setValue(int(s.min_audio_kb))
        f.addRow(tr("Smallest audio (KB)"), self.t_min_audio)
        lay.addLayout(f)
        lay.addStretch(1)
        return w

    def tab_save(self):
        s = self.s
        w, lay = _page()
        f = QFormLayout()
        self.v_main = common.PathField(s.main_dir)
        f.addRow(tr("Main download folder"), self.v_main)
        lay.addLayout(f)
        self.v_sort = QCheckBox(tr("Sort files into folders by category (Video, Music, Programs, Compressed, Documents, Images…)"))
        self.v_sort.setChecked(bool(s.sort_by_category))
        lay.addWidget(self.v_sort)
        lay.addWidget(common.hint(tr("Each category's own folder and file types: right click it in the sidebar > Properties.")))
        r = QHBoxLayout()
        b = QPushButton(tr("Forget remembered category paths"))
        b.clicked.connect(self.forget_paths)
        r.addWidget(b)
        r.addStretch(1)
        lay.addLayout(r)
        f = QFormLayout()
        self.v_temp = common.PathField(s.temp_dir, placeholder=tr("next to the file (default)"))
        f.addRow(tr("Temporary folder (parts while downloading)"), self.v_temp)
        lay.addLayout(f)
        lay.addWidget(common.hint(tr("Tip: a temporary folder on another drive than the download folder makes joining the parts faster.")))
        lay.addStretch(1)
        return w

    def tab_downloads(self):
        s = self.s
        w, lay = _page()
        self.d_info = QCheckBox(tr('Show the "Download File Info" window for downloads from the browser'))
        self.d_info.setChecked(bool(s.show_info_for_browser))
        self.d_start = QCheckBox(tr('Start downloading immediately while showing "Download File Info"'))
        self.d_start.setChecked(bool(s.start_while_showing))
        self.d_each = QCheckBox(tr("For a playlist or several files added together: one window for each file (not one at the end)"))
        self.d_each.setChecked(bool(s.one_window_per_file))
        self.d_ask = QCheckBox(tr("Ask before removing downloads from the list"))
        self.d_ask.setChecked(bool(s.ask_before_remove))
        for cb in (self.d_info, self.d_start, self.d_each, self.d_ask):
            lay.addWidget(cb)
        f = QFormLayout()
        self.d_mp3 = QComboBox()
        for k in (128, 192, 256, 320):
            self.d_mp3.addItem(f"{k} kbps", k)
        self.d_mp3.setCurrentIndex(max(0, self.d_mp3.findData(int(s.mp3_kbps))))
        f.addRow(tr("Quality of MP3 files"), self.d_mp3)
        lay.addLayout(f)
        r = QHBoxLayout()
        self.d_subs = QCheckBox(tr("Download the subtitles of videos too, in these languages:"))
        self.d_subs.setChecked(bool(s.subtitles))
        self.d_langs = QLineEdit(s.subtitle_langs)
        self.d_langs.setMaximumWidth(140)
        r.addWidget(self.d_subs)
        r.addWidget(self.d_langs)
        r.addStretch(1)
        lay.addLayout(r)
        f = QFormLayout()
        self.d_progress = QComboBox()
        for t in ("Normally", "Minimized", "Don't show"):
            self.d_progress.addItem(tr(t))
        self.d_progress.setCurrentIndex(int(s.show_progress or 0))
        f.addRow(tr("Show the download progress window"), self.d_progress)
        self.d_dup = QComboBox()
        for t in ("Ask me", "Add it with a numbered file name", "Add it and replace the old download",
                  "Show the finished one / resume the unfinished one"):
            self.d_dup.addItem(tr(t))
        self.d_dup.setCurrentIndex(int(s.duplicate_policy or 0))
        f.addRow(tr("If a duplicate link is added"), self.d_dup)
        lay.addLayout(f)
        self.d_date = QCheckBox(tr("Give finished files the date from the server"))
        self.d_date.setChecked(bool(s.server_date))
        lay.addWidget(self.d_date)
        self.d_virus = QCheckBox(tr("Check every finished file for viruses with this program"))
        self.d_virus.setChecked(bool(s.virus_scan))
        lay.addWidget(self.d_virus)
        f = QFormLayout()
        self.d_virus_prog = common.PathField(s.virus_program, folder=False, filter_="Programs (*.exe)")
        f.addRow("", self.d_virus_prog)
        self.d_virus_args = QLineEdit(s.virus_args)
        f.addRow(tr("Command line parameters"), self.d_virus_args)
        f.addRow("", common.hint(tr("[File] is replaced by the downloaded file.")))
        self.d_ua = QLineEdit(s.user_agent)
        self.d_ua.setPlaceholderText("Mozilla/5.0 …")
        f.addRow(tr("User-Agent for downloads added by hand"), self.d_ua)
        lay.addLayout(f)
        lay.addStretch(1)
        return w

    def tab_connection(self):
        s = self.s
        w, lay = _page()
        f = QFormLayout()
        self.c_type = QComboBox()
        for t in ("Low speed (modem, mobile)", "Medium speed (DSL)", "High speed (fiber, cable, LAN)"):
            self.c_type.addItem(tr(t))
        self.c_type.setCurrentIndex(int(s.conn_type))
        f.addRow(tr("Connection type / speed"), self.c_type)
        self.c_max = QSpinBox()
        self.c_max.setRange(1, 64)
        self.c_max.setValue(int(s.max_connections))
        self.c_type.currentIndexChanged.connect(lambda i: self.c_max.setValue({0: 2, 1: 8, 2: 32}[i]))
        f.addRow(tr("Default max. connections number"), self.c_max)
        self.c_active = QSpinBox()
        self.c_active.setRange(0, 100)
        self.c_active.setValue(int(s.max_active))
        f.addRow(tr("Downloads at the same time (0 = no limit)"), self.c_active)
        self.c_retries = QSpinBox()
        self.c_retries.setRange(0, 1000)
        self.c_retries.setValue(int(s.retries))
        f.addRow(tr("Retries on error"), self.c_retries)
        lay.addLayout(f)
        lay.addWidget(QLabel(tr("Exceptions: servers with their own number of connections")))
        self.c_ex = QTableWidget(0, 2)
        self.c_ex.setHorizontalHeaderLabels([tr("Server"), tr("Connections")])
        self.c_ex.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.c_ex.verticalHeader().hide()
        self.c_ex.setMaximumHeight(140)
        for e in s.exceptions or []:
            self._ex_row(e.get("host", ""), e.get("connections", 1))
        lay.addWidget(self.c_ex)
        r = QHBoxLayout()
        self.c_ex_host = QLineEdit()
        self.c_ex_host.setPlaceholderText("example.com")
        self.c_ex_n = QSpinBox()
        self.c_ex_n.setRange(1, 64)
        self.c_ex_n.setValue(2)
        add = QPushButton(tr("Add"))
        add.clicked.connect(self.add_exception)
        rem = QPushButton(tr("Delete"))
        rem.clicked.connect(lambda: self.c_ex.removeRow(self.c_ex.currentRow()) if self.c_ex.currentRow() >= 0 else None)
        r.addWidget(self.c_ex_host, 1)
        r.addWidget(self.c_ex_n)
        r.addWidget(add)
        r.addWidget(rem)
        lay.addLayout(r)
        gb = QGroupBox(tr("Download limits"))
        gl = QVBoxLayout(gb)
        r = QHBoxLayout()
        self.c_quota = QCheckBox(tr("Download no more than"))
        self.c_quota.setChecked(bool(s.quota_on))
        self.c_quota_mb = QSpinBox()
        self.c_quota_mb.setRange(1, 10000000)
        self.c_quota_mb.setValue(int(s.quota_mb))
        self.c_quota_h = QSpinBox()
        self.c_quota_h.setRange(1, 720)
        self.c_quota_h.setValue(int(s.quota_hours))
        r.addWidget(self.c_quota)
        r.addWidget(self.c_quota_mb)
        r.addWidget(QLabel(tr("MB every")))
        r.addWidget(self.c_quota_h)
        r.addWidget(QLabel(tr("hours")))
        r.addStretch(1)
        gl.addLayout(r)
        gl.addWidget(common.hint(tr("When the limit is reached the downloads stop, and go on by themselves later.")))
        gl.addWidget(common.hint(tr("Downloaded in the current period: {}", ltr(util.fmt_size(self.app.m.quota.used) or "0 B"))))
        lay.addWidget(gb)
        lay.addStretch(1)
        return w

    def _ex_row(self, host, n):
        r = self.c_ex.rowCount()
        self.c_ex.insertRow(r)
        self.c_ex.setItem(r, 0, QTableWidgetItem(host))
        self.c_ex.setItem(r, 1, QTableWidgetItem(str(n)))

    def add_exception(self):
        h = self.c_ex_host.text().strip()
        if not h:
            common.warn(self, tr("Type the server, e.g. example.com"))
            return
        self._ex_row(h, self.c_ex_n.value())
        self.c_ex_host.clear()

    def tab_proxy(self):
        s = self.s
        w, lay = _page()
        self.p_group = QButtonGroup(self)
        for i, t in enumerate(("No proxy", "Use the system settings (like your browser)", "Manual proxy configuration (HTTP / HTTPS)")):
            rb = QRadioButton(tr(t))
            rb.setChecked(int(s.proxy_mode) == i)
            self.p_group.addButton(rb, i)
            lay.addWidget(rb)
        box = QWidget()
        f = QFormLayout(box)
        f.setContentsMargins(24, 0, 0, 0)
        self.p_host = QLineEdit(s.proxy_host)
        self.p_host.setPlaceholderText("proxy.example.com")
        f.addRow(tr("Proxy address"), self.p_host)
        self.p_port = QSpinBox()
        self.p_port.setRange(1, 65535)
        self.p_port.setValue(int(s.proxy_port))
        f.addRow(tr("Port"), self.p_port)
        self.p_bypass = QLineEdit(s.proxy_bypass)
        f.addRow(tr("Don't use the proxy for"), self.p_bypass)
        f.addRow("", common.hint(tr("Addresses separated by spaces. SOCKS proxies: use the system settings.")))
        lay.addWidget(box)
        box.setEnabled(int(s.proxy_mode) == 2)
        self.p_group.idToggled.connect(lambda i, on: box.setEnabled(self.p_group.checkedId() == 2))
        lay.addStretch(1)
        return w

    def tab_logins(self):
        w, lay = _page()
        lay.addWidget(QLabel(tr("User names and passwords for sites that ask for them:")))
        self.l_table = QTableWidget(0, 3)
        self.l_table.setHorizontalHeaderLabels([tr("Site / path"), tr("User name"), tr("Password")])
        self.l_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.l_table.verticalHeader().hide()
        self.l_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.l_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.logins = list(self.s.logins())
        self.fill_logins()
        self.l_table.currentCellChanged.connect(self.login_selected)
        lay.addWidget(self.l_table, 1)
        g = QGridLayout()
        self.l_site = QLineEdit()
        self.l_site.setPlaceholderText("example.com/members")
        self.l_user = QLineEdit()
        self.l_pass = QLineEdit()
        self.l_pass.setEchoMode(QLineEdit.Password)
        g.addWidget(QLabel(tr("Site / path")), 0, 0)
        g.addWidget(self.l_site, 0, 1)
        g.addWidget(QLabel(tr("User name")), 1, 0)
        g.addWidget(self.l_user, 1, 1)
        g.addWidget(QLabel(tr("Password")), 2, 0)
        g.addWidget(self.l_pass, 2, 1)
        lay.addLayout(g)
        r = QHBoxLayout()
        a = QPushButton(tr("Add / Update"))
        a.clicked.connect(self.add_login)
        d = QPushButton(tr("Delete"))
        d.clicked.connect(self.delete_login)
        r.addWidget(a)
        r.addWidget(d)
        r.addStretch(1)
        lay.addLayout(r)
        lay.addWidget(common.hint(tr("They are kept in the settings of your Windows user account, and the passwords are encrypted with it.")))
        return w

    def fill_logins(self):
        self.l_table.setRowCount(len(self.logins))
        for r, (site, user, pw) in enumerate(self.logins):
            self.l_table.setItem(r, 0, QTableWidgetItem(site))
            self.l_table.setItem(r, 1, QTableWidgetItem(user))
            self.l_table.setItem(r, 2, QTableWidgetItem("•" * min(10, len(pw))))

    def login_selected(self, row, *_a):
        if 0 <= row < len(self.logins):
            site, user, pw = self.logins[row]
            self.l_site.setText(site)
            self.l_user.setText(user)
            self.l_pass.setText(pw)

    def add_login(self):
        site, user = self.l_site.text().strip(), self.l_user.text().strip()
        if not site or not user:
            common.warn(self, tr("Type the site and the user name"))
            return
        self.logins = [x for x in self.logins if x[0] != site] + [(site, user, self.l_pass.text())]
        self.fill_logins()

    def delete_login(self):
        r = self.l_table.currentRow()
        if 0 <= r < len(self.logins):
            del self.logins[r]
            self.fill_logins()

    def tab_sounds(self):
        s = self.s
        w, lay = _page()
        self.snd_on = QCheckBox(tr("Play sounds"))
        self.snd_on.setChecked(bool(s.play_sounds))
        lay.addWidget(self.snd_on)
        f = QFormLayout()
        self.snd = {}
        for key, label in (("sound_done", "Download complete"), ("sound_failed", "Download failed"),
                           ("sound_queue_start", "Queue started"), ("sound_queue_done", "Queue finished")):
            pf = common.PathField(s.get(key, ""), folder=False, filter_="Sounds (*.wav)")
            self.snd[key] = pf
            f.addRow(tr(label), pf)
        lay.addLayout(f)
        lay.addWidget(common.hint(tr(".wav files. Empty = no sound for that event.")))
        lay.addStretch(1)
        return w

    def tab_limiter(self):
        s = self.s
        w, lay = _page()
        self.lim_on = QCheckBox(tr("Turn the speed limiter on"))
        self.lim_on.setChecked(bool(s.limiter_on))
        lay.addWidget(self.lim_on)
        r = QHBoxLayout()
        r.addWidget(QLabel(tr("Maximum download speed (KB/s)")))
        self.lim_kb = QSpinBox()
        self.lim_kb.setRange(1, 10000000)
        self.lim_kb.setValue(int(s.limiter_kbs))
        r.addWidget(self.lim_kb)
        r.addStretch(1)
        lay.addLayout(r)
        self.lim_start = QCheckBox(tr("Always turn on the speed limiter when Barq Download starts"))
        self.lim_start.setChecked(bool(s.limiter_on_start))
        self.lim_active = QCheckBox(tr("Limit only while I use the computer (full speed after a minute without the mouse or keyboard)"))
        self.lim_active.setChecked(bool(s.limit_only_active))
        lay.addWidget(self.lim_start)
        lay.addWidget(self.lim_active)
        lay.addWidget(common.hint(tr("Every download can also have its own limit: its progress window > Speed Limiter tab.")))
        lay.addStretch(1)
        return w

    def tab_torrents(self):
        s = self.s
        w, lay = _page()
        self.tor_main = QCheckBox(tr("Make Barq Download the main program for torrents"))
        self.tor_main.setChecked(bool(s.torrent_main))
        lay.addWidget(self.tor_main)
        lay.addWidget(common.hint(tr("On: magnet links and .torrent files open in Barq Download, from the browser and from Windows. Off: they stay with the browser or your own torrent program.")))
        f = QFormLayout()
        self.tor_minutes = QSpinBox()
        self.tor_minutes.setRange(0, 100000)
        self.tor_minutes.setValue(int(s.seed_minutes))
        f.addRow(tr("Keep sharing a finished torrent for (minutes)"), self.tor_minutes)
        f.addRow("", common.hint(tr("0 = stop as soon as all files are here. Sharing longer helps the others who download the same torrent.")))
        self.tor_ratio = QComboBox()
        for v in (0.0, 0.5, 1.0, 1.5, 2.0, 3.0):
            self.tor_ratio.addItem(tr("No limit") if v == 0 else f"{v:g}", v)
        self.tor_ratio.setCurrentIndex(max(0, self.tor_ratio.findData(float(s.seed_ratio or 0))))
        f.addRow(tr("Stop sharing once it sent (times what it received)"), self.tor_ratio)
        self.tor_up = QSpinBox()
        self.tor_up.setRange(0, 10000000)
        self.tor_up.setValue(int(s.upload_kbs))
        f.addRow(tr("Maximum upload speed (KB/s, 0 = no limit)"), self.tor_up)
        lay.addLayout(f)
        lay.addWidget(common.hint(tr("While a torrent downloads it also sends pieces to others (that is how torrents work). A limit keeps your internet free for other things.")))
        lay.addStretch(1)
        return w

    # ------------------------------------------------------------ saving

    def forget_paths(self):
        self.s.category_paths = {}
        self.s.save()
        common.info(self, tr("The remembered category folders were cleared."))

    def apply(self):
        s = self.s
        if not self.v_main.text():
            common.warn(self, tr("Choose a download folder (Save To)"))
            self.tabs.setCurrentIndex(2)
            return False
        if self.p_group.checkedId() == 2 and not self.p_host.text().strip():
            common.warn(self, tr("Type the proxy address (Proxy / Server)"))
            self.tabs.setCurrentIndex(5)
            return False
        restart = []
        old_port, old_gpu, old_tor = int(s.browser_port), bool(s.gpu_drawing), bool(s.torrent_main)
        s.run_at_startup = self.g_startup.isChecked()
        s.keep_in_tray = self.g_tray.isChecked()
        s.watch_clipboard = self.g_clip.isChecked()
        s.clipboard_autostart = self.g_clip_auto.isChecked()
        s.gpu_drawing = self.g_gpu.isChecked()
        s.show_tips = self.g_tips.isChecked()
        s.double_click = self.g_dbl.currentData()
        s.key_browser = self.t_key_browser.currentData()
        s.key_force = self.t_key_force.currentData()
        s.browser_port = self.t_port.value()
        s.auto_types = " ".join(self.t_types.toPlainText().split())
        s.excluded_sites = self.t_sites.text().strip()
        s.excluded_addresses = self.t_addrs.toPlainText().strip()
        s.video_panel = self.t_panel.isChecked()
        s.video_panel_excluded = self.t_panel_sites.text().strip()
        s.min_video_kb = self.t_min_video.value()
        s.min_audio_kb = self.t_min_audio.value()
        s.main_dir = self.v_main.text()
        s.sort_by_category = self.v_sort.isChecked()
        s.temp_dir = self.v_temp.text()
        s.show_info_for_browser = self.d_info.isChecked()
        s.start_while_showing = self.d_start.isChecked()
        s.one_window_per_file = self.d_each.isChecked()
        s.ask_before_remove = self.d_ask.isChecked()
        s.mp3_kbps = self.d_mp3.currentData()
        s.subtitles = self.d_subs.isChecked()
        s.subtitle_langs = self.d_langs.text().strip()
        s.show_progress = self.d_progress.currentIndex()
        s.duplicate_policy = self.d_dup.currentIndex()
        s.server_date = self.d_date.isChecked()
        s.virus_scan = self.d_virus.isChecked()
        s.virus_program = self.d_virus_prog.text()
        s.virus_args = self.d_virus_args.text()
        s.user_agent = self.d_ua.text().strip()
        s.conn_type = self.c_type.currentIndex()
        s.max_connections = self.c_max.value()
        s.max_active = self.c_active.value()
        s.retries = self.c_retries.value()
        ex = []
        for r in range(self.c_ex.rowCount()):
            h = (self.c_ex.item(r, 0).text() if self.c_ex.item(r, 0) else "").strip()
            try:
                n = int(self.c_ex.item(r, 1).text())
            except (ValueError, AttributeError):
                n = 2
            if h:
                ex.append({"host": h, "connections": max(1, min(64, n))})
        s.exceptions = ex
        s.quota_on = self.c_quota.isChecked()
        s.quota_mb = self.c_quota_mb.value()
        s.quota_hours = self.c_quota_h.value()
        s.proxy_mode = self.p_group.checkedId()
        s.proxy_host = self.p_host.text().strip()
        s.proxy_port = self.p_port.value()
        s.proxy_bypass = self.p_bypass.text().strip()
        s.site_logins = [{"site": a, "user": b, "password": config.protect(c)} for a, b, c in self.logins]
        s.play_sounds = self.snd_on.isChecked()
        for k, pf in self.snd.items():
            setattr(s, k, pf.text())
        s.limiter_on = self.lim_on.isChecked()
        s.limiter_kbs = self.lim_kb.value()
        s.limiter_on_start = self.lim_start.isChecked()
        s.limit_only_active = self.lim_active.isChecked()
        s.torrent_main = self.tor_main.isChecked()
        s.seed_minutes = self.tor_minutes.value()
        s.seed_ratio = self.tor_ratio.currentData()
        s.upload_kbs = self.tor_up.value()
        s.save()
        winsys.set_run_at_startup(s.run_at_startup)
        if s.torrent_main != old_tor:
            winsys.set_torrent_main(s.torrent_main)
        self.app.settings_changed()
        if int(s.browser_port) != old_port:
            restart.append("port")
        if bool(s.gpu_drawing) != old_gpu:
            restart.append("gpu")
        if restart:
            text = (tr("Barq Download needs to restart to use the new port (set the same port in the browser add-in too). Downloads continue after it opens.\n\nRestart now?")
                    if "port" in restart else
                    tr("Barq Download needs to restart to draw its windows the new way. Downloads continue after it opens.\n\nRestart now?"))
            if common.ask(self, text):
                self.accept()
                self.app.restart()
        return True

    def ok(self):
        if self.apply():
            self.accept()
