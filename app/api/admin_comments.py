from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint

from app.extensions import db
from app.models.comment import Comment, Reply
from app.schemas.comment import (
    AdminCommentListSchema,
    AdminCommentQuerySchema,
    CommentReplySchema,
    CommentStatusSchema,
    ReplyCreateSchema,
)
from app.schemas.common import envelope
from app.services.comment import (
    admin_items,
    create_reply,
    delete_comment,
    delete_reply,
    owner_id,
    reply_payload,
    set_comment_status,
    set_reply_status,
)
from app.utils.auth import require_owner
from app.utils.errors import ApiError

blp = Blueprint(
    "admin_comments", __name__, url_prefix="/api/v1/admin", description="管理端评论"
)


def _comment_or_404(comment_id: int) -> Comment:
    comment = db.session.get(Comment, comment_id)
    if comment is None:
        raise ApiError(404, "评论不存在")
    return comment


def _reply_or_404(reply_id: int) -> Reply:
    reply = db.session.get(Reply, reply_id)
    if reply is None:
        raise ApiError(404, "回复不存在")
    return reply


@blp.route("/comments")
class AdminCommentList(MethodView):
    @blp.arguments(AdminCommentQuerySchema, location="query")
    @blp.response(200, envelope(AdminCommentListSchema))
    def get(self, query):
        """评论与回复混合清单，按未读 / 所有 / 垃圾筛选。"""
        require_owner()
        items = admin_items(query["status"])
        total = len(items)
        start = (query["page"] - 1) * query["page_size"]
        return {
            "code": 0,
            "message": "ok",
            "data": {
                "items": items[start : start + query["page_size"]],
                "page": query["page"],
                "page_size": query["page_size"],
                "total": total,
            },
        }


@blp.route("/comments/<int:comment_id>")
class AdminCommentItem(MethodView):
    @blp.arguments(CommentStatusSchema)
    @blp.response(200, envelope(name="OkResponse"))
    def patch(self, payload, comment_id):
        """标记评论已读 / 未读 / 垃圾。"""
        require_owner()
        set_comment_status(_comment_or_404(comment_id), payload["status"])
        return {"code": 0, "message": "ok", "data": {"ok": True}}

    @blp.response(200, envelope(name="OkResponse"))
    def delete(self, comment_id):
        """删除评论及其下全部回复。"""
        require_owner()
        delete_comment(_comment_or_404(comment_id))
        return {"code": 0, "message": "ok", "data": {"ok": True}}


@blp.route("/comments/<int:comment_id>/replies")
class AdminCommentReply(MethodView):
    @blp.arguments(ReplyCreateSchema)
    @blp.response(201, envelope(CommentReplySchema))
    def post(self, payload, comment_id):
        """主人以主人身份回复评论或回复。"""
        owner = require_owner()
        comment = _comment_or_404(comment_id)
        parent = None
        if payload.get("parent_reply_id"):
            parent = _reply_or_404(payload["parent_reply_id"])
        reply = create_reply(owner, comment, parent, payload)
        parent_names = {row.id: row.nickname for row in comment.replies}
        return {
            "code": 0,
            "message": "ok",
            "data": reply_payload(reply, parent_names, owner_id()),
        }


@blp.route("/replies/<int:reply_id>")
class AdminReplyItem(MethodView):
    @blp.arguments(CommentStatusSchema)
    @blp.response(200, envelope(name="OkResponse"))
    def patch(self, payload, reply_id):
        """标记回复已读 / 未读 / 垃圾。"""
        require_owner()
        set_reply_status(_reply_or_404(reply_id), payload["status"])
        return {"code": 0, "message": "ok", "data": {"ok": True}}

    @blp.response(200, envelope(name="OkResponse"))
    def delete(self, reply_id):
        """删除回复。"""
        require_owner()
        delete_reply(_reply_or_404(reply_id))
        return {"code": 0, "message": "ok", "data": {"ok": True}}
