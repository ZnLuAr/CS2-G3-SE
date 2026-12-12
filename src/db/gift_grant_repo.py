"""赠送记录数据访问。

仓储只使用调用方传入的会话：不提交、不输出提示、不把数据库异常翻译成业务异常；
完整性错误（含唯一键冲突）原样抛出，由用例层按合同 12.7.3 处理。
未命中查询返回 ``None``，由服务层转换成业务异常。
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import text

from src.db.gym_card_repo import _AGGREGATE_COLUMNS, _AGGREGATE_FROM, _aggregate
from src.db.support import from_db_utc, to_db_utc
from src.errors import StorageError
from src.models.contracts import (
    GiftRuleSnapshot,
    RewardGymCardProductSnapshot,
)
from src.models.gift_grant import GiftGrant, GiftGrantAggregate

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


_GRANT_COLUMNS = (
    "id, trigger_sale_item_id, trigger_product_id, gift_rule_id, member_id, "
    "reward_gym_card_product_id, gift_rule_version, activation_policy, "
    "reward_product_name, reward_valid_days, sequence, granted_at, created_at"
)


def _grant(row: dict) -> GiftGrant:
    """把赠送记录行转换为模型；granted_at 与 created_at 补回 UTC 时区。"""
    return GiftGrant(
        id=int(row["id"]),
        trigger_sale_item_id=int(row["trigger_sale_item_id"]),
        trigger_product_id=int(row["trigger_product_id"]),
        gift_rule_id=int(row["gift_rule_id"]),
        member_id=int(row["member_id"]),
        reward_gym_card_product_id=int(row["reward_gym_card_product_id"]),
        gift_rule_version=int(row["gift_rule_version"]),
        activation_policy=row["activation_policy"],
        reward_product_name=row["reward_product_name"],
        reward_valid_days=int(row["reward_valid_days"]),
        sequence=int(row["sequence"]),
        granted_at=from_db_utc(row["granted_at"]),
        created_at=from_db_utc(row["created_at"]),
    )


class GiftGrantRepository:
    """赠送记录数据访问；只使用传入会话，不提交、不输出提示。

    返回 None 的查询由服务转换异常；写入失败交由服务清理事务。
    """

    def __init__(self, session: Session) -> None:
        """接收业务服务当前事务所用的数据库会话。"""
        self._session = session

    def create(
        self,
        trigger_sale_item_id: int,
        member_id: int,
        trigger_product_id: int,
        gift_rule_snapshot: GiftRuleSnapshot,
        reward_product_snapshot: RewardGymCardProductSnapshot,
        sequence: int,
        granted_at: datetime,
    ) -> GiftGrant:
        """创建赠送记录；不自行提交。

        规则版本、激活策略、奖励产品名称与有效天数取销售事务内锁定的快照值；
        granted_at 带时区入参，写入前换算为 UTC。奖励卡编号不在此写入：赠卡行
        以 gift_grant_id 回指本记录（gym_cards 的唯一约束保证一赠一卡）。
        插入后回读整行，返回数据库实际保存的值。
        """
        result = self._session.execute(
            text(
                "INSERT INTO gift_grants "
                "(trigger_sale_item_id, member_id, trigger_product_id, gift_rule_id, "
                "reward_gym_card_product_id, gift_rule_version, activation_policy, "
                "reward_product_name, reward_valid_days, sequence, granted_at) "
                "VALUES (:trigger_sale_item_id, :member_id, :trigger_product_id, "
                ":gift_rule_id, :reward_gym_card_product_id, :gift_rule_version, "
                ":activation_policy, :reward_product_name, :reward_valid_days, "
                ":sequence, :granted_at)"
            ),
            {
                "trigger_sale_item_id": trigger_sale_item_id,
                "member_id": member_id,
                "trigger_product_id": trigger_product_id,
                "gift_rule_id": gift_rule_snapshot.gift_rule_id,
                "reward_gym_card_product_id": gift_rule_snapshot.reward_gym_card_product_id,
                "gift_rule_version": gift_rule_snapshot.version,
                "activation_policy": gift_rule_snapshot.activation_policy,
                "reward_product_name": reward_product_snapshot.product_name,
                "reward_valid_days": reward_product_snapshot.valid_days,
                "sequence": sequence,
                "granted_at": to_db_utc(granted_at),
            },
        )
        grant_id = result.lastrowid
        if not grant_id:
            raise StorageError("保存赠送记录失败")
        row = self._session.execute(
            text(f"SELECT {_GRANT_COLUMNS} FROM gift_grants WHERE id = :grant_id"),
            {"grant_id": int(grant_id)},
        ).mappings().first()
        if row is None:  # pragma: no cover - 同一会话内刚写入必然可读
            raise StorageError("保存赠送记录失败")
        return _grant(dict(row))

    def list_for_sale_item(self, sale_item_id: int) -> list[GiftGrant]:
        """查询指定销售项目触发的全部赠送记录，按序号、编号稳定排序。"""
        rows = self._session.execute(
            text(f"SELECT {_GRANT_COLUMNS} FROM gift_grants "
                 "WHERE trigger_sale_item_id = :sale_item_id ORDER BY sequence, id"),
            {"sale_item_id": sale_item_id},
        ).mappings().all()
        return [_grant(dict(row)) for row in rows]

    def get_with_card(self, grant_id: int) -> GiftGrantAggregate | None:
        """查询赠送记录及其对应的赠卡聚合；未找到返回 None，由服务转成异常。

        卡行复用健身房卡仓储的固定 JOIN（根表、类型子表、赠送记录及其触发销售
        项目），来源装进聚合（合同 12.9.2）；gift_grant_id 唯一，至多一行。
        """
        row = self._session.execute(
            text(f"SELECT {_GRANT_COLUMNS} FROM gift_grants WHERE id = :grant_id"),
            {"grant_id": grant_id},
        ).mappings().first()
        if row is None:
            return None
        card_row = self._session.execute(
            text(f"SELECT {_AGGREGATE_COLUMNS} {_AGGREGATE_FROM} "
                 "WHERE gc.gift_grant_id = :grant_id"),
            {"grant_id": grant_id},
        ).mappings().first()
        if card_row is None:
            raise StorageError("赠送记录缺少对应的健身房卡")
        return GiftGrantAggregate(grant=_grant(dict(row)), gym_card=_aggregate(dict(card_row)))
