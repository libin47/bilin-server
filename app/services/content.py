from __future__ import annotations

import re
from datetime import datetime, timezone

from flask import current_app

from app.extensions import db
from app.models.image import Image, ImageRef
from app.services.access import ACCESS_TYPES, evaluate_access
from app.services.gallery import archive_image
from app.services.images import base_url
from app.utils.errors import ApiError

IMAGE_URL_RE = re.compile(
    r"https?://[^\s)\]\"'<>]+?/([0-9a-f]{64})\.(?:jpg|jpeg|png|webp|gif|avif)",
    re.IGNORECASE,
)

BLOG_VOLUME = "博客图片卷"
PAGE_VOLUME = "页面卷"
CATEGORY_VOLUME = "博客分类封面卷"


def parse_created_at(value, label: str = "创建时间") -> datetime | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ApiError(422, f"{label}格式不正确") from exc
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def validate_access(access_type: str, payload: dict | None) -> tuple[str, dict | None]:
    if access_type not in ACCESS_TYPES:
        raise ApiError(422, f"未知的权限类型：{access_type}")
    if access_type == "question":
        payload = payload or {}
        if not (payload.get("question") or "").strip():
            raise ApiError(422, "答题权限需要提供问题")
        answers = payload.get("answers")
        if not isinstance(answers, list) or not answers:
            raise ApiError(422, "答题权限需要提供答案列表")
    elif access_type == "specified":
        payload = payload or {}
        user_ids = payload.get("user_ids")
        if not isinstance(user_ids, list) or not user_ids:
            raise ApiError(422, "指定可见需要提供 user_ids")
    else:
        payload = None
    return access_type, payload


def collect_image_hashes(markdown: str) -> list[str]:
    if not markdown:
        return []
    allowed_hosts = {base_url()}
    configured = (current_app.config.get("IMAGE_BASE_URL") or "").rstrip("/")
    if configured:
        allowed_hosts.add(configured)
    hashes: list[str] = []
    for match in IMAGE_URL_RE.finditer(markdown):
        url = match.group(0)
        if not any(url.startswith(host) for host in allowed_hosts) and (
            "image.wind-watcher.cn" not in url
        ):
            continue
        digest = match.group(1).lower()
        if digest not in hashes:
            hashes.append(digest)
    return hashes


def content_image_meta(markdown: str) -> list[dict]:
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


def archive_markdown_images(
    markdown: str, volume_name: str, ref_type: str, ref_id: int
) -> int:
    count = 0
    for digest in collect_image_hashes(markdown):
        if archive_image(digest, volume_name, ref_type=ref_type, ref_id=ref_id):
            count += 1
    return count


def refresh_content_images(
    markdown: str, volume_name: str, ref_type: str, ref_id: int
) -> int:
    """重建正文图片引用登记（不移动卷，不删除文件）。"""
    ImageRef.query.filter_by(ref_type=ref_type, ref_id=ref_id).delete(
        synchronize_session=False
    )
    return archive_markdown_images(markdown, volume_name, ref_type, ref_id)


def drop_content_refs(ref_type: str, ref_id: int) -> None:
    ImageRef.query.filter_by(ref_type=ref_type, ref_id=ref_id).delete(
        synchronize_session=False
    )


def category_blog_count(category_id: int) -> int:
    from app.models.content import Blog

    return Blog.query.filter_by(category_id=category_id).count()


def blog_access(user, blog) -> dict:
    return evaluate_access(user, blog.access_type, blog.access_payload, "blog", blog.id)


def blog_footprint_brief(footprint) -> dict | None:
    if footprint is None:
        return None
    name = (
        footprint.title
        or footprint.tile_name
        or " ".join(item for item in (footprint.city, footprint.district) if item)
        or footprint.city
        or "未命名足迹"
    ).strip()
    return {
        "id": footprint.id,
        "name": name,
        "city": footprint.city,
        "district": footprint.district,
        "adcode": footprint.adcode,
        "title": footprint.title,
        "arrive_date": (
            footprint.arrive_date.isoformat() if footprint.arrive_date else None
        ),
        "leave_date": (
            footprint.leave_date.isoformat() if footprint.leave_date else None
        ),
    }


def blog_neighbors(blog) -> dict:
    from app.models.content import Blog

    base = Blog.query.filter(Blog.category_id == blog.category_id)
    ordered = base.order_by(Blog.created_at.asc(), Blog.id.asc()).all()
    ids = [row.id for row in ordered]
    index = ids.index(blog.id) if blog.id in ids else -1
    earlier = ordered[index - 1] if index > 0 else None
    later = ordered[index + 1] if 0 <= index < len(ordered) - 1 else None
    return {
        "prev_id": earlier.id if earlier else None,
        "next_id": later.id if later else None,
        "first_id": ordered[0].id if ordered else None,
        "last_id": ordered[-1].id if ordered else None,
        "position": index + 1 if index >= 0 else None,
        "total": len(ordered),
    }
