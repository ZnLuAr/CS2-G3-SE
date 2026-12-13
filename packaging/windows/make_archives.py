"""把 onedir 形态的产物目录压成 zip，供下载后解压运行。

用法（任意目录，用构建虚拟环境的解释器；整条流水线由同目录的 build.py 调用）：
    build/windows/venv/Scripts/python.exe -X utf8 packaging/windows/make_archives.py \
        [--version 1.0.0] [--commit <40 位提交号>]

遍历 dist/onedir/ 下的产物目录（冒烟专用的 gym-testtool 不在其中），每个目录压成
dist/zip/<名称>-<版本>-windows-x64.zip，压缩包内保留顶层目录名。
压缩包里每个文件的修改时间统一取提交的提交时间，同样的内容重复压缩得到同样的压缩包；
拿不到提交时间（导出的源码目录没有 .git）时取本次压缩的时间。
压缩包带自解压校验：压完后重新打开，核对文件清单与原目录一致、exe 的校验和一致。
版本号和提交号的取值规则见 common.resolve_context；工作树有未提交的改动时不压缩。
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common

SKIPPED = ("gym-testtool",)


def _time_tuple(moment: datetime) -> tuple[int, ...]:
    return (moment.year, moment.month, moment.day, moment.hour, moment.minute, moment.second)


def zip_timestamp(context: common.BuildContext) -> tuple[int, ...]:
    """压缩包内文件的统一修改时间：提交时间（世界时），查不到时取当前时间。"""
    moment = common.commit_time_utc(context.commit) if context.git_checkout else None
    return _time_tuple(moment or datetime.now(timezone.utc).replace(microsecond=0))


def zip_directory(directory: Path, target: Path, timestamp: tuple[int, ...]) -> dict[str, object]:
    files = sorted(path for path in directory.rglob("*") if path.is_file())
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in files:
            info = zipfile.ZipInfo(path.relative_to(directory.parent).as_posix(), date_time=timestamp)
            info.compress_type = zipfile.ZIP_DEFLATED
            # 权限位固定写成常规文件（0o644），不取本机文件的属性，同样的内容压出同样的压缩包。
            info.external_attr = 0o644 << 16
            archive.writestr(info, path.read_bytes())
    # 重新打开核对：文件清单一致，exe 内容一致。
    with zipfile.ZipFile(target) as archive:
        names = sorted(archive.namelist())
        bad = archive.testzip()
        exe_member = f"{directory.name}/{directory.name}.exe"
        exe_digest = hashlib.sha256(archive.read(exe_member)).hexdigest()
    return {
        "zip": target.relative_to(common.REPO).as_posix(),
        "entries": len(names),
        "zip_bytes": target.stat().st_size,
        "zip_sha256": common.sha256_file(target),
        "testzip_error": bad,
        "names_match_directory": names == sorted(path.relative_to(directory.parent).as_posix() for path in files),
        "exe_matches_directory": exe_digest == common.sha256_file(directory / f"{directory.name}.exe"),
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--version", help="产品版本号；不给时按 common.resolve_context 的规则确定")
    parser.add_argument("--commit", help="完整提交号；不给时按 common.resolve_context 的规则确定")
    options = parser.parse_args(argv)
    context = common.context_or_exit(options.version, options.commit)
    timestamp = zip_timestamp(context)
    onedir = common.DIST / "onedir"
    results = []
    for directory in sorted(onedir.iterdir()) if onedir.is_dir() else []:
        if not directory.is_dir() or directory.name in SKIPPED:
            continue
        target = common.DIST / "zip" / f"{directory.name}-{context.version}-windows-x64.zip"
        result = zip_directory(directory, target, timestamp)
        results.append(result)
        print(json.dumps(result, ensure_ascii=False))
    common.append_record({
        "step": "make_archives", "commit": context.commit, "product_version": context.version,
        "tag": context.tag, "file_timestamp_utc": list(timestamp),
        "finished_at_utc": common.now_utc(), "archives": results,
    })
    return 0 if results and all(
        item["testzip_error"] is None and item["names_match_directory"] and item["exe_matches_directory"]
        for item in results
    ) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
