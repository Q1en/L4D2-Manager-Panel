import asyncio
import atexit
from collections import deque
import errno
import fcntl
import os
import pty
import queue
import re
import select
import shlex
import signal
import struct
import subprocess
import termios
import threading
import time
from typing import Dict, List, Optional, Set, Tuple, Union


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_SERVER_ROOT = os.getenv('SERVER_ROOT', '/home/steam/l4d2server')
DEFAULT_LOGS_DIR = os.path.join(BASE_DIR, 'logs')

_ANSI_RE = re.compile(r'\x1b(?:\[[0-9;?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])')
_CTRL_RE = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')
_VALID_KEY_RE = re.compile(r'^[^\s/\\\x00-\x1f\x7f]+$')


def clean_console_bytes(raw_bytes: bytes) -> List[str]:
    """清洗终端 ANSI 转义序列、控制字符并处理回车覆写，返回非空控制台文本行列表。"""
    if not raw_bytes:
        return []
    text = raw_bytes.decode('utf-8', errors='replace')
    text = _ANSI_RE.sub('', text)
    text = text.replace('\r\n', '\n')
    lines: List[str] = []
    for raw_line in text.split('\n'):
        if '\r' in raw_line:
            segments = [seg for seg in raw_line.split('\r') if seg.strip()]
            raw_line = segments[-1] if segments else ''
        cleaned = _CTRL_RE.sub('', raw_line).rstrip()
        if cleaned:
            lines.append(cleaned)
    return lines


def _safe_utf8_prefix_len(buf: bytearray) -> int:
    """计算缓冲区中不截断末尾未完成 UTF-8 多字节序列的安全字节长度。"""
    n = len(buf)
    if n == 0:
        return 0
    check_limit = min(4, n)
    idx = n - 1
    while idx >= n - check_limit:
        b = buf[idx]
        if (b & 0x80) == 0:
            return n
        if (b & 0xC0) == 0xC0:
            if (b & 0xE0) == 0xC0:
                expected = 2
            elif (b & 0xF0) == 0xE0:
                expected = 3
            elif (b & 0xF8) == 0xF0:
                expected = 4
            else:
                return n
            actual = n - idx
            return n if actual >= expected else idx
        idx -= 1
    return n


def parse_extra_params(extra_params: Optional[str]) -> List[str]:
    """使用 shlex.split 安全拆分额外启动参数，捕获未闭合引号等语法异常并返回友好报错。"""
    raw = str(extra_params or '').strip()
    if not raw:
        return []
    try:
        return shlex.split(raw)
    except ValueError as exc:
        raise ValueError(f"额外启动参数解析失败（请检查引号或转义字符是否闭合）: {exc}") from exc


def _clean_arg_value(val: Optional[str], default: str) -> str:
    if val is None:
        return default
    cleaned = re.sub(r'[\r\n\x00]+', ' ', str(val)).strip()
    return cleaned if cleaned else default


def build_srcds_argv(config: Dict) -> List[str]:
    """
    以 list[str] 数组形式构造 ./srcds_run 启动参数（shell=False），彻底解决空格拆词与 Shell 注入问题。
    格式:
    ['./srcds_run', '-console', '-game', 'left4dead2', '-port', port,
     '+maxplayers', maxplayers, ...mode_args..., '+map', start_map,
     '+hostname', hostname, ...extra_args]
    """
    cfg = config or {}
    port = _clean_arg_value(cfg.get('port'), '27015')
    maxplayers = _clean_arg_value(cfg.get('maxplayers'), '8')
    start_map = _clean_arg_value(cfg.get('map'), 'c1m1_hotel')
    hostname = _clean_arg_value(cfg.get('hostname') or cfg.get('name'), 'L4D2 Server')
    gamemode = _clean_arg_value(cfg.get('gamemode'), '') if cfg.get('gamemode') else ''
    extra_args = parse_extra_params(cfg.get('extra_params'))

    mode_args: List[str] = []
    if gamemode:
        has_sv_gametypes = any(
            arg.lower().lstrip('+-').split('=', 1)[0] == 'sv_gametypes'
            for arg in extra_args
        )
        if not has_sv_gametypes:
            mode_args.extend(['+sv_gametypes', gamemode])
        has_mp_gamemode = any(
            arg.lower().lstrip('+-').split('=', 1)[0] == 'mp_gamemode'
            for arg in extra_args
        )
        if not has_mp_gamemode:
            mode_args.extend(['+mp_gamemode', gamemode])

    return [
        './srcds_run',
        '-console',
        '-game', 'left4dead2',
        '-port', port,
        '+maxplayers', maxplayers,
        *mode_args,
        '+map', start_map,
        '+hostname', hostname,
        *extra_args,
    ]


def _pgid_alive(pgid: int) -> bool:
    """检查指定进程组中是否仍有存活进程。"""
    if pgid <= 0:
        return False
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


class LogEntry:
    """内存环形缓冲中的单行控制台日志条目。"""
    __slots__ = ('seq', 'start_offset', 'end_offset', 'text')

    def __init__(self, seq: int, start_offset: int, end_offset: int, text: str):
        self.seq = seq
        self.start_offset = start_offset
        self.end_offset = end_offset
        self.text = text


class SseSubscriber:
    """单个前端 SSE 连接的事件订阅队列。"""

    def __init__(self, maxsize: int = 512):
        self._queue: "queue.Queue[Optional[Dict]]" = queue.Queue(maxsize=maxsize)
        self.closed = False

    def push(self, event: Dict) -> None:
        if self.closed:
            return
        try:
            self._queue.put_nowait(event)
        except queue.Full:
            # 慢客户端队列满时丢弃最旧一条待发消息，确保后台 PTY 读线程绝不阻塞
            try:
                self._queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self._queue.put_nowait(event)
            except queue.Full:
                pass

    def get(self, timeout: float = 1.0) -> Optional[Dict]:
        if self.closed:
            return None
        return self._queue.get(timeout=timeout)

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            try:
                self._queue.put_nowait(None)
            except queue.Full:
                try:
                    self._queue.get_nowait()
                except queue.Empty:
                    pass
                try:
                    self._queue.put_nowait(None)
                except queue.Full:
                    pass


class AsyncSseSubscriber:
    """单个 FastAPI 异步 SSE 连接的事件订阅队列（由后台 PTY 读线程通过 loop.call_soon_threadsafe 零延迟唤醒）。"""

    def __init__(self, loop: asyncio.AbstractEventLoop, maxsize: int = 512):
        self._loop = loop
        self._queue: "asyncio.Queue[Optional[Dict]]" = asyncio.Queue(maxsize=maxsize)
        self.closed = False

    def _enqueue_on_loop(self, item: Optional[Dict]) -> None:
        if self.closed and item is not None:
            return
        try:
            self._queue.put_nowait(item)
        except asyncio.QueueFull:
            try:
                self._queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
            try:
                self._queue.put_nowait(item)
            except asyncio.QueueFull:
                pass

    def push(self, event: Dict) -> None:
        if self.closed:
            return
        try:
            self._loop.call_soon_threadsafe(self._enqueue_on_loop, event)
        except RuntimeError:
            self.closed = True

    async def get(self, timeout: float = 10.0) -> Optional[Dict]:
        if self.closed:
            return None
        return await asyncio.wait_for(self._queue.get(), timeout=timeout)

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            try:
                self._loop.call_soon_threadsafe(self._enqueue_on_loop, None)
            except RuntimeError:
                pass


class PtySession:
    """单个运行中 L4D2 实例的 PTY 会话与内存日志环形缓冲。"""

    def __init__(
        self,
        key: str,
        proc: subprocess.Popen,
        pgid: int,
        master_fd: int,
        log_path: str,
        log_fp,
        initial_offset: int,
        argv: List[str],
        ring_maxlen: int = 4000,
    ):
        self.key = key
        self.proc = proc
        self.pgid = pgid
        self.master_fd = master_fd
        self.log_path = log_path
        self.log_fp = log_fp
        self.argv = argv
        self.started_at = time.time()

        self.write_lock = threading.Lock()
        self.cond = threading.Condition(threading.Lock())

        self.ring_buffer: "deque[LogEntry]" = deque(maxlen=ring_maxlen)
        self.initial_offset = initial_offset
        self.emitted_offset = initial_offset
        self.disk_offset = initial_offset
        self.last_seq = 0
        self.eof_reached = False
        self.exit_code: Optional[int] = None

        self.exit_event = threading.Event()
        self.reader_thread: Optional[threading.Thread] = None


class PtyInstanceManager:
    """
    基于 Python 标准库的单例原生 PTY 进程管理器：
    - 为每个实例分配独立 PTY (pty.openpty) 与后台守护读线程
    - 实时双写：落盘 console_<key>.log (立即 flush) + 内存环形缓冲 + Condition 事件驱动唤醒
    - 数组传参启动 ./srcds_run (shell=False) 并基于进程组 (start_new_session + killpg) 彻底回收进程树
    """

    _instance: Optional["PtyInstanceManager"] = None
    _instance_lock = threading.Lock()

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            with cls._instance_lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(
        self,
        server_root: Optional[str] = None,
        logs_dir: Optional[str] = None,
        pty_rows: int = 30,
        pty_cols: int = 120,
        ring_maxlen: int = 4000,
    ):
        if getattr(self, '_initialized', False):
            if server_root is not None or logs_dir is not None:
                self.configure(server_root=server_root, logs_dir=logs_dir)
            return

        self.server_root = server_root or os.getenv('SERVER_ROOT', DEFAULT_SERVER_ROOT)
        self.logs_dir = logs_dir or DEFAULT_LOGS_DIR
        self.pty_rows = pty_rows
        self.pty_cols = pty_cols
        self.ring_maxlen = ring_maxlen

        self._lock = threading.RLock()
        self._sessions: Dict[str, PtySession] = {}
        self._last_exited: Dict[str, PtySession] = {}
        self._op_locks: Dict[str, threading.Lock] = {}

        self._sub_lock = threading.Lock()
        self._subscribers: Dict[str, Set[Union[SseSubscriber, AsyncSseSubscriber]]] = {}

        self._shutdown_lock = threading.Lock()
        self._hooks_registered = False
        self._register_shutdown_hooks()
        self._initialized = True

    def configure(
        self,
        server_root: Optional[str] = None,
        logs_dir: Optional[str] = None,
    ) -> None:
        """动态更新服务端根目录与日志目录（便于环境变量覆盖及自动化测试）。"""
        with self._lock:
            if server_root is not None:
                self.server_root = server_root
            if logs_dir is not None:
                self.logs_dir = logs_dir
            os.makedirs(self.logs_dir, exist_ok=True)

    def _register_shutdown_hooks(self) -> None:
        if self._hooks_registered:
            return
        self._hooks_registered = True
        atexit.register(self.shutdown_all)

        if threading.current_thread() is threading.main_thread():
            try:
                prev_handler = signal.getsignal(signal.SIGTERM)

                def _chained_sigterm(signum, frame):
                    self.shutdown_all(timeout=3.0)
                    if callable(prev_handler):
                        prev_handler(signum, frame)
                    elif prev_handler == signal.SIG_DFL:
                        signal.signal(signal.SIGTERM, signal.SIG_DFL)
                        os.kill(os.getpid(), signal.SIGTERM)

                signal.signal(signal.SIGTERM, _chained_sigterm)
            except (ValueError, OSError):
                pass

    def _validate_key(self, key: str) -> str:
        candidate = str(key or '').strip()
        if not candidate or '..' in candidate or not _VALID_KEY_RE.match(candidate):
            raise ValueError(f"非法的实例标识: '{key}'")
        return candidate

    def get_log_path(self, key: str) -> str:
        safe_key = self._validate_key(key)
        os.makedirs(self.logs_dir, exist_ok=True)
        real_logs = os.path.realpath(self.logs_dir)
        candidate = os.path.realpath(os.path.join(real_logs, f'console_{safe_key}.log'))
        if not candidate.startswith(real_logs + os.sep):
            raise ValueError("非法的实例日志路径")
        return candidate

    def _get_op_lock(self, key: str) -> threading.Lock:
        with self._lock:
            lock = self._op_locks.get(key)
            if lock is None:
                lock = threading.Lock()
                self._op_locks[key] = lock
            return lock

    def is_server_deployed(self, server_root: Optional[str] = None) -> bool:
        root = server_root or self.server_root
        return os.path.isfile(os.path.join(root, 'srcds_run'))

    # ==================== O(1) 运行状态查询 ====================

    def is_running(self, key: str) -> bool:
        """基于内存中 Popen.poll() is None 做 O(1) 判断，严禁派生外部子进程。"""
        with self._lock:
            session = self._sessions.get(key)
            return bool(session is not None and session.proc.poll() is None)

    def get_running_keys(self) -> Set[str]:
        """返回当前所有运行中实例的 key 集合（O(1) 内存态查询）。"""
        with self._lock:
            return {
                k for k, sess in list(self._sessions.items())
                if sess.proc.poll() is None
            }

    def get_pid(self, key: str) -> Optional[int]:
        with self._lock:
            session = self._sessions.get(key)
            if session is not None and session.proc.poll() is None:
                return session.proc.pid
            return None

    # ==================== PTY 配置与后台读线程 ====================

    def _configure_pty_slave(self, slave_fd: int) -> None:
        """设置 PTY 终端窗口尺寸 (TIOCSWINSZ) 并关闭内核输入回显 (ECHO)，规范化换行行为。"""
        try:
            winsize = struct.pack('HHHH', int(self.pty_rows), int(self.pty_cols), 0, 0)
            fcntl.ioctl(slave_fd, termios.TIOCSWINSZ, winsize)
        except OSError:
            pass

        try:
            attrs = termios.tcgetattr(slave_fd)
            attrs[0] |= termios.ICRNL
            attrs[0] &= ~(termios.IXON | termios.IXOFF)
            attrs[1] |= (termios.OPOST | termios.ONLCR)
            # 关闭输入回显，防止 send_command 写入的指令回显污染控制台日志或提前唤醒等待者
            attrs[3] &= ~(termios.ECHO | termios.ECHOE | termios.ECHOK | termios.ECHONL)
            termios.tcsetattr(slave_fd, termios.TCSANOW, attrs)
        except (termios.error, OSError):
            pass

    def _emit_cleaned_chunk(
        self,
        session: PtySession,
        raw_part: bytes,
        part_start: int,
        part_end: int,
        disk_offset: int,
    ) -> None:
        cleaned_lines = clean_console_bytes(raw_part)
        last_seq_now = 0

        with session.cond:
            session.disk_offset = max(session.disk_offset, disk_offset)
            session.emitted_offset = max(session.emitted_offset, part_end)
            for line in cleaned_lines:
                session.last_seq += 1
                entry = LogEntry(
                    seq=session.last_seq,
                    start_offset=part_start,
                    end_offset=part_end,
                    text=line,
                )
                session.ring_buffer.append(entry)
            last_seq_now = session.last_seq
            session.cond.notify_all()

        if cleaned_lines:
            self._broadcast_sse(session.key, {
                "type": "log",
                "lines": cleaned_lines,
                "start_offset": part_start,
                "log_offset": part_end,
                "seq": last_seq_now,
            })

    def _reader_loop(self, session: PtySession) -> None:
        """守护读线程：阻塞读取 master_fd，同步落盘并写入内存环形缓冲，即时唤醒等待者与 SSE。"""
        master_fd = session.master_fd
        pending_bytes = bytearray()
        pending_start_offset = session.initial_offset
        last_disk_offset = session.initial_offset

        try:
            while True:
                if pending_bytes:
                    try:
                        rlist, _, _ = select.select([master_fd], [], [], 0.12)
                    except (OSError, ValueError):
                        break
                    if not rlist:
                        flush_len = _safe_utf8_prefix_len(pending_bytes)
                        if flush_len > 0:
                            raw_part = bytes(pending_bytes[:flush_len])
                            del pending_bytes[:flush_len]
                            part_start = pending_start_offset
                            part_end = pending_start_offset + flush_len
                            pending_start_offset = part_end
                            self._emit_cleaned_chunk(
                                session, raw_part, part_start, part_end, last_disk_offset
                            )
                        continue

                try:
                    chunk = os.read(master_fd, 4096)
                except OSError as exc:
                    if exc.errno in (errno.EINTR, errno.EAGAIN, errno.EWOULDBLOCK):
                        continue
                    # 子进程全部关闭 slave_fd 时 Linux PTY 返回 EIO (errno 5)
                    break

                if not chunk:
                    break

                try:
                    session.log_fp.write(chunk)
                    session.log_fp.flush()
                    last_disk_offset = session.log_fp.tell()
                except OSError:
                    last_disk_offset += len(chunk)

                pending_bytes.extend(chunk)
                last_nl = pending_bytes.rfind(b'\n')
                if last_nl != -1:
                    consume_len = last_nl + 1
                    raw_complete = bytes(pending_bytes[:consume_len])
                    del pending_bytes[:consume_len]
                    part_start = pending_start_offset
                    part_end = pending_start_offset + consume_len
                    pending_start_offset = part_end
                    self._emit_cleaned_chunk(
                        session, raw_complete, part_start, part_end, last_disk_offset
                    )
                else:
                    with session.cond:
                        session.disk_offset = max(session.disk_offset, last_disk_offset)
        finally:
            if pending_bytes:
                raw_rest = bytes(pending_bytes)
                part_start = pending_start_offset
                part_end = pending_start_offset + len(raw_rest)
                pending_bytes.clear()
                self._emit_cleaned_chunk(
                    session, raw_rest, part_start, part_end, max(last_disk_offset, part_end)
                )

            # 线程安全关闭 master_fd，避免并发 send_command 误写重用后的 fd
            with session.write_lock:
                fd = session.master_fd
                session.master_fd = -1
                if fd >= 0:
                    try:
                        os.close(fd)
                    except OSError:
                        pass

            # 回收子进程防止僵尸进程
            rc: Optional[int] = None
            try:
                rc = session.proc.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                rc = session.proc.poll()
            except OSError:
                rc = session.proc.poll()

            try:
                session.log_fp.flush()
            except OSError:
                pass
            try:
                session.log_fp.close()
            except OSError:
                pass

            with self._lock:
                if self._sessions.get(session.key) is session:
                    self._sessions.pop(session.key, None)
                self._last_exited[session.key] = session

            with session.cond:
                session.eof_reached = True
                session.exit_code = rc
                session.emitted_offset = max(session.emitted_offset, last_disk_offset)
                session.disk_offset = max(session.disk_offset, last_disk_offset)
                final_offset = session.emitted_offset
                session.exit_event.set()
                session.cond.notify_all()

            self._broadcast_sse(session.key, {
                "type": "status",
                "status": "stopped",
                "exit_code": rc,
                "log_offset": final_offset,
            })

    # ==================== 进程生命周期控制 ====================

    def start(
        self,
        key: str,
        config: Dict,
        server_root: Optional[str] = None,
        startup_wait: float = 0.45,
    ) -> Dict:
        """
        数组传参启动 ./srcds_run 并绑定独立 PTY。
        校验 srcds_run 存在且实例未运行；短暂观测是否秒退，若秒退则返回失败及最后几行输出。
        """
        try:
            safe_key = self._validate_key(key)
        except ValueError as exc:
            return {"success": False, "message": str(exc)}

        target_root = os.path.realpath(server_root or self.server_root)
        srcds_path = os.path.join(target_root, 'srcds_run')
        if not os.path.isfile(srcds_path):
            return {
                "success": False,
                "message": f"未找到服务端启动文件 '{srcds_path}'，请先部署服务器",
            }

        try:
            argv = build_srcds_argv(config or {})
        except ValueError as exc:
            return {"success": False, "message": str(exc)}

        op_lock = self._get_op_lock(safe_key)
        with op_lock:
            if self.is_running(safe_key):
                return {"success": False, "message": f"实例 '{safe_key}' 已在运行中"}

            try:
                log_path = self.get_log_path(safe_key)
            except ValueError as exc:
                return {"success": False, "message": str(exc)}

            master_fd = -1
            slave_fd = -1
            log_fp = None
            try:
                log_fp = open(log_path, 'ab')
                log_fp.seek(0, os.SEEK_END)
                initial_offset = log_fp.tell()

                master_fd, slave_fd = pty.openpty()
                self._configure_pty_slave(slave_fd)

                env = os.environ.copy()
                env.setdefault('TERM', 'xterm-256color')

                proc = subprocess.Popen(
                    argv,
                    stdin=slave_fd,
                    stdout=slave_fd,
                    stderr=slave_fd,
                    cwd=target_root,
                    env=env,
                    start_new_session=True,
                    close_fds=True,
                    shell=False,
                )
            except OSError as exc:
                if slave_fd >= 0:
                    try:
                        os.close(slave_fd)
                    except OSError:
                        pass
                if master_fd >= 0:
                    try:
                        os.close(master_fd)
                    except OSError:
                        pass
                if log_fp is not None:
                    try:
                        log_fp.close()
                    except OSError:
                        pass
                return {"success": False, "message": f"启动 srcds_run 进程失败: {exc}"}

            # 父进程立即关闭 slave_fd，确保所有子进程退出后 master_fd 能立即收到 EOF/EIO
            try:
                os.close(slave_fd)
            except OSError:
                pass

            pgid = proc.pid
            session = PtySession(
                key=safe_key,
                proc=proc,
                pgid=pgid,
                master_fd=master_fd,
                log_path=log_path,
                log_fp=log_fp,
                initial_offset=initial_offset,
                argv=argv,
                ring_maxlen=self.ring_maxlen,
            )

            with self._lock:
                self._sessions[safe_key] = session
                self._last_exited.pop(safe_key, None)

            reader = threading.Thread(
                target=self._reader_loop,
                args=(session,),
                name=f"pty-reader-{safe_key}",
                daemon=True,
            )
            session.reader_thread = reader
            reader.start()

            self._broadcast_sse(safe_key, {
                "type": "status",
                "status": "running",
                "pid": proc.pid,
                "log_offset": initial_offset,
            })

            # 短暂观测是否秒退（若在窗口期内退出，exit_event 立即触发无需等待满窗口）
            exited_early = session.exit_event.wait(timeout=max(0.05, float(startup_wait)))
            if exited_early or proc.poll() is not None:
                session.exit_event.wait(timeout=0.5)
                rc = session.exit_code if session.exit_code is not None else proc.poll()
                with session.cond:
                    recent_lines = [
                        e.text for e in session.ring_buffer
                        if e.end_offset > initial_offset
                    ][-8:]
                if not recent_lines:
                    recent_lines, _ = self.read_since(safe_key, initial_offset)
                    recent_lines = recent_lines[-8:]
                detail = f"；最后输出: {' | '.join(recent_lines)}" if recent_lines else ""
                return {
                    "success": False,
                    "message": f"实例 '{safe_key}' 启动后立即退出 (退出码: {rc}){detail}",
                    "exit_code": rc,
                    "last_lines": recent_lines,
                }

            msg = f"实例 '{safe_key}' 已通过原生 PTY 启动 (PID: {proc.pid})"
            return {
                "success": True,
                "message": msg,
                "output": msg,
                "pid": proc.pid,
                "argv": argv,
            }

    def stop(self, key: str, timeout: float = 5.0) -> Dict:
        """线程安全地向 master_fd 写入 b'quit\\n'，等待进程退出事件直到超时。"""
        try:
            safe_key = self._validate_key(key)
        except ValueError as exc:
            return {"success": False, "message": str(exc)}

        op_lock = self._get_op_lock(safe_key)
        with op_lock:
            return self._stop_unlocked(safe_key, timeout=timeout)

    def _stop_unlocked(self, safe_key: str, timeout: float = 5.0) -> Dict:
        with self._lock:
            session = self._sessions.get(safe_key)

        if session is None or session.proc.poll() is not None:
            return {"success": False, "exited": True, "message": f"实例 '{safe_key}' 当前未在运行"}

        with session.write_lock:
            if session.master_fd < 0 or session.proc.poll() is not None:
                session.exit_event.wait(timeout=0.5)
                msg = f"实例 '{safe_key}' 已停止"
                return {"success": True, "exited": True, "message": msg, "output": msg}
            try:
                os.write(session.master_fd, b'quit\n')
            except OSError as exc:
                if session.proc.poll() is not None:
                    session.exit_event.wait(timeout=0.5)
                    msg = f"实例 '{safe_key}' 已停止"
                    return {"success": True, "exited": True, "message": msg, "output": msg}
                return {"success": False, "exited": False, "message": f"向实例 '{safe_key}' 写入 quit 失败: {exc}"}

        exited = session.exit_event.wait(timeout=max(0.1, float(timeout)))
        if exited or session.proc.poll() is not None:
            if _pgid_alive(session.pgid):
                try:
                    os.killpg(session.pgid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
            session.exit_event.wait(timeout=0.5)
            msg = f"停止指令已生效，实例 '{safe_key}' 已平滑退出"
            return {"success": True, "exited": True, "message": msg, "output": msg}

        return {
            "success": False,
            "exited": False,
            "message": f"实例 '{safe_key}' 在发送 quit 后 {timeout:.1f}s 内未退出，如需强行关闭请执行强制终止",
        }

    def terminate(
        self,
        key: str,
        term_timeout: float = 0.8,
        kill_timeout: float = 2.0,
    ) -> Dict:
        """
        对整个进程组先发送 SIGTERM，短暂等待后升级为 SIGKILL，
        确保 srcds_run 及其孙进程 srcds_linux 一起彻底终止，不遗留占用 UDP 端口的孤儿进程。
        """
        try:
            safe_key = self._validate_key(key)
        except ValueError as exc:
            return {"success": False, "message": str(exc)}

        op_lock = self._get_op_lock(safe_key)
        with op_lock:
            return self._terminate_unlocked(
                safe_key, term_timeout=term_timeout, kill_timeout=kill_timeout
            )

    def _terminate_unlocked(
        self,
        safe_key: str,
        term_timeout: float = 0.8,
        kill_timeout: float = 2.0,
    ) -> Dict:
        with self._lock:
            session = self._sessions.get(safe_key) or self._last_exited.get(safe_key)

        if session is None:
            msg = f"实例 '{safe_key}' 当前未运行"
            return {"success": True, "message": msg, "output": msg}

        pgid = session.pgid
        proc_alive = session.proc.poll() is None
        group_alive = _pgid_alive(pgid)

        if not proc_alive and not group_alive:
            session.exit_event.wait(timeout=0.5)
            msg = f"实例 '{safe_key}' 当前未运行"
            return {"success": True, "message": msg, "output": msg}

        try:
            os.killpg(pgid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        except PermissionError:
            try:
                session.proc.terminate()
            except OSError:
                pass

        deadline_term = time.monotonic() + max(0.05, float(term_timeout))
        while time.monotonic() < deadline_term:
            if session.proc.poll() is not None and not _pgid_alive(pgid):
                break
            session.exit_event.wait(timeout=0.05)

        if session.proc.poll() is None or _pgid_alive(pgid):
            try:
                os.killpg(pgid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            except PermissionError:
                try:
                    session.proc.kill()
                except OSError:
                    pass

        session.exit_event.wait(timeout=max(0.2, float(kill_timeout)))

        deadline_kill = time.monotonic() + 0.5
        while time.monotonic() < deadline_kill and _pgid_alive(pgid):
            try:
                os.killpg(pgid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                break
            time.sleep(0.02)

        msg = f"实例 '{safe_key}' 及其子进程组已被强制终止"
        return {"success": True, "message": msg, "output": msg}

    def restart(
        self,
        key: str,
        config: Dict,
        server_root: Optional[str] = None,
        stop_timeout: float = 5.0,
        startup_wait: float = 0.45,
    ) -> Dict:
        """先平滑 stop，超时未退则升级为 terminate，随后重新 start。"""
        try:
            safe_key = self._validate_key(key)
        except ValueError as exc:
            return {"success": False, "message": str(exc)}

        op_lock = self._get_op_lock(safe_key)
        with op_lock:
            if self.is_running(safe_key):
                stop_res = self._stop_unlocked(safe_key, timeout=stop_timeout)
                if not stop_res.get('exited') or self.is_running(safe_key):
                    self._terminate_unlocked(safe_key)

        return self.start(
            safe_key, config=config, server_root=server_root, startup_wait=startup_wait
        )

    def send_command(self, key: str, cmd: str) -> Dict:
        """校验实例运行状态后，线程安全地向 PTY master_fd 写入 UTF-8 指令。"""
        try:
            safe_key = self._validate_key(key)
        except ValueError as exc:
            return {"success": False, "message": str(exc)}

        clean_cmd = str(cmd or '').strip('\r\n')
        if not clean_cmd.strip():
            return {"success": False, "message": "命令不能为空"}

        with self._lock:
            session = self._sessions.get(safe_key)

        if session is None or session.proc.poll() is not None:
            return {"success": False, "message": f"实例 '{safe_key}' 未在运行"}

        payload = (clean_cmd + '\n').encode('utf-8', errors='replace')
        with session.write_lock:
            if session.master_fd < 0 or session.proc.poll() is not None:
                return {"success": False, "message": f"实例 '{safe_key}' 未在运行"}
            try:
                view = memoryview(payload)
                total = len(payload)
                written = 0
                while written < total:
                    n = os.write(session.master_fd, view[written:])
                    if n <= 0:
                        raise OSError("PTY 写入返回 0 字节")
                    written += n
            except OSError as exc:
                return {"success": False, "message": f"发送指令失败: {exc}"}

        msg = f"已向实例 '{safe_key}' 发送指令: {clean_cmd}"
        return {"success": True, "message": msg, "output": msg}

    # ==================== 事件驱动等待与日志读取 ====================

    def get_log_size(self, key: str) -> int:
        """返回当前已同步的日志字节偏移（运行中优先返回内存已发射偏移，否则读取磁盘文件大小）。"""
        with self._lock:
            session = self._sessions.get(key)
        if session is not None:
            with session.cond:
                if not session.eof_reached:
                    return session.emitted_offset
        try:
            path = self.get_log_path(key)
            return os.path.getsize(path) if os.path.isfile(path) else 0
        except (ValueError, OSError):
            return 0

    def _read_disk_range_tail(
        self,
        key: str,
        end_limit: Optional[int] = None,
        max_lines: int = 300,
        max_bytes: int = 131072,
    ) -> Tuple[List[str], int]:
        try:
            path = self.get_log_path(key)
            if not os.path.isfile(path):
                return [], 0
            file_size = os.path.getsize(path)
            effective_end = min(file_size, end_limit) if end_limit is not None else file_size
            if effective_end <= 0:
                return [], effective_end
            start_pos = max(0, effective_end - max_bytes)
            with open(path, 'rb') as f:
                if start_pos > 0:
                    f.seek(start_pos)
                data = f.read(effective_end - start_pos)
            if start_pos > 0:
                nl_idx = data.find(b'\n')
                if nl_idx != -1:
                    data = data[nl_idx + 1:]
            lines = clean_console_bytes(data)
            return lines[-max_lines:], effective_end
        except (ValueError, OSError):
            return [], 0

    def _read_disk_since(self, key: str, offset: int) -> Tuple[List[str], int]:
        try:
            path = self.get_log_path(key)
            if not os.path.isfile(path):
                return [], 0
            file_size = os.path.getsize(path)
            if offset < 0 or offset > file_size:
                return self._read_disk_range_tail(key)
            if offset == file_size:
                return [], file_size
            with open(path, 'rb') as f:
                f.seek(offset)
                data = f.read(file_size - offset)
            return clean_console_bytes(data), file_size
        except (ValueError, OSError):
            return [], 0

    def read_tail(
        self,
        key: str,
        max_lines: int = 300,
        max_bytes: int = 131072,
    ) -> Tuple[List[str], int]:
        """读取最新控制台日志尾部（运行中优先拼接内存缓冲，未运行时从 console_<key>.log 回放历史日志）。"""
        with self._lock:
            session = self._sessions.get(key)
        if session is not None:
            with session.cond:
                mem_items = list(session.ring_buffer)
                cur_offset = session.emitted_offset
                init_offset = session.initial_offset
                ring_complete_since_init = (
                    not mem_items or mem_items[0].start_offset <= init_offset
                )

            mem_lines = [e.text for e in mem_items]
            if len(mem_lines) >= max_lines:
                return mem_lines[-max_lines:], cur_offset

            if ring_complete_since_init:
                if init_offset == 0:
                    return mem_lines[-max_lines:], cur_offset
                needed = max_lines - len(mem_lines)
                hist_lines, _ = self._read_disk_range_tail(
                    key, end_limit=init_offset, max_lines=needed, max_bytes=max_bytes
                )
                return (hist_lines + mem_lines)[-max_lines:], cur_offset

        return self._read_disk_range_tail(key, max_lines=max_lines, max_bytes=max_bytes)

    def _extract_session_since_locked(
        self,
        session: PtySession,
        offset: int,
    ) -> Optional[Tuple[List[str], int]]:
        """在持有 session.cond 时尝试从内存环形缓冲提取 offset 之后的新日志。"""
        cur_offset = session.emitted_offset
        if offset < 0 or offset > cur_offset:
            return None
        if offset == cur_offset:
            return [], cur_offset
        if offset < session.initial_offset:
            return None
        if session.ring_buffer and session.ring_buffer[0].start_offset > offset:
            return None
        lines = [e.text for e in session.ring_buffer if e.end_offset > offset]
        return lines, cur_offset

    def read_since(self, key: str, offset: int) -> Tuple[List[str], int]:
        """按字节偏移增量读取控制台日志：优先命中内存环形缓冲，超界或已停止时自动回退磁盘文件。"""
        with self._lock:
            session = self._sessions.get(key) or self._last_exited.get(key)

        if session is not None:
            with session.cond:
                mem_res = self._extract_session_since_locked(session, offset)
                if mem_res is not None:
                    return mem_res

        return self._read_disk_since(key, offset)

    def wait_output(
        self,
        key: str,
        start_offset: int,
        timeout: float = 1.1,
        stop_marker: Optional[str] = None,
        quiet_window: float = 0.08,
        max_settle: float = 0.25,
    ) -> Tuple[List[str], int]:
        """
        基于 threading.Condition 的事件驱动输出等待（彻底替代文件大小轮询与 time.sleep）：
        - 若指定 stop_marker（如 '#end'），一旦读线程推入匹配行即刻唤醒返回
        - 若未指定 stop_marker，在首次收到输出后等待短暂静默窗口 (quiet_window) 聚合多行输出，且总聚合时间不超过 max_settle
        """
        with self._lock:
            session = self._sessions.get(key) or self._last_exited.get(key)

        if session is None:
            return self._read_disk_since(key, start_offset)

        now = time.monotonic()
        overall_deadline = now + max(0.01, float(timeout))
        settle_cap_deadline: Optional[float] = None
        quiet_deadline: Optional[float] = None
        last_seen_seq = -1

        with session.cond:
            while True:
                mem_res = self._extract_session_since_locked(session, start_offset)
                if mem_res is not None:
                    lines, cur_offset = mem_res
                else:
                    lines, cur_offset = self._read_disk_since(key, start_offset)

                if stop_marker and any(line.strip() == stop_marker for line in lines):
                    return lines, cur_offset

                if session.eof_reached:
                    return lines, cur_offset

                now = time.monotonic()
                if lines or cur_offset > start_offset:
                    if settle_cap_deadline is None:
                        cap = 0.35 if stop_marker else max_settle
                        settle_cap_deadline = min(overall_deadline, now + cap)
                    if not stop_marker:
                        if session.last_seq != last_seen_seq:
                            last_seen_seq = session.last_seq
                            quiet_deadline = min(settle_cap_deadline, now + quiet_window)
                    else:
                        quiet_deadline = settle_cap_deadline

                effective_deadline = overall_deadline
                if quiet_deadline is not None:
                    effective_deadline = min(effective_deadline, quiet_deadline)

                remaining = effective_deadline - now
                if remaining <= 0:
                    return lines, cur_offset

                session.cond.wait(timeout=remaining)

    def wait_exit(self, key: str, timeout: float = 1.0) -> bool:
        """事件驱动等待指定实例进程退出。"""
        with self._lock:
            session = self._sessions.get(key) or self._last_exited.get(key)
        if session is None:
            return True
        return session.exit_event.wait(timeout=max(0.01, float(timeout)))

    def remove_instance(self, key: str, delete_log: bool = True) -> None:
        """删除实例时确保先 terminate 并等待读线程释放文件句柄，再删除日志文件并关闭订阅者。"""
        try:
            safe_key = self._validate_key(key)
        except ValueError:
            return

        self.terminate(safe_key)
        with self._lock:
            exited = self._last_exited.pop(safe_key, None)
            self._sessions.pop(safe_key, None)
            self._op_locks.pop(safe_key, None)

        if exited is not None:
            exited.exit_event.wait(timeout=1.0)

        if delete_log:
            try:
                log_path = self.get_log_path(safe_key)
                if os.path.isfile(log_path):
                    os.remove(log_path)
            except (ValueError, OSError):
                pass

        with self._sub_lock:
            subs = list(self._subscribers.pop(safe_key, ()))
        for sub in subs:
            sub.close()

    # ==================== SSE 实时流订阅管理 ====================

    def subscribe(self, key: str) -> SseSubscriber:
        safe_key = self._validate_key(key)
        sub = SseSubscriber()
        with self._sub_lock:
            bucket = self._subscribers.setdefault(safe_key, set())
            bucket.add(sub)
        return sub

    def subscribe_async(
        self,
        key: str,
        loop: Optional[asyncio.AbstractEventLoop] = None,
    ) -> AsyncSseSubscriber:
        safe_key = self._validate_key(key)
        target_loop = loop or asyncio.get_running_loop()
        sub = AsyncSseSubscriber(loop=target_loop)
        with self._sub_lock:
            bucket = self._subscribers.setdefault(safe_key, set())
            bucket.add(sub)
        return sub

    def unsubscribe(self, key: str, sub: Union[SseSubscriber, AsyncSseSubscriber]) -> None:
        sub.close()
        with self._sub_lock:
            bucket = self._subscribers.get(key)
            if bucket is not None:
                bucket.discard(sub)
                if not bucket:
                    self._subscribers.pop(key, None)

    def unsubscribe_async(self, key: str, sub: AsyncSseSubscriber) -> None:
        self.unsubscribe(key, sub)

    def get_subscriber_count(self, key: Optional[str] = None) -> int:
        with self._sub_lock:
            if key is not None:
                return len(self._subscribers.get(key, ()))
            return sum(len(v) for v in self._subscribers.values())

    def _broadcast_sse(self, key: str, event: Dict) -> None:
        with self._sub_lock:
            subs = list(self._subscribers.get(key, ()))
        for sub in subs:
            sub.push(event)

    # ==================== 容器/进程优雅退出钩子 ====================

    def shutdown_all(self, timeout: float = 3.0) -> None:
        """进程退出前尽量向所有运行中的实例并发发送 quit，避免容器关闭时遗留孤儿进程。"""
        if not self._shutdown_lock.acquire(blocking=False):
            return
        try:
            with self._lock:
                active_sessions = [
                    sess for sess in self._sessions.values()
                    if sess.proc.poll() is None
                ]

            if not active_sessions:
                return

            for sess in active_sessions:
                with sess.write_lock:
                    if sess.master_fd >= 0 and sess.proc.poll() is None:
                        try:
                            os.write(sess.master_fd, b'quit\n')
                        except OSError:
                            pass

            deadline = time.monotonic() + max(0.2, float(timeout))
            for sess in active_sessions:
                rem = deadline - time.monotonic()
                if rem > 0:
                    sess.exit_event.wait(timeout=rem)

            for sess in active_sessions:
                if sess.proc.poll() is None or _pgid_alive(sess.pgid):
                    try:
                        os.killpg(sess.pgid, signal.SIGTERM)
                    except (ProcessLookupError, PermissionError):
                        pass

            still_alive = [
                sess for sess in active_sessions
                if sess.proc.poll() is None or _pgid_alive(sess.pgid)
            ]
            if still_alive:
                time.sleep(0.15)
                for sess in still_alive:
                    if sess.proc.poll() is None or _pgid_alive(sess.pgid):
                        try:
                            os.killpg(sess.pgid, signal.SIGKILL)
                        except (ProcessLookupError, PermissionError):
                            pass
        finally:
            self._shutdown_lock.release()


# 全局单例 PTY 进程管理器
pty_manager = PtyInstanceManager()
