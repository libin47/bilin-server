from __future__ import annotations

from marshmallow import Schema, fields, validate

from app.services.friend import FRIEND_STATES


class FriendSchema(Schema):
    id = fields.Integer()
    nickname = fields.String()
    avatar_url = fields.String(allow_none=True)
    url = fields.String()
    description = fields.String(allow_none=True)
    email = fields.String(allow_none=True)
    status = fields.String()
    created_at = fields.String(allow_none=True)
    updated_at = fields.String(allow_none=True)


class AdminFriendSchema(FriendSchema):
    avatar_hash = fields.String(allow_none=True)
    avatar_external = fields.String(allow_none=True)


class FriendApplySchema(Schema):
    nickname = fields.String(required=True, validate=validate.Length(min=1, max=64))
    url = fields.String(
        required=True, validate=validate.Length(min=1, max=500)
    )
    avatar_url = fields.String(load_default=None, allow_none=True)
    avatar_hash = fields.String(load_default=None, allow_none=True)
    description = fields.String(
        load_default=None, allow_none=True, validate=validate.Length(max=500)
    )
    email = fields.Email(load_default=None, allow_none=True)


class FriendWriteSchema(Schema):
    nickname = fields.String(required=True, validate=validate.Length(min=1, max=64))
    url = fields.String(required=True, validate=validate.Length(min=1, max=500))
    avatar_url = fields.String(load_default=None, allow_none=True)
    avatar_hash = fields.String(load_default=None, allow_none=True)
    description = fields.String(
        load_default=None, allow_none=True, validate=validate.Length(max=500)
    )
    email = fields.Email(load_default=None, allow_none=True)
    status = fields.String(
        load_default="active", validate=validate.OneOf(FRIEND_STATES)
    )


class FriendUpdateSchema(Schema):
    nickname = fields.String(validate=validate.Length(min=1, max=64))
    url = fields.String(validate=validate.Length(min=1, max=500))
    avatar_url = fields.String(allow_none=True)
    avatar_hash = fields.String(allow_none=True)
    description = fields.String(allow_none=True, validate=validate.Length(max=500))
    email = fields.Email(allow_none=True)
    status = fields.String(validate=validate.OneOf(FRIEND_STATES))


class FriendListQuerySchema(Schema):
    status = fields.String(load_default="all")


class AdminFriendListSchema(Schema):
    items = fields.List(fields.Nested(AdminFriendSchema))
