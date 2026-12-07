"""器械与维修记录数据访问；参数绑定、查询构造、行锁与持久化。

仓储只使用调用方传入的会话：不提交、不回滚、不输出提示、不转业务异常。
SQL 失败原样传播，由用例层映射 StorageError；未命中查询返回 None，由服务层转换异常。
数据库以无时区 DATETIME(6) 存 UTC：读取时刻经 from_db_utc 补回 UTC 时区，写入时刻经 to_db_utc 转为无时区 UTC。
"""

from __future__ import annotations

from datetime import timezone
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, column, select, table, text

from src.db.support import from_db_utc, to_db_utc
from src.errors.storage import StorageError
from src.models.contracts import EquipmentInput, EquipmentQuery, EquipmentStatus, EquipmentUpdateInput, EquipmentView, MaintenanceView, Page, PageRequest
from src.models.equipment import Equipment

if TYPE_CHECKING:
    from datetime import datetime

    from sqlalchemy.orm import Session


_EQUIPMENT_COLUMNS = "id, asset_code, name, location, status, created_at, updated_at"
_MAINTENANCE_COLUMNS = (
    "id, equipment_id, description, reported_at, resolved_at, operator_id, resolved_by"
)


def _escape_like(value: str) -> str:
    """把 LIKE 通配符转成字面量，避免用户输入 % 或 _ 扩大匹配范围。"""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _equipment_view(row) -> EquipmentView:
    """把器械行转换为 View；无时区时间按 UTC 补回时区。"""
    values = dict(row)
    values["created_at"] = from_db_utc(values["created_at"])
    values["updated_at"] = from_db_utc(values["updated_at"])
    return EquipmentView(**values)


def _maintenance_view(row) -> MaintenanceView:
    """把维修记录行转换为 View；无时区时间按 UTC 补回时区。"""
    values = dict(row)
    values["reported_at"] = from_db_utc(values["reported_at"])
    if values["resolved_at"] is not None:
        values["resolved_at"] = from_db_utc(values["resolved_at"])
    return MaintenanceView(**values)


def _equipment_filters(query: EquipmentQuery) -> tuple[str, dict]:
    """按 EquipmentQuery 生成 WHERE 片段与绑定参数；无条件时返回恒真条件。"""
    clauses: list[str] = []
    params: dict = {}

    keyword = (query.keyword or "").strip()
    if keyword:
        clauses.append(
            "(asset_code LIKE :keyword ESCAPE '\\\\' "
            "OR name LIKE :keyword ESCAPE '\\\\' "
            "OR location LIKE :keyword ESCAPE '\\\\')"
        )
        params["keyword"] = f"%{_escape_like(keyword)}%"

    if query.status is not None:
        clauses.append("status = :status")
        params["status"] = query.status

    return (" AND ".join(clauses) if clauses else "1 = 1"), params


class EquipmentRepository:
    """器械表读写；锁定、建档、详情、筛选分页、资料更新与状态写入。

    返回领域模型 Equipment 的方法用于行锁当前读；返回 None 的查询由服务转换异常。
    """

    def __init__(self, session: Session) -> None:
        """接收业务服务当前事务所用的数据库会话。"""
        self._session = session

    def get(self, equipment_id: int) -> EquipmentView | None:
        """读取器械详情；未命中返回 None，由服务转成异常。

        单条主键一致性读，REPEATABLE READ 下不需要锁定读。
        """
        row = self._session.execute(
            text(f"SELECT {_EQUIPMENT_COLUMNS} FROM equipment WHERE id = :equipment_id").columns(
                created_at=DateTime(), updated_at=DateTime(),
            ),
            {"equipment_id": equipment_id},
        ).mappings().first()
        return None if row is None else _equipment_view(row)

    def list(self, query: EquipmentQuery) -> Page[EquipmentView]:
        """按编号、名称、位置和状态筛选，再按 id 升序稳定分页。

        COUNT 与当页查询使用同一组筛选条件；空结果返回空 Page。
        """
        where, params = _equipment_filters(query)
        total = self._session.execute(
            text(f"SELECT COUNT(*) FROM equipment WHERE {where}"), params,
        ).scalar_one()
        paging = query.paging
        rows = self._session.execute(
            text(
                f"SELECT {_EQUIPMENT_COLUMNS} FROM equipment WHERE {where} "
                "ORDER BY id ASC LIMIT :limit OFFSET :offset"
            ).columns(created_at=DateTime(), updated_at=DateTime()),
            {**params, "limit": paging.page_size, "offset": (paging.page - 1) * paging.page_size},
        ).mappings().all()
        return Page(
            items=[_equipment_view(row) for row in rows], total=total,
            page=paging.page, page_size=paging.page_size,
        )

    def create(self, data: EquipmentInput) -> EquipmentView:
        """新增器械并返回详情；不自行提交。

        status 由表默认 available，created_at 与 updated_at 由表默认生成；
        asset_code 的唯一约束冲突（MySQL 1062）原样传播，由用例层映射 ConflictError。
        """
        result = self._session.execute(
            text("INSERT INTO equipment (asset_code, name, location) "
                 "VALUES (:asset_code, :name, :location)"),
            {"asset_code": data.asset_code, "name": data.name, "location": data.location},
        )
        created = self.get(result.lastrowid)
        if created is None:
            raise StorageError("无法读取已写入的器械")
        return created

    def _locked_view(self, equipment_id: int) -> EquipmentView | None:
        """以锁定当前读回读器械详情；按主键命中已存在的行，只加记录锁。

        REPEATABLE READ 下普通读沿用事务第一次一致性读建立的快照；本事务改写
        过的行是例外，改写后普通读能看到自己写入的版本。值没有变化的 UPDATE
        不改写行，普通读仍回到快照。修改器械时用户可能提交与现值相同的名称
        或位置，所以回读用锁定读，取到的就是行锁内的最新已提交资料。
        """
        row = self._session.execute(
            text(f"SELECT {_EQUIPMENT_COLUMNS} FROM equipment WHERE id = :equipment_id FOR UPDATE").columns(
                created_at=DateTime(), updated_at=DateTime(),
            ),
            {"equipment_id": equipment_id},
        ).mappings().first()
        return None if row is None else _equipment_view(row)

    def update(self, equipment_id: int, data: EquipmentUpdateInput) -> EquipmentView:
        """更新名称和位置；不写 asset_code 与 status，updated_at 由表自动维护。

        调用方服务已确认目标存在；本方法不判断状态前置。回读用同事务锁定读，
        两个管理员提交同一新名称时，后来者也能回读到更新后的当前资料。
        """
        self._session.execute(
            text("UPDATE equipment SET name = :name, location = :location "
                 "WHERE id = :equipment_id"),
            {"name": data.name, "location": data.location, "equipment_id": equipment_id},
        )
        updated = self._locked_view(equipment_id)
        if updated is None:
            raise StorageError("无法读取已写入的器械")
        return updated

    def set_status(self, equipment_id: int, status: EquipmentStatus) -> EquipmentView:
        """写器械状态，与维修记录共用服务事务。

        调用方服务已锁定该行并复核前置状态；本方法不重复判断。
        """
        self._session.execute(
            text("UPDATE equipment SET status = :status WHERE id = :equipment_id"),
            {"status": status, "equipment_id": equipment_id},
        )
        updated = self.get(equipment_id)
        if updated is None:
            raise StorageError("无法读取已写入的器械")
        return updated

    def lock(self, equipment_id: int) -> Equipment | None:
        """锁定并读取器械行；用于报修、完成维修与报废的当前读复核。

        FOR UPDATE 是「等待业务锁后作决定」的当前读，返回锁定行的最新已提交状态。
        """
        equipment = table(
            "equipment",
            column("id"), column("asset_code"), column("name"), column("location"),
            column("status"), column("created_at", DateTime()), column("updated_at", DateTime()),
        )
        row = self._session.execute(
            select(equipment).where(equipment.c.id == equipment_id).with_for_update(),
        ).mappings().first()
        if row is None:
            return None
        values = dict(row)
        values["created_at"] = from_db_utc(values["created_at"])
        values["updated_at"] = from_db_utc(values["updated_at"])
        return Equipment(**values)


class MaintenanceRepository:
    """维修记录表读写；锁定、详情、按器械分页、报修写入与完成写入。

    返回 None 的查询由服务转换异常；写入失败交由用例层清理事务。
    """

    def __init__(self, session: Session) -> None:
        """接收业务服务当前事务所用的数据库会话。"""
        self._session = session

    def get(self, maintenance_id: int) -> MaintenanceView | None:
        """读取指定维修记录；未命中返回 None，由服务转成异常。"""
        row = self._session.execute(
            text(
                f"SELECT {_MAINTENANCE_COLUMNS} FROM maintenance_records WHERE id = :maintenance_id"
            ).columns(reported_at=DateTime(), resolved_at=DateTime()),
            {"maintenance_id": maintenance_id},
        ).mappings().first()
        return None if row is None else _maintenance_view(row)

    def lock(self, maintenance_id: int) -> MaintenanceView | None:
        """锁定并读取维修记录；用于完成维修时在器械行锁之后复核完成状态。"""
        maintenance = table(
            "maintenance_records",
            column("id"), column("equipment_id"), column("description"),
            column("reported_at", DateTime()), column("resolved_at", DateTime()),
            column("operator_id"), column("resolved_by"),
        )
        row = self._session.execute(
            select(maintenance).where(maintenance.c.id == maintenance_id).with_for_update(),
        ).mappings().first()
        return None if row is None else _maintenance_view(row)

    def list(self, equipment_id: int, paging: PageRequest) -> Page[MaintenanceView]:
        """按器械过滤的历史分页，按 reported_at 降序、id 降序稳定排序。

        不按器械状态过滤：报废器械的历史仍可查；空结果返回空 Page。
        """
        total = self._session.execute(
            text("SELECT COUNT(*) FROM maintenance_records WHERE equipment_id = :equipment_id"),
            {"equipment_id": equipment_id},
        ).scalar_one()
        rows = self._session.execute(
            text(
                f"SELECT {_MAINTENANCE_COLUMNS} FROM maintenance_records "
                "WHERE equipment_id = :equipment_id "
                "ORDER BY reported_at DESC, id DESC LIMIT :limit OFFSET :offset"
            ).columns(reported_at=DateTime(), resolved_at=DateTime()),
            {
                "equipment_id": equipment_id, "limit": paging.page_size,
                "offset": (paging.page - 1) * paging.page_size,
            },
        ).mappings().all()
        return Page(
            items=[_maintenance_view(row) for row in rows], total=total,
            page=paging.page, page_size=paging.page_size,
        )

    def create(
        self,
        *,
        equipment_id: int,
        description: str,
        reported_at: datetime,
        operator_id: int,
    ) -> MaintenanceView:
        """保存报修记录；resolved_at 与 resolved_by 保持 NULL 表示未完成。

        reported_at 由服务在全部业务锁取得后生成（带时区），这里转为无时区 UTC 绑定；
        equipment_id 只在本语句写入，全项目没有更新路径。
        """
        result = self._session.execute(
            text("INSERT INTO maintenance_records "
                 "(equipment_id, description, reported_at, operator_id) "
                 "VALUES (:equipment_id, :description, :reported_at, :operator_id)"),
            {
                "equipment_id": equipment_id, "description": description,
                "reported_at": to_db_utc(reported_at), "operator_id": operator_id,
            },
        )
        created = self.get(result.lastrowid)
        if created is None:
            raise StorageError("无法读取已写入的维修记录")
        return created

    def finish(
        self,
        maintenance_id: int,
        *,
        resolved_at: datetime,
        resolved_by: int,
    ) -> MaintenanceView:
        """保存修复时间与操作者，不自行提交。

        调用方服务已按器械、维修记录顺序锁定并复核 resolved_at 为空；
        同一语句成对写 resolved_at 与 resolved_by，满足表 CHECK 的成对约束。
        """
        self._session.execute(
            text("UPDATE maintenance_records "
                 "SET resolved_at = :resolved_at, resolved_by = :resolved_by "
                 "WHERE id = :maintenance_id"),
            {
                "resolved_at": to_db_utc(resolved_at), "resolved_by": resolved_by,
                "maintenance_id": maintenance_id,
            },
        )
        finished = self.get(maintenance_id)
        if finished is None:
            raise StorageError("无法读取已写入的维修记录")
        return finished

    def has_open(self, equipment_id: int) -> bool:
        """以锁定当前读检查器械是否存在未完成维修。

        命中行加行锁，未命中时在扫描范围加间隙锁；与调用方已持有的器械行锁
        配合，串行化同器械的并发报修。锁定读不能用普通一致性读替代：调用链在
        verify_actor 里已建立早于器械行锁的事务快照，持锁后的普通读看不到
        锁前提交的未解决记录。间隙锁的代价是不同器械的并发报修在共享间隙上
        互等时可能被 MySQL 以 1213 回滚其一，由用例层用新会话重试兜底
        （EquipmentLogic.report_fault）；本域其余写路径不插入维修记录，无此环。
        """
        maintenance = table(
            "maintenance_records", column("id"), column("equipment_id"), column("resolved_at"),
        )
        statement = (
            select(maintenance.c.id)
            .where(
                maintenance.c.equipment_id == equipment_id,
                maintenance.c.resolved_at.is_(None),
            )
            .limit(1)
            .with_for_update()
        )
        return self._session.execute(statement).scalar_one_or_none() is not None
