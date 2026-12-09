"""预约用例入口：创建预约、取消预约、预约查询核实与取消课次的整体编排。

Logic 负责创建与关闭 Session、决定事务边界，并在提交成功后写操作日志。
权限与业务规则在服务内校验；取消课次要按候选快照整体取消或整体回滚，
由本层读候选快照、按锁序取得候选集合的锁并复核集合稳定，其余数据访问
仍在各领域服务内。预约与候补的互斥复核由预约服务调用候补服务完成。
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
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
    ConflictError,
    InvalidState,
    NotFoundError,
    OutcomeUnknownError,
    StorageError,
)
from src.logging import Operation, Outcome, log_event
from src.logging.events import report_log_failure
from src.services.course_service import (
    _cancel_session_payload_hash, _is_same_cancel_session_request,
)
from src.services.member_service import normalize_request_id
from src.services.validation import require_positive_id

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from src.models.contracts import (
        Actor,
        BookingInput,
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


class _CandidatesChanged(Exception):
    """取消课次写事务内候选集合与只读快照不一致的内部信号，由重开循环处理。

    只在本模块内使用，不进入公共异常体系；对应的服务业务异常原样穿透给调用方。
    """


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
        提交成功后直接返回，取消后的候补递补由候补单元在提交后开独立事务执行。
        """
        canonical_request_id = normalize_request_id(request_id)
        try:
            return self._cancel_once(actor, booking_id, canonical_request_id)
        except IntegrityError:
            try:
                return self._cancel_once(actor, booking_id, canonical_request_id)
            except IntegrityError as exc:
                raise StorageError("同一请求编号并发提交，请按原编号核实结果") from exc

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
        """取消课次并同事务取消其全部开放预约、按量释放课包占用。

        请求编号的格式校验在开启会话前完成。编排：短只读事务核对请求记录并读
        候选快照，编号已有记录时按合同 12.7.2 核对操作名、操作者与内容摘要，
        一致直接回放当前课次结果，不一致抛 ConflictError、不读候选；写事务按
        锁序锁候选会员与课次后，用普通一致性读重取候选集合，与快照不一致说明
        等锁期间有预约或候补变化，整体回滚后从只读步骤重开，最多三次；集合
        稳定后锁课包与预约，生成同一当前时刻，复核开课边界与候补边界，逐预约
        释放占用并关闭，最后由课程服务写课次状态与操作记录。并发同编号的胜者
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
        来自本快照。预约按锁定次序、候补按队列次序保存主键元组，供写事务比对。
        请求编号已有记录时按合同 12.7.2 核对操作名、操作者与内容摘要：一致才
        重放，任一不同说明编号已被别的请求占用，抛 ConflictError 且不读候选。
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
                    tuple(sorted({booking.member_id for booking in bookings})),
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
        """取消课次的写事务主体：锁候选、复核集合稳定、整体取消预约与课次。

        重取候选之前只能加锁读（FOR UPDATE）：写事务的第一次普通一致性读就是
        集合重取，提前的普通读会把快照停在取锁之前，漏掉等锁期间刚提交的预约。
        """
        for member_id in member_ids:  # 快照内已去重并按 member_id 升序
            if MemberRepository(session).lock(member_id) is None:
                raise NotFoundError("课次的预约会员不存在")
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
        now = datetime.now(timezone.utc)
        if now >= course_session.starts_at:
            raise InvalidState("已到开课时间，不能取消课次")
        if current_waitlist:
            # 候补关闭与 waitlist_closed 通知的接入点在候补单元；读到 waiting 即拒绝。
            raise InvalidState("该课次仍有候补记录，暂不能取消课次")
        for booking in ordered:
            self._booking_service.cancel_for_session(session, booking.id, closed_at=now)
        return self._course_service.cancel_session(session, actor, session_id, request_id)

    # ------------------------------------------------------------------
    # 候补（占位，候补单元实现）
    # ------------------------------------------------------------------

    def join_waitlist(self, actor: Actor, data: WaitlistInput, request_id: str) -> WaitlistView:
        raise NotImplementedError

    def leave_waitlist(self, actor: Actor, waitlist_id: int) -> WaitlistView:
        raise NotImplementedError

    def get_waitlist(self, actor: Actor, waitlist_id: int) -> WaitlistView:
        raise NotImplementedError

    def get_waitlist_by_request(self, actor: Actor, request_id: str) -> WaitlistView:
        raise NotImplementedError

    def list_waitlist(self, actor: Actor, query: WaitlistQuery) -> Page[WaitlistView]:
        raise NotImplementedError

    def get_waitlist_summary(self, actor: Actor, session_id: int) -> WaitlistSummaryView:
        raise NotImplementedError

    def reconcile_waitlists(self) -> None:
        raise NotImplementedError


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
