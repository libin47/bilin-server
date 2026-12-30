from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint

from app.extensions import db
from app.models.friend import Friend
from app.schemas.common import envelope
from app.schemas.friend import (
    AdminFriendListSchema,
    AdminFriendSchema,
    FriendListQuerySchema,
    FriendUpdateSchema,
    FriendWriteSchema,
)
from app.services.friend import (
    admin_friends,
    create_friend,
    delete_friend,
    friend_payload,
    set_friend_status,
    update_friend,
)
from app.utils.auth import require_owner
from app.utils.errors import ApiError

blp = Blueprint(
    "admin_friends",
    __name__,
    url_prefix="/api/v1/admin",
    description="管理端友链",
)


def _get_friend(friend_id: int) -> Friend:
    friend = db.session.get(Friend, friend_id)
    if friend is None:
        raise ApiError(404, "友链不存在")
    return friend


@blp.route("/friends")
class AdminFriendList(MethodView):
    @blp.arguments(FriendListQuerySchema, location="query")
    @blp.response(200, envelope(AdminFriendListSchema))
    def get(self, query):
        """友链清单：按状态分栏（all / applying / active / disabled / rejected）。"""
        require_owner()
        rows = admin_friends(query["status"])
        return {
            "code": 0,
            "message": "ok",
            "data": {"items": [friend_payload(row, admin=True) for row in rows]},
        }

    @blp.arguments(FriendWriteSchema)
    @blp.response(201, envelope(AdminFriendSchema))
    def post(self, payload):
        """后台新增友链：可直接指定启用 / 下架 / 拒绝。"""
        require_owner()
        friend = create_friend(payload)
        return {"code": 0, "message": "ok", "data": friend_payload(friend, admin=True)}


@blp.route("/friends/<int:friend_id>")
class AdminFriendItem(MethodView):
    @blp.arguments(FriendUpdateSchema)
    @blp.response(200, envelope(AdminFriendSchema))
    def patch(self, payload, friend_id):
        """编辑友链：头像归档进「友链卷」，改图不删旧文件。"""
        require_owner()
        friend = update_friend(_get_friend(friend_id), payload)
        return {"code": 0, "message": "ok", "data": friend_payload(friend, admin=True)}

    @blp.response(200, envelope(name="OkResponse"))
    def delete(self, friend_id):
        """删除友链记录，保留友链卷中的图片。"""
        require_owner()
        delete_friend(_get_friend(friend_id))
        return {"code": 0, "message": "ok", "data": {"ok": True}}


@blp.route("/friends/<int:friend_id>/approve")
class AdminFriendApprove(MethodView):
    @blp.response(200, envelope(AdminFriendSchema))
    def post(self, friend_id):
        """通过友链申请。"""
        require_owner()
        friend = set_friend_status(_get_friend(friend_id), "active")
        return {"code": 0, "message": "ok", "data": friend_payload(friend, admin=True)}


@blp.route("/friends/<int:friend_id>/reject")
class AdminFriendReject(MethodView):
    @blp.response(200, envelope(AdminFriendSchema))
    def post(self, friend_id):
        """拒绝友链申请。"""
        require_owner()
        friend = set_friend_status(_get_friend(friend_id), "rejected")
        return {"code": 0, "message": "ok", "data": friend_payload(friend, admin=True)}
