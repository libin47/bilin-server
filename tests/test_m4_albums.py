from __future__ import annotations

import io

from PIL import Image as PILImage

from app.extensions import db
from app.models.album import Album, Volume, VolumeImage
from app.models.image import Image, ImageRef
from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD


def admin_login(client):
    response = client.post(
        "/api/v1/admin/auth/login",
        json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
    )
    assert response.status_code == 200


def make_image(color=(20, 40, 60)) -> bytes:
    buffer = io.BytesIO()
    PILImage.new("RGB", (200, 150), color).save(buffer, "JPEG")
    return buffer.getvalue()


def upload(client, data: bytes) -> dict:
    response = client.post(
        "/api/v1/images/upload",
        data={"file": (io.BytesIO(data), "fixture.jpg"), "purpose": "content"},
        content_type="multipart/form-data",
    )
    assert response.status_code == 200
    return response.get_json()["data"]


def create_album(client, name="旅行相册", **extra) -> dict:
    payload = {"name": name}
    payload.update(extra)
    response = client.post("/api/v1/admin/albums", json=payload)
    assert response.status_code == 201
    return response.get_json()["data"]


def create_volume(client, album_id: int, name="第一卷", **extra) -> dict:
    payload = {"album_id": album_id, "name": name}
    payload.update(extra)
    response = client.post("/api/v1/admin/volumes", json=payload)
    assert response.status_code == 201
    return response.get_json()["data"]


def set_images(client, volume_id: int, image_ids: list[int], cover_hash=None):
    payload = {"items": [{"image_id": image_id} for image_id in image_ids]}
    if cover_hash is not None:
        payload["cover_hash"] = cover_hash
    return client.put(f"/api/v1/admin/volumes/{volume_id}/images", json=payload)


def test_album_crud_and_system_protection(client):
    admin_login(client)

    albums = client.get("/api/v1/admin/albums").get_json()["data"]
    system_album = [item for item in albums if item["is_system"]][0]

    album = create_album(client)
    assert album["volume_count"] == 0

    duplicate = client.post("/api/v1/admin/albums", json={"name": "旅行相册"})
    assert duplicate.status_code == 409

    renamed = client.patch(
        f"/api/v1/admin/albums/{album['id']}", json={"name": "山野相册"}
    )
    assert renamed.status_code == 200
    assert renamed.get_json()["data"]["name"] == "山野相册"

    volume = create_volume(client, album["id"])
    blocked = client.delete(f"/api/v1/admin/albums/{album['id']}")
    assert blocked.status_code == 409

    assert client.delete(f"/api/v1/admin/volumes/{volume['id']}").status_code == 200
    assert client.delete(f"/api/v1/admin/albums/{album['id']}").status_code == 200

    assert (
        client.delete(f"/api/v1/admin/albums/{system_album['id']}").status_code == 403
    )
    assert (
        client.patch(
            f"/api/v1/admin/albums/{system_album['id']}", json={"name": "改名"}
        ).status_code
        == 403
    )


def test_volume_crud_validation_and_system_protection(client):
    admin_login(client)
    album = create_album(client, "校验相册")

    volume = create_volume(client, album["id"], "双列卷")
    assert "layout" not in volume

    duplicate = client.post(
        "/api/v1/admin/volumes", json={"album_id": album["id"], "name": "双列卷"}
    )
    assert duplicate.status_code == 409

    question_without_payload = client.post(
        "/api/v1/admin/volumes",
        json={"album_id": album["id"], "name": "问答卷", "access_type": "question"},
    )
    assert question_without_payload.status_code == 422

    patched = client.patch(
        f"/api/v1/admin/volumes/{volume['id']}",
        json={"description": "新的描述"},
    )
    assert patched.status_code == 200
    data = patched.get_json()["data"]
    assert data["description"] == "新的描述"
    assert data["access_payload"] is None

    listing = client.get("/api/v1/admin/volumes?page_size=100").get_json()["data"]
    system_volume = [item for item in listing["items"] if item["is_system"]][0]
    assert (
        client.patch(
            f"/api/v1/admin/volumes/{system_volume['id']}", json={"name": "改名"}
        ).status_code
        == 403
    )
    assert (
        client.delete(f"/api/v1/admin/volumes/{system_volume['id']}").status_code == 403
    )
    assert (
        client.patch(
            f"/api/v1/admin/volumes/{system_volume['id']}",
            json={"description": "系统卷可改描述"},
        ).status_code
        == 200
    )


def test_volume_images_order_cover_and_public_detail(client):
    admin_login(client)
    album = create_album(client, "排序相册")
    volume = create_volume(client, album["id"], "排序卷")

    first = upload(client, make_image((10, 10, 10)))
    second = upload(client, make_image((120, 20, 30)))
    third = upload(client, make_image((30, 150, 90)))

    ordered = set_images(
        client, volume["id"], [first["id"], third["id"], second["id"]]
    )
    assert ordered.status_code == 200
    data = ordered.get_json()["data"]
    assert [item["hash"] for item in data["items"]] == [
        first["hash"],
        third["hash"],
        second["hash"],
    ]

    trimmed = set_images(client, volume["id"], [second["id"]])
    assert trimmed.status_code == 200
    assert [item["hash"] for item in trimmed.get_json()["data"]["items"]] == [
        second["hash"]
    ]
    assert trimmed.get_json()["data"]["cover_url"] == second["url"]

    wrong_cover = set_images(
        client, volume["id"], [second["id"]], cover_hash=first["hash"]
    )
    assert wrong_cover.status_code == 422

    covered = set_images(
        client, volume["id"], [second["id"], first["id"]], cover_hash=first["hash"]
    )
    assert covered.status_code == 200
    covered_data = covered.get_json()["data"]
    assert covered_data["cover_url"] == first["url"]

    removed_cover = set_images(client, volume["id"], [second["id"]])
    assert removed_cover.status_code == 200
    assert removed_cover.get_json()["data"]["cover_url"] == second["url"]

    public = client.get(f"/api/v1/volumes/{volume['id']}").get_json()["data"]
    assert public["image_count"] == 1
    assert [item["hash"] for item in public["items"]] == [second["hash"]]
    assert public["album"]["id"] == album["id"]


def test_volume_items_description_date_and_text_note(client):
    admin_login(client)
    album = create_album(client, "便笺相册")
    volume = create_volume(client, album["id"], "便笺卷")
    image = upload(client, make_image((60, 120, 180)))

    response = client.put(
        f"/api/v1/admin/volumes/{volume['id']}/images",
        json={
            "items": [
                {
                    "image_id": image["id"],
                    "description": "海边的日落",
                    "date": "2026-08-17",
                },
                {"description": "记得那天风很大。", "date": "2026-08-18"},
            ],
            "cover_hash": image["hash"],
        },
    )
    assert response.status_code == 200, response.get_json()
    data = response.get_json()["data"]
    assert data["image_count"] == 1
    assert [item["image_id"] for item in data["items"]] == [image["id"], None]
    assert data["items"][0]["description"] == "海边的日落"
    assert data["items"][0]["date"] == "2026-08-17"
    assert data["items"][1]["description"] == "记得那天风很大。"
    assert data["items"][1]["url"] is None
    assert data["items"][1]["date"] == "2026-08-18"

    bad_date = client.put(
        f"/api/v1/admin/volumes/{volume['id']}/images",
        json={"items": [{"image_id": image["id"], "date": "not-a-date"}]},
    )
    assert bad_date.status_code == 422


def test_album_cover_archived_into_system_volume(app, client):
    admin_login(client)
    image = upload(client, make_image((200, 120, 40)))
    album = create_album(client, "封面相册", cover_hash=image["hash"])
    assert album["cover_url"] == image["url"]

    with app.app_context():
        cover_volume = Volume.query.filter_by(name="相册封面卷").first()
        assert cover_volume is not None
        assert VolumeImage.query.filter_by(
            volume_id=cover_volume.id, image_id=image["id"]
        ).first()
        assert ImageRef.query.filter_by(
            image_id=image["id"], ref_type="album", ref_id=album["id"]
        ).first()

    cleared = client.patch(
        f"/api/v1/admin/albums/{album['id']}", json={"cover_hash": None}
    )
    assert cleared.status_code == 200
    assert cleared.get_json()["data"]["cover_url"] is None


def test_public_album_pages_and_view_counter(client):
    admin_login(client)
    album = create_album(client, "公开相册")
    public_volume = create_volume(client, album["id"], "公开卷")
    hidden_volume = create_volume(
        client, album["id"], "隐藏卷", access_type="hidden"
    )
    client.post("/api/v1/admin/auth/logout")

    albums = client.get("/api/v1/albums").get_json()["data"]
    item = [row for row in albums if row["id"] == album["id"]][0]
    assert item["volume_count"] == 1

    page = client.get(f"/api/v1/albums/{album['id']}").get_json()["data"]
    ids = [row["id"] for row in page["volumes"]]
    assert public_volume["id"] in ids
    assert hidden_volume["id"] not in ids

    first_view = client.get(f"/api/v1/volumes/{public_volume['id']}")
    assert first_view.get_json()["data"]["views"] == 1
    second_view = client.get(f"/api/v1/volumes/{public_volume['id']}")
    assert second_view.get_json()["data"]["views"] == 2

    assert client.get(f"/api/v1/volumes/{hidden_volume['id']}").status_code == 404

    listing = client.get(
        f"/api/v1/volumes?album_id={album['id']}&page_size=100"
    ).get_json()["data"]
    listing_ids = [row["id"] for row in listing["items"]]
    assert public_volume["id"] in listing_ids
    assert hidden_volume["id"] not in listing_ids


def test_volume_access_and_question_unlock(app, client):
    admin_login(client)
    album = create_album(client, "权限相册")
    verified_volume = create_volume(
        client, album["id"], "审核卷", access_type="verified"
    )
    question_volume = create_volume(
        client,
        album["id"],
        "问答卷",
        access_type="question",
        access_payload={"question": "麦田的颜色？", "answers": ["金色"]},
    )
    image = upload(client, make_image((90, 90, 200)))
    assert set_images(client, verified_volume["id"], [image["id"]]).status_code == 200
    assert set_images(client, question_volume["id"], [image["id"]]).status_code == 200
    client.post("/api/v1/admin/auth/logout")

    anonymous = client.get(f"/api/v1/volumes/{verified_volume['id']}").get_json()["data"]
    assert anonymous["restricted"] is True
    assert anonymous["access"]["reason"] == "login_required"
    assert anonymous["items"] == []
    assert anonymous["cover_url"] is None
    assert anonymous["preview_urls"] == []

    album_detail = client.get(f"/api/v1/albums/{album['id']}").get_json()["data"]
    restricted_brief = next(
        item for item in album_detail["volumes"] if item["id"] == verified_volume["id"]
    )
    assert restricted_brief["cover_url"] is None
    assert restricted_brief["preview_urls"] == []

    locked_question = client.get(
        f"/api/v1/volumes/{question_volume['id']}"
    ).get_json()["data"]
    assert locked_question["access"]["reason"] == "answer_required"
    assert locked_question["access"]["question"] == "麦田的颜色？"

    wrong = client.post(
        "/api/v1/access/unlock",
        json={"content_type": "volume", "content_id": question_volume["id"], "answer": "黑色"},
    )
    assert wrong.get_json()["data"]["granted"] is False

    right = client.post(
        "/api/v1/access/unlock",
        json={"content_type": "volume", "content_id": question_volume["id"], "answer": "金色"},
    )
    assert right.get_json()["data"]["granted"] is True
    unlocked = client.get(f"/api/v1/volumes/{question_volume['id']}").get_json()["data"]
    assert unlocked["access"]["granted"] is True
    assert len(unlocked["items"]) == 1


def test_volume_delete_recovers_shared_images(app, client):
    admin_login(client)
    album = create_album(client, "回收相册")
    first_volume = create_volume(client, album["id"], "甲卷")
    second_volume = create_volume(client, album["id"], "乙卷")

    image = upload(client, make_image((240, 240, 10)))
    assert set_images(client, first_volume["id"], [image["id"]]).status_code == 200
    assert set_images(client, second_volume["id"], [image["id"]]).status_code == 200

    assert client.delete(f"/api/v1/admin/volumes/{first_volume['id']}").status_code == 200
    with app.app_context():
        row = Image.query.filter_by(hash=image["hash"]).first()
        assert row is not None
        path = (
            app.config["IMAGE_ROOT"]
            + "/"
            + image["hash"][:2]
            + "/"
            + image["hash"][2:4]
            + "/"
            + image["hash"]
            + "."
            + row.ext
        )
        import os

        assert os.path.exists(path)

    assert (
        client.delete(f"/api/v1/admin/volumes/{second_volume['id']}").status_code == 200
    )
    with app.app_context():
        assert Image.query.filter_by(hash=image["hash"]).first() is None
        import os

        assert not os.path.exists(path)
        assert Album.query.filter_by(id=album["id"]).first() is not None


def test_volume_items_include_exif_for_public_and_admin(app, client):
    admin_login(client)
    image = upload(client, make_image((11, 22, 33)))
    with app.app_context():
        row = Image.query.filter_by(hash=image["hash"]).first()
        row.exif = {
            "camera": "Test Cam",
            "lens": "50mm F1.8",
            "aperture": "f/1.8",
            "shutter": "1/125s",
            "iso": 200,
            "focal_length": "50mm",
            "focal_length_35mm": "75mm",
            "taken_at": "2026:01:02 03:04:05",
        }
        db.session.commit()

    album = create_album(client, "EXIF相册")
    volume = create_volume(client, album["id"], "EXIF卷")
    assert set_images(client, volume["id"], [image["id"]]).status_code == 200

    public = client.get(f"/api/v1/volumes/{volume['id']}").get_json()["data"]
    public_exif = public["items"][0]["exif"]
    assert public_exif["camera"] == "Test Cam"
    assert public_exif["lens"] == "50mm F1.8"
    assert public_exif["aperture"] == "f/1.8"
    assert public_exif["shutter"] == "1/125s"
    assert public_exif["iso"] == 200
    assert public_exif["focal_length"] == "50mm"
    assert public_exif["focal_length_35mm"] == "75mm"

    admin = client.get(f"/api/v1/admin/volumes/{volume['id']}").get_json()["data"]
    assert admin["items"][0]["exif"]["camera"] == "Test Cam"
