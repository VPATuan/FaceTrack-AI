from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

from flask import Flask, Request
from sqlalchemy import event

from .config import settings
from .extensions import csrf, db, login_manager, migrate


class FaceTrackRequest(Request):
    def _get_file_stream(self, total_content_length, content_type, filename=None, content_length=None):
        if self.path.startswith(("/api/attendance/", "/api/admin/employees/", "/api/kiosk/", "/classroom/faces/", "/classroom/station/mark", "/classroom/station/auto-mark")):
            return BytesIO()
        return super()._get_file_stream(total_content_length, content_type, filename, content_length)


def create_app(config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.request_class = FaceTrackRequest
    app.config.from_mapping(settings())
    if config:
        app.config.update(config)
    if not app.config["SECRET_KEY"]:
        raise RuntimeError("Hãy cấu hình SECRET_KEY trước khi khởi động FaceTrack AI.")
    app.extensions["business_timezone"] = ZoneInfo(app.config["BUSINESS_TIMEZONE"])
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)

    if app.config["FACETRACK_ENV"] in {"tunnel", "ngrok"}:
        from .tunnel import configure_tunnel

        configure_tunnel(app)

    db.init_app(app)
    with app.app_context():
        if db.engine.dialect.name == "sqlite":
            event.listen(db.engine, "connect", enable_sqlite_foreign_keys)
    migrate.init_app(app, db, directory=str(Path(app.root_path).parent / "migrations"))
    csrf.init_app(app)
    login_manager.init_app(app)

    from .blueprints import admin, attendance, auth, classroom, dashboard, faces, history, kiosk, management
    from .cli import create_admin
    from .services.face_profiles import configure_recognition, import_desktop_face

    from .services.enrollment import EnrollmentStore
    from .services.station_scans import StationScans

    configure_recognition(app)
    app.extensions["automatic_enrollment"] = EnrollmentStore()
    app.extensions["station_scans"] = StationScans()
    for module in (auth, dashboard, attendance, history, admin, faces, kiosk, classroom, management):
        app.register_blueprint(module.bp)
    app.cli.add_command(create_admin)
    app.cli.add_command(import_desktop_face)
    return app


def enable_sqlite_foreign_keys(connection, _record):
    from .services.accounts import employee_search_key

    connection.create_function("employee_search_key", 1, employee_search_key, deterministic=True)
    cursor = connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()
