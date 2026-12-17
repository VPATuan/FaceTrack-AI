import re
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zoneinfo import ZoneInfo

from openpyxl import load_workbook
from werkzeug.security import generate_password_hash

from facetrack import create_app
from facetrack.ai.recognition import FaceRecognitionService
from facetrack.extensions import db
from facetrack.models import AdminAuditEvent, ClassroomMark, Organization, Student, User
from test_kiosk import Detector, Recognizer, image


PASSWORD = "fixture-only-password"


class StudentRecoveryTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.app = create_app({"TESTING": True, "SECRET_KEY": "fixture",
                               "SQLALCHEMY_DATABASE_URI": "sqlite:///" + Path(folder, "recovery.sqlite3").as_posix(),
                               "LEGACY_EMPLOYEE_MODE": False})
        self.addCleanup(self.dispose)
        self.service = FaceRecognitionService(lambda: (Detector(), Recognizer()))
        self.app.extensions["face_recognition"] = self.service
        with self.app.app_context():
            db.create_all()
            db.session.add_all([Organization(id=1, name="A"), Organization(id=2, name="B")])
            db.session.flush()
            digest = generate_password_hash(PASSWORD)
            db.session.add_all([User(username_normalized=name, organization_id=org, role="admin", password_hash=digest)
                                for name, org in (("manager-a", 1), ("station-a", 1), ("manager-b", 2))])
            db.session.commit()
        self.manager = self.app.test_client()
        self.station = self.app.test_client()
        self.other = self.app.test_client()
        self.manager_token = self.login(self.manager, "manager-a")
        self.station_token = self.login(self.station, "station-a")
        self.other_token = self.login(self.other, "manager-b")
        self.enterContext(patch("facetrack.services.classroom.local_now",
                                return_value=datetime(2026, 12, 10, 8, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh"))))

    def dispose(self):
        with self.app.app_context():
            db.engine.dispose()

    @staticmethod
    def token(page):
        return re.search(rb'name="csrf_token" value="([^"]+)"', page.data)[1].decode()

    def login(self, client, username):
        response = client.post("/login", data={
            "csrf_token": self.token(client.get("/login")), "username": username, "password": PASSWORD,
        })
        self.assertEqual(response.status_code, 303)
        return self.token(client.get("/classroom/"))

    def enroll(self, code, identity):
        response = self.manager.post("/classroom/students/new", data={
            "csrf_token": self.manager_token, "code": code, "name": f"Fixture {code}", "class_name": "DA1",
        })
        student_id = int(response.location.split("/")[-2])
        saved = self.manager.post(f"/classroom/faces/{student_id}", headers={"X-CSRFToken": self.manager_token},
                                  data={"kiosk_consent": "yes", "images": [image(identity) for _ in range(3)]})
        self.assertEqual(saved.status_code, 201)
        return student_id

    def operate(self, student_id, action, **data):
        return self.manager.post(f"/classroom/students/{student_id}/{action}",
                                 data={"csrf_token": self.manager_token, **data})

    def scan(self, identity):
        return self.station.post("/classroom/station/mark", headers={"X-CSRFToken": self.station_token},
                                 data={"image": image(identity)})

    def open_station(self):
        response = self.station.post("/classroom/attendance", data={"csrf_token": self.station_token})
        self.assertEqual(response.location, "/classroom/station")

    def counters(self, number):
        page = self.manager.get("/classroom/").data.decode("utf-8")
        for title in ("Tổng số sinh viên", "Đã đăng ký khuôn mặt"):
            self.assertIn(f'{title}</h2><strong class="fs-3">{number}</strong>', page)

    def test_soft_delete_restore_and_history(self):
        first = self.enroll("SV01", 0)
        second = self.enroll("SV02", 1)
        self.open_station()
        recorded = self.scan(0)
        self.assertEqual(recorded.status_code, 201)
        self.counters(2)
        self.assertEqual(self.operate(first, "delete").status_code, 303)
        self.assertEqual(self.operate(second, "delete").status_code, 303)
        self.counters(0)
        self.assertEqual(self.scan(0).json["error"]["code"], "UNKNOWN_FACE")
        self.assertNotIn(b"SV01", self.manager.get("/classroom/students").data)
        trash = self.manager.get("/classroom/students?view=trash&q=SV01&class=DA1").data
        self.assertIn(b"manager-a", trash)
        self.assertIn(b"SV01", trash)
        self.assertNotIn(b"SV02", trash)
        self.assertIn(b"SV01", self.manager.get("/classroom/history?on=2026-12-10").data)
        self.assertEqual(self.operate(first, "restore").status_code, 303)
        self.assertEqual(self.operate(second, "restore").status_code, 303)
        self.counters(2)
        self.assertEqual(self.scan(0).json["stamp"], recorded.json["stamp"])
        self.assertEqual(self.scan(1).status_code, 201)

    def test_purge_reauth_and_tenant_scope(self):
        first = self.enroll("SV01", 0)
        second = self.enroll("SV02", 1)
        self.open_station()
        self.assertEqual(self.scan(0).status_code, 201)
        self.assertEqual(self.operate(first, "purge", code="SV01", password=PASSWORD).status_code, 404)
        for action in ("delete", "restore", "purge"):
            path = f"/classroom/students/{first}/{action}"
            self.assertEqual(self.other.post(path, data={"csrf_token": self.other_token}).status_code, 404)
            anonymous = self.app.test_client()
            guest_token = self.token(anonymous.get("/login"))
            self.assertEqual(anonymous.post(path, data={"csrf_token": guest_token}).status_code, 302)
        self.assertEqual(self.manager.post(f"/classroom/students/{first}/delete").status_code, 400)
        self.operate(first, "delete")
        self.assertEqual(self.other.post(f"/classroom/students/{first}/purge",
                                        data={"csrf_token": self.other_token, "code": "SV01", "password": PASSWORD}).status_code, 404)
        self.assertEqual(self.operate(first, "purge", code="wrong", password=PASSWORD).status_code, 400)
        self.assertEqual(self.operate(first, "purge", code="SV01", password="wrong").status_code, 401)
        self.assertEqual(self.operate(first, "purge", code="SV01", password=PASSWORD).status_code, 303)
        self.assertEqual(self.scan(1).status_code, 201)
        export = self.manager.get("/classroom/history.xlsx?on=2026-12-10")
        rows = list(load_workbook(BytesIO(export.data), read_only=True).active.values)[1:]
        self.assertIn((None, "Đã gỡ định danh"), [(row[1], row[2]) for row in rows])
        self.assertEqual(len(rows), 2)
        with self.app.app_context():
            self.assertIsNone(db.session.get(Student, first))
            self.assertIsNotNone(db.session.get(Student, second).face_reference)
            detached = db.session.scalar(db.select(ClassroomMark).filter_by(student_id=None))
            self.assertIsNone(detached.name)
            self.assertIsNone(detached.code)
            self.assertIsNotNone(detached.marked_at)
            actions = db.session.scalars(db.select(AdminAuditEvent.action).filter_by(target_type="student", target_id=first)).all()
            self.assertIn("student_purged", actions)

    def test_code_conflict_on_restore(self):
        original = self.enroll("SV01", 0)
        self.operate(original, "delete")
        replacement = self.enroll("SV01", 1)
        self.assertNotEqual(original, replacement)
        response = self.manager.post(f"/classroom/students/{original}/restore",
                                     data={"csrf_token": self.manager_token}, follow_redirects=True)
        self.assertIn("MSSV đang được dùng".encode(), response.data)
        with self.app.app_context():
            self.assertIsNotNone(db.session.get(Student, original).deleted_at_utc)
            self.assertIsNone(db.session.get(Student, replacement).deleted_at_utc)

    def test_pending_recognition_rechecks_after_delete(self):
        first = self.enroll("SV01", 0)
        self.open_station()
        original = self.service.identify
        with ThreadPoolExecutor(1) as executor:
            def identify(*args):
                match = original(*args)
                deleted = executor.submit(self.operate, first, "delete").result(timeout=5)
                self.assertEqual(deleted.status_code, 303)
                return match

            with patch.object(self.service, "identify", side_effect=identify):
                blocked = self.scan(0)
        self.assertEqual((blocked.status_code, blocked.json["error"]["code"]), (409, "PROOF_EXPIRED"))
        with self.app.app_context():
            self.assertIsNone(db.session.scalar(db.select(ClassroomMark)).marked_at)
