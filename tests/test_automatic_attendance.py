import json
import os
import re
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, time, timedelta
from http.client import HTTPConnection
from io import BytesIO
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from threading import Barrier, Event, Thread
from time import perf_counter
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import uuid4
from zoneinfo import ZoneInfo

import numpy as np
from waitress import create_server
from werkzeug.security import generate_password_hash

from facetrack import create_app
from facetrack.ai.recognition import MODEL_ID, PIPELINE_VERSION, FaceError
from facetrack.extensions import db
from facetrack.models import ClassroomDay, ClassroomMark, ClassroomSettings, Organization, Student, User
from facetrack.services import classroom as school
from facetrack.services.analytics import Period
from facetrack.tunnel import NGROK_HOST


ZONE = ZoneInfo("Asia/Ho_Chi_Minh")
TODAY = datetime(2026, 12, 14, 8, tzinfo=ZONE)


class AutomaticAttendanceTests(unittest.TestCase):
    def make_app(self, mode="local"):
        directory = self.enterContext(TemporaryDirectory())
        database = (Path(directory) / "test.sqlite3").as_posix()
        app = create_app({"TESTING": True, "SECRET_KEY": "synthetic-attendance-test-key-only", "FACETRACK_ENV": mode,
                          "SQLALCHEMY_DATABASE_URI": f"sqlite:///{database}", "STATION_INTERVAL_MS": 0,
                          "STATION_COOLDOWN_MS": 0})
        self.now = TODAY
        self.enterContext(patch("facetrack.services.classroom.local_now", side_effect=lambda: self.now))
        self.sample_hook = None

        def sample(stream):
            identity, frame = stream.read(2)
            if self.sample_hook:
                self.sample_hook(frame)
            if identity == 250:
                raise FaceError("NO_FACE", "Fixture")
            if identity == 251:
                raise FaceError("MULTIPLE_FACES", "Fixture")
            return self.vector(identity), None

        app.extensions["face_recognition"].automatic_sample = sample
        with app.app_context():
            db.create_all()
            db.session.add_all([Organization(id=n, name=f"Org{n}") for n in (1, 2)])
            db.session.flush()
            digest = generate_password_hash("fixture-password")
            db.session.add_all([User(username_normalized=name, role="admin", organization_id=org, password_hash=digest)
                                for name, org in [("manager1", 1), ("manager2", 1), ("manager3", 2)]])
            db.session.add_all([
                Student(organization_id=org, code=code, name=f"Fixture {code}", class_name=group, active=True,
                        registered_on=TODAY.date(), consent_at=TODAY, face_model=MODEL_ID,
                        face_pipeline=PIPELINE_VERSION, face_revision=uuid4(), face_reference=self.vector(i).tobytes())
                for org, group, code, i in [(1, "A", "ST1", 1), (1, "A", "ST2", 2),
                                            (1, "B", "ST3", 3), (2, "A", "ST4", 4)]
            ])
            db.session.commit()
        self.addCleanup(self.dispose, app)
        self.app = app
        return app

    @staticmethod
    def dispose(app):
        with app.app_context():
            db.engine.dispose()

    @staticmethod
    def vector(index):
        result = np.zeros(512, dtype="<f4")
        result[index] = 1
        return result

    @staticmethod
    def token(data):
        return re.search(rb'name="csrf_token" value="([^"]+)"', data)[1].decode()

    def station(self, name="manager1", group="A"):
        client = self.app.test_client()
        token = self.token(client.get("/login").data)
        self.assertEqual(client.post("/login", data={"username": name, "password": "fixture-password",
                                                     "csrf_token": token}).status_code, 303)
        token = self.token(client.get("/classroom/attendance").data)
        self.assertEqual(client.post("/classroom/attendance", data={"csrf_token": token,
                                                                   "station_class": group}).location, "/classroom/station")
        return client, token, str(uuid4())

    def scan(self, station, seq, identity=1, image_number=None):
        client, csrf, stream_id = station
        if image_number is None:
            image_number = seq
        return client.post("/classroom/station/auto-mark", headers={"X-CSRFToken": csrf}, data={
            "stream": stream_id, "sequence": str(seq), "image": (BytesIO(bytes([identity, image_number])), "frame.jpg"),
        })

    def marks(self):
        with self.app.app_context():
            return db.session.scalars(db.select(ClassroomMark).where(ClassroomMark.marked_at.is_not(None))).all()

    def test_scope_quality_stability_and_duplicates(self):
        self.make_app()
        station = self.station()
        self.assertIn(b"data-auto-url", station[0].get("/classroom/station").data)
        for seq, identity, code in [(1, 3, "UNKNOWN_FACE"), (2, 4, "UNKNOWN_FACE"), (3, 5, "UNKNOWN_FACE"),
                                    (4, 250, "NO_FACE"), (5, 251, "MULTIPLE_FACES")]:
            self.assertEqual(self.scan(station, seq, identity).json["error"]["code"], code)
        for seq, identity, confirmed in [(6, 1, 1), (7, 2, 1), (8, 1, 1), (9, 1, 2)]:
            result = self.scan(station, seq, identity)
            self.assertEqual(result.status_code, 202)
            self.assertEqual(result.json["confirmed"], confirmed)
            self.assertNotIn("name", result.json)
        self.assertFalse(self.marks())
        saved = self.scan(station, 10)
        self.assertEqual((saved.status_code, saved.json["code"]), (201, "ST1"))
        for seq in (11, 12):
            self.assertEqual(self.scan(station, seq).status_code, 202)
        duplicate = self.scan(station, 13)
        self.assertEqual((duplicate.status_code, duplicate.json["state"]), (200, "ALREADY_CHECKED_IN"))
        self.assertEqual(duplicate.json["stamp"], saved.json["stamp"])
        self.assertEqual(len(self.marks()), 1)

    def test_first_stamp_and_statistics_across_repeats_and_days(self):
        self.make_app()
        with self.app.app_context():
            db.session.add(ClassroomSettings(organization_id=1, starts=time(8), ends=time(17)))
            db.session.commit()
        self.now = TODAY.replace(hour=7, minute=55)
        station = self.station()
        page = station[0].get("/classroom/station")
        self.assertIn("charset=utf-8", page.content_type.lower())
        self.assertIn("Điểm danh sinh viên", page.get_data(as_text=True))
        self.assertIn("Tắt quét tự động", page.get_data(as_text=True))
        for seq in (1, 2):
            self.assertEqual(self.scan(station, seq).status_code, 202)
        first = self.scan(station, 3)
        self.assertEqual((first.status_code, first.json["message"]), (201, "Có mặt"))
        self.now = TODAY.replace(hour=8, minute=15)
        for seq in (4, 5, 6):
            repeat = self.scan(station, seq)
        self.assertEqual((repeat.status_code, repeat.json["state"]), (200, "ALREADY_CHECKED_IN"))
        self.assertEqual(first.json["stamp"], repeat.json["stamp"])
        for seq in (7, 8, 9):
            late = self.scan(station, seq, identity=2)
        self.assertEqual((late.status_code, late.json["message"]), (201, "Đi muộn"))
        self.now = TODAY.replace(hour=9, minute=30)
        for seq in (10, 11, 12):
            late_again = self.scan(station, seq, identity=2)
        self.assertEqual(late_again.json["stamp"], late.json["stamp"])
        self.assertEqual(len(self.marks()), 2)
        with self.app.app_context():
            period = Period(TODAY.date(), TODAY.date())
            rows = db.session.execute(school.report_rows(1, period)).all()
            counts, daily, _, _ = school.totals(rows, rows, self.now)
            self.assertEqual(counts.get("Có mặt"), 1)
            self.assertEqual(counts.get("Đi muộn"), 1)
            self.assertEqual(daily[TODAY.date().isoformat()], 2)
            self.assertEqual(db.session.scalar(db.select(db.func.count()).select_from(ClassroomDay)), 1)
        self.assertEqual(station[0].post("/classroom/station/unlock", data={
            "csrf_token": station[1], "password": "fixture-password",
        }).status_code, 303)
        history = station[0].get("/classroom/history?on=" + TODAY.date().isoformat()).get_data(as_text=True)
        self.assertEqual(history.count("Đi muộn"), 1)
        self.assertIn("07:55", history)

        self.now = TODAY + timedelta(days=1, minutes=10)
        tomorrow = self.station()
        for seq in (1, 2, 3):
            distinct = self.scan(tomorrow, seq)
        self.assertEqual((distinct.status_code, distinct.json["message"]), (201, "Đi muộn"))
        self.assertNotEqual(distinct.json["stamp"], first.json["stamp"])
        self.assertEqual(len(self.marks()), 3)

    def test_replay_disconnect_and_closed_after_inference(self):
        self.make_app()
        station = self.station()
        self.assertEqual(self.scan(station, 1).json["confirmed"], 1)
        self.assertEqual(self.scan(station, 2, image_number=1).json["confirmed"], 0)
        self.assertEqual(self.scan(station, 3).json["confirmed"], 1)
        new_stream = station[:2] + (str(uuid4()),)
        self.assertEqual(self.scan(new_stream, 1).json["confirmed"], 1)
        self.assertEqual(self.scan(new_stream, 2).json["confirmed"], 2)
        self.sample_hook = lambda _: setattr(self, "now", TODAY.replace(hour=18))
        self.assertEqual(self.scan(new_stream, 3).json["error"]["code"], "STATION_CLOSED")
        self.assertFalse(self.marks())
        self.assertFalse(station[0].get("/classroom/station/status").json["open"])

    def test_two_stations_commit_one_mark(self):
        self.make_app()
        first, second = self.station(), self.station("manager2")
        for station in (first, second):
            for seq in (1, 2):
                self.assertEqual(self.scan(station, seq).status_code, 202)
        barrier = Barrier(2, timeout=5)
        self.sample_hook = lambda _: barrier.wait()
        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(executor.map(lambda station: self.scan(station, 3), (first, second)))
        self.assertEqual(sorted(response.status_code for response in responses), [200, 201])
        self.assertEqual(responses[0].json["stamp"], responses[1].json["stamp"])
        self.assertEqual(len(self.marks()), 1)

    def test_same_station_busy_and_manual_fallback(self):
        self.make_app()
        client, token, stream = self.station()
        second = self.app.test_client()
        second.set_cookie("session", client.get_cookie("session").value)
        entered, release = Event(), Event()

        def slow(_):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("test synchronization timeout")

        self.sample_hook = slow
        with ThreadPoolExecutor(max_workers=1) as executor:
            pending = executor.submit(self.scan, (client, token, stream), 1)
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(self.scan((second, token, stream), 2).json["error"]["code"], "FRAME_BUSY")
                manual = second.post("/classroom/station/mark", headers={"X-CSRFToken": token})
                self.assertEqual(manual.json["error"]["code"], "FRAME_BUSY")
            finally:
                release.set()
            self.assertEqual(pending.result().status_code, 202)
        self.assertFalse(self.marks())

    def test_automatic_requires_class(self):
        self.make_app()
        station = self.station(group="")
        self.assertEqual(self.scan(station, 1).json["error"]["code"], "STATION_CLASS_REQUIRED")
        self.assertNotIn(b"data-auto-url", station[0].get("/classroom/station").data)

    def test_waitress_http_local_and_ngrok_origin(self):
        for mode in ("local", "ngrok"):
            with self.subTest(mode=mode):
                self.assert_http_station(mode)

    def assert_http_station(self, mode):
        app = self.make_app(mode)
        # Each origin case needs its own clock and application.
        options = {}
        headers = {}
        origin = "http://127.0.0.1"
        if mode == "ngrok":
            options = dict(trusted_proxy="127.0.0.1", trusted_proxy_count=1,
                           trusted_proxy_headers={"x-forwarded-for", "x-forwarded-proto"})
            headers |= {"Host": NGROK_HOST, "X-Forwarded-Proto": "https", "X-Forwarded-For": "203.0.113.20"}
            origin = "https://" + NGROK_HOST
        server = create_server(app, host="127.0.0.1", port=0, threads=2, **options)
        runner = Thread(target=server.run, daemon=True)
        runner.start()
        self.addCleanup(runner.join, 2)
        self.addCleanup(server.close)
        self.addCleanup(server.task_dispatcher.shutdown)
        headers["Referer"] = origin + "/classroom/station"

        def send(path, method="GET", body=None, content_type=None, csrf=None):
            request_headers = dict(headers)
            if content_type:
                request_headers["Content-Type"] = content_type
            if csrf:
                request_headers["X-CSRFToken"] = csrf
            with closing(HTTPConnection("127.0.0.1", server.effective_port, timeout=5)) as connection:
                connection.request(method, path, body, request_headers)
                response = connection.getresponse()
                cookie = response.getheader("Set-Cookie")
                if cookie:
                    if mode == "ngrok":
                        self.assertIn("Secure", cookie)
                    headers["Cookie"] = cookie.split(";")[0]
                return response.status, response.read()

        def post_form(path, **form):
            return send(path, "POST", urlencode(form).encode(), "application/x-www-form-urlencoded")

        token = self.token(send("/login")[1])
        self.assertEqual(post_form("/login", username="manager1", password="fixture-password", csrf_token=token)[0], 303)
        token = self.token(send("/classroom/attendance")[1])
        self.assertEqual(post_form("/classroom/attendance", station_class="A", csrf_token=token)[0], 303)
        token = json.loads(send("/classroom/station/status")[1])["csrf"]
        camera_id = str(uuid4())
        timing = []
        for seq in range(1, 10):
            fields = {"sequence": str(seq), "stream": camera_id}
            body = b"".join(
                f'--test\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
                for key, value in fields.items()
            ) + (b'--test\r\nContent-Disposition: form-data; name="image"; filename="fixture.jpg"\r\n'
                 b'Content-Type: image/jpeg\r\n\r\n' + bytes([1, seq]) + b'\r\n--test--\r\n')
            started = perf_counter()
            status, _ = send("/classroom/station/auto-mark", "POST", body, "multipart/form-data; boundary=test", token)
            timing.append((perf_counter() - started) * 1000)
            self.assertEqual(status, (201 if seq == 3 else 200) if seq % 3 == 0 else 202)
        if os.getenv("FACETRACK_TEST_TIMING"):
            print(f"{mode} simulated AI HTTP n={len(timing)} median={median(timing):.1f}ms max={max(timing):.1f}ms")
