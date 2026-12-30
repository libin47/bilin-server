from __future__ import annotations

from marshmallow import Schema, fields, validate

from app.schemas.access import AccessInfoSchema


class CategoryBriefSchema(Schema):
    id = fields.Integer()
    name = fields.String()
    cover_url = fields.String(allow_none=True)
    cover_color = fields.String(allow_none=True)
    cover_lqip = fields.String(allow_none=True)
    style = fields.Dict(allow_none=True)


class BlogCategorySchema(Schema):
    id = fields.Integer()
    name = fields.String()
    cover_url = fields.String(allow_none=True)
    cover_color = fields.String(allow_none=True)
    cover_lqip = fields.String(allow_none=True)
    style = fields.Dict(allow_none=True)
    blog_count = fields.Integer()
    created_at = fields.String(allow_none=True)


class BlogCategoryWriteSchema(Schema):
    name = fields.String(required=True, validate=validate.Length(min=1, max=60))
    cover_hash = fields.String(allow_none=True)
    style = fields.Dict(allow_none=True)


class BlogMetaSchema(Schema):
    id = fields.Integer()
    title = fields.String()
    category_id = fields.Integer()
    category_name = fields.String(allow_none=True)
    weather = fields.String(allow_none=True)
    mood = fields.String(allow_none=True)
    views = fields.Integer()
    restricted = fields.Boolean()
    created_at = fields.String(allow_none=True)


class BlogFootprintSchema(Schema):
    id = fields.Integer()
    name = fields.String()
    city = fields.String(allow_none=True)
    district = fields.String(allow_none=True)
    adcode = fields.String(allow_none=True)
    title = fields.String(allow_none=True)
    arrive_date = fields.String(allow_none=True)
    leave_date = fields.String(allow_none=True)


class BlogImageMetaSchema(Schema):
    hash = fields.String()
    width = fields.Integer()
    height = fields.Integer()
    dominant_color = fields.String(allow_none=True)
    lqip = fields.String(allow_none=True)


class BlogDetailSchema(BlogMetaSchema):
    content_md = fields.String(allow_none=True)
    images = fields.List(fields.Nested(BlogImageMetaSchema))
    access = fields.Nested(AccessInfoSchema)
    footprint_id = fields.Integer(allow_none=True)
    footprint = fields.Nested(BlogFootprintSchema, allow_none=True)
    prev_id = fields.Integer(allow_none=True)
    next_id = fields.Integer(allow_none=True)
    first_id = fields.Integer(allow_none=True)
    last_id = fields.Integer(allow_none=True)
    position = fields.Integer(allow_none=True)
    total = fields.Integer(allow_none=True)
    category = fields.Nested(CategoryBriefSchema, allow_none=True)


class BlogListSchema(Schema):
    items = fields.List(fields.Nested(BlogMetaSchema))
    page = fields.Integer()
    page_size = fields.Integer()
    total = fields.Integer()


class CategoryDetailSchema(Schema):
    category = fields.Nested(BlogCategorySchema)
    blogs = fields.List(fields.Nested(BlogMetaSchema))


class BlogStatsGroupSchema(Schema):
    key = fields.String()
    label = fields.String()
    count = fields.Integer()


class BlogStatsSchema(Schema):
    total = fields.Integer()
    by_category = fields.List(fields.Nested(BlogStatsGroupSchema))
    by_month = fields.List(fields.Nested(BlogStatsGroupSchema))


class TimelineItemSchema(Schema):
    id = fields.Integer()
    title = fields.String()
    category_id = fields.Integer()
    category_name = fields.String(allow_none=True)
    restricted = fields.Boolean()
    created_at = fields.String(allow_none=True)


class TimelineSchema(Schema):
    items = fields.List(fields.Nested(TimelineItemSchema))


class BlogListQuerySchema(Schema):
    category_id = fields.Integer(load_default=None, allow_none=True)
    year = fields.Integer(load_default=None, allow_none=True)
    month = fields.Integer(load_default=None, allow_none=True)
    footprint_id = fields.Integer(load_default=None, allow_none=True)
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    page_size = fields.Integer(load_default=20, validate=validate.Range(min=1, max=100))


class BlogWriteSchema(Schema):
    title = fields.String(required=True, validate=validate.Length(min=1, max=200))
    category_id = fields.Integer(required=True)
    content_md = fields.String(load_default="")
    weather = fields.String(load_default=None, allow_none=True)
    mood = fields.String(load_default=None, allow_none=True)
    footprint_id = fields.Integer(load_default=None, allow_none=True)
    access_type = fields.String(load_default="public")
    access_payload = fields.Dict(load_default=None, allow_none=True)
    created_at = fields.String(load_default=None, allow_none=True)


class BlogUpdateSchema(Schema):
    title = fields.String(validate=validate.Length(min=1, max=200))
    category_id = fields.Integer()
    content_md = fields.String()
    weather = fields.String(allow_none=True)
    mood = fields.String(allow_none=True)
    footprint_id = fields.Integer(allow_none=True)
    access_type = fields.String()
    access_payload = fields.Dict(allow_none=True)
    created_at = fields.String(allow_none=True)


class AdminBlogSchema(BlogDetailSchema):
    access_type = fields.String()
    access_payload = fields.Dict(allow_none=True)


class AdminBlogListSchema(Schema):
    items = fields.List(fields.Nested(AdminBlogSchema))
    page = fields.Integer()
    page_size = fields.Integer()
    total = fields.Integer()


class AdminBlogListQuerySchema(Schema):
    category_id = fields.Integer(load_default=None, allow_none=True)
    footprint_id = fields.Integer(load_default=None, allow_none=True)
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    page_size = fields.Integer(load_default=20, validate=validate.Range(min=1, max=100))


class PageSchema(Schema):
    id = fields.Integer()
    title = fields.String()
    path = fields.String()
    content_md = fields.String()
    images = fields.List(fields.Nested(BlogImageMetaSchema))
    sort = fields.Integer()
    created_at = fields.String(allow_none=True)
    updated_at = fields.String(allow_none=True)


class PageListItemSchema(Schema):
    id = fields.Integer()
    title = fields.String()
    path = fields.String()
    summary = fields.String(allow_none=True)
    sort = fields.Integer()


class PageWriteSchema(Schema):
    title = fields.String(required=True, validate=validate.Length(min=1, max=200))
    path = fields.String(required=True, validate=validate.Length(min=1, max=120))
    content_md = fields.String(load_default="")
    sort = fields.Integer(load_default=0)


class PageUpdateSchema(Schema):
    title = fields.String(validate=validate.Length(min=1, max=200))
    path = fields.String(validate=validate.Length(min=1, max=120))
    content_md = fields.String()
    sort = fields.Integer()


class PageOrderSchema(Schema):
    ids = fields.List(fields.Integer(), required=True)
