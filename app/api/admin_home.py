from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint

from app.extensions import db
from app.models.home import HomeTheme, StaticHomeBackground
from app.schemas.common import envelope, envelope_list
from app.schemas.home import (
    AdminHomeThemeSchema,
    HomeModeSchema,
    HomeThemeUpdateSchema,
    HomeThemeWriteSchema,
    StaticBackgroundSchema,
    StaticBackgroundWriteSchema,
)
from app.services.home import (
    background_payload,
    create_background,
    create_theme,
    delete_background,
    delete_theme,
    ordered_backgrounds,
    ordered_themes,
    set_default_theme,
    set_home_mode,
    theme_payload,
    update_theme,
)
from app.utils.auth import require_owner
from app.utils.errors import ApiError

blp = Blueprint(
    "admin_home",
    __name__,
    url_prefix="/api/v1/admin",
    description="管理端首页设置",
)


def _get_theme(theme_id: int) -> HomeTheme:
    theme = db.session.get(HomeTheme, theme_id)
    if theme is None:
        raise ApiError(404, "首页主题不存在")
    return theme


def _get_background(background_id: int) -> StaticHomeBackground:
    row = db.session.get(StaticHomeBackground, background_id)
    if row is None:
        raise ApiError(404, "首页背景不存在")
    return row


@blp.route("/home/backgrounds")
class AdminBackgroundList(MethodView):
    @blp.response(200, envelope_list(StaticBackgroundSchema))
    def get(self):
        """静态首页背景清单。"""
        require_owner()
        return {
            "code": 0,
            "message": "ok",
            "data": [background_payload(row) for row in ordered_backgrounds()],
        }

    @blp.arguments(StaticBackgroundWriteSchema)
    @blp.response(201, envelope(StaticBackgroundSchema))
    def post(self, payload):
        """新增静态首页背景：自动归档到「首页配置卷」。"""
        require_owner()
        row = create_background(payload)
        return {"code": 0, "message": "ok", "data": background_payload(row)}


@blp.route("/home/backgrounds/<int:background_id>")
class AdminBackgroundItem(MethodView):
    @blp.response(200, envelope(name="OkResponse"))
    def delete(self, background_id):
        """删除背景配置：保留首页配置卷中的图片文件。"""
        require_owner()
        delete_background(_get_background(background_id))
        return {"code": 0, "message": "ok", "data": {"ok": True}}


@blp.route("/home/themes")
class AdminThemeList(MethodView):
    @blp.response(200, envelope_list(AdminHomeThemeSchema))
    def get(self):
        """图片首页主题清单（含交互点配置）。"""
        require_owner()
        return {
            "code": 0,
            "message": "ok",
            "data": [theme_payload(row, admin=True) for row in ordered_themes()],
        }

    @blp.arguments(HomeThemeWriteSchema)
    @blp.response(201, envelope(AdminHomeThemeSchema))
    def post(self, payload):
        """新增图片首页主题；首个主题自动设为默认。"""
        require_owner()
        theme = create_theme(payload)
        return {"code": 0, "message": "ok", "data": theme_payload(theme, admin=True)}


@blp.route("/home/themes/<int:theme_id>")
class AdminThemeItem(MethodView):
    @blp.arguments(HomeThemeUpdateSchema)
    @blp.response(200, envelope(AdminHomeThemeSchema))
    def patch(self, payload, theme_id):
        """编辑主题名称、底板、交互点与默认状态。"""
        require_owner()
        theme = update_theme(_get_theme(theme_id), payload)
        return {"code": 0, "message": "ok", "data": theme_payload(theme, admin=True)}

    @blp.response(200, envelope(name="OkResponse"))
    def delete(self, theme_id):
        """删除主题配置：保留首页配置卷中的图片文件。"""
        require_owner()
        delete_theme(_get_theme(theme_id))
        return {"code": 0, "message": "ok", "data": {"ok": True}}


@blp.route("/home/themes/<int:theme_id>/default")
class AdminThemeDefault(MethodView):
    @blp.response(200, envelope(AdminHomeThemeSchema))
    def post(self, theme_id):
        """设为默认主题。"""
        require_owner()
        theme = set_default_theme(_get_theme(theme_id))
        return {"code": 0, "message": "ok", "data": theme_payload(theme, admin=True)}


@blp.route("/home/mode")
class AdminHomeMode(MethodView):
    @blp.arguments(HomeModeSchema)
    @blp.response(200, envelope(HomeModeSchema))
    def patch(self, payload):
        """切换首页模式：static（静态首页）/ image（图片首页）。"""
        require_owner()
        mode = set_home_mode(payload["mode"])
        return {"code": 0, "message": "ok", "data": {"mode": mode}}
