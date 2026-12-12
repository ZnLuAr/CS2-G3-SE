"""门禁入场路由：登记入场、查询当日记录与按请求编号核实。

按合同 17.4 的 `/entries` 路由族与 17.5 的核实路由组织；权限、来源资格
校验、幂等与同日唯一由 Service 与 Logic 完成，本层只做类型、格式与
编号范围的校验。`by-request` 固定段声明在 `today` 之前，沿本目录惯例。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from src.logic import LogicBundle
from src.models.contracts import (
    Actor,
    BookingEntrySourceInput,
    DurationGymCardEntrySourceInput,
    EntryInput,
    VisitGymCardEntrySourceInput,
)
from src.web.deps import get_current_actor, get_logic_bundle
from src.web.schemas import (
    REQUEST_ID_PATTERN,
    BusinessId,
    EntryRegisterRequest,
    EntryResponse,
)

router = APIRouter(prefix="/api/entries", tags=["entries"])


@router.post("", response_model=EntryResponse)
def register_entry(
    payload: EntryRegisterRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> EntryResponse:
    """登记入场：选择期限卡、次卡或当日预约作为来源；次卡扣次与操作记录同事务。

    允许角色：receptionist、admin（member 与 coach 403「只有前台和管理员可以
    登记入场」）。同一请求编号重放与同日同会员重复登记返回首次建立的记录
    （合同 12.7）。来源资格拒绝 409：GymCardNotEligible（「健身房卡种类与
    所选来源不符」「健身房卡已作废」「健身房卡不在有效期内」「次卡余额不足」）、
    BookingEntryNotEligible（「预约状态不允许作为入场来源」「预约课次已取消」
    「预约课次不在今天」）、InvalidState（「会员已归档，不能使用健身房卡入场」）。
    会员档案、健身卡或预约不存在（含不属于该会员，按不存在处理）404；同一
    请求编号已用于其他内容 409「该请求编号已用于其他内容，请使用新的请求
    编号」。提交结果未知时 503 verify，`recordId` 为已建立的入场记录编号，
    核实入口是 `GET /api/entries/by-request/{request_id}`。
    """
    source = payload.source
    if source.kind == "duration_gym_card":
        source_input = DurationGymCardEntrySourceInput(
            kind="duration_gym_card", gym_card_id=int(source.gym_card_id),
        )
    elif source.kind == "visit_gym_card":
        source_input = VisitGymCardEntrySourceInput(
            kind="visit_gym_card", gym_card_id=int(source.gym_card_id),
        )
    else:
        source_input = BookingEntrySourceInput(
            kind="booking", booking_id=int(source.booking_id),
        )
    view = logic.access.register_entry(
        actor,
        EntryInput(member_id=int(payload.member_id), source=source_input),
        payload.request_id,
    )
    return EntryResponse.from_view(view)


@router.get("/by-request/{request_id}", response_model=EntryResponse)
def get_entry_by_request(
    request_id: Annotated[str, Path(pattern=REQUEST_ID_PATTERN)],
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> EntryResponse:
    """按请求编号核实入场登记结果。允许角色：发起那次登记的原操作者
    （不设管理员例外；其他账号与编号不存在同样 404「该请求编号没有对应的
    入场结果」，不泄露存在性）。编号对应其他操作 409「该请求编号对应其他
    操作」。"""
    return EntryResponse.from_view(logic.access.get_entry_by_request(actor, request_id))


@router.get("/today", response_model=EntryResponse)
def get_today_entry(
    member_id: Annotated[BusinessId, Query(alias="memberId")],
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> EntryResponse:
    """查询某会员今日（门店时区）的入场记录。允许角色：member（仅本人，
    查他人与档案不存在一样 404「会员档案不存在」）、receptionist、admin
    （coach 403「教练不能查询门禁记录」）。今日无记录 404「该会员今日尚无
    入场记录」。"""
    return EntryResponse.from_view(logic.access.get_today_entry(actor, int(member_id)))
