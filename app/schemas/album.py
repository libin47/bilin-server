from __future__ import annotations

from marshmallow import Schema, fields, validate

from app.schemas.access import AccessInfoSchema


class AlbumBriefSchema(Schema):
    id = fields.Integer()
    name = fields.String()


class VolumePreviewItemSchema(Schema):
    url = fields.String(allow_none=True)
    dominant_color = fields.String(allow_none=True)
    lqip = fields.String(allow_none=True)


class AlbumSchema(Schema):
    id = fields.Integer()
    name = fields.String()
    description = fields.String(allow_none=True)
    cover_hash = fields.String(allow_none=True)
    cover_url = fields.String(allow_none=True)
    cover_color = fields.String(allow_none=True)
    cover_lqip = fields.String(allow_none=True)
    volume_count = fields.Integer()
    image_count = fields.Integer()
    is_system = fields.Boolean()
    created_at = fields.String(allow_none=True)
    updated_at = fields.String(allow_none=True)


class AlbumWriteSchema(Schema):
    name = fields.String(required=True, validate=validate.Length(min=1, max=120))
    description = fields.String(load_default=None, allow_none=True)
    cover_hash = fields.String(load_default=None, allow_none=True)


class AlbumUpdateSchema(Schema):
    name = fields.String(validate=validate.Length(min=1, max=120))
    description = fields.String(allow_none=True)
    cover_hash = fields.String(allow_none=True)


class VolumeBriefSchema(Schema):
    id = fields.Integer()
    album_id = fields.Integer()
    album_name = fields.String(allow_none=True)
    name = fields.String()
    description = fields.String(allow_none=True)
    cover_url = fields.String(allow_none=True)
    cover_color = fields.String(allow_none=True)
    cover_lqip = fields.String(allow_none=True)
    preview_urls = fields.List(fields.String())
    preview_items = fields.List(fields.Nested(VolumePreviewItemSchema))
    views = fields.Integer()
    image_count = fields.Integer()
    access_type = fields.String()
    restricted = fields.Boolean()
    created_at = fields.String(allow_none=True)
    updated_at = fields.String(allow_none=True)


class AlbumPageSchema(Schema):
    album = fields.Nested(AlbumSchema)
    volumes = fields.List(fields.Nested(VolumeBriefSchema))


class LatestVolumeSchema(Schema):
    volume = fields.Nested(VolumeBriefSchema, allow_none=True)


class AlbumVolumeSchema(Schema):
    id = fields.Integer()
    album_id = fields.Integer()
    album_name = fields.String(allow_none=True)
    name = fields.String()
    description = fields.String(allow_none=True)
    cover_hash = fields.String(allow_none=True)
    cover_url = fields.String(allow_none=True)
    cover_color = fields.String(allow_none=True)
    cover_lqip = fields.String(allow_none=True)
    preview_urls = fields.List(fields.String())
    preview_items = fields.List(fields.Nested(VolumePreviewItemSchema))
    views = fields.Integer()
    image_count = fields.Integer()
    access_type = fields.String()
    access_payload = fields.Dict(allow_none=True)
    restricted = fields.Boolean()
    is_system = fields.Boolean()
    created_at = fields.String(allow_none=True)
    updated_at = fields.String(allow_none=True)


class VolumeItemSchema(Schema):
    id = fields.Integer()
    image_id = fields.Integer(allow_none=True)
    hash = fields.String(allow_none=True)
    ext = fields.String(allow_none=True)
    mime = fields.String(allow_none=True)
    size = fields.Integer(allow_none=True)
    width = fields.Integer(allow_none=True)
    height = fields.Integer(allow_none=True)
    url = fields.String(allow_none=True)
    thumb200 = fields.String(allow_none=True)
    thumb400 = fields.String(allow_none=True)
    dominant_color = fields.String(allow_none=True)
    lqip = fields.String(allow_none=True)
    exif = fields.Dict(allow_none=True)
    description = fields.String(allow_none=True)
    date = fields.String(allow_none=True)
    sort = fields.Integer()


class VolumeItemWriteSchema(Schema):
    image_id = fields.Integer(load_default=None, allow_none=True)
    description = fields.String(load_default=None, allow_none=True)
    date = fields.String(load_default=None, allow_none=True)


class AdminVolumeDetailSchema(AlbumVolumeSchema):
    album = fields.Nested(AlbumBriefSchema, allow_none=True)
    items = fields.List(fields.Nested(VolumeItemSchema))


class VolumeDetailSchema(VolumeBriefSchema):
    album = fields.Nested(AlbumBriefSchema, allow_none=True)
    access = fields.Nested(AccessInfoSchema)
    items = fields.List(fields.Nested(VolumeItemSchema))
    prev_id = fields.Integer(allow_none=True)
    next_id = fields.Integer(allow_none=True)
    first_id = fields.Integer(allow_none=True)
    last_id = fields.Integer(allow_none=True)
    position = fields.Integer(allow_none=True)
    total = fields.Integer(allow_none=True)


class AdminVolumeListSchema(Schema):
    items = fields.List(fields.Nested(AlbumVolumeSchema))
    page = fields.Integer()
    page_size = fields.Integer()
    total = fields.Integer()


class AdminVolumeListQuerySchema(Schema):
    album_id = fields.Integer(load_default=None, allow_none=True)
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    page_size = fields.Integer(load_default=20, validate=validate.Range(min=1, max=100))


class VolumeListSchema(Schema):
    items = fields.List(fields.Nested(VolumeBriefSchema))
    page = fields.Integer()
    page_size = fields.Integer()
    total = fields.Integer()


class VolumeListQuerySchema(Schema):
    album_id = fields.Integer(load_default=None, allow_none=True)
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    page_size = fields.Integer(load_default=20, validate=validate.Range(min=1, max=100))


class VolumeWriteSchema(Schema):
    album_id = fields.Integer(required=True)
    name = fields.String(required=True, validate=validate.Length(min=1, max=120))
    description = fields.String(load_default=None, allow_none=True)
    access_type = fields.String(load_default="public")
    access_payload = fields.Dict(load_default=None, allow_none=True)


class VolumeUpdateSchema(Schema):
    album_id = fields.Integer()
    name = fields.String(validate=validate.Length(min=1, max=120))
    description = fields.String(allow_none=True)
    access_type = fields.String()
    access_payload = fields.Dict(allow_none=True)


class VolumeImagesWriteSchema(Schema):
    items = fields.List(
        fields.Nested(VolumeItemWriteSchema), required=True
    )
    cover_hash = fields.String(load_default=None, allow_none=True)
