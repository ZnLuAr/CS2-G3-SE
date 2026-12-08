"""私教课包产品服务。

权限在服务层校验：调用方传入的 actor 先经 AuthService.verify_actor 在当前事务内复核。
课包产品的创建、修改、详情、列表和销售启停与健身房卡产品保持相同的返回类型、
分页与异常合同；赠卡规则的五个方法属 GIFT 范围，暂保留占位。
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING

from src.db.lesson_package_product_repo import LessonPackageProductRepository
from src.errors.business import InvalidInputError, NotFoundError, PermissionDenied
from src.errors.storage import StorageError
from src.models.contracts import (
    Actor,
    LessonPackageProductTerms,
    LessonPackageProductView,
    NamedQuery,
    Page,
    PageRequest,
)
from src.models.lesson_package_product import LessonPackageProduct

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from src.models.contracts import (
        GiftRuleRevisionInput,
        LessonPackageGiftRuleInput,
        LessonPackageGiftRuleQuery,
        LessonPackageGiftRuleView,
    )
    from src.services.auth_service import AuthService


# 产品管理仅管理员；前台只能查询可销售产品。
_PRODUCT_WRITE_ROLES = ("admin",)
_PRODUCT_READ_ROLES = ("receptionist", "admin")

_PRICE_MIN = Decimal("0.01")
_PRICE_MAX = Decimal("99999999.99")
_PRICE_STEP = Decimal("0.01")
_MAX_NAME_LENGTH = 100
_MAX_KEYWORD_LENGTH = 100
_MAX_PAGE_SIZE = 100
_MAX_INT32 = 2**31 - 1
_MAX_INT64 = 2**63 - 1


class LessonPackageProductService:
    """私教课包产品管理服务。"""

    def __init__(self, auth: AuthService) -> None:
        """接收共用身份校验服务。"""
        self._auth = auth

    def create_lesson_package_product(
        self, session: Session, actor: Actor, terms: LessonPackageProductTerms
    ) -> LessonPackageProductView:
        """管理员输入名称、金额、正课节数与可空有效天数，创建后返回固定 View。

        非法条款抛 InvalidInputError，越权抛 PermissionDenied；写入由 Logic 统一提交。
        身份复核锁定当前账号行并持有到事务结束；身份失效抛 AuthenticationError，
        数据库错误抛 StorageError，事务由 Logic 回滚。
        """
        current = self._auth.verify_actor(session, actor)
        _require_admin(current, "创建私教课包产品")

        normalized = _normalize_terms(terms)
        products = LessonPackageProductRepository(session)
        created = products.create(normalized)
        return _to_view(created)

    def update_lesson_package_product(
        self,
        session: Session,
        actor: Actor,
        product_id: int,
        terms: LessonPackageProductTerms,
    ) -> LessonPackageProductView:
        """管理员输入产品编号与完整条款，锁内更新后返回 View。

        条款用于后续销售，已售课包保留快照；非法条款抛 InvalidInputError，
        不存在抛 NotFoundError。先锁定产品行再更新，返回取自写入后的锁定读；
        事务与锁由调用方 ProductLogic 持有，提交或回滚由它决定；重复提交相同条款
        按普通更新处理。
        """
        current = self._auth.verify_actor(session, actor)
        _require_admin(current, "修改私教课包产品")

        target_id = _normalize_product_id(product_id)
        normalized = _normalize_terms(terms)

        products = LessonPackageProductRepository(session)
        if products.lock(target_id) is None:
            raise NotFoundError("私教课包产品不存在")
        updated = products.update_terms(target_id, normalized)
        return _to_view(updated)

    def get_lesson_package_product(
        self, session: Session, actor: Actor, product_id: int
    ) -> LessonPackageProductView:
        """输入产品编号，返回固定 View。

        前台限可销售产品，管理员可查全部；不存在或不可见抛 NotFoundError，
        无查询权限抛 PermissionDenied，编号非法抛 InvalidInputError。只读，不加产品行锁；
        身份复核持有的账号行锁到调用方事务结束才释放。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role not in _PRODUCT_READ_ROLES:
            raise PermissionDenied("当前角色不能查询私教课包产品")

        target_id = _normalize_product_id(product_id)
        product = LessonPackageProductRepository(session).get(target_id)
        if product is None or (
            current.role != "admin" and not product.is_sale_enabled
        ):
            raise NotFoundError("私教课包产品不存在")
        return _to_view(product)

    def list_lesson_package_products(
        self, session: Session, actor: Actor, query: NamedQuery
    ) -> Page[LessonPackageProductView]:
        """输入名称、启用与分页条件，按 name ASC, id ASC 返回分页结果。

        前台限可销售产品，管理员可查全部；非法条件抛 InvalidInputError，
        无查询权限抛 PermissionDenied。只读，不加产品行锁。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role not in _PRODUCT_READ_ROLES:
            raise PermissionDenied("当前角色不能查询私教课包产品")

        normalized = _normalize_query(query)
        if current.role != "admin":
            normalized = NamedQuery(
                keyword=normalized.keyword,
                is_active=True,
                paging=normalized.paging,
            )

        rows, total = LessonPackageProductRepository(session).list(normalized)
        return Page(
            items=[_to_view(product) for product in rows],
            total=total,
            page=normalized.paging.page,
            page_size=normalized.paging.page_size,
        )

    def set_lesson_package_product_sale_enabled(
        self, session: Session, actor: Actor, product_id: int, enabled: bool
    ) -> LessonPackageProductView:
        """管理员输入产品编号与布尔销售状态，锁内更新后返回 View。

        已售课包保留原条款；非法输入抛 InvalidInputError，不存在抛 NotFoundError。
        先锁定产品行再更新，返回取自写入后的锁定读；事务由调用方 ProductLogic
        提交或回滚。重复设置同一状态不报错，返回当前视图。
        """
        current = self._auth.verify_actor(session, actor)
        _require_admin(current, "变更私教课包产品销售状态")

        target_id = _normalize_product_id(product_id)
        flag = _normalize_enabled(enabled)

        products = LessonPackageProductRepository(session)
        if products.lock(target_id) is None:
            raise NotFoundError("私教课包产品不存在")
        updated = products.set_sale_enabled(target_id, flag)
        return _to_view(updated)

    def get_gift_rule(
        self, session: Session, actor: Actor, rule_id: int
    ) -> LessonPackageGiftRuleView:
        """管理员输入规则编号，返回固定版本的 LessonPackageGiftRuleView。不存在抛 NotFoundError，越权抛 PermissionDenied，查询保持业务数据。

        当前业务方法为占位，调用抛 NotImplementedError；属 GIFT-01/02/03 范围。
        """
        raise NotImplementedError("LessonPackageProductService.get_gift_rule 尚未实现")

    def list_gift_rules(
        self, session: Session, actor: Actor, query: LessonPackageGiftRuleQuery
    ) -> Page[LessonPackageGiftRuleView]:
        """管理员输入触发产品、奖励产品、启用与分页条件，按触发产品、版本倒序和编号倒序返回 Page[LessonPackageGiftRuleView]。非法条件抛 InvalidInputError，查询保持业务数据。

        当前业务方法为占位，调用抛 NotImplementedError；属 GIFT-01/02/03 范围。
        """
        raise NotImplementedError("LessonPackageProductService.list_gift_rules 尚未实现")

    def create_gift_rule(
        self, session: Session, actor: Actor, data: LessonPackageGiftRuleInput
    ) -> LessonPackageGiftRuleView:
        """管理员输入触发课包、奖励期限卡、数量与激活策略，创建版本 1 并返回 LessonPackageGiftRuleView。锁序为课包产品、规则、奖励卡产品；产品资格不符抛 InvalidState，重复启用版本抛 ConflictError。

        当前业务方法为占位，调用抛 NotImplementedError；属 GIFT-01/02/03 范围。
        """
        raise NotImplementedError("LessonPackageProductService.create_gift_rule 尚未实现")

    def replace_gift_rule(
        self,
        session: Session,
        actor: Actor,
        rule_id: int,
        data: GiftRuleRevisionInput,
    ) -> LessonPackageGiftRuleView:
        """管理员输入旧规则编号与完整奖励条款，沿同一触发产品创建下一版本并停用原版本，返回新 LessonPackageGiftRuleView。两个变更共用当前事务；版本冲突、目标不存在或奖励资格不符抛项目异常。

        当前业务方法为占位，调用抛 NotImplementedError；属 GIFT-01/02/03 范围。
        """
        raise NotImplementedError("LessonPackageProductService.replace_gift_rule 尚未实现")

    def set_gift_rule_active(
        self, session: Session, actor: Actor, rule_id: int, active: bool
    ) -> LessonPackageGiftRuleView:
        """管理员输入规则编号与布尔状态，锁触发产品、全部规则和奖励卡产品，返回最新 LessonPackageGiftRuleView。同触发产品已有其他启用版本抛 ConflictError，启用资格不符抛 InvalidState。

        当前业务方法为占位，调用抛 NotImplementedError；属 GIFT-01/02/03 范围。
        """
        raise NotImplementedError("LessonPackageProductService.set_gift_rule_active 尚未实现")


# ---------------- 内部工具 ----------------


def _require_admin(current: Actor, action: str) -> None:
    if current.role not in _PRODUCT_WRITE_ROLES:
        raise PermissionDenied(f"当前角色不能{action}")


def _to_view(product: LessonPackageProduct) -> LessonPackageProductView:
    """把存储模型组装成对外视图；固定返回创建时的条款字段。"""
    return LessonPackageProductView(
        id=product.id,
        terms=LessonPackageProductTerms(
            name=product.name,
            price=product.price,
            lesson_credits=product.lesson_credits,
            valid_days=product.valid_days,
        ),
        is_sale_enabled=product.is_sale_enabled,
        created_at=product.created_at,
        updated_at=product.updated_at,
    )


def _normalize_terms(
    terms: LessonPackageProductTerms,
) -> LessonPackageProductTerms:
    """校验并规范化产品条款；只返回允许入库的值。"""
    if not isinstance(terms, LessonPackageProductTerms):
        raise InvalidInputError("产品条款格式不合法")

    name = _normalize_name(terms.name)
    price = _normalize_price(terms.price)
    lesson_credits = _normalize_positive_int(terms.lesson_credits, "课节数")
    valid_days = _normalize_optional_positive_int(terms.valid_days, "有效天数")

    return LessonPackageProductTerms(
        name=name,
        price=price,
        lesson_credits=lesson_credits,
        valid_days=valid_days,
    )


def _normalize_name(name: str) -> str:
    """名称去首尾空白后必须是 1 至 100 个字符。"""
    if not isinstance(name, str):
        raise InvalidInputError("产品名称格式不合法")
    stripped = name.strip()
    if not 1 <= len(stripped) <= _MAX_NAME_LENGTH:
        raise InvalidInputError("产品名称不能为空，且不超过 100 个字符")
    return stripped


def _normalize_price(price: Decimal) -> Decimal:
    """金额必须是两位小数的正数，范围 0.01 至 99999999.99。"""
    if not isinstance(price, Decimal):
        raise InvalidInputError("产品价格格式不合法")
    try:
        if price != price.quantize(_PRICE_STEP):
            raise InvalidInputError("产品价格最多保留两位小数")
    except InvalidOperation as exc:  # NaN / Infinity
        raise InvalidInputError("产品价格格式不合法") from exc
    if not _PRICE_MIN <= price <= _PRICE_MAX:
        raise InvalidInputError("产品价格超出允许范围")
    return price


def _normalize_positive_int(value: int, label: str) -> int:
    """正整数参数，排除 bool 与超范围值。"""
    if type(value) is not int or not 1 <= value <= _MAX_INT32:
        raise InvalidInputError(f"{label}必须是 1 以上的整数")
    return value


def _normalize_optional_positive_int(value: int | None, label: str) -> int | None:
    """可空正整数：None 表示无期限，否则必须是正整数。"""
    if value is None:
        return None
    return _normalize_positive_int(value, label)


def _normalize_product_id(product_id: int) -> int:
    """产品编号必须是 1 到 2^63-1 的整数，且不接受 bool。"""
    if type(product_id) is not int or not 1 <= product_id <= _MAX_INT64:
        raise InvalidInputError("产品编号不合法")
    return product_id


def _normalize_enabled(enabled: bool) -> bool:
    """启停开关只接受布尔值。"""
    if not isinstance(enabled, bool):
        raise InvalidInputError("启用状态必须是布尔值")
    return enabled


def _normalize_query(query: NamedQuery) -> NamedQuery:
    """校验查询条件与分页；页码从 1 开始，每页 1 至 100 条。"""
    if not isinstance(query, NamedQuery):
        raise InvalidInputError("查询条件格式不合法")

    keyword = query.keyword
    if not isinstance(keyword, str):
        raise InvalidInputError("查询关键词格式不合法")
    keyword = keyword.strip()
    if len(keyword) > _MAX_KEYWORD_LENGTH:
        raise InvalidInputError("查询关键词不超过 100 个字符")

    if query.is_active is not None and not isinstance(query.is_active, bool):
        raise InvalidInputError("启用状态筛选必须是布尔值")

    paging = query.paging
    if not isinstance(paging, PageRequest):
        raise InvalidInputError("分页条件格式不合法")
    page = paging.page
    page_size = paging.page_size
    if type(page) is not int or page < 1:
        raise InvalidInputError("页码必须是从 1 开始的整数")
    if type(page_size) is not int or not 1 <= page_size <= _MAX_PAGE_SIZE:
        raise InvalidInputError("每页条数必须是 1 至 100 的整数")

    return NamedQuery(
        keyword=keyword,
        is_active=query.is_active,
        paging=PageRequest(page=page, page_size=page_size),
    )
