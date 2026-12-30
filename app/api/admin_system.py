from __future__ import annotations

from flask import request
from flask.views import MethodView
from flask_smorest import Blueprint

from app.schemas.common import envelope
from app.schemas.system import (
    AsyncJobListQuerySchema,
    AsyncJobListSchema,
    BackupListSchema,
    BackupRunSchema,
    ImageUrlReplaceResultSchema,
    ImageUrlReplaceSchema,
    LegacyImportResponseSchema,
)
from app.services.backup import list_backups, run_backup
from app.services.image_url_replace import replace_image_urls
from app.services.jobs import job_payload, list_jobs, run_tracked_job
from app.services.legacy_import import import_legacy_notes
from app.utils.auth import require_owner
from app.utils.errors import ApiError
from app.utils.locks import redis_lock

blp = Blueprint(
    "admin_system",
    __name__,
    url_prefix="/api/v1/admin/system",
    description="管理端系统备份与异步任务",
)


@blp.route("/backups")
class AdminBackups(MethodView):
    @blp.response(200, envelope(BackupListSchema))
    def get(self):
        """备份清单：按时间倒序返回 SQLite 备份文件与保留份数。"""
        require_owner()
        return {"code": 0, "message": "ok", "data": list_backups()}

    @blp.response(200, envelope(BackupRunSchema))
    def post(self):
        """立即执行一次数据库备份并记录异步任务。"""
        require_owner()
        outcome, job = run_backup(trigger="manual")
        return {
            "code": 0,
            "message": "ok",
            "data": {"backup": outcome["backup"], "job": job_payload(job)},
        }


@blp.route("/import/legacy-notes")
class AdminLegacyNotesImport(MethodView):
    @blp.doc(
        consumes=["multipart/form-data"],
        description=(
            "导入旧站 notes.json（multipart/form-data）："
            "file 为 JSON 文件；category_id 为可选目标分类 ID；"
            "category_name 为可选新建分类名称（默认「旧站随笔」）。"
            "正文图片会下载并上传到本地图床，正文中的图片地址同步改写。"
        ),
    )
    @blp.response(200, envelope(LegacyImportResponseSchema))
    def post(self):
        """导入旧站随笔 JSON，图片归档到本地图床。"""
        owner = require_owner()
        file = request.files.get("file")
        if file is None:
            raise ApiError(422, "请选择要导入的 JSON 文件")
        raw = file.read()
        if not raw:
            raise ApiError(422, "JSON 文件为空")
        form = request.form
        raw_category_id = (form.get("category_id") or "").strip()
        category_id: int | None = None
        if raw_category_id:
            try:
                category_id = int(raw_category_id)
            except ValueError as exc:
                raise ApiError(422, "目标分类参数不正确") from exc
        category_name = (form.get("category_name") or "").strip() or None
        with redis_lock("legacy:notes_import", timeout=600, blocking_timeout=10):
            job, result = run_tracked_job(
                "legacy.notes_import",
                lambda: import_legacy_notes(
                    raw, owner, category_id=category_id, category_name=category_name
                ),
                params={
                    "filename": file.filename,
                    "category_id": category_id,
                    "category_name": category_name,
                },
            )
        return {
            "code": 0,
            "message": "ok",
            "data": {"result": result, "job": job_payload(job)},
        }


@blp.route("/image-url-replace")
class AdminImageUrlReplace(MethodView):
    @blp.arguments(ImageUrlReplaceSchema)
    @blp.response(200, envelope(ImageUrlReplaceResultSchema))
    def post(self, payload):
        """批量替换随笔和游戏评测正文中的旧图床图片地址（dry_run 仅预览）。"""
        require_owner()
        result = replace_image_urls(
            payload["old_base"], dry_run=bool(payload.get("dry_run", True))
        )
        return {"code": 0, "message": "ok", "data": result}


@blp.route("/jobs")
class AdminAsyncJobs(MethodView):
    @blp.arguments(AsyncJobListQuerySchema, location="query")
    @blp.response(200, envelope(AsyncJobListSchema))
    def get(self, query):
        """异步任务记录：按类型、状态筛选并分页。"""
        require_owner()
        data = list_jobs(
            job_type=query.get("job_type") or None,
            status=query.get("status") or None,
            page=query["page"],
            page_size=query["page_size"],
        )
        return {"code": 0, "message": "ok", "data": data}
