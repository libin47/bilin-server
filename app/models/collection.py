from __future__ import annotations

from app.extensions import db
from app.utils.time import utcnow


class _LinkItem:
    """收藏（外部网站）与自有站点的公共字段。"""

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    tags = db.Column(db.JSON, nullable=False, default=list)
    description = db.Column(db.Text, nullable=False, default="")
    url = db.Column(db.String(500), nullable=False)
    cover_hash = db.Column(db.String(64))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class Collection(_LinkItem, db.Model):
    __tablename__ = "collections"


class Site(_LinkItem, db.Model):
    __tablename__ = "sites"
