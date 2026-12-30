from __future__ import annotations

from app.extensions import db
from app.utils.time import utcnow


class BlogCategory(db.Model):
    __tablename__ = "blog_categories"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, unique=True)
    cover_hash = db.Column(db.String(64))
    style = db.Column(db.JSON)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    blogs = db.relationship("Blog", back_populates="category", lazy="selectin")


class Blog(db.Model):
    __tablename__ = "blogs"
    __table_args__ = (db.Index("ix_blogs_category_time", "category_id", "created_at"),)

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    category_id = db.Column(
        db.Integer, db.ForeignKey("blog_categories.id"), nullable=False, index=True
    )
    content_md = db.Column(db.Text, nullable=False, default="")
    weather = db.Column(db.String(32))
    mood = db.Column(db.String(32))
    footprint_id = db.Column(db.Integer)
    views = db.Column(db.Integer, nullable=False, default=0)
    access_type = db.Column(db.String(16), nullable=False, default="public")
    access_payload = db.Column(db.JSON)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    category = db.relationship("BlogCategory", back_populates="blogs")


class Page(db.Model):
    __tablename__ = "pages"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    path = db.Column(db.String(120), nullable=False, unique=True, index=True)
    content_md = db.Column(db.Text, nullable=False, default="")
    sort = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
