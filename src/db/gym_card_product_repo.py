"""健身房卡产品数据访问。

仓储只使用调用方传入的会话：不提交、不输出提示、不把数据库异常翻译成业务异常。
未命中查询返回 ``None``，由服务层转换成业务异常。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.db.support import from_db_utc
from src.errors.storage import StorageError
from src.models.contracts import (
    DurationGymCardProductTerms,
    NamedQuery,
    VisitGymCardProductTerms,
)
from src.models.gym_card_product import (
    DurationGymCardProduct,
    GymCardProduct,
    VisitGymCardProduct,
)

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


_PRODUCT_COLUMNS = "id, kind, name, price, is_sale_enabled, created_at, updated_at"
_DURATION_COLUMNS = "product_id, kind, valid_days, start_policy, is_gift_enabled"
_VISIT_COLUMNS = "product_id, kind, total_entries"


class GymCardProductRepository:
    """健身房卡产品数据访问；只使用传入会话，不提交、不输出提示。

    返回 None 的查询由服务转换异常；写入失败交由服务清理事务。

    写入后的回读与 ``lock`` 里对匹配子表的校验都用锁定当前读（``FOR UPDATE``）。
    服务事务在取产品锁之前已经做过普通读（身份复核），在 REPEATABLE READ 下快照就此固定；
    写入的值与库里现值相同时行不会被本事务改写，普通读会回到旧快照，回读到过时的开关或条款。
    调用这些方法时本事务已持有产品行锁，锁定读不会再等待。
    """

    def __init__(self, session: Session) -> None:
        """接收业务服务当前事务所用的数据库会话。"""
        self._session = session

    # ---------------- 写入 ----------------

    def create_duration(self, terms: DurationGymCardProductTerms) -> DurationGymCardProduct:
        """创建期限型健身房卡产品；同一事务内先写根表再写子表，不自行提交。

        返回：DurationGymCardProduct（回读后的存储值）。
        """
        product_id = self._insert_root(
            kind="duration", name=terms.name, price=terms.price
        )
        self._execute(
            "INSERT INTO duration_gym_card_products "
            "(product_id, kind, valid_days, start_policy, is_gift_enabled) "
            "VALUES (:product_id, :kind, :valid_days, :start_policy, TRUE)",
            {
                "product_id": product_id,
                "kind": "duration",
                "valid_days": terms.valid_days,
                "start_policy": terms.start_policy,
            },
        )
        created = self._read_duration(product_id)
        if created is None:  # pragma: no cover - 子表写入后必然可读
            raise StorageError("保存期限卡产品失败")
        return created

    def create_visit(self, terms: VisitGymCardProductTerms) -> VisitGymCardProduct:
        """创建次卡型健身房卡产品；同一事务内先写根表再写子表，不自行提交。

        返回：VisitGymCardProduct（回读后的存储值）。
        """
        product_id = self._insert_root(
            kind="visit", name=terms.name, price=terms.price
        )
        self._execute(
            "INSERT INTO visit_gym_card_products (product_id, kind, total_entries) "
            "VALUES (:product_id, :kind, :total_entries)",
            {
                "product_id": product_id,
                "kind": "visit",
                "total_entries": terms.total_entries,
            },
        )
        created = self._read_visit(product_id)
        if created is None:  # pragma: no cover - 子表写入后必然可读
            raise StorageError("保存次卡产品失败")
        return created

    def update_duration_terms(
        self, product_id: int, terms: DurationGymCardProductTerms
    ) -> DurationGymCardProduct:
        """更新期限型产品条款：根表名称与价格、子表天数与生效策略；不自行提交。

        返回：DurationGymCardProduct（锁定回读的当前值，理由见类说明）。
        """
        self._update_root(product_id, name=terms.name, price=terms.price)
        self._execute(
            "UPDATE duration_gym_card_products "
            "SET valid_days = :valid_days, start_policy = :start_policy "
            "WHERE product_id = :product_id",
            {
                "product_id": product_id,
                "valid_days": terms.valid_days,
                "start_policy": terms.start_policy,
            },
        )
        updated = self._read_duration(product_id, for_update=True)
        if updated is None:
            raise StorageError("更新期限卡产品失败")
        return updated

    def update_visit_terms(
        self, product_id: int, terms: VisitGymCardProductTerms
    ) -> VisitGymCardProduct:
        """更新次卡型产品条款：根表名称与价格、子表总次数；不自行提交。

        返回：VisitGymCardProduct（锁定回读的当前值，理由见类说明）。
        """
        self._update_root(product_id, name=terms.name, price=terms.price)
        self._execute(
            "UPDATE visit_gym_card_products SET total_entries = :total_entries "
            "WHERE product_id = :product_id",
            {"product_id": product_id, "total_entries": terms.total_entries},
        )
        updated = self._read_visit(product_id, for_update=True)
        if updated is None:
            raise StorageError("更新次卡产品失败")
        return updated

    def set_sale_enabled(self, product_id: int, enabled: bool) -> GymCardProduct:
        """设置产品销售启用状态；不自行提交。

        返回：GymCardProduct（锁定回读的当前值，理由见类说明）。
        """
        self._execute(
            "UPDATE gym_card_products SET is_sale_enabled = :enabled WHERE id = :product_id",
            {"product_id": product_id, "enabled": enabled},
        )
        updated = self._read_root(product_id, for_update=True)
        if updated is None:
            raise StorageError("更新产品销售状态失败")
        return updated

    def set_duration_gift_enabled(
        self, product_id: int, enabled: bool
    ) -> DurationGymCardProduct:
        """设置期限型产品赠送启用状态；不自行提交。

        返回：DurationGymCardProduct（锁定回读的当前值，理由见类说明）。
        """
        self._execute(
            "UPDATE duration_gym_card_products SET is_gift_enabled = :enabled "
            "WHERE product_id = :product_id",
            {"product_id": product_id, "enabled": enabled},
        )
        updated = self._read_duration(product_id, for_update=True)
        if updated is None:
            raise StorageError("更新产品赠送状态失败")
        return updated

    # ---------------- 读取 ----------------

    def get(self, product_id: int) -> GymCardProduct | None:
        """查询根记录并按 12.5.4 校验与 kind 匹配的子表存在；未找到返回 None。

        缺少子表视为持久化完整性错误，抛 StorageError。
        """
        root = self._read_root(product_id)
        if root is None:
            return None
        self._require_child(root)
        return root

    def lock(self, product_id: int) -> GymCardProduct | None:
        """锁定并读取最新根记录，同时用当前读校验匹配子表存在；用于服务事务。"""
        root = self._read_root(product_id, for_update=True)
        if root is None:
            return None
        self._require_child(root, for_update=True)
        return root

    def get_duration(self, product_id: int) -> DurationGymCardProduct | None:
        """以普通一致性读查询期限型产品子表；未找到返回 None。

        供详情与列表查询使用，不加锁。
        """
        return self._read_duration(product_id)

    def get_visit(self, product_id: int) -> VisitGymCardProduct | None:
        """以普通一致性读查询次卡型产品子表；未找到返回 None。

        供详情与列表查询使用，不加锁。
        """
        return self._read_visit(product_id)

    def lock_duration(self, product_id: int) -> DurationGymCardProduct | None:
        """锁定并读取期限型产品；用于服务事务。"""
        return self._read_duration(product_id, for_update=True)

    def lock_visit(self, product_id: int) -> VisitGymCardProduct | None:
        """锁定并读取次卡型产品；用于服务事务。"""
        return self._read_visit(product_id, for_update=True)

    def durations(self, product_ids: list[int]) -> dict[int, DurationGymCardProduct]:
        """按编号批量读取期限型产品子表，供列表一次取齐条款。"""
        return {item.product_id: item for item in self._read_durations(product_ids)}

    def visits(self, product_ids: list[int]) -> dict[int, VisitGymCardProduct]:
        """按编号批量读取次卡型产品子表，供列表一次取齐条款。"""
        return {item.product_id: item for item in self._read_visits(product_ids)}

    def list(self, query: NamedQuery) -> tuple[list[GymCardProduct], int]:
        """按名称关键词与启用状态查询产品，返回 (当页记录, 总条数)。

        稳定排序：name ASC, id ASC；总数与分页使用同一组过滤条件。
        """
        where, params = _product_filters(query)
        total = self._fetch_scalar(
            f"SELECT COUNT(*) FROM gym_card_products{where}", params
        )
        paging = query.paging
        offset = (paging.page - 1) * paging.page_size
        rows = self._fetch_all(
            f"SELECT {_PRODUCT_COLUMNS} FROM gym_card_products{where} "
            "ORDER BY name ASC, id ASC LIMIT :limit OFFSET :offset",
            {**params, "limit": paging.page_size, "offset": offset},
        )
        return [_to_product(row) for row in rows], int(total or 0)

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

    def _insert_root(self, *, kind: str, name: str, price) -> int:
        from sqlalchemy import text

        result = self._session.execute(
            text(
                "INSERT INTO gym_card_products (kind, name, price, is_sale_enabled) "
                "VALUES (:kind, :name, :price, TRUE)"
            ),
            {"kind": kind, "name": name, "price": price},
        )
        product_id = result.lastrowid
        if not product_id:
            raise StorageError("保存健身房卡产品失败")
        return int(product_id)

    def _update_root(self, product_id: int, *, name: str, price) -> None:
        self._execute(
            "UPDATE gym_card_products SET name = :name, price = :price WHERE id = :product_id",
            {"product_id": product_id, "name": name, "price": price},
        )

    def _read_root(
        self, product_id: int, *, for_update: bool = False
    ) -> GymCardProduct | None:
        sql = f"SELECT {_PRODUCT_COLUMNS} FROM gym_card_products WHERE id = :product_id"
        if for_update:
            sql += " FOR UPDATE"
        row = self._fetch_one(sql, {"product_id": product_id})
        return None if row is None else _to_product(row)

    def _require_child(
        self, root: GymCardProduct, *, for_update: bool = False
    ) -> None:
        """按合同 12.5.4 校验子表与根记录一致：缺少匹配子表，或相反种类的子表也有行，
        都视为持久化完整性错误。

        子表外键 ``(product_id, kind)`` 引用根表 ``(id, kind)``，种类不匹配的并存行
        在正常路径上插不进去；对另一张子表的反向存在性检查是按合同保留的持久化
        完整性防御，不依赖外键是否生效。

        ``lock`` 调用时 ``for_update`` 为真：匹配子表用当前读。根记录是锁定读到的
        最新行，如果子表仍从快照读，快照早于该产品创建提交时（服务在取锁前做过
        普通读）会把刚提交的子表行判成缺失。反向检查保持普通读，它只是防御，
        用锁定读会在另一张子表的索引范围上加间隙锁。
        """
        if root.kind == "duration":
            child = self._read_duration(root.id, for_update=for_update)
            opposite = self._read_visit(root.id)
        else:
            child = self._read_visit(root.id, for_update=for_update)
            opposite = self._read_duration(root.id)
        if child is None:
            raise StorageError("健身房卡产品条款缺失")
        if opposite is not None:
            raise StorageError("健身房卡产品同时存在两种条款")

    def _read_durations(self, product_ids: list[int]) -> list[DurationGymCardProduct]:
        if not product_ids:
            return []
        from sqlalchemy import bindparam, text

        statement = text(
            f"SELECT {_DURATION_COLUMNS} FROM duration_gym_card_products "
            "WHERE product_id IN :ids"
        ).bindparams(bindparam("ids", expanding=True))
        rows = self._session.execute(statement, {"ids": list(product_ids)}).mappings().all()
        return [_to_duration(dict(row)) for row in rows]

    def _read_visits(self, product_ids: list[int]) -> list[VisitGymCardProduct]:
        if not product_ids:
            return []
        from sqlalchemy import bindparam, text

        statement = text(
            f"SELECT {_VISIT_COLUMNS} FROM visit_gym_card_products "
            "WHERE product_id IN :ids"
        ).bindparams(bindparam("ids", expanding=True))
        rows = self._session.execute(statement, {"ids": list(product_ids)}).mappings().all()
        return [_to_visit(dict(row)) for row in rows]

    def _read_duration(
        self, product_id: int, *, for_update: bool = False
    ) -> DurationGymCardProduct | None:
        sql = (
            f"SELECT {_DURATION_COLUMNS} FROM duration_gym_card_products "
            "WHERE product_id = :product_id"
        )
        if for_update:
            sql += " FOR UPDATE"
        row = self._fetch_one(sql, {"product_id": product_id})
        return None if row is None else _to_duration(row)

    def _read_visit(
        self, product_id: int, *, for_update: bool = False
    ) -> VisitGymCardProduct | None:
        sql = (
            f"SELECT {_VISIT_COLUMNS} FROM visit_gym_card_products "
            "WHERE product_id = :product_id"
        )
        if for_update:
            sql += " FOR UPDATE"
        row = self._fetch_one(sql, {"product_id": product_id})
        return None if row is None else _to_visit(row)


def _product_filters(query: NamedQuery) -> tuple[str, dict]:
    """把名称关键词与启用状态转换成 WHERE 子句与参数。"""
    conditions: list[str] = []
    params: dict = {}

    keyword = (query.keyword or "").strip()
    if keyword:
        conditions.append("name LIKE :keyword ESCAPE '\\\\'")
        params["keyword"] = f"%{_escape_like(keyword)}%"

    if query.is_active is not None:
        conditions.append("is_sale_enabled = :is_sale_enabled")
        params["is_sale_enabled"] = query.is_active

    where = "" if not conditions else " WHERE " + " AND ".join(conditions)
    return where, params


def _escape_like(value: str) -> str:
    """按字面量匹配关键词：转义 LIKE 的通配符与转义符本身。"""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _to_product(row: dict) -> GymCardProduct:
    """根记录：时间列按 UTC 补回时区，is_sale_enabled 由 TINYINT 归一为 bool。"""
    values = dict(row)
    for key in ("created_at", "updated_at"):
        value = values.get(key)
        if value is not None:
            values[key] = from_db_utc(value)
    values["is_sale_enabled"] = bool(values.get("is_sale_enabled"))
    return GymCardProduct(**values)


def _to_duration(row: dict) -> DurationGymCardProduct:
    """期限卡子表：is_gift_enabled 同样是 TINYINT，归一为 bool。"""
    values = dict(row)
    values["is_gift_enabled"] = bool(values.get("is_gift_enabled"))
    return DurationGymCardProduct(**values)


def _to_visit(row: dict) -> VisitGymCardProduct:
    return VisitGymCardProduct(**row)
