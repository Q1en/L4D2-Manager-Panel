import asyncio
from datetime import datetime
import json
import os
from typing import Optional

from fastapi import APIRouter, Body, Depends, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, StreamingResponse

from core.exceptions import ApiError
from core.logger import logger
from core.security import require_api_auth
from schemas.console import (
    ConsoleAddAdminRequest,
    ConsoleBanPlayerRequest,
    ConsoleCommandRequest,
    ConsoleConfigSaveRequest,
    ConsoleCreateInstanceRequest,
    ConsoleKickPlayerRequest,
    ConsoleOffsetRequest,
    ConsolePowerRequest,
    ConsoleRemoveAdminRequest,
    ConsoleSwitchMapRequest,
    ConsoleTaskOpRequest,
    ConsoleUnbanPlayerRequest,
    ConsoleUpdateSettingsRequest,
)
from services import console_state as cs
from services.a2s_query import parse_status_output
from services.l4d2_maps import (
    build_legacy_flat_maps,
    clear_map_caches,
    get_campaigns_for_gamemode,
    lookup_map_info,
)
from services.pty_manager import parse_extra_params, pty_manager
from services.server_config import (
    ADMIN_FLAGS_RE,
    ADMINS_SIMPLE_REL_PATH,
    annotate_players_with_admins,
    discover_config_files,
    is_map_vote_plugin_installed,
    is_sourcemod_installed,
    read_admins_simple,
    read_banned_users,
    remove_admin_simple,
    remove_banned_user,
    resolve_server_file,
    sanitize_console_text,
    upsert_admin_simple,
    upsert_banned_user,
    validate_steam_id,
)

router = APIRouter(dependencies=[Depends(require_api_auth)], tags=["console"])


def _format_sse_message(payload: dict, event_id: Optional[int] = None) -> str:
    data_str = json.dumps(payload, ensure_ascii=False)
    if event_id is not None:
        return f"id: {event_id}\ndata: {data_str}\n\n"
    return f"data: {data_str}\n\n"


# ==================== 静态路径 API（必须置于动态 {instance_key} 之前） ====================


@router.get("/api/console/instances")
def api_list_console_instances():
    with cs.STATE_LOCK:
        state = cs.load_state()
        cs.sync_with_real_server(state, query_live=True)
        cs.save_state(state)
        items = [cs.serialize_instance(inst) for inst in state["instances"].values()]
        suggested_port = cs.suggest_next_port(state)
    default_gm = items[0].get("gamemode", "coop") if items else "coop"
    catalog = get_campaigns_for_gamemode(cs.SERVER_ROOT, gamemode=default_gm, app_base_dir=cs.BASE_DIR)
    return {
        "success": True,
        "instances": items,
        "suggested_port": suggested_port,
        "maps": build_legacy_flat_maps(catalog["campaigns"]),
        "campaigns": catalog["campaigns"],
        "map_counts": catalog["counts"],
        "mode_presets": cs.INSTANCE_MODE_PRESETS,
    }


@router.post("/api/console/instances")
def api_create_console_instance(payload: ConsoleCreateInstanceRequest):
    body_dict = payload.model_dump(exclude_unset=True)
    logger.log_api_call("/api/console/instances", "POST", body_dict)

    raw_name = cs.sanitize_single_line(payload.name, max_len=64)
    if not raw_name:
        raise ApiError("实例名称不能为空", status_code=400)

    raw_gm = str(payload.gamemode or "").strip()
    raw_badge = str(payload.type_badge or "").strip()
    try:
        gamemode, type_badge = cs.resolve_gamemode_and_badge(raw_gm or "coop", raw_badge)
    except ValueError as exc:
        raise ApiError(str(exc), status_code=400)

    with cs.STATE_LOCK:
        state = cs.load_state()
        cs.sync_with_real_server(state, query_live=False)

        raw_port = str(payload.port or "").strip() if payload.port is not None else ""
        if not raw_port:
            port_str = cs.suggest_next_port(state)
        else:
            try:
                p_num = int(raw_port)
                if not (1 <= p_num <= 65535):
                    raise ApiError("监听端口必须为 1-65535 之间的整数", status_code=400)
                port_str = str(p_num)
            except ValueError:
                raise ApiError("监听端口格式无效", status_code=400)

        raw_maxp = str(payload.maxplayers if payload.maxplayers is not None else "8").strip() or "8"
        try:
            mp_num = int(raw_maxp)
            if not (1 <= mp_num <= 32):
                raise ApiError("最大玩家数必须为 1-32 之间的整数", status_code=400)
            maxplayers_str = str(mp_num)
        except ValueError:
            raise ApiError("最大玩家数格式无效", status_code=400)

        try:
            instance_key = cs.validate_or_generate_instance_key(
                payload.key, state, gamemode=gamemode, port=port_str
            )
        except ValueError as exc:
            raise ApiError(str(exc), status_code=400)

        raw_map = str(payload.map or "").strip()
        if not raw_map:
            map_code = cs.default_map_for_gamemode(gamemode)
        else:
            if ".." in raw_map or not cs.MAP_CODE_RE.match(raw_map):
                raise ApiError("无效的启动地图代码", status_code=400)
            catalog = get_campaigns_for_gamemode(cs.SERVER_ROOT, gamemode=gamemode, app_base_dir=cs.BASE_DIR)
            map_code = catalog["bsp_case_map"].get(raw_map.lower(), raw_map)

        hostname = cs.sanitize_single_line(
            payload.hostname or raw_name,
            max_len=120,
            strip_double_quotes=False,
        ) or raw_name
        io_encoding = cs.sanitize_single_line(payload.io_encoding or "UTF-8 / UTF-8", max_len=32) or "UTF-8 / UTF-8"
        expires_raw = cs.sanitize_single_line(payload.expires_at or "", max_len=40)
        expires_at = expires_raw if expires_raw else "永久有效"
        extra_params = cs.sanitize_single_line(payload.extra_params or "", max_len=512)
        try:
            parse_extra_params(extra_params)
        except ValueError as exc:
            raise ApiError(str(exc), status_code=400)

        new_inst = {
            "key": instance_key,
            "name": raw_name,
            "gamemode": gamemode,
            "type_badge": type_badge,
            "engine_tag": "Source Dedicated",
            "status": "stopped",
            "port": port_str,
            "hostname": hostname,
            "map": map_code,
            "maxplayers": maxplayers_str,
            "extra_params": extra_params,
            "start_count": 0,
            "created_at": cs.now_str(),
            "expires_at": expires_at,
            "last_started_at": "-",
            "io_encoding": io_encoding,
            "instance_id": cs.make_instance_id(instance_key),
            "node_id": cs.NODE_ID,
            "players": [],
            "tasks": [],
        }

        state["instances"][instance_key] = new_inst
        if isinstance(state.get("deleted_keys"), list) and instance_key in state["deleted_keys"]:
            state["deleted_keys"].remove(instance_key)
        cs.save_state(state)
        serialized = cs.serialize_instance(new_inst)

    return JSONResponse(
        status_code=201,
        content={
            "success": True,
            "message": f"实例「{raw_name}」已创建",
            "instance": serialized,
        },
    )


@router.get("/api/console/configs")
def api_get_console_configs(path: Optional[str] = Query(default=None)):
    real_base = os.path.realpath(cs.SERVER_ROOT)
    server_deployed = os.path.isdir(real_base)

    if not path:
        file_items = discover_config_files(server_root=cs.SERVER_ROOT)
        return {
            "success": True,
            "files": [item["path"] for item in file_items],
            "file_items": file_items,
            "server_deployed": server_deployed,
        }

    try:
        norm_path, real_target = resolve_server_file(path, server_root=cs.SERVER_ROOT)
    except ValueError as exc:
        raise ApiError(str(exc), status_code=400)

    if os.path.isfile(real_target):
        try:
            with open(real_target, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
            size = os.path.getsize(real_target)
        except OSError as exc:
            raise ApiError(f"读取配置文件失败: {exc}", status_code=500)
        return {
            "success": True,
            "path": norm_path,
            "content": content,
            "exists": True,
            "size": size,
            "server_deployed": server_deployed,
        }

    return {
        "success": True,
        "path": norm_path,
        "content": "",
        "exists": False,
        "size": 0,
        "server_deployed": server_deployed,
    }


@router.post("/api/console/configs")
def api_save_console_configs(payload: ConsoleConfigSaveRequest):
    real_base = os.path.realpath(cs.SERVER_ROOT)
    server_deployed = os.path.isdir(real_base)

    raw_path = payload.path or ""
    content = payload.content or ""
    exec_instance = (payload.exec_instance or "").strip()

    try:
        norm_path, real_target = resolve_server_file(raw_path, server_root=cs.SERVER_ROOT)
    except ValueError as exc:
        raise ApiError(str(exc), status_code=400)

    if not server_deployed:
        raise ApiError("L4D2 服务端目录不存在，请先部署服务器", status_code=400)

    try:
        os.makedirs(os.path.dirname(real_target), exist_ok=True)
        with open(real_target, "w", encoding="utf-8") as f:
            f.write(content)
        size = os.path.getsize(real_target)
    except OSError as exc:
        raise ApiError(f"保存配置文件失败: {exc}", status_code=500)

    logger.log_api_call("/api/console/configs", "POST", {"path": norm_path})

    applied_note = ""
    if exec_instance:
        with cs.STATE_LOCK:
            state = cs.load_state()
            cs.sync_with_real_server(state, query_live=False)
            inst = state["instances"].get(exec_instance)
            if inst and inst.get("status") == "running" and cs.is_real_server_deployed():
                if norm_path == ADMINS_SIMPLE_REL_PATH:
                    res = cs.send_pty_command(exec_instance, "sm_reloadadmins")
                    if res.get("success"):
                        applied_note = "，已发送 sm_reloadadmins 重载管理员"
                elif norm_path.startswith("left4dead2/cfg/") and norm_path.endswith(".cfg"):
                    cfg_sub = norm_path[len("left4dead2/cfg/"):]
                    safe_cfg = sanitize_console_text(cfg_sub, max_len=120)
                    if safe_cfg:
                        res = cs.send_pty_command(exec_instance, f"exec {safe_cfg}")
                        if res.get("success"):
                            applied_note = f"，已发送 exec {safe_cfg}"

    return {
        "success": True,
        "path": norm_path,
        "exists": True,
        "size": size,
        "message": f"配置文件 {norm_path} 已保存 (UTF-8){applied_note}",
    }


# ==================== 实例控制台核心 API ====================


@router.get("/api/console/{instance_key}")
def api_console_detail(instance_key: str):
    with cs.STATE_LOCK:
        state = cs.load_state()
        cs.sync_with_real_server(state, query_live=True)
        inst = state["instances"].get(instance_key)
        if not inst:
            raise ApiError(f"实例 '{instance_key}' 不存在", status_code=404)
        cs.save_state(state)
        payload = cs.serialize_instance(inst)
        logs, log_offset = cs.read_console_log_tail(instance_key, max_lines=300)
        payload["logs"] = logs
    catalog = get_campaigns_for_gamemode(
        cs.SERVER_ROOT, gamemode=payload.get("gamemode", "coop"), app_base_dir=cs.BASE_DIR
    )
    return {
        "success": True,
        "instance": payload,
        "log_offset": log_offset,
        "maps": build_legacy_flat_maps(catalog["campaigns"]),
        "campaigns": catalog["campaigns"],
        "map_counts": catalog["counts"],
        "mode_presets": cs.INSTANCE_MODE_PRESETS,
    }


@router.delete("/api/console/{instance_key}")
def api_console_delete_instance(instance_key: str):
    logger.log_api_call(f"/api/console/{instance_key}", "DELETE")
    with cs.STATE_LOCK:
        state = cs.load_state()
        cs.sync_with_real_server(state, query_live=False)
        inst = state["instances"].get(instance_key)
        if not inst:
            raise ApiError(f"实例 '{instance_key}' 不存在", status_code=404)

        cs.sync_pty_paths()
        pty_manager.remove_instance(instance_key, delete_log=True)

        inst_name = inst.get("name", instance_key)
        del state["instances"][instance_key]
        state.pop("deleted_keys", None)
        cs.save_state(state)
        return {
            "success": True,
            "message": f"实例「{inst_name}」已删除",
        }


@router.post("/api/console/{instance_key}/power")
def api_console_power(instance_key: str, payload: ConsolePowerRequest):
    operation = payload.operation
    logger.log_api_call(f"/api/console/{instance_key}/power", "POST", {"operation": operation})

    with cs.STATE_LOCK:
        state = cs.load_state()
        cs.sync_with_real_server(state, query_live=False)
        inst = state["instances"].get(instance_key)
        if not inst:
            raise ApiError(f"实例 '{instance_key}' 不存在", status_code=404)

        if not cs.is_real_server_deployed():
            raise ApiError("L4D2 服务端文件尚未部署（未找到 srcds_run），无法执行电源控制", status_code=400)

        if operation in {"start", "restart"}:
            target_port = str(inst.get("port", "")).strip()
            for other_key, other_inst in state["instances"].items():
                if other_key == instance_key:
                    continue
                if other_inst.get("status") == "running" and str(other_inst.get("port", "")).strip() == target_port:
                    other_name = other_inst.get("name", other_key)
                    raise ApiError(
                        f"监听端口 {target_port} 已被运行中的实例「{other_name}」占用，请先停止该实例或修改端口",
                        status_code=400,
                    )

        req_offset = payload.offset
        if isinstance(req_offset, int) and req_offset >= 0:
            start_offset = req_offset
        else:
            start_offset = cs.get_log_file_size(instance_key)

        launch_cfg = cs.build_launch_config(inst)
        cs.sync_pty_paths()

        if operation == "start":
            res = pty_manager.start(instance_key, launch_cfg, server_root=cs.SERVER_ROOT)
            if not res["success"]:
                raise ApiError(str(res["message"]), status_code=400)
            inst["start_count"] = int(inst.get("start_count", 0)) + 1
            inst["last_started_at"] = cs.now_str()
            inst["players"] = []
            msg = f"实例「{inst['name']}」已启动"

        elif operation == "stop":
            if inst["status"] == "running":
                res = pty_manager.stop(instance_key)
                if not res["success"]:
                    raise ApiError(str(res["message"]), status_code=400)
            inst["players"] = []
            msg = f"实例「{inst['name']}」已停止"

        elif operation == "restart":
            res = pty_manager.restart(instance_key, launch_cfg, server_root=cs.SERVER_ROOT)
            if not res["success"]:
                raise ApiError(str(res["message"]), status_code=400)
            inst["start_count"] = int(inst.get("start_count", 0)) + 1
            inst["last_started_at"] = cs.now_str()
            inst["players"] = []
            msg = f"实例「{inst['name']}」已重启"

        else:
            res = pty_manager.terminate(instance_key)
            if not res["success"]:
                raise ApiError(str(res["message"]), status_code=400)
            inst["players"] = []
            msg = f"实例「{inst['name']}」已被强制终止"

        cs.sync_with_real_server(state, query_live=False)
        inst = state["instances"][instance_key]
        new_logs, log_offset = cs.read_console_log_since(instance_key, start_offset)
        cs.save_state(state)
        return {
            "success": True,
            "message": msg,
            "new_logs": new_logs,
            "log_offset": log_offset,
            "instance": cs.serialize_instance(inst),
        }


@router.post("/api/console/{instance_key}/command")
def api_console_command(instance_key: str, payload: ConsoleCommandRequest):
    raw_cmd = payload.command
    logger.log_api_call(f"/api/console/{instance_key}/command", "POST", {"command": raw_cmd})

    with cs.STATE_LOCK:
        state = cs.load_state()
        cs.sync_with_real_server(state, query_live=False)
        inst = state["instances"].get(instance_key)
        if not inst:
            raise ApiError("实例不存在", status_code=404)

        if not cs.is_real_server_deployed():
            raise ApiError("L4D2 服务端尚未部署，无法发送控制台指令", status_code=400)

        if inst["status"] != "running":
            raise ApiError("实例当前未运行，请先启动实例后再发送控制台指令", status_code=400)

        req_offset = payload.offset
        current_size = cs.get_log_file_size(instance_key)
        if isinstance(req_offset, int) and 0 <= req_offset <= current_size:
            start_offset = req_offset
        else:
            start_offset = current_size

        res = cs.send_pty_command(instance_key, raw_cmd)
        if not res["success"]:
            cs.sync_with_real_server(state, query_live=False)
            cs.save_state(state)
            raise ApiError(str(res["message"]), status_code=400)

        parts = raw_cmd.split()
        cmd_head = parts[0].lower()
        stop_marker = "#end" if cmd_head == "status" else None
        real_lines, new_offset = cs.wait_console_log_output(
            instance_key, start_offset, timeout=1.1, stop_marker=stop_marker
        )

        if cmd_head in {"changelevel", "map"} and len(parts) >= 2:
            if not cs.console_output_has_map_error(real_lines):
                inst["map"] = parts[1].strip('"')
                if cmd_head == "map" and len(parts) >= 3 and cs.GAMEMODE_CODE_RE.match(parts[2].strip('"')):
                    new_gm = parts[2].strip('"').lower()
                    inst["gamemode"] = new_gm
                    inst["type_badge"] = cs.get_mode_badge_for_code(new_gm)
        elif cmd_head in {"sm_reload_vpk", "sm_update_vpk", "update_addon_paths", "mission_reload"}:
            clear_map_caches()
        elif cmd_head == "mp_gamemode" and len(parts) >= 2 and cs.GAMEMODE_CODE_RE.match(parts[1].strip('"')):
            new_gm = parts[1].strip('"').lower()
            inst["gamemode"] = new_gm
            inst["type_badge"] = cs.get_mode_badge_for_code(new_gm)
        elif cmd_head == "quit":
            pty_manager.wait_exit(instance_key, timeout=1.0)
            real_lines, new_offset = cs.read_console_log_since(instance_key, start_offset)

        if cmd_head == "status":
            parsed = parse_status_output(real_lines)
            if parsed.get("parsed"):
                inst["players"] = parsed["players"]
                inst["players_online_override"] = parsed.get("players_online", len(parsed["players"]))
                if parsed.get("map"):
                    inst["map"] = parsed["map"]

        cs.sync_with_real_server(state, query_live=(cmd_head not in {"status", "changelevel", "map"}))
        inst = state["instances"][instance_key]
        cs.save_state(state)

        return {
            "success": True,
            "new_logs": real_lines,
            "log_offset": new_offset,
            "instance": cs.serialize_instance(inst),
        }


@router.get("/api/console/{instance_key}/stream")
async def api_console_stream(
    instance_key: str,
    request: Request,
    offset: Optional[str] = Query(default=None),
):
    """基于原生 PTY 内存队列 + loop.call_soon_threadsafe 的 FastAPI 异步 SSE 实时控制台日志推送流接口。"""
    def _verify_instance_exists() -> None:
        cs.sync_pty_paths()
        if not pty_manager.is_running(instance_key):
            with cs.STATE_LOCK:
                state = cs.load_state()
                if instance_key not in state.get("instances", {}):
                    raise ApiError(f"实例 '{instance_key}' 不存在", status_code=404)

    await run_in_threadpool(_verify_instance_exists)

    last_event_id = (request.headers.get("last-event-id") or "").strip()
    raw_offset = (offset or "").strip()
    resume_offset: Optional[int] = None
    if last_event_id.isdigit():
        resume_offset = int(last_event_id)
    elif raw_offset.isdigit():
        resume_offset = int(raw_offset)

    loop = asyncio.get_running_loop()

    async def generate():
        sub = pty_manager.subscribe_async(instance_key, loop=loop)
        try:
            def _load_initial_snapshot():
                cur_running = pty_manager.is_running(instance_key)
                cur_offset = pty_manager.get_log_size(instance_key)
                if resume_offset is not None and 0 <= resume_offset < cur_offset:
                    catchup_lines, catchup_offset = pty_manager.read_since(instance_key, resume_offset)
                    return cur_running, cur_offset, catchup_lines, catchup_offset
                return cur_running, cur_offset, None, cur_offset

            cur_running, cur_offset, catchup_lines, catchup_offset = await run_in_threadpool(
                _load_initial_snapshot
            )
            last_sent_offset = catchup_offset

            yield "retry: 2000\n"
            if catchup_lines is not None:
                yield _format_sse_message(
                    {
                        "type": "connected",
                        "status": "running" if cur_running else "stopped",
                        "log_offset": catchup_offset,
                    },
                    event_id=catchup_offset,
                )
                if catchup_lines:
                    yield _format_sse_message(
                        {
                            "type": "log",
                            "lines": catchup_lines,
                            "start_offset": resume_offset,
                            "log_offset": catchup_offset,
                        },
                        event_id=catchup_offset,
                    )
            else:
                yield _format_sse_message(
                    {
                        "type": "connected",
                        "status": "running" if cur_running else "stopped",
                        "log_offset": cur_offset,
                    },
                    event_id=cur_offset,
                )

            idle_seconds = 0
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = await sub.get(timeout=1.0)
                except asyncio.TimeoutError:
                    if await request.is_disconnected():
                        break
                    idle_seconds += 1
                    if idle_seconds >= 10:
                        idle_seconds = 0
                        yield ": heartbeat\n\n"
                    continue

                if event is None:
                    break

                idle_seconds = 0
                ev_type = event.get("type")
                ev_offset = event.get("log_offset")
                if ev_type == "log" and isinstance(ev_offset, int) and ev_offset <= last_sent_offset:
                    continue
                if isinstance(ev_offset, int):
                    last_sent_offset = max(last_sent_offset, ev_offset)
                yield _format_sse_message(
                    event,
                    event_id=ev_offset if isinstance(ev_offset, int) else None,
                )
        except (asyncio.CancelledError, GeneratorExit):
            pass
        finally:
            pty_manager.unsubscribe_async(instance_key, sub)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/api/console/{instance_key}/stream_tick")
def api_console_stream_tick(
    instance_key: str,
    payload: Optional[ConsoleOffsetRequest] = Body(default=None),
):
    req_offset = payload.offset if payload is not None else None

    with cs.STATE_LOCK:
        state = cs.load_state()
        cs.sync_with_real_server(state, query_live=True)
        inst = state["instances"].get(instance_key)
        if not inst:
            raise ApiError("实例不存在", status_code=404)

        if isinstance(req_offset, int) and req_offset >= 0:
            new_logs, new_offset = cs.read_console_log_since(instance_key, req_offset)
        else:
            new_logs, new_offset = [], cs.get_log_file_size(instance_key)

        cs.save_state(state)
        return {
            "success": True,
            "new_logs": new_logs,
            "log_offset": new_offset,
            "instance": cs.serialize_instance(inst),
        }


# ==================== 玩家查询与管理 API ====================


@router.get("/api/console/{instance_key}/players")
def api_console_players(instance_key: str):
    with cs.STATE_LOCK:
        state = cs.load_state()
        cs.sync_with_real_server(state, query_live=False)
        inst = state["instances"].get(instance_key)
        if not inst:
            raise ApiError(f"实例 '{instance_key}' 不存在", status_code=404)

        is_running = inst.get("status") == "running" and cs.is_real_server_deployed()
        if is_running:
            players, new_logs, new_offset = cs.refresh_instance_players_via_status(state, instance_key)
        else:
            inst["players"] = []
            inst.pop("players_online_override", None)
            players, new_logs, new_offset = [], [], cs.get_log_file_size(instance_key)

        admins = read_admins_simple(server_root=cs.SERVER_ROOT)
        bans = read_banned_users(server_root=cs.SERVER_ROOT)
        annotated_players = annotate_players_with_admins(players, admins)
        inst["players"] = annotated_players
        cs.save_state(state)

        return {
            "success": True,
            "is_running": is_running,
            "players": annotated_players,
            "admins": admins,
            "bans": bans,
            "sm_installed": is_sourcemod_installed(server_root=cs.SERVER_ROOT),
            "new_logs": new_logs,
            "log_offset": new_offset,
            "instance": cs.serialize_instance(inst),
        }


@router.post("/api/console/{instance_key}/players/kick")
def api_console_kick_player(instance_key: str, payload: ConsoleKickPlayerRequest):
    userid = payload.userid
    name = sanitize_console_text(payload.name or "", max_len=64)
    reason = sanitize_console_text(payload.reason or "", max_len=80)

    if userid is None and not name:
        raise ApiError("缺少玩家信息（userid 或昵称）", status_code=400)

    logger.log_api_call(
        f"/api/console/{instance_key}/players/kick",
        "POST",
        {"userid": userid, "name": name, "reason": reason},
    )

    with cs.STATE_LOCK:
        state = cs.load_state()
        cs.sync_with_real_server(state, query_live=False)
        inst = state["instances"].get(instance_key)
        if not inst:
            raise ApiError("实例不存在", status_code=404)
        if inst.get("status") != "running":
            raise ApiError("实例当前未运行，无法踢出玩家", status_code=400)

        start_offset = cs.get_log_file_size(instance_key)
        if userid is not None and str(userid).isdigit():
            uid_int = int(userid)
            cmd = f'kickid {uid_int} "{reason}"' if reason else f"kickid {uid_int}"
        else:
            cmd = f'kick "{name}"'

        res = cs.send_pty_command(instance_key, cmd)
        if not res.get("success"):
            raise ApiError(str(res.get("message", "踢出失败")), status_code=400)

        cs.wait_console_log_output(instance_key, start_offset, timeout=0.35)
        players, _, _ = cs.refresh_instance_players_via_status(state, instance_key)
        admins = read_admins_simple(server_root=cs.SERVER_ROOT)
        annotated_players = annotate_players_with_admins(players, admins)
        inst["players"] = annotated_players
        new_logs, new_offset = cs.read_console_log_since(instance_key, start_offset)
        cs.save_state(state)

        target_label = name or f"#{userid}"
        return {
            "success": True,
            "message": f"已踢出玩家 {target_label}",
            "players": annotated_players,
            "new_logs": new_logs,
            "log_offset": new_offset,
            "instance": cs.serialize_instance(inst),
        }


@router.post("/api/console/{instance_key}/players/ban")
def api_console_ban_player(instance_key: str, payload: ConsoleBanPlayerRequest):
    try:
        steam_id = validate_steam_id(payload.steam_id or "")
    except ValueError as exc:
        raise ApiError(str(exc), status_code=400)

    try:
        minutes = int(payload.minutes if payload.minutes is not None else 0)
        if minutes < 0:
            raise ValueError()
    except (TypeError, ValueError):
        raise ApiError("封禁时长必须为非负整数（0 表示永久封禁）", status_code=400)

    userid = payload.userid
    name = sanitize_console_text(payload.name or "", max_len=64)
    reason = sanitize_console_text(payload.reason or "", max_len=80)

    logger.log_api_call(
        f"/api/console/{instance_key}/players/ban",
        "POST",
        {"steam_id": steam_id, "minutes": minutes, "name": name, "reason": reason},
    )

    with cs.STATE_LOCK:
        state = cs.load_state()
        cs.sync_with_real_server(state, query_live=False)
        inst = state["instances"].get(instance_key)
        if not inst:
            raise ApiError("实例不存在", status_code=404)

        is_running = inst.get("status") == "running" and cs.is_real_server_deployed()
        if not is_running and minutes > 0:
            raise ApiError("实例未运行时仅支持添加永久封禁（时长设为 0）", status_code=400)

        start_offset = cs.get_log_file_size(instance_key)

        if is_running:
            ban_cmd = f"banid {minutes} {steam_id}"
            res = cs.send_pty_command(instance_key, ban_cmd)
            if not res.get("success"):
                raise ApiError(str(res.get("message", "发送封禁指令失败")), status_code=400)

            kick_reason = reason or ("永久封禁" if minutes == 0 else f"封禁 {minutes} 分钟")
            if userid is not None and str(userid).isdigit():
                cs.send_pty_command(
                    instance_key, f'kickid {int(userid)} "Banned: {kick_reason}"', record_log=False
                )
            else:
                cs.send_pty_command(
                    instance_key, f'kickid {steam_id} "Banned: {kick_reason}"', record_log=False
                )

            if minutes == 0:
                cs.send_pty_command(instance_key, "writeid", record_log=False)

        if minutes == 0:
            remark_parts = [p for p in [name, reason] if p]
            try:
                upsert_banned_user(
                    steam_id,
                    minutes=0,
                    remark=" - ".join(remark_parts),
                    server_root=cs.SERVER_ROOT,
                )
            except (ValueError, RuntimeError, OSError) as exc:
                raise ApiError(f"写入封禁配置失败: {exc}", status_code=400)

        if is_running:
            cs.wait_console_log_output(instance_key, start_offset, timeout=0.35)
            players, _, _ = cs.refresh_instance_players_via_status(state, instance_key)
        else:
            players = []

        admins = read_admins_simple(server_root=cs.SERVER_ROOT)
        bans = read_banned_users(server_root=cs.SERVER_ROOT)
        annotated_players = annotate_players_with_admins(players, admins)
        inst["players"] = annotated_players
        new_logs, new_offset = cs.read_console_log_since(instance_key, start_offset)
        cs.save_state(state)

        dur_label = "永久" if minutes == 0 else f"{minutes} 分钟"
        target_label = f"{name} ({steam_id})" if name else steam_id
        return {
            "success": True,
            "message": f"已封禁 {target_label}（{dur_label}）",
            "players": annotated_players,
            "bans": bans,
            "new_logs": new_logs,
            "log_offset": new_offset,
            "instance": cs.serialize_instance(inst),
        }


@router.post("/api/console/{instance_key}/players/unban")
def api_console_unban_player(instance_key: str, payload: ConsoleUnbanPlayerRequest):
    try:
        steam_id = validate_steam_id(payload.steam_id or "")
    except ValueError as exc:
        raise ApiError(str(exc), status_code=400)

    logger.log_api_call(f"/api/console/{instance_key}/players/unban", "POST", {"steam_id": steam_id})

    with cs.STATE_LOCK:
        state = cs.load_state()
        cs.sync_with_real_server(state, query_live=False)
        inst = state["instances"].get(instance_key)
        if not inst:
            raise ApiError("实例不存在", status_code=404)

        start_offset = cs.get_log_file_size(instance_key)
        is_running = inst.get("status") == "running" and cs.is_real_server_deployed()
        if is_running:
            cs.send_pty_command(instance_key, f"removeid {steam_id}")
            cs.send_pty_command(instance_key, "writeid", record_log=False)
            cs.wait_console_log_output(instance_key, start_offset, timeout=0.25)

        remove_banned_user(steam_id, server_root=cs.SERVER_ROOT)
        bans = read_banned_users(server_root=cs.SERVER_ROOT)
        new_logs, new_offset = cs.read_console_log_since(instance_key, start_offset)
        return {
            "success": True,
            "message": f"已解除封禁 {steam_id}",
            "bans": bans,
            "new_logs": new_logs,
            "log_offset": new_offset,
        }


@router.post("/api/console/{instance_key}/players/admin")
def api_console_add_admin(instance_key: str, payload: ConsoleAddAdminRequest):
    try:
        steam_id = validate_steam_id(payload.steam_id or "")
    except ValueError as exc:
        raise ApiError(str(exc), status_code=400)

    flags = (payload.flags or "z").strip().lower()
    if not ADMIN_FLAGS_RE.match(flags):
        raise ApiError("管理员权限标志仅支持小写字母（如 z 或 abcdefghjk）", status_code=400)

    try:
        immunity = int(payload.immunity if payload.immunity is not None else 99)
        immunity = max(0, min(99, immunity))
    except (TypeError, ValueError):
        raise ApiError("免疫等级必须为 0-99 的整数", status_code=400)

    remark = sanitize_console_text(payload.remark or payload.name or "", max_len=60)

    logger.log_api_call(
        f"/api/console/{instance_key}/players/admin",
        "POST",
        {"steam_id": steam_id, "flags": flags, "immunity": immunity, "remark": remark},
    )

    with cs.STATE_LOCK:
        state = cs.load_state()
        cs.sync_with_real_server(state, query_live=False)
        inst = state["instances"].get(instance_key)
        if not inst:
            raise ApiError("实例不存在", status_code=404)

        try:
            upsert_admin_simple(steam_id, flags, immunity, remark=remark, server_root=cs.SERVER_ROOT)
        except (ValueError, RuntimeError, OSError) as exc:
            raise ApiError(f"写入管理员配置失败: {exc}", status_code=400)

        start_offset = cs.get_log_file_size(instance_key)
        sm_installed = is_sourcemod_installed(server_root=cs.SERVER_ROOT)
        reloaded = False
        if inst.get("status") == "running" and cs.is_real_server_deployed() and sm_installed:
            res = cs.send_pty_command(instance_key, "sm_reloadadmins")
            if res.get("success"):
                reloaded = True
                cs.wait_console_log_output(instance_key, start_offset, timeout=0.25)

        admins = read_admins_simple(server_root=cs.SERVER_ROOT)
        inst["players"] = annotate_players_with_admins(inst.get("players", []), admins)
        new_logs, new_offset = cs.read_console_log_since(instance_key, start_offset)
        cs.save_state(state)

        target_label = f"{remark} ({steam_id})" if remark else steam_id
        if reloaded:
            msg = f"已将 {target_label} 设为管理员（{immunity}:{flags}）并重载 SourceMod 权限"
        elif not sm_installed:
            msg = f"已写入 {target_label} 到 admins_simple.ini（安装 SourceMod 后生效）"
        else:
            msg = f"已将 {target_label} 写入管理员配置（{immunity}:{flags}）"

        return {
            "success": True,
            "message": msg,
            "admins": admins,
            "players": inst["players"],
            "sm_installed": sm_installed,
            "new_logs": new_logs,
            "log_offset": new_offset,
            "instance": cs.serialize_instance(inst),
        }


@router.post("/api/console/{instance_key}/players/admin/remove")
def api_console_remove_admin(instance_key: str, payload: ConsoleRemoveAdminRequest):
    try:
        steam_id = validate_steam_id(payload.steam_id or "")
    except ValueError as exc:
        raise ApiError(str(exc), status_code=400)

    logger.log_api_call(f"/api/console/{instance_key}/players/admin/remove", "POST", {"steam_id": steam_id})

    with cs.STATE_LOCK:
        state = cs.load_state()
        cs.sync_with_real_server(state, query_live=False)
        inst = state["instances"].get(instance_key)
        if not inst:
            raise ApiError("实例不存在", status_code=404)

        try:
            remove_admin_simple(steam_id, server_root=cs.SERVER_ROOT)
        except (ValueError, OSError) as exc:
            raise ApiError(f"移除管理员失败: {exc}", status_code=400)

        start_offset = cs.get_log_file_size(instance_key)
        if (
            inst.get("status") == "running"
            and cs.is_real_server_deployed()
            and is_sourcemod_installed(server_root=cs.SERVER_ROOT)
        ):
            cs.send_pty_command(instance_key, "sm_reloadadmins")
            cs.wait_console_log_output(instance_key, start_offset, timeout=0.25)

        admins = read_admins_simple(server_root=cs.SERVER_ROOT)
        inst["players"] = annotate_players_with_admins(inst.get("players", []), admins)
        new_logs, new_offset = cs.read_console_log_since(instance_key, start_offset)
        cs.save_state(state)

        return {
            "success": True,
            "message": f"已移除管理员 {steam_id}",
            "admins": admins,
            "players": inst["players"],
            "new_logs": new_logs,
            "log_offset": new_offset,
            "instance": cs.serialize_instance(inst),
        }


# ==================== 子功能模块 API（设置、计划任务） ====================


@router.put("/api/console/{instance_key}/settings")
def api_console_update_settings(instance_key: str, payload: ConsoleUpdateSettingsRequest):
    body = payload.model_dump(exclude_unset=True)
    logger.log_api_call(f"/api/console/{instance_key}/settings", "PUT", body)

    with cs.STATE_LOCK:
        state = cs.load_state()
        cs.sync_with_real_server(state, query_live=False)
        inst = state["instances"].get(instance_key)
        if not inst:
            raise ApiError("实例不存在", status_code=404)

        if "port" in body and str(body["port"]).strip():
            try:
                p_num = int(str(body["port"]).strip())
                if not (1 <= p_num <= 65535):
                    raise ApiError("监听端口必须为 1-65535 之间的整数", status_code=400)
            except ValueError:
                raise ApiError("监听端口格式无效", status_code=400)

        if "maxplayers" in body and str(body["maxplayers"]).strip():
            try:
                mp = int(str(body["maxplayers"]).strip())
                if not (1 <= mp <= 32):
                    raise ApiError("最大玩家数必须为 1-32 之间的整数", status_code=400)
            except ValueError:
                raise ApiError("最大玩家数格式无效", status_code=400)

        old_gamemode = inst.get("gamemode") or cs.infer_gamemode(
            key=instance_key,
            hostname=inst.get("hostname", ""),
            extra_params=inst.get("extra_params", ""),
            type_badge=inst.get("type_badge", ""),
        )
        old_extra_params = inst.get("extra_params", "")

        mode_changed = False
        new_gamemode = old_gamemode
        if "gamemode" in body or "type_badge" in body:
            raw_gm = body.get("gamemode")
            raw_badge = body.get("type_badge")
            if (raw_gm is not None and str(raw_gm).strip()) or (raw_badge is not None and str(raw_badge).strip()):
                try:
                    resolved_gm, resolved_badge = cs.resolve_gamemode_and_badge(
                        str(raw_gm).strip() if raw_gm is not None else "",
                        str(raw_badge).strip() if raw_badge is not None else "",
                    )
                except ValueError as exc:
                    raise ApiError(str(exc), status_code=400)
                inst["gamemode"] = resolved_gm
                inst["type_badge"] = resolved_badge
                new_gamemode = resolved_gm
                mode_changed = new_gamemode != old_gamemode

        if "map" in body and str(body["map"]).strip():
            raw_map_val = str(body["map"]).strip()
            if ".." in raw_map_val or not cs.MAP_CODE_RE.match(raw_map_val):
                raise ApiError("无效的地图或章节代码", status_code=400)
            inst["map"] = raw_map_val

        if "name" in body and str(body["name"]).strip():
            inst["name"] = cs.sanitize_single_line(body["name"], max_len=64)
        if "hostname" in body and str(body["hostname"]).strip():
            inst["hostname"] = cs.sanitize_single_line(body["hostname"], max_len=120, strip_double_quotes=False)
        for field in ("port", "maxplayers", "io_encoding"):
            if field in body and str(body[field]).strip():
                inst[field] = cs.sanitize_single_line(str(body[field]), max_len=32)

        if "expires_at" in body:
            exp_val = cs.sanitize_single_line(body["expires_at"] or "", max_len=40)
            inst["expires_at"] = exp_val if exp_val else "永久有效"

        extra_params_modified = False
        if "extra_params" in body:
            new_extra = cs.sanitize_single_line(body["extra_params"] or "", max_len=512)
            try:
                parse_extra_params(new_extra)
            except ValueError as exc:
                raise ApiError(str(exc), status_code=400)
            extra_params_modified = new_extra != old_extra_params
            inst["extra_params"] = new_extra

        if mode_changed and not extra_params_modified and inst.get("extra_params"):
            inst["extra_params"] = cs.sync_extra_params_gamemode(inst["extra_params"], new_gamemode)

        new_logs = []
        log_offset = cs.get_log_file_size(instance_key)
        msg = "实例设置已保存"

        if mode_changed:
            if inst.get("status") == "running" and cs.is_real_server_deployed():
                ok, new_logs, log_offset, err_msg = cs.apply_live_gamemode(
                    instance_key, new_gamemode, inst.get("map", "c1m1_hotel")
                )
                if ok:
                    msg = f"实例设置已保存，已将运行中实例切换至游戏模式：{new_gamemode}"
                else:
                    msg = f"实例设置已保存（实时切换模式失败：{err_msg}，重启实例后生效）"
            else:
                msg = f"实例设置已保存（游戏模式已设为 {new_gamemode}，下次启动时生效）"

        cs.save_state(state)
        return {
            "success": True,
            "message": msg,
            "new_logs": new_logs,
            "log_offset": log_offset,
            "instance": cs.serialize_instance(inst),
        }


@router.post("/api/console/{instance_key}/tasks")
def api_console_tasks(instance_key: str, payload: ConsoleTaskOpRequest):
    op = payload.op or "add"

    with cs.STATE_LOCK:
        state = cs.load_state()
        inst = state["instances"].get(instance_key)
        if not inst:
            raise ApiError("实例不存在", status_code=404)

        tasks = inst.setdefault("tasks", [])
        if op == "add":
            name = (payload.name or "").strip()
            cron = (payload.cron or "").strip()
            action = (payload.action or "restart").strip()
            task_payload = (payload.payload or "").strip()
            if not name or not cron:
                raise ApiError("任务名称和 Cron 表达式不能为空", status_code=400)
            tasks.append(
                {
                    "id": f"task-{int(datetime.now().timestamp() * 1000)}",
                    "name": name,
                    "cron": cron,
                    "action": action,
                    "payload": task_payload,
                    "enabled": True,
                }
            )
        elif op == "toggle":
            task_id = payload.id
            for task in tasks:
                if task["id"] == task_id:
                    task["enabled"] = not task.get("enabled", True)
        elif op == "delete":
            task_id = payload.id
            inst["tasks"] = [t for t in tasks if t["id"] != task_id]

        cs.save_state(state)
        return {"success": True, "tasks": inst["tasks"]}


# ==================== 地图识别、重载与具体章节切换 API ====================


@router.get("/api/console/{instance_key}/maps")
def api_console_maps(
    instance_key: str,
    refresh: Optional[str] = Query(default=None),
    gamemode: Optional[str] = Query(default=None),
):
    if (refresh or "").lower() in {"1", "true", "yes"}:
        clear_map_caches()

    with cs.STATE_LOCK:
        state = cs.load_state()
        cs.sync_with_real_server(state, query_live=False)
        inst = state["instances"].get(instance_key)
        if not inst:
            raise ApiError(f"实例 '{instance_key}' 不存在", status_code=404)
        cs.save_state(state)
        serialized = cs.serialize_instance(inst)

    req_gm = (gamemode or "").strip()
    resolved_gm = req_gm if (req_gm and cs.GAMEMODE_CODE_RE.match(req_gm)) else serialized.get("gamemode", "coop")
    catalog = get_campaigns_for_gamemode(cs.SERVER_ROOT, gamemode=resolved_gm, app_base_dir=cs.BASE_DIR)

    return {
        "success": True,
        "gamemode": catalog["gamemode"],
        "base_mode": catalog["base_mode"],
        "server_deployed": os.path.isdir(os.path.realpath(cs.SERVER_ROOT)),
        "campaigns": catalog["campaigns"],
        "counts": catalog["counts"],
        "maps": build_legacy_flat_maps(catalog["campaigns"]),
        "instance": serialized,
    }


@router.post("/api/console/{instance_key}/maps/reload")
def api_console_reload_maps(
    instance_key: str,
    payload: Optional[ConsoleOffsetRequest] = Body(default=None),
):
    logger.log_api_call(f"/api/console/{instance_key}/maps/reload", "POST")

    with cs.STATE_LOCK:
        state = cs.load_state()
        cs.sync_with_real_server(state, query_live=False)
        inst = state["instances"].get(instance_key)
        if not inst:
            raise ApiError(f"实例 '{instance_key}' 不存在", status_code=404)

        req_offset = payload.offset if payload is not None else None
        current_size = cs.get_log_file_size(instance_key)
        start_offset = req_offset if (isinstance(req_offset, int) and 0 <= req_offset <= current_size) else current_size

        is_running = inst.get("status") == "running" and cs.is_real_server_deployed()
        new_logs = []
        new_offset = start_offset

        if is_running:
            reload_cmd = (
                "sm_reload_vpk"
                if is_map_vote_plugin_installed(server_root=cs.SERVER_ROOT)
                else "update_addon_paths; mission_reload"
            )
            res = cs.send_pty_command(instance_key, reload_cmd)
            if res.get("success"):
                new_logs, new_offset = cs.wait_console_log_output(instance_key, start_offset, timeout=0.9)

        clear_map_caches()
        serialized = cs.serialize_instance(inst)
        cs.save_state(state)

    catalog = get_campaigns_for_gamemode(
        cs.SERVER_ROOT, gamemode=serialized.get("gamemode", "coop"), app_base_dir=cs.BASE_DIR
    )
    tp_count = catalog["counts"]["third_party"]
    msg = (
        f"已重载服务端 VPK 并刷新地图库（识别到 {tp_count} 张三方地图）"
        if is_running
        else f"地图库已重新扫描（识别到 {tp_count} 张三方地图）"
    )
    return {
        "success": True,
        "message": msg,
        "reloaded_live": is_running,
        "campaigns": catalog["campaigns"],
        "counts": catalog["counts"],
        "maps": build_legacy_flat_maps(catalog["campaigns"]),
        "new_logs": new_logs,
        "log_offset": new_offset,
        "instance": serialized,
    }


@router.post("/api/console/{instance_key}/maps/switch")
def api_console_switch_map(instance_key: str, payload: ConsoleSwitchMapRequest):
    raw_map = (payload.map or "").strip()
    if not raw_map or ".." in raw_map or not cs.MAP_CODE_RE.match(raw_map):
        raise ApiError("无效的地图或章节代码", status_code=400)

    logger.log_api_call(f"/api/console/{instance_key}/maps/switch", "POST", {"map": raw_map})

    with cs.STATE_LOCK:
        state = cs.load_state()
        cs.sync_with_real_server(state, query_live=False)
        inst = state["instances"].get(instance_key)
        if not inst:
            raise ApiError(f"实例 '{instance_key}' 不存在", status_code=404)

        gamemode = inst.get("gamemode") or cs.infer_gamemode(
            key=instance_key,
            hostname=inst.get("hostname", ""),
            extra_params=inst.get("extra_params", ""),
            type_badge=inst.get("type_badge", ""),
        )
        catalog = get_campaigns_for_gamemode(cs.SERVER_ROOT, gamemode=gamemode, app_base_dir=cs.BASE_DIR)
        actual_map = catalog["bsp_case_map"].get(raw_map.lower(), raw_map)
        info = lookup_map_info(actual_map, server_root=cs.SERVER_ROOT, app_base_dir=cs.BASE_DIR)

        if info.get("known") and info.get("campaign_zh"):
            display_label = f"{info['campaign_zh']} · {info['chapter_zh']} ({actual_map})"
        else:
            display_label = actual_map

        req_offset = payload.offset
        current_size = cs.get_log_file_size(instance_key)
        start_offset = req_offset if (isinstance(req_offset, int) and 0 <= req_offset <= current_size) else current_size

        is_running = inst.get("status") == "running" and cs.is_real_server_deployed()
        if is_running:
            if not info.get("builtin", False):
                cs.send_pty_command(instance_key, "update_addon_paths; mission_reload", record_log=False)
                cs.wait_console_log_output(instance_key, start_offset, timeout=0.2)

            res = cs.send_pty_command(instance_key, f"changelevel {actual_map}")
            if not res.get("success"):
                raise ApiError(str(res.get("message", "发送切换地图指令失败")), status_code=400)

            real_lines, new_offset = cs.wait_console_log_output(instance_key, start_offset, timeout=1.2)
            if cs.console_output_has_map_error(real_lines):
                raise ApiError(
                    f"切换失败：服务端未找到地图章节 maps/{actual_map}.bsp，请确认对应三方图 VPK 已放入 left4dead2/addons 目录",
                    status_code=400,
                    extra={
                        "new_logs": real_lines,
                        "log_offset": new_offset,
                        "instance": cs.serialize_instance(inst),
                    },
                )

            inst["map"] = actual_map
            cs.save_state(state)
            return {
                "success": True,
                "applied_live": True,
                "message": f"已切换至：{display_label}",
                "new_logs": real_lines,
                "log_offset": new_offset,
                "instance": cs.serialize_instance(inst),
            }

        inst["map"] = actual_map
        cs.save_state(state)
        return {
            "success": True,
            "applied_live": False,
            "message": f"实例当前未运行，已将启动地图设为：{display_label}（下次启动时生效）",
            "new_logs": [],
            "log_offset": current_size,
            "instance": cs.serialize_instance(inst),
        }
