"""把一个入口打成 Windows 可执行文件（onedir 或 onefile 形态）。

用法（任意目录，用构建虚拟环境的解释器；整条流水线由同目录的 build.py 依次调用）：
    build/windows/venv/Scripts/python.exe -X utf8 packaging/windows/build_exe.py <入口> <形态>
        [--version 1.0.0] [--commit <40 位提交号>] [--spec-only]

入口取 cli、web、db、logs、testtool，形态取 onedir、onefile。
产物位置：dist/<形态>/<名称>/<名称>.exe（onedir）或 dist/<形态>/<名称>.exe（onefile）；
日志在 build/windows/logs/，生成的 spec 在 build/windows/spec/<名称>-<形态>.spec，版本文件在
build/windows/gen/version_info-<名称>-<形态>.txt（每个产物一份，spec 按路径引用它，单独重跑 spec 得到的
版本信息与本次构建相同），每次构建的记录追加到 build/windows/gen/build-records.jsonl。

exe 里的 Python 以 UTF-8 模式运行（spec 里的 X utf8 选项，相当于文档里启动命令的 python -B -X utf8）：
标准输出、标准错误接到管道或重定向到文件时按 UTF-8 编码；在控制台窗口里直接运行时中文正常显示。

提交号、版本号：--commit、--version 给出的；不给时按 common.resolve_context 的规则确定（Git 检出的
HEAD、构建所在的标签；都没有时版本号是 1.0.0）。工作树有未提交的改动时拒绝构建。
--spec-only：不构建，只按 build-records.jsonl 里该产物最后一条成功记录重新生成版本文件和 spec。

运行过 PyInstaller 之后（不论退出码），build/windows/gen/ 下第 3～5 步留下的核对结果被删除
（version-consistency.json、inspect-*.json、smoke-results.json）：产物重新构建后它们不再对应当前的产物，
而写构建信息时只按提交号接受它们。
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common
import make_version_info

# 入口名 -> (exe 名称, 启动脚本文件名, 文件属性里的说明)
ENTRIES = {
    "cli": ("gym-cli", "cli_launcher.py", "健身房管理系统 命令行界面"),
    "web": ("gym-web", "web_launcher.py", "健身房管理系统 Web API"),
    "db": ("gym-db", "db_launcher.py", "健身房管理系统 数据库工具（init、check、seed）"),
    "logs": ("gym-logs", "logs_launcher.py", "健身房管理系统 本机日志查询"),
    "testtool": ("gym-testtool", "testtool_launcher.py", "健身房管理系统 冒烟专用辅助入口（不随发布包分发）"),
}
MODES = ("onedir", "onefile")

# 不打进包的模块：开发期测试入口（依赖 pytest 并用子进程运行）和未实现的可选终端界面。
EXCLUDED_MODULES = ["src.cmd.test", "src.ui.tui"]

# 静态分析找不到、需要显式加进包的模块，按入口登记。目前各入口都是空：启动脚本可达的 import
# 都能被静态分析找到。
HIDDEN_IMPORTS: dict[str, list[str]] = {
    "cli": [],
    "web": [],
    "db": [],
    "logs": [],
    "testtool": [],
}


def _versions() -> tuple[str, str]:
    """从构建虚拟环境读取 Python 与 PyInstaller 版本。"""
    probe = "import importlib.metadata as m, sys; print(sys.version.split()[0], m.version('pyinstaller'))"
    output = subprocess.check_output(
        [str(common.VENV_PY), "-X", "utf8", "-c", probe], text=True, encoding="utf-8",
    )
    python_version, pyinstaller_version = output.split()
    return python_version, pyinstaller_version


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def artifact_stats(dist_path: Path) -> dict[str, object]:
    """统计产物体积：onedir 给目录总体积、文件数与最大文件，onefile 给单个文件。"""
    if dist_path.is_dir():
        sizes = {
            path.relative_to(dist_path).as_posix(): path.stat().st_size
            for path in sorted(dist_path.rglob("*"))
            if path.is_file()
        }
        largest = max(sizes, key=sizes.get)
        exe = dist_path / f"{dist_path.name}.exe"
        return {
            "form": "onedir",
            "path": dist_path.relative_to(common.REPO).as_posix(),
            "file_count": len(sizes),
            "total_bytes": sum(sizes.values()),
            "largest_file": largest,
            "largest_bytes": sizes[largest],
            "exe_bytes": exe.stat().st_size,
            "exe_sha256": _sha256(exe),
        }
    return {
        "form": "onefile",
        "path": dist_path.relative_to(common.REPO).as_posix(),
        "total_bytes": dist_path.stat().st_size,
        "exe_sha256": _sha256(dist_path),
    }


def render_spec(template: str, values: dict[str, str]) -> str:
    for key, value in values.items():
        template = template.replace(f"@@{key}@@", value)
    leftover = sorted(set(re.findall(r"@@[A-Z_]+@@", template)))
    if leftover:
        raise SystemExit(f"spec 模板还有未填充的占位符：{leftover}")
    return template


def python_options_toc(python_options: list[str]) -> str:
    """把传给解释器的 -X 选项写成 EXE(...) 的位置参数（TOC 列表，类型码 OPTION）。

    写进 spec 的是 Python 字面量，所以用 repr 而不是 json.dumps（后者给出 null 和双层方括号）。
    EXE(...) 只在位置参数里接收 TOC 列表，写成 options=... 这样的关键字参数会被忽略，不起作用。
    """
    return repr([(f"X {option}", None, "OPTION") for option in python_options])


def version_file_path(name: str, mode: str) -> Path:
    return common.GEN / f"version_info-{name}-{mode}.txt"


def generate(
    entry: str,
    mode: str,
    *,
    product_version: str,
    commit: str,
    built_at_utc: str,
    python_version: str,
    pyinstaller_version: str,
    python_options: list[str],
    spec_path: Path | None = None,
    version_file: Path | None = None,
) -> tuple[Path, Path]:
    """写版本文件和 spec，返回（版本文件路径, spec 路径）。

    spec_path、version_file 用于把它们写到别的位置（实验用），不覆盖产物的 spec 和版本文件。
    """
    name, launcher_name, description = ENTRIES[entry]
    version_file = version_file or version_file_path(name, mode)
    version_file.parent.mkdir(parents=True, exist_ok=True)
    version_file.write_text(
        make_version_info.render(
            product_version=product_version,
            commit=commit,
            built_at_utc=built_at_utc,
            python_version=python_version,
            pyinstaller_version=pyinstaller_version,
            name=name,
            description=description,
            mode=mode,
        ),
        encoding="utf-8", newline="\n",
    )

    template = (common.PACKAGING_DIR / "gym.spec.tpl").read_text(encoding="utf-8")
    spec_path = spec_path or common.SPEC_DIR / f"{name}-{mode}.spec"
    spec_path.parent.mkdir(parents=True, exist_ok=True)
    spec_path.write_text(
        render_spec(
            template,
            {
                "MODE": mode,
                "REPO": common.REPO.as_posix(),
                "LAUNCHER": (common.LAUNCHERS / launcher_name).as_posix(),
                "NAME": name,
                "DESCRIPTION": description,
                "EXCLUDES": json.dumps(EXCLUDED_MODULES),
                "HIDDEN_IMPORTS": json.dumps(HIDDEN_IMPORTS.get(entry, [])),
                "PYTHON_OPTIONS": python_options_toc(python_options),
                "VERSION_FILE": version_file.as_posix(),
            },
        ),
        encoding="utf-8", newline="\n",
    )
    return version_file, spec_path


def regenerate_from_record(entry: str, mode: str) -> int:
    """按该产物最后一条成功记录重新生成版本文件和 spec，不执行 PyInstaller。"""
    records = [
        json.loads(line)
        for line in common.GEN.joinpath("build-records.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    matching = [
        record for record in records
        if record.get("step") == "build_exe" and record.get("entry") == entry
        and record.get("mode") == mode and record.get("exit_code") == 0
    ]
    if not matching:
        print(f"build-records.jsonl 里没有 {entry} {mode} 的成功构建记录。", file=sys.stderr)
        return 3
    record = matching[-1]
    version_file, spec_path = generate(
        entry, mode,
        product_version=record["product_version"], commit=record["commit"],
        built_at_utc=record["started_at_utc"], python_version=record["python_version"],
        pyinstaller_version=record["pyinstaller"], python_options=record.get("python_options", []),
    )
    print(json.dumps({
        "entry": entry, "mode": mode, "record_commit": record["commit"],
        "record_started_at_utc": record["started_at_utc"], "python_options": record.get("python_options", []),
        "version_file": version_file.relative_to(common.REPO).as_posix(),
        "spec": spec_path.relative_to(common.REPO).as_posix(),
    }, ensure_ascii=False))
    return 0


def discard_check_results() -> None:
    """删除第 3～5 步留在 build/windows/gen/ 的核对结果，不存在的忽略。

    运行过 PyInstaller 之后，不论退出码，这些结果对应当前的产物都不再成立。写构建信息时只按提交号接受它们：
    单独用本脚本重建某个产物后再运行 write_build_info.py，旧结果原样留着就会被当成本次的核对结果。
    """
    for stale in (
        common.GEN / "version-consistency.json", common.GEN / "smoke-results.json",
        *common.GEN.glob("inspect-*.json"),
    ):
        stale.unlink(missing_ok=True)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("entry", choices=sorted(ENTRIES))
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("--version", help="产品版本号；不给时按 common.resolve_context 的规则确定")
    parser.add_argument("--commit", help="完整提交号；不给时按 common.resolve_context 的规则确定")
    parser.add_argument("--spec-only", action="store_true", help="只重新生成版本文件和 spec，不构建")
    options = parser.parse_args(argv)
    entry, mode = options.entry, options.mode
    name, _launcher, description = ENTRIES[entry]
    if options.spec_only:
        return regenerate_from_record(entry, mode)
    python_options = ["utf8"]

    # 提交号和版本号由 common.context_or_exit 确定；工作树有未提交的改动时它直接结束进程，
    # 构建信息才能对应到提交。
    context = common.context_or_exit(options.version, options.commit)
    commit = context.commit
    python_version, pyinstaller_version = _versions()
    started_at_utc = common.now_utc()

    version_file, spec_path = generate(
        entry, mode,
        product_version=context.version, commit=commit, built_at_utc=started_at_utc,
        python_version=python_version, pyinstaller_version=pyinstaller_version,
        python_options=python_options,
    )

    dist_mode_dir = common.DIST / mode
    dist_mode_dir.mkdir(parents=True, exist_ok=True)
    log_path = common.LOGS / f"build-{entry}-{mode}.log"
    code, seconds = common.run_logged(
        [
            str(common.VENV_PY), "-m", "PyInstaller",
            "--noconfirm", "--clean",
            "--distpath", str(dist_mode_dir),
            "--workpath", str(common.WORK),
            str(spec_path),
        ],
        log_path,
        cwd=common.REPO,
    )
    discard_check_results()

    # PyInstaller 把缺失模块的清单写在工作目录下的 warn-*.txt，复制一份到日志目录。
    work_dir = common.WORK / f"{name}-{mode}"
    warn_paths = sorted(work_dir.glob("warn-*.txt")) if work_dir.is_dir() else []
    warn_copy = common.LOGS / f"warn-{entry}-{mode}.txt"
    if warn_paths:
        shutil.copyfile(warn_paths[0], warn_copy)

    dist_path = dist_mode_dir / (name if mode == "onedir" else f"{name}.exe")
    if dist_path.exists():
        stats = artifact_stats(dist_path)
    else:
        # PyInstaller 退出码是 0 却没有产物时按失败处理：调用方拿到 0 会当作有了产物往下走，而这条记录没有
        # path 和 form，后面的核对无从进行。
        if code == 0:
            print(f"PyInstaller 正常结束，但产物路径不存在：{dist_path}", file=sys.stderr)
            code = 1
        stats = {"missing": True}
    record = {
        "step": "build_exe",
        "entry": entry,
        "mode": mode,
        "name": name,
        "description": description,
        "commit": commit,
        "product_version": context.version,
        "tag": context.tag,
        "python_options": python_options,
        "started_at_utc": started_at_utc,
        "finished_at_utc": common.now_utc(),
        "build_seconds": round(seconds, 1),
        "exit_code": code,
        "python_version": python_version,
        "pyinstaller": pyinstaller_version,
        "spec": spec_path.relative_to(common.REPO).as_posix(),
        "version_file": version_file.relative_to(common.REPO).as_posix(),
        "log": log_path.relative_to(common.REPO).as_posix(),
        "warn_file": warn_copy.relative_to(common.REPO).as_posix() if warn_paths else None,
        **stats,
    }
    common.append_record(record)
    print(json.dumps(record, ensure_ascii=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
