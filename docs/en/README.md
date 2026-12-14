# docs/

This directory holds the project's documents, design materials and final report materials.

## English versions

The documents under `docs/` have English versions (British English) in `docs/en/`, a directory structure mirroring the Chinese one — for example, `docs/en/architecture/backend.md` corresponds to `docs/architecture/backend.md`; the READMEs at the repository root and under `tests/`, `frontend/` and `examples/` have `<original name>.en.md` in the same directory. The English versions correspond paragraph by paragraph with the Chinese ones. When changing a Chinese version, update the English version in the same commit. The three development records ([development log](../dev-materials-for-report/development-log.md), [design decisions](../dev-materials-for-report/design-decisions.md), [testing notes](../dev-materials-for-report/testing-notes.md)) are available in Chinese only.

## Start here

The command-line interface (CLI) and the browser application share the backend use cases. Member registration, product sales, order lookup, booking and waitlist, check-in and session consumption, and class reviews all have an entry point. When a sale is processed, the order, the payment and the entitlement are written in the same transaction. A member can only review a booking of their own that has been completed.

The browser side also provides account and profile management, gym entry, class timetable and scheduling, equipment, body measurements, notifications, course recommendations, business reports, CSV export and administrator operation-log queries. Payment records are queried in the CLI's "Reports" menu; failed Web requests do not write structured application logs.

By default, both the CLI and the Web API start periodic tasks for waitlist checks and recommendation refreshes; when the application shuts down, it first waits for the tasks to stop and then releases database resources. The waitlist check runs a round every 300 seconds, and the recommendation refresh checks for refresh requests every 30 seconds.

If you are joining for the first time, you do not need to read all the designs at once; this order is enough:

1. Read the [project introduction and member table](../../README.en.md) to learn that we are building a gym management system and who is involved.
2. Read [the tech stack in the later part of the README](../../README.en.md#technology-stack) to learn which tools are used. The default entry point is the command-line interface, and the browser application is in `frontend/`; the terminal interface entry point (`--tui`) is not implemented.
3. According to [the member responsibilities in the README](../../README.en.md#group-members-in-no-particular-order), filter your own name in the [feature list](../feature-list.csv); for entries with joint responsibility, first discuss who implements and who assists, and write it into the development notes. P0 is core, P1 is supporting, and P2 is candidate.
4. In the [architecture task navigation](architecture.md#find-the-feature-you-need-to-do), find the domain chapter and code entry point by owner and feature ID, then follow the task into the [backend architecture](architecture/backend.md) or [frontend architecture](architecture/frontend.md). The backend chapter contains the common interfaces, target SQL, transactions and domain contracts; the frontend chapter contains role entry points, pages, states and API usage.
5. Read the [project standards](project-standards.md) and the [Git usage tutorial](../../README.en.md#team-collaboration-guidelines). When unsure about a field, interface or rule, record the question first and align with the group member of the related module.

### How to fill in the feature table

The CSV is a table that can be opened with Excel, spreadsheet software or a text editor. When using spreadsheet software, choose UTF-8 encoding; if only one column is shown, import it delimited by commas. Save it as UTF-8 CSV, and do not change the extension to xlsx and overwrite the original file.

The frontend is owned by Lvzhen ZHOU, and the backend is divided by domain. Each row corresponds to a business operation that can be accepted independently, and a page can combine several operations.

- `交付类别` (delivery category) is used to filter backend business, frontend, engineering, testing or extension.
- `关联ID` (related ID) records the frontend-backend correspondence and business collaboration; multiple numbers are separated by English semicolons.
- `依赖ID` (dependency ID) records the prerequisite tasks needed for acceptance of this item; multiple numbers are separated by English semicolons. In the development order, satisfy dependencies first, then proceed by priority.

- `ID` is the fixed number of the task, for example `MEM-01`; it can be referenced in discussions and commits, and must not be renumbered at will.
- `负责人` (owner) means the currently responsible member; members who share responsibility are separated by Chinese semicolons in the same cell. When adjusting the division of work, update the README and the feature list together.
- `状态` (status) means progress and is not equivalent to "whether the architecture is approved" or "whether the owner is finalised". Items whose rules are not yet clear are pending confirmation, and items that are confirmed but not yet implemented are pending development; having a signature does not mean the feature is complete.
- `验收要点` (acceptance points) describes how to tell that the feature is done correctly; when unclear rules are encountered during development, write them into `开发备注` (development notes) and discuss.
- The status is usually "pending confirmation → pending development → in development → pending acceptance → completed"; when a dependency is not complete, mark "blocked" and note what is being waited for.
- Architecture confirmation does not mean every feature is confirmed. Only after the scope, rules and owner of the feature are clear is it changed to "pending development".
- The feature status is determined by the current content of [`feature-list.csv`](../feature-list.csv); the status reflects actual implementation progress and is not marked complete early just because an interface skeleton exists.
- Each row corresponds to an operation that can be developed and accepted independently; when looking up tasks, filter by module and owner first.
- Gym cards, personal training packages and sales entitlements are owned by Xingzhou PENG, and payments and reports are owned by Mingjin LI; the two jointly align the same transaction for sales orders, payments, gifted cards and entitlement generation. Check-in belongs to Yihao QIAN, and session consumption and absence handling not listed separately first belong to Lvzhen ZHOU. Overall testing is coordinated by Lvzhen ZHOU, but module owners still fill in the tests for their own modules.

### How to complete a feature in the skeleton

Take `MEM-01 会员建档` (member registration) as an example. When starting the backend, first use the [backend architecture](architecture/backend.md) to check the target types, SQL, permissions and callers; when starting the frontend, use the [frontend architecture](architecture/frontend.md) to check the pages and API dependencies. Synchronise the placeholder signatures in the code and implement the methods, keeping return types as `View` or `Page[T]`, and keep clear placeholders for methods that are not yet complete.

| Step | What to do | What should be in place after this step |
|------|----------|----------------------|
| 1. Confirm the requirements | Read the CSV and the member fields in the design, and confirm who can register, which fields are required, and whether duplicate names are allowed | You can explain the input and the result in your own words; unclear rules have discussion conclusions |
| 2. Align the data | First look at the design's "公共接口约定" (common interface conventions) and the corresponding domain types, then synchronise `src/models/contracts.py` with the target table | Names, contact details, null values and return types have a single convention, and lists are not temporarily changed into dictionaries |
| 3. Implement data access | Add member saving or querying in `src/db/member_repo.py` | You can read and write with the passed database session and do not commit business transactions on your own |
| 4. Implement the business service | In `src/services/member_service.py`, use the passed database session (Session) to check permissions and fields and call the repository | Returns member details (MemberView) normally; throws a project exception on failure |
| 5. Wire in the flow layer | In `src/logic/member_logic.py`, create the session, call the member service and manage the transaction | Commits on success, rolls back on failure, and closes the session after queries and writes |
| 6. Wire in the interaction entry | The CLI handler or Web API collects input, obtains the actor identity (Actor), calls Logic and displays the result; the Web page is integrated according to the API contract | Users can complete the operation from the menu or page, and no member is created when the user cancels input |
| 7. Verify | Test normal registration, empty name, no permission, user cancellation, and querying after a restart | Tests check the actual results; failure reasons are recorded |
| 8. Hand it to a teammate for checking | Synchronise the documentation and CSV, explain what was changed and how it was tested, then commit according to the Git tutorial | Teammates can reproduce it without guessing; mark it "completed" only after it passes acceptance |

Locate the change according to "user operation → Logic → Service → DB". For example, when adjusting list display, check the interaction formatting; when changing registration rules, synchronise the service and the corresponding acceptance criteria.

When collaborating with a coding agent, follow [the AGENTS.md workflow](../../AGENTS.md#工作流程) to complete synchronisation, design, verification, auditing, documentation checks and atomic commits; organise each round of changes into 1 to 3 commits around a single purpose. Changes merged into `dev` are proposed as PRs from feature branches and reviewed by group members; when a PR is too large, try Stack PRs by dependency and note the base branch and merge order.

### How to verify and report problems

Tests are divided into: contract tests that check the design and declarations, unit tests that check independent rules, API tests that verify the HTTP adapter, integration tests that check cooperation with a real database, and full-flow tests that check whether users can complete tasks from start to finish. Backend test cases are located in `tests/contracts/`, `unit/`, `api/` and `integration/` respectively, and common preparation resources are in `support/` (steps in the [backend test instructions](../../tests/README.en.md)).

Prerequisites: Python 3.10 or later and the development dependencies are installed. Run in the repository root (the directory where main.py can be seen):

```bash
python -X utf8 -m pytest tests/contracts -q
python -X utf8 -m src.cmd.test
```

The first command runs the contract tests; the second runs the contract, unit and API adapter tests and excludes MySQL-specific test cases. The API tests use Logic stand-ins to check the HTTP adapter; real business flows are verified with MySQL integration tests. If `FAILED` appears, check the design and source code together based on the reported class, method or table name; if no tests are collected, check the directory and file names. If python cannot be found, install Python first and confirm the terminal can execute the command.

### Start the Web API

Prerequisites: Python 3.10 or later, the Web runtime dependencies, `config.json` in the root directory, and a MySQL database initialised to v4. The Web API uses the `GYM_JWT_SECRET` environment variable to hold a random signing key of at least 32 bytes; the key is kept only in the current terminal environment.

Run in the repository root with PowerShell:

```powershell
python -m pip install -r requirements/all.txt
$secretBytes = New-Object byte[] 32
$rng = [Security.Cryptography.RandomNumberGenerator]::Create()
$rng.GetBytes($secretBytes)
$env:GYM_JWT_SECRET = [Convert]::ToBase64String($secretBytes)
$rng.Dispose()
python -m src.web.main
```

After successful startup, Uvicorn listens on `config.json`'s `web.host` and `web.port`, and `/docs` provides the OpenAPI page. Ctrl+C shuts down the Worker and the database connection pool. If the signing key is missing or too short, check `GYM_JWT_SECRET` in the current terminal; if the connection fails, the schema version does not match, or the operation constraints of the operation-record table are outdated, check the database configuration, and if the database was initialised with an old script, switch to a brand-new database and run the v4 initialisation again.

At startup, `config.json`'s `log.directory` (default `logs/`, with relative paths based on the directory containing `config.json`) generates the operation logs `app.log` and the lock file `app.log.lock`; when the log exceeds `log.max_bytes`, it is rotated to `app.log.1` through `app.log.<backup_count>`. `logs/` is not under version control, and the CLI and the Web API share the same logs. Administrators read and query logs locally with `python -m src.cmd.logs --config config.json`; the command does not check roles, and whether logs can be read depends on the current system user's permissions on the log files.

To switch to container deployment (MySQL, the Web API and the frontend site launched together by Docker Compose), see [container deployment](deployment.md) for the steps.

Tests should at least state "what data was prepared, what was done, and what the expected result is". For example: "Registration is rejected when the name is empty, and the number of members in the database does not change." Do not just write "test passed". Mark checks that were not run honestly.

### Start the browser application

Prerequisites: install Node.js 20.x (at least 20.19), 22.x (at least 22.12) or 24 or later, and use the bundled npm. The backend address is specified by `frontend/.env.example`'s `API_PROXY_TARGET`, defaulting to `http://127.0.0.1:8000`; the browser makes `/api` requests to the development proxy. From the repository root, enter the browser application:

```bash
cd frontend
npm ci
npm run dev
```

After the development server starts, visit `http://127.0.0.1:5173` to see the login page; logging in requires a reachable MySQL and a started Web API. To customise the address, first copy `.env.example` to `.env.local`, change the public connection configuration and restart the development server. If installation fails, check the Node version and the npm registry; if the proxy connection fails, check the backend process and address. For build, unit and browser test steps, see the [frontend instructions](../../frontend/README.en.md).

### Installation and test commands

Prerequisites: Python 3.10 or later is installed. Connecting to a real database additionally requires a reachable MySQL 8.4, a brand-new empty database (for example `gym_system`) and an account with `CREATE`, `ALTER`, `INDEX`, `INSERT`, `SELECT`, `UPDATE` and `DELETE` permissions on that database (creating foreign keys additionally requires `REFERENCES`): `init` creates tables (indexes and foreign keys are both written in the table-creation statements) and writes the schema version record, and an account with only table-creation permission will fail when creating tables with foreign keys or writing the version record; `check` only reads the schema, which needs only `SELECT`; `seed` writes demo accounts and profiles, which needs `INSERT`; operations such as check-in, class booking and session consumption while the application is running also need `UPDATE` and `DELETE`. Unless stated otherwise, the following commands are run in the repository root (the directory where `main.py` can be seen); the `-B -X utf8` form stops Python from writing bytecode and outputs Chinese as UTF-8.

#### Prepare the virtual environment and install dependencies

Run in the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -c "import sys; print(sys.executable)"
```

The third command should point to this repository's `.venv`. If PowerShell blocks the activation script, replace `python` in the following commands with `.\.venv\Scripts\python.exe`; on Linux and macOS use `source .venv/bin/activate`. The backend checks in this workspace are run with this virtual environment.

Dependencies are grouped by runtime scenario:

| File | Purpose | Installation command |
|---|---|---|
| `requirements/core.txt` | Default CLI, database and password hashing | `python -m pip install -r requirements/core.txt` |
| `requirements/web.txt` | Web API runtime dependencies; must be installed together with the core dependencies | `python -m pip install -r requirements/core.txt -r requirements/web.txt` |
| `requirements/all.txt` | All runtime dependencies for core and Web | `python -m pip install -r requirements/all.txt` |
| `requirements/dev.txt` | pytest and API testing tools | `python -m pip install -r requirements/dev.txt` |

```bash
python -m pip install -r requirements/all.txt
python -m pip install -r requirements/dev.txt
python -B -X utf8 -m src.cmd.test                                   # run tests that do not connect to MySQL
python -B -X utf8 -m src.cmd.test mysql --config config.test.json  # MySQL tests only
python -B -X utf8 -m src.cmd.test all --config config.test.json    # all tests
```

Default tests return 0 on success, and the last line lists the number passed and the number `deselected` (MySQL test cases excluded by mode), in the form `548 passed, 46 deselected`, with the numbers changing with the number of test cases; tests return 1 when they fail, no tests are collected, or the test environment is unavailable. The `mysql` and `all` modes require copying `config.test.json.example` to `config.test.json`, keeping the database name ending in `_test`, and setting `TEST_DB_PASSWORD`; the daily password variable `DB_PASSWORD` is not passed to child processes by test commands. In these two modes, the command returns 1 before cleanup when the configuration is missing, the test database name does not end in `_test`, or the database naming lock is occupied; the tests clean up the schema or business data of the dedicated database, and the full prerequisites and failure handling are in the [backend test instructions](../../tests/README.en.md#mysql-integration-tests). Dependencies for the terminal interface `--tui` do not need to be installed: running `python -B -X utf8 main.py --tui` only outputs `TUI 尚未就绪，请使用默认 CLI 启动。` and returns 1.

If Chinese appears garbled in terminals such as Git Bash that receive output through a pipe, keep `-X utf8` in the command, or set the `PYTHONUTF8=1` environment variable; both make Python output as UTF-8.

#### Configure the database connection

Copy `config.json.example` to `config.json` and fill in the `database` section's `host`, `port`, `database`, `username` and `password`. `password` can be left empty and provided by the `DB_PASSWORD` environment variable instead (the environment variable overrides the password in the file when present); keep the remaining fields at their example values.

This step can be checked before connecting to a database: `python -B -X utf8 main.py --help` outputs the argument description for `健身房管理系统` and returns 0; `python -B -X utf8 main.py` without `config.json` outputs `启动失败：找不到配置文件：config.json`, points out the field name when a field is missing (for example `启动失败：database.port 必须是 1-65535 的整数`), and exits with code 1 in both cases.

#### Initialise and check the database and generate demo data

The integration test cases for the three database commands are in `tests/integration/test_database_init.py`, where the password input for `seed` is provided by the test case.

```bash
python -B -X utf8 -m src.cmd.db init --config config.json
python -B -X utf8 -m src.cmd.db check --config config.json
python -B -X utf8 -m src.cmd.db seed --config config.json
```

- `init` creates tables in the empty database according to the v4 contract and writes the schema version. On success it outputs `✓ 成功创建 35 张表` and `✓ 数据库版本：4` and returns 0. When the target database already has tables, it outputs `操作失败：数据库不为空，请使用全新数据库`, and existing data is unchanged; create a new empty database, fix `config.json` and run it again.
- `check` only checks the required tables, the schema version and the operation constraints of the operation-record table, and does not change the database. On success it outputs `✓ 当前结构版本：4` and `✓ 要求结构版本：4`. When not initialised it outputs `操作失败：数据库未初始化，请先运行：python -m src.cmd.db init`; when tables are missing it outputs `操作失败：数据库结构不完整，缺少：<表名>；请使用全新数据库重新运行：python -m src.cmd.db init`; when all tables exist but the version table has no records it outputs `操作失败：数据库版本记录缺失；请使用全新数据库重新运行：python -m src.cmd.db init`; when the version is not 4 it outputs `操作失败：数据库结构版本为 <当前版本>，要求版本为 4；请使用符合目标结构版本的数据库`; when the constraints of the operation-record table in a database created with an old script do not contain the registered operation name (`report_fault`, or `create_coach` merged into the script along with coach registration) it outputs `操作失败：数据库结构过期，操作记录表的操作约束不含 <操作名>；请使用全新数据库重新运行：python -m src.cmd.db init`, listing multiple missing operation names separated by commas in registration order. Schema scripts are edited in place and no migration is provided, so databases created with old scripts are rejected; the solution is to switch to a brand-new empty database and run `init` again.
- `seed` prompts in turn for the passwords of the four demo accounts (member, coach, front desk, administrator), each entered twice; each password is 6–32 letters, digits, underscores or hyphens. On success it outputs the number of accounts and profiles created, and the four account names `demo_member`, `demo_coach`, `demo_receptionist` and `demo_admin`. Running it again outputs `操作失败：演示数据已存在，无需重复生成`, and existing records are unchanged. The command requires an interactive terminal that can hide input; when run in environments such as pipes that cannot hide input, it outputs `操作失败：终端无法隐藏密码输入，请在交互式终端运行`.

When `init` fails midway, it returns 1 and outputs `初始化失败：<原因>；已确认完成：<表名列表>；失败步骤：<步骤>；结果未知：<是或否>`. A table-creation statement failure gives the reason `建表失败（已确认完成 N 张表）`, a version record write failure gives the reason `写入结构版本记录失败（已确认完成 35 张表）`, and the failed steps are the failing table and `schema_versions.version` respectively; in these two cases `结果未知：是` only when the database driver reports that the connection has become invalid, otherwise `结果未知：否`. When the version record commit fails, the reason is `版本记录提交结果未知，请核实 schema_versions`, and when initialisation is interrupted with Ctrl+C during table creation, the reason is `初始化被中断，部分结构可能已经存在`; both cases give `结果未知：是`. MySQL table-creation statements cannot be rolled back, and created tables remain in the database: first run `check` to see which tables are missing or whether the version record is missing, then switch to an empty database and run `init` again; do not continue on a database with leftover schema, because it already has tables and running `init` again only outputs `数据库不为空`. When the connection fails, `init`, `check` and `seed` all output `数据库错误：数据库连接失败`; check the MySQL service and the connection information in `config.json` and try again.

#### Start the CLI

```bash
python -B -X utf8 main.py --config config.json
```

When `--config` is omitted, the `config.json` in the current directory is read. Startup only checks the required tables, the schema version and the operation constraints of the operation-record table, and neither creates tables nor changes the version record: when the schema is v4, the login menu is shown; when the `schema_versions` table does not exist, it outputs `启动失败：数据库未初始化，请先运行：python -m src.cmd.db init`; when tables are missing it outputs `启动失败：数据库结构不完整，缺少：<表名>；请使用全新数据库重新运行：python -m src.cmd.db init`; when the version table has no records it outputs `启动失败：数据库版本记录缺失；请使用全新数据库重新运行：python -m src.cmd.db init`; when the version is not 4 it outputs `启动失败：数据库结构版本为 <N>，要求版本为 4；请使用符合目标结构版本的数据库`; when the constraints of the operation-record table in a database created with an old script do not contain the registered operation name (`report_fault` or `create_coach`) it outputs `启动失败：数据库结构过期，操作记录表的操作约束不含 <操作名>；请使用全新数据库重新运行：python -m src.cmd.db init`, listing multiple missing operation names separated by commas in registration order. In all these cases the exit code is 1; the messages differ from `check`'s output only in the prefix, and the handling is the same. When the connection fails it outputs `启动失败：数据库连接失败`. Operation logs are written to `logs/` under the directory containing `config.json`, see [Start the Web API](#start-the-web-api).

If you get stuck, send the following information to the relevant group member or write it into the testing notes; it is usually easier to locate the problem than just saying "it won't run":

```text
Feature ID: MEM-01
Branch and files: fill in the current branch and the files being changed
Steps: from which directory it was started, and what was entered in sequence
Expected result: what should have happened
Actual result: what happened, with the necessary error text attached and passwords and other sensitive information removed
Tried so far: what has been checked or modified
Need help with: which rule is unclear, or at which step you are stuck
```

## Documentation overview

### Course materials (docs/ root)

| File | Purpose |
|------|------|
| [`project-introduction.md`](project-introduction.md) | Complete Chinese translation of the Practical 1 handout (the original PDF is kept on file) |
| [`(Week1)-JC2001-Practical1-IntroductionsGroups&Projects.pdf`](<../(Week1)-JC2001-Practical1-IntroductionsGroups&Projects.pdf>) | Original Practical 1 PDF |

> Put the handout / requirement PDFs of later classes in this directory, and add Chinese translations as needed, keeping the naming consistent with the existing files.

### Project documents

| File | Purpose | Corresponding deliverable |
|------|------|--------------|
| [`feature-list.csv`](../feature-list.csv) | Feature scope, priority, owner, status and acceptance points | Project Proposal / development and testing |
| [The tech stack in the root README](../../README.en.md#technology-stack) | Tech stack (Python, MySQL and frontend choices) | Technical report |
| [`project-standards.md`](project-standards.md) | Code standards, quality requirements, collaboration and completion criteria | Development and testing |
| [`architecture.md`](architecture.md) | System architecture overview, common conventions and entry points to the frontend and backend chapters | Technical report / PoC |
| [`architecture/backend.md`](architecture/backend.md) | Logic, Service, DB, types, SQL, permissions, transactions, background tasks and backend verification | Technical report / PoC |
| [`architecture/frontend.md`](architecture/frontend.md) | Web pages, routes, role entry points, states, API usage and frontend tests | Technical report / PoC |
| [`deployment.md`](deployment.md) | Docker Compose container deployment: images, orchestration, initialisation and common failures | Development and testing |
| [`packaging.md`](packaging.md) | Local builds of the Windows executable, the release build workflow, and usage of the executable and image archives | PoC |
| [`pr-workflow-examples.md`](pr-workflow-examples.md) | PR workflow examples: description templates, self-check lists and code review points | Development and testing |

The system overview is centralised in `architecture.md`; the detailed backend and frontend designs are centralised in the two architecture chapters.

The feature list is grouped by module, and within a module it is ordered by the numbers of the feature IDs. P0 is core features and necessary safeguards, P1 is supporting features, and P2 is candidates. The owner is filled in according to the current division of work, and the status is updated with actual progress to "pending development / in development / pending acceptance / completed", marking "blocked" when there are obstacles. After completion, leave implementation and verification notes in the development notes; the owner and status indicate the division of work and the actual progress respectively. The CSV uses UTF-8 BOM so that Excel can display Chinese.

### Development materials ([`dev-materials-for-report/`](../dev-materials-for-report))

Process materials for the final report and each project update; templates and writing advice are in [`README.md`](dev-materials-for-report/README.md) in that directory.

| File | Purpose | Corresponding deliverable |
|------|------|--------------|
| [`dev-materials-for-report/design-decisions.md`](../dev-materials-for-report/design-decisions.md) | Design decision records: "why it was done this way" | Technical report / defence |
| [`dev-materials-for-report/development-log.md`](../dev-materials-for-report/development-log.md) | Timeline-style development log: what changed and when | Project updates / technical report |
| [`dev-materials-for-report/testing-notes.md`](../dev-materials-for-report/testing-notes.md) | Testing and debugging notes: bugs found and the fix process | Technical report / PoC |
| [`dev-materials-for-report/meeting-notes.md`](dev-materials-for-report/meeting-notes.md) | Meeting records: group meetings, meetings with the supervisor | Project updates / defence |

## Usage advice

- **Record while developing**: design decisions, pitfalls and reflections arising during development should be written into the corresponding documents **on the spot**, not left to be recalled at the end ~~(if all else fails, ask AI for help)~~
- **Consistent style**: each record is recommended to carry a date `[YYYY-MM-DD]` for traceability
- **Write directly for the report**: when writing documents, treat it as writing the report, so the content can be reused directly at the end
- **The secret to having something to say**: the teacher grades on the **process** — where the requirements came from, why it was designed this way, what changed during iterations, and what testing found. Each time a course PDF is handed out, first go through "which points will be asked in the report / defence", and accumulate the answers as material in the corresponding documents.

---

> The content in this directory is continuously supplemented with development progress; everyone is welcome to add and revise😋
