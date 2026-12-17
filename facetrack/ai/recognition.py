from io import BytesIO
from threading import Lock
from time import perf_counter

import numpy as np
from PIL import Image

MAX_IMAGE_BYTES = 2 * 1024 * 1024
MAX_IMAGE_PIXELS = 2_000_000
MODEL_ID = "inception-resnet-v1/vggface2"
PIPELINE_VERSION = "mtcnn-bgr-v1"
SIMILARITY_THRESHOLD = 0.60  # FaceRecognizer.recognize
ENROLLMENT_SAMPLES = 3
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class FaceError(Exception):
    def __init__(self, code, message, status=422):
        super().__init__(message)
        self.code = code
        self.status = status


def has_exif(payload):
    if payload.startswith(b"\xff\xd8"):
        return b"Exif\x00\x00" in payload
    if not payload.startswith(PNG_SIGNATURE):
        return False
    offset = len(PNG_SIGNATURE)
    while offset + 12 <= len(payload):
        size = int.from_bytes(payload[offset:offset + 4], "big")
        chunk = payload[offset + 4:offset + 8]
        if chunk == b"eXIf":
            return True
        if chunk in (b"tEXt", b"zTXt", b"iTXt"):
            keyword = payload[offset + 8:offset + 8 + min(size, 80)].split(b"\0", 1)[0]
            if keyword == b"Raw profile type exif":
                return True
        if chunk == b"IEND":
            break
        offset += size + 12
    return False


def decode_image(stream):
    payload = stream.read(MAX_IMAGE_BYTES + 1)
    if len(payload) > MAX_IMAGE_BYTES:
        raise FaceError("IMAGE_TOO_LARGE", "Ảnh vượt quá 2 MiB.", 413)
    if has_exif(payload):
        raise FaceError("IMAGE_METADATA_UNSUPPORTED", "Hãy chụp ảnh trực tiếp từ camera hoặc bỏ metadata EXIF.")
    try:
        with Image.open(BytesIO(payload), formats=("JPEG", "PNG")) as image:
            width, height = image.size
            if width * height > MAX_IMAGE_PIXELS:
                raise FaceError("IMAGE_TOO_LARGE", "Ảnh vượt quá 2 megapixel.", 413)
            if getattr(image, "is_animated", False):
                raise FaceError("INVALID_IMAGE", "Ảnh phải là một khung hình tĩnh.")
            rgb = np.asarray(image.convert("RGB"))
            return rgb[:, :, ::-1].copy()
    except Image.DecompressionBombError as error:
        raise FaceError("IMAGE_TOO_LARGE", "Ảnh vượt quá 2 megapixel.", 413) from error
    except (OSError, ValueError, SyntaxError) as error:
        raise FaceError("INVALID_IMAGE", "Ảnh JPEG hoặc PNG không hợp lệ.") from error


def unit_vector(embedding):
    vector = np.asarray(embedding, dtype=np.float32)
    if vector.shape != (512,) or not np.isfinite(vector).all():
        raise FaceError("INVALID_EMBEDDING", "Không thể tạo mẫu khuôn mặt hợp lệ.")
    norm = np.linalg.norm(vector)
    if not np.isfinite(norm) or norm <= 0:
        raise FaceError("INVALID_EMBEDDING", "Không thể tạo mẫu khuôn mặt hợp lệ.")
    return vector / norm


class FaceRecognitionService:
    def __init__(self, load_models):
        self._load_models = load_models
        self._models = None
        self._inference = Lock()

    def _embeddings(self, images, *, already_cropped=False):
        if not self._inference.acquire(blocking=False):
            raise FaceError("AI_BUSY", "Đang xử lý yêu cầu khác. Hãy thử lại.", 503)
        try:
            if self._models is None:
                self._models = self._load_models()
            detector, recognizer = self._models
            result = []
            for image in images:
                crop = image if already_cropped else self._crop(detector, image)
                if min(crop.shape[:2]) < 40:
                    raise FaceError("FACE_TOO_SMALL", "Khuôn mặt quá nhỏ. Hãy lại gần camera.")
                result.append(unit_vector(recognizer.get_embedding(crop)))
            return result
        finally:
            self._inference.release()

    @staticmethod
    def _crop(detector, image):
        faces = detector.detect(image)
        if not faces:
            raise FaceError("NO_FACE", "Không phát hiện khuôn mặt.")
        if len(faces) != 1:
            raise FaceError("MULTIPLE_FACES", "Chỉ đứng một người trước camera.")
        face = faces[0]
        if not face["confidence"] > 0.90:
            raise FaceError("LOW_FACE_CONFIDENCE", "Không thấy rõ khuôn mặt. Hãy nhìn thẳng và điều chỉnh ánh sáng.")
        x1, y1, x2, y2 = face["box"]
        height, width = image.shape[:2]
        x1, x2 = max(0, min(x1, width)), max(0, min(x2, width))
        y1, y2 = max(0, min(y1, height)), max(0, min(y2, height))
        return image[y1:y2, x1:x2]

    def enroll(self, streams, *, already_cropped=False):
        embeddings = self._embeddings((decode_image(stream) for stream in streams),
                                      already_cropped=already_cropped)
        return unit_vector(np.mean(embeddings, axis=0)).astype("<f4").tobytes()

    def automatic_sample(self, stream):
        from .enrollment import frame_fingerprint, validate_frame

        image = decode_image(stream)
        if not self._inference.acquire(blocking=False):
            raise FaceError("AI_BUSY", "Đang xử lý yêu cầu khác. Hãy thử lại.", 503)
        try:
            if self._models is None:
                self._models = self._load_models()
            detector, recognizer = self._models
            crop = validate_frame(image, detector.detect(image, with_landmarks=True))
            return unit_vector(recognizer.get_embedding(crop)), frame_fingerprint(image)
        finally:
            self._inference.release()

    def automatic_samples(self, streams, seen=()):
        from .enrollment import duplicate_frame, frame_fingerprint, validate_frame

        if not self._inference.acquire(blocking=False):
            raise FaceError("AI_BUSY", "Đang xử lý yêu cầu khác. Hãy thử lại.", 503)
        try:
            loaded = perf_counter()
            if self._models is None:
                self._models = self._load_models()
            model_ms = (perf_counter() - loaded) * 1000
            detector, recognizer = self._models
            validation = perf_counter()
            outcomes, crops, positions = [], [], []
            fingerprints = set(seen)
            for stream in streams:
                try:
                    image = decode_image(stream)
                    fingerprint = frame_fingerprint(image)
                    if fingerprint in fingerprints:
                        raise duplicate_frame()
                    crop = validate_frame(image, detector.detect(image, with_landmarks=True))
                except FaceError as error:
                    outcomes.append(error)
                else:
                    fingerprints.add(fingerprint)
                    positions.append((len(outcomes), fingerprint))
                    crops.append(crop)
                    outcomes.append(None)
            validation_ms = (perf_counter() - validation) * 1000
            embedding = perf_counter()
            if crops:
                vectors = recognizer.get_embeddings(crops)
                for (index, fingerprint), vector in zip(positions, vectors, strict=True):
                    outcomes[index] = (unit_vector(vector), fingerprint)
            return outcomes, {"model_ms": model_ms, "validation_ms": validation_ms,
                              "embedding_ms": (perf_counter() - embedding) * 1000}
        finally:
            self._inference.release()

    def verify(self, stream, reference):
        if len(reference) != 512 * 4:
            raise FaceError("PROFILE_INVALID", "Mẫu khuôn mặt không hợp lệ. Hãy đăng ký lại.", 409)
        try:
            known = unit_vector(np.frombuffer(reference, dtype="<f4"))
        except FaceError as error:
            raise FaceError("PROFILE_INVALID", "Mẫu khuôn mặt không hợp lệ. Hãy đăng ký lại.", 409) from error
        query, = self._embeddings((decode_image(stream),))
        similarity = float(np.clip(np.dot(query, known), -1, 1))
        return similarity >= SIMILARITY_THRESHOLD, similarity

    def identify(self, stream, references, *, quality=False):
        if quality:
            query, _ = self.automatic_sample(stream)
        else:
            query, = self._embeddings((decode_image(stream),))
        matches = []
        for employee_id, reference in references:
            try:
                known = unit_vector(np.frombuffer(reference, dtype="<f4"))
            except (FaceError, ValueError) as error:
                raise FaceError("PROFILE_INVALID", "Có mẫu không hợp lệ. Hãy báo quản trị viên.", 409) from error
            similarity = float(np.clip(np.dot(query, known), -1, 1))
            if similarity >= SIMILARITY_THRESHOLD:
                matches.append((employee_id, similarity))
        if len(matches) > 1:
            raise FaceError("AMBIGUOUS_FACE", "Có nhiều kết quả phù hợp. Hãy báo quản trị viên.")
        if not matches:
            raise FaceError("UNKNOWN_FACE", "Không nhận diện được nhân viên đã đăng ký.")
        return matches[0]
