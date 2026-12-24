import json
import os
import subprocess
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, jsonify, Response
from logger import logger
from console_routes import (
    console_bp,
    get_instance_launch_config,
    get_legacy_instances_dict,
    record_instance_started,
)
from pty_manager import pty_manager
from settings_routes import settings_bp, build_deploy_env
from maps_routes import maps_bp

app = Flask(__name__)
app.register_blueprint(console_bp)
app.register_blueprint(settings_bp)
app.register_blueprint(maps_bp)

# --- 配置 ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', os.urandom(24))
PANEL_USER = os.getenv('PANEL_USER', 'admin')
PANEL_PASSWORD = os.getenv('PANEL_PASSWORD', 'password')
SCRIPT_PATH = os.path.join(BASE_DIR, 'L4D2_Manager_API.sh')
SERVER_ROOT = os.getenv('SERVER_ROOT', '/home/steam/l4d2server')
PLUGIN_SOURCE_DIR = os.path.join(BASE_DIR, 'Available_Plugins')
INSTALLER_DIR = os.path.join(BASE_DIR, 'SourceMod_Installers')

# --- 辅助函数：运行脚本 ---
def run_script(args, payload_stdin=None, extra_env=None, log_execution=True):
    command = ['bash', SCRIPT_PATH] + args

    try:
        if not os.path.exists(SCRIPT_PATH):
            raise FileNotFoundError(f"脚本文件不存在: {SCRIPT_PATH}")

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
            env=env
        )

        if result.returncode != 0:
            error_message = result.stderr or result.stdout or "未知脚本错误"
            logger.log_script_execution(args, False, error_message=error_message)
            return {"success": False, "message": error_message.strip()}

        if log_execution:
            logger.log_script_execution(args, True, result.stdout)
        return {"success": True, "output": result.stdout.strip()}

    except (subprocess.CalledProcessError, FileNotFoundError, Exception) as e:
        error_message = f"执行脚本时发生内部错误: {str(e)}"
        logger.log_script_execution(args, False, error_message=error_message)
        return {"success": False, "message": error_message}


# --- 认证 ---
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'logged_in' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')

        if username == PANEL_USER and password == PANEL_PASSWORD:
            session['logged_in'] = True
            logger.log_login_attempt(username, True)
            return redirect(url_for('dashboard'))
        else:
            logger.log_login_attempt(username, False)
            return render_template('login.html', error="用户名或密码错误！")
    return render_template('login.html')

@app.route('/logout')
def logout():
    logger.log_logout()
    session.pop('logged_in', None)
    return redirect(url_for('login'))

# --- 页面路由 ---
@app.route('/')
@login_required
def dashboard():
    return render_template('dashboard.html')

@app.route('/plugins')
@login_required
def plugins_page():
    return render_template('plugins.html')

@app.route('/logs')
@login_required
def logs_page():
    return render_template('logs.html')

@app.route('/files')
@login_required
def files_page():
    return render_template('files.html')


# --- API 路由 ---

@app.route('/api/status', methods=['GET'])
@login_required
def api_get_status():
    result = run_script(['get_status'], log_execution=False)
    if not result['success']:
        logger.log_api_call('/api/status', 'GET', {}, 'failed', result['message'])
        return jsonify({"success": False, "error": result['message']}), 500
    try:
        return jsonify(json.loads(result['output']))
    except json.JSONDecodeError:
        logger.log_api_call('/api/status', 'GET', {}, 'failed', '无法解析脚本状态输出')
        return jsonify({"success": False, "error": "无法解析脚本状态输出"}), 500

@app.route('/api/instances', methods=['GET'])
@login_required
def api_get_instances():
    try:
        return jsonify(get_legacy_instances_dict())
    except Exception as e:
        logger.log_api_call('/api/instances', 'GET', {}, 'failed', str(e))
        return jsonify({"success": False, "error": f"获取实例列表失败: {e}"}), 500

@app.route('/api/plugins', methods=['GET'])
@login_required
def api_get_plugins():
    result = run_script(['get_plugins'], log_execution=False)
    if not result['success']:
        logger.log_api_call('/api/plugins', 'GET', {}, 'failed', result['message'])
        return jsonify({"success": False, "error": result['message']}), 500
    try:
        plugins_data = json.loads(result['output'])
        return jsonify(plugins_data)
    except json.JSONDecodeError:
        logger.log_api_call('/api/plugins', 'GET', {}, 'failed', '无法解析插件列表')
        return jsonify({"success": False, "error": "无法解析插件列表"}), 500


@app.route('/api/action', methods=['POST'])
@login_required
def api_action():
    data = request.get_json()
    action = data.get('action')
    payload = data.get('payload')
    api_params = {"action": action, "payload": payload}

    if not action:
        logger.log_api_call('/api/action', 'POST', api_params, "failed", "缺少 'action' 参数")
        return jsonify({"error": "缺少 'action' 参数", "success": False}), 400

    # 对于长时间运行的部署任务，使用流式响应
    if action == 'deploy_server':
        deploy_env = build_deploy_env()
        deploy_log_params = {
            "action": action,
            "deploy_mode": deploy_env.get("DEPLOY_MODE", "hybrid_4step"),
            "sources_count": len([u for u in deploy_env.get("STEAMCMD_SOURCES", "").splitlines() if u.strip()]),
            "steam_account_configured": bool(
                (deploy_env.get("STEAM_USER") or os.getenv("STEAM_USER", "")).strip()
                and (deploy_env.get("STEAM_PASSWORD") or os.getenv("STEAM_PASSWORD", "")).strip()
            ),
        }
        logger.log_api_call('/api/action', 'POST', deploy_log_params, "started", "开始部署服务器")
        def generate_log():
            command = ['bash', SCRIPT_PATH, action]
            env = os.environ.copy()
            env.update(deploy_env)
            process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding='utf-8',
                errors='replace',
                bufsize=1,
                env=env,
            )
            for line in iter(process.stdout.readline, ''):
                yield f"data: {line}\n\n"
            process.stdout.close()
            rc = process.wait()
            status = "completed" if rc == 0 else "failed"
            logger.log_api_call('/api/action', 'POST', deploy_log_params, status, f"部署完成，退出码: {rc}")
        return Response(generate_log(), mimetype='text/event-stream')

    # 实例生命周期与控制台命令统一由原生 PTY 管理器接管，不再通过 Shell 脚本调用 screen
    elif action in {'start_instance', 'stop_instance', 'restart_instance', 'terminate_instance', 'send_command'}:
        if action == 'send_command':
            if isinstance(payload, dict):
                inst_key = str(payload.get('instance') or payload.get('key') or '').strip()
                cmd = str(payload.get('command') or '').strip()
            elif isinstance(payload, (list, tuple)) and len(payload) >= 2:
                inst_key = str(payload[0] or '').strip()
                cmd = str(payload[1] or '').strip()
            else:
                inst_key = str(payload or '').strip()
                cmd = str(data.get('command') or '').strip()

            if not inst_key or not cmd:
                return jsonify({"success": False, "message": "缺少实例标识或控制台指令"}), 400
            result = pty_manager.send_command(inst_key, cmd)
        else:
            inst_key = str(payload or '').strip()
            if not inst_key:
                return jsonify({"success": False, "message": "缺少实例标识"}), 400

            if action == 'start_instance':
                launch_cfg = get_instance_launch_config(inst_key)
                if launch_cfg is None:
                    return jsonify({"success": False, "message": f"实例 '{inst_key}' 不存在"}), 404
                result = pty_manager.start(inst_key, launch_cfg, server_root=SERVER_ROOT)
                if result.get('success'):
                    record_instance_started(inst_key)
            elif action == 'stop_instance':
                result = pty_manager.stop(inst_key)
            elif action == 'restart_instance':
                launch_cfg = get_instance_launch_config(inst_key)
                if launch_cfg is None:
                    return jsonify({"success": False, "message": f"实例 '{inst_key}' 不存在"}), 404
                result = pty_manager.restart(inst_key, launch_cfg, server_root=SERVER_ROOT)
                if result.get('success'):
                    record_instance_started(inst_key)
            else:
                result = pty_manager.terminate(inst_key)

        if result.get('success'):
            logger.log_api_call('/api/action', 'POST', api_params, "success")
            return jsonify({"success": True, "message": result.get('output') or result.get('message', '操作成功')})
        else:
            err_msg = result.get('message', '操作失败')
            logger.log_api_call('/api/action', 'POST', api_params, "failed", err_msg)
            return jsonify({"success": False, "message": err_msg}), 400

    # 对于插件、SourceMod 等快速完成的脚本任务
    else:
        command_args = [action]
        if payload:
            command_args.append(payload)

        result = run_script(command_args)

        if result['success']:
            logger.log_api_call('/api/action', 'POST', api_params, "success")
            return jsonify({"success": True, "message": result.get('output', '操作成功')})
        else:
            logger.log_api_call('/api/action', 'POST', api_params, "failed", result['message'])
            return jsonify({"success": False, "message": result.get('message', '操作失败')}), 400


# --- 文件管理 API ---
@app.route('/api/files/list', methods=['POST'])
@login_required
def api_list_files():
    data = request.get_json()
    path = data.get('path', '')
    logger.log_api_call('/api/files/list', 'POST', {'path': path})
    result = run_script(['list_files', path])
    if not result['success']:
        return jsonify({"success": False, "error": result['message']}), 500
    try:
        return jsonify(json.loads(result['output']))
    except json.JSONDecodeError:
        return jsonify({"success": False, "error": f"无法解析文件列表: {result['output']}"}), 500


@app.route('/api/files/get_content', methods=['POST'])
@login_required
def api_get_file_content():
    data = request.get_json()
    path = data.get('path')
    if not path: return jsonify({"success": False, "error": "缺少路径"}), 400
    logger.log_api_call('/api/files/get_content', 'POST', {'path': path})

    result = run_script(['get_file_content', path])
    if result['success']:
        return Response(result['output'], mimetype='text/plain')
    else:
        return Response(f"读取文件失败: {result['message']}", status=500, mimetype='text/plain')


@app.route('/api/files/save_content', methods=['POST'])
@login_required
def api_save_file_content():
    data = request.get_json()
    path = data.get('path')
    content = data.get('content')
    if not path or content is None: return jsonify({"success": False, "error": "缺少参数"}), 400
    logger.log_api_call('/api/files/save_content', 'POST', {'path': path})
    result = run_script(['save_file_content', path], payload_stdin=content)
    return jsonify(result)

@app.route('/api/files/delete', methods=['POST'])
@login_required
def api_delete_path():
    data = request.get_json()
    path = data.get('path')
    if not path: return jsonify({"success": False, "error": "缺少路径"}), 400
    logger.log_api_call('/api/files/delete', 'POST', {'path': path})
    result = run_script(['delete_path', path])
    return jsonify(result)

@app.route('/api/files/rename', methods=['POST'])
@login_required
def api_rename_path():
    data = request.get_json(silent=True) or {}
    path = data.get('path')
    new_name = data.get('new_name')

    if not path or not isinstance(new_name, str) or not new_name.strip():
        return jsonify({"success": False, "error": "缺少路径或新名称"}), 400

    new_name = new_name.strip()
    if new_name in {'.', '..'} or '/' in new_name or '\\' in new_name:
        return jsonify({"success": False, "error": "新名称无效"}), 400

    api_params = {'path': path, 'new_name': new_name}
    logger.log_api_call('/api/files/rename', 'POST', api_params)
    result = run_script(['rename_path', path, new_name])

    if result['success']:
        return jsonify({"success": True, "message": result.get('output', '重命名成功')})

    logger.log_api_call('/api/files/rename', 'POST', api_params, 'failed', result['message'])
    return jsonify({"success": False, "error": result['message']}), 400


@app.route('/api/files/move', methods=['POST'])
@login_required
def api_move_folder():
    data = request.get_json(silent=True) or {}
    source_path = data.get('source_path')
    destination_path = data.get('destination_path')

    if not source_path or destination_path is None:
        return jsonify({"success": False, "error": "缺少源文件夹或目标文件夹路径"}), 400

    api_params = {
        'source_path': source_path,
        'destination_path': destination_path
    }
    logger.log_api_call('/api/files/move', 'POST', api_params)
    result = run_script(['move_path', source_path, destination_path])

    if result['success']:
        return jsonify({"success": True, "message": result.get('output', '文件夹移动成功')})

    logger.log_api_call('/api/files/move', 'POST', api_params, 'failed', result['message'])
    return jsonify({"success": False, "error": result['message']}), 400

@app.route('/api/files/create_folder', methods=['POST'])
@login_required
def api_create_folder():
    data = request.get_json()
    path = data.get('path')
    if not path: return jsonify({"success": False, "error": "缺少路径"}), 400
    logger.log_api_call('/api/files/create_folder', 'POST', {'path': path})
    result = run_script(['create_folder', path])
    return jsonify(result)

@app.route('/api/files/unzip', methods=['POST'])
@login_required
def api_unzip_file():
    data = request.get_json()
    path = data.get('path')
    if not path: return jsonify({"success": False, "error": "缺少路径"}), 400
    logger.log_api_call('/api/files/unzip', 'POST', {'path': path})
    result = run_script(['unzip_file', path])
    return jsonify(result)

@app.route('/api/files/upload', methods=['POST'])
@login_required
def api_upload_file():
    if 'file' not in request.files:
        return jsonify({"success": False, "error": "没有文件部分"}), 400

    files = request.files.getlist('file')
    current_path = request.form.get('path', '')

    if current_path.startswith('plugin_dir'):
        base_dir = PLUGIN_SOURCE_DIR
        current_path = current_path.replace('plugin_dir', '', 1).lstrip('/')
    elif current_path.startswith('installer_dir'):
        base_dir = INSTALLER_DIR
        current_path = current_path.replace('installer_dir', '', 1).lstrip('/')
    else:
        base_dir = SERVER_ROOT

    # 安全检查，防止目录遍历
    if '..' in current_path or current_path.startswith('/'):
        return jsonify({"success": False, "error": "无效的上传目标路径"}), 400

    uploaded_files_count = 0
    for file in files:
        if '..' in file.filename:
            continue

        parts = file.filename.split('/')
        if any(not part for part in parts):
            continue

        safe_relative_path = os.path.join(*parts)
        destination_path = os.path.join(base_dir, current_path, safe_relative_path)

        try:
            destination_folder = os.path.dirname(destination_path)
            os.makedirs(destination_folder, exist_ok=True)

            file.save(destination_path)
            uploaded_files_count += 1
            logger.log_api_call('/api/files/upload', 'POST', {'path': current_path, 'filename': file.filename})
        except Exception as e:
            logger.log_api_call('/api/files/upload', 'POST', {'path': current_path, 'filename': file.filename}, 'failed', str(e))
            return jsonify({"success": False, "error": f"保存文件 '{file.filename}' 时出错: {e}"}), 500

    if uploaded_files_count == 0:
        return jsonify({"success": False, "error": "没有成功上传的文件"}), 400

    return jsonify({"success": True, "message": f"成功上传 {uploaded_files_count} 个文件/文件夹"})


# --- 日志管理API ---
@app.route('/api/logs', methods=['GET'])
@login_required
def api_get_logs():
    try:
        limit = int(request.args.get('limit', 100))
        action_filter = request.args.get('action')
        logs = logger.get_logs(limit=limit, action_filter=action_filter)
        return jsonify({"success": True, "logs": logs, "total": len(logs)})
    except Exception as e:
        error_message = f"获取日志失败: {str(e)}"
        logger.log_api_call('/api/logs', 'GET', {}, "failed", error_message)
        return jsonify({"success": False, "message": error_message}), 500

@app.route('/api/logs/clear', methods=['POST'])
@login_required
def api_clear_logs():
    try:
        logger.clear_logs()
        return jsonify({"success": True, "message": "日志已清空"})
    except Exception as e:
        error_message = f"清空日志失败: {str(e)}"
        return jsonify({"success": False, "message": error_message}), 500

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8080, debug=True)
