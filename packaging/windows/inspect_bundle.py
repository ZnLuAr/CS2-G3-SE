"""列出一个 PyInstaller 产物的打包清单，并核对排除规则与数据文件。

用法（用构建虚拟环境的解释器，任意目录；整条流水线由同目录的 build.py 对每个产物各调用一次）：
    build/windows/venv/Scripts/python.exe -X utf8 packaging/windows/inspect_bundle.py <exe 路径> \
        --repo <仓库根目录> [--listing <清单输出文件>] [--json <结果输出文件>] \
        [--version 1.0.0 --commit <40 位提交号>]

读取方式与 pyi-archive_viewer 相同：PyInstaller 的 CArchiveReader 读主程序 exe 里的打包清单（CArchive），
再打开其中的 PYZ 归档读模块清单。两种形态的差别：
- onefile：二进制和数据文件都在 exe 里，清单以 CArchive 为准，内容直接从 exe 取出；
- onedir：exe 里只有启动脚本和 PYZ，二进制与数据文件在主程序旁的 _internal/ 目录里，
  这里把该目录的文件也列进清单，内容从磁盘读取。

核对项：
1. 清单里没有 config*.json、.env*、tests/、tmp/、logs/ 这类名称，也没有 tests.*、tmp.*、logs.* 模块；
2. sql/001_initial_schema.sql 在包里，且与工作树里的文件逐字节一致；
3. 时区数据 tzdata/zoneinfo/ 在包里（Windows 没有系统时区库，zoneinfo 只能靠它），与构建虚拟环境里
   tzdata 包的时区文件清单比较；取不到清单或是空的时记为问题；
4. 工作树 src/ 下的模块都在 PYZ 里；缺的逐个查是否被已打包的 src 模块 import，
   被引用却缺的才算问题，没被任何打包模块引用的不需要进包；归档里没有 PYZ 时记为问题；
5. 包里的数据文件（非 DLL、PYD、EXE 的文件）逐个列出，并扫描其中的密码、密钥、私钥样式的内容。

onefile 里数据文件和二进制在归档中同为 b 类（PyInstaller 6.22.3 的 building/api.py 在 Windows 上把数据文件
按二进制类型写入），所以数据文件按扩展名区分，不按归档里的类型码。
"""
from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
import re
import sys

TYPE_NAMES = {
    "b": "二进制", "d": "运行时选项", "z": "PYZ 归档", "Z": "zip 归档", "M": "包入口",
    "m": "模块", "s": "启动脚本", "x": "数据", "l": "启动画面", "o": "运行时钩子选项",
    "disk": "磁盘文件",
}
EXCLUDED_PREFIXES = ("tests/", "tmp/", "logs/")
EXCLUDED_MODULES = ("src.cmd.test", "src.ui.tui")
BINARY_SUFFIXES = (".dll", ".pyd", ".exe")
SECRET_PATTERNS = {
    "json_password_field": re.compile(r'"password"\s*:\s*"[^"]+"'),
    "password_env_assignment": re.compile(r"(DB_PASSWORD|TEST_DB_PASSWORD|GYM_JWT_SECRET)\s*=\s*\S+"),
    "private_key_block": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "database_url_with_credentials": re.compile(r"[a-z+]+://[^\s/:@]+:[^\s/@]+@"),
}


def _logical(name: str) -> str:
    """去掉 onedir 的 _internal/ 前缀并统一斜杠，便于和源码位置比较。"""
    normalized = name.replace("\\", "/")
    return normalized[len("_internal/"):] if normalized.startswith("_internal/") else normalized


def _excluded(name: str) -> str | None:
    """清单里的一项在排除范围内时返回原因，否则返回 None。

    name 是归档里的路径（config.json、_internal/tests/x.py），或 PYZ 里的点分模块名（tests.conftest、logs.app）。
    """
    normalized = _logical(name).lower()
    base = normalized.rsplit("/", 1)[-1]
    # 排除目录按斜杠路径比较，模块名里的点先换成斜杠（与 gym.spec.tpl 里的 _excluded 是同一条规则）；
    # config*.json 和 .env* 看的是文件名，用没有换点的路径。
    path = normalized.replace(".", "/")
    if path.startswith(EXCLUDED_PREFIXES) or path in ("tests", "tmp", "logs"):
        return "路径在排除目录里"
    if base.startswith("config") and base.endswith(".json"):
        return "config*.json"
    if base.startswith(".env"):
        return ".env*"
    if any(normalized == module or normalized.startswith(module + ".") for module in EXCLUDED_MODULES):
        return "显式排除的模块"
    return None


def _module_path(repo: Path, module: str) -> Path | None:
    stem = repo.joinpath(*module.split("."))
    if stem.with_suffix(".py").is_file():
        return stem.with_suffix(".py")
    if (stem / "__init__.py").is_file():
        return stem / "__init__.py"
    return None


def _source_modules(repo: Path, package: str) -> set[str]:
    """列出工作树某个包下的全部模块名（含包入口）。"""
    names: set[str] = set()
    for path in (repo / package).rglob("*.py"):
        parts = list(path.relative_to(repo).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts.pop()
        names.add(".".join(parts))
    return names


def _imported_names(path: Path, module: str) -> set[str]:
    """解析一个模块源码里的 import 语句，返回被 import 的点分模块名；相对导入按所在包解析。"""
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0:
                # 绝对导入：被导入的就是 node.module 本身，前面不拼所在的包。
                base = node.module or ""
            else:
                is_package = path.name == "__init__.py"
                parts = module.split(".")
                package = parts if is_package else parts[:-1]
                package = package[: len(package) - (node.level - 1)]
                base = ".".join([*package, *([node.module] if node.module else [])])
            if base:
                names.add(base)
                names.update(f"{base}.{alias.name}" for alias in node.names)
    return names


def _referencing_modules(repo: Path, module: str, bundled_src: list[str]) -> list[str]:
    """在已打包的 src 模块里找出 import 了 module 的模块。"""
    referencing = []
    for other in bundled_src:
        path = _module_path(repo, other)
        if path is None:
            continue
        for name in _imported_names(path, other):
            if name == module or name.startswith(module + "."):
                referencing.append(other)
                break
    return referencing


def _top_levels(names) -> list[str]:
    tops: set[str] = set()
    for name in names:
        normalized = _logical(name)
        tops.add(normalized.split("/", 1)[0] if "/" in normalized else normalized.split(".", 1)[0])
    return sorted(tops)


def inspect(exe: Path, repo: Path) -> dict[str, object]:
    # PyInstaller 只装在构建虚拟环境里，在用到它的函数里导入：不装它的解释器也能导入本文件、单独用 _excluded。
    from PyInstaller.archive.readers import CArchiveReader, PKG_ITEM_DATA, PKG_ITEM_PYZ

    archive = CArchiveReader(str(exe))
    onedir = (exe.parent / "_internal").is_dir()
    internal = exe.parent / "_internal" if onedir else None

    entries = [
        {"name": name, "type": typecode, "bytes": uncompressed}
        for name, (_, _, uncompressed, _, typecode) in sorted(archive.toc.items())
    ]
    if onedir:
        entries.extend(
            {"name": f"_internal/{path.relative_to(internal).as_posix()}", "type": "disk", "bytes": path.stat().st_size}
            for path in sorted(internal.rglob("*"))
            if path.is_file()
        )
    pyz_name = next(
        (entry["name"] for entry in entries if entry["type"] == PKG_ITEM_PYZ), None,
    )
    modules: list[str] = sorted(archive.open_embedded_archive(pyz_name).toc) if pyz_name else []

    def read_entry(name: str) -> bytes:
        if onedir:
            candidate = internal / _logical(name)
            if candidate.is_file():
                return candidate.read_bytes()
        return archive.extract(name)

    # 1. 排除规则
    flagged = [
        {"name": name, "reason": reason}
        for name in [entry["name"] for entry in entries] + modules
        if (reason := _excluded(name))
    ]

    # 2. 结构脚本
    schema_name = "sql/001_initial_schema.sql"
    schema_entry = next((entry for entry in entries if _logical(entry["name"]) == schema_name), None)
    schema_source = repo / "sql" / "001_initial_schema.sql"
    schema: dict[str, object] = {"in_bundle": schema_entry is not None}
    if schema_entry is not None:
        bundled_bytes = read_entry(schema_entry["name"])
        schema["bundled_bytes"] = len(bundled_bytes)
        schema["source_bytes"] = schema_source.stat().st_size
        schema["identical_to_source"] = bundled_bytes == schema_source.read_bytes()

    # 3. 时区数据。tzdata 包的 zoneinfo 目录里除了时区文件还有包标记（各层的 __init__.py 和字节码缓存），
    #    它们不是时区数据；只比较时区文件是否全部在包里。清单取不到或是空的时，这个比较什么都比不出来，
    #    所以记下清单是否取到，problem_names 据此记问题。
    tz_entries = [entry for entry in entries if _logical(entry["name"]).startswith("tzdata/zoneinfo/")]
    tz_package = Path(sys.prefix) / "Lib" / "site-packages" / "tzdata" / "zoneinfo"
    tz_package_files = [path for path in tz_package.rglob("*") if path.is_file()]
    tz_zone_files = {
        "tzdata/zoneinfo/" + path.relative_to(tz_package).as_posix()
        for path in tz_package_files
        if path.name != "__init__.py" and "__pycache__" not in path.parts
    }
    bundled_names = {_logical(entry["name"]) for entry in entries}
    timezone: dict[str, object] = {
        "bundled_files": len(tz_entries),
        "source_zone_files_in_tzdata_package": len(tz_zone_files),
        "source_package_marker_files": len(tz_package_files) - len(tz_zone_files),
        "inventory_available": bool(tz_zone_files),
        "zone_files_missing_from_bundle": sorted(tz_zone_files - bundled_names),
    }
    timezone["asia_shanghai_in_bundle"] = any(
        _logical(entry["name"]) == "tzdata/zoneinfo/Asia/Shanghai" for entry in tz_entries
    )

    # 4. src 模块覆盖
    source_modules = _source_modules(repo, "src")
    bundled_src = sorted(name for name in modules if name == "src" or name.startswith("src."))
    missing = sorted(source_modules - set(bundled_src))
    missing_detail = {
        name: _referencing_modules(repo, name, bundled_src) for name in missing
    }
    coverage = {
        "source_modules": len(source_modules),
        "bundled_src_modules": len(bundled_src),
        "missing_count": len(missing),
        "missing_excluded_on_purpose": sorted(name for name in missing if _excluded(name) == "显式排除的模块"),
        "missing_not_referenced_by_bundled_modules": sorted(
            name for name in missing if _excluded(name) != "显式排除的模块" and not missing_detail[name]
        ),
        "missing_but_referenced": {
            name: referencing for name, referencing in missing_detail.items()
            if _excluded(name) != "显式排除的模块" and referencing
        },
        "not_in_source": sorted(set(bundled_src) - source_modules),
        "entry_script_bundled": "main" in modules,
    }

    # 5. 数据文件清单与敏感内容扫描。数据文件指非 DLL、PYD、EXE 的文件：onefile 取归档里的数据项，
    #    onedir 取 _internal/ 下的非二进制文件。
    data_files = [
        entry for entry in entries
        if (entry["type"] == "disk" if onedir else entry["type"] in (PKG_ITEM_DATA, "b"))
        and not _logical(entry["name"]).lower().endswith(BINARY_SUFFIXES)
    ]
    findings: list[dict[str, str]] = []
    scanned = 0
    for entry in data_files:
        # 时区文件（TZif）和 base_library.zip 是二进制内容，解码时把无法识别的字节换成替换符，
        # 明文样式的密码或密钥在这样的内容里同样会被查到。
        blob = read_entry(entry["name"])
        scanned += 1
        text = blob.decode("utf-8", errors="replace")
        for label, pattern in SECRET_PATTERNS.items():
            for match in pattern.finditer(text):
                findings.append({"file": entry["name"], "pattern": label, "matched_length": str(len(match.group(0)))})

    binaries = sorted(
        (_logical(entry["name"]), entry["bytes"]) for entry in entries
        if _logical(entry["name"]).lower().endswith(BINARY_SUFFIXES)
    )
    return {
        "exe": exe.name,
        "form": "onedir" if onedir else "onefile",
        "runtime_options": sorted(archive.options),
        "archive_entries_in_exe": len(archive.toc),
        "entries_total_with_internal": len(entries),
        "entries_by_type": {
            (f"{TYPE_NAMES.get(kind, kind)}或数据" if kind == "b" and not onedir else TYPE_NAMES.get(kind, kind)):
                sum(1 for entry in entries if entry["type"] == kind)
            for kind in sorted({entry["type"] for entry in entries})
        },
        "pyz_in_bundle": pyz_name is not None,
        "pyz_modules": len(modules),
        "excluded_names_found": flagged,
        "schema_script": schema,
        "timezone_data": timezone,
        "src_coverage": coverage,
        "data_files": [
            entry["name"] for entry in data_files
            if not _logical(entry["name"]).startswith("tzdata/zoneinfo/")
        ],
        "data_files_tzdata": sum(1 for entry in data_files if _logical(entry["name"]).startswith("tzdata/zoneinfo/")),
        "data_files_scanned": scanned,
        "secret_pattern_findings": findings,
        "third_party_top_level": [top for top in _top_levels(modules) if top not in ("src", "main")],
        "binary_files": binaries,
    }


def problem_names(result: dict[str, object]) -> list[str]:
    """核对不通过的项；空列表表示这个产物没有发现问题。"""
    failed: list[str] = []
    if result["excluded_names_found"]:
        failed.append("包里有被排除的文件或模块")
    if not result["schema_script"].get("identical_to_source"):
        failed.append("结构脚本缺失或与源码不同")
    if not result["timezone_data"]["inventory_available"]:
        failed.append("取不到构建虚拟环境里 tzdata 包的时区文件清单，无法核对时区数据是否齐全")
    if not result["timezone_data"]["bundled_files"] or result["timezone_data"]["zone_files_missing_from_bundle"]:
        failed.append("时区数据不全")
    if not result["pyz_in_bundle"]:
        failed.append("归档里没有 PYZ，无法核对模块覆盖")
    if result["src_coverage"]["missing_but_referenced"]:
        failed.append("已打包模块引用的 src 模块没有进包")
    if result["secret_pattern_findings"]:
        failed.append("数据文件里有疑似密码或密钥的内容")
    return failed


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("exe", type=Path)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--listing", type=Path)
    parser.add_argument("--json", type=Path)
    # 版本号和提交号只写进结果文件：写构建信息时据此确认结果属于本次构建。
    parser.add_argument("--version")
    parser.add_argument("--commit")
    options = parser.parse_args(argv)
    exe = options.exe.resolve()
    result = inspect(exe, options.repo.resolve())
    if options.listing:
        from PyInstaller.archive.readers import CArchiveReader, PKG_ITEM_PYZ

        lines = ["类型\t字节\t名称"]
        archive = CArchiveReader(str(exe))
        lines.extend(f"运行时选项\t\t{option}" for option in sorted(archive.options))
        for name, (_, _, uncompressed, _, typecode) in sorted(archive.toc.items()):
            lines.append(f"{TYPE_NAMES.get(typecode, typecode)}\t{uncompressed}\t{name}")
            if typecode == PKG_ITEM_PYZ:
                for module in sorted(archive.open_embedded_archive(name).toc):
                    lines.append(f"PYZ 模块\t\t{module}")
        if result["form"] == "onedir":
            internal = exe.parent / "_internal"
            lines.extend(
                f"磁盘文件\t{path.stat().st_size}\t_internal/{path.relative_to(internal).as_posix()}"
                for path in sorted(internal.rglob("*")) if path.is_file()
            )
        options.listing.parent.mkdir(parents=True, exist_ok=True)
        options.listing.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        result["listing_file"] = options.listing.name
        result["listing_lines"] = len(lines) - 1
    problems = problem_names(result)
    if options.json:
        options.json.parent.mkdir(parents=True, exist_ok=True)
        options.json.write_text(
            json.dumps({**result, "commit": options.commit, "product_version": options.version,
                        "problems": problems}, ensure_ascii=False, indent=2),
            encoding="utf-8", newline="\n",
        )
    summary = dict(result)
    summary.pop("binary_files", None)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
