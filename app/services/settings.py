from __future__ import annotations

import re
from urllib.parse import urlparse

from flask import current_app, g, has_request_context

from app.extensions import db
from app.models.image import Image, ImageRef
from app.models.setting import Setting
from app.models.user import OwnerMotto, User, UserSocial
from app.utils.auth import hash_password, verify_password
from app.utils.errors import ApiError

DEFAULT_SETTINGS = {
    "site.front_title": "守望者的麦田",
    "site.admin_title": "Bilin 管理后台",
    "site.logo_hash": "",
    "site.icon_hash": "",
    "site.login_bg_owner_hash": "",
    "site.login_bg_guest_hash": "",
    "site.icp": "",
    "site.police_record": "",
    "site.copyright": "© 2026 守望者的麦田",
    "site.blog_shelf_desc": "每本书是一段时光，翻开目录，挑一篇读读。",
    "site.game_gallery_desc": "正在玩的排在前面，其余按封存时间、启程时间倒序陈列。",
    "site.album_gallery_desc": "一册一卷，都是走过的光景。",
    "site.footprint_gallery_desc": "海图上被涂色的地方，都是住过或路过的地方。有些只待了两天，有些至今还在。",
    "site.about_desc": "关于这片麦田、关于我，以及一些想说的话。",
    "site.about_default_path": "",
    "site.collection_gallery_desc": "收藏的其他网站的好东西，散落在各处。",
    "site.site_gallery_desc": "我的其他站点，各自生长。",
    "site.seo_keywords": "",
    "site.seo_description": "",
    "home.mode": "static",
    "comment.enabled": True,
    "comment.block_words": "",
    "comment.show_region": False,
    "mail.enabled": False,
    "mail.host": "smtp.qq.com",
    "mail.port": 465,
    "mail.user": "",
    "mail.password": "",
    "mail.from": "",
    "image.base_url": "",
    "map.provider": "amap",
    "map.key": "",
    "game.steamgriddb_api_key": "",
}

HASH_RE = re.compile(r"^[0-9a-f]{64}$")
USERNAME_RE = re.compile(r"^[A-Za-z0-9_-]{2,32}$")
SOCIAL_PLATFORMS = (
    "github",
    "qq",
    "weibo",
    "bilibili",
    "steam",
    "twitter",
    "x",
    "telegram",
    "zhihu",
    "douyin",
    "xiaohongshu",
    "email",
    "website",
)
MAX_SOCIALS = 20
MAX_MOTTOS = 20
MAX_MOTTO_LENGTH = 120
MAP_PROVIDERS = ("amap", "tencent", "baidu")


def _settings_cache() -> dict | None:
    if not has_request_context():
        return None
    cache = getattr(g, "_settings_cache", None)
    if cache is None:
        cache = {}
        g._settings_cache = cache
    return cache


def get_setting(key: str):
    cache = _settings_cache()
    if cache is not None and key in cache:
        return cache[key]
    row = db.session.get(Setting, key)
    value = row.value if row is not None else DEFAULT_SETTINGS.get(key)
    if cache is not None:
        cache[key] = value
    return value


def set_setting(key: str, value) -> None:
    cache = _settings_cache()
    if cache is not None:
        cache.pop(key, None)
    row = db.session.get(Setting, key)
    if row is None:
        db.session.add(Setting(key=key, value=value))
    else:
        row.value = value


def all_settings() -> dict:
    merged = dict(DEFAULT_SETTINGS)
    for row in Setting.query.all():
        merged[row.key] = row.value
    return merged


def seed_settings() -> int:
    created = 0
    for key, value in DEFAULT_SETTINGS.items():
        if db.session.get(Setting, key) is None:
            if key == "image.base_url":
                value = current_app.config["IMAGE_BASE_URL"]
            db.session.add(Setting(key=key, value=value))
            created += 1
    if created:
        db.session.commit()
    return created


def _image_hash(value, label: str) -> str:
    from app.services.images import resolve_image_hash

    return resolve_image_hash(value, label)


def _site_admin_payload(settings: dict) -> dict:
    from app.services.images import image_url

    def pair(field: str) -> tuple[str, str | None]:
        digest = settings.get(f"site.{field}") or ""
        return digest, image_url(digest) if digest else None

    logo_hash, logo_url = pair("logo_hash")
    icon_hash, icon_url = pair("icon_hash")
    owner_bg_hash, owner_bg_url = pair("login_bg_owner_hash")
    guest_bg_hash, guest_bg_url = pair("login_bg_guest_hash")
    return {
        "front_title": settings["site.front_title"],
        "admin_title": settings["site.admin_title"],
        "logo_hash": logo_hash,
        "logo_url": logo_url,
        "icon_hash": icon_hash,
        "icon_url": icon_url,
        "login_bg_owner_hash": owner_bg_hash,
        "login_bg_owner_url": owner_bg_url,
        "login_bg_guest_hash": guest_bg_hash,
        "login_bg_guest_url": guest_bg_url,
        "icp": settings["site.icp"],
        "police_record": settings["site.police_record"],
        "copyright": settings.get("site.copyright") or "",
        "blog_shelf_desc": settings.get("site.blog_shelf_desc") or "",
        "game_gallery_desc": settings.get("site.game_gallery_desc") or "",
        "album_gallery_desc": settings.get("site.album_gallery_desc") or "",
        "footprint_gallery_desc": settings.get("site.footprint_gallery_desc") or "",
        "about_desc": settings.get("site.about_desc") or "",
        "about_default_path": settings.get("site.about_default_path") or "",
        "collection_gallery_desc": settings.get("site.collection_gallery_desc") or "",
        "site_gallery_desc": settings.get("site.site_gallery_desc") or "",
    }


def _seo_admin_payload(settings: dict) -> dict:
    return {
        "keywords": settings.get("site.seo_keywords") or "",
        "description": settings.get("site.seo_description") or "",
    }


def _comment_admin_payload(settings: dict) -> dict:
    return {
        "enabled": bool(settings["comment.enabled"]),
        "block_words": settings.get("comment.block_words") or "",
        "show_region": bool(settings["comment.show_region"]),
    }


def _mail_admin_payload(settings: dict) -> dict:
    return {
        "enabled": bool(settings["mail.enabled"]),
        "host": settings.get("mail.host") or "",
        "port": int(settings.get("mail.port") or 465),
        "user": settings.get("mail.user") or "",
        "from_addr": settings.get("mail.from") or "",
        "password_set": bool(settings.get("mail.password")),
    }


def _image_admin_payload(settings: dict) -> dict:
    return {"base_url": settings.get("image.base_url") or ""}


def _map_admin_payload(settings: dict) -> dict:
    return {
        "provider": settings.get("map.provider") or "amap",
        "key_set": bool(settings.get("map.key")),
    }


def _game_admin_payload(settings: dict) -> dict:
    return {
        "steamgriddb_api_key_set": bool(settings.get("game.steamgriddb_api_key")),
    }


def steamgriddb_api_key() -> str:
    """后台配置优先；未配置时回退 .env（兼容旧部署）。"""
    value = str(get_setting("game.steamgriddb_api_key") or "").strip()
    if value:
        return value
    return str(current_app.config.get("STEAMGRIDDB_API_KEY") or "").strip()


def owner_admin_payload(owner: User) -> dict:
    from app.services.images import image_url

    return {
        "id": owner.id,
        "username": owner.username,
        "nickname": owner.nickname,
        "email": owner.email,
        "avatar_hash": owner.avatar_hash,
        "avatar_url": image_url(owner.avatar_hash) if owner.avatar_hash else None,
        "bio": owner.bio,
        "homepage": owner.homepage,
        "socials": [
            {"platform": item.platform, "value": item.value}
            for item in owner.socials
        ],
        "mottos": [item.content for item in owner.mottos],
    }


def admin_settings_payload() -> dict:
    owner = User.query.filter_by(role="owner").first()
    if owner is None:
        raise ApiError(404, "主人账号不存在")
    settings = all_settings()
    return {
        "owner": owner_admin_payload(owner),
        "site": _site_admin_payload(settings),
        "seo": _seo_admin_payload(settings),
        "comment": _comment_admin_payload(settings),
        "mail": _mail_admin_payload(settings),
        "image": _image_admin_payload(settings),
        "map": _map_admin_payload(settings),
        "game": _game_admin_payload(settings),
        "limits": {
            "image_max_bytes": int(current_app.config["IMAGE_MAX_BYTES"]),
            "image_max_pixels": int(current_app.config["IMAGE_MAX_PIXELS"]),
            "image_max_pixel_count": int(current_app.config["IMAGE_MAX_PIXEL_COUNT"]),
        },
    }


def _check_url(url: str, label: str, max_length: int = 255) -> str:
    if len(url) > max_length:
        raise ApiError(422, f"{label}过长")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ApiError(422, f"{label}必须是有效的 http(s) 地址")
    if parsed.query or parsed.fragment or any(ch.isspace() for ch in url):
        raise ApiError(422, f"{label}不能包含空白字符、查询参数或片段")
    return url


def _update_site(payload: dict) -> None:
    from app.services.gallery import ORPHAN_VOLUME_NAME, archive_image

    for field, label in (("front_title", "前台标题"), ("admin_title", "后台标题")):
        if field in payload:
            value = (payload[field] or "").strip()
            if not value:
                raise ApiError(422, f"{label}不能为空")
            if len(value) > 60:
                raise ApiError(422, f"{label}不能超过 60 个字符")
            set_setting(f"site.{field}", value)

    for field, label in (
        ("icp", "ICP 备案号"),
        ("police_record", "网安备案号"),
        ("copyright", "版权信息"),
        ("blog_shelf_desc", "随笔书架副标题"),
        ("game_gallery_desc", "游戏展副标题"),
        ("album_gallery_desc", "相册总览副标题"),
        ("footprint_gallery_desc", "足迹总览副标题"),
        ("about_desc", "关于页副标题"),
        ("collection_gallery_desc", "收藏总览副标题"),
        ("site_gallery_desc", "站点总览副标题"),
    ):
        if field in payload:
            value = (payload[field] or "").strip()
            if len(value) > 100:
                raise ApiError(422, f"{label}不能超过 100 个字符")
            set_setting(f"site.{field}", value)

    if "about_default_path" in payload:
        from app.services.pages import validate_page_path

        raw = (payload["about_default_path"] or "").strip().strip("/")
        value = validate_page_path(raw) if raw else ""
        set_setting("site.about_default_path", value)

    for field, label in (
        ("logo_hash", "平台 Logo"),
        ("icon_hash", "浏览器图标"),
        ("login_bg_owner_hash", "主人登录背景"),
        ("login_bg_guest_hash", "游客登录背景"),
    ):
        if field in payload:
            digest = _image_hash(payload[field], label)
            set_setting(f"site.{field}", digest)
            if digest:
                archive_image(digest, ORPHAN_VOLUME_NAME)


def _update_seo(payload: dict) -> None:
    if "keywords" in payload:
        value = (payload["keywords"] or "").strip()
        if len(value) > 300:
            raise ApiError(422, "SEO 关键词不能超过 300 个字符")
        set_setting("site.seo_keywords", value)
    if "description" in payload:
        value = (payload["description"] or "").strip()
        if len(value) > 500:
            raise ApiError(422, "SEO 描述不能超过 500 个字符")
        set_setting("site.seo_description", value)


def _update_comment(payload: dict) -> None:
    if "enabled" in payload:
        set_setting("comment.enabled", bool(payload["enabled"]))
    if "show_region" in payload:
        set_setting("comment.show_region", bool(payload["show_region"]))
    if "block_words" in payload:
        value = payload["block_words"] or ""
        if len(value) > 2000:
            raise ApiError(422, "屏蔽词不能超过 2000 个字符")
        set_setting("comment.block_words", value.strip())


def _update_mail(payload: dict) -> None:
    current = all_settings()
    host = (payload["host"] or "").strip() if "host" in payload else (current["mail.host"] or "")
    port = payload["port"] if "port" in payload else int(current["mail.port"] or 465)
    user = (payload["user"] or "").strip() if "user" in payload else (current["mail.user"] or "")
    if "from_addr" in payload:
        from_addr = (payload["from_addr"] or "").strip()
    else:
        from_addr = current["mail.from"] or ""
    enabled = bool(payload["enabled"]) if "enabled" in payload else bool(current["mail.enabled"])

    if "host" in payload and not host:
        raise ApiError(422, "SMTP 主机不能为空")
    if len(host) > 255:
        raise ApiError(422, "SMTP 主机不能超过 255 个字符")
    if not isinstance(port, int) or not 1 <= port <= 65535:
        raise ApiError(422, "SMTP 端口必须在 1–65535 之间")
    if len(user) > 255:
        raise ApiError(422, "邮箱账号不能超过 255 个字符")
    if len(from_addr) > 255:
        raise ApiError(422, "发件人不能超过 255 个字符")
    if from_addr and "@" not in from_addr:
        raise ApiError(422, "发件人邮箱格式不正确")

    existing_password = str(current["mail.password"] or "")
    if payload.get("clear_password"):
        password = ""
    elif payload.get("password"):
        password = str(payload["password"])
    else:
        password = existing_password
    if len(password) > 255:
        raise ApiError(422, "邮箱密码不能超过 255 个字符")

    if enabled and not (host and user and password):
        raise ApiError(422, "启用邮件服务前请完善 SMTP 主机、账号和密码")

    if "enabled" in payload:
        set_setting("mail.enabled", enabled)
    if "host" in payload:
        set_setting("mail.host", host)
    if "port" in payload:
        set_setting("mail.port", port)
    if "user" in payload:
        set_setting("mail.user", user)
    if "from_addr" in payload:
        set_setting("mail.from", from_addr)
    if payload.get("clear_password") or payload.get("password"):
        set_setting("mail.password", password)


def _update_image(payload: dict) -> None:
    if "base_url" not in payload:
        return
    value = (payload["base_url"] or "").strip().rstrip("/")
    if value:
        value = _check_url(value, "图床基础 URL")
    set_setting("image.base_url", value)


def _update_map(payload: dict) -> None:
    if "provider" in payload:
        provider = (payload["provider"] or "").strip().lower()
        if provider not in MAP_PROVIDERS:
            raise ApiError(422, "不支持的地图提供商")
        set_setting("map.provider", provider)
    if payload.get("clear_key"):
        set_setting("map.key", "")
    elif payload.get("key"):
        key = str(payload["key"]).strip()
        if len(key) > 255:
            raise ApiError(422, "地图 API Key 不能超过 255 个字符")
        set_setting("map.key", key)


def _update_game(payload: dict) -> None:
    if payload.get("clear_steamgriddb_api_key"):
        set_setting("game.steamgriddb_api_key", "")
    elif payload.get("steamgriddb_api_key"):
        key = str(payload["steamgriddb_api_key"]).strip()
        if len(key) > 255:
            raise ApiError(422, "SteamGridDB API Key 不能超过 255 个字符")
        set_setting("game.steamgriddb_api_key", key)


def update_settings_group(group: str, payload: dict) -> dict:
    handlers = {
        "site": _update_site,
        "seo": _update_seo,
        "comment": _update_comment,
        "mail": _update_mail,
        "image": _update_image,
        "map": _update_map,
        "game": _update_game,
    }
    handler = handlers.get(group)
    if handler is None:
        raise ApiError(404, "未知的配置分组")
    handler(payload)
    db.session.commit()
    settings = all_settings()
    return {
        "site": lambda: _site_admin_payload(settings),
        "seo": lambda: _seo_admin_payload(settings),
        "comment": lambda: _comment_admin_payload(settings),
        "mail": lambda: _mail_admin_payload(settings),
        "image": lambda: _image_admin_payload(settings),
        "map": lambda: _map_admin_payload(settings),
        "game": lambda: _game_admin_payload(settings),
    }[group]()


def _get_owner() -> User:
    owner = User.query.filter_by(role="owner").first()
    if owner is None:
        raise ApiError(404, "主人账号不存在")
    return owner


def update_owner(payload: dict) -> dict:
    from app.services.gallery import archive_avatar

    owner = _get_owner()
    if "username" in payload:
        raw = payload["username"]
        username = raw.strip() if isinstance(raw, str) else ""
        if username:
            if not USERNAME_RE.match(username):
                raise ApiError(422, "用户名需为 2–32 位字母、数字、下划线或连字符")
            exists = User.query.filter(
                User.username == username, User.id != owner.id
            ).first()
            if exists is not None:
                raise ApiError(409, "该用户名已被使用")
            owner.username = username
        else:
            owner.username = None

    if "nickname" in payload:
        nickname = (payload["nickname"] or "").strip()
        if not nickname:
            raise ApiError(422, "昵称不能为空")
        if len(nickname) > 32:
            raise ApiError(422, "昵称不能超过 32 个字符")
        owner.nickname = nickname

    if "email" in payload:
        email = (payload["email"] or "").strip().lower()
        if not email:
            raise ApiError(422, "邮箱不能为空")
        exists = User.query.filter(
            User.email == email, User.id != owner.id
        ).first()
        if exists is not None:
            raise ApiError(409, "该邮箱已被使用")
        owner.email = email

    if "avatar_hash" in payload:
        digest = _image_hash(payload["avatar_hash"], "头像")
        old_hash = owner.avatar_hash or ""
        if digest != old_hash:
            ImageRef.query.filter_by(
                ref_type="user", ref_id=owner.id, slot="avatar"
            ).delete(synchronize_session=False)
        owner.avatar_hash = digest or None
        if digest:
            archive_avatar(owner, digest)

    if "bio" in payload:
        bio = payload["bio"]
        if bio is not None and len(bio) > 500:
            raise ApiError(422, "个人简介不能超过 500 个字符")
        owner.bio = bio
    if "homepage" in payload:
        homepage = (payload["homepage"] or "").strip() or None
        if homepage:
            homepage = _check_url(homepage, "个人主页")
        owner.homepage = homepage

    db.session.commit()
    return owner_admin_payload(owner)


def update_owner_socials(items: list[dict]) -> dict:
    owner = _get_owner()
    if len(items) > MAX_SOCIALS:
        raise ApiError(422, f"社交账号最多 {MAX_SOCIALS} 条")
    cleaned: list[tuple[str, str]] = []
    for item in items:
        platform = (item.get("platform") or "").strip().lower()
        if platform not in SOCIAL_PLATFORMS:
            raise ApiError(422, f"不支持的社交平台：{platform or '空'}")
        value = (item.get("value") or "").strip()
        if not value:
            raise ApiError(422, "社交账号内容不能为空")
        if len(value) > 255:
            raise ApiError(422, "社交账号内容不能超过 255 个字符")
        cleaned.append((platform, value))

    owner.socials.clear()
    db.session.flush()
    for index, (platform, value) in enumerate(cleaned):
        owner.socials.append(
            UserSocial(platform=platform, value=value, sort=index)
        )
    db.session.commit()
    return owner_admin_payload(owner)


def update_owner_mottos(items: list[str]) -> dict:
    owner = _get_owner()
    if len(items) > MAX_MOTTOS:
        raise ApiError(422, f"寄语最多 {MAX_MOTTOS} 条")
    cleaned: list[str] = []
    for item in items:
        text = (item or "").strip()
        if not text:
            raise ApiError(422, "寄语内容不能为空")
        if len(text) > MAX_MOTTO_LENGTH:
            raise ApiError(422, f"单条寄语不能超过 {MAX_MOTTO_LENGTH} 个字符")
        cleaned.append(text)

    owner.mottos.clear()
    db.session.flush()
    for index, content in enumerate(cleaned):
        owner.mottos.append(OwnerMotto(content=content, sort=index))
    db.session.commit()
    return owner_admin_payload(owner)


def change_owner_password(old_password: str, new_password: str) -> None:
    owner = _get_owner()
    if not verify_password(owner.password_hash, old_password):
        raise ApiError(422, "旧密码不正确")
    owner.password_hash = hash_password(new_password)
    db.session.commit()


def public_site_config() -> dict:
    from app.services.home import default_theme_id, home_mode, ordered_themes, theme_brief
    from app.services.images import base_url, image_meta, image_url

    settings = all_settings()
    owner = User.query.filter_by(role="owner").first()
    owner_payload = None
    if owner is not None:
        owner_payload = {
            "nickname": owner.nickname,
            "avatar_url": image_url(owner.avatar_hash),
            "bio": owner.bio,
            "homepage": owner.homepage,
            "socials": [
                {"platform": item.platform, "value": item.value}
                for item in owner.socials
            ],
            "mottos": [item.content for item in owner.mottos],
        }
    return {
        "api_version": current_app.config.get("APP_VERSION", "0.0.0-dev"),
        "site": {
            "front_title": settings["site.front_title"],
            "admin_title": settings["site.admin_title"],
            "logo_url": image_url(settings.get("site.logo_hash")),
            "icon_url": image_url(settings.get("site.icon_hash")),
            "icp": settings["site.icp"],
            "police_record": settings["site.police_record"],
            "copyright": settings.get("site.copyright") or "",
            "blog_shelf_desc": settings.get("site.blog_shelf_desc") or "",
            "game_gallery_desc": settings.get("site.game_gallery_desc") or "",
            "album_gallery_desc": settings.get("site.album_gallery_desc") or "",
            "footprint_gallery_desc": settings.get("site.footprint_gallery_desc") or "",
            "about_desc": settings.get("site.about_desc") or "",
            "about_default_path": settings.get("site.about_default_path") or "",
            "collection_gallery_desc": settings.get("site.collection_gallery_desc") or "",
            "site_gallery_desc": settings.get("site.site_gallery_desc") or "",
            "seo_keywords": settings["site.seo_keywords"],
            "seo_description": settings.get("site.seo_description") or "",
        },
        "login_backgrounds": {
            "owner": image_meta(settings.get("site.login_bg_owner_hash"))["url"],
            "owner_color": image_meta(settings.get("site.login_bg_owner_hash"))[
                "dominant_color"
            ],
            "owner_lqip": image_meta(settings.get("site.login_bg_owner_hash"))["lqip"],
            "guest": image_meta(settings.get("site.login_bg_guest_hash"))["url"],
            "guest_color": image_meta(settings.get("site.login_bg_guest_hash"))[
                "dominant_color"
            ],
            "guest_lqip": image_meta(settings.get("site.login_bg_guest_hash"))["lqip"],
        },
        "owner": owner_payload,
        "home": {
            "mode": home_mode(),
            "default_theme_id": default_theme_id(),
            "themes": [theme_brief(theme) for theme in ordered_themes()],
        },
        "features": {
            "comment": bool(settings["comment.enabled"]),
            "mail": bool(settings["mail.enabled"]),
        },
        "image": {"base_url": base_url()},
    }
