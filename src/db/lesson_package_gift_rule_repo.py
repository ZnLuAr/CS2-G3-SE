"""私教课包赠卡规则数据访问。

仓储只使用调用方传入的会话：不提交、不输出提示、不把数据库异常翻译成业务异常。
未命中查询返回 ``None``，由服务层转换成业务异常。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.db.support import from_db_utc
from src.errors.storage import StorageError
from src.models.contracts import (
    LessonPackageGiftRuleInput,
    LessonPackageGiftRuleQuery,
)
from src.models.lesson_package_gift_rule import LessonPackageGiftRule

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


_COLUMNS = (
    "id, trigger_product_id, reward_gym_card_product_id, reward_quantity, "
    "activation_policy, version, is_active, active_trigger_product_id, "
    "created_at, updated_at"
)


class LessonPackageGiftRuleRepository:
    """私教课包赠卡规则数据访问；只使用传入会话，不提交、不输出提示。

    返回 None 的查询由服务转换异常；写入失败交由服务清理事务。
    """

    def __init__(self, session: Session) -> None:
        """接收业务服务当前事务所用的数据库会话。"""
        self._session = session

    def get(
        self, rule_id: int
    ) -> LessonPackageGiftRule | None:
        """查询赠卡规则详情；未找到返回 None，由服务转成异常。

        返回：LessonPackageGiftRule | None。
        """
        row = self._fetch_one(
            f"SELECT {_COLUMNS} FROM lesson_package_gift_rules WHERE id = :rule_id",
            {"rule_id": rule_id},
        )
        return None if row is None else _to_rule(row)

    def lock(
        self, rule_id: int
    ) -> LessonPackageGiftRule | None:
        """锁定并读取规则记录；用于服务事务。

        返回：LessonPackageGiftRule | None。
        """
        row = self._fetch_one(
            f"SELECT {_COLUMNS} FROM lesson_package_gift_rules "
            "WHERE id = :rule_id FOR UPDATE",
            {"rule_id": rule_id},
        )
        return None if row is None else _to_rule(row)

    def list(
        self, query: LessonPackageGiftRuleQuery
    ) -> tuple[list[LessonPackageGiftRule], int]:
        """按触发产品、奖励产品与启用状态查询规则，返回 (当页记录, 总条数)。

        稳定排序：trigger_product_id ASC, version DESC, id DESC；
        总数与当前页使用同一组过滤条件。
        """
        where, params = _filters(query)
        total = self._fetch_scalar(
            f"SELECT COUNT(*) FROM lesson_package_gift_rules{where}", params
        )
        paging = query.paging
        offset = (paging.page - 1) * paging.page_size
        rows = self._fetch_all(
            f"SELECT {_COLUMNS} FROM lesson_package_gift_rules{where} "
            "ORDER BY trigger_product_id ASC, version DESC, id DESC "
            "LIMIT :limit OFFSET :offset",
            {**params, "limit": paging.page_size, "offset": offset},
        )
        return [_to_rule(row) for row in rows], int(total or 0)

    def lock_versions_for_trigger(
        self, trigger_product_id: int
    ) -> list[LessonPackageGiftRule]:
        """锁定指定触发产品的所有版本规则，按 id 升序返回。

        返回：list[LessonPackageGiftRule]；无记录返回空列表。
        """
        rows = self._fetch_all(
            f"SELECT {_COLUMNS} FROM lesson_package_gift_rules "
            "WHERE trigger_product_id = :trigger_product_id "
            "ORDER BY id ASC FOR UPDATE",
            {"trigger_product_id": trigger_product_id},
        )
        return [_to_rule(row) for row in rows]

    def lock_active_for_trigger(
        self, trigger_product_id: int
    ) -> LessonPackageGiftRule | None:
        """锁定指定触发产品的启用规则；最多一个。

        用生成列 active_trigger_product_id 定位（启用时等于 trigger_product_id）。
        返回：LessonPackageGiftRule | None。
        """
        row = self._fetch_one(
            f"SELECT {_COLUMNS} FROM lesson_package_gift_rules "
            "WHERE active_trigger_product_id = :trigger_product_id FOR UPDATE",
            {"trigger_product_id": trigger_product_id},
        )
        return None if row is None else _to_rule(row)

    def lock_active_for_reward(
        self, reward_gym_card_product_id: int
    ) -> list[LessonPackageGiftRule]:
        """锁定以指定产品作为奖励的所有启用规则，按 id 升序返回。

        返回：list[LessonPackageGiftRule]；无引用返回空列表。
        """
        rows = self._fetch_all(
            f"SELECT {_COLUMNS} FROM lesson_package_gift_rules "
            "WHERE reward_gym_card_product_id = :reward_gym_card_product_id "
            "AND is_active = TRUE ORDER BY id ASC FOR UPDATE",
            {"reward_gym_card_product_id": reward_gym_card_product_id},
        )
        return [_to_rule(row) for row in rows]

    def create_version(
        self,
        data: LessonPackageGiftRuleInput,
        version: int,
        is_active: bool,
    ) -> LessonPackageGiftRule:
        """创建规则版本；不自行提交，创建后回读整行。

        生成列 active_trigger_product_id 与时间列由数据库维护，不显式写入。
        返回：LessonPackageGiftRule。
        """
        from sqlalchemy import text

        result = self._session.execute(
            text(
                "INSERT INTO lesson_package_gift_rules "
                "(trigger_product_id, reward_gym_card_product_id, reward_quantity, "
                "activation_policy, version, is_active) "
                "VALUES (:trigger_product_id, :reward_gym_card_product_id, "
                ":reward_quantity, :activation_policy, :version, :is_active)"
            ),
            {
                "trigger_product_id": data.trigger_product_id,
                "reward_gym_card_product_id": data.reward_gym_card_product_id,
                "reward_quantity": data.reward_quantity,
                "activation_policy": data.activation_policy,
                "version": version,
                "is_active": is_active,
            },
        )
        rule_id = result.lastrowid
        if not rule_id:
            raise StorageError("保存赠卡规则失败")
        created = self.get(int(rule_id))
        if created is None:  # pragma: no cover - 刚写入必然可读
            raise StorageError("保存赠卡规则失败")
        return created

    def set_active(
        self, rule_id: int, active: bool
    ) -> LessonPackageGiftRule:
        """设置规则启用状态；不自行提交，更新后回读整行。

        只更新 is_active 一列；updated_at 由数据库 ON UPDATE 维护。
        回读用主键锁定当前读：并发事务已把行改成相同值时，同值 UPDATE 不产生
        可见变更，普通一致性读会带回本事务快照里的旧状态。

        返回：LessonPackageGiftRule。
        """
        self._execute(
            "UPDATE lesson_package_gift_rules SET is_active = :active "
            "WHERE id = :rule_id",
            {"rule_id": rule_id, "active": active},
        )
        updated = self.lock(rule_id)
        if updated is None:
            raise StorageError("更新赠卡规则启用状态失败")
        return updated

    # ---------------- 内部 ----------------

    def _execute(self, sql: str, params: dict) -> None:
        from sqlalchemy import text

        self._session.execute(text(sql), params)

    def _fetch_one(self, sql: str, params: dict) -> dict | None:
        from sqlalchemy import text

        row = self._session.execute(text(sql), params).mappings().first()
        return None if row is None else dict(row)

    def _fetch_all(self, sql: str, params: dict) -> list[dict]:
        from sqlalchemy import text

        rows = self._session.execute(text(sql), params).mappings().all()
        return [dict(row) for row in rows]

    def _fetch_scalar(self, sql: str, params: dict):
        from sqlalchemy import text

        return self._session.execute(text(sql), params).scalar_one()


def _filters(query: LessonPackageGiftRuleQuery) -> tuple[str, dict]:
    """把触发产品、奖励产品与启用状态筛选转换成 WHERE 子句与参数。"""
    conditions: list[str] = []
    params: dict = {}

    if query.trigger_product_id is not None:
        conditions.append("trigger_product_id = :trigger_product_id")
        params["trigger_product_id"] = query.trigger_product_id

    if query.reward_gym_card_product_id is not None:
        conditions.append(
            "reward_gym_card_product_id = :reward_gym_card_product_id"
        )
        params["reward_gym_card_product_id"] = query.reward_gym_card_product_id

    if query.is_active is not None:
        conditions.append("is_active = :is_active")
        params["is_active"] = query.is_active

    where = "" if not conditions else " WHERE " + " AND ".join(conditions)
    return where, params


def _to_rule(values: dict) -> LessonPackageGiftRule:
    """把数据库行转换为存储模型；时间列按 UTC 补回时区，布尔列归一为 bool。

    MySQL 的 BOOLEAN 实际是 TINYINT(1)，驱动返回 int；模型声明为 bool，
    这里统一转换，避免出现 1/0 而不是 True/False。
    生成列 active_trigger_product_id 保持 int | None 原样。
    """
    row = dict(values)
    for key in ("created_at", "updated_at"):
        value = row.get(key)
        if value is not None:
            row[key] = from_db_utc(value)
    row["is_active"] = bool(row.get("is_active"))
    return LessonPackageGiftRule(**row)
