"""门禁入场服务：三路来源登记、当日查询与按请求编号核实。

权限与业务规则在本层校验；写操作不提交，入场、扣次与操作记录由调用方
AccessLogic 在同一事务里提交或回滚（合同 12.4.1）。登记按合同 12.7 实现幂等：
取得业务行锁之前的预查用普通一致性读；取得全部业务行锁之后的资格判断与
返回视图都取锁定当前读的返回值，不沿用事务早先建立的一致性读快照
（合同 12.4.4）——等锁期间并发事务提交的行对早先的快照不可见。
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date, datetime, timezone
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from src.db.booking_repo import BookingRepository
from src.db.course_repo import SessionRepository
from src.db.gym_card_repo import GymCardRepository
from src.db.gym_entry_repo import GymEntryRepository
from src.db.member_repo import MemberRepository
from src.db.operation_repo import OperationRepository
from src.errors import (
    BookingEntryNotEligible,
    ConflictError,
    GymCardNotEligible,
    InvalidInputError,
    InvalidState,
    NotFoundError,
    PermissionDenied,
    StorageError,
)
from src.models.contracts import (
    Actor,
    BookingEntryAuthorization,
    BookingEntrySourceInput,
    DurationGymCardEntryAuthorization,
    DurationGymCardEntrySourceInput,
    EntryInput,
    EntryView,
    VisitGymCardEntryAuthorization,
    VisitGymCardEntrySourceInput,
)
from src.models.gym_card import VisitGymCard
from src.services.validation import require_positive_id

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from src.models.booking import Booking
    from src.models.gym_card import DurationGymCard, GymCard
    from src.models.gym_entry import GymEntry
    from src.models.member import Member
    from src.models.operation import OperationRecord
    from src.services.auth_service import AuthService

def normalize_request_id(request_id: str) -> str:
    """请求编号必须是标准小写 UUID 字符串（36 位、带短横线）。

    合同 4.2 要求格式校验在进入事务前完成：Logic 开启会话前调用本函数，
    服务方法内保留同一校验作为防线。
    """
    if not isinstance(request_id, str):
        raise InvalidInputError("请求编号必须是字符串")
    try:
        parsed = uuid.UUID(request_id)
    except (AttributeError, TypeError, ValueError) as exc:
        raise InvalidInputError("请求编号必须是有效的 UUID") from exc
    canonical = str(parsed)
    if canonical != request_id:
        raise InvalidInputError("请求编号必须使用小写的标准 UUID 格式")
    return canonical


def _payload_hash(payload: dict) -> str:
    """按后端合同 12.7.1 计算请求内容摘要。

    载荷键按合同表内字段顺序写出，不含 request_id；使用
    separators=(",", ":")、ensure_ascii=False，再对 UTF-8 字节取
    SHA-256 小写十六进制。
    """
    encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


# 来源输入类型 → (kind 字面量, 编号字段名, 编号提示词)；类型与 kind 配错按输入不合法拒绝。
_ENTRY_SOURCE_SPECS = {
    DurationGymCardEntrySourceInput: ("duration_gym_card", "gym_card_id", "期限卡编号"),
    VisitGymCardEntrySourceInput: ("visit_gym_card", "gym_card_id", "次卡编号"),
    BookingEntrySourceInput: ("booking", "booking_id", "预约编号"),
}


def _validate_source(source) -> tuple[str, int]:
    """校验入场来源类型，kind 字面量与类型一致后返回（来源类型，来源编号）。

    编号必须是正整数，提示词按来源分别为「期限卡编号」「次卡编号」「预约编号」
    （合同 12.2.6）。
    """
    spec = _ENTRY_SOURCE_SPECS.get(type(source))
    if spec is None or source.kind != spec[0]:
        raise InvalidInputError("入场来源格式不正确")
    kind, id_field, id_label = spec
    return kind, require_positive_id(getattr(source, id_field), id_label)


class AccessService:
    """门禁入场服务。"""

    def __init__(self, auth: AuthService, *, timezone_name: str) -> None:
        """接收共用身份校验服务与门店时区名称。

        门店时区用于把 UTC 当前时刻换算成门店业务日期：当日唯一键、期限卡
        有效期判断与预约课次的门店日期都按门店当天计算。装配期传入无效时区
        名抛 ZoneInfoNotFoundError（先例同 NotificationService）。
        """
        self._auth = auth
        self._timezone = ZoneInfo(timezone_name)

    def get_today_entry(
        self, session: Session, actor: Actor, member_id: int
    ) -> EntryView:
        """输入会员编号，按服务生成的门店日期返回 EntryView。

        业务日期由服务按门店时区生成，不接受界面传入（合同 13.5.2）。
        会员编号的格式校验先于查询范围判断，与会员资格查询入口一致。
        教练拒绝查询；会员仅查本人，显式查询他人按会员档案不存在返回，
        不泄露他人记录；前台与管理员可查任意会员。查询保持业务数据，不写任何行。

        异常：InvalidInputError、AuthenticationError、PermissionDenied、
        NotFoundError、StorageError。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role == "coach":
            raise PermissionDenied("教练不能查询门禁记录")
        require_positive_id(member_id, "会员编号")
        if current.role == "member" and member_id != current.member_id:
            raise NotFoundError("会员档案不存在")
        business_date = datetime.now(timezone.utc).astimezone(self._timezone).date()
        entry = GymEntryRepository(session).get_for_day(member_id, business_date)
        if entry is None:
            raise NotFoundError("该会员今日尚无入场记录")
        return self._to_view(session, entry)

    def register_entry(
        self, session: Session,
        actor: Actor,
        data: EntryInput,
        request_id: str,
    ) -> EntryView:
        """前台或管理员输入会员、带 kind 的来源和 UUID 请求编号，返回首次 EntryView。

        按合同 12.3.7 通用流程实现：取得全部业务行锁之后生成一次当前时刻，
        资格判断与返回视图都取锁定读；同日已有记录时为本次请求建指向首次
        记录的操作记录并返回首次视图（不改来源、不再扣次）；请求编号已存在
        时核对操作者与内容摘要并回放原结果。首次次卡入场在同一事务里原子
        扣 1 次余额，期限卡与预约不扣次。失败时服务不提交，由 Logic 回滚。

        异常：InvalidInputError、AuthenticationError、PermissionDenied、
        NotFoundError、GymCardNotEligible、BookingEntryNotEligible、
        ConflictError、StorageError。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role not in {"receptionist", "admin"}:
            raise PermissionDenied("只有前台和管理员可以登记入场")
        if not isinstance(data, EntryInput):
            raise InvalidInputError("入场输入格式不正确")
        member_id = require_positive_id(data.member_id, "会员编号")
        source_kind, source_id = _validate_source(data.source)
        canonical_request_id = normalize_request_id(request_id)
        if source_kind == "booking":
            payload = {"member_id": member_id, "source": {"kind": source_kind, "booking_id": source_id}}
        else:
            payload = {"member_id": member_id, "source": {"kind": source_kind, "gym_card_id": source_id}}
        payload_hash = _payload_hash(payload)

        entries = GymEntryRepository(session)
        operations = OperationRepository(session)

        # 幂等预查：普通一致性读，未取得业务行锁、未加操作记录锁（合同 12.3.7 步骤 2）。
        # 命中说明原请求已提交，其指向的入场行与请求记录在同一提交里落库，快照内可见，
        # 核对通过后按主键普通读取即可。
        existing = operations.get_by_request(canonical_request_id)
        if existing is not None:
            self._check_replay_record(existing, current, payload_hash)
            entry = entries.get(existing.result_id)
            if entry is None:
                raise StorageError("原请求的入场记录不存在，无法重放结果")
            return self._to_view(session, entry)

        # 锁序（合同 12.4.2）：会员（1）→ 课次（2）/ 卡根+子表（7）→ 预约（8）→ 入场行（10）。
        member = MemberRepository(session).lock(member_id)
        if member is None:
            raise NotFoundError("会员档案不存在")
        card = None
        duration = None
        visit = None
        booking = None
        course_session = None
        if source_kind == "booking":
            # find_lock_targets 只读预约行的归属与课次编号；这两列没有更新路径，
            # 不受等锁期间的并发提交影响，资格判断全部走下面的锁定读。
            targets = BookingRepository(session).find_lock_targets(source_id)
            if targets is None:
                raise NotFoundError("预约不存在")
            course_session = SessionRepository(session).lock(targets[1])
            booking = BookingRepository(session).lock(source_id)
            if booking is None or booking.member_id != member_id:
                raise NotFoundError("预约不存在")
            if course_session is None:  # 外键保证课次存在，防御持久化完整性错误
                raise StorageError("预约关联的课次不存在")
        else:
            cards = GymCardRepository(session)
            card, duration, visit = self._lock_card_source(cards, source_kind, source_id, member)

        # 全部业务行锁取得后生成一次当前时刻，贯穿入场时刻与业务日期（合同 12.3.7 步骤 4）。
        now_utc = datetime.now(timezone.utc)
        business_date = now_utc.astimezone(self._timezone).date()
        first = entries.lock_for_day(member_id, business_date)

        # 锁定复核幂等：命中说明等锁期间有并发胜者提交，只重建结果并结束事务，
        # 不再取其他业务锁（合同 12.4.2）。先核对、再锁胜者的入场行：两个前台
        # 用了同一请求编号时，后到的一方核对不符会被拒绝，不去锁胜者的入场行，
        # 别人正持有这把锁时不白等。胜者的入场行可能在等锁期间才提交，快照内
        # 不可见，核对通过后按主键锁定读取；摘要一致说明来源就是本次所选卡，
        # visit 分支直接用上面锁定读取得的次卡行。
        record = operations.get_by_request_for_update(canonical_request_id)
        if record is not None:
            self._check_replay_record(record, current, payload_hash)
            entry = entries.lock(record.result_id)
            if entry is None:
                raise StorageError("原请求的入场记录不存在，无法重放结果")
            return self._to_view(
                session, entry,
                visit_card=visit if source_kind == "visit_gym_card" else None,
            )

        same_day_visit_reuse = (
            first is not None
            and source_kind == "visit_gym_card"
            and first.source_kind == "visit_gym_card"
            and first.visit_gym_card_id == source_id
        )
        self._validate_source_eligibility(
            source_kind=source_kind, card=card, duration=duration, visit=visit,
            member=member, booking=booking, course_session=course_session,
            business_date=business_date, same_day_visit_reuse=same_day_visit_reuse,
        )
        if first is not None:
            # 当天已有记录：不改变首次来源、不再扣次，为本次请求建指向首次记录的
            # 操作记录并返回首次视图（合同 12.3.7 步骤 6）。
            operations.create(
                request_id=canonical_request_id, actor_id=current.account_id,
                operation="register_entry", payload_hash=payload_hash, result_id=first.id,
            )
            # first 用的正是本次所选次卡时直接用锁定行；用了别的次卡时不取它的行锁
            # （先取入场行锁再锁卡会违反全局锁序），剩余次数按普通读的当前值返回。
            visit_for_view = visit if same_day_visit_reuse else None
            return self._to_view(session, first, visit_card=visit_for_view)

        visit_card = None
        if source_kind == "visit_gym_card":
            # 首次次卡入场原子扣 1：条件更新只在 remaining_entries > 0 时扣减，
            # 余额不足由仓储抛 GymCardNotEligible；扣减后的行用于组装返回视图。
            visit_card = cards.decrement_visit_entry(source_id)
        entry = entries.create(
            member_id=member_id,
            source_kind=source_kind,
            duration_gym_card_id=source_id if source_kind == "duration_gym_card" else None,
            visit_gym_card_id=source_id if source_kind == "visit_gym_card" else None,
            booking_id=source_id if source_kind == "booking" else None,
            business_date=business_date,
            entered_at=now_utc,
            operator_id=current.account_id,
        )
        operations.create(
            request_id=canonical_request_id, actor_id=current.account_id,
            operation="register_entry", payload_hash=payload_hash, result_id=entry.id,
        )
        return self._to_view(session, entry, visit_card=visit_card)

    def get_entry_by_request(
        self, session: Session, actor: Actor, request_id: str
    ) -> EntryView:
        """输入原 register_entry 请求编号，原操作者核实当前 EntryView。

        只允许原操作者核实（合同 13.5.2，不设管理员例外）；请求编号不存在或
        属于其他操作者时返回同一句「没有对应的入场结果」，不泄露存在性；
        属于当前操作者、但对应其他操作的请求编号抛 ConflictError。查询保持
        业务数据，不写任何行，不把核实当成新入场。

        异常：InvalidInputError、AuthenticationError、NotFoundError、
        ConflictError、StorageError。
        """
        current = self._auth.verify_actor(session, actor)
        canonical_request_id = normalize_request_id(request_id)
        record = OperationRepository(session).get_by_request(canonical_request_id)
        if record is None or record.actor_id != current.account_id:
            raise NotFoundError("该请求编号没有对应的入场结果")
        if record.operation != "register_entry":
            raise ConflictError("该请求编号对应其他操作")
        entry = GymEntryRepository(session).get(record.result_id)
        if entry is None:
            raise StorageError("原请求的入场记录不存在")
        return self._to_view(session, entry)

    def _lock_card_source(
        self,
        cards: GymCardRepository,
        source_kind: str,
        source_id: int,
        member: Member,
    ) -> tuple[GymCard, DurationGymCard | None, VisitGymCard | None]:
        """锁定卡来源的根行与类型子表，复核归属、种类与会员状态（合同 12.4.2 第 7 项）。

        归属不匹配按「健身房卡不存在」返回（合同 13.5.1、15.2.5），不泄露他人
        卡的存在；卡已确认归属本会员之后，种类不符才是资格问题，抛
        GymCardNotEligible。卡两路要求会员档案处于 active，归档会员不能使用
        健身房卡入场（合同 13.5.1）；预约路不在此时检查，由预约来源校验按
        状态集合放行。只锁与种类匹配的子表。

        返回：(卡根行, 期限卡子表或 None, 次卡子表或 None)。
        """
        if member.status != "active":
            raise InvalidState("会员已归档，不能使用健身房卡入场")
        card = cards.lock(source_id)
        if card is None or card.member_id != member.id:
            raise NotFoundError("健身房卡不存在")
        expected_kind = "duration" if source_kind == "duration_gym_card" else "visit"
        if card.kind != expected_kind:
            raise GymCardNotEligible("健身房卡种类与所选来源不符")
        if expected_kind == "duration":
            duration = cards.lock_duration(source_id)
            if duration is None:  # 根行 kind 与子表行由约束保证成对，防御持久化完整性错误
                raise GymCardNotEligible("健身房卡种类与所选来源不符")
            return card, duration, None
        visit = cards.lock_visit(source_id)
        if visit is None:  # 同上：根行 kind 为 visit 时子表行必存在
            raise GymCardNotEligible("健身房卡种类与所选来源不符")
        return card, None, visit

    def _validate_source_eligibility(
        self, *,
        source_kind: str,
        card: GymCard | None,
        duration: DurationGymCard | None,
        visit: VisitGymCard | None,
        member: Member,
        booking: Booking | None,
        course_session,
        business_date: date,
        same_day_visit_reuse: bool,
    ) -> None:
        """登记与同日复用共用的来源资格校验，全部取锁定读的返回值判断。

        期限卡要求卡未作废且登记日期在有效期内（左闭右开）；次卡要求卡未作废
        且余额大于 0，仅同日复用首次入场所用的同一张次卡时豁免（余额已被首次
        入场扣至 0，合同 12.3.7 步骤 6）；预约按合同 12.3.7 预约来源校验。
        此方法只做判断，不改任何数据。
        """
        if source_kind == "booking":
            self._validate_booking_source(member, booking, course_session, business_date)
            return
        if card.status != "active":
            raise GymCardNotEligible("健身房卡已作废")
        if source_kind == "duration_gym_card":
            if not (duration.valid_from <= business_date < duration.valid_until):
                raise GymCardNotEligible("健身房卡不在有效期内")
            return
        if not same_day_visit_reuse and visit.remaining_entries <= 0:
            raise GymCardNotEligible("次卡余额不足")

    def _validate_booking_source(
        self,
        member: Member,
        booking: Booking,
        course_session,
        business_date: date,
    ) -> None:
        """预约来源校验（合同 12.3.7 预约来源校验），全部基于锁定当前读。

        会员 active 时预约状态允许 reserved/checked_in/completed；已归档只允许
        reserved/checked_in（合同 13.5.1）——「归档前已存在」由归档会员不能创建
        新预约间接保证，不做时间戳比较。课次要求未取消，且课次的门店日期就是
        登记当天（该业务日期全天可登记，不设小时级窗口）。不扣课节、不读写课包。
        """
        allowed_statuses = (
            ("reserved", "checked_in", "completed")
            if member.status == "active"
            else ("reserved", "checked_in")
        )
        if booking.status not in allowed_statuses:
            raise BookingEntryNotEligible("预约状态不允许作为入场来源")
        if course_session.status not in ("scheduled", "completed"):
            raise BookingEntryNotEligible("预约课次已取消")
        if course_session.starts_at.astimezone(self._timezone).date() != business_date:
            raise BookingEntryNotEligible("预约课次不在今天")

    def _check_replay_record(
        self,
        record: OperationRecord,
        current: Actor,
        payload_hash: str,
    ) -> None:
        """核对已存在的请求记录（合同 12.7.2）；只做判断，不读取入场行。

        操作类型、操作者或内容摘要任一不符都按「已用于其他内容」拒绝。
        核对先于读取入场行进行：锁定复核命中的记录与本次请求不符时，本次
        登记将被拒绝，不去锁胜者的入场行，别人正持有这把锁时不白等。
        记录可见但其指向的入场行缺失属于持久化完整性错误，由调用方在
        核对通过后读取入场行时抛 StorageError。
        """
        if (
            record.operation != "register_entry"
            or record.actor_id != current.account_id
            or record.payload_hash != payload_hash
        ):
            raise ConflictError("该请求编号已用于其他内容，请使用新的请求编号")

    def _to_view(
        self, session: Session, entry: GymEntry,
        visit_card: VisitGymCard | None = None,
    ) -> EntryView:
        """把入场记录组装为 EntryView；authorized_at 取首次入场的时刻。

        visit 分支优先用调用方传入的次卡行：首次路径用 decrement_visit_entry
        刚扣减后的行，锁定复核命中与同日复用传入锁定读取得的行；未传时
        （预查回放与只读查询，数据在快照建立前已提交）按普通读的当前值返回。
        次卡聚合或子表缺失抛 StorageError。
        """
        common = {
            "entry_id": entry.id,
            "member_id": entry.member_id,
            "business_date": entry.business_date,
            "authorized_at": entry.entered_at,
        }
        if entry.source_kind == "duration_gym_card":
            authorization = DurationGymCardEntryAuthorization(
                kind="duration_gym_card", gym_card_id=entry.duration_gym_card_id, **common,
            )
        elif entry.source_kind == "visit_gym_card":
            visit = visit_card
            if visit is None:
                aggregate = GymCardRepository(session).get(entry.visit_gym_card_id)
                if aggregate is None or aggregate.visit is None:
                    raise StorageError("入场记录关联的次卡不存在")
                visit = aggregate.visit
            authorization = VisitGymCardEntryAuthorization(
                kind="visit_gym_card", gym_card_id=entry.visit_gym_card_id,
                remaining_entries=visit.remaining_entries, **common,
            )
        elif entry.source_kind == "booking":
            authorization = BookingEntryAuthorization(
                kind="booking", booking_id=entry.booking_id, **common,
            )
        else:  # pragma: no cover - 表 CHECK 限制三种来源，防御持久化完整性错误
            raise StorageError("入场记录来源类型无效")
        return EntryView(
            id=entry.id, member_id=entry.member_id, authorization=authorization,
            business_date=entry.business_date, entered_at=entry.entered_at,
            operator_id=entry.operator_id,
        )
