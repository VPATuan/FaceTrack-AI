from hashlib import sha256
from struct import pack

import numpy as np

from .recognition import FaceError, unit_vector


# Tunable heuristics for the automatic flow only.
IDENTITY_MIN = 0.60


def validate_frame(image, faces):
    import cv2

    if len(faces) != 1:
        raise FaceError("NO_FACE" if not faces else "MULTIPLE_FACES",
                        "Đặt đúng một khuôn mặt trong khung.")
    face = faces[0]
    if face["confidence"] <= 0.90:
        raise FaceError("LOW_FACE_CONFIDENCE", "Hãy nhìn thẳng và bỏ vật che khuôn mặt.")
    height, width = image.shape[:2]
    x1, y1, x2, y2 = face["box"]
    if min(x2 - x1, y2 - y1) < max(64, min(height, width) * 0.25):
        raise FaceError("FACE_TOO_SMALL", "Hãy di chuyển gần camera hơn.")
    if not (width * 0.15 <= x1 < x2 <= width * 0.85 and height * 0.06 <= y1 < y2 <= height * 0.94):
        raise FaceError("FACE_OUTSIDE_GUIDE", "Hãy đưa khuôn mặt vào giữa khung hướng dẫn.")

    points = np.asarray(face.get("landmarks"), dtype=float)
    if (points.shape != (5, 2) or not np.isfinite(points).all()
        or not ((points[:, 0] >= x1) & (points[:, 0] <= x2)
                & (points[:, 1] >= y1) & (points[:, 1] <= y2)).all()):
        raise FaceError("LANDMARKS_INVALID", "Hãy để lộ mắt, mũi và miệng.")
    left, right, nose, mouth_left, mouth_right = points
    axis = right - left
    distance = np.linalg.norm(axis)
    if distance < (x2 - x1) * 0.22:
        raise FaceError("FACE_POSE", "Hãy nhìn thẳng hoặc chỉ nghiêng nhẹ.")
    axis /= distance
    down = np.array([-axis[1], axis[0]])
    midpoint = (left + right) / 2
    mouth = (mouth_left + mouth_right) / 2
    if (axis[0] < 0.94 or abs((nose - midpoint) @ axis) > 0.27 * distance
        or not 0.18 * distance <= (nose - midpoint) @ down <= 1.0 * distance
        or not 0.15 * distance <= (mouth - nose) @ down <= 0.9 * distance):
        raise FaceError("FACE_POSE", "Hãy nhìn thẳng hoặc chỉ nghiêng nhẹ.")

    crop = image[y1:y2, x1:x2]
    gray = cv2.resize(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), (96, 96), interpolation=cv2.INTER_AREA)
    if not 55 <= gray.mean() <= 205 or ((gray < 15) | (gray > 245)).mean() > 0.40:
        raise FaceError("FACE_LIGHTING", "Hãy điều chỉnh ánh sáng để mặt hiện rõ.")
    if cv2.Laplacian(gray, cv2.CV_32F).var() < 50:
        raise FaceError("FACE_BLUR", "Ảnh bị mờ. Hãy giữ yên và lấy nét camera.")
    return crop


def frame_fingerprint(image):
    """Compare exact decoded pixels and dimensions, including the full frame."""
    digest = sha256(pack(">II", *image.shape[:2]))
    digest.update(np.ascontiguousarray(image))
    return digest.digest()


def duplicate_frame():
    return FaceError("DUPLICATE_FRAME", "Camera gửi lại cùng một khung hình. Hãy kiểm tra luồng camera.")


def check_consistency(embedding, fingerprint, samples, fingerprints):
    if fingerprint in fingerprints:
        raise duplicate_frame()
    if any(float(vector @ embedding) < IDENTITY_MIN for vector in samples):
        raise FaceError("FACE_CHANGED", "Khuôn mặt không nhất quán. Hãy hủy và bắt đầu lại với một sinh viên.")


def reference(samples):
    return unit_vector(np.mean(samples, axis=0)).astype("<f4").tobytes()
