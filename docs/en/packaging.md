# Packaging and release (Windows executables and image archives)

This page describes two kinds of release artefacts: the Windows executable lets Windows machines without a Python environment directly run the command-line interface, Web API, database tools and log queries; the Docker image archive lets the deployment machine avoid building images on site. Both are produced by the continuous integration "release build" workflow and state which commit they were built from. The browser frontend is not included in the executable; to use the system in a browser, use the image archive according to [container deployment](deployment.md).

## What the release package contains

| Content | Files | Description |
|---|---|---|
| Single-file programs | `gym-cli.exe`, `gym-web.exe`, `gym-db.exe`, `gym-logs.exe` | A single file is enough to run |
| Directory-form archives | 4 such as `gym-cli-<version>-windows-x64.zip` | After extraction, run the exe of the same name in the directory |
| Image archives | `gym-api-<version>-linux-amd64-<short commit>.tar.gz`, `gym-web-<version>-linux-amd64-<short commit>.tar.gz` | Import with `docker load` |
| Build information | `BUILD-INFO.txt`, `BUILD-INFO.json`, `SHA256SUMS-<short commit>.txt` | Commit number, version, build environment, item-by-item check results and the SHA-256 of the attachments |
| Source packages | Source code (zip), Source code (tar.gz) | Provided automatically by GitHub by tag, at the bottom of the Release page |

The four executables accept the same arguments and produce the same output as the source entry points:

| Executable | Corresponding source command | Purpose |
|---|---|---|
| `gym-cli.exe` | `python main.py` | Command-line interface |
| `gym-web.exe` | `python -m src.web.main` | Web API |
| `gym-db.exe` | `python -m src.cmd.db` | Database tools: `init`, `check`, `seed` |
| `gym-logs.exe` | `python -m src.cmd.logs` | Local log query |

## How the build information maps to a commit

The short commit number is the first 8 characters of the complete 40-character commit number used for the build. Each attachment in a Release can be traced to the commit it is based on via the following mapping:

| Attachment | Where the commit number is recorded |
|---|---|
| 4 single-file exes, 4 zips | The file name of the checksum file `SHA256SUMS-<short commit>.txt`. Each exe also carries the full commit number: open "Properties → Details", where the "备注" (Remarks) begins with `commit=`, followed by the commit number, the build time (UTC) and the Python and PyInstaller versions; "File version" and "Product version" are version numbers |
| 2 image archives | The short commit number at the end of the file name. The label named `org.opencontainers.image.revision` inside the image is the full commit number; after import, check it with `docker image inspect gym-api:<version> --format '{{index .Config.Labels "org.opencontainers.image.revision"}}'` |
| Source packages | The commit the tag points to |
| `BUILD-INFO.txt`, `BUILD-INFO.json` | `BUILD-INFO.txt`'s "Commit" line and `BUILD-INFO.json`'s `commit` field are the full commit number, and the "Short commit" line and the `commit_short` field are the short number |

The Release description also states the full and short commit numbers of the build commit.

`BUILD-INFO.txt` is written only after all three of the following checks pass and cover all artefacts, so the presence of these three files in a Release means every artefact passed the checks:

- The version file is consistent with the exe file properties, and the commit number in the properties equals the build commit;
- The packaging manifest contains no configuration files, tests or temporary files, the schema scripts and time zone data are complete, no source modules are left out of packing, and the data files contain no content resembling passwords or keys;
- All smoke test cases that do not connect to a database pass, no processes are left behind at the end, and all temporary directories extracted during this run have been deleted.

The number of artefacts that passed each kind of check is recorded in `BUILD-INFO.txt`'s "Check results" section, with details in `BUILD-INFO.json`'s `checks`.

Each line of `SHA256SUMS-<short commit>.txt` is the SHA-256 and file name of one attachment, covering the 4 single-file exes and 4 zips (the image archives are not in this list). After downloading the attachments into the same directory, verify:

```bash
sha256sum -c SHA256SUMS-<short commit number>.txt      # on Linux, macOS or Git Bash, run in the directory containing the attachments
```

When `sha256sum` is not available on Windows, compute each file with `certutil -hashfile <file name> SHA256` (or PowerShell's `Get-FileHash <file name>`) and compare. Exes built repeatedly from the same commit do not have identical checksums (the build time is recorded in the file properties); checksums are used to confirm that the downloaded files are not corrupted, and which commit an artefact corresponds to is determined by the commit number.

The version number comes from the tag the build is on: `v1.2.3` corresponds to `1.2.3`, and when the commit has no tag starting with `v`, it is `1.0.0`. The version number is written into the "File version" and "Product version" of the exes, the archive file names and the image tags. `src/web/main.py`'s FastAPI `version` is a separately written value, so change both places together when changing the version number.

## Building the Windows executable from source on a local machine

**Prerequisites**:

- A 64-bit Windows 10 or 11 system.
- A 64-bit Python 3.13 interpreter: `py -3.13 --version` can output the version. Other versions or 32-bit interpreters cannot be used to build.
- Access to PyPI; the build creates a dedicated virtual environment in `build/windows/venv` and downloads dependencies.
- At least 2 GB of free disk space; a complete build takes about 15 minutes.
- The source directory is clean: the Git checkout has no uncommitted changes (directories ignored by `.gitignore` do not count); or it is a source package downloaded from GitHub, which has no `.git`, and the commit number must be given with `--commit`.

The build does not need MySQL, Node or Docker. The smoke test runs only on the local loopback address and does not connect to a database.

**Directory**: the repository root, that is, the directory where `main.py` and `packaging/` can be seen.

**Steps**:

```bash
# Verified as executable: built in a Git checkout, with the commit number taken from the current HEAD
python -B -X utf8 packaging/windows/build.py
```

```bash
# Verified as executable: the source directory has no .git (for example an extracted source package), so the commit number is given with --commit
python -B -X utf8 packaging/windows/build.py --commit <40-character commit number>
```

When `python` does not point to Python 3.13, replace `python` in the command with `py -3.13` or the interpreter of a Python 3.13 virtual environment. `<40-character commit number>` is in the address of the commit page (`https://github.com/ZnLuAr/CS2-G3-SE/commit/<commit number>`), and in a Git checkout it can also be obtained with `git rev-parse HEAD`.

This command completes the following seven steps in order, stopping and returning that step's exit code if any step fails:

1. Create the build-dedicated virtual environment `build/windows/venv` and install the runtime dependencies and PyInstaller at the versions pinned by `packaging/windows/constraints.txt`. An existing environment is reused.
2. Package each of the 5 entry points with PyInstaller in directory form (onedir: one directory with the main program plus `_internal/`) and single-file form (onefile: one exe); the artefacts are in `dist/onedir/` and `dist/onefile/`. The 5 entry points are the 4 programs in the table above and the smoke-test-only `gym-testtool`.
3. Check that the version information in each exe's file properties is consistent with its version file, and that the commit number in the properties equals the commit of this build.
4. Check the packaging manifest of each artefact: exclusion rules, schema scripts, time zone data, module coverage, and that the data files contain no content resembling passwords or keys.
5. Smoke test: 44 test cases, each running the artefact in its own temporary directory without connecting to a database.
6. Compress the directory form of the 4 programs each into a zip and place them in `dist/zip/`.
7. When the three kinds of checks cover all artefacts and all pass, rebuild the release directory `dist/release/`: copy the 4 single-file exes and 4 zips into it and write `BUILD-INFO.txt`, `BUILD-INFO.json` and the checksum file `SHA256SUMS-<short commit>.txt`.

Once the build prerequisites are met, the previous release directory is deleted at the start of each run, and it is rebuilt by step 7 only after all seven steps succeed. So if `dist/release/` exists, the most recent run that started the build succeeded; after any step fails it does not exist, and neither the previous files nor a partially written set are left behind. When the interpreter does not match, the build prerequisites are not met (exit code 2) or the worktree has uncommitted changes (exit code 3), the build does not start and the previous release directory is kept as is; in that case it corresponds to the previous commit, as determined by the "Commit" line of `BUILD-INFO.txt`. When deleting the previous release directory fails (exit code 2), the build likewise does not start, but part of the directory may already have been deleted, so it can no longer be used as the result of the previous build.

The release directory `dist/release/` contains all files distributed with the release package, and it is exactly what continuous integration uploads and uses as Release attachments. `dist/onedir/` and `dist/onefile/` are the complete build artefacts (including the smoke-test-only `gym-testtool`), and `dist/zip/` holds the archives; intermediate files are in `build/windows/`: the build virtual environment, the generated spec (PyInstaller's packaging description file), logs and check results. Both directories are ignored by `.gitignore`.

Optional arguments: `--version 1.2.3` specifies the version number (it must match the tag of the commit the build is on); `--recreate-venv` deletes the existing build virtual environment and recreates it first; `--skip-build` skips step 2 and reuses the artefacts already in `dist/`. Reused artefacts must have been built from the commit and version number of this build: step 3 fails when the commit differs, and step 5 fails when the version number differs (the smoke test checks the file version in the exe file properties). After an interrupted build, simply run the same command again.

**Expected results**:

- Exit code 0, with the output ending with "产物清单" (artefact manifest): first the 11 files of the release directory `dist/release/` (4 single-file exes, 4 zips, 3 information files), then the 5 directory-form main programs that are not distributed with the release package and `gym-testtool.exe`.
- The smoke step lists 44 test cases, all "passed".
- The "Commit" line of `dist/release/BUILD-INFO.txt` equals `git rev-parse HEAD` (or the value given by `--commit`), the "Short commit" line is its first 8 characters, and the checksum file's name is `SHA256SUMS-<short commit>.txt`; when building in a Git checkout, "Correspondence between source and commit" states that the worktree has no uncommitted changes.
- In `dist/release/`, run `sha256sum -c SHA256SUMS-*.txt` and all 8 files show `OK`.

**Common failure handling**:

- **`构建要用 Python 3.13 的 64 位解释器`** (the build needs the 64-bit Python 3.13 interpreter): switch to `py -3.13` or the interpreter of a Python 3.13 virtual environment.
- **`构建前提不满足：无法确定构建提交`** (build precondition not met: the build commit cannot be determined): the source directory has no `.git`; add `--commit <40-character commit number>`.
- **`构建前提不满足：--commit 给出的提交（…）与这里检出的 HEAD（…）不同`** (build precondition not met: the commit given by `--commit` (…) differs from the HEAD checked out here (…)): the build builds the checked-out source; check out the commit to build first and then run it.
- **`工作树有未提交的改动，构建信息无法对应到提交`** (the worktree has uncommitted changes, so the build information cannot be mapped to a commit) (exit code 3): commit or revert the changes first. Untracked files also count as changes, while those ignored by `.gitignore` do not.
- **`构建没有开始：上一次的发布目录 … 删除失败（…）`** (the build did not start: deleting the previous release directory … failed (…)) (exit code 2): a file in `dist/release/` is in use, for example `BUILD-INFO.txt` inside it is open, or antivirus software is scanning a just-generated exe. Close the program using it and rerun the same command.
- **`构建前提不满足：标签名要形如 v1.2.3`** (build precondition not met: the tag name must look like v1.2.3): appears when the environment variable `GITHUB_REF_TYPE` is `tag` and `GITHUB_REF_NAME` is not `v` followed by 1 to 4 groups of digits; give the version number with `--version`. In a local Git checkout, a tag on HEAD that does not meet the convention is ignored, the version number is the default `1.0.0`, and the "Product version" line of `BUILD-INFO.txt` says the source is "default value".
- **`pip 安装：退出码 1`** (pip installation: exit code 1): mostly related to the network. Check `build/windows/logs/02-pip-install.log`, restore the network and rerun the same command.
- **`已安装的版本与约束不同：…`** (an installed version differs from the constraint: …): some version in the constraints file could not be installed on the current Python. Update the constraints according to the notes at the top of `packaging/windows/constraints.txt`, then add `--recreate-venv` and run again.
- **Step 4 (manifest check) stops with a non-empty `secret_pattern_findings` in the output**: password or key patterns were found in the data files of the artefact. For each item, `file` is the matched file, `pattern` is the pattern name, and `matched_length` is the length of the matched fragment (the content is not recorded); the same content is saved in the artefact's check result `build/windows/gen/inspect-<name>-<form>.json`, whose `problems` item is "数据文件里有疑似密码或密钥的内容" (data files contain content resembling passwords or keys). There are four pattern names: `json_password_field` is a `password` field with a non-empty value in JSON, `password_env_assignment` is the assignment of the three variables `DB_PASSWORD`, `TEST_DB_PASSWORD` and `GYM_JWT_SECRET`, `private_key_block` is a private key block, and `database_url_with_credentials` is a database address carrying account and password. When what is matched is a configuration or key that should not be in the package, remove its source and rebuild; when a third-party package's data file is a false positive, adjust the pattern corresponding to `packaging/windows/inspect_bundle.py`'s `SECRET_PATTERNS`, commit it and rebuild (do not add `--skip-build`: existing exes still carry the old commit number in their file properties, so step 3 would stop because of it).
- **Some smoke test cases fail**: the result details are in `build/windows/gen/smoke-results.json`'s `details`, and each test case has its checks and command output. Possible causes: antivirus software blocked or quarantined a single-file exe; a process with the same name left over from a previous run (check `gym-web.exe` and `gym-testtool.exe` in Task Manager). When the process of a test case does not finish within the time limit, it and its child processes are forcibly terminated, the test case is recorded as failed, and the following test cases still run. After handling it, add `--skip-build` and rerun, which redoes only the part from step 3.
- **Step 3 reports `exe 文件属性里的提交号（…）不是本次构建的提交` (the commit number in the exe file properties (…) is not the commit of this build)**, or **step 7 reports `构建信息没有写出：有记录属于别的提交` (the build information was not written: a record belongs to another commit)**: the artefacts (or archives) reused by `--skip-build` were not built from the current commit and version number. Remove `--skip-build` and rebuild.

## Using the Windows executable

**Prerequisites**: a reachable MySQL 8.4, and an account with table-creation permission on that database (permission requirements in [installation and test commands](README.md#installation-and-test-commands)).

**Configuration file**: copy `config.json.example` to `config.json` and fill in the database connection. The executable reads `config.json` from the current directory at startup, not from the directory where the exe is located. `gym-cli.exe`, `gym-db.exe` and `gym-logs.exe` can specify the path with `--config`, and `gym-logs.exe` must have `--config`; `gym-web.exe` does not have this argument and must be started in the directory containing `config.json`. Operation logs are written to `config.json`'s directory under `logs/`.

**Directory**: a dedicated working directory containing `config.json` and the executable. For the single-file form, place the exe itself; for the directory form, extract the zip first and place the whole directory together — do not take only the main program. In both forms, the Web API must be started in the directory containing `config.json`.

**Steps** (PowerShell, taking the single-file form as an example):

```powershell
# Planned, not yet verified
.\gym-db.exe init --config config.json      # create tables in the empty database
$env:GYM_JWT_SECRET = "<random value of at least 32 bytes>"
.\gym-web.exe                               # Web API, listening on config.json's web.host and web.port
.\gym-cli.exe --config config.json          # command-line interface
```

The main program of the directory form is in the extracted directory; replace `.\gym-<name>.exe` in the commands with `.\gym-<name>\gym-<name>.exe`, for example `.\gym-db\gym-db.exe init --config config.json`, `.\gym-web\gym-web.exe` and `.\gym-cli\gym-cli.exe --config config.json`.

`GYM_JWT_SECRET` is the signing key of access tokens, required by the Web API and valid only for the window that sets it; for how to generate it, see [Start the Web API](README.md#start-the-web-api). The database password can be written in `config.json`'s `database.password`, or left empty and provided by the `DB_PASSWORD` environment variable.

**Expected results**: `init` outputs `✓ 成功创建 … 张表`; after startup, the Web API listens on the address specified by `config.json`'s `web.host` and `web.port` (in `config.json.example`, port 8000 of `127.0.0.1`), and opening `http://127.0.0.1:8000/docs` in a browser shows the API description page; the command-line interface shows "健身房管理系统" and the two options "1 登录" and "0 退出".

**Differences between the two forms**:

| | Directory form (onedir) | Single-file form (onefile) |
|---|---|---|
| Distribution | Copy the whole directory together | One file |
| Startup | Run directly | Extracts to `%TEMP%` before each run and deletes it after a normal exit |
| Number of processes | 1 | 2 (bootstrap program and the actually running child process) |
| Forced termination | Ends that process | If only the bootstrap program is ended, the child process keeps running |
| Chance of antivirus false positives | Relatively low | Relatively high |
| Startup time | Short | Long: extract first, then start, on each run |

**Things to know about running**:

- All four programs are console programs, run in PowerShell or Command Prompt. Double-clicking `gym-web.exe` opens a console window to run the service.
- Output is UTF-8 when piped or redirected to a file. When piping output in Windows PowerShell, first run `[Console]::OutputEncoding = [System.Text.Encoding]::UTF8`, otherwise Chinese is displayed as garbled text.
- `gym-cli.exe --tui` behaves the same as the source entry, outputting `TUI 尚未就绪，请使用默认 CLI 启动。` and returning 1. The terminal interface dependencies are not packaged.
- The executable is not code-signed. When an exe downloaded from the internet is run for the first time, Windows SmartScreen shows "Windows protected your PC"; click "More info" and then "Run anyway"; exes obtained by extracting the zip also carry the download mark.

**Common failure handling**:

- **`启动失败：找不到配置文件：config.json`** (the database tools output `操作失败：找不到配置文件：config.json`): there is no `config.json` in the current directory. Switch to the directory containing it to start, or specify it with `--config`.
- **`启动失败：数据库连接失败`** (the database tools output `数据库错误：数据库连接失败`): check the MySQL service and the connection information in `config.json`.
- **The Web API outputs a traceback ending with `Application startup failed. Exiting.`**: the cause is in the last line of the traceback. When `GYM_JWT_SECRET` is not set, it is `请设置 Web API 签名密钥环境变量：GYM_JWT_SECRET`; when the database cannot be reached, it is `数据库连接失败`. Handle it and restart.
- **The single-file exe does nothing after double-clicking or is deleted by antivirus software**: check the antivirus quarantine area; switch to the directory form.

## Continuous integration: release build workflow

The workflow file is `.github/workflows/release.yml`, named "发布构建" (Release build) on the repository's Actions page. Three trigger methods:

- Pushing a tag starting with `v`: runs all three jobs, building all artefacts on the commit the tag points to and creating a draft Release.
- A PR submitted against `dev` that changes `packaging/`, this workflow file, `Dockerfile`, `frontend/Dockerfile` or `compose.yml`: runs only the `exe` and `images` jobs, to verify the build itself. The path filter looks at the diff of the whole PR relative to `dev`, not at what an individual commit changed, so such a PR re-runs on every push. The artefacts are kept only as workflow artefacts of that run, images are not pushed to any registry, and no Release is created.
- Manual run: select a branch or tag (a commit number cannot be entered directly), run only the first two jobs, and do not create a Release. GitHub only allows manually triggering workflows that already exist on the default branch (in this repository, `main`), so this file can only be run manually after it is merged into the default branch; the command is in "Rebuilding on a specified commit" below.

| Job | Runtime environment and time limit | What it does | Artefacts |
|---|---|---|---|
| `exe` | `windows-latest`, 60 minutes | Runs the same build command as on a local machine | `windows-x64`: the 11 files of the release directory `dist/release/` |
| `images` | `ubuntu-24.04`, 40 minutes | Checks the version number given by the tag name by the same rule as the build script; builds `gym-api:<version>` and `gym-web:<version>` and exports them as image archives; after deleting the local images, reads back the archives to check the image ID, the `linux/amd64` platform and the label recording the commit number; then creates containers according to `compose.yml` and checks that they use the imported images | `docker-images`: `gym-api-<version>-linux-amd64-<short commit>.tar.gz`, `gym-web-<version>-linux-amd64-<short commit>.tar.gz` |
| `release` | `ubuntu-24.04`, 20 minutes | Checks that the commit number in the build information equals the commit of this run, that the commit short numbers in the checksum file and the image archive file names match it, and that the attachments match the checksum file; writes the release notes; creates a draft Release after checking that the tag still points to this commit, with all artefacts attached | Draft Release |

The `release` job only runs when a tag is pushed, and uses the workflow's built-in `GITHUB_TOKEN`, requiring no additional secrets configuration. The `images` and `release` jobs are fixed on `ubuntu-24.04`.

In manual runs on PRs and branches, the version number is `1.0.0`; the commit number in the build information is the commit GitHub checked out for this run: for a PR, the merge commit of the PR head commit merged into `dev`, and for a manual run, the commit the selected branch or tag points to. The short commit number in the file names is also that commit's short number, so in a run triggered by a PR it is the short number of the merge commit, not of the PR head commit. Build artefacts are kept for 14 days in the Artifacts of that run's page.

**Tagging and generating a draft Release**:

**Prerequisites**: the commit to release has been merged into `main` and passed the full suite of the dedicated test environment, and the version number and release content are confirmed; the tag name is `v` followed by 1 to 4 groups of digits (each group no more than 65535), for example `v1.0.0`; `gh` is installed locally and logged in (only needed to view results).

**Directory**: the repository root.

**Steps**:

```bash
# Planned, not yet verified
git tag v1.0.0 <commit to release>               # lightweight tag: do not add -a or -s
git push origin v1.0.0
gh run list --workflow release.yml --limit 3     # wait until this run's status becomes completed
gh run view <run number>                         # check the conclusions of the three jobs
gh release view v1.0.0                           # check the draft and attachments
```

Use lightweight tags, without `-a` or `-s`. With annotated tags, the commit number provided by continuous integration may be the tag object rather than the commit it points to, in which case the build reports "environment variable GITHUB_SHA (…) differs from the build commit (…)" and fails.

**Expected results**: all three jobs of that run succeed. The Releases page shows a draft titled `v1.0.0` with 13 attachments: 4 exes, 4 zips, `BUILD-INFO.txt`, `BUILD-INFO.json`, the checksum file `SHA256SUMS-<short commit>.txt` and 2 image archives; the description states the full and short commit numbers of the build commit, the purpose of each attachment and how to import the image archives. After checking, click Publish release on the Releases page to publish; the source packages are provided automatically by GitHub by tag.

**Common failure handling**:

- **The `release` job reports "tag … already has a Release"**: this tag already has a draft or published Release, and the workflow neither changes nor deletes it. To regenerate it, first delete the old draft on the Releases page, then see which commit the tag now points to: when the tag still points to the commit of that run, click Re-run all jobs for that run; when the tag has moved to another commit, the rerun stops at the tag check (reporting "tag … now points to …"), so instead re-push the tag and let a new run generate it. When only individual attachments are missing, edit them manually on the page.
- **The `release` job reports "tag … now points to …, which differs from the commit built in this run …" or "tag … no longer exists"**: during the build and upload, the tag was moved to another commit or deleted, so the attachments do not match the source packages under the tag, and no Release is created. Re-push the tag and let a new run build and generate it; do not click Re-run on the old run.
- **The `exe` job fails or times out**: download the `windows-x64-logs` artefact of that run, which contains the logs and check results of each step (version check, manifest check, smoke results); how to investigate is the same as "Common failure handling" for the local build.
- **The `exe` job reports "tag name must look like v1.2.3" or "each group of the version number must not exceed 65535", and the `images` job reports "tag name must look like v1.2.3"**: the tag name does not follow the convention: `v` followed by 1 to 4 groups of digits, each group no more than 65535. Create a new tag with a conforming name, and pushing it triggers the workflow again.
- **Multiple tags pushed at once and no run triggered**: GitHub does not generate events when more than 3 tags are pushed at once. Push the tags in several batches of no more than 3 each.
- **`gh workflow run` reports `workflow release.yml not found on the default branch`**: manual runs can only trigger workflows that already exist on the default branch (`main`), and this file has not yet been merged into the default branch. Run it manually after it is merged.

**Rebuilding on a specified commit**: the workflow has no separate argument for specifying a commit and builds the commit the tag points to; to make a commit produce this set of attachments, put the tag on it. There are three cases:

- Using a different commit with the same tag name: when a draft Release already exists on this tag, first delete it on the Releases page, then delete the remote and local tags, then tag the new commit according to the steps above and push.
- Generating the attachments once more for the same commit: when the tag still points to this commit and a draft Release already exists on it, first delete the draft on the Releases page, then click Re-run all jobs on that run's page. The rerun still uses the commit of the original run, and the attachment file names do not change.
- Only verifying the build without generating a Release: run it manually. The artefacts are kept only as workflow artefacts of that run, and there are no source packages.

```bash
# Planned, not yet verified
git push origin :refs/tags/v1.0.0      # delete the remote tag
git tag -d v1.0.0                      # delete the local tag
gh workflow run release.yml --ref dev  # manual run; replace the value after --ref with a branch or tag name
```

A published Release does not have its tag deleted: create a new tag with a different version number.

## Deploying with image archives

**Prerequisites**: Docker Engine and Docker Compose v2 are installed on the target machine; there is a checkout of the repository at the same commit as the image archives (`docker compose` needs `compose.yml`); `.env` and `config.json` are prepared according to steps 1 and 2 in [container deployment](deployment.md).

**Directory**: the repository root, where the image archives are also placed.

**Steps** (using version `1.0.0` as an example):

```bash
# Planned, not yet verified
docker load -i gym-api-1.0.0-linux-amd64-<short commit number>.tar.gz
docker load -i gym-web-1.0.0-linux-amd64-<short commit number>.tar.gz
docker tag gym-api:1.0.0 gym-api:latest
docker tag gym-web:1.0.0 gym-web:latest
docker compose up -d --no-build
```

**Expected results**: the two `docker load` commands output `Loaded image: gym-api:1.0.0` and `Loaded image: gym-web:1.0.0` respectively; the behaviour after startup is the same as step 3 of [container deployment](deployment.md).

A few notes:

- `compose.yml`'s `api` and `web` services only specify how to build and do not write image names. Compose looks for `gym-api` and `gym-web` by "project name-service name", which without a tag means `gym-api:latest` and `gym-web:latest`; the tags after importing image archives carry version numbers, so `docker tag` is needed first.
- `--no-build` makes Compose report an error directly when the image does not exist, rather than building on site.
- The image archives' `gym-web` is built for the root path (`VITE_BASE=/`), corresponding to the standalone form. When publishing through a front gateway under the `/gym/` path, rebuild the `web` image according to [container deployment](deployment.md) instead of using the one in the image archives.
- The database container uses the official image `mysql:8.4`, pulled by Compose and not included in the image archives.

## Script overview

Files under `packaging/windows/`:

| File | Responsibility |
|---|---|
| `build.py` | Entry point, calling the scripts below in order |
| `common.py` | Shared rules for obtaining paths, commit numbers and version numbers, the short commit number and checksum file name, and builder information |
| `constraints.txt` | Pinned versions of all dependencies in the build virtual environment |
| `create_venv.py` | Create the build virtual environment and install dependencies |
| `build_exe.py`, `gym.spec.tpl` | Generate the version file and spec, and call PyInstaller to package one entry point |
| `make_version_info.py` | Generate the version information in the exe file properties, including the commit number |
| `check_version_files.py` | Consistency check between version files and exe file properties |
| `inspect_bundle.py` | Packaging manifest check |
| `smoke.py` | Smoke test that does not connect to a database |
| `make_archives.py` | Compress the directory form into zips |
| `write_build_info.py` | Summarise check results and write the three information files |
| `launchers/*.py` | Launch scripts of the 5 entry points; `testtool_launcher.py` is used only for the smoke test |
