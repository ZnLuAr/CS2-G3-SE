"""签到、到场更正与课后结算（消课、缺席）的命令行交互。"""

from __future__ import annotations

from collections.abc import Callable

from src.models.contracts import Actor, Role
from src.logic.attendance_logic import AttendanceLogic
from src.ui.cli import formatters, prompts


class AttendanceHandler:
    """收集输入、确认操作、调用业务服务并展示结果。

    get_actor 每次取得当前身份；不接收数据库会话，不实现业务规则。
    各操作返回 None 表示交互完成。
    """

    def __init__(
        self,
        logic: AttendanceLogic,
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
        """返回当前登录角色，供签到菜单筛选入口。"""
        return self._get_actor().role

    def check_in(self) -> None:
        """确认预约编号后签到，并展示更新后的预约。"""
        booking_id = prompts.prompt_int("预约编号（q 取消）：", minimum=1)
        if prompts.prompt_confirm(f"确认对预约 {booking_id} 签到？"):
            result = self._logic.check_in(self._get_actor(), booking_id)
            print(formatters.format_booking(result, timezone_name=self._timezone_name))

    def correct_attendance(self) -> None:
        """选择到场或未到场，确认后更正并展示更新后的预约。"""
        booking_id = prompts.prompt_int("预约编号（q 取消）：", minimum=1)
        choice = prompts.prompt_int("1 到场 / 2 未到场（q 取消）：", minimum=1, maximum=2)
        label = "到场" if choice == 1 else "未到场"
        if prompts.prompt_confirm(f"确认将预约 {booking_id} 更正为{label}？"):
            result = self._logic.correct_attendance(self._get_actor(), booking_id, present=choice == 1)
            print(formatters.format_booking(result, timezone_name=self._timezone_name))

    def complete(self) -> None:
        """输入预约编号，提示将扣除 1 节且结算后不可更正，确认后消课并展示消课记录。

        异常交给 CLI 操作边界处理；输入 q 或拒绝确认不写业务数据。"""
        booking_id = prompts.prompt_int("预约编号（q 取消）：", minimum=1)
        if prompts.prompt_confirm(f"确认对预约 {booking_id} 消课？将从课包扣除 1 节，结算后不可更正"):
            result = self._logic.complete(self._get_actor(), booking_id)
            print(formatters.format_consumption(result, timezone_name=self._timezone_name))

    def mark_no_show(self) -> None:
        """输入预约编号，提示只释放占用、不扣课节且标记后不可补签，确认后处理并展示预约。

        异常交给 CLI 操作边界处理；输入 q 或拒绝确认不写业务数据。"""
        booking_id = prompts.prompt_int("预约编号（q 取消）：", minimum=1)
        if prompts.prompt_confirm(f"确认将预约 {booking_id} 标记为缺席？释放 1 节占用，不扣除课节，标记后不可补签"):
            result = self._logic.mark_no_show(self._get_actor(), booking_id)
            print(formatters.format_booking(result, timezone_name=self._timezone_name))
