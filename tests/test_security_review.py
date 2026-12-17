from datetime import date
from io import BytesIO
import re
import secrets
import unittest

from PIL import Image
from PIL.PngImagePlugin import PngInfo
from sqlalchemy import func, select
from werkzeug.security import generate_password_hash

from facetrack import create_app
from facetrack.ai.recognition import FaceError, decode_image
from facetrack.extensions import db
from facetrack.models import Employee, User


class SecurityReviewTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"LEGACY_EMPLOYEE_MODE": True,
            "TESTING": True, "SECRET_KEY": secrets.token_hex(32), "SQLALCHEMY_DATABASE_URI": "sqlite://",
        })
        with self.app.app_context():
            db.create_all()
            password_hash = generate_password_hash("fixture-qa-password")
            employee = User(username_normalized="review-employee", role="employee", password_hash=password_hash)
            admin = User(username_normalized="review-admin", role="admin", password_hash=password_hash)
            db.session.add_all((employee, admin))
            db.session.flush()
            db.session.add(Employee(user_id=employee.id, employee_code="QA-'_%", start_date=date(2020, 1, 1),
                                    display_name="<em data-qa='probe'>Tên QA</em>"))
            db.session.commit()
        self.client = self.app.test_client()

    def token(self):
        page = self.client.get("/login")
        return re.search(rb'name="csrf_token" value="([^"]+)"', page.data)[1].decode()

    def log_in(self, username, token=None):
        return self.client.post("/login", data={
            "username": username, "password": "fixture-qa-password", "csrf_token": token or self.token(),
        })

    def test_login_rotates_cookie_and_rejects_preauthentication_cookie_replay(self):
        csrf = self.token()
        anonymous = self.client.get_cookie("session").value
        self.assertEqual(self.log_in("review-employee", csrf).status_code, 303)
        signed_in = self.client.get_cookie("session").value
        self.assertNotEqual(anonymous, signed_in)
        attacker = self.app.test_client()
        attacker.set_cookie("session", anonymous)
        self.assertEqual(attacker.get("/api/session/status").status_code, 401)
        self.assertEqual(self.client.get("/api/session/status").status_code, 200)

    def test_authenticated_logout_and_password_change_require_valid_csrf(self):
        self.assertEqual(self.log_in("review-employee").status_code, 303)
        self.assertEqual(self.client.post("/logout", data={"csrf_token": "invalid"}).status_code, 400)
        self.assertEqual(self.client.post("/account/password", data={
            "current_password": "fixture-qa-password", "new_password": "fixture-new-password",
        }).status_code, 400)
        self.assertEqual(self.client.get("/api/session/status").status_code, 200)

    def test_admin_and_employee_escape_stored_markup(self):
        self.assertEqual(self.log_in("review-employee").status_code, 303)
        page = self.client.get("/dashboard")
        self.assertIn(b"&lt;em data-qa=", page.data)
        self.assertNotIn(b"<em data-qa=", page.data)
        self.assertEqual(self.log_in("review-admin").status_code, 303)
        page = self.client.get("/administration")
        self.assertIn(b"&lt;em data-qa=", page.data)
        self.assertNotIn(b"<em data-qa=", page.data)

    def test_quotes_and_wildcards_remain_literal(self):
        self.assertEqual(self.log_in("review-employee' qa").status_code, 401)
        self.assertEqual(self.log_in("review-admin").status_code, 303)
        response = self.client.get("/api/admin/users", query_string={"q": "'_%"})
        self.assertEqual([item["employee_code"] for item in response.json["items"]], ["QA-'_%"])
        self.assertEqual(self.client.get("/api/admin/users", query_string={"q": "unmatched'%"}).json["items"], [])
        with self.app.app_context():
            self.assertEqual(db.session.scalar(select(func.count()).select_from(User)), 2)

    def test_csp_and_cache_headers_keep_app_resources_same_origin(self):
        page = self.client.get("/login")
        self.assertEqual(page.headers["Cache-Control"], "no-store")
        policy = page.headers["Content-Security-Policy"]
        self.assertIn("default-src 'self'", policy)
        self.assertIn("frame-ancestors 'none'", policy)
        self.assertNotIn("'unsafe-inline'", policy)
        self.assertEqual(page.headers["Referrer-Policy"], "same-origin")
        self.assertIn("camera=(self)", page.headers["Permissions-Policy"])
        with self.client.get("/static/js/ui.js") as script:
            self.assertEqual(script.headers["X-Content-Type-Options"], "nosniff")

    def test_tunnel_rejects_short_secret(self):
        with self.assertRaisesRegex(RuntimeError, "32 byte"):
            create_app({"FACETRACK_ENV": "tunnel", "TUNNEL_HOST": "qa.trycloudflare.com",
                        "SECRET_KEY": "short-secret", "SQLALCHEMY_DATABASE_URI": "sqlite://"})

    def test_jpeg_png_and_legacy_png_exif_are_rejected_before_decoder(self):
        image = Image.new("RGB", (120, 120), "blue")
        metadata = Image.Exif()
        metadata[274] = 1
        legacy = PngInfo()
        legacy.add_text("Raw profile type exif", "fixture")
        for file_format, options in (("JPEG", {"exif": metadata}), ("PNG", {"exif": metadata}),
                                     ("PNG", {"pnginfo": legacy})):
            buffer = BytesIO()
            image.save(buffer, format=file_format, **options)
            with self.subTest(file_format=file_format, options=tuple(options)):
                with self.assertRaises(FaceError) as error:
                    decode_image(BytesIO(buffer.getvalue()))
                self.assertEqual(error.exception.code, "IMAGE_METADATA_UNSUPPORTED")

