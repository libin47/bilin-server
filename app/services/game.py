from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import and_, case, func, or_

from app.extensions import db
from app.models.album import Volume, VolumeImage
from app.models.game import Game
from app.models.image import Image, ImageRef
from app.services.content import collect_image_hashes
from app.services.gallery import (
    add_image_ref,
    ensure_volume_image,
    get_or_create_volume,
    system_album,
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

GAME_VOLUME = "游戏卷"
GAME_COVER_VOLUME = "游戏封面卷"
ART_SLOTS = ("cover", "banner")
GAME_STATUSES = ("unfinished", "playing", "wishlist", "completed")
STATUS_LABELS = {
    "unfinished": "弃坑",
    "playing": "游戏中",
    "wishlist": "想玩",
    "completed": "已通关",
}


def normalize_tags(raw) -> list[str]:
    tags: list[str] = []
    for item in raw or []:
        tag = str(item).strip()
        if tag and tag not in tags:
            tags.append(tag[:32])
    return tags[:24]


def normalize_score_items(raw) -> list[dict]:
    items: list[dict] = []
    for item in raw or []:
        name = (item.get("name") or "").strip()
        if not name:
            continue
        score = int(item.get("score") or 0)
        if score < 0 or score > 100:
            raise ApiError(422, "分项评分需在 0-100 之间")
        comment = (item.get("comment") or "").strip() or None
        items.append({"name": name[:40], "score": score, "comment": comment})
    return items


def parse_sealed_at(value) -> datetime | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ApiError(422, "封存时间格式不正确") from exc
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def parse_started_at(value) -> datetime | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ApiError(422, "启程时间格式不正确") from exc
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def game_status(game: Game) -> str:
    status = (game.status or "").strip()
    if status in GAME_STATUSES:
        return status
    return "completed" if game.completed else "unfinished"


def resolve_status(status, completed: bool) -> str:
    """状态与旧的 completed 布尔值保持同步：completed 只映射「已通关」。"""
    value = (str(status).strip() if status is not None else "").lower()
    if value in GAME_STATUSES:
        return value
    return "completed" if completed else "unfinished"


def ensure_volume(volume_id: int | None) -> Volume | None:
    if volume_id is None:
        return None
    volume = db.session.get(Volume, volume_id)
    if volume is None:
        raise ApiError(404, "相册卷不存在")
    return volume


def ensure_art_exists(*hashes: str | None) -> list[str]:
    return [resolve_image_hash(digest, "图片") for digest in hashes]


def game_order_key(game: Game):
    """排序：游戏中的优先，其次想玩，其余按封存时间、启程时间倒序。"""
    status = game_status(game)
    priority = 2 if status == "playing" else 1 if status == "wishlist" else 0
    return (
        priority,
        game.sealed_at or datetime.min,
        game.started_at or game.created_at,
        game.id,
    )


def _ordered_game_query(stmt):
    priority = case(
        (func.lower(Game.status) == "playing", 2),
        (func.lower(Game.status) == "wishlist", 1),
        else_=0,
    )
    return stmt.order_by(
        priority.desc(),
        Game.sealed_at.is_(None).asc(),
        Game.sealed_at.desc(),
        func.coalesce(Game.started_at, Game.created_at).desc(),
        Game.id.desc(),
    )


def _status_filter(stmt, status: str | None):
    if not status:
        return stmt
    value = str(status).strip().lower()
    if value in ("playing", "wishlist"):
        return stmt.filter(func.lower(Game.status) == value)
    legacy = or_(
        Game.status.is_(None),
        ~func.lower(Game.status).in_(GAME_STATUSES),
    )
    if value == "completed":
        return stmt.filter(
            or_(
                func.lower(Game.status) == "completed",
                and_(legacy, Game.completed.is_(True)),
            )
        )
    if value == "unfinished":
        return stmt.filter(
            or_(
                func.lower(Game.status) == "unfinished",
                and_(
                    legacy,
                    or_(Game.completed.is_(False), Game.completed.is_(None)),
                ),
            )
        )
    return stmt


def ordered_games() -> list[Game]:
    """游戏中的最前，其次想玩，其余按封存时间倒序（未封存按创建时间）。"""
    return _ordered_game_query(Game.query).all()


def filter_games(
    tag: str | None = None,
    completed: bool | None = None,
    rows: list[Game] | None = None,
    status: str | None = None,
    exclude_special: bool = False,
) -> list[Game]:
    result = ordered_games() if rows is None else rows
    if exclude_special:
        result = [
            row for row in result if game_status(row) not in ("playing", "wishlist")
        ]
    if tag:
        tag = tag.strip()
        result = [row for row in result if tag in (row.tags or [])]
    if status:
        value = str(status).strip().lower()
        if value in GAME_STATUSES:
            result = [row for row in result if game_status(row) == value]
    if completed is not None:
        result = [row for row in result if bool(row.completed) == completed]
    return result


def query_games(
    *,
    tag: str | None = None,
    completed: bool | None = None,
    status: str | None = None,
    exclude_special: bool = False,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Game], int]:
    """按列表筛选条件在数据库侧分页，标签筛选回退到内存过滤。"""
    stmt = _status_filter(Game.query, status)
    if exclude_special:
        stmt = stmt.filter(
            or_(
                Game.status.is_(None),
                ~func.lower(Game.status).in_(("playing", "wishlist")),
            )
        )
    if completed is not None:
        if completed:
            stmt = stmt.filter(Game.completed.is_(True))
        else:
            stmt = stmt.filter(
                or_(Game.completed.is_(False), Game.completed.is_(None))
            )
    stmt = _ordered_game_query(stmt)
    start = (page - 1) * page_size
    if tag:
        needle = tag.strip()
        rows = [row for row in stmt.all() if needle in (row.tags or [])]
        return rows[start : start + page_size], len(rows)
    total = stmt.count()
    rows = stmt.offset(start).limit(page_size).all()
    return rows, total


def tag_counts() -> list[dict]:
    counts: dict[str, int] = {}
    for (tags,) in Game.query.with_entities(Game.tags).all():
        for tag in tags or []:
            counts[tag] = counts.get(tag, 0) + 1
    return [
        {"tag": tag, "count": count}
        for tag, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    ]


def paginate(rows: list, page: int, page_size: int) -> list:
    start = (page - 1) * page_size
    return rows[start : start + page_size]


def _volume(game: Game) -> Volume | None:
    return db.session.get(Volume, game.volume_id) if game.volume_id else None


def game_brief_payloads(games: list[Game]) -> list[dict]:
    """批量构造游戏列表项，合并封面/横幅与卷名称查询。"""
    if not games:
        return []
    host = base_url().rstrip("/")
    cover_map = image_meta_map([game.cover_hash for game in games], host=host)
    banner_map = image_meta_map([game.banner_hash for game in games], host=host)
    volume_ids = {game.volume_id for game in games if game.volume_id}
    volume_names = (
        dict(
            db.session.query(Volume.id, Volume.name)
            .filter(Volume.id.in_(volume_ids))
            .all()
        )
        if volume_ids
        else {}
    )
    result = []
    for game in games:
        cover = cover_map.get(game.cover_hash) or EMPTY_IMAGE_META
        banner = banner_map.get(game.banner_hash) or EMPTY_IMAGE_META
        status = game_status(game)
        result.append(
            {
                "id": game.id,
                "name": game.name,
                "cover_url": cover["url"],
                "cover_color": cover["dominant_color"],
                "cover_lqip": cover["lqip"],
                "banner_url": banner["url"],
                "banner_color": banner["dominant_color"],
                "banner_lqip": banner["lqip"],
                "playtime_minutes": game.playtime_minutes or 0,
                "playtime_hours": round((game.playtime_minutes or 0) / 60, 2),
                "sealed_at": iso(game.sealed_at),
                "started_at": iso(game.started_at),
                "score": game.score or 0,
                "completed": bool(game.completed),
                "status": status,
                "status_label": STATUS_LABELS[status],
                "platform": game.platform,
                "tags": list(game.tags or []),
                "volume_id": game.volume_id,
                "volume_name": volume_names.get(game.volume_id),
                "cover_hash": game.cover_hash,
                "banner_hash": game.banner_hash,
                "art_query": game.art_query,
                "created_at": iso(game.created_at),
                "updated_at": iso(game.updated_at),
            }
        )
    return result


def game_payload(game: Game) -> dict:
    payload = game_brief_payloads([game])[0]
    payload.update(
        {
            "review_title": game.review_title,
            "review_md": game.review_md or "",
            "score_items": list(game.score_items or []),
        }
    )
    return payload


def game_detail_payload(game: Game) -> dict:
    payload = game_payload(game)
    rows = ordered_games()
    ids = [row.id for row in rows]
    index = ids.index(game.id) if game.id in ids else -1
    prev_game = rows[index - 1] if index > 0 else None
    next_game = rows[index + 1] if 0 <= index < len(rows) - 1 else None
    neighbor_briefs = game_brief_payloads(
        [row for row in (prev_game, next_game) if row is not None]
    )
    brief_by_id = {item["id"]: item for item in neighbor_briefs}
    payload.update(
        {
            "prev_id": prev_game.id if prev_game else None,
            "next_id": next_game.id if next_game else None,
            "first_id": rows[0].id if rows else None,
            "last_id": rows[-1].id if rows else None,
            "prev": brief_by_id.get(prev_game.id) if prev_game else None,
            "next": brief_by_id.get(next_game.id) if next_game else None,
        }
    )
    return payload


def _target_volume(game: Game, slot: str) -> Volume:
    if game.volume_id:
        volume = db.session.get(Volume, game.volume_id)
        if volume is not None:
            return volume
        game.volume_id = None
    name = GAME_COVER_VOLUME if slot in ART_SLOTS else GAME_VOLUME
    return get_or_create_volume(name)


def _archive_digest(game: Game, digest: str | None, slot: str) -> None:
    if not digest:
        return
    image = Image.query.filter_by(hash=digest).first()
    if image is None:
        raise ApiError(422, "图片不存在")
    ensure_volume_image(_target_volume(game, slot), image)
    add_image_ref(image, "game", game.id, slot)
    db.session.flush()


def sync_game_images(game: Game) -> None:
    """重建游戏图片引用：封面/横幅进封面卷（或指定卷），正文图片进游戏卷（或指定卷）。"""
    if game.volume_id and db.session.get(Volume, game.volume_id) is None:
        game.volume_id = None
    ImageRef.query.filter_by(ref_type="game", ref_id=game.id).delete(
        synchronize_session=False
    )
    _archive_digest(game, game.cover_hash, "cover")
    _archive_digest(game, game.banner_hash, "banner")
    for digest in collect_image_hashes(game.review_md or ""):
        _archive_digest(game, digest, "content")


def _system_volume_ids() -> set[int]:
    album = system_album()
    rows = Volume.query.filter(
        Volume.album_id == album.id, Volume.name.in_((GAME_VOLUME, GAME_COVER_VOLUME))
    ).all()
    return {row.id for row in rows}


def move_game_images(game: Game, old_volume_id: int | None) -> None:
    """改卷时只调整卷内引用，不移动文件；仍被其他游戏引用的图片保留在原卷。"""
    refs = ImageRef.query.filter_by(ref_type="game", ref_id=game.id).all()
    if not refs:
        return
    image_ids = {ref.image_id for ref in refs}
    old_ids = {old_volume_id} if old_volume_id else _system_volume_ids()
    new_ids: set[int] = set()
    for ref in refs:
        volume = _target_volume(game, ref.slot)
        if volume is not None:
            new_ids.add(volume.id)
    shared = {
        row.image_id
        for row in ImageRef.query.filter(
            ImageRef.ref_type == "game",
            ImageRef.ref_id != game.id,
            ImageRef.image_id.in_(image_ids),
        ).all()
    }
    for volume_id in old_ids - new_ids:
        for image_id in image_ids - shared:
            VolumeImage.query.filter_by(
                volume_id=volume_id, image_id=image_id
            ).delete()
    for ref in refs:
        image = db.session.get(Image, ref.image_id)
        volume = _target_volume(game, ref.slot) if image is not None else None
        if image is not None and volume is not None:
            ensure_volume_image(volume, image)
    db.session.flush()


def create_game(payload: dict) -> Game:
    cover, banner = ensure_art_exists(
        payload.get("cover_hash"), payload.get("banner_hash")
    )
    volume = ensure_volume(payload.get("volume_id"))
    status = resolve_status(payload.get("status"), bool(payload.get("completed")))
    game = Game(
        name=payload["name"].strip(),
        cover_hash=cover or None,
        banner_hash=banner or None,
        art_query=(payload.get("art_query") or "").strip() or None,
        playtime_minutes=payload.get("playtime_minutes") or 0,
        sealed_at=parse_sealed_at(payload.get("sealed_at")),
        started_at=parse_started_at(payload.get("started_at")),
        score=payload.get("score") or 0,
        completed=status == "completed",
        status=status,
        platform=(payload.get("platform") or "").strip() or None,
        tags=normalize_tags(payload.get("tags")),
        volume_id=volume.id if volume else None,
        score_items=normalize_score_items(payload.get("score_items")),
        review_title=(payload.get("review_title") or "").strip() or None,
        review_md=payload.get("review_md") or "",
    )
    db.session.add(game)
    db.session.flush()
    sync_game_images(game)
    db.session.commit()
    return game


def update_game(game: Game, payload: dict) -> Game:
    old_volume_id = game.volume_id
    if "name" in payload:
        game.name = payload["name"].strip()
    if "cover_hash" in payload:
        game.cover_hash = ensure_art_exists(payload["cover_hash"])[0] or None
    if "banner_hash" in payload:
        game.banner_hash = ensure_art_exists(payload["banner_hash"])[0] or None
    if "art_query" in payload:
        game.art_query = (payload["art_query"] or "").strip() or None
    if "playtime_minutes" in payload:
        game.playtime_minutes = payload["playtime_minutes"] or 0
    if "sealed_at" in payload:
        game.sealed_at = parse_sealed_at(payload["sealed_at"])
    if "started_at" in payload:
        game.started_at = parse_started_at(payload["started_at"])
    if "score" in payload:
        game.score = payload["score"] or 0
    if "status" in payload or "completed" in payload:
        status = resolve_status(
            payload.get("status", game_status(game)),
            bool(payload.get("completed", game.completed)),
        )
        game.status = status
        game.completed = status == "completed"
    if "platform" in payload:
        game.platform = (payload["platform"] or "").strip() or None
    if "tags" in payload:
        game.tags = normalize_tags(payload["tags"])
    if "volume_id" in payload:
        volume = ensure_volume(payload["volume_id"])
        game.volume_id = volume.id if volume else None
    if "score_items" in payload:
        game.score_items = normalize_score_items(payload["score_items"])
    if "review_title" in payload:
        game.review_title = (payload["review_title"] or "").strip() or None
    if "review_md" in payload:
        game.review_md = payload["review_md"] or ""

    if game.volume_id != old_volume_id:
        move_game_images(game, old_volume_id)
    sync_game_images(game)
    db.session.commit()
    return game


def delete_game(game: Game) -> None:
    """删除游戏记录：保留卷内图片文件与卷引用。"""
    ImageRef.query.filter_by(ref_type="game", ref_id=game.id).delete(
        synchronize_session=False
    )
    db.session.delete(game)
    db.session.commit()


def missing_art(game: Game) -> bool:
    return not game.cover_hash or not game.banner_hash
