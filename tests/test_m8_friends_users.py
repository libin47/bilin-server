from __future__ import annotations

import io

from PIL import Image as PILImage

from app.extensions import db
from app.models.album import Volume, VolumeImage
from app.models.friend import Friend
from app.models.image import Image, ImageRef
from app.models.user import User
from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD


def admin_login(client):
    response = client.post(
        "/api/v1/admin/auth/login",
        json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
    )
    assert response.status_code == 200


def register(client, email, nickname="游客", password="Guest@12345", **extra):
    response = client.post(
        "/api/v1/auth/email/code", json={"email": email, "purpose": "register"}
    )
    code = response.get_json()["data"]["debug_code"]
    payload = {
        "email": email,
        "password": password,
        "code": code,
        "nickname": nickname,
        **extra,
    }
    return client.post("/api/v1/auth/register", json=payload)


def make_image(color=(40, 80, 120)) -> bytes:
    buffer = io.BytesIO()
    PILImage.new("RGB", (120, 120), color).save(buffer, "JPEG")
    return buffer.getvalue()


def upload_avatar(client):
    response = client.post(
        "/api/v1/images/upload",
        data={
            "file": (io.BytesIO(make_image()), "friend.jpg"),
            "purpose": "content",
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 200
    return response.get_json()["data"]


def test_friend_apply_review_and_visibility(client):
    applied = client.post(
        "/api/v1/friends/apply",
        json={
            "nickname": "山风",
            "url": "https://shan.example.com",
            "description": "写山与风的博客",
            "email": "shan@demo.local",
        },
    )
    assert applied.status_code == 201
    friend = applied.get_json()["data"]
    assert friend["status"] == "applying"
    assert friend["avatar_url"] is None

    duplicate = client.post(
        "/api/v1/friends/apply",
        json={"nickname": "山风2", "url": "https://shan.example.com"},
    )
    assert duplicate.status_code == 409

    assert client.get("/api/v1/friends").get_json()["data"] == []

    admin_login(client)
    applying = client.get("/api/v1/admin/friends?status=applying").get_json()["data"]
    assert [row["id"] for row in applying["items"]] == [friend["id"]]

    approved = client.post(f"/api/v1/admin/friends/{friend['id']}/approve")
    assert approved.status_code == 200
    assert approved.get_json()["data"]["status"] == "active"

    public = client.get("/api/v1/friends").get_json()["data"]
    assert [(row["nickname"], row["url"]) for row in public] == [
        ("山风", "https://shan.example.com")
    ]

    disabled = client.patch(
        f"/api/v1/admin/friends/{friend['id']}", json={"status": "disabled"}
    )
    assert disabled.status_code == 200
    assert client.get("/api/v1/friends").get_json()["data"] == []

    rejected_apply = client.post(
        "/api/v1/friends/apply",
        json={"nickname": "海边", "url": "https://sea.example.com"},
    ).get_json()["data"]
    rejected = client.post(f"/api/v1/admin/friends/{rejected_apply['id']}/reject")
    assert rejected.get_json()["data"]["status"] == "rejected"

    removed = client.delete(f"/api/v1/admin/friends/{friend['id']}")
    assert removed.status_code == 200
    remaining = client.get("/api/v1/admin/friends").get_json()["data"]["items"]
    assert [(row["id"], row["status"]) for row in remaining] == [
        (rejected_apply["id"], "rejected")
    ]

    invalid = client.post(
        "/api/v1/friends/apply", json={"nickname": "无协议", "url": "ftp://x.example"}
    )
    assert invalid.status_code == 422


def test_friend_avatar_archive_and_delete(app, client):
    admin_login(client)
    image = upload_avatar(client)
    created = client.post(
        "/api/v1/admin/friends",
        json={
            "nickname": "林间",
            "url": "https://forest.example.com",
            "description": "树与鸟",
            "avatar_hash": image["hash"],
        },
    )
    assert created.status_code == 201
    friend = created.get_json()["data"]
    assert friend["status"] == "active"
    assert friend["avatar_url"].startswith("http://img.test/")

    with app.app_context():
        volume = Volume.query.filter_by(name="友链卷").first()
        assert volume is not None
        assert VolumeImage.query.filter_by(volume_id=volume.id).count() == 1
        assert (
            ImageRef.query.filter_by(
                ref_type="friend", ref_id=friend["id"], slot="avatar"
            ).count()
            == 1
        )

    assert client.delete(f"/api/v1/admin/friends/{friend['id']}").status_code == 200
    with app.app_context():
        volume = Volume.query.filter_by(name="友链卷").first()
        assert VolumeImage.query.filter_by(volume_id=volume.id).count() == 1
        assert Image.query.filter_by(hash=image["hash"]).first() is not None
        assert Friend.query.count() == 0

    external = client.post(
        "/api/v1/friends/apply",
        json={
            "nickname": "云端",
            "url": "https://cloud.example.com",
            "avatar_url": "https://cdn.example.com/a.png",
        },
    ).get_json()["data"]
    assert external["avatar_url"] == "https://cdn.example.com/a.png"
    assert external["status"] == "applying"


def test_register_auto_friend_application(client):
    response = register(
        client,
        "walker@test.local",
        nickname="远行客",
        homepage="https://walk.example.com",
        bio="走过很多路",
        apply_friend=True,
    )
    assert response.status_code == 201
    user = response.get_json()["data"]
    assert user["homepage"] == "https://walk.example.com"
    assert user["status"] == "pending"

    admin_login(client)
    applying = client.get("/api/v1/admin/friends?status=applying").get_json()["data"]
    assert [(row["nickname"], row["url"], row["email"]) for row in applying["items"]] == [
        ("远行客", "https://walk.example.com", "walker@test.local")
    ]
    assert client.get("/api/v1/friends").get_json()["data"] == []

    response = register(
        client,
        "quiet@test.local",
        nickname="安静",
        homepage="https://quiet.example.com",
        apply_friend=False,
    )
    assert response.status_code == 201
    assert client.get("/api/v1/admin/friends?status=applying").get_json()["data"][
        "items"
    ][0]["nickname"] == "远行客"


def test_user_review_edit_and_delete(app, client):
    response = register(
        client, "pending@test.local", nickname="待审君", homepage="https://p.example.com"
    )
    assert response.status_code == 201
    pending_user = response.get_json()["data"]

    with app.app_context():
        assert User.query.filter_by(email="pending@test.local").first().status == "pending"
        owner_id = User.query.filter_by(role="owner").first().id

    admin_login(client)
    pending = client.get("/api/v1/admin/users?tab=pending").get_json()["data"]
    assert [row["id"] for row in pending["items"]] == [pending_user["id"]]

    approved = client.post(f"/api/v1/admin/users/{pending_user['id']}/approve")
    assert approved.status_code == 200
    assert approved.get_json()["data"]["status"] == "approved"
    assert client.get("/api/v1/admin/users?tab=pending").get_json()["data"]["total"] == 0

    approved_list = client.get("/api/v1/admin/users?tab=approved").get_json()["data"]
    assert [row["email"] for row in approved_list["items"]] == ["pending@test.local"]

    updated = client.patch(
        f"/api/v1/admin/users/{pending_user['id']}",
        json={"nickname": "已审君", "bio": "你好", "status": "disabled"},
    )
    assert updated.status_code == 200
    assert updated.get_json()["data"]["nickname"] == "已审君"
    assert updated.get_json()["data"]["status"] == "disabled"

    conflict = client.patch(
        f"/api/v1/admin/users/{pending_user['id']}", json={"email": OWNER_EMAIL}
    )
    assert conflict.status_code == 409

    blocked_login = client.post(
        "/api/v1/auth/login",
        json={"email": "pending@test.local", "password": "Guest@12345"},
    )
    assert blocked_login.status_code == 403

    assert client.delete(f"/api/v1/admin/users/{owner_id}").status_code == 403
    assert client.delete(f"/api/v1/admin/users/{pending_user['id']}").status_code == 200
    assert client.get("/api/v1/admin/users?tab=approved").get_json()["data"]["total"] == 0

    rejected = register(client, "reject@test.local", nickname="被拒")
    rejected_id = rejected.get_json()["data"]["id"]
    body = client.post(f"/api/v1/admin/users/{rejected_id}/reject").get_json()["data"]
    assert body["status"] == "rejected"
    assert client.post(
        "/api/v1/auth/login",
        json={"email": "reject@test.local", "password": "Guest@12345"},
    ).status_code == 403


def test_pending_user_cannot_upload_avatar(client):
    response = register(client, "noavatar@test.local", nickname="未审核")
    assert response.status_code == 201
    uploaded = client.post(
        "/api/v1/images/upload",
        data={
            "file": (io.BytesIO(make_image()), "avatar.jpg"),
            "purpose": "avatar",
        },
        content_type="multipart/form-data",
    )
    assert uploaded.status_code == 403
    with client.application.app_context():
        assert db.session.get(User, response.get_json()["data"]["id"]).avatar_hash is None
