# 容器部署（Docker Compose）

本页说明用 Docker Compose 在一台装好 Docker 的机器上部署系统：MySQL 数据库、后端 API 与前端站点三个容器。命令行界面（CLI）不单独做镜像，与后端共用同一镜像按需运行。系统有两种接入方式：独立运行（本页步骤，适合干净机器演示，纯 HTTP）与接入既有 Caddy 网关（生产环境，TLS 由网关终结），见[接入既有 Caddy 网关](#接入既有-caddy-网关生产环境)。

## 部署形态

```text
浏览器 ──HTTP──> frontend（Caddy，发布宿主机端口，默认 8080）
                    ├── 静态资源：Vue 构建产物，页面地址回退 index.html
                    └── /api/ 反向代理 ──> backend:8000（Uvicorn，仅容器网络内可见）
                                              └──> db:3306（MySQL 8.4，仅容器网络内可见，数据落卷）
```

- `db`：`mysql:8.4`，字符集 `utf8mb4`，数据保存在命名卷 `db-data`，不向宿主机发布端口。
- `backend`：仓库根目录 `Dockerfile` 构建的镜像，安装 `requirements/all.txt`，非 root 用户运行；配置文件 `config.json` 只读挂载，数据库密码与签名密钥经环境变量注入；日志写入命名卷 `backend-logs`。启动前由引导脚本（`deploy/entrypoint.sh` 与 `deploy/bootstrap.py`）核对数据库：空库自动执行 `db init`，库中已有表时执行 `db check` 核对结构版本，不符合则启动失败等待人工处理；环境变量 `SEED_DEMO_DATA=1` 时自动生成演示数据。
- `frontend`：`frontend/Dockerfile` 构建的多阶段镜像，Node 22 执行 `npm ci && npm run build`，产物交给以非 root 用户运行的 Caddy 托管（配置见 `frontend/Caddyfile`：`/api/` 反向代理到 `backend:8000` 并保留前缀，页面地址回退 `index.html`，响应压缩）。

## 前提

- 机器已安装 Docker Engine 与 Docker Compose v2（`docker compose version` 能输出版本）。
- 宿主机上站点端口（默认 8080）未被占用。
- 已克隆本仓库；以下命令都在仓库根目录（能看到 `compose.yml` 的目录）执行。
- 磁盘剩余空间：镜像构建与运行约需数 GB。

## 步骤

### 1. 准备环境变量

复制 `.env.example` 为同目录的 `.env`，把其中全部占位值替换为实际值：

```bash
cp .env.example .env
```

| 变量 | 说明 |
|---|---|
| `DB_ROOT_PASSWORD` | MySQL 容器的 root 密码，仅初始化数据目录时使用 |
| `DB_PASSWORD` | 应用连接数据库的密码；compose 用它创建 MySQL 用户，并注入 backend 容器的 `DB_PASSWORD` 环境变量 |
| `GYM_JWT_SECRET` | Web API 访问令牌的签名密钥，至少 32 字节随机值 |
| `SITE_PORT` | 站点在宿主机上发布的端口，默认 8080 |
| `DB_NAME`、`DB_USER` | 数据库名与应用用户名，默认 `gym_system`、`gym`；改动时 `config.json` 需保持一致 |
| `SEED_DEMO_DATA` | 首次启动是否自动生成演示数据，默认 `0` 关闭；演示时改为 `1` 并设置 `DEMO_PASSWORD` |
| `DEMO_PASSWORD` | 四个演示账号共用的登录密码，`SEED_DEMO_DATA=1` 时必须设置 |
| `GATEWAY_NETWORK` | 接入既有 Caddy 网关时填写网关所在的 Docker 网络名；独立运行不需要 |

`.env` 含真实密码与密钥，已被 gitignore，不要提交或粘贴到任何仓库文件。

### 2. 准备配置文件

在仓库根目录创建 `config.json`（该文件已 gitignore）。与裸机部署的样例 `config.json.example` 相比，容器部署有两处必须不同：`database.host` 填 compose 服务名 `db`（密码留空，由 `DB_PASSWORD` 环境变量提供）；`web.host` 填 `0.0.0.0`（默认的 `127.0.0.1` 只监听容器内回环地址，前端容器无法代理）。`database.database` 与 `database.username` 需和 `.env` 中的 `DB_NAME`、`DB_USER` 一致。以下模板可直接复制：

```json
{
  "database": {
    "host": "db",
    "port": 3306,
    "database": "gym_system",
    "username": "gym",
    "password": "",
    "charset": "utf8mb4",
    "pool_size": 5
  },
  "timezone_name": "Asia/Shanghai",
  "log": {
    "directory": "logs",
    "level": "INFO",
    "max_bytes": 5242880,
    "backup_count": 3
  },
  "web": {
    "host": "0.0.0.0",
    "port": 8000,
    "allowed_origins": [],
    "issuer": "cs2-group3-se",
    "audience": "cs2-group3-se-web",
    "token_lifetime_seconds": 7200,
    "jwt_secret_env_var": "GYM_JWT_SECRET"
  }
}
```

### 3. 构建并启动

```bash
docker compose build
docker compose up -d
```

预期结果：`docker compose ps` 显示 `db`、`backend`、`frontend` 三个服务。首次启动时 `backend` 的引导脚本先等待数据库健康，空库自动建表（输出 `✓ 成功创建 35 张表` 与 `✓ 数据库版本：4`）；`SEED_DEMO_DATA=1` 时接着生成演示数据（输出已生成的账号与档案数），随后 Uvicorn 监听 8000 端口。首次初始化需要拉取镜像、安装依赖并建表，通常需要几分钟。

### 4. 验证部署

浏览器打开 `http://<宿主机地址>:8080/login` 应看到登录页；开启了演示数据（`SEED_DEMO_DATA=1`）时，用演示账号（`demo_member`、`demo_coach`、`demo_receptionist`、`demo_admin`，密码为 `.env` 中的 `DEMO_PASSWORD`）登录应进入对应角色页面。

命令行验证（在仓库根目录执行）：

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://localhost:8080/login          # 预期 200
curl -s -o /dev/null -w '%{http_code}\n' http://localhost:8080/api/members    # 未登录预期 401
```

## 数据库初始化与演示数据

- 首次启动的自动初始化由 `deploy/bootstrap.py` 完成：判断目标库没有任何表或视图时才执行 `db init`（结构版本记录逻辑只有 `db init` 这一份），库中已有表时只做 `db check` 核对，不会在已有数据的库上再跑 `init`；`SEED_DEMO_DATA=1` 且演示账号不存在时生成演示数据，已存在则跳过，重启容器是幂等的。演示账号的用户名是公开的，生产环境保持 `SEED_DEMO_DATA` 关闭。
- 需要为四个演示账号分别设置不同密码，或不想开启自动生成时，把 `SEED_DEMO_DATA` 留空并在服务启动后交互式执行：

  ```bash
  docker compose run --rm backend python -m src.cmd.db seed
  ```

  该命令会依次提示输入四个账号的密码（每个输入两次），需要交互式终端。
- 数据库子命令也可以单独运行（退出码与输出和裸机一致，用法见[参与指引](./README.md#安装与测试命令)）：

  ```bash
  docker compose run --rm backend python -m src.cmd.db check
  docker compose run --rm backend python -m src.cmd.db init
  ```

  `init` 拒绝非空库；此时按[常见失败](#常见失败)中「数据库已非空」处理。
- 命令行界面（CLI）同样共用后端镜像，配置文件已挂载在容器内 `/app/config.json`，无需额外参数：

  ```bash
  docker compose run --rm backend python main.py
  ```

## 日常运维

```bash
docker compose ps                     # 查看服务状态
docker compose logs -f backend        # 跟踪后端日志（日志文件在 backend-logs 卷内）
docker compose restart                # 重启全部服务；数据卷保留，演示账号仍可登录
docker compose down                   # 停止并删除容器；数据卷保留
docker compose down -v                # 停止并删除容器与数据卷；下次启动按全新数据库初始化
```

升级版本时重新拉取代码后执行 `docker compose build && docker compose up -d`；数据卷保留原有数据，引导脚本会核对结构版本，版本不符时拒绝启动（见下文）。

## 接入既有 Caddy 网关（生产环境）

生产环境的网关是 Caddy：TLS 在网关终结，本系统的容器不直接对公网发布。接入步骤（在仓库根目录执行）：

1. 在 `.env` 中设置 `GATEWAY_NETWORK` 为网关容器所在的 Docker 网络名（在网关机器上用 `docker network ls` 查询）。
2. 编辑 `compose.yml`：按 `frontend` 服务里的注释，删除 `ports` 发布、放开 `networks` 别名块（`gym-frontend`），并放开文件末尾的 `networks` 段。前端容器随后只在网关网络内以别名 `gym-frontend` 可达，`backend` 与 `db` 仍只在应用自己的网络内可见。
3. 在既有网关的 Caddyfile 中为站点增加片段（域名与邮箱替换为实际值）：

   ```caddyfile
   gym.<域名> {
       reverse_proxy gym-frontend:8080
   }
   ```

4. 重载网关配置并启动本系统：`docker compose build && docker compose up -d`。

说明：公网域名时 Caddy 自动签发证书（需要在网关的全局配置里设置签发邮箱）；纯内网演示时在站点片段里加一行 `tls internal` 使用自签证书。前端容器内的 Caddy 始终以 HTTP 监听 8080，不感知 TLS。

## 命令的验证状态

- 已验证：`GitHub Actions` 的「部署演练」工作流（`.github/workflows/deploy-rehearsal.yml`）在一次性 runner 上执行与本页相同的步骤——占位值 `.env` 与 `config.json`、`docker compose build`、`up -d`、登录页与未登录 401、`/profile` 回退、演示账号登录、`restart` 后数据保留、`down -v` 后重新初始化——全部通过；运行结果记录在[测试笔记](./dev-materials-for-report/testing-notes.md)。
- 计划中（尚未验证）：在真实服务器上的部署、接入既有 Caddy 网关（含 TLS 证书签发）的完整链路、生产数据的备份与恢复。这些项目前只保证 compose 配置与文档一致，未在目标环境执行。

## 常见失败

- **站点端口被占用**：`up` 报 `port is already allocated` 或浏览器无法访问。用 `SITE_PORT` 换一个空闲端口（写入 `.env` 后重新 `up -d`），或停掉占用端口的服务。
- **数据库已非空或结构版本不符**：backend 日志出现 `操作失败：数据库不为空，请使用全新数据库`（`config.json` 指向了已有其他表的库）或 `操作失败：数据库结构版本为 <N>，要求版本为 4；请使用符合目标结构版本的数据库`（库是按旧版结构初始化的）。引导脚本不会自动改表：前者换一个空数据库名（改 `.env` 的 `DB_NAME` 与 `config.json` 后删除对应卷重新 `up`），后者需要按裸机流程迁移数据后重建，确认不要旧数据时可 `docker compose down -v` 后重新启动。
- **密钥未设置或过短**：`.env` 缺 `GYM_JWT_SECRET` 时 `docker compose up` 直接报变量缺失；设了过短的值时 backend 日志出现签名密钥相关报错。生成一个至少 32 字节的随机值填入，例如 `openssl rand -base64 32`。
- **镜像构建失败**：`docker compose build` 报错多与网络（拉取基础镜像或 pip、npm 下载依赖）有关，重试或配置镜像源；`npm run build` 的 TypeScript 报错说明前端源码本身有问题，按 CI 的前端作业排查。
- **`config.json` 不存在**：启动前必须先创建该文件，Docker 对不存在的挂载源会自动创建同名目录，backend 随即报 `找不到配置文件：/app/config.json` 之类的错误；删除误建的目录、按第 2 步创建文件后重新启动。
- **数据库等待超时**：backend 日志出现 `等待数据库就绪超时`。查看 `docker compose logs db`；MySQL 首次初始化较慢，通常重试 `docker compose up -d` 即可，持续失败时检查磁盘空间。
- **忘记 `.env` 或占位值未改**：`docker compose up` 会对缺失的必填变量报 `required variable is missing a value` 并指明变量名；按报错补齐后重试。

## 与裸机部署的关系

裸机安装步骤（Python 虚拟环境、Node、MySQL）见[参与指引](./README.md#安装与测试命令)；前端镜像与站点的说明见[前端说明](../frontend/README.md#生产部署)。容器方案与裸机方案共用同一套应用代码、配置格式与数据库子命令，二选一即可。
