#!/bin/sh
# 后端容器入口。无额外参数时先做数据库启动引导（deploy/bootstrap.py：
# 空库初始化、按需生成演示数据），再启动 Web API；带参数时直接执行给定
# 命令，便于 docker compose run 运行数据库子命令与 CLI，不做引导。
set -eu

if [ "$#" -gt 0 ]; then
    exec "$@"
fi

# 以模块方式运行，使容器工作目录 /app 进入模块搜索路径，能导入 src 包。
python -m deploy.bootstrap

exec python -m src.web.main
