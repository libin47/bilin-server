from app.extensions import celery


@celery.task(name="mail.send")
def send_email_task(queue_id: int):
    from app import create_app
    from app.services.mail import send_email_now

    app = create_app()
    with app.app_context():
        return send_email_now(queue_id)
