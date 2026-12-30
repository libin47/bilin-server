from __future__ import annotations

from app.extensions import db
from app.utils.time import utcnow


class HomeTheme(db.Model):
    __tablename__ = "home_themes"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    board_hash = db.Column(db.String(64))
    is_default = db.Column(db.Boolean, nullable=False, default=False)
    interactions = db.Column(db.JSON, nullable=False, default=list)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class StaticHomeBackground(db.Model):
    __tablename__ = "static_home_backgrounds"

    id = db.Column(db.Integer, primary_key=True)
    image_hash = db.Column(db.String(64), nullable=False)
    sort = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
