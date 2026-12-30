from __future__ import annotations

import time

from flask import current_app, request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(
        current_app.config["SECRET_KEY"], salt="bilin-content-unlock"
    )


def read_grants() -> dict:
    """读取解锁 Cookie 中的授权表：{"volume:1": 过期时间戳}。"""
    token = request.cookies.get(current_app.config["UNLOCK_COOKIE_NAME"])
    if not token:
        return {}
    try:
        payload = _serializer().loads(
            token, max_age=current_app.config["UNLOCK_MAX_AGE"]
        )
    except (BadSignature, SignatureExpired):
        return {}
    grants = payload.get("grants")
    return grants if isinstance(grants, dict) else {}


def has_grant(content_type: str, content_id: int) -> bool:
    expiry = read_grants().get(f"{content_type}:{content_id}")
    return bool(expiry) and int(expiry) > int(time.time())


def build_unlock_token(content_type: str, content_id: int) -> str:
    grants = {
        key: value
        for key, value in read_grants().items()
        if int(value) > int(time.time())
    }
    grants[f"{content_type}:{content_id}"] = int(time.time()) + current_app.config[
        "UNLOCK_MAX_AGE"
    ]
    return _serializer().dumps({"grants": grants})


def set_unlock_cookie(response, token: str):
    response.set_cookie(
        current_app.config["UNLOCK_COOKIE_NAME"],
        token,
        max_age=current_app.config["UNLOCK_MAX_AGE"],
        httponly=True,
        samesite="Lax",
        secure=current_app.config["COOKIE_SECURE"],
        path="/",
    )
    return response
