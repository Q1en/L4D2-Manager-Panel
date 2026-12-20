# L4D2 管理面板

一个现代化、响应式的 Left 4 Dead 2 服务器可视化管理面板。它通过一个简洁的 Web 界面，简化了服务器的部署、配置、实例管理和插件安装等操作，专为服主设计。

仪表盘界面截图：

![仪表盘界面截图](https://github.com/user-attachments/assets/2ec3a8d4-ffa1-4763-b8d6-34d8d96a6146)

## ✨ 功能特性

  - **仪表盘概览**: 实时查看服务器核心状态，包括服务器文件是否部署、插件平台是否安装、运行中的实例数量和已安装的插件总数。
  - **一键部署**: 通过网页按钮直接调用 SteamCMD 部署或更新求生之路2服务器，并提供实时的日志输出。
  - **实例管理**: 在网页上定义和管理多个服务器实例，可以独立启动或停止每个实例。
  - **地图管理**:
      - 自动扫描本地三方 `.vpk` 地图包并识别战役与章节信息，支持查看详情、占用空间、操作动态、重命名及批量删除（含分卷联动与空子目录清理）。
      - 支持本地拖拽与分片上传（`.vpk` / `.zip` / `.rar` / `.7z`），支持断点续传与压缩包安全自动解压提取 `.vpk`。
      - 支持 Steam 创意工坊（单物品/合集）与直链解析预览，提供后台下载任务队列（支持并发控制、取消、重试与清理）。
  - **插件管理系统**:
      - 自动检测可安装的插件。
      - 提供清晰的“可安装”和“已安装”插件列表。
      - 支持批量安装和卸载插件。
  - **插件平台安装**: 自动检测安装包并执行 SourceMod 和 MetaMod 的安装与更新。
  - **操作日志**: 详细记录所有面板操作，包括登录尝试、API 调用、脚本执行等。支持按类型过滤、导出和清空日志。
  - **容器化部署**: 提供 `Dockerfile` 和 `docker-compose.yml`，实现与宿主机环境的隔离，简化部署流程。
  - **安全认证**: 具备独立的面板登录认证机制。

## 🚀 快速启动 (推荐使用 Docker)

使用 Docker Compose 是最推荐的运行方式，它能自动处理所有依赖和配置。

### 前置条件

  - [Docker](https://www.docker.com/) 和 [Docker Compose](https://docs.docker.com/compose/)
  - Git

### 部署步骤

1.  **克隆项目仓库**

    ```bash
    git clone https://github.com/Q1en/L4D2-Manager-Panel.git
    cd L4D2-Manager-Panel
    ```

2.  **创建挂载目录**
    面板需要将服务器文件和 SteamCMD 保留在宿主机上，以防止容器重建时丢失。请在宿主机上创建这些目录。

    ```bash
    mkdir -p /home/steam/l4d2server
    mkdir -p /home/steam/steamcmd
    ```

    > **注意**: 如果您使用其他路径，请务必同步修改 `docker-compose.yml` 文件中的 `volumes` 部分。

3.  **配置环境变量**
    打开 `docker-compose.yml` 文件，根据您的需求修改 `environment` 部分：

      - `PANEL_USER`: 面板的登录用户名。
      - `PANEL_PASSWORD`: 面板的登录密码。
      - `STEAM_USER`: 用于登录 SteamCMD 的用户名（建议使用小号）。
      - `STEAM_PASSWORD`: Steam 账户的密码。
      - `TZ`: 设置容器的时区，例如 `Asia/Shanghai`。

4.  **构建并启动容器**

    ```bash
    docker compose up --build -d
    ```

5.  **访问面板**
    启动成功后，在浏览器中打开 `http://<你的服务器IP>:8080` 即可访问管理面板。

## ⚙️ 配置指南

### 1\. 服务器实例配置

服务器实例现已支持在 Web 管理面板（仪表盘或实例控制台）中动态创建、编辑与控制，配置自动持久化保存至 `app/logs/instances_console_state.json`，无需手动修改脚本：

  - **原生 PTY 会话管理**: 每个实例由 `PtyInstanceManager` 分配独立伪终端（`pty.openpty()`）并置于独立进程组中运行，支持平滑停机（`quit`）与进程树级强制终止（`SIGTERM` → `SIGKILL`）。
  - **数组传参安全启动**: 以 `list[str]` 数组形式直接启动 `./srcds_run`（`shell=False`），原生支持含空格/特殊字符的 `HostName` 以及带引号的 `ExtraParams`（基于 `shlex.split` 解析）。
  - **实时 SSE 控制台**: 控制台输出实时双写至内存环形缓冲与 `app/logs/console_<key>.log`，通过 Server-Sent Events (`EventSource`) 毫秒级推送至浏览器终端。

### 2\. 插件和 SourceMod 配置

  - **SourceMod/MetaMod 安装包**: 将 `sourcemod-*.tar.gz` 和 `mmsource-*.tar.gz` 文件放入 `app/SourceMod_Installers` 目录中。脚本会自动选择最新版本进行安装。
  - **插件**: 将解压后的插件文件夹（例如，一个包含 `addons`、`cfg` 等子目录的文件夹）放入 `app/Available_Plugins` 目录中。面板会自动将其识别为可安装插件。

## 🛠️ 技术栈

  - **后端**: Flask
  - **前端**: 原生 HTML/CSS/JavaScript, [SweetAlert2](https://sweetalert2.github.io/), [Feather Icons](https://feathericons.com/)
  - **核心逻辑**: Python 原生 PTY + 内存流式环形缓冲管理实例会话；Bash Script 负责 SteamCMD 部署、SourceMod/插件收据式安装与文件管理
  - **容器化**: Docker / Docker Compose

## 📁 目录结构

```
.
├── app/
│   ├── app.py                          # Flask 应用主入口
│   ├── pty_manager.py                  # 原生 PTY 实例进程管理器与内存流式日志缓冲
│   ├── console_routes.py               # 实例控制台、玩家管理、地图切换与 SSE 实时流路由
│   ├── l4d2_maps.py                    # 官方与三方 VPK 地图战役解析模块
│   ├── map_manager.py                  # 三方地图管理、分片上传与工坊/直链下载任务管理器
│   ├── maps_routes.py                  # 地图管理页面与 API 路由
│   ├── settings_routes.py              # 面板设置路由
│   ├── logger.py                       # 操作审计日志记录器
│   ├── L4D2_Manager_API.sh             # 部署、插件、SourceMod、地图解压/管理与文件管理脚本
│   ├── requirements.txt                # Python 依赖
│   ├── Available_Plugins/              # 存放可用插件
│   ├── Installed_Receipts/             # 插件安装回执，请勿修改
│   ├── SourceMod_Installers/           # 存放插件平台安装包
│   ├── logs/                           # 运行状态与日志 (操作审计、实例状态、控制台历史日志)
│   ├── static/
│   │   ├── console.css                 # 实例控制台页面样式表
│   │   ├── custom_select.css           # 全站自定义下拉选择框组件样式表
│   │   ├── custom_select.js            # 全站自定义下拉选择框组件脚本
│   │   ├── i18n.js                     # 前端多语言国际化 (中/英) 脚本
│   │   ├── maps.css                    # 地图管理页面样式表
│   │   ├── maps.js                     # 地图管理前端逻辑脚本（上传、解析与任务队列）
│   │   ├── navigation.css              # 双导航模式 (卡片 / 顶部导航栏) 样式表
│   │   ├── navigation.js               # 导航模式切换与交互脚本
│   │   ├── settings.css                # 系统设置页面样式表
│   │   ├── settings.js                 # 模块化系统设置前端逻辑脚本
│   │   └── style.css                   # 全局基础样式表
│   └── templates/
│       ├── _global_navbar.html         # 顶部全局导航栏公共片段
│       ├── _head_nav.html              # 导航模式与语言首屏防闪烁内联脚本
│       ├── _nav_mode_switcher.html     # 导航设置入口包装片段
│       ├── _settings_nav_btn.html      # 系统设置跳转按钮公共片段
│       ├── console.html                # 实例控制台与实时 SSE 终端页面
│       ├── dashboard.html              # 仪表盘页面
│       ├── files.html                  # 服务器文件管理页面
│       ├── login.html                  # 登录页面
│       ├── logs.html                   # 操作日志页面
│       ├── maps.html                   # 地图管理页面
│       ├── plugins.html                # 插件管理页面
│       └── settings.html               # 系统设置页面
├── docker-compose.yml                  # Docker Compose 配置文件
├── Dockerfile                          # Docker 镜像定义文件
├── LICENSE                             # 开源许可证文件
└── README.md                           # 项目说明文档
```

## 🤝 贡献

欢迎提交 Pull Requests 或 Issues。

## 📄 许可证

本项目采用 [AGPLV3](https://www.gnu.org/licenses/agpl-3.0.html) 许可证。
