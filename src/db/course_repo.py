"""教练、课程模板、场地与课次的数据访问。

仓储只使用调用方传入的会话：不提交、不输出提示、不转业务异常。
未命中查询返回 None，由服务层转换成项目异常。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import column, select, table, text

from src.db.support import from_db_utc, to_db_utc
from src.errors.storage import StorageError
from src.models.contracts import (
    CoachInput,
    CoachView,
    CourseInput,
    CourseKind,
    CourseView,
    DateWindow,
    NamedQuery,
    Page,
    RoomInput,
    RoomView,
    SessionInput,
    SessionQuery,
    SessionStatus,
    SessionView,
)
from src.models.course import Coach, Course, CourseSession, Room

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


_COURSE_SESSIONS = table("course_sessions", column("id"))

# 课次详情的固定 SELECT：课次行加三张关联表的当前资料和预约占用计数。
# get 与 list 共用同一段 SQL 与同一个行组装函数，避免两处口径漂移。
_SESSION_SELECT = """
SELECT s.*, c.name AS course_title, c.description, c.kind AS course_kind,
       c.duration_minutes AS course_duration, c.is_active AS course_active,
       c.created_at AS course_created, c.updated_at AS course_updated,
       co.name AS coach_name, co.phone AS coach_phone, co.is_active AS coach_active,
       co.created_at AS coach_created, co.updated_at AS coach_updated,
       r.name AS room_name, r.location, r.is_active AS room_active,
       r.created_at AS room_created, r.updated_at AS room_updated,
       (SELECT COUNT(*) FROM bookings b
        WHERE b.session_id = s.id AND b.status IN ('reserved', 'checked_in')) AS occupied
FROM course_sessions s
JOIN courses c ON c.id = s.course_id
JOIN coaches co ON co.id = s.coach_id
JOIN rooms r ON r.id = s.room_id
"""


class CoachRepository:
    """教练数据访问；只使用传入会话，不提交、不输出提示。

    返回 None 的查询由服务转换异常；写入失败交由服务清理事务。
    """

    def __init__(self, session: Session) -> None:
        """接收业务服务当前事务所用的数据库会话。"""
        self._session = session

    def get(self, coach_id: int) -> CoachView | None:
        """查询教练详情；未找到返回 None。

        数据库以无时区 DATETIME(6) 存 UTC，读取时补回 UTC 时区。
        """
        row = self._session.execute(text(
            "SELECT id, name, phone, is_active, created_at, updated_at "
            "FROM coaches WHERE id = :coach_id"
        ), {"coach_id": coach_id}).mappings().first()
        if row is None:
            return None
        return _to_coach_view(dict(row))

    def list(self, query: NamedQuery) -> Page[CoachView]:
        """按 id 升序稳定分页查询教练；启用与关键词筛选由服务在 query 中约束。

        COUNT 与当页查询使用同一组筛选条件，避免总数与分页口径不一致。
        """
        where, params = _catalog_filters(query)
        total = self._session.execute(
            text(f"SELECT COUNT(*) FROM coaches WHERE {where}"), params,
        ).scalar_one()
        offset = (query.paging.page - 1) * query.paging.page_size
        rows = self._session.execute(text(
            "SELECT id, name, phone, is_active, created_at, updated_at "
            f"FROM coaches WHERE {where} "
            "ORDER BY id ASC LIMIT :limit OFFSET :offset"
        ), {**params, "limit": query.paging.page_size, "offset": offset}).mappings().all()
        return Page(
            items=[_to_coach_view(dict(row)) for row in rows],
            total=int(total), page=query.paging.page, page_size=query.paging.page_size,
        )

    def create(self, data: CoachInput) -> CoachView:
        """新增教练档案并返回数据库实际保存的值；账号关联由身份服务协调。

        写入 is_active=TRUE；created_at 与 updated_at 由仓储按 UTC 生成，
        避免依赖数据库会话时区。插入后按主键回读。
        """
        now = _utc_now()
        result = self._session.execute(text(
            "INSERT INTO coaches (name, phone, is_active, created_at, updated_at) "
            "VALUES (:name, :phone, TRUE, :created_at, :updated_at)"
        ), {
            "name": data.name, "phone": data.phone,
            "created_at": now, "updated_at": now,
        })
        created = self.get(result.lastrowid)
        if created is None:
            raise StorageError("保存教练档案失败")
        return created

    def update(self, coach_id: int, data: CoachInput) -> CoachView:
        """完整更新教练姓名和可空联系方式；只改这三列，不触碰账号关联与课次。

        调用方须已在同一事务内持有该教练的行锁；写入后按主键回读返回最新值。
        """
        self._session.execute(text(
            "UPDATE coaches SET name = :name, phone = :phone, updated_at = :updated_at "
            "WHERE id = :coach_id"
        ), {
            "name": data.name, "phone": data.phone,
            "updated_at": _utc_now(), "coach_id": coach_id,
        })
        updated = self.get(coach_id)
        if updated is None:
            raise StorageError("保存教练档案失败")
        return updated

    def set_active(self, coach_id: int, active: bool) -> CoachView:
        """更改教练启用状态；调用方须已持行锁并完成 scheduled 课次检查。

        只更新 is_active 与 updated_at，不删除或修改历史课次；回读返回最新值。
        """
        self._session.execute(text(
            "UPDATE coaches SET is_active = :active, updated_at = :updated_at "
            "WHERE id = :coach_id"
        ), {"active": active, "updated_at": _utc_now(), "coach_id": coach_id})
        updated = self.get(coach_id)
        if updated is None:
            raise StorageError("保存教练档案失败")
        return updated

    def set_account(self, coach_id: int, account_id: int) -> CoachView:
        """写入教练账号关联，供身份服务在取得账号和档案锁后调用。

        关联存储于 coach_account_links；公开操作经过 AuthLogic 和 AuthService。

        返回：CoachView；当前仅占位，调用抛 NotImplementedError。"""
        raise NotImplementedError("CoachRepository.set_account 尚未实现")

    def lock(self, coach_id: int) -> Coach | None:
        """锁定并读取最新教练档案；用于停用检查与排课冲突校验。"""
        row = self._session.execute(text(
            "SELECT id, name, phone, is_active, created_at, updated_at "
            "FROM coaches WHERE id = :coach_id FOR UPDATE"
        ), {"coach_id": coach_id}).mappings().first()
        if row is None:
            return None
        values = dict(row)
        values["is_active"] = bool(values["is_active"])
        for field in ("created_at", "updated_at"):
            values[field] = from_db_utc(values[field])
        return Coach(**values)


class CourseRepository:
    """课程模板数据访问；只使用传入会话，不提交、不输出提示。

    返回 None 的查询由服务转换异常；写入失败交由服务清理事务。
    """

    def __init__(self, session: Session) -> None:
        """接收业务服务当前事务所用的数据库会话。"""
        self._session = session

    def get(self, course_id: int) -> CourseView | None:
        """查询课程模板详情；未找到返回 None。"""
        row = self._session.execute(text(
            "SELECT id, name, description, kind, duration_minutes, is_active, "
            "created_at, updated_at FROM courses WHERE id = :course_id"
        ), {"course_id": course_id}).mappings().first()
        if row is None:
            return None
        return _to_course_view(dict(row))

    def lock(self, course_id: int) -> Course | None:
        """在当前事务锁定课程模板并读取最新 Course，不存在返回 None。

        协调模板修改和排课快照；不提交。
        """
        row = self._session.execute(text(
            "SELECT id, name, description, kind, duration_minutes, is_active, "
            "created_at, updated_at FROM courses WHERE id = :course_id FOR UPDATE"
        ), {"course_id": course_id}).mappings().first()
        if row is None:
            return None
        values = dict(row)
        values["is_active"] = bool(values["is_active"])
        for field in ("created_at", "updated_at"):
            values[field] = from_db_utc(values[field])
        return Course(**values)

    def list(self, query: NamedQuery) -> Page[CourseView]:
        """按 id 升序稳定分页查询模板；启用与关键词筛选由服务在 query 中约束。"""
        where, params = _catalog_filters(query)
        total = self._session.execute(
            text(f"SELECT COUNT(*) FROM courses WHERE {where}"), params,
        ).scalar_one()
        offset = (query.paging.page - 1) * query.paging.page_size
        rows = self._session.execute(text(
            "SELECT id, name, description, kind, duration_minutes, is_active, "
            f"created_at, updated_at FROM courses WHERE {where} "
            "ORDER BY id ASC LIMIT :limit OFFSET :offset"
        ), {**params, "limit": query.paging.page_size, "offset": offset}).mappings().all()
        return Page(
            items=[_to_course_view(dict(row)) for row in rows],
            total=int(total), page=query.paging.page, page_size=query.paging.page_size,
        )

    def create(self, data: CourseInput) -> CourseView:
        """新增课程模板并返回数据库实际保存的值；类型由服务校验后传入。"""
        now = _utc_now()
        result = self._session.execute(text(
            "INSERT INTO courses (name, description, kind, duration_minutes, "
            "is_active, created_at, updated_at) "
            "VALUES (:name, :description, :kind, :duration_minutes, TRUE, "
            ":created_at, :updated_at)"
        ), {
            "name": data.name, "description": data.description, "kind": data.kind,
            "duration_minutes": data.duration_minutes,
            "created_at": now, "updated_at": now,
        })
        created = self.get(result.lastrowid)
        if created is None:
            raise StorageError("保存课程模板失败")
        return created

    def update(self, course_id: int, data: CourseInput) -> CourseView:
        """更新课程模板的名称、说明、类型与时长；已排课次的快照独立保存，不联动。

        调用方须已在同一事务内持有该模板的行锁；引用约束由服务检查。
        """
        self._session.execute(text(
            "UPDATE courses SET name = :name, description = :description, kind = :kind, "
            "duration_minutes = :duration_minutes, updated_at = :updated_at "
            "WHERE id = :course_id"
        ), {
            "name": data.name, "description": data.description, "kind": data.kind,
            "duration_minutes": data.duration_minutes,
            "updated_at": _utc_now(), "course_id": course_id,
        })
        updated = self.get(course_id)
        if updated is None:
            raise StorageError("保存课程模板失败")
        return updated

    def set_active(self, course_id: int, active: bool) -> CourseView:
        """归档或恢复课程模板；只更新 is_active 与 updated_at，不动已有课次。"""
        self._session.execute(text(
            "UPDATE courses SET is_active = :active, updated_at = :updated_at "
            "WHERE id = :course_id"
        ), {"active": active, "updated_at": _utc_now(), "course_id": course_id})
        updated = self.get(course_id)
        if updated is None:
            raise StorageError("保存课程模板失败")
        return updated


class RoomRepository:
    """场地数据访问；只使用传入会话，不提交、不输出提示。

    返回 None 的查询由服务转换异常；写入失败交由服务清理事务。
    """

    def __init__(self, session: Session) -> None:
        """接收业务服务当前事务所用的数据库会话。"""
        self._session = session

    def get(self, room_id: int) -> RoomView | None:
        """查询场地详情；未找到返回 None。"""
        row = self._session.execute(text(
            "SELECT id, name, location, is_active, created_at, updated_at "
            "FROM rooms WHERE id = :room_id"
        ), {"room_id": room_id}).mappings().first()
        if row is None:
            return None
        return _to_room_view(dict(row))

    def list(self, query: NamedQuery) -> Page[RoomView]:
        """按 id 升序稳定分页查询场地；启用与关键词筛选由服务在 query 中约束。"""
        where, params = _catalog_filters(query)
        total = self._session.execute(
            text(f"SELECT COUNT(*) FROM rooms WHERE {where}"), params,
        ).scalar_one()
        offset = (query.paging.page - 1) * query.paging.page_size
        rows = self._session.execute(text(
            "SELECT id, name, location, is_active, created_at, updated_at "
            f"FROM rooms WHERE {where} "
            "ORDER BY id ASC LIMIT :limit OFFSET :offset"
        ), {**params, "limit": query.paging.page_size, "offset": offset}).mappings().all()
        return Page(
            items=[_to_room_view(dict(row)) for row in rows],
            total=int(total), page=query.paging.page, page_size=query.paging.page_size,
        )

    def create(self, data: RoomInput) -> RoomView:
        """新增场地名称、可空位置和启用状态，并返回数据库实际保存的值。"""
        now = _utc_now()
        result = self._session.execute(text(
            "INSERT INTO rooms (name, location, is_active, created_at, updated_at) "
            "VALUES (:name, :location, TRUE, :created_at, :updated_at)"
        ), {
            "name": data.name, "location": data.location,
            "created_at": now, "updated_at": now,
        })
        created = self.get(result.lastrowid)
        if created is None:
            raise StorageError("保存场地失败")
        return created

    def update(self, room_id: int, data: RoomInput) -> RoomView:
        """完整更新场地名称和可空位置；只改这三列，已有课次保留排期。

        调用方须已在同一事务内持有该场地的行锁。
        """
        self._session.execute(text(
            "UPDATE rooms SET name = :name, location = :location, updated_at = :updated_at "
            "WHERE id = :room_id"
        ), {
            "name": data.name, "location": data.location,
            "updated_at": _utc_now(), "room_id": room_id,
        })
        updated = self.get(room_id)
        if updated is None:
            raise StorageError("保存场地失败")
        return updated

    def set_active(self, room_id: int, active: bool) -> RoomView:
        """停用或恢复场地；只更新 is_active 与 updated_at，历史课次不受影响。"""
        self._session.execute(text(
            "UPDATE rooms SET is_active = :active, updated_at = :updated_at "
            "WHERE id = :room_id"
        ), {"active": active, "updated_at": _utc_now(), "room_id": room_id})
        updated = self.get(room_id)
        if updated is None:
            raise StorageError("保存场地失败")
        return updated

    def lock(self, room_id: int) -> Room | None:
        """锁定并读取最新场地；用于停用检查与排课冲突校验。"""
        row = self._session.execute(text(
            "SELECT id, name, location, is_active, created_at, updated_at "
            "FROM rooms WHERE id = :room_id FOR UPDATE"
        ), {"room_id": room_id}).mappings().first()
        if row is None:
            return None
        values = dict(row)
        values["is_active"] = bool(values["is_active"])
        for field in ("created_at", "updated_at"):
            values[field] = from_db_utc(values[field])
        return Room(**values)


class SessionRepository:
    """具体课次数据访问；只使用传入会话，不提交、不输出提示。

    返回 None 的查询由服务转换异常；写入失败交由服务清理事务。
    """

    def __init__(self, session: Session) -> None:
        """接收业务服务当前事务所用的数据库会话。"""
        self._session = session

    def get(self, session_id: int) -> SessionView | None:
        """读取课次、关联资料及剩余名额，课次不存在时返回 None。"""
        row = self._session.execute(text(
            _SESSION_SELECT + " WHERE s.id = :session_id"
        ), {"session_id": session_id}).mappings().first()
        if row is None:
            return None
        return _to_session_view(dict(row))

    def list(
        self,
        query: SessionQuery,
        *,
        scope_coach_id: int | None,
        bookable_after: datetime | None,
    ) -> Page[SessionView]:
        """在角色范围内按 starts_at、id 升序稳定分页读取课表。

        教练传 scope_coach_id；会员传 bookable_after 并强制只读未开始的 scheduled 课次；
        前台和管理员两项都传 None。范围在计数和分页前应用，不附带会员名单。
        COUNT 与当页查询使用同一组筛选条件，同一快照内完成。
        """
        where, params = _session_filters(query, scope_coach_id=scope_coach_id,
                                         bookable_after=bookable_after)
        total = self._session.execute(
            text(f"SELECT COUNT(*) FROM course_sessions s WHERE {where}"), params,
        ).scalar_one()
        offset = (query.paging.page - 1) * query.paging.page_size
        rows = self._session.execute(text(
            _SESSION_SELECT
            + f" WHERE {where} ORDER BY s.starts_at ASC, s.id ASC "
            "LIMIT :limit OFFSET :offset"
        ), {**params, "limit": query.paging.page_size, "offset": offset}).mappings().all()
        return Page(
            items=[_to_session_view(dict(row)) for row in rows],
            total=int(total), page=query.paging.page, page_size=query.paging.page_size,
        )

    def create(
        self, data: SessionInput, *, course_name: str, kind: CourseKind,
    ) -> SessionView:
        """保存已校验的排课资料：编号与起止时刻来自输入，名称与类型快照由服务传入。

        容量写死 1、状态写死 scheduled（服务已校验，这里只落值，表 CHECK 是最终防线）。
        起止时刻经 to_db_utc 换算成无时区 UTC 后写入。插入后按主键回读组装
        SessionView；回读失败抛 StorageError，其余 SQLAlchemy 异常交调用方 Logic 映射。
        """
        result = self._session.execute(text(
            "INSERT INTO course_sessions "
            "(course_id, coach_id, room_id, course_name, kind, starts_at, ends_at, capacity, status) "
            "VALUES (:course_id, :coach_id, :room_id, :course_name, :kind, "
            ":starts_at, :ends_at, 1, 'scheduled')"
        ), {
            "course_id": data.course_id, "coach_id": data.coach_id, "room_id": data.room_id,
            "course_name": course_name, "kind": kind,
            "starts_at": to_db_utc(data.starts_at), "ends_at": to_db_utc(data.ends_at),
        })
        created = self.get(result.lastrowid)
        if created is None:
            raise StorageError("保存课次失败")
        return created

    def set_status(self, session_id: int, status: SessionStatus) -> SessionView:
        """只把课次状态改为目标值并返回最新 SessionView，不自行处理关联预约。

        调用方须已通过 lock 持有该课次的行锁并完成状态复核；本方法不加锁、
        不检查当前状态。updated_at 由数据库 ON UPDATE CURRENT_TIMESTAMP(6) 刷新。
        回读失败抛 StorageError。
        """
        self._session.execute(text(
            "UPDATE course_sessions SET status = :status WHERE id = :session_id"
        ), {"status": status, "session_id": session_id})
        updated = self.get(session_id)
        if updated is None:
            raise StorageError("更新课次状态失败")
        return updated

    def has_conflict(self, *, coach_id: int, room_id: int, window: DateWindow) -> bool:
        """锁定当前读检查教练或场地时间重叠，排除取消课次。

        调用方须先锁定教练和场地；不得沿用事务先前的一致性读快照。
        重叠按半开区间 [starts_at, ends_at) 判定：已有课次与新窗口重叠当且仅当
        starts_at < 窗口结束 且 ends_at > 窗口开始，相邻时段（结束等于另一节开始）
        不算冲突。FOR UPDATE 对扫描范围加记录锁与间隙锁，挡住并发事务在同一教练
        或场地时段内的插入。返回查到至少一行即 True，不区分教练冲突还是场地冲突。
        """
        row = self._session.execute(text(
            "SELECT s.id FROM course_sessions s "
            "WHERE s.status <> 'cancelled' "
            "AND (s.coach_id = :coach_id OR s.room_id = :room_id) "
            "AND s.starts_at < :window_end AND s.ends_at > :window_start "
            "LIMIT 1 FOR UPDATE"
        ), {
            "coach_id": coach_id, "room_id": room_id,
            "window_start": to_db_utc(window.start), "window_end": to_db_utc(window.end),
        }).first()
        return row is not None

    def has_scheduled_for_coach(self, coach_id: int) -> bool:
        """锁定当前读检查教练是否仍有 scheduled 课次；调用方已经锁定教练。

        命中教练的记录锁与间隙锁，同时挡住并发的该教练新排课插入。
        """
        row = self._session.execute(text(
            "SELECT 1 FROM course_sessions "
            "WHERE coach_id = :coach_id AND status = 'scheduled' LIMIT 1 FOR UPDATE"
        ), {"coach_id": coach_id}).first()
        return row is not None

    def has_scheduled_for_room(self, room_id: int) -> bool:
        """锁定当前读检查场地是否仍有 scheduled 课次；调用方已经锁定场地。"""
        row = self._session.execute(text(
            "SELECT 1 FROM course_sessions "
            "WHERE room_id = :room_id AND status = 'scheduled' LIMIT 1 FOR UPDATE"
        ), {"room_id": room_id}).first()
        return row is not None

    def lock(self, session_id: int) -> CourseSession | None:
        """锁定并读取最新课次，不存在时返回 None。"""
        row = self._session.execute(
            select(text("course_sessions.*")).select_from(_COURSE_SESSIONS)
            .where(_COURSE_SESSIONS.c.id == session_id).with_for_update(),
        ).mappings().first()
        if row is None:
            return None
        values = dict(row)
        for field in ("starts_at", "ends_at", "created_at", "updated_at"):
            values[field] = from_db_utc(values[field])
        return CourseSession(**values)


# ===== 共用工具 =====


def _utc_now() -> datetime:
    """生成写入 DATETIME(6) 列的当前 UTC 时刻（去时区）。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _escape_like(value: str) -> str:
    """把 LIKE 通配符转成字面量，避免用户输入 % 或 _ 扩大匹配范围。"""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _catalog_filters(query: NamedQuery) -> tuple[str, dict]:
    """教练、课程模板和场地列表共用的 WHERE 片段；值全部参数绑定。

    关键词按 name 包含匹配，is_active 精确匹配；无条件时返回恒真条件。
    """
    clauses: list[str] = []
    params: dict = {}
    keyword = (query.keyword or "").strip()
    if keyword:
        clauses.append("name LIKE :keyword ESCAPE '\\\\'")
        params["keyword"] = f"%{_escape_like(keyword)}%"
    if query.is_active is not None:
        clauses.append("is_active = :is_active")
        params["is_active"] = query.is_active
    return (" AND ".join(clauses) if clauses else "1 = 1"), params


def _session_filters(
    query: SessionQuery, *, scope_coach_id: int | None, bookable_after: datetime | None,
) -> tuple[str, dict]:
    """课次列表的 WHERE 片段；角色范围由服务算好后传入，仓储只忠实执行。"""
    clauses: list[str] = []
    params: dict = {}
    if scope_coach_id is not None:
        clauses.append("s.coach_id = :scope_coach_id")
        params["scope_coach_id"] = scope_coach_id
    if bookable_after is not None:
        # 会员只看尚未开始的 scheduled 课次；开始时刻恰好等于当前时刻的不可见。
        clauses.append("s.starts_at > :bookable_after")
        clauses.append("s.status = 'scheduled'")
        params["bookable_after"] = to_db_utc(bookable_after)
    if query.kind is not None:
        clauses.append("s.kind = :kind")
        params["kind"] = query.kind
    if query.coach_id is not None:
        clauses.append("s.coach_id = :coach_id")
        params["coach_id"] = query.coach_id
    if query.room_id is not None:
        clauses.append("s.room_id = :room_id")
        params["room_id"] = query.room_id
    if query.status is not None:
        clauses.append("s.status = :status")
        params["status"] = query.status
    if query.window is not None:
        # 课次落在哪一天以开始时刻为准；窗口语义为 [start, end)。
        clauses.append("s.starts_at >= :window_start")
        clauses.append("s.starts_at < :window_end")
        params["window_start"] = to_db_utc(query.window.start)
        params["window_end"] = to_db_utc(query.window.end)
    return (" AND ".join(clauses) if clauses else "1 = 1"), params


def _to_coach_view(values: dict) -> CoachView:
    """把 coaches 行转换为 CoachView；无时区时间按 UTC 补回时区。"""
    for key in ("created_at", "updated_at"):
        values[key] = from_db_utc(values[key])
    values["is_active"] = bool(values["is_active"])
    return CoachView(**values)


def _to_course_view(values: dict) -> CourseView:
    """把 courses 行转换为 CourseView。"""
    for key in ("created_at", "updated_at"):
        values[key] = from_db_utc(values[key])
    values["is_active"] = bool(values["is_active"])
    return CourseView(**values)


def _to_room_view(values: dict) -> RoomView:
    """把 rooms 行转换为 RoomView。"""
    for key in ("created_at", "updated_at"):
        values[key] = from_db_utc(values[key])
    values["is_active"] = bool(values["is_active"])
    return RoomView(**values)


def _to_session_view(row: dict) -> SessionView:
    """把课次联查行组装为 SessionView；get 与 list 共用同一组装口径。

    occupied_count 统计 reserved 与 checked_in；available_count 只在 scheduled
    时按容量减占用计算（不小于 0）；duration_minutes 由起止时刻差得出。
    """
    starts_at = from_db_utc(row["starts_at"])
    ends_at = from_db_utc(row["ends_at"])
    available_count = max(0, row["capacity"] - row["occupied"]) if row["status"] == "scheduled" else 0
    return SessionView(
        id=row["id"], course_name=row["course_name"], kind=row["kind"],
        course=CourseView(
            id=row["course_id"], name=row["course_title"], description=row["description"],
            kind=row["course_kind"], duration_minutes=row["course_duration"],
            is_active=bool(row["course_active"]), created_at=from_db_utc(row["course_created"]),
            updated_at=from_db_utc(row["course_updated"]),
        ),
        coach=CoachView(
            id=row["coach_id"], name=row["coach_name"], phone=row["coach_phone"],
            is_active=bool(row["coach_active"]), created_at=from_db_utc(row["coach_created"]),
            updated_at=from_db_utc(row["coach_updated"]),
        ),
        room=RoomView(
            id=row["room_id"], name=row["room_name"], location=row["location"],
            is_active=bool(row["room_active"]), created_at=from_db_utc(row["room_created"]),
            updated_at=from_db_utc(row["room_updated"]),
        ),
        starts_at=starts_at, ends_at=ends_at,
        duration_minutes=int((ends_at - starts_at).total_seconds() // 60),
        capacity=row["capacity"], occupied_count=row["occupied"],
        available_count=available_count, status=row["status"],
        created_at=from_db_utc(row["created_at"]), updated_at=from_db_utc(row["updated_at"]),
    )
