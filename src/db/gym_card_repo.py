"""健身房卡数据访问。

仓储只使用调用方传入的会话：不提交、不输出提示、不把数据库异常翻译成业务异常。
查询未命中返回 ``None``，由服务层转换成业务异常；唯一例外是次卡扣次未命中时
按合同 12.5.5 映射为 ``GymCardNotEligible``。
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from src.db.support import from_db_utc
from src.errors import GymCardNotEligible, StorageError
from src.models.contracts import (
    GiftedDurationGymCardCreate,
    GiftedGymCardOriginView,
    GymCardQuery,
    GymCardStatus,
    PurchasedDurationGymCardCreate,
    PurchasedGymCardOriginView,
    PurchasedVisitGymCardCreate,
)
from src.models.gym_card import DurationGymCard, GymCard, GymCardAggregate, VisitGymCard

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

# 详情与列表共用一条 JOIN：根表 + 类型子表 + 购买来源 + 赠送来源及其触发销售项目。
# 每个 JOIN 都按主键定位，一行至多配出一行，不放大结果集。
_AGGREGATE_FROM = (
    "FROM gym_cards gc "
    "LEFT JOIN duration_gym_cards d ON d.gym_card_id = gc.id AND d.member_id = gc.member_id "
    "LEFT JOIN visit_gym_cards v ON v.gym_card_id = gc.id AND v.member_id = gc.member_id "
    "LEFT JOIN sale_items psi ON psi.id = gc.purchase_sale_item_id "
    "LEFT JOIN gift_grants gg ON gg.id = gc.gift_grant_id "
    "LEFT JOIN sale_items tsi ON tsi.id = gg.trigger_sale_item_id"
)
_AGGREGATE_COLUMNS = (
    "gc.id, gc.member_id, gc.product_id, gc.kind, gc.purchase_sale_item_id, "
    "gc.gift_grant_id, gc.name, gc.status, gc.created_at, gc.updated_at, "
    "d.gym_card_id AS d_gym_card_id, d.valid_days, d.start_policy, d.valid_from, d.valid_until, "
    "v.gym_card_id AS v_gym_card_id, v.total_entries, v.remaining_entries, "
    "psi.sale_order_id AS purchase_sale_order_id, "
    "gg.trigger_sale_item_id, gg.gift_rule_id, "
    "tsi.sale_order_id AS trigger_sale_order_id"
)
_ROOT_COLUMNS = (
    "id, member_id, product_id, kind, purchase_sale_item_id, gift_grant_id, "
    "name, status, created_at, updated_at"
)
_DURATION_COLUMNS = "gym_card_id, member_id, kind, valid_days, start_policy, valid_from, valid_until"
_VISIT_COLUMNS = "gym_card_id, member_id, kind, total_entries, remaining_entries"


class GymCardRepository:
    """健身房卡数据访问；只使用传入会话，不提交、不输出提示。

    返回 None 的查询由服务转换异常；写入失败交由服务清理事务。
    """

    def __init__(self, session: Session) -> None:
        """接收业务服务当前事务所用的数据库会话。"""
        self._session = session

    # ---------------- 写入 ----------------

    def create_purchased_duration(
        self, data: PurchasedDurationGymCardCreate
    ) -> GymCardAggregate:
        """创建购买的期限型健身房卡；同一事务内先写根表再写子表，不自行提交。

        根表 kind 写死 'duration'、gift_grant_id 写死 NULL，满足来源互斥检查；
        valid_from 与 valid_until 由服务按排他口径算好传入（合同 12.2.3）。

        返回：GymCardAggregate（回读装配，含来源）。异常：IntegrityError 原样抛出。
        """
        result = self._execute(
            "INSERT INTO gym_cards "
            "(member_id, product_id, kind, purchase_sale_item_id, gift_grant_id, name, status) "
            "VALUES (:member_id, :product_id, 'duration', :purchase_sale_item_id, NULL, "
            ":name, :status)",
            {
                "member_id": data.member_id,
                "product_id": data.product_id,
                "purchase_sale_item_id": data.purchase_sale_item_id,
                "name": data.name,
                "status": data.status,
            },
        )
        gym_card_id = _new_id(result)
        self._insert_duration_child(
            gym_card_id=gym_card_id,
            member_id=data.member_id,
            valid_days=data.valid_days,
            start_policy=data.start_policy,
            valid_from=data.valid_from,
            valid_until=data.valid_until,
        )
        return self._read_back(gym_card_id)

    def create_purchased_visit(
        self, data: PurchasedVisitGymCardCreate
    ) -> GymCardAggregate:
        """创建购买的次卡型健身房卡；同一事务内先写根表再写子表，不自行提交。

        根表 kind 写死 'visit'、gift_grant_id 写死 NULL（次卡只能购买来源）；
        remaining_entries 由服务按合同 12.2.3 置为初始余额，仓储不判断。

        返回：GymCardAggregate（回读装配，含来源）。异常：IntegrityError 原样抛出。
        """
        result = self._execute(
            "INSERT INTO gym_cards "
            "(member_id, product_id, kind, purchase_sale_item_id, gift_grant_id, name, status) "
            "VALUES (:member_id, :product_id, 'visit', :purchase_sale_item_id, NULL, "
            ":name, :status)",
            {
                "member_id": data.member_id,
                "product_id": data.product_id,
                "purchase_sale_item_id": data.purchase_sale_item_id,
                "name": data.name,
                "status": data.status,
            },
        )
        gym_card_id = _new_id(result)
        self._execute(
            "INSERT INTO visit_gym_cards "
            "(gym_card_id, member_id, kind, total_entries, remaining_entries) "
            "VALUES (:gym_card_id, :member_id, 'visit', :total_entries, :remaining_entries)",
            {
                "gym_card_id": gym_card_id,
                "member_id": data.member_id,
                "total_entries": data.total_entries,
                "remaining_entries": data.remaining_entries,
            },
        )
        return self._read_back(gym_card_id)

    def create_gifted_duration(
        self, data: GiftedDurationGymCardCreate
    ) -> GymCardAggregate:
        """创建赠送的期限型健身房卡；同一事务内先写根表再写子表，不自行提交。

        根表 purchase_sale_item_id 写死 NULL、gift_grant_id 取赠送记录编号，
        同一赠送记录只发一张卡（唯一约束兜底）。触发订单编号不写入本表：
        gift_grants 自带 trigger_sale_item_id，读取时经 JOIN 追溯装回来源。

        返回：GymCardAggregate（回读装配，含来源）。异常：IntegrityError 原样抛出。
        """
        result = self._execute(
            "INSERT INTO gym_cards "
            "(member_id, product_id, kind, purchase_sale_item_id, gift_grant_id, name, status) "
            "VALUES (:member_id, :product_id, 'duration', NULL, :gift_grant_id, "
            ":name, :status)",
            {
                "member_id": data.member_id,
                "product_id": data.product_id,
                "gift_grant_id": data.gift_grant_id,
                "name": data.name,
                "status": data.status,
            },
        )
        gym_card_id = _new_id(result)
        self._insert_duration_child(
            gym_card_id=gym_card_id,
            member_id=data.member_id,
            valid_days=data.valid_days,
            start_policy=data.start_policy,
            valid_from=data.valid_from,
            valid_until=data.valid_until,
        )
        return self._read_back(gym_card_id)

    def set_status(
        self, gym_card_id: int, status: GymCardStatus
    ) -> GymCard:
        """设置健身房卡状态；不自行提交。

        不带当前状态条件：重复作废的幂等由服务在锁定复核后决定是否调用本方法。
        更新后以锁定读回读整行；行不存在抛 StorageError（服务已在锁定阶段转换过 NotFound）。

        返回：GymCard（回读后的存储值）。
        """
        self._execute(
            "UPDATE gym_cards SET status = :status WHERE id = :gym_card_id",
            {"gym_card_id": gym_card_id, "status": status},
        )
        updated = self.lock(gym_card_id)
        if updated is None:
            raise StorageError("健身房卡不存在")
        return updated

    def decrement_visit_entry(
        self, gym_card_id: int
    ) -> VisitGymCard:
        """原子减一次卡剩余次数；要求已持有行锁且 remaining_entries > 0。

        条件更新只在 remaining_entries > 0 时扣减；未命中（余额为 0 或行不存在）按
        合同 12.5.5 映射为 GymCardNotEligible("次卡余额不足")。命中后以锁定当前读
        回读整行，与本仓储其他写入后回读保持同一锁定读口径，不依赖隔离级别细节；
        行消失抛 StorageError。

        返回：VisitGymCard（扣减后的存储值）。
        """
        result = self._execute(
            "UPDATE visit_gym_cards SET remaining_entries = remaining_entries - 1 "
            "WHERE gym_card_id = :gym_card_id AND remaining_entries > 0",
            {"gym_card_id": gym_card_id},
        )
        if result.rowcount == 0:
            raise GymCardNotEligible("次卡余额不足")
        row = self.lock_visit(gym_card_id)
        if row is None:  # pragma: no cover - 条件更新命中后必然可读
            raise StorageError("健身房卡详情缺失")
        return row

    # ---------------- 读取 ----------------

    def get(self, gym_card_id: int) -> GymCardAggregate | None:
        """查询健身房卡及对应类型详情；未找到返回 None，由服务转成异常。

        一条 JOIN 装载根表、类型子表与来源（合同 12.9.2）。根行存在但子表或来源缺失
        视为持久化完整性错误，抛 StorageError。

        返回：GymCardAggregate | None。
        """
        row = self._fetch_one(
            f"SELECT {_AGGREGATE_COLUMNS} {_AGGREGATE_FROM} WHERE gc.id = :gym_card_id",
            {"gym_card_id": gym_card_id},
        )
        return None if row is None else _aggregate(row)

    def lock(self, gym_card_id: int) -> GymCard | None:
        """锁定并读取最新健身房卡根记录；用于服务事务。

        返回：GymCard | None（纯根行锁定读，不含子表与来源）。
        """
        row = self._fetch_one(
            f"SELECT {_ROOT_COLUMNS} FROM gym_cards WHERE id = :gym_card_id FOR UPDATE",
            {"gym_card_id": gym_card_id},
        )
        return None if row is None else _card(row)

    def lock_duration(
        self, gym_card_id: int
    ) -> DurationGymCard | None:
        """锁定并读取期限型健身房卡子表；用于服务事务。

        调用方先 lock 根记录再调用本方法（合同 12.4.2：根表先于子表）。

        返回：DurationGymCard | None。
        """
        row = self._fetch_one(
            f"SELECT {_DURATION_COLUMNS} FROM duration_gym_cards "
            "WHERE gym_card_id = :gym_card_id FOR UPDATE",
            {"gym_card_id": gym_card_id},
        )
        return None if row is None else _duration(row)

    def lock_visit(
        self, gym_card_id: int
    ) -> VisitGymCard | None:
        """锁定并读取次卡型健身房卡子表；用于服务事务。

        调用方先 lock 根记录再调用本方法（合同 12.4.2：根表先于子表）。

        返回：VisitGymCard | None。
        """
        row = self._fetch_one(
            f"SELECT {_VISIT_COLUMNS} FROM visit_gym_cards "
            "WHERE gym_card_id = :gym_card_id FOR UPDATE",
            {"gym_card_id": gym_card_id},
        )
        return None if row is None else _visit(row)

    def lock_member_duration_cards_affecting_start(
        self, member_id: int
    ) -> list[DurationGymCard]:
        """锁定会员的所有未作废期限卡（包括尚未生效的），按卡编号升序加锁。

        接续起始日期取全部未作废卡的最大 valid_until，只锁未过期卡会漏掉并发事务
        刚提交的更远到期卡，因此全量锁定（合同 12.4.3）。调用方先持有会员行锁。

        返回：list[DurationGymCard]；无卡返回 []。
        """
        # member_id 与 kind 在两张表都存在，选择列必须带表别名前缀，否则数据库报列名歧义。
        rows = self._fetch_all(
            "SELECT d.gym_card_id, d.member_id, d.kind, d.valid_days, d.start_policy, "
            "d.valid_from, d.valid_until "
            "FROM duration_gym_cards d "
            "JOIN gym_cards gc ON gc.id = d.gym_card_id AND gc.member_id = d.member_id "
            "WHERE d.member_id = :member_id AND gc.status = 'active' "
            "ORDER BY d.gym_card_id ASC "
            "FOR UPDATE",
            {"member_id": member_id},
        )
        return [_duration(row) for row in rows]

    def latest_term_end_locked(self, member_id: int) -> date | None:
        """计入未作废期限卡并返回最大 valid_until；用于接续计算。

        只返回 valid_until 最大的那一行（ORDER BY DESC + LIMIT 1 FOR UPDATE），
        包括尚未生效的期限卡，作废卡忽略；无卡返回 None。
        LIMIT 1 只限制返回行数：语句执行期间扫描到的其他期限卡行同样被加锁。
        调用方先持有会员行锁，并发的接续在会员行上串行，不依赖这里只锁一行。

        返回：date | None。
        """
        row = self._fetch_one(
            "SELECT d.valid_until FROM duration_gym_cards d "
            "JOIN gym_cards gc ON gc.id = d.gym_card_id AND gc.member_id = d.member_id "
            "WHERE d.member_id = :member_id AND gc.status = 'active' "
            "ORDER BY d.valid_until DESC "
            "LIMIT 1 "
            "FOR UPDATE",
            {"member_id": member_id},
        )
        return None if row is None else row["valid_until"]

    def list(
        self, query: GymCardQuery
    ) -> tuple[list[GymCardAggregate], int]:
        """按条件查询并返回健身房卡列表和总数。

        详情与列表走同一条 JOIN 装配（含来源），稳定排序 id ASC；总数与分页使用
        同一组过滤条件（合同 12.9.1）。

        返回：tuple[list[GymCardAggregate], int]；空结果为 ([], 0)。
        """
        where, params = _card_filters(query)
        total = self._fetch_scalar(
            "SELECT COUNT(*) FROM gym_cards gc "
            "LEFT JOIN duration_gym_cards d ON d.gym_card_id = gc.id AND d.member_id = gc.member_id"
            f"{where}",
            params,
        )
        paging = query.paging
        offset = (paging.page - 1) * paging.page_size
        rows = self._fetch_all(
            f"SELECT {_AGGREGATE_COLUMNS} {_AGGREGATE_FROM}{where} "
            "ORDER BY gc.id ASC LIMIT :limit OFFSET :offset",
            {**params, "limit": paging.page_size, "offset": offset},
        )
        return [_aggregate(row) for row in rows], int(total or 0)

    def list_eligible_ids(
        self, member_id: int, business_date: date
    ) -> tuple[int, ...]:
        """查询会员在指定日期有效的健身房卡编号。

        资格条件（合同 12.3.4）：期限卡有效期覆盖业务日期（左闭右开），或次卡剩余
        次数大于 0，均要求未作废。两段 UNION 去重，按卡编号升序返回；不扣次、不分页。

        返回：tuple[int, ...]；无合格卡返回 ()。
        """
        rows = self._fetch_all(
            "SELECT d.gym_card_id AS card_id "
            "FROM duration_gym_cards d "
            "JOIN gym_cards gc ON gc.id = d.gym_card_id AND gc.member_id = d.member_id "
            "WHERE d.member_id = :member_id AND gc.status = 'active' "
            "AND d.valid_from <= :business_date AND d.valid_until > :business_date "
            "UNION "
            "SELECT v.gym_card_id "
            "FROM visit_gym_cards v "
            "JOIN gym_cards gc ON gc.id = v.gym_card_id AND gc.member_id = v.member_id "
            "WHERE v.member_id = :member_id AND gc.status = 'active' "
            "AND v.remaining_entries > 0 "
            "ORDER BY card_id",
            {"member_id": member_id, "business_date": business_date},
        )
        return tuple(int(row["card_id"]) for row in rows)

    # ---------------- 内部 ----------------

    def _execute(self, sql: str, params: dict):
        """执行字面 SQL 并返回游标结果（rowcount、lastrowid 由调用方按需取用）。"""
        from sqlalchemy import text

        return self._session.execute(text(sql), params)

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

    def _insert_duration_child(
        self,
        *,
        gym_card_id: int,
        member_id: int,
        valid_days: int,
        start_policy: str,
        valid_from: date,
        valid_until: date,
    ) -> None:
        """写期限卡子表；日期由服务按排他口径算好传入（天数一致性由表检查兜底）。"""
        self._execute(
            "INSERT INTO duration_gym_cards "
            "(gym_card_id, member_id, kind, valid_days, start_policy, valid_from, valid_until) "
            "VALUES (:gym_card_id, :member_id, 'duration', :valid_days, :start_policy, "
            ":valid_from, :valid_until)",
            {
                "gym_card_id": gym_card_id,
                "member_id": member_id,
                "valid_days": valid_days,
                "start_policy": start_policy,
                "valid_from": valid_from,
                "valid_until": valid_until,
            },
        )

    def _read_back(self, gym_card_id: int) -> GymCardAggregate:
        """按 get 的装配路径回读刚写入的卡；同一会话可见本事务未提交行。"""
        created = self.get(gym_card_id)
        if created is None:  # pragma: no cover - 根表写入后必然可读
            raise StorageError("保存健身房卡失败")
        return created


def _new_id(result) -> int:
    """取写入语句的自增主键；驱动未返回编号时视为保存失败。"""
    gym_card_id = result.lastrowid
    if not gym_card_id:
        raise StorageError("保存健身房卡失败")
    return int(gym_card_id)


def _card_filters(query: GymCardQuery) -> tuple[str, dict]:
    """把查询条件转换成 WHERE 子句与绑定参数。

    valid_on：期限卡左闭右开（valid_from <= d < valid_until），次卡无起止日期照常命中；
    expires_before：严格小于排他的失效日期，次卡与无期限记录不命中。
    """
    conditions: list[str] = []
    params: dict = {}

    if query.member_id is not None:
        conditions.append("gc.member_id = :member_id")
        params["member_id"] = query.member_id

    if query.kind is not None:
        conditions.append("gc.kind = :kind")
        params["kind"] = query.kind

    if query.status is not None:
        conditions.append("gc.status = :status")
        params["status"] = query.status

    if query.origin_kind == "purchase":
        conditions.append("gc.purchase_sale_item_id IS NOT NULL")
    elif query.origin_kind == "gift":
        conditions.append("gc.gift_grant_id IS NOT NULL")

    if query.valid_on is not None:
        conditions.append(
            "(gc.kind = 'visit' OR (d.valid_from <= :valid_on AND d.valid_until > :valid_on))"
        )
        params["valid_on"] = query.valid_on

    if query.expires_before is not None:
        conditions.append("d.valid_until < :expires_before")
        params["expires_before"] = query.expires_before

    where = "" if not conditions else " WHERE " + " AND ".join(conditions)
    return where, params


def _card(row: dict) -> GymCard:
    """根记录：时间列由数据库维护，读出补回 UTC 时区，其余直传。"""
    return GymCard(
        id=int(row["id"]),
        member_id=int(row["member_id"]),
        product_id=int(row["product_id"]),
        kind=row["kind"],
        purchase_sale_item_id=row["purchase_sale_item_id"],
        gift_grant_id=row["gift_grant_id"],
        name=row["name"],
        status=row["status"],
        created_at=from_db_utc(row["created_at"]),
        updated_at=from_db_utc(row["updated_at"]),
    )


def _duration(row: dict) -> DurationGymCard:
    """期限卡子表：DATE 与整数列直传，不做时区处理。"""
    return DurationGymCard(
        gym_card_id=int(row["gym_card_id"]),
        member_id=int(row["member_id"]),
        kind=row["kind"],
        valid_days=int(row["valid_days"]),
        start_policy=row["start_policy"],
        valid_from=row["valid_from"],
        valid_until=row["valid_until"],
    )


def _visit(row: dict) -> VisitGymCard:
    """次卡子表：整数列直传，不做时区处理。"""
    return VisitGymCard(
        gym_card_id=int(row["gym_card_id"]),
        member_id=int(row["member_id"]),
        kind=row["kind"],
        total_entries=int(row["total_entries"]),
        remaining_entries=int(row["remaining_entries"]),
    )


def _origin(row: dict) -> PurchasedGymCardOriginView | GiftedGymCardOriginView:
    """按来源互斥检查判别来源：购买列非空走购买侧，否则走赠送侧。

    来源列缺失（JOIN 未配对）视为持久化完整性错误，抛 StorageError。
    """
    if row["purchase_sale_item_id"] is not None:
        if row["purchase_sale_order_id"] is None:
            raise StorageError("健身房卡购买来源缺失")
        return PurchasedGymCardOriginView(
            sale_order_id=int(row["purchase_sale_order_id"]),
            sale_item_id=int(row["purchase_sale_item_id"]),
        )
    if (
        row["gift_grant_id"] is None
        or row["trigger_sale_item_id"] is None
        or row["gift_rule_id"] is None
        or row["trigger_sale_order_id"] is None
    ):
        raise StorageError("健身房卡赠送来源缺失")
    return GiftedGymCardOriginView(
        gift_grant_id=int(row["gift_grant_id"]),
        trigger_sale_order_id=int(row["trigger_sale_order_id"]),
        trigger_sale_item_id=int(row["trigger_sale_item_id"]),
        gift_rule_id=int(row["gift_rule_id"]),
    )


def _aggregate(row: dict) -> GymCardAggregate:
    """把 JOIN 行装配成聚合：根记录、kind 对应的子表详情与来源。

    根行存在但 kind 对应的子表缺失视为持久化完整性错误（合同 12.5.4 口径）。
    """
    card = _card(row)
    duration = None
    visit = None
    if card.kind == "duration":
        if row["d_gym_card_id"] is None:
            raise StorageError("健身房卡详情缺失")
        duration = _duration({
            "gym_card_id": row["d_gym_card_id"],
            "member_id": row["member_id"],
            "kind": card.kind,
            "valid_days": row["valid_days"],
            "start_policy": row["start_policy"],
            "valid_from": row["valid_from"],
            "valid_until": row["valid_until"],
        })
    elif card.kind == "visit":
        if row["v_gym_card_id"] is None:
            raise StorageError("健身房卡详情缺失")
        visit = _visit({
            "gym_card_id": row["v_gym_card_id"],
            "member_id": row["member_id"],
            "kind": card.kind,
            "total_entries": row["total_entries"],
            "remaining_entries": row["remaining_entries"],
        })
    else:  # pragma: no cover - 根表 CHECK 限定 kind 只取两个值
        raise StorageError("健身房卡详情缺失")
    return GymCardAggregate(card=card, duration=duration, visit=visit, origin=_origin(row))
