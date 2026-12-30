from __future__ import annotations

import io

from PIL import Image as PILImage

from app.extensions import db
from app.models.album import Volume, VolumeImage
from app.models.content import Blog, BlogCategory, Page
from app.models.image import ImageRef
from app.models.user import User
from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD


def admin_login(client):
    response = client.post(
        "/api/v1/admin/auth/login",
        json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
    )
    assert response.status_code == 200


def make_image(color=(30, 60, 90)) -> bytes:
    buffer = io.BytesIO()
    PILImage.new("RGB", (240, 180), color).save(buffer, "JPEG")
    return buffer.getvalue()


def upload(client, data: bytes) -> dict:
    response = client.post(
        "/api/v1/images/upload",
        data={"file": (io.BytesIO(data), "fixture.jpg"), "purpose": "content"},
        content_type="multipart/form-data",
    )
    assert response.status_code == 200
    return response.get_json()["data"]


def create_category(client, name="随笔") -> dict:
    response = client.post("/api/v1/admin/blog-categories", json={"name": name})
    assert response.status_code == 201
    return response.get_json()["data"]


def create_blog(client, category_id: int, title="第一篇", content="正文", **extra) -> dict:
    payload = {"title": title, "category_id": category_id, "content_md": content}
    payload.update(extra)
    response = client.post("/api/v1/admin/blogs", json=payload)
    assert response.status_code == 201
    return response.get_json()["data"]


def test_category_delete_blocked_by_blogs(client):
    admin_login(client)
    category = create_category(client)
    blog = create_blog(client, category["id"])

    blocked = client.delete(f"/api/v1/admin/blog-categories/{category['id']}")
    assert blocked.status_code == 409

    assert client.delete(f"/api/v1/admin/blogs/{blog['id']}").status_code == 200
    assert (
        client.delete(f"/api/v1/admin/blog-categories/{category['id']}").status_code
        == 200
    )


def test_markdown_images_archived_and_refs_tracked(app, client):
    admin_login(client)
    image = upload(client, make_image())
    category = create_category(client)
    content = f"图片：![示意图]({image['url']})"
    blog = create_blog(client, category["id"], content=content)

    with app.app_context():
        volume = Volume.query.filter_by(name="博客图片卷").first()
        assert volume is not None
        assert VolumeImage.query.filter_by(
            volume_id=volume.id, image_id=image["id"]
        ).first()
        assert ImageRef.query.filter_by(
            image_id=image["id"], ref_type="blog", ref_id=blog["id"]
        ).first()

    updated = client.patch(
        f"/api/v1/admin/blogs/{blog['id']}", json={"content_md": "没有图片了"}
    )
    assert updated.status_code == 200

    with app.app_context():
        assert (
            ImageRef.query.filter_by(
                image_id=image["id"], ref_type="blog", ref_id=blog["id"]
            ).first()
            is None
        )
        volume = Volume.query.filter_by(name="博客图片卷").first()
        assert (
            VolumeImage.query.filter_by(
                volume_id=volume.id, image_id=image["id"]
            ).first()
            is not None
        )


def test_blog_create_and_update_created_at(app, client):
    admin_login(client)
    category = create_category(client)

    created = create_blog(
        client,
        category["id"],
        title="指定时间",
        created_at="2024-05-01T10:00:00+08:00",
    )
    assert created["created_at"] == "2024-05-01T02:00:00Z"

    detail = client.get(f"/api/v1/admin/blogs/{created['id']}").get_json()["data"]
    assert detail["created_at"] == "2024-05-01T02:00:00Z"

    updated = client.patch(
        f"/api/v1/admin/blogs/{created['id']}",
        json={"created_at": "2025-01-02T03:04:05Z"},
    )
    assert updated.status_code == 200
    assert updated.get_json()["data"]["created_at"] == "2025-01-02T03:04:05Z"

    invalid = client.post(
        "/api/v1/admin/blogs",
        json={
            "title": "非法时间",
            "category_id": category["id"],
            "content_md": "",
            "created_at": "not-a-date",
        },
    )
    assert invalid.status_code == 422
    empty_patch = client.patch(
        f"/api/v1/admin/blogs/{created['id']}", json={"created_at": ""}
    )
    assert empty_patch.status_code == 422


def test_blog_detail_returns_content_image_meta(app, client):
    admin_login(client)
    image = upload(client, make_image())
    category = create_category(client)
    content = f"前文\n\n![示意图]({image['url']})\n\n后文"
    blog = create_blog(client, category["id"], content=content)
    restricted = create_blog(
        client,
        category["id"],
        title="受限篇",
        content=content,
        access_type="question",
        access_payload={"question": "你是谁", "answers": ["我"]},
    )
    client.post("/api/v1/admin/auth/logout")

    detail = client.get(f"/api/v1/blogs/{blog['id']}").get_json()["data"]
    assert detail["images"] == [
        {
            "hash": image["hash"],
            "width": 240,
            "height": 180,
            "dominant_color": detail["images"][0]["dominant_color"],
            "lqip": detail["images"][0]["lqip"],
        }
    ]
    assert detail["images"][0]["dominant_color"].startswith("#")
    assert detail["images"][0]["lqip"].startswith("data:image/jpeg;base64,")

    locked = client.get(f"/api/v1/blogs/{restricted['id']}").get_json()["data"]
    assert locked["access"]["granted"] is False
    assert locked["images"] == []


def test_legacy_notes_import_rewrites_images_and_skips_existing(
    app, client, monkeypatch, tmp_path
):
    import json
    from datetime import datetime

    from app.services import legacy_import

    admin_login(client)
    legacy_url = "https://image.wind-watcher.cn/15fe70ce2fce810bbee8433cd256f3da"
    source = tmp_path / "legacy.bin"
    source.write_bytes(make_image((120, 40, 200)))

    def fake_download(urls, folder, max_bytes):
        return {url: source for url in urls}, {}

    monkeypatch.setattr(legacy_import, "_download_all", fake_download)
    notes = [
        {
            "nid": 1,
            "title": "旧站第一篇",
            "text": f"第一段\n\n![示意图]({legacy_url})\n\n结尾",
            "weather": "晴",
            "mood": "开心",
            "count": {"read": 12},
            "created": {"$date": "2021-11-28T07:56:07.642Z"},
            "modified": {"$date": "2021-11-29T07:56:07.642Z"},
        }
    ]
    payload = json.dumps(notes, ensure_ascii=False).encode()

    def post_import():
        return client.post(
            "/api/v1/admin/system/import/legacy-notes",
            data={"file": (io.BytesIO(payload), "notes.json")},
            content_type="multipart/form-data",
        )

    response = post_import()
    assert response.status_code == 200
    result = response.get_json()["data"]["result"]
    assert result["category_name"] == "旧站随笔"
    assert result["total"] == 1
    assert result["imported"] == 1
    assert result["images_total"] == 1
    assert result["images_uploaded"] == 1
    assert result["images_failed"] == 0

    with app.app_context():
        blog = Blog.query.filter_by(title="旧站第一篇").one()
        assert legacy_url not in blog.content_md
        assert "http://img.test/" in blog.content_md
        assert blog.weather == "晴"
        assert blog.mood == "开心"
        assert blog.views == 12
        assert blog.created_at == datetime(2021, 11, 28, 7, 56, 7, 642000)
        assert blog.updated_at == datetime(2021, 11, 29, 7, 56, 7, 642000)
        assert ImageRef.query.filter_by(ref_type="blog", ref_id=blog.id).count() == 1

    again = post_import()
    assert again.status_code == 200
    second = again.get_json()["data"]["result"]
    assert second["skipped"] == 1
    assert second["imported"] == 0
    with app.app_context():
        assert Blog.query.filter_by(title="旧站第一篇").count() == 1


def test_public_blog_access_filtering(app, client, guest):
    admin_login(client)
    category = create_category(client, "权限分类")
    public_blog = create_blog(client, category["id"], title="公开篇")
    verified_blog = create_blog(
        client,
        category["id"],
        title="审核篇",
        access_type="verified",
    )
    hidden_blog = create_blog(
        client,
        category["id"],
        title="隐藏篇",
        access_type="hidden",
    )
    client.post("/api/v1/admin/auth/logout")

    listing = client.get("/api/v1/blogs?page_size=100")
    assert listing.status_code == 200
    items = listing.get_json()["data"]["items"]
    ids = [item["id"] for item in items]
    assert public_blog["id"] in ids
    assert verified_blog["id"] in ids
    assert hidden_blog["id"] not in ids
    restricted = [item for item in items if item["id"] == verified_blog["id"]][0]
    assert restricted["restricted"] is True

    detail = client.get(f"/api/v1/blogs/{verified_blog['id']}")
    data = detail.get_json()["data"]
    assert data["access"]["granted"] is False
    assert data["content_md"] is None
    assert data["category"]["id"] == category["id"]

    hidden_detail = client.get(f"/api/v1/blogs/{hidden_blog['id']}")
    assert hidden_detail.status_code == 404

    with app.app_context():
        user = User.query.filter_by(email=guest[0]).first()
        user.status = "approved"
        db.session.commit()

    approved_detail = client.get(f"/api/v1/blogs/{verified_blog['id']}")
    approved_data = approved_detail.get_json()["data"]
    assert approved_data["access"]["granted"] is True
    assert approved_data["content_md"] is not None


def test_pages_reserved_path_and_order(app, client):
    admin_login(client)
    created = client.post(
        "/api/v1/admin/pages",
        json={"title": "关于我", "path": "about-me", "content_md": "你好"},
    )
    assert created.status_code == 201
    page = created.get_json()["data"]

    reserved = client.post(
        "/api/v1/admin/pages",
        json={"title": "冲突", "path": "albums", "content_md": ""},
    )
    assert reserved.status_code == 422

    bad_format = client.post(
        "/api/v1/admin/pages",
        json={"title": "冲突2", "path": "Bad Path", "content_md": ""},
    )
    assert bad_format.status_code == 422

    duplicate = client.post(
        "/api/v1/admin/pages",
        json={"title": "重复", "path": "about-me", "content_md": ""},
    )
    assert duplicate.status_code == 409

    by_path = client.get("/api/v1/pages/by-path/about-me")
    assert by_path.status_code == 200
    assert by_path.get_json()["data"]["content_md"] == "你好"

    second = client.post(
        "/api/v1/admin/pages",
        json={"title": "第二个", "path": "notes", "content_md": ""},
    ).get_json()["data"]
    third = client.post(
        "/api/v1/admin/pages",
        json={"title": "第三个", "path": "links", "content_md": ""},
    ).get_json()["data"]

    ordered = client.put(
        "/api/v1/admin/pages/order",
        json={"ids": [third["id"], second["id"], page["id"]]},
    )
    assert ordered.status_code == 200

    listing = client.get("/api/v1/pages").get_json()["data"]
    assert [item["id"] for item in listing] == [third["id"], second["id"], page["id"]]


def test_page_content_images_archived(app, client):
    admin_login(client)
    image = upload(client, make_image(color=(120, 30, 30)))
    response = client.post(
        "/api/v1/admin/pages",
        json={
            "title": "图文页",
            "path": "gallery-note",
            "content_md": f"![图]({image['url']})",
        },
    )
    assert response.status_code == 201
    page = response.get_json()["data"]

    with app.app_context():
        volume = Volume.query.filter_by(name="页面卷").first()
        assert VolumeImage.query.filter_by(
            volume_id=volume.id, image_id=image["id"]
        ).first()
        assert ImageRef.query.filter_by(
            image_id=image["id"], ref_type="page", ref_id=page["id"]
        ).first()


def test_stats_timeline_and_category_detail(app, client):
    admin_login(client)
    category = create_category(client, "统计分类")
    first = create_blog(client, category["id"], title="甲")
    client.post(
        "/api/v1/admin/blogs",
        json={"title": "乙", "category_id": category["id"], "content_md": ""},
    )

    stats = client.get("/api/v1/blogs/stats").get_json()["data"]
    assert stats["total"] == 2
    group = [item for item in stats["by_category"] if item["key"] == str(category["id"])]
    assert group and group[0]["count"] == 2
    assert stats["by_month"]

    timeline = client.get("/api/v1/blog/timeline").get_json()["data"]["items"]
    assert len(timeline) == 2

    category_detail = client.get(f"/api/v1/blog/categories/{category['id']}")
    assert category_detail.status_code == 200
    data = category_detail.get_json()["data"]
    assert data["category"]["blog_count"] == 2
    assert len(data["blogs"]) == 2

    categories = client.get("/api/v1/blog/categories").get_json()["data"]
    assert any(item["id"] == category["id"] for item in categories)
    assert client.get(f"/api/v1/blogs/{first['id']}").status_code == 200

    with app.app_context():
        assert Page.query.count() == 0
        assert Blog.query.count() == 2
        assert BlogCategory.query.count() == 1
