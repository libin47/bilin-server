from __future__ import annotations

import hashlib
import io
import uuid
from pathlib import Path

from PIL import Image as PILImage

from app.extensions import db
from app.models.album import Album, Volume, VolumeImage
from app.models.image import Image, ImageRef
from app.services.images import original_path, thumb_path
from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD


def admin_login(client):
    response = client.post(
        "/api/v1/admin/auth/login",
        json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
    )
    assert response.status_code == 200


def make_image(size=(320, 240), color=(10, 20, 30), fmt="JPEG") -> bytes:
    buffer = io.BytesIO()
    PILImage.new("RGB", size, color).save(buffer, fmt)
    return buffer.getvalue()


def upload(client, data: bytes, purpose="system"):
    return client.post(
        "/api/v1/images/upload",
        data={"file": (io.BytesIO(data), "fixture.jpg"), "purpose": purpose},
        content_type="multipart/form-data",
    )


def make_volume(app, name: str) -> tuple[int, int]:
    with app.app_context():
        album = Album(name=f"测试册-{uuid.uuid4().hex[:8]}")
        db.session.add(album)
        db.session.flush()
        volume = Volume(album_id=album.id, name=name, is_system=False)
        db.session.add(volume)
        db.session.commit()
        return album.id, volume.id


def attach(app, volume_id: int, image_id: int) -> None:
    with app.app_context():
        db.session.add(VolumeImage(volume_id=volume_id, image_id=image_id, sort=0))
        db.session.commit()


def test_upload_deduplicates_and_makes_thumbnails(app, client):
    admin_login(client)
    data = make_image()

    first = upload(client, data)
    second = upload(client, data)
    assert first.status_code == 200 and second.status_code == 200
    payload_one = first.get_json()["data"]
    payload_two = second.get_json()["data"]
    assert payload_one["hash"] == payload_two["hash"]

    with app.app_context():
        assert Image.query.count() == 1

    root = Path(app.config["IMAGE_ROOT"])
    assert original_path(root, payload_one["hash"], "jpg").exists()
    assert thumb_path(root, payload_one["hash"], 200).exists()
    assert thumb_path(root, payload_one["hash"], 400).exists()


def test_upload_applies_exif_orientation_to_metadata_and_thumbnails(app, client):
    admin_login(client)
    exif = PILImage.Exif()
    exif[274] = 6
    buffer = io.BytesIO()
    PILImage.new("RGB", (800, 400), (10, 20, 30)).save(buffer, "JPEG", exif=exif)
    data = buffer.getvalue()

    response = upload(client, data)
    assert response.status_code == 200
    payload = response.get_json()["data"]

    with app.app_context():
        row = Image.query.filter_by(hash=payload["hash"]).first()
        assert row is not None
        assert (row.width, row.height) == (400, 800)

    root = Path(app.config["IMAGE_ROOT"])
    with PILImage.open(thumb_path(root, payload["hash"], 200)) as thumb:
        assert thumb.size == (100, 200)


def test_repair_image_orientation_fixes_legacy_record(app, client):
    from app.services.images import repair_image_orientation

    admin_login(client)
    exif = PILImage.Exif()
    exif[274] = 6
    buffer = io.BytesIO()
    PILImage.new("RGB", (800, 400), (40, 50, 60)).save(buffer, "JPEG", exif=exif)
    response = upload(client, buffer.getvalue())
    assert response.status_code == 200
    digest = response.get_json()["data"]["hash"]

    with app.app_context():
        row = Image.query.filter_by(hash=digest).first()
        row.width = 800
        row.height = 400
        db.session.commit()

    with app.app_context():
        result = repair_image_orientation()
        assert any(item["hash"] == digest for item in result["fixed"])
        row = Image.query.filter_by(hash=digest).first()
        assert (row.width, row.height) == (400, 800)

    root = Path(app.config["IMAGE_ROOT"])
    with PILImage.open(thumb_path(root, digest, 200)) as thumb:
        assert thumb.size == (100, 200)


def test_avatar_archives_into_guest_avatar_volume(app, client, guest):
    email, _ = guest
    with app.app_context():
        from app.models.user import User

        user = User.query.filter_by(email=email).first()
        user.status = "approved"
        db.session.commit()

    uploaded = upload(client, make_image(color=(90, 20, 60)), purpose="avatar")
    assert uploaded.status_code == 200
    image = uploaded.get_json()["data"]

    updated = client.patch("/api/v1/auth/me", json={"avatar_hash": image["hash"]})
    assert updated.status_code == 200

    with app.app_context():
        volume = Volume.query.filter_by(name="游客头像卷").first()
        assert VolumeImage.query.filter_by(
            volume_id=volume.id, image_id=image["id"]
        ).first()
        assert ImageRef.query.filter_by(
            image_id=image["id"], ref_type="user", slot="avatar"
        ).first()


def test_delete_image_blocked_when_volume_referenced(app, client):
    admin_login(client)
    image = upload(client, make_image(color=(1, 2, 3))).get_json()["data"]
    _, volume_id = make_volume(app, "引用了图的卷")
    attach(app, volume_id, image["id"])

    response = client.delete(f"/api/v1/admin/images/{image['id']}")
    assert response.status_code == 409


def test_delete_volume_reclaims_only_unreferenced_files(app, client):
    admin_login(client)
    image = upload(client, make_image(color=(7, 8, 9))).get_json()["data"]
    hash_value = image["hash"]
    root = Path(app.config["IMAGE_ROOT"])
    original = original_path(root, hash_value, "jpg")

    _, volume_a = make_volume(app, "卷A")
    _, volume_b = make_volume(app, "卷B")
    attach(app, volume_a, image["id"])
    attach(app, volume_b, image["id"])

    first = client.delete(f"/api/v1/admin/volumes/{volume_a}")
    assert first.status_code == 200
    assert original.exists(), "仍被卷 B 引用，文件必须保留"

    second = client.delete(f"/api/v1/admin/volumes/{volume_b}")
    assert second.status_code == 200
    assert not original.exists()
    assert not thumb_path(root, hash_value, 200).exists()

    with app.app_context():
        assert db.session.get(Image, image["id"]) is None


def test_system_volume_cannot_be_deleted(app, client):
    admin_login(client)
    with app.app_context():
        volume = Volume.query.filter_by(name="主人头像卷").first()
        volume_id = volume.id
    response = client.delete(f"/api/v1/admin/volumes/{volume_id}")
    assert response.status_code == 403


def test_mark_ignored_archives_into_other_volume(app, client):
    admin_login(client)
    image = upload(client, make_image(color=(30, 40, 50))).get_json()["data"]

    response = client.post(
        "/api/v1/admin/images/mark", json={"image_ids": [image["id"]]}
    )
    assert response.status_code == 200
    assert response.get_json()["data"]["updated"] == 1

    with app.app_context():
        row = db.session.get(Image, image["id"])
        assert row.state == "ignored"
        volume = Volume.query.filter_by(name="图床其他卷").first()
        assert VolumeImage.query.filter_by(
            volume_id=volume.id, image_id=image["id"]
        ).first()


def test_orphan_scan_and_import(app, client):
    admin_login(client)
    data = make_image(color=(200, 10, 10))
    digest = hashlib.sha256(data).hexdigest()
    root = Path(app.config["IMAGE_ROOT"])
    orphan = original_path(root, digest, "jpg")
    orphan.parent.mkdir(parents=True, exist_ok=True)
    orphan.write_bytes(data)

    listed = client.get("/api/v1/admin/images?tab=orphan")
    assert listed.status_code == 200
    payload = listed.get_json()["data"]
    assert payload["total"] == 1
    assert payload["items"][0]["hash"] == digest

    marked = client.post("/api/v1/admin/images/mark", json={"hashes": [digest]})
    assert marked.status_code == 200
    assert marked.get_json()["data"]["updated"] == 1

    with app.app_context():
        row = Image.query.filter_by(hash=digest).first()
        assert row is not None and row.state == "ignored"

    listed_again = client.get("/api/v1/admin/images?tab=orphan")
    assert listed_again.get_json()["data"]["total"] == 0


def test_scan_reports_missing_files(app, client):
    admin_login(client)
    image = upload(client, make_image(color=(0, 100, 0))).get_json()["data"]
    root = Path(app.config["IMAGE_ROOT"])
    original_path(root, image["hash"], "jpg").unlink()

    report = client.post("/api/v1/admin/images/scan")
    assert report.status_code == 200
    data = report.get_json()["data"]
    assert image["hash"] in data["missing_files"]


def test_unref_tab_excludes_volume_images(app, client):
    admin_login(client)
    free_image = upload(client, make_image(color=(0, 0, 120))).get_json()["data"]
    bound_image = upload(client, make_image(color=(120, 0, 0))).get_json()["data"]
    _, volume_id = make_volume(app, "已引用卷")
    attach(app, volume_id, bound_image["id"])

    response = client.get("/api/v1/admin/images?tab=unref&page_size=100")
    items = response.get_json()["data"]["items"]
    ids = [item["id"] for item in items]
    assert free_image["id"] in ids
    assert bound_image["id"] not in ids
