from datetime import date, datetime
from io import BytesIO
from pathlib import Path
import re
import secrets
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from flask_migrate import upgrade
from openpyxl import load_workbook
from sqlalchemy import select
from werkzeug.security import check_password_hash, generate_password_hash

from facetrack import create_app
from facetrack.extensions import db
from facetrack.models import Attendance, Employee, FaceProfile, User, WorkSchedule


PASSWORD = "administration-test-only"
TEMP_PASSWORD = "new-test-password-42"
ZONE = ZoneInfo("Asia/Ho_Chi_Minh")


def local(day, hour=12):
    return datetime(2026, 12, day, hour, tzinfo=ZONE)


class FaceFixture:
    def __init__(self):
        self.generation = 0

    def enroll(self, images):
        assert [image.read() for image in images] == [b"sample0", b"sample1", b"sample2"]
        self.generation += 1
        return bytes([self.generation]) * 2048

    def verify(self, image, reference):
        return image.read() == b"verification" and len(reference) == 2048, 0.91


class AdministrationTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        path = (Path(folder) / "administration.sqlite").as_posix()
        self.app = create_app({"LEGACY_EMPLOYEE_MODE": True,
            "TESTING": True, "SECRET_KEY": secrets.token_hex(32), "SQLALCHEMY_DATABASE_URI": f"sqlite:///{path}",
            "LOGIN_USERNAME_LIMIT": 100, "FACE_USER_LIMIT": 100, "FACE_IP_LIMIT": 100,
        })
        self.addCleanup(self.dispose_database)
        self.now = local(7, 18)
        for target in ("services.work_schedules", "blueprints.history", "services.attendance"):
            self.enterContext(patch(f"facetrack.{target}.utc_now", side_effect=lambda: self.now))
        self.app.extensions["face_recognition"] = FaceFixture()
        with self.app.app_context():
            upgrade()
            password_hash = generate_password_hash(PASSWORD)
            ids = {}
            for username, role, display, code in (
                ("admin", "admin", "", ""), ("lan.user", "employee", "Nguyễn Đỗ Lan", "NV-£01"),
                ("other", "employee", "Khác", "NV-OTHER"),
            ):
                user = User(username_normalized=username, password_hash=password_hash, role=role)
                db.session.add(user)
                db.session.flush()
                if code:
                    employee = Employee(user_id=user.id, employee_code=code, display_name=display,
                                        start_date=date(2025, 1, 1))
                    db.session.add(employee)
                    db.session.flush()
                    ids[username] = (user.id, employee.id)
            self.user_id, self.employee_id = ids["lan.user"]
            db.session.add(Attendance(employee_id=self.employee_id, work_date=date(2026, 12, 7),
                                      check_in_utc=local(7, 8), check_out_utc=local(7, 17)))
            db.session.commit()
        self.admin = self.app.test_client()
        self.employee = self.app.test_client()
        self.login(self.admin, "admin")
        self.login(self.employee, "lan.user")
        self.headers = {"X-CSRFToken": self.csrf(self.admin, "/administration")}
        self.employee_headers = {"X-CSRFToken": self.csrf(self.employee, "/attendance")}
        self.users = "/api/admin/users"
        self.face = f"/api/admin/employees/{self.employee_id}/face-profile"
        self.schedules = "/api/admin/work-schedules"

    def dispose_database(self):
        with self.app.app_context():
            db.engine.dispose()

    def csrf(self, client, path):
        response = client.get(path)
        self.assertEqual(response.status_code, 200)
        return re.search(rb'name="csrf_token" value="([^"]+)"', response.data)[1].decode()

    def login(self, client, username, password=PASSWORD):
        return client.post("/login", data={
            "username": username, "password": password, "csrf_token": self.csrf(client, "/login"),
        })

    def enroll(self, client=None):
        client = client or self.admin
        headers = self.headers if client is self.admin else self.employee_headers
        return client.post(self.face, data={
            "images": [(BytesIO(f"sample{i}".encode()), f"sample{i}.jpg") for i in range(3)],
        }, headers=headers)

    def schedule(self, **overrides):
        fields = {"effective_from": "2026-12-08", "start_local": "09:00", "end_local": "18:00",
                  "lunch_start_local": "12:30", "lunch_end_local": "13:00", "weekdays": [1, 3, 5]}
        return self.admin.post(self.schedules, json=fields | overrides, headers=self.headers)

    def test_create_and_edit_and_literal_unicode_search(self):
        result = self.admin.post(self.users, headers=self.headers, json={
            "display_name": "Đặng An", "employee_code": "NV_03", "start_date": "2026-12-07",
            "username": "  ANN ", "password": TEMP_PASSWORD,
        })
        self.assertEqual(result.status_code, 201)
        user_id = result.json["id"]
        result = self.admin.patch(f"{self.users}/{user_id}", headers=self.headers,
                                  json={"username": "an.new", "display_name": "Đặng An mới"})
        self.assertEqual(result.status_code, 200)
        for text in ("dang an moi", "NV_03", "AN.NEW"):
            items = self.admin.get(self.users, query_string={"q": text}).json["items"]
            self.assertEqual([item["username"] for item in items], ["an.new"])
            self.assertNotIn("password_hash", items[0])
        items = self.admin.get(self.users, query_string={"q": "nguyen do"}).json["items"]
        self.assertEqual([item["username"] for item in items], ["lan.user"])
        self.assertEqual(self.admin.get(self.users, query_string={"q": "%"}).json["items"], [])
        with self.app.app_context():
            user = db.session.get(User, user_id)
            self.assertTrue(check_password_hash(user.password_hash, TEMP_PASSWORD))
            self.assertTrue(user.must_change_password)

    def test_employee_rejected_and_admin_posts_require_csrf(self):
        for path in ("/administration", "/administration/work-schedules", "/administration/audit",
                     self.users, self.schedules, "/api/admin/calendar-exceptions", "/api/admin/audit"):
            self.assertEqual(self.employee.get(path).status_code, 403, path)
        self.assertEqual(self.employee.post(self.schedules, json={}, headers=self.employee_headers).status_code, 403)
        self.assertEqual(self.admin.post(self.schedules, json={}).status_code, 400)
        self.assertEqual(self.admin.get("/register").status_code, 404)

    def test_lock_revokes_session_preserves_records_and_prevents_hiding_them_with_start_date(self):
        path = f"{self.users}/{self.user_id}"
        self.assertEqual(self.admin.patch(path, json={"start_date": "2026-12-08"}, headers=self.headers).status_code, 400)
        self.assertEqual(self.admin.patch(path, json={"is_active": False}, headers=self.headers).status_code, 200)
        self.assertEqual(self.employee.get("/api/session/status").status_code, 401)
        self.assertEqual(self.login(self.app.test_client(), "lan.user").status_code, 401)
        history = self.admin.get(f"/api/history?employee_id={self.employee_id}&from=2026-12-07&to=2026-12-07").json
        self.assertEqual(history["rows"][0]["worked_minutes"], 480)
        with self.app.app_context():
            self.assertIsNotNone(db.session.scalar(select(Attendance).filter_by(employee_id=self.employee_id)))
        self.assertEqual(self.admin.patch(path, json={"is_active": True}, headers=self.headers).status_code, 200)
        self.assertEqual(self.employee.get("/api/session/status").status_code, 401)
        self.assertEqual(self.login(self.app.test_client(), "lan.user").status_code, 303)

    def test_password_reset_revokes_session_and_forces_password_change(self):
        path = f"{self.users}/{self.user_id}/reset-password"
        self.assertEqual(self.admin.post(path, json={"password": "short"}, headers=self.headers).status_code, 400)
        self.assertEqual(self.employee.get("/api/session/status").status_code, 200)
        self.assertEqual(self.admin.post(path, json={"password": TEMP_PASSWORD}, headers=self.headers).status_code, 200)
        self.assertEqual(self.employee.get("/api/session/status").status_code, 401)
        new_client = self.app.test_client()
        self.assertEqual(self.login(new_client, "lan.user").status_code, 401)
        self.assertEqual(self.login(new_client, "lan.user", TEMP_PASSWORD).location, "/account/password")

    def test_username_change_revokes_session_and_old_username_stops_working(self):
        result = self.admin.patch(f"{self.users}/{self.user_id}", json={"username": "LAN.UPDATED"},
                                  headers=self.headers)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(self.employee.get("/api/session/status").status_code, 401)
        replacement = self.app.test_client()
        self.assertEqual(self.login(replacement, "lan.user").status_code, 401)
        self.assertEqual(self.login(replacement, "lan.updated").status_code, 303)

    def test_face_status_registration_replacement_and_revoke(self):
        def status():
            items = self.admin.get(self.users, query_string={"q": "lan.user"}).json["items"]
            self.assertEqual(len(items), 1)
            self.assertNotIn("embedding", items[0])
            return items[0]["face_registered"]

        self.assertFalse(status())
        self.assertEqual(self.enroll(self.employee).status_code, 403)
        self.assertEqual(self.enroll().status_code, 201)
        self.assertTrue(status())
        with self.app.app_context():
            first_revision = db.session.get(FaceProfile, self.employee_id).revision_id
        self.assertEqual(self.enroll().status_code, 201)
        with self.app.app_context():
            self.assertNotEqual(db.session.get(FaceProfile, self.employee_id).revision_id, first_revision)
        self.assertEqual(self.employee.delete(self.face, headers=self.employee_headers).status_code, 403)
        self.assertEqual(self.admin.delete(self.face, headers=self.headers).status_code, 200)
        self.assertFalse(status())
        self.assertEqual(self.admin.get("/static/faces/embedding.npy").status_code, 404)
        self.assertEqual(self.admin.get("/static/facetrack.sqlite3").status_code, 404)

    def test_schedule_validation_and_no_retroactive_changes(self):
        self.assertEqual(self.schedule(effective_from="2026-12-07").status_code, 400)
        self.assertEqual(self.schedule(effective_from="2026-12-01").status_code, 400)
        self.assertEqual(self.schedule(end_local="08:00").status_code, 400)
        self.assertEqual(self.schedule(lunch_end_local="").status_code, 400)
        self.assertEqual(self.schedule(lunch_start_local="07:30").status_code, 400)
        self.assertEqual(self.schedule(weekdays=[]).status_code, 400)
        self.assertEqual(self.schedule(weekdays=[True]).status_code, 400)
        created = self.schedule()
        self.assertEqual(created.status_code, 201)
        self.assertEqual(self.schedule().status_code, 409)
        data = self.admin.get(self.schedules).json
        self.assertEqual(data["current"]["start_local"], "08:00")
        self.assertEqual(data["items"][0]["weekdays"], [1, 3, 5])
        self.assertEqual(self.admin.patch(f"{self.schedules}/{created.json['id']}", json={}, headers=self.headers).status_code, 404)
        self.assertIn(b"2026-12-08", self.admin.get("/administration/work-schedules").data)

    def test_new_schedule_used_for_new_records_only_and_excel_respects_scope(self):
        previous = f"/api/history?from=2026-12-07&to=2026-12-07&employee_id={self.employee_id}"
        before = self.admin.get(previous).json
        version = self.schedule().json["id"]
        self.assertEqual(self.enroll().status_code, 201)
        self.assertEqual(self.admin.get(previous).json, before)

        def action(name):
            return self.employee.post(f"/api/attendance/{name}",
                                      data={"image": (BytesIO(b"verification"), "shot.jpg")},
                                      headers={**self.employee_headers, "Idempotency-Key": str(uuid4())})

        self.now = local(8, 9)
        self.assertEqual(self.admin.get(self.schedules).json["current"]["id"], version)
        check_in = action("check-in")
        self.assertEqual(check_in.status_code, 201, check_in.json)
        self.assertEqual(check_in.json["today"]["late_minutes"], 0)
        self.now = local(8, 18)
        check_out = action("check-out")
        self.assertEqual(check_out.status_code, 201)
        self.assertEqual(check_out.json["today"]["worked_minutes"], 510)
        self.assertEqual(self.admin.get(previous).json, before)
        with self.app.app_context():
            row = db.session.scalar(select(Attendance).filter_by(work_date=date(2026, 12, 8)))
            self.assertEqual(row.schedule_id, version)
            self.assertIsNotNone(db.session.get(WorkSchedule, version))

        export = f"/api/history/export.xlsx?from=2026-12-07&to=2026-12-08&employee_id={self.employee_id}"
        self.assertEqual(self.employee.get(export).status_code, 403)
        response = self.admin.get(export)
        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(response.data))
        self.addCleanup(workbook.close)
        self.assertEqual({row[0] for row in list(workbook.active.values)[1:]}, {"NV-£01"})

    def test_future_holidays_and_audit_do_not_expose_credentials(self):
        url = "/api/admin/calendar-exceptions"
        self.assertEqual(self.admin.post(url, json={"work_date": "2026-12-07", "label": "Nghỉ"}, headers=self.headers).status_code, 400)
        self.assertEqual(self.admin.post(url, json={"work_date": "2026-12-09", "label": "Nghỉ"}, headers=self.headers).status_code, 201)
        self.now = local(10)
        self.assertEqual(self.admin.delete(f"{url}/2026-12-09", headers=self.headers).status_code, 400)
        self.assertEqual(self.admin.post(url, json={"work_date": "2026-12-11", "label": "Nghỉ"}, headers=self.headers).status_code, 201)
        self.assertEqual(self.admin.delete(f"{url}/2026-12-11", headers=self.headers).status_code, 200)
        self.admin.post(f"{self.users}/{self.user_id}/reset-password", json={"password": TEMP_PASSWORD}, headers=self.headers)
        audit = self.admin.get("/api/admin/audit")
        self.assertEqual(audit.status_code, 200)
        self.assertEqual([item["action"] for item in audit.json["items"]], [
            "password_reset", "calendar_exception_deleted", "calendar_exception_created", "calendar_exception_created",
        ])
        self.assertNotIn(TEMP_PASSWORD, audit.get_data(as_text=True))
        self.assertNotIn("password_hash", audit.get_data(as_text=True))
        self.assertNotIn("token", audit.get_data(as_text=True))
        self.assertEqual(self.admin.get("/administration/audit").status_code, 200)

