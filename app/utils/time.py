from __future__ import annotations

from datetime import datetime, timezone


def utcnow() -> datetime:
    """返回不带时区信息的 UTC 时间，便于 SQLite 存储与比较。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso(value: datetime) -> str | None:
    if value is None:
        return None
    return value.replace(microsecond=0).isoformat() + "Z"
