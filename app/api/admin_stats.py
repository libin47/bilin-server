from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint

from app.schemas.common import envelope
from app.schemas.stats import (
    DashboardSummarySchema,
    VisitDetailListSchema,
    VisitDetailQuerySchema,
    VisitStatsQuerySchema,
    VisitStatsSchema,
)
from app.services.stats import dashboard_summary
from app.services.visits import visit_records, visit_stats
from app.utils.auth import require_owner

blp = Blueprint(
    "admin_stats",
    __name__,
    url_prefix="/api/v1/admin",
    description="管理端仪表盘与访问统计",
)


@blp.route("/dashboard/summary")
class AdminDashboardSummary(MethodView):
    @blp.response(200, envelope(DashboardSummarySchema))
    def get(self):
        """仪表盘汇总：各模块数量、待处理红点、访客数据与首页模式。"""
        require_owner()
        return {"code": 0, "message": "ok", "data": dashboard_summary()}


@blp.route("/stats/visits")
class AdminVisitStats(MethodView):
    @blp.arguments(VisitStatsQuerySchema, location="query")
    @blp.response(200, envelope(VisitStatsSchema))
    def get(self, query):
        """访问统计：本日概况、今日分时、本月分日、今日页面排行与地区分布。"""
        require_owner()
        data = visit_stats(query["range"])
        return {"code": 0, "message": "ok", "data": data}


@blp.route("/stats/visits/records")
class AdminVisitRecords(MethodView):
    @blp.arguments(VisitDetailQuerySchema, location="query")
    @blp.response(200, envelope(VisitDetailListSchema))
    def get(self, query):
        """近 7 日访问明细：支持按日期、IP、设备、地区筛选与分页。"""
        require_owner()
        data = visit_records(
            date_str=query.get("date") or None,
            ip=query.get("ip") or None,
            device=query.get("device") or None,
            region=query.get("region") or None,
            page=query["page"],
            page_size=query["page_size"],
        )
        return {"code": 0, "message": "ok", "data": data}
