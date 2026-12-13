"""核对保存的 spec 引用的版本文件与 exe 里的版本资源一致。

用法（任意目录，用构建虚拟环境的解释器；整条流水线由同目录的 build.py 调用）：
    build/windows/venv/Scripts/python.exe -X utf8 packaging/windows/check_version_files.py \
        [--version 1.0.0] [--commit <40 位提交号>]

每个产物一份版本文件（build/windows/gen/version_info-<名称>-<形态>.txt），spec 里 EXE(...) 的 version 参数
按路径引用它。这里对 dist/ 下每个产物做四件事：
1. 从 spec 读出 version 参数指向的文件；
2. 从该文件取出 Comments、PrivateBuild、FileDescription、FileVersion、OriginalFilename；
3. 和 exe 文件属性里的同名项比较（由程序比较，不靠目测）；
4. exe 文件属性里的提交号等于本次构建的提交号。
全部一致说明：单独重跑这份 spec 时写进 exe 的版本信息与现有产物相同，产物是本次提交构建的。
结果写到 build/windows/gen/version-consistency.json。
"""
from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_exe
import common
import make_version_info
import smoke

COMPARED = ("Comments", "PrivateBuild", "FileDescription", "FileVersion", "OriginalFilename")


def spec_version_file(spec_path: Path) -> Path:
    """spec 里 onedir、onefile 两个分支的 version 参数应指向同一个文件。"""
    found = sorted(set(re.findall(r'version=r"([^"]+)"', spec_path.read_text(encoding="utf-8"))))
    if len(found) != 1:
        raise SystemExit(f"{spec_path} 里的 version 参数应只有一个取值，实际是：{found}")
    return Path(found[0])


def version_file_strings(version_file: Path) -> dict[str, str]:
    """版本文件里每个 StringStruct 的项名和取值。

    文件是一个 Python 表达式，PyInstaller 也把它当作表达式求值；这里按语法树读，取值是转义序列还原后的
    字符串，不依赖字符串字面量在文件里的写法。
    """
    strings: dict[str, str] = {}
    for node in ast.walk(ast.parse(version_file.read_text(encoding="utf-8"), mode="eval")):
        if (
            isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "StringStruct"
            and len(node.args) == 2 and all(isinstance(argument, ast.Constant) for argument in node.args)
            and all(isinstance(argument.value, str) for argument in node.args)
        ):
            strings[node.args[0].value] = node.args[1].value
    return strings


def failure_reasons(item: dict[str, object]) -> list[str]:
    """一项核对没有通过的原因；通过时是空列表。"""
    reasons = [
        f"{key} 与版本文件不同" for key, ok in item["matches"].items() if not ok  # type: ignore[union-attr]
    ]
    if not item["version_file_is_per_artifact"]:
        reasons.append("spec 引用的版本文件不是这个产物自己的")
    if not item["exe_commit_is_build_commit"]:
        reasons.append(f"exe 文件属性里的提交号（{item['exe_commit']}）不是本次构建的提交")
    return reasons


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--version", help="产物构建时的产品版本号；不给时按 common.resolve_context 的规则确定")
    parser.add_argument("--commit", help="产物构建时的完整提交号；不给时按 common.resolve_context 的规则确定")
    options = parser.parse_args(argv)
    context = common.context_or_exit(options.version, options.commit)

    results = []
    for entry, (name, _launcher, _description) in build_exe.ENTRIES.items():
        for mode in build_exe.MODES:
            spec_path = common.SPEC_DIR / f"{name}-{mode}.spec"
            exe = smoke.exe_path(entry, mode)
            version_file = spec_version_file(spec_path)
            expected = version_file_strings(version_file)
            actual = smoke.version_info(exe)
            matches = {key: expected.get(key) == actual.get(key) for key in COMPARED}
            per_artifact = version_file.name == f"version_info-{name}-{mode}.txt"
            exe_commit = make_version_info.comment_fields(str(actual.get("Comments", ""))).get("commit")
            results.append({
                "entry": entry, "mode": mode, "commit": context.commit,
                "exe": exe.relative_to(common.REPO).as_posix(),
                "spec": spec_path.relative_to(common.REPO).as_posix(),
                "version_file": version_file.relative_to(common.REPO).as_posix(),
                "version_file_is_per_artifact": per_artifact,
                "matches": matches,
                "exe_commit": exe_commit,
                "exe_commit_is_build_commit": exe_commit == context.commit,
                "expected": expected, "actual": {key: actual.get(key) for key in COMPARED},
                "passed": all(matches.values()) and per_artifact and exe_commit == context.commit,
            })
    common.GEN.mkdir(parents=True, exist_ok=True)
    common.GEN.joinpath("version-consistency.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n",
    )
    for item in results:
        reasons = failure_reasons(item)
        print(f"[{'通过' if item['passed'] else '失败'}] {item['exe']} <- {item['version_file']}"
              + (f" 未满足：{'；'.join(reasons)}" if reasons else ""))
    return 0 if all(item["passed"] for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
