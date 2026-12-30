from app.extensions import celery


@celery.task(name="backup.db")
def backup_database_task():
    """每日数据库备份：生成 SQLite 快照并按份数清理。"""
    from app import create_app
    from app.services.backup import run_backup

    app = create_app()
    with app.app_context():
        outcome, job = run_backup(trigger="scheduled")
        app.logger.info(
            "数据库备份完成：%s（%s 字节，清理 %s 份，任务 #%s）",
            outcome["backup"]["name"],
            outcome["backup"]["size"],
            len(outcome["removed"]),
            job.id,
        )
        return outcome
