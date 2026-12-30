from __future__ import annotations

import hashlib
import json
import re
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from flask import current_app

from app.extensions import db
from app.models.content import Blog, BlogCategory
from app.models.user import User
from app.services.content import BLOG_VOLUME, refresh_content_images
from app.services.images import original_url, upload_bytes
from app.utils.errors import ApiError
from app.utils.time import utcnow

DEFAULT_CATEGORY_NAME = "旧站随笔"
MAX_JSON_BYTES = 20 * 1024 * 1024
DOWNLOAD_WORKERS = 6
DOWNLOAD_TIMEOUT = 30
USER_AGENT = "Mozilla/5.0 (compatible; BilinLegacyImporter/1.0)"

# ![alt](url "title")：只重写括号中的地址
MARKDOWN_IMAGE_RE = re.compile(r'(!\[[^\]]*\]\()([^)\s]+)((?:\s+"[^"]*")?\))')


def _extract_notes(payload) -> list[dict]:
    if isinstance(payload, dict):
        payload = payload.get("notes") or payload.get("data") or []
    if not isinstance(payload, list):
        raise ApiError(422, "JSON 内容不是随笔列表")
    notes = [item for item in payload if isinstance(item, dict)]
    if not notes:
        raise ApiError(422, "JSON 中没有可导入的随笔")
    return notes


def _note_time(value) -> datetime | None:
    if isinstance(value, dict):
        value = value.get("$date")
    if not value:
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


def _read_count(value) -> int:
    if not isinstance(value, dict):
        return 0
    try:
        return max(0, int(value.get("read") or 0))
    except (TypeError, ValueError):
        return 0


def _resolve_category(category_id: int | None, category_name: str | None) -> BlogCategory:
    if category_id:
        category = db.session.get(BlogCategory, category_id)
        if category is None:
            raise ApiError(422, "目标分类不存在")
        return category
    name = (category_name or "").strip() or DEFAULT_CATEGORY_NAME
    if len(name) > 120:
        raise ApiError(422, "分类名称过长")
    existing = BlogCategory.query.filter_by(name=name).first()
    if existing is not None:
        return existing
    category = BlogCategory(name=name)
    db.session.add(category)
    db.session.commit()
    return category


def _collect_urls(notes: list[dict]) -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()
    for note in notes:
        text = str(note.get("text") or "")
        for match in MARKDOWN_IMAGE_RE.finditer(text):
            url = match.group(2)
            if url not in seen:
                seen.add(url)
                urls.append(url)
    return urls


def _download_all(
    urls: list[str], folder: Path, max_bytes: int
) -> tuple[dict[str, Path], dict[str, str]]:
    downloaded: dict[str, Path] = {}
    errors: dict[str, str] = {}

    def fetch(item: tuple[int, str]):
        index, url = item
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=DOWNLOAD_TIMEOUT) as response:
                if response.status != 200:
                    raise RuntimeError(f"HTTP {response.status}")
                data = response.read(max_bytes + 1)
            if not data:
                raise RuntimeError("空响应")
            if len(data) > max_bytes:
                raise RuntimeError("超过图片大小限制")
            path = folder / f"{index}.bin"
            path.write_bytes(data)
            return url, path, None
        except Exception as exc:  # noqa: BLE001  单张图片失败不影响整体导入
            return url, None, str(exc) or exc.__class__.__name__

    with ThreadPoolExecutor(max_workers=DOWNLOAD_WORKERS) as pool:
        for url, path, failure in pool.map(fetch, enumerate(urls)):
            if path is not None:
                downloaded[url] = path
            else:
                errors[url] = failure or "下载失败"
    return downloaded, errors


def _rewrite_markdown(markdown: str, mapping: dict[str, str]) -> str:
    def replace(match: re.Match[str]) -> str:
        url = match.group(2)
        local = mapping.get(url)
        if not local:
            return match.group(0)
        return f"{match.group(1)}{local}{match.group(3)}"

    return MARKDOWN_IMAGE_RE.sub(replace, markdown)


def import_legacy_notes(
    raw: bytes,
    uploader: User | None,
    category_id: int | None = None,
    category_name: str | None = None,
) -> dict:
    """导入旧站 notes.json：下载正文图片到本地图床并改写正文地址，随笔写入目标分类。"""
    if not raw:
        raise ApiError(422, "JSON 文件为空")
    if len(raw) > MAX_JSON_BYTES:
        raise ApiError(413, "JSON 文件超过 20MB 限制")
    try:
        payload = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ApiError(422, f"JSON 解析失败：{exc}") from exc

    notes = _extract_notes(payload)
    category = _resolve_category(category_id, category_name)

    existing: set[tuple[str, datetime]] = {
        (row.title, row.created_at)
        for row in Blog.query.filter_by(category_id=category.id)
        .with_entities(Blog.title, Blog.created_at)
        .all()
    }
    pending: list[tuple[dict, str, datetime, datetime | None]] = []
    skipped = 0
    for note in notes:
        title = str(note.get("title") or "").strip()[:200] or "未命名随笔"
        created = _note_time(note.get("created")) or utcnow()
        modified = _note_time(note.get("modified"))
        key = (title, created)
        if key in existing:
            skipped += 1
            continue
        existing.add(key)
        pending.append((note, title, created, modified))

    result = {
        "category_id": category.id,
        "category_name": category.name,
        "total": len(notes),
        "imported": 0,
        "skipped": skipped,
        "failed": 0,
        "images_total": 0,
        "images_uploaded": 0,
        "images_failed": 0,
        "errors": [],
    }
    if not pending:
        return result

    urls = _collect_urls([note for note, *_ in pending])
    result["images_total"] = len(urls)
    image_map: dict[str, str] = {}
    image_errors: dict[str, str] = {}
    if urls:
        with tempfile.TemporaryDirectory(prefix="bilin-legacy-") as tmp:
            downloaded, image_errors = _download_all(
                urls, Path(tmp), int(current_app.config["IMAGE_MAX_BYTES"])
            )
            uploaded_by_digest: dict[str, str] = {}
            for url, path in downloaded.items():
                try:
                    data = path.read_bytes()
                    digest = hashlib.sha256(data).hexdigest()
                    local = uploaded_by_digest.get(digest)
                    if local is None:
                        image = upload_bytes(data, uploader=uploader)
                        local = original_url(image.hash, image.ext)
                        uploaded_by_digest[digest] = local
                    image_map[url] = local
                    result["images_uploaded"] += 1
                except Exception as exc:  # noqa: BLE001
                    image_errors[url] = getattr(exc, "message", None) or str(exc)
            result["images_failed"] = len(image_errors)
            for url, reason in image_errors.items():
                result["errors"].append(f"图片处理失败：{url}（{reason}）")

    for note, title, created, modified in pending:
        try:
            content = _rewrite_markdown(str(note.get("text") or ""), image_map)
            blog = Blog(
                title=title,
                category_id=category.id,
                content_md=content,
                weather=(str(note.get("weather") or "").strip()[:32] or None),
                mood=(str(note.get("mood") or "").strip()[:32] or None),
                views=_read_count(note.get("count")),
                access_type="public",
                access_payload=None,
                created_at=created,
                updated_at=modified or created,
            )
            db.session.add(blog)
            db.session.flush()
            if content:
                refresh_content_images(content, BLOG_VOLUME, "blog", blog.id)
            db.session.commit()
            result["imported"] += 1
        except Exception as exc:  # noqa: BLE001  单篇失败记录后继续
            db.session.rollback()
            result["failed"] += 1
            result["errors"].append(
                f"随笔《{title}》导入失败：{getattr(exc, 'message', None) or str(exc)}"
            )
    return result
