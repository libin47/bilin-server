from __future__ import annotations

from marshmallow import Schema, fields


_cache: dict = {}


def envelope(data_schema=None, name: str | None = None) -> Schema:
    key = (data_schema, name)
    cached = _cache.get(key)
    if cached is not None:
        return cached
    attrs = {
        "code": fields.Integer(dump_default=0),
        "message": fields.String(dump_default="ok"),
    }
    if data_schema is not None:
        attrs["data"] = fields.Nested(data_schema)
    else:
        attrs["data"] = fields.Raw(allow_none=True)
    schema_name = name or f"Envelope{data_schema.__name__ if data_schema else 'Empty'}"
    schema = Schema.from_dict(attrs, name=schema_name)()
    _cache[key] = schema
    return schema


def envelope_list(data_schema, name: str | None = None) -> Schema:
    """data 为数组时的统一响应包装。"""
    key = (data_schema, name, "list")
    cached = _cache.get(key)
    if cached is not None:
        return cached
    attrs = {
        "code": fields.Integer(dump_default=0),
        "message": fields.String(dump_default="ok"),
        "data": fields.List(fields.Nested(data_schema)),
    }
    schema_name = name or f"Envelope{data_schema.__name__}List"
    schema = Schema.from_dict(attrs, name=schema_name)()
    _cache[key] = schema
    return schema
