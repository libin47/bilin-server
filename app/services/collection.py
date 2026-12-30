from __future__ import annotations

from urllib.parse import urlparse

from app.extensions import db
from app.models.collection import Collection, Site
from app.models.image import ImageRef
from app.services.gallery import archive_image
from app.services.images import image_meta, image_url, resolve_image_hash
from app.utils.errors import ApiError
from app.utils.time import iso

COLLECTION_VOLUME = "收藏卷"
SITE_VOLUME = "站点卷"

KINDS = {
    "collection": {"model": Collection, "volume": COLLECTION_VOLUME, "label": "收藏"},
    "site": {"model": Site, "volume": SITE_VOLUME, "label": "站点"},
}

MAX_NAME_LENGTH = 120
MAX_URL_LENGTH = 500
MAX_DESCRIPTION_LENGTH = 500
MAX_TAGS = 16


def _kind(kind: str) -> dict:
    cfg = KINDS.get(kind)
    if cfg is None:
        raise ApiError(404, "未知的模块类型")
    return cfg


def normalize_tags(raw) -> list[str]:
    tags: list[str] = []
    for item in raw or []:
        tag = str(item).strip()
        if tag and tag not in tags:
            tags.append(tag[:32])
    return tags[:MAX_TAGS]


def validate_url(raw, label: str = "链接") -> str:
    url = (raw or "").strip()
    if not url:
        raise ApiError(422, f"{label}不能为空")
    if len(url) > MAX_URL_LENGTH:
        raise ApiError(422, f"{label}不能超过 {MAX_URL_LENGTH} 个字符")
    if any(ch.isspace() for ch in url):
        raise ApiError(422, f"{label}不能包含空白字符")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ApiError(422, f"{label}必须是有效的 http(s) 地址")
    return url


def normalize_description(raw) -> str:
    text = (raw or "").strip()
    if len(text) > MAX_DESCRIPTION_LENGTH:
        raise ApiError(422, f"描述不能超过 {MAX_DESCRIPTION_LENGTH} 个字符")
    return text


def item_payload(row, *, admin: bool = False) -> dict:
    cover = image_meta(row.cover_hash)
    payload = {
        "id": row.id,
        "name": row.name,
        "tags": list(row.tags or []),
        "description": row.description or "",
        "url": row.url,
        "cover_url": cover["url"],
        "cover_color": cover["dominant_color"],
        "cover_lqip": cover["lqip"],
        "created_at": iso(row.created_at),
        "updated_at": iso(row.updated_at),
    }
    if admin:
        payload["cover_hash"] = row.cover_hash
    return payload


def _sync_cover(kind: str, row) -> None:
    ImageRef.query.filter_by(ref_type=kind, ref_id=row.id).delete(
        synchronize_session=False
    )
    if row.cover_hash:
        archive_image(
            row.cover_hash,
            _kind(kind)["volume"],
            ref_type=kind,
            ref_id=row.id,
            slot="cover",
        )
    db.session.flush()


def tag_counts(kind: str) -> list[dict]:
    counts: dict[str, int] = {}
    for row in _kind(kind)["model"].query.all():
        for tag in row.tags or []:
            counts[tag] = counts.get(tag, 0) + 1
    return [
        {"tag": tag, "count": count}
        for tag, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    ]


def list_items(
    kind: str,
    *,
    tag: str | None = None,
    q: str | None = None,
    page: int = 1,
    page_size: int = 12,
) -> dict:
    rows = (
        _kind(kind)["model"]
        .query.order_by(
            _kind(kind)["model"].created_at.desc(),
            _kind(kind)["model"].id.desc(),
        )
        .all()
    )
    tags = tag_counts(kind)
    if tag:
        target = tag.strip()
        rows = [row for row in rows if target in (row.tags or [])]
    keyword = (q or "").strip().lower()
    if keyword:
        rows = [
            row
            for row in rows
            if keyword in (row.name or "").lower()
            or keyword in (row.description or "").lower()
            or keyword in (row.url or "").lower()
            or any(keyword in (item or "").lower() for item in (row.tags or []))
        ]
    total = len(rows)
    start = (page - 1) * page_size
    page_rows = rows[start : start + page_size]
    return {
        "items": [item_payload(row) for row in page_rows],
        "page": page,
        "page_size": page_size,
        "total": total,
        "has_more": page * page_size < total,
        "tags": tags,
    }


def latest_items(kind: str, limit: int = 4) -> list[dict]:
    model = _kind(kind)["model"]
    rows = (
        model.query.order_by(model.created_at.desc(), model.id.desc())
        .limit(limit)
        .all()
    )
    return [item_payload(row) for row in rows]


def create_item(kind: str, payload: dict):
    cfg = _kind(kind)
    name = (payload.get("name") or "").strip()
    if not name:
        raise ApiError(422, "名称不能为空")
    if len(name) > MAX_NAME_LENGTH:
        raise ApiError(422, f"名称不能超过 {MAX_NAME_LENGTH} 个字符")
    cover = payload.get("cover_hash")
    row = cfg["model"](
        name=name,
        tags=normalize_tags(payload.get("tags")),
        description=normalize_description(payload.get("description")),
        url=validate_url(payload.get("url")),
        cover_hash=resolve_image_hash(cover, "封面") or None if cover else None,
    )
    db.session.add(row)
    db.session.flush()
    _sync_cover(kind, row)
    db.session.commit()
    return row


def update_item(kind: str, row, payload: dict):
    if "name" in payload:
        name = (payload.get("name") or "").strip()
        if not name:
            raise ApiError(422, "名称不能为空")
        if len(name) > MAX_NAME_LENGTH:
            raise ApiError(422, f"名称不能超过 {MAX_NAME_LENGTH} 个字符")
        row.name = name
    if "tags" in payload:
        row.tags = normalize_tags(payload.get("tags"))
    if "description" in payload:
        row.description = normalize_description(payload.get("description"))
    if "url" in payload:
        row.url = validate_url(payload.get("url"))
    if "cover_hash" in payload:
        cover = payload.get("cover_hash")
        row.cover_hash = resolve_image_hash(cover, "封面") or None if cover else None
    _sync_cover(kind, row)
    db.session.commit()
    return row


def delete_item(kind: str, row) -> None:
    ImageRef.query.filter_by(ref_type=kind, ref_id=row.id).delete(
        synchronize_session=False
    )
    db.session.delete(row)
    db.session.commit()
