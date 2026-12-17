import io
import re
import secrets
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

import numpy as np
from flask_migrate import upgrade
from PIL import Image
from sqlalchemy import select
from werkzeug.security import generate_password_hash

from facetrack import create_app
from facetrack.ai.recognition import FaceError, FaceRecognitionService, SIMILARITY_THRESHOLD, decode_image
from facetrack.extensions import db
from facetrack.models import Attendance, Employee, FaceProfile, User


PASSWORD = "Fixture-face-password"


def image_bytes(size=(120, 120), color=(240, 20, 10)):
    image = io.BytesIO()
    Image.new("RGB", size, color).save(image, format="PNG")
    return image.getvalue()


def vector(first, second=0):
    result = np.zeros(512, dtype=np.float32)
    result[:2] = (first, second)
    return result


class Detector:
    count = 1
    confidence = 0.99

    def detect(self, image):
        return [{"box": (10, 10, 110, 110), "confidence": self.confidence}] * self.count


class Recognizer:
    def get_embedding(self, crop):
        return vector(1) if crop[0, 0, 2] > crop[0, 0, 0] else vector(0, 1)


class FaceServiceTests(unittest.TestCase):
    def test_rgb_is_converted_to_bgr(self):
        decoded = decode_image(io.BytesIO(image_bytes()))
        self.assertEqual(decoded[0, 0].tolist(), [10, 20, 240])
        self.assertTrue(decoded.flags.c_contiguous)

    def test_threshold_from_desktop_and_single_model_load(self):
        calls = []
        detector = Detector()
        answers = iter((vector(1), vector(0.6, 0.8), vector(0.59, np.sqrt(1 - 0.59**2))))

        class TestRecognizer:
            def get_embedding(self, _image):
                return next(answers)

        def load():
            calls.append(True)
            return detector, TestRecognizer()

        self.assertEqual(SIMILARITY_THRESHOLD, 0.60)
        service = FaceRecognitionService(load)
        for expected in (True, True, False):
            matched, _ = service.verify(io.BytesIO(image_bytes()), vector(1).astype("<f4").tobytes())
            self.assertEqual(matched, expected)
        self.assertEqual(len(calls), 1)

    def test_busy_model_rejects_parallel_inference(self):
        in_model, release = Event(), Event()

        class BlockingRecognizer:
            def get_embedding(self, _crop):
                in_model.set()
                if not release.wait(5):
                    raise RuntimeError("test timeout")
                return vector(1)

        service = FaceRecognitionService(lambda: (Detector(), BlockingRecognizer()))
        reference = vector(1).astype("<f4").tobytes()
        with ThreadPoolExecutor(1) as pool:
            result = pool.submit(service.verify, io.BytesIO(image_bytes()), reference)
            try:
                self.assertTrue(in_model.wait(5))
                with self.assertRaises(FaceError) as error:
                    service.verify(io.BytesIO(image_bytes()), reference)
                self.assertEqual(error.exception.code, "AI_BUSY")
            finally:
                release.set()
            self.assertTrue(result.result(timeout=5)[0])


class FaceHTTPTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        path = (Path(folder) / "face.sqlite").as_posix()
        self.app = create_app({"LEGACY_EMPLOYEE_MODE": True,
            "TESTING": True,
            "SECRET_KEY": secrets.token_hex(32),
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{path}",
            "FACE_USER_LIMIT": 100,
            "FACE_IP_LIMIT": 100,
        })
        self.addCleanup(self.dispose_database)
        self.detector = Detector()
        self.app.extensions["face_recognition"] = FaceRecognitionService(lambda: (self.detector, Recognizer()))
        with self.app.app_context():
            upgrade()
            self.employee_ids = []
            for name in ("admin", "alice", "bob"):
                user = User(username_normalized=name, role="admin" if name == "admin" else "employee",
                            password_hash=generate_password_hash(PASSWORD))
                db.session.add(user)
                db.session.flush()
                if name != "admin":
                    employee = Employee(user_id=user.id, employee_code=name.upper(),
                                        display_name=name.title(), start_date=date(2024, 1, 1))
                    db.session.add(employee)
                    db.session.flush()
                    self.employee_ids.append(employee.id)
            db.session.commit()
        self.admin, self.alice, self.bob = [self.app.test_client() for _ in range(3)]
        for client, username in ((self.admin, "admin"), (self.alice, "alice"), (self.bob, "bob")):
            csrf = re.search(rb'name="csrf_token" value="([^"]+)"', client.get("/login").data)[1].decode()
            result = client.post("/login", data={"username": username, "password": PASSWORD, "csrf_token": csrf})
            self.assertEqual(result.status_code, 303)
        self.admin_headers = self.headers(self.admin, "/administration")
        self.alice_headers = self.headers(self.alice, "/attendance")
        self.profile_url = f"/api/admin/employees/{self.employee_ids[0]}/face-profile"

    def dispose_database(self):
        with self.app.app_context():
            db.engine.dispose()

    @staticmethod
    def headers(client, url):
        response = client.get(url)
        token = re.search(rb'name="csrf_token" value="([^"]+)"', response.data)[1].decode()
        return {"X-CSRFToken": token}

    def enroll(self, payload=None, count=3):
        if payload is None:
            payload = image_bytes()
        return self.admin.post(self.profile_url, headers=self.admin_headers,
                               data={"images": [(io.BytesIO(payload), f"{i}.png") for i in range(count)]})

    def verify(self, payload=None, extra=None):
        data = {"image": (io.BytesIO(image_bytes() if payload is None else payload), "frame.png")}
        if extra:
            data.update(extra)
        response = self.alice.post("/api/attendance/verify-face", headers=self.alice_headers, data=data)
        response.request.input_stream.close()
        return response

    def test_admin_enrollment_and_employee_1_to_1_verification(self):
        self.assertEqual(self.enroll().status_code, 201)
        other_url = f"/api/admin/employees/{self.employee_ids[1]}/face-profile"
        other_face = image_bytes(color=(10, 20, 240))
        self.assertEqual(self.admin.post(other_url, headers=self.admin_headers, data={
            "images": [(io.BytesIO(other_face), f"{i}.png") for i in range(3)],
        }).status_code, 201)
        response = self.verify()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json["verified"])
        self.assertAlmostEqual(response.json["similarity"], 1)
        response = self.verify(other_face, extra={"employee_id": str(self.employee_ids[1])})
        self.assertEqual(response.status_code, 422)
        self.assertFalse(response.json["verified"])
        self.assertAlmostEqual(response.json["similarity"], 0)
        with self.app.app_context():
            profile = db.session.get(FaceProfile, self.employee_ids[0])
            self.assertEqual(len(profile.embedding_blob), 2048)
            self.assertEqual(profile.sample_count, 3)
            self.assertIsNone(db.session.scalar(select(Attendance)))

    def test_missing_and_revoked_profile(self):
        self.assertEqual(self.verify().json["error"]["code"], "PROFILE_REQUIRED")
        self.assertEqual(self.enroll().status_code, 201)
        self.assertEqual(self.admin.delete(self.profile_url, headers=self.admin_headers).status_code, 200)
        self.assertEqual(self.verify().status_code, 409)

    def test_employee_cannot_enroll_or_revoke_and_csrf_is_required(self):
        self.assertEqual(self.alice.post(self.profile_url, headers=self.alice_headers).status_code, 403)
        self.assertEqual(self.alice.delete(self.profile_url, headers=self.alice_headers).status_code, 403)
        self.assertEqual(self.admin.post(self.profile_url).status_code, 400)
        self.assertEqual(self.alice.post("/api/attendance/verify-face").status_code, 400)
        self.assertEqual(self.enroll(count=2).json["error"]["code"], "SAMPLE_COUNT")

    def test_invalid_image_and_size_limits(self):
        self.enroll()
        self.assertEqual(self.verify(b"not an image").json["error"]["code"], "INVALID_IMAGE")
        self.assertEqual(self.verify(b"x" * (2 * 1024 * 1024 + 1)).status_code, 413)
        self.assertEqual(self.verify(image_bytes((1500, 1500))).status_code, 413)
        self.assertEqual(self.verify(b"x" * (7 * 1024 * 1024 + 1)).status_code, 413)

    def test_missing_multiple_or_low_confidence_faces(self):
        self.enroll()
        for count, confidence, code in (
            (0, .99, "NO_FACE"), (2, .99, "MULTIPLE_FACES"), (1, .90, "LOW_FACE_CONFIDENCE")
        ):
            self.detector.count, self.detector.confidence = count, confidence
            result = self.verify()
            self.assertEqual(result.status_code, 422)
            self.assertEqual(result.json["error"]["code"], code)

    def test_profile_revoked_during_inference_is_rejected(self):
        self.enroll()
        admin, url, headers = self.admin, self.profile_url, self.admin_headers

        class RevokingModel:
            def verify(self, _image, _reference):
                with ThreadPoolExecutor(1) as pool:
                    response = pool.submit(admin.delete, url, headers=headers).result(timeout=8)
                if response.status_code != 200:
                    raise RuntimeError("test revocation failed")
                return True, 1.0

        self.app.extensions["face_recognition"] = RevokingModel()
        response = self.verify()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json["error"]["code"], "PROFILE_CHANGED")

    def test_rate_limit_with_retry_header(self):
        self.enroll()
        self.app.config["FACE_USER_LIMIT"] = 1
        self.assertEqual(self.verify().status_code, 200)
        response = self.verify()
        self.assertEqual(response.status_code, 429)
        self.assertGreater(int(response.headers["Retry-After"]), 0)

    def test_import_desktop_requires_confirmation_and_explicit_mapping(self):
        project = Path(self.enterContext(TemporaryDirectory()))
        folder = project / "data" / "faces" / "verified"
        folder.mkdir(parents=True)
        samples = [folder / f"{index}.png" for index in range(3)]
        for sample in samples:
            sample.write_bytes(image_bytes())
        command = ["import-desktop-face", "--employee-code", "ALICE",
                   "--directory", "verified", "--admin-username", "admin"]
        with patch.object(self.app, "root_path", str(project / "facetrack")):
            runner = self.app.test_cli_runner()
            self.assertNotEqual(runner.invoke(args=command, input="n\n").exit_code, 0)
            self.assertEqual(self.verify().status_code, 409)
            result = runner.invoke(args=command, input="y\n")
            self.assertEqual(result.exit_code, 0, result.output)
        self.assertTrue(self.verify().json["verified"])
        self.assertTrue(all(sample.read_bytes() == image_bytes() for sample in samples))
