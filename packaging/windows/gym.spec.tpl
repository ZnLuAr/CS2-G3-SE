# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包描述模板：由同目录的 build_exe.py 填充 @@占位符@@ 后生成到 build/windows/spec/。

对应启动脚本：@@LAUNCHER@@
入口说明：@@DESCRIPTION@@
形态：@@MODE@@（onedir 为目录 + 主程序，onefile 为单个 exe）
"""

import os

mode = "@@MODE@@"
repo = r"@@REPO@@"
launcher = r"@@LAUNCHER@@"

# 不打进包的模块：开发期测试入口和尚未实现的可选终端界面都不是发布物的一部分。
excluded_modules = @@EXCLUDES@@

# 静态分析找不到、需要显式加入的模块。
hidden_imports = @@HIDDEN_IMPORTS@@

# 不打进包的数据文件：本地配置、环境变量文件、测试、临时文件和运行日志。
# PyInstaller 只收集启动脚本可达的模块和下面显式列出的数据文件，这里再过滤一遍作为第二道保险。
excluded_prefixes = ("tests/", "tmp/", "logs/")

# 传给 exe 里 Python 解释器的 -X 选项（类型码 OPTION 的 TOC 列表），作为 EXE(...) 的位置参数。
# 默认是 X utf8：与文档里 python -B -X utf8 的启动写法一致，输出接到管道或重定向到文件时按 UTF-8 编码。
# EXE(...) 不接收 options=... 这样的关键字参数，写在那里会被忽略。
python_options = @@PYTHON_OPTIONS@@


def _excluded(dest_name: str) -> bool:
    # 数据文件给的是目标路径；纯模块给的是点分模块名，这里统一按斜杠路径比较。
    raw_base = os.path.basename(dest_name.replace("\\", "/")).lower()
    name = dest_name.replace("\\", "/").replace(".", "/").lower()
    return (
        name in ("tests", "tmp", "logs")
        or name.startswith(excluded_prefixes)
        or (raw_base.startswith("config") and raw_base.endswith(".json"))
        or raw_base.startswith(".env")
    )


def _drop(toc):
    return [entry for entry in toc if not _excluded(entry[0])]


a = Analysis(
    [launcher],
    pathex=[repo],
    binaries=[],
    # 数据库工具按 src/cmd/db.py 所在位置向上两级找 sql/001_initial_schema.sql，
    # 冻结后源码在 <解包目录>/src/cmd/ 下，所以脚本要放在 <解包目录>/sql/。
    datas=[(os.path.join(repo, "sql", "001_initial_schema.sql"), "sql")],
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excluded_modules,
    noarchive=False,
    optimize=0,
)
a.datas = _drop(a.datas)
a.binaries = _drop(a.binaries)
a.pure = _drop(a.pure)

pyz = PYZ(a.pure)

if mode == "onedir":
    exe = EXE(
        pyz,
        a.scripts,
        python_options,
        exclude_binaries=True,
        name="@@NAME@@",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=True,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
        version=r"@@VERSION_FILE@@",
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        upx_exclude=[],
        name="@@NAME@@",
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        python_options,
        name="@@NAME@@",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        upx_exclude=[],
        runtime_tmpdir=None,
        console=True,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
        version=r"@@VERSION_FILE@@",
    )
