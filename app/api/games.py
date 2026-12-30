from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint

from app.extensions import db
from app.models.game import Game
from app.schemas.common import envelope
from app.schemas.game import (
    GameDetailSchema,
    GameListQuerySchema,
    GameListSchema,
    GameTagListSchema,
)
from app.services.game import (
    game_brief_payloads,
    game_detail_payload,
    query_games,
    tag_counts,
)
from app.utils.errors import ApiError

blp = Blueprint("games", __name__, url_prefix="/api/v1/games", description="游戏展")


@blp.route("")
class GameList(MethodView):
    @blp.arguments(GameListQuerySchema, location="query")
    @blp.response(200, envelope(GameListSchema))
    def get(self, query):
        """游戏总览：游戏中优先，其余按封存 / 启程时间倒序，支持标签与状态筛选。"""
        page_rows, total = query_games(
            tag=query["tag"],
            completed=query["completed"],
            status=query.get("status"),
            exclude_special=bool(query.get("exclude_special")),
            page=query["page"],
            page_size=query["page_size"],
        )
        return {
            "code": 0,
            "message": "ok",
            "data": {
                "items": game_brief_payloads(page_rows),
                "page": query["page"],
                "page_size": query["page_size"],
                "total": total,
            },
        }


@blp.route("/tags")
class GameTags(MethodView):
    @blp.response(200, envelope(GameTagListSchema))
    def get(self):
        """全部游戏标签及数量，用于前端筛选。"""
        return {"code": 0, "message": "ok", "data": {"items": tag_counts()}}


@blp.route("/<int:game_id>")
class GameDetail(MethodView):
    @blp.response(200, envelope(GameDetailSchema))
    def get(self, game_id):
        """游戏详情：含评价正文、分项评分与上/下一条。"""
        game = db.session.get(Game, game_id)
        if game is None:
            raise ApiError(404, "游戏不存在")
        return {"code": 0, "message": "ok", "data": game_detail_payload(game)}
