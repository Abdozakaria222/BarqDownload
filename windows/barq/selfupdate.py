"""Updates of the program: version.json of the official release is checked at start and every 6 hours.
A newer version is downloaded, its SHA-256 is checked, and its setup is run silently; the program opens again
after it. Only a copy installed with the setup can update itself."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile

from . import config, net, winsys

VERSION_URL = f"https://github.com/{config.GITHUB_REPO}/releases/download/{config.RELEASE_TAG}/version.json"


def parse_version(v):
    out = []
    for p in str(v or "0").strip().lstrip("v").split("."):
        num = "".join(ch for ch in p if ch.isdigit())
        out.append(int(num or 0))
    while len(out) < 3:
        out.append(0)
    return tuple(out)


def newer(a, b):
    return parse_version(a) > parse_version(b)


def fetch_info(cfg):
    r = net.open_url(net.Req(VERSION_URL), cfg)
    try:
        if r.status != 200:
            raise net.HttpError(r.status, f"HTTP {r.status}")
        data = r.read(256 * 1024)
    finally:
        r.close()
    info = json.loads(data.decode("utf-8"))
    if not isinstance(info, dict) or "version" not in info:
        raise ValueError("version.json is not valid")
    return info


def download_setup(cfg, info, progress=lambda done, total: None, cancelled=lambda: False):
    url = info.get("url") or ""
    want = (info.get("sha256") or "").lower()
    if not url.lower().startswith(f"https://github.com/{config.GITHUB_REPO}/".lower()) or len(want) != 64:
        raise ValueError("the update information is not from the official page")
    path = os.path.join(tempfile.gettempdir(), f"BarqDownload-Setup-{info['version']}.exe")
    r = net.open_url(net.Req(url), cfg)
    h = hashlib.sha256()
    try:
        if r.status != 200:
            raise net.HttpError(r.status, f"HTTP {r.status}")
        total = int(r.header("Content-Length") or 0)
        done = 0
        with open(path + ".part", "wb") as f:
            while True:
                if cancelled():
                    raise IOError("cancelled")
                c = r.read(256 * 1024)
                if not c:
                    break
                f.write(c)
                h.update(c)
                done += len(c)
                progress(done, total)
    finally:
        r.close()
    if h.hexdigest() != want:
        os.remove(path + ".part")
        raise IOError("the downloaded update does not match its SHA-256, so it was not installed")
    os.replace(path + ".part", path)
    return path


def run_setup(path):
    """Starts the setup silently; it closes the program and opens it again when it is done."""
    flags = 0x00000008 | 0x00000200 if config.IS_WIN else 0   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([path, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", "/RELAUNCH"],
                     close_fds=True, creationflags=flags)


def can_update_itself():
    return winsys.installed_with_setup()
