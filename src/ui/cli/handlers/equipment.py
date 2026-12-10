"""采集器械表单并展示台账、报修与维修历史结果。

输入由 prompts 采集：文本经 q/Q 取消（抛 InputCancelled），空值由提示重输；
确认在写入前进行，取消或否定不调用业务入口。
"""

from __future__ import annotations

import uuid
from collections.abc import Callable

from src.logic.equipment_logic import EquipmentLogic
from src.models.contracts import Actor, EquipmentInput, EquipmentQuery, EquipmentStatus, EquipmentUpdateInput, Role
from src.ui.cli import formatters, prompts

# 状态筛选的合法取值，与器械表状态列一致；留空表示不筛选。
_STATUS_FILTERS = ("available", "maintenance", "retired")


class EquipmentHandler:
    """收集输入、确认操作、调用器械业务入口并展示结果。

    get_actor 每次取得当前身份；不接收数据库会话，不实现业务规则。
    各操作返回 None 表示交互完成。
    """

    def __init__(
        self,
        logic: EquipmentLogic,
        get_actor: Callable[[], Actor],
        *,
        timezone_name: str,
    ) -> None:
        """接收服务、身份回调及 App 提供的门店时区；需要时另接查询服务或登录回调。"""
        self._logic = logic
        self._get_actor = get_actor
        self._timezone_name = timezone_name

    @property
    def current_role(self) -> Role:
        """取得当前菜单角色，业务权限由服务复核。"""
        return self._get_actor().role

    def create_equipment(self) -> None:
        """收集资产编号、名称与位置，确认后录入台账。"""
        actor = self._get_actor()
        asset_code = prompts.prompt_text("资产编号（q 取消）：")
        name = prompts.prompt_text("名称（q 取消）：")
        location = prompts.prompt_text("位置（q 取消）：")
        if not prompts.prompt_confirm("确认录入这件器械？"):
            return
        view = self._logic.create_equipment(
            actor, EquipmentInput(asset_code=asset_code, name=name, location=location),
        )
        print(formatters.format_equipment(view, timezone_name=self._timezone_name))

    def update_equipment(self) -> None:
        """按编号回显原资料后收集新名称与新位置，确认后完整提交。

        存储的名称与位置可含控制字符，拼进提示语前先转义，
        与展示层的处理一致。
        """
        actor = self._get_actor()
        equipment_id = prompts.prompt_int("器械编号（q 取消）：", minimum=1)
        view = self._logic.get_equipment(actor, equipment_id)
        name = prompts.prompt_text(f"新名称（原 {formatters.escape_text(view.name)}，q 取消）：")
        location = prompts.prompt_text(f"新位置（原 {formatters.escape_text(view.location)}，q 取消）：")
        if not prompts.prompt_confirm("确认修改？"):
            return
        updated = self._logic.update_equipment(
            actor, equipment_id, EquipmentUpdateInput(name=name, location=location),
        )
        print(formatters.format_equipment(updated, timezone_name=self._timezone_name))

    def get_equipment(self) -> None:
        """按编号展示器械详情。"""
        actor = self._get_actor()
        equipment_id = prompts.prompt_int("器械编号（q 取消）：", minimum=1)
        view = self._logic.get_equipment(actor, equipment_id)
        print(formatters.format_equipment(view, timezone_name=self._timezone_name))

    def list_equipment(self) -> None:
        """先收集关键词与状态筛选，再分页展示器械列表。

        筛选条件在翻页闭包里保持不变：改变条件需重新进入本入口。
        """
        from src.ui.cli.menus import browse_pages

        actor = self._get_actor()
        keyword = prompts.prompt_optional_text(
            "关键词筛选（编号、名称或位置，留空表示不筛选）：",
        )
        status = self._prompt_status_filter()
        browse_pages(
            lambda paging: self._logic.list_equipment(
                actor,
                EquipmentQuery(keyword=keyword or "", status=status, paging=paging),
            ),
            lambda page: formatters.format_equipment_list(page, timezone_name=self._timezone_name),
        )

    def _prompt_status_filter(self) -> EquipmentStatus | None:
        """读取状态筛选；留空表示不筛选，非法值提示后重输。"""
        while True:
            raw = prompts.prompt_optional_text(
                "状态筛选（available / maintenance / retired，留空表示不筛选）：",
            )
            if raw is None:
                return None
            if raw in _STATUS_FILTERS:
                return raw
            print("状态筛选只接受 available、maintenance 或 retired，请重试。")

    def report_fault(self) -> None:
        """收集器械编号与故障描述，确认后带请求编号登记报修并展示结果。

        请求编号由界面用标准 UUID 在确认之后、提交之前生成并打印：用户否认
        确认时不留作废的编号；提交结果未知时按该编号在器械菜单的「按请求
        编号核实报修」入口查询。
        """
        actor = self._get_actor()
        equipment_id = prompts.prompt_int("器械编号（q 取消）：", minimum=1)
        description = prompts.prompt_text("故障描述（q 取消）：")
        if not prompts.prompt_confirm("确认提交报修？"):
            return
        request_id = str(uuid.uuid4())
        print(f"本次报修请求编号：{request_id}")
        print("如提交后未显示结果，请用该编号在器械菜单中核实。")
        view = self._logic.report_fault(actor, equipment_id, description, request_id)
        print(formatters.format_maintenance(view, timezone_name=self._timezone_name))

    def get_fault_report_by_request(self) -> None:
        """按请求编号核实报修并展示其当前结果；只读，不重新报修。

        维修在报修后可能已被完成，展示的是当前状态的 View。
        输入由 prompts 采集；成功结果交给 formatters 展示。
        异常交给 CLI 操作边界处理；取消输入不写业务数据。"""
        actor = self._get_actor()
        request_id = prompts.prompt_text("报修请求编号（q 取消）：")
        view = self._logic.get_fault_report_by_request(actor, request_id)
        print(formatters.format_maintenance(view, timezone_name=self._timezone_name))

    def finish_maintenance(self) -> None:
        """按维修记录编号确认后完成维修；重复请求返回当前记录。"""
        actor = self._get_actor()
        maintenance_id = prompts.prompt_int("维修记录编号（q 取消）：", minimum=1)
        if not prompts.prompt_confirm("确认完成这条维修？"):
            return
        view = self._logic.finish_maintenance(actor, maintenance_id)
        print(formatters.format_maintenance(view, timezone_name=self._timezone_name))

    def list_maintenance(self) -> None:
        """按器械编号分页展示维修历史。"""
        from src.ui.cli.menus import browse_pages

        actor = self._get_actor()
        equipment_id = prompts.prompt_int("器械编号（q 取消）：", minimum=1)
        browse_pages(
            lambda paging: self._logic.list_maintenance(actor, equipment_id, paging),
            lambda page: formatters.format_maintenance_records(
                page, timezone_name=self._timezone_name,
            ),
        )

    def retire_equipment(self) -> None:
        """按编号回显器械后确认报废；报废后不能再报修或完成维修。"""
        actor = self._get_actor()
        equipment_id = prompts.prompt_int("器械编号（q 取消）：", minimum=1)
        view = self._logic.get_equipment(actor, equipment_id)
        print(formatters.format_equipment(view, timezone_name=self._timezone_name))
        if not prompts.prompt_confirm("确认报废这件器械？报废后不能再报修或完成维修。"):
            return
        retired = self._logic.retire_equipment(actor, equipment_id)
        print(formatters.format_equipment(retired, timezone_name=self._timezone_name))
