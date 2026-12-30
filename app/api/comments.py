from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint

from app.extensions import db, limiter
from app.models.comment import Comment, Reply
from app.schemas.comment import (
    CommentCreateSchema,
    CommentListSchema,
    CommentQuerySchema,
    CommentReplySchema,
    CommentSchema,
    ReplyCreateSchema,
)
from app.schemas.common import envelope
from app.services.comment import (
    comment_enabled,
    comment_payload,
    create_comment,
    create_reply,
    is_owner,
    owner_id,
    public_comments,
    reply_payload,
    resolve_target,
    target_access,
)
from app.utils.auth import viewer
from app.utils.errors import ApiError

blp = Blueprint("comments", __name__, url_prefix="/api/v1/comments", description="评论")


def _visible_target(user, target_type: str, target_id: int) -> dict:
    target = resolve_target(target_type, target_id)
    if target["access_type"] == "hidden" and not is_owner(user):
        raise ApiError(404, "被评论的内容不存在")
    return target


@blp.route("")
class CommentList(MethodView):
    @blp.arguments(CommentQuerySchema, location="query")
    @blp.response(200, envelope(CommentListSchema))
    def get(self, query):
        """评论清单：可见性与被评论对象权限一致，垃圾评论不返回。"""
        user = viewer()
        target = _visible_target(user, query["target_type"], query["target_id"])
        granted = target_access(user, target)["granted"]
        return {
            "code": 0,
            "message": "ok",
            "data": {
                "enabled": comment_enabled(),
                "items": public_comments(target) if granted else [],
            },
        }

    @limiter.limit("10 per 10 minutes")
    @blp.arguments(CommentCreateSchema)
    @blp.response(201, envelope(CommentSchema))
    def post(self, payload):
        """发表评论：游客填昵称与邮箱，登录用户由服务端填充。"""
        user = viewer()
        target = _visible_target(user, payload["target_type"], payload["target_id"])
        if not target_access(user, target)["granted"]:
            raise ApiError(403, "无权对该内容评论")
        comment = create_comment(user, target, payload)
        return {
            "code": 0,
            "message": "ok",
            "data": comment_payload(comment, [], owner_id()),
        }


@blp.route("/<int:comment_id>/replies")
class ReplyCreate(MethodView):
    @limiter.limit("10 per 10 minutes")
    @blp.arguments(ReplyCreateSchema)
    @blp.response(201, envelope(CommentReplySchema))
    def post(self, payload, comment_id):
        """回复评论或回复：parent_reply_id 为空表示回复评论本身。"""
        user = viewer()
        comment = db.session.get(Comment, comment_id)
        if comment is None or (comment.status == "spam" and not is_owner(user)):
            raise ApiError(404, "评论不存在")

        target = _visible_target(user, comment.target_type, comment.target_id)
        if not target_access(user, target)["granted"]:
            raise ApiError(403, "无权对该内容回复")

        parent = None
        if payload.get("parent_reply_id"):
            parent = db.session.get(Reply, payload["parent_reply_id"])
            if parent is None:
                raise ApiError(404, "被回复的内容不存在")

        reply = create_reply(user, comment, parent, payload)
        parent_names = {row.id: row.nickname for row in comment.replies}
        return {
            "code": 0,
            "message": "ok",
            "data": reply_payload(reply, parent_names, owner_id()),
        }
