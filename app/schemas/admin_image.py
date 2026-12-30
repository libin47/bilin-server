from __future__ import annotations

from marshmallow import Schema, fields, validate


class ImageRefInfoSchema(Schema):
    ref_type = fields.String()
    ref_id = fields.Integer()
    slot = fields.String()
    label = fields.String()
    name = fields.String(allow_none=True)
    target = fields.String(allow_none=True)


class ImageVolumeSchema(Schema):
    id = fields.Integer()
    name = fields.String()


class AdminImageSchema(Schema):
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
    state = fields.String()
    volumes = fields.List(fields.Nested(ImageVolumeSchema))
    refs = fields.List(fields.Nested(ImageRefInfoSchema))
    created_at = fields.String(allow_none=True)


class AdminImageListSchema(Schema):
    items = fields.List(fields.Nested(AdminImageSchema))
    page = fields.Integer()
    page_size = fields.Integer()
    total = fields.Integer()


class OrphanImageSchema(Schema):
    hash = fields.String()
    ext = fields.String()
    size = fields.Integer()
    url = fields.String()


class OrphanImageListSchema(Schema):
    items = fields.List(fields.Nested(OrphanImageSchema))
    page = fields.Integer()
    page_size = fields.Integer()
    total = fields.Integer()


class AdminImageListQuerySchema(Schema):
    tab = fields.String(
        load_default="all", validate=validate.OneOf(["all", "unref", "orphan"])
    )
    q = fields.String(
        load_default=None, allow_none=True, validate=validate.Length(max=128)
    )
    volume_id = fields.Integer(
        load_default=None, allow_none=True, validate=validate.Range(min=1)
    )
    ref_type = fields.String(
        load_default=None, allow_none=True, validate=validate.Length(max=32)
    )
    ref_q = fields.String(
        load_default=None, allow_none=True, validate=validate.Length(max=128)
    )
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    page_size = fields.Integer(
        load_default=20, validate=validate.Range(min=1, max=100)
    )


class ImageFilterVolumeSchema(Schema):
    id = fields.Integer()
    name = fields.String()
    album_id = fields.Integer()
    album_name = fields.String()
    is_system = fields.Boolean()


class ImageRefTypeOptionSchema(Schema):
    value = fields.String()
    label = fields.String()


class ImageFilterOptionsSchema(Schema):
    volumes = fields.List(fields.Nested(ImageFilterVolumeSchema))
    ref_types = fields.List(fields.Nested(ImageRefTypeOptionSchema))


class ImageCountsSchema(Schema):
    all = fields.Integer()
    unref = fields.Integer()
    orphan = fields.Integer()


class MarkImagesSchema(Schema):
    image_ids = fields.List(fields.Integer(), load_default=list)
    hashes = fields.List(fields.String(), load_default=list)


class MarkResultSchema(Schema):
    updated = fields.Integer()


class ScanReportSchema(Schema):
    db_total = fields.Integer()
    disk_total = fields.Integer()
    missing_files = fields.List(fields.String())
    orphans = fields.List(fields.Nested(OrphanImageSchema))
    job_id = fields.Integer(allow_none=True)
    job_status = fields.String(allow_none=True)
