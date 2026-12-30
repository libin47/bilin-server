from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint

from app.schemas.auth import OkResultSchema, PasswordChangeSchema
from app.schemas.common import envelope
from app.schemas.settings import (
    AdminCommentSettingsSchema,
    AdminGameSettingsSchema,
    AdminImageSettingsSchema,
    AdminMailSettingsSchema,
    AdminMapSettingsSchema,
    AdminSeoSettingsSchema,
    AdminSettingsSchema,
    AdminSiteSettingsSchema,
    CommentSettingsUpdateSchema,
    GameSettingsUpdateSchema,
    ImageSettingsUpdateSchema,
    MailSettingsUpdateSchema,
    MailTestRequestSchema,
    MailTestResultSchema,
    MapSettingsUpdateSchema,
    MapTestRequestSchema,
    MapTestResultSchema,
    OwnerMottosUpdateSchema,
    OwnerSettingsSchema,
    OwnerSocialsUpdateSchema,
    OwnerUpdateSchema,
    SeoSettingsUpdateSchema,
    SiteSettingsUpdateSchema,
)
from app.services.mail import mail_config_error, send_test_email
from app.services.settings import (
    admin_settings_payload,
    change_owner_password,
    update_owner,
    update_owner_mottos,
    update_owner_socials,
    update_settings_group,
)
from app.utils.auth import require_owner
from app.utils.errors import ApiError

blp = Blueprint(
    "admin_settings",
    __name__,
    url_prefix="/api/v1/admin",
    description="管理端配置中心",
)


@blp.route("/settings")
class AdminSettings(MethodView):
    @blp.response(200, envelope(AdminSettingsSchema))
    def get(self):
        """读取全部配置分组；邮箱密码与地图 Key 仅返回是否已设置。"""
        require_owner()
        return {"code": 0, "message": "ok", "data": admin_settings_payload()}


@blp.route("/settings/site")
class AdminSiteSettings(MethodView):
    @blp.arguments(SiteSettingsUpdateSchema)
    @blp.response(200, envelope(AdminSiteSettingsSchema))
    def put(self, payload):
        """更新站点品牌、Logo、登录背景与备案信息。"""
        require_owner()
        data = update_settings_group("site", payload)
        return {"code": 0, "message": "ok", "data": data}


@blp.route("/settings/seo")
class AdminSeoSettings(MethodView):
    @blp.arguments(SeoSettingsUpdateSchema)
    @blp.response(200, envelope(AdminSeoSettingsSchema))
    def put(self, payload):
        """更新全站 SEO 关键词与默认描述。"""
        require_owner()
        data = update_settings_group("seo", payload)
        return {"code": 0, "message": "ok", "data": data}


@blp.route("/settings/comment")
class AdminCommentSettings(MethodView):
    @blp.arguments(CommentSettingsUpdateSchema)
    @blp.response(200, envelope(AdminCommentSettingsSchema))
    def put(self, payload):
        """更新评论开关、屏蔽词与归属地公开开关。"""
        require_owner()
        data = update_settings_group("comment", payload)
        return {"code": 0, "message": "ok", "data": data}


@blp.route("/settings/mail")
class AdminMailSettings(MethodView):
    @blp.arguments(MailSettingsUpdateSchema)
    @blp.response(200, envelope(AdminMailSettingsSchema))
    def put(self, payload):
        """更新 SMTP 配置；密码只写不读，留空表示保持原值。"""
        require_owner()
        data = update_settings_group("mail", payload)
        return {"code": 0, "message": "ok", "data": data}


@blp.route("/settings/mail/test")
class AdminMailTest(MethodView):
    @blp.arguments(MailTestRequestSchema)
    @blp.response(200, envelope(MailTestResultSchema))
    def post(self, payload):
        """使用当前 SMTP 配置同步发送一封测试邮件。"""
        owner = require_owner()
        problem = mail_config_error()
        if problem:
            raise ApiError(422, problem)
        to_addr = (payload.get("to") or owner.email).strip().lower()
        ok, error = send_test_email(to_addr)
        if not ok:
            raise ApiError(502, f"测试邮件发送失败：{error or '未知错误'}")
        return {"code": 0, "message": "ok", "data": {"sent": True, "to": to_addr}}


@blp.route("/settings/image")
class AdminImageSettings(MethodView):
    @blp.arguments(ImageSettingsUpdateSchema)
    @blp.response(200, envelope(AdminImageSettingsSchema))
    def put(self, payload):
        """更新并规范化图床基础 URL。"""
        require_owner()
        data = update_settings_group("image", payload)
        return {"code": 0, "message": "ok", "data": data}


@blp.route("/settings/map")
class AdminMapSettings(MethodView):
    @blp.arguments(MapSettingsUpdateSchema)
    @blp.response(200, envelope(AdminMapSettingsSchema))
    def put(self, payload):
        """更新地图提供商与 API Key；Key 只写不读。"""
        require_owner()
        data = update_settings_group("map", payload)
        return {"code": 0, "message": "ok", "data": data}


@blp.route("/settings/map/test")
class AdminMapTest(MethodView):
    @blp.arguments(MapTestRequestSchema)
    @blp.response(200, envelope(MapTestResultSchema))
    def post(self, payload):
        """使用已保存的地图提供商与 Key 发起一次地点搜索测试。"""
        require_owner()
        from app.services.geo import test_map_connectivity

        keyword = payload.get("keyword") or "北京"
        data = test_map_connectivity(keyword)
        return {"code": 0, "message": "ok", "data": data}


@blp.route("/settings/game")
class AdminGameSettings(MethodView):
    @blp.arguments(GameSettingsUpdateSchema)
    @blp.response(200, envelope(AdminGameSettingsSchema))
    def put(self, payload):
        """更新游戏模块配置（SteamGridDB API Key 只写不读）。"""
        require_owner()
        data = update_settings_group("game", payload)
        return {"code": 0, "message": "ok", "data": data}


@blp.route("/owner")
class AdminOwner(MethodView):
    @blp.arguments(OwnerUpdateSchema)
    @blp.response(200, envelope(OwnerSettingsSchema))
    def patch(self, payload):
        """更新主人基础资料与头像。"""
        require_owner()
        data = update_owner(payload)
        return {"code": 0, "message": "ok", "data": data}


@blp.route("/owner/socials")
class AdminOwnerSocials(MethodView):
    @blp.arguments(OwnerSocialsUpdateSchema)
    @blp.response(200, envelope(OwnerSettingsSchema))
    def put(self, payload):
        """整体替换主人社交账号并保持提交顺序。"""
        require_owner()
        data = update_owner_socials(payload["socials"])
        return {"code": 0, "message": "ok", "data": data}


@blp.route("/owner/mottos")
class AdminOwnerMottos(MethodView):
    @blp.arguments(OwnerMottosUpdateSchema)
    @blp.response(200, envelope(OwnerSettingsSchema))
    def put(self, payload):
        """整体替换主人寄语并保持提交顺序。"""
        require_owner()
        data = update_owner_mottos(payload["mottos"])
        return {"code": 0, "message": "ok", "data": data}


@blp.route("/owner/password")
class AdminOwnerPassword(MethodView):
    @blp.arguments(PasswordChangeSchema)
    @blp.response(200, envelope(OkResultSchema))
    def post(self, payload):
        """使用旧密码修改主人密码；不重置后台会话。"""
        require_owner()
        change_owner_password(payload["old_password"], payload["new_password"])
        return {"code": 0, "message": "ok", "data": {"ok": True}}
