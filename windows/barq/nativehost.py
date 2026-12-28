"""The browsers' helper (native messaging): the browser starts the program with its extension's address, and the
helper tells the extension the port and the secret key of the program. Messages are 4 bytes of length + JSON."""
import json
import os
import struct
import sys
import time


def is_native_launch(argv):
    a = [x for x in argv[1:] if not x.startswith("--parent-window")]
    if not a:
        return False
    if a[0].startswith("chrome-extension://"):
        return True
    # Firefox: <path to the manifest> <extension id>
    return len(a) >= 2 and a[0].lower().endswith(".json") and "@" in a[1]


def _streams():
    if os.name == "nt":
        import msvcrt
        import ctypes
        k32 = ctypes.windll.kernel32
        hin, hout = k32.GetStdHandle(-10), k32.GetStdHandle(-11)
        fin = msvcrt.open_osfhandle(hin, os.O_RDONLY | os.O_BINARY)
        fout = msvcrt.open_osfhandle(hout, os.O_WRONLY | os.O_BINARY)
        return os.fdopen(fin, "rb", buffering=0), os.fdopen(fout, "wb", buffering=0)
    return sys.stdin.buffer, sys.stdout.buffer


def _read(f, n):
    out = b""
    while len(out) < n:
        c = f.read(n - len(out))
        if not c:
            return None
        out += c
    return out


def run(argv):
    from . import api, config
    browser = "Firefox" if not argv[1].startswith("chrome-extension://") else "Chromium"
    fin, fout = _streams()
    try:
        seen = config.load_json("native_seen.json", {})
        seen[browser] = time.time()
        config.save_json("native_seen.json", seen)
    except Exception:
        pass
    while True:
        head = _read(fin, 4)
        if not head:
            return 0
        n = struct.unpack("<I", head)[0]
        if n > 1024 * 1024:
            return 1
        raw = _read(fin, n)
        if raw is None:
            return 0
        try:
            msg = json.loads(raw.decode("utf-8"))
        except ValueError:
            msg = {}
        reply = {"error": "unknown"}
        if msg.get("type") == "hello":
            s = config.load_json("settings.json", {})
            port = api.read_port(int(s.get("browser_port") or 9616))
            reply = {"type": "hello", "port": port, "key": api.get_key(), "version": config.VERSION,
                     "running": _app_running(port)}
        data = json.dumps(reply).encode("utf-8")
        fout.write(struct.pack("<I", len(data)) + data)
        fout.flush()


def _app_running(port):
    import socket
    try:
        socket.create_connection(("127.0.0.1", port), timeout=1).close()
        return True
    except OSError:
        return False
