"""Opt-in entry point for an HTTPS-only cloud demo using disposable SQLite."""

import fcntl
import os
import re
import signal
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

from flask import abort, request
from flask_migrate import upgrade
from waitress import create_server

from . import create_app
from .docker_local import CHECKPOINT, INSTANCE, install_checkpoint, stop_server
from .extensions import db


HEALTH_HOST = "healthcheck.railway.app"
MODEL_URL = (
    "https://github.com/timesler/facenet-pytorch/releases/download/"
    "v2.2.9/20180402-114759-vggface2.pt"
)
MODEL_SIZE = 111_898_327


def create_demo_app():
    host = os.environ.get("FACETRACK_CLOUD_HOST", "")
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.up\.railway\.app", host):
        raise RuntimeError("Set FACETRACK_CLOUD_HOST to the exact Railway public domain.")
    secret = os.environ.get("SECRET_KEY", "")
    if len(secret) < 32:
        raise RuntimeError("Set a dedicated demo SECRET_KEY of at least 32 characters.")
    app = create_app({
        "FACETRACK_ENV": "production",
        "SECRET_KEY": secret,
        "SESSION_COOKIE_SECURE": True,
        "TRUSTED_HOSTS": [host, HEALTH_HOST],
        "SQLALCHEMY_DATABASE_URI": "sqlite:////app/instance/cloud-demo.sqlite3",
        "FACE_CHECKPOINT": CHECKPOINT,
        "DEBUG": False,
    })

    @app.before_request
    def restrict_health_host():
        if request.host.split(":", 1)[0].lower() == HEALTH_HOST and request.path != "/healthz":
            abort(404)

    @app.get("/healthz")
    def health():
        with db.engine.connect() as conn:
            conn.exec_driver_sql("SELECT 1 FROM alembic_version").one()
        return {"status": "ok"}

    @app.get("/readyz/ai")
    def ai_ready():
        if app.extensions["face_recognition"]._models is None:
            return {"status": "pending"}, 503
        return {"status": "ready"}

    return app


def prepare_checkpoint():
    if CHECKPOINT.is_file():
        return
    with NamedTemporaryFile(dir=CHECKPOINT.parent) as staged, urlopen(MODEL_URL, timeout=30) as source:
        remaining = MODEL_SIZE
        while remaining:
            chunk = source.read(min(remaining, 1024 * 1024))
            if not chunk:
                raise RuntimeError("Demo checkpoint download was truncated.")
            staged.write(chunk)
            remaining -= len(chunk)
        if source.read(1):
            raise RuntimeError("Demo checkpoint exceeded the expected size.")
        staged.flush()
        install_checkpoint(staged.name)


def main():
    port = int(os.environ.get("PORT", "8080"))
    if not 1 <= port <= 65535:
        raise RuntimeError("PORT must be between 1 and 65535.")
    app = create_demo_app()
    with (INSTANCE / "cloud-demo.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with app.app_context():
            upgrade()
            with db.engine.connect() as conn:
                if conn.exec_driver_sql("PRAGMA journal_mode=WAL").scalar() != "wal":
                    raise RuntimeError("Could not enable SQLite WAL for the demo.")
        prepare_checkpoint()
        recognition = app.extensions["face_recognition"]
        recognition._models = recognition._load_models()
        print("Cloud demo model ready on CPU.")
        limit = app.config["MAX_CONTENT_LENGTH"]
        server = create_server(
            app, host="0.0.0.0", port=port, threads=6, connection_limit=64,
            url_scheme="https", clear_untrusted_proxy_headers=True,
            max_request_body_size=limit, inbuf_overflow=limit + 1,
        )
        signal.signal(signal.SIGTERM, stop_server)
        try:
            server.run()
        finally:
            server.close()


if __name__ == "__main__":
    main()
