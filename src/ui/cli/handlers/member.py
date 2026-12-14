"""采集会员表单、确认归档操作并展示授权查询结果。"""

from __future__ import annotations

import uuid
from collections.abc import Callable

from src.logic.member_logic import MemberLogic
from src.models.contracts import Actor, MemberInput, MemberQuery, MemberStatus, Role
from src.ui.cli import formatters, prompts


class MemberHandler:
    """收集输入、确认操作、调用业务服务并展示结果。

    get_actor 每次取得当前身份；不接收数据库会话，不实现业务规则。
    各操作返回 None 表示交互完成；异常交给 CLI 操作边界处理，取消输入不写业务数据。
    """

    def __init__(
        self,
        logic: MemberLogic,
        get_actor: Callable[[], Actor],
        *,
        timezone_name: str,
    ) -> None:
        """接收用例入口、身份回调及 App 提供的门店时区。"""
        self._logic = logic
        self._get_actor = get_actor
        self._timezone_name = timezone_name

    @property
    def current_role(self) -> Role:
        """取得当前菜单角色，业务权限由服务复核。"""
        return self._get_actor().role

    def create(self) -> None:
        """收集姓名与可空联系方式，确认后登记会员（建档幂等）。

        请求编号由界面用标准 UUID 生成并在提交前打印；结果未知时
        按「按请求编号核实」入口凭编号查询。"""
        actor = self._get_actor()
        name = prompts.prompt_text("会员姓名（q 取消）：")
        phone = prompts.prompt_optional_text("联系方式（可留空，q 取消）：")
        request_id = str(uuid.uuid4())
        print(f"本次请求编号：{request_id}")
        if not prompts.prompt_confirm("确认登记该会员？"):
            return
        view = self._logic.create_member(actor, MemberInput(name=name, phone=phone), request_id)
        print(formatters.format_member(view, timezone_name=self._timezone_name))

    def show(self) -> None:
        """按编号展示会员详情；卡、课包等查询入口随对应功能开放。"""
        actor = self._get_actor()
        member_id = prompts.prompt_member_id()
        view = self._logic.get_member(actor, member_id)
        print(formatters.format_member(view, timezone_name=self._timezone_name))
        print("健身房卡、私教课包、预约和订单查询入口将随对应功能开放。")

    def list(self) -> None:
        """按会员编号、姓名关键词与状态筛选，分页浏览授权范围内的会员。"""
        from src.ui.cli.menus import browse_pages

        actor = self._get_actor()
        if actor.role == "member":
            # 服务把会员强制收口到本人档案，不询问编号。
            print("会员身份仅查询本人档案。")
            member_id = None
        else:
            member_id = _optional_member_id("会员编号（留空表示全部，q 取消）：")
        keyword = prompts.prompt_optional_text("姓名关键词（可留空，q 取消）：") or ""
        status = _status_choice("状态（0 全部 / 1 有效 / 2 已归档，q 取消）：")
        browse_pages(
            lambda paging: self._logic.list_members(
                actor,
                MemberQuery(member_id=member_id, keyword=keyword, status=status, paging=paging),
            ),
            lambda page: formatters.format_members(page, timezone_name=self._timezone_name),
        )

    def edit(self) -> None:
        """先展示当前资料，完整重输姓名与联系方式后提交修改。"""
        actor = self._get_actor()
        member_id = prompts.prompt_member_id()
        current = self._logic.get_member(actor, member_id)
        print(formatters.format_member(current, timezone_name=self._timezone_name))
        name = prompts.prompt_text("新姓名（q 取消）：")
        phone = prompts.prompt_optional_text("新联系方式（可留空表示清除，q 取消）：")
        if not prompts.prompt_confirm("确认保存修改？"):
            return
        view = self._logic.update_member(actor, member_id, MemberInput(name=name, phone=phone))
        print(formatters.format_member(view, timezone_name=self._timezone_name))

    def set_active(self) -> None:
        """选择归档或恢复会员并确认；仅管理员可见，权限由服务复核。"""
        actor = self._get_actor()
        member_id = prompts.prompt_member_id()
        choice = prompts.prompt_int("操作（1 归档 / 2 恢复，q 取消）：", minimum=1, maximum=2)
        status: MemberStatus = "archived" if choice == 1 else "active"
        if status == "archived":
            confirmed = prompts.prompt_confirm(
                "归档后该会员不能再办理新销售与新预约，历史记录保留；确认归档？"
            )
        else:
            confirmed = prompts.prompt_confirm("确认恢复该会员？")
        if not confirmed:
            return
        view = self._logic.set_member_status(actor, member_id, status)
        print(formatters.format_member(view, timezone_name=self._timezone_name))

    def get_by_request(self) -> None:
        """按建档请求编号核实结果；建档结果未知时凭打印的编号查询。"""
        actor = self._get_actor()
        request_id = prompts.prompt_text("请求编号（q 取消）：")
        view = self._logic.get_member_by_request(actor, request_id)
        print(formatters.format_member(view, timezone_name=self._timezone_name))


def _optional_member_id(label: str) -> int | None:
    """读取可选的会员编号：留空返回 None 表示全部，非法输入重输。"""
    while True:
        raw = prompts.prompt_optional_text(label)
        if raw is None:
            return None
        if raw.isascii() and raw.isdecimal():
            try:
                value = int(raw)
            except ValueError:
                pass
            else:
                if 1 <= value <= 2**63 - 1:
                    return value
        print("请输入正整数编号，或留空表示全部。")


def _status_choice(label: str) -> MemberStatus | None:
    """0 返回 None 表示不筛选，1 返回有效，2 返回已归档。"""
    choice = prompts.prompt_int(label, minimum=0, maximum=2)
    if choice == 1:
        return "active"
    if choice == 2:
        return "archived"
    return None
