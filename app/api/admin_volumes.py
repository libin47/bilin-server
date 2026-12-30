from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models.album import Album, Volume
from app.schemas.album import (
    AdminVolumeDetailSchema,
    AdminVolumeListQuerySchema,
    AdminVolumeListSchema,
    AlbumVolumeSchema,
    VolumeImagesWriteSchema,
    VolumeUpdateSchema,
    VolumeWriteSchema,
)
from app.schemas.common import envelope
from app.services.album import (
    apply_volume_items,
    image_counts,
    volume_detail_payload,
    volume_items,
    volume_payload,
    volume_payloads,
)
from app.services.content import validate_access
from app.services.gallery import delete_volume
from app.utils.auth import require_owner
from app.utils.errors import ApiError
from app.utils.locks import redis_lock

blp = Blueprint(
    "admin_volumes", __name__, url_prefix="/api/v1/admin/volumes", description="管理端相册卷"
)


def _admin_payload(volume: Volume, user, count: int | None = None) -> dict:
    payload = volume_payload(volume, user, count)
    payload.update(
        {"access_payload": volume.access_payload, "is_system": volume.is_system}
    )
    return payload


def _detail_payload(volume: Volume, user) -> dict:
    payload = _admin_payload(volume, user)
    payload.update(
        {
            "album": (
                {"id": volume.album.id, "name": volume.album.name}
                if volume.album
                else None
            ),
            "items": volume_items(volume),
        }
    )
    return payload


def _ensure_unique_name(album_id: int, name: str, exclude_id: int | None = None) -> None:
    stmt = Volume.query.filter(Volume.album_id == album_id, Volume.name == name)
    if exclude_id is not None:
        stmt = stmt.filter(Volume.id != exclude_id)
    if stmt.first() is not None:
        raise ApiError(409, "同一册下卷名称已存在")


@blp.route("")
class AdminVolumeList(MethodView):
    @blp.arguments(AdminVolumeListQuerySchema, location="query")
    @blp.response(200, envelope(AdminVolumeListSchema))
    def get(self, query):
        """卷清单：支持按册筛选，含图片数与权限。"""
        user = require_owner()
        stmt = Volume.query.options(joinedload(Volume.album))
        if query["album_id"]:
            stmt = stmt.filter(Volume.album_id == query["album_id"])
        stmt = stmt.order_by(Volume.id.desc())
        total = stmt.count()
        rows = (
            stmt.offset((query["page"] - 1) * query["page_size"])
            .limit(query["page_size"])
            .all()
        )
        counts = image_counts([row.id for row in rows])
        items = volume_payloads(rows, user, counts)
        for item, row in zip(items, rows):
            item.update(
                {"access_payload": row.access_payload, "is_system": row.is_system}
            )
        return {
            "code": 0,
            "message": "ok",
            "data": {
                "items": items,
                "page": query["page"],
                "page_size": query["page_size"],
                "total": total,
            },
        }

    @blp.arguments(VolumeWriteSchema)
    @blp.response(201, envelope(AlbumVolumeSchema))
    def post(self, payload):
        """新建卷。"""
        user = require_owner()
        album = db.session.get(Album, payload["album_id"])
        if album is None:
            raise ApiError(404, "册不存在")
        name = payload["name"].strip()
        _ensure_unique_name(album.id, name)
        access_type, access_payload = validate_access(
            payload["access_type"], payload.get("access_payload")
        )
        volume = Volume(
            album_id=album.id,
            name=name,
            description=payload.get("description") or None,
            access_type=access_type,
            access_payload=access_payload,
        )
        db.session.add(volume)
        db.session.commit()
        return {"code": 0, "message": "ok", "data": _admin_payload(volume, user, 0)}


@blp.route("/<int:volume_id>")
class AdminVolumeItem(MethodView):
    @blp.response(200, envelope(AdminVolumeDetailSchema))
    def get(self, volume_id):
        """卷详情：含按排序返回的图片清单。"""
        user = require_owner()
        volume = db.session.get(Volume, volume_id)
        if volume is None:
            raise ApiError(404, "卷不存在")
        return {"code": 0, "message": "ok", "data": _detail_payload(volume, user)}

    @blp.arguments(VolumeUpdateSchema)
    @blp.response(200, envelope(AdminVolumeDetailSchema))
    def patch(self, payload, volume_id):
        """编辑卷：系统卷不允许改名，其余字段可改。"""
        user = require_owner()
        volume = db.session.get(Volume, volume_id)
        if volume is None:
            raise ApiError(404, "卷不存在")

        if "album_id" in payload:
            album = db.session.get(Album, payload["album_id"])
            if album is None:
                raise ApiError(404, "册不存在")
            if volume.is_system and album.id != volume.album_id:
                raise ApiError(403, "系统卷不允许移动到其他册")
            if album.id != volume.album_id:
                _ensure_unique_name(album.id, payload.get("name", volume.name), volume.id)
                volume.album_id = album.id
        if "name" in payload:
            name = payload["name"].strip()
            if volume.is_system and name != volume.name:
                raise ApiError(403, "系统卷不允许改名")
            _ensure_unique_name(volume.album_id, name, volume.id)
            volume.name = name
        if "description" in payload:
            volume.description = payload["description"] or None
        if "access_type" in payload or "access_payload" in payload:
            access_type, access_payload = validate_access(
                payload.get("access_type", volume.access_type),
                payload.get("access_payload", volume.access_payload),
            )
            volume.access_type = access_type
            volume.access_payload = access_payload

        db.session.commit()
        return {"code": 0, "message": "ok", "data": _detail_payload(volume, user)}

    @blp.response(200, envelope(name="OkResponse"))
    def delete(self, volume_id):
        """删除卷：仅回收不再被任何其他卷引用的图片文件。"""
        require_owner()
        volume = db.session.get(Volume, volume_id)
        if volume is None:
            raise ApiError(404, "卷不存在")
        with redis_lock(f"volume:delete:{volume_id}"):
            delete_volume(volume)
        return {"code": 0, "message": "ok", "data": {"ok": True}}


@blp.route("/<int:volume_id>/images")
class AdminVolumeImages(MethodView):
    @blp.arguments(VolumeImagesWriteSchema)
    @blp.response(200, envelope(AdminVolumeDetailSchema))
    def put(self, payload, volume_id):
        """重建卷内图片清单（排序/增删），封面只能从清单中选择。"""
        user = require_owner()
        volume = db.session.get(Volume, volume_id)
        if volume is None:
            raise ApiError(404, "卷不存在")
        apply_volume_items(volume, payload["items"], payload.get("cover_hash"))
        db.session.commit()
        return {"code": 0, "message": "ok", "data": _detail_payload(volume, user)}
