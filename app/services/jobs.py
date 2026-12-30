from __future__ import annotations

import json
from typing import Any, Callable

from flask import current_app

from app.extensions import db
from app.models.system import AsyncJob
from app.utils.time import iso, utcnow


def _jsonable(value: Any) -> Any:
    if value is None:
        return None
    try:
        json.dumps(value, ensure_ascii=False)
        return value
    except TypeError:
        return json.loads(json.dumps(value, ensure_ascii=False, default=str))


def job_payload(job: AsyncJob) -> dict:
    return {
        "id": job.id,
        "job_type": job.job_type,
        "status": job.status,
        "params": job.params,
        "result": job.result,
        "error": job.error,
        "started_at": iso(job.started_at),
        "finished_at": iso(job.finished_at),
    }


def start_job(job_type: str, params: dict | None = None) -> AsyncJob:
    job = AsyncJob(
        job_type=job_type,
        status="running",
        params=_jsonable(params) if params is not None else None,
    )
    db.session.add(job)
    db.session.commit()
    return job


def finish_job(job_id: int, result: Any = None) -> AsyncJob | None:
    job = db.session.get(AsyncJob, job_id)
    if job is None:
        return None
    job.status = "success"
    job.result = _jsonable(result)
    job.error = None
    job.finished_at = utcnow()
    db.session.commit()
    return job


def fail_job(job_id: int, error: Exception | str) -> AsyncJob | None:
    try:
        db.session.rollback()
    except Exception:  # noqa: BLE001  回滚失败不阻塞任务失败记录
        pass
    job = db.session.get(AsyncJob, job_id)
    if job is None:
        return None
    job.status = "failed"
    job.error = str(error) or error.__class__.__name__
    job.finished_at = utcnow()
    db.session.commit()
    return job


def run_tracked_job(
    job_type: str,
    runner: Callable[[], Any],
    params: dict | None = None,
) -> tuple[AsyncJob, Any]:
    """创建任务记录并执行 runner；成功/失败均写入结果与错误。"""
    job = start_job(job_type, params)
    job_id = job.id
    current_app.logger.info("任务开始：#%s %s params=%s", job_id, job_type, job.params)
    try:
        result = runner()
    except Exception as exc:
        fail_job(job_id, exc)
        current_app.logger.error("任务失败：#%s %s：%s", job_id, job_type, exc)
        raise
    finished = finish_job(job_id, result)
    current_app.logger.info("任务完成：#%s %s", job_id, job_type)
    return finished, result


def list_jobs(
    job_type: str | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    stmt = AsyncJob.query
    if job_type:
        stmt = stmt.filter(AsyncJob.job_type == job_type)
    if status:
        stmt = stmt.filter(AsyncJob.status == status)
    total = stmt.count()
    rows = (
        stmt.order_by(AsyncJob.started_at.desc(), AsyncJob.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "items": [job_payload(row) for row in rows],
        "page": page,
        "page_size": page_size,
        "total": total,
    }
