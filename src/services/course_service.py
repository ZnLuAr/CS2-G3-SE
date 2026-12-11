"""课程模板与课次服务：模板增改查启停、排课、取消课次、按请求编号核实与课次只读查询。

权限在服务层校验；写操作不提交：数据变更由调用方 Logic 在本次事务中提交或回滚。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING

from src.db.booking_repo import BookingRepository
from src.db.course_repo import CoachRepository, CourseRepository, RoomRepository, SessionRepository
from src.db.operation_repo import OperationRepository
from src.errors import (
    ConflictError,
    InvalidInputError,
    InvalidState,
    NotFoundError,
    PermissionDenied,
    ScheduleConflict,
    StorageError,
)
from src.models.contracts import (
    Actor,
    CourseInput,
    CourseKind,
    CourseView,
    DateWindow,
    NamedQuery,
    Page,
    PageRequest,
    SessionInput,
    SessionQuery,
    SessionStatus,
    SessionView,
)
from src.services.auth_service import AuthService
from src.services.member_service import normalize_request_id
from src.services.validation import require_positive_id, require_timestamp

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from src.models.operation import OperationRecord

_SESSION_STATUSES: tuple[SessionStatus, ...] = ("scheduled", "completed", "cancelled")


class CourseService:
    """课程模板与课次服务。

    actor 来自可信登录会话，每个方法先复核身份再检查权限与数据范围。
    """

    def __init__(self, auth: AuthService) -> None:
        """接收共用身份校验服务。"""
        self._auth = auth

    # ===== 课程模板 =====
    def create_course(self, session: Session, actor: Actor, data: CourseInput) -> CourseView:
        """管理员输入完整课程名称、可空说明、private 类型与 1～150 分钟时长，创建后返回 CourseView。

        权限：管理员。异常：PermissionDenied；InvalidInputError 字段非法。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role != "admin":
            raise PermissionDenied("只有管理员可以维护课程模板")
        normalized = _normalize_course_input(data)
        return CourseRepository(session).create(normalized)

    def update_course(self, session: Session, actor: Actor, course_id: int, data: CourseInput) -> CourseView:
        """管理员输入模板编号与完整条款，锁内更新后返回 CourseView。

        先校验输入再锁定模板：校验失败不触达仓储、无写入，原值不变。
        只更新模板行；已发课次的名称、类型、时长快照独立保存，不联动。
        异常：PermissionDenied、InvalidInputError、NotFoundError。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role != "admin":
            raise PermissionDenied("只有管理员可以维护课程模板")
        target_id = require_positive_id(course_id, "课程模板编号")
        normalized = _normalize_course_input(data)

        repository = CourseRepository(session)
        if repository.lock(target_id) is None:
            raise NotFoundError("课程模板不存在")
        return repository.update(target_id, normalized)

    def get_course(self, session: Session, actor: Actor, course_id: int) -> CourseView:
        """输入模板编号，返回 CourseView。不修改数据。

        管理员可查全部，允许浏览课次的其他角色限启用模板；
        归档模板对非管理员返回与不存在相同的错误，隐藏存在性。
        异常：InvalidInputError 编号不合法；NotFoundError 不存在或不可见。
        """
        current = self._auth.verify_actor(session, actor)
        target_id = require_positive_id(course_id, "课程模板编号")
        view = CourseRepository(session).get(target_id)
        if view is None or (current.role != "admin" and not view.is_active):
            raise NotFoundError("课程模板不存在")
        return view

    def list_courses(self, session: Session, actor: Actor, query: NamedQuery) -> Page[CourseView]:
        """输入名称、启用与分页条件，返回按 id 升序的 Page[CourseView]。不修改数据。

        管理员可查全部，其他允许角色限启用模板：非管理员时把启用筛选强制为 True。
        异常：InvalidInputError 查询条件不合法。
        """
        current = self._auth.verify_actor(session, actor)
        paging = _normalize_paging(query)
        keyword = _normalize_keyword(query)
        if query.is_active is not None and type(query.is_active) is not bool:
            raise InvalidInputError("启用筛选不合法")
        is_active = True if current.role != "admin" else query.is_active
        scoped = NamedQuery(keyword=keyword, is_active=is_active, paging=paging)
        return CourseRepository(session).list(scoped)

    def set_course_active(self, session: Session, actor: Actor, course_id: int, is_active: bool) -> CourseView:
        """管理员输入模板编号与布尔状态，锁内更新后返回 CourseView。

        归档模板不做 scheduled 课次检查：已有课次及预约仍可处理和查询，
        「归档后不能据此新排课」由创建课次的入口在锁内重查模板启用状态承接。
        同目标状态重复启停直接以锁定行构造 View 返回，不写数据。
        异常：PermissionDenied、InvalidInputError、NotFoundError。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role != "admin":
            raise PermissionDenied("只有管理员可以归档或恢复课程模板")
        target_id = require_positive_id(course_id, "课程模板编号")
        if type(is_active) is not bool:
            raise InvalidInputError("目标状态不合法")

        repository = CourseRepository(session)
        course = repository.lock(target_id)
        if course is None:
            raise NotFoundError("课程模板不存在")
        if course.is_active == is_active:
            # 一致性读沿用事务先前快照可能返回旧状态，锁定行才是本次观察到的事实。
            return CourseView(
                id=course.id, name=course.name, description=course.description,
                kind=course.kind, duration_minutes=course.duration_minutes,
                is_active=course.is_active, created_at=course.created_at,
                updated_at=course.updated_at,
            )
        return repository.set_active(target_id, is_active)

    # ===== 课次 =====
    def create_session(self, session: Session, actor: Actor, data: SessionInput, request_id: str) -> SessionView:
        """管理员排课：校验输入、锁定模板教练与场地并复核冲突后创建课次（幂等）。

        相同 request_id、相同操作者与相同内容重试时返回原课次的当前 View，不重复排课。
        锁序按合同 12.4.2 列出的顺序取得：courses → coaches → rooms → course_sessions；
        全部业务行锁取得后生成一次 UTC 当前时刻，再重查启用状态、开始时刻、模板时长
        （以锁内读到的为准）与撞期（has_conflict 锁定当前读），并在锁定读中复核
        operation_records 是否有等锁期间提交的并发胜者。
        数据变更：一条 course_sessions（名称与类型快照、容量 1、状态 scheduled）和
        一条 operation_records（result_id 为课次编号），由调用方 Logic 在同一事务提交。
        异常：PermissionDenied 非管理员；InvalidInputError 输入不合法；
        NotFoundError 模板、教练或场地不存在；InvalidState 停用或开始时刻已到；
        ScheduleConflict 教练或场地撞期；ConflictError 编号已被其他内容使用；
        StorageError 重放时原课次缺失。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role != "admin":
            raise PermissionDenied("当前角色不能排课")
        starts_at, ends_at = _validate_session_window(data)
        payload_hash = _payload_hash(data, starts_at=starts_at, ends_at=ends_at)
        canonical_request_id = normalize_request_id(request_id)

        operations = OperationRepository(session)
        sessions = SessionRepository(session)
        # 首次读取操作记录只能是普通查询（合同 12.4.2）；等锁后再以锁定读复核。
        existing = operations.get_by_request(canonical_request_id)
        if existing is not None:
            return self._replay_create_session(existing, current, payload_hash, sessions)

        course = CourseRepository(session).lock(data.course_id)
        if course is None:
            raise NotFoundError("课程模板不存在")
        coach = CoachRepository(session).lock(data.coach_id)
        if coach is None:
            raise NotFoundError("教练不存在")
        room = RoomRepository(session).lock(data.room_id)
        if room is None:
            raise NotFoundError("场地不存在")
        # 全部业务行锁取得后生成一次当前时刻，之后的判定都用这一个值。
        now = datetime.now(timezone.utc)
        if not course.is_active:
            raise InvalidState("课程模板已停用，不能排课")
        if not coach.is_active:
            raise InvalidState("教练已停用，不能排课")
        if not room.is_active:
            raise InvalidState("场地已停用，不能排课")
        if now >= starts_at:
            raise InvalidState("开始时刻已到，不能再排该课次")
        if course.kind != "private":
            raise InvalidInputError("课程类型不支持排课")
        # 模板可能被并发修改：以锁内读到的时长为准做秒级相等复核。
        if ends_at - starts_at != timedelta(minutes=course.duration_minutes):
            raise InvalidInputError("起止时间差必须等于模板时长")
        # 取得全部业务行锁后以锁定当前读复核操作记录（合同 12.4.2）；
        # 命中说明等锁期间有并发胜者提交，回放其结果且不再取得其他业务锁。
        late = operations.get_by_request_for_update(canonical_request_id)
        if late is not None:
            return self._replay_create_session(late, current, payload_hash, sessions)
        if sessions.has_conflict(
            coach_id=data.coach_id, room_id=data.room_id,
            window=DateWindow(start=starts_at, end=ends_at),
        ):
            raise ScheduleConflict("教练或场地在该时段已有课次")
        view = sessions.create(data, course_name=course.name, kind=course.kind)
        operations.create(
            request_id=canonical_request_id,
            actor_id=current.account_id,
            operation="create_session",
            payload_hash=payload_hash,
            result_id=view.id,
        )
        return view

    def get_session(self, session: Session, actor: Actor, session_id: int) -> SessionView:
        """输入课次编号，返回 SessionView。不修改数据。

        会员限未开课的 scheduled 课次，教练限本人课次，前台和管理员可查全部；
        越出数据范围与不存在统一抛 NotFoundError，不泄露停用或他人课次的存在性。
        异常：InvalidInputError 编号不合法；NotFoundError 不存在或不可见。
        """
        current = self._auth.verify_actor(session, actor)
        target_id = require_positive_id(session_id, "课次编号")
        view = SessionRepository(session).get(target_id)
        if view is None:
            raise NotFoundError("课次不存在")
        if current.role == "member":
            if view.status != "scheduled" or view.starts_at <= datetime.now(timezone.utc):
                raise NotFoundError("课次不存在")
        elif current.role == "coach":
            if actor.coach_id is None or view.coach.id != actor.coach_id:
                raise NotFoundError("课次不存在")
        return view

    def list_sessions(self, session: Session, actor: Actor, query: SessionQuery) -> Page[SessionView]:
        """输入日期窗口、教练、场地、类型、状态与分页条件，按 starts_at ASC, id ASC
        返回 Page[SessionView]。不修改数据。

        角色范围在 SQL 计数与分页前应用：会员只看尚未开始的 scheduled 课次
        （当前时刻在进入事务快照前生成一次）；教练恒为本人课表，传入的教练编号
        被覆盖为本人编号，结果不附带任何会员资料；前台和管理员看全部。
        异常：InvalidInputError 查询条件不合法。
        """
        current = self._auth.verify_actor(session, actor)
        paging = _validate_session_query(query)

        scope_coach_id: int | None = None
        bookable_after: datetime | None = None
        if current.role == "member":
            bookable_after = datetime.now(timezone.utc)
        elif current.role == "coach":
            scope_coach_id = actor.coach_id
        # 教练恒为本人课表：查询条件里的教练编号覆盖为本人编号，与范围一致，
        # 传入他人编号既不报错也不返回他人课次。
        coach_id = scope_coach_id if scope_coach_id is not None else query.coach_id
        return SessionRepository(session).list(
            SessionQuery(
                kind=query.kind, coach_id=coach_id, room_id=query.room_id,
                window=query.window, status=query.status, paging=paging,
            ),
            scope_coach_id=scope_coach_id, bookable_after=bookable_after,
        )

    def get_session_by_request(self, session: Session, actor: Actor, request_id: str) -> SessionView:
        """按幂等请求编号核实课次，返回该课次的当前 SessionView。不修改数据。

        权限：原操作者本人或管理员；其他角色与没有记录统一抛 NotFoundError，
        不泄露他人请求结果的存在性。返回的是当前状态的 View：课次可能已被
        结束或取消，看到的不是排课时的快照。接受创建与取消课次两类操作记录
        （合同 12.7.1，取消记录由取消课次功能产生）。
        异常：InvalidInputError 编号格式不合法；NotFoundError 没有该编号的结果、
        或结果对当前身份不可见、或原课次已不存在；ConflictError 该编号对应其他操作。
        """
        current = self._auth.verify_actor(session, actor)
        canonical_request_id = normalize_request_id(request_id)

        record = OperationRepository(session).get_by_request(canonical_request_id)
        if record is None:
            raise NotFoundError("该请求编号没有对应的课次结果")
        if record.actor_id != current.account_id and current.role != "admin":
            raise NotFoundError("该请求编号没有对应的课次结果")
        if record.operation not in ("create_session", "cancel_session"):
            raise ConflictError("该请求编号对应其他操作")

        view = SessionRepository(session).get(record.result_id)
        if view is None:
            raise NotFoundError("原请求的课次不存在")
        return view

    def complete_session(self, session: Session, actor: Actor, session_id: int) -> SessionView:
        """本课教练或管理员结束课次：锁定课次复核状态后仅把 status 改为 completed。

        重复结束靠状态复核幂等：再次调用返回课次的当前 View，不写数据，因此
        本方法不带请求编号（合同 13.2.4）；幂等分支里课次的状态与更新时间取
        锁定行、占用数取开放预约的锁定当前读，关联资料沿用事务快照，不沿用
        等锁前建立的一致性读快照。只改课次状态，不动预约与候补；仍有开放
        预约（reserved 或 checked_in）时拒绝结束，消课或缺席结算由预约入口
        完成后才能结束。锁定课次后生成一次当前时刻再判定。
        权限：本课教练（actor.coach_id 与课次 coach_id 一致）或管理员；
        其他角色与不存在的课次统一抛 NotFoundError，不泄露他人课次存在性。
        异常：InvalidInputError 编号不合法；NotFoundError 不存在或越权；
        InvalidState 已取消、未下课或仍有开放预约；StorageError 幂等读取失败。
        """
        current = self._auth.verify_actor(session, actor)
        target_id = require_positive_id(session_id, "课次编号")
        sessions = SessionRepository(session)
        target = sessions.lock(target_id)
        if target is None:
            raise NotFoundError("课次不存在")
        if current.role != "admin" and current.coach_id != target.coach_id:
            raise NotFoundError("课次不存在")
        # 锁内确认课次存在后再生成当前时刻，之后的判定都用这一个值。
        now = datetime.now(timezone.utc)
        if target.status == "completed":
            # 关联资料沿用事务快照；状态与更新时间取锁定行、占用数取锁定当前读，
            # 不沿用等锁前建立的一致性读快照（合同 13.2.4 要求返回当前 View）。
            base = sessions.get(target_id)
            if base is None:
                raise StorageError("读取课次失败")
            occupied = BookingRepository(session).count_open_for_session(target_id)
            return replace(
                base,
                status=target.status,
                updated_at=target.updated_at,
                occupied_count=occupied,
                available_count=0,  # 只有 scheduled 课次计余位，与仓储的视图换算同口径
            )
        if target.status == "cancelled":
            raise InvalidState("课次已取消，不能结束")
        if now < target.ends_at:
            raise InvalidState("课次尚未下课，不能结束")
        if BookingRepository(session).has_open_for_session(target_id):
            raise InvalidState("仍有已预约或已签到的学员，结算后才能结束课次")
        completed = sessions.set_status(target_id, "completed")
        # 开放预约检查已在锁内通过，已完成课次的占用数以它为准，不沿用快照回读。
        return replace(completed, occupied_count=0)

    def cancel_session(self, session: Session, actor: Actor, session_id: int, request_id: str) -> SessionView:
        """管理员取消课次；本方法维护课程状态和操作记录。

        ReservationLogic 统筹同事务内的预约占用释放、候补关闭与通知：
        本方法在候选集合稳定、全部行锁已取得的编排最后一步被调用，课次行
        已由 Logic 锁定，这里重入锁复核最新状态后写 cancelled 与操作记录。
        开课边界与当前时刻的复核在 Logic；候选漂移的重开循环也在 Logic。
        非管理员抛 PermissionDenied；课次已完成或已取消抛 InvalidState。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role != "admin":
            raise PermissionDenied("只有管理员可以取消课次")
        require_positive_id(session_id, "课次编号")
        canonical_request_id = normalize_request_id(request_id)
        payload_hash = _cancel_session_payload_hash(session_id)
        target = SessionRepository(session).lock(session_id)
        if target is None:
            raise NotFoundError("课次不存在")
        # 课次锁内以锁定读复核操作记录：空课次的并发同编号取消不走候选漂移
        # 重开，胜者提交后本事务重取候选仍为空、状态检查会误判「课次已取消」；
        # 命中说明等锁期间有并发胜者提交，按回放规则返回当前 View，不再改状态。
        record = OperationRepository(session).get_by_request_for_update(canonical_request_id)
        if record is not None:
            return self._replay_cancel_session(session, record, current, session_id, payload_hash)
        if target.status == "completed":
            raise InvalidState("课次已完成，不能取消")
        if target.status == "cancelled":
            raise InvalidState("课次已取消")
        view = SessionRepository(session).set_status(session_id, "cancelled")
        OperationRepository(session).create(
            request_id=canonical_request_id, actor_id=current.account_id,
            operation="cancel_session", payload_hash=payload_hash, result_id=session_id,
        )
        return view

    def _replay_cancel_session(
        self,
        session: Session,
        record: OperationRecord,
        current: Actor,
        session_id: int,
        payload_hash: str,
    ) -> SessionView:
        """核对已存在的请求记录并返回课次的当前 View；内容不同时抛冲突。

        操作名、操作者与内容摘要任一不一致说明该编号被其他请求占用；
        原课次已被删除属于存储不一致，抛 StorageError。
        """
        if not _is_same_cancel_session_request(record, current.account_id, payload_hash):
            raise ConflictError("该请求编号已用于其他内容，请使用新的请求编号")
        view = SessionRepository(session).get(session_id)
        if view is None:
            raise StorageError("原请求的课次不存在，无法重放结果")
        return view

    def _replay_create_session(
        self,
        record: OperationRecord,
        current: Actor,
        payload_hash: str,
        sessions: SessionRepository,
    ) -> SessionView:
        """核对已存在的请求记录并返回原课次的当前 View；内容不同时抛冲突。

        操作名、操作者与内容摘要任一不一致说明该编号被其他请求占用；
        原课次已被删除属于存储不一致，抛 StorageError。
        """
        if (
            record.operation != "create_session"
            or record.actor_id != current.account_id
            or record.payload_hash != payload_hash
        ):
            raise ConflictError("该请求编号已用于其他内容，请使用新的请求编号")

        view = sessions.get(record.result_id)
        if view is None:
            raise StorageError("原请求的课次不存在，无法重放结果")
        return view


def _validate_session_window(data: SessionInput) -> tuple[datetime, datetime]:
    """校验排课输入并返回换算到 UTC 的起止时刻。

    三个编号须为正整数，起止时刻须带时区且开始早于结束；时间差不超过 150 分钟，
    且为整分钟（与模板时长的秒级相等在锁定模板后以锁内读到的时长复核）。
    不限定营业时段：任何时段的合法窗口都接受。校验失败抛 InvalidInputError。
    """
    if not isinstance(data, SessionInput):
        raise InvalidInputError("排课资料格式不正确")
    require_positive_id(data.course_id, "课程模板编号")
    require_positive_id(data.coach_id, "教练编号")
    require_positive_id(data.room_id, "场地编号")
    starts_at = require_timestamp(data.starts_at)
    ends_at = require_timestamp(data.ends_at)
    if starts_at >= ends_at:
        raise InvalidInputError("结束时刻必须晚于开始时刻")
    gap = ends_at - starts_at
    if gap.total_seconds() > 150 * 60:
        raise InvalidInputError("课时时长不能超过 150 分钟")
    if gap.total_seconds() % 60 != 0:
        raise InvalidInputError("起止时间差必须是整分钟且等于模板时长")
    return starts_at, ends_at


def _cancel_session_payload_hash(session_id: int) -> str:
    """按合同 12.7.1 计算取消课次请求内容摘要：规范载荷只含 session_id。

    不含 request_id；使用 separators=(",", ":")、ensure_ascii=False，再对
    UTF-8 字节取 SHA-256 小写十六进制。
    """
    encoded = json.dumps({"session_id": session_id}, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _is_same_cancel_session_request(
    record: OperationRecord, actor_id: int, payload_hash: str,
) -> bool:
    """判断请求记录是否就是这一次取消课次请求（合同 12.7.2 的四项匹配）。

    请求编号由查询条件给定，这里核对其余三项：操作名、操作者与内容摘要。
    服务内锁定读命中后的回放与用例层回放前的核对共用这一判断。
    """
    return (
        record.operation == "cancel_session"
        and record.actor_id == actor_id
        and record.payload_hash == payload_hash
    )


def _payload_hash(data: SessionInput, *, starts_at: datetime, ends_at: datetime) -> str:
    """按合同 12.7.1 计算排课请求内容摘要。

    规范载荷按合同表内字段顺序写出（create_session 为 course_id、coach_id、
    room_id、starts_at、ends_at），不含 request_id；起止时刻是换算到 UTC 后的
    isoformat 字符串；使用 separators=(",", ":")、ensure_ascii=False，再对
    UTF-8 字节取 SHA-256 小写十六进制。
    """
    payload = {
        "course_id": data.course_id,
        "coach_id": data.coach_id,
        "room_id": data.room_id,
        "starts_at": starts_at.isoformat(),
        "ends_at": ends_at.isoformat(),
    }
    encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _normalize_course_input(data: CourseInput) -> CourseInput:
    """校验课程模板输入：名称 1～100 字、说明 None 或 1～1000 字、类型 private、
    时长 1～150 的整数分钟。

    说明去空白后为空按 None 处理（清空说明是合法提交）。
    """
    if not isinstance(data, CourseInput):
        raise InvalidInputError("课程模板格式不正确")
    name = data.name.strip() if isinstance(data.name, str) else ""
    if not 1 <= len(name) <= 100:
        raise InvalidInputError("课程名称须为 1 至 100 字")

    description: str | None
    if data.description is None:
        description = None
    elif not isinstance(data.description, str):
        raise InvalidInputError("课程说明须为空或 1 至 1000 字")
    else:
        stripped = data.description.strip()
        if stripped == "":
            description = None
        elif 1 <= len(stripped) <= 1000:
            description = stripped
        else:
            raise InvalidInputError("课程说明须为空或 1 至 1000 字")

    if data.kind != "private":
        raise InvalidInputError("课程类型当前只支持私教")
    if type(data.duration_minutes) is not int or not 1 <= data.duration_minutes <= 150:
        raise InvalidInputError("默认时长须为 1 至 150 的整数分钟")
    return replace(data, name=name, description=description)


def _validate_session_query(query: SessionQuery) -> PageRequest:
    """校验课次查询条件，返回规范化后的分页。

    教练、场地与类型编号须为正整数；时间窗口两端须带时区，按换算后的
    UTC 值比较开始早于结束；状态与类型只接受合同允许的字面量。
    """
    if not isinstance(query, SessionQuery):
        raise InvalidInputError("课次查询格式不正确")
    if query.coach_id is not None:
        require_positive_id(query.coach_id, "教练编号")
    if query.room_id is not None:
        require_positive_id(query.room_id, "场地编号")
    if query.window is not None:
        window_start = require_timestamp(query.window.start)
        window_end = require_timestamp(query.window.end)
        # 带同一 tzinfo 的两个时刻按墙上时间比较，夏令时回拨的重复小时内会误判，
        # 因此比较换算后的 UTC 值。
        if window_start >= window_end:
            raise InvalidInputError("时间窗口须满足开始早于结束")
    if query.status is not None and query.status not in _SESSION_STATUSES:
        raise InvalidInputError("状态筛选不合法")
    if query.kind is not None and query.kind != "private":
        raise InvalidInputError("类型筛选不合法")

    paging = query.paging
    if not isinstance(paging, PageRequest):
        raise InvalidInputError("查询条件不正确")
    if type(paging.page) is not int or paging.page < 1 or type(paging.page_size) is not int \
            or not 1 <= paging.page_size <= 100:
        raise InvalidInputError("页码须为有效正整数，每页条数须为 1 至 100")
    return PageRequest(page=paging.page, page_size=paging.page_size)


def _normalize_paging(query: NamedQuery) -> PageRequest:
    """校验目录查询的分页：页码为正整数，每页条数 1 到 100。"""
    if not isinstance(query, NamedQuery) or not isinstance(query.paging, PageRequest):
        raise InvalidInputError("查询条件不正确")
    paging = query.paging
    if type(paging.page) is not int or paging.page < 1 or type(paging.page_size) is not int \
            or not 1 <= paging.page_size <= 100:
        raise InvalidInputError("页码须为有效正整数，每页条数须为 1 至 100")
    return PageRequest(page=paging.page, page_size=paging.page_size)


def _normalize_keyword(query: NamedQuery) -> str:
    """校验目录查询的关键词：去空白后不超过 100 字，空串表示不过滤。"""
    keyword = query.keyword
    if not isinstance(keyword, str):
        raise InvalidInputError("搜索关键词不合法")
    stripped = keyword.strip()
    if len(stripped) > 100:
        raise InvalidInputError("搜索关键词最多 100 字")
    return stripped
