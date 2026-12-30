from __future__ import annotations

import re

from app.extensions import db
from app.models.friend import Friend
from app.models.image import Image, ImageRef
from app.services.gallery import archive_image
from app.services.images import image_url, resolve_image_hash
from app.utils.errors import ApiError
from app.utils.time import iso

FRIEND_VOLUME = "友链卷"
FRIEND_STATES = ("applying", "active", "disabled", "rejected")
HTTP_URL_RE = re.compile(r"^https?://", re.IGNORECASE)


def validate_status(value: str | None, default: str = "applying") -> str:
    status = (value or default).strip().lower()
    if status not in FRIEND_STATES:
        raise ApiError(422, "友链状态不正确")
    return status


def normalize_url(value: str | None) -> str:
    url = (value or "").strip()
    if not url:
        raise ApiError(422, "请填写友链地址")
    if not HTTP_URL_RE.match(url):
        raise ApiError(422, "友链地址需以 http:// 或 https:// 开头")
    return url[:500]


def normalize_avatar_link(value: str | None) -> str | None:
    link = (value or "").strip()
    if not link:
        return None
    if not HTTP_URL_RE.match(link):
        raise ApiError(422, "头像地址需以 http:// 或 https:// 开头")
    return link[:500]


def _ensure_image(digest: str | None) -> str:
    return resolve_image_hash(digest, "头像")


def _sync_avatar(friend: Friend, digest: str | None) -> None:
    ImageRef.query.filter_by(ref_type="friend", ref_id=friend.id, slot="avatar").delete(
        synchronize_session=False
    )
    if digest:
        archive_image(
            digest, FRIEND_VOLUME, ref_type="friend", ref_id=friend.id, slot="avatar"
        )


def friend_payload(friend: Friend, *, admin: bool = False) -> dict:
    payload = {
        "id": friend.id,
        "nickname": friend.nickname,
        "avatar_url": image_url(friend.avatar_hash) or friend.avatar_external,
        "url": friend.url,
        "description": friend.description,
        "email": friend.email,
        "status": friend.status,
        "created_at": iso(friend.created_at),
        "updated_at": iso(friend.updated_at),
    }
    if admin:
        payload["avatar_hash"] = friend.avatar_hash
        payload["avatar_external"] = friend.avatar_external
    return payload


def active_friends() -> list[Friend]:
    return (
        Friend.query.filter_by(status="active")
        .order_by(Friend.id.desc())
        .all()
    )


def admin_friends(status: str = "all") -> list[Friend]:
    stmt = Friend.query
    if status in FRIEND_STATES:
        stmt = stmt.filter(Friend.status == status)
    return stmt.order_by(Friend.id.desc()).all()


def apply_friend(payload: dict) -> Friend:
    nickname = (payload.get("nickname") or "").strip()
    if not nickname:
        raise ApiError(422, "请填写昵称")
    url = normalize_url(payload.get("url"))
    duplicate = Friend.query.filter_by(status="applying", url=url).first()
    if duplicate is not None:
        raise ApiError(409, "该站点已有待审核的友链申请")

    digest = _ensure_image((payload.get("avatar_hash") or "").strip()) or None
    friend = Friend(
        nickname=nickname[:64],
        url=url,
        avatar_hash=digest,
        avatar_external=normalize_avatar_link(payload.get("avatar_url")),
        description=(payload.get("description") or "").strip() or None,
        email=(payload.get("email") or "").strip().lower() or None,
        status="applying",
    )
    db.session.add(friend)
    db.session.flush()
    _sync_avatar(friend, friend.avatar_hash)
    db.session.commit()
    return friend


def create_friend(payload: dict) -> Friend:
    nickname = (payload.get("nickname") or "").strip()
    if not nickname:
        raise ApiError(422, "请填写昵称")
    url = normalize_url(payload.get("url"))
    digest = _ensure_image((payload.get("avatar_hash") or "").strip()) or None
    friend = Friend(
        nickname=nickname[:64],
        url=url,
        avatar_hash=digest,
        avatar_external=normalize_avatar_link(payload.get("avatar_url")),
        description=(payload.get("description") or "").strip() or None,
        email=(payload.get("email") or "").strip().lower() or None,
        status=validate_status(payload.get("status"), "active"),
    )
    db.session.add(friend)
    db.session.flush()
    _sync_avatar(friend, friend.avatar_hash)
    db.session.commit()
    return friend


def update_friend(friend: Friend, payload: dict) -> Friend:
    if "nickname" in payload:
        nickname = (payload.get("nickname") or "").strip()
        if not nickname:
            raise ApiError(422, "请填写昵称")
        friend.nickname = nickname[:64]
    if "url" in payload:
        friend.url = normalize_url(payload.get("url"))
    if "description" in payload:
        friend.description = (payload.get("description") or "").strip() or None
    if "email" in payload:
        friend.email = (payload.get("email") or "").strip().lower() or None
    if "avatar_url" in payload:
        friend.avatar_external = normalize_avatar_link(payload.get("avatar_url"))
    if "avatar_hash" in payload:
        digest = _ensure_image((payload.get("avatar_hash") or "").strip()) or None
        friend.avatar_hash = digest
        _sync_avatar(friend, digest)
    if "status" in payload:
        friend.status = validate_status(payload.get("status"))
    db.session.commit()
    return friend


def set_friend_status(friend: Friend, status: str) -> Friend:
    friend.status = validate_status(status)
    db.session.commit()
    return friend


def delete_friend(friend: Friend) -> None:
    """删除友链记录：保留友链卷中的图片文件。"""
    ImageRef.query.filter_by(ref_type="friend", ref_id=friend.id).delete(
        synchronize_session=False
    )
    db.session.delete(friend)
    db.session.commit()
