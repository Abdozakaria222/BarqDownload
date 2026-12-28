"""Where the program keeps its files, and its settings (saved as JSON, written safely)."""
import base64
import json
import os
import sys
import threading

APP_NAME = "Barq Download"
APP_ID = "BarqDownload"
try:
    from ._version import VERSION
except ImportError:
    VERSION = "1.0.0"
GITHUB_REPO = "Abdozakaria222/BarqDownload"
RELEASE_TAG = "windows"
NATIVE_HOST = "com.barq.download"
IS_WIN = sys.platform == "win32"


def app_dir():
    """Folder of the program (next to BarqDownload.exe, or the source folder)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def data_dir():
    d = os.environ.get("BARQ_DATA")
    if not d:
        if IS_WIN:
            d = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Barq", "BarqDownload", "data")
        else:
            d = os.path.join(os.path.expanduser("~"), ".config", "BarqDownload", "data")
    os.makedirs(d, exist_ok=True)
    return d


def tools_dir():
    d = os.path.join(os.path.dirname(data_dir()), "tools")
    os.makedirs(d, exist_ok=True)
    return d


def downloads_dir():
    if IS_WIN:
        try:
            import ctypes
            from ctypes import wintypes
            FOLDERID_Downloads = "{374DE290-123F-4565-9164-39C4925E467B}"

            class GUID(ctypes.Structure):
                _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]

            g = GUID()
            ctypes.windll.ole32.CLSIDFromString(FOLDERID_Downloads, ctypes.byref(g))
            p = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(p)) == 0:
                v = p.value
                ctypes.windll.ole32.CoTaskMemFree(p)
                if v:
                    return v
        except Exception:
            pass
    return os.path.join(os.path.expanduser("~"), "Downloads")


# ------------------------------------------------------------ protecting saved passwords (Windows account)

def protect(text):
    if not text:
        return ""
    if IS_WIN:
        try:
            import ctypes
            from ctypes import wintypes

            class BLOB(ctypes.Structure):
                _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

            raw = text.encode("utf-8")
            src = BLOB(len(raw), ctypes.cast(ctypes.create_string_buffer(raw, len(raw)), ctypes.POINTER(ctypes.c_char)))
            out = BLOB()
            if ctypes.windll.crypt32.CryptProtectData(ctypes.byref(src), None, None, None, None, 0x1, ctypes.byref(out)):
                data = ctypes.string_at(out.pbData, out.cbData)
                ctypes.windll.kernel32.LocalFree(out.pbData)
                return "dpapi:" + base64.b64encode(data).decode()
        except Exception:
            pass
    return "plain:" + base64.b64encode(text.encode("utf-8")).decode()


def unprotect(value):
    if not value:
        return ""
    try:
        kind, _, b = value.partition(":")
        data = base64.b64decode(b)
        if kind == "plain":
            return data.decode("utf-8")
        if kind == "dpapi" and IS_WIN:
            import ctypes
            from ctypes import wintypes

            class BLOB(ctypes.Structure):
                _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

            src = BLOB(len(data), ctypes.cast(ctypes.create_string_buffer(data, len(data)), ctypes.POINTER(ctypes.c_char)))
            out = BLOB()
            if ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(src), None, None, None, None, 0x1, ctypes.byref(out)):
                r = ctypes.string_at(out.pbData, out.cbData)
                ctypes.windll.kernel32.LocalFree(out.pbData)
                return r.decode("utf-8")
    except Exception:
        pass
    return ""


# ------------------------------------------------------------ safe JSON files

_io_lock = threading.Lock()


def save_json(name, obj):
    path = os.path.join(data_dir(), name)
    tmp = path + ".tmp"
    data = json.dumps(obj, ensure_ascii=False, indent=1)
    with _io_lock:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if os.path.exists(path):
            try:
                os.replace(path, path + ".bak")
            except OSError:
                pass
        os.replace(tmp, path)


def load_json(name, default):
    path = os.path.join(data_dir(), name)
    for p in (path, path + ".bak"):
        try:
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            continue
    return default


# ------------------------------------------------------------ settings

AUTO_TYPES = ("3GP 7Z AAC ACE AIF APK ARJ ASF AVI BIN BZ2 DEB DMG EXE GZ GZIP IMG ISO LZH M4A M4V MKA MKV MOV MP3 MP4 "
              "MPA MPE MPEG MPG MSI MSU OGG OGV PDF PLJ PPS PPT PPTX QT R0* R1* RA RAR RM RMVB RPM SEA SIT SITX TAR TIF "
              "TIFF TGZ WAV WEBM WMA WMV XAPK XZ Z ZIP ZST DOC DOCX XLS XLSX FLAC OPUS")

DEFAULT_COLUMNS = ["q", "size", "status", "eta", "rate", "last_try", "description"]
ALL_COLUMNS = ["q", "size", "status", "eta", "rate", "last_try", "date_added", "save_to", "referer", "parent", "description"]

DEFAULTS = {
    # General
    "run_at_startup": True,
    "keep_in_tray": True,
    "watch_clipboard": False,
    "clipboard_autostart": False,
    "gpu_drawing": False,
    "show_tips": True,
    "double_click": 0,                 # 0 open the file / progress window, 1 properties
    # File types / browser
    "key_browser": "Alt",              # hold it to let the browser download by itself
    "key_force": "None",               # hold it to make the program take a link
    "browser_port": 9616,
    "auto_types": AUTO_TYPES,
    "excluded_sites": "*.update.microsoft.com  windowsupdate.com",
    "excluded_addresses": "",
    "video_panel": True,
    "video_panel_excluded": "",
    "min_video_kb": 300,
    "min_audio_kb": 100,
    # Save to
    "main_dir": "",
    "sort_by_category": True,
    "category_paths": {},              # remembered "Save As" folder of each category
    "temp_dir": "",
    # Downloads
    "show_info_for_browser": True,
    "start_while_showing": False,
    "one_window_per_file": False,
    "ask_before_remove": True,
    "remove_deletes_files": False,
    "mp3_kbps": 192,
    "subtitles": False,
    "subtitle_langs": "ar en",
    "show_progress": 0,                # 0 normally, 1 minimized, 2 don't show
    "duplicate_policy": 0,             # 0 ask, 1 numbered, 2 replace, 3 show / resume
    "server_date": False,
    "virus_scan": False,
    "virus_program": r"C:\Program Files\Windows Defender\MpCmdRun.exe",
    "virus_args": "-Scan -ScanType 3 -File [File]",
    "user_agent": "",
    "show_complete_dialog": True,
    # Connection
    "conn_type": 2,
    "max_connections": 32,
    "max_active": 0,
    "retries": 5,
    "exceptions": [],                  # [{"host": "...", "connections": 4}]
    "quota_on": False,
    "quota_mb": 200,
    "quota_hours": 5,
    # Proxy
    "proxy_mode": 1,
    "proxy_host": "",
    "proxy_port": 8080,
    "proxy_bypass": "localhost 127.0.0.1 *.local",
    # Logins
    "site_logins": [],                 # [{"site": ..., "user": ..., "password": protected}]
    # Sounds
    "play_sounds": False,
    "sound_done": "",
    "sound_failed": "",
    "sound_queue_start": "",
    "sound_queue_done": "",
    # Speed limiter
    "limiter_on": False,
    "limiter_kbs": 500,
    "limiter_on_start": False,
    "limit_only_active": False,
    # Torrents
    "torrent_main": False,
    "seed_minutes": 0,
    "seed_ratio": 0.0,
    "upload_kbs": 0,
    # View
    "show_categories": True,
    "sort_column": "added",
    "sort_desc": False,
    "toolbar_large": True,
    "columns": DEFAULT_COLUMNS,
    "column_widths": {},
    "column_order": [],
    "language": "",
    "theme": "light",
    "picture_visibility": 30,
    "window_opacity": 100,
    "text_size": 100,
    "font": "",
    "background": "",
    # state
    "when_all_done": 0,                # 0 nothing, 1 shut down, 2 sleep, 3 hibernate, 4 exit
    "window_geometry": "",
    "window_state": "",
    "splitter": [],
    "progress_details": False,
    "progress_size": [],
    "tip_index": 0,
    "last_version": "",
    "api_key": "",
    "next_id": 1,
}


class Settings:
    def __init__(self):
        self._d = dict(DEFAULTS)
        saved = load_json("settings.json", {})
        self._fresh = not saved
        if isinstance(saved, dict):
            for k, v in saved.items():
                if k in DEFAULTS:
                    self._d[k] = v
        if not self._d["main_dir"]:
            self._d["main_dir"] = downloads_dir()
        if self._d["limiter_on_start"]:
            self._d["limiter_on"] = True
        self._lock = threading.Lock()

    def __getattr__(self, k):
        if k.startswith("_"):
            raise AttributeError(k)
        try:
            return self._d[k]
        except KeyError:
            raise AttributeError(k)

    def __setattr__(self, k, v):
        if k.startswith("_"):
            object.__setattr__(self, k, v)
        else:
            self._d[k] = v

    def get(self, k, default=None):
        return self._d.get(k, default)

    def save(self):
        with self._lock:
            save_json("settings.json", self._d)

    def new_id(self):
        with self._lock:
            i = int(self._d["next_id"])
            self._d["next_id"] = i + 1
            return i

    def connections_for(self, url):
        from .util import host_of, site_matches
        host = host_of(url)
        for e in self._d["exceptions"]:
            if e.get("host") and site_matches(host, e["host"]):
                return max(1, min(64, int(e.get("connections", 1))))
        return max(1, min(64, int(self._d["max_connections"])))

    def logins(self):
        return [(x.get("site", ""), x.get("user", ""), unprotect(x.get("password", ""))) for x in self._d["site_logins"]]
