from __future__ import annotations

from marshmallow import Schema, fields, validate

from app.schemas.auth import SocialSchema
from app.services.settings import (
    MAX_MOTTOS,
    MAX_MOTTO_LENGTH,
    MAX_SOCIALS,
    SOCIAL_PLATFORMS,
)


class OwnerSettingsSchema(Schema):
    id = fields.Integer()
    username = fields.String(allow_none=True)
    nickname = fields.String()
    email = fields.String()
    avatar_hash = fields.String(allow_none=True)
    avatar_url = fields.String(allow_none=True)
    bio = fields.String(allow_none=True)
    homepage = fields.String(allow_none=True)
    socials = fields.List(fields.Nested(SocialSchema))
    mottos = fields.List(fields.String())


class AdminSiteSettingsSchema(Schema):
    front_title = fields.String()
    admin_title = fields.String()
    logo_hash = fields.String(allow_none=True)
    logo_url = fields.String(allow_none=True)
    icon_hash = fields.String(allow_none=True)
    icon_url = fields.String(allow_none=True)
    login_bg_owner_hash = fields.String(allow_none=True)
    login_bg_owner_url = fields.String(allow_none=True)
    login_bg_guest_hash = fields.String(allow_none=True)
    login_bg_guest_url = fields.String(allow_none=True)
    icp = fields.String()
    police_record = fields.String()
    copyright = fields.String()
    blog_shelf_desc = fields.String()
    game_gallery_desc = fields.String()
    album_gallery_desc = fields.String()
    footprint_gallery_desc = fields.String()
    about_desc = fields.String()
    about_default_path = fields.String()
    collection_gallery_desc = fields.String()
    site_gallery_desc = fields.String()


class AdminSeoSettingsSchema(Schema):
    keywords = fields.String()
    description = fields.String()


class AdminCommentSettingsSchema(Schema):
    enabled = fields.Boolean()
    block_words = fields.String()
    show_region = fields.Boolean()


class AdminMailSettingsSchema(Schema):
    enabled = fields.Boolean()
    host = fields.String()
    port = fields.Integer()
    user = fields.String()
    from_addr = fields.String()
    password_set = fields.Boolean()


class AdminImageSettingsSchema(Schema):
    base_url = fields.String()


class AdminMapSettingsSchema(Schema):
    provider = fields.String()
    key_set = fields.Boolean()


class AdminGameSettingsSchema(Schema):
    steamgriddb_api_key_set = fields.Boolean()


class AdminLimitsSchema(Schema):
    image_max_bytes = fields.Integer()
    image_max_pixels = fields.Integer()
    image_max_pixel_count = fields.Integer()


class AdminSettingsSchema(Schema):
    owner = fields.Nested(OwnerSettingsSchema)
    site = fields.Nested(AdminSiteSettingsSchema)
    seo = fields.Nested(AdminSeoSettingsSchema)
    comment = fields.Nested(AdminCommentSettingsSchema)
    mail = fields.Nested(AdminMailSettingsSchema)
    image = fields.Nested(AdminImageSettingsSchema)
    map = fields.Nested(AdminMapSettingsSchema)
    game = fields.Nested(AdminGameSettingsSchema)
    limits = fields.Nested(AdminLimitsSchema)


class SiteSettingsUpdateSchema(Schema):
    front_title = fields.String(validate=validate.Length(max=60))
    admin_title = fields.String(validate=validate.Length(max=60))
    logo_hash = fields.String(
        allow_none=True, validate=validate.Length(max=600)
    )
    icon_hash = fields.String(
        allow_none=True, validate=validate.Length(max=600)
    )
    login_bg_owner_hash = fields.String(
        allow_none=True, validate=validate.Length(max=600)
    )
    login_bg_guest_hash = fields.String(
        allow_none=True, validate=validate.Length(max=600)
    )
    icp = fields.String(validate=validate.Length(max=100))
    police_record = fields.String(validate=validate.Length(max=100))
    copyright = fields.String(validate=validate.Length(max=100))
    blog_shelf_desc = fields.String(validate=validate.Length(max=100))
    game_gallery_desc = fields.String(validate=validate.Length(max=100))
    album_gallery_desc = fields.String(validate=validate.Length(max=100))
    footprint_gallery_desc = fields.String(validate=validate.Length(max=100))
    about_desc = fields.String(validate=validate.Length(max=100))
    about_default_path = fields.String(
        allow_none=True, validate=validate.Length(max=120)
    )
    collection_gallery_desc = fields.String(validate=validate.Length(max=100))
    site_gallery_desc = fields.String(validate=validate.Length(max=100))


class SeoSettingsUpdateSchema(Schema):
    keywords = fields.String(validate=validate.Length(max=300))
    description = fields.String(validate=validate.Length(max=500))


class CommentSettingsUpdateSchema(Schema):
    enabled = fields.Boolean()
    block_words = fields.String(validate=validate.Length(max=2000))
    show_region = fields.Boolean()


class MailSettingsUpdateSchema(Schema):
    enabled = fields.Boolean()
    host = fields.String(validate=validate.Length(max=255))
    port = fields.Integer(
        strict=True, validate=validate.Range(min=1, max=65535)
    )
    user = fields.String(validate=validate.Length(max=255))
    password = fields.String(
        load_only=True, allow_none=True, validate=validate.Length(max=255)
    )
    clear_password = fields.Boolean()
    from_addr = fields.String(
        allow_none=True, validate=validate.Length(max=255)
    )


class ImageSettingsUpdateSchema(Schema):
    base_url = fields.String(
        allow_none=True, validate=validate.Length(max=255)
    )


class MapSettingsUpdateSchema(Schema):
    provider = fields.String(validate=validate.OneOf(("amap", "tencent", "baidu")))
    key = fields.String(
        load_only=True, allow_none=True, validate=validate.Length(max=255)
    )
    clear_key = fields.Boolean()


class GameSettingsUpdateSchema(Schema):
    steamgriddb_api_key = fields.String(
        load_only=True, allow_none=True, validate=validate.Length(max=255)
    )
    clear_steamgriddb_api_key = fields.Boolean()


class OwnerUpdateSchema(Schema):
    username = fields.String(
        allow_none=True, validate=validate.Length(max=32)
    )
    nickname = fields.String(validate=validate.Length(max=32))
    email = fields.Email()
    avatar_hash = fields.String(
        allow_none=True, validate=validate.Length(max=600)
    )
    bio = fields.String(allow_none=True, validate=validate.Length(max=500))
    homepage = fields.String(allow_none=True, validate=validate.Length(max=255))


class SocialWriteSchema(Schema):
    platform = fields.String(
        required=True, validate=validate.OneOf(SOCIAL_PLATFORMS)
    )
    value = fields.String(
        required=True, validate=validate.Length(max=255)
    )


class OwnerSocialsUpdateSchema(Schema):
    socials = fields.List(
        fields.Nested(SocialWriteSchema),
        required=True,
        validate=validate.Length(max=MAX_SOCIALS),
    )


class OwnerMottosUpdateSchema(Schema):
    mottos = fields.List(
        fields.String(validate=validate.Length(max=MAX_MOTTO_LENGTH)),
        required=True,
        validate=validate.Length(max=MAX_MOTTOS),
    )


class MailTestRequestSchema(Schema):
    to = fields.Email(load_default=None, allow_none=True)


class MailTestResultSchema(Schema):
    sent = fields.Boolean()
    to = fields.String()


class MapTestRequestSchema(Schema):
    keyword = fields.String(
        load_default="北京", allow_none=True, validate=validate.Length(max=60)
    )


class MapTestPlaceSchema(Schema):
    name = fields.String(allow_none=True)
    adcode = fields.String(allow_none=True)
    level = fields.String(allow_none=True)
    province = fields.String(allow_none=True)
    city = fields.String(allow_none=True)
    district = fields.String(allow_none=True)
    lat = fields.Float(allow_none=True)
    lng = fields.Float(allow_none=True)
    source = fields.String()


class MapTestResultSchema(Schema):
    ok = fields.Boolean()
    provider = fields.String()
    keyword = fields.String()
    count = fields.Integer()
    sample = fields.Nested(MapTestPlaceSchema, allow_none=True)
