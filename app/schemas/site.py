from __future__ import annotations

from marshmallow import Schema, fields

from app.schemas.auth import SocialSchema


class SiteInfoSchema(Schema):
    front_title = fields.String()
    admin_title = fields.String()
    logo_url = fields.String(allow_none=True)
    icon_url = fields.String(allow_none=True)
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
    seo_keywords = fields.String()
    seo_description = fields.String()


class LoginBackgroundsSchema(Schema):
    owner = fields.String(allow_none=True)
    owner_color = fields.String(allow_none=True)
    owner_lqip = fields.String(allow_none=True)
    guest = fields.String(allow_none=True)
    guest_color = fields.String(allow_none=True)
    guest_lqip = fields.String(allow_none=True)


class OwnerInfoSchema(Schema):
    nickname = fields.String()
    avatar_url = fields.String(allow_none=True)
    bio = fields.String(allow_none=True)
    homepage = fields.String(allow_none=True)
    socials = fields.List(fields.Nested(SocialSchema))
    mottos = fields.List(fields.String())


class HomeInfoSchema(Schema):
    mode = fields.String()
    default_theme_id = fields.Integer(allow_none=True)
    themes = fields.List(fields.Dict())


class FeatureInfoSchema(Schema):
    comment = fields.Boolean()
    mail = fields.Boolean()


class ImageConfigSchema(Schema):
    base_url = fields.String()


class SiteConfigSchema(Schema):
    api_version = fields.String()
    site = fields.Nested(SiteInfoSchema)
    login_backgrounds = fields.Nested(LoginBackgroundsSchema)
    owner = fields.Nested(OwnerInfoSchema, allow_none=True)
    home = fields.Nested(HomeInfoSchema)
    features = fields.Nested(FeatureInfoSchema)
    image = fields.Nested(ImageConfigSchema)
