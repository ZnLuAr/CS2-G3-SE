"""收款持久化与筛选；事务由调用方管理。"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import Numeric, bindparam, text
from sqlalchemy.exc import SQLAlchemyError

from src.errors.storage import StorageError
from src.models.contracts import DateWindow, PaymentMethod, PaymentQuery, PaymentTotals, PaymentView

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


_SELECT = (
    "SELECT p.id, p.sale_order_id, p.member_id, p.amount, p.method, p.paid_at, "
    "p.operator_id, m.name AS member_name, a.username AS operator_username, "
    "pm.name AS operator_member_name, c.name AS operator_coach_name "
    "FROM payments p "
    "JOIN members m ON m.id = p.member_id "
    "JOIN accounts a ON a.id = p.operator_id "
    "LEFT JOIN member_account_links mal ON mal.account_id = p.operator_id "
    "LEFT JOIN members pm ON pm.id = mal.member_id "
    "LEFT JOIN coach_account_links cal ON cal.account_id = p.operator_id "
    "LEFT JOIN coaches c ON c.id = cal.coach_id"
)

# 按账号读取操作者显示名称的三个候选列；create 回读单表时单独使用这一组关联。
_OPERATOR_NAME_SELECT = (
    "SELECT a.username AS operator_username, pm.name AS operator_member_name, "
    "c.name AS operator_coach_name FROM accounts a "
    "LEFT JOIN member_account_links mal ON mal.account_id = a.id "
    "LEFT JOIN members pm ON pm.id = mal.member_id "
    "LEFT JOIN coach_account_links cal ON cal.account_id = a.id "
    "LEFT JOIN coaches c ON c.id = cal.coach_id"
)


def _utc_input(value: datetime) -> datetime:
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _utc_output(value: datetime | str) -> datetime:
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _operator_name(row: Any) -> str:
    # 逐级判断是否为 None，不用 or 连接：空串姓名也是有效值，不应落到下一级。
    if row["operator_member_name"] is not None:
        return row["operator_member_name"]
    if row["operator_coach_name"] is not None:
        return row["operator_coach_name"]
    return row["operator_username"]


def _view(row: Any) -> PaymentView:
    return PaymentView(
        id=row["id"], sale_order_id=row["sale_order_id"],
        member_id=row["member_id"], amount=Decimal(str(row["amount"])).quantize(
            Decimal("0.01")
        ), method=row["method"], paid_at=_utc_output(row["paid_at"]),
        operator_id=row["operator_id"], member_name=row["member_name"],
        operator_name=_operator_name(row),
    )


def _filters(query: PaymentQuery) -> tuple[str, dict[str, Any]]:
    clauses = ["1 = 1"]
    params: dict[str, Any] = {}
    if query.window is not None:
        clauses.extend(("p.paid_at >= :window_start", "p.paid_at < :window_end"))
        params.update(
            window_start=_utc_input(query.window.start),
            window_end=_utc_input(query.window.end),
        )
    if query.member_id is not None:
        clauses.append("p.member_id = :member_id")
        params["member_id"] = query.member_id
    if query.method is not None:
        clauses.append("p.method = :method")
        params["method"] = query.method
    return " AND ".join(clauses), params


class PaymentRepository:
    """收款数据访问；只使用传入会话，不提交、不输出提示。

    读取方法直接返回 PaymentView，会员姓名与操作者显示名称由同一条联表查询取得；
    create 只回读 payments 单表，会员姓名由调用方传入。查询未命中返回 None，
    由服务转换异常。
    """

    def __init__(self, session: Session) -> None:
        """接收业务服务当前事务所用的数据库会话。"""
        self._session = session

    def _rows(self, sql: str, params: dict[str, Any]) -> list[Any]:
        try:
            result = self._session.execute(text(sql), params)
            try:
                return result.mappings().all()
            finally:
                result.close()
        except SQLAlchemyError as exc:
            raise StorageError("读取收款记录失败") from exc

    def create(
        self,
        sale_order_id: int,
        member_id: int,
        amount: Decimal,
        method: PaymentMethod,
        paid_at: datetime,
        operator_id: int,
        *,
        member_name: str,
    ) -> PaymentView:
        """保存模拟实收并取得编号，与销售共用事务；会员姓名由调用方传入。

        插入后只回读 payments 单表，不联表会员：销售事务的读快照建立早于
        锁定会员行，联表的普通读看不到快照之后才提交的会员行，会把刚插入
        的收款漏掉；这一行是本事务自己写入的，单表普通读就能看到。操作者
        显示名称按账号单独读取，只用于展示、不加锁；账号行读不到按保存后
        读取失败处理。
        """
        statement = text(
            "INSERT INTO payments "
            "(sale_order_id, member_id, amount, method, paid_at, operator_id) "
            "VALUES (:sale_order_id, :member_id, :amount, :method, :paid_at, :operator_id)"
        ).bindparams(bindparam("amount", type_=Numeric(10, 2)))
        try:
            result = self._session.execute(statement, {
                "sale_order_id": sale_order_id, "member_id": member_id,
                "amount": amount, "method": method, "paid_at": _utc_input(paid_at),
                "operator_id": operator_id,
            })
            try:
                payment_id = result.lastrowid
            finally:
                result.close()
        except SQLAlchemyError as exc:
            raise StorageError("保存收款记录失败") from exc
        payment_rows = self._rows(
            "SELECT p.id, p.sale_order_id, p.member_id, p.amount, p.method, "
            "p.paid_at, p.operator_id FROM payments p WHERE p.id = :payment_id",
            {"payment_id": payment_id},
        )
        operator_rows = self._rows(
            f"{_OPERATOR_NAME_SELECT} WHERE a.id = :operator_id",
            {"operator_id": operator_id},
        )
        if not payment_rows or not operator_rows:
            raise StorageError("保存后未能读取收款记录")
        return _view({
            **payment_rows[0], **operator_rows[0], "member_name": member_name,
        })

    def get_by_order(self, sale_order_id: int) -> PaymentView | None:
        """按销售订单读取唯一收款。"""
        rows = self._rows(
            f"{_SELECT} WHERE p.sale_order_id = :order_id",
            {"order_id": sale_order_id},
        )
        return _view(rows[0]) if rows else None

    def get(self, payment_id: int) -> PaymentView | None:
        """按收款编号读取记录；不存在返回 None，由服务转换异常。"""
        rows = self._rows(
            f"{_SELECT} WHERE p.id = :payment_id",
            {"payment_id": payment_id},
        )
        return _view(rows[0]) if rows else None

    def list(self, query: PaymentQuery) -> tuple[list[PaymentView], int]:
        """按时间、会员和方式筛选，再按 paid_at、id 降序稳定分页，返回（当页记录, 总数）。"""
        where, params = _filters(query)
        total = self._rows(
            f"SELECT COUNT(*) AS total FROM payments p WHERE {where}", params,
        )[0]["total"]
        rows = self._rows(
            f"{_SELECT} WHERE {where} "
            "ORDER BY p.paid_at DESC, p.id DESC LIMIT :limit OFFSET :offset",
            {**params, "limit": query.paging.page_size,
             "offset": (query.paging.page - 1) * query.paging.page_size},
        )
        return [_view(row) for row in rows], int(total)

    def aggregate(self, window: DateWindow, method: PaymentMethod | None) -> PaymentTotals:
        """按窗口和收款方式汇总收入总额。"""
        where, params = _filters(PaymentQuery(window=window, method=method))
        row = self._rows(
            "SELECT COUNT(*) AS payment_count, COALESCE(SUM(amount), 0) AS total_amount "
            f"FROM payments p WHERE {where}", params,
        )[0]
        return PaymentTotals(
            payment_count=int(row["payment_count"]),
            total_amount=Decimal(str(row["total_amount"])).quantize(Decimal("0.01")),
        )

    def list_batch(
        self, query: PaymentQuery, *, after_id: int = 0, limit: int = 500,
    ) -> list[PaymentView]:
        """在当前快照按主键游标导出一批记录，保留列表全部筛选。"""
        where, params = _filters(query)
        rows = self._rows(
            f"{_SELECT} WHERE {where} AND p.id > :after_id "
            "ORDER BY p.id ASC LIMIT :limit",
            {**params, "after_id": after_id, "limit": limit},
        )
        return [_view(row) for row in rows]
