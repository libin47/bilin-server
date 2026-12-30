from __future__ import annotations

import io
from datetime import date

from PIL import Image as PILImage

from app.extensions import db
from app.models.album import Album, Volume, VolumeImage
from app.models.image import Image, ImageRef
from app.models.trip import Footprint, Trip
from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD


def admin_login(client):
    response = client.post(
        "/api/v1/admin/auth/login",
        json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
    )
    assert response.status_code == 200


def make_image(color=(30, 60, 90), size=(240, 160)) -> bytes:
    buffer = io.BytesIO()
    PILImage.new("RGB", size, color).save(buffer, "JPEG")
    return buffer.getvalue()


def upload(client, color=(30, 60, 90)) -> dict:
    response = client.post(
        "/api/v1/images/upload",
        data={"file": (io.BytesIO(make_image(color)), "fixture.jpg"), "purpose": "content"},
        content_type="multipart/form-data",
    )
    assert response.status_code == 200
    return response.get_json()["data"]


def create_category(client, name="默认分类") -> dict:
    response = client.post("/api/v1/admin/blog-categories", json={"name": name})
    assert response.status_code == 201
    return response.get_json()["data"]


def test_shuoshuo_crud_limits_pagination_and_search(client):
    anonymous = client.application.test_client()
    assert anonymous.post("/api/v1/admin/shuoshuos", json={"content": "x"}).status_code == 401

    admin_login(client)
    created = client.post("/api/v1/admin/shuoshuos", json={"content": "  今天天气不错  "})
    assert created.status_code == 201
    first = created.get_json()["data"]
    assert first["content"] == "今天天气不错"

    assert (
        client.post("/api/v1/admin/shuoshuos", json={"content": "   "}).status_code == 422
    )
    assert (
        client.post("/api/v1/admin/shuoshuos", json={"content": "字" * 501}).status_code
        == 422
    )
    max_ok = client.post("/api/v1/admin/shuoshuos", json={"content": "字" * 500})
    assert max_ok.status_code == 201

    for index in range(3):
        assert (
            client.post(
                "/api/v1/admin/shuoshuos", json={"content": f"第 {index} 条说说"}
            ).status_code
            == 201
        )

    page_one = client.get("/api/v1/shuoshuos?page=1&page_size=2").get_json()["data"]
    assert page_one["total"] == 5
    assert page_one["has_more"] is True
    assert len(page_one["items"]) == 2
    assert page_one["items"][0]["content"] == "第 2 条说说"
    page_three = client.get("/api/v1/shuoshuos?page=3&page_size=2").get_json()["data"]
    assert page_three["has_more"] is False
    assert len(page_three["items"]) == 1
    assert page_three["items"][0]["id"] == first["id"]
    assert (
        client.get("/api/v1/shuoshuos?page_size=51").status_code == 422
    )

    updated = client.patch(
        f"/api/v1/admin/shuoshuos/{first['id']}", json={"content": "改过的说说"}
    )
    assert updated.status_code == 200
    assert updated.get_json()["data"]["content"] == "改过的说说"
    assert updated.get_json()["data"]["created_at"] is not None

    search = client.get("/api/v1/search?q=改过").get_json()["data"]
    groups = {group["type"]: group for group in search["groups"]}
    assert "shuoshuo" in groups
    assert groups["shuoshuo"]["items"][0]["url"] == f"/shuoshuo?id={first['id']}"

    assert client.delete(f"/api/v1/admin/shuoshuos/{first['id']}").status_code == 200
    assert client.delete(f"/api/v1/admin/shuoshuos/{first['id']}").status_code == 404
    assert client.get("/api/v1/shuoshuos").get_json()["data"]["total"] == 4


def test_collections_sites_crud_filters_and_archiving(app, client):
    admin_login(client)
    cover = upload(client, (10, 120, 200))
    other = upload(client, (200, 60, 10))

    created = client.post(
        "/api/v1/admin/collections",
        json={
            "name": "设计工具",
            "tags": ["设计", "工具"],
            "description": "常用的设计资源导航",
            "url": "https://example.com/tools",
            "cover_hash": cover["hash"],
        },
    )
    assert created.status_code == 201, created.get_json()
    item = created.get_json()["data"]
    assert item["cover_url"].startswith("http://img.test/")
    assert item["tags"] == ["设计", "工具"]

    with app.app_context():
        volume = Volume.query.filter_by(name="收藏卷").first()
        assert volume is not None
        image = Image.query.filter_by(hash=cover["hash"]).first()
        assert (
            VolumeImage.query.filter_by(
                volume_id=volume.id, image_id=image.id
            ).first()
            is not None
        )
        assert (
            ImageRef.query.filter_by(
                image_id=image.id, ref_type="collection", ref_id=item["id"], slot="cover"
            ).first()
            is not None
        )

    second = client.post(
        "/api/v1/admin/collections",
        json={
            "name": "摄影灵感",
            "tags": ["摄影"],
            "description": "灵感收集",
            "url": "https://example.com/photo",
        },
    )
    assert second.status_code == 201

    assert (
        client.post(
            "/api/v1/admin/collections",
            json={"name": "坏链接", "url": "javascript:alert(1)"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/admin/collections", json={"name": " ", "url": "https://x.test"}
        ).status_code
        == 422
    )

    listing = client.get("/api/v1/collections").get_json()["data"]
    assert listing["total"] == 2
    assert [row["name"] for row in listing["items"]] == ["摄影灵感", "设计工具"]
    assert {"tag": "设计", "count": 1} in listing["tags"]

    tagged = client.get("/api/v1/collections?tag=设计").get_json()["data"]
    assert [row["id"] for row in tagged["items"]] == [item["id"]]
    searched = client.get("/api/v1/collections?q=灵感").get_json()["data"]
    assert [row["id"] for row in searched["items"]] == [second.get_json()["data"]["id"]]

    patched = client.patch(
        f"/api/v1/admin/collections/{item['id']}",
        json={"cover_hash": other["hash"], "tags": ["工具"]},
    )
    assert patched.status_code == 200
    assert patched.get_json()["data"]["tags"] == ["工具"]
    assert patched.get_json()["data"]["cover_hash"] == other["hash"]

    site = client.post(
        "/api/v1/admin/sites",
        json={
            "name": "我的博客",
            "tags": ["主站"],
            "description": "主要更新",
            "url": "https://blog.example.com",
            "cover_hash": cover["hash"],
        },
    )
    assert site.status_code == 201, site.get_json()
    site_data = site.get_json()["data"]
    with app.app_context():
        volume = Volume.query.filter_by(name="站点卷").first()
        assert volume is not None and len(volume.images) >= 1
        assert (
            ImageRef.query.filter_by(
                ref_type="site", ref_id=site_data["id"], slot="cover"
            ).first()
            is not None
        )

    public_sites = client.get("/api/v1/sites?tag=主站").get_json()["data"]
    assert [row["id"] for row in public_sites["items"]] == [site_data["id"]]

    assert client.delete(f"/api/v1/admin/collections/{item['id']}").status_code == 200
    assert client.delete(f"/api/v1/admin/sites/{site_data['id']}").status_code == 200
    assert client.get("/api/v1/collections").get_json()["data"]["total"] == 1
    assert client.get("/api/v1/sites").get_json()["data"]["total"] == 0


def test_timeline_aggregates_access_and_pagination(app, client):
    client.application.config["GAME_COVER_PROVIDER"] = "placeholder"
    admin_login(client)
    category = create_category(client)
    blog = client.post(
        "/api/v1/admin/blogs",
        json={"title": "公开随笔", "category_id": category["id"], "content_md": "正文内容"},
    ).get_json()["data"]
    restricted_blog = client.post(
        "/api/v1/admin/blogs",
        json={
            "title": "提问随笔",
            "category_id": category["id"],
            "content_md": "秘密正文",
            "access_type": "question",
            "access_payload": {"question": "问题", "answers": ["答案"]},
        },
    ).get_json()["data"]
    hidden_blog = client.post(
        "/api/v1/admin/blogs",
        json={
            "title": "隐藏随笔",
            "category_id": category["id"],
            "content_md": "",
            "access_type": "hidden",
        },
    ).get_json()["data"]
    client.post("/api/v1/admin/shuoshuos", json={"content": "说说内容"})
    playing = client.post(
        "/api/v1/admin/games",
        json={
            "name": "正在玩",
            "status": "playing",
            "started_at": "2026-01-01T00:00:00Z",
        },
    ).get_json()["data"]
    client.post(
        "/api/v1/admin/games",
        json={
            "name": "已封存",
            "status": "unfinished",
            "sealed_at": "2026-02-01T00:00:00Z",
        },
    )

    with app.app_context():
        album = Album(name="时间轴相册", is_system=False)
        db.session.add(album)
        db.session.flush()
        volume = Volume(album_id=album.id, name="时间轴卷", description="卷说明")
        db.session.add(volume)
        trip = Trip(
            name="一次旅行",
            description="行程说明",
            start_date=date(2026, 3, 5),
            end_date=date(2026, 3, 8),
        )
        db.session.add(trip)
        db.session.flush()
        footprint = Footprint(
            trip_id=trip.id,
            type="travel",
            arrive_date=date(2026, 3, 6),
            city="杭州",
            title="西湖",
            description="走过西湖",
        )
        db.session.add(footprint)
        db.session.commit()

    owner_client = client
    result = owner_client.get("/api/v1/timeline?page_size=50").get_json()["data"]
    assert [game["name"] for game in result["now_playing"]] == ["正在玩"]
    types = {event["type"] for event in result["items"]}
    assert {"shuoshuo", "blog", "volume", "game", "trip", "footprint"} <= types
    assert result["total"] >= 8
    assert result["has_more"] is False
    assert any(event["key"].startswith(f"shuoshuo-") for event in result["items"])

    paged_one = owner_client.get("/api/v1/timeline?page=1&page_size=3").get_json()["data"]
    paged_two = owner_client.get("/api/v1/timeline?page=2&page_size=3").get_json()["data"]
    assert paged_one["has_more"] is True
    keys_one = [event["key"] for event in paged_one["items"]]
    keys_two = [event["key"] for event in paged_two["items"]]
    assert len(keys_one) == 3 and len(keys_two) == 3
    assert set(keys_one).isdisjoint(keys_two)

    # 游客视角：隐藏随笔不出现，提问随笔受限且不泄露内容
    anonymous = app.test_client()
    public = anonymous.get("/api/v1/timeline?page_size=50").get_json()["data"]
    keys = {event["key"] for event in public["items"]}
    assert f"blog-{blog['id']}" in keys
    assert f"blog-{hidden_blog['id']}" not in keys
    restricted = [
        event
        for event in public["items"]
        if event["key"] == f"blog-{restricted_blog['id']}"
    ][0]
    assert restricted["restricted"] is True
    assert restricted["summary"] == ""
    owner_restricted = [
        event
        for event in owner_client.get("/api/v1/timeline?page_size=50")
        .get_json()["data"]["items"]
        if event["key"] == f"blog-{restricted_blog['id']}"
    ][0]
    assert owner_restricted["restricted"] is False
    assert owner_restricted["summary"] != ""


def test_settings_new_fields_and_game_key(app, client):
    admin_login(client)
    saved = client.put(
        "/api/v1/admin/settings/site",
        json={
            "about_desc": "这里是关于副标题",
            "about_default_path": "/about-me/",
            "collection_gallery_desc": "奇珍异宝副标题",
            "site_gallery_desc": "我的站点副标题",
        },
    )
    assert saved.status_code == 200, saved.get_json()
    data = saved.get_json()["data"]
    assert data["about_desc"] == "这里是关于副标题"
    assert data["about_default_path"] == "about-me"
    assert data["collection_gallery_desc"] == "奇珍异宝副标题"
    assert data["site_gallery_desc"] == "我的站点副标题"

    assert (
        client.put(
            "/api/v1/admin/settings/site", json={"about_default_path": "Bad Path"}
        ).status_code
        == 422
    )
    cleared = client.put(
        "/api/v1/admin/settings/site", json={"about_default_path": ""}
    )
    assert cleared.status_code == 200
    assert cleared.get_json()["data"]["about_default_path"] == ""

    secret = "sgdb-secret-key-123"
    game_saved = client.put(
        "/api/v1/admin/settings/game", json={"steamgriddb_api_key": secret}
    )
    assert game_saved.status_code == 200
    assert game_saved.get_json()["data"] == {"steamgriddb_api_key_set": True}
    assert secret not in game_saved.get_data(as_text=True)

    payload = client.get("/api/v1/admin/settings")
    assert payload.status_code == 200
    assert payload.get_json()["data"]["game"] == {"steamgriddb_api_key_set": True}
    assert secret not in payload.get_data(as_text=True)

    public = app.test_client().get("/api/v1/site/config")
    public_data = public.get_json()["data"]
    assert public_data["site"]["about_desc"] == "这里是关于副标题"
    assert public_data["site"]["collection_gallery_desc"] == "奇珍异宝副标题"
    assert public_data["site"]["site_gallery_desc"] == "我的站点副标题"
    assert "about_default_path" in public_data["site"]
    assert secret not in public.get_data(as_text=True)

    cleared_key = client.put(
        "/api/v1/admin/settings/game", json={"clear_steamgriddb_api_key": True}
    )
    assert cleared_key.status_code == 200
    assert cleared_key.get_json()["data"] == {"steamgriddb_api_key_set": False}


def test_api_version_exposed_in_site_config_and_health(app, client):
    app.config["APP_VERSION"] = "9.8.7"
    site = client.get("/api/v1/site/config")
    assert site.status_code == 200
    assert site.get_json()["data"]["api_version"] == "9.8.7"
    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.get_json()["data"] == {"status": "up", "version": "9.8.7"}


def test_game_status_hours_and_cover_candidates(app, client, monkeypatch):
    client.application.config["GAME_COVER_PROVIDER"] = "placeholder"
    admin_login(client)
    game = client.post(
        "/api/v1/admin/games",
        json={
            "name": "测试游戏",
            "status": "unfinished",
            "playtime_minutes": 90,
            "sealed_at": "2025-05-01T00:00:00Z",
        },
    ).get_json()["data"]
    assert game["status_label"] == "弃坑"
    assert game["playtime_hours"] == 1.5
    assert client.get(f"/api/v1/games/{game['id']}").get_json()["data"][
        "status_label"
    ] == "弃坑"

    from app.services import game_covers

    monkeypatch.setattr(
        game_covers,
        "steam_store_candidates",
        lambda query: {
            "cover": [{"url": "https://cdn.akamai.steamstatic.com/a.jpg", "label": "c"}],
            "banner": [],
        },
    )
    monkeypatch.setattr(
        game_covers,
        "steamgriddb_candidates",
        lambda query: {
            "cover": [],
            "banner": [
                {"url": "https://cdn2.steamgriddb.com/b.jpg", "label": "b"}
            ],
        },
    )
    candidates = client.post(
        f"/api/v1/admin/games/{game['id']}/cover-candidates", json={"query": "Test"}
    )
    assert candidates.status_code == 200, candidates.get_json()
    cand_data = candidates.get_json()["data"]
    assert cand_data["steam"]["cover"][0]["url"].endswith("/a.jpg")
    assert cand_data["steamgriddb"]["banner"][0]["url"].endswith("/b.jpg")

    with app.app_context():
        from app.models.game import Game

        before = Image.query.count()
        old_row = db.session.get(Game, game["id"])
        old_cover = old_row.cover_hash
        old_banner = old_row.banner_hash

    monkeypatch.setattr(
        game_covers, "_download", lambda url, timeout: make_image((90, 10, 10))
    )
    rejected = client.post(
        f"/api/v1/admin/games/{game['id']}/cover-select",
        json={"cover_url": "https://evil.example.com/a.jpg"},
    )
    assert rejected.status_code == 422

    selected = client.post(
        f"/api/v1/admin/games/{game['id']}/cover-select",
        json={
            "cover_url": "https://cdn.akamai.steamstatic.com/steam/apps/1/library_600x900.jpg"
        },
    )
    assert selected.status_code == 200, selected.get_json()
    result = selected.get_json()["data"]
    assert result["source"] == "selected"
    assert result["updated"] == ["cover"]
    assert result["cover_url"] != old_cover
    with app.app_context():
        assert Image.query.count() == before + 1
        from app.models.game import Game

        row = db.session.get(Game, game["id"])
        assert row.cover_hash is not None
        assert row.banner_hash == old_banner


def test_home_new_sections_and_pages_about(client):
    admin_login(client)
    client.post("/api/v1/admin/shuoshuos", json={"content": "首页说说"})
    client.post(
        "/api/v1/admin/collections",
        json={"name": "收藏一", "tags": ["T"], "description": "收藏描述", "url": "https://a.test"},
    )
    client.post(
        "/api/v1/admin/sites",
        json={"name": "站点一", "tags": ["S"], "description": "站点描述", "url": "https://b.test"},
    )
    page = client.post(
        "/api/v1/admin/pages",
        json={"title": "关于我", "path": "about-me", "content_md": "这是关于我的正文内容"},
    )
    assert page.status_code == 201

    home = client.get("/api/v1/home").get_json()["data"]
    assert home["latest_shuoshuo"][0]["content"] == "首页说说"
    assert home["latest_collections"][0]["name"] == "收藏一"
    assert home["latest_sites"][0]["name"] == "站点一"
    assert home["pages"][0]["path"] == "about-me"
    assert "这是关于我的正文内容" in home["pages"][0]["summary"]

    pages = client.get("/api/v1/pages").get_json()["data"]
    assert pages[0]["path"] == "about-me"
    assert "关于我的正文" in pages[0]["summary"]

    search = client.get("/api/v1/search?q=关于我").get_json()["data"]
    page_group = [group for group in search["groups"] if group["type"] == "page"][0]
    assert page_group["items"][0]["url"] == "/about/about-me"
