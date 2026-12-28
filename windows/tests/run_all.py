"""Runs the engine tests against a local test server (used by the build on Windows too)."""
import os
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def main():
    td = os.path.join(tempfile.gettempdir(), "barq-testdata")
    os.makedirs(td, exist_ok=True)
    for name, size in (("big.bin", 20_000_000), ("small.bin", 3_000_000)):
        p = os.path.join(td, name)
        if not os.path.exists(p) or os.path.getsize(p) != size:
            with open(p, "wb") as f:
                f.write(os.urandom(size))
    port = free_port()
    server = subprocess.Popen([sys.executable, os.path.join(HERE, "rangeserver.py"), td, str(port)])
    time.sleep(1.5)
    env = dict(os.environ, BARQ_TESTDATA=td, BARQ_TEST_BASE=f"http://127.0.0.1:{port}")
    rc = 0
    try:
        for t in ("test_engine.py", "test_manager.py"):
            print("=====", t, flush=True)
            r = subprocess.run([sys.executable, os.path.join(HERE, t)], env=env, timeout=600)
            rc |= r.returncode
    finally:
        server.kill()
    print("ALL TESTS PASSED" if rc == 0 else "SOME TESTS FAILED")
    return rc


if __name__ == "__main__":
    sys.exit(main())
