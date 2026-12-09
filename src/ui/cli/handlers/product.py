"""产品、销售与入场相关的 CLI 交互接口；赠卡规则与销售入口已实现，其余业务操作仍为占位。"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import TYPE_CHECKING

from src.models.contracts import (
    Actor,
    GiftRuleRevisionInput,
    GymCardSaleInput,
    LessonPackageGiftRuleInput,
    LessonPackageGiftRuleQuery,
    LessonPackageSaleInput,
    MAX_GIFT_REWARD_QUANTITY,
    Role,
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


class ProductHandler:
    """收集输入、确认操作、调用 Logic 用例并展示结果。

    get_actor 每次取得当前身份；不接收数据库会话，不实现业务规则。
    各操作返回 None 表示交互完成；赠卡规则与销售入口已实现，其余仍为占位。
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

    def create_product(self) -> None:
        """组织健身房卡/私教课包产品创建的交互步骤。"""
        raise NotImplementedError("ProductHandler.create_product 尚未实现")

    def update_product(self) -> None:
        """组织产品修改的交互步骤。"""
        raise NotImplementedError("ProductHandler.update_product 尚未实现")

    def get_product(self) -> None:
        """组织产品详情查询的交互步骤。"""
        raise NotImplementedError("ProductHandler.get_product 尚未实现")

    def list_products(self) -> None:
        """组织产品列表的交互步骤。"""
        raise NotImplementedError("ProductHandler.list_products 尚未实现")

    def set_product_active(self) -> None:
        """组织产品启停的交互步骤。"""
        raise NotImplementedError("ProductHandler.set_product_active 尚未实现")

    def get_card(self) -> None:
        """组织会员权益（健身房卡）详情查询的交互步骤。"""
        raise NotImplementedError("ProductHandler.get_card 尚未实现")

    def list_cards(self) -> None:
        """组织会员权益列表的交互步骤。"""
        raise NotImplementedError("ProductHandler.list_cards 尚未实现")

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
