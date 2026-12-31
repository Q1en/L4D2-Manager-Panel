import os
import re
from typing import List, Optional, Tuple

DEFAULT_SERVER_ROOT = os.getenv('SERVER_ROOT', '/home/steam/l4d2server')

STEAM_ID_RE = re.compile(r'^(?:STEAM_[0-5]:[01]:\d+|\[U:1:\d+\])$')
ADMIN_FLAGS_RE = re.compile(r'^[a-z]{1,26}$')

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


def _root(server_root: Optional[str] = None) -> str:
    return server_root or os.getenv('SERVER_ROOT', DEFAULT_SERVER_ROOT)


def is_sourcemod_installed(server_root: Optional[str] = None) -> bool:
    root = _root(server_root)
    return (
        os.path.isfile(os.path.join(root, 'left4dead2/addons/metamod.vdf'))
        or os.path.isdir(os.path.join(root, 'left4dead2/addons/sourcemod'))
    )


def is_map_vote_plugin_installed(server_root: Optional[str] = None) -> bool:
    root = _root(server_root)
    return os.path.isfile(
        os.path.join(root, 'left4dead2/addons/sourcemod/plugins/l4d2_map_vote.smx')
    )


def resolve_server_file(raw_path: str, server_root: Optional[str] = None) -> Tuple[str, str]:
    """规范化并校验服务端相对文件路径，防止目录穿越。返回 (norm_rel_path, real_target_path)。"""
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

    real_base = os.path.realpath(_root(server_root))
    real_target = os.path.realpath(os.path.join(real_base, norm))
    try:
        common = os.path.commonpath([real_base, real_target])
    except ValueError:
        raise ValueError("无效的配置文件路径")
    if common != real_base or real_target == real_base:
        raise ValueError("无效的配置文件路径")
    return norm, real_target


def discover_config_files(server_root: Optional[str] = None) -> List[dict]:
    """返回预设配置路径与服务端目录中实际存在的配置文件列表。"""
    real_base = os.path.realpath(_root(server_root))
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


def sanitize_console_text(raw: str, max_len: int = 80) -> str:
    if not raw:
        return ''
    cleaned = re.sub(r'[\r\n"`$;]+', ' ', str(raw)).strip()
    return cleaned[:max_len]


def validate_steam_id(raw: str) -> str:
    sid = (raw or '').strip()
    if not STEAM_ID_RE.match(sid):
        raise ValueError("无效的 SteamID 格式（示例：STEAM_1:1:12345678 或 [U:1:12345678]）")
    return sid


def read_admins_simple(server_root: Optional[str] = None) -> List[dict]:
    """读取 SourceMod admins_simple.ini 中的管理员条目。"""
    try:
        _, target = resolve_server_file(ADMINS_SIMPLE_REL_PATH, server_root=server_root)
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


def upsert_admin_simple(
    steam_id: str,
    flags: str,
    immunity: int,
    remark: str = '',
    server_root: Optional[str] = None,
) -> None:
    root = _root(server_root)
    if not os.path.isdir(os.path.realpath(root)):
        raise RuntimeError("L4D2 服务端目录不存在，请先部署服务器")
    _, target = resolve_server_file(ADMINS_SIMPLE_REL_PATH, server_root=root)
    os.makedirs(os.path.dirname(target), exist_ok=True)

    access_str = f"{immunity}:{flags}" if immunity > 0 else flags
    safe_remark = sanitize_console_text(remark, max_len=60)
    new_line = f'"{steam_id}" "{access_str}"' + (f' // {safe_remark}' if safe_remark else '') + '\n'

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


def remove_admin_simple(steam_id: str, server_root: Optional[str] = None) -> bool:
    _, target = resolve_server_file(ADMINS_SIMPLE_REL_PATH, server_root=server_root)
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


def read_banned_users(server_root: Optional[str] = None) -> List[dict]:
    """读取 left4dead2/cfg/banned_user.cfg 中的永久封禁列表。"""
    try:
        _, target = resolve_server_file(BANNED_USER_REL_PATH, server_root=server_root)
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


def upsert_banned_user(
    steam_id: str,
    minutes: int = 0,
    remark: str = '',
    server_root: Optional[str] = None,
) -> None:
    root = _root(server_root)
    if not os.path.isdir(os.path.realpath(root)):
        raise RuntimeError("L4D2 服务端目录不存在，请先部署服务器")
    _, target = resolve_server_file(BANNED_USER_REL_PATH, server_root=root)
    os.makedirs(os.path.dirname(target), exist_ok=True)

    lines = []
    if os.path.isfile(target):
        with open(target, 'r', encoding='utf-8', errors='replace') as f:
            lines = f.readlines()

    ban_re = re.compile(r'^\s*banid\s+(\d+)\s+(\S+)', re.IGNORECASE)
    safe_remark = sanitize_console_text(remark, max_len=60)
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


def remove_banned_user(steam_id: str, server_root: Optional[str] = None) -> bool:
    _, target = resolve_server_file(BANNED_USER_REL_PATH, server_root=server_root)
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


def annotate_players_with_admins(players: list, admins: list) -> list:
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
