from __future__ import annotations

from app.extensions import db
from app.utils.time import utcnow


class Game(db.Model):
    __tablename__ = "games"
    __table_args__ = (db.Index("ix_games_sealed_at", "sealed_at"),)

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    cover_hash = db.Column(db.String(64))
    banner_hash = db.Column(db.String(64))
    art_query = db.Column(db.String(200))
    playtime_minutes = db.Column(db.Integer, nullable=False, default=0)
    sealed_at = db.Column(db.DateTime)
    started_at = db.Column(db.DateTime)
    score = db.Column(db.Integer, nullable=False, default=0)
    completed = db.Column(db.Boolean, nullable=False, default=False)
    status = db.Column(db.String(16), nullable=False, default="unfinished")
    platform = db.Column(db.String(120))
    tags = db.Column(db.JSON, nullable=False, default=list)
    volume_id = db.Column(db.Integer)
    score_items = db.Column(db.JSON)
    review_title = db.Column(db.String(200))
    review_md = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
