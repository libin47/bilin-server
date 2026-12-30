from __future__ import annotations

import io

from PIL import Image as PILImage

from app.extensions import db
from app.models.album import Volume, VolumeImage
from app.models.game import Game
from app.models.image import Image, ImageRef
from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD


def admin_login(client):
    response = client.post(
        "/api/v1/admin/auth/login",
        json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
    )
    assert response.status_code == 200


def make_image(color=(30, 60, 90)) -> bytes:
    buffer = io.BytesIO()
    PILImage.new("RGB", (240, 160), color).save(buffer, "JPEG")
    return buffer.getvalue()


def upload(client, color=(30, 60, 90)) -> dict:
    response = client.post(
        "/api/v1/images/upload",
        data={"file": (io.BytesIO(make_image(color)), "game.jpg"), "purpose": "content"},
        content_type="multipart/form-data",
    )
    assert response.status_code == 200
    return response.get_json()["data"]


def create_game(client, name="艾尔登法环", **extra) -> dict:
    payload = {
        "name": name,
        "sealed_at": "2023-06-01T00:00:00Z",
        "score": 95,
        "completed": True,
        "platform": "PC",
        "tags": ["RPG", "开放世界"],
    }
    payload.update(extra)
    response = client.post("/api/v1/admin/games", json=payload)
    assert response.status_code == 201, response.get_json()
    return response.get_json()["data"]


def volume_image_count(app, volume_id: int) -> int:
    with app.app_context():
        return VolumeImage.query.filter_by(volume_id=volume_id).count()


def system_volume_id(app, name: str) -> int:
    with app.app_context():
        return Volume.query.filter_by(name=name).first().id


def test_game_crud_ordering_and_filters(client):
    admin_login(client)
    older = create_game(
        client,
        "只狼",
        sealed_at="2023-01-01T00:00:00Z",
        tags=["动作"],
        completed=False,
        score=90,
    )
    middle = create_game(
        client,
        "艾尔登法环",
        sealed_at="2024-01-05T00:00:00Z",
        art_query="Elden Ring",
    )
    newer = create_game(
        client,
        "黑神话：悟空",
        sealed_at="2025-02-01T00:00:00Z",
        tags=["动作", "国产"],
        completed=False,
    )

    listing = client.get("/api/v1/games").get_json()["data"]
    assert [row["id"] for row in listing["items"]] == [
        newer["id"],
        middle["id"],
        older["id"],
    ]
    assert listing["items"][0]["cover_url"] is not None
    assert listing["items"][0]["banner_url"] is not None

    completed = client.get("/api/v1/games?completed=true").get_json()["data"]
    assert [row["id"] for row in completed["items"]] == [middle["id"]]

    tagged = client.get("/api/v1/games?tag=动作").get_json()["data"]
    assert {row["id"] for row in tagged["items"]} == {older["id"], newer["id"]}

    tags = client.get("/api/v1/games/tags").get_json()["data"]["items"]
    assert {"tag": "动作", "count": 2} in tags

    detail = client.get(f"/api/v1/games/{middle['id']}").get_json()["data"]
    assert detail["prev_id"] == newer["id"]
    assert detail["next_id"] == older["id"]

    admin_detail = client.get(f"/api/v1/admin/games/{middle['id']}").get_json()["data"]
    assert admin_detail["art_query"] == "Elden Ring"

    updated = client.patch(
        f"/api/v1/admin/games/{middle['id']}",
        json={
            "score": 88,
            "score_items": [
                {"name": "画面", "score": 92, "comment": "美术出色"},
                {"name": "优化", "score": 70},
            ],
            "review_title": "年度最佳",
            "review_md": "## 评价\n\n非常耐玩。",
        },
    )
    assert updated.status_code == 200
    body = updated.get_json()["data"]
    assert body["score"] == 88
    assert body["review_title"] == "年度最佳"
    assert len(body["score_items"]) == 2
    assert body["score_items"][0]["comment"] == "美术出色"

    assert (
        client.patch(
            f"/api/v1/admin/games/{middle['id']}", json={"score": 120}
        ).status_code
        == 422
    )

    assert client.delete(f"/api/v1/admin/games/{middle['id']}").status_code == 200
    assert client.get("/api/v1/games").get_json()["data"]["total"] == 2

    admin_list = client.get("/api/v1/admin/games").get_json()["data"]
    assert admin_list["total"] == 2
    assert "cover_hash" in admin_list["items"][0]


def test_game_images_archive_and_volume_move(app, client):
    admin_login(client)
    cover = upload(client, (10, 20, 30))
    banner = upload(client, (40, 50, 60))
    content = upload(client, (70, 80, 90))

    game = create_game(
        client,
        "空洞骑士",
        cover_hash=cover["hash"],
        banner_hash=banner["hash"],
        review_md=f"开篇 ![截图]({content['url']})",
    )

    with app.app_context():
        slots = {
            row.slot
            for row in ImageRef.query.filter_by(ref_type="game", ref_id=game["id"]).all()
        }
        assert slots == {"cover", "banner", "content"}

    cover_volume_id = system_volume_id(app, "游戏封面卷")
    content_volume_id = system_volume_id(app, "游戏卷")
    assert volume_image_count(app, cover_volume_id) == 2
    assert volume_image_count(app, content_volume_id) == 1

    album = client.post(
        "/api/v1/admin/albums", json={"name": "游戏收藏册"}
    ).get_json()["data"]
    volume = client.post(
        "/api/v1/admin/volumes",
        json={"album_id": album["id"], "name": "游戏卷"},
    ).get_json()["data"]

    moved = client.patch(
        f"/api/v1/admin/games/{game['id']}", json={"volume_id": volume["id"]}
    )
    assert moved.status_code == 200
    assert moved.get_json()["data"]["volume_name"] == "游戏卷"
    assert volume_image_count(app, volume["id"]) == 3
    assert volume_image_count(app, cover_volume_id) == 0
    assert volume_image_count(app, content_volume_id) == 0

    assert client.delete(f"/api/v1/admin/games/{game['id']}").status_code == 200
    assert volume_image_count(app, volume["id"]) == 3
    with app.app_context():
        assert Game.query.filter_by(id=game["id"]).first() is None
        assert Image.query.count() == 3


def test_cover_provider_priority(app, monkeypatch):
    from app.services import game_covers

    calls: list[str] = []

    def fake_steam(query, slots):
        calls.append("steam")
        assert query == "1245620"
        return {"cover": b"cover-bytes"} if "cover" in slots else {}

    def fake_griddb(query, slots):
        calls.append("steamgriddb")
        return {"banner": b"banner-bytes"} if "banner" in slots else {}

    monkeypatch.setattr(game_covers, "steam_store_assets", fake_steam)
    monkeypatch.setattr(game_covers, "steamgriddb_assets", fake_griddb)
    with app.app_context():
        assets, source = game_covers.fetch_assets("1245620", {"cover", "banner"})
    assert calls == ["steam", "steamgriddb"]
    assert set(assets) == {"cover", "banner"}
    assert source == "steam+steamgriddb"


def test_game_cover_fetch_and_comments(app, client):
    admin_login(client)
    game = create_game(client, "星露谷物语", sealed_at="2022-03-01T00:00:00Z")

    assert game["cover_url"]
    assert game["banner_url"]
    cover_volume_id = system_volume_id(app, "游戏封面卷")
    assert volume_image_count(app, cover_volume_id) == 2

    fetched = client.post(f"/api/v1/admin/games/{game['id']}/fetch-cover", json={})
    assert fetched.status_code == 200
    result = fetched.get_json()["data"]
    assert result["source"] == "none"
    assert result["updated"] == []
    forced = client.post(
        f"/api/v1/admin/games/{game['id']}/fetch-cover", json={"force": True}
    )
    assert forced.status_code == 200
    assert set(forced.get_json()["data"]["updated"]) == {"cover", "banner"}

    client.post("/api/v1/admin/auth/logout")
    client.post("/api/v1/auth/logout")
    created = client.post(
        "/api/v1/comments",
        json={
            "target_type": "game",
            "target_id": game["id"],
            "content": "这款游戏真治愈。",
            "nickname": "农夫",
            "email": "farmer@test.local",
        },
    )
    assert created.status_code == 201

    listing = client.get(
        f"/api/v1/comments?target_type=game&target_id={game['id']}"
    ).get_json()["data"]
    assert len(listing["items"]) == 1

    admin_login(client)
    rows = client.get("/api/v1/admin/comments?status=all").get_json()["data"]["items"]
    comment_row = [row for row in rows if row["kind"] == "comment"][0]
    assert comment_row["target_title"] == "星露谷物语"
