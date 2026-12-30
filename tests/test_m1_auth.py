from __future__ import annotations

from app.models.account import EmailQueue
from app.models.user import User
from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD


def _request_code(client, email, purpose="register"):
    response = client.post(
        "/api/v1/auth/email/code", json={"email": email, "purpose": purpose}
    )
    assert response.status_code == 200
    return response.get_json()["data"]["debug_code"]


def test_register_requires_valid_code_and_logs_in(client, app):
    email = "newbie@test.local"
    code = _request_code(client, email)
    assert code and len(code) == 6

    bad = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Passw0rd!", "code": "000000"},
    )
    assert bad.status_code == 422

    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Passw0rd!", "code": code},
    )
    assert response.status_code == 201
    data = response.get_json()["data"]
    assert data["status"] == "pending"
    assert data["role"] == "guest"

    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.get_json()["data"]["email"] == email

    with app.app_context():
        queue = EmailQueue.query.all()
        assert len(queue) == 1
        assert queue[0].status == "failed"
        assert "未启用" in (queue[0].last_error or "")


def test_login_lockout_after_five_failures(client, guest):
    email, password = guest
    client.post("/api/v1/auth/logout")

    for _ in range(5):
        response = client.post(
            "/api/v1/auth/login", json={"email": email, "password": "wrong-pass"}
        )
        assert response.status_code == 401

    blocked = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert blocked.status_code == 423


def test_password_change_and_reset(client, app, guest):
    email, password = guest

    changed = client.post(
        "/api/v1/auth/password/change",
        json={"old_password": password, "new_password": "NewPass@123"},
    )
    assert changed.status_code == 200

    client.post("/api/v1/auth/logout")
    relogin = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "NewPass@123"}
    )
    assert relogin.status_code == 200

    requested = client.post(
        "/api/v1/auth/password/reset/request", json={"email": email}
    )
    assert requested.status_code == 200
    token = requested.get_json()["data"]["debug_token"]
    assert token

    confirmed = client.post(
        "/api/v1/auth/password/reset/confirm",
        json={"token": token, "new_password": "ResetPass@123"},
    )
    assert confirmed.status_code == 200

    reused = client.post(
        "/api/v1/auth/password/reset/confirm",
        json={"token": token, "new_password": "Another@123"},
    )
    assert reused.status_code == 422

    login = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "ResetPass@123"}
    )
    assert login.status_code == 200


def test_admin_rejects_non_owner_and_owner_passes(client, guest, app):
    # 游客持有前端 Cookie 访问管理端接口 → 403
    denied = client.get("/api/v1/admin/auth/me")
    assert denied.status_code == 403

    # 清理前端 Cookie，改用管理端登录
    client.post("/api/v1/auth/logout")
    owner_login = client.post(
        "/api/v1/admin/auth/login",
        json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
    )
    assert owner_login.status_code == 200

    me = client.get("/api/v1/admin/auth/me")
    assert me.status_code == 200
    assert me.get_json()["data"]["role"] == "owner"

    with app.app_context():
        guest_user = User.query.filter_by(email=guest[0]).first()
        assert guest_user.role == "guest"


def test_guest_email_code_blocks_registered_email(client, guest):
    email, _ = guest
    response = client.post(
        "/api/v1/auth/email/code", json={"email": email, "purpose": "register"}
    )
    assert response.status_code == 409
