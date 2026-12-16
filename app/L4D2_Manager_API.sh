#!/bin/bash

# =================================================================
# L4D2 服务器与插件管理器 API 版本 (非交互式)
# 改编自: L4D2_Manager.sh 2627 - Polaris
# 功能: 为Web面板提供后端执行接口
# =================================================================

# --- Bash 版本检查 ---
if ((BASH_VERSINFO[0] < 4)); then
    echo "错误: 此脚本需要 Bash 4.0 或更高版本才能运行。" >&2
    exit 1
fi

# ########################## 路径配置区 ##########################
# 服务器实例已迁移至 Web 管理面板动态创建与管理，无需在此脚本中配置
ServerRoot="${SERVER_ROOT:-/home/steam/l4d2server}"
SteamCMDDir="${STEAMCMD_DIR:-/home/steam/steamcmd}"
# #################################################################


# --- 脚本变量定义 ---
L4d2Dir="$ServerRoot/left4dead2"
ScriptDir="$( cd -- "$( dirname -- "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )"
PluginSourceDir="$ScriptDir/Available_Plugins"
ReceiptsDir="$ScriptDir/Installed_Receipts"
InstallerDir="$ScriptDir/SourceMod_Installers"
ConsoleLogDir="$ScriptDir/logs"

# 确保目录存在
mkdir -p "$PluginSourceDir" "$ReceiptsDir" "$InstallerDir" "$ConsoleLogDir" "$ServerRoot"

# --- 核心功能函数 ---

function Deploy-L4D2Server_NonInteractive() {
    echo "--- 开始部署/更新 L4D2 服务器 ---"
    local steamcmd_executable="$SteamCMDDir/steamcmd.sh"

    if [ ! -f "$steamcmd_executable" ]; then
        echo "未找到 SteamCMD，尝试自动下载..."
        mkdir -p "$SteamCMDDir"
        wget -O "$SteamCMDDir/steamcmd_linux.tar.gz" "https://steamcdn-a.akamaihd.net/client/installer/steamcmd_linux.tar.gz"
        tar -xvzf "$SteamCMDDir/steamcmd_linux.tar.gz" -C "$SteamCMDDir"
        rm "$SteamCMDDir/steamcmd_linux.tar.gz"
    fi

    # 优先使用环境变量中的用户名和密码
    if [ -n "$STEAM_USER" ] && [ -n "$STEAM_PASSWORD" ]; then
        echo "使用账户: $STEAM_USER"
        unbuffer "$steamcmd_executable" +force_install_dir "$ServerRoot" +login "$STEAM_USER" "$STEAM_PASSWORD" +app_update 222860 validate +quit | sed -u 's/\x1b\[[0-9;]*[a-zA-Z]//g'
    else
        # 否则，使用匿名登录
        echo "使用匿名 (anonymous) 登录。"
        unbuffer "$steamcmd_executable" +force_install_dir "$ServerRoot" +login anonymous +app_update 222860 validate +quit | sed -u 's/\x1b\[[0-9;]*[a-zA-Z]//g'
    fi
    
    if [ ${PIPESTATUS[0]} -eq 0 ]; then
        echo "--- L4D2 服务器文件部署/更新成功! ---"
    else
        echo "--- SteamCMD 执行失败，请检查以上日志。 ---" >&2
        return 1
    fi
}

function Validate-InstanceName() {
    local name="$1"
    if [ -z "$name" ]; then
        echo "错误: 实例标识不能为空。" >&2
        return 1
    fi
    if [[ "$name" == *"/"* || "$name" == *"\\"* || "$name" == *".."* || "$name" =~ [[:space:][:cntrl:]] ]]; then
        echo "错误: 非法的实例标识 '$name'。" >&2
        return 1
    fi
    return 0
}

function Is-InstanceSessionRunning() {
    local session_name="l4d2_manager_$1"
    screen -ls 2>/dev/null | awk -v target="$session_name" '
        !/Dead/ && $1 ~ /^[0-9]+\./ {
            sub(/^[0-9]+\./, "", $1)
            if ($1 == target) { found=1; exit 0 }
        }
        END { exit(found ? 0 : 1) }
    '
}

function Start-L4D2ServerInstance_NonInteractive() {
    local instanceName="$1"
    Validate-InstanceName "$instanceName" || exit 1

    # 由管理面板通过环境变量传入实例启动参数
    local Port="${INSTANCE_PORT:-${OVERRIDE_PORT:-27015}}"
    local HostName="${INSTANCE_HOSTNAME:-${OVERRIDE_HOSTNAME:-L4D2 Server}}"
    local StartMap="${INSTANCE_MAP:-${OVERRIDE_MAP:-c1m1_hotel}}"
    local MaxPlayers="${INSTANCE_MAXPLAYERS:-${OVERRIDE_MAXPLAYERS:-8}}"
    local GameMode="${INSTANCE_GAMEMODE:-${OVERRIDE_GAMEMODE:-}}"
    local ExtraParams="${INSTANCE_EXTRA_PARAMS-${OVERRIDE_EXTRA_PARAMS-}}"

    if [ ! -f "$ServerRoot/srcds_run" ]; then
        echo "错误: 未找到服务端启动文件 '$ServerRoot/srcds_run'，请先部署服务器。" >&2
        exit 1
    fi

    local session_name="l4d2_manager_${instanceName}"
    local log_file="$ConsoleLogDir/console_${instanceName}.log"
    if Is-InstanceSessionRunning "$instanceName"; then
        echo "错误: 名为 '$session_name' 的 screen 会话已在运行。" >&2
        exit 1
    fi

    local srcds_path="./srcds_run"
    local modeArgs=""
    if [ -n "$GameMode" ]; then
        modeArgs="+mp_gamemode $GameMode"
        if [[ "$ExtraParams" != *"sv_gametypes"* ]]; then
            modeArgs="+sv_gametypes $GameMode $modeArgs"
        fi
    fi
    local srcdsArgs="-console -game left4dead2 -port $Port +maxplayers $MaxPlayers $modeArgs +map $StartMap +hostname \"$HostName\" $ExtraParams"

    echo "准备在 Screen 会话 '$session_name' 中启动服务器..."
    echo "执行命令: $srcds_path $srcdsArgs"
    (
        cd "$ServerRoot" && set -f && \
        (screen -L -Logfile "$log_file" -dmS "$session_name" $srcds_path $srcdsArgs 2>/dev/null || screen -dmS "$session_name" $srcds_path $srcdsArgs)
    )
    sleep 1
    if Is-InstanceSessionRunning "$instanceName"; then
        screen -S "$session_name" -X logfile flush 0 >/dev/null 2>&1 || true
        echo "成功! 实例 '$instanceName' 已在 screen 会话 '$session_name' 中启动。"
    else
        echo "错误: 启动服务器失败。请检查 screen 和服务器文件是否正常。" >&2
        exit 1
    fi
}

function Stop-L4D2ServerInstance_NonInteractive() {
    local instanceName="$1"
    Validate-InstanceName "$instanceName" || exit 1
    local session_name="l4d2_manager_${instanceName}"
    if ! Is-InstanceSessionRunning "$instanceName"; then
        echo "错误: 未找到名为 '$session_name' 的 screen 会话。" >&2
        exit 1
    fi
    echo "正在向会话 '$session_name' 发送 quit 指令..."
    screen -S "$session_name" -X logfile flush 0 >/dev/null 2>&1 || true
    screen -S "$session_name" -X stuff $'quit\n'
    for _ in {1..10}; do
        if ! Is-InstanceSessionRunning "$instanceName"; then break; fi
        sleep 0.5
    done
    screen -wipe >/dev/null 2>&1 || true
    echo "成功! 停止指令已发送至实例 '$instanceName'。"
}

function Restart-L4D2ServerInstance_NonInteractive() {
    local instanceName="$1"
    Validate-InstanceName "$instanceName" || exit 1
    local session_name="l4d2_manager_${instanceName}"
    if Is-InstanceSessionRunning "$instanceName"; then
        screen -S "$session_name" -X logfile flush 0 >/dev/null 2>&1 || true
        screen -S "$session_name" -X stuff $'quit\n'
        for _ in {1..5}; do
            if ! Is-InstanceSessionRunning "$instanceName"; then break; fi
            sleep 1
        done
        if Is-InstanceSessionRunning "$instanceName"; then
            screen -S "$session_name" -X quit 2>/dev/null || true
            sleep 1
        fi
        screen -wipe >/dev/null 2>&1 || true
    fi
    Start-L4D2ServerInstance_NonInteractive "$instanceName"
}

function Terminate-L4D2ServerInstance_NonInteractive() {
    local instanceName="$1"
    Validate-InstanceName "$instanceName" || exit 1
    local session_name="l4d2_manager_${instanceName}"
    if ! Is-InstanceSessionRunning "$instanceName"; then
        echo "实例 '$instanceName' 当前未运行。"
        return 0
    fi
    local session_pids
    session_pids=$(screen -ls 2>/dev/null | awk -v target="$session_name" '
        !/Dead/ && $1 ~ /^[0-9]+\./ {
            pid = $1
            sub(/\..*$/, "", pid)
            name = $1
            sub(/^[0-9]+\./, "", name)
            if (name == target) print pid
        }
    ')
    screen -S "$session_name" -X quit 2>/dev/null || true
    for pid in $session_pids; do
        if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
            pkill -9 -P "$pid" 2>/dev/null || true
            kill -9 "$pid" 2>/dev/null || true
        fi
    done
    screen -wipe >/dev/null 2>&1 || true
    echo "成功! 实例 '$instanceName' 已被强制终止 (SIGKILL)。"
}

function Send-L4D2ConsoleCommand_NonInteractive() {
    local instanceName="$1"
    local consoleCmd="$2"
    Validate-InstanceName "$instanceName" || exit 1
    local session_name="l4d2_manager_${instanceName}"
    if [ -z "$consoleCmd" ]; then
        echo "错误: 命令不能为空。" >&2; exit 1
    fi
    if ! Is-InstanceSessionRunning "$instanceName"; then
        echo "错误: 实例 '$instanceName' 未在运行。" >&2; exit 1
    fi
    screen -S "$session_name" -X logfile flush 0 >/dev/null 2>&1 || true
    screen -S "$session_name" -X stuff "${consoleCmd}"$'\n'
    echo "成功! 已向实例 '$instanceName' 发送指令: $consoleCmd"
}

function Get-L4D2ConsoleLog_NonInteractive() {
    local instanceName="$1"
    local tailLines="${2:-200}"
    Validate-InstanceName "$instanceName" || exit 1
    local log_file="$ConsoleLogDir/console_${instanceName}.log"
    if [ -f "$log_file" ]; then
        tail -n "$tailLines" "$log_file" | sed 's/\x1b\[[0-9;]*[a-zA-Z]//g'
    fi
}

function Invoke-PluginInstallation() {
    local pluginName="$1"
    local pluginPath="$PluginSourceDir/$pluginName"
    local receiptPath="$ReceiptsDir/$pluginName.receipt"
    if [ ! -d "$pluginPath" ]; then
      echo "错误: 找不到插件源目录 '$pluginPath'。" >&2
      exit 1
    fi
    echo "--- 开始安装插件 '$pluginName' ---"
    echo "创建文件清单..."
    (cd "$pluginPath" && find . -type f | sed 's|^\./||') > "$receiptPath"
    if [ $? -ne 0 ]; then
        echo "错误! 创建插件清单 '$receiptPath' 失败。" >&2
        rm -f "$receiptPath"
        exit 1
    fi
    
    echo "正在将文件移动到服务器目录..."
    rsync -a "$pluginPath/" "$ServerRoot/"
    
    if [ $? -eq 0 ]; then
        # 成功之后删除源目录
        rm -rf "$pluginPath"
        echo "--- 插件 '$pluginName' 安装成功! ---"
    else
        echo "--- 错误! 安装插件 '$pluginName' 时文件操作失败。 ---" >&2
        rm -f "$receiptPath"
        exit 1
    fi
}

function Invoke-PluginUninstallation() {
    local pluginName="$1"
    local receiptPath="$ReceiptsDir/$pluginName.receipt"
    if [ ! -f "$receiptPath" ]; then
        echo "错误: 找不到插件清单 '$receiptPath'。无法卸载。" >&2
        exit 1
    fi
    
    echo "--- 开始卸载插件 '$pluginName' ---"
    
    local pluginReclaimFolder="$PluginSourceDir/$pluginName"
    mkdir -p "$pluginReclaimFolder"

    while IFS= read -r relativePath || [[ -n "$relativePath" ]]; do
        [ -z "$relativePath" ] && continue

        local serverFile="$ServerRoot/$relativePath"
        local destinationFile="$pluginReclaimFolder/$relativePath"
        
        if [ -f "$serverFile" ]; then
            # 确保目标目录存在
            mkdir -p "$(dirname "$destinationFile")"
            # 移动文件
            mv "$serverFile" "$destinationFile"
        fi
    done < "$receiptPath"

    # 清理服务器上可能残留的空目录
    while IFS= read -r relativePath; do
        [ -z "$relativePath" ] && continue
        local dirOnServer="$ServerRoot/$(dirname "$relativePath")"
        if [ -d "$dirOnServer" ] && [ -z "$(ls -A "$dirOnServer")" ]; then
            rmdir "$dirOnServer" 2>/dev/null
        fi
    done < <(sort -r "$receiptPath")

    rm -f "$receiptPath"
    echo "--- 插件 '$pluginName' 卸载成功! ---"
}

function Install-SourceModAndMetaMod_NonInteractive() {
    echo "--- 开始安装 SourceMod & MetaMod ---"
    mkdir -p "$InstallerDir"
    
    local metamod_tar
    metamod_tar=$(find "$InstallerDir" -maxdepth 1 -name "mmsource-*.tar.gz" | sort -V | tail -n 1)
    
    if [ -n "$metamod_tar" ]; then
        echo "发现 MetaMod: $(basename "$metamod_tar")"
        if tar -xzf "$metamod_tar" -C "$L4d2Dir"; then
            echo "MetaMod 解压完成。"
            mkdir -p "$L4d2Dir/addons"
            echo -e "\"Plugin\"\n{\n\t\"file\"\t\"addons/metamod/bin/server\"\n}" > "$L4d2Dir/addons/metamod.vdf"
            echo "'metamod.vdf' 创建成功。"
        else
            echo "错误: 解压 MetaMod 时出错。" >&2
            return 1
        fi
    else
        echo "警告: 在 '$InstallerDir' 中未找到 MetaMod 安装包 (mmsource-*.tar.gz)。" >&2
    fi
    
    local sourcemod_tar
    sourcemod_tar=$(find "$InstallerDir" -maxdepth 1 -name "sourcemod-*.tar.gz" | sort -V | tail -n 1)

    if [ -n "$sourcemod_tar" ]; then
        echo "发现 SourceMod: $(basename "$sourcemod_tar")"
        if tar -xzf "$sourcemod_tar" -C "$L4d2Dir"; then
            echo "SourceMod 解压完成。"
        else
            echo "错误: 解压 SourceMod 时出错。" >&2
            return 1
        fi
    else
        echo "警告: 在 '$InstallerDir' 中未找到 SourceMod 安装包 (sourcemod-*.tar.gz)。" >&2
    fi
    
    echo "--- 安装流程执行完毕 ---"
}

function Resolve-Path() {
    local path="$1"
    local base_dir
    local relative_path

    if [[ "$path" == "plugin_dir" || "$path" == "plugin_dir/"* ]]; then
        base_dir="$PluginSourceDir"
        if [[ "$path" == "plugin_dir" ]]; then
            relative_path=""
        else
            relative_path=${path#plugin_dir/}
        fi
    elif [[ "$path" == "installer_dir" || "$path" == "installer_dir/"* ]]; then
        base_dir="$InstallerDir"
        if [[ "$path" == "installer_dir" ]]; then
            relative_path=""
        else
            relative_path=${path#installer_dir/}
        fi
    else
        base_dir="$ServerRoot"
        relative_path="$path"
    fi

    local target_path="$base_dir/$relative_path"
    
    # 解析为绝对、规范的路径
    REAL_TARGET_PATH=$(realpath -m "$target_path")
    REAL_BASE_DIR=$(realpath -m "$base_dir")

    # 安全性检查：目标必须是根目录本身或根目录的直接/间接子路径。
    # 使用带分隔符的前缀判断，避免 /base-other 被误判为 /base 的子路径。
    if [[ "$REAL_TARGET_PATH" != "$REAL_BASE_DIR" && "$REAL_TARGET_PATH" != "$REAL_BASE_DIR/"* ]]; then
        echo "错误: 无效或危险的路径访问 '$path'" >&2
        return 1
    fi
    return 0
}

# --- JSON生成辅助函数 ---
json_escape() {
    printf '%s' "$1" | python3 -c 'import json,sys; print(json.dumps(sys.stdin.read()))'
}

# --- API 调用入口 ---
ACTION="$1"
shift

case "$ACTION" in
    get_status)
        server_deployed="false"
        sm_installed="false"
        if [ -f "$ServerRoot/srcds_run" ]; then server_deployed="true"; fi
        if [ -f "$L4d2Dir/addons/metamod.vdf" ]; then sm_installed="true"; fi
        echo "{\"serverDeployed\": $server_deployed, \"smInstalled\": $sm_installed, \"success\": true}"
        ;;

    get_running_instances|get_instances)
        screen -ls 2>/dev/null | python3 -c '
import json, re, sys
running = []
seen = set()
for line in sys.stdin:
    if "Dead" in line:
        continue
    parts = line.strip().split()
    if not parts:
        continue
    m = re.match(r"^\d+\.l4d2_manager_(.+)$", parts[0])
    if m:
        key = m.group(1)
        if key not in seen:
            seen.add(key)
            running.append(key)
print(json.dumps({"success": True, "running": running}, ensure_ascii=False))
'
        ;;

    get_plugins)
        available="["
        first=true
        for d in "$PluginSourceDir"/*/; do
            [ -d "$d" ] || continue
            pname=$(basename "$d")
            if [ ! -f "$ReceiptsDir/$pname.receipt" ]; then
                if ! $first; then available+=","; fi
                available+="\"$pname\""
                first=false
            fi
        done
        available+="]"

        installed="["
        first=true
        for f in "$ReceiptsDir"/*.receipt; do
            [ -f "$f" ] || continue
            pname=$(basename "$f" .receipt)
            if ! $first; then installed+=","; fi
            installed+="\"$pname\""
            first=false
        done
        installed+="]"
        
        echo "{\"available\": $available, \"installed\": $installed}"
        ;;
    
    deploy_server)
        Deploy-L4D2Server_NonInteractive
        ;;

    start_instance)
        Start-L4D2ServerInstance_NonInteractive "$1"
        ;;

    stop_instance)
        Stop-L4D2ServerInstance_NonInteractive "$1"
        ;;

    restart_instance)
        Restart-L4D2ServerInstance_NonInteractive "$1"
        ;;

    terminate_instance)
        Terminate-L4D2ServerInstance_NonInteractive "$1"
        ;;

    send_command)
        Send-L4D2ConsoleCommand_NonInteractive "$1" "$2"
        ;;

    get_console_log)
        Get-L4D2ConsoleLog_NonInteractive "$1" "$2"
        ;;
    
    install_plugin)
        Invoke-PluginInstallation "$1"
        ;;

    uninstall_plugin)
        Invoke-PluginUninstallation "$1"
        ;;
        
    install_sourcemod)
        Install-SourceModAndMetaMod_NonInteractive
        ;;
    
    # --- 文件管理指令 ---
    list_files)
        if ! Resolve-Path "$1"; then exit 1; fi

        if [ ! -d "$REAL_TARGET_PATH" ]; then
            echo "{\"success\": false, \"error\": \"目录不存在: $REAL_TARGET_PATH\"}" >&2; exit 1
        fi
        
        json_parts=""
        shopt -s nullglob
        for f in "$REAL_TARGET_PATH"/*; do
            filename=$(basename "$f")
            filesize=$(du -sh "$f" | awk '{print $1}')
            filetype="file"
            if [ -d "$f" ]; then filetype="directory"; fi
            modtime=$(date -r "$f" +"%Y-%m-%d %H:%M:%S")

            file_json="{\"name\": $(json_escape "$filename"), \"size\": \"$filesize\", \"type\": \"$filetype\", \"mtime\": \"$modtime\"}"
            if [ -z "$json_parts" ]; then
                json_parts="$file_json"
            else
                json_parts="$json_parts,$file_json"
            fi
        done
        
        echo "{\"path\": $(json_escape "$1"), \"files\": [$json_parts], \"success\": true}"
        ;;

    get_file_content)
        if ! Resolve-Path "$1"; then exit 1; fi

        if [ ! -f "$REAL_TARGET_PATH" ]; then
            echo "错误: 文件不存在" >&2; exit 1
        fi
        cat "$REAL_TARGET_PATH"
        ;;

    save_file_content)
        if ! Resolve-Path "$1"; then exit 1; fi
        
        mkdir -p "$(dirname "$REAL_TARGET_PATH")"
        
        if cat > "$REAL_TARGET_PATH"; then
            echo "文件 '$1' 已保存。"
        else
            echo "错误: 写入文件 '$1' 失败。" >&2; exit 1
        fi
        ;;

    delete_path)
        if ! Resolve-Path "$1"; then exit 1; fi
        
        if [[ -z "$1" ]]; then echo "错误: 路径不能为空" >&2; exit 1; fi
        if [ ! -e "$REAL_TARGET_PATH" ]; then
            echo "错误: 路径不存在: '$REAL_TARGET_PATH'" >&2; exit 1
        fi
        
        if rm -rf "$REAL_TARGET_PATH"; then
            echo "路径 '$1' 已被删除。"
        else
            echo "错误: 删除路径 '$1' 失败。" >&2; exit 1
        fi
        ;;

    rename_path)
        source_path="$1"
        new_name="$2"

        if [ -z "$source_path" ] || [ -z "$new_name" ]; then
            echo "错误: 源路径和新名称不能为空。" >&2; exit 1
        fi
        if [ "$new_name" = "." ] || [ "$new_name" = ".." ] || [[ "$new_name" == *"/"* || "$new_name" == *"\\"* ]]; then
            echo "错误: 新名称无效。" >&2; exit 1
        fi

        if ! Resolve-Path "$source_path"; then exit 1; fi
        real_source_path="$REAL_TARGET_PATH"
        real_source_base="$REAL_BASE_DIR"
        if [ "$real_source_path" = "$real_source_base" ]; then
            echo "错误: 不能重命名文件管理根目录。" >&2; exit 1
        fi
        if [ ! -e "$real_source_path" ] && [ ! -L "$real_source_path" ]; then
            echo "错误: 源文件或文件夹不存在: '$source_path'" >&2; exit 1
        fi

        destination_target="$(dirname "$real_source_path")/$new_name"
        if [ -e "$destination_target" ] || [ -L "$destination_target" ]; then
            echo "错误: 当前目录中已存在同名文件或文件夹。" >&2; exit 1
        fi
        if mv -- "$real_source_path" "$destination_target"; then
            echo "路径 '$source_path' 已重命名为 '$new_name'。"
        else
            echo "错误: 重命名路径 '$source_path' 失败。" >&2; exit 1
        fi
        ;;

    move_path)
        source_path="$1"
        destination_path="$2"

        if [ -z "$source_path" ]; then
            echo "错误: 源路径不能为空。" >&2; exit 1
        fi

        if ! Resolve-Path "$source_path"; then exit 1; fi
        real_source_path="$REAL_TARGET_PATH"
        real_source_base="$REAL_BASE_DIR"

        # 不允许移动三个文件管理根目录本身。
        if [ "$real_source_path" = "$real_source_base" ]; then
            echo "错误: 不能移动文件管理根目录。" >&2; exit 1
        fi
        if [ ! -e "$real_source_path" ] && [ ! -L "$real_source_path" ]; then
            echo "错误: 源文件或文件夹不存在: '$source_path'" >&2; exit 1
        fi

        if ! Resolve-Path "$destination_path"; then exit 1; fi
        real_destination_path="$REAL_TARGET_PATH"

        if [ ! -d "$real_destination_path" ]; then
            echo "错误: 目标文件夹不存在: '${destination_path:-服务器根目录}'" >&2; exit 1
        fi

        # 目录不能移动到自身或其子目录中；普通文件不受此限制。
        if [ -d "$real_source_path" ] && [[ "$real_destination_path" = "$real_source_path" || "$real_destination_path" = "$real_source_path/"* ]]; then
            echo "错误: 不能将文件夹移动到自身或其子目录中。" >&2; exit 1
        fi

        destination_target="$real_destination_path/$(basename "$real_source_path")"
        if [ -e "$destination_target" ] || [ -L "$destination_target" ]; then
            echo "错误: 目标目录中已存在同名文件或文件夹。" >&2; exit 1
        fi

        if mv -- "$real_source_path" "$destination_target"; then
            echo "路径 '$source_path' 已移动到 '${destination_path:-服务器根目录}'。"
        else
            echo "错误: 移动路径 '$source_path' 失败。" >&2; exit 1
        fi
        ;;

    create_folder)
        if ! Resolve-Path "$1"; then exit 1; fi
        
        if mkdir -p "$REAL_TARGET_PATH"; then
            echo "文件夹 '$1' 已创建。"
        else
            echo "错误: 创建文件夹 '$1' 失败。" >&2; exit 1
        fi
        ;;
    
    unzip_file)
        if ! Resolve-Path "$1"; then exit 1; fi
        
        local target_dir
        target_dir=$(dirname "$REAL_TARGET_PATH")

        if [ ! -f "$REAL_TARGET_PATH" ]; then
            echo "错误: 文件不存在: '$REAL_TARGET_PATH'" >&2; exit 1
        fi

        local output
        local exit_code
        local success=false

        case "$REAL_TARGET_PATH" in
            *.tar.gz|*.tgz)
                output=$(tar -xzf "$REAL_TARGET_PATH" -C "$target_dir" 2>&1)
                exit_code=$?
                if [ "$exit_code" -eq 0 ]; then success=true; fi
                ;;
            *.tar.bz2|*.tbz2)
                output=$(tar -xjf "$REAL_TARGET_PATH" -C "$target_dir" 2>&1)
                exit_code=$?
                if [ "$exit_code" -eq 0 ]; then success=true; fi
                ;;
            *.tar)
                output=$(tar -xf "$REAL_TARGET_PATH" -C "$target_dir" 2>&1)
                exit_code=$?
                if [ "$exit_code" -eq 0 ]; then success=true; fi
                ;;
            *.zip)
                output=$(unzip -o "$REAL_TARGET_PATH" -d "$target_dir" 2>&1)
                exit_code=$?
                if [ "$exit_code" -eq 0 ] || [ "$exit_code" -eq 1 ]; then success=true; fi
                ;;
            *.rar)
                output=$(unrar x -o+ "$REAL_TARGET_PATH" "$target_dir" 2>&1)
                exit_code=$?
                if [ "$exit_code" -eq 0 ]; then success=true; fi
                ;;
            *.7z)
                output=$(7z x "$REAL_TARGET_PATH" -o"$target_dir" -y 2>&1)
                exit_code=$?
                if [ "$exit_code" -eq 0 ]; then success=true; fi
                ;;
            *)
                echo "错误: 不支持的压缩文件格式。" >&2
                exit 1
                ;;
        esac

        if [ "$success" = true ]; then
            echo "文件 '$1' 已成功解压。"
        else
            echo "解压 '$1' 失败: ${output:-未知错误}" >&2
            exit 1
        fi
        ;;
    *)
        echo "错误: 未知的 API Action: $ACTION" >&2
        exit 1
        ;;
esac