from __future__ import annotations

from app.extensions import db
from app.utils.time import utcnow


class Trip(db.Model):
    __tablename__ = "trips"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=False, default="")
    start_date = db.Column(db.Date)
    end_date = db.Column(db.Date)
    cover_hash = db.Column(db.String(64))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    footprints = db.relationship(
        "Footprint",
        back_populates="trip",
        order_by="Footprint.sort, Footprint.id",
        lazy="selectin",
    )


class Footprint(db.Model):
    __tablename__ = "footprints"
    __table_args__ = (db.Index("ix_footprints_trip_sort", "trip_id", "sort"),)

    id = db.Column(db.Integer, primary_key=True)
    trip_id = db.Column(
        db.Integer, db.ForeignKey("trips.id"), nullable=False, index=True
    )
    type = db.Column(db.String(16), nullable=False, default="travel")
    arrive_date = db.Column(db.Date, nullable=False)
    leave_date = db.Column(db.Date)
    city = db.Column(db.String(120), nullable=False)
    district = db.Column(db.String(120))
    adcode = db.Column(db.String(12))
    lat = db.Column(db.Float)
    lng = db.Column(db.Float)
    tile_name = db.Column(db.String(120))
    title = db.Column(db.String(200))
    description = db.Column(db.Text, nullable=False, default="")
    cover_hash = db.Column(db.String(64))
    sort = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    trip = db.relationship("Trip", back_populates="footprints")
