import hashlib
import secrets
from datetime import timedelta

from flask import current_app
from sqlalchemy import select, text
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db
from ..models import LoginSession, User, utc_now


# Equalize password-verification work for unknown users.
DUMMY_HASH = generate_password_hash(secrets.token_urlsafe(32))


def normalize_username(username):
    return username.strip().casefold()


def token_digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def lock_users(*user_ids):
    db.session.rollback()
    if db.engine.dialect.name == "sqlite":
        db.session.execute(text("BEGIN IMMEDIATE"))
    return {
        user.id: user for user in db.session.scalars(
            select(User).where(User.id.in_(user_ids)).order_by(User.id).with_for_update()
        )
    }


def valid_username(username):
    return 3 <= len(username) <= 80 and all(c.isalnum() or c in "._-" for c in username)


def valid_password(password):
    return 12 <= len(password) <= 128


def authenticate(username, password):
    user = db.session.scalar(select(User).filter_by(username_normalized=normalize_username(username)))
    password_hash = user.password_hash if user else DUMMY_HASH
    if not check_password_hash(password_hash, password) or not user or not can_sign_in(user):
        return None

    user_id = user.id
    user = lock_users(user_id).get(user_id)
    if not user or not can_sign_in(user) or user.password_hash != password_hash:
        return None

    token = secrets.token_urlsafe(32)
    now = utc_now()
    active = db.session.get(LoginSession, user_id)
    if active is None:
        active = LoginSession(user_id=user_id)
        db.session.add(active)
    active.token_digest = token_digest(token)
    active.created_at_utc = now
    active.expires_at_utc = now + timedelta(hours=8)
    active.classroom_day = None
    active.organization_id = user.organization_id
    user.last_login_utc = now
    user.login_generation += 1
    generation = user.login_generation
    db.session.commit()
    return user, token, generation


def can_sign_in(user):
    return user.is_active and (
        (user.role == "admin" and user.organization_id is not None) or current_app.config["LEGACY_EMPLOYEE_MODE"]
    )


def session_matches(active, token):
    return bool(
        active and token and active.expires_at_utc > utc_now()
        and secrets.compare_digest(active.token_digest, token_digest(token))
    )


def revoke_session(user_id, token):
    lock_users(user_id)
    active = db.session.get(LoginSession, user_id)
    if session_matches(active, token):
        db.session.delete(active)
    db.session.commit()


def change_password(user_id, token, current_password, new_password):
    user = db.session.get(User, user_id)
    password_hash = user.password_hash
    if not check_password_hash(password_hash, current_password):
        return False
    new_hash = generate_password_hash(new_password)
    user = lock_users(user_id).get(user_id)
    active = db.session.get(LoginSession, user_id)
    if not user or not user.is_active or user.password_hash != password_hash or not session_matches(active, token):
        db.session.rollback()
        return False
    if active.classroom_day is not None:
        db.session.rollback()
        return False
    user.password_hash = new_hash
    user.must_change_password = False
    db.session.delete(active)
    db.session.commit()
    return True
