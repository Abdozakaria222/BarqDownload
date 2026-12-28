"""Pictures of the Android app for the promo, on the emulator of GitHub Actions: it adds a few real downloads
and takes pictures of the list, the details of a download, the browser and the settings, in Arabic."""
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


def tap(pattern, wait=10, save=None):
    end = time.time() + wait
    while time.time() < end:
        for text, desc, b in nodes(save):
            if re.search(pattern, text) or re.search(pattern, desc):
                adb("shell", "input", "tap", str((b[0] + b[2]) // 2), str((b[1] + b[3]) // 2))
                say("tap", pattern, "->", text or desc)
                return True
        time.sleep(1)
    say("not found", pattern)
    return False


def share(url):
    adb("shell", "am", "start", "-a", "android.intent.action.SEND", "-t", "text/plain",
        "--es", "android.intent.extra.TEXT", url, "-n", APP)


adb("shell", "am", "start", "-n", APP)
time.sleep(8)
nodes("01-start")
shot("01-start")
urls = [
    "https://download.blender.org/peach/bigbuckbunny_movies/big_buck_bunny_1080p_h264.mov",
    "https://github.com/Abdozakaria222/BarqDownload/releases/download/windows/BarqDownload-Setup.exe",
    "https://download.blender.org/durian/movies/Sintel.2010.1080p.mkv",
    "https://github.com/Abdozakaria222/BarqDownload/releases/download/latest/BarqDownload-arm64-v8a.apk",
]
for i, u in enumerate(urls):
    share(u)
    time.sleep(4)
    if i == 0:
        nodes("02-add")
        shot("02-add")
    tap(r"^(بدء التحميل|Start Download)$", wait=12)
    time.sleep(2)
for k in range(3):
    time.sleep(3)
    shot(f"03-list-{k}")
nodes("03-list")
if tap(r"big_buck_bunny|Sintel", wait=6):
    time.sleep(3)
    nodes("04-details")
    shot("04-details")
    time.sleep(3)
    shot("04-details-b")
    adb("shell", "input", "keyevent", "4")
    time.sleep(2)
adb("shell", "cmd", "uimode", "night", "yes")
time.sleep(5)
shot("05-list-dark")
adb("shell", "cmd", "uimode", "night", "no")
time.sleep(5)
for name, pattern in (("06-browser", r"المتصفح|Browser"), ("07-settings", r"الإعدادات|الخيارات|Settings|Options")):
    if tap(pattern, wait=6, save=name + "-before"):
        time.sleep(4)
        nodes(name)
        shot(name)
        adb("shell", "input", "keyevent", "4")
        time.sleep(2)
nodes("08-end")
shot("08-end")
