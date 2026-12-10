"""销售与按请求核实的命令行交互：输入采集、确认、请求编号生成与结果展示。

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

from src.errors.business import ConflictError, InputCancelled
from src.models.contracts import (
    Actor,
    DurationGymCardView,
    GiftGrantView,
    GymCardSaleResultView,
    LessonPackageSaleResultView,
    LessonPackageView,
    PaymentView,
    PurchasedGymCardOriginView,
    SaleItemView,
    SaleOrderView,
    VisitGymCardView,
)
from src.ui.cli.handlers.product import ProductHandler

REQUEST_ID = "6f1c1c2a-8f8f-4f6a-9d2b-2a7f4c0f5e11"
NOW = datetime(2026, 12, 8, 3, 0, 0, tzinfo=timezone.utc)


def _actor(role="receptionist"):
    return Actor(account_id=10, role=role, member_id=None, coach_id=None)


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


def _purchased_duration_card():
    return DurationGymCardView(
        kind="duration", id=800, member_id=7, product_id=1, name="年卡",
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


class ProductCliTestBase(unittest.TestCase):
    def setUp(self):
        self.logic = Mock()
        self.actor = _actor()
        self.handler = ProductHandler(
            Mock(), self.logic, Mock(), Mock(), lambda: self.actor,
            timezone_name="Asia/Shanghai",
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


if __name__ == "__main__":
    unittest.main()
