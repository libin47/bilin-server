from __future__ import annotations

from marshmallow import Schema, fields, validate

TARGET_TYPE_VALUES = (
    "blog",
    "blog_category",
    "volume",
    "game",
    "page",
    "footprint",
)
STATUS_VALUES = ("unread", "read", "spam")


class CommentReplySchema(Schema):
    id = fields.Integer()
    nickname = fields.String()
    website = fields.String(allow_none=True)
    content = fields.String()
    parent_reply_id = fields.Integer(allow_none=True)
    reply_to_nickname = fields.String(allow_none=True)
    is_owner = fields.Boolean()
    region = fields.String(allow_none=True)
    created_at = fields.String(allow_none=True)


class CommentSchema(Schema):
    id = fields.Integer()
    nickname = fields.String()
    website = fields.String(allow_none=True)
    content = fields.String()
    is_owner = fields.Boolean()
    region = fields.String(allow_none=True)
    created_at = fields.String(allow_none=True)
    replies = fields.List(fields.Nested(CommentReplySchema))


class CommentListSchema(Schema):
    enabled = fields.Boolean()
    items = fields.List(fields.Nested(CommentSchema))


class CommentQuerySchema(Schema):
    target_type = fields.String(
        required=True, validate=validate.OneOf(TARGET_TYPE_VALUES)
    )
    target_id = fields.Integer(required=True)


class CommentCreateSchema(Schema):
    target_type = fields.String(
        required=True, validate=validate.OneOf(TARGET_TYPE_VALUES)
    )
    target_id = fields.Integer(required=True)
    nickname = fields.String(load_default=None, allow_none=True)
    email = fields.Email(load_default=None, allow_none=True)
    website = fields.String(load_default=None, allow_none=True)
    content = fields.String(required=True, validate=validate.Length(min=1, max=2000))


class ReplyCreateSchema(Schema):
    parent_reply_id = fields.Integer(load_default=None, allow_none=True)
    nickname = fields.String(load_default=None, allow_none=True)
    email = fields.Email(load_default=None, allow_none=True)
    website = fields.String(load_default=None, allow_none=True)
    content = fields.String(required=True, validate=validate.Length(min=1, max=2000))


class AdminCommentItemSchema(Schema):
    id = fields.Integer()
    kind = fields.String()
    nickname = fields.String()
    email = fields.String()
    website = fields.String(allow_none=True)
    content = fields.String()
    status = fields.String()
    user_id = fields.Integer(allow_none=True)
    target_type = fields.String(allow_none=True)
    target_id = fields.Integer(allow_none=True)
    target_title = fields.String(allow_none=True)
    comment_id = fields.Integer(allow_none=True)
    comment_nickname = fields.String(allow_none=True)
    parent_reply_id = fields.Integer(allow_none=True)
    reply_to_nickname = fields.String(allow_none=True)
    ip = fields.String(allow_none=True)
    region = fields.String(allow_none=True)
    ua = fields.String(allow_none=True)
    created_at = fields.String(allow_none=True)


class AdminCommentListSchema(Schema):
    items = fields.List(fields.Nested(AdminCommentItemSchema))
    page = fields.Integer()
    page_size = fields.Integer()
    total = fields.Integer()


class AdminCommentQuerySchema(Schema):
    status = fields.String(
        load_default="all", validate=validate.OneOf(("all",) + STATUS_VALUES)
    )
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    page_size = fields.Integer(load_default=20, validate=validate.Range(min=1, max=100))


class CommentStatusSchema(Schema):
    status = fields.String(required=True, validate=validate.OneOf(STATUS_VALUES))
