"""私教课包仓储单元测试：Core 语句编译文本、参数与回读路径。

课包仓储使用 Core 语句，断言依赖真实 SQLAlchemy 的编译结果
（与健身卡仓储的字面 SQL 替身断言不同）；SQL 与数据库行为的一致性
由 MySQL 集成用例兜底。
"""

from __future__ import annotations

import unittest
from datetime import date, datetime

from src.db.lesson_package_repo import LessonPackageRepository
from src.errors import StorageError
from src.models.contracts import (
    LessonPackageCreate,
    LessonPackageQuery,
    PageRequest,
)
from src.models.lesson_package import LessonPackage

NAIVE = datetime(2026, 11, 30, 3, 0, 0)
FROM_DATE = date(2026, 1, 1)
UNTIL_DATE = date(2027, 1, 1)


class _Result:
    def __init__(self, rows=None, scalar=None, lastrowid=None, rowcount=0) -> None:
        self._rows = rows or []
        self._scalar = scalar
        self.lastrowid = lastrowid
        self.rowcount = rowcount

    def mappings(self):
        return self

    def first(self):
        return self._rows[0] if self._rows else None

    def all(self):
        return list(self._rows)

    def scalar_one(self):
        return self._scalar


class _FakeSession:
    """记录语句对象本身；断言时按真实 SQLAlchemy 编译取文本与参数。"""

    def __init__(self, responses=None):
        self.statements = []
        self.responses = list(responses or [])

    def execute(self, statement, params=None):
        self.statements.append(statement)
        return self.responses.pop(0) if self.responses else _Result()


def _package_row(**overrides):
    values = {
        "id": 50, "member_id": 10, "product_id": 3, "purchase_sale_item_id": 600,
        "name": "私教 10 节", "total_lessons": 10, "remaining_lessons": 10,
        "reserved_lessons": 0, "available_lessons": 10,
        "valid_from": FROM_DATE, "valid_until": UNTIL_DATE,
        "status": "active", "created_at": NAIVE, "updated_at": NAIVE,
    }
    values.update(overrides)
    return values


def _create_input(**overrides):
    values = dict(
        member_id=10, product_id=3, purchase_sale_item_id=600, name="私教 10 节",
        total_lessons=10, remaining_lessons=10, reserved_lessons=0,
        valid_from=FROM_DATE, valid_until=UNTIL_DATE, status="active",
    )
    values.update(overrides)
    return LessonPackageCreate(**values)


class CreateTest(unittest.TestCase):
    def test_create_inserts_columns_and_reads_back(self):
        session = _FakeSession([_Result(lastrowid=50), _Result(rows=[_package_row()])])
        package = LessonPackageRepository(session).create(_create_input())

        insert_stmt = session.statements[0]
        sql = str(insert_stmt)
        params = insert_stmt.compile().params
        self.assertIn("INSERT INTO lesson_packages", sql)
        # 生成列与数据库维护的时间列不写入。
        self.assertNotIn("available_lessons", sql)
        self.assertNotIn("created_at", sql)
        self.assertEqual(params["member_id"], 10)
        self.assertEqual(params["purchase_sale_item_id"], 600)
        self.assertEqual(params["remaining_lessons"], 10)
        self.assertEqual(params["reserved_lessons"], 0)
        self.assertEqual(params["status"], "active")
        # 回读走 _current 的锁定当前读，读到刚写入的值。
        self.assertIn("FOR UPDATE", str(session.statements[1]))
        self.assertIsInstance(package, LessonPackage)
        self.assertEqual(package.id, 50)

    def test_create_raises_storage_error_when_id_missing(self):
        session = _FakeSession([_Result(lastrowid=0)])

        with self.assertRaises(StorageError):
            LessonPackageRepository(session).create(_create_input())


class ReadTest(unittest.TestCase):
    def test_get_returns_none_when_missing(self):
        session = _FakeSession([_Result()])
        self.assertIsNone(LessonPackageRepository(session).get(50))
        # 详情是普通读，不加锁。
        self.assertNotIn("FOR UPDATE", str(session.statements[0]))

    def test_get_returns_package_with_utc_timestamps(self):
        session = _FakeSession([_Result(rows=[_package_row()])])
        package = LessonPackageRepository(session).get(50)

        self.assertEqual(package.available_lessons, 10)
        self.assertIsNotNone(package.created_at.tzinfo)
        self.assertEqual(package.created_at.tzinfo.utcoffset(None).total_seconds(), 0)
        self.assertEqual(package.updated_at.tzinfo.utcoffset(None).total_seconds(), 0)


class ListTest(unittest.TestCase):
    def test_list_builds_filters_paging_and_sort(self):
        session = _FakeSession([
            _Result(scalar=3),
            _Result(rows=[_package_row(), _package_row(id=51)]),
        ])
        rows, total = LessonPackageRepository(session).list(LessonPackageQuery(
            member_id=10, status="active", valid_on=date(2026, 6, 1),
            expires_before=date(2026, 9, 1), available_lessons_at_most=3,
            paging=PageRequest(page=2, page_size=20),
        ))

        self.assertEqual(total, 3)
        self.assertEqual(len(rows), 2)
        page_sql = str(session.statements[1])
        self.assertIn("lesson_packages.member_id = :member_id_1", page_sql)
        self.assertIn("lesson_packages.status = :status_1", page_sql)
        # valid_on：生效日不晚于该日，且无期限或失效日更晚（无期限课包恒命中）。
        self.assertIn("lesson_packages.valid_from <= :valid_from_1", page_sql)
        self.assertIn(
            "lesson_packages.valid_until IS NULL OR lesson_packages.valid_until > :valid_until_1",
            page_sql,
        )
        # expires_before：有期限且失效日严格早于该日（无期限课包不命中）。
        self.assertIn("lesson_packages.valid_until IS NOT NULL", page_sql)
        self.assertIn("lesson_packages.valid_until < :valid_until_2", page_sql)
        self.assertIn("lesson_packages.available_lessons <= :available_lessons_1", page_sql)
        self.assertIn("ORDER BY lesson_packages.id ASC", page_sql)
        self.assertIn("LIMIT :param_1 OFFSET :param_2", page_sql)
        page_params = session.statements[1].compile().params
        self.assertEqual(page_params["param_1"], 20)
        self.assertEqual(page_params["param_2"], 20)
        self.assertEqual(page_params["available_lessons_1"], 3)

    def test_list_counts_with_same_filters(self):
        """COUNT 与页面查询使用同一组谓词（合同 12.9.1）。"""
        session = _FakeSession([_Result(scalar=1), _Result(rows=[_package_row()])])
        LessonPackageRepository(session).list(LessonPackageQuery(member_id=10, status="void"))

        count_sql = str(session.statements[0])
        page_sql = str(session.statements[1])
        self.assertIn("count(*)", count_sql)
        where_fragment = count_sql[count_sql.index("WHERE"):]
        self.assertIn(where_fragment, page_sql)

    def test_list_returns_empty_page_and_zero(self):
        session = _FakeSession([_Result(scalar=0), _Result(rows=[])])
        rows, total = LessonPackageRepository(session).list(LessonPackageQuery())

        self.assertEqual((rows, total), ([], 0))
        self.assertNotIn(" WHERE ", str(session.statements[0]))


class ReserveTest(unittest.TestCase):
    def test_reserve_one_conditional_update_and_reread(self):
        session = _FakeSession([
            _Result(rowcount=1),
            _Result(rows=[_package_row(reserved_lessons=1, available_lessons=9)]),
        ])
        package = LessonPackageRepository(session).reserve_one(50)

        update_stmt = session.statements[0]
        update_sql = str(update_stmt)
        update_params = update_stmt.compile().params
        self.assertIn("UPDATE lesson_packages SET reserved_lessons", update_sql)
        # 条件：占用加一后仍不超过剩余课节。
        self.assertIn("<=", update_sql)
        self.assertIn("remaining_lessons", update_sql)
        self.assertIn(50, update_params.values())
        self.assertIn(1, update_params.values())
        # 回读走 _current 的锁定当前读。
        self.assertIn("FOR UPDATE", str(session.statements[1]))
        self.assertEqual(package.reserved_lessons, 1)

    def test_reserve_one_returns_current_when_condition_fails(self):
        """条件不满足时不改动任何行，返回当前记录由服务对照余额复核。"""
        session = _FakeSession([
            _Result(rowcount=0),
            _Result(rows=[_package_row(reserved_lessons=2, remaining_lessons=2,
                                     available_lessons=0)]),
        ])
        package = LessonPackageRepository(session).reserve_one(50)

        self.assertEqual(package.reserved_lessons, 2)
        self.assertEqual(package.available_lessons, 0)

    def test_reserve_one_raises_storage_error_when_missing(self):
        session = _FakeSession([_Result(rowcount=0), _Result()])

        with self.assertRaises(StorageError):
            LessonPackageRepository(session).reserve_one(50)


class SetStatusTest(unittest.TestCase):
    def test_set_status_updates_and_reads_back(self):
        session = _FakeSession([_Result(rowcount=1), _Result(rows=[_package_row(status="void")])])
        package = LessonPackageRepository(session).set_status(50, "void")

        update_sql = str(session.statements[0])
        self.assertIn("UPDATE lesson_packages SET status", update_sql)
        # 不带当前状态条件：幂等由服务在锁定复核后决定是否调用。
        self.assertNotIn("AND lesson_packages.status", update_sql)
        self.assertIn("FOR UPDATE", str(session.statements[1]))
        self.assertEqual(package.status, "void")

    def test_set_status_raises_storage_error_when_missing(self):
        session = _FakeSession([_Result(rowcount=0), _Result()])

        with self.assertRaises(StorageError):
            LessonPackageRepository(session).set_status(50, "void")


if __name__ == "__main__":
    unittest.main(verbosity=2)
