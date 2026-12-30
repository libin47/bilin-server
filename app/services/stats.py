from __future__ import annotations

from app.extensions import db
from app.models.album import Album
from app.models.collection import Collection, Site
from app.models.comment import Comment, Reply
from app.models.content import Blog, Page
from app.models.friend import Friend
from app.models.game import Game
from app.models.home import HomeTheme
from app.models.image import Image
from app.models.shuoshuo import Shuoshuo
from app.models.trip import Footprint
from app.models.user import User
from app.services.gallery import unreferenced_image_query
from app.services.home import default_theme_id, home_mode
from app.services.visits import visitor_summary


def dashboard_summary() -> dict:
    pending_images = unreferenced_image_query().count()
    theme_id = default_theme_id()
    theme = db.session.get(HomeTheme, theme_id) if theme_id else None
    return {
        "counts": {
            "blogs": Blog.query.count(),
            "albums": Album.query.count(),
            "images": Image.query.count(),
            "games": Game.query.count(),
            "footprints": Footprint.query.count(),
            "pages": Page.query.count(),
            "comments": Comment.query.count(),
            "friends": Friend.query.count(),
            "users": User.query.filter(User.role == "guest").count(),
            "shuoshuo": Shuoshuo.query.count(),
            "collections": Collection.query.count(),
            "sites": Site.query.count(),
        },
        "pending": {
            "friends": Friend.query.filter(Friend.status == "applying").count(),
            "images": pending_images,
            "comments": Comment.query.filter(Comment.status == "unread").count()
            + Reply.query.filter(Reply.status == "unread").count(),
            "users": User.query.filter(
                User.role == "guest", User.status == "pending"
            ).count(),
        },
        "visits": visitor_summary(),
        "home": {
            "mode": home_mode(),
            "default_theme_id": theme_id,
            "theme_name": theme.name if theme is not None else None,
        },
    }
