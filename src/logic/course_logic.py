"""课程用例入口：教练、课程模板与场地的增改查启停及课次只读查询。

Logic 负责创建与关闭 Session、决定事务边界，并在提交成功后写操作日志。
权限与业务规则在服务内校验；本层不直接操作 SQL。
本单元写操作不带 request_id（操作记录表只覆盖九个幂等操作名），
修改与启停把 record_id 传入事务供提交结果未知时核实；
创建在提交结果未知时把服务返回的新记录编号回填到异常。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from sqlalchemy.exc import OperationalError, SQLAlchemyError

from src.db.connection import transaction
from src.errors import OutcomeUnknownError, StorageError
from src.logging import Operation
from src.logging.events import log_success

if TYPE_CHECKING:
    from sqlalchemy.orm import Session
    from src.models.contracts import (
        Actor,
        CoachInput,
        CoachView,
        CourseInput,
        CourseView,
        NamedQuery,
        Page,
        RoomInput,
        RoomView,
        SessionInput,
        SessionQuery,
        SessionView,
    )
    from src.services.coach_service import CoachService
    from src.services.course_service import CourseService
    from src.services.room_service import RoomService


class CourseLogic:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        coach_service: CoachService,
        course_service: CourseService,
        room_service: RoomService,
    ) -> None:
        self._session_factory = session_factory
        self._coach_service = coach_service
        self._course_service = course_service
        self._room_service = room_service

    # ===== 教练 =====
    def create_coach(self, actor: Actor, data: CoachInput) -> CoachView:
        """创建教练档案；提交成功后记录教练建档日志。"""
        result = None
        retry_deadlock = True
        while True:
            try:
                with self._session_factory() as session, transaction(session):
                    result = self._coach_service.create_coach(session, actor, data)
                break
            except OutcomeUnknownError as exc:
                # 新记录编号在服务返回后才知道，无法先传给事务；回填到异常供核实。
                if result is not None:
                    exc.record_id = result.id
                raise
            except SQLAlchemyError as exc:
                # MySQL 1213 表示事务已回滚，可用新会话重试一次。
                if not (retry_deadlock and isinstance(exc, OperationalError)
                        and exc.orig.args and exc.orig.args[0] == 1213):
                    raise StorageError("保存教练档案失败") from exc
                retry_deadlock = False
        log_success(Operation.COACH_CREATE.value, actor_id=actor.account_id, result_id=result.id)
        return result

    def update_coach(self, actor: Actor, coach_id: int, data: CoachInput) -> CoachView:
        """修改教练资料；提交成功后记录教练修改日志。"""
        result = None
        retry_deadlock = True
        while True:
            try:
                with self._session_factory() as session, transaction(session, record_id=coach_id):
                    result = self._coach_service.update_coach(session, actor, coach_id, data)
                break
            except OutcomeUnknownError:
                raise
            except SQLAlchemyError as exc:
                if not (retry_deadlock and isinstance(exc, OperationalError)
                        and exc.orig.args and exc.orig.args[0] == 1213):
                    raise StorageError("保存教练档案失败") from exc
                retry_deadlock = False
        log_success(Operation.COACH_UPDATE.value, actor_id=actor.account_id, result_id=result.id)
        return result

    def get_coach(self, actor: Actor, coach_id: int) -> CoachView:
        """读取教练详情；只读短事务。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._coach_service.get_coach(session, actor, coach_id)
        except SQLAlchemyError as exc:
            raise StorageError("查询教练档案失败") from exc

    def list_coaches(self, actor: Actor, query: NamedQuery) -> Page[CoachView]:
        """分页查询教练；只读短事务，计数与当前页在同一快照内完成。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._coach_service.list_coaches(session, actor, query)
        except SQLAlchemyError as exc:
            raise StorageError("查询教练列表失败") from exc

    def set_coach_active(self, actor: Actor, coach_id: int, is_active: bool) -> CoachView:
        """停用或恢复教练；提交成功后按方向记录启用或停用日志。"""
        result = None
        retry_deadlock = True
        while True:
            try:
                with self._session_factory() as session, transaction(session, record_id=coach_id):
                    result = self._coach_service.set_coach_active(session, actor, coach_id, is_active)
                break
            except OutcomeUnknownError:
                raise
            except SQLAlchemyError as exc:
                if not (retry_deadlock and isinstance(exc, OperationalError)
                        and exc.orig.args and exc.orig.args[0] == 1213):
                    raise StorageError("保存教练档案失败") from exc
                retry_deadlock = False
        operation = Operation.COACH_ACTIVATE if is_active else Operation.COACH_DEACTIVATE
        log_success(operation.value, actor_id=actor.account_id, result_id=result.id)
        return result

    # ===== 课程模板 =====
    def create_course(self, actor: Actor, data: CourseInput) -> CourseView:
        """创建课程模板；提交成功后记录模板创建日志。"""
        result = None
        retry_deadlock = True
        while True:
            try:
                with self._session_factory() as session, transaction(session):
                    result = self._course_service.create_course(session, actor, data)
                break
            except OutcomeUnknownError as exc:
                # 新记录编号在服务返回后才知道，无法先传给事务；回填到异常供核实。
                if result is not None:
                    exc.record_id = result.id
                raise
            except SQLAlchemyError as exc:
                if not (retry_deadlock and isinstance(exc, OperationalError)
                        and exc.orig.args and exc.orig.args[0] == 1213):
                    raise StorageError("保存课程模板失败") from exc
                retry_deadlock = False
        log_success(Operation.COURSE_CREATE.value, actor_id=actor.account_id, result_id=result.id)
        return result

    def update_course(self, actor: Actor, course_id: int, data: CourseInput) -> CourseView:
        """修改课程模板；提交成功后记录模板修改日志。"""
        result = None
        retry_deadlock = True
        while True:
            try:
                with self._session_factory() as session, transaction(session, record_id=course_id):
                    result = self._course_service.update_course(session, actor, course_id, data)
                break
            except OutcomeUnknownError:
                raise
            except SQLAlchemyError as exc:
                if not (retry_deadlock and isinstance(exc, OperationalError)
                        and exc.orig.args and exc.orig.args[0] == 1213):
                    raise StorageError("保存课程模板失败") from exc
                retry_deadlock = False
        log_success(Operation.COURSE_UPDATE.value, actor_id=actor.account_id, result_id=result.id)
        return result

    def get_course(self, actor: Actor, course_id: int) -> CourseView:
        """读取课程模板详情；只读短事务。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._course_service.get_course(session, actor, course_id)
        except SQLAlchemyError as exc:
            raise StorageError("查询课程模板失败") from exc

    def list_courses(self, actor: Actor, query: NamedQuery) -> Page[CourseView]:
        """分页查询课程模板；只读短事务。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._course_service.list_courses(session, actor, query)
        except SQLAlchemyError as exc:
            raise StorageError("查询课程模板列表失败") from exc

    def set_course_active(self, actor: Actor, course_id: int, is_active: bool) -> CourseView:
        """归档或恢复课程模板；提交成功后按方向记录日志。"""
        result = None
        retry_deadlock = True
        while True:
            try:
                with self._session_factory() as session, transaction(session, record_id=course_id):
                    result = self._course_service.set_course_active(session, actor, course_id, is_active)
                break
            except OutcomeUnknownError:
                raise
            except SQLAlchemyError as exc:
                if not (retry_deadlock and isinstance(exc, OperationalError)
                        and exc.orig.args and exc.orig.args[0] == 1213):
                    raise StorageError("保存课程模板失败") from exc
                retry_deadlock = False
        operation = Operation.COURSE_ACTIVATE if is_active else Operation.COURSE_DEACTIVATE
        log_success(operation.value, actor_id=actor.account_id, result_id=result.id)
        return result

    # ===== 课次 =====
    def create_session(self, actor: Actor, data: SessionInput, request_id: str) -> SessionView:
        """创建课次；由后续单元实现。"""
        raise NotImplementedError("CourseLogic.create_session 尚未实现")

    def get_session(self, actor: Actor, session_id: int) -> SessionView:
        """读取课次详情；只读短事务。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._course_service.get_session(session, actor, session_id)
        except SQLAlchemyError as exc:
            raise StorageError("查询课次失败") from exc

    def list_sessions(self, actor: Actor, query: SessionQuery) -> Page[SessionView]:
        """分页查询课表；只读短事务，角色范围在 SQL 计数与分页前应用。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._course_service.list_sessions(session, actor, query)
        except SQLAlchemyError as exc:
            raise StorageError("查询课表失败") from exc

    def get_session_by_request(self, actor: Actor, request_id: str) -> SessionView:
        """按请求编号核实课次；由后续单元实现。"""
        raise NotImplementedError("CourseLogic.get_session_by_request 尚未实现")

    def complete_session(self, actor: Actor, session_id: int) -> SessionView:
        """结束课次；由后续单元实现。"""
        raise NotImplementedError("CourseLogic.complete_session 尚未实现")

    # ===== 场地 =====
    def create_room(self, actor: Actor, data: RoomInput) -> RoomView:
        """新增场地；提交成功后记录场地创建日志。"""
        result = None
        retry_deadlock = True
        while True:
            try:
                with self._session_factory() as session, transaction(session):
                    result = self._room_service.create_room(session, actor, data)
                break
            except OutcomeUnknownError as exc:
                # 新记录编号在服务返回后才知道，无法先传给事务；回填到异常供核实。
                if result is not None:
                    exc.record_id = result.id
                raise
            except SQLAlchemyError as exc:
                if not (retry_deadlock and isinstance(exc, OperationalError)
                        and exc.orig.args and exc.orig.args[0] == 1213):
                    raise StorageError("保存场地失败") from exc
                retry_deadlock = False
        log_success(Operation.ROOM_CREATE.value, actor_id=actor.account_id, result_id=result.id)
        return result

    def update_room(self, actor: Actor, room_id: int, data: RoomInput) -> RoomView:
        """修改场地资料；提交成功后记录场地修改日志。"""
        result = None
        retry_deadlock = True
        while True:
            try:
                with self._session_factory() as session, transaction(session, record_id=room_id):
                    result = self._room_service.update_room(session, actor, room_id, data)
                break
            except OutcomeUnknownError:
                raise
            except SQLAlchemyError as exc:
                if not (retry_deadlock and isinstance(exc, OperationalError)
                        and exc.orig.args and exc.orig.args[0] == 1213):
                    raise StorageError("保存场地失败") from exc
                retry_deadlock = False
        log_success(Operation.ROOM_UPDATE.value, actor_id=actor.account_id, result_id=result.id)
        return result

    def get_room(self, actor: Actor, room_id: int) -> RoomView:
        """读取场地详情；只读短事务。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._room_service.get_room(session, actor, room_id)
        except SQLAlchemyError as exc:
            raise StorageError("查询场地失败") from exc

    def list_rooms(self, actor: Actor, query: NamedQuery) -> Page[RoomView]:
        """分页查询场地；只读短事务。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._room_service.list_rooms(session, actor, query)
        except SQLAlchemyError as exc:
            raise StorageError("查询场地列表失败") from exc

    def set_room_active(self, actor: Actor, room_id: int, is_active: bool) -> RoomView:
        """停用或恢复场地；提交成功后按方向记录日志。"""
        result = None
        retry_deadlock = True
        while True:
            try:
                with self._session_factory() as session, transaction(session, record_id=room_id):
                    result = self._room_service.set_room_active(session, actor, room_id, is_active)
                break
            except OutcomeUnknownError:
                raise
            except SQLAlchemyError as exc:
                if not (retry_deadlock and isinstance(exc, OperationalError)
                        and exc.orig.args and exc.orig.args[0] == 1213):
                    raise StorageError("保存场地失败") from exc
                retry_deadlock = False
        operation = Operation.ROOM_ACTIVATE if is_active else Operation.ROOM_DEACTIVATE
        log_success(operation.value, actor_id=actor.account_id, result_id=result.id)
        return result
