from typing import Optional

from fastapi import APIRouter, Depends, Query

from core.exceptions import ApiError
from core.logger import logger
from core.security import require_api_auth

router = APIRouter(dependencies=[Depends(require_api_auth)], tags=["logs"])


@router.get("/api/logs")
def api_get_logs(
    limit: int = Query(default=100),
    action: Optional[str] = Query(default=None),
):
    try:
        logs = logger.get_logs(limit=limit, action_filter=action)
        return {"success": True, "logs": logs, "total": len(logs)}
    except Exception as exc:
        error_message = f"获取日志失败: {str(exc)}"
        logger.log_api_call("/api/logs", "GET", {}, "failed", error_message)
        raise ApiError(error_message, status_code=500)


@router.post("/api/logs/clear")
def api_clear_logs():
    try:
        logger.clear_logs()
        return {"success": True, "message": "日志已清空"}
    except Exception as exc:
        error_message = f"清空日志失败: {str(exc)}"
        raise ApiError(error_message, status_code=500)
