"""エラー応答(基本設計書 10.1: { "error": { "code", "message", "details" } })。"""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class ApiError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message
        self.details = details


def not_found() -> ApiError:
    # 存在しない・非公開・削除済み・自分のものではない、を区別しない(詳細設計書 9.9)
    return ApiError(404, "NOT_FOUND", "見つかりません")


def validation_error(field: str, reason: str) -> ApiError:
    return ApiError(
        422, "VALIDATION_ERROR", "入力が正しくありません", [{"field": field, "reason": reason}]
    )


def _body(code: str, message: str, details: list[dict[str, Any]] | None = None) -> dict:
    return {"error": {"code": code, "message": message, "details": details}}


_STATUS_CODES = {
    401: ("UNAUTHENTICATED", "ログインしてください"),
    403: ("FORBIDDEN", "権限がありません"),
    404: ("NOT_FOUND", "見つかりません"),
    405: ("NOT_FOUND", "見つかりません"),
}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(_body(exc.code, exc.message, exc.details), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        # 入力した値そのものは返さない(パスワードなどが含まれるため)
        details = [
            {"field": ".".join(str(p) for p in e["loc"] if p != "body"), "reason": e["type"]}
            for e in exc.errors()
        ]
        return JSONResponse(
            _body("VALIDATION_ERROR", "入力が正しくありません", details), status_code=422
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code, message = _STATUS_CODES.get(exc.status_code, ("INTERNAL_ERROR", "エラーです"))
        return JSONResponse(_body(code, message), status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def _internal(_: Request, __: Exception) -> JSONResponse:
        # 内部の情報(スタックトレース・SQL)は返さない
        return JSONResponse(
            _body("INTERNAL_ERROR", "サーバーでエラーが起きました"), status_code=500
        )
