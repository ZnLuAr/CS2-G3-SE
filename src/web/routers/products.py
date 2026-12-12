"""产品路由：健身房卡产品与私教课包产品的列表、创建、详情、修改与启停。

按合同 17.4 的两个产品路由族把 HTTP 请求映射为 ProductLogic 合同；权限、
条款校验和事务由 Service 与 Logic 完成。路径编号在这里转成 int。
"""

from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, Query

from src.errors.business import InvalidInputError
from src.logic import LogicBundle
from src.models.contracts import (
    Actor,
    DurationGymCardProductTerms,
    GymCardProductTerms,
    LessonPackageProductTerms,
    NamedQuery,
    PageRequest,
    VisitGymCardProductTerms,
)
from src.web.deps import get_current_actor, get_logic_bundle
from src.web.schemas import (
    BusinessId,
    GymCardProductPageResponse,
    GymCardProductRequest,
    GymCardProductResponse,
    LessonPackageProductPageResponse,
    LessonPackageProductRequest,
    LessonPackageProductResponse,
    ProductEnabledRequest,
    gym_card_product_page,
    gym_card_product_response,
)

gym_card_router = APIRouter(prefix="/api/gym-card-products", tags=["gym-card-products"])
lesson_package_router = APIRouter(prefix="/api/lesson-package-products", tags=["lesson-package-products"])
router = APIRouter()
router.include_router(gym_card_router)
router.include_router(lesson_package_router)


def _named_query(page: int, page_size: int, keyword: str, is_active: str | None) -> NamedQuery:
    """isActive 只接受 true / false 两个字面值，不带表示不筛选。"""
    return NamedQuery(
        keyword=keyword,
        is_active=None if is_active is None else is_active == "true",
        paging=PageRequest(page=page, page_size=page_size),
    )


def _gym_card_terms(payload: GymCardProductRequest) -> GymCardProductTerms:
    """按种类组装条款：期限卡要有效天数与生效策略，次卡要入场次数，另一组的字段不能出现。"""
    price = Decimal(payload.price)
    if payload.kind == "duration":
        if payload.valid_days is None or payload.start_policy is None:
            raise InvalidInputError("期限卡产品需要有效天数与生效策略")
        if payload.total_entries is not None:
            raise InvalidInputError("期限卡产品不能设置入场次数")
        return DurationGymCardProductTerms(
            kind="duration", name=payload.name, price=price,
            valid_days=payload.valid_days, start_policy=payload.start_policy,
        )
    if payload.total_entries is None:
        raise InvalidInputError("次卡产品需要入场次数")
    if payload.valid_days is not None or payload.start_policy is not None:
        raise InvalidInputError("次卡产品不能设置有效天数或生效策略")
    return VisitGymCardProductTerms(
        kind="visit", name=payload.name, price=price, total_entries=payload.total_entries,
    )


@gym_card_router.get("", response_model=GymCardProductPageResponse)
def list_gym_card_products(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, alias="pageSize", ge=1, le=100),
    keyword: str = Query(""),
    is_active: str | None = Query(None, alias="isActive", pattern=r"^(true|false)$"),
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> GymCardProductPageResponse:
    """查询健身房卡产品列表：前台与管理员（GymCardProductService.list_gym_card_products）。"""
    return gym_card_product_page(
        logic.products.list_gym_card_products(
            actor, _named_query(page, page_size, keyword, is_active),
        )
    )


@gym_card_router.post("", response_model=GymCardProductResponse)
def create_gym_card_product(
    payload: GymCardProductRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> GymCardProductResponse:
    """创建健身房卡产品：仅管理员（GymCardProductService.create_gym_card_product）。"""
    return gym_card_product_response(
        logic.products.create_gym_card_product(actor, _gym_card_terms(payload))
    )


@gym_card_router.get("/{product_id}", response_model=GymCardProductResponse)
def get_gym_card_product(
    product_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> GymCardProductResponse:
    """查询健身房卡产品详情：前台与管理员（GymCardProductService.get_gym_card_product）。"""
    return gym_card_product_response(logic.products.get_gym_card_product(actor, int(product_id)))


@gym_card_router.put("/{product_id}", response_model=GymCardProductResponse)
def update_gym_card_product(
    product_id: BusinessId,
    payload: GymCardProductRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> GymCardProductResponse:
    """修改健身房卡产品条款：仅管理员（GymCardProductService.update_gym_card_product）。"""
    return gym_card_product_response(
        logic.products.update_gym_card_product(actor, int(product_id), _gym_card_terms(payload))
    )


@gym_card_router.post("/{product_id}/sale-enabled", response_model=GymCardProductResponse)
def set_gym_card_product_sale_enabled(
    product_id: BusinessId,
    payload: ProductEnabledRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> GymCardProductResponse:
    """变更健身房卡产品销售状态：仅管理员（GymCardProductService.set_gym_card_product_sale_enabled）。"""
    return gym_card_product_response(
        logic.products.set_gym_card_product_sale_enabled(actor, int(product_id), payload.enabled)
    )


@gym_card_router.post("/{product_id}/gift-enabled", response_model=GymCardProductResponse)
def set_gym_card_product_gift_enabled(
    product_id: BusinessId,
    payload: ProductEnabledRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> GymCardProductResponse:
    """变更期限卡产品赠送状态：仅管理员（GymCardProductService.set_gym_card_product_gift_enabled）。"""
    return gym_card_product_response(
        logic.products.set_gym_card_product_gift_enabled(actor, int(product_id), payload.enabled)
    )


@lesson_package_router.get("", response_model=LessonPackageProductPageResponse)
def list_lesson_package_products(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, alias="pageSize", ge=1, le=100),
    keyword: str = Query(""),
    is_active: str | None = Query(None, alias="isActive", pattern=r"^(true|false)$"),
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> LessonPackageProductPageResponse:
    """查询私教课包产品列表：前台与管理员（LessonPackageProductService.list_lesson_package_products）。"""
    return LessonPackageProductResponse.from_page(
        logic.products.list_lesson_package_products(
            actor, _named_query(page, page_size, keyword, is_active),
        )
    )


@lesson_package_router.post("", response_model=LessonPackageProductResponse)
def create_lesson_package_product(
    payload: LessonPackageProductRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> LessonPackageProductResponse:
    """创建私教课包产品：仅管理员（LessonPackageProductService.create_lesson_package_product）。"""
    terms = LessonPackageProductTerms(
        name=payload.name, price=Decimal(payload.price),
        lesson_credits=payload.lesson_credits, valid_days=payload.valid_days,
    )
    return LessonPackageProductResponse.from_view(
        logic.products.create_lesson_package_product(actor, terms)
    )


@lesson_package_router.get("/{product_id}", response_model=LessonPackageProductResponse)
def get_lesson_package_product(
    product_id: BusinessId,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> LessonPackageProductResponse:
    """查询私教课包产品详情：前台与管理员（LessonPackageProductService.get_lesson_package_product）。"""
    return LessonPackageProductResponse.from_view(
        logic.products.get_lesson_package_product(actor, int(product_id))
    )


@lesson_package_router.put("/{product_id}", response_model=LessonPackageProductResponse)
def update_lesson_package_product(
    product_id: BusinessId,
    payload: LessonPackageProductRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> LessonPackageProductResponse:
    """修改私教课包产品条款：仅管理员（LessonPackageProductService.update_lesson_package_product）。"""
    terms = LessonPackageProductTerms(
        name=payload.name, price=Decimal(payload.price),
        lesson_credits=payload.lesson_credits, valid_days=payload.valid_days,
    )
    return LessonPackageProductResponse.from_view(
        logic.products.update_lesson_package_product(actor, int(product_id), terms)
    )


@lesson_package_router.post("/{product_id}/sale-enabled", response_model=LessonPackageProductResponse)
def set_lesson_package_product_sale_enabled(
    product_id: BusinessId,
    payload: ProductEnabledRequest,
    actor: Actor = Depends(get_current_actor),
    logic: LogicBundle = Depends(get_logic_bundle),
) -> LessonPackageProductResponse:
    """变更私教课包产品销售状态：仅管理员（LessonPackageProductService.set_lesson_package_product_sale_enabled）。"""
    return LessonPackageProductResponse.from_view(
        logic.products.set_lesson_package_product_sale_enabled(actor, int(product_id), payload.enabled)
    )
