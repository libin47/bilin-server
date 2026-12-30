from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.extensions import db
from app.models.friend import Friend
from app.models.image import Image
from app.models.visit import VisitDaily, VisitPageDaily
from app.services.visits import flush_visits, local_date_str, reset_memory_store
from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD

LOCAL_TZ = timezone(timedelta(hours=8))
IPHONE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
    "AppleWebKit/605.1.15 Mobile/15E148"
)
CHROME_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "Chrome/126.0 Safari/537.36"
)


def admin_login(client):
    response = client.post(
        "/api/v1/admin/auth/login",
        json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
    )
    assert response.status_code == 200


def test_visit_collection_admin_stats_and_filters(app, client):
    with app.app_context():
        reset_memory_store()

    first = client.post(
        "/api/v1/visits",
        json={"path": "/blog/1/1?from=home#top"},
        headers={"X-Forwarded-For": "8.8.8.8", "User-Agent": CHROME_UA},
    )
    assert first.status_code == 200
    assert first.get_json()["data"]["ok"] is True

    client.post(
        "/api/v1/visits",
        json={"path": "/albums/2"},
        headers={"X-Forwarded-For": "8.8.8.8", "User-Agent": CHROME_UA},
    )
    client.post(
        "/api/v1/visits",
        json={"path": "/"},
        headers={"X-Forwarded-For": "1.1.1.1", "User-Agent": IPHONE_UA},
    )
    ignored = client.post(
        "/api/v1/visits",
        json={"path": "/api/v1/private"},
        headers={"X-Forwarded-For": "9.9.9.9", "User-Agent": CHROME_UA},
    )
    assert ignored.status_code == 200
    assert client.post("/api/v1/visits", json={"path": ""}).status_code == 422

    admin_login(client)
    today = client.get("/api/v1/admin/stats/visits?range=today")
    assert today.status_code == 200
    data = today.get_json()["data"]
    assert data["range"] == "today"
    assert data["overview"]["pv"] == 3
    assert data["overview"]["uv"] == 2
    assert data["overview"]["ip_uv"] == 2
    assert data["overview"]["online"] == 2
    assert sum(point["pv"] for point in data["hourly"]) == 3
    pages = {item["path"]: item["pv"] for item in data["pages"]}
    assert pages["/blog/1/1"] == 1
    assert pages["/albums/2"] == 1
    regions = {item["region"] for item in data["regions"]}
    assert "未知" in regions

    today_str = local_date_str()
    records = client.get(
        f"/api/v1/admin/stats/visits/records?date={today_str}&ip=8.8.8.8"
        "&device=desktop&page=1&page_size=1"
    )
    assert records.status_code == 200
    record_data = records.get_json()["data"]
    assert record_data["date"] == today_str
    assert record_data["total"] == 1
    assert len(record_data["items"]) == 1
    item = record_data["items"][0]
    assert item["ip"] == "8.8.8.8"
    assert item["pv"] == 2
    assert item["device"] == "Desktop"
    assert item["last_path"] == "/albums/2"

    mobile = client.get(
        f"/api/v1/admin/stats/visits/records?date={today_str}&device=mobile"
    )
    assert mobile.get_json()["data"]["total"] == 1
    invalid_date = client.get("/api/v1/admin/stats/visits/records?date=bad-date")
    assert invalid_date.status_code == 422


def test_dashboard_summary_and_pending_badges(app, client):
    with app.app_context():
        reset_memory_store()

    client.post(
        "/api/v1/visits",
        json={"path": "/blog/1/1"},
        headers={"X-Forwarded-For": "8.8.8.8", "User-Agent": CHROME_UA},
    )
    with app.app_context():
        db.session.add(
            Friend(nickname="待审核朋友", url="https://friend.test", status="applying")
        )
        db.session.add(
            Image(
                hash="f" * 64,
                ext="jpg",
                mime="image/jpeg",
                size=10,
                width=2,
                height=2,
                state="active",
            )
        )
        db.session.commit()

    admin_login(client)
    response = client.get("/api/v1/admin/dashboard/summary")
    assert response.status_code == 200
    data = response.get_json()["data"]
    assert data["pending"]["friends"] == 1
    assert data["pending"]["images"] == 1
    assert data["counts"]["friends"] == 1
    assert data["counts"]["images"] == 1
    assert data["visits"]["today_pv"] == 1
    assert data["visits"]["today_uv"] == 1
    assert data["visits"]["today_ip_uv"] == 1
    assert data["visits"]["current_online"] == 1
    assert data["home"]["mode"] in {"static", "theme", "random"}
    assert "theme_name" in data["home"]


def test_flush_persists_and_month_series_continuous(app):
    fixed = datetime(2026, 12, 18, 10, 30, tzinfo=LOCAL_TZ)
    with app.app_context():
        reset_memory_store()
        from app.services.visits import record_visit

        record_visit("/blog/1", "8.8.8.8", CHROME_UA, now=fixed)
        record_visit("/albums/2", "8.8.8.8", CHROME_UA, now=fixed)
        record_visit("/", "1.1.1.1", IPHONE_UA, now=fixed)

        result = flush_visits(target_date="2026-12-18", now=fixed)
        assert result["flushed"] is True
        assert result["date"] == "2026-12-18"
        assert result["pv"] == 3 and result["uv"] == 2 and result["ip_uv"] == 2
        assert result["pages"] == 3

        daily = db.session.get(VisitDaily, fixed.date())
        assert daily is not None
        assert (daily.pv, daily.uv, daily.ip_uv) == (3, 2, 2)
        pages = {
            row.path: row.pv
            for row in VisitPageDaily.query.filter_by(date=fixed.date()).all()
        }
        assert pages == {"/": 1, "/albums/2": 1, "/blog/1": 1}

        from app.services.visits import visit_records, visit_stats

        stats = visit_stats(range_="month", now=fixed)
        assert len(stats["monthly"]) == 31
        point = next(
            item for item in stats["monthly"] if item["date"] == "2026-12-18"
        )
        assert point["pv"] == 3 and point["uv"] == 2 and point["ip_uv"] == 2
        assert [item["date"] for item in stats["monthly"]][0] == "2026-12-01"
        assert [item["date"] for item in stats["monthly"]][-1] == "2026-12-31"

        records = visit_records(date_str="2026-12-18", now=fixed)
        assert records["total"] == 2
        assert {item["last_path"] for item in records["items"]} == {"/albums/2", "/"}

        empty = flush_visits(target_date="2026-12-01", now=fixed)
        assert empty["flushed"] is False
