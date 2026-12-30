from __future__ import annotations

from app.extensions import db
from app.models.account import EmailQueue
from app.services.settings import set_setting
from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD


def admin_login(client):
    response = client.post(
        "/api/v1/admin/auth/login",
        json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
    )
    assert response.status_code == 200


def create_blog(client, title="评论测试", access_type="public", **extra) -> dict:
    category = client.post(
        "/api/v1/admin/blog-categories", json={"name": f"分类-{title}"}
    )
    assert category.status_code == 201
    payload = {
        "title": title,
        "category_id": category.get_json()["data"]["id"],
        "content_md": "正文",
        "access_type": access_type,
    }
    payload.update(extra)
    blog = client.post("/api/v1/admin/blogs", json=payload)
    assert blog.status_code == 201
    return blog.get_json()["data"]


def create_page(client, title="关于", path="about-test") -> dict:
    page = client.post(
        "/api/v1/admin/pages",
        json={"title": title, "path": path, "content_md": "页面正文", "sort": 0},
    )
    assert page.status_code == 201
    return page.get_json()["data"]


def post_comment(client, target_id, content, target_type="blog", **extra):
    payload = {"target_type": target_type, "target_id": target_id, "content": content}
    payload.update(extra)
    return client.post("/api/v1/comments", json=payload)


def post_reply(client, comment_id, content, **extra):
    payload = {"content": content}
    payload.update(extra)
    return client.post(f"/api/v1/comments/{comment_id}/replies", json=payload)


def add_block_words(app, words: str):
    with app.app_context():
        set_setting("comment.block_words", words)
        db.session.commit()


def email_rows(app) -> list[EmailQueue]:
    with app.app_context():
        return EmailQueue.query.order_by(EmailQueue.id.asc()).all()


def test_guest_comment_lifecycle(client):
    admin_login(client)
    blog = create_blog(client)
    client.post("/api/v1/admin/auth/logout")
    client.post("/api/v1/auth/logout")

    created = post_comment(
        client,
        blog["id"],
        "第一次来，写得真好。",
        nickname="路人甲",
        email="reader@test.local",
        website="https://reader.test",
    )
    assert created.status_code == 201
    assert created.get_json()["data"]["nickname"] == "路人甲"

    listing = client.get(
        f"/api/v1/comments?target_type=blog&target_id={blog['id']}"
    ).get_json()["data"]
    assert listing["enabled"] is True
    assert len(listing["items"]) == 1
    assert listing["items"][0]["replies"] == []

    admin_login(client)
    unread = client.get("/api/v1/admin/comments?status=unread").get_json()["data"]
    assert unread["total"] == 1
    row = unread["items"][0]
    assert row["kind"] == "comment"
    assert row["nickname"] == "路人甲"
    assert row["email"] == "reader@test.local"
    assert row["target_type"] == "blog"
    assert row["target_title"] == "评论测试"

    marked = client.patch(
        f"/api/v1/admin/comments/{row['id']}", json={"status": "read"}
    )
    assert marked.status_code == 200
    assert client.get("/api/v1/admin/comments?status=unread").get_json()["data"][
        "total"
    ] == 0
    assert client.get("/api/v1/admin/comments?status=read").get_json()["data"][
        "total"
    ] == 1

    reply = client.post(
        f"/api/v1/admin/comments/{row['id']}/replies", json={"content": "谢谢喜欢。"}
    )
    assert reply.status_code == 201
    assert reply.get_json()["data"]["is_owner"] is True

    owner_comment = post_comment(client, blog["id"], "主人也来说一句。")
    assert owner_comment.status_code == 201
    assert owner_comment.get_json()["data"]["is_owner"] is True

    public = client.get(
        f"/api/v1/comments?target_type=blog&target_id={blog['id']}"
    ).get_json()["data"]
    assert len(public["items"]) == 2
    assert public["items"][0]["replies"][0]["nickname"] == "Owner"
    assert public["items"][1]["is_owner"] is True

    assert client.get("/api/v1/admin/comments?status=read").get_json()["data"][
        "total"
    ] == 3


def test_blocked_word_becomes_spam(app, client):
    admin_login(client)
    blog = create_blog(client)
    client.post("/api/v1/admin/auth/logout")
    client.post("/api/v1/auth/logout")
    add_block_words(app, "广告\nspam")

    spam = post_comment(
        client,
        blog["id"],
        "这是广告，快来买。",
        nickname="小广告",
        email="spam@test.local",
    )
    assert spam.status_code == 201

    public = client.get(
        f"/api/v1/comments?target_type=blog&target_id={blog['id']}"
    ).get_json()["data"]
    assert public["items"] == []

    admin_login(client)
    assert client.get("/api/v1/admin/comments?status=unread").get_json()["data"][
        "total"
    ] == 0
    spam_list = client.get("/api/v1/admin/comments?status=spam").get_json()["data"]
    assert spam_list["total"] == 1
    assert spam_list["items"][0]["status"] == "spam"

    rows = email_rows(app)
    assert rows == []

    client.post("/api/v1/admin/auth/logout")
    client.post("/api/v1/auth/logout")
    normal = post_comment(
        client,
        blog["id"],
        "普通的留言。",
        nickname="普通读者",
        email="normal@test.local",
    )
    assert normal.status_code == 201
    rows = email_rows(app)
    assert len(rows) == 1
    assert rows[0].to_addr == OWNER_EMAIL


def test_reply_notifications_and_nesting(app, client, guest):
    email, password = guest
    client.post("/api/v1/auth/logout")
    admin_login(client)
    blog = create_blog(client)

    owner_comment = post_comment(client, blog["id"], "欢迎留言。")
    assert owner_comment.status_code == 201
    comment_id = owner_comment.get_json()["data"]["id"]
    baseline = len(email_rows(app))

    client.post("/api/v1/admin/auth/logout")

    login = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert login.status_code == 200

    reply = post_reply(client, comment_id, "请问最近还会更新吗？")
    assert reply.status_code == 201
    reply_id = reply.get_json()["data"]["id"]

    rows = email_rows(app)
    assert len(rows) == baseline + 1
    assert rows[-1].to_addr == OWNER_EMAIL
    assert "回复" in rows[-1].subject
    assert baseline == 1

    admin_login(client)
    nested = client.post(
        f"/api/v1/admin/comments/{comment_id}/replies",
        json={"content": "会的，最近在整理照片。", "parent_reply_id": reply_id},
    )
    assert nested.status_code == 201

    public = client.get(
        f"/api/v1/comments?target_type=blog&target_id={blog['id']}"
    ).get_json()["data"]
    replies = public["items"][0]["replies"]
    assert len(replies) == 2
    assert replies[1]["parent_reply_id"] == reply_id
    assert replies[1]["reply_to_nickname"] == "游客"
    assert replies[1]["is_owner"] is True

    targets = [row.to_addr for row in email_rows(app)]
    assert targets[-1] == email


def test_comment_permission_follows_target(client, guest):
    admin_login(client)
    blog = create_blog(client, "登录可见", access_type="login")
    client.post("/api/v1/admin/auth/logout")
    client.post("/api/v1/auth/logout")

    listing = client.get(
        f"/api/v1/comments?target_type=blog&target_id={blog['id']}"
    ).get_json()["data"]
    assert listing["items"] == []
    assert post_comment(
        client, blog["id"], "匿名留言", nickname="游人", email="anon@test.local"
    ).status_code == 403

    email, password = guest
    login = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert login.status_code == 200
    assert post_comment(client, blog["id"], "登录后留言").status_code == 201

    listing = client.get(
        f"/api/v1/comments?target_type=blog&target_id={blog['id']}"
    ).get_json()["data"]
    assert len(listing["items"]) == 1
    assert listing["items"][0]["nickname"] == "游客"


def test_comment_switch_and_target_validation(app, client):
    admin_login(client)
    blog = create_blog(client)
    page = create_page(client)
    client.post("/api/v1/admin/auth/logout")
    client.post("/api/v1/auth/logout")

    assert post_comment(client, 999999, "找不到对象").status_code == 404
    assert (
        client.post(
            "/api/v1/comments",
            json={"target_type": "footprint", "target_id": 1, "content": "足迹"},
        ).status_code
        == 404
    )
    assert post_comment(
        client, page["id"], "页面留言", target_type="page", nickname="读者", email="p@test.local"
    ).status_code == 201
    page_list = client.get(
        f"/api/v1/comments?target_type=page&target_id={page['id']}"
    ).get_json()["data"]
    assert len(page_list["items"]) == 1

    with app.app_context():
        set_setting("comment.enabled", False)
        db.session.commit()
    assert post_comment(
        client, blog["id"], "关闭后留言", nickname="读者", email="p@test.local"
    ).status_code == 403
    assert (
        client.get(
            f"/api/v1/comments?target_type=blog&target_id={blog['id']}"
        ).get_json()["data"]["enabled"]
        is False
    )


def test_admin_status_and_delete(client):
    admin_login(client)
    blog = create_blog(client)
    client.post("/api/v1/admin/auth/logout")
    client.post("/api/v1/auth/logout")

    comment = post_comment(
        client, blog["id"], "待审核留言", nickname="读者", email="r@test.local"
    ).get_json()["data"]
    comment_id = comment["id"]

    admin_login(client)
    assert client.patch(
        f"/api/v1/admin/comments/{comment_id}", json={"status": "spam"}
    ).status_code == 200
    assert client.get("/api/v1/admin/comments?status=spam").get_json()["data"][
        "total"
    ] == 1
    assert client.patch(
        f"/api/v1/admin/comments/{comment_id}", json={"status": "unread"}
    ).status_code == 200
    assert client.patch(
        f"/api/v1/admin/comments/{comment_id}", json={"status": "unknown"}
    ).status_code == 422

    reply = client.post(
        f"/api/v1/admin/comments/{comment_id}/replies", json={"content": "主人回复"}
    ).get_json()["data"]
    child = client.post(
        f"/api/v1/admin/comments/{comment_id}/replies",
        json={"content": "再回复", "parent_reply_id": reply["id"]},
    ).get_json()["data"]

    assert client.delete(f"/api/v1/admin/replies/{reply['id']}").status_code == 200
    detail = client.get("/api/v1/admin/comments?status=all").get_json()["data"]
    child_row = [row for row in detail["items"] if row["id"] == child["id"]][0]
    assert child_row["parent_reply_id"] is None

    assert client.delete(f"/api/v1/admin/comments/{comment_id}").status_code == 200
    assert client.get("/api/v1/admin/comments?status=all").get_json()["data"][
        "total"
    ] == 0
