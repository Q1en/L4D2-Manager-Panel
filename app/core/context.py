from contextvars import ContextVar
from typing import Any, Optional

from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send

current_request: ContextVar[Optional[Request]] = ContextVar("current_request", default=None)


class RequestContextMiddleware:
    """纯 ASGI 请求上下文中间件：零流缓冲开销，供审计日志透明读取当前请求与 Session 状态。"""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope, receive=receive)
        token = current_request.set(request)
        try:
            await self.app(scope, receive, send)
        finally:
            current_request.reset(token)


def get_current_request() -> Optional[Request]:
    return current_request.get()
