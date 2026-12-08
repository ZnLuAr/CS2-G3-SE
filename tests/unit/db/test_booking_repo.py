"""预约仓储单元测试：按课包查开放预约的 SQL 形状、参数与会话使用约束。

`has_open_for_package` 是字面 SQL 语句，断言依赖字面 SQL（与销售项目
仓储测试同一替身写法）；SQL 与数据库行为的一致性由 MySQL 集成用例兜底。
"""

from __future__ import annotations

import pathlib
import sys
import unittest

for _parent in pathlib.Path(__file__).resolve().parents:
    _support = _parent / "tests" / "support"
    if _support.is_dir():
        if str(_support) not in sys.path:
            sys.path.insert(0, str(_support))
        break
else:  # pragma: no cover
    raise RuntimeError("找不到 tests/support")

from sqlalchemy_stub import install_sqlalchemy_stub  # noqa: E402

install_sqlalchemy_stub()

from src.db.booking_repo import BookingRepository  # noqa: E402


class _Result:
    def __init__(self, rows=None) -> None:
        self._rows = rows or []

    def mappings(self):
        return self

    def first(self):
        return self._rows[0] if self._rows else None

    def all(self):
        return list(self._rows)


class _FakeSession:
    def __init__(self, responses=None):
        self.calls: list[tuple[str, dict | None]] = []
        self.responses = list(responses or [])

    def execute(self, statement, params=None):
        self.calls.append((_statement_text(statement), params))
        return self.responses.pop(0) if self.responses else _Result()


class _GuardSession(_FakeSession):
    """execute 之外的会话方法调用都记录下来，供仓储契约检查使用。"""

    def __init__(self, responses=None):
        super().__init__(responses)
        self.extra_calls: list[str] = []

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        self.extra_calls.append(name)

        def _not_allowed(*args, **kwargs):
            raise AssertionError(f"仓储不应调用会话的 {name}")

        return _not_allowed


def _statement_text(statement) -> str:
    """取字面 SQL：真实 TextClause 用 .text，替身用 .sql，其余退回 str()。"""
    for attribute in ("text", "sql"):
        value = getattr(statement, attribute, None)
        if isinstance(value, str):
            return value
    return str(statement)


class HasOpenForPackageTest(unittest.TestCase):
    def test_returns_true_when_open_booking_exists(self):
        session = _FakeSession([_Result(rows=[(1,)])])
        self.assertTrue(BookingRepository(session).has_open_for_package(50, 10))

    def test_returns_false_without_open_booking(self):
        session = _FakeSession([_Result()])
        self.assertFalse(BookingRepository(session).has_open_for_package(50, 10))

    def test_uses_locking_current_read_on_member_index(self):
        """会员与课包一起进条件以走会员预约索引，并用 FOR UPDATE 锁定当前读。"""
        session = _FakeSession([_Result()])
        BookingRepository(session).has_open_for_package(50, 10)

        sql, params = session.calls[0]
        self.assertIn("FROM bookings", sql)
        self.assertIn(
            "WHERE member_id = :member_id "
            "AND lesson_package_id = :lesson_package_id",
            sql,
        )
        self.assertIn("status IN ('reserved', 'checked_in')", sql)
        self.assertIn("LIMIT 1 FOR UPDATE", sql)
        self.assertEqual(params, {"member_id": 10, "lesson_package_id": 50})


class RepoContractTest(unittest.TestCase):
    def test_repo_never_commits(self):
        """仓储对公开方法只调用会话的 execute，不提交、不回滚。"""
        repo = BookingRepository(_GuardSession([_Result(rows=[(1,)])]))

        try:
            repo.has_open_for_package(50, 10)
        except Exception:
            pass

        self.assertEqual(repo._session.extra_calls, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
