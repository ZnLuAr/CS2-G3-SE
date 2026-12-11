"""候补队列服务：加入、退出、查询、人数与系统转正、关闭。

用户方法经身份校验后按角色收口数据范围；内部方法由已持锁的用例层调用。
候补加入、退出按会员、课次、课包、候补记录的全局顺序加锁；候补记录锁
排在预约之后。SQL 失败原样传播，由用例层映射 StorageError。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from datetime import datetime, timezone
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from src.db.booking_repo import BookingRepository
from src.db.course_repo import SessionRepository
from src.db.lesson_package_repo import LessonPackageRepository
from src.db.member_repo import MemberRepository
from src.db.operation_repo import OperationRepository
from src.db.waitlist_repo import WaitlistRepository
from src.errors import (
    ConflictError,
    InsufficientLessonCredits,
    InvalidInputError,
    InvalidState,
    LessonPackageNotEligible,
    NotFoundError,
    PermissionDenied,
    ScheduleConflict,
    SessionNotFull,
    StorageError,
)
from src.models.contracts import (
    DateWindow,
    Page,
    PageRequest,
    WaitlistInput,
    WaitlistQuery,
    WaitlistStatus,
    WaitlistSummaryView,
    WaitlistView,
)
from src.services.auth_service import AuthService
from src.services.member_service import normalize_request_id
from src.services.validation import require_positive_id, require_timestamp

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from src.models.contracts import Actor
    from src.models.operation import OperationRecord


# 候补状态的合法取值集合；状态类型沿用既有类型别名，这里只做成员校验。
_WAITLIST_STATUSES = ("waiting", "promoted", "cancelled", "closed")


class WaitlistService:
    """候补成员与队列服务；用户方法复核身份，内部方法由已持锁的用例层调用。"""

    # 教练不参与候补写入，入口菜单不展示对应项，服务再拦一层。
    _WAITLIST_WRITE_ROLES = ("member", "receptionist", "admin")

    def __init__(self, auth_service: AuthService, *, timezone_name: str) -> None:
        """接收共用身份校验服务和门店时区；时区由 App 配置传入。"""
        self._auth_service = auth_service
        self._timezone_name = timezone_name
        self._zone = ZoneInfo(timezone_name)

    def join_waitlist(
        self, session: Session, actor: Actor, data: WaitlistInput, request_id: str,
    ) -> WaitlistView:
        """本人或授权员工为满员课次入队，返回含队列位置的 waiting View，不占课节。

        输入：候补资料（会员、课次、私教课包编号）与规范化请求编号；教练角色
        与会员代他人入队抛 PermissionDenied。会员、课次、课包三把锁全部取得后
        生成一次当前时刻，做开课边界检查并作为 joined_at 写入；候补期间不改
        课包占用。第一条锁定读之后的判断读全部是锁定当前读：三把资源锁、
        同课次历史预约、占用计数、撞期、waiting 互斥、closed 历史与请求编号
        锁定复核。课次尚有空位抛 SessionNotFull（InvalidState 的子类；候补只为
        满员课次存在，调用方按异常类型识别这一情形并改为直接预约）；同课次
        已有预约或已有 waiting 候补抛 ConflictError；closed 历史抛 InvalidState
        不允许重新入队；cancelled 记录不拦截，每次入队生成新记录。同请求编号
        重试回放原记录，内容或操作者不同抛 ConflictError。非法输入、越权、
        资格不足或存储故障抛项目异常；数据变更由调用方提交。
        """
        current = self._auth_service.verify_actor(session, actor)
        if current.role not in self._WAITLIST_WRITE_ROLES:
            raise PermissionDenied("教练不能代会员加入候补")
        if not isinstance(data, WaitlistInput):
            raise InvalidInputError("候补资料格式不合法")
        if current.role == "member" and (
            current.member_id is None or data.member_id != current.member_id
        ):
            raise PermissionDenied("只能为本人加入候补")
        require_positive_id(data.member_id, "会员编号")
        require_positive_id(data.session_id, "课次编号")
        require_positive_id(data.lesson_package_id, "私教课包编号")
        payload_hash = _waitlist_payload_hash(
            {"member_id": data.member_id, "session_id": data.session_id,
             "lesson_package_id": data.lesson_package_id},
        )
        record = OperationRepository(session).get_by_request(request_id)
        if record is not None:
            return self._replay_waitlist(session, record, current, payload_hash)
        member = MemberRepository(session).lock(data.member_id)
        if member is None:
            raise NotFoundError("会员档案不存在")
        course_session = SessionRepository(session).lock(data.session_id)
        if course_session is None:
            raise NotFoundError("课次不存在")
        package = LessonPackageRepository(session).lock(data.lesson_package_id)
        if package is None:
            raise NotFoundError("私教课包不存在")
        if member.status != "active":
            raise InvalidState("会员已归档，不能加入候补")
        if course_session.status != "scheduled":
            raise InvalidState("课次不在可预约状态")
        if package.member_id != data.member_id:
            raise NotFoundError("私教课包不存在")
        if package.status != "active":
            raise LessonPackageNotEligible("课包已作废，不能候补")
        # 三把业务锁全部取得后生成一次当前时刻：开课边界检查与 joined_at 共用。
        now = datetime.now(timezone.utc)
        if now >= course_session.starts_at:
            raise InvalidState("已到开课时间，不能加入候补")
        session_date = course_session.starts_at.astimezone(self._zone).date()
        if not (package.valid_from <= session_date
                and (package.valid_until is None or session_date < package.valid_until)):
            raise LessonPackageNotEligible("课包在该课次的上课日期不适用")
        if package.remaining_lessons - package.reserved_lessons < 1:
            raise InsufficientLessonCredits("私教课包可用课节不足")
        repo = BookingRepository(session)
        if repo.find_for_member_session(data.member_id, data.session_id) is not None:
            raise ConflictError("该会员在该课次已有预约记录")
        if repo.count_occupied(data.session_id) < course_session.capacity:
            raise SessionNotFull("该课次尚有空位，请直接预约")
        if repo.has_member_conflict(
            data.member_id, DateWindow(start=course_session.starts_at, end=course_session.ends_at),
        ):
            raise ScheduleConflict("该会员在该时段已有其他预约")
        if self.has_waiting_for_member_session(session, data.member_id, data.session_id):
            raise ConflictError("该会员在该课次已有候补记录")
        if WaitlistRepository(session).has_closed_for_member_session(
            data.member_id, data.session_id,
        ):
            raise InvalidState("该会员在该课次的候补已被关闭，不能再次加入")
        # 请求编号的锁定复核放在全部业务检查之后、写入之前：合同 12.4.2 的锁序里
        # operation_records 排在业务表之后，未命中时留下的间隙锁不能挡在并发事务
        # 取业务锁之前；等锁期间并发提交的同编号请求在这里命中并回放。
        late = OperationRepository(session).get_by_request_for_update(request_id)
        if late is not None:
            return self._replay_waitlist(session, late, current, payload_hash)
        view = WaitlistRepository(session).create(data, joined_at=now)
        OperationRepository(session).create(
            request_id=request_id, actor_id=current.account_id, operation="join_waitlist",
            payload_hash=payload_hash, result_id=view.id,
        )
        return view

    def leave_waitlist(
        self, session: Session, actor: Actor, waitlist_id: int,
    ) -> WaitlistView:
        """本人或授权员工退出候补，返回退出后的 View；重复退出返回当前结果。

        预读定位键做可见性收口：会员只能退出本人记录，教练角色一律按不存在
        处理（候补写权限不含教练）；越权与不存在统一抛 NotFoundError，不泄露
        存在性。随后按会员、课次、课包、候补记录顺序锁定当前读；候补行锁读出
        的定位键与预读不一致说明存储被外部改动，抛 InvalidState 引导重新查询。
        waiting 改为 cancelled 并写当前时刻的 closed_at；cancelled 与 closed
        幂等返回当前 View 不改状态；promoted 抛 InvalidState，会员按取消预约
        流程释放课节。数据变更由调用方提交。
        """
        current = self._auth_service.verify_actor(session, actor)
        require_positive_id(waitlist_id, "候补编号")
        preview = WaitlistRepository(session).get(waitlist_id)
        if preview is None:
            raise NotFoundError("候补记录不存在")
        if current.role == "member" and current.member_id != preview.member_id:
            raise NotFoundError("候补记录不存在")
        if current.role == "coach":
            raise NotFoundError("候补记录不存在")
        MemberRepository(session).lock(preview.member_id)
        course_session = SessionRepository(session).lock(preview.session_id)
        if course_session is None:
            raise NotFoundError("课次不存在")
        package = LessonPackageRepository(session).lock(preview.lesson_package_id)
        if package is None:
            raise InvalidState("候补关联的课包不存在")
        entry = WaitlistRepository(session).lock(waitlist_id)
        if entry is None:
            raise NotFoundError("候补记录不存在")
        if (entry.member_id, entry.session_id, entry.lesson_package_id) != (
            preview.member_id, preview.session_id, preview.lesson_package_id,
        ):
            raise InvalidState("候补记录已变化，请重新查询")
        if entry.status == "waiting":
            return WaitlistRepository(session).set_state(
                waitlist_id, status="cancelled", booking_id=None,
                closed_at=datetime.now(timezone.utc),
            )
        if entry.status == "promoted":
            raise InvalidState("候补已转正为正式预约，请按取消预约流程处理")
        return entry

    def get_waitlist(
        self, session: Session, actor: Actor, waitlist_id: int,
    ) -> WaitlistView:
        """查询候补详情；会员限本人，教练不开放，前台与管理员不限。

        只读，不修改数据；越权与不存在统一抛 NotFoundError，不泄露记录存在性。
        """
        current = self._auth_service.verify_actor(session, actor)
        require_positive_id(waitlist_id, "候补编号")
        view = WaitlistRepository(session).get(waitlist_id)
        if view is None or not self._visible(current, view):
            raise NotFoundError("候补记录不存在")
        return view

    def get_waitlist_by_request(
        self, session: Session, actor: Actor, request_id: str,
    ) -> WaitlistView:
        """原操作者按 join_waitlist 请求核实候补的当前 View。

        先复核原操作者，再判断操作类型：无记录或非原操作者统一抛 NotFoundError
        （仅允许原操作者核实，代办场景下被代办的会员同样按不可见处理），非原
        操作者对任何编号都得到同一结果，不能凭冲突与不存在的区别探知该编号在
        别的操作上存在；只有原操作者的编号属于别的操作才抛 ConflictError。
        原操作者也按详情的当前可见范围判断：账号被管理员换绑到别的会员档案后，
        不能再按原请求编号看到原会员档案的候补，同样抛 NotFoundError。
        原请求的候补记录被删除属于存储不一致，抛 StorageError。查询只读候补与
        操作记录，不触碰预约与课包；查不到不能证明原提交失败。
        """
        current = self._auth_service.verify_actor(session, actor)
        canonical_request_id = normalize_request_id(request_id)
        record = OperationRepository(session).get_by_request(canonical_request_id)
        if record is None:
            raise NotFoundError("该请求编号没有对应的候补结果")
        if record.actor_id != current.account_id:
            raise NotFoundError("该请求编号没有对应的候补结果")
        if record.operation != "join_waitlist":
            raise ConflictError("该请求编号对应其他操作")
        view = WaitlistRepository(session).get(record.result_id)
        if view is None:
            raise StorageError("原请求的候补记录不存在")
        # 原操作者也按详情的当前可见范围判断：管理员给账号更换关联档案后，原操作者
        # 已不属于原候补的会员，不能再按原请求编号看到原会员档案的候补。
        if not self._visible(current, view):
            raise NotFoundError("该请求编号没有对应的候补结果")
        return view

    def list_waitlist(
        self, session: Session, actor: Actor, query: WaitlistQuery,
    ) -> Page[WaitlistView]:
        """按授权范围分页查询候补；会员强制本人范围，前台与管理员不限。

        教练角色抛 PermissionDenied（教练只有人数入口）；会员账号未关联档案抛
        PermissionDenied，本人范围覆盖查询条件，用他人编号筛选不会扩大范围，
        员工按查询条件里的会员编号收口或全量。total 与当前页同一过滤条件、
        同一快照；排序与队列次序一致。只读，不修改数据；非法筛选抛
        InvalidInputError。
        """
        current = self._auth_service.verify_actor(session, actor)
        if not isinstance(query, WaitlistQuery):
            raise InvalidInputError("候补查询条件不合法")
        if query.member_id is not None:
            require_positive_id(query.member_id, "会员编号")
        if query.session_id is not None:
            require_positive_id(query.session_id, "课次编号")
        if query.status is not None and query.status not in _WAITLIST_STATUSES:
            raise InvalidInputError("候补状态不合法")
        if current.role == "coach":
            raise PermissionDenied("教练请使用候补人数查询")
        if current.role == "member":
            if current.member_id is None:
                raise PermissionDenied("会员账号未关联档案")
            scope_member_id = current.member_id
        else:
            scope_member_id = query.member_id
        return WaitlistRepository(session).list(
            replace(query, paging=_normalize_paging(query.paging)),
            scope_member_id=scope_member_id,
        )

    def get_waitlist_summary(
        self, session: Session, actor: Actor, session_id: int,
    ) -> WaitlistSummaryView:
        """读取课次的候补人数；本课教练或前台、管理员可用，返回只含编号与人数。

        教练只能查本人课次，越权课次按不存在处理；会员使用列表入口，按不存在
        处理不泄露课次存在性。只读，不修改数据。
        """
        current = self._auth_service.verify_actor(session, actor)
        require_positive_id(session_id, "课次编号")
        course_session = SessionRepository(session).get(session_id)
        if course_session is None:
            raise NotFoundError("课次不存在")
        if current.role == "coach" and current.coach_id != course_session.coach.id:
            raise NotFoundError("课次不存在")
        if current.role == "member":
            raise NotFoundError("课次不存在")
        return WaitlistRepository(session).get_summary(session_id)

    def list_reconciliation_session_ids(
        self, session: Session, as_of: datetime,
    ) -> tuple[int, ...]:
        """系统按固定时刻读取需递补或关闭的课次编号，按编号升序返回。

        as_of 校验带时区后直通仓储的普通一致性读；失败由调用方映射 StorageError。
        """
        require_timestamp(as_of)
        return WaitlistRepository(session).list_reconciliation_session_ids(as_of)

    def has_waiting_for_member_session(
        self, session: Session, member_id: int, session_id: int,
    ) -> bool:
        """内部互斥检查：取得会员、课次、课包和预约锁后用当前读判断 waiting。

        锁定当前读，不沿用等锁前的一致性读快照；返回固定 bool，不写数据。
        SQL 失败原样传播，由用例层映射 StorageError。
        """
        require_positive_id(member_id, "会员编号")
        require_positive_id(session_id, "课次编号")
        return WaitlistRepository(session).find_waiting_for_member_session(
            member_id, session_id,
        ) is not None

    def list_waiting_for_session(
        self, session: Session, session_id: int,
    ) -> tuple[WaitlistView, ...]:
        """系统按 joined_at、id 读取课次候选，返回元组；写入前由用例层锁内复核。

        普通一致性读，不加锁、不提交；取消课次的候选读取与复核比对使用本方法。
        """
        require_positive_id(session_id, "课次编号")
        return WaitlistRepository(session).list_waiting_for_session(session_id)

    def lock_waitlist_entry(
        self, session: Session, waitlist_id: int,
    ) -> WaitlistView:
        """系统在会员至预约锁取得后锁定候补记录，返回最新 View。

        锁定当前读；调用前提是用例层已按全局顺序取得会员、课次、课包（、预约）
        锁，候补记录锁排在预约之后。不存在抛 NotFoundError；不提交事务。
        """
        require_positive_id(waitlist_id, "候补编号")
        view = WaitlistRepository(session).lock(waitlist_id)
        if view is None:
            raise NotFoundError("候补记录不存在")
        return view

    def promote_waitlist(
        self, session: Session, waitlist_id: int, booking_id: int, closed_at: datetime,
    ) -> WaitlistView:
        """系统在统一 UTC 时刻将 waiting 候补转正并关联预约，返回转正后的 View。

        先锁定候补行复核仍是 waiting：原状态不是 waiting 抛 ConflictError
        （重复递补由此挡住），不存在抛 NotFoundError；通过后写入 promoted、
        booking_id 与 closed_at。与预约创建、课节占用和通知同属调用方的当前
        事务，由用例层统一提交或回滚。
        """
        require_positive_id(waitlist_id, "候补编号")
        require_positive_id(booking_id, "预约编号")
        require_timestamp(closed_at)
        entry = WaitlistRepository(session).lock(waitlist_id)
        if entry is None:
            raise NotFoundError("候补记录不存在")
        if entry.status != "waiting":
            raise ConflictError("候补记录不在等待状态，不能递补")
        return WaitlistRepository(session).set_state(
            waitlist_id, status="promoted", booking_id=booking_id, closed_at=closed_at,
        )

    def close_waitlist(
        self, session: Session, waitlist_id: int, closed_at: datetime,
    ) -> WaitlistView:
        """系统在统一 UTC 时刻关闭 waiting 候补并返回关闭后的 View。

        先锁定候补行复核仍是 waiting：原状态不是 waiting 抛 ConflictError，
        不存在抛 NotFoundError；通过后写入 closed 与 closed_at，不关联预约。
        与关闭通知同属调用方的当前事务，由用例层统一提交或回滚。
        """
        require_positive_id(waitlist_id, "候补编号")
        require_timestamp(closed_at)
        entry = WaitlistRepository(session).lock(waitlist_id)
        if entry is None:
            raise NotFoundError("候补记录不存在")
        if entry.status != "waiting":
            raise ConflictError("候补记录不在等待状态，不能关闭")
        return WaitlistRepository(session).set_state(
            waitlist_id, status="closed", booking_id=None, closed_at=closed_at,
        )

    def _visible(self, current: Actor, view: WaitlistView) -> bool:
        """候补详情的可见范围：会员限本人，教练不开放，前台与管理员不限。"""
        if current.role == "member":
            return current.member_id is not None and view.member_id == current.member_id
        if current.role == "coach":
            return False
        return True

    def _replay_waitlist(
        self, session: Session, record: OperationRecord,
        current: Actor, payload_hash: str,
    ) -> WaitlistView:
        """核对已存在的请求记录并返回原候补的当前 View；内容不同时抛冲突。

        操作名、操作者与内容摘要任一不一致说明该编号被其他请求占用；
        原候补已被删除属于存储不一致，抛 StorageError。回放结果按详情的
        可见范围判断，原操作者已看不到这条候补时抛 NotFoundError。回读用
        普通读即可：同一操作者的同编号重试在身份复核的账号行锁上串行，重试
        事务的读快照建立在前一事务提交之后，预查命中时读到的就是原记录的
        当前状态。
        """
        if (record.operation != "join_waitlist"
                or record.actor_id != current.account_id
                or record.payload_hash != payload_hash):
            raise ConflictError("该请求编号已用于其他内容，请使用新的请求编号")
        view = WaitlistRepository(session).get(record.result_id)
        if view is None:
            raise StorageError("原请求的候补记录不存在，无法重放结果")
        # 回放结果同样按详情的可见范围判断：原操作者已看不到这条候补时，回放会把
        # 别的会员档案的候补返回出去。
        if not self._visible(current, view):
            raise NotFoundError("候补记录不存在")
        return view


def _waitlist_payload_hash(payload: dict[str, int]) -> str:
    """按合同 12.7.1 计算 join_waitlist 请求的内容摘要。

    规范载荷按合同表内字段顺序给出（member_id、session_id、lesson_package_id），
    不含 request_id；使用 separators=(",", ":")、ensure_ascii=False，再对
    UTF-8 字节取 SHA-256 小写十六进制。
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
