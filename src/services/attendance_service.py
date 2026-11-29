"""签到、到场更正与课后结算的业务规则。"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from src.db.attendance_repo import ConsumptionRepository
from src.db.booking_repo import BookingRepository
from src.db.course_repo import SessionRepository
from src.db.lesson_package_repo import LessonPackageRepository
from src.db.member_repo import MemberRepository
from src.errors import InvalidInputError, InvalidState, NotFoundError, PermissionDenied, StorageError
from src.models.contracts import Actor, AttendanceChange, BookingView, ConsumptionView
from src.services.auth_service import AuthService

if TYPE_CHECKING:
    from sqlalchemy.orm import Session
    from src.models.booking import Booking
    from src.models.course import CourseSession
    from src.models.lesson_package import LessonPackage


ATTENDANCE_CHANGE_KEY = "attendance.correct.change"
ATTENDANCE_SETTLEMENT_KEY = "attendance.settled"


class AttendanceService:
    """签到与消课服务。

    actor 来自可信登录会话，方法仍须检查权限与数据归属。
    Logic 持有事务，服务复核当前身份、课次、课包与预约。
    """

    def __init__(self, auth: AuthService) -> None:
        """接收共用身份校验服务。"""
        self._auth = auth

    def check_in(self, session: Session, actor: Actor, booking_id: int) -> BookingView:
        """确认预约会员到场。

        锁定预约后生成当前时刻；会员可从课次开始时刻起自行签到，本课教练、前台或管理员可代为签到。
        首次签到时间为 starts_at <= now < ends_at；尚未关闭的已签到预约重试时返回当前记录。
        按当前状态设计，取消、完成或缺席后不能签到；越过状态边界抛 InvalidState。

        返回：BookingView。数据变更由调用方 Logic 在本次事务中提交；失败时由 Logic 回滚并传播异常。
        异常：无权查看的预约抛 NotFoundError，超出时间或状态边界抛 InvalidState。
        """
        actor = self._auth.verify_actor(session, actor)
        repository = BookingRepository(session)
        booking, course_session = self._lock_booking(session, repository, actor, booking_id)
        self._require_open(booking, course_session)
        if booking.status == "checked_in":
            return self._current_view(repository, booking, course_session)
        now = datetime.now(timezone.utc)
        if not course_session.starts_at <= now < course_session.ends_at:
            raise InvalidState("普通签到仅在开课后、下课前办理")
        result = repository.set_state(
            booking_id, status="checked_in", checked_in_at=now, closed_at=None,
        )
        return self._with_current_seats(repository, result, course_session)

    def correct_attendance(
        self, session: Session, actor: Actor, booking_id: int, present: bool,
    ) -> BookingView:
        """由本课教练或管理员更正会员的到场选择。

        present=True 为未结算预约补签，时间记录实际操作时刻；允许下课后办理。
        present=False 将已签到记录改回 reserved，并清空签到时间；相同选择返回当前记录。
        到场更正保持课包余额，合法原预约按其上课日期资格处理。
        取消、完成或缺席状态拒绝更正，抛 InvalidState；结算后不可冲正。
        角色无更正权限抛 PermissionDenied；预约不存在或超出教练范围抛 NotFoundError。
        目标不是布尔值时抛 InvalidInputError。
        返回 BookingView，将实际变更交给 Logic 在提交后记录。
        """
        actor = self._auth.verify_actor(session, actor)
        if actor.role not in {"coach", "admin"}:
            raise PermissionDenied("仅本课教练或管理员可以更正到场状态")
        if type(present) is not bool:
            raise InvalidInputError("到场状态必须是布尔值")
        repository = BookingRepository(session)
        booking, course_session = self._lock_booking(session, repository, actor, booking_id)
        now = datetime.now(timezone.utc)
        if now < course_session.starts_at:
            raise InvalidState("开课前不能更正到场状态")
        self._require_open(booking, course_session)
        target = "checked_in" if present else "reserved"
        if booking.status == target:
            return self._current_view(repository, booking, course_session)
        result = repository.set_state(
            booking_id, status=target, checked_in_at=now if present else None, closed_at=None,
        )
        session.info[ATTENDANCE_CHANGE_KEY] = AttendanceChange(
            before="reserved" if present else "checked_in",
            after=target,
            before_checked_in_at=booking.checked_in_at,
            after_checked_in_at=result.checked_in_at,
            corrected_at=now,
        )
        return self._with_current_seats(repository, result, course_session)

    @staticmethod
    def _lock_booking(
        session: Session, repository: BookingRepository, actor: Actor, booking_id: int,
    ) -> tuple[Booking, CourseSession]:
        targets, course_session = AttendanceService._lock_scope(session, repository, actor, booking_id)
        booking = AttendanceService._lock_booking_row(repository, booking_id, targets)
        return booking, course_session

    @staticmethod
    def _lock_scope(
        session: Session, repository: BookingRepository, actor: Actor, booking_id: int,
    ) -> tuple[tuple[int, int], CourseSession]:
        """校验编号并按会员、课次顺序加锁，返回普通读取的归属目标和锁定的课次。"""
        if type(booking_id) is not int or not 1 <= booking_id <= 2**63 - 1:
            raise InvalidInputError("预约编号必须是有效的正整数")
        targets = repository.find_lock_targets(booking_id)
        if targets is None:
            raise NotFoundError("预约不存在")
        member_id, session_id = targets
        if actor.role == "member" and actor.member_id != member_id:
            raise NotFoundError("预约不存在")
        member = MemberRepository(session).lock(member_id)
        course_session = SessionRepository(session).lock(session_id)
        if member is None or course_session is None:
            raise NotFoundError("预约不存在")
        if actor.role == "coach" and actor.coach_id != course_session.coach_id:
            raise NotFoundError("预约不存在")
        return targets, course_session

    @staticmethod
    def _lock_booking_row(
        repository: BookingRepository, booking_id: int, targets: tuple[int, int],
    ) -> Booking:
        """锁定预约行，并复核归属仍与普通读取的结果一致。"""
        booking = repository.lock(booking_id)
        if booking is None:
            raise NotFoundError("预约不存在")
        if (booking.member_id, booking.session_id) != targets:
            raise InvalidState("预约归属已变化，请重新查询")
        return booking

    def _lock_settlement(
        self, session: Session, repository: BookingRepository, actor: Actor, booking_id: int,
    ) -> tuple[LessonPackage, Booking, CourseSession]:
        """按会员、课次、课包、预约顺序加锁，返回课包、预约和课次的锁定记录。"""
        targets, course_session = self._lock_scope(session, repository, actor, booking_id)
        package = self._lock_package(session, repository, booking_id)
        booking = self._lock_booking_row(repository, booking_id, targets)
        if booking.lesson_package_id != package.id:
            raise InvalidState("预约归属已变化，请重新查询")
        return package, booking, course_session

    @staticmethod
    def _lock_package(session: Session, repository: BookingRepository, booking_id: int) -> LessonPackage:
        """普通读取预约使用的课包编号，再锁定该课包。

        课包编号来自未加锁的读取，只用于定位；锁定预约后由调用方复核关联未变。"""
        view = repository.get(booking_id)
        if view is None:
            raise NotFoundError("预约不存在")
        package = LessonPackageRepository(session).lock(view.lesson_package_id)
        if package is None:
            raise InvalidState("预约关联的课包不存在，无法结算")
        return package

    @staticmethod
    def _require_settle_package(package: LessonPackage, booking: Booking, *, consume: bool) -> None:
        """结算前复核课包归属、占用与余额：开放预约对应 1 节占用，消课还须有 1 节可扣。"""
        if package.member_id != booking.member_id:
            raise InvalidState("预约关联的课包不属于该会员，无法结算")
        if package.reserved_lessons < 1 or (consume and package.remaining_lessons < 1):
            raise InvalidState("课包余额或占用与预约不一致，无法结算")

    @staticmethod
    def _require_settled(updated: LessonPackage, locked: LessonPackage, *, consume: bool) -> None:
        """复核课包仓储的条件更新确实只改变了预期的一节：扣减后剩余与占用各少 1，释放后只有占用少 1。

        条件不满足时仓储不改动任何行并返回原值，这里把它映射为合同规定的 InvalidState。"""
        expected = (
            (locked.remaining_lessons - 1, locked.reserved_lessons - 1) if consume
            else (locked.remaining_lessons, locked.reserved_lessons - 1)
        )
        if (updated.remaining_lessons, updated.reserved_lessons) != expected:
            raise InvalidState("课包余额或占用与预约不一致，无法结算")

    @staticmethod
    def _require_open(booking: Booking, course_session: CourseSession) -> None:
        if course_session.status != "scheduled" or booking.status not in {"reserved", "checked_in"}:
            raise InvalidState("课次或预约已经关闭")

    def _current_view(
        self, repository: BookingRepository, booking: Booking, course_session: CourseSession,
    ) -> BookingView:
        view = repository.get(booking.id)
        if view is None:
            raise StorageError("预约记录不存在")
        # 普通查询可能仍使用等待锁前的快照，预约状态和时间以锁定读为准。
        current = replace(
            view, status=booking.status, booked_at=booking.booked_at,
            lesson_package_id=booking.lesson_package_id, checked_in_at=booking.checked_in_at,
            closed_at=booking.closed_at,
        )
        return self._with_current_seats(repository, current, course_session)

    @staticmethod
    def _with_current_seats(
        repository: BookingRepository, view: BookingView, course_session: CourseSession,
    ) -> BookingView:
        """用锁定的课次和当前占用重算余量，口径与 SessionRepository.get 一致：非 scheduled 课次余量为 0。

        影响预约已结算、课次随后被关闭时的重复请求：返回的 View 余量为 0，而不是按容量减占用算出的数。"""
        occupied = repository.count_open_for_session(course_session.id)
        available = max(0, course_session.capacity - occupied) if course_session.status == "scheduled" else 0
        return replace(view, session=replace(
            view.session, status=course_session.status, updated_at=course_session.updated_at,
            capacity=course_session.capacity, occupied_count=occupied, available_count=available,
        ))

    def complete(self, session: Session, actor: Actor, booking_id: int) -> ConsumptionView:
        """本课教练或管理员在下课后登记消课，扣除 1 节私教并释放 1 节占用。

        按会员、课次、课包、预约顺序取得锁后生成当前时刻，须大于或等于 ends_at；否则抛 InvalidState。
        预约须处于 checked_in 且课次仍为 scheduled；已完成预约通过锁定当前读返回原消课记录，不再次扣减。
        原预约的课包日期资格按上课日期确定，结算时不要求课包仍在有效期或 active，但复核归属、余额与占用。
        课包由 LessonPackageRepository.lock 锁定，扣减经 consume_reserved_one 的条件更新完成，并对照返回余额复核。
        不修改健身房卡、门禁记录或签到时刻；完成后不退还课节，也不能再更正到场状态。

        返回：ConsumptionView。数据变更由调用方 Logic 在本次事务中提交；失败时由 Logic 回滚并传播异常。
        异常：InvalidInputError、PermissionDenied、NotFoundError、InvalidState；底层唯一约束异常交由 Logic 核实。
        数据变更：课包 remaining_lessons 与 reserved_lessons 各减 1，新建 lessons_used=1 的消课记录，
        预约改为 completed 并设置 closed_at=now；实际结算时在 session.info 标记 ATTENDANCE_SETTLEMENT_KEY。"""
        actor = self._auth.verify_actor(session, actor)
        if actor.role not in {"coach", "admin"}:
            raise PermissionDenied("仅本课教练或管理员可以消课")
        repository = BookingRepository(session)
        consumptions = ConsumptionRepository(session)
        package, booking, course_session = self._lock_settlement(session, repository, actor, booking_id)
        now = datetime.now(timezone.utc)
        if booking.status == "completed":
            existing = consumptions.get_by_booking(booking_id)
            if existing is None:
                raise StorageError("消课记录不存在")
            return existing
        self._require_open(booking, course_session)
        if booking.status != "checked_in":
            raise InvalidState("只有已签到的预约可以消课")
        if now < course_session.ends_at:
            raise InvalidState("课次尚未结束，不能消课")
        self._require_settle_package(package, booking, consume=True)
        updated = LessonPackageRepository(session).consume_reserved_one(package.id)
        self._require_settled(updated, package, consume=True)
        consumption = consumptions.create(
            booking_id=booking_id, lesson_package_id=package.id, lessons_used=1,
            completed_at=now, operator_id=actor.account_id,
        )
        repository.set_state(
            booking_id, status="completed", checked_in_at=booking.checked_in_at, closed_at=now,
        )
        session.info[ATTENDANCE_SETTLEMENT_KEY] = True
        return consumption

    def mark_no_show(self, session: Session, actor: Actor, booking_id: int) -> BookingView:
        """本课教练或管理员在下课后将 reserved 预约登记为缺席，释放 1 节占用。

        按会员、课次、课包、预约顺序取得锁后生成当前时刻，须大于或等于 ends_at；否则抛 InvalidState。
        课次须仍为 scheduled；已签到预约先由到场更正改回 reserved，已完成、已取消或缺席的预约抛 InvalidState。
        已经缺席时返回当前 BookingView，不再次释放占用。
        课包由 LessonPackageRepository.lock 锁定，占用经 release_one 的条件更新释放，并对照返回余额复核。
        不扣私教节数、不创建消课记录、不修改健身房卡或门禁记录；标记缺席后不能再补签。

        返回：BookingView。数据变更由调用方 Logic 在本次事务中提交；失败时由 Logic 回滚并传播异常。
        异常：InvalidInputError、PermissionDenied、NotFoundError、InvalidState。
        数据变更：课包仅 reserved_lessons 减 1，预约改为 no_show 并设置 closed_at=now；
        实际处理时在 session.info 标记 ATTENDANCE_SETTLEMENT_KEY。"""
        actor = self._auth.verify_actor(session, actor)
        if actor.role not in {"coach", "admin"}:
            raise PermissionDenied("仅本课教练或管理员可以标记缺席")
        repository = BookingRepository(session)
        package, booking, course_session = self._lock_settlement(session, repository, actor, booking_id)
        now = datetime.now(timezone.utc)
        if booking.status == "no_show":
            return self._current_view(repository, booking, course_session)
        self._require_open(booking, course_session)
        if booking.status != "reserved":
            raise InvalidState("已签到的预约不能标记缺席，请先更正到场状态")
        if now < course_session.ends_at:
            raise InvalidState("课次尚未结束，不能标记缺席")
        self._require_settle_package(package, booking, consume=False)
        updated = LessonPackageRepository(session).release_one(package.id)
        self._require_settled(updated, package, consume=False)
        result = repository.set_state(booking_id, status="no_show", checked_in_at=None, closed_at=now)
        session.info[ATTENDANCE_SETTLEMENT_KEY] = True
        return self._with_current_seats(repository, result, course_session)
