from pathlib import Path
from uuid import uuid4

import click
from flask import abort, current_app
from flask.cli import with_appcontext
from sqlalchemy import select

from ..extensions import db
from ..models import Employee, FaceProfile, User, utc_now
from .accounts import audit, target_employee
from .auth import lock_users


def recognition_service():
    return current_app.extensions["face_recognition"]


def configure_recognition(app):
    from ..ai.desktop_adapter import load_desktop_models
    from ..ai.recognition import FaceRecognitionService

    checkpoint = app.config["FACE_CHECKPOINT"] or Path(app.instance_path).joinpath(
        "torch", "checkpoints", "20180402-114759-vggface2.pt"
    )
    app.extensions["face_recognition"] = FaceRecognitionService(lambda: load_desktop_models(checkpoint))


def employee_for_user(user_id):
    employee = db.session.scalar(select(Employee).where(Employee.user_id == user_id))
    if employee is None:
        abort(404)
    return employee


def save_profile(employee, admin_id, embedding, sample_count, *, kiosk_consent=False):
    from ..ai.recognition import MODEL_ID, PIPELINE_VERSION

    profile = db.session.get(FaceProfile, employee.id)
    if profile is None:
        profile = FaceProfile(employee_id=employee.id)
        db.session.add(profile)
    profile.revision_id = uuid4()
    profile.embedding_blob = embedding
    profile.model_id = MODEL_ID
    profile.pipeline_version = PIPELINE_VERSION
    profile.sample_count = sample_count
    profile.enrolled_at_utc = utc_now()
    profile.enrolled_by_user_id = admin_id
    profile.kiosk_consent_at_utc = profile.enrolled_at_utc if kiosk_consent else None
    audit(admin_id, employee.user_id or employee.id, "face_profile_saved",
          target_type="user" if employee.user_id is not None else "employee")
    return profile


@click.command("import-desktop-face")
@click.option("--employee-code", required=True)
@click.option("--directory", required=True, help="Exact folder name directly under data/faces.")
@click.option("--admin-username", required=True)
@with_appcontext
def import_desktop_face(employee_code, directory, admin_username):
    """Import a manually verified mapping from a desktop face folder."""
    from ..ai.recognition import ENROLLMENT_SAMPLES, FaceError

    root = Path(current_app.root_path).parent / "data" / "faces"
    root = root.resolve()
    folder = (root / directory).resolve()
    if folder.parent != root or folder.name != directory or not folder.is_dir():
        raise click.ClickException("Chỉ chấp nhận một thư mục mẫu trực tiếp dưới data/faces.")
    admin = db.session.scalar(select(User).filter_by(username_normalized=admin_username.strip().casefold(),
                                                       role="admin", is_active=True))
    employee = db.session.scalar(select(Employee).filter_by(employee_code=employee_code))
    if admin is None or employee is None:
        raise click.ClickException("Không tìm thấy Admin hoạt động hoặc mã nhân viên.")
    admin_id, user_id = admin.id, employee.user_id
    files = sorted(
        path for path in folder.iterdir()
        if path.suffix.lower() in {".jpg", ".jpeg", ".png"} and path.is_file()
        and path.resolve().parent == folder
    )
    if not ENROLLMENT_SAMPLES <= len(files) <= 100:
        raise click.ClickException("Cần từ 3 đến 100 ảnh khuôn mặt đã cắt.")
    click.confirm("Xác nhận đã kiểm tra tất cả ảnh là của đúng nhân viên và được phép sử dụng?", abort=True)
    db.session.rollback()
    try:
        from contextlib import ExitStack

        with ExitStack() as stack:
            streams = (stack.enter_context(path.open("rb")) for path in files)
            vector = recognition_service().enroll(streams, already_cropped=True)
    except (FaceError, OSError) as error:
        raise click.ClickException(str(error)) from error

    users = lock_users(admin_id, user_id)
    actor = users.get(admin_id)
    if not actor or not actor.is_active or actor.role != "admin":
        raise click.ClickException("Admin không còn hoạt động.")
    employee = target_employee(users.get(user_id))
    if employee.employee_code != employee_code:
        raise click.ClickException("Ánh xạ nhân viên đã thay đổi.")
    save_profile(employee, admin_id, vector, len(files))
    db.session.commit()
    click.echo(f"Đã tạo mẫu khuôn mặt từ {len(files)} ảnh. Thư mục desktop giữ nguyên.")
