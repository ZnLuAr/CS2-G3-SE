# 打包与发布（Windows 可执行文件与镜像包）

> English version: [en/packaging.md](en/packaging.md)

本页说明两类发布物：Windows 可执行文件让没有 Python 环境的 Windows 机器直接运行命令行界面、Web API、数据库工具和日志查询；Docker 镜像包让部署机器不必现场构建镜像。两者都由持续集成的「发布构建」工作流产出，并写明基于哪次提交构建。浏览器前端不在可执行文件里，要在浏览器里使用系统，按[容器部署](./deployment.md)使用镜像包。

## 发布包里有什么

| 内容 | 文件 | 说明 |
|---|---|---|
| 单文件程序 | `gym-cli.exe`、`gym-web.exe`、`gym-db.exe`、`gym-logs.exe` | 单个文件即可运行 |
| 目录形态压缩包 | `gym-cli-<版本>-windows-x64.zip` 等 4 个 | 解压后运行目录里的同名 exe |
| 镜像包 | `gym-api-<版本>-linux-amd64-<提交短号>.tar.gz`、`gym-web-<版本>-linux-amd64-<提交短号>.tar.gz` | 用 `docker load` 导入 |
| 构建信息 | `BUILD-INFO.txt`、`BUILD-INFO.json`、`SHA256SUMS-<提交短号>.txt` | 提交号、版本、构建环境、逐项核对结果和附件的 SHA-256 |
| 源码包 | Source code (zip)、Source code (tar.gz) | GitHub 按标签自动提供，在 Release 页面底部 |

四个可执行文件与源码入口的参数和输出相同：

| 可执行文件 | 对应的源码命令 | 用途 |
|---|---|---|
| `gym-cli.exe` | `python main.py` | 命令行界面 |
| `gym-web.exe` | `python -m src.web.main` | Web API |
| `gym-db.exe` | `python -m src.cmd.db` | 数据库工具：`init`、`check`、`seed` |
| `gym-logs.exe` | `python -m src.cmd.logs` | 本机日志查询 |

## 构建信息怎么对应到提交

提交短号是构建所用的 40 位完整提交号开头的 8 位。Release 里的每个附件按下面的对应关系找到它基于哪次提交：

| 附件 | 提交号记在哪里 |
|---|---|
| 4 个单文件 exe、4 个 zip | 校验和文件 `SHA256SUMS-<提交短号>.txt` 的文件名。每个 exe 还带着完整提交号：打开「属性 → 详细信息」，「备注」以 `commit=` 开头，后面是提交号、构建时间（世界时）、Python 与 PyInstaller 版本；「文件版本」和「产品版本」是版本号 |
| 2 个镜像包 | 文件名末尾的提交短号。镜像里名为 `org.opencontainers.image.revision` 的标签（label）是完整提交号，导入后用 `docker image inspect gym-api:<版本> --format '{{index .Config.Labels "org.opencontainers.image.revision"}}'` 查看 |
| 源码包 | 标签指向的提交 |
| `BUILD-INFO.txt`、`BUILD-INFO.json` | `BUILD-INFO.txt` 的「提交」一行和 `BUILD-INFO.json` 的 `commit` 字段是完整提交号，「提交短号」一行和 `commit_short` 字段是短号 |

Release 的说明里也写着构建提交的完整提交号和短号。

`BUILD-INFO.txt` 在下面三种核对全部通过、并且覆盖全部产物之后才写出，所以 Release 里有这三个文件，就表示每个产物都通过了核对：

- 版本文件与 exe 文件属性一致，属性里的提交号等于构建提交；
- 打包清单里没有配置文件、测试和临时文件，结构脚本与时区数据齐全，源码模块没有漏打包，数据文件里没有疑似密码或密钥的内容；
- 不连数据库的冒烟全部用例通过，收尾时没有残留进程，本次运行解压出的临时目录都已删除。

每种核对通过了多少个产物记在 `BUILD-INFO.txt` 的「核对结果」一节，明细在 `BUILD-INFO.json` 的 `checks`。

`SHA256SUMS-<提交短号>.txt` 每行是一个附件的 SHA-256 和文件名，对应 4 个单文件 exe 和 4 个 zip（镜像包不在这份清单里）。把附件下载到同一目录后核对：

```bash
sha256sum -c SHA256SUMS-<提交短号>.txt      # Linux、macOS 或 Git Bash，在放有附件的目录里执行
```

Windows 上没有 `sha256sum` 时，用 `certutil -hashfile 文件名 SHA256`（或 PowerShell 的 `Get-FileHash 文件名`）逐个计算后对照。同一提交重复构建得到的 exe 校验和并不相同（文件属性里记着构建时间），校验和用来确认下载的文件没有损坏；产物对应哪次提交以提交号为准。

版本号取自构建所在的标签：`v1.2.3` 对应 `1.2.3`，提交上没有 `v` 开头的标签时是 `1.0.0`。版本号写进 exe 的「文件版本」「产品版本」、压缩包文件名和镜像标签。`src/web/main.py` 里 FastAPI 的 `version` 是单独写的一个值，改动版本号时两处一起改。

## 本机从源码构建 Windows 可执行文件

**前提**：

- Windows 10 或 11 的 64 位系统。
- Python 3.13 的 64 位解释器：`py -3.13 --version` 能输出版本。其他版本或 32 位的解释器不能用来构建。
- 能访问 PyPI，构建时要在 `build/windows/venv` 新建一个专用虚拟环境并下载依赖。
- 磁盘剩余空间至少 2 GB；一次完整构建约 15 分钟。
- 源码目录是干净的：Git 检出没有未提交的改动（被 `.gitignore` 忽略的目录不算）；或者是从 GitHub 下载的源码包，这种目录没有 `.git`，要用 `--commit` 给出提交号。

构建不需要 MySQL、Node 或 Docker。冒烟只在本机回环地址上运行，不连数据库。

**所在目录**：仓库根目录，即能看到 `main.py` 和 `packaging/` 的目录。

**步骤**：

```bash
# 已验证可执行：在 Git 检出里构建，提交号取当前 HEAD
python -B -X utf8 packaging/windows/build.py
```

```bash
# 已验证可执行：源码目录没有 .git（例如解压的源码包），提交号用 --commit 给出
python -B -X utf8 packaging/windows/build.py --commit <40 位提交号>
```

`python` 指向的不是 Python 3.13 时，把命令里的 `python` 换成 `py -3.13`，或一个 Python 3.13 虚拟环境的解释器。`<40 位提交号>` 在提交页面的地址里（`https://github.com/ZnLuAr/CS2-G3-SE/commit/<提交号>`），Git 检出里也可以用 `git rev-parse HEAD` 取得。

这条命令依次完成下面七步，任何一步失败就停下并返回该步的退出码：

1. 新建构建专用虚拟环境 `build/windows/venv`，按 `packaging/windows/constraints.txt` 固定的版本安装运行依赖和 PyInstaller。已有的环境沿用。
2. 用 PyInstaller 把 5 个入口各打成目录形态（onedir：一个目录，主程序加 `_internal/`）和单文件形态（onefile：一个 exe），产物在 `dist/onedir/` 和 `dist/onefile/`。5 个入口是上表的 4 个程序和冒烟专用的 `gym-testtool`。
3. 核对每个 exe 文件属性里的版本信息与它的版本文件一致，属性里的提交号等于本次构建的提交。
4. 核对每个产物的打包清单：排除规则、结构脚本、时区数据、模块覆盖，以及数据文件里没有疑似密码或密钥的内容。
5. 冒烟：44 个用例，每个用例在自己的临时目录里运行产物，不连数据库。
6. 把 4 个程序的目录形态各压成一个 zip，放在 `dist/zip/`。
7. 三种核对覆盖了全部产物并且全部通过时，重建发布目录 `dist/release/`：把 4 个单文件 exe 和 4 个 zip 复制进去，写 `BUILD-INFO.txt`、`BUILD-INFO.json` 和校验和文件 `SHA256SUMS-<提交短号>.txt`。

构建前提满足后，每次运行开始时先删除上一次的发布目录，七步全部成功后由第 7 步重建。所以 `dist/release/` 存在，就表示最近一次开始构建的运行成功，任何一步失败后它都不存在，不会留着上一次的文件或只写了一部分。解释器不符、构建前提不满足（退出码 2）或工作树有未提交的改动（退出码 3）时构建没有开始，上一次的发布目录原样保留；这时它对应上一次的提交，以 `BUILD-INFO.txt` 的「提交」一行为准。上一次的发布目录删除失败时（退出码 2）构建同样没有开始，但目录里可能已经删掉了一部分，不能再当作上一次构建的结果使用。

发布目录 `dist/release/` 里是随发布包分发的全部文件，持续集成上传和 Release 附件用的就是它。`dist/onedir/`、`dist/onefile/` 是完整的构建产物（含冒烟专用的 `gym-testtool`），`dist/zip/` 是压缩包；中间文件在 `build/windows/`：构建虚拟环境、生成的 spec（PyInstaller 的打包描述文件）、日志、核对结果。两个目录都被 `.gitignore` 忽略。

可选参数：`--version 1.2.3` 指定版本号（要与构建所在提交的标签一致）；`--recreate-venv` 先删除已有的构建虚拟环境再重建；`--skip-build` 跳过第 2 步、沿用 `dist/` 里已有的产物。沿用的产物必须是本次构建的提交和版本号构建的：提交不同时第 3 步失败，版本号不同时第 5 步失败（冒烟核对 exe 文件属性里的文件版本）。构建中断后重跑同一条命令即可。

**预期结果**：

- 退出码 0，输出以「产物清单」结束：先列发布目录 `dist/release/` 的 11 个文件（4 个单文件 exe、4 个 zip、3 个信息文件），再列不随发布包分发的 5 个目录形态主程序和 `gym-testtool.exe`。
- 冒烟一步列出 44 个用例，全部是「通过」。
- `dist/release/BUILD-INFO.txt` 的「提交」一行等于 `git rev-parse HEAD`（或 `--commit` 给的值），「提交短号」一行是它的前 8 位，校验和文件的文件名是 `SHA256SUMS-<提交短号>.txt`；在 Git 检出里构建时，「源码与提交的对应关系」写明工作树没有未提交的改动。
- 在 `dist/release/` 里执行 `sha256sum -c SHA256SUMS-*.txt`，8 个文件都是 `OK`。

**常见失败处理**：

- **`构建要用 Python 3.13 的 64 位解释器`**：换用 `py -3.13` 或 Python 3.13 虚拟环境的解释器。
- **`构建前提不满足：无法确定构建提交`**：源码目录没有 `.git`，加 `--commit <40 位提交号>`。
- **`构建前提不满足：--commit 给出的提交（…）与这里检出的 HEAD（…）不同`**：构建的是检出的源码，先检出要构建的提交再运行。
- **`工作树有未提交的改动，构建信息无法对应到提交`**（退出码 3）：先提交或还原改动。未跟踪的文件也算改动，被 `.gitignore` 忽略的不算。
- **`构建没有开始：上一次的发布目录 … 删除失败（…）`**（退出码 2）：`dist/release/` 里有文件被占用，例如打开着里面的 `BUILD-INFO.txt`，或杀毒软件正在扫描刚生成的 exe。关闭占用它的程序后重跑同一条命令。
- **`构建前提不满足：标签名要形如 v1.2.3`**：环境变量 `GITHUB_REF_TYPE` 是 `tag`、`GITHUB_REF_NAME` 不是 `v` 加 1 到 4 段数字时出现，用 `--version` 给出版本号。本机的 Git 检出里，HEAD 上不合约定的标签会被忽略，版本号是默认值 `1.0.0`，`BUILD-INFO.txt` 的「产品版本」一行写着来源是「默认值」。
- **`pip 安装：退出码 1`**：多与网络有关。看 `build/windows/logs/02-pip-install.log`，恢复网络后重跑同一条命令。
- **`已安装的版本与约束不同：…`**：约束文件里的某个版本在当前的 Python 上没有装上。按 `packaging/windows/constraints.txt` 顶部注释的说明更新约束，再加 `--recreate-venv` 重跑。
- **第 4 步（清单核对）停下，输出里的 `secret_pattern_findings` 不是空列表**：产物的数据文件里查到了密码、密钥的样式。每一项的 `file` 是命中的文件，`pattern` 是样式名，`matched_length` 是命中片段的长度（不记录内容）；同样的内容保存在该产物的核对结果 `build/windows/gen/inspect-<名称>-<形态>.json` 里，它的 `problems` 一项是「数据文件里有疑似密码或密钥的内容」。样式名有四种：`json_password_field` 是 JSON 里取值非空的 `password` 字段，`password_env_assignment` 是 `DB_PASSWORD`、`TEST_DB_PASSWORD`、`GYM_JWT_SECRET` 三个变量的赋值，`private_key_block` 是私钥块，`database_url_with_credentials` 是带账号密码的数据库地址。命中的是不该进包的配置或密钥时，去掉它的来源后重新构建；是第三方包的数据文件被误报时，调整 `packaging/windows/inspect_bundle.py` 里 `SECRET_PATTERNS` 对应的样式，提交后重新构建（不加 `--skip-build`：已有 exe 的文件属性里还是旧的提交号，第 3 步会因此停下）。
- **冒烟有用例失败**：结果明细在 `build/windows/gen/smoke-results.json` 的 `details`，每个用例有检查项和命令输出。可能的原因有：杀毒软件拦截或隔离了单文件 exe；上一次运行留下的同名进程（在任务管理器里查 `gym-web.exe`、`gym-testtool.exe`）。某个用例的进程超过限定时间没有结束时，它和它的子进程被强制结束，这个用例记为失败，后面的用例照常运行。处理后加 `--skip-build` 重跑，只重做第 3 步起的部分。
- **第 3 步报 `exe 文件属性里的提交号（…）不是本次构建的提交`**，或**第 7 步报 `构建信息没有写出：有记录属于别的提交`**：`--skip-build` 沿用的产物（或压缩包）不是当前提交、当前版本号构建的。去掉 `--skip-build` 重新构建。

## 使用 Windows 可执行文件

**前提**：一台能访问的 MySQL 8.4，以及对该库有建表权限的账号（权限要求见[安装与测试命令](./README.md#安装与测试命令)）。

**配置文件**：把 `config.json.example` 复制为 `config.json` 并填写数据库连接。可执行文件从启动时的当前目录读 `config.json`，不是从 exe 所在目录读。`gym-cli.exe`、`gym-db.exe`、`gym-logs.exe` 可以用 `--config` 指定路径，`gym-logs.exe` 必须带 `--config`；`gym-web.exe` 没有这个参数，要在放有 `config.json` 的目录里启动。操作日志写在 `config.json` 所在目录的 `logs/` 下。

**所在目录**：一个专门的工作目录，里面放 `config.json` 和可执行文件。单文件形态放 exe 本身；目录形态先解压 zip，整个目录一起放，不能只拿主程序。两种形态下 Web API 都要在放有 `config.json` 的目录里启动。

**步骤**（PowerShell，以单文件形态为例）：

```powershell
# 计划中，尚未验证
.\gym-db.exe init --config config.json      # 在空数据库里建表
$env:GYM_JWT_SECRET = "<至少 32 字节的随机值>"
.\gym-web.exe                               # Web API，监听 config.json 的 web.host 与 web.port
.\gym-cli.exe --config config.json          # 命令行界面
```

目录形态的主程序在解压出来的目录里，命令里的 `.\gym-<名称>.exe` 换成 `.\gym-<名称>\gym-<名称>.exe`，例如 `.\gym-db\gym-db.exe init --config config.json`、`.\gym-web\gym-web.exe`、`.\gym-cli\gym-cli.exe --config config.json`。

`GYM_JWT_SECRET` 是访问令牌的签名密钥，Web API 必需，只对设置它的那个窗口有效，生成方法见[启动 Web API](./README.md#启动-web-api)。数据库密码可以写在 `config.json` 的 `database.password`，也可以留空后用环境变量 `DB_PASSWORD` 提供。

**预期结果**：`init` 输出 `✓ 成功创建 … 张表`；Web API 启动后监听 `config.json` 里 `web.host`、`web.port` 指定的地址（`config.json.example` 里是 `127.0.0.1` 的 8000 端口），浏览器打开 `http://127.0.0.1:8000/docs` 是接口说明页；命令行界面显示「健身房管理系统」和「1 登录」「0 退出」两个选项。

**两种形态的差别**：

| | 目录形态（onedir） | 单文件形态（onefile） |
|---|---|---|
| 分发 | 整个目录一起复制 | 一个文件 |
| 启动 | 直接运行 | 每次运行先解压到 `%TEMP%`，正常退出后删除 |
| 进程数 | 1 | 2（引导程序和实际运行的子进程） |
| 强制结束 | 结束该进程 | 只结束引导程序时，子进程会继续运行 |
| 被杀毒软件误报的可能 | 较低 | 较高 |
| 启动耗时 | 短 | 长：每次运行先解压，再启动 |

**运行时需要知道的几件事**：

- 四个程序都是控制台程序，在 PowerShell 或命令提示符里运行。双击 `gym-web.exe` 会打开一个控制台窗口来运行服务。
- 输出接到管道或重定向到文件时是 UTF-8。在 Windows PowerShell 里把输出接给管道时，先执行 `[Console]::OutputEncoding = [System.Text.Encoding]::UTF8`，否则中文显示为乱码。
- `gym-cli.exe --tui` 与源码入口相同，输出 `TUI 尚未就绪，请使用默认 CLI 启动。` 并返回 1。终端界面的依赖没有打进包里。
- 可执行文件没有代码签名。从网上下载的 exe 首次运行时，Windows SmartScreen 显示「Windows 已保护你的电脑」，点「更多信息」再点「仍要运行」；解压 zip 得到的 exe 同样带下载标记。

**常见失败处理**：

- **`启动失败：找不到配置文件：config.json`**（数据库工具输出 `操作失败：找不到配置文件：config.json`）：当前目录没有 `config.json`。换到放有它的目录启动，或用 `--config` 指定。
- **`启动失败：数据库连接失败`**（数据库工具输出 `数据库错误：数据库连接失败`）：检查 MySQL 服务和 `config.json` 的连接信息。
- **Web API 输出一段回溯，最后是 `Application startup failed. Exiting.`**：原因在回溯最后一行。没有设置 `GYM_JWT_SECRET` 时是 `请设置 Web API 签名密钥环境变量：GYM_JWT_SECRET`，连不上数据库时是 `数据库连接失败`。处理后重新启动。
- **单文件 exe 双击后没有反应或被杀毒软件删除**：查看杀毒软件的隔离区；改用目录形态。

## 持续集成：发布构建工作流

工作流文件是 `.github/workflows/release.yml`，在仓库的 Actions 页面里名为「发布构建」。三种触发方式：

- 推送 `v` 开头的标签：执行全部三个作业，构建标签指向的提交上的全部产物并创建草稿 Release。
- 向 `dev` 提交的 PR 改动了 `packaging/`、这个工作流文件、`Dockerfile`、`frontend/Dockerfile` 或 `compose.yml`：只执行 `exe` 和 `images` 两个作业，用来验证构建本身。路径过滤看的是整个 PR 相对 `dev` 的差异，不看单个提交改了什么，所以这样的 PR 每次推送都会重新运行。产物只作为该次运行的工作流产物保留，镜像不推送到任何仓库，不创建 Release。
- 手动运行：选一个分支或标签（不能直接填提交号），只执行前两个作业，不创建 Release。GitHub 只允许手动触发默认分支（本仓库是 `main`）上已有的工作流，所以这个文件合入默认分支之后才能手动运行，命令见下文「在指定提交上重新构建」。

| 作业 | 运行环境与时限 | 做什么 | 产物 |
|---|---|---|---|
| `exe` | `windows-latest`，60 分钟 | 执行与本机相同的一条构建命令 | `windows-x64`：发布目录 `dist/release/` 的 11 个文件 |
| `images` | `ubuntu-24.04`，40 分钟 | 按构建脚本的同一条规则核对标签名给出的版本号；构建 `gym-api:<版本>`、`gym-web:<版本>` 并导出成镜像包；删除本机镜像后回读镜像包，核对镜像 ID、平台 `linux/amd64` 和记录提交号的标签；再按 `compose.yml` 创建容器，核对容器用的是导入的镜像 | `docker-images`：`gym-api-<版本>-linux-amd64-<提交短号>.tar.gz`、`gym-web-<版本>-linux-amd64-<提交短号>.tar.gz` |
| `release` | `ubuntu-24.04`，20 分钟 | 核对构建信息里的提交号等于本次运行的提交、校验和文件与镜像包文件名里的提交短号与之一致、附件与校验和文件一致；写发布说明；核对标签仍指向这个提交后创建草稿 Release，附上全部产物 | 草稿 Release |

`release` 作业只在推送标签时执行，用的是工作流自带的 `GITHUB_TOKEN`，不需要另外配置 secrets。`images` 和 `release` 两个作业固定在 `ubuntu-24.04` 上。

PR 与分支上的手动运行里，版本号是 `1.0.0`；构建信息里的提交号是 GitHub 为这次运行检出的提交：PR 是 PR 的头提交并入 `dev` 后的合并提交，手动运行是所选分支或标签指向的提交。文件名里的提交短号也是这个提交的短号，所以 PR 触发的运行里，它是合并提交的短号，不是 PR 头提交的短号。构建产物在该次运行页面的 Artifacts 里保留 14 天。

**打标签并生成草稿 Release**：

**前提**：要发布的提交已经合入 `main` 并通过专用测试环境的全套测试，版本号与发布内容已经确认；标签名是 `v` 加 1 到 4 段数字（每一段不超过 65535），例如 `v1.0.0`；本机装了 `gh` 并已登录（只在查看结果时需要）。

**所在目录**：仓库根目录。

**步骤**：

```bash
# 计划中，尚未验证
git tag v1.0.0 <要发布的提交号>                    # 轻量标签：不加 -a、-s
git push origin v1.0.0
gh run list --workflow release.yml --limit 3     # 等这次运行的状态变成 completed
gh run view <运行编号>                            # 查看三个作业的结论
gh release view v1.0.0                           # 查看草稿与附件
```

用轻量标签，不加 `-a` 或 `-s`。附注标签下持续集成提供的提交号可能是标签对象而不是它指向的提交，这时构建报「环境变量 GITHUB_SHA（…）与构建提交（…）不同」并失败。

**预期结果**：该次运行的三个作业都成功。Releases 页面出现标题为 `v1.0.0` 的草稿，带 13 个附件：4 个 exe、4 个 zip、`BUILD-INFO.txt`、`BUILD-INFO.json`、校验和文件 `SHA256SUMS-<提交短号>.txt` 和 2 个镜像包；说明里写着构建提交的完整提交号和短号、各附件的用途和镜像包的导入方法。核对后在 Releases 页面点 Publish release 发布；源码包由 GitHub 按标签自动提供。

**常见失败处理**：

- **`release` 作业报「标签 … 已经有 Release」**：这个标签上已经有一个草稿或已发布的 Release，工作流不修改也不删除它。要重新生成，先在 Releases 页面删掉旧的草稿，再看标签现在指向哪个提交：标签还指向那次运行的提交时，对该次运行点 Re-run all jobs；标签已经移到别的提交时，重跑会在核对标签那一步停下（报「标签 … 现在指向 …」），改为重新推送标签，由新的运行生成。只缺个别附件时在页面上手动编辑。
- **`release` 作业报「标签 … 现在指向 …，与本次运行构建的提交 … 不同」或「标签 … 已经不存在」**：构建和上传期间，标签被移到别的提交或被删除，附件与标签下的源码包对不上，所以不创建 Release。重新推送标签，由新的运行构建并生成；不要对旧的运行点 Re-run。
- **`exe` 作业失败或超时**：下载该次运行的 `windows-x64-logs` 产物，里面有各步的日志和核对结果（版本核对、清单核对、冒烟结果），排查方法同本机构建的「常见失败处理」。
- **`exe` 作业报「标签名要形如 v1.2.3」或「版本号的每一段不能超过 65535」，`images` 作业报「标签名要形如 v1.2.3」**：标签名不符合约定：`v` 加 1 到 4 段数字，每一段不超过 65535。换一个符合约定的标签名重新打，推送后会重新触发。
- **一次推送了多个标签，没有触发运行**：GitHub 规定一次推送超过 3 个标签时不生成事件。把标签分几次推送，每次不超过 3 个。
- **`gh workflow run` 报 `workflow release.yml not found on the default branch`**：手动运行只能触发默认分支（`main`）上已有的工作流，这个文件还没有合入默认分支。合入后再手动运行。

**在指定提交上重新构建**：工作流没有单独指定提交的参数，构建的是标签指向的提交；要让哪一个提交产出这一套附件，就把标签打在它上面。分三种情况：

- 换一个提交、沿用同一个标签名：这个标签上已有草稿 Release 时先在 Releases 页面删除它，再删掉远端和本地的标签，然后按上面的步骤在新提交上打标签并推送。
- 同一个提交再生成一次附件：标签仍指向这个提交、它上面已有草稿 Release 时，先在 Releases 页面删除草稿，再在该次运行的页面点 Re-run all jobs。重跑用的还是原来那次运行的提交，附件的文件名不变。
- 只验证构建、不生成 Release：手动运行。产物只作为该次运行的工作流产物保留，没有源码包。

```bash
# 计划中，尚未验证
git push origin :refs/tags/v1.0.0      # 删除远端标签
git tag -d v1.0.0                      # 删除本地标签
gh workflow run release.yml --ref dev  # 手动运行；--ref 后换成分支或标签名
```

已发布的 Release 不删除它的标签：换一个版本号另打标签。

## 用镜像包部署

**前提**：目标机器装好 Docker Engine 与 Docker Compose v2；有与镜像包同一提交的仓库检出（`docker compose` 需要 `compose.yml`）；`.env` 与 `config.json` 按[容器部署](./deployment.md)的第 1、2 步准备。

**所在目录**：仓库根目录，镜像包也放在这里。

**步骤**（以版本 `1.0.0` 为例）：

```bash
# 计划中，尚未验证
docker load -i gym-api-1.0.0-linux-amd64-<提交短号>.tar.gz
docker load -i gym-web-1.0.0-linux-amd64-<提交短号>.tar.gz
docker tag gym-api:1.0.0 gym-api:latest
docker tag gym-web:1.0.0 gym-web:latest
docker compose up -d --no-build
```

**预期结果**：两条 `docker load` 分别输出 `Loaded image: gym-api:1.0.0` 和 `Loaded image: gym-web:1.0.0`；启动后的行为与[容器部署](./deployment.md)第 3 步相同。

几点说明：

- `compose.yml` 的 `api`、`web` 两个服务只写了构建方式，没有写镜像名。Compose 按「项目名-服务名」找 `gym-api`、`gym-web`，不带标签时即 `gym-api:latest`、`gym-web:latest`；镜像包导入后的标签带版本号，所以要先 `docker tag`。
- `--no-build` 让 Compose 在镜像不存在时直接报错，不会现场构建。
- 镜像包里的 `gym-web` 按根路径（`VITE_BASE=/`）构建，对应独立运行形态。经前置网关以 `/gym/` 路径发布时，按[容器部署](./deployment.md)的说明重新构建 `web` 镜像，不用镜像包里的。
- 数据库容器用官方镜像 `mysql:8.4`，由 Compose 拉取，不在镜像包里。

## 脚本一览

`packaging/windows/` 下的文件：

| 文件 | 职责 |
|---|---|
| `build.py` | 入口，按顺序调用下面的脚本 |
| `common.py` | 共用的路径、提交号与版本号的取值规则、提交短号与校验和文件名、构建方信息 |
| `constraints.txt` | 构建虚拟环境里全部依赖的固定版本 |
| `create_venv.py` | 新建构建虚拟环境并安装依赖 |
| `build_exe.py`、`gym.spec.tpl` | 生成版本文件与 spec，调用 PyInstaller 打包一个入口 |
| `make_version_info.py` | 生成 exe 文件属性里的版本信息，含提交号 |
| `check_version_files.py` | 版本文件与 exe 文件属性的一致性核对 |
| `inspect_bundle.py` | 打包清单核对 |
| `smoke.py` | 不连数据库的冒烟 |
| `make_archives.py` | 把目录形态压成 zip |
| `write_build_info.py` | 汇总核对结果，写三个信息文件 |
| `launchers/*.py` | 5 个入口的启动脚本；`testtool_launcher.py` 只供冒烟使用 |
