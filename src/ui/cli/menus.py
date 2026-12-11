"""菜单项与分模块导航接口。各模块在对应菜单函数中登记已交付操作。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

from src.models.contracts import Page, PageRequest
from src.errors.business import InputCancelled, InvalidInputError
from src.logging import Operation

from src.ui.cli.handlers.attendance import AttendanceHandler
from src.ui.cli.handlers.auth import AuthHandler
from src.ui.cli.handlers.booking import BookingHandler
from src.ui.cli.handlers.product import ProductHandler
from src.ui.cli.handlers.course import CourseHandler
from src.ui.cli.handlers.equipment import EquipmentHandler
from src.ui.cli.handlers.measurement import MeasurementHandler
from src.ui.cli.handlers.member import MemberHandler
from src.ui.cli.handlers.notification import NotificationHandler
from src.ui.cli.handlers.recommendation import RecommendationHandler
from src.ui.cli.handlers.report import ReportHandler
from src.ui.cli.handlers.review import ReviewHandler


@dataclass(frozen=True, kw_only=True)
class MenuItem:
    """选择键、中文文字与对应的无参数交互方法。"""

    key: str
    label: str
    operation: str
    action: Callable[[], None]


@dataclass(frozen=True, kw_only=True)
class CliHandlers:
    """菜单可调用的交互处理器，按模块固定字段。"""

    auth: AuthHandler
    member: MemberHandler
    product: ProductHandler
    course: CourseHandler
    booking: BookingHandler
    attendance: AttendanceHandler
    review: ReviewHandler
    equipment: EquipmentHandler
    measurement: MeasurementHandler
    report: ReportHandler
    notification: NotificationHandler
    recommendation: RecommendationHandler


def auth_menu(handler: AuthHandler) -> list[MenuItem]:
    """管理员账号维护与日志查询入口；权限仍由 Logic/Service 校验。"""
    return [
        MenuItem(
            key="1", label="创建账号",
            operation=Operation.ACCOUNT_CREATE.value, action=handler.create_account,
        ),
        MenuItem(
            key="2", label="账号详情",
            operation=Operation.ACCOUNT_QUERY.value, action=handler.get_account,
        ),
        MenuItem(
            key="3", label="账号列表",
            operation=Operation.ACCOUNT_QUERY.value, action=handler.list_accounts,
        ),
        MenuItem(
            key="4", label="停用账号",
            operation=Operation.ACCOUNT_DEACTIVATE.value, action=handler.deactivate_account,
        ),
        MenuItem(
            key="5", label="恢复账号",
            operation=Operation.ACCOUNT_ACTIVATE.value, action=handler.activate_account,
        ),
        MenuItem(
            key="6", label="关联会员或教练档案",
            operation=Operation.ACCOUNT_LINK.value, action=handler.link_profile,
        ),
        MenuItem(
            key="7", label="移交档案关联",
            operation=Operation.ACCOUNT_LINK.value, action=handler.relink_profile,
        ),
        MenuItem(
            key="8", label="查询操作日志",
            operation=Operation.LOG_QUERY.value, action=handler.query_logs,
        ),
    ]


def member_menu(handler: MemberHandler) -> list[MenuItem]:
    """会员、前台与管理员可查询会员；前台与管理员可建档、修改与按请求编号核实，管理员可归档恢复。"""
    role = handler.current_role
    if role not in {"member", "receptionist", "admin"}:
        return []
    items = [
        MenuItem(
            key="1", label="会员详情", operation=Operation.MEMBER_QUERY.value, action=handler.show,
        ),
        MenuItem(
            key="2", label="会员列表", operation=Operation.MEMBER_QUERY.value, action=handler.list,
        ),
    ]
    if role in {"receptionist", "admin"}:
        items.extend([
            MenuItem(
                key="3", label="登记会员",
                operation=Operation.MEMBER_CREATE.value, action=handler.create,
            ),
            MenuItem(
                key="4", label="修改会员资料",
                operation=Operation.MEMBER_UPDATE.value, action=handler.edit,
            ),
            MenuItem(
                key="5", label="按请求编号核实",
                operation=Operation.MEMBER_QUERY.value, action=handler.get_by_request,
            ),
        ])
    if role == "admin":
        items.append(MenuItem(
            key="6", label="归档或恢复会员",
            operation=Operation.MEMBER_SET_STATUS.value, action=handler.set_active,
        ))
    return items


def product_menu(handler: ProductHandler) -> list[MenuItem]:
    """产品与门禁子菜单：产品与权益查询对会员开放，写入口按角色收窄。

    菜单键 1～5 属产品管理，6～9 属赠卡规则，10～16 属权益查询与作废，
    17、18 属销售办理，19、20 属订单查询，21～23 属门禁入场；
    办理权限由服务按角色复核。"""
    role = handler.current_role
    items: list[MenuItem] = []
    if role in {"receptionist", "admin"}:
        items.extend([
            MenuItem(
                key="1", label="产品列表", operation=Operation.PRODUCT_QUERY.value,
                action=handler.list_products,
            ),
            MenuItem(
                key="2", label="产品详情", operation=Operation.PRODUCT_QUERY.value,
                action=handler.get_product,
            ),
        ])
    if role == "admin":
        items.extend([
            MenuItem(
                key="3", label="新建产品", operation=Operation.PRODUCT_CREATE.value,
                action=handler.create_product,
            ),
            MenuItem(
                key="4", label="修改产品", operation=Operation.PRODUCT_UPDATE.value,
                action=handler.update_product,
            ),
            MenuItem(
                key="5", label="产品启停", operation=Operation.PRODUCT_SET_ACTIVE.value,
                action=handler.set_product_active,
            ),
            MenuItem(
                key="6", label="赠卡规则列表", operation=Operation.GIFT_RULE_QUERY.value,
                action=handler.list_gift_rules,
            ),
            MenuItem(
                key="7", label="创建赠卡规则", operation=Operation.GIFT_RULE_CREATE.value,
                action=handler.create_gift_rule,
            ),
            MenuItem(
                key="8", label="替换赠卡规则", operation=Operation.GIFT_RULE_REPLACE.value,
                action=handler.replace_gift_rule,
            ),
            MenuItem(
                key="9", label="赠卡规则启停", operation=Operation.GIFT_RULE_SET_ACTIVE.value,
                action=handler.set_gift_rule_active,
            ),
        ])
    if role in {"member", "receptionist", "admin"}:
        items.extend([
            MenuItem(
                key="10", label="会员卡列表", operation=Operation.GYM_CARD_QUERY.value,
                action=handler.list_cards,
            ),
            MenuItem(
                key="11", label="会员卡详情", operation=Operation.GYM_CARD_QUERY.value,
                action=handler.get_card,
            ),
            MenuItem(
                key="12", label="课包列表与余额",
                operation=Operation.LESSON_PACKAGE_QUERY.value,
                action=handler.list_packages,
            ),
            MenuItem(
                key="13", label="课包详情", operation=Operation.LESSON_PACKAGE_QUERY.value,
                action=handler.get_package,
            ),
            MenuItem(
                key="14", label="会员资格查询",
                operation=Operation.GYM_MEMBERSHIP_QUERY.value,
                action=handler.show_membership,
            ),
        ])
    if role == "admin":
        items.extend([
            MenuItem(
                key="15", label="作废会员卡", operation=Operation.GYM_CARD_VOID.value,
                action=handler.void_card,
            ),
            MenuItem(
                key="16", label="作废课包", operation=Operation.LESSON_PACKAGE_VOID.value,
                action=handler.void_package,
            ),
        ])
    if role in {"receptionist", "admin"}:
        items.extend([
            MenuItem(
                key="17", label="销售产品", operation=Operation.PRODUCT_SELL.value,
                action=handler.sell_product,
            ),
            MenuItem(
                key="18", label="按请求编号核实销售",
                operation=Operation.SALE_REQUEST_QUERY.value,
                action=handler.get_sale_by_request,
            ),
        ])
    if role in {"member", "receptionist", "admin"}:
        items.extend([
            MenuItem(
                key="19", label="订单详情", operation=Operation.SALE_ORDER_QUERY.value,
                action=handler.get_sale_order,
            ),
            MenuItem(
                key="20", label="订单列表", operation=Operation.SALE_ORDER_QUERY.value,
                action=handler.list_sale_orders,
            ),
            MenuItem(
                key="21", label="今日入场查询", operation=Operation.ENTRY_QUERY.value,
                action=handler.check_entry,
            ),
        ])
    if role in {"receptionist", "admin"}:
        items.extend([
            MenuItem(
                key="22", label="登记入场", operation=Operation.ENTRY_REGISTER.value,
                action=handler.register_entry,
            ),
            MenuItem(
                key="23", label="按请求编号核实在场记录",
                operation=Operation.ENTRY_REQUEST_QUERY.value,
                action=handler.get_entry_by_request,
            ),
        ])
    return items


def course_menu(handler: CourseHandler) -> list[MenuItem]:
    """课程菜单：管理员含教练、模板与场地的全部维护入口及排课收尾，其他角色只看查询项。

    写操作只在 admin 登记编号 1～24；结束课次对本课教练开放（编号 9），
    排课与按请求编号核实（教练建档、课次）只对 admin 显示；非管理员由服务
    复核权限，菜单只给查询。停用与恢复是同一处理器的两个入口，分别传
    is_active 布尔值。"""
    if handler.current_role == "admin":
        return [
            MenuItem(key="1", label="创建教练", operation=Operation.COACH_CREATE.value, action=handler.create_coach),
            MenuItem(key="2", label="按请求编号核实教练", operation=Operation.COACH_QUERY.value, action=handler.get_coach_by_request),
            MenuItem(key="3", label="修改教练", operation=Operation.COACH_UPDATE.value, action=handler.update_coach),
            MenuItem(key="4", label="教练详情", operation=Operation.COACH_QUERY.value, action=handler.get_coach),
            MenuItem(key="5", label="教练列表", operation=Operation.COACH_QUERY.value, action=handler.list_coaches),
            MenuItem(key="6", label="停用教练", operation=Operation.COACH_DEACTIVATE.value, action=lambda: handler.set_coach_active(False)),
            MenuItem(key="7", label="恢复教练", operation=Operation.COACH_ACTIVATE.value, action=lambda: handler.set_coach_active(True)),
            MenuItem(key="8", label="创建课程模板", operation=Operation.COURSE_CREATE.value, action=handler.create_course),
            MenuItem(key="9", label="修改课程模板", operation=Operation.COURSE_UPDATE.value, action=handler.update_course),
            MenuItem(key="10", label="课程模板详情", operation=Operation.COURSE_QUERY.value, action=handler.get_course),
            MenuItem(key="11", label="课程模板列表", operation=Operation.COURSE_QUERY.value, action=handler.list_courses),
            MenuItem(key="12", label="归档课程模板", operation=Operation.COURSE_DEACTIVATE.value, action=lambda: handler.set_course_active(False)),
            MenuItem(key="13", label="恢复课程模板", operation=Operation.COURSE_ACTIVATE.value, action=lambda: handler.set_course_active(True)),
            MenuItem(key="14", label="课次详情", operation=Operation.SESSION_QUERY.value, action=handler.get_session),
            MenuItem(key="15", label="课表浏览", operation=Operation.SESSION_QUERY.value, action=handler.list_sessions),
            MenuItem(key="16", label="新增场地", operation=Operation.ROOM_CREATE.value, action=handler.create_room),
            MenuItem(key="17", label="修改场地", operation=Operation.ROOM_UPDATE.value, action=handler.update_room),
            MenuItem(key="18", label="场地详情", operation=Operation.ROOM_QUERY.value, action=handler.get_room),
            MenuItem(key="19", label="场地列表", operation=Operation.ROOM_QUERY.value, action=handler.list_rooms),
            MenuItem(key="20", label="停用场地", operation=Operation.ROOM_DEACTIVATE.value, action=lambda: handler.set_room_active(False)),
            MenuItem(key="21", label="恢复场地", operation=Operation.ROOM_ACTIVATE.value, action=lambda: handler.set_room_active(True)),
            MenuItem(key="22", label="排课", operation=Operation.SESSION_CREATE.value, action=handler.create_session),
            MenuItem(key="23", label="按请求编号核实课次", operation=Operation.SESSION_QUERY.value, action=handler.get_session_by_request),
            MenuItem(key="24", label="结束课次", operation=Operation.SESSION_COMPLETE.value, action=handler.complete_session),
        ]
    items = [
        MenuItem(key="1", label="教练详情", operation=Operation.COACH_QUERY.value, action=handler.get_coach),
        MenuItem(key="2", label="教练列表", operation=Operation.COACH_QUERY.value, action=handler.list_coaches),
        MenuItem(key="3", label="课程模板详情", operation=Operation.COURSE_QUERY.value, action=handler.get_course),
        MenuItem(key="4", label="课程模板列表", operation=Operation.COURSE_QUERY.value, action=handler.list_courses),
        MenuItem(key="5", label="课次详情", operation=Operation.SESSION_QUERY.value, action=handler.get_session),
        MenuItem(key="6", label="课表浏览", operation=Operation.SESSION_QUERY.value, action=handler.list_sessions),
        MenuItem(key="7", label="场地详情", operation=Operation.ROOM_QUERY.value, action=handler.get_room),
        MenuItem(key="8", label="场地列表", operation=Operation.ROOM_QUERY.value, action=handler.list_rooms),
    ]
    # 结束课次对本课教练开放；会员与前台在课程菜单里看不到该入口。
    if handler.current_role == "coach":
        items.append(MenuItem(
            key="9", label="结束课次", operation=Operation.SESSION_COMPLETE.value,
            action=handler.complete_session,
        ))
    return items


def booking_menu(handler: BookingHandler) -> list[MenuItem]:
    """构造本模块的已实现菜单入口。

    创建与取消预约面向会员、前台和管理员（教练不可代约代取消）；预约详情、
    按请求编号核实与预约列表对全部角色开放（范围由服务按身份收口）；
    取消课次仅管理员可见。候补的退出、详情、按请求编号核实与列表面向
    会员、前台和管理员；候补人数面向教练与管理员，教练只能查本人课次。
    加入候补不单设菜单项，入口在创建预约的满员分支里。菜单项按选择键
    从小到大排列。只返回界面菜单项；业务列表仍使用 Page。"""
    items = [
        MenuItem(
            key="1", label="创建预约", operation=Operation.BOOKING_CREATE.value,
            action=handler.book,
        ),
        MenuItem(
            key="2", label="取消预约", operation=Operation.BOOKING_CANCEL.value,
            action=handler.cancel,
        ),
        MenuItem(
            key="3", label="预约详情", operation=Operation.BOOKING_QUERY.value,
            action=handler.get_booking,
        ),
        MenuItem(
            key="4", label="按请求编号核实预约", operation=Operation.BOOKING_QUERY.value,
            action=handler.get_booking_by_request,
        ),
        MenuItem(
            key="5", label="预约列表", operation=Operation.BOOKING_QUERY.value,
            action=handler.list_bookings,
        ),
    ]
    summary = MenuItem(
        key="11", label="候补人数", operation=Operation.WAITLIST_QUERY.value,
        action=handler.get_waitlist_summary,
    )
    if handler.current_role not in {"member", "receptionist", "admin"}:
        # 教练只有查询入口：键 3～5，另加本人课次的候补人数。
        return items[2:] + [summary]
    if handler.current_role == "admin":
        items.append(MenuItem(
            key="6", label="取消课次", operation=Operation.SESSION_CANCEL.value,
            action=handler.cancel_session,
        ))
    items.extend([
        MenuItem(
            key="7", label="退出候补", operation=Operation.WAITLIST_LEAVE.value,
            action=handler.leave_waitlist,
        ),
        MenuItem(
            key="8", label="候补详情", operation=Operation.WAITLIST_QUERY.value,
            action=handler.get_waitlist,
        ),
        MenuItem(
            key="9", label="按请求编号核实候补", operation=Operation.WAITLIST_QUERY.value,
            action=handler.get_waitlist_by_request,
        ),
        MenuItem(
            key="10", label="候补列表", operation=Operation.WAITLIST_QUERY.value,
            action=handler.list_waitlist,
        ),
    ])
    if handler.current_role == "admin":
        items.append(summary)
    return items


def attendance_menu(handler: AttendanceHandler) -> list[MenuItem]:
    """登录用户可签到，教练与管理员可进入到场更正、消课和缺席处理。"""
    items = [
        MenuItem(
            key="1", label="课程签到", operation=Operation.ATTENDANCE_CHECKIN.value,
            action=handler.check_in,
        ),
    ]
    if handler.current_role in {"coach", "admin"}:
        items.extend([
            MenuItem(
                key="2", label="更正到场状态", operation=Operation.ATTENDANCE_CORRECT.value,
                action=handler.correct_attendance,
            ),
            MenuItem(
                key="3", label="办理消课", operation=Operation.ATTENDANCE_COMPLETE.value,
                action=handler.complete,
            ),
            MenuItem(
                key="4", label="标记缺席", operation=Operation.ATTENDANCE_NOSHOW.value,
                action=handler.mark_no_show,
            ),
        ])
    return items


def review_menu(handler: ReviewHandler) -> list[MenuItem]:
    """会员可提交评价，会员、教练和管理员可查询。"""
    role = handler.current_role
    if role not in {"member", "coach", "admin"}:
        return []
    items = [
        MenuItem(key="2", label="评价详情", operation=Operation.REVIEW_GET.value, action=handler.get_review),
        MenuItem(key="3", label="评价列表", operation=Operation.REVIEW_LIST.value, action=handler.list_reviews),
    ]
    if role == "member":
        items.insert(0, MenuItem(
            key="1", label="提交课程评价", operation=Operation.REVIEW_CREATE.value,
            action=handler.create_review,
        ))
    return items


def equipment_menu(handler: EquipmentHandler) -> list[MenuItem]:
    """所有角色可查询器械、提交报修并按请求编号核实报修；管理员额外看到维修明细与台账维护入口。

    菜单只控制可见性，业务权限仍由服务按复核后的身份兜底拒绝。"""
    items = [
        MenuItem(key="1", label="器械列表", operation=Operation.EQUIPMENT_QUERY.value, action=handler.list_equipment),
        MenuItem(key="2", label="器械详情", operation=Operation.EQUIPMENT_QUERY.value, action=handler.get_equipment),
        MenuItem(key="3", label="提交报修", operation=Operation.EQUIPMENT_REPORT_FAULT.value, action=handler.report_fault),
        MenuItem(key="4", label="按请求编号核实报修", operation=Operation.EQUIPMENT_QUERY.value, action=handler.get_fault_report_by_request),
    ]
    if handler.current_role == "admin":
        items.extend([
            MenuItem(key="5", label="维修历史", operation=Operation.EQUIPMENT_QUERY.value, action=handler.list_maintenance),
            MenuItem(key="6", label="新增器械", operation=Operation.EQUIPMENT_CREATE.value, action=handler.create_equipment),
            MenuItem(key="7", label="修改器械资料", operation=Operation.EQUIPMENT_UPDATE.value, action=handler.update_equipment),
            MenuItem(key="8", label="完成维修", operation=Operation.EQUIPMENT_FINISH_MAINTENANCE.value, action=handler.finish_maintenance),
            MenuItem(key="9", label="报废器械", operation=Operation.EQUIPMENT_RETIRE.value, action=handler.retire_equipment),
        ])
    return items


def measurement_menu(handler: MeasurementHandler) -> list[MenuItem]:
    """会员和教练可查体测；教练额外显示录入入口。"""
    role = handler.current_role
    if role not in {"member", "coach"}:
        return []
    items = [
        MenuItem(key="1", label="体测详情", operation=Operation.MEASUREMENT_GET.value, action=handler.get_measurement),
        MenuItem(key="2", label="体测历史", operation=Operation.MEASUREMENT_LIST.value, action=handler.list_measurements),
        MenuItem(key="3", label="体测对比", operation=Operation.MEASUREMENT_COMPARE.value, action=handler.compare),
    ]
    if role == "coach":
        items.append(MenuItem(
            key="4", label="录入体测", operation=Operation.MEASUREMENT_RECORD.value, action=handler.record,
        ))
    return items


def report_menu(handler: ReportHandler) -> list[MenuItem]:
    """前台显示收款查询；管理员增加统计及五类导出。"""
    role = handler.current_role
    if role not in {"admin", "receptionist"}:
        return []
    items = [
        MenuItem(key="1", label="收款详情", operation=Operation.REPORT_GET_PAYMENT.value, action=handler.get_payment),
        MenuItem(key="2", label="收款查询", operation=Operation.REPORT_LIST_PAYMENTS.value, action=handler.list_payments),
    ]
    if role == "admin":
        items.extend([
            MenuItem(key="3", label="实收统计", operation=Operation.REPORT_REVENUE.value, action=handler.revenue),
            MenuItem(key="4", label="会员与权益统计", operation=Operation.REPORT_MEMBERSHIP_STATS.value, action=handler.membership_stats),
            MenuItem(key="5", label="课次出勤统计", operation=Operation.REPORT_SESSION_STATS.value, action=handler.session_stats),
            MenuItem(key="6", label="教练统计", operation=Operation.REPORT_COACH_STATS.value, action=handler.coach_stats),
            MenuItem(key="7", label="导出收款", operation=Operation.REPORT_EXPORT_PAYMENTS.value, action=handler.export_payments),
            MenuItem(key="8", label="导出实收", operation=Operation.REPORT_EXPORT_REVENUE.value, action=handler.export_revenue),
            MenuItem(
                key="9", label="导出会员与权益",
                operation=Operation.REPORT_EXPORT_MEMBERSHIPS.value, action=handler.export_memberships,
            ),
            MenuItem(key="10", label="导出课次", operation=Operation.REPORT_EXPORT_SESSIONS.value, action=handler.export_sessions),
            MenuItem(key="11", label="导出教练", operation=Operation.REPORT_EXPORT_COACHES.value, action=handler.export_coaches),
        ])
    return items


def notification_menu(handler: NotificationHandler) -> list[MenuItem]:
    """会员查看本人通知并标记已读；权限仍由服务按复核后的身份检查。"""
    if handler.current_role != "member":
        return []
    return [
        MenuItem(key="1", label="通知列表", operation=Operation.NOTIFICATION_LIST.value, action=handler.list_notifications),
        MenuItem(key="2", label="单条已读", operation=Operation.NOTIFICATION_READ.value, action=handler.mark_read),
        MenuItem(key="3", label="全部已读", operation=Operation.NOTIFICATION_READ_ALL.value, action=handler.mark_all_read),
    ]


def recommendation_menu(handler: RecommendationHandler) -> list[MenuItem]:
    """构造课程推荐菜单：会员、前台和管理员都可查询推荐，管理员额外显示课程标签维护入口。"""
    role = handler.current_role
    if role not in {"member", "receptionist", "admin"}:
        return []
    items = [
        MenuItem(key="1", label="课程推荐", operation=Operation.RECOMMENDATION_QUERY.value, action=handler.recommend_courses),
    ]
    if role == "admin":
        items.extend([
            MenuItem(
                key="2", label="课程标签查询", operation=Operation.COURSE_TAG_LIST.value, action=handler.list_course_tags,
            ),
            MenuItem(
                key="3", label="添加课程标签", operation=Operation.COURSE_TAG_ADD.value, action=handler.add_course_tag,
            ),
            MenuItem(
                key="4", label="删除课程标签", operation=Operation.COURSE_TAG_REMOVE.value, action=handler.remove_course_tag,
            ),
        ])
    return items


T = TypeVar("T")


def browse_pages(fetch_page: Callable[[PageRequest], Page[T]], format_page: Callable[[Page[T]], str], *, page_size: int = 20) -> None:
    """按稳定排序查询分页；改变筛选条件后重新调用，从第一页开始。"""
    if type(page_size) is not int or not 1 <= page_size <= 100:
        raise InvalidInputError("每页条数必须是 1～100 的整数")
    page_number = 1
    while True:
        page = fetch_page(PageRequest(page=page_number, page_size=page_size))
        last_page = max(1, (page.total + page_size - 1) // page_size)
        if page_number > last_page:
            page_number = last_page
            continue
        print(format_page(page))
        while True:
            choice = input("n 下一页 / p 上一页 / 0 返回：").strip().lower()
            if choice == "0":
                return
            if choice == "q":
                raise InputCancelled()
            if choice == "n" and page_number < last_page:
                page_number += 1
                break
            if choice == "p" and page_number > 1:
                page_number -= 1
                break
            print("当前选择不可用，请重试。")
