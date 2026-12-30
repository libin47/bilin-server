from __future__ import annotations

from marshmallow import Schema, fields, validate


class BackupFileSchema(Schema):
    name = fields.String()
    size = fields.Integer()
    created_at = fields.String(allow_none=True)


class BackupListSchema(Schema):
    items = fields.List(fields.Nested(BackupFileSchema))
    total = fields.Integer()
    keep = fields.Integer()


class AsyncJobSchema(Schema):
    id = fields.Integer()
    job_type = fields.String()
    status = fields.String()
    params = fields.Raw(allow_none=True)
    result = fields.Raw(allow_none=True)
    error = fields.String(allow_none=True)
    started_at = fields.String(allow_none=True)
    finished_at = fields.String(allow_none=True)


class BackupRunSchema(Schema):
    backup = fields.Nested(BackupFileSchema)
    job = fields.Nested(AsyncJobSchema)


class AsyncJobListQuerySchema(Schema):
    job_type = fields.String(load_default=None, allow_none=True)
    status = fields.String(load_default=None, allow_none=True)
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    page_size = fields.Integer(
        load_default=20, validate=validate.Range(min=1, max=100)
    )


class AsyncJobListSchema(Schema):
    items = fields.List(fields.Nested(AsyncJobSchema))
    page = fields.Integer()
    page_size = fields.Integer()
    total = fields.Integer()


class LegacyImportResultSchema(Schema):
    category_id = fields.Integer()
    category_name = fields.String()
    total = fields.Integer()
    imported = fields.Integer()
    skipped = fields.Integer()
    failed = fields.Integer()
    images_total = fields.Integer()
    images_uploaded = fields.Integer()
    images_failed = fields.Integer()
    errors = fields.List(fields.String())


class LegacyImportResponseSchema(Schema):
    result = fields.Nested(LegacyImportResultSchema)
    job = fields.Nested(AsyncJobSchema)


class ImageUrlReplaceSchema(Schema):
    old_base = fields.String(required=True, validate=validate.Length(min=1, max=500))
    dry_run = fields.Boolean(load_default=True)


class ImageUrlReplaceSampleSchema(Schema):
    target_type = fields.String()
    target_id = fields.Integer()
    title = fields.String()
    replacements = fields.Integer()
    before = fields.String(allow_none=True)
    after = fields.String(allow_none=True)


class ImageUrlReplaceResultSchema(Schema):
    old_base = fields.String()
    new_base = fields.String()
    dry_run = fields.Boolean()
    blogs_matched = fields.Integer()
    games_matched = fields.Integer()
    total_replacements = fields.Integer()
    updated_blogs = fields.Integer()
    updated_games = fields.Integer()
    samples = fields.List(fields.Nested(ImageUrlReplaceSampleSchema))
