"""健身房卡（已购权益）数据访问；只使用传入会话，不提交、不输出提示。"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import TYPE_CHECKING

from src.db.support import from_db_utc
from src.errors.business import GymCardNotEligible
from src.errors.storage import StorageError
from src.models.contracts import (
    GiftedDurationGymCardCreate,
    GiftedGymCardOriginView,
    GymCardOriginView,
    GymCardQuery,
    GymCardStatus,
    PurchasedDurationGymCardCreate,
    PurchasedGymCardOriginView,
    PurchasedVisitGymCardCreate,
)
from src.models.gym_card import DurationGymCard, GymCard, GymCardAggregate, VisitGymCard

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

_ROOT_COLUMNS = (
    "id, member_id, product_id, kind, purchase_sale_item_id, gift_grant_id, "
    "name, status, created_at, updated_at"
)
_DURATION_COLUMNS = (
    "gym_card_id, member_id, kind, valid_days, start_policy, valid_from, valid_until"
)
_VISIT_COLUMNS = "gym_card_id, member_id, kind, total_entries, remaining_entries"


def _text(sql: str):
    from sqlalchemy import text

    return text(sql)


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _to_card(row) -> GymCard:
    values = dict(row)
    for key in ("created_at", "updated_at"):
        value = values.get(key)
        if value is not None:
            values[key] = from_db_utc(value)
    return GymCard(**values)


def _to_duration(row) -> DurationGymCard:
    return DurationGymCard(**dict(row))


def _to_visit(row) -> VisitGymCard:
    return VisitGymCard(**dict(row))


def _escape_like(value: str) -> str:
    """把 LIKE 通配符转成字面量。"""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class GymCardRepository:
    """健身房卡数据访问；返回 None 的查询由服务转换异常。"""

    def __init__(self, session: Session) -> None:
        """接收业务服务当前事务所用的数据库会话。"""
        self._session = session

    # ---------- 写入 ----------

    def _insert_root(
        self,
        *,
        member_id: int,
        product_id: int,
        kind: str,
        purchase_sale_item_id: int | None,
        gift_grant_id: int | None,
        name: str,
        status: GymCardStatus,
    ) -> int:
        now = _now()
        self._session.execute(
            _text(
                "INSERT INTO gym_cards (member_id, product_id, kind, purchase_sale_item_id, "
                "gift_grant_id, name, status, created_at, updated_at) VALUES "
                "(:member_id, :product_id, :kind, :purchase_sale_item_id, :gift_grant_id, "
                ":name, :status, :created_at, :updated_at)"
            ),
            {
                "member_id": member_id,
                "product_id": product_id,
                "kind": kind,
                "purchase_sale_item_id": purchase_sale_item_id,
                "gift_grant_id": gift_grant_id,
                "name": name,
                "status": status,
                "created_at": now,
                "updated_at": now,
            },
        )
        row = self._session.execute(_text("SELECT LAST_INSERT_ID()")).scalar()
        if row is None:
            raise StorageError("创建健身房卡失败")
        return int(row)

    def create_purchased_duration(
        self, data: PurchasedDurationGymCardCreate
    ) -> GymCardAggregate:
        """创建购买的期限型健身房卡；不自行提交。"""
        card_id = self._insert_root(
            member_id=data.member_id,
            product_id=data.product_id,
            kind="duration",
            purchase_sale_item_id=data.purchase_sale_item_id,
            gift_grant_id=None,
            name=data.name,
            status=data.status,
        )
        self._session.execute(
            _text(
                "INSERT INTO duration_gym_cards (gym_card_id, member_id, kind, valid_days, "
                "start_policy, valid_from, valid_until) VALUES (:gym_card_id, :member_id, "
                "'duration', :valid_days, :start_policy, :valid_from, :valid_until)"
            ),
            {
                "gym_card_id": card_id,
                "member_id": data.member_id,
                "valid_days": data.valid_days,
                "start_policy": data.start_policy,
                "valid_from": data.valid_from,
                "valid_until": data.valid_until,
            },
        )
        aggregate = self.get(card_id)
        if aggregate is None:
            raise StorageError("创建健身房卡失败")
        return aggregate

    def create_purchased_visit(
        self, data: PurchasedVisitGymCardCreate
    ) -> GymCardAggregate:
        """创建购买的次卡型健身房卡；不自行提交。"""
        card_id = self._insert_root(
            member_id=data.member_id,
            product_id=data.product_id,
            kind="visit",
            purchase_sale_item_id=data.purchase_sale_item_id,
            gift_grant_id=None,
            name=data.name,
            status=data.status,
        )
        self._session.execute(
            _text(
                "INSERT INTO visit_gym_cards (gym_card_id, member_id, kind, total_entries, "
                "remaining_entries) VALUES (:gym_card_id, :member_id, 'visit', "
                ":total_entries, :remaining_entries)"
            ),
            {
                "gym_card_id": card_id,
                "member_id": data.member_id,
                "total_entries": data.total_entries,
                "remaining_entries": data.remaining_entries,
            },
        )
        aggregate = self.get(card_id)
        if aggregate is None:
            raise StorageError("创建健身房卡失败")
        return aggregate

    def create_gifted_duration(
        self, data: GiftedDurationGymCardCreate
    ) -> GymCardAggregate:
        """创建赠送的期限型健身房卡；不自行提交。"""
        card_id = self._insert_root(
            member_id=data.member_id,
            product_id=data.product_id,
            kind="duration",
            purchase_sale_item_id=None,
            gift_grant_id=data.gift_grant_id,
            name=data.name,
            status=data.status,
        )
        self._session.execute(
            _text(
                "INSERT INTO duration_gym_cards (gym_card_id, member_id, kind, valid_days, "
                "start_policy, valid_from, valid_until) VALUES (:gym_card_id, :member_id, "
                "'duration', :valid_days, :start_policy, :valid_from, :valid_until)"
            ),
            {
                "gym_card_id": card_id,
                "member_id": data.member_id,
                "valid_days": data.valid_days,
                "start_policy": data.start_policy,
                "valid_from": data.valid_from,
                "valid_until": data.valid_until,
            },
        )
        aggregate = self.get(card_id)
        if aggregate is None:
            raise StorageError("创建健身房卡失败")
        return aggregate

    def set_status(self, gym_card_id: int, status: GymCardStatus) -> GymCard:
        """写卡状态并回读根记录；业务条件由服务检查，不提交。"""
        self._session.execute(
            _text(
                "UPDATE gym_cards SET status = :status, updated_at = :updated_at "
                "WHERE id = :gym_card_id"
            ),
            {"status": status, "updated_at": _now(), "gym_card_id": gym_card_id},
        )
        row = self._session.execute(
            _text(f"SELECT {_ROOT_COLUMNS} FROM gym_cards WHERE id = :gym_card_id"),
            {"gym_card_id": gym_card_id},
        ).mappings().first()
        if row is None:
            raise StorageError("更新健身房卡状态失败")
        return _to_card(row)

    def decrement_visit_entry(self, gym_card_id: int) -> VisitGymCard:
        """已持有次卡行锁时原子减一；余额为 0 时抛 GymCardNotEligible。"""
        result = self._session.execute(
            _text(
                "UPDATE visit_gym_cards SET remaining_entries = remaining_entries - 1 "
                "WHERE gym_card_id = :gym_card_id AND remaining_entries > 0"
            ),
            {"gym_card_id": gym_card_id},
        )
        if getattr(result, "rowcount", 1) == 0:
            raise GymCardNotEligible("次卡余额不足")
        card = self.lock_visit(gym_card_id)
        if card is None:
            raise StorageError("读取次卡失败")
        return card

    # ---------- 读取 ----------

    def _child_rows(self, card_ids: tuple[int, ...]) -> tuple[dict, dict]:
        if not card_ids:
            return {}, {}
        placeholders = ", ".join(f":id{i}" for i in range(len(card_ids)))
        params = {f"id{i}": value for i, value in enumerate(card_ids)}
        durations = self._session.execute(
            _text(
                f"SELECT {_DURATION_COLUMNS} FROM duration_gym_cards "
                f"WHERE gym_card_id IN ({placeholders})"
            ),
            params,
        ).mappings().all()
        visits = self._session.execute(
            _text(
                f"SELECT {_VISIT_COLUMNS} FROM visit_gym_cards "
                f"WHERE gym_card_id IN ({placeholders})"
            ),
            params,
        ).mappings().all()
        return (
            {row["gym_card_id"]: _to_duration(row) for row in durations},
            {row["gym_card_id"]: _to_visit(row) for row in visits},
        )

    def get(self, gym_card_id: int) -> GymCardAggregate | None:
        """查询健身房卡及对应类型详情；未找到返回 None。"""
        row = self._session.execute(
            _text(f"SELECT {_ROOT_COLUMNS} FROM gym_cards WHERE id = :gym_card_id"),
            {"gym_card_id": gym_card_id},
        ).mappings().first()
        if row is None:
            return None
        card = _to_card(row)
        durations, visits = self._child_rows((gym_card_id,))
        duration = durations.get(gym_card_id)
        visit = visits.get(gym_card_id)
        if card.kind == "duration" and duration is None:
            raise StorageError("期限卡缺少类型详情")
        if card.kind == "visit" and visit is None:
            raise StorageError("次卡缺少类型详情")
        return GymCardAggregate(card=card, duration=duration, visit=visit)

    def lock(self, gym_card_id: int) -> GymCard | None:
        """锁定并读取最新卡根记录；用于服务事务。"""
        row = self._session.execute(
            _text(
                f"SELECT {_ROOT_COLUMNS} FROM gym_cards WHERE id = :gym_card_id FOR UPDATE"
            ),
            {"gym_card_id": gym_card_id},
        ).mappings().first()
        return None if row is None else _to_card(row)

    def lock_duration(self, gym_card_id: int) -> DurationGymCard | None:
        """锁定并读取期限卡详情。"""
        row = self._session.execute(
            _text(
                f"SELECT {_DURATION_COLUMNS} FROM duration_gym_cards "
                "WHERE gym_card_id = :gym_card_id FOR UPDATE"
            ),
            {"gym_card_id": gym_card_id},
        ).mappings().first()
        return None if row is None else _to_duration(row)

    def lock_visit(self, gym_card_id: int) -> VisitGymCard | None:
        """锁定并读取次卡详情。"""
        row = self._session.execute(
            _text(
                f"SELECT {_VISIT_COLUMNS} FROM visit_gym_cards "
                "WHERE gym_card_id = :gym_card_id FOR UPDATE"
            ),
            {"gym_card_id": gym_card_id},
        ).mappings().first()
        return None if row is None else _to_visit(row)

    def lock_member_duration_cards_affecting_start(
        self, member_id: int
    ) -> list[DurationGymCard]:
        """按卡编号升序锁定会员所有未作废期限卡，用于接续起始日期。"""
        rows = self._session.execute(
            _text(
                "SELECT d.gym_card_id, d.member_id, d.kind, d.valid_days, d.start_policy, "
                "d.valid_from, d.valid_until FROM duration_gym_cards d "
                "JOIN gym_cards g ON g.id = d.gym_card_id "
                "WHERE d.member_id = :member_id AND g.status = 'active' "
                "ORDER BY d.gym_card_id ASC FOR UPDATE"
            ),
            {"member_id": member_id},
        ).mappings().all()
        return [_to_duration(row) for row in rows]

    def latest_term_end_locked(self, member_id: int) -> date | None:
        """锁定并返回会员未作废期限卡的最大 valid_until。"""
        row = self._session.execute(
            _text(
                "SELECT d.valid_until FROM duration_gym_cards d "
                "JOIN gym_cards g ON g.id = d.gym_card_id "
                "WHERE d.member_id = :member_id AND g.status = 'active' "
                "ORDER BY d.valid_until DESC LIMIT 1 FOR UPDATE"
            ),
            {"member_id": member_id},
        ).first()
        return None if row is None else row[0]

    def list(self, query: GymCardQuery) -> tuple[list[GymCardAggregate], int]:
        """按筛选条件分页读取卡聚合；总数与分页各自一次查询，子表批量读取。"""
        where, params = _filters(query)
        joins = (
            " LEFT JOIN duration_gym_cards d ON d.gym_card_id = g.id "
            " LEFT JOIN visit_gym_cards v ON v.gym_card_id = g.id "
        )
        total = self._session.execute(
            _text(f"SELECT COUNT(*) FROM gym_cards g{joins} WHERE {where}"), params
        ).scalar()
        rows = self._session.execute(
            _text(
                f"SELECT g.{_ROOT_COLUMNS.replace(', ', ', g.')} FROM gym_cards g{joins} "
                f"WHERE {where} ORDER BY g.id DESC LIMIT :limit OFFSET :offset"
            ),
            {
                **params,
                "limit": query.paging.page_size,
                "offset": (query.paging.page - 1) * query.paging.page_size,
            },
        ).mappings().all()
        ids = tuple(row["id"] for row in rows)
        durations, visits = self._child_rows(ids)
        aggregates = []
        for row in rows:
            card = _to_card(row)
            duration = durations.get(card.id)
            visit = visits.get(card.id)
            if card.kind == "duration" and duration is None:
                raise StorageError("期限卡缺少类型详情")
            if card.kind == "visit" and visit is None:
                raise StorageError("次卡缺少类型详情")
            aggregates.append(
                GymCardAggregate(card=card, duration=duration, visit=visit)
            )
        return aggregates, int(total or 0)

    def list_eligible_ids(
        self, member_id: int, business_date: date
    ) -> tuple[int, ...]:
        """返回指定业务日期可用的卡编号：有效期限卡与有余额次卡，按编号升序。"""
        rows = self._session.execute(
            _text(
                "SELECT g.id FROM gym_cards g "
                "LEFT JOIN duration_gym_cards d ON d.gym_card_id = g.id "
                "LEFT JOIN visit_gym_cards v ON v.gym_card_id = g.id "
                "WHERE g.member_id = :member_id AND g.status = 'active' AND ("
                "  (g.kind = 'duration' AND d.valid_from <= :business_date "
                "   AND d.valid_until > :business_date)"
                "  OR (g.kind = 'visit' AND v.remaining_entries > 0)"
                ") ORDER BY g.id ASC"
            ),
            {"member_id": member_id, "business_date": business_date},
        ).all()
        return tuple(int(row[0]) for row in rows)

    def origins(self, gym_card_ids: tuple[int, ...]) -> dict[int, GymCardOriginView]:
        """批量读取卡的购买或赠送来源，供服务构造 GymCardView 的 origin。"""
        if not gym_card_ids:
            return {}
        placeholders = ", ".join(f":id{i}" for i in range(len(gym_card_ids)))
        params = {f"id{i}": value for i, value in enumerate(gym_card_ids)}
        rows = self._session.execute(
            _text(
                "SELECT g.id AS gym_card_id, g.purchase_sale_item_id, si.sale_order_id AS purchase_order_id, "
                "gg.id AS gift_grant_id, gg.gift_rule_id, "
                "gsi.sale_order_id AS trigger_order_id, gg.trigger_sale_item_id "
                "FROM gym_cards g "
                "LEFT JOIN sale_items si ON si.id = g.purchase_sale_item_id "
                "LEFT JOIN gift_grants gg ON gg.id = g.gift_grant_id "
                "LEFT JOIN sale_items gsi ON gsi.id = gg.trigger_sale_item_id "
                f"WHERE g.id IN ({placeholders})"
            ),
            params,
        ).mappings().all()
        result: dict[int, GymCardOriginView] = {}
        for row in rows:
            if row["gift_grant_id"] is not None:
                result[row["gym_card_id"]] = GiftedGymCardOriginView(
                    gift_grant_id=row["gift_grant_id"],
                    trigger_sale_order_id=row["trigger_order_id"],
                    trigger_sale_item_id=row["trigger_sale_item_id"],
                    gift_rule_id=row["gift_rule_id"],
                )
            else:
                result[row["gym_card_id"]] = PurchasedGymCardOriginView(
                    sale_order_id=row["purchase_order_id"],
                    sale_item_id=row["purchase_sale_item_id"],
                )
        return result


def _filters(query: GymCardQuery) -> tuple[str, dict]:
    """按 GymCardQuery 生成 WHERE 片段与绑定参数。"""
    clauses: list[str] = ["1 = 1"]
    params: dict = {}
    if query.member_id is not None:
        clauses.append("g.member_id = :member_id")
        params["member_id"] = query.member_id
    if query.kind is not None:
        clauses.append("g.kind = :kind")
        params["kind"] = query.kind
    if query.status is not None:
        clauses.append("g.status = :status")
        params["status"] = query.status
    if query.origin_kind == "purchase":
        clauses.append("g.purchase_sale_item_id IS NOT NULL")
    elif query.origin_kind == "gift":
        clauses.append("g.gift_grant_id IS NOT NULL")
    if query.valid_on is not None:
        clauses.append(
            "((g.kind = 'duration' AND d.valid_from <= :valid_on "
            "AND d.valid_until > :valid_on) OR (g.kind = 'visit' "
            "AND v.remaining_entries > 0))"
        )
        params["valid_on"] = query.valid_on
    if query.expires_before is not None:
        clauses.append("(g.kind = 'duration' AND d.valid_until <= :expires_before)")
        params["expires_before"] = query.expires_before
    return " AND ".join(clauses), params
