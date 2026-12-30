from __future__ import annotations

from marshmallow import Schema, fields


class ImageInfoSchema(Schema):
    id = fields.Integer()
    hash = fields.String()
    ext = fields.String()
    mime = fields.String()
    size = fields.Integer()
    width = fields.Integer()
    height = fields.Integer()
    url = fields.String()
    thumb200 = fields.String(allow_none=True)
    thumb400 = fields.String(allow_none=True)
    dominant_color = fields.String(allow_none=True)
    lqip = fields.String(allow_none=True)
    exif = fields.Dict(allow_none=True)
