from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint

from app.schemas.common import envelope
from app.schemas.timeline import TimeMachineQuerySchema, TimeMachineSchema
from app.services.timeline import timeline_page
from app.utils.auth import viewer

blp = Blueprint(
    "timeline", __name__, url_prefix="/api/v1/timeline", description="时光机"
)


@blp.route("")
class TimelineView(MethodView):
    @blp.arguments(TimeMachineQuerySchema, location="query")
    @blp.response(200, envelope(TimeMachineSchema))
    def get(self, query):
        """全局时间轴：说说/随笔/相册/游戏/足迹/行程按日聚合，分页懒加载。"""
        return {
            "code": 0,
            "message": "ok",
            "data": timeline_page(viewer(), query["page"], query["page_size"]),
        }
