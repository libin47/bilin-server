from __future__ import annotations

from app.extensions import db
from app.models.album import Volume

QUESTION_PAYLOAD = {"question": "守望者的麦田守望什么？", "answers": ["麦田", "the field"]}


def _set_access(app, access_type, payload=None):
    with app.app_context():
        volume = db.session.get(Volume, app.config["TEST_VOLUME_ID"])
        volume.access_type = access_type
        volume.access_payload = payload
        db.session.commit()
        return volume.id


def test_pending_guest_cannot_read_verified_volume(app, client, guest):
    volume_id = _set_access(app, "verified")

    response = client.get(f"/api/v1/volumes/{volume_id}")
    assert response.status_code == 200
    data = response.get_json()["data"]
    assert data["access"]["granted"] is False
    assert data["access"]["reason"] == "verified_required"
    assert data["items"] == []

    with app.app_context():
        from app.models.user import User

        user = User.query.filter_by(email=guest[0]).first()
        user.status = "approved"
        db.session.commit()

    response = client.get(f"/api/v1/volumes/{volume_id}")
    data = response.get_json()["data"]
    assert data["access"]["granted"] is True


def test_question_unlock_grants_24h_access(app, client):
    volume_id = _set_access(app, "question", QUESTION_PAYLOAD)

    before = client.get(f"/api/v1/volumes/{volume_id}")
    assert before.get_json()["data"]["access"]["reason"] == "answer_required"

    wrong = client.post(
        "/api/v1/access/unlock",
        json={"content_type": "volume", "content_id": volume_id, "answer": "错误答案"},
    )
    assert wrong.status_code == 200
    assert wrong.get_json()["data"]["granted"] is False

    right = client.post(
        "/api/v1/access/unlock",
        json={"content_type": "volume", "content_id": volume_id, "answer": " 麦田 "},
    )
    assert right.status_code == 200
    assert right.get_json()["data"]["granted"] is True

    after = client.get(f"/api/v1/volumes/{volume_id}")
    assert after.get_json()["data"]["access"]["granted"] is True

    # 解锁 Cookie 应存在且为 httpOnly
    cookie_headers = [
        header
        for header in right.headers.getlist("Set-Cookie")
        if header.startswith("bilin_unlock=")
    ]
    assert cookie_headers
    assert "HttpOnly" in cookie_headers[0]


def test_hidden_volume_is_404_for_guest(app, client, guest):
    volume_id = _set_access(app, "hidden")
    response = client.get(f"/api/v1/volumes/{volume_id}")
    assert response.status_code == 404


def test_unlock_unknown_content_returns_404(client):
    response = client.post(
        "/api/v1/access/unlock",
        json={"content_type": "volume", "content_id": 99999, "answer": "x"},
    )
    assert response.status_code == 404


def test_login_level_requires_session(app, client):
    volume_id = _set_access(app, "login")
    response = client.get(f"/api/v1/volumes/{volume_id}")
    assert response.get_json()["data"]["access"]["reason"] == "login_required"
