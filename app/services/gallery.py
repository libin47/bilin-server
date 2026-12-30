from __future__ import annotations

import re
from pathlib import Path

from flask import current_app
from PIL import Image as PILImage
from sqlalchemy import and_, func, or_

from app.extensions import db
from app.models.album import Album, Volume, VolumeImage
from app.models.image import Image, ImageRef
from app.services.images import (
    inspect_image,
    original_path,
    original_url,
    queue_thumbnails,
    serialize_image,
    thumb_path,
)
from app.utils.errors import ApiError
from app.utils.time import iso, utcnow

SYSTEM_ALBUM_NAME = "系统相册"
ORPHAN_VOLUME_NAME = "图床其他卷"
OWNER_AVATAR_VOLUME = "主人头像卷"
GUEST_AVATAR_VOLUME = "游客头像卷"

HASH_RE = re.compile(r"^[0-9a-f]{64}$")

REF_LABELS = {
    "user": "用户头像",
    "blog": "随笔",
    "blog_category": "博客分类",
    "page": "页面",
    "game": "游戏",
    "trip": "行程",
    "footprint": "足迹",
    "friend": "友链",
    "home": "首页配置",
    "home_theme": "首页主题",
    "home_background": "首页背景",
    "album": "相册",
    "volume": "卷",
    "collection": "收藏",
    "site": "站点",
}


def system_album() -> Album:
    album = Album.query.filter_by(is_system=True).first()
    if album is None:
        album = Album(name=SYSTEM_ALBUM_NAME, description="系统默认相册", is_system=True)
        db.session.add(album)
        db.session.flush()
    return album


def get_or_create_volume(name: str) -> Volume:
    album = system_album()
    volume = Volume.query.filter_by(album_id=album.id, name=name).first()
    if volume is None:
        volume = Volume(album_id=album.id, name=name, is_system=True)
        db.session.add(volume)
        db.session.flush()
    return volume


def ensure_volume_image(volume: Volume, image: Image) -> VolumeImage:
    row = VolumeImage.query.filter_by(volume_id=volume.id, image_id=image.id).first()
    if row is not None:
        return row
    max_sort = (
        db.session.query(func.max(VolumeImage.sort))
        .filter(VolumeImage.volume_id == volume.id)
        .scalar()
    )
    row = VolumeImage(
        volume_id=volume.id,
        image_id=image.id,
        sort=(max_sort or 0) + 1,
        photo_date=utcnow().date(),
    )
    db.session.add(row)
    return row


def add_image_ref(
    image: Image, ref_type: str, ref_id: int, slot: str = "content"
) -> ImageRef:
    row = ImageRef.query.filter_by(
        image_id=image.id, ref_type=ref_type, ref_id=ref_id, slot=slot
    ).first()
    if row is not None:
        return row
    row = ImageRef(image_id=image.id, ref_type=ref_type, ref_id=ref_id, slot=slot)
    db.session.add(row)
    return row


def archive_image(
    digest: str,
    volume_name: str,
    ref_type: str | None = None,
    ref_id: int | None = None,
    slot: str = "content",
) -> Image | None:
    """把图片归档到指定系统卷（幂等），可按需登记引用位置。"""
    image = Image.query.filter_by(hash=digest).first()
    if image is None:
        return None
    volume = get_or_create_volume(volume_name)
    ensure_volume_image(volume, image)
    if ref_type and ref_id is not None:
        add_image_ref(image, ref_type, ref_id, slot)
    db.session.flush()
    return image


def archive_avatar(user, digest: str | None) -> None:
    if not digest:
        return
    volume_name = OWNER_AVATAR_VOLUME if user.role == "owner" else GUEST_AVATAR_VOLUME
    archive_image(digest, volume_name, ref_type="user", ref_id=user.id, slot="avatar")


def delete_image_files(digest: str, ext: str) -> int:
    root = Path(current_app.config["IMAGE_ROOT"])
    removed = 0
    targets = [original_path(root, digest, ext)]
    for size in current_app.config["THUMB_SIZES"]:
        targets.append(thumb_path(root, digest, size))
    for path in targets:
        try:
            path.unlink()
            removed += 1
        except FileNotFoundError:
            continue
    return removed


def delete_image_record(image: Image) -> None:
    ImageRef.query.filter_by(image_id=image.id).delete(synchronize_session=False)
    VolumeImage.query.filter_by(image_id=image.id).delete(synchronize_session=False)
    delete_image_files(image.hash, image.ext)
    db.session.delete(image)


def image_volume_count(image_id: int) -> int:
    return VolumeImage.query.filter_by(image_id=image_id).count()


def unreferenced_image_query():
    """未处理图片：已落库、未标记不处理，且不在任何卷或被任何记录引用。"""
    used = db.select(VolumeImage.image_id)
    referenced = db.select(ImageRef.image_id)
    return Image.query.filter(
        Image.state == "active",
        Image.id.not_in(used),
        Image.id.not_in(referenced),
    )


def delete_image(image: Image) -> None:
    if image.state == "ignored":
        raise ApiError(409, "图片已标记为不处理，请先取消处理后再删除")
    refs = refs_for([image.id]).get(image.id, [])
    volumes = volumes_for([image.id]).get(image.id, [])
    if refs or volumes:
        parts = [f"{ref['label']}「{ref['name']}」" for ref in refs[:5]]
        if not parts:
            parts = [f"卷「{item['name']}」" for item in volumes[:5]]
        raise ApiError(409, f"图片仍被引用（{'、'.join(parts)}），无法删除")
    delete_image_record(image)
    db.session.commit()


def delete_volume(volume: Volume) -> None:
    if volume.is_system:
        raise ApiError(403, "系统卷不允许删除")
    name = volume.name
    image_ids = {
        item.image_id for item in volume.images if item.image_id is not None
    }
    db.session.delete(volume)
    db.session.flush()

    removed = 0
    for image_id in image_ids:
        if image_volume_count(image_id) > 0:
            continue
        image = db.session.get(Image, image_id)
        if image is None:
            continue
        delete_image_record(image)
        removed += 1
    db.session.commit()
    current_app.logger.info("删除卷 %s，回收图片 %s 张", name, removed)


def disk_images() -> dict:
    """扫描图片根目录，返回 {hash: {hash, ext, size, path}}（忽略缩略图与夹具目录）。"""
    root = Path(current_app.config["IMAGE_ROOT"])
    result: dict[str, dict] = {}
    if not root.exists():
        return result
    for first in root.iterdir():
        if not first.is_dir() or not re.fullmatch(r"[0-9a-f]{2}", first.name):
            continue
        for second in first.iterdir():
            if not second.is_dir() or not re.fullmatch(r"[0-9a-f]{2}", second.name):
                continue
            for file in second.iterdir():
                if not file.is_file():
                    continue
                stem, dot, ext = file.name.partition(".")
                if not dot or not HASH_RE.match(stem):
                    continue
                result[stem] = {
                    "hash": stem,
                    "ext": ext.lower(),
                    "size": file.stat().st_size,
                    "path": file,
                }
    return result


def orphan_payload(info: dict) -> dict:
    return {
        "hash": info["hash"],
        "ext": info["ext"],
        "size": info["size"],
        "url": original_url(info["hash"], info["ext"]),
    }


def scan_images() -> dict:
    disk = disk_images()
    rows = Image.query.all()
    db_hashes = {row.hash for row in rows}
    orphans = [orphan_payload(info) for key, info in disk.items() if key not in db_hashes]
    missing = [row.hash for row in rows if row.hash not in disk]
    orphans.sort(key=lambda item: item["hash"])
    return {
        "db_total": len(rows),
        "disk_total": len(disk),
        "missing_files": missing,
        "orphans": orphans,
    }


def import_orphan(digest: str) -> Image:
    """把磁盘上未落库的图片登记进 images 表。"""
    if not HASH_RE.match(digest):
        raise ApiError(422, "图片 hash 格式不正确")
    info = disk_images().get(digest)
    if info is None:
        raise ApiError(404, "磁盘上不存在该图片")
    if Image.query.filter_by(hash=digest).first() is not None:
        return Image.query.filter_by(hash=digest).first()

    data = info["path"].read_bytes()
    fmt, width, height = inspect_image(data)
    ext = current_app.config["IMAGE_ALLOWED_FORMATS"][fmt]
    source = info["path"]
    target = original_path(current_app.config["IMAGE_ROOT"], digest, ext)
    if source != target:
        target.parent.mkdir(parents=True, exist_ok=True)
        source.replace(target)

    image = Image(
        hash=digest,
        ext=ext,
        mime=PILImage.MIME.get(fmt) or f"image/{ext}",
        size=len(data),
        width=width,
        height=height,
        state="active",
    )
    db.session.add(image)
    db.session.commit()
    queue_thumbnails(digest, ext)
    return image


def mark_ignored(images: list[Image]) -> int:
    """标记不处理：state=ignored 并归档进图床其他卷。"""
    if not images:
        return 0
    volume = get_or_create_volume(ORPHAN_VOLUME_NAME)
    for image in images:
        image.state = "ignored"
        ensure_volume_image(volume, image)
    db.session.commit()
    return len(images)


def unmark_ignored(image: Image) -> int:
    """取消不处理：恢复 active 并从图床其他卷移出。"""
    if image.state != "ignored":
        return 0
    volume = (
        db.session.query(Volume)
        .join(Album, Album.id == Volume.album_id)
        .filter(Album.is_system.is_(True), Volume.name == ORPHAN_VOLUME_NAME)
        .first()
    )
    if volume is not None:
        VolumeImage.query.filter_by(
            volume_id=volume.id, image_id=image.id
        ).delete(synchronize_session=False)
    image.state = "active"
    db.session.commit()
    return 1


def delete_orphan(digest: str) -> None:
    if not HASH_RE.match(digest):
        raise ApiError(422, "图片 hash 格式不正确")
    if Image.query.filter_by(hash=digest).first() is not None:
        raise ApiError(409, "该图片已落库，请通过图片删除接口处理")
    root = Path(current_app.config["IMAGE_ROOT"])
    folder = root / digest[:2] / digest[2:4]
    removed = 0
    if folder.exists():
        for name in (digest, f"{digest}_200", f"{digest}_400"):
            for path in folder.glob(f"{name}.*"):
                path.unlink()
                removed += 1
    if removed == 0:
        raise ApiError(404, "磁盘上不存在该图片")


def _ref_target_ids(ref_type: str, keyword: str) -> set[int]:
    """按引用类型和名称关键词解析业务对象 ID。"""
    from app.models.collection import Collection, Site
    from app.models.content import Blog, BlogCategory, Page
    from app.models.friend import Friend
    from app.models.game import Game
    from app.models.home import HomeTheme, StaticHomeBackground
    from app.models.trip import Footprint, Trip
    from app.models.user import User

    needle = f"%{keyword}%"
    if ref_type == "user":
        rows = db.session.query(User.id).filter(User.nickname.ilike(needle)).all()
    elif ref_type == "blog":
        rows = db.session.query(Blog.id).filter(Blog.title.ilike(needle)).all()
    elif ref_type == "blog_category":
        rows = (
            db.session.query(BlogCategory.id)
            .filter(BlogCategory.name.ilike(needle))
            .all()
        )
    elif ref_type == "page":
        rows = db.session.query(Page.id).filter(Page.title.ilike(needle)).all()
    elif ref_type == "game":
        rows = db.session.query(Game.id).filter(Game.name.ilike(needle)).all()
    elif ref_type == "trip":
        rows = db.session.query(Trip.id).filter(Trip.name.ilike(needle)).all()
    elif ref_type == "footprint":
        rows = (
            db.session.query(Footprint.id)
            .filter(
                or_(
                    Footprint.title.ilike(needle),
                    Footprint.city.ilike(needle),
                )
            )
            .all()
        )
    elif ref_type == "friend":
        rows = (
            db.session.query(Friend.id).filter(Friend.nickname.ilike(needle)).all()
        )
    elif ref_type == "home_theme":
        rows = db.session.query(HomeTheme.id).filter(HomeTheme.name.ilike(needle)).all()
    elif ref_type == "home_background":
        raw = keyword.lstrip("#").strip()
        if raw.isdigit() and db.session.get(StaticHomeBackground, int(raw)) is not None:
            rows = [(int(raw),)]
        else:
            rows = []
    elif ref_type == "album":
        rows = db.session.query(Album.id).filter(Album.name.ilike(needle)).all()
    elif ref_type == "volume":
        rows = db.session.query(Volume.id).filter(Volume.name.ilike(needle)).all()
    elif ref_type == "collection":
        rows = db.session.query(Collection.id).filter(Collection.name.ilike(needle)).all()
    elif ref_type == "site":
        rows = db.session.query(Site.id).filter(Site.name.ilike(needle)).all()
    else:
        rows = []
    return {row[0] for row in rows}


def ref_image_condition(ref_type: str | None, keyword: str = ""):
    """构造图片引用筛选条件：类型精确匹配，名称关键词按业务对象解析。"""
    types = [ref_type] if ref_type else [item for item in REF_LABELS if item != "home"]
    clauses = []
    for kind in types:
        if not keyword:
            clauses.append(ImageRef.ref_type == kind)
            continue
        ids = _ref_target_ids(kind, keyword)
        if ids:
            clauses.append(and_(ImageRef.ref_type == kind, ImageRef.ref_id.in_(ids)))
    if not clauses:
        return Image.id.in_(db.select(ImageRef.image_id).where(ImageRef.id == -1))
    return Image.id.in_(db.select(ImageRef.image_id).where(or_(*clauses)))


def filter_admin_images(
    stmt,
    volume_id: int | None = None,
    ref_type: str | None = None,
    ref_q: str | None = None,
):
    """给后台图床查询附加卷和引用筛选条件。"""
    if volume_id is not None:
        stmt = stmt.filter(
            Image.id.in_(
                db.select(VolumeImage.image_id).where(
                    VolumeImage.volume_id == volume_id,
                    VolumeImage.image_id.isnot(None),
                )
            )
        )
    if ref_type or ref_q:
        stmt = stmt.filter(ref_image_condition(ref_type, (ref_q or "").strip()))
    return stmt


def image_filter_options() -> dict:
    """后台图床筛选选项：卷列表与引用类型列表。"""
    rows = (
        db.session.query(
            Volume.id,
            Volume.name,
            Album.id,
            Album.name,
            Volume.is_system,
        )
        .join(Album, Album.id == Volume.album_id)
        .order_by(Album.is_system.asc(), Album.id.asc(), Volume.id.asc())
        .all()
    )
    return {
        "volumes": [
            {
                "id": volume_id,
                "name": volume_name,
                "album_id": album_id,
                "album_name": album_name,
                "is_system": bool(is_system),
            }
            for volume_id, volume_name, album_id, album_name, is_system in rows
        ],
        "ref_types": [
            {"value": value, "label": label} for value, label in REF_LABELS.items()
        ],
    }


def volumes_for(image_ids: list[int]) -> dict:
    mapping: dict[int, list[dict]] = {image_id: [] for image_id in image_ids}
    if not image_ids:
        return mapping
    rows = (
        db.session.query(VolumeImage.image_id, Volume.id, Volume.name)
        .join(Volume, Volume.id == VolumeImage.volume_id)
        .filter(VolumeImage.image_id.in_(image_ids))
        .all()
    )
    for image_id, volume_id, name in rows:
        mapping.setdefault(image_id, []).append({"id": volume_id, "name": name})
    return mapping


def _ref_names(ref_type: str, ids: set[int]) -> dict[int, tuple[str, str | None]]:
    """按引用类型批量解析可读名称与管理端跳转目标。"""
    from app.models.content import Blog, BlogCategory, Page
    from app.models.friend import Friend
    from app.models.game import Game
    from app.models.home import HomeTheme, StaticHomeBackground
    from app.models.trip import Footprint, Trip
    from app.models.user import User

    result: dict[int, tuple[str, str | None]] = {}

    def add(ref_id: int, name: str | None, target: str | None) -> None:
        result[ref_id] = (name or f"#{ref_id}", target)

    if ref_type == "user":
        for row in User.query.filter(User.id.in_(ids)).all():
            add(row.id, row.nickname, "/users")
    elif ref_type == "blog":
        for row in Blog.query.filter(Blog.id.in_(ids)).all():
            add(row.id, row.title, f"/blogs/{row.id}/edit")
    elif ref_type == "blog_category":
        for row in BlogCategory.query.filter(BlogCategory.id.in_(ids)).all():
            add(row.id, row.name, "/blog-categories")
    elif ref_type == "page":
        for row in Page.query.filter(Page.id.in_(ids)).all():
            add(row.id, row.title, "/pages")
    elif ref_type == "game":
        for row in Game.query.filter(Game.id.in_(ids)).all():
            add(row.id, row.name, f"/games/{row.id}/edit")
    elif ref_type == "trip":
        for row in Trip.query.filter(Trip.id.in_(ids)).all():
            add(row.id, row.name, f"/trips/{row.id}/edit")
    elif ref_type == "footprint":
        for row in Footprint.query.filter(Footprint.id.in_(ids)).all():
            add(row.id, row.title or row.city, f"/footprints/{row.id}/edit")
    elif ref_type == "friend":
        for row in Friend.query.filter(Friend.id.in_(ids)).all():
            add(row.id, row.nickname, "/friends")
    elif ref_type == "home_theme":
        for row in HomeTheme.query.filter(HomeTheme.id.in_(ids)).all():
            add(row.id, row.name, "/home")
    elif ref_type == "home_background":
        for row in StaticHomeBackground.query.filter(
            StaticHomeBackground.id.in_(ids)
        ).all():
            add(row.id, f"首页背景 #{row.id}", "/home")
    elif ref_type == "album":
        for row in Album.query.filter(Album.id.in_(ids)).all():
            add(row.id, row.name, "/albums")
    elif ref_type == "volume":
        for row in Volume.query.filter(Volume.id.in_(ids)).all():
            add(row.id, row.name, f"/albums/volumes/{row.id}/edit")
    elif ref_type in {"collection", "site"}:
        from app.models.collection import Collection, Site

        model = Collection if ref_type == "collection" else Site
        target = "/collections" if ref_type == "collection" else "/sites"
        for row in model.query.filter(model.id.in_(ids)).all():
            add(row.id, row.name, target)
    return result


def refs_for(image_ids: list[int]) -> dict:
    mapping: dict[int, list[dict]] = {image_id: [] for image_id in image_ids}
    if not image_ids:
        return mapping
    rows = (
        ImageRef.query.filter(ImageRef.image_id.in_(image_ids))
        .order_by(ImageRef.id.asc())
        .all()
    )
    grouped: dict[str, set[int]] = {}
    for row in rows:
        grouped.setdefault(row.ref_type, set()).add(row.ref_id)
    names: dict[tuple[str, int], tuple[str, str | None]] = {}
    for ref_type, ids in grouped.items():
        for ref_id, resolved in _ref_names(ref_type, ids).items():
            names[(ref_type, ref_id)] = resolved
    for row in rows:
        name, target = names.get((row.ref_type, row.ref_id), (f"#{row.ref_id}", None))
        mapping.setdefault(row.image_id, []).append(
            {
                "ref_type": row.ref_type,
                "ref_id": row.ref_id,
                "slot": row.slot,
                "label": REF_LABELS.get(row.ref_type, row.ref_type),
                "name": name,
                "target": target,
            }
        )
    return mapping


def admin_image_payload(image: Image, volumes, refs, host: str | None = None) -> dict:
    payload = serialize_image(image, host=host)
    payload.update(
        {
            "state": image.state,
            "volumes": volumes,
            "refs": refs,
            "created_at": iso(image.created_at),
        }
    )
    return payload


def paginate(rows: list, page: int, page_size: int) -> tuple[list, int]:
    total = len(rows)
    start = (page - 1) * page_size
    return rows[start : start + page_size], total
