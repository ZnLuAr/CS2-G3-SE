"""健身房卡产品服务。

权限在服务层校验：调用方传入的 actor 先经 AuthService.verify_actor 在当前事务内复核。
产品条款是"后续销售与赠送的快照来源"，创建后只改后续生效，不回溯历史卡。
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING

from src.db.gym_card_product_repo import GymCardProductRepository
from src.db.lesson_package_gift_rule_repo import LessonPackageGiftRuleRepository
from src.db.lesson_package_product_repo import LessonPackageProductRepository
from src.errors.business import (
    InvalidInputError,
    InvalidState,
    NotFoundError,
    PermissionDenied,
)
from src.errors.storage import StorageError
from src.models.contracts import (
    Actor,
    DurationGymCardProductTerms,
    DurationGymCardProductView,
    GymCardProductTerms,
    GymCardProductView,
    LessonPackageGiftRuleQuery,
    NamedQuery,
    Page,
    PageRequest,
    VisitGymCardProductTerms,
    VisitGymCardProductView,
)
from src.models.gym_card_product import (
    DurationGymCardProduct,
    GymCardProduct,
    VisitGymCardProduct,
)

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from src.services.auth_service import AuthService


# 创建、修改与启停只允许管理员；前台只能查询可销售产品。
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


class GymCardProductService:
    """健身房卡产品管理服务。"""

    def __init__(self, auth: AuthService) -> None:
        """接收共用身份校验服务。"""
        self._auth = auth

    def create_gym_card_product(
        self, session: Session, actor: Actor, terms: GymCardProductTerms
    ) -> GymCardProductView:
        """管理员输入按 kind 判别的完整条款，在同一事务创建根记录与对应子类型。

        名称、金额、天数或次数非法抛 InvalidInputError，越权抛 PermissionDenied。
        返回：GymCardProductView。数据变更由调用方 Logic 在本次事务中提交。
        身份复核锁定当前账号行并持有到事务结束；身份失效抛 AuthenticationError，
        数据库错误抛 StorageError，事务由 Logic 回滚。
        """
        current = self._auth.verify_actor(session, actor)
        _require_admin(current, "创建健身房卡产品")

        normalized = _normalize_terms(terms)
        products = GymCardProductRepository(session)
        if normalized.kind == "duration":
            child: DurationGymCardProduct | VisitGymCardProduct = products.create_duration(
                normalized
            )
        else:
            child = products.create_visit(normalized)

        root = products.get(child.product_id)
        if root is None:  # pragma: no cover - 刚写入必然可读
            raise StorageError("保存健身房卡产品失败")
        return _to_view(root, child)

    def update_gym_card_product(
        self,
        session: Session,
        actor: Actor,
        product_id: int,
        terms: GymCardProductTerms,
    ) -> GymCardProductView:
        """管理员输入产品编号与完整同种类条款，锁内更新后返回 GymCardProductView。

        新条款用于后续销售或赠送，不回溯历史卡；种类或字段非法抛 InvalidInputError，
        不存在抛 NotFoundError。
        先锁定目标产品行再写入，返回的根记录与条款取自写入后的锁定读。事务与锁由
        调用方 ProductLogic 持有，提交或回滚由它决定；重复提交相同条款按普通更新处理。
        """
        current = self._auth.verify_actor(session, actor)
        _require_admin(current, "修改健身房卡产品")

        target_id = _normalize_product_id(product_id)
        normalized = _normalize_terms(terms)

        products = GymCardProductRepository(session)
        root = products.lock(target_id)
        if root is None:
            raise NotFoundError("健身房卡产品不存在")
        if root.kind != normalized.kind:
            raise InvalidInputError("产品种类不能修改")

        if normalized.kind == "duration":
            child: DurationGymCardProduct | VisitGymCardProduct = (
                products.update_duration_terms(target_id, normalized)
            )
        else:
            child = products.update_visit_terms(target_id, normalized)

        # 回读用锁定读：更新时刻随本次写入变化，写入未改值时普通读会回到取锁前的快照。
        updated = products.lock(target_id)
        if updated is None:  # pragma: no cover - 本事务刚更新过该行
            raise StorageError("更新健身房卡产品失败")
        return _to_view(updated, child)

    def get_gym_card_product(
        self, session: Session, actor: Actor, product_id: int
    ) -> GymCardProductView:
        """输入产品编号，返回 GymCardProductView。

        前台查询可销售产品，管理员查询全部；不存在或不可见抛 NotFoundError，
        无查询权限抛 PermissionDenied，编号非法抛 InvalidInputError。
        子表缺少匹配条款或两种条款并存抛 StorageError（12.5.4）。只读，不加产品行锁；
        身份复核持有的账号行锁到调用方事务结束才释放。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role not in _PRODUCT_READ_ROLES:
            raise PermissionDenied("当前角色不能查询健身房卡产品")

        target_id = _normalize_product_id(product_id)
        products = GymCardProductRepository(session)
        root = products.get(target_id)
        if root is None or (current.role != "admin" and not root.is_sale_enabled):
            raise NotFoundError("健身房卡产品不存在")

        child = _read_terms(products, root)
        return _to_view(root, child)

    def list_gym_card_products(
        self, session: Session, actor: Actor, query: NamedQuery
    ) -> Page[GymCardProductView]:
        """输入名称、启用与分页条件，按 name ASC, id ASC 返回 Page[GymCardProductView]。

        前台范围限可销售产品，管理员可查全部；条件非法抛 InvalidInputError，
        无查询权限抛 PermissionDenied。当页某产品缺少匹配子表或两种条款并存时
        整个列表抛 StorageError（12.5.4）。只读，不加产品行锁。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role not in _PRODUCT_READ_ROLES:
            raise PermissionDenied("当前角色不能查询健身房卡产品")

        normalized = _normalize_query(query)
        if current.role != "admin":
            normalized = NamedQuery(
                keyword=normalized.keyword,
                is_active=True,
                paging=normalized.paging,
            )

        products = GymCardProductRepository(session)
        roots, total = products.list(normalized)

        # 两张子表都按当页全部编号批量读取，查询次数与只读匹配子表相同。
        # 相反种类的子表有行时，与详情路径一样视为持久化完整性错误（12.5.4）；
        # 子表外键 (product_id, kind) 让这一状态在正常路径上不可达，这是按合同保留的防御。
        all_ids = [root.id for root in roots]
        duration_terms = products.durations(all_ids)
        visit_terms = products.visits(all_ids)

        items: list[GymCardProductView] = []
        for root in roots:
            child: DurationGymCardProduct | VisitGymCardProduct | None
            opposite: DurationGymCardProduct | VisitGymCardProduct | None
            if root.kind == "duration":
                child = duration_terms.get(root.id)
                opposite = visit_terms.get(root.id)
            else:
                child = visit_terms.get(root.id)
                opposite = duration_terms.get(root.id)
            # 外键只保证子表行必有根记录，不保证根记录有子表行；缺行按 12.5.4 报完整性错误。
            if child is None:
                raise StorageError("健身房卡产品条款缺失")
            if opposite is not None:
                raise StorageError("健身房卡产品同时存在两种条款")
            items.append(_to_view(root, child))

        return Page(
            items=items,
            total=total,
            page=normalized.paging.page,
            page_size=normalized.paging.page_size,
        )

    def set_gym_card_product_sale_enabled(
        self, session: Session, actor: Actor, product_id: int, enabled: bool
    ) -> GymCardProductView:
        """管理员输入产品编号与布尔销售状态，锁内更新并返回 GymCardProductView。

        历史卡按发放快照处理；输入非法抛 InvalidInputError，不存在抛 NotFoundError。
        先锁定产品行再更新，返回的根记录与条款取自写入后的锁定读；事务由调用方
        ProductLogic 提交或回滚。重复设置同一状态不报错，返回当前视图。
        """
        current = self._auth.verify_actor(session, actor)
        _require_admin(current, "变更健身房卡产品销售状态")

        target_id = _normalize_product_id(product_id)
        flag = _normalize_enabled(enabled)

        products = GymCardProductRepository(session)
        if products.lock(target_id) is None:
            raise NotFoundError("健身房卡产品不存在")

        updated = products.set_sale_enabled(target_id, flag)
        child = _read_terms(products, updated, locked=True)
        return _to_view(updated, child)

    def set_gym_card_product_gift_enabled(
        self, session: Session, actor: Actor, product_id: int, enabled: bool
    ) -> GymCardProductView:
        """管理员输入期限卡产品编号与布尔赠送状态，锁内更新并返回 GymCardProductView。

        只有期限卡有赠送开关，其他种类抛 InvalidInputError；编号或布尔值非法抛
        InvalidInputError，不存在抛 NotFoundError，越权抛 PermissionDenied。
        重复设置同一状态不报错，返回当前视图；事务由调用方 ProductLogic 提交或回滚。
        停用时按合同 12.3.2 的两段步骤：先以普通查询解析仍启用、以该产品为奖励的
        赠卡规则；发现引用时在当前事务内按 lesson_package_product → gift_rule →
        gym_card_product 加锁复核（先锁触发课包产品避免逆序补锁），引用仍在则抛
        InvalidState；引用已消失则继续停用。普通查询无引用时，也在锁定健身卡产品
        之前以 lock_active_for_reward 锁定读复核一次：普通查询是等锁前的快照，复核
        非空说明并发事务刚启用了引用规则，直接抛 InvalidState（此时已持规则锁，
        不回头锁课包产品，避免逆序补锁；空结果上的锁定读会挡住并发的启用事务直到
        本事务提交）。锁定读非空与有引用路径的拒绝消息相同。kind 判断在加锁前完成，
        不需要锁。返回视图的根记录取锁定行：锁前的普通读只用于判断存在、种类和
        加锁范围，等锁期间其他事务提交的改写不在快照里。
        """
        current = self._auth.verify_actor(session, actor)
        _require_admin(current, "变更健身房卡产品赠送状态")

        target_id = _normalize_product_id(product_id)
        flag = _normalize_enabled(enabled)

        products = GymCardProductRepository(session)
        root = products.get(target_id)
        if root is None:
            raise NotFoundError("健身房卡产品不存在")
        if root.kind != "duration":
            raise InvalidInputError("只有期限卡产品可设置赠送状态")

        if flag:
            return _set_gift(products, target_id, True)

        trigger_ids = _find_active_reference_triggers(session, target_id)
        if not trigger_ids:
            # 普通查询无引用也要在写入前以锁定读复核：快照之后可能有事务启用了引用规则。
            referenced = LessonPackageGiftRuleRepository(session).lock_active_for_reward(target_id)
            if referenced:
                raise InvalidState(
                    f"仍有 {len(referenced)} 条启用的赠卡规则以该产品为奖励，请先停用相关规则"
                )
            return _set_gift(products, target_id, False)

        return _disable_with_reference_check(session, products, target_id, trigger_ids)


def _find_active_reference_triggers(session: Session, reward_product_id: int) -> list[int]:
    """普通一致性读解析仍以该产品为奖励的启用规则，返回去重升序的触发产品编号。

    用仓储既有 list 方法按奖励产品 + 启用筛选查询，读完全部引用：
    page_size 取上限 100，total 大于累计已读条数时继续读下一页直到读完。
    结束条件按累计已读条数判断：当页条数只在总条数整除页长时才等于 total，
    不能当结束依据；空页作为防御一并停止。
    """
    rules_repo = LessonPackageGiftRuleRepository(session)
    trigger_ids: set[int] = set()
    seen = 0
    page = 1
    while True:
        query = LessonPackageGiftRuleQuery(
            reward_gym_card_product_id=reward_product_id,
            is_active=True,
            paging=PageRequest(page=page, page_size=100),
        )
        rows, total = rules_repo.list(query)
        trigger_ids.update(row.trigger_product_id for row in rows)
        seen += len(rows)
        if seen >= total or not rows:
            break
        page += 1
    return sorted(trigger_ids)


def _set_gift(
    products: GymCardProductRepository,
    target_id: int,
    flag: bool,
) -> GymCardProductView:
    """启用或无引用停用时的单表路径：锁根记录 → 写子表赠送开关 → 回读视图。

    返回视图的根记录取 products.lock 返回的锁定行：锁定读是当前读，能看到等锁
    期间其他事务提交的销售状态或名称改写；锁前的普通读是快照，不用于组装视图。
    """
    locked_root = products.lock(target_id)
    if locked_root is None:  # pragma: no cover - 本事务前面刚读过该行，仓库没有删除产品的路径
        raise StorageError("变更健身房卡产品赠送状态失败")
    child = products.set_duration_gift_enabled(target_id, flag)
    return _to_view(locked_root, child)


def _disable_with_reference_check(
    session: Session,
    products: GymCardProductRepository,
    target_id: int,
    trigger_ids: list[int],
) -> GymCardProductView:
    """停用时发现引用：按全局锁序补锁后复核，再决定放行或拒绝。

    锁序为 lesson_package_product（触发产品按主键升序）→ gift_rule →
    gym_card_product（根记录与期限卡子表）；子表紧随根记录，与锁序要求一致。
    复核时引用已消失则继续停用（锁已取得，直接写入）；赠送资格已被另一事务
    停用时按幂等取向返回当前视图，不再写入。幂等分支与写入分支返回视图的
    根记录都取 products.lock 返回的锁定行，不用锁前的快照行。
    """
    package_repo = LessonPackageProductRepository(session)
    for trigger_product_id in trigger_ids:
        package_repo.lock(trigger_product_id)

    referenced = LessonPackageGiftRuleRepository(session).lock_active_for_reward(target_id)

    locked_root = products.lock(target_id)
    if locked_root is None:  # pragma: no cover - 本事务前面刚读过该行，仓库没有删除产品的路径
        raise StorageError("变更健身房卡产品赠送状态失败")
    child = products.lock_duration(target_id)

    if child is None:  # pragma: no cover - 外键保证子表存在
        raise StorageError("期限卡产品条款缺失")
    if not child.is_gift_enabled:
        # 另一事务已先停用赠送资格：返回当前视图，不重复写入。
        return _to_view(locked_root, child)
    if referenced:
        raise InvalidState(
            f"仍有 {len(referenced)} 条启用的赠卡规则以该产品为奖励，请先停用相关规则"
        )

    updated = products.set_duration_gift_enabled(target_id, False)
    return _to_view(locked_root, updated)


# ---------------- 内部工具 ----------------


def _require_admin(current: Actor, action: str) -> None:
    if current.role not in _PRODUCT_WRITE_ROLES:
        raise PermissionDenied(f"当前角色不能{action}")


def _read_terms(
    products: GymCardProductRepository,
    root: GymCardProduct,
    *,
    locked: bool = False,
) -> DurationGymCardProduct | VisitGymCardProduct:
    """按产品种类读取子表条款；缺失视为数据不一致。

    写路径（启停、修改之后的回读）传 locked=True 用当前读：服务事务的快照在取锁之前
    已经固定，普通读可能带回另一个管理员在本事务取锁前提交的旧条款。详情与列表不传，
    只用普通读，不在只读事务里加行锁。
    """
    if root.kind == "duration":
        child = (
            products.lock_duration(root.id)
            if locked
            else products.get_duration(root.id)
        )
    else:
        child = (
            products.lock_visit(root.id) if locked else products.get_visit(root.id)
        )
    if child is None:  # pragma: no cover - 缺子表行的详情路径由专用环境的 MySQL 用例覆盖
        raise StorageError("健身房卡产品条款缺失")
    return child


def _to_view(
    root: GymCardProduct,
    child: DurationGymCardProduct | VisitGymCardProduct,
) -> GymCardProductView:
    """把根记录与子表条款组装成对外视图。"""
    if root.kind == "duration":
        if not isinstance(child, DurationGymCardProduct):  # pragma: no cover
            raise StorageError("期限卡产品条款与种类不一致")
        return DurationGymCardProductView(
            kind="duration",
            id=root.id,
            terms=DurationGymCardProductTerms(
                kind="duration",
                name=root.name,
                price=root.price,
                valid_days=child.valid_days,
                start_policy=child.start_policy,
            ),
            is_sale_enabled=root.is_sale_enabled,
            is_gift_enabled=child.is_gift_enabled,
            created_at=root.created_at,
            updated_at=root.updated_at,
        )

    if not isinstance(child, VisitGymCardProduct):  # pragma: no cover
        raise StorageError("次卡产品条款与种类不一致")
    return VisitGymCardProductView(
        kind="visit",
        id=root.id,
        terms=VisitGymCardProductTerms(
            kind="visit",
            name=root.name,
            price=root.price,
            total_entries=child.total_entries,
        ),
        is_sale_enabled=root.is_sale_enabled,
        created_at=root.created_at,
        updated_at=root.updated_at,
    )


def _normalize_terms(terms: GymCardProductTerms) -> GymCardProductTerms:
    """校验并规范化产品条款；只返回允许入库的值。"""
    if isinstance(terms, DurationGymCardProductTerms):
        name = _normalize_name(terms.name)
        price = _normalize_price(terms.price)
        valid_days = _normalize_positive_int(terms.valid_days, "有效天数")
        if terms.start_policy not in ("immediate", "append"):
            raise InvalidInputError("生效策略不合法")
        return DurationGymCardProductTerms(
            kind="duration",
            name=name,
            price=price,
            valid_days=valid_days,
            start_policy=terms.start_policy,
        )

    if isinstance(terms, VisitGymCardProductTerms):
        name = _normalize_name(terms.name)
        price = _normalize_price(terms.price)
        total_entries = _normalize_positive_int(terms.total_entries, "总入场次数")
        return VisitGymCardProductTerms(
            kind="visit", name=name, price=price, total_entries=total_entries
        )

    raise InvalidInputError("产品条款格式不合法")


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
