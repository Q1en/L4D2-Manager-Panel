import hashlib
import json
import os
import re
import socket
import threading
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from .a2s_query import (
    merge_a2s_with_cached_players,
    parse_status_output,
    query_live_server,
)
from .l4d2_maps import lookup_map_info
from .pty_manager import clean_console_bytes, pty_manager

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER_ROOT = os.getenv('SERVER_ROOT', '/home/steam/l4d2server')
LOGS_DIR = os.path.join(BASE_DIR, 'logs')
META_FILE_PATH = os.path.join(LOGS_DIR, 'instances_console_state.json')
NODE_ID = os.getenv('PANEL_NODE_ID') or socket.gethostname() or 'local-node'

pty_manager.configure(server_root=SERVER_ROOT, logs_dir=LOGS_DIR)

STATE_LOCK = threading.Lock()
GAMEMODE_CODE_RE = re.compile(r'^[a-zA-Z0-9_-]{1,32}$')
MAP_CODE_RE = re.compile(r'^[a-zA-Z0-9_.-]{1,64}$')
INSTANCE_KEY_RE = re.compile(r'^[\w][\w.-]{0,31}$')
RESERVED_INSTANCE_KEYS = {'instances', 'configs'}

# 官方常用求生之路2战役地图字典（用于切换地图快捷选择）
L4D2_MAPS = [
    {"code": "c1m1_hotel", "campaign": "死亡中心 (Dead Center)", "chapter": "第1章：酒店", "mode": "coop"},
    {"code": "c2m1_highway", "campaign": "黑色狂欢节 (Dark Carnival)", "chapter": "第1章：高速公路", "mode": "coop"},
    {"code": "c3m1_plankcountry", "campaign": "沼泽激战 (Swamp Fever)", "chapter": "第1章：乡村", "mode": "coop"},
    {"code": "c4m1_milltown_a", "campaign": "暴风骤雨 (Hard Rain)", "chapter": "第1章：密尔城", "mode": "coop"},
    {"code": "c5m1_waterfront", "campaign": "教区 (The Parish)", "chapter": "第1章：码头", "mode": "versus"},
    {"code": "c6m1_riverbank", "campaign": "短暂时刻 (The Passing)", "chapter": "第1章：河畔", "mode": "coop"},
    {"code": "c7m1_docks", "campaign": "牺牲 (The Sacrifice)", "chapter": "第1章：船坞", "mode": "coop"},
    {"code": "c8m1_apartment", "campaign": "毫不留情 (No Mercy)", "chapter": "第1章：公寓", "mode": "coop"},
]

# 实例模式预设选项（映射至 L4D2 真实 mp_gamemode / sv_gametypes 代码）
INSTANCE_MODE_PRESETS = [
    {"code": "coop", "value": "战役模式 (Coop)", "label_zh": "战役模式 (coop)", "label_en": "Campaign (coop)"},
    {"code": "realism", "value": "写实模式 (Realism)", "label_zh": "写实模式 (realism)", "label_en": "Realism (realism)"},
    {"code": "versus", "value": "对抗模式 (Versus)", "label_zh": "对抗模式 (versus)", "label_en": "Versus (versus)"},
    {"code": "teamversus", "value": "团队对抗 (Team Versus)", "label_zh": "团队对抗 (teamversus)", "label_en": "Team Versus (teamversus)"},
    {"code": "mutation12", "value": "写实对抗 (Realism Versus)", "label_zh": "写实对抗 (mutation12)", "label_en": "Realism Versus (mutation12)"},
    {"code": "survival", "value": "生存模式 (Survival)", "label_zh": "生存模式 (survival)", "label_en": "Survival (survival)"},
    {"code": "scavenge", "value": "清道夫模式 (Scavenge)", "label_zh": "清道夫模式 (scavenge)", "label_en": "Scavenge (scavenge)"},
]
_PRESET_BY_CODE = {item["code"].lower(): item for item in INSTANCE_MODE_PRESETS}
_PRESET_BY_VALUE = {item["value"].lower(): item for item in INSTANCE_MODE_PRESETS}


def _get_logger():
    try:
        from core.logger import logger
        return logger
    except ImportError:
        class _FallbackLogger:
            def log_api_call(self, *args, **kwargs):
                pass

            def log_script_execution(self, *args, **kwargs):
                pass

        return _FallbackLogger()


def configure(
    server_root: Optional[str] = None,
    logs_dir: Optional[str] = None,
    meta_file_path: Optional[str] = None,
) -> None:
    """动态更新实例控制台运行目录配置（便于环境变量覆盖及自动化测试）。"""
    global SERVER_ROOT, LOGS_DIR, META_FILE_PATH
    if server_root is not None:
        SERVER_ROOT = server_root
    if logs_dir is not None:
        LOGS_DIR = logs_dir
        if meta_file_path is None:
            META_FILE_PATH = os.path.join(LOGS_DIR, 'instances_console_state.json')
    if meta_file_path is not None:
        META_FILE_PATH = meta_file_path
    pty_manager.configure(server_root=SERVER_ROOT, logs_dir=LOGS_DIR)


def now_str() -> str:
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def make_instance_id(key: str) -> str:
    return hashlib.md5(f"l4d2-panel-instance::{key}".encode('utf-8')).hexdigest()


def sync_pty_paths() -> None:
    if pty_manager.server_root != SERVER_ROOT or pty_manager.logs_dir != LOGS_DIR:
        pty_manager.configure(server_root=SERVER_ROOT, logs_dir=LOGS_DIR)


def is_real_server_deployed() -> bool:
    sync_pty_paths()
    return pty_manager.is_server_deployed(SERVER_ROOT)


def console_output_has_map_error(lines: list) -> bool:
    for ln in (lines or []):
        low = ln.lower()
        if (
            'changelevel failed' in low
            or 'no such map' in low
            or 'unable to open maps/' in low
            or 'cmodelloader::map_isvalid' in low
        ):
            return True
    return False


def get_console_log_path(instance_key: str) -> str:
    sync_pty_paths()
    return pty_manager.get_log_path(instance_key)


def get_log_file_size(instance_key: str) -> int:
    sync_pty_paths()
    return pty_manager.get_log_size(instance_key)


def read_console_log_tail(instance_key: str, max_lines: int = 300, max_bytes: int = 131072) -> Tuple[List[str], int]:
    sync_pty_paths()
    return pty_manager.read_tail(instance_key, max_lines=max_lines, max_bytes=max_bytes)


def read_console_log_since(instance_key: str, offset: int) -> Tuple[List[str], int]:
    sync_pty_paths()
    return pty_manager.read_since(instance_key, offset)


def wait_console_log_output(
    instance_key: str,
    start_offset: int,
    timeout: float = 1.1,
    stop_marker: Optional[str] = None,
) -> Tuple[List[str], int]:
    """基于 PTY 内存环形缓冲与 threading.Condition 事件驱动等待输出，支持检测到结束标记后立即返回。"""
    sync_pty_paths()
    return pty_manager.wait_output(
        instance_key,
        start_offset=start_offset,
        timeout=timeout,
        stop_marker=stop_marker,
    )


def default_state() -> dict:
    return {
        "instances": {},
    }


def load_state() -> dict:
    os.makedirs(LOGS_DIR, exist_ok=True)
    if os.path.exists(META_FILE_PATH):
        try:
            with open(META_FILE_PATH, 'r', encoding='utf-8') as f:
                data = json.load(f)
                if isinstance(data, dict) and isinstance(data.get('instances'), dict):
                    return data
        except (json.JSONDecodeError, OSError):
            pass
    state = default_state()
    save_state(state)
    return state


def save_state(state: dict) -> None:
    os.makedirs(LOGS_DIR, exist_ok=True)
    tmp_path = f"{META_FILE_PATH}.tmp.{os.getpid()}.{threading.get_ident()}"
    try:
        with open(tmp_path, 'w', encoding='utf-8') as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, META_FILE_PATH)
    except OSError:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass


def send_pty_command(instance_key: str, cmd: str, record_log: bool = True) -> dict:
    sync_pty_paths()
    res = pty_manager.send_command(instance_key, cmd)
    if record_log:
        _get_logger().log_script_execution(
            ['pty_send_command', instance_key, cmd],
            bool(res.get('success')),
            output=res.get('output') or res.get('message'),
            error_message=None if res.get('success') else res.get('message'),
        )
    return res


def get_mode_badge_for_code(code: str) -> str:
    norm = (code or '').strip().lower()
    preset = _PRESET_BY_CODE.get(norm)
    if preset:
        return preset["value"]
    return f"自定义模式 ({norm})" if norm else "战役模式 (Coop)"


def infer_gamemode(key: str = '', hostname: str = '', extra_params: str = '', type_badge: str = '') -> str:
    if extra_params:
        m_mp = re.search(r'(?:^|\s)[+-]?mp_gamemode\s+"?([a-zA-Z0-9_-]+)"?', extra_params, re.IGNORECASE)
        if m_mp:
            return m_mp.group(1).lower()

    badge = (type_badge or '').strip()
    if badge:
        if badge.lower() in _PRESET_BY_CODE:
            return badge.lower()
        if badge.lower() in _PRESET_BY_VALUE:
            return _PRESET_BY_VALUE[badge.lower()]["code"]
        m_custom = re.search(r'\(([a-zA-Z0-9_-]{2,32})\)', badge)
        if m_custom:
            candidate = m_custom.group(1).lower()
            if candidate in _PRESET_BY_CODE or candidate.startswith(('mutation', 'community')) or GAMEMODE_CODE_RE.match(candidate):
                if candidate != 'mutation':
                    return candidate
        low_badge = badge.lower()
        if ('realism' in low_badge or '写实' in low_badge) and ('versus' in low_badge or '对抗' in low_badge):
            return 'mutation12'
        if 'teamversus' in low_badge or '团队对抗' in low_badge:
            return 'teamversus'
        if 'versus' in low_badge or '对抗' in low_badge:
            return 'versus'
        if 'realism' in low_badge or '写实' in low_badge:
            return 'realism'
        if 'survival' in low_badge or '生存' in low_badge:
            return 'survival'
        if 'scavenge' in low_badge or '清道夫' in low_badge:
            return 'scavenge'
        if 'coop' in low_badge or '战役' in low_badge:
            return 'coop'

    if extra_params:
        m_gt = re.search(r'sv_gametypes\s+"?([a-zA-Z0-9_-]+)', extra_params, re.IGNORECASE)
        if m_gt:
            return m_gt.group(1).lower()

    combined = f"{key} {hostname}".lower()
    if 'realism' in combined and ('versus' in combined or '对抗' in combined):
        return 'mutation12'
    if 'teamversus' in combined or '团队对抗' in combined:
        return 'teamversus'
    if 'versus' in combined or '对抗' in combined:
        return 'versus'
    if 'realism' in combined or '写实' in combined:
        return 'realism'
    if 'survival' in combined or '生存' in combined:
        return 'survival'
    if 'scavenge' in combined or '清道夫' in combined:
        return 'scavenge'
    return 'coop'


def resolve_gamemode_and_badge(raw_gamemode: Optional[str] = None, raw_badge: Optional[str] = None) -> Tuple[str, str]:
    """校验并解析前端传入的实例模式代码与显示标签，返回 (gamemode_code, display_badge)。"""
    gm = (raw_gamemode or '').strip()
    badge = (raw_badge or '').strip()

    if gm:
        if gm.lower() in _PRESET_BY_VALUE:
            preset = _PRESET_BY_VALUE[gm.lower()]
            return preset["code"], preset["value"]
        if not GAMEMODE_CODE_RE.match(gm):
            raise ValueError("无效的游戏模式代码，仅支持字母、数字、下划线和连字符（如 coop、versus、mutation4）")
        code = gm.lower()
        return code, get_mode_badge_for_code(code)

    if badge:
        if badge.lower() in _PRESET_BY_VALUE:
            preset = _PRESET_BY_VALUE[badge.lower()]
            return preset["code"], preset["value"]
        if badge.lower() in _PRESET_BY_CODE:
            preset = _PRESET_BY_CODE[badge.lower()]
            return preset["code"], preset["value"]
        if GAMEMODE_CODE_RE.match(badge):
            code = badge.lower()
            return code, get_mode_badge_for_code(code)
        inferred = infer_gamemode(type_badge=badge)
        return inferred, badge

    return 'coop', get_mode_badge_for_code('coop')


def sync_extra_params_gamemode(extra_params: str, new_gamemode: str) -> str:
    """当切换实例模式时同步更新额外参数中旧的 +sv_gametypes / +mp_gamemode，避免冲突。"""
    if not extra_params or not new_gamemode:
        return extra_params or ''
    updated = re.sub(
        r'([+-]?sv_gametypes\s+)(?:"[^"]*"|\'[^\']*\'|\S+)',
        rf'\1"{new_gamemode}"',
        extra_params,
        flags=re.IGNORECASE,
    )
    updated = re.sub(
        r'([+-]?mp_gamemode\s+)(?:"[^"]*"|\'[^\']*\'|\S+)',
        rf'\1{new_gamemode}',
        updated,
        flags=re.IGNORECASE,
    )
    return updated.strip()


def apply_live_gamemode(instance_key: str, gamemode: str, current_map: str) -> Tuple[bool, List[str], int, str]:
    """向运行中的 L4D2 实例发送实时游戏模式切换指令（sv_gametypes + mp_gamemode + map 重载）。"""
    start_offset = get_log_file_size(instance_key)
    res_gt = send_pty_command(instance_key, f'sv_gametypes "{gamemode}"')
    if not res_gt.get('success'):
        return False, [], start_offset, res_gt.get('message', '发送 sv_gametypes 指令失败')

    res_gm = send_pty_command(instance_key, f'mp_gamemode {gamemode}')
    if not res_gm.get('success'):
        return False, [], start_offset, res_gm.get('message', '发送 mp_gamemode 指令失败')

    safe_map = (current_map or '').strip()
    if safe_map and MAP_CODE_RE.match(safe_map):
        send_pty_command(instance_key, f'map {safe_map} {gamemode}')

    new_logs, new_offset = wait_console_log_output(instance_key, start_offset, timeout=1.0)
    return True, new_logs, new_offset, ''


def infer_type_badge(key: str, hostname: str) -> str:
    return get_mode_badge_for_code(infer_gamemode(key=key, hostname=hostname))


def default_map_for_gamemode(gamemode: str) -> str:
    gm = (gamemode or 'coop').strip().lower()
    if gm in {'survival', 'scavenge'}:
        return 'c1m4_atrium'
    return 'c1m1_hotel'


def sanitize_single_line(raw: Optional[str], max_len: int = 120, strip_double_quotes: bool = False) -> str:
    if raw is None:
        return ''
    cleaned = re.sub(r'[\r\n\x00-\x1f\x7f]+', ' ', str(raw)).strip()
    if strip_double_quotes:
        cleaned = cleaned.replace('"', "'")
    return cleaned[:max_len]


def validate_or_generate_instance_key(raw_key: Optional[str], state: dict, gamemode: str, port: str) -> str:
    candidate = (raw_key or '').strip()
    instances = state.get('instances', {})
    if candidate:
        if '..' in candidate or not INSTANCE_KEY_RE.match(candidate):
            raise ValueError("实例标识仅支持中英文、数字、下划线、连字符或点号，且长度不超过 32 个字符")
        if len(candidate.encode('utf-8')) > 48:
            raise ValueError("实例标识过长（UTF-8 字节数不能超过 48），请适当缩短")
        if candidate.lower() in RESERVED_INSTANCE_KEYS:
            raise ValueError(f"实例标识 '{candidate}' 为系统保留字，请更换其他标识")
        if candidate in instances:
            raise ValueError(f"实例标识 '{candidate}' 已存在，请更换其他标识")
        return candidate

    safe_gm = re.sub(r'[^a-z0-9_-]', '', (gamemode or 'coop').lower())[:16] or 'server'
    base_key = f"{safe_gm}_{port}"
    if base_key not in instances and base_key.lower() not in RESERVED_INSTANCE_KEYS:
        return base_key
    idx = 2
    while f"{base_key}_{idx}" in instances:
        idx += 1
    return f"{base_key}_{idx}"


def suggest_next_port(state: dict, base_port: int = 27015) -> str:
    used_ports = set()
    for inst in (state.get('instances') or {}).values():
        try:
            used_ports.add(int(str(inst.get('port', '')).strip()))
        except ValueError:
            continue
    port = base_port
    while port in used_ports and port < 65535:
        port += 1
    return str(port)


def sync_with_real_server(state: dict, query_live: bool = False) -> None:
    """同步面板持久化实例列表与内存原生 PTY 进程运行状态（O(1) 无子进程开销）。"""
    sync_pty_paths()
    instances = state.get('instances')
    if not isinstance(instances, dict) or not instances:
        return
    running_keys = pty_manager.get_running_keys()

    for key, inst in instances.items():
        is_running = key in running_keys
        inst['key'] = key
        inst['status'] = "running" if is_running else "stopped"
        inst['node_id'] = NODE_ID
        inst.pop('logs', None)
        inst.setdefault('extra_params', '')
        if not inst.get('gamemode'):
            inst['gamemode'] = infer_gamemode(
                key=key,
                hostname=inst.get('hostname', ''),
                extra_params=inst.get('extra_params', ''),
                type_badge=inst.get('type_badge', ''),
            )
        if not inst.get('type_badge'):
            inst['type_badge'] = get_mode_badge_for_code(inst['gamemode'])
        if not is_running:
            inst['players'] = []
            inst.pop('players_online_override', None)
            continue

        if query_live:
            live = query_live_server(inst.get('port'))
            if live:
                if live.get('map'):
                    inst['map'] = live['map']
                if 'players' in live:
                    inst['players'] = merge_a2s_with_cached_players(live['players'], inst.get('players', []))
                if 'players_online' in live:
                    inst['players_online_override'] = live['players_online']
            else:
                inst.pop('players_online_override', None)
        else:
            inst.pop('players_online_override', None)


def serialize_instance(inst: dict) -> dict:
    is_running = inst.get("status") == "running"
    players = inst.get("players", []) if is_running else []
    players_online = inst.get("players_online_override", len(players)) if is_running else 0
    gamemode = inst.get("gamemode") or infer_gamemode(
        key=inst.get("key", ""),
        hostname=inst.get("hostname", ""),
        extra_params=inst.get("extra_params", ""),
        type_badge=inst.get("type_badge", ""),
    )
    map_code = inst.get("map", "")
    return {
        "key": inst["key"],
        "name": inst["name"],
        "gamemode": gamemode,
        "type_badge": inst.get("type_badge") or get_mode_badge_for_code(gamemode),
        "engine_tag": inst.get("engine_tag", "Source Dedicated"),
        "status": inst.get("status", "stopped"),
        "port": str(inst.get("port", "")),
        "hostname": inst.get("hostname", ""),
        "map": map_code,
        "map_info": lookup_map_info(map_code, server_root=SERVER_ROOT, app_base_dir=BASE_DIR),
        "maxplayers": str(inst.get("maxplayers", "8")),
        "extra_params": inst.get("extra_params", ""),
        "start_count": int(inst.get("start_count", 0)),
        "created_at": inst.get("created_at", "-"),
        "expires_at": inst.get("expires_at", "永久有效"),
        "last_started_at": inst.get("last_started_at", "-"),
        "io_encoding": inst.get("io_encoding", "UTF-8 / UTF-8"),
        "instance_id": inst.get("instance_id") or make_instance_id(inst["key"]),
        "node_id": inst.get("node_id") or NODE_ID,
        "players_online": players_online,
        "players": players,
        "tasks": inst.get("tasks", []),
        "real_deployed": is_real_server_deployed(),
    }


def build_launch_config(inst: dict) -> dict:
    gamemode = inst.get("gamemode") or infer_gamemode(
        key=inst.get("key", ""),
        hostname=inst.get("hostname", ""),
        extra_params=inst.get("extra_params", ""),
        type_badge=inst.get("type_badge", ""),
    )
    port = str(inst.get("port", "27015")).strip() or "27015"
    hostname = sanitize_single_line(
        inst.get("hostname") or inst.get("name") or "L4D2 Server",
        max_len=120,
        strip_double_quotes=False,
    ) or "L4D2 Server"
    map_code = str(inst.get("map", "")).strip() or default_map_for_gamemode(gamemode)
    maxplayers = str(inst.get("maxplayers", "8")).strip() or "8"
    extra_params = sanitize_single_line(inst.get("extra_params", ""), max_len=512)
    return {
        "port": port,
        "hostname": hostname,
        "map": map_code,
        "maxplayers": maxplayers,
        "gamemode": gamemode,
        "extra_params": extra_params,
    }


def build_override_env(inst: dict) -> dict:
    cfg = build_launch_config(inst)
    return {
        "INSTANCE_PORT": cfg["port"],
        "INSTANCE_HOSTNAME": cfg["hostname"],
        "INSTANCE_MAP": cfg["map"],
        "INSTANCE_MAXPLAYERS": cfg["maxplayers"],
        "INSTANCE_GAMEMODE": cfg["gamemode"],
        "INSTANCE_EXTRA_PARAMS": cfg["extra_params"],
        "OVERRIDE_PORT": cfg["port"],
        "OVERRIDE_HOSTNAME": cfg["hostname"],
        "OVERRIDE_MAP": cfg["map"],
        "OVERRIDE_MAXPLAYERS": cfg["maxplayers"],
        "OVERRIDE_GAMEMODE": cfg["gamemode"],
        "OVERRIDE_EXTRA_PARAMS": cfg["extra_params"],
    }


def get_legacy_instances_dict() -> Dict[str, dict]:
    """兼容旧版 /api/instances 路由，基于面板持久化配置返回实例字典。"""
    with STATE_LOCK:
        state = load_state()
        sync_with_real_server(state, query_live=False)
        save_state(state)
        result = {}
        for key, inst in state.get('instances', {}).items():
            result[key] = {
                "port": str(inst.get("port", "27015")),
                "hostname": str(inst.get("hostname") or inst.get("name") or key),
                "map": str(inst.get("map", "c1m1_hotel")),
                "maxplayers": str(inst.get("maxplayers", "8")),
                "extra_params": str(inst.get("extra_params", "")),
                "running": inst.get("status") == "running",
            }
        return result


def get_instance_launch_config(instance_key: str) -> Optional[dict]:
    """获取指定实例的原生 PTY 数组启动配置字典，不存在时返回 None。"""
    with STATE_LOCK:
        state = load_state()
        inst = state.get('instances', {}).get(instance_key)
        if not inst:
            return None
        return build_launch_config(inst)


def record_instance_started(instance_key: str) -> None:
    """当通过外部兼容接口（如 /api/action）启动或重启实例后，同步更新启动计数与时间戳。"""
    with STATE_LOCK:
        state = load_state()
        inst = state.get('instances', {}).get(instance_key)
        if inst:
            inst['start_count'] = int(inst.get('start_count', 0)) + 1
            inst['last_started_at'] = now_str()
            inst['players'] = []
            sync_with_real_server(state, query_live=False)
            save_state(state)


def get_instance_launch_env(instance_key: str) -> Optional[dict]:
    """获取指定实例的启动环境变量（兼容保留），实例不存在时返回 None。"""
    with STATE_LOCK:
        state = load_state()
        inst = state.get('instances', {}).get(instance_key)
        if not inst:
            return None
        return build_override_env(inst)


def refresh_instance_players_via_status(state: dict, instance_key: str) -> Tuple[list, List[str], int]:
    """对运行中实例执行 status 命令以获取精确在线玩家列表，失败时回退到 A2S 查询。"""
    inst = state['instances'][instance_key]
    if inst.get('status') != 'running' or not is_real_server_deployed():
        inst['players'] = []
        inst.pop('players_online_override', None)
        return [], [], get_log_file_size(instance_key)

    start_offset = get_log_file_size(instance_key)
    res = send_pty_command(instance_key, 'status', record_log=False)
    new_logs: List[str] = []
    new_offset = start_offset

    if res.get('success'):
        new_logs, new_offset = wait_console_log_output(
            instance_key, start_offset, timeout=1.2, stop_marker='#end'
        )
        parsed = parse_status_output(new_logs)
        if parsed.get('parsed'):
            inst['players'] = parsed['players']
            if 'players_online' in parsed:
                inst['players_online_override'] = parsed['players_online']
            else:
                inst['players_online_override'] = len(parsed['players'])
            if parsed.get('map'):
                inst['map'] = parsed['map']
            return inst['players'], new_logs, new_offset

    live = query_live_server(inst.get('port'))
    if live:
        if live.get('map'):
            inst['map'] = live['map']
        if 'players' in live:
            inst['players'] = merge_a2s_with_cached_players(live['players'], inst.get('players', []))
        if 'players_online' in live:
            inst['players_online_override'] = live['players_online']
    return inst.get('players', []), new_logs, new_offset


__all__ = [
    'BASE_DIR',
    'GAMEMODE_CODE_RE',
    'INSTANCE_KEY_RE',
    'INSTANCE_MODE_PRESETS',
    'L4D2_MAPS',
    'LOGS_DIR',
    'MAP_CODE_RE',
    'META_FILE_PATH',
    'NODE_ID',
    'RESERVED_INSTANCE_KEYS',
    'SERVER_ROOT',
    'STATE_LOCK',
    'apply_live_gamemode',
    'build_launch_config',
    'build_override_env',
    'clean_console_bytes',
    'configure',
    'console_output_has_map_error',
    'default_map_for_gamemode',
    'default_state',
    'get_console_log_path',
    'get_instance_launch_config',
    'get_instance_launch_env',
    'get_legacy_instances_dict',
    'get_log_file_size',
    'get_mode_badge_for_code',
    'infer_gamemode',
    'infer_type_badge',
    'is_real_server_deployed',
    'load_state',
    'make_instance_id',
    'now_str',
    'read_console_log_since',
    'read_console_log_tail',
    'record_instance_started',
    'refresh_instance_players_via_status',
    'resolve_gamemode_and_badge',
    'sanitize_single_line',
    'save_state',
    'send_pty_command',
    'serialize_instance',
    'suggest_next_port',
    'sync_extra_params_gamemode',
    'sync_pty_paths',
    'sync_with_real_server',
    'validate_or_generate_instance_key',
    'wait_console_log_output',
]
