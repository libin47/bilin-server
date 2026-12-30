from __future__ import annotations

from datetime import datetime

from sqlalchemy import func
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models.album import Album, Volume
from app.models.content import Blog
from app.models.game import Game
from app.models.shuoshuo import Shuoshuo
from app.models.trip import Footprint, Trip
from app.services.access import evaluate_access
from app.services.album import volume_cover_meta_map
from app.services.content import collect_image_hashes
from app.services.game import (
    STATUS_LABELS,
    _ordered_game_query,
    game_brief_payloads,
    game_status,
)
from app.services.home import _excerpt, _is_owner
from app.services.images import EMPTY_IMAGE_META, base_url, image_meta_map
from app.utils.time import iso

TYPE_ORDER = {
    "shuoshuo": 0,
    "blog": 1,
    "volume": 2,
    "game": 3,
    "footprint": 4,
    "trip": 5,
}
TYPE_LABELS = {
    "shuoshuo": "说说",
    "blog": "随笔",
    "volume": "相册",
    "game": "游戏",
    "footprint": "足迹",
    "trip": "行程",
}


def _base_event(
    kind: str,
    row_id: int,
    *,
    title: str,
    summary: str,
    url: str,
    date,
    restricted: bool = False,
    cover_url=None,
    cover_color=None,
    cover_lqip=None,
) -> dict:
    return {
        "key": f"{kind}-{row_id}",
        "type": kind,
        "type_label": TYPE_LABELS[kind],
        "id": row_id,
        "title": title,
        "summary": summary,
        "url": url,
        "date": date,
        "restricted": restricted,
        "cover_url": None if restricted else cover_url,
        "cover_color": None if restricted else cover_color,
        "cover_lqip": None if restricted else cover_lqip,
        "category_name": None,
        "album_id": None,
        "album_name": None,
        "score": None,
        "status": None,
        "status_label": None,
        "sealed_at": None,
        "started_at": None,
        "city": None,
        "district": None,
        "arrive_date": None,
        "start_date": None,
        "end_date": None,
        "footprint_count": None,
        "playtime_hours": None,
    }


def _event_date(value, fallback: datetime | None = None) -> datetime:
    if value is None:
        return fallback or datetime.min
    if isinstance(value, datetime):
        return value
    return datetime(value.year, value.month, value.day)


def _events(user) -> list[tuple[datetime, int, int, dict]]:
    rows: list[tuple[datetime, int, int, dict]] = []
    host = base_url().rstrip("/")

    def add(kind: str, row_id: int, date: datetime, payload: dict) -> None:
        rows.append((date, TYPE_ORDER[kind], row_id, payload))

    for row in Shuoshuo.query.all():
        text = row.content or ""
        title = text if len(text) <= 80 else text[:80].rstrip() + "…"
        payload = _base_event(
            "shuoshuo",
            row.id,
            title=title,
            summary=text,
            url=f"/shuoshuo?id={row.id}",
            date=iso(row.created_at),
        )
        add("shuoshuo", row.id, _event_date(row.created_at), payload)

    blog_stmt = Blog.query.options(joinedload(Blog.category))
    if not _is_owner(user):
        blog_stmt = blog_stmt.filter(Blog.access_type != "hidden")
    blogs = blog_stmt.all()
    blog_access: dict[int, dict] = {}
    blog_first_hash: dict[int, str | None] = {}
    for blog in blogs:
        access = evaluate_access(
            user, blog.access_type, blog.access_payload, "blog", blog.id
        )
        blog_access[blog.id] = access
        if access["granted"]:
            covers = collect_image_hashes(blog.content_md or "")
            blog_first_hash[blog.id] = covers[0] if covers else None
    blog_covers = image_meta_map(list(blog_first_hash.values()), host=host)
    for blog in blogs:
        access = blog_access[blog.id]
        restricted = not access["granted"]
        cover = blog_covers.get(blog_first_hash.get(blog.id)) or EMPTY_IMAGE_META
        payload = _base_event(
            "blog",
            blog.id,
            title=blog.title,
            summary="" if restricted else _excerpt(blog.content_md or ""),
            url=f"/blog/{blog.category_id}/book?blog={blog.id}",
            date=iso(blog.created_at),
            restricted=restricted,
            cover_url=cover["url"],
            cover_color=cover["dominant_color"],
            cover_lqip=cover["lqip"],
        )
        payload["category_name"] = blog.category.name if blog.category else None
        add("blog", blog.id, _event_date(blog.created_at), payload)

    volume_stmt = (
        Volume.query.options(joinedload(Volume.album))
        .join(Album, Volume.album_id == Album.id)
        .filter(Album.is_system.is_(False))
    )
    if not _is_owner(user):
        volume_stmt = volume_stmt.filter(Volume.access_type != "hidden")
    volumes = volume_stmt.all()
    volume_covers = volume_cover_meta_map(volumes, host=host)
    for volume in volumes:
        access = evaluate_access(
            user, volume.access_type, volume.access_payload, "volume", volume.id
        )
        restricted = not access["granted"]
        cover = volume_covers.get(volume.id) or EMPTY_IMAGE_META
        payload = _base_event(
            "volume",
            volume.id,
            title=volume.name,
            summary="" if restricted else (volume.description or ""),
            url=f"/albums/{volume.album_id}/{volume.id}",
            date=iso(volume.updated_at),
            restricted=restricted,
            cover_url=cover["url"],
            cover_color=cover["dominant_color"],
            cover_lqip=cover["lqip"],
        )
        payload["album_id"] = volume.album_id
        payload["album_name"] = volume.album.name if volume.album else None
        add("volume", volume.id, _event_date(volume.updated_at), payload)

    games = [game for game in Game.query.all() if game_status(game) != "wishlist"]
    game_covers = image_meta_map([game.cover_hash for game in games], host=host)
    for game in games:
        moment = game.sealed_at or game.started_at or game.created_at
        status = game_status(game)
        cover = game_covers.get(game.cover_hash) or EMPTY_IMAGE_META
        payload = _base_event(
            "game",
            game.id,
            title=game.name,
            summary=game.review_title or "",
            url=f"/games/{game.id}",
            date=iso(moment),
            cover_url=cover["url"],
            cover_color=cover["dominant_color"],
            cover_lqip=cover["lqip"],
        )
        payload.update(
            {
                "score": game.score or 0,
                "status": status,
                "status_label": STATUS_LABELS[status],
                "sealed_at": iso(game.sealed_at),
                "started_at": iso(game.started_at),
                "playtime_hours": round((game.playtime_minutes or 0) / 60, 2),
            }
        )
        add("game", game.id, _event_date(moment), payload)

    footprints = Footprint.query.all()
    footprint_covers = image_meta_map(
        [footprint.cover_hash for footprint in footprints], host=host
    )
    for footprint in footprints:
        footprint_title = (
            footprint.title
            or footprint.tile_name
            or f"{footprint.city}足迹"
        )
        moment = _event_date(footprint.arrive_date, footprint.created_at)
        cover = footprint_covers.get(footprint.cover_hash) or EMPTY_IMAGE_META
        payload = _base_event(
            "footprint",
            footprint.id,
            title=footprint_title,
            summary=footprint.description or "",
            url=f"/footprints/{footprint.id}",
            date=iso(moment),
            cover_url=cover["url"],
            cover_color=cover["dominant_color"],
            cover_lqip=cover["lqip"],
        )
        payload.update(
            {
                "city": footprint.city,
                "district": footprint.district,
                "arrive_date": footprint.arrive_date.isoformat()
                if footprint.arrive_date
                else None,
            }
        )
        add("footprint", footprint.id, moment, payload)

    trips = Trip.query.all()
    trip_covers = image_meta_map([trip.cover_hash for trip in trips], host=host)
    trip_counts = dict(
        db.session.query(Footprint.trip_id, func.count(Footprint.id))
        .filter(Footprint.trip_id.in_([trip.id for trip in trips]))
        .group_by(Footprint.trip_id)
        .all()
    )
    for trip in trips:
        moment = _event_date(trip.start_date, trip.created_at)
        cover = trip_covers.get(trip.cover_hash) or EMPTY_IMAGE_META
        payload = _base_event(
            "trip",
            trip.id,
            title=trip.name,
            summary=trip.description or "",
            url=f"/trips/{trip.id}",
            date=iso(moment),
            cover_url=cover["url"],
            cover_color=cover["dominant_color"],
            cover_lqip=cover["lqip"],
        )
        payload.update(
            {
                "start_date": trip.start_date.isoformat() if trip.start_date else None,
                "end_date": trip.end_date.isoformat() if trip.end_date else None,
                "footprint_count": trip_counts.get(trip.id, 0),
            }
        )
        add("trip", trip.id, moment, payload)

    return rows


def timeline_page(user, page: int = 1, page_size: int = 20) -> dict:
    rows = _events(user)
    rows.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    total = len(rows)
    start = (page - 1) * page_size
    page_rows = rows[start : start + page_size]
    playing_games = _ordered_game_query(
        Game.query.filter(func.lower(Game.status) == "playing")
    ).all()
    now_playing = game_brief_payloads(playing_games)
    return {
        "now_playing": now_playing,
        "items": [item[3] for item in page_rows],
        "page": page,
        "page_size": page_size,
        "total": total,
        "has_more": page * page_size < total,
    }
