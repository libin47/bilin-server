from __future__ import annotations

import json

from app.extensions import db
from app.services import region as region_service
from app.services.settings import set_setting
from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD


def admin_login(client):
    response = client.post(
        "/api/v1/admin/auth/login",
        json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
    )
    assert response.status_code == 200


def create_blog(client, category_id: int, title="博文", **extra) -> dict:
    payload = {
        "title": title,
        "category_id": category_id,
        "content_md": "正文内容",
        "access_type": "public",
    }
    payload.update(extra)
    response = client.post("/api/v1/admin/blogs", json=payload)
    assert response.status_code == 201, response.get_json()
    return response.get_json()["data"]


def create_footprint(client, title="西湖漫步") -> dict:
    trip = client.post(
        "/api/v1/admin/trips", json={"name": "足迹测试行程", "description": ""}
    )
    assert trip.status_code == 201
    response = client.post(
        "/api/v1/admin/footprints",
        json={
            "trip_id": trip.get_json()["data"]["id"],
            "type": "travel",
            "arrive_date": "2026-05-01",
            "leave_date": "2026-05-02",
            "city": "杭州市",
            "district": "西湖区",
            "adcode": "330106",
            "title": title,
            "tile_name": "西湖",
            "description": "",
        },
    )
    assert response.status_code == 201, response.get_json()
    return response.get_json()["data"]


def test_blog_footprint_validation_detail_filter_and_positions(client):
    admin_login(client)
    footprint = create_footprint(client)
    category = client.post(
        "/api/v1/admin/blog-categories", json={"name": "足迹联动"}
    ).get_json()["data"]

    invalid = client.post(
        "/api/v1/admin/blogs",
        json={
            "title": "无效足迹",
            "category_id": category["id"],
            "content_md": "正文",
            "access_type": "public",
            "footprint_id": 999999,
        },
    )
    assert invalid.status_code == 422

    first = create_blog(
        client, category["id"], title="西湖的早晨", footprint_id=footprint["id"]
    )
    assert first["footprint_id"] == footprint["id"]
    assert first["footprint"]["id"] == footprint["id"]
    assert first["footprint"]["name"] == "西湖漫步"
    assert first["footprint"]["adcode"] == "330106"

    second = create_blog(client, category["id"], title="没有足迹")

    invalid_patch = client.patch(
        f"/api/v1/admin/blogs/{second['id']}", json={"footprint_id": 999999}
    )
    assert invalid_patch.status_code == 422

    detail_first = client.get(f"/api/v1/blogs/{first['id']}").get_json()["data"]
    assert detail_first["footprint"]["name"] == "西湖漫步"
    assert detail_first["position"] == 1
    assert detail_first["total"] == 2
    assert detail_first["next_id"] == second["id"]

    detail_second = client.get(f"/api/v1/blogs/{second['id']}").get_json()["data"]
    assert detail_second["footprint"] is None
    assert detail_second["position"] == 2
    assert detail_second["total"] == 2
    assert detail_second["prev_id"] == first["id"]

    filtered = client.get(
        f"/api/v1/blogs?footprint_id={footprint['id']}&page_size=50"
    ).get_json()["data"]
    assert [item["id"] for item in filtered["items"]] == [first["id"]]

    linked = client.patch(
        f"/api/v1/admin/blogs/{second['id']}",
        json={"footprint_id": footprint["id"]},
    )
    assert linked.status_code == 200
    filtered = client.get(
        f"/api/v1/blogs?footprint_id={footprint['id']}&page_size=50"
    ).get_json()["data"]
    assert {item["id"] for item in filtered["items"]} == {first["id"], second["id"]}

    unlinked = client.patch(
        f"/api/v1/admin/blogs/{second['id']}", json={"footprint_id": None}
    )
    assert unlinked.status_code == 200
    detail_second = client.get(f"/api/v1/blogs/{second['id']}").get_json()["data"]
    assert detail_second["footprint_id"] is None
    assert detail_second["footprint"] is None


def test_volume_detail_position_and_total(client):
    admin_login(client)
    album = client.post("/api/v1/admin/albums", json={"name": "分页相册"}).get_json()[
        "data"
    ]
    volume_ids = []
    for name in ("第一卷", "第二卷", "第三卷"):
        response = client.post(
            "/api/v1/admin/volumes", json={"album_id": album["id"], "name": name}
        )
        assert response.status_code == 201
        volume_ids.append(response.get_json()["data"]["id"])

    first = client.get(f"/api/v1/volumes/{volume_ids[0]}").get_json()["data"]
    middle = client.get(f"/api/v1/volumes/{volume_ids[1]}").get_json()["data"]
    last = client.get(f"/api/v1/volumes/{volume_ids[2]}").get_json()["data"]
    assert (first["position"], first["total"]) == (1, 3)
    assert (middle["position"], middle["total"]) == (2, 3)
    assert (last["position"], last["total"]) == (3, 3)
    assert middle["prev_id"] == volume_ids[0]
    assert middle["next_id"] == volume_ids[2]


class _FakeResponse:
    def __init__(self, payload: dict):
        self._raw = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self) -> bytes:
        return self._raw


def test_region_resolution_local_external_cache_failure_and_disable(app, monkeypatch):
    region_service.clear_region_cache()
    with app.app_context():
        assert region_service.resolve_region("127.0.0.1") == "本地"
        assert region_service.resolve_region("192.168.1.20") == "本地"
        assert region_service.resolve_region("10.0.0.8") == "本地"
        assert region_service.resolve_region("::1") == "本地"
        assert region_service.resolve_region("not-an-ip") is None
        assert region_service.resolve_region(None) is None

        set_setting("map.provider", "amap")
        set_setting("map.key", "demo-key")
        db.session.commit()

        calls = []

        def fake_urlopen(url, timeout=0):
            calls.append((url, timeout))
            return _FakeResponse(
                {"status": "1", "province": "浙江省", "city": "杭州市"}
            )

        monkeypatch.setattr(
            region_service.urllib.request, "urlopen", fake_urlopen
        )
        assert region_service.resolve_region("8.8.8.8") == "浙江省杭州市"
        assert len(calls) == 1
        assert calls[0][1] <= 1.0

        def fail_urlopen(url, timeout=0):
            raise AssertionError("缓存命中时不应再次请求外部服务")

        monkeypatch.setattr(
            region_service.urllib.request, "urlopen", fail_urlopen
        )
        assert region_service.resolve_region("8.8.8.8") == "浙江省杭州市"

        region_service.clear_region_cache()

        def timeout_urlopen(url, timeout=0):
            raise TimeoutError("timeout")

        monkeypatch.setattr(
            region_service.urllib.request, "urlopen", timeout_urlopen
        )
        assert region_service.resolve_region("8.8.4.4") is None

        set_setting("map.key", "")
        db.session.commit()

        def unexpected_urlopen(url, timeout=0):
            raise AssertionError("未配置地图 Key 时不应发起外部查询")

        monkeypatch.setattr(
            region_service.urllib.request, "urlopen", unexpected_urlopen
        )
        assert region_service.resolve_region("9.9.9.9") is None

        set_setting("map.key", "demo-key")
        db.session.commit()
        app.config["REGION_LOOKUP_ENABLED"] = False
        try:
            assert region_service.resolve_region("8.8.8.8") is None
            assert region_service.resolve_region("127.0.0.1") == "本地"
        finally:
            app.config["REGION_LOOKUP_ENABLED"] = True


def test_comment_region_stored_but_public_only_when_enabled(client, app, monkeypatch):
    admin_login(client)
    category = client.post(
        "/api/v1/admin/blog-categories", json={"name": "地域评论"}
    ).get_json()["data"]
    blog = create_blog(client, category["id"], title="地域测试")
    client.post("/api/v1/admin/auth/logout")

    region_service.clear_region_cache()
    created = client.post(
        "/api/v1/comments",
        json={
            "target_type": "blog",
            "target_id": blog["id"],
            "content": "本地评论",
            "nickname": "本地访客",
            "email": "local@test.local",
        },
        headers={"X-Forwarded-For": "127.0.0.1"},
    )
    assert created.status_code == 201
    assert created.get_json()["data"]["region"] is None

    admin_login(client)
    admin_list = client.get("/api/v1/admin/comments?status=unread").get_json()["data"]
    target_row = [item for item in admin_list["items"] if item["target_title"] == "地域测试"][0]
    assert target_row["region"] == "本地"
    client.post("/api/v1/admin/auth/logout")

    with app.app_context():
        set_setting("comment.show_region", True)
        set_setting("map.provider", "amap")
        set_setting("map.key", "demo-key")
        db.session.commit()

    public_list = client.get(
        f"/api/v1/comments?target_type=blog&target_id={blog['id']}"
    ).get_json()["data"]
    assert public_list["items"][0]["region"] == "本地"

    def fake_urlopen(url, timeout=0):
        return _FakeResponse({"status": "1", "province": "广东省", "city": "深圳市"})

    monkeypatch.setattr(region_service.urllib.request, "urlopen", fake_urlopen)
    region_service.clear_region_cache()

    remote = client.post(
        "/api/v1/comments",
        json={
            "target_type": "blog",
            "target_id": blog["id"],
            "content": "远端评论",
            "nickname": "远端访客",
            "email": "remote@test.local",
        },
        headers={"X-Forwarded-For": "8.8.8.8, 127.0.0.1"},
    )
    assert remote.status_code == 201
    assert remote.get_json()["data"]["region"] == "广东省深圳市"

    public_list = client.get(
        f"/api/v1/comments?target_type=blog&target_id={blog['id']}"
    ).get_json()["data"]
    assert {item["region"] for item in public_list["items"]} == {
        "本地",
        "广东省深圳市",
    }
