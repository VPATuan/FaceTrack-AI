import click
from flask.cli import with_appcontext
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash

from .extensions import db
from .models import Organization, User
from .services.auth import lock_users, normalize_username, valid_password, valid_username


@click.command("create-admin")
@click.option("--username", prompt=True)
@click.option("--organization-id", type=click.IntRange(1), default=1, show_default=True)
@click.option("--owner", is_flag=True, help="Initialize the sole Super Admin on a new server.")
@with_appcontext
def create_admin(username, organization_id, owner):
    """Create a local administrator using a hidden password prompt."""
    username = normalize_username(username)
    if not valid_username(username):
        raise click.ClickException("Tên đăng nhập cần 3–80 ký tự, chỉ gồm chữ, số, dấu chấm, gạch dưới hoặc gạch ngang.")

    password = click.prompt("Mật khẩu", hide_input=True, confirmation_prompt=True)
    if not valid_password(password):
        raise click.ClickException("Mật khẩu cần từ 12 đến 128 ký tự.")

    lock_users()
    if db.session.get(Organization, organization_id) is None:
        raise click.ClickException("Đơn vị không tồn tại. Hãy chạy migration trước.")
    if owner and db.session.scalar(db.select(User.id).where(User.is_super_admin.is_(True))) is not None:
        raise click.ClickException("Hệ thống đã có Super Admin.")
    db.session.add(User(
        username_normalized=username, password_hash=generate_password_hash(password), role="admin",
        display_name=username, organization_id=organization_id, is_super_admin=owner,
    ))
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise click.ClickException("Không thể tạo tài khoản. Kiểm tra tên đăng nhập đã tồn tại.") from error
    click.echo("Đã tạo tài khoản Admin.")
