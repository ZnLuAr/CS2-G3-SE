"""教练服务：建档、修改、查询与启停的输入校验、身份复核与数据授权。

权限在服务层校验：调用方传入的 actor 先经 AuthService.verify_actor 在当前事务内复核。
写操作不提交：数据变更由调用方 Logic 在本次事务中提交或回滚。
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from src.db.course_repo import CoachRepository, SessionRepository
from src.errors import InvalidInputError, InvalidState, NotFoundError, PermissionDenied
from src.models.contracts import Actor, CoachInput, CoachView, NamedQuery, Page, PageRequest
from src.services.auth_service import AuthService
from src.services.validation import require_positive_id

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


class CoachService:
    """教练档案服务。

    actor 来自可信登录会话，每个方法先复核身份再检查权限与数据范围。
    """

    def __init__(self, auth: AuthService) -> None:
        """接收共用身份校验服务。"""
        self._auth = auth

    def create_coach(self, session: Session, actor: Actor, data: CoachInput) -> CoachView:
        """管理员输入姓名与可空电话，创建档案并返回 CoachView。

        权限：管理员。账号关联通过身份服务完成，本方法不建账号。
        异常：PermissionDenied 角色不允许；InvalidInputError 输入不合法。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role != "admin":
            raise PermissionDenied("只有管理员可以维护教练档案")
        normalized = _normalize_coach_input(data)
        return CoachRepository(session).create(normalized)

    def update_coach(self, session: Session, actor: Actor, coach_id: int, data: CoachInput) -> CoachView:
        """管理员输入编号与完整姓名、电话，在档案锁内更新后返回 CoachView。

        先校验输入再锁定档案：校验失败不触达仓储、无写入，原值不变。
        只更新姓名与电话，不修改账号角色与已排课时间。
        异常：PermissionDenied、InvalidInputError、NotFoundError。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role != "admin":
            raise PermissionDenied("只有管理员可以维护教练档案")
        target_id = require_positive_id(coach_id, "教练编号")
        normalized = _normalize_coach_input(data)

        repository = CoachRepository(session)
        if repository.lock(target_id) is None:
            raise NotFoundError("教练不存在")
        return repository.update(target_id, normalized)

    def get_coach(self, session: Session, actor: Actor, coach_id: int) -> CoachView:
        """输入教练编号，返回 CoachView。不修改数据。

        管理员可查全部，允许浏览课次的其他角色只查启用教练；
        停用教练对非管理员返回与不存在相同的错误，隐藏存在性。
        异常：InvalidInputError 编号不合法；NotFoundError 不存在或不可见。
        """
        current = self._auth.verify_actor(session, actor)
        target_id = require_positive_id(coach_id, "教练编号")
        view = CoachRepository(session).get(target_id)
        if view is None or (current.role != "admin" and not view.is_active):
            raise NotFoundError("教练不存在")
        return view

    def list_coaches(self, session: Session, actor: Actor, query: NamedQuery) -> Page[CoachView]:
        """输入姓名、启用与分页条件，返回按 id 升序的 Page[CoachView]。不修改数据。

        管理员可查全部，其他允许角色限启用教练：非管理员时把启用筛选强制为 True。
        异常：InvalidInputError 查询条件不合法。
        """
        current = self._auth.verify_actor(session, actor)
        paging = _normalize_paging(query)
        keyword = _normalize_keyword(query)
        if query.is_active is not None and type(query.is_active) is not bool:
            raise InvalidInputError("启用筛选不合法")
        is_active = True if current.role != "admin" else query.is_active
        scoped = NamedQuery(keyword=keyword, is_active=is_active, paging=paging)
        return CoachRepository(session).list(scoped)

    def set_coach_active(self, session: Session, actor: Actor, coach_id: int, is_active: bool) -> CoachView:
        """管理员输入教练编号与布尔状态，锁内复核后返回 CoachView。

        先锁定教练行，再以锁定当前读检查 scheduled 课次：停用教练仍被未结束
        课次使用时抛 InvalidState 并回滚；同目标状态重复启停直接以锁定行构造
        View 返回，不写数据也不检查课次。恢复（is_active=True）不做课次检查。
        停用只改启用状态，历史课次与快照保留。
        异常：PermissionDenied、InvalidInputError、NotFoundError、InvalidState。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role != "admin":
            raise PermissionDenied("只有管理员可以停用或恢复教练")
        target_id = require_positive_id(coach_id, "教练编号")
        if type(is_active) is not bool:
            raise InvalidInputError("目标状态不合法")

        repository = CoachRepository(session)
        coach = repository.lock(target_id)
        if coach is None:
            raise NotFoundError("教练不存在")
        if coach.is_active == is_active:
            # 一致性读沿用事务先前快照可能返回旧状态，锁定行才是本次观察到的事实。
            return CoachView(
                id=coach.id, name=coach.name, phone=coach.phone,
                is_active=coach.is_active, created_at=coach.created_at,
                updated_at=coach.updated_at,
            )
        if not is_active and SessionRepository(session).has_scheduled_for_coach(target_id):
            raise InvalidState("该教练仍有未结束课次，不能停用")
        return repository.set_active(target_id, is_active)


def _normalize_coach_input(data: CoachInput) -> CoachInput:
    """校验教练输入：姓名 1～100 字，电话为 None 或去空白后 1～32 字。

    电话去空白后为空按 None 处理（清空联系方式是合法提交）。
    """
    if not isinstance(data, CoachInput):
        raise InvalidInputError("教练资料格式不正确")
    name = data.name.strip() if isinstance(data.name, str) else ""
    if not 1 <= len(name) <= 100:
        raise InvalidInputError("教练姓名须为 1 至 100 字")

    phone: str | None
    if data.phone is None:
        phone = None
    elif not isinstance(data.phone, str):
        raise InvalidInputError("教练电话须为空或 1 至 32 字")
    else:
        stripped = data.phone.strip()
        if stripped == "":
            phone = None
        elif 1 <= len(stripped) <= 32:
            phone = stripped
        else:
            raise InvalidInputError("教练电话须为空或 1 至 32 字")
    return replace(data, name=name, phone=phone)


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
