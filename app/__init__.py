from __future__ import annotations

from pathlib import Path

from flask import Flask

from app.config import Config
from app.extensions import api as api_ext
from app.extensions import celery, cors, db, limiter, migrate
from app.utils.csrf import register_csrf
from app.utils.errors import register_error_handlers


def create_app(config_object=Config) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_object)

    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    Path(app.config["IMAGE_ROOT"]).mkdir(parents=True, exist_ok=True)
    app.json.ensure_ascii = False

    if not app.config.get("TESTING") and app.config.get("LOG_DIR"):
        from app.utils.logging import configure_logging

        configure_logging(
            app, app.config["LOG_DIR"], app.config.get("LOG_LEVEL", "INFO")
        )
        app.logger.info("Bilin 服务初始化完成")

    db.init_app(app)
    from app import models  # noqa: F401  确保建表时注册全部模型

    migrate.init_app(app, db)
    cors.init_app(
        app,
        resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}},
        supports_credentials=True,
    )
    limiter.init_app(app)
    api_ext.init_app(app)

    from celery.schedules import crontab

    celery.conf.update(
        broker_url=app.config["CELERY_BROKER_URL"],
        task_always_eager=app.config["CELERY_TASK_ALWAYS_EAGER"],
        task_eager_propagates=True,
        timezone="Asia/Shanghai",
        enable_utc=True,
        beat_schedule={
            "scan-images-weekly": {
                "task": "images.scan",
                "schedule": crontab(day_of_week="sun", hour=4, minute=0),
            },
            "flush-visit-logs-daily": {
                "task": "visits.flush",
                "schedule": crontab(hour=0, minute=5),
            },
            "backup-db-daily": {
                "task": "backup.db",
                "schedule": crontab(hour=3, minute=0),
            },
        },
    )

    from app.api import register_blueprints
    from app.api.seo import register_seo_routes

    register_blueprints(api_ext)
    register_seo_routes(app)
    register_error_handlers(app)
    register_csrf(app)

    from app.utils.security import register_security_headers

    register_security_headers(app)

    from app.cli import register_cli

    register_cli(app)
    return app
