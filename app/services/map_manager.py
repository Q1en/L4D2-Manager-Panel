import copy
import hashlib
import json
import math
import os
import re
import select
import shutil
import signal
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from .l4d2_maps import (
    EXCLUDED_LOOSE_BSPS,
    EXCLUDED_MISSIONS,
    VPK_SIGNATURE,
    _OFFICIAL_CAMPAIGN_BY_ID,
    _OFFICIAL_MAP_LOOKUP,
    _collect_phrase_dictionaries,
    _discover_loose_bsp_maps,
    _has_cjk,
    _natural_bsp_sort_key,
    _resolve_chapter_titles,
    _resolve_third_party_campaign_titles,
    clear_map_caches,
    inspect_vpk_file,
)

DEFAULT_CHUNK_SIZE = 5 * 1024 * 1024  # 5 MiB
MIN_CHUNK_SIZE = 64 * 1024
MAX_CHUNK_SIZE = 16 * 1024 * 1024
ALLOWED_PACKAGE_EXTS = {'.vpk', '.zip', '.rar', '.7z'}
PROTECTED_ADDON_DIRS = {'sourcemod', 'metamod', 'stripper', 'tickrate_enabler'}
STAGING_DIR_NAME = '.map_staging'
APP_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API_SCRIPT_PATH = os.path.join(APP_BASE_DIR, 'L4D2_Manager_API.sh')

STALE_UPLOAD_TTL_SECONDS = 7 * 86400
MAX_TASK_HISTORY = 100
MAX_CONCURRENT_DOWNLOAD_TASKS = 2

L4D2_APP_ID = 550
STEAM_PUBLISHED_FILE_API = 'https://api.steampowered.com/ISteamRemoteStorage/GetPublishedFileDetails/v1/'
STEAM_COLLECTION_API = 'https://api.steampowered.com/ISteamRemoteStorage/GetCollectionDetails/v1/'
STEAM_COMMUNITY_FILE_URL = 'https://steamcommunity.com/sharedfiles/filedetails/?id={workshop_id}'

HTTP_USER_AGENT = (
    'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 '
    '(KHTML, like Gecko) L4D2ManagerPanel/2.0 Safari/537.36'
)

_UPLOAD_ID_RE = re.compile(r'^[a-f0-9]{16,64}$')
_TASK_ID_RE = re.compile(r'^[a-f0-9]{12,64}$')
_CONTROL_CHARS_RE = re.compile(r'[\x00-\x1f\x7f]')
_MULTI_VOL_DATA_RE = re.compile(r'^(.+)_(\d{3})\.vpk$', re.IGNORECASE)
_MULTI_VOL_DIR_RE = re.compile(r'^(.+)_dir\.vpk$', re.IGNORECASE)
_PURE_WORKSHOP_ID_RE = re.compile(r'^(?:workshop:|id=)?(\d{5,15})$', re.IGNORECASE)
_STEAM_URL_ID_RE = re.compile(r'(?:[?&]id=|CommunityFilePage/)(\d{5,15})(?:[&#/\s]|$)', re.IGNORECASE)
_FILENAME_WORKSHOP_ID_RE = re.compile(r'(?:^|[_.-])(\d{8,15})\.vpk$', re.IGNORECASE)
_GENERIC_VPK_STEMS = {
    '', 'addon', 'addons', 'map', 'maps', 'vpk', 'custom', 'pack', 'pak01_dir', 'unnamed', 'file',
}


def format_bytes_human(num_bytes: int) -> str:
    val = float(max(0, int(num_bytes or 0)))
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if val < 1024.0 or unit == 'TB':
            if unit == 'B':
                return f"{int(val)} B"
            return f"{val:.1f} {unit}" if val >= 10 else f"{val:.2f} {unit}"
        val /= 1024.0
    return f"{val:.2f} TB"


def _now_str() -> str:
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def sanitize_filename(raw_name: str, default_stem: str = 'map_addon') -> str:
    if not isinstance(raw_name, str):
        raw_name = ''
    base = raw_name.replace('\\', '/').split('/')[-1].strip()
    base = _CONTROL_CHARS_RE.sub('', base)
    base = re.sub(r'[<>:"/|?*]+', '_', base).strip(' .')
    if not base or base in {'.', '..'}:
        return default_stem
    if len(base) > 180:
        stem, ext = os.path.splitext(base)
        base = stem[:180 - len(ext)] + ext
    return base


def _decode_http_header_filename(raw_val: str) -> str:
    """将 HTTP 头可能按 ISO-8859-1 解码的原始字节恢复为 UTF-8 或 GB18030"""
    if not raw_val:
        return ''
    try:
        raw_bytes = raw_val.encode('iso-8859-1')
    except UnicodeEncodeError:
        return raw_val
    for enc in ('utf-8', 'gb18030'):
        try:
            return raw_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw_val


def parse_content_disposition_filename(header_val: str) -> str:
    if not header_val:
        return ''
    # RFC 5987: filename*=UTF-8''%E5%B1%B1%E9%81%93.vpk
    m_star = re.search(r"filename\*\s*=\s*([^']*)'[^']*'([^;\s]+)", header_val, re.IGNORECASE)
    if m_star:
        charset = (m_star.group(1) or 'utf-8').strip() or 'utf-8'
        encoded_part = m_star.group(2).strip().strip('"')
        try:
            return urllib.parse.unquote(encoded_part, encoding=charset, errors='replace')
        except LookupError:
            return urllib.parse.unquote(encoded_part, encoding='utf-8', errors='replace')

    m_quoted = re.search(r'filename\s*=\s*"([^"]+)"', header_val, re.IGNORECASE)
    if m_quoted:
        return urllib.parse.unquote(_decode_http_header_filename(m_quoted.group(1).strip()))

    m_plain = re.search(r'filename\s*=\s*([^;\s]+)', header_val, re.IGNORECASE)
    if m_plain:
        return urllib.parse.unquote(_decode_http_header_filename(m_plain.group(1).strip().strip("'")))
    return ''


def detect_package_magic(file_path: str) -> Tuple[Optional[str], bool]:
    """
    通过文件头部魔数识别地图或压缩包格式。
    返回 (detected_ext_or_None, looks_like_html)
    """
    try:
        with open(file_path, 'rb') as f:
            head = f.read(512)
    except OSError:
        return None, False

    if not head:
        return None, False

    if len(head) >= 4:
        sig = int.from_bytes(head[:4], byteorder='little', signed=False)
        if sig == VPK_SIGNATURE:
            return '.vpk', False

    if head.startswith((b'PK\x03\x04', b'PK\x05\x06', b'PK\x07\x08')):
        return '.zip', False
    if head.startswith(b'Rar!\x1a\x07'):
        return '.rar', False
    if head.startswith(b'7z\xbc\xaf\x27\x1c'):
        return '.7z', False

    stripped = head.lstrip()
    low_prefix = stripped[:64].lower()
    if (
        low_prefix.startswith(b'<!doctype html')
        or low_prefix.startswith(b'<html')
        or b'<head>' in low_prefix
        or b'<body' in low_prefix
    ):
        return None, True

    return None, False


# ==================== 元数据侧车存储（记录工坊 ID / 来源信息） ====================

class MapMetadataStore:
    def __init__(self, logs_dir: str):
        self.logs_dir = logs_dir
        self._lock = threading.Lock()

    def configure(self, logs_dir: str) -> None:
        with self._lock:
            self.logs_dir = logs_dir

    @property
    def file_path(self) -> str:
        return os.path.join(self.logs_dir, 'maps_metadata.json')

    def _load_unlocked(self) -> Dict[str, dict]:
        fp = self.file_path
        if not os.path.isfile(fp):
            return {}
        try:
            with open(fp, 'r', encoding='utf-8') as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _save_unlocked(self, data: Dict[str, dict]) -> None:
        os.makedirs(self.logs_dir, exist_ok=True)
        fp = self.file_path
        tmp = f"{fp}.tmp.{os.getpid()}.{threading.get_ident()}"
        try:
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, fp)
        except OSError:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass

    def get_all(self) -> Dict[str, dict]:
        with self._lock:
            return copy.deepcopy(self._load_unlocked())

    def upsert(self, rel_path: str, info: dict) -> None:
        norm_key = rel_path.replace('\\', '/').strip('/')
        if not norm_key:
            return
        with self._lock:
            data = self._load_unlocked()
            prev = data.get(norm_key, {})
            prev.update({k: v for k, v in info.items() if v is not None})
            prev['updated_at'] = _now_str()
            data[norm_key] = prev
            self._save_unlocked(data)

    def rename_key(self, old_rel: str, new_rel: str) -> None:
        old_k = old_rel.replace('\\', '/').strip('/')
        new_k = new_rel.replace('\\', '/').strip('/')
        if not old_k or not new_k or old_k == new_k:
            return
        with self._lock:
            data = self._load_unlocked()
            if old_k in data:
                entry = data.pop(old_k)
                entry['updated_at'] = _now_str()
                data[new_k] = entry
                self._save_unlocked(data)

    def remove_keys(self, rel_paths: List[str]) -> None:
        keys = {p.replace('\\', '/').strip('/') for p in rel_paths if p}
        if not keys:
            return
        with self._lock:
            data = self._load_unlocked()
            changed = False
            for k in keys:
                if k in data:
                    del data[k]
                    changed = True
            if changed:
                self._save_unlocked(data)


def _parse_ts_epoch(ts_str: str) -> float:
    if not ts_str:
        return 0.0
    s = str(ts_str).strip()
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%dT%H:%M:%S.%f', '%Y-%m-%dT%H:%M:%S'):
        try:
            return datetime.strptime(s, fmt).timestamp()
        except ValueError:
            continue
    return 0.0


class MapActivityStore:
    """持久化记录地图库近期活动（上传、工坊/直链下载、重命名、删除、重载 VPK）"""
    MAX_ITEMS = 120

    def __init__(self, logs_dir: str):
        self.logs_dir = logs_dir
        self._lock = threading.Lock()

    def configure(self, logs_dir: str) -> None:
        with self._lock:
            self.logs_dir = logs_dir

    @property
    def file_path(self) -> str:
        return os.path.join(self.logs_dir, 'map_activities.json')

    def _load_unlocked(self) -> List[dict]:
        fp = self.file_path
        if not os.path.isfile(fp):
            return []
        try:
            with open(fp, 'r', encoding='utf-8') as f:
                data = json.load(f)
            return data if isinstance(data, list) else []
        except (OSError, json.JSONDecodeError):
            return []

    def _save_unlocked(self, items: List[dict]) -> None:
        os.makedirs(self.logs_dir, exist_ok=True)
        fp = self.file_path
        tmp = f"{fp}.tmp.{os.getpid()}.{threading.get_ident()}"
        try:
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(items[-self.MAX_ITEMS:], f, ensure_ascii=False, indent=2)
            os.replace(tmp, fp)
        except OSError:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass

    def record(
        self,
        kind: str,
        status: str = 'success',
        target_path: str = '',
        target_name: str = '',
        extra: Optional[dict] = None,
        timestamp: Optional[str] = None,
        dedup_key: str = '',
    ) -> dict:
        ts_str = timestamp or _now_str()
        ts_val = round(_parse_ts_epoch(ts_str) or time.time(), 3)
        entry = {
            'id': uuid.uuid4().hex[:16],
            'kind': str(kind or 'info'),
            'status': str(status or 'success'),
            'timestamp': ts_str,
            'ts': ts_val,
            'target_path': str(target_path or '').replace('\\', '/').strip('/'),
            'target_name': str(target_name or '').strip(),
            'extra': dict(extra or {}),
        }
        if dedup_key:
            entry['dedup_key'] = str(dedup_key)

        with self._lock:
            items = self._load_unlocked()
            if dedup_key and any(x.get('dedup_key') == dedup_key for x in items):
                return entry
            items.append(entry)
            if len(items) > self.MAX_ITEMS:
                items = items[-self.MAX_ITEMS:]
            self._save_unlocked(items)
        return entry

    def update_renamed_path(self, old_rel: str, new_rel: str) -> None:
        old_k = str(old_rel or '').replace('\\', '/').strip('/')
        new_k = str(new_rel or '').replace('\\', '/').strip('/')
        if not old_k or not new_k or old_k == new_k:
            return
        with self._lock:
            items = self._load_unlocked()
            changed = False
            for it in items:
                if it.get('target_path') == old_k:
                    it['target_path'] = new_k
                    changed = True
            if changed:
                self._save_unlocked(items)

    def sync_and_list(self, tasks: Optional[List[dict]] = None, limit: int = 40) -> List[dict]:
        with self._lock:
            items = self._load_unlocked()
            seen_dedup = {x.get('dedup_key') for x in items if x.get('dedup_key')}
            changed = False

            for t in (tasks or []):
                st = t.get('status')
                tid = t.get('id')
                if not tid or st not in ('completed', 'failed'):
                    continue
                dkey = f"task:{tid}:{st}"
                if dkey in seen_dedup:
                    continue
                seen_dedup.add(dkey)

                is_ws = (
                    t.get('source_kind') in ('workshop_item', 'collection')
                    or str(t.get('source_type') or '').startswith('workshop')
                )
                kind = 'workshop' if is_ws else 'download'
                installed = t.get('installed_files') or []
                first_rel = installed[0].get('rel_path', '') if installed else ''
                first_name = t.get('title') or (installed[0].get('filename', '') if installed else '') or t.get('raw_input', '')
                ts_str = t.get('finished_at') or t.get('updated_at') or t.get('created_at') or _now_str()
                ts_val = round(_parse_ts_epoch(ts_str) or time.time(), 3)

                items.append({
                    'id': uuid.uuid4().hex[:16],
                    'dedup_key': dkey,
                    'kind': kind,
                    'status': 'success' if st == 'completed' else 'failed',
                    'timestamp': ts_str,
                    'ts': ts_val,
                    'target_path': str(first_rel or '').replace('\\', '/').strip('/'),
                    'target_name': str(first_name or '').strip(),
                    'extra': {
                        'count': len(installed),
                        'workshop_id': str(t.get('workshop_id') or ''),
                        'error': str(t.get('error') or '')[:120] if st == 'failed' else '',
                    },
                })
                changed = True

            if changed:
                items.sort(key=lambda x: float(x.get('ts') or 0.0))
                if len(items) > self.MAX_ITEMS:
                    items = items[-self.MAX_ITEMS:]
                self._save_unlocked(items)

            sorted_desc = sorted(items, key=lambda x: float(x.get('ts') or 0.0), reverse=True)
            return copy.deepcopy(sorted_desc[:max(1, int(limit or 40))])


# ==================== 本地地图扫描、重命名、单删/批量删除与安装包解压 ====================

def get_addons_dir(server_root: str) -> str:
    return os.path.join(server_root, 'left4dead2', 'addons')


def get_staging_dir(server_root: str) -> str:
    return os.path.join(get_addons_dir(server_root), STAGING_DIR_NAME)


def _run_api_script(
    args: List[str],
    server_root: str,
    steamcmd_dir: Optional[str] = None,
    extra_env: Optional[Dict[str, str]] = None,
    timeout: int = 600,
) -> subprocess.CompletedProcess:
    if not os.path.isfile(API_SCRIPT_PATH):
        raise RuntimeError(f"未找到后端管理脚本: {API_SCRIPT_PATH}")
    env = os.environ.copy()
    if server_root:
        env['SERVER_ROOT'] = server_root
    if steamcmd_dir:
        env['STEAMCMD_DIR'] = steamcmd_dir
    if extra_env:
        for k, v in extra_env.items():
            if v is not None:
                env[str(k)] = str(v)
    return subprocess.run(
        ['bash', API_SCRIPT_PATH, *args],
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        env=env,
        timeout=timeout,
    )


def _terminate_process_group(proc: subprocess.Popen, grace_seconds: float = 2.0) -> None:
    if proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except OSError:
        proc.terminate()
    try:
        proc.wait(timeout=grace_seconds)
        return
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except OSError:
        proc.kill()
    try:
        proc.wait(timeout=1.0)
    except subprocess.TimeoutExpired:
        pass


def _find_companion_volume_paths(vpk_abs_path: str) -> List[str]:
    """若目标为 *_dir.vpk，查找同目录下的 *_000.vpk 等多卷数据文件"""
    parent = os.path.dirname(vpk_abs_path)
    fname = os.path.basename(vpk_abs_path)
    m_dir = _MULTI_VOL_DIR_RE.match(fname)
    if not m_dir:
        return []
    prefix_low = m_dir.group(1).lower()
    companions = []
    try:
        for entry in sorted(os.listdir(parent)):
            full = os.path.join(parent, entry)
            if not os.path.isfile(full) or os.path.islink(full):
                continue
            m_data = _MULTI_VOL_DATA_RE.match(entry)
            if m_data and m_data.group(1).lower() == prefix_low:
                companions.append(full)
    except OSError:
        pass
    return companions


def _collect_disk_usage(target_path: str, map_bytes: int = 0) -> dict:
    """采集目标路径所在分区的磁盘占用信息，用于前端极细磁盘进度条展示"""
    probe = os.path.abspath(target_path or '/')
    while probe and not os.path.exists(probe):
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    try:
        du = shutil.disk_usage(probe or '/')
        total = max(0, int(du.total))
        used = max(0, int(du.used))
        free = max(0, int(du.free))
        disk_used_pct = round((used / total) * 100.0, 1) if total > 0 else 0.0
        map_disk_pct = round((max(0, int(map_bytes or 0)) / total) * 100.0, 2) if total > 0 else 0.0
        return {
            'disk_total': total,
            'disk_used': used,
            'disk_free': free,
            'disk_total_human': format_bytes_human(total),
            'disk_free_human': format_bytes_human(free),
            'disk_used_percent': min(100.0, disk_used_pct),
            'map_disk_percent': min(100.0, map_disk_pct),
        }
    except OSError:
        return {
            'disk_total': 0,
            'disk_used': 0,
            'disk_free': 0,
            'disk_total_human': '',
            'disk_free_human': '',
            'disk_used_percent': 0.0,
            'map_disk_percent': 0.0,
        }


def list_local_maps(
    server_root: str,
    app_base_dir: str = '',
    meta_store: Optional[MapMetadataStore] = None,
    search_query: str = '',
    force_refresh: bool = False,
) -> dict:
    if force_refresh:
        clear_map_caches()

    server_deployed = os.path.isfile(os.path.join(server_root, 'srcds_run'))
    addons_dir = get_addons_dir(server_root)
    addons_exists = os.path.isdir(addons_dir)

    if not addons_exists:
        disk_info = _collect_disk_usage(server_root, 0)
        return {
            'success': True,
            'server_deployed': server_deployed,
            'addons_dir_exists': False,
            'maps': [],
            'summary': {
                'total_count': 0,
                'campaign_count': 0,
                'addon_count': 0,
                'total_chapters': 0,
                'total_size': 0,
                'total_size_human': '0 B',
                **disk_info,
            },
        }

    real_addons = os.path.realpath(addons_dir)
    sidecar_meta = meta_store.get_all() if meta_store else {}
    mission_phrases, chapter_phrases = _collect_phrase_dictionaries(server_root, app_base_dir=app_base_dir)

    # 1. 扫描全部本地 .vpk 条目（自动聚合 *_dir.vpk 与同目录 *_NNN.vpk 多卷分包）
    discovered_entries = []
    try:
        for cur_root, dirs, files in os.walk(real_addons, followlinks=False):
            dirs[:] = sorted(
                d for d in dirs
                if d.lower() not in PROTECTED_ADDON_DIRS
                and not d.startswith('.')
                and not os.path.islink(os.path.join(cur_root, d))
            )
            file_set_low = {f.lower(): f for f in files}
            for fn in sorted(files):
                if not fn.lower().endswith('.vpk'):
                    continue
                abs_fp = os.path.join(cur_root, fn)
                if os.path.islink(abs_fp) or not os.path.isfile(abs_fp):
                    continue
                m_data = _MULTI_VOL_DATA_RE.match(fn)
                if m_data:
                    dir_candidate = f"{m_data.group(1)}_dir.vpk".lower()
                    if dir_candidate in file_set_low:
                        continue
                rel_fp = os.path.relpath(abs_fp, real_addons).replace('\\', '/')
                discovered_entries.append((rel_fp, abs_fp))
    except OSError:
        discovered_entries = []

    # 2. 预采集所有可用 BSP 名称映射（支持跨 Part1/Part2 分卷战役校验章节有效性）
    bsp_case_map: Dict[str, str] = {k: v['code'] for k, v in _OFFICIAL_MAP_LOOKUP.items()}
    bsp_case_map.update(_discover_loose_bsp_maps(server_root))

    inspected_by_rel: Dict[str, Optional[dict]] = {}
    for rel_fp, abs_fp in discovered_entries:
        info = inspect_vpk_file(abs_fp)
        inspected_by_rel[rel_fp] = info
        if info:
            for bsp_name in info.get('bsp_maps', []):
                bsp_case_map.setdefault(bsp_name.lower(), bsp_name)

    # 3. 构造每个本地 VPK 的丰富展示信息
    items = []
    total_size = 0
    campaign_count = 0
    addon_count = 0
    total_chapters = 0

    for rel_fp, abs_fp in discovered_entries:
        try:
            st = os.stat(abs_fp)
        except OSError:
            continue

        companions = _find_companion_volume_paths(abs_fp)
        vol_files = [rel_fp]
        entry_size = st.st_size
        latest_mtime = st.st_mtime
        for comp_abs in companions:
            try:
                cst = os.stat(comp_abs)
                entry_size += cst.st_size
                if cst.st_mtime > latest_mtime:
                    latest_mtime = cst.st_mtime
                vol_files.append(os.path.relpath(comp_abs, real_addons).replace('\\', '/'))
            except OSError:
                continue

        fname = os.path.basename(abs_fp)
        info = inspected_by_rel.get(rel_fp)
        meta_rec = sidecar_meta.get(rel_fp) or {}

        workshop_id = str(meta_rec.get('workshop_id') or '').strip()
        if not workshop_id:
            m_wid = _FILENAME_WORKSHOP_ID_RE.search(fname)
            if m_wid:
                workshop_id = m_wid.group(1)
        workshop_title = str(meta_rec.get('workshop_title') or '').strip()

        if info is None:
            stem_title = os.path.splitext(fname)[0]
            item = {
                'rel_path': rel_fp,
                'filename': fname,
                'subdir': os.path.dirname(rel_fp),
                'is_multi_volume': len(vol_files) > 1,
                'volume_files': vol_files,
                'size': entry_size,
                'size_human': format_bytes_human(entry_size),
                'mtime': datetime.fromtimestamp(latest_mtime).strftime('%Y-%m-%d %H:%M:%S'),
                'mtime_ts': round(latest_mtime, 3),
                'kind': 'invalid',
                'title_zh': workshop_title or stem_title,
                'title_en': workshop_title or stem_title,
                'author': '',
                'version': '',
                'tagline': '',
                'mission_ids': [],
                'modes': [],
                'chapter_count': 0,
                'chapters': [],
                'bsp_maps': [],
                'workshop_id': workshop_id,
                'workshop_title': workshop_title,
                'source_type': meta_rec.get('source_type', ''),
            }
            addon_count += 1
            total_size += entry_size
            items.append(item)
            continue

        addon_info = info.get('addon_info') or {}
        tokens_zh = info.get('tokens_zh') or {}
        tokens_en = info.get('tokens_en') or {}
        bsp_maps = list(info.get('bsp_maps') or [])
        parsed_missions = [
            m for m in (info.get('missions') or [])
            if not m.get('builtin')
            and m['id'].lower() not in EXCLUDED_MISSIONS
            and m['id'].lower() not in _OFFICIAL_CAMPAIGN_BY_ID
        ]

        chapters_out = []
        modes_seen = []
        mission_ids = []
        title_zh = ''
        title_en = ''

        if parsed_missions:
            seen_chapter_codes = set()
            for m_data in parsed_missions:
                mission_ids.append(m_data['id'])
                t_zh, t_en = _resolve_third_party_campaign_titles(
                    mission_id=m_data['id'],
                    display_title=m_data.get('display_title', ''),
                    addon_title=addon_info.get('title', '') or workshop_title,
                    vpk_file=fname,
                    mission_phrases=mission_phrases,
                    tokens_zh=tokens_zh,
                    tokens_en=tokens_en,
                )
                if not title_zh or (not _has_cjk(title_zh) and _has_cjk(t_zh)):
                    title_zh = t_zh
                if not title_en:
                    title_en = t_en

                for mode_k in m_data['modes'].keys():
                    if mode_k not in modes_seen:
                        modes_seen.append(mode_k)

                # 优先取 coop 章节展示，无 coop 时取第一个非空模式
                pref_list = (
                    m_data['modes'].get('coop')
                    or m_data['modes'].get('versus')
                    or next(iter(m_data['modes'].values()), [])
                )
                for ch in pref_list:
                    raw_code = ch['code']
                    c_low = raw_code.lower()
                    if c_low in seen_chapter_codes:
                        continue
                    seen_chapter_codes.add(c_low)
                    actual_code = bsp_case_map.get(c_low, raw_code)
                    idx = len(chapters_out) + 1
                    czh, cen = _resolve_chapter_titles(
                        actual_code, idx, ch.get('display_name', ''),
                        chapter_phrases, tokens_zh, tokens_en,
                    )
                    chapters_out.append({
                        'index': idx,
                        'code': actual_code,
                        'title_zh': czh,
                        'title_en': cen,
                        'missing_bsp': c_low not in bsp_case_map,
                    })

        elif bsp_maps:
            non_excluded = [b for b in bsp_maps if b.lower() not in EXCLUDED_LOOSE_BSPS] or list(bsp_maps)
            non_excluded.sort(key=_natural_bsp_sort_key)
            syn_id = f"vpk::{os.path.splitext(fname)[0]}"
            title_zh, title_en = _resolve_third_party_campaign_titles(
                mission_id=syn_id,
                display_title='',
                addon_title=addon_info.get('title', '') or workshop_title,
                vpk_file=fname,
                mission_phrases=mission_phrases,
                tokens_zh=tokens_zh,
                tokens_en=tokens_en,
            )
            modes_seen = ['coop']
            for idx, bsp_code in enumerate(non_excluded, start=1):
                czh, cen = _resolve_chapter_titles(
                    bsp_code, idx, '', chapter_phrases, tokens_zh, tokens_en,
                )
                chapters_out.append({
                    'index': idx,
                    'code': bsp_code,
                    'title_zh': czh,
                    'title_en': cen,
                    'missing_bsp': False,
                })
        else:
            clean_addon = (addon_info.get('title') or '').strip()
            if clean_addon.lower() in {'n/a', 'addon'}:
                clean_addon = ''
            fallback_stem = re.sub(r'[_]+', ' ', os.path.splitext(fname)[0]).strip()
            title_zh = workshop_title or clean_addon or fallback_stem or fname
            title_en = clean_addon or workshop_title or fallback_stem or fname

        if workshop_title and not _has_cjk(title_zh) and _has_cjk(workshop_title):
            title_zh = workshop_title

        is_campaign = bool(parsed_missions or bsp_maps)
        if is_campaign:
            campaign_count += 1
            total_chapters += len(chapters_out)
        else:
            addon_count += 1

        total_size += entry_size
        items.append({
            'rel_path': rel_fp,
            'filename': fname,
            'subdir': os.path.dirname(rel_fp),
            'is_multi_volume': len(vol_files) > 1,
            'volume_files': vol_files,
            'size': entry_size,
            'size_human': format_bytes_human(entry_size),
            'mtime': datetime.fromtimestamp(latest_mtime).strftime('%Y-%m-%d %H:%M:%S'),
            'mtime_ts': round(latest_mtime, 3),
            'kind': 'campaign' if is_campaign else 'addon',
            'title_zh': title_zh or fname,
            'title_en': title_en or title_zh or fname,
            'author': addon_info.get('author', ''),
            'version': addon_info.get('version', ''),
            'tagline': addon_info.get('tagline', ''),
            'mission_ids': mission_ids,
            'modes': modes_seen,
            'chapter_count': len(chapters_out),
            'chapters': chapters_out,
            'bsp_maps': bsp_maps,
            'workshop_id': workshop_id,
            'workshop_title': workshop_title,
            'source_type': meta_rec.get('source_type', ''),
        })

    # 搜索过滤
    q = (search_query or '').strip().lower()
    if q:
        filtered = []
        for it in items:
            haystack_parts = [
                it['filename'],
                it['rel_path'],
                it['title_zh'],
                it['title_en'],
                it['author'],
                it['workshop_id'],
                it['workshop_title'],
                ' '.join(it['mission_ids']),
                ' '.join(it['bsp_maps']),
                ' '.join(f"{c['code']} {c['title_zh']} {c['title_en']}" for c in it['chapters']),
            ]
            if q in ' '.join(haystack_parts).lower():
                filtered.append(it)
        items = filtered

    disk_info = _collect_disk_usage(real_addons, total_size)
    return {
        'success': True,
        'server_deployed': server_deployed,
        'addons_dir_exists': True,
        'maps': items,
        'summary': {
            'total_count': campaign_count + addon_count,
            'campaign_count': campaign_count,
            'addon_count': addon_count,
            'total_chapters': total_chapters,
            'total_size': total_size,
            'total_size_human': format_bytes_human(total_size),
            **disk_info,
        },
    }


def rename_local_map(
    server_root: str,
    rel_path: str,
    new_name_raw: str,
    meta_store: Optional[MapMetadataStore] = None,
) -> dict:
    if not isinstance(rel_path, str) or '\x00' in rel_path:
        raise ValueError('地图文件路径无效')
    if not isinstance(new_name_raw, str):
        raise ValueError('新名称不能为空')
    if '\x00' in new_name_raw:
        raise ValueError('新名称包含非法字符或路径分隔符')

    proc = _run_api_script(['rename_map', rel_path, new_name_raw], server_root=server_root, timeout=60)
    if proc.returncode != 0:
        err_msg = (proc.stderr or proc.stdout or '').strip() or '重命名失败'
        if proc.returncode == 2:
            raise FileNotFoundError(err_msg)
        if proc.returncode == 3:
            raise FileExistsError(err_msg)
        if proc.returncode == 1:
            raise ValueError(err_msg)
        raise RuntimeError(err_msg)

    try:
        res = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"解析重命名脚本输出失败: {proc.stdout!r}") from exc

    if res.get('old_path') != res.get('new_path'):
        if meta_store:
            meta_store.rename_key(res['old_path'], res['new_path'])
        clear_map_caches()
    return res


def delete_local_maps(
    server_root: str,
    rel_paths: List[str],
    meta_store: Optional[MapMetadataStore] = None,
) -> dict:
    if not isinstance(rel_paths, list) or not rel_paths:
        raise ValueError('请至少选择一个要删除的地图文件')

    cli_paths: List[str] = []
    pre_failed: List[dict] = []
    seen = set()

    for raw_p in rel_paths:
        if not isinstance(raw_p, str) or not raw_p.strip():
            continue
        key_raw = raw_p.strip()
        if key_raw in seen:
            continue
        seen.add(key_raw)
        if '\x00' in key_raw:
            pre_failed.append({'path': key_raw, 'error': '地图文件路径无效'})
            continue
        cli_paths.append(key_raw)

    if not cli_paths:
        return {
            'deleted': [],
            'failed': pre_failed,
            'freed_bytes': 0,
            'freed_human': format_bytes_human(0),
        }

    proc = _run_api_script(['delete_maps', *cli_paths], server_root=server_root, timeout=120)
    if proc.returncode != 0:
        err_msg = (proc.stderr or proc.stdout or '').strip() or '删除地图失败'
        if proc.returncode == 1:
            raise ValueError(err_msg)
        raise RuntimeError(err_msg)

    try:
        parsed = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"解析删除脚本输出失败: {proc.stdout!r}") from exc

    deleted = list(parsed.get('deleted') or [])
    failed = pre_failed + list(parsed.get('failed') or [])
    freed_bytes = int(parsed.get('freed_bytes') or 0)

    if deleted:
        if meta_store:
            meta_store.remove_keys(deleted)
        clear_map_caches()

    return {
        'deleted': deleted,
        'failed': failed,
        'freed_bytes': freed_bytes,
        'freed_human': format_bytes_human(freed_bytes),
    }


# ==================== 多格式安全解压（复用 L4D2_Manager_API.sh）与 VPK 安装器 ====================

def _extract_archive_vpks_safe(
    ext_low: str,
    archive_path: str,
    dest_dir: str,
    server_root: str,
) -> List[str]:
    """统一调用 L4D2_Manager_API.sh extract_map_archive 安全解压 .zip / .7z / .rar 并提取 .vpk"""
    if ext_low not in ('.zip', '.7z', '.rar'):
        raise ValueError(f"不支持的压缩格式: {ext_low}")

    proc = _run_api_script(
        ['extract_map_archive', ext_low, archive_path, dest_dir],
        server_root=server_root,
        timeout=600,
    )
    if proc.returncode != 0:
        err_msg = (proc.stderr or proc.stdout or '').strip() or f"解压 {ext_low} 压缩包失败"
        if proc.returncode == 4:
            raise RuntimeError(err_msg)
        raise ValueError(err_msg)

    try:
        parsed = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"解析解压脚本输出失败: {proc.stdout!r}") from exc

    return list(parsed.get('vpks') or [])


def _validate_single_vpk_candidate(vpk_path: str, has_sibling_dir_vpk: bool = False) -> None:
    try:
        sz = os.path.getsize(vpk_path)
    except OSError as exc:
        raise ValueError(f"无法访问 VPK 文件: {exc}") from exc
    if sz <= 0:
        raise ValueError(f"VPK 文件为空: {os.path.basename(vpk_path)}")

    magic_ext, is_html = detect_package_magic(vpk_path)
    if is_html:
        raise ValueError('文件内容为网页 (HTML) 而非有效 VPK 地图文件，请确认链接是否为真实直链')

    fname = os.path.basename(vpk_path)
    if _MULTI_VOL_DATA_RE.match(fname) and has_sibling_dir_vpk:
        # 多卷 VPK 数据分卷 (*_000.vpk) 无 0x55AA1234 文件头，允许通过
        return

    if magic_ext != '.vpk':
        raise ValueError(f"无效的 VPK 文件头签名: {fname}（文件可能已损坏或并非真实 VPK）")


def _choose_destination_vpk_name(addons_dir: str, desired_name: str, overwrite: bool) -> str:
    clean = sanitize_filename(desired_name, default_stem='addon_map')
    if not clean.lower().endswith('.vpk'):
        clean = f"{clean}.vpk"
    if overwrite or not os.path.exists(os.path.join(addons_dir, clean)):
        return clean

    stem, ext = os.path.splitext(clean)
    counter = 1
    while True:
        cand = f"{stem}_{counter}{ext}"
        if not os.path.exists(os.path.join(addons_dir, cand)):
            return cand
        counter += 1


def install_map_package(
    server_root: str,
    package_path: str,
    original_filename: str,
    overwrite: bool = True,
    meta_store: Optional[MapMetadataStore] = None,
    source_meta: Optional[dict] = None,
) -> List[dict]:
    """
    将单个已合并/已下载的地图文件（.vpk / .zip / .rar / .7z）安装至 left4dead2/addons 目录。
    返回已安装的 VPK 描述列表。
    """
    safe_orig = sanitize_filename(original_filename, default_stem='map_package')
    _, ext = os.path.splitext(safe_orig)
    ext_low = ext.lower()

    # 若原文件名无有效扩展名，尝试按魔数自动识别
    if ext_low not in ALLOWED_PACKAGE_EXTS:
        detected_ext, is_html = detect_package_magic(package_path)
        if is_html:
            raise ValueError('下载内容为网页 (HTML) 而非有效地图或压缩包，请确认链接是否为真实直链')
        if detected_ext in ALLOWED_PACKAGE_EXTS:
            ext_low = detected_ext
            safe_orig = f"{safe_orig}{ext_low}"
        else:
            raise ValueError(f"不支持的文件格式 '{ext_low or '未知'}'，仅支持 .vpk / .zip / .rar / .7z")

    addons_dir = get_addons_dir(server_root)
    os.makedirs(addons_dir, exist_ok=True)
    staging_dir = get_staging_dir(server_root)
    os.makedirs(staging_dir, exist_ok=True)

    installed_records = []

    if ext_low == '.vpk':
        _validate_single_vpk_candidate(
            package_path,
            has_sibling_dir_vpk=bool(_MULTI_VOL_DATA_RE.match(safe_orig)),
        )
        final_name = _choose_destination_vpk_name(addons_dir, safe_orig, overwrite=overwrite)
        dest_path = os.path.join(addons_dir, final_name)
        tmp_dest = f"{dest_path}.installing.{uuid.uuid4().hex[:8]}"
        shutil.move(package_path, tmp_dest)
        os.replace(tmp_dest, dest_path)

        if meta_store and source_meta:
            meta_store.upsert(final_name, source_meta)

        vpk_info = inspect_vpk_file(dest_path)
        fsize = os.path.getsize(dest_path)
        installed_records.append({
            'filename': final_name,
            'rel_path': final_name,
            'size': fsize,
            'size_human': format_bytes_human(fsize),
            'bsp_count': len(vpk_info['bsp_maps']) if vpk_info else 0,
            'mission_count': len(vpk_info['missions']) if vpk_info else 0,
        })
    else:
        _, is_html = detect_package_magic(package_path)
        if is_html:
            raise ValueError('文件内容为网页 (HTML) 而非有效压缩包，请确认链接是否为真实直链')

        extract_dir = os.path.join(staging_dir, f"extract_{uuid.uuid4().hex}")
        try:
            vpk_candidates = _extract_archive_vpks_safe(
                ext_low=ext_low,
                archive_path=package_path,
                dest_dir=extract_dir,
                server_root=server_root,
            )

            if not vpk_candidates:
                raise ValueError('压缩包内未找到任何 .vpk 地图文件')

            cand_basenames_low = {os.path.basename(p).lower() for p in vpk_candidates}
            validated = []
            for vp in vpk_candidates:
                bn = os.path.basename(vp)
                m_data = _MULTI_VOL_DATA_RE.match(bn)
                has_dir = bool(
                    m_data and f"{m_data.group(1)}_dir.vpk".lower() in cand_basenames_low
                )
                _validate_single_vpk_candidate(vp, has_sibling_dir_vpk=has_dir)
                validated.append((vp, bn, has_dir))

            for vp, bn, has_dir in validated:
                # 多卷分包保持原始卷名对应关系，单文件遵循覆盖/去重策略
                final_name = (
                    sanitize_filename(bn)
                    if has_dir or _MULTI_VOL_DIR_RE.match(bn)
                    else _choose_destination_vpk_name(addons_dir, bn, overwrite=overwrite)
                )
                dest_path = os.path.join(addons_dir, final_name)
                tmp_dest = f"{dest_path}.installing.{uuid.uuid4().hex[:8]}"
                shutil.move(vp, tmp_dest)
                os.replace(tmp_dest, dest_path)

                if meta_store and source_meta:
                    meta_store.upsert(final_name, source_meta)

                vpk_info = inspect_vpk_file(dest_path)
                fsize = os.path.getsize(dest_path)
                installed_records.append({
                    'filename': final_name,
                    'rel_path': final_name,
                    'size': fsize,
                    'size_human': format_bytes_human(fsize),
                    'bsp_count': len(vpk_info['bsp_maps']) if vpk_info else 0,
                    'mission_count': len(vpk_info['missions']) if vpk_info else 0,
                })
        finally:
            shutil.rmtree(extract_dir, ignore_errors=True)

    clear_map_caches()
    return installed_records


# ==================== 5 MiB 分片并发续传引擎 ====================

class ChunkedUploadManager:
    """
    支持 .vpk / .zip / .rar / .7z 的 5 MiB 分片并发上传与断点续传管理器。
    每个分片独立原子落盘（000000, 000001, ...），天然无锁支持多线程高并发写入与精确续传校验。
    """

    def __init__(self, server_root: str, meta_store: Optional[MapMetadataStore] = None):
        self.server_root = server_root
        self.meta_store = meta_store
        self._lock = threading.Lock()

    def configure(self, server_root: str) -> None:
        with self._lock:
            self.server_root = server_root

    def _uploads_root(self) -> str:
        return os.path.join(get_staging_dir(self.server_root), 'uploads')

    def _session_dir(self, upload_id: str) -> str:
        if not isinstance(upload_id, str) or not _UPLOAD_ID_RE.match(upload_id):
            raise ValueError('无效的上传会话 ID')
        return os.path.join(self._uploads_root(), upload_id)

    @staticmethod
    def _expected_chunk_size(file_size: int, chunk_size: int, total_chunks: int, chunk_index: int) -> int:
        if chunk_index < 0 or chunk_index >= total_chunks:
            raise ValueError(f"分片索引越界: {chunk_index}")
        if chunk_index < total_chunks - 1:
            return chunk_size
        rem = file_size - (total_chunks - 1) * chunk_size
        return rem

    def _load_meta(self, session_dir: str) -> Optional[dict]:
        meta_path = os.path.join(session_dir, 'meta.json')
        if not os.path.isfile(meta_path):
            return None
        try:
            with open(meta_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            return data if isinstance(data, dict) else None
        except (OSError, json.JSONDecodeError):
            return None

    def _save_meta(self, session_dir: str, meta: dict) -> None:
        os.makedirs(session_dir, exist_ok=True)
        meta_path = os.path.join(session_dir, 'meta.json')
        tmp = f"{meta_path}.tmp.{os.getpid()}.{threading.get_ident()}"
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)
        os.replace(tmp, meta_path)

    def _scan_verified_chunks(self, session_dir: str, meta: dict) -> List[int]:
        chunks_dir = os.path.join(session_dir, 'chunks')
        if not os.path.isdir(chunks_dir):
            return []
        file_size = int(meta['file_size'])
        chunk_size = int(meta['chunk_size'])
        total_chunks = int(meta['total_chunks'])
        verified = []
        try:
            for name in os.listdir(chunks_dir):
                if not name.isdigit():
                    continue
                idx = int(name)
                if idx < 0 or idx >= total_chunks:
                    continue
                expected = self._expected_chunk_size(file_size, chunk_size, total_chunks, idx)
                fp = os.path.join(chunks_dir, name)
                try:
                    if os.path.isfile(fp) and os.path.getsize(fp) == expected:
                        verified.append(idx)
                except OSError:
                    continue
        except OSError:
            return []
        verified.sort()
        return verified

    def cleanup_stale_sessions(self, max_age_seconds: int = STALE_UPLOAD_TTL_SECONDS) -> int:
        root = self._uploads_root()
        if not os.path.isdir(root):
            return 0
        now = time.time()
        removed = 0
        try:
            for entry in os.listdir(root):
                sdir = os.path.join(root, entry)
                if not os.path.isdir(sdir):
                    continue
                meta = self._load_meta(sdir)
                updated_at = float((meta or {}).get('updated_at') or 0)
                if updated_at <= 0:
                    try:
                        updated_at = os.path.getmtime(sdir)
                    except OSError:
                        updated_at = now
                if now - updated_at > max_age_seconds:
                    shutil.rmtree(sdir, ignore_errors=True)
                    removed += 1
        except OSError:
            pass
        return removed

    def init_upload(
        self,
        filename: str,
        file_size: int,
        fingerprint: str = '',
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        overwrite: bool = True,
    ) -> dict:
        if not isinstance(filename, str) or not filename.strip():
            raise ValueError('文件名不能为空')
        safe_name = sanitize_filename(filename)
        _, ext = os.path.splitext(safe_name)
        ext_low = ext.lower()
        if ext_low not in ALLOWED_PACKAGE_EXTS:
            raise ValueError(f"不支持的上传格式 '{ext_low or '无后缀'}'，仅支持 .vpk / .zip / .rar / .7z")

        try:
            fsize = int(file_size)
        except (TypeError, ValueError):
            raise ValueError('文件大小无效')
        if fsize <= 0:
            raise ValueError('文件大小必须大于 0 字节')

        try:
            csize = int(chunk_size or DEFAULT_CHUNK_SIZE)
        except (TypeError, ValueError):
            csize = DEFAULT_CHUNK_SIZE
        if csize < MIN_CHUNK_SIZE or csize > MAX_CHUNK_SIZE:
            raise ValueError(f"分片大小必须在 {MIN_CHUNK_SIZE} ~ {MAX_CHUNK_SIZE} 字节之间")

        total_chunks = max(1, math.ceil(fsize / csize))
        fp_clean = str(fingerprint or '').strip()[:128]
        if not fp_clean:
            fp_clean = hashlib.sha256(f"{safe_name}:{fsize}:{csize}".encode('utf-8')).hexdigest()[:32]

        self.cleanup_stale_sessions()
        root = self._uploads_root()
        os.makedirs(root, exist_ok=True)

        with self._lock:
            # 查找匹配的可续传会话
            for entry in sorted(os.listdir(root)):
                if not _UPLOAD_ID_RE.match(entry):
                    continue
                sdir = os.path.join(root, entry)
                meta = self._load_meta(sdir)
                if not meta or meta.get('completing'):
                    continue
                if (
                    meta.get('fingerprint') == fp_clean
                    and meta.get('filename') == safe_name
                    and int(meta.get('file_size', 0)) == fsize
                    and int(meta.get('chunk_size', 0)) == csize
                ):
                    uploaded = self._scan_verified_chunks(sdir, meta)
                    meta['overwrite'] = bool(overwrite)
                    meta['updated_at'] = time.time()
                    self._save_meta(sdir, meta)
                    return {
                        'upload_id': entry,
                        'filename': safe_name,
                        'file_size': fsize,
                        'chunk_size': csize,
                        'total_chunks': total_chunks,
                        'uploaded_chunks': uploaded,
                        'resumed': len(uploaded) > 0,
                    }

            upload_id = uuid.uuid4().hex
            sdir = os.path.join(root, upload_id)
            os.makedirs(os.path.join(sdir, 'chunks'), exist_ok=True)
            now = time.time()
            meta = {
                'upload_id': upload_id,
                'fingerprint': fp_clean,
                'filename': safe_name,
                'ext': ext_low,
                'file_size': fsize,
                'chunk_size': csize,
                'total_chunks': total_chunks,
                'overwrite': bool(overwrite),
                'completing': False,
                'created_at': now,
                'updated_at': now,
            }
            self._save_meta(sdir, meta)

        return {
            'upload_id': upload_id,
            'filename': safe_name,
            'file_size': fsize,
            'chunk_size': csize,
            'total_chunks': total_chunks,
            'uploaded_chunks': [],
            'resumed': False,
        }

    def get_status(self, upload_id: str) -> dict:
        sdir = self._session_dir(upload_id)
        meta = self._load_meta(sdir)
        if not meta:
            raise FileNotFoundError('上传会话不存在或已过期')
        uploaded = self._scan_verified_chunks(sdir, meta)
        return {
            'upload_id': upload_id,
            'filename': meta['filename'],
            'file_size': meta['file_size'],
            'chunk_size': meta['chunk_size'],
            'total_chunks': meta['total_chunks'],
            'uploaded_chunks': uploaded,
        }

    def save_chunk(
        self,
        upload_id: str,
        chunk_index: int,
        stream_or_bytes,
        expected_sha256: str = '',
    ) -> dict:
        sdir = self._session_dir(upload_id)
        meta = self._load_meta(sdir)
        if not meta:
            raise FileNotFoundError('上传会话不存在或已过期')

        total_chunks = int(meta['total_chunks'])
        file_size = int(meta['file_size'])
        chunk_size = int(meta['chunk_size'])
        expected_len = self._expected_chunk_size(file_size, chunk_size, total_chunks, int(chunk_index))

        chunks_dir = os.path.join(sdir, 'chunks')
        os.makedirs(chunks_dir, exist_ok=True)
        final_chunk_path = os.path.join(chunks_dir, f"{int(chunk_index):06d}")
        tmp_chunk_path = f"{final_chunk_path}.tmp.{os.getpid()}.{threading.get_ident()}"

        hasher = hashlib.sha256() if expected_sha256 else None
        written = 0
        try:
            with open(tmp_chunk_path, 'wb') as out:
                if isinstance(stream_or_bytes, (bytes, bytearray, memoryview)):
                    raw = bytes(stream_or_bytes)
                    written = len(raw)
                    if written > expected_len:
                        raise ValueError(f"分片 #{chunk_index} 大小超出预期 ({written} > {expected_len})")
                    if hasher:
                        hasher.update(raw)
                    out.write(raw)
                else:
                    while True:
                        buf = stream_or_bytes.read(256 * 1024)
                        if not buf:
                            break
                        written += len(buf)
                        if written > expected_len:
                            raise ValueError(f"分片 #{chunk_index} 大小超出预期 ({written} > {expected_len})")
                        if hasher:
                            hasher.update(buf)
                        out.write(buf)

            if written != expected_len:
                raise ValueError(f"分片 #{chunk_index} 字节不完整（收到 {written}，预期 {expected_len}）")

            if hasher and hasher.hexdigest().lower() != expected_sha256.strip().lower():
                raise ValueError(f"分片 #{chunk_index} SHA-256 校验和不匹配")

            os.replace(tmp_chunk_path, final_chunk_path)
        finally:
            if os.path.exists(tmp_chunk_path):
                try:
                    os.remove(tmp_chunk_path)
                except OSError:
                    pass

        return {
            'upload_id': upload_id,
            'chunk_index': int(chunk_index),
            'received_bytes': written,
        }

    def complete_upload(self, upload_id: str, overwrite: Optional[bool] = None) -> dict:
        sdir = self._session_dir(upload_id)
        with self._lock:
            meta = self._load_meta(sdir)
            if not meta:
                raise FileNotFoundError('上传会话不存在或已过期')
            if meta.get('completing'):
                raise RuntimeError('该上传会话正在合并处理中，请勿重复提交')

            total_chunks = int(meta['total_chunks'])
            uploaded_set = set(self._scan_verified_chunks(sdir, meta))
            missing = [idx for idx in range(total_chunks) if idx not in uploaded_set]
            if missing:
                return {
                    'complete': False,
                    'missing_chunks': missing,
                    'uploaded_count': len(uploaded_set),
                    'total_chunks': total_chunks,
                }

            meta['completing'] = True
            meta['updated_at'] = time.time()
            if overwrite is not None:
                meta['overwrite'] = bool(overwrite)
            self._save_meta(sdir, meta)

        try:
            merged_path = os.path.join(sdir, f"merged{meta['ext']}")
            expected_total = int(meta['file_size'])
            chunks_dir = os.path.join(sdir, 'chunks')

            if not (os.path.isfile(merged_path) and os.path.getsize(merged_path) == expected_total):
                tmp_merged = f"{merged_path}.tmp"
                merged_written = 0
                with open(tmp_merged, 'wb') as out:
                    for idx in range(total_chunks):
                        cpath = os.path.join(chunks_dir, f"{idx:06d}")
                        with open(cpath, 'rb') as cf:
                            while True:
                                buf = cf.read(1024 * 1024)
                                if not buf:
                                    break
                                out.write(buf)
                                merged_written += len(buf)
                if merged_written != expected_total:
                    raise ValueError(f"合并后文件大小异常 ({merged_written} != {expected_total})")
                os.replace(tmp_merged, merged_path)

            installed = install_map_package(
                server_root=self.server_root,
                package_path=merged_path,
                original_filename=meta['filename'],
                overwrite=bool(meta.get('overwrite', True)),
                meta_store=self.meta_store,
                source_meta={'source_type': 'upload', 'original_package': meta['filename']},
            )
            shutil.rmtree(sdir, ignore_errors=True)
            return {
                'complete': True,
                'filename': meta['filename'],
                'installed_files': installed,
            }
        except Exception:
            with self._lock:
                cur_meta = self._load_meta(sdir)
                if cur_meta:
                    cur_meta['completing'] = False
                    cur_meta['updated_at'] = time.time()
                    self._save_meta(sdir, cur_meta)
            raise

    def abort_upload(self, upload_id: str) -> bool:
        sdir = self._session_dir(upload_id)
        if not os.path.isdir(sdir):
            return False
        shutil.rmtree(sdir, ignore_errors=True)
        return True


# ==================== 下载链接与 Steam 创意工坊 / 合集解析器 ====================

def classify_download_inputs(raw_input) -> Tuple[List[dict], List[dict]]:
    """
    识别用户输入的一条或多条下载源：
    支持：直链 (http/https)、Steam 创意工坊单品链接、创意工坊合集链接、纯工坊数字 ID。
    返回 (valid_entries, invalid_entries)
    """
    lines: List[str] = []
    if isinstance(raw_input, str):
        for ln in raw_input.splitlines():
            s = ln.strip()
            if not s or s.startswith('#'):
                continue
            lines.append(s)
    elif isinstance(raw_input, list):
        for item in raw_input:
            if isinstance(item, str):
                for ln in item.splitlines():
                    s = ln.strip()
                    if s and not s.startswith('#'):
                        lines.append(s)

    valid = []
    errors = []
    seen = set()

    for raw in lines:
        if _CONTROL_CHARS_RE.search(raw):
            errors.append({'input': raw, 'error': '输入包含非法控制字符'})
            continue

        # 1. 纯数字工坊 ID（支持一行以空格/逗号分隔的多个纯工坊 ID）
        tokens_to_check = [raw]
        if not raw.lower().startswith(('http://', 'https://', 'steam://')) and re.search(r'[\s,，;；]+', raw):
            split_parts = [p.strip() for p in re.split(r'[\s,，;；]+', raw) if p.strip()]
            if all(_PURE_WORKSHOP_ID_RE.match(p) for p in split_parts):
                tokens_to_check = split_parts

        for tok in tokens_to_check:
            m_pure = _PURE_WORKSHOP_ID_RE.match(tok)
            if m_pure:
                wid = m_pure.group(1)
                dedup_k = f"workshop:{wid}"
                if dedup_k not in seen:
                    seen.add(dedup_k)
                    valid.append({
                        'source_type': 'workshop_id',
                        'raw_input': tok,
                        'workshop_id': wid,
                        'url': STEAM_COMMUNITY_FILE_URL.format(workshop_id=wid),
                    })
                continue

            # 2. steam:// 协议工坊链接
            if tok.lower().startswith('steam://'):
                m_steam = _STEAM_URL_ID_RE.search(tok)
                if m_steam:
                    wid = m_steam.group(1)
                    dedup_k = f"workshop:{wid}"
                    if dedup_k not in seen:
                        seen.add(dedup_k)
                        valid.append({
                            'source_type': 'workshop_url',
                            'raw_input': tok,
                            'workshop_id': wid,
                            'url': STEAM_COMMUNITY_FILE_URL.format(workshop_id=wid),
                        })
                    continue
                errors.append({'input': tok, 'error': '无法从 steam:// 链接中提取有效的工坊 ID'})
                continue

            # 3. HTTP / HTTPS 链接（区分 Steam 创意工坊/合集链接 vs 普通直链）
            parsed = urllib.parse.urlparse(tok)
            if parsed.scheme.lower() in ('http', 'https') and parsed.netloc:
                if re.search(r'\s', tok):
                    errors.append({'input': tok, 'error': 'URL 不能包含空白字符'})
                    continue
                host_low = (parsed.hostname or '').lower()
                if host_low == 'steamcommunity.com' or host_low.endswith('.steamcommunity.com'):
                    qs = urllib.parse.parse_qs(parsed.query)
                    id_vals = qs.get('id') or []
                    wid = id_vals[0].strip() if id_vals else ''
                    if not wid or not wid.isdigit() or not (5 <= len(wid) <= 15):
                        m_fb = _STEAM_URL_ID_RE.search(tok)
                        wid = m_fb.group(1) if m_fb else ''
                    if not wid:
                        errors.append({'input': tok, 'error': 'Steam 创意工坊链接缺少有效的 id 参数'})
                        continue
                    dedup_k = f"workshop:{wid}"
                    if dedup_k not in seen:
                        seen.add(dedup_k)
                        valid.append({
                            'source_type': 'workshop_url',
                            'raw_input': tok,
                            'workshop_id': wid,
                            'url': tok,
                        })
                    continue

                dedup_k = f"direct:{tok}"
                if dedup_k not in seen:
                    seen.add(dedup_k)
                    valid.append({
                        'source_type': 'direct_url',
                        'raw_input': tok,
                        'workshop_id': '',
                        'url': tok,
                    })
                continue

            errors.append({
                'input': tok,
                'error': '无法识别的输入格式（请输入 http/https 直链、Steam 创意工坊/合集链接或 5~15 位工坊数字 ID）',
            })

    return valid, errors


def _steam_api_post_form(api_url: str, form_fields: Dict[str, str], timeout: float = 15.0) -> dict:
    encoded = urllib.parse.urlencode(form_fields).encode('utf-8')
    req = urllib.request.Request(
        api_url,
        data=encoded,
        method='POST',
        headers={
            'Content-Type': 'application/x-www-form-urlencoded',
            'User-Agent': HTTP_USER_AGENT,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(8 * 1024 * 1024)
    except urllib.error.HTTPError as exc:
        exc.close()
        raise
    return json.loads(raw.decode('utf-8', errors='replace'))


def fetch_published_file_details(workshop_ids: List[str], timeout: float = 15.0) -> Dict[str, dict]:
    """批量调用 ISteamRemoteStorage/GetPublishedFileDetails/v1/ 获取创意工坊条目详情"""
    clean_ids = []
    seen = set()
    for wid in workshop_ids:
        s = str(wid or '').strip()
        if s.isdigit() and s not in seen:
            seen.add(s)
            clean_ids.append(s)
    if not clean_ids:
        return {}

    out: Dict[str, dict] = {}
    batch_size = 50
    for start in range(0, len(clean_ids), batch_size):
        batch = clean_ids[start:start + batch_size]
        fields = {'itemcount': str(len(batch))}
        for idx, wid in enumerate(batch):
            fields[f'publishedfileids[{idx}]'] = wid
        payload = _steam_api_post_form(STEAM_PUBLISHED_FILE_API, fields, timeout=timeout)
        details = ((payload.get('response') or {}).get('publishedfiledetails')) or []
        for entry in details:
            if isinstance(entry, dict) and entry.get('publishedfileid'):
                out[str(entry['publishedfileid'])] = entry
    return out


def fetch_collection_children(collection_id: str, timeout: float = 15.0) -> Optional[List[dict]]:
    """
    调用 ISteamRemoteStorage/GetCollectionDetails/v1/ 检查指定 ID 是否为创意工坊合集。
    若为有效合集且包含子项，返回按 sortorder 排序后的 children 列表；否则返回 None。
    """
    fields = {
        'collectioncount': '1',
        'publishedfileids[0]': str(collection_id).strip(),
    }
    payload = _steam_api_post_form(STEAM_COLLECTION_API, fields, timeout=timeout)
    coll_list = ((payload.get('response') or {}).get('collectiondetails')) or []
    if not coll_list or not isinstance(coll_list[0], dict):
        return None
    coll = coll_list[0]
    children = coll.get('children')
    if int(coll.get('result') or 0) != 1 or not isinstance(children, list) or not children:
        return None
    sorted_children = sorted(
        (c for c in children if isinstance(c, dict) and c.get('publishedfileid')),
        key=lambda c: int(c.get('sortorder') or 0),
    )
    return sorted_children or None


def build_workshop_vpk_filename(workshop_id: str, title: str = '', steam_filename: str = '') -> str:
    """
    为创意工坊条目构造安全且不冲突的本地 .vpk 文件名。
    避免不同工坊地图因作者上传时均命名为 addon.vpk 而相互覆盖。
    """
    wid = str(workshop_id or '').strip()
    orig_base = sanitize_filename(steam_filename, default_stem='') if steam_filename else ''
    orig_stem, orig_ext = os.path.splitext(orig_base)

    if orig_stem and orig_stem.lower() not in _GENERIC_VPK_STEMS:
        safe_stem = orig_stem
        if wid and wid not in safe_stem:
            safe_stem = f"{safe_stem}_{wid}"
    else:
        clean_title = sanitize_filename(title, default_stem='')
        clean_title = re.sub(r'[\s]+', '_', clean_title).strip('_')
        if clean_title and clean_title.lower() not in _GENERIC_VPK_STEMS:
            if len(clean_title) > 72:
                clean_title = clean_title[:72].rstrip('_')
            safe_stem = f"{clean_title}_{wid}" if wid and wid not in clean_title else clean_title
        else:
            safe_stem = f"workshop_{wid}" if wid else 'workshop_map'

    ext = orig_ext.lower() if orig_ext.lower() in ALLOWED_PACKAGE_EXTS else '.vpk'
    return f"{safe_stem}{ext}"


def _format_single_workshop_detail(wid: str, detail: Optional[dict]) -> dict:
    if not detail or int(detail.get('result') or 0) != 1:
        return {
            'workshop_id': wid,
            'title': f"Workshop #{wid}",
            'file_size': 0,
            'size_human': '未知',
            'filename': f"workshop_{wid}.vpk",
            'file_url': '',
            'app_id': 0,
            'valid': False,
            'error': f"未找到创意工坊物品 #{wid}（可能不存在、已被作者删除或设为私密）",
        }

    app_id = int(detail.get('consumer_app_id') or detail.get('creator_app_id') or 0)
    title = str(detail.get('title') or f"Workshop #{wid}").strip()
    try:
        fsize = max(0, int(detail.get('file_size') or 0))
    except (TypeError, ValueError):
        fsize = 0
    raw_fname = str(detail.get('filename') or '').strip()
    file_url = str(detail.get('file_url') or '').strip()
    target_fname = build_workshop_vpk_filename(wid, title=title, steam_filename=raw_fname)

    if app_id and app_id != L4D2_APP_ID:
        return {
            'workshop_id': wid,
            'title': title,
            'file_size': fsize,
            'size_human': format_bytes_human(fsize) if fsize else '未知',
            'filename': target_fname,
            'file_url': '',
            'app_id': app_id,
            'valid': False,
            'error': f"该创意工坊物品不属于求生之路2（AppID: {app_id}，仅支持 550）",
        }

    return {
        'workshop_id': wid,
        'title': title,
        'file_size': fsize,
        'size_human': format_bytes_human(fsize) if fsize else '未知',
        'filename': target_fname,
        'steam_filename': raw_fname,
        'file_url': file_url,
        'preview_url': str(detail.get('preview_url') or '').strip(),
        'app_id': app_id or L4D2_APP_ID,
        'valid': True,
        'error': '',
    }


def resolve_workshop_target(workshop_id: str, max_collection_depth: int = 3) -> dict:
    """
    解析创意工坊单品或合集 ID（自动识别单品 vs 合集，并递归展开嵌套子合集）。
    """
    wid = str(workshop_id or '').strip()
    if not wid.isdigit():
        raise ValueError(f"无效的创意工坊 ID: {workshop_id}")

    root_details_map = fetch_published_file_details([wid])
    root_detail = root_details_map.get(wid)

    # 检查是否为合集
    visited_collections = set()
    leaf_ids: List[str] = []
    leaf_seen = set()

    def _collect_children(cid: str, depth: int) -> bool:
        if depth > max_collection_depth or cid in visited_collections:
            return False
        visited_collections.add(cid)
        children = fetch_collection_children(cid)
        if not children:
            return False
        for ch in children:
            c_wid = str(ch.get('publishedfileid') or '').strip()
            if not c_wid.isdigit():
                continue
            c_type = int(ch.get('filetype') or 0)
            if c_type == 2 and depth < max_collection_depth:
                if _collect_children(c_wid, depth + 1):
                    continue
            if c_wid not in leaf_seen:
                leaf_seen.add(c_wid)
                leaf_ids.append(c_wid)
        return True

    is_collection = _collect_children(wid, 1)
    if is_collection and leaf_ids:
        coll_title = (
            str((root_detail or {}).get('title') or '').strip()
            or f"创意工坊合集 #{wid}"
        )
        coll_app_id = int(
            (root_detail or {}).get('consumer_app_id')
            or (root_detail or {}).get('creator_app_id')
            or 0
        )
        if coll_app_id and coll_app_id != L4D2_APP_ID:
            return {
                'kind': 'collection',
                'workshop_id': wid,
                'title': coll_title,
                'valid': False,
                'error': f"该创意工坊合集不属于求生之路2（AppID: {coll_app_id}，仅支持 550）",
                'items': [],
                'total_size': 0,
                'total_size_human': '0 B',
            }

        child_details = fetch_published_file_details(leaf_ids)
        items = [_format_single_workshop_detail(cid, child_details.get(cid)) for cid in leaf_ids]
        valid_items = [it for it in items if it['valid']]
        total_sz = sum(it['file_size'] for it in valid_items)
        return {
            'kind': 'collection',
            'workshop_id': wid,
            'title': coll_title,
            'valid': len(valid_items) > 0,
            'error': '' if valid_items else '合集中没有可下载的有效求生之路2工坊物品',
            'items': items,
            'valid_count': len(valid_items),
            'total_count': len(items),
            'total_size': total_sz,
            'total_size_human': format_bytes_human(total_sz) if total_sz else '未知',
        }

    # 单品处理
    single = _format_single_workshop_detail(wid, root_detail)
    return {
        'kind': 'workshop_item',
        'workshop_id': wid,
        'title': single['title'],
        'valid': single['valid'],
        'error': single['error'],
        'items': [single],
        'valid_count': 1 if single['valid'] else 0,
        'total_count': 1,
        'total_size': single['file_size'],
        'total_size_human': single['size_human'],
    }


def probe_direct_url(url: str, timeout: float = 8.0) -> dict:
    """轻量探测直链元数据（文件名、大小）；即使远端不支持 HEAD 也允许入队由 GET 下载阶段识别"""
    parsed = urllib.parse.urlparse(url)
    path_name = urllib.parse.unquote(os.path.basename(parsed.path or '')).strip()
    fallback_name = sanitize_filename(path_name, default_stem='direct_download')

    file_size = 0
    detected_name = ''
    try:
        req = urllib.request.Request(url, method='HEAD', headers={'User-Agent': HTTP_USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            cd = resp.headers.get('Content-Disposition', '')
            if cd:
                detected_name = parse_content_disposition_filename(cd)
            if not detected_name:
                final_path = urllib.parse.urlparse(resp.geturl() or url).path
                detected_name = urllib.parse.unquote(os.path.basename(final_path or '')).strip()
            cl = resp.headers.get('Content-Length')
            if cl and str(cl).strip().isdigit():
                file_size = int(cl)
    except urllib.error.HTTPError as exc:
        exc.close()
    except Exception:
        pass

    final_name = sanitize_filename(detected_name or fallback_name, default_stem='direct_download')
    return {
        'kind': 'direct_url',
        'url': url,
        'title': final_name,
        'filename': final_name,
        'file_size': file_size,
        'size_human': format_bytes_human(file_size) if file_size else '下载时确定',
        'valid': True,
        'error': '',
    }


def preview_parse_inputs(raw_input) -> dict:
    classified, invalid_errors = classify_download_inputs(raw_input)
    results = []
    for entry in classified:
        stype = entry['source_type']
        if stype in ('workshop_id', 'workshop_url'):
            wid = entry['workshop_id']
            try:
                resolved = resolve_workshop_target(wid)
                resolved['source_type'] = stype
                resolved['raw_input'] = entry['raw_input']
                results.append(resolved)
            except Exception as exc:
                results.append({
                    'kind': 'workshop_item',
                    'source_type': stype,
                    'raw_input': entry['raw_input'],
                    'workshop_id': wid,
                    'title': f"Workshop #{wid}",
                    'valid': False,
                    'error': f"解析创意工坊 #{wid} 失败: {exc}",
                    'items': [],
                    'total_size': 0,
                    'total_size_human': '未知',
                })
        else:
            probed = probe_direct_url(entry['url'])
            probed['source_type'] = 'direct_url'
            probed['raw_input'] = entry['raw_input']
            results.append(probed)

    return {
        'entries': results,
        'errors': invalid_errors,
    }


# ==================== 后台地图下载与解析任务队列 ====================

class _TaskCancelledError(Exception):
    pass


class MapDownloadTaskManager:
    """
    后台地图下载与解析任务队列：
    - 支持直链 (.vpk / .zip / .rar / .7z)、Steam 创意工坊单品链接、创意工坊合集链接、工坊数字 ID
    - 惰性启动后台工作线程（无任务时零后台常驻线程），支持任务取消、失败项增量重试与状态持久化
    """

    def __init__(
        self,
        server_root: str,
        logs_dir: str,
        meta_store: Optional[MapMetadataStore] = None,
        steamcmd_dir: str = '/home/steam/steamcmd',
        steam_account_provider=None,
        deploy_env_provider=None,
        max_workers: int = MAX_CONCURRENT_DOWNLOAD_TASKS,
    ):
        self.server_root = server_root
        self.logs_dir = logs_dir
        self.meta_store = meta_store
        self.steamcmd_dir = steamcmd_dir
        self.steam_account_provider = steam_account_provider
        self.deploy_env_provider = deploy_env_provider
        self.max_workers = max(1, int(max_workers))

        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._tasks: Dict[str, dict] = {}
        self._task_order: List[str] = []
        self._cancel_events: Dict[str, threading.Event] = {}
        self._loaded = False
        self._active_workers = 0
        self._stopping = False

    def configure(self, server_root: str, logs_dir: str, steamcmd_dir: Optional[str] = None) -> None:
        with self._lock:
            changed = (self.server_root != server_root) or (self.logs_dir != logs_dir)
            self.server_root = server_root
            self.logs_dir = logs_dir
            if steamcmd_dir is not None:
                self.steamcmd_dir = steamcmd_dir
            if changed:
                self._loaded = False
                self._tasks.clear()
                self._task_order.clear()

    @property
    def tasks_file_path(self) -> str:
        return os.path.join(self.logs_dir, 'map_download_tasks.json')

    def _ensure_loaded_unlocked(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        fp = self.tasks_file_path
        if not os.path.isfile(fp):
            return
        try:
            with open(fp, 'r', encoding='utf-8') as f:
                raw_list = json.load(f)
        except (OSError, json.JSONDecodeError):
            return
        if not isinstance(raw_list, list):
            return

        mutated = False
        for item in raw_list:
            if not isinstance(item, dict) or not item.get('id'):
                continue
            tid = str(item['id'])
            if item.get('status') in ('queued', 'parsing', 'downloading', 'extracting'):
                item['status'] = 'failed'
                item['error'] = '面板服务重启导致任务中断，可点击重试继续下载'
                item['speed_bps'] = 0
                mutated = True
            self._tasks[tid] = item
            self._task_order.append(tid)

        if mutated:
            self._persist_unlocked()

    def _persist_unlocked(self) -> None:
        os.makedirs(self.logs_dir, exist_ok=True)
        if len(self._task_order) > MAX_TASK_HISTORY:
            removable = [
                tid for tid in reversed(self._task_order)
                if self._tasks.get(tid, {}).get('status') in ('completed', 'failed', 'cancelled')
            ]
            while len(self._task_order) > MAX_TASK_HISTORY and removable:
                old_id = removable.pop(0)
                self._task_order.remove(old_id)
                self._tasks.pop(old_id, None)
                self._cancel_events.pop(old_id, None)

        ordered = [self._tasks[tid] for tid in self._task_order if tid in self._tasks]
        fp = self.tasks_file_path
        tmp = f"{fp}.tmp.{os.getpid()}.{threading.get_ident()}"
        try:
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(ordered, f, ensure_ascii=False, indent=2)
            os.replace(tmp, fp)
        except OSError:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass

    @staticmethod
    def _serialize_task(task: dict) -> dict:
        t = copy.deepcopy(task)
        dl = int(t.get('downloaded_bytes') or 0)
        tot = int(t.get('total_bytes') or 0)
        spd = float(t.get('speed_bps') or 0.0)
        t['downloaded_human'] = format_bytes_human(dl)
        t['total_human'] = format_bytes_human(tot) if tot > 0 else '未知'
        t['speed_human'] = f"{format_bytes_human(int(spd))}/s" if spd > 0 else ''
        return t

    def list_tasks(self) -> dict:
        with self._lock:
            self._ensure_loaded_unlocked()
            tasks = [self._serialize_task(self._tasks[tid]) for tid in self._task_order if tid in self._tasks]

        counts = {
            'total': len(tasks),
            'active': sum(1 for t in tasks if t['status'] in ('parsing', 'downloading', 'extracting')),
            'queued': sum(1 for t in tasks if t['status'] == 'queued'),
            'completed': sum(1 for t in tasks if t['status'] == 'completed'),
            'failed': sum(1 for t in tasks if t['status'] in ('failed', 'cancelled')),
        }
        return {
            'tasks': tasks,
            'counts': counts,
        }

    def get_task(self, task_id: str) -> Optional[dict]:
        with self._lock:
            self._ensure_loaded_unlocked()
            t = self._tasks.get(task_id)
            return self._serialize_task(t) if t else None

    def _spawn_workers_if_needed_unlocked(self) -> None:
        if self._stopping:
            return
        queued_count = sum(1 for t in self._tasks.values() if t.get('status') == 'queued')
        needed = min(self.max_workers - self._active_workers, queued_count)
        for _ in range(max(0, needed)):
            self._active_workers += 1
            th = threading.Thread(
                target=self._worker_loop,
                name=f"l4d2-map-dl-{uuid.uuid4().hex[:6]}",
                daemon=True,
            )
            th.start()

    def enqueue_inputs(self, raw_input=None, pre_parsed_items: Optional[List[dict]] = None, overwrite: bool = True) -> dict:
        created_tasks = []
        errors = []

        with self._lock:
            self._ensure_loaded_unlocked()

            if isinstance(pre_parsed_items, list) and pre_parsed_items:
                for p_item in pre_parsed_items:
                    if not isinstance(p_item, dict):
                        continue
                    wid = str(p_item.get('workshop_id') or '').strip()
                    url = str(p_item.get('url') or p_item.get('file_url') or '').strip()
                    title = str(p_item.get('title') or wid or url).strip()
                    if not wid and not url:
                        continue
                    tid = uuid.uuid4().hex[:16]
                    stype = 'workshop_id' if wid else 'direct_url'
                    item_record = {
                        'workshop_id': wid,
                        'url': url,
                        'file_url': str(p_item.get('file_url') or '').strip(),
                        'title': title,
                        'filename': str(p_item.get('filename') or '').strip(),
                        'file_size': max(0, int(p_item.get('file_size') or 0)),
                        'status': 'pending',
                        'error': '',
                        'installed_files': [],
                    }
                    task = {
                        'id': tid,
                        'source_type': stype,
                        'source_kind': 'workshop_item' if wid else 'direct_url',
                        'raw_input': wid or url,
                        'workshop_id': wid,
                        'url': STEAM_COMMUNITY_FILE_URL.format(workshop_id=wid) if wid else url,
                        'title': title,
                        'status': 'queued',
                        'overwrite': bool(overwrite),
                        'progress': 0.0,
                        'downloaded_bytes': 0,
                        'total_bytes': item_record['file_size'],
                        'speed_bps': 0.0,
                        'current_item': '',
                        'total_items': 1,
                        'completed_items': 0,
                        'items': [item_record],
                        'installed_files': [],
                        'error': '',
                        'created_at': _now_str(),
                        'updated_at': _now_str(),
                        'finished_at': '',
                    }
                    self._tasks[tid] = task
                    self._task_order.insert(0, tid)
                    self._cancel_events[tid] = threading.Event()
                    created_tasks.append(self._serialize_task(task))
            else:
                classified, errors = classify_download_inputs(raw_input)
                if not classified and not errors:
                    raise ValueError('请输入有效的下载直链、Steam 创意工坊/合集链接或工坊 ID')

                for entry in classified:
                    tid = uuid.uuid4().hex[:16]
                    stype = entry['source_type']
                    wid = entry['workshop_id']
                    url = entry['url']
                    if stype == 'direct_url':
                        parsed_path = urllib.parse.unquote(os.path.basename(urllib.parse.urlparse(url).path or ''))
                        init_title = sanitize_filename(parsed_path, default_stem=url[:64])
                    else:
                        init_title = f"创意工坊 #{wid}"

                    task = {
                        'id': tid,
                        'source_type': stype,
                        'source_kind': 'direct_url' if stype == 'direct_url' else 'workshop_pending',
                        'raw_input': entry['raw_input'],
                        'workshop_id': wid,
                        'url': url,
                        'title': init_title,
                        'status': 'queued',
                        'overwrite': bool(overwrite),
                        'progress': 0.0,
                        'downloaded_bytes': 0,
                        'total_bytes': 0,
                        'speed_bps': 0.0,
                        'current_item': '',
                        'total_items': 0,
                        'completed_items': 0,
                        'items': [],
                        'installed_files': [],
                        'error': '',
                        'created_at': _now_str(),
                        'updated_at': _now_str(),
                        'finished_at': '',
                    }
                    self._tasks[tid] = task
                    self._task_order.insert(0, tid)
                    self._cancel_events[tid] = threading.Event()
                    created_tasks.append(self._serialize_task(task))

            if created_tasks:
                self._persist_unlocked()
                self._spawn_workers_if_needed_unlocked()
                self._cond.notify_all()

        return {
            'tasks': created_tasks,
            'errors': errors,
        }

    def cancel_task(self, task_id: str) -> dict:
        with self._lock:
            self._ensure_loaded_unlocked()
            task = self._tasks.get(task_id)
            if not task:
                raise FileNotFoundError('任务不存在')

            ev = self._cancel_events.get(task_id)
            if ev:
                ev.set()

            if task['status'] == 'queued':
                task['status'] = 'cancelled'
                task['speed_bps'] = 0.0
                task['error'] = '任务已取消'
                task['updated_at'] = _now_str()
                task['finished_at'] = _now_str()
                self._persist_unlocked()
            elif task['status'] in ('parsing', 'downloading', 'extracting'):
                task['updated_at'] = _now_str()
            else:
                raise ValueError('当前任务已结束，无需取消')

            return self._serialize_task(task)

    def retry_task(self, task_id: str) -> dict:
        with self._lock:
            self._ensure_loaded_unlocked()
            task = self._tasks.get(task_id)
            if not task:
                raise FileNotFoundError('任务不存在')
            if task['status'] not in ('failed', 'cancelled'):
                raise ValueError('仅失败或已取消的任务支持重试')

            addons_dir = get_addons_dir(self.server_root)
            for sub in task.get('items', []):
                if sub.get('status') == 'completed':
                    # 若此前已下载完成的子项文件仍在磁盘上，则跳过重复下载
                    inst = sub.get('installed_files') or []
                    still_exists = bool(inst) and all(
                        os.path.isfile(os.path.join(addons_dir, f.get('rel_path', '')))
                        for f in inst
                    )
                    if still_exists:
                        continue
                sub['status'] = 'pending'
                sub['error'] = ''

            task['status'] = 'queued'
            task['error'] = ''
            task['speed_bps'] = 0.0
            task['finished_at'] = ''
            task['updated_at'] = _now_str()
            if not task.get('items'):
                task['progress'] = 0.0
                task['downloaded_bytes'] = 0

            self._cancel_events[task_id] = threading.Event()
            self._persist_unlocked()
            self._spawn_workers_if_needed_unlocked()
            self._cond.notify_all()
            return self._serialize_task(task)

    def delete_task(self, task_id: str) -> bool:
        with self._lock:
            self._ensure_loaded_unlocked()
            task = self._tasks.get(task_id)
            if not task:
                return False
            if task['status'] in ('parsing', 'downloading', 'extracting'):
                raise ValueError('任务正在执行中，请先取消任务后再移除')
            self._tasks.pop(task_id, None)
            if task_id in self._task_order:
                self._task_order.remove(task_id)
            self._cancel_events.pop(task_id, None)
            self._persist_unlocked()
            return True

    def clear_finished_tasks(self, scope: str = 'finished') -> int:
        target_states = {'completed'} if scope == 'completed' else {'completed', 'failed', 'cancelled'}
        with self._lock:
            self._ensure_loaded_unlocked()
            to_remove = [tid for tid, t in self._tasks.items() if t.get('status') in target_states]
            for tid in to_remove:
                self._tasks.pop(tid, None)
                self._cancel_events.pop(tid, None)
            if to_remove:
                remove_set = set(to_remove)
                self._task_order = [tid for tid in self._task_order if tid not in remove_set]
                self._persist_unlocked()
            return len(to_remove)

    def shutdown(self, timeout: float = 2.0) -> None:
        with self._lock:
            self._stopping = True
            for ev in self._cancel_events.values():
                ev.set()
            self._cond.notify_all()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self._lock:
                if self._active_workers == 0:
                    break
            time.sleep(0.02)
        with self._lock:
            self._stopping = False

    def _next_queued_task_unlocked(self) -> Optional[Tuple[str, threading.Event]]:
        # FIFO: _task_order 中新任务插在头部，因此从尾部取最早排队的任务
        for tid in reversed(self._task_order):
            t = self._tasks.get(tid)
            if t and t.get('status') == 'queued':
                t['status'] = 'parsing'
                t['error'] = ''
                t['updated_at'] = _now_str()
                ev = self._cancel_events.setdefault(tid, threading.Event())
                return tid, ev
        return None

    def _worker_loop(self) -> None:
        try:
            while True:
                with self._lock:
                    if self._stopping:
                        return
                    picked = self._next_queued_task_unlocked()
                    if not picked:
                        # 队列已清空，工作线程自动退出，保持空闲零线程开销
                        return
                    task_id, cancel_ev = picked
                    self._persist_unlocked()

                self._run_single_task(task_id, cancel_ev)
        finally:
            with self._lock:
                self._active_workers = max(0, self._active_workers - 1)
                # 防止退出瞬间恰好有新任务入队
                if not self._stopping:
                    self._spawn_workers_if_needed_unlocked()

    def _update_task_fields(self, task_id: str, persist: bool = False, **fields) -> None:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return
            task.update(fields)
            task['updated_at'] = _now_str()
            if persist:
                self._persist_unlocked()

    def _http_download_with_resume(
        self,
        url: str,
        dest_part_path: str,
        cancel_ev: threading.Event,
        known_size: int = 0,
        on_progress=None,
        max_retries: int = 3,
    ) -> Tuple[str, int]:
        """
        支持 HTTP Range 断点续传、实时速率统计与毫秒级取消响应的流式下载器。
        返回 (resolved_filename_hint, total_written_bytes)
        """
        os.makedirs(os.path.dirname(dest_part_path), exist_ok=True)
        resolved_name = ''
        attempt = 0
        last_err = None

        while attempt < max_retries:
            if cancel_ev.is_set():
                raise _TaskCancelledError()

            existing_bytes = os.path.getsize(dest_part_path) if os.path.isfile(dest_part_path) else 0
            headers = {'User-Agent': HTTP_USER_AGENT}
            if existing_bytes > 0:
                headers['Range'] = f"bytes={existing_bytes}-"

            try:
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=30) as resp:
                    status_code = getattr(resp, 'status', None) or resp.getcode() or 200
                    cd = resp.headers.get('Content-Disposition', '')
                    if cd:
                        resolved_name = parse_content_disposition_filename(cd)
                    if not resolved_name:
                        final_url = resp.geturl() or url
                        path_bn = urllib.parse.unquote(os.path.basename(urllib.parse.urlparse(final_url).path or ''))
                        if path_bn:
                            resolved_name = path_bn

                    cl_hdr = resp.headers.get('Content-Length')
                    cl_val = int(cl_hdr) if (cl_hdr and str(cl_hdr).strip().isdigit()) else 0

                    if existing_bytes > 0 and status_code == 206:
                        mode = 'ab'
                        downloaded = existing_bytes
                        total_expected = (existing_bytes + cl_val) if cl_val > 0 else known_size
                    else:
                        mode = 'wb'
                        downloaded = 0
                        total_expected = cl_val if cl_val > 0 else known_size

                    speed_t0 = time.monotonic()
                    speed_bytes = 0
                    current_speed = 0.0
                    last_report = 0.0

                    with open(dest_part_path, mode) as out:
                        while True:
                            if cancel_ev.is_set():
                                raise _TaskCancelledError()
                            chunk = resp.read(64 * 1024)
                            if not chunk:
                                break
                            out.write(chunk)
                            n = len(chunk)
                            downloaded += n
                            speed_bytes += n

                            now_m = time.monotonic()
                            dt = now_m - speed_t0
                            if dt >= 0.35:
                                inst_speed = speed_bytes / dt
                                current_speed = inst_speed if current_speed <= 0 else (0.65 * inst_speed + 0.35 * current_speed)
                                speed_t0 = now_m
                                speed_bytes = 0

                            if on_progress and (now_m - last_report >= 0.15):
                                last_report = now_m
                                on_progress(downloaded, total_expected, current_speed)

                    if on_progress:
                        on_progress(downloaded, max(total_expected, downloaded), current_speed)
                    return resolved_name, downloaded

            except _TaskCancelledError:
                raise
            except urllib.error.HTTPError as exc:
                err_code = exc.code
                err_reason = exc.reason
                exc.close()
                # 416 Range Not Satisfiable 时清空残片重下
                if err_code == 416 and os.path.exists(dest_part_path):
                    try:
                        os.remove(dest_part_path)
                    except OSError:
                        pass
                if 400 <= err_code < 500 and err_code not in (408, 416, 429):
                    raise RuntimeError(f"HTTP 下载失败 ({err_code} {err_reason})") from None
                last_err = f"HTTP {err_code} {err_reason}"
            except Exception as exc:
                last_err = exc

            attempt += 1
            if attempt < max_retries:
                for _ in range(5 * attempt):
                    if cancel_ev.is_set():
                        raise _TaskCancelledError()
                    time.sleep(0.1)

        raise RuntimeError(f"网络下载失败（已重试 {max_retries} 次）: {last_err}")

    def _download_workshop_via_steamcmd(
        self,
        workshop_id: str,
        staging_root: str,
        cancel_ev: threading.Event,
    ) -> str:
        """当创意工坊条目无公开 UGC file_url 时，下沉调用 L4D2_Manager_API.sh 复用 Get-SteamCMD / Invoke-SteamCMD 下载"""
        if not os.path.isfile(API_SCRIPT_PATH):
            raise RuntimeError(f"未找到后端管理脚本: {API_SCRIPT_PATH}")

        ws_install_dir = os.path.join(staging_root, f"steamcmd_ws_{workshop_id}_{uuid.uuid4().hex[:6]}")
        moved_tmp = os.path.join(staging_root, f"ws_{workshop_id}_{uuid.uuid4().hex[:6]}.pkg")

        env = os.environ.copy()
        env['SERVER_ROOT'] = self.server_root
        env['STEAMCMD_DIR'] = self.steamcmd_dir
        env['L4D2_APP_ID'] = str(L4D2_APP_ID)

        if callable(self.deploy_env_provider):
            try:
                extra_env = self.deploy_env_provider() or {}
                for k, v in extra_env.items():
                    if v is not None:
                        env[str(k)] = str(v)
            except Exception:
                pass

        if callable(self.steam_account_provider):
            try:
                user, pwd = self.steam_account_provider()
                if user and pwd:
                    env['STEAM_USER'] = str(user)
                    env['STEAM_PASSWORD'] = str(pwd)
            except Exception:
                pass

        cmd = [
            'bash',
            API_SCRIPT_PATH,
            'download_workshop_item',
            str(workshop_id),
            ws_install_dir,
            moved_tmp,
        ]
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env=env,
        )
        output_tail: List[str] = []
        buf = b''
        try:
            fd = proc.stdout.fileno() if proc.stdout else -1
            eof = fd < 0
            while not eof:
                if cancel_ev.is_set():
                    _terminate_process_group(proc)
                    raise _TaskCancelledError()

                ready, _, _ = select.select([fd], [], [], 0.15)
                if not ready:
                    if proc.poll() is not None:
                        r2, _, _ = select.select([fd], [], [], 0)
                        if not r2:
                            break
                        ready = r2
                    else:
                        continue

                chunk = os.read(fd, 4096)
                if not chunk:
                    eof = True
                else:
                    buf += chunk
                    while b'\n' in buf:
                        raw_line, buf = buf.split(b'\n', 1)
                        s = raw_line.decode('utf-8', errors='replace').strip()
                        if s:
                            output_tail.append(s)
                            if len(output_tail) > 25:
                                output_tail = output_tail[-25:]

            if buf:
                s = buf.decode('utf-8', errors='replace').strip()
                if s:
                    output_tail.append(s)
                    if len(output_tail) > 25:
                        output_tail = output_tail[-25:]

            rc = proc.wait()
        except _TaskCancelledError:
            shutil.rmtree(ws_install_dir, ignore_errors=True)
            if os.path.exists(moved_tmp):
                try:
                    os.remove(moved_tmp)
                except OSError:
                    pass
            raise
        finally:
            if proc.stdout:
                proc.stdout.close()

        shutil.rmtree(ws_install_dir, ignore_errors=True)
        if rc != 0 or not os.path.isfile(moved_tmp):
            if os.path.exists(moved_tmp):
                try:
                    os.remove(moved_tmp)
                except OSError:
                    pass
            tail_joined = ' '.join(output_tail[-5:])
            tail_msg = tail_joined if len(tail_joined) <= 260 else ('...' + tail_joined[-257:])
            raise RuntimeError(f"SteamCMD 下载工坊物品 #{workshop_id} 失败 (退出码 {rc}): {tail_msg}")

        return moved_tmp

    def _run_single_task(self, task_id: str, cancel_ev: threading.Event) -> None:
        staging_downloads = os.path.join(get_staging_dir(self.server_root), 'downloads')
        os.makedirs(staging_downloads, exist_ok=True)
        temp_files_to_clean = []

        try:
            if cancel_ev.is_set():
                raise _TaskCancelledError()

            with self._lock:
                task_snap = copy.deepcopy(self._tasks.get(task_id))
            if not task_snap:
                return

            overwrite = bool(task_snap.get('overwrite', True))
            stype = task_snap['source_type']
            items = task_snap.get('items') or []

            # 1. 解析阶段（若尚未展开工坊/合集或直链条目）
            if not items:
                if stype in ('workshop_id', 'workshop_url'):
                    wid = task_snap['workshop_id']
                    resolved = resolve_workshop_target(wid)
                    if not resolved['valid']:
                        raise RuntimeError(resolved['error'] or f"创意工坊 #{wid} 解析失败")

                    raw_items = resolved['items']
                    items = []
                    for r_it in raw_items:
                        if not r_it['valid']:
                            items.append({
                                'workshop_id': r_it['workshop_id'],
                                'url': '',
                                'file_url': '',
                                'title': r_it['title'],
                                'filename': r_it['filename'],
                                'file_size': 0,
                                'status': 'failed',
                                'error': r_it['error'],
                                'installed_files': [],
                            })
                        else:
                            items.append({
                                'workshop_id': r_it['workshop_id'],
                                'url': STEAM_COMMUNITY_FILE_URL.format(workshop_id=r_it['workshop_id']),
                                'file_url': r_it['file_url'],
                                'title': r_it['title'],
                                'filename': r_it['filename'],
                                'file_size': r_it['file_size'],
                                'status': 'pending',
                                'error': '',
                                'installed_files': [],
                            })

                    is_coll = resolved['kind'] == 'collection'
                    display_title = (
                        f"[合集] {resolved['title']} ({len(items)} 项)"
                        if is_coll else resolved['title']
                    )
                    self._update_task_fields(
                        task_id,
                        persist=True,
                        source_kind='collection' if is_coll else 'workshop_item',
                        title=display_title,
                        items=items,
                        total_items=len(items),
                        total_bytes=sum(int(i.get('file_size') or 0) for i in items),
                    )
                else:
                    url = task_snap['url']
                    probed = probe_direct_url(url)
                    items = [{
                        'workshop_id': '',
                        'url': url,
                        'file_url': url,
                        'title': probed['title'],
                        'filename': probed['filename'],
                        'file_size': probed['file_size'],
                        'status': 'pending',
                        'error': '',
                        'installed_files': [],
                    }]
                    self._update_task_fields(
                        task_id,
                        persist=True,
                        source_kind='direct_url',
                        title=probed['title'],
                        items=items,
                        total_items=1,
                        total_bytes=probed['file_size'],
                    )

            if cancel_ev.is_set():
                raise _TaskCancelledError()

            # 2. 逐项下载与解压安装阶段
            total_items = len(items)
            prior_completed_bytes = sum(
                int(it.get('file_size') or 0) for it in items if it.get('status') == 'completed'
            )
            known_total_bytes = sum(int(it.get('file_size') or 0) for it in items)
            all_installed = []
            for it in items:
                if it.get('status') == 'completed':
                    all_installed.extend(it.get('installed_files') or [])

            completed_bytes_acc = prior_completed_bytes

            for idx, item in enumerate(items):
                if cancel_ev.is_set():
                    raise _TaskCancelledError()
                if item.get('status') == 'completed':
                    continue
                if item.get('status') == 'failed' and item.get('error') and not item.get('file_url') and not item.get('workshop_id'):
                    continue

                item['status'] = 'downloading'
                item['error'] = ''
                self._update_task_fields(
                    task_id,
                    persist=False,
                    status='downloading',
                    current_item=item['title'],
                    items=items,
                )

                wid = str(item.get('workshop_id') or '').strip()
                dl_url = str(item.get('file_url') or '').strip()
                if wid and not dl_url:
                    # 重试或预解析未带 file_url 时实时查询工坊详情
                    det_map = fetch_published_file_details([wid])
                    formatted = _format_single_workshop_detail(wid, det_map.get(wid))
                    if not formatted['valid']:
                        item['status'] = 'failed'
                        item['error'] = formatted['error']
                        self._update_task_fields(task_id, persist=True, items=items)
                        continue
                    dl_url = formatted['file_url']
                    if not item.get('filename'):
                        item['filename'] = formatted['filename']
                    if not item.get('file_size') and formatted['file_size']:
                        known_total_bytes += formatted['file_size']
                        item['file_size'] = formatted['file_size']

                part_path = os.path.join(staging_downloads, f"task_{task_id}_{idx:03d}.part")
                temp_files_to_clean.append(part_path)

                try:
                    resolved_hdr_name = ''
                    if dl_url:
                        item_known_sz = int(item.get('file_size') or 0)

                        def _progress_cb(cur_dl: int, cur_tot: int, spd: float) -> None:
                            agg_dl = completed_bytes_acc + cur_dl
                            agg_tot = max(known_total_bytes, completed_bytes_acc + cur_tot)
                            if agg_tot > 0:
                                pct = min(99.0, round((agg_dl / agg_tot) * 100.0, 1))
                            else:
                                done_cnt = sum(1 for x in items if x.get('status') == 'completed')
                                pct = min(99.0, round(((done_cnt + 0.5) / max(1, total_items)) * 100.0, 1))
                            self._update_task_fields(
                                task_id,
                                persist=False,
                                status='downloading',
                                downloaded_bytes=agg_dl,
                                total_bytes=agg_tot,
                                speed_bps=round(spd, 1),
                                progress=pct,
                            )

                        resolved_hdr_name, written_bytes = self._http_download_with_resume(
                            url=dl_url,
                            dest_part_path=part_path,
                            cancel_ev=cancel_ev,
                            known_size=item_known_sz,
                            on_progress=_progress_cb,
                        )
                        item['file_size'] = written_bytes
                    elif wid:
                        steamcmd_pkg = self._download_workshop_via_steamcmd(wid, staging_downloads, cancel_ev)
                        shutil.move(steamcmd_pkg, part_path)
                        written_bytes = os.path.getsize(part_path)
                        item['file_size'] = written_bytes
                    else:
                        raise RuntimeError('缺少可用的下载地址')

                    if cancel_ev.is_set():
                        raise _TaskCancelledError()

                    # 解压并安装到 left4dead2/addons
                    item['status'] = 'extracting'
                    self._update_task_fields(
                        task_id,
                        persist=False,
                        status='extracting',
                        speed_bps=0.0,
                        items=items,
                    )

                    if wid:
                        target_pkg_name = item.get('filename') or build_workshop_vpk_filename(wid, title=item['title'])
                        # 若工坊实际返回了 .zip 等压缩包，由魔数修正扩展名以便自动解压
                        magic_ext, _ = detect_package_magic(part_path)
                        if magic_ext in ('.zip', '.rar', '.7z'):
                            stem = os.path.splitext(target_pkg_name)[0]
                            target_pkg_name = f"{stem}{magic_ext}"
                    else:
                        target_pkg_name = resolved_hdr_name or item.get('filename') or 'direct_map'

                    source_meta = {
                        'source_type': 'workshop' if wid else 'direct_url',
                        'workshop_id': wid,
                        'workshop_title': item['title'] if wid else '',
                        'source_url': item.get('url') or dl_url,
                    }
                    installed = install_map_package(
                        server_root=self.server_root,
                        package_path=part_path,
                        original_filename=target_pkg_name,
                        overwrite=overwrite,
                        meta_store=self.meta_store,
                        source_meta=source_meta,
                    )

                    item['status'] = 'completed'
                    item['installed_files'] = installed
                    all_installed.extend(installed)
                    completed_bytes_acc += int(item.get('file_size') or 0)
                    known_total_bytes = max(known_total_bytes, completed_bytes_acc)

                    done_cnt = sum(1 for x in items if x.get('status') == 'completed')
                    if total_items == 1 and not wid and installed:
                        new_title = installed[0]['filename']
                    else:
                        new_title = None

                    extra_upd = {'title': new_title} if new_title else {}
                    self._update_task_fields(
                        task_id,
                        persist=True,
                        completed_items=done_cnt,
                        downloaded_bytes=completed_bytes_acc,
                        total_bytes=known_total_bytes,
                        progress=round((done_cnt / max(1, total_items)) * 100.0, 1),
                        installed_files=all_installed,
                        items=items,
                        **extra_upd,
                    )
                except _TaskCancelledError:
                    raise
                except Exception as item_exc:
                    item['status'] = 'failed'
                    item['error'] = str(item_exc)
                    self._update_task_fields(task_id, persist=True, items=items)
                finally:
                    if os.path.exists(part_path):
                        try:
                            os.remove(part_path)
                        except OSError:
                            pass

            # 3. 汇总任务最终状态
            done_cnt = sum(1 for x in items if x.get('status') == 'completed')
            failed_items = [x for x in items if x.get('status') != 'completed']
            if failed_items:
                if total_items == 1:
                    err_summary = failed_items[0].get('error') or '下载或解析失败'
                else:
                    first_err = failed_items[0].get('error') or '下载失败'
                    err_summary = f"已完成 {done_cnt}/{total_items} 项，{len(failed_items)} 项失败（{first_err}）"
                self._update_task_fields(
                    task_id,
                    persist=True,
                    status='failed',
                    speed_bps=0.0,
                    current_item='',
                    completed_items=done_cnt,
                    installed_files=all_installed,
                    error=err_summary,
                    finished_at=_now_str(),
                )
            else:
                self._update_task_fields(
                    task_id,
                    persist=True,
                    status='completed',
                    progress=100.0,
                    speed_bps=0.0,
                    current_item='',
                    completed_items=done_cnt,
                    installed_files=all_installed,
                    error='',
                    finished_at=_now_str(),
                )

        except _TaskCancelledError:
            self._update_task_fields(
                task_id,
                persist=True,
                status='cancelled',
                speed_bps=0.0,
                current_item='',
                error='任务已取消',
                finished_at=_now_str(),
            )
        except Exception as exc:
            self._update_task_fields(
                task_id,
                persist=True,
                status='failed',
                speed_bps=0.0,
                current_item='',
                error=str(exc),
                finished_at=_now_str(),
            )
        finally:
            for tf in temp_files_to_clean:
                if os.path.exists(tf):
                    try:
                        os.remove(tf)
                    except OSError:
                        pass
