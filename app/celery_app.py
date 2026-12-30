from __future__ import annotations

from app import create_app
from app.extensions import celery

app = create_app()
celery.set_default()

from app.tasks import backup, games, images, mail, visits  # noqa: E402,F401
