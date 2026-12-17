from collections import Counter
from datetime import timezone
from dataclasses import dataclass, field
from threading import Lock, Timer
from time import monotonic


from ..ai.enrollment import reference
from ..ai.recognition import MODEL_ID, PIPELINE_VERSION
from ..extensions import db
from ..models import Student
from .accounts import audit
from .classroom import add_to_open_roster, local_now


SAMPLE_TARGET = 20
MAX_BATCH_FRAMES = 4
MAX_CAPTURE_ATTEMPTS = 60
TIMEOUT_SECONDS = 180
MAX_DRAFTS = 32


@dataclass
class EnrollmentDraft:
    owner: tuple
    fields: dict
    deadline: float
    samples: list = field(default_factory=list)
    fingerprints: set = field(default_factory=set)
    processed: int = 0
    rejected: Counter = field(default_factory=Counter)
    state_lock: Lock = field(default_factory=Lock)
    frame_lock: Lock = field(default_factory=Lock)
    next_frame_at: float = 0
    last_batch: tuple | None = None
    complete: bool = False
    closed: bool = False
    timer: Timer | None = None

    def clear(self):
        self.fields.clear()
        self.samples.clear()
        self.fingerprints.clear()
        self.last_batch = None


class EnrollmentStore:
    """Bounded transient state for the single Waitress process."""

    def __init__(self):
        self._lock = Lock()
        self._drafts = {}

    def start(self, key, owner, fields):
        with self._lock:
            existing = self._drafts.get(key)
            if existing:
                return existing if existing.owner == owner else None
            if len(self._drafts) >= MAX_DRAFTS or any(
                draft.owner[0] == owner[0] and not draft.complete for draft in self._drafts.values()
            ):
                return None
            draft = EnrollmentDraft(owner, fields, monotonic() + TIMEOUT_SECONDS)
            self._drafts[key] = draft
            draft.timer = Timer(TIMEOUT_SECONDS, self.remove, args=(key, draft))
            draft.timer.daemon = True
            draft.timer.start()
            return draft

    def get(self, key, owner):
        with self._lock:
            draft = self._drafts.get(key)
            return draft if draft and draft.owner == owner else None

    def remove(self, key, draft, *, preserve_complete=False):
        with draft.state_lock:
            if preserve_complete and draft.complete:
                return False
            draft.closed = True
            draft.clear()
            draft.timer.cancel()
            with self._lock:
                if self._drafts.get(key) is draft:
                    del self._drafts[key]
            return True


def save_student(key, draft):
    actor, organization_id, _ = draft.owner
    now = local_now()
    student = Student(
        **draft.fields, organization_id=organization_id, active=True, registered_on=now.date(),
        face_reference=reference(draft.samples), face_revision=key, face_model=MODEL_ID,
        face_pipeline=PIPELINE_VERSION, consent_at=now.astimezone(timezone.utc),
    )
    db.session.add(student)
    db.session.flush()
    add_to_open_roster(student, now)
    audit(actor, student.id, "student_created", target_type="student")
    audit(actor, student.id, "student_face_saved", target_type="student")
    db.session.commit()
