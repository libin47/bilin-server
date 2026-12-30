from __future__ import annotations

from marshmallow import Schema, fields, validate


class LinkItemSchema(Schema):
    id = fields.Integer()
    name = fields.String()
    tags = fields.List(fields.String())
    description = fields.String()
    url = fields.String()
    cover_url = fields.String(allow_none=True)
    cover_color = fields.String(allow_none=True)
    cover_lqip = fields.String(allow_none=True)
    created_at = fields.String(allow_none=True)
    updated_at = fields.String(allow_none=True)


class AdminLinkItemSchema(LinkItemSchema):
    cover_hash = fields.String(allow_none=True)


class LinkTagSchema(Schema):
    tag = fields.String()
    count = fields.Integer()


class LinkItemListSchema(Schema):
    items = fields.List(fields.Nested(LinkItemSchema))
    page = fields.Integer()
    page_size = fields.Integer()
    total = fields.Integer()
    has_more = fields.Boolean()
    tags = fields.List(fields.Nested(LinkTagSchema))


class AdminLinkItemListSchema(LinkItemListSchema):
    items = fields.List(fields.Nested(AdminLinkItemSchema))


class LinkItemWriteSchema(Schema):
    name = fields.String(required=True, validate=validate.Length(min=1, max=120))
    tags = fields.List(
        fields.String(validate=validate.Length(min=1, max=32)), load_default=list
    )
    description = fields.String(
        load_default="", allow_none=True, validate=validate.Length(max=500)
    )
    url = fields.String(required=True, validate=validate.Length(max=500))
    cover_hash = fields.String(load_default=None, allow_none=True)


class LinkItemUpdateSchema(Schema):
    name = fields.String(validate=validate.Length(min=1, max=120))
    tags = fields.List(fields.String(validate=validate.Length(min=1, max=32)))
    description = fields.String(allow_none=True, validate=validate.Length(max=500))
    url = fields.String(validate=validate.Length(max=500))
    cover_hash = fields.String(allow_none=True)


class LinkListQuerySchema(Schema):
    tag = fields.String(load_default=None, allow_none=True)
    q = fields.String(
        load_default=None, allow_none=True, validate=validate.Length(max=100)
    )
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    page_size = fields.Integer(load_default=12, validate=validate.Range(min=1, max=100))
