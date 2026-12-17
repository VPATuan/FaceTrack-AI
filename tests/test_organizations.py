import re
import unittest
from datetime import datetime
from io import BytesIO
from unittest.mock import patch
from zoneinfo import ZoneInfo

from openpyxl import load_workbook
from werkzeug.security import check_password_hash, generate_password_hash

from facetrack import create_app
from facetrack.ai.recognition import FaceRecognitionService
from facetrack.extensions import db
from facetrack.models import ClassroomDay, LoginSession, Organization, Student, User
from test_kiosk import Detector, Recognizer, image


PASSWORD = "Temporary-Password-14!"
RESET = "Replacement-Password-14!"


class OrganizationTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True, "SECRET_KEY": "fixture",
                               "SQLALCHEMY_DATABASE_URI": "sqlite://", "LEGACY_EMPLOYEE_MODE": False,
                               "LOGIN_USERNAME_LIMIT": 20})
        self.app.extensions["face_recognition"] = FaceRecognitionService(lambda: (Detector(), Recognizer()))
        with self.app.app_context():
            db.create_all()
            db.session.add(Organization(id=1, name="Mặc định"))
            db.session.flush()
            db.session.add(User(username_normalized="owner", role="admin", is_super_admin=True,
                                organization_id=1, password_hash=generate_password_hash(PASSWORD)))
            db.session.commit()
        self.owner = self.app.test_client()
        self.assertEqual(self.login(self.owner, "owner").status_code, 303)
        self.csrf = self.token(self.owner.get("/management/accounts"))
        for name in ("Lớp A", "Lớp B"):
            self.assertEqual(self.post(self.owner, "/management/organizations", self.csrf, name=name).status_code, 303)
        for username, organization_id in (("manager-a", 2), ("manager-b", 3)):
            self.assertEqual(self.post(
                self.owner, "/management/accounts", self.csrf, username=username, organization_id=organization_id,
                display_name=username, password=PASSWORD, confirm_password=PASSWORD, active="on",
            ).status_code, 303)
        self.a, self.b = self.app.test_client(), self.app.test_client()
        self.assertEqual(self.login(self.a, "manager-a").status_code, 303)
        self.assertEqual(self.login(self.b, "manager-b").status_code, 303)
        self.a_csrf = self.token(self.a.get("/classroom/"))
        self.b_csrf = self.token(self.b.get("/classroom/"))
        self.clock = self.enterContext(patch("facetrack.services.classroom.local_now",
                                            return_value=datetime(2026, 12, 10, 8, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh"))))

    @staticmethod
    def token(response):
        return re.search(rb'name="csrf_token" value="([^"]+)"', response.data)[1].decode()

    @staticmethod
    def post(client, path, token, **data):
        return client.post(path, data={"csrf_token": token, **data})

    def login(self, client, username, password=PASSWORD):
        return self.post(client, "/login", self.token(client.get("/login")), username=username, password=password)

    def register(self, client, token, name, identity):
        response = self.post(client, "/classroom/students/new", token, code="SV01", name=name, class_name=name,
                             organization_id=1)
        student_id = int(response.location.split("/")[-2])
        saved = client.post(f"/classroom/faces/{student_id}", headers={"X-CSRFToken": token}, data={
            "kiosk_consent": "yes", "images": [image(identity) for _ in range(3)],
        })
        self.assertEqual(saved.status_code, 201)
        return student_id

    def test_tenant_isolation_for_faces_reports_and_settings(self):
        first = self.register(self.a, self.a_csrf, "Student A", 0)
        second = self.register(self.b, self.b_csrf, "Student B", 1)
        for path in (f"/classroom/students/{second}/edit", f"/classroom/students/{second}/face",
                     f"/classroom/history?student_id={second}", f"/classroom/history.xlsx?student_id={second}"):
            self.assertEqual(self.a.get(path).status_code, 404, path)
        self.assertEqual(self.post(self.a, f"/classroom/students/{second}/edit", self.a_csrf,
                                   code="OTHER", name="Other", class_name="Other").status_code, 404)
        self.assertEqual(self.a.delete(f"/classroom/faces/{second}", headers={"X-CSRFToken": self.a_csrf}).status_code, 404)
        self.assertNotIn(b"Student B", self.a.get("/classroom/students?organization_id=3").data)
        self.assertEqual(self.a.get("/management/accounts").status_code, 403)
        self.assertEqual(self.post(self.a, "/management/organizations/select", self.a_csrf,
                                   organization_id=3).status_code, 403)
        for path in ("/administration", "/history", "/api/dashboard", "/kiosk"):
            self.assertEqual(self.a.get(path).status_code, 403, path)
        self.post(self.a, "/classroom/settings", self.a_csrf, starts="09:00", ends="16:00", organization_id=3)
        self.assertIn(b"09:00", self.a.get("/classroom/settings").data)
        self.assertIn(b"07:30", self.b.get("/classroom/settings").data)
        for client, token in ((self.a, self.a_csrf), (self.b, self.b_csrf)):
            self.assertEqual(self.post(client, "/classroom/attendance", token).location, "/classroom/station")

        def scan(client, token, identity):
            return client.post("/classroom/station/mark", headers={"X-CSRFToken": token},
                               data={"image": image(identity), "organization_id": 3, "student_id": second})

        self.assertEqual(scan(self.a, self.a_csrf, 1).json["error"]["code"], "UNKNOWN_FACE")
        self.assertEqual(scan(self.b, self.b_csrf, 0).json["error"]["code"], "UNKNOWN_FACE")
        self.assertEqual(scan(self.a, self.a_csrf, 0).json["name"], "Student A")
        self.assertEqual(scan(self.b, self.b_csrf, 1).json["name"], "Student B")
        self.assertEqual(scan(self.a, self.a_csrf, 0).status_code, 200)
        self.assertEqual([row["name"] for row in self.a.get("/classroom/station/status").json["people"]], ["Student A"])
        self.post(self.a, "/classroom/station/unlock", self.a_csrf, password=PASSWORD)
        report = self.a.get("/classroom/history.xlsx?on=2026-12-10&organization_id=3")
        rows = list(load_workbook(BytesIO(report.data), read_only=True).active.values)
        self.assertEqual([(row[1], row[2]) for row in rows[1:]], [("SV01", "Student A")])
        self.assertEqual(self.post(self.owner, "/management/organizations/select", self.csrf,
                                   organization_id=3).location, "/classroom/")
        self.assertIn(b"Student B", self.owner.get("/classroom/students").data)
        self.assertNotIn(b"Student A", self.owner.get("/classroom/students").data)
        with self.app.app_context():
            self.assertEqual(db.session.get(Student, first).organization_id, 2)
            self.assertEqual(db.session.get(Student, second).organization_id, 3)
            self.assertEqual(db.session.query(ClassroomDay).count(), 2)

    def test_account_management_and_independent_sessions(self):
        second_a = self.app.test_client()
        self.assertEqual(self.login(second_a, "manager-a").status_code, 303)
        self.assertEqual(self.a.get("/api/session/status").status_code, 401)
        self.assertEqual(self.b.get("/api/session/status").status_code, 200)
        self.assertEqual(self.owner.get("/api/session/status").status_code, 200)
        with self.app.app_context():
            owner = db.session.scalar(db.select(User).where(User.username_normalized == "owner"))
            manager = db.session.scalar(db.select(User).where(User.username_normalized == "manager-a"))
            owner_id, manager_id = owner.id, manager.id
        base = f"/management/accounts/{manager_id}"
        self.assertEqual(self.post(self.owner, f"/management/accounts/{owner_id}/lock", self.csrf).status_code, 404)
        self.assertEqual(self.post(self.owner, base + "/edit", self.csrf,
                                   username="manager-a", display_name="Tên Quản lý", organization_id=2).status_code, 303)
        self.assertIn("Tên Quản lý".encode(), self.owner.get("/management/accounts?q=ten+quan+ly").data)
        self.assertEqual(self.post(self.owner, base + "/revoke", self.csrf).status_code, 303)
        self.assertEqual(second_a.get("/api/session/status").status_code, 401)
        self.assertEqual(self.login(second_a, "manager-a").status_code, 303)
        self.post(self.owner, base + "/lock", self.csrf)
        self.assertEqual(second_a.get("/api/session/status").status_code, 401)
        self.assertEqual(self.login(second_a, "manager-a").status_code, 401)
        self.assertIn(b"manager-a", self.owner.get("/management/accounts?status=locked").data)
        self.post(self.owner, base + "/unlock", self.csrf)
        self.assertEqual(self.login(second_a, "manager-a").status_code, 303)
        self.post(self.owner, base + "/password", self.csrf, password=RESET, confirm_password=RESET,
                  must_change_password="on")
        self.assertEqual(second_a.get("/api/session/status").status_code, 401)
        self.assertEqual(self.login(second_a, "manager-a").status_code, 401)
        self.assertEqual(self.login(second_a, "manager-a", RESET).location, "/account/password")
        self.assertEqual(self.b.get("/api/session/status").status_code, 200)
        listing = self.owner.get("/management/accounts").data
        self.assertNotIn(RESET.encode(), listing)
        self.assertNotIn(PASSWORD.encode(), listing)
        with self.app.app_context():
            manager = db.session.get(User, manager_id)
            self.assertTrue(check_password_hash(manager.password_hash, RESET))
            self.assertIsNotNone(manager.last_login_utc)
            self.assertEqual(db.session.query(LoginSession).count(), 3)
