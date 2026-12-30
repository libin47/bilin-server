from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BASE_DIR.parent

load_dotenv(BASE_DIR / ".env")


def _as_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _as_list(name: str, default: str) -> list:
    raw = os.environ.get(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-front-secret")
    ADMIN_SECRET_KEY = os.environ.get("ADMIN_SECRET_KEY", "dev-admin-secret")
    APP_VERSION = os.environ.get("APP_VERSION", "0.0.0-dev").strip() or "0.0.0-dev"

    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL") or (
        "sqlite:///" + (BASE_DIR / "instance" / "bilin.db").as_posix()
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "connect_args": {"check_same_thread": False, "timeout": 30}
    }

    API_TITLE = "Bilin API"
    API_VERSION = "v1"
    OPENAPI_VERSION = "3.0.3"
    OPENAPI_URL_PREFIX = "/api"
    OPENAPI_JSON_PATH = "openapi.json"
    OPENAPI_SWAGGER_UI_PATH = "/docs"
    OPENAPI_SWAGGER_UI_URL = "/static/swagger-ui/"

    IMAGE_ROOT = os.environ.get("IMAGE_ROOT") or str(PROJECT_DIR / "images")
    IMAGE_BASE_URL = os.environ.get(
        "IMAGE_BASE_URL", "https://image.wind-watcher.cn"
    ).rstrip("/")
    IMAGE_MAX_BYTES = 20 * 1024 * 1024
    IMAGE_MAX_PIXELS = 12000
    IMAGE_MAX_PIXEL_COUNT = int(os.environ.get("IMAGE_MAX_PIXEL_COUNT", "144000000"))
    MAX_CONTENT_LENGTH = int(
        os.environ.get("MAX_CONTENT_LENGTH", str(25 * 1024 * 1024))
    )
    IMAGE_ALLOWED_FORMATS = {
        "JPEG": "jpg",
        "PNG": "png",
        "WEBP": "webp",
        "GIF": "gif",
        "AVIF": "avif",
    }
    THUMB_SIZES = (200, 400)

    # 系统备份与日志目录
    BACKUP_DIR = os.environ.get("BACKUP_DIR") or str(
        BASE_DIR / "instance" / "backups"
    )
    BACKUP_KEEP = int(os.environ.get("BACKUP_KEEP", "14"))
    LOG_DIR = os.environ.get("LOG_DIR") or str(BASE_DIR / "instance" / "logs")
    LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").strip().upper()

    REDIS_URL = os.environ.get("REDIS_URL", "").strip()
    CELERY_BROKER_URL = (
        os.environ.get("CELERY_BROKER_URL", "").strip() or REDIS_URL or "memory://"
    )
    CELERY_TASK_ALWAYS_EAGER = _as_bool(
        "CELERY_TASK_ALWAYS_EAGER", not REDIS_URL
    )

    RATELIMIT_STORAGE_URI = REDIS_URL or "memory://"
    RATELIMIT_HEADERS_ENABLED = True

    CORS_ORIGINS = _as_list(
        "CORS_ORIGINS",
        "http://localhost:5173,http://localhost:5174,"
        "http://127.0.0.1:5173,http://127.0.0.1:5174,"
        "http://localhost:8082,http://localhost:8083",
    )

    FRONT_COOKIE_NAME = "bilin_sid"
    ADMIN_COOKIE_NAME = "bilin_admin_sid"
    FRONT_SESSION_MAX_AGE = 14 * 24 * 3600
    ADMIN_SESSION_MAX_AGE = 12 * 3600
    COOKIE_SECURE = _as_bool("COOKIE_SECURE", False)

    FRONTEND_ORIGIN = os.environ.get(
        "FRONTEND_ORIGIN", "http://localhost:8082"
    ).rstrip("/")
    ADMIN_ORIGIN = os.environ.get(
        "ADMIN_ORIGIN", "http://localhost:8083"
    ).rstrip("/")

    # 登录/验证码/解锁
    LOGIN_MAX_FAILS = int(os.environ.get("LOGIN_MAX_FAILS", "5"))
    LOGIN_LOCK_MINUTES = int(os.environ.get("LOGIN_LOCK_MINUTES", "15"))
    # 管理端登录限流；置空可临时关闭（如本地联调）
    ADMIN_LOGIN_RATE_LIMIT = os.environ.get(
        "ADMIN_LOGIN_RATE_LIMIT", "5 per 15 minutes"
    ).strip()
    EMAIL_CODE_TTL = 10 * 60
    PASSWORD_RESET_TTL = 30 * 60
    UNLOCK_COOKIE_NAME = "bilin_unlock"
    UNLOCK_MAX_AGE = 24 * 3600
    DEV_EXPOSE_CODES = _as_bool("DEV_EXPOSE_CODES", False)

    # 游戏封面抓取：auto（Steam → SteamGridDB → 占位图）/ steam / steamgriddb / placeholder / none
    GAME_COVER_PROVIDER = os.environ.get("GAME_COVER_PROVIDER", "auto").strip().lower()
    GAME_COVER_TIMEOUT = int(os.environ.get("GAME_COVER_TIMEOUT", "8"))
    STEAMGRIDDB_API_KEY = os.environ.get("STEAMGRIDDB_API_KEY", "").strip()

    # 地图/地理编码：provider 取 amap / tencent / baidu；Key 留空时使用本地行政区划兜底
    MAP_PROVIDER = os.environ.get("MAP_PROVIDER", "amap").strip().lower()
    MAP_KEY = os.environ.get("MAP_KEY", "").strip()
    # 评论 IP 归属地：可关闭外部查询，超时不超过 2 秒
    REGION_LOOKUP_ENABLED = _as_bool("REGION_LOOKUP_ENABLED", True)
    REGION_LOOKUP_TIMEOUT = float(os.environ.get("REGION_LOOKUP_TIMEOUT", "1.0"))
    REGION_CACHE_TTL = int(os.environ.get("REGION_CACHE_TTL", "86400"))
    GEO_DATA_DIR = os.environ.get("GEO_DATA_DIR") or str(BASE_DIR / "data" / "geo")
    GEO_SOURCE_URL = os.environ.get(
        "GEO_SOURCE_URL", "https://geo.datav.aliyun.com/areas_v3/bound"
    ).strip()

    OWNER_EMAIL = os.environ.get("OWNER_EMAIL", "owner@wind-watcher.cn")
    OWNER_PASSWORD = os.environ.get("OWNER_PASSWORD", "change-me-now")
    OWNER_NICKNAME = os.environ.get("OWNER_NICKNAME", "Bilin")
