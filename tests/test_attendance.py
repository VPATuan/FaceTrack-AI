from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
import re
import secrets
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from flask_migrate import upgrade
from sqlalchemy import event, select

from facetrack import create_app
from facetrack.ai.recognition import MODEL_ID, PIPELINE_VERSION, FaceError
from facetrack.extensions import db
from facetrack.models import Attendance, AttendanceRequest, CalendarException, Employee, FaceProfile, User
from facetrack.services import attendance as rules
from werkzeug.security import generate_password_hash


PASSWORD = "attendance-fixture-only"
ZONE = ZoneInfo("Asia/Ho_Chi_Minh")


class FixtureVerifier:
    def verify(self, stream, reference):
        payload = stream.read()
        if payload == b"invalid":
            raise FaceError("INVALID_IMAGE", "Ảnh lỗi.")
        return (True, 0.92) if payload == reference else (False, 0.23)


class AttendanceTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        path = (Path(folder) / "attendance.sqlite").as_posix()
        self.app = create_app({"LEGACY_EMPLOYEE_MODE": True,
            "TESTING": True, "SECRET_KEY": secrets.token_hex(32), "SQLALCHEMY_DATABASE_URI": f"sqlite:///{path}",
            "FACE_USER_LIMIT": 100, "FACE_IP_LIMIT": 100, "LOGIN_USERNAME_LIMIT": 100,
        })
        self.app.extensions["face_recognition"] = FixtureVerifier()
        self.addCleanup(self.dispose_database)
        self.set_time(7, 8)
        self.enterContext(patch.object(rules, "utc_now", side_effect=lambda: self.now))
        self.ids = {}
        with self.app.app_context():
            upgrade()
            with db.engine.connect() as connection:
                self.assertEqual(connection.exec_driver_sql("PRAGMA journal_mode=WAL").scalar(), "wal")
            password = generate_password_hash(PASSWORD)
            admin = User(username_normalized="admin", role="admin", password_hash=password)
            db.session.add(admin)
            db.session.flush()
            self.admin_id = admin.id
            for name in ("alice", "bob"):
                user = User(username_normalized=name, role="employee", password_hash=password)
                db.session.add(user)
                db.session.flush()
                employee = Employee(user_id=user.id, employee_code=name, display_name=name, start_date=date(2020, 1, 1))
                db.session.add(employee)
                db.session.flush()
                self.ids[name] = employee.id
                db.session.add(FaceProfile(employee_id=employee.id, revision_id=uuid4(), embedding_blob=name.encode(),
                                           model_id=MODEL_ID, pipeline_version=PIPELINE_VERSION, sample_count=3,
                                           enrolled_by_user_id=admin.id))
            db.session.commit()
        self.client = self.app.test_client()
        self.login(self.client)

    def dispose_database(self):
        with self.app.app_context():
            db.engine.dispose()

    def set_time(self, day, hour, minute=0, second=0):
        self.now = datetime(2026, 12, day, hour, minute, second, tzinfo=ZONE)

    def csrf(self, client, path):
        return re.search(rb'name="csrf_token" value="([^"]+)"', client.get(path).data)[1].decode()

    def login(self, client, name="alice"):
        response = client.post("/login", data={
            "username": name, "password": PASSWORD, "csrf_token": self.csrf(client, "/login"),
        })
        self.assertEqual(response.status_code, 303)

    def action(self, action, *, client=None, key=None, payload=b"alice", csrf=None, extra=None):
        client = client or self.client
        csrf = csrf or self.csrf(client, "/attendance")
        data = {} if payload is None else {"image": (BytesIO(payload), "frame.jpg")}
        if extra:
            data.update(extra)
        return client.post(f"/api/attendance/{action}", data=data, headers={
            "X-CSRFToken": csrf, "Idempotency-Key": str(key or uuid4()),
        })

    def today(self):
        return self.client.get("/api/attendance/today").json

    def test_check_in_and_out_on_time_and_full_day(self):
        result = self.action("check-in", extra={"employee_id": str(self.ids["bob"]), "timestamp": "2020-01-01"})
        self.assertEqual(result.status_code, 201, result.json)
        self.assertEqual(result.json["recorded_at_utc"], "2026-12-07T01:00:00+00:00")
        self.assertEqual(result.json["today"]["late_minutes"], 0)
        self.assertIn("on_time", result.json["today"]["flags"])
        self.set_time(7, 17)
        result = self.action("check-out")
        self.assertEqual(result.status_code, 201)
        self.assertIn("full_day", result.json["today"]["flags"])
        self.assertEqual(result.json["today"]["worked_minutes"], 480)
        with self.app.app_context():
            row = db.session.scalar(select(Attendance))
            self.assertEqual(row.employee_id, self.ids["alice"])
            self.assertEqual(row.check_out_utc.isoformat(), "2026-12-07T10:00:00+00:00")
            self.assertIsNone(row.schedule_id)

    def test_late_and_early_together_with_partial_lunch(self):
        self.set_time(7, 8, 25)
        self.assertEqual(self.action("check-in").json["today"]["late_minutes"], 25)
        self.set_time(7, 12, 30)
        day = self.action("check-out").json["today"]
        self.assertEqual(day["early_minutes"], 270)
        self.assertEqual(day["worked_minutes"], 215)
        self.assertTrue({"late", "early_leave"}.issubset(day["flags"]))
        self.assertNotIn("full_day", day["flags"])

    def test_check_in_during_lunch_only_deducts_remaining_break(self):
        self.set_time(7, 12, 45)
        self.assertEqual(self.action("check-in").status_code, 201)
        self.set_time(7, 17)
        self.assertEqual(self.action("check-out").json["today"]["worked_minutes"], 240)

    def test_work_entirely_inside_lunch_counts_zero(self):
        self.set_time(7, 12, 15)
        self.assertEqual(self.action("check-in").status_code, 201)
        self.set_time(7, 12, 45)
        self.assertEqual(self.action("check-out").json["today"]["worked_minutes"], 0)

    def test_duplicates_and_receipt_replay_across_midnight(self):
        check_in_key, check_out_key = uuid4(), uuid4()
        original = self.action("check-in", key=check_in_key)
        self.assertEqual(original.status_code, 201)
        retry = self.action("check-in", key=check_in_key, payload=None)
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(retry.json["recorded_at_utc"], original.json["recorded_at_utc"])
        self.assertEqual(self.action("check-in").json["error"]["code"], "ALREADY_CHECKED_IN")
        self.set_time(7, 17)
        self.assertEqual(self.action("check-out", key=check_in_key).json["error"]["code"], "REQUEST_KEY_CONFLICT")
        self.assertEqual(self.action("check-out", key=check_out_key).status_code, 201)
        self.assertEqual(self.action("check-out").json["error"]["code"], "ALREADY_CHECKED_OUT")
        self.set_time(8, 0, 1)
        retry = self.action("check-out", key=check_out_key, payload=None)
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(retry.json["work_date"], "2026-12-07")
        self.assertEqual(retry.json["today"]["work_date"], "2026-12-08")

    def test_check_out_before_check_in(self):
        response = self.action("check-out")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json["error"]["code"], "CHECK_IN_REQUIRED")
        self.action("check-in")
        self.assertEqual(self.action("check-out").json["error"]["code"], "CHECK_OUT_TOO_EARLY")

    def test_receipt_failure_rolls_back_attendance_write(self):
        def fail_receipt(_connection, _cursor, statement, _parameters, _context, _executemany):
            if statement.lstrip().upper().startswith("INSERT INTO ATTENDANCE_REQUESTS"):
                raise RuntimeError("Rollback test fixture")

        with self.app.app_context():
            engine = db.engine
        event.listen(engine, "before_cursor_execute", fail_receipt)
        try:
            with self.assertRaisesRegex(RuntimeError, "Rollback test fixture"):
                self.action("check-in")
        finally:
            event.remove(engine, "before_cursor_execute", fail_receipt)
        with self.app.app_context():
            self.assertIsNone(db.session.scalar(select(Attendance)))
            self.assertIsNone(db.session.scalar(select(AttendanceRequest)))
        self.assertEqual(self.action("check-in").status_code, 201)

    def test_missing_check_out_and_local_day_rollover(self):
        self.set_time(7, 16, 59)
        self.assertEqual(self.action("check-in").status_code, 201)
        self.set_time(7, 23, 59)
        self.assertEqual(self.today()["status"], "in_progress")
        self.set_time(8, 0, 0)
        self.assertEqual(self.today()["status"], "pending")
        self.assertEqual(self.action("check-out").json["error"]["code"], "CHECK_IN_REQUIRED")
        with self.app.app_context():
            state = rules.day_state(db.session.get(Employee, self.ids["alice"]), date(2026, 12, 7), self.now).summary()
            self.assertIn("missing_check_out", state["flags"])
            self.assertIsNone(state["worked_minutes"])

    def test_absence_only_after_shift_and_during_employment_on_workday(self):
        self.set_time(7, 16, 59, 59)
        self.assertEqual(self.today()["status"], "pending")
        self.set_time(7, 17)
        self.assertEqual(self.today()["status"], "absent")
        self.assertEqual(self.action("check-in").json["error"]["code"], "CHECK_IN_CLOSED")
        with self.app.app_context():
            employee = db.session.get(Employee, self.ids["alice"])
            self.assertEqual(rules.day_state(employee, date(2026, 12, 8), self.now).summary()["status"], "future")
            employee.end_date = date(2026, 12, 6)
            db.session.commit()
        self.assertEqual(self.today()["status"], "outside_employment")

    def test_weekend_and_calendar_exception(self):
        self.set_time(12, 19)
        self.assertEqual(self.today()["status"], "day_off")
        self.assertEqual(self.action("check-in").json["error"]["code"], "DAY_OFF")
        self.set_time(7, 19)
        with self.app.app_context():
            db.session.add(CalendarException(work_date=date(2026, 12, 7), label="Nghỉ", created_by_user_id=self.admin_id))
            db.session.commit()
        self.assertEqual(self.today()["status"], "day_off")

    def test_wrong_identity_invalid_image_and_unregistered_are_rejected(self):
        result = self.action("check-in", payload=b"bob", extra={"employee_id": str(self.ids["bob"])})
        self.assertEqual(result.status_code, 422)
        self.assertEqual(result.json["similarity"], 0.23)
        self.assertEqual(self.action("check-in", payload=b"invalid").json["error"]["code"], "INVALID_IMAGE")
        with self.app.app_context():
            self.assertIsNone(db.session.scalar(select(Attendance)))
            db.session.delete(db.session.get(FaceProfile, self.ids["alice"]))
            db.session.commit()
        self.assertEqual(self.action("check-in").json["error"]["code"], "PROFILE_REQUIRED")

    def test_revoked_session_and_old_session_receipt(self):
        csrf = self.csrf(self.client, "/attendance")
        key = uuid4()
        self.assertEqual(self.action("check-in", key=key).status_code, 201)
        new_client = self.app.test_client()
        self.login(new_client)
        self.assertEqual(self.action("check-out", csrf=csrf).status_code, 401)
        self.assertEqual(self.action("check-in", client=new_client, key=key).json["error"]["code"], "REQUEST_KEY_CONFLICT")

    def test_session_replaced_while_model_is_running(self):
        test = self

        class ReplacingVerifier:
            def verify(self, _stream, _reference):
                with ThreadPoolExecutor(1) as pool:
                    pool.submit(test.login, test.app.test_client()).result(timeout=8)
                return True, .92

        self.app.extensions["face_recognition"] = ReplacingVerifier()
        result = self.action("check-in")
        self.assertEqual(result.status_code, 401)
        self.assertEqual(result.json["error"]["code"], "SESSION_REPLACED")
        with self.app.app_context():
            self.assertIsNone(db.session.scalar(select(Attendance)))

    def test_verification_expires_and_cannot_cross_local_midnight(self):
        with patch("facetrack.blueprints.attendance.monotonic", side_effect=[0, 31]):
            self.assertEqual(self.action("check-in").json["error"]["code"], "FACE_PROOF_EXPIRED")
        self.action("check-in")
        self.set_time(7, 23, 59, 59)
        test = self

        class MidnightVerifier:
            def verify(self, _stream, _reference):
                test.set_time(8, 0, 0)
                return True, .92

        self.app.extensions["face_recognition"] = MidnightVerifier()
        self.assertEqual(self.action("check-out").json["error"]["code"], "FACE_PROOF_EXPIRED")

    def race(self, action, keys):
        barrier = Barrier(2)
        csrf = self.csrf(self.client, "/attendance")
        cookie = self.client.get_cookie("session")
        test = self

        class ParallelVerifier(FixtureVerifier):
            def verify(self, stream, reference):
                barrier.wait(timeout=8)
                return super().verify(stream, reference)

        def attempt(key):
            client = test.app.test_client()
            client.set_cookie(cookie.key, cookie.value, domain=cookie.domain)
            return test.action(action, key=key, client=client, csrf=csrf)

        self.app.extensions["face_recognition"] = ParallelVerifier()
        with ThreadPoolExecutor(2) as pool:
            return list(pool.map(attempt, keys))

    def test_concurrent_check_in_different_keys_and_check_out_same_key(self):
        responses = self.race("check-in", (uuid4(), uuid4()))
        self.assertEqual(sorted(result.status_code for result in responses), [201, 409])
        self.set_time(7, 17)
        key = uuid4()
        responses = self.race("check-out", (key, key))
        self.assertEqual(sorted(result.status_code for result in responses), [200, 201])
        self.assertEqual(responses[0].json["recorded_at_utc"], responses[1].json["recorded_at_utc"])
        with self.app.app_context():
            self.assertEqual(len(db.session.scalars(select(Attendance)).all()), 1)
            self.assertEqual(len(db.session.scalars(select(AttendanceRequest)).all()), 2)

