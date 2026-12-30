from __future__ import annotations

from app.extensions import db
from app.utils.time import utcnow


class Friend(db.Model):
    __tablename__ = "friends"

    id = db.Column(db.Integer, primary_key=True)
    nickname = db.Column(db.String(64), nullable=False)
    avatar_hash = db.Column(db.String(64))
    avatar_external = db.Column(db.String(500))
    url = db.Column(db.String(500), nullable=False)
    description = db.Column(db.Text)
    email = db.Column(db.String(255))
    status = db.Column(db.String(16), nullable=False, default="applying", index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
