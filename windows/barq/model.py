"""Downloads, their parts and queues, as saved in the data folder."""
import threading
import time

# status
QUEUED, WAITING, RUNNING, PAUSED, DONE, ERROR = "queued", "waiting", "running", "paused", "done", "error"
# kinds
HTTP, FTP, VIDEO, TORRENT = "http", "ftp", "video", "torrent"


class Segment:
    """Bytes [start, end] of a file (end inclusive, -1 = until the stream ends); downloaded counts from start."""
    __slots__ = ("start", "end", "downloaded", "active", "state", "lock")

    def __init__(self, start, end, downloaded=0):
        self.start = start
        self.end = end
        self.downloaded = downloaded
        self.active = False
        self.state = ""          # "Receiving data…", "Waiting", "Finished" (shown in the progress window)
        self.lock = threading.Lock()

    @property
    def pos(self):
        return self.start + self.downloaded

    @property
    def done(self):
        return self.end >= 0 and self.start + self.downloaded > self.end

    @property
    def remaining(self):
        return float("inf") if self.end < 0 else self.end - self.pos + 1


_SAVED = (
    "id", "kind", "url", "file_name", "dir", "category", "size", "downloaded", "status", "error", "resumable",
    "connections", "referer", "parent_page", "cookies", "user_agent", "description", "checksum", "auth_user",
    "auth_pass", "queue_id", "queue_pos", "date_added", "last_try", "date_done", "server_time", "speed_limit",
    "limiter_on", "on_complete", "force_close", "show_complete", "name_locked", "dir_locked", "overwrite",
    "retry_count", "v_quality", "v_title", "v_subs", "v_start", "v_end", "v_exact", "v_number", "v_format",
    "info_hash", "torrent_file", "first_last", "file_priorities", "extra_trackers", "seconds_downloading",
    "part_path", "group", "group_limit", "v_audio_url", "cookie_file", "post_data", "seed_until",
    "v_streams", "v_plan_time", "v_stream_index",
)


class Item:
    def __init__(self, id, kind, url):
        self.id = id
        self.kind = kind
        self.url = url
        self.file_name = ""
        self.dir = ""
        self.category = ""
        self.size = -1
        self.downloaded = 0
        self.status = PAUSED
        self.error = None
        self.resumable = None
        self.connections = 8
        self.segments = []
        self.referer = None
        self.parent_page = None
        self.cookies = None
        self.user_agent = None
        self.description = None
        self.checksum = None
        self.auth_user = None
        self.auth_pass = None
        self.queue_id = None
        self.queue_pos = 0
        self.date_added = time.time()
        self.last_try = 0
        self.date_done = 0
        self.server_time = 0
        self.speed_limit = 0          # KB/s
        self.limiter_on = False
        self.on_complete = 0          # 0 nothing, 1 shut down, 2 sleep, 3 exit, 4 hibernate
        self.force_close = False
        self.show_complete = True
        self.name_locked = False
        self.dir_locked = False
        self.overwrite = False
        self.retry_count = 0
        # video
        self.v_quality = None
        self.v_title = None
        self.v_subs = False
        self.v_start = -1.0
        self.v_end = -1.0
        self.v_exact = False
        self.v_number = 0
        self.v_format = None
        # torrent
        self.info_hash = None
        self.torrent_file = None
        self.first_last = False
        self.file_priorities = None
        self.extra_trackers = []
        self.seconds_downloading = 0
        self.part_path = ""
        self.group = 0               # downloads added together (playlist, batch)
        self.group_limit = 0         # files of the group at the same time (0 = no limit)
        self.v_audio_url = None
        self.v_streams = None        # the picture and the sound of a video, downloaded with the program's own connections
        self.v_plan_time = 0
        self.v_stream_index = 0
        self.cookie_file = None
        self.post_data = None
        self.seed_until = 0
        # runtime only
        self.seg_size = 0            # size of the file the parts belong to, when it is not the whole download (videos)
        self.speed = 0
        self.eta = -1
        self.phase = None
        self.peers = 0
        self.seeds = 0
        self.up_speed = 0
        self.uploaded = 0
        self.seeding = False
        self.lock = threading.Lock()

    @property
    def progress(self):
        return max(0.0, min(1.0, self.downloaded / self.size)) if self.size and self.size > 0 else 0.0

    def to_dict(self):
        d = {k: getattr(self, k) for k in _SAVED}
        d["segments"] = [[s.start, s.end, s.downloaded] for s in list(self.segments)]
        return d

    @classmethod
    def from_dict(cls, d):
        it = cls(d["id"], d.get("kind", HTTP), d["url"])
        for k in _SAVED:
            if k in d and k not in ("id", "kind", "url"):
                setattr(it, k, d[k])
        it.segments = [Segment(a, b, c) for a, b, c in d.get("segments", [])]
        if it.extra_trackers is None:
            it.extra_trackers = []
        return it


class Queue:
    _FIELDS = ("id", "name", "max_parallel", "retries", "save_dir", "open_when_done", "start_enabled", "start_time",
               "daily", "days", "once_date", "wake", "start_on_app_start", "stop_enabled", "stop_time", "when_done", "running")

    def __init__(self, id, name):
        self.id = id
        self.name = name
        self.max_parallel = 1
        self.retries = 3
        self.save_dir = ""
        self.open_when_done = False
        self.start_enabled = False
        self.start_time = "02:00"
        self.daily = True
        self.days = 0x7F            # bit 0 Monday … bit 6 Sunday
        self.once_date = ""
        self.wake = False
        self.start_on_app_start = False
        self.stop_enabled = False
        self.stop_time = "07:00"
        self.when_done = 0          # same values as Item.on_complete
        self.running = False

    def to_dict(self):
        return {k: getattr(self, k) for k in self._FIELDS}

    @classmethod
    def from_dict(cls, d):
        q = cls(d["id"], d.get("name", ""))
        for k in cls._FIELDS:
            if k in d:
                setattr(q, k, d[k])
        return q
