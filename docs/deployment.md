# 容器部署（Docker Compose）

本页说明用 Docker Compose 在一台装好 Docker 的机器上部署系统：MySQL 数据库、后端 API 与前端站点三个容器，服务名分别为 `db`、`api`、`web`，容器名固定为 `gym-db`、`gym-api`、`gym-web`。命令行界面（CLI）不单独做镜像，与后端共用同一镜像按需运行。系统有两种发布形态，共用同一套镜像与代码，差别只在构建参数 `WEB_BASE` 与发布方式：独立运行（站点构建在根路径，直接访问发布端口，适合干净机器演示，纯 HTTP）；经前置网关的路径前缀发布（站点与 API 挂在 `/gym/` 路径树下，TLS 由网关终结，见[经前置网关的路径前缀发布](#经前置网关的路径前缀发布生产环境)）。

## 部署形态

独立运行（根路径，`WEB_BASE=/`）：

```text
浏览器 ──HTTP──> web（Caddy，发布宿主机端口 SITE_BIND:SITE_PORT，默认 127.0.0.1:30022）
                    ├── 静态资源：Vue 构建产物（base=/），页面地址回退 index.html
                    └── /api/ 反向代理 ──> api:8000（Uvicorn，仅容器网络内可见）
                                              └──> db:3306（MySQL 8.4，仅容器网络内可见，数据落卷）
```

经前置网关（统一路径前缀，`WEB_BASE=/gym/`）：

```text
浏览器 ──HTTPS──> 网关（TLS 在此终结；/gym/* 剥掉前缀转发到宿主机回环端口）
                    └──HTTP──> 127.0.0.1:30022 ──> web（Caddy）
                                                    ├── 静态资源与页面地址带 /gym/ 前缀（base=/gym/）
                                                    └── 剥前缀后的 /api/ 反向代理 ──> api:8000
```

- `db`：`mysql:8.4`，字符集 `utf8mb4`，数据保存在命名卷 `db-data`，不向宿主机发布端口。
- `api`：仓库根目录 `Dockerfile` 构建的镜像，安装 `requirements/all.txt`，非 root 用户运行；配置文件 `config.json` 只读挂载，数据库主机名填服务名 `db`，密码与签名密钥经环境变量注入；日志写入命名卷 `backend-logs`。启动前由引导脚本（`deploy/entrypoint.sh` 与 `deploy/bootstrap.py`）核对数据库：空库自动执行 `db init`，库中已有表时执行 `db check` 核对结构版本，不符合则启动失败等待人工处理；环境变量 `SEED_DEMO_DATA=1` 时自动生成演示数据。
- `web`：`frontend/Dockerfile` 构建的多阶段镜像，Node 22 执行 `npm ci && npm run build`（构建期经 `VITE_BASE` 注入统一路径前缀，Node 堆上限设为 1280 MB），产物交给以非 root 用户运行的 Caddy 托管（配置见 `frontend/Caddyfile`：`/api/` 反向代理到 `api:8000` 并保留（容器内）路径，页面地址回退 `index.html`，响应压缩）。

容器名的约定：`compose.yml` 为三个服务设置 `container_name`，容器名固定为 `gym-db`、`gym-api`、`gym-web`；不设置时 Compose 会按「项目名-服务名-实例序号」生成默认名（项目名 `gym` 下即 `gym-db-1` 这类）。默认名的价值在于同一台机器并行第二套实例或扩展副本，本系统的部署合同是一台机器一套单实例，固定名让 `docker ps`、`docker inspect` 与日志等运维输出有稳定引用，代价是同一台机器不能再并行运行第二套本编排（容器名冲突）。容器名不参与容器之间的连接：编排网络内的服务发现解析的仍是服务名，`config.json` 的数据库主机名 `db` 与前端 Caddyfile 的 `api:8000` 都不因容器名而变。

## 前提

- 机器已安装 Docker Engine 与 Docker Compose v2（`docker compose version` 能输出版本）。
- 宿主机上站点端口（默认 30022）未被占用。
- 已克隆本仓库；以下命令都在仓库根目录（能看到 `compose.yml` 的目录）执行。
- 磁盘剩余空间至少 3 GB（镜像与构建缓存）。
- 前端构建（类型检查与打包）是内存峰值最大的步骤，构建期建议至少 1.5 GB 可用内存；镜像内已把 Node 堆上限设为 1280 MB，内存不足时会以明确的堆耗尽报错结束。内存紧张的机器上先 `docker compose build api` 再 `docker compose build web`，并把不相关容器停掉。

## 步骤

### 1. 准备环境变量

复制 `.env.example` 为同目录的 `.env`，把其中全部占位值替换为实际值：

```bash
cp .env.example .env
```

| 变量 | 说明 |
|---|---|
| `DB_ROOT_PASSWORD` | MySQL 容器的 root 密码，仅初始化数据目录时使用 |
| `DB_PASSWORD` | 应用连接数据库的密码；compose 用它创建 MySQL 用户，并注入 api 容器的 `DB_PASSWORD` 环境变量 |
| `GYM_JWT_SECRET` | Web API 访问令牌的签名密钥，至少 32 字节随机值 |
| `SITE_BIND` | 站点发布绑定的宿主机地址，默认 `127.0.0.1` 只在本机回环可达；需要从其他机器直接访问发布端口时改为对应地址（如 `0.0.0.0`） |
| `SITE_PORT` | 站点在宿主机上发布的端口，默认 30022 |
| `WEB_BASE` | 前端构建的统一路径前缀，同时驱动资源地址、路由 base 与默认 API 基址三处；独立根路径部署保持 `/`，经网关 `/gym/` 路径树部署时填 `/gym/`，改动后需重新构建 web 镜像 |
| `DB_NAME`、`DB_USER` | 数据库名与应用用户名，默认 `gym_system`、`gym`；改动时 `config.json` 需保持一致 |
| `SEED_DEMO_DATA` | 首次启动是否自动生成演示数据，默认 `0` 关闭；演示时改为 `1` 并设置 `DEMO_PASSWORD` |
| `DEMO_PASSWORD` | 四个演示账号共用的登录密码，`SEED_DEMO_DATA=1` 时必须设置 |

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

预期结果：`docker compose ps` 显示 `db`、`api`、`web` 三个服务。首次启动时 `db` 容器要先初始化 MySQL 数据目录，冷初始化在小型机器上可能需要数分钟；期间 db 的健康状态保持 starting，`api` 与 `web` 因等待依赖保持 Created，db 转为 healthy 后自动继续，这是首次启动的预期过程，不需要干预。`api` 的引导脚本随后等待数据库健康，空库自动建表（输出 `✓ 成功创建 35 张表` 与 `✓ 数据库版本：4`）；`SEED_DEMO_DATA=1` 时接着生成演示数据（输出已生成的账号与档案数），随后 Uvicorn 监听 8000 端口。首次初始化需要拉取镜像、安装依赖并建表，通常需要几分钟。内存紧张的机器上把 `docker compose build` 拆成先 `build api` 再 `build web`，失败定位更清楚。

### 4. 验证部署（独立运行形态）

发布端口默认只绑定回环地址，在同一台机器上浏览器打开 `http://127.0.0.1:30022/login` 应看到登录页；开启了演示数据（`SEED_DEMO_DATA=1`）时，用演示账号（`demo_member`、`demo_coach`、`demo_receptionist`、`demo_admin`，密码为 `.env` 中的 `DEMO_PASSWORD`）登录应进入对应角色页面。要从其他机器的浏览器访问，把 `SITE_BIND` 改为对应地址后重新 `up -d`。

命令行验证（在仓库根目录执行）：

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:30022/login          # 预期 200
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:30022/api/members    # 未登录预期 401
```

## 数据库初始化与演示数据

- 首次启动的自动初始化由 `deploy/bootstrap.py` 完成：判断目标库没有任何表或视图时才执行 `db init`（结构版本记录逻辑只有 `db init` 这一份），库中已有表时只做 `db check` 核对，不会在已有数据的库上再跑 `init`；`SEED_DEMO_DATA=1` 且演示账号不存在时生成演示数据，已存在则跳过，重启容器是幂等的。演示账号的用户名是公开的，生产环境保持 `SEED_DEMO_DATA` 关闭。
- 需要为四个演示账号分别设置不同密码，或不想开启自动生成时，把 `SEED_DEMO_DATA` 留空并在服务启动后交互式执行：

  ```bash
  docker compose run --rm api python -m src.cmd.db seed
  ```

  该命令会依次提示输入四个账号的密码（每个输入两次），需要交互式终端。
- 数据库子命令也可以单独运行（退出码与输出和裸机一致，用法见[参与指引](./README.md#安装与测试命令)）：

  ```bash
  docker compose run --rm api python -m src.cmd.db check
  docker compose run --rm api python -m src.cmd.db init
  ```

  `init` 拒绝非空库；此时按[常见失败](#常见失败)中「数据库已非空」处理。
- 命令行界面（CLI）同样共用 api 镜像，配置文件已挂载在容器内 `/app/config.json`，无需额外参数：

  ```bash
  docker compose run --rm api python main.py
  ```

## 日常运维

```bash
docker compose ps                     # 查看服务状态
docker compose logs -f api            # 跟踪后端日志（日志文件在 backend-logs 卷内）
docker compose restart                # 重启全部服务；数据卷保留，演示账号仍可登录
docker compose down                   # 停止并删除容器；数据卷保留
docker compose down -v                # 停止并删除容器与数据卷；下次启动按全新数据库初始化
```

升级版本时重新拉取代码后执行 `docker compose build && docker compose up -d`；数据卷保留原有数据，引导脚本对非空库执行结构检查，结构版本不符或操作记录表的操作约束缺少登记的操作名时拒绝启动（处置见下文「常见失败」）。按教练建档功能加入之前的脚本初始化的数据库缺少 `create_coach` 的操作约束，升级后会落在后一种情况。改动 `WEB_BASE` 后需要重新 `docker compose build web` 才生效。

## 经前置网关的路径前缀发布（生产环境）

生产环境经既有 Caddy 网关发布：站点与 API 共用 `/gym/` 路径前缀，TLS 在网关终结；网关剥掉前缀后转发到 web 发布的宿主机端口，容器之间不需要共享 Docker 网络。接入步骤（在仓库根目录执行）：

1. `.env` 设置 `WEB_BASE=/gym/`；确认 `SITE_BIND=127.0.0.1`、`SITE_PORT=30022`（网关与容器在同一台宿主机时从回环转发）。
2. 重新构建并启动：`docker compose build web && docker compose up -d`。
3. 在网关的站点块内增加片段（实际配置修改与重载由环境管理员执行；`127.0.0.1:30022` 按实际 `SITE_BIND:SITE_PORT` 调整）：

   ```caddyfile
   redir /gym /gym/ 308
   handle_path /gym/* {
       reverse_proxy 127.0.0.1:30022
   }
   ```

`handle_path` 在转发前剥掉 `/gym` 前缀，web 容器收到的是无前缀的页面路径与 `/api/...` 请求；前端构建时资源、路由与默认 API 基址已带 `/gym/` 前缀，浏览器地址保持 `https://<公网地址>/gym/...`。网关内为纯 HTTP，公网侧 TLS 已在网关终结。

注意：子路径构建的镜像不经网关剥前缀、直接访问发布端口时，页面能打开但资源地址会 404，这是该形态的预期行为，验证一律经网关地址；独立运行形态（`WEB_BASE=/`）可直接访问发布端口。

## 在目标服务器上部署

以下清单在目标服务器（VM）上执行；相同步骤已在 VM 的 Docker 与 Compose 环境中完成构建、启动、固定容器名重建和重启复测：

```bash
# 1. 更新部署目录里的检出（使用既有目录，不另克隆）
cd ~/app/labs/gym/work/CS2-G3-SE
git fetch origin && git checkout <目标提交>

# 2. 准备 .env 与 config.json（按上文第 1、2 步）：
#    密钥用 openssl rand -base64 32 生成；WEB_BASE=/gym/、SITE_BIND=127.0.0.1、
#    SITE_PORT=30022；演示部署另设 SEED_DEMO_DATA=1 与 DEMO_PASSWORD=<DEMO_PASSWORD>。
#    克隆里原有的裸机 config.json 先备份再覆盖。

# 3. 静态校验编排
docker compose config --quiet

# 4. 先构建 api 再构建 web（前端构建是内存峰值最大的一步）
docker compose build api
docker compose build web

# 5. 启动并查看状态
docker compose up -d
docker compose ps
#    在已有数据卷上升级时，api 可能因启动检查拒绝启动，
#    处置见「日常运维」的升级说明与「常见失败」。

# 6. 经网关验证（<网关地址> 替换为网关站点地址）
curl -s -o /dev/null -w '%{http_code}\n' http://<网关地址>/gym/            # 预期 200，含 <div id="app">
curl -s -o /dev/null -w '%{http_code}\n' http://<网关地址>/gym/api/members  # 未登录预期 401
curl -s -X POST http://<网关地址>/gym/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"demo_member","password":"<DEMO_PASSWORD>"}'              # 预期返回 accessToken
curl -s -o /dev/null -w '%{http_code}\n' http://<网关地址>/gym/profile      # 预期 200，回退 index.html

# 7. 重启后复测演示账号登录
docker compose restart
#    重复第 6 步的登录探测
```

浏览器侧经 `https://<公网地址>/gym/` 访问，用演示账号登录进对应角色页面。

## 命令的验证状态

- 已验证（历史提交 `f82cbf7b`）：`GitHub Actions` 的「部署演练」工作流在一次性 runner 上完成了早期编排的占位配置、`docker compose build`、`up -d`、登录页与未登录 401、`/profile` 回退、演示账号登录、`restart` 后再次登录、`down -v` 后重新初始化并登录；运行结果记录在[测试笔记](./dev-materials-for-report/testing-notes.md)。该运行早于本次服务配置调整与 `WEB_BASE` 引入，不作为当前编排的验证结果。
- 已在目标服务器验证（VM，运行代码与编排 `f1406bc3`）：静态配置校验、api/web 顺序构建、固定容器名重建与 `up -d` 成功；`gym-db` healthy，`gym-api` 与 `gym-web` 运行，web 只发布回环 30022，`gym_db-data` 与 `gym_backend-logs` 保留。经前置网关的 `/gym/` 链路通过 308、首页、22 个带前缀静态资源、history 回退、匿名 401、演示会员登录与 `/gym/api/auth/me` 身份检查；`docker compose restart` 后再次通过相同检查。
- 已在公网入口验证（VPS）：使用与 VM 相同的验收项目，固定名重建后和容器重启后均通过；公网地址与真实凭据不写入文档。
- 已在目标服务器完成升级（VM，`ea3c0f26`）：按「在目标服务器上部署」的步骤换全新数据库升级。`docker compose down -v` 后先构建 api 再构建 web（api 镜像 43 秒，依赖层沿用构建缓存；web 镜像 2 分 16 秒）；`up -d` 到三个容器都运行 3 分 34 秒，其中数据库首次初始化到健康检查通过 3 分 13 秒。接口按全新库创建 35 张表、结构版本 4 并生成演示数据；经网关的 `/gym/` 验收（308、首页与 25 个带前缀资源、history 回退、匿名 401、演示会员登录与 `/gym/api/auth/me`）通过。
- 已在目标服务器保留数据卷升级（VM，`ea3c0f26` → `0bdf25f7`）：确认数据库结构、初始化脚本和编排未变后，依次执行 `docker compose build api`、`docker compose build web` 和 `docker compose up -d --no-deps --no-build api web`。数据库容器未重启，保留原数据卷。API 核对结构版本 4 后跳过演示数据生成。经 VM 回环网关验证 `/gym/` 首页、静态资源、路由回退、匿名访问受保护接口返回 401、演示会员登录、当前身份、评价列表和课程推荐查询。此次未复测 VPS 公网入口。
- 已在 PR 部署演练工作流验证（`6627a4b0`、`ecd940d8`，`WEB_BASE=/`、显式 `SITE_PORT=8080`）：一次性 runner 上完成编排配置校验、镜像构建、启动并等待演示账号可登录、登录页、未登录 401、`/profile` 回退和演示账号登录检查。重启服务后以及销毁数据卷、重新初始化后，演示账号均可登录；运行结果记录在[测试笔记](./dev-materials-for-report/testing-notes.md)。
- 尚未验证：保留旧结构数据库升级时，启动检查拒绝启动的提示与处置没有在生产环境实际触发。生产数据的备份与恢复不在本说明范围。

## 常见失败

- **子路径下页面能打开但资源 404**：`WEB_BASE` 未按部署形态设置（如经 `/gym/` 发布却仍是默认 `/`），或网关没有剥前缀。构建参数在镜像里，改 `.env` 的 `WEB_BASE` 后要重新 `docker compose build web`。子路径构建的镜像不经网关直连发布端口时资源 404 是预期行为，验证经网关地址。
- **站点端口被占用**：`up` 报 `port is already allocated` 或浏览器无法访问。用 `SITE_PORT` 换一个空闲端口（写入 `.env` 后重新 `up -d`），或停掉占用端口的服务。
- **前端构建报 Node 堆耗尽**（`JavaScript heap out of memory`）：构建期可用内存不足 1.28 GB。腾出内存（停掉不相关容器）后重试，或在内存充裕的机器上构建。
- **数据库已非空、结构版本不符或操作约束过期**：api 日志出现 `操作失败：数据库不为空，请使用全新数据库`（`config.json` 指向了已有其他表的库）、`操作失败：数据库结构版本为 <N>，要求版本为 4；请使用符合目标结构版本的数据库`（库是按旧版结构初始化的）或 `操作失败：数据库结构过期，操作记录表的操作约束不含 <操作名>；请使用全新数据库重新运行：python -m src.cmd.db init`（库是按教练建档功能加入之前的脚本初始化的，约束里没有 `create_coach`；缺多个操作名时按登记顺序逗号并列）。引导脚本不会自动改表。第一种换一个空数据库名（改 `.env` 的 `DB_NAME` 与 `config.json` 后删除对应卷重新 `up`）。第二种和第三种都没有迁移脚本：确认不要旧数据时可 `docker compose down -v` 后重新启动，数据库按全新库初始化（演示数据默认关闭，需要时在 `.env` 设 `SEED_DEMO_DATA=1` 并设置 `DEMO_PASSWORD`）；要保留旧数据时，数据的导出与导入不在本说明范围。
- **密钥未设置或过短**：`.env` 缺 `GYM_JWT_SECRET` 时 `docker compose up` 直接报变量缺失；设了过短的值时 api 日志出现签名密钥相关报错。生成一个至少 32 字节的随机值填入，例如 `openssl rand -base64 32`。
- **镜像构建失败**：`docker compose build` 报错多与网络（拉取基础镜像或 pip、npm 下载依赖）有关，重试或配置镜像源；`npm run build` 的 TypeScript 报错说明前端源码本身有问题，按 CI 的前端作业排查。
- **`config.json` 不存在**：启动前必须先创建该文件，Docker 对不存在的挂载源会自动创建同名目录，api 随即报 `找不到配置文件：/app/config.json` 之类的错误；删除误建的目录、按第 2 步创建文件后重新启动。
- **首次启动后 `api`/`web` 保持 Created、db 显示 unhealthy**：db 首次初始化数据目录的耗时超过了健康检查窗口。先查 `docker compose logs db` 确认初始化是否完成或报错，再看 `docker inspect --format '{{json .State.Health}}' gym-db` 的健康状态；数据库实际已健康（或仍在初始化）时重新执行 `docker compose up -d` 即可。不要 `docker compose down -v` 或删除数据卷——那会丢掉已完成初始化的数据库。当前窗口已按小型机器的冷初始化放宽（`start_period: 300s`，另加探测重试预算），仍持续失败时按 db 日志排查磁盘空间与内存。
- **数据库等待超时**：api 日志出现 `等待数据库就绪超时`。查看 `docker compose logs db`；MySQL 首次初始化较慢，通常重试 `docker compose up -d` 即可，持续失败时检查磁盘空间。
- **忘记 `.env` 或占位值未改**：`docker compose up` 会对缺失的必填变量报 `required variable is missing a value` 并指明变量名；按报错补齐后重试。

## 与裸机部署的关系

裸机安装步骤（Python 虚拟环境、Node、MySQL）见[参与指引](./README.md#安装与测试命令)；前端镜像与站点的说明见[前端说明](../frontend/README.md#生产部署)。容器方案与裸机方案共用同一套应用代码、配置格式与数据库子命令，二选一即可。
