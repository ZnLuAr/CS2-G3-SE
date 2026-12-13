"""生成 PyInstaller 用的版本资源脚本，把提交号写进 exe 文件属性里的版本信息。

生成的文件是一个 VSVersionInfo(...) 表达式，交给 spec 里 EXE(...) 的 version 参数。
PyInstaller 用 eval 读取它，所以文件里不写 import，类名由 PyInstaller 提供。

用法（任意目录，用构建虚拟环境的解释器）：
    build/windows/venv/Scripts/python.exe -X utf8 packaging/windows/make_version_info.py \
        --output <输出文件> --name gym-cli --description "..." --mode onedir \
        [--version 1.0.0] [--commit <40 位提交号>]

只导入模块时，render 函数供同目录的 build_exe.py 调用。每个产物一份版本文件（文件名带名称和形态），
spec 按路径引用，单独重跑 spec 时读到的还是同一个文件。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common

PRODUCT_NAME = "健身房管理系统"


def _literal(value: str) -> str:
    """字符串在版本文件里的写法：带 u 前缀的双引号字符串字面量。

    写法由 json.dumps(value, ensure_ascii=False) 给出：值里的双引号、反斜杠和换行都写成转义序列，生成的文件
    始终是合法的 Python 表达式，求值得到的还是原来的字符串。值直接拼进 u'...' 时，一个单引号或结尾的
    反斜杠就让文件语法错误，而 --name、--description 可以带任何文字。
    """
    return "u" + json.dumps(value, ensure_ascii=False)


def comment_fields(comments: str) -> dict[str, str]:
    """把 Comments 里的「键=值; 键=值」还原成字典；Comments 由下面的 render 按这个写法生成。"""
    return dict(part.split("=", 1) for part in comments.split("; ") if "=" in part)


def render(
    *,
    product_version: str,
    commit: str,
    built_at_utc: str,
    python_version: str,
    pyinstaller_version: str,
    name: str,
    description: str,
    mode: str,
) -> str:
    if re.fullmatch(r"[0-9a-f]{40}", commit) is None:
        raise ValueError(f"提交号不是 40 位十六进制：{commit!r}")
    numbers = common.version_tuple(product_version)
    comments = (
        f"commit={commit}; built={built_at_utc}; python={python_version}; "
        f"pyinstaller={pyinstaller_version}; form={mode}"
    )
    private_build = f"commit {commit}"
    table_id = _literal("080404b0")
    string_structs = ",\n".join(
        f"         StringStruct({_literal(key)}, {_literal(value)})"
        for key, value in (
            ("CompanyName", ""),
            ("FileDescription", description),
            ("FileVersion", product_version),
            ("InternalName", name),
            ("LegalCopyright", ""),
            ("OriginalFilename", f"{name}.exe"),
            ("ProductName", PRODUCT_NAME),
            ("ProductVersion", product_version),
            ("PrivateBuild", private_build),
            ("Comments", comments),
        )
    )
    return f"""# UTF-8
#
# 可执行文件文件属性里的版本信息，由 packaging/windows/make_version_info.py 生成：文件说明、内部名称等
# 字符串字段见下面的 StringStruct。提交号是这次构建对应的 Git 提交，构建时间是世界时。
VSVersionInfo(
  ffi=FixedFileInfo(
    # filevers 和 prodvers 是四段整数版本号。
    filevers={numbers},
    prodvers={numbers},
    mask=0x3f,
    # 0x8 是 VS_FF_PRIVATEBUILD：表示这是按某次提交做的构建，PrivateBuild 字段写提交号。
    flags=0x8,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo(
      [
      StringTable(
        {table_id},
        [{string_structs}])
      ]),
    VarFileInfo([VarStruct(u'Translation', [2052, 1200])])
  ]
)
"""


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--version", help="产品版本号；不给时按 common.resolve_context 的规则确定")
    parser.add_argument("--commit", help="完整提交号；不给时按 common.resolve_context 的规则确定")
    parser.add_argument("--name", required=True)
    parser.add_argument("--description", required=True)
    parser.add_argument("--mode", choices=("onedir", "onefile"), required=True)
    options = parser.parse_args(argv)
    import importlib.metadata

    context = common.context_or_exit(options.version, options.commit)
    text = render(
        product_version=context.version,
        commit=context.commit,
        built_at_utc=common.now_utc(),
        python_version=".".join(str(part) for part in sys.version_info[:3]),
        pyinstaller_version=importlib.metadata.version("pyinstaller"),
        name=options.name,
        description=options.description,
        mode=options.mode,
    )
    options.output.parent.mkdir(parents=True, exist_ok=True)
    options.output.write_text(text, encoding="utf-8", newline="\n")
    print(f"已写入 {options.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
