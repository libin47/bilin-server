from __future__ import annotations

from flask import after_this_request, current_app
from flask.views import MethodView
from flask_smorest import Blueprint

from app.extensions import db, limiter
from app.models.user import User
from app.schemas.auth import LoginSchema, UserSchema
from app.schemas.common import envelope
from app.services.images import image_url
from app.utils.auth import (
    clear_session_cookie,
    current_user,
    issue_session,
    require_owner,
    set_session_cookie,
    verify_password,
)
from app.utils.errors import ApiError
from app.utils.time import utcnow

blp = Blueprint(
    "admin_auth", __name__, url_prefix="/api/v1/admin/auth", description="管理端认证"
)


@blp.route("/login")
class AdminLogin(MethodView):
    @limiter.limit(
        lambda: current_app.config["ADMIN_LOGIN_RATE_LIMIT"] or "10000 per minute",
        exempt_when=lambda: not current_app.config["ADMIN_LOGIN_RATE_LIMIT"],
    )
    @blp.arguments(LoginSchema)
    @blp.response(200, envelope(UserSchema))
    def post(self, payload):
        """主人账号登录，写入独立的管理端 Cookie。"""
        email = payload["email"].strip().lower()
        user = User.query.filter_by(role="owner", email=email).first()
        if user is None or not verify_password(user.password_hash, payload["password"]):
            raise ApiError(401, "邮箱或密码错误")
        if user.status != "approved":
            raise ApiError(403, "账号状态异常，无法登录")

        user.fail_count = 0
        user.last_login_at = utcnow()
        db.session.commit()

        token = issue_session(user.id, admin=True)

        @after_this_request
        def _set_cookie(response):
            return set_session_cookie(response, token, admin=True)

        return {"code": 0, "message": "ok", "data": user.to_dict(image_url)}


@blp.route("/logout")
class AdminLogout(MethodView):
    @blp.response(200, envelope(name="OkResponse"))
    def post(self):
        """退出管理端登录。"""

        @after_this_request
        def _clear_cookie(response):
            return clear_session_cookie(response, admin=True)

        return {"code": 0, "message": "ok", "data": None}


@blp.route("/me")
class AdminMe(MethodView):
    @blp.response(200, envelope(UserSchema))
    def get(self):
        """获取当前登录的主人信息。"""
        user = require_owner()
        return {"code": 0, "message": "ok", "data": user.to_dict(image_url)}
