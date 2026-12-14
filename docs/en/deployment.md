# Container deployment (Docker Compose)

This page explains how to deploy the system with Docker Compose on a machine with Docker installed: three containers — the MySQL database, the backend API and the frontend site — whose service names are `db`, `api` and `web`, and whose container names are fixed as `gym-db`, `gym-api` and `gym-web`. The command-line interface (CLI) is not built into a separate image and runs on demand from the same image as the backend. The system has two release forms that share the same images and code, differing only in the build argument `WEB_BASE` and the release method: standalone operation (the site is built at the root path, the release port is accessed directly, suitable for demonstration on a clean machine, plain HTTP); and path-prefix release through a front gateway (the site and API are mounted under the `/gym/` path tree, with TLS terminated by the gateway, see [path-prefix release through a front gateway](#path-prefix-release-through-a-front-gateway-production-environment)).

## Deployment forms

Standalone operation (root path, `WEB_BASE=/`):

```text
Browser ──HTTP──> web (Caddy, publishing host port SITE_BIND:SITE_PORT, default 127.0.0.1:30022)
                    ├── static assets: Vue build output (base=/), page addresses fall back to index.html
                    └── /api/ reverse proxy ──> api:8000 (Uvicorn, visible only inside the container network)
                                              └──> db:3306 (MySQL 8.4, visible only inside the container network, data stored in a volume)
```

Through a front gateway (unified path prefix, `WEB_BASE=/gym/`):

```text
Browser ──HTTPS──> gateway (TLS terminated here; /gym/* is stripped of the prefix and forwarded to the host loopback port)
                    └──HTTP──> 127.0.0.1:30022 ──> web (Caddy)
                                                    ├── static assets and page addresses carry the /gym/ prefix (base=/gym/)
                                                    └── /api/ reverse proxy after stripping the prefix ──> api:8000
```

- `db`: `mysql:8.4`, charset `utf8mb4`, data stored in the named volume `db-data`, no port published to the host.
- `api`: the image built from the `Dockerfile` in the repository root, installing `requirements/all.txt`, running as a non-root user; the configuration file `config.json` is mounted read-only, the database host name is filled in as the service name `db`, and the password and signing key are injected through environment variables; logs are written to the named volume `backend-logs`. Before startup, the bootstrap script (`deploy/entrypoint.sh` and `deploy/bootstrap.py`) checks the database: an empty database automatically runs `db init`, and when the database already has tables, `db check` is run to check the schema version, and startup fails and waits for manual handling if they do not match; when the environment variable `SEED_DEMO_DATA=1`, demo data is generated automatically.
- `web`: the multi-stage image built from `frontend/Dockerfile`, with Node 22 running `npm ci && npm run build` (the unified path prefix is injected through `VITE_BASE` at build time, and the Node heap limit is set to 1280 MB), and the output is served by Caddy running as a non-root user (configuration in `frontend/Caddyfile`: `/api/` is reverse-proxied to `api:8000` keeping the (in-container) path, page addresses fall back to `index.html`, and responses are compressed).

The container name convention: `compose.yml` sets `container_name` for the three services, fixing the container names as `gym-db`, `gym-api` and `gym-web`; when not set, Compose generates default names as "project name-service name-instance number" (under the project name `gym`, for example, `gym-db-1`). The value of default names lies in running a second set of instances or scaling replicas in parallel on the same machine; this system's deployment contract is one machine with one set of single instances, and fixed names give `docker ps`, `docker inspect` and logs a stable reference for operations output, at the cost that the same machine cannot run a second set of this orchestration in parallel (container name conflict). Container names do not take part in connections between containers: service discovery inside the orchestration network still resolves service names, and neither the `config.json` database host name `db` nor the frontend Caddyfile's `api:8000` in the frontend Caddyfile changes because of container names.

## Prerequisites

- Docker Engine and Docker Compose v2 are installed on the machine (`docker compose version` can output a version).
- The site port on the host (default 30022) is not occupied.
- This repository has been cloned; the following commands are all run in the repository root (the directory where `compose.yml` can be seen).
- At least 3 GB of free disk space (images and build cache).
- The frontend build (type checking and bundling) is the step with the largest memory peak, and at least 1.5 GB of available memory is recommended during the build; the Node heap limit inside the image is already set to 1280 MB, and when memory is insufficient it ends with a clear heap-exhaustion error. On machines with tight memory, first run `docker compose build api`, then `docker compose build web`, and stop unrelated containers.

## Steps

### 1. Prepare the environment variables

Copy `.env.example` to `.env` in the same directory, and replace all placeholder values in it with real values:

```bash
cp .env.example .env
```

| Variable | Description |
|---|---|
| `DB_ROOT_PASSWORD` | The root password of the MySQL container, used only when initialising the data directory |
| `DB_PASSWORD` | The password the application uses to connect to the database; compose uses it to create the MySQL user and injects it into the api container as the `DB_PASSWORD` environment variable |
| `GYM_JWT_SECRET` | The signing key of Web API access tokens, a random value of at least 32 bytes |
| `SITE_BIND` | The host address the site release binds to, defaulting to `127.0.0.1` reachable only on the local loopback; when the release port needs to be accessed directly from other machines, change it to the corresponding address (such as `0.0.0.0`) |
| `SITE_PORT` | The port on which the site is published on the host, default 30022 |
| `WEB_BASE` | The unified path prefix of the frontend build, driving all three of the asset addresses, the router base and the default API base; keep `/` for standalone root-path deployment, and fill in `/gym/` when deploying under the `/gym/` path tree through the gateway, and the web image must be rebuilt after the change |
| `DB_NAME`, `DB_USER` | The database name and application user name, defaulting to `gym_system` and `gym`; `config.json` must stay consistent when they are changed |
| `SEED_DEMO_DATA` | Whether to generate demo data automatically on first startup, defaulting to `0` (off); for demonstrations change it to `1` and set `DEMO_PASSWORD` |
| `DEMO_PASSWORD` | The login password shared by the four demo accounts; must be set when `SEED_DEMO_DATA=1` |

`.env` contains real passwords and keys, is already gitignored, and must not be committed or pasted into any repository file.

### 2. Prepare the configuration file

Create `config.json` in the repository root (this file is already gitignored). Compared with the bare-metal sample `config.json.example`, container deployment must differ in two places: set `database.host` to the compose service name `db` (leave the password empty and provide it through the `DB_PASSWORD` environment variable); set `web.host` to `0.0.0.0` (the default `127.0.0.1` only listens on the loopback address inside the container, so the frontend container cannot proxy to it). `database.database` and `database.username` must be consistent with `.env`'s `DB_NAME` and `DB_USER`. The following template can be copied directly:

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

### 3. Build and start

```bash
docker compose build
docker compose up -d
```

Expected result: `docker compose ps` shows the three services `db`, `api` and `web`. On first startup, the `db` container must first initialise the MySQL data directory, and cold initialisation may take several minutes on a small machine; during this time db's health status stays at starting, and `api` and `web` stay at Created because they are waiting for dependencies, then continue automatically once db becomes healthy — this is the expected process for the first startup and requires no intervention. The bootstrap script of `api` then waits for the database to become healthy, and an empty database is created automatically (outputting `✓ 成功创建 35 张表` and `✓ 数据库版本：4`); with `SEED_DEMO_DATA=1` it then generates demo data (outputting the number of accounts and profiles generated), and then Uvicorn listens on port 8000. The first initialisation needs to pull images, install dependencies and create tables, and usually takes several minutes. On machines with tight memory, split `docker compose build` into `build api` first and then `build web`, which makes failures easier to locate.

### 4. Verify the deployment (standalone form)

The release port only binds to the loopback address by default, and opening `http://127.0.0.1:30022/login` in a browser on the same machine should show the login page; when demo data is enabled (`SEED_DEMO_DATA=1`), logging in with the demo accounts (`demo_member`, `demo_coach`, `demo_receptionist`, `demo_admin`, with the password being `.env`'s `DEMO_PASSWORD`) should enter the corresponding role pages. To access from a browser on another machine, change `SITE_BIND` to the corresponding address and run `up -d` again.

Command-line verification (run in the repository root):

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:30022/login          # expected 200
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:30022/api/members    # expected 401 when not logged in
```

## Database initialisation and demo data

- The automatic initialisation on first startup is done by `deploy/bootstrap.py`: it runs `db init` only when it determines that the target database has no tables or views (the schema version record logic exists only in `db init`), and when the database already has tables it only runs `db check`, and never runs `init` on a database that already has data; with `SEED_DEMO_DATA=1` it generates demo data when the demo accounts do not exist and skips it when they already exist, so restarting the container is idempotent. The user names of the demo accounts are public, so keep `SEED_DEMO_DATA` off in production.
- To set different passwords for each of the four demo accounts, or not to enable automatic generation, leave `SEED_DEMO_DATA` empty and run interactively after the services start:

  ```bash
  docker compose run --rm api python -m src.cmd.db seed
  ```

  This command prompts in turn for the passwords of the four accounts (each entered twice) and requires an interactive terminal.
- The database subcommands can also be run separately (exit codes and output are the same as on bare metal; usage in the [participation guide](README.md#installation-and-test-commands)):

  ```bash
  docker compose run --rm api python -m src.cmd.db check
  docker compose run --rm api python -m src.cmd.db init
  ```

  `init` rejects non-empty databases; in that case handle it as described for "Database is not empty" in [common failures](#common-failures).
- The command-line interface (CLI) also shares the api image, and the configuration file is already mounted in the container as `/app/config.json`, so no extra arguments are needed:

  ```bash
  docker compose run --rm api python main.py
  ```

## Day-to-day operations

```bash
docker compose ps                     # show service status
docker compose logs -f api            # follow container output; operation logs are written to logs/app.log inside the backend-logs volume
docker compose restart                # restart all services; data volumes are kept and the demo accounts can still log in
docker compose down                   # stop and remove containers; data volumes are kept
docker compose down -v                # stop and remove containers and data volumes; the next startup initialises as a brand-new database
```

When upgrading, pull the code again and run `docker compose build && docker compose up -d`; the data volume keeps the original data, and the bootstrap script performs a schema check on non-empty databases, refusing to start when the schema version does not match or the operation constraints of the operation-record table lack a registered operation name (handling in "Common failures" below). A database initialised by a script from before the coach registration feature was added lacks the `create_coach` operation constraint and falls into the latter case after the upgrade. After changing `WEB_BASE`, run `docker compose build web` again for it to take effect. Backup and restore of production data are outside the scope of this guide.

## Path-prefix release through a front gateway (production environment)

The production environment is released through an existing Caddy gateway: the site and API share the `/gym/` path prefix, TLS is terminated at the gateway, and the gateway strips the prefix and forwards to the host port published by web, so containers do not need to share the Docker network. Integration steps (run in the repository root):

1. In `.env`, set `WEB_BASE=/gym/`; confirm `SITE_BIND=127.0.0.1` and `SITE_PORT=30022` (when the gateway and the containers are on the same host, forward from the loopback).
2. Rebuild and start: `docker compose build web && docker compose up -d`.
3. Add a fragment inside the gateway's site block (the actual configuration change and reload are performed by the environment administrator; adjust `127.0.0.1:30022` according to the actual `SITE_BIND:SITE_PORT`):

   ```caddyfile
   redir /gym /gym/ 308
   handle_path /gym/* {
       reverse_proxy 127.0.0.1:30022
   }
   ```

`handle_path` strips the `/gym` prefix before forwarding, so the web container receives page paths without a prefix and `/api/...` requests; at frontend build time the assets, routes and default API base already carry the `/gym/` prefix, and the browser address stays `https://<public address>/gym/...`. Inside the gateway is plain HTTP, and the public-side TLS is already terminated at the gateway.

Note: when an image built for a subpath is accessed directly on the release port without the gateway stripping the prefix, the page opens but asset addresses return 404 — this is the expected behaviour of this form, and verification is always done through the gateway address; the standalone form (`WEB_BASE=/`) can access the release port directly.

## Deploy on the target server

Run the following checklist on the target server:

```bash
# 1. Update the checkout in the deployment directory (use the existing directory, do not clone again)
cd <repository directory>
git fetch origin && git checkout <target commit>

# 2. Prepare .env and config.json (according to steps 1 and 2 above):
#    generate the key with openssl rand -base64 32; WEB_BASE=/gym/, SITE_BIND=127.0.0.1,
#    SITE_PORT=30022; for a demo deployment also set SEED_DEMO_DATA=1 and DEMO_PASSWORD=<DEMO_PASSWORD>.
#    Back up an existing config.json before overwriting it.

# 3. Statically validate the orchestration
docker compose config --quiet

# 4. Build api first and then web (the frontend build is the step with the largest memory peak)
docker compose build api
docker compose build web

# 5. Start and check status
docker compose up -d
docker compose ps
#    When upgrading on an existing data volume, api may refuse to start because of the startup check;
#    see the upgrade notes in "Day-to-day operations" and "Common failures" for handling.

# 6. Verify through the gateway (replace <public address> with the address used by the gateway site)
curl -s -o /dev/null -w '%{http_code}\n' https://<public address>/gym/          # expected 200
curl -s -o /dev/null -w '%{http_code}\n' https://<public address>/gym/api/members # expected 401 when not logged in
curl -s -X POST https://<public address>/gym/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"demo_member","password":"<DEMO_PASSWORD>"}'              # expected to return accessToken
curl -s -o /dev/null -w '%{http_code}\n' https://<public address>/gym/profile    # expected 200, falls back to index.html

# 7. Re-test demo account login after a restart
docker compose restart
#    Repeat the login probe from step 6
```

On the browser side, access through `https://<public address>/gym/` and log in with a demo account to enter the corresponding role page.

## Common failures

- **Pages open under a subpath but assets return 404**: `WEB_BASE` is not set according to the deployment form (for example published under `/gym/` but still at the default `/`), or the gateway does not strip the prefix. The build argument is inside the image, so after changing `.env`'s `WEB_BASE`, run `docker compose build web` again. When an image built for a subpath is connected directly to the release port without the gateway, asset 404s are expected behaviour, so verify through the gateway address.
- **The site port is occupied**: `up` reports `port is already allocated` or the browser cannot access it. Change `SITE_PORT` to a free port (write it into `.env` and run `up -d` again), or stop the service occupying the port.
- **The frontend build reports Node heap exhaustion** (`JavaScript heap out of memory`): less than 1.28 GB of memory is available during the build. Free up memory (stop unrelated containers) and retry, or build on a machine with plenty of memory.
- **The database is not empty, the schema version does not match, or the operation constraints are outdated**: the api logs show `操作失败：数据库不为空，请使用全新数据库` (`config.json` points to a database that already has other tables), `操作失败：数据库结构版本为 <N>，要求版本为 4；请使用符合目标结构版本的数据库` (the database was initialised with an old schema) or `操作失败：数据库结构过期，操作记录表的操作约束不含 <操作名>；请使用全新数据库重新运行：python -m src.cmd.db init` (the database was initialised with a script from before the coach registration feature was added, with no `create_coach` in the constraints; multiple missing operation names are listed separated by commas in registration order). The bootstrap script does not change tables automatically. For the first case, switch to a new empty database name (change `.env`'s `DB_NAME` and `config.json`, delete the corresponding volume and run `up` again). The second and third cases have no migration script: when the old data is confirmed unnecessary, run `docker compose down -v` and start again, and the database is initialised as a new one (demo data is off by default; enable it when needed by setting `SEED_DEMO_DATA=1` and setting `DEMO_PASSWORD` in `.env`); when the old data must be kept, exporting and importing the data are outside the scope of this guide.
- **The key is not set or too short**: when `.env` lacks `GYM_JWT_SECRET`, `docker compose up` directly reports a missing variable; when a too-short value is set, the api logs show signing-key related errors. Generate a random value of at least 32 bytes and fill it in, for example `openssl rand -base64 32`.
- **Image build fails**: errors from `docker compose build` are mostly related to the network (pulling base images or downloading dependencies via pip and npm); retry or configure an image mirror; TypeScript errors from `npm run build` mean the frontend source itself has problems, so investigate according to the frontend job in CI.
- **`config.json` does not exist**: this file must be created before startup, because Docker automatically creates a directory with the same name for a non-existent mount source, and the api reports `无法读取配置文件：config.json` at startup; delete the mistakenly created directory, create the file as in step 2 and start again.
- **After first startup, `api`/`web` stay at Created and db shows unhealthy**: the first initialisation of the db data directory took longer than the health check window. First check `docker compose logs db` to confirm whether the initialisation completed or reported errors, then check the health status with `docker inspect --format '{{json .State.Health}}' gym-db`; when the database is actually healthy (or still initialising), just run `docker compose up -d` again. Do not run `docker compose down -v` or delete the data volume — that would lose the database whose initialisation has completed. The health check start window is `start_period: 300s` plus a probe retry budget, set according to the cold initialisation time of a small machine; if failures persist, check disk space and memory according to the db logs.
- **Database wait times out**: the api logs show `等待数据库就绪超时`. Check `docker compose logs db`; MySQL's first initialisation is slower, and running `docker compose up -d` again usually works, and if failures persist, check disk space.
- **Forgot `.env`, or `DB_ROOT_PASSWORD`, `DB_PASSWORD`, `GYM_JWT_SECRET` are empty**: `docker compose up` reports `required variable is missing a value` and names the variable; fill it in according to the error and retry.
- **Placeholder values not replaced**: all variables in `.env.example` have non-empty placeholder values, so copying them unchanged does not make `docker compose up` report an error, and the api starts with the sample signing key and database password. Replace the sample values item by item before deployment, at least changing `GYM_JWT_SECRET` and the two database passwords.

## Relationship to bare-metal deployment

The bare-metal installation steps (Python virtual environment, Node, MySQL) are in the [participation guide](README.md#installation-and-test-commands); explanations of the frontend image and the site are in the [frontend instructions](../../frontend/README.en.md#production-deployment). The container solution and the bare-metal solution share the same application code, configuration format and database subcommands, so choose either one.
