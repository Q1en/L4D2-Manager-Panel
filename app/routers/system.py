import asyncio
import json
import os
from typing import Dict

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from core import config
from core.exceptions import ApiError
from core.logger import logger
from core.security import require_api_auth
from schemas.files import SystemActionRequest
from services import console_state, settings_service
from services.pty_manager import pty_manager
from services.script_runner import (
    create_script_stream_process,
    iter_process_lines,
    run_script,
)

router = APIRouter(dependencies=[Depends(require_api_auth)], tags=["system"])


def _effective_server_root() -> str:
    return console_state.SERVER_ROOT or os.getenv("SERVER_ROOT", config.SERVER_ROOT)


def _script_env() -> Dict[str, str]:
    return {
        "SERVER_ROOT": _effective_server_root(),
        "STEAMCMD_DIR": os.getenv("STEAMCMD_DIR", config.STEAMCMD_DIR),
    }


@router.get("/api/status")
def api_get_status():
    result = run_script(["get_status"], extra_env=_script_env(), log_execution=False)
    if not result["success"]:
        msg = str(result["message"])
        logger.log_api_call("/api/status", "GET", {}, "failed", msg)
        raise ApiError(msg, status_code=500)
    try:
        return json.loads(str(result["output"]))
    except json.JSONDecodeError:
        logger.log_api_call("/api/status", "GET", {}, "failed", "无法解析脚本状态输出")
        raise ApiError("无法解析脚本状态输出", status_code=500)


@router.get("/api/instances")
def api_get_instances():
    try:
        return console_state.get_legacy_instances_dict()
    except Exception as exc:
        logger.log_api_call("/api/instances", "GET", {}, "failed", str(exc))
        raise ApiError(f"获取实例列表失败: {exc}", status_code=500)


@router.get("/api/plugins")
def api_get_plugins():
    result = run_script(["get_plugins"], extra_env=_script_env(), log_execution=False)
    if not result["success"]:
        msg = str(result["message"])
        logger.log_api_call("/api/plugins", "GET", {}, "failed", msg)
        raise ApiError(msg, status_code=500)
    try:
        return json.loads(str(result["output"]))
    except json.JSONDecodeError:
        logger.log_api_call("/api/plugins", "GET", {}, "failed", "无法解析插件列表")
        raise ApiError("无法解析插件列表", status_code=500)


@router.post("/api/action")
async def api_action(request: Request, body: SystemActionRequest):
    action = (body.action or "").strip() if isinstance(body.action, str) else ""
    payload = body.payload
    api_params = {"action": body.action, "payload": payload}

    if not action:
        await run_in_threadpool(
            logger.log_api_call,
            "/api/action",
            "POST",
            api_params,
            "failed",
            "缺少 'action' 参数",
        )
        raise ApiError("缺少 'action' 参数", status_code=400)

    # 长时间运行的部署任务：异步子进程逐行推送 SSE
    if action == "deploy_server":
        deploy_env = await run_in_threadpool(settings_service.build_deploy_env)
        stream_env = {**_script_env(), **deploy_env}
        deploy_log_params = {
            "action": action,
            "deploy_mode": deploy_env.get("DEPLOY_MODE", "hybrid_4step"),
            "sources_count": len(
                [u for u in deploy_env.get("STEAMCMD_SOURCES", "").splitlines() if u.strip()]
            ),
            "steam_account_configured": bool(
                (deploy_env.get("STEAM_USER") or os.getenv("STEAM_USER", "")).strip()
                and (deploy_env.get("STEAM_PASSWORD") or os.getenv("STEAM_PASSWORD", "")).strip()
            ),
        }
        await run_in_threadpool(
            logger.log_api_call,
            "/api/action",
            "POST",
            deploy_log_params,
            "started",
            "开始部署服务器",
        )

        async def generate_log():
            proc = await create_script_stream_process(
                [action],
                extra_env=stream_env,
                script_path=config.SCRIPT_PATH,
            )
            rc = None
            try:
                async for raw_line in iter_process_lines(proc):
                    if await request.is_disconnected():
                        break
                    clean_line = raw_line.rstrip("\r\n")
                    yield f"data: {clean_line}\n\n"
                if proc.returncode is None and not await request.is_disconnected():
                    rc = await proc.wait()
            finally:
                if proc.returncode is None:
                    try:
                        proc.terminate()
                    except ProcessLookupError:
                        pass
                    try:
                        await asyncio.wait_for(proc.wait(), timeout=2.0)
                    except asyncio.TimeoutError:
                        try:
                            proc.kill()
                        except ProcessLookupError:
                            pass
                        await proc.wait()
                final_rc = rc if rc is not None else proc.returncode
                status = "completed" if final_rc == 0 else "failed"
                await run_in_threadpool(
                    logger.log_api_call,
                    "/api/action",
                    "POST",
                    deploy_log_params,
                    status,
                    f"部署完成，退出码: {final_rc}",
                )

        return StreamingResponse(
            generate_log(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache, no-transform",
                "X-Accel-Buffering": "no",
            },
        )

    # 实例生命周期与控制台命令：交由原生 PTY 管理器在工作线程池中执行
    if action in {"start_instance", "stop_instance", "restart_instance", "terminate_instance", "send_command"}:
        def _exec_pty_action():
            server_root = _effective_server_root()
            if action == "send_command":
                if isinstance(payload, dict):
                    inst_key = str(payload.get("instance") or payload.get("key") or "").strip()
                    cmd = str(payload.get("command") or "").strip()
                elif isinstance(payload, (list, tuple)) and len(payload) >= 2:
                    inst_key = str(payload[0] or "").strip()
                    cmd = str(payload[1] or "").strip()
                else:
                    inst_key = str(payload or "").strip()
                    cmd = str(body.command or "").strip()

                if not inst_key or not cmd:
                    raise ApiError("缺少实例标识或控制台指令", status_code=400)
                return pty_manager.send_command(inst_key, cmd)

            inst_key = str(payload or "").strip()
            if not inst_key:
                raise ApiError("缺少实例标识", status_code=400)

            if action == "start_instance":
                launch_cfg = console_state.get_instance_launch_config(inst_key)
                if launch_cfg is None:
                    raise ApiError(f"实例 '{inst_key}' 不存在", status_code=404)
                res = pty_manager.start(inst_key, launch_cfg, server_root=server_root)
                if res.get("success"):
                    console_state.record_instance_started(inst_key)
                return res
            if action == "stop_instance":
                return pty_manager.stop(inst_key)
            if action == "restart_instance":
                launch_cfg = console_state.get_instance_launch_config(inst_key)
                if launch_cfg is None:
                    raise ApiError(f"实例 '{inst_key}' 不存在", status_code=404)
                res = pty_manager.restart(inst_key, launch_cfg, server_root=server_root)
                if res.get("success"):
                    console_state.record_instance_started(inst_key)
                return res
            return pty_manager.terminate(inst_key)

        result = await run_in_threadpool(_exec_pty_action)
        if result.get("success"):
            await run_in_threadpool(logger.log_api_call, "/api/action", "POST", api_params, "success")
            return {"success": True, "message": result.get("output") or result.get("message", "操作成功")}

        err_msg = str(result.get("message", "操作失败"))
        await run_in_threadpool(logger.log_api_call, "/api/action", "POST", api_params, "failed", err_msg)
        raise ApiError(err_msg, status_code=400)

    # 插件、SourceMod 等快速完成的脚本任务
    command_args = [action]
    if payload:
        command_args.append(str(payload))

    result = await run_in_threadpool(
        run_script,
        command_args,
        extra_env=_script_env(),
        script_path=config.SCRIPT_PATH,
    )
    if result["success"]:
        await run_in_threadpool(logger.log_api_call, "/api/action", "POST", api_params, "success")
        return {"success": True, "message": result.get("output", "操作成功")}

    err_msg = str(result.get("message", "操作失败"))
    await run_in_threadpool(logger.log_api_call, "/api/action", "POST", api_params, "failed", err_msg)
    raise ApiError(err_msg, status_code=400)
