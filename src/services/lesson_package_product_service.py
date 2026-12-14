"""私教课包产品服务。

权限在服务层校验：调用方传入的 actor 先经 AuthService.verify_actor 在当前事务内复核。
课包产品的创建、修改、详情、列表和销售启停与健身房卡产品保持相同的返回类型、
分页与异常合同；赠卡规则的创建、替换与启停是写操作，在锁内按
lesson_package_product → gift_rule → gym_card_product 的固定顺序取得行锁；
两个查询只做一致性读，不加规则行与产品行锁。
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING

from src.db.gym_card_product_repo import GymCardProductRepository
from src.db.lesson_package_gift_rule_repo import LessonPackageGiftRuleRepository
from src.db.lesson_package_product_repo import LessonPackageProductRepository
from src.errors.business import (
    ConflictError,
    InvalidInputError,
    InvalidState,
    NotFoundError,
    PermissionDenied,
)
from src.errors.storage import StorageError
from src.models.contracts import (
    Actor,
    GiftRuleRevisionInput,
    LessonPackageGiftRuleInput,
    LessonPackageGiftRuleQuery,
    LessonPackageGiftRuleView,
    LessonPackageProductTerms,
    LessonPackageProductView,
    MAX_GIFT_REWARD_QUANTITY,
    NamedQuery,
    Page,
    PageRequest,
)
from src.models.lesson_package_gift_rule import LessonPackageGiftRule
from src.models.lesson_package_product import LessonPackageProduct

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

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
        """管理员输入规则编号，返回固定版本的 LessonPackageGiftRuleView。

        规则详情属管理功能，仅管理员可查（合同 12.3.3）；编号非法抛 InvalidInputError，
        不存在抛 NotFoundError，越权抛 PermissionDenied。只读，不加规则行锁与产品行锁；
        身份复核持有的账号行锁到调用方事务结束才释放。
        """
        current = self._auth.verify_actor(session, actor)
        _require_admin(current, "查询赠卡规则")

        target_id = _normalize_rule_id(rule_id)
        rule = LessonPackageGiftRuleRepository(session).get(target_id)
        if rule is None:
            raise NotFoundError("赠卡规则不存在")
        return _to_gift_view(rule)

    def list_gift_rules(
        self, session: Session, actor: Actor, query: LessonPackageGiftRuleQuery
    ) -> Page[LessonPackageGiftRuleView]:
        """管理员输入触发产品、奖励产品、启用与分页条件，返回 Page[LessonPackageGiftRuleView]。

        排序与分页由仓储按 trigger_product_id ASC, version DESC, id DESC 固定；
        非法条件抛 InvalidInputError，越权抛 PermissionDenied。只读，不加规则行锁与
        产品行锁；身份复核持有的账号行锁到调用方事务结束才释放。
        """
        current = self._auth.verify_actor(session, actor)
        _require_admin(current, "查询赠卡规则")

        normalized = _normalize_gift_query(query)
        rows, total = LessonPackageGiftRuleRepository(session).list(normalized)
        return Page(
            items=[_to_gift_view(rule) for rule in rows],
            total=total,
            page=normalized.paging.page,
            page_size=normalized.paging.page_size,
        )

    def create_gift_rule(
        self, session: Session, actor: Actor, data: LessonPackageGiftRuleInput
    ) -> LessonPackageGiftRuleView:
        """管理员输入触发课包、奖励期限卡、数量与激活策略，创建版本 1 并返回 View。

        在当前事务内按 lesson_package_product → gift_rule → gym_card_product 加锁：
        先锁触发课包产品，再锁该触发产品全部规则（已有任何版本即拒绝，版本只能经
        replace_gift_rule 递增），最后锁奖励期限卡产品并复核 kind 与赠送资格。
        新版本默认启用（表默认 is_active=TRUE，且不存在并存版本）。
        触发课包或奖励产品不存在抛 NotFoundError，奖励产品不是期限卡或未启用赠送资格、
        触发课包已停售抛 InvalidState，重复创建抛 ConflictError，输入非法抛
        InvalidInputError，越权抛 PermissionDenied。写入由 Logic 统一提交。
        """
        current = self._auth.verify_actor(session, actor)
        _require_admin(current, "创建赠卡规则")

        normalized = _normalize_gift_input(data)
        products = LessonPackageProductRepository(session)
        rules_repo = LessonPackageGiftRuleRepository(session)

        trigger = products.lock(normalized.trigger_product_id)
        if trigger is None:
            raise NotFoundError("触发课包产品不存在")

        rules = rules_repo.lock_versions_for_trigger(normalized.trigger_product_id)
        if rules:
            raise ConflictError("该课包产品已存在赠卡规则版本，请使用替换功能")

        card_products = GymCardProductRepository(session)
        root = card_products.lock(normalized.reward_gym_card_product_id)
        if root is None:
            raise NotFoundError("奖励产品不存在")
        if root.kind != "duration":
            raise InvalidState("奖励产品必须是期限卡产品")
        child = card_products.lock_duration(normalized.reward_gym_card_product_id)
        if child is None:  # pragma: no cover - 外键保证子表存在
            raise StorageError("期限卡产品条款缺失")
        if not child.is_gift_enabled:
            raise InvalidState("奖励产品未启用赠送资格")

        if not trigger.is_sale_enabled:
            raise InvalidState("触发课包产品已停售，不能创建启用的赠卡规则")

        created = rules_repo.create_version(normalized, version=1, is_active=True)
        return _to_gift_view(created)

    def replace_gift_rule(
        self,
        session: Session,
        actor: Actor,
        rule_id: int,
        data: GiftRuleRevisionInput,
    ) -> LessonPackageGiftRuleView:
        """管理员输入旧规则编号与完整奖励条款，沿同一触发产品创建下一版本并停用原版本。

        先普通读原规则取得触发产品（不先锁规则行，避免对课包产品逆序补锁），再按
        lesson_package_product → gift_rule → gym_card_product 加锁。新版本继承原版本的
        启用状态，取锁定当前读的行（等锁期间原版本状态可能被并发事务改变）；版本号
        比较同样用锁内行（版本列不可变，统一取值来源）。锁定读集合里找不到原规则行
        抛 StorageError。停用原版本与写入新版本在同一事务内（先 UPDATE 后 INSERT，
        避免生成列唯一约束冲突）。原版本处于启用状态而触发课包已停售时，替换出
        启用的版本视同启用规则，抛 InvalidState（可先停用原版本再替换）；原版本
        已停用时新版本也是停用，不受此限。规则或奖励产品不存在抛 NotFoundError，
        触发课包已停售、奖励产品不是期限卡或未启用赠送资格抛 InvalidState，对历史
        版本替换抛 ConflictError，输入非法抛 InvalidInputError，越权抛
        PermissionDenied。写入由 Logic 统一提交。
        """
        current = self._auth.verify_actor(session, actor)
        _require_admin(current, "替换赠卡规则")

        target_id = _normalize_rule_id(rule_id)
        normalized_revision = _normalize_gift_revision(data)
        products = LessonPackageProductRepository(session)
        rules_repo = LessonPackageGiftRuleRepository(session)

        original = rules_repo.get(target_id)
        if original is None:
            raise NotFoundError("赠卡规则不存在")

        trigger = products.lock(original.trigger_product_id)
        if trigger is None:  # pragma: no cover - 外键保证产品存在
            raise StorageError("触发课包产品缺失")

        versions = rules_repo.lock_versions_for_trigger(original.trigger_product_id)
        # 当前规则行取自锁定读集合：普通读 original 在等锁前建快照，启用状态是旧值。
        locked_original = next(
            (rule for rule in versions if rule.id == target_id), None
        )
        if locked_original is None:  # pragma: no cover - 规则行不会被并发删除
            raise StorageError("赠卡规则不存在")
        new_version = max(rule.version for rule in versions) + 1
        if locked_original.version != new_version - 1:
            raise ConflictError("只能替换最新版本的赠卡规则")

        card_products = GymCardProductRepository(session)
        root = card_products.lock(normalized_revision.reward_gym_card_product_id)
        if root is None:
            raise NotFoundError("奖励产品不存在")
        if root.kind != "duration":
            raise InvalidState("奖励产品必须是期限卡产品")
        child = card_products.lock_duration(normalized_revision.reward_gym_card_product_id)
        if child is None:  # pragma: no cover - 外键保证子表存在
            raise StorageError("期限卡产品条款缺失")
        if not child.is_gift_enabled:
            raise InvalidState("奖励产品未启用赠送资格")

        if locked_original.is_active and not trigger.is_sale_enabled:
            raise InvalidState(
                "触发课包产品已停售，不能替换出启用的赠卡规则，请先停用原版本再替换"
            )

        rules_repo.set_active(target_id, False)
        created = rules_repo.create_version(
            LessonPackageGiftRuleInput(
                trigger_product_id=original.trigger_product_id,
                reward_gym_card_product_id=normalized_revision.reward_gym_card_product_id,
                reward_quantity=normalized_revision.reward_quantity,
                activation_policy=normalized_revision.activation_policy,
            ),
            version=new_version,
            is_active=locked_original.is_active,
        )
        return _to_gift_view(created)

    def set_gift_rule_active(
        self, session: Session, actor: Actor, rule_id: int, active: bool
    ) -> LessonPackageGiftRuleView:
        """管理员输入规则编号与布尔状态，返回目标规则的最新 View。

        先普通读目标规则取得触发产品（不先锁规则行，避免对课包产品逆序补锁），再按
        lesson_package_product → gift_rule → gym_card_product 加锁并锁定该触发产品
        全部规则；幂等判断、返回视图与后续启用检查的奖励产品编号都取锁定当前读的
        规则行，不用普通读快照。启用时拒绝与另一启用版本并存（ConflictError），并复核
        触发课包产品可销售、奖励产品为允许赠送的期限卡；停用只锁产品与规则，不锁
        奖励产品。目标已是该状态时直接返回当前 View，不写入（幂等）。规则不存在抛
        NotFoundError，启用时另一版本已启用抛 ConflictError，触发课包已停售、奖励产品
        不存在或不可赠送抛 InvalidState，输入非法抛 InvalidInputError，越权抛
        PermissionDenied。写入由 Logic 统一提交。
        """
        current = self._auth.verify_actor(session, actor)
        _require_admin(current, "启停赠卡规则")

        target_id = _normalize_rule_id(rule_id)
        flag = _normalize_enabled(active)
        products = LessonPackageProductRepository(session)
        rules_repo = LessonPackageGiftRuleRepository(session)

        target = rules_repo.get(target_id)
        if target is None:
            raise NotFoundError("赠卡规则不存在")

        trigger = products.lock(target.trigger_product_id)
        if trigger is None:  # pragma: no cover - 外键保证产品存在
            raise StorageError("触发课包产品缺失")

        versions = rules_repo.lock_versions_for_trigger(target.trigger_product_id)
        # 当前规则行取自锁定读集合：幂等判断、返回视图与后续启用检查都用它，
        # 普通读 target 是等锁前的快照，启用状态在等锁期间可能已被并发事务改变。
        locked_target = next((rule for rule in versions if rule.id == target_id), None)
        if locked_target is None:  # pragma: no cover - 规则行不会被并发删除
            raise StorageError("赠卡规则不存在")

        # 幂等判断用锁定当前读的行：普通读是等锁前的快照，锁内状态可能已被并发事务改变。
        if not flag:
            if not locked_target.is_active:
                return _to_gift_view(locked_target)
            return _to_gift_view(rules_repo.set_active(target_id, False))

        if locked_target.is_active:
            # 目标已是启用状态：重复启用按空操作处理，不复查并存与资格，也不锁奖励产品。
            return _to_gift_view(locked_target)

        other_active = [
            rule for rule in versions if rule.is_active and rule.id != target_id
        ]
        if other_active:
            raise ConflictError("该课包产品已有启用的赠卡规则版本")

        if not trigger.is_sale_enabled:
            raise InvalidState("触发课包产品已停售，不能启用赠卡规则")

        card_products = GymCardProductRepository(session)
        root = card_products.lock(locked_target.reward_gym_card_product_id)
        if root is None or root.kind != "duration":
            raise InvalidState("奖励产品不存在或已不可赠送")
        child = card_products.lock_duration(locked_target.reward_gym_card_product_id)
        if child is None:  # pragma: no cover - 外键保证子表存在
            raise StorageError("期限卡产品条款缺失")
        if not child.is_gift_enabled:
            raise InvalidState("奖励产品未启用赠送资格")

        return _to_gift_view(rules_repo.set_active(target_id, True))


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


def _normalize_rule_id(rule_id: int) -> int:
    """规则编号必须是 1 到 2^63-1 的整数，且不接受 bool。"""
    if type(rule_id) is not int or not 1 <= rule_id <= _MAX_INT64:
        raise InvalidInputError("规则编号不合法")
    return rule_id


def _normalize_gift_policy(
    reward_gym_card_product_id: int, reward_quantity: int, activation_policy: str
) -> tuple[int, int, str]:
    """校验奖励产品编号、数量与激活策略。

    奖励数量取 1 到 MAX_GIFT_REWARD_QUANTITY 的整数，不接受 bool；
    激活策略为 immediate 时数量必须为 1。
    """
    reward_id = _normalize_product_id(reward_gym_card_product_id)
    quantity = reward_quantity
    if type(quantity) is not int or not 1 <= quantity <= MAX_GIFT_REWARD_QUANTITY:
        raise InvalidInputError(f"奖励数量必须是 1 到 {MAX_GIFT_REWARD_QUANTITY} 的整数")
    if activation_policy not in ("immediate", "append"):
        raise InvalidInputError("激活策略不合法")
    if activation_policy == "immediate" and quantity != 1:
        raise InvalidInputError("激活策略为 immediate 时奖励数量必须为 1")
    return reward_id, quantity, activation_policy


def _normalize_gift_input(data: LessonPackageGiftRuleInput) -> LessonPackageGiftRuleInput:
    """校验并规范化创建赠卡规则的输入；只返回允许入库的值。"""
    if not isinstance(data, LessonPackageGiftRuleInput):
        raise InvalidInputError("赠卡规则条款格式不合法")

    trigger_id = _normalize_product_id(data.trigger_product_id)
    reward_id, quantity, policy = _normalize_gift_policy(
        data.reward_gym_card_product_id, data.reward_quantity, data.activation_policy
    )
    return LessonPackageGiftRuleInput(
        trigger_product_id=trigger_id,
        reward_gym_card_product_id=reward_id,
        reward_quantity=quantity,
        activation_policy=policy,
    )


def _normalize_gift_revision(data: GiftRuleRevisionInput) -> GiftRuleRevisionInput:
    """校验并规范化替换赠卡规则的输入；触发产品沿原规则，不在输入内。"""
    if not isinstance(data, GiftRuleRevisionInput):
        raise InvalidInputError("赠卡规则条款格式不合法")

    reward_id, quantity, policy = _normalize_gift_policy(
        data.reward_gym_card_product_id, data.reward_quantity, data.activation_policy
    )
    return GiftRuleRevisionInput(
        reward_gym_card_product_id=reward_id,
        reward_quantity=quantity,
        activation_policy=policy,
    )


def _normalize_gift_query(query: LessonPackageGiftRuleQuery) -> LessonPackageGiftRuleQuery:
    """校验赠卡规则查询条件与分页；页码从 1 开始，每页 1 至 100 条。"""
    if not isinstance(query, LessonPackageGiftRuleQuery):
        raise InvalidInputError("查询条件格式不合法")

    trigger_id = query.trigger_product_id
    if trigger_id is not None:
        trigger_id = _normalize_product_id(trigger_id)
    reward_id = query.reward_gym_card_product_id
    if reward_id is not None:
        reward_id = _normalize_product_id(reward_id)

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

    return LessonPackageGiftRuleQuery(
        trigger_product_id=trigger_id,
        reward_gym_card_product_id=reward_id,
        is_active=query.is_active,
        paging=PageRequest(page=page, page_size=page_size),
    )


def _to_gift_view(rule: LessonPackageGiftRule) -> LessonPackageGiftRuleView:
    """把赠卡规则存储模型组装成对外视图。"""
    return LessonPackageGiftRuleView(
        id=rule.id,
        trigger_product_id=rule.trigger_product_id,
        reward_gym_card_product_id=rule.reward_gym_card_product_id,
        reward_quantity=rule.reward_quantity,
        activation_policy=rule.activation_policy,
        version=rule.version,
        is_active=rule.is_active,
        created_at=rule.created_at,
        updated_at=rule.updated_at,
    )
