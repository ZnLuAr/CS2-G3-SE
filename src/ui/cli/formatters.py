"""按固定 View 字段展示中文文本；权限由调用服务检查。"""


from __future__ import annotations
from src.models.contracts import AccountView, Actor, BookingView, CoachStatsView, CoachView, ConsumptionView, CourseTagRemovalView, CourseTagView, CourseView, DurationGymCardProductView, EntryView, EquipmentView, GiftGrantView, GymCardOriginView, GymCardProductView, GymCardSaleResultView, GymCardView, GymMembershipView, LessonPackageGiftRuleView, LessonPackageProductView, LessonPackageSaleResultView, LessonPackageView, LogEntry, MaintenanceView, MeasurementComparison, MeasurementView, MemberView, MembershipStats, NotificationReadResultView, NotificationView, Page, PaymentView, PurchasedGymCardOriginView, RecommendedCourseView, RevenueView, ReviewView, RoomView, SaleOrderDetailView, SaleOrderView, SessionStatsView, SessionView, VisitGymCardProductView, WaitlistSummaryView, WaitlistView



from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from typing import TypeVar
from zoneinfo import ZoneInfo

T = TypeVar("T")
_WORDS = {
    "member": "会员", "coach": "教练", "receptionist": "前台", "admin": "管理员",
    "monthly": "月产品", "quarterly": "季产品", "yearly": "年产品", "count": "入场次卡",
    "active": "有效", "archived": "已归档", "void": "已作废", "private": "私教", "scheduled": "已排课",
    "completed": "已完成", "cancelled": "已取消", "reserved": "已预约", "checked_in": "已签到",
    "no_show": "缺席", "available": "可用", "maintenance": "维修中", "retired": "已报废",
    "cash": "现金", "card": "刷卡", "transfer": "转账", "gym_card": "健身房卡",
    "lesson_package": "私教课包", "duration_gym_card": "期限卡", "visit_gym_card": "入场次卡",
    "immediate": "立即生效", "append": "顺序接续",
    "booking": "私教预约",
}


def escape_text(value: str) -> str:
    """使终端控制字符可见，避免存储文本改变终端内容。

    供展示层与交互提示共用：任何把存储文本拼进输出或提示语的位置，
    都先经本函数转义，控制字符显示为可见的字面转义。
    """
    return "".join(c if c.isprintable() else repr(c)[1:-1] for c in value)


def _value(value: object, zone: str) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("展示时刻必须带时区")
        return value.astimezone(ZoneInfo(zone)).strftime("%Y-%m-%d %H:%M:%S %z")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return format(value, ".2f")
    return escape_text(str(value))


def _phone(value: str | None) -> str | None:
    if value is None:
        return None
    return value[:3] + "****" + value[-4:] if len(value) == 11 else "****"


def _lines(values: list[tuple[str, object]], zone: str) -> str:
    return "\n".join(f"{label}：{_value(value, zone)}" for label, value in values)


def _page(page: Page[T], formatter: Callable[..., str], zone: str) -> str:
    pages = max(1, (page.total + page.page_size - 1) // page.page_size)
    header = f"第 {page.page}/{pages} 页，共 {page.total} 条"
    content = "\n\n".join(formatter(item, timezone_name=zone) for item in page.items)
    return header + "\n" + (content or "暂无记录。")



def format_account(view: AccountView, *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    details = _lines([
        ("编号", view.id),
        ("用户名", view.username),
        ("角色", _WORDS[view.role]),
        ("启用", view.is_active),
        ("会员编号", view.member_id),
        ("教练编号", view.coach_id),
    ], timezone_name)
    return details


def format_member(member: MemberView, *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    details = _lines([
        ("编号", member.id),
        ("名称", member.name),
        ("电话", _phone(member.phone)),
        ("状态", _WORDS[member.status]),
        ("归档时刻", member.archived_at),
        ("创建时刻", member.created_at),
        ("更新时间", member.updated_at),
    ], timezone_name)
    return details


def format_entry(view: EntryView, *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    source = view.authorization
    source_id = getattr(source, "gym_card_id", None)
    if source_id is None:
        source_id = getattr(source, "booking_id", None)
    values = [
        ("编号", view.id),
        ("会员编号", view.member_id),
        ("入场日期", view.business_date),
        ("首次入场时刻", view.entered_at),
        ("入场来源", _WORDS[source.kind]),
        ("来源编号", source_id),
        ("操作人编号", view.operator_id),
    ]
    if source.kind == "visit_gym_card":
        values.insert(-1, ("剩余入场次数", source.remaining_entries))
    return _lines(values, timezone_name)


def format_coach(view: CoachView, *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    details = _lines([
        ("编号", view.id),
        ("名称", view.name),
        ("电话", _phone(view.phone)),
        ("启用", view.is_active),
        ("创建时刻", view.created_at),
        ("更新时间", view.updated_at),
    ], timezone_name)
    return details


def format_course(view: CourseView, *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    details = _lines([
        ("编号", view.id),
        ("名称", view.name),
        ("说明", view.description),
        ("类型", _WORDS[view.kind]),
        ("时长（分钟）", view.duration_minutes),
        ("启用", view.is_active),
        ("创建时刻", view.created_at),
        ("更新时间", view.updated_at),
    ], timezone_name)
    return details


def format_room(view: RoomView, *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    details = _lines([
        ("编号", view.id),
        ("名称", view.name),
        ("位置", view.location),
        ("启用", view.is_active),
        ("创建时刻", view.created_at),
        ("更新时间", view.updated_at),
    ], timezone_name)
    return details


def format_session(view: SessionView, *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    details = _lines([
        ("编号", view.id),
        ("课程编号", view.course.id),
        ("课程", view.course_name),
        ("类型", _WORDS[view.kind]),
        ("时长（分钟）", view.duration_minutes),
        ("教练编号", view.coach.id),
        ("教练", view.coach.name),
        ("场地编号", view.room.id),
        ("场地", view.room.name),
        ("开始时刻", view.starts_at),
        ("结束时刻", view.ends_at),
        ("容量", view.capacity),
        ("已占名额", view.occupied_count),
        ("可用名额", view.available_count),
        ("状态", _WORDS[view.status]),
    ], timezone_name)
    return details


def format_booking(view: BookingView, *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    details = _lines([
        ("编号", view.id),
        ("会员编号", view.member_id),
        ("会员", view.member_name),
        ("私教课包编号", view.lesson_package_id),
        ("状态", _WORDS[view.status]),
        ("预约时刻", view.booked_at),
        ("签到时刻", view.checked_in_at),
        ("结算时刻", view.closed_at),
    ], timezone_name)
    return details + "\n" + "课次：\n" + format_session(view.session, timezone_name=timezone_name)


def format_consumption(view: ConsumptionView, *, timezone_name: str) -> str:
    """返回消课记录的中文展示文本。"""
    details = _lines([
        ("编号", view.id),
        ("预约编号", view.booking_id),
        ("私教课包编号", view.lesson_package_id),
        ("扣除节数", view.lessons_used),
        ("结算时刻", view.completed_at),
        ("操作人编号", view.operator_id),
    ], timezone_name)
    return details


def format_review(view: ReviewView, *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    details = _lines([
        ("编号", view.id),
        ("预约编号", view.booking_id),
        ("会员编号", view.member_id),
        ("课次编号", view.session_id),
        ("评分", view.rating),
        ("评价", view.comment),
        ("创建时刻", view.created_at),
    ], timezone_name)
    return details


def format_equipment(view: EquipmentView, *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    details = _lines([
        ("编号", view.id),
        ("资产编号", view.asset_code),
        ("名称", view.name),
        ("位置", view.location),
        ("状态", _WORDS[view.status]),
    ], timezone_name)
    return details


def format_maintenance(view: MaintenanceView, *, timezone_name: str) -> str:
    """返回中文展示文本；解决时刻与解决人编号同时为空表示未完成。"""
    details = _lines([
        ("编号", view.id),
        ("器械编号", view.equipment_id),
        ("描述", view.description),
        ("报修时刻", view.reported_at),
        ("状态", "未修复" if view.resolved_at is None else "已修复"),
        ("解决时刻", view.resolved_at),
        ("操作人编号", view.operator_id),
        ("解决人编号", view.resolved_by),
    ], timezone_name)
    return details


def format_measurement(view: MeasurementView, *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    details = _lines([
        ("编号", view.id),
        ("会员编号", view.member_id),
        ("教练编号", view.coach_id),
        ("测量时刻", view.measured_at),
        ("身高（厘米）", view.height_cm),
        ("体重（千克）", view.weight_kg),
        ("体脂率（%）", view.body_fat_pct),
    ], timezone_name)
    return details


def format_measurement_comparison(view: MeasurementComparison, *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    details = _lines([
        ("身高变化（厘米）", view.height_delta_cm),
        ("体重变化（千克）", view.weight_delta_kg),
        ("体脂率变化（百分点）", view.body_fat_delta_pct),
    ], timezone_name)
    return details + "\n" + "对比前：\n" + format_measurement(view.before, timezone_name=timezone_name) + "\n" + "对比后：\n" + format_measurement(view.after, timezone_name=timezone_name)


def format_payment(view: PaymentView, *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    details = _lines([
        ("编号", view.id),
        ("销售单编号", view.sale_order_id),
        ("会员编号", view.member_id),
        ("金额", view.amount),
        ("收款方式", _WORDS[view.method]),
        ("收款时刻", view.paid_at),
        ("操作人编号", view.operator_id),
    ], timezone_name)
    return details


def format_revenue(view: RevenueView, *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    details = _lines([
        ("起始时刻（含）", view.window.start),
        ("结束时刻（不含）", view.window.end),
        ("收款笔数", view.total_payment_count),
        ("总金额", view.total_amount),
    ], timezone_name)
    breakdowns = "\n".join(
        f"{_WORDS[item.sale_kind]}：{item.payment_count} 笔，{_value(item.total_amount, timezone_name)} 元"
        for item in view.breakdowns
    )
    return details + ("\n" + breakdowns if breakdowns else "")


def format_membership_stats(view: MembershipStats, *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    details = _lines([
        ("统计时刻", view.as_of),
        ("统计日期", view.business_date),
        ("有效会员档案", view.active_member_profiles),
        ("已归档会员档案", view.archived_member_profiles),
        ("有效期限卡", view.valid_duration_gym_card_count),
        ("可用入场次卡", view.usable_visit_gym_card_count),
        ("有门禁资格的会员", view.members_with_gym_access),
        ("未生效期限卡", view.future_duration_gym_cards),
        ("过期期限卡", view.expired_duration_gym_cards),
        ("用尽入场次卡", view.exhausted_visit_gym_cards),
        ("作废健身房卡", view.void_gym_cards),
        ("剩余入场次数", view.remaining_visit_entries),
        ("有效私教课包", view.active_lesson_package_count),
        ("未生效课包", view.future_lesson_packages),
        ("过期课包", view.expired_lesson_packages),
        ("作废课包", view.void_lesson_packages),
        ("用尽课包", view.exhausted_lesson_packages),
        ("剩余课节", view.remaining_lessons),
        ("可用课节", view.available_lessons),
        ("已预约课节", view.reserved_lessons),
    ], timezone_name)
    return details


def format_session_stats(view: SessionStatsView, *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    details = _lines([
        ("课次编号", view.session_id),
        ("开始时刻", view.starts_at),
        ("待签到", view.reserved_count),
        ("已签到", view.checked_in_count),
        ("已消课", view.completed_count),
        ("缺席", view.no_show_count),
        ("取消", view.cancelled_count),
        ("出勤率", None if view.attendance_rate is None else format(view.attendance_rate, ".2%")),
    ], timezone_name)
    return details


def format_coach_stats(view: CoachStatsView, *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    details = _lines([
        ("教练编号", view.coach_id),
        ("教练", view.coach_name),
        ("完成课次", view.completed_sessions),
        ("到课人次", view.attended_members),
    ], timezone_name)
    return details


def format_accounts(page: Page[AccountView], *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    return _page(page, format_account, timezone_name)


def format_members(page: Page[MemberView], *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    return _page(page, format_member, timezone_name)


def format_coaches(page: Page[CoachView], *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    return _page(page, format_coach, timezone_name)


def format_courses(page: Page[CourseView], *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    return _page(page, format_course, timezone_name)


def format_rooms(page: Page[RoomView], *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    return _page(page, format_room, timezone_name)


def format_sessions(page: Page[SessionView], *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    return _page(page, format_session, timezone_name)


def format_bookings(page: Page[BookingView], *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    return _page(page, format_booking, timezone_name)


def format_reviews(page: Page[ReviewView], *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    return _page(page, format_review, timezone_name)


def format_equipment_list(page: Page[EquipmentView], *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    return _page(page, format_equipment, timezone_name)


def format_maintenance_records(page: Page[MaintenanceView], *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    return _page(page, format_maintenance, timezone_name)


def format_measurements(page: Page[MeasurementView], *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    return _page(page, format_measurement, timezone_name)


def format_payments(page: Page[PaymentView], *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    return _page(page, format_payment, timezone_name)


def format_session_stats_page(page: Page[SessionStatsView], *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    return _page(page, format_session_stats, timezone_name)


def format_coach_stats_page(page: Page[CoachStatsView], *, timezone_name: str) -> str:
    """返回中文展示文本。"""
    return _page(page, format_coach_stats, timezone_name)


def format_actor(actor: Actor, *, timezone_name: str) -> str:
    """展示当前登录身份；不包含密码或令牌。"""
    details = _lines([
        ("账号编号", actor.account_id),
        ("角色", _WORDS[actor.role]),
        ("会员编号", actor.member_id),
        ("教练编号", actor.coach_id),
    ], timezone_name)
    return details


def format_log(entry: LogEntry, *, timezone_name: str) -> str:
    """展示一条脱敏日志；堆栈只显示文件名、行号和函数名。"""
    values: list[tuple[str, object]] = [
        ("时间", entry.timestamp),
        ("级别", entry.level),
        ("操作", entry.operation),
        ("结果", entry.outcome),
        ("操作人编号", entry.actor_id),
        ("请求编号", entry.request_id),
        ("结果编号", entry.result_id),
        ("错误类型", entry.error_type),
        ("错误信息", entry.error_message),
    ]
    change = entry.attendance_change
    if change is not None:
        values.append(("到场变化", f"{change.before} → {change.after}"))
    if entry.frames:
        values.append((
            "位置",
            "；".join(
                f"{frame.filename}:{frame.line_number} {frame.function_name}"
                for frame in entry.frames
            ),
        ))
    if entry.truncated:
        values.append(("截断", "是"))
    return _lines(values, timezone_name)


def format_logs(page: Page[LogEntry], *, timezone_name: str) -> str:
    """返回日志分页的中文展示文本。"""
    return _page(page, format_log, timezone_name)


_NOTIFICATION_KINDS = {"waitlist_promoted": "候补递补成功", "waitlist_closed": "候补已关闭"}


def format_notification(view: NotificationView, *, timezone_name: str) -> str:
    """返回站内通知的中文展示文本；课次编号是会员查询关联课次的入口。"""
    details = _lines([
        ("编号", view.id),
        ("会员编号", view.member_id),
        ("课次编号", view.session_id),
        ("类型", _NOTIFICATION_KINDS.get(view.kind, view.kind)),
        ("标题", view.title),
        ("内容", view.body),
        ("创建时刻", view.created_at),
        ("已读时刻", view.read_at),
    ], timezone_name)
    return details


def format_notifications(page: Page[NotificationView], *, timezone_name: str) -> str:
    """返回通知分页的中文展示文本。"""
    return _page(page, format_notification, timezone_name)


def format_notification_read_result(view: NotificationReadResultView, *, timezone_name: str) -> str:
    """返回全部已读结果的中文展示文本。"""
    details = _lines([
        ("会员编号", view.member_id),
        ("本次标记已读数", view.updated_count),
        ("已读时刻", view.read_at),
    ], timezone_name)
    return details


def format_course_tag(view: CourseTagView, *, timezone_name: str) -> str:
    """返回课程标签的中文展示文本。"""
    return _lines([
        ("课程编号", view.course_id),
        ("标签", view.tag),
        ("创建时刻", view.created_at),
    ], timezone_name)


def format_course_tag_removal(view: CourseTagRemovalView, *, timezone_name: str) -> str:
    """返回标签删除结果的中文展示文本；未删除时说明标签本就不存在。"""
    return _lines([
        ("课程编号", view.course_id),
        ("标签", view.tag),
        ("结果", "已移除" if view.removed else "标签本就不存在，无需移除"),
    ], timezone_name)


def format_course_tags(page: Page[CourseTagView], *, timezone_name: str) -> str:
    """返回课程标签分页的中文展示文本。"""
    return _page(page, format_course_tag, timezone_name)


def format_recommended_course(view: RecommendedCourseView, *, timezone_name: str) -> str:
    """返回单条推荐的中文展示文本：课程、推荐分数、理由和可约课次摘要。"""
    details = _lines([
        ("课程编号", view.course_id),
        ("课程", view.course_name),
        ("推荐分数", format(view.score, ".2f")),
        ("推荐理由", view.reason),
    ], timezone_name)
    sessions = "".join(
        f"课次 {session.id}：{_value(session.starts_at, timezone_name)}，"
        f"教练 {escape_text(session.coach.name)}，场地 {escape_text(session.room.name)}，可用名额 {session.available_count}\n"
        for session in view.upcoming_sessions
    )
    return details + "\n可约课次：\n" + sessions.rstrip("\n")


def format_recommendations(page: Page[RecommendedCourseView], *, timezone_name: str) -> str:
    """返回推荐结果分页的中文展示文本。"""
    return _page(page, format_recommended_course, timezone_name)


_WAITLIST_WORDS = {
    "waiting": "排队中", "promoted": "已转正", "cancelled": "已退出", "closed": "已关闭",
}


def _minute(value: datetime, zone: str) -> str:
    """把带时区的时刻转为门店时区，展示到分钟，不带时区后缀。"""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("展示时刻必须带时区")
    return value.astimezone(ZoneInfo(zone)).strftime("%Y-%m-%d %H:%M")


def _waitlist_position(view: WaitlistView) -> str:
    """队列位置只有排队中的候补有，其余状态显示短横线。"""
    if view.status == "waiting":
        return f"第 {view.queue_position} 位"
    return "-"


def format_waitlist(view: WaitlistView, *, timezone_name: str) -> str:
    """返回单条候补的中文展示文本；时刻转门店时区，展示到分钟。

    队列位置只在排队中显示，转正预约编号只在已转正时显示，关闭时刻为空
    （仍在排队中）时显示短横线。候补记录不含会员联系方式。
    """
    return _lines([
        ("候补编号", view.id),
        ("会员编号", view.member_id),
        ("课次编号", view.session_id),
        ("私教课包编号", view.lesson_package_id),
        ("状态", _WAITLIST_WORDS[view.status]),
        ("队列位置", _waitlist_position(view)),
        ("转正预约编号", view.booking_id if view.status == "promoted" else "-"),
        ("加入时刻", _minute(view.joined_at, timezone_name)),
        ("关闭时刻", "-" if view.closed_at is None else _minute(view.closed_at, timezone_name)),
    ], timezone_name)


def format_waitlists(page: Page[WaitlistView], *, timezone_name: str) -> str:
    """返回候补分页的表格文本：页信息、列头，随后每行一条候补。

    没有记录时与其他分页一样显示「暂无记录。」；时刻转门店时区到分钟，
    列表只列课次编号，不附课次摘要。
    """
    pages = max(1, (page.total + page.page_size - 1) // page.page_size)
    lines = [
        f"第 {page.page}/{pages} 页，共 {page.total} 条",
        "候补编号 / 会员 / 课次 / 课包 / 状态 / 队列位置 / 加入时刻",
    ]
    if not page.items:
        lines.append("暂无记录。")
    for view in page.items:
        lines.append(" / ".join([
            str(view.id), str(view.member_id), str(view.session_id),
            str(view.lesson_package_id), _WAITLIST_WORDS[view.status],
            _waitlist_position(view), _minute(view.joined_at, timezone_name),
        ]))
    return "\n".join(lines)


def format_waitlist_summary(view: WaitlistSummaryView, *, timezone_name: str) -> str:
    """返回课次候补人数的一行文本；人数只统计排队中的候补，按加入先后排序。"""
    return f"课次 {view.session_id} 当前候补人数：{view.waiting_count}（按加入先后排序）"


def format_gift_rule(view: LessonPackageGiftRuleView, *, timezone_name: str) -> str:
    """返回赠卡规则详情的中文展示文本。"""
    return _lines([
        ("编号", view.id),
        ("触发课包产品编号", view.trigger_product_id),
        ("奖励期限卡产品编号", view.reward_gym_card_product_id),
        ("奖励数量", view.reward_quantity),
        ("激活策略", _WORDS[view.activation_policy]),
        ("版本", view.version),
        ("启用", view.is_active),
        ("创建时刻", view.created_at),
        ("更新时刻", view.updated_at),
    ], timezone_name)


def format_gift_rules(page: Page[LessonPackageGiftRuleView], *, timezone_name: str) -> str:
    """返回赠卡规则分页的中文展示文本。"""
    return _page(page, format_gift_rule, timezone_name)


def _card_lines(card: GymCardView) -> list[tuple[str, object]]:
    """把一张健身房卡转成「标签-值」行；期限卡展示有效期，次卡展示剩余次数。"""
    if card.kind == "duration":
        return [
            ("卡名称", card.name),
            ("卡种类", "期限卡"),
            ("有效期", f"{card.valid_from} 至 {card.valid_until}"),
            ("有效天数", card.valid_days),
            ("卡状态", _WORDS[card.status]),
        ]
    return [
        ("卡名称", card.name),
        ("卡种类", "入场次卡"),
        ("剩余次数", f"{card.remaining_entries}/{card.total_entries}"),
        ("卡状态", _WORDS[card.status]),
    ]


def _sale_order_lines(view: GymCardSaleResultView | LessonPackageSaleResultView) -> list[tuple[str, object]]:
    """销售结果共有的订单与项目行；金额两位小数，时刻由 _value 转门店时区。"""
    return [
        ("订单编号", view.order.id),
        ("类型", _WORDS[view.order.kind]),
        ("金额", view.order.total_amount),
        ("售出时刻", view.order.sold_at),
        ("操作员编号", view.order.operator_id),
        ("产品", view.item.product_name),
        ("单价", view.item.unit_price),
        ("数量", view.item.quantity),
        ("小计", view.item.line_amount),
    ]


def format_gym_card_sale_result(view: GymCardSaleResultView, *, timezone_name: str) -> str:
    """返回售卡结果的中文展示文本：订单、项目、付款与本单购买的卡。"""
    parts = [_lines(_sale_order_lines(view), timezone_name)]
    parts.append(format_payment(view.payment, timezone_name=timezone_name))
    card_lines = _card_lines(view.card)
    card_lines.append(("来源", "本单购买"))
    parts.append(_lines(card_lines, timezone_name))
    return "\n".join(parts)


def format_lesson_package_sale_result(
    view: LessonPackageSaleResultView, *, timezone_name: str,
) -> str:
    """返回售课包结果的中文展示文本：订单、项目、付款、课包与逐条赠卡。"""
    parts = [_lines(_sale_order_lines(view), timezone_name)]
    parts.append(format_payment(view.payment, timezone_name=timezone_name))
    package = view.package
    if package.valid_until is None:
        valid_text = "长期有效"
    else:
        valid_text = f"{package.valid_from} 至 {package.valid_until}"
    parts.append(_lines([
        ("课包名称", package.name),
        ("课时数", f"共 {package.total_lessons} 课时，剩余 {package.remaining_lessons} 课时"),
        ("有效期", valid_text),
        ("课包状态", _WORDS[package.status]),
    ], timezone_name))
    if view.gift_grants:
        gift_lines: list[tuple[str, object]] = [("赠卡来源", "课包赠送")]
        for grant, card in zip(view.gift_grants, view.gifted_cards):
            gift_lines.append((f"赠卡{grant.sequence}", card.name))
            gift_lines.append(
                (f"赠卡{grant.sequence}有效期", f"{card.valid_from} 至 {card.valid_until}")
            )
        parts.append(_lines(gift_lines, timezone_name))
    return "\n".join(parts)


def _origin_text(origin: GymCardOriginView) -> str:
    """把健身房卡来源转成中文说明：购买来源带订单编号，赠卡来源带赠予记录编号。"""
    if isinstance(origin, PurchasedGymCardOriginView):
        return f"购买（订单 {origin.sale_order_id}）"
    return f"赠卡（赠予记录 {origin.gift_grant_id}）"


def format_gym_card(card: GymCardView, *, timezone_name: str) -> str:
    """返回单张健身房卡的中文展示文本：编号、归属、条款与来源行。"""
    lines: list[tuple[str, object]] = [
        ("编号", card.id),
        ("会员编号", card.member_id),
    ]
    lines.extend(_card_lines(card))
    lines.append(("来源", _origin_text(card.origin)))
    return _lines(lines, timezone_name)


def format_gym_cards(page: Page[GymCardView], *, timezone_name: str) -> str:
    """返回健身房卡分页的中文展示文本。"""
    return _page(page, format_gym_card, timezone_name)


def format_lesson_package(view: LessonPackageView, *, timezone_name: str) -> str:
    """返回单份私教课包的中文展示文本：编号、归属、余额、有效期与订单来源。"""
    if view.valid_until is None:
        valid_text = "长期有效"
    else:
        valid_text = f"{view.valid_from} 至 {view.valid_until}"
    return _lines([
        ("编号", view.id),
        ("会员编号", view.member_id),
        ("课包名称", view.name),
        ("课时数", f"共 {view.total_lessons} 课时，剩余 {view.remaining_lessons} 课时"),
        ("预约占用", f"{view.reserved_lessons} 课时，可用 {view.available_lessons} 课时"),
        ("有效期", valid_text),
        ("课包状态", _WORDS[view.status]),
        ("购买订单编号", view.sale_order_id),
    ], timezone_name)


def format_lesson_packages(page: Page[LessonPackageView], *, timezone_name: str) -> str:
    """返回私教课包分页的中文展示文本。"""
    return _page(page, format_lesson_package, timezone_name)


def format_gym_membership(view: GymMembershipView, *, timezone_name: str) -> str:
    """返回会员资格的中文展示文本：业务日期、资格结论与命中的卡编号。"""
    if view.eligible_card_ids:
        cards_text = "，".join(str(card_id) for card_id in view.eligible_card_ids)
    else:
        cards_text = "无"
    return _lines([
        ("会员编号", view.member_id),
        ("业务日期", view.business_date),
        ("入场资格", "有效" if view.is_member else "无"),
        ("命中的健身房卡", cards_text),
    ], timezone_name)


_PRODUCT_KIND_LABELS = {"duration": "期限卡", "visit": "入场次卡"}


def format_product(
    view: GymCardProductView | LessonPackageProductView, *, timezone_name: str,
) -> str:
    """返回单个产品（期限卡、次卡或私教课包）的中文展示文本。

    课包产品视图没有 kind 字段，按无 kind 归入私教课包。"""
    terms = view.terms
    kind = getattr(view, "kind", None)
    values: list[tuple[str, object]] = [
        ("编号", view.id),
        ("名称", terms.name),
        ("类型", _PRODUCT_KIND_LABELS.get(kind, _WORDS["lesson_package"])),
        ("价格", terms.price),
    ]
    if kind == "duration":
        values.extend([
            ("有效天数", terms.valid_days),
            ("生效策略", _WORDS[terms.start_policy]),
            ("可销售", view.is_sale_enabled),
            ("允许赠送", view.is_gift_enabled),
        ])
    elif kind == "visit":
        values.extend([
            ("总入场次数", terms.total_entries),
            ("可销售", view.is_sale_enabled),
        ])
    else:
        values.append(("课节数", terms.lesson_credits))
        values.append(
            ("有效天数", "不限期" if terms.valid_days is None else terms.valid_days)
        )
        values.append(("可销售", view.is_sale_enabled))
    values.extend([("创建时刻", view.created_at), ("更新时刻", view.updated_at)])
    return _lines(values, timezone_name)


def format_products(
    page: Page[GymCardProductView | LessonPackageProductView], *, timezone_name: str,
) -> str:
    """返回产品分页的中文展示文本；条目按各自 kind 展示。"""
    return _page(page, format_product, timezone_name)


def format_sale_order(view: SaleOrderView, *, timezone_name: str) -> str:
    """返回单笔销售订单的中文展示文本。"""
    return _lines([
        ("订单编号", view.id),
        ("会员编号", view.member_id),
        ("类型", _WORDS[view.kind]),
        ("金额", view.total_amount),
        ("售出时刻", view.sold_at),
        ("操作员编号", view.operator_id),
    ], timezone_name)


def format_sale_orders(page: Page[SaleOrderView], *, timezone_name: str) -> str:
    """返回销售订单分页的中文展示文本。"""
    return _page(page, format_sale_order, timezone_name)


def format_sale_order_detail(view: SaleOrderDetailView, *, timezone_name: str) -> str:
    """返回订单详情：订单、付款、销售项目、本单卡、课包与赠送记录。"""
    parts = [_lines([
        ("订单编号", view.order.id),
        ("会员编号", view.order.member_id),
        ("类型", _WORDS[view.order.kind]),
        ("金额", view.order.total_amount),
        ("售出时刻", view.order.sold_at),
        ("操作员编号", view.order.operator_id),
    ], timezone_name)]
    parts.append(format_payment(view.payment, timezone_name=timezone_name))
    items = "\n\n".join(_lines([
        ("项目编号", item.id),
        ("类型", _WORDS[item.kind]),
        ("产品", item.product_name),
        ("单价", item.unit_price),
        ("数量", item.quantity),
        ("小计", item.line_amount),
    ], timezone_name) for item in view.items)
    parts.append("销售项目：\n" + (items or "无"))
    cards = "\n\n".join(
        format_gym_card(card, timezone_name=timezone_name) for card in view.gym_cards
    )
    parts.append("本单卡：\n" + (cards or "无"))
    packages = "\n\n".join(
        format_lesson_package(package, timezone_name=timezone_name)
        for package in view.lesson_packages
    )
    parts.append("本单课包：\n" + (packages or "无"))
    if view.gift_grants:
        grants = "\n\n".join(_lines([
            ("赠予记录编号", grant.id),
            ("会员编号", grant.member_id),
            ("触发订单编号", grant.trigger_sale_order_id),
            ("赠卡编号", grant.gym_card_id),
            ("序号", grant.sequence),
            ("赠予时刻", grant.granted_at),
        ], timezone_name) for grant in view.gift_grants)
        parts.append("赠送记录：\n" + grants)
    else:
        parts.append("赠送记录：\n无")
    return "\n".join(parts)
