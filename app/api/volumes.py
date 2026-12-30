from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models.album import Album, Volume
from app.schemas.album import (
    LatestVolumeSchema,
    VolumeDetailSchema,
    VolumeListQuerySchema,
    VolumeListSchema,
)
from app.schemas.common import envelope
from app.services.album import (
    image_counts,
    volume_detail_payload,
    volume_payload,
    volume_payloads,
)
from app.utils.auth import viewer
from app.utils.errors import ApiError

blp = Blueprint("volumes", __name__, url_prefix="/api/v1/volumes", description="相册卷")


def _is_owner(user) -> bool:
    return user is not None and user.role == "owner"


@blp.route("")
class VolumeList(MethodView):
    @blp.arguments(VolumeListQuerySchema, location="query")
    @blp.response(200, envelope(VolumeListSchema))
    def get(self, query):
        """卷清单：支持按册筛选，隐藏卷对非主人不可见。"""
        user = viewer()
        stmt = Volume.query.options(joinedload(Volume.album))
        if query["album_id"]:
            stmt = stmt.filter(Volume.album_id == query["album_id"])
        if not _is_owner(user):
            stmt = stmt.filter(Volume.access_type != "hidden")
        stmt = stmt.order_by(Volume.id.asc())
        total = stmt.count()
        rows = (
            stmt.offset((query["page"] - 1) * query["page_size"])
            .limit(query["page_size"])
            .all()
        )
        counts = image_counts([row.id for row in rows])
        return {
            "code": 0,
            "message": "ok",
            "data": {
                "items": volume_payloads(rows, user, counts),
                "page": query["page"],
                "page_size": query["page_size"],
                "total": total,
            },
        }


@blp.route("/latest")
class LatestVolume(MethodView):
    @blp.response(200, envelope(LatestVolumeSchema))
    def get(self):
        """最新非系统相册卷，供全局导航和加载器使用。"""
        user = viewer()
        stmt = (
            Volume.query.options(joinedload(Volume.album))
            .join(Album, Album.id == Volume.album_id)
            .filter(Album.is_system.is_(False))
        )
        if not _is_owner(user):
            stmt = stmt.filter(Volume.access_type != "hidden")
        volume = stmt.order_by(Volume.id.desc()).first()
        if volume is None:
            return {"code": 0, "message": "ok", "data": {"volume": None}}
        return {
            "code": 0,
            "message": "ok",
            "data": {"volume": volume_payload(volume, user)},
        }


@blp.route("/<int:volume_id>")
class VolumeDetail(MethodView):
    @blp.response(200, envelope(VolumeDetailSchema))
    def get(self, volume_id):
        """卷详情：访问量自增；无权限时返回空图片清单与 access 说明。"""
        volume = db.session.get(Volume, volume_id)
        if volume is None:
            raise ApiError(404, "卷不存在")

        user = viewer()
        if volume.access_type == "hidden" and not _is_owner(user):
            raise ApiError(404, "卷不存在")

        volume.views += 1
        db.session.commit()
        return {"code": 0, "message": "ok", "data": volume_detail_payload(volume, user)}
