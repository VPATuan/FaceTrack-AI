import re
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

import numpy as np
from PIL import Image
from werkzeug.security import generate_password_hash

from facetrack import create_app
from facetrack.ai.recognition import FaceRecognitionService
from facetrack.extensions import db
from facetrack.models import Employee, User


class Detector:
    def detect(self, image):
        count = 2 if image[0, 0, 0] == 3 else 1
        return [{"confidence": 0.99, "box": (0, 0, 48, 48)}] * count


class Recognizer:
    def get_embedding(self, crop):
        vector = np.zeros(512, dtype=np.float32)
        vector[int(crop[0, 0, 0])] = 1
        return vector


def image(identity):
    out = BytesIO()
    Image.new("RGB", (48, 48), (0, 0, identity)).save(out, "PNG")
    out.seek(0)
    return out, "frame.png"


class KioskTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.app = create_app({"LEGACY_EMPLOYEE_MODE": True,"TESTING": True, "SECRET_KEY": "fixture",
                               "SQLALCHEMY_DATABASE_URI": "sqlite:///" + Path(directory, "test.sqlite3").as_posix()})
        self.addCleanup(self.dispose)
        self.app.extensions["face_recognition"] = FaceRecognitionService(lambda: (Detector(), Recognizer()))
        self.admin = self.app.test_client()
        self.device = self.app.test_client()
        with self.app.app_context():
            db.create_all()
            db.session.add(User(username_normalized="admin", role="admin",
                                password_hash=generate_password_hash("fixture-password")))
            db.session.commit()
        self.assertEqual(self.admin.post("/login", data={
            "username": "admin", "password": "fixture-password", "csrf_token": self.csrf(self.admin, "/login"),
        }).status_code, 303)
        self.admin_csrf = self.csrf(self.admin, "/administration/kiosk")
        self.device_csrf = self.csrf(self.device, "/kiosk")

    def dispose(self):
        with self.app.app_context():
            db.engine.dispose()

    def csrf(self, client, page):
        response = client.get(page)
        self.assertEqual(response.status_code, 200)
        return re.search(rb'name="csrf_token" value="([^"]+)"', response.data)[1].decode()

    def register(self, code, identity):
        response = self.admin.post("/administration/kiosk/employees", data={
            "csrf_token": self.admin_csrf, "display_name": f"Employee {code}", "employee_code": code,
            "department": "Test", "start_date": "2026-01-01",
        })
        self.assertEqual(response.status_code, 303)
        employee_id = int(response.location.split("/")[-2])
        with self.app.app_context():
            self.assertIsNone(db.session.get(Employee, employee_id).user_id)
        path = f"/api/admin/employees/{employee_id}/face-profile"
        headers = {"X-CSRFToken": self.admin_csrf}
        denied = self.admin.post(path, headers=headers, data={"images": [image(identity) for _ in range(3)]})
        self.assertEqual(denied.json["error"]["code"], "CONSENT_REQUIRED")
        saved = self.admin.post(path, headers=headers, data={
            "kiosk_consent": "yes", "images": [image(identity) for _ in range(3)],
        })
        self.assertEqual(saved.status_code, 201)
        return employee_id

    def activate(self):
        issued = self.admin.post("/administration/kiosk/devices", data={
            "csrf_token": self.admin_csrf, "label": "Fixture",
        })
        self.assertEqual(issued.status_code, 200)
        self.assertEqual(issued.headers["Cache-Control"], "no-store")
        code = re.search(rb"<code>([\w-]{32})</code>", issued.data)[1].decode()
        data = {"csrf_token": self.device_csrf, "code": code}
        response = self.device.post("/kiosk/activate", data=data)
        self.assertEqual(response.status_code, 303)
        self.assertIn("HttpOnly", response.headers["Set-Cookie"])
        self.assertIn("SameSite=Strict", response.headers["Set-Cookie"])
        self.assertEqual(self.device.post("/kiosk/activate", data=data).status_code, 403)
        self.assertEqual(self.device.get("/api/session/status").status_code, 401)

    def punch(self, identity, action="check-in", key=None):
        return self.device.post(f"/api/kiosk/{action}",
                                headers={"X-CSRFToken": self.device_csrf, "Idempotency-Key": str(key or uuid4())},
                                data={"image": image(identity), "employee_id": "999"})

    def test_shared_attendance_and_unknown(self):
        self.assertEqual(self.punch(0).status_code, 401)
        self.assertEqual(self.device.get("/administration/kiosk").status_code, 302)
        first = self.register("E1", 0)
        self.register("E2", 1)
        self.activate()
        self.assertEqual(self.device.post("/api/kiosk/check-in", data={"image": image(0)}).status_code, 400)
        with patch("facetrack.services.attendance.utc_now", return_value=datetime(2026, 12, 10, 1, tzinfo=timezone.utc)):
            self.assertEqual(self.punch(0, "check-out").json["error"]["code"], "CHECK_IN_REQUIRED")
            self.assertEqual(self.punch(2).json["error"]["code"], "UNKNOWN_FACE")
            self.assertEqual(self.punch(3).json["error"]["code"], "MULTIPLE_FACES")
            for person, code in ((0, "E1"), (1, "E2")):
                response = self.punch(person)
                self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
                self.assertEqual(response.json["employee_code"], code)
            self.assertEqual(self.punch(0).json["error"]["code"], "ALREADY_CHECKED_IN")
        with patch("facetrack.services.attendance.utc_now", return_value=datetime(2026, 12, 10, 10, tzinfo=timezone.utc)):
            key = uuid4()
            recorded = self.punch(0, "check-out", key)
            self.assertEqual(recorded.status_code, 201)
            replay = self.punch(0, "check-out", key)
            self.assertEqual(replay.status_code, 200)
            self.assertEqual(replay.json["recorded_at_utc"], recorded.json["recorded_at_utc"])
            self.assertEqual(self.punch(0, "check-out").json["error"]["code"], "ALREADY_CHECKED_OUT")
        history = self.admin.get(f"/history?month=2026-12&employee_id={first}")
        self.assertEqual(history.status_code, 200)
        self.assertIn(b"Employee E1", history.data)
        report = self.admin.get(f"/api/dashboard?month=2026-12&employee_id={first}")
        self.assertEqual(report.status_code, 200)
        self.assertEqual(report.json["metrics"]["check_in"], 1)

    def test_ambiguity_rate_limit_and_revocation(self):
        self.register("E1", 0)
        self.register("E2", 0)
        self.activate()
        self.assertEqual(self.punch(0).json["error"]["code"], "AMBIGUOUS_FACE")
        with patch("facetrack.blueprints.kiosk.reserve_attempts", return_value=5):
            limited = self.punch(0)
        self.assertEqual((limited.status_code, limited.headers["Retry-After"]), (429, "5"))
        revoked = self.admin.post("/administration/kiosk/devices/1/revoke",
                                  data={"csrf_token": self.admin_csrf})
        self.assertEqual(revoked.status_code, 303)
        self.assertEqual(self.punch(0).status_code, 401)

    def test_simultaneous_requests_only_write_once(self):
        self.register("E1", 0)
        self.activate()
        other = self.app.test_client()
        other.set_cookie("facetrack_kiosk", self.device.get_cookie("facetrack_kiosk").value)
        other_csrf = other.get("/api/kiosk/status").json["csrf"]
        barrier = Barrier(2, timeout=5)
        service = self.app.extensions["face_recognition"]
        original = service.identify

        def identify(*args):
            result = original(*args)
            barrier.wait()
            return result

        def request_punch(client, csrf):
            return client.post("/api/kiosk/check-in", headers={"X-CSRFToken": csrf, "Idempotency-Key": str(uuid4())},
                               data={"image": image(0)}).status_code

        with patch.object(service, "identify", side_effect=identify), patch(
            "facetrack.services.attendance.utc_now",
            return_value=datetime(2026, 12, 10, 1, tzinfo=timezone.utc),
        ), ThreadPoolExecutor(2) as executor:
            first = executor.submit(request_punch, self.device, self.device_csrf)
            second = executor.submit(request_punch, other, other_csrf)
            self.assertEqual(sorted((first.result(), second.result())), [201, 409])
