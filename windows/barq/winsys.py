"""Windows: start with Windows, shut down / sleep / hibernate, wake timers, idle time, torrent associations,
the browsers' helper (native messaging), Open with…, the taskbar progress and sounds.
Everything does nothing (or the nearest thing) on other systems, so the program can be tested there."""
import json
import os
import subprocess
import sys
import threading

from . import config

IS_WIN = config.IS_WIN
if IS_WIN:
    import ctypes
    import winreg
    from ctypes import wintypes

CREATE_NO_WINDOW = 0x08000000


def exe_command():
    """How Windows should start the program."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    return f'"{sys.executable}" "{os.path.join(config.app_dir(), "main.py")}"'


def exe_path():
    return sys.executable if getattr(sys, "frozen", False) else os.path.join(config.app_dir(), "main.py")


# ------------------------------------------------------------ registry helpers

def _set(root, path, name, value, kind=None):
    k = winreg.CreateKeyEx(root, path, 0, winreg.KEY_SET_VALUE)
    try:
        winreg.SetValueEx(k, name, 0, kind or winreg.REG_SZ, value)
    finally:
        winreg.CloseKey(k)


def _get(root, path, name=""):
    try:
        k = winreg.OpenKey(root, path, 0, winreg.KEY_READ)
        try:
            return winreg.QueryValueEx(k, name)[0]
        finally:
            winreg.CloseKey(k)
    except OSError:
        return None


def _delete_tree(root, path):
    try:
        k = winreg.OpenKey(root, path, 0, winreg.KEY_ALL_ACCESS)
    except OSError:
        return
    try:
        while True:
            try:
                sub = winreg.EnumKey(k, 0)
            except OSError:
                break
            _delete_tree(root, path + "\\" + sub)
    finally:
        winreg.CloseKey(k)
    try:
        winreg.DeleteKey(root, path)
    except OSError:
        pass


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def set_run_at_startup(on):
    if not IS_WIN:
        return
    try:
        if on:
            _set(winreg.HKEY_CURRENT_USER, RUN_KEY, config.APP_ID, exe_command() + " --background")
        else:
            k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE)
            try:
                winreg.DeleteValue(k, config.APP_ID)
            except OSError:
                pass
            winreg.CloseKey(k)
    except OSError:
        pass


def installed_with_setup():
    if not IS_WIN or not getattr(sys, "frozen", False):
        return False
    v = _get(winreg.HKEY_CURRENT_USER, r"Software\Barq\BarqDownload", "Installed")
    return bool(v)


def setup_language():
    if not IS_WIN:
        return None
    return _get(winreg.HKEY_CURRENT_USER, r"Software\Barq\BarqDownload", "Language")


def windows_language():
    if not IS_WIN:
        import locale
        return (locale.getlocale()[0] or "en")[:2].lower()
    try:
        lid = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF
        return {0x01: "ar", 0x0C: "fr", 0x0A: "es", 0x07: "de", 0x16: "pt", 0x1F: "tr", 0x19: "ru"}.get(lid, "en")
    except Exception:
        return "en"


# ------------------------------------------------------------ power

def shut_down(force=False):
    if IS_WIN:
        subprocess.Popen(["shutdown", "/s", "/t", "0"] + (["/f"] if force else []), creationflags=CREATE_NO_WINDOW)


def sleep():
    if IS_WIN:
        ctypes.windll.powrprof.SetSuspendState(False, False, False)


def hibernate():
    if IS_WIN:
        ctypes.windll.powrprof.SetSuspendState(True, False, False)


def idle_seconds():
    if not IS_WIN:
        return 0.0

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    li = LASTINPUTINFO()
    li.cbSize = ctypes.sizeof(LASTINPUTINFO)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li)):
        return 0.0
    return ((ctypes.windll.kernel32.GetTickCount() - li.dwTime) & 0xFFFFFFFF) / 1000.0


class WakeTimer:
    """Wakes the computer from sleep at a given time (needs 'Allow wake timers' in the power options)."""

    def __init__(self):
        self.handle = None
        self.lock = threading.Lock()

    def set(self, when_epoch):
        if not IS_WIN:
            return
        with self.lock:
            self.cancel()
            k32 = ctypes.windll.kernel32
            k32.CreateWaitableTimerW.restype = wintypes.HANDLE
            h = k32.CreateWaitableTimerW(None, True, None)
            if not h:
                return
            ft = int((when_epoch + 11644473600) * 10_000_000)   # FILETIME (UTC, 100 ns)
            due = ctypes.c_longlong(ft)
            if k32.SetWaitableTimer(wintypes.HANDLE(h), ctypes.byref(due), 0, None, None, True):
                self.handle = h
            else:
                k32.CloseHandle(wintypes.HANDLE(h))

    def cancel(self):
        if IS_WIN and self.handle:
            ctypes.windll.kernel32.CancelWaitableTimer(wintypes.HANDLE(self.handle))
            ctypes.windll.kernel32.CloseHandle(wintypes.HANDLE(self.handle))
        self.handle = None


# ------------------------------------------------------------ files

def open_file(path):
    if IS_WIN:
        os.startfile(path)
    else:
        subprocess.Popen(["xdg-open", path])


def open_with(path):
    if IS_WIN:
        subprocess.Popen(["rundll32.exe", "shell32.dll,OpenAs_RunDLL", path])
    else:
        open_file(path)


def show_in_folder(path):
    if IS_WIN:
        if os.path.exists(path):
            subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
        else:
            os.startfile(os.path.dirname(path) or ".")
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(path) or "."])


def open_folder(path):
    os.makedirs(path, exist_ok=True)
    if IS_WIN:
        os.startfile(path)
    else:
        subprocess.Popen(["xdg-open", path])


def player_for(ext):
    """The program that opens this file type (for Play while downloading), or None."""
    if not IS_WIN:
        return None
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        r = ctypes.windll.shlwapi.AssocQueryStringW(0, 2, "." + ext.lstrip("."), "open", buf, ctypes.byref(size))
        if r == 0 and buf.value and os.path.isfile(buf.value):
            return buf.value
    except Exception:
        pass
    return None


def dark_titlebar(hwnd, dark):
    if not IS_WIN or not hwnd:
        return
    try:
        v = ctypes.c_int(1 if dark else 0)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(int(hwnd)), 20, ctypes.byref(v), ctypes.sizeof(v))
    except Exception:
        pass


def client_size(hwnd):
    """The size Windows gives the inside of a window (pixels of the screen), or None."""
    if not IS_WIN or not hwnd:
        return None
    try:
        r = wintypes.RECT()
        if ctypes.windll.user32.GetClientRect(wintypes.HWND(int(hwnd)), ctypes.byref(r)):
            return r.right - r.left, r.bottom - r.top
    except Exception:
        pass
    return None


def mark_of_web(path, url, referer=None):
    """Mark a downloaded file as coming from the internet, so Windows warns before opening an unsafe file."""
    if not IS_WIN:
        return
    try:
        lines = ["[ZoneTransfer]", "ZoneId=3"]
        if referer and referer.startswith("http"):
            lines.append("ReferrerUrl=" + referer)
        if url and url.startswith(("http", "ftp")):
            lines.append("HostUrl=" + url)
        with open(path + ":Zone.Identifier", "w", encoding="utf-8") as f:
            f.write("\r\n".join(lines) + "\r\n")
    except OSError:
        pass


def is_bitlocker_error(e):
    w = getattr(e, "winerror", None)
    return w is not None and (w & 0xFFFFFFFF) == 0x80310000


def play_sound(path):
    if not path or not os.path.isfile(path):
        return
    if IS_WIN:
        try:
            import winsound
            winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except Exception:
            pass


def run_virus_scan(program, args, path):
    if not program or not os.path.isfile(program):
        return
    import shlex
    parts = []
    for a in shlex.split(args or "", posix=False):
        parts.append(a.replace("[File]", path))
    if "[File]" not in (args or ""):
        parts.append(path)
    try:
        subprocess.Popen([program] + parts, creationflags=CREATE_NO_WINDOW if IS_WIN else 0)
    except OSError:
        pass


# ------------------------------------------------------------ torrents: main program

def set_torrent_main(on):
    if not IS_WIN:
        return
    cmd = exe_command() + ' "%1"'
    root = winreg.HKEY_CURRENT_USER
    if on:
        _set(root, r"Software\Classes\BarqDownload.torrent", "", "Torrent file")
        _set(root, r"Software\Classes\BarqDownload.torrent\DefaultIcon", "", exe_path() + ",0")
        _set(root, r"Software\Classes\BarqDownload.torrent\shell\open\command", "", cmd)
        _set(root, r"Software\Classes\.torrent", "", "BarqDownload.torrent")
        _set(root, r"Software\Classes\.torrent", "Content Type", "application/x-bittorrent")
        _set(root, r"Software\Classes\magnet", "", "URL:Magnet link")
        _set(root, r"Software\Classes\magnet", "URL Protocol", "")
        _set(root, r"Software\Classes\magnet\DefaultIcon", "", exe_path() + ",0")
        _set(root, r"Software\Classes\magnet\shell\open\command", "", cmd)
    else:
        if _get(root, r"Software\Classes\.torrent") == "BarqDownload.torrent":
            _delete_tree(root, r"Software\Classes\.torrent")
        _delete_tree(root, r"Software\Classes\BarqDownload.torrent")
        c = _get(root, r"Software\Classes\magnet\shell\open\command") or ""
        if config.APP_ID.lower() in c.lower() or os.path.basename(exe_path()).lower() in c.lower():
            _delete_tree(root, r"Software\Classes\magnet")
    try:
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)
    except Exception:
        pass


# ------------------------------------------------------------ the browsers' helper (native messaging)

CHROMIUM_HOST_KEYS = {
    "Chrome": r"Software\Google\Chrome\NativeMessagingHosts",
    "Edge": r"Software\Microsoft\Edge\NativeMessagingHosts",
    "Brave": r"Software\BraveSoftware\Brave-Browser\NativeMessagingHosts",
    "Opera": r"Software\Opera Software\NativeMessagingHosts",
    "Vivaldi": r"Software\Vivaldi\NativeMessagingHosts",
}
FIREFOX_HOST_KEY = r"Software\Mozilla\NativeMessagingHosts"
FIREFOX_ID = "barq-download@abdozakaria222.github.io"


def chromium_extension_id():
    from . import extension_key
    return extension_key.EXTENSION_ID


def register_native_host():
    if not IS_WIN:
        return False
    d = os.path.join(config.data_dir(), "..", "native")
    d = os.path.abspath(d)
    os.makedirs(d, exist_ok=True)
    host = exe_path()
    if not getattr(sys, "frozen", False):
        bat = os.path.join(d, "host.bat")
        with open(bat, "w") as f:
            f.write(f'@echo off\r\n"{sys.executable}" "{os.path.join(config.app_dir(), "main.py")}" %*\r\n')
        host = bat
    chrome = {"name": config.NATIVE_HOST, "description": "Barq Download helper", "path": host, "type": "stdio",
              "allowed_origins": [f"chrome-extension://{chromium_extension_id()}/"]}
    firefox = {"name": config.NATIVE_HOST, "description": "Barq Download helper", "path": host, "type": "stdio",
               "allowed_extensions": [FIREFOX_ID]}
    cpath = os.path.join(d, "chrome.json")
    fpath = os.path.join(d, "firefox.json")
    with open(cpath, "w", encoding="utf-8") as f:
        json.dump(chrome, f, indent=1)
    with open(fpath, "w", encoding="utf-8") as f:
        json.dump(firefox, f, indent=1)
    for key in CHROMIUM_HOST_KEYS.values():
        try:
            _set(winreg.HKEY_CURRENT_USER, key + "\\" + config.NATIVE_HOST, "", cpath)
        except OSError:
            pass
    try:
        _set(winreg.HKEY_CURRENT_USER, FIREFOX_HOST_KEY + "\\" + config.NATIVE_HOST, "", fpath)
    except OSError:
        pass
    return True


def native_host_registered(browser="Chrome"):
    if not IS_WIN:
        return False
    key = FIREFOX_HOST_KEY if browser == "Firefox" else CHROMIUM_HOST_KEYS.get(browser, CHROMIUM_HOST_KEYS["Chrome"])
    p = _get(winreg.HKEY_CURRENT_USER, key + "\\" + config.NATIVE_HOST)
    return bool(p and os.path.isfile(p))


BROWSERS = [
    ("Chrome", "chrome.exe", "chrome://extensions"),
    ("Edge", "msedge.exe", "edge://extensions"),
    ("Brave", "brave.exe", "brave://extensions"),
    ("Opera", "opera.exe", "opera://extensions"),
    ("Vivaldi", "vivaldi.exe", "vivaldi://extensions"),
    ("Firefox", "firefox.exe", "about:debugging#/runtime/this-firefox"),
]


def browser_path(exe):
    if not IS_WIN:
        return None
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        p = _get(root, r"Software\Microsoft\Windows\CurrentVersion\App Paths" + "\\" + exe)
        if p and os.path.isfile(p.strip('"')):
            return p.strip('"')
    guesses = {
        "chrome.exe": [r"%ProgramFiles%\Google\Chrome\Application\chrome.exe", r"%LocalAppData%\Google\Chrome\Application\chrome.exe"],
        "msedge.exe": [r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe", r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"],
        "brave.exe": [r"%ProgramFiles%\BraveSoftware\Brave-Browser\Application\brave.exe", r"%LocalAppData%\BraveSoftware\Brave-Browser\Application\brave.exe"],
        "opera.exe": [r"%LocalAppData%\Programs\Opera\opera.exe"],
        "vivaldi.exe": [r"%LocalAppData%\Vivaldi\Application\vivaldi.exe"],
        "firefox.exe": [r"%ProgramFiles%\Mozilla Firefox\firefox.exe", r"%ProgramFiles(x86)%\Mozilla Firefox\firefox.exe"],
    }
    for g in guesses.get(exe, []):
        p = os.path.expandvars(g)
        if os.path.isfile(p):
            return p
    return None


def open_in_browser(exe_path_, url):
    subprocess.Popen([exe_path_, url])


# ------------------------------------------------------------ taskbar progress (ITaskbarList3)

class TaskbarProgress:
    TBPF_NOPROGRESS, TBPF_NORMAL, TBPF_ERROR, TBPF_PAUSED = 0, 2, 4, 8

    def __init__(self):
        self.ptr = None
        if not IS_WIN:
            return
        try:
            class GUID(ctypes.Structure):
                _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]

            def guid(s):
                g = GUID()
                ctypes.windll.ole32.CLSIDFromString(s, ctypes.byref(g))
                return g

            clsid = guid("{56FDF344-FD6D-11d0-958A-006097C9A090}")
            iid = guid("{EA1AFB91-9E28-4B86-90E9-9E9F8A5EEFAF}")
            p = ctypes.c_void_p()
            ctypes.windll.ole32.CoInitialize(None)
            if ctypes.windll.ole32.CoCreateInstance(ctypes.byref(clsid), None, 1, ctypes.byref(iid), ctypes.byref(p)) == 0:
                self.ptr = p
                self._call(3, ctypes.HRESULT)  # HrInit
        except Exception:
            self.ptr = None

    def _call(self, index, restype, *args):
        vtbl = ctypes.cast(ctypes.cast(self.ptr, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
        proto = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *[type(a) for a in args])
        return proto(vtbl[index])(self.ptr, *args)

    def set(self, hwnd, fraction, state=None):
        if not self.ptr or not hwnd:
            return
        try:
            h = wintypes.HWND(int(hwnd))
            if fraction is None:
                self._call(10, ctypes.HRESULT, h, ctypes.c_int(self.TBPF_NOPROGRESS))
                return
            self._call(10, ctypes.HRESULT, h, ctypes.c_int(state if state is not None else self.TBPF_NORMAL))
            self._call(9, ctypes.HRESULT, h, ctypes.c_ulonglong(int(fraction * 1000)), ctypes.c_ulonglong(1000))
        except Exception:
            pass


def run_key_present():
    if not IS_WIN:
        return False
    return _get(winreg.HKEY_CURRENT_USER, RUN_KEY, config.APP_ID) is not None


def cleanup():
    """Called by the uninstaller: removes what the program wrote in the registry."""
    if not IS_WIN:
        return
    set_run_at_startup(False)
    for key in list(CHROMIUM_HOST_KEYS.values()) + [FIREFOX_HOST_KEY]:
        _delete_tree(winreg.HKEY_CURRENT_USER, key + "\\" + config.NATIVE_HOST)
    try:
        set_torrent_main(False)
    except OSError:
        pass
