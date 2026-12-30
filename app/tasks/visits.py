from __future__ import annotations

from app.extensions import celery


@celery.task(name="visits.flush")
def flush_visit_logs_task(target_date: str | None = None):
    """每日 00:05 将 Redis 访问明细聚合落库到 visit_daily / visit_page_daily。"""
    from app import create_app
    from app.services.visits import flush_visits

    app = create_app()
    with app.app_context():
        result = flush_visits(target_date)
        app.logger.info(
            "访问统计落库完成：%s pv=%s uv=%s ip_uv=%s pages=%s",
            result["date"],
            result["pv"],
            result["uv"],
            result["ip_uv"],
            result["pages"],
        )
        return result
