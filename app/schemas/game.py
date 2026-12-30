from __future__ import annotations

from marshmallow import Schema, fields, validate

from app.services.game import GAME_STATUSES


class ScoreItemSchema(Schema):
    name = fields.String()
    score = fields.Integer()
    comment = fields.String(allow_none=True)


class ScoreItemWriteSchema(Schema):
    name = fields.String(required=True, validate=validate.Length(min=1, max=40))
    score = fields.Integer(required=True, validate=validate.Range(min=0, max=100))
    comment = fields.String(
        load_default=None, allow_none=True, validate=validate.Length(max=500)
    )


class GameBriefSchema(Schema):
    id = fields.Integer()
    name = fields.String()
    cover_url = fields.String(allow_none=True)
    cover_color = fields.String(allow_none=True)
    cover_lqip = fields.String(allow_none=True)
    banner_url = fields.String(allow_none=True)
    banner_color = fields.String(allow_none=True)
    banner_lqip = fields.String(allow_none=True)
    playtime_minutes = fields.Integer()
    playtime_hours = fields.Float()
    sealed_at = fields.String(allow_none=True)
    started_at = fields.String(allow_none=True)
    score = fields.Integer()
    completed = fields.Boolean()
    status = fields.String()
    status_label = fields.String()
    platform = fields.String(allow_none=True)
    tags = fields.List(fields.String())
    created_at = fields.String(allow_none=True)
    updated_at = fields.String(allow_none=True)


class GameDetailSchema(GameBriefSchema):
    review_title = fields.String(allow_none=True)
    review_md = fields.String()
    score_items = fields.List(fields.Nested(ScoreItemSchema))
    volume_id = fields.Integer(allow_none=True)
    volume_name = fields.String(allow_none=True)
    prev_id = fields.Integer(allow_none=True)
    next_id = fields.Integer(allow_none=True)
    first_id = fields.Integer(allow_none=True)
    last_id = fields.Integer(allow_none=True)
    prev = fields.Nested(GameBriefSchema, allow_none=True)
    next = fields.Nested(GameBriefSchema, allow_none=True)


class AdminGameSchema(GameDetailSchema):
    cover_hash = fields.String(allow_none=True)
    banner_hash = fields.String(allow_none=True)
    art_query = fields.String(allow_none=True)


class AdminGameBriefSchema(GameBriefSchema):
    cover_hash = fields.String(allow_none=True)
    banner_hash = fields.String(allow_none=True)


class GameListSchema(Schema):
    items = fields.List(fields.Nested(GameBriefSchema))
    page = fields.Integer()
    page_size = fields.Integer()
    total = fields.Integer()


class AdminGameListSchema(Schema):
    items = fields.List(fields.Nested(AdminGameBriefSchema))
    page = fields.Integer()
    page_size = fields.Integer()
    total = fields.Integer()


class GameTagSchema(Schema):
    tag = fields.String()
    count = fields.Integer()


class GameTagListSchema(Schema):
    items = fields.List(fields.Nested(GameTagSchema))


class GameListQuerySchema(Schema):
    tag = fields.String(load_default=None, allow_none=True)
    completed = fields.Boolean(load_default=None, allow_none=True)
    status = fields.String(
        load_default=None, allow_none=True, validate=validate.OneOf(GAME_STATUSES)
    )
    exclude_special = fields.Boolean(load_default=False)
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    page_size = fields.Integer(load_default=20, validate=validate.Range(min=1, max=100))


class AdminGameListQuerySchema(GameListQuerySchema):
    pass


class GameWriteSchema(Schema):
    name = fields.String(required=True, validate=validate.Length(min=1, max=200))
    cover_hash = fields.String(load_default=None, allow_none=True)
    banner_hash = fields.String(load_default=None, allow_none=True)
    art_query = fields.String(
        load_default=None, allow_none=True, validate=validate.Length(max=200)
    )
    playtime_minutes = fields.Integer(
        load_default=0, validate=validate.Range(min=0, max=1000000)
    )
    sealed_at = fields.String(load_default=None, allow_none=True)
    started_at = fields.String(load_default=None, allow_none=True)
    score = fields.Integer(load_default=0, validate=validate.Range(min=0, max=100))
    completed = fields.Boolean(load_default=False)
    status = fields.String(
        load_default=None, allow_none=True, validate=validate.OneOf(GAME_STATUSES)
    )
    platform = fields.String(
        load_default=None, allow_none=True, validate=validate.Length(max=120)
    )
    tags = fields.List(
        fields.String(validate=validate.Length(min=1, max=32)), load_default=list
    )
    volume_id = fields.Integer(load_default=None, allow_none=True)
    score_items = fields.List(fields.Nested(ScoreItemWriteSchema), load_default=list)
    review_title = fields.String(
        load_default=None, allow_none=True, validate=validate.Length(max=200)
    )
    review_md = fields.String(load_default="")


class GameUpdateSchema(Schema):
    name = fields.String(validate=validate.Length(min=1, max=200))
    cover_hash = fields.String(allow_none=True)
    banner_hash = fields.String(allow_none=True)
    art_query = fields.String(allow_none=True, validate=validate.Length(max=200))
    playtime_minutes = fields.Integer(validate=validate.Range(min=0, max=1000000))
    sealed_at = fields.String(allow_none=True)
    started_at = fields.String(allow_none=True)
    score = fields.Integer(validate=validate.Range(min=0, max=100))
    completed = fields.Boolean()
    status = fields.String(
        allow_none=True, validate=validate.OneOf(GAME_STATUSES)
    )
    platform = fields.String(allow_none=True, validate=validate.Length(max=120))
    tags = fields.List(fields.String(validate=validate.Length(min=1, max=32)))
    volume_id = fields.Integer(allow_none=True)
    score_items = fields.List(fields.Nested(ScoreItemWriteSchema))
    review_title = fields.String(allow_none=True, validate=validate.Length(max=200))
    review_md = fields.String()


class GameCoverFetchSchema(Schema):
    force = fields.Boolean(load_default=False)


class GameCoverResultSchema(Schema):
    source = fields.String()
    updated = fields.List(fields.String())
    cover_url = fields.String(allow_none=True)
    banner_url = fields.String(allow_none=True)


class CoverCandidateSchema(Schema):
    url = fields.String()
    label = fields.String(allow_none=True)


class CoverCandidateGroupSchema(Schema):
    cover = fields.List(fields.Nested(CoverCandidateSchema))
    banner = fields.List(fields.Nested(CoverCandidateSchema))


class GameCoverCandidatesSchema(Schema):
    steam = fields.Nested(CoverCandidateGroupSchema)
    steamgriddb = fields.Nested(CoverCandidateGroupSchema)


class GameCoverCandidateQuerySchema(Schema):
    query = fields.String(
        load_default=None, allow_none=True, validate=validate.Length(max=200)
    )


class GameCoverSelectSchema(Schema):
    cover_url = fields.String(
        load_default=None, allow_none=True, validate=validate.Length(max=600)
    )
    banner_url = fields.String(
        load_default=None, allow_none=True, validate=validate.Length(max=600)
    )
