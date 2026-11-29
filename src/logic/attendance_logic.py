"""AttendanceLogic use-case entry points."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
import json
import logging
import sys
from typing import TYPE_CHECKING, Callable

from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from src.db.connection import transaction
from src.errors import StorageError
from src.logging import Operation, Outcome, log_event
from src.logging.events import report_log_failure
from src.services.attendance_service import ATTENDANCE_CHANGE_KEY, ATTENDANCE_SETTLEMENT_KEY

if TYPE_CHECKING:
    from sqlalchemy.orm import Session
    from src.models.contracts import (
        Actor,
        AttendanceChange,
        BookingView,
        ConsumptionView,
    )
    from src.services.attendance_service import AttendanceService


class AttendanceLogic:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        attendance_service: AttendanceService,
    ) -> None:
        self._session_factory = session_factory
        self._attendance_service = attendance_service

    def check_in(self, actor: Actor, booking_id: int) -> BookingView:
        """提交签到，业务失败时回滚，提交未知时附预约编号。"""
        try:
            with self._session_factory() as session, transaction(session, record_id=booking_id):
                return self._attendance_service.check_in(session, actor, booking_id)
        except SQLAlchemyError as exc:
            raise StorageError("保存签到失败") from exc

    def correct_attendance(self, actor: Actor, booking_id: int, present: bool) -> BookingView:
        """提交到场更正，成功提交后记录实际发生的变更。"""
        try:
            with self._session_factory() as session, transaction(session, record_id=booking_id):
                result = self._attendance_service.correct_attendance(session, actor, booking_id, present)
                change = session.info.pop(ATTENDANCE_CHANGE_KEY, None)
        except SQLAlchemyError as exc:
            raise StorageError("保存到场更正失败") from exc
        if change is not None:
            self._log_correction(actor, booking_id, change)
        return result

    @staticmethod
    def _log_correction(actor: Actor, booking_id: int, change: AttendanceChange) -> None:
        """提交成功后记录实际发生的变更；日志异常只输出固定提示，不影响已提交的更正。"""
        try:
            if log_event(
                logging.INFO, operation=Operation.ATTENDANCE_CORRECT.value,
                outcome=Outcome.SUCCESS.value, actor_id=actor.account_id,
                result_id=booking_id, attendance_change=change,
            ):
                return
        except NotImplementedError:
            pass
        except Exception as exc:
            report_log_failure(Operation.ATTENDANCE_CORRECT.value, exc)
            return
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": "INFO",
            "operation": Operation.ATTENDANCE_CORRECT.value,
            "outcome": Outcome.SUCCESS.value,
            "actor_id": actor.account_id,
            "result_id": booking_id,
            "attendance_change": {
                key: value.isoformat() if isinstance(value, datetime) else value
                for key, value in asdict(change).items()
            },
        }
        try:
            print(json.dumps(payload), file=sys.stderr)
        except (OSError, ValueError):
            pass

    def complete(self, actor: Actor, booking_id: int) -> ConsumptionView:
        """提交消课；预约编号的唯一约束冲突时回滚，并换新事务核实原消课记录（合同 13.4.6）。

        消课事务只插入 consumption_records 一张表，MySQL 1062 只能来自预约编号的唯一约束。
        冲突事务连同课包扣减一起回滚；新事务里已完成预约直接返回原记录，仍冲突则抛 StorageError。
        其他完整性错误不重试，和其他数据库错误一样转成 StorageError。
        实际结算提交成功后记录一条成功日志；重复消课返回原记录时不重复记录。
        """
        try:
            return self._complete_once(actor, booking_id)
        except IntegrityError:
            try:
                return self._complete_once(actor, booking_id)
            except IntegrityError as exc:
                raise StorageError("同一预约并发消课，请按预约编号核实结果") from exc

    def _complete_once(self, actor: Actor, booking_id: int) -> ConsumptionView:
        """在一个新事务里尝试消课；提交未知时附上预约编号供核实。"""
        try:
            with self._session_factory() as session, transaction(session, record_id=booking_id):
                result = self._attendance_service.complete(session, actor, booking_id)
                settled = session.info.pop(ATTENDANCE_SETTLEMENT_KEY, False)
        except IntegrityError as exc:
            # 唯一约束冲突交给 complete 换新事务核实；其他完整性错误转成 StorageError。
            if _is_duplicate_key(exc):
                raise
            raise StorageError("保存消课失败") from exc
        except SQLAlchemyError as exc:
            raise StorageError("保存消课失败") from exc
        if settled:
            self._log_settlement(Operation.ATTENDANCE_COMPLETE, actor, result.id)
        return result

    def mark_no_show(self, actor: Actor, booking_id: int) -> BookingView:
        """提交缺席处理，业务失败时回滚，提交未知时附预约编号；实际处理后记录一条成功日志。"""
        try:
            with self._session_factory() as session, transaction(session, record_id=booking_id):
                result = self._attendance_service.mark_no_show(session, actor, booking_id)
                settled = session.info.pop(ATTENDANCE_SETTLEMENT_KEY, False)
        except SQLAlchemyError as exc:
            raise StorageError("保存缺席处理失败") from exc
        if settled:
            self._log_settlement(Operation.ATTENDANCE_NOSHOW, actor, result.id)
        return result

    @staticmethod
    def _log_settlement(operation: Operation, actor: Actor, result_id: int) -> None:
        """提交成功后记录实际发生的结算；日志异常只输出固定提示，不影响已提交的结果。"""
        try:
            log_event(
                logging.INFO, operation=operation.value, outcome=Outcome.SUCCESS.value,
                actor_id=actor.account_id, result_id=result_id,
            )
        except Exception as exc:
            report_log_failure(operation.value, exc)


def _is_duplicate_key(exc: IntegrityError) -> bool:
    """判断是否为 MySQL 1062（唯一键重复）；只有这类冲突才换新事务核实原消课记录。"""
    args = getattr(exc.orig, "args", ())
    return bool(args) and args[0] == 1062
