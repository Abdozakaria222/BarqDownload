"""Gets the helper programs for the setup: yt-dlp (checked with its SHA2-256SUMS), FFmpeg, Deno and QuickJS
(yt-dlp runs YouTube's checks in Deno; QuickJS is the small engine it falls back on)."""
import hashlib
import io
import json
import os
import shutil
import sys
import urllib.request
import zipfile

OUT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "tools")
UA = {"User-Agent": "BarqDownload-build"}


def get(url, limit=700 * 1024 * 1024):
    headers = dict(UA)
    token = os.environ.get("GITHUB_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        headers["Authorization"] = "Bearer " + token
    last = None
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=300) as r:
                return r.read(limit)
        except Exception as e:  # noqa
            last = e
            import time
            time.sleep(5 * (attempt + 1))
    raise last


def main():
    os.makedirs(OUT, exist_ok=True)
    sums = get("https://github.com/yt-dlp/yt-dlp/releases/latest/download/SHA2-256SUMS").decode()
    want = next(l.split()[0] for l in sums.splitlines() if l.split()[-1].lstrip("*") == "yt-dlp_win.zip")
    data = get("https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp_win.zip")
    if hashlib.sha256(data).hexdigest() != want:
        raise SystemExit("yt-dlp_win.zip does not match its SHA-256")
    d = os.path.join(OUT, "yt-dlp")
    shutil.rmtree(d, ignore_errors=True)
    tmp = os.path.join(OUT, "yt-dlp.tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        z.extractall(tmp)
    root = next(r for r, _d, f in os.walk(tmp) if "yt-dlp.exe" in f)
    shutil.move(root, d)
    shutil.rmtree(tmp, ignore_errors=True)
    with open(os.path.join(d, "current.txt"), "w") as f:
        f.write(want)
    print("yt-dlp", os.listdir(d)[:5])

    data = get("https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        name = next(n for n in z.namelist() if n.endswith("/bin/ffmpeg.exe"))
        with z.open(name) as src, open(os.path.join(OUT, "ffmpeg.exe"), "wb") as dst:
            shutil.copyfileobj(src, dst)
    print("ffmpeg", os.path.getsize(os.path.join(OUT, "ffmpeg.exe")))

    rel = json.loads(get("https://api.github.com/repos/quickjs-ng/quickjs/releases/latest"))
    asset = next(a for a in rel["assets"] if a["name"] == "qjs-windows-x86_64.exe")
    data = get(asset["browser_download_url"])
    digest = (asset.get("digest") or "").lower()
    if digest.startswith("sha256:") and hashlib.sha256(data).hexdigest() != digest[7:]:
        raise SystemExit("qjs.exe does not match its SHA-256")
    with open(os.path.join(OUT, "qjs.exe"), "wb") as f:
        f.write(data)
    print("qjs", rel.get("tag_name"), len(data))

    rel = json.loads(get("https://api.github.com/repos/denoland/deno/releases/latest"))
    name = "deno-x86_64-pc-windows-msvc.zip"
    asset = next(a for a in rel["assets"] if a["name"] == name)
    data = get(asset["browser_download_url"])
    digest = (asset.get("digest") or "").lower()
    if digest.startswith("sha256:"):
        want = digest[7:]
    else:
        sums = next(a for a in rel["assets"] if a["name"] == name + ".sha256sum")
        want = get(sums["browser_download_url"]).decode().split()[0].lower()
    if hashlib.sha256(data).hexdigest() != want:
        raise SystemExit("deno does not match its SHA-256")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        with z.open("deno.exe") as src, open(os.path.join(OUT, "deno.exe"), "wb") as dst:
            shutil.copyfileobj(src, dst)
    print("deno", rel.get("tag_name"), len(data), os.path.getsize(os.path.join(OUT, "deno.exe")))


if __name__ == "__main__":
    main()
