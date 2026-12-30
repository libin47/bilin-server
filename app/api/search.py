from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint

from app.schemas.common import envelope
from app.schemas.search import SearchQuerySchema, SearchResultSchema
from app.services.search import search_all
from app.utils.auth import viewer

blp = Blueprint("search", __name__, url_prefix="/api/v1", description="全局搜索")


@blp.route("/search")
class SearchView(MethodView):
    @blp.arguments(SearchQuerySchema, location="query")
    @blp.response(200, envelope(SearchResultSchema))
    def get(self, query):
        """全局搜索：按随笔/页面/相册/足迹/游戏/评论分组，受限内容仅返回标题。"""
        return {"code": 0, "message": "ok", "data": search_all(viewer(), query["q"])}
