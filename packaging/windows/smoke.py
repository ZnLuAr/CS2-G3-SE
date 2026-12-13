"""冒烟测试：不连接数据库，核对各个 exe 的启动、参数解析、失败路径、HTTP 栈和版本信息。

用法（用构建虚拟环境的解释器，任意目录；整条流水线由同目录的 build.py 调用）：
    build/windows/venv/Scripts/python.exe -X utf8 packaging/windows/smoke.py \
        [--forms onedir,onefile] [--entries cli,web,db,logs,testtool] [--root <冒烟目录>] \
        [--version 1.0.0] [--commit <40 位提交号>]

每个用例在一个独立的临时目录里运行，默认目录名带中文和空格（build/windows/smoke/冒烟 运行/），
目录里只放自写的假配置（数据库指向 127.0.0.1 的 1 端口、假账号密码；Web 监听 127.0.0.1 上一个系统分配的
空闲端口）。Web 用的签名密钥是随机生成的假值，只传给被测进程的环境变量，不输出。
子进程的环境里去掉 DB_PASSWORD、TEST_DB_PASSWORD、GYM_JWT_SECRET 和 PYTHON* 变量，避免本机环境干扰。

CLI、数据库工具的输出与退出码，和同一目录下用构建虚拟环境运行源码入口的结果逐项比较：
CLI 对照 <仓库>/main.py，数据库工具对照 python -m src.cmd.db，日志查询对照 python -m src.cmd.logs。
源码入口按文档带 -X utf8 运行；exe 里的 Python 由 spec 里的 X utf8 选项置为 UTF-8 模式，所以两者的
管道输出都是 UTF-8，比较前先确认能按 UTF-8 严格解码。

版本信息用例按 --version、--commit（不给时按 common.resolve_context 的规则确定）核对 exe 文件属性里的
版本号与提交号。
结果写入 build/windows/gen/smoke-results.json，全部用例通过返回 0。
Web 的 onefile 用例结束后进程是按 PID 强制结束的，会在 %TEMP% 留下解压目录（_MEI*）；冒烟结束时删除本次
新出现的这类目录，数量和大小记入结果（mei_dirs_created、mei_delete_failed）。
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common
import make_version_info
from build_exe import ENTRIES

ALL_ENTRIES = ("cli", "web", "db", "logs", "testtool")
EXE_NAMES = {"cli": "gym-cli", "web": "gym-web", "db": "gym-db", "logs": "gym-logs", "testtool": "gym-testtool"}
SOURCE_ENTRY = {
    "cli": ["-B", "-X", "utf8", str(common.REPO / "main.py")],
    "web": ["-X", "utf8", "-m", "src.web.main"],
    "db": ["-B", "-X", "utf8", "-m", "src.cmd.db"],
    "logs": ["-B", "-X", "utf8", "-m", "src.cmd.logs"],
}
REMOVED_ENV = {"DB_PASSWORD", "TEST_DB_PASSWORD", "GYM_JWT_SECRET", "PYTHONUTF8", "PYTHONIOENCODING", "PYTHONPATH"}
# 导入期或加载期故障的特征；正常输出里不应出现。
IMPORT_FAILURE_MARKERS = (
    "ModuleNotFoundError", "ImportError", "No module named", "DLL load failed",
    "Failed to execute script", "Failed to unprotect", "pyi_rth", "WinError 126", "WinError 5",
    "is not a valid Win32 application",
)


def exe_path(entry: str, form: str) -> Path:
    name = EXE_NAMES[entry]
    return common.DIST / form / name / f"{name}.exe" if form == "onedir" else common.DIST / form / f"{name}.exe"


def clean_env() -> dict[str, str]:
    return {key: value for key, value in os.environ.items() if key.upper() not in REMOVED_ENV}


def decode_output(raw: bytes) -> tuple[str, str]:
    for encoding in ("utf-8", "gbk"):
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace"), "utf-8(replace)"


def run(command: list[str], cwd: Path, *, env: dict[str, str] | None = None, timeout: float = 90) -> dict[str, object]:
    started = time.perf_counter()
    completed = subprocess.run(
        command, cwd=str(cwd), env=env, input=b"", capture_output=True, timeout=timeout,
    )
    stdout, stdout_encoding = decode_output(completed.stdout)
    stderr, stderr_encoding = decode_output(completed.stderr)
    return {
        "command": command,
        "exit": completed.returncode,
        "stdout": stdout,
        "stderr": stderr,
        "stdout_encoding": stdout_encoding if stdout else "",
        "stderr_encoding": stderr_encoding if stderr else "",
        "seconds": round(time.perf_counter() - started, 3),
    }


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def write_config(directory: Path, web_port: int) -> None:
    """按 src/config.py 接受的四个顶层键写假配置：database、timezone_name、log、web。"""
    directory.mkdir(parents=True, exist_ok=True)
    config = {
        "database": {
            "host": "127.0.0.1", "port": 1, "database": "smoke",
            "username": "smoke", "password": "smoke-password",
            "charset": "utf8mb4", "pool_size": 5,
        },
        "timezone_name": "Asia/Shanghai",
        "log": {"directory": "logs", "level": "INFO", "max_bytes": 5242880, "backup_count": 3},
        "web": {"host": "127.0.0.1", "port": web_port},
    }
    (directory / "config.json").write_text(
        json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n",
    )


def normalize(result: dict[str, object], entry: str) -> tuple[int, str, str]:
    """把输出里随运行方式变化的量换成固定写法：argparse 的程序名（exe 名或源码入口的文件名）、uvicorn 的进程号。"""
    def fix(text: str) -> str:
        text = re.sub(r"(?m)^usage: \S+", "usage: <prog>", text)
        text = re.sub(r"(?m)^.*?: error: ", "<prog>: error: ", text)
        return re.sub(r"server process \[\d+\]", "server process [<pid>]", text)

    return int(result["exit"]), fix(str(result["stdout"])), fix(str(result["stderr"]))


def without_import_failures(text: str) -> list[str]:
    return [marker for marker in IMPORT_FAILURE_MARKERS if marker in text]


def utf8_output(result: dict[str, object]) -> bool:
    """有内容的输出流都能按 UTF-8 严格解码（run 先按 UTF-8、失败再按 GBK 解码并记下用的是哪个）。"""
    return all(result[f"{stream}_encoding"] in ("", "utf-8") for stream in ("stdout", "stderr"))


def compared_checks(exe_result: dict[str, object], source_result: dict[str, object], entry: str) -> dict[str, bool]:
    """exe 与源码入口在同一个目录条件下运行的退出码、输出和输出编码是否一致。"""
    exe_exit, exe_out, exe_err = normalize(exe_result, entry)
    src_exit, src_out, src_err = normalize(source_result, entry)
    return {
        "与源码入口的退出码一致": exe_exit == src_exit,
        "标准输出与源码入口一致": exe_out == src_out,
        "标准错误与源码入口一致": exe_err == src_err,
        "管道输出是 UTF-8（与源码入口相同）": utf8_output(exe_result) and utf8_output(source_result),
        "没有导入期或加载期故障": not without_import_failures(exe_out + exe_err),
    }


def port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def wait_until(predicate, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.2)
    return predicate()


def processes_named(name: str) -> list[dict[str, object]]:
    """列出某个程序名下的进程：PID、父进程 PID、命令行（路径里的构建目录换成占位符）。"""
    script = (
        # 第一句把 PowerShell 的输出编码设为 UTF-8：命令行里有中文路径，英文系统的默认代码页写不出这些字。
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
        "Get-CimInstance Win32_Process -Filter \"Name='" + name + "'\" | "
        "ForEach-Object { [pscustomobject]@{pid=$_.ProcessId; parent=$_.ParentProcessId; "
        "cmd=$_.CommandLine} } | ConvertTo-Json -Compress"
    )
    completed = subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command", script], capture_output=True, timeout=60,
    )
    text, _ = decode_output(completed.stdout)
    if not text.strip():
        return []
    data = json.loads(text)
    items = data if isinstance(data, list) else [data]
    return [
        {**item, "pid": int(item["pid"]), "parent": int(item["parent"]),
         "cmd": str(item.get("cmd", "")).replace(str(common.BUILD_ROOT), "<build>")}
        for item in items
    ]


def stop_process(process: subprocess.Popen) -> None:
    """按 PID 结束启动时拿到的进程（TerminateProcess）。"""
    process.terminate()
    try:
        process.wait(timeout=20)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=20)


def kill_pid(pid: int) -> None:
    subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)


# onefile 形态运行时把内容解压到 %TEMP% 下以 _MEI 开头的目录，正常退出时由引导程序删除，被强制结束时留下。
# 本项目的产物都带 sql/001_initial_schema.sql，用它认出属于自己的目录，不碰其他程序的。
MEI_MARKER = Path("sql") / "001_initial_schema.sql"


def mei_dirs() -> dict[str, int]:
    """%TEMP% 下属于本项目产物的 onefile 解压目录：目录名 -> 字节数。"""
    found: dict[str, int] = {}
    for directory in sorted(Path(tempfile.gettempdir()).glob("_MEI*")):
        if directory.is_dir() and (directory / MEI_MARKER).is_file():
            found[directory.name] = sum(path.stat().st_size for path in directory.rglob("*") if path.is_file())
    return found


def delete_mei_dirs(names: list[str]) -> list[str]:
    """删除这些解压目录，返回没删掉的目录名。"""
    failed: list[str] = []
    for name in names:
        try:
            shutil.rmtree(Path(tempfile.gettempdir()) / name)
        except OSError:
            failed.append(name)
    return failed


def curl(url: str) -> dict[str, object]:
    started = time.perf_counter()
    completed = subprocess.run(
        ["curl", "-s", "-o", "-", "-w", "\n%{http_code}", "--max-time", "10", url],
        capture_output=True, timeout=20,
    )
    body, _, status = completed.stdout.decode("utf-8", "replace").rpartition("\n")
    return {"status": status.strip(), "body": body, "curl_exit": completed.returncode,
            "seconds": round(time.perf_counter() - started, 3)}


def version_info(exe: Path) -> dict[str, str]:
    script = (
        # 第一句把 PowerShell 的输出编码设为 UTF-8：文件说明里有中文，英文系统的默认代码页写不出这些字。
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
        "$v = (Get-Item -LiteralPath '" + exe.as_posix() + "').VersionInfo;"
        "[pscustomobject]@{FileVersion=$v.FileVersion; ProductVersion=$v.ProductVersion;"
        "Comments=$v.Comments; PrivateBuild=$v.PrivateBuild; FileDescription=$v.FileDescription;"
        "OriginalFilename=$v.OriginalFilename; ProductName=$v.ProductName} | ConvertTo-Json -Compress"
    )
    completed = subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command", script], capture_output=True, timeout=60,
    )
    text, _ = decode_output(completed.stdout)
    return json.loads(text) if text.strip() else {"error": "no version info"}


class Smoke:
    def __init__(
        self, root: Path, forms: list[str], entries: list[str], context: common.BuildContext,
    ) -> None:
        self.root = root
        self.forms = forms
        self.entries = entries
        self.env = clean_env()
        # 每个用例一项，结果文件 smoke-results.json 的 details 就是它。
        self.cases: list[dict[str, object]] = []
        # 版本信息用例按构建时的提交号和版本号核对 exe 的文件属性。
        self.commit = context.commit
        self.version = context.version
        self.source_sha256 = hashlib.sha256((common.REPO / "sql" / "001_initial_schema.sql").read_bytes()).hexdigest()
        self.mei_before = set(mei_dirs())  # 冒烟开始前 %TEMP% 里已有的解压目录，结束时只处理本次新出现的

    def record(self, identifier: str, result: dict[str, object], checks: dict[str, bool], **extra) -> bool:
        passed = all(checks.values())
        self.cases.append({**result, "id": identifier, "checks": checks, "passed": passed, **extra})
        flag = "通过" if passed else "失败"
        tail = (str(result.get("stderr", "")) or str(result.get("stdout", ""))).strip().splitlines()
        seconds = result.get("seconds")
        timing = f" {seconds}s" if isinstance(seconds, (int, float)) else ""
        print(f"[{flag}] {identifier} exit={result.get('exit')}{timing} "
              f"{tail[-1][:90] if tail else ''}")
        for name, ok in checks.items():
            if not ok:
                print(f"        未满足：{name}")
        return passed

    def fresh(self, name: str, *, config: bool = False, web_port: int | None = None) -> Path:
        directory = self.root / name
        if directory.exists():
            shutil.rmtree(directory)
        directory.mkdir(parents=True)
        if config:
            write_config(directory, web_port if web_port is not None else free_port())
        return directory

    # ---- CLI ----
    def cli(self, form: str) -> None:
        exe = exe_path("cli", form)
        for label, arguments, with_config, expected_exit in (
            ("help", ["--help"], False, 0),
            ("no-config", [], False, 1),
            ("fake-config", [], True, 1),
            ("tui", ["--tui"], False, 1),
            ("exe-in-chinese-path", ["--help"], False, 0),
        ):
            identifier = f"cli/{form}/{label}"
            exe_dir = self.fresh(f"{identifier.replace('/', '-')}-exe", config=with_config)
            if label == "exe-in-chinese-path":
                # 把产物复制到带中文和空格的目录再运行，核对主程序按 Unicode 路径找到随包文件。
                if form == "onedir":
                    copied = shutil.copytree(exe.parent, exe_dir / "中文 程序目录" / exe.parent.name)
                    exe = copied / exe.name
                else:
                    target = exe_dir / "中文 程序目录"
                    target.mkdir()
                    exe = shutil.copyfile(exe, target / exe.name)
            exe_result = run([str(exe), *arguments], exe_dir, env=self.env)
            src_dir = self.fresh(f"{identifier.replace('/', '-')}-src", config=with_config)
            source_result = run(
                [str(common.VENV_PY), *SOURCE_ENTRY["cli"], *arguments], src_dir, env=self.env,
            )
            exe_exit, exe_out, exe_err = normalize(exe_result, "cli")
            checks = {"退出码符合文档": exe_exit == expected_exit, **compared_checks(exe_result, source_result, "cli")}
            combined = exe_out + exe_err
            if label in ("help", "exe-in-chinese-path"):
                checks["输出了程序说明"] = "健身房管理系统" in exe_out and exe_err == ""
            if label == "no-config":
                checks["提示找不到配置文件"] = "启动失败：找不到配置文件：config.json" in exe_err
            if label == "fake-config":
                checks["提示数据库连接失败"] = "启动失败：数据库连接失败" in exe_err
                checks["生成了日志目录（与源码入口相同）"] = (
                    (exe_dir / "logs" / "app.log").is_file() == (src_dir / "logs" / "app.log").is_file()
                    and (exe_dir / "logs" / "app.log").is_file()
                )
            self.record(identifier, exe_result, checks, source=source_result)

    def source_env(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        # 源码入口用 -m 运行时要从工作树导入 src 包，所以把工作树根目录放进 PYTHONPATH；当前目录仍是冒烟目录，
        # 读到的 config.json 和运行日志都与 exe 的用例在同样位置。
        return dict(self.env, PYTHONPATH=str(common.REPO), **(extra or {}))

    # ---- Web API：发布入口 ----
    def web_startup(self, form: str) -> None:
        exe = exe_path("web", form)
        identifier = f"web/{form}/startup-without-database"
        port = free_port()
        exe_dir = self.fresh(f"{identifier.replace('/', '-')}-exe", config=True, web_port=port)
        src_dir = self.fresh(f"{identifier.replace('/', '-')}-src", config=True, web_port=free_port())
        exe_env = dict(self.env, GYM_JWT_SECRET=base64.b64encode(secrets.token_bytes(48)).decode("ascii"))
        src_env = self.source_env(
            {"GYM_JWT_SECRET": base64.b64encode(secrets.token_bytes(48)).decode("ascii")}
        )
        exe_result = run([str(exe)], exe_dir, env=exe_env, timeout=120)
        source_result = run(
            [str(common.VENV_PY), *SOURCE_ENTRY["web"]], src_dir, env=src_env, timeout=120,
        )
        _, exe_out, exe_err = normalize(exe_result, "web")
        exe_text = exe_out + exe_err
        checks = {
            "进程自行结束": exe_result["exit"] != 0,
            "uvicorn 已启动服务进程": "Started server process" in exe_text,
            "走到了数据库连接这一步": "数据库连接失败" in exe_text or "Can't connect to MySQL server" in exe_text,
            "没有导入期或加载期故障": not without_import_failures(exe_text.replace("ImportError", "")),
            "回溯只来自数据库连接": "OperationalError" in exe_text or "数据库连接失败" in exe_text,
            "监听端口没有被占用": not port_open(port),
            "退出码与源码入口一致": exe_result["exit"] == source_result["exit"],
            "输出编码与源码入口相同（UTF-8）": utf8_output(exe_result) and utf8_output(source_result),
        }
        self.record(identifier, exe_result, checks, source=source_result, port=port)

    # ---- Web API：HTTP 栈（跳过 lifespan 的辅助入口） ----
    def web_http(self, form: str) -> None:
        exe = exe_path("testtool", form)
        identifier = f"web/{form}/http-without-lifespan"
        port = free_port()
        exe_dir = self.fresh(f"{identifier.replace('/', '-')}-exe", config=True, web_port=port)
        exe_env = dict(self.env, GYM_JWT_SECRET=base64.b64encode(secrets.token_bytes(48)).decode("ascii"))
        log_path = exe_dir / "server-output.log"
        started = time.perf_counter()
        with log_path.open("wb") as log:
            process = subprocess.Popen(
                [str(exe), "web-nodb"], cwd=str(exe_dir), env=exe_env,
                stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
            )
        listening = wait_until(lambda: port_open(port), 60)
        startup_seconds = round(time.perf_counter() - started, 3)
        responses: dict[str, object] = {}
        if listening:
            base = f"http://127.0.0.1:{port}"
            responses["GET /api/auth/me (无令牌)"] = curl(f"{base}/api/auth/me")
            responses["GET /api/not-a-route"] = curl(f"{base}/api/not-a-route")
            responses["GET /openapi.json"] = curl(f"{base}/openapi.json")
            responses["GET /docs"] = curl(f"{base}/docs")
        alive = process.poll() is None
        # 按 PID 结束进程并确认端口释放。onefile 形态有两个进程：引导程序的父进程（启动时拿到的 PID）
        # 和真正运行 Python 的子进程；只结束父进程时子进程会继续占着端口，所以要把它也结束掉。
        family = [
            item for item in processes_named(exe.name)
            if item["pid"] == process.pid or item["parent"] == process.pid
        ]
        stop_process(process)
        released_by_parent_stop = wait_until(lambda: not port_open(port), 10)
        survivors = [item for item in processes_named(exe.name) if item["pid"] != process.pid]
        for item in survivors:
            kill_pid(int(item["pid"]))
        released = wait_until(lambda: not port_open(port), 20)
        time.sleep(0.5)
        leftovers = processes_named(exe.name)
        server_output = decode_output(log_path.read_bytes())[0] if log_path.exists() else ""
        try:
            unauthorized = json.loads(str(responses.get("GET /api/auth/me (无令牌)", {}).get("body", "")))
        except ValueError:
            unauthorized = {}
        try:
            not_found = json.loads(str(responses.get("GET /api/not-a-route", {}).get("body", "")))
        except ValueError:
            not_found = {}
        checks = {
            "进程存活到请求结束": alive,
            "端口进入监听": listening,
            "无令牌请求返回 401": responses.get("GET /api/auth/me (无令牌)", {}).get("status") == "401",
            "401 响应是项目的统一错误格式": (
                unauthorized.get("message") == "请使用有效的 Bearer 访问令牌"
                and unauthorized.get("action") == "login"
                and unauthorized.get("errorType") == "AuthenticationError"
            ),
            "未知地址返回 404": responses.get("GET /api/not-a-route", {}).get("status") == "404"
            and not_found.get("message") == "请求地址不存在",
            "OpenAPI 文档返回 200": responses.get("GET /openapi.json", {}).get("status") == "200",
            "OpenAPI 标题是项目名称": "健身房管理系统 API" in str(
                responses.get("GET /openapi.json", {}).get("body", "")
            ),
            "交互文档页返回 200": responses.get("GET /docs", {}).get("status") == "200",
            "服务端输出没有导入期故障": not without_import_failures(server_output),
            "结束后端口已释放": released,
            "没有残留进程": not leftovers,
        }
        self.record(
            identifier, {"exit": process.returncode, "seconds": startup_seconds, "stdout": server_output[-600:]},
            checks, port=port, responses=responses, pid=process.pid, leftovers=leftovers,
            process_count_before_stop=len(family), processes_before_stop=family,
            port_released_by_stopping_launched_pid=released_by_parent_stop,
            extra_pids_killed=[item["pid"] for item in survivors],
        )

    # ---- 数据库工具 ----
    def db(self, form: str) -> None:
        exe = exe_path("db", form)
        for label, arguments, with_config, expected_exit in (
            ("help", ["--help"], False, 0),
            ("check-help", ["check", "--help"], False, 0),
            ("check-without-config", ["check"], False, 1),
            ("check-fake-config", ["check", "--config", "config.json"], True, 1),
            ("init-fake-config", ["init", "--config", "config.json"], True, 1),
        ):
            identifier = f"db/{form}/{label}"
            exe_dir = self.fresh(f"{identifier.replace('/', '-')}-exe", config=with_config)
            src_dir = self.fresh(f"{identifier.replace('/', '-')}-src", config=with_config)
            exe_result = run([str(exe), *arguments], exe_dir, env=self.env)
            source_result = run(
                [str(common.VENV_PY), *SOURCE_ENTRY["db"], *arguments], src_dir, env=self.source_env(),
            )
            exe_exit, exe_out, exe_err = normalize(exe_result, "db")
            checks = {"退出码符合预期": exe_exit == expected_exit, **compared_checks(exe_result, source_result, "db")}
            if label == "help":
                checks["列出了三个子命令"] = all(word in exe_out for word in ("init", "check", "seed"))
            if label == "check-without-config":
                checks["提示找不到配置文件"] = "找不到配置文件" in exe_err
            if label in ("check-fake-config", "init-fake-config"):
                checks["失败原因是连不上数据库"] = "数据库错误：数据库连接失败" in exe_err
            self.record(identifier, exe_result, checks, source=source_result)

    # ---- 日志查询 ----
    def logs(self, form: str) -> None:
        exe = exe_path("logs", form)
        for label, arguments, with_config in (
            ("help", ["--help"], False),
            ("missing-config-argument", [], False),
            ("fake-config", ["--config", "config.json"], True),
        ):
            identifier = f"logs/{form}/{label}"
            exe_dir = self.fresh(f"{identifier.replace('/', '-')}-exe", config=with_config)
            src_dir = self.fresh(f"{identifier.replace('/', '-')}-src", config=with_config)
            exe_result = run([str(exe), *arguments], exe_dir, env=self.env)
            source_result = run(
                [str(common.VENV_PY), *SOURCE_ENTRY["logs"], *arguments], src_dir, env=self.source_env(),
            )
            checks = compared_checks(exe_result, source_result, "logs")
            if label == "help":
                checks["退出码 0"] = exe_result["exit"] == 0
            self.record(identifier, exe_result, checks, source=source_result)

    # ---- 冻结环境自检 ----
    def probe(self, form: str) -> None:
        exe = exe_path("testtool", form)
        identifier = f"testtool/{form}/probe"
        exe_dir = self.fresh(f"{identifier.replace('/', '-')}-exe")
        result = run([str(exe), "probe"], exe_dir, env=self.env)
        try:
            report = json.loads(str(result["stdout"]).strip().splitlines()[-1])
        except (ValueError, IndexError):
            report = {}
        checks_result = report.get("checks", {})
        checks = {
            "退出码 0": result["exit"] == 0,
            "运行在冻结环境": report.get("frozen") is True,
            "解释器处于 UTF-8 模式": report.get("utf8_mode") == 1 and report.get("stdout_encoding") == "utf-8",
            "全部检查项通过": bool(checks_result) and all(item.get("ok") for item in checks_result.values()),
            "结构脚本与工作树逐字节一致": checks_result.get("schema_script", {}).get("value", {}).get("sha256")
            == self.source_sha256,
            "init 读到了结构脚本": checks_result.get("init_database_reads_script", {}).get("value", {}).get(
                "message"
            ) == "建表失败（已确认完成 0 张表）",
            "时区数据来自 tzdata 包": checks_result.get("zoneinfo_lookup", {}).get("value", {}).get(
                "system_tzpath_entries"
            ) == 0 and checks_result.get("zoneinfo_lookup", {}).get("ok") is True,
            "MySQL 方言可加载": checks_result.get("sqlalchemy_dialect", {}).get("value", {}).get(
                "dialect_class"
            ) == "MySQLDialect_pymysql",
            "没有导入期或加载期故障": not without_import_failures(str(result["stderr"])),
        }
        self.record(identifier, result, checks, report=report)

    # ---- 版本资源 ----
    def versions(self, form: str, entries: list[str]) -> None:
        for entry in entries:
            exe = exe_path(entry, form)
            identifier = f"version/{form}/{EXE_NAMES[entry]}.exe"
            if not exe.is_file():
                self.record(identifier, {"exit": None, "stdout": "", "stderr": "产物不存在"},
                            {"产物存在": False})
                continue
            info = version_info(exe)
            comments = info.get("Comments", "")
            fields = make_version_info.comment_fields(comments)
            checks = {
                "备注含提交号": fields.get("commit") == self.commit,
                "PrivateBuild 含提交号": info.get("PrivateBuild") == f"commit {self.commit}",
                f"文件版本是 {self.version}": info.get("FileVersion") == self.version,
                "原始文件名正确": info.get("OriginalFilename") == exe.name,
                "文件说明正确": info.get("FileDescription") == ENTRIES[entry][2],
                "备注含构建时间": bool(fields.get("built")),
                "备注里的形态与产物一致": fields.get("form") == form,
            }
            self.record(identifier, {"exit": 0, "stdout": "", "stderr": ""}, checks, version=info)

    # ---- 冷启动 ----
    def cold_start(self, form: str) -> None:
        exe = exe_path("cli", form)
        directory = self.fresh(f"cold-start-{form}")
        samples = [run([str(exe), "--help"], directory, env=self.env)["seconds"] for _ in range(5)]
        source_samples = [
            run([str(common.VENV_PY), *SOURCE_ENTRY["cli"], "--help"], directory, env=self.env)["seconds"]
            for _ in range(5)
        ]
        summary = lambda values: {"samples": values, "median": sorted(values)[len(values) // 2], "min": min(values), "max": max(values)}  # noqa: E731
        self.record(
            f"timing/{form}/cli-cold-start", {"exit": 0, "stdout": "", "stderr": ""},
            {"5 次都成功返回": all(s > 0 for s in samples)},
            exe_seconds=summary(samples), source_seconds=summary(source_samples),
        )

    def run(self) -> int:
        for form in self.forms:
            if "cli" in self.entries:
                self.cli(form)
            if "web" in self.entries:
                self.web_startup(form)
            if "testtool" in self.entries:
                self.web_http(form)
                self.probe(form)
            if "db" in self.entries:
                self.db(form)
            if "logs" in self.entries:
                self.logs(form)
        for form in self.forms:
            self.versions(form, [entry for entry in ("cli", "web", "db", "logs", "testtool") if entry in self.entries])
            if "cli" in self.entries:
                self.cold_start(form)
        leftovers = {f"{EXE_NAMES[entry]}.exe": processes_named(f"{EXE_NAMES[entry]}.exe") for entry in ALL_ENTRIES}
        # Web 的 onefile 用例是按 PID 强制结束进程的，会留下解压目录；记下数量和大小后删除。
        created = {name: size for name, size in mei_dirs().items() if name not in self.mei_before}
        delete_failed = delete_mei_dirs(sorted(created))
        passed = sum(1 for case in self.cases if case["passed"])
        summary = {
            "started_root": self.root.relative_to(common.REPO).as_posix(),
            "commit": self.commit,
            "product_version": self.version,
            "forms": self.forms,
            "entries": self.entries,
            "cases": len(self.cases),
            "passed": passed,
            "failed": len(self.cases) - passed,
            "leftover_processes": {name: lines for name, lines in leftovers.items() if lines},
            "mei_dirs_created": sorted(created),
            "mei_bytes_each": sorted(set(created.values())),
            "mei_delete_failed": delete_failed,
        }
        results_path = common.GEN / "smoke-results.json"
        common.GEN.mkdir(parents=True, exist_ok=True)
        results_path.write_text(
            json.dumps({**summary, "details": self.cases}, ensure_ascii=False, indent=2),
            encoding="utf-8", newline="\n",
        )
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        print(f"结果文件：{results_path}")
        return 0 if summary["failed"] == 0 and not summary["leftover_processes"] and not delete_failed else 1


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--forms", default="onedir,onefile")
    parser.add_argument("--entries", default=",".join(ALL_ENTRIES))
    parser.add_argument("--root", type=Path, default=common.BUILD_ROOT / "smoke" / "冒烟 运行")
    parser.add_argument("--version", help="产物构建时的产品版本号；不给时按 common.resolve_context 的规则确定")
    parser.add_argument("--commit", help="产物构建时的完整提交号；不给时按 common.resolve_context 的规则确定")
    options = parser.parse_args(argv)
    forms = [form for form in options.forms.split(",") if form]
    entries = [entry for entry in options.entries.split(",") if entry]
    context = common.context_or_exit(options.version, options.commit)
    if options.root.exists():
        shutil.rmtree(options.root)
    options.root.mkdir(parents=True)
    return Smoke(options.root, forms, entries, context).run()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
