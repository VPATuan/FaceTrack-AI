from argparse import ArgumentParser
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import make_url
from waitress import serve

from . import create_app
from .extensions import db


def main():
    parser = ArgumentParser(description="FaceTrack AI Waitress origin")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--local", action="store_true", help="Loopback HTTP only on port 8081")
    modes.add_argument("--ngrok", action="store_true", help="ngrok HTTPS origin on port 8080")
    args = parser.parse_args()
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    config = {"FACETRACK_ENV": "ngrok" if args.ngrok else "tunnel"}
    if args.local:
        config = {
            "FACETRACK_ENV": "local",
            "DEBUG": False,
            "SESSION_COOKIE_SECURE": False,
            "TRUSTED_HOSTS": ["127.0.0.1", "localhost"],
        }
    app = create_app(config)
    database = make_url(app.config["SQLALCHEMY_DATABASE_URI"])
    if database.get_backend_name() != "sqlite" or not database.database or database.query:
        raise RuntimeError("Waitress requires an existing SQLite file.")
    if not (Path(app.instance_path) / database.database).is_file():
        raise RuntimeError("SQLite file does not exist. Check DATABASE_URL before starting Waitress.")
    with app.app_context(), db.engine.connect() as connection:
        mode = connection.exec_driver_sql("PRAGMA journal_mode=WAL").scalar()
        if mode != "wal":
            raise RuntimeError("Không thể bật WAL cho tệp SQLite cục bộ.")

    limit = app.config["MAX_CONTENT_LENGTH"]
    proxy = {}
    if not args.local:
        proxy = {
            "trusted_proxy": "127.0.0.1",
            "trusted_proxy_count": 1,
            "trusted_proxy_headers": {"x-forwarded-proto"},
        }
        if args.ngrok:
            proxy["trusted_proxy_headers"].add("x-forwarded-for")
    serve(
        app,
        host="127.0.0.1",
        port=8081 if args.local else 8080,
        threads=6,
        connection_limit=64,
        clear_untrusted_proxy_headers=True,
        max_request_body_size=limit,
        inbuf_overflow=limit + 1,
        **proxy,
    )


if __name__ == "__main__":
    main()
