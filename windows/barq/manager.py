"""The heart of the program: the download list, queues, categories, starting and stopping, what happens when a
download finishes, the scheduler, the speed limiter and the download limits. It knows nothing about windows:
it tells the interface what happened through bus.emit(event, ...)."""
import glob
import os
import shutil
import threading
import time

from . import config, net, torrent, util, video, winsys
from .ftp_dl import FtpDownloader
from .i18n import N_, UserError
from .http_dl import SegmentedDownloader
from .limiter import Quota, RateLimiter, SpeedMeter
from .model import DONE, ERROR, FTP, HTTP, PAUSED, QUEUED, RUNNING, TORRENT, VIDEO, WAITING, Item, Queue

MAIN_QUEUE = 0


class Bus:
    def emit(self, event, *args):
        pass


def kind_of(url):
    u = (url or "").lower()
    if u.startswith("magnet:") or u.endswith(".torrent") and os.path.isfile(url):
        return TORRENT
    if u.startswith(("ftp://", "ftps://")):
        return FTP
    return HTTP


class Manager:
    def __init__(self, settings, bus=None, log=None):
        self.s = settings
        self.bus = bus or Bus()
        self.log = log or (lambda m: None)
        self.lock = threading.RLock()
        self.items = {}
        self.jobs = {}
        self.item_limiters = {}
        self.queues = []
        self.categories = []
        self.global_limiter = RateLimiter(0)
        self._meters = {}
        self.quota = Quota()
        self.quota.on_reached = lambda: self.bus.emit("message", "info", "quota")
        self.torrents = torrent.Engine(settings, self.log)
        self.wake = winsys.WakeTimer()
        self.waiting_refresh = None
        self.dirty = False
        self._fired = set()
        self._closing = False
        self._load()
        self.net = self.make_net()
        self.apply_limits()
        threading.Thread(target=self._saver, daemon=True, name="saver").start()
        threading.Thread(target=self._ticker, daemon=True, name="scheduler").start()

    # ------------------------------------------------------------ load / save

    def _load(self):
        d = config.load_json("downloads.json", {})
        resume = set(config.load_json("resume.json", []))
        for x in d.get("items", []) if isinstance(d, dict) else []:
            try:
                it = Item.from_dict(x)
            except Exception:
                continue
            if it.status in (RUNNING, WAITING):
                it.status = QUEUED if it.id in resume else PAUSED
            it._resume = it.id in resume
            self.items[it.id] = it
        qs = config.load_json("queues.json", [])
        self.queues = [Queue.from_dict(q) for q in qs if isinstance(q, dict)] if qs else []
        if not any(q.id == MAIN_QUEUE for q in self.queues):
            self.queues.insert(0, Queue(MAIN_QUEUE, "Main queue"))
        cats = config.load_json("categories.json", [])
        defaults = util.default_categories()
        if cats:
            have = {c.get("id") for c in cats}
            self.categories = cats + [c for c in defaults if c["id"] not in have]
        else:
            self.categories = defaults
        for it in self.items.values():
            if it.queue_id is not None and not any(q.id == it.queue_id for q in self.queues):
                it.queue_id = MAIN_QUEUE

    def resume_after_restart(self):
        ids = [i for i, it in self.items.items() if getattr(it, "_resume", False)]
        try:
            os.remove(os.path.join(config.data_dir(), "resume.json"))
        except OSError:
            pass
        for i in ids:
            it = self.items.get(i)
            if it:
                it._resume = False
                self.start(it)
        for q in self.queues:
            if q.running or q.start_on_app_start:
                self.start_queue(q.id)

    def save(self):
        with self.lock:
            items = [it.to_dict() for it in self.items.values()]
            self.dirty = False
        config.save_json("downloads.json", {"version": 1, "items": items})

    def save_queues(self):
        config.save_json("queues.json", [q.to_dict() for q in self.queues])

    def save_categories(self):
        config.save_json("categories.json", self.categories)

    def _saver(self):
        while not self._closing:
            time.sleep(3)
            if self.dirty or self.jobs:
                try:
                    self.save()
                except Exception as e:  # noqa
                    self.log(f"save: {e}")

    def shutdown(self, restart=False):
        self._closing = True
        running = [i for i in self.jobs]
        if restart:
            config.save_json("resume.json", running)
        for i in list(self.jobs):
            job = self.jobs.get(i)
            if job:
                job.stop()
        deadline = time.time() + 5
        while self.jobs and time.time() < deadline:
            time.sleep(0.1)
        for it in self.items.values():
            if it.status in (RUNNING, WAITING):
                it.status = PAUSED
        try:
            self.torrents.shutdown()
        except Exception:
            pass
        self.save()
        self.save_queues()
        self.wake.cancel()

    def touch(self, it=None):
        self.dirty = True
        if it is not None:
            self.bus.emit("changed", it)

    # ------------------------------------------------------------ settings that change the engine

    def make_net(self):
        s = self.s
        return net.NetConfig(proxy_mode=s.proxy_mode, proxy_host=s.proxy_host, proxy_port=s.proxy_port,
                             proxy_bypass=s.proxy_bypass, user_agent=s.user_agent or net.DEFAULT_UA,
                             site_logins=s.logins())

    def settings_changed(self):
        self.net = self.make_net()
        self.apply_limits()
        for job in list(self.jobs.values()):
            if hasattr(job, "cfg"):
                job.cfg = self.net

    def limiter_rate(self):
        s = self.s
        if not s.limiter_on:
            return 0
        if s.limit_only_active and winsys.idle_seconds() >= 60:
            return 0
        return max(1, int(s.limiter_kbs)) * 1024

    def apply_limits(self):
        rate = self.limiter_rate()
        if self.global_limiter.rate != rate:
            self.global_limiter.rate = rate
            try:
                self.torrents.apply_limits(rate)
            except Exception:
                pass
        self.quota.limit = int(self.s.quota_mb) * 1024 * 1024 if self.s.quota_on else 0
        self.quota.period = int(self.s.quota_hours) * 3600

    def set_item_limit(self, it):
        lim = self.item_limiters.get(it.id)
        rate = int(it.speed_limit) * 1024 if it.limiter_on and it.speed_limit else 0
        if lim:
            lim.rate = rate
        job = self.jobs.get(it.id)
        if isinstance(job, torrent.TorrentJob) and job.h is not None:
            try:
                job.h.set_download_limit(rate)
            except Exception:
                pass
        self.touch(it)

    def set_connections(self, it, n):
        it.connections = max(1, min(64, int(n)))
        self.touch(it)

    # ------------------------------------------------------------ categories and folders

    def category(self, cid):
        return next((c for c in self.categories if c["id"] == cid), None)

    def category_folder(self, cid):
        c = self.category(cid)
        if not c:
            return self.s.main_dir
        if c.get("dir"):
            return c["dir"]
        return os.path.join(self.s.main_dir, c["name"])

    def folder_for(self, cid, queue_id=None):
        if queue_id is not None:
            q = self.queue(queue_id)
            if q and q.save_dir:
                return q.save_dir
        remembered = (self.s.category_paths or {}).get(cid or "")
        if remembered:
            return remembered
        if self.s.sort_by_category and cid:
            return self.category_folder(cid)
        return self.s.main_dir

    # ------------------------------------------------------------ queues

    def queue(self, qid):
        return next((q for q in self.queues if q.id == qid), None)

    def new_queue(self, name):
        qid = max([q.id for q in self.queues] + [0]) + 1
        q = Queue(qid, name)
        self.queues.append(q)
        self.save_queues()
        self.bus.emit("queues")
        return q

    def delete_queue(self, qid):
        if qid == MAIN_QUEUE:
            return
        self.stop_queue(qid)
        for it in self.items.values():
            if it.queue_id == qid:
                it.queue_id = MAIN_QUEUE
        self.queues = [q for q in self.queues if q.id != qid]
        self.save_queues()
        self.touch()
        self.bus.emit("queues")

    def queue_items(self, qid, unfinished=True):
        out = [it for it in self.items.values() if it.queue_id == qid and (not unfinished or it.status != DONE)]
        out.sort(key=lambda it: it.queue_pos)
        return out

    def move_to_queue(self, items, qid):
        pos = max([it.queue_pos for it in self.items.values() if it.queue_id == qid] + [0])
        for it in items:
            if it.queue_id != qid:
                pos += 1
                it.queue_id = qid
                it.queue_pos = pos
                if it.status in (PAUSED, ERROR) and self.queue(qid).running:
                    it.status = QUEUED
                self.touch(it)
        self.schedule()

    def remove_from_queue(self, items):
        for it in items:
            it.queue_id = None
            if it.status == QUEUED and it.id not in self.jobs:
                it.status = PAUSED
            self.touch(it)

    def reorder_queue(self, qid, ordered_ids):
        for i, iid in enumerate(ordered_ids):
            it = self.items.get(iid)
            if it and it.queue_id == qid:
                it.queue_pos = i + 1
        self.touch()

    def start_queue(self, qid):
        q = self.queue(qid)
        if not q:
            return
        if not q.running:
            q.running = True
            winsys.play_sound(self.s.sound_queue_start if self.s.play_sounds else "")
        for it in self.queue_items(qid):
            if it.status in (PAUSED, ERROR) and it.id not in self.jobs:
                if it.status == ERROR:
                    it.retry_count = 0
                it.status = QUEUED
                self.touch(it)
        self.save_queues()
        self.bus.emit("queues")
        self.schedule()

    def stop_queue(self, qid):
        q = self.queue(qid)
        if not q:
            return
        q.running = False
        for it in self.queue_items(qid):
            if it.id in self.jobs:
                self.stop(it)
        self.save_queues()
        self.bus.emit("queues")

    # ------------------------------------------------------------ adding

    def find_url(self, url):
        u = (url or "").strip()
        return next((it for it in self.items.values() if it.url == u), None)

    def new_item(self, url, kind=None, **fields):
        url = (url or "").strip()
        kind = kind or kind_of(url)
        it = Item(self.s.new_id(), kind, url)
        for k, v in fields.items():
            setattr(it, k, v)
        if not it.file_name:
            if kind == TORRENT:
                it.file_name = util.magnet_name(url) or "torrent"
            else:
                it.file_name = util.sanitize(util.name_from_url(url))
        else:
            it.file_name = util.sanitize(it.file_name)
        if not it.category and kind != TORRENT:
            it.category = util.detect_category(self.categories, it.file_name, url, it.referer)
        if not it.dir:
            it.dir = self.folder_for(it.category, it.queue_id)
        if not fields.get("connections"):
            it.connections = self.s.connections_for(url)
        if kind == TORRENT and util.magnet_hash(url):
            it.info_hash = util.magnet_hash(url)
        return it

    def add(self, it, start=False, later=False):
        with self.lock:
            if later and it.queue_id is None:
                it.queue_id = MAIN_QUEUE
            if it.queue_id is not None and not it.queue_pos:
                it.queue_pos = max([x.queue_pos for x in self.items.values() if x.queue_id == it.queue_id] + [0]) + 1
            it.status = QUEUED if later else PAUSED
            self.items[it.id] = it
            self.dirty = True
        self.bus.emit("added", it)
        if start:
            self.start(it)
        elif later:
            self.schedule()
        return it

    # ------------------------------------------------------------ start / stop

    def _slot_free(self, it):
        active = [j for i, j in self.jobs.items() if not getattr(self.items.get(i), "seeding", False)]
        if self.s.max_active and len(active) >= int(self.s.max_active):
            return False
        if it.group and it.group_limit:
            same = sum(1 for i in self.jobs if self.items.get(i) and self.items[i].group == it.group)
            if same >= it.group_limit:
                return False
        return True

    def part_path(self, it):
        if it.part_path and (it.downloaded > 0 or os.path.exists(it.part_path)):
            return it.part_path
        if self.s.temp_dir:
            p = os.path.join(self.s.temp_dir, f"{it.id}-{it.file_name}.part")
        else:
            p = os.path.join(it.dir, it.file_name + ".part")
        it.part_path = p
        return p

    def start(self, it):
        with self.lock:
            if it.id in self.jobs or it.status == DONE or self._closing:
                return False
            if not self._slot_free(it):
                it.status = QUEUED
                self.touch(it)
                return False
            problem = self._check_before_start(it)
            if problem:
                it.status = ERROR
                it.error = problem
                self.touch(it)
                return False
            it.status = RUNNING
            it.error = None
            it.phase = N_("Connecting…")
            it.speed = 0
            it.eta = -1
            it.last_try = time.time()
            job = self._make_job(it)
            self.jobs[it.id] = job
        self.touch(it)
        self.bus.emit("started", it)
        job.start()
        return True

    def _check_before_start(self, it):
        if it.kind in (HTTP, FTP):
            if it.downloaded > 0 and it.part_path and not os.path.exists(it.part_path):
                return [N_("The downloaded data is gone: its temporary file was removed while it downloaded (an antivirus or "
                           "a cleaning program?). Click Redownload; if it happens again, allow the download folder in the antivirus."), []]
        try:
            os.makedirs(it.dir, exist_ok=True)
        except OSError as e:
            if winsys.is_bitlocker_error(e):
                return [N_("The drive of the download folder is locked by BitLocker. Unlock it in Windows, or choose another "
                           "folder (right-click the download > Properties)."), []]
            return [N_("Could not create the folder {}: {}"), [it.dir, str(e.strerror or e)]]
        if it.size and it.size > 0 and it.kind in (HTTP, FTP):
            try:
                free = shutil.disk_usage(it.dir).free
                need = it.size - it.downloaded
                if self.s.temp_dir:
                    need = it.size
                if need > free + 1024 * 1024:
                    drive = os.path.splitdrive(os.path.abspath(it.dir))[0] or "/"
                    return [N_("Not enough free space on the disk {}: the file needs {} more, only {} is free. Choose a folder "
                               "on another disk (right-click the download > Move / Rename), or free some space, then click Resume."),
                            [drive, util.fmt_size(need), util.fmt_size(free)]]
            except OSError:
                pass
        return None

    def _make_job(self, it):
        lim = self.item_limiters.get(it.id)
        if lim is None:
            lim = self.item_limiters[it.id] = RateLimiter(0)
        lim.rate = int(it.speed_limit) * 1024 if it.limiter_on and it.speed_limit else 0
        args = (lambda: self.part_path(it), self.net, int(self.s.retries), lim, self.global_limiter, self.quota,
                lambda info: self._on_probe(it, info), lambda: self._on_http_done(it),
                lambda e: self._on_fail(it, e), lambda: self._on_stop(it))
        if it.kind == FTP:
            return FtpDownloader(it, *args)
        if it.kind == VIDEO:
            rate = it.speed_limit if it.limiter_on and it.speed_limit else (self.global_limiter.rate // 1024)
            engine = {"cfg": self.net, "retries": int(self.s.retries), "limiter": lim, "global_limiter": self.global_limiter,
                      "quota": self.quota}
            return video.VideoJob(it, self.s, rate, lambda ph: self._on_phase(it, ph), lambda p: self._on_file_done(it, p),
                                  lambda e: self._on_fail(it, e), lambda: self._on_stop(it), engine)
        if it.kind == TORRENT:
            return torrent.TorrentJob(it, self.torrents, self.s, lambda ph: self._on_phase(it, ph),
                                      lambda p: self._on_file_done(it, p), lambda e: self._on_fail(it, e),
                                      lambda: self._on_stop(it), lambda: self._on_meta(it))
        return SegmentedDownloader(it, *args)

    def stop(self, it):
        job = self.jobs.get(it.id)
        if job is not None:
            job.stop()
        elif it.status in (QUEUED, WAITING):
            it.status = PAUSED
            self.touch(it)

    def stop_all(self):
        for q in self.queues:
            if q.running:
                q.running = False
        for it in list(self.items.values()):
            self.stop(it)
        self.save_queues()
        self.bus.emit("queues")

    def resume_all(self):
        for it in list(self.items.values()):
            if it.status in (PAUSED, ERROR) and it.id not in self.jobs:
                self.start(it)

    def redownload(self, it):
        job = self.jobs.get(it.id)
        if job:
            job.stop()
            end = time.time() + 5
            while it.id in self.jobs and time.time() < end:
                time.sleep(0.05)
        self._delete_parts(it)
        it.segments = []
        it.v_streams = None
        it.v_stream_index = 0
        it.downloaded = 0
        it.size = -1
        it.status = PAUSED
        it.error = None
        it.retry_count = 0
        it.date_done = 0
        it.part_path = ""
        it.seeding = False
        if it.kind == TORRENT and it.info_hash:
            for ext in (".resume",):
                try:
                    os.remove(os.path.join(torrent.torrents_dir(), it.info_hash + ext))
                except OSError:
                    pass
        self.touch(it)
        self.start(it)

    # ------------------------------------------------------------ callbacks from the downloaders (worker threads)

    def _job_ended(self, it):
        with self.lock:
            self.jobs.pop(it.id, None)
        it.speed = 0
        it.up_speed = 0
        it.eta = -1
        self.dirty = True
        self.schedule()

    def _on_phase(self, it, phase):
        if phase is not None:
            it.phase = phase
        self.bus.emit("progress", it)

    def _on_meta(self, it):
        self.touch(it)
        self.bus.emit("torrent_meta", it)

    def _on_probe(self, it, info):
        if info.content_type == "text/html" and util.ext_of(it.file_name) not in ("html", "htm", "php", "asp", "aspx", "") \
                and it.downloaded == 0:
            raise UserError("This address opens a web page, not a file. The link may have expired or need a login.")
        if it.downloaded == 0:
            name = it.file_name
            if info.file_name and not it.name_locked:
                name = util.sanitize(info.file_name)
            if not util.ext_of(name) and info.content_type:
                name = util.with_ext_from_mime(name, info.content_type)
            if name != it.file_name:
                it.file_name = name
                q = self.queue(it.queue_id) if it.queue_id is not None else None
                if not it.dir_locked and not (q and q.save_dir):
                    cat = util.detect_category(self.categories, name, it.url, it.referer)
                    if cat != it.category:
                        it.category = cat
                        it.dir = self.folder_for(cat, it.queue_id)
                it.part_path = ""
        if info.last_modified:
            it.server_time = info.last_modified
        it.phase = None
        self.touch(it)

    def _on_http_done(self, it):
        part = self.part_path(it)
        final = os.path.join(it.dir, it.file_name)
        try:
            os.makedirs(it.dir, exist_ok=True)
            if os.path.exists(final) and os.path.normcase(final) != os.path.normcase(part):
                if it.overwrite:
                    os.remove(final)
                else:
                    it.file_name = util.unique_name(it.dir, it.file_name, lambda n: any(
                        x is not it and x.dir == it.dir and x.file_name == n for x in self.items.values()))
                    final = os.path.join(it.dir, it.file_name)
            it.phase = N_("Joining the parts…")
            self.bus.emit("progress", it)
            if os.path.splitdrive(os.path.abspath(part))[0].lower() == os.path.splitdrive(os.path.abspath(final))[0].lower():
                os.replace(part, final)
            else:
                it.phase = N_("Moving the file to its folder")
                shutil.move(part, final)
        except OSError as e:
            self._on_fail(it, UserError("Could not move the file:\n\n{}", e))
            return
        it.part_path = ""
        self._on_file_done(it, final)

    def _on_file_done(self, it, path):
        """The file is in its folder: check it, then tell everybody."""
        if path:
            it.dir = os.path.dirname(path) or it.dir
            if it.kind != TORRENT:
                it.file_name = os.path.basename(path)
        try:
            if it.kind != TORRENT and path and os.path.isfile(path):
                it.size = os.path.getsize(path)
                it.downloaded = it.size
        except OSError:
            pass
        if it.checksum and path and os.path.isfile(path):
            it.phase = N_("Checking the file")
            self.bus.emit("progress", it)
            try:
                got = util.file_hash(path, util.algo_for(it.checksum))
            except OSError:
                got = ""
            if got.lower() != it.checksum.strip().lower():
                self._on_fail(it, UserError("The downloaded file is damaged: its checksum is not the one it should have. Click Redownload."))
                return
        if path and os.path.isfile(path):
            if self.s.server_date and it.server_time:
                try:
                    os.utime(path, (it.server_time, it.server_time))
                except OSError:
                    pass
            winsys.mark_of_web(path, it.url, it.referer or it.parent_page)
            if self.s.virus_scan:
                winsys.run_virus_scan(self.s.virus_program, self.s.virus_args, path)
        if it.kind == VIDEO and path and (it.v_subs or self.s.subtitles) and it.v_quality not in ("mp3", "m4a"):
            langs = [x for x in self.s.subtitle_langs.replace(",", " ").split() if x]
            threading.Thread(target=self._subtitles, args=(it, path, langs), daemon=True).start()
        it.status = DONE
        it.phase = None
        it.error = None
        it.date_done = time.time()
        it.segments = []
        self.touch(it)
        if self.s.play_sounds:
            winsys.play_sound(self.s.sound_done)
        q = self.queue(it.queue_id) if it.queue_id is not None else None
        if q and q.open_when_done and path:
            try:
                winsys.open_file(path)
            except Exception:
                pass
        self.bus.emit("finished", it)
        self._job_ended(it)
        if it.on_complete:
            self.bus.emit("countdown", it.on_complete, it.force_close)
        self._check_all_done()

    def _subtitles(self, it, path, langs):
        refused = video.download_subtitles(self.s, it, path, langs)
        if refused:
            self.bus.emit("message", "warn", "subtitles", ", ".join(refused))

    def friendly(self, e):
        """The text for the user: [template, [values]] (translated when it is shown)."""
        if isinstance(e, UserError):
            return e.message()
        if isinstance(e, net.NotResumable):
            return [N_("The server had trouble and can't resume this file, so it starts again from the beginning."), []]
        if isinstance(e, net.HttpError):
            if getattr(e, "challenge", False):
                return [N_("The site asks to confirm you are not a robot. Open the link in the browser, confirm there, then click Resume."), []]
            if e.code in (404, 410):
                return [N_("The file is not on the server (HTTP {}): the link may have expired or the file was removed. "
                           "Use Refresh download address with a new link from its web page."), [e.code]]
            if e.code in (401, 407):
                return [N_("The server asks for a login (HTTP {}): use \"Use authorization\" in Properties, or Options > Site Logins."), [e.code]]
            if e.code == 403:
                return [N_("The server refused Barq Download (HTTP 403, it lets only the browser in). Open the page in the browser "
                           "and click the link again, so it comes with the site's sign-in."), []]
            if e.code == 429:
                return [N_("The server is refusing for a moment (too many requests, HTTP 429). Try again in a few minutes."), []]
            if e.code == 416:
                return [N_("The server can't give the rest of this file (HTTP 416). Click Redownload."), []]
            return [N_("The server answered with an error (HTTP {})."), [e.code]]
        if isinstance(e, OSError) and winsys.is_bitlocker_error(e):
            return [N_("The drive of the download folder is locked by BitLocker. Unlock it in Windows, or choose another "
                       "folder (right-click the download > Properties)."), []]
        if isinstance(e, video.VideoError):
            return [str(e), []]
        text = str(e) or e.__class__.__name__
        low = text.lower()
        if "certificate" in low:
            return [N_("The secure connection to the server could not be checked: {}"), [text]]
        if any(w in low for w in ("getaddrinfo", "name or service", "nodename", "11001", "temporary failure in name")):
            return [N_("No internet connection - it will continue by itself when it is back…"), []]
        if "timed out" in low:
            return [N_("The server stopped answering (timed out). Click Resume to try again."), []]
        return [text, []]

    def _on_fail(self, it, e):
        msg = self.friendly(e)
        text = msg[0]
        if isinstance(e, net.NotResumable) and it.kind == HTTP:
            it.force_single = True
            it.segments = []
            it.downloaded = 0
            it.resumable = False
            self._delete_parts(it)
            with self.lock:
                self.jobs.pop(it.id, None)
            it.status = PAUSED
            it.phase = msg
            self.touch(it)
            threading.Timer(3, lambda: self.start(it)).start()
            return
        if text.startswith("No internet connection") and it.kind in (HTTP, FTP, VIDEO):
            with self.lock:
                self.jobs.pop(it.id, None)
            it.status = QUEUED
            it.phase = msg
            self.touch(it)
            threading.Thread(target=self._wait_for_internet, args=(it,), daemon=True).start()
            return
        it.status = ERROR
        it.error = msg
        it.phase = None
        if self.s.play_sounds:
            winsys.play_sound(self.s.sound_failed)
        self.touch(it)
        self.bus.emit("failed", it)
        q = self.queue(it.queue_id) if it.queue_id is not None else None
        if q and q.running and it.retry_count < q.retries:
            it.retry_count += 1
            it.status = QUEUED
        self._job_ended(it)

    def _wait_for_internet(self, it):
        import socket
        while not self._closing and it.status == QUEUED:
            try:
                socket.create_connection(("1.1.1.1", 443), timeout=5).close()
                break
            except OSError:
                try:
                    socket.getaddrinfo(util.host_of(it.url), 443)
                    break
                except OSError:
                    time.sleep(5)
        if it.status == QUEUED and not self._closing:
            it.phase = None
            self.start(it)

    def _on_stop(self, it):
        if it.status == RUNNING:
            it.status = PAUSED
        it.phase = None
        self.touch(it)
        self.bus.emit("stopped", it)
        self._job_ended(it)

    # ------------------------------------------------------------ queues running, all finished

    def schedule(self):
        if self._closing:
            return
        with self.lock:
            for q in self.queues:
                if not q.running:
                    continue
                items = self.queue_items(q.id)
                running = sum(1 for it in items if it.id in self.jobs)
                waiting = [it for it in items if it.id not in self.jobs and it.status == QUEUED]
                for it in waiting:
                    if running >= max(1, q.max_parallel):
                        break
                    if self.start(it):
                        running += 1
                if running == 0 and not any(it.status == QUEUED for it in items):
                    q.running = False
                    self.save_queues()
                    self.bus.emit("queues")
                    if self.s.play_sounds:
                        winsys.play_sound(self.s.sound_queue_done)
                    self.bus.emit("queue_done", q.id)
                    if q.when_done:
                        self.bus.emit("countdown", q.when_done, False)
            for it in list(self.items.values()):
                if it.status == QUEUED and it.id not in self.jobs and (it.queue_id is None or not self.queue(it.queue_id).running) \
                        and not str(it.phase or "").startswith("No internet") and not (isinstance(it.phase, list) and str(it.phase[0]).startswith("No internet")):
                    if it.queue_id is None and self._slot_free(it):
                        self.start(it)

    def _check_all_done(self):
        if self.s.when_all_done and not self.jobs and not any(q.running for q in self.queues) \
                and not any(it.status == QUEUED for it in self.items.values()):
            self.bus.emit("countdown", {1: 1, 2: 2, 3: 4, 4: 3}.get(self.s.when_all_done, 0), False)

    def power(self, action, force=False):
        """1 shut down, 2 sleep, 3 exit, 4 hibernate."""
        if action == 1:
            self.save()
            winsys.shut_down(force)
        elif action == 2:
            winsys.sleep()
        elif action == 4:
            winsys.hibernate()
        elif action == 3:
            self.bus.emit("exit")

    def _measure_speeds(self):
        """Speed and time left of the downloads made by the program's own connections (yt-dlp and torrents
        tell theirs)."""
        now = time.monotonic()
        for iid, job in list(self.jobs.items()):
            it = self.items.get(iid)
            if it is None or getattr(job, "own_speed", False) or it.status != RUNNING:
                continue
            m = self._meters.get(iid)
            if m is None:
                m = self._meters[iid] = SpeedMeter()
            it.speed = int(m.add(now, it.downloaded))
            it.eta = m.eta(it.size - it.downloaded) if it.size and it.size > 0 else -1
        for iid in list(self._meters):
            if iid not in self.jobs:
                self._meters.pop(iid, None)

    def _ticker(self):
        last_idle_check = 0
        while not self._closing:
            time.sleep(1)
            try:
                self._measure_speeds()
            except Exception as e:  # noqa
                self.log(f"speed: {e}")
            now = time.time()
            if self.s.limit_only_active and now - last_idle_check > 5:
                last_idle_check = now
                self.apply_limits()
            if int(now) % 20 == 0:
                try:
                    self._scheduler_tick()
                except Exception as e:  # noqa
                    self.log(f"scheduler: {e}")

    def _scheduler_tick(self):
        t = time.localtime()
        hm = time.strftime("%H:%M", t)
        today = time.strftime("%Y-%m-%d", t)
        for q in self.queues:
            key_start = (q.id, "start", today, hm)
            if q.start_enabled and q.start_time == hm and key_start not in self._fired:
                if (q.daily and (q.days >> t.tm_wday) & 1) or (not q.daily and q.once_date == today):
                    self._fired.add(key_start)
                    self.start_queue(q.id)
            key_stop = (q.id, "stop", today, hm)
            if q.stop_enabled and q.stop_time == hm and key_stop not in self._fired:
                self._fired.add(key_stop)
                if q.running:
                    self.stop_queue(q.id)
        self.update_wake_timer()

    def next_start(self, q, after=None):
        """The next time the scheduler starts this queue (epoch), or None."""
        if not q.start_enabled:
            return None
        try:
            hh, mm = [int(x) for x in q.start_time.split(":")]
        except ValueError:
            return None
        now = after or time.time()
        if not q.daily:
            try:
                y, mo, d = [int(x) for x in q.once_date.split("-")]
            except ValueError:
                return None
            ts = time.mktime((y, mo, d, hh, mm, 0, 0, 0, -1))
            return ts if ts > now else None
        lt = time.localtime(now)
        for add in range(0, 8):
            ts = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + add, hh, mm, 0, 0, 0, -1))
            wd = time.localtime(ts).tm_wday
            if ts > now and (q.days >> wd) & 1:
                return ts
        return None

    def update_wake_timer(self):
        times = [self.next_start(q) for q in self.queues if q.wake]
        times = [t for t in times if t]
        if times:
            self.wake.set(min(times) - 60)
        else:
            self.wake.cancel()

    # ------------------------------------------------------------ removing, moving, renaming

    def _delete_parts(self, it):
        paths = []
        if it.part_path:
            paths.append(it.part_path)
        if it.kind in (HTTP, FTP):
            paths.append(os.path.join(it.dir, it.file_name + ".part"))
        if it.kind == VIDEO:
            stem = os.path.join(it.dir, util.base_of(it.file_name))
            paths += glob.glob(glob.escape(stem) + ".*.part") + glob.glob(glob.escape(stem) + ".*.ytdl") + \
                glob.glob(glob.escape(stem) + ".part") + glob.glob(glob.escape(stem) + ".f*.*")
        for p in paths:
            try:
                if os.path.isfile(p):
                    os.remove(p)
            except OSError:
                pass

    def remove(self, items, delete_files=False):
        for it in items:
            job = self.jobs.get(it.id)
            if job:
                job.stop()
        end = time.time() + 5
        while any(it.id in self.jobs for it in items) and time.time() < end:
            time.sleep(0.05)
        with self.lock:
            for it in items:
                self.jobs.pop(it.id, None)
                if it.status != DONE:
                    self._delete_parts(it)
                if delete_files:
                    p = os.path.join(it.dir, it.file_name)
                    try:
                        if os.path.isdir(p) and it.kind == TORRENT:
                            shutil.rmtree(p, ignore_errors=True)
                        elif os.path.isfile(p):
                            os.remove(p)
                    except OSError:
                        pass
                if it.kind == TORRENT and it.info_hash:
                    for ext in (".resume", ".torrent"):
                        try:
                            os.remove(os.path.join(torrent.torrents_dir(), it.info_hash + ext))
                        except OSError:
                            pass
                self.items.pop(it.id, None)
                self.item_limiters.pop(it.id, None)
            self.dirty = True
        self.bus.emit("removed", [it.id for it in items])

    def remove_finished(self):
        done = [it for it in self.items.values() if it.status == DONE]
        self.remove(done)
        return len(done)

    def move_rename(self, it, new_dir, new_name):
        """Returns None or an error message."""
        new_name = util.sanitize(new_name)
        if it.status == DONE:
            src = os.path.join(it.dir, it.file_name)
            dst = os.path.join(new_dir, new_name)
            if os.path.normcase(os.path.abspath(src)) == os.path.normcase(os.path.abspath(dst)):
                return None
            if os.path.exists(dst):
                return "A file with this name is already in that folder, so nothing was moved. Choose another name."
            try:
                os.makedirs(new_dir, exist_ok=True)
                if os.path.exists(src):
                    shutil.move(src, dst)
            except OSError as e:
                return f"Could not move the file:\n\n{e}"
        else:
            if it.id in self.jobs:
                return "Stop the download first."
            old_part = it.part_path
            it.dir, it.file_name = new_dir, new_name
            if old_part and os.path.exists(old_part) and not self.s.temp_dir:
                new_part = os.path.join(new_dir, new_name + ".part")
                try:
                    os.makedirs(new_dir, exist_ok=True)
                    shutil.move(old_part, new_part)
                    it.part_path = new_part
                except OSError as e:
                    return f"Could not change where it is saved: {e}"
        it.dir, it.file_name = new_dir, new_name
        it.name_locked = True
        it.dir_locked = True
        self.touch(it)
        return None

    def refresh_address(self, it, url, cookies=None, referer=None, user_agent=None):
        it.url = url.strip()
        if cookies:
            it.cookies = cookies
        if referer:
            it.referer = referer
        if user_agent:
            it.user_agent = user_agent
        if it.status == ERROR:
            it.status = PAUSED
            it.error = None
        self.touch(it)

    # ------------------------------------------------------------ lists

    def export_ef2(self, items):
        return util.ef2_export(items)

    def export_text(self, items):
        return "\r\n".join(it.url for it in items) + "\r\n"

    def counts(self):
        running = [it for it in self.items.values() if it.id in self.jobs]
        speed = sum(it.speed for it in running)
        return len(running), speed, len(self.items)
