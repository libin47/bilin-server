from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from PIL import Image as PILImage

from app.extensions import db
from app.models.album import Volume, VolumeImage
from app.models.image import ImageRef
from app.models.trip import Footprint
from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD

COUNTRY = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "properties": {"name": "浙江省", "adcode": "330000", "center": [120.15, 30.28]},
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[118, 28], [122, 28], [122, 32], [118, 32], [118, 28]]],
            },
        },
        {
            "type": "Feature",
            "properties": {"name": "江苏省", "adcode": "320000", "center": [118.78, 32.06]},
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[117, 31], [120, 31], [120, 34], [117, 34], [117, 31]]],
            },
        },
    ],
}

ZHEJIANG = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "properties": {"name": "杭州市", "adcode": "330100", "center": [120.15, 30.28]},
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[119, 29], [121, 29], [121, 31], [119, 31], [119, 29]]],
            },
        },
        {
            "type": "Feature",
            "properties": {"name": "宁波市", "adcode": "330200", "center": [121.55, 29.87]},
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[121, 29], [122, 29], [122, 31], [121, 31], [121, 29]]],
            },
        },
    ],
}

HANGZHOU = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "properties": {"name": "西湖区", "adcode": "330106", "center": [120.13, 30.26]},
            "geometry": {
                "type": "Polygon",
                "coordinates": [
                    [[120.0, 30.1], [120.3, 30.1], [120.3, 30.4], [120.0, 30.4], [120.0, 30.1]]
                ],
            },
        },
        {
            "type": "Feature",
            "properties": {"name": "拱墅区", "adcode": "330105", "center": [120.14, 30.32]},
            "geometry": {
                "type": "Polygon",
                "coordinates": [
                    [[120.0, 30.3], [120.3, 30.3], [120.3, 30.5], [120.0, 30.5], [120.0, 30.3]]
                ],
            },
        },
    ],
}


@pytest.fixture(autouse=True)
def clear_geo_cache():
    from app.services import geo

    geo._boundary_cache.clear()
    yield
    geo._boundary_cache.clear()


def admin_login(client):
    response = client.post(
        "/api/v1/admin/auth/login",
        json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
    )
    assert response.status_code == 200


def seed_geo(app):
    folder = Path(app.config["GEO_DATA_DIR"])
    folder.mkdir(parents=True, exist_ok=True)
    for adcode, payload in (
        ("100000", COUNTRY),
        ("330000", ZHEJIANG),
        ("330100", HANGZHOU),
    ):
        (folder / f"{adcode}_full.json").write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )


def create_trip(client, name="毕业旅行", **extra):
    payload = {
        "name": name,
        "description": "从杭州一路向南。",
        "start_date": "2024-06-01",
        "end_date": "2024-06-10",
    }
    payload.update(extra)
    response = client.post("/api/v1/admin/trips", json=payload)
    assert response.status_code == 201, response.get_json()
    return response.get_json()["data"]


def create_footprint(client, trip_id, **extra):
    payload = {
        "trip_id": trip_id,
        "type": "travel",
        "arrive_date": "2024-06-01",
        "city": "杭州市",
        "district": "西湖区",
        "adcode": "330106",
        "lat": 30.26,
        "lng": 120.13,
    }
    payload.update(extra)
    response = client.post("/api/v1/admin/footprints", json=payload)
    assert response.status_code == 201, response.get_json()
    return response.get_json()["data"]


def make_image(color=(20, 40, 60)) -> bytes:
    buffer = io.BytesIO()
    PILImage.new("RGB", (160, 120), color).save(buffer, "JPEG")
    return buffer.getvalue()


def upload(client, color=(20, 40, 60)) -> dict:
    response = client.post(
        "/api/v1/images/upload",
        data={"file": (io.BytesIO(make_image(color)), "trip.jpg"), "purpose": "content"},
        content_type="multipart/form-data",
    )
    assert response.status_code == 200
    return response.get_json()["data"]


def volume_image_count(app, name: str) -> int:
    with app.app_context():
        volume = Volume.query.filter_by(name=name).first()
        if volume is None:
            return 0
        return VolumeImage.query.filter_by(volume_id=volume.id).count()


def test_trip_and_footprint_crud_order(client):
    admin_login(client)
    trip = create_trip(client)
    first = create_footprint(client, trip["id"], city="杭州市")
    second = create_footprint(client, trip["id"], city="宁波市", adcode="330200")

    detail = client.get(f"/api/v1/trips/{trip['id']}").get_json()["data"]
    assert [item["sort"] for item in detail["footprints"]] == [1, 2]
    assert [item["id"] for item in detail["footprints"]] == [first["id"], second["id"]]

    stays = create_trip(client, "常驻杭州", start_date="2024-07-01", end_date=None)
    moved = client.patch(
        f"/api/v1/admin/footprints/{first['id']}",
        json={"trip_id": stays["id"], "type": "stay", "leave_date": None},
    )
    assert moved.status_code == 200
    moved_body = moved.get_json()["data"]
    assert moved_body["trip_id"] == stays["id"]
    assert moved_body["sort"] == 1
    assert moved_body["ongoing"] is True
    assert moved_body["current"] is True

    old_trip = client.get(f"/api/v1/trips/{trip['id']}").get_json()["data"]
    assert [(row["id"], row["sort"]) for row in old_trip["footprints"]] == [
        (second["id"], 1)
    ]

    third = create_footprint(client, stays["id"], city="南京市", adcode="320100")
    reordered = client.put(
        f"/api/v1/admin/trips/{stays['id']}/footprints/order",
        json={"ids": [third["id"], first["id"]]},
    )
    assert reordered.status_code == 200
    assert [row["id"] for row in reordered.get_json()["data"]["footprints"]] == [
        third["id"],
        first["id"],
    ]

    invalid = client.put(
        f"/api/v1/admin/trips/{stays['id']}/footprints/order",
        json={"ids": [third["id"]]},
    )
    assert invalid.status_code == 422

    assert client.delete(f"/api/v1/admin/trips/{stays['id']}").status_code == 409
    del_first = client.delete(f"/api/v1/admin/footprints/{first['id']}")
    del_third = client.delete(f"/api/v1/admin/footprints/{third['id']}")
    assert del_first.status_code == 200
    assert del_third.status_code == 200
    assert client.delete(f"/api/v1/admin/trips/{stays['id']}").status_code == 200

    listed = client.get("/api/v1/trips").get_json()["data"]
    assert listed["total"] == 1

    footprints = client.get("/api/v1/footprints?type=travel").get_json()["data"]
    assert footprints["total"] == 1


def test_footprint_validation_and_images(app, client):
    admin_login(client)
    trip = create_trip(client)
    bad_type = client.post(
        "/api/v1/admin/footprints",
        json={
            "trip_id": trip["id"],
            "type": "unknown",
            "arrive_date": "2024-06-01",
            "city": "杭州市",
        },
    )
    assert bad_type.status_code == 422
    missing_city = client.post(
        "/api/v1/admin/footprints",
        json={"trip_id": trip["id"], "arrive_date": "2024-06-01", "city": ""},
    )
    assert missing_city.status_code == 422
    before = client.post(
        "/api/v1/admin/footprints",
        json={
            "trip_id": trip["id"],
            "arrive_date": "2024-06-01",
            "leave_date": "2024-05-01",
            "city": "杭州市",
        },
    )
    assert before.status_code == 422

    cover = upload(client)
    trip_cover = upload(client, (90, 90, 90))
    updated_trip = client.patch(
        f"/api/v1/admin/trips/{trip['id']}", json={"cover_hash": trip_cover["hash"]}
    )
    assert updated_trip.status_code == 200
    footprint = create_footprint(client, trip["id"], cover_hash=cover["hash"])
    assert footprint["cover_url"].startswith("http://img.test/")
    assert volume_image_count(app, "行程封面卷") == 2

    with app.app_context():
        slots = {
            (row.ref_type, row.slot)
            for row in ImageRef.query.filter(
                ImageRef.ref_id.in_([trip["id"], footprint["id"]])
            ).all()
        }
    assert ("trip", "cover") in slots
    assert ("footprint", "cover") in slots


def test_footprint_blog_reference_blocks_delete(client):
    admin_login(client)
    trip = create_trip(client)
    footprint = create_footprint(client, trip["id"])
    category = client.post(
        "/api/v1/admin/blog-categories", json={"name": "旅行"}
    ).get_json()["data"]
    blog = client.post(
        "/api/v1/admin/blogs",
        json={
            "title": "西湖边的一天",
            "category_id": category["id"],
            "content_md": "风很大。",
            "footprint_id": footprint["id"],
        },
    ).get_json()["data"]
    assert blog["footprint_id"] == footprint["id"]

    detail = client.get(f"/api/v1/footprints/{footprint['id']}").get_json()["data"]
    assert detail["blog_count"] == 1
    assert detail["blogs"][0]["id"] == blog["id"]

    blocked = client.delete(f"/api/v1/admin/footprints/{footprint['id']}")
    assert blocked.status_code == 409

    client.patch(f"/api/v1/admin/blogs/{blog['id']}", json={"footprint_id": None})
    assert client.delete(f"/api/v1/admin/footprints/{footprint['id']}").status_code == 200


def test_map_overview_drill_and_local_geo(app, client):
    admin_login(client)
    seed_geo(app)
    trip = create_trip(client)
    footprint = create_footprint(client, trip["id"])
    create_footprint(
        client,
        trip["id"],
        type="stay",
        leave_date=None,
        city="杭州市",
        district=None,
        adcode="330100",
        lat=30.28,
        lng=120.15,
    )

    country = client.get("/api/v1/map/overview").get_json()["data"]
    assert country["level"] == "country"
    assert country["boundary"]["features"]
    regions = {row["adcode"]: row for row in country["regions"]}
    assert regions["330000"]["visited"] is True
    assert regions["330000"]["footprint_count"] == 2
    assert regions["320000"]["visited"] is False
    assert len(country["footprints"]) == 2

    province = client.get("/api/v1/map/overview?adcode=330000").get_json()["data"]
    assert province["level"] == "province"
    cities = {row["adcode"]: row for row in province["regions"]}
    assert cities["330100"]["visited"] is True
    assert cities["330200"]["visited"] is False
    assert len(province["footprints"]) == 2

    city = client.get("/api/v1/map/overview?adcode=330100").get_json()["data"]
    assert city["level"] == "city"
    districts = {row["adcode"]: row for row in city["regions"]}
    assert districts["330106"]["visited"] is True
    # 未填写区县、仅记录到市的足迹，在市级地图中点亮整个市
    assert districts["330105"]["visited"] is True
    assert districts["330105"]["footprint_count"] == 1
    assert len(city["footprints"]) == 2
    assert city["breadcrumb"][-1]["name"] == "杭州市"

    found = client.get("/api/v1/geo/search?keyword=西湖").get_json()["data"]["items"]
    assert found[0]["adcode"] == "330106"
    assert found[0]["district"] == "西湖区"
    assert found[0]["city"] == "杭州市"

    reverse = client.get(
        "/api/v1/geo/reverse?lat=30.26&lng=120.13"
    ).get_json()["data"]
    assert reverse["adcode"] == "330106"
    assert reverse["source"] == "local"

    assert client.get("/api/v1/geo/search?keyword=").status_code == 422


def test_footprint_comments(client):
    admin_login(client)
    trip = create_trip(client)
    footprint = create_footprint(client, trip["id"], title="西湖的清晨")
    client.post("/api/v1/admin/auth/logout")
    client.post("/api/v1/auth/logout")

    created = client.post(
        "/api/v1/comments",
        json={
            "target_type": "footprint",
            "target_id": footprint["id"],
            "content": "好想也去走一趟。",
            "nickname": "旅人",
            "email": "walker@test.local",
        },
    )
    assert created.status_code == 201

    listing = client.get(
        f"/api/v1/comments?target_type=footprint&target_id={footprint['id']}"
    ).get_json()["data"]
    assert len(listing["items"]) == 1

    admin_login(client)
    rows = client.get("/api/v1/admin/comments?status=all").get_json()["data"]["items"]
    comment_row = [row for row in rows if row["kind"] == "comment"][0]
    assert comment_row["target_title"] == "西湖的清晨"

    with client.application.app_context():
        assert Footprint.query.count() == 1
        assert db.session.get(Footprint, footprint["id"]) is not None
