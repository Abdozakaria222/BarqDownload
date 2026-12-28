"""Torrents with libtorrent: magnet links and .torrent files, choosing files, people, trackers, sharing after
the download (minutes, ratio, upload limit) and continuing after a restart without checking all pieces again."""
import os
import tempfile
import threading
import time

from . import config, util
from .i18n import N_, UserError

try:
    import libtorrent as lt
except Exception:  # noqa
    lt = None


def available():
    return lt is not None


def torrents_dir():
    d = os.path.join(config.data_dir(), "torrents")
    os.makedirs(d, exist_ok=True)
    return d


def _hex(h):
    try:
        ih = h.info_hashes() if hasattr(h, "info_hashes") else None
        if ih is not None and ih.has_v1():
            return str(ih.v1)
    except Exception:
        pass
    return str(h.info_hash())


def parse_source(text):
    """A magnet link or a .torrent file → (add_torrent_params, torrent_info or None)."""
    t = (text or "").strip().strip('"')
    if t.lower().startswith("magnet:?"):
        try:
            atp = lt.parse_magnet_uri(t)
        except Exception:
            raise UserError("This is not a magnet link or a .torrent file")
        return atp, None
    if os.path.isfile(t):
        try:
            ti = lt.torrent_info(t)
        except Exception as e:  # noqa
            raise UserError("This .torrent file can't be read: {}", e)
        atp = lt.add_torrent_params()
        atp.ti = ti
        return atp, ti
    raise UserError("This is not a magnet link or a .torrent file")


def safe_paths(ti):
    fs = ti.files()
    for i in range(fs.num_files()):
        p = fs.file_path(i).replace("\\", "/")
        if p.startswith("/") or ".." in p.split("/") or (len(p) > 1 and p[1] == ":"):
            return False
    return True


def files_of(ti):
    fs = ti.files()
    return [(fs.file_path(i), fs.file_size(i)) for i in range(fs.num_files())]


def save_torrent_file(ti, hexhash):
    path = os.path.join(torrents_dir(), hexhash + ".torrent")
    if not os.path.exists(path):
        try:
            data = lt.bencode(lt.create_torrent(ti).generate())
            with open(path, "wb") as f:
                f.write(data)
        except Exception:
            return None
    return path


class Engine:
    """One libtorrent session for the whole program."""

    def __init__(self, settings, log=lambda m: None):
        self.s = settings
        self.log = log
        self.ses = None
        self.lock = threading.RLock()
        self.handles = {}          # hex → handle
        self.resume_events = {}    # hex → Event
        self.meta_events = {}
        self.errors = {}
        self._stop = False

    def ensure(self):
        with self.lock:
            if self.ses is not None:
                return self.ses
            if lt is None:
                raise IOError("libtorrent is missing")
            cat = lt.alert.category_t
            sp = {
                "listen_interfaces": "0.0.0.0:6881,[::]:6881",
                "enable_dht": True, "enable_lsd": True, "enable_upnp": True, "enable_natpmp": True,
                "alert_mask": cat.error_notification | cat.status_notification | cat.storage_notification,
                "upload_rate_limit": int(self.s.upload_kbs or 0) * 1024,
                "dht_bootstrap_nodes": "router.bittorrent.com:6881,dht.transmissionbt.com:6881,router.utorrent.com:6881,dht.libtorrent.org:25401",
                "user_agent": f"BarqDownload/{config.VERSION}",
                "peer_fingerprint": "-BQ1000-",
                "connections_limit": 400,
            }
            state = os.path.join(torrents_dir(), "session.state")
            params = None
            if os.path.exists(state):
                try:
                    with open(state, "rb") as f:
                        params = lt.read_session_params(f.read())
                    params.settings = sp
                except Exception:
                    params = None
            self.ses = lt.session(params) if params is not None else lt.session(sp)
            if params is not None:
                self.ses.apply_settings(sp)
            threading.Thread(target=self._alerts, daemon=True, name="torrent-alerts").start()
            return self.ses

    def apply_limits(self, download_bps=0):
        if self.ses is None:
            return
        self.ses.apply_settings({"upload_rate_limit": int(self.s.upload_kbs or 0) * 1024,
                                 "download_rate_limit": int(download_bps or 0)})

    def _alerts(self):
        while not self._stop:
            try:
                self.ses.wait_for_alert(500)
                for a in self.ses.pop_alerts():
                    self._alert(a)
            except Exception as e:  # noqa
                self.log(f"torrent alerts: {e}")
                time.sleep(1)

    def _alert(self, a):
        if isinstance(a, lt.save_resume_data_alert):
            hx = _hex(a.handle)
            try:
                data = lt.write_resume_data_buf(a.params)
                with open(os.path.join(torrents_dir(), hx + ".resume"), "wb") as f:
                    f.write(data)
            except Exception as e:  # noqa
                self.log(f"resume data: {e}")
            ev = self.resume_events.pop(hx, None)
            if ev:
                ev.set()
        elif isinstance(a, lt.save_resume_data_failed_alert):
            ev = self.resume_events.pop(_hex(a.handle), None)
            if ev:
                ev.set()
        elif isinstance(a, lt.metadata_received_alert):
            ev = self.meta_events.get(_hex(a.handle))
            if ev:
                ev.set()
        elif isinstance(a, (lt.torrent_error_alert, lt.file_error_alert)):
            try:
                self.errors[_hex(a.handle)] = a.message()
            except Exception:
                pass

    def fetch_metadata(self, magnet, timeout=90, cancelled=lambda: False):
        """The file list of a magnet link, from the other computers (up to a minute and a half)."""
        ses = self.ensure()
        atp = lt.parse_magnet_uri(magnet)
        hx = str(atp.info_hashes.v1) if hasattr(atp, "info_hashes") else str(atp.info_hash)
        with self.lock:
            if hx in self.handles:
                h = self.handles[hx]
                if h.status().has_metadata:
                    return h.torrent_file()
                raise UserError("This torrent is already running (it may still be sharing its files). Wait a little, or exit Barq Download and open it again.")
        atp.save_path = tempfile.gettempdir()
        atp.trackers = list(atp.trackers) + [t for t in util.PUBLIC_TRACKERS if t not in atp.trackers]
        atp.flags = (atp.flags | lt.torrent_flags.upload_mode) & ~lt.torrent_flags.auto_managed & ~lt.torrent_flags.paused
        ev = threading.Event()
        self.meta_events[hx] = ev
        h = ses.add_torrent(atp)
        try:
            end = time.time() + timeout
            while time.time() < end and not cancelled():
                if ev.wait(0.5) or h.status().has_metadata:
                    ti = h.torrent_file()
                    if ti is not None:
                        return ti
            return None
        finally:
            self.meta_events.pop(hx, None)
            try:
                ses.remove_torrent(h)
            except Exception:
                pass

    def save_resume(self, h, wait=5.0):
        hx = _hex(h)
        ev = threading.Event()
        self.resume_events[hx] = ev
        try:
            h.save_resume_data(lt.save_resume_flags_t.save_info_dict)
        except Exception:
            self.resume_events.pop(hx, None)
            return
        ev.wait(wait)

    def remove(self, h):
        with self.lock:
            self.handles.pop(_hex(h), None)
            try:
                self.ses.remove_torrent(h)
            except Exception:
                pass

    def shutdown(self):
        if self.ses is None:
            return
        for h in list(self.handles.values()):
            try:
                h.pause()
                self.save_resume(h, 3)
            except Exception:
                pass
        try:
            data = lt.write_session_params_buf(self.ses.session_state())
            with open(os.path.join(torrents_dir(), "session.state"), "wb") as f:
                f.write(data)
        except Exception:
            pass
        self._stop = True


class TorrentJob:
    own_speed = True  # libtorrent tells the speed

    def __init__(self, item, engine, settings, on_phase, on_done, on_fail, on_stop, on_meta):
        self.item = item
        self.e = engine
        self.s = settings
        self.on_phase = on_phase
        self.on_done = on_done
        self.on_fail = on_fail
        self.on_stop = on_stop
        self.on_meta = on_meta
        self.h = None
        self.stopped = False
        self.zero_since = None

    def start(self):
        threading.Thread(target=self._run_safe, daemon=True, name=f"torrent-{self.item.id}").start()

    def stop(self):
        self.stopped = True

    def _run_safe(self):
        try:
            self._run()
        except Exception as e:  # noqa
            if self.h is not None:
                self.e.remove(self.h)
            if self.stopped:
                self.on_stop()
            else:
                self.on_fail(e)

    def _params(self):
        it = self.item
        resume = os.path.join(torrents_dir(), f"{it.info_hash}.resume") if it.info_hash else None
        atp = None
        if resume and os.path.exists(resume):
            try:
                with open(resume, "rb") as f:
                    atp = lt.read_resume_data(f.read())
            except Exception:
                atp = None
        if atp is None:
            src = it.torrent_file if it.torrent_file and os.path.exists(it.torrent_file) else it.url
            atp, _ti = parse_source(src)
        atp.save_path = it.dir
        trackers = list(atp.trackers)
        for t in list(util.PUBLIC_TRACKERS) + list(it.extra_trackers or []):
            if t not in trackers:
                trackers.append(t)
        atp.trackers = trackers
        if it.file_priorities and atp.ti is not None and len(it.file_priorities) == atp.ti.num_files():
            atp.file_priorities = [int(p) for p in it.file_priorities]
        atp.flags = atp.flags & ~lt.torrent_flags.auto_managed & ~lt.torrent_flags.paused & ~lt.torrent_flags.upload_mode
        return atp

    def _run(self):
        it = self.item
        ses = self.e.ensure()
        atp = self._params()
        hx = str(atp.info_hashes.v1) if hasattr(atp, "info_hashes") and atp.info_hashes.has_v1() else None
        with self.e.lock:
            if hx and hx in self.e.handles:
                raise UserError("This torrent is already running (it may still be sharing its files). Wait a little, or exit Barq Download and open it again.")
            self.h = h = ses.add_torrent(atp)
            hx = _hex(h)
            self.e.handles[hx] = h
        it.info_hash = hx
        if it.speed_limit and it.limiter_on:
            h.set_download_limit(int(it.speed_limit) * 1024)
        meta_done = False
        last_resume = time.time()
        while True:
            if self.stopped:
                h.pause()
                self.e.save_resume(h)
                self.e.remove(h)
                self.on_stop()
                return
            st = h.status()
            err = self.e.errors.pop(hx, None)
            ec = getattr(st, "errc", None)
            if ec is not None and ec.value() != 0:
                raise IOError(err or ec.message())
            if st.has_metadata and not meta_done:
                ti = h.torrent_file()
                if ti is not None:
                    if not safe_paths(ti):
                        raise UserError("This torrent has file names that lead out of its folder, so it was stopped to keep your other files safe.")
                    meta_done = True
                    it.torrent_file = save_torrent_file(ti, hx) or it.torrent_file
                    if not it.name_locked or not it.file_name:
                        it.file_name = ti.name()
                    if it.file_priorities and len(it.file_priorities) == ti.num_files():
                        h.prioritize_files([int(p) for p in it.file_priorities])
                    if it.first_last:
                        self.apply_first_last(True)
                    self.on_meta()
            it.size = st.total_wanted if st.has_metadata else -1
            it.downloaded = st.total_wanted_done
            it.speed = st.download_rate
            it.up_speed = st.upload_rate
            it.peers = st.num_peers
            it.seeds = st.num_seeds
            it.uploaded = st.all_time_upload
            it.eta = int((st.total_wanted - st.total_wanted_done) / st.download_rate) if st.download_rate > 0 and st.has_metadata else -1
            state = str(st.state).split(".")[-1]
            if not st.has_metadata:
                self.on_phase(N_("Getting the file list…"))
            elif state in ("checking_files", "checking_resume_data"):
                self.on_phase(N_("Checking the file"))
            elif st.is_finished or (st.total_wanted > 0 and st.total_wanted_done >= st.total_wanted):
                if not it.seeding:
                    it.seeding = True
                    it.seed_until = time.time() + max(0, int(self.s.seed_minutes or 0)) * 60
                ratio = (st.all_time_upload / st.total_wanted) if st.total_wanted else 0
                r = float(self.s.seed_ratio or 0)
                if time.time() >= it.seed_until or (r > 0 and ratio >= r):
                    h.pause()
                    self.e.save_resume(h)
                    self.e.remove(h)
                    it.seeding = False
                    self.on_done(os.path.join(it.dir, it.file_name))
                    return
                self.on_phase([N_("Sent to others: {} (ratio {})"), ["\u2066" + util.fmt_size(st.all_time_upload) + "\u2069", f"{ratio:.2f}"]])
            elif st.num_peers == 0:
                self.zero_since = None
                self.on_phase(N_("Looking for people who share this torrent…"))
            elif st.download_rate == 0:
                self.zero_since = self.zero_since or time.time()
                if time.time() - self.zero_since > 60:
                    if st.num_seeds == 0 and st.list_seeds == 0:
                        self.on_phase(N_("Nobody shares this torrent right now. It keeps looking and starts by itself as soon as someone does. If it stays like this, the torrent has no sharers left, or your internet provider or firewall blocks torrents."))
                    else:
                        self.on_phase(N_("Connected to people who send nothing yet (they don't have the missing pieces, or they are busy). Barq Download keeps looking for others who have the file."))
                else:
                    self.on_phase([N_("Downloading from {} people ({} of them have the whole file)"), [st.num_peers, st.num_seeds]])
            else:
                self.zero_since = None
                self.on_phase([N_("Downloading from {} people ({} of them have the whole file)"), [st.num_peers, st.num_seeds]])
            it.seconds_downloading += 1
            if time.time() - last_resume > 120 and h.need_save_resume_data():
                h.save_resume_data(lt.save_resume_flags_t.save_info_dict)
                last_resume = time.time()
            time.sleep(1)

    # ------------------------------------------------------------ from the progress window

    def apply_first_last(self, on):
        h = self.h
        if h is None or not h.status().has_metadata:
            return
        ti = h.torrent_file()
        n = ti.num_pieces()
        if n <= 0:
            return
        prio = 7 if on else 4
        for p in {0, n - 1}:
            h.piece_priority(p, prio)

    def set_priorities(self, prios):
        if self.h is not None:
            self.h.prioritize_files([int(p) for p in prios])

    def recheck(self):
        if self.h is not None:
            self.h.force_recheck()

    def add_tracker(self, url):
        if self.h is not None:
            self.h.add_tracker({"url": url, "tier": 0})

    def magnet(self):
        if self.h is not None:
            try:
                return lt.make_magnet_uri(self.h)
            except Exception:
                pass
        return None

    def peers(self):
        out = []
        if self.h is None:
            return out
        try:
            for p in self.h.get_peer_info():
                ip = p.ip[0] if isinstance(p.ip, tuple) else str(p.ip)
                client = p.client.decode("utf-8", "replace") if isinstance(p.client, bytes) else str(p.client)
                out.append((ip, client, p.progress, p.down_speed, p.up_speed))
        except Exception:
            pass
        return out

    def trackers(self):
        out = []
        if self.h is None:
            return out
        try:
            for t in self.h.trackers():
                msg = ""
                working = None
                for ep in t.get("endpoints", []) or []:
                    for ih in ep.get("info_hashes", []) or []:
                        if ih.get("message"):
                            msg = ih.get("message")
                        if ih.get("fails", 0) == 0 and ih.get("start_sent"):
                            working = True
                        elif ih.get("fails", 0) > 0 and working is None:
                            working = False
                            le = ih.get("last_error")
                            if le and not msg:
                                try:
                                    msg = le.message() if hasattr(le, "message") else str(le)
                                except Exception:
                                    pass
                out.append((t.get("url"), working, msg))
        except Exception:
            pass
        return out

    def files(self):
        if self.h is None or not self.h.status().has_metadata:
            return []
        ti = self.h.torrent_file()
        prog = self.h.file_progress()
        prios = self.h.get_file_priorities()
        fs = ti.files()
        return [(fs.file_path(i), fs.file_size(i), prog[i] if i < len(prog) else 0, prios[i] if i < len(prios) else 4)
                for i in range(fs.num_files())]
