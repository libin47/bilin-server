from __future__ import annotations

import logging
from pathlib import Path

from app.extensions import celery, db
from app.models.album import Album, Volume
from app.models.content import Blog, BlogCategory, Page
from app.models.game import Game
from app.services.backup import create_backup, restore_backup
from app.utils.logging import configure_logging
from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD


def admin_login(client):
    response = client.post(
        "/api/v1/admin/auth/login",
        json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
    )
    assert response.status_code == 200


def test_sitemap_and_robots_filter_private_content(app, client):
    with app.app_context():
        category = BlogCategory(name="随笔")
        db.session.add(category)
        db.session.flush()
        public_blog = Blog(
            title="公开随笔",
            category_id=category.id,
            content_md="hello",
            access_type="public",
        )
        hidden_blog = Blog(
            title="隐藏随笔",
            category_id=category.id,
            content_md="secret",
            access_type="hidden",
        )
        question_blog = Blog(
            title="答题随笔",
            category_id=category.id,
            content_md="quiz",
            access_type="question",
            access_payload={"question": "1+1", "answers": ["2"]},
        )
        album = Album(name="旅行相册", description="公开相册")
        db.session.add_all([public_blog, hidden_blog, question_blog, album])
        db.session.flush()
        public_volume = Volume(
            album_id=album.id, name="公开卷", access_type="public"
        )
        hidden_volume = Volume(
            album_id=album.id, name="隐藏卷", access_type="hidden"
        )
        system_album = Album.query.filter_by(is_system=True).first()
        system_volume = Volume(
            album_id=system_album.id, name="系统公开卷", access_type="public", is_system=True
        )
        page = Page(title="关于本站", path="about-site", content_md="内容")
        db.session.add_all(
            [public_volume, hidden_volume, system_volume, page]
        )
        db.session.commit()
        ids = {
            "category": category.id,
            "public_blog": public_blog.id,
            "hidden_blog": hidden_blog.id,
            "question_blog": question_blog.id,
            "album": album.id,
            "public_volume": public_volume.id,
            "hidden_volume": hidden_volume.id,
            "system_album": system_album.id,
            "system_volume": system_volume.id,
        }

    response = client.get("/sitemap.xml")
    assert response.status_code == 200
    assert response.mimetype == "application/xml"
    assert "Cache-Control" in response.headers
    text = response.get_data(as_text=True)
    base = "http://front.test"
    assert f"{base}/</loc>" in text
    assert f"{base}/blog</loc>" in text
    assert f"{base}/blog/{ids['category']}</loc>" in text
    assert f"{base}/blog/{ids['category']}/{ids['public_blog']}</loc>" in text
    assert f"/blog/{ids['category']}/{ids['hidden_blog']}<" not in text
    assert f"/blog/{ids['category']}/{ids['question_blog']}<" not in text
    assert f"{base}/albums/{ids['album']}</loc>" in text
    assert (
        f"{base}/albums/{ids['album']}/{ids['public_volume']}</loc>" in text
    )
    assert f"/albums/{ids['album']}/{ids['hidden_volume']}<" not in text
    assert f"/albums/{ids['system_album']}<" not in text
    assert (
        f"/albums/{ids['system_album']}/{ids['system_volume']}<" not in text
    )
    assert f"{base}/about/about-site</loc>" in text
    assert "/login" not in text

    robots = client.get("/robots.txt")
    assert robots.status_code == 200
    assert robots.mimetype == "text/plain"
    robots_text = robots.get_data(as_text=True)
    assert "User-agent: *" in robots_text
    assert "Disallow: /admin" in robots_text
    assert "Disallow: /login" in robots_text
    assert f"Sitemap: {base}/sitemap.xml" in robots_text


def test_backup_api_retention_and_restore(app, client, tmp_path):
    guest = app.test_client()
    assert guest.get("/api/v1/admin/system/backups").status_code == 401
    assert guest.post("/api/v1/admin/system/backups").status_code == 401

    admin_login(client)
    listing = client.get("/api/v1/admin/system/backups")
    assert listing.status_code == 200
    data = listing.get_json()["data"]
    assert data["items"] == []
    assert data["keep"] == 14
    assert data["total"] == 0

    created = client.post("/api/v1/admin/system/backups")
    assert created.status_code == 200
    payload = created.get_json()["data"]
    backup = payload["backup"]
    assert backup["name"].startswith("bilin-") and backup["name"].endswith(".db")
    assert backup["size"] > 0
    assert payload["job"]["job_type"] == "backup.db"
    assert payload["job"]["status"] == "success"
    backup_path = Path(tmp_path / "backups") / backup["name"]
    assert backup_path.is_file()

    jobs = client.get("/api/v1/admin/system/jobs")
    assert jobs.status_code == 200
    job_data = jobs.get_json()["data"]
    assert job_data["total"] >= 1
    assert any(item["job_type"] == "backup.db" for item in job_data["items"])
    filtered = client.get("/api/v1/admin/system/jobs?job_type=backup.db&status=success")
    assert filtered.status_code == 200
    assert filtered.get_json()["data"]["total"] >= 1

    with app.app_context():
        db.session.add(Page(title="备份后新增", path="after-backup", content_md="x"))
        db.session.commit()
        assert Page.query.filter_by(path="after-backup").first() is not None
        restore_backup(backup["name"])
        assert Page.query.filter_by(path="after-backup").first() is None
        assert Page.query.count() == 0

    runner = app.test_cli_runner()
    denied = runner.invoke(args=["restore-db", backup["name"]])
    assert denied.exit_code != 0
    accepted = runner.invoke(args=["restore-db", backup["name"], "--yes"])
    assert accepted.exit_code == 0
    assert "已从备份恢复数据库" in accepted.output

    with app.app_context():
        app.config["BACKUP_KEEP"] = 2
        names = []
        for _ in range(3):
            outcome = create_backup()
            names.append(outcome["backup"]["name"])
        remaining = client.get("/api/v1/admin/system/backups").get_json()["data"]
        assert remaining["total"] == 2
        assert remaining["keep"] == 2
        kept = {item["name"] for item in remaining["items"]}
        assert names[-1] in kept and names[-2] in kept
        assert names[0] not in kept
        assert not (Path(tmp_path / "backups") / names[0]).exists()


def test_async_jobs_scan_and_fetch_cover(app, client):
    assert "backup-db-daily" in celery.conf.beat_schedule
    assert celery.conf.beat_schedule["backup-db-daily"]["task"] == "backup.db"

    admin_login(client)
    scan = client.post("/api/v1/admin/images/scan")
    assert scan.status_code == 200
    assert "db_total" in scan.get_json()["data"]

    with app.app_context():
        game = Game(name="测试游戏", art_query="test-game")
        db.session.add(game)
        db.session.commit()
        game_id = game.id

    app.config["GAME_COVER_PROVIDER"] = "placeholder"
    fetched = client.post(f"/api/v1/admin/games/{game_id}/fetch-cover", json={})
    assert fetched.status_code == 200
    assert set(fetched.get_json()["data"]["updated"]) == {"cover", "banner"}

    jobs = client.get("/api/v1/admin/system/jobs?page_size=50").get_json()["data"]
    job_types = {item["job_type"] for item in jobs["items"]}
    assert "images.scan" in job_types
    assert "games.fetch_cover" in job_types
    assert all(item["status"] == "success" for item in jobs["items"])


def test_image_url_replace_preview_and_apply(app, client):
    guest = app.test_client()
    assert (
        guest.post(
            "/api/v1/admin/system/image-url-replace",
            json={"old_base": "https://old.example", "dry_run": True},
        ).status_code
        == 401
    )

    admin_login(client)
    with app.app_context():
        category = BlogCategory(name="替换测试")
        db.session.add(category)
        db.session.flush()
        blog = Blog(
            title="旧图床随笔",
            category_id=category.id,
            content_md=(
                "![a](https://old.example/path/to/a.jpg)\n"
                "![b](https://OLD.example/path/b.PNG?x=1#h)\n"
                "![外站](https://old.example.evil/a.jpg)\n"
                "[文本](https://old.example/file.txt)"
            ),
        )
        game = Game(
            name="旧图床游戏",
            review_md="![g](https://old.example/games/g.webp)",
        )
        db.session.add_all([blog, game])
        db.session.commit()
        blog_id = blog.id
        game_id = game.id

    preview = client.post(
        "/api/v1/admin/system/image-url-replace",
        json={"old_base": "https://old.example/", "dry_run": True},
    )
    assert preview.status_code == 200
    data = preview.get_json()["data"]
    assert data["new_base"] == "http://img.test"
    assert data["blogs_matched"] == 1
    assert data["games_matched"] == 1
    assert data["total_replacements"] == 3
    assert data["updated_blogs"] == 0
    assert data["updated_games"] == 0
    assert data["samples"][0]["before"] == "https://old.example/path/to/a.jpg"
    assert data["samples"][0]["after"] == "http://img.test/path/to/a.jpg"

    with app.app_context():
        assert "https://old.example" in db.session.get(Blog, blog_id).content_md
        assert "https://old.example" in db.session.get(Game, game_id).review_md

    applied = client.post(
        "/api/v1/admin/system/image-url-replace",
        json={"old_base": "https://old.example", "dry_run": False},
    )
    assert applied.status_code == 200
    result = applied.get_json()["data"]
    assert result["updated_blogs"] == 1
    assert result["updated_games"] == 1
    assert result["total_replacements"] == 3

    with app.app_context():
        blog_content = db.session.get(Blog, blog_id).content_md
        assert "http://img.test/path/to/a.jpg" in blog_content
        assert "http://img.test/path/b.PNG?x=1#h" in blog_content
        assert "https://old.example.evil/a.jpg" in blog_content
        assert "https://old.example/file.txt" in blog_content
        assert "http://img.test/games/g.webp" in db.session.get(Game, game_id).review_md

    assert (
        client.post(
            "/api/v1/admin/system/image-url-replace",
            json={"old_base": "http://img.test", "dry_run": True},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/admin/system/image-url-replace",
            json={"old_base": "not-a-url", "dry_run": True},
        ).status_code
        == 422
    )


def test_configure_logging_writes_rotating_files(app, tmp_path):
    log_dir = tmp_path / "custom-logs"
    created = configure_logging(app, str(log_dir), "INFO")
    try:
        assert len(created) == 2
        app.logger.info("测试日志-INFO")
        app.logger.error("测试日志-ERROR")
        for handler in app.logger.handlers:
            handler.flush()
        app_text = (log_dir / "app.log").read_text(encoding="utf-8")
        error_text = (log_dir / "error.log").read_text(encoding="utf-8")
        assert "测试日志-INFO" in app_text
        assert "测试日志-ERROR" in app_text
        assert "测试日志-ERROR" in error_text
        assert "测试日志-INFO" not in error_text
    finally:
        for handler in list(app.logger.handlers):
            if getattr(handler, "_bilin_log_path", None):
                app.logger.removeHandler(handler)
                handler.close()
        app.logger.setLevel(logging.NOTSET)


def test_api_docs_uses_local_swagger_assets(client):
    docs = client.get("/api/docs")
    assert docs.status_code == 200
    html = docs.get_data(as_text=True)
    assert "/static/swagger-ui/swagger-ui.css" in html
    assert "/static/swagger-ui/swagger-ui-bundle.js" in html
    assert "/static/swagger-ui/swagger-ui-standalone-preset.js" in html
    assert "cdn.jsdelivr.net" not in html
    for name in (
        "swagger-ui.css",
        "swagger-ui-bundle.js",
        "swagger-ui-standalone-preset.js",
    ):
        asset = client.get(f"/static/swagger-ui/{name}")
        assert asset.status_code == 200, name
