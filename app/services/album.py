from __future__ import annotations

from datetime import date as date_cls

from sqlalchemy import func
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models.album import Album, Volume, VolumeImage
from app.models.image import Image, ImageRef
from app.services.access import evaluate_access
from app.services.gallery import archive_image
from app.services.images import (
    EMPTY_IMAGE_META,
    base_url,
    image_meta,
    image_meta_map,
    image_url,
    original_url,
    resolve_image_hash,
    serialize_image,
)
from app.utils.errors import ApiError
from app.utils.time import iso, utcnow

ALBUM_COVER_VOLUME = "相册封面卷"


def ensure_image_exists(cover_hash: str | None) -> str:
    return resolve_image_hash(cover_hash, "封面")


def set_cover(owner, ref_type: str, cover_hash: str | None) -> None:
    """写入册/卷封面：清空旧引用，命中时归档进「相册封面卷」。"""
    ImageRef.query.filter_by(ref_type=ref_type, ref_id=owner.id).delete(
        synchronize_session=False
    )
    owner.cover_hash = cover_hash or None
    if cover_hash:
        archive_image(
            cover_hash,
            ALBUM_COVER_VOLUME,
            ref_type=ref_type,
            ref_id=owner.id,
            slot="cover",
        )


def image_counts(volume_ids: list[int]) -> dict[int, int]:
    if not volume_ids:
        return {}
    rows = (
        db.session.query(VolumeImage.volume_id, func.count(VolumeImage.id))
        .filter(
            VolumeImage.volume_id.in_(volume_ids),
            VolumeImage.image_id.isnot(None),
        )
        .group_by(VolumeImage.volume_id)
        .all()
    )
    return {volume_id: count for volume_id, count in rows}


def album_image_counts(
    album_ids: list[int], exclude_hidden: bool = False
) -> dict[int, int]:
    if not album_ids:
        return {}
    stmt = (
        db.session.query(Volume.album_id, func.count(VolumeImage.id))
        .join(VolumeImage, VolumeImage.volume_id == Volume.id)
        .filter(
            Volume.album_id.in_(album_ids),
            VolumeImage.image_id.isnot(None),
        )
    )
    if exclude_hidden:
        stmt = stmt.filter(Volume.access_type != "hidden")
    rows = stmt.group_by(Volume.album_id).all()
    return {album_id: count for album_id, count in rows}


def album_cover_hash(album: Album) -> str | None:
    if album.cover_hash:
        return album.cover_hash
    row = (
        db.session.query(Volume.cover_hash)
        .filter(Volume.album_id == album.id, Volume.cover_hash.isnot(None))
        .order_by(Volume.id.asc())
        .first()
    )
    return row[0] if row else None


def album_cover_url(album: Album) -> str | None:
    return image_url(album_cover_hash(album))


def volume_cover_hash(volume: Volume) -> str | None:
    """封面优先用卷封面，未设置时回退到卷内首张图片。"""
    if volume.cover_hash:
        return volume.cover_hash
    row = (
        db.session.query(Image.hash)
        .join(VolumeImage, VolumeImage.image_id == Image.id)
        .filter(VolumeImage.volume_id == volume.id)
        .order_by(VolumeImage.sort.asc(), VolumeImage.id.asc())
        .first()
    )
    return row[0] if row else None


def volume_cover_url(volume: Volume) -> str | None:
    return image_url(volume_cover_hash(volume))


def volume_preview_urls(volume: Volume, limit: int = 3) -> list[str]:
    return [
        item["url"]
        for item in volume_preview_items(volume, limit)
        if item["url"]
    ]


def volume_preview_items(
    volume: Volume, limit: int = 3, host: str | None = None
) -> list[dict]:
    host = (host or base_url()).rstrip("/")
    rows = (
        db.session.query(
            Image.hash, Image.ext, Image.dominant_color, Image.lqip
        )
        .join(VolumeImage, VolumeImage.image_id == Image.id)
        .filter(VolumeImage.volume_id == volume.id)
        .order_by(VolumeImage.sort.asc(), VolumeImage.id.asc())
        .limit(limit)
        .all()
    )
    return [
        {
            "url": original_url(digest, ext, host=host),
            "dominant_color": dominant_color,
            "lqip": lqip,
        }
        for digest, ext, dominant_color, lqip in rows
    ]


def volume_preview_items_map(
    volumes: list[Volume], limit: int = 3, host: str | None = None
) -> dict[int, list[dict]]:
    """批量返回多个卷的前几张图片，使用窗口函数限制每个卷的条数。"""
    volume_ids = [volume.id for volume in volumes]
    if not volume_ids:
        return {}
    host = (host or base_url()).rstrip("/")
    row_number = func.row_number().over(
        partition_by=VolumeImage.volume_id,
        order_by=(VolumeImage.sort.asc(), VolumeImage.id.asc()),
    ).label("rn")
    ranked = (
        db.session.query(
            VolumeImage.volume_id.label("volume_id"),
            Image.hash.label("hash"),
            Image.ext.label("ext"),
            Image.dominant_color.label("dominant_color"),
            Image.lqip.label("lqip"),
            row_number,
        )
        .join(Image, Image.id == VolumeImage.image_id)
        .filter(
            VolumeImage.volume_id.in_(volume_ids),
            VolumeImage.image_id.isnot(None),
        )
        .subquery()
    )
    rows = (
        db.session.query(
            ranked.c.volume_id,
            ranked.c.hash,
            ranked.c.ext,
            ranked.c.dominant_color,
            ranked.c.lqip,
        )
        .filter(ranked.c.rn <= limit)
        .order_by(ranked.c.volume_id.asc(), ranked.c.rn.asc())
        .all()
    )
    result: dict[int, list[dict]] = {volume_id: [] for volume_id in volume_ids}
    for volume_id, digest, ext, dominant_color, lqip in rows:
        result[volume_id].append(
            {
                "url": original_url(digest, ext, host=host),
                "dominant_color": dominant_color,
                "lqip": lqip,
            }
        )
    return result


def volume_cover_meta_map(
    volumes: list[Volume], host: str | None = None
) -> dict[int, dict]:
    """批量解析卷封面元数据：优先卷封面，否则回退到卷内首图。"""
    if not volumes:
        return {}
    host = (host or base_url()).rstrip("/")
    explicit = {volume.cover_hash for volume in volumes if volume.cover_hash}
    meta_by_hash = image_meta_map(list(explicit), host=host)
    missing = [volume for volume in volumes if not volume.cover_hash]
    fallback_previews = volume_preview_items_map(missing, limit=1, host=host)
    result: dict[int, dict] = {}
    for volume in volumes:
        if volume.cover_hash:
            result[volume.id] = meta_by_hash.get(volume.cover_hash) or EMPTY_IMAGE_META
        else:
            previews = fallback_previews.get(volume.id) or []
            result[volume.id] = previews[0] if previews else EMPTY_IMAGE_META
    return result


def album_payload(
    album: Album,
    volume_count: int,
    image_count: int = 0,
    *,
    cover_meta: dict | None = None,
) -> dict:
    meta = cover_meta if cover_meta is not None else image_meta(album_cover_hash(album))
    return {
        "id": album.id,
        "name": album.name,
        "description": album.description,
        "cover_hash": album.cover_hash,
        "cover_url": meta["url"],
        "cover_color": meta["dominant_color"],
        "cover_lqip": meta["lqip"],
        "volume_count": volume_count,
        "image_count": image_count,
        "is_system": album.is_system,
        "created_at": iso(album.created_at),
        "updated_at": iso(album.updated_at),
    }


def album_payloads(
    albums: list[Album], volume_counts: dict[int, int], image_counts: dict[int, int]
) -> list[dict]:
    """批量构造相册册信息，避免逐册查询封面图。"""
    if not albums:
        return []
    host = base_url().rstrip("/")
    explicit = {album.cover_hash for album in albums if album.cover_hash}
    explicit_meta = image_meta_map(list(explicit), host=host)
    fallback_hashes: dict[int, str | None] = {}
    missing = [album for album in albums if not album.cover_hash]
    if missing:
        rows = (
            db.session.query(Volume.album_id, Volume.cover_hash)
            .filter(
                Volume.album_id.in_([album.id for album in missing]),
                Volume.cover_hash.isnot(None),
            )
            .order_by(Volume.album_id.asc(), Volume.id.asc())
            .all()
        )
        for album_id, cover_hash in rows:
            fallback_hashes.setdefault(album_id, cover_hash)
        missing_hashes = {h for h in fallback_hashes.values() if h}
        explicit_meta.update(image_meta_map(list(missing_hashes), host=host))
    result = []
    for album in albums:
        cover_hash = album.cover_hash or fallback_hashes.get(album.id)
        meta = explicit_meta.get(cover_hash) if cover_hash else None
        result.append(
            album_payload(
                album,
                volume_counts.get(album.id, 0),
                image_counts.get(album.id, 0),
                cover_meta=meta or EMPTY_IMAGE_META,
            )
        )
    return result


def volume_payload(
    volume: Volume,
    user,
    image_count: int | None = None,
    *,
    cover_meta: dict | None = None,
    preview_items: list[dict] | None = None,
    host: str | None = None,
) -> dict:
    access = evaluate_access(
        user, volume.access_type, volume.access_payload, "volume", volume.id
    )
    if image_count is None:
        image_count = VolumeImage.query.filter(
            VolumeImage.volume_id == volume.id,
            VolumeImage.image_id.isnot(None),
        ).count()
    granted = access["granted"]
    if not granted:
        cover = EMPTY_IMAGE_META
        previews: list[dict] = []
    else:
        cover = (
            cover_meta
            if cover_meta is not None
            else image_meta(volume_cover_hash(volume), host=host)
        )
        previews = (
            preview_items
            if preview_items is not None
            else volume_preview_items(volume, host=host)
        )
    return {
        "id": volume.id,
        "album_id": volume.album_id,
        "album_name": volume.album.name if volume.album else None,
        "name": volume.name,
        "description": volume.description,
        "cover_hash": volume.cover_hash,
        "cover_url": cover["url"],
        "cover_color": cover["dominant_color"],
        "cover_lqip": cover["lqip"],
        "preview_urls": [item["url"] for item in previews if item.get("url")],
        "preview_items": previews,
        "views": volume.views,
        "image_count": image_count,
        "access_type": volume.access_type,
        "restricted": not granted,
        "created_at": iso(volume.created_at),
        "updated_at": iso(volume.updated_at),
    }


def volume_payloads(
    volumes: list[Volume],
    user,
    counts: dict[int, int] | None = None,
) -> list[dict]:
    """批量构造卷信息，合并封面、预览与图片元数据查询。"""
    if not volumes:
        return []
    host = base_url().rstrip("/")
    covers = volume_cover_meta_map(volumes, host=host)
    previews = volume_preview_items_map(volumes, limit=3, host=host)
    counts = counts or {}
    return [
        volume_payload(
            volume,
            user,
            counts.get(volume.id, 0),
            cover_meta=covers.get(volume.id),
            preview_items=previews.get(volume.id, []),
            host=host,
        )
        for volume in volumes
    ]


def volume_neighbors(volume: Volume) -> dict:
    base = Volume.query.filter(Volume.album_id == volume.album_id)
    ordered = base.order_by(Volume.id.asc()).all()
    ids = [row.id for row in ordered]
    index = ids.index(volume.id) if volume.id in ids else -1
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


def serialize_volume_item(row: VolumeImage, host: str | None = None) -> dict:
    photo_date = row.photo_date
    if photo_date is None and row.created_at is not None:
        photo_date = row.created_at.date()
    base = {
        "id": row.id,
        "image_id": row.image_id,
        "description": row.description or None,
        "date": photo_date.isoformat() if photo_date else None,
        "sort": row.sort,
    }
    if row.image is not None:
        payload = serialize_image(row.image, host=host, include_exif=True)
        payload.update(base)
        return payload
    payload = {
        "hash": None,
        "ext": None,
        "mime": None,
        "size": None,
        "width": None,
        "height": None,
        "url": None,
        "thumb200": None,
        "thumb400": None,
        "dominant_color": None,
        "lqip": None,
        "exif": None,
    }
    payload.update(base)
    return payload


def volume_items(volume: Volume) -> list[dict]:
    rows = (
        VolumeImage.query.options(joinedload(VolumeImage.image))
        .filter_by(volume_id=volume.id)
        .order_by(VolumeImage.sort.asc(), VolumeImage.id.asc())
        .all()
    )
    host = base_url().rstrip("/")
    return [serialize_volume_item(item, host=host) for item in rows]


def volume_detail_payload(volume: Volume, user) -> dict:
    access = evaluate_access(
        user, volume.access_type, volume.access_payload, "volume", volume.id
    )
    payload = volume_payload(volume, user)
    payload.update(
        {
            "album": (
                {"id": volume.album.id, "name": volume.album.name}
                if volume.album
                else None
            ),
            "access": access,
            "items": volume_items(volume) if access["granted"] else [],
        }
    )
    payload.update(volume_neighbors(volume))
    return payload


def _parse_item_date(value, fallback: date_cls) -> date_cls:
    if value is None:
        return fallback
    text = str(value).strip()[:10]
    if not text:
        return fallback
    try:
        return date_cls.fromisoformat(text)
    except ValueError as exc:
        raise ApiError(422, "日期格式应为 YYYY-MM-DD") from exc


def apply_volume_items(volume: Volume, items: list[dict], cover_hash=None) -> None:
    """用给定顺序重建卷内条目清单（图片或纯文字便笺）；封面只能从图片中选取。"""
    existing = {
        row.image_id: row for row in volume.images if row.image_id is not None
    }
    ordered: list[dict] = []
    seen: set[int] = set()
    for raw in items:
        image_id = raw.get("image_id")
        description = (raw.get("description") or "").strip() or None
        raw_date = raw.get("date")
        if image_id is None:
            if not description:
                continue
            ordered.append(
                {
                    "image_id": None,
                    "description": description,
                    "date": _parse_item_date(raw_date, utcnow().date()),
                }
            )
            continue
        if image_id in seen:
            raise ApiError(422, "同一图片不能重复添加")
        image = db.session.get(Image, image_id)
        if image is None:
            raise ApiError(404, f"图片不存在：{image_id}")
        seen.add(image_id)
        previous = existing.get(image_id)
        fallback = utcnow().date()
        if previous is not None:
            if previous.photo_date is not None:
                fallback = previous.photo_date
            elif previous.created_at is not None:
                fallback = previous.created_at.date()
        ordered.append(
            {
                "image_id": image_id,
                "description": description,
                "date": _parse_item_date(raw_date, fallback),
            }
        )

    for row in list(volume.images):
        db.session.delete(row)
    db.session.flush()

    for index, item in enumerate(ordered):
        db.session.add(
            VolumeImage(
                volume_id=volume.id,
                image_id=item["image_id"],
                sort=index,
                description=item["description"],
                photo_date=item["date"],
            )
        )
    db.session.flush()
    db.session.expire(volume, ["images"])

    hashes = {
        db.session.get(Image, item["image_id"]).hash
        for item in ordered
        if item["image_id"] is not None
    }
    if cover_hash is not None:
        digest = resolve_image_hash(cover_hash, "封面")
        if digest and digest not in hashes:
            raise ApiError(422, "封面必须从卷内图片中选择")
        set_cover(volume, "volume", digest or None)
    elif volume.cover_hash and volume.cover_hash not in hashes:
        set_cover(volume, "volume", None)
