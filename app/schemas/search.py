from __future__ import annotations

from marshmallow import Schema, fields, validate


class SearchQuerySchema(Schema):
    q = fields.String(required=True, validate=validate.Length(min=1, max=100))


class SearchItemSchema(Schema):
    id = fields.Integer()
    title = fields.String()
    subtitle = fields.String(allow_none=True)
    url = fields.String()
    restricted = fields.Boolean()
    snippet = fields.String(allow_none=True)


class SearchGroupSchema(Schema):
    type = fields.String()
    label = fields.String()
    items = fields.List(fields.Nested(SearchItemSchema))


class SearchResultSchema(Schema):
    query = fields.String()
    total = fields.Integer()
    groups = fields.List(fields.Nested(SearchGroupSchema))
