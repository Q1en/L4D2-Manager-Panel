from contextlib import asynccontextmanager
import os
import sys

APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from core import config
from core.context import RequestContextMiddleware
from core.exceptions import register_exception_handlers
from routers import auth, console, files, logs, maps, pages, settings, system
from services.pty_manager import pty_manager


@asynccontextmanager
async def lifespan(app: FastAPI):
    os.makedirs(config.LOGS_DIR, exist_ok=True)
    yield
    await run_in_threadpool(pty_manager.shutdown_all, 3.0)
    # 若地图下载后台任务队列已加载则一并平滑关闭
    routers_maps = sys.modules.get("routers.maps")
    if routers_maps is not None and hasattr(routers_maps, "task_manager"):
        await run_in_threadpool(routers_maps.task_manager.shutdown, 3.0)


def create_app() -> FastAPI:
    application = FastAPI(
        title="L4D2 Manager Panel",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )

    register_exception_handlers(application)

    # 注意中间件包裹顺序：后添加的 SessionMiddleware 在最外层先执行，
    # 确保 RequestContextMiddleware 捕获的 request.scope["session"] 已就绪。
    application.add_middleware(RequestContextMiddleware)
    application.add_middleware(
        SessionMiddleware,
        secret_key=config.SECRET_KEY,
        session_cookie=config.SESSION_COOKIE_NAME,
        same_site="lax",
    )

    application.mount(
        "/static",
        StaticFiles(directory=config.STATIC_DIR),
        name="static",
    )

    application.include_router(auth.router)
    application.include_router(pages.router)
    application.include_router(settings.router)
    application.include_router(logs.router)
    application.include_router(system.router)
    application.include_router(files.router)
    application.include_router(maps.router)
    application.include_router(console.router)

    return application


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8080")),
        reload=False,
    )
