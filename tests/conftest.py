from __future__ import annotations

import pytest

from app import create_app
from app.config import Config
from app.extensions import db
from app.models.album import Album, Volume
from app.models.user import User
from app.utils.auth import hash_password

OWNER_EMAIL = "owner@test.local"
OWNER_PASSWORD = "Owner@12345"


@pytest.fixture()
def app(tmp_path):
    class TestConfig(Config):
        TESTING = True
        SECRET_KEY = "test-front-secret"
        ADMIN_SECRET_KEY = "test-admin-secret"
        SQLALCHEMY_DATABASE_URI = "sqlite:///" + (tmp_path / "test.db").as_posix()
        SQLALCHEMY_ENGINE_OPTIONS = {
            "connect_args": {"check_same_thread": False}
        }
        IMAGE_ROOT = str(tmp_path / "images")
        IMAGE_BASE_URL = "http://img.test"
        BACKUP_DIR = str(tmp_path / "backups")
        BACKUP_KEEP = 14
        LOG_DIR = str(tmp_path / "logs")
        GEO_DATA_DIR = str(tmp_path / "geo")
        GEO_SOURCE_URL = ""
        CELERY_TASK_ALWAYS_EAGER = True
        CELERY_BROKER_URL = "memory://"
        REDIS_URL = ""
        RATELIMIT_ENABLED = False
        RATELIMIT_STORAGE_URI = "memory://"
        DEV_EXPOSE_CODES = True
        FRONTEND_ORIGIN = "http://front.test"
        ADMIN_ORIGIN = "http://admin.test"

    application = create_app(TestConfig)
    with application.app_context():
        db.create_all()
        owner = User(
            role="owner",
            email=OWNER_EMAIL,
            password_hash=hash_password(OWNER_PASSWORD),
            nickname="Owner",
            status="approved",
        )
        album = Album(name="系统相册", is_system=True)
        db.session.add_all([owner, album])
        db.session.commit()
        volume = Volume(album_id=album.id, name="测试卷")
        db.session.add(volume)
        for name in ("主人头像卷", "游客头像卷", "图床其他卷"):
            db.session.add(Volume(album_id=album.id, name=name, is_system=True))
        db.session.commit()
        application.config["TEST_VOLUME_ID"] = volume.id

    yield application

    with application.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def guest(client):
    """注册并登录一个 pending 游客，返回 (email, password)。"""
    email = "guest@test.local"
    password = "Guest@12345"
    response = client.post(
        "/api/v1/auth/email/code", json={"email": email, "purpose": "register"}
    )
    code = response.get_json()["data"]["debug_code"]
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "code": code, "nickname": "游客"},
    )
    assert response.status_code == 201
    return email, password
