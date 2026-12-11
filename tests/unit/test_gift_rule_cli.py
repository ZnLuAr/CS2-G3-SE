"""赠卡规则命令行交互：菜单角色过滤、分页浏览、创建 / 替换 / 启停与异常透传。"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import Mock

import pytest

from src.errors.business import ConflictError, InputCancelled, NotFoundError
from src.models.contracts import Actor, LessonPackageGiftRuleView, Page
from src.logging import Operation
from src.ui.cli.handlers.product import ProductHandler
from src.ui.cli.menus import product_menu


def _actor(role="admin"):
    return Actor(account_id=1, role=role, member_id=None, coach_id=None)


def _input(monkeypatch, values):
    monkeypatch.setattr("builtins.input", Mock(side_effect=values))


def _view(**overrides):
    values = dict(
        id=11,
        trigger_product_id=3,
        reward_gym_card_product_id=7,
        reward_quantity=1,
        activation_policy="immediate",
        version=1,
        is_active=True,
        created_at=datetime(2026, 12, 1, 6, 0, 0, tzinfo=timezone.utc),
        updated_at=datetime(2026, 12, 1, 6, 0, 0, tzinfo=timezone.utc),
    )
    values.update(overrides)
    return LessonPackageGiftRuleView(**values)


def _handler(logic, actor):
    return ProductHandler(
        logic, Mock(), Mock(), Mock(), lambda: actor, timezone_name="Asia/Shanghai"
    )


def test_product_menu_shows_gift_items_for_admin_only():
    coach_items = product_menu(_handler(Mock(), _actor("coach")))
    assert coach_items == []
    member_items = product_menu(_handler(Mock(), _actor("member")))
    assert [item.key for item in member_items] == ["10", "11", "12", "13", "14", "19", "20", "21"]
    assert [item.operation for item in member_items] == [
        Operation.GYM_CARD_QUERY.value,
        Operation.GYM_CARD_QUERY.value,
        Operation.LESSON_PACKAGE_QUERY.value,
        Operation.LESSON_PACKAGE_QUERY.value,
        Operation.GYM_MEMBERSHIP_QUERY.value,
        Operation.SALE_ORDER_QUERY.value,
        Operation.SALE_ORDER_QUERY.value,
        Operation.ENTRY_QUERY.value,
    ]
    admin_items = product_menu(_handler(Mock(), _actor("admin")))
    assert [item.key for item in admin_items] == [str(number) for number in range(1, 24)]
    gift_and_sale = [item for item in admin_items if item.key in {"6", "7", "8", "9", "17", "18"}]
    assert [item.label for item in gift_and_sale] == [
        "赠卡规则列表", "创建赠卡规则", "替换赠卡规则", "赠卡规则启停",
        "销售产品", "按请求编号核实销售",
    ]
    assert [item.operation for item in gift_and_sale] == [
        Operation.GIFT_RULE_QUERY.value,
        Operation.GIFT_RULE_CREATE.value,
        Operation.GIFT_RULE_REPLACE.value,
        Operation.GIFT_RULE_SET_ACTIVE.value,
        Operation.PRODUCT_SELL.value,
        Operation.SALE_REQUEST_QUERY.value,
    ]


def test_product_menu_shows_sale_items_for_receptionist():
    items = product_menu(_handler(Mock(), _actor("receptionist")))
    assert [item.key for item in items] == [
        "1", "2", "10", "11", "12", "13", "14", "17", "18", "19", "20", "21", "22", "23",
    ]
    sale_items = [item for item in items if item.key in {"17", "18"}]
    assert [item.operation for item in sale_items] == [
        Operation.PRODUCT_SELL.value,
        Operation.SALE_REQUEST_QUERY.value,
    ]


def test_menu_items_registered_in_menu_builders():
    from tests.unit.test_menu_operations import MENU_BUILDERS

    assert product_menu in MENU_BUILDERS


def test_list_gift_rules_uses_browse_pages(monkeypatch, capsys):
    actor = _actor()
    page = Page(items=[_view()], total=1, page=1, page_size=20)
    logic = Mock(list_gift_rules=Mock(return_value=page))
    handler = _handler(logic, actor)
    _input(monkeypatch, ["0", "0"])

    handler.list_gift_rules()

    query = logic.list_gift_rules.call_args.args[1]
    assert query.trigger_product_id is None
    output = capsys.readouterr().out
    assert "版本" in output
    assert "启用" in output


def test_list_gift_rules_filters_by_trigger(monkeypatch):
    page = Page(items=[], total=0, page=1, page_size=20)
    logic = Mock(list_gift_rules=Mock(return_value=page))
    handler = _handler(logic, _actor())
    _input(monkeypatch, ["3", "0"])

    handler.list_gift_rules()

    query = logic.list_gift_rules.call_args.args[1]
    assert query.trigger_product_id == 3


def test_list_gift_rules_empty_page_message(monkeypatch, capsys):
    page = Page(items=[], total=0, page=1, page_size=20)
    logic = Mock(list_gift_rules=Mock(return_value=page))
    handler = _handler(logic, _actor())
    _input(monkeypatch, ["0", "0"])

    handler.list_gift_rules()

    assert "暂无记录。" in capsys.readouterr().out


def test_create_gift_rule_prompts_and_confirms(monkeypatch, capsys):
    logic = Mock(create_gift_rule=Mock(return_value=_view()))
    handler = _handler(logic, _actor())
    _input(monkeypatch, ["3", "7", "1", "y"])

    handler.create_gift_rule()

    logic.create_gift_rule.assert_called_once()
    data = logic.create_gift_rule.call_args.args[1]
    assert (data.trigger_product_id, data.reward_gym_card_product_id) == (3, 7)
    assert data.reward_quantity == 1
    assert data.activation_policy == "immediate"
    assert "创建后立即启用" in capsys.readouterr().out


def test_create_gift_rule_append_asks_quantity(monkeypatch):
    logic = Mock(create_gift_rule=Mock(return_value=_view(activation_policy="append")))
    handler = _handler(logic, _actor())
    _input(monkeypatch, ["3", "7", "2", "3", "y"])

    handler.create_gift_rule()

    data = logic.create_gift_rule.call_args.args[1]
    assert data.activation_policy == "append"
    assert data.reward_quantity == 3


def test_create_gift_rule_cancel_does_not_call_logic(monkeypatch):
    logic = Mock()
    handler = _handler(logic, _actor())
    _input(monkeypatch, ["3", "7", "1", "n"])

    handler.create_gift_rule()

    assert not logic.mock_calls


def test_replace_gift_rule_shows_current_and_confirms(monkeypatch, capsys):
    confirms = []
    monkeypatch.setattr(
        "src.ui.cli.prompts.prompt_confirm", lambda label: confirms.append(label) or True
    )
    logic = Mock(
        get_gift_rule=Mock(return_value=_view()),
        replace_gift_rule=Mock(return_value=_view(version=2, is_active=True)),
    )
    handler = _handler(logic, _actor())
    _input(monkeypatch, ["11", "9", "1"])

    handler.replace_gift_rule()

    logic.replace_gift_rule.assert_called_once()
    rule_id = logic.replace_gift_rule.call_args.args[1]
    revision = logic.replace_gift_rule.call_args.args[2]
    assert rule_id == 11
    assert revision.reward_gym_card_product_id == 9
    assert confirms and "原版本 1 将停用，新版本 2" in confirms[0]


def test_replace_gift_rule_cancel_keeps_original(monkeypatch):
    logic = Mock(
        get_gift_rule=Mock(return_value=_view()),
        replace_gift_rule=Mock(),
    )
    handler = _handler(logic, _actor())
    _input(monkeypatch, ["11", "9", "1", "n"])

    handler.replace_gift_rule()

    assert not logic.replace_gift_rule.mock_calls


def test_set_gift_rule_active_confirms(monkeypatch):
    confirms = []
    monkeypatch.setattr(
        "src.ui.cli.prompts.prompt_confirm", lambda label: confirms.append(label) or True
    )
    logic = Mock(
        get_gift_rule=Mock(return_value=_view(is_active=False)),
        set_gift_rule_active=Mock(return_value=_view()),
    )
    handler = _handler(logic, _actor())
    _input(monkeypatch, ["11", "2"])

    handler.set_gift_rule_active()

    logic.set_gift_rule_active.assert_called_once()
    assert logic.set_gift_rule_active.call_args.args[2] is False
    assert confirms and "已有的赠送不变" in confirms[0]
    assert "销售" not in confirms[0]


def test_set_gift_rule_active_activate(monkeypatch):
    logic = Mock(
        get_gift_rule=Mock(return_value=_view(is_active=False)),
        set_gift_rule_active=Mock(return_value=_view()),
    )
    handler = _handler(logic, _actor())
    _input(monkeypatch, ["11", "1", "y"])

    handler.set_gift_rule_active()

    assert logic.set_gift_rule_active.call_args.args[2] is True


def test_create_gift_rule_rejects_quantity_over_business_limit_at_prompt(monkeypatch, capsys):
    """奖励数量超过业务上限 100：提示处要求重输，不会等到确认后才被服务层拒绝。"""
    logic = Mock(create_gift_rule=Mock(return_value=_view(activation_policy="append")))
    handler = _handler(logic, _actor())
    _input(monkeypatch, ["3", "7", "2", "101", "3", "y"])

    handler.create_gift_rule()

    data = logic.create_gift_rule.call_args.args[1]
    assert data.reward_quantity == 3
    assert "请输入有效整数（最小 1）（最大 100）。" in capsys.readouterr().out


def test_replace_gift_rule_rejects_rule_id_over_bigint_range_at_prompt(monkeypatch):
    """规则编号超过有符号 BIGINT 上限：提示处要求重输。"""
    logic = Mock(
        get_gift_rule=Mock(return_value=_view()),
        replace_gift_rule=Mock(return_value=_view(version=2)),
    )
    handler = _handler(logic, _actor())
    _input(monkeypatch, ["9223372036854775808", "11", "9", "1", "y"])

    handler.replace_gift_rule()

    assert logic.replace_gift_rule.call_args.args[1] == 11


def test_list_gift_rules_keeps_zero_as_no_filter(monkeypatch):
    """列表的触发课包编号加编号上限后，0 仍表示全部。"""
    page = Page(items=[], total=0, page=1, page_size=20)
    logic = Mock(list_gift_rules=Mock(return_value=page))
    handler = _handler(logic, _actor())
    _input(monkeypatch, ["9223372036854775808", "0", "0"])

    handler.list_gift_rules()

    query = logic.list_gift_rules.call_args.args[1]
    assert query.trigger_product_id is None


@pytest.mark.parametrize(
    "action, answers, error",
    [
        ("get_gift_rule_flow", ["11"], NotFoundError("赠卡规则不存在")),
        ("set_gift_rule_active", ["11", "1", "y"], ConflictError("该课包产品已有启用的赠卡规则版本")),
    ],
)
def test_handlers_do_not_swallow_exceptions(monkeypatch, action, answers, error):
    if action == "get_gift_rule_flow":
        logic = Mock()
        logic.get_gift_rule = Mock(side_effect=error)
        handler = _handler(logic, _actor())
        method = handler.replace_gift_rule
        answers = ["11"]
    else:
        logic = Mock(
            get_gift_rule=Mock(return_value=_view()),
            set_gift_rule_active=Mock(side_effect=error),
        )
        handler = _handler(logic, _actor())
        method = handler.set_gift_rule_active
    _input(monkeypatch, answers)

    with pytest.raises(type(error)):
        method()


def test_cancel_at_first_prompt_does_not_call_logic(monkeypatch):
    logic = Mock()
    handler = _handler(logic, _actor())
    _input(monkeypatch, ["q"])

    with pytest.raises(InputCancelled):
        handler.create_gift_rule()

    assert not logic.mock_calls
