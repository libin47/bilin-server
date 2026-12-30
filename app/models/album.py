from __future__ import annotations

from app.extensions import db
from app.utils.time import utcnow


class Album(db.Model):
    __tablename__ = "albums"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text)
    cover_hash = db.Column(db.String(64))
    is_system = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    volumes = db.relationship(
        "Volume",
        back_populates="album",
        cascade="all, delete-orphan",
        order_by="Volume.id",
    )


class Volume(db.Model):
    __tablename__ = "volumes"
    __table_args__ = (db.UniqueConstraint("album_id", "name", name="uq_volume_name"),)

    id = db.Column(db.Integer, primary_key=True)
    album_id = db.Column(
        db.Integer, db.ForeignKey("albums.id", ondelete="CASCADE"), nullable=False
    )
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text)
    cover_hash = db.Column(db.String(64))
    access_type = db.Column(db.String(16), nullable=False, default="public")
    access_payload = db.Column(db.JSON)
    views = db.Column(db.Integer, nullable=False, default=0)
    is_system = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    album = db.relationship("Album", back_populates="volumes")
    images = db.relationship(
        "VolumeImage",
        back_populates="volume",
        cascade="all, delete-orphan",
        order_by="VolumeImage.sort",
    )


class VolumeImage(db.Model):
    __tablename__ = "volume_images"
    __table_args__ = (
        db.UniqueConstraint("volume_id", "image_id", name="uq_volume_image"),
    )

    id = db.Column(db.Integer, primary_key=True)
    volume_id = db.Column(
        db.Integer, db.ForeignKey("volumes.id", ondelete="CASCADE"), nullable=False
    )
    image_id = db.Column(db.Integer, db.ForeignKey("images.id"), nullable=True)
    sort = db.Column(db.Integer, nullable=False, default=0)
    description = db.Column(db.Text)
    photo_date = db.Column(db.Date, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    volume = db.relationship("Volume", back_populates="images")
    image = db.relationship("Image")
