from __future__ import annotations

from datetime import datetime

from flask.views import MethodView
from flask_smorest import Blueprint
from sqlalchemy import func

from app.extensions import db
from app.models.content import Blog, BlogCategory
from app.models.image import Image
from app.models.trip import Footprint
from app.schemas.common import envelope, envelope_list
from app.schemas.content import (
    BlogCategorySchema,
    BlogDetailSchema,
    BlogListQuerySchema,
    BlogListSchema,
    BlogStatsSchema,
    CategoryDetailSchema,
    TimelineSchema,
)
from app.services.content import (
    blog_access,
    blog_footprint_brief,
    blog_neighbors,
    collect_image_hashes,
)
from app.services.images import image_meta, image_url
from app.utils.auth import viewer
from app.utils.errors import ApiError
from app.utils.time import iso

blp = Blueprint("blog", __name__, url_prefix="/api/v1", description="博客")


def _meta(blog: Blog, user) -> dict:
    access = blog_access(user, blog)
    return {
        "id": blog.id,
        "title": blog.title,
        "category_id": blog.category_id,
        "category_name": blog.category.name if blog.category else None,
        "weather": blog.weather,
        "mood": blog.mood,
        "views": blog.views,
        "restricted": not access["granted"],
        "created_at": iso(blog.created_at),
    }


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


def _is_owner(user) -> bool:
    return user is not None and user.role == "owner"


def _content_image_meta(markdown: str) -> list[dict]:
    """正文引用图片的宽高：供前端分页时在图片加载前预留准确高度。"""
    hashes = collect_image_hashes(markdown)
    if not hashes:
        return []
    rows = Image.query.filter(Image.hash.in_(hashes)).all()
    by_hash = {row.hash: row for row in rows}
    return [
        {
            "hash": digest,
            "width": by_hash[digest].width,
            "height": by_hash[digest].height,
            "dominant_color": by_hash[digest].dominant_color,
            "lqip": by_hash[digest].lqip,
        }
        for digest in hashes
        if digest in by_hash
    ]


def _time_range(year: int | None, month: int | None):
    if year is None:
        return None
    if month:
        start = datetime(year, month, 1)
        end = datetime(year + 1, 1, 1) if month == 12 else datetime(year, month + 1, 1)
    else:
        start = datetime(year, 1, 1)
        end = datetime(year + 1, 1, 1)
    return start, end


@blp.route("/blog/categories")
class CategoryList(MethodView):
    @blp.response(200, envelope_list(BlogCategorySchema))
    def get(self):
        """分类书架：每个分类的封面与随笔数量。"""
        user = viewer()
        stmt = db.session.query(Blog.category_id, func.count(Blog.id))
        if not _is_owner(user):
            stmt = stmt.filter(Blog.access_type != "hidden")
        counts = dict(stmt.group_by(Blog.category_id).all())
        rows = BlogCategory.query.order_by(BlogCategory.id.asc()).all()
        data = [_category_payload(row, counts.get(row.id, 0)) for row in rows]
        return {"code": 0, "message": "ok", "data": data}


@blp.route("/blog/categories/<int:category_id>")
class CategoryDetail(MethodView):
    @blp.response(200, envelope(CategoryDetailSchema))
    def get(self, category_id):
        """分类书页：分类信息 + 目录（随笔元信息，正文按权限返回）。"""
        category = db.session.get(BlogCategory, category_id)
        if category is None:
            raise ApiError(404, "分类不存在")
        user = viewer()
        stmt = Blog.query.filter_by(category_id=category.id)
        if not _is_owner(user):
            stmt = stmt.filter(Blog.access_type != "hidden")
        blogs = stmt.order_by(Blog.created_at.desc()).all()
        count = len(blogs)
        return {
            "code": 0,
            "message": "ok",
            "data": {
                "category": _category_payload(category, count),
                "blogs": [_meta(blog, user) for blog in blogs],
            },
        }


@blp.route("/blogs")
class BlogList(MethodView):
    @blp.arguments(BlogListQuerySchema, location="query")
    @blp.response(200, envelope(BlogListSchema))
    def get(self, query):
        """随笔目录：支持分类、时间段、足迹筛选。"""
        user = viewer()
        stmt = Blog.query
        if not _is_owner(user):
            stmt = stmt.filter(Blog.access_type != "hidden")
        if query["category_id"]:
            stmt = stmt.filter(Blog.category_id == query["category_id"])
        if query["footprint_id"]:
            stmt = stmt.filter(Blog.footprint_id == query["footprint_id"])
        time_range = _time_range(query["year"], query["month"])
        if time_range:
            stmt = stmt.filter(
                Blog.created_at >= time_range[0], Blog.created_at < time_range[1]
            )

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
                "items": [_meta(blog, user) for blog in rows],
                "page": query["page"],
                "page_size": query["page_size"],
                "total": total,
            },
        }


@blp.route("/blogs/stats")
class BlogStats(MethodView):
    @blp.response(200, envelope(BlogStatsSchema))
    def get(self):
        """按分类与月份统计随笔数量。"""
        user = viewer()
        base = Blog.query
        if not _is_owner(user):
            base = base.filter(Blog.access_type != "hidden")
        total = base.count()
        category_counts = dict(
            base.with_entities(Blog.category_id, func.count(Blog.id))
            .group_by(Blog.category_id)
            .all()
        )
        categories = BlogCategory.query.order_by(BlogCategory.id.asc()).all()
        by_month_rows = (
            base.with_entities(
                func.strftime("%Y-%m", Blog.created_at), func.count(Blog.id)
            )
            .group_by(func.strftime("%Y-%m", Blog.created_at))
            .order_by(func.strftime("%Y-%m", Blog.created_at).desc())
            .all()
        )
        return {
            "code": 0,
            "message": "ok",
            "data": {
                "total": total,
                "by_category": [
                    {
                        "key": str(category.id),
                        "label": category.name,
                        "count": category_counts.get(category.id, 0),
                    }
                    for category in categories
                ],
                "by_month": [
                    {"key": row[0], "label": row[0], "count": row[1]}
                    for row in by_month_rows
                ],
            },
        }


@blp.route("/blogs/<int:blog_id>")
class BlogDetail(MethodView):
    @blp.response(200, envelope(BlogDetailSchema))
    def get(self, blog_id):
        """随笔详情：命中权限时返回正文，否则返回 access 说明与问题文本。"""
        blog = db.session.get(Blog, blog_id)
        if blog is None:
            raise ApiError(404, "随笔不存在")
        user = viewer()
        access = blog_access(user, blog)
        if blog.access_type == "hidden" and not _is_owner(user):
            raise ApiError(404, "随笔不存在")

        blog.views += 1
        db.session.commit()

        footprint = (
            db.session.get(Footprint, blog.footprint_id)
            if blog.footprint_id
            else None
        )
        payload = _meta(blog, user)
        payload.update(
            {
                "content_md": blog.content_md if access["granted"] else None,
                "images": (
                    _content_image_meta(blog.content_md or "")
                    if access["granted"]
                    else []
                ),
                "access": access,
                "footprint_id": blog.footprint_id,
                "footprint": blog_footprint_brief(footprint),
                "category": (
                    {
                        "id": blog.category.id,
                        "name": blog.category.name,
                        "cover_url": image_meta(blog.category.cover_hash)["url"],
                        "cover_color": image_meta(blog.category.cover_hash)["dominant_color"],
                        "cover_lqip": image_meta(blog.category.cover_hash)["lqip"],
                        "style": blog.category.style,
                    }
                    if blog.category
                    else None
                ),
            }
        )
        payload.update(blog_neighbors(blog))
        return {"code": 0, "message": "ok", "data": payload}


@blp.route("/blog/timeline")
class Timeline(MethodView):
    @blp.response(200, envelope(TimelineSchema))
    def get(self):
        """时间线：按时间倒序返回标题与分类，受限内容只给元信息。"""
        user = viewer()
        stmt = Blog.query
        if not _is_owner(user):
            stmt = stmt.filter(Blog.access_type != "hidden")
        rows = stmt.order_by(Blog.created_at.desc(), Blog.id.desc()).limit(500).all()
        items = [
            {
                "id": blog.id,
                "title": blog.title,
                "category_id": blog.category_id,
                "category_name": blog.category.name if blog.category else None,
                "restricted": not blog_access(user, blog)["granted"],
                "created_at": iso(blog.created_at),
            }
            for blog in rows
        ]
        return {"code": 0, "message": "ok", "data": {"items": items}}
