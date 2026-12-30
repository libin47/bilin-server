from __future__ import annotations

from app.extensions import db
from app.utils.time import utcnow


class Image(db.Model):
    __tablename__ = "images"

    id = db.Column(db.Integer, primary_key=True)
    hash = db.Column(db.String(64), nullable=False, unique=True, index=True)
    ext = db.Column(db.String(8), nullable=False)
    mime = db.Column(db.String(64), nullable=False)
    size = db.Column(db.Integer, nullable=False)
    width = db.Column(db.Integer, nullable=False)
    height = db.Column(db.Integer, nullable=False)
    has_thumb200 = db.Column(db.Boolean, nullable=False, default=False)
    has_thumb400 = db.Column(db.Boolean, nullable=False, default=False)
    dominant_color = db.Column(db.String(16), nullable=True)
    lqip = db.Column(db.Text, nullable=True)
    exif = db.Column(db.JSON, nullable=True)
    state = db.Column(db.String(16), nullable=False, default="active")
    uploader_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class ImageRef(db.Model):
    __tablename__ = "image_refs"
    __table_args__ = (db.Index("ix_image_refs_target", "ref_type", "ref_id"),)

    id = db.Column(db.Integer, primary_key=True)
    image_id = db.Column(db.Integer, db.ForeignKey("images.id"), nullable=False)
    ref_type = db.Column(db.String(32), nullable=False)
    ref_id = db.Column(db.Integer, nullable=False)
    slot = db.Column(db.String(32), nullable=False, default="content")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
