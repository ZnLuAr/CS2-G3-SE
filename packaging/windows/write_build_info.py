"""汇总构建记录，写出构建信息文件和校验和文件，并把发布文件汇总到发布目录。

用法（任意目录，用构建虚拟环境的解释器；整条流水线由同目录的 build.py 最后调用）：
    build/windows/venv/Scripts/python.exe -X utf8 packaging/windows/write_build_info.py \
        [--version 1.0.0] [--commit <40 位提交号>]

读 build/windows/gen/ 下的构建记录 build-records.jsonl 和三份核对结果（版本文件核对
version-consistency.json、清单核对 inspect-*.json、冒烟 smoke-results.json），每个产物取最后一条成功的
构建记录。构建记录文件只追加，同一个源码目录里换提交再构建时文件里会有以前提交的记录，这里只看本次
汇总用到的记录：每个产物最后一条成功的构建记录，和最后一条压缩记录。下面几条都成立才写文件，否则列出
原因、删除发布目录并以非零退出码结束：
- 用到的每份记录和结果都属于本次构建的提交和版本号；
- 产物文件还在，体积和 exe 的 SHA-256 与记录一致；
- 三种核对覆盖了全部产物并且全部通过。
所以发布目录 dist/release/ 存在，就表示产物通过了流水线里的全部核对。重建发布目录的中途出错（磁盘满、
没有权限、复制后的校验和与记录不同）时，发布目录同样被删除。

发布目录 dist/release/ 每次整个重建，只放随发布包分发的文件，都在同一层：持续集成上传和 Release 附件用的
就是它的全部内容。
- 4 个单文件 exe（dist/onefile/ 里除 gym-testtool.exe 外的 4 个）和 4 个目录形态的 zip 压缩包
  （dist/zip/），从原位置复制，复制后重新计算 SHA-256 与记录比较；
- BUILD-INFO.txt：提交、版本、构建时间、构建方、工具版本、核对结果、各产物的体积与校验和（给人看）；
- BUILD-INFO.json：同样内容的结构化形式；
- SHA256SUMS-<提交短号>.txt：上面 8 个分发文件的 SHA-256 和文件名，与发布附件一一对应，在该目录里执行
  sha256sum -c SHA256SUMS-<提交短号>.txt 核对。提交短号是构建提交开头的 8 位（例如 SHA256SUMS-01234567.txt）：
  exe 和 zip 的文件名不带提交号，它们基于哪次提交以这个文件名为准。目录形态的主程序只在 zip 里，它的校验和
  记在 BUILD-INFO.json。

冒烟专用的 gym-testtool 和目录形态的产物不进发布目录。

依赖的类别按构建虚拟环境里的包元数据推算：requirements/all.txt（连同它引用的 core.txt、web.txt）直接
列出的包是「运行依赖」，从它们出发按 requires 关系能到达的是「运行依赖的传递依赖」，pyinstaller 是
「打包工具」，它带出的是打包工具的传递依赖，其余是虚拟环境自带的。
"""
from __future__ import annotations

import argparse
from datetime import datetime
import importlib.metadata
import json
from pathlib import Path
import platform
import shutil
import sys

try:
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name
except ImportError:  # 运行本脚本的解释器里没有 PyInstaller 带来的 packaging 包，说明不是构建虚拟环境。
    print("write_build_info.py 要用构建虚拟环境的解释器运行（build.py 会这样调用）。", file=sys.stderr)
    raise SystemExit(2)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_exe
import common

RELEASE_ENTRIES = ("cli", "web", "db", "logs")
BUILD_REQUIREMENTS = ("pyinstaller",)
NOT_BUNDLED = ["config*.json", ".env*", "tests/", "tmp/", "logs/"]


def _mib(count: int) -> str:
    return f"{count / 1024 / 1024:.2f} MiB（{count:,} 字节）"


def _local(utc_stamp: str) -> str:
    moment = datetime.fromisoformat(utc_stamp.replace("Z", "+00:00")).astimezone()
    return f"{moment.strftime('%Y-%m-%d %H:%M:%S')}{moment.strftime('%z')}"


def load_records() -> list[dict[str, object]]:
    path = common.GEN / "build-records.jsonl"
    if not path.is_file():
        print(f"没有构建记录：{path}；先完整运行 packaging/windows/build.py。", file=sys.stderr)
        raise SystemExit(1)
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def read_json(path: Path) -> object:
    """读一份核对结果；文件不存在或内容不是 JSON 时返回 None。"""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def latest_builds(records: list[dict[str, object]]) -> list[dict[str, object]]:
    """每个入口、每种形态最后一条成功的构建记录。"""
    latest: dict[tuple[str, str], dict[str, object]] = {}
    for record in records:
        if record.get("step") == "build_exe" and record.get("exit_code") == 0:
            latest[(record["entry"], record["mode"])] = record  # type: ignore[index]
    return [latest[key] for key in sorted(latest)]


def used_records(records: list[dict[str, object]]) -> tuple[list[dict[str, object]], dict[str, object] | None]:
    """第 7 步汇总时用到的记录：每个产物最后一条成功的构建记录，和最后一条压缩记录（没有时是 None）。"""
    builds = latest_builds(records)
    archives = [record for record in records if record.get("step") == "make_archives"]
    return builds, (archives[-1] if archives else None)


def foreign_record_problems(
    used: list[dict[str, object]], commit: str, version: str,
) -> list[str]:
    """这些记录里属于别的提交或别的版本号的问题说明；没有时是空列表。"""
    commits = {str(record["commit"]) for record in used if "commit" in record} - {commit}
    versions = {str(record["product_version"]) for record in used if "product_version" in record} - {version}
    problems = []
    if commits:
        problems.append(f"有记录属于别的提交：{sorted(commits)}")
    if versions:
        problems.append(f"有记录属于别的版本号：{sorted(versions)}")
    return problems


def verify(record: dict[str, object]) -> bool:
    """重新计算产物的体积与 exe 的校验和，和构建时的记录比较。"""
    artifact = common.REPO / str(record["path"])
    if not artifact.exists():
        return False
    exe = artifact / f"{record['name']}.exe" if record["form"] == "onedir" else artifact
    if common.sha256_file(exe) != record["exe_sha256"]:
        return False
    if record["form"] == "onedir":
        return sum(path.stat().st_size for path in artifact.rglob("*") if path.is_file()) == record["total_bytes"]
    return artifact.stat().st_size == record["total_bytes"]


def version_file_check(context: common.BuildContext, builds: list[dict[str, object]]) -> dict[str, object]:
    """第 3 步的结果：每个产物一项，该项通过且提交号是本次构建的提交。"""
    results = read_json(common.GEN / "version-consistency.json")
    by_artifact: dict[tuple[str, object], dict[str, object]] = {}
    if isinstance(results, list):
        for item in results:  # type: ignore[union-attr]
            by_artifact[(Path(str(item.get("exe", ""))).stem, item.get("mode"))] = item
    passed = sum(
        1 for record in builds
        if (item := by_artifact.get((record["name"], record["mode"])))  # type: ignore[arg-type]
        and item.get("passed") is True and item.get("commit") == context.commit
    )
    return {"title": "版本文件与 exe 文件属性一致", "artifacts": len(builds), "passed": passed,
            "complete": bool(builds) and passed == len(builds)}


def bundle_check(context: common.BuildContext, builds: list[dict[str, object]]) -> dict[str, object]:
    """第 4 步的结果：每个产物一份 inspect-<名称>-<形态>.json，没有发现问题且提交号是本次构建的提交。"""
    passed = 0
    for record in builds:
        item = read_json(common.GEN / f"inspect-{record['name']}-{record['mode']}.json")
        if isinstance(item, dict) and not item.get("problems") and item.get("commit") == context.commit:
            passed += 1
    return {"title": "打包清单核对", "artifacts": len(builds), "passed": passed,
            "complete": bool(builds) and passed == len(builds)}


def smoke_check(context: common.BuildContext, builds: list[dict[str, object]]) -> dict[str, object]:
    """第 5 步的结果：用例数对得上且全部通过、没有中途出错、没有残留进程、解压目录都已删除，提交号和版本号
    是本次构建的，入口和形态覆盖全部产物。"""
    item = read_json(common.GEN / "smoke-results.json")
    if not isinstance(item, dict):
        item = {}
    entries = {record["entry"] for record in builds}
    forms = {record["mode"] for record in builds}
    cases, passed, failed = (item.get(key) for key in ("cases", "passed", "failed"))
    complete = (
        # 用例数、通过数、失败数是整数，至少有一个用例，通过数加失败数等于用例数，没有失败的用例。
        type(cases) is int and cases > 0 and type(passed) is int and type(failed) is int
        and passed + failed == cases and failed == 0
        and item.get("commit") == context.commit and item.get("product_version") == context.version
        and item.get("aborted") is None
        # 冒烟的收尾没有发现问题：取到了进程清单并且没有残留进程，本次新出现的解压目录都已删除。
        # 这三项缺任何一项都算不完整，它不是现行 smoke.py 写出的结果。
        and item.get("leftover_processes") == {} and "leftover_scan_error" in item
        and item["leftover_scan_error"] is None and item.get("mei_delete_failed") == []
        and entries <= set(item.get("entries") or []) and forms <= set(item.get("forms") or [])
    )
    return {"cases": cases, "passed": passed, "failed": failed, "complete": complete}


def _dependencies(name: str, extras: tuple[str, ...]) -> list[tuple[str, tuple[str, ...]]]:
    """某个包在给定 extras 下生效的依赖：返回（规范化的包名, 对方要求的 extras）。

    包元数据里带 extra 条件的依赖（例如 PyMySQL[rsa] 带出的 cryptography）只在对应的 extra 生效时计入。
    """
    result = []
    for line in importlib.metadata.distribution(name).requires or []:
        requirement = Requirement(line)
        if requirement.marker is None or any(
            requirement.marker.evaluate({"extra": extra}) for extra in ("", *extras)
        ):
            result.append((canonicalize_name(requirement.name), tuple(sorted(requirement.extras))))
    return result


def _reachable(requirement_lines: list[str]) -> set[str]:
    """从一组依赖声明出发，按 requires 关系能到达的全部包名。"""
    seen: set[tuple[str, tuple[str, ...]]] = set()
    pending = [
        (canonicalize_name(requirement.name), tuple(sorted(requirement.extras)))
        for requirement in map(Requirement, requirement_lines)
    ]
    while pending:
        item = pending.pop()
        if item in seen:
            continue
        seen.add(item)
        pending.extend(_dependencies(*item))
    return {name for name, _ in seen}


def classify_dependencies() -> list[dict[str, str]]:
    """给构建虚拟环境里每个已安装的包归类。"""
    runtime_lines = common.read_requirements()
    runtime_roots = {canonicalize_name(Requirement(line).name) for line in runtime_lines}
    build_roots = {canonicalize_name(Requirement(line).name) for line in BUILD_REQUIREMENTS}
    runtime = _reachable(runtime_lines)
    build = _reachable(BUILD_REQUIREMENTS)
    categories = []
    installed = sorted({(dist.metadata["Name"], dist.version) for dist in importlib.metadata.distributions()},
                       key=lambda item: item[0].lower())
    for name, version in installed:
        canonical = canonicalize_name(name)
        if canonical in runtime_roots:
            category = "运行依赖（requirements/all.txt 直接列出）"
        elif canonical in runtime:
            category = "运行依赖的传递依赖"
        elif canonical in build_roots:
            category = "打包工具"
        elif canonical in build:
            category = "打包工具或它的传递依赖"
        else:
            category = "其他（虚拟环境自带）"
        categories.append({"name": name, "version": version, "category": category})
    return categories


def release_files(artifacts: list[dict[str, object]], zips: list[dict[str, object]]) -> list[dict[str, str]]:
    """进发布目录的分发文件：每项是原位置（相对仓库根目录）、SHA-256 和文件名。

    只收随发布包分发的单文件 exe 和目录形态的 zip 压缩包；冒烟专用的 testtool 和目录形态的产物不在其中
    （目录形态的主程序与它的单文件 exe 同名，只以压缩包分发）。
    """
    files = [
        {"path": str(item["path"]), "sha256": str(item["exe_sha256"]), "name": Path(str(item["path"])).name}
        for item in artifacts if item["for_release"] and item["form"] == "onefile"
    ]
    files += [
        {"path": str(item["path"]), "sha256": str(item["sha256"]), "name": Path(str(item["path"])).name}
        for item in zips
    ]
    return files


def checksum_lines(files: list[dict[str, object]]) -> list[str]:
    """校验和文件 SHA256SUMS-<提交短号>.txt 的各行：sha256sum -c 的写法，校验和、两个空格、同一目录下的文件名。"""
    return [f"{item['sha256']}  {item['name']}" for item in files]


def rebuild_release(files: list[dict[str, str]], documents: dict[str, str]) -> None:
    """重建发布目录：复制分发文件并核对校验和，再写三个信息文件（documents：文件名 -> 内容）。

    任何一步出错都先删除发布目录，再把异常抛给调用方：只写了一部分的发布目录会被当作一次成功构建的结果。
    复制后的校验和与记录不同时抛出 BuildInfoError；磁盘满、没有权限时抛出 OSError。
    """
    try:
        shutil.rmtree(common.RELEASE, ignore_errors=True)
        common.RELEASE.mkdir(parents=True)
        for item in files:
            target = common.RELEASE / item["name"]
            shutil.copy2(common.REPO / item["path"], target)
            if common.sha256_file(target) != item["sha256"]:
                raise common.BuildInfoError(f"复制后的校验和与记录不同：{item['name']}")
        for name, text in documents.items():
            common.RELEASE.joinpath(name).write_text(text, encoding="utf-8", newline="\n")
    except BaseException:
        shutil.rmtree(common.RELEASE, ignore_errors=True)
        raise


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--version", help="产物构建时的产品版本号；不给时按 common.resolve_context 的规则确定")
    parser.add_argument("--commit", help="产物构建时的完整提交号；不给时按 common.resolve_context 的规则确定")
    options = parser.parse_args(argv)
    context = common.context_or_exit(options.version, options.commit)

    records = load_records()
    builds, archive_record = used_records(records)
    archive_items = archive_record["archives"] if archive_record else []

    problems: list[str] = []
    if not builds:
        problems.append("没有成功的构建记录")
    problems += foreign_record_problems(
        [*builds, *([archive_record] if archive_record else [])], context.commit, context.version,
    )
    for record in builds:
        if not verify(record):
            problems.append(f"产物缺失，或体积、校验和与构建记录不同：{record['path']}")

    zips: list[dict[str, object]] = []
    for entry in RELEASE_ENTRIES:
        name = build_exe.ENTRIES[entry][0]
        expected = f"dist/zip/{name}-{context.version}-windows-x64.zip"
        item = next((item for item in archive_items if item.get("zip") == expected), None)  # type: ignore[union-attr]
        path = common.REPO / expected
        if item is None or not path.is_file():
            problems.append(f"缺少压缩包或它的记录：{expected}")
            continue
        zips.append({"path": expected, "total_bytes": path.stat().st_size, "sha256": common.sha256_file(path)})
        if zips[-1]["sha256"] != item.get("zip_sha256"):
            problems.append(f"压缩包与压缩时的记录不同：{expected}")

    version_files = version_file_check(context, builds)
    bundle = bundle_check(context, builds)
    smoke = smoke_check(context, builds)
    for check in (version_files, bundle):
        if not check["complete"]:
            problems.append(f"{check['title']}：{check['passed']} / {check['artifacts']} 个产物通过，要求全部通过")
    if not smoke["complete"]:
        problems.append(
            f"冒烟：{smoke['passed']} 个用例通过、{smoke['failed']} 个失败，要求用例全部通过、没有残留进程、"
            "本次新出现的解压目录都已删除，并且覆盖全部入口和形态"
        )
    if problems:
        for line in problems:
            print(f"构建信息没有写出：{line}", file=sys.stderr)
        # 上一次的发布目录一并删除，不能留着它冒充本次构建的结果。
        shutil.rmtree(common.RELEASE, ignore_errors=True)
        return 1

    def artifact(record: dict[str, object]) -> dict[str, object]:
        onedir = record["form"] == "onedir"
        return {
            "entry": record["entry"], "name": record["name"], "description": record["description"],
            "form": record["mode"], "path": record["path"],
            "for_release": record["entry"] in RELEASE_ENTRIES,
            "file_count": record.get("file_count"),
            "total_bytes": record["total_bytes"],
            "largest_file": record.get("largest_file"), "largest_bytes": record.get("largest_bytes"),
            "exe_bytes": record.get("exe_bytes") if onedir else record["total_bytes"],
            "exe_sha256": record["exe_sha256"],
            "build_started_local": _local(str(record["started_at_utc"])),
            "build_started_utc": record["started_at_utc"],
            "build_seconds": record["build_seconds"],
            "python_options": record.get("python_options", []),
        }

    artifacts = [artifact(record) for record in builds]
    files = release_files(artifacts, zips)
    checksum_name = common.checksum_file_name(context.commit)

    # 构建信息先在内存里组装完（其中要读构建虚拟环境的包元数据），之后再去动发布目录：组装出错时
    # 不会留下只有分发文件、没有信息文件的发布目录。
    requirements = common.RUNTIME_REQUIREMENTS.relative_to(common.REPO).as_posix()
    constraints = common.CONSTRAINTS.relative_to(common.REPO).as_posix()
    dependencies = classify_dependencies()
    info = {
        "product": "健身房管理系统 Windows 可执行文件",
        "product_version": context.version,
        "version_source": context.version_source,
        "tag": context.tag,
        "commit": context.commit,
        "commit_short": common.short_commit(context.commit),
        "checksum_file": checksum_name,
        "commit_subject": common.commit_subject(context.commit),
        "tracked_tree_dirty_at_build": context.tracked_tree_dirty,
        "source_tree_state": context.tree_state,
        "builder": common.builder_info(),
        "build_started_utc": min(str(record["started_at_utc"]) for record in builds),
        "generated_at_utc": common.now_utc(),
        "build_machine": {
            "system": platform.system(), "release": platform.release(), "version": platform.version(),
            "machine": platform.machine(),
        },
        "python_version": platform.python_version(),
        "python_architecture": platform.architecture()[0],
        "pyinstaller": importlib.metadata.version("pyinstaller"),
        "pyinstaller_hooks_contrib": importlib.metadata.version("pyinstaller-hooks-contrib"),
        "python_options": sorted({option for record in builds for option in record.get("python_options", [])}),  # type: ignore[arg-type]
        "requirements": requirements,
        "constraints": constraints,
        "checks": {"version_files": version_files, "bundle_inspection": bundle, "smoke": smoke},
        "artifacts": artifacts,
        "zip_archives": zips,
        "release_directory": common.RELEASE.relative_to(common.REPO).as_posix(),
        "release_files": [item["name"] for item in files],
        "not_bundled": NOT_BUNDLED,
        "dependencies": dependencies,
    }

    def artifact_lines(item: dict[str, object]) -> list[str]:
        lines = [
            f"  {item['name']}.exe [{item['form']}] {item['description']}",
            f"      路径：{item['path']}",
            f"      构建：{item['build_started_local']}，耗时 {float(item['build_seconds']):.1f} 秒",
            f"      体积：{_mib(int(item['total_bytes']))}",
        ]
        if item["form"] == "onedir":
            lines.append(
                f"            {item['file_count']} 个文件，最大文件 {item['largest_file']}"
                f"（{int(item['largest_bytes']) / 1024 / 1024:.2f} MiB），"
                f"主程序 {int(item['exe_bytes']) / 1024 / 1024:.2f} MiB"
            )
        lines.append(f"      主程序 SHA-256：{item['exe_sha256']}")
        options = [f"-X {option}" for option in (item["python_options"] or [])]
        lines.append(
            "      解释器选项：" + ("、".join(options) + "（输出接到管道或文件时按 UTF-8 编码）" if options else "无")
        )
        return lines

    builder = info["builder"]
    builder_text = (
        f"GitHub Actions 运行 {builder['run_number']}（{builder['run_url']}）"
        if builder["kind"] != "本机" else "本机"
    )
    lines = [
        "健身房管理系统 Windows 可执行文件：构建信息",
        "",
        f"产品版本：{info['product_version']}（来源：{info['version_source']}）",
        f"标签：{context.tag or '无'}",
        f"提交：{info['commit']}",
        f"提交短号：{info['commit_short']}（写在校验和文件的文件名里）",
        f"提交说明：{info['commit_subject'] or '（查不到）'}",
        f"源码与提交的对应关系：{info['source_tree_state']}",
        f"构建方：{builder_text}",
        f"构建开始时间（世界时）：{info['build_started_utc']}",
        f"本文件生成时间（世界时）：{info['generated_at_utc']}",
        "",
        "构建环境",
        f"  操作系统：{info['build_machine']['system']} {info['build_machine']['release']} "
        f"({info['build_machine']['version']})，{info['build_machine']['machine']}",
        f"  Python：{info['python_version']}（{info['python_architecture']}）",
        f"  PyInstaller：{info['pyinstaller']}（pyinstaller-hooks-contrib {info['pyinstaller_hooks_contrib']}）",
        f"  依赖：{info['requirements']}，版本由 {info['constraints']} 固定",
        "",
        "发布产物（构建时间为本地时间；onedir 是目录，发布时用下面的压缩包）",
    ]
    for item in artifacts:
        if item["for_release"]:
            lines += artifact_lines(item)
    lines += ["", "压缩包（onedir 目录压成 zip，解压后运行其中的 exe）"]
    for item in zips:
        lines.append(f"  {item['path']}\n      体积：{_mib(int(item['total_bytes']))}\n      SHA-256：{item['sha256']}")
    lines += [
        "",
        f"发布目录 dist/release/ 里是随发布包分发的全部文件：4 个单文件 exe、4 个压缩包和本文件、"
        f"BUILD-INFO.json、{checksum_name}。{checksum_name} 每行是一个分发文件的 SHA-256 和文件名，"
        f"在该目录里执行 sha256sum -c {checksum_name} 核对；目录形态的主程序在 zip 里，"
        "它的校验和是上面各产物的「主程序 SHA-256」。",
    ]
    lines += ["", "冒烟专用产物（不随发布包分发）"]
    for item in artifacts:
        if not item["for_release"]:
            lines += artifact_lines(item)
    lines += [
        "",
        "核对结果（全部通过才会写出本文件）",
        f"  {version_files['title']}：{version_files['artifacts']} 个产物全部通过",
        f"  {bundle['title']}：{bundle['artifacts']} 个产物没有发现问题",
        f"  冒烟：{smoke['cases']} 个用例，{smoke['passed']} 个通过，{smoke['failed']} 个失败",
        "",
        "没有打进包里的内容：" + "、".join(NOT_BUNDLED),
        "",
        "依赖版本（构建虚拟环境里已安装的包，按类别）",
    ]
    lines += [f"  {item['name']}=={item['version']}  {item['category']}" for item in dependencies]
    lines.append("")

    # 发布目录每次整个重建，只放这一次构建的分发文件。复制后重新计算校验和，与构建和压缩时的记录比较。
    # 三个信息文件的内容到这时都已组装完；重建中途出错时发布目录被删除，不留下一部分。
    try:
        rebuild_release(files, {
            "BUILD-INFO.json": json.dumps(info, ensure_ascii=False, indent=2),
            "BUILD-INFO.txt": "\n".join(lines),
            checksum_name: "\n".join(checksum_lines(files)) + "\n",
        })
    except (OSError, common.BuildInfoError) as error:
        print(f"发布目录没有写出：{error}", file=sys.stderr)
        return 1

    print(json.dumps({
        "commit": context.commit, "product_version": context.version,
        "checksum_file": checksum_name,
        "artifacts": len(artifacts), "release_files": len(files), "zips": len(zips),
        "dependencies": len(dependencies), "checks": info["checks"],
        "release_directory": info["release_directory"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
