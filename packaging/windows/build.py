"""从源码构建 Windows 可执行文件：建环境、打包、核对、冒烟、压缩、写构建信息。

用法（仓库根目录，Python 3.13 的 64 位解释器）：
    python -B -X utf8 packaging/windows/build.py [--version 1.0.0] [--commit <40 位提交号>]
        [--recreate-venv] [--skip-build]

依次执行同目录下的脚本，任何一步失败就停下并返回它的退出码：
1. create_venv.py            建 build/windows/venv，按 constraints.txt 安装运行依赖和 PyInstaller
2. build_exe.py 入口 形态    5 个入口 × onedir、onefile 各构建一次，产物在 dist/onedir/、dist/onefile/
3. check_version_files.py    每个产物的版本文件与 exe 文件属性里的版本信息一致
4. inspect_bundle.py <exe>   每个产物的打包清单核对（排除规则、结构脚本、时区数据、模块覆盖、数据文件里没有
                             疑似密码或密钥的内容）
5. smoke.py                  不连数据库的冒烟，每个用例在两种形态上各跑一遍
6. make_archives.py          onedir 目录压成 dist/zip/<名称>-<版本>-windows-x64.zip
7. write_build_info.py       核对结果齐全且全部通过后重建发布目录 dist/release/：复制 4 个单文件 exe 和 4 个 zip，
                             写 BUILD-INFO.txt、BUILD-INFO.json 和校验和文件 SHA256SUMS-<提交短号>.txt；
                             持续集成上传的就是这个目录

版本号：--version 给出的；没给时取构建所在的标签（v1.2.3 对应 1.2.3）；都没有时是 1.0.0。
提交号：Git 检出的 HEAD。从 Git 导出的源码目录没有 .git，要用 --commit 给出 40 位提交号，
或设置环境变量 GITHUB_SHA（持续集成 runner 自动设置）。
工作树有未提交的改动时拒绝构建。

发布目录 dist/release/ 在构建前提满足后、每次运行开始时先删除上一次的，七步全部成功后由第 7 步重建。所以
发布目录存在，就表示最近一次开始构建的运行成功，任何一步失败后它都不存在。退出码 2 或 3 时构建没有开始
（解释器不符、构建前提不满足、工作树有未提交的改动），上一次的发布目录原样保留。上一次的发布目录删除失败
（例如里面的文件被占用）时同样以退出码 2 结束，不带着它往下构建；这时目录里可能已经删掉了一部分文件。

--recreate-venv：先删除已有的构建虚拟环境再重建。
--skip-build：跳过第 2 步，沿用 dist/ 里已有的产物，第 3 步起照常核对。沿用的产物不是当前提交构建的，
第 3 步失败；版本号不同的，第 5 步失败。
"""
from __future__ import annotations

import argparse
from pathlib import Path
import platform
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_exe
import common
import smoke


def step(number: int, title: str, command: list[str]) -> int:
    print(f"\n=== {number}. {title} ===", flush=True)
    print(" ".join(command), flush=True)
    return subprocess.run(command, cwd=str(common.REPO)).returncode


def list_outputs() -> None:
    """列出产物（路径相对仓库根目录）：先是发布目录里的发布文件，再是不随发布包分发的产物。"""
    print("\n=== 产物清单 ===", flush=True)
    paths = [
        *sorted(common.RELEASE.iterdir()),
        *sorted(common.DIST.glob("onedir/*/gym-*.exe")),
        common.DIST / "onefile" / "gym-testtool.exe",
    ]
    for path in paths:
        if path.is_file():
            print(f"{path.relative_to(common.REPO).as_posix()}\t{path.stat().st_size:,} 字节", flush=True)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--version", help="产品版本号；不给时取构建所在的标签，没有标签时是 1.0.0")
    parser.add_argument("--commit", help="构建对应的 40 位提交号；不给时取 Git 检出的 HEAD 或环境变量 GITHUB_SHA")
    parser.add_argument("--recreate-venv", action="store_true", help="先删除已有的构建虚拟环境再重建")
    parser.add_argument("--skip-build", action="store_true", help="跳过打包，沿用 dist/ 里已有的产物")
    options = parser.parse_args(argv)

    if sys.version_info[:2] != common.PYTHON_VERSION or platform.architecture()[0] != "64bit":
        print(
            f"构建要用 Python {common.PYTHON_VERSION[0]}.{common.PYTHON_VERSION[1]} 的 64 位解释器，"
            f"当前是 {sys.version.split()[0]} {platform.architecture()[0]}。",
            file=sys.stderr,
        )
        return common.EXIT_BAD_PRECONDITION
    context = common.context_or_exit(options.version, options.commit)
    # 上一次运行留下的发布目录对应上一次的提交，先删掉；本次全部成功后由第 7 步重建。删不掉（例如里面的文件
    # 被占用）时不开始构建：带着它往下走，任何一步失败后它都还在，会被当成本次构建成功的结果。
    if common.RELEASE.is_dir():
        try:
            shutil.rmtree(common.RELEASE)
        except OSError as error:
            print(
                f"构建没有开始：上一次的发布目录 {common.RELEASE} 删除失败（{error}）。关闭占用它的程序后重试。",
                file=sys.stderr,
            )
            return common.EXIT_BAD_PRECONDITION
    print(f"构建提交：{context.commit}")
    print(f"产品版本：{context.version}（来源：{context.version_source}）", flush=True)
    scripts = common.PACKAGING_DIR

    code = step(
        1, "建构建虚拟环境",
        [sys.executable, "-X", "utf8", str(scripts / "create_venv.py"),
         *(["--recreate"] if options.recreate_venv else [])],
    )
    if code:
        return code

    def later(number: int, title: str, script: str, *arguments: str) -> int:
        """第 2 步起的脚本都用构建虚拟环境的解释器运行，并带上本次构建的提交号。

        用户给了 --version 时把它一起传下去；没给时不传，各步按 common.resolve_context 的同一条规则
        （构建所在的标签，没有标签时是 1.0.0）自己取，构建信息里记的版本来源才是实际的来源。
        """
        return step(
            number, title,
            [str(common.VENV_PY), "-X", "utf8", str(scripts / script), *arguments,
             *(["--version", context.version] if options.version is not None else []),
             "--commit", context.commit],
        )

    if not options.skip_build:
        for entry in build_exe.ENTRIES:
            for mode in build_exe.MODES:
                code = later(2, f"打包 {entry} {mode}", "build_exe.py", entry, mode)
                if code:
                    return code

    # 版本文件的一致性对已有产物同样成立，所以不随 --skip-build 跳过。
    code = later(3, "核对 spec 的版本文件", "check_version_files.py")
    if code:
        return code

    for entry in build_exe.ENTRIES:
        for mode in build_exe.MODES:
            label = f"{build_exe.ENTRIES[entry][0]}-{mode}"
            code = later(
                4, f"清单核对 {label}", "inspect_bundle.py", str(smoke.exe_path(entry, mode)),
                "--repo", str(common.REPO),
                "--listing", str(common.GEN / f"listing-{label}.txt"),
                "--json", str(common.GEN / f"inspect-{label}.json"),
            )
            if code:
                return code

    code = later(5, "冒烟", "smoke.py")
    if code:
        return code
    code = later(6, "压缩 onedir 目录", "make_archives.py")
    if code:
        return code
    code = later(7, "写构建信息", "write_build_info.py")
    if code:
        return code
    list_outputs()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
