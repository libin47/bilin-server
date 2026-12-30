from __future__ import annotations

from app.extensions import db
from app.utils.time import utcnow

JOB_STATUSES = ("running", "success", "failed")


class AsyncJob(db.Model):
    __tablename__ = "async_jobs"
    __table_args__ = (db.Index("ix_async_jobs_type_time", "job_type", "started_at"),)

    id = db.Column(db.Integer, primary_key=True)
    job_type = db.Column(db.String(64), nullable=False, index=True)
    status = db.Column(db.String(16), nullable=False, default="running", index=True)
    params = db.Column(db.JSON)
    result = db.Column(db.JSON)
    error = db.Column(db.Text)
    started_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    finished_at = db.Column(db.DateTime)
