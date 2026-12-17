import re
import unittest
from datetime import datetime
from io import BytesIO
from zoneinfo import ZoneInfo
from unittest.mock import patch

from openpyxl import load_workbook
from werkzeug.security import generate_password_hash

from facetrack import create_app
from facetrack.ai.recognition import FaceRecognitionService
from facetrack.extensions import db
from facetrack.models import ClassroomMark, LoginSession, Organization, Student, User

from test_kiosk import Detector, Recognizer, image


class ClassroomTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True, "SECRET_KEY": "fixture",
                               "SQLALCHEMY_DATABASE_URI": "sqlite://", "LEGACY_EMPLOYEE_MODE": False})
        self.app.extensions["face_recognition"] = FaceRecognitionService(lambda: (Detector(), Recognizer()))
        self.zone = ZoneInfo("Asia/Ho_Chi_Minh")
        with self.app.app_context():
            db.create_all()
            db.session.add(Organization(id=1, name="Fixture"))
            db.session.flush()
            digest = generate_password_hash("fixture-password")
            db.session.add_all([User(username_normalized="manager", role="admin", organization_id=1, password_hash=digest),
                                User(username_normalized="old-employee", role="employee", password_hash=digest)])
            db.session.commit()
        self.client = self.app.test_client()
        self.assertEqual(self.login(self.client).status_code, 303)
        page = self.client.get("/dashboard", follow_redirects=True)
        self.assertEqual(page.request.path, "/classroom/")
        self.assertEqual(page.status_code, 200)
        self.csrf = self.find_token(page)
        self.clock = self.enterContext(patch("facetrack.services.classroom.local_now"))
        self.clock.return_value = datetime(2026, 12, 10, 7, 15, tzinfo=self.zone)

    @staticmethod
    def find_token(page):
        return re.search(rb'name="csrf_token" value="([^"]+)"', page.data)[1].decode()

    def login(self, client, username="manager"):
        return client.post("/login", data={"username": username, "password": "fixture-password",
                                           "csrf_token": self.find_token(client.get("/login"))})

    def register(self, code, identity):
        response = self.client.post("/classroom/students/new", data={
            "csrf_token": self.csrf, "code": code, "name": f"Fixture {code}", "class_name": "DA1",
        })
        self.assertEqual(response.status_code, 303)
        student_id = int(response.location.split("/")[-2])
        self.assertEqual(self.client.get(response.location).status_code, 200)
        path = f"/classroom/faces/{student_id}"
        headers = {"X-CSRFToken": self.csrf}
        response = self.client.post(path, headers=headers, data={"images": [image(identity) for _ in range(3)]})
        self.assertEqual(response.json["error"]["code"], "CONSENT_REQUIRED")
        response = self.client.post(path, headers=headers, data={
            "kiosk_consent": "yes", "images": [image(identity) for _ in range(3)],
        })
        self.assertEqual(response.status_code, 201)
        return student_id

    def start(self):
        response = self.client.post("/classroom/attendance", data={"csrf_token": self.csrf})
        self.assertEqual(response.location, "/classroom/station")
        return self.client.get(response.location)

    def mark(self, identity):
        return self.client.post("/classroom/station/mark", headers={"X-CSRFToken": self.csrf},
                                data={"image": image(identity), "student_id": "9999"})

    def test_end_to_end_and_reports(self):
        first = self.register("SV01", 0)
        self.register("SV02", 1)
        self.register("SV03", 4)
        self.assertIn(b"SV01", self.client.get("/classroom/students?class=DA1&q=SV01").data)
        self.assertIn(b"data-classroom", self.start().data)
        self.assertEqual(self.client.get("/classroom/students").location, "/classroom/station")
        self.assertEqual(self.client.get("/api/admin/users").status_code, 403)
        self.assertEqual(self.client.get("/account/password").location, "/classroom/station")
        self.assertEqual(self.client.post("/classroom/station/mark", data={"image": image(0)}).status_code, 400)
        self.assertEqual(self.mark(2).json["error"]["code"], "UNKNOWN_FACE")
        self.assertEqual(self.mark(3).json["error"]["code"], "MULTIPLE_FACES")
        initial = self.mark(0)
        self.assertEqual((initial.status_code, initial.json["code"]), (201, "SV01"))
        duplicate = self.mark(0)
        self.assertEqual((duplicate.status_code, duplicate.json["stamp"]), (200, initial.json["stamp"]))
        self.clock.return_value = datetime(2026, 12, 10, 8, tzinfo=self.zone)
        self.assertEqual(self.mark(1).json["message"], "Đi muộn")
        self.assertEqual(len(self.client.get("/classroom/station/status").json["people"]), 2)
        with self.app.app_context():
            self.assertEqual(db.session.query(User).count(), 2)
            self.assertEqual(db.session.query(Student).count(), 3)
            self.assertEqual(db.session.query(ClassroomMark).filter(ClassroomMark.marked_at.is_not(None)).count(), 2)
        self.assertEqual(self.client.post("/classroom/station/unlock", data={
            "csrf_token": self.csrf, "password": "wrong",
        }).status_code, 401)
        self.assertEqual(self.client.get("/classroom/settings").location, "/classroom/station")
        self.assertEqual(self.client.post("/classroom/station/unlock", data={
            "csrf_token": self.csrf, "password": "fixture-password",
        }).location, "/classroom/")
        history = self.client.get("/classroom/history?month=2026-12&class=DA1")
        self.assertEqual(history.status_code, 200)
        self.assertIn("Chưa điểm danh".encode(), history.data)
        self.assertNotIn("Vắng mặt".encode(), history.data)
        excel = self.client.get(f"/classroom/history.xlsx?on=2026-12-10&student_id={first}")
        rows = list(load_workbook(BytesIO(excel.data), read_only=True).active.values)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][1], "SV01")
        self.assertEqual(self.client.get("/classroom/reports").status_code, 200)
        self.clock.return_value = datetime(2026, 12, 10, 17, 0, tzinfo=self.zone)
        self.assertIn("Vắng mặt".encode(), self.client.get("/classroom/history?on=2026-12-10").data)

    def test_manager_only_and_single_session(self):
        self.assertEqual(self.login(self.app.test_client(), "old-employee").status_code, 401)
        self.assertEqual(self.app.test_client().get("/kiosk").status_code, 404)
        self.register("SV01", 0)
        self.start()
        other = self.app.test_client()
        self.assertEqual(self.login(other).status_code, 303)
        self.assertEqual(self.mark(0).status_code, 401)
        with self.app.app_context():
            self.assertIsNone(db.session.scalar(db.select(LoginSession)).classroom_day)

    def test_classroom_through_trusted_https_origin(self):
        origin = "https://class-fixture.trycloudflare.com"
        app = create_app({"TESTING": True, "SECRET_KEY": "temp-secret-for-https-test-only-32",
                          "SQLALCHEMY_DATABASE_URI": "sqlite://", "FACETRACK_ENV": "tunnel",
                          "TUNNEL_HOST": "class-fixture.trycloudflare.com", "LEGACY_EMPLOYEE_MODE": False})
        with app.app_context():
            db.create_all()
            db.session.add(Organization(id=1, name="Fixture"))
            db.session.flush()
            db.session.add(User(username_normalized="manager", role="admin", organization_id=1,
                                password_hash=generate_password_hash("fixture-password")))
            db.session.commit()
        client = app.test_client()
        headers = {"CF-Connecting-IP": "203.0.113.42"}
        login = client.get("/login", base_url=origin, headers=headers)
        self.assertIn("Secure", login.headers["Set-Cookie"])
        result = client.post("/login", base_url=origin, headers={**headers, "Referer": origin + "/login"},
                             data={"username": "manager", "password": "fixture-password",
                                   "csrf_token": self.find_token(login)}, follow_redirects=True)
        self.assertEqual((result.status_code, result.request.path), (200, "/classroom/"))
        self.assertEqual(result.request.host, "class-fixture.trycloudflare.com")
        self.assertEqual(client.get("/classroom/", base_url="https://other.trycloudflare.com",
                                    headers=headers).status_code, 400)
