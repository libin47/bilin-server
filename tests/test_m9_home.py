from __future__ import annotations

import io
from datetime import datetime

from PIL import Image as PILImage

from app.extensions import db
from app.models.album import Album, Volume, VolumeImage
from app.models.comment import Comment
from app.models.content import Blog, BlogCategory, Page
from app.models.friend import Friend
from app.models.game import Game
from app.models.home import HomeTheme
from app.models.image import Image, ImageRef
from app.models.user import OwnerMotto, User
from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD


def admin_login(client):
    response = client.post(
        "/api/v1/admin/auth/login",
        json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
    )
    assert response.status_code == 200


def make_image(color=(30, 90, 160)) -> bytes:
    buffer = io.BytesIO()
    PILImage.new("RGB", (160, 120), color).save(buffer, "JPEG")
    return buffer.getvalue()


def upload(client, color=(30, 90, 160)) -> dict:
    response = client.post(
        "/api/v1/images/upload",
        data={
            "file": (io.BytesIO(make_image(color)), "home.jpg"),
            "purpose": "home",
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 200
    return response.get_json()["data"]


def seed_content(app) -> dict:
    with app.app_context():
        owner = User.query.filter_by(role="owner").first()
        db.session.add(OwnerMotto(user_id=owner.id, content="把日子过成麦田", sort=0))
        category = BlogCategory(name="生活")
        db.session.add(category)
        db.session.flush()
        public_blog = Blog(
            title="公开的星河",
            category_id=category.id,
            content_md="今天去看了星河，很安静。",
        )
        hidden_blog = Blog(
            title="隐藏的星河",
            category_id=category.id,
            access_type="hidden",
            content_md="只给主人看的星河。",
        )
        login_blog = Blog(
            title="登录可见的星河",
            category_id=category.id,
            access_type="login",
            content_md="登录后才能看到的星河。",
        )
        album = Album(name="旅行相册")
        db.session.add(album)
        db.session.flush()
        volume = Volume(album_id=album.id, name="星河相册卷")
        game = Game(
            name="星河旅人",
            score=91,
            completed=True,
            sealed_at=datetime(2026, 5, 20),
            tags=["冒险"],
        )
        friend = Friend(
            nickname="星光",
            url="https://star.example.com",
            status="active",
            description="记录夜空",
        )
        page = Page(title="关于星河", path="about-star", content_md="星河页面")
        db.session.add_all(
            [public_blog, hidden_blog, login_blog, volume, game, friend, page]
        )
        db.session.flush()
        db.session.add_all(
            [
                Comment(
                    nickname="路人",
                    email="guest@demo.local",
                    content="星河真好看",
                    status="read",
                    target_type="blog",
                    target_id=public_blog.id,
                ),
                Comment(
                    nickname="路人",
                    email="guest@demo.local",
                    content="隐藏星河的秘密",
                    status="read",
                    target_type="blog",
                    target_id=hidden_blog.id,
                ),
                Comment(
                    nickname="路人",
                    email="guest@demo.local",
                    content="这本相册里有星河",
                    status="read",
                    target_type="volume",
                    target_id=volume.id,
                ),
            ]
        )
        db.session.commit()
        return {
            "category_id": category.id,
            "album_id": album.id,
            "public_blog_id": public_blog.id,
            "hidden_blog_id": hidden_blog.id,
            "login_blog_id": login_blog.id,
            "volume_id": volume.id,
            "game_id": game.id,
            "page_id": page.id,
        }


def test_home_mode_backgrounds_and_static_aggregate(app, client):
    ids = seed_content(app)
    admin_login(client)

    invalid = client.patch("/api/v1/admin/home/mode", json={"mode": "unknown"})
    assert invalid.status_code == 422

    switched = client.patch("/api/v1/admin/home/mode", json={"mode": "static"})
    assert switched.status_code == 200
    assert switched.get_json()["data"]["mode"] == "static"

    first = upload(client, (20, 60, 120))
    second = upload(client, (90, 120, 60))
    created = client.post(
        "/api/v1/admin/home/backgrounds", json={"image_hash": first["hash"]}
    )
    assert created.status_code == 201
    assert created.get_json()["data"]["image_url"].startswith("http://img.test/")
    assert client.post(
        "/api/v1/admin/home/backgrounds", json={"image_hash": second["hash"]}
    ).status_code == 201
    backgrounds = client.get("/api/v1/admin/home/backgrounds").get_json()["data"]
    assert [row["image_hash"] for row in backgrounds] == [first["hash"], second["hash"]]

    guest = app.test_client()
    home = guest.get("/api/v1/home").get_json()["data"]
    assert home["mode"] == "static"
    assert len(home["backgrounds"]) == 2
    assert home["motto"] == "把日子过成麦田"
    assert [row["title"] for row in home["latest_blogs"]] == [
        "登录可见的星河",
        "公开的星河",
    ]
    assert home["latest_blogs"][0]["restricted"] is True
    assert home["latest_blogs"][1]["restricted"] is False
    assert [row["name"] for row in home["latest_volumes"]] == ["星河相册卷"]
    assert home["latest_games"][0]["name"] == "星河旅人"
    assert home["latest_games"][0]["score"] == 91
    assert [row["nickname"] for row in home["friends"]] == ["星光"]

    config = guest.get("/api/v1/site/config").get_json()["data"]
    assert config["home"]["mode"] == "static"
    assert config["home"]["themes"] == []

    owner_home = client.get("/api/v1/home").get_json()["data"]
    assert "隐藏的星河" in [row["title"] for row in owner_home["latest_blogs"]]

    assert client.delete(
        f"/api/v1/admin/home/backgrounds/{backgrounds[0]['id']}"
    ).status_code == 200
    remaining = client.get("/api/v1/admin/home/backgrounds").get_json()["data"]
    assert [row["image_hash"] for row in remaining] == [second["hash"]]
    with app.app_context():
        assert Image.query.filter_by(hash=first["hash"]).first() is not None
        album = Album.query.filter_by(is_system=True).first()
        volume = Volume.query.filter_by(album_id=album.id, name="首页配置卷").first()
        assert VolumeImage.query.filter_by(volume_id=volume.id).count() == 2


def test_home_theme_crud_images_and_default(app, client):
    admin_login(client)
    board = upload(client, (40, 40, 40))
    base = upload(client, (90, 120, 160))
    display = upload(client, (200, 180, 100))
    click = upload(client, (120, 60, 200))

    invalid = client.post(
        "/api/v1/admin/home/themes",
        json={
            "name": "坏主题",
            "board_hash": board["hash"],
            "interactions": [
                {"x": 10, "y": 10, "scale": 1, "action": "unknown"}
            ],
        },
    )
    assert invalid.status_code == 422
    assert client.post(
        "/api/v1/admin/home/themes",
        json={
            "name": "越界主题",
            "board_hash": board["hash"],
            "interactions": [
                {"x": 120, "y": 10, "scale": 1, "action": "internal", "link": "/blog"}
            ],
        },
    ).status_code == 422
    assert client.post(
        "/api/v1/admin/home/themes",
        json={
            "name": "缩放越界主题",
            "board_hash": board["hash"],
            "interactions": [
                {"x": 50, "y": 50, "scale": 0, "action": "internal", "link": "/blog"}
            ],
        },
    ).status_code == 422

    created = client.post(
        "/api/v1/admin/home/themes",
        json={
            "name": "麦田夜色",
            "board_hash": board["hash"],
            "interactions": [
                {
                    "x": 12.5,
                    "y": 20,
                    "scale": 1.25,
                    "action": "internal",
                    "link": "/blog",
                    "delay_ms": 400,
                    "image_hash": base["hash"],
                    "display_image_hash": display["hash"],
                    "click_image_hash": click["hash"],
                },
                {
                    "x": 60,
                    "y": 55,
                    "scale": 0.5,
                    "action": "popup",
                    "link": "1",
                    "delay_ms": 0,
                },
            ],
        },
    )
    assert created.status_code == 201
    theme = created.get_json()["data"]
    assert theme["is_default"] is True
    assert theme["board_url"].startswith("http://img.test/")
    assert theme["interactions"][0]["image_url"].startswith("http://img.test/")
    assert theme["interactions"][0]["image_hash"] == base["hash"]
    assert theme["interactions"][0]["display_image_url"].startswith("http://img.test/")
    assert theme["interactions"][0]["scale"] == 1.25
    assert theme["interactions"][0]["image_width"] > 0
    assert theme["interactions"][0]["image_height"] > 0
    assert theme["board_width"] > 0
    assert theme["board_height"] > 0

    public_list = app.test_client().get("/api/v1/home/themes").get_json()["data"]
    assert public_list["default_theme_id"] == theme["id"]
    assert [row["name"] for row in public_list["items"]] == ["麦田夜色"]

    detail = app.test_client().get(
        f"/api/v1/home/themes/{theme['id']}"
    ).get_json()["data"]
    assert detail["interactions"][0]["delay_ms"] == 400
    assert detail["interactions"][1]["action"] == "popup"

    with app.app_context():
        album = Album.query.filter_by(is_system=True).first()
        volume = Volume.query.filter_by(album_id=album.id, name="首页配置卷").first()
        assert VolumeImage.query.filter_by(volume_id=volume.id).count() == 4
        assert ImageRef.query.filter_by(ref_type="home_theme", ref_id=theme["id"]).count() == 4

    second = client.post(
        "/api/v1/admin/home/themes",
        json={"name": "第二个主题", "board_hash": board["hash"], "is_default": True},
    ).get_json()["data"]
    themes = client.get("/api/v1/admin/home/themes").get_json()["data"]
    assert {(row["name"], row["is_default"]) for row in themes} == {
        ("麦田夜色", False),
        ("第二个主题", True),
    }

    assert client.post(
        f"/api/v1/admin/home/themes/{theme['id']}/default"
    ).status_code == 200
    assert client.get(f"/api/v1/home/themes/{theme['id']}").get_json()["data"][
        "is_default"
    ] is True

    renamed = client.patch(
        f"/api/v1/admin/home/themes/{theme['id']}", json={"name": "麦田清晨"}
    )
    assert renamed.status_code == 200
    assert renamed.get_json()["data"]["name"] == "麦田清晨"

    assert client.delete(
        f"/api/v1/admin/home/themes/{theme['id']}"
    ).status_code == 200
    with app.app_context():
        assert db.session.get(HomeTheme, theme["id"]) is None
        assert Image.query.filter_by(hash=board["hash"]).first() is not None
        album = Album.query.filter_by(is_system=True).first()
        volume = Volume.query.filter_by(album_id=album.id, name="首页配置卷").first()
        assert VolumeImage.query.filter_by(volume_id=volume.id).count() == 4


def test_search_groups_and_permission_filter(app):
    ids = seed_content(app)
    guest = app.test_client()
    album_id = ids["album_id"]

    result = guest.get("/api/v1/search?q=星河").get_json()["data"]
    groups = {group["type"]: group for group in result["groups"]}
    assert set(groups) == {"blog", "page", "album", "game", "comment"}
    blog_titles = [row["title"] for row in groups["blog"]["items"]]
    assert "公开的星河" in blog_titles
    assert "登录可见的星河" in blog_titles
    assert "隐藏的星河" not in blog_titles
    restricted = {
        row["title"]: row["restricted"] for row in groups["blog"]["items"]
    }
    assert restricted["登录可见的星河"] is True
    assert restricted["公开的星河"] is False
    album_urls = [row["url"] for row in groups["album"]["items"]]
    assert f"/albums/{album_id}/{ids['volume_id']}" in album_urls
    assert groups["page"]["items"][0]["url"] == "/about/about-star"
    assert groups["game"]["items"][0]["url"] == f"/games/{ids['game_id']}"
    comment_urls = {row["url"] for row in groups["comment"]["items"]}
    assert comment_urls == {
        f"/blog/{ids['category_id']}/{ids['public_blog_id']}",
        f"/albums/{album_id}/{ids['volume_id']}",
    }

    owner_snippets = [
        row["snippet"] for row in groups["blog"]["items"] if row["restricted"] is False
    ]
    assert any("星河" in (item or "") for item in owner_snippets)

    empty = guest.get("/api/v1/search?q=")
    assert empty.status_code in {200, 422}
