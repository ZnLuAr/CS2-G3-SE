"""验证初始脚本的索引比对规则：用构造的索引回读结果检查它接受 MySQL 的实际结果、拒绝哪些偏差。"""
from __future__ import annotations

import pytest

from tests.support.schema_script import (
    expected_implicit_indexes,
    index_mismatches,
    script_foreign_keys,
    script_indexes,
    script_primary_key,
    script_source,
    script_tables,
)

# 四类外键：已被声明索引覆盖（fk_sample_member）、需要自动索引的命名外键（fk_sample_package、fk_sample_coach）、
# 需要自动索引的未命名外键（session_id, coach_id）；最后一个未命名外键被前一个自动索引的最左前缀覆盖。
BODY = """
    id BIGINT PRIMARY KEY,
    member_id BIGINT NOT NULL,
    session_id BIGINT NOT NULL,
    coach_id BIGINT NOT NULL,
    lesson_package_id BIGINT,
    status VARCHAR(20) NOT NULL,
    UNIQUE KEY uq_sample_member_session (member_id, session_id),
    KEY ix_sample_session_status (session_id, status, id),
    CONSTRAINT fk_sample_member FOREIGN KEY (member_id) REFERENCES members(id),
    FOREIGN KEY (session_id, coach_id) REFERENCES course_sessions(id, coach_id),
    CONSTRAINT fk_sample_package FOREIGN KEY (lesson_package_id, member_id) REFERENCES lesson_packages(id, member_id),
    CONSTRAINT fk_sample_coach FOREIGN KEY (coach_id) REFERENCES coaches(id),
    FOREIGN KEY (session_id) REFERENCES course_sessions(id)
"""

# MySQL 按上述规则建完后 information_schema 中的索引：名称 → (是否唯一, 列)。
MYSQL_RESULT = {
    "PRIMARY": (True, ["id"]),
    "uq_sample_member_session": (True, ["member_id", "session_id"]),
    "ix_sample_session_status": (False, ["session_id", "status", "id"]),
    "session_id": (False, ["session_id", "coach_id"]),
    "fk_sample_package": (False, ["lesson_package_id", "member_id"]),
    "fk_sample_coach": (False, ["coach_id"]),
}


def _mutated(**changes) -> dict:
    """返回 MySQL 结果的一份副本，再按名称替换（值为 None 表示删掉该索引）。"""
    result = {name: value for name, value in MYSQL_RESULT.items() if changes.get(name, "") is not None}
    result.update({name: value for name, value in changes.items() if value is not None})
    return result


def test_expected_implicit_indexes_follow_mysql_rules():
    implicit = expected_implicit_indexes(script_indexes(BODY), script_primary_key(BODY), script_foreign_keys(BODY))

    assert implicit == [
        (None, ("session_id", "coach_id")),
        ("fk_sample_package", ("lesson_package_id", "member_id")),
        ("fk_sample_coach", ("coach_id",)),
    ]


def test_mysql_result_for_the_script_is_accepted():
    assert index_mismatches("sample", BODY, MYSQL_RESULT, {}) == []


def test_duplicated_unique_index_from_modify_column_is_checked_only_when_present():
    duplicated = {"member_id_2": "member_id"}

    assert index_mismatches("sample", BODY, MYSQL_RESULT, duplicated) == []
    with_index = {**MYSQL_RESULT, "member_id_2": (True, ["member_id"])}
    assert index_mismatches("sample", BODY, with_index, duplicated) == []
    assert index_mismatches("sample", BODY, {**MYSQL_RESULT, "member_id_2": (False, ["member_id"])}, duplicated)


@pytest.mark.parametrize(
    ("changes", "fragment"),
    [
        pytest.param({"session_id": (False, ["session_id", "coach_id", "id"])}, "外键自动索引应为", id="extra-column"),
        pytest.param({"coach_id": (False, ["coach_id"])}, "外键自动索引应为", id="second-index-for-one-fk"),
        pytest.param({"member_id": (False, ["member_id"])}, "外键自动索引应为", id="fk-already-covered"),
        pytest.param({"fk_sample_coach": (True, ["coach_id"])}, "外键自动索引应为", id="unique-flag"),
        pytest.param({"fk_sample_coach": None}, "外键自动索引应为", id="missing-index"),
        pytest.param({"fk_sample_coach": None, "coach": (False, ["coach_id"])}, "sample.fk_sample_coach", id="index-name"),
        pytest.param({"ix_sample_session_status": None}, "脚本声明的索引不存在", id="declared-index-missing"),
        pytest.param(
            {"uq_sample_member_session": (True, ["member_id"])}, "脚本声明 (True, ['member_id', 'session_id'])",
            id="declared-index-columns",
        ),
    ],
)
def test_deviations_from_the_script_are_reported(changes, fragment):
    problems = index_mismatches("sample", BODY, _mutated(**changes), {})

    assert problems, changes
    assert any(fragment in problem for problem in problems), problems


def test_real_script_never_needs_an_implicit_index_named_like_a_declared_one():
    """真实脚本中每个自动索引的名称都不能与本表已声明的索引重名，否则 MySQL 建表时直接报重复键名。"""
    needed = 0
    for table, body in script_tables(script_source()).items():
        declared = script_indexes(body)
        implicit = expected_implicit_indexes(declared, script_primary_key(body), script_foreign_keys(body))
        needed += len(implicit)

        for name, columns in implicit:
            assert name is None or name not in declared, (table, name)
            assert name is None or len(name) <= 64, (table, name)
    assert needed, "当前脚本确有需要自动索引的外键，这条规则不是空转"
