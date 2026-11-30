"""菜单项的操作名必须是 Operation 枚举成员：CLI 用它记录失败与拒绝，用例层用同一个名字记录成功。

只检查通知与推荐菜单。评价、体测、报表菜单仍在用字面量操作名，补枚举另开 PR。
"""

from __future__ import annotations

from unittest.mock import Mock

import pytest

from src.logging import Operation
from src.ui.cli import menus

ROLES = ("member", "coach", "receptionist", "admin")
OWN_MENU_BUILDERS = [menus.notification_menu, menus.recommendation_menu]


@pytest.mark.parametrize("build", OWN_MENU_BUILDERS)
@pytest.mark.parametrize("role", ROLES)
def test_menu_operations_are_known_operation_names(build, role):
    handler = Mock()
    handler.current_role = role

    unknown = [item.operation for item in build(handler) if item.operation not in {op.value for op in Operation}]

    assert unknown == []


def test_member_and_admin_see_their_items():
    member, admin = Mock(), Mock()
    member.current_role, admin.current_role = "member", "admin"
    assert [item.operation for item in menus.notification_menu(member)] == [
        "notification.list", "notification.read", "notification.read_all",
    ]
    assert [item.operation for item in menus.recommendation_menu(admin)] == [
        "recommendation.query", "course_tag.list", "course_tag.add", "course_tag.remove",
    ]
