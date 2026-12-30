from __future__ import annotations

import io
from datetime import timedelta

from PIL import Image as PILImage

from app.extensions import db
from app.models.account import PasswordReset
from app.models.album import Volume, VolumeImage
from app.models.image import Image, ImageRef
from app.models.user import User
from app.utils.time import utcnow


def _approve(app, email: str) -> int:
    with app.app_context():
        user = User.query.filter_by(email=email).first()
        user.status = "approved"
        db.session.commit()
        return user.id


def _make_image(color) -> bytes:
    buffer = io.BytesIO()
    PILImage.new("RGB", (120, 120), color).save(buffer, "PNG")
    return buffer.getvalue()


def _upload_avatar(client, color=(10, 120, 200)) -> str:
    response = client.post(
        "/api/v1/images/upload",
        data={
            "file": (io.BytesIO(_make_image(color)), "avatar.png"),
            "purpose": "avatar",
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 200
    return response.get_json()["data"]["hash"]


def test_profile_avatar_requires_approval_and_archives_to_guest_volume(client, app, guest):
    email, _ = guest

    pending = client.patch("/api/v1/auth/me", json={"bio": "等待审核"})
    assert pending.status_code == 200
    assert pending.get_json()["data"]["bio"] == "等待审核"

    blocked = client.post(
        "/api/v1/images/upload",
        data={
            "file": (io.BytesIO(_make_image((120, 120, 120))), "avatar.png"),
            "purpose": "avatar",
        },
        content_type="multipart/form-data",
    )
    assert blocked.status_code == 403

    blocked_hash = client.patch(
        "/api/v1/auth/me", json={"avatar_hash": "a" * 64}
    )
    assert blocked_hash.status_code == 403

    user_id = _approve(app, email)

    wrong_purpose = client.post(
        "/api/v1/images/upload",
        data={
            "file": (io.BytesIO(_make_image((20, 20, 20))), "content.png"),
            "purpose": "content",
        },
        content_type="multipart/form-data",
    )
    assert wrong_purpose.status_code == 403

    first_hash = _upload_avatar(client, (10, 120, 200))
    updated = client.patch(
        "/api/v1/auth/me",
        json={
            "nickname": "新昵称",
            "bio": "热爱记录",
            "homepage": "https://guest.test",
            "avatar_hash": first_hash,
        },
    )
    assert updated.status_code == 200
    data = updated.get_json()["data"]
    assert data["nickname"] == "新昵称"
    assert data["bio"] == "热爱记录"
    assert data["homepage"] == "https://guest.test"
    assert data["avatar_url"] and data["avatar_url"].endswith(f"{first_hash}.png")

    with app.app_context():
        volume = Volume.query.filter_by(name="游客头像卷").first()
        image = Image.query.filter_by(hash=first_hash).first()
        assert volume is not None and image is not None
        assert (
            VolumeImage.query.filter_by(volume_id=volume.id, image_id=image.id).first()
            is not None
        )
        refs = ImageRef.query.filter_by(
            ref_type="user", ref_id=user_id, slot="avatar"
        ).all()
        assert len(refs) == 1 and refs[0].image_id == image.id

    second_hash = _upload_avatar(client, (200, 80, 20))
    changed = client.patch("/api/v1/auth/me", json={"avatar_hash": second_hash})
    assert changed.status_code == 200

    with app.app_context():
        refs = ImageRef.query.filter_by(
            ref_type="user", ref_id=user_id, slot="avatar"
        ).all()
        second = Image.query.filter_by(hash=second_hash).first()
        assert len(refs) == 1 and refs[0].image_id == second.id

    cleared = client.patch("/api/v1/auth/me", json={"avatar_hash": None})
    assert cleared.status_code == 200
    assert cleared.get_json()["data"]["avatar_url"] is None
    with app.app_context():
        assert (
            ImageRef.query.filter_by(
                ref_type="user", ref_id=user_id, slot="avatar"
            ).count()
            == 0
        )


def test_anonymous_upload_requires_login(client):
    response = client.post(
        "/api/v1/images/upload",
        data={
            "file": (io.BytesIO(_make_image((1, 2, 3))), "avatar.png"),
            "purpose": "avatar",
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 401


def test_reset_request_hides_unknown_email_and_token_is_single_use(client, app, guest):
    email, password = guest

    unknown = client.post(
        "/api/v1/auth/password/reset/request", json={"email": "nobody@test.local"}
    )
    assert unknown.status_code == 200
    assert unknown.get_json()["data"]["sent"] is True
    assert unknown.get_json()["data"].get("debug_token") is None

    requested = client.post(
        "/api/v1/auth/password/reset/request", json={"email": email}
    )
    assert requested.status_code == 200
    token = requested.get_json()["data"]["debug_token"]
    assert token

    with app.app_context():
        expired = PasswordReset.query.filter(PasswordReset.used_at.is_(None)).all()
        for row in expired:
            row.expires_at = utcnow() - timedelta(seconds=1)
        db.session.commit()
    expired_result = client.post(
        "/api/v1/auth/password/reset/confirm",
        json={"token": token, "new_password": "ValidPass@123"},
    )
    assert expired_result.status_code == 422

    fresh = client.post(
        "/api/v1/auth/password/reset/request", json={"email": email}
    )
    token = fresh.get_json()["data"]["debug_token"]
    assert token

    short = client.post(
        "/api/v1/auth/password/reset/confirm",
        json={"token": token, "new_password": "short"},
    )
    assert short.status_code == 422

    bad_token = client.post(
        "/api/v1/auth/password/reset/confirm",
        json={"token": "invalid-token", "new_password": "ValidPass@123"},
    )
    assert bad_token.status_code == 422

    confirmed = client.post(
        "/api/v1/auth/password/reset/confirm",
        json={"token": token, "new_password": "ValidPass@123"},
    )
    assert confirmed.status_code == 200

    reused = client.post(
        "/api/v1/auth/password/reset/confirm",
        json={"token": token, "new_password": "Another@123"},
    )
    assert reused.status_code == 422

    client.post("/api/v1/auth/logout")
    old_login = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert old_login.status_code == 401
    new_login = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "ValidPass@123"}
    )
    assert new_login.status_code == 200
