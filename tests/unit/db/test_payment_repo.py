"""PAY-01/PAY-02：实际 SQL 的写入、回滚、筛选与金额精度。"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import text

from src.db.payment_repo import PaymentRepository
from src.errors.storage import StorageError
from src.models.contracts import DateWindow, PageRequest, PaymentQuery, PaymentView


START = datetime(2026, 10, 20, tzinfo=timezone.utc)
WINDOW = DateWindow(start=START, end=START + timedelta(days=1))


@pytest.fixture(autouse=True)
def seed_members_and_accounts(report_db):
    """预置联表需要的会员、账号与关联行，并先行提交。

    仓储读取收款时联表会员与账号（内连接），这些行不预置查询就会落空；
    先提交后，用例里的 rollback() 只回滚收款，回滚后「读不到」的断言
    考的仍然是收款本身。
    """
    report_db.execute(text(
        "INSERT INTO members (id, name, status) VALUES "
        "(1, 'Member One', 'active'), (2, 'Member Two', 'active'), "
        "(3, 'Linked Member', 'active')"
    ))
    report_db.execute(text(
        "INSERT INTO accounts (id, username) VALUES "
        "(7, 'front_desk'), (8, 'front_member'), (9, 'front_coach')"
    ))
    report_db.execute(text("INSERT INTO coaches (id, name) VALUES (5, 'Coach Five')"))
    report_db.execute(text(
        "INSERT INTO member_account_links (account_id, member_id) VALUES (8, 3)"
    ))
    report_db.execute(text(
        "INSERT INTO coach_account_links (account_id, coach_id) VALUES (9, 5)"
    ))
    report_db.commit()


def add_payment(repo, order_id, *, member_id=1, amount="12.30", method="cash",
                paid_at=START, operator_id=7, member_name="Member One"):
    return repo.create(
        sale_order_id=order_id, member_id=member_id, amount=Decimal(amount),
        method=method, paid_at=paid_at, operator_id=operator_id,
        member_name=member_name,
    )


def test_create_returns_view_in_utc_and_respects_caller_rollback(report_db):
    repo = PaymentRepository(report_db)
    paid_at = START.astimezone(timezone(timedelta(hours=8)))
    payment = add_payment(repo, 1, paid_at=paid_at)
    assert isinstance(payment, PaymentView)
    assert payment.amount == Decimal("12.30")
    assert payment.paid_at == START
    assert payment.paid_at.tzinfo == timezone.utc
    assert repo.get_by_order(1) == payment
    report_db.rollback()
    assert repo.get(payment.id) is None
    assert repo.get_by_order(1) is None


def test_views_carry_member_name_and_operator_display_name(report_db):
    repo = PaymentRepository(report_db)
    by_username = add_payment(repo, 1, operator_id=7)
    by_member = add_payment(repo, 2, operator_id=8)
    by_coach = add_payment(repo, 3, operator_id=9)
    assert (by_username.member_name, by_username.operator_name) == ("Member One", "front_desk")
    assert (by_member.member_name, by_member.operator_name) == ("Member One", "Linked Member")
    assert (by_coach.member_name, by_coach.operator_name) == ("Member One", "Coach Five")
    detail = repo.get(by_coach.id)
    assert (detail.member_name, detail.operator_name) == ("Member One", "Coach Five")
    batch = repo.list_batch(PaymentQuery())
    assert [(row.member_name, row.operator_name) for row in batch] == [
        ("Member One", "front_desk"),
        ("Member One", "Linked Member"),
        ("Member One", "Coach Five"),
    ]


def test_operator_display_name_prefers_member_profile_over_coach(report_db):
    # 账号服务在业务路径上只给一个账号建一类关联，这条用例用同时有两类关联的数据
    # 钉住合同 13.8.1 写明的取值顺序：关联会员档案的姓名优先于教练姓名。
    report_db.execute(text(
        "INSERT INTO accounts (id, username) VALUES (10, 'front_both')"
    ))
    report_db.execute(text(
        "INSERT INTO member_account_links (account_id, member_id) VALUES (10, 2)"
    ))
    report_db.execute(text(
        "INSERT INTO coach_account_links (account_id, coach_id) VALUES (10, 5)"
    ))
    repo = PaymentRepository(report_db)
    payment = add_payment(repo, 1, operator_id=10)
    assert payment.member_name == "Member One"
    assert payment.operator_name == "Member Two"
    detail = repo.get(payment.id)
    assert detail.member_name == "Member One"
    assert detail.operator_name == "Member Two"
    rows, total = repo.list(PaymentQuery(paging=PageRequest(page_size=10)))
    assert total == 1
    assert rows[0].member_name == "Member One"
    assert rows[0].operator_name == "Member Two"


def test_create_readback_does_not_join_member_table(report_db):
    # member_id 99 在 members 表里没有行，模拟「会员行不在本事务读快照里」：
    # 销售事务的读快照建立早于锁定会员行时正是这种交错。写入必须返回视图
    # 且 member_name 取传入值；联表读取（get）在读不到会员行时返回 None，
    # 说明回读不再依赖联表会员。
    repo = PaymentRepository(report_db)
    payment = add_payment(repo, 1, member_id=99, member_name="Snapshot newcomer")
    assert isinstance(payment, PaymentView)
    assert payment.member_id == 99
    assert payment.member_name == "Snapshot newcomer"
    assert payment.operator_name == "front_desk"
    assert repo.get(payment.id) is None


def test_missing_operator_account_raises_storage_error_without_committing(report_db):
    # 操作者账号行读不到（SQLite 夹具不强制外键，允许先写入）：按保存后
    # 读取失败处理，回滚后收款零行。
    repo = PaymentRepository(report_db)
    with pytest.raises(StorageError, match="保存后未能读取收款记录"):
        add_payment(repo, 1, operator_id=99)
    report_db.rollback()
    assert report_db.execute(text("SELECT COUNT(*) FROM payments")).scalar_one() == 0


def test_duplicate_payment_raises_storage_error_without_committing(report_db):
    repo = PaymentRepository(report_db)
    add_payment(repo, 1)
    with pytest.raises(StorageError, match="保存收款记录失败"):
        add_payment(repo, 1)
    report_db.rollback()
    assert report_db.execute(text("SELECT COUNT(*) FROM payments")).scalar_one() == 0


def test_filters_are_combined_half_open_and_stable_across_pages(report_db):
    repo = PaymentRepository(report_db)
    first = add_payment(repo, 1)
    second = add_payment(repo, 2)
    add_payment(repo, 3, member_id=2)
    add_payment(repo, 4, method="card")
    add_payment(repo, 5, paid_at=WINDOW.end)
    add_payment(repo, 6, paid_at=START - timedelta(microseconds=1))
    query = PaymentQuery(
        window=WINDOW, member_id=1, method="cash", paging=PageRequest(page_size=1),
    )
    rows, total = repo.list(query)
    assert total == 2
    assert [item.id for item in rows] == [second.id]
    rows, total = repo.list(PaymentQuery(
        window=WINDOW, member_id=1, method="cash", paging=PageRequest(page=2, page_size=1),
    ))
    assert total == 2
    assert [item.id for item in rows] == [first.id]


def test_same_timestamp_payments_are_ordered_by_id_descending(report_db):
    repo = PaymentRepository(report_db)
    first = add_payment(repo, 1)
    second = add_payment(repo, 2)
    later = add_payment(repo, 3, paid_at=START + timedelta(minutes=1))
    rows, total = repo.list(PaymentQuery(paging=PageRequest(page_size=10)))
    assert total == 3
    assert [item.id for item in rows] == [later.id, second.id, first.id]


def test_keyset_batches_preserve_filters_and_ignore_ui_page(report_db):
    repo = PaymentRepository(report_db)
    first = add_payment(repo, 1)
    add_payment(repo, 2, method="card")
    last = add_payment(repo, 3)
    add_payment(repo, 4, paid_at=WINDOW.end)
    query = PaymentQuery(window=WINDOW, method="cash", paging=PageRequest(page=99, page_size=1))
    batch = repo.list_batch(query, limit=1)
    assert [row.id for row in batch] == [first.id]
    assert [row.id for row in repo.list_batch(query, after_id=first.id, limit=1)] == [last.id]
    assert repo.list_batch(query, after_id=last.id) == []


def test_aggregate_uses_exact_decimal_and_method(report_db):
    repo = PaymentRepository(report_db)
    add_payment(repo, 1, amount="0.10")
    add_payment(repo, 2, amount="0.20")
    add_payment(repo, 3, amount="10.00", method="card")
    add_payment(repo, 4, amount="99.00", paid_at=WINDOW.end)
    totals = repo.aggregate(WINDOW, "cash")
    assert totals.payment_count == 2
    assert totals.total_amount == Decimal("0.30")
    assert isinstance(totals.total_amount, Decimal)
    assert repo.aggregate(WINDOW, None).total_amount == Decimal("10.30")
    assert repo.aggregate(WINDOW, "transfer").total_amount == Decimal("0.00")


def test_query_values_are_bound_as_data(report_db):
    repo = PaymentRepository(report_db)
    add_payment(repo, 1)
    rows, total = repo.list(PaymentQuery(method="cash' OR 1=1 --"))
    assert rows == []
    assert total == 0
