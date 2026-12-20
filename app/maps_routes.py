import os
from functools import wraps
from flask import Blueprint, jsonify, redirect, render_template, request, session

from map_manager import (
    ALLOWED_PACKAGE_EXTS,
    ChunkedUploadManager,
    DEFAULT_CHUNK_SIZE,
    MapActivityStore,
    MapDownloadTaskManager,
    MapMetadataStore,
    delete_local_maps,
    list_local_maps,
    preview_parse_inputs,
    rename_local_map,
)

try:
    from logger import logger
except ImportError:
    class _FallbackLogger:
        def log_api_call(self, *args, **kwargs):
            pass

        def log_script_execution(self, *args, **kwargs):
            pass

    logger = _FallbackLogger()

try:
    from settings_routes import build_deploy_env, get_deploy_settings
except ImportError:
    build_deploy_env = None
    get_deploy_settings = None

maps_bp = Blueprint('maps', __name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SERVER_ROOT = os.getenv('SERVER_ROOT', '/home/steam/l4d2server')
STEAMCMD_DIR = os.getenv('STEAMCMD_DIR', '/home/steam/steamcmd')
LOGS_DIR = os.path.join(BASE_DIR, 'logs')


def _resolve_steam_account() -> tuple:
    if callable(get_deploy_settings):
        try:
            cfg = get_deploy_settings()
            acct = (cfg or {}).get('steam_account') or {}
            u = str(acct.get('username') or '').strip()
            p = str(acct.get('password') or '')
            if u and p:
                return u, p
        except Exception:
            pass
    env_u = (os.getenv('STEAM_USER') or '').strip()
    env_p = (os.getenv('STEAM_PASSWORD') or '').strip()
    if env_u and env_p:
        return env_u, env_p
    return '', ''


def _resolve_steamcmd_env() -> dict:
    env = {}
    if callable(build_deploy_env):
        try:
            env.update(build_deploy_env() or {})
        except Exception:
            pass
    u, p = _resolve_steam_account()
    if u and p:
        env['STEAM_USER'] = u
        env['STEAM_PASSWORD'] = p
    return env


meta_store = MapMetadataStore(logs_dir=LOGS_DIR)
activity_store = MapActivityStore(logs_dir=LOGS_DIR)
upload_manager = ChunkedUploadManager(server_root=SERVER_ROOT, meta_store=meta_store)
task_manager = MapDownloadTaskManager(
    server_root=SERVER_ROOT,
    logs_dir=LOGS_DIR,
    meta_store=meta_store,
    steamcmd_dir=STEAMCMD_DIR,
    steam_account_provider=_resolve_steam_account,
    deploy_env_provider=_resolve_steamcmd_env,
)


def _sync_manager_paths() -> None:
    if meta_store.logs_dir != LOGS_DIR:
        meta_store.configure(logs_dir=LOGS_DIR)
    if activity_store.logs_dir != LOGS_DIR:
        activity_store.configure(logs_dir=LOGS_DIR)
    if upload_manager.server_root != SERVER_ROOT:
        upload_manager.configure(server_root=SERVER_ROOT)
    if (
        task_manager.server_root != SERVER_ROOT
        or task_manager.logs_dir != LOGS_DIR
        or task_manager.steamcmd_dir != STEAMCMD_DIR
    ):
        task_manager.configure(
            server_root=SERVER_ROOT,
            logs_dir=LOGS_DIR,
            steamcmd_dir=STEAMCMD_DIR,
        )


def _maps_login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if os.getenv('CONSOLE_AUTH_DISABLED', '0') == '1':
            return f(*args, **kwargs)
        if 'logged_in' not in session:
            if request.path.startswith('/api/'):
                return jsonify({'success': False, 'error': '未登录或登录已过期'}), 401
            return redirect('/login')
        return f(*args, **kwargs)
    return wrapper


# ==================== 页面路由 ====================

@maps_bp.route('/maps')
@_maps_login_required
def maps_page():
    return render_template('maps.html')


# ==================== 本地地图管理 API ====================

@maps_bp.route('/api/maps', methods=['GET'])
@_maps_login_required
def api_list_local_maps():
    _sync_manager_paths()
    q = (request.args.get('q') or '').strip()
    refresh = request.args.get('refresh') in ('1', 'true', 'yes')
    data = list_local_maps(
        server_root=SERVER_ROOT,
        app_base_dir=BASE_DIR,
        meta_store=meta_store,
        search_query=q,
        force_refresh=refresh,
    )
    task_snapshot = task_manager.list_tasks()
    if refresh:
        activity_store.record(
            kind='reload',
            status='info',
            extra={'count': int((data.get('summary') or {}).get('total_count') or 0)},
        )
    data['task_counts'] = task_snapshot['counts']
    data['activities'] = activity_store.sync_and_list(tasks=task_snapshot['tasks'], limit=40)
    data['upload_config'] = {
        'chunk_size': DEFAULT_CHUNK_SIZE,
        'allowed_extensions': sorted(ALLOWED_PACKAGE_EXTS),
    }
    return jsonify(data)


@maps_bp.route('/api/maps/rename', methods=['POST'])
@_maps_login_required
def api_rename_local_map():
    _sync_manager_paths()
    payload = request.get_json(silent=True) or {}
    rel_path = payload.get('path')
    new_name = payload.get('new_name')
    script_args = ['rename_map', str(rel_path or ''), str(new_name or '')]

    try:
        res = rename_local_map(
            server_root=SERVER_ROOT,
            rel_path=rel_path,
            new_name_raw=new_name,
            meta_store=meta_store,
        )
        activity_store.update_renamed_path(res['old_path'], res['new_path'])
        activity_store.record(
            kind='rename',
            status='success',
            target_path=res['new_path'],
            target_name=res['new_name'],
            extra={
                'old_name': os.path.basename(res['old_path']),
                'new_name': res['new_name'],
            },
        )
        logger.log_script_execution(script_args, True, f"old={res['old_path']} -> new={res['new_path']}")
        logger.log_api_call('/api/maps/rename', 'POST', {'path': rel_path, 'new_name': new_name}, 'success')
        return jsonify({
            'success': True,
            **res,
            'message': f"地图已重命名为 '{res['new_name']}'",
        })
    except FileNotFoundError as exc:
        logger.log_script_execution(script_args, False, error_message=str(exc))
        logger.log_api_call('/api/maps/rename', 'POST', {'path': rel_path, 'new_name': new_name}, 'failed', str(exc))
        return jsonify({'success': False, 'error': str(exc)}), 404
    except (ValueError, FileExistsError) as exc:
        logger.log_script_execution(script_args, False, error_message=str(exc))
        logger.log_api_call('/api/maps/rename', 'POST', {'path': rel_path, 'new_name': new_name}, 'failed', str(exc))
        return jsonify({'success': False, 'error': str(exc)}), 400
    except Exception as exc:
        logger.log_script_execution(script_args, False, error_message=str(exc))
        logger.log_api_call('/api/maps/rename', 'POST', {'path': rel_path, 'new_name': new_name}, 'failed', str(exc))
        return jsonify({'success': False, 'error': f"重命名失败: {exc}"}), 500


@maps_bp.route('/api/maps/delete', methods=['POST'])
@_maps_login_required
def api_delete_local_maps():
    _sync_manager_paths()
    payload = request.get_json(silent=True) or {}
    paths = payload.get('paths')
    if paths is None and payload.get('path'):
        paths = [payload.get('path')]
    script_args = ['delete_maps', *(str(p) for p in (paths if isinstance(paths, list) else []))]

    try:
        res = delete_local_maps(
            server_root=SERVER_ROOT,
            rel_paths=paths,
            meta_store=meta_store,
        )
        if not res['deleted'] and res['failed']:
            first_err = res['failed'][0].get('error', '删除失败')
            logger.log_script_execution(script_args, False, error_message=first_err)
            logger.log_api_call('/api/maps/delete', 'POST', {'paths': paths}, 'failed', first_err)
            return jsonify({'success': False, 'error': first_err, **res}), 400

        deleted_list = res.get('deleted') or []
        activity_store.record(
            kind='delete',
            status='danger',
            target_name=os.path.basename(deleted_list[0]) if len(deleted_list) == 1 else '',
            extra={
                'count': len(deleted_list),
                'freed_human': res.get('freed_human', ''),
                'names': [os.path.basename(x) for x in deleted_list[:3]],
            },
        )
        logger.log_script_execution(
            script_args,
            True,
            f"deleted={len(res['deleted'])}, failed={len(res['failed'])}, freed={res['freed_human']}",
        )
        logger.log_api_call(
            '/api/maps/delete',
            'POST',
            {'deleted_count': len(res['deleted']), 'failed_count': len(res['failed'])},
            'success',
        )
        return jsonify({
            'success': True,
            'message': f"成功删除 {len(res['deleted'])} 个地图包（释放 {res['freed_human']}）",
            **res,
        })
    except ValueError as exc:
        logger.log_script_execution(script_args, False, error_message=str(exc))
        logger.log_api_call('/api/maps/delete', 'POST', {'paths': paths}, 'failed', str(exc))
        return jsonify({'success': False, 'error': str(exc)}), 400
    except Exception as exc:
        logger.log_script_execution(script_args, False, error_message=str(exc))
        logger.log_api_call('/api/maps/delete', 'POST', {'paths': paths}, 'failed', str(exc))
        return jsonify({'success': False, 'error': f"删除地图失败: {exc}"}), 500


# ==================== 多格式 5 MiB 分片并发续传 API ====================

@maps_bp.route('/api/maps/upload/init', methods=['POST'])
@_maps_login_required
def api_upload_init():
    _sync_manager_paths()
    payload = request.get_json(silent=True) or {}
    filename = payload.get('filename')
    file_size = payload.get('file_size')
    fingerprint = payload.get('fingerprint', '')
    chunk_size = payload.get('chunk_size', DEFAULT_CHUNK_SIZE)
    overwrite = payload.get('overwrite', True)

    try:
        session_info = upload_manager.init_upload(
            filename=filename,
            file_size=file_size,
            fingerprint=fingerprint,
            chunk_size=chunk_size,
            overwrite=bool(overwrite),
        )
        logger.log_api_call(
            '/api/maps/upload/init',
            'POST',
            {
                'filename': session_info['filename'],
                'file_size': session_info['file_size'],
                'resumed': session_info['resumed'],
            },
            'success',
        )
        return jsonify({'success': True, **session_info})
    except ValueError as exc:
        return jsonify({'success': False, 'error': str(exc)}), 400
    except Exception as exc:
        logger.log_api_call('/api/maps/upload/init', 'POST', {'filename': filename}, 'failed', str(exc))
        return jsonify({'success': False, 'error': f"初始化分片上传失败: {exc}"}), 500


@maps_bp.route('/api/maps/upload/status/<upload_id>', methods=['GET'])
@_maps_login_required
def api_upload_status(upload_id: str):
    _sync_manager_paths()
    try:
        info = upload_manager.get_status(upload_id)
        return jsonify({'success': True, **info})
    except ValueError as exc:
        return jsonify({'success': False, 'error': str(exc)}), 400
    except FileNotFoundError as exc:
        return jsonify({'success': False, 'error': str(exc)}), 404


@maps_bp.route('/api/maps/upload/chunk', methods=['POST'])
@_maps_login_required
def api_upload_chunk():
    _sync_manager_paths()
    content_type = (request.headers.get('Content-Type') or '').lower()

    if content_type.startswith('multipart/form-data'):
        upload_id = request.form.get('upload_id') or request.args.get('upload_id') or ''
        raw_idx = (
            request.form.get('chunk_index')
            or request.form.get('index')
            or request.args.get('chunk_index')
            or request.args.get('index')
        )
        sha256 = request.form.get('sha256') or request.args.get('sha256') or ''
        file_obj = request.files.get('chunk') or request.files.get('file')
        if file_obj is None:
            return jsonify({'success': False, 'error': '缺少分片数据 (chunk)'}), 400
        data_source = getattr(file_obj, 'stream', file_obj)
    else:
        upload_id = (
            request.args.get('upload_id')
            or request.headers.get('X-Upload-Id')
            or ''
        )
        raw_idx = (
            request.args.get('chunk_index')
            or request.args.get('index')
            or request.headers.get('X-Chunk-Index')
        )
        sha256 = (
            request.args.get('sha256')
            or request.headers.get('X-Chunk-Sha256')
            or ''
        )
        stream = getattr(request, 'stream', None)
        data_source = stream if stream is not None else request.data

    if not upload_id:
        return jsonify({'success': False, 'error': '缺少 upload_id 参数'}), 400
    try:
        chunk_index = int(raw_idx)
    except (TypeError, ValueError):
        return jsonify({'success': False, 'error': '无效的分片索引 (chunk_index)'}), 400

    try:
        res = upload_manager.save_chunk(
            upload_id=upload_id.strip(),
            chunk_index=chunk_index,
            stream_or_bytes=data_source,
            expected_sha256=sha256,
        )
        return jsonify({'success': True, **res})
    except FileNotFoundError as exc:
        return jsonify({'success': False, 'error': str(exc)}), 404
    except ValueError as exc:
        return jsonify({'success': False, 'error': str(exc)}), 400
    except Exception as exc:
        return jsonify({'success': False, 'error': f"保存分片失败: {exc}"}), 500


@maps_bp.route('/api/maps/upload/complete', methods=['POST'])
@_maps_login_required
def api_upload_complete():
    _sync_manager_paths()
    payload = request.get_json(silent=True) or {}
    upload_id = str(payload.get('upload_id') or '').strip()
    overwrite = payload.get('overwrite')
    if not upload_id:
        return jsonify({'success': False, 'error': '缺少 upload_id 参数'}), 400

    try:
        res = upload_manager.complete_upload(
            upload_id=upload_id,
            overwrite=bool(overwrite) if overwrite is not None else None,
        )
        if not res.get('complete'):
            return jsonify({
                'success': False,
                'error': f"尚有 {len(res['missing_chunks'])} 个分片未完成上传",
                **res,
            }), 400

        installed = res.get('installed_files') or []
        first_file = installed[0] if installed else {}
        activity_store.record(
            kind='upload',
            status='success',
            target_path=first_file.get('rel_path', ''),
            target_name=first_file.get('filename') if len(installed) == 1 else (res.get('filename') or first_file.get('filename', '')),
            extra={'count': len(installed)},
        )
        logger.log_api_call(
            '/api/maps/upload/complete',
            'POST',
            {
                'filename': res.get('filename'),
                'installed_files': [f['filename'] for f in installed],
            },
            'success',
        )
        return jsonify({
            'success': True,
            **res,
            'message': f"成功上传并安装 {len(installed)} 个地图文件",
        })
    except FileNotFoundError as exc:
        return jsonify({'success': False, 'error': str(exc)}), 404
    except (ValueError, RuntimeError) as exc:
        logger.log_api_call('/api/maps/upload/complete', 'POST', {'upload_id': upload_id}, 'failed', str(exc))
        return jsonify({'success': False, 'error': str(exc)}), 400
    except Exception as exc:
        logger.log_api_call('/api/maps/upload/complete', 'POST', {'upload_id': upload_id}, 'failed', str(exc))
        return jsonify({'success': False, 'error': f"合并或解压地图包失败: {exc}"}), 500


@maps_bp.route('/api/maps/upload/<upload_id>', methods=['DELETE'])
@_maps_login_required
def api_upload_abort(upload_id: str):
    _sync_manager_paths()
    try:
        removed = upload_manager.abort_upload(upload_id)
        return jsonify({'success': True, 'removed': removed})
    except ValueError as exc:
        return jsonify({'success': False, 'error': str(exc)}), 400


# ==================== 地图下载与解析任务队列 API ====================

@maps_bp.route('/api/maps/parse', methods=['POST'])
@_maps_login_required
def api_parse_map_sources():
    _sync_manager_paths()
    payload = request.get_json(silent=True) or {}
    raw_input = payload.get('inputs') if 'inputs' in payload else payload.get('input', '')

    if not raw_input or (isinstance(raw_input, str) and not raw_input.strip()):
        return jsonify({'success': False, 'error': '请输入需要解析的链接或工坊 ID'}), 400

    try:
        parsed = preview_parse_inputs(raw_input)
        return jsonify({'success': True, **parsed})
    except Exception as exc:
        return jsonify({'success': False, 'error': f"解析失败: {exc}"}), 500


@maps_bp.route('/api/maps/tasks', methods=['GET'])
@_maps_login_required
def api_list_download_tasks():
    _sync_manager_paths()
    snapshot = task_manager.list_tasks()
    return jsonify({'success': True, **snapshot})


@maps_bp.route('/api/maps/tasks/<task_id>', methods=['GET'])
@_maps_login_required
def api_get_download_task(task_id: str):
    _sync_manager_paths()
    task = task_manager.get_task(task_id)
    if not task:
        return jsonify({'success': False, 'error': '任务不存在'}), 404
    return jsonify({'success': True, 'task': task})


@maps_bp.route('/api/maps/tasks', methods=['POST'])
@_maps_login_required
def api_create_download_tasks():
    _sync_manager_paths()
    payload = request.get_json(silent=True) or {}
    raw_input = payload.get('inputs') if 'inputs' in payload else payload.get('input')
    pre_items = payload.get('items')
    overwrite = bool(payload.get('overwrite', True))

    try:
        res = task_manager.enqueue_inputs(
            raw_input=raw_input,
            pre_parsed_items=pre_items if isinstance(pre_items, list) else None,
            overwrite=overwrite,
        )
        created = res['tasks']
        errors = res['errors']
        if not created and errors:
            return jsonify({
                'success': False,
                'error': errors[0]['error'],
                'errors': errors,
            }), 400

        logger.log_api_call(
            '/api/maps/tasks',
            'POST',
            {'created_count': len(created), 'error_count': len(errors)},
            'success',
        )
        return jsonify({
            'success': True,
            'tasks': created,
            'errors': errors,
            'message': f"已将 {len(created)} 个下载任务加入后台队列",
        }), 201
    except ValueError as exc:
        return jsonify({'success': False, 'error': str(exc)}), 400
    except Exception as exc:
        logger.log_api_call('/api/maps/tasks', 'POST', {}, 'failed', str(exc))
        return jsonify({'success': False, 'error': f"创建下载任务失败: {exc}"}), 500


@maps_bp.route('/api/maps/tasks/<task_id>/cancel', methods=['POST'])
@_maps_login_required
def api_cancel_download_task(task_id: str):
    _sync_manager_paths()
    try:
        task = task_manager.cancel_task(task_id)
        logger.log_api_call(f'/api/maps/tasks/{task_id}/cancel', 'POST', {}, 'success')
        return jsonify({'success': True, 'task': task, 'message': '已发送取消指令'})
    except FileNotFoundError as exc:
        return jsonify({'success': False, 'error': str(exc)}), 404
    except ValueError as exc:
        return jsonify({'success': False, 'error': str(exc)}), 400


@maps_bp.route('/api/maps/tasks/<task_id>/retry', methods=['POST'])
@_maps_login_required
def api_retry_download_task(task_id: str):
    _sync_manager_paths()
    try:
        task = task_manager.retry_task(task_id)
        logger.log_api_call(f'/api/maps/tasks/{task_id}/retry', 'POST', {}, 'success')
        return jsonify({'success': True, 'task': task, 'message': '任务已重新加入下载队列'})
    except FileNotFoundError as exc:
        return jsonify({'success': False, 'error': str(exc)}), 404
    except ValueError as exc:
        return jsonify({'success': False, 'error': str(exc)}), 400


@maps_bp.route('/api/maps/tasks/<task_id>', methods=['DELETE'])
@_maps_login_required
def api_delete_download_task(task_id: str):
    _sync_manager_paths()
    try:
        existed = task_manager.delete_task(task_id)
        if not existed:
            return jsonify({'success': False, 'error': '任务不存在'}), 404
        return jsonify({'success': True, 'message': '任务记录已移除'})
    except ValueError as exc:
        return jsonify({'success': False, 'error': str(exc)}), 400


@maps_bp.route('/api/maps/tasks/clear', methods=['POST'])
@_maps_login_required
def api_clear_download_tasks():
    _sync_manager_paths()
    payload = request.get_json(silent=True) or {}
    scope = str(payload.get('scope') or 'finished').strip().lower()
    if scope not in ('completed', 'finished'):
        scope = 'finished'
    removed_count = task_manager.clear_finished_tasks(scope=scope)
    return jsonify({
        'success': True,
        'removed_count': removed_count,
        'message': f"已清理 {removed_count} 条已结束任务记录",
    })
