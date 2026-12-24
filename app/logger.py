import json
import logging
from logging.handlers import RotatingFileHandler
import os
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional
from flask import has_request_context, request, session


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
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
        self.log_file_path = os.path.abspath(log_file_path or DEFAULT_LOG_FILE)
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

    def _ensure_log_directory(self):
        """确保日志目录存在。"""
        log_dir = os.path.dirname(self.log_file_path)
        if log_dir and not os.path.exists(log_dir):
            os.makedirs(log_dir, exist_ok=True)

    def _build_handler(self) -> RotatingFileHandler:
        handler = RotatingFileHandler(
            filename=self.log_file_path,
            mode="a",
            maxBytes=self.max_bytes,
            backupCount=self.backup_count,
            encoding="utf-8",
            delay=True,
        )
        handler.setFormatter(logging.Formatter("%(message)s"))
        return handler

    def _attach_handler(self, handler: RotatingFileHandler):
        for existing in list(self._py_logger.handlers):
            self._py_logger.removeHandler(existing)
            try:
                existing.close()
            except Exception:
                pass
        self._py_logger.addHandler(handler)

    def _get_user_info(self) -> Dict[str, Any]:
        """获取当前请求用户信息（安全兼容非请求上下文/后台线程）。"""
        if not has_request_context():
            return {
                "ip_address": "system",
                "user_agent": "background",
                "logged_in": False,
            }
        forwarded = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
        ip_address = forwarded or request.remote_addr or "unknown"
        return {
            "ip_address": ip_address,
            "user_agent": request.headers.get("User-Agent", "unknown"),
            "logged_in": bool(session.get("logged_in", False)),
        }

    def _create_log_entry(
        self,
        action: str,
        details: Dict[str, Any],
        status: str = "success",
        error_message: Optional[str] = None,
    ) -> Dict[str, Any]:
        """创建单条结构化审计日志条目。"""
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

    def _write_log(self, log_entry: Dict[str, Any]):
        """线程安全地以 JSONL 追加写入日志。"""
        try:
            line = json.dumps(log_entry, ensure_ascii=False, separators=(",", ":"), default=str)
            with self._lock:
                self._ensure_log_directory()
                self._py_logger.info(line)
        except Exception as e:
            print(f"日志写入失败: {e}")
            try:
                print(f"日志内容: {json.dumps(log_entry, ensure_ascii=False, default=str)}")
            except Exception:
                pass

    def _iter_log_files_newest_first(self) -> List[str]:
        """按最新到最旧顺序返回当前存在的日志文件及轮转备份列表。"""
        files: List[str] = []
        if os.path.exists(self.log_file_path):
            files.append(self.log_file_path)
        for idx in range(1, self.backup_count + 1):
            rotated = f"{self.log_file_path}.{idx}"
            if os.path.exists(rotated):
                files.append(rotated)
        return files

    def log_action(
        self,
        action: str,
        details: Dict[str, Any],
        status: str = "success",
        error_message: Optional[str] = None,
    ):
        """记录操作日志。"""
        log_entry = self._create_log_entry(action, details, status, error_message)
        self._write_log(log_entry)

    def log_login_attempt(self, username: str, success: bool, ip_address: Optional[str] = None):
        """记录登录尝试。"""
        resolved_ip = ip_address
        if not resolved_ip:
            resolved_ip = self._get_user_info().get("ip_address", "unknown")
        details = {
            "username": username,
            "ip_address": resolved_ip,
        }
        status = "success" if success else "failed"
        error_message = None if success else "用户名或密码错误"
        self.log_action("login_attempt", details, status, error_message)

    def log_logout(self):
        """记录登出。"""
        self.log_action("logout", {})

    def log_api_call(
        self,
        endpoint: str,
        method: str,
        params: Optional[Dict[str, Any]] = None,
        response_status: str = "success",
        error_message: Optional[str] = None,
    ):
        """记录 API 调用。"""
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
    ):
        """记录脚本执行。"""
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
        """按时间倒序获取日志记录（跨轮转文件读取，满足条数即早停）。"""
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
        except Exception as e:
            print(f"读取日志失败: {e}")
            return results

    def clear_logs(self):
        """清空当前日志及所有轮转备份文件，并记录清空操作。"""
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
        except Exception as e:
            print(f"清空日志失败: {e}")
            raise


# 全局日志实例
logger = L4D2Logger()
