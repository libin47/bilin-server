from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint
from sqlalchemy import or_

from app.extensions import db
from app.models.image import Image, ImageRef
from app.models.user import OwnerMotto, User, UserSocial
from app.schemas.auth import (
    AdminUserListQuerySchema,
    AdminUserListSchema,
    AdminUserSchema,
    AdminUserUpdateSchema,
)
from app.schemas.common import envelope
from app.services.gallery import archive_avatar
from app.services.images import image_url, resolve_image_hash
from app.utils.auth import require_owner
from app.utils.errors import ApiError
from app.utils.time import iso

blp = Blueprint(
    "admin_users",
    __name__,
    url_prefix="/api/v1/admin",
    description="管理端用户审核",
)


def user_payload(user: User) -> dict:
    return {
        "id": user.id,
        "role": user.role,
        "username": user.username,
        "email": user.email,
        "nickname": user.nickname,
        "avatar_hash": user.avatar_hash or None,
        "avatar_url": image_url(user.avatar_hash) if user.avatar_hash else None,
        "bio": user.bio,
        "homepage": user.homepage,
        "status": user.status,
        "created_at": iso(user.created_at),
        "updated_at": iso(user.updated_at),
        "last_login_at": iso(user.last_login_at),
    }


def _get_guest(user_id: int) -> User:
    user = db.session.get(User, user_id)
    if user is None:
        raise ApiError(404, "用户不存在")
    return user


@blp.route("/users")
class AdminUserList(MethodView):
    @blp.arguments(AdminUserListQuerySchema, location="query")
    @blp.response(200, envelope(AdminUserListSchema))
    def get(self, query):
        """游客清单：已审核（含停用）与待审核两栏，支持昵称 / 邮箱搜索。"""
        require_owner()
        stmt = User.query.filter(User.role == "guest")
        if query["tab"] == "pending":
            stmt = stmt.filter(User.status == "pending")
        else:
            stmt = stmt.filter(User.status.in_(("approved", "disabled")))
        keyword = (query.get("q") or "").strip()
        if keyword:
            pattern = f"%{keyword}%"
            stmt = stmt.filter(
                or_(User.nickname.like(pattern), User.email.like(pattern))
            )
        total = stmt.count()
        rows = (
            stmt.order_by(User.id.desc())
            .offset((query["page"] - 1) * query["page_size"])
            .limit(query["page_size"])
            .all()
        )
        return {
            "code": 0,
            "message": "ok",
            "data": {
                "items": [user_payload(row) for row in rows],
                "page": query["page"],
                "page_size": query["page_size"],
                "total": total,
            },
        }


@blp.route("/users/<int:user_id>")
class AdminUserItem(MethodView):
    @blp.arguments(AdminUserUpdateSchema)
    @blp.response(200, envelope(AdminUserSchema))
    def patch(self, payload, user_id):
        """编辑游客资料 / 状态；可替换头像（归档进游客头像卷）。"""
        require_owner()
        user = _get_guest(user_id)
        if "nickname" in payload:
            nickname = (payload.get("nickname") or "").strip()
            if not nickname:
                raise ApiError(422, "请填写昵称")
            user.nickname = nickname[:32]
        if "email" in payload:
            email = payload["email"].strip().lower()
            exists = User.query.filter(User.email == email, User.id != user.id).first()
            if exists is not None:
                raise ApiError(409, "该邮箱已被使用")
            user.email = email
        if "bio" in payload:
            user.bio = payload.get("bio")
        if "homepage" in payload:
            user.homepage = payload.get("homepage")
        if "status" in payload:
            if user.role == "owner":
                raise ApiError(403, "主人账号状态不可修改")
            user.status = payload["status"]
        if "avatar_hash" in payload:
            digest = resolve_image_hash(payload.get("avatar_hash"), "头像") or None
            user.avatar_hash = digest
            archive_avatar(user, digest)
        db.session.commit()
        return {"code": 0, "message": "ok", "data": user_payload(user)}

    @blp.response(200, envelope(name="OkResponse"))
    def delete(self, user_id):
        """删除游客账号：主人账号不可删除。"""
        require_owner()
        user = _get_guest(user_id)
        if user.role == "owner":
            raise ApiError(403, "主人账号不可删除")
        ImageRef.query.filter_by(ref_type="user", ref_id=user.id).delete(
            synchronize_session=False
        )
        UserSocial.query.filter_by(user_id=user.id).delete(synchronize_session=False)
        OwnerMotto.query.filter_by(user_id=user.id).delete(synchronize_session=False)
        db.session.delete(user)
        db.session.commit()
        return {"code": 0, "message": "ok", "data": {"ok": True}}


@blp.route("/users/<int:user_id>/approve")
class AdminUserApprove(MethodView):
    @blp.response(200, envelope(AdminUserSchema))
    def post(self, user_id):
        """通过游客注册审核。"""
        require_owner()
        user = _get_guest(user_id)
        if user.role == "owner":
            raise ApiError(422, "主人账号无需审核")
        user.status = "approved"
        db.session.commit()
        return {"code": 0, "message": "ok", "data": user_payload(user)}


@blp.route("/users/<int:user_id>/reject")
class AdminUserReject(MethodView):
    @blp.response(200, envelope(AdminUserSchema))
    def post(self, user_id):
        """拒绝游客注册申请。"""
        require_owner()
        user = _get_guest(user_id)
        if user.role == "owner":
            raise ApiError(422, "主人账号无需审核")
        user.status = "rejected"
        db.session.commit()
        return {"code": 0, "message": "ok", "data": user_payload(user)}
