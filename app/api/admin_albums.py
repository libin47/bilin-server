from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint
from sqlalchemy import func

from app.extensions import db
from app.models.album import Album, Volume, VolumeImage
from app.models.image import ImageRef
from app.schemas.album import AlbumSchema, AlbumUpdateSchema, AlbumWriteSchema
from app.schemas.common import envelope, envelope_list
from app.services.album import album_payload, ensure_image_exists, set_cover
from app.utils.auth import require_owner
from app.utils.errors import ApiError

blp = Blueprint(
    "admin_albums", __name__, url_prefix="/api/v1/admin/albums", description="管理端相册"
)


def _counts() -> dict[int, int]:
    rows = (
        db.session.query(Volume.album_id, func.count(Volume.id))
        .group_by(Volume.album_id)
        .all()
    )
    return {album_id: count for album_id, count in rows}


def _image_counts() -> dict[int, int]:
    rows = (
        db.session.query(Volume.album_id, func.count(VolumeImage.id))
        .join(VolumeImage, VolumeImage.volume_id == Volume.id)
        .filter(VolumeImage.image_id.isnot(None))
        .group_by(Volume.album_id)
        .all()
    )
    return {album_id: count for album_id, count in rows}


def _album_image_count(album_id: int) -> int:
    return (
        db.session.query(func.count(VolumeImage.id))
        .join(Volume, Volume.id == VolumeImage.volume_id)
        .filter(
            Volume.album_id == album_id,
            VolumeImage.image_id.isnot(None),
        )
        .scalar()
        or 0
    )


@blp.route("")
class AdminAlbumList(MethodView):
    @blp.response(200, envelope_list(AlbumSchema))
    def get(self):
        """册清单：含卷数量。"""
        require_owner()
        counts = _counts()
        image_counts = _image_counts()
        rows = Album.query.order_by(Album.is_system.asc(), Album.id.asc()).all()
        return {
            "code": 0,
            "message": "ok",
            "data": [
                album_payload(
                    row,
                    counts.get(row.id, 0),
                    image_counts.get(row.id, 0),
                )
                for row in rows
            ],
        }

    @blp.arguments(AlbumWriteSchema)
    @blp.response(201, envelope(AlbumSchema))
    def post(self, payload):
        """新建册。"""
        require_owner()
        name = payload["name"].strip()
        if Album.query.filter_by(name=name).first() is not None:
            raise ApiError(409, "册名称已存在")
        cover = ensure_image_exists(payload.get("cover_hash"))
        album = Album(name=name, description=payload.get("description") or None)
        db.session.add(album)
        db.session.flush()
        set_cover(album, "album", cover)
        db.session.commit()
        return {"code": 0, "message": "ok", "data": album_payload(album, 0, 0)}


@blp.route("/<int:album_id>")
class AdminAlbumItem(MethodView):
    @blp.response(200, envelope(AlbumSchema))
    def get(self, album_id):
        require_owner()
        album = db.session.get(Album, album_id)
        if album is None:
            raise ApiError(404, "册不存在")
        count = Volume.query.filter_by(album_id=album.id).count()
        return {
            "code": 0,
            "message": "ok",
            "data": album_payload(album, count, _album_image_count(album.id)),
        }

    @blp.arguments(AlbumUpdateSchema)
    @blp.response(200, envelope(AlbumSchema))
    def patch(self, payload, album_id):
        """编辑册：系统相册不允许改名。"""
        require_owner()
        album = db.session.get(Album, album_id)
        if album is None:
            raise ApiError(404, "册不存在")

        if "name" in payload:
            name = payload["name"].strip()
            if album.is_system and name != album.name:
                raise ApiError(403, "系统相册不允许改名")
            duplicate = Album.query.filter(
                Album.name == name, Album.id != album.id
            ).first()
            if duplicate is not None:
                raise ApiError(409, "册名称已存在")
            album.name = name
        if "description" in payload:
            album.description = payload["description"] or None
        if "cover_hash" in payload:
            cover = ensure_image_exists(payload.get("cover_hash"))
            set_cover(album, "album", cover)

        db.session.commit()
        count = Volume.query.filter_by(album_id=album.id).count()
        return {
            "code": 0,
            "message": "ok",
            "data": album_payload(album, count, _album_image_count(album.id)),
        }

    @blp.response(200, envelope(name="OkResponse"))
    def delete(self, album_id):
        """删除册：系统相册或仍有卷时禁止删除。"""
        require_owner()
        album = db.session.get(Album, album_id)
        if album is None:
            raise ApiError(404, "册不存在")
        if album.is_system:
            raise ApiError(403, "系统相册不允许删除")
        if Volume.query.filter_by(album_id=album.id).count() > 0:
            raise ApiError(409, "册内仍有卷，无法删除")
        ImageRef.query.filter_by(ref_type="album", ref_id=album.id).delete(
            synchronize_session=False
        )
        db.session.delete(album)
        db.session.commit()
        return {"code": 0, "message": "ok", "data": {"ok": True}}
