from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint

from app.extensions import db
from app.models.image import Image
from app.schemas.admin_image import (
    AdminImageListQuerySchema,
    AdminImageListSchema,
    ImageCountsSchema,
    ImageFilterOptionsSchema,
    MarkImagesSchema,
    MarkResultSchema,
    OrphanImageListSchema,
    ScanReportSchema,
)
from app.schemas.common import envelope
from app.services.gallery import (
    REF_LABELS,
    admin_image_payload,
    delete_image,
    delete_orphan,
    disk_images,
    filter_admin_images,
    image_filter_options,
    import_orphan,
    mark_ignored,
    orphan_payload,
    paginate,
    refs_for,
    scan_images,
    unmark_ignored,
    unreferenced_image_query,
    volumes_for,
)
from app.services.images import base_url
from app.services.jobs import run_tracked_job
from app.utils.auth import require_owner
from app.utils.errors import ApiError
from app.utils.locks import redis_lock

blp = Blueprint(
    "admin_images", __name__, url_prefix="/api/v1/admin/images", description="管理端图床"
)


def _list_payload(rows, page: int, page_size: int, total: int) -> dict:
    image_ids = [row.id for row in rows]
    volume_map = volumes_for(image_ids)
    ref_map = refs_for(image_ids)
    host = base_url().rstrip("/")
    items = [
        admin_image_payload(
            row,
            volume_map.get(row.id, []),
            ref_map.get(row.id, []),
            host=host,
        )
        for row in rows
    ]
    return {"items": items, "page": page, "page_size": page_size, "total": total}


@blp.route("")
class AdminImageList(MethodView):
    @blp.arguments(AdminImageListQuerySchema, location="query")
    @blp.response(200, envelope(AdminImageListSchema))
    def get(self, query):
        """图床三类清单：全部 / 未处理（已落库但无卷引用）/ 未落库（磁盘孤儿）。"""
        require_owner()
        tab = query["tab"]
        page = query["page"]
        page_size = query["page_size"]
        keyword = (query.get("q") or "").strip().lower()
        volume_id = query.get("volume_id")
        ref_type = (query.get("ref_type") or "").strip() or None
        ref_q = (query.get("ref_q") or "").strip() or None
        if ref_type and ref_type not in REF_LABELS:
            raise ApiError(422, "引用类型不正确")
        if tab != "all" and (volume_id is not None or ref_type or ref_q):
            raise ApiError(422, "仅所有图片支持按卷或引用筛选")

        if tab == "orphan":
            db_hashes = {row.hash for row in db.session.query(Image.hash).all()}
            disk = disk_images()
            hashes = sorted(set(disk) - db_hashes)
            if keyword:
                hashes = [item for item in hashes if keyword in item]
            page_hashes, total = paginate(hashes, page, page_size)
            items = [orphan_payload(disk[item]) for item in page_hashes]
            return {
                "code": 0,
                "message": "ok",
                "data": {
                    "items": items,
                    "page": page,
                    "page_size": page_size,
                    "total": total,
                },
            }

        stmt = Image.query if tab == "all" else unreferenced_image_query()
        if keyword:
            stmt = stmt.filter(db.func.lower(Image.hash).like(f"%{keyword}%"))
        if tab == "all":
            stmt = filter_admin_images(
                stmt,
                volume_id=volume_id,
                ref_type=ref_type,
                ref_q=ref_q,
            )
        stmt = stmt.order_by(Image.created_at.desc(), Image.id.desc())
        total = stmt.count()
        rows = stmt.offset((page - 1) * page_size).limit(page_size).all()
        return {
            "code": 0,
            "message": "ok",
            "data": _list_payload(rows, page, page_size, total),
        }


@blp.route("/filters")
class AdminImageFilters(MethodView):
    @blp.response(200, envelope(ImageFilterOptionsSchema))
    def get(self):
        """图床筛选选项：卷列表与引用类型。"""
        require_owner()
        return {"code": 0, "message": "ok", "data": image_filter_options()}


@blp.route("/counts")
class AdminImageCounts(MethodView):
    @blp.response(200, envelope(ImageCountsSchema))
    def get(self):
        """三类清单数量：全部 / 未处理 / 未落库。"""
        require_owner()
        db_hashes = {row.hash for row in db.session.query(Image.hash).all()}
        return {
            "code": 0,
            "message": "ok",
            "data": {
                "all": Image.query.count(),
                "unref": unreferenced_image_query().count(),
                "orphan": len(set(disk_images()) - db_hashes),
            },
        }


@blp.route("/mark")
class AdminImageMark(MethodView):
    @blp.arguments(MarkImagesSchema)
    @blp.response(200, envelope(MarkResultSchema))
    def post(self, payload):
        """标记不处理：state=ignored 并归档进「图床其他卷」；未落库 hash 会先落库。"""
        require_owner()
        image_ids = payload.get("image_ids") or []
        hashes = payload.get("hashes") or []
        if not image_ids and not hashes:
            raise ApiError(422, "请提供 image_ids 或 hashes")

        with redis_lock("image:mark"):
            images = []
            for image_id in image_ids:
                image = db.session.get(Image, image_id)
                if image is None:
                    raise ApiError(404, f"图片不存在：{image_id}")
                images.append(image)
            for digest in hashes:
                images.append(import_orphan(digest))
            updated = mark_ignored(images)
        return {"code": 0, "message": "ok", "data": {"updated": updated}}


@blp.route("/<int:image_id>/keep")
class AdminImageKeep(MethodView):
    @blp.response(200, envelope(MarkResultSchema))
    def post(self, image_id):
        """标记单张图片为不处理。"""
        require_owner()
        image = db.session.get(Image, image_id)
        if image is None:
            raise ApiError(404, "图片不存在")
        with redis_lock("image:mark"):
            updated = mark_ignored([image])
        return {"code": 0, "message": "ok", "data": {"updated": updated}}

    @blp.response(200, envelope(MarkResultSchema))
    def delete(self, image_id):
        """取消不处理：恢复 active 并移出图床其他卷。"""
        require_owner()
        image = db.session.get(Image, image_id)
        if image is None:
            raise ApiError(404, "图片不存在")
        with redis_lock("image:mark"):
            updated = unmark_ignored(image)
        return {"code": 0, "message": "ok", "data": {"updated": updated}}


@blp.route("/<int:image_id>")
class AdminImageDelete(MethodView):
    @blp.response(200, envelope(name="OkResponse"))
    def delete(self, image_id):
        """删除图片：仅当不在任何卷中，同时删除原图与缩略图文件。"""
        require_owner()
        image = db.session.get(Image, image_id)
        if image is None:
            raise ApiError(404, "图片不存在")
        with redis_lock("image:delete"):
            delete_image(image)
        return {"code": 0, "message": "ok", "data": {"ok": True}}


@blp.route("/orphan/<string:digest>")
class AdminOrphanDelete(MethodView):
    @blp.response(200, envelope(name="OkResponse"))
    def delete(self, digest):
        """删除磁盘上未落库的图片文件。"""
        require_owner()
        with redis_lock("image:delete"):
            delete_orphan(digest)
        return {"code": 0, "message": "ok", "data": {"ok": True}}


@blp.route("/scan")
class AdminImageScan(MethodView):
    @blp.response(200, envelope(ScanReportSchema))
    def post(self):
        """双向扫描：DB→磁盘（文件缺失）与磁盘→DB（孤儿文件）。"""
        require_owner()
        with redis_lock("image:scan", timeout=120):
            finished, report = run_tracked_job(
                "images.scan", scan_images, params={"trigger": "manual"}
            )
        payload = dict(report)
        payload["job_id"] = finished.id if finished else None
        payload["job_status"] = finished.status if finished else None
        return {"code": 0, "message": "ok", "data": payload}
