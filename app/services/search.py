from __future__ import annotations

from sqlalchemy import or_
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models.album import Album, Volume
from app.models.comment import Comment, Reply
from app.models.content import Blog, Page
from app.models.game import Game
from app.models.shuoshuo import Shuoshuo
from app.models.trip import Footprint, Trip
from app.services.access import evaluate_access

TARGET_MODELS = {
    "blog": Blog,
    "volume": Volume,
    "game": Game,
    "page": Page,
    "footprint": Footprint,
}
TARGET_LABELS = {
    "blog": "随笔",
    "volume": "相册卷",
    "game": "游戏",
    "page": "页面",
    "footprint": "足迹",
}


def _is_owner(user) -> bool:
    return user is not None and user.role == "owner"


def _snippet(text: str | None, keyword: str, size: int = 80) -> str | None:
    raw = (text or "").strip()
    if not raw:
        return None
    lowered = raw.lower()
    index = lowered.find(keyword.lower())
    start = 0 if index < 0 else max(0, index - 30)
    return " ".join(raw[start : start + size].split())


def _target_url(kind: str, row) -> str:
    if kind == "blog":
        return f"/blog/{row.category_id}/{row.id}"
    if kind == "volume":
        return f"/albums/{row.album_id}/{row.id}"
    if kind == "game":
        return f"/games/{row.id}"
    if kind == "page":
        return f"/about/{row.path}"
    if kind == "footprint":
        return f"/footprints/{row.id}"
    return "/"


def _target_title(kind: str, row) -> str:
    if kind in {"volume", "game"}:
        return row.name
    if kind == "footprint":
        return row.title or row.tile_name or f"{row.city}足迹"
    return row.title


def _target_access(user, kind: str, row) -> dict:
    return evaluate_access(
        user,
        getattr(row, "access_type", "public") or "public",
        getattr(row, "access_payload", None),
        kind,
        row.id,
    )


def search_blogs(user, keyword: str, limit: int = 8) -> list[dict]:
    pattern = f"%{keyword}%"
    stmt = Blog.query.options(joinedload(Blog.category)).filter(
        or_(Blog.title.like(pattern), Blog.content_md.like(pattern))
    )
    if not _is_owner(user):
        stmt = stmt.filter(Blog.access_type != "hidden")
    rows = stmt.order_by(Blog.created_at.desc(), Blog.id.desc()).limit(limit).all()
    items = []
    for row in rows:
        access = _target_access(user, "blog", row)
        restricted = not access["granted"]
        items.append(
            {
                "id": row.id,
                "title": row.title,
                "subtitle": row.category.name if row.category else "随笔",
                "url": _target_url("blog", row),
                "restricted": restricted,
                "snippet": None if restricted else _snippet(row.content_md, keyword),
            }
        )
    return items


def search_pages(keyword: str, limit: int = 8) -> list[dict]:
    pattern = f"%{keyword}%"
    rows = (
        Page.query.filter(or_(Page.title.like(pattern), Page.content_md.like(pattern)))
        .order_by(Page.sort.asc(), Page.id.asc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": row.id,
            "title": row.title,
            "subtitle": "页面",
            "url": f"/about/{row.path}",
            "restricted": False,
            "snippet": _snippet(row.content_md, keyword),
        }
        for row in rows
    ]


def search_albums(user, keyword: str, limit: int = 8) -> list[dict]:
    pattern = f"%{keyword}%"
    items: list[dict] = []
    albums = (
        Album.query.filter(
            Album.is_system.is_(False),
            or_(Album.name.like(pattern), Album.description.like(pattern)),
        )
        .order_by(Album.id.asc())
        .limit(limit)
        .all()
    )
    for row in albums:
        items.append(
            {
                "id": row.id,
                "title": row.name,
                "subtitle": "相册",
                "url": f"/albums/{row.id}",
                "restricted": False,
                "snippet": _snippet(row.description, keyword),
            }
        )

    stmt = Volume.query.options(joinedload(Volume.album)).filter(
        or_(Volume.name.like(pattern), Volume.description.like(pattern))
    )
    if not _is_owner(user):
        stmt = stmt.filter(Volume.access_type != "hidden")
    volumes = stmt.order_by(Volume.id.asc()).limit(limit).all()
    for row in volumes:
        access = _target_access(user, "volume", row)
        restricted = not access["granted"]
        items.append(
            {
                "id": row.id,
                "title": row.name,
                "subtitle": row.album.name if row.album else "相册卷",
                "url": _target_url("volume", row),
                "restricted": restricted,
                "snippet": None if restricted else _snippet(row.description, keyword),
            }
        )
    return items[: limit * 2]


def search_trips(keyword: str, limit: int = 8) -> list[dict]:
    pattern = f"%{keyword}%"
    items: list[dict] = []
    trips = (
        Trip.query.filter(or_(Trip.name.like(pattern), Trip.description.like(pattern)))
        .order_by(Trip.start_date.desc(), Trip.id.desc())
        .limit(limit)
        .all()
    )
    for row in trips:
        items.append(
            {
                "id": row.id,
                "title": row.name,
                "subtitle": "行程",
                "url": f"/trips/{row.id}",
                "restricted": False,
                "snippet": _snippet(row.description, keyword),
            }
        )

    footprints = (
        Footprint.query.filter(
            or_(
                Footprint.city.like(pattern),
                Footprint.district.like(pattern),
                Footprint.tile_name.like(pattern),
                Footprint.title.like(pattern),
                Footprint.description.like(pattern),
            )
        )
        .order_by(Footprint.arrive_date.desc(), Footprint.id.desc())
        .limit(limit)
        .all()
    )
    for row in footprints:
        items.append(
            {
                "id": row.id,
                "title": _target_title("footprint", row),
                "subtitle": " · ".join(
                    part for part in (row.city, row.district) if part
                )
                or "足迹",
                "url": _target_url("footprint", row),
                "restricted": False,
                "snippet": _snippet(row.description, keyword),
            }
        )
    return items[: limit * 2]


def search_games(keyword: str, limit: int = 8) -> list[dict]:
    pattern = f"%{keyword}%"
    stmt = Game.query.filter(
        or_(
            Game.name.like(pattern),
            Game.review_title.like(pattern),
            Game.review_md.like(pattern),
        )
    )
    rows = stmt.order_by(Game.sealed_at.desc(), Game.id.desc()).limit(limit).all()
    seen = {row.id for row in rows}
    if keyword and len(rows) < limit:
        lowered = keyword.lower()
        extra_ids: list[int] = []
        candidates = (
            Game.query.with_entities(Game.id, Game.tags)
            .order_by(Game.sealed_at.desc(), Game.id.desc())
            .all()
        )
        for game_id, tags in candidates:
            if game_id in seen:
                continue
            if any(lowered in (tag or "").lower() for tag in (tags or [])):
                extra_ids.append(game_id)
                seen.add(game_id)
            if len(rows) + len(extra_ids) >= limit:
                break
        if extra_ids:
            extra_rows = Game.query.filter(Game.id.in_(extra_ids)).all()
            by_id = {row.id: row for row in extra_rows}
            rows.extend(by_id[game_id] for game_id in extra_ids if game_id in by_id)
    return [
        {
            "id": row.id,
            "title": row.name,
            "subtitle": " · ".join(row.tags or []) or "游戏",
            "url": f"/games/{row.id}",
            "restricted": False,
            "snippet": _snippet(row.review_md, keyword),
        }
        for row in rows[:limit]
    ]


def _comment_item(user, row, target_kind: str, target, keyword: str) -> dict | None:
    access = _target_access(user, target_kind, target)
    if not access["granted"]:
        return None
    return {
        "id": row.id,
        "title": _target_title(target_kind, target),
        "subtitle": f"评论 · {TARGET_LABELS.get(target_kind, target_kind)}",
        "url": _target_url(target_kind, target),
        "restricted": False,
        "snippet": _snippet(row.content, keyword),
    }


def _target_map(pairs: set[tuple[str, int]]) -> dict[tuple[str, int], object]:
    grouped: dict[str, set[int]] = {}
    for target_kind, target_id in pairs:
        grouped.setdefault(target_kind, set()).add(target_id)
    result: dict[tuple[str, int], object] = {}
    for target_kind, ids in grouped.items():
        model = TARGET_MODELS.get(target_kind)
        if model is None:
            continue
        for row in model.query.filter(model.id.in_(ids)).all():
            result[(target_kind, row.id)] = row
    return result


def search_comments(user, keyword: str, limit: int = 8) -> list[dict]:
    pattern = f"%{keyword}%"
    items: list[dict] = []
    comments = (
        Comment.query.filter(Comment.content.like(pattern), Comment.status != "spam")
        .order_by(Comment.created_at.desc(), Comment.id.desc())
        .limit(limit * 3)
        .all()
    )
    comment_pairs = {
        (comment.target_type, comment.target_id)
        for comment in comments
        if comment.target_type in TARGET_MODELS
    }
    targets = _target_map(comment_pairs)
    for comment in comments:
        if comment.target_type not in TARGET_MODELS:
            continue
        target = targets.get((comment.target_type, comment.target_id))
        if target is None:
            continue
        if (
            getattr(target, "access_type", "public") == "hidden"
            and not _is_owner(user)
        ):
            continue
        item = _comment_item(
            user, comment, comment.target_type, target, keyword
        )
        if item is not None:
            items.append(item)

    replies = (
        Reply.query.filter(Reply.content.like(pattern), Reply.status != "spam")
        .order_by(Reply.created_at.desc(), Reply.id.desc())
        .limit(limit * 3)
        .all()
    )
    reply_comments: dict[int, Comment] = {}
    if replies:
        comment_ids = {reply.comment_id for reply in replies if reply.comment_id}
        reply_comments = {
            row.id: row
            for row in Comment.query.filter(Comment.id.in_(comment_ids)).all()
        }
    reply_pairs = {
        (comment.target_type, comment.target_id)
        for comment in reply_comments.values()
        if comment.status != "spam" and comment.target_type in TARGET_MODELS
    }
    reply_targets = _target_map(reply_pairs)
    for reply in replies:
        comment = reply_comments.get(reply.comment_id)
        if comment is None or comment.status == "spam":
            continue
        if comment.target_type not in TARGET_MODELS:
            continue
        target = reply_targets.get((comment.target_type, comment.target_id))
        if target is None:
            continue
        if (
            getattr(target, "access_type", "public") == "hidden"
            and not _is_owner(user)
        ):
            continue
        item = _comment_item(
            user, reply, comment.target_type, target, keyword
        )
        if item is not None:
            items.append(item)

    return items[:limit]


def search_shuoshuo(keyword: str, limit: int = 8) -> list[dict]:
    pattern = f"%{keyword}%"
    rows = (
        Shuoshuo.query.filter(Shuoshuo.content.like(pattern))
        .order_by(Shuoshuo.created_at.desc(), Shuoshuo.id.desc())
        .limit(limit)
        .all()
    )
    items = []
    for row in rows:
        text = row.content or ""
        title = text if len(text) <= 40 else text[:40].rstrip() + "…"
        items.append(
            {
                "id": row.id,
                "title": title,
                "subtitle": f"说说 · {(row.created_at.strftime('%Y-%m-%d') if row.created_at else '')}".strip(" ·"),
                "url": f"/shuoshuo?id={row.id}",
                "restricted": False,
                "snippet": _snippet(text, keyword),
            }
        )
    return items


def search_all(user, keyword: str) -> dict:
    query = (keyword or "").strip()
    if not query:
        return {"query": "", "total": 0, "groups": []}

    groups = [
        {"type": "shuoshuo", "label": "说说", "items": search_shuoshuo(query)},
        {"type": "blog", "label": "随笔", "items": search_blogs(user, query)},
        {"type": "page", "label": "页面", "items": search_pages(query)},
        {"type": "album", "label": "相册", "items": search_albums(user, query)},
        {"type": "trip", "label": "足迹", "items": search_trips(query)},
        {"type": "game", "label": "游戏", "items": search_games(query)},
        {"type": "comment", "label": "评论", "items": search_comments(user, query)},
    ]
    groups = [group for group in groups if group["items"]]
    return {
        "query": query,
        "total": sum(len(group["items"]) for group in groups),
        "groups": groups,
    }
