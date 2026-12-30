from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint

from app.schemas.common import envelope
from app.schemas.shuoshuo import ShuoshuoListQuerySchema, ShuoshuoListSchema
from app.services.shuoshuo import list_shuoshuos

blp = Blueprint("shuoshuo", __name__, url_prefix="/api/v1/shuoshuos", description="说说")


@blp.route("")
class ShuoshuoList(MethodView):
    @blp.arguments(ShuoshuoListQuerySchema, location="query")
    @blp.response(200, envelope(ShuoshuoListSchema))
    def get(self, query):
        """按创建时间倒序分页获取说说，默认每页 10 条。"""
        return {
            "code": 0,
            "message": "ok",
            "data": list_shuoshuos(query["page"], query["page_size"]),
        }
