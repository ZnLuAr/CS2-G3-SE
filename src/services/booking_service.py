"""预约服务：创建预约、取消预约、预约详情与列表、按请求编号核实与课次取消预约侧。"""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from datetime import datetime, timezone
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from src.db.booking_repo import BookingRepository
from src.db.course_repo import SessionRepository
from src.db.gym_entry_repo import GymEntryRepository
from src.db.lesson_package_repo import LessonPackageRepository
from src.db.member_repo import MemberRepository
from src.db.operation_repo import OperationRepository
from src.errors import (
    CapacityExceeded,
    ConflictError,
    InsufficientLessonCredits,
    InvalidInputError,
    InvalidState,
    LessonPackageNotEligible,
    NotFoundError,
    PermissionDenied,
    ScheduleConflict,
    StorageError,
)
from src.models.contracts import (
    Actor,
    BookingInput,
    BookingQuery,
    BookingView,
    DateWindow,
    Page,
    PageRequest,
)
from src.services.auth_service import AuthService
from src.services.member_service import normalize_request_id
from src.services.validation import require_positive_id, require_timestamp
from src.services.waitlist_service import WaitlistService

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from src.models.course import CourseSession
    from src.models.lesson_package import LessonPackage
    from src.models.member import Member
    from src.models.operation import OperationRecord


class BookingService:
    """预约服务。

    actor 来自可信登录会话，方法仍须检查权限与数据归属。
    输入字段见 models/contracts.py；遵守后端架构的公共接口、权限和共享事务合同。
    """

    # 教练不能代会员预约或代取消，入口菜单不展示对应项，服务再拦一层。
    _BOOK_WRITE_ROLES = ("member", "receptionist", "admin")
    _BOOKING_STATUSES = ("reserved", "checked_in", "completed", "cancelled", "no_show")

    def __init__(
        self, auth: AuthService,
        *, timezone_name: str,
    ) -> None:
        """接收共用身份校验服务和门店时区；时区由 App 配置传入。"""
        self._auth = auth
        self._timezone_name = timezone_name
        self._zone = ZoneInfo(timezone_name)

    def book(self, session: Session, actor: Actor, data: BookingInput, request_id: str) -> BookingView:
        """校验权限、私教课次时间和私教节数；同事务保存预约与节数占用。
        权限通过后先核对请求记录；会员、课次和课包锁全部取得后生成 booked_at 并复核开课边界。
        容量与会员撞期检查使用锁定当前读，不能沿用等待资源锁前建立的一致性读快照。
        lesson_package_id 指向本人 active 私教课包，按课次门店日期检查有效期，valid_until 可空。
        未来生效课包可提前预约有效期内课次；可用课节为 remaining_lessons - reserved_lessons。
        课包不适用抛 LessonPackageNotEligible；课节不足抛 InsufficientLessonCredits；
        撞期抛 ScheduleConflict；满员抛 CapacityExceeded；已有预约抛 ConflictError。
        其余失败遵守公共异常规则，不能返回错误字典。"""
        current = self._auth.verify_actor(session, actor)
        if current.role not in self._BOOK_WRITE_ROLES:
            raise PermissionDenied("教练不能代会员预约")
        if not isinstance(data, BookingInput):
            raise InvalidInputError("预约资料格式不合法")
        if current.role == "member" and (
            current.member_id is None or data.member_id != current.member_id
        ):
            raise PermissionDenied("只能为本人预约")
        require_positive_id(data.member_id, "会员编号")
        require_positive_id(data.session_id, "课次编号")
        require_positive_id(data.lesson_package_id, "私教课包编号")
        canonical_request_id = normalize_request_id(request_id)
        payload_hash = _booking_payload_hash(
            {"member_id": data.member_id, "session_id": data.session_id,
             "lesson_package_id": data.lesson_package_id},
        )
        repo = BookingRepository(session)
        record = OperationRepository(session).get_by_request(canonical_request_id)
        if record is not None:
            return self._replay_booking(record, current, payload_hash, repo, operation="book")
        member = MemberRepository(session).lock(data.member_id)
        if member is None:
            raise NotFoundError("会员档案不存在")
        course_session = SessionRepository(session).lock(data.session_id)
        if course_session is None:
            raise NotFoundError("课次不存在")
        package = LessonPackageRepository(session).lock(data.lesson_package_id)
        if package is None:
            raise NotFoundError("私教课包不存在")
        # 全部业务锁取得后生成一次当前时刻：锁内检查与 booked_at 共用。
        now = datetime.now(timezone.utc)
        self._check_booking_eligibility(session, data, member, course_session, package, now=now)
        waitlist = WaitlistService(self._auth, timezone_name=self._timezone_name)
        if waitlist.has_waiting_for_member_session(session, data.member_id, data.session_id):
            raise ConflictError("该会员在该课次有候补记录，请先退出候补")
        # 请求编号的锁定复核放在全部业务检查之后、写入之前：合同 12.4.2 的锁序里
        # operation_records 排在业务表之后，未命中时留下的间隙锁不能挡在并发事务
        # 取业务锁与写入之前；等锁期间并发提交的同编号请求在这里命中并回放。
        late = OperationRepository(session).get_by_request_for_update(canonical_request_id)
        if late is not None:
            return self._replay_booking(late, current, payload_hash, repo, operation="book")
        view = self._consume_and_create(session, data, package, booked_at=now)
        OperationRepository(session).create(
            request_id=canonical_request_id, actor_id=current.account_id, operation="book",
            payload_hash=payload_hash, result_id=view.id,
        )
        return view

    def _check_booking_eligibility(
        self, session: Session, data: BookingInput, member: Member,
        course_session: CourseSession, package: LessonPackage, *, now: datetime,
    ) -> None:
        """复核预约资格与冲突：创建预约前的全部锁内判断，普通预约与递补共用。

        member、course_session、package 是已取锁的会员、课次与课包实体，
        now 是锁内生成的当前时刻。依次校验会员状态、课次状态、课包归属与状态、
        开课边界与课包有效期，再以锁定当前读核对已有预约、容量与撞期；
        任一不通过抛对应异常，不做任何写入。
        """
        if member.status != "active":
            raise InvalidState("会员已归档，不能创建预约")
        if course_session.status != "scheduled":
            raise InvalidState("课次不在可预约状态")
        if package.member_id != data.member_id:
            raise NotFoundError("私教课包不存在")
        if package.status != "active":
            raise LessonPackageNotEligible("课包已作废，不能预约")
        if now >= course_session.starts_at:
            raise InvalidState("已到开课时间，不能预约")
        session_date = course_session.starts_at.astimezone(self._zone).date()
        if not (package.valid_from <= session_date
                and (package.valid_until is None or session_date < package.valid_until)):
            raise LessonPackageNotEligible("课包在该课次的上课日期不适用")
        repo = BookingRepository(session)
        if repo.find_for_member_session(data.member_id, data.session_id) is not None:
            raise ConflictError("该会员在该课次已有预约记录")
        if repo.count_occupied(data.session_id) >= course_session.capacity:
            raise CapacityExceeded("该课次已满")
        if repo.has_member_conflict(
            data.member_id, DateWindow(start=course_session.starts_at, end=course_session.ends_at),
        ):
            raise ScheduleConflict("该会员在该时段已有其他预约")

    def _consume_and_create(
        self, session: Session, data: BookingInput, package: LessonPackage,
        *, booked_at: datetime,
    ) -> BookingView:
        """占用课节并创建预约：普通预约与递补共用的写入步骤，同一事务内执行。

        可用课节不足抛 InsufficientLessonCredits；占用返回的计数与预期不符时
        视为并发改动，同样抛 InsufficientLessonCredits。成功时以 booked_at
        创建预约并返回其视图。
        """
        packages = LessonPackageRepository(session)
        if package.remaining_lessons - package.reserved_lessons < 1:
            raise InsufficientLessonCredits("私教课包可用课节不足")
        updated = packages.reserve_one(package.id)
        if (updated.remaining_lessons, updated.reserved_lessons) != (
            package.remaining_lessons, package.reserved_lessons + 1,
        ):
            raise InsufficientLessonCredits("私教课包可用课节不足")
        return BookingRepository(session).create(data, booked_at=booked_at)

    def get_booking(self, session: Session, actor: Actor, booking_id: int) -> BookingView:
        """查询预约详情。

        会员限本人预约，教练限本人课次的预约，前台与管理员不限；
        越权与不存在统一抛 NotFoundError，不泄露存在性。只读，不修改业务数据。
        """
        current = self._auth.verify_actor(session, actor)
        require_positive_id(booking_id, "预约编号")
        view = BookingRepository(session).get(booking_id)
        if view is None or not self._visible(current, view):
            raise NotFoundError("预约不存在")
        return view

    def get_booking_by_request(self, session: Session, actor: Actor, request_id: str) -> BookingView:
        """按本人原预约或取消请求核实结果，返回当前 BookingView。

        不写数据。核实先判原操作者与结果可见范围，再判操作类型：无记录或
        不可见抛 NotFoundError，操作类型不匹配抛 ConflictError。非原操作者
        拿别的操作的编号核实，得到与无记录相同的 NotFoundError，不泄露这个
        编号是否存在于其他操作。查不到不能证明原提交失败；原操作者与其他身份
        都按详情的同一范围判断，账号被管理员换绑到别的会员档案后，原操作者
        不能再按原请求编号看到原会员档案的预约。
        """
        current = self._auth.verify_actor(session, actor)
        canonical_request_id = normalize_request_id(request_id)
        record = OperationRepository(session).get_by_request(canonical_request_id)
        if record is None:
            raise NotFoundError("该请求编号没有对应的预约结果")
        is_owner = record.actor_id == current.account_id
        is_booking_operation = record.operation in ("book", "cancel_booking")
        if not is_owner and not is_booking_operation:
            raise NotFoundError("该请求编号没有对应的预约结果")
        if not is_booking_operation:
            raise ConflictError("该请求编号对应其他操作")
        view = BookingRepository(session).get(record.result_id)
        if view is None:
            raise NotFoundError("原请求的预约不存在")
        if not self._visible(current, view):
            raise NotFoundError("该请求编号没有对应的预约结果")
        return view

    def cancel(self, session: Session, actor: Actor, booking_id: int, request_id: str) -> BookingView:
        """在私教课开始前取消未签到预约并释放私教节数占用。

        权限通过后先核对请求记录；会员、课次、课包和预约锁全部取得后生成当前时刻并复核 starts_at。
        会员只能取消本人预约，前台与管理员可代取消，教练落在越权 NotFoundError；
        已签到或已终结的预约抛 InvalidState，重复取消在同编号下回放、不重复释放。
        返回：BookingView。数据变更由调用方 Logic 在本次事务中提交；失败时由 Logic 回滚并传播异常。
        """
        current = self._auth.verify_actor(session, actor)
        require_positive_id(booking_id, "预约编号")
        canonical_request_id = normalize_request_id(request_id)
        payload_hash = _booking_payload_hash({"booking_id": booking_id})
        repo = BookingRepository(session)
        record = OperationRepository(session).get_by_request(canonical_request_id)
        if record is not None:
            return self._replay_booking(record, current, payload_hash, repo, operation="cancel_booking")
        targets = repo.find_lock_targets(booking_id)
        if targets is None:
            raise NotFoundError("预约不存在")
        member_id, session_id = targets
        if current.role == "member" and current.member_id != member_id:
            raise NotFoundError("预约不存在")
        MemberRepository(session).lock(member_id)
        course_session = SessionRepository(session).lock(session_id)
        if course_session is None:
            raise NotFoundError("预约不存在")
        located = repo.get(booking_id)
        if located is None:
            raise NotFoundError("预约不存在")
        packages = LessonPackageRepository(session)
        package = packages.lock(located.lesson_package_id)
        if package is None:
            raise InvalidState("预约关联的课包不存在，无法取消")
        booking = repo.lock(booking_id)
        if booking is None:
            raise NotFoundError("预约不存在")
        if (booking.member_id, booking.session_id) != targets or booking.lesson_package_id != package.id:
            raise InvalidState("预约归属已变化，请重新查询")
        if current.role == "coach":
            # 合同 13.3.3 的取消权限只列会员本人、前台与管理员：教练角色一律按越权处理，
            # 本课教练也不例外（越权统一报不存在，不泄露记录存在性）。
            raise NotFoundError("预约不存在")
        now = datetime.now(timezone.utc)
        if booking.status != "reserved":
            raise InvalidState("只有未开始且未签到的预约可以取消")
        if now >= course_session.starts_at:
            raise InvalidState("已到开课时间，不能取消")
        # 用锁定当前读核对入场：取消与入场并发时两路按同一锁序分出先后，
        # 普通读会沿用预查时建立的旧快照，看不到并发提交的入场记录。
        if GymEntryRepository(session).lock_by_booking(booking_id) is not None:
            raise InvalidState("该预约已用于入场，不能取消")
        # 请求编号的锁定复核放在全部业务检查之后、写入之前：合同 12.4.2 的锁序里
        # operation_records 排在业务表之后，未命中时留下的间隙锁不能挡在并发事务
        # 取业务锁与写入之前；等锁期间并发提交的同编号请求在这里命中并回放。
        late = OperationRepository(session).get_by_request_for_update(canonical_request_id)
        if late is not None:
            return self._replay_booking(late, current, payload_hash, repo, operation="cancel_booking")
        updated = packages.release_one(package.id)
        if (updated.remaining_lessons, updated.reserved_lessons) != (
            package.remaining_lessons, package.reserved_lessons - 1,
        ):
            raise InvalidState("课包余额或占用与预约不一致，无法取消")
        view = repo.set_state(booking_id, status="cancelled", checked_in_at=None, closed_at=now)
        OperationRepository(session).create(
            request_id=canonical_request_id, actor_id=current.account_id, operation="cancel_booking",
            payload_hash=payload_hash, result_id=booking_id,
        )
        return view

    def list_bookings(self, session: Session, actor: Actor, query: BookingQuery) -> Page[BookingView]:
        """在授权范围内分页查询预约。

        会员强制 scope 到本人，教练强制 scope 到本人课次，前台与管理员不限范围；
        会员用他人编号筛选只会得到空结果，不能扩大范围。总数与当前页同一快照。
        只读，不修改业务数据；非法筛选抛 InvalidInputError。
        """
        current = self._auth.verify_actor(session, actor)
        if not isinstance(query, BookingQuery):
            raise InvalidInputError("预约查询条件不合法")
        if query.member_id is not None:
            require_positive_id(query.member_id, "会员编号")
        if query.session_id is not None:
            require_positive_id(query.session_id, "课次编号")
        if query.lesson_package_id is not None:
            require_positive_id(query.lesson_package_id, "私教课包编号")
        if query.status is not None and query.status not in self._BOOKING_STATUSES:
            raise InvalidInputError("预约状态不合法")
        if query.window is not None:
            start = require_timestamp(query.window.start)
            end = require_timestamp(query.window.end)
            if start >= end:
                raise InvalidInputError("查询时间窗口不合法")
        scope_member_id = None
        scope_coach_id = None
        if current.role == "member":
            if current.member_id is None:
                raise PermissionDenied("会员账号未关联档案")
            scope_member_id = current.member_id
        elif current.role == "coach":
            if current.coach_id is None:
                raise PermissionDenied("教练账号未关联档案")
            scope_coach_id = current.coach_id
        return BookingRepository(session).list(
            replace(query, paging=_normalize_paging(query.paging)),
            scope_member_id=scope_member_id, scope_coach_id=scope_coach_id,
        )

    def reserve_for_waitlist(
        self, session: Session, data: BookingInput, booked_at: datetime,
    ) -> BookingView:
        """内部递补：在 Logic 已持有全部锁并复核队首的事务中预约。

        输入为会员、课次、课包及统一 UTC 时刻，复用普通预约的资格与冲突检查；
        返回 BookingView，创建预约并增加课节占用，重复处理由候补状态与关联核实。
        失败抛预约领域异常或 StorageError，由 Logic 回滚。不接收 actor，调用权
        来自 Logic 编排；不做候补互斥与请求编号幂等，也不写操作记录。
        """
        booked_at = require_timestamp(booked_at)
        if not isinstance(data, BookingInput):
            raise InvalidInputError("预约资料格式不合法")
        require_positive_id(data.member_id, "会员编号")
        require_positive_id(data.session_id, "课次编号")
        require_positive_id(data.lesson_package_id, "私教课包编号")
        member = MemberRepository(session).lock(data.member_id)
        if member is None:
            raise NotFoundError("会员档案不存在")
        course_session = SessionRepository(session).lock(data.session_id)
        if course_session is None:
            raise NotFoundError("课次不存在")
        package = LessonPackageRepository(session).lock(data.lesson_package_id)
        if package is None:
            raise NotFoundError("私教课包不存在")
        self._check_booking_eligibility(session, data, member, course_session, package, now=booked_at)
        return self._consume_and_create(session, data, package, booked_at=booked_at)

    def cancel_for_session(
        self, session: Session, booking_id: int, closed_at: datetime,
    ) -> BookingView:
        """内部课次取消：在稳定候选集及全部锁已取得后关闭开放预约并释放占用。

        不校验 actor（调用权来自 Logic 编排）；已取消返回当前记录，不重复释放；
        不存在抛 NotFoundError，完成或缺席状态抛 InvalidState，课包归属或占用与
        预约不一致抛 InvalidState。数据变更由调用方 Logic 在本次事务中提交或回滚。
        """
        closed_at = require_timestamp(closed_at)
        repo = BookingRepository(session)
        booking = repo.lock(booking_id)
        if booking is None:
            raise NotFoundError("预约不存在")
        if booking.status == "cancelled":
            # 锁内看到预约已被单独取消：本事务的读快照早于预约行锁，普通读仍是
            # 旧快照里的 reserved，所以用锁定当前读回读当前状态。
            view = repo.lock_view(booking_id)
            if view is None:
                raise StorageError("预约记录不存在")
            return view
        if booking.status in ("completed", "no_show"):
            raise InvalidState("预约已终结，不能随课次取消")
        packages = LessonPackageRepository(session)
        package = packages.lock(booking.lesson_package_id)
        if package is None:
            raise InvalidState("预约关联的课包不存在，无法取消")
        if package.member_id != booking.member_id:
            raise InvalidState("课包余额或占用与预约不一致，无法取消")
        updated = packages.release_one(package.id)
        if (updated.remaining_lessons, updated.reserved_lessons) != (
            package.remaining_lessons, package.reserved_lessons - 1,
        ):
            raise InvalidState("课包余额或占用与预约不一致，无法取消")
        return repo.set_state(booking_id, status="cancelled", checked_in_at=None, closed_at=closed_at)

    def _replay_booking(
        self, record: OperationRecord, current: Actor, payload_hash: str,
        repo: BookingRepository, *, operation: str,
    ) -> BookingView:
        """核对已存在的请求记录并返回原预约的当前 View；内容不同时抛冲突。

        操作名、操作者与内容摘要任一不一致说明该编号被其他请求占用；
        原预约已被删除属于存储不一致，抛 StorageError。回放结果按详情的
        可见范围判断，不可见抛 NotFoundError。
        """
        if (record.operation != operation
                or record.actor_id != current.account_id
                or record.payload_hash != payload_hash):
            raise ConflictError("该请求编号已用于其他内容，请使用新的请求编号")
        # 回读用普通读即可：同一操作者的同编号重试在身份复核的账号行锁上串行，
        # 重试事务的读快照建立在前一事务提交之后，预查命中时读到的就是原预约的
        # 当前状态；不同操作者共用请求编号时在上面的核对就抛冲突，走不到回读。
        view = repo.get(record.result_id)
        if view is None:
            raise StorageError("原请求的预约不存在，无法重放结果")
        # 回放结果同样按详情的可见范围判断：管理员给账号更换关联档案后，原操作者
        # 已不属于原预约的会员，回放会把原会员的预约返回出去。
        if not self._visible(current, view):
            raise NotFoundError("预约不存在")
        return view

    def _visible(self, current: Actor, view: BookingView) -> bool:
        """预约详情的可见范围：会员限本人、教练限本人课次、前台与管理员不限。"""
        if current.role == "member":
            return current.member_id is not None and view.member_id == current.member_id
        if current.role == "coach":
            return current.coach_id is not None and view.session.coach.id == current.coach_id
        return True


def _booking_payload_hash(payload: dict[str, int]) -> str:
    """按合同 12.7.1 计算预约与取消请求的内容摘要。

    规范载荷按合同表内字段顺序给出（book 为 member_id、session_id、lesson_package_id，
    cancel_booking 为 booking_id），不含 request_id；使用 separators=(",", ":")、
    ensure_ascii=False，再对 UTF-8 字节取 SHA-256 小写十六进制。
    """
    encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _normalize_paging(paging: PageRequest) -> PageRequest:
    """按后端合同校验分页：page 从 1 开始，page_size 取 1 到 100。"""
    if not isinstance(paging, PageRequest):
        raise InvalidInputError("分页参数不合法")
    if type(paging.page) is not int or paging.page < 1:
        raise InvalidInputError("页码必须是不小于 1 的整数")
    if type(paging.page_size) is not int or not 1 <= paging.page_size <= 100:
        raise InvalidInputError("每页条数必须为 1 到 100")
    return PageRequest(page=paging.page, page_size=paging.page_size)
