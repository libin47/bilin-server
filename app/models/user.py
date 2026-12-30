from __future__ import annotations

from app.extensions import db
from app.utils.time import utcnow


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    role = db.Column(db.String(16), nullable=False, default="guest", index=True)
    username = db.Column(db.String(64))
    email = db.Column(db.String(255), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    nickname = db.Column(db.String(64), nullable=False)
    avatar_hash = db.Column(db.String(64))
    bio = db.Column(db.Text)
    homepage = db.Column(db.String(255))
    status = db.Column(db.String(16), nullable=False, default="pending", index=True)
    email_verified_at = db.Column(db.DateTime)
    last_login_at = db.Column(db.DateTime)
    fail_count = db.Column(db.Integer, nullable=False, default=0)
    locked_until = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    socials = db.relationship(
        "UserSocial",
        back_populates="user",
        cascade="all, delete-orphan",
        order_by="UserSocial.sort",
        lazy="selectin",
    )
    mottos = db.relationship(
        "OwnerMotto",
        back_populates="user",
        cascade="all, delete-orphan",
        order_by="OwnerMotto.sort",
        lazy="selectin",
    )

    def to_dict(self, image_url) -> dict:
        return {
            "id": self.id,
            "role": self.role,
            "username": self.username,
            "email": self.email,
            "nickname": self.nickname,
            "avatar_url": image_url(self.avatar_hash) if self.avatar_hash else None,
            "bio": self.bio,
            "homepage": self.homepage,
            "status": self.status,
            "socials": [
                {"platform": item.platform, "value": item.value}
                for item in self.socials
            ],
            "mottos": [item.content for item in self.mottos],
        }


class UserSocial(db.Model):
    __tablename__ = "user_socials"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    platform = db.Column(db.String(32), nullable=False)
    value = db.Column(db.String(255), nullable=False)
    sort = db.Column(db.Integer, nullable=False, default=0)

    user = db.relationship("User", back_populates="socials")


class OwnerMotto(db.Model):
    __tablename__ = "owner_mottos"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    content = db.Column(db.Text, nullable=False)
    sort = db.Column(db.Integer, nullable=False, default=0)

    user = db.relationship("User", back_populates="mottos")
