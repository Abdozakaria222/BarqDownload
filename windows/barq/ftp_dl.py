"""FTP and FTPS downloads (one connection, resumes with REST)."""
import ftplib
import os
import socket
import ssl
import threading
import time
import urllib.parse

from . import net
from .i18n import UserError
from .model import Segment


class FtpDownloader:
    def __init__(self, item, part_path_of, cfg, retries, limiter, global_limiter, quota, on_probe, on_done, on_fail, on_stop):
        self.item = item
        self.part_path_of = part_path_of
        self.cfg = cfg
        self.retries = retries
        self.limiter = limiter
        self.global_limiter = global_limiter
        self.quota = quota
        self.on_probe = on_probe
        self.on_done = on_done
        self.on_fail = on_fail
        self.on_stop = on_stop
        self.stopped = False
        self.ftp = None

    def start(self):
        threading.Thread(target=self._run_safe, daemon=True, name=f"ftp-{self.item.id}").start()

    def stop(self):
        self.stopped = True
        f = self.ftp
        if f is not None:
            try:
                f.sock.shutdown(socket.SHUT_RDWR)
            except Exception:
                pass
            try:
                f.close()
            except Exception:
                pass

    def _connect(self):
        it = self.item
        u = urllib.parse.urlsplit(it.url)
        secure = u.scheme.lower() == "ftps"
        user = urllib.parse.unquote(u.username) if u.username else None
        pw = urllib.parse.unquote(u.password) if u.password else None
        if it.auth_user:
            user, pw = it.auth_user, it.auth_pass or ""
        if not user:
            login = self.cfg.login_for(it.url)
            if login:
                user, pw = login
        if not user:
            user, pw = "anonymous", "anonymous@"
        host, port = u.hostname, u.port or 21
        ftp = None
        try:
            ftp = ftplib.FTP_TLS(context=net.ssl_context(), timeout=self.cfg.timeout)
            ftp.connect(host, port)
            try:
                ftp.auth()
                ftp.prot_p()
                tls = True
            except ftplib.all_errors:
                tls = False
                if secure:
                    raise UserError("The FTP server does not offer a secure connection (ftps).")
            if not tls:
                ftp.close()
                ftp = ftplib.FTP(timeout=self.cfg.timeout)
                ftp.connect(host, port)
        except (OSError, ftplib.all_errors) as e:
            if isinstance(e, IOError) and "secure" in str(e):
                raise
            raise UserError("Could not connect to the FTP server: {}", e)
        try:
            ftp.login(user, pw)
        except ftplib.error_perm:
            raise UserError('The FTP server did not accept the user name or password - use "Use authorization" or Options > Site Logins.')
        ftp.voidcmd("TYPE I")
        self.ftp = ftp
        return ftp, urllib.parse.unquote(u.path or "/")

    def _run_safe(self):
        try:
            self._run()
        except Exception as e:  # noqa
            if self.stopped:
                self.on_stop()
            else:
                self.on_fail(e)
        finally:
            try:
                if self.ftp:
                    self.ftp.close()
            except Exception:
                pass

    def _run(self):
        it = self.item
        attempt = 0
        while not self.stopped:
            try:
                ftp, path = self._connect()
                try:
                    size = ftp.size(path)
                except ftplib.all_errors:
                    size = -1
                size = size if size is not None else -1
                if it.downloaded > 0 and it.size > 0 and size > 0 and size != it.size:
                    raise UserError("The file on the server changed since the download began, so its parts would not fit together. Click Redownload.")
                if size > 0:
                    it.size = size
                it.resumable = True
                self.on_probe(net.Probe(it.url, 200, size, True, None, None, 0))
                part = self.part_path_of()
                os.makedirs(os.path.dirname(part) or ".", exist_ok=True)
                offset = os.path.getsize(part) if os.path.exists(part) and it.downloaded > 0 else 0
                offset = min(offset, it.downloaded)
                seg = Segment(0, size - 1 if size > 0 else -1, offset)
                seg.active = True
                seg.state = "Receiving data…"
                it.segments = [seg]
                it.downloaded = offset
                with open(part, "r+b" if offset else "wb") as fh:
                    fh.seek(offset)
                    fh.truncate(offset)

                    def write(data):
                        if self.stopped:
                            raise IOError("stopped")
                        n = len(data)
                        self.limiter.acquire(n, lambda: self.stopped)
                        self.global_limiter.acquire(n, lambda: self.stopped)
                        if self.quota is not None:
                            self.quota.wait_if_needed(n, lambda: self.stopped)
                        fh.write(data)
                        seg.downloaded += n
                        with it.lock:
                            it.downloaded += n

                    ftp.retrbinary(f"RETR {path}", write, blocksize=64 * 1024, rest=offset or None)
                seg.active = False
                seg.state = "Finished"
                if self.stopped:
                    self.on_stop()
                    return
                if it.size <= 0:
                    it.size = it.downloaded
                seg.end = it.size - 1
                self.on_done()
                return
            except Exception as e:  # noqa
                if self.stopped:
                    self.on_stop()
                    return
                attempt += 1
                if attempt > self.retries or isinstance(e, UserError):
                    raise
                end = time.monotonic() + min(30, 1.5 * attempt)
                while time.monotonic() < end and not self.stopped:
                    time.sleep(0.25)
