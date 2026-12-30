from __future__ import annotations

import io

import pytest
from PIL import Image as PILImage

from app.extensions import db
from app.models.account import EmailQueue
from app.models.album import Volume, VolumeImage
from app.models.image import Image, ImageRef
from app.models.setting import Setting
from app.models.user import User
from app.services import mail as mail_service
from app.services.gallery import OWNER_AVATAR_VOLUME
from app.services.settings import DEFAULT_SETTINGS, get_setting, seed_settings
from app.utils.auth import hash_password, verify_password
from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD

MAIL_PASSWORD = "MailSecret@123"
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


def test_settings_permissions(app, guest):
    anonymous = app.test_client()
    assert anonymous.get("/api/v1/admin/settings").status_code == 401
    assert (
        anonymous.put(
            "/api/v1/admin/settings/site", json={"front_title": "x"}
        ).status_code
        == 401
    )

    email, password = guest
    guest_client = app.test_client()
    login = guest_client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert login.status_code == 200
    assert guest_client.get("/api/v1/admin/settings").status_code == 403
    assert (
        guest_client.patch("/api/v1/admin/owner", json={"nickname": "x"}).status_code
        == 403
    )
    assert (
        guest_client.post(
            "/api/v1/admin/settings/mail/test", json={}
        ).status_code
        == 403
    )


def test_seed_settings_adds_new_keys_to_old_database(app):
    with app.app_context():
        db.session.add(Setting(key="site.front_title", value="旧标题"))
        db.session.commit()

        created = seed_settings()
        assert created == len(DEFAULT_SETTINGS) - 1
        assert get_setting("site.front_title") == "旧标题"
        assert get_setting("site.icon_hash") == ""
        assert get_setting("site.login_bg_owner_hash") == ""
        assert get_setting("site.login_bg_guest_hash") == ""
        assert get_setting("site.seo_description") == ""
        assert get_setting("image.base_url") == "http://img.test"
        assert seed_settings() == 0


def test_get_settings_masks_secrets_and_returns_limits(app):
    client = _admin_client(app)
    saved = client.put(
        "/api/v1/admin/settings/mail",
        json={
            "enabled": True,
            "host": "smtp.test.local",
            "port": 465,
            "user": "mailer@test.local",
            "password": MAIL_PASSWORD,
            "from_addr": "mailer@test.local",
        },
    )
    assert saved.status_code == 200, saved.get_json()
    assert "password" not in saved.get_json()["data"]
    assert MAIL_PASSWORD not in saved.get_data(as_text=True)

    saved_map = client.put(
        "/api/v1/admin/settings/map",
        json={"provider": "tencent", "key": MAP_KEY},
    )
    assert saved_map.status_code == 200
    assert "key" not in saved_map.get_json()["data"]
    assert MAP_KEY not in saved_map.get_data(as_text=True)

    response = client.get("/api/v1/admin/settings")
    assert response.status_code == 200
    data = response.get_json()["data"]
    assert set(data) == {
        "owner",
        "site",
        "seo",
        "comment",
        "mail",
        "image",
        "map",
        "game",
        "limits",
    }
    assert data["mail"]["password_set"] is True
    assert "password" not in data["mail"]
    assert data["map"]["key_set"] is True
    assert "key" not in data["map"]
    assert data["map"]["provider"] == "tencent"
    assert data["limits"]["image_max_bytes"] > 0
    assert data["limits"]["image_max_pixels"] > 0
    assert data["limits"]["image_max_pixel_count"] > 0
    body = response.get_data(as_text=True)
    assert MAIL_PASSWORD not in body
    assert MAP_KEY not in body


def test_site_settings_update_validation_and_images(app):
    client = _admin_client(app)
    hash_a = _upload_png(client, (10, 20, 30))

    response = client.put(
        "/api/v1/admin/settings/site",
        json={
            "front_title": " 新前台标题 ",
            "admin_title": "新后台标题",
            "logo_hash": hash_a,
            "icon_hash": hash_a,
            "login_bg_owner_hash": hash_a,
            "login_bg_guest_hash": None,
            "icp": "沪ICP备00000000号",
            "police_record": "沪公网安备00000000号",
        },
    )
    assert response.status_code == 200, response.get_json()
    data = response.get_json()["data"]
    assert data["front_title"] == "新前台标题"
    assert data["admin_title"] == "新后台标题"
    assert data["logo_hash"] == hash_a
    assert data["logo_url"].startswith("http://img.test/")
    assert data["icon_url"] == data["logo_url"]
    assert data["login_bg_owner_url"] == data["logo_url"]
    assert data["login_bg_guest_hash"] == ""
    assert data["login_bg_guest_url"] is None
    assert data["icp"] == "沪ICP备00000000号"

    assert (
        client.put(
            "/api/v1/admin/settings/site", json={"front_title": "   "}
        ).status_code
        == 422
    )
    assert (
        client.put(
            "/api/v1/admin/settings/site", json={"front_title": "x" * 61}
        ).status_code
        == 422
    )
    assert (
        client.put(
            "/api/v1/admin/settings/site", json={"logo_hash": "not-a-hash"}
        ).status_code
        == 422
    )
    assert (
        client.put(
            "/api/v1/admin/settings/site", json={"unknown_key": "x"}
        ).status_code
        == 422
    )
    with app.app_context():
        assert get_setting("site.front_title") == "新前台标题"
        assert get_setting("site.icon_hash") == hash_a


def test_seo_comment_image_map_updates(app):
    client = _admin_client(app)

    seo = client.put(
        "/api/v1/admin/settings/seo",
        json={"keywords": "博客, 麦田, 记录", "description": "默认站点描述"},
    )
    assert seo.status_code == 200, seo.get_json()
    assert seo.get_json()["data"] == {
        "keywords": "博客, 麦田, 记录",
        "description": "默认站点描述",
    }

    comment = client.put(
        "/api/v1/admin/settings/comment",
        json={"enabled": False, "block_words": "广告\n刷屏", "show_region": True},
    )
    assert comment.status_code == 200
    assert comment.get_json()["data"]["enabled"] is False
    assert comment.get_json()["data"]["block_words"] == "广告\n刷屏"
    assert comment.get_json()["data"]["show_region"] is True
    assert (
        client.put(
            "/api/v1/admin/settings/comment", json={"unknown": True}
        ).status_code
        == 422
    )

    image = client.put(
        "/api/v1/admin/settings/image",
        json={"base_url": " https://img.example.com/// "},
    )
    assert image.status_code == 200, image.get_json()
    assert image.get_json()["data"]["base_url"] == "https://img.example.com"
    assert (
        client.put(
            "/api/v1/admin/settings/image",
            json={"base_url": "ftp://img.example.com"},
        ).status_code
        == 422
    )
    assert (
        client.put(
            "/api/v1/admin/settings/image",
            json={"base_url": "https://img.example.com/path?x=1"},
        ).status_code
        == 422
    )

    mapped = client.put(
        "/api/v1/admin/settings/map",
        json={"provider": "baidu", "key": MAP_KEY},
    )
    assert mapped.status_code == 200
    assert mapped.get_json()["data"] == {"provider": "baidu", "key_set": True}
    assert (
        client.put(
            "/api/v1/admin/settings/map", json={"provider": "google"}
        ).status_code
        == 422
    )
    cleared = client.put(
        "/api/v1/admin/settings/map", json={"clear_key": True}
    )
    assert cleared.status_code == 200
    assert cleared.get_json()["data"]["key_set"] is False


def test_owner_profile_socials_mottos_and_password(app):
    client = _admin_client(app)
    with app.app_context():
        taken = User(
            role="user",
            username="taken",
            email="taken@test.local",
            password_hash=hash_password("Taken@12345"),
            nickname="taken",
            status="approved",
        )
        db.session.add(taken)
        db.session.commit()

    avatar_hash = _upload_png(client, (200, 10, 10))
    profile = client.patch(
        "/api/v1/admin/owner",
        json={
            "username": "bilin_owner",
            "nickname": "新昵称",
            "email": "new-owner@test.local",
            "avatar_hash": avatar_hash,
            "bio": "新的简介",
            "homepage": "https://example.com/home",
        },
    )
    assert profile.status_code == 200, profile.get_json()
    data = profile.get_json()["data"]
    assert data["username"] == "bilin_owner"
    assert data["nickname"] == "新昵称"
    assert data["email"] == "new-owner@test.local"
    assert data["avatar_hash"] == avatar_hash
    assert data["avatar_url"].startswith("http://img.test/")
    assert data["bio"] == "新的简介"
    assert data["homepage"] == "https://example.com/home"
    with app.app_context():
        owner = User.query.filter_by(role="owner").first()
        row = ImageRef.query.filter_by(
            ref_type="user", ref_id=owner.id, slot="avatar"
        ).first()
        assert row is not None
        volume = Volume.query.filter_by(name=OWNER_AVATAR_VOLUME).first()
        image = Image.query.filter_by(hash=avatar_hash).first()
        assert volume is not None and image is not None
        assert (
            VolumeImage.query.filter_by(
                volume_id=volume.id, image_id=image.id
            ).first()
            is not None
        )

    assert (
        client.patch(
            "/api/v1/admin/owner", json={"email": "taken@test.local"}
        ).status_code
        == 409
    )
    assert (
        client.patch(
            "/api/v1/admin/owner", json={"username": "taken"}
        ).status_code
        == 409
    )
    assert (
        client.patch(
            "/api/v1/admin/owner", json={"username": "a!"}
        ).status_code
        == 422
    )
    assert (
        client.patch(
            "/api/v1/admin/owner", json={"homepage": "javascript:alert(1)"}
        ).status_code
        == 422
    )

    socials = client.put(
        "/api/v1/admin/owner/socials",
        json={
            "socials": [
                {"platform": "github", "value": "bilin"},
                {"platform": "qq", "value": "123456"},
            ]
        },
    )
    assert socials.status_code == 200, socials.get_json()
    assert socials.get_json()["data"]["socials"] == [
        {"platform": "github", "value": "bilin"},
        {"platform": "qq", "value": "123456"},
    ]
    assert (
        client.put(
            "/api/v1/admin/owner/socials",
            json={"socials": [{"platform": "unknown", "value": "x"}]},
        ).status_code
        == 422
    )
    assert (
        client.put(
            "/api/v1/admin/owner/socials",
            json={"socials": [{"platform": "github", "value": " "}]},
        ).status_code
        == 422
    )

    mottos = client.put(
        "/api/v1/admin/owner/mottos",
        json={"mottos": ["第二句", "第三句"]},
    )
    assert mottos.status_code == 200, mottos.get_json()
    assert mottos.get_json()["data"]["mottos"] == ["第二句", "第三句"]
    assert (
        client.put(
            "/api/v1/admin/owner/mottos", json={"mottos": ["x" * 121]}
        ).status_code
        == 422
    )
    assert (
        client.put(
            "/api/v1/admin/owner/mottos", json={"mottos": ["  "]}
        ).status_code
        == 422
    )

    wrong = client.post(
        "/api/v1/admin/owner/password",
        json={"old_password": "Wrong@12345", "new_password": "NewOwner@12345"},
    )
    assert wrong.status_code == 422
    assert (
        client.post(
            "/api/v1/admin/owner/password",
            json={"old_password": OWNER_PASSWORD, "new_password": "short"},
        ).status_code
        == 422
    )
    changed = client.post(
        "/api/v1/admin/owner/password",
        json={"old_password": OWNER_PASSWORD, "new_password": "NewOwner@12345"},
    )
    assert changed.status_code == 200, changed.get_json()
    assert changed.get_json()["data"] == {"ok": True}

    # 修改密码后原后台会话仍然有效
    assert client.get("/api/v1/admin/settings").status_code == 200
    with app.app_context():
        owner = User.query.filter_by(role="owner").first()
        assert verify_password(owner.password_hash, "NewOwner@12345")
        assert not verify_password(owner.password_hash, OWNER_PASSWORD)


def test_mail_settings_validation_and_test_send(app, monkeypatch):
    client = _admin_client(app)
    disabled = client.post("/api/v1/admin/settings/mail/test", json={})
    assert disabled.status_code == 422
    assert "未启用" in disabled.get_json()["message"]

    incomplete = client.put(
        "/api/v1/admin/settings/mail",
        json={"enabled": True, "host": "smtp.test.local", "user": "mailer@test.local"},
    )
    assert incomplete.status_code == 422
    assert (
        client.put(
            "/api/v1/admin/settings/mail", json={"port": 70000}
        ).status_code
        == 422
    )

    saved = client.put(
        "/api/v1/admin/settings/mail",
        json={
            "enabled": True,
            "host": "smtp.test.local",
            "port": 465,
            "user": "mailer@test.local",
            "password": MAIL_PASSWORD,
            "from_addr": "mailer@test.local",
        },
    )
    assert saved.status_code == 200, saved.get_json()
    data = saved.get_json()["data"]
    assert data["password_set"] is True
    assert "password" not in data
    assert MAIL_PASSWORD not in saved.get_data(as_text=True)

    sent_calls = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            self.host = host
            self.port = port

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def login(self, user, password):
            sent_calls.append(("login", user, password))

        def sendmail(self, from_addr, to_addrs, message):
            sent_calls.append(("sendmail", from_addr, list(to_addrs), message))

    monkeypatch.setattr(mail_service.smtplib, "SMTP_SSL", FakeSMTP)
    response = client.post("/api/v1/admin/settings/mail/test", json={})
    assert response.status_code == 200, response.get_json()
    assert response.get_json()["data"] == {"sent": True, "to": OWNER_EMAIL}
    assert any(call[0] == "login" and call[2] == MAIL_PASSWORD for call in sent_calls)
    assert any(
        call[0] == "sendmail" and call[2] == [OWNER_EMAIL] for call in sent_calls
    )
    with app.app_context():
        row = EmailQueue.query.order_by(EmailQueue.id.desc()).first()
        assert row is not None
        assert row.to_addr == OWNER_EMAIL
        assert row.status == "sent"
        assert row.last_error is None

    custom = client.post(
        "/api/v1/admin/settings/mail/test", json={"to": "other@test.local"}
    )
    assert custom.status_code == 200
    assert custom.get_json()["data"]["to"] == "other@test.local"

    cleared = client.put(
        "/api/v1/admin/settings/mail",
        json={"enabled": False, "clear_password": True},
    )
    assert cleared.status_code == 200
    assert cleared.get_json()["data"]["password_set"] is False


def test_mail_test_failure_returns_reason_and_masks_password(app, monkeypatch):
    client = _admin_client(app)
    saved = client.put(
        "/api/v1/admin/settings/mail",
        json={
            "enabled": True,
            "host": "smtp.test.local",
            "port": 465,
            "user": "mailer@test.local",
            "password": MAIL_PASSWORD,
            "from_addr": "mailer@test.local",
        },
    )
    assert saved.status_code == 200

    def boom(*args, **kwargs):
        raise OSError("connection refused")

    monkeypatch.setattr(mail_service.smtplib, "SMTP_SSL", boom)
    response = client.post("/api/v1/admin/settings/mail/test", json={})
    assert response.status_code == 502, response.get_json()
    message = response.get_json()["message"]
    assert "测试邮件发送失败" in message
    assert "connection refused" in message
    assert MAIL_PASSWORD not in response.get_data(as_text=True)
    with app.app_context():
        row = EmailQueue.query.order_by(EmailQueue.id.desc()).first()
        assert row is not None
        assert row.status == "failed"
        assert "connection refused" in (row.last_error or "")


def test_public_site_config_exposes_new_fields_without_secrets(app):
    client = _admin_client(app)
    icon_hash = _upload_png(client, (1, 2, 3))
    owner_bg = _upload_png(client, (4, 5, 6))
    guest_bg = _upload_png(client, (7, 8, 9))

    assert (
        client.put(
            "/api/v1/admin/settings/site",
            json={
                "icon_hash": icon_hash,
                "login_bg_owner_hash": owner_bg,
                "login_bg_guest_hash": guest_bg,
            },
        ).status_code
        == 200
    )
    assert (
        client.put(
            "/api/v1/admin/settings/seo",
            json={"description": "全站默认描述"},
        ).status_code
        == 200
    )
    assert (
        client.put(
            "/api/v1/admin/settings/mail",
            json={
                "enabled": True,
                "host": "smtp.test.local",
                "port": 465,
                "user": "mailer@test.local",
                "password": MAIL_PASSWORD,
                "from_addr": "mailer@test.local",
            },
        ).status_code
        == 200
    )
    assert (
        client.put(
            "/api/v1/admin/settings/map",
            json={"provider": "amap", "key": MAP_KEY},
        ).status_code
        == 200
    )

    public = app.test_client().get("/api/v1/site/config")
    assert public.status_code == 200
    data = public.get_json()["data"]
    assert data["site"]["icon_url"] == f"http://img.test/{icon_hash}.png"
    assert data["site"]["seo_description"] == "全站默认描述"
    login_bg = data["login_backgrounds"]
    assert login_bg["owner"] == f"http://img.test/{owner_bg}.png"
    assert login_bg["guest"] == f"http://img.test/{guest_bg}.png"
    assert login_bg["owner_color"] == "#040506"
    assert login_bg["guest_color"] == "#070809"
    assert login_bg["owner_lqip"].startswith("data:image/")
    assert login_bg["guest_lqip"].startswith("data:image/")
    for key in (
        "front_title",
        "admin_title",
        "logo_url",
        "icp",
        "police_record",
        "seo_keywords",
        "seo_description",
        "icon_url",
    ):
        assert key in data["site"]
    assert data["owner"]["nickname"] == "Owner"
    assert "features" in data and "image" in data and "home" in data
    body = public.get_data(as_text=True)
    assert MAIL_PASSWORD not in body
    assert MAP_KEY not in body
