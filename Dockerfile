# 后端运行镜像：CLI 与 Web API 共用。安装全部运行依赖（core + web），
# 以非 root 用户运行；应用代码不含任何真实配置与密钥。
FROM python:3.13-slim

# 不写字节码、不缓冲输出，容器日志能立即看到应用输出。
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# 先复制依赖清单再安装，让依赖层在代码变动之间可复用。
COPY requirements/ requirements/
RUN python -m pip install --no-cache-dir -r requirements/all.txt

# 应用入口、SQL 脚本、源码与容器启动脚本。目录源要显式落到同名子目录：
# COPY 对目录只复制其内容，混写会把 sql/ 下的脚本铺到 /app 根导致找不到。
COPY main.py ./
COPY sql/ ./sql/
COPY src/ src/
COPY deploy/ deploy/

# 非 root 运行用户；/app/logs 是日志卷的挂载点，属主设为运行用户。
# 入口脚本补执行位：Windows 检出不保留可执行位，git 里的模式是 0644。
RUN chmod +x /app/deploy/entrypoint.sh \
    && useradd --create-home --uid 1000 gym \
    && mkdir -p /app/logs \
    && chown -R gym:gym /app
USER gym

EXPOSE 8000

# 入口脚本：无参数时先核对数据库结构（空库则初始化），再启动 Web API；
# 带参数时直接执行给定命令（如 python -m src.cmd.db check），不做引导。
# 不设 CMD：compose up 不传命令即走引导分支，compose run 必须显式给命令。
ENTRYPOINT ["/app/deploy/entrypoint.sh"]
