from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import func

from app.extensions import db
from app.models.content import Blog
from app.models.image import Image, ImageRef
from app.models.trip import Footprint, Trip
from app.services.gallery import archive_image
from app.services.geo import (
    DEFAULT_ADCODE,
    boundary_name,
    breadcrumb_for,
    feature_center,
    feature_level,
    load_boundary,
    normalize_adcode,
    normalize_name,
)
from app.services.images import (
    EMPTY_IMAGE_META,
    base_url,
    image_meta,
    image_meta_map,
    image_url,
    resolve_image_hash,
)
from app.utils.errors import ApiError
from app.utils.time import iso

TRIP_COVER_VOLUME = "行程封面卷"
FOOTPRINT_TYPES = ("travel", "stay")


def parse_date(value, *, label: str = "时间") -> date | None:
    if value is None:
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ApiError(422, f"{label}格式不正确，应为 YYYY-MM-DD") from exc
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed.date()


def date_text(value: date | None) -> str | None:
    return value.isoformat() if value else None


def _ensure_image(digest: str | None) -> str:
    return resolve_image_hash(digest, "图片")


def _sync_cover(ref_type: str, ref_id: int, digest: str | None, slot: str) -> None:
    ImageRef.query.filter_by(ref_type=ref_type, ref_id=ref_id, slot=slot).delete(
        synchronize_session=False
    )
    if digest:
        archive_image(digest, TRIP_COVER_VOLUME, ref_type=ref_type, ref_id=ref_id, slot=slot)


def _ensure_trip(trip_id: int | None) -> Trip:
    if not trip_id:
        raise ApiError(422, "请选择所属行程")
    trip = db.session.get(Trip, trip_id)
    if trip is None:
        raise ApiError(404, "行程不存在")
    return trip


def _trip_order_key(trip: Trip):
    return (trip.start_date or date.min, trip.id)


def ordered_trips() -> list[Trip]:
    rows = Trip.query.all()
    rows.sort(key=_trip_order_key, reverse=True)
    return rows


def footprint_count(trip_id: int) -> int:
    return Footprint.query.filter_by(trip_id=trip_id).count()


def blog_count(footprint_id: int) -> int:
    return Blog.query.filter_by(footprint_id=footprint_id).count()


def next_sort(trip_id: int) -> int:
    last = (
        Footprint.query.filter_by(trip_id=trip_id)
        .order_by(Footprint.sort.desc(), Footprint.id.desc())
        .first()
    )
    return (last.sort if last else 0) + 1


def renumber_trip(trip_id: int) -> None:
    rows = (
        Footprint.query.filter_by(trip_id=trip_id)
        .order_by(Footprint.sort.asc(), Footprint.id.asc())
        .all()
    )
    for index, row in enumerate(rows, start=1):
        row.sort = index
    db.session.flush()


def footprint_brief(footprint: Footprint, cover: dict | None = None) -> dict:
    cover = cover if cover is not None else image_meta(footprint.cover_hash)
    return {
        "id": footprint.id,
        "trip_id": footprint.trip_id,
        "type": footprint.type,
        "arrive_date": date_text(footprint.arrive_date),
        "leave_date": date_text(footprint.leave_date),
        "ongoing": footprint.leave_date is None,
        "current": footprint.leave_date is None and footprint.type == "stay",
        "city": footprint.city,
        "district": footprint.district,
        "adcode": footprint.adcode,
        "lat": footprint.lat,
        "lng": footprint.lng,
        "tile_name": footprint.tile_name,
        "title": footprint.title,
        "cover_url": cover["url"],
        "cover_color": cover["dominant_color"],
        "cover_lqip": cover["lqip"],
        "cover_hash": footprint.cover_hash,
        "sort": footprint.sort,
    }


def footprint_payload(
    footprint: Footprint,
    cover: dict | None = None,
    blogs: int | None = None,
) -> dict:
    payload = footprint_brief(footprint, cover=cover)
    payload.update(
        {
            "description": footprint.description or "",
            "blog_count": blogs if blogs is not None else blog_count(footprint.id),
            "created_at": iso(footprint.created_at),
            "updated_at": iso(footprint.updated_at),
        }
    )
    return payload


def footprint_with_trip(
    footprint: Footprint,
    cover: dict | None = None,
    blogs: int | None = None,
    trip_name: str | None = None,
) -> dict:
    payload = footprint_payload(footprint, cover=cover, blogs=blogs)
    payload["trip_name"] = (
        trip_name
        if trip_name is not None
        else (footprint.trip.name if footprint.trip else None)
    )
    return payload


def footprint_payloads(
    rows: list[Footprint], *, with_trip: bool = False, host: str | None = None
) -> list[dict]:
    """批量构造足迹信息，合并封面、关联随笔数和行程名称查询。"""
    if not rows:
        return []
    host = (host or base_url()).rstrip("/")
    covers = image_meta_map([row.cover_hash for row in rows], host=host)
    ids = [row.id for row in rows]
    blog_counts = dict(
        db.session.query(Blog.footprint_id, func.count(Blog.id))
        .filter(Blog.footprint_id.in_(ids))
        .group_by(Blog.footprint_id)
        .all()
    )
    trip_names: dict[int, str] = {}
    if with_trip:
        trip_ids = {row.trip_id for row in rows if row.trip_id}
        if trip_ids:
            trip_names = dict(
                db.session.query(Trip.id, Trip.name)
                .filter(Trip.id.in_(trip_ids))
                .all()
            )
    result = []
    for row in rows:
        cover = covers.get(row.cover_hash) or EMPTY_IMAGE_META
        if with_trip:
            result.append(
                footprint_with_trip(
                    row,
                    cover=cover,
                    blogs=blog_counts.get(row.id, 0),
                    trip_name=trip_names.get(row.trip_id),
                )
            )
        else:
            result.append(
                footprint_payload(
                    row, cover=cover, blogs=blog_counts.get(row.id, 0)
                )
            )
    return result


def footprint_detail_payload(footprint: Footprint) -> dict:
    siblings = (
        Footprint.query.filter_by(trip_id=footprint.trip_id)
        .order_by(Footprint.sort.asc(), Footprint.id.asc())
        .all()
    )
    host = base_url().rstrip("/")
    covers = image_meta_map([row.cover_hash for row in siblings], host=host)
    ids = [row.id for row in siblings]
    index = ids.index(footprint.id) if footprint.id in ids else -1
    prev_row = siblings[index - 1] if index > 0 else None
    next_row = siblings[index + 1] if 0 <= index < len(siblings) - 1 else None
    payload = footprint_payload(
        footprint,
        cover=covers.get(footprint.cover_hash) or EMPTY_IMAGE_META,
    )
    trip = footprint.trip or db.session.get(Trip, footprint.trip_id)
    blogs = (
        Blog.query.filter_by(footprint_id=footprint.id)
        .order_by(Blog.created_at.desc(), Blog.id.desc())
        .all()
    )
    payload.update(
        {
            "trip": trip_brief(trip) if trip else None,
            "trip_name": trip.name if trip else None,
            "position": index + 1 if index >= 0 else None,
            "prev_id": prev_row.id if prev_row else None,
            "next_id": next_row.id if next_row else None,
            "prev": (
                footprint_brief(
                    prev_row, cover=covers.get(prev_row.cover_hash) or EMPTY_IMAGE_META
                )
                if prev_row
                else None
            ),
            "next": (
                footprint_brief(
                    next_row, cover=covers.get(next_row.cover_hash) or EMPTY_IMAGE_META
                )
                if next_row
                else None
            ),
            "siblings": [
                footprint_brief(
                    row, cover=covers.get(row.cover_hash) or EMPTY_IMAGE_META
                )
                for row in siblings
            ],
            "blogs": [
                {
                    "id": blog.id,
                    "title": blog.title,
                    "category_id": blog.category_id,
                    "created_at": iso(blog.created_at),
                }
                for blog in blogs
            ],
        }
    )
    return payload


def trip_brief(
    trip: Trip, cover: dict | None = None, count: int | None = None
) -> dict:
    cover = cover if cover is not None else image_meta(trip.cover_hash)
    return {
        "id": trip.id,
        "name": trip.name,
        "description": trip.description or "",
        "start_date": date_text(trip.start_date),
        "end_date": date_text(trip.end_date),
        "cover_url": cover["url"],
        "cover_color": cover["dominant_color"],
        "cover_lqip": cover["lqip"],
        "cover_hash": trip.cover_hash,
        "footprint_count": count if count is not None else footprint_count(trip.id),
        "created_at": iso(trip.created_at),
        "updated_at": iso(trip.updated_at),
    }


def trip_briefs(trips: list[Trip], host: str | None = None) -> list[dict]:
    if not trips:
        return []
    host = (host or base_url()).rstrip("/")
    covers = image_meta_map([trip.cover_hash for trip in trips], host=host)
    trip_ids = [trip.id for trip in trips]
    counts = dict(
        db.session.query(Footprint.trip_id, func.count(Footprint.id))
        .filter(Footprint.trip_id.in_(trip_ids))
        .group_by(Footprint.trip_id)
        .all()
    )
    return [
        trip_brief(
            trip,
            cover=covers.get(trip.cover_hash) or EMPTY_IMAGE_META,
            count=counts.get(trip.id, 0),
        )
        for trip in trips
    ]


def trip_payload(trip: Trip) -> dict:
    footprints = list(trip.footprints)
    host = base_url().rstrip("/")
    cover = image_meta_map([trip.cover_hash], host=host).get(trip.cover_hash) or EMPTY_IMAGE_META
    payload = trip_brief(trip, cover=cover, count=len(footprints))
    payload["footprints"] = footprint_payloads(footprints, host=host)
    return payload


def create_trip(payload: dict) -> Trip:
    name = (payload.get("name") or "").strip()
    if not name:
        raise ApiError(422, "请填写行程名称")
    cover = _ensure_image(payload.get("cover_hash"))
    trip = Trip(
        name=name[:120],
        description=payload.get("description") or "",
        start_date=parse_date(payload.get("start_date"), label="开始时间"),
        end_date=parse_date(payload.get("end_date"), label="结束时间"),
        cover_hash=cover or None,
    )
    db.session.add(trip)
    db.session.flush()
    _sync_cover("trip", trip.id, trip.cover_hash, "cover")
    db.session.commit()
    return trip


def update_trip(trip: Trip, payload: dict) -> Trip:
    if "name" in payload:
        name = (payload.get("name") or "").strip()
        if not name:
            raise ApiError(422, "请填写行程名称")
        trip.name = name[:120]
    if "description" in payload:
        trip.description = payload.get("description") or ""
    if "start_date" in payload:
        trip.start_date = parse_date(payload.get("start_date"), label="开始时间")
    if "end_date" in payload:
        trip.end_date = parse_date(payload.get("end_date"), label="结束时间")
    if "cover_hash" in payload:
        trip.cover_hash = _ensure_image(payload.get("cover_hash")) or None
        _sync_cover("trip", trip.id, trip.cover_hash, "cover")
    db.session.commit()
    return trip


def delete_trip(trip: Trip) -> None:
    if Footprint.query.filter_by(trip_id=trip.id).count() > 0:
        raise ApiError(409, "行程下仍有足迹，无法删除")
    ImageRef.query.filter_by(ref_type="trip", ref_id=trip.id).delete(
        synchronize_session=False
    )
    db.session.delete(trip)
    db.session.commit()


def set_trip_order(trip: Trip, ids: list[int]) -> None:
    rows = Footprint.query.filter_by(trip_id=trip.id).all()
    current = {row.id for row in rows}
    if len(ids) != len(set(ids)) or set(ids) != current:
        raise ApiError(422, "排序必须包含该行程下的全部足迹")
    mapping = {row.id: row for row in rows}
    for index, footprint_id in enumerate(ids, start=1):
        mapping[footprint_id].sort = index
    db.session.commit()


def validate_footprint_type(value: str | None) -> str:
    kind = (value or "travel").strip().lower()
    if kind not in FOOTPRINT_TYPES:
        raise ApiError(422, "足迹类型只能是旅行或常驻")
    return kind


def _normalize_coord(value, minimum: float, maximum: float, label: str) -> float | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ApiError(422, f"{label}格式不正确") from exc
    if number < minimum or number > maximum:
        raise ApiError(422, f"{label}超出范围")
    return number


def _apply_footprint_fields(footprint: Footprint, payload: dict) -> None:
    if "type" in payload:
        footprint.type = validate_footprint_type(payload.get("type"))
    if "arrive_date" in payload:
        arrive = parse_date(payload.get("arrive_date"), label="抵达时间")
        if arrive is None:
            raise ApiError(422, "请填写抵达时间")
        footprint.arrive_date = arrive
    if "leave_date" in payload:
        leave = parse_date(payload.get("leave_date"), label="离开时间")
        if leave and footprint.arrive_date and leave < footprint.arrive_date:
            raise ApiError(422, "离开时间不能早于抵达时间")
        footprint.leave_date = leave
    if "city" in payload:
        city = (payload.get("city") or "").strip()
        if not city:
            raise ApiError(422, "请填写城市")
        footprint.city = city[:120]
    if "district" in payload:
        footprint.district = (payload.get("district") or "").strip()[:120] or None
    if "adcode" in payload:
        raw = str(payload.get("adcode") or "").strip()
        footprint.adcode = normalize_adcode(raw) if raw else None
    if "lat" in payload:
        footprint.lat = _normalize_coord(payload.get("lat"), -90, 90, "纬度")
    if "lng" in payload:
        footprint.lng = _normalize_coord(payload.get("lng"), -180, 180, "经度")
    if "tile_name" in payload:
        footprint.tile_name = (payload.get("tile_name") or "").strip()[:120] or None
    if "title" in payload:
        footprint.title = (payload.get("title") or "").strip()[:200] or None
    if "description" in payload:
        footprint.description = payload.get("description") or ""
    if "cover_hash" in payload:
        footprint.cover_hash = _ensure_image(payload.get("cover_hash")) or None
        _sync_cover("footprint", footprint.id, footprint.cover_hash, "cover")


def create_footprint(payload: dict) -> Footprint:
    trip = _ensure_trip(payload.get("trip_id"))
    arrive = parse_date(payload.get("arrive_date"), label="抵达时间")
    if arrive is None:
        raise ApiError(422, "请填写抵达时间")
    city = (payload.get("city") or "").strip()
    if not city:
        raise ApiError(422, "请填写城市")
    _ensure_image(payload.get("cover_hash"))
    footprint = Footprint(
        trip_id=trip.id,
        type=validate_footprint_type(payload.get("type")),
        arrive_date=arrive,
        city=city[:120],
        sort=next_sort(trip.id),
    )
    db.session.add(footprint)
    db.session.flush()
    _apply_footprint_fields(footprint, payload)
    db.session.commit()
    return footprint


def update_footprint(footprint: Footprint, payload: dict) -> Footprint:
    old_trip_id = footprint.trip_id
    if "trip_id" in payload:
        trip = _ensure_trip(payload.get("trip_id"))
        if trip.id != footprint.trip_id:
            footprint.trip_id = trip.id
            footprint.sort = next_sort(trip.id)
    _apply_footprint_fields(footprint, payload)
    db.session.flush()
    if footprint.trip_id != old_trip_id:
        renumber_trip(old_trip_id)
        renumber_trip(footprint.trip_id)
    db.session.commit()
    return footprint


def delete_footprint(footprint: Footprint) -> None:
    if blog_count(footprint.id) > 0:
        raise ApiError(409, "该足迹已被随笔关联，无法删除")
    trip_id = footprint.trip_id
    ImageRef.query.filter_by(ref_type="footprint", ref_id=footprint.id).delete(
        synchronize_session=False
    )
    db.session.delete(footprint)
    db.session.flush()
    renumber_trip(trip_id)
    db.session.commit()


def list_footprints(
    trip_id: int | None = None,
    kind: str | None = None,
    city: str | None = None,
) -> list[Footprint]:
    stmt = Footprint.query
    if trip_id:
        stmt = stmt.filter(Footprint.trip_id == trip_id)
    if kind:
        stmt = stmt.filter(Footprint.type == kind)
    if city:
        stmt = stmt.filter(Footprint.city.like(f"%{city.strip()}%"))
    return stmt.order_by(
        Footprint.arrive_date.desc(), Footprint.sort.asc(), Footprint.id.asc()
    ).all()


def _adcode_depth(code: str) -> int:
    if code == DEFAULT_ADCODE:
        return 0
    if code.endswith("0000"):
        return 2
    if code.endswith("00"):
        return 4
    return 6


def _normalize_code(value) -> str:
    digits = "".join(ch for ch in str(value or "").strip() if ch.isdigit())
    if not digits:
        return ""
    if len(digits) < 6:
        digits = digits.ljust(6, "0")
    return digits[:6]


def _region_matches(footprint: Footprint, region_adcode: str, region_name: str) -> bool:
    region_code = _normalize_code(region_adcode)
    level = feature_level(region_code)
    if level == "country":
        return True
    place_code = _normalize_code(footprint.adcode)
    if place_code:
        # 足迹粒度可能比当前地图区域更粗（只写到省/市）或更细，
        # 取两者共同层级比较：粗粒度足迹覆盖其下所有区域，细粒度足迹点亮所属上级区域。
        place_depth = _adcode_depth(place_code)
        if place_depth == 0:
            return True
        region_depth = _adcode_depth(region_code)
        length = min(place_depth, region_depth)
        return place_code[:length] == region_code[:length]
    target = normalize_name(region_name)
    if not target:
        return False
    return normalize_name(footprint.district) == target or normalize_name(
        footprint.city
    ) == target


def map_overview(adcode: str | None = None) -> dict:
    code = normalize_adcode(adcode)
    boundary = load_boundary(code)
    features = boundary.get("features") or []
    footprints = (
        Footprint.query.order_by(Footprint.arrive_date.asc(), Footprint.id.asc()).all()
    )

    regions = []
    scope_ids: set[int] = set()
    for feature in features:
        props = feature.get("properties") or {}
        region_code = str(props.get("adcode") or "")
        if not region_code or not region_code.isdigit():
            continue
        name = props.get("name") or region_code
        center_lat, center_lng = feature_center(feature)
        matched = [
            row for row in footprints if _region_matches(row, region_code, name)
        ]
        scope_ids.update(row.id for row in matched)
        regions.append(
            {
                "adcode": region_code,
                "name": name,
                "level": feature_level(region_code),
                "lat": center_lat,
                "lng": center_lng,
                "visited": bool(matched),
                "footprint_count": len(matched),
                "stay_count": sum(1 for row in matched if row.type == "stay"),
            }
        )

    current_name = boundary_name(code)
    scope: list[Footprint] = []
    for row in footprints:
        if code == DEFAULT_ADCODE or row.id in scope_ids:
            scope.append(row)
        elif current_name and normalize_name(row.city) == normalize_name(current_name):
            scope.append(row)

    return {
        "adcode": code,
        "name": current_name or code,
        "level": feature_level(code),
        "breadcrumb": breadcrumb_for(code),
        "regions": regions,
        "footprints": footprint_payloads(scope),
        "trips": trip_briefs(ordered_trips()),
        "boundary": boundary,
    }
