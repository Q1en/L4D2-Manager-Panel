from typing import Any, Dict, Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class PageAuthRedirectException(Exception):
    """未登录访问受保护 HTML 页面时抛出的重定向异常。"""

    def __init__(self, redirect_url: str = "/login") -> None:
        self.redirect_url = redirect_url
        super().__init__(redirect_url)


class ApiAuthException(Exception):
    """未登录访问受保护 API 时抛出的 401 异常。"""

    def __init__(self, message: str = "未登录或登录已过期") -> None:
        self.message = message
        super().__init__(message)


class ApiError(Exception):
    """统一业务 API 错误异常，同时携带 error 与 message 字段兼容所有前端页面与单测。"""

    def __init__(
        self,
        message: str,
        status_code: int = 400,
        extra: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.message = message
        self.status_code = status_code
        self.extra = extra or {}
        super().__init__(message)


def _extract_validation_error_message(exc: RequestValidationError) -> str:
    errors = exc.errors()
    if not errors:
        return "请求参数校验失败"

    first = errors[0]
    err_type = str(first.get("type") or "")
    ctx = first.get("ctx") or {}

    # 优先提取自定义校验器抛出的原始中文错误文案
    if "error" in ctx and ctx["error"] is not None:
        raw_err = str(ctx["error"]).strip()
        if raw_err:
            return raw_err

    msg = str(first.get("msg") or "请求参数校验失败").strip()
    if msg.startswith("Value error, "):
        return msg[len("Value error, "):].strip()

    if err_type == "json_invalid":
        return "请求体必须为有效的 JSON 格式"
    if err_type in ("model_attributes_type", "dict_type", "model_type"):
        loc = first.get("loc") or ()
        if tuple(loc) == ("body",):
            return "请求体必须为 JSON 对象"

    loc = [str(part) for part in (first.get("loc") or ()) if str(part) != "body"]
    field_label = ".".join(loc)
    if err_type == "missing":
        return f"缺少必填参数: {field_label}" if field_label else "缺少必填请求参数"

    if field_label:
        return f"参数 '{field_label}' 校验失败: {msg}"
    return msg


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(PageAuthRedirectException)
    async def handle_page_auth_redirect(
        request: Request,
        exc: PageAuthRedirectException,
    ) -> RedirectResponse:
        return RedirectResponse(url=exc.redirect_url, status_code=302)

    @app.exception_handler(ApiAuthException)
    async def handle_api_auth_exception(
        request: Request,
        exc: ApiAuthException,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=401,
            content={
                "success": False,
                "error": exc.message,
                "message": exc.message,
            },
        )

    @app.exception_handler(ApiError)
    async def handle_api_error(
        request: Request,
        exc: ApiError,
    ) -> JSONResponse:
        payload: Dict[str, Any] = {
            "success": False,
            "error": exc.message,
            "message": exc.message,
        }
        payload.update(exc.extra)
        return JSONResponse(status_code=exc.status_code, content=payload)

    @app.exception_handler(RequestValidationError)
    async def handle_request_validation_error(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        msg = _extract_validation_error_message(exc)
        return JSONResponse(
            status_code=400,
            content={
                "success": False,
                "error": msg,
                "message": msg,
            },
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        detail = str(exc.detail) if exc.detail else f"HTTP {exc.status_code}"
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "success": False,
                "error": detail,
                "message": detail,
            },
        )
