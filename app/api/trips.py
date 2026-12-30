from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint

from app.extensions import db
from app.models.trip import Footprint, Trip
from app.schemas.common import envelope
from app.schemas.trip import (
    FootprintDetailSchema,
    FootprintListQuerySchema,
    FootprintListSchema,
    GeoPlaceSchema,
    GeoReverseQuerySchema,
    GeoSearchQuerySchema,
    GeoSearchSchema,
    MapOverviewQuerySchema,
    MapOverviewSchema,
    TripListQuerySchema,
    TripListSchema,
    TripSchema,
)
from app.services.geo import reverse_place, search_places
from app.services.trip import (
    footprint_detail_payload,
    footprint_payloads,
    footprint_with_trip,
    list_footprints,
    map_overview,
    ordered_trips,
    trip_brief,
    trip_briefs,
    trip_payload,
)
from app.utils.errors import ApiError

blp = Blueprint("trips", __name__, url_prefix="/api/v1", description="足迹与行程")


def _page(rows: list, page: int, page_size: int) -> list:
    start = (page - 1) * page_size
    return rows[start : start + page_size]


@blp.route("/trips")
class TripList(MethodView):
    @blp.arguments(TripListQuerySchema, location="query")
    @blp.response(200, envelope(TripListSchema))
    def get(self, query):
        """行程清单：按开始时间倒序，含足迹数量。"""
        rows = ordered_trips()
        page_rows = _page(rows, query["page"], query["page_size"])
        return {
            "code": 0,
            "message": "ok",
            "data": {
                "items": trip_briefs(page_rows),
                "page": query["page"],
                "page_size": query["page_size"],
                "total": len(rows),
            },
        }


@blp.route("/trips/<int:trip_id>")
class TripDetail(MethodView):
    @blp.response(200, envelope(TripSchema))
    def get(self, trip_id):
        """行程详情：含按顺序排列的足迹。"""
        trip = db.session.get(Trip, trip_id)
        if trip is None:
            raise ApiError(404, "行程不存在")
        return {"code": 0, "message": "ok", "data": trip_payload(trip)}


@blp.route("/footprints")
class FootprintList(MethodView):
    @blp.arguments(FootprintListQuerySchema, location="query")
    @blp.response(200, envelope(FootprintListSchema))
    def get(self, query):
        """足迹清单：支持按行程、类型、城市筛选，按抵达时间倒序。"""
        rows = list_footprints(query["trip_id"], query["type"], query["city"])
        page_rows = _page(rows, query["page"], query["page_size"])
        return {
            "code": 0,
            "message": "ok",
            "data": {
                "items": footprint_payloads(page_rows, with_trip=True),
                "page": query["page"],
                "page_size": query["page_size"],
                "total": len(rows),
            },
        }


@blp.route("/footprints/<int:footprint_id>")
class FootprintDetail(MethodView):
    @blp.response(200, envelope(FootprintDetailSchema))
    def get(self, footprint_id):
        """足迹详情：所属行程、上下站、关联随笔与评论。"""
        footprint = db.session.get(Footprint, footprint_id)
        if footprint is None:
            raise ApiError(404, "足迹不存在")
        return {"code": 0, "message": "ok", "data": footprint_detail_payload(footprint)}


@blp.route("/map/overview")
class MapOverview(MethodView):
    @blp.arguments(MapOverviewQuerySchema, location="query")
    @blp.response(200, envelope(MapOverviewSchema))
    def get(self, query):
        """地图总览：当前层级行政区划、足迹磁贴与行程便笺。"""
        return {"code": 0, "message": "ok", "data": map_overview(query["adcode"])}


@blp.route("/geo/search")
class GeoSearch(MethodView):
    @blp.arguments(GeoSearchQuerySchema, location="query")
    @blp.response(200, envelope(GeoSearchSchema))
    def get(self, query):
        """地名 → 坐标与行政区划；未配置 Key 时使用本地行政区划兜底。"""
        return {"code": 0, "message": "ok", "data": {"items": search_places(query["keyword"])}}


@blp.route("/geo/reverse")
class GeoReverse(MethodView):
    @blp.arguments(GeoReverseQuerySchema, location="query")
    @blp.response(200, envelope(GeoPlaceSchema))
    def get(self, query):
        """坐标 → 行政区划；未配置 Key 时按最近的行政区划中心反查。"""
        return {
            "code": 0,
            "message": "ok",
            "data": reverse_place(query["lat"], query["lng"]),
        }
