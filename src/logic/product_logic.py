"""产品用例入口及会话、事务生命周期。

Logic 负责创建与关闭 Session、决定事务边界，并在写事务提交成功后记操作日志；
详情与列表只读入口不记日志，与会员用例层一致。权限与业务规则在产品服务内校验，
本层不直接操作 SQL。提交结果未知时异常带上产品编号供核实：修改与启停把编号传给
事务，新建产品在服务返回后把新编号回填到异常。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from src.db.connection import transaction
from src.db.support import is_duplicate_key
from src.errors import ConflictError, OutcomeUnknownError, StorageError
from src.logging.events import Operation, log_success

if TYPE_CHECKING:
    from sqlalchemy.orm import Session
    from src.models.contracts import (
        Actor,
        GiftRuleRevisionInput,
        GymCardProductTerms,
        GymCardProductView,
        LessonPackageGiftRuleInput,
        LessonPackageGiftRuleQuery,
        LessonPackageGiftRuleView,
        LessonPackageProductTerms,
        LessonPackageProductView,
        NamedQuery,
        Page,
    )
    from src.services.gym_card_product_service import GymCardProductService
    from src.services.lesson_package_product_service import LessonPackageProductService


class ProductLogic:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        gym_card_product_service: GymCardProductService,
        lesson_package_product_service: LessonPackageProductService,
    ) -> None:
        self._session_factory = session_factory
        self._gym_card_product_service = gym_card_product_service
        self._lesson_package_product_service = lesson_package_product_service

    def create_gym_card_product(self, actor: Actor, terms: GymCardProductTerms) -> GymCardProductView:
        """管理员创建健身房卡产品。单事务提交，失败转 StorageError；
        提交成功后记 product.create；提交结果未知时带上新建产品的编号供核实。
        """
        result = None
        try:
            with self._session_factory() as session, transaction(session):
                result = self._gym_card_product_service.create_gym_card_product(session, actor, terms)
        except OutcomeUnknownError as exc:
            # 新产品编号在服务返回后才知道，回填到异常供核实。
            if result is not None:
                exc.record_id = result.id
            raise
        except SQLAlchemyError as exc:
            raise StorageError("保存健身房卡产品失败") from exc
        log_success(Operation.PRODUCT_CREATE.value, actor_id=actor.account_id, result_id=result.id)
        return result

    def update_gym_card_product(self, actor: Actor, product_id: int, terms: GymCardProductTerms) -> GymCardProductView:
        """管理员修改健身房卡产品条款。单事务提交，失败转 StorageError；
        提交成功后记 product.update；提交结果未知时带上产品编号供核实。
        """
        result = None
        try:
            with self._session_factory() as session, transaction(session, record_id=product_id):
                result = self._gym_card_product_service.update_gym_card_product(session, actor, product_id, terms)
        except SQLAlchemyError as exc:
            raise StorageError("保存健身房卡产品失败") from exc
        log_success(Operation.PRODUCT_UPDATE.value, actor_id=actor.account_id, result_id=result.id)
        return result

    def get_gym_card_product(self, actor: Actor, product_id: int) -> GymCardProductView:
        """按编号查询健身房卡产品详情。单事务提交，失败转 StorageError。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._gym_card_product_service.get_gym_card_product(session, actor, product_id)
        except SQLAlchemyError as exc:
            raise StorageError("查询健身房卡产品失败") from exc

    def list_gym_card_products(self, actor: Actor, query: NamedQuery) -> Page[GymCardProductView]:
        """按名称与启用条件分页查询健身房卡产品。单事务提交，失败转 StorageError。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._gym_card_product_service.list_gym_card_products(session, actor, query)
        except SQLAlchemyError as exc:
            raise StorageError("查询健身房卡产品失败") from exc

    def set_gym_card_product_sale_enabled(self, actor: Actor, product_id: int, enabled: bool) -> GymCardProductView:
        """管理员变更健身房卡产品销售状态。单事务提交，失败转 StorageError；
        提交成功后按方向记 product.sale_activate / product.sale_deactivate；
        提交结果未知时带上产品编号供核实。
        """
        result = None
        try:
            with self._session_factory() as session, transaction(session, record_id=product_id):
                result = self._gym_card_product_service.set_gym_card_product_sale_enabled(session, actor, product_id, enabled)
        except SQLAlchemyError as exc:
            raise StorageError("保存健身房卡产品失败") from exc
        log_success(_sale_operation(enabled).value, actor_id=actor.account_id, result_id=result.id)
        return result

    def set_gym_card_product_gift_enabled(self, actor: Actor, product_id: int, enabled: bool) -> GymCardProductView:
        """管理员变更期限卡产品赠送状态。单事务提交，失败转 StorageError；
        提交成功后按方向记 product.gift_activate / product.gift_deactivate；
        提交结果未知时带上产品编号供核实。
        """
        result = None
        try:
            with self._session_factory() as session, transaction(session, record_id=product_id):
                result = self._gym_card_product_service.set_gym_card_product_gift_enabled(session, actor, product_id, enabled)
        except SQLAlchemyError as exc:
            raise StorageError("保存健身房卡产品失败") from exc
        log_success(_gift_operation(enabled).value, actor_id=actor.account_id, result_id=result.id)
        return result

    def create_lesson_package_product(self, actor: Actor, terms: LessonPackageProductTerms) -> LessonPackageProductView:
        """管理员创建私教课包产品。单事务提交，失败转 StorageError；
        提交成功后记 product.create；提交结果未知时带上新建产品的编号供核实。
        """
        result = None
        try:
            with self._session_factory() as session, transaction(session):
                result = self._lesson_package_product_service.create_lesson_package_product(session, actor, terms)
        except OutcomeUnknownError as exc:
            # 新产品编号在服务返回后才知道，回填到异常供核实。
            if result is not None:
                exc.record_id = result.id
            raise
        except SQLAlchemyError as exc:
            raise StorageError("保存私教课包产品失败") from exc
        log_success(Operation.PRODUCT_CREATE.value, actor_id=actor.account_id, result_id=result.id)
        return result

    def update_lesson_package_product(self, actor: Actor, product_id: int, terms: LessonPackageProductTerms) -> LessonPackageProductView:
        """管理员修改私教课包产品条款。单事务提交，失败转 StorageError；
        提交成功后记 product.update；提交结果未知时带上产品编号供核实。
        """
        result = None
        try:
            with self._session_factory() as session, transaction(session, record_id=product_id):
                result = self._lesson_package_product_service.update_lesson_package_product(session, actor, product_id, terms)
        except SQLAlchemyError as exc:
            raise StorageError("保存私教课包产品失败") from exc
        log_success(Operation.PRODUCT_UPDATE.value, actor_id=actor.account_id, result_id=result.id)
        return result

    def get_lesson_package_product(self, actor: Actor, product_id: int) -> LessonPackageProductView:
        """按编号查询私教课包产品详情。单事务提交，失败转 StorageError。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._lesson_package_product_service.get_lesson_package_product(session, actor, product_id)
        except SQLAlchemyError as exc:
            raise StorageError("查询私教课包产品失败") from exc

    def list_lesson_package_products(self, actor: Actor, query: NamedQuery) -> Page[LessonPackageProductView]:
        """按名称与启用条件分页查询私教课包产品。单事务提交，失败转 StorageError。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._lesson_package_product_service.list_lesson_package_products(session, actor, query)
        except SQLAlchemyError as exc:
            raise StorageError("查询私教课包产品失败") from exc

    def set_lesson_package_product_sale_enabled(self, actor: Actor, product_id: int, enabled: bool) -> LessonPackageProductView:
        """管理员变更私教课包产品销售状态。单事务提交，失败转 StorageError；
        提交成功后按方向记 product.sale_activate / product.sale_deactivate；
        提交结果未知时带上产品编号供核实。
        """
        result = None
        try:
            with self._session_factory() as session, transaction(session, record_id=product_id):
                result = self._lesson_package_product_service.set_lesson_package_product_sale_enabled(session, actor, product_id, enabled)
        except SQLAlchemyError as exc:
            raise StorageError("保存私教课包产品失败") from exc
        log_success(_sale_operation(enabled).value, actor_id=actor.account_id, result_id=result.id)
        return result

    def get_gift_rule(self, actor: Actor, rule_id: int) -> LessonPackageGiftRuleView:
        """按编号查询赠卡规则详情。单事务提交，失败转 StorageError；查询不记成功日志。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._lesson_package_product_service.get_gift_rule(session, actor, rule_id)
        except SQLAlchemyError as exc:
            raise StorageError("查询赠卡规则失败") from exc

    def list_gift_rules(self, actor: Actor, query: LessonPackageGiftRuleQuery) -> Page[LessonPackageGiftRuleView]:
        """按触发产品、奖励产品、启用与分页条件查询赠卡规则。单事务提交，失败转 StorageError。"""
        try:
            with self._session_factory() as session, transaction(session):
                return self._lesson_package_product_service.list_gift_rules(session, actor, query)
        except SQLAlchemyError as exc:
            raise StorageError("查询赠卡规则失败") from exc

    def create_gift_rule(self, actor: Actor, data: LessonPackageGiftRuleInput) -> LessonPackageGiftRuleView:
        """管理员创建赠卡规则版本 1。单事务提交；唯一约束冲突转 ConflictError；
        提交结果未知时带上新建规则的编号供核实。
        """
        result = None
        try:
            with self._session_factory() as session, transaction(session):
                result = self._lesson_package_product_service.create_gift_rule(session, actor, data)
        except OutcomeUnknownError as exc:
            # 新规则编号在服务返回后才知道，回填到异常供核实。
            if result is not None:
                exc.record_id = result.id
            raise
        except IntegrityError as exc:
            if is_duplicate_key(exc):
                raise ConflictError("赠卡规则版本冲突，请刷新后重试") from exc
            raise StorageError("保存赠卡规则失败") from exc
        except SQLAlchemyError as exc:
            raise StorageError("保存赠卡规则失败") from exc
        log_success(Operation.GIFT_RULE_CREATE.value, actor_id=actor.account_id, result_id=result.id)
        return result

    def replace_gift_rule(self, actor: Actor, rule_id: int, data: GiftRuleRevisionInput) -> LessonPackageGiftRuleView:
        """管理员替换赠卡规则为新版本。单事务提交；唯一约束冲突转 ConflictError；
        提交结果未知时带上新版本规则的编号供核实。
        """
        result = None
        try:
            with self._session_factory() as session, transaction(session):
                result = self._lesson_package_product_service.replace_gift_rule(session, actor, rule_id, data)
        except OutcomeUnknownError as exc:
            # 新版本编号在服务返回后才知道，回填到异常供核实。
            if result is not None:
                exc.record_id = result.id
            raise
        except IntegrityError as exc:
            if is_duplicate_key(exc):
                raise ConflictError("赠卡规则版本冲突，请刷新后重试") from exc
            raise StorageError("保存赠卡规则失败") from exc
        except SQLAlchemyError as exc:
            raise StorageError("保存赠卡规则失败") from exc
        log_success(Operation.GIFT_RULE_REPLACE.value, actor_id=actor.account_id, result_id=result.id)
        return result

    def set_gift_rule_active(self, actor: Actor, rule_id: int, active: bool) -> LessonPackageGiftRuleView:
        """管理员启用或停用赠卡规则。单事务提交；唯一约束冲突转 ConflictError；
        提交结果未知时带上目标规则的编号供核实。
        """
        try:
            with self._session_factory() as session, transaction(session, record_id=rule_id):
                result = self._lesson_package_product_service.set_gift_rule_active(session, actor, rule_id, active)
        except IntegrityError as exc:
            if is_duplicate_key(exc):
                raise ConflictError("赠卡规则版本冲突，请刷新后重试") from exc
            raise StorageError("保存赠卡规则失败") from exc
        except SQLAlchemyError as exc:
            raise StorageError("保存赠卡规则失败") from exc
        operation = Operation.GIFT_RULE_ACTIVATE if active else Operation.GIFT_RULE_DEACTIVATE
        log_success(operation.value, actor_id=actor.account_id, result_id=result.id)
        return result


def _sale_operation(enabled: bool) -> Operation:
    """销售启停的成功日志按方向选操作名（启用记 activate，停用记 deactivate）。"""
    return Operation.PRODUCT_SALE_ACTIVATE if enabled else Operation.PRODUCT_SALE_DEACTIVATE


def _gift_operation(enabled: bool) -> Operation:
    """赠送启停的成功日志按方向选操作名（启用记 activate，停用记 deactivate）。"""
    return Operation.PRODUCT_GIFT_ACTIVATE if enabled else Operation.PRODUCT_GIFT_DEACTIVATE
