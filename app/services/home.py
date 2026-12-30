from __future__ import annotations

import random
import re

from sqlalchemy import func
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models.album import Album, Volume, VolumeImage
from app.models.content import Blog, Page
from app.models.home import HomeTheme, StaticHomeBackground
from app.models.image import Image, ImageRef
from app.models.trip import Footprint
from app.models.user import User
from app.services.access import evaluate_access
from app.services.album import volume_cover_meta_map
from app.services.collection import latest_items as latest_link_items
from app.services.content import collect_image_hashes
from app.services.friend import active_friends
from app.services.gallery import archive_image
from app.services.game import game_status, ordered_games
from app.services.images import (
    EMPTY_IMAGE_META,
    base_url,
    image_meta,
    image_meta_map,
    image_url,
    resolve_image_hash,
)
from app.services.settings import get_setting, set_setting
from app.services.shuoshuo import latest_shuoshuos
from app.services.trip import ordered_trips
from app.utils.errors import ApiError
from app.utils.time import iso

HOME_VOLUME = "首页配置卷"
HOME_MODES = ("static", "image")
INTERACTION_ACTIONS = ("external", "internal", "popup")
MAX_INTERACTIONS = 50
EXCERPT_LENGTH = 120

_MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_MD_FENCE_RE = re.compile(r"```[\s\S]*?```")
_MD_HTML_RE = re.compile(r"<[^>]+>")
_MD_LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_MD_MARK_RE = re.compile(r"[*_`>#~|]+")


def _excerpt(markdown: str, limit: int = EXCERPT_LENGTH) -> str:
    """把 markdown 正文压成纯文本摘要，供首页随笔卡片使用。"""
    text = _MD_FENCE_RE.sub(" ", markdown or "")
    text = _MD_IMAGE_RE.sub(" ", text)
    text = _MD_LINK_RE.sub(r"\1", text)
    text = _MD_HTML_RE.sub(" ", text)
    text = _MD_MARK_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "…"



def _is_owner(user) -> bool:
    return user is not None and user.role == "owner"


def _ensure_image(digest: str | None) -> str:
    return resolve_image_hash(digest, "图片")


def _number(
    value, label: str, minimum: float, maximum: float, digits: int = 2
) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ApiError(422, f"{label}格式不正确") from exc
    if number < minimum or number > maximum:
        raise ApiError(422, f"{label}需在 {minimum} 到 {maximum} 之间")
    return round(number, digits)


def normalize_interactions(raw) -> list[dict]:
    """校验交互点（百分比坐标）并补全默认值。"""
    items: list[dict] = []
    for entry in raw or []:
        if not isinstance(entry, dict):
            raise ApiError(422, "交互点格式不正确")
        action = str(entry.get("action") or "").strip()
        if action not in INTERACTION_ACTIONS:
            raise ApiError(422, f"未知的交互类型：{action}")
        link = str(entry.get("link") or "").strip() or None
        if action == "external" and not (link or "").startswith(("http://", "https://")):
            raise ApiError(422, "外部跳转需要 http(s) 链接")
        if action == "internal" and not (link or "").startswith("/"):
            raise ApiError(422, "内部跳转需要以 / 开头的路径")
        image = (
            _ensure_image(str(entry.get("image_hash") or "").strip() or None)
            or None
        )
        display = (
            _ensure_image(
                str(entry.get("display_image_hash") or "").strip() or None
            )
            or None
        )
        click = (
            _ensure_image(str(entry.get("click_image_hash") or "").strip() or None)
            or None
        )
        try:
            delay = int(entry.get("delay_ms", 300))
        except (TypeError, ValueError) as exc:
            raise ApiError(422, "跳转延迟格式不正确") from exc
        if delay < 0 or delay > 10000:
            raise ApiError(422, "跳转延迟需在 0 到 10000 毫秒之间")
        items.append(
            {
                "x": _number(entry.get("x"), "中心横坐标", 0, 100),
                "y": _number(entry.get("y"), "中心纵坐标", 0, 100),
                "scale": _number(entry.get("scale"), "缩放系数", 0.05, 10, digits=3),
                "action": action,
                "link": link[:500] if link else None,
                "delay_ms": delay,
                "image_hash": image,
                "display_image_hash": display,
                "click_image_hash": click,
            }
        )
    if len(items) > MAX_INTERACTIONS:
        raise ApiError(422, f"交互点最多 {MAX_INTERACTIONS} 个")
    return items


def _sync_theme_images(theme: HomeTheme) -> None:
    ImageRef.query.filter_by(ref_type="home_theme", ref_id=theme.id).delete(
        synchronize_session=False
    )
    if theme.board_hash:
        archive_image(
            theme.board_hash,
            HOME_VOLUME,
            ref_type="home_theme",
            ref_id=theme.id,
            slot="board",
        )
    for index, item in enumerate(theme.interactions or []):
        if item.get("image_hash"):
            archive_image(
                item["image_hash"],
                HOME_VOLUME,
                ref_type="home_theme",
                ref_id=theme.id,
                slot=f"image_{index}",
            )
        if item.get("display_image_hash"):
            archive_image(
                item["display_image_hash"],
                HOME_VOLUME,
                ref_type="home_theme",
                ref_id=theme.id,
                slot=f"display_{index}",
            )
        if item.get("click_image_hash"):
            archive_image(
                item["click_image_hash"],
                HOME_VOLUME,
                ref_type="home_theme",
                ref_id=theme.id,
                slot=f"click_{index}",
            )
    db.session.flush()


def _sync_background_image(row: StaticHomeBackground) -> None:
    ImageRef.query.filter_by(ref_type="home_background", ref_id=row.id).delete(
        synchronize_session=False
    )
    archive_image(
        row.image_hash,
        HOME_VOLUME,
        ref_type="home_background",
        ref_id=row.id,
        slot="background",
    )


def interaction_payload(item: dict, *, admin: bool = False) -> dict:
    image = image_meta(item.get("image_hash"))
    display = image_meta(item.get("display_image_hash"))
    click = image_meta(item.get("click_image_hash"))
    payload = {
        "x": item.get("x", 0),
        "y": item.get("y", 0),
        "scale": item.get("scale", 1),
        "action": item.get("action", "internal"),
        "link": item.get("link"),
        "delay_ms": item.get("delay_ms", 300),
        "image_url": image["url"],
        "image_color": image["dominant_color"],
        "image_lqip": image["lqip"],
        "image_width": image["width"],
        "image_height": image["height"],
        "display_image_url": display["url"],
        "display_image_color": display["dominant_color"],
        "display_image_lqip": display["lqip"],
        "display_image_width": display["width"],
        "display_image_height": display["height"],
        "click_image_url": click["url"],
        "click_image_color": click["dominant_color"],
        "click_image_lqip": click["lqip"],
        "click_image_width": click["width"],
        "click_image_height": click["height"],
    }
    if admin:
        payload["image_hash"] = item.get("image_hash")
        payload["display_image_hash"] = item.get("display_image_hash")
        payload["click_image_hash"] = item.get("click_image_hash")
    return payload


def theme_brief(theme: HomeTheme) -> dict:
    meta = image_meta(theme.board_hash)
    return {
        "id": theme.id,
        "name": theme.name,
        "board_url": meta["url"],
        "board_color": meta["dominant_color"],
        "board_lqip": meta["lqip"],
        "board_width": meta["width"],
        "board_height": meta["height"],
        "is_default": bool(theme.is_default),
    }


def theme_payload(theme: HomeTheme, *, admin: bool = False) -> dict:
    meta = image_meta(theme.board_hash)
    return {
        "id": theme.id,
        "name": theme.name,
        "board_hash": theme.board_hash,
        "board_url": meta["url"],
        "board_color": meta["dominant_color"],
        "board_lqip": meta["lqip"],
        "board_width": meta["width"],
        "board_height": meta["height"],
        "is_default": bool(theme.is_default),
        "interactions": [
            interaction_payload(item, admin=admin)
            for item in (theme.interactions or [])
        ],
        "created_at": iso(theme.created_at),
        "updated_at": iso(theme.updated_at),
    }


def background_payload(row: StaticHomeBackground) -> dict:
    meta = image_meta(row.image_hash)
    return {
        "id": row.id,
        "image_hash": row.image_hash,
        "image_url": meta["url"],
        "dominant_color": meta["dominant_color"],
        "lqip": meta["lqip"],
        "sort": row.sort,
        "created_at": iso(row.created_at),
    }


def ordered_themes() -> list[HomeTheme]:
    return HomeTheme.query.order_by(
        HomeTheme.is_default.desc(), HomeTheme.id.asc()
    ).all()


def ordered_backgrounds() -> list[StaticHomeBackground]:
    return StaticHomeBackground.query.order_by(
        StaticHomeBackground.sort.asc(), StaticHomeBackground.id.asc()
    ).all()


def default_theme_id() -> int | None:
    theme = HomeTheme.query.filter_by(is_default=True).order_by(HomeTheme.id.asc()).first()
    return theme.id if theme else None


def home_mode() -> str:
    mode = str(get_setting("home.mode") or "static").strip().lower()
    return mode if mode in HOME_MODES else "static"


def set_home_mode(mode: str) -> str:
    value = (mode or "").strip().lower()
    if value not in HOME_MODES:
        raise ApiError(422, "首页模式只能是 static 或 image")
    set_setting("home.mode", value)
    db.session.commit()
    return value


def _motto() -> str | None:
    owner = User.query.filter_by(role="owner").first()
    if owner is None:
        return None
    mottos = [item.content for item in owner.mottos if (item.content or "").strip()]
    return random.choice(mottos) if mottos else None


def _blog_items(user, limit: int = 3) -> list[dict]:
    stmt = Blog.query.options(joinedload(Blog.category))
    if not _is_owner(user):
        stmt = stmt.filter(Blog.access_type != "hidden")
    rows = stmt.order_by(Blog.created_at.desc(), Blog.id.desc()).limit(limit).all()
    host = base_url().rstrip("/")
    first_hashes = {
        blog.id: (collect_image_hashes(blog.content_md or "") or [None])[0]
        for blog in rows
    }
    covers = image_meta_map(list(first_hashes.values()), host=host)
    items = []
    for blog in rows:
        access = evaluate_access(
            user, blog.access_type, blog.access_payload, "blog", blog.id
        )
        cover = covers.get(first_hashes.get(blog.id)) or EMPTY_IMAGE_META
        items.append(
            {
                "id": blog.id,
                "title": blog.title,
                "category_id": blog.category_id,
                "category_name": blog.category.name if blog.category else None,
                "restricted": not access["granted"],
                "summary": ""
                if not access["granted"]
                else _excerpt(blog.content_md or ""),
                "cover_url": cover["url"],
                "cover_color": cover["dominant_color"],
                "cover_lqip": cover["lqip"],
                "created_at": iso(blog.created_at),
            }
        )
    return items


def _volume_items(user, limit: int = 6) -> list[dict]:
    stmt = (
        Volume.query.options(joinedload(Volume.album))
        .join(Album, Volume.album_id == Album.id)
        .filter(Album.is_system.is_(False))
    )
    if not _is_owner(user):
        stmt = stmt.filter(Volume.access_type != "hidden")
    rows = (
        stmt.order_by(Volume.updated_at.desc(), Volume.id.desc()).limit(limit).all()
    )
    covers = volume_cover_meta_map(rows)
    items = []
    for volume in rows:
        access = evaluate_access(
            user, volume.access_type, volume.access_payload, "volume", volume.id
        )
        cover = covers.get(volume.id) or EMPTY_IMAGE_META
        items.append(
            {
                "id": volume.id,
                "album_id": volume.album_id,
                "album_name": volume.album.name if volume.album else None,
                "name": volume.name,
                "cover_url": cover["url"],
                "cover_color": cover["dominant_color"],
                "cover_lqip": cover["lqip"],
                "restricted": not access["granted"],
                "updated_at": iso(volume.updated_at),
            }
        )
    return items


def _game_items(limit: int = 6) -> list[dict]:
    games = [game for game in ordered_games() if game_status(game) != "wishlist"][
        :limit
    ]
    covers = image_meta_map([game.cover_hash for game in games])
    items = []
    for game in games:
        cover = covers.get(game.cover_hash) or EMPTY_IMAGE_META
        items.append(
            {
                "id": game.id,
                "name": game.name,
                "cover_url": cover["url"],
                "cover_color": cover["dominant_color"],
                "cover_lqip": cover["lqip"],
                "score": game.score or 0,
                "completed": bool(game.completed),
                "status": game_status(game),
                "sealed_at": iso(game.sealed_at),
                "started_at": iso(game.started_at),
            }
        )
    return items


def _trip_items(limit: int = 3) -> list[dict]:
    """首页足迹块：最近三段行程及各自带坐标的足迹，用于在地图上连线。"""
    rows = ordered_trips()[:limit]
    trip_ids = [trip.id for trip in rows]
    grouped: dict[int, list[Footprint]] = {trip_id: [] for trip_id in trip_ids}
    if trip_ids:
        footprint_rows = (
            Footprint.query.filter(Footprint.trip_id.in_(trip_ids))
            .order_by(Footprint.sort.asc(), Footprint.id.asc())
            .all()
        )
        for footprint in footprint_rows:
            grouped[footprint.trip_id].append(footprint)
    covers = image_meta_map([trip.cover_hash for trip in rows])
    items = []
    for index, trip in enumerate(rows):
        footprints = grouped.get(trip.id, [])
        points = []
        for footprint in footprints:
            if footprint.lat is None or footprint.lng is None:
                continue
            points.append(
                {
                    "id": footprint.id,
                    "type": footprint.type,
                    "city": footprint.city,
                    "title": footprint.title,
                    "lat": footprint.lat,
                    "lng": footprint.lng,
                    "arrive_date": footprint.arrive_date.isoformat()
                    if footprint.arrive_date
                    else None,
                }
            )
        cover = covers.get(trip.cover_hash) or EMPTY_IMAGE_META
        items.append(
            {
                "id": trip.id,
                "name": trip.name,
                "description": trip.description or "",
                "start_date": trip.start_date.isoformat() if trip.start_date else None,
                "end_date": trip.end_date.isoformat() if trip.end_date else None,
                "cover_url": cover["url"],
                "cover_color": cover["dominant_color"],
                "cover_lqip": cover["lqip"],
                "footprint_count": len(footprints),
                "color_index": index,
                "footprints": points,
            }
        )
    return items


def _friend_items(limit: int = 24) -> list[dict]:
    friends = active_friends()[:limit]
    covers = image_meta_map([friend.avatar_hash for friend in friends])
    items = []
    for friend in friends:
        cover = covers.get(friend.avatar_hash) or EMPTY_IMAGE_META
        items.append(
            {
                "id": friend.id,
                "nickname": friend.nickname,
                "avatar_url": cover["url"] or friend.avatar_external,
                "url": friend.url,
                "description": friend.description,
            }
        )
    return items


def _page_items() -> list[dict]:
    rows = Page.query.order_by(Page.sort.asc(), Page.id.asc()).all()
    return [
        {
            "id": row.id,
            "title": row.title,
            "path": row.path,
            "summary": _excerpt(row.content_md or ""),
        }
        for row in rows
    ]


def public_home(user) -> dict:
    themes = [theme_brief(theme) for theme in ordered_themes()]
    background_rows = ordered_backgrounds()
    background_meta = image_meta_map(
        [row.image_hash for row in background_rows]
    )
    return {
        "mode": home_mode(),
        "backgrounds": [
            {
                "id": row.id,
                "url": (background_meta.get(row.image_hash) or EMPTY_IMAGE_META)["url"],
                "dominant_color": (
                    background_meta.get(row.image_hash) or EMPTY_IMAGE_META
                )["dominant_color"],
                "lqip": (background_meta.get(row.image_hash) or EMPTY_IMAGE_META)["lqip"],
            }
            for row in background_rows
        ],
        "motto": _motto(),
        "latest_shuoshuo": latest_shuoshuos(5),
        "latest_blogs": _blog_items(user),
        "latest_volumes": _volume_items(user),
        "latest_games": _game_items(),
        "latest_trips": _trip_items(),
        "latest_collections": latest_link_items("collection", 4),
        "latest_sites": latest_link_items("site", 4),
        "pages": _page_items(),
        "friends": _friend_items(),
        "themes": themes,
        "default_theme_id": default_theme_id(),
    }


def public_theme_list() -> dict:
    return {
        "items": [theme_brief(theme) for theme in ordered_themes()],
        "default_theme_id": default_theme_id(),
    }


def public_theme_detail(theme_id: int) -> dict:
    theme = db.session.get(HomeTheme, theme_id)
    if theme is None:
        raise ApiError(404, "首页主题不存在")
    return theme_payload(theme)


def create_background(payload: dict) -> StaticHomeBackground:
    digest = _ensure_image((payload.get("image_hash") or "").strip())
    if not digest:
        raise ApiError(422, "请先上传背景图片")
    row = StaticHomeBackground(image_hash=digest)
    max_sort = db.session.query(func.max(StaticHomeBackground.sort)).scalar() or 0
    row.sort = max_sort + 1
    db.session.add(row)
    db.session.flush()
    _sync_background_image(row)
    db.session.commit()
    return row


def delete_background(row: StaticHomeBackground) -> None:
    ImageRef.query.filter_by(ref_type="home_background", ref_id=row.id).delete(
        synchronize_session=False
    )
    db.session.delete(row)
    db.session.commit()


def _clear_default() -> None:
    HomeTheme.query.filter_by(is_default=True).update(
        {"is_default": False}, synchronize_session=False
    )


def create_theme(payload: dict) -> HomeTheme:
    name = (payload.get("name") or "").strip()
    digest = _ensure_image((payload.get("board_hash") or "").strip())
    if not name:
        raise ApiError(422, "请填写主题名称")
    if not digest:
        raise ApiError(422, "请先上传主题底板图片")
    interactions = normalize_interactions(payload.get("interactions"))
    first = HomeTheme.query.count() == 0
    if first or payload.get("is_default"):
        _clear_default()
    theme = HomeTheme(
        name=name[:120],
        board_hash=digest,
        is_default=first or bool(payload.get("is_default")),
        interactions=interactions,
    )
    db.session.add(theme)
    db.session.flush()
    _sync_theme_images(theme)
    db.session.commit()
    return theme


def update_theme(theme: HomeTheme, payload: dict) -> HomeTheme:
    if "name" in payload:
        name = (payload.get("name") or "").strip()
        if not name:
            raise ApiError(422, "请填写主题名称")
        theme.name = name[:120]
    if "board_hash" in payload:
        digest = _ensure_image((payload.get("board_hash") or "").strip())
        if not digest:
            raise ApiError(422, "请先上传主题底板图片")
        theme.board_hash = digest
    if "interactions" in payload:
        theme.interactions = normalize_interactions(payload.get("interactions"))
    if payload.get("is_default"):
        _clear_default()
        theme.is_default = True
    elif "is_default" in payload:
        theme.is_default = False
    db.session.flush()
    _sync_theme_images(theme)
    db.session.commit()
    return theme


def delete_theme(theme: HomeTheme) -> None:
    """删除主题配置：保留首页配置卷中的图片文件。"""
    ImageRef.query.filter_by(ref_type="home_theme", ref_id=theme.id).delete(
        synchronize_session=False
    )
    db.session.delete(theme)
    db.session.commit()


def set_default_theme(theme: HomeTheme) -> HomeTheme:
    _clear_default()
    theme.is_default = True
    db.session.commit()
    return theme
