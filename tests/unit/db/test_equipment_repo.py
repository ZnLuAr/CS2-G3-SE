"""EquipmentRepository 与 MaintenanceRepository 单元测试：SQL 形状、绑定参数、锁定读与分页。

会话用替身记录语句并返回预设行；真实 CHECK 约束、DATETIME(6) 精度、
LIKE 转义的实际匹配、FOR UPDATE 的锁效果和 UNIQUE 冲突由 MySQL 集成用例验证。
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from src.db.equipment_repo import EquipmentRepository, MaintenanceRepository
from src.errors.storage import StorageError
from src.models.contracts import EquipmentInput, EquipmentQuery, EquipmentUpdateInput, PageRequest

NAIVE_UTC = datetime(2026, 12, 6, 8, 0, 0)
AWARE_UTC = NAIVE_UTC.replace(tzinfo=timezone.utc)
EQUIPMENT_COLUMNS = "id, asset_code, name, location, status, created_at, updated_at"
MAINTENANCE_COLUMNS = "id, equipment_id, description, reported_at, resolved_at, operator_id, resolved_by"
EQUIPMENT_SELECT_SQL = f"SELECT {EQUIPMENT_COLUMNS} FROM equipment WHERE id = :equipment_id"
MAINTENANCE_SELECT_SQL = (
    f"SELECT {MAINTENANCE_COLUMNS} FROM maintenance_records WHERE id = :maintenance_id"
)
INSERT_EQUIPMENT_SQL = (
    "INSERT INTO equipment (asset_code, name, location) VALUES (:asset_code, :name, :location)"
)
INSERT_MAINTENANCE_SQL = (
    "INSERT INTO maintenance_records "
    "(equipment_id, description, reported_at, operator_id) "
    "VALUES (:equipment_id, :description, :reported_at, :operator_id)"
)
FINISH_SQL = (
    "UPDATE maintenance_records SET resolved_at = :resolved_at, resolved_by = :resolved_by "
    "WHERE id = :maintenance_id"
)
LIKE_CLAUSE = (
    "(asset_code LIKE :keyword ESCAPE '\\\\' OR name LIKE :keyword ESCAPE '\\\\' "
    "OR location LIKE :keyword ESCAPE '\\\\')"
)


class _FakeResult:
    def __init__(self, row=None, lastrowid=None, scalar=None, rows=None) -> None:
        self._row = row
        self.lastrowid = lastrowid
        self._scalar = scalar
        self._rows = rows or []

    def mappings(self):
        return self

    def first(self):
        return self._row

    def all(self):
        return self._rows

    def scalar_one(self):
        return self._scalar

    def scalar_one_or_none(self):
        return self._row


class _FakeSession:
    """记录执行过的语句，并按语句形状返回预设结果。"""

    def __init__(self, rows=None, inserted_id=7, count=0, page_rows=None, lock_rows=None) -> None:
        self.calls: list[tuple[str, dict | None]] = []
        self._rows = rows or {}
        self._inserted_id = inserted_id
        self._count = count
        self._page_rows = page_rows or []
        self._lock_rows = lock_rows or {}

    def execute(self, statement, params=None) -> _FakeResult:
        sql = str(statement)
        # Core 语句（FOR UPDATE 锁定与 has_open 检查）的绑定参数随语句对象携带。
        bound = statement.compile().params if params is None else params
        self.calls.append((sql, bound))
        upper = " ".join(sql.split()).upper()
        if upper.startswith("INSERT"):
            return _FakeResult(lastrowid=self._inserted_id)
        if upper.startswith("SELECT COUNT(*)"):
            return _FakeResult(scalar=self._count)
        if "LIMIT :LIMIT OFFSET" in upper:
            return _FakeResult(rows=self._page_rows)
        if "FOR UPDATE" in upper:
            return _FakeResult(row=self._lock_rows.get("lock"))
        if "WHERE ID = :ID_1" in upper:
            return _FakeResult(row=self._lock_rows.get("lock"))
        return _FakeResult(row=self._rows.get(self._last_bound_id(bound)))

    def _last_bound_id(self, bound) -> int | None:
        for key in ("equipment_id", "maintenance_id"):
            if bound and key in bound:
                return bound[key]
        return None


def equipment_row(equipment_id=7, *, asset_code="EQ-1", status="available") -> dict:
    return {
        "id": equipment_id, "asset_code": asset_code, "name": "跑步机",
        "location": "一楼", "status": status,
        "created_at": NAIVE_UTC, "updated_at": NAIVE_UTC,
    }


def maintenance_row(maintenance_id=30, *, resolved_at=None) -> dict:
    return {
        "id": maintenance_id, "equipment_id": 7, "description": "跑带异响",
        "reported_at": NAIVE_UTC, "resolved_at": resolved_at,
        "operator_id": 1, "resolved_by": 5 if resolved_at is not None else None,
    }


def _flat(sql: str) -> str:
    """合并空白，便于对 Core 语句做全文断言。"""
    return " ".join(sql.split())


class EquipmentRepositoryTest(unittest.TestCase):
    def test_get_reads_by_id_and_attaches_utc(self):
        session = _FakeSession(rows={7: equipment_row()})
        view = EquipmentRepository(session).get(7)
        self.assertEqual(session.calls[0], (EQUIPMENT_SELECT_SQL, {"equipment_id": 7}))
        self.assertEqual(view.created_at, AWARE_UTC)
        self.assertEqual(view.status, "available")

    def test_get_returns_none_when_missing(self):
        session = _FakeSession(rows={})
        self.assertIsNone(EquipmentRepository(session).get(99))
        self.assertEqual(session.calls[0][1], {"equipment_id": 99})

    def test_lock_uses_for_update(self):
        session = _FakeSession(lock_rows={"lock": equipment_row()})
        equipment = EquipmentRepository(session).lock(7)
        sql = _flat(session.calls[0][0])
        self.assertIn("FROM equipment WHERE equipment.id = :id_1", sql)
        self.assertTrue(sql.endswith("FOR UPDATE"))
        self.assertEqual(session.calls[0][1], {"id_1": 7})
        self.assertEqual(equipment.created_at, AWARE_UTC)

    def test_lock_returns_none_when_missing(self):
        session = _FakeSession()
        self.assertIsNone(EquipmentRepository(session).lock(99))
        self.assertTrue(_flat(session.calls[0][0]).endswith("FOR UPDATE"))

    def test_create_inserts_only_business_columns(self):
        session = _FakeSession(rows={7: equipment_row()}, inserted_id=7)
        EquipmentRepository(session).create(EquipmentInput(asset_code="EQ-1", name="跑步机", location="一楼"))
        sql, params = session.calls[0]
        self.assertEqual(sql, INSERT_EQUIPMENT_SQL)
        self.assertEqual(
            set(params), {"asset_code", "name", "location"},
        )
        # 状态与时间戳由表默认生成，不在写入列内。
        self.assertEqual(session.calls[1][0], EQUIPMENT_SELECT_SQL)
        self.assertEqual(session.calls[1][1], {"equipment_id": 7})

    def test_create_raises_when_read_back_missing(self):
        session = _FakeSession(rows={})
        with self.assertRaises(StorageError):
            EquipmentRepository(session).create(EquipmentInput(asset_code="EQ-1", name="跑步机", location="一楼"))

    def test_update_writes_only_name_and_location(self):
        session = _FakeSession(lock_rows={"lock": equipment_row()})
        view = EquipmentRepository(session).update(7, EquipmentUpdateInput(name="椭圆机", location="二楼"))
        sql, params = session.calls[0]
        self.assertEqual(
            sql,
            "UPDATE equipment SET name = :name, location = :location WHERE id = :equipment_id",
        )
        self.assertEqual(params, {"name": "椭圆机", "location": "二楼", "equipment_id": 7})
        self.assertNotIn("status", sql)
        self.assertNotIn("asset_code", sql)
        # 回读用同事务锁定读：普通一致性读会从 verify_actor 建立的旧快照带回旧资料。
        readback_sql, readback_params = session.calls[1]
        self.assertEqual(readback_sql, f"{EQUIPMENT_SELECT_SQL} FOR UPDATE")
        self.assertEqual(readback_params, {"equipment_id": 7})
        self.assertEqual(view.name, "跑步机")

    def test_set_status_writes_only_status(self):
        session = _FakeSession(rows={7: equipment_row(status="maintenance")})
        EquipmentRepository(session).set_status(7, "maintenance")
        sql, params = session.calls[0]
        self.assertEqual(sql, "UPDATE equipment SET status = :status WHERE id = :equipment_id")
        self.assertEqual(params, {"status": "maintenance", "equipment_id": 7})

    def test_list_orders_by_id_and_applies_paging(self):
        session = _FakeSession(count=3, page_rows=[equipment_row(7), equipment_row(8)])
        page = EquipmentRepository(session).list(
            EquipmentQuery(paging=PageRequest(page=3, page_size=5)),
        )
        count_sql, count_params = session.calls[0]
        page_sql, page_params = session.calls[1]
        self.assertEqual(count_sql, "SELECT COUNT(*) FROM equipment WHERE 1 = 1")
        self.assertEqual(count_params, {})
        self.assertEqual(
            page_sql,
            f"SELECT {EQUIPMENT_COLUMNS} FROM equipment WHERE 1 = 1 "
            "ORDER BY id ASC LIMIT :limit OFFSET :offset",
        )
        self.assertEqual(page_params, {"limit": 5, "offset": 10})
        self.assertEqual(page.total, 3)
        self.assertEqual([item.id for item in page.items], [7, 8])
        self.assertEqual(page.page, 3)
        self.assertEqual(page.page_size, 5)

    def test_list_count_and_page_share_filters(self):
        session = _FakeSession(count=1, page_rows=[equipment_row()])
        EquipmentRepository(session).list(
            EquipmentQuery(keyword="跑步", status="maintenance", paging=PageRequest()),
        )
        count_sql, count_params = session.calls[0]
        page_sql, page_params = session.calls[1]
        for sql in (count_sql, page_sql):
            self.assertIn(LIKE_CLAUSE, sql)
            self.assertIn("status = :status", sql)
            self.assertNotIn("1 = 1", sql)
        self.assertEqual(count_params, {"keyword": "%跑步%", "status": "maintenance"})
        self.assertEqual(page_params, {"keyword": "%跑步%", "status": "maintenance", "limit": 20, "offset": 0})

    def test_list_escapes_like_wildcards(self):
        session = _FakeSession()
        EquipmentRepository(session).list(EquipmentQuery(keyword="50%_\\"))
        count_sql, params = session.calls[0]
        self.assertIn(LIKE_CLAUSE, count_sql)
        self.assertEqual(params["keyword"], "%50\\%\\_\\\\%")

    def test_list_blank_keyword_does_not_filter(self):
        session = _FakeSession()
        EquipmentRepository(session).list(EquipmentQuery(keyword="   "))
        self.assertNotIn("LIKE", session.calls[0][0])
        self.assertEqual(session.calls[0][1], {})


class MaintenanceRepositoryTest(unittest.TestCase):
    def test_get_reads_by_id_and_attaches_utc(self):
        session = _FakeSession(rows={30: maintenance_row()})
        view = MaintenanceRepository(session).get(30)
        self.assertEqual(session.calls[0], (MAINTENANCE_SELECT_SQL, {"maintenance_id": 30}))
        self.assertEqual(view.reported_at, AWARE_UTC)
        self.assertIsNone(view.resolved_at)
        self.assertIsNone(view.resolved_by)

    def test_get_resolved_keeps_pair(self):
        session = _FakeSession(rows={30: maintenance_row(resolved_at=NAIVE_UTC)})
        view = MaintenanceRepository(session).get(30)
        self.assertEqual(view.resolved_at, AWARE_UTC)
        self.assertEqual(view.resolved_by, 5)

    def test_lock_uses_for_update(self):
        session = _FakeSession(lock_rows={"lock": maintenance_row()})
        view = MaintenanceRepository(session).lock(30)
        sql = _flat(session.calls[0][0])
        self.assertIn("FROM maintenance_records WHERE maintenance_records.id = :id_1", sql)
        self.assertTrue(sql.endswith("FOR UPDATE"))
        self.assertEqual(session.calls[0][1], {"id_1": 30})
        self.assertEqual(view.reported_at, AWARE_UTC)

    def test_lock_returns_none_when_missing(self):
        session = _FakeSession()
        self.assertIsNone(MaintenanceRepository(session).lock(99))
        self.assertTrue(_flat(session.calls[0][0]).endswith("FOR UPDATE"))

    def test_create_inserts_unresolved_record_with_utc_time(self):
        session = _FakeSession(rows={30: maintenance_row()}, inserted_id=30)
        MaintenanceRepository(session).create(
            equipment_id=7, description="跑带异响", reported_at=AWARE_UTC, operator_id=1,
        )
        sql, params = session.calls[0]
        self.assertEqual(sql, INSERT_MAINTENANCE_SQL)
        self.assertEqual(
            params,
            {"equipment_id": 7, "description": "跑带异响", "reported_at": NAIVE_UTC, "operator_id": 1},
        )
        self.assertIsNone(params["reported_at"].tzinfo)
        self.assertNotIn("resolved_at", sql)
        self.assertEqual(session.calls[1][0], MAINTENANCE_SELECT_SQL)

    def test_create_raises_when_read_back_missing(self):
        session = _FakeSession(rows={})
        with self.assertRaises(StorageError):
            MaintenanceRepository(session).create(
                equipment_id=7, description="跑带异响", reported_at=AWARE_UTC, operator_id=1,
            )

    def test_finish_writes_pair_columns(self):
        session = _FakeSession(rows={30: maintenance_row(resolved_at=NAIVE_UTC)})
        MaintenanceRepository(session).finish(30, resolved_at=AWARE_UTC, resolved_by=5)
        sql, params = session.calls[0]
        self.assertEqual(sql, FINISH_SQL)
        self.assertEqual(params, {"resolved_at": NAIVE_UTC, "resolved_by": 5, "maintenance_id": 30})
        self.assertEqual(session.calls[1][0], MAINTENANCE_SELECT_SQL)
        self.assertEqual(session.calls[1][1], {"maintenance_id": 30})

    def test_finish_raises_when_read_back_missing(self):
        session = _FakeSession(rows={})
        with self.assertRaises(StorageError):
            MaintenanceRepository(session).finish(30, resolved_at=AWARE_UTC, resolved_by=5)

    def test_list_orders_by_reported_desc_id_desc(self):
        session = _FakeSession(count=2, page_rows=[maintenance_row(32), maintenance_row(31)])
        page = MaintenanceRepository(session).list(7, PageRequest(page=2, page_size=10))
        count_sql, count_params = session.calls[0]
        page_sql, page_params = session.calls[1]
        self.assertEqual(
            count_sql, "SELECT COUNT(*) FROM maintenance_records WHERE equipment_id = :equipment_id",
        )
        self.assertEqual(count_params, {"equipment_id": 7})
        self.assertEqual(
            page_sql,
            f"SELECT {MAINTENANCE_COLUMNS} FROM maintenance_records "
            "WHERE equipment_id = :equipment_id "
            "ORDER BY reported_at DESC, id DESC LIMIT :limit OFFSET :offset",
        )
        self.assertEqual(
            page_params, {"equipment_id": 7, "limit": 10, "offset": 10},
        )
        self.assertEqual(page.total, 2)
        self.assertEqual([item.id for item in page.items], [32, 31])

    def test_has_open_checks_null_resolved_with_for_update(self):
        session = _FakeSession(lock_rows={"lock": (7,)})
        self.assertTrue(MaintenanceRepository(session).has_open(7))
        sql = _flat(session.calls[0][0])
        self.assertIn("resolved_at IS NULL", sql)
        self.assertTrue(sql.endswith("FOR UPDATE"))
        # SQLAlchemy 把 LIMIT 1 渲染成绑定参数。
        self.assertIn("LIMIT :param_1", sql)

    def test_has_open_returns_false_when_missing(self):
        session = _FakeSession()
        self.assertFalse(MaintenanceRepository(session).has_open(7))


if __name__ == "__main__":
    unittest.main(verbosity=2)
