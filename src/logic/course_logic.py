"""课程用例入口：教练、课程模板与场地的增改查启停、排课与课次查询。

Logic 负责创建与关闭 Session、决定事务边界，并在提交成功后写操作日志。
权限与业务规则在服务内校验；本层不直接操作 SQL。
排课与教练建档带 request_id（create_session、create_coach 在操作记录表的幂等操作名内）；
课程模板与场地的写操作不带 request_id（操作记录表只覆盖十个幂等操作名），
修改与启停把 record_id 传入事务供提交结果未知时核实，
创建在提交结果未知时把服务返回的新记录编号回填到异常。取消课次由后续单元实现。
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Callable

from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError

from src.db.connection import transaction
from src.db.support import is_duplicate_key
from src.errors import InvalidInputError, OutcomeUnknownError, StorageError
from src.logging import Operation, Outcome, log_event
from src.logging.events import log_success, report_log_failure
from src.services.member_service import normalize_request_id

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
    def create_coach(self, actor: Actor, data: CoachInput, request_id: str) -> CoachView:
        """提交一次教练建档；并发同编号时回放已提交的胜者结果（合同 12.7.3）。

        请求编号的格式校验在开启会话前完成（合同 4.2）。同一 request_id 的两个
        事务都查不到旧记录时，operation_records 的唯一约束是最终防线：后到者写
        操作记录时抛 IntegrityError（MySQL 1062），本次事务连同教练行一起回滚，
        由本入口换一个新事务重试一次回放胜者结果；操作者或内容摘要不一致则抛
        ConflictError，仍冲突抛 StorageError。
        """
        canonical_request_id = normalize_request_id(request_id)
        try:
            return self._create_coach_once(actor, data, canonical_request_id)
        except IntegrityError:
            try:
                return self._create_coach_once(actor, data, canonical_request_id)
            except IntegrityError as exc:
                raise StorageError("同一请求编号并发提交，请按原编号核实结果") from exc

    def _create_coach_once(self, actor: Actor, data: CoachInput, request_id: str) -> CoachView:
        """在一个新事务里尝试教练建档；提交未知时附上请求编号供按编号核实。

        1213 死锁：教练建档没有业务行锁可取，两个并发建档事务都在操作记录表的
        唯一索引上留间隙锁、互挡插入时被 MySQL 以 1213 回滚其一。死锁事务已被
        数据库回滚，在原请求编号上重试一次（不换编号才能命中幂等记录），重试
        重走全部校验与复核。1213 的 OperationalError 必须在 SQLAlchemyError 之前
        单独拦截：它是后者的子类，先落宽分支会被直接转成 StorageError。
        """
        result = None
        retry_deadlock = True
        while True:
            try:
                with self._session_factory() as session:
                    try:
                        with transaction(session, request_id=request_id):
                            result = self._coach_service.create_coach(
                                session, actor, data, request_id)
                    except OutcomeUnknownError as exc:
                        if result is not None:
                            exc.record_id = result.id
                        raise
            except IntegrityError as exc:
                # 同一 request_id 的唯一约束冲突交给 create_coach 换新事务回放；
                # 其他完整性错误和其他数据库错误一样转成 StorageError。
                # 这样判断的前提是 coaches 表没有唯一键（只有自增主键）：事务里会落 1062 的
                # 只有 operation_records 的 uq_operation_request；将来给 coaches 加唯一键时，
                # 教练行上的重复键也会被当成请求编号冲突，要一并调整这里。
                if is_duplicate_key(exc):
                    raise
                raise StorageError("保存教练档案失败") from exc
            except OperationalError as exc:
                if not (retry_deadlock and exc.orig.args and exc.orig.args[0] == 1213):
                    raise StorageError("保存教练档案失败") from exc
                retry_deadlock = False
            except SQLAlchemyError as exc:
                raise StorageError("保存教练档案失败") from exc
            else:
                break
        _log_request_operation(Operation.COACH_CREATE, actor, result.id, request_id)
        return result

    def get_coach_by_request(self, actor: Actor, request_id: str) -> CoachView:
        """按请求编号核实教练建档结果；只读，使用短事务。请求编号在开启会话前校验格式。"""
        canonical_request_id = normalize_request_id(request_id)
        try:
            with self._session_factory() as session, transaction(session):
                return self._coach_service.get_coach_by_request(
                    session, actor, canonical_request_id)
        except SQLAlchemyError as exc:
            raise StorageError("查询教练档案失败") from exc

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
        """提交一次排课；并发同编号时回放已提交的胜者结果（合同 12.7.3）。

        请求编号的格式校验在开启会话前完成（合同 4.2）。同一 request_id 的两个
        事务都查不到旧记录时，operation_records 的唯一约束是最终防线：后到者写
        操作记录时抛 IntegrityError（MySQL 1062），本次事务连同课次行一起回滚，
        由本入口换一个新事务重试一次回放胜者结果；操作者或内容摘要不一致则抛
        ConflictError，仍冲突抛 StorageError。
        """
        canonical_request_id = normalize_request_id(request_id)
        try:
            return self._create_session_once(actor, data, canonical_request_id)
        except IntegrityError:
            try:
                return self._create_session_once(actor, data, canonical_request_id)
            except IntegrityError as exc:
                raise StorageError("同一请求编号并发提交，请按原编号核实结果") from exc

    def _create_session_once(self, actor: Actor, data: SessionInput, request_id: str) -> SessionView:
        """在一个新事务里尝试排课；提交未知时附上请求编号供按编号核实。

        1213 死锁：排课按合同 12.4.2 顺序锁模板、教练、场地三行再插课次，
        可能与并发排课或停用教练、场地形成等待环。死锁事务已被数据库回滚，
        在原请求编号上重试一次（不换编号才能命中幂等记录），重试重走全部
        校验与锁。1213 的 OperationalError 必须在 SQLAlchemyError 之前单独
        拦截：它是后者的子类，先落宽分支会被直接转成 StorageError。
        """
        result = None
        retry_deadlock = True
        while True:
            try:
                with self._session_factory() as session:
                    try:
                        with transaction(session, request_id=request_id):
                            result = self._course_service.create_session(
                                session, actor, data, request_id)
                    except OutcomeUnknownError as exc:
                        if result is not None:
                            exc.record_id = result.id
                        raise
            except IntegrityError as exc:
                # 同一 request_id 的唯一约束冲突交给 create_session 换新事务回放；
                # 其他完整性错误和其他数据库错误一样转成 StorageError。
                if is_duplicate_key(exc):
                    raise
                raise StorageError("排课失败") from exc
            except OperationalError as exc:
                if not (retry_deadlock and exc.orig.args and exc.orig.args[0] == 1213):
                    raise StorageError("排课失败") from exc
                retry_deadlock = False
            except SQLAlchemyError as exc:
                raise StorageError("排课失败") from exc
            else:
                break
        _log_request_operation(Operation.SESSION_CREATE, actor, result.id, request_id)
        return result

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
        """按请求编号核实课次结果；只读，使用短事务。请求编号在开启会话前校验格式。"""
        canonical_request_id = normalize_request_id(request_id)
        try:
            with self._session_factory() as session, transaction(session):
                return self._course_service.get_session_by_request(
                    session, actor, canonical_request_id)
        except SQLAlchemyError as exc:
            raise StorageError("查询课次失败") from exc

    def complete_session(self, actor: Actor, session_id: int) -> SessionView:
        """结束课次；提交成功后记录课次结束日志。

        结束课次不带请求编号：重复结束由服务内的状态复核返回当前 View，不写
        数据，也不经过操作记录表（合同 13.2.4）。record_id 传入事务供提交结果
        未知时按课次核实；1213 死锁在原参数上重试一次。
        """
        result = None
        retry_deadlock = True
        while True:
            try:
                with self._session_factory() as session, transaction(session, record_id=session_id):
                    result = self._course_service.complete_session(session, actor, session_id)
                break
            except OutcomeUnknownError:
                raise
            except SQLAlchemyError as exc:
                # MySQL 1213 表示事务已回滚，可用新会话重试一次。
                if not (retry_deadlock and isinstance(exc, OperationalError)
                        and exc.orig.args and exc.orig.args[0] == 1213):
                    raise StorageError("结束课次失败") from exc
                retry_deadlock = False
        log_success(Operation.SESSION_COMPLETE.value, actor_id=actor.account_id, result_id=result.id)
        return result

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


def _log_request_operation(
    operation: Operation, actor: Actor, result_id: int, request_id: str | None = None,
) -> None:
    """提交成功后写操作日志，排课与教练建档带上请求编号供按编号核实。

    日志失败不回滚已提交的业务（合同 11.1）：log_event 运行期失败自行向标准
    错误输出固定提示；这里只兜住其余异常并走同一提示，不向上传播。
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
