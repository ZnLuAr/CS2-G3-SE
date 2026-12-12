"""核对设计与源码的公开格式；只需标准库，不运行占位方法或连接数据库。

在仓库根目录运行：python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py -v
这些检查只能发现声明漂移，不能证明权限、事务或 SQL 在 MySQL 中执行正确。
"""

from __future__ import annotations

import ast
import builtins
import copy
from pathlib import Path
import re
import textwrap
import unittest


ROOT = Path(__file__).resolve().parents[2]


def parse_file(path: Path) -> ast.Module:
    """读取 UTF-8 文件并解析语法，不导入依赖、不执行方法。"""
    return ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))


def parse_document_block(block: str) -> ast.Module | None:
    """解析接口代码块；缩进片段先去除公共缩进，纯教学片段不参与契约比较。"""
    for source in (block, textwrap.dedent(block)):
        try:
            return ast.parse(source)
        except (IndentationError, SyntaxError):
            continue
    return None


def expression(node: ast.AST | None) -> str | None:
    """去掉空白差异，保留类型、默认值和参数顺序。"""
    return ast.dump(node, include_attributes=False) if node is not None else None


def callable_arguments(node: ast.FunctionDef, *, bound: bool = False) -> str:
    """比较调用方可见参数；绑定方法在 fixture 暴露时不包含 self。"""
    args = copy.deepcopy(node.args)
    if bound and args.args and args.args[0].arg == "self":
        args.args = args.args[1:]
    return expression(args) or ""


def fields(node: ast.ClassDef) -> dict[str, tuple[str | None, str | None]]:
    """提取类中显式声明的字段、类型和默认值。"""
    return {
        item.target.id: (expression(item.annotation), expression(item.value))
        for item in node.body
        if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name)
    }


def sql_columns(body: str) -> dict[str, tuple[str, bool]]:
    """解析本文固定 DDL 格式中的列类型和可空性；不充当 SQL 执行器。"""
    body = re.sub(r"--[^\n]*", "", body)
    # 只匹配列声明，跳过外键、索引和 CHECK 表达式。
    pattern = (
        r"(?:^|,)\s*(\w+)\s+"
        r"(BIGINT|INT|BOOLEAN|VARCHAR\(\d+\)|CHAR\(\d+\)|"
        r"DECIMAL\(\d+,\d+\)|DATETIME\(6\)|DATE)(?=\s|,|$)"
    )
    result = {}
    for match in re.finditer(pattern, body):
        remainder = body[match.end():].split(",", 1)[0]
        nullable = "NOT NULL" not in remainder and "PRIMARY KEY" not in remainder
        result[match[1]] = (match[2], nullable)
    return result


class ContractConsistencyTests(unittest.TestCase):
    """对照三个独立来源，防止只改文档、源码或表结构中的一个。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.design = (ROOT / "docs/architecture/backend.md").read_text(encoding="utf-8")
        cls.blocks = []
        cls.block_paths: dict[int, Path] = {}
        cls.block_sources: dict[int, str] = {}
        for block in re.findall(r"```python\n(.*?)\n```", cls.design, re.S):
            if "self.session.commit()" in block:
                continue
            parsed = parse_document_block(block)
            if parsed is None:
                continue
            cls.blocks.append(parsed)
            cls.block_sources[id(parsed)] = block
            declared_paths = set(re.findall(
                r"^\s*#\s*((?:main\.py|src/[^\s：:]+\.py|tests/[^\s：:]+\.py))",
                block,
                re.M,
            ))
            if len(declared_paths) == 1:
                cls.block_paths[id(parsed)] = ROOT / declared_paths.pop()
        cls.documented_classes: dict[str, list[ast.ClassDef]] = {}
        cls.documented_class_paths: dict[int, Path | None] = {}
        for block in cls.blocks:
            for node in block.body:
                if isinstance(node, ast.ClassDef):
                    cls.documented_classes.setdefault(node.name, []).append(node)
                    source_before_class = "\n".join(
                        cls.block_sources[id(block)].splitlines()[:node.lineno - 1]
                    )
                    preceding_paths = re.findall(
                        r"^\s*#\s*((?:main\.py|src/[^\s：:]+\.py|tests/[^\s：:]+\.py))",
                        source_before_class,
                        re.M,
                    )
                    cls.documented_class_paths[id(node)] = (
                        ROOT / preceding_paths[-1]
                        if preceding_paths
                        else cls.block_paths.get(id(block))
                    )

    def test_public_fields_defaults_and_literals_match_design(self) -> None:
        """公共数据类的字段、默认值、修饰器及 Literal 值必须一致。"""
        source_data_classes = {}
        required_documentation_paths = {
            ROOT / "src/models/contracts.py",
            ROOT / "src/config.py",
            ROOT / "src/errors/base.py",
        }
        paths = [ROOT / "main.py", *sorted((ROOT / "src").rglob("*.py"))]
        for path in paths:
            for node in parse_file(path).body:
                if isinstance(node, ast.ClassDef) and node.decorator_list:
                    source_data_classes[node.name] = node
                    if path in required_documentation_paths:
                        self.assertIn(node.name, self.documented_classes, f"设计缺少 {node.name}")
                    if node.name in self.documented_classes:
                        with self.subTest(data_class=node.name):
                            documented = self.documented_classes[node.name]
                            for counterpart in documented:
                                self.assertEqual(fields(node), fields(counterpart))
                                self.assertEqual(
                                    list(map(expression, node.decorator_list)),
                                    list(map(expression, counterpart.decorator_list)),
                                )
                elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Subscript):
                    if ast.unparse(node.value.value) != "Literal":
                        continue
                    name = ast.unparse(node.targets[0])
                    matches = [
                        item for block in self.blocks for item in block.body
                        if isinstance(item, ast.Assign)
                        and ast.unparse(item.targets[0]) == name
                    ]
                    with self.subTest(literal=name):
                        self.assertTrue(matches, f"设计缺少 {name}")
                        for counterpart in matches:
                            self.assertEqual(expression(node.value), expression(counterpart.value))

        for name, documented in self.documented_classes.items():
            documented_data_classes = [node for node in documented if node.decorator_list]
            if not documented_data_classes:
                continue
            with self.subTest(documented_data_class=name):
                self.assertIn(name, source_data_classes, f"源码缺少设计中的数据类 {name}")
                for counterpart in documented_data_classes:
                    self.assertEqual(fields(source_data_classes[name]), fields(counterpart))

    def test_service_repository_and_example_signatures_match(self) -> None:
        """服务/仓储方法须完整写入设计，已有示例也不能沿用旧签名。"""
        source_classes: dict[tuple[Path, str], ast.ClassDef] = {}
        source_functions: dict[str, list[tuple[Path, ast.FunctionDef]]] = {}
        source_methods: dict[str, list[tuple[Path, ast.FunctionDef]]] = {}
        paths = [
            ROOT / "main.py",
            *sorted((ROOT / "src").rglob("*.py")),
            *sorted((ROOT / "tests/support").glob("*.py")),
        ]
        for path in paths:
            module = parse_file(path)
            for node in module.body:
                if isinstance(node, ast.FunctionDef):
                    source_functions.setdefault(node.name, []).append((path, node))
            for node in ast.walk(module):
                if isinstance(node, ast.ClassDef):
                    source_classes[(path, node.name)] = node
                    for method in node.body:
                        if isinstance(method, ast.FunctionDef):
                            source_methods.setdefault(method.name, []).append((path, method))

        for name, documented in self.documented_classes.items():
            if not any(any(isinstance(item, ast.FunctionDef) for item in node.body) for node in documented):
                continue
            documented_paths = {
                self.documented_class_paths[id(node)]
                for node in documented
                if self.documented_class_paths[id(node)] is not None
            }
            candidates = [
                (path, node) for (path, class_name), node in source_classes.items()
                if class_name == name and (not documented_paths or path in documented_paths)
            ]
            self.assertTrue(candidates, f"源码缺少设计中对应文件的类 {name}")

        documented_functions: dict[str, list[ast.FunctionDef]] = {}
        for block in self.blocks:
            for node in block.body:
                if isinstance(node, ast.FunctionDef):
                    documented_functions.setdefault(node.name, []).append(node)

        service_methods: dict[str, list[tuple[Path, str, ast.FunctionDef]]] = {}
        for (path, name), node in source_classes.items():
            if path.parent != ROOT / "src/services":
                continue
            matching_classes = [
                counterpart for counterpart in self.documented_classes.get(name, [])
                if self.documented_class_paths[id(counterpart)] == path
            ]
            self.assertTrue(
                matching_classes,
                f"设计缺少 {path.relative_to(ROOT)} 中的 {name}",
            )
            for method in node.body:
                if isinstance(method, ast.FunctionDef) and not method.name.startswith("_"):
                    service_methods.setdefault(method.name, []).append((path, name, method))

        for method_name, implementations in service_methods.items():
            for path, class_name, actual in implementations:
                class_candidates = [
                    method
                    for counterpart in self.documented_classes.get(class_name, [])
                    if self.documented_class_paths[id(counterpart)] == path
                    for method in counterpart.body
                    if isinstance(method, ast.FunctionDef) and method.name == method_name
                ]
                top_level_candidates = (
                    documented_functions.get(method_name, [])
                    if len(implementations) == 1
                    else []
                )
                candidates = [*class_candidates, *top_level_candidates]
                with self.subTest(service=class_name, method=method_name):
                    self.assertTrue(
                        candidates,
                        f"设计缺少 {class_name}.{method_name}",
                    )
                    self.assertTrue(
                        any(
                            expression(actual.args) == expression(counterpart.args)
                            and expression(actual.returns) == expression(counterpart.returns)
                            for counterpart in candidates
                        ),
                        f"设计接口 {class_name}.{method_name} 的签名与源码不一致",
                    )

        for (path, name), node in source_classes.items():
            documented = self.documented_classes.get(name, [])
            actual_methods = {m.name: m for m in node.body if isinstance(m, ast.FunctionDef)}
            declared_methods = {}
            for counterpart in documented:
                documented_path = self.documented_class_paths[id(counterpart)]
                if documented_path is not None and documented_path != path:
                    continue
                for method in counterpart.body:
                    if isinstance(method, ast.FunctionDef):
                        declared_methods.setdefault(method.name, []).append(method)
            if path.parent.name == "db" and declared_methods:
                self.assertTrue(
                    set(declared_methods) <= set(actual_methods),
                    f"{name} 缺少设计中声明的方法",
                )
            for method_name, variants in declared_methods.items():
                with self.subTest(class_name=name, method=method_name):
                    self.assertIn(method_name, actual_methods)
                    for counterpart in variants:
                        actual = actual_methods[method_name]
                        typed_parameters = all(
                            arg.annotation is not None for arg in counterpart.args.args[1:]
                        )
                        if typed_parameters or counterpart.returns:
                            self.assertEqual(expression(actual.args), expression(counterpart.args))
                            if counterpart.returns is not None:
                                self.assertEqual(expression(actual.returns), expression(counterpart.returns))

        for block in self.blocks:
            documented_path = self.block_paths.get(id(block))
            for node in block.body:
                if not isinstance(node, ast.FunctionDef):
                    continue
                is_typed = any(arg.annotation for arg in node.args.args) or node.returns
                if not is_typed:
                    continue
                is_method = bool(node.args.args and node.args.args[0].arg == "self")
                candidates = source_methods.get(node.name, []) if is_method else [
                    *source_functions.get(node.name, []), *source_methods.get(node.name, []),
                ]
                if documented_path is not None:
                    candidates = [
                        (path, candidate) for path, candidate in candidates
                        if path == documented_path
                    ]
                with self.subTest(documented_callable=node.name):
                    self.assertTrue(candidates, f"源码缺少设计中的接口 {node.name}")
                    self.assertTrue(
                        any(
                            callable_arguments(
                                actual,
                                bound=not is_method and bool(
                                    actual.args.args and actual.args.args[0].arg == "self"
                                ),
                            ) == callable_arguments(node)
                            and expression(actual.returns) == expression(node.returns)
                            for _, actual in candidates
                        ),
                        f"设计接口 {node.name} 的签名与源码不一致",
                    )

    def test_storage_fields_types_and_nullability_match_sql(self) -> None:
        """逐表核对存储字段与 SQL 的列、基础类型、可空性和枚举值。"""
        design_tables = dict(re.findall(
            r"CREATE TABLE (\w+) \((.*?)\) ENGINE=InnoDB", self.design, re.S,
        ))
        # 读取初始结构脚本。
        sql_source = (ROOT / "sql/001_initial_schema.sql").read_text(encoding="utf-8")
        tables = dict(re.findall(
            r"CREATE TABLE (\w+) \((.*?)\) ENGINE=InnoDB", sql_source, re.S,
        ))
        self.assertTrue(
            set(design_tables) <= set(tables),
            "架构中展示的核心表必须存在于完整 SQL 脚本",
        )
        for table in design_tables:
            with self.subTest(design_vs_sql=table):
                self.assertEqual(sql_columns(design_tables[table]), sql_columns(tables[table]))
        contracts = parse_file(ROOT / "src/models/contracts.py")
        literals = {
            node.targets[0].id: (
                [value]
                if isinstance((value := ast.literal_eval(node.value.slice)), str)
                else value
            )
            for node in contracts.body
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Subscript)
            and ast.unparse(node.value.value) == "Literal"
        }
        covered = set()
        for path in sorted((ROOT / "src/models").glob("*.py")):
            for node in parse_file(path).body:
                if not isinstance(node, ast.ClassDef):
                    continue
                table_match = re.search(r"对应 (\w+) 表", ast.get_docstring(node) or "")
                if not table_match:
                    continue
                table = table_match[1]
                covered.add(table)
                with self.subTest(table=table):
                    columns = sql_columns(tables[table])
                    self.assertEqual(set(fields(node)), set(columns))
                    for item in node.body:
                        if not isinstance(item, ast.AnnAssign):
                            continue
                        column = item.target.id
                        sql_type, nullable = columns[column]
                        python_type = ast.unparse(item.annotation)
                        self.assertEqual(python_type.endswith(" | None"), nullable, column)
                        base = python_type.removesuffix(" | None")
                        finite_values = literals.get(base)
                        if isinstance(item.annotation, ast.Subscript) and ast.unparse(item.annotation.value) == "Literal":
                            values = ast.literal_eval(item.annotation.slice)
                            finite_values = [values] if isinstance(values, str) else values
                        expected = (
                            "int" if sql_type in {"INT", "BIGINT"}
                            else "bool" if sql_type == "BOOLEAN"
                            else "Decimal" if sql_type.startswith("DECIMAL")
                            else "datetime" if sql_type.startswith("DATETIME")
                            else "date" if sql_type == "DATE"
                            else "str"
                        )
                        self.assertEqual("str" if finite_values is not None else base, expected, column)
                        if finite_values is not None:
                            body = tables[table]
                            values = set(re.findall(rf"\b{column}\s*=\s*'([^']+)'", body))
                            for group in re.findall(rf"\b{column}\s+IN\s*\(([^)]+)\)", body):
                                values.update(re.findall(r"'([^']+)'", group))
                            self.assertEqual(set(finite_values), values, column)
        self.assertEqual(
            covered,
            set(tables) - {"schema_versions"},
        )

    def test_waitlist_history_rule_is_not_frozen_by_unique_constraint(self) -> None:
        """候补的历史记录由用例层校验，表上不设会员与课次的唯一约束；转正记录的预约编号唯一。"""
        sql_source = (ROOT / "sql/001_initial_schema.sql").read_text(encoding="utf-8")
        design_tables = dict(re.findall(
            r"CREATE TABLE (\w+) \((.*?)\) ENGINE=InnoDB", self.design, re.S,
        ))
        sql_tables = dict(re.findall(
            r"CREATE TABLE (\w+) \((.*?)\) ENGINE=InnoDB", sql_source, re.S,
        ))

        self.assertIn("waitlist_entries", design_tables)
        self.assertIn("waitlist_entries", sql_tables)
        for source_name, table_sql in (
            ("后端架构", design_tables["waitlist_entries"]),
            ("初始结构脚本", sql_tables["waitlist_entries"]),
        ):
            with self.subTest(source=source_name):
                self.assertNotRegex(
                    table_sql,
                    r"(?is)(?:UNIQUE\s*(?:KEY|INDEX)?\s*(?:\w+\s*)?\(\s*member_id\s*,\s*session_id\s*\)|"
                    r"UNIQUE\s+(?:KEY|INDEX)\s+\w+\s*\(\s*member_id\s*,\s*session_id\s*\))",
                )
                self.assertRegex(
                    table_sql,
                    r"(?is)UNIQUE\s*\(\s*booking_id\s*\)",
                )

    def test_skeleton_annotations_reference_imported_names(self) -> None:
        """流程、仓储和模型的公开注解使用的名称必须在模块导入或定义。"""
        known_builtins = set(dir(builtins))
        paths = [
            path
            for layer in ("logic", "db", "models")
            for path in sorted((ROOT / "src" / layer).glob("*.py"))
        ]
        for path in paths:
            module = parse_file(path)
            module_names = set(known_builtins)
            for node in ast.walk(module):
                if isinstance(node, ast.Import):
                    module_names.update(alias.asname or alias.name.split(".")[0] for alias in node.names)
                elif isinstance(node, ast.ImportFrom):
                    module_names.update(alias.asname or alias.name for alias in node.names)
            for node in module.body:
                if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    module_names.add(node.name)
                elif isinstance(node, ast.Assign):
                    module_names.update(
                        target.id for target in node.targets if isinstance(target, ast.Name)
                    )
                elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                    module_names.add(node.target.id)

            annotations = []
            for node in ast.walk(module):
                if isinstance(node, ast.AnnAssign):
                    annotations.append(node.annotation)
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                arguments = [
                    *node.args.posonlyargs,
                    *node.args.args,
                    *node.args.kwonlyargs,
                ]
                if node.args.vararg is not None:
                    arguments.append(node.args.vararg)
                if node.args.kwarg is not None:
                    arguments.append(node.args.kwarg)
                annotations.extend(arg.annotation for arg in arguments if arg.annotation is not None)
                if node.returns is not None:
                    annotations.append(node.returns)

            referenced = {
                name.id
                for annotation in annotations
                for name in ast.walk(annotation)
                if isinstance(name, ast.Name)
            }
            with self.subTest(path=path.relative_to(ROOT)):
                self.assertFalse(
                    referenced - module_names,
                    f"骨架注解引用了未导入或未定义名称：{sorted(referenced - module_names)}",
                )

    def test_current_guidance_uses_stable_architecture_titles(self) -> None:
        """当前实现导航应引用稳定标题，不应沿用已删除的章节编号。"""
        current_paths = [
            ROOT / "docs/README.md",
            ROOT / "docs/feature-list.csv",
            ROOT / "src/models/contracts.py",
            ROOT / "src/errors/base.py",
            ROOT / "src/services/__init__.py",
            ROOT / "src/db/booking_repo.py",
            ROOT / "src/db/measurement_repo.py",
            *sorted((ROOT / "src/services").glob("*.py")),
        ]
        stale = re.compile(r"(?:设计|架构|设计文档)第\s*\d+(?:\.\d+)?\s*节")
        for path in current_paths:
            with self.subTest(path=path.relative_to(ROOT)):
                source = path.read_text(encoding="utf-8-sig")
                self.assertIsNone(stale.search(source), "请改用架构文档的稳定标题")

    def test_identity_revalidation_has_a_single_ordered_lock_contract(self) -> None:
        """身份复核与账号变更必须共用账号优先、编号升序的事务锁契约。"""
        account_repo = (ROOT / "src/db/account_repo.py").read_text(encoding="utf-8")
        auth_service = (ROOT / "src/services/auth_service.py").read_text(encoding="utf-8")

        # 仓储声明说明多账号统一按编号升序锁定。
        self.assertIn(
            "def lock_many(self, account_ids: tuple[int, ...]) -> tuple[Account, ...]",
            account_repo,
        )
        self.assertIn("tuple[Member | None, Coach | None]", account_repo)
        self.assertIn("一条带 ORDER BY id 的锁定当前读", account_repo)
        self.assertIn("指定账号与全部启用管理员的并集", account_repo)

        # 身份复核允许归档会员，关联纠正先锁账号再锁旧、新档案。
        self.assertIn("先锁当前账号，再通过 lock_profile_links 锁定并读取", auth_service)
        self.assertIn("以锁内记录复核账号与教练的启用状态", auth_service)
        self.assertIn("归档会员仍可返回可信身份", auth_service)
        self.assertIn("锁持有到调用方 Logic 结束事务", auth_service)
        self.assertIn("先升序锁操作者与目标账号，再升序锁旧、新会员档案", auth_service)
        self.assertIn("先升序锁操作者与目标账号，再升序锁旧、新教练档案", auth_service)

        # 同时核对架构中的账号锁序。
        auth_section = re.search(
            r"### 9\.2 `AuthService`(.*?)(?=^### )",
            self.design,
            re.M | re.S,
        )
        self.assertIsNotNone(auth_section, "必须包含 AuthService 的完整描述")
        auth_doc = auth_section.group(1)
        self.assertIn("并发规则", auth_doc, "AuthService 必须描述并发规则")
        self.assertIn("按 `account_id` 升序", auth_doc, "必须说明账号按编号升序加锁")

    def test_current_schema_version_is_shared_by_all_consumers(self) -> None:
        """应用、seed 和 MySQL fixture 必须引用同一个当前结构版本常量。"""
        connection = parse_file(ROOT / "src/db/connection.py")
        version_assignments = [
            node for node in connection.body
            if (isinstance(node, ast.Assign)
                and any(
                    isinstance(target, ast.Name) and target.id == "CURRENT_SCHEMA_VERSION"
                    for target in node.targets
                ))
            or (isinstance(node, ast.AnnAssign)
                and isinstance(node.target, ast.Name)
                and node.target.id == "CURRENT_SCHEMA_VERSION")
        ]
        self.assertEqual(len(version_assignments), 1)
        self.assertEqual(ast.literal_eval(version_assignments[0].value), 4)

        for relative_path in ("src/app.py", "src/cmd/db.py", "tests/support/mysql.py"):
            module = parse_file(ROOT / relative_path)
            checks = [
                node for node in ast.walk(module)
                if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "check_schema"
            ]
            with self.subTest(consumer=relative_path):
                self.assertTrue(checks, "当前结构版本消费者必须调用 check_schema")
                self.assertTrue(
                    all(
                        any(
                            keyword.arg == "required_version"
                            and isinstance(keyword.value, ast.Name)
                            and keyword.value.id == "CURRENT_SCHEMA_VERSION"
                            for keyword in call.keywords
                        )
                        for call in checks
                    ),
                    "check_schema 必须使用 CURRENT_SCHEMA_VERSION",
                )
        # 文档中可能带类型注解，兼容两种形式
        self.assertTrue(
            "CURRENT_SCHEMA_VERSION = 4" in self.design
            or "CURRENT_SCHEMA_VERSION: int = 4" in self.design,
            "文档中必须声明 CURRENT_SCHEMA_VERSION = 4"
        )

    def test_operation_check_registration_follows_schema_script(self) -> None:
        """结构脚本新增的操作名必须恰好登记为必需操作名：只改脚本不改登记时在这里拦住。"""
        sql_source = (ROOT / "sql/001_initial_schema.sql").read_text(encoding="utf-8")
        match = re.search(
            r"CONSTRAINT\s+ck_operation_records_operation\s+CHECK\s*\((.*?)\)\s*,\s*CONSTRAINT",
            sql_source, re.S,
        )
        self.assertIsNotNone(match, "初始脚本必须包含操作记录表的操作约束")
        script_values = set(re.findall(r"'([^']+)'", match.group(1)))
        # v4 初始脚本首发时操作约束的九个取值（后端分册 12.6.12「幂等操作记录」）；
        # 报修与教练建档是之后就地修改加入脚本并登记的，不在首发九个之内。
        initial_operation_values = {
            "create_member", "sell_gym_card", "sell_lesson_package", "create_session",
            "cancel_session", "book", "cancel_booking", "register_entry", "join_waitlist",
        }
        connection = parse_file(ROOT / "src/db/connection.py")
        assignments = [
            node for node in connection.body
            if isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == "REQUIRED_OPERATION_CHECK_VALUES"
        ]
        self.assertEqual(len(assignments), 1)
        registered = set(ast.literal_eval(assignments[0].value))
        self.assertEqual(
            script_values - initial_operation_values, registered,
            "登记的必需操作名必须等于结构脚本相对 v4 首发新增的操作名",
        )

    def test_booking_checks_duplicate_before_capacity_everywhere(self) -> None:
        """预约详细流程都必须先检查重复预约，再检查容量。"""
        # 检查预约方法合同中的事务步骤。
        booking_section = re.search(
            r"^#### [\d.]+ `BookingService\.book`(.*?)(?=^#### )",
            self.design,
            re.M | re.S,
        )
        self.assertIsNotNone(booking_section, "必须包含 BookingService.book 的详细描述")
        section = booking_section.group(1)

        # 检查是否先检查重复（步骤6），再检查容量（步骤7）
        duplicate_check = "同会员同课次历史"
        capacity_check = "容量"

        self.assertIn(duplicate_check, section, "必须检查重复预约")
        self.assertIn(capacity_check, section, "必须检查容量")
        self.assertLess(
            section.index(duplicate_check),
            section.index(capacity_check),
            "必须先检查重复预约，再检查容量"
        )


if __name__ == "__main__":
    unittest.main()
