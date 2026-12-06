"""创建预约、取消预约、预约查询核实与取消课次的命令行交互。

处理器只采集输入、调用用例入口并打印结果；异常交给 CLI 操作边界处理，
取消输入（q）或拒绝确认不写业务数据。会员课包权益查询未交付时，预约
入口跳过参考列表展示，直接采集编号（显式捕获 NotImplementedError）。
"""

from __future__ import annotations

import uuid
from collections.abc import Callable

from typing import TYPE_CHECKING

from src.models.contracts import (
    Actor,
    BookingInput,
    BookingQuery,
    LessonPackageQuery,
    PageRequest,
    Role,
    SessionQuery,
)
from src.ui.cli import formatters, prompts

if TYPE_CHECKING:
    from src.logic.course_logic import CourseLogic
    from src.logic.entitlement_logic import EntitlementLogic
    from src.logic.reservation_logic import ReservationLogic


class BookingHandler:
    """收集输入、确认操作、调用业务服务并展示结果。

    get_actor 每次取得当前身份；不接收数据库会话，不实现业务规则。
    各操作返回 None 表示交互完成。
    """

    def __init__(
        self,
        logic: ReservationLogic,
        get_actor: Callable[[], Actor],
        course_logic: CourseLogic,
        entitlement_logic: EntitlementLogic,
        *, timezone_name: str,
    ) -> None:
        """接收服务、身份回调及 App 提供的门店时区；预约需要查询会员课包权益。"""
        self._logic = logic
        self._get_actor = get_actor
        self._course_logic = course_logic
        self._entitlement_logic = entitlement_logic
        self._timezone_name = timezone_name

    @property
    def current_role(self) -> Role:
        """返回当前登录角色，供预约菜单按角色筛选入口。"""
        return self._get_actor().role

    def book(self) -> None:
        """选定会员、课次与课包后提交预约，提交前打印请求编号供核实。

        会员身份直接使用本人档案；员工输入会员编号。课次与可用课包各展示
        一页参考列表，权益查询未交付时跳过展示。失败提示由操作边界打印
        服务异常的安全消息。"""
        actor = self._get_actor()
        if actor.role == "member":
            member_id = actor.member_id
        else:
            member_id = prompts.prompt_member_id()
        try:
            sessions = self._course_logic.list_sessions(
                actor, SessionQuery(paging=PageRequest(page=1, page_size=20)),
            )
            print(formatters.format_sessions(sessions, timezone_name=self._timezone_name))
        except NotImplementedError:
            pass
        session_id = prompts.prompt_int("课次编号（q 取消）：", minimum=1)
        try:
            packages = self._entitlement_logic.list_lesson_packages(
                actor,
                LessonPackageQuery(
                    member_id=member_id, status="active",
                    paging=PageRequest(page=1, page_size=20),
                ),
            )
            _print_lesson_packages(packages)
        except NotImplementedError:
            pass
        lesson_package_id = prompts.prompt_int("私教课包编号（q 取消）：", minimum=1)
        request_id = str(uuid.uuid4())
        print(f"本次预约请求编号：{request_id}")
        print("如提交后未显示结果，请用该编号在预约菜单中核实。")
        view = self._logic.book(
            actor,
            BookingInput(
                member_id=member_id, session_id=session_id, lesson_package_id=lesson_package_id,
            ),
            request_id,
        )
        print(formatters.format_booking(view, timezone_name=self._timezone_name))

    def cancel(self) -> None:
        """展示预约确认操作对象后取消，释放课节占用并打印取消结果。"""
        actor = self._get_actor()
        booking_id = prompts.prompt_int("预约编号（q 取消）：", minimum=1)
        current = self._logic.get_booking(actor, booking_id)
        print(formatters.format_booking(current, timezone_name=self._timezone_name))
        if not prompts.prompt_confirm("确认取消该预约？"):
            return
        request_id = str(uuid.uuid4())
        print(f"本次取消请求编号：{request_id}")
        print("如提交后未显示结果，请用该编号在预约菜单中核实。")
        view = self._logic.cancel(actor, booking_id, request_id)
        print(formatters.format_booking(view, timezone_name=self._timezone_name))

    def get_booking(self) -> None:
        """按编号展示预约详情；可见范围由服务按身份限定。"""
        actor = self._get_actor()
        booking_id = prompts.prompt_int("预约编号（q 取消）：", minimum=1)
        view = self._logic.get_booking(actor, booking_id)
        print(formatters.format_booking(view, timezone_name=self._timezone_name))

    def get_booking_by_request(self) -> None:
        """按原请求编号只读核实预约结果；不重新提交任何业务。"""
        actor = self._get_actor()
        request_id = prompts.prompt_text("预约请求编号（q 取消）：")
        view = self._logic.get_booking_by_request(actor, request_id)
        print(formatters.format_booking(view, timezone_name=self._timezone_name))

    def list_bookings(self) -> None:
        """按可选筛选分页浏览预约；会员与教练由服务强制收口到本人范围。

        员工可按会员编号筛选（留空查全部）；课次编号与状态为可选筛选，
        非法状态值由服务校验后由操作边界提示。"""
        from src.ui.cli.menus import browse_pages

        actor = self._get_actor()
        if actor.role in {"member", "coach"}:
            member_id = None
        else:
            member_id = _optional_positive_id("会员编号（留空查全部，q 取消）：")
        session_id = _optional_positive_id("课次编号（留空跳过，q 取消）：")
        status = prompts.prompt_optional_text(
            "状态（reserved/checked_in/completed/cancelled/no_show，留空跳过，q 取消）："
        )
        browse_pages(
            lambda paging: self._logic.list_bookings(
                actor,
                BookingQuery(
                    member_id=member_id, session_id=session_id, status=status, paging=paging,
                ),
            ),
            lambda page: formatters.format_bookings(page, timezone_name=self._timezone_name),
        )

    def cancel_session(self) -> None:
        """展示课次确认操作对象后取消课次，其全部预约同事务取消并释放占用。

        入口仅管理员可见（菜单过滤），权限由服务复核。"""
        actor = self._get_actor()
        session_id = prompts.prompt_int("课次编号（q 取消）：", minimum=1)
        current = self._course_logic.get_session(actor, session_id)
        print(formatters.format_session(current, timezone_name=self._timezone_name))
        if not prompts.prompt_confirm("确认取消该课次？将同时取消其全部预约并释放课包占用。"):
            return
        request_id = str(uuid.uuid4())
        print(f"本次取消课次请求编号：{request_id}")
        print("如提交后未显示结果，请用该编号在预约菜单或课次核实入口查询。")
        view = self._logic.cancel_session(actor, session_id, request_id)
        print(formatters.format_session(view, timezone_name=self._timezone_name))


def _print_lesson_packages(page) -> None:
    """打印一页可用课包的参考列表；权益视图的专用格式化器尚未提供。"""
    print(f"可用私教课包（共 {page.total} 个）：")
    for item in page.items:
        valid_until = "长期" if item.valid_until is None else str(item.valid_until)
        print(
            f"  编号 {item.id}  {item.name}  可用 {item.available_lessons} 节"
            f"（剩余 {item.remaining_lessons}/共 {item.total_lessons}）"
            f"  有效期 {item.valid_from} 至 {valid_until}"
        )


def _optional_positive_id(label: str) -> int | None:
    """读取可选的正整数编号：留空返回 None 表示不过滤，非法输入重输。"""
    while True:
        raw = prompts.prompt_optional_text(label)
        if raw is None:
            return None
        if raw.isascii() and raw.isdecimal():
            value = int(raw)
            if 1 <= value <= 2**63 - 1:
                return value
        print("请输入正整数编号，或留空跳过。")
