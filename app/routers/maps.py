import os
from typing import Optional

from fastapi import APIRouter, Body, Depends, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from starlette.datastructures import UploadFile as StarletteUploadFile

from core import config
from core.exceptions import ApiError
from core.logger import logger
from core.security import require_api_auth
from schemas.maps import (
    MapDeleteRequest,
    MapParseRequest,
    MapRenameRequest,
    MapTaskClearRequest,
    MapTaskCreateRequest,
    MapUploadCompleteRequest,
    MapUploadInitRequest,
)
from services import settings_service
from services.map_manager import (
    ALLOWED_PACKAGE_EXTS,
    ChunkedUploadManager,
    DEFAULT_CHUNK_SIZE,
    MapActivityStore,
    MapDownloadTaskManager,
    MapMetadataStore,
    delete_local_maps,
    list_local_maps,
    preview_parse_inputs,
    rename_local_map,
)

router = APIRouter(dependencies=[Depends(require_api_auth)], tags=["maps"])

BASE_DIR = config.BASE_DIR
SERVER_ROOT = config.SERVER_ROOT
STEAMCMD_DIR = config.STEAMCMD_DIR
LOGS_DIR = config.LOGS_DIR


def _resolve_steam_account() -> tuple[str, str]:
    try:
        cfg = settings_service.get_deploy_settings()
        acct = (cfg or {}).get("steam_account") or {}
        u = str(acct.get("username") or "").strip()
        p = str(acct.get("password") or "")
        if u and p:
            return u, p
    except Exception:
        pass
    env_u = (os.getenv("STEAM_USER") or "").strip()
    env_p = (os.getenv("STEAM_PASSWORD") or "").strip()
    if env_u and env_p:
        return env_u, env_p
    return "", ""


def _resolve_steamcmd_env() -> dict:
    env = {}
    try:
        env.update(settings_service.build_deploy_env() or {})
    except Exception:
        pass
    u, p = _resolve_steam_account()
    if u and p:
        env["STEAM_USER"] = u
        env["STEAM_PASSWORD"] = p
    return env


meta_store = MapMetadataStore(logs_dir=LOGS_DIR)
activity_store = MapActivityStore(logs_dir=LOGS_DIR)
upload_manager = ChunkedUploadManager(server_root=SERVER_ROOT, meta_store=meta_store)
task_manager = MapDownloadTaskManager(
    server_root=SERVER_ROOT,
    logs_dir=LOGS_DIR,
    meta_store=meta_store,
    steamcmd_dir=STEAMCMD_DIR,
    steam_account_provider=_resolve_steam_account,
    deploy_env_provider=_resolve_steamcmd_env,
)


def configure(
    server_root: Optional[str] = None,
    logs_dir: Optional[str] = None,
    steamcmd_dir: Optional[str] = None,
) -> None:
    global SERVER_ROOT, LOGS_DIR, STEAMCMD_DIR
    if server_root is not None:
        SERVER_ROOT = server_root
    if logs_dir is not None:
        LOGS_DIR = logs_dir
    if steamcmd_dir is not None:
        STEAMCMD_DIR = steamcmd_dir
    _sync_manager_paths()


def _sync_manager_paths() -> None:
    if meta_store.logs_dir != LOGS_DIR:
        meta_store.configure(logs_dir=LOGS_DIR)
    if activity_store.logs_dir != LOGS_DIR:
        activity_store.configure(logs_dir=LOGS_DIR)
    if upload_manager.server_root != SERVER_ROOT:
        upload_manager.configure(server_root=SERVER_ROOT)
    if (
        task_manager.server_root != SERVER_ROOT
        or task_manager.logs_dir != LOGS_DIR
        or task_manager.steamcmd_dir != STEAMCMD_DIR
    ):
        task_manager.configure(
            server_root=SERVER_ROOT,
            logs_dir=LOGS_DIR,
            steamcmd_dir=STEAMCMD_DIR,
        )


# ==================== 本地地图管理 API ====================


@router.get("/api/maps")
def api_list_local_maps(
    q: str = Query(default=""),
    refresh: Optional[str] = Query(default=None),
):
    _sync_manager_paths()
    search_q = (q or "").strip()
    is_refresh = (refresh or "").lower() in ("1", "true", "yes")
    data = list_local_maps(
        server_root=SERVER_ROOT,
        app_base_dir=BASE_DIR,
        meta_store=meta_store,
        search_query=search_q,
        force_refresh=is_refresh,
    )
    task_snapshot = task_manager.list_tasks()
    if is_refresh:
        activity_store.record(
            kind="reload",
            status="info",
            extra={"count": int((data.get("summary") or {}).get("total_count") or 0)},
        )
    data["task_counts"] = task_snapshot["counts"]
    data["activities"] = activity_store.sync_and_list(tasks=task_snapshot["tasks"], limit=40)
    data["upload_config"] = {
        "chunk_size": DEFAULT_CHUNK_SIZE,
        "allowed_extensions": sorted(ALLOWED_PACKAGE_EXTS),
    }
    return data


@router.post("/api/maps/rename")
def api_rename_local_map(payload: MapRenameRequest):
    _sync_manager_paths()
    rel_path = payload.path
    new_name = payload.new_name
    script_args = ["rename_map", str(rel_path or ""), str(new_name or "")]

    try:
        res = rename_local_map(
            server_root=SERVER_ROOT,
            rel_path=rel_path,
            new_name_raw=new_name,
            meta_store=meta_store,
        )
        activity_store.update_renamed_path(res["old_path"], res["new_path"])
        activity_store.record(
            kind="rename",
            status="success",
            target_path=res["new_path"],
            target_name=res["new_name"],
            extra={
                "old_name": os.path.basename(res["old_path"]),
                "new_name": res["new_name"],
            },
        )
        logger.log_script_execution(script_args, True, f"old={res['old_path']} -> new={res['new_path']}")
        logger.log_api_call("/api/maps/rename", "POST", {"path": rel_path, "new_name": new_name}, "success")
        return {
            "success": True,
            **res,
            "message": f"地图已重命名为 '{res['new_name']}'",
        }
    except FileNotFoundError as exc:
        logger.log_script_execution(script_args, False, error_message=str(exc))
        logger.log_api_call("/api/maps/rename", "POST", {"path": rel_path, "new_name": new_name}, "failed", str(exc))
        raise ApiError(str(exc), status_code=404)
    except (ValueError, FileExistsError) as exc:
        logger.log_script_execution(script_args, False, error_message=str(exc))
        logger.log_api_call("/api/maps/rename", "POST", {"path": rel_path, "new_name": new_name}, "failed", str(exc))
        raise ApiError(str(exc), status_code=400)
    except Exception as exc:
        logger.log_script_execution(script_args, False, error_message=str(exc))
        logger.log_api_call("/api/maps/rename", "POST", {"path": rel_path, "new_name": new_name}, "failed", str(exc))
        raise ApiError(f"重命名失败: {exc}", status_code=500)


@router.post("/api/maps/delete")
def api_delete_local_maps(payload: MapDeleteRequest):
    _sync_manager_paths()
    paths = payload.resolved_paths()
    script_args = ["delete_maps", *(str(p) for p in (paths if isinstance(paths, list) else []))]

    try:
        res = delete_local_maps(
            server_root=SERVER_ROOT,
            rel_paths=paths,
            meta_store=meta_store,
        )
        if not res["deleted"] and res["failed"]:
            first_err = res["failed"][0].get("error", "删除失败")
            logger.log_script_execution(script_args, False, error_message=first_err)
            logger.log_api_call("/api/maps/delete", "POST", {"paths": paths}, "failed", first_err)
            raise ApiError(first_err, status_code=400, extra=res)

        deleted_list = res.get("deleted") or []
        activity_store.record(
            kind="delete",
            status="danger",
            target_name=os.path.basename(deleted_list[0]) if len(deleted_list) == 1 else "",
            extra={
                "count": len(deleted_list),
                "freed_human": res.get("freed_human", ""),
                "names": [os.path.basename(x) for x in deleted_list[:3]],
            },
        )
        logger.log_script_execution(
            script_args,
            True,
            f"deleted={len(res['deleted'])}, failed={len(res['failed'])}, freed={res['freed_human']}",
        )
        logger.log_api_call(
            "/api/maps/delete",
            "POST",
            {"deleted_count": len(res["deleted"]), "failed_count": len(res["failed"])},
            "success",
        )
        return {
            "success": True,
            "message": f"成功删除 {len(res['deleted'])} 个地图包（释放 {res['freed_human']}）",
            **res,
        }
    except ApiError:
        raise
    except ValueError as exc:
        logger.log_script_execution(script_args, False, error_message=str(exc))
        logger.log_api_call("/api/maps/delete", "POST", {"paths": paths}, "failed", str(exc))
        raise ApiError(str(exc), status_code=400)
    except Exception as exc:
        logger.log_script_execution(script_args, False, error_message=str(exc))
        logger.log_api_call("/api/maps/delete", "POST", {"paths": paths}, "failed", str(exc))
        raise ApiError(f"删除地图失败: {exc}", status_code=500)


# ==================== 多格式 5 MiB 分片并发续传 API ====================


@router.post("/api/maps/upload/init")
def api_upload_init(payload: MapUploadInitRequest):
    _sync_manager_paths()
    try:
        session_info = upload_manager.init_upload(
            filename=payload.filename,
            file_size=payload.file_size,
            fingerprint=payload.fingerprint,
            chunk_size=payload.chunk_size,
            overwrite=bool(payload.overwrite),
        )
        logger.log_api_call(
            "/api/maps/upload/init",
            "POST",
            {
                "filename": session_info["filename"],
                "file_size": session_info["file_size"],
                "resumed": session_info["resumed"],
            },
            "success",
        )
        return {"success": True, **session_info}
    except ValueError as exc:
        raise ApiError(str(exc), status_code=400)
    except Exception as exc:
        logger.log_api_call("/api/maps/upload/init", "POST", {"filename": payload.filename}, "failed", str(exc))
        raise ApiError(f"初始化分片上传失败: {exc}", status_code=500)


@router.get("/api/maps/upload/status/{upload_id}")
def api_upload_status(upload_id: str):
    _sync_manager_paths()
    try:
        info = upload_manager.get_status(upload_id)
        return {"success": True, **info}
    except ValueError as exc:
        raise ApiError(str(exc), status_code=400)
    except FileNotFoundError as exc:
        raise ApiError(str(exc), status_code=404)


@router.post("/api/maps/upload/chunk")
async def api_upload_chunk(request: Request):
    _sync_manager_paths()
    content_type = (request.headers.get("content-type") or "").lower()
    qp = request.query_params

    if content_type.startswith("multipart/form-data"):
        form = await request.form()
        upload_id = str(form.get("upload_id") or qp.get("upload_id") or "")
        raw_idx = (
            form.get("chunk_index")
            or form.get("index")
            or qp.get("chunk_index")
            or qp.get("index")
        )
        sha256 = str(form.get("sha256") or qp.get("sha256") or "")
        file_obj = form.get("chunk") or form.get("file")
        if not isinstance(file_obj, StarletteUploadFile):
            raise ApiError("缺少分片数据 (chunk)", status_code=400)
        data_source = file_obj.file
    else:
        upload_id = str(
            qp.get("upload_id")
            or request.headers.get("x-upload-id")
            or ""
        )
        raw_idx = (
            qp.get("chunk_index")
            or qp.get("index")
            or request.headers.get("x-chunk-index")
        )
        sha256 = str(
            qp.get("sha256")
            or request.headers.get("x-chunk-sha256")
            or ""
        )
        data_source = await request.body()

    if not upload_id:
        raise ApiError("缺少 upload_id 参数", status_code=400)
    try:
        chunk_index = int(str(raw_idx))
    except (TypeError, ValueError):
        raise ApiError("无效的分片索引 (chunk_index)", status_code=400)

    try:
        res = await run_in_threadpool(
            upload_manager.save_chunk,
            upload_id=upload_id.strip(),
            chunk_index=chunk_index,
            stream_or_bytes=data_source,
            expected_sha256=sha256,
        )
        return {"success": True, **res}
    except FileNotFoundError as exc:
        raise ApiError(str(exc), status_code=404)
    except ValueError as exc:
        raise ApiError(str(exc), status_code=400)
    except Exception as exc:
        raise ApiError(f"保存分片失败: {exc}", status_code=500)


@router.post("/api/maps/upload/complete")
def api_upload_complete(payload: MapUploadCompleteRequest):
    _sync_manager_paths()
    upload_id = str(payload.upload_id)
    overwrite = payload.overwrite

    try:
        res = upload_manager.complete_upload(
            upload_id=upload_id,
            overwrite=bool(overwrite) if overwrite is not None else None,
        )
        if not res.get("complete"):
            raise ApiError(
                f"尚有 {len(res['missing_chunks'])} 个分片未完成上传",
                status_code=400,
                extra=res,
            )

        installed = res.get("installed_files") or []
        first_file = installed[0] if installed else {}
        activity_store.record(
            kind="upload",
            status="success",
            target_path=first_file.get("rel_path", ""),
            target_name=(
                first_file.get("filename")
                if len(installed) == 1
                else (res.get("filename") or first_file.get("filename", ""))
            ),
            extra={"count": len(installed)},
        )
        logger.log_api_call(
            "/api/maps/upload/complete",
            "POST",
            {
                "filename": res.get("filename"),
                "installed_files": [f["filename"] for f in installed],
            },
            "success",
        )
        return {
            "success": True,
            **res,
            "message": f"成功上传并安装 {len(installed)} 个地图文件",
        }
    except ApiError:
        raise
    except FileNotFoundError as exc:
        raise ApiError(str(exc), status_code=404)
    except (ValueError, RuntimeError) as exc:
        logger.log_api_call("/api/maps/upload/complete", "POST", {"upload_id": upload_id}, "failed", str(exc))
        raise ApiError(str(exc), status_code=400)
    except Exception as exc:
        logger.log_api_call("/api/maps/upload/complete", "POST", {"upload_id": upload_id}, "failed", str(exc))
        raise ApiError(f"合并或解压地图包失败: {exc}", status_code=500)


@router.delete("/api/maps/upload/{upload_id}")
def api_upload_abort(upload_id: str):
    _sync_manager_paths()
    try:
        removed = upload_manager.abort_upload(upload_id)
        return {"success": True, "removed": removed}
    except ValueError as exc:
        raise ApiError(str(exc), status_code=400)


# ==================== 地图下载与解析任务队列 API ====================


@router.post("/api/maps/parse")
def api_parse_map_sources(payload: MapParseRequest):
    _sync_manager_paths()
    try:
        parsed = preview_parse_inputs(payload.resolved_input())
        return {"success": True, **parsed}
    except Exception as exc:
        raise ApiError(f"解析失败: {exc}", status_code=500)


@router.get("/api/maps/tasks")
def api_list_download_tasks():
    _sync_manager_paths()
    snapshot = task_manager.list_tasks()
    return {"success": True, **snapshot}


@router.get("/api/maps/tasks/{task_id}")
def api_get_download_task(task_id: str):
    _sync_manager_paths()
    task = task_manager.get_task(task_id)
    if not task:
        raise ApiError("任务不存在", status_code=404)
    return {"success": True, "task": task}


@router.post("/api/maps/tasks")
def api_create_download_tasks(payload: MapTaskCreateRequest):
    _sync_manager_paths()
    raw_input = payload.resolved_input()
    pre_items = payload.items
    overwrite = bool(payload.overwrite)

    try:
        res = task_manager.enqueue_inputs(
            raw_input=raw_input,
            pre_parsed_items=pre_items if isinstance(pre_items, list) else None,
            overwrite=overwrite,
        )
        created = res["tasks"]
        errors = res["errors"]
        if not created and errors:
            raise ApiError(
                str(errors[0]["error"]),
                status_code=400,
                extra={"errors": errors},
            )

        logger.log_api_call(
            "/api/maps/tasks",
            "POST",
            {"created_count": len(created), "error_count": len(errors)},
            "success",
        )
        return JSONResponse(
            status_code=201,
            content={
                "success": True,
                "tasks": created,
                "errors": errors,
                "message": f"已将 {len(created)} 个下载任务加入后台队列",
            },
        )
    except ApiError:
        raise
    except ValueError as exc:
        raise ApiError(str(exc), status_code=400)
    except Exception as exc:
        logger.log_api_call("/api/maps/tasks", "POST", {}, "failed", str(exc))
        raise ApiError(f"创建下载任务失败: {exc}", status_code=500)


@router.post("/api/maps/tasks/{task_id}/cancel")
def api_cancel_download_task(task_id: str):
    _sync_manager_paths()
    try:
        task = task_manager.cancel_task(task_id)
        logger.log_api_call(f"/api/maps/tasks/{task_id}/cancel", "POST", {}, "success")
        return {"success": True, "task": task, "message": "已发送取消指令"}
    except FileNotFoundError as exc:
        raise ApiError(str(exc), status_code=404)
    except ValueError as exc:
        raise ApiError(str(exc), status_code=400)


@router.post("/api/maps/tasks/{task_id}/retry")
def api_retry_download_task(task_id: str):
    _sync_manager_paths()
    try:
        task = task_manager.retry_task(task_id)
        logger.log_api_call(f"/api/maps/tasks/{task_id}/retry", "POST", {}, "success")
        return {"success": True, "task": task, "message": "任务已重新加入下载队列"}
    except FileNotFoundError as exc:
        raise ApiError(str(exc), status_code=404)
    except ValueError as exc:
        raise ApiError(str(exc), status_code=400)


@router.delete("/api/maps/tasks/{task_id}")
def api_delete_download_task(task_id: str):
    _sync_manager_paths()
    try:
        existed = task_manager.delete_task(task_id)
        if not existed:
            raise ApiError("任务不存在", status_code=404)
        return {"success": True, "message": "任务记录已移除"}
    except ApiError:
        raise
    except ValueError as exc:
        raise ApiError(str(exc), status_code=400)


@router.post("/api/maps/tasks/clear")
def api_clear_download_tasks(
    payload: Optional[MapTaskClearRequest] = Body(default=None),
):
    _sync_manager_paths()
    scope = str((payload.scope if payload is not None else "finished") or "finished").strip().lower()
    if scope not in ("completed", "finished"):
        scope = "finished"
    removed_count = task_manager.clear_finished_tasks(scope=scope)
    return {
        "success": True,
        "removed_count": removed_count,
        "message": f"已清理 {removed_count} 条已结束任务记录",
    }
