"""场地服务：新增、修改、查询与启停的输入校验、身份复核与数据授权。

权限在服务层校验；写操作不提交：数据变更由调用方 Logic 在本次事务中提交或回滚。
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from src.db.course_repo import RoomRepository, SessionRepository
from src.errors import InvalidInputError, InvalidState, NotFoundError, PermissionDenied
from src.models.contracts import Actor, NamedQuery, Page, PageRequest, RoomInput, RoomView
from src.services.auth_service import AuthService
from src.services.validation import require_positive_id

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


class RoomService:
    """场地管理服务。

    actor 来自可信登录会话，每个方法先复核身份再检查权限与数据范围。
    """

    def __init__(self, auth: AuthService) -> None:
        """接收共用身份校验服务。"""
        self._auth = auth

    def create_room(self, session: Session, actor: Actor, data: RoomInput) -> RoomView:
        """管理员输入场地名称与可空位置，创建后返回 RoomView。

        权限：管理员。异常：PermissionDenied；InvalidInputError 输入不合法。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role != "admin":
            raise PermissionDenied("只有管理员可以维护场地")
        normalized = _normalize_room_input(data)
        return RoomRepository(session).create(normalized)

    def update_room(self, session: Session, actor: Actor, room_id: int, data: RoomInput) -> RoomView:
        """管理员输入编号与完整名称、位置，锁内更新后返回 RoomView。

        先校验输入再锁定场地：校验失败不触达仓储、无写入，原值不变。
        只更新名称与位置，已有课次保留排期。
        异常：PermissionDenied、InvalidInputError、NotFoundError。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role != "admin":
            raise PermissionDenied("只有管理员可以维护场地")
        target_id = require_positive_id(room_id, "场地编号")
        normalized = _normalize_room_input(data)

        repository = RoomRepository(session)
        if repository.lock(target_id) is None:
            raise NotFoundError("场地不存在")
        return repository.update(target_id, normalized)

    def get_room(self, session: Session, actor: Actor, room_id: int) -> RoomView:
        """输入场地编号，返回 RoomView。不修改数据。

        管理员可查全部，允许浏览课次的其他角色限启用场地；
        停用场地对非管理员返回与不存在相同的错误，隐藏存在性。
        异常：InvalidInputError 编号不合法；NotFoundError 不存在或不可见。
        """
        current = self._auth.verify_actor(session, actor)
        target_id = require_positive_id(room_id, "场地编号")
        view = RoomRepository(session).get(target_id)
        if view is None or (current.role != "admin" and not view.is_active):
            raise NotFoundError("场地不存在")
        return view

    def list_rooms(self, session: Session, actor: Actor, query: NamedQuery) -> Page[RoomView]:
        """输入名称、启用与分页条件，返回按 id 升序的 Page[RoomView]。不修改数据。

        管理员可查全部，其他允许角色限启用场地：非管理员时把启用筛选强制为 True。
        异常：InvalidInputError 查询条件不合法。
        """
        current = self._auth.verify_actor(session, actor)
        paging = _normalize_paging(query)
        keyword = _normalize_keyword(query)
        if query.is_active is not None and type(query.is_active) is not bool:
            raise InvalidInputError("启用筛选不合法")
        is_active = True if current.role != "admin" else query.is_active
        scoped = NamedQuery(keyword=keyword, is_active=is_active, paging=paging)
        return RoomRepository(session).list(scoped)

    def set_room_active(self, session: Session, actor: Actor, room_id: int, is_active: bool) -> RoomView:
        """管理员输入场地编号与布尔状态，锁内复核后返回 RoomView。

        先锁定场地行，再以锁定当前读检查 scheduled 课次：场地仍被未结束课次
        使用时抛 InvalidState 并回滚；同目标状态重复启停直接以锁定行构造
        View 返回，不写数据也不检查课次。恢复（is_active=True）不做课次检查。
        停用只改启用状态，历史课次保留且课次查询不过滤场地启用状态。
        异常：PermissionDenied、InvalidInputError、NotFoundError、InvalidState。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role != "admin":
            raise PermissionDenied("只有管理员可以停用或恢复场地")
        target_id = require_positive_id(room_id, "场地编号")
        if type(is_active) is not bool:
            raise InvalidInputError("目标状态不合法")

        repository = RoomRepository(session)
        room = repository.lock(target_id)
        if room is None:
            raise NotFoundError("场地不存在")
        if room.is_active == is_active:
            # 一致性读沿用事务先前快照可能返回旧状态，锁定行才是本次观察到的事实。
            return RoomView(
                id=room.id, name=room.name, location=room.location,
                is_active=room.is_active, created_at=room.created_at,
                updated_at=room.updated_at,
            )
        if not is_active and SessionRepository(session).has_scheduled_for_room(target_id):
            raise InvalidState("该场地仍有未结束课次，不能停用")
        return repository.set_active(target_id, is_active)


def _normalize_room_input(data: RoomInput) -> RoomInput:
    """校验场地输入：名称 1～100 字，位置为 None 或去空白后 1～200 字。

    位置去空白后为空按 None 处理（清空位置是合法提交）。
    """
    if not isinstance(data, RoomInput):
        raise InvalidInputError("场地资料格式不正确")
    name = data.name.strip() if isinstance(data.name, str) else ""
    if not 1 <= len(name) <= 100:
        raise InvalidInputError("场地名称须为 1 至 100 字")

    location: str | None
    if data.location is None:
        location = None
    elif not isinstance(data.location, str):
        raise InvalidInputError("场地位置须为空或 1 至 200 字")
    else:
        stripped = data.location.strip()
        if stripped == "":
            location = None
        elif 1 <= len(stripped) <= 200:
            location = stripped
        else:
            raise InvalidInputError("场地位置须为空或 1 至 200 字")
    return replace(data, name=name, location=location)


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
