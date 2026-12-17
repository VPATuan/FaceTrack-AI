from contextlib import contextmanager
from dataclasses import dataclass, field
from threading import Lock
from time import monotonic


@dataclass
class StationScan:
    lock: Lock = field(default_factory=Lock)
    last_request: float = 0
    stream_id: str = ""
    sequence: int = 0
    identity: tuple | None = None
    matched_at: float = 0
    frames: set = field(default_factory=set)
    cooldown_until: float = 0

    def reset(self):
        self.identity = None
        self.frames.clear()
        self.matched_at = 0

    def begin(self, stream_id, sequence):
        if self.stream_id != stream_id or sequence != self.sequence + 1:
            self.reset()
        self.stream_id, self.sequence = stream_id, sequence

    def observe(self, identity, digest, now):
        if identity != self.identity or now - self.matched_at > 5:
            self.reset()
        if digest in self.frames:
            self.reset()
            return 0
        self.identity = identity
        self.matched_at = now
        self.frames.add(digest)
        return len(self.frames)


class StationScans:
    """Short-lived progress owned by a single Waitress process."""

    def __init__(self):
        self._lock = Lock()
        self._scans = {}

    @contextmanager
    def acquire(self, owner):
        now = monotonic()
        with self._lock:
            for key, scan in list(self._scans.items()):
                if not scan.lock.locked() and now - scan.last_request > 60:
                    del self._scans[key]
            scan = self._scans.get(owner)
            if scan is None and len(self._scans) < 128:
                scan = self._scans[owner] = StationScan(last_request=now - 5)
            if scan is not None and not scan.lock.acquire(blocking=False):
                scan = None
        try:
            yield scan
        finally:
            if scan is not None:
                scan.lock.release()
