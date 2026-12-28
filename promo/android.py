"""Pictures of the Android app for the promo, on the emulator of GitHub Actions: it adds a few real downloads
and takes pictures of the list, the details of a download, the menus and the settings, in Arabic (light and dark)."""
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

OUT = os.path.abspath(sys.argv[1])
os.makedirs(OUT, exist_ok=True)
APP = "com.abdo.barq/.ui.MainActivity"
log = open(os.path.join(OUT, "steps.txt"), "w", encoding="utf-8")


def say(*a):
    print(*a, flush=True)
    print(*a, file=log, flush=True)


def adb(*a, timeout=60):
    try:
        return subprocess.run(["adb", *a], capture_output=True, text=True, timeout=timeout).stdout
    except subprocess.TimeoutExpired:
        return ""


def shot(name):
    data = subprocess.run(["adb", "exec-out", "screencap", "-p"], capture_output=True, timeout=60).stdout
    with open(os.path.join(OUT, name + ".png"), "wb") as f:
        f.write(data)
    say("picture", name, len(data))


def nodes(save=None):
    adb("shell", "uiautomator", "dump", "/sdcard/ui.xml")
    x = adb("shell", "cat", "/sdcard/ui.xml")
    if save:
        with open(os.path.join(OUT, save + ".xml"), "w", encoding="utf-8") as f:
            f.write(x)
    try:
        root = ET.fromstring(x[x.index("<"):])
    except (ValueError, ET.ParseError):
        return []
    out = []
    for n in root.iter("node"):
        b = [int(v) for v in re.findall(r"\d+", n.get("bounds", ""))]
        if len(b) == 4:
            out.append((n.get("text", ""), n.get("content-desc", ""), b))
    return out


def find(pattern, ns=None):
    for text, desc, b in (ns if ns is not None else nodes()):
        if re.search(pattern, text) or re.search(pattern, desc):
            return text or desc, b
    return None


def tap_at(b):
    adb("shell", "input", "tap", str((b[0] + b[2]) // 2), str((b[1] + b[3]) // 2))


def tap(pattern, wait=8, save=None):
    end = time.time() + wait
    while time.time() < end:
        hit = find(pattern, nodes(save))
        if hit:
            tap_at(hit[1])
            say("tap", pattern, "->", hit[0])
            return True
        time.sleep(0.8)
    say("not found", pattern)
    return False


def dismiss():
    """Closes the "download complete" window (and asks it not to come back)."""
    for _ in range(4):
        ns = nodes()
        if not find(r"^اكتمل التحميل$|^Download complete$", ns):
            return
        box = find(r"لا تظهر هذا مرة أخرى|Don't show this again", ns)
        if box:
            tap_at(box[1])
            time.sleep(0.4)
        close = find(r"^(إغلاق|Close)$", nodes())
        if close:
            tap_at(close[1])
            say("closed the complete window")
        time.sleep(0.8)


def share(url):
    adb("shell", "am", "start", "-a", "android.intent.action.SEND", "-t", "text/plain",
        "--es", "android.intent.extra.TEXT", url, "-n", APP)


def back():
    adb("shell", "input", "keyevent", "4")
    time.sleep(1.5)


def demo(command, **kw):
    args = ["shell", "am", "broadcast", "-a", "com.android.systemui.demo", "-e", "command", command]
    for k, v in kw.items():
        args += ["-e", k, v]
    adb(*args)


def clean_bar():
    adb("shell", "settings", "put", "global", "sysui_demo_allowed", "1")
    demo("enter")
    demo("clock", hhmm="1200")
    demo("battery", level="100", plugged="false")
    demo("network", wifi="show", level="4")
    demo("network", mobile="show", datatype="none", level="4")
    demo("notifications", visible="false")


def app():
    adb("shell", "am", "start", "-n", APP)
    time.sleep(3)


def tap_xy(x, y, why=""):
    adb("shell", "input", "tap", str(x), str(y))
    say("tap", x, y, why)


def reachable(url):
    """True when the address answers with a file (so the pictures show downloads, not errors)."""
    import urllib.request
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            size = int(r.headers.get("Content-Length") or 0)
            ok = r.status == 200 and size > 2_000_000
            say("check", url, r.status, size, ok)
            return ok
    except Exception as e:
        say("check", url, "failed", e)
        return False


# settings of the app for the pictures: no add window (downloads start at once), no tips, no "complete" window
uid = adb("shell", "stat", "-c", "%u:%g", "/data/data/com.abdo.barq").strip()
prefs = ('<?xml version="1.0" encoding="utf-8" standalone="yes" ?>\n<map>\n'
         '<boolean name="showTips" value="false" />\n<boolean name="showComplete" value="false" />\n'
         '<boolean name="showAddDialog" value="false" />\n<boolean name="startNow" value="true" />\n'
         '<int name="maxParallel" value="4" />\n<int name="defConn" value="16" />\n'
         '<boolean name="soundDone" value="false" />\n<boolean name="vibrate" value="false" />\n</map>\n')
with open("barq.xml", "w", encoding="utf-8") as f:
    f.write(prefs)
adb("shell", "am", "force-stop", "com.abdo.barq")
adb("shell", "mkdir", "-p", "/data/data/com.abdo.barq/shared_prefs")
adb("push", "barq.xml", "/data/data/com.abdo.barq/shared_prefs/barq.xml")
adb("shell", "chown", uid, "/data/data/com.abdo.barq/shared_prefs", "/data/data/com.abdo.barq/shared_prefs/barq.xml")
adb("shell", "chmod", "660", "/data/data/com.abdo.barq/shared_prefs/barq.xml")
say("prefs for", uid)

clean_bar()
app()
time.sleep(5)
shot("01-start")
nodes("01-start")
candidates = [
    "https://archive.org/download/BigBuckBunny_124/Content/big_buck_bunny_720p_surround.mp4",
    "https://download.blender.org/demo/movies/BBB/bbb_sunflower_1080p_30fps_normal.mp4",
    "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip",
    "https://github.com/Abdozakaria222/BarqDownload/releases/download/windows/BarqDownload-Setup.exe",
    "https://download.blender.org/release/Blender4.2/blender-4.2.0-windows-x64.msi",
    "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe",
    "https://www.soundhelix.com/examples/mp3/SoundHelix-Song-1.mp3",
]
urls = [u for u in candidates if reachable(u)]
for u in urls:
    share(u)
    time.sleep(2.0)
app()
for k in range(5):
    time.sleep(1.6)
    clean_bar()
    shot(f"03-list-{k}")
# the first download's own page (its parts and connections)
tap_xy(560, 420, "first download")
time.sleep(2.5)
shot("04-details")
time.sleep(2.5)
shot("04-details-b")
nodes("04-details")
back()
time.sleep(1)

# the downloads go on after leaving the app: the notifications
adb("shell", "input", "keyevent", "3")
time.sleep(2)
adb("shell", "cmd", "statusbar", "expand-notifications")
time.sleep(2.5)
shot("05-notifications")
time.sleep(4)
shot("05-notifications-b")
adb("shell", "cmd", "statusbar", "collapse")
time.sleep(1)
app()

adb("shell", "cmd", "uimode", "night", "yes")
time.sleep(5)
clean_bar()
shot("06-list-dark")
tap_xy(1003, 170, "menu")
time.sleep(1.5)
shot("07-drawer-dark")
back()
adb("shell", "cmd", "uimode", "night", "no")
time.sleep(5)
clean_bar()
shot("08-list-light")
tap_xy(1003, 170, "menu")
time.sleep(1.5)
shot("09-drawer")
back()

# the browser of the app, on a page with a video: start the video so the app sees it
adb("shell", "am", "start", "-n", "com.abdo.barq/.ui.BrowserActivity", "--es", "url",
    "https://commons.wikimedia.org/wiki/File:Big_Buck_Bunny_4K.webm")
time.sleep(14)
clean_bar()
shot("13-browser-0")
tap_xy(540, 1120, "play the video")
time.sleep(8)
shot("13-browser-0-play")
time.sleep(5)
shot("13-browser-0-play-b")
back()
back()
for k, page in enumerate(("https://archive.org/download/BigBuckBunny_124/Content/big_buck_bunny_720p_surround.mp4",
                          "https://test-videos.co.uk/vids/bigbuckbunny/mp4/h264/1080/Big_Buck_Bunny_1080_10s_30MB.mp4"), 1):
    adb("shell", "am", "start", "-n", "com.abdo.barq/.ui.BrowserActivity", "--es", "url", page)
    time.sleep(12)
    clean_bar()
    shot(f"13-browser-{k}")
    back()
    back()
app()
time.sleep(2)
clean_bar()
shot("14-end")
