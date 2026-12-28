"""Small helpers: sizes and times, file names, file types, batch patterns, .ef2 lists, checksums, magnets."""
import hashlib
import os
import re
import urllib.parse

# ---------------------------------------------------------------- formatting

def fmt_size(b):
    if b is None or b < 0:
        return ""
    if b < 1024:
        return f"{b} B"
    v = float(b)
    for unit in ("KB", "MB", "GB", "TB"):
        v /= 1024.0
        if v < 1024 or unit == "TB":
            if v >= 100:
                return f"{v:.0f} {unit}"
            if v >= 10:
                return f"{v:.1f} {unit}"
            return f"{v:.2f} {unit}"
    return f"{b} B"


def fmt_speed(bps):
    if not bps or bps <= 0:
        return ""
    if bps >= 1024 * 1024:
        return f"{bps / 1048576:.2f} MB/s"
    return f"{bps / 1024:.1f} KB/s"


def fmt_eta(sec):
    if sec is None or sec < 0:
        return ""
    sec = int(sec)
    d, rem = divmod(sec, 86400)
    h, rem = divmod(rem, 3600)
    m, s = divmod(rem, 60)
    if d:
        return f"{d}d {h:02d}:{m:02d}:{s:02d}"
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def fmt_hms(sec):
    sec = max(0, int(round(sec or 0)))
    return f"{sec // 3600:02d}:{(sec % 3600) // 60:02d}:{sec % 60:02d}"


def parse_hms(text):
    parts = [p.strip() for p in (text or "").strip().split(":")]
    if not parts or len(parts) > 3 or any(p == "" for p in parts):
        return None
    try:
        total = 0.0
        for p in parts:
            total = total * 60 + float(p)
        return total
    except ValueError:
        return None

# ---------------------------------------------------------------- names

_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def sanitize(name, fallback="download"):
    n = _BAD.sub("_", name or "").strip().strip(".")
    if not n:
        n = fallback
    if os.path.splitext(n)[0].upper() in _RESERVED:
        n = "_" + n
    while len(n.encode("utf-8")) > 200:
        base, ext = os.path.splitext(n)
        base = base[: max(1, len(base) - max(1, len(base) // 10))]
        n = base + ext
    return n


def ext_of(name):
    i = (name or "").rfind(".")
    if i <= 0 or i == len(name) - 1:
        return ""
    e = name[i + 1:].lower()
    return e[:10] if re.fullmatch(r"[a-z0-9]+", e) else ""


def base_of(name):
    e = ext_of(name)
    return name[: -(len(e) + 1)] if e else name


def name_from_url(url):
    path = url.split("#")[0].split("?")[0]
    if "://" in path:
        path = path.split("://", 1)[1]
        path = path.split("/", 1)[1] if "/" in path else ""
    last = path.rstrip("/").split("/")[-1] if path else ""
    try:
        last = urllib.parse.unquote(last)
    except Exception:
        pass
    if last.strip():
        return sanitize(last)
    host = url.split("://", 1)[-1].split("/")[0].split(":")[0]
    return sanitize(f"{host}.html" if host else "index.html")


def unique_name(folder, name, taken=lambda n: False):
    if not os.path.exists(os.path.join(folder, name)) and not taken(name):
        return name
    base, e = base_of(name), ext_of(name)
    i = 2
    while True:
        n = f"{base} ({i}).{e}" if e else f"{base} ({i})"
        if not os.path.exists(os.path.join(folder, n)) and not taken(n):
            return n
        i += 1


MIME_EXT = {
    "application/pdf": "pdf", "application/zip": "zip", "application/x-rar-compressed": "rar", "application/vnd.rar": "rar",
    "application/x-7z-compressed": "7z", "application/vnd.android.package-archive": "apk", "video/mp4": "mp4",
    "video/webm": "webm", "video/x-matroska": "mkv", "audio/mpeg": "mp3", "audio/mp4": "m4a", "image/jpeg": "jpg",
    "image/png": "png", "image/gif": "gif", "image/webp": "webp", "text/html": "html", "text/plain": "txt",
    "application/json": "json", "application/x-bittorrent": "torrent", "application/msword": "doc",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.ms-excel": "xls", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
    "application/x-msdownload": "exe", "application/x-msi": "msi", "application/x-iso9660-image": "iso",
}


def with_ext_from_mime(name, mime):
    if ext_of(name) or not mime:
        return name
    e = MIME_EXT.get(mime)
    return f"{name}.{e}" if e else name

# ---------------------------------------------------------------- file types

IMAGE = "jpg jpeg png gif webp bmp svg tif tiff ico heic".split()
VIDEO = "mp4 mkv avi mov wmv flv webm m4v ts 3gp mpg mpeg".split()
AUDIO = "mp3 wav flac aac ogg m4a wma opus".split()
ARCHIVE = "zip rar 7z tar gz tgz bz2 xz iso exe msi apk dmg".split()
DOCUMENT = "pdf doc docx xls xlsx ppt pptx txt epub".split()
PAGE = {"", "html", "htm", "php", "asp", "aspx", "jsp", "shtml", "xhtml", "cfm", "cgi"}
STREAM = {"m3u8", "mpd", "f4m"}


def ext_of_url(url):
    return ext_of(url.split("#")[0].split("?")[0].rstrip("/").split("/")[-1])


def group_of(ext):
    """0 page, 1 image, 2 video, 3 audio, 4 archive/program, 5 document, 6 other file"""
    if ext in PAGE:
        return 0
    if ext in IMAGE:
        return 1
    if ext in VIDEO or ext in STREAM:
        return 2
    if ext in AUDIO:
        return 3
    if ext in ARCHIVE:
        return 4
    if ext in DOCUMENT:
        return 5
    return 6


def default_categories():
    """The six categories of the program (Downloads\\<name> when sorting is on)."""
    return [
        {"id": "compressed", "name": "Compressed", "exts": "zip rar 7z arj bz2 cab gz gzip iso lzh lzma tar tgz xz z zst", "sites": "", "dir": "", "builtin": True},
        {"id": "documents", "name": "Documents", "exts": "doc docx pdf pps ppt pptx xls xlsx odt ods odp txt rtf epub csv", "sites": "", "dir": "", "builtin": True},
        {"id": "music", "name": "Music", "exts": "mp3 wav flac aac ogg m4a wma opus aif aiff mid", "sites": "", "dir": "", "builtin": True},
        {"id": "programs", "name": "Programs", "exts": "exe msi msix msu apk apks xapk dmg pkg deb rpm bat cmd jar", "sites": "", "dir": "", "builtin": True},
        {"id": "video", "name": "Video", "exts": "mp4 mkv avi mov wmv flv webm m4v ts 3gp mpg mpeg ogv", "sites": "", "dir": "", "builtin": True},
        {"id": "images", "name": "Images", "exts": "jpg jpeg png gif webp bmp svg tif tiff ico heic avif", "sites": "", "dir": "", "builtin": True},
    ]


def _split_words(text):
    return [w.strip().lstrip(".").lower() for w in re.split(r"[\s,;]+", text or "") if w.strip()]


def site_matches(host, pattern):
    h = host.lower()
    if h.startswith("www."):
        h = h[4:]
    p = pattern.lower().replace("http://", "").replace("https://", "").split("/")[0]
    if p.startswith("www."):
        p = p[4:]
    if p.startswith("*."):
        return h.endswith(p[1:]) or h == p[2:]
    return h == p or h.endswith("." + p)


def host_of(url):
    u = url.split("://", 1)[-1]
    return u.split("/")[0].split(":")[0].split("@")[-1].lower()


def detect_category(cats, file_name, url, referer=None):
    """Sites of a category win, then file types. Returns a category id or '' (main folder)."""
    hosts = [host_of(url)] + ([host_of(referer)] if referer else [])
    for c in cats:
        for s in _split_words(c.get("sites", "")):
            if any(site_matches(h, s) for h in hosts if h):
                return c["id"]
    e = ext_of(file_name)
    if not e:
        return ""
    for c in cats:
        if not c.get("builtin") and e in _split_words(c.get("exts", "")):
            return c["id"]
    for c in cats:
        if e in _split_words(c.get("exts", "")):
            return c["id"]
    return ""

# ---------------------------------------------------------------- batch and lists

LINK_RX = re.compile(r"(?i)\b(?:https?|ftps?|magnet):[^\s<>\"']+")


def links_from_text(text):
    out = []
    for m in LINK_RX.finditer(text or ""):
        v = m.group(0).rstrip(")],.;")
        if v not in out:
            out.append(v)
    return out


def expand_pattern(pattern, a, b, width=1, letters=False, limit=10000):
    """'https://site.com/img*.jpg' from a to b; width pads numbers with zeros (3 → 001)."""
    if "*" not in pattern:
        return []
    out = []
    if letters:
        a = (a or "a").strip()[:1].lower() or "a"
        b = (b or "z").strip()[:1].lower() or "z"
        if not ("a" <= a <= "z" and "a" <= b <= "z"):
            return []
        lo, hi = sorted((a, b))
        for c in range(ord(lo), ord(hi) + 1):
            out.append(pattern.replace("*", chr(c)))
        return out
    try:
        x, y = int(str(a).strip()), int(str(b).strip())
    except ValueError:
        return []
    lo, hi = sorted((x, y))
    for i in range(lo, hi + 1):
        if len(out) >= limit:
            break
        out.append(pattern.replace("*", str(i).zfill(max(0, min(12, width)))))
    return out


def ef2_export(items):
    """IDM-compatible .ef2 download list."""
    lines = []
    for it in items:
        lines.append("<")
        lines.append(it.url)
        if it.referer:
            lines.append(f"referer: {it.referer}")
        if it.user_agent:
            lines.append(f"User-Agent: {it.user_agent}")
        if it.file_name:
            lines.append(f"filename: {it.file_name}")
        if it.description:
            lines.append("description: " + it.description.replace("\n", " "))
        lines.append(">")
    return "\r\n".join(lines) + "\r\n"


def ef2_parse(text):
    out = []
    lines = [l.strip() for l in (text or "").splitlines()]
    i = 0
    while i < len(lines):
        if lines[i] == "<":
            e = {"url": None, "referer": None, "user_agent": None, "file_name": None, "description": None}
            i += 1
            while i < len(lines) and lines[i] != ">":
                l = lines[i]
                key = l.split(":", 1)[0].lower()
                if e["url"] is None and re.match(r"(?i)^(https?|ftps?)://", l):
                    e["url"] = l
                elif e["url"] is None and l.lower().startswith("magnet:"):
                    e["url"] = l
                elif key == "referer":
                    e["referer"] = l.split(":", 1)[1].strip()
                elif key == "user-agent":
                    e["user_agent"] = l.split(":", 1)[1].strip()
                elif key == "filename":
                    e["file_name"] = l.split(":", 1)[1].strip()
                elif key == "description":
                    e["description"] = l.split(":", 1)[1].strip()
                i += 1
            if e["url"]:
                out.append(e)
        i += 1
    if not out:
        out = [{"url": u, "referer": None, "user_agent": None, "file_name": None, "description": None} for u in links_from_text(text)]
    return out

# ---------------------------------------------------------------- checksum

def algo_for(expected):
    n = len((expected or "").strip())
    return {32: "md5", 40: "sha1"}.get(n, "sha256")


def file_hash(path, algo="sha256", progress=None, cancelled=lambda: False):
    h = hashlib.new(algo)
    total = max(1, os.path.getsize(path))
    done = 0
    with open(path, "rb") as f:
        while True:
            if cancelled():
                return None
            b = f.read(1 << 20)
            if not b:
                break
            h.update(b)
            done += len(b)
            if progress:
                progress(done / total)
    return h.hexdigest()

# ---------------------------------------------------------------- magnets and Google Drive

PUBLIC_TRACKERS = [
    "udp://tracker.opentrackr.org:1337/announce",
    "udp://open.stealth.si:80/announce",
    "udp://tracker.torrent.eu.org:451/announce",
    "udp://exodus.desync.com:6969/announce",
    "udp://tracker.openbittorrent.com:6969/announce",
    "http://tracker.opentrackr.org:1337/announce",
]


def magnet_hash(magnet):
    m = re.search(r"xt=urn:btih:([0-9a-zA-Z]{32,40})", magnet or "")
    if not m:
        return None
    h = m.group(1)
    if len(h) == 40:
        return h.lower()
    import base64
    try:
        return base64.b32decode(h.upper()).hex()
    except Exception:
        return None


def magnet_name(magnet):
    m = re.search(r"[?&]dn=([^&]+)", magnet or "")
    return urllib.parse.unquote_plus(m.group(1)) if m else None


_GD = [re.compile(p) for p in (
    r"drive\.google\.com/file/d/([\w-]{10,})",
    r"drive\.google\.com/(?:open|uc)\?(?:.*&)?id=([\w-]{10,})",
    r"docs\.google\.com/uc\?(?:.*&)?id=([\w-]{10,})",
    r"drive\.usercontent\.google\.com/download\?(?:.*&)?id=([\w-]{10,})",
)]


def gdrive_id(url):
    for rx in _GD:
        m = rx.search(url or "")
        if m:
            return m.group(1)
    return None


def gdrive_direct(url):
    i = gdrive_id(url)
    if not i or ("drive.usercontent.google.com" in url and "uuid=" in url):
        return url
    return f"https://drive.usercontent.google.com/download?id={i}&export=download&confirm=t"


def gdrive_from_warning(html):
    m = re.search(r'<form[^>]+id="download-form"[^>]*action="([^"]+)"(.*?)</form>', html or "", re.S | re.I)
    if not m:
        return None
    action = m.group(1).replace("&amp;", "&")
    params = re.findall(r'<input[^>]+type="hidden"[^>]+name="([^"]+)"[^>]+value="([^"]*)"', m.group(2), re.I)
    q = "&".join(f"{k}={urllib.parse.quote(v.replace('&amp;', '&'))}" for k, v in params)
    return f"{action}?{q}" if q else action
