import re
import secrets
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, time
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from flask_migrate import upgrade
from sqlalchemy import select
from werkzeug.security import check_password_hash, generate_password_hash

from facetrack import create_app
from facetrack.extensions import db
from facetrack.models import AdminAuditEvent, Attendance, Employee, LoginSession, User, WorkSchedule, utc_now


PASSWORD = "Fixture-password-101"
NEW_PASSWORD = "Fixture-password-202"


class AuthenticationTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        database = (Path(folder) / "auth.sqlite").as_posix()
        self.app = create_app({"LEGACY_EMPLOYEE_MODE": True,
            "TESTING": True,
            "SECRET_KEY": secrets.token_hex(32),
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{database}",
            "LOGIN_WINDOW_SECONDS": 86400,
        })
        self.addCleanup(self.dispose_database)
        with self.app.app_context():
            upgrade()
            for username, role, code in (
                ("admin", "admin", None), ("alice", "employee", "E01"), ("bruno", "employee", "E02")
            ):
                user = User(username_normalized=username, role=role, password_hash=generate_password_hash(PASSWORD))
                db.session.add(user)
                db.session.flush()
                if code:
                    db.session.add(Employee(
                        user_id=user.id, employee_code=code, display_name=username.title(), start_date=date(2024, 1, 1)
                    ))
            db.session.commit()
        self.client = self.app.test_client()

    def dispose_database(self):
        with self.app.app_context():
            db.engine.dispose()

    def csrf(self, client, path="/login"):
        response = client.get(path)
        token = re.search(rb'name="csrf_token" value="([^"]+)"', response.data)
        self.assertIsNotNone(token, f"CSRF token missing from {path}")
        return token.group(1).decode()

    def login(self, client, username="alice", password=PASSWORD):
        return client.post("/login", data={
            "username": username, "password": password, "csrf_token": self.csrf(client),
        })

    def status(self, client):
        return client.get("/api/session/status").status_code

    def user_id(self, username):
        with self.app.app_context():
            return db.session.scalar(select(User.id).filter_by(username_normalized=username))

    def test_login_correct_password(self):
        result = self.login(self.client, " ALICE ")
        self.assertEqual(result.status_code, 303)
        self.assertEqual(result.location, "/dashboard")
        cookie = result.headers["Set-Cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)
        self.assertEqual(self.status(self.client), 200)

    def test_login_wrong_password(self):
        wrong = self.login(self.client, password="wrong")
        unknown = self.login(self.client, username="unknown", password="wrong")
        self.assertEqual((wrong.status_code, unknown.status_code), (401, 401))
        self.assertEqual(wrong.data.split(b'role="alert">')[1].split(b"</p>")[0],
                         unknown.data.split(b'role="alert">')[1].split(b"</p>")[0])
        self.assertEqual(self.status(self.client), 401)

    def test_unauthenticated_requests_and_no_public_registration(self):
        self.assertEqual(self.client.get("/attendance").status_code, 302)
        self.assertEqual(self.client.get("/api/admin/users").status_code, 401)
        self.assertEqual(self.client.get("/register").status_code, 404)
        self.assertEqual(self.client.post("/login", data={"username": "alice", "password": PASSWORD}).status_code, 400)

    def test_employee_cannot_access_admin(self):
        self.login(self.client)
        self.assertEqual(self.client.get("/administration").status_code, 403)
        self.assertEqual(self.client.get("/api/admin/users").status_code, 403)
        self.assertEqual(self.client.patch(
            f"/api/admin/users/{self.user_id('bruno')}", json={"is_active": False},
            headers={"X-CSRFToken": self.csrf(self.client, "/dashboard")},
        ).status_code, 403)

    def simultaneous_logins(self, usernames):
        barrier = Barrier(len(usernames))

        def attempt(username):
            client = self.app.test_client()
            token = self.csrf(client)
            barrier.wait(timeout=10)
            response = client.post("/login", data={
                "username": username, "password": PASSWORD, "csrf_token": token,
            })
            return client, response.status_code

        with ThreadPoolExecutor(max_workers=len(usernames)) as pool:
            return list(pool.map(attempt, usernames))

    def test_distinct_users_login_concurrently(self):
        results = self.simultaneous_logins(("alice", "bruno"))
        self.assertEqual([code for _, code in results], [303, 303])
        self.assertEqual([self.status(client) for client, _ in results], [200, 200])

    def test_same_account_concurrent_login_only_one_session_survives(self):
        results = self.simultaneous_logins(("alice", "alice"))
        self.assertEqual([code for _, code in results], [303, 303])
        self.assertEqual(sorted(self.status(client) for client, _ in results), [200, 401])
        with self.app.app_context():
            self.assertEqual(len(db.session.scalars(select(LoginSession)).all()), 1)

    def test_new_login_invalidates_old_cookie_immediately(self):
        self.assertEqual(self.login(self.client).status_code, 303)
        other = self.app.test_client()
        self.assertEqual(self.login(other).status_code, 303)
        response = self.client.get("/api/session/status")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json["error"]["code"], "SESSION_REPLACED")
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        login_page = self.client.get("/dashboard", follow_redirects=True)
        self.assertIn("Tài khoản của bạn đã được đăng nhập trên một thiết bị khác.".encode(), login_page.data)
        self.assertEqual(self.status(other), 200)

    def test_logout_from_old_device_preserves_new_session(self):
        self.login(self.client)
        old_csrf = self.csrf(self.client, "/dashboard")
        other = self.app.test_client()
        self.login(other)
        self.assertEqual(self.client.post("/logout", data={"csrf_token": old_csrf}).status_code, 303)
        self.assertEqual(self.status(other), 200)
        self.assertEqual(other.post("/logout", data={"csrf_token": self.csrf(other, "/dashboard")}).status_code, 303)
        self.assertEqual(self.status(other), 401)

    def test_admin_lock_revokes_session_and_unlock_does_not_restore_it(self):
        self.login(self.client)
        admin = self.app.test_client()
        self.login(admin, "admin")
        headers = {"X-CSRFToken": self.csrf(admin, "/administration")}
        path = f"/api/admin/users/{self.user_id('alice')}"
        self.assertEqual(admin.patch(path, json={"is_active": False}, headers=headers).status_code, 200)
        self.assertEqual(self.status(self.client), 401)
        self.assertEqual(self.login(self.app.test_client()).status_code, 401)
        with self.app.app_context():
            self.assertIsNone(db.session.get(LoginSession, self.user_id("alice")))
            self.assertEqual(db.session.scalar(select(AdminAuditEvent.action)), "employee_locked")
        self.assertEqual(admin.patch(path, json={"is_active": True}, headers=headers).status_code, 200)
        self.assertEqual(self.status(self.client), 401)

    def test_change_password_revokes_session_and_rehashes(self):
        self.login(self.client)
        result = self.client.post("/account/password", data={
            "csrf_token": self.csrf(self.client, "/account/password"), "current_password": PASSWORD,
            "new_password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD,
        })
        self.assertEqual(result.status_code, 303)
        self.assertEqual(self.status(self.client), 401)
        self.assertEqual(self.login(self.client).status_code, 401)
        self.assertEqual(self.login(self.client, password=NEW_PASSWORD).status_code, 303)
        with self.app.app_context():
            user = db.session.scalar(select(User).filter_by(username_normalized="alice"))
            self.assertNotEqual(user.password_hash, NEW_PASSWORD)
            self.assertTrue(check_password_hash(user.password_hash, NEW_PASSWORD))

    def test_admin_creates_and_resets_password_for_employee(self):
        self.login(self.client, "admin")
        headers = {"X-CSRFToken": self.csrf(self.client, "/administration")}
        response = self.client.post("/api/admin/users", json={
            "username": "charlie", "password": PASSWORD, "employee_code": "E03",
            "display_name": "Charlie", "start_date": "2025-05-01",
        }, headers=headers)
        self.assertEqual(response.status_code, 201)
        employee = self.app.test_client()
        first_login = self.login(employee, "charlie")
        self.assertEqual(first_login.location, "/account/password")
        self.assertEqual(employee.get("/history").location, "/account/password")
        self.assertEqual(self.status(employee), 200)
        reset = self.client.post(f"/api/admin/users/{response.json['id']}/reset-password",
                                 json={"password": NEW_PASSWORD}, headers=headers)
        self.assertEqual(reset.status_code, 200)
        self.assertEqual(self.status(employee), 401)
        self.assertEqual(self.login(employee, "charlie").status_code, 401)
        self.assertEqual(self.login(employee, "charlie", NEW_PASSWORD).location, "/account/password")

    def test_employee_history_is_scoped_to_session_owner(self):
        with self.app.app_context():
            schedule = WorkSchedule(effective_from=date(2024, 1, 1), weekday_mask=31,
                                    start_local=time(8), end_local=time(17),
                                    created_by_user_id=self.user_id("admin"))
            db.session.add(schedule)
            db.session.flush()
            employees = db.session.scalars(select(Employee).order_by(Employee.employee_code)).all()
            for employee, day in zip(employees, (date(2025, 5, 2), date(2025, 6, 3))):
                db.session.add(Attendance(employee_id=employee.id, work_date=day,
                                          schedule_id=schedule.id, check_in_utc=utc_now()))
            other_id = employees[1].id
            db.session.commit()
        self.login(self.client)
        history = self.client.get("/history?month=2025-05")
        self.assertIn(b"2025-05-02", history.data)
        self.assertNotIn(b"2025-06-03", history.data)
        self.assertEqual(self.client.get(f"/history?employee_id={other_id}").status_code, 403)

    def test_login_rate_limit_is_shared_across_clients(self):
        self.app.config["LOGIN_USERNAME_LIMIT"] = 2
        self.assertEqual(self.login(self.client, password="wrong").status_code, 401)
        self.assertEqual(self.login(self.app.test_client(), " ALICE ", "wrong").status_code, 401)
        result = self.login(self.app.test_client())
        self.assertEqual(result.status_code, 429)
        self.assertGreater(int(result.headers["Retry-After"]), 0)
        self.assertEqual(self.login(self.client, "bruno").status_code, 303)

    def test_ip_limit_across_usernames(self):
        self.app.config["LOGIN_IP_LIMIT"] = 1
        self.assertEqual(self.login(self.client, "alice", "wrong").status_code, 401)
        self.assertEqual(self.login(self.app.test_client(), "bruno").status_code, 429)
