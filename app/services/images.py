from __future__ import annotations

import base64
import hashlib
import io
import os
import re
from pathlib import Path
from urllib.parse import urlparse

from flask import current_app
from PIL import ExifTags
from PIL import Image as PILImage
from PIL import ImageFilter, ImageOps
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.image import Image
from app.models.user import User
from app.utils.errors import ApiError


def original_path(root: str | Path, digest: str, ext: str) -> Path:
    return Path(root) / digest[:2] / digest[2:4] / f"{digest}.{ext}"


def thumb_path(root: str | Path, digest: str, size: int) -> Path:
    return Path(root) / digest[:2] / digest[2:4] / f"{digest}_{size}.webp"


def base_url() -> str:
    from app.services.settings import get_setting

    configured = get_setting("image.base_url") or ""
    return (configured or current_app.config["IMAGE_BASE_URL"]).rstrip("/")


def original_url(digest: str, ext: str, host: str | None = None) -> str:
    host = (host or base_url()).rstrip("/")
    return f"{host}/{digest}.{ext}"


def thumb_url(digest: str, size: int, host: str | None = None) -> str:
    host = (host or base_url()).rstrip("/")
    return f"{host}/t/{size}/{digest}.webp"


def image_url(digest: str | None, host: str | None = None) -> str | None:
    """通过 hash 反查扩展名并拼接完整图片地址。"""
    if not digest:
        return None
    row = Image.query.filter_by(hash=digest).first()
    if row is None:
        return None
    return original_url(row.hash, row.ext, host=host)


HASH_RE = re.compile(r"^[0-9a-f]{64}$")
IMAGE_REF_MAX_LENGTH = 600


def resolve_image_hash(value, label: str = "图片") -> str:
    """把图片 hash 或图床 URL 统一转换为已存在的图片 hash。

    - 空值返回空字符串；
    - 64 位十六进制 hash 直接校验存在性；
    - 图床 URL 必须与当前 ``image.base_url`` 的协议、主机（含端口）完全一致，
      路径文件名需对应 images 表中已存在的图片（支持原图与缩略图路径）。
    """
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ApiError(422, f"{label} hash 格式不正确")
    text = value.strip()
    if not text:
        return ""
    if len(text) > IMAGE_REF_MAX_LENGTH:
        raise ApiError(422, f"{label}地址过长")
    digest = text.lower()
    if HASH_RE.match(digest):
        if Image.query.filter_by(hash=digest).first() is None:
            raise ApiError(422, f"{label}图片不存在")
        return digest

    if "://" not in text:
        raise ApiError(422, f"{label}格式不正确，请填写图片 hash 或图床完整 URL")

    host = base_url()
    if not host:
        raise ApiError(422, "图床基础 URL 未配置，无法校验图片地址")
    base = urlparse(host)
    if (
        base.scheme not in ("http", "https")
        or not base.netloc
        or base.query
        or base.fragment
        or base.username
        or base.password
    ):
        raise ApiError(422, "图床基础 URL 配置无效，请先在设定中检查图床地址")

    parsed = urlparse(text)
    if parsed.scheme.lower() not in ("http", "https"):
        raise ApiError(422, "图片地址仅支持 http 或 https")
    if not parsed.netloc:
        raise ApiError(422, "图片地址必须为完整的 http(s) 地址")
    if any(ch.isspace() for ch in text) or parsed.query or parsed.fragment:
        raise ApiError(422, "图片地址不能包含空白字符、查询参数或片段")
    if (
        parsed.username
        or parsed.password
        or parsed.scheme.lower() != base.scheme.lower()
        or parsed.netloc.lower() != base.netloc.lower()
    ):
        raise ApiError(
            422, f"图片地址必须来自已配置的图床域名：{base.scheme}://{base.netloc}"
        )

    path = parsed.path
    prefix = base.path.rstrip("/")
    if prefix:
        if not path.startswith(prefix + "/"):
            raise ApiError(422, f"{label}地址与图床目录不匹配")
        path = path[len(prefix):]
    if not path.startswith("/"):
        raise ApiError(422, f"{label}地址与图床目录不匹配")

    segments = path[1:].split("/")
    if len(segments) == 1:
        filename = segments[0]
        is_thumb = False
        thumb_size = None
    elif (
        len(segments) == 3
        and segments[0] == "t"
        and segments[1].isdigit()
    ):
        thumb_size = int(segments[1])
        allowed_sizes = tuple(current_app.config.get("THUMB_SIZES") or (200, 400))
        if thumb_size not in allowed_sizes:
            raise ApiError(422, f"{label}地址中的缩略图尺寸不受支持")
        filename = segments[2]
        is_thumb = True
    else:
        raise ApiError(422, f"{label}地址与图床图片路径不匹配")

    stem, dot, ext = filename.rpartition(".")
    if not dot or not HASH_RE.match(stem.lower()):
        raise ApiError(422, f"{label}地址中的文件名不是有效的图片 hash")
    digest = stem.lower()
    row = Image.query.filter_by(hash=digest).first()
    if row is None:
        raise ApiError(422, f"{label}图片不存在")
    if is_thumb:
        if ext.lower() != "webp":
            raise ApiError(422, f"{label}地址中的缩略图文件名不正确")
    elif ext.lower() != (row.ext or "").lower():
        raise ApiError(422, f"{label}地址中的图片文件名与已有图片不匹配")
    return digest


EMPTY_IMAGE_META = {
    "url": None,
    "dominant_color": None,
    "lqip": None,
    "width": None,
    "height": None,
}


def image_meta_map(
    digests: list[str | None] | set[str | None], host: str | None = None
) -> dict[str, dict]:
    """批量按 hash 返回图片元数据，避免在列表循环中逐条查询。"""
    hashes = {digest for digest in digests if digest}
    if not hashes:
        return {}
    host = (host or base_url()).rstrip("/")
    rows = (
        Image.query.with_entities(
            Image.hash,
            Image.ext,
            Image.dominant_color,
            Image.lqip,
            Image.width,
            Image.height,
        )
        .filter(Image.hash.in_(hashes))
        .all()
    )
    return {
        digest: {
            "url": original_url(digest, ext, host=host),
            "dominant_color": dominant_color,
            "lqip": lqip,
            "width": width,
            "height": height,
        }
        for digest, ext, dominant_color, lqip, width, height in rows
    }


def image_meta(digest: str | None, host: str | None = None) -> dict:
    """按 hash 返回图片地址、主色调与 LQIP，供前端渐进加载使用。"""
    if not digest:
        return EMPTY_IMAGE_META
    return image_meta_map([digest], host=host).get(digest) or EMPTY_IMAGE_META


def serialize_image(
    image: Image, host: str | None = None, *, include_exif: bool = True
) -> dict:
    host = (host or base_url()).rstrip("/")
    payload = {
        "id": image.id,
        "hash": image.hash,
        "ext": image.ext,
        "mime": image.mime,
        "size": image.size,
        "width": image.width,
        "height": image.height,
        "url": original_url(image.hash, image.ext, host=host),
        "thumb200": thumb_url(image.hash, 200, host=host)
        if image.has_thumb200
        else None,
        "thumb400": thumb_url(image.hash, 400, host=host)
        if image.has_thumb400
        else None,
        "dominant_color": image.dominant_color,
        "lqip": image.lqip,
    }
    if include_exif:
        payload["exif"] = image.exif
    return payload


def _to_float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _format_exif(raw: dict) -> dict | None:
    """把 EXIF 中常用的拍摄参数整理成可读字段。"""
    if not raw:
        return None
    make = str(raw.get("Make") or "").strip()
    model = str(raw.get("Model") or "").strip()
    camera = " ".join(item for item in (make, model) if item).strip()
    if camera and model and make and model.lower().startswith(make.lower()):
        camera = model
    result: dict = {}
    if camera:
        result["camera"] = camera
    lens = raw.get("LensModel") or raw.get("LensMake")
    if lens:
        result["lens"] = str(lens).strip()

    f_number = _to_float(raw.get("FNumber"))
    if f_number:
        result["aperture"] = f"f/{f_number:.1f}".rstrip("0").rstrip(".")
    exposure = _to_float(raw.get("ExposureTime"))
    if exposure:
        if exposure >= 1:
            result["shutter"] = f"{exposure:g}s"
        else:
            result["shutter"] = f"1/{round(1 / exposure)}s"
    iso = raw.get("ISOSpeedRatings") or raw.get("PhotographicSensitivity")
    if isinstance(iso, (list, tuple)):
        iso = iso[0] if iso else None
    if iso not in (None, ""):
        result["iso"] = iso
    focal = _to_float(raw.get("FocalLength"))
    if focal:
        result["focal_length"] = f"{focal:g}mm"
    focal_35 = _to_float(raw.get("FocalLengthIn35mmFilm"))
    if focal_35:
        result["focal_length_35mm"] = f"{focal_35:g}mm"
    taken = raw.get("DateTimeOriginal") or raw.get("DateTimeDigitized") or raw.get("DateTime")
    if taken:
        result["taken_at"] = str(taken).strip()
    return result or None


def extract_exif(img: PILImage.Image) -> dict | None:
    try:
        exif = img.getexif()
        if not exif:
            return None
        raw: dict = {}
        for tag, value in exif.items():
            name = ExifTags.TAGS.get(tag)
            if name:
                raw[name] = value
        try:
            exif_ifd = exif.get_ifd(0x8769)
        except Exception:  # noqa: BLE001
            exif_ifd = {}
        for tag, value in (exif_ifd or {}).items():
            name = ExifTags.TAGS.get(tag)
            if name:
                raw.setdefault(name, value)
        return _format_exif(raw)
    except Exception:  # noqa: BLE001
        return None


def extract_dominant_color(img: PILImage.Image) -> str:
    rgb = img.convert("RGB").resize((64, 64), PILImage.LANCZOS)
    quantized = rgb.quantize(colors=8, method=PILImage.Quantize.MEDIANCUT)
    palette = quantized.getpalette() or []
    colors = quantized.getcolors() or []
    if colors:
        colors.sort(key=lambda item: item[0], reverse=True)
        _, index = colors[0]
        offset = index * 3
        if len(palette) >= offset + 3:
            red, green, blue = palette[offset : offset + 3]
            return f"#{red:02x}{green:02x}{blue:02x}"
    red, green, blue = rgb.resize((1, 1)).getpixel((0, 0))
    return f"#{red:02x}{green:02x}{blue:02x}"


def build_lqip(img: PILImage.Image) -> str:
    tiny = img.convert("RGB").resize((20, 20), PILImage.LANCZOS)
    tiny = tiny.filter(ImageFilter.GaussianBlur(radius=1.1))
    buffer = io.BytesIO()
    tiny.save(buffer, "JPEG", quality=35, optimize=True)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"


def analyze_image(data: bytes) -> dict:
    """提取主色调、20×20 模糊占位图（LQIP）与 EXIF 拍摄参数。"""
    result = {"dominant_color": None, "lqip": None, "exif": None}
    try:
        with PILImage.open(io.BytesIO(data)) as opened:
            exif = extract_exif(opened)
            try:
                img = ImageOps.exif_transpose(opened)
            except Exception:  # noqa: BLE001
                img = opened
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            result["dominant_color"] = extract_dominant_color(img)
            result["lqip"] = build_lqip(img)
            result["exif"] = exif
    except Exception:  # noqa: BLE001
        current_app.logger.exception("图片主色调/LQIP 分析失败")
    return result


def _oriented_size(img: PILImage.Image) -> tuple[int, int]:
    """返回按 EXIF Orientation 旋转后的显示宽高（5~8 表示宽高互换）。"""
    width, height = img.size
    try:
        orientation = img.getexif().get(274, 1)
    except Exception:  # noqa: BLE001
        orientation = 1
    if orientation in (5, 6, 7, 8):
        return height, width
    return width, height


def inspect_image(data: bytes) -> tuple[str, int, int]:
    try:
        with PILImage.open(io.BytesIO(data)) as probe:
            probe.verify()
        with PILImage.open(io.BytesIO(data)) as probe:
            fmt = probe.format
            width, height = _oriented_size(probe)
    except Exception as exc:  # noqa: BLE001
        raise ApiError(422, "无法识别的图片文件") from exc
    allowed = current_app.config["IMAGE_ALLOWED_FORMATS"]
    if fmt not in allowed:
        raise ApiError(422, f"不支持的图片格式：{fmt}")
    return fmt, width, height


def generate_thumbnails(digest: str, ext: str) -> dict:
    from app.utils.locks import redis_lock

    with redis_lock(f"thumb:{digest}", timeout=120, blocking_timeout=30):
        return _generate_thumbnails(digest, ext)


def _generate_thumbnails(digest: str, ext: str) -> dict:
    root = current_app.config["IMAGE_ROOT"]
    source = original_path(root, digest, ext)
    result: dict[int, bool] = {}
    if not source.exists():
        return result
    for size in current_app.config["THUMB_SIZES"]:
        target = thumb_path(root, digest, size)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with PILImage.open(source) as img:
                oriented = ImageOps.exif_transpose(img)
                oriented.thumbnail((size, size), PILImage.LANCZOS)
                if oriented.mode not in ("RGB", "RGBA"):
                    oriented = oriented.convert("RGBA")
                oriented.save(target, "WEBP", quality=85, method=6)
            result[size] = True
        except Exception:  # noqa: BLE001
            current_app.logger.exception("缩略图生成失败: %s (%s)", digest, size)
            result[size] = False
    row = Image.query.filter_by(hash=digest).first()
    if row is not None:
        row.has_thumb200 = result.get(200, False)
        row.has_thumb400 = result.get(400, False)
        db.session.commit()
    return result


def repair_image_orientation() -> dict:
    """修正已入库图片受 EXIF Orientation 影响的宽高，并重新生成缩略图。"""
    root = current_app.config["IMAGE_ROOT"]
    rows = Image.query.all()
    fixed: list[dict] = []
    missing: list[str] = []
    regenerate: list[tuple[str, str]] = []
    for row in rows:
        source = original_path(root, row.hash, row.ext)
        if not source.exists():
            missing.append(row.hash)
            continue
        try:
            with PILImage.open(source) as probe:
                width, height = _oriented_size(probe)
                try:
                    orientation = probe.getexif().get(274, 1)
                except Exception:  # noqa: BLE001
                    orientation = 1
        except Exception:  # noqa: BLE001
            missing.append(row.hash)
            continue
        if row.width != width or row.height != height:
            fixed.append(
                {
                    "hash": row.hash,
                    "from": [row.width, row.height],
                    "to": [width, height],
                }
            )
            row.width = width
            row.height = height
        if orientation in (5, 6, 7, 8):
            regenerate.append((row.hash, row.ext))
    db.session.commit()
    for digest, ext in regenerate:
        generate_thumbnails(digest, ext)
    return {
        "checked": len(rows),
        "fixed": fixed,
        "thumbnails_regenerated": len(regenerate),
        "missing_files": missing,
    }


def queue_thumbnails(digest: str, ext: str) -> None:
    if current_app.config["CELERY_TASK_ALWAYS_EAGER"]:
        generate_thumbnails(digest, ext)
        return
    from app.tasks.images import generate_thumbnails_task

    generate_thumbnails_task.delay(digest, ext)


def upload_bytes(data: bytes, uploader: User | None = None) -> Image:
    if not data:
        raise ApiError(422, "文件为空")
    if len(data) > current_app.config["IMAGE_MAX_BYTES"]:
        raise ApiError(413, "图片超过 20MB 限制")

    fmt, width, height = inspect_image(data)
    limit = current_app.config["IMAGE_MAX_PIXELS"]
    if width > limit or height > limit:
        raise ApiError(422, f"图片像素超过 {limit}×{limit} 限制")
    max_pixel_count = int(current_app.config.get("IMAGE_MAX_PIXEL_COUNT", 0) or 0)
    if max_pixel_count and width * height > max_pixel_count:
        raise ApiError(422, "图片总像素超过限制")
    ext = current_app.config["IMAGE_ALLOWED_FORMATS"][fmt]
    mime = PILImage.MIME.get(fmt) or f"image/{ext}"
    digest = hashlib.sha256(data).hexdigest()

    image = Image.query.filter_by(hash=digest).first()
    if image is None:
        path = original_path(current_app.config["IMAGE_ROOT"], digest, ext)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(path.suffix + ".tmp")
        temp.write_bytes(data)
        os.replace(temp, path)

        metadata = analyze_image(data)
        image = Image(
            hash=digest,
            ext=ext,
            mime=mime,
            size=len(data),
            width=width,
            height=height,
            dominant_color=metadata["dominant_color"],
            lqip=metadata["lqip"],
            exif=metadata["exif"],
            uploader_id=uploader.id if uploader else None,
        )
        db.session.add(image)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            image = Image.query.filter_by(hash=digest).first()
            if image is None:
                raise ApiError(500, "图片写入失败")
    else:
        path = original_path(current_app.config["IMAGE_ROOT"], digest, image.ext)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        # 旧图片缺少主色调/LQIP/EXIF 时在重复上传时补齐
        if not image.dominant_color or not image.lqip or image.exif is None:
            metadata = analyze_image(data)
            if not image.dominant_color:
                image.dominant_color = metadata["dominant_color"]
            if not image.lqip:
                image.lqip = metadata["lqip"]
            if image.exif is None:
                image.exif = metadata["exif"]
            db.session.commit()

    queue_thumbnails(digest, image.ext)
    db.session.expire_all()
    refreshed = Image.query.filter_by(hash=digest).first()
    return refreshed or image
