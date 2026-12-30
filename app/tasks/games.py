from app.extensions import celery


@celery.task(name="games.fetch_covers")
def fetch_game_covers_task():
    """补齐缺失的游戏封面/横幅，下载后走图床并归档到游戏封面卷或指定卷。"""
    from app import create_app
    from app.services.game_covers import run_fetch_covers
    from app.services.jobs import run_tracked_job

    app = create_app()
    with app.app_context():
        _, result = run_tracked_job(
            "games.fetch_covers",
            run_fetch_covers,
            params={"trigger": "task"},
        )
        app.logger.info("游戏封面抓取完成：%s 个游戏", len(result["updated"]))
        return result
