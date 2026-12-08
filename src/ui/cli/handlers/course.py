"""课程目录（教练、课程模板、场地）、课次只读查询与排课收尾的 CLI 交互。

教练建档与排课带请求编号并在提交前打印，核实入口按编号查询已提交的结果；
结束课次由排课单元交付；取消课次属于后续单元，仍为占位；
取消输入（q/Q）不调用业务用例，异常交给 CLI 操作边界统一处理。
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from src.errors import InvalidInputError
from src.logic.course_logic import CourseLogic
from src.models.contracts import (
    Actor, CoachInput, CourseInput, CourseKind, DateWindow, NamedQuery, PageRequest, RoomInput,
    SessionInput, SessionQuery,
)
from src.ui.cli import formatters, prompts

# 课程类型的固定取值：当前只支持私教，处理器写死，用户不选。
_COURSE_KIND: CourseKind = "private"


class CourseHandler:
    """收集输入、确认操作、调用业务服务并展示结果。

    get_actor 每次取得当前身份；不接收数据库会话，不实现业务规则。
    各操作返回 None 表示交互完成；菜单按角色只登记已交付操作。
    """

    def __init__(
        self,
        logic: CourseLogic,
        get_actor: Callable[[], Actor],
        *,
        timezone_name: str,
    ) -> None:
        """接收服务、身份回调及 App 提供的门店时区；需要时另接查询服务或登录回调。"""
        self._logic = logic
        self._get_actor = get_actor
        self._timezone_name = timezone_name

    @property
    def current_role(self) -> str:
        """取得菜单展示使用的当前角色，实际权限由服务复核。"""
        return self._get_actor().role

    def _local_day_start(self, local_date: date) -> datetime:
        """把门店日期换算成当日 00:00 的 UTC 时刻；不计算下一天。"""
        zone = ZoneInfo(self._timezone_name)
        local_start = datetime(local_date.year, local_date.month, local_date.day, tzinfo=zone)
        return local_start.astimezone(timezone.utc)

    def _local_date_window(self, local_date: date) -> DateWindow:
        """把门店日期换算成当日 [00:00, 次日 00:00) 的 UTC 窗口。"""
        try:
            next_day = local_date + timedelta(days=1)
        except OverflowError as exc:
            # 9999-12-31 没有次日：按输入错误交操作边界提示重输，
            # 不让 OverflowError 被当成未知异常退出 CLI。
            raise InvalidInputError("日期超出可查询范围") from exc
        return DateWindow(
            start=self._local_day_start(local_date),
            end=self._local_day_start(next_day),
        )

    # ===== 教练 =====
    def create_coach(self) -> None:
        """采集姓名与电话，确认后带请求编号创建教练档案并展示结果。

        请求编号由界面用标准 UUID 在确认之后、提交之前生成并打印，与销售、
        预约取消和门禁入场的顺序一致：用户否认确认时不留作废的编号；提交
        结果未知时按该编号在课程菜单的「按请求编号核实教练」入口查询。
        输入由 prompts 采集；成功结果交给 formatters 展示。
        异常交给 CLI 操作边界处理；取消输入与拒绝确认不写业务数据。"""
        actor = self._get_actor()
        name = prompts.prompt_text("教练姓名（q 取消）：")
        phone = prompts.prompt_optional_text("教练电话（可留空，q 取消）：")
        if not prompts.prompt_confirm("确认创建教练档案？"):
            return
        request_id = str(uuid.uuid4())
        print(f"本次教练建档请求编号：{request_id}")
        print("如提交后未显示结果，请用该编号在课程菜单中核实。")
        view = self._logic.create_coach(actor, CoachInput(name=name, phone=phone), request_id)
        print(formatters.format_coach(view, timezone_name=self._timezone_name))

    def get_coach_by_request(self) -> None:
        """按请求编号核实教练建档并展示其当前结果；只读，不重新建档。

        教练在建档后可能已被修改或停用，展示的是当前状态的 View。
        输入由 prompts 采集；成功结果交给 formatters 展示。
        异常交给 CLI 操作边界处理；取消输入不写业务数据。"""
        actor = self._get_actor()
        request_id = prompts.prompt_text("教练建档请求编号（q 取消）：")
        view = self._logic.get_coach_by_request(actor, request_id)
        print(formatters.format_coach(view, timezone_name=self._timezone_name))

    def update_coach(self) -> None:
        """按编号整行提交教练资料并展示修改后的结果。

        输入由 prompts 采集；成功结果交给 formatters 展示。
        异常交给 CLI 操作边界处理；取消输入不写业务数据。"""
        actor = self._get_actor()
        coach_id = prompts.prompt_int("教练编号（q 取消）：", minimum=1)
        name = prompts.prompt_text("教练姓名（q 取消）：")
        phone = prompts.prompt_optional_text("教练电话（可留空，q 取消）：")
        if not prompts.prompt_confirm("确认修改教练资料？"):
            return
        view = self._logic.update_coach(actor, coach_id, CoachInput(name=name, phone=phone))
        print(formatters.format_coach(view, timezone_name=self._timezone_name))

    def get_coach(self) -> None:
        """按编号查看教练详情；可见范围由服务按角色限制。

        输入由 prompts 采集；成功结果交给 formatters 展示。
        异常交给 CLI 操作边界处理；取消输入不写业务数据。"""
        actor = self._get_actor()
        coach_id = prompts.prompt_int("教练编号（q 取消）：", minimum=1)
        view = self._logic.get_coach(actor, coach_id)
        print(formatters.format_coach(view, timezone_name=self._timezone_name))

    def list_coaches(self) -> None:
        """按名称关键词分页浏览教练；管理员可选启用状态筛选。

        非管理员由服务强制只看启用的教练，界面上不问筛选。
        异常交给 CLI 操作边界处理；取消输入不写业务数据。"""
        from src.ui.cli.menus import browse_pages

        actor = self._get_actor()
        keyword = prompts.prompt_optional_text("名称关键词（可留空，q 取消）：") or ""
        is_active: bool | None = None
        if actor.role == "admin" and prompts.prompt_confirm("筛选启用状态？"):
            is_active = prompts.prompt_confirm("只看启用的？")
        query = NamedQuery(keyword=keyword, is_active=is_active)
        browse_pages(
            lambda paging: self._logic.list_coaches(actor, replace_query(query, paging=paging)),
            lambda page: formatters.format_coaches(page, timezone_name=self._timezone_name),
        )

    def set_coach_active(self, is_active: bool) -> None:
        """按编号停用或恢复教练，展示操作后的当前状态。

        停用被拒（仍有未结束课次）由服务抛 InvalidState，交操作边界提示。
        异常交给 CLI 操作边界处理；取消输入不写业务数据。"""
        actor = self._get_actor()
        coach_id = prompts.prompt_int("教练编号（q 取消）：", minimum=1)
        action_label = "恢复" if is_active else "停用"
        if not prompts.prompt_confirm(f"确认{action_label}该教练？"):
            return
        view = self._logic.set_coach_active(actor, coach_id, is_active)
        print(formatters.format_coach(view, timezone_name=self._timezone_name))

    # ===== 课程模板 =====
    def create_course(self) -> None:
        """采集名称、说明与默认时长，确认后创建课程模板并展示结果。

        课程类型当前只支持私教，由处理器写死，用户不选。
        异常交给 CLI 操作边界处理；取消输入不写业务数据。"""
        actor = self._get_actor()
        name = prompts.prompt_text("课程名称（q 取消）：")
        description = prompts.prompt_optional_text("课程说明（可留空，q 取消）：")
        duration = prompts.prompt_int("默认时长（分钟，q 取消）：", minimum=1, maximum=150)
        if not prompts.prompt_confirm("确认创建课程模板？"):
            return
        view = self._logic.create_course(
            actor, CourseInput(name=name, description=description, kind=_COURSE_KIND, duration_minutes=duration)
        )
        print(formatters.format_course(view, timezone_name=self._timezone_name))

    def update_course(self) -> None:
        """按编号整行提交课程模板资料并展示修改后的结果。

        输入由 prompts 采集；成功结果交给 formatters 展示。
        异常交给 CLI 操作边界处理；取消输入不写业务数据。"""
        actor = self._get_actor()
        course_id = prompts.prompt_int("课程模板编号（q 取消）：", minimum=1)
        name = prompts.prompt_text("课程名称（q 取消）：")
        description = prompts.prompt_optional_text("课程说明（可留空，q 取消）：")
        duration = prompts.prompt_int("默认时长（分钟，q 取消）：", minimum=1, maximum=150)
        if not prompts.prompt_confirm("确认修改课程模板？"):
            return
        view = self._logic.update_course(
            actor, course_id,
            CourseInput(name=name, description=description, kind=_COURSE_KIND, duration_minutes=duration),
        )
        print(formatters.format_course(view, timezone_name=self._timezone_name))

    def get_course(self) -> None:
        """按编号查看课程模板详情；可见范围由服务按角色限制。

        输入由 prompts 采集；成功结果交给 formatters 展示。
        异常交给 CLI 操作边界处理；取消输入不写业务数据。"""
        actor = self._get_actor()
        course_id = prompts.prompt_int("课程模板编号（q 取消）：", minimum=1)
        view = self._logic.get_course(actor, course_id)
        print(formatters.format_course(view, timezone_name=self._timezone_name))

    def list_courses(self) -> None:
        """按名称关键词分页浏览课程模板；管理员可选启用状态筛选。

        非管理员由服务强制只看启用的模板，界面上不问筛选。
        异常交给 CLI 操作边界处理；取消输入不写业务数据。"""
        from src.ui.cli.menus import browse_pages

        actor = self._get_actor()
        keyword = prompts.prompt_optional_text("名称关键词（可留空，q 取消）：") or ""
        is_active: bool | None = None
        if actor.role == "admin" and prompts.prompt_confirm("筛选启用状态？"):
            is_active = prompts.prompt_confirm("只看启用的？")
        query = NamedQuery(keyword=keyword, is_active=is_active)
        browse_pages(
            lambda paging: self._logic.list_courses(actor, replace_query(query, paging=paging)),
            lambda page: formatters.format_courses(page, timezone_name=self._timezone_name),
        )

    def set_course_active(self, is_active: bool) -> None:
        """按编号归档或恢复课程模板，展示操作后的当前状态。

        输入由 prompts 采集；成功结果交给 formatters 展示。
        异常交给 CLI 操作边界处理；取消输入不写业务数据。"""
        actor = self._get_actor()
        course_id = prompts.prompt_int("课程模板编号（q 取消）：", minimum=1)
        action_label = "恢复" if is_active else "归档"
        if not prompts.prompt_confirm(f"确认{action_label}该课程模板？"):
            return
        view = self._logic.set_course_active(actor, course_id, is_active)
        print(formatters.format_course(view, timezone_name=self._timezone_name))

    # ===== 课次 =====
    def get_session(self) -> None:
        """按编号查看课次详情；可见性由服务按角色限制。

        输入由 prompts 采集；成功结果交给 formatters 展示。
        异常交给 CLI 操作边界处理；取消输入不写业务数据。"""
        actor = self._get_actor()
        session_id = prompts.prompt_int("课次编号（q 取消）：", minimum=1)
        view = self._logic.get_session(actor, session_id)
        print(formatters.format_session(view, timezone_name=self._timezone_name))

    def list_sessions(self) -> None:
        """按可选日期范围、教练与场地分页浏览课表。

        教练与会员的范围由服务强制（本人课次、未开始的 scheduled 课次），
        界面上不对这两类角色问筛选。
        异常交给 CLI 操作边界处理；取消输入不写业务数据。"""
        from src.ui.cli.menus import browse_pages

        actor = self._get_actor()
        window: DateWindow | None = None
        if prompts.prompt_confirm("限定日期范围？"):
            start_day = prompts.prompt_date("开始日期（含，YYYY-MM-DD，q 取消）：")
            end_day = prompts.prompt_date("结束日期（不含，YYYY-MM-DD，q 取消）：")
            # 范围两端都只用当天 00:00（终点不含）：不计算次日，9999-12-31 也能作终点。
            window = DateWindow(
                start=self._local_day_start(start_day),
                end=self._local_day_start(end_day),
            )
        coach_id: int | None = None
        room_id: int | None = None
        if actor.role in {"receptionist", "admin"}:
            if prompts.prompt_confirm("按教练筛选？"):
                coach_id = prompts.prompt_int("教练编号（q 取消）：", minimum=1)
            if prompts.prompt_confirm("按场地筛选？"):
                room_id = prompts.prompt_int("场地编号（q 取消）：", minimum=1)
        query = SessionQuery(coach_id=coach_id, room_id=room_id, window=window)
        browse_pages(
            lambda paging: self._logic.list_sessions(actor, replace_session_query(query, paging=paging)),
            lambda page: formatters.format_sessions(page, timezone_name=self._timezone_name),
        )

    # ===== 场地 =====
    def create_room(self) -> None:
        """采集名称与位置，确认后新增场地并展示结果。

        输入由 prompts 采集；成功结果交给 formatters 展示。
        异常交给 CLI 操作边界处理；取消输入不写业务数据。"""
        actor = self._get_actor()
        name = prompts.prompt_text("场地名称（q 取消）：")
        location = prompts.prompt_optional_text("场地位置（可留空，q 取消）：")
        if not prompts.prompt_confirm("确认新增场地？"):
            return
        view = self._logic.create_room(actor, RoomInput(name=name, location=location))
        print(formatters.format_room(view, timezone_name=self._timezone_name))

    def update_room(self) -> None:
        """按编号整行提交场地资料并展示修改后的结果。

        输入由 prompts 采集；成功结果交给 formatters 展示。
        异常交给 CLI 操作边界处理；取消输入不写业务数据。"""
        actor = self._get_actor()
        room_id = prompts.prompt_int("场地编号（q 取消）：", minimum=1)
        name = prompts.prompt_text("场地名称（q 取消）：")
        location = prompts.prompt_optional_text("场地位置（可留空，q 取消）：")
        if not prompts.prompt_confirm("确认修改场地资料？"):
            return
        view = self._logic.update_room(actor, room_id, RoomInput(name=name, location=location))
        print(formatters.format_room(view, timezone_name=self._timezone_name))

    def get_room(self) -> None:
        """展示场地基础详情，并可按门店日期分页展示已排课时段。

        日期转换为本地当日的 UTC DateWindow，再以 room_id 调用 list_sessions；日期为空只查详情。
        输入由 prompts 采集；成功结果交给 formatters 展示。
        异常交给 CLI 操作边界处理；取消输入不写业务数据。"""
        from src.ui.cli.menus import browse_pages

        actor = self._get_actor()
        room_id = prompts.prompt_int("场地编号（q 取消）：", minimum=1)
        view = self._logic.get_room(actor, room_id)
        print(formatters.format_room(view, timezone_name=self._timezone_name))
        if not prompts.prompt_confirm("查看该场地的课次？"):
            return
        local_date = prompts.prompt_date("日期（YYYY-MM-DD，q 取消）：")
        window = self._local_date_window(local_date)
        query = SessionQuery(room_id=room_id, window=window)
        browse_pages(
            lambda paging: self._logic.list_sessions(actor, replace_session_query(query, paging=paging)),
            lambda page: formatters.format_sessions(page, timezone_name=self._timezone_name),
        )

    def list_rooms(self) -> None:
        """按名称关键词分页浏览场地；管理员可选启用状态筛选。

        非管理员由服务强制只看启用的场地，界面上不问筛选。
        异常交给 CLI 操作边界处理；取消输入不写业务数据。"""
        from src.ui.cli.menus import browse_pages

        actor = self._get_actor()
        keyword = prompts.prompt_optional_text("名称关键词（可留空，q 取消）：") or ""
        is_active: bool | None = None
        if actor.role == "admin" and prompts.prompt_confirm("筛选启用状态？"):
            is_active = prompts.prompt_confirm("只看启用的？")
        query = NamedQuery(keyword=keyword, is_active=is_active)
        browse_pages(
            lambda paging: self._logic.list_rooms(actor, replace_query(query, paging=paging)),
            lambda page: formatters.format_rooms(page, timezone_name=self._timezone_name),
        )

    def set_room_active(self, is_active: bool) -> None:
        """按编号停用或恢复场地，展示操作后的当前状态。

        停用被拒（仍有未结束课次）由服务抛 InvalidState，交操作边界提示。
        异常交给 CLI 操作边界处理；取消输入不写业务数据。"""
        actor = self._get_actor()
        room_id = prompts.prompt_int("场地编号（q 取消）：", minimum=1)
        action_label = "恢复" if is_active else "停用"
        if not prompts.prompt_confirm(f"确认{action_label}该场地？"):
            return
        view = self._logic.set_room_active(actor, room_id, is_active)
        print(formatters.format_room(view, timezone_name=self._timezone_name))

    # ===== 排课与收尾 =====
    def _print_enabled_directory(self, actor: Actor) -> None:
        """打印启用模板、教练与场地的第一页 20 条，供排课时挑选编号。

        固定 is_active=True：已停用或已归档的条目不能据此新排课；
        要看更多条目或全部清单时走课程目录的列表菜单翻页。
        """
        paging = PageRequest(page=1, page_size=20)
        print("可选课程模板：")
        print(formatters.format_courses(
            self._logic.list_courses(actor, NamedQuery(is_active=True, paging=paging)),
            timezone_name=self._timezone_name,
        ))
        print("可选教练：")
        print(formatters.format_coaches(
            self._logic.list_coaches(actor, NamedQuery(is_active=True, paging=paging)),
            timezone_name=self._timezone_name,
        ))
        print("可选场地：")
        print(formatters.format_rooms(
            self._logic.list_rooms(actor, NamedQuery(is_active=True, paging=paging)),
            timezone_name=self._timezone_name,
        ))

    def create_session(self) -> None:
        """管理员排课：列启用清单、采集编号与时刻后带请求编号提交并展示结果。

        请求编号在提交前打印并附核实提示：提交结果未知时按编号核实，
        重复提交同一内容会返回原课次的当前结果。
        输入由 prompts 采集；成功结果交给 formatters 展示。
        异常交给 CLI 操作边界处理；取消输入不写业务数据。"""
        actor = self._get_actor()
        self._print_enabled_directory(actor)
        course_id = prompts.prompt_int("课程模板编号（q 取消）：", minimum=1)
        coach_id = prompts.prompt_int("教练编号（q 取消）：", minimum=1)
        room_id = prompts.prompt_int("场地编号（q 取消）：", minimum=1)
        starts_at = prompts.prompt_datetime("开始时刻（YYYY-MM-DD HH:MM，q 取消）：",
                                            timezone_name=self._timezone_name)
        ends_at = prompts.prompt_datetime("结束时刻（YYYY-MM-DD HH:MM，q 取消）：",
                                          timezone_name=self._timezone_name)
        request_id = str(uuid.uuid4())
        print(f"本次排课请求编号：{request_id}")
        print("如提交后未显示结果，请用该编号在课程菜单中核实。")
        view = self._logic.create_session(
            actor,
            SessionInput(course_id=course_id, coach_id=coach_id, room_id=room_id,
                         starts_at=starts_at, ends_at=ends_at),
            request_id,
        )
        print(formatters.format_session(view, timezone_name=self._timezone_name))

    def get_session_by_request(self) -> None:
        """按请求编号核实课次并展示其当前结果；只读，不重新排课。

        课次在排课后可能已被结束或取消，展示的是当前状态的 View。
        输入由 prompts 采集；成功结果交给 formatters 展示。
        异常交给 CLI 操作边界处理；取消输入不写业务数据。"""
        actor = self._get_actor()
        request_id = prompts.prompt_text("排课请求编号（q 取消）：")
        view = self._logic.get_session_by_request(actor, request_id)
        print(formatters.format_session(view, timezone_name=self._timezone_name))

    def complete_session(self) -> None:
        """结束课次：先展示课次当前状态，确认后提交并展示结束后的结果。

        结束后余位不再计算，展示的可用名额为 0。
        输入由 prompts 采集；成功结果交给 formatters 展示。
        异常交给 CLI 操作边界处理；取消输入不写业务数据。"""
        actor = self._get_actor()
        session_id = prompts.prompt_int("课次编号（q 取消）：", minimum=1)
        current = self._logic.get_session(actor, session_id)
        print(formatters.format_session(current, timezone_name=self._timezone_name))
        if not prompts.prompt_confirm("确认结束该课次？"):
            return
        result = self._logic.complete_session(actor, session_id)
        print(formatters.format_session(result, timezone_name=self._timezone_name))

    def cancel_session(self) -> None:
        """组织 CourseService.cancel_session 的交互步骤。

        输入由 prompts 采集；成功结果交给 formatters 展示。
        异常交给 CLI 操作边界处理；取消输入不写业务数据。"""
        raise NotImplementedError("CourseHandler.cancel_session 尚未实现")


def replace_query(query: NamedQuery, *, paging) -> NamedQuery:
    """保持关键词与启用筛选不变，替换分页参数（翻页时沿用同一筛选）。"""
    return replace(query, paging=paging)


def replace_session_query(query: SessionQuery, *, paging) -> SessionQuery:
    """保持课次筛选不变，替换分页参数（翻页时沿用同一筛选）。"""
    return replace(query, paging=paging)
