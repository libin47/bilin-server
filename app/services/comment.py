from __future__ import annotations

from flask import request
from sqlalchemy.orm import joinedload, selectinload

from app.extensions import db
from app.models.album import Volume
from app.models.comment import Comment, Reply
from app.models.content import Blog, BlogCategory, Page
from app.models.game import Game
from app.models.trip import Footprint
from app.models.user import User
from app.services.access import evaluate_access
from app.services.mail import queue_email
from app.services.region import resolve_region
from app.services.settings import get_setting
from app.utils.errors import ApiError
from app.utils.time import iso

TARGET_LABELS = {
    "blog": "随笔",
    "blog_category": "随笔书籍",
    "volume": "相册卷",
    "game": "游戏",
    "page": "页面",
    "footprint": "足迹",
}

_TARGET_MODELS = {
    "blog": Blog,
    "blog_category": BlogCategory,
    "volume": Volume,
    "page": Page,
    "game": Game,
    "footprint": Footprint,
}


def _target_title(row, target_type: str) -> str:
    if target_type in {"volume", "game", "blog_category"}:
        return row.name
    if target_type == "footprint":
        return row.title or row.tile_name or f"{row.city}足迹"
    return row.title


def comment_enabled() -> bool:
    return bool(get_setting("comment.enabled"))


def show_region() -> bool:
    return bool(get_setting("comment.show_region"))


def block_words() -> list[str]:
    raw = str(get_setting("comment.block_words") or "")
    words = []
    for chunk in raw.replace("，", "\n").replace(",", "\n").splitlines():
        word = chunk.strip()
        if word:
            words.append(word.lower())
    return words


def hit_block_word(content: str) -> bool:
    text = (content or "").lower()
    return any(word in text for word in block_words())


def target_label(target_type: str) -> str:
    return TARGET_LABELS.get(target_type, target_type)


def resolve_target(target_type: str, target_id: int) -> dict:
    """解析被评论对象，返回标题与权限信息（不检查权限）。"""
    model = _TARGET_MODELS.get(target_type)
    if model is None:
        raise ApiError(422, "该内容类型暂未开放评论")
    row = db.session.get(model, target_id)
    if row is None:
        raise ApiError(404, "被评论的内容不存在")
    if target_type == "volume":
        title = row.name
    elif target_type == "game":
        title = row.name
    else:
        title = _target_title(row, target_type)
    return {
        "type": target_type,
        "id": row.id,
        "title": title,
        "access_type": getattr(row, "access_type", "public") or "public",
        "access_payload": getattr(row, "access_payload", None),
    }


def target_access(user, target: dict) -> dict:
    return evaluate_access(
        user,
        target["access_type"],
        target["access_payload"],
        target["type"],
        target["id"],
    )


def is_owner(user) -> bool:
    return user is not None and user.role == "owner"


def _owner() -> User | None:
    return User.query.filter_by(role="owner").first()


def owner_id() -> int | None:
    owner = _owner()
    return owner.id if owner else None


def _request_meta() -> tuple[str | None, str | None, str | None]:
    ip = (request.headers.get("X-Forwarded-For") or request.remote_addr or "").strip()
    ip = ip.split(",")[0].strip() or None
    ua = request.user_agent.string if request.user_agent else None
    region = resolve_region(ip) if ip else None
    return (ip[:64] if ip else None, region, ua[:255] if ua else None)


def _author(user, payload: dict) -> tuple[str, str, str | None]:
    """登录用户由服务端填充身份，游客必须填写昵称与邮箱。"""
    if user is not None:
        return user.nickname, user.email, user.homepage
    nickname = (payload.get("nickname") or "").strip()
    email = (payload.get("email") or "").strip().lower()
    website = (payload.get("website") or "").strip() or None
    if not nickname:
        raise ApiError(422, "请填写昵称")
    if not email or "@" not in email:
        raise ApiError(422, "请填写有效邮箱")
    return nickname[:64], email[:255], website[:255] if website else None


def _display_region(item) -> str | None:
    if not show_region():
        return None
    return item.region or None


def reply_payload(reply: Reply, parent_names: dict[int, str], owner_id: int | None) -> dict:
    return {
        "id": reply.id,
        "nickname": reply.nickname,
        "website": reply.website,
        "content": reply.content,
        "parent_reply_id": reply.parent_reply_id,
        "reply_to_nickname": parent_names.get(reply.parent_reply_id or 0),
        "is_owner": owner_id is not None and reply.user_id == owner_id,
        "region": _display_region(reply),
        "created_at": iso(reply.created_at),
    }


def comment_payload(
    comment: Comment, replies: list[Reply], owner_id: int | None
) -> dict:
    parent_names = {row.id: row.nickname for row in replies}
    return {
        "id": comment.id,
        "nickname": comment.nickname,
        "website": comment.website,
        "content": comment.content,
        "is_owner": owner_id is not None and comment.user_id == owner_id,
        "region": _display_region(comment),
        "created_at": iso(comment.created_at),
        "replies": [
            reply_payload(row, parent_names, owner_id) for row in replies
        ],
    }


def public_comments(target: dict) -> list[dict]:
    """前端可见评论：剔除垃圾评论与垃圾回复，按时间正序。"""
    owner = _owner()
    owner_id = owner.id if owner else None
    rows = (
        Comment.query.options(selectinload(Comment.replies))
        .filter_by(target_type=target["type"], target_id=target["id"])
        .filter(Comment.status != "spam")
        .order_by(Comment.created_at.asc(), Comment.id.asc())
        .all()
    )
    return [
        comment_payload(
            comment,
            [row for row in comment.replies if row.status != "spam"],
            owner_id,
        )
        for comment in rows
    ]


def _target_title_map(pairs: set[tuple[str, int]]) -> dict[tuple[str, int], str]:
    grouped: dict[str, list[int]] = {}
    for target_type, target_id in pairs:
        grouped.setdefault(target_type, []).append(target_id)

    titles: dict[tuple[str, int], str] = {}
    for target_type, ids in grouped.items():
        model = _TARGET_MODELS.get(target_type)
        if model is None:
            continue
        rows = model.query.filter(model.id.in_(ids)).all()
        for row in rows:
            titles[(target_type, row.id)] = _target_title(row, target_type)
    return titles


def admin_items(status: str = "all") -> list[dict]:
    """管理端评论/回复混合清单，按时间倒序。"""
    comment_stmt = Comment.query
    reply_stmt = Reply.query.options(joinedload(Reply.comment))
    if status in {"unread", "read", "spam"}:
        comment_stmt = comment_stmt.filter(Comment.status == status)
        reply_stmt = reply_stmt.filter(Reply.status == status)

    comments = comment_stmt.all()
    replies = reply_stmt.all()

    pairs: set[tuple[str, int]] = set()
    for comment in comments:
        pairs.add((comment.target_type, comment.target_id))
    for reply in replies:
        if reply.comment is not None:
            pairs.add((reply.comment.target_type, reply.comment.target_id))
    titles = _target_title_map(pairs)

    parent_ids = {reply.parent_reply_id for reply in replies if reply.parent_reply_id}
    parents: dict[int, Reply] = {}
    if parent_ids:
        parents = {
            row.id: row
            for row in Reply.query.filter(Reply.id.in_(parent_ids)).all()
        }

    rows: list[tuple[object, dict]] = []
    for comment in comments:
        rows.append(
            (
                comment.created_at,
                {
                    "id": comment.id,
                    "kind": "comment",
                    "nickname": comment.nickname,
                    "email": comment.email,
                    "website": comment.website,
                    "content": comment.content,
                    "status": comment.status,
                    "user_id": comment.user_id,
                    "target_type": comment.target_type,
                    "target_id": comment.target_id,
                    "target_title": titles.get(
                        (comment.target_type, comment.target_id)
                    ),
                    "comment_id": None,
                    "comment_nickname": None,
                    "parent_reply_id": None,
                    "reply_to_nickname": None,
                    "ip": comment.ip,
                    "region": comment.region,
                    "ua": comment.ua,
                    "created_at": iso(comment.created_at),
                },
            )
        )
    for reply in replies:
        parent = parents.get(reply.parent_reply_id or 0)
        comment = reply.comment
        target_type = comment.target_type if comment is not None else None
        target_id = comment.target_id if comment is not None else None
        rows.append(
            (
                reply.created_at,
                {
                    "id": reply.id,
                    "kind": "reply",
                    "nickname": reply.nickname,
                    "email": reply.email,
                    "website": reply.website,
                    "content": reply.content,
                    "status": reply.status,
                    "user_id": reply.user_id,
                    "target_type": target_type,
                    "target_id": target_id,
                    "target_title": titles.get((target_type, target_id))
                    if target_type
                    else None,
                    "comment_id": reply.comment_id,
                    "comment_nickname": comment.nickname if comment else None,
                    "parent_reply_id": reply.parent_reply_id,
                    "reply_to_nickname": parent.nickname if parent else None,
                    "ip": reply.ip,
                    "region": reply.region,
                    "ua": reply.ua,
                    "created_at": iso(reply.created_at),
                },
            )
        )

    rows.sort(key=lambda item: (item[0], item[1]["kind"] == "comment"), reverse=True)
    return [item for _created, item in rows]


def _target_title_or_fallback(target_type: str, target_id: int) -> str:
    try:
        return resolve_target(target_type, target_id)["title"]
    except ApiError:
        return f"{target_label(target_type)} #{target_id}"


def _notify_owner_comment(comment: Comment) -> None:
    owner = _owner()
    if owner is None or not owner.email:
        return
    title = _target_title_or_fallback(comment.target_type, comment.target_id)
    queue_email(
        owner.email,
        f"【守望者的麦田】新评论：{title}",
        (
            f"{comment.nickname}（{comment.email}）评论了"
            f"{target_label(comment.target_type)}「{title}」：\n\n"
            f"{comment.content}\n\n"
            "请到管理后台「评论」查看。"
        ),
    )


def _notify_reply_author(reply: Reply, to_addr: str, to_nickname: str) -> None:
    title = _target_title_or_fallback(reply.comment.target_type, reply.comment.target_id)
    queue_email(
        to_addr,
        f"【守望者的麦田】{reply.nickname} 回复了你",
        (
            f"{reply.nickname} 在{target_label(reply.comment.target_type)}"
            f"「{title}」下回复了你（{to_nickname}）：\n\n"
            f"{reply.content}\n\n"
            "请到页面查看。"
        ),
    )


def _notify_owner_reply(reply: Reply, replied_nickname: str) -> None:
    owner = _owner()
    if owner is None or not owner.email:
        return
    title = _target_title_or_fallback(reply.comment.target_type, reply.comment.target_id)
    queue_email(
        owner.email,
        f"【守望者的麦田】新回复：{title}",
        (
            f"{reply.nickname}（{reply.email}）在"
            f"{target_label(reply.comment.target_type)}「{title}」下回复了"
            f"{replied_nickname}：\n\n"
            f"{reply.content}\n\n"
            "请到管理后台「评论」查看。"
        ),
    )


def create_comment(user, target: dict, payload: dict) -> Comment:
    if not comment_enabled():
        raise ApiError(403, "评论已关闭")
    content = (payload.get("content") or "").strip()
    if not content:
        raise ApiError(422, "评论内容不能为空")

    nickname, email, website = _author(user, payload)
    if is_owner(user):
        status = "read"
    elif hit_block_word(content):
        status = "spam"
    else:
        status = "unread"

    ip, region, ua = _request_meta()
    comment = Comment(
        user_id=user.id if user is not None else None,
        nickname=nickname,
        email=email,
        website=website,
        content=content,
        status=status,
        target_type=target["type"],
        target_id=target["id"],
        ip=ip,
        region=region,
        ua=ua,
    )
    db.session.add(comment)
    db.session.commit()

    if status == "unread":
        _notify_owner_comment(comment)
    return comment


def create_reply(
    user, comment: Comment, parent_reply: Reply | None, payload: dict
) -> Reply:
    if not comment_enabled():
        raise ApiError(403, "评论已关闭")
    content = (payload.get("content") or "").strip()
    if not content:
        raise ApiError(422, "回复内容不能为空")

    owner_reply = is_owner(user)
    if not owner_reply and comment.status == "spam":
        raise ApiError(404, "评论不存在")
    if parent_reply is not None:
        if parent_reply.comment_id != comment.id:
            raise ApiError(422, "被回复的内容不属于该评论")
        if parent_reply.status == "spam":
            raise ApiError(404, "回复不存在")

    nickname, email, website = _author(user, payload)
    if owner_reply:
        status = "read"
    elif hit_block_word(content):
        status = "spam"
    else:
        status = "unread"

    ip, region, ua = _request_meta()
    reply = Reply(
        comment_id=comment.id,
        parent_reply_id=parent_reply.id if parent_reply is not None else None,
        user_id=user.id if user is not None else None,
        nickname=nickname,
        email=email,
        website=website,
        content=content,
        status=status,
        ip=ip,
        region=region,
        ua=ua,
    )
    db.session.add(reply)
    db.session.commit()

    if status == "unread":
        replied_email = parent_reply.email if parent_reply else comment.email
        replied_nickname = parent_reply.nickname if parent_reply else comment.nickname
        owner = _owner()
        notified: set[str] = set()
        if replied_email and replied_email != email:
            _notify_reply_author(reply, replied_email, replied_nickname)
            notified.add(replied_email)
        if owner is not None and owner.email and owner.email not in notified:
            _notify_owner_reply(reply, replied_nickname or "评论人")
    elif owner_reply:
        replied_email = parent_reply.email if parent_reply else comment.email
        replied_nickname = parent_reply.nickname if parent_reply else comment.nickname
        if replied_email and replied_email != email:
            _notify_reply_author(reply, replied_email, replied_nickname)
    return reply


def set_comment_status(comment: Comment, status: str) -> Comment:
    comment.status = status
    db.session.commit()
    return comment


def set_reply_status(reply: Reply, status: str) -> Reply:
    reply.status = status
    db.session.commit()
    return reply


def delete_comment(comment: Comment) -> None:
    db.session.delete(comment)
    db.session.commit()


def delete_reply(reply: Reply) -> None:
    """删除回复：子回复挂到被删回复的父级，避免出现悬空引用。"""
    for child in Reply.query.filter_by(parent_reply_id=reply.id).all():
        child.parent_reply_id = reply.parent_reply_id
    db.session.delete(reply)
    db.session.commit()
