from __future__ import annotations

from flask import request
from flask.views import MethodView
from flask_smorest import Blueprint

from app.schemas.common import envelope
from app.schemas.stats import VisitRecordWriteSchema
from app.services.visits import client_ip, record_visit

blp = Blueprint("visits", __name__, url_prefix="/api/v1", description="访问统计上报")


@blp.route("/visits")
class VisitRecord(MethodView):
    @blp.arguments(VisitRecordWriteSchema)
    @blp.response(200, envelope(name="OkResponse"))
    def post(self, payload):
        """前端页面访问上报：按 IP + UA 记录明细到 Redis（7 日）。"""
        record_visit(
            payload["path"],
            client_ip(request),
            request.headers.get("User-Agent", ""),
        )
        return {"code": 0, "message": "ok", "data": {"ok": True}}
