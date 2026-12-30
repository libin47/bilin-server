from __future__ import annotations

from flask.views import MethodView
from flask_smorest import Blueprint

from app.extensions import db
from app.models.game import Game
from app.schemas.common import envelope
from app.schemas.game import (
    AdminGameListQuerySchema,
    AdminGameListSchema,
    AdminGameSchema,
    GameCoverCandidateQuerySchema,
    GameCoverCandidatesSchema,
    GameCoverFetchSchema,
    GameCoverResultSchema,
    GameCoverSelectSchema,
    GameUpdateSchema,
    GameWriteSchema,
)
from app.services.game import (
    create_game,
    delete_game,
    game_brief_payloads,
    game_detail_payload,
    query_games,
    update_game,
)
from app.services.game_covers import (
    apply_selected_assets,
    fetch_cover_candidates,
    fill_missing_art,
    queue_fetch_covers,
)
from app.utils.auth import require_owner
from app.utils.errors import ApiError

blp = Blueprint(
    "admin_games",
    __name__,
    url_prefix="/api/v1/admin/games",
    description="管理端游戏",
)


@blp.route("")
class AdminGameList(MethodView):
    @blp.arguments(AdminGameListQuerySchema, location="query")
    @blp.response(200, envelope(AdminGameListSchema))
    def get(self, query):
        """游戏清单：游戏中优先，其余按封存 / 启程时间倒序，支持标签与状态筛选。"""
        require_owner()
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

    @blp.arguments(GameWriteSchema)
    @blp.response(201, envelope(AdminGameSchema))
    def post(self, payload):
        """新增游戏：缺封面/横幅时自动抓取并归档。"""
        require_owner()
        game = create_game(payload)
        if not (game.cover_hash and game.banner_hash):
            queue_fetch_covers(game)
            db.session.refresh(game)
        return {"code": 0, "message": "ok", "data": game_detail_payload(game)}

@blp.route("/<int:game_id>")
class AdminGameItem(MethodView):
    @blp.response(200, envelope(AdminGameSchema))
    def get(self, game_id):
        require_owner()
        game = db.session.get(Game, game_id)
        if game is None:
            raise ApiError(404, "游戏不存在")
        return {"code": 0, "message": "ok", "data": game_detail_payload(game)}

    @blp.arguments(GameUpdateSchema)
    @blp.response(200, envelope(AdminGameSchema))
    def patch(self, payload, game_id):
        """编辑游戏：改卷时只调整卷内引用，不移动图片文件。"""
        require_owner()
        game = db.session.get(Game, game_id)
        if game is None:
            raise ApiError(404, "游戏不存在")
        game = update_game(game, payload)
        if not (game.cover_hash and game.banner_hash):
            queue_fetch_covers(game)
            db.session.refresh(game)
        return {"code": 0, "message": "ok", "data": game_detail_payload(game)}

    @blp.response(200, envelope(name="OkResponse"))
    def delete(self, game_id):
        """删除游戏：不删除相册中的图片。"""
        require_owner()
        game = db.session.get(Game, game_id)
        if game is None:
            raise ApiError(404, "游戏不存在")
        delete_game(game)
        return {"code": 0, "message": "ok", "data": {"ok": True}}


@blp.route("/<int:game_id>/fetch-cover")
class AdminGameCover(MethodView):
    @blp.arguments(GameCoverFetchSchema)
    @blp.response(200, envelope(GameCoverResultSchema))
    def post(self, payload, game_id):
        """手动抓取封面/横幅（默认只补缺失，force=true 时重新抓取）。"""
        require_owner()
        game = db.session.get(Game, game_id)
        if game is None:
            raise ApiError(404, "游戏不存在")
        from app.services.jobs import run_tracked_job

        force = bool(payload.get("force"))
        _, result = run_tracked_job(
            "games.fetch_cover",
            lambda: fill_missing_art(game, force=force),
            params={"trigger": "manual", "game_id": game_id, "force": force},
        )
        return {"code": 0, "message": "ok", "data": result}


@blp.route("/<int:game_id>/cover-candidates")
class AdminGameCoverCandidates(MethodView):
    @blp.arguments(GameCoverCandidateQuerySchema)
    @blp.response(200, envelope(GameCoverCandidatesSchema))
    def post(self, payload, game_id):
        """抓取 Steam 商店与 SteamGridDB 的封面/横幅候选列表（不落库）。"""
        require_owner()
        game = db.session.get(Game, game_id)
        if game is None:
            raise ApiError(404, "游戏不存在")
        query = (payload.get("query") or game.art_query or game.name or "").strip()
        return {
            "code": 0,
            "message": "ok",
            "data": fetch_cover_candidates(query),
        }


@blp.route("/<int:game_id>/cover-select")
class AdminGameCoverSelect(MethodView):
    @blp.arguments(GameCoverSelectSchema)
    @blp.response(200, envelope(GameCoverResultSchema))
    def post(self, payload, game_id):
        """下载并保存用户从候选中选中的封面/横幅，未选中的不落库。"""
        require_owner()
        game = db.session.get(Game, game_id)
        if game is None:
            raise ApiError(404, "游戏不存在")
        result = apply_selected_assets(
            game,
            cover_url=payload.get("cover_url"),
            banner_url=payload.get("banner_url"),
        )
        return {"code": 0, "message": "ok", "data": result}
