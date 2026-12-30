from __future__ import annotations

import hashlib
import io
from pathlib import Path

import pytest
from PIL import Image as PILImage

from app.extensions import db
from app.models.album import Album, Volume, VolumeImage
from app.models.content import Blog, BlogCategory
from app.models.game import Game
from app.models.image import Image
from app.models.user import User
from app.utils.auth import hash_password
from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD

USER_PASSWORD = "Test@12345"
QUESTION_PAYLOAD = {"question": "守望什么？", "answers": ["麦田", "field"]}
ROLES = ("guest", "pending", "approved_other", "approved_allowed", "owner")

EXPECTED_MATRIX = {
    "public": {
        "guest": (200, True, "public"),
        "pending": (200, True, "public"),
        "approved_other": (200, True, "public"),
        "approved_allowed": (200, True, "public"),
        "owner": (200, True, "owner"),
    },
    "hidden": {
        "guest": (404, False, None),
        "pending": (404, False, None),
        "approved_other": (404, False, None),
        "approved_allowed": (404, False, None),
        "owner": (200, True, "owner"),
    },
    "question": {
        "guest": (200, False, "answer_required"),
        "pending": (200, False, "answer_required"),
        "approved_other": (200, False, "answer_required"),
        "approved_allowed": (200, False, "answer_required"),
        "owner": (200, True, "owner"),
    },
    "login": {
        "guest": (200, False, "login_required"),
        "pending": (200, True, "logged_in"),
        "approved_other": (200, True, "logged_in"),
        "approved_allowed": (200, True, "logged_in"),
        "owner": (200, True, "owner"),
    },
    "verified": {
        "guest": (200, False, "login_required"),
        "pending": (200, False, "verified_required"),
        "approved_other": (200, True, "verified"),
        "approved_allowed": (200, True, "verified"),
        "owner": (200, True, "owner"),
    },
    "specified": {
        "guest": (200, False, "login_required"),
        "pending": (200, False, "verified_required"),
        "approved_other": (200, False, "not_allowed"),
        "approved_allowed": (200, True, "specified"),
        "owner": (200, True, "owner"),
    },
}


def _make_user(app, email: str, status: str) -> int:
    with app.app_context():
        user = User(
            role="user",
            email=email,
            password_hash=hash_password(USER_PASSWORD),
            nickname=email.split("@")[0],
            status=status,
        )
        db.session.add(user)
        db.session.commit()
        return user.id


def _front_client(app, email: str, password: str = USER_PASSWORD):
    client = app.test_client()
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert response.status_code == 200
    return client


def _admin_client(app):
    client = app.test_client()
    response = client.post(
        "/api/v1/admin/auth/login",
        json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
    )
    assert response.status_code == 200
    return client


def _png_bytes(size: tuple[int, int] = (16, 16), fmt: str = "PNG") -> bytes:
    buffer = io.BytesIO()
    PILImage.new("RGB", size, (120, 80, 200)).save(buffer, format=fmt)
    return buffer.getvalue()


@pytest.fixture()
def role_clients(app):
    allowed_id = _make_user(app, "allowed@test.local", "approved")
    _make_user(app, "other@test.local", "approved")
    _make_user(app, "pending@test.local", "pending")
    clients = {
        "guest": app.test_client(),
        "pending": _front_client(app, "pending@test.local"),
        "approved_other": _front_client(app, "other@test.local"),
        "approved_allowed": _front_client(app, "allowed@test.local"),
        "owner": _front_client(app, OWNER_EMAIL, OWNER_PASSWORD),
    }
    return clients, allowed_id


@pytest.mark.parametrize("kind", ["blog", "volume"])
def test_permission_matrix(app, role_clients, kind):
    clients, allowed_id = role_clients
    payloads = {
        "public": None,
        "hidden": None,
        "question": QUESTION_PAYLOAD,
        "login": None,
        "verified": None,
        "specified": {"user_ids": [allowed_id]},
    }
    with app.app_context():
        category = BlogCategory(name="矩阵分类")
        album = Album(name="矩阵相册")
        db.session.add_all([category, album])
        db.session.flush()
        image = Image(
            hash=hashlib.sha256(b"matrix").hexdigest(),
            ext="jpg",
            mime="image/jpeg",
            size=6,
            width=1,
            height=1,
        )
        db.session.add(image)
        db.session.flush()
        content_ids: dict[str, int] = {}
        if kind == "blog":
            for access_type, payload in payloads.items():
                blog = Blog(
                    title=f"矩阵-{access_type}",
                    category_id=category.id,
                    content_md=f"正文-{access_type}",
                    access_type=access_type,
                    access_payload=payload,
                )
                db.session.add(blog)
                db.session.flush()
                content_ids[access_type] = blog.id
        else:
            for access_type, payload in payloads.items():
                volume = Volume(
                    album_id=album.id,
                    name=f"矩阵卷-{access_type}",
                    access_type=access_type,
                    access_payload=payload,
                )
                db.session.add(volume)
                db.session.flush()
                db.session.add(VolumeImage(volume_id=volume.id, image_id=image.id))
                content_ids[access_type] = volume.id
        db.session.commit()

    for access_type, role_expectations in EXPECTED_MATRIX.items():
        content_id = content_ids[access_type]
        url = (
            f"/api/v1/blogs/{content_id}"
            if kind == "blog"
            else f"/api/v1/volumes/{content_id}"
        )
        for role in ROLES:
            status, granted, reason = role_expectations[role]
            response = clients[role].get(url)
            assert response.status_code == status, f"{kind} {access_type} {role}"
            body = response.get_json()
            if status == 404:
                assert body["code"] == 404
                continue
            data = body["data"]
            access = data["access"]
            assert access["granted"] is granted, f"{kind} {access_type} {role}"
            assert access["reason"] == reason, f"{kind} {access_type} {role}"
            assert "answers" not in access and "user_ids" not in access
            if kind == "blog":
                if granted:
                    assert data["content_md"] == f"正文-{access_type}"
                else:
                    assert data["content_md"] is None
                    assert data["restricted"] is True
            else:
                assert (len(data["items"]) == 1) is granted


def test_question_unlock_scoped_to_content_of_both_types(app, client):
    with app.app_context():
        category = BlogCategory(name="答题分类")
        album = Album(name="答题相册")
        db.session.add_all([category, album])
        db.session.flush()
        first = Blog(
            title="答题甲",
            category_id=category.id,
            content_md="甲正文",
            access_type="question",
            access_payload=QUESTION_PAYLOAD,
        )
        second = Blog(
            title="答题乙",
            category_id=category.id,
            content_md="乙正文",
            access_type="question",
            access_payload=QUESTION_PAYLOAD,
        )
        volume = Volume(
            album_id=album.id,
            name="答题卷",
            access_type="question",
            access_payload=QUESTION_PAYLOAD,
        )
        db.session.add_all([first, second, volume])
        db.session.commit()
        ids = (first.id, second.id, volume.id)

    wrong = client.post(
        "/api/v1/access/unlock",
        json={"content_type": "blog", "content_id": ids[0], "answer": "错误"},
    )
    assert wrong.get_json()["data"]["granted"] is False
    right = client.post(
        "/api/v1/access/unlock",
        json={"content_type": "blog", "content_id": ids[0], "answer": " 麦田 "},
    )
    assert right.get_json()["data"]["granted"] is True
    assert client.get(f"/api/v1/blogs/{ids[0]}").get_json()["data"]["access"]["granted"] is True
    assert client.get(f"/api/v1/blogs/{ids[1]}").get_json()["data"]["access"]["granted"] is False
    assert client.get(f"/api/v1/volumes/{ids[2]}").get_json()["data"]["access"]["granted"] is False

    unlock_volume = client.post(
        "/api/v1/access/unlock",
        json={"content_type": "volume", "content_id": ids[2], "answer": "field"},
    )
    assert unlock_volume.get_json()["data"]["granted"] is True
    assert client.get(f"/api/v1/volumes/{ids[2]}").get_json()["data"]["access"]["granted"] is True


def test_hidden_content_excluded_from_public_lists_and_counts(app, role_clients):
    clients, _ = role_clients
    guest = clients["guest"]
    owner = clients["owner"]
    with app.app_context():
        category = BlogCategory(name="秘密分类")
        album = Album(name="秘密相册")
        system_album = Album(name="秘密系统册", is_system=True)
        db.session.add_all([category, album, system_album])
        db.session.flush()
        public_blog = Blog(
            title="公开", category_id=category.id, content_md="公开", access_type="public"
        )
        hidden_blog = Blog(
            title="秘密隐藏博文",
            category_id=category.id,
            content_md="秘密隐藏内容",
            access_type="hidden",
        )
        public_volume = Volume(album_id=album.id, name="公开卷", access_type="public")
        hidden_volume = Volume(
            album_id=album.id, name="秘密隐藏卷", access_type="hidden"
        )
        db.session.add_all([public_blog, hidden_blog, public_volume, hidden_volume])
        db.session.commit()
        ids = {
            "category": category.id,
            "album": album.id,
            "system_album": system_album.id,
        }

    categories = guest.get("/api/v1/blog/categories").get_json()["data"]
    target = next(item for item in categories if item["id"] == ids["category"])
    assert target["blog_count"] == 1
    owner_categories = owner.get("/api/v1/blog/categories").get_json()["data"]
    owner_target = next(item for item in owner_categories if item["id"] == ids["category"])
    assert owner_target["blog_count"] == 2

    guest_stats = guest.get("/api/v1/blogs/stats").get_json()["data"]
    owner_stats = owner.get("/api/v1/blogs/stats").get_json()["data"]
    assert guest_stats["total"] == 1 and owner_stats["total"] == 2
    guest_category_stat = next(
        item for item in guest_stats["by_category"] if item["key"] == str(ids["category"])
    )
    assert guest_category_stat["count"] == 1

    guest_albums = guest.get("/api/v1/albums").get_json()["data"]
    guest_album = next(item for item in guest_albums if item["id"] == ids["album"])
    assert guest_album["volume_count"] == 1
    owner_albums = owner.get("/api/v1/albums").get_json()["data"]
    owner_album = next(item for item in owner_albums if item["id"] == ids["album"])
    assert owner_album["volume_count"] == 2

    guest_detail = guest.get(f"/api/v1/albums/{ids['album']}").get_json()["data"]
    assert [item["name"] for item in guest_detail["volumes"]] == ["公开卷"]
    owner_detail = owner.get(f"/api/v1/albums/{ids['album']}").get_json()["data"]
    assert sorted(item["name"] for item in owner_detail["volumes"]) == ["公开卷", "秘密隐藏卷"]

    guest_category = guest.get(f"/api/v1/blog/categories/{ids['category']}").get_json()["data"]
    assert [item["title"] for item in guest_category["blogs"]] == ["公开"]
    owner_category = owner.get(f"/api/v1/blog/categories/{ids['category']}").get_json()["data"]
    assert sorted(item["title"] for item in owner_category["blogs"]) == ["公开", "秘密隐藏博文"]

    guest_search = guest.get("/api/v1/search?q=秘密").get_json()["data"]
    guest_titles = [item["title"] for group in guest_search["groups"] for item in group["items"]]
    assert "秘密隐藏博文" not in guest_titles
    assert "秘密隐藏卷" not in guest_titles
    assert "秘密系统册" not in guest_titles

    owner_search = owner.get("/api/v1/search?q=秘密").get_json()["data"]
    owner_titles = [item["title"] for group in owner_search["groups"] for item in group["items"]]
    assert "秘密隐藏博文" in owner_titles
    assert "秘密隐藏卷" in owner_titles
    assert "秘密系统册" not in owner_titles


def _upload(client, payload: bytes, filename: str = "photo.png", purpose: str = "content"):
    return client.post(
        "/api/v1/images/upload",
        data={"file": (io.BytesIO(payload), filename), "purpose": purpose},
        content_type="multipart/form-data",
    )


def test_upload_security_validation_and_ownership(app, monkeypatch):
    admin = _admin_client(app)
    root = Path(app.config["IMAGE_ROOT"])

    fake = _upload(admin, b"this is not an image", "fake.jpg")
    assert fake.status_code == 422
    assert "无法识别" in fake.get_json()["message"]

    svg = _upload(admin, b'<svg xmlns="http://www.w3.org/2000/svg"></svg>', "x.svg")
    assert svg.status_code == 422

    bmp = _upload(admin, _png_bytes(fmt="BMP"), "x.bmp")
    assert bmp.status_code == 422
    assert "不支持" in bmp.get_json()["message"]

    assert _upload(admin, b"", "empty.png").status_code == 422
    missing = admin.post(
        "/api/v1/images/upload", data={"purpose": "content"}, content_type="multipart/form-data"
    )
    assert missing.status_code == 422
    assert not [item for item in root.rglob("*") if item.is_file()]

    png = _png_bytes()
    traversal = _upload(admin, png, "../../evil.jpg")
    assert traversal.status_code == 200
    image = traversal.get_json()["data"]
    assert image["ext"] == "png" and image["mime"] == "image/png"
    digest = hashlib.sha256(png).hexdigest()
    assert image["hash"] == digest
    files = [item for item in root.rglob("*") if item.is_file()]
    assert files and all(item.suffix != ".jpg" or item.name.startswith(digest) for item in files)
    assert not (root.parent / "evil.jpg").exists()
    assert all("evil" not in item.name for item in files)

    monkeypatch.setitem(app.config, "IMAGE_MAX_BYTES", 64)
    oversized = _upload(admin, png, "big.png")
    assert oversized.status_code == 413
    monkeypatch.undo()

    monkeypatch.setitem(app.config, "IMAGE_MAX_PIXELS", 10)
    too_wide = _upload(admin, png, "wide.png")
    assert too_wide.status_code == 422
    assert "像素" in too_wide.get_json()["message"]
    monkeypatch.undo()

    monkeypatch.setitem(app.config, "IMAGE_MAX_PIXELS", 1000)
    monkeypatch.setitem(app.config, "IMAGE_MAX_PIXEL_COUNT", 1000)
    too_many = _upload(admin, _png_bytes((40, 40)), "many.png")
    assert too_many.status_code == 422
    assert "总像素" in too_many.get_json()["message"]
    monkeypatch.undo()

    assert _upload(admin, _png_bytes(), "x.png", purpose="unknown").status_code == 422

    guest = app.test_client()
    assert _upload(guest, _png_bytes(), "anon.png").status_code == 401

    pending_id = _make_user(app, "upload-pending@test.local", "pending")
    pending = _front_client(app, "upload-pending@test.local")
    denied = _upload(pending, _png_bytes(), "pending.png", purpose="content")
    assert denied.status_code == 403
    assert pending_id

    allowed_id = _make_user(app, "upload-approved@test.local", "approved")
    approved = _front_client(app, "upload-approved@test.local")
    assert _upload(approved, _png_bytes(), "approved.png", purpose="content").status_code == 403
    assert _upload(approved, _png_bytes(), "avatar.png", purpose="avatar").status_code == 200
    assert allowed_id

    monkeypatch.setitem(app.config, "MAX_CONTENT_LENGTH", 1024)
    huge = _upload(admin, b"x" * 4096, "huge.png")
    assert huge.status_code == 413
    payload = huge.get_json()
    assert payload["code"] == 413 and payload["message"] == "请求体过大"


def test_list_pagination_limits_and_public_smoke(app, client):
    with app.app_context():
        for index in range(25):
            db.session.add(Game(name=f"分页游戏 {index:02d}", sealed_at=None))
        db.session.commit()

    first = client.get("/api/v1/games?page=1&page_size=10").get_json()["data"]
    assert first["page"] == 1 and first["page_size"] == 10 and first["total"] == 25
    assert len(first["items"]) == 10
    third = client.get("/api/v1/games?page=3&page_size=10").get_json()["data"]
    assert len(third["items"]) == 5
    assert client.get("/api/v1/games?page=0&page_size=10").status_code == 422
    assert client.get("/api/v1/games?page=1&page_size=101").status_code == 422

    endpoints = [
        "/api/v1/health",
        "/api/v1/site/config",
        "/api/v1/home",
        "/api/v1/pages",
        "/api/v1/blog/categories",
        "/api/v1/blog/timeline",
        "/api/v1/blogs/stats",
        "/api/v1/albums",
        "/api/v1/volumes?page_size=10",
        "/api/v1/friends",
        "/api/v1/games?page_size=10",
        "/api/v1/games/tags",
        "/api/v1/search?q=测试",
        "/api/v1/trips?page_size=10",
    ]
    for path in endpoints:
        response = client.get(path)
        assert response.status_code == 200, path
        assert response.get_json()["code"] == 0, path
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["X-Frame-Options"] == "SAMEORIGIN"
        assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
        assert (
            response.headers["Permissions-Policy"]
            == "geolocation=(), microphone=(), camera=()"
        )

    missing = client.get("/api/v1/not-exist")
    assert missing.status_code == 404
    assert missing.get_json() == {"code": 404, "message": "资源不存在", "data": None}
    method = client.post("/api/v1/home")
    assert method.status_code == 405
    assert method.get_json()["code"] == 405
