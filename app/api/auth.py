from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from flask import after_this_request, current_app
from flask.views import MethodView
from flask_smorest import Blueprint

from app.extensions import db, limiter
from app.models.account import EmailCode, PasswordReset
from app.models.image import Image, ImageRef
from app.models.user import User
from app.schemas.auth import (
    EmailCodeResultSchema,
    EmailCodeSchema,
    LoginSchema,
    OkResultSchema,
    PasswordChangeSchema,
    PasswordResetConfirmSchema,
    PasswordResetRequestSchema,
    PasswordResetRequestResultSchema,
    ProfileUpdateSchema,
    RegisterSchema,
    UserSchema,
)
from app.schemas.common import envelope
from app.services.gallery import archive_avatar
from app.services.images import image_url, resolve_image_hash
from app.services.mail import send_code_email, send_reset_email
from app.utils.auth import (
    clear_session_cookie,
    current_user,
    hash_password,
    issue_session,
    set_session_cookie,
    verify_password,
)
from app.utils.errors import ApiError
from app.utils.time import utcnow

blp = Blueprint("auth", __name__, url_prefix="/api/v1/auth", description="账号认证")


def _hash_code(email: str, code: str) -> str:
    return hashlib.sha256(f"{email}:{code}".encode("utf-8")).hexdigest()


def _issue_code(email: str, purpose: str) -> str:
    code = f"{secrets.randbelow(10**6):06d}"
    now = utcnow()

    EmailCode.query.filter_by(email=email, purpose=purpose).filter(
        EmailCode.used_at.is_(None)
    ).delete(synchronize_session=False)
    db.session.add(
        EmailCode(
            email=email,
            code_hash=_hash_code(email, code),
            purpose=purpose,
            expires_at=now
            + timedelta(seconds=current_app.config["EMAIL_CODE_TTL"]),
        )
    )
    db.session.commit()
    send_code_email(email, code, purpose)
    return code


def _consume_code(email: str, purpose: str, code: str) -> None:
    now = utcnow()
    row = (
        EmailCode.query.filter_by(email=email, purpose=purpose)
        .filter(EmailCode.used_at.is_(None), EmailCode.expires_at > now)
        .order_by(EmailCode.id.desc())
        .first()
    )
    if row is None or row.code_hash != _hash_code(email, code):
        raise ApiError(422, "验证码错误或已过期")
    row.used_at = now
    db.session.commit()


def _login_user(user: User) -> str:
    user.fail_count = 0
    user.locked_until = None
    user.last_login_at = utcnow()
    db.session.commit()
    return issue_session(user.id, admin=False)


def _set_front_cookie(token: str):
    @after_this_request
    def _apply(response):
        return set_session_cookie(response, token, admin=False)

    return _apply


@blp.route("/email/code")
class EmailCodeSend(MethodView):
    @limiter.limit("5 per hour;1 per minute")
    @blp.arguments(EmailCodeSchema)
    @blp.response(200, envelope(EmailCodeResultSchema))
    def post(self, payload):
        """发送邮箱验证码（注册 / 重置密码）。"""
        email = payload["email"].strip().lower()
        purpose = payload["purpose"]
        exists = User.query.filter_by(email=email).first() is not None

        if purpose == "register" and exists:
            raise ApiError(409, "该邮箱已注册，请直接登录")
        if purpose == "reset" and not exists:
            # 不暴露邮箱是否注册
            return {"code": 0, "message": "ok", "data": {"sent": True}}

        code = _issue_code(email, purpose)
        debug_code = code if current_app.config["DEV_EXPOSE_CODES"] else None
        return {
            "code": 0,
            "message": "ok",
            "data": {"sent": True, "debug_code": debug_code},
        }


@blp.route("/register")
class Register(MethodView):
    @limiter.limit("5 per hour")
    @blp.arguments(RegisterSchema)
    @blp.response(201, envelope(UserSchema))
    def post(self, payload):
        """游客注册：邮箱验证码校验通过后创建 pending 账号并自动登录。"""
        email = payload["email"].strip().lower()
        if User.query.filter_by(email=email).first() is not None:
            raise ApiError(409, "该邮箱已注册，请直接登录")

        _consume_code(email, "register", payload["code"])

        nickname = (payload.get("nickname") or "").strip() or email.split("@")[0]
        homepage = (payload.get("homepage") or "").strip() or None
        bio = (payload.get("bio") or "").strip() or None
        user = User(
            email=email,
            username=(payload.get("username") or "").strip() or None,
            nickname=nickname[:32],
            password_hash=hash_password(payload["password"]),
            role="guest",
            status="pending",
            homepage=homepage,
            bio=bio,
            email_verified_at=utcnow(),
        )
        db.session.add(user)
        db.session.flush()

        if payload.get("apply_friend") and homepage:
            from app.models.friend import Friend

            db.session.add(
                Friend(
                    nickname=nickname[:64],
                    url=homepage[:500],
                    email=email,
                    description=bio,
                    status="applying",
                )
            )

        db.session.commit()

        token = _login_user(user)
        _set_front_cookie(token)
        return {"code": 0, "message": "ok", "data": user.to_dict(image_url)}


@blp.route("/login")
class Login(MethodView):
    @limiter.limit("10 per 15 minutes")
    @blp.arguments(LoginSchema)
    @blp.response(200, envelope(UserSchema))
    def post(self, payload):
        """邮箱密码登录（游客与主人共用前端通道）。"""
        email = payload["email"].strip().lower()
        user = User.query.filter_by(email=email).first()
        now = utcnow()

        if user is not None and user.locked_until and user.locked_until > now:
            raise ApiError(423, "登录失败次数过多，请稍后再试")

        if user is None or not verify_password(user.password_hash, payload["password"]):
            if user is not None:
                user.fail_count += 1
                if user.fail_count >= current_app.config["LOGIN_MAX_FAILS"]:
                    user.locked_until = now + timedelta(
                        minutes=current_app.config["LOGIN_LOCK_MINUTES"]
                    )
                    user.fail_count = 0
                db.session.commit()
            raise ApiError(401, "邮箱或密码错误")

        if user.status in {"rejected", "disabled"}:
            raise ApiError(403, "账号已被禁用，请联系站长")

        token = _login_user(user)
        _set_front_cookie(token)
        return {"code": 0, "message": "ok", "data": user.to_dict(image_url)}


@blp.route("/logout")
class Logout(MethodView):
    @blp.response(200, envelope(OkResultSchema))
    def post(self):
        """退出前端登录。"""

        @after_this_request
        def _clear(response):
            return clear_session_cookie(response, admin=False)

        return {"code": 0, "message": "ok", "data": {"ok": True}}


@blp.route("/me")
class Me(MethodView):
    @blp.response(200, envelope(UserSchema))
    def get(self):
        """获取当前登录用户。"""
        user = current_user()
        if user is None:
            raise ApiError(401, "请先登录")
        return {"code": 0, "message": "ok", "data": user.to_dict(image_url)}

    @blp.arguments(ProfileUpdateSchema)
    @blp.response(200, envelope(UserSchema))
    def patch(self, payload):
        """修改当前用户资料；头像仅已审核账号可改。"""
        user = current_user()
        if user is None:
            raise ApiError(401, "请先登录")

        if "nickname" in payload:
            user.nickname = payload["nickname"].strip()
        if "bio" in payload:
            user.bio = payload["bio"]
        if "homepage" in payload:
            user.homepage = payload["homepage"]
        if "avatar_hash" in payload:
            if user.status != "approved":
                raise ApiError(403, "账号未通过审核，暂不能修改头像")
            avatar_hash = resolve_image_hash(payload["avatar_hash"], "头像")
            old_hash = user.avatar_hash or ""
            if avatar_hash != old_hash:
                ImageRef.query.filter_by(
                    ref_type="user", ref_id=user.id, slot="avatar"
                ).delete(synchronize_session=False)
            user.avatar_hash = avatar_hash or None
            if avatar_hash:
                archive_avatar(user, avatar_hash)

        db.session.commit()
        return {"code": 0, "message": "ok", "data": user.to_dict(image_url)}


@blp.route("/password/change")
class PasswordChange(MethodView):
    @limiter.limit("5 per 15 minutes")
    @blp.arguments(PasswordChangeSchema)
    @blp.response(200, envelope(OkResultSchema))
    def post(self, payload):
        """使用旧密码修改密码。"""
        user = current_user()
        if user is None:
            raise ApiError(401, "请先登录")
        if not verify_password(user.password_hash, payload["old_password"]):
            raise ApiError(422, "旧密码不正确")

        user.password_hash = hash_password(payload["new_password"])
        db.session.commit()
        return {"code": 0, "message": "ok", "data": {"ok": True}}


@blp.route("/password/reset/request")
class PasswordResetRequest(MethodView):
    @limiter.limit("3 per hour")
    @blp.arguments(PasswordResetRequestSchema)
    @blp.response(200, envelope(PasswordResetRequestResultSchema))
    def post(self, payload):
        """申请重置密码，邮件发送一次性链接（30 分钟有效）。"""
        email = payload["email"].strip().lower()
        user = User.query.filter_by(email=email).first()
        if user is None:
            return {"code": 0, "message": "ok", "data": {"sent": True}}

        token = secrets.token_urlsafe(32)
        db.session.add(
            PasswordReset(
                user_id=user.id,
                token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
                expires_at=utcnow()
                + timedelta(seconds=current_app.config["PASSWORD_RESET_TTL"]),
            )
        )
        db.session.commit()

        link = f"{current_app.config['FRONTEND_ORIGIN']}/reset-password?token={token}"
        send_reset_email(email, link)
        debug_token = token if current_app.config["DEV_EXPOSE_CODES"] else None
        return {
            "code": 0,
            "message": "ok",
            "data": {"sent": True, "debug_token": debug_token},
        }


@blp.route("/password/reset/confirm")
class PasswordResetConfirm(MethodView):
    @limiter.limit("5 per 15 minutes")
    @blp.arguments(PasswordResetConfirmSchema)
    @blp.response(200, envelope(OkResultSchema))
    def post(self, payload):
        """使用重置令牌设置新密码。"""
        token_hash = hashlib.sha256(payload["token"].encode("utf-8")).hexdigest()
        row = (
            PasswordReset.query.filter_by(token_hash=token_hash)
            .filter(PasswordReset.used_at.is_(None))
            .order_by(PasswordReset.id.desc())
            .first()
        )
        if row is None or row.expires_at <= utcnow():
            raise ApiError(422, "重置链接无效或已过期")

        user = db.session.get(User, row.user_id)
        if user is None:
            raise ApiError(422, "重置链接无效或已过期")

        user.password_hash = hash_password(payload["new_password"])
        user.fail_count = 0
        user.locked_until = None
        row.used_at = utcnow()
        db.session.commit()
        return {"code": 0, "message": "ok", "data": {"ok": True}}
