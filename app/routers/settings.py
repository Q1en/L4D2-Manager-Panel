from typing import Optional

from fastapi import APIRouter, Body, Depends, Request

from core.exceptions import ApiError
from core.logger import logger
from core.security import require_api_auth
from schemas.settings import DeploySettingsResetRequest, DeploySettingsUpdateRequest
from services import settings_service

router = APIRouter(dependencies=[Depends(require_api_auth)], tags=["settings"])


@router.get("/api/settings/deploy")
def api_get_deploy_settings():
    settings = settings_service.get_deploy_settings()
    return settings_service.build_deploy_response(settings)


@router.put("/api/settings/deploy")
@router.post("/api/settings/deploy")
def api_update_deploy_settings(request: Request, payload: DeploySettingsUpdateRequest):
    current, err, status_code = settings_service.update_deploy_settings(payload.to_update_dict())
    if err:
        if status_code >= 500:
            logger.log_api_call("/api/settings/deploy", request.method, {}, "failed", err)
        raise ApiError(err, status_code=status_code)

    logger.log_api_call(
        "/api/settings/deploy",
        request.method,
        {
            "deploy_mode": current["deploy_mode"],
            "enabled_sources": [s["id"] for s in current["steamcmd_sources"] if s.get("enabled")],
            "steam_account_configured": bool(
                current.get("steam_account", {}).get("username")
                and current.get("steam_account", {}).get("password")
            ),
        },
        "success",
    )
    return settings_service.build_deploy_response(current)


@router.post("/api/settings/deploy/reset")
def api_reset_deploy_settings(
    payload: Optional[DeploySettingsResetRequest] = Body(default=None),
):
    raw_scope = payload.scope if payload is not None else "all"
    current, scope, err, status_code = settings_service.reset_deploy_settings(raw_scope or "all")
    if err:
        logger.log_api_call("/api/settings/deploy/reset", "POST", {"scope": scope}, "failed", err)
        raise ApiError(err, status_code=status_code)

    logger.log_api_call("/api/settings/deploy/reset", "POST", {"scope": scope}, "success")
    return settings_service.build_deploy_response(current)
