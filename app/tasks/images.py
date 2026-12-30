from app.extensions import celery


@celery.task(name="images.generate_thumbnails")
def generate_thumbnails_task(digest: str, ext: str):
    from app import create_app
    from app.services.images import generate_thumbnails

    app = create_app()
    with app.app_context():
        return generate_thumbnails(digest, ext)


@celery.task(name="images.scan")
def scan_images_task():
    from app import create_app
    from app.services.gallery import scan_images
    from app.services.jobs import run_tracked_job

    app = create_app()
    with app.app_context():
        _, report = run_tracked_job(
            "images.scan", scan_images, params={"trigger": "schedule"}
        )
        app.logger.info(
            "图床扫描完成：DB %s，磁盘 %s，孤儿 %s，缺文件 %s",
            report["db_total"],
            report["disk_total"],
            len(report["orphans"]),
            len(report["missing_files"]),
        )
        return report

