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
        "FACE_USER_LIMIT": 10,
        "FACE_IP_LIMIT": 30,
        "LEGACY_EMPLOYEE_MODE": os.getenv("FACETRACK_LEGACY_EMPLOYEE_MODE") == "1",
    }
