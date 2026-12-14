"""创建构建专用虚拟环境，并安装运行时依赖与 PyInstaller。

用法（任意目录，Python 3.13 的 64 位解释器；整条流水线由同目录的 build.py 调用）：
    python -X utf8 packaging/windows/create_venv.py [--recreate]

运行时依赖取 requirements/all.txt（它引用 core.txt 与 web.txt），不含 dev.txt 的测试工具。
全部版本由同目录的 constraints.txt 固定，构建虚拟环境里 PyInstaller、它的依赖和运行依赖的版本不随
时间变化。已有的虚拟环境沿用，只补装缺的包；--recreate 先删除再重建。
安装后逐个核对 constraints.txt 列出的包，已安装的版本与约束不同时以非零退出码结束。pip 不核对：
它是创建虚拟环境时解释器自带的，不由这里的安装决定版本。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common

# 在构建虚拟环境里执行：读约束文件，列出已安装版本与约束不同的包。带环境标记且在当前环境不生效的行跳过。
MISMATCH_PROBE = """
import importlib.metadata as metadata, json, sys
from pathlib import Path
from packaging.markers import Marker
mismatches = []
for line in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
    requirement, _, marker = line.strip().partition(";")
    if not requirement or requirement.startswith("#") or "==" not in requirement:
        continue
    if marker.strip() and not Marker(marker).evaluate():
        continue
    name, _, expected = (part.strip() for part in requirement.partition("=="))
    if name.lower() == "pip":
        continue
    try:
        installed = metadata.version(name)
    except metadata.PackageNotFoundError:
        installed = "未安装"
    if installed != expected:
        mismatches.append(f"{name}：约束 {expected}，已安装 {installed}")
print(json.dumps(mismatches, ensure_ascii=False))
"""

# 解释器版本与位数的自检，命令行参数是要求的版本号。输出两行：第一行是「Python 3.13.9 64bit」这样的
# 描述，第二行是 1 或 0，表示它是不是本流水线要求的版本和位数。
VERSION_PROBE = (
    "import platform, sys\n"
    "print(f'Python {sys.version_info[0]}.{sys.version_info[1]} {platform.architecture()[0]}')\n"
    "print(int(sys.version_info[:2] == (int(sys.argv[1]), int(sys.argv[2])) and platform.architecture()[0] == '64bit'))\n"
)


def interpreter_is_supported(python: Path) -> tuple[str, bool]:
    """返回（解释器版本与位数的文字描述，是否是本流水线要求的 Python 3.13 64 位）。"""
    described, supported = subprocess.check_output(
        [str(python), "-X", "utf8", "-c", VERSION_PROBE,
         str(common.PYTHON_VERSION[0]), str(common.PYTHON_VERSION[1])],
        text=True, encoding="utf-8",
    ).split("\n")[:2]
    return described.strip(), supported.strip() == "1"


def installed_mismatches(python: Path) -> list[str]:
    output = subprocess.check_output(
        [str(python), "-X", "utf8", "-c", MISMATCH_PROBE, str(common.CONSTRAINTS)],
        text=True, encoding="utf-8",
    )
    return json.loads(output.strip().splitlines()[-1])


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--recreate", action="store_true", help="先删除已有的构建虚拟环境再重建")
    options = parser.parse_args(argv)

    described, supported = interpreter_is_supported(Path(sys.executable))
    if not supported:
        print(
            f"建环境要用 Python 3.13 的 64 位解释器，当前是 {described}（{sys.executable}）。",
            file=sys.stderr,
        )
        return common.EXIT_BAD_PRECONDITION
    for path in (common.CONSTRAINTS, common.RUNTIME_REQUIREMENTS):
        if not path.is_file():
            print(f"找不到文件：{path}", file=sys.stderr)
            return common.EXIT_BAD_PRECONDITION

    if common.VENV.exists():
        if options.recreate:
            shutil.rmtree(common.VENV)
            print(f"已删除旧的构建虚拟环境：{common.VENV}")
        else:
            if common.VENV_PY.exists():
                described, supported = interpreter_is_supported(common.VENV_PY)
                if not supported:
                    print(
                        f"已有的构建虚拟环境是 {described}，不是本流水线要求的版本；加 --recreate 重建。",
                        file=sys.stderr,
                    )
                    return common.EXIT_BAD_PRECONDITION
                print(f"构建虚拟环境已存在，沿用：{common.VENV}")
            else:
                # 目录还在但解释器不在，是不完整的环境，删掉后按新建处理。
                shutil.rmtree(common.VENV)
                print(f"已有的构建虚拟环境不完整，删除后重建：{common.VENV}")
    if not common.VENV_PY.exists():
        code, seconds = common.run_logged(
            [sys.executable, "-m", "venv", str(common.VENV)], common.LOGS / "01-venv-create.log",
        )
        print(f"venv 创建：退出码 {code}，{seconds:.1f} 秒")
        if code != 0:
            return code

    code, seconds = common.run_logged(
        [
            str(common.VENV_PY), "-m", "pip", "install",
            "--disable-pip-version-check",
            "-c", str(common.CONSTRAINTS),
            "-r", str(common.RUNTIME_REQUIREMENTS),
            "pyinstaller",
        ],
        common.LOGS / "02-pip-install.log",
    )
    print(f"pip 安装：退出码 {code}，{seconds:.1f} 秒")
    if code != 0:
        return code

    mismatches = installed_mismatches(common.VENV_PY)
    for line in mismatches:
        print(f"已安装的版本与约束不同：{line}", file=sys.stderr)
    if mismatches:
        print(f"日志：{common.LOGS / '02-pip-install.log'}", file=sys.stderr)
        return 1

    # 版本信息从构建虚拟环境里读，而不是运行本脚本的解释器。
    probe = (
        "import importlib.metadata as m, platform, sys;"
        "print(sys.version.split()[0], platform.architecture()[0], m.version('pyinstaller'))"
    )
    python_version, architecture, pyinstaller_version = subprocess.check_output(
        [str(common.VENV_PY), "-X", "utf8", "-c", probe], text=True, encoding="utf-8",
    ).split()
    record = {
        "step": "create_venv",
        "finished_at_utc": common.now_utc(),
        "python_version": python_version,
        "python_architecture": architecture,
        "pyinstaller": pyinstaller_version,
        "constraints": common.CONSTRAINTS.relative_to(common.REPO).as_posix(),
        "requirements": common.RUNTIME_REQUIREMENTS.relative_to(common.REPO).as_posix(),
    }
    common.append_record(record)
    print(json.dumps(record, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
