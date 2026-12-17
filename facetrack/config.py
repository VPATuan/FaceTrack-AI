import os


def database_url():
    url = os.getenv("DATABASE_URL", "").strip()
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url or "sqlite:///facetrack.sqlite3"


def settings():
    return {
        "SECRET_KEY": os.getenv("SECRET_KEY"),
        "FACETRACK_ENV": os.getenv("FACETRACK_ENV", "development"),
        "TUNNEL_HOST": os.getenv("FACETRACK_TUNNEL_HOST", "").strip().lower(),
        "SQLALCHEMY_DATABASE_URI": database_url(),
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "SESSION_COOKIE_SECURE": os.getenv("FACETRACK_ENV") == "production",
        "LOGIN_WINDOW_SECONDS": 300,
        "LOGIN_USERNAME_LIMIT": 5,
        "LOGIN_IP_LIMIT": 30,
        "MAX_CONTENT_LENGTH": 7 * 1024 * 1024,
        "BUSINESS_TIMEZONE": "Asia/Ho_Chi_Minh",
        "FACE_CHECKPOINT": os.getenv("FACE_CHECKPOINT"),
        "AUTO_ENROLL_INTERVAL_MS": max(250, min(1000, int(os.getenv("AUTO_ENROLL_INTERVAL_MS", "250")))),
        "STATION_PREVIEW_FPS": max(1, min(30, int(os.getenv("STATION_PREVIEW_FPS", "30")))),
        "STATION_INTERVAL_MS": max(334, min(5000, int(os.getenv("STATION_INTERVAL_MS", "400")))),
        "STATION_FRAME_WIDTH": max(320, min(1280, int(os.getenv("STATION_FRAME_WIDTH", "640")))),
        "STATION_FRAME_HEIGHT": max(240, min(960, int(os.getenv("STATION_FRAME_HEIGHT", "480")))),
        "STATION_CONFIRM_FRAMES": max(3, min(8, int(os.getenv("STATION_CONFIRM_FRAMES", "3")))),
        "STATION_COOLDOWN_MS": max(1000, min(10000, int(os.getenv("STATION_COOLDOWN_MS", "3000")))),
        "FACE_USER_LIMIT": 10,
        "FACE_IP_LIMIT": 30,
        "LEGACY_EMPLOYEE_MODE": os.getenv("FACETRACK_LEGACY_EMPLOYEE_MODE") == "1",
    }
