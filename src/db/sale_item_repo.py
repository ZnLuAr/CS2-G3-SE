"""销售项目数据访问。

仓储只使用调用方传入的会话：不提交、不输出提示、不把数据库异常翻译成业务异常；
完整性错误（含唯一键冲突）原样抛出，由用例层按合同 12.7.3 处理。
"""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, Sequence

from sqlalchemy import Numeric, bindparam, text

from src.errors import StorageError
from src.models.contracts import (
    GymCardSaleItemProductSnapshot,
    LessonPackageSaleItemProductSnapshot,
)
from src.models.sale_item import SaleItem

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


_ITEM_COLUMNS = (
    "id, sale_order_id, member_id, kind, product_name, quantity, unit_price, line_amount"
)

# 批量查询把 sale_items 别名为 si，列名逐个限定以免歧义。
_ITEM_COLUMNS_QUALIFIED = (
    "si.id, si.sale_order_id, si.member_id, si.kind, si.product_name, "
    "si.quantity, si.unit_price, si.line_amount"
)


def _item(row: dict) -> SaleItem:
    """把销售项目行转换为模型；金额列按两位小数还原。"""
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


class SaleItemRepository:
    """销售项目数据访问；只使用传入会话，不提交、不输出提示。

    一次销售在同一调用里写销售项目主行与种类子表（产品名称快照在主行，
    产品编号在子表，两张子表以复合外键回指主行）。返回 None 的查询由服务
    转换异常；写入失败交由服务清理事务。
    """

    def __init__(self, session: Session) -> None:
        """接收业务服务当前事务所用的数据库会话。"""
        self._session = session

    def create_gym_card_item(
        self,
        sale_order_id: int,
        member_id: int,
        product_id: int,
        product_snapshot: GymCardSaleItemProductSnapshot,
        price: Decimal,
    ) -> SaleItem:
        """创建健身房卡销售项目；不自行提交。

        主行 kind 写死 'gym_card'、quantity 写死 1、单价与行金额同值；
        子表 gym_card_sale_items 持有产品编号，回指主行。写入后回读主行。
        """
        statement = text(
            "INSERT INTO sale_items "
            "(sale_order_id, member_id, kind, product_name, quantity, unit_price, line_amount) "
            "VALUES (:sale_order_id, :member_id, 'gym_card', :product_name, 1, "
            ":unit_price, :line_amount)"
        ).bindparams(
            bindparam("unit_price", type_=Numeric(10, 2)),
            bindparam("line_amount", type_=Numeric(10, 2)),
        )
        sale_item_id = self._insert_and_get_id(statement, {
            "sale_order_id": sale_order_id, "member_id": member_id,
            "product_name": product_snapshot.product_name,
            "unit_price": price, "line_amount": price,
        })
        self._session.execute(
            text(
                "INSERT INTO gym_card_sale_items "
                "(sale_item_id, member_id, kind, gym_card_product_id) "
                "VALUES (:sale_item_id, :member_id, 'gym_card', :gym_card_product_id)"
            ),
            {
                "sale_item_id": sale_item_id, "member_id": member_id,
                "gym_card_product_id": product_id,
            },
        )
        return self._read_back(sale_item_id)

    def create_lesson_package_item(
        self,
        sale_order_id: int,
        member_id: int,
        product_id: int,
        product_snapshot: LessonPackageSaleItemProductSnapshot,
        price: Decimal,
    ) -> SaleItem:
        """创建私教课包销售项目；不自行提交。

        主行 kind 写死 'lesson_package'；子表 lesson_package_sale_items 持有
        产品编号，回指主行。写入后回读主行。
        """
        statement = text(
            "INSERT INTO sale_items "
            "(sale_order_id, member_id, kind, product_name, quantity, unit_price, line_amount) "
            "VALUES (:sale_order_id, :member_id, 'lesson_package', :product_name, 1, "
            ":unit_price, :line_amount)"
        ).bindparams(
            bindparam("unit_price", type_=Numeric(10, 2)),
            bindparam("line_amount", type_=Numeric(10, 2)),
        )
        sale_item_id = self._insert_and_get_id(statement, {
            "sale_order_id": sale_order_id, "member_id": member_id,
            "product_name": product_snapshot.product_name,
            "unit_price": price, "line_amount": price,
        })
        self._session.execute(
            text(
                "INSERT INTO lesson_package_sale_items "
                "(sale_item_id, member_id, kind, lesson_package_product_id) "
                "VALUES (:sale_item_id, :member_id, 'lesson_package', "
                ":lesson_package_product_id)"
            ),
            {
                "sale_item_id": sale_item_id, "member_id": member_id,
                "lesson_package_product_id": product_id,
            },
        )
        return self._read_back(sale_item_id)

    def list_for_order(self, order_id: int) -> list[SaleItem]:
        """查询指定订单的全部销售项目，按项目编号升序返回。"""
        rows = self._session.execute(
            text(f"SELECT {_ITEM_COLUMNS} FROM sale_items "
                 "WHERE sale_order_id = :order_id ORDER BY id"),
            {"order_id": order_id},
        ).mappings().all()
        return [_item(dict(row)) for row in rows]

    def list_by_ids(self, sale_item_ids: Sequence[int]) -> list[SaleItem]:
        """按销售项目编号批量读取，按 id 升序返回；空输入返回空列表。"""
        if not sale_item_ids:
            return []
        statement = text(
            f"SELECT {_ITEM_COLUMNS_QUALIFIED} FROM sale_items si "
            "WHERE si.id IN :sale_item_ids ORDER BY si.id"
        ).bindparams(bindparam("sale_item_ids", expanding=True))
        rows = self._session.execute(
            statement, {"sale_item_ids": list(sale_item_ids)},
        ).mappings().all()
        return [_item(dict(row)) for row in rows]

    # ---------------- 内部 ----------------

    def _insert_and_get_id(self, statement, params: dict) -> int:
        """执行主行写入并取自增编号；驱动未返回编号视为保存失败。"""
        result = self._session.execute(statement, params)
        sale_item_id = result.lastrowid
        if not sale_item_id:
            raise StorageError("保存销售项目失败")
        return int(sale_item_id)

    def _read_back(self, sale_item_id: int) -> SaleItem:
        """按编号回读刚写入的主行；同一会话可见本事务未提交行。"""
        row = self._session.execute(
            text(f"SELECT {_ITEM_COLUMNS} FROM sale_items WHERE id = :sale_item_id"),
            {"sale_item_id": sale_item_id},
        ).mappings().first()
        if row is None:  # pragma: no cover - 同一会话内刚写入必然可读
            raise StorageError("保存销售项目失败")
        return _item(dict(row))
