# 前端镜像：第一阶段用 Node 22 执行类型检查与构建，第二阶段把产物交给
# Caddy 托管并反向代理 /api 到 api:8000。
FROM node:22-slim AS build
WORKDIR /app

# 先复制依赖清单再安装，让依赖层在源码变动之间可复用。
COPY package.json package-lock.json ./
RUN npm ci

# 构建参数 VITE_BASE 是资源、路由与 API 回退共用的统一路径前缀，由 compose
# 的 WEB_BASE 传入；默认 / 即站点根路径。
ARG VITE_BASE=/
ENV VITE_BASE=${VITE_BASE}

# 把 Node 堆上限封在 1280 MB：内存紧张的构建机上堆耗尽以明确报错结束，
# 而不是被内核 OOM 杀掉机器上的随机进程。该配置只作用于构建阶段。
ENV NODE_OPTIONS=--max-old-space-size=1280

COPY . .
RUN npm run build

# 官方 Caddy 镜像默认以 root 运行，也没有创建 caddy 用户。这里按数值 UID
# 以非 root 运行：USER 写用户名时，容器启动要在镜像的 /etc/passwd 里解析，
# caddy:2-alpine 没有这一条；写数值就不依赖镜像里的用户表。
# 该 UID 需要的资源都是现成的：/srv 产物与 Caddyfile root 所有、0644 可读；
# 数据与配置目录指到 /tmp；8080 是非特权端口；admin off 不需要写 /config。
FROM caddy:2-alpine
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv

ENV XDG_DATA_HOME=/tmp/caddy-data \
    XDG_CONFIG_HOME=/tmp/caddy-config \
    XDG_CACHE_HOME=/tmp/caddy-cache

USER 1000:1000

EXPOSE 8080
