from __future__ import annotations

from marshmallow import Schema, fields, validate

HOME_MODES = ("static", "image")
INTERACTION_ACTIONS = ("external", "internal", "popup")


class HomeInteractionSchema(Schema):
    x = fields.Float()
    y = fields.Float()
    scale = fields.Float()
    action = fields.String()
    link = fields.String(allow_none=True)
    delay_ms = fields.Integer()
    image_url = fields.String(allow_none=True)
    image_color = fields.String(allow_none=True)
    image_lqip = fields.String(allow_none=True)
    image_width = fields.Integer(allow_none=True)
    image_height = fields.Integer(allow_none=True)
    display_image_url = fields.String(allow_none=True)
    display_image_color = fields.String(allow_none=True)
    display_image_lqip = fields.String(allow_none=True)
    display_image_width = fields.Integer(allow_none=True)
    display_image_height = fields.Integer(allow_none=True)
    click_image_url = fields.String(allow_none=True)
    click_image_color = fields.String(allow_none=True)
    click_image_lqip = fields.String(allow_none=True)
    click_image_width = fields.Integer(allow_none=True)
    click_image_height = fields.Integer(allow_none=True)


class AdminHomeInteractionSchema(HomeInteractionSchema):
    image_hash = fields.String(allow_none=True)
    display_image_hash = fields.String(allow_none=True)
    click_image_hash = fields.String(allow_none=True)


class HomeThemeBriefSchema(Schema):
    id = fields.Integer()
    name = fields.String()
    board_url = fields.String(allow_none=True)
    board_color = fields.String(allow_none=True)
    board_lqip = fields.String(allow_none=True)
    board_width = fields.Integer(allow_none=True)
    board_height = fields.Integer(allow_none=True)
    is_default = fields.Boolean()


class HomeThemeSchema(HomeThemeBriefSchema):
    board_hash = fields.String(allow_none=True)
    interactions = fields.List(fields.Nested(HomeInteractionSchema))
    created_at = fields.String(allow_none=True)
    updated_at = fields.String(allow_none=True)


class AdminHomeThemeSchema(HomeThemeSchema):
    interactions = fields.List(fields.Nested(AdminHomeInteractionSchema))


class HomeThemeListSchema(Schema):
    items = fields.List(fields.Nested(HomeThemeBriefSchema))
    default_theme_id = fields.Integer(allow_none=True)


class StaticBackgroundSchema(Schema):
    id = fields.Integer()
    image_hash = fields.String()
    image_url = fields.String()
    dominant_color = fields.String(allow_none=True)
    lqip = fields.String(allow_none=True)
    sort = fields.Integer()
    created_at = fields.String(allow_none=True)


class StaticBackgroundWriteSchema(Schema):
    image_hash = fields.String(required=True, validate=validate.Length(min=1, max=600))


class HomeModeSchema(Schema):
    mode = fields.String(required=True, validate=validate.OneOf(HOME_MODES))


class InteractionWriteSchema(Schema):
    x = fields.Float(required=True, validate=validate.Range(min=0, max=100))
    y = fields.Float(required=True, validate=validate.Range(min=0, max=100))
    scale = fields.Float(
        required=True, validate=validate.Range(min=0.05, max=10)
    )
    action = fields.String(
        required=True, validate=validate.OneOf(INTERACTION_ACTIONS)
    )
    link = fields.String(load_default=None, allow_none=True, validate=validate.Length(max=500))
    delay_ms = fields.Integer(
        load_default=300, validate=validate.Range(min=0, max=10000)
    )
    image_hash = fields.String(load_default=None, allow_none=True)
    display_image_hash = fields.String(load_default=None, allow_none=True)
    click_image_hash = fields.String(load_default=None, allow_none=True)


class HomeThemeWriteSchema(Schema):
    name = fields.String(required=True, validate=validate.Length(min=1, max=120))
    board_hash = fields.String(required=True, validate=validate.Length(min=1, max=600))
    is_default = fields.Boolean(load_default=False)
    interactions = fields.List(
        fields.Nested(InteractionWriteSchema), load_default=list
    )


class HomeThemeUpdateSchema(Schema):
    name = fields.String(validate=validate.Length(min=1, max=120))
    board_hash = fields.String(validate=validate.Length(min=1, max=600))
    is_default = fields.Boolean()
    interactions = fields.List(fields.Nested(InteractionWriteSchema))


class HomeBackgroundItemSchema(Schema):
    id = fields.Integer()
    url = fields.String(allow_none=True)
    dominant_color = fields.String(allow_none=True)
    lqip = fields.String(allow_none=True)


class HomeBlogItemSchema(Schema):
    id = fields.Integer()
    title = fields.String()
    category_id = fields.Integer(allow_none=True)
    category_name = fields.String(allow_none=True)
    restricted = fields.Boolean()
    summary = fields.String(allow_none=True)
    cover_url = fields.String(allow_none=True)
    cover_color = fields.String(allow_none=True)
    cover_lqip = fields.String(allow_none=True)
    created_at = fields.String(allow_none=True)


class HomeVolumeItemSchema(Schema):
    id = fields.Integer()
    album_id = fields.Integer()
    album_name = fields.String(allow_none=True)
    name = fields.String()
    cover_url = fields.String(allow_none=True)
    cover_color = fields.String(allow_none=True)
    cover_lqip = fields.String(allow_none=True)
    restricted = fields.Boolean()
    updated_at = fields.String(allow_none=True)


class HomeGameItemSchema(Schema):
    id = fields.Integer()
    name = fields.String()
    cover_url = fields.String(allow_none=True)
    cover_color = fields.String(allow_none=True)
    cover_lqip = fields.String(allow_none=True)
    score = fields.Integer()
    completed = fields.Boolean()
    status = fields.String()
    sealed_at = fields.String(allow_none=True)
    started_at = fields.String(allow_none=True)


class HomeFootprintItemSchema(Schema):
    id = fields.Integer()
    type = fields.String()
    city = fields.String(allow_none=True)
    title = fields.String(allow_none=True)
    lat = fields.Float(allow_none=True)
    lng = fields.Float(allow_none=True)
    arrive_date = fields.String(allow_none=True)


class HomeTripItemSchema(Schema):
    id = fields.Integer()
    name = fields.String()
    description = fields.String(allow_none=True)
    start_date = fields.String(allow_none=True)
    end_date = fields.String(allow_none=True)
    cover_url = fields.String(allow_none=True)
    cover_color = fields.String(allow_none=True)
    cover_lqip = fields.String(allow_none=True)
    footprint_count = fields.Integer()
    color_index = fields.Integer()
    footprints = fields.List(fields.Nested(HomeFootprintItemSchema))


class HomeFriendItemSchema(Schema):
    id = fields.Integer()
    nickname = fields.String()
    avatar_url = fields.String(allow_none=True)
    url = fields.String()
    description = fields.String(allow_none=True)


class HomeShuoshuoItemSchema(Schema):
    id = fields.Integer()
    content = fields.String()
    created_at = fields.String(allow_none=True)


class HomeLinkItemSchema(Schema):
    id = fields.Integer()
    name = fields.String()
    tags = fields.List(fields.String())
    description = fields.String(allow_none=True)
    url = fields.String()
    cover_url = fields.String(allow_none=True)
    cover_color = fields.String(allow_none=True)
    cover_lqip = fields.String(allow_none=True)
    created_at = fields.String(allow_none=True)


class HomePageItemSchema(Schema):
    id = fields.Integer()
    title = fields.String()
    path = fields.String()
    summary = fields.String(allow_none=True)


class PublicHomeSchema(Schema):
    mode = fields.String()
    backgrounds = fields.List(fields.Nested(HomeBackgroundItemSchema))
    motto = fields.String(allow_none=True)
    latest_shuoshuo = fields.List(fields.Nested(HomeShuoshuoItemSchema))
    latest_blogs = fields.List(fields.Nested(HomeBlogItemSchema))
    latest_volumes = fields.List(fields.Nested(HomeVolumeItemSchema))
    latest_games = fields.List(fields.Nested(HomeGameItemSchema))
    latest_trips = fields.List(fields.Nested(HomeTripItemSchema))
    latest_collections = fields.List(fields.Nested(HomeLinkItemSchema))
    latest_sites = fields.List(fields.Nested(HomeLinkItemSchema))
    pages = fields.List(fields.Nested(HomePageItemSchema))
    friends = fields.List(fields.Nested(HomeFriendItemSchema))
    themes = fields.List(fields.Nested(HomeThemeBriefSchema))
    default_theme_id = fields.Integer(allow_none=True)
