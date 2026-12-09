"""销售订单数据访问。

仓储只使用调用方传入的会话：不提交、不输出提示、不把数据库异常翻译成业务异常；
完整性错误（含唯一键冲突）原样抛出，由用例层按合同 12.7.3 处理。
未命中查询返回 ``None``，由服务层转换成业务异常。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import Numeric, bindparam, text

from src.db.gym_card_repo import _AGGREGATE_COLUMNS, _AGGREGATE_FROM, _aggregate
from src.db.payment_repo import PaymentRepository
from src.db.support import from_db_utc, to_db_utc
from src.errors import StorageError
from src.models.contracts import SaleKind, SaleOrderQuery
from src.models.gift_grant import GiftGrant
from src.models.lesson_package import LessonPackage
from src.models.sale_item import SaleItem
from src.models.sale_order import SaleOrder, SaleOrderAggregate

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


_ORDER_COLUMNS = "id, member_id, kind, total_amount, sold_at, operator_id, created_at"
_ITEM_COLUMNS = (
    "si.id, si.sale_order_id, si.member_id, si.kind, si.product_name, "
    "si.quantity, si.unit_price, si.line_amount"
)
_GRANT_COLUMNS = (
    "gg.id, gg.trigger_sale_item_id, gg.trigger_product_id, gg.gift_rule_id, gg.member_id, "
    "gg.reward_gym_card_product_id, gg.gift_rule_version, gg.activation_policy, "
    "gg.reward_product_name, gg.reward_valid_days, gg.sequence, gg.granted_at, gg.created_at"
)
_LESSON_PACKAGE_COLUMNS = (
    "lp.id, lp.member_id, lp.product_id, lp.purchase_sale_item_id, lp.name, "
    "lp.total_lessons, lp.remaining_lessons, lp.reserved_lessons, lp.available_lessons, "
    "lp.valid_from, lp.valid_until, lp.status, lp.created_at, lp.updated_at"
)


def _order(row: dict) -> SaleOrder:
    """把订单行转换为模型；数据库以无时区 DATETIME(6) 存 UTC，读取时补回时区。"""
    return SaleOrder(
        id=int(row["id"]),
        member_id=int(row["member_id"]),
        kind=row["kind"],
        total_amount=Decimal(str(row["total_amount"])).quantize(Decimal("0.01")),
        sold_at=from_db_utc(row["sold_at"]),
        operator_id=int(row["operator_id"]),
        created_at=from_db_utc(row["created_at"]),
    )


def _item(row: dict) -> SaleItem:
    """把销售项目行转换为模型；金额列按两位小数还原，时间列不存在。"""
    return SaleItem(
        id=int(row["id"]),
        sale_order_id=int(row["sale_order_id"]),
        member_id=int(row["member_id"]),
        kind=row["kind"],
        product_name=row["product_name"],
        quantity=int(row["quantity"]),
        unit_price=Decimal(str(row["unit_price"])).quantize(Decimal("0.01")),
        line_amount=Decimal(str(row["line_amount"])).quantize(Decimal("0.01")),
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


def _package(row: dict) -> LessonPackage:
    """把课包行转换为模型；available_lessons 是数据库生成列，直接读取。"""
    return LessonPackage(
        id=int(row["id"]),
        member_id=int(row["member_id"]),
        product_id=int(row["product_id"]),
        purchase_sale_item_id=int(row["purchase_sale_item_id"]),
        name=row["name"],
        total_lessons=int(row["total_lessons"]),
        remaining_lessons=int(row["remaining_lessons"]),
        reserved_lessons=int(row["reserved_lessons"]),
        available_lessons=None if row["available_lessons"] is None else int(row["available_lessons"]),
        valid_from=row["valid_from"],
        valid_until=row["valid_until"],
        status=row["status"],
        created_at=from_db_utc(row["created_at"]),
        updated_at=from_db_utc(row["updated_at"]),
    )


def _order_filters(query: SaleOrderQuery) -> tuple[str, dict[str, Any]]:
    """把订单查询条件转换成 WHERE 子句与绑定参数；时间窗口左闭右开。"""
    clauses = ["1 = 1"]
    params: dict[str, Any] = {}
    if query.member_id is not None:
        clauses.append("member_id = :member_id")
        params["member_id"] = query.member_id
    if query.kind is not None:
        clauses.append("kind = :kind")
        params["kind"] = query.kind
    if query.operator_id is not None:
        clauses.append("operator_id = :operator_id")
        params["operator_id"] = query.operator_id
    if query.window is not None:
        clauses.extend(("sold_at >= :window_start", "sold_at < :window_end"))
        params.update(
            window_start=to_db_utc(query.window.start),
            window_end=to_db_utc(query.window.end),
        )
    return " AND ".join(clauses), params


class SaleOrderRepository:
    """销售订单数据访问；只使用传入会话，不提交、不输出提示。

    返回 None 的查询由服务转换异常；写入失败交由服务清理事务。
    """

    def __init__(self, session: Session) -> None:
        """接收业务服务当前事务所用的数据库会话。"""
        self._session = session

    def create(
        self,
        member_id: int,
        kind: SaleKind,
        total_amount: Decimal,
        sold_at: datetime,
        operator_id: int,
    ) -> SaleOrder:
        """创建销售订单；不自行提交。

        sold_at 带时区入参，写入前换算为 UTC；total_amount 按两位小数绑定。
        插入后回读整行，返回数据库实际保存的值。
        """
        statement = text(
            "INSERT INTO sale_orders (member_id, kind, total_amount, sold_at, operator_id) "
            "VALUES (:member_id, :kind, :total_amount, :sold_at, :operator_id)"
        ).bindparams(bindparam("total_amount", type_=Numeric(10, 2)))
        result = self._session.execute(statement, {
            "member_id": member_id, "kind": kind, "total_amount": total_amount,
            "sold_at": to_db_utc(sold_at), "operator_id": operator_id,
        })
        order_id = result.lastrowid
        if not order_id:
            raise StorageError("保存销售订单失败")
        created = self.get(int(order_id))
        if created is None:  # pragma: no cover - 同一会话内刚写入必然可读
            raise StorageError("保存销售订单失败")
        return created

    def get(self, order_id: int) -> SaleOrder | None:
        """按编号读取订单整行；未找到返回 None，由服务转成异常。"""
        row = self._fetch_one(
            f"SELECT {_ORDER_COLUMNS} FROM sale_orders WHERE id = :order_id",
            {"order_id": order_id},
        )
        return None if row is None else _order(row)

    def get_detail(self, order_id: int) -> SaleOrderAggregate | None:
        """按编号一次装载订单、销售项目、唯一付款、卡、课包与赠送记录。

        使用固定 JOIN 与有界批量查询，不在循环中逐项查询（合同 12.5.9）；
        卡行复用健身房卡仓储的固定六表 JOIN，把购买或赠送来源装进聚合（合同 12.9.2）。
        订单存在但缺少收款记录属于持久化完整性错误，抛 StorageError。

        返回：SaleOrderAggregate | None。
        """
        order = self.get(order_id)
        if order is None:
            return None
        item_rows = self._fetch_all(
            f"SELECT {_ITEM_COLUMNS} FROM sale_items si "
            "WHERE si.sale_order_id = :order_id ORDER BY si.id",
            {"order_id": order_id},
        )
        items = [_item(row) for row in item_rows]
        item_ids = [item.id for item in items]
        payment = PaymentRepository(self._session).get_by_order(order_id)
        if payment is None:
            raise StorageError("订单缺少收款记录")
        grants = self._load_grants(item_ids)
        grant_ids = [grant.id for grant in grants]
        gym_cards = self._load_gym_cards(item_ids, grant_ids)
        package_rows = self._fetch_all(
            "SELECT " + _LESSON_PACKAGE_COLUMNS + " FROM lesson_packages lp "
            "WHERE lp.purchase_sale_item_id IN :item_ids ORDER BY lp.id",
            {"item_ids": item_ids},
            expanding=("item_ids",),
        )
        lesson_packages = [_package(row) for row in package_rows]
        return SaleOrderAggregate(
            order=order,
            items=tuple(items),
            payment=payment,
            gym_cards=tuple(gym_cards),
            lesson_packages=tuple(lesson_packages),
            gift_grants=tuple(grants),
        )

    def list(self, query: SaleOrderQuery) -> tuple[list[SaleOrder], int]:
        """按条件分页查询订单，返回（当页记录, 总数）。

        排序 `sold_at DESC, id DESC` 双键稳定倒序；总数与当页使用同一组过滤条件
        （合同 12.9.1）。时间窗口左闭右开。
        """
        where, params = _order_filters(query)
        total = self._fetch_scalar(
            f"SELECT COUNT(*) FROM sale_orders WHERE {where}", params,
        )
        paging = query.paging
        rows = self._fetch_all(
            f"SELECT {_ORDER_COLUMNS} FROM sale_orders WHERE {where} "
            "ORDER BY sold_at DESC, id DESC LIMIT :limit OFFSET :offset",
            {**params, "limit": paging.page_size,
             "offset": (paging.page - 1) * paging.page_size},
        )
        return [_order(row) for row in rows], int(total or 0)

    # ---------------- 内部 ----------------

    def _load_grants(self, item_ids: list[int]) -> list[GiftGrant]:
        """按触发销售项目批量装载赠送记录；同一订单内按 sequence、id 稳定排序。"""
        if not item_ids:
            return []
        rows = self._fetch_all(
            f"SELECT {_GRANT_COLUMNS} FROM gift_grants gg "
            "WHERE gg.trigger_sale_item_id IN :item_ids ORDER BY gg.sequence, gg.id",
            {"item_ids": item_ids},
            expanding=("item_ids",),
        )
        return [_grant(row) for row in rows]

    def _load_gym_cards(self, item_ids: list[int], grant_ids: list[int]) -> list:
        """按购买销售项目与赠送记录批量装载卡聚合。

        复用健身房卡仓储的固定 JOIN（根表、类型子表、购买来源、赠送记录及其触发
        销售项目），来源互斥保证同一行至多命中一个分支；无赠送记录时只按购买侧查询。
        """
        if not item_ids:
            return []
        sql = (
            f"SELECT {_AGGREGATE_COLUMNS} {_AGGREGATE_FROM} "
            "WHERE gc.purchase_sale_item_id IN :item_ids"
        )
        params: dict[str, Any] = {"item_ids": item_ids}
        expanding: tuple[str, ...] = ("item_ids",)
        if grant_ids:
            sql += " OR gc.gift_grant_id IN :grant_ids"
            params["grant_ids"] = grant_ids
            expanding = ("item_ids", "grant_ids")
        sql += " ORDER BY gc.id"
        return [_aggregate(row) for row in self._fetch_all(sql, params, expanding=expanding)]

    def _fetch_one(self, sql: str, params: dict) -> dict | None:
        row = self._session.execute(text(sql), params).mappings().first()
        return None if row is None else dict(row)

    def _fetch_all(self, sql: str, params: dict, *, expanding: tuple[str, ...] = ()) -> list[dict]:
        statement = text(sql)
        if expanding:
            statement = statement.bindparams(
                *(bindparam(name, expanding=True) for name in expanding)
            )
        rows = self._session.execute(statement, params).mappings().all()
        return [dict(row) for row in rows]

    def _fetch_scalar(self, sql: str, params: dict):
        return self._session.execute(text(sql), params).scalar_one()
