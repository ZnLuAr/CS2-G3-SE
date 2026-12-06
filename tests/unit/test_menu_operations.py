"""菜单项的操作名必须是 Operation 枚举成员：CLI 用它记录失败与拒绝，用例层用同一个名字记录成功。

两层核对：
1. 运行期：对 menus 模块的全部菜单函数（主菜单按角色显示的每个子菜单）逐一构造，每个菜单函数一个用例，
   用例内遍历四种角色，核对每个菜单项的 operation 都在 Operation 枚举值集合里。
2. 源码：解析 CLI 包（src/ui/cli）下的全部源码，要求每个 MenuItem(...) 调用的 operation 关键字都写成
   Operation.<成员>.value。字面量的值与枚举成员相同，运行期核对分不出来，菜单项改回字面量只能由这一层抓住；
   登录菜单项不在菜单函数里，直接写在 app.py，也由这一层核对。
"""

from __future__ import annotations

import ast
from pathlib import Path
from unittest.mock import Mock

import pytest

from src.logging import Operation
from src.ui.cli import menus

ROLES = ("member", "coach", "receptionist", "admin")
# 与 GymCLI._sections 登记的子菜单一一对应；新增菜单函数时在这里登记。
MENU_BUILDERS = [
    menus.member_menu,
    menus.product_menu,
    menus.course_menu,
    menus.booking_menu,
    menus.attendance_menu,
    menus.review_menu,
    menus.equipment_menu,
    menus.measurement_menu,
    menus.report_menu,
    menus.auth_menu,
    menus.notification_menu,
    menus.recommendation_menu,
]
KNOWN_OPERATIONS = {op.value for op in Operation}


def _items_across_roles(build):
    """按四种角色分别构造菜单，返回 (角色, 菜单项) 列表。"""
    items = []
    for role in ROLES:
        handler = Mock()
        handler.current_role = role
        items.extend((role, item) for item in build(handler))
    return items


def test_every_menu_builder_is_listed():
    """menus 模块里每个菜单函数都在核对范围内，新增菜单函数而不登记会被发现。"""
    defined = sorted(
        name for name in dir(menus)
        if name.endswith("_menu") and not name.startswith("_") and callable(getattr(menus, name))
    )

    assert defined == sorted(build.__name__ for build in MENU_BUILDERS)


@pytest.mark.parametrize("build", MENU_BUILDERS, ids=lambda build: build.__name__)
def test_menu_operations_are_known_operation_names(build):
    unknown = [
        (role, item.key, item.operation)
        for role, item in _items_across_roles(build)
        if item.operation not in KNOWN_OPERATIONS
    ]

    assert unknown == []


def _cli_sources():
    """返回 CLI 包内每个源码文件的语法树，键为相对包目录的路径。"""
    package = Path(menus.__file__).parent
    return {
        path.relative_to(package).as_posix(): ast.parse(path.read_text(encoding="utf-8"))
        for path in sorted(package.rglob("*.py"))
    }


def _is_menu_item_reference(node) -> bool:
    """是否直接写到 MenuItem 这个名字：裸名 MenuItem，或属性访问 menus.MenuItem。"""
    return (isinstance(node, ast.Name) and node.id == "MenuItem") or (
        isinstance(node, ast.Attribute) and node.attr == "MenuItem"
    )


def _menu_item_operation_keywords():
    """返回每个 MenuItem(...) 调用的 (文件, 行号, operation 关键字的值节点)，以及缺该关键字的 (文件, 行号)。"""
    keywords, missing = [], []
    for name, tree in _cli_sources().items():
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and _is_menu_item_reference(node.func)):
                continue
            keyword = next((kw for kw in node.keywords if kw.arg == "operation"), None)
            if keyword is None:
                missing.append((name, node.lineno))
            else:
                keywords.append((name, node.lineno, keyword.value))
    return keywords, missing


def _menu_item_aliases():
    """返回把 MenuItem 换成别的名字的写法 (文件, 行号, 新名字)：带 as 的导入，或赋值给别的名字。

    换了名字之后，按 MenuItem 收集调用的静态核对就看不到它，所以这种写法本身不允许。
    """
    aliases = []
    for name, tree in _cli_sources().items():
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                aliases.extend(
                    (name, alias.lineno, alias.asname)
                    for alias in node.names if alias.name == "MenuItem" and alias.asname
                )
            elif isinstance(node, (ast.Assign, ast.AnnAssign)) and _is_menu_item_reference(node.value):
                aliases.append((name, node.lineno, ast.unparse(node.value)))
    return aliases


def _referenced_menu_builders():
    """返回 CLI 源码里经 menus.<名字>_menu 引用的菜单函数名，即实际登记进主菜单的构造函数。"""
    return {
        node.attr
        for tree in _cli_sources().values()
        for node in ast.walk(tree)
        if (
            isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
            and node.value.id == "menus" and node.attr.endswith("_menu")
        )
    }


def _is_enum_member_value(node) -> bool:
    """是否为 Operation.<成员>.value：对 Operation 的属性访问再取 value。"""
    return (
        isinstance(node, ast.Attribute) and node.attr == "value"
        and isinstance(node.value, ast.Attribute)
        and isinstance(node.value.value, ast.Name) and node.value.value.id == "Operation"
    )


def test_menu_item_is_not_renamed_in_cli_sources():
    assert _menu_item_aliases() == []


def test_menu_operations_reference_the_enum_instead_of_literals():
    keywords, missing = _menu_item_operation_keywords()

    assert missing == []
    assert keywords, "CLI 源码里没有找到 MenuItem 调用"
    not_referenced = [
        (name, lineno, ast.unparse(node)) for name, lineno, node in keywords if not _is_enum_member_value(node)
    ]
    assert not_referenced == []


def test_every_builder_registered_in_the_main_menu_is_listed():
    """登记进主菜单的构造函数（app.py 的 _sections 经 menus.<名字>_menu 引用）都在 MENU_BUILDERS 里。"""
    referenced = _referenced_menu_builders()

    assert referenced, "CLI 源码里没有找到 menus.<名字>_menu 引用"
    assert referenced <= {build.__name__ for build in MENU_BUILDERS}


def test_member_and_admin_see_their_items():
    member, admin = Mock(), Mock()
    member.current_role, admin.current_role = "member", "admin"
    assert [item.operation for item in menus.notification_menu(member)] == [
        "notification.list", "notification.read", "notification.read_all",
    ]
    assert [item.operation for item in menus.recommendation_menu(admin)] == [
        "recommendation.query", "course_tag.list", "course_tag.add", "course_tag.remove",
    ]
