from __future__ import annotations

from marshmallow import Schema, fields, validate


class ShuoshuoItemSchema(Schema):
    id = fields.Integer()
    content = fields.String()
    created_at = fields.String(allow_none=True)
    updated_at = fields.String(allow_none=True)


class ShuoshuoListSchema(Schema):
    items = fields.List(fields.Nested(ShuoshuoItemSchema))
    page = fields.Integer()
    page_size = fields.Integer()
    total = fields.Integer()
    has_more = fields.Boolean()


class ShuoshuoListQuerySchema(Schema):
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    page_size = fields.Integer(load_default=10, validate=validate.Range(min=1, max=50))


class ShuoshuoWriteSchema(Schema):
    content = fields.String(required=True, validate=validate.Length(min=1, max=500))
