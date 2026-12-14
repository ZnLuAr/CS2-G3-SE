# Backend tests

Tests are grouped by verification scope, and shared resources are assembled by `conftest.py`. Put new test cases in the matching directory and link them to a feature ID in the development notes, for example the booking cases for `BOOK-01` or the concurrency checks for `TEST-06`.

| Directory | Responsibility | Test cases |
|---|---|---|
| `contracts/` | Check type, public signature, SQL, architecture, container orchestration and feature list delivery-format contracts through static parsing | Backend declaration consistency with the v4 structure; service names, container names, loopback publishing and cold-start health window of the deployment Compose; feature list format contract (encoding and line endings, column structure and mandatory description columns, ID form and uniqueness, value whitelist, referential integrity, module grouping and ID order within a module); foreign keys, booking-authorisation indexes and single-column unique declarations of the initial-structure script; declaration form of Web query-parameter constraints and uniqueness of top-level definitions in `src/web/schemas.py` |
| `unit/` | Isolate the database, inputs and external resources with doubles | Use-case layer (Logic), domain service (Service) and command-line interaction in each domain; configuration, database commands, container bootstrap script, logging, resource cleanup, worker and index comparison rules of the initial script; SQL shape, bound parameters and assembly of each repository and report service under `db/` |
| `api/` | Verify the HTTP adapter with the FastAPI TestClient and Logic doubles | Login, identity, logout, token and error responses; request-to-parameter conversion, return types and exception mapping of the routes for members, coaches, course templates, tags, venues, sessions and scheduling, bookings and waitlists, attendance, reviews, entry, sales, products and gift-card rules, entitlements, equipment, body measurements, in-app notifications, course recommendations, reports, accounts and log queries; runtime behaviour of query-parameter constraints |
| `integration/` | Verify persistence and full calls with a separate MySQL test database | On the MySQL v4 structure, verify row writes, constraints, idempotent replay, locking and concurrency, and transaction rollback in each domain, covering members, accounts, coaches, course templates and tags, venue and session queries, scheduling and session cancellation, bookings and waitlists, session consumption and no-show handling, gym entry, sales, product repositories and gift-card rules, entitlements, equipment and fault reports, body measurements, in-app notifications, course recommendations, reviews, payment queries and reports; plus structure initialisation and version checks, demo data, contract indexes, exception classes of integrity errors, CLI start and stop, and session settings of the connection pool |
| `support/` | Shared fixtures, doubles and comparison rules (test preparation and resource cleanup) | Reaping of CLI and database-command subprocesses, MySQL structure and data cleanup, time doubles (including the time conversion of course recommendations), initial-script parsing and index comparison rules, sqlalchemy doubles |

Browser-side tests live in [`frontend/tests/`](../frontend/tests), and the commands are in the [frontend guide](../frontend/README.en.md).

## Preparation and execution

Prerequisite: Python 3.10 or later. At the repository root, create and activate a virtual environment, then install the required runtime dependencies and test tools:

```bash
python -m pip install -r requirements/all.txt -r requirements/dev.txt
python -B -X utf8 -m src.cmd.test unit
```

The default entry point runs the contract, unit and API-adapter tests and returns 0 on success. API tests need the Web dependencies; when tests are skipped, check the reason first and then install the dependencies listed above. To check the public declarations on their own, run them with the standard library only:

```bash
python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py -v
```

To run a single class of tests, use the pytest of the current virtual environment:

```bash
python -m pytest tests/unit -q
python -m pytest tests/api -q -rs
python -m pytest tests/contracts -q
```

The test report lists the number of tests run and failed and the reason for each skip. When an assertion fails, check the business input, return value and side effects together; when imports fail, confirm that the virtual environment is activated and that the directory the terminal is in contains `main.py`.

The full contract suite also checks the composite foreign key of the sale source and rule version; the single-file standard-library command runs only the public declaration checks. The unit tests include a case that keeps the new refresh request during the exchange of a recommendation snapshot; the API tests include BIGINT string IDs and the unified error response.

The feature list format test checks line endings byte by byte. On Windows, Git may check out `docs/feature-list.csv` with CRLF, causing the test to report "文件包含回车符（CR）" (the file contains carriage returns). Save the edits made in the editor first, run the following command at the repository root to convert CRLF in the file to LF, and then re-run the list test. The conversion keeps the UTF-8 BOM and the saved content.

```bash
python -c "from pathlib import Path; p = Path('docs/feature-list.csv'); p.write_bytes(p.read_bytes().replace(b'\r\n', b'\n'))"
python -m pytest tests/contracts/test_feature_list.py -q
```

If the test still reports carriage returns, use an editor to check for lone CR characters. After editing, save the file with UTF-8 BOM encoding and LF line endings.

## MySQL integration tests

Prepare a reachable MySQL 8.4 instance and a dedicated `_test` database. Copy `config.test.json.example` to `config.test.json`, keep `test_database: true` and fill in the connection details. In PowerShell, run the following at the repository root:

```powershell
$env:TEST_DB_PASSWORD = Read-Host '测试库密码' -MaskInput
python -m src.cmd.test mysql --config config.test.json
python -m src.cmd.test all --config config.test.json
```

`Read-Host -MaskInput` requires PowerShell 7.1 or later; other terminals can put the password in the local test configuration. The tests clean the structure or business data of the dedicated database, so choose a database used only for testing.

The unified entry point first acquires a database naming lock and then starts pytest; the fixtures recheck the test database name, the connection and the lock ownership. The database is cleaned only after the CLI subprocess has stopped, and connections are released when the tests finish. After a test case shortens the session-level lock wait timeout (`innodb_lock_wait_timeout`) on a connection, this setting returns to the server default when the connection goes back to the pool, which is guarded by `integration/test_session_settings.py`; other session-level settings are not restored, so test cases that change them must revert them. When the configuration is missing, the database name does not match or the lock is held, the command returns failure; check the configuration and the test process holding the lock, then run it again. When running pytest directly, the MySQL cases show an explicit skip notice.

## Database tests before pushing

Before pushing a branch to the collaboration remote `origin`, obtain a MySQL test result that covers the current commit range: run the full suite through the local entry point above (`mysql` or `all` mode), or use the labs test channel below, and record the environment, command, number of passes and failure reasons in the testing notes.

When the branch already has a full-suite result and the commit tested is an ancestor of the current commit, check the following two conditions before deciding whether to reuse that result:

- Between the tested commit and the current commit, only files under `frontend/`, `docs/`, `src/web/`, `tests/api/`, `tests/unit/` and `tests/contracts/` were changed. Run the following command in Git Bash at the repository root, replacing `<tested commit>` with the commit tested by that full-suite result; the condition holds if there is no output:

  ```bash
  git diff --name-only <tested commit>..HEAD -- . ':!frontend' ':!docs' ':!src/web' ':!tests/api' ':!tests/unit' ':!tests/contracts'
  ```

- The backend import closure (the set of in-repository modules reachable along import relations starting from the database integration tests, the test support code and the command-line entry point) is identical module by module to the tested commit, with no difference in module composition or in the content of any module. The comparison script is not in the repository; record the script name and result in the testing notes, and treat the condition as failing when there is no script.

If both conditions hold, that result can be reused; if either fails, or files outside the directories above were changed (for example `.github/` or this file), run the full suite again on the final commit. A subset result cannot replace a full-suite result.

### labs test channel

The dedicated test environment (labs) runs the full `all`-mode suite serially on a real MySQL 8.4. The channel checks out and tests the commit that was pushed, so commit first and then push.

Prerequisite: ask the project initiator for the git host address and the `labs` account password. On first use, add the remote at the repository root and then push the branch to test:

```bash
git remote add test https://labs@<git host>/cs2-group3-se.git
git push test HEAD
```

Enter the password at the prompt on the first push; the credential manager stores it afterwards. During the push, the remote echoes the test output line by line and ends with a "完成" (done) line that gives the branch, commit, exit code and the report path on the server.

Common failures:

- When it says "已有测试在运行" (a test is already running), the branch has been updated but no test ran this time; wait for the other run to finish and push again;
- When authentication fails, check the `labs` account password and the remote address;
- When a failure occurs, locate it by the test case name in the echoed output, fix it and push again.

## Adding business test cases

Put the normal, boundary and permission-denied tests for Logic and Service in `unit/`, naming files by domain, for example `test_member_logic.py`; for an operation, check the returned View, the transaction result and the resource cleanup after a failure. Put repository SQL, atomic writes and concurrency cases in `integration/`; this directory is automatically marked `mysql` and uses the `initialized_mysql_database` fixture to prepare the structure. Concurrency cases that need to observe the lock wait timeout run `SET SESSION innodb_lock_wait_timeout = 1` directly on the taken connection, and do not need to restore it in the test case.

The summary calculations for equipment and body measurements do not connect to the database; the related normal, empty-data, duplicate-ID and cross-member cases are in `tests/unit/test_equipment_measurement_statistics.py`. At the repository root you can run `python -B -X utf8 -m examples.statistics_demo` to see the statistics output for fixed data.

The course review unit tests cover service validation, use-case retries and CLI interaction. The review integration tests use preset bookings to verify persistence, authorised pagination, account deactivation, row locks, write rollback and concurrent duplicate prevention in MySQL.

The member profile unit tests cover input validation, permissions, idempotent hits and conflicts, use-case-layer transactions and logging; the CLI interaction cases are in `test_member_cli.py` (creation, details, list filters, modification, archive and restore, and verification by request number); the integration tests use preset accounts and profiles to verify in MySQL the uniqueness-constraint replay when creation with the same request number runs concurrently; the cases for list-filter pagination, the role visibility scope, profile changes and timestamps, and the writes, permissions, retention of related data and concurrency of archive and restore are in `test_member_profile.py`.

The equipment unit tests cover input validation, the permission matrix, the state machine, lock order, use-case-layer logging and CLI interaction, and check the shape of repository SQL with a double session (`tests/unit/db/test_equipment_repo.py`); the integration tests `tests/integration/test_equipment.py` verify in MySQL that asset IDs are unique and that concurrent use of the same ID has exactly one winner, that fault records and status are written in the same transaction and fully rolled back on failure, the CHECK constraints on paired writes when completing a repair and on paired resolution fields, history ordering and the terminal scrapped state, and concurrent racing between fault reports and scrapping; `tests/integration/test_equipment_request.py` verifies row writes and replay of fault-report request numbers, verification by request number, and concurrency with the same ID.

The gym entry unit tests cover input validation, permissions, idempotent replay, same-day reuse and entry-pass deduction, use-case-layer retries and CLI interaction, and check with a double session the shape and parameters of repository SQL and the source-exclusivity validation (`tests/unit/db/test_gym_entry_repo.py`); the integration tests `tests/integration/test_gym_entries.py` verify in MySQL that concurrent entries by the same member on the same day produce only one entry, that the entry-pass balance is deducted only once, that the deduction and the operation record roll back together, that registering again on the same day keeps the first source, replay with the same ID, the source restriction for archived members, the exactly-one-of-three-source constraint and the booking uniqueness constraint, the conflict of different operators with the same ID, the deadlock retry of first-day concurrent registration, and the results ordered by commit sequence when a booking-source entry crosses with a booking cancellation or a session cancellation.

For example, the atomicity test for buying a card and taking payment should inject a fault at the payment write, then check that the order, payment and card record roll back together. API cases check HTTP fields and error actions, and use doubles to control business outcomes.
