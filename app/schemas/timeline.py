from __future__ import annotations

from marshmallow import Schema, fields, validate

from app.schemas.game import GameBriefSchema


class TimeMachineEventSchema(Schema):
    key = fields.String()
    type = fields.String()
    type_label = fields.String()
    id = fields.Integer()
    title = fields.String()
    summary = fields.String(allow_none=True)
    url = fields.String()
    date = fields.String(allow_none=True)
    restricted = fields.Boolean()
    cover_url = fields.String(allow_none=True)
    cover_color = fields.String(allow_none=True)
    cover_lqip = fields.String(allow_none=True)
    category_name = fields.String(allow_none=True)
    album_id = fields.Integer(allow_none=True)
    album_name = fields.String(allow_none=True)
    score = fields.Integer(allow_none=True)
    status = fields.String(allow_none=True)
    status_label = fields.String(allow_none=True)
    sealed_at = fields.String(allow_none=True)
    started_at = fields.String(allow_none=True)
    city = fields.String(allow_none=True)
    district = fields.String(allow_none=True)
    arrive_date = fields.String(allow_none=True)
    start_date = fields.String(allow_none=True)
    end_date = fields.String(allow_none=True)
    footprint_count = fields.Integer(allow_none=True)
    playtime_hours = fields.Float(allow_none=True)


class TimeMachineSchema(Schema):
    now_playing = fields.List(fields.Nested(GameBriefSchema))
    items = fields.List(fields.Nested(TimeMachineEventSchema))
    page = fields.Integer()
    page_size = fields.Integer()
    total = fields.Integer()
    has_more = fields.Boolean()


class TimeMachineQuerySchema(Schema):
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    page_size = fields.Integer(load_default=20, validate=validate.Range(min=1, max=50))
