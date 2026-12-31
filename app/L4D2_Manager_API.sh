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
    if command -v unbuffer >/dev/null 2>&1; then
        unbuffer "$SteamCMDDir/steamcmd.sh" "$@" | sed -u 's/\x1b\[[0-9;]*[a-zA-Z]//g'
    else
        "$SteamCMDDir/steamcmd.sh" "$@" | sed -u 's/\x1b\[[0-9;]*[a-zA-Z]//g'
    fi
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

# 使用 SteamCMD 下载创意工坊物品（复用 Get-SteamCMD 自动安装与 Invoke-SteamCMD 流式清洗）
# 策略: 优先匿名 (anonymous) 登录下载；若失败且已配置 STEAM_USER / STEAM_PASSWORD，则自动回退账户密码登录重试
# 用法: Download-WorkshopItem <workshop_id> <work_dir> [output_file]
function Download-WorkshopItem() {
    local workshop_id="$1"
    local work_dir="$2"
    local output_file="${3:-}"
    local app_id="${L4D2_APP_ID:-550}"

    if [[ ! "$workshop_id" =~ ^[0-9]+$ ]]; then
        echo "错误: 无效的创意工坊 ID '$workshop_id'。" >&2
        return 1
    fi
    if [[ ! "$app_id" =~ ^[0-9]+$ ]]; then
        app_id="550"
    fi
    if [ -z "$work_dir" ]; then
        echo "错误: 缺少创意工坊临时下载目录参数。" >&2
        return 1
    fi

    if ! Get-SteamCMD; then
        return 1
    fi

    local content_dir="$work_dir/steamapps/workshop/content/$app_id/$workshop_id"
    local candidates=()
    local rc=0

    # 1. 优先尝试匿名 (anonymous) 登录下载
    mkdir -p "$work_dir"
    echo "使用匿名 (anonymous) 登录下载创意工坊物品 #$workshop_id ..."
    Invoke-SteamCMD +force_install_dir "$work_dir" +login anonymous +workshop_download_item "$app_id" "$workshop_id" validate +quit
    rc=$?

    if [ -d "$content_dir" ]; then
        mapfile -d '' -t candidates < <(find -P "$content_dir" -type f -size +0c -print0 2>/dev/null | LC_ALL=C sort -z)
    fi

    # 2. 若匿名未获取到有效文件，且已配置有效 Steam 账户，则清理目录后回退为账户登录重试
    if [ "${#candidates[@]}" -eq 0 ]; then
        local steam_user="${STEAM_USER:-}"
        steam_user="${steam_user#"${steam_user%%[![:space:]]*}"}"
        steam_user="${steam_user%"${steam_user##*[![:space:]]}"}"
        local steam_password="${STEAM_PASSWORD:-}"

        if [ -n "$steam_user" ] && [ "${steam_user,,}" != "anonymous" ] && [ -n "$steam_password" ]; then
            echo "匿名下载工坊物品 #$workshop_id 失败 (退出码: $rc)，回退使用账户 $steam_user 重试..."
            rm -rf -- "$work_dir"
            mkdir -p "$work_dir"
            Invoke-SteamCMD +force_install_dir "$work_dir" +login "$steam_user" "$steam_password" +workshop_download_item "$app_id" "$workshop_id" validate +quit
            rc=$?

            candidates=()
            if [ -d "$content_dir" ]; then
                mapfile -d '' -t candidates < <(find -P "$content_dir" -type f -size +0c -print0 2>/dev/null | LC_ALL=C sort -z)
            fi

            if [ "${#candidates[@]}" -eq 0 ]; then
                rm -rf -- "$work_dir"
                echo "匿名及账户 ($steam_user) 下载工坊物品 #$workshop_id 均失败 (退出码: $rc)。请检查账户密码、是否开启 Steam 令牌或是否拥有 L4D2。" >&2
                return $((rc != 0 ? rc : 1))
            fi
        else
            rm -rf -- "$work_dir"
            echo "匿名下载工坊物品 #$workshop_id 失败 (退出码: $rc)，且未配置 Steam 账户。请在「系统设置 -> 部署与下载」中配置拥有 L4D2 的无令牌 Steam 账户后重试。" >&2
            return $((rc != 0 ? rc : 1))
        fi
    fi

    # 优先选取 .vpk 或魔数匹配的地图/压缩包文件（VPK / ZIP / RAR / 7z）
    local chosen="${candidates[0]}"
    local cand magic_hex
    for cand in "${candidates[@]}"; do
        if [[ "${cand,,}" == *.vpk ]]; then
            chosen="$cand"
            break
        fi
        magic_hex=$(LC_ALL=C od -An -tx1 -N6 -- "$cand" 2>/dev/null | tr -d ' \n')
        case "$magic_hex" in
            3412aa55*|504b0304*|504b0506*|504b0708*|526172211a07*|377abcaf271c*)
                chosen="$cand"
                break
                ;;
        esac
    done

    if [ -n "$output_file" ]; then
        mkdir -p "$(dirname "$output_file")"
        if ! mv -f -- "$chosen" "$output_file"; then
            rm -rf -- "$work_dir"
            echo "错误: 移动下载完成的工坊文件失败。" >&2
            return 1
        fi
        rm -rf -- "$work_dir"
        echo "$output_file"
    else
        echo "$chosen"
    fi
    return 0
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

json_quote_utf8() {
    local s="$1"
    if [[ "$s" == *[[:cntrl:]]* ]]; then
        json_escape "$s"
    else
        s=${s//\\/\\\\}
        s=${s//\"/\\\"}
        printf '"%s"' "$s"
    fi
}

# 安全解压 zip（统一供文件管理与地图管理复用）：
# - 对无 UTF-8 标志的条目按 CP437 还原原始字节并尝试 UTF-8 / GB18030 解码；
# - 拒绝空字节、绝对路径、盘符路径、.. 路径穿越、越界写入以及超大解压炸弹（10000 条目 / 32 GiB）；
# - 默认模式 (vpk_only=0): 解压全部普通条目并保留目录结构与 Unix 可执行位，遇到危险条目或符号链接记为失败；
# - 地图提取模式 (vpk_only=1): 跳过符号链接与非 .vpk 条目，将 .vpk 安全提取至 <目标目录>/<序号>/<文件名>。
# 用法: Unzip-Safe <zip文件> <目标目录> [vpk_only:0|1]
function Unzip-Safe() {
    python3 - "$1" "$2" "${3:-0}" <<'PYEOF'
import os, re, shutil, stat, sys, zipfile, zlib

MAX_ARCHIVE_ENTRIES = 10000
MAX_ARCHIVE_UNCOMPRESSED_BYTES = 32 * 1024 * 1024 * 1024

zip_path, dest = sys.argv[1], sys.argv[2]
vpk_only = sys.argv[3] == "1"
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

def sanitize_vpk_name(raw_name):
    base = raw_name.replace("\\", "/").split("/")[-1].strip()
    base = re.sub(r"[\x00-\x1f\x7f]", "", base)
    base = re.sub(r'[<>:"/|?*]+', "_", base).strip(" .")
    if not base or base in (".", ".."):
        return "map_addon.vpk"
    if len(base) > 180:
        stem, ext = os.path.splitext(base)
        base = stem[:180 - len(ext)] + ext
    return base

def is_within_dest(path):
    try:
        return os.path.commonpath([dest, os.path.realpath(path)]) == dest
    except ValueError:
        return False

try:
    zf = zipfile.ZipFile(zip_path, "r")
except (zipfile.BadZipFile, OSError) as e:
    msg = ("无法读取 ZIP 压缩包: %s" if vpk_only else "错误: 无法读取 zip 文件: %s") % e
    print(msg, file=sys.stderr)
    sys.exit(1)

failed = 0
total_uncompressed = 0
total_written = 0

with zf:
    infos = zf.infolist()
    if len(infos) > MAX_ARCHIVE_ENTRIES:
        print("压缩包条目数量过多（超过 %d 项）" % MAX_ARCHIVE_ENTRIES, file=sys.stderr)
        sys.exit(1)

    for idx, info in enumerate(infos):
        raw_name = entry_name(info)
        if "\x00" in raw_name:
            if vpk_only:
                print("压缩包包含非法空字节路径条目", file=sys.stderr)
                sys.exit(1)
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
            if vpk_only:
                print("压缩包包含危险越界路径: %s" % norm_name, file=sys.stderr)
                sys.exit(1)
            print("跳过危险路径条目: %s" % norm_name, file=sys.stderr)
            failed += 1
            continue

        unix_mode = info.external_attr >> 16
        if info.create_system == 3 and stat.S_ISLNK(unix_mode):
            if vpk_only:
                continue
            print("跳过符号链接条目: %s" % norm_name, file=sys.stderr)
            failed += 1
            continue

        parts = [p for p in raw_parts if p not in ("", ".")]
        if not parts:
            if not is_dir and not vpk_only:
                print("跳过异常空名条目: %r" % info.orig_filename, file=sys.stderr)
                failed += 1
            continue

        if vpk_only:
            if is_dir or not parts[-1].lower().endswith(".vpk"):
                continue
            target = os.path.join(dest, "%04d" % idx, sanitize_vpk_name(parts[-1]))
        else:
            target = os.path.join(dest, *parts)

        parent = os.path.dirname(target)
        if not is_within_dest(parent) or (not is_dir and not is_within_dest(target)):
            if vpk_only:
                print("压缩包路径校验失败: %s" % norm_name, file=sys.stderr)
                sys.exit(1)
            print("跳过越界路径条目: %s" % norm_name, file=sys.stderr)
            failed += 1
            continue

        if is_dir:
            try:
                os.makedirs(target, exist_ok=True)
            except OSError as e:
                print("创建目录失败 %s: %s" % (norm_name, e), file=sys.stderr)
                failed += 1
            continue

        total_uncompressed += max(0, int(info.file_size or 0))
        if total_uncompressed > MAX_ARCHIVE_UNCOMPRESSED_BYTES:
            print("压缩包解压后体积超出安全上限", file=sys.stderr)
            sys.exit(1)

        try:
            os.makedirs(parent, exist_ok=True)
            if os.path.islink(target):
                os.unlink(target)
            with zf.open(info, "r") as src, open(target, "wb") as out:
                entry_written = 0
                while True:
                    buf = src.read(1024 * 1024)
                    if not buf:
                        break
                    n = len(buf)
                    entry_written += n
                    total_written += n
                    if entry_written > MAX_ARCHIVE_UNCOMPRESSED_BYTES or total_written > MAX_ARCHIVE_UNCOMPRESSED_BYTES:
                        print("单个压缩条目体积超出安全上限", file=sys.stderr)
                        sys.exit(1)
                    out.write(buf)
            if not vpk_only and info.create_system == 3:
                perm = unix_mode & 0o777
                if perm & 0o111:
                    os.chmod(target, (perm & 0o755) | 0o600)
        except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError, zlib.error) as e:
            if vpk_only:
                print("解压条目 '%s' 失败（可能受密码保护或已损坏）: %s" % (parts[-1], e), file=sys.stderr)
                sys.exit(1)
            print("解压条目失败 %s: %s" % (norm_name, e), file=sys.stderr)
            failed += 1

if failed:
    sys.exit(1)
PYEOF
}

function Find-7zBinary() {
    local cand
    for cand in 7zz 7zzs 7z 7za 7zr; do
        if command -v "$cand" >/dev/null 2>&1; then
            command -v "$cand"
            return 0
        fi
    done
    return 1
}

# 遍历目录并跳过一切符号链接，仅收集位于目标根目录内的普通 .vpk 文件
function Collect-RegularVpks() {
    local extract_dir="$1"
    COLLECTED_VPKS=()
    [ -d "$extract_dir" ] || return 0

    local real_root
    real_root=$(realpath -m "$extract_dir")
    local raw_files=()
    mapfile -d '' -t raw_files < <(find -P "$real_root" -type f -iname '*.vpk' -print0 2>/dev/null | LC_ALL=C sort -z)

    local fp real_fp
    for fp in "${raw_files[@]}"; do
        [ -L "$fp" ] && continue
        real_fp=$(realpath -m "$fp")
        if [[ "$real_fp" == "$real_root/"* ]]; then
            COLLECTED_VPKS+=("$real_fp")
        fi
    done
    return 0
}

# 统一安全解压 .7z（返回码 4 表示缺少解压工具，1 表示解压失败）
function Extract-7z-Safe() {
    local archive_path="$1"
    local dest_dir="$2"
    local vpk_only="${3:-0}"

    local bin_7z
    if ! bin_7z=$(Find-7zBinary); then
        echo "系统未安装 7-Zip 解压工具 (7zz / 7z)，无法解压 .7z 文件" >&2
        return 4
    fi

    mkdir -p "$dest_dir"
    local out rc
    out=$("$bin_7z" x -y "-o$dest_dir" -- "$archive_path" 2>&1)
    rc=$?

    if [ "$vpk_only" = "1" ]; then
        Collect-RegularVpks "$dest_dir"
        if [ "$rc" -ne 0 ] && [ "${#COLLECTED_VPKS[@]}" -eq 0 ]; then
            local detail="${out#"${out%%[![:space:]]*}"}"
            detail="${detail%"${detail##*[![:space:]]}"}"
            detail="${detail:0:240}"
            echo "解压 .7z 压缩包失败: ${detail:-退出码 $rc}" >&2
            return 1
        fi
        return 0
    fi

    if [ "$rc" -ne 0 ]; then
        echo "${out:-退出码 $rc}" >&2
        return 1
    fi
    return 0
}

# 统一安全解压 .rar（使用官方 7-Zip 的 7zz/7z，失败或缺失时回退 unar）
function Extract-Rar-Safe() {
    local archive_path="$1"
    local dest_dir="$2"
    local vpk_only="${3:-0}"

    local bin_7z="" unar_bin=""
    bin_7z=$(Find-7zBinary || true)
    unar_bin=$(command -v unar 2>/dev/null || true)

    if [ -z "$bin_7z" ] && [ -z "$unar_bin" ]; then
        echo "系统未安装 7-Zip 解压工具 (7zz / 7z)，无法解压 .rar 文件" >&2
        return 4
    fi

    mkdir -p "$dest_dir"
    local errors=() out rc

    if [ -n "$bin_7z" ]; then
        out=$("$bin_7z" x -y "-o$dest_dir" -- "$archive_path" 2>&1)
        rc=$?
        if [ "$rc" -eq 0 ]; then
            [ "$vpk_only" = "1" ] && Collect-RegularVpks "$dest_dir"
            return 0
        fi
        [ -n "$out" ] && errors+=("${out:0:160}")
    fi

    if [ -n "$unar_bin" ]; then
        out=$("$unar_bin" -force-overwrite -output-directory "$dest_dir" -- "$archive_path" 2>&1)
        rc=$?
        if [ "$rc" -eq 0 ]; then
            [ "$vpk_only" = "1" ] && Collect-RegularVpks "$dest_dir"
            return 0
        fi
        [ -n "$out" ] && errors+=("${out:0:160}")
    fi

    if [ "$vpk_only" = "1" ]; then
        Collect-RegularVpks "$dest_dir"
        if [ "${#COLLECTED_VPKS[@]}" -gt 0 ]; then
            return 0
        fi
    fi

    local joined_err="" e
    for e in "${errors[@]}"; do
        e="${e#"${e%%[![:space:]]*}"}"
        e="${e%"${e##*[![:space:]]}"}"
        [ -z "$e" ] && continue
        if [ -n "$joined_err" ]; then
            joined_err+=" | $e"
        else
            joined_err="$e"
        fi
    done
    echo "解压 .rar 压缩包失败: ${joined_err:-格式不受支持或文件已损坏}" >&2
    return 1
}

# --- 本地地图管理辅助函数 ---

# 严格校验 addons 目录下的 .vpk 相对路径：
# 拒绝越界路径、控制字符、隐藏目录、受保护插件平台目录、符号链接与非 .vpk 文件
function Resolve-AddonVpkPath() {
    local raw="$1"
    RESOLVE_NORM_REL=""
    RESOLVE_REAL_ADDONS=""
    RESOLVE_REAL_TARGET=""
    RESOLVE_ERR=""

    local norm="${raw//\\//}"
    norm="${norm#"${norm%%[![:space:]]*}"}"
    norm="${norm%"${norm##*[![:space:]]}"}"
    while [[ "$norm" == ./* ]]; do
        norm="${norm:2}"
    done

    if [ -z "$norm" ] || [[ "$norm" == /* ]] || [[ "$norm" == *[[:cntrl:]]* ]]; then
        RESOLVE_ERR="地图文件路径无效"
        return 1
    fi

    local raw_parts=()
    IFS='/' read -r -a raw_parts <<< "$norm"
    local parts=()
    local p
    for p in "${raw_parts[@]}"; do
        [ -n "$p" ] && parts+=("$p")
    done

    local part_count=${#parts[@]}
    if [ "$part_count" -eq 0 ]; then
        RESOLVE_ERR="地图文件路径包含非法目录段"
        return 1
    fi

    for p in "${parts[@]}"; do
        if [ "$p" = "." ] || [ "$p" = ".." ] || [[ "$p" == .* ]]; then
            RESOLVE_ERR="地图文件路径包含非法目录段"
            return 1
        fi
    done

    case "${parts[0],,}" in
        sourcemod|metamod|stripper|tickrate_enabler)
            RESOLVE_ERR="不允许操作受保护的插件平台目录"
            return 1
            ;;
    esac

    local last_part="${parts[$((part_count - 1))]}"
    if [[ "${last_part,,}" != *.vpk ]]; then
        RESOLVE_ERR="仅允许操作 .vpk 地图文件"
        return 1
    fi

    local addons_dir="$L4d2Dir/addons"
    local real_addons
    real_addons=$(realpath -m "$addons_dir")

    local cur="$real_addons"
    local seg
    for seg in "${parts[@]}"; do
        local cand="$cur/$seg"
        if [ -L "$cand" ]; then
            RESOLVE_ERR="拒绝操作符号链接文件或目录"
            return 1
        fi
        cur="$cand"
    done

    local real_target
    real_target=$(realpath -m "$cur")
    if [ "$real_target" = "$real_addons" ] || [[ "$real_target" != "$real_addons/"* ]]; then
        RESOLVE_ERR="地图文件路径越界"
        return 1
    fi

    local joined="" idx
    for ((idx = 0; idx < part_count; idx++)); do
        [ "$idx" -gt 0 ] && joined+="/"
        joined+="${parts[idx]}"
    done

    RESOLVE_NORM_REL="$joined"
    RESOLVE_REAL_ADDONS="$real_addons"
    RESOLVE_REAL_TARGET="$real_target"
    return 0
}

# 若目标为 *_dir.vpk，查找同目录下的 *_000.vpk 等多卷数据文件
function Find-CompanionVolumes() {
    local vpk_abs_path="$1"
    COMPANION_PATHS=()
    COMPANION_VOLS=()

    local parent_dir fname
    parent_dir=$(dirname "$vpk_abs_path")
    fname=$(basename "$vpk_abs_path")

    if [[ ! "$fname" =~ ^(.+)_[dD][iI][rR]\.[vV][pP][kK]$ ]]; then
        return 0
    fi
    local prefix_low="${BASH_REMATCH[1],,}"

    [ -d "$parent_dir" ] || return 0

    local nullglob_was_set=0
    shopt -q nullglob && nullglob_was_set=1
    shopt -s nullglob
    local entries=("$parent_dir"/*)
    [ "$nullglob_was_set" -eq 0 ] && shopt -u nullglob

    local sorted_entries=()
    if [ "${#entries[@]}" -gt 0 ]; then
        mapfile -d '' -t sorted_entries < <(printf '%s\0' "${entries[@]}" | LC_ALL=C sort -z)
    fi

    local full entry
    for full in "${sorted_entries[@]}"; do
        if [ -L "$full" ] || [ ! -f "$full" ]; then
            continue
        fi
        entry=$(basename "$full")
        if [[ "$entry" =~ ^(.+)_([0-9]{3})\.[vV][pP][kK]$ ]]; then
            if [ "${BASH_REMATCH[1],,}" = "$prefix_low" ]; then
                COMPANION_PATHS+=("$full")
                COMPANION_VOLS+=("${BASH_REMATCH[2]}")
            fi
        fi
    done
    return 0
}

# 重命名本地地图（支持单卷 .vpk、多卷 *_dir.vpk + *_NNN.vpk 同步重命名及大小写原地重命名）
# 退出码约定: 0=成功(stdout JSON), 1=参数错误(ValueError), 2=文件不存在(FileNotFoundError), 3=目标已存在(FileExistsError)
function Rename-AddonMap() {
    local rel_path="$1"
    local new_name_raw="$2"

    if ! Resolve-AddonVpkPath "$rel_path"; then
        echo "$RESOLVE_ERR" >&2
        return 1
    fi

    local norm_rel="$RESOLVE_NORM_REL"
    local real_source="$RESOLVE_REAL_TARGET"
    if [ ! -f "$real_source" ]; then
        echo "地图文件不存在: $norm_rel" >&2
        return 2
    fi

    local cleaned="$new_name_raw"
    cleaned="${cleaned#"${cleaned%%[![:space:]]*}"}"
    cleaned="${cleaned%"${cleaned##*[![:space:]]}"}"
    if [ -z "$cleaned" ]; then
        echo "新名称不能为空" >&2
        return 1
    fi
    if [ "$cleaned" = "." ] || [ "$cleaned" = ".." ] \
       || [[ "$cleaned" == *"/"* || "$cleaned" == *"\\"* || "$cleaned" == *[[:cntrl:]]* || "$cleaned" == .* ]]; then
        echo "新名称包含非法字符或路径分隔符" >&2
        return 1
    fi
    if [[ "$cleaned" == *[\<\>:\"\|\?\*]* ]]; then
        echo "新名称包含文件系统保留字符" >&2
        return 1
    fi

    local parent_dir old_fname subdir
    parent_dir=$(dirname "$real_source")
    old_fname=$(basename "$real_source")
    subdir=$(dirname "$norm_rel")

    Find-CompanionVolumes "$real_source"
    local comp_count=${#COMPANION_PATHS[@]}

    # 多卷 *_dir.vpk 同步重命名所有关联分卷
    if [[ "$old_fname" =~ ^(.+)_[dD][iI][rR]\.[vV][pP][kK]$ ]] && [ "$comp_count" -gt 0 ]; then
        local new_prefix=""
        if [[ "$cleaned" =~ ^(.+)_[dD][iI][rR]\.[vV][pP][kK]$ ]]; then
            new_prefix="${BASH_REMATCH[1]}"
        elif [[ "${cleaned,,}" == *.vpk ]]; then
            new_prefix="${cleaned:0:${#cleaned}-4}"
        else
            new_prefix="$cleaned"
        fi
        new_prefix="${new_prefix#"${new_prefix%%[![:space:]]*}"}"
        new_prefix="${new_prefix%"${new_prefix##*[![:space:]]}"}"
        if [ -z "$new_prefix" ] || [ "$new_prefix" = "." ] || [ "$new_prefix" = ".." ] || [[ "$new_prefix" == .* ]]; then
            echo "新名称无效" >&2
            return 1
        fi

        local new_dir_fname="${new_prefix}_dir.vpk"
        local src_list=("$real_source")
        local dst_list=("$parent_dir/$new_dir_fname")
        declare -A source_set=()
        source_set["$real_source"]=1

        local idx
        for ((idx = 0; idx < comp_count; idx++)); do
            local comp_abs="${COMPANION_PATHS[idx]}"
            local vol_num="${COMPANION_VOLS[idx]}"
            source_set["$comp_abs"]=1
            src_list+=("$comp_abs")
            dst_list+=("$parent_dir/${new_prefix}_${vol_num}.vpk")
        done

        for ((idx = 0; idx < ${#dst_list[@]}; idx++)); do
            local dst_p="${dst_list[idx]}"
            if [ -z "${source_set[$dst_p]:-}" ] && { [ -e "$dst_p" ] || [ -L "$dst_p" ]; }; then
                echo "目标名称已存在: $(basename "$dst_p")" >&2
                return 3
            fi
        done

        # 通过临时中间名执行两阶段重命名，兼容仅大小写变更场景并支持异常回滚
        local tag="$$_${RANDOM}"
        local staged_origs=() staged_tmps=() staged_dsts=()
        for ((idx = 0; idx < ${#src_list[@]}; idx++)); do
            local src_p="${src_list[idx]}"
            local dst_p="${dst_list[idx]}"
            local tmp_p="${src_p}.renaming.${tag}"
            if ! mv -- "$src_p" "$tmp_p"; then
                local r_idx
                for ((r_idx = 0; r_idx < ${#staged_tmps[@]}; r_idx++)); do
                    mv -- "${staged_tmps[r_idx]}" "${staged_origs[r_idx]}" 2>/dev/null || true
                done
                echo "重命名分卷失败: $(basename "$src_p")" >&2
                return 5
            fi
            staged_origs+=("$src_p")
            staged_tmps+=("$tmp_p")
            staged_dsts+=("$dst_p")
        done

        for ((idx = 0; idx < ${#staged_tmps[@]}; idx++)); do
            if ! mv -- "${staged_tmps[idx]}" "${staged_dsts[idx]}"; then
                echo "重命名分卷失败: $(basename "${staged_dsts[idx]}")" >&2
                return 5
            fi
        done

        local new_rel="$new_dir_fname"
        [ "$subdir" != "." ] && new_rel="$subdir/$new_dir_fname"
        printf '{"old_path": %s, "new_path": %s, "new_name": %s, "renamed_volumes": %d}\n' \
            "$(json_quote_utf8 "$norm_rel")" \
            "$(json_quote_utf8 "$new_rel")" \
            "$(json_quote_utf8 "$new_dir_fname")" \
            "${#src_list[@]}"
        return 0
    fi

    # 单文件 .vpk 重命名（若未填写 .vpk 后缀则自动补全）
    local target_fname="$cleaned"
    if [[ "${target_fname,,}" != *.vpk ]]; then
        target_fname="${cleaned}.vpk"
    fi
    if [ "${target_fname,,}" = ".vpk" ] || [[ "$target_fname" == .* ]]; then
        echo "新名称无效" >&2
        return 1
    fi
    if [ "$target_fname" = "$old_fname" ]; then
        printf '{"old_path": %s, "new_path": %s, "new_name": %s, "renamed_volumes": 1}\n' \
            "$(json_quote_utf8 "$norm_rel")" \
            "$(json_quote_utf8 "$norm_rel")" \
            "$(json_quote_utf8 "$target_fname")"
        return 0
    fi

    local dest_abs="$parent_dir/$target_fname"
    local same_inode=false
    if [ -e "$dest_abs" ] || [ -L "$dest_abs" ]; then
        if [ ! -L "$dest_abs" ] && [ "$real_source" -ef "$dest_abs" ]; then
            same_inode=true
        else
            echo "已存在同名地图文件: $target_fname" >&2
            return 3
        fi
    fi

    if [ "$same_inode" = true ]; then
        local tmp_abs="${real_source}.renaming.$$_${RANDOM}"
        if ! mv -- "$real_source" "$tmp_abs" || ! mv -- "$tmp_abs" "$dest_abs"; then
            [ -e "$tmp_abs" ] && mv -- "$tmp_abs" "$real_source" 2>/dev/null || true
            echo "重命名地图文件失败: $target_fname" >&2
            return 5
        fi
    else
        if ! mv -- "$real_source" "$dest_abs"; then
            echo "重命名地图文件失败: $target_fname" >&2
            return 5
        fi
    fi

    local new_rel="$target_fname"
    [ "$subdir" != "." ] && new_rel="$subdir/$target_fname"
    printf '{"old_path": %s, "new_path": %s, "new_name": %s, "renamed_volumes": 1}\n' \
        "$(json_quote_utf8 "$norm_rel")" \
        "$(json_quote_utf8 "$new_rel")" \
        "$(json_quote_utf8 "$target_fname")"
    return 0
}

# 单删/批量删除本地地图（自动删除关联 *_NNN.vpk 分卷并清理空子目录，保留 addons 根目录）
function Delete-AddonMaps() {
    if [ "$#" -eq 0 ]; then
        echo "请至少选择一个要删除的地图文件" >&2
        return 1
    fi

    local deleted_jsons=()
    local failed_jsons=()
    local freed_bytes=0
    declare -A seen_keys=()

    local raw_p key_raw
    for raw_p in "$@"; do
        key_raw="${raw_p#"${raw_p%%[![:space:]]*}"}"
        key_raw="${key_raw%"${key_raw##*[![:space:]]}"}"
        [ -z "$key_raw" ] && continue
        [ -n "${seen_keys[$key_raw]:-}" ] && continue
        seen_keys["$key_raw"]=1

        if ! Resolve-AddonVpkPath "$key_raw"; then
            failed_jsons+=("{\"path\": $(json_quote_utf8 "$key_raw"), \"error\": $(json_quote_utf8 "$RESOLVE_ERR")}")
            continue
        fi

        local norm_rel="$RESOLVE_NORM_REL"
        local real_addons="$RESOLVE_REAL_ADDONS"
        local real_target="$RESOLVE_REAL_TARGET"

        if [ ! -f "$real_target" ]; then
            failed_jsons+=("{\"path\": $(json_quote_utf8 "$norm_rel"), \"error\": \"地图文件不存在\"}")
            continue
        fi

        Find-CompanionVolumes "$real_target"
        local targets=("$real_target" "${COMPANION_PATHS[@]}")
        local item_bytes=0
        local rm_err=""
        local tp fsize

        for tp in "${targets[@]}"; do
            fsize=$(LC_ALL=C stat -c '%s' -- "$tp" 2>/dev/null || echo 0)
            if ! rm -f -- "$tp" 2>/dev/null; then
                rm_err="删除文件失败: $(basename "$tp")"
                break
            fi
            item_bytes=$((item_bytes + fsize))
        done

        if [ -n "$rm_err" ]; then
            failed_jsons+=("{\"path\": $(json_quote_utf8 "$norm_rel"), \"error\": $(json_quote_utf8 "$rm_err")}")
            continue
        fi

        freed_bytes=$((freed_bytes + item_bytes))
        deleted_jsons+=("$(json_quote_utf8 "$norm_rel")")

        # 若位于 addons 子目录且子目录已空，安全向上清理空子目录（保留 addons 根目录本身）
        local parent_dir real_parent
        parent_dir=$(dirname "$real_target")
        while [ -n "$parent_dir" ]; do
            real_parent=$(realpath -m "$parent_dir")
            if [ "$real_parent" = "$real_addons" ] || [[ "$real_parent" != "$real_addons/"* ]]; then
                break
            fi
            if rmdir -- "$parent_dir" 2>/dev/null; then
                parent_dir=$(dirname "$parent_dir")
            else
                break
            fi
        done
    done

    local old_ifs="$IFS"
    IFS=,
    local joined_deleted="${deleted_jsons[*]}"
    local joined_failed="${failed_jsons[*]}"
    IFS="$old_ifs"

    printf '{"deleted": [%s], "failed": [%s], "freed_bytes": %s}\n' \
        "$joined_deleted" \
        "$joined_failed" \
        "$freed_bytes"
    return 0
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
                case "$size" in
                    *[Kk]) size="${size%?} KB" ;;
                    *[Mm]) size="${size%?} MB" ;;
                    *[Gg]) size="${size%?} GB" ;;
                    *[Tt]) size="${size%?} TB" ;;
                    *[0-9]) size="${size} B" ;;
                esac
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
                output=$(Unzip-Safe "$REAL_TARGET_PATH" "$target_dir" 0 2>&1)
                exit_code=$?
                if [ "$exit_code" -eq 0 ]; then success=true; fi
                ;;
            *.rar)
                output=$(Extract-Rar-Safe "$REAL_TARGET_PATH" "$target_dir" 0 2>&1)
                exit_code=$?
                if [ "$exit_code" -eq 0 ]; then success=true; fi
                ;;
            *.7z)
                output=$(Extract-7z-Safe "$REAL_TARGET_PATH" "$target_dir" 0 2>&1)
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

    # --- 地图管理与工坊/压缩包指令 ---
    rename_map)
        Rename-AddonMap "$1" "$2"
        exit $?
        ;;

    delete_maps)
        Delete-AddonMaps "$@"
        exit $?
        ;;

    download_workshop_item)
        Download-WorkshopItem "$1" "$2" "${3:-}"
        exit $?
        ;;

    extract_map_archive)
        fmt="${1,,}"
        archive_path="$2"
        dest_dir="$3"

        if [ -z "$archive_path" ] || [ ! -f "$archive_path" ]; then
            echo "压缩包文件不存在: $archive_path" >&2
            exit 1
        fi
        if [ -z "$dest_dir" ]; then
            echo "缺少解压目标目录" >&2
            exit 1
        fi

        case "$fmt" in
            zip|.zip)
                Unzip-Safe "$archive_path" "$dest_dir" 1 || exit $?
                ;;
            7z|.7z)
                Extract-7z-Safe "$archive_path" "$dest_dir" 1 || exit $?
                ;;
            rar|.rar)
                Extract-Rar-Safe "$archive_path" "$dest_dir" 1 || exit $?
                ;;
            *)
                echo "不支持的压缩格式: $1" >&2
                exit 1
                ;;
        esac

        Collect-RegularVpks "$dest_dir"
        vpk_jsons=()
        for vp in "${COLLECTED_VPKS[@]}"; do
            vpk_jsons+=("$(json_quote_utf8 "$vp")")
        done
        old_ifs="$IFS"
        IFS=,
        joined_vpks="${vpk_jsons[*]}"
        IFS="$old_ifs"
        printf '{"vpks": [%s]}\n' "$joined_vpks"
        ;;
    *)
        echo "错误: 未知的 API Action: $ACTION" >&2
        exit 1
        ;;
esac