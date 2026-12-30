from __future__ import annotations

from app.models.user import User
from app.utils.unlock import has_grant

ACCESS_TYPES = {
    "public",
    "hidden",
    "question",
    "login",
    "verified",
    "specified",
}


def normalize_answer(value: str) -> str:
    return "".join(str(value).strip().lower().split())


def check_answer(payload: dict | None, answer: str) -> bool:
    answers = (payload or {}).get("answers") or []
    normalized = normalize_answer(answer)
    return any(normalize_answer(item) == normalized for item in answers)


def evaluate_access(
    user: User | None,
    access_type: str,
    payload: dict | None,
    content_type: str,
    content_id: int,
) -> dict:
    """根据身份与解锁 Cookie 计算内容访问结果（不含答案）。"""
    access_type = access_type or "public"
    if access_type not in ACCESS_TYPES:
        access_type = "public"

    def result(granted: bool, reason: str) -> dict:
        data = {"type": access_type, "granted": granted, "reason": reason}
        if access_type == "question" and not granted:
            data["question"] = (payload or {}).get("question") or ""
        return data

    if user is not None and user.role == "owner":
        return result(True, "owner")

    if access_type == "public":
        return result(True, "public")
    if access_type == "hidden":
        return result(False, "owner_only")
    if access_type == "question":
        if has_grant(content_type, content_id):
            return result(True, "unlocked")
        return result(False, "answer_required")
    if access_type == "login":
        if user is None:
            return result(False, "login_required")
        return result(True, "logged_in")
    if access_type == "verified":
        if user is None:
            return result(False, "login_required")
        if user.status != "approved":
            return result(False, "verified_required")
        return result(True, "verified")
    if access_type == "specified":
        if user is None:
            return result(False, "login_required")
        if user.status != "approved":
            return result(False, "verified_required")
        allowed_ids = (payload or {}).get("user_ids") or []
        if user.id in allowed_ids:
            return result(True, "specified")
        return result(False, "not_allowed")
    return result(False, "not_allowed")
