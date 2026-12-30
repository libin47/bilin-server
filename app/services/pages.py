from __future__ import annotations

import re

from app.utils.errors import ApiError

# 前端顶级路由前缀全集（PLAN §22），页面 path 不得与之冲突
RESERVED_PATHS = frozenset(
    {
        "admin",
        "api",
        "blog",
        "blogs",
        "album",
        "albums",
        "game",
        "games",
        "trip",
        "trips",
        "footprint",
        "footprints",
        "page",
        "pages",
        "friend",
        "friends",
        "timeline",
        "search",
        "login",
        "register",
        "reset-password",
        "sitemap",
        "robots",
        "about",
        "images",
        "upload",
        "assets",
        "static",
        "favicon.ico",
    }
)

PATH_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def validate_page_path(path: str) -> str:
    value = (path or "").strip().lower()
    if not PATH_RE.match(value):
        raise ApiError(422, "页面路径仅允许单段小写字母、数字与连字符，且不能以 _ 开头")
    if value in RESERVED_PATHS:
        raise ApiError(422, f"页面路径与系统路由冲突：{value}")
    return value
