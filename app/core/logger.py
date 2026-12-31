import json
import logging
from logging.handlers import RotatingFileHandler
import os
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional

from core.context import current_request

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_LOG_FILE = os.path.join(BASE_DIR, "logs", "server_operations.jsonl")
DEFAULT_MAX_BYTES = 5 * 1024 * 1024  # 单文件 5 MB
DEFAULT_BACKUP_COUNT = 3             # 最多保留 3 个轮转备份
DEFAULT_OUTPUT_PREVIEW_LIMIT = 4000


class L4D2Logger:
    """L4D2 服务器管理面板结构化审计日志记录器（基于标准库 logging + JSONL 轮转文件）。"""

    def __init__(
        self,
        log_file_path: Optional[str] = None,
        max_bytes: int = DEFAULT_MAX_BYTES,
        backup_count: int = DEFAULT_BACKUP_COUNT,
        output_preview_limit: int = DEFAULT_OUTPUT_PREVIEW_LIMIT,
    ):
        self._log_file_path = os.path.abspath(log_file_path or DEFAULT_LOG_FILE)
        self.max_bytes = max(64 * 1024, int(max_bytes))
        self.backup_count = max(0, int(backup_count))
        self.output_preview_limit = max(200, int(output_preview_limit))
        self._lock = threading.RLock()

        self._ensure_log_directory()
        self._logger_name = f"l4d2.audit.{id(self)}"
        self._py_logger = logging.getLogger(self._logger_name)
        self._py_logger.setLevel(logging.INFO)
        self._py_logger.propagate = False
        self._handler = self._build_handler()
        self._attach_handler(self._handler)

    @property
    def log_file_path(self) -> str:
        return self._log_file_path

    @log_file_path.setter
    def log_file_path(self, new_path: str) -> None:
        self.configure(log_file_path=new_path)

    def configure(self, log_file_path: Optional[str] = None) -> None:
        if not log_file_path:
            return
        resolved = os.path.abspath(log_file_path)
        with self._lock:
            if resolved == self._log_file_path:
                return
            self._log_file_path = resolved
            self._ensure_log_directory()
            self._handler = self._build_handler()
            self._attach_handler(self._handler)

    def _ensure_log_directory(self) -> None:
        log_dir = os.path.dirname(self._log_file_path)
        if log_dir and not os.path.exists(log_dir):
            os.makedirs(log_dir, exist_ok=True)

    def _build_handler(self) -> RotatingFileHandler:
        handler = RotatingFileHandler(
            filename=self._log_file_path,
            mode="a",
            maxBytes=self.max_bytes,
            backupCount=self.backup_count,
            encoding="utf-8",
            delay=True,
        )
        handler.setFormatter(logging.Formatter("%(message)s"))
        handler.handleError = lambda record: None
        return handler

    def _attach_handler(self, handler: RotatingFileHandler) -> None:
        for existing in list(self._py_logger.handlers):
            self._py_logger.removeHandler(existing)
            try:
                existing.close()
            except Exception:
                pass
        self._py_logger.addHandler(handler)

    def _get_user_info(self) -> Dict[str, Any]:
        """从 ContextVar 获取当前请求用户信息（安全兼容非请求上下文与后台线程）。"""
        req = current_request.get()
        if req is None:
            return {
                "ip_address": "system",
                "user_agent": "background",
                "logged_in": False,
            }
        forwarded = (req.headers.get("x-forwarded-for") or "").split(",")[0].strip()
        client_host = req.client.host if req.client else None
        ip_address = forwarded or client_host or "unknown"
        logged_in = False
        session_obj = req.scope.get("session")
        if isinstance(session_obj, dict):
            logged_in = bool(session_obj.get("logged_in", False))
        return {
            "ip_address": ip_address,
            "user_agent": req.headers.get("user-agent", "unknown"),
            "logged_in": logged_in,
        }

    def _create_log_entry(
        self,
        action: str,
        details: Dict[str, Any],
        status: str = "success",
        error_message: Optional[str] = None,
    ) -> Dict[str, Any]:
        log_entry: Dict[str, Any] = {
            "timestamp": datetime.now().isoformat(),
            "action": action,
            "status": status,
            "details": details if details is not None else {},
            "user_info": self._get_user_info(),
        }
        if error_message:
            log_entry["error_message"] = str(error_message)
        return log_entry

    def _write_log(self, log_entry: Dict[str, Any]) -> None:
        try:
            line = json.dumps(log_entry, ensure_ascii=False, separators=(",", ":"), default=str)
            with self._lock:
                self._ensure_log_directory()
                self._py_logger.info(line)
        except Exception as exc:
            print(f"日志写入失败: {exc}")

    def _iter_log_files_newest_first(self) -> List[str]:
        files: List[str] = []
        if os.path.exists(self._log_file_path):
            files.append(self._log_file_path)
        for idx in range(1, self.backup_count + 1):
            rotated = f"{self._log_file_path}.{idx}"
            if os.path.exists(rotated):
                files.append(rotated)
        return files

    def log_action(
        self,
        action: str,
        details: Dict[str, Any],
        status: str = "success",
        error_message: Optional[str] = None,
    ) -> None:
        log_entry = self._create_log_entry(action, details, status, error_message)
        self._write_log(log_entry)

    def log_login_attempt(self, username: str, success: bool, ip_address: Optional[str] = None) -> None:
        resolved_ip = ip_address or self._get_user_info().get("ip_address", "unknown")
        details = {
            "username": username,
            "ip_address": resolved_ip,
        }
        status = "success" if success else "failed"
        error_message = None if success else "用户名或密码错误"
        self.log_action("login_attempt", details, status, error_message)

    def log_logout(self) -> None:
        self.log_action("logout", {})

    def log_api_call(
        self,
        endpoint: str,
        method: str,
        params: Optional[Dict[str, Any]] = None,
        response_status: str = "success",
        error_message: Optional[str] = None,
    ) -> None:
        details = {
            "endpoint": endpoint,
            "method": method,
            "params": params or {},
        }
        self.log_action("api_call", details, response_status, error_message)

    def log_script_execution(
        self,
        script_args: list,
        success: bool,
        output: Optional[str] = None,
        error_message: Optional[str] = None,
    ) -> None:
        output_preview = None
        output_truncated = False
        if output is not None:
            output_str = str(output)
            if len(output_str) > self.output_preview_limit:
                output_preview = (
                    output_str[: self.output_preview_limit]
                    + f"\n... [输出已截断，共 {len(output_str)} 字符]"
                )
                output_truncated = True
            else:
                output_preview = output_str

        details: Dict[str, Any] = {
            "script_args": list(script_args) if script_args is not None else [],
            "output_preview": output_preview,
        }
        if output_truncated:
            details["output_truncated"] = True

        status = "success" if success else "failed"
        self.log_action("script_execution", details, status, error_message)

    def get_logs(self, limit: int = 100, action_filter: Optional[str] = None) -> List[Dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 5000))
        results: List[Dict[str, Any]] = []

        try:
            with self._lock:
                if self._handler.stream:
                    self._handler.flush()
                log_files = self._iter_log_files_newest_first()
                for file_path in log_files:
                    try:
                        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                            lines = f.readlines()
                    except FileNotFoundError:
                        continue

                    for raw_line in reversed(lines):
                        line = raw_line.strip()
                        if not line:
                            continue
                        try:
                            entry = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        if not isinstance(entry, dict):
                            continue
                        if action_filter and entry.get("action") != action_filter:
                            continue
                        results.append(entry)
                        if len(results) >= safe_limit:
                            return results
            return results
        except Exception as exc:
            print(f"读取日志失败: {exc}")
            return results

    def clear_logs(self) -> None:
        try:
            with self._lock:
                self._handler.close()
                for file_path in self._iter_log_files_newest_first():
                    try:
                        os.remove(file_path)
                    except FileNotFoundError:
                        pass
                self._handler = self._build_handler()
                self._attach_handler(self._handler)
                self.log_action("clear_logs", {"message": "日志已清空"})
        except Exception as exc:
            print(f"清空日志失败: {exc}")
            raise


logger = L4D2Logger()
