from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint

from app.extensions import db
from app.models.content import Page
from app.schemas.common import envelope, envelope_list
from app.schemas.content import (
    PageListItemSchema,
    PageOrderSchema,
    PageSchema,
    PageUpdateSchema,
    PageWriteSchema,
)
from app.services.content import PAGE_VOLUME, drop_content_refs, refresh_content_images
from app.services.pages import validate_page_path
from app.utils.auth import require_owner
from app.utils.errors import ApiError
from app.utils.time import iso

blp = Blueprint(
    "admin_pages", __name__, url_prefix="/api/v1/admin/pages", description="管理端页面"
)


def _page_payload(page: Page) -> dict:
    return {
        "id": page.id,
        "title": page.title,
        "path": page.path,
        "content_md": page.content_md,
        "sort": page.sort,
        "created_at": iso(page.created_at),
        "updated_at": iso(page.updated_at),
    }


@blp.route("")
class AdminPageList(MethodView):
    @blp.response(200, envelope_list(PageSchema))
    def get(self):
        require_owner()
        rows = Page.query.order_by(Page.sort.asc(), Page.id.asc()).all()
        return {"code": 0, "message": "ok", "data": [_page_payload(row) for row in rows]}

    @blp.arguments(PageWriteSchema)
    @blp.response(201, envelope(PageSchema))
    def post(self, payload):
        require_owner()
        path = validate_page_path(payload["path"])
        if Page.query.filter_by(path=path).first() is not None:
            raise ApiError(409, "页面路径已存在")
        page = Page(
            title=payload["title"].strip(),
            path=path,
            content_md=payload.get("content_md") or "",
            sort=payload.get("sort", 0),
        )
        db.session.add(page)
        db.session.flush()
        if page.content_md:
            refresh_content_images(page.content_md, PAGE_VOLUME, "page", page.id)
        db.session.commit()
        return {"code": 0, "message": "ok", "data": _page_payload(page)}


@blp.route("/order")
class AdminPageOrder(MethodView):
    @blp.arguments(PageOrderSchema)
    @blp.response(200, envelope(name="OkResponse"))
    def put(self, payload):
        require_owner()
        ids = payload["ids"]
        pages = {page.id: page for page in Page.query.filter(Page.id.in_(ids)).all()}
        if len(pages) != len(ids):
            raise ApiError(422, "排序中包含不存在的页面")
        for index, page_id in enumerate(ids):
            pages[page_id].sort = index
        db.session.commit()
        return {"code": 0, "message": "ok", "data": {"ok": True}}


@blp.route("/<int:page_id>")
class AdminPageItem(MethodView):
    @blp.response(200, envelope(PageSchema))
    def get(self, page_id):
        require_owner()
        page = db.session.get(Page, page_id)
        if page is None:
            raise ApiError(404, "页面不存在")
        return {"code": 0, "message": "ok", "data": _page_payload(page)}

    @blp.arguments(PageUpdateSchema)
    @blp.response(200, envelope(PageSchema))
    def patch(self, payload, page_id):
        require_owner()
        page = db.session.get(Page, page_id)
        if page is None:
            raise ApiError(404, "页面不存在")

        if "path" in payload:
            path = validate_page_path(payload["path"])
            duplicate = Page.query.filter(
                Page.path == path, Page.id != page.id
            ).first()
            if duplicate is not None:
                raise ApiError(409, "页面路径已存在")
            page.path = path
        if "title" in payload:
            page.title = payload["title"].strip()
        if "sort" in payload:
            page.sort = payload["sort"]
        if "content_md" in payload:
            page.content_md = payload["content_md"] or ""
            refresh_content_images(page.content_md, PAGE_VOLUME, "page", page.id)

        db.session.commit()
        return {"code": 0, "message": "ok", "data": _page_payload(page)}

    @blp.response(200, envelope(name="OkResponse"))
    def delete(self, page_id):
        require_owner()
        page = db.session.get(Page, page_id)
        if page is None:
            raise ApiError(404, "页面不存在")
        drop_content_refs("page", page.id)
        db.session.delete(page)
        db.session.commit()
        return {"code": 0, "message": "ok", "data": {"ok": True}}
