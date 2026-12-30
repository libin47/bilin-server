from __future__ import annotations

from marshmallow import Schema, fields, validate


class VisitRecordWriteSchema(Schema):
    path = fields.String(required=True, validate=validate.Length(min=1, max=500))


class DashboardCountsSchema(Schema):
    blogs = fields.Integer()
    albums = fields.Integer()
    images = fields.Integer()
    games = fields.Integer()
    footprints = fields.Integer()
    pages = fields.Integer()
    comments = fields.Integer()
    friends = fields.Integer()
    users = fields.Integer()
    shuoshuo = fields.Integer()
    collections = fields.Integer()
    sites = fields.Integer()


class DashboardPendingSchema(Schema):
    friends = fields.Integer()
    images = fields.Integer()
    comments = fields.Integer()
    users = fields.Integer()


class DashboardVisitsSchema(Schema):
    current_online = fields.Integer()
    today_pv = fields.Integer()
    today_uv = fields.Integer()
    today_ip_uv = fields.Integer()
    today_peak_online = fields.Integer()


class DashboardHomeSchema(Schema):
    mode = fields.String()
    default_theme_id = fields.Integer(allow_none=True)
    theme_name = fields.String(allow_none=True)


class DashboardSummarySchema(Schema):
    counts = fields.Nested(DashboardCountsSchema)
    pending = fields.Nested(DashboardPendingSchema)
    visits = fields.Nested(DashboardVisitsSchema)
    home = fields.Nested(DashboardHomeSchema)


class VisitOverviewSchema(Schema):
    pv = fields.Integer()
    uv = fields.Integer()
    ip_uv = fields.Integer()
    online = fields.Integer()
    peak_online = fields.Integer()


class HourlyPointSchema(Schema):
    hour = fields.Integer()
    pv = fields.Integer()
    uv = fields.Integer()


class MonthlyPointSchema(Schema):
    date = fields.String()
    pv = fields.Integer()
    uv = fields.Integer()
    ip_uv = fields.Integer()


class PageRankSchema(Schema):
    path = fields.String()
    pv = fields.Integer()


class RegionStatSchema(Schema):
    region = fields.String()
    pv = fields.Integer()
    uv = fields.Integer()


class VisitStatsSchema(Schema):
    date = fields.String()
    range = fields.String()
    overview = fields.Nested(VisitOverviewSchema)
    hourly = fields.List(fields.Nested(HourlyPointSchema))
    monthly = fields.List(fields.Nested(MonthlyPointSchema))
    pages = fields.List(fields.Nested(PageRankSchema))
    regions = fields.List(fields.Nested(RegionStatSchema))


class VisitStatsQuerySchema(Schema):
    range = fields.String(
        load_default="today", validate=validate.OneOf(["today", "month"])
    )


class VisitDetailItemSchema(Schema):
    date = fields.String()
    ip = fields.String()
    ip_hash = fields.String()
    region = fields.String()
    device = fields.String()
    browser = fields.String()
    os = fields.String()
    ua = fields.String()
    pv = fields.Integer()
    last_path = fields.String(allow_none=True)
    first_at = fields.String(allow_none=True)
    last_at = fields.String(allow_none=True)


class VisitDetailListSchema(Schema):
    date = fields.String()
    items = fields.List(fields.Nested(VisitDetailItemSchema))
    page = fields.Integer()
    page_size = fields.Integer()
    total = fields.Integer()


class VisitDetailQuerySchema(Schema):
    date = fields.String(
        load_default=None, allow_none=True, validate=validate.Length(max=10)
    )
    ip = fields.String(
        load_default=None, allow_none=True, validate=validate.Length(max=64)
    )
    device = fields.String(
        load_default=None, allow_none=True, validate=validate.Length(max=16)
    )
    region = fields.String(
        load_default=None, allow_none=True, validate=validate.Length(max=64)
    )
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    page_size = fields.Integer(
        load_default=20, validate=validate.Range(min=1, max=100)
    )
