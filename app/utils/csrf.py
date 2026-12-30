from __future__ import annotations

from flask import current_app, request

from app.utils.errors import ApiError

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def register_csrf(app) -> None:
    @app.before_request
    def _verify_origin():
        if request.method in SAFE_METHODS:
            return None
        source = request.headers.get("Origin") or request.headers.get("Referer")
        if not source:
            # 非浏览器请求（curl / 服务端调用）不校验来源
            return None
        allowed = set(app.config["CORS_ORIGINS"]) | {
            app.config["FRONTEND_ORIGIN"],
            app.config["ADMIN_ORIGIN"],
        }
        for origin in allowed:
            origin = origin.rstrip("/")
            if source == origin or source.startswith(origin + "/"):
                return None
        raise ApiError(403, "非法的请求来源")
