"""The link between the browser extension and the program: a small web server on 127.0.0.1 only.
Every request (except /ping and /pair) is signed with a secret key (HMAC-SHA256); the key itself is never sent
again after pairing, and requests from web pages (not from an extension) are refused."""
import hashlib
import hmac
import http.server
import json
import os
import secrets
import socket
import threading
import time

from . import config

EXT_ORIGINS = ("chrome-extension://", "moz-extension://", "extension://")


def key_path():
    return os.path.join(config.data_dir(), "api.key")


def get_key():
    p = key_path()
    try:
        with open(p, "r") as f:
            k = f.read().strip()
            if len(k) >= 32:
                return k
    except OSError:
        pass
    k = secrets.token_hex(32)
    tmp = p + f".{os.getpid()}.tmp"
    with open(tmp, "w") as f:
        f.write(k)
    try:
        os.replace(tmp, p) if not os.path.exists(p) else os.remove(tmp)
    except OSError:
        pass
    with open(p, "r") as f:
        return f.read().strip()


def port_path():
    return os.path.join(config.data_dir(), "api.port")


def read_port(default):
    try:
        with open(port_path()) as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return default


def sign(key, method, path, ts, nonce, body):
    msg = f"{method}\n{path}\n{ts}\n{nonce}\n{hashlib.sha256(body).hexdigest()}".encode()
    return hmac.new(bytes.fromhex(key), msg, hashlib.sha256).hexdigest()


class Pending:
    """A request from the browser that waits for the user (Download File Info) to decide."""

    def __init__(self, data):
        self.data = data
        self.event = threading.Event()
        self.result = "cancel"

    def answer(self, result):
        self.result = result
        self.event.set()


class Api:
    def __init__(self, settings, handlers, log=lambda m: None):
        """handlers: object with methods add(data, pending), links(data), video(data) -> dict, playlist(data),
        part(data), pair(browser) -> bool, status() -> dict"""
        self.s = settings
        self.h = handlers
        self.log = log
        self.key = get_key()
        self.port = None
        self.server = None
        self.last_contact = 0
        self.port_was_taken = False
        self._nonces = {}
        self._lock = threading.Lock()

    def start(self):
        api = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            server_version = "BarqDownload"

            def log_message(self, *a):
                pass

            def _send(self, code, obj):
                data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                origin = self.headers.get("Origin") or ""
                if origin.startswith(EXT_ORIGINS):
                    self.send_header("Access-Control-Allow-Origin", origin)
                    self.send_header("Vary", "Origin")
                self.end_headers()
                try:
                    self.wfile.write(data)
                except OSError:
                    pass

            def do_OPTIONS(self):
                origin = self.headers.get("Origin") or ""
                self.send_response(204 if origin.startswith(EXT_ORIGINS) else 403)
                if origin.startswith(EXT_ORIGINS):
                    self.send_header("Access-Control-Allow-Origin", origin)
                    self.send_header("Access-Control-Allow-Methods", "GET, POST")
                    self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Barq-Time, X-Barq-Nonce, X-Barq-Sig, X-Barq-Browser")
                    self.send_header("Access-Control-Max-Age", "600")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_GET(self):
                self._handle("GET")

            def do_POST(self):
                self._handle("POST")

            def _handle(self, method):
                origin = self.headers.get("Origin") or ""
                if origin and not origin.startswith(EXT_ORIGINS):
                    return self._send(403, {"error": "forbidden"})
                n = int(self.headers.get("Content-Length") or 0)
                if n > 8 * 1024 * 1024:
                    return self._send(413, {"error": "too big"})
                body = self.rfile.read(n) if n else b""
                path = self.path.split("?")[0]
                if path == "/ping":
                    return self._send(200, {"app": config.APP_NAME, "version": config.VERSION})
                if path == "/pair" and method == "POST":
                    if not origin.startswith(EXT_ORIGINS):
                        return self._send(403, {"error": "forbidden"})
                    try:
                        d = json.loads(body or b"{}")
                    except ValueError:
                        d = {}
                    ok = api.h.pair(d.get("browser") or "browser")
                    return self._send(200, {"key": api.key} if ok else {"refused": True})
                if not api._verify(method, path, body, self.headers):
                    return self._send(401, {"error": "not signed"})
                api.last_contact = time.time()
                try:
                    d = json.loads(body or b"{}") if body else {}
                except ValueError:
                    return self._send(400, {"error": "bad json"})
                try:
                    out = api._route(path, d, self.headers.get("X-Barq-Browser") or "")
                except Exception as e:  # noqa
                    api.log(f"api {path}: {e}")
                    return self._send(500, {"error": str(e)})
                if out is None:
                    return self._send(404, {"error": "unknown"})
                self._send(200, out)

        class Server(http.server.ThreadingHTTPServer):
            daemon_threads = True
            allow_reuse_address = False

        want = int(self.s.browser_port or 9616)
        try:
            self.server = Server(("127.0.0.1", want), Handler)
        except OSError:
            self.port_was_taken = True
            self.server = Server(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        try:
            with open(port_path(), "w") as f:
                f.write(str(self.port))
        except OSError:
            pass
        threading.Thread(target=self.server.serve_forever, daemon=True, name="api").start()
        return self.port

    def stop(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()

    def _verify(self, method, path, body, headers):
        try:
            ts = int(headers.get("X-Barq-Time") or 0)
            nonce = headers.get("X-Barq-Nonce") or ""
            sig = headers.get("X-Barq-Sig") or ""
        except ValueError:
            return False
        now = time.time()
        if abs(now - ts / 1000.0) > 300 or not nonce or len(nonce) > 64:
            return False
        want = sign(self.key, method, path, ts, nonce, body)
        if not hmac.compare_digest(want, sig):
            return False
        with self._lock:
            for k, t in list(self._nonces.items()):
                if now - t > 600:
                    del self._nonces[k]
            if nonce in self._nonces:
                return False
            self._nonces[nonce] = now
        return True

    def _route(self, path, d, browser):
        if path == "/status":
            return self.h.status()
        if path == "/add":
            p = Pending(d)
            self.h.add(d, p)
            p.event.wait(15 * 60)
            return {"result": p.result}
        if path == "/links":
            self.h.links(d)
            return {"result": "shown"}
        if path == "/video":
            return self.h.video(d)
        if path == "/prepare":
            return self.h.prepare(d)
        if path == "/playlist":
            self.h.playlist(d)
            return {"result": "shown"}
        if path == "/part":
            self.h.part(d)
            return {"result": "shown"}
        if path == "/version":
            return {"version": config.VERSION}
        return None

    def self_test(self):
        try:
            with socket.create_connection(("127.0.0.1", self.port), timeout=3) as c:
                c.sendall(b"GET /ping HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
                return b"Barq Download" in c.recv(4096)
        except OSError:
            return False
