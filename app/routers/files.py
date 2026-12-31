import json
import os
import shutil
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import PlainTextResponse

from core import config
from core.exceptions import ApiError
from core.logger import logger
from core.security import require_api_auth
from schemas.files import (
    FileListRequest,
    FileMoveRequest,
    FilePathRequest,
    FileRenameRequest,
    FileSaveContentRequest,
)
from services import console_state
from services.script_runner import run_script

router = APIRouter(dependencies=[Depends(require_api_auth)], tags=["files"])


def _effective_server_root() -> str:
    return console_state.SERVER_ROOT or os.getenv("SERVER_ROOT", config.SERVER_ROOT)


def _script_env() -> Dict[str, str]:
    return {
        "SERVER_ROOT": _effective_server_root(),
        "STEAMCMD_DIR": os.getenv("STEAMCMD_DIR", config.STEAMCMD_DIR),
    }


@router.post("/api/files/list")
def api_list_files(payload: FileListRequest):
    path = payload.path or ""
    logger.log_api_call("/api/files/list", "POST", {"path": path})
    result = run_script(["list_files", path], extra_env=_script_env(), script_path=config.SCRIPT_PATH)
    if not result["success"]:
        raise ApiError(str(result["message"]), status_code=500)
    try:
        return json.loads(str(result["output"]))
    except json.JSONDecodeError:
        raise ApiError(f"无法解析文件列表: {result['output']}", status_code=500)


@router.post("/api/files/get_content")
def api_get_file_content(payload: FilePathRequest):
    path = str(payload.path)
    logger.log_api_call("/api/files/get_content", "POST", {"path": path})
    result = run_script(["get_file_content", path], extra_env=_script_env(), script_path=config.SCRIPT_PATH)
    if result["success"]:
        return PlainTextResponse(content=str(result["output"]), status_code=200)
    return PlainTextResponse(
        content=f"读取文件失败: {result['message']}",
        status_code=500,
    )


@router.post("/api/files/save_content")
def api_save_file_content(payload: FileSaveContentRequest):
    path = str(payload.path)
    logger.log_api_call("/api/files/save_content", "POST", {"path": path})
    return run_script(
        ["save_file_content", path],
        payload_stdin=payload.content,
        extra_env=_script_env(),
        script_path=config.SCRIPT_PATH,
    )


@router.post("/api/files/delete")
def api_delete_path(payload: FilePathRequest):
    path = str(payload.path)
    logger.log_api_call("/api/files/delete", "POST", {"path": path})
    return run_script(["delete_path", path], extra_env=_script_env(), script_path=config.SCRIPT_PATH)


@router.post("/api/files/rename")
def api_rename_path(payload: FileRenameRequest):
    path = str(payload.path)
    new_name = str(payload.new_name)
    api_params = {"path": path, "new_name": new_name}
    logger.log_api_call("/api/files/rename", "POST", api_params)
    result = run_script(["rename_path", path, new_name], extra_env=_script_env(), script_path=config.SCRIPT_PATH)
    if result["success"]:
        return {"success": True, "message": result.get("output", "重命名成功")}

    err_msg = str(result["message"])
    logger.log_api_call("/api/files/rename", "POST", api_params, "failed", err_msg)
    raise ApiError(err_msg, status_code=400)


@router.post("/api/files/move")
def api_move_folder(payload: FileMoveRequest):
    source_path = str(payload.source_path)
    destination_path = str(payload.destination_path)
    api_params = {
        "source_path": source_path,
        "destination_path": destination_path,
    }
    logger.log_api_call("/api/files/move", "POST", api_params)
    result = run_script(
        ["move_path", source_path, destination_path],
        extra_env=_script_env(),
        script_path=config.SCRIPT_PATH,
    )
    if result["success"]:
        return {"success": True, "message": result.get("output", "文件夹移动成功")}

    err_msg = str(result["message"])
    logger.log_api_call("/api/files/move", "POST", api_params, "failed", err_msg)
    raise ApiError(err_msg, status_code=400)


@router.post("/api/files/create_folder")
def api_create_folder(payload: FilePathRequest):
    path = str(payload.path)
    logger.log_api_call("/api/files/create_folder", "POST", {"path": path})
    return run_script(["create_folder", path], extra_env=_script_env(), script_path=config.SCRIPT_PATH)


@router.post("/api/files/unzip")
def api_unzip_file(payload: FilePathRequest):
    path = str(payload.path)
    logger.log_api_call("/api/files/unzip", "POST", {"path": path})
    return run_script(["unzip_file", path], extra_env=_script_env(), script_path=config.SCRIPT_PATH)


@router.post("/api/files/upload")
def api_upload_file(
    files: Optional[List[UploadFile]] = File(default=None, alias="file"),
    path: str = Form(default=""),
):
    if not files:
        raise ApiError("没有文件部分", status_code=400)

    current_path = path or ""
    if current_path.startswith("plugin_dir"):
        base_dir = config.PLUGIN_SOURCE_DIR
        current_path = current_path.replace("plugin_dir", "", 1).lstrip("/")
    elif current_path.startswith("installer_dir"):
        base_dir = config.INSTALLER_DIR
        current_path = current_path.replace("installer_dir", "", 1).lstrip("/")
    else:
        base_dir = _effective_server_root()

    # 目录遍历安全防护
    if ".." in current_path or current_path.startswith("/"):
        raise ApiError("无效的上传目标路径", status_code=400)

    real_base = os.path.realpath(base_dir)
    uploaded_files_count = 0

    for upload in files:
        raw_filename = upload.filename or ""
        if not raw_filename or ".." in raw_filename:
            continue

        normalized_name = raw_filename.replace("\\", "/")
        parts = normalized_name.split("/")
        if any(not part or part in {".", ".."} for part in parts):
            continue

        safe_relative_path = os.path.join(*parts)
        destination_path = os.path.realpath(os.path.join(real_base, current_path, safe_relative_path))
        try:
            common = os.path.commonpath([real_base, destination_path])
        except ValueError:
            continue
        if common != real_base or destination_path == real_base:
            continue

        try:
            destination_folder = os.path.dirname(destination_path)
            os.makedirs(destination_folder, exist_ok=True)
            with open(destination_path, "wb") as out_fp:
                shutil.copyfileobj(upload.file, out_fp)
            uploaded_files_count += 1
            logger.log_api_call(
                "/api/files/upload",
                "POST",
                {"path": current_path, "filename": raw_filename},
            )
        except Exception as exc:
            logger.log_api_call(
                "/api/files/upload",
                "POST",
                {"path": current_path, "filename": raw_filename},
                "failed",
                str(exc),
            )
            raise ApiError(f"保存文件 '{raw_filename}' 时出错: {exc}", status_code=500)
        finally:
            try:
                upload.file.close()
            except Exception:
                pass

    if uploaded_files_count == 0:
        raise ApiError("没有成功上传的文件", status_code=400)

    return {"success": True, "message": f"成功上传 {uploaded_files_count} 个文件/文件夹"}
