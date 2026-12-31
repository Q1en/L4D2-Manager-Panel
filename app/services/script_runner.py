import asyncio
import os
import subprocess
from typing import AsyncIterator, Dict, List, Optional, Tuple

APP_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_SCRIPT_PATH = os.path.join(APP_BASE_DIR, 'L4D2_Manager_API.sh')


def _get_logger():
    try:
        from core.logger import logger
        return logger
    except ImportError:
        class _NoopLogger:
            def log_script_execution(self, *args, **kwargs):
                pass

            def log_api_call(self, *args, **kwargs):
                pass

        return _NoopLogger()


def run_script(
    args: List[str],
    payload_stdin: Optional[str] = None,
    extra_env: Optional[Dict[str, str]] = None,
    log_execution: bool = True,
    script_path: Optional[str] = None,
) -> Dict[str, object]:
    """同步执行 L4D2_Manager_API.sh 子命令并返回统一结果字典。"""
    target_script = script_path or DEFAULT_SCRIPT_PATH
    command = ['bash', target_script] + list(args)
    audit_logger = _get_logger()

    try:
        if not os.path.exists(target_script):
            raise FileNotFoundError(f"脚本文件不存在: {target_script}")

        process_input = str(payload_stdin) if payload_stdin is not None else None
        env = os.environ.copy()
        if extra_env:
            env.update({k: str(v) for k, v in extra_env.items() if v is not None})

        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            input=process_input,
            env=env,
        )

        if result.returncode != 0:
            error_message = result.stderr or result.stdout or "未知脚本错误"
            audit_logger.log_script_execution(args, False, error_message=error_message)
            return {"success": False, "message": error_message.strip()}

        if log_execution:
            audit_logger.log_script_execution(args, True, result.stdout)
        return {"success": True, "output": result.stdout.strip()}

    except (subprocess.CalledProcessError, FileNotFoundError, Exception) as exc:
        error_message = f"执行脚本时发生内部错误: {str(exc)}"
        audit_logger.log_script_execution(args, False, error_message=error_message)
        return {"success": False, "message": error_message}


async def create_script_stream_process(
    args: List[str],
    extra_env: Optional[Dict[str, str]] = None,
    script_path: Optional[str] = None,
) -> asyncio.subprocess.Process:
    """创建异步流式脚本子进程（供 deploy_server SSE 使用）。"""
    target_script = script_path or DEFAULT_SCRIPT_PATH
    env = os.environ.copy()
    if extra_env:
        env.update({k: str(v) for k, v in extra_env.items() if v is not None})
    return await asyncio.create_subprocess_exec(
        'bash',
        target_script,
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        env=env,
    )


async def iter_process_lines(proc: asyncio.subprocess.Process) -> AsyncIterator[str]:
    """异步逐行读取子进程合并输出（UTF-8 容错解码）。"""
    if proc.stdout is None:
        return
    while True:
        raw_line = await proc.stdout.readline()
        if not raw_line:
            break
        yield raw_line.decode('utf-8', errors='replace')
