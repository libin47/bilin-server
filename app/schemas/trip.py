from __future__ import annotations

from marshmallow import Schema, fields, validate


class FootprintBriefSchema(Schema):
    id = fields.Integer()
    trip_id = fields.Integer()
    type = fields.String()
    arrive_date = fields.String(allow_none=True)
    leave_date = fields.String(allow_none=True)
    ongoing = fields.Boolean()
    current = fields.Boolean()
    city = fields.String()
    district = fields.String(allow_none=True)
    adcode = fields.String(allow_none=True)
    lat = fields.Float(allow_none=True)
    lng = fields.Float(allow_none=True)
    tile_name = fields.String(allow_none=True)
    title = fields.String(allow_none=True)
    cover_url = fields.String(allow_none=True)
    cover_color = fields.String(allow_none=True)
    cover_lqip = fields.String(allow_none=True)
    cover_hash = fields.String(allow_none=True)
    sort = fields.Integer()


class FootprintBlogSchema(Schema):
    id = fields.Integer()
    title = fields.String()
    category_id = fields.Integer()
    created_at = fields.String(allow_none=True)


class TripBriefSchema(Schema):
    id = fields.Integer()
    name = fields.String()
    description = fields.String()
    start_date = fields.String(allow_none=True)
    end_date = fields.String(allow_none=True)
    cover_url = fields.String(allow_none=True)
    cover_color = fields.String(allow_none=True)
    cover_lqip = fields.String(allow_none=True)
    cover_hash = fields.String(allow_none=True)
    footprint_count = fields.Integer()
    created_at = fields.String(allow_none=True)
    updated_at = fields.String(allow_none=True)


class FootprintSchema(FootprintBriefSchema):
    description = fields.String()
    blog_count = fields.Integer()
    trip_name = fields.String(allow_none=True)
    created_at = fields.String(allow_none=True)
    updated_at = fields.String(allow_none=True)


class TripSchema(TripBriefSchema):
    footprints = fields.List(fields.Nested(FootprintSchema))


class FootprintDetailSchema(FootprintSchema):
    trip = fields.Nested(TripBriefSchema, allow_none=True)
    position = fields.Integer(allow_none=True)
    prev_id = fields.Integer(allow_none=True)
    next_id = fields.Integer(allow_none=True)
    prev = fields.Nested(FootprintBriefSchema, allow_none=True)
    next = fields.Nested(FootprintBriefSchema, allow_none=True)
    siblings = fields.List(fields.Nested(FootprintBriefSchema))
    blogs = fields.List(fields.Nested(FootprintBlogSchema))


class TripListSchema(Schema):
    items = fields.List(fields.Nested(TripBriefSchema))
    page = fields.Integer()
    page_size = fields.Integer()
    total = fields.Integer()


class FootprintListSchema(Schema):
    items = fields.List(fields.Nested(FootprintSchema))
    page = fields.Integer()
    page_size = fields.Integer()
    total = fields.Integer()


class TripWriteSchema(Schema):
    name = fields.String(required=True, validate=validate.Length(min=1, max=120))
    description = fields.String(load_default="")
    start_date = fields.String(load_default=None, allow_none=True)
    end_date = fields.String(load_default=None, allow_none=True)
    cover_hash = fields.String(load_default=None, allow_none=True)


class TripUpdateSchema(Schema):
    name = fields.String(validate=validate.Length(min=1, max=120))
    description = fields.String()
    start_date = fields.String(allow_none=True)
    end_date = fields.String(allow_none=True)
    cover_hash = fields.String(allow_none=True)


class FootprintWriteSchema(Schema):
    trip_id = fields.Integer(required=True)
    type = fields.String(load_default="travel")
    arrive_date = fields.String(required=True)
    leave_date = fields.String(load_default=None, allow_none=True)
    city = fields.String(required=True, validate=validate.Length(min=1, max=120))
    district = fields.String(load_default=None, allow_none=True)
    adcode = fields.String(load_default=None, allow_none=True)
    lat = fields.Float(load_default=None, allow_none=True)
    lng = fields.Float(load_default=None, allow_none=True)
    tile_name = fields.String(load_default=None, allow_none=True)
    title = fields.String(load_default=None, allow_none=True)
    description = fields.String(load_default="")
    cover_hash = fields.String(load_default=None, allow_none=True)


class FootprintUpdateSchema(Schema):
    trip_id = fields.Integer()
    type = fields.String()
    arrive_date = fields.String()
    leave_date = fields.String(allow_none=True)
    city = fields.String(validate=validate.Length(min=1, max=120))
    district = fields.String(allow_none=True)
    adcode = fields.String(allow_none=True)
    lat = fields.Float(allow_none=True)
    lng = fields.Float(allow_none=True)
    tile_name = fields.String(allow_none=True)
    title = fields.String(allow_none=True)
    description = fields.String()
    cover_hash = fields.String(allow_none=True)


class FootprintOrderSchema(Schema):
    ids = fields.List(fields.Integer(), required=True)


class TripListQuerySchema(Schema):
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    page_size = fields.Integer(load_default=20, validate=validate.Range(min=1, max=100))


class FootprintListQuerySchema(Schema):
    trip_id = fields.Integer(load_default=None, allow_none=True)
    type = fields.String(load_default=None, allow_none=True)
    city = fields.String(load_default=None, allow_none=True)
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    page_size = fields.Integer(load_default=50, validate=validate.Range(min=1, max=200))


class BreadcrumbSchema(Schema):
    adcode = fields.String()
    name = fields.String()


class MapRegionSchema(Schema):
    adcode = fields.String()
    name = fields.String()
    level = fields.String()
    lat = fields.Float(allow_none=True)
    lng = fields.Float(allow_none=True)
    visited = fields.Boolean()
    footprint_count = fields.Integer()
    stay_count = fields.Integer()


class MapOverviewSchema(Schema):
    adcode = fields.String()
    name = fields.String()
    level = fields.String()
    breadcrumb = fields.List(fields.Nested(BreadcrumbSchema))
    regions = fields.List(fields.Nested(MapRegionSchema))
    footprints = fields.List(fields.Nested(FootprintSchema))
    trips = fields.List(fields.Nested(TripBriefSchema))
    boundary = fields.Raw()


class MapOverviewQuerySchema(Schema):
    adcode = fields.String(load_default=None, allow_none=True)


class GeoPlaceSchema(Schema):
    name = fields.String(allow_none=True)
    adcode = fields.String(allow_none=True)
    level = fields.String(allow_none=True)
    province = fields.String(allow_none=True)
    city = fields.String(allow_none=True)
    district = fields.String(allow_none=True)
    lat = fields.Float(allow_none=True)
    lng = fields.Float(allow_none=True)
    source = fields.String()
    distance_km = fields.Float(allow_none=True)


class GeoSearchSchema(Schema):
    items = fields.List(fields.Nested(GeoPlaceSchema))


class GeoSearchQuerySchema(Schema):
    keyword = fields.String(required=True, validate=validate.Length(min=1, max=120))


class GeoReverseQuerySchema(Schema):
    lat = fields.Float(required=True, validate=validate.Range(min=-90, max=90))
    lng = fields.Float(required=True, validate=validate.Range(min=-180, max=180))
