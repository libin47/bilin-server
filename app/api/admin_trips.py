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
    FootprintOrderSchema,
    FootprintUpdateSchema,
    FootprintWriteSchema,
    TripListQuerySchema,
    TripListSchema,
    TripSchema,
    TripUpdateSchema,
    TripWriteSchema,
)
from app.services.trip import (
    create_footprint,
    create_trip,
    delete_footprint,
    delete_trip,
    footprint_detail_payload,
    footprint_with_trip,
    list_footprints,
    ordered_trips,
    set_trip_order,
    trip_brief,
    trip_payload,
    update_footprint,
    update_trip,
)
from app.utils.auth import require_owner
from app.utils.errors import ApiError

blp = Blueprint(
    "admin_trips",
    __name__,
    url_prefix="/api/v1/admin",
    description="管理端行程与足迹",
)


def _page(rows: list, page: int, page_size: int) -> list:
    start = (page - 1) * page_size
    return rows[start : start + page_size]


@blp.route("/trips")
class AdminTripList(MethodView):
    @blp.arguments(TripListQuerySchema, location="query")
    @blp.response(200, envelope(TripListSchema))
    def get(self, query):
        """行程清单。"""
        require_owner()
        rows = ordered_trips()
        return {
            "code": 0,
            "message": "ok",
            "data": {
                "items": [
                    trip_brief(row)
                    for row in _page(rows, query["page"], query["page_size"])
                ],
                "page": query["page"],
                "page_size": query["page_size"],
                "total": len(rows),
            },
        }

    @blp.arguments(TripWriteSchema)
    @blp.response(201, envelope(TripSchema))
    def post(self, payload):
        """新增行程：封面归档进「行程封面卷」。"""
        require_owner()
        trip = create_trip(payload)
        return {"code": 0, "message": "ok", "data": trip_payload(trip)}


@blp.route("/trips/<int:trip_id>")
class AdminTripItem(MethodView):
    @blp.response(200, envelope(TripSchema))
    def get(self, trip_id):
        require_owner()
        trip = db.session.get(Trip, trip_id)
        if trip is None:
            raise ApiError(404, "行程不存在")
        return {"code": 0, "message": "ok", "data": trip_payload(trip)}

    @blp.arguments(TripUpdateSchema)
    @blp.response(200, envelope(TripSchema))
    def patch(self, payload, trip_id):
        require_owner()
        trip = db.session.get(Trip, trip_id)
        if trip is None:
            raise ApiError(404, "行程不存在")
        trip = update_trip(trip, payload)
        return {"code": 0, "message": "ok", "data": trip_payload(trip)}

    @blp.response(200, envelope(name="OkResponse"))
    def delete(self, trip_id):
        """删除行程：下面有足迹时禁止删除。"""
        require_owner()
        trip = db.session.get(Trip, trip_id)
        if trip is None:
            raise ApiError(404, "行程不存在")
        delete_trip(trip)
        return {"code": 0, "message": "ok", "data": {"ok": True}}


@blp.route("/trips/<int:trip_id>/footprints/order")
class AdminTripOrder(MethodView):
    @blp.arguments(FootprintOrderSchema)
    @blp.response(200, envelope(TripSchema))
    def put(self, payload, trip_id):
        """调整行程内足迹顺序：只排序，不允许解绑。"""
        require_owner()
        trip = db.session.get(Trip, trip_id)
        if trip is None:
            raise ApiError(404, "行程不存在")
        set_trip_order(trip, payload["ids"])
        db.session.refresh(trip)
        return {"code": 0, "message": "ok", "data": trip_payload(trip)}


@blp.route("/footprints")
class AdminFootprintList(MethodView):
    @blp.arguments(FootprintListQuerySchema, location="query")
    @blp.response(200, envelope(FootprintListSchema))
    def get(self, query):
        """足迹清单：含所属行程与关联随笔数量。"""
        require_owner()
        rows = list_footprints(query["trip_id"], query["type"], query["city"])
        return {
            "code": 0,
            "message": "ok",
            "data": {
                "items": [
                    footprint_with_trip(row)
                    for row in _page(rows, query["page"], query["page_size"])
                ],
                "page": query["page"],
                "page_size": query["page_size"],
                "total": len(rows),
            },
        }

    @blp.arguments(FootprintWriteSchema)
    @blp.response(201, envelope(FootprintDetailSchema))
    def post(self, payload):
        """新增足迹：自动追加到所属行程末尾。"""
        require_owner()
        footprint = create_footprint(payload)
        return {
            "code": 0,
            "message": "ok",
            "data": footprint_detail_payload(footprint),
        }


@blp.route("/footprints/<int:footprint_id>")
class AdminFootprintItem(MethodView):
    @blp.response(200, envelope(FootprintDetailSchema))
    def get(self, footprint_id):
        require_owner()
        footprint = db.session.get(Footprint, footprint_id)
        if footprint is None:
            raise ApiError(404, "足迹不存在")
        return {
            "code": 0,
            "message": "ok",
            "data": footprint_detail_payload(footprint),
        }

    @blp.arguments(FootprintUpdateSchema)
    @blp.response(200, envelope(FootprintDetailSchema))
    def patch(self, payload, footprint_id):
        """编辑足迹：改行程时追加到新行程末尾，两侧序号保持一致。"""
        require_owner()
        footprint = db.session.get(Footprint, footprint_id)
        if footprint is None:
            raise ApiError(404, "足迹不存在")
        footprint = update_footprint(footprint, payload)
        return {
            "code": 0,
            "message": "ok",
            "data": footprint_detail_payload(footprint),
        }

    @blp.response(200, envelope(name="OkResponse"))
    def delete(self, footprint_id):
        """删除足迹：被随笔关联时禁止删除。"""
        require_owner()
        footprint = db.session.get(Footprint, footprint_id)
        if footprint is None:
            raise ApiError(404, "足迹不存在")
        delete_footprint(footprint)
        return {"code": 0, "message": "ok", "data": {"ok": True}}
