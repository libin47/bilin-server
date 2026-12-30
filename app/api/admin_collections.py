from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint

from app.extensions import db
from app.models.collection import Collection
from app.schemas.collection import (
    AdminLinkItemListSchema,
    AdminLinkItemSchema,
    LinkItemUpdateSchema,
    LinkItemWriteSchema,
    LinkListQuerySchema,
)
from app.schemas.common import envelope
from app.services.collection import (
    create_item,
    delete_item,
    item_payload,
    list_items,
    update_item,
)
from app.utils.auth import require_owner
from app.utils.errors import ApiError

blp = Blueprint(
    "admin_collections",
    __name__,
    url_prefix="/api/v1/admin/collections",
    description="管理端收藏",
)


@blp.route("")
class AdminCollectionList(MethodView):
    @blp.arguments(LinkListQuerySchema, location="query")
    @blp.response(200, envelope(AdminLinkItemListSchema))
    def get(self, query):
        """收藏清单（时间倒序，支持标签筛选与搜索）。"""
        require_owner()
        data = list_items(
            "collection",
            tag=query.get("tag"),
            q=query.get("q"),
            page=query["page"],
            page_size=query["page_size"],
        )
        rows = {
            row.id: row
            for row in Collection.query.filter(
                Collection.id.in_([item["id"] for item in data["items"]])
            ).all()
        }
        data["items"] = [
            item_payload(rows[item["id"]], admin=True) for item in data["items"]
        ]
        return {"code": 0, "message": "ok", "data": data}

    @blp.arguments(LinkItemWriteSchema)
    @blp.response(201, envelope(AdminLinkItemSchema))
    def post(self, payload):
        """新增收藏，封面归档至系统相册「收藏卷」。"""
        require_owner()
        row = create_item("collection", payload)
        return {"code": 0, "message": "ok", "data": item_payload(row, admin=True)}


@blp.route("/<int:item_id>")
class AdminCollectionItem(MethodView):
    @blp.response(200, envelope(AdminLinkItemSchema))
    def get(self, item_id):
        require_owner()
        row = db.session.get(Collection, item_id)
        if row is None:
            raise ApiError(404, "收藏不存在")
        return {"code": 0, "message": "ok", "data": item_payload(row, admin=True)}

    @blp.arguments(LinkItemUpdateSchema)
    @blp.response(200, envelope(AdminLinkItemSchema))
    def patch(self, payload, item_id):
        require_owner()
        row = db.session.get(Collection, item_id)
        if row is None:
            raise ApiError(404, "收藏不存在")
        row = update_item("collection", row, payload)
        return {"code": 0, "message": "ok", "data": item_payload(row, admin=True)}

    @blp.response(200, envelope(name="OkResponse"))
    def delete(self, item_id):
        require_owner()
        row = db.session.get(Collection, item_id)
        if row is None:
            raise ApiError(404, "收藏不存在")
        delete_item("collection", row)
        return {"code": 0, "message": "ok", "data": {"ok": True}}
