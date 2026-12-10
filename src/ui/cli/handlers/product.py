"""产品、销售、权益与订单相关的 CLI 交互接口；门禁登记仍为占位。"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal
from typing import TYPE_CHECKING

from src.models.contracts import (
    Actor,
    DateWindow,
    DurationGymCardProductTerms,
    GiftRuleRevisionInput,
    GymCardProductTerms,
    GymCardProductView,
    GymCardQuery,
    GymCardSaleInput,
    LessonPackageGiftRuleInput,
    LessonPackageGiftRuleQuery,
    LessonPackageProductTerms,
    LessonPackageQuery,
    LessonPackageSaleInput,
    MAX_GIFT_REWARD_QUANTITY,
    NamedQuery,
    Role,
    SaleOrderQuery,
    VisitGymCardProductTerms,
)
from src.ui.cli import formatters, prompts

# 赠卡规则输入的上限与服务层校验相同：奖励数量用合同模型里 MAX_GIFT_REWARD_QUANTITY
# 定的业务上限，编号列是有符号 BIGINT。
# 在提示处就拦下越界值，不会等到确认之后才被服务层拒绝、整张表单重填。
_GIFT_ID_MAX = 2**63 - 1

if TYPE_CHECKING:
    from src.logic.access_logic import AccessLogic
    from src.logic.entitlement_logic import EntitlementLogic
    from src.logic.product_logic import ProductLogic
    from src.logic.sales_logic import SalesLogic

_METHOD_LABELS = {"cash": "现金", "card": "刷卡", "transfer": "转账"}


def _payment_method_choice() -> str:
    """选择收款方式并返回存储值；q 取消。"""
    choice = prompts.prompt_int(
        "收款方式（1 现金 / 2 刷卡 / 3 转账，q 取消）：", minimum=1, maximum=3
    )
    return ("cash", "card", "transfer")[choice - 1]


def _optional_id(label: str) -> int | None:
    """采集可空的整数编号；留空表示不按该字段筛选。"""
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


def _positive_int_or_none(label: str) -> int | None:
    """采集可空的正整数；留空表示不限，非法输入重试。"""
    while True:
        raw = prompts.prompt_optional_text(label)
        if raw is None:
            return None
        if raw.isascii() and raw.isdecimal() and int(raw) >= 1:
            return int(raw)
        print("请输入正整数，或留空表示不限。")


class ProductHandler:
    """收集输入、确认操作、调用 Logic 用例并展示结果。

    get_actor 每次取得当前身份；不接收数据库会话，不实现业务规则。
    各操作返回 None 表示交互完成；门禁登记入口仍为占位。
    """

    def __init__(
        self,
        product_logic: ProductLogic,
        sales_logic: SalesLogic,
        entitlement_logic: EntitlementLogic,
        access_logic: AccessLogic,
        get_actor: Callable[[], Actor],
        *,
        timezone_name: str,
    ) -> None:
        """接收产品、销售、权益与门禁用例、身份回调及门店时区。"""
        self._product_logic = product_logic
        self._sales_logic = sales_logic
        self._entitlement_logic = entitlement_logic
        self._access_logic = access_logic
        self._get_actor = get_actor
        self._timezone_name = timezone_name

    @property
    def current_role(self) -> Role:
        """取得当前菜单角色，业务权限由服务复核。"""
        return self._get_actor().role

    # ---------------- 产品管理 ----------------

    @staticmethod
    def _product_kind_choice() -> int:
        """选择产品种类：1 期限卡 / 2 次卡 / 3 私教课包；q 取消。"""
        return prompts.prompt_int(
            "产品类型（1 期限卡 / 2 次卡 / 3 私教课包，q 取消）：", minimum=1, maximum=3,
        )

    def _collect_gym_card_terms(self, kind: int) -> GymCardProductTerms:
        """按期限卡或次卡采集完整条款；不采集赠送开关，创建默认开启。"""
        name = prompts.prompt_text("产品名称（q 取消）：")
        price = prompts.prompt_decimal("价格（元，q 取消）：", minimum=Decimal("0.01"))
        if kind == 1:
            policy_choice = prompts.prompt_int(
                "生效策略（1 立即生效 / 2 接续现有期限卡，q 取消）：", minimum=1, maximum=2,
            )
            return DurationGymCardProductTerms(
                kind="duration", name=name, price=price,
                valid_days=prompts.prompt_int("有效天数（q 取消）：", minimum=1),
                start_policy=("immediate", "append")[policy_choice - 1],
            )
        return VisitGymCardProductTerms(
            kind="visit", name=name, price=price,
            total_entries=prompts.prompt_int("总入场次数（q 取消）：", minimum=1),
        )

    def _collect_lesson_package_terms(self) -> LessonPackageProductTerms:
        """采集私教课包条款；有效天数留空表示不限期。"""
        name = prompts.prompt_text("产品名称（q 取消）：")
        price = prompts.prompt_decimal("价格（元，q 取消）：", minimum=Decimal("0.01"))
        lesson_credits = prompts.prompt_int("课节数（q 取消）：", minimum=1)
        valid_days = _positive_int_or_none(
            "有效天数（正整数，留空表示不限期，q 取消）："
        )
        return LessonPackageProductTerms(
            name=name, price=price, lesson_credits=lesson_credits, valid_days=valid_days,
        )

    def _gym_card_terms_of(self, view: GymCardProductView) -> GymCardProductTerms:
        """按现有卡产品的种类采集同种完整条款；种类本身不可修改。"""
        if view.kind == "duration":
            return self._collect_gym_card_terms(1)
        return self._collect_gym_card_terms(2)

    def create_product(self) -> None:
        """管理员创建产品；期限卡的赠送开关默认开启，由表默认值承担。"""
        actor = self._get_actor()
        kind = self._product_kind_choice()
        if kind in (1, 2):
            terms = self._collect_gym_card_terms(kind)
            if kind == 1:
                print("赠送开关默认开启，可在产品启停中调整。")
        else:
            terms = self._collect_lesson_package_terms()
        if not prompts.prompt_confirm("确认创建产品？"):
            return
        if kind in (1, 2):
            view = self._product_logic.create_gym_card_product(actor, terms)
        else:
            view = self._product_logic.create_lesson_package_product(actor, terms)
        print(formatters.format_product(view, timezone_name=self._timezone_name))

    def update_product(self) -> None:
        """管理员修改产品条款：先展示当前值，再采集同种完整条款。"""
        actor = self._get_actor()
        kind = self._product_kind_choice()
        product_id = prompts.prompt_int("产品编号（q 取消）：", minimum=1)
        if kind in (1, 2):
            current = self._product_logic.get_gym_card_product(actor, product_id)
        else:
            current = self._product_logic.get_lesson_package_product(actor, product_id)
        print(formatters.format_product(current, timezone_name=self._timezone_name))
        if not prompts.prompt_confirm("按当前条款修改？"):
            return
        if kind in (1, 2):
            terms = self._gym_card_terms_of(current)
            view = self._product_logic.update_gym_card_product(actor, product_id, terms)
        else:
            terms = self._collect_lesson_package_terms()
            view = self._product_logic.update_lesson_package_product(actor, product_id, terms)
        print(formatters.format_product(view, timezone_name=self._timezone_name))

    def get_product(self) -> None:
        """前台或管理员按种类与编号查看产品详情。"""
        actor = self._get_actor()
        kind = prompts.prompt_int(
            "产品类型（1 健身房卡 / 2 私教课包，q 取消）：", minimum=1, maximum=2,
        )
        product_id = prompts.prompt_int("产品编号（q 取消）：", minimum=1)
        if kind == 1:
            view = self._product_logic.get_gym_card_product(actor, product_id)
        else:
            view = self._product_logic.get_lesson_package_product(actor, product_id)
        print(formatters.format_product(view, timezone_name=self._timezone_name))

    def list_products(self) -> None:
        """按种类与名称关键词分页浏览产品；前台只看在售产品（服务收口）。"""
        from src.ui.cli.menus import browse_pages

        actor = self._get_actor()
        kind = prompts.prompt_int(
            "产品类型（1 健身房卡 / 2 私教课包，q 取消）：", minimum=1, maximum=2,
        )
        keyword = prompts.prompt_optional_text("名称关键词（留空表示全部）：") or ""
        if kind == 1:
            browse_pages(
                lambda paging: self._product_logic.list_gym_card_products(
                    actor, NamedQuery(keyword=keyword, paging=paging),
                ),
                lambda page: formatters.format_products(
                    page, timezone_name=self._timezone_name,
                ),
            )
        else:
            browse_pages(
                lambda paging: self._product_logic.list_lesson_package_products(
                    actor, NamedQuery(keyword=keyword, paging=paging),
                ),
                lambda page: formatters.format_products(
                    page, timezone_name=self._timezone_name,
                ),
            )

    def set_product_active(self) -> None:
        """管理员变更产品销售状态；查到的产品是期限卡时另可改赠送状态，课包只有销售状态。

        销售状态与赠送状态是两次独立的事务，各自提交：销售状态变更提交
        并展示后才询问赠送状态；赠送状态变更失败或跳过不影响已提交的
        销售状态。
        是否询问赠送状态按查到的产品种类判断，不按入口选择的种类。
        """
        actor = self._get_actor()
        print("销售状态对三类产品都开放；赠送开关只对期限卡开放，是否询问以查到的产品种类为准。")
        kind = self._product_kind_choice()
        product_id = prompts.prompt_int("产品编号（q 取消）：", minimum=1)
        if kind in (1, 2):
            current = self._product_logic.get_gym_card_product(actor, product_id)
        else:
            current = self._product_logic.get_lesson_package_product(actor, product_id)
        print(formatters.format_product(current, timezone_name=self._timezone_name))
        sale_choice = prompts.prompt_int(
            "销售状态（1 可销售 / 2 停售，q 取消）：", minimum=1, maximum=2,
        )
        if not prompts.prompt_confirm("确认变更销售状态？"):
            return
        if kind in (1, 2):
            view = self._product_logic.set_gym_card_product_sale_enabled(
                actor, product_id, sale_choice == 1,
            )
        else:
            view = self._product_logic.set_lesson_package_product_sale_enabled(
                actor, product_id, sale_choice == 1,
            )
        print(formatters.format_product(view, timezone_name=self._timezone_name))
        if kind == 3 or current.kind != "duration":
            return
        print("销售状态已单独提交；赠送状态可以跳过，或稍后在同一入口调整。")
        gift_choice = prompts.prompt_int(
            "赠送状态（1 允许赠送 / 2 停止赠送 / 0 跳过，q 取消）：",
            minimum=0, maximum=2,
        )
        if gift_choice == 0:
            return
        if not prompts.prompt_confirm("确认变更赠送状态？"):
            return
        view = self._product_logic.set_gym_card_product_gift_enabled(
            actor, product_id, gift_choice == 1,
        )
        print(formatters.format_product(view, timezone_name=self._timezone_name))

    # ---------------- 权益查询与作废 ----------------

    def _member_id_for_query(self) -> int:
        """会员角色固定查本人；前台与管理员输入会员编号。"""
        actor = self._get_actor()
        if actor.role == "member":
            member_id = actor.member_id
            print(f"查询本人会员（编号 {member_id}）。")
            return member_id
        return prompts.prompt_member_id()

    def list_cards(self) -> None:
        """按会员与筛选条件分页浏览健身房卡；筛选全部可跳过。"""
        from src.ui.cli.menus import browse_pages

        actor = self._get_actor()
        member_id = self._member_id_for_query()
        kind = (None, "duration", "visit")[prompts.prompt_int(
            "卡类型（0 全部 / 1 期限卡 / 2 次卡，q 取消）：", minimum=0, maximum=2,
        )]
        status = (None, "active", "void")[prompts.prompt_int(
            "卡状态（0 全部 / 1 有效 / 2 已作废，q 取消）：", minimum=0, maximum=2,
        )]
        origin_kind = (None, "purchase", "gift")[prompts.prompt_int(
            "来源（0 全部 / 1 购买 / 2 赠送，q 取消）：", minimum=0, maximum=2,
        )]
        valid_on = (
            prompts.prompt_date("查询该天生效的卡（YYYY-MM-DD，q 取消）：")
            if prompts.prompt_confirm("按有效日期筛选？") else None
        )
        expires_before = (
            prompts.prompt_date("到期日早于（YYYY-MM-DD，q 取消）：")
            if prompts.prompt_confirm("只看到期日早于某天的卡？") else None
        )
        query = GymCardQuery(
            member_id=member_id, kind=kind, status=status, origin_kind=origin_kind,
            valid_on=valid_on, expires_before=expires_before,
        )
        browse_pages(
            lambda paging: self._entitlement_logic.list_gym_cards(
                actor, replace(query, paging=paging),
            ),
            lambda page: formatters.format_gym_cards(
                page, timezone_name=self._timezone_name,
            ),
        )

    def get_card(self) -> None:
        """按编号查看健身房卡详情。"""
        actor = self._get_actor()
        card_id = prompts.prompt_int("卡编号（q 取消）：", minimum=1)
        view = self._entitlement_logic.get_gym_card(actor, card_id)
        print(formatters.format_gym_card(view, timezone_name=self._timezone_name))

    def list_packages(self) -> None:
        """按会员与筛选条件分页浏览课包余额；筛选全部可跳过。"""
        from src.ui.cli.menus import browse_pages

        actor = self._get_actor()
        member_id = self._member_id_for_query()
        status = (None, "active", "void")[prompts.prompt_int(
            "课包状态（0 全部 / 1 有效 / 2 已作废，q 取消）：", minimum=0, maximum=2,
        )]
        valid_on = (
            prompts.prompt_date("查询该天生效的课包（YYYY-MM-DD，q 取消）：")
            if prompts.prompt_confirm("按有效日期筛选？") else None
        )
        expires_before = (
            prompts.prompt_date("到期日早于（YYYY-MM-DD，q 取消）：")
            if prompts.prompt_confirm("只看到期日早于某天的课包？") else None
        )
        available_lessons_at_most = (
            prompts.prompt_int("可用课节不超过（q 取消）：", minimum=0)
            if prompts.prompt_confirm("按可用课节上限筛选？") else None
        )
        query = LessonPackageQuery(
            member_id=member_id, status=status, valid_on=valid_on,
            expires_before=expires_before,
            available_lessons_at_most=available_lessons_at_most,
        )
        browse_pages(
            lambda paging: self._entitlement_logic.list_lesson_packages(
                actor, replace(query, paging=paging),
            ),
            lambda page: formatters.format_lesson_packages(
                page, timezone_name=self._timezone_name,
            ),
        )

    def get_package(self) -> None:
        """按编号查看课包详情，含销售来源与四值余额。"""
        actor = self._get_actor()
        package_id = prompts.prompt_int("课包编号（q 取消）：", minimum=1)
        view = self._entitlement_logic.get_lesson_package(actor, package_id)
        print(formatters.format_lesson_package(view, timezone_name=self._timezone_name))

    def show_membership(self) -> None:
        """查询会员在业务日期的入场资格；日期留空由服务取门店当天。"""
        actor = self._get_actor()
        member_id = self._member_id_for_query()
        business_date = (
            prompts.prompt_date("业务日期（YYYY-MM-DD，q 取消）：")
            if prompts.prompt_confirm("指定业务日期？") else None
        )
        view = self._entitlement_logic.get_gym_membership(
            actor, member_id, business_date,
        )
        print(formatters.format_gym_membership(view, timezone_name=self._timezone_name))

    def void_card(self) -> None:
        """管理员作废健身房卡：先展示当前卡，确认后永久作废并展示结果。"""
        actor = self._get_actor()
        card_id = prompts.prompt_int("卡编号（q 取消）：", minimum=1)
        current = self._entitlement_logic.get_gym_card(actor, card_id)
        print(formatters.format_gym_card(current, timezone_name=self._timezone_name))
        if not prompts.prompt_confirm("确认永久作废？作废后不可恢复。"):
            return
        view = self._entitlement_logic.void_gym_card(actor, card_id)
        print(formatters.format_gym_card(view, timezone_name=self._timezone_name))

    def void_package(self) -> None:
        """管理员作废课包：先展示占用，确认后作废；有占用或开放预约时被拒绝。"""
        actor = self._get_actor()
        package_id = prompts.prompt_int("课包编号（q 取消）：", minimum=1)
        current = self._entitlement_logic.get_lesson_package(actor, package_id)
        print(formatters.format_lesson_package(current, timezone_name=self._timezone_name))
        if not prompts.prompt_confirm("确认永久作废？作废后不可恢复。"):
            return
        view = self._entitlement_logic.void_lesson_package(actor, package_id)
        print(formatters.format_lesson_package(view, timezone_name=self._timezone_name))

    # ---------------- 订单查询 ----------------

    def get_sale_order(self) -> None:
        """按编号查看订单详情；会员越权由服务按记录不存在处理。"""
        actor = self._get_actor()
        order_id = prompts.prompt_int("订单编号（q 取消）：", minimum=1)
        detail = self._sales_logic.get_sale_order(actor, order_id)
        print(formatters.format_sale_order_detail(
            detail, timezone_name=self._timezone_name,
        ))

    def list_sale_orders(self) -> None:
        """按会员、类型、操作员与销售时间窗分页浏览订单。"""
        from src.ui.cli.menus import browse_pages

        actor = self._get_actor()
        if actor.role == "member":
            member_id = actor.member_id
            print(f"查询本人会员（编号 {member_id}）的订单。")
        else:
            member_id = _optional_id("会员编号（留空表示全部，q 取消）：")
        kind = (None, "gym_card", "lesson_package")[prompts.prompt_int(
            "订单类型（0 全部 / 1 健身房卡 / 2 私教课包，q 取消）：", minimum=0, maximum=2,
        )]
        operator_id = _optional_id("操作员编号（留空表示全部，q 取消）：")
        window = None
        if prompts.prompt_confirm("限定销售时间范围？"):
            window = DateWindow(
                start=prompts.prompt_datetime(
                    "开始时刻（含，YYYY-MM-DD HH:MM，q 取消）：",
                    timezone_name=self._timezone_name,
                ),
                end=prompts.prompt_datetime(
                    "结束时刻（不含，YYYY-MM-DD HH:MM，q 取消）：",
                    timezone_name=self._timezone_name,
                ),
            )
        query = SaleOrderQuery(
            member_id=member_id, kind=kind, operator_id=operator_id, window=window,
        )
        browse_pages(
            lambda paging: self._sales_logic.list_sale_orders(
                actor, replace(query, paging=paging),
            ),
            lambda page: formatters.format_sale_orders(
                page, timezone_name=self._timezone_name,
            ),
        )

    def sell_product(self) -> None:
        """组织销售的交互步骤。

        只采集会员、产品和收款方式；确认时说明自动接续，不让用户指定生效日。
        请求编号在确认后生成并打印，提交结果未知时用户凭它到核实入口查询。"""
        actor = self._get_actor()
        kind = prompts.prompt_int("销售种类（1 健身房卡 / 2 私教课包，q 取消）：", minimum=1, maximum=2)
        member_id = prompts.prompt_member_id()
        product_id = prompts.prompt_int("产品编号（q 取消）：", minimum=1)
        method = _payment_method_choice()
        kind_label = "健身房卡" if kind == 1 else "私教课包"
        print(
            f"将销售{kind_label}：会员编号 {member_id}；产品编号 {product_id}；"
            f"收款方式：{formatters.escape_text(_METHOD_LABELS[method])}。"
        )
        print("期限卡将自动接续在现有卡之后或当天生效，无需指定生效日；赠卡（如适用）同时生成。")
        if not prompts.prompt_confirm("确认销售？"):
            return
        request_id = str(uuid.uuid4())
        print(f"请求编号：{request_id}")
        if kind == 1:
            result = self._sales_logic.sell_gym_card(
                actor,
                GymCardSaleInput(
                    member_id=member_id, gym_card_product_id=product_id, method=method,
                ),
                request_id,
            )
            print(formatters.format_gym_card_sale_result(
                result, timezone_name=self._timezone_name,
            ))
        else:
            result = self._sales_logic.sell_lesson_package(
                actor,
                LessonPackageSaleInput(
                    member_id=member_id, lesson_package_product_id=product_id, method=method,
                ),
                request_id,
            )
            print(formatters.format_lesson_package_sale_result(
                result, timezone_name=self._timezone_name,
            ))

    def get_sale_by_request(self) -> None:
        """组织按请求编号核实销售结果的交互步骤。

        核实不产生新销售；类型选错时服务返回「该请求编号对应其他操作」，按提示换类型即可。"""
        actor = self._get_actor()
        kind = prompts.prompt_int("销售种类（1 健身房卡 / 2 私教课包，q 取消）：", minimum=1, maximum=2)
        request_id = prompts.prompt_text("请求编号（q 取消）：")
        if kind == 1:
            result = self._sales_logic.get_gym_card_sale_by_request(actor, request_id)
            print(formatters.format_gym_card_sale_result(
                result, timezone_name=self._timezone_name,
            ))
        else:
            result = self._sales_logic.get_lesson_package_sale_by_request(actor, request_id)
            print(formatters.format_lesson_package_sale_result(
                result, timezone_name=self._timezone_name,
            ))

    def check_entry(self) -> None:
        """先查今日入场；已有记录显示可重复入场，否则展示今日有效卡供选择。"""
        raise NotImplementedError("ProductHandler.check_entry 尚未实现")

    def register_entry(self) -> None:
        """确认会员与卡后生成请求编号，调用门禁登记入场并展示当日首次入场结果。"""
        raise NotImplementedError("ProductHandler.register_entry 尚未实现")

    def get_entry_by_request(self) -> None:
        """用保留的请求编号核实入场结果，显示记录原日期，不把核实当成新入场。"""
        raise NotImplementedError("ProductHandler.get_entry_by_request 尚未实现")

    # ---------------- 赠卡规则 ----------------

    def list_gift_rules(self) -> None:
        """按触发课包产品筛选，分页展示赠卡规则的现行与历史版本。"""
        from src.ui.cli.menus import browse_pages

        actor = self._get_actor()
        trigger_id = prompts.prompt_int(
            "触发课包产品编号（0 表示全部，q 取消）：", minimum=0, maximum=_GIFT_ID_MAX
        )
        browse_pages(
            lambda paging: self._product_logic.list_gift_rules(
                actor,
                LessonPackageGiftRuleQuery(
                    trigger_product_id=trigger_id or None, paging=paging
                ),
            ),
            lambda page: formatters.format_gift_rules(
                page, timezone_name=self._timezone_name
            ),
        )

    def create_gift_rule(self) -> None:
        """收集触发课包、奖励期限卡、数量与激活策略，确认后创建版本 1。"""
        actor = self._get_actor()
        trigger_id = prompts.prompt_int(
            "触发课包产品编号（q 取消）：", minimum=1, maximum=_GIFT_ID_MAX
        )
        reward_id = prompts.prompt_int(
            "奖励期限卡产品编号（q 取消）：", minimum=1, maximum=_GIFT_ID_MAX
        )
        policy_choice = prompts.prompt_int(
            "激活策略（1 立即生效赠一张 / 2 顺序接续可多张，q 取消）：", minimum=1, maximum=2
        )
        if policy_choice == 1:
            activation_policy = "immediate"
            quantity = 1
            policy_label = "立即生效"
        else:
            activation_policy = "append"
            quantity = prompts.prompt_int(
                "奖励数量（q 取消）：", minimum=1, maximum=MAX_GIFT_REWARD_QUANTITY
            )
            policy_label = "顺序接续"
        print(
            f"将创建赠卡规则：\n"
            f"触发课包产品：{trigger_id}；奖励期限卡产品：{reward_id}；"
            f"数量：{quantity}；激活策略：{policy_label}；版本：1；创建后立即启用。"
        )
        if not prompts.prompt_confirm("确认创建？"):
            return
        view = self._product_logic.create_gift_rule(
            actor,
            LessonPackageGiftRuleInput(
                trigger_product_id=trigger_id,
                reward_gym_card_product_id=reward_id,
                reward_quantity=quantity,
                activation_policy=activation_policy,
            ),
        )
        print(formatters.format_gift_rule(view, timezone_name=self._timezone_name))

    def replace_gift_rule(self) -> None:
        """输入原规则编号，展示当前版本，收集新奖励条款后确认替换。"""
        actor = self._get_actor()
        rule_id = prompts.prompt_int(
            "原规则编号（q 取消）：", minimum=1, maximum=_GIFT_ID_MAX
        )
        current = self._product_logic.get_gift_rule(actor, rule_id)
        print(formatters.format_gift_rule(current, timezone_name=self._timezone_name))
        reward_id = prompts.prompt_int(
            "新版本的奖励期限卡产品编号（q 取消）：", minimum=1, maximum=_GIFT_ID_MAX
        )
        policy_choice = prompts.prompt_int(
            "激活策略（1 立即生效赠一张 / 2 顺序接续可多张，q 取消）：", minimum=1, maximum=2
        )
        if policy_choice == 1:
            activation_policy = "immediate"
            quantity = 1
        else:
            activation_policy = "append"
            quantity = prompts.prompt_int(
                "奖励数量（q 取消）：", minimum=1, maximum=MAX_GIFT_REWARD_QUANTITY
            )
        if not prompts.prompt_confirm(
            f"原版本 {current.version} 将停用，新版本 {current.version + 1} "
            f"将按原启用状态创建；确认替换？"
        ):
            return
        view = self._product_logic.replace_gift_rule(
            actor,
            rule_id,
            GiftRuleRevisionInput(
                reward_gym_card_product_id=reward_id,
                reward_quantity=quantity,
                activation_policy=activation_policy,
            ),
        )
        print(formatters.format_gift_rule(view, timezone_name=self._timezone_name))

    def set_gift_rule_active(self) -> None:
        """展示目标规则，选择启用或停用并确认后提交。"""
        actor = self._get_actor()
        rule_id = prompts.prompt_int(
            "规则编号（q 取消）：", minimum=1, maximum=_GIFT_ID_MAX
        )
        current = self._product_logic.get_gift_rule(actor, rule_id)
        print(formatters.format_gift_rule(current, timezone_name=self._timezone_name))
        choice = prompts.prompt_int("操作（1 启用 / 2 停用，q 取消）：", minimum=1, maximum=2)
        if choice == 1:
            if not prompts.prompt_confirm("确认启用该赠卡规则？"):
                return
        else:
            if not prompts.prompt_confirm(
                "停用只改规则状态，已有的赠送不变；确认停用？"
            ):
                return
        view = self._product_logic.set_gift_rule_active(actor, rule_id, choice == 1)
        print(formatters.format_gift_rule(view, timezone_name=self._timezone_name))
