from __future__ import annotations

import io

from PIL import Image as PILImage

from app.extensions import db
from app.models.image import Image
from app.models.setting import Setting
from app.services import geo as geo_service
from app.services.settings import get_setting, set_setting
from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD

MAP_KEY = "map-secret-key-123"


def _admin_client(app):
    client = app.test_client()
    response = client.post(
        "/api/v1/admin/auth/login",
        json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
    )
    assert response.status_code == 200
    return client


def _upload_png(client, color=(120, 80, 200)) -> str:
    buffer = io.BytesIO()
    PILImage.new("RGB", (16, 16), color).save(buffer, format="PNG")
    buffer.seek(0)
    response = client.post(
        "/api/v1/images/upload",
        data={"file": (buffer, "test.png"), "purpose": "system"},
        content_type="multipart/form-data",
    )
    assert response.status_code == 200, response.get_json()
    return response.get_json()["data"]["hash"]


def _img_url(digest: str, ext: str = "png") -> str:
    return f"http://img.test/{digest}.{ext}"


def test_settings_and_owner_accept_image_host_urls(app):
    client = _admin_client(app)
    logo = _upload_png(client, (1, 2, 3))
    icon = _upload_png(client, (4, 5, 6))
    avatar = _upload_png(client, (7, 8, 9))

    response = client.put(
        "/api/v1/admin/settings/site",
        json={
            "logo_hash": _img_url(logo),
            "icon_hash": _img_url(icon),
            "login_bg_owner_hash": f"http://img.test/t/200/{icon}.webp",
        },
    )
    assert response.status_code == 200, response.get_json()
    data = response.get_json()["data"]
    assert data["logo_hash"] == logo
    assert data["icon_hash"] == icon
    assert data["login_bg_owner_hash"] == icon
    with app.app_context():
        assert get_setting("site.logo_hash") == logo
        assert get_setting("site.icon_hash") == icon

    profile = client.patch(
        "/api/v1/admin/owner", json={"avatar_hash": _img_url(avatar)}
    )
    assert profile.status_code == 200, profile.get_json()
    assert profile.get_json()["data"]["avatar_hash"] == avatar

    cleared = client.put(
        "/api/v1/admin/settings/site", json={"logo_hash": None}
    )
    assert cleared.status_code == 200
    assert cleared.get_json()["data"]["logo_hash"] == ""


def test_all_cover_positions_accept_image_host_urls(app):
    client = _admin_client(app)
    first = _upload_png(client, (10, 20, 30))
    second = _upload_png(client, (40, 50, 60))

    album = client.post(
        "/api/v1/admin/albums",
        json={"name": "URL 相册", "cover_hash": _img_url(first)},
    )
    assert album.status_code == 201, album.get_json()
    album_data = album.get_json()["data"]
    assert album_data["cover_url"] == _img_url(first)
    album_id = album_data["id"]

    volume = client.post(
        "/api/v1/admin/volumes",
        json={"album_id": album_id, "name": "URL 卷"},
    )
    assert volume.status_code == 201, volume.get_json()
    volume_id = volume.get_json()["data"]["id"]

    images = client.get("/api/v1/admin/images", query_string={"page_size": 100})
    assert images.status_code == 200
    rows = images.get_json()["data"]["items"]
    ids = {row["hash"]: row["id"] for row in rows}
    volume_images = client.put(
        f"/api/v1/admin/volumes/{volume_id}/images",
        json={
            "items": [{"image_id": ids[first]}, {"image_id": ids[second]}],
            "cover_hash": _img_url(first),
        },
    )
    assert volume_images.status_code == 200, volume_images.get_json()
    assert volume_images.get_json()["data"]["cover_url"] == _img_url(first)

    game = client.post(
        "/api/v1/admin/games",
        json={
            "name": "URL 游戏",
            "cover_hash": _img_url(first),
            "banner_hash": _img_url(second),
        },
    )
    assert game.status_code == 201, game.get_json()
    game_data = game.get_json()["data"]
    assert game_data["cover_url"] == _img_url(first)
    assert game_data["banner_url"] == _img_url(second)

    background = client.post(
        "/api/v1/admin/home/backgrounds", json={"image_hash": _img_url(first)}
    )
    assert background.status_code == 201, background.get_json()

    theme = client.post(
        "/api/v1/admin/home/themes",
        json={
            "name": "URL 主题",
            "board_hash": _img_url(first),
            "interactions": [
                {
                    "x": 10,
                    "y": 10,
                    "scale": 1,
                    "action": "internal",
                    "link": "/blogs",
                    "image_hash": _img_url(first),
                    "display_image_hash": _img_url(second),
                    "click_image_hash": _img_url(second),
                }
            ],
        },
    )
    assert theme.status_code == 201, theme.get_json()
    interactions = theme.get_json()["data"]["interactions"]
    assert interactions[0]["image_hash"] == first
    assert interactions[0]["display_image_hash"] == second
    assert interactions[0]["click_image_hash"] == second

    category = client.post(
        "/api/v1/admin/blog-categories",
        json={"name": "URL 分类", "cover_hash": _img_url(first)},
    )
    assert category.status_code == 201, category.get_json()
    assert category.get_json()["data"]["cover_url"] == _img_url(first)


def test_image_url_validation_errors(app):
    client = _admin_client(app)
    digest = _upload_png(client)
    missing = "a" * 64

    cases = [
        f"http://evil.test/{digest}.png",
        f"https://img.test/{digest}.png",
        f"http://img.test:8080/{digest}.png",
        f"ftp://img.test/{digest}.png",
        f"/{digest}.png",
        f"img.test/{digest}.png",
        "http://img.test/not-a-hash.png",
        _img_url(missing),
        _img_url(digest, "jpg"),
        f"http://img.test/{digest}.png?x=1",
        f"http://img.test/{digest}.png#frag",
        f"http://img.test/t/999/{digest}.webp",
        f"http://img.test/other/{digest}.png",
    ]
    for value in cases:
        response = client.put(
            "/api/v1/admin/settings/site", json={"logo_hash": value}
        )
        assert response.status_code == 422, (value, response.get_json())

    with app.app_context():
        set_setting("image.base_url", "ftp://bad.test")
        db.session.commit()
    invalid_base = client.put(
        "/api/v1/admin/settings/site", json={"logo_hash": _img_url(digest)}
    )
    assert invalid_base.status_code == 422
    assert "图床基础 URL" in invalid_base.get_json()["message"]

    with app.app_context():
        set_setting("image.base_url", "")
        db.session.commit()
    fallback = client.put(
        "/api/v1/admin/settings/site", json={"logo_hash": _img_url(digest)}
    )
    assert fallback.status_code == 200, fallback.get_json()
    assert fallback.get_json()["data"]["logo_hash"] == digest


def test_map_connectivity_test_for_providers_and_failures(app, monkeypatch):
    client = _admin_client(app)
    anonymous = app.test_client()
    assert (
        anonymous.post("/api/v1/admin/settings/map/test", json={}).status_code
        == 401
    )

    no_key = client.post("/api/v1/admin/settings/map/test", json={})
    assert no_key.status_code == 422
    assert "Key" in no_key.get_json()["message"]

    def fake_http(url: str) -> dict:
        if "restapi.amap.com" in url:
            return {
                "status": "1",
                "geocodes": [
                    {
                        "formatted_address": "北京市东城区",
                        "adcode": "110101",
                        "province": "北京市",
                        "city": "北京市",
                        "district": "东城区",
                        "location": "116.4,39.9",
                    }
                ],
            }
        if "apis.map.qq.com" in url:
            return {
                "status": 0,
                "result": {
                    "title": "北京市",
                    "address": "北京市",
                    "location": {"lat": 39.9, "lng": 116.4},
                    "ad_info": {"adcode": "110000"},
                    "address_components": {
                        "province": "北京市",
                        "city": "北京市",
                        "district": "东城区",
                    },
                },
            }
        if "geocoding/v3" in url:
            return {
                "status": 0,
                "result": {
                    "location": {"lat": 39.9, "lng": 116.4},
                    "confidence": 80,
                },
            }
        return {
            "status": 0,
            "result": {
                "formatted_address": "北京市东城区",
                "addressComponent": {
                    "street": "东华门街道",
                    "adcode": "110101",
                    "province": "北京市",
                    "city": "北京市",
                    "district": "东城区",
                },
            },
        }

    monkeypatch.setattr(geo_service, "_http_json", fake_http)
    for provider in ("amap", "tencent", "baidu"):
        saved = client.put(
            "/api/v1/admin/settings/map",
            json={"provider": provider, "key": MAP_KEY},
        )
        assert saved.status_code == 200
        tested = client.post(
            "/api/v1/admin/settings/map/test", json={"keyword": "北京"}
        )
        assert tested.status_code == 200, (provider, tested.get_json())
        payload = tested.get_json()["data"]
        assert payload["ok"] is True
        assert payload["provider"] == provider
        assert payload["keyword"] == "北京"
        assert payload["count"] >= 1
        assert payload["sample"]["source"] == provider
        assert MAP_KEY not in tested.get_data(as_text=True)

    client.put("/api/v1/admin/settings/map", json={"provider": "amap"})
    monkeypatch.setattr(
        geo_service,
        "_http_json",
        lambda url: {"status": "0", "info": "INVALID_KEY"},
    )
    failed = client.post("/api/v1/admin/settings/map/test", json={})
    assert failed.status_code == 502
    assert "INVALID_KEY" in failed.get_json()["message"]
    assert MAP_KEY not in failed.get_data(as_text=True)

    monkeypatch.setattr(
        geo_service,
        "_http_json",
        lambda url: (_ for _ in ()).throw(geo_service.ApiError(502, "地图服务请求失败")),
    )
    down = client.post("/api/v1/admin/settings/map/test", json={})
    assert down.status_code == 502


def test_public_site_config_never_exposes_map_key(app):
    client = _admin_client(app)
    saved = client.put(
        "/api/v1/admin/settings/map", json={"provider": "tencent", "key": MAP_KEY}
    )
    assert saved.status_code == 200
    response = app.test_client().get("/api/v1/site/config")
    assert response.status_code == 200
    assert MAP_KEY not in response.get_data(as_text=True)
    assert "key" not in response.get_json()["data"].get("map", {})
