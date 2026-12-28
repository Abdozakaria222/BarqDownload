"""Segmented HTTP download: the file is cut into parts that download at the same time. When a connection
finishes its part early it takes half of the biggest part still left, so every connection stays busy.
Progress lives in item.segments, so a download continues where it stopped, even after the program closes."""
import os
import threading
import time

from . import net, util
from .i18n import N_, UserError
from .model import Segment

MIN_SEGMENT = 256 * 1024
MIN_SPLIT = 1024 * 1024
BUF = 64 * 1024

RECEIVING, WAITING, FINISHED = N_("Receiving data…"), N_("Waiting"), N_("Finished")


class SegmentedDownloader:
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
        self.stream_ended = False
        self.failure = None
        self._seg_lock = threading.Lock()
        self._conns = set()
        self._conns_lock = threading.Lock()
        self._conn_of = {}
        self.url = item.url
        self.part = None
        self.thread = None

    def start(self):
        self.thread = threading.Thread(target=self._run_safe, name=f"dl-{self.item.id}", daemon=True)
        self.thread.start()

    def stop(self):
        self.stopped = True
        with self._conns_lock:
            conns = list(self._conns)
        for r in conns:
            r.abort()

    def _req(self, url=None):
        it = self.item
        return net.Req(url or self.url, it.referer, it.cookies, it.user_agent, it.auth_user, it.auth_pass,
                       getattr(it, "headers", None))

    def _run_safe(self):
        try:
            self._run()
        except Exception as e:  # noqa
            if self.stopped:
                self.on_stop()
            else:
                self.on_fail(e)

    def _run(self):
        it = self.item
        info = net.probe(self._req(), self.cfg)
        if info.content_type == "text/html" and util.gdrive_id(it.url):
            _, html = net.get_text(info.final_url, self.cfg)
            link = util.gdrive_from_warning(html)
            if link:
                self.url = link
                info = net.probe(self._req(link), self.cfg, url=link)
        if self.stopped:
            self.on_stop()
            return
        had_progress = any(s.downloaded > 0 for s in it.segments)
        if had_progress and it.size > 0 and info.size > 0 and info.size != it.size:
            raise UserError("The file on the server changed since the download began, so its parts would not fit together. Click Redownload.")
        it.resumable = info.resumable
        if info.size > 0:
            it.size = info.size
        self.on_probe(info)
        if self.stopped:
            self.on_stop()
            return

        self.part = self.part_path_of()
        size = it.size
        can_split = bool(info.resumable and size > 0 and not getattr(it, "force_single", False))
        with self._seg_lock:
            segs = it.segments
            valid = bool(segs) and max(s.end for s in segs) == size - 1 and all(
                s.start >= 0 and s.downloaded >= 0 and (s.end < 0 or s.downloaded <= s.end - s.start + 1) for s in segs)
            if not can_split or not os.path.exists(self.part) or not valid:
                it.segments = []
            if not it.segments:
                if can_split:
                    n = max(1, min(it.connections, size // MIN_SEGMENT))
                    step = size // n
                    it.segments = [Segment(i * step, size - 1 if i == n - 1 else (i + 1) * step - 1) for i in range(n)]
                else:
                    it.segments = [Segment(0, size - 1 if size > 0 else -1)]
            for s in it.segments:
                s.active = False
                s.state = FINISHED if s.done else ""
            it.downloaded = sum(s.downloaded for s in it.segments)

        os.makedirs(os.path.dirname(self.part) or ".", exist_ok=True)
        mode = "r+b" if os.path.exists(self.part) else "w+b"
        with open(self.part, mode) as f:
            if not can_split and it.downloaded == 0:
                f.truncate(0)
            if can_split and os.path.getsize(self.part) < size:
                f.truncate(size)

        self.can_split = can_split
        workers = max(1, it.connections) if can_split else 1
        self.workers = []
        for _ in range(workers):
            self._spawn()
        last = {}
        slow_since = {}
        tick = time.monotonic()
        while True:
            alive = [t for t in self.workers if t.is_alive()]
            if not alive:
                break
            alive[0].join(0.3)
            now = time.monotonic()
            if can_split and now - tick >= 2.0 and not self.limiter.rate and not self.global_limiter.rate:
                tick = now
                self._watch_slow(last, slow_since, now)

        if self.failure is not None:
            self.on_fail(self.failure)
        elif self.stopped:
            self.on_stop()
        elif self.stream_ended or all(s.done for s in it.segments):
            if size > 0 and os.path.getsize(self.part) > size:
                with open(self.part, "r+b") as f:
                    f.truncate(size)
            self.on_done()
        else:
            self.on_fail(UserError("The download stopped before the end. Click Resume to go on."))

    def _watch_slow(self, last, slow_since, now):
        """A connection much slower than the others is made again, so the speed stays steady."""
        speeds = {}
        for sg in list(self.item.segments):
            if sg.active and not sg.done:
                prev = last.get(id(sg), sg.downloaded)
                speeds[id(sg)] = (sg, max(0, sg.downloaded - prev) / 2.0)
            last[id(sg)] = sg.downloaded
        if len(speeds) < 3:
            return
        values = sorted(v for _sg, v in speeds.values())
        median = values[len(values) // 2]
        if median < 64 * 1024:
            return
        for key, (sg, v) in speeds.items():
            if v < median / 8 and sg.remaining > MIN_SPLIT:
                slow_since.setdefault(key, now)
                if now - slow_since[key] > 10:
                    slow_since.pop(key, None)
                    conn = self._conn_of.get(key)
                    if conn is not None:
                        conn.abort()
            else:
                slow_since.pop(key, None)

    def _spawn(self):
        with self._seg_lock:
            self._active = getattr(self, "_active", 0) + 1
        t = threading.Thread(target=self._worker, args=(self.can_split,), daemon=True,
                             name=f"dl-{self.item.id}-{len(self.workers)}")
        self.workers.append(t)
        t.start()

    def set_connections(self, n):
        """The number of connections changes at once, even while the file downloads."""
        self.item.connections = max(1, min(64, int(n)))
        if not getattr(self, "can_split", False) or self.stopped:
            return
        with self._seg_lock:
            need = self.item.connections - getattr(self, "_active", 0)
        for _ in range(need):
            self._spawn()

    def _worker(self, can_split):
        counted = True
        try:
            with open(self.part, "r+b") as fh:
                while not self.stopped:
                    if can_split:
                        with self._seg_lock:
                            if self._active > max(1, self.item.connections):
                                self._active -= 1
                                counted = False
                                return
                    seg = self._take(can_split)
                    if seg is None:
                        return
                    try:
                        self._download(seg, can_split, fh)
                    finally:
                        seg.active = False
                        seg.state = FINISHED if seg.done else WAITING
        except Exception as e:  # noqa
            if not self.stopped:
                if self.failure is None:
                    self.failure = e
                self.stop()
        finally:
            if counted:
                with self._seg_lock:
                    self._active -= 1

    def _take(self, can_split):
        with self._seg_lock:
            if self.stream_ended:
                return None
            for s in self.item.segments:
                if not s.done and not s.active:
                    s.active = True
                    return s
            if not can_split:
                return None
            active = [s for s in self.item.segments if s.active and not s.done]
            if not active:
                return None
            big = max(active, key=lambda s: s.remaining)
            with big.lock:
                rem = big.remaining
                if rem < MIN_SPLIT * 2:
                    return None
                mid = big.pos + rem // 2
                tail = Segment(mid, big.end, 0)
                big.end = mid - 1
                tail.active = True
                self.item.segments.insert(self.item.segments.index(big) + 1, tail)
                return tail

    def _download(self, seg, can_split, fh):
        it = self.item
        attempt = 0
        buf = bytearray(BUF)
        view = memoryview(buf)
        # Some servers slow down a request that asks for too much at once (YouTube does after about 10 MB):
        # then each connection asks for its part piece by piece.
        chunk = int(getattr(it, "chunk_size", 0) or 0) if can_split else 0
        while not self.stopped:
            if seg.done:
                return
            start = seg.pos
            last = seg.end if not chunk else min(seg.end, start + chunk - 1)
            rng = f"bytes={start}-{last}" if can_split else (f"bytes={start}-" if start > 0 else None)
            r = None
            seg.state = WAITING
            try:
                r = net.open_url(self._req(), self.cfg, range_=rng, url=self.url)
                with self._conns_lock:
                    self._conns.add(r)
                self._conn_of[id(seg)] = r
                if self.stopped:
                    return
                if r.status >= 400:
                    raise net.HttpError(r.status, f"HTTP {r.status} {r.reason or ''}".strip())
                if rng is not None and r.status != 206:
                    if not (start == 0 and not can_split):
                        raise net.NotResumable()
                seg.state = RECEIVING
                eof = False
                while not self.stopped:
                    upto = min(seg.end, last) if chunk else seg.end
                    want = min(BUF, upto - seg.pos + 1) if seg.end >= 0 else BUF
                    if want <= 0:
                        break
                    n = r.readinto(view[:want])
                    if not n:
                        eof = True
                        break
                    self.limiter.acquire(n, lambda: self.stopped)
                    self.global_limiter.acquire(n, lambda: self.stopped)
                    if self.quota is not None:
                        self.quota.wait_if_needed(n, lambda: self.stopped)
                    finished = False
                    with seg.lock:
                        p = seg.pos
                        allowed = min(n, seg.end - p + 1) if seg.end >= 0 else n
                        if allowed > 0:
                            fh.seek(p)
                            fh.write(view[:allowed])
                            seg.downloaded += allowed
                            with it.lock:
                                it.downloaded += allowed
                        if seg.end >= 0 and seg.pos > seg.end:
                            finished = True
                    if finished:
                        break
                    attempt = 0
                if self.stopped or seg.done:
                    return
                if chunk and seg.pos > last:
                    continue  # this piece is in: ask for the next one
                if eof and seg.end < 0:
                    with seg.lock:
                        if seg.downloaded > 0:
                            seg.end = seg.pos - 1
                    it.size = it.downloaded
                    self.stream_ended = True
                    return
                if eof:
                    raise IOError("The connection closed early")
            except net.NotResumable:
                raise
            except net.HttpError as e:
                if self.stopped:
                    return
                others = [x for x in self.item.segments if x is not seg and x.active and not x.done]
                if can_split and e.code in (403, 429, 503, 509) and others and seg.downloaded >= 0:
                    # the site refuses extra connections: go on with fewer
                    with self._seg_lock:
                        self.item.connections = max(1, min(self.item.connections, len(others)))
                    return
                attempt += 1
                if e.code in (401, 403, 404, 410) or attempt > self.retries:
                    raise
                self._sleep_retry(attempt)
            except (OSError, IOError, ValueError) as e:  # noqa
                if self.stopped:
                    return
                attempt += 1
                if attempt > self.retries:
                    raise
                if not can_split and seg.pos > 0:
                    # the server cannot continue a broken transfer: start this file again
                    with seg.lock:
                        seg.downloaded = 0
                    with it.lock:
                        it.downloaded = 0
                    fh.truncate(0)
                self._sleep_retry(attempt)
            finally:
                if r is not None:
                    with self._conns_lock:
                        self._conns.discard(r)
                    r.close()

    def _sleep_retry(self, attempt):
        end = time.monotonic() + min(30.0, 1.5 * attempt)
        while time.monotonic() < end and not self.stopped:
            time.sleep(0.25)
