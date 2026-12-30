from __future__ import annotations

from flask import request
from flask.views import MethodView
from flask_smorest import Blueprint

from app.schemas.common import envelope
from app.schemas.image import ImageInfoSchema
from app.services.images import serialize_image, upload_bytes
from app.utils.auth import current_user
from app.utils.errors import ApiError
from app.utils.locks import redis_lock

blp = Blueprint("images", __name__, url_prefix="/api/v1/images", description="图床")

UPLOAD_PURPOSES = {
    "avatar",
    "content",
    "cover",
    "home",
    "game",
    "page",
    "friend",
    "system",
}


def _resolve_uploader(purpose: str):
    if purpose not in UPLOAD_PURPOSES:
        raise ApiError(422, f"未知的上传用途：{purpose}")

    owner = current_user(admin=True)
    if owner is not None and owner.role == "owner":
        return owner

    user = current_user()
    if user is None:
        raise ApiError(401, "请先登录后再上传图片")
    if user.status != "approved":
        raise ApiError(403, "账号未通过审核，暂不能上传图片")
    if purpose != "avatar":
        raise ApiError(403, "当前账号仅可上传头像")
    return user


@blp.route("/upload")
class ImageUpload(MethodView):
    @blp.doc(
        description="multipart/form-data 上传图片，字段：file（必填）、purpose（默认 content）。"
        "相同内容重复上传返回同一 hash 与地址。"
    )
    @blp.response(200, envelope(ImageInfoSchema))
    def post(self):
        purpose = request.form.get("purpose", "content")
        uploader = _resolve_uploader(purpose)
        file = request.files.get("file")
        if file is None:
            raise ApiError(422, "缺少 file 字段")
        with redis_lock("image:upload", timeout=120, blocking_timeout=10):
            image = upload_bytes(file.read(), uploader=uploader)
        return {"code": 0, "message": "ok", "data": serialize_image(image)}
