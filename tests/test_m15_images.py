from __future__ import annotations

import hashlib
import io
from pathlib import Path

from PIL import Image as PILImage

from app.extensions import db
from app.models.album import Album, Volume, VolumeImage
from app.models.content import Blog, BlogCategory
from app.models.image import Image, ImageRef
from app.services.gallery import archive_image
from app.services.images import original_path, thumb_path
from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD


def _admin_client(app):
    client = app.test_client()
    response = client.post(
        "/api/v1/admin/auth/login",
        json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
    )
    assert response.status_code == 200
    return client


def _make_image(size=(320, 240), color=(10, 20, 30)) -> bytes:
    buffer = io.BytesIO()
    PILImage.new("RGB", size, color).save(buffer, "JPEG")
    return buffer.getvalue()


def _upload(client, data: bytes) -> dict:
    response = client.post(
        "/api/v1/images/upload",
        data={"file": (io.BytesIO(data), "fixture.jpg"), "purpose": "system"},
        content_type="multipart/form-data",
    )
    assert response.status_code == 200, response.get_json()
    return response.get_json()["data"]


def _place_orphan(app, data: bytes) -> str:
    digest = hashlib.sha256(data).hexdigest()
    path = original_path(Path(app.config["IMAGE_ROOT"]), digest, "jpg")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return digest


def test_counts_and_search_filter(app, client):
    admin = _admin_client(app)
    first = _upload(admin, _make_image(color=(1, 1, 1)))
    second = _upload(admin, _make_image(color=(2, 2, 2)))
    _place_orphan(app, _make_image(color=(3, 3, 3)))

    with app.app_context():
        album = Album(name="计数组")
        db.session.add(album)
        db.session.flush()
        volume = Volume(album_id=album.id, name="引用卷")
        db.session.add(volume)
        db.session.flush()
        image = Image.query.filter_by(hash=first["hash"]).first()
        db.session.add(VolumeImage(volume_id=volume.id, image_id=image.id, sort=0))
        db.session.commit()

    counts = admin.get("/api/v1/admin/images/counts")
    assert counts.status_code == 200
    assert counts.get_json()["data"] == {"all": 2, "unref": 1, "orphan": 1}

    searched = admin.get(
        "/api/v1/admin/images", query_string={"tab": "all", "q": second["hash"][:12]}
    )
    assert searched.status_code == 200
    items = searched.get_json()["data"]["items"]
    assert [item["hash"] for item in items] == [second["hash"]]

    unref = admin.get("/api/v1/admin/images", query_string={"tab": "unref"})
    assert unref.get_json()["data"]["total"] == 1
    assert unref.get_json()["data"]["items"][0]["hash"] == second["hash"]

    orphan_search = admin.get(
        "/api/v1/admin/images", query_string={"tab": "orphan", "q": "ffff"}
    )
    assert orphan_search.get_json()["data"]["total"] == 0


def test_refs_expose_readable_name_and_target(app, client):
    admin = _admin_client(app)
    uploaded = _upload(admin, _make_image(color=(9, 8, 7)))

    with app.app_context():
        category = BlogCategory(name="技术")
        db.session.add(category)
        db.session.flush()
        blog = Blog(
            title="引用图片的博文",
            category_id=category.id,
            content_md="内容",
        )
        db.session.add(blog)
        db.session.flush()
        archive_image(
            uploaded["hash"],
            "博客图片卷",
            ref_type="blog",
            ref_id=blog.id,
            slot="content",
        )
        db.session.commit()
        blog_id = blog.id

    response = admin.get("/api/v1/admin/images", query_string={"tab": "all"})
    assert response.status_code == 200
    item = next(
        row
        for row in response.get_json()["data"]["items"]
        if row["hash"] == uploaded["hash"]
    )
    ref = next(row for row in item["refs"] if row["ref_type"] == "blog")
    assert ref["label"] == "随笔"
    assert ref["name"] == "引用图片的博文"
    assert ref["target"] == f"/blogs/{blog_id}/edit"
    assert any(volume["name"] == "博客图片卷" for volume in item["volumes"])


def test_delete_rejected_when_referenced_and_shows_reason(app, client):
    admin = _admin_client(app)
    uploaded = _upload(admin, _make_image(color=(11, 22, 33)))

    with app.app_context():
        category = BlogCategory(name="拦截")
        db.session.add(category)
        db.session.flush()
        blog = Blog(title="不可删除", category_id=category.id, content_md="x")
        db.session.add(blog)
        db.session.flush()
        archive_image(uploaded["hash"], "博客图片卷", "blog", blog.id, "content")
        db.session.commit()

    response = admin.delete(f"/api/v1/admin/images/{uploaded['id']}")
    assert response.status_code == 409
    message = response.get_json()["message"]
    assert "不可删除" in message
    assert "随笔" in message
    with app.app_context():
        assert Image.query.filter_by(hash=uploaded["hash"]).first() is not None


def test_mark_ignored_blocks_delete_and_unmark_restores_unref(app, client):
    admin = _admin_client(app)
    uploaded = _upload(admin, _make_image(color=(44, 55, 66)))

    kept = admin.post(f"/api/v1/admin/images/{uploaded['id']}/keep")
    assert kept.status_code == 200
    assert kept.get_json()["data"]["updated"] == 1

    counts = admin.get("/api/v1/admin/images/counts").get_json()["data"]
    assert counts["unref"] == 0
    assert counts["all"] == 1

    blocked = admin.delete(f"/api/v1/admin/images/{uploaded['id']}")
    assert blocked.status_code == 409
    assert "取消处理" in blocked.get_json()["message"]

    restored = admin.delete(f"/api/v1/admin/images/{uploaded['id']}/keep")
    assert restored.status_code == 200
    assert restored.get_json()["data"]["updated"] == 1

    with app.app_context():
        image = db.session.get(Image, uploaded["id"])
        assert image is not None and image.state == "active"
        volume = Volume.query.filter_by(name="图床其他卷").first()
        assert volume is not None
        assert (
            VolumeImage.query.filter_by(
                volume_id=volume.id, image_id=image.id
            ).first()
            is None
        )

    assert admin.get("/api/v1/admin/images/counts").get_json()["data"]["unref"] == 1

    removed = admin.delete(f"/api/v1/admin/images/{uploaded['id']}")
    assert removed.status_code == 200
    root = Path(app.config["IMAGE_ROOT"])
    assert not original_path(root, uploaded["hash"], "jpg").exists()
    assert not thumb_path(root, uploaded["hash"], 200).exists()


def test_orphan_delete_rechecks_database(app, client):
    admin = _admin_client(app)
    digest = _place_orphan(app, _make_image(color=(77, 88, 99)))

    deleted = admin.delete(f"/api/v1/admin/images/orphan/{digest}")
    assert deleted.status_code == 200

    digest_two = _place_orphan(app, _make_image(color=(88, 99, 11)))
    marked = admin.post("/api/v1/admin/images/mark", json={"hashes": [digest_two]})
    assert marked.status_code == 200
    rejected = admin.delete(f"/api/v1/admin/images/orphan/{digest_two}")
    assert rejected.status_code == 409
    assert "已落库" in rejected.get_json()["message"]
    with app.app_context():
        row = Image.query.filter_by(hash=digest_two).first()
        assert row is not None
        assert ImageRef.query.filter_by(image_id=row.id).count() == 0


def test_admin_image_volume_and_ref_filters(app, client):
    from app.models.game import Game

    admin = _admin_client(app)
    in_volume = _upload(admin, _make_image(color=(101, 102, 103)))
    blog_image = _upload(admin, _make_image(color=(104, 105, 106)))
    game_image = _upload(admin, _make_image(color=(107, 108, 109)))

    with app.app_context():
        album = Album(name="筛选册")
        db.session.add(album)
        db.session.flush()
        volume = Volume(album_id=album.id, name="筛选卷")
        db.session.add(volume)
        db.session.flush()
        volume_row = Image.query.filter_by(hash=in_volume["hash"]).first()
        db.session.add(VolumeImage(volume_id=volume.id, image_id=volume_row.id, sort=0))

        category = BlogCategory(name="筛选分类")
        db.session.add(category)
        db.session.flush()
        blog = Blog(title="筛选博文", category_id=category.id, content_md="内容")
        db.session.add(blog)
        db.session.flush()
        archive_image(blog_image["hash"], "博客图片卷", "blog", blog.id, "content")

        game = Game(name="筛选游戏", status="completed")
        db.session.add(game)
        db.session.flush()
        archive_image(game_image["hash"], "游戏封面卷", "game", game.id, "cover")
        db.session.commit()
        volume_id = volume.id

    options = admin.get("/api/v1/admin/images/filters")
    assert options.status_code == 200
    data = options.get_json()["data"]
    assert any(
        item["id"] == volume_id
        and item["name"] == "筛选卷"
        and item["album_name"] == "筛选册"
        for item in data["volumes"]
    )
    ref_type_values = {item["value"] for item in data["ref_types"]}
    assert {"blog", "game", "volume"} <= ref_type_values

    def hashes(**query):
        response = admin.get("/api/v1/admin/images", query_string=query)
        assert response.status_code == 200, response.get_json()
        return [item["hash"] for item in response.get_json()["data"]["items"]]

    assert hashes(tab="all", volume_id=volume_id) == [in_volume["hash"]]
    assert hashes(tab="all", ref_type="blog") == [blog_image["hash"]]
    assert hashes(tab="all", ref_type="game", ref_q="筛选游戏") == [
        game_image["hash"]
    ]
    assert set(hashes(tab="all", ref_q="筛选")) == {
        blog_image["hash"],
        game_image["hash"],
    }
    assert hashes(tab="all", volume_id=volume_id, ref_type="blog") == []
    assert hashes(tab="all", ref_type="blog", ref_q="不存在") == []

    rejected = admin.get(
        "/api/v1/admin/images", query_string={"tab": "unref", "volume_id": volume_id}
    )
    assert rejected.status_code == 422
    invalid_type = admin.get(
        "/api/v1/admin/images", query_string={"tab": "all", "ref_type": "unknown"}
    )
    assert invalid_type.status_code == 422


def test_scan_reports_job_info(app, client):
    admin = _admin_client(app)
    report = admin.post("/api/v1/admin/images/scan")
    assert report.status_code == 200
    data = report.get_json()["data"]
    assert data["job_status"] == "success"
    assert isinstance(data["job_id"], int)
    assert "orphans" in data and "missing_files" in data
