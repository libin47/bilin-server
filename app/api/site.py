from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint

from app.schemas.common import envelope
from app.schemas.site import SiteConfigSchema
from app.services.settings import public_site_config

blp = Blueprint("site", __name__, url_prefix="/api/v1", description="站点公共信息")


@blp.route("/site/config")
class SiteConfig(MethodView):
    @blp.response(200, envelope(SiteConfigSchema))
    def get(self):
        """获取站点标题、主人信息、首页模式等公共配置。"""
        return {"code": 0, "message": "ok", "data": public_site_config()}
