from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint

from app.schemas.common import envelope
from app.schemas.home import (
    HomeThemeListSchema,
    HomeThemeSchema,
    PublicHomeSchema,
)
from app.services.home import public_home, public_theme_detail, public_theme_list
from app.utils.auth import viewer

blp = Blueprint("home", __name__, url_prefix="/api/v1/home", description="首页")


@blp.route("")
class HomeView(MethodView):
    @blp.response(200, envelope(PublicHomeSchema))
    def get(self):
        """静态首页聚合：背景、寄语、随笔/相册/游戏/友链推荐与主题清单。"""
        return {"code": 0, "message": "ok", "data": public_home(viewer())}


@blp.route("/themes")
class HomeThemeList(MethodView):
    @blp.response(200, envelope(HomeThemeListSchema))
    def get(self):
        """图片首页主题清单。"""
        return {"code": 0, "message": "ok", "data": public_theme_list()}


@blp.route("/themes/<int:theme_id>")
class HomeThemeDetail(MethodView):
    @blp.response(200, envelope(HomeThemeSchema))
    def get(self, theme_id):
        """图片首页主题详情：底板与交互点（坐标百分比）。"""
        return {"code": 0, "message": "ok", "data": public_theme_detail(theme_id)}
