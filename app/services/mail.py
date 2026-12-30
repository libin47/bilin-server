from __future__ import annotations

import smtplib
from email.header import Header
from email.mime.text import MIMEText
from email.utils import formataddr

from flask import current_app

from app.extensions import db
from app.models.account import EmailQueue
from app.services.settings import get_setting


def mail_enabled() -> bool:
    return bool(get_setting("mail.enabled"))


def queue_email(to_addr: str, subject: str, body: str) -> EmailQueue:
    """写入邮件队列并投递异步任务；未配置邮件服务时只落库不发送。"""
    row = EmailQueue(to_addr=to_addr, subject=subject, body=body, status="pending")
    db.session.add(row)
    db.session.commit()

    if current_app.config["CELERY_TASK_ALWAYS_EAGER"]:
        send_email_now(row.id)
    else:
        from app.tasks.mail import send_email_task

        send_email_task.delay(row.id)
    return row


def send_email_now(queue_id: int) -> bool:
    """同步发送一封队列邮件，返回是否成功。"""
    row = db.session.get(EmailQueue, queue_id)
    if row is None or row.status == "sent":
        return row is not None

    if not mail_enabled():
        row.status = "failed"
        row.last_error = "邮件服务未启用（mail.enabled=false），仅记录队列"
        db.session.commit()
        current_app.logger.warning("邮件未发送（服务未启用）：%s / %s", row.to_addr, row.subject)
        return False

    host = str(get_setting("mail.host") or "smtp.qq.com")
    port = int(get_setting("mail.port") or 465)
    user = str(get_setting("mail.user") or "")
    password = str(get_setting("mail.password") or "")
    from_addr = str(get_setting("mail.from") or user)

    message = MIMEText(row.body, "plain", "utf-8")
    message["Subject"] = Header(row.subject, "utf-8")
    message["From"] = formataddr(("Bilin", from_addr))
    message["To"] = row.to_addr

    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=15) as smtp:
                smtp.login(user, password)
                smtp.sendmail(from_addr, [row.to_addr], message.as_string())
        else:
            with smtplib.SMTP(host, port, timeout=15) as smtp:
                smtp.starttls()
                smtp.login(user, password)
                smtp.sendmail(from_addr, [row.to_addr], message.as_string())
    except Exception as exc:  # noqa: BLE001
        row.retries += 1
        row.last_error = str(exc)[:500]
        row.status = "failed" if row.retries >= 3 else "pending"
        row.next_at = None
        db.session.commit()
        current_app.logger.exception("邮件发送失败：%s", row.to_addr)
        return False

    row.status = "sent"
    row.last_error = None
    row.next_at = None
    db.session.commit()
    return True


def mail_config_error() -> str | None:
    """检查邮件服务是否已启用且必要配置完整，返回错误提示或 None。"""
    if not mail_enabled():
        return "邮件服务未启用，请先在邮箱设置中启用并保存"
    host = str(get_setting("mail.host") or "").strip()
    port = int(get_setting("mail.port") or 0)
    user = str(get_setting("mail.user") or "").strip()
    password = str(get_setting("mail.password") or "")
    from_addr = str(get_setting("mail.from") or "").strip() or user
    if not host or not 1 <= port <= 65535 or not user or not password or not from_addr:
        return "请先完善并保存 SMTP 主机、端口、账号、密码和发件人配置"
    return None


def send_test_email(to_addr: str) -> tuple[bool, str | None]:
    """同步发送一封测试邮件，返回 (是否成功, 失败原因)。"""
    row = EmailQueue(
        to_addr=to_addr,
        subject="【守望者的麦田】测试邮件",
        body="这是一封来自「守望者的麦田」配置中心的测试邮件，收到即表示 SMTP 配置可用。",
        status="pending",
    )
    db.session.add(row)
    db.session.commit()
    ok = send_email_now(row.id)
    if not ok:
        error = row.last_error or "未知错误"
        row.status = "failed"
        db.session.commit()
        return False, error
    return True, None


def send_code_email(email: str, code: str, purpose: str) -> None:
    action = "注册" if purpose == "register" else "重置密码"
    body = (
        f"你正在{action}「守望者的麦田」，验证码为：{code}\n"
        "验证码 10 分钟内有效，如非本人操作请忽略本邮件。"
    )
    queue_email(email, f"【守望者的麦田】{action}验证码", body)


def send_reset_email(email: str, link: str) -> None:
    body = (
        "你正在重置「守望者的麦田」账号密码，请在 30 分钟内打开以下链接完成重置：\n"
        f"{link}\n"
        "如非本人操作请忽略本邮件。"
    )
    queue_email(email, "【守望者的麦田】重置密码", body)
