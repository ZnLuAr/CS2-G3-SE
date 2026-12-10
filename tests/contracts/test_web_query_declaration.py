"""查询参数约束声明形式的静态守卫。

注解为约束类型别名的查询参数（不论必填还是带具体默认值）如果写成「参数 =
Query(...)」的默认值形式，参数类型别名（例如 `BusinessId`）上的全部约束会在
FastAPI 与 Pydantic 2 的当前组合下被静默丢弃，非法值不经校验直接进入路由函数，
运行期没有任何警告。行为用例只能证明当前框架版本的表现，拦不住之后新写的路由，
所以本守卫改为解析路由模块的源码，不导入任何模块。合规的声明形式有三种：必填
参数用 `Annotated[类型, Query(...)]` 形式声明；可空参数保持
`类型 | None = Query(...)` 的联合注解形式；约束直接写在 `Query(...)` 上的参数
（如 `page: int = Query(1, ge=1)`）不受影响。`Annotated` 形式不再用 `=` 另给
默认值，两者同时使用在路由注册期就会被拒绝。
"""

from pathlib import Path
import ast


ROOT = Path(__file__).resolve().parents[2]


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


def query_default_violations(tree: ast.AST, aliases: set[str]) -> list[tuple[int, str, str]]:
    """找出默认值写法的 Query(...) 查询参数里会丢约束的声明。

    遍历模块里所有函数定义，检查每个带默认值的参数：默认值是 Query(...) 调用
    且注解不是合规形式（Annotated 下标、沿 `|` 链含 None 的联合类型、Optional
    下标）时，只要注解引用了 aliases 里的约束别名，就记一条 (行号, 函数名,
    参数名) 违规，按出现顺序返回。位置参数的默认值按仅位置参数加普通位置参数
    的末尾对齐切分，仅位置参数一并检查。注解写成字符串字面量时先解析成表达式
    再判断，解析失败让异常直接抛出。注解不引用约束别名的参数（如
    `page: int = Query(1, ge=1)`）的约束写在 Query(...) 上，不会丢，不算违规。
    """

    def is_query_call(value: ast.expr) -> bool:
        if not isinstance(value, ast.Call):
            return False
        return (isinstance(value.func, ast.Name) and value.func.id == "Query") or (
            isinstance(value.func, ast.Attribute) and value.func.attr == "Query"
        )

    def keeps_constraints(annotation: ast.expr) -> bool:
        if isinstance(annotation, ast.Subscript):
            target = annotation.value
            if isinstance(target, ast.Name) and target.id in {"Annotated", "Optional"}:
                return True
            if isinstance(target, ast.Attribute) and target.attr in {"Annotated", "Optional"}:
                return True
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
            if argument.annotation is None or not is_query_call(default):
                continue
            annotation = argument.annotation
            if isinstance(annotation, ast.Constant) and isinstance(annotation.value, str):
                annotation = ast.parse(annotation.value, mode="eval").body
            if keeps_constraints(annotation):
                continue
            if any(isinstance(part, ast.Name) and part.id in aliases for part in ast.walk(annotation)):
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
            total += sum(
                1
                for default in defaults
                if isinstance(default, ast.Call)
                and (
                    (isinstance(default.func, ast.Name) and default.func.id == "Query")
                    or (isinstance(default.func, ast.Attribute) and default.func.attr == "Query")
                )
            )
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
from fastapi import Query


def route(
    legacy_id: BusinessId = Query(),
    /,
    member_id: BusinessId = Query(alias="memberId"),
    tagged_id: "BusinessId" = Query(alias="taggedId"),
    *,
    room_id: BusinessId = Query(),
) -> None:
    return None
"""


def test_violations_are_reported():
    """默认值写法引用约束别名时，违规精确指向该参数的行号、函数名与参数名。

    仅位置参数（`/` 之前的参数）带默认值时同样要报出，不能因默认值对齐错位漏报；
    注解写成字符串字面量（如 `"BusinessId"`）时同样要报出；仅关键字参数（`*`
    之后的参数）也要报出。
    """

    def line_of(argument: str) -> int:
        return _VIOLATION_SOURCE[: _VIOLATION_SOURCE.index(argument + ":")].count("\n") + 1

    tree = ast.parse(_VIOLATION_SOURCE)

    violations = query_default_violations(tree, {"BusinessId"})

    assert violations == [
        (line_of("legacy_id"), "route", "legacy_id"),
        (line_of("member_id"), "route", "member_id"),
        (line_of("tagged_id"), "route", "tagged_id"),
        (line_of("room_id"), "route", "room_id"),
    ]


_ALLOWED_SOURCE = """\
from typing import Optional
import typing


def route(
    member_id: Annotated[BusinessId, Query(alias="memberId")] = Query(alias="memberId"),
    typed_id: typing.Annotated[BusinessId, Query(alias="typedId")] = Query(alias="typedId"),
    other_id: BusinessId | None = Query(None, alias="otherId"),
    page: int = Query(1, ge=1),
    legacy_id: Optional[BusinessId] = Query(None),
) -> None:
    return None
"""


def test_allowed_forms_are_not_reported():
    """五种合规写法都不记违规。"""
    tree = ast.parse(_ALLOWED_SOURCE)

    assert query_default_violations(tree, {"BusinessId"}) == []
