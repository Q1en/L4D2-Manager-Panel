import copy
import json
import os
import re
import threading
import uuid
from functools import wraps
from urllib.parse import urlparse
from flask import Blueprint, jsonify, redirect, render_template, request, session

try:
    from logger import logger
except ImportError:
    class _FallbackLogger:
        def log_api_call(self, *args, **kwargs):
            pass

    logger = _FallbackLogger()

settings_bp = Blueprint('settings', __name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOGS_DIR = os.path.join(BASE_DIR, 'logs')
SETTINGS_FILE_PATH = os.path.join(LOGS_DIR, 'panel_settings.json')

_SETTINGS_LOCK = threading.Lock()
_SOURCE_ID_RE = re.compile(r'^[A-Za-z0-9_-]{1,32}$')
_FORBIDDEN_URL_CHARS_RE = re.compile(r'[\s\x00-\x1f\x7f]')
_FORBIDDEN_CONTROL_CHARS_RE = re.compile(r'[\x00-\x1f\x7f]')

VALID_DEPLOY_MODES = ('hybrid_4step', 'default')
DEFAULT_DEPLOY_MODE = 'hybrid_4step'
MAX_STEAMCMD_SOURCES = 10
MAX_URL_LENGTH = 512
MAX_NAME_LENGTH = 60
MAX_STEAM_USER_LENGTH = 64
MAX_STEAM_PASSWORD_LENGTH = 128

DEFAULT_STEAMCMD_SOURCES = [
    {
        'id': 'cn',
        'name': 'SteamChina 国内 CDN',
        'url': 'https://cdn.steamchina.eccdnx.com/client/installer/steamcmd_linux.tar.gz',
        'enabled': True,
        'builtin': True,
    },
    {
        'id': 'official',
        'name': '官方源',
        'url': 'https://steamcdn-a.akamaihd.net/client/installer/steamcmd_linux.tar.gz',
        'enabled': True,
        'builtin': True,
    },
    {
        'id': 'proxy',
        'name': 'GitHub 代理',
        'url': 'https://gh-proxy.com/github.com/apples1949/SteamCmdLinuxFile/releases/download/steamcmd-latest/steamcmd_linux.tar.gz',
        'enabled': True,
        'builtin': True,
    },
]
_BUILTIN_SOURCE_MAP = {item['id']: item for item in DEFAULT_STEAMCMD_SOURCES}


def _default_deploy_settings() -> dict:
    return {
        'deploy_mode': DEFAULT_DEPLOY_MODE,
        'steamcmd_sources': copy.deepcopy(DEFAULT_STEAMCMD_SOURCES),
        'steam_account': {
            'username': '',
            'password': '',
        },
    }


def _public_default_deploy_settings() -> dict:
    return {
        'deploy_mode': DEFAULT_DEPLOY_MODE,
        'steamcmd_sources': copy.deepcopy(DEFAULT_STEAMCMD_SOURCES),
    }


def _normalize_steam_account(raw_account, existing_account=None, strict: bool = False) -> tuple:
    empty = {'username': '', 'password': ''}
    if not isinstance(raw_account, dict):
        if strict:
            return None, 'Steam 账户配置格式无效'
        return empty, None

    if raw_account.get('clear'):
        return empty, None

    username = str(raw_account.get('username') or '').strip()
    raw_password = raw_account.get('password')
    password = '' if raw_password is None else str(raw_password)

    if not username and not password:
        return empty, None

    if not username:
        if strict:
            return None, '请输入 Steam 用户名'
        return empty, None

    if len(username) > MAX_STEAM_USER_LENGTH:
        if strict:
            return None, f'Steam 用户名长度不能超过 {MAX_STEAM_USER_LENGTH} 个字符'
        return empty, None

    if _FORBIDDEN_URL_CHARS_RE.search(username):
        if strict:
            return None, 'Steam 用户名不能包含空白或控制字符'
        return empty, None

    if not password:
        prev_user = str((existing_account or {}).get('username') or '').strip()
        prev_pass = str((existing_account or {}).get('password') or '')
        if strict and prev_pass and prev_user == username:
            password = prev_pass
        elif strict:
            return None, '请输入 Steam 密码'
        else:
            return empty, None

    if len(password) > MAX_STEAM_PASSWORD_LENGTH:
        if strict:
            return None, f'Steam 密码长度不能超过 {MAX_STEAM_PASSWORD_LENGTH} 个字符'
        return empty, None

    if _FORBIDDEN_CONTROL_CHARS_RE.search(password):
        if strict:
            return None, 'Steam 密码不能包含换行或控制字符'
        return empty, None

    return {'username': username, 'password': password}, None


def _public_steam_account(account: dict) -> dict:
    username = str((account or {}).get('username') or '').strip()
    has_password = bool(str((account or {}).get('password') or ''))
    configured = bool(username and has_password)
    return {
        'username': username if configured else '',
        'has_password': configured,
        'configured': configured,
    }


def _validate_source_url(raw_url) -> tuple:
    if not isinstance(raw_url, str):
        return None, '下载地址必须为字符串'
    url = raw_url.strip()
    if not url:
        return None, '下载地址不能为空'
    if len(url) > MAX_URL_LENGTH:
        return None, f'下载地址长度不能超过 {MAX_URL_LENGTH} 个字符'
    if _FORBIDDEN_URL_CHARS_RE.search(url):
        return None, '下载地址不能包含空白或控制字符'
    parsed = urlparse(url)
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        return None, '下载地址必须以 http:// 或 https:// 开头且包含有效主机名'
    return url, None


def _normalize_sources_list(raw_sources, strict: bool = False) -> tuple:
    if not isinstance(raw_sources, list):
        if strict:
            return None, '下载源列表格式无效'
        return copy.deepcopy(DEFAULT_STEAMCMD_SOURCES), None

    if strict and len(raw_sources) == 0:
        return None, '至少需要保留一个下载源'
    if len(raw_sources) > MAX_STEAMCMD_SOURCES:
        if strict:
            return None, f'最多支持配置 {MAX_STEAMCMD_SOURCES} 个下载源'
        raw_sources = raw_sources[:MAX_STEAMCMD_SOURCES]

    normalized = []
    seen_ids = set()

    for idx, entry in enumerate(raw_sources):
        if not isinstance(entry, dict):
            if strict:
                return None, f'第 {idx + 1} 个下载源格式无效'
            continue

        raw_id = str(entry.get('id') or '').strip()
        if not raw_id or not _SOURCE_ID_RE.match(raw_id) or raw_id in seen_ids:
            raw_id = f'custom_{uuid.uuid4().hex[:8]}'
            while raw_id in seen_ids:
                raw_id = f'custom_{uuid.uuid4().hex[:8]}'
        seen_ids.add(raw_id)

        is_builtin = raw_id in _BUILTIN_SOURCE_MAP
        raw_name = str(entry.get('name') or '').strip()
        if not raw_name:
            if is_builtin:
                raw_name = _BUILTIN_SOURCE_MAP[raw_id]['name']
            elif strict:
                return None, f'第 {idx + 1} 个下载源名称不能为空'
            else:
                raw_name = f'自定义源 {idx + 1}'
        if len(raw_name) > MAX_NAME_LENGTH:
            if strict:
                return None, f'第 {idx + 1} 个下载源名称不能超过 {MAX_NAME_LENGTH} 个字符'
            raw_name = raw_name[:MAX_NAME_LENGTH]

        url, url_err = _validate_source_url(entry.get('url'))
        if url_err:
            if strict:
                return None, f'下载源「{raw_name}」无效：{url_err}'
            if is_builtin:
                url = _BUILTIN_SOURCE_MAP[raw_id]['url']
            else:
                continue

        enabled = bool(entry.get('enabled', True))
        normalized.append({
            'id': raw_id,
            'name': raw_name,
            'url': url,
            'enabled': enabled,
            'builtin': is_builtin,
        })

    if not normalized:
        if strict:
            return None, '至少需要保留一个有效的下载源'
        return copy.deepcopy(DEFAULT_STEAMCMD_SOURCES), None

    if not any(item['enabled'] for item in normalized):
        if strict:
            return None, '至少需要启用一个 SteamCMD 下载源'
        normalized[0]['enabled'] = True

    return normalized, None


def _load_settings_unlocked() -> dict:
    defaults = _default_deploy_settings()
    if not os.path.exists(SETTINGS_FILE_PATH):
        return defaults
    try:
        with open(SETTINGS_FILE_PATH, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return defaults

    if not isinstance(data, dict):
        return defaults

    deploy_mode = data.get('deploy_mode', DEFAULT_DEPLOY_MODE)
    if deploy_mode not in VALID_DEPLOY_MODES:
        deploy_mode = DEFAULT_DEPLOY_MODE

    sources, _ = _normalize_sources_list(data.get('steamcmd_sources'), strict=False)
    steam_account, _ = _normalize_steam_account(data.get('steam_account'), strict=False)
    return {
        'deploy_mode': deploy_mode,
        'steamcmd_sources': sources,
        'steam_account': steam_account,
    }


def _save_settings_unlocked(settings: dict) -> None:
    os.makedirs(LOGS_DIR, exist_ok=True)
    tmp_path = f'{SETTINGS_FILE_PATH}.tmp.{os.getpid()}.{threading.get_ident()}'
    try:
        with open(tmp_path, 'w', encoding='utf-8') as f:
            json.dump(settings, f, ensure_ascii=False, indent=2)
        try:
            os.chmod(tmp_path, 0o600)
        except OSError:
            pass
        os.replace(tmp_path, SETTINGS_FILE_PATH)
    except OSError:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
        raise


def get_deploy_settings() -> dict:
    with _SETTINGS_LOCK:
        return copy.deepcopy(_load_settings_unlocked())


def build_deploy_env() -> dict:
    settings = get_deploy_settings()
    enabled_urls = [
        item['url']
        for item in settings['steamcmd_sources']
        if item.get('enabled') and item.get('url')
    ]
    if not enabled_urls:
        enabled_urls = [item['url'] for item in DEFAULT_STEAMCMD_SOURCES]
    env = {
        'DEPLOY_MODE': settings['deploy_mode'],
        'STEAMCMD_SOURCES': '\n'.join(enabled_urls),
    }
    panel_account = settings.get('steam_account') or {}
    panel_user = str(panel_account.get('username') or '').strip()
    panel_password = str(panel_account.get('password') or '')
    if panel_user and panel_password:
        env['STEAM_USER'] = panel_user
        env['STEAM_PASSWORD'] = panel_password
    return env


def _get_steam_env_info(settings: dict = None) -> dict:
    env_user = (os.getenv('STEAM_USER') or '').strip()
    env_password = (os.getenv('STEAM_PASSWORD') or '').strip()
    env_configured = bool(env_user and env_password)

    panel_account = (settings or {}).get('steam_account') or {}
    panel_user = str(panel_account.get('username') or '').strip()
    panel_password = str(panel_account.get('password') or '')
    panel_configured = bool(panel_user and panel_password)

    if panel_configured:
        return {
            'steam_account_configured': True,
            'steam_user': panel_user,
            'source': 'panel',
            'env_steam_configured': env_configured,
            'env_steam_user': env_user if env_configured else '',
        }
    if env_configured:
        return {
            'steam_account_configured': True,
            'steam_user': env_user,
            'source': 'env',
            'env_steam_configured': True,
            'env_steam_user': env_user,
        }
    return {
        'steam_account_configured': False,
        'steam_user': '',
        'source': 'none',
        'env_steam_configured': False,
        'env_steam_user': '',
    }


def _build_deploy_response(settings: dict) -> dict:
    return {
        'success': True,
        'deploy_mode': settings['deploy_mode'],
        'steamcmd_sources': settings['steamcmd_sources'],
        'steam_account': _public_steam_account(settings.get('steam_account')),
        'defaults': _public_default_deploy_settings(),
        'env_info': _get_steam_env_info(settings),
    }


def _settings_login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if os.getenv('CONSOLE_AUTH_DISABLED', '0') == '1':
            return f(*args, **kwargs)
        if 'logged_in' not in session:
            return redirect('/login')
        return f(*args, **kwargs)
    return wrapper


def _settings_api_login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if os.getenv('CONSOLE_AUTH_DISABLED', '0') == '1':
            return f(*args, **kwargs)
        if 'logged_in' not in session:
            return jsonify({'success': False, 'error': '未登录或登录已过期'}), 401
        return f(*args, **kwargs)
    return wrapper


@settings_bp.route('/settings')
@_settings_login_required
def settings_page():
    return render_template('settings.html')


@settings_bp.route('/api/settings/deploy', methods=['GET'])
@_settings_api_login_required
def api_get_deploy_settings():
    settings = get_deploy_settings()
    return jsonify(_build_deploy_response(settings))


@settings_bp.route('/api/settings/deploy', methods=['PUT', 'POST'])
@_settings_api_login_required
def api_update_deploy_settings():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'error': '请求体必须为 JSON 对象'}), 400

    with _SETTINGS_LOCK:
        current = _load_settings_unlocked()

        if 'deploy_mode' in payload:
            mode = str(payload.get('deploy_mode') or '').strip()
            if mode not in VALID_DEPLOY_MODES:
                return jsonify({'success': False, 'error': f'不支持的下载方式: {mode}'}), 400
            current['deploy_mode'] = mode

        if 'steamcmd_sources' in payload:
            sources, err = _normalize_sources_list(payload.get('steamcmd_sources'), strict=True)
            if err:
                return jsonify({'success': False, 'error': err}), 400
            current['steamcmd_sources'] = sources

        if 'steam_account' in payload:
            account, err = _normalize_steam_account(
                payload.get('steam_account'),
                existing_account=current.get('steam_account'),
                strict=True,
            )
            if err:
                return jsonify({'success': False, 'error': err}), 400
            current['steam_account'] = account

        try:
            _save_settings_unlocked(current)
        except OSError as exc:
            logger.log_api_call('/api/settings/deploy', request.method, {}, 'failed', str(exc))
            return jsonify({'success': False, 'error': f'保存设置失败: {exc}'}), 500

    logger.log_api_call(
        '/api/settings/deploy',
        request.method,
        {
            'deploy_mode': current['deploy_mode'],
            'enabled_sources': [s['id'] for s in current['steamcmd_sources'] if s.get('enabled')],
            'steam_account_configured': bool(
                current.get('steam_account', {}).get('username')
                and current.get('steam_account', {}).get('password')
            ),
        },
        'success',
    )
    return jsonify(_build_deploy_response(current))


@settings_bp.route('/api/settings/deploy/reset', methods=['POST'])
@_settings_api_login_required
def api_reset_deploy_settings():
    payload = request.get_json(silent=True) or {}
    scope = str(payload.get('scope') or 'all').strip().lower()
    if scope not in ('all', 'sources', 'mode', 'account'):
        scope = 'all'

    defaults = _default_deploy_settings()
    with _SETTINGS_LOCK:
        current = _load_settings_unlocked()
        if scope in ('all', 'mode'):
            current['deploy_mode'] = defaults['deploy_mode']
        if scope in ('all', 'sources'):
            current['steamcmd_sources'] = defaults['steamcmd_sources']
        if scope in ('all', 'account'):
            current['steam_account'] = defaults['steam_account']
        try:
            _save_settings_unlocked(current)
        except OSError as exc:
            logger.log_api_call('/api/settings/deploy/reset', 'POST', {'scope': scope}, 'failed', str(exc))
            return jsonify({'success': False, 'error': f'重置设置失败: {exc}'}), 500

    logger.log_api_call('/api/settings/deploy/reset', 'POST', {'scope': scope}, 'success')
    return jsonify(_build_deploy_response(current))
