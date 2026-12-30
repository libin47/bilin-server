from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint

from app.schemas.collection import LinkItemListSchema, LinkListQuerySchema
from app.schemas.common import envelope
from app.services.collection import list_items

blp = Blueprint("collections", __name__, url_prefix="/api/v1/collections", description="收藏")


@blp.route("")
class CollectionList(MethodView):
    @blp.arguments(LinkListQuerySchema, location="query")
    @blp.response(200, envelope(LinkItemListSchema))
    def get(self, query):
        """公开收藏列表：时间倒序，支持标签筛选与关键词搜索。"""
        return {
            "code": 0,
            "message": "ok",
            "data": list_items(
                "collection",
                tag=query.get("tag"),
                q=query.get("q"),
                page=query["page"],
                page_size=query["page_size"],
            ),
        }
