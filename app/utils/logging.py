from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

MAX_BYTES = 5 * 1024 * 1024
BACKUP_COUNT = 5


def configure_logging(app, log_dir: str | None = None, level: str = "INFO") -> list[Path]:
    """为应用挂载轮转文件日志：app.log 记录全部，error.log 记录 ERROR 及以上。"""
    directory = Path(log_dir or app.config.get("LOG_DIR") or "")
    if not str(directory):
        return []
    directory.mkdir(parents=True, exist_ok=True)

    resolved_level = getattr(logging, str(level or "INFO").upper(), logging.INFO)
    app.logger.setLevel(resolved_level)

    existing = {
        getattr(handler, "_bilin_log_path", None) for handler in app.logger.handlers
    }
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    targets = [
        (directory / "app.log", resolved_level),
        (directory / "error.log", logging.ERROR),
    ]
    created: list[Path] = []
    for path, handler_level in targets:
        resolved = path.resolve()
        if resolved in existing:
            continue
        handler = RotatingFileHandler(
            resolved,
            maxBytes=MAX_BYTES,
            backupCount=BACKUP_COUNT,
            encoding="utf-8",
        )
        handler.setLevel(handler_level)
        handler.setFormatter(formatter)
        handler._bilin_log_path = resolved  # type: ignore[attr-defined]
        app.logger.addHandler(handler)
        created.append(resolved)
    if created:
        app.logger.propagate = False
    return created
