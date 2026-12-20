# 使用一个包含 Python 的官方基础镜像
FROM python:3.9-slim

# 设置工作目录
WORKDIR /app

# 开启i386架构，并安装32位运行库和 Shell 脚本所需要的依赖
RUN dpkg --add-architecture i386 && \
    apt-get update && \
    apt-get install -y --no-install-recommends \
    bash \
    rsync \
    wget \
    tar \
    ca-certificates \
    sudo \
    expect \
    lib32gcc-s1 \
    && rm -rf /var/lib/apt/lists/*

# 拉取最新版 7-Zip Linux 独立二进制文件
RUN set -eux; \
    arch="$(dpkg --print-architecture)"; \
    case "$arch" in \
        amd64) sz_arch="x64" ;; \
        arm64) sz_arch="arm64" ;; \
        i386)  sz_arch="x86" ;; \
        armhf) sz_arch="arm" ;; \
        *) echo "Unsupported architecture: $arch" >&2; exit 1 ;; \
    esac; \
    url="$(python3 -c 'import json,sys,urllib.request; arch=sys.argv[1]; data=json.load(urllib.request.urlopen("https://api.github.com/repos/ip7z/7zip/releases/latest", timeout=20)); asset=next(a["browser_download_url"] for a in data.get("assets",[]) if a["name"].endswith(f"-linux-{arch}.tar.xz")); print(asset)' "$sz_arch")"; \
    wget -q -O /tmp/7z.tar.xz "$url"; \
    python3 -c 'import shutil, tarfile; tf = tarfile.open("/tmp/7z.tar.xz", "r:xz"); m = next(x for x in tf.getmembers() if x.name.lstrip("./") == "7zz"); src = tf.extractfile(m); out = open("/usr/local/bin/7zz", "wb"); shutil.copyfileobj(src, out); out.close(); src.close(); tf.close()'; \
    chmod 755 /usr/local/bin/7zz; \
    ln -sf /usr/local/bin/7zz /usr/local/bin/7z; \
    rm -f /tmp/7z.tar.xz; \
    /usr/local/bin/7zz i >/dev/null

# 复制 Python 依赖文件并安装
COPY ./app/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 复制所有应用文件到工作目录
COPY ./app .

# 授予脚本执行权限
RUN chmod +x ./L4D2_Manager_API.sh

# 暴露端口
EXPOSE 8080

# 容器启动时运行 Flask 应用，使用 gunicorn 作为生产环境的 WSGI 服务器
# 重要约束：PtyInstanceManager 在单进程内存中维护各实例的原生 PTY 文件描述符与后台读线程，
# 因此必须保持 --workers 1；同时将 --threads 调大至 32，避免多个浏览器标签页同时建立
# SSE 实时控制台日志长连接时耗尽工作线程。
CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--workers", "1", "--threads", "32", "--timeout", "120", "app:app"]
