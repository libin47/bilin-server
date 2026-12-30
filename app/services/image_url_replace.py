from __future__ import annotations

import re
from urllib.parse import urlparse

from app.extensions import db
from app.models.content import Blog
from app.models.game import Game
from app.services.content import BLOG_VOLUME, refresh_content_images
from app.services.game import sync_game_images
from app.services.images import base_url
from app.utils.errors import ApiError

MAX_SAMPLES = 20


def _normalize_base(value, label: str) -> str:
    text = str(value or "").strip().rstrip("/")
    if not text:
        raise ApiError(422, f"请填写{label}")
    if any(ch.isspace() for ch in text):
        raise ApiError(422, f"{label}格式不正确")
    parsed = urlparse(text)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.netloc
        or parsed.query
        or parsed.fragment
        or parsed.username
        or parsed.password
    ):
        raise ApiError(422, f"{label}需为合法的 http(s) 地址")
    return text


def _build_pattern(old_base: str) -> re.Pattern[str]:
    escaped = re.escape(old_base)
    return re.compile(
        rf"(?P<base>{escaped})"
        rf"(?P<rest>/[^\s)\]\"'<>]*?\.(?:jpe?g|png|webp|gif|avif)"
        rf"(?:\?[^\s)\]\"'<>]*)?(?:#[^\s)\]\"'<>]*)?)"
        rf"(?![A-Za-z0-9._-])",
        re.IGNORECASE,
    )


def _replace_text(
    text: str, pattern: re.Pattern[str], new_base: str
) -> tuple[str, int, str | None, str | None]:
    count = 0
    first_before: str | None = None
    first_after: str | None = None

    def replace(match: re.Match[str]) -> str:
        nonlocal count, first_before, first_after
        count += 1
        if first_before is None:
            first_before = match.group(0)
            first_after = new_base + match.group("rest")
        return new_base + match.group("rest")

    updated = pattern.sub(replace, text or "")
    return updated, count, first_before, first_after


def replace_image_urls(old_base_value, *, dry_run: bool = True) -> dict:
    old_base = _normalize_base(old_base_value, "旧图床地址")
    new_base = _normalize_base(base_url(), "当前图床地址")
    if old_base.lower() == new_base.lower():
        raise ApiError(422, "旧图床地址与当前图床地址相同，无需替换")

    pattern = _build_pattern(old_base)
    blog_changes: list[tuple[Blog, str]] = []
    game_changes: list[tuple[Game, str]] = []
    samples: list[dict] = []
    total = 0

    for blog in Blog.query.order_by(Blog.id.asc()).all():
        updated, count, before, after = _replace_text(
            blog.content_md or "", pattern, new_base
        )
        if not count:
            continue
        total += count
        blog_changes.append((blog, updated))
        if len(samples) < MAX_SAMPLES:
            samples.append(
                {
                    "target_type": "blog",
                    "target_id": blog.id,
                    "title": blog.title,
                    "replacements": count,
                    "before": before,
                    "after": after,
                }
            )

    for game in Game.query.order_by(Game.id.asc()).all():
        updated, count, before, after = _replace_text(
            game.review_md or "", pattern, new_base
        )
        if not count:
            continue
        total += count
        game_changes.append((game, updated))
        if len(samples) < MAX_SAMPLES:
            samples.append(
                {
                    "target_type": "game",
                    "target_id": game.id,
                    "title": game.name,
                    "replacements": count,
                    "before": before,
                    "after": after,
                }
            )

    result = {
        "old_base": old_base,
        "new_base": new_base,
        "dry_run": dry_run,
        "blogs_matched": len(blog_changes),
        "games_matched": len(game_changes),
        "total_replacements": total,
        "updated_blogs": 0,
        "updated_games": 0,
        "samples": samples,
    }
    if dry_run:
        return result

    try:
        for blog, updated in blog_changes:
            blog.content_md = updated
            refresh_content_images(updated, BLOG_VOLUME, "blog", blog.id)
        for game, updated in game_changes:
            game.review_md = updated
            sync_game_images(game)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    result["updated_blogs"] = len(blog_changes)
    result["updated_games"] = len(game_changes)
    return result
