# L4D2 管理面板

一个现代化、响应式的 Left 4 Dead 2 服务器可视化管理面板。它通过一个简洁的 Web 界面，覆盖服务端部署、实例管理、地图管理与插件安装等核心场景，专为服主设计。

仪表盘界面截图：

![仪表盘界面截图](https://github.com/user-attachments/assets/2ec3a8d4-ffa1-4763-b8d6-34d8d96a6146)

## ✨ 功能特性

- **仪表盘概览**: 实时查看服务器核心状态，包括服务端文件部署状态、插件平台安装状态、运行中的实例数量与已安装插件总数，支持快捷启停实例。
- **一键部署与多源下载策略**:
  - 通过网页直接调用 SteamCMD 部署或更新求生之路 2 服务端，并实时推送部署日志流。
  - 支持 **四步混合平台下载（匿名模式）** 与 **标准下载** 两种部署模式切换，有效规避 Linux 匿名直拉缺文件或失败问题。
  - 内置 SteamCMD 多下载源自动回退（SteamChina 国内 CDN / 官方源 / GitHub 代理），支持在面板中自定义新增、排序与启停下载源，并可在线配置面板级 Steam 账户。
- **多实例管理与实时控制台**:
  - 在 Web 面板动态创建、编辑、删除与控制多个服务器实例。
  - **实时终端**: 基于原生伪终端（PTY）与内存环形缓冲，毫秒级推送控制台输出，支持在线下发控制台指令与历史日志回溯。
  - **在线玩家与权限管理**: 融合 Source Engine 原生 UDP `A2S` 协议查询与 `status` 指令解析，实时展示在线玩家、SteamID、延迟与连接时长；支持在线踢出、封禁/解封（联动 `banned_user.cfg`）及可视化增删 SourceMod 管理员（联动 `admins_simple.ini`）。
  - **一键切图与快捷配置**: 自动聚合官方与已安装三方战役章节供一键切图，并支持在线浏览与编辑 `server.cfg`、`autoexec.cfg`、`admins_simple.ini` 等常用服务端配置文件。
- **地图管理**:
  - 自动扫描本地三方 `.vpk` 地图包并解析战役、章节及支持模式信息，支持查看详情、占用空间、操作动态、重命名与批量删除（含分卷 VPK 联动与空子目录自动清理）。
  - 支持本地拖拽与分片断点续传（`.vpk` / `.zip` / `.rar` / `.7z`），内置安全解压并自动提取 `.vpk`。
  - 支持 Steam 创意工坊（单物品 / 合集）与 HTTP(S) 直链解析预览，提供后台并发下载任务队列（支持匿名优先 + Steam 账户自动回退、取消、重试与记录清理）。
- **服务器文件管理**:
  - 在线浏览服务端目录、可用插件源目录与平台安装包目录。
  - 支持文件/文件夹批量上传、新建目录、重命名、移动、多选删除、文本文件在线编辑及压缩包安全解压。
- **插件与插件平台管理**:
  - 自动识别安装包目录中的 `sourcemod` 与 `mmsource` 压缩包，一键安装或更新插件平台。
  - 自动扫描可用插件并区分“可安装”与“已安装”列表，基于安装回执（Receipts）机制记录文件清单，支持批量安装与无残留卸载。
- **个性化界面与多语言**:
  - 支持 **双导航模式** 无缝切换（顶部全局导航栏模式 / 仪表盘卡片导航模式）。
  - 内置 **简体中文 / English** 双语国际化（i18n）切换，首屏防闪烁渲染。
- **结构化操作审计日志**:
  - 详细记录所有面板操作，包括登录尝试、API 调用、脚本执行等。支持按类型过滤、导出和清空日志。
- **容器化部署**:
  - 提供 `Dockerfile` 和 `docker-compose.yml`，实现与宿主机环境的隔离，简化部署流程。

## 🚀 快速启动

### Docker Compose（推荐）

使用 Docker Compose 是最推荐的运行方式，它能自动处理所有依赖和配置。

#### 前置条件

- [Docker](https://www.docker.com/) 和 [Docker Compose](https://docs.docker.com/compose/)
- Git

#### 部署步骤

1. **克隆项目仓库**

   ```bash
   git clone https://github.com/Q1en/L4D2-Manager-Panel.git
   cd L4D2-Manager-Panel
   ```

2. **创建挂载目录**
   面板将服务端文件与 SteamCMD 持久化在宿主机目录中，防止容器重建时数据丢失：

   ```bash
   mkdir -p /home/steam/l4d2server
   mkdir -p /home/steam/steamcmd
   ```

   > **注意**: 若使用其他路径，请同步修改 `docker-compose.yml` 中的 `volumes` 映射配置。

3. **配置端口与环境变量**
   打开 `docker-compose.yml`，按需调整 `ports` 与 `environment`：

   - **端口映射 (`ports`)**:
     - Web 管理面板容器内部监听 `8080` 端口（默认映射为 `<宿主机端口>:8080`，请以 `docker-compose.yml` 中的实际映射端口为准）。
     - 游戏服务器默认开放 `27015:27015/udp`；若计划运行多个实例（如 `27016`、`27017`），请同步追加对应的 UDP 端口映射。
   - **环境变量 (`environment`)**:
     - `PANEL_USER`: 面板管理员登录用户名（默认 `admin`）。
     - `PANEL_PASSWORD`: 面板管理员登录密码（**部署前请务必修改为强密码**）。
     - `STEAM_USER` / `STEAM_PASSWORD` *(可选)*: 用于 SteamCMD 登录的 Steam 账号与密码（建议使用小号）。
     - `SECRET_KEY` *(可选)*: Web 会话签名密钥（未设置时容器启动自动随机生成）。
     - `TZ`: 容器时区，例如 `Asia/Shanghai`。

4. **构建并启动容器**

   ```bash
   docker compose up --build -d
   ```

5. **访问面板**
   启动成功后，在浏览器访问 `http://<你的服务器IP>:<宿主机映射端口>`（例如 `8080`，对应 `docker-compose.yml` 中映射到容器 `8080` 的宿主机端口）即可登录管理面板。

### 源码启动

在 Linux 环境下可直接通过源码启动服务。

#### 前置条件

- Python 3.12+
- Git

#### 部署步骤

1. **克隆项目仓库**

   ```bash
   git clone https://github.com/Q1en/L4D2-Manager-Panel.git
   cd L4D2-Manager-Panel
   ```

2. **安装系统依赖**（以 Debian / Ubuntu 为例）

   ```bash
   sudo dpkg --add-architecture i386
   sudo apt-get update
   sudo apt-get install -y \
     bash rsync wget tar ca-certificates sudo expect lib32gcc-s1 \
     python3 python3-pip python3-venv
   ```

   - `lib32gcc-s1`（配合 `i386` 架构）: SteamCMD 与 `srcds_linux` 所需的 32 位运行库。
   - `expect`: 提供 `unbuffer`，用于实时流式输出 SteamCMD 部署日志。
   - `rsync`、`wget`、`tar`、`ca-certificates`: 供管理脚本下载、解压与安装插件使用。

3. **安装 7-Zip (`7zz` / `7z`)**（用于 `.7z` / `.rar` 地图与压缩包解压）

   ```bash
   ARCH="$(dpkg --print-architecture)"
   case "$ARCH" in
     amd64) SZ_ARCH="x64" ;;
     arm64) SZ_ARCH="arm64" ;;
     i386)  SZ_ARCH="x86" ;;
     armhf) SZ_ARCH="arm" ;;
     *) echo "Unsupported architecture: $ARCH" >&2; exit 1 ;;
   esac
   URL="$(python3 -c 'import json,sys,urllib.request; arch=sys.argv[1]; data=json.load(urllib.request.urlopen("https://api.github.com/repos/ip7z/7zip/releases/latest", timeout=20)); print(next(a["browser_download_url"] for a in data.get("assets",[]) if a["name"].endswith(f"-linux-{arch}.tar.xz")))' "$SZ_ARCH")"
   wget -q -O /tmp/7z.tar.xz "$URL"
   sudo python3 -c 'import shutil, tarfile; tf = tarfile.open("/tmp/7z.tar.xz", "r:xz"); m = next(x for x in tf.getmembers() if x.name.lstrip("./") == "7zz"); src = tf.extractfile(m); out = open("/usr/local/bin/7zz", "wb"); shutil.copyfileobj(src, out); out.close(); src.close(); tf.close()'
   sudo chmod 755 /usr/local/bin/7zz
   sudo ln -sf /usr/local/bin/7zz /usr/local/bin/7z
   rm -f /tmp/7z.tar.xz
   ```

   > **说明**: `apt` 默认仓库的 `7zip` / `p7zip-full` 不含 `.rar` 解压组件，需额外安装 `7zip-rar` / `p7zip-rar`（`non-free` / `multiverse` 源）；按上方方式安装的官方 `7zz` 已内置 `.rar` 解压支持。

4. **安装 Python 依赖并启动服务**

   ```bash
   # （可选）创建并激活虚拟环境
   python3 -m venv .venv
   source .venv/bin/activate

   # 安装 Python 依赖
   pip install -r app/requirements.txt

   # 授予管理脚本执行权限
   chmod +x app/L4D2_Manager_API.sh

   # 启动 FastAPI 服务（需保持单 Worker）
   cd app && uvicorn main:app --host 0.0.0.0 --port 8080 --workers 1
   ```

   > **注意**: 可通过环境变量（或 `.env` 文件）覆盖默认配置，例如 `PANEL_USER`（默认 `admin`）、`PANEL_PASSWORD`（默认 `password`）、`SERVER_ROOT`（默认 `/home/steam/l4d2server`）、`STEAMCMD_DIR`（默认 `/home/steam/steamcmd`）、`STEAM_USER` / `STEAM_PASSWORD` 及 `SECRET_KEY`。启动后访问 `http://<你的服务器IP>:8080` 即可。

## ⚙️ 配置与进阶指南

### 1. 部署与下载设置

可在面板右上角「系统设置 -> 部署与下载」中管理（配置自动持久化至 `app/logs/panel_settings.json`）：

- **下载方式**:
  - **四步混合平台下载（默认推荐）**: 匿名模式下依次刷新 Linux/Windows `app_info_update`、拉取跨平台主体文件并切回 Linux 校验补齐专属二进制文件。
  - **标准下载**: 直接执行 `app_update 222860 validate`，优先使用已配置的 Steam 账号登录（未配置时回退匿名登录）。
- **SteamCMD 多源回退**: 默认内置国内 CDN、官方源与 GitHub 代理，按顺序自动回退；支持自定义添加、启停与调整优先级。
- **Steam 账户优先级**: 面板内保存的 Steam 账户优先级高于容器环境变量 `STEAM_USER` / `STEAM_PASSWORD`，同时用于标准部署与创意工坊受限物品的回退下载。

### 2. 服务器实例与控制台架构

服务器实例在 Web 面板（仪表盘或实例控制台）中动态创建与管理，配置持久化至 `app/logs/instances_console_state.json`：

- **原生 PTY 会话管理**: 每个实例由 `PtyInstanceManager` 分配独立伪终端（`pty.openpty()`）并置于独立进程组中运行，支持平滑停机（`quit`）与进程树级强制终止（`SIGTERM` → `SIGKILL`），应用退出时通过 FastAPI `lifespan` 自动回收资源。
- **数组传参安全启动**: 以 `list[str]` 数组形式直接启动 `./srcds_run`（`shell=False`），原生支持包含空格或特殊字符的 `HostName` 以及带引号的 `ExtraParams`（基于 `shlex.split` 解析）。
- **实时 SSE 控制台与 A2S 同步**: 控制台输出实时双写至内存环形缓冲与 `app/logs/console_<key>.log`，通过 Server-Sent Events (`EventSource`) 实时流式推送；后台结合本地 UDP `A2S` 查询与 `status` 输出自动同步当前地图与在线玩家状态。

### 3. 插件与插件平台配置

- **SourceMod / MetaMod 安装包**: 将 `sourcemod-*.tar.gz` 和 `mmsource-*.tar.gz` 放入 `app/SourceMod_Installers` 目录（或通过面板「文件管理」切换至安装包目录直接上传），脚本会自动选择最新版本执行安装。
- **可用插件**: 将解压后的插件目录（例如包含 `addons`、`cfg`、`scripts` 等子目录的文件夹）放入 `app/Available_Plugins` 目录（或通过「文件管理」上传压缩包并在线解压），面板即可自动识别并支持批量安装/卸载。

## 🛠️ 技术栈

- **后端**: [FastAPI](https://fastapi.tiangolo.com/) + [Uvicorn](https://www.uvicorn.org/), [Pydantic v2](https://docs.pydantic.dev/), [Jinja2](https://jinja.palletsprojects.com/), [Starlette](https://starlette.dev/)
- **前端**: 原生 HTML / CSS / JavaScript, [SweetAlert2](https://sweetalert2.github.io/), [Feather Icons](https://feathericons.com/)
- **核心服务**:
  - Python 原生 `pty` 实例进程管理器 + 内存流式环形缓冲 + Source Engine UDP `A2S` 实时查询
  - VPK 二进制战役元数据解析 + 本地分片断点续传 + 创意工坊/直链异步下载任务队列
  - Bash Script 负责 SteamCMD 部署、插件与插件平台安装、文件与地图管理
- **容器化**: Docker / Docker Compose

## 📁 目录结构

```text
.
├── app/
│   ├── main.py                         # FastAPI 应用入口、中间件挂载与生命周期管理
│   ├── L4D2_Manager_API.sh             # SteamCMD 部署、插件与插件平台安装、文件与地图管理脚本
│   ├── requirements.txt                # Python 依赖
│   ├── core/                           # 核心基础设施层
│   │   ├── config.py                   # 全局环境变量与目录路径配置
│   │   ├── context.py                  # 纯 ASGI 请求上下文中间件 (ContextVar)
│   │   ├── exceptions.py               # 统一业务异常、鉴权跳转与参数校验错误格式化
│   │   ├── logger.py                   # JSONL 自动轮转操作审计日志记录器
│   │   ├── security.py                 # 页面与 API 路由统一 Session 鉴权依赖
│   │   └── templates.py                # Jinja2 模板引擎配置与 url_for 兼容层
│   ├── routers/                        # FastAPI 路由层
│   │   ├── auth.py                     # 登录与退出会话路由
│   │   ├── console.py                  # 实例控制台、SSE 实时流、玩家/管理员管理、切图与配置路由
│   │   ├── files.py                    # 服务器文件浏览、编辑、上传、移动、重命名与解压路由
│   │   ├── logs.py                     # 操作审计日志查询与清理路由
│   │   ├── maps.py                     # 三方地图列表、分片上传、工坊/直链解析与下载队列路由
│   │   ├── pages.py                    # 各前端 HTML 页面渲染路由
│   │   ├── settings.py                 # 部署与下载设置查询、更新与重置路由
│   │   └── system.py                   # 核心状态、插件列表、一键部署 SSE 与通用动作路由
│   ├── schemas/                        # Pydantic 请求数据校验模型
│   │   ├── console.py                  # 实例控制台与玩家/配置操作请求模型
│   │   ├── files.py                    # 文件管理与系统动作请求模型
│   │   ├── maps.py                     # 地图管理、分片上传与下载任务请求模型
│   │   └── settings.py                 # 部署模式、SteamCMD 下载源与账户配置请求模型
│   ├── services/                       # 核心业务逻辑与状态服务层
│   │   ├── a2s_query.py                # Source Engine UDP A2S 实时查询与 status 输出解析
│   │   ├── console_state.py            # 实例元数据持久化、模式预设与实时服务端状态同步
│   │   ├── l4d2_maps.py                # 官方与三方 VPK 地图战役/章节元数据解析
│   │   ├── map_manager.py              # 三方地图管理、分片续传与工坊/直链后台下载任务队列
│   │   ├── pty_manager.py              # 原生 PTY 实例进程组管理器与内存流式环形日志缓冲
│   │   ├── script_runner.py            # Bash 脚本同步执行与异步流式输出封装
│   │   ├── server_config.py            # 服务端配置文件发现、路径安全校验与管理员/封禁名单读写
│   │   └── settings_service.py         # 面板部署策略、多源列表与 Steam 账户持久化服务
│   ├── static/                         # 前端静态资源
│   │   ├── console.css                 # 实例控制台页面样式表
│   │   ├── custom_select.css           # 全站自定义下拉选择框组件样式表
│   │   ├── custom_select.js            # 全站自定义下拉选择框组件脚本
│   │   ├── i18n.js                     # 前端多语言国际化 (中/英) 脚本
│   │   ├── maps.css                    # 地图管理页面样式表
│   │   ├── maps.js                     # 地图管理前端逻辑脚本 (上传、解析与任务队列)
│   │   ├── navigation.css              # 双导航模式 (卡片 / 顶部全局导航栏) 样式表
│   │   ├── navigation.js               # 导航模式切换与交互脚本
│   │   ├── settings.css                # 系统设置页面样式表
│   │   ├── settings.js                 # 模块化系统设置前端逻辑脚本
│   │   └── style.css                   # 全局基础样式表
│   ├── templates/                      # Jinja2 前端页面模板
│   │   ├── _global_navbar.html         # 顶部全局导航栏公共片段
│   │   ├── _head_nav.html              # 导航模式与语言首屏防闪烁内联脚本
│   │   ├── _nav_mode_switcher.html     # 导航设置入口包装片段
│   │   ├── _settings_nav_btn.html      # 系统设置跳转按钮公共片段
│   │   ├── console.html                # 实例控制台与实时 SSE 终端页面
│   │   ├── dashboard.html              # 仪表盘概览页面
│   │   ├── files.html                  # 服务器文件管理页面
│   │   ├── login.html                  # 登录认证页面
│   │   ├── logs.html                   # 操作审计日志页面
│   │   ├── maps.html                   # 地图管理页面
│   │   ├── plugins.html                # 插件管理页面
│   │   └── settings.html               # 系统设置页面
│   ├── Available_Plugins/              # 存放待安装插件源目录
│   ├── Installed_Receipts/             # 已安装插件文件回执清单 (请勿手动修改)
│   ├── SourceMod_Installers/           # 存放插件平台安装包
│   └── logs/                           # 运行状态与日志 (审计日志、面板设置、实例状态与控制台日志)
├── docker-compose.yml                  # Docker Compose 配置文件
├── Dockerfile                          # Docker 镜像构建文件
├── LICENSE                             # 开源许可证文件
└── README.md                           # 项目说明文档
```

## 🤝 贡献

欢迎提交 Pull Requests 或 Issues。

## 📄 许可证

本项目采用 [AGPLv3](https://www.gnu.org/licenses/agpl-3.0.html) 许可证。
