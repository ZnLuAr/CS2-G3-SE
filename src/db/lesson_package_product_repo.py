"""私教课包产品数据访问。

仓储只使用调用方传入的会话：不提交、不输出提示、不把数据库异常翻译成业务异常。
未命中查询返回 ``None``，由服务层转换成业务异常。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.db.support import from_db_utc
from src.errors.storage import StorageError
from src.models.contracts import LessonPackageProductTerms, NamedQuery
from src.models.lesson_package_product import LessonPackageProduct

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


_COLUMNS = (
    "id, name, price, lesson_credits, valid_days, is_sale_enabled, created_at, updated_at"
)


class LessonPackageProductRepository:
    """私教课包产品数据访问；只使用传入会话，不提交、不输出提示。

    返回 None 的查询由服务转换异常；写入失败交由服务清理事务。
    """

    def __init__(self, session: Session) -> None:
        """接收业务服务当前事务所用的数据库会话。"""
        self._session = session

    def create(self, terms: LessonPackageProductTerms) -> LessonPackageProduct:
        """创建私教课包产品；不自行提交，创建后回读整行。

        返回：LessonPackageProduct。
        """
        from sqlalchemy import text

        result = self._session.execute(
            text(
                "INSERT INTO lesson_package_products "
                "(name, price, lesson_credits, valid_days, is_sale_enabled) "
                "VALUES (:name, :price, :lesson_credits, :valid_days, TRUE)"
            ),
            {
                "name": terms.name,
                "price": terms.price,
                "lesson_credits": terms.lesson_credits,
                "valid_days": terms.valid_days,
            },
        )
        product_id = result.lastrowid
        if not product_id:
            raise StorageError("保存私教课包产品失败")
        created = self.get(int(product_id))
        if created is None:  # pragma: no cover - 刚写入必然可读
            raise StorageError("保存私教课包产品失败")
        return created

    def get(self, product_id: int) -> LessonPackageProduct | None:
        """查询私教课包产品详情；未找到返回 None。"""
        row = self._fetch_one(
            f"SELECT {_COLUMNS} FROM lesson_package_products WHERE id = :product_id",
            {"product_id": product_id},
        )
        return None if row is None else _to_product(row)

    def lock(self, product_id: int) -> LessonPackageProduct | None:
        """锁定并读取最新产品记录；用于服务事务。"""
        row = self._fetch_one(
            f"SELECT {_COLUMNS} FROM lesson_package_products "
            "WHERE id = :product_id FOR UPDATE",
            {"product_id": product_id},
        )
        return None if row is None else _to_product(row)

    def list(self, query: NamedQuery) -> tuple[list[LessonPackageProduct], int]:
        """按名称关键词与启用状态查询产品，返回 (当页记录, 总条数)。

        稳定排序：name ASC, id ASC；总数与分页使用同一组过滤条件。
        """
        where, params = _filters(query)
        total = self._fetch_scalar(
            f"SELECT COUNT(*) FROM lesson_package_products{where}", params
        )
        paging = query.paging
        offset = (paging.page - 1) * paging.page_size
        rows = self._fetch_all(
            f"SELECT {_COLUMNS} FROM lesson_package_products{where} "
            "ORDER BY name ASC, id ASC LIMIT :limit OFFSET :offset",
            {**params, "limit": paging.page_size, "offset": offset},
        )
        return [_to_product(row) for row in rows], int(total or 0)

    def update_terms(
        self,
        product_id: int,
        terms: LessonPackageProductTerms,
    ) -> LessonPackageProduct:
        """更新产品条款；不自行提交，更新后锁定回读整行。

        返回：LessonPackageProduct。回读用当前读：服务事务在取锁前做过普通读，快照已固定；
        写入的值与现值相同时行不被本事务改写，普通读会回到旧快照。本事务已持有产品行锁，
        锁定读不会再等待。
        """
        self._execute(
            "UPDATE lesson_package_products SET name = :name, price = :price, "
            "lesson_credits = :lesson_credits, valid_days = :valid_days "
            "WHERE id = :product_id",
            {
                "product_id": product_id,
                "name": terms.name,
                "price": terms.price,
                "lesson_credits": terms.lesson_credits,
                "valid_days": terms.valid_days,
            },
        )
        updated = self.lock(product_id)
        if updated is None:
            raise StorageError("更新私教课包产品失败")
        return updated

    def set_sale_enabled(
        self, product_id: int, enabled: bool
    ) -> LessonPackageProduct:
        """设置产品销售启用状态；不自行提交，更新后锁定回读整行（理由同 update_terms）。

        返回：LessonPackageProduct。
        """
        self._execute(
            "UPDATE lesson_package_products SET is_sale_enabled = :enabled "
            "WHERE id = :product_id",
            {"product_id": product_id, "enabled": enabled},
        )
        updated = self.lock(product_id)
        if updated is None:
            raise StorageError("更新私教课包产品销售状态失败")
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


def _filters(query: NamedQuery) -> tuple[str, dict]:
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


def _to_product(values: dict) -> LessonPackageProduct:
    """把数据库行转换为存储模型；时间列按 UTC 补回时区，布尔列归一为 bool。

    MySQL 的 BOOLEAN 实际是 TINYINT(1)，驱动返回 int；视图声明为 bool，
    这里统一转换，避免出现 1/0 而不是 True/False。
    """
    row = dict(values)
    for key in ("created_at", "updated_at"):
        value = row.get(key)
        if value is not None:
            row[key] = from_db_utc(value)
    row["is_sale_enabled"] = bool(row.get("is_sale_enabled"))
    return LessonPackageProduct(**row)
