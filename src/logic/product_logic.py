"""产品用例入口及会话、事务生命周期。

Logic 负责创建与关闭 Session、决定事务边界，并在写事务提交成功后记操作日志；
详情与列表只读入口不记日志，与会员用例层一致。权限与业务规则在产品服务内校验，
本层不直接操作 SQL。提交结果未知时异常带上产品编号供核实：修改与启停把编号传给
事务，新建产品在服务返回后把新编号回填到异常。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from sqlalchemy.exc import SQLAlchemyError

from src.db.connection import transaction
from src.errors import OutcomeUnknownError, StorageError
from src.logging import Operation
from src.logging.events import log_success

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
        raise NotImplementedError

    def list_gift_rules(self, actor: Actor, query: LessonPackageGiftRuleQuery) -> Page[LessonPackageGiftRuleView]:
        raise NotImplementedError

    def create_gift_rule(self, actor: Actor, data: LessonPackageGiftRuleInput) -> LessonPackageGiftRuleView:
        raise NotImplementedError

    def replace_gift_rule(self, actor: Actor, rule_id: int, data: GiftRuleRevisionInput) -> LessonPackageGiftRuleView:
        raise NotImplementedError

    def set_gift_rule_active(self, actor: Actor, rule_id: int, active: bool) -> LessonPackageGiftRuleView:
        raise NotImplementedError


def _sale_operation(enabled: bool) -> Operation:
    """销售启停的成功日志按方向选操作名（启用记 activate，停用记 deactivate）。"""
    return Operation.PRODUCT_SALE_ACTIVATE if enabled else Operation.PRODUCT_SALE_DEACTIVATE


def _gift_operation(enabled: bool) -> Operation:
    """赠送启停的成功日志按方向选操作名（启用记 activate，停用记 deactivate）。"""
    return Operation.PRODUCT_GIFT_ACTIVATE if enabled else Operation.PRODUCT_GIFT_DEACTIVATE
