from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from flask import current_app, request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.extensions import db
from app.models.user import User
from app.utils.errors import ApiError

_hasher = PasswordHasher()


def hash_password(raw: str) -> str:
    return _hasher.hash(raw)


def verify_password(password_hash: str, raw: str) -> bool:
    try:
        return _hasher.verify(password_hash, raw)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def _serializer(admin: bool) -> URLSafeTimedSerializer:
    key = (
        current_app.config["ADMIN_SECRET_KEY"]
        if admin
        else current_app.config["SECRET_KEY"]
    )
    salt = "bilin-admin-session" if admin else "bilin-front-session"
    return URLSafeTimedSerializer(key, salt=salt)


def issue_session(user_id: int, admin: bool = False) -> str:
    return _serializer(admin).dumps({"uid": user_id})


def _read_session(admin: bool) -> int | None:
    name = (
        current_app.config["ADMIN_COOKIE_NAME"]
        if admin
        else current_app.config["FRONT_COOKIE_NAME"]
    )
    token = request.cookies.get(name)
    if not token:
        return None
    max_age = (
        current_app.config["ADMIN_SESSION_MAX_AGE"]
        if admin
        else current_app.config["FRONT_SESSION_MAX_AGE"]
    )
    try:
        payload = _serializer(admin).loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None
    uid = payload.get("uid")
    return uid if isinstance(uid, int) else None


def current_user(admin: bool = False) -> User | None:
    uid = _read_session(admin)
    if uid is None:
        return None
    return db.session.get(User, uid)


def viewer() -> User | None:
    """公开接口的当前访问者：优先前端会话，其次管理端会话。"""
    return current_user() or current_user(admin=True)


def set_session_cookie(response, token: str, admin: bool = False):
    name = (
        current_app.config["ADMIN_COOKIE_NAME"]
        if admin
        else current_app.config["FRONT_COOKIE_NAME"]
    )
    max_age = (
        current_app.config["ADMIN_SESSION_MAX_AGE"]
        if admin
        else current_app.config["FRONT_SESSION_MAX_AGE"]
    )
    response.set_cookie(
        name,
        token,
        max_age=max_age,
        httponly=True,
        samesite="Lax",
        secure=current_app.config["COOKIE_SECURE"],
        path="/",
    )
    return response


def clear_session_cookie(response, admin: bool = False):
    name = (
        current_app.config["ADMIN_COOKIE_NAME"]
        if admin
        else current_app.config["FRONT_COOKIE_NAME"]
    )
    response.delete_cookie(name, path="/")
    return response


def require_owner() -> User:
    user = current_user(admin=True)
    if user is None:
        front = current_user()
        if front is not None and front.role != "owner":
            raise ApiError(403, "仅主人可访问管理端")
        raise ApiError(401, "请先登录管理端")
    if user.role != "owner":
        raise ApiError(403, "仅主人可访问管理端")
    return user
