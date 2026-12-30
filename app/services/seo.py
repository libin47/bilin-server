from __future__ import annotations

from datetime import datetime
from xml.sax.saxutils import escape

from flask import current_app

from app.extensions import db
from app.models.album import Album, Volume
from app.models.content import Blog, BlogCategory, Page
from app.models.game import Game
from app.models.trip import Footprint, Trip
from app.services.pages import RESERVED_PATHS

# 公开静态页（不含 search/login/register 等工具与私有页面）
STATIC_PATHS = (
    "/",
    "/shuoshuo",
    "/blog",
    "/blog/timeline",
    "/albums",
    "/games",
    "/footprints",
    "/collections",
    "/sites",
    "/time-machine",
    "/friends",
    "/about",
)

ROBOTS_DISALLOW = (
    "/admin",
    "/api/",
    "/login",
    "/register",
    "/reset-password",
    "/search",
)


def site_base_url() -> str:
    return (current_app.config.get("FRONTEND_ORIGIN") or "").rstrip("/")


def _lastmod(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.strftime("%Y-%m-%d")


def sitemap_entries() -> list[dict]:
    """汇总可公开索引的前端页面，排除受限内容、系统相册/卷与保留路径。"""
    entries: list[dict] = [{"path": path, "lastmod": None} for path in STATIC_PATHS]

    for category in BlogCategory.query.order_by(BlogCategory.id.asc()).all():
        entries.append(
            {
                "path": f"/blog/{category.id}",
                "lastmod": _lastmod(category.updated_at),
            }
        )

    for blog in (
        Blog.query.filter(Blog.access_type == "public")
        .order_by(Blog.id.asc())
        .all()
    ):
        entries.append(
            {
                "path": f"/blog/{blog.category_id}/{blog.id}",
                "lastmod": _lastmod(blog.updated_at),
            }
        )

    for album in Album.query.filter(Album.is_system.is_(False)).all():
        entries.append(
            {
                "path": f"/albums/{album.id}",
                "lastmod": _lastmod(album.updated_at),
            }
        )

    volume_rows = (
        db.session.query(Volume)
        .join(Album, Volume.album_id == Album.id)
        .filter(
            Album.is_system.is_(False),
            Volume.is_system.is_(False),
            Volume.access_type == "public",
        )
        .order_by(Volume.id.asc())
        .all()
    )
    for volume in volume_rows:
        entries.append(
            {
                "path": f"/albums/{volume.album_id}/{volume.id}",
                "lastmod": _lastmod(volume.updated_at),
            }
        )

    for game in Game.query.order_by(Game.id.asc()).all():
        entries.append(
            {"path": f"/games/{game.id}", "lastmod": _lastmod(game.updated_at)}
        )

    for footprint in Footprint.query.order_by(Footprint.id.asc()).all():
        entries.append(
            {
                "path": f"/footprints/{footprint.id}",
                "lastmod": _lastmod(footprint.updated_at),
            }
        )

    for trip in Trip.query.order_by(Trip.id.asc()).all():
        entries.append(
            {"path": f"/trips/{trip.id}", "lastmod": _lastmod(trip.updated_at)}
        )

    for page in Page.query.order_by(Page.id.asc()).all():
        path = (page.path or "").strip().lower()
        if not path or path in RESERVED_PATHS:
            continue
        entries.append({"path": f"/about/{path}", "lastmod": _lastmod(page.updated_at)})

    return entries


def build_sitemap() -> str:
    base = site_base_url()
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for entry in sitemap_entries():
        loc = escape(f"{base}{entry['path']}")
        lines.append("  <url>")
        lines.append(f"    <loc>{loc}</loc>")
        if entry["lastmod"]:
            lines.append(f"    <lastmod>{entry['lastmod']}</lastmod>")
        lines.append("  </url>")
    lines.append("</urlset>")
    return "\n".join(lines) + "\n"


def build_robots() -> str:
    lines = ["User-agent: *", "Allow: /"]
    lines.extend(f"Disallow: {path}" for path in ROBOTS_DISALLOW)
    lines.append("")
    lines.append(f"Sitemap: {site_base_url()}/sitemap.xml")
    return "\n".join(lines) + "\n"
