"""HTTP(S) requests for downloads: redirects by hand (with their cookies), proxies, logins, ranges."""
import base64
import email.utils
import http.client
import socket
import ssl
import urllib.parse
import urllib.request

DEFAULT_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/131.0.0.0 Safari/537.36")


class HttpError(IOError):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


class NotResumable(IOError):
    def __init__(self):
        super().__init__("The server does not support resuming")


class NetConfig:
    def __init__(self, proxy_mode=1, proxy_host="", proxy_port=8080, proxy_bypass="localhost 127.0.0.1 *.local",
                 user_agent=DEFAULT_UA, timeout=30, site_logins=()):
        self.proxy_mode = proxy_mode          # 0 none, 1 system, 2 manual HTTP/HTTPS
        self.proxy_host = proxy_host
        self.proxy_port = proxy_port
        self.proxy_bypass = proxy_bypass
        self.user_agent = user_agent or DEFAULT_UA
        self.timeout = timeout
        self.site_logins = list(site_logins)  # (site/path, user, password)

    def _bypassed(self, host):
        h = host.lower()
        for p in (self.proxy_bypass or "").lower().replace(",", " ").replace(";", " ").split():
            if p.startswith("*."):
                if h.endswith(p[1:]) or h == p[2:]:
                    return True
            elif p == h or p == "<local>" and "." not in h:
                return True
        return False

    def proxy_for(self, scheme, host):
        """Returns ('http'|'socks', host, port) or None."""
        if self.proxy_mode == 0:
            return None
        if self.proxy_mode == 2:
            if not self.proxy_host or self._bypassed(host):
                return None
            return ("http", self.proxy_host.strip(), int(self.proxy_port or 8080))
        try:
            if urllib.request.proxy_bypass(host):
                return None
            proxies = urllib.request.getproxies()
        except Exception:
            return None
        p = proxies.get(scheme) or proxies.get("https" if scheme == "https" else "http")
        kind = "http"
        if not p and proxies.get("socks"):
            p, kind = proxies["socks"], "socks"
        if not p:
            return None
        if "://" not in p:
            p = "http://" + p
        u = urllib.parse.urlsplit(p)
        if u.scheme.startswith("socks"):
            kind = "socks"
        return (kind, u.hostname, u.port or (1080 if kind == "socks" else 8080))

    def login_for(self, url):
        u = url.lower().split("://", 1)[-1]
        for site, user, pw in self.site_logins:
            s = site.lower().replace("http://", "").replace("https://", "").replace("ftp://", "").strip().rstrip("/")
            if s and (u.startswith(s) or u.startswith("www." + s)):
                return user, pw
        return None


class Req:
    def __init__(self, url, referer=None, cookies=None, user_agent=None, user=None, password=None, headers=None):
        self.url = url
        self.referer = referer
        self.cookies = cookies
        self.user_agent = user_agent
        self.user = user
        self.password = password
        self.headers = headers or {}  # more headers a site asks for (the video streams yt-dlp found)


_OWN_HEADERS = {"accept-encoding", "connection", "range", "host", "content-length", "cookie", "referer", "user-agent"}


_ctx = None


def ssl_context():
    global _ctx
    if _ctx is None:
        c = ssl.create_default_context()
        try:
            c.load_default_certs()
        except Exception:
            pass
        _ctx = c
    return _ctx


class _SocksHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host, port, proxy, **kw):
        super().__init__(host, port, **kw)
        self._proxy = proxy

    def connect(self):
        import socks  # PySocks
        self.sock = socks.create_connection((self.host, self.port), timeout=self.timeout,
                                            proxy_type=socks.SOCKS5, proxy_addr=self._proxy[1], proxy_port=self._proxy[2], proxy_rdns=True)


class _SocksHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host, port, proxy, **kw):
        super().__init__(host, port, **kw)
        self._proxy = proxy

    def connect(self):
        import socks
        sock = socks.create_connection((self.host, self.port), timeout=self.timeout,
                                       proxy_type=socks.SOCKS5, proxy_addr=self._proxy[1], proxy_port=self._proxy[2], proxy_rdns=True)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


class Response:
    """An open answer: read() the body, abort() it from another thread."""

    def __init__(self, conn, resp, url):
        self.conn = conn
        self.resp = resp
        self.url = url
        self.status = resp.status
        self.reason = resp.reason
        self.headers = resp.headers

    def header(self, name, default=None):
        return self.resp.getheader(name, default)

    def read(self, n):
        return self.resp.read(n)

    def readinto(self, buf):
        return self.resp.readinto(buf)

    def close(self):
        try:
            self.resp.close()
        except Exception:
            pass
        try:
            self.conn.close()
        except Exception:
            pass

    def abort(self):
        try:
            if self.conn.sock is not None:
                self.conn.sock.shutdown(socket.SHUT_RDWR)
        except Exception:
            pass
        self.close()


def _connect(url, cfg):
    u = urllib.parse.urlsplit(url)
    scheme = u.scheme.lower()
    host = u.hostname or ""
    port = u.port or (443 if scheme == "https" else 80)
    path = u.path or "/"
    if u.query:
        path += "?" + u.query
    proxy = cfg.proxy_for(scheme, host)
    to = cfg.timeout
    if proxy and proxy[0] == "socks":
        cls = _SocksHTTPSConnection if scheme == "https" else _SocksHTTPConnection
        kw = {"timeout": to}
        if scheme == "https":
            kw["context"] = ssl_context()
        return cls(host, port, proxy, **kw), path
    if proxy:
        if scheme == "https":
            c = http.client.HTTPSConnection(proxy[1], proxy[2], timeout=to, context=ssl_context())
            c.set_tunnel(host, port)
            return c, path
        c = http.client.HTTPConnection(proxy[1], proxy[2], timeout=to)
        return c, url  # absolute address for an HTTP proxy
    if scheme == "https":
        return http.client.HTTPSConnection(host, port, timeout=to, context=ssl_context()), path
    return http.client.HTTPConnection(host, port, timeout=to), path


def quote_url(url):
    """Encodes spaces and non-ASCII characters that browsers allow in addresses."""
    try:
        u = urllib.parse.urlsplit(url.strip())
        path = urllib.parse.quote(u.path, safe="/%:@!$&'()*+,;=~-._")
        query = urllib.parse.quote(u.query, safe="=&%:@!$'()*+,;/?~-._")
        netloc = u.netloc
        try:
            host = u.hostname or ""
            if host and not host.isascii():
                netloc = netloc.replace(host, host.encode("idna").decode())
        except Exception:
            pass
        return urllib.parse.urlunsplit((u.scheme, netloc, path, query, ""))
    except Exception:
        return url.strip()


def open_url(req, cfg, range_=None, method="GET", url=None, extra_headers=None, on_open=None):
    """Opens a request and follows redirects (also between http and https) with the cookies set on the way."""
    current = quote_url(url or req.url)
    jar = {}
    for kv in (req.cookies or "").split(";"):
        if "=" in kv:
            k, v = kv.split("=", 1)
            if k.strip():
                jar[k.strip()] = v.strip()
    referer = req.referer
    for _hop in range(12):
        conn, target = _connect(current, cfg)
        if on_open:
            on_open(conn)
        headers = {
            "User-Agent": req.user_agent or cfg.user_agent,
            "Accept": "*/*",
            "Accept-Encoding": "identity",
            "Accept-Language": "ar,en;q=0.8",
            "Connection": "close",
        }
        for k, v in (getattr(req, "headers", None) or {}).items():
            if v is not None and k.lower() not in _OWN_HEADERS:
                headers[k] = str(v)
        if referer:
            headers["Referer"] = referer
        if jar:
            headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in jar.items())
        login = (req.user, req.password or "") if req.user else cfg.login_for(current)
        if login:
            headers["Authorization"] = "Basic " + base64.b64encode(f"{login[0]}:{login[1]}".encode()).decode()
        if range_:
            headers["Range"] = range_
        if extra_headers:
            headers.update(extra_headers)
        try:
            conn.request(method, target, headers=headers)
            resp = conn.getresponse()
        except Exception:
            try:
                conn.close()
            except Exception:
                pass
            raise
        if resp.status in (301, 302, 303, 307, 308):
            loc = resp.getheader("Location")
            for sc in resp.headers.get_all("Set-Cookie") or []:
                kv = sc.split(";", 1)[0]
                if "=" in kv:
                    k, v = kv.split("=", 1)
                    if k.strip():
                        jar[k.strip()] = v.strip()
            try:
                resp.close()
                conn.close()
            except Exception:
                pass
            if not loc:
                raise HttpError(resp.status, f"HTTP {resp.status} without an address")
            referer = current
            current = quote_url(urllib.parse.urljoin(current, loc))
            if resp.status == 303:
                method = "GET"
            continue
        return Response(conn, resp, current)
    raise IOError("Too many redirects")


def parse_disposition(cd):
    """filename*=UTF-8''… wins over filename="…"."""
    import re
    m = re.search(r"filename\*\s*=\s*([^']*)'[^']*'([^;]+)", cd or "", re.I)
    if m:
        cs = m.group(1).strip() or "utf-8"
        raw = m.group(2).strip().strip('"')
        try:
            return urllib.parse.unquote(raw, encoding=cs)
        except Exception:
            return raw
    m = re.search(r'filename\s*=\s*("([^"]*)"|([^;]+))', cd or "", re.I)
    if m:
        v = (m.group(2) if m.group(2) is not None else m.group(3) or "").strip()
        if not v:
            return None
        v = fix_mojibake(v)
        if "%" in v:
            try:
                v = urllib.parse.unquote(v)
            except Exception:
                pass
        return v
    return None


def fix_mojibake(s):
    """Header bytes come as Latin-1; many servers really send UTF-8 (Arabic names)."""
    if all(ord(c) < 0x80 for c in s) or any(ord(c) > 0xFF for c in s):
        return s
    try:
        return s.encode("latin-1").decode("utf-8")
    except Exception:
        return s


class Probe:
    def __init__(self, final_url, status, size, resumable, file_name, content_type, last_modified):
        self.final_url = final_url
        self.status = status
        self.size = size
        self.resumable = resumable
        self.file_name = file_name
        self.content_type = content_type
        self.last_modified = last_modified


def _probe_info(r):
    size = -1
    cr = r.header("Content-Range")
    if r.status == 206 and cr and "/" in cr:
        try:
            size = int(cr.rsplit("/", 1)[1].strip())
        except ValueError:
            size = -1
    if size < 0 and r.status == 200:
        try:
            size = int(r.header("Content-Length", "-1"))
        except ValueError:
            size = -1
    ctype = (r.header("Content-Type") or "").split(";")[0].strip().lower() or None
    name = parse_disposition(r.header("Content-Disposition") or "")
    lm = 0
    if r.header("Last-Modified"):
        try:
            lm = email.utils.parsedate_to_datetime(r.header("Last-Modified")).timestamp()
        except Exception:
            lm = 0
    return Probe(r.url, r.status, size, r.status == 206 and size > 0, name, ctype, lm)


def probe(req, cfg, url=None):
    """Asks the server about the file without downloading it."""
    r = open_url(req, cfg, range_="bytes=0-", url=url)
    try:
        if r.status == 416:
            r.close()
            r = open_url(req, cfg, None, url=url)
        if r.status >= 400:
            e = HttpError(r.status, f"HTTP {r.status} {r.reason or ''}".strip())
            e.challenge = (r.header("cf-mitigated") or "").lower() == "challenge" or (
                r.status in (403, 503) and "cloudflare" in (r.header("Server") or "").lower()
                and "text/html" in (r.header("Content-Type") or ""))
            raise e
        return _probe_info(r)
    finally:
        r.abort()


def read_text(r, limit=4 * 1024 * 1024):
    data = bytearray()
    while len(data) < limit:
        b = r.read(65536)
        if not b:
            break
        data += b
    import re
    ct = r.header("Content-Type") or ""
    m = re.search(r"charset=([\w-]+)", ct, re.I) or re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", bytes(data[:4096]), re.I)
    cs = m.group(1) if m else "utf-8"
    if isinstance(cs, bytes):
        cs = cs.decode("ascii", "ignore")
    try:
        return bytes(data).decode(cs, "replace")
    except LookupError:
        return bytes(data).decode("utf-8", "replace")


def get_text(url, cfg, referer=None, cookies=None):
    r = open_url(Req(url, referer=referer, cookies=cookies), cfg)
    try:
        if r.status >= 400:
            raise HttpError(r.status, f"HTTP {r.status}")
        return r.url, read_text(r)
    finally:
        r.close()
