from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint
from sqlalchemy import func
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models.album import Album, Volume
from app.schemas.album import AlbumPageSchema, AlbumSchema
from app.schemas.common import envelope, envelope_list
from app.services.album import (
    album_image_counts,
    album_payload,
    album_payloads,
    image_counts,
    volume_payloads,
)
from app.utils.auth import viewer
from app.utils.errors import ApiError

blp = Blueprint("albums", __name__, url_prefix="/api/v1/albums", description="相册")


def _is_owner(user) -> bool:
    return user is not None and user.role == "owner"


@blp.route("")
class AlbumList(MethodView):
    @blp.response(200, envelope_list(AlbumSchema))
    def get(self):
        """相册总览：每个册的名称、封面与卷数量。"""
        user = viewer()
        stmt = db.session.query(Volume.album_id, func.count(Volume.id))
        if not _is_owner(user):
            stmt = stmt.filter(Volume.access_type != "hidden")
        counts = dict(stmt.group_by(Volume.album_id).all())
        rows = Album.query.order_by(Album.is_system.asc(), Album.id.asc()).all()
        image_counts_by_album = album_image_counts(
            [row.id for row in rows], exclude_hidden=not _is_owner(user)
        )
        return {
            "code": 0,
            "message": "ok",
            "data": album_payloads(rows, counts, image_counts_by_album),
        }


@blp.route("/<int:album_id>")
class AlbumDetail(MethodView):
    @blp.response(200, envelope(AlbumPageSchema))
    def get(self, album_id):
        """册首页：册信息 + 目录（卷清单，隐藏卷对非主人不展示）。"""
        album = db.session.get(Album, album_id)
        if album is None:
            raise ApiError(404, "册不存在")
        user = viewer()
        stmt = Volume.query.options(joinedload(Volume.album)).filter_by(
            album_id=album.id
        )
        if not _is_owner(user):
            stmt = stmt.filter(Volume.access_type != "hidden")
        volumes = stmt.order_by(Volume.id.asc()).all()
        counts = image_counts([item.id for item in volumes])
        return {
            "code": 0,
            "message": "ok",
            "data": {
                "album": album_payload(album, len(volumes), sum(counts.values())),
                "volumes": volume_payloads(volumes, user, counts),
            },
        }
