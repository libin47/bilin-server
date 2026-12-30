from __future__ import annotations

from marshmallow import Schema, fields, validate


class AccessInfoSchema(Schema):
    type = fields.String()
    granted = fields.Boolean()
    reason = fields.String()
    question = fields.String(allow_none=True)


class UnlockSchema(Schema):
    content_type = fields.String(
        required=True, validate=validate.OneOf(["volume", "blog"])
    )
    content_id = fields.Integer(required=True)
    answer = fields.String(required=True)


class UnlockResultSchema(Schema):
    granted = fields.Boolean()
    reason = fields.String()
    type = fields.String()
