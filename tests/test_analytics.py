from datetime import date, datetime, time, timedelta
from io import BytesIO
from pathlib import Path
import re
import secrets
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from flask_migrate import upgrade
from openpyxl import load_workbook
from werkzeug.security import generate_password_hash

from facetrack import create_app
from facetrack.extensions import db
from facetrack.models import Attendance, CalendarException, Employee, User


ZONE = ZoneInfo("Asia/Ho_Chi_Minh")
PASSWORD = "analytics-fixture-only"


def local(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=ZONE)


class ReportingTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        path = (Path(folder) / "reports.sqlite").as_posix()
        self.app = create_app({"LEGACY_EMPLOYEE_MODE": True,
            "TESTING": True, "SECRET_KEY": secrets.token_hex(32), "SQLALCHEMY_DATABASE_URI": f"sqlite:///{path}",
        })
        self.addCleanup(self.dispose_database)
        self.now = local(11, 18)
        self.enterContext(patch("facetrack.blueprints.dashboard.utc_now", side_effect=lambda: self.now))
        self.enterContext(patch("facetrack.blueprints.history.utc_now", side_effect=lambda: self.now))
        with self.app.app_context():
            upgrade()
            password_hash = generate_password_hash(PASSWORD)
            admin = User(username_normalized="admin", password_hash=password_hash, role="admin")
            db.session.add(admin)
            db.session.flush()
            self.ids = {}
            for name, display, active in (
                ("alice", "Alice", True), ("bob", "=1+1", True), ("carol", "Carol", True),
                ("former", "Former", False),
            ):
                user = User(username_normalized=name, password_hash=password_hash, role="employee", is_active=active)
                db.session.add(user)
                db.session.flush()
                employee = Employee(user_id=user.id, employee_code=name.upper(), display_name=display,
                                    start_date=date(2026, 12, 7), end_date=None if active else date(2026, 12, 8))
                db.session.add(employee)
                db.session.flush()
                self.ids[name] = employee.id
            for name, check_in, check_out in (
                ("alice", local(7, 8), local(7, 17)),
                ("alice", local(8, 8, 30), local(8, 16, 30)),
                ("alice", local(9, 8), None),
                ("alice", local(11, 8), local(11, 17, 30)),
                ("bob", local(7, 8, 15), None),
            ):
                db.session.add(Attendance(employee_id=self.ids[name], work_date=check_in.date(),
                                          check_in_utc=check_in, check_out_utc=check_out))
            db.session.add(CalendarException(work_date=date(2026, 12, 14), label="Ngày nghỉ", created_by_user_id=admin.id))
            db.session.commit()
        self.employee = self.login("alice")
        self.admin = self.login("admin")

    def dispose_database(self):
        with self.app.app_context():
            db.engine.dispose()

    def login(self, name):
        client = self.app.test_client()
        token = re.search(rb'name="csrf_token" value="([^"]+)"', client.get("/login").data)[1].decode()
        self.assertEqual(client.post("/login", data={"username": name, "password": PASSWORD, "csrf_token": token}).status_code, 303)
        return client

    def test_employee_month_totals_match_manual_calculation(self):
        reply = self.employee.get("/api/dashboard?month=2026-12")
        self.assertEqual(reply.status_code, 200)
        data = reply.json
        self.assertEqual(data["metrics"], {
            "scheduled": 18, "check_in": 4, "full_day": 2, "on_time": 3, "late": 1,
            "early_leave": 1, "absent": 1, "missing_check_out": 1, "worked_minutes": 1410, "late_minutes": 30,
        })
        self.assertEqual((data["closed_days"], data["attended_closed_days"], data["attendance_rate"]), (5, 4, 80.0))
        self.assertEqual(data["today"]["status"], "full_day")
        self.assertEqual(sum(data["weekly"]["series"]["check_in"]), 4)
        self.assertEqual(data["monthly"]["series"]["early_leave"][-1], 1)
        self.assertEqual(data["monthly"]["series"]["late"][-1], 1)
        self.assertEqual(data["recent"][0]["event"], "Check-out")

    def test_admin_today_distinguishes_pending_and_absent_and_filters(self):
        self.now = local(7, 10)
        data = self.admin.get("/api/dashboard?month=2026-12").json
        self.assertEqual(data["admin_today"],
                         {"active": 3, "check_in": 2, "on_time": 1, "late": 1, "pending": 1, "absent": 0})
        self.now = local(7, 17)
        data = self.admin.get("/api/dashboard?month=2026-12").json
        self.assertEqual(data["admin_today"]["pending"], 0)
        self.assertEqual(data["admin_today"]["absent"], 1)
        selected = self.admin.get(f"/api/dashboard?month=2026-12&employee_id={self.ids['bob']}").json
        self.assertEqual(selected["admin_today"]["active"], 1)
        self.assertEqual(selected["metrics"]["check_in"], 1)
        self.assertTrue(all(row["employee_code"] == "BOB" for row in selected["recent"]))

    def test_year_month_and_inclusive_date_filters(self):
        self.assertEqual(self.employee.get("/api/history?year=2026").json["total"], 25)
        month = self.employee.get("/api/history?month=2026-12").json
        self.assertEqual(month["total"], 25)
        selected = self.employee.get("/api/history?from=2026-12-08&to=2026-12-09").json
        self.assertEqual([row["work_date"] for row in selected["rows"]], ["2026-12-09", "2026-12-08"])
        self.assertEqual(selected["rows"][1]["worked_minutes"], 420)
        self.assertTrue({"late", "early_leave"}.issubset(selected["rows"][1]["flags"]))
        self.assertEqual(self.employee.get("/api/history?year=2026&month=2026-12").status_code, 400)
        self.assertEqual(self.employee.get("/api/history?from=2024-01-01&to=2026-01-01").status_code, 400)
        self.assertEqual(self.employee.get("/api/dashboard?month=2026-13").status_code, 400)

    def test_calendar_states_tones_and_empty_month(self):
        result = self.employee.get("/api/history/calendar?month=2026-12").json
        cells = {cell["day"]: cell for cell in result["cells"] if cell is not None}
        self.assertEqual([cells[day]["tone"] for day in (7, 8, 9, 10, 12, 14)], [
            "full", "exception", "missing", "absent", "muted", "muted",
        ])
        self.assertIn("Ngày tương lai", cells[14]["labels"])
        self.now = local(15, 10)
        cells = self.employee.get("/api/history/calendar?month=2026-12").json["cells"]
        holiday = next(cell for cell in cells if cell and cell["day"] == 14)
        self.assertEqual(holiday["labels"], ["Ngày nghỉ"])
        empty = self.employee.get("/api/dashboard?month=2026-11").json
        self.assertTrue(all(value == 0 for value in empty["metrics"].values()))
        self.assertIsNone(empty["attendance_rate"])
        future = self.employee.get("/api/dashboard?month=2027-01").json
        self.assertEqual(future["metrics"]["absent"], 0)
        self.assertGreater(future["metrics"]["scheduled"], 0)

    def test_history_dashboard_calendar_and_export_authorization(self):
        for path in ("/api/history", "/api/history/calendar", "/history", "/api/dashboard", "/api/history/export.xlsx"):
            with self.subTest(path=path):
                self.assertEqual(self.employee.get(f"{path}?employee_id={self.ids['bob']}").status_code, 403)
        unauthorized = self.app.test_client().get("/api/history/export.xlsx")
        self.assertEqual(unauthorized.status_code, 401)
        own = self.employee.get("/api/history?month=2026-12").json
        self.assertEqual({row["employee_code"] for row in own["rows"]}, {"ALICE"})
        self.assertEqual(self.admin.get("/api/history?employee_id=999999").status_code, 404)

    def test_pagination_and_html_views(self):
        first = self.admin.get("/api/history?month=2026-12&page=1").json
        second = self.admin.get("/api/history?month=2026-12&page=2").json
        self.assertGreater(first["pages"], 1)
        self.assertEqual(len(first["rows"]), 25)
        key = lambda row: (row["employee_code"], row["work_date"])
        self.assertTrue(set(map(key, first["rows"])).isdisjoint(map(key, second["rows"])))
        history = self.employee.get("/history?year=2026&calendar=2026-12")
        self.assertEqual(history.status_code, 200)
        self.assertIn(b"tone-absent", history.data)
        self.assertIn(b"/api/history/export.xlsx?year=2026", history.data)
        page = self.employee.get("/dashboard?month=2026-12")
        self.assertIn(b"/static/vendor/chart.umd.min.js", page.data)
        self.assertIn(b"1410", self.employee.get("/api/dashboard?month=2026-12").data)

    def test_employee_export_matches_scope_and_filtered_timestamps(self):
        path = "/api/history/export.xlsx?from=2026-12-07&to=2026-12-08"
        result = self.employee.get(path)
        self.assertEqual(result.status_code, 200)
        self.assertIn("attachment", result.headers["Content-Disposition"])
        self.assertIn("no-store", result.headers["Cache-Control"])
        workbook = load_workbook(BytesIO(result.data), data_only=False)
        self.addCleanup(workbook.close)
        rows = list(workbook.active.values)
        self.assertEqual(len(rows), 3)
        self.assertEqual({row[0] for row in rows[1:]}, {"ALICE"})
        self.assertEqual(rows[1][2].date(), date(2026, 12, 8))
        self.assertEqual(rows[1][3:8], (time(8, 30), time(16, 30), timedelta(hours=7), 30, 30))
        self.assertEqual(rows[2][5], timedelta(hours=8))

    def test_admin_export_preserves_formula_like_name_as_plain_text(self):
        response = self.admin.get(f"/api/history/export.xlsx?month=2026-12&employee_id={self.ids['bob']}")
        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(response.data))
        self.addCleanup(workbook.close)
        self.assertEqual(workbook.active["A2"].value, "BOB")
        self.assertEqual(workbook.active["B2"].value, "=1+1")
        self.assertEqual(workbook.active["B2"].data_type, "s")

