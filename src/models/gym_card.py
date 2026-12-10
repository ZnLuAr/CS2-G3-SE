"""健身房卡存储模型。当前仅声明字段，尚未配置 ORM 映射。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from src.models.contracts import (
    GymCardKind,
    GymCardOriginView,
    GymCardStartPolicy,
    GymCardStatus,
)


@dataclass(frozen=True, kw_only=True)
class GymCard:
    """对应 gym_cards 表的存储字段；尚未配置 ORM 映射。"""

    id: int
    member_id: int
    product_id: int
    kind: GymCardKind
    purchase_sale_item_id: int | None
    gift_grant_id: int | None
    name: str
    status: GymCardStatus
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, kw_only=True)
class DurationGymCard:
    """对应 duration_gym_cards 表的存储字段；尚未配置 ORM 映射。"""

    gym_card_id: int
    member_id: int
    kind: Literal["duration"]
    valid_days: int
    start_policy: GymCardStartPolicy
    valid_from: date
    valid_until: date


@dataclass(frozen=True, kw_only=True)
class VisitGymCard:
    """对应 visit_gym_cards 表的存储字段；尚未配置 ORM 映射。"""

    gym_card_id: int
    member_id: int
    kind: Literal["visit"]
    total_entries: int
    remaining_entries: int


@dataclass(frozen=True, kw_only=True)
class GymCardAggregate:
    """健身房卡根记录、唯一匹配的类型详情与唯一来源。

    每张卡恰有一个来源（购买或赠送，根表的来源互斥检查保证），
    因此 origin 为必填字段，取 PurchasedGymCardOriginView 或 GiftedGymCardOriginView。
    """

    card: GymCard
    duration: DurationGymCard | None
    visit: VisitGymCard | None
    origin: GymCardOriginView
