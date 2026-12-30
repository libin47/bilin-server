from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint

from app.extensions import db
from app.models.content import Page
from app.schemas.common import envelope, envelope_list
from app.schemas.content import PageListItemSchema, PageSchema
from app.services.content import content_image_meta
from app.services.home import _excerpt
from app.utils.errors import ApiError
from app.utils.time import iso

blp = Blueprint("pages", __name__, url_prefix="/api/v1/pages", description="关于类页面")


@blp.route("")
class PageList(MethodView):
    @blp.response(200, envelope_list(PageListItemSchema))
    def get(self):
        """页面清单（按排序值）。"""
        rows = Page.query.order_by(Page.sort.asc(), Page.id.asc()).all()
        return {
            "code": 0,
            "message": "ok",
            "data": [
                {
                    "id": row.id,
                    "title": row.title,
                    "path": row.path,
                    "summary": _excerpt(row.content_md or ""),
                    "sort": row.sort,
                }
                for row in rows
            ],
        }


@blp.route("/by-path/<string:path>")
class PageByPath(MethodView):
    @blp.response(200, envelope(PageSchema))
    def get(self, path):
        """按 path 获取页面详情。"""
        page = Page.query.filter_by(path=path.lower()).first()
        if page is None:
            raise ApiError(404, "页面不存在")
        return {
            "code": 0,
            "message": "ok",
            "data": {
                "id": page.id,
                "title": page.title,
                "path": page.path,
                "content_md": page.content_md,
                "images": content_image_meta(page.content_md or ""),
                "sort": page.sort,
                "created_at": iso(page.created_at),
                "updated_at": iso(page.updated_at),
            },
        }
