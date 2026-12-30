from __future__ import annotations

from flask import after_this_request, request
from flask.views import MethodView
from flask_limiter.util import get_remote_address
from flask_smorest import Blueprint

from app.extensions import db, limiter
from app.models.album import Volume
from app.models.content import Blog
from app.schemas.access import UnlockResultSchema, UnlockSchema
from app.schemas.common import envelope
from app.services.access import check_answer, evaluate_access
from app.utils.auth import current_user
from app.utils.errors import ApiError
from app.utils.unlock import build_unlock_token, set_unlock_cookie

blp = Blueprint("access", __name__, url_prefix="/api/v1/access", description="内容权限")


def _unlock_key() -> str:
    payload = request.get_json(silent=True) or {}
    return (
        f"{get_remote_address()}:"
        f"{payload.get('content_type')}:{payload.get('content_id')}"
    )


def _resolve_content(content_type: str, content_id: int):
    if content_type == "volume":
        row = db.session.get(Volume, content_id)
    elif content_type == "blog":
        row = db.session.get(Blog, content_id)
    else:
        raise ApiError(422, "暂不支持该内容类型")
    if row is None:
        raise ApiError(404, "内容不存在")
    return row


@blp.route("/unlock")
class Unlock(MethodView):
    @limiter.limit("5 per 10 minutes", key_func=_unlock_key)
    @blp.arguments(UnlockSchema)
    @blp.response(200, envelope(UnlockResultSchema))
    def post(self, payload):
        """回答受限内容的问题，答对后下发 24 小时解锁 Cookie。"""
        content_type = payload["content_type"]
        content_id = payload["content_id"]
        row = _resolve_content(content_type, content_id)
        user = current_user()

        access = evaluate_access(
            user,
            row.access_type,
            row.access_payload,
            content_type,
            content_id,
        )
        if access["granted"]:
            return {
                "code": 0,
                "message": "ok",
                "data": {
                    "granted": True,
                    "reason": access["reason"],
                    "type": access["type"],
                },
            }
        if access["type"] != "question":
            raise ApiError(403, "无访问权限")

        if not check_answer(row.access_payload, payload["answer"]):
            return {
                "code": 0,
                "message": "ok",
                "data": {
                    "granted": False,
                    "reason": "wrong_answer",
                    "type": "question",
                },
            }

        token = build_unlock_token(content_type, content_id)

        @after_this_request
        def _apply(response):
            return set_unlock_cookie(response, token)

        return {
            "code": 0,
            "message": "ok",
            "data": {"granted": True, "reason": "unlocked", "type": "question"},
        }
