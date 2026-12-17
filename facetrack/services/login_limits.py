import hmac
import time

from flask import current_app
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from ..extensions import db
from ..models import LoginAttempt
from .auth import normalize_username


def reserve_login_attempt(username, address):
    config = current_app.config
    buckets = (
        (f"login:ip:{address}", config["LOGIN_IP_LIMIT"]),
        (f"login:username:{normalize_username(username)}", config["LOGIN_USERNAME_LIMIT"]),
    )
    return reserve_attempts(buckets, config["LOGIN_WINDOW_SECONDS"])


def reserve_attempts(buckets, window):
    now = int(time.time())
    window_end = (now // window + 1) * window
    secret = current_app.secret_key
    if isinstance(secret, str):
        secret = secret.encode()
    insert = sqlite_insert if db.engine.dialect.name == "sqlite" else postgres_insert
    db.session.execute(delete(LoginAttempt).where(LoginAttempt.window_end <= now))
    for bucket, limit in buckets:
        key = hmac.digest(secret, f"{window_end}:{bucket}".encode(), "sha256").hex()
        command = insert(LoginAttempt).values(key=key, window_end=window_end, count=1)
        command = command.on_conflict_do_update(
            index_elements=[LoginAttempt.key],
            set_={"count": LoginAttempt.count + 1},
            where=LoginAttempt.count < limit,
        ).returning(LoginAttempt.key)
        if db.session.scalar(command) is None:
            db.session.rollback()
            return window_end - now
    db.session.commit()
    return None
