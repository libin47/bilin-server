from __future__ import annotations

from app.extensions import db
from app.utils.time import utcnow


class Shuoshuo(db.Model):
    __tablename__ = "shuoshuos"

    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
