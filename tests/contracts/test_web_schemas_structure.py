"""schemas 模块顶层定义唯一性的静态守卫。

`src/web/schemas.py` 在多条特性链上各自追加模型，合并时同名的顶层类或
类型别名可能被整段带进来两份：两份正文逐字相同时 Python 不报错，但
之后任何一侧单独修改都会让「哪一份生效」取决于文件里的先后顺序，
合同形状从此不再可追溯。重复定义只能靠读取源码发现，运行期没有任
何警告，所以本守卫解析模块源码，不导入任何模块。顶层 `class` 与
`BookingPageResponse = PageResponse[...]` 这类别名赋值都在检查范围
内；函数内的局部定义、条件分支里的定义不在顶层，不受影响。
"""

from pathlib import Path
import ast


ROOT = Path(__file__).resolve().parents[2]
SCHEMAS_PATH = ROOT / "src" / "web" / "schemas.py"


def test_schemas_module_has_no_duplicate_top_level_names() -> None:
    """顶层类名与别名在 schemas 模块里各只能定义一次。"""
    tree = ast.parse(SCHEMAS_PATH.read_text(encoding="utf-8"))
    names: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            names.append(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name):
                    names.append(target.id)
    duplicated = sorted({name for name in names if names.count(name) > 1})
    assert not duplicated, f"schemas.py 存在重复的顶层定义: {duplicated}"
