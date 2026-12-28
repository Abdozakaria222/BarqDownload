"""Site Grabber: explores a web site from a start page and collects the addresses of its files."""
import html
import html.parser
import queue
import re
import threading
import urllib.parse

from . import net, util

PAGE_EXTS = {"html", "htm", "php", "asp", "aspx", "jsp", "cfm", "shtml", "xhtml", ""}
_EXTS = "|".join(sorted(set(util.IMAGE + util.VIDEO + util.AUDIO + util.ARCHIVE + util.DOCUMENT), key=len, reverse=True))
URL_IN_TEXT = re.compile(r"(?i)(?:https?:)?//[^\s\"'<>()\\]+|(?<![\w/])[\w\-./%]+\.(?:" + _EXTS + r")(?:\?[^\s\"'<>]*)?")


class _Parser(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []          # (url, text, tag)
        self.base = None
        self._a = None
        self._text = []
        self.scripts = 0

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "base" and a.get("href"):
            self.base = a["href"]
        if tag == "script":
            self.scripts += 1
        if tag == "a" and a.get("href"):
            self._a = a["href"]
            self._text = []
        for key in ("href", "src", "data-src", "data-original", "data-href", "data-url", "data-file", "poster", "data-lazy-src", "content", "value", "action"):
            v = a.get(key)
            if v and not (tag == "a" and key == "href"):
                if key in ("content", "value") and "/" not in v:
                    continue
                self.links.append((v, a.get("alt") or a.get("title") or "", tag))
        for key in ("srcset", "data-srcset"):
            for part in (a.get(key) or "").split(","):
                u = part.strip().split(" ")[0]
                if u:
                    self.links.append((u, a.get("alt") or "", tag))
        for key in ("onclick", "style", "data-config", "data-setup"):
            for m in URL_IN_TEXT.finditer(a.get(key) or ""):
                self.links.append((m.group(0), "", tag))

    def handle_data(self, data):
        if self._a is not None:
            self._text.append(data)
        for m in URL_IN_TEXT.finditer(data):
            if m.group(0).startswith(("http", "//")):
                self.links.append((m.group(0), "", "text"))

    def handle_endtag(self, tag):
        if tag == "a" and self._a is not None:
            self.links.append((self._a, " ".join("".join(self._text).split()), "a"))
            self._a = None


def classify(url):
    e = util.ext_of_url(url)
    return util.group_of(e), e


class Grabber:
    """kinds: set of groups (1..6) or custom extensions; levels: how deep to follow pages."""

    def __init__(self, cfg, start, groups=None, exts=None, levels=1, parallel=4, other_sites=False, no_parent=True,
                 cookies=None, on_progress=None, on_file=None, on_done=None):
        self.cfg = cfg
        self.start_url = start.strip()
        self.groups = set(groups or [])
        self.exts = {x.lower().lstrip(".") for x in (exts or [])}
        self.levels = max(0, int(levels))
        self.parallel = max(1, min(16, int(parallel)))
        self.other_sites = other_sites
        self.no_parent = no_parent
        self.cookies = cookies
        self.on_progress = on_progress or (lambda *a: None)
        self.on_file = on_file or (lambda f: None)
        self.on_done = on_done or (lambda *a: None)
        self.stopped = False
        self.pages_seen = set()
        self.files_seen = set()
        self.explored = 0
        self.refused = 0
        self.found = 0
        self.script_page = False
        self.lock = threading.Lock()
        u = urllib.parse.urlsplit(self.start_url)
        self.host = (u.hostname or "").lower()
        path = u.path or "/"
        self.root = path if path.endswith("/") else path.rsplit("/", 1)[0] + "/"

    def stop(self):
        self.stopped = True

    def wanted(self, group, ext):
        if self.exts:
            return ext in self.exts
        if not self.groups:
            return group != 0
        return group in self.groups

    def _same_site(self, url):
        h = (urllib.parse.urlsplit(url).hostname or "").lower()
        return h == self.host or h.endswith("." + self.host) or self.host.endswith("." + h)

    def _inside(self, url):
        if not self.no_parent:
            return True
        u = urllib.parse.urlsplit(url)
        return (u.hostname or "").lower() != self.host or (u.path or "/").startswith(self.root)

    def run(self):
        threading.Thread(target=self._run, daemon=True, name="grabber").start()

    def _run(self):
        q = queue.Queue()
        q.put((self.start_url, 0, None))
        self.pages_seen.add(self.start_url.split("#")[0])
        pending = [1]
        unknown = []
        cv = threading.Condition()

        def worker():
            while not self.stopped:
                try:
                    url, level, ref = q.get(timeout=0.3)
                except queue.Empty:
                    with cv:
                        if pending[0] == 0:
                            return
                    continue
                try:
                    self._page(url, level, ref, q, pending, cv, unknown)
                finally:
                    with cv:
                        pending[0] -= 1
                    self.on_progress(self.explored, len(self.pages_seen), self.found, False, self.refused)

        threads = [threading.Thread(target=worker, daemon=True) for _ in range(self.parallel)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        # addresses without a file name: ask the server what they are
        left = len(unknown)
        for url, text, ref in unknown:
            if self.stopped:
                break
            self.on_progress(self.explored, len(self.pages_seen), self.found, False, self.refused, left)
            left -= 1
            try:
                info = net.probe(net.Req(url, referer=ref, cookies=self.cookies), self.cfg)
            except Exception:
                continue
            if info.content_type and info.content_type != "text/html":
                name = info.file_name or util.name_from_url(info.final_url)
                name = util.with_ext_from_mime(name, info.content_type) if not util.ext_of(name) else name
                g = util.group_of(util.ext_of(name))
                if self.wanted(g, util.ext_of(name)):
                    self._add_file(url, name, g, text, ref, info.size)
        self.on_progress(self.explored, len(self.pages_seen), self.found, True, self.refused)
        self.on_done(self.found, self.script_page)

    def _add_file(self, url, name, group, text, ref, size=-1):
        with self.lock:
            if url in self.files_seen:
                return
            self.files_seen.add(url)
            self.found += 1
        self.on_file({"url": url, "name": name, "group": group, "text": text, "page": ref, "size": size})

    def _page(self, url, level, ref, q, pending, cv, unknown):
        try:
            r = net.open_url(net.Req(url, referer=ref, cookies=self.cookies), self.cfg)
        except Exception:
            return
        try:
            if r.status in (401, 403, 429, 451):
                self.refused += 1
                return
            if r.status >= 400:
                return
            ctype = (r.header("Content-Type") or "").split(";")[0].strip().lower()
            if ctype and "html" not in ctype and "xml" not in ctype:
                name = net.parse_disposition(r.header("Content-Disposition")) or util.name_from_url(r.url)
                g = util.group_of(util.ext_of(name))
                if level > 0 and self.wanted(g, util.ext_of(name)):
                    self._add_file(url, name, g, "", ref)
                return
            text = net.read_text(r)
            final = r.url
        finally:
            r.close()
        self.explored += 1
        p = _Parser()
        try:
            p.feed(text)
        except Exception:
            pass
        base = urllib.parse.urljoin(final, p.base) if p.base else final
        if level == 0 and len([x for x in p.links if x[2] == "a"]) < 3 and p.scripts > 5:
            self.script_page = True
        for raw, label, tag in p.links:
            raw = html.unescape(raw.strip())
            if not raw or raw.startswith(("javascript:", "mailto:", "tel:", "data:", "#")):
                continue
            absu = urllib.parse.urljoin(base, raw).split("#")[0]
            if not absu.startswith(("http://", "https://", "ftp://")):
                continue
            g, ext = classify(absu)
            if g != 0:
                if self.wanted(g, ext):
                    self._add_file(absu, util.name_from_url(absu), g, label, final)
                continue
            # a web page, or an address that does not show what it is
            if tag in ("img", "video", "audio", "source", "embed"):
                if absu not in self.files_seen and len(unknown) < 500:
                    unknown.append((absu, label, final))
                continue
            looks_dynamic = "?" in absu and any(k in absu.lower() for k in ("download", "file=", "get=", "attachment", "dl="))
            if looks_dynamic and len(unknown) < 500:
                unknown.append((absu, label, final))
                continue
            if 0 in self.groups:
                self._add_file(absu, util.name_from_url(absu), 0, label, final)
            if level + 1 >= self.levels or tag not in ("a", "text", "iframe", "frame", "area", "link"):
                continue
            if tag == "link":
                continue
            if not self.other_sites and not self._same_site(absu):
                continue
            if not self._inside(absu):
                continue
            with cv:
                if absu in self.pages_seen or len(self.pages_seen) > 5000:
                    continue
                self.pages_seen.add(absu)
                pending[0] += 1
            q.put((absu, level + 1, final))
