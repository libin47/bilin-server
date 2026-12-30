from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import current_app

from app.extensions import db
from app.services.jobs import run_tracked_job
from app.utils.errors import ApiError
from app.utils.time import iso

LOCAL_TZ = timezone(timedelta(hours=8))
BACKUP_PREFIX = "bilin-"
BACKUP_SUFFIX = ".db"


def _local_now() -> datetime:
    return datetime.now(LOCAL_TZ).replace(tzinfo=None)


def _sqlite_path() -> Path:
    uri = current_app.config.get("SQLALCHEMY_DATABASE_URI") or ""
    if not uri.startswith("sqlite:///"):
        raise ApiError(400, "当前数据库不是 SQLite，无法执行文件备份")
    raw = uri[len("sqlite:///") :].split("?", 1)[0]
    path = Path(raw)
    if not path.is_absolute():
        path = Path.cwd() / path
    return path.resolve()


def backup_dir() -> Path:
    path = Path(current_app.config["BACKUP_DIR"])
    path.mkdir(parents=True, exist_ok=True)
    return path


def backup_keep() -> int:
    return max(1, int(current_app.config.get("BACKUP_KEEP", 14)))


def _backup_item(path: Path) -> dict:
    stat = path.stat()
    created = datetime.fromtimestamp(stat.st_mtime, timezone.utc).replace(tzinfo=None)
    return {"name": path.name, "size": stat.st_size, "created_at": iso(created)}


def _prune(directory: Path, keep: int) -> list[str]:
    files = sorted(
        (item for item in directory.iterdir() if item.is_file() and _matches(item.name)),
        key=lambda item: (item.stat().st_mtime, item.name),
    )
    removed: list[str] = []
    for item in files[:-keep] if len(files) > keep else []:
        removed.append(item.name)
        item.unlink(missing_ok=True)
    return removed


def _matches(name: str) -> bool:
    return name.startswith(BACKUP_PREFIX) and name.endswith(BACKUP_SUFFIX)


def list_backups() -> dict:
    directory = backup_dir()
    files = [item for item in directory.iterdir() if item.is_file() and _matches(item.name)]
    files.sort(key=lambda item: (item.stat().st_mtime, item.name), reverse=True)
    return {
        "items": [_backup_item(item) for item in files],
        "total": len(files),
        "keep": backup_keep(),
    }


def create_backup(now: datetime | None = None) -> dict:
    """使用 SQLite 在线备份 API 生成一致性快照，并按保留份数清理旧备份。"""
    source = _sqlite_path()
    if not source.exists():
        raise ApiError(500, "数据库文件不存在，无法备份")
    directory = backup_dir()
    stamp = (now or _local_now()).strftime("%Y%m%d-%H%M%S")
    target = directory / f"{BACKUP_PREFIX}{stamp}{BACKUP_SUFFIX}"
    index = 1
    while target.exists():
        target = directory / f"{BACKUP_PREFIX}{stamp}-{index}{BACKUP_SUFFIX}"
        index += 1

    src = sqlite3.connect(str(source))
    dst = sqlite3.connect(str(target))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()

    removed = _prune(directory, backup_keep())
    return {"backup": _backup_item(target), "removed": removed, "keep": backup_keep()}


def run_backup(trigger: str = "manual") -> tuple[dict, object]:
    job, outcome = run_tracked_job(
        "backup.db",
        create_backup,
        params={"trigger": trigger, "keep": backup_keep()},
    )
    return outcome, job


def _safe_backup_path(name: str) -> Path:
    if not name or Path(name).name != name or not _matches(name):
        raise ApiError(400, "备份文件名不合法")
    path = backup_dir() / name
    if not path.is_file():
        raise ApiError(404, "备份文件不存在")
    return path


def restore_backup(name: str) -> dict:
    """用指定备份覆盖当前 SQLite 数据库（恢复前校验备份完整性）。"""
    source = _safe_backup_path(name)
    try:
        check_conn = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)
        try:
            check = check_conn.execute("PRAGMA quick_check").fetchone()
        finally:
            check_conn.close()
    except sqlite3.DatabaseError as exc:
        raise ApiError(400, f"备份文件无法读取：{exc}") from exc
    if not check or check[0] != "ok":
        raise ApiError(400, "备份文件校验失败，可能已损坏")

    destination = _sqlite_path()
    destination.parent.mkdir(parents=True, exist_ok=True)
    db.session.remove()
    db.engine.dispose()

    src = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)
    dst = sqlite3.connect(str(destination))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    db.engine.dispose()
    return {"restored": source.name}
