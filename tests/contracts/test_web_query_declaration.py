"""查询参数约束声明形式的静态守卫。

注解为约束类型别名的查询参数（不论必填还是带具体默认值）如果写成「参数 =
Query(...)」的默认值形式，参数类型别名（例如 `BusinessId`）上的全部约束会在
FastAPI 与 Pydantic 2 的当前组合下被静默丢弃，非法值不经校验直接进入路由函数，
运行期没有任何警告；注解写成元数据里没有 `Query` 的 `Annotated[...]` 再另给
`Query(...)` 默认值时也一样。行为用例只能证明当前框架版本的表现，拦不住之后新写
的路由，所以本守卫解析路由模块的源码，不导入任何模块。合规的声明形式有三种：
必填参数用 `Annotated[类型, Query(...)]` 形式声明；可空参数保持
`类型 | None = Query(...)` 的联合注解形式；约束直接写在 `Query(...)` 上的参数
（如 `page: int = Query(1, ge=1)`）不受影响。`Annotated` 形式不再用 `=` 另给
默认值，两者同时使用在路由注册期就会被拒绝，本守卫不另报。约束别名按路由模块
的导入绑定识别（见 alias_bindings），只识别绝对导入；`Query(...)` 调用按名字
识别，`Query` 改名导入（如 `from fastapi import Query as Q`）后的调用识别不到。
"""

from pathlib import Path
import ast


ROOT = Path(__file__).resolve().parents[2]
SCHEMAS_MODULE = "src.web.schemas"


def _short_name(node: ast.expr) -> str | None:
    """返回名字或属性的最后一个名字（`Annotated` 与 `typing.Annotated` 都得到 Annotated）。

    输入是一个表达式节点。名字节点返回它的标识符，属性节点返回属性名，
    其他节点返回 None。
    """
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _is_query_call(node: ast.expr) -> bool:
    """判断表达式是不是 `Query(...)` 调用（`fastapi.Query` 这样的属性写法也算）。"""
    return isinstance(node, ast.Call) and _short_name(node.func) == "Query"


def constrained_aliases(tree: ast.AST) -> set[str]:
    """收集模块层绑定到 Annotated[...] 或其别名的名字。

    输入是解析后的模块语法树。先取模块层单个名字目标（Assign 或 AnnAssign）
    绑定到 Annotated 下标的名字，再把绑定到「名字或下标、且子树引用了已知别名」
    的名字加入集合，循环迭代到不再增加为止，`Foo = Bar` 与 `Foo = list[Bar]`
    都算别名。返回别名名字集合。
    """
    bindings: list[tuple[str, ast.expr]] = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            bindings.append((node.targets[0].id, node.value))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            bindings.append((node.target.id, node.value))
    aliases = {
        name
        for name, value in bindings
        if isinstance(value, ast.Subscript)
        and (
            (isinstance(value.value, ast.Name) and value.value.id == "Annotated")
            or (isinstance(value.value, ast.Attribute) and value.value.attr == "Annotated")
        )
    }
    changed = True
    while changed:
        changed = False
        for name, value in bindings:
            if name in aliases or not isinstance(value, (ast.Name, ast.Subscript)):
                continue
            if any(isinstance(part, ast.Name) and part.id in aliases for part in ast.walk(value)):
                aliases.add(name)
                changed = True
    return aliases


def alias_bindings(tree: ast.AST, aliases: set[str]) -> tuple[set[str], dict[str, str]]:
    """求路由模块里指向约束别名的导入绑定。

    输入是解析后的模块语法树与约束别名集合。返回两部分：局部名集合是
    `from src.web.schemas import 别名 [as 新名]` 得到的新名（没有 as 就是别名本身；
    `from src.web.schemas import *` 时是全部别名）；模块绑定是模块层 import 与
    from-import 绑定的局部名到所指路径的映射（`import a.b` 不带 as 时局部名是 a、
    所指路径也是 a）。只看模块层的绝对导入。
    """
    names: set[str] = set()
    modules: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                bound = alias.asname or alias.name.split(".")[0]
                modules[bound] = alias.name if alias.asname else bound
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            for alias in node.names:
                bound = alias.asname or alias.name
                if node.module == SCHEMAS_MODULE:
                    if alias.name == "*":
                        names.update(aliases)
                    elif alias.name in aliases:
                        names.add(bound)
                modules[bound] = f"{node.module}.{alias.name}"
    return names, modules


def references_alias(
    annotation: ast.expr, names: set[str], modules: dict[str, str], aliases: set[str],
) -> bool:
    """判断注解是否引用了约束别名。

    输入是注解的表达式节点、alias_bindings 返回的局部名集合与模块绑定、约束别名
    集合。名字写法（如 `Id`）看是否在局部名集合里；属性写法（如 `schemas.BusinessId`、
    `src.web.schemas.BusinessId`）从最左边的名字起拼出点分路径，最左名字经模块绑定
    换成所指路径后等于「约束别名所在模块.别名」才算引用。注解各层都看。
    """
    qualified = {f"{SCHEMAS_MODULE}.{alias}" for alias in aliases}
    for part in ast.walk(annotation):
        if isinstance(part, ast.Name):
            if part.id in names:
                return True
        elif isinstance(part, ast.Attribute):
            segments = [part.attr]
            value = part.value
            while isinstance(value, ast.Attribute):
                segments.append(value.attr)
                value = value.value
            if not isinstance(value, ast.Name) or value.id not in modules:
                continue
            segments.append(value.id)
            root, *rest = ".".join(reversed(segments)).split(".")
            if f"{modules[root]}.{'.'.join(rest)}" in qualified:
                return True
    return False


def query_default_violations(tree: ast.AST, aliases: set[str]) -> list[tuple[int, str, str]]:
    """找出默认值写法的 Query(...) 查询参数里会丢约束的声明。

    遍历模块里所有函数定义，检查每个带默认值的参数：默认值是 Query(...) 调用
    且注解不是合规形式（元数据带 Query 的 Annotated 下标、沿 `|` 链含 None 的联合
    类型、Optional 下标）时，只要注解引用了 aliases 里的约束别名（引用方式见
    references_alias），就记一条 (行号, 函数名, 参数名) 违规，按出现顺序返回。
    位置参数的默认值按仅位置参数加普通位置参数的末尾对齐切分，仅关键字参数一并
    检查。注解写成字符串字面量时先解析成表达式再判断，解析失败让异常直接抛出。
    注解不引用约束别名的参数（如 `page: int = Query(1, ge=1)`）的约束写在
    Query(...) 上，不会丢，不算违规。
    """
    names, modules = alias_bindings(tree, aliases)

    def has_query_metadata(annotation: ast.Subscript) -> bool:
        """Annotated 下标的元数据（第一个元素之后）里出现 Query 类名或它的调用。"""
        metadata = annotation.slice.elts[1:] if isinstance(annotation.slice, ast.Tuple) else []
        return any(
            _is_query_call(item) or _short_name(item) == "Query" for item in metadata
        )

    def keeps_constraints(annotation: ast.expr) -> bool:
        if isinstance(annotation, ast.Subscript):
            name = _short_name(annotation.value)
            if name == "Optional":
                return True
            if name == "Annotated":
                return has_query_metadata(annotation)
        parts = [annotation]
        while parts:
            part = parts.pop()
            if isinstance(part, ast.BinOp) and isinstance(part.op, ast.BitOr):
                parts.append(part.left)
                parts.append(part.right)
            elif isinstance(part, ast.Constant) and part.value is None:
                return True
        return False

    violations: list[tuple[int, str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        positional = node.args.posonlyargs + node.args.args
        defaulted = positional[len(positional) - len(node.args.defaults):]
        pairs = list(zip(defaulted, node.args.defaults))
        pairs += [
            (argument, default)
            for argument, default in zip(node.args.kwonlyargs, node.args.kw_defaults)
            if default is not None
        ]
        for argument, default in pairs:
            if argument.annotation is None or not _is_query_call(default):
                continue
            annotation = argument.annotation
            if isinstance(annotation, ast.Constant) and isinstance(annotation.value, str):
                annotation = ast.parse(annotation.value, mode="eval").body
            if keeps_constraints(annotation):
                continue
            if references_alias(annotation, names, modules, aliases):
                violations.append((argument.lineno, node.name, argument.arg))
    return violations


def scan_routers(root: Path) -> tuple[list[tuple[str, int, str, str]], int]:
    """扫描 src/web 路由模块，返回违规列表与 Query(...) 默认值参数总数。

    先读 src/web/schemas.py 求约束别名集合，再按文件名排序扫描 src/web/routers/
    下的模块（跳过空文件；模块解析失败时异常直接抛出，让用例失败）。扫描范围
    只有 src/web/routers/ 下一层的 .py 文件（不含子目录），约束别名只从
    src/web/schemas.py 收集；路由分子目录或在别处定义约束类型时，要同步扩展
    这里的扫描范围。违规项为 (相对路径, 行号, 函数名, 参数名)。统计总数是为了
    让用例确认扫描没有落空。
    """
    schemas = ast.parse((root / "src/web/schemas.py").read_text(encoding="utf-8"))
    aliases = constrained_aliases(schemas)
    violations: list[tuple[str, int, str, str]] = []
    total = 0
    for path in sorted((root / "src/web/routers").glob("*.py")):
        source = path.read_text(encoding="utf-8")
        if not source.strip():
            continue
        tree = ast.parse(source)
        relative = path.relative_to(root).as_posix()
        for lineno, function, argument in query_default_violations(tree, aliases):
            violations.append((relative, lineno, function, argument))
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            defaults = list(node.args.defaults) + [default for default in node.args.kw_defaults if default is not None]
            total += sum(1 for default in defaults if _is_query_call(default))
    return violations, total


def test_router_query_params_keep_type_constraints():
    """仓库现有路由不得存在会丢约束的查询参数声明形式，且扫描没有落空。"""
    schemas = ast.parse((ROOT / "src/web/schemas.py").read_text(encoding="utf-8"))
    router_files = sorted((ROOT / "src/web/routers").glob("*.py"))
    violations, total = scan_routers(ROOT)

    assert violations == []
    assert "BusinessId" in constrained_aliases(schemas)
    assert len(router_files) >= 1
    assert total >= 1


_VIOLATION_SOURCE = """\
from typing import Annotated
import fastapi
from fastapi import Query
from src.web.schemas import BusinessId


def route(
    legacy_id: BusinessId = Query(),
    /,
    member_id: BusinessId = Query(alias="memberId"),
    tagged_id: "BusinessId" = Query(alias="taggedId"),
    described_id: Annotated[BusinessId, "description"] = Query(),
    attr_id: BusinessId = fastapi.Query(),
    *,
    room_id: BusinessId = Query(),
) -> None:
    return None
"""


def test_violations_are_reported():
    """默认值写法引用约束别名时，违规精确指向该参数的行号、函数名与参数名。

    仅位置参数（`/` 之前的参数）带默认值时同样要报出，不能因默认值对齐错位漏报；
    注解写成字符串字面量（如 `"BusinessId"`）时同样要报出；仅关键字参数（`*`
    之后的参数）也要报出；注解是 `Annotated` 但元数据里没有 `Query`（如一段描述
    字符串）时约束同样会丢，也要报出；默认值写成 `fastapi.Query(...)` 这样的属性
    写法时同样要报出。
    """

    def line_of(argument: str) -> int:
        return _VIOLATION_SOURCE[: _VIOLATION_SOURCE.index(argument + ":")].count("\n") + 1

    tree = ast.parse(_VIOLATION_SOURCE)

    violations = query_default_violations(tree, {"BusinessId"})

    assert violations == [
        (line_of("legacy_id"), "route", "legacy_id"),
        (line_of("member_id"), "route", "member_id"),
        (line_of("tagged_id"), "route", "tagged_id"),
        (line_of("described_id"), "route", "described_id"),
        (line_of("attr_id"), "route", "attr_id"),
        (line_of("room_id"), "route", "room_id"),
    ]


# 每项是（模块层的一行导入, 参数注解）：改名导入、星号导入、模块限定与带引号的属性写法都引用约束别名。
_IMPORT_VIOLATION_CASES = [
    ("from src.web.schemas import BusinessId as Id", "Id"),
    ("from src.web.schemas import CourseSessionDate as Date", "Date"),
    ("from src.web.schemas import *", "BusinessId"),
    ("import src.web.schemas as schemas", "schemas.BusinessId"),
    ("from src.web import schemas", "schemas.BusinessId"),
    ("import src.web.schemas", "src.web.schemas.BusinessId"),
    ("import src.web.schemas as schemas", '"schemas.BusinessId"'),
]


def test_violations_follow_import_bindings():
    """约束别名经改名、星号导入或模块限定写法出现在注解里时，同样按违规报出。"""
    for import_line, annotation in _IMPORT_VIOLATION_CASES:
        source = (
            f"{import_line}\nfrom fastapi import Query\n\n\n"
            f'def route(member_id: {annotation} = Query(alias="memberId")) -> None:\n'
            "    return None\n"
        )
        line = source[: source.index("member_id:")].count("\n") + 1

        violations = query_default_violations(ast.parse(source), {"BusinessId", "CourseSessionDate"})

        assert violations == [(line, "route", "member_id")], (import_line, annotation)


_UNRELATED_SOURCE = """\
from fastapi import Query
from src.models.contracts import BusinessId
from src.web.schemas import MemberResponse
import other.schemas as schemas


def route(
    same_name: BusinessId = Query(),
    response: MemberResponse = Query(),
    other_module: schemas.BusinessId = Query(),
) -> None:
    return None
"""


def test_same_name_from_other_modules_is_not_reported():
    """对照：名字相同但不是约束别名的导入（别的模块的同名类、非别名、别的模块的 schemas）不记违规。"""
    tree = ast.parse(_UNRELATED_SOURCE)

    assert query_default_violations(tree, {"BusinessId", "CourseSessionDate"}) == []


_ANNOTATED_QUERY_SOURCE = """\
from typing import Annotated
import typing
from fastapi import Query
from src.web.schemas import BusinessId


def route(
    queried_id: Annotated[BusinessId, Query()] = Query(),
    bare_id: Annotated[BusinessId, Query] = Query(),
    typed_id: typing.Annotated[BusinessId, Query(alias="typedId")] = Query(alias="typedId"),
) -> None:
    return None
"""


def test_annotated_with_query_is_not_reported():
    """对照：`Annotated` 元数据带 `Query`（类名或调用）的注解不记违规。

    这种注解又另给 `Query(...)` 默认值的组合在路由注册期就被拒绝，不会静默丢约束，
    运行期表现由 tests/api/test_query_constraints.py 钉住。
    """
    tree = ast.parse(_ANNOTATED_QUERY_SOURCE)

    assert query_default_violations(tree, {"BusinessId"}) == []


_ALLOWED_SOURCE = """\
from typing import Annotated, Optional
import typing
from fastapi import Query
from src.web.schemas import BusinessId


def route(
    member_id: Annotated[BusinessId, Query(alias="memberId")],
    typed_id: typing.Annotated[BusinessId, Query(alias="typedId")],
    other_id: BusinessId | None = Query(None, alias="otherId"),
    page: int = Query(1, ge=1),
    legacy_id: Optional[BusinessId] = Query(None),
) -> None:
    return None
"""


def test_allowed_forms_are_not_reported():
    """合规写法都不记违规。

    带 `Query(...)` 默认值的三种（可空联合类型、约束写在 Query 上、Optional 下标）
    在检查范围内；两个 `Annotated` 形式的必填参数没有默认值，不在检查范围内，
    列在这里对照声明形式。
    """
    tree = ast.parse(_ALLOWED_SOURCE)

    assert query_default_violations(tree, {"BusinessId"}) == []
