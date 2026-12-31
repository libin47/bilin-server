from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from flask import current_app
from PIL import Image as PILImage
from PIL import ImageOps

from app.extensions import db
from app.models.comment import Comment, Reply
from app.models.content import Blog, BlogCategory, Page
from app.models.image import Image
from app.models.shuoshuo import Shuoshuo
from app.models.user import User
from app.services.backup import create_backup
from app.services.content import (
    BLOG_VOLUME,
    CATEGORY_VOLUME,
    PAGE_VOLUME,
    refresh_content_images,
    validate_access,
)
from app.services.gallery import archive_image
from app.services.images import original_url, upload_bytes
from app.services.pages import validate_page_path
from app.utils.errors import ApiError
from app.utils.time import utcnow

OLD_IMAGE_HOST = "image.wind-watcher.cn"
OLD_HASH_RE = re.compile(r"^[0-9a-f]{32}$")
MARKDOWN_IMAGE_RE = re.compile(r'(!\[[^\]]*\]\()([^)\s]+)((?:\s+"[^"]*")?\))')
MARKDOWN_LINK_RE = re.compile(
    r'(?<!!)\[([^\]]*)\]\(([^)\s]+)((?:\s+"[^"]*")?)\)'
)
TITLE_SUFFIX_RE = re.compile(r"[<>:\"/\\|?*\x00-\x1f]")
WINDOWS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{index}" for index in range(1, 10)),
    *(f"LPT{index}" for index in range(1, 10)),
}
COMMENT_STATUS_MAP = {0: "unread", 1: "read", 2: "spam"}
PAGE_PATH_RENAMES = {"about": "about-site"}
DEFAULT_CATEGORY_NAME = "未分类"
USER_AGENT = "Mozilla/5.0 (compatible; BilinLegacyMigration/1.0)"
EXTERNAL_TIMEOUT = 30
EXTERNAL_MAX_BYTES = 20 * 1024 * 1024
MODULE_NAMES = (
    "categories",
    "notes",
    "posts",
    "pages",
    "comments",
    "shuoshuo",
    "albums",
)


def _load_json(path: Path) -> Any:
    if not path.is_file():
        raise RuntimeError(f"旧站数据文件不存在：{path}")
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"读取旧站数据失败：{path}（{exc}）") from exc


def _load_collection(path: Path, name: str) -> list[dict]:
    payload = _load_json(path)
    if isinstance(payload, dict):
        payload = payload.get(name) or payload.get("data") or []
    if not isinstance(payload, list):
        raise RuntimeError(f"旧站数据格式不正确：{path}")
    rows = [item for item in payload if isinstance(item, dict)]
    if not rows:
        raise RuntimeError(f"旧站数据为空：{path}")
    return rows


def _oid(value: Any) -> str:
    if isinstance(value, dict):
        value = value.get("$oid")
    if value is None:
        return ""
    return str(value).strip()


def _time(value: Any) -> datetime | None:
    if isinstance(value, dict):
        value = value.get("$date")
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        moment = datetime.fromtimestamp(float(value) / 1000, tz=timezone.utc)
    else:
        text = str(value).strip()
        if text.isdigit():
            moment = datetime.fromtimestamp(int(text) / 1000, tz=timezone.utc)
        else:
            try:
                moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
            except ValueError:
                return None
            if moment.tzinfo is None:
                return moment
    return moment.astimezone(timezone.utc).replace(tzinfo=None)


def _read_count(value: Any) -> int:
    if not isinstance(value, dict):
        return 0
    try:
        return max(0, int(value.get("read") or 0))
    except (TypeError, ValueError):
        return 0


def _compact_text(value: Any, limit: int) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    return text[:limit]


def _resolve_image_url(url: str) -> tuple[str, str] | None:
    """返回 ("local", 旧hash) 或 ("external", 完整URL)。"""
    raw = (url or "").strip()
    if not raw:
        return None
    if raw.startswith("//"):
        raw = "https:" + raw
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    host = (parsed.hostname or "").lower()
    if host == OLD_IMAGE_HOST:
        match = re.fullmatch(r"/([0-9a-fA-F]{32})/?", parsed.path or "")
        if match:
            return ("local", match.group(1).lower())
    return ("external", raw)


def _image_keys_for_text(markdown: str) -> list[tuple[str, str]]:
    keys: list[tuple[str, str]] = []

    def add_url(url: str, *, allow_external: bool) -> None:
        key = _resolve_image_url(url)
        if key is None:
            return
        if key[0] != "local" and not allow_external:
            return
        if key not in keys:
            keys.append(key)

    text = markdown or ""
    for match in MARKDOWN_IMAGE_RE.finditer(text):
        add_url(match.group(2), allow_external=True)
    for match in MARKDOWN_LINK_RE.finditer(text):
        add_url(match.group(2), allow_external=False)
    return keys


def _index_legacy_images(root: Path) -> dict[str, Path]:
    if not root.is_dir():
        raise RuntimeError(f"旧站图片目录不存在：{root}")
    index: dict[str, Path] = {}
    for first in root.iterdir():
        if not first.is_dir():
            continue
        for second in first.iterdir():
            if not second.is_dir():
                continue
            for third in second.iterdir():
                if not third.is_dir() or not OLD_HASH_RE.fullmatch(third.name.lower()):
                    continue
                original = third / "0_0"
                if original.is_file():
                    index[third.name.lower()] = original
    return index


def _detect_format(path: Path) -> tuple[str, int, int]:
    with PILImage.open(path) as image:
        return (image.format or "").upper(), image.width, image.height


def _extension_for_format(fmt: str) -> str:
    mapping = {
        "JPEG": "jpg",
        "PNG": "png",
        "GIF": "gif",
        "WEBP": "webp",
        "BMP": "bmp",
        "AVIF": "avif",
    }
    return mapping.get(fmt.upper(), fmt.lower() or "bin")


def _prepare_upload_bytes(data: bytes, label: str) -> tuple[bytes, bool, str]:
    """校验图片；对新站不支持的格式转为 PNG。返回 (bytes, converted, format)。"""
    if not data:
        raise RuntimeError(f"{label} 文件为空")
    try:
        with PILImage.open(io.BytesIO(data)) as probe:
            fmt = (probe.format or "").upper()
            width, height = probe.size
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"{label} 不是有效图片：{exc}") from exc

    if width < 16 or height < 16 or len(data) < 256:
        raise RuntimeError(f"{label} 疑似占位图（{width}x{height}，{len(data)} 字节）")

    allowed = current_app.config["IMAGE_ALLOWED_FORMATS"]
    if fmt in allowed:
        return data, False, fmt

    try:
        with PILImage.open(io.BytesIO(data)) as opened:
            image = ImageOps.exif_transpose(opened)
            if image.mode not in ("RGB", "RGBA"):
                if "A" in image.getbands() or "transparency" in image.info:
                    image = image.convert("RGBA")
                else:
                    image = image.convert("RGB")
            output = io.BytesIO()
            image.save(output, "PNG", optimize=True)
            return output.getvalue(), True, "PNG"
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"{label} 格式转换失败：{exc}") from exc


def _download_external(url: str, max_bytes: int) -> bytes:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "image/avif,image/webp,image/*,*/*;q=0.8",
        },
    )
    with urllib.request.urlopen(request, timeout=EXTERNAL_TIMEOUT) as response:
        if getattr(response, "status", 200) != 200:
            raise RuntimeError(f"HTTP {response.status}")
        data = response.read(max_bytes + 1)
    if not data:
        raise RuntimeError("空响应")
    if len(data) > max_bytes:
        raise RuntimeError("超过图片大小限制")
    return data


def _prepare_images(
    required_keys: list[tuple[str, str]],
    local_index: dict[str, Path],
    owner: User,
    report: dict,
    dry_run: bool,
) -> dict[tuple[str, str], dict]:
    """上传正文和封面图片；返回 key -> {hash, ext, url}。"""
    results: dict[tuple[str, str], dict] = {}
    image_report = report["images"]
    max_bytes = int(current_app.config["IMAGE_MAX_BYTES"])

    for key in required_keys:
        kind, value = key
        if kind == "local":
            local_path = local_index.get(value)
            if local_path is None:
                image_report["local_missing"].append(value)
                report["errors"].append(f"旧图片 hash 在本地未找到：{value}")
                continue
            try:
                fmt, width, height = _detect_format(local_path)
                if fmt not in current_app.config["IMAGE_ALLOWED_FORMATS"]:
                    image_report["needs_conversion"].append(
                        {"hash": value, "format": fmt}
                    )
                if width > current_app.config["IMAGE_MAX_PIXELS"] or height > current_app.config["IMAGE_MAX_PIXELS"]:
                    raise RuntimeError(f"像素尺寸超过限制（{width}x{height}）")
                if dry_run:
                    image_report["local_validated"] += 1
                    continue
                data = local_path.read_bytes()
                original_fmt = fmt
                data, converted, fmt = _prepare_upload_bytes(data, f"旧图片 {value}")
                if converted:
                    image_report["converted"].append(
                        {"hash": value, "from": original_fmt, "to": fmt}
                    )
                digest = hashlib.sha256(data).hexdigest()
                image = Image.query.filter_by(hash=digest).first()
                if image is None:
                    image = upload_bytes(data, uploader=owner)
                    image_report["local_uploaded"] += 1
                else:
                    image_report["local_reused"] += 1
                results[key] = {
                    "hash": image.hash,
                    "ext": image.ext,
                    "url": original_url(image.hash, image.ext),
                }
            except Exception as exc:  # noqa: BLE001
                image_report["local_failed"].append(
                    {"hash": value, "error": getattr(exc, "message", None) or str(exc)}
                )
                report["errors"].append(
                    f"旧图片上传失败：{value}（{getattr(exc, 'message', None) or str(exc)}）"
                )
        else:
            if dry_run:
                image_report["external_pending"].append(value)
                continue
            try:
                data = _download_external(value, min(max_bytes, EXTERNAL_MAX_BYTES))
                data, converted, fmt = _prepare_upload_bytes(data, f"外链图片 {value}")
                if converted:
                    image_report["external_converted"].append(
                        {"url": value, "to": fmt}
                    )
                image = upload_bytes(data, uploader=owner)
                results[key] = {
                    "hash": image.hash,
                    "ext": image.ext,
                    "url": original_url(image.hash, image.ext),
                }
                image_report["external_uploaded"].append(value)
            except Exception as exc:  # noqa: BLE001
                image_report["external_failed"].append(
                    {"url": value, "error": getattr(exc, "message", None) or str(exc)}
                )
                report["errors"].append(
                    f"外链图片处理失败（保留原地址）：{value}（{getattr(exc, 'message', None) or str(exc)}）"
                )
    return results


def _rewrite_markdown(markdown: str, results: dict[tuple[str, str], dict]) -> str:
    def replace_url(url: str) -> str:
        key = _resolve_image_url(url)
        result = results.get(key) if key is not None else None
        return result["url"] if result else url

    text = MARKDOWN_IMAGE_RE.sub(
        lambda match: (
            f"{match.group(1)}{replace_url(match.group(2))}{match.group(3)}"
        ),
        markdown or "",
    )
    return MARKDOWN_LINK_RE.sub(
        lambda match: (
            f"[{match.group(1)}]({replace_url(match.group(2))}{match.group(3)})"
        ),
        text,
    )


def _load_manifest(path: Path) -> dict:
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                for key in (
                    "categories",
                    "notes",
                    "posts",
                    "pages",
                    "shuoshuo",
                    "comments",
                    "replies",
                ):
                    data.setdefault(key, {})
                return data
        except (OSError, json.JSONDecodeError):
            pass
    return {
        "categories": {},
        "notes": {},
        "posts": {},
        "pages": {},
        "shuoshuo": {},
        "comments": {},
        "replies": {},
    }


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, path)


def _save_manifest(path: Path, manifest: dict) -> None:
    _write_json(path, manifest)


def _resolve_category(name: str, created: datetime | None) -> tuple[BlogCategory, bool]:
    clean_name = name.strip()[:120] or DEFAULT_CATEGORY_NAME
    category = BlogCategory.query.filter_by(name=clean_name).first()
    if category is not None:
        return category, False
    category = BlogCategory(
        name=clean_name,
        created_at=created or utcnow(),
        updated_at=created or utcnow(),
    )
    db.session.add(category)
    db.session.flush()
    return category, True


def _apply_category_cover(category: BlogCategory, image_result: dict | None) -> bool:
    if not image_result or category.cover_hash:
        return False
    category.cover_hash = image_result["hash"]
    archive_image(
        image_result["hash"],
        CATEGORY_VOLUME,
        ref_type="blog_category",
        ref_id=category.id,
        slot="cover",
    )
    db.session.flush()
    return True


def _create_or_reuse_blog(
    *,
    manifest_section: str,
    old_id: str,
    title: str,
    category_id: int,
    content_md: str,
    weather: str | None,
    mood: str | None,
    views: int,
    access_type: str,
    access_payload: dict | None,
    created_at: datetime,
    updated_at: datetime,
    manifest: dict,
    report: dict,
) -> tuple[Blog, bool]:
    section = manifest[manifest_section]
    existing_id = section.get(old_id)
    if existing_id:
        existing = db.session.get(Blog, existing_id)
        if existing is not None:
            return existing, False
    existing = Blog.query.filter_by(
        category_id=category_id, title=title, created_at=created_at
    ).first()
    if existing is not None:
        section[old_id] = existing.id
        return existing, False

    blog = Blog(
        title=title,
        category_id=category_id,
        content_md=content_md,
        weather=weather,
        mood=mood,
        views=views,
        access_type=access_type,
        access_payload=access_payload,
        created_at=created_at,
        updated_at=updated_at,
    )
    db.session.add(blog)
    db.session.flush()
    if content_md:
        refresh_content_images(content_md, BLOG_VOLUME, "blog", blog.id)
    db.session.commit()
    section[old_id] = blog.id
    return blog, True


def _comment_status(value: Any) -> str:
    if isinstance(value, str) and value in ("unread", "read", "spam"):
        return value
    try:
        return COMMENT_STATUS_MAP[int(value)]
    except (TypeError, ValueError, KeyError):
        return "unread"


def _comment_author(owner: User, data: dict) -> tuple[str, str | None]:
    author = str(data.get("author") or "").strip()[:64] or "匿名"
    mail = str(data.get("mail") or "").strip().lower()[:255]
    if author == owner.nickname or (mail and mail == owner.email.lower()):
        return author, owner.id
    return author, None


def _import_comment_replies(
    parent_comment: Comment,
    children: list,
    owner: User,
    manifest: dict,
    report: dict,
    parent_reply_id: int | None = None,
) -> int:
    imported = 0
    for child in children:
        if not isinstance(child, dict):
            continue
        old_id = _oid(child.get("_id"))
        if not old_id:
            continue
        section = manifest["replies"]
        existing = None
        if section.get(old_id):
            existing = db.session.get(Reply, section[old_id])
        if existing is None:
            nickname, user_id = _comment_author(owner, child)
            content = str(child.get("text") or "").strip()
            if not content:
                continue
            created_at = _time(child.get("created")) or utcnow()
            existing = Reply.query.filter_by(
                comment_id=parent_comment.id,
                nickname=nickname,
                content=content,
                created_at=created_at,
            ).first()
            if existing is None:
                existing = Reply(
                    comment_id=parent_comment.id,
                    parent_reply_id=parent_reply_id,
                    user_id=user_id,
                    nickname=nickname,
                    email=str(child.get("mail") or "").strip().lower()[:255],
                    website=_compact_text(child.get("website") or child.get("url"), 255),
                    content=content,
                    status=_comment_status(child.get("state")),
                    ip=_compact_text(child.get("ip"), 64),
                    region=_compact_text(child.get("location"), 64),
                    ua=_compact_text(child.get("agent"), 255),
                    created_at=created_at,
                )
                db.session.add(existing)
                db.session.flush()
                report["counts"]["replies_imported"] += 1
                imported += 1
            section[old_id] = existing.id
        if isinstance(child.get("children"), list) and child["children"]:
            imported += _import_comment_replies(
                parent_comment,
                child["children"],
                owner,
                manifest,
                report,
                existing.id,
            )
    return imported


def _sanitize_folder_name(name: str, fallback: str) -> str:
    clean = TITLE_SUFFIX_RE.sub("_", str(name or "").strip()).strip().rstrip(". ")
    if not clean:
        clean = fallback
    if clean.upper() in WINDOWS_RESERVED_NAMES:
        clean = "_" + clean
    return clean[:120]


def _export_albums(
    albums: list[dict],
    photos: list[dict],
    local_index: dict[str, Path],
    album_out: Path,
    report: dict,
    dry_run: bool,
) -> None:
    album_report = report["albums"]
    album_by_id = {_oid(album.get("_id")): album for album in albums if _oid(album.get("_id"))}
    volumes_by_album: dict[str, list[dict]] = {album_id: [] for album_id in album_by_id}
    for photo in photos:
        album_id = _oid(photo.get("albumId"))
        if album_id in volumes_by_album:
            volumes_by_album[album_id].append(photo)
        else:
            album_report["missing_albums"].append(
                {"album_id": album_id, "title": photo.get("title")}
            )

    if not dry_run:
        album_out.mkdir(parents=True, exist_ok=True)

    for album in albums:
        album_id = _oid(album.get("_id"))
        if not album_id:
            continue
        album_name = _sanitize_folder_name(album.get("name"), f"相册_{album_id[:8]}")
        album_dir = album_out / album_name
        album_report["albums"] += 1
        used_volumes: set[str] = set()
        for photo in volumes_by_album.get(album_id, []):
            volume_title = _sanitize_folder_name(photo.get("title"), f"卷_{_oid(photo.get('_id'))[:8]}")
            folder_name = volume_title
            suffix = 2
            while folder_name.casefold() in used_volumes:
                folder_name = f"{volume_title}_{suffix}"
                suffix += 1
            used_volumes.add(folder_name.casefold())
            if folder_name != volume_title:
                album_report["renamed_volumes"].append(
                    {
                        "album": album_name,
                        "from": volume_title,
                        "to": folder_name,
                    }
                )
            album_report["volumes"] += 1
            volume_dir = album_dir / folder_name
            seen_in_volume: set[str] = set()
            for raw_hash in photo.get("photos") or []:
                digest = str(raw_hash).strip().lower()
                if not OLD_HASH_RE.fullmatch(digest):
                    album_report["invalid_hashes"].append(
                        {"album": album_name, "volume": folder_name, "hash": raw_hash}
                    )
                    continue
                if digest in seen_in_volume:
                    album_report["duplicate_entries"] += 1
                    continue
                seen_in_volume.add(digest)
                local_path = local_index.get(digest)
                if local_path is None:
                    album_report["missing_files"].append(digest)
                    report["errors"].append(f"相册图片在本地未找到：{digest}")
                    continue
                try:
                    fmt, _width, _height = _detect_format(local_path)
                    ext = _extension_for_format(fmt)
                    target = volume_dir / f"{digest}.{ext}"
                    album_report["files_planned"] += 1
                    if dry_run:
                        continue
                    volume_dir.mkdir(parents=True, exist_ok=True)
                    if target.exists() and target.stat().st_size == local_path.stat().st_size:
                        album_report["files_skipped"] += 1
                        continue
                    shutil.copy2(local_path, target)
                    album_report["files_copied"] += 1
                except Exception as exc:  # noqa: BLE001
                    album_report["failed_files"].append(
                        {"hash": digest, "error": str(exc)}
                    )
                    report["errors"].append(f"相册图片导出失败：{digest}（{exc}）")


def _plan_image_keys(
    notes: list[dict],
    posts: list[dict],
    pages: list[dict],
    topics: list[dict],
    categories: list[dict],
) -> tuple[list[tuple[str, str]], dict[str, int]]:
    keys: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    counts = {"notes": 0, "posts": 0, "pages": 0, "topics": 0}

    def add_from_text(text: str, bucket: str) -> None:
        for key in _image_keys_for_text(text):
            if key not in seen:
                seen.add(key)
                keys.append(key)
            counts[bucket] += 1

    for note in notes:
        add_from_text(str(note.get("text") or ""), "notes")
    for post in posts:
        add_from_text(str(post.get("text") or ""), "posts")
    for page in pages:
        add_from_text(str(page.get("text") or ""), "pages")
    for topic in topics:
        key = _resolve_image_url(str(topic.get("icon") or ""))
        if key is not None:
            if key not in seen:
                seen.add(key)
                keys.append(key)
            counts["topics"] += 1
    # 保留分类参数用于后续兼容扩展，不参与图片收集。
    del categories
    return keys, counts


def run_legacy_migration(
    *,
    legacy_dir: Path,
    legacy_img_dir: Path,
    album_out: Path,
    report_path: Path,
    manifest_path: Path,
    dry_run: bool = False,
    only: tuple[str, ...] | None = None,
) -> dict:
    """执行旧站完整迁移；dry_run 只校验与统计，不写数据库和文件。"""
    selected = set(only) if only else set(MODULE_NAMES)
    invalid = selected - set(MODULE_NAMES)
    if invalid:
        raise RuntimeError(f"未知模块：{', '.join(sorted(invalid))}")

    started = utcnow()
    report: dict = {
        "dry_run": dry_run,
        "started_at": started.isoformat() + "Z",
        "finished_at": None,
        "modules": sorted(selected),
        "data_counts": {},
        "paths": {
            "legacy_dir": str(legacy_dir),
            "legacy_img_dir": str(legacy_img_dir),
            "album_out": str(album_out),
            "report": str(report_path),
        },
        "backup": None,
        "counts": {
            "categories_created": 0,
            "categories_existing": 0,
            "category_covers_set": 0,
            "category_covers_missing": 0,
            "notes_imported": 0,
            "notes_skipped": 0,
            "notes_failed": 0,
            "posts_imported": 0,
            "posts_skipped": 0,
            "posts_failed": 0,
            "pages_imported": 0,
            "pages_skipped": 0,
            "pages_failed": 0,
            "comments_imported": 0,
            "comments_skipped": 0,
            "comments_failed": 0,
            "replies_imported": 0,
            "shuoshuo_imported": 0,
            "shuoshuo_skipped": 0,
            "shuoshuo_failed": 0,
        },
        "images": {
            "local_required": 0,
            "local_validated": 0,
            "local_uploaded": 0,
            "local_reused": 0,
            "local_missing": [],
            "needs_conversion": [],
            "converted": [],
            "local_failed": [],
            "external_pending": [],
            "external_uploaded": [],
            "external_converted": [],
            "external_failed": [],
        },
        "albums": {
            "albums": 0,
            "volumes": 0,
            "files_planned": 0,
            "files_copied": 0,
            "files_skipped": 0,
            "missing_albums": [],
            "missing_files": [],
            "renamed_volumes": [],
            "invalid_hashes": [],
            "duplicate_entries": 0,
            "failed_files": [],
        },
        "page_path_renames": [],
        "notes_without_topic": 0,
        "question_blogs": 0,
        "hidden_blogs": 0,
        "manifest": str(manifest_path),
        "errors": [],
    }

    notes = _load_collection(legacy_dir / "notes.json", "notes")
    topics = _load_collection(legacy_dir / "topics.json", "topics")
    qas = _load_collection(legacy_dir / "qas.json", "qas")
    comments = _load_collection(legacy_dir / "comments.json", "comments")
    categories = _load_collection(legacy_dir / "categories.json", "categories")
    posts = _load_collection(legacy_dir / "posts.json", "posts")
    albums = _load_collection(legacy_dir / "albums.json", "albums")
    photos = _load_collection(legacy_dir / "photos.json", "photos")
    pages = _load_collection(legacy_dir / "pages.json", "pages")
    recentlies = _load_collection(legacy_dir / "recentlies.json", "recentlies")

    report["data_counts"] = {
        "topics": len(topics),
        "notes": len(notes),
        "qas": len(qas),
        "comments": len(comments),
        "categories": len(categories),
        "posts": len(posts),
        "albums": len(albums),
        "photos": len(photos),
        "pages": len(pages),
        "recentlies": len(recentlies),
    }
    local_index = _index_legacy_images(legacy_img_dir)
    report["images"]["local_indexed"] = len(local_index)
    image_keys, _image_key_counts = _plan_image_keys(
        notes, posts, pages, topics, categories
    )
    local_required = {value for kind, value in image_keys if kind == "local"}
    report["images"]["local_required"] = len(local_required)
    report["images"]["local_found"] = sum(
        1 for digest in local_required if digest in local_index
    )
    for digest in sorted(local_required):
        if digest not in local_index:
            report["errors"].append(f"旧图片 hash 在本地未找到：{digest}")

    owner = User.query.filter_by(role="owner").first()
    if owner is None:
        raise RuntimeError("未找到主人账号，请先执行系统初始化")
    manifest = _load_manifest(manifest_path)

    if not dry_run and selected != {"albums"}:
        backup = create_backup()
        report["backup"] = backup.get("backup", {}).get("name")
        report["backup_removed"] = backup.get("removed", [])

    image_results = _prepare_images(
        image_keys, local_index, owner, report, dry_run
    )

    if dry_run:
        for note in notes:
            if not _oid(note.get("topicId")):
                report["notes_without_topic"] += 1
            if note.get("qa"):
                report["question_blogs"] += 1
            if note.get("hide"):
                report["hidden_blogs"] += 1
        for page_doc in pages:
            raw_path = str(page_doc.get("slug") or page_doc.get("path") or "").strip().lower()
            if raw_path in PAGE_PATH_RENAMES:
                report["page_path_renames"].append(
                    {
                        "old_id": _oid(page_doc.get("_id")),
                        "from": raw_path,
                        "to": PAGE_PATH_RENAMES[raw_path],
                    }
                )
        if "albums" in selected:
            _export_albums(albums, photos, local_index, album_out, report, True)
        report["finished_at"] = utcnow().isoformat() + "Z"
        _write_json(report_path, report)
        return report

    # 1. 分类（随笔记 topics 与博客 categories 一起创建）
    category_map: dict[str, int] = {}
    default_category = None
    if selected & {"categories", "notes", "posts"}:
        for topic in topics:
            old_id = _oid(topic.get("_id"))
            if not old_id:
                continue
            name = str(topic.get("name") or "").strip()
            category, created = _resolve_category(
                name, _time(topic.get("created"))
            )
            if created:
                report["counts"]["categories_created"] += 1
            else:
                report["counts"]["categories_existing"] += 1
            cover_key = _resolve_image_url(str(topic.get("icon") or ""))
            cover_result = image_results.get(cover_key) if cover_key else None
            if _apply_category_cover(category, cover_result):
                report["counts"]["category_covers_set"] += 1
            else:
                report["counts"]["category_covers_missing"] += 1
            db.session.commit()
            category_map[old_id] = category.id
            manifest["categories"][old_id] = category.id
            _save_manifest(manifest_path, manifest)
        for category_doc in categories:
            old_id = _oid(category_doc.get("_id"))
            if not old_id:
                continue
            name = str(category_doc.get("name") or "").strip()
            category, created = _resolve_category(
                name, _time(category_doc.get("created"))
            )
            if created:
                report["counts"]["categories_created"] += 1
            else:
                report["counts"]["categories_existing"] += 1
            db.session.commit()
            category_map[old_id] = category.id
            manifest["categories"][old_id] = category.id
            _save_manifest(manifest_path, manifest)

    # 2. 笔记与博客
    qa_map = {_oid(item.get("_id")): item for item in qas if _oid(item.get("_id"))}
    topic_map = {_oid(item.get("_id")): item for item in topics if _oid(item.get("_id"))}

    def ensure_default_category() -> int:
        nonlocal default_category
        if default_category is None:
            category, _ = _resolve_category(DEFAULT_CATEGORY_NAME, None)
            db.session.commit()
            default_category = category.id
        return default_category

    if "notes" in selected:
        for note in notes:
            old_id = _oid(note.get("_id")) or f"note-{note.get('nid')}"
            title = str(note.get("title") or "").strip()[:200] or "未命名随笔"
            topic_id = _oid(note.get("topicId"))
            if topic_id and topic_id in category_map:
                category_id = category_map[topic_id]
            elif topic_id and topic_id in topic_map:
                category_id = manifest["categories"].get(topic_id) or ensure_default_category()
            else:
                category_id = ensure_default_category()
                if not topic_id:
                    report["notes_without_topic"] += 1
            created_at = _time(note.get("created")) or utcnow()
            updated_at = _time(note.get("modified")) or created_at
            access_type = "public"
            access_payload = None
            if note.get("hide"):
                access_type = "hidden"
                report["hidden_blogs"] += 1
            else:
                qa_id = _oid(note.get("qa"))
                if qa_id:
                    qa = qa_map.get(qa_id)
                    if qa is None:
                        report["errors"].append(
                            f"随笔《{title}》引用的问答不存在：{qa_id}"
                        )
                    else:
                        answers = [
                            str(item).strip()
                            for item in (qa.get("answer") or [])
                            if str(item).strip()
                        ]
                        payload = {
                            "question": str(qa.get("question") or "").strip(),
                            "answers": answers,
                        }
                        try:
                            access_type, access_payload = validate_access(
                                "question", payload
                            )
                            report["question_blogs"] += 1
                        except ApiError as exc:
                            report["errors"].append(
                                f"随笔《{title}》问答权限无效：{exc.message}"
                            )
            content_md = _rewrite_markdown(str(note.get("text") or ""), image_results)
            try:
                _blog, created = _create_or_reuse_blog(
                    manifest_section="notes",
                    old_id=old_id,
                    title=title,
                    category_id=category_id,
                    content_md=content_md,
                    weather=_compact_text(note.get("weather"), 32),
                    mood=_compact_text(note.get("mood"), 32),
                    views=_read_count(note.get("count")),
                    access_type=access_type,
                    access_payload=access_payload,
                    created_at=created_at,
                    updated_at=updated_at,
                    manifest=manifest,
                    report=report,
                )
                if created:
                    report["counts"]["notes_imported"] += 1
                else:
                    report["counts"]["notes_skipped"] += 1
                _save_manifest(manifest_path, manifest)
            except Exception as exc:  # noqa: BLE001
                db.session.rollback()
                report["counts"]["notes_failed"] += 1
                report["errors"].append(
                    f"随笔《{title}》导入失败：{getattr(exc, 'message', None) or exc}"
                )

    if "posts" in selected:
        for post in posts:
            old_id = _oid(post.get("_id"))
            title = str(post.get("title") or "").strip()[:200] or "未命名随笔"
            category_id = category_map.get(_oid(post.get("categoryId")))
            if category_id is None:
                report["counts"]["posts_failed"] += 1
                report["errors"].append(
                    f"博客《{title}》的分类不存在：{_oid(post.get('categoryId'))}"
                )
                continue
            created_at = _time(post.get("created")) or utcnow()
            updated_at = _time(post.get("modified")) or created_at
            content_md = _rewrite_markdown(str(post.get("text") or ""), image_results)
            try:
                _blog, created = _create_or_reuse_blog(
                    manifest_section="posts",
                    old_id=old_id,
                    title=title,
                    category_id=category_id,
                    content_md=content_md,
                    weather=None,
                    mood=None,
                    views=_read_count(post.get("count")),
                    access_type="public",
                    access_payload=None,
                    created_at=created_at,
                    updated_at=updated_at,
                    manifest=manifest,
                    report=report,
                )
                if created:
                    report["counts"]["posts_imported"] += 1
                else:
                    report["counts"]["posts_skipped"] += 1
                _save_manifest(manifest_path, manifest)
            except Exception as exc:  # noqa: BLE001
                db.session.rollback()
                report["counts"]["posts_failed"] += 1
                report["errors"].append(
                    f"博客《{title}》导入失败：{getattr(exc, 'message', None) or exc}"
                )

    # 3. 页面
    if "pages" in selected:
        for page_doc in pages:
            old_id = _oid(page_doc.get("_id"))
            title = str(page_doc.get("title") or "").strip()[:200] or "未命名页面"
            raw_path = str(page_doc.get("slug") or page_doc.get("path") or "").strip().lower()
            if raw_path in PAGE_PATH_RENAMES:
                renamed = PAGE_PATH_RENAMES[raw_path]
                report["page_path_renames"].append(
                    {"old_id": old_id, "from": raw_path, "to": renamed}
                )
                raw_path = renamed
            try:
                path = validate_page_path(raw_path)
            except ApiError as exc:
                report["counts"]["pages_failed"] += 1
                report["errors"].append(f"页面《{title}》路径无效：{exc.message}")
                continue
            existing = None
            section = manifest["pages"]
            if section.get(old_id):
                existing = db.session.get(Page, section[old_id])
            if existing is None:
                existing = Page.query.filter_by(path=path).first()
            if existing is not None:
                section[old_id] = existing.id
                report["counts"]["pages_skipped"] += 1
                _save_manifest(manifest_path, manifest)
                continue
            created_at = _time(page_doc.get("created")) or utcnow()
            updated_at = _time(page_doc.get("modified")) or created_at
            content_md = _rewrite_markdown(str(page_doc.get("text") or ""), image_results)
            try:
                order = int(page_doc.get("order") or 0)
            except (TypeError, ValueError):
                order = 0
            try:
                page = Page(
                    title=title,
                    path=path,
                    content_md=content_md,
                    sort=order,
                    created_at=created_at,
                    updated_at=updated_at,
                )
                db.session.add(page)
                db.session.flush()
                if content_md:
                    refresh_content_images(content_md, PAGE_VOLUME, "page", page.id)
                db.session.commit()
                section[old_id] = page.id
                report["counts"]["pages_imported"] += 1
                _save_manifest(manifest_path, manifest)
            except Exception as exc:  # noqa: BLE001
                db.session.rollback()
                report["counts"]["pages_failed"] += 1
                report["errors"].append(
                    f"页面《{title}》导入失败：{getattr(exc, 'message', None) or exc}"
                )

    # 4. 随笔评论（仅 Note 根评论及其子回复）
    if "comments" in selected:
        for item in comments:
            if str(item.get("refType") or "") != "Note":
                continue
            old_id = _oid(item.get("_id"))
            note_id = _oid(item.get("ref"))
            blog_id = manifest["notes"].get(note_id)
            blog = db.session.get(Blog, blog_id) if blog_id else None
            if blog is None:
                blog = Blog.query.filter_by(
                    title=str(
                        next(
                            (n.get("title") for n in notes if _oid(n.get("_id")) == note_id),
                            "",
                        )
                    )
                ).first()
            if blog is None:
                report["counts"]["comments_failed"] += 1
                report["errors"].append(
                    f"评论无法找到对应随笔：{old_id} -> {note_id}"
                )
                continue
            nickname, user_id = _comment_author(owner, item)
            content = str(item.get("text") or "").strip()
            if not content:
                report["counts"]["comments_failed"] += 1
                report["errors"].append(f"评论内容为空：{old_id}")
                continue
            created_at = _time(item.get("created")) or utcnow()
            section = manifest["comments"]
            existing = None
            if section.get(old_id):
                existing = db.session.get(Comment, section[old_id])
            if existing is None:
                existing = Comment.query.filter_by(
                    target_type="blog",
                    target_id=blog.id,
                    nickname=nickname,
                    content=content,
                    created_at=created_at,
                ).first()
            if existing is not None:
                section[old_id] = existing.id
                report["counts"]["comments_skipped"] += 1
            else:
                try:
                    existing = Comment(
                        user_id=user_id,
                        nickname=nickname,
                        email=str(item.get("mail") or "").strip().lower()[:255],
                        website=_compact_text(item.get("website") or item.get("url"), 255),
                        content=content,
                        status=_comment_status(item.get("state")),
                        target_type="blog",
                        target_id=blog.id,
                        ip=_compact_text(item.get("ip"), 64),
                        region=_compact_text(item.get("location"), 64),
                        ua=_compact_text(item.get("agent"), 255),
                        created_at=created_at,
                    )
                    db.session.add(existing)
                    db.session.flush()
                    db.session.commit()
                    report["counts"]["comments_imported"] += 1
                    section[old_id] = existing.id
                except Exception as exc:  # noqa: BLE001
                    db.session.rollback()
                    report["counts"]["comments_failed"] += 1
                    report["errors"].append(
                        f"评论导入失败（{old_id}）：{getattr(exc, 'message', None) or exc}"
                    )
                    continue
            if isinstance(item.get("children"), list) and item["children"]:
                try:
                    _import_comment_replies(
                        existing, item["children"], owner, manifest, report
                    )
                    db.session.commit()
                except Exception as exc:  # noqa: BLE001
                    db.session.rollback()
                    report["errors"].append(
                        f"评论回复导入失败（{old_id}）：{getattr(exc, 'message', None) or exc}"
                    )
            _save_manifest(manifest_path, manifest)

    # 5. 说说
    if "shuoshuo" in selected:
        for item in recentlies:
            old_id = _oid(item.get("_id"))
            content = str(item.get("content") or "").strip()
            if not content:
                report["counts"]["shuoshuo_failed"] += 1
                report["errors"].append(f"说说内容为空：{old_id}")
                continue
            if len(content) > 500:
                report["counts"]["shuoshuo_failed"] += 1
                report["errors"].append(f"说说内容超过 500 字：{old_id}")
                continue
            created_at = _time(item.get("created")) or utcnow()
            section = manifest["shuoshuo"]
            existing = None
            if section.get(old_id):
                existing = db.session.get(Shuoshuo, section[old_id])
            if existing is None:
                existing = Shuoshuo.query.filter_by(
                    content=content, created_at=created_at
                ).first()
            if existing is not None:
                section[old_id] = existing.id
                report["counts"]["shuoshuo_skipped"] += 1
                _save_manifest(manifest_path, manifest)
                continue
            try:
                row = Shuoshuo(
                    content=content,
                    created_at=created_at,
                    updated_at=created_at,
                )
                db.session.add(row)
                db.session.commit()
                section[old_id] = row.id
                report["counts"]["shuoshuo_imported"] += 1
                _save_manifest(manifest_path, manifest)
            except Exception as exc:  # noqa: BLE001
                db.session.rollback()
                report["counts"]["shuoshuo_failed"] += 1
                report["errors"].append(
                    f"说说导入失败（{old_id}）：{getattr(exc, 'message', None) or exc}"
                )

    # 6. 相册导出
    if "albums" in selected:
        _export_albums(albums, photos, local_index, album_out, report, dry_run)

    report["finished_at"] = utcnow().isoformat() + "Z"
    _write_json(report_path, report)
    return report
