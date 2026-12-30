from __future__ import annotations

from app.extensions import db
from app.utils.time import utcnow


class VisitDaily(db.Model):
    __tablename__ = "visit_daily"

    date = db.Column(db.Date, primary_key=True)
    pv = db.Column(db.Integer, nullable=False, default=0)
    uv = db.Column(db.Integer, nullable=False, default=0)
    ip_uv = db.Column(db.Integer, nullable=False, default=0)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class VisitPageDaily(db.Model):
    __tablename__ = "visit_page_daily"

    date = db.Column(db.Date, primary_key=True)
    path = db.Column(db.String(255), primary_key=True)
    pv = db.Column(db.Integer, nullable=False, default=0)
