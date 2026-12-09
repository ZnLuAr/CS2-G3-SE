"""赠卡规则路由：列表、创建版本、详情、替换为新版本与启停。

按合同 17.4 的赠卡规则路由族把 HTTP 请求映射为 ProductLogic 合同；权限、
条款校验和事务由 Service 与 Logic 完成。路径编号在这里转成 int。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from src.errors.business import InvalidInputError
from src.logic import LogicBundle
from src.models.contracts import (
    Actor,
    GiftRuleRevisionInput,
    LessonPackageGiftRuleInput,
    LessonPackageGiftRuleQuery,
    PageRequest,
)
from src.web.deps import get_current_actor, get_logic_bundle
from src.web.schemas import (
    BusinessId,
    GiftRuleActiveRequest,
    GiftRuleCreateRequest,
    GiftRulePageResponse,
    GiftRuleResponse,
    GiftRuleRevisionRequest,
    gift_rule_page,
)

router = APIRouter(prefix="/api/gift-rules", tags=["gift-rules"])


def _gift_rule_query(
    page: int,
    page_size: int,
    trigger_product_id: str | None,
    reward_product_id: str | None,
    is_active: str | None,
) -> LessonPackageGiftRuleQuery:
    """查询参数转 Query 对象；isActive 只接受 true / false，不带表示不筛选。"""
    return LessonPackageGiftRuleQuery(
        trigger_product_id=None if trigger_product_id is None else int(trigger_product_id),
        reward_gym_card_product_id=None if reward_product_id is None else int(reward_product_id),
        is_active=None if is_active is None else is_active == "true",
        paging=PageRequest(page=page, page_size=page_size),
    )


def _check_immediate_quantity(activation_policy: str, reward_quantity: int) -> None:
    """激活策略为立即生效时数量必须为 1：在路由层先拦，得到确定的 422 消息、响应不带 fields。"""
    if activation_policy == "immediate" and reward_quantity != 1:
        raise InvalidInputError("激活策略为立即生效时奖励数量必须为 1")


@router.get("", response_model=GiftRulePageResponse)
def list_gift_rules(
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 20,
    trigger_product_id: Annotated[BusinessId | None, Query(alias="triggerProductId")] = None,
    reward_product_id: Annotated[BusinessId | None, Query(alias="rewardGymCardProductId")] = None,
    is_active: Annotated[str | None, Query(alias="isActive", pattern=r"^(true|false)$")] = None,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> GiftRulePageResponse:
    """查询赠卡规则列表：仅管理员（LessonPackageProductService.list_gift_rules）。"""
    return gift_rule_page(
        logic.products.list_gift_rules(
            actor,
            _gift_rule_query(page, page_size, trigger_product_id, reward_product_id, is_active),
        )
    )


@router.post("", response_model=GiftRuleResponse)
def create_gift_rule(
    payload: GiftRuleCreateRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> GiftRuleResponse:
    """创建赠卡规则版本 1：仅管理员（LessonPackageProductService.create_gift_rule）。"""
    _check_immediate_quantity(payload.activation_policy, payload.reward_quantity)
    data = LessonPackageGiftRuleInput(
        trigger_product_id=int(payload.trigger_product_id),
        reward_gym_card_product_id=int(payload.reward_gym_card_product_id),
        reward_quantity=payload.reward_quantity,
        activation_policy=payload.activation_policy,
    )
    return GiftRuleResponse.from_view(logic.products.create_gift_rule(actor, data))


@router.get("/{rule_id}", response_model=GiftRuleResponse)
def get_gift_rule(
    rule_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> GiftRuleResponse:
    """查询赠卡规则详情：仅管理员（LessonPackageProductService.get_gift_rule）。"""
    return GiftRuleResponse.from_view(logic.products.get_gift_rule(actor, int(rule_id)))


@router.post("/{rule_id}/replace", response_model=GiftRuleResponse)
def replace_gift_rule(
    rule_id: BusinessId,
    payload: GiftRuleRevisionRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> GiftRuleResponse:
    """替换赠卡规则为新版本：仅管理员（LessonPackageProductService.replace_gift_rule）。"""
    _check_immediate_quantity(payload.activation_policy, payload.reward_quantity)
    revision = GiftRuleRevisionInput(
        reward_gym_card_product_id=int(payload.reward_gym_card_product_id),
        reward_quantity=payload.reward_quantity,
        activation_policy=payload.activation_policy,
    )
    return GiftRuleResponse.from_view(
        logic.products.replace_gift_rule(actor, int(rule_id), revision)
    )


@router.post("/{rule_id}/active", response_model=GiftRuleResponse)
def set_gift_rule_active(
    rule_id: BusinessId,
    payload: GiftRuleActiveRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> GiftRuleResponse:
    """启用或停用赠卡规则版本：仅管理员（LessonPackageProductService.set_gift_rule_active）。"""
    return GiftRuleResponse.from_view(
        logic.products.set_gift_rule_active(actor, int(rule_id), payload.active)
    )
