import hashlib
import json
import os
import queue
import re
import select
import socket
import struct
import threading
import time
from datetime import datetime
from functools import wraps
from flask import Blueprint, Flask, Response, jsonify, redirect, render_template, request, session, url_for
from l4d2_maps import (
    build_legacy_flat_maps,
    clear_map_caches,
    get_campaigns_for_gamemode,
    lookup_map_info,
)
from pty_manager import clean_console_bytes, parse_extra_params, pty_manager

# 兼容集成现有项目的 logger 模块；独立运行时自动回退为轻量级控制台记录器
try:
    from logger import logger
except ImportError:
    class _FallbackLogger:
        def log_api_call(self, *args, **kwargs):
            pass

        def log_script_execution(self, *args, **kwargs):
            pass

    logger = _FallbackLogger()

console_bp = Blueprint('console', __name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SERVER_ROOT = os.getenv('SERVER_ROOT', '/home/steam/l4d2server')
LOGS_DIR = os.path.join(BASE_DIR, 'logs')
META_FILE_PATH = os.path.join(LOGS_DIR, 'instances_console_state.json')
NODE_ID = os.getenv('PANEL_NODE_ID') or socket.gethostname() or 'local-node'

pty_manager.configure(server_root=SERVER_ROOT, logs_dir=LOGS_DIR)

_STATE_LOCK = threading.Lock()
_ANSI_RE = re.compile(r'\x1b(?:\[[0-9;?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])')
_CTRL_RE = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')
_STEAM_ID_RE = re.compile(r'^(?:STEAM_[0-5]:[01]:\d+|\[U:1:\d+\])$')
_ADMIN_FLAGS_RE = re.compile(r'^[a-z]{1,26}$')
_GAMEMODE_CODE_RE = re.compile(r'^[a-zA-Z0-9_-]{1,32}$')
_MAP_CODE_RE = re.compile(r'^[a-zA-Z0-9_.-]{1,64}$')
_INSTANCE_KEY_RE = re.compile(r'^[\w][\w.-]{0,31}$')
_RESERVED_INSTANCE_KEYS = {'instances', 'configs'}
_STATUS_HUMAN_RE = re.compile(
    r'^#\s*(\d+)(?:\s+\d+)?\s+"(.*)"\s+'
    r'(STEAM_\d+:\d+:\d+|\[U:\d+:\d+\]|STEAM_ID_\w+)\s+'
    r'(\d+:\d+(?::\d+)?)\s+'
    r'(\d+)\s+'
    r'(\d+)\s+'
    r'(\S+)'
    r'(?:\s+(\d+))?'
    r'(?:\s+(\S+))?'
)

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

# 常用配置文件路径列表（合并实时扫描出的配置文件）
CONFIG_FILE_PATHS = [
    "left4dead2/cfg/server.cfg",
    "left4dead2/cfg/autoexec.cfg",
    "left4dead2/cfg/banned_user.cfg",
    "left4dead2/cfg/banned_ip.cfg",
    "left4dead2/cfg/sourcemod/sourcemod.cfg",
    "left4dead2/addons/sourcemod/configs/admins_simple.ini",
    "left4dead2/addons/sourcemod/configs/admins.cfg",
    "left4dead2/motd.txt",
    "left4dead2/host.txt",
]

CONFIG_SCAN_DIRS = [
    "left4dead2/cfg",
    "left4dead2/cfg/sourcemod",
    "left4dead2/addons/sourcemod/configs",
]
CONFIG_SCAN_EXTS = {'.cfg', '.ini', '.txt', '.vdf'}

ADMINS_SIMPLE_REL_PATH = "left4dead2/addons/sourcemod/configs/admins_simple.ini"
BANNED_USER_REL_PATH = "left4dead2/cfg/banned_user.cfg"


def _now_str() -> str:
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def _make_instance_id(key: str) -> str:
    return hashlib.md5(f"l4d2-panel-instance::{key}".encode('utf-8')).hexdigest()


def _sync_pty_paths() -> None:
    if pty_manager.server_root != SERVER_ROOT or pty_manager.logs_dir != LOGS_DIR:
        pty_manager.configure(server_root=SERVER_ROOT, logs_dir=LOGS_DIR)


def _is_real_server_deployed() -> bool:
    _sync_pty_paths()
    return pty_manager.is_server_deployed(SERVER_ROOT)


def _is_sourcemod_installed() -> bool:
    return (
        os.path.isfile(os.path.join(SERVER_ROOT, 'left4dead2/addons/metamod.vdf'))
        or os.path.isdir(os.path.join(SERVER_ROOT, 'left4dead2/addons/sourcemod'))
    )


def _is_map_vote_plugin_installed() -> bool:
    return os.path.isfile(
        os.path.join(SERVER_ROOT, 'left4dead2/addons/sourcemod/plugins/l4d2_map_vote.smx')
    )


def _console_output_has_map_error(lines: list) -> bool:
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


def _resolve_server_file(raw_path: str) -> tuple:
    """规范化并校验服务端相对文件路径，防止目录穿越。返回 (norm_rel_path, real_target_path)"""
    if not isinstance(raw_path, str):
        raise ValueError("无效的文件路径")
    norm = raw_path.replace('\\', '/').strip()
    while norm.startswith('./'):
        norm = norm[2:]
    if not norm or norm.startswith('/') or '\x00' in norm:
        raise ValueError("无效的配置文件路径")
    parts = [p for p in norm.split('/') if p]
    if not parts or any(p in {'.', '..'} for p in parts):
        raise ValueError("无效的配置文件路径")
    norm = '/'.join(parts)

    real_base = os.path.realpath(SERVER_ROOT)
    real_target = os.path.realpath(os.path.join(real_base, norm))
    try:
        common = os.path.commonpath([real_base, real_target])
    except ValueError:
        raise ValueError("无效的配置文件路径")
    if common != real_base or real_target == real_base:
        raise ValueError("无效的配置文件路径")
    return norm, real_target


def _discover_config_files() -> list:
    """返回预设配置路径与服务端目录中实际存在的配置文件列表"""
    real_base = os.path.realpath(SERVER_ROOT)
    seen = set()
    ordered_paths = []

    for rel in CONFIG_FILE_PATHS:
        if rel not in seen:
            seen.add(rel)
            ordered_paths.append(rel)

    if os.path.isdir(real_base):
        discovered = []
        for scan_dir in CONFIG_SCAN_DIRS:
            abs_dir = os.path.join(real_base, scan_dir)
            if not os.path.isdir(abs_dir):
                continue
            try:
                for entry in sorted(os.listdir(abs_dir)):
                    abs_entry = os.path.join(abs_dir, entry)
                    if not os.path.isfile(abs_entry):
                        continue
                    _, ext = os.path.splitext(entry)
                    if ext.lower() not in CONFIG_SCAN_EXTS:
                        continue
                    rel = f"{scan_dir}/{entry}"
                    if rel not in seen:
                        seen.add(rel)
                        discovered.append(rel)
            except OSError:
                continue
        ordered_paths.extend(discovered)

    items = []
    for rel in ordered_paths:
        abs_path = os.path.join(real_base, rel)
        exists = os.path.isfile(abs_path)
        size = 0
        if exists:
            try:
                size = os.path.getsize(abs_path)
            except OSError:
                size = 0
        items.append({
            "path": rel,
            "exists": exists,
            "size": size,
            "preset": rel in CONFIG_FILE_PATHS,
        })
    return items


def _get_console_log_path(instance_key: str) -> str:
    _sync_pty_paths()
    return pty_manager.get_log_path(instance_key)


def _clean_console_bytes(raw_bytes: bytes) -> list:
    return clean_console_bytes(raw_bytes)


def _get_log_file_size(instance_key: str) -> int:
    _sync_pty_paths()
    return pty_manager.get_log_size(instance_key)


def _read_console_log_tail(instance_key: str, max_lines: int = 300, max_bytes: int = 131072) -> tuple:
    _sync_pty_paths()
    return pty_manager.read_tail(instance_key, max_lines=max_lines, max_bytes=max_bytes)


def _read_console_log_since(instance_key: str, offset: int) -> tuple:
    _sync_pty_paths()
    return pty_manager.read_since(instance_key, offset)


def _wait_console_log_output(
    instance_key: str,
    start_offset: int,
    timeout: float = 1.1,
    stop_marker: str = None,
) -> tuple:
    """基于 PTY 内存环形缓冲与 threading.Condition 事件驱动等待输出，支持检测到结束标记后立即返回"""
    _sync_pty_paths()
    return pty_manager.wait_output(
        instance_key,
        start_offset=start_offset,
        timeout=timeout,
        stop_marker=stop_marker,
    )


def _format_duration(seconds: float) -> str:
    sec = max(0, int(seconds or 0))
    if sec < 60:
        return f"{sec}s"
    if sec < 3600:
        return f"{sec // 60}m"
    return f"{sec // 3600}h {(sec % 3600) // 60}m"


def _read_cstr(buf: bytes, pos: int) -> tuple:
    end = buf.find(b'\x00', pos)
    if end == -1:
        return buf[pos:].decode('utf-8', errors='replace'), len(buf)
    return buf[pos:end].decode('utf-8', errors='replace'), end + 1


def _get_local_query_hosts() -> list:
    """获取本机/容器候选查询地址（srcds_linux 在 Docker 中通常绑定到容器 eth0 IP 而非 127.0.0.1）"""
    candidates = []
    try:
        host_ip = socket.gethostbyname(socket.gethostname())
        if host_ip and host_ip not in candidates:
            candidates.append(host_ip)
    except OSError:
        pass
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.connect(('10.255.255.255', 1))
            iface_ip = probe.getsockname()[0]
            if iface_ip and iface_ip not in candidates:
                candidates.append(iface_ip)
        finally:
            probe.close()
    except OSError:
        pass
    if '127.0.0.1' not in candidates:
        candidates.append('127.0.0.1')
    return candidates


def _query_live_server(port_str: str) -> dict:
    """通过 Source Engine 原生 UDP A2S 协议查询本地实例的实时地图与在线玩家"""
    try:
        port = int(str(port_str).strip())
        if not (1 <= port <= 65535):
            return {}
    except (TypeError, ValueError):
        return {}

    info_req = b'\xff\xff\xff\xffTSource Engine Query\x00'
    for host in _get_local_query_hosts():
        result = {}
        addr = (host, port)
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.25)
        try:
            # 1. A2S_INFO
            sock.sendto(info_req, addr)
            resp, _ = sock.recvfrom(4096)
            if len(resp) >= 9 and resp[:5] == b'\xff\xff\xff\xffA':
                challenge = resp[5:9]
                sock.sendto(info_req + challenge, addr)
                resp, _ = sock.recvfrom(4096)

            if len(resp) <= 6 or resp[:5] != b'\xff\xff\xff\xffI':
                continue

            pos = 6  # skip header + protocol byte
            hostname, pos = _read_cstr(resp, pos)
            map_name, pos = _read_cstr(resp, pos)
            _, pos = _read_cstr(resp, pos)  # folder
            _, pos = _read_cstr(resp, pos)  # game
            if pos + 5 <= len(resp):
                pos += 2  # app id
                players_count = int(resp[pos])
                max_players = int(resp[pos + 1])
                bots_count = int(resp[pos + 2])
                result['hostname'] = hostname
                result['map'] = map_name
                result['players_online'] = max(0, players_count - bots_count) if bots_count <= players_count else players_count
                result['maxplayers'] = str(max_players)

            # 2. A2S_PLAYER
            try:
                sock.sendto(b'\xff\xff\xff\xffU\xff\xff\xff\xff', addr)
                p_resp, _ = sock.recvfrom(4096)
                if len(p_resp) >= 9 and p_resp[:5] == b'\xff\xff\xff\xffA':
                    p_challenge = p_resp[5:9]
                    sock.sendto(b'\xff\xff\xff\xffU' + p_challenge, addr)
                    p_resp, _ = sock.recvfrom(4096)

                if len(p_resp) >= 6 and p_resp[:5] == b'\xff\xff\xff\xffD':
                    count = p_resp[5]
                    pos = 6
                    players = []
                    for _ in range(count):
                        if pos >= len(p_resp):
                            break
                        slot_idx = p_resp[pos]
                        pos += 1
                        name, pos = _read_cstr(p_resp, pos)
                        if pos + 8 > len(p_resp):
                            break
                        score, duration = struct.unpack_from('<if', p_resp, pos)
                        pos += 8
                        if name:
                            players.append({
                                "id": slot_idx,
                                "userid": None,
                                "name": name,
                                "steam_id": "-",
                                "ping": None,
                                "score": score,
                                "connected": _format_duration(duration),
                            })
                    result['players'] = players
            except OSError:
                pass

            return result
        except OSError:
            continue
        finally:
            sock.close()

    return {}


def _parse_status_output(lines: list) -> dict:
    """解析 L4D2 控制台 status 命令输出，提取真实在线人类玩家（含 userid、SteamID、延迟、时长与 IP）"""
    if not lines:
        return {"parsed": False, "players": []}

    # 定位最后一次 status 输出块，避免旧日志干扰
    start_idx = 0
    for idx, line in enumerate(lines):
        s = line.strip()
        if s.startswith('hostname:') or s.startswith('# userid'):
            if s.startswith('hostname:'):
                start_idx = idx
    block = lines[start_idx:]

    parsed = False
    hostname = None
    map_name = None
    humans = None
    maxplayers = None
    players = []

    for line in block:
        s = line.strip()
        if not s:
            continue
        if s.startswith('hostname:'):
            hostname = s.split(':', 1)[1].strip()
            parsed = True
            continue
        m_map = re.match(r'^map\s*:\s*(\S+)', s)
        if m_map:
            map_name = m_map.group(1)
            parsed = True
            continue
        m_players = re.match(r'^players\s*:\s*(\d+)\s+humans?,\s*(\d+)\s+bots?\s*\((\d+)\s+max\)', s)
        if m_players:
            humans = int(m_players.group(1))
            maxplayers = m_players.group(3)
            parsed = True
            continue
        if s.startswith('# userid') or s == '#end':
            parsed = True
            continue
        if s.startswith('#'):
            # 跳过 BOT 行（例如: # 3 "Nick" BOT active）
            if re.search(r'"\s+BOT\b', s):
                parsed = True
                continue
            m_human = _STATUS_HUMAN_RE.match(s)
            if m_human:
                parsed = True
                userid = int(m_human.group(1))
                name = m_human.group(2)
                steam_id = m_human.group(3)
                connected = m_human.group(4)
                ping = int(m_human.group(5))
                loss = int(m_human.group(6))
                state = m_human.group(7)
                adr = m_human.group(9) or ''
                ip_addr = adr.split(':')[0] if ':' in adr else adr
                players.append({
                    "id": userid,
                    "userid": userid,
                    "name": name,
                    "steam_id": steam_id,
                    "ping": ping,
                    "loss": loss,
                    "state": state,
                    "connected": connected,
                    "ip": ip_addr,
                })

    result = {
        "parsed": parsed,
        "players": players,
    }
    if hostname:
        result["hostname"] = hostname
    if map_name:
        result["map"] = map_name
    if humans is not None:
        result["players_online"] = humans
    if maxplayers:
        result["maxplayers"] = maxplayers
    return result


def _merge_a2s_with_cached_players(a2s_players: list, cached_players: list) -> list:
    """后台 A2S 轮询刷新时保留此前通过 status 获取的 SteamID/userid/ping 信息"""
    by_name = {}
    for p in (cached_players or []):
        if isinstance(p, dict) and p.get('name'):
            by_name[p['name']] = p

    merged = []
    for p in a2s_players:
        prev = by_name.get(p.get('name'))
        if prev and prev.get('steam_id') and prev.get('steam_id') != '-':
            merged.append({
                **p,
                "userid": prev.get("userid"),
                "steam_id": prev.get("steam_id", "-"),
                "ping": prev.get("ping"),
                "ip": prev.get("ip", ""),
            })
        else:
            merged.append(p)
    return merged


def _sanitize_console_text(raw: str, max_len: int = 80) -> str:
    if not raw:
        return ''
    cleaned = re.sub(r'[\r\n"`$;]+', ' ', str(raw)).strip()
    return cleaned[:max_len]


def _validate_steam_id(raw: str) -> str:
    sid = (raw or '').strip()
    if not _STEAM_ID_RE.match(sid):
        raise ValueError("无效的 SteamID 格式（示例：STEAM_1:1:12345678 或 [U:1:12345678]）")
    return sid


def _read_admins_simple() -> list:
    """读取 SourceMod admins_simple.ini 中的管理员条目"""
    try:
        _, target = _resolve_server_file(ADMINS_SIMPLE_REL_PATH)
    except ValueError:
        return []
    if not os.path.isfile(target):
        return []

    admins = []
    entry_re = re.compile(r'^\s*"([^"]+)"\s+"([^"]+)"(?:\s*//\s*(.*))?$')
    try:
        with open(target, 'r', encoding='utf-8', errors='replace') as f:
            for raw_line in f:
                stripped = raw_line.strip()
                if not stripped or stripped.startswith('//') or stripped.startswith(';'):
                    continue
                m = entry_re.match(raw_line)
                if not m:
                    continue
                identity = m.group(1).strip()
                access = m.group(2).strip()
                remark = (m.group(3) or '').strip()
                immunity = 0
                flags = access
                if ':' in access:
                    imm_part, flag_part = access.split(':', 1)
                    if imm_part.strip().isdigit():
                        immunity = int(imm_part.strip())
                    flags = flag_part.strip()
                admins.append({
                    "steam_id": identity,
                    "access": access,
                    "immunity": immunity,
                    "flags": flags,
                    "remark": remark,
                })
    except OSError:
        return []
    return admins


def _upsert_admin_simple(steam_id: str, flags: str, immunity: int, remark: str = '') -> None:
    if not os.path.isdir(os.path.realpath(SERVER_ROOT)):
        raise RuntimeError("L4D2 服务端目录不存在，请先部署服务器")
    _, target = _resolve_server_file(ADMINS_SIMPLE_REL_PATH)
    os.makedirs(os.path.dirname(target), exist_ok=True)

    access_str = f"{immunity}:{flags}" if immunity > 0 else flags
    safe_remark = _sanitize_console_text(remark, max_len=60)
    new_line = f'"{steam_id}" "{access_str}"' + (f' // {safe_remark}' if safe_remark else '') + '\n'

    lines = []
    if os.path.isfile(target):
        with open(target, 'r', encoding='utf-8', errors='replace') as f:
            lines = f.readlines()
    else:
        lines = ['// SourceMod Simple Admins (managed by L4D2 Manager Panel)\n']

    replaced = False
    entry_re = re.compile(r'^\s*"([^"]+)"\s+"([^"]+)"')
    updated = []
    for line in lines:
        m = entry_re.match(line)
        if m and m.group(1).strip() == steam_id:
            if not replaced:
                updated.append(new_line)
                replaced = True
        else:
            updated.append(line)

    if not replaced:
        if updated and not updated[-1].endswith('\n'):
            updated[-1] += '\n'
        updated.append(new_line)

    with open(target, 'w', encoding='utf-8') as f:
        f.writelines(updated)


def _remove_admin_simple(steam_id: str) -> bool:
    _, target = _resolve_server_file(ADMINS_SIMPLE_REL_PATH)
    if not os.path.isfile(target):
        return False

    entry_re = re.compile(r'^\s*"([^"]+)"\s+"([^"]+)"')
    with open(target, 'r', encoding='utf-8', errors='replace') as f:
        lines = f.readlines()

    removed = False
    kept = []
    for line in lines:
        m = entry_re.match(line)
        if m and m.group(1).strip() == steam_id:
            removed = True
        else:
            kept.append(line)

    if removed:
        with open(target, 'w', encoding='utf-8') as f:
            f.writelines(kept)
    return removed


def _read_banned_users() -> list:
    """读取 left4dead2/cfg/banned_user.cfg 中的永久封禁列表"""
    try:
        _, target = _resolve_server_file(BANNED_USER_REL_PATH)
    except ValueError:
        return []
    if not os.path.isfile(target):
        return []

    bans = []
    seen = set()
    ban_re = re.compile(r'^\s*banid\s+(\d+)\s+(\S+)(?:\s*//\s*(.*))?$', re.IGNORECASE)
    try:
        with open(target, 'r', encoding='utf-8', errors='replace') as f:
            for raw_line in f:
                m = ban_re.match(raw_line.strip())
                if not m:
                    continue
                minutes = int(m.group(1))
                sid = m.group(2).strip()
                remark = (m.group(3) or '').strip()
                if sid in seen:
                    continue
                seen.add(sid)
                bans.append({
                    "steam_id": sid,
                    "minutes": minutes,
                    "remark": remark,
                })
    except OSError:
        return []
    return bans


def _upsert_banned_user(steam_id: str, minutes: int = 0, remark: str = '') -> None:
    if not os.path.isdir(os.path.realpath(SERVER_ROOT)):
        raise RuntimeError("L4D2 服务端目录不存在，请先部署服务器")
    _, target = _resolve_server_file(BANNED_USER_REL_PATH)
    os.makedirs(os.path.dirname(target), exist_ok=True)

    lines = []
    if os.path.isfile(target):
        with open(target, 'r', encoding='utf-8', errors='replace') as f:
            lines = f.readlines()

    ban_re = re.compile(r'^\s*banid\s+(\d+)\s+(\S+)', re.IGNORECASE)
    safe_remark = _sanitize_console_text(remark, max_len=60)
    new_line = f'banid {minutes} {steam_id}' + (f' // {safe_remark}' if safe_remark else '') + '\n'

    replaced = False
    updated = []
    for line in lines:
        m = ban_re.match(line.strip())
        if m and m.group(2).strip() == steam_id:
            if not replaced:
                updated.append(new_line)
                replaced = True
        else:
            updated.append(line)

    if not replaced:
        if updated and not updated[-1].endswith('\n'):
            updated[-1] += '\n'
        updated.append(new_line)

    with open(target, 'w', encoding='utf-8') as f:
        f.writelines(updated)


def _remove_banned_user(steam_id: str) -> bool:
    _, target = _resolve_server_file(BANNED_USER_REL_PATH)
    if not os.path.isfile(target):
        return False

    ban_re = re.compile(r'^\s*banid\s+(\d+)\s+(\S+)', re.IGNORECASE)
    with open(target, 'r', encoding='utf-8', errors='replace') as f:
        lines = f.readlines()

    removed = False
    kept = []
    for line in lines:
        m = ban_re.match(line.strip())
        if m and m.group(2).strip() == steam_id:
            removed = True
        else:
            kept.append(line)

    if removed:
        with open(target, 'w', encoding='utf-8') as f:
            f.writelines(kept)
    return removed


def _annotate_players_with_admins(players: list, admins: list) -> list:
    admin_map = {a['steam_id']: a for a in admins}
    result = []
    for p in players:
        sid = p.get('steam_id', '-')
        admin_entry = admin_map.get(sid)
        result.append({
            **p,
            "is_admin": bool(admin_entry),
            "admin_access": admin_entry['access'] if admin_entry else "",
        })
    return result


def _default_state() -> dict:
    return {
        "instances": {},
    }


def _load_state() -> dict:
    os.makedirs(LOGS_DIR, exist_ok=True)
    if os.path.exists(META_FILE_PATH):
        try:
            with open(META_FILE_PATH, 'r', encoding='utf-8') as f:
                data = json.load(f)
                if isinstance(data, dict) and isinstance(data.get('instances'), dict):
                    return data
        except (json.JSONDecodeError, OSError):
            pass
    state = _default_state()
    _save_state(state)
    return state


def _save_state(state: dict):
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


def _send_pty_command(instance_key: str, cmd: str, record_log: bool = True) -> dict:
    _sync_pty_paths()
    res = pty_manager.send_command(instance_key, cmd)
    if record_log:
        logger.log_script_execution(
            ['pty_send_command', instance_key, cmd],
            bool(res.get('success')),
            output=res.get('output') or res.get('message'),
            error_message=None if res.get('success') else res.get('message'),
        )
    return res


def _get_mode_badge_for_code(code: str) -> str:
    norm = (code or '').strip().lower()
    preset = _PRESET_BY_CODE.get(norm)
    if preset:
        return preset["value"]
    return f"自定义模式 ({norm})" if norm else "战役模式 (Coop)"


def _infer_gamemode(key: str = '', hostname: str = '', extra_params: str = '', type_badge: str = '') -> str:
    # 1. 优先从 extra_params 中提取显式 +mp_gamemode
    if extra_params:
        m_mp = re.search(r'(?:^|\s)[+-]?mp_gamemode\s+"?([a-zA-Z0-9_-]+)"?', extra_params, re.IGNORECASE)
        if m_mp:
            return m_mp.group(1).lower()

    # 2. 从已有 type_badge 匹配预设或历史别名
    badge = (type_badge or '').strip()
    if badge:
        if badge.lower() in _PRESET_BY_CODE:
            return badge.lower()
        if badge.lower() in _PRESET_BY_VALUE:
            return _PRESET_BY_VALUE[badge.lower()]["code"]
        m_custom = re.search(r'\(([a-zA-Z0-9_-]{2,32})\)', badge)
        if m_custom:
            candidate = m_custom.group(1).lower()
            if candidate in _PRESET_BY_CODE or candidate.startswith(('mutation', 'community')) or _GAMEMODE_CODE_RE.match(candidate):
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

    # 3. 从 extra_params 的 sv_gametypes 提取首个模式
    if extra_params:
        m_gt = re.search(r'sv_gametypes\s+"?([a-zA-Z0-9_-]+)', extra_params, re.IGNORECASE)
        if m_gt:
            return m_gt.group(1).lower()

    # 4. 从实例名称 / HostName 推断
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


def _resolve_gamemode_and_badge(raw_gamemode: str = None, raw_badge: str = None) -> tuple:
    """校验并解析前端传入的实例模式代码与显示标签，返回 (gamemode_code, display_badge)"""
    gm = (raw_gamemode or '').strip()
    badge = (raw_badge or '').strip()

    if gm:
        if gm.lower() in _PRESET_BY_VALUE:
            preset = _PRESET_BY_VALUE[gm.lower()]
            return preset["code"], preset["value"]
        if not _GAMEMODE_CODE_RE.match(gm):
            raise ValueError("无效的游戏模式代码，仅支持字母、数字、下划线和连字符（如 coop、versus、mutation4）")
        code = gm.lower()
        return code, _get_mode_badge_for_code(code)

    if badge:
        if badge.lower() in _PRESET_BY_VALUE:
            preset = _PRESET_BY_VALUE[badge.lower()]
            return preset["code"], preset["value"]
        if badge.lower() in _PRESET_BY_CODE:
            preset = _PRESET_BY_CODE[badge.lower()]
            return preset["code"], preset["value"]
        if _GAMEMODE_CODE_RE.match(badge):
            code = badge.lower()
            return code, _get_mode_badge_for_code(code)
        inferred = _infer_gamemode(type_badge=badge)
        return inferred, badge

    return 'coop', _get_mode_badge_for_code('coop')


def _sync_extra_params_gamemode(extra_params: str, new_gamemode: str) -> str:
    """当切换实例模式时同步更新额外参数中旧的 +sv_gametypes / +mp_gamemode，避免冲突"""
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


def _apply_live_gamemode(instance_key: str, gamemode: str, current_map: str) -> tuple:
    """向运行中的 L4D2 实例发送实时游戏模式切换指令（sv_gametypes + mp_gamemode + map 重载）"""
    start_offset = _get_log_file_size(instance_key)
    res_gt = _send_pty_command(instance_key, f'sv_gametypes "{gamemode}"')
    if not res_gt.get('success'):
        return False, [], start_offset, res_gt.get('message', '发送 sv_gametypes 指令失败')

    res_gm = _send_pty_command(instance_key, f'mp_gamemode {gamemode}')
    if not res_gm.get('success'):
        return False, [], start_offset, res_gm.get('message', '发送 mp_gamemode 指令失败')

    safe_map = (current_map or '').strip()
    if safe_map and _MAP_CODE_RE.match(safe_map):
        _send_pty_command(instance_key, f'map {safe_map} {gamemode}')

    new_logs, new_offset = _wait_console_log_output(instance_key, start_offset, timeout=1.0)
    return True, new_logs, new_offset, ''


def _infer_type_badge(key: str, hostname: str) -> str:
    return _get_mode_badge_for_code(_infer_gamemode(key=key, hostname=hostname))


def _default_map_for_gamemode(gamemode: str) -> str:
    gm = (gamemode or 'coop').strip().lower()
    if gm in {'survival', 'scavenge'}:
        return 'c1m4_atrium'
    return 'c1m1_hotel'


def _sanitize_single_line(raw: str, max_len: int = 120, strip_double_quotes: bool = False) -> str:
    if raw is None:
        return ''
    cleaned = re.sub(r'[\r\n\x00-\x1f\x7f]+', ' ', str(raw)).strip()
    if strip_double_quotes:
        cleaned = cleaned.replace('"', "'")
    return cleaned[:max_len]


def _validate_or_generate_instance_key(raw_key: str, state: dict, gamemode: str, port: str) -> str:
    candidate = (raw_key or '').strip()
    instances = state.get('instances', {})
    if candidate:
        if '..' in candidate or not _INSTANCE_KEY_RE.match(candidate):
            raise ValueError("实例标识仅支持中英文、数字、下划线、连字符或点号，且长度不超过 32 个字符")
        if len(candidate.encode('utf-8')) > 48:
            raise ValueError("实例标识过长（UTF-8 字节数不能超过 48），请适当缩短")
        if candidate.lower() in _RESERVED_INSTANCE_KEYS:
            raise ValueError(f"实例标识 '{candidate}' 为系统保留字，请更换其他标识")
        if candidate in instances:
            raise ValueError(f"实例标识 '{candidate}' 已存在，请更换其他标识")
        return candidate

    safe_gm = re.sub(r'[^a-z0-9_-]', '', (gamemode or 'coop').lower())[:16] or 'server'
    base_key = f"{safe_gm}_{port}"
    if base_key not in instances and base_key.lower() not in _RESERVED_INSTANCE_KEYS:
        return base_key
    idx = 2
    while f"{base_key}_{idx}" in instances:
        idx += 1
    return f"{base_key}_{idx}"


def _suggest_next_port(state: dict, base_port: int = 27015) -> str:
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


def _sync_with_real_server(state: dict, query_live: bool = False):
    """同步面板持久化实例列表与内存原生 PTY 进程运行状态（O(1) 无子进程开销）"""
    _sync_pty_paths()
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
            inst['gamemode'] = _infer_gamemode(
                key=key,
                hostname=inst.get('hostname', ''),
                extra_params=inst.get('extra_params', ''),
                type_badge=inst.get('type_badge', ''),
            )
        if not inst.get('type_badge'):
            inst['type_badge'] = _get_mode_badge_for_code(inst['gamemode'])
        if not is_running:
            inst['players'] = []
            inst.pop('players_online_override', None)
            continue

        if query_live:
            live = _query_live_server(inst.get('port'))
            if live:
                if live.get('map'):
                    inst['map'] = live['map']
                if 'players' in live:
                    inst['players'] = _merge_a2s_with_cached_players(live['players'], inst.get('players', []))
                if 'players_online' in live:
                    inst['players_online_override'] = live['players_online']
            else:
                inst.pop('players_online_override', None)
        else:
            inst.pop('players_online_override', None)


def _console_login_required(f):
    """兼容主面板 session['logged_in']；当设置 CONSOLE_AUTH_DISABLED=1 时允许免登录调试"""
    @wraps(f)
    def wrapper(*args, **kwargs):
        if os.getenv('CONSOLE_AUTH_DISABLED', '0') == '1':
            return f(*args, **kwargs)
        if 'logged_in' not in session:
            if request.path.startswith('/api/'):
                return jsonify({"success": False, "message": "登录已过期，请刷新页面重新登录"}), 401
            return redirect('/login')
        return f(*args, **kwargs)
    return wrapper


def _serialize_instance(inst: dict) -> dict:
    is_running = inst.get("status") == "running"
    players = inst.get("players", []) if is_running else []
    players_online = inst.get("players_online_override", len(players)) if is_running else 0
    gamemode = inst.get("gamemode") or _infer_gamemode(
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
        "type_badge": inst.get("type_badge") or _get_mode_badge_for_code(gamemode),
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
        "instance_id": inst.get("instance_id") or _make_instance_id(inst["key"]),
        "node_id": inst.get("node_id") or NODE_ID,
        "players_online": players_online,
        "players": players,
        "tasks": inst.get("tasks", []),
        "real_deployed": _is_real_server_deployed(),
    }


def _build_launch_config(inst: dict) -> dict:
    gamemode = inst.get("gamemode") or _infer_gamemode(
        key=inst.get("key", ""),
        hostname=inst.get("hostname", ""),
        extra_params=inst.get("extra_params", ""),
        type_badge=inst.get("type_badge", ""),
    )
    port = str(inst.get("port", "27015")).strip() or "27015"
    hostname = _sanitize_single_line(
        inst.get("hostname") or inst.get("name") or "L4D2 Server",
        max_len=120,
        strip_double_quotes=False,
    ) or "L4D2 Server"
    map_code = str(inst.get("map", "")).strip() or _default_map_for_gamemode(gamemode)
    maxplayers = str(inst.get("maxplayers", "8")).strip() or "8"
    extra_params = _sanitize_single_line(inst.get("extra_params", ""), max_len=512)
    return {
        "port": port,
        "hostname": hostname,
        "map": map_code,
        "maxplayers": maxplayers,
        "gamemode": gamemode,
        "extra_params": extra_params,
    }


def _build_override_env(inst: dict) -> dict:
    cfg = _build_launch_config(inst)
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


def get_legacy_instances_dict() -> dict:
    """兼容旧版 /api/instances 路由，基于面板持久化配置返回实例字典"""
    with _STATE_LOCK:
        state = _load_state()
        _sync_with_real_server(state, query_live=False)
        _save_state(state)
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


def get_instance_launch_config(instance_key: str):
    """获取指定实例的原生 PTY 数组启动配置字典（供 app.py 等调用），不存在时返回 None"""
    with _STATE_LOCK:
        state = _load_state()
        inst = state.get('instances', {}).get(instance_key)
        if not inst:
            return None
        return _build_launch_config(inst)


def record_instance_started(instance_key: str) -> None:
    """当通过外部兼容接口（如 /api/action）启动或重启实例后，同步更新启动计数与时间戳"""
    with _STATE_LOCK:
        state = _load_state()
        inst = state.get('instances', {}).get(instance_key)
        if inst:
            inst['start_count'] = int(inst.get('start_count', 0)) + 1
            inst['last_started_at'] = _now_str()
            inst['players'] = []
            _sync_with_real_server(state, query_live=False)
            _save_state(state)


def get_instance_launch_env(instance_key: str):
    """获取指定实例的启动环境变量（兼容保留），实例不存在时返回 None"""
    with _STATE_LOCK:
        state = _load_state()
        inst = state.get('instances', {}).get(instance_key)
        if not inst:
            return None
        return _build_override_env(inst)


def _refresh_instance_players_via_status(state: dict, instance_key: str) -> tuple:
    """对运行中实例执行 status 命令以获取精确在线玩家列表，失败时回退到 A2S 查询"""
    inst = state['instances'][instance_key]
    if inst.get('status') != 'running' or not _is_real_server_deployed():
        inst['players'] = []
        inst.pop('players_online_override', None)
        return [], [], _get_log_file_size(instance_key)

    start_offset = _get_log_file_size(instance_key)
    res = _send_pty_command(instance_key, 'status', record_log=False)
    new_logs = []
    new_offset = start_offset

    if res.get('success'):
        new_logs, new_offset = _wait_console_log_output(
            instance_key, start_offset, timeout=1.2, stop_marker='#end'
        )
        parsed = _parse_status_output(new_logs)
        if parsed.get('parsed'):
            inst['players'] = parsed['players']
            if 'players_online' in parsed:
                inst['players_online_override'] = parsed['players_online']
            else:
                inst['players_online_override'] = len(parsed['players'])
            if parsed.get('map'):
                inst['map'] = parsed['map']
            return inst['players'], new_logs, new_offset

    # 若 status 暂未输出（如刚启动），回退使用 A2S 协议查询
    live = _query_live_server(inst.get('port'))
    if live:
        if live.get('map'):
            inst['map'] = live['map']
        if 'players' in live:
            inst['players'] = _merge_a2s_with_cached_players(live['players'], inst.get('players', []))
        if 'players_online' in live:
            inst['players_online_override'] = live['players_online']
    return inst.get('players', []), new_logs, new_offset


# ==================== 页面路由 ====================

@console_bp.route('/console')
@console_bp.route('/console/<instance_key>')
@_console_login_required
def console_page(instance_key=None):
    with _STATE_LOCK:
        state = _load_state()
        _sync_with_real_server(state, query_live=False)
        keys = list(state['instances'].keys())
        default_key = keys[0] if keys else ''
        selected_key = instance_key if instance_key in state['instances'] else (
            request.args.get('instance') if request.args.get('instance') in state['instances'] else default_key
        )
        _save_state(state)
    return render_template('console.html', initial_instance=selected_key)


# ==================== 静态路径 API（必须置于动态 <instance_key> 之前） ====================

@console_bp.route('/api/console/instances', methods=['GET', 'POST'])
@_console_login_required
def api_console_instances():
    if request.method == 'GET':
        logger.log_api_call('/api/console/instances', 'GET')
        with _STATE_LOCK:
            state = _load_state()
            _sync_with_real_server(state, query_live=True)
            _save_state(state)
            items = [_serialize_instance(inst) for inst in state['instances'].values()]
            suggested_port = _suggest_next_port(state)
        default_gm = items[0].get('gamemode', 'coop') if items else 'coop'
        catalog = get_campaigns_for_gamemode(SERVER_ROOT, gamemode=default_gm, app_base_dir=BASE_DIR)
        return jsonify({
            "success": True,
            "instances": items,
            "suggested_port": suggested_port,
            "maps": build_legacy_flat_maps(catalog["campaigns"]),
            "campaigns": catalog["campaigns"],
            "map_counts": catalog["counts"],
            "mode_presets": INSTANCE_MODE_PRESETS,
        })

    body = request.get_json(silent=True) or {}
    logger.log_api_call('/api/console/instances', 'POST', body)

    raw_name = _sanitize_single_line(body.get('name'), max_len=64)
    if not raw_name:
        return jsonify({"success": False, "message": "实例名称不能为空"}), 400

    raw_gm = str(body.get('gamemode') or '').strip()
    raw_badge = str(body.get('type_badge') or '').strip()
    try:
        gamemode, type_badge = _resolve_gamemode_and_badge(raw_gm or 'coop', raw_badge)
    except ValueError as exc:
        return jsonify({"success": False, "message": str(exc)}), 400

    with _STATE_LOCK:
        state = _load_state()
        _sync_with_real_server(state, query_live=False)

        raw_port = str(body.get('port') or '').strip()
        if not raw_port:
            port_str = _suggest_next_port(state)
        else:
            try:
                p_num = int(raw_port)
                if not (1 <= p_num <= 65535):
                    return jsonify({"success": False, "message": "监听端口必须为 1-65535 之间的整数"}), 400
                port_str = str(p_num)
            except ValueError:
                return jsonify({"success": False, "message": "监听端口格式无效"}), 400

        raw_maxp = str(body.get('maxplayers') or '8').strip()
        try:
            mp_num = int(raw_maxp)
            if not (1 <= mp_num <= 32):
                return jsonify({"success": False, "message": "最大玩家数必须为 1-32 之间的整数"}), 400
            maxplayers_str = str(mp_num)
        except ValueError:
            return jsonify({"success": False, "message": "最大玩家数格式无效"}), 400

        try:
            instance_key = _validate_or_generate_instance_key(
                body.get('key'), state, gamemode=gamemode, port=port_str
            )
        except ValueError as exc:
            return jsonify({"success": False, "message": str(exc)}), 400

        raw_map = str(body.get('map') or '').strip()
        if not raw_map:
            map_code = _default_map_for_gamemode(gamemode)
        else:
            if '..' in raw_map or not _MAP_CODE_RE.match(raw_map):
                return jsonify({"success": False, "message": "无效的启动地图代码"}), 400
            catalog = get_campaigns_for_gamemode(SERVER_ROOT, gamemode=gamemode, app_base_dir=BASE_DIR)
            map_code = catalog["bsp_case_map"].get(raw_map.lower(), raw_map)

        hostname = _sanitize_single_line(
            body.get('hostname') or raw_name,
            max_len=120,
            strip_double_quotes=False,
        ) or raw_name
        io_encoding = _sanitize_single_line(body.get('io_encoding') or 'UTF-8 / UTF-8', max_len=32) or 'UTF-8 / UTF-8'
        expires_raw = _sanitize_single_line(body.get('expires_at') or '', max_len=40)
        expires_at = expires_raw if expires_raw else '永久有效'
        extra_params = _sanitize_single_line(body.get('extra_params') or '', max_len=512)
        try:
            parse_extra_params(extra_params)
        except ValueError as exc:
            return jsonify({"success": False, "message": str(exc)}), 400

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
            "created_at": _now_str(),
            "expires_at": expires_at,
            "last_started_at": "-",
            "io_encoding": io_encoding,
            "instance_id": _make_instance_id(instance_key),
            "node_id": NODE_ID,
            "players": [],
            "tasks": [],
        }

        state['instances'][instance_key] = new_inst
        if isinstance(state.get('deleted_keys'), list) and instance_key in state['deleted_keys']:
            state['deleted_keys'].remove(instance_key)
        _save_state(state)
        serialized = _serialize_instance(new_inst)

    return jsonify({
        "success": True,
        "message": f"实例「{raw_name}」已创建",
        "instance": serialized,
    }), 201


@console_bp.route('/api/console/configs', methods=['GET', 'POST'])
@_console_login_required
def api_console_configs():
    real_base = os.path.realpath(SERVER_ROOT)
    server_deployed = os.path.isdir(real_base)

    if request.method == 'GET':
        file_path = request.args.get('path')
        if not file_path:
            file_items = _discover_config_files()
            return jsonify({
                "success": True,
                "files": [item["path"] for item in file_items],
                "file_items": file_items,
                "server_deployed": server_deployed,
            })

        try:
            norm_path, real_target = _resolve_server_file(file_path)
        except ValueError as exc:
            return jsonify({"success": False, "message": str(exc)}), 400

        if os.path.isfile(real_target):
            try:
                with open(real_target, 'r', encoding='utf-8', errors='replace') as f:
                    content = f.read()
                size = os.path.getsize(real_target)
            except OSError as exc:
                return jsonify({"success": False, "message": f"读取配置文件失败: {exc}"}), 500
            return jsonify({
                "success": True,
                "path": norm_path,
                "content": content,
                "exists": True,
                "size": size,
                "server_deployed": server_deployed,
            })
        return jsonify({
            "success": True,
            "path": norm_path,
            "content": "",
            "exists": False,
            "size": 0,
            "server_deployed": server_deployed,
        })

    body = request.get_json(silent=True) or {}
    raw_path = body.get('path') or ''
    content = body.get('content', '')
    exec_instance = (body.get('exec_instance') or '').strip()

    try:
        norm_path, real_target = _resolve_server_file(raw_path)
    except ValueError as exc:
        return jsonify({"success": False, "message": str(exc)}), 400

    if not server_deployed:
        return jsonify({"success": False, "message": "L4D2 服务端目录不存在，请先部署服务器"}), 400

    try:
        os.makedirs(os.path.dirname(real_target), exist_ok=True)
        with open(real_target, 'w', encoding='utf-8') as f:
            f.write(content)
        size = os.path.getsize(real_target)
    except OSError as exc:
        return jsonify({"success": False, "message": f"保存配置文件失败: {exc}"}), 500

    logger.log_api_call('/api/console/configs', 'POST', {'path': norm_path})

    applied_note = ""
    if exec_instance:
        with _STATE_LOCK:
            state = _load_state()
            _sync_with_real_server(state, query_live=False)
            inst = state['instances'].get(exec_instance)
            if inst and inst.get('status') == 'running' and _is_real_server_deployed():
                if norm_path == ADMINS_SIMPLE_REL_PATH:
                    res = _send_pty_command(exec_instance, 'sm_reloadadmins')
                    if res.get('success'):
                        applied_note = "，已发送 sm_reloadadmins 重载管理员"
                elif norm_path.startswith('left4dead2/cfg/') and norm_path.endswith('.cfg'):
                    cfg_sub = norm_path[len('left4dead2/cfg/'):]
                    safe_cfg = _sanitize_console_text(cfg_sub, max_len=120)
                    if safe_cfg:
                        res = _send_pty_command(exec_instance, f'exec {safe_cfg}')
                        if res.get('success'):
                            applied_note = f"，已发送 exec {safe_cfg}"

    return jsonify({
        "success": True,
        "path": norm_path,
        "exists": True,
        "size": size,
        "message": f"配置文件 {norm_path} 已保存 (UTF-8){applied_note}",
    })


# ==================== 实例控制台核心 API ====================

@console_bp.route('/api/console/<instance_key>', methods=['GET'])
@_console_login_required
def api_console_detail(instance_key):
    with _STATE_LOCK:
        state = _load_state()
        _sync_with_real_server(state, query_live=True)
        inst = state['instances'].get(instance_key)
        if not inst:
            return jsonify({"success": False, "message": f"实例 '{instance_key}' 不存在"}), 404
        _save_state(state)
        payload = _serialize_instance(inst)
        logs, log_offset = _read_console_log_tail(instance_key, max_lines=300)
        payload['logs'] = logs
    catalog = get_campaigns_for_gamemode(
        SERVER_ROOT, gamemode=payload.get('gamemode', 'coop'), app_base_dir=BASE_DIR
    )
    return jsonify({
        "success": True,
        "instance": payload,
        "log_offset": log_offset,
        "maps": build_legacy_flat_maps(catalog["campaigns"]),
        "campaigns": catalog["campaigns"],
        "map_counts": catalog["counts"],
        "mode_presets": INSTANCE_MODE_PRESETS,
    })


@console_bp.route('/api/console/<instance_key>', methods=['DELETE'])
@_console_login_required
def api_console_delete_instance(instance_key):
    logger.log_api_call(f'/api/console/{instance_key}', 'DELETE')
    with _STATE_LOCK:
        state = _load_state()
        _sync_with_real_server(state, query_live=False)
        inst = state['instances'].get(instance_key)
        if not inst:
            return jsonify({"success": False, "message": f"实例 '{instance_key}' 不存在"}), 404

        _sync_pty_paths()
        pty_manager.remove_instance(instance_key, delete_log=True)

        inst_name = inst.get('name', instance_key)
        del state['instances'][instance_key]
        state.pop('deleted_keys', None)
        _save_state(state)
        return jsonify({
            "success": True,
            "message": f"实例「{inst_name}」已删除",
        })


@console_bp.route('/api/console/<instance_key>/power', methods=['POST'])
@_console_login_required
def api_console_power(instance_key):
    body = request.get_json(silent=True) or {}
    operation = (body.get('operation') or '').strip().lower()
    if operation not in {'start', 'stop', 'restart', 'terminate'}:
        return jsonify({"success": False, "message": "无效的电源控制指令"}), 400

    logger.log_api_call(f'/api/console/{instance_key}/power', 'POST', {'operation': operation})

    with _STATE_LOCK:
        state = _load_state()
        _sync_with_real_server(state, query_live=False)
        inst = state['instances'].get(instance_key)
        if not inst:
            return jsonify({"success": False, "message": f"实例 '{instance_key}' 不存在"}), 404

        if not _is_real_server_deployed():
            return jsonify({"success": False, "message": "L4D2 服务端文件尚未部署（未找到 srcds_run），无法执行电源控制"}), 400

        if operation in {'start', 'restart'}:
            target_port = str(inst.get('port', '')).strip()
            for other_key, other_inst in state['instances'].items():
                if other_key == instance_key:
                    continue
                if other_inst.get('status') == 'running' and str(other_inst.get('port', '')).strip() == target_port:
                    other_name = other_inst.get('name', other_key)
                    return jsonify({
                        "success": False,
                        "message": f"监听端口 {target_port} 已被运行中的实例「{other_name}」占用，请先停止该实例或修改端口",
                    }), 400

        req_offset = body.get('offset')
        if isinstance(req_offset, int) and req_offset >= 0:
            start_offset = req_offset
        else:
            start_offset = _get_log_file_size(instance_key)

        launch_cfg = _build_launch_config(inst)
        _sync_pty_paths()

        if operation == 'start':
            res = pty_manager.start(instance_key, launch_cfg, server_root=SERVER_ROOT)
            if not res['success']:
                return jsonify({"success": False, "message": res['message']}), 400
            inst['start_count'] = int(inst.get('start_count', 0)) + 1
            inst['last_started_at'] = _now_str()
            inst['players'] = []
            msg = f"实例「{inst['name']}」已启动"

        elif operation == 'stop':
            if inst['status'] == 'running':
                res = pty_manager.stop(instance_key)
                if not res['success']:
                    return jsonify({"success": False, "message": res['message']}), 400
            inst['players'] = []
            msg = f"实例「{inst['name']}」已停止"

        elif operation == 'restart':
            res = pty_manager.restart(instance_key, launch_cfg, server_root=SERVER_ROOT)
            if not res['success']:
                return jsonify({"success": False, "message": res['message']}), 400
            inst['start_count'] = int(inst.get('start_count', 0)) + 1
            inst['last_started_at'] = _now_str()
            inst['players'] = []
            msg = f"实例「{inst['name']}」已重启"

        elif operation == 'terminate':
            res = pty_manager.terminate(instance_key)
            if not res['success']:
                return jsonify({"success": False, "message": res['message']}), 400
            inst['players'] = []
            msg = f"实例「{inst['name']}」已被强制终止"

        _sync_with_real_server(state, query_live=False)
        inst = state['instances'][instance_key]
        new_logs, log_offset = _read_console_log_since(instance_key, start_offset)
        _save_state(state)
        return jsonify({
            "success": True,
            "message": msg,
            "new_logs": new_logs,
            "log_offset": log_offset,
            "instance": _serialize_instance(inst),
        })


@console_bp.route('/api/console/<instance_key>/command', methods=['POST'])
@_console_login_required
def api_console_command(instance_key):
    body = request.get_json(silent=True) or {}
    raw_cmd = (body.get('command') or '').strip()
    if not raw_cmd:
        return jsonify({"success": False, "message": "命令不能为空"}), 400

    logger.log_api_call(f'/api/console/{instance_key}/command', 'POST', {'command': raw_cmd})

    with _STATE_LOCK:
        state = _load_state()
        _sync_with_real_server(state, query_live=False)
        inst = state['instances'].get(instance_key)
        if not inst:
            return jsonify({"success": False, "message": "实例不存在"}), 404

        if not _is_real_server_deployed():
            return jsonify({"success": False, "message": "L4D2 服务端尚未部署，无法发送控制台指令"}), 400

        if inst['status'] != 'running':
            return jsonify({"success": False, "message": "实例当前未运行，请先启动实例后再发送控制台指令"}), 400

        req_offset = body.get('offset')
        current_size = _get_log_file_size(instance_key)
        if isinstance(req_offset, int) and 0 <= req_offset <= current_size:
            start_offset = req_offset
        else:
            start_offset = current_size

        res = _send_pty_command(instance_key, raw_cmd)
        if not res['success']:
            _sync_with_real_server(state, query_live=False)
            _save_state(state)
            return jsonify({"success": False, "message": res['message']}), 400

        parts = raw_cmd.split()
        cmd_head = parts[0].lower()
        stop_marker = '#end' if cmd_head == 'status' else None
        real_lines, new_offset = _wait_console_log_output(
            instance_key, start_offset, timeout=1.1, stop_marker=stop_marker
        )

        if cmd_head in {'changelevel', 'map'} and len(parts) >= 2:
            if not _console_output_has_map_error(real_lines):
                inst['map'] = parts[1].strip('"')
                if cmd_head == 'map' and len(parts) >= 3 and _GAMEMODE_CODE_RE.match(parts[2].strip('"')):
                    new_gm = parts[2].strip('"').lower()
                    inst['gamemode'] = new_gm
                    inst['type_badge'] = _get_mode_badge_for_code(new_gm)
        elif cmd_head in {'sm_reload_vpk', 'sm_update_vpk', 'update_addon_paths', 'mission_reload'}:
            clear_map_caches()
        elif cmd_head == 'mp_gamemode' and len(parts) >= 2 and _GAMEMODE_CODE_RE.match(parts[1].strip('"')):
            new_gm = parts[1].strip('"').lower()
            inst['gamemode'] = new_gm
            inst['type_badge'] = _get_mode_badge_for_code(new_gm)
        elif cmd_head == 'quit':
            pty_manager.wait_exit(instance_key, timeout=1.0)
            real_lines, new_offset = _read_console_log_since(instance_key, start_offset)

        if cmd_head == 'status':
            parsed = _parse_status_output(real_lines)
            if parsed.get('parsed'):
                inst['players'] = parsed['players']
                inst['players_online_override'] = parsed.get('players_online', len(parsed['players']))
                if parsed.get('map'):
                    inst['map'] = parsed['map']

        _sync_with_real_server(state, query_live=(cmd_head not in {'status', 'changelevel', 'map'}))
        inst = state['instances'][instance_key]
        _save_state(state)

        return jsonify({
            "success": True,
            "new_logs": real_lines,
            "log_offset": new_offset,
            "instance": _serialize_instance(inst),
        })


def _extract_client_socket(environ: dict):
    """尝试从 WSGI environ 提取底层客户端 socket，以便在空闲期即时探测对端断开 (FIN)。"""
    sock = environ.get('gunicorn.socket') or environ.get('werkzeug.socket')
    if sock is not None and hasattr(sock, 'fileno'):
        return sock
    wsgi_input = environ.get('wsgi.input')
    for attr_chain in (('raw', '_sock'), ('_sock',), ('stream', 'raw', '_sock')):
        cur = wsgi_input
        for attr in attr_chain:
            cur = getattr(cur, attr, None)
            if cur is None:
                break
        if cur is not None and hasattr(cur, 'fileno'):
            return cur
    return None


def _is_client_disconnected(sock) -> bool:
    if sock is None:
        return False
    try:
        if sock.fileno() < 0:
            return True
        rlist, _, _ = select.select([sock], [], [], 0)
        if not rlist:
            return False
        msg_dontwait = getattr(socket, 'MSG_DONTWAIT', 0)
        data = sock.recv(1, socket.MSG_PEEK | msg_dontwait)
        return data == b''
    except BlockingIOError:
        return False
    except (OSError, ValueError):
        return True


def _format_sse_message(payload: dict, event_id: int = None) -> str:
    data_str = json.dumps(payload, ensure_ascii=False)
    if event_id is not None:
        return f"id: {event_id}\ndata: {data_str}\n\n"
    return f"data: {data_str}\n\n"


@console_bp.route('/api/console/<instance_key>/stream', methods=['GET'])
@_console_login_required
def api_console_stream(instance_key):
    """基于原生 PTY 内存队列的 Flask SSE 实时控制台日志推送流接口"""
    _sync_pty_paths()
    if not pty_manager.is_running(instance_key):
        with _STATE_LOCK:
            state = _load_state()
            if instance_key not in state.get('instances', {}):
                return jsonify({"success": False, "message": f"实例 '{instance_key}' 不存在"}), 404

    last_event_id = (request.headers.get('Last-Event-ID') or '').strip()
    raw_offset = (request.args.get('offset') or '').strip()
    resume_offset = None
    if last_event_id.isdigit():
        resume_offset = int(last_event_id)
    elif raw_offset.isdigit():
        resume_offset = int(raw_offset)

    client_sock = _extract_client_socket(request.environ)

    def generate():
        sub = pty_manager.subscribe(instance_key)
        try:
            cur_running = pty_manager.is_running(instance_key)
            cur_offset = pty_manager.get_log_size(instance_key)
            last_sent_offset = cur_offset

            yield "retry: 2000\n"
            if resume_offset is not None and 0 <= resume_offset < cur_offset:
                catchup_lines, catchup_offset = pty_manager.read_since(instance_key, resume_offset)
                last_sent_offset = catchup_offset
                yield _format_sse_message({
                    "type": "connected",
                    "status": "running" if cur_running else "stopped",
                    "log_offset": catchup_offset,
                }, event_id=catchup_offset)
                if catchup_lines:
                    yield _format_sse_message({
                        "type": "log",
                        "lines": catchup_lines,
                        "start_offset": resume_offset,
                        "log_offset": catchup_offset,
                    }, event_id=catchup_offset)
            else:
                yield _format_sse_message({
                    "type": "connected",
                    "status": "running" if cur_running else "stopped",
                    "log_offset": cur_offset,
                }, event_id=cur_offset)

            idle_ticks = 0
            while True:
                if _is_client_disconnected(client_sock):
                    break
                try:
                    event = sub.get(timeout=0.4)
                except queue.Empty:
                    if _is_client_disconnected(client_sock):
                        break
                    idle_ticks += 1
                    # 每 ~10 秒发送一次标准 SSE 注释心跳，既防反向代理超时又能通过写操作感知断连
                    if idle_ticks >= 25:
                        idle_ticks = 0
                        yield ": heartbeat\n\n"
                    continue

                if event is None:
                    break

                idle_ticks = 0
                ev_type = event.get('type')
                ev_offset = event.get('log_offset')
                if ev_type == 'log' and isinstance(ev_offset, int) and ev_offset <= last_sent_offset:
                    continue
                if isinstance(ev_offset, int):
                    last_sent_offset = max(last_sent_offset, ev_offset)
                yield _format_sse_message(
                    event,
                    event_id=ev_offset if isinstance(ev_offset, int) else None,
                )
        except GeneratorExit:
            pass
        finally:
            pty_manager.unsubscribe(instance_key, sub)

    return Response(
        generate(),
        mimetype='text/event-stream',
        headers={
            'Cache-Control': 'no-cache, no-transform',
            'X-Accel-Buffering': 'no',
        },
    )


@console_bp.route('/api/console/<instance_key>/stream_tick', methods=['POST'])
@_console_login_required
def api_console_stream_tick(instance_key):
    """按字节偏移增量拉取真实服务端控制台日志"""
    body = request.get_json(silent=True) or {}
    req_offset = body.get('offset')

    with _STATE_LOCK:
        state = _load_state()
        _sync_with_real_server(state, query_live=True)
        inst = state['instances'].get(instance_key)
        if not inst:
            return jsonify({"success": False, "message": "实例不存在"}), 404

        if isinstance(req_offset, int) and req_offset >= 0:
            new_logs, new_offset = _read_console_log_since(instance_key, req_offset)
        else:
            new_logs, new_offset = [], _get_log_file_size(instance_key)

        _save_state(state)
        return jsonify({
            "success": True,
            "new_logs": new_logs,
            "log_offset": new_offset,
            "instance": _serialize_instance(inst),
        })


# ==================== 玩家查询与管理 API（查询、踢出、封禁/解封、管理员） ====================

@console_bp.route('/api/console/<instance_key>/players', methods=['GET'])
@_console_login_required
def api_console_players(instance_key):
    with _STATE_LOCK:
        state = _load_state()
        _sync_with_real_server(state, query_live=False)
        inst = state['instances'].get(instance_key)
        if not inst:
            return jsonify({"success": False, "message": f"实例 '{instance_key}' 不存在"}), 404

        is_running = inst.get('status') == 'running' and _is_real_server_deployed()
        if is_running:
            players, new_logs, new_offset = _refresh_instance_players_via_status(state, instance_key)
        else:
            inst['players'] = []
            inst.pop('players_online_override', None)
            players, new_logs, new_offset = [], [], _get_log_file_size(instance_key)

        admins = _read_admins_simple()
        bans = _read_banned_users()
        annotated_players = _annotate_players_with_admins(players, admins)
        inst['players'] = annotated_players
        _save_state(state)

        return jsonify({
            "success": True,
            "is_running": is_running,
            "players": annotated_players,
            "admins": admins,
            "bans": bans,
            "sm_installed": _is_sourcemod_installed(),
            "new_logs": new_logs,
            "log_offset": new_offset,
            "instance": _serialize_instance(inst),
        })


@console_bp.route('/api/console/<instance_key>/players/kick', methods=['POST'])
@_console_login_required
def api_console_kick_player(instance_key):
    body = request.get_json(silent=True) or {}
    userid = body.get('userid')
    name = _sanitize_console_text(body.get('name') or '', max_len=64)
    reason = _sanitize_console_text(body.get('reason') or '', max_len=80)

    if userid is None and not name:
        return jsonify({"success": False, "message": "缺少玩家信息（userid 或昵称）"}), 400

    logger.log_api_call(f'/api/console/{instance_key}/players/kick', 'POST', {
        'userid': userid, 'name': name, 'reason': reason
    })

    with _STATE_LOCK:
        state = _load_state()
        _sync_with_real_server(state, query_live=False)
        inst = state['instances'].get(instance_key)
        if not inst:
            return jsonify({"success": False, "message": "实例不存在"}), 404
        if inst.get('status') != 'running':
            return jsonify({"success": False, "message": "实例当前未运行，无法踢出玩家"}), 400

        start_offset = _get_log_file_size(instance_key)
        if userid is not None and str(userid).isdigit():
            uid_int = int(userid)
            cmd = f'kickid {uid_int} "{reason}"' if reason else f'kickid {uid_int}'
        else:
            cmd = f'kick "{name}"'

        res = _send_pty_command(instance_key, cmd)
        if not res.get('success'):
            return jsonify({"success": False, "message": res.get('message', '踢出失败')}), 400

        _wait_console_log_output(instance_key, start_offset, timeout=0.35)
        players, _, _ = _refresh_instance_players_via_status(state, instance_key)
        admins = _read_admins_simple()
        annotated_players = _annotate_players_with_admins(players, admins)
        inst['players'] = annotated_players
        new_logs, new_offset = _read_console_log_since(instance_key, start_offset)
        _save_state(state)

        target_label = name or f"#{userid}"
        return jsonify({
            "success": True,
            "message": f"已踢出玩家 {target_label}",
            "players": annotated_players,
            "new_logs": new_logs,
            "log_offset": new_offset,
            "instance": _serialize_instance(inst),
        })


@console_bp.route('/api/console/<instance_key>/players/ban', methods=['POST'])
@_console_login_required
def api_console_ban_player(instance_key):
    body = request.get_json(silent=True) or {}
    try:
        steam_id = _validate_steam_id(body.get('steam_id'))
    except ValueError as exc:
        return jsonify({"success": False, "message": str(exc)}), 400

    try:
        minutes = int(body.get('minutes', 0))
        if minutes < 0:
            raise ValueError()
    except (TypeError, ValueError):
        return jsonify({"success": False, "message": "封禁时长必须为非负整数（0 表示永久封禁）"}), 400

    userid = body.get('userid')
    name = _sanitize_console_text(body.get('name') or '', max_len=64)
    reason = _sanitize_console_text(body.get('reason') or '', max_len=80)

    logger.log_api_call(f'/api/console/{instance_key}/players/ban', 'POST', {
        'steam_id': steam_id, 'minutes': minutes, 'name': name, 'reason': reason
    })

    with _STATE_LOCK:
        state = _load_state()
        _sync_with_real_server(state, query_live=False)
        inst = state['instances'].get(instance_key)
        if not inst:
            return jsonify({"success": False, "message": "实例不存在"}), 404

        is_running = inst.get('status') == 'running' and _is_real_server_deployed()
        if not is_running and minutes > 0:
            return jsonify({"success": False, "message": "实例未运行时仅支持添加永久封禁（时长设为 0）"}), 400

        start_offset = _get_log_file_size(instance_key)

        if is_running:
            ban_cmd = f'banid {minutes} {steam_id}'
            res = _send_pty_command(instance_key, ban_cmd)
            if not res.get('success'):
                return jsonify({"success": False, "message": res.get('message', '发送封禁指令失败')}), 400

            kick_reason = reason or ("永久封禁" if minutes == 0 else f"封禁 {minutes} 分钟")
            if userid is not None and str(userid).isdigit():
                _send_pty_command(instance_key, f'kickid {int(userid)} "Banned: {kick_reason}"', record_log=False)
            else:
                _send_pty_command(instance_key, f'kickid {steam_id} "Banned: {kick_reason}"', record_log=False)

            if minutes == 0:
                _send_pty_command(instance_key, 'writeid', record_log=False)

        if minutes == 0:
            remark_parts = [p for p in [name, reason] if p]
            try:
                _upsert_banned_user(steam_id, minutes=0, remark=' - '.join(remark_parts))
            except (ValueError, RuntimeError, OSError) as exc:
                return jsonify({"success": False, "message": f"写入封禁配置失败: {exc}"}), 400

        if is_running:
            _wait_console_log_output(instance_key, start_offset, timeout=0.35)
            players, _, _ = _refresh_instance_players_via_status(state, instance_key)
        else:
            players = []

        admins = _read_admins_simple()
        bans = _read_banned_users()
        annotated_players = _annotate_players_with_admins(players, admins)
        inst['players'] = annotated_players
        new_logs, new_offset = _read_console_log_since(instance_key, start_offset)
        _save_state(state)

        dur_label = "永久" if minutes == 0 else f"{minutes} 分钟"
        target_label = f"{name} ({steam_id})" if name else steam_id
        return jsonify({
            "success": True,
            "message": f"已封禁 {target_label}（{dur_label}）",
            "players": annotated_players,
            "bans": bans,
            "new_logs": new_logs,
            "log_offset": new_offset,
            "instance": _serialize_instance(inst),
        })


@console_bp.route('/api/console/<instance_key>/players/unban', methods=['POST'])
@_console_login_required
def api_console_unban_player(instance_key):
    body = request.get_json(silent=True) or {}
    try:
        steam_id = _validate_steam_id(body.get('steam_id'))
    except ValueError as exc:
        return jsonify({"success": False, "message": str(exc)}), 400

    logger.log_api_call(f'/api/console/{instance_key}/players/unban', 'POST', {'steam_id': steam_id})

    with _STATE_LOCK:
        state = _load_state()
        _sync_with_real_server(state, query_live=False)
        inst = state['instances'].get(instance_key)
        if not inst:
            return jsonify({"success": False, "message": "实例不存在"}), 404

        start_offset = _get_log_file_size(instance_key)
        is_running = inst.get('status') == 'running' and _is_real_server_deployed()
        if is_running:
            _send_pty_command(instance_key, f'removeid {steam_id}')
            _send_pty_command(instance_key, 'writeid', record_log=False)
            _wait_console_log_output(instance_key, start_offset, timeout=0.25)

        _remove_banned_user(steam_id)
        bans = _read_banned_users()
        new_logs, new_offset = _read_console_log_since(instance_key, start_offset)
        return jsonify({
            "success": True,
            "message": f"已解除封禁 {steam_id}",
            "bans": bans,
            "new_logs": new_logs,
            "log_offset": new_offset,
        })


@console_bp.route('/api/console/<instance_key>/players/admin', methods=['POST'])
@_console_login_required
def api_console_add_admin(instance_key):
    body = request.get_json(silent=True) or {}
    try:
        steam_id = _validate_steam_id(body.get('steam_id'))
    except ValueError as exc:
        return jsonify({"success": False, "message": str(exc)}), 400

    flags = (body.get('flags') or 'z').strip().lower()
    if not _ADMIN_FLAGS_RE.match(flags):
        return jsonify({"success": False, "message": "管理员权限标志仅支持小写字母（如 z 或 abcdefghjk）"}), 400

    try:
        immunity = int(body.get('immunity', 99))
        immunity = max(0, min(99, immunity))
    except (TypeError, ValueError):
        return jsonify({"success": False, "message": "免疫等级必须为 0-99 的整数"}), 400

    remark = _sanitize_console_text(body.get('remark') or body.get('name') or '', max_len=60)

    logger.log_api_call(f'/api/console/{instance_key}/players/admin', 'POST', {
        'steam_id': steam_id, 'flags': flags, 'immunity': immunity, 'remark': remark
    })

    with _STATE_LOCK:
        state = _load_state()
        _sync_with_real_server(state, query_live=False)
        inst = state['instances'].get(instance_key)
        if not inst:
            return jsonify({"success": False, "message": "实例不存在"}), 404

        try:
            _upsert_admin_simple(steam_id, flags, immunity, remark)
        except (ValueError, RuntimeError, OSError) as exc:
            return jsonify({"success": False, "message": f"写入管理员配置失败: {exc}"}), 400

        start_offset = _get_log_file_size(instance_key)
        sm_installed = _is_sourcemod_installed()
        reloaded = False
        if inst.get('status') == 'running' and _is_real_server_deployed() and sm_installed:
            res = _send_pty_command(instance_key, 'sm_reloadadmins')
            if res.get('success'):
                reloaded = True
                _wait_console_log_output(instance_key, start_offset, timeout=0.25)

        admins = _read_admins_simple()
        inst['players'] = _annotate_players_with_admins(inst.get('players', []), admins)
        new_logs, new_offset = _read_console_log_since(instance_key, start_offset)
        _save_state(state)

        target_label = f"{remark} ({steam_id})" if remark else steam_id
        if reloaded:
            msg = f"已将 {target_label} 设为管理员（{immunity}:{flags}）并重载 SourceMod 权限"
        elif not sm_installed:
            msg = f"已写入 {target_label} 到 admins_simple.ini（安装 SourceMod 后生效）"
        else:
            msg = f"已将 {target_label} 写入管理员配置（{immunity}:{flags}）"

        return jsonify({
            "success": True,
            "message": msg,
            "admins": admins,
            "players": inst['players'],
            "sm_installed": sm_installed,
            "new_logs": new_logs,
            "log_offset": new_offset,
            "instance": _serialize_instance(inst),
        })


@console_bp.route('/api/console/<instance_key>/players/admin/remove', methods=['POST'])
@_console_login_required
def api_console_remove_admin(instance_key):
    body = request.get_json(silent=True) or {}
    try:
        steam_id = _validate_steam_id(body.get('steam_id'))
    except ValueError as exc:
        return jsonify({"success": False, "message": str(exc)}), 400

    logger.log_api_call(f'/api/console/{instance_key}/players/admin/remove', 'POST', {'steam_id': steam_id})

    with _STATE_LOCK:
        state = _load_state()
        _sync_with_real_server(state, query_live=False)
        inst = state['instances'].get(instance_key)
        if not inst:
            return jsonify({"success": False, "message": "实例不存在"}), 404

        try:
            _remove_admin_simple(steam_id)
        except (ValueError, OSError) as exc:
            return jsonify({"success": False, "message": f"移除管理员失败: {exc}"}), 400

        start_offset = _get_log_file_size(instance_key)
        if inst.get('status') == 'running' and _is_real_server_deployed() and _is_sourcemod_installed():
            _send_pty_command(instance_key, 'sm_reloadadmins')
            _wait_console_log_output(instance_key, start_offset, timeout=0.25)

        admins = _read_admins_simple()
        inst['players'] = _annotate_players_with_admins(inst.get('players', []), admins)
        new_logs, new_offset = _read_console_log_since(instance_key, start_offset)
        _save_state(state)

        return jsonify({
            "success": True,
            "message": f"已移除管理员 {steam_id}",
            "admins": admins,
            "players": inst['players'],
            "new_logs": new_logs,
            "log_offset": new_offset,
            "instance": _serialize_instance(inst),
        })


# ==================== 子功能模块 API（设置、计划任务） ====================

@console_bp.route('/api/console/<instance_key>/settings', methods=['PUT'])
@_console_login_required
def api_console_update_settings(instance_key):
    body = request.get_json(silent=True) or {}
    logger.log_api_call(f'/api/console/{instance_key}/settings', 'PUT', body)

    with _STATE_LOCK:
        state = _load_state()
        _sync_with_real_server(state, query_live=False)
        inst = state['instances'].get(instance_key)
        if not inst:
            return jsonify({"success": False, "message": "实例不存在"}), 404

        if 'port' in body and str(body['port']).strip():
            try:
                p_num = int(str(body['port']).strip())
                if not (1 <= p_num <= 65535):
                    return jsonify({"success": False, "message": "监听端口必须为 1-65535 之间的整数"}), 400
            except ValueError:
                return jsonify({"success": False, "message": "监听端口格式无效"}), 400

        if 'maxplayers' in body and str(body['maxplayers']).strip():
            try:
                mp = int(str(body['maxplayers']).strip())
                if not (1 <= mp <= 32):
                    return jsonify({"success": False, "message": "最大玩家数必须为 1-32 之间的整数"}), 400
            except ValueError:
                return jsonify({"success": False, "message": "最大玩家数格式无效"}), 400

        old_gamemode = inst.get('gamemode') or _infer_gamemode(
            key=instance_key,
            hostname=inst.get('hostname', ''),
            extra_params=inst.get('extra_params', ''),
            type_badge=inst.get('type_badge', ''),
        )
        old_extra_params = inst.get('extra_params', '')

        mode_changed = False
        new_gamemode = old_gamemode
        if 'gamemode' in body or 'type_badge' in body:
            raw_gm = body.get('gamemode')
            raw_badge = body.get('type_badge')
            if (raw_gm is not None and str(raw_gm).strip()) or (raw_badge is not None and str(raw_badge).strip()):
                try:
                    resolved_gm, resolved_badge = _resolve_gamemode_and_badge(
                        str(raw_gm).strip() if raw_gm is not None else '',
                        str(raw_badge).strip() if raw_badge is not None else '',
                    )
                except ValueError as exc:
                    return jsonify({"success": False, "message": str(exc)}), 400
                inst['gamemode'] = resolved_gm
                inst['type_badge'] = resolved_badge
                new_gamemode = resolved_gm
                mode_changed = (new_gamemode != old_gamemode)

        if 'map' in body and str(body['map']).strip():
            raw_map_val = str(body['map']).strip()
            if '..' in raw_map_val or not _MAP_CODE_RE.match(raw_map_val):
                return jsonify({"success": False, "message": "无效的地图或章节代码"}), 400
            inst['map'] = raw_map_val

        if 'name' in body and str(body['name']).strip():
            inst['name'] = _sanitize_single_line(body['name'], max_len=64)
        if 'hostname' in body and str(body['hostname']).strip():
            inst['hostname'] = _sanitize_single_line(body['hostname'], max_len=120, strip_double_quotes=False)
        for field in ('port', 'maxplayers', 'io_encoding'):
            if field in body and str(body[field]).strip():
                inst[field] = _sanitize_single_line(body[field], max_len=32)

        if 'expires_at' in body:
            exp_val = _sanitize_single_line(body['expires_at'] or '', max_len=40)
            inst['expires_at'] = exp_val if exp_val else '永久有效'

        # 额外启动参数允许显式清空为空字符串，并使用 shlex.split 预校验语法
        extra_params_modified = False
        if 'extra_params' in body:
            new_extra = _sanitize_single_line(body['extra_params'] or '', max_len=512)
            try:
                parse_extra_params(new_extra)
            except ValueError as exc:
                return jsonify({"success": False, "message": str(exc)}), 400
            extra_params_modified = (new_extra != old_extra_params)
            inst['extra_params'] = new_extra

        # 若切换了实例模式且用户未手动改写额外参数，同步更新其中旧的 sv_gametypes / mp_gamemode
        if mode_changed and not extra_params_modified and inst.get('extra_params'):
            inst['extra_params'] = _sync_extra_params_gamemode(inst['extra_params'], new_gamemode)

        new_logs = []
        log_offset = _get_log_file_size(instance_key)
        msg = "实例设置已保存"

        if mode_changed:
            if inst.get('status') == 'running' and _is_real_server_deployed():
                ok, new_logs, log_offset, err_msg = _apply_live_gamemode(
                    instance_key, new_gamemode, inst.get('map', 'c1m1_hotel')
                )
                if ok:
                    msg = f"实例设置已保存，已将运行中实例切换至游戏模式：{new_gamemode}"
                else:
                    msg = f"实例设置已保存（实时切换模式失败：{err_msg}，重启实例后生效）"
            else:
                msg = f"实例设置已保存（游戏模式已设为 {new_gamemode}，下次启动时生效）"

        _save_state(state)
        return jsonify({
            "success": True,
            "message": msg,
            "new_logs": new_logs,
            "log_offset": log_offset,
            "instance": _serialize_instance(inst),
        })


@console_bp.route('/api/console/<instance_key>/tasks', methods=['POST'])
@_console_login_required
def api_console_tasks(instance_key):
    body = request.get_json(silent=True) or {}
    op = body.get('op', 'add')

    with _STATE_LOCK:
        state = _load_state()
        inst = state['instances'].get(instance_key)
        if not inst:
            return jsonify({"success": False, "message": "实例不存在"}), 404

        tasks = inst.setdefault('tasks', [])
        if op == 'add':
            name = (body.get('name') or '').strip()
            cron = (body.get('cron') or '').strip()
            action = (body.get('action') or 'restart').strip()
            payload = (body.get('payload') or '').strip()
            if not name or not cron:
                return jsonify({"success": False, "message": "任务名称和 Cron 表达式不能为空"}), 400
            tasks.append({
                "id": f"task-{int(datetime.now().timestamp() * 1000)}",
                "name": name,
                "cron": cron,
                "action": action,
                "payload": payload,
                "enabled": True,
            })
        elif op == 'toggle':
            task_id = body.get('id')
            for task in tasks:
                if task['id'] == task_id:
                    task['enabled'] = not task.get('enabled', True)
        elif op == 'delete':
            task_id = body.get('id')
            inst['tasks'] = [t for t in tasks if t['id'] != task_id]

        _save_state(state)
        return jsonify({"success": True, "tasks": inst['tasks']})


# ==================== 地图识别、重载与具体章节切换 API ====================

@console_bp.route('/api/console/<instance_key>/maps', methods=['GET'])
@_console_login_required
def api_console_maps(instance_key):
    if request.args.get('refresh') in {'1', 'true', 'yes'}:
        clear_map_caches()

    with _STATE_LOCK:
        state = _load_state()
        _sync_with_real_server(state, query_live=False)
        inst = state['instances'].get(instance_key)
        if not inst:
            return jsonify({"success": False, "message": f"实例 '{instance_key}' 不存在"}), 404
        _save_state(state)
        serialized = _serialize_instance(inst)

    req_gm = (request.args.get('gamemode') or '').strip()
    gamemode = req_gm if (req_gm and _GAMEMODE_CODE_RE.match(req_gm)) else serialized.get('gamemode', 'coop')
    catalog = get_campaigns_for_gamemode(SERVER_ROOT, gamemode=gamemode, app_base_dir=BASE_DIR)

    return jsonify({
        "success": True,
        "gamemode": catalog["gamemode"],
        "base_mode": catalog["base_mode"],
        "server_deployed": os.path.isdir(os.path.realpath(SERVER_ROOT)),
        "campaigns": catalog["campaigns"],
        "counts": catalog["counts"],
        "maps": build_legacy_flat_maps(catalog["campaigns"]),
        "instance": serialized,
    })


@console_bp.route('/api/console/<instance_key>/maps/reload', methods=['POST'])
@_console_login_required
def api_console_reload_maps(instance_key):
    body = request.get_json(silent=True) or {}
    logger.log_api_call(f'/api/console/{instance_key}/maps/reload', 'POST')

    with _STATE_LOCK:
        state = _load_state()
        _sync_with_real_server(state, query_live=False)
        inst = state['instances'].get(instance_key)
        if not inst:
            return jsonify({"success": False, "message": f"实例 '{instance_key}' 不存在"}), 404

        req_offset = body.get('offset')
        current_size = _get_log_file_size(instance_key)
        start_offset = req_offset if (isinstance(req_offset, int) and 0 <= req_offset <= current_size) else current_size

        is_running = inst.get('status') == 'running' and _is_real_server_deployed()
        new_logs = []
        new_offset = start_offset

        if is_running:
            # 参照 l4d2_map_vote.sp cmdReload：优先执行 sm_reload_vpk 同步更新插件词条与挂载路径，否则执行原生指令
            reload_cmd = 'sm_reload_vpk' if _is_map_vote_plugin_installed() else 'update_addon_paths; mission_reload'
            res = _send_pty_command(instance_key, reload_cmd)
            if res.get('success'):
                new_logs, new_offset = _wait_console_log_output(instance_key, start_offset, timeout=0.9)

        clear_map_caches()
        serialized = _serialize_instance(inst)
        _save_state(state)

    catalog = get_campaigns_for_gamemode(
        SERVER_ROOT, gamemode=serialized.get('gamemode', 'coop'), app_base_dir=BASE_DIR
    )
    tp_count = catalog["counts"]["third_party"]
    msg = (
        f"已重载服务端 VPK 并刷新地图库（识别到 {tp_count} 张三方地图）"
        if is_running
        else f"地图库已重新扫描（识别到 {tp_count} 张三方地图）"
    )
    return jsonify({
        "success": True,
        "message": msg,
        "reloaded_live": is_running,
        "campaigns": catalog["campaigns"],
        "counts": catalog["counts"],
        "maps": build_legacy_flat_maps(catalog["campaigns"]),
        "new_logs": new_logs,
        "log_offset": new_offset,
        "instance": serialized,
    })


@console_bp.route('/api/console/<instance_key>/maps/switch', methods=['POST'])
@_console_login_required
def api_console_switch_map(instance_key):
    body = request.get_json(silent=True) or {}
    raw_map = (body.get('map') or '').strip()
    if not raw_map or '..' in raw_map or not _MAP_CODE_RE.match(raw_map):
        return jsonify({"success": False, "message": "无效的地图或章节代码"}), 400

    logger.log_api_call(f'/api/console/{instance_key}/maps/switch', 'POST', {'map': raw_map})

    with _STATE_LOCK:
        state = _load_state()
        _sync_with_real_server(state, query_live=False)
        inst = state['instances'].get(instance_key)
        if not inst:
            return jsonify({"success": False, "message": f"实例 '{instance_key}' 不存在"}), 404

        gamemode = inst.get('gamemode') or _infer_gamemode(
            key=instance_key,
            hostname=inst.get('hostname', ''),
            extra_params=inst.get('extra_params', ''),
            type_badge=inst.get('type_badge', ''),
        )
        catalog = get_campaigns_for_gamemode(SERVER_ROOT, gamemode=gamemode, app_base_dir=BASE_DIR)
        actual_map = catalog["bsp_case_map"].get(raw_map.lower(), raw_map)
        info = lookup_map_info(actual_map, server_root=SERVER_ROOT, app_base_dir=BASE_DIR)

        if info.get("known") and info.get("campaign_zh"):
            display_label = f"{info['campaign_zh']} · {info['chapter_zh']} ({actual_map})"
        else:
            display_label = actual_map

        req_offset = body.get('offset')
        current_size = _get_log_file_size(instance_key)
        start_offset = req_offset if (isinstance(req_offset, int) and 0 <= req_offset <= current_size) else current_size

        is_running = inst.get('status') == 'running' and _is_real_server_deployed()
        if is_running:
            # 切换到三方地图章节前自动刷新 VPK 挂载路径，确保新上传的三方图无需重启即可加载
            if not info.get("builtin", False):
                _send_pty_command(instance_key, 'update_addon_paths; mission_reload', record_log=False)
                _wait_console_log_output(instance_key, start_offset, timeout=0.2)

            res = _send_pty_command(instance_key, f'changelevel {actual_map}')
            if not res.get('success'):
                return jsonify({"success": False, "message": res.get('message', '发送切换地图指令失败')}), 400

            real_lines, new_offset = _wait_console_log_output(instance_key, start_offset, timeout=1.2)
            if _console_output_has_map_error(real_lines):
                return jsonify({
                    "success": False,
                    "message": f"切换失败：服务端未找到地图章节 maps/{actual_map}.bsp，请确认对应三方图 VPK 已放入 left4dead2/addons 目录",
                    "new_logs": real_lines,
                    "log_offset": new_offset,
                    "instance": _serialize_instance(inst),
                }), 400

            inst['map'] = actual_map
            _save_state(state)
            return jsonify({
                "success": True,
                "applied_live": True,
                "message": f"已切换至：{display_label}",
                "new_logs": real_lines,
                "log_offset": new_offset,
                "instance": _serialize_instance(inst),
            })

        # 实例未运行时更新默认启动地图，下次启动直接进入所选章节
        inst['map'] = actual_map
        _save_state(state)
        return jsonify({
            "success": True,
            "applied_live": False,
            "message": f"实例当前未运行，已将启动地图设为：{display_label}（下次启动时生效）",
            "new_logs": [],
            "log_offset": current_size,
            "instance": _serialize_instance(inst),
        })


# ==================== 独立直接运行入口 ====================

def create_standalone_app() -> Flask:
    standalone = Flask(
        __name__,
        template_folder=os.path.join(BASE_DIR, 'templates'),
        static_folder=os.path.join(BASE_DIR, 'static'),
    )
    standalone.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'l4d2-console-secret-key')
    os.environ.setdefault('CONSOLE_AUTH_DISABLED', '1')
    standalone.register_blueprint(console_bp)
    try:
        from settings_routes import settings_bp
        standalone.register_blueprint(settings_bp)
    except ImportError:
        pass

    @standalone.route('/')
    def index_redirect():
        return redirect(url_for('console.console_page'))

    return standalone


if __name__ == '__main__':
    app_instance = create_standalone_app()
    app_instance.run(host='0.0.0.0', port=int(os.getenv('PORT', 8080)), debug=True)
