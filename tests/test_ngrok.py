import re
import secrets
import unittest
from contextlib import closing
from http.client import HTTPConnection
from threading import Thread
from urllib.parse import urlencode

from flask import request
from waitress import create_server
from werkzeug.security import generate_password_hash

from facetrack import create_app
from facetrack.extensions import db
from facetrack.models import Organization, User
from facetrack.tunnel import NGROK_HOST


class NgrokTests(unittest.TestCase):
    def setUp(self):
        app = create_app({"TESTING": True, "DEBUG": True, "SECRET_KEY": secrets.token_hex(32),
                          "FACETRACK_ENV": "ngrok", "SQLALCHEMY_DATABASE_URI": "sqlite://"})
        with app.app_context():
            db.create_all()
            db.session.add(Organization(id=1, name="Fixture"))
            db.session.flush()
            db.session.add(User(username_normalized="manager", organization_id=1, role="admin",
                                password_hash=generate_password_hash("fixture-only-password")))
            db.session.commit()
        app.add_url_rule("/test-origin", view_func=lambda: f"{request.remote_addr} {request.host} {request.scheme}")
        self.assertFalse(app.debug)
        self.server = create_server(app, host="127.0.0.1", port=0, threads=1, trusted_proxy="127.0.0.1",
                                    trusted_proxy_count=1, trusted_proxy_headers={"x-forwarded-for", "x-forwarded-proto"},
                                    clear_untrusted_proxy_headers=True)
        runner = Thread(target=self.server.run, daemon=True)
        runner.start()
        self.addCleanup(runner.join, 2)
        self.addCleanup(self.server.close)
        self.addCleanup(self.server.task_dispatcher.shutdown)

    def send(self, path, *, method="GET", headers=None, form=None):
        forwarded = {"Host": NGROK_HOST, "X-Forwarded-Proto": "https", "X-Forwarded-For": "203.0.113.20"}
        forwarded.update(headers or {})
        if form is not None:
            forwarded["Content-Type"] = "application/x-www-form-urlencoded"
        with closing(HTTPConnection("127.0.0.1", self.server.effective_port, timeout=4)) as client:
            client.request(method, path, headers=forwarded, body=urlencode(form) if form is not None else None)
            response = client.getresponse()
            return response.status, dict(response.getheaders()), response.read()

    def test_exact_host_and_proxy_headers(self):
        self.assertEqual(self.send("/health")[0], 200)
        status, _, body = self.send("/test-origin", headers={
            "X-Forwarded-For": "192.0.2.123, 2001:db8::7", "X-Forwarded-Host": "attacker.example",
            "Forwarded": "for=192.0.2.123;proto=http;host=attacker.example", "CF-Connecting-IP": "192.0.2.99",
        })
        self.assertEqual(status, 200)
        self.assertEqual(body.decode(), f"2001:db8::7 {NGROK_HOST} https")
        for headers in (
            {"Host": "other.ngrok-free.dev", "X-Forwarded-Host": NGROK_HOST},
            {"Host": "127.0.0.1"}, {"X-Forwarded-Proto": "http"},
            {"X-Forwarded-Proto": "https, http"}, {"X-Forwarded-For": ""}, {"X-Forwarded-For": "invalid"},
        ):
            with self.subTest(headers=headers):
                self.assertEqual(self.send("/health", headers=headers)[0], 400)

    def test_login_csrf_and_camera_policy(self):
        status, headers, body = self.send("/login")
        self.assertEqual(status, 200)
        self.assertIn("camera=(self)", headers["Permissions-Policy"])
        cookie = headers["Set-Cookie"]
        for flag in ("Secure", "HttpOnly", "SameSite=Lax"):
            self.assertIn(flag, cookie)
        token = re.search(rb'name="csrf_token" value="([^"]+)"', body)[1].decode()
        form = {"username": "manager", "password": "fixture-only-password", "csrf_token": token}
        headers = {"Cookie": cookie.split(";")[0]}
        self.assertEqual(self.send("/login", method="POST", headers=headers, form=form)[0], 400)
        status, login_headers, _ = self.send("/login", method="POST", form=form,
                                             headers={**headers, "Referer": f"https://{NGROK_HOST}/login"})
        self.assertEqual((status, login_headers["Location"]), (303, "/dashboard"))
        self.assertEqual(self.send("/api/session/status",
                                  headers={"Cookie": login_headers["Set-Cookie"].split(";")[0]})[0], 200)
