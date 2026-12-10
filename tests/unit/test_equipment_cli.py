"""器械 CLI 隔离回归：菜单角色过滤、交互链路、取消、请求编号与展示。"""

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import ANY, Mock, call

import pytest

from src.errors import InputCancelled
from src.models.contracts import Actor, EquipmentInput, EquipmentQuery, EquipmentUpdateInput, EquipmentView, MaintenanceView, Page, PageRequest
from src.logic.equipment_logic import EquipmentLogic
from src.ui.cli.app import GymCLI, invoke_action
from src.ui.cli.handlers.equipment import EquipmentHandler
from src.ui.cli.menus import equipment_menu

MEMBER = Actor(account_id=1, role="member", member_id=10, coach_id=None)
COACH = Actor(account_id=3, role="coach", member_id=None, coach_id=20)
ADMIN = Actor(account_id=5, role="admin", member_id=None, coach_id=None)
RECEPTIONIST = Actor(account_id=6, role="receptionist", member_id=None, coach_id=None)
NOW = datetime(2026, 12, 6, 8, 0, 0, tzinfo=timezone.utc)
REQUEST_ID = "6f1c1c2a-8f8f-4f6a-9d2b-2a7f4c0f5e11"

EQUIPMENT_VIEW = EquipmentView(
    id=7, asset_code="EQ-1", name="跑步机", location="一楼", status="available",
    created_at=NOW, updated_at=NOW,
)
MAINTENANCE_OPEN = MaintenanceView(
    id=30, equipment_id=7, description="跑带异响", reported_at=NOW,
    resolved_at=None, operator_id=1, resolved_by=None,
)
MAINTENANCE_DONE = MaintenanceView(
    id=30, equipment_id=7, description="跑带异响", reported_at=NOW,
    resolved_at=NOW, operator_id=1, resolved_by=ADMIN.account_id,
)


def handler(logic, actor=ADMIN):
    return EquipmentHandler(logic, lambda: actor, timezone_name="Asia/Shanghai")


# ---- 菜单 ----


@pytest.mark.parametrize("actor,keys", [
    (MEMBER, ["1", "2", "3", "4"]),
    (COACH, ["1", "2", "3", "4"]),
    (RECEPTIONIST, ["1", "2", "3", "4"]),
    (ADMIN, ["1", "2", "3", "4", "5", "6", "7", "8", "9"]),
])
def test_role_specific_equipment_menu(actor, keys):
    menu = equipment_menu(handler(Mock(spec=EquipmentLogic), actor))
    assert [item.key for item in menu] == keys
    assert menu[0].label == "器械列表"
    assert menu[0].operation == "equipment.query"
    assert menu[3].label == "按请求编号核实报修"
    assert menu[3].operation == "equipment.query"


# ---- 完整导航链路 ----


def test_cli_navigation_create_report_finish_retire(monkeypatch, capsys):
    logic = Mock(spec=EquipmentLogic)
    logic.create_equipment.return_value = EQUIPMENT_VIEW
    logic.get_equipment.return_value = EQUIPMENT_VIEW
    logic.update_equipment.return_value = EQUIPMENT_VIEW
    logic.report_fault.return_value = MAINTENANCE_OPEN
    logic.finish_maintenance.return_value = MAINTENANCE_DONE
    logic.retire_equipment.return_value = EquipmentView(
        id=7, asset_code="EQ-1", name="跑步机", location="一楼", status="retired",
        created_at=NOW, updated_at=NOW,
    )
    handlers = SimpleNamespace(
        equipment=handler(logic),
        **{name: Mock() for name in (
            "auth", "member", "product", "course", "booking", "attendance",
            "review", "measurement", "report", "notification", "recommendation",
        )},
    )
    cli = GymCLI(handlers, lambda: ADMIN, lambda: None)
    # 主菜单 7 进器械子菜单：6 新增、3 报修、8 完成维修、9 报废，各步操作后 0 返回主菜单，最后退出程序。
    answers = iter((
        "7", "6", "EQ-1", "跑步机", "一楼", "y", "0",
        "7", "3", "7", "跑带异响", "y", "0",
        "7", "8", "30", "y", "0",
        "7", "9", "7", "y", "0",
        "0",
    ))
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    assert cli.run() == 0
    output = capsys.readouterr().out
    assert "EQ-1" in output and "跑步机" in output
    assert "未修复" in output and "已修复" in output
    assert "已报废" in output
    assert logic.create_equipment.call_args == call(
        ADMIN, EquipmentInput(asset_code="EQ-1", name="跑步机", location="一楼"),
    )
    assert logic.report_fault.call_args == call(ADMIN, 7, "跑带异响", ANY)
    uuid.UUID(logic.report_fault.call_args.args[3])
    logic.finish_maintenance.assert_called_once_with(ADMIN, 30)
    logic.retire_equipment.assert_called_once_with(ADMIN, 7)


def test_cli_update_submits_full_profile(monkeypatch, capsys):
    logic = Mock(spec=EquipmentLogic)
    logic.get_equipment.return_value = EQUIPMENT_VIEW
    logic.update_equipment.return_value = EQUIPMENT_VIEW
    answers = iter(("7", "椭圆机", "二楼", "y"))
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    handler(logic).update_equipment()
    assert "资产编号：EQ-1" in capsys.readouterr().out
    assert logic.update_equipment.call_args == call(
        ADMIN, 7, EquipmentUpdateInput(name="椭圆机", location="二楼"),
    )


def test_cli_update_escapes_control_characters_in_prompts(monkeypatch):
    stored = EquipmentView(
        id=7, asset_code="EQ-1", name="机台\x1b[2J", location="一楼\x1b[2J",
        status="available", created_at=NOW, updated_at=NOW,
    )
    logic = Mock(spec=EquipmentLogic)
    logic.get_equipment.return_value = stored
    logic.update_equipment.return_value = stored
    answers = iter(("7", "新名", "新位", "y"))
    prompts_seen = []
    monkeypatch.setattr(
        "builtins.input", lambda prompt: (prompts_seen.append(prompt), next(answers))[1],
    )
    handler(logic).update_equipment()
    # 提示语里的控制字符转成可见字面转义，不把清屏序列发给终端；普通文本原样保留。
    assert prompts_seen[1] == "新名称（原 机台\\x1b[2J，q 取消）："
    assert prompts_seen[2] == "新位置（原 一楼\\x1b[2J，q 取消）："
    assert all("\x1b[" not in prompt for prompt in prompts_seen)


@pytest.mark.parametrize("method,answers", [
    ("create_equipment", ("EQ-1", "跑步机", "一楼", "n")),
    ("create_equipment", ("EQ-1", "跑步机", "q")),
    ("report_fault", ("7", "跑带异响", "n")),
    ("finish_maintenance", ("30", "n")),
    ("retire_equipment", ("7", "n")),
])
def test_cli_cancellation_never_calls_write(monkeypatch, method, answers):
    inputs = iter(answers)
    monkeypatch.setattr("builtins.input", lambda prompt: next(inputs))
    logic = Mock(spec=EquipmentLogic)
    logic.get_equipment.return_value = EQUIPMENT_VIEW  # 报废前的回显
    result = invoke_action(getattr(handler(logic), method), operation="equipment.test")
    assert result.action == "continue"
    assert logic.create_equipment.call_count == 0
    assert logic.update_equipment.call_count == 0
    assert logic.report_fault.call_count == 0
    assert logic.finish_maintenance.call_count == 0
    assert logic.retire_equipment.call_count == 0


def test_cli_input_cancelled_propagates(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt: "q")
    logic = Mock(spec=EquipmentLogic)
    with pytest.raises(InputCancelled):
        handler(logic).get_equipment()
    assert not logic.mock_calls


# ---- 报修请求编号 ----


def test_cli_report_fault_prints_request_id_before_submit(monkeypatch, capsys):
    """确认后先生成并打印请求编号与核实提示，再带编号调用用例层。"""
    logic = Mock(spec=EquipmentLogic)
    logic.report_fault.return_value = MAINTENANCE_OPEN
    output_when_called = {}

    def capture_output_at_call(actor, equipment_id, description, request_id):
        output_when_called["out"] = capsys.readouterr().out
        return MAINTENANCE_OPEN

    logic.report_fault.side_effect = capture_output_at_call
    answers = iter(("7", "跑带异响", "y"))
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    handler(logic).report_fault()
    call_args = logic.report_fault.call_args
    assert call_args.args[:3] == (ADMIN, 7, "跑带异响")
    request_id = call_args.args[3]
    uuid.UUID(request_id)
    before_call = output_when_called["out"]
    assert f"本次报修请求编号：{request_id}" in before_call
    assert "如提交后未显示结果，请用该编号在器械菜单中核实。" in before_call
    assert "未修复" in capsys.readouterr().out


def test_cli_report_fault_declined_prints_no_request_id(monkeypatch, capsys):
    logic = Mock(spec=EquipmentLogic)
    answers = iter(("7", "跑带异响", "n"))
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    handler(logic).report_fault()
    assert "请求编号" not in capsys.readouterr().out
    logic.report_fault.assert_not_called()


def test_cli_get_fault_report_by_request(monkeypatch, capsys):
    logic = Mock(spec=EquipmentLogic)
    logic.get_fault_report_by_request.return_value = MAINTENANCE_DONE
    answers = iter((REQUEST_ID,))
    prompts_seen = []
    monkeypatch.setattr(
        "builtins.input", lambda prompt: (prompts_seen.append(prompt), next(answers))[1],
    )
    handler(logic).get_fault_report_by_request()
    assert prompts_seen == ["报修请求编号（q 取消）："]
    logic.get_fault_report_by_request.assert_called_once_with(ADMIN, REQUEST_ID)
    assert "已修复" in capsys.readouterr().out


# ---- 列表与筛选 ----


def test_list_uses_browse_pages_and_shows_empty_hint(monkeypatch, capsys):
    logic = Mock(spec=EquipmentLogic)
    logic.list_equipment.return_value = Page(items=[], total=0, page=1, page_size=20)
    answers = iter(("", "", "0"))  # 关键词留空、状态留空、返回
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    handler(logic).list_equipment()
    assert "暂无记录" in capsys.readouterr().out
    submitted = logic.list_equipment.call_args[0][1]
    assert submitted == EquipmentQuery(keyword="", status=None)


def test_list_carries_filters_across_pages(monkeypatch, capsys):
    logic = Mock(spec=EquipmentLogic)
    logic.list_equipment.return_value = Page(
        items=[EQUIPMENT_VIEW], total=1, page=1, page_size=20,
    )
    answers = iter(("跑步机", "maintenance", "0"))
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    handler(logic).list_equipment()
    submitted = logic.list_equipment.call_args[0][1]
    assert submitted == EquipmentQuery(keyword="跑步机", status="maintenance")
    assert "跑步机" in capsys.readouterr().out


def test_list_invalid_status_reprompts(monkeypatch, capsys):
    logic = Mock(spec=EquipmentLogic)
    logic.list_equipment.return_value = Page(items=[], total=0, page=1, page_size=20)
    answers = iter(("", "broken", "maintenance", "0"))
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    handler(logic).list_equipment()
    output = capsys.readouterr().out
    assert "状态筛选只接受" in output
    assert logic.list_equipment.call_args[0][1].status == "maintenance"


# ---- 维修展示 ----


def test_maintenance_formatting_distinguishes_resolution(capsys):
    from src.ui.cli import formatters

    open_text = formatters.format_maintenance(MAINTENANCE_OPEN, timezone_name="Asia/Shanghai")
    assert "状态：未修复" in open_text
    done_text = formatters.format_maintenance(MAINTENANCE_DONE, timezone_name="Asia/Shanghai")
    assert "状态：已修复" in done_text


def test_list_maintenance_uses_browse_pages(monkeypatch, capsys):
    logic = Mock(spec=EquipmentLogic)
    logic.list_maintenance.return_value = Page(
        items=[MAINTENANCE_OPEN], total=1, page=1, page_size=20,
    )
    answers = iter(("7", "0"))
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    handler(logic).list_maintenance()
    assert logic.list_maintenance.call_args == call(ADMIN, 7, PageRequest(page=1, page_size=20))
    assert "未修复" in capsys.readouterr().out


def test_invoke_action_returns_menu_on_cancel(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt: "q")
    logic = Mock(spec=EquipmentLogic)
    result = invoke_action(handler(logic).get_equipment, operation="equipment.query")
    assert result.action == "continue"
    assert not logic.mock_calls
