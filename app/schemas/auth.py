from __future__ import annotations

from marshmallow import Schema, fields, validate


class LoginSchema(Schema):
    email = fields.Email(required=True)
    password = fields.String(required=True, load_only=True)


class SocialSchema(Schema):
    platform = fields.String()
    value = fields.String()


class UserSchema(Schema):
    id = fields.Integer()
    role = fields.String()
    username = fields.String(allow_none=True)
    email = fields.String()
    nickname = fields.String()
    avatar_url = fields.String(allow_none=True)
    bio = fields.String(allow_none=True)
    homepage = fields.String(allow_none=True)
    status = fields.String()
    socials = fields.List(fields.Nested(SocialSchema))
    mottos = fields.List(fields.String())


class RegisterSchema(Schema):
    email = fields.Email(required=True)
    password = fields.String(
        required=True, validate=validate.Length(min=8, max=128)
    )
    code = fields.String(required=True, validate=validate.Length(equal=6))
    nickname = fields.String(
        load_default=None, allow_none=True, validate=validate.Length(max=32)
    )
    username = fields.String(
        load_default=None, allow_none=True, validate=validate.Length(max=32)
    )
    homepage = fields.URL(load_default=None, allow_none=True)
    bio = fields.String(
        load_default=None, allow_none=True, validate=validate.Length(max=500)
    )
    apply_friend = fields.Boolean(load_default=False)


class EmailCodeSchema(Schema):
    email = fields.Email(required=True)
    purpose = fields.String(
        load_default="register", validate=validate.OneOf(["register", "reset"])
    )


class EmailCodeResultSchema(Schema):
    sent = fields.Boolean()
    debug_code = fields.String(allow_none=True)


class PasswordChangeSchema(Schema):
    old_password = fields.String(required=True, load_only=True)
    new_password = fields.String(
        required=True, validate=validate.Length(min=8, max=128)
    )


class PasswordResetRequestSchema(Schema):
    email = fields.Email(required=True)


class PasswordResetRequestResultSchema(Schema):
    sent = fields.Boolean()
    debug_token = fields.String(allow_none=True)


class PasswordResetConfirmSchema(Schema):
    token = fields.String(required=True)
    new_password = fields.String(
        required=True, validate=validate.Length(min=8, max=128)
    )


class ProfileUpdateSchema(Schema):
    nickname = fields.String(validate=validate.Length(min=1, max=32))
    bio = fields.String(allow_none=True, validate=validate.Length(max=500))
    homepage = fields.URL(allow_none=True)
    avatar_hash = fields.String(allow_none=True, validate=validate.Length(max=600))


class OkResultSchema(Schema):
    ok = fields.Boolean()


class AdminUserSchema(Schema):
    id = fields.Integer()
    role = fields.String()
    username = fields.String(allow_none=True)
    email = fields.String()
    nickname = fields.String()
    avatar_hash = fields.String(allow_none=True)
    avatar_url = fields.String(allow_none=True)
    bio = fields.String(allow_none=True)
    homepage = fields.String(allow_none=True)
    status = fields.String()
    created_at = fields.String(allow_none=True)
    updated_at = fields.String(allow_none=True)
    last_login_at = fields.String(allow_none=True)


class AdminUserListSchema(Schema):
    items = fields.List(fields.Nested(AdminUserSchema))
    page = fields.Integer()
    page_size = fields.Integer()
    total = fields.Integer()


class AdminUserListQuerySchema(Schema):
    tab = fields.String(
        load_default="approved", validate=validate.OneOf(("approved", "pending"))
    )
    q = fields.String(load_default=None, allow_none=True)
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    page_size = fields.Integer(load_default=20, validate=validate.Range(min=1, max=100))


class AdminUserUpdateSchema(Schema):
    nickname = fields.String(validate=validate.Length(min=1, max=32))
    email = fields.Email()
    bio = fields.String(allow_none=True, validate=validate.Length(max=500))
    homepage = fields.URL(allow_none=True)
    status = fields.String(
        validate=validate.OneOf(("pending", "approved", "rejected", "disabled"))
    )
    avatar_hash = fields.String(allow_none=True)
