from __future__ import annotations

from app.extensions import db
from app.utils.time import utcnow

COMMENT_STATUSES = ("unread", "read", "spam")
TARGET_TYPES = ("blog", "volume", "game", "page", "footprint")


class Comment(db.Model):
    __tablename__ = "comments"
    __table_args__ = (
        db.Index("ix_comments_target_time", "target_type", "target_id", "created_at"),
        db.Index("ix_comments_status_time", "status", "created_at"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), index=True)
    nickname = db.Column(db.String(64), nullable=False)
    email = db.Column(db.String(255), nullable=False)
    website = db.Column(db.String(255))
    content = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(16), nullable=False, default="unread", index=True)
    target_type = db.Column(db.String(16), nullable=False)
    target_id = db.Column(db.Integer, nullable=False)
    ip = db.Column(db.String(64))
    region = db.Column(db.String(64))
    ua = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    replies = db.relationship(
        "Reply",
        back_populates="comment",
        cascade="all, delete-orphan",
        order_by="Reply.id",
    )


class Reply(db.Model):
    __tablename__ = "replies"
    __table_args__ = (db.Index("ix_replies_status_time", "status", "created_at"),)

    id = db.Column(db.Integer, primary_key=True)
    comment_id = db.Column(
        db.Integer, db.ForeignKey("comments.id", ondelete="CASCADE"), nullable=False
    )
    parent_reply_id = db.Column(db.Integer, db.ForeignKey("replies.id"))
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), index=True)
    nickname = db.Column(db.String(64), nullable=False)
    email = db.Column(db.String(255), nullable=False)
    website = db.Column(db.String(255))
    content = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(16), nullable=False, default="unread", index=True)
    ip = db.Column(db.String(64))
    region = db.Column(db.String(64))
    ua = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    comment = db.relationship("Comment", back_populates="replies")
