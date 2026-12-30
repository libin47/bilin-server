from __future__ import annotations

from flask import jsonify


class ApiError(Exception):
    """统一业务异常，由全局处理器转换为 {code, message, data} 响应。"""

    def __init__(self, status: int, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.code = status if code is None else code


def register_error_handlers(app) -> None:
    @app.errorhandler(ApiError)
    def _handle_api_error(error: ApiError):
        return (
            jsonify(
                {"code": error.code, "message": error.message, "data": None}
            ),
            error.status,
        )

    @app.errorhandler(404)
    def _handle_not_found(_error):
        return jsonify({"code": 404, "message": "资源不存在", "data": None}), 404

    @app.errorhandler(405)
    def _handle_method_not_allowed(_error):
        return (
            jsonify({"code": 405, "message": "请求方法不允许", "data": None}),
            405,
        )

    @app.errorhandler(413)
    def _handle_too_large(_error):
        return jsonify({"code": 413, "message": "请求体过大", "data": None}), 413
