"""销售、按请求核实与门禁入场的命令行交互：输入采集、确认、请求编号生成与结果展示。

Logic 用 Mock 替身；格式化断言检查关键行文案。取消经 InputCancelled
传播回菜单，异常处理由 app.invoke_action 负责，这里只验证透传。
"""

from __future__ import annotations

import contextlib
import io
import unittest
from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import Mock, patch

from src.errors.business import (
    ConflictError,
    InputCancelled,
    InvalidInputError,
    InvalidState,
    NotFoundError,
)
from src.logging import Operation
from src.models.contracts import (
    Actor,
    BookingEntryAuthorization,
    BookingEntrySourceInput,
    DurationGymCardEntryAuthorization,
    DurationGymCardEntrySourceInput,
    DurationGymCardProductTerms,
    DurationGymCardProductView,
    DurationGymCardView,
    EntryInput,
    EntryView,
    GiftGrantView,
    GymCardSaleResultView,
    GymMembershipView,
    LessonPackageProductTerms,
    LessonPackageProductView,
    LessonPackageSaleResultView,
    LessonPackageView,
    Page,
    PageRequest,
    PaymentView,
    PurchasedGymCardOriginView,
    SaleItemView,
    SaleOrderDetailView,
    SaleOrderView,
    VisitGymCardEntryAuthorization,
    VisitGymCardEntrySourceInput,
    VisitGymCardProductTerms,
    VisitGymCardProductView,
    VisitGymCardView,
)
from src.ui.cli.handlers.product import ProductHandler
from src.ui.cli.menus import product_menu

REQUEST_ID = "6f1c1c2a-8f8f-4f6a-9d2b-2a7f4c0f5e11"
NOW = datetime(2026, 12, 8, 3, 0, 0, tzinfo=timezone.utc)


def _actor(role="receptionist"):
    return Actor(account_id=10, role=role, member_id=None, coach_id=None)


def _member_actor(member_id=7):
    return Actor(account_id=11, role="member", member_id=member_id, coach_id=None)


def _payment(order_id, amount="1999.00"):
    return PaymentView(
        id=600, sale_order_id=order_id, member_id=7, member_name="张三",
        amount=Decimal(amount), method="cash", paid_at=NOW, operator_id=10,
        operator_name="前台一号",
    )


def _order(order_id, kind, amount="1999.00"):
    return SaleOrderView(
        id=order_id, member_id=7, kind=kind,
        total_amount=Decimal(amount), sold_at=NOW, operator_id=10,
    )


def _item(order_id, kind, name, product_id, amount="1999.00"):
    return SaleItemView(
        id=500, sale_order_id=order_id, kind=kind, product_id=product_id,
        product_name=name, quantity=1,
        unit_price=Decimal(amount), line_amount=Decimal(amount),
    )


def _purchased_duration_card(name="年卡"):
    return DurationGymCardView(
        kind="duration", id=800, member_id=7, product_id=1, name=name,
        valid_days=365, start_policy="append", valid_from=date(2026, 12, 8),
        valid_until=date(2027, 12, 8), status="active",
        origin=PurchasedGymCardOriginView(sale_order_id=900, sale_item_id=500),
        created_at=NOW, updated_at=NOW,
    )


def _gym_card_result(order_id=900, card=None):
    return GymCardSaleResultView(
        order=_order(order_id, "gym_card"),
        item=_item(order_id, "gym_card", "年卡", 1),
        payment=_payment(order_id),
        card=card or _purchased_duration_card(),
    )


def _lesson_package(order_id=901):
    return LessonPackageView(
        id=810, member_id=7, product_id=4, sale_order_id=order_id, sale_item_id=501,
        name="私教课包10节", total_lessons=10, remaining_lessons=10, reserved_lessons=0,
        valid_from=date(2026, 12, 8), valid_until=date(2027, 6, 8), status="active",
        created_at=NOW, updated_at=NOW,
    )


def _lesson_package_result(order_id=901, grants=(), cards=()):
    return LessonPackageSaleResultView(
        order=_order(order_id, "lesson_package", "3000.00"),
        item=_item(order_id, "lesson_package", "私教课包10节", 4, "3000.00"),
        payment=_payment(order_id, "3000.00"),
        package=_lesson_package(order_id),
        gift_grants=grants,
        gifted_cards=cards,
    )


def _gift_card(card_id=801, order_id=901):
    return DurationGymCardView(
        kind="duration", id=card_id, member_id=7, product_id=8, name="赠卡",
        valid_days=30, start_policy="append", valid_from=date(2027, 12, 8),
        valid_until=date(2028, 1, 7), status="active",
        origin=PurchasedGymCardOriginView(sale_order_id=order_id, sale_item_id=501),
        created_at=NOW, updated_at=NOW,
    )


def _duration_product(product_id=1, name="年卡", is_sale_enabled=True, is_gift_enabled=True):
    return DurationGymCardProductView(
        kind="duration", id=product_id,
        terms=DurationGymCardProductTerms(
            kind="duration", name=name, price=Decimal("1999.00"),
            valid_days=365, start_policy="append",
        ),
        is_sale_enabled=is_sale_enabled, is_gift_enabled=is_gift_enabled,
        created_at=NOW, updated_at=NOW,
    )


def _visit_product(product_id=2, name="次卡"):
    return VisitGymCardProductView(
        kind="visit", id=product_id,
        terms=VisitGymCardProductTerms(
            kind="visit", name=name, price=Decimal("50.00"), total_entries=20,
        ),
        is_sale_enabled=True, created_at=NOW, updated_at=NOW,
    )


def _package_product(product_id=4, name="私教课包10节", valid_days=180, is_sale_enabled=True):
    return LessonPackageProductView(
        id=product_id,
        terms=LessonPackageProductTerms(
            name=name, price=Decimal("3000.00"), lesson_credits=10, valid_days=valid_days,
        ),
        is_sale_enabled=is_sale_enabled, created_at=NOW, updated_at=NOW,
    )


def _void_duration_card():
    return DurationGymCardView(
        kind="duration", id=800, member_id=7, product_id=1, name="年卡",
        valid_days=365, start_policy="append", valid_from=date(2026, 12, 8),
        valid_until=date(2027, 12, 8), status="void",
        origin=PurchasedGymCardOriginView(sale_order_id=900, sale_item_id=500),
        created_at=NOW, updated_at=NOW,
    )


def _active_visit_card(card_id=810, remaining=3, name="30次卡"):
    return VisitGymCardView(
        kind="visit", id=card_id, member_id=7, product_id=2, name=name,
        total_entries=30, remaining_entries=remaining, status="active",
        origin=PurchasedGymCardOriginView(sale_order_id=903, sale_item_id=503),
        created_at=NOW, updated_at=NOW,
    )


def _entry_view(entry_id=300, kind="duration_gym_card"):
    if kind == "duration_gym_card":
        authorization = DurationGymCardEntryAuthorization(
            kind=kind, entry_id=entry_id, member_id=7,
            business_date=date(2026, 12, 8), gym_card_id=800, authorized_at=NOW,
        )
    elif kind == "visit_gym_card":
        authorization = VisitGymCardEntryAuthorization(
            kind=kind, entry_id=entry_id, member_id=7,
            business_date=date(2026, 12, 8), gym_card_id=810,
            remaining_entries=9, authorized_at=NOW,
        )
    else:
        authorization = BookingEntryAuthorization(
            kind=kind, entry_id=entry_id, member_id=7,
            business_date=date(2026, 12, 8), booking_id=700, authorized_at=NOW,
        )
    return EntryView(
        id=entry_id, member_id=7, authorization=authorization,
        business_date=date(2026, 12, 8), entered_at=NOW, operator_id=10,
    )


class ProductCliTestBase(unittest.TestCase):
    def setUp(self):
        self.product_logic = Mock()
        self.sales_logic = Mock()
        self.entitlement_logic = Mock()
        self.access_logic = Mock()
        self.logic = self.sales_logic
        self.actor = _actor()
        self.handler = ProductHandler(
            self.product_logic, self.sales_logic, self.entitlement_logic,
            self.access_logic, lambda: self.actor, timezone_name="Asia/Shanghai",
        )

    def _input(self, values):
        patcher = patch("builtins.input", side_effect=values)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _run(self, action):
        """运行处理器动作并返回捕获的标准输出文本。"""
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            action()
        return buffer.getvalue()


class SellProductCliTest(ProductCliTestBase):
    def test_sells_gym_card_with_generated_request_id(self):
        self.logic.sell_gym_card.return_value = _gym_card_result()
        self._input(["1", "7", "1", "1", "y"])

        output = self._run(self.handler.sell_product)

        args, _ = self.logic.sell_gym_card.call_args
        self.assertIs(args[0], self.actor)
        self.assertEqual(args[1].member_id, 7)
        self.assertEqual(args[1].gym_card_product_id, 1)
        self.assertEqual(args[1].method, "cash")
        self.assertRegex(
            args[2], r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
        )
        self.assertIn("请求编号：", output)
        self.assertIn(args[2], output)
        self.assertIn("订单编号", output)
        self.assertIn("本单购买", output)

    def test_sells_lesson_package_with_card_payment(self):
        self.logic.sell_lesson_package.return_value = _lesson_package_result()
        self._input(["2", "7", "4", "2", "y"])

        output = self._run(self.handler.sell_product)

        args, _ = self.logic.sell_lesson_package.call_args
        self.assertEqual(args[1].lesson_package_product_id, 4)
        self.assertEqual(args[1].method, "card")
        self.assertIn("课时数", output)

    def test_declined_confirmation_does_not_call_logic(self):
        self._input(["1", "7", "1", "1", "n"])

        output = self._run(self.handler.sell_product)

        self.logic.sell_gym_card.assert_not_called()
        self.assertNotIn("请求编号：", output)
        self.assertIn("自动接续", output)

    def test_cancel_at_kind_returns_to_menu(self):
        self._input(["q"])
        with self.assertRaises(InputCancelled):
            self.handler.sell_product()
        self.logic.sell_gym_card.assert_not_called()

    def test_visit_card_result_renders_remaining_entries(self):
        card = VisitGymCardView(
            kind="visit", id=802, member_id=7, product_id=2, name="次卡",
            total_entries=20, remaining_entries=20, status="active",
            origin=PurchasedGymCardOriginView(sale_order_id=902, sale_item_id=502),
            created_at=NOW, updated_at=NOW,
        )
        self.logic.sell_gym_card.return_value = _gym_card_result(order_id=902, card=card)
        self._input(["1", "7", "2", "3", "y"])

        output = self._run(self.handler.sell_product)

        self.assertIn("剩余次数", output)
        self.assertIn("20/20", output)
        self.assertEqual(self.logic.sell_gym_card.call_args.args[1].method, "transfer")


class GetSaleByRequestCliTest(ProductCliTestBase):
    def test_verifies_gym_card_sale_by_request(self):
        self.logic.get_gym_card_sale_by_request.return_value = _gym_card_result()
        self._input(["1", REQUEST_ID])

        output = self._run(self.handler.get_sale_by_request)

        args, _ = self.logic.get_gym_card_sale_by_request.call_args
        self.assertIs(args[0], self.actor)
        self.assertEqual(args[1], REQUEST_ID)
        self.assertIn("订单编号", output)

    def test_verifies_lesson_package_sale_by_request(self):
        grant = GiftGrantView(
            id=300, member_id=7, trigger_sale_order_id=901, trigger_sale_item_id=501,
            gift_rule_id=11, sequence=1, gym_card_id=801, granted_at=NOW,
        )
        self.logic.get_lesson_package_sale_by_request.return_value = _lesson_package_result(
            grants=(grant,), cards=(_gift_card(),),
        )
        self._input(["2", REQUEST_ID])

        output = self._run(self.handler.get_sale_by_request)

        self.assertEqual(
            self.logic.get_lesson_package_sale_by_request.call_args.args[1], REQUEST_ID,
        )
        self.assertIn("赠卡来源", output)
        self.assertIn("课包赠送", output)
        self.assertIn("赠卡1", output)

    def test_empty_request_id_reprompts_until_valid(self):
        self.logic.get_gym_card_sale_by_request.return_value = _gym_card_result()
        self._input(["1", "", "  ", REQUEST_ID])

        output = self._run(self.handler.get_sale_by_request)

        self.assertEqual(
            self.logic.get_gym_card_sale_by_request.call_args.args[1], REQUEST_ID,
        )

    def test_mismatched_kind_propagates_service_conflict(self):
        self.logic.get_gym_card_sale_by_request.side_effect = ConflictError(
            "该请求编号对应其他操作"
        )
        self._input(["1", REQUEST_ID])
        with self.assertRaises(ConflictError):
            self.handler.get_sale_by_request()


class ProductCreateCliTest(ProductCliTestBase):
    def test_creates_duration_product_with_gift_hint(self):
        self.product_logic.create_gym_card_product.return_value = _duration_product()
        self._input(["1", "年卡", "365", "1", "365", "y"])

        output = self._run(self.handler.create_product)

        args, _ = self.product_logic.create_gym_card_product.call_args
        self.assertIs(args[0], self.actor)
        self.assertEqual(
            args[1],
            DurationGymCardProductTerms(
                kind="duration", name="年卡", price=Decimal("365"),
                valid_days=365, start_policy="immediate",
            ),
        )
        self.assertIn("赠送开关默认开启", output)
        self.assertIn("类型：期限卡", output)

    def test_creates_visit_product(self):
        self.product_logic.create_gym_card_product.return_value = _visit_product()
        self._input(["2", "次卡", "50", "20", "y"])

        output = self._run(self.handler.create_product)

        args, _ = self.product_logic.create_gym_card_product.call_args
        self.assertEqual(
            args[1],
            VisitGymCardProductTerms(
                kind="visit", name="次卡", price=Decimal("50"), total_entries=20,
            ),
        )
        self.assertIn("总入场次数：20", output)

    def test_creates_lesson_package_without_valid_days(self):
        self.product_logic.create_lesson_package_product.return_value = _package_product(
            valid_days=None
        )
        self._input(["3", "私教课包10节", "3000", "10", "", "y"])

        output = self._run(self.handler.create_product)

        args, _ = self.product_logic.create_lesson_package_product.call_args
        terms = args[1]
        self.assertEqual(terms.name, "私教课包10节")
        self.assertEqual(terms.lesson_credits, 10)
        self.assertIsNone(terms.valid_days)
        self.assertIn("有效天数：不限期", output)

    def test_invalid_package_valid_days_reprompts(self):
        self.product_logic.create_lesson_package_product.return_value = _package_product()
        self._input(["3", "私教课包10节", "3000", "10", "abc", "0", "180", "y"])

        self._run(self.handler.create_product)

        terms = self.product_logic.create_lesson_package_product.call_args.args[1]
        self.assertEqual(terms.valid_days, 180)

    def test_cancel_mid_collection_returns_to_menu(self):
        self._input(["1", "年卡", "365", "1", "q"])

        with self.assertRaises(InputCancelled):
            self.handler.create_product()
        self.product_logic.create_gym_card_product.assert_not_called()

    def test_service_invalid_input_propagates(self):
        self.product_logic.create_gym_card_product.side_effect = InvalidInputError(
            "产品名称不合法"
        )
        self._input(["1", "年卡", "365", "1", "365", "y"])

        with self.assertRaises(InvalidInputError):
            self.handler.create_product()


class ProductUpdateCliTest(ProductCliTestBase):
    def test_updates_duration_with_same_kind_terms(self):
        self.product_logic.get_gym_card_product.return_value = _duration_product()
        self.product_logic.update_gym_card_product.return_value = _duration_product(
            name="年卡B"
        )
        self._input(["1", "1", "y", "年卡B", "400", "2", "200"])

        output = self._run(self.handler.update_product)

        args, _ = self.product_logic.update_gym_card_product.call_args
        self.assertIs(args[0], self.actor)
        self.assertEqual(args[1], 1)
        self.assertEqual(
            args[2],
            DurationGymCardProductTerms(
                kind="duration", name="年卡B", price=Decimal("400"),
                valid_days=200, start_policy="append",
            ),
        )
        self.assertIn("年卡B", output)
        self.assertNotIn("总入场次数", output)

    def test_declined_update_does_not_call_logic(self):
        self.product_logic.get_gym_card_product.return_value = _duration_product()
        self._input(["1", "1", "n"])

        self._run(self.handler.update_product)

        self.product_logic.update_gym_card_product.assert_not_called()

    def test_updates_lesson_package_terms(self):
        self.product_logic.get_lesson_package_product.return_value = _package_product()
        self.product_logic.update_lesson_package_product.return_value = _package_product(
            name="课包B"
        )
        self._input(["3", "4", "y", "课包B", "3200", "12", ""])

        self._run(self.handler.update_product)

        args, _ = self.product_logic.update_lesson_package_product.call_args
        self.assertEqual(args[1], 4)
        self.assertEqual(args[2].name, "课包B")
        self.assertIsNone(args[2].valid_days)


class ProductQueryCliTest(ProductCliTestBase):
    def test_lists_gym_card_products_with_keyword(self):
        self.product_logic.list_gym_card_products.return_value = Page(
            items=[_duration_product()], total=1, page=1, page_size=20,
        )
        self._input(["1", "年卡", "0"])

        output = self._run(self.handler.list_products)

        args, _ = self.product_logic.list_gym_card_products.call_args
        self.assertIs(args[0], self.actor)
        self.assertEqual(args[1].keyword, "年卡")
        self.assertEqual(args[1].paging, PageRequest(page=1, page_size=20))
        self.assertIn("第 1/1 页，共 1 条", output)
        self.assertIn("年卡", output)

    def test_empty_page_shows_placeholder(self):
        self.product_logic.list_lesson_package_products.return_value = Page(
            items=[], total=0, page=1, page_size=20,
        )
        self._input(["2", "", "0"])

        output = self._run(self.handler.list_products)

        self.assertEqual(self.product_logic.list_lesson_package_products.call_args.args[1].keyword, "")
        self.assertIn("暂无记录。", output)

    def test_pagination_advances_page(self):
        first_page = Page(items=[_visit_product(i) for i in range(1, 21)], total=21, page=1, page_size=20)
        second_page = Page(items=[_visit_product(21)], total=21, page=2, page_size=20)
        self.product_logic.list_gym_card_products.side_effect = [first_page, second_page]
        self._input(["1", "", "n", "0"])

        output = self._run(self.handler.list_products)

        second_call = self.product_logic.list_gym_card_products.call_args_list[1]
        self.assertEqual(second_call.args[1].paging.page, 2)
        self.assertIn("第 1/2 页，共 21 条", output)
        self.assertIn("第 2/2 页，共 21 条", output)

    def test_get_gym_card_product_detail(self):
        self.product_logic.get_gym_card_product.return_value = _duration_product(product_id=3)
        self._input(["1", "3"])

        output = self._run(self.handler.get_product)

        args, _ = self.product_logic.get_gym_card_product.call_args
        self.assertIs(args[0], self.actor)
        self.assertEqual(args[1], 3)
        self.assertIn("编号：3", output)
        self.assertIn("允许赠送", output)

    def test_get_lesson_package_product_detail(self):
        self.product_logic.get_lesson_package_product.return_value = _package_product()
        self._input(["2", "4"])

        output = self._run(self.handler.get_product)

        self.assertEqual(
            self.product_logic.get_lesson_package_product.call_args.args[1], 4,
        )
        self.assertIn("类型：私教课包", output)
        self.assertIn("有效天数：180", output)

    def test_missing_product_propagates_not_found(self):
        self.product_logic.get_lesson_package_product.side_effect = NotFoundError(
            "产品不存在"
        )
        self._input(["2", "99"])

        with self.assertRaises(NotFoundError):
            self.handler.get_product()


class ProductCardToggleCliTest(ProductCliTestBase):
    def test_sets_duration_sale_and_skips_gift(self):
        self.product_logic.get_gym_card_product.return_value = _duration_product()
        self.product_logic.set_gym_card_product_sale_enabled.return_value = _duration_product()
        self._input(["1", "1", "1", "y", "0"])

        output = self._run(self.handler.set_product_active)

        args, _ = self.product_logic.set_gym_card_product_sale_enabled.call_args
        self.assertIs(args[0], self.actor)
        self.assertEqual(args[1], 1)
        self.assertTrue(args[2])
        self.product_logic.set_gym_card_product_gift_enabled.assert_not_called()
        self.assertIn("允许赠送：是", output)

    def test_sets_duration_gift_enabled(self):
        self.product_logic.get_gym_card_product.return_value = _duration_product()
        self.product_logic.set_gym_card_product_sale_enabled.return_value = _duration_product(
            is_sale_enabled=False
        )
        self.product_logic.set_gym_card_product_gift_enabled.return_value = _duration_product(
            is_sale_enabled=False, is_gift_enabled=True
        )
        self._input(["1", "1", "2", "y", "1", "y"])

        output = self._run(self.handler.set_product_active)

        sale_args, _ = self.product_logic.set_gym_card_product_sale_enabled.call_args
        gift_args, _ = self.product_logic.set_gym_card_product_gift_enabled.call_args
        self.assertFalse(sale_args[2])
        self.assertTrue(gift_args[2])
        self.assertIn("可销售：否", output)
        self.assertIn("允许赠送：是", output)
        self.assertIn("销售状态已单独提交", output)

    def test_gift_failure_keeps_sale_result_output(self):
        # 两步各自提交：赠送状态变更抛错时，错误照常抛出，
        # 已提交的销售状态结果与两步提示都已在输出里。
        self.product_logic.get_gym_card_product.return_value = _duration_product()
        self.product_logic.set_gym_card_product_sale_enabled.return_value = _duration_product(
            is_sale_enabled=False
        )
        self.product_logic.set_gym_card_product_gift_enabled.side_effect = InvalidState(
            "赠送状态变更失败"
        )
        self._input(["1", "1", "1", "y", "1", "y"])
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            with self.assertRaises(InvalidState):
                self.handler.set_product_active()
        output = buffer.getvalue()
        self.assertIn("可销售：否", output)
        self.assertIn("销售状态已单独提交", output)

    def test_visit_card_has_no_gift_prompt(self):
        self.product_logic.get_gym_card_product.return_value = _visit_product()
        self.product_logic.set_gym_card_product_sale_enabled.return_value = _visit_product(
            name="次卡B"
        )
        self._input(["2", "2", "2", "y"])

        self._run(self.handler.set_product_active)

        sale_args, _ = self.product_logic.set_gym_card_product_sale_enabled.call_args
        self.assertFalse(sale_args[2])
        self.product_logic.set_gym_card_product_gift_enabled.assert_not_called()

    def test_duration_entry_with_visit_product_skips_gift(self):
        # 入口选了期限卡、编号却是次卡：以查到的产品种类为准，不询问赠送状态。
        self.product_logic.get_gym_card_product.return_value = _visit_product()
        self.product_logic.set_gym_card_product_sale_enabled.return_value = _visit_product(
            name="次卡B"
        )
        self._input(["1", "2", "1", "y"])

        output = self._run(self.handler.set_product_active)

        sale_args, _ = self.product_logic.set_gym_card_product_sale_enabled.call_args
        self.assertEqual(sale_args[1], 2)
        self.assertTrue(sale_args[2])
        self.product_logic.set_gym_card_product_gift_enabled.assert_not_called()
        self.assertNotIn("销售状态已单独提交", output)

    def test_visit_entry_with_duration_product_offers_gift(self):
        # 入口选了次卡、编号却是期限卡：以查到的产品种类为准，销售状态提交后仍提供赠送状态。
        self.product_logic.get_gym_card_product.return_value = _duration_product()
        self.product_logic.set_gym_card_product_sale_enabled.return_value = _duration_product(
            is_sale_enabled=False
        )
        self.product_logic.set_gym_card_product_gift_enabled.return_value = _duration_product(
            is_sale_enabled=False, is_gift_enabled=False
        )
        self._input(["2", "1", "2", "y", "2", "y"])

        output = self._run(self.handler.set_product_active)

        gift_args, _ = self.product_logic.set_gym_card_product_gift_enabled.call_args
        self.assertEqual(gift_args[1], 1)
        self.assertFalse(gift_args[2])
        self.assertIn("销售状态已单独提交", output)
        self.assertIn("允许赠送：否", output)

    def test_declined_sale_change_calls_nothing(self):
        self.product_logic.get_gym_card_product.return_value = _duration_product()
        self._input(["1", "1", "1", "n"])

        self._run(self.handler.set_product_active)

        self.product_logic.set_gym_card_product_sale_enabled.assert_not_called()
        self.product_logic.set_gym_card_product_gift_enabled.assert_not_called()


class ProductPackageToggleCliTest(ProductCliTestBase):
    def test_sets_package_sale_status_only(self):
        self.product_logic.get_lesson_package_product.return_value = _package_product()
        self.product_logic.set_lesson_package_product_sale_enabled.return_value = (
            _package_product(is_sale_enabled=False)
        )
        self._input(["3", "4", "2", "y"])

        output = self._run(self.handler.set_product_active)

        args, _ = self.product_logic.set_lesson_package_product_sale_enabled.call_args
        self.assertEqual(args[1], 4)
        self.assertFalse(args[2])
        self.product_logic.set_gym_card_product_gift_enabled.assert_not_called()
        self.assertIn("可销售：否", output)
        self.assertNotIn("赠送状态", output)

    def test_declined_package_change_calls_nothing(self):
        self.product_logic.get_lesson_package_product.return_value = _package_product()
        self._input(["3", "4", "1", "n"])

        self._run(self.handler.set_product_active)

        self.product_logic.set_lesson_package_product_sale_enabled.assert_not_called()


class EntitlementCliTest(ProductCliTestBase):
    def test_member_lists_own_cards_without_id_prompt(self):
        self.actor = _member_actor()
        self.entitlement_logic.list_gym_cards.return_value = Page(
            items=[_purchased_duration_card()], total=1, page=1, page_size=20,
        )
        self._input(["0", "0", "0", "n", "n", "0"])

        output = self._run(self.handler.list_cards)

        args, _ = self.entitlement_logic.list_gym_cards.call_args
        self.assertIs(args[0], self.actor)
        query = args[1]
        self.assertEqual(query.member_id, 7)
        self.assertIsNone(query.kind)
        self.assertIsNone(query.status)
        self.assertEqual(query.paging, PageRequest(page=1, page_size=20))
        self.assertIn("查询本人会员（编号 7）。", output)
        self.assertIn("年卡", output)

    def test_receptionist_filters_push_down_to_query(self):
        self.entitlement_logic.list_gym_cards.return_value = Page(
            items=[_purchased_duration_card()], total=1, page=1, page_size=20,
        )
        self._input(["5", "1", "1", "2", "y", "2026-12-08", "n", "0"])

        self._run(self.handler.list_cards)

        query = self.entitlement_logic.list_gym_cards.call_args.args[1]
        self.assertEqual(query.member_id, 5)
        self.assertEqual(query.kind, "duration")
        self.assertEqual(query.status, "active")
        self.assertEqual(query.origin_kind, "gift")
        self.assertEqual(query.valid_on, date(2026, 12, 8))
        self.assertIsNone(query.expires_before)

    def test_get_card_renders_view(self):
        self.entitlement_logic.get_gym_card.return_value = _purchased_duration_card()
        self._input(["9"])

        output = self._run(self.handler.get_card)

        args, _ = self.entitlement_logic.get_gym_card.call_args
        self.assertIs(args[0], self.actor)
        self.assertEqual(args[1], 9)
        self.assertIn("编号：800", output)
        self.assertIn("购买（订单 900）", output)

    def test_get_card_missing_propagates_not_found(self):
        self.entitlement_logic.get_gym_card.side_effect = NotFoundError("健身房卡不存在")
        self._input(["9"])

        with self.assertRaises(NotFoundError):
            self.handler.get_card()

    def test_list_packages_with_available_cap(self):
        self.entitlement_logic.list_lesson_packages.return_value = Page(
            items=[_lesson_package()], total=1, page=1, page_size=20,
        )
        self._input(["7", "1", "n", "n", "y", "3", "0"])

        output = self._run(self.handler.list_packages)

        query = self.entitlement_logic.list_lesson_packages.call_args.args[1]
        self.assertEqual(query.member_id, 7)
        self.assertEqual(query.status, "active")
        self.assertIsNone(query.valid_on)
        self.assertIsNone(query.expires_before)
        self.assertEqual(query.available_lessons_at_most, 3)
        self.assertIn("私教课包10节", output)

    def test_show_membership_defaults_to_service_date(self):
        self.entitlement_logic.get_gym_membership.return_value = GymMembershipView(
            member_id=7, business_date=date(2026, 12, 8), is_member=True,
            eligible_card_ids=(800,),
        )
        self._input(["7", "n"])

        output = self._run(self.handler.show_membership)

        args, _ = self.entitlement_logic.get_gym_membership.call_args
        self.assertIs(args[0], self.actor)
        self.assertEqual(args[1], 7)
        self.assertIsNone(args[2])
        self.assertIn("入场资格：有效", output)
        self.assertIn("命中的健身房卡：800", output)

    def test_show_membership_with_business_date(self):
        self.entitlement_logic.get_gym_membership.return_value = GymMembershipView(
            member_id=7, business_date=date(2026, 12, 1), is_member=False,
            eligible_card_ids=(),
        )
        self._input(["7", "y", "2026-12-01"])

        output = self._run(self.handler.show_membership)

        self.assertEqual(
            self.entitlement_logic.get_gym_membership.call_args.args[2],
            date(2026, 12, 1),
        )
        self.assertIn("入场资格：无", output)
        self.assertIn("命中的健身房卡：无", output)

    def test_void_card_requires_confirmation(self):
        self.entitlement_logic.get_gym_card.return_value = _purchased_duration_card()
        self._input(["9", "n"])

        self._run(self.handler.void_card)

        self.entitlement_logic.get_gym_card.assert_called_once()
        self.entitlement_logic.void_gym_card.assert_not_called()

    def test_void_card_confirms_and_renders_void(self):
        self.entitlement_logic.get_gym_card.return_value = _purchased_duration_card()
        self.entitlement_logic.void_gym_card.return_value = _void_duration_card()
        self._input(["9", "y"])

        output = self._run(self.handler.void_card)

        args, _ = self.entitlement_logic.void_gym_card.call_args
        self.assertIs(args[0], self.actor)
        self.assertEqual(args[1], 9)
        self.assertIn("已作废", output)

    def test_void_package_invalid_state_propagates(self):
        self.entitlement_logic.get_lesson_package.return_value = _lesson_package()
        self.entitlement_logic.void_lesson_package.side_effect = InvalidState(
            "课包尚有预约占用的课节，不能作废"
        )
        self._input(["12", "y"])

        with self.assertRaises(InvalidState):
            self.handler.void_package()

    def test_card_output_has_no_raw_phone(self):
        self.entitlement_logic.get_gym_card.return_value = _purchased_duration_card()
        self._input(["9"])

        output = self._run(self.handler.get_card)

        self.assertNotRegex(output, r"[0-9]{11}")


class OrderCliTest(ProductCliTestBase):
    def test_get_sale_order_renders_detail_sections(self):
        self.sales_logic.get_sale_order.return_value = SaleOrderDetailView(
            order=_order(901, "gym_card"),
            items=(_item(901, "gym_card", "年卡", 1),),
            payment=_payment(901),
            gym_cards=(_purchased_duration_card(),),
            lesson_packages=(),
            gift_grants=(),
        )
        self._input(["901"])

        output = self._run(self.handler.get_sale_order)

        args, _ = self.sales_logic.get_sale_order.call_args
        self.assertIs(args[0], self.actor)
        self.assertEqual(args[1], 901)
        self.assertIn("销售项目：", output)
        self.assertIn("本单卡：", output)
        self.assertIn("本单课包：\n无", output)
        self.assertIn("赠送记录：\n无", output)

    def test_list_orders_with_filters_and_time_window(self):
        self.sales_logic.list_sale_orders.return_value = Page(
            items=[_order(901, "gym_card")], total=1, page=1, page_size=20,
        )
        self._input(["", "1", "", "y", "2026-12-01 00:00", "2026-12-08 00:00", "0"])

        output = self._run(self.handler.list_sale_orders)

        args, _ = self.sales_logic.list_sale_orders.call_args
        self.assertIs(args[0], self.actor)
        query = args[1]
        self.assertIsNone(query.member_id)
        self.assertEqual(query.kind, "gym_card")
        self.assertIsNone(query.operator_id)
        self.assertEqual(
            query.window.start, datetime(2026, 11, 30, 16, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(
            query.window.end, datetime(2026, 12, 7, 16, 0, tzinfo=timezone.utc),
        )
        self.assertIn("第 1/1 页，共 1 条", output)

    def test_member_lists_own_orders(self):
        self.actor = _member_actor()
        self.sales_logic.list_sale_orders.return_value = Page(
            items=[_order(901, "lesson_package", "3000.00")], total=1, page=1, page_size=20,
        )
        self._input(["0", "", "n", "0"])

        output = self._run(self.handler.list_sale_orders)

        query = self.sales_logic.list_sale_orders.call_args.args[1]
        self.assertEqual(query.member_id, 7)
        self.assertIn("查询本人会员（编号 7）的订单。", output)
        self.assertIn("私教课包", output)


class EntryCliTest(ProductCliTestBase):
    def test_check_entry_shows_existing_entry_and_reuse_hint(self):
        self.access_logic.get_today_entry.return_value = _entry_view()
        self._input(["7"])

        output = self._run(self.handler.check_entry)

        args, _ = self.access_logic.get_today_entry.call_args
        self.assertIs(args[0], self.actor)
        self.assertEqual(args[1], 7)
        self.assertIn("入场来源：期限卡", output)
        self.assertIn("该会员今日已入场，可凭此记录重复入场。", output)
        self.entitlement_logic.get_gym_membership.assert_not_called()

    def test_check_entry_lists_eligible_cards_when_no_entry(self):
        self.access_logic.get_today_entry.side_effect = NotFoundError("该会员今日尚无入场记录")
        self.entitlement_logic.get_gym_membership.return_value = GymMembershipView(
            member_id=7, business_date=date(2026, 12, 8), is_member=True,
            eligible_card_ids=(800, 810),
        )
        self.entitlement_logic.get_gym_card.side_effect = [
            _purchased_duration_card(), _active_visit_card(),
        ]
        self._input(["7"])

        output = self._run(self.handler.check_entry)

        self.assertIn("卡 800（年卡，期限卡，2026-12-08 至 2027-12-08）", output)
        self.assertIn("卡 810（30次卡，次卡，剩余 3 次）", output)
        self.assertIn(
            "可在『登记入场』中选择上述卡作为入场来源；"
            "若会员今天有私教预约，也可选择预约来源。",
            output,
        )
        self.entitlement_logic.get_gym_membership.assert_called_once_with(self.actor, 7)
        self.entitlement_logic.get_gym_card.assert_called_with(self.actor, 810)

    def test_check_entry_escapes_control_characters_in_card_name(self):
        """卡名含控制字符时按转义后的字面形式输出，原始 ESC 不进输出。"""
        self.access_logic.get_today_entry.side_effect = NotFoundError("该会员今日尚无入场记录")
        self.entitlement_logic.get_gym_membership.return_value = GymMembershipView(
            member_id=7, business_date=date(2026, 12, 8), is_member=True,
            eligible_card_ids=(810,),
        )
        self.entitlement_logic.get_gym_card.return_value = _active_visit_card(
            name="A\x1b[2JB",
        )
        self._input(["7"])

        output = self._run(self.handler.check_entry)

        self.assertIn("卡 810（A\\x1b[2JB，次卡，剩余 3 次）", output)
        self.assertNotIn("\x1b", output)

    def test_check_entry_escapes_control_characters_in_duration_card_name(self):
        """期限卡那一行同样转义卡名，原始 ESC 不进输出。"""
        self.access_logic.get_today_entry.side_effect = NotFoundError("该会员今日尚无入场记录")
        self.entitlement_logic.get_gym_membership.return_value = GymMembershipView(
            member_id=7, business_date=date(2026, 12, 8), is_member=True,
            eligible_card_ids=(800,),
        )
        self.entitlement_logic.get_gym_card.return_value = _purchased_duration_card(
            name="A\x1b[2JB",
        )
        self._input(["7"])

        output = self._run(self.handler.check_entry)

        self.assertIn("卡 800（A\\x1b[2JB，期限卡，2026-12-08 至 2027-12-08）", output)
        self.assertNotIn("\x1b", output)

    def test_check_entry_without_cards_reports_no_entry_and_no_card(self):
        self.access_logic.get_today_entry.side_effect = NotFoundError("该会员今日尚无入场记录")
        self.entitlement_logic.get_gym_membership.return_value = GymMembershipView(
            member_id=7, business_date=date(2026, 12, 8), is_member=True,
            eligible_card_ids=(),
        )
        self._input(["7"])

        output = self._run(self.handler.check_entry)

        self.assertIn("该会员今日尚无入场记录，也没有可用的健身房卡。", output)
        self.entitlement_logic.get_gym_card.assert_not_called()

    def test_check_entry_non_member_profile_reports_no_card(self):
        """资格查询判为非会员（历史已删档）时同样按无可用卡提示。"""
        self.access_logic.get_today_entry.side_effect = NotFoundError("该会员今日尚无入场记录")
        self.entitlement_logic.get_gym_membership.return_value = GymMembershipView(
            member_id=7, business_date=date(2026, 12, 8), is_member=False,
            eligible_card_ids=(800,),
        )
        self._input(["7"])

        output = self._run(self.handler.check_entry)

        self.assertIn("也没有可用的健身房卡。", output)
        self.entitlement_logic.get_gym_card.assert_not_called()

    def test_member_checks_own_entry_without_id_prompt(self):
        self.actor = _member_actor()
        self.access_logic.get_today_entry.return_value = _entry_view()
        self._input([])

        output = self._run(self.handler.check_entry)

        self.assertIn("查询本人会员（编号 7）。", output)
        self.assertEqual(self.access_logic.get_today_entry.call_args.args[1], 7)

    def test_member_without_linked_profile_prints_notice_and_returns(self):
        self.actor = _member_actor(member_id=None)
        self._input([])

        output = self._run(self.handler.check_entry)

        self.assertIn("当前账号未关联会员档案，无法查询入场记录。", output)
        self.access_logic.get_today_entry.assert_not_called()

    def test_register_entry_with_duration_source_prints_request_id(self):
        self.access_logic.register_entry.return_value = _entry_view()
        self._input(["7", "1", "800", "y"])

        output = self._run(self.handler.register_entry)

        args, _ = self.access_logic.register_entry.call_args
        self.assertIs(args[0], self.actor)
        self.assertEqual(args[1], EntryInput(
            member_id=7,
            source=DurationGymCardEntrySourceInput(
                kind="duration_gym_card", gym_card_id=800,
            ),
        ))
        self.assertRegex(
            args[2], r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
        )
        self.assertIn("本次登记的请求编号：", output)
        self.assertIn(args[2], output)
        self.assertIn("入场来源：期限卡", output)

    def test_register_entry_with_visit_source_renders_remaining(self):
        self.access_logic.register_entry.return_value = _entry_view(kind="visit_gym_card")
        self._input(["7", "2", "810", "y"])

        output = self._run(self.handler.register_entry)

        self.assertEqual(
            self.access_logic.register_entry.call_args.args[1],
            EntryInput(
                member_id=7,
                source=VisitGymCardEntrySourceInput(kind="visit_gym_card", gym_card_id=810),
            ),
        )
        self.assertIn("入场来源：入场次卡", output)
        self.assertIn("剩余入场次数：9", output)

    def test_register_entry_with_booking_source(self):
        self.access_logic.register_entry.return_value = _entry_view(kind="booking")
        self._input(["7", "3", "700", "y"])

        output = self._run(self.handler.register_entry)

        self.assertEqual(
            self.access_logic.register_entry.call_args.args[1],
            EntryInput(
                member_id=7,
                source=BookingEntrySourceInput(kind="booking", booking_id=700),
            ),
        )
        self.assertIn("入场来源：私教预约", output)

    def test_declined_registration_does_not_call_logic(self):
        self._input(["7", "1", "800", "n"])

        output = self._run(self.handler.register_entry)

        self.access_logic.register_entry.assert_not_called()
        self.assertNotIn("本次登记的请求编号：", output)
        self.assertIn("已取消。", output)

    def test_cancel_at_source_choice_returns_to_menu(self):
        self._input(["7", "q"])
        with self.assertRaises(InputCancelled):
            self.handler.register_entry()
        self.access_logic.register_entry.assert_not_called()

    def test_get_entry_by_request_prints_original_record_notice(self):
        self.access_logic.get_entry_by_request.return_value = _entry_view()
        self._input([REQUEST_ID])

        output = self._run(self.handler.get_entry_by_request)

        args, _ = self.access_logic.get_entry_by_request.call_args
        self.assertIs(args[0], self.actor)
        self.assertEqual(args[1], REQUEST_ID)
        self.assertIn(
            "以上为该请求编号的原始入场记录（入场日期为原登记日期），本次查询不产生新入场。",
            output,
        )
        self.assertIn("入场日期", output)


def _menu(role):
    actor = Actor(
        account_id=10, role=role,
        member_id=7 if role == "member" else None, coach_id=None,
    )
    handler = ProductHandler(
        Mock(), Mock(), Mock(), Mock(), lambda: actor, timezone_name="Asia/Shanghai",
    )
    return {item.key: item for item in product_menu(handler)}


class ProductMenuTest(unittest.TestCase):
    def test_admin_menu_contains_all_sections(self):
        menu = _menu("admin")

        self.assertEqual(
            set(menu.keys()),
            {str(k) for k in range(1, 24)},
        )
        self.assertEqual(menu["1"].operation, Operation.PRODUCT_QUERY.value)
        self.assertEqual(menu["3"].operation, Operation.PRODUCT_CREATE.value)
        self.assertEqual(menu["5"].operation, Operation.PRODUCT_SET_ACTIVE.value)
        self.assertEqual(menu["10"].operation, Operation.GYM_CARD_QUERY.value)
        self.assertEqual(menu["12"].operation, Operation.LESSON_PACKAGE_QUERY.value)
        self.assertEqual(menu["14"].operation, Operation.GYM_MEMBERSHIP_QUERY.value)
        self.assertEqual(menu["15"].operation, Operation.GYM_CARD_VOID.value)
        self.assertEqual(menu["16"].operation, Operation.LESSON_PACKAGE_VOID.value)
        self.assertEqual(menu["19"].operation, Operation.SALE_ORDER_QUERY.value)
        self.assertEqual(menu["21"].operation, Operation.ENTRY_QUERY.value)
        self.assertEqual(menu["22"].operation, Operation.ENTRY_REGISTER.value)
        self.assertEqual(menu["23"].operation, Operation.ENTRY_REQUEST_QUERY.value)

    def test_receptionist_menu_excludes_admin_only_keys(self):
        menu = _menu("receptionist")

        self.assertEqual(
            set(menu.keys()),
            {"1", "2", "10", "11", "12", "13", "14", "17", "18",
             "19", "20", "21", "22", "23"},
        )
        self.assertNotIn("3", menu)
        self.assertNotIn("4", menu)
        self.assertNotIn("5", menu)
        self.assertNotIn("15", menu)
        self.assertNotIn("16", menu)

    def test_member_menu_only_entitlement_orders_and_entry_query(self):
        menu = _menu("member")

        self.assertEqual(
            set(menu.keys()), {"10", "11", "12", "13", "14", "19", "20", "21"},
        )
        self.assertEqual(menu["10"].operation, Operation.GYM_CARD_QUERY.value)
        self.assertEqual(menu["20"].operation, Operation.SALE_ORDER_QUERY.value)
        self.assertEqual(menu["21"].operation, Operation.ENTRY_QUERY.value)
        self.assertNotIn("22", menu)
        self.assertNotIn("23", menu)

    def test_coach_menu_is_empty(self):
        self.assertEqual(_menu("coach"), {})


if __name__ == "__main__":
    unittest.main()
