import os

from fastapi import Request

from core.exceptions import ApiAuthException, PageAuthRedirectException


def is_authenticated(request: Request) -> bool:
    """检查当前会话是否已登录；当 CONSOLE_AUTH_DISABLED=1 时允许测试环境免登录访问。"""
    if os.getenv("CONSOLE_AUTH_DISABLED", "0") == "1":
        return True
    session_obj = request.scope.get("session")
    if isinstance(session_obj, dict):
        return bool(session_obj.get("logged_in"))
    return False


def require_api_auth(request: Request) -> None:
    """API 路由统一鉴权依赖：未登录时返回 401 JSON。"""
    if not is_authenticated(request):
        raise ApiAuthException("未登录或登录已过期")


def require_page_auth(request: Request) -> None:
    """页面路由统一鉴权依赖：未登录时 302 跳转至 /login。"""
    if not is_authenticated(request):
        raise PageAuthRedirectException("/login")
