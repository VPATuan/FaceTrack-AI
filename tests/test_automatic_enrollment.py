import os
from datetime import datetime, time
from zoneinfo import ZoneInfo
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from io import BytesIO
from unittest.mock import patch
from uuid import uuid4

import numpy as np
from PIL import Image
from sqlalchemy.exc import OperationalError
from werkzeug.security import generate_password_hash

from facetrack import create_app
from facetrack.ai.enrollment import validate_frame
from facetrack.ai.recognition import FaceError, FaceRecognitionService
from facetrack.extensions import db
from facetrack.models import ClassroomMark, ClassroomSettings, Organization, Student, User
from facetrack.services.enrollment import MAX_CAPTURE_ATTEMPTS, SAMPLE_TARGET
from facetrack.tunnel import NGROK_HOST, configure_tunnel
import test_classroom


class AutomaticEnrollmentTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        database = (Path(directory) / "test.sqlite3").as_posix()
        self.app = create_app({"TESTING": True, "SECRET_KEY": "fixture", "SQLALCHEMY_DATABASE_URI": f"sqlite:///{database}",
                               "AUTO_ENROLL_INTERVAL_MS": 0})
        self.addCleanup(self.dispose_database)
        self.app.extensions["face_recognition"].automatic_sample = self.sample
        self.identity = 0
        self.image_value = 0
        with self.app.app_context():
            db.create_all()
            db.session.add_all([Organization(id=number, name=f"Fixture {number}") for number in (1, 2)])
            db.session.flush()
            password = generate_password_hash("fixture-password")
            db.session.add_all([User(username_normalized=f"manager{number}", role="admin",
                                     organization_id=number, password_hash=password) for number in (1, 2)])
            db.session.commit()
        self.client, self.headers = self.login(1)
        self.addCleanup(self.clear_drafts)

    def dispose_database(self):
        with self.app.app_context():
            db.engine.dispose()

    def clear_drafts(self):
        store = self.app.extensions["automatic_enrollment"]
        for key, draft in list(store._drafts.items()):
            store.remove(key, draft)

    def login(self, number):
        client = self.app.test_client()
        csrf = test_classroom.ClassroomTests.find_token(client.get("/login"))
        response = client.post("/login", data={"username": f"manager{number}", "password": "fixture-password",
                                               "csrf_token": csrf})
        self.assertEqual(response.status_code, 303)
        csrf = test_classroom.ClassroomTests.find_token(client.get("/dashboard", follow_redirects=True))
        return client, {"X-CSRFToken": csrf}

    def sample(self, _stream):
        vector = np.zeros(512, dtype=np.float32)
        vector[self.identity] = 1
        self.image_value += 3
        return vector, self.image_value.to_bytes(4, "big")

    def begin(self, code="TEST01", **overrides):
        path = f"/classroom/faces/automatic/{uuid4()}"
        response = self.client.post(path, headers=self.headers,
                                    data={"code": code, "name": "Synthetic Student", "class_name": "DA1",
                                          "kiosk_consent": "yes"} | overrides)
        return path + "/frame", response

    def frame(self, path, seq, client=None, headers=None):
        return (client or self.client).post(path, headers=headers or self.headers, data={
            "sequence": str(seq), "image": (BytesIO(b"mock-frame"), "frame.jpg"),
        })

    def student_count(self):
        with self.app.app_context():
            return db.session.scalar(db.select(db.func.count()).select_from(Student))

    def test_utf8_enrollment_and_batch_progress(self):
        page = self.client.get("/classroom/students/new")
        self.assertIn("charset=utf-8", page.content_type.lower())
        self.assertIn(b'charset="utf-8"', page.data.lower())
        self.assertIn("Đặt khuôn mặt trong khung và nhìn thẳng vào camera. Giữ đủ ánh sáng.", page.get_data(as_text=True))
        self.assertIn("Camera đăng ký", page.get_data(as_text=True))
        self.assertIn("Tiến độ đăng ký: 0/20 ảnh", page.get_data(as_text=True))
        self.assertNotIn("Đã thu 0 ảnh", page.get_data(as_text=True))
        script = self.client.get("/static/js/automatic-enrollment.js")
        self.assertIn("charset=utf-8", script.content_type.lower())
        self.assertIn("Đăng ký khuôn mặt thành công", script.get_data(as_text=True))
        script.close()

        def fake_batch(streams, seen):
            results = []
            for stream in streams:
                if stream.read() == b"reject":
                    results.append(FaceError("FACE_BLUR", "Ảnh bị mờ."))
                else:
                    results.append(self.sample(stream))
            return results, {"validation_ms": 0, "embedding_ms": 0}

        self.app.extensions["face_recognition"].automatic_samples = fake_batch
        path, _ = self.begin()

        def batch(start, images, key=None):
            return self.client.post(path, headers=self.headers, data={
                "sequence": str(start), "batch_id": key or str(uuid4()),
                "images": [(BytesIO(value), "frame.jpg") for value in images],
            })

        key = str(uuid4())
        partial = batch(1, [b"valid", b"reject", b"valid", b"valid"], key)
        self.assertEqual(partial.json["accepted_indexes"], [0, 2, 3])
        self.assertEqual(partial.json["hint"], "Ảnh bị mờ.")
        self.assertEqual(partial.json["accepted_count"], 3)
        self.assertEqual(partial.json["processed_count"], 4)
        self.assertEqual(partial.json["rejected_counts"], {"FACE_BLUR": 1})
        self.assertEqual(batch(1, [b"valid", b"reject", b"valid", b"valid"], key).json, partial.json)
        self.assertEqual(batch(4, [b"valid"] * 5).status_code, 400)
        for start in (4, 8, 12, 16):
            self.assertEqual(batch(start, [b"valid"] * 4).json["accepted"], start + 3)
        self.assertEqual(self.student_count(), 0)
        key = str(uuid4())
        last = batch(20, [b"valid"], key).json
        self.assertTrue(last["saved"])
        self.assertEqual(batch(20, [b"valid"], key).json, last)
        self.assertEqual(self.student_count(), 1)
        if os.getenv("FACETRACK_TEST_TIMING"):
            print(f"Synthetic SQLite enrollment save: {last['timings']['save_ms']:.1f}ms")

    def test_frontal_frames_progress_and_exact_replay(self):
        tile = np.random.default_rng(42).integers(65, 190, (16, 16, 3), dtype=np.uint8)
        image = np.tile(tile, (15, 20, 1))
        face = {"box": (105, 55, 215, 190), "confidence": 0.99,
                "landmarks": [(131, 92), (187, 92), (159, 121), (137, 143), (181, 143)]}
        detections = []

        class Detector:
            def detect(self, frame, **kwargs):
                detections.append(1)
                return [face]

        class Recognizer:
            def get_embeddings(self, crops):
                vectors = np.zeros((len(crops), 512), dtype=np.float32)
                vectors[:, 0] = 1
                return vectors

        self.app.extensions["face_recognition"] = FaceRecognitionService(lambda: (Detector(), Recognizer()))
        path, _ = self.begin()

        def frame_bytes(index, compression=6):
            pixels = image.copy()
            pixels[80, 130 + index, :] = 0
            buffer = BytesIO()
            Image.fromarray(pixels[:, :, ::-1]).save(buffer, "PNG", compress_level=compression)
            return buffer.getvalue()

        def send(seq, frames):
            return self.client.post(path, headers=self.headers, data={
                "sequence": seq, "batch_id": str(uuid4()),
                "images": [(BytesIO(payload), "frame.png") for payload in frames],
            }).json

        first = send(1, [frame_bytes(0), frame_bytes(0, compression=0), frame_bytes(1)])
        self.assertEqual(first["accepted_count"], 2)
        self.assertEqual(first["rejected_counts"], {"DUPLICATE_FRAME": 1})
        self.assertEqual(first["processed_count"], 3)
        self.assertEqual(len(detections), 2)
        remaining = [frame_bytes(i) for i in range(2, SAMPLE_TARGET)]
        count = first["accepted_count"]
        for offset in range(0, len(remaining), 4):
            batch = remaining[offset:offset + 4]
            result = send(count + 1, batch)
            count += len(batch)
            self.assertEqual(result["accepted_count"], count)
            self.assertEqual(result["saved"], count == SAMPLE_TARGET)
        self.assertEqual(count, SAMPLE_TARGET)
        self.assertEqual(self.student_count(), 1)
        self.assertEqual(len(detections), SAMPLE_TARGET)

    def test_batch_upload_through_ngrok_origin_policy(self):
        self.app.config.update(FACETRACK_ENV="ngrok", SECRET_KEY="fixture-key-for-ngrok-origin-tests-only")
        configure_tunnel(self.app)
        origin = "https://" + NGROK_HOST
        client = self.app.test_client()
        headers = {"X-Forwarded-For": "127.0.0.1", "Referer": origin + "/classroom/students/new"}

        def open_url(path, method="GET", data=None):
            return client.open(path, method=method, base_url=origin, data=data, headers=headers)

        token = test_classroom.ClassroomTests.find_token(open_url("/login"))
        result = open_url("/login", "POST", {"username": "manager1", "password": "fixture-password",
                                             "csrf_token": token})
        self.assertEqual(result.status_code, 303)
        self.assertIn("Secure", result.headers["Set-Cookie"])
        token = test_classroom.ClassroomTests.find_token(open_url("/classroom/students/new"))
        headers["X-CSRFToken"] = token
        path = f"/classroom/faces/automatic/{uuid4()}"
        self.assertEqual(open_url(path, "POST", {"code": "HTTPS-TEST", "name": "Fixture",
                                                  "class_name": "DA1", "kiosk_consent": "yes"}).status_code, 200)
        self.app.extensions["face_recognition"].automatic_samples = (
            lambda streams, seen: ([self.sample(stream) for stream in streams], {})
        )
        for seq in range(1, SAMPLE_TARGET, 4):
            result = open_url(path + "/frame", "POST", {
                "sequence": seq, "batch_id": str(uuid4()),
                "images": [(BytesIO(b"fixture"), "frame.png") for _ in range(4)],
            })
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json["accepted_count"], seq + 3)
        self.assertTrue(result.json["saved"])
        self.assertEqual(self.student_count(), 1)

    def test_new_automatic_profile_is_used_by_station_and_manual_fallback(self):
        now = datetime(2026, 12, 18, 7, 55, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh"))
        clock = self.enterContext(patch("facetrack.services.classroom.local_now", return_value=now))
        self.enterContext(patch("facetrack.services.enrollment.local_now", return_value=now))
        self.app.config.update(STATION_INTERVAL_MS=0, STATION_COOLDOWN_MS=0)
        with self.app.app_context():
            db.session.add(ClassroomSettings(organization_id=1, starts=time(8), ends=time(17)))
            db.session.commit()

        path, initial = self.begin()
        self.assertEqual(initial.status_code, 200)
        service = self.app.extensions["face_recognition"]
        service.automatic_samples = lambda streams, seen: ([self.sample(stream) for stream in streams], {})
        for seq in range(1, SAMPLE_TARGET, 4):
            result = self.client.post(path, headers=self.headers, data={
                "sequence": seq, "batch_id": str(uuid4()),
                "images": [(BytesIO(b"fixture"), "frame.jpg") for _ in range(4)],
            })
            self.assertEqual(result.json["accepted_count"], seq + 3)
        self.assertTrue(result.json["saved"])
        self.assertEqual(self.client.post("/classroom/attendance", headers=self.headers,
                                          data={"station_class": "DA1"}).status_code, 303)

        stream_id = str(uuid4())
        for seq in (1, 2, 3):
            marked = self.client.post("/classroom/station/auto-mark", headers=self.headers, data={
                "image": (BytesIO(bytes([seq])), "frame.jpg"),
                "stream": stream_id, "sequence": seq,
            })
            self.assertEqual(marked.status_code, 201 if seq == 3 else 202)
        self.assertEqual(marked.json["code"], "TEST01")

        clock.return_value = now.replace(hour=8, minute=15)
        frame = BytesIO()
        Image.new("RGB", (32, 32), (125, 125, 125)).save(frame, "PNG")
        frame.seek(0)
        with patch.object(service, "_embeddings", return_value=[self.sample(None)[0]]):
            duplicate = self.client.post("/classroom/station/mark", headers=self.headers, data={
                "image": (frame, "frame.png"),
            })
        self.assertEqual(duplicate.status_code, 200)
        self.assertEqual(duplicate.json["state"], "ALREADY_CHECKED_IN")
        self.assertEqual(duplicate.json["stamp"], marked.json["stamp"])
        self.assertEqual(datetime.fromisoformat(marked.json["stamp"]), now)
        with self.app.app_context():
            self.assertEqual(db.session.scalar(db.select(db.func.count()).select_from(ClassroomMark)), 1)

    def test_batch_attempt_limit_never_creates_incomplete_profile(self):
        def reject(streams, seen):
            return [FaceError("NO_FACE", "No face") for _ in streams], {}

        self.app.extensions["face_recognition"].automatic_samples = reject
        path, _ = self.begin()
        for _ in range(MAX_CAPTURE_ATTEMPTS // 4):
            result = self.post_rejected_batch(path)
            self.assertEqual(result.json["accepted_count"], 0)
        self.assertEqual(result.json["processed_count"], MAX_CAPTURE_ATTEMPTS)
        self.assertEqual(result.json["rejected_counts"], {"NO_FACE": MAX_CAPTURE_ATTEMPTS})
        self.assertEqual(self.post_rejected_batch(path).json["error"]["code"], "CAPTURE_LIMIT")
        self.assertEqual(self.student_count(), 0)

    def post_rejected_batch(self, path):
        return self.client.post(path, headers=self.headers, data={
            "sequence": 1, "batch_id": str(uuid4()),
            "images": [(BytesIO(b"fixture"), "frame.png") for _ in range(4)],
        })

    def test_twenty_frames_atomic_retry_and_next_student(self):
        page = self.client.get("/classroom/students/new")
        self.assertIn(b"data-auto-enrollment", page.data)
        self.assertIn(b"data-finish", page.data)
        for code in ("TEST01", "TEST02"):
            path, response = self.begin(code)
            self.assertEqual(response.status_code, 200)
            for seq in range(1, SAMPLE_TARGET):
                self.assertEqual(self.frame(path, seq).json["accepted"], seq)
            self.assertEqual(self.student_count(), 0 if code == "TEST01" else 1)
            last = self.frame(path, SAMPLE_TARGET)
            self.assertTrue(last.json["saved"])
            self.assertTrue(self.frame(path, SAMPLE_TARGET).json["saved"])
            self.assertEqual(self.frame(path, SAMPLE_TARGET + 1).status_code, 400)
        with self.app.app_context():
            rows = db.session.scalars(db.select(Student).order_by(Student.code)).all()
            self.assertEqual([row.code for row in rows], ["TEST01", "TEST02"])
            self.assertTrue(all(len(row.face_reference) == 2048 for row in rows))
        self.assertEqual(self.begin("test01")[1].status_code, 409)
        self.assertEqual(self.student_count(), 2)

    def test_consent_cancel_identity_duplicate_and_tenant_scope(self):
        self.assertEqual(self.begin(kiosk_consent="no")[1].status_code, 400)
        path, _ = self.begin()
        self.assertEqual(self.frame(path, 1).json["accepted"], 1)
        other, headers = self.login(2)
        self.assertEqual(self.frame(path, 2, other, headers).status_code, 410)
        self.assertEqual(other.delete(path, headers=headers).status_code, 410)
        self.image_value -= 3
        self.assertEqual(self.frame(path, 2).json["error"]["code"], "DUPLICATE_FRAME")
        self.identity = 1
        result = self.frame(path, 2)
        self.assertEqual(result.json["error"]["code"], "FACE_CHANGED")
        self.assertTrue(self.client.delete(path, headers=self.headers).json["cancelled"])
        self.assertEqual(self.frame(path, 2).status_code, 410)
        self.assertEqual(self.student_count(), 0)
        self.assertEqual(self.begin()[1].status_code, 200)

    def test_database_failure_rolls_back_entire_profile(self):
        path, _ = self.begin()
        for seq in range(1, SAMPLE_TARGET):
            self.assertEqual(self.frame(path, seq).status_code, 200)
        with patch("facetrack.services.enrollment.audit",
                   side_effect=OperationalError("synthetic write", None, sqlite3.OperationalError("database is locked"))):
            self.assertEqual(self.frame(path, SAMPLE_TARGET).status_code, 503)
        self.assertEqual(self.student_count(), 0)
        self.assertEqual(self.frame(path, SAMPLE_TARGET).status_code, 410)
        self.assertEqual(self.begin()[1].status_code, 200)

    def test_cancel_while_inference_runs_on_another_connection(self):
        path, _ = self.begin()
        entered, release = Event(), Event()

        def slow_sample(stream):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("test synchronization timeout")
            return self.sample(stream)

        other = self.app.test_client()
        cookie = self.client.get_cookie("session")
        other.set_cookie("session", cookie.value)
        self.app.extensions["face_recognition"].automatic_sample = slow_sample
        with ThreadPoolExecutor(max_workers=1) as executor:
            result = executor.submit(self.frame, path, 1)
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(self.frame(path, 1, other).json["error"]["code"], "FRAME_BUSY")
                self.assertTrue(other.delete(path, headers=self.headers).json["cancelled"])
            finally:
                release.set()
            self.assertEqual(result.result().status_code, 410)
        self.assertEqual(self.student_count(), 0)

    def test_expired_and_interrupted_sessions(self):
        path, _ = self.begin()
        self.assertEqual(self.frame(path, 1).status_code, 200)
        self.login(1)
        self.assertEqual(self.frame(path, 2).status_code, 401)
        self.assertEqual(self.student_count(), 0)


class EnrollmentQualityTests(unittest.TestCase):
    def test_quality_checks(self):
        frame = np.random.default_rng(42).integers(65, 190, (240, 320, 3), dtype=np.uint8)
        face = {"box": (105, 55, 215, 190), "confidence": 0.99,
                "landmarks": [(131, 92), (187, 92), (159, 121), (137, 143), (181, 143)]}
        self.assertEqual(validate_frame(frame, [face]).shape, (135, 110, 3))
        cases = [
            (frame, [], "NO_FACE"),
            (frame, [face, face], "MULTIPLE_FACES"),
            (np.zeros_like(frame), [face], "FACE_LIGHTING"),
            (np.full_like(frame, 120), [face], "FACE_BLUR"),
            (frame, [face | {"landmarks": None}], "LANDMARKS_INVALID"),
            (frame, [face | {"landmarks": [(131, 92), (187, 92), (199, 121), (137, 143), (181, 143)]}], "FACE_POSE"),
            (frame, [face | {"box": (10, 55, 120, 190)}], "FACE_OUTSIDE_GUIDE"),
            (frame, [face | {"box": (105, 55, 150, 100)}], "FACE_TOO_SMALL"),
        ]
        for image, detections, expected in cases:
            with self.subTest(expected=expected), self.assertRaises(FaceError) as error:
                validate_frame(image, detections)
            self.assertEqual(error.exception.code, expected)
