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


def drawer_tap(pattern):
    """Opens the side menu, scrolls it until the entry shows, and taps it."""
    if not tap(r"^القائمة$|^Menu$", wait=5):
        return False
    time.sleep(1.2)
    for _ in range(5):
        hit = find(pattern)
        if hit and 150 < hit[1][1] and hit[1][3] < 2120:
            tap_at(hit[1])
            say("tap", pattern, "->", hit[0])
            time.sleep(2.5)
            return True
        adb("shell", "input", "swipe", "600", "1800", "600", "800", "500")
        time.sleep(1)
    say("not found", pattern)
    back()
    return False


def app():
    adb("shell", "am", "start", "-n", APP)
    time.sleep(3)


# a clean status bar for the pictures
adb("shell", "settings", "put", "global", "sysui_demo_allowed", "1")
demo("enter")
demo("clock", hhmm="1200")
demo("battery", level="100", plugged="false")
demo("network", wifi="show", level="4")
demo("network", mobile="show", datatype="none", level="4")
demo("notifications", visible="false")

app()
time.sleep(5)
shot("01-start")
urls = [
    "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip",
    "https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/TearsOfSteel.mp4",
    "https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/BigBuckBunny.mp4",
    "https://github.com/Abdozakaria222/BarqDownload/releases/download/windows/BarqDownload-Setup.exe",
    "https://www.soundhelix.com/examples/mp3/SoundHelix-Song-1.mp3",
]
for i, u in enumerate(urls):
    share(u)
    time.sleep(2.5)
    if i == 1:
        shot("02-add")
        nodes("02-add")
    tap(r"^(بدء التحميل|Start Download)$", wait=10)
    time.sleep(0.8)
for k in range(4):
    time.sleep(1.5)
    dismiss()
    shot(f"03-list-{k}")
nodes("03-list")
hit = find(r"TearsOfSteel|BigBuckBunny|ffmpeg")
if hit:
    tap_at(hit[1])
    time.sleep(2.5)
    dismiss()
    shot("04-details")
    nodes("04-details")
    time.sleep(2)
    shot("04-details-b")
    back()

# the downloads go on after leaving the app: the notifications
adb("shell", "input", "keyevent", "3")
time.sleep(2)
adb("shell", "cmd", "statusbar", "expand-notifications")
time.sleep(2.5)
shot("05-notifications")
nodes("05-notifications")
adb("shell", "cmd", "statusbar", "collapse")
time.sleep(1)
app()
dismiss()

adb("shell", "cmd", "uimode", "night", "yes")
time.sleep(5)
dismiss()
shot("06-list-dark")
if tap(r"^القائمة$|^Menu$", wait=5):
    time.sleep(1.5)
    shot("07-drawer-dark")
    back()
adb("shell", "cmd", "uimode", "night", "no")
time.sleep(5)
dismiss()
shot("08-list-light")
if tap(r"^القائمة$|^Menu$", wait=5):
    time.sleep(1.5)
    shot("09-drawer")
    nodes("09-drawer")
    back()
for name, pattern in (("10-settings", r"^(الخيارات|Options)$"), ("11-grabber", r"^(جامع الملفات من المواقع|Site Grabber)$"),
                      ("12-queues", r"^(تعديل القائمة / الجدولة…|Edit queue / schedule…)$")):
    if drawer_tap(pattern):
        dismiss()
        shot(name)
        nodes(name)
        if name == "10-settings":
            adb("shell", "input", "swipe", "540", "1800", "540", "700", "500")
            time.sleep(1.2)
            shot(name + "-b")
        back()
        app()
        dismiss()

# the browser of the app, on a page with a video
for k, page in enumerate(("https://commons.wikimedia.org/wiki/File:Big_Buck_Bunny_4K.webm",
                          "https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/BigBuckBunny.mp4")):
    adb("shell", "am", "start", "-n", "com.abdo.barq/.ui.BrowserActivity", "--es", "url", page)
    time.sleep(14)
    shot(f"13-browser-{k}")
    nodes(f"13-browser-{k}")
    if tap(r"تحميل هذا الفيديو|Download this video", wait=4):
        time.sleep(2.5)
        shot(f"13-browser-{k}-media")
        nodes(f"13-browser-{k}-media")
        back()
    back()
    back()
app()
dismiss()
shot("14-end")
