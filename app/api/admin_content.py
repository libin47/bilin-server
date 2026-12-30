from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint
from sqlalchemy import func

from app.extensions import db
from app.models.content import Blog, BlogCategory
from app.models.image import Image, ImageRef
from app.models.trip import Footprint
from app.schemas.common import envelope, envelope_list
from app.schemas.content import (
    AdminBlogListQuerySchema,
    AdminBlogListSchema,
    AdminBlogSchema,
    BlogCategorySchema,
    BlogCategoryWriteSchema,
    BlogDetailSchema,
    BlogUpdateSchema,
    BlogWriteSchema,
    CategoryDetailSchema,
)
from app.services.content import (
    CATEGORY_VOLUME,
    BLOG_VOLUME,
    blog_footprint_brief,
    drop_content_refs,
    parse_created_at,
    refresh_content_images,
    validate_access,
)
from app.services.gallery import archive_image
from app.services.images import image_meta, image_url, resolve_image_hash
from app.utils.auth import require_owner
from app.utils.errors import ApiError
from app.utils.time import iso, utcnow

blp = Blueprint(
    "admin_content",
    __name__,
    url_prefix="/api/v1/admin",
    description="管理端随笔与分类",
)


def _category_payload(category: BlogCategory, count: int) -> dict:
    cover = image_meta(category.cover_hash)
    return {
        "id": category.id,
        "name": category.name,
        "cover_url": cover["url"],
        "cover_color": cover["dominant_color"],
        "cover_lqip": cover["lqip"],
        "style": category.style,
        "blog_count": count,
        "created_at": iso(category.created_at),
    }


def _ensure_cover(cover_hash: str | None) -> str:
    return resolve_image_hash(cover_hash, "封面")


def _set_category_cover(category: BlogCategory, cover_hash: str | None) -> None:
    ImageRef.query.filter_by(ref_type="blog_category", ref_id=category.id).delete(
        synchronize_session=False
    )
    category.cover_hash = cover_hash or None
    if cover_hash:
        archive_image(
            cover_hash,
            CATEGORY_VOLUME,
            ref_type="blog_category",
            ref_id=category.id,
            slot="cover",
        )


def _ensure_footprint(footprint_id: int | None) -> None:
    if footprint_id is not None and db.session.get(Footprint, footprint_id) is None:
        raise ApiError(422, "关联的足迹不存在")


def _admin_blog_payload(blog: Blog) -> dict:
    footprint = (
        db.session.get(Footprint, blog.footprint_id) if blog.footprint_id else None
    )
    return {
        "id": blog.id,
        "title": blog.title,
        "category_id": blog.category_id,
        "category_name": blog.category.name if blog.category else None,
        "category": (
            {"id": blog.category.id, "name": blog.category.name}
            if blog.category
            else None
        ),
        "content_md": blog.content_md,
        "weather": blog.weather,
        "mood": blog.mood,
        "views": blog.views,
        "footprint_id": blog.footprint_id,
        "footprint": blog_footprint_brief(footprint),
        "access_type": blog.access_type,
        "access_payload": blog.access_payload,
        "restricted": False,
        "access": {"type": blog.access_type, "granted": True, "reason": "owner"},
        "created_at": iso(blog.created_at),
    }


@blp.route("/blog-categories")
class AdminCategoryList(MethodView):
    @blp.response(200, envelope_list(BlogCategorySchema))
    def get(self):
        require_owner()
        counts = dict(
            db.session.query(Blog.category_id, func.count(Blog.id))
            .group_by(Blog.category_id)
            .all()
        )
        rows = BlogCategory.query.order_by(BlogCategory.id.asc()).all()
        return {
            "code": 0,
            "message": "ok",
            "data": [_category_payload(row, counts.get(row.id, 0)) for row in rows],
        }

    @blp.arguments(BlogCategoryWriteSchema)
    @blp.response(201, envelope(BlogCategorySchema))
    def post(self, payload):
        require_owner()
        name = payload["name"].strip()
        if BlogCategory.query.filter_by(name=name).first() is not None:
            raise ApiError(409, "分类名称已存在")
        cover = _ensure_cover(payload.get("cover_hash"))
        category = BlogCategory(name=name, style=payload.get("style") or None)
        db.session.add(category)
        db.session.flush()
        _set_category_cover(category, cover)
        db.session.commit()
        return {"code": 0, "message": "ok", "data": _category_payload(category, 0)}


@blp.route("/blog-categories/<int:category_id>")
class AdminCategoryItem(MethodView):
    @blp.arguments(BlogCategoryWriteSchema)
    @blp.response(200, envelope(BlogCategorySchema))
    def patch(self, payload, category_id):
        require_owner()
        category = db.session.get(BlogCategory, category_id)
        if category is None:
            raise ApiError(404, "分类不存在")
        name = payload["name"].strip()
        duplicate = BlogCategory.query.filter(
            BlogCategory.name == name, BlogCategory.id != category.id
        ).first()
        if duplicate is not None:
            raise ApiError(409, "分类名称已存在")
        cover = _ensure_cover(payload.get("cover_hash"))
        category.name = name
        category.style = payload.get("style") or None
        _set_category_cover(category, cover)
        db.session.commit()
        count = Blog.query.filter_by(category_id=category.id).count()
        return {"code": 0, "message": "ok", "data": _category_payload(category, count)}

    @blp.response(200, envelope(name="OkResponse"))
    def delete(self, category_id):
        require_owner()
        category = db.session.get(BlogCategory, category_id)
        if category is None:
            raise ApiError(404, "分类不存在")
        if Blog.query.filter_by(category_id=category.id).count() > 0:
            raise ApiError(409, "分类下仍有随笔，无法删除")
        ImageRef.query.filter_by(ref_type="blog_category", ref_id=category.id).delete(
            synchronize_session=False
        )
        db.session.delete(category)
        db.session.commit()
        return {"code": 0, "message": "ok", "data": {"ok": True}}


@blp.route("/blogs")
class AdminBlogList(MethodView):
    @blp.arguments(AdminBlogListQuerySchema, location="query")
    @blp.response(200, envelope(AdminBlogListSchema))
    def get(self, query):
        require_owner()
        stmt = Blog.query
        if query["category_id"]:
            stmt = stmt.filter(Blog.category_id == query["category_id"])
        if query["footprint_id"]:
            stmt = stmt.filter(Blog.footprint_id == query["footprint_id"])
        stmt = stmt.order_by(Blog.created_at.desc(), Blog.id.desc())
        total = stmt.count()
        rows = (
            stmt.offset((query["page"] - 1) * query["page_size"])
            .limit(query["page_size"])
            .all()
        )
        return {
            "code": 0,
            "message": "ok",
            "data": {
                "items": [_admin_blog_payload(row) for row in rows],
                "page": query["page"],
                "page_size": query["page_size"],
                "total": total,
            },
        }

    @blp.arguments(BlogWriteSchema)
    @blp.response(201, envelope(AdminBlogSchema))
    def post(self, payload):
        require_owner()
        category = db.session.get(BlogCategory, payload["category_id"])
        if category is None:
            raise ApiError(404, "分类不存在")
        access_type, access_payload = validate_access(
            payload["access_type"], payload.get("access_payload")
        )
        _ensure_footprint(payload.get("footprint_id"))
        blog = Blog(
            title=payload["title"].strip(),
            category_id=category.id,
            content_md=payload.get("content_md") or "",
            weather=payload.get("weather"),
            mood=payload.get("mood"),
            footprint_id=payload.get("footprint_id"),
            access_type=access_type,
            access_payload=access_payload,
            created_at=parse_created_at(payload.get("created_at")) or utcnow(),
        )
        db.session.add(blog)
        db.session.flush()
        content = payload.get("content_md") or ""
        if content:
            refresh_content_images(content, BLOG_VOLUME, "blog", blog.id)
        db.session.commit()
        return {"code": 0, "message": "ok", "data": _admin_blog_payload(blog)}


@blp.route("/blogs/<int:blog_id>")
class AdminBlogItem(MethodView):
    @blp.response(200, envelope(AdminBlogSchema))
    def get(self, blog_id):
        require_owner()
        blog = db.session.get(Blog, blog_id)
        if blog is None:
            raise ApiError(404, "随笔不存在")
        return {"code": 0, "message": "ok", "data": _admin_blog_payload(blog)}

    @blp.arguments(BlogUpdateSchema)
    @blp.response(200, envelope(AdminBlogSchema))
    def patch(self, payload, blog_id):
        require_owner()
        blog = db.session.get(Blog, blog_id)
        if blog is None:
            raise ApiError(404, "随笔不存在")

        if "category_id" in payload:
            category = db.session.get(BlogCategory, payload["category_id"])
            if category is None:
                raise ApiError(404, "分类不存在")
            blog.category_id = category.id
        if "title" in payload:
            blog.title = payload["title"].strip()
        if "weather" in payload:
            blog.weather = payload["weather"]
        if "mood" in payload:
            blog.mood = payload["mood"]
        if "footprint_id" in payload:
            _ensure_footprint(payload["footprint_id"])
            blog.footprint_id = payload["footprint_id"]
        if "created_at" in payload:
            created_at = parse_created_at(payload["created_at"])
            if created_at is None:
                raise ApiError(422, "创建时间不能为空")
            blog.created_at = created_at

        if "access_type" in payload or "access_payload" in payload:
            access_type, access_payload = validate_access(
                payload.get("access_type", blog.access_type),
                payload.get("access_payload", blog.access_payload),
            )
            blog.access_type = access_type
            blog.access_payload = access_payload

        if "content_md" in payload:
            blog.content_md = payload["content_md"] or ""
            refresh_content_images(blog.content_md, BLOG_VOLUME, "blog", blog.id)

        db.session.commit()
        return {"code": 0, "message": "ok", "data": _admin_blog_payload(blog)}

    @blp.response(200, envelope(name="OkResponse"))
    def delete(self, blog_id):
        require_owner()
        blog = db.session.get(Blog, blog_id)
        if blog is None:
            raise ApiError(404, "随笔不存在")
        drop_content_refs("blog", blog.id)
        db.session.delete(blog)
        db.session.commit()
        return {"code": 0, "message": "ok", "data": {"ok": True}}
