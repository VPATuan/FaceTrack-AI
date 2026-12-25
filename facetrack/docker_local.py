"""Docker Local entry point and maintenance commands."""

import argparse
import fcntl
from hashlib import file_digest
from pathlib import Path
import secrets
import shutil
import signal
from tempfile import NamedTemporaryFile
from time import perf_counter

from flask_migrate import upgrade
from waitress import create_server

from . import create_app
from .ai.desktop_adapter import VGGFACE2_SHA256
from .extensions import db
from .models import User


INSTANCE = Path("/app/instance")
SECRET = INSTANCE / "docker-secret"
CHECKPOINT = Path("/models/20180402-114759-vggface2.pt")


def create_docker_app():
    return create_app({
        "SECRET_KEY": SECRET.read_text(encoding="ascii").strip(),
        "SQLALCHEMY_DATABASE_URI": "sqlite:////app/instance/facetrack.sqlite3",
        "FACE_CHECKPOINT": CHECKPOINT,
        "FACETRACK_ENV": "local",
        "DEBUG": False,
        "SESSION_COOKIE_SECURE": False,
        "TRUSTED_HOSTS": ["127.0.0.1", "localhost"],
    })


def install_checkpoint(source):
    if CHECKPOINT.is_file():
        with CHECKPOINT.open("rb") as cached:
            if file_digest(cached, "sha256").hexdigest() == VGGFACE2_SHA256:
                print("Verified model cache already exists.")
                return
    with NamedTemporaryFile(dir=CHECKPOINT.parent, delete=False) as output:
        staged = Path(output.name)
        try:
            with Path(source).open("rb") as checkpoint:
                if file_digest(checkpoint, "sha256").hexdigest() != VGGFACE2_SHA256:
                    raise SystemExit("Checkpoint SHA-256 mismatch. Supply the verified VGGFace2 weights.")
                checkpoint.seek(0)
                shutil.copyfileobj(checkpoint, output)
            output.close()
            staged.replace(CHECKPOINT)
        finally:
            staged.unlink(missing_ok=True)
    print("Verified VGGFace2 checkpoint installed.")


def stop_server(*_):
    raise KeyboardInterrupt


def serve():
    with (INSTANCE / "docker.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("Another FaceTrack server is using this Docker database volume.") from None
        if not SECRET.exists():
            with NamedTemporaryFile(dir=INSTANCE, mode="w", encoding="ascii", delete=False) as output:
                output.write(secrets.token_hex(32))
                staged = Path(output.name)
            staged.replace(SECRET)
        app = create_docker_app()
        with app.app_context():
            upgrade()
            with db.engine.connect() as conn:
                if conn.exec_driver_sql("PRAGMA journal_mode=WAL").scalar() != "wal":
                    raise RuntimeError("Could not enable SQLite WAL.")

        recognition = app.extensions["face_recognition"]
        if CHECKPOINT.is_file():
            started = perf_counter()
            recognition._models = recognition._load_models()
            print(f"FaceTrack AI ready on CPU in {perf_counter() - started:.3f} s.")
        else:
            print("AI pending. Import the verified checkpoint and restart FaceTrack.")

        @app.get("/healthz")
        def health():
            with db.engine.connect() as conn:
                conn.exec_driver_sql("SELECT 1")
            return {"status": "ok"}

        @app.get("/readyz/ai")
        def ai_ready():
            if recognition._models is None:
                return {"status": "pending"}, 503
            return {"status": "ready"}

        limit = app.config["MAX_CONTENT_LENGTH"]
        server = create_server(
            app, host="0.0.0.0", port=8080, threads=6, connection_limit=64,
            clear_untrusted_proxy_headers=True, max_request_body_size=limit,
            inbuf_overflow=limit + 1,
        )
        signal.signal(signal.SIGTERM, stop_server)
        try:
            server.run()
        finally:
            server.close()


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("has-owner")
    commands.add_parser("has-model")
    commands.add_parser("import-model").add_argument("source")
    options = parser.parse_args()
    if options.command == "import-model":
        install_checkpoint(options.source)
    elif options.command == "has-model":
        raise SystemExit(0 if CHECKPOINT.is_file() else 1)
    elif options.command == "has-owner":
        with create_docker_app().app_context():
            owner = db.session.scalar(db.select(User.id).where(User.is_super_admin.is_(True)))
        raise SystemExit(0 if owner is not None else 1)
    else:
        serve()


if __name__ == "__main__":
    main()
