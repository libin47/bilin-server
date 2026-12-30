from __future__ import annotations

from app.extensions import db
from app.models.shuoshuo import Shuoshuo
from app.utils.errors import ApiError
from app.utils.time import iso

MAX_CONTENT_LENGTH = 500


def validate_content(raw) -> str:
    text = (raw or "").strip()
    if not text:
        raise ApiError(422, "说说内容不能为空")
    if len(text) > MAX_CONTENT_LENGTH:
        raise ApiError(422, f"说说内容不能超过 {MAX_CONTENT_LENGTH} 个字符")
    return text


def shuoshuo_payload(row: Shuoshuo) -> dict:
    return {
        "id": row.id,
        "content": row.content,
        "created_at": iso(row.created_at),
        "updated_at": iso(row.updated_at),
    }


def list_shuoshuos(page: int = 1, page_size: int = 10) -> dict:
    total = Shuoshuo.query.count()
    rows = (
        Shuoshuo.query.order_by(Shuoshuo.created_at.desc(), Shuoshuo.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "items": [shuoshuo_payload(row) for row in rows],
        "page": page,
        "page_size": page_size,
        "total": total,
        "has_more": page * page_size < total,
    }


def latest_shuoshuos(limit: int = 3) -> list[dict]:
    rows = (
        Shuoshuo.query.order_by(Shuoshuo.created_at.desc(), Shuoshuo.id.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": row.id,
            "content": row.content,
            "created_at": iso(row.created_at),
        }
        for row in rows
    ]


def create_shuoshuo(payload: dict) -> Shuoshuo:
    row = Shuoshuo(content=validate_content(payload.get("content")))
    db.session.add(row)
    db.session.commit()
    return row


def update_shuoshuo(row: Shuoshuo, payload: dict) -> Shuoshuo:
    if "content" in payload:
        row.content = validate_content(payload["content"])
    db.session.commit()
    return row


def delete_shuoshuo(row: Shuoshuo) -> None:
    db.session.delete(row)
    db.session.commit()
