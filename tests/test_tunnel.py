import re
import secrets
import unittest
from unittest.mock import patch

from flask import request
from werkzeug.security import generate_password_hash

from facetrack import create_app
from facetrack.extensions import db
from facetrack.models import User


HOST = "demo-facetrack.trycloudflare.com"
ORIGIN = f"https://{HOST}"
CF_HEADERS = {"CF-Connecting-IP": "203.0.113.42"}


class TunnelTests(unittest.TestCase):
    def setUp(self):
        self.config = {
            "TESTING": True,
            "LEGACY_EMPLOYEE_MODE": True,
            "DEBUG": True,
            "SECRET_KEY": secrets.token_hex(32),
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
            "FACETRACK_ENV": "tunnel",
            "TUNNEL_HOST": HOST,
        }
        self.app = create_app(self.config)
        self.app.add_url_rule("/client-address", view_func=lambda: request.remote_addr)
        with self.app.app_context():
            db.create_all()
            db.session.add(User(username_normalized="demo", role="admin",
                                password_hash=generate_password_hash("fixture-only-password")))
            db.session.commit()
        self.client = self.app.test_client()

    def get(self, path, *, origin=ORIGIN, headers=CF_HEADERS, remote="127.0.0.1"):
        return self.client.get(path, base_url=origin, headers=headers, environ_overrides={"REMOTE_ADDR": remote})

    def test_origin_rejects_plain_http_even_with_forwarded_header(self):
        response = self.get("/login", origin=f"http://{HOST}",
                            headers={**CF_HEADERS, "X-Forwarded-Proto": "https"})
        self.assertEqual(response.status_code, 400)
        self.assertNotIn("Set-Cookie", response.headers)

    def test_requires_loopback_exact_host_and_single_cloudflare_ip(self):
        for headers, origin, remote in (
            (CF_HEADERS, ORIGIN, "203.0.113.15"),
            (CF_HEADERS, "https://other.trycloudflare.com", "127.0.0.1"),
            ({}, ORIGIN, "127.0.0.1"),
            ({"CF-Connecting-IP": "203.0.113.42, 203.0.113.43"}, ORIGIN, "127.0.0.1"),
        ):
            with self.subTest(headers=headers, origin=origin, remote=remote):
                self.assertEqual(self.get("/health", headers=headers, origin=origin, remote=remote).status_code, 400)
        self.assertEqual(self.get("/health").status_code, 200)

    def test_cloudflare_ip_used_without_trusting_forwarded_for(self):
        response = self.get("/client-address", headers={**CF_HEADERS, "X-Forwarded-For": "192.0.2.5"})
        self.assertEqual(response.get_data(as_text=True), CF_HEADERS["CF-Connecting-IP"])

    def test_cookie_csrf_and_same_origin_routes(self):
        page = self.get("/login")
        self.assertFalse(self.app.debug)
        self.assertIn('action="/login"', page.get_data(as_text=True))
        cookie = page.headers["Set-Cookie"]
        self.assertIn("Secure", cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)
        self.assertNotIn("Domain=", cookie)
        csrf = re.search(rb'name="csrf_token" value="([^"]+)"', page.data)[1].decode()
        form = {"username": "demo", "password": "fixture-only-password", "csrf_token": csrf}

        for referer in (None, "https://other.trycloudflare.com/login"):
            headers = {**CF_HEADERS, "Origin": "https://other.trycloudflare.com"}
            if referer:
                headers["Referer"] = referer
            response = self.client.post("/login", base_url=ORIGIN, headers=headers, data=form)
            self.assertEqual(response.status_code, 400)
            self.assertNotIn("Access-Control-Allow-Origin", response.headers)
        response = self.client.post("/login", base_url=ORIGIN,
                                    headers={**CF_HEADERS, "Referer": f"{ORIGIN}/login"}, data=form)
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.location, "/dashboard")
        self.assertEqual(self.get("/api/session/status").status_code, 200)

    def test_private_paths_are_not_public(self):
        for path in (
            "/.env", "/instance/facetrack.sqlite3", "/data/faces/test.jpg",
            "/static/facetrack.sqlite3", "/static/20180402-114759-vggface2.pt",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.get(path).status_code, 404)

    def test_tunnel_hostname_can_rotate_through_environment(self):
        rotated_host = "rotated-facetrack.trycloudflare.com"
        config = self.config.copy()
        del config["TUNNEL_HOST"]
        with patch.dict("os.environ", {"FACETRACK_TUNNEL_HOST": rotated_host}):
            client = create_app(config).test_client()
        for host, status in ((rotated_host, 200), (HOST, 400), ("localhost", 400), ("127.0.0.1", 400)):
            with self.subTest(host=host):
                response = client.get("/login", base_url=f"https://{host}", headers=CF_HEADERS)
                self.assertEqual(response.status_code, status)

    def test_launcher_config_requires_exact_tunnel_hostname_and_sqlite(self):
        with self.assertRaisesRegex(RuntimeError, "trycloudflare"):
            create_app(self.config | {"TUNNEL_HOST": ".trycloudflare.com"})
        with self.assertRaisesRegex(RuntimeError, "SQLite"):
            create_app(self.config | {"SQLALCHEMY_DATABASE_URI": "postgresql://localhost/demo"})

