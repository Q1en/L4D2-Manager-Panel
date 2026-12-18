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

# SteamCMD 默认下载源（默认依次回退：SteamChina 国内 CDN → 官方源 → GitHub 代理）
STEAMCMD_URL_CN="https://cdn.steamchina.eccdnx.com/client/installer/steamcmd_linux.tar.gz"
STEAMCMD_URL_OFFICIAL="https://steamcdn-a.akamaihd.net/client/installer/steamcmd_linux.tar.gz"
STEAMCMD_URL_PROXY="https://gh-proxy.com/github.com/apples1949/SteamCmdLinuxFile/releases/download/steamcmd-latest/steamcmd_linux.tar.gz"
# #################################################################


# --- 脚本变量定义 ---
L4d2Dir="$ServerRoot/left4dead2"
ScriptDir="$( cd -- "$( dirname -- "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )"
PluginSourceDir="$ScriptDir/Available_Plugins"
ReceiptsDir="$ScriptDir/Installed_Receipts"
InstallerDir="$ScriptDir/SourceMod_Installers"

# 确保目录存在
mkdir -p "$PluginSourceDir" "$ReceiptsDir" "$InstallerDir" "$ServerRoot"

# --- 核心功能函数 ---

# 通过 unbuffer 运行 steamcmd 并清洗 ANSI 转义码，保证日志可流式输出到前端
function Invoke-SteamCMD() {
    unbuffer "$SteamCMDDir/steamcmd.sh" "$@" | sed -u 's/\x1b\[[0-9;]*[a-zA-Z]//g'
    return ${PIPESTATUS[0]}
}

# 获取 SteamCMD：已存在则跳过，否则按配置的多源顺序依次回退下载
function Get-SteamCMD() {
    local steamcmd_executable="$SteamCMDDir/steamcmd.sh"
    if [ -f "$steamcmd_executable" ]; then
        return 0
    fi
    echo "未找到 SteamCMD，尝试自动下载..."
    mkdir -p "$SteamCMDDir"

    local sources=()
    if [ -n "${STEAMCMD_SOURCES:-}" ]; then
        local line
        while IFS= read -r line; do
            line="${line//$'\r'/}"
            line="${line#"${line%%[![:space:]]*}"}"
            line="${line%"${line##*[![:space:]]}"}"
            if [ -n "$line" ]; then
                sources+=("$line")
            fi
        done <<< "$STEAMCMD_SOURCES"
    fi

    if [ ${#sources[@]} -eq 0 ]; then
        sources=("$STEAMCMD_URL_CN" "$STEAMCMD_URL_OFFICIAL" "$STEAMCMD_URL_PROXY")
    fi

    local total=${#sources[@]}
    local idx=0
    local src
    for src in "${sources[@]}"; do
        idx=$((idx + 1))
        echo "[$idx/$total] 下载源: $src"
        rm -f "$SteamCMDDir/steamcmd_linux.tar.gz"
        if wget -T 60 -t 1 -O "$SteamCMDDir/steamcmd_linux.tar.gz" "$src" \
           && tar -xzf "$SteamCMDDir/steamcmd_linux.tar.gz" -C "$SteamCMDDir" \
           && [ -f "$steamcmd_executable" ]; then
            rm -f "$SteamCMDDir/steamcmd_linux.tar.gz"
            echo "SteamCMD 下载成功。"
            return 0
        fi
        echo "该下载源失败或内容无效，尝试下一个..."
    done

    rm -f "$SteamCMDDir/steamcmd_linux.tar.gz"
    echo "所有下载源均失败，无法获取 SteamCMD。" >&2
    return 1
}

function Deploy-L4D2Server_NonInteractive() {
    echo "--- 开始部署/更新 L4D2 服务器 ---"
    if ! Get-SteamCMD; then
        return 1
    fi

    local deploy_mode="${DEPLOY_MODE:-hybrid_4step}"
    local rc=0

    if [ "$deploy_mode" = "hybrid_4step" ]; then
        # 四步混合平台下载法：刷新 Linux/Windows app_info_update → 先拉取 Windows 平台双平台共享主体文件 → 切回 Linux 平台补齐专属文件并校验
        echo "下载方式: 四步混合平台下载（匿名模式）"
        echo "[1/4] 刷新 Linux 平台应用信息..."
        Invoke-SteamCMD +force_install_dir "$ServerRoot" +login anonymous +@sSteamCmdForcePlatformType linux +app_info_update 1 +quit
        rc=$?
        if [ $rc -eq 0 ]; then
            echo "[2/4] 刷新 Windows 平台应用信息..."
            Invoke-SteamCMD +force_install_dir "$ServerRoot" +login anonymous +@sSteamCmdForcePlatformType windows +app_info_update 1 +quit
            rc=$?
        fi
        if [ $rc -eq 0 ]; then
            echo "[3/4] 下载 Windows 平台主体文件..."
            Invoke-SteamCMD +force_install_dir "$ServerRoot" +login anonymous +@sSteamCmdForcePlatformType windows +app_update 222860 validate +quit
            rc=$?
        fi
        if [ $rc -eq 0 ]; then
            echo "[4/4] 下载 Linux 平台专属文件并校验..."
            Invoke-SteamCMD +force_install_dir "$ServerRoot" +login anonymous +@sSteamCmdForcePlatformType linux +app_update 222860 validate +quit
            rc=$?
        fi
    else
        echo "下载方式: 标准下载"
        # 优先使用已配置的用户名和密码（面板设置或环境变量）
        if [ -n "$STEAM_USER" ] && [ -n "$STEAM_PASSWORD" ]; then
            echo "使用账户: $STEAM_USER"
            Invoke-SteamCMD +force_install_dir "$ServerRoot" +login "$STEAM_USER" "$STEAM_PASSWORD" +app_update 222860 validate +quit
            rc=$?
        else
            # 否则，使用匿名登录
            echo "使用匿名 (anonymous) 登录。"
            Invoke-SteamCMD +force_install_dir "$ServerRoot" +login anonymous +app_update 222860 validate +quit
            rc=$?
        fi
    fi

    if [ $rc -eq 0 ]; then
        echo "--- L4D2 服务器文件部署/更新成功! ---"
    else
        echo "--- SteamCMD 执行失败（退出码: $rc），请检查以上日志。 ---" >&2
        if [ "$deploy_mode" = "hybrid_4step" ]; then
            echo "--- 若匿名下载反复失败，可在「系统设置 -> 部署与下载」中配置 Steam 账户并切换为「标准下载」后重试。 ---" >&2
        elif [ -z "$STEAM_USER" ]; then
            echo "--- 若匿名下载反复失败，可在「系统设置 -> 部署与下载」中切换为「四步混合平台下载」，或配置 Steam 账户后重试。 ---" >&2
        fi
        return 1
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
# 按原始字节读取并依次尝试 UTF-8 / GB18030 解码，均失败时使用替换符兜底，保证输出合法 JSON 字符串
json_escape() {
    printf '%s' "$1" | python3 -c '
import json, sys
raw = sys.stdin.buffer.read()
text = None
for enc in ("utf-8", "gb18030"):
    try:
        text = raw.decode(enc)
        break
    except UnicodeDecodeError:
        continue
if text is None:
    text = raw.decode("utf-8", "replace")
print(json.dumps(text))
'
}

# 安全解压 zip：对无 UTF-8 标志的条目按 CP437 还原原始字节并尝试 UTF-8 / GB18030 解码；
# 拒绝空字节、绝对路径、盘符路径、.. 路径穿越、符号链接条目以及越界符号链接写入；
# 同名文件覆盖写入，Unix 归档安全保留可执行位。
# 用法: Unzip-Safe <zip文件> <目标目录>，成功返回 0，任一条目失败返回 1
function Unzip-Safe() {
    python3 - "$1" "$2" <<'PYEOF'
import os, shutil, stat, sys, zipfile, zlib

zip_path, dest = sys.argv[1], sys.argv[2]
dest = os.path.realpath(dest)
os.makedirs(dest, exist_ok=True)

def entry_name(info):
    if info.flag_bits & 0x800:                     # 条目自带 UTF-8 标志，zipfile 已正确解码
        return info.orig_filename
    try:
        raw = info.orig_filename.encode("cp437")   # 无标志条目按 CP437 还原出 zip 内原始字节
    except UnicodeEncodeError:
        return info.orig_filename
    for enc in ("utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")

def is_within_dest(path):
    try:
        return os.path.commonpath([dest, os.path.realpath(path)]) == dest
    except ValueError:
        return False

try:
    zf = zipfile.ZipFile(zip_path)
except (zipfile.BadZipFile, OSError) as e:
    print("错误: 无法读取 zip 文件: %s" % e, file=sys.stderr)
    sys.exit(1)

failed = 0
with zf:
    for info in zf.infolist():
        raw_name = entry_name(info)
        if "\x00" in raw_name:
            print("跳过含非法空字节的条目: %r" % raw_name, file=sys.stderr)
            failed += 1
            continue

        norm_name = raw_name.replace("\\", "/")
        is_dir = info.is_dir() or norm_name.endswith("/")

        raw_parts = norm_name.split("/")
        has_drive = bool(
            raw_parts
            and len(raw_parts[0]) == 2
            and raw_parts[0][0].isalpha()
            and raw_parts[0][1] == ":"
        )
        if norm_name.startswith("/") or has_drive or any(p == ".." for p in raw_parts):
            print("跳过危险路径条目: %s" % norm_name, file=sys.stderr)
            failed += 1
            continue

        parts = [p for p in raw_parts if p not in ("", ".")]
        if not parts:
            if not is_dir:
                print("跳过异常空名条目: %r" % info.orig_filename, file=sys.stderr)
                failed += 1
            continue

        unix_mode = info.external_attr >> 16
        if info.create_system == 3 and stat.S_ISLNK(unix_mode):
            print("跳过符号链接条目: %s" % norm_name, file=sys.stderr)
            failed += 1
            continue

        target = os.path.join(dest, *parts)
        parent = os.path.dirname(target)

        if not is_within_dest(parent) or not is_within_dest(target):
            print("跳过越界路径条目: %s" % norm_name, file=sys.stderr)
            failed += 1
            continue

        try:
            if is_dir:
                os.makedirs(target, exist_ok=True)
                continue
            os.makedirs(parent, exist_ok=True)
            if os.path.islink(target):
                os.unlink(target)
            with zf.open(info) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out, 1024 * 1024)
            if info.create_system == 3:
                perm = unix_mode & 0o777
                if perm & 0o111:
                    os.chmod(target, (perm & 0o755) | 0o600)
        except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError, zlib.error) as e:
            print("解压条目失败 %s: %s" % (norm_name, e), file=sys.stderr)
            failed += 1

if failed:
    sys.exit(1)
PYEOF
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

        # 批量采集目录元数据，避免逐条目派生子进程：
        # 1. du -shl0 --files0-from=- 批量获取人类可读大小（NUL 分隔抗换行，-l 保留硬链接条目）
        # 2. LC_ALL=C stat -c '%y' 经 xargs -0 -r 批量获取固定格式修改时间
        # 3. iconv 整批校验 UTF-8；全部合法时走纯 Bash JSON 转义，含非 UTF-8 字节时单次批量调用 python3 解码转义
        shopt -s nullglob
        entries=("${REAL_TARGET_PATH%/}"/*)
        count=${#entries[@]}
        names_ok=1
        du_recs=()
        stat_mtimes=()
        escaped_names=()

        if [ "$count" -gt 0 ]; then
            mapfile -d '' -t du_recs < <(printf '%s\0' "${entries[@]}" | du -shl0 --files0-from=- 2>/dev/null)
            mapfile -t stat_mtimes < <(printf '%s\0' "${entries[@]}" | LC_ALL=C xargs -0 -r stat -c '%y' -- 2>/dev/null)
            if command -v iconv >/dev/null 2>&1; then
                printf '%s\0' "$1" "${entries[@]}" | iconv -f utf-8 -t utf-8 >/dev/null 2>&1 || names_ok=0
            else
                names_ok=0
            fi
        elif [ -n "$1" ]; then
            if command -v iconv >/dev/null 2>&1; then
                printf '%s' "$1" | iconv -f utf-8 -t utf-8 >/dev/null 2>&1 || names_ok=0
            else
                names_ok=0
            fi
        fi

        if [ "$names_ok" -eq 0 ]; then
            mapfile -t escaped_names < <(
                printf '%s\0' "$1" "${entries[@]}" | python3 -c '
import json, os, sys
items = sys.stdin.buffer.read().split(b"\0")[:-1]
for idx, raw in enumerate(items):
    data = raw if idx == 0 else os.path.basename(raw)
    text = None
    for enc in ("utf-8", "gb18030"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = data.decode("utf-8", "replace")
    print(json.dumps(text))
'
            )
            jpath="${escaped_names[0]:-\"\"}"
        elif [[ "$1" == *[[:cntrl:]]* ]]; then
            jpath=$(json_escape "$1")
        else
            jpath=${1//\\/\\\\}
            jpath="\"${jpath//\"/\\\"}\""
        fi

        frags=()
        i=0
        for f in "${entries[@]}"; do
            if [ -d "$f" ]; then jtype="directory"; else jtype="file"; fi
            mtime="${stat_mtimes[i]:-}"
            mtime="${mtime:0:19}"
            du_rec="${du_recs[i]:-}"
            if [ -n "$du_rec" ]; then
                size="${du_rec%%$'\t'*}"
            else
                size="?"
            fi

            if [ "$names_ok" -eq 0 ]; then
                jname="${escaped_names[i+1]}"
            else
                name="${f##*/}"
                if [[ "$name" == *[[:cntrl:]]* ]]; then
                    jname=$(json_escape "$name")
                else
                    jname=${name//\\/\\\\}
                    jname="\"${jname//\"/\\\"}\""
                fi
            fi

            frags+=("{\"name\": $jname, \"size\": \"$size\", \"type\": \"$jtype\", \"mtime\": \"$mtime\"}")
            i=$((i + 1))
        done

        if [ "$count" -gt 0 ]; then
            old_ifs="$IFS"
            IFS=,
            joined="${frags[*]}"
            IFS="$old_ifs"
        else
            joined=""
        fi
        unset frags
        echo "{\"path\": $jpath, \"files\": [$joined], \"success\": true}"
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

        target_dir=$(dirname "$REAL_TARGET_PATH")

        if [ ! -f "$REAL_TARGET_PATH" ]; then
            echo "错误: 文件不存在: '$REAL_TARGET_PATH'" >&2; exit 1
        fi

        output=""
        exit_code=0
        success=false

        case "${REAL_TARGET_PATH,,}" in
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
                output=$(Unzip-Safe "$REAL_TARGET_PATH" "$target_dir" 2>&1)
                exit_code=$?
                if [ "$exit_code" -eq 0 ]; then success=true; fi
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