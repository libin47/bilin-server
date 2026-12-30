from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint

from app.extensions import limiter
from app.schemas.common import envelope, envelope_list
from app.schemas.friend import FriendApplySchema, FriendSchema
from app.services.friend import active_friends, apply_friend, friend_payload

blp = Blueprint("friends", __name__, url_prefix="/api/v1", description="友链")


@blp.route("/friends")
class FriendList(MethodView):
    @blp.response(200, envelope_list(FriendSchema))
    def get(self):
        """前台友链墙：仅展示状态为启用的友链。"""
        return {
            "code": 0,
            "message": "ok",
            "data": [friend_payload(row) for row in active_friends()],
        }


@blp.route("/friends/apply")
class FriendApply(MethodView):
    @limiter.limit("5 per hour")
    @blp.arguments(FriendApplySchema)
    @blp.response(201, envelope(FriendSchema))
    def post(self, payload):
        """游客申请友链：写入申请中状态，等待主人审核。"""
        friend = apply_friend(payload)
        return {"code": 0, "message": "ok", "data": friend_payload(friend)}
