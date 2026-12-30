from __future__ import annotations

from flask import current_app
from flask.views import MethodView
from flask_smorest import Blueprint

from app.schemas.common import envelope

blp = Blueprint("health", __name__, url_prefix="/api/v1", description="健康检查")


@blp.route("/health")
class Health(MethodView):
    @blp.response(200, envelope(name="OkResponse"))
    def get(self):
        return {
            "code": 0,
            "message": "ok",
            "data": {
                "status": "up",
                "version": current_app.config.get("APP_VERSION", "0.0.0-dev"),
            },
        }
