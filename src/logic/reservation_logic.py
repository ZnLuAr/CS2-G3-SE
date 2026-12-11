"""预约用例入口：创建预约、取消预约、预约查询核实、取消课次，以及候补的加入、退出与递补。

Logic 负责创建与关闭 Session、决定事务边界，并在提交成功后写操作日志。
权限与业务规则在服务内校验；取消课次要按候选快照整体取消或整体回滚，
由本层读候选快照、按锁序取得候选集合的锁并复核集合稳定，其余数据访问
仍在各领域服务内。预约与候补的互斥复核由预约服务调用候补服务完成。
候补递补没有操作者：取消预约提交后与周期核对任务共用同一套编排，先用
只读事务定位，再按会员、课次、课包、预约、候补记录的顺序加锁后写入；
每位候补的递补或关闭、整个课次的关闭各占独立事务，失败只记脱敏日志。
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from time import monotonic
from typing import TYPE_CHECKING, Callable

from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError

from src.db.booking_repo import BookingRepository
from src.db.connection import transaction
from src.db.course_repo import SessionRepository
from src.db.lesson_package_repo import LessonPackageRepository
from src.db.member_repo import MemberRepository
from src.db.operation_repo import OperationRepository
from src.db.support import is_duplicate_key
from src.errors import (
    CapacityExceeded,
    ConflictError,
    InsufficientLessonCredits,
    InvalidState,
    LessonPackageNotEligible,
    NotFoundError,
    OutcomeUnknownError,
    ScheduleConflict,
    StorageError,
)
from src.logging import Operation, Outcome, log_event
from src.logging.events import log_failure, report_log_failure
from src.models.contracts import BookingInput
from src.services.course_service import (
    _cancel_session_payload_hash, _is_same_cancel_session_request,
)
from src.services.member_service import normalize_request_id
from src.services.validation import require_positive_id

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from src.models.contracts import (
        Actor,
        BookingQuery,
        BookingView,
        Page,
        SessionView,
        WaitlistInput,
        WaitlistQuery,
        WaitlistSummaryView,
        WaitlistView,
    )
    from src.services.booking_service import BookingService
    from src.services.course_service import CourseService
    from src.services.notification_service import NotificationService
    from src.services.waitlist_service import WaitlistService


# 候补核对任务一轮最多开始处理的课次数；超出的课次留到后面的轮次。
RECONCILE_MAX_SESSIONS = 100
# 候补核对任务一轮的用时预算（秒）。命令行退出时要先等周期任务结束，这段时间是
# 用户能感知的等待，所以单轮不能无限延长。
RECONCILE_TIME_BUDGET_SECONDS = 5.0


class _CandidatesChanged(Exception):
    """取消课次或关闭课次候补的写事务内，候选集合与只读快照不一致的内部信号。

    只在本模块内使用，不进入公共异常体系；由各自的重开循环处理。
    对应的服务业务异常原样穿透给调用方。
    """


class _NoVacancy(Exception):
    """递补写事务内发现课次已没有空位的内部信号：不写入，结束本轮递补。"""


class _SessionNotBookable(Exception):
    """递补写事务内发现课次不再可预约的内部信号：关闭该课次的候补后结束。"""


class _HeadIneligible(Exception):
    """被尝试的候补已不符合预约条件的内部信号：关闭这一条后尝试下一位。"""


class ReservationLogic:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        booking_service: BookingService,
        course_service: CourseService,
        notification_service: NotificationService,
        waitlist_service: WaitlistService,
    ) -> None:
        self._session_factory = session_factory
        self._booking_service = booking_service
        self._course_service = course_service
        self._notification_service = notification_service
        self._waitlist_service = waitlist_service

    # ------------------------------------------------------------------
    # 创建与取消预约
    # ------------------------------------------------------------------

    def book(self, actor: Actor, data: BookingInput, request_id: str) -> BookingView:
        """提交一次预约；并发同编号时回放已提交的胜者结果。

        请求编号的格式校验在开启会话前完成。同一 request_id 的两个事务都查不到
        旧记录时，operation_records 的唯一约束是最终防线：后到者写操作记录时抛
        IntegrityError（MySQL 1062），本次事务整体回滚，由本入口换一个新事务重试
        一次回放胜者结果。插入预约行撞 bookings 的同会员同课次唯一约束也是 1062，
        回放重跑会在预约服务的重复检查抛 ConflictError，语义正确，不需要区分
        约束名。操作者或内容摘要不一致抛 ConflictError，重放仍冲突抛 StorageError。
        """
        canonical_request_id = normalize_request_id(request_id)
        try:
            return self._book_once(actor, data, canonical_request_id)
        except IntegrityError:
            try:
                return self._book_once(actor, data, canonical_request_id)
            except IntegrityError as exc:
                raise StorageError("同一请求编号并发提交，请按原编号核实结果") from exc

    def _book_once(self, actor: Actor, data: BookingInput, request_id: str) -> BookingView:
        """在一个新事务里尝试预约；1213 死锁在原请求编号上重试一次。

        撞期检查的扫描锁与候补互斥检查可能与其他预约事务形成等待环；死锁事务
        已被数据库回滚，重试不换编号才能命中幂等记录并重走全部校验与锁。
        1213 的 OperationalError 必须在 SQLAlchemyError 之前单独拦截：它是后者
        的子类，先落宽分支会被直接转成 StorageError。
        """
        result = None
        retry_deadlock = True
        while True:
            try:
                with self._session_factory() as session:
                    try:
                        with transaction(session, request_id=request_id):
                            result = self._booking_service.book(session, actor, data, request_id)
                    except OutcomeUnknownError as exc:
                        if result is not None:
                            exc.record_id = result.id
                        raise
            except IntegrityError as exc:
                # 同一 request_id 的唯一约束冲突交给外层换新事务回放；
                # 其他完整性错误和其他数据库错误一样转成 StorageError。
                if is_duplicate_key(exc):
                    raise
                raise StorageError("预约失败") from exc
            except OperationalError as exc:
                if not (retry_deadlock and exc.orig.args and exc.orig.args[0] == 1213):
                    raise StorageError("预约失败") from exc
                retry_deadlock = False
            except SQLAlchemyError as exc:
                raise StorageError("预约失败") from exc
            else:
                break
        _log_operation(Operation.BOOKING_CREATE, actor, result.id, request_id)
        return result

    def cancel(self, actor: Actor, booking_id: int, request_id: str) -> BookingView:
        """取消一次预约并释放课节占用；并发同编号时回放已提交的胜者结果。

        请求编号的格式校验在开启会话前完成；1062 回放与 1213 重试同 book。
        取消提交成功后，另开事务尝试把该课次的候补递补为正式预约；首次提交
        成功与回放两条路径都会触发。递补失败只记脱敏日志，不改变这里返回的
        取消结果，遗漏的递补由候补核对任务补做；提交结果未知时不递补。
        """
        canonical_request_id = normalize_request_id(request_id)
        try:
            result = self._cancel_once(actor, booking_id, canonical_request_id)
        except IntegrityError:
            try:
                result = self._cancel_once(actor, booking_id, canonical_request_id)
            except IntegrityError as exc:
                raise StorageError("同一请求编号并发提交，请按原编号核实结果") from exc
        self._try_promote_after_cancel(result.session.id)
        return result

    def _cancel_once(self, actor: Actor, booking_id: int, request_id: str) -> BookingView:
        """在一个新事务里尝试取消预约；1213 死锁在原请求编号上重试一次。"""
        result = None
        retry_deadlock = True
        while True:
            try:
                with self._session_factory() as session:
                    try:
                        with transaction(session, request_id=request_id):
                            result = self._booking_service.cancel(session, actor, booking_id, request_id)
                    except OutcomeUnknownError as exc:
                        if result is not None:
                            exc.record_id = result.id
                        raise
            except IntegrityError as exc:
                if is_duplicate_key(exc):
                    raise
                raise StorageError("取消预约失败") from exc
            except OperationalError as exc:
                if not (retry_deadlock and exc.orig.args and exc.orig.args[0] == 1213):
                    raise StorageError("取消预约失败") from exc
                retry_deadlock = False
            except SQLAlchemyError as exc:
                raise StorageError("取消预约失败") from exc
            else:
                break
        _log_operation(Operation.BOOKING_CANCEL, actor, result.id, request_id)
        return result

    # ------------------------------------------------------------------
    # 查询与核实
    # ------------------------------------------------------------------

    def get_booking(self, actor: Actor, booking_id: int) -> BookingView:
        """读取授权范围内的预约详情；只读短事务。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._booking_service.get_booking(session, actor, booking_id)
        except SQLAlchemyError as exc:
            raise StorageError("查询预约失败") from exc

    def get_booking_by_request(self, actor: Actor, request_id: str) -> BookingView:
        """按请求编号核实预约结果；只读短事务。请求编号在开启会话前校验格式。

        查不到不证明原提交失败；提交阶段抛 OutcomeUnknownError 时由 CLI 边界
        引导用户持编号到本入口核实。
        """
        canonical_request_id = normalize_request_id(request_id)
        try:
            with self._session_factory() as session, transaction(session):
                return self._booking_service.get_booking_by_request(session, actor, canonical_request_id)
        except SQLAlchemyError as exc:
            raise StorageError("核实预约结果失败") from exc

    def list_bookings(self, actor: Actor, query: BookingQuery) -> Page[BookingView]:
        """分页查询授权范围内的预约；只读短事务，总数与当前页同一快照。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._booking_service.list_bookings(session, actor, query)
        except SQLAlchemyError as exc:
            raise StorageError("查询预约列表失败") from exc

    # ------------------------------------------------------------------
    # 取消课次
    # ------------------------------------------------------------------

    def cancel_session(self, actor: Actor, session_id: int, request_id: str) -> SessionView:
        """取消课次并同事务取消其全部开放预约、释放课包占用、关闭候补并写关闭通知。

        请求编号的格式校验在开启会话前完成。编排：短只读事务核对请求记录并读
        候选快照，编号已有记录时按合同 12.7.2 核对操作名、操作者与内容摘要，
        一致直接回放当前课次结果，不一致抛 ConflictError、不读候选；写事务按
        锁序锁候选会员与课次后，用普通一致性读重取候选集合，与快照不一致说明
        等锁期间有预约或候补变化，整体回滚后从只读步骤重开，最多三次；集合
        稳定后依次锁课包、预约与候补记录，全部锁取得后生成同一当前时刻，复核
        开课边界，逐预约释放占用并关闭，逐条关闭仍为等待中的候补，再由课程
        服务写课次状态与操作记录，最后逐条写候补的关闭通知。并发同编号的胜者
        已提交时（1062）不盲跑，按同样三项核对胜者记录后回放。
        """
        canonical_request_id = normalize_request_id(request_id)
        require_positive_id(session_id, "课次编号")
        retry_deadlock = True
        reopens_left = 3
        while True:
            try:
                replay, booking_ids, member_ids, waitlist_ids = self._read_candidates(
                    actor, session_id, canonical_request_id,
                )
            except SQLAlchemyError as exc:
                raise StorageError("取消课次失败") from exc
            if replay:
                # 幂等重试：本请求已提交成功，直接回放当前课次结果。
                try:
                    result = self._get_session_by_request(actor, canonical_request_id)
                except SQLAlchemyError as exc:
                    raise StorageError("取消课次失败") from exc
                _log_operation(Operation.SESSION_CANCEL, actor, result.id, canonical_request_id)
                return result
            try:
                result = self._cancel_session_once(
                    actor, session_id, canonical_request_id,
                    booking_ids, member_ids, waitlist_ids,
                )
            except _CandidatesChanged:
                # 候选漂移：事务已整体回滚，从只读步骤重开；漂移重开不占死锁名额。
                if reopens_left == 0:
                    raise ConflictError("课次的预约或候补持续变化，请稍后重试") from None
                reopens_left -= 1
                continue
            except IntegrityError as exc:
                if not is_duplicate_key(exc):
                    raise StorageError("取消课次失败") from exc
                try:
                    result = self._replay_committed_cancel_session(
                        actor, session_id, canonical_request_id,
                    )
                except NotFoundError as exc:
                    # 胜者记录尚不可见或本身份不可见：按并发提交失败处理。
                    raise StorageError("同一请求编号并发提交，请按原编号核实结果") from exc
                except SQLAlchemyError as replay_error:
                    raise StorageError("取消课次失败") from replay_error
                _log_operation(Operation.SESSION_CANCEL, actor, result.id, canonical_request_id)
                return result
            except OperationalError as exc:
                # 身份锁在编排末尾才取得（课程服务的身份复核），可能与同账号其他
                # 写事务成死锁。1213 回滚后用独立开关重开一次，不占候选漂移的三次
                # 名额；第二次仍是 1213 转存储失败，用户用原编号重试会走回放。
                if not (retry_deadlock and exc.orig.args and exc.orig.args[0] == 1213):
                    raise StorageError("取消课次失败") from exc
                retry_deadlock = False
                continue
            except SQLAlchemyError as exc:
                raise StorageError("取消课次失败") from exc
            _log_operation(Operation.SESSION_CANCEL, actor, result.id, canonical_request_id)
            return result

    def _read_candidates(
        self, actor: Actor, session_id: int, request_id: str,
    ) -> tuple[bool, tuple[int, ...], tuple[int, ...], tuple[int, ...]]:
        """短只读事务核对请求记录并读候选快照；命中且就是本请求时返回重放信号。

        候选保存预约主键、候选会员与候补主键（合同 13.2.5 步骤 1）：写事务在
        重取集合（它的第一次普通一致性读）之前只能加锁读，候选会员的编号必须
        来自本快照。候选会员是预约会员与候补会员的并集，去重后按 member_id
        升序：关闭候补要写通知，通知内部在课次锁之后还会锁会员行，这些会员的
        行锁必须在课次锁之前取得，所以候补会员也在这里一并进入候选。预约按
        锁定次序、候补按队列次序保存主键元组，供写事务比对。请求编号已有
        记录时按合同 12.7.2 核对操作名、操作者与内容摘要：一致才重放，任一
        不同说明编号已被别的请求占用，抛 ConflictError 且不读候选。
        """
        with self._session_factory() as session:
            with transaction(session):
                record = OperationRepository(session).get_by_request(request_id)
                if record is not None:
                    if not _is_same_cancel_session_request(
                        record, actor.account_id, _cancel_session_payload_hash(session_id),
                    ):
                        raise ConflictError("该请求编号已用于其他内容，请使用新的请求编号")
                    return True, (), (), ()
                bookings = BookingRepository(session).list_open_for_session(session_id)
                waitlist = self._waitlist_service.list_waiting_for_session(session, session_id)
                return (
                    False,
                    tuple(booking.id for booking in bookings),
                    tuple(sorted(
                        {booking.member_id for booking in bookings}
                        | {item.member_id for item in waitlist}
                    )),
                    tuple(item.id for item in waitlist),
                )

    def _get_session_by_request(self, actor: Actor, request_id: str) -> SessionView:
        """新会话按请求编号回放课次结果；这里由课程服务复核身份、可见范围与操作类型。

        记录是否属于本请求（操作名、操作者与内容摘要）由调用方读记录时核对。
        """
        with self._session_factory() as session:
            with transaction(session):
                return self._course_service.get_session_by_request(session, actor, request_id)

    def _replay_committed_cancel_session(
        self, actor: Actor, session_id: int, request_id: str,
    ) -> SessionView:
        """并发同编号的胜者已提交时（1062），新会话核对胜者记录后回放课次结果。

        记录读不到抛 NotFoundError（合同 12.7.3 第 5 步，调用方转存储失败）；
        操作名、操作者与内容摘要任一不同抛 ConflictError。
        """
        with self._session_factory() as session:
            with transaction(session):
                record = OperationRepository(session).get_by_request(request_id)
                if record is None:
                    raise NotFoundError("该请求编号没有对应的课次结果")
                if not _is_same_cancel_session_request(
                    record, actor.account_id, _cancel_session_payload_hash(session_id),
                ):
                    raise ConflictError("该请求编号已用于其他内容，请使用新的请求编号")
                return self._course_service.get_session_by_request(session, actor, request_id)

    def _cancel_session_once(
        self, actor: Actor, session_id: int, request_id: str,
        booking_ids: tuple[int, ...], member_ids: tuple[int, ...], waitlist_ids: tuple[int, ...],
    ) -> SessionView:
        """在一个新事务里尝试取消课次；提交未知时附上课次编号供按编号核实。

        结果课次编号在取消成功前即知，直接传入事务供 OutcomeUnknownError 携带。
        数据库异常原样上抛，由 cancel_session 的循环统一映射与重开。
        """
        result = None
        with self._session_factory() as session:
            try:
                with transaction(session, request_id=request_id, record_id=session_id):
                    result = self._cancel_session_locked(
                        session, actor, session_id, request_id,
                        booking_ids, member_ids, waitlist_ids,
                    )
            except OutcomeUnknownError as exc:
                if result is not None:
                    exc.record_id = result.id
                raise
        return result

    def _cancel_session_locked(
        self, session: Session, actor: Actor, session_id: int, request_id: str,
        booking_ids: tuple[int, ...], member_ids: tuple[int, ...], waitlist_ids: tuple[int, ...],
    ) -> SessionView:
        """取消课次的写事务主体：锁候选、复核集合稳定、整体取消预约、关闭候补与课次。

        重取候选之前只能加锁读（FOR UPDATE）：写事务的第一次普通一致性读就是
        集合重取，提前的普通读会把快照停在取锁之前，漏掉等锁期间刚提交的预约
        或候补。集合稳定后依次锁课包、预约与候补记录；当前时刻在全部锁取得后
        只生成一次，预约关闭、候补关闭与关闭通知共用这一时刻。写入顺序是逐预约
        释放占用并关闭、逐条关闭候补、由课程服务写课次状态与操作记录，最后逐条
        写关闭通知；任何一步失败都随事务整体回滚。通知最后写入，且本事务已持有
        候补会员与课次的行锁，通知内部的加锁不会等待。
        """
        for member_id in member_ids:  # 快照内已去重并按 member_id 升序
            if MemberRepository(session).lock(member_id) is None:
                raise NotFoundError("课次的预约或候补会员不存在")
        course_session = SessionRepository(session).lock(session_id)
        if course_session is None:
            raise NotFoundError("课次不存在")
        current_bookings = BookingRepository(session).list_open_for_session(session_id)
        current_waitlist = self._waitlist_service.list_waiting_for_session(session, session_id)
        if (tuple(booking.id for booking in current_bookings) != booking_ids
                or tuple(item.id for item in current_waitlist) != waitlist_ids):
            raise _CandidatesChanged()
        packages = LessonPackageRepository(session)
        for package_id in sorted({booking.lesson_package_id for booking in current_bookings}):
            if packages.lock(package_id) is None:
                raise InvalidState("预约关联的课包不存在，无法取消")
        ordered = sorted(current_bookings, key=lambda booking: booking.id)
        for booking in ordered:  # 按 booking_id 升序
            if BookingRepository(session).lock(booking.id) is None:
                raise NotFoundError("预约不存在")
        ordered_waitlist = sorted(current_waitlist, key=lambda item: item.id)
        for item in ordered_waitlist:  # 候补记录锁排在预约行锁之后，按候补编号升序
            self._waitlist_service.lock_waitlist_entry(session, item.id)
        now = datetime.now(timezone.utc)
        if now >= course_session.starts_at:
            raise InvalidState("已到开课时间，不能取消课次")
        for booking in ordered:
            self._booking_service.cancel_for_session(session, booking.id, closed_at=now)
        for item in ordered_waitlist:
            self._waitlist_service.close_waitlist(session, item.id, closed_at=now)
        result = self._course_service.cancel_session(session, actor, session_id, request_id)
        for item in ordered_waitlist:
            self._notification_service.create_waitlist_notification(
                session, item.member_id, item.session_id, "waitlist_closed", created_at=now,
            )
        return result

    # ------------------------------------------------------------------
    # 候补：加入与退出
    # ------------------------------------------------------------------

    def join_waitlist(self, actor: Actor, data: WaitlistInput, request_id: str) -> WaitlistView:
        """提交一次加入候补；并发同编号时回放已提交的胜者结果。

        请求编号的格式校验在开启会话前完成。候补表没有业务唯一约束，入队也不写
        预约编号，所以唯一可能的 1062 来自操作记录的请求编号唯一约束：后到者写
        操作记录时抛 IntegrityError，本次事务整体回滚，由本入口换一个新事务重试
        一次回放胜者结果；重放仍冲突抛 StorageError。提交结果未知时
        OutcomeUnknownError 带候补记录编号，可持编号到 get_waitlist_by_request 核实。
        """
        canonical_request_id = normalize_request_id(request_id)
        try:
            return self._join_waitlist_once(actor, data, canonical_request_id)
        except IntegrityError:
            try:
                return self._join_waitlist_once(actor, data, canonical_request_id)
            except IntegrityError as exc:
                raise StorageError("同一请求编号并发提交，请按原编号核实候补结果") from exc

    def _join_waitlist_once(
        self, actor: Actor, data: WaitlistInput, request_id: str,
    ) -> WaitlistView:
        """在一个新事务里尝试加入候补；1213 死锁在原请求编号上重试一次。"""
        result = None
        retry_deadlock = True
        while True:
            try:
                with self._session_factory() as session:
                    try:
                        with transaction(session, request_id=request_id):
                            result = self._waitlist_service.join_waitlist(
                                session, actor, data, request_id,
                            )
                    except OutcomeUnknownError as exc:
                        if result is not None:
                            exc.record_id = result.id
                        raise
            except IntegrityError as exc:
                # 请求编号的唯一约束冲突交给外层换新事务回放；其他完整性错误和
                # 其他数据库错误一样转成 StorageError。
                if is_duplicate_key(exc):
                    raise
                raise StorageError("加入候补失败") from exc
            except OperationalError as exc:
                if not (retry_deadlock and exc.orig.args and exc.orig.args[0] == 1213):
                    raise StorageError("加入候补失败") from exc
                retry_deadlock = False
            except SQLAlchemyError as exc:
                raise StorageError("加入候补失败") from exc
            else:
                break
        _log_operation(Operation.WAITLIST_JOIN, actor, result.id, request_id)
        return result

    def leave_waitlist(self, actor: Actor, waitlist_id: int) -> WaitlistView:
        """退出候补并提交，返回退出后的候补；重复退出返回当前结果。

        没有请求编号，不写操作记录，也就没有同编号回放。退出要锁会员、课次、
        课包与候补记录，可能与其他写事务成死锁，所以 1213 死锁换一个新事务重试
        一次。提交结果未知时 OutcomeUnknownError 带候补记录编号。
        """
        result = None
        retry_deadlock = True
        while True:
            try:
                with self._session_factory() as session:
                    try:
                        with transaction(session):
                            result = self._waitlist_service.leave_waitlist(
                                session, actor, waitlist_id,
                            )
                    except OutcomeUnknownError as exc:
                        if result is not None:
                            exc.record_id = result.id
                        raise
            except OperationalError as exc:
                if not (retry_deadlock and exc.orig.args and exc.orig.args[0] == 1213):
                    raise StorageError("退出候补失败") from exc
                retry_deadlock = False
            except SQLAlchemyError as exc:
                raise StorageError("退出候补失败") from exc
            else:
                break
        _log_operation(Operation.WAITLIST_LEAVE, actor, result.id)
        return result

    # ------------------------------------------------------------------
    # 候补：查询入口（只读短事务，成功不记日志）
    # ------------------------------------------------------------------

    def get_waitlist(self, actor: Actor, waitlist_id: int) -> WaitlistView:
        """读取授权范围内的候补详情；只读短事务。候补编号在开启会话前校验格式。"""
        require_positive_id(waitlist_id, "候补编号")
        try:
            with self._session_factory() as session, transaction(session):
                return self._waitlist_service.get_waitlist(session, actor, waitlist_id)
        except SQLAlchemyError as exc:
            raise StorageError("查询候补失败") from exc

    def get_waitlist_by_request(self, actor: Actor, request_id: str) -> WaitlistView:
        """按请求编号核实候补结果；只读短事务。请求编号在开启会话前校验格式。

        查不到不证明原提交失败；提交阶段抛 OutcomeUnknownError 时由命令行边界
        引导用户持编号到本入口核实。
        """
        canonical_request_id = normalize_request_id(request_id)
        try:
            with self._session_factory() as session, transaction(session):
                return self._waitlist_service.get_waitlist_by_request(
                    session, actor, canonical_request_id,
                )
        except SQLAlchemyError as exc:
            raise StorageError("核实候补结果失败") from exc

    def list_waitlist(self, actor: Actor, query: WaitlistQuery) -> Page[WaitlistView]:
        """分页查询授权范围内的候补；只读短事务，总数与当前页同一快照。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._waitlist_service.list_waitlist(session, actor, query)
        except SQLAlchemyError as exc:
            raise StorageError("查询候补列表失败") from exc

    def get_waitlist_summary(self, actor: Actor, session_id: int) -> WaitlistSummaryView:
        """读取课次的候补人数；只读短事务。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._waitlist_service.get_waitlist_summary(session, actor, session_id)
        except SQLAlchemyError as exc:
            raise StorageError("查询候补人数失败") from exc

    # ------------------------------------------------------------------
    # 候补：递补与关闭（没有操作者；取消触发与核对任务共用）
    # ------------------------------------------------------------------

    def _try_promote_after_cancel(self, session_id: int) -> None:
        """取消提交后尝试递补该课次的候补；任何异常只记脱敏日志，不影响取消结果。"""
        try:
            self._promote_session(session_id)
        except Exception as exc:
            log_failure(Operation.WAITLIST_SYSTEM_PROMOTE.value, exc)

    def reconcile_waitlists(self) -> None:
        """候补核对任务：补做遗漏的递补，关闭已开课或不再开放的课次上残留的候补。

        系统入口，没有操作者。先用只读短事务按一个固定时刻读出全部候选课次：
        有空位且仍有等待中候补的未开课课次，以及已开课或已不在可预约状态却
        仍有等待中候补的课次。这一步读失败抛 StorageError，由后台任务的异常隔离
        负责记录。随后按编号升序逐课次递补，单个课次失败只记脱敏日志并继续
        下一个；没有候选时不写任何日志。
        一轮有课次数与用时两个上限，开始每个课次之前检查，达到任一上限就不再
        开始新的课次，余下的留给下一轮。用时按本轮开始以来的时间计，预算不打断
        正在处理的课次。用时预算取 5 秒，因为命令行退出时要先等周期任务结束，
        这段时间是用户能感知的等待。已知局限：需要处理的课次持续超过课次数
        上限时，编号靠后的课次会推迟到后面的轮次。
        """
        started = monotonic()
        as_of = datetime.now(timezone.utc)
        try:
            with self._session_factory() as session, transaction(session):
                session_ids = self._waitlist_service.list_reconciliation_session_ids(
                    session, as_of,
                )
        except SQLAlchemyError as exc:
            raise StorageError("核对候补失败") from exc
        for started_count, session_id in enumerate(session_ids):
            # started_count 是已经开始的课次数，不含当前这一个。
            if (started_count >= RECONCILE_MAX_SESSIONS
                    or monotonic() - started >= RECONCILE_TIME_BUDGET_SECONDS):
                break
            try:
                self._promote_session(session_id)
            except Exception as exc:
                log_failure(Operation.WAITLIST_RECONCILE.value, exc)

    def _promote_session(self, session_id: int) -> bool:
        """尝试为课次递补一位候补，返回是否有人转为正式预约。

        先用只读短事务定位：按加入先后读出等待中的候补，为空返回 False；课次
        已不存在、不在可预约状态或已到开课时间，关闭该课次的候补后返回 False。
        定位事务里不做任何写入，数据库错误原样上抛。然后按定位顺序逐个尝试，
        每位候补一个独立写事务：课次已没有空位时直接返回 False，不做任何写入；
        写事务内发现课次不再可预约时关闭该课次的候补后返回 False；这位候补已
        不符合预约条件时关闭这一条，再尝试下一位；递补成功返回 True；列表耗尽
        返回 False。
        定位与写入之间队列的变化由写事务内的锁定读复核吸收，不单独复核仍是
        队首：新入队记录的加入时刻取自入队事务取得全部业务锁之后，必然晚于
        已在队记录，队首只可能前移，按定位顺序逐个尝试等价于始终从当前队首
        开始。这一点依赖各进程的时钟一致。
        """
        with self._session_factory() as session, transaction(session):
            waitlist = self._waitlist_service.list_waiting_for_session(session, session_id)
            course_session = SessionRepository(session).get(session_id)
        if not waitlist:
            return False
        if (course_session is None or course_session.status != "scheduled"
                or datetime.now(timezone.utc) >= course_session.starts_at):
            self._close_session_waitlists(session_id)
            return False
        for head in waitlist:
            try:
                self._promote_one(head)
            except _NoVacancy:
                return False
            except _SessionNotBookable:
                self._close_session_waitlists(session_id)
                return False
            except _HeadIneligible:
                self._close_one(head)
            else:
                return True
        return False

    def _promote_one(self, head: WaitlistView) -> None:
        """在一个新事务里把一位等待中的候补递补为正式预约。

        按会员、课次、课包、预约、候补记录的全局顺序加锁，判断全部取锁定读。
        会员或课次不存在抛 NotFoundError，按失败上抛；课包不存在说明这位候补
        已不符合预约条件。三把锁取得后生成一次当前时刻，课次不在可预约状态或
        已到开课时间说明课次不再可预约。会员、课包、容量、同课次已有预约与
        撞期的判断只在预约服务的递补入口里做，这里按异常类型归类：容量已满
        说明没有空位，其余预约领域的业务异常说明这位候补不符合预约条件。锁到
        候补记录时发现它已不是等待中，说明另一个事务已经处理过，同样按不符合
        条件处理，本事务刚写入的预约随之回滚。写入顺序是创建预约并占用课节、
        候补转为正式、写转正通知，三者同一事务提交或回滚；成功不写操作记录。
        """
        def work(session: Session) -> None:
            if MemberRepository(session).lock(head.member_id) is None:
                raise NotFoundError("会员档案不存在")
            course_session = SessionRepository(session).lock(head.session_id)
            if course_session is None:
                raise NotFoundError("课次不存在")
            if LessonPackageRepository(session).lock(head.lesson_package_id) is None:
                raise _HeadIneligible
            now = datetime.now(timezone.utc)
            if course_session.status != "scheduled" or now >= course_session.starts_at:
                raise _SessionNotBookable
            data = BookingInput(
                member_id=head.member_id, session_id=head.session_id,
                lesson_package_id=head.lesson_package_id,
            )
            try:
                booking = self._booking_service.reserve_for_waitlist(session, data, now)
            except CapacityExceeded as exc:
                raise _NoVacancy from exc
            except (NotFoundError, InvalidState, LessonPackageNotEligible,
                    InsufficientLessonCredits, ConflictError, ScheduleConflict) as exc:
                raise _HeadIneligible from exc
            if self._waitlist_service.lock_waitlist_entry(session, head.id).status != "waiting":
                raise _HeadIneligible
            self._waitlist_service.promote_waitlist(
                session, head.id, booking_id=booking.id, closed_at=now,
            )
            self._notification_service.create_waitlist_notification(
                session, head.member_id, head.session_id, "waitlist_promoted", created_at=now,
            )

        self._run_system_write(work, failure_message="候补递补失败")

    def _close_one(self, head: WaitlistView) -> None:
        """在一个新事务里关闭一位等待中的候补并写关闭通知。

        关闭通知内部会先锁会员行再锁课次行，所以本事务先按会员、课次、候补
        记录的顺序加锁；关闭只改候补行，不判断课包。锁到候补记录时它已不是
        等待中，说明另一个事务已经处理，本事务不写入直接结束。会员或课次不
        存在抛 NotFoundError，按失败上抛。
        """
        def work(session: Session) -> None:
            if MemberRepository(session).lock(head.member_id) is None:
                raise NotFoundError("会员档案不存在")
            if SessionRepository(session).lock(head.session_id) is None:
                raise NotFoundError("课次不存在")
            if self._waitlist_service.lock_waitlist_entry(session, head.id).status != "waiting":
                return
            now = datetime.now(timezone.utc)
            self._waitlist_service.close_waitlist(session, head.id, closed_at=now)
            self._notification_service.create_waitlist_notification(
                session, head.member_id, head.session_id, "waitlist_closed", created_at=now,
            )

        self._run_system_write(work, failure_message="关闭候补失败")

    def _close_session_waitlists(self, session_id: int) -> None:
        """关闭课次上全部等待中的候补并逐条写关闭通知。

        先用只读短事务保存候选会员编号（去重、升序）与候补编号两个快照，快照
        为空直接返回。随后开写事务；写事务发现等锁期间队列有变化时整体回滚，
        这里从只读步骤重开，最多三次，仍变化抛 ConflictError，写法与取消课次
        的重开循环相同。
        """
        reopens_left = 3
        while True:
            with self._session_factory() as session, transaction(session):
                snapshot = self._waitlist_service.list_waiting_for_session(session, session_id)
            if not snapshot:
                return
            try:
                self._close_session_waitlists_once(
                    session_id,
                    tuple(sorted({entry.member_id for entry in snapshot})),
                    tuple(entry.id for entry in snapshot),
                )
            except _CandidatesChanged:
                # 候选漂移：事务已整体回滚，从只读步骤重开。
                if reopens_left == 0:
                    raise ConflictError("课次的候补持续变化，请稍后重试") from None
                reopens_left -= 1
                continue
            return

    def _close_session_waitlists_once(
        self, session_id: int, member_ids: tuple[int, ...], waitlist_ids: tuple[int, ...],
    ) -> None:
        """关闭课次候补的写事务主体：锁候选、复核集合稳定、逐条关闭并写通知。

        先按会员编号升序锁全部候选会员，再锁课次：关闭通知会再锁会员行，会员
        必须排在课次之前。锁课次之后才做本事务的第一次普通读重取候选；重取之前
        只能有锁定读，否则读快照会停在取锁之前，漏掉等锁期间刚入队的候补。重取
        的候补编号与快照不一致时抛 _CandidatesChanged，由调用方重开。集合稳定后
        按候补编号升序锁定候补记录，只关闭仍为等待中的记录，全部关闭与通知共用
        一次生成的当前时刻。候选会员或课次不存在抛 NotFoundError，按失败上抛。
        """
        def work(session: Session) -> None:
            for member_id in member_ids:
                if MemberRepository(session).lock(member_id) is None:
                    raise NotFoundError("课次的候补会员不存在")
            if SessionRepository(session).lock(session_id) is None:
                raise NotFoundError("课次不存在")
            current = self._waitlist_service.list_waiting_for_session(session, session_id)
            if tuple(entry.id for entry in current) != waitlist_ids:
                raise _CandidatesChanged
            still_waiting = []
            for entry in sorted(current, key=lambda entry: entry.id):
                locked = self._waitlist_service.lock_waitlist_entry(session, entry.id)
                if locked.status == "waiting":
                    still_waiting.append(entry)
            now = datetime.now(timezone.utc)
            for entry in still_waiting:
                self._waitlist_service.close_waitlist(session, entry.id, closed_at=now)
            for entry in still_waiting:
                self._notification_service.create_waitlist_notification(
                    session, entry.member_id, entry.session_id, "waitlist_closed", created_at=now,
                )

        self._run_system_write(work, failure_message="关闭课次候补失败")

    def _run_system_write(
        self, work: Callable[[Session], None], *, failure_message: str,
    ) -> None:
        """在新会话与新事务里执行一次没有操作者的写入，提交成功后返回。

        系统入口没有请求编号，不做同编号回放。1213 死锁已被数据库回滚，换一个
        新事务重试一次；其他数据库错误（含 IntegrityError）转成带固定消息的
        StorageError。业务异常与递补结局的内部信号原样穿出，由调用方归类或记
        日志。提交结果未知时同样原样上抛：结果未知的事务不能换一个事务重跑。
        """
        retry_deadlock = True
        while True:
            try:
                with self._session_factory() as session:
                    with transaction(session):
                        work(session)
            except OperationalError as exc:
                if not (retry_deadlock and exc.orig.args and exc.orig.args[0] == 1213):
                    raise StorageError(failure_message) from exc
                retry_deadlock = False
            except SQLAlchemyError as exc:
                raise StorageError(failure_message) from exc
            else:
                return


def _log_operation(
    operation: Operation, actor: Actor, result_id: int, request_id: str | None = None
) -> None:
    """提交成功后写操作日志，带上请求编号供按编号核实。

    合同 11.1：日志失败不回滚已提交的业务。log_event 运行期失败会自行向标准
    错误输出固定提示；这里只兜住占位期抛出的异常并走同一提示。
    """
    try:
        log_event(
            logging.INFO,
            operation=operation.value,
            outcome=Outcome.SUCCESS.value,
            actor_id=actor.account_id,
            request_id=request_id,
            result_id=result_id,
        )
    except Exception as exc:
        report_log_failure(operation.value, exc)
