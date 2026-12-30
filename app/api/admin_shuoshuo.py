from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint

from app.extensions import db
from app.models.shuoshuo import Shuoshuo
from app.schemas.common import envelope
from app.schemas.shuoshuo import (
    ShuoshuoItemSchema,
    ShuoshuoListQuerySchema,
    ShuoshuoListSchema,
    ShuoshuoWriteSchema,
)
from app.services.shuoshuo import (
    create_shuoshuo,
    delete_shuoshuo,
    list_shuoshuos,
    shuoshuo_payload,
    update_shuoshuo,
)
from app.utils.auth import require_owner
from app.utils.errors import ApiError

blp = Blueprint(
    "admin_shuoshuo",
    __name__,
    url_prefix="/api/v1/admin/shuoshuos",
    description="管理端说说",
)


@blp.route("")
class AdminShuoshuoList(MethodView):
    @blp.arguments(ShuoshuoListQuerySchema, location="query")
    @blp.response(200, envelope(ShuoshuoListSchema))
    def get(self, query):
        """说说清单（时间倒序）。"""
        require_owner()
        return {
            "code": 0,
            "message": "ok",
            "data": list_shuoshuos(query["page"], query["page_size"]),
        }

    @blp.arguments(ShuoshuoWriteSchema)
    @blp.response(201, envelope(ShuoshuoItemSchema))
    def post(self, payload):
        """新增说说（纯文本，不超过 500 字）。"""
        require_owner()
        row = create_shuoshuo(payload)
        return {"code": 0, "message": "ok", "data": shuoshuo_payload(row)}


@blp.route("/<int:shuoshuo_id>")
class AdminShuoshuoItem(MethodView):
    @blp.arguments(ShuoshuoWriteSchema)
    @blp.response(200, envelope(ShuoshuoItemSchema))
    def patch(self, payload, shuoshuo_id):
        require_owner()
        row = db.session.get(Shuoshuo, shuoshuo_id)
        if row is None:
            raise ApiError(404, "说说不存在")
        row = update_shuoshuo(row, payload)
        return {"code": 0, "message": "ok", "data": shuoshuo_payload(row)}

    @blp.response(200, envelope(name="OkResponse"))
    def delete(self, shuoshuo_id):
        require_owner()
        row = db.session.get(Shuoshuo, shuoshuo_id)
        if row is None:
            raise ApiError(404, "说说不存在")
        delete_shuoshuo(row)
        return {"code": 0, "message": "ok", "data": {"ok": True}}
