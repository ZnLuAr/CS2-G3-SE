"""销售领域服务：销售健身房卡、期限卡接续、私教课包（含赠卡）与订单查询。

权限与业务规则在本层校验；写操作不提交，数据变更由调用方 SalesLogic 在
本次事务中提交或回滚（合同 12.4.1）。写入口按合同 12.7 实现幂等：预查用
普通读，取得全部业务行锁后以锁定当前读复核 `operation_records`，命中回放
已提交结果；`request_id` 上的唯一约束冲突原样穿出，由 Logic 换新事务回放。
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from src.db.gift_grant_repo import GiftGrantRepository
from src.db.gym_card_product_repo import GymCardProductRepository
from src.db.gym_card_repo import GymCardRepository
from src.db.lesson_package_gift_rule_repo import LessonPackageGiftRuleRepository
from src.db.lesson_package_product_repo import LessonPackageProductRepository
from src.db.lesson_package_repo import LessonPackageRepository
from src.db.member_repo import MemberRepository
from src.db.operation_repo import OperationRepository
from src.db.payment_repo import PaymentRepository
from src.db.sale_item_repo import SaleItemRepository
from src.db.sale_order_repo import SaleOrderRepository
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
    DateWindow,
    DurationGymCardView,
    GiftedDurationGymCardCreate,
    GiftGrantView,
    GiftRuleSnapshot,
    GymCardSaleInput,
    GymCardSaleItemProductSnapshot,
    GymCardSaleResultView,
    LessonPackageCreate,
    LessonPackageSaleInput,
    LessonPackageSaleItemProductSnapshot,
    LessonPackageSaleResultView,
    LessonPackageView,
    MAX_GIFT_REWARD_QUANTITY,
    Page,
    PageRequest,
    PaymentView,
    PurchasedDurationGymCardCreate,
    PurchasedVisitGymCardCreate,
    RewardGymCardProductSnapshot,
    SaleOrderDetailView,
    SaleOrderQuery,
    SaleOrderView,
    SaleItemView,
    VisitGymCardView,
)
from src.services.auth_service import AuthService
from src.services.validation import require_positive_id, require_timestamp

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from src.models.gift_grant import GiftGrant
    from src.models.gym_card import GymCardAggregate
    from src.models.lesson_package import LessonPackage
    from src.models.operation import OperationRecord
    from src.models.payment import Payment
    from src.models.sale_item import SaleItem
    from src.models.sale_order import SaleOrder, SaleOrderAggregate

# 可以办理销售与查询销售订单的角色；会员与教练不能办理（合同 12.8.2）。
_SALE_ROLES = ("receptionist", "admin")
_PAYMENT_METHODS = ("cash", "card", "transfer")
_SALE_KINDS = ("gym_card", "lesson_package")


class SalesService:
    """销售领域服务；actor 先经 AuthService.verify_actor 在当前事务内复核。

    写操作不提交：数据变更由调用方 Logic 在本次事务中提交或回滚。
    """

    def __init__(self, auth: AuthService, *, timezone_name: str) -> None:
        """接收共用身份校验服务与门店时区名称。

        门店时区用于把 UTC 当前时刻换算成门店业务日期：接续销售的起点、
        即时生效卡的开始日与课包的 valid_from 都按门店当天计算。
        """
        self._auth = auth
        self._timezone = ZoneInfo(timezone_name)

    # ---------------- 写入口：销售健身房卡 ----------------

    def sell_gym_card(
        self,
        session: Session,
        actor: Actor,
        data: GymCardSaleInput,
        request_id: str,
    ) -> GymCardSaleResultView:
        """销售一张健身房卡（期限卡或次卡），幂等（合同 12.3.5）。

        相同 request_id、相同操作者与相同内容重试时返回原结果，不重复销售。
        订单、销售项目、卡与收款在同一事务写入；期限卡接续销售先锁定会员
        全部未作废期限卡再读最大到期日，避免并发事务在读取与锁定之间插入
        更远到期的卡。
        返回：GymCardSaleResultView。数据变更由调用方 Logic 提交。
        异常：InvalidInputError 输入不合法；PermissionDenied 角色不允许；
        NotFoundError 会员或产品不存在；InvalidState 会员已归档或产品停售；
        ConflictError 请求编号已被其他内容使用；StorageError 原记录不完整，
        或产品有效期天数超出可表示的日期范围。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role not in _SALE_ROLES:
            raise PermissionDenied("当前角色无权办理销售")

        canonical = normalize_request_id(request_id)
        self._validate_sale_input(
            data, GymCardSaleInput, "gym_card_product_id", "产品编号",
        )
        payload_hash = _payload_hash({
            "member_id": data.member_id,
            "gym_card_product_id": data.gym_card_product_id,
            "method": data.method,
        })

        operations = OperationRepository(session)
        existing = operations.get_by_request(canonical)
        if existing is not None:
            return self._replay_gym_card(session, existing, current, payload_hash)

        member = self._lock_active_member(session, data.member_id)
        root, duration, visit = self._lock_gym_card_product(
            session, data.gym_card_product_id,
        )

        # 接续销售先锁会员全部未作废期限卡再读最大到期日，避免并发事务在
        # 读取与锁定之间插入更远到期的卡；次卡与 immediate 不进入日期接续，
        # 两个方法都不调用。
        latest_term_end = None
        if duration is not None and duration.start_policy == "append":
            gym_cards = GymCardRepository(session)
            gym_cards.lock_member_duration_cards_affecting_start(data.member_id)
            latest_term_end = gym_cards.latest_term_end_locked(data.member_id)

        locked = operations.get_by_request_for_update(canonical)
        if locked is not None:
            return self._replay_gym_card(session, locked, current, payload_hash)

        # 全部业务锁取得后只生成一次当前时刻（合同 12.4.2）。
        now_utc = datetime.now(timezone.utc)
        business_date = now_utc.astimezone(self._timezone).date()

        order = SaleOrderRepository(session).create(
            member_id=data.member_id, kind="gym_card", total_amount=root.price,
            sold_at=now_utc, operator_id=current.account_id,
        )
        item = SaleItemRepository(session).create_gym_card_item(
            order.id, data.member_id, data.gym_card_product_id,
            GymCardSaleItemProductSnapshot(product_name=root.name), root.price,
        )

        if duration is not None:
            valid_from = (
                business_date if duration.start_policy == "immediate"
                else max(business_date, latest_term_end or business_date)
            )
            # 有效期不含开始当天：从 valid_from 起第 valid_days 天过期
            # （合同 12.2.3）。
            valid_until = _add_valid_days(valid_from, duration.valid_days)
            card = GymCardRepository(session).create_purchased_duration(
                PurchasedDurationGymCardCreate(
                    member_id=data.member_id, product_id=root.id,
                    purchase_sale_item_id=item.id, name=root.name,
                    valid_days=duration.valid_days,
                    start_policy=duration.start_policy,
                    valid_from=valid_from, valid_until=valid_until,
                    status="active",
                ),
            )
        else:
            card = GymCardRepository(session).create_purchased_visit(
                PurchasedVisitGymCardCreate(
                    member_id=data.member_id, product_id=root.id,
                    purchase_sale_item_id=item.id, name=root.name,
                    total_entries=visit.total_entries,
                    remaining_entries=visit.total_entries,
                    status="active",
                ),
            )

        payment = PaymentRepository(session).create(
            sale_order_id=order.id, member_id=data.member_id,
            amount=root.price, method=data.method,
            paid_at=now_utc, operator_id=current.account_id,
        )
        operations.create(
            request_id=canonical, actor_id=current.account_id,
            operation="sell_gym_card", payload_hash=payload_hash,
            result_id=order.id,
        )
        return GymCardSaleResultView(
            order=_order_view(order),
            item=_item_view(item, data.gym_card_product_id),
            payment=_payment_view(payment),
            card=_card_view(card),
        )

    # ---------------- 写入口：销售私教课包 ----------------

    def sell_lesson_package(
        self,
        session: Session,
        actor: Actor,
        data: LessonPackageSaleInput,
        request_id: str,
    ) -> LessonPackageSaleResultView:
        """销售一个私教课包，按启用的赠卡规则同事务发赠卡，幂等（合同 12.3.5）。

        赠卡不产生第二笔收款；append 规则的多张赠卡在订单内逐张接续、不重叠。
        返回：LessonPackageSaleResultView。数据变更由调用方 Logic 提交。
        异常：InvalidInputError 输入不合法；PermissionDenied 角色不允许；
        NotFoundError 会员或产品不存在；InvalidState 会员已归档、产品停售、
        启用规则引用了不允许赠送的产品，或启用规则的奖励数量超过上限；
        ConflictError 请求编号已被其他内容使用；StorageError 原记录或赠卡规则
        引用的产品不完整，或产品有效期天数超出可表示的日期范围。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role not in _SALE_ROLES:
            raise PermissionDenied("当前角色无权办理销售")

        canonical = normalize_request_id(request_id)
        self._validate_sale_input(
            data, LessonPackageSaleInput, "lesson_package_product_id", "产品编号",
        )
        payload_hash = _payload_hash({
            "member_id": data.member_id,
            "lesson_package_product_id": data.lesson_package_product_id,
            "method": data.method,
        })

        operations = OperationRepository(session)
        existing = operations.get_by_request(canonical)
        if existing is not None:
            return self._replay_lesson_package(session, existing, current, payload_hash)

        member = self._lock_active_member(session, data.member_id)
        products = LessonPackageProductRepository(session)
        product = products.lock(data.lesson_package_product_id)
        if product is None:
            raise NotFoundError("产品不存在")
        if not product.is_sale_enabled:
            raise InvalidState("产品已停售")

        rule = LessonPackageGiftRuleRepository(session).lock_active_for_trigger(
            data.lesson_package_product_id,
        )
        reward_root = None
        reward_duration = None
        if rule is not None:
            # 上限实行前存下的规则可能超过奖励数量上限（合同 12.3.3 的取值范围）：
            # 按锁内看到的规则拒绝，不写任何数据。
            if rule.reward_quantity > MAX_GIFT_REWARD_QUANTITY:
                raise InvalidState("启用的赠卡规则奖励数量超过上限，不能用于销售")
            # 锁内复核奖励产品仍允许赠送：这是「赠送停用先普通查询再锁定复核」
            # 留下的并发窗口的兜底（合同 12.3.2）。奖励产品的两个启用状态互相
            # 独立（合同 12.3.2）：is_sale_enabled=False 只阻止直接销售，这里
            # 不检查它，只要求是允许赠送的期限卡产品。
            products = GymCardProductRepository(session)
            reward_root = products.lock(rule.reward_gym_card_product_id)
            if reward_root is None:
                # 启用规则引用的产品行不存在，是外键约束下的完整性错误。
                raise StorageError("赠卡规则引用的健身房卡产品不存在")
            if reward_root.kind != "duration":
                raise InvalidState("启用的赠卡规则引用了不允许赠送的健身房卡产品")
            reward_duration = products.lock_duration(rule.reward_gym_card_product_id)
            if reward_duration is None or not reward_duration.is_gift_enabled:
                raise InvalidState("启用的赠卡规则引用了不允许赠送的健身房卡产品")

        # append 规则的赠卡进入日期接续；immediate 不查询（合同 12.3.5 步骤 6）。
        latest_term_end = None
        if rule is not None and rule.activation_policy == "append":
            gym_cards = GymCardRepository(session)
            gym_cards.lock_member_duration_cards_affecting_start(data.member_id)
            latest_term_end = gym_cards.latest_term_end_locked(data.member_id)

        locked = operations.get_by_request_for_update(canonical)
        if locked is not None:
            return self._replay_lesson_package(session, locked, current, payload_hash)

        now_utc = datetime.now(timezone.utc)
        business_date = now_utc.astimezone(self._timezone).date()

        order = SaleOrderRepository(session).create(
            member_id=data.member_id, kind="lesson_package",
            total_amount=product.price, sold_at=now_utc,
            operator_id=current.account_id,
        )
        item = SaleItemRepository(session).create_lesson_package_item(
            order.id, data.member_id, data.lesson_package_product_id,
            LessonPackageSaleItemProductSnapshot(product_name=product.name),
            product.price,
        )
        package = LessonPackageRepository(session).create(
            LessonPackageCreate(
                member_id=data.member_id, product_id=product.id,
                purchase_sale_item_id=item.id, name=product.name,
                total_lessons=product.lesson_credits,
                remaining_lessons=product.lesson_credits,
                reserved_lessons=0, status="active",
                valid_from=business_date,
                valid_until=(
                    _add_valid_days(business_date, product.valid_days)
                    if product.valid_days is not None else None
                ),
            ),
        )
        # 全流程只收一次款：赠卡不产生第二笔付款（PKG-04）。
        payment = PaymentRepository(session).create(
            sale_order_id=order.id, member_id=data.member_id,
            amount=product.price, method=data.method,
            paid_at=now_utc, operator_id=current.account_id,
        )

        grants: list[GiftGrant] = []
        gifted_cards: list[GymCardAggregate] = []
        if rule is not None:
            # 快照取本事务锁内看到的产品行；append 多张从门店当天或会员当前
            # 最大到期日逐张接续，immediate 只有一张从门店当天开始。
            cursor = (
                business_date if rule.activation_policy == "immediate"
                else max(business_date, latest_term_end or business_date)
            )
            gym_cards = GymCardRepository(session)
            for sequence in range(1, rule.reward_quantity + 1):
                grant = GiftGrantRepository(session).create(
                    trigger_sale_item_id=item.id, member_id=data.member_id,
                    trigger_product_id=data.lesson_package_product_id,
                    gift_rule_snapshot=GiftRuleSnapshot(
                        gift_rule_id=rule.id,
                        reward_gym_card_product_id=rule.reward_gym_card_product_id,
                        version=rule.version,
                        activation_policy=rule.activation_policy,
                    ),
                    reward_product_snapshot=RewardGymCardProductSnapshot(
                        product_name=reward_root.name,
                        valid_days=reward_duration.valid_days,
                    ),
                    sequence=sequence, granted_at=now_utc,
                )
                valid_from = cursor
                valid_until = _add_valid_days(cursor, reward_duration.valid_days)
                card = gym_cards.create_gifted_duration(
                    GiftedDurationGymCardCreate(
                        member_id=data.member_id, product_id=reward_root.id,
                        gift_grant_id=grant.id, name=reward_root.name,
                        valid_days=reward_duration.valid_days,
                        start_policy=rule.activation_policy,
                        valid_from=valid_from, valid_until=valid_until,
                        status="active",
                    ),
                )
                grants.append(grant)
                gifted_cards.append(card)
                cursor = valid_until

        operations.create(
            request_id=canonical, actor_id=current.account_id,
            operation="sell_lesson_package", payload_hash=payload_hash,
            result_id=order.id,
        )
        cards_by_grant = {
            card.card.gift_grant_id: card for card in gifted_cards
        }
        return LessonPackageSaleResultView(
            order=_order_view(order),
            item=_item_view(item, data.lesson_package_product_id),
            payment=_payment_view(payment),
            package=_package_view(package, order.id, item.id),
            gift_grants=tuple(
                _grant_view(grant, order.id, cards_by_grant[grant.id].card.id)
                for grant in grants
            ),
            gifted_cards=tuple(_card_view(card) for card in gifted_cards),
        )

    # ---------------- 读入口：订单详情与列表 ----------------

    def get_sale_order(
        self, session: Session, actor: Actor, sale_order_id: int,
    ) -> SaleOrderDetailView:
        """查询销售订单详情（合同 12.3.5）。

        会员只能查本人订单；前台与管理员可查全部；教练无权查询。
        会员先按编号读订单主行判断归属，越权的订单与不存在的一样
        按不存在处理，不装载付款与权益。
        返回：SaleOrderDetailView。不修改业务数据。
        异常：InvalidInputError 订单编号不合法；PermissionDenied 角色不允许；
        NotFoundError 订单不存在或对会员不可见（同一消息，不泄露存在性）；
        StorageError 订单存在但持久化不完整（例如缺少收款记录、
        赠送记录缺少对应的赠卡）。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role == "coach":
            raise PermissionDenied("当前角色无权查询销售订单")
        require_positive_id(sale_order_id, "订单编号")

        repo = SaleOrderRepository(session)
        if current.role == "member":
            # 会员先只读订单主行判断归属：别人的订单与不存在的一样按不存在处理，
            # 不在判断归属之前装载付款与权益。
            order = repo.get(sale_order_id)
            if order is None or order.member_id != current.member_id:
                raise NotFoundError("订单不存在")
        aggregate = repo.get_detail(sale_order_id)
        if aggregate is None:
            raise NotFoundError("订单不存在")
        return self._detail_view(aggregate)

    def list_sale_orders(
        self, session: Session, actor: Actor, query: SaleOrderQuery,
    ) -> Page[SaleOrderView]:
        """按条件分页查询销售订单（合同 12.3.5）。

        会员未传 member_id 时按本人查询；显式传他人编号抛 NotFoundError
        （与详情同一消息，不做静默改写）；前台与管理员不做范围限制。
        返回：按 sold_at DESC, id DESC 稳定排序的 Page[SaleOrderView]。
        异常：InvalidInputError 筛选或分页参数不合法；PermissionDenied 角色
        不允许；NotFoundError 会员显式查询他人订单。
        """
        current = self._auth.verify_actor(session, actor)
        if current.role == "coach":
            raise PermissionDenied("当前角色无权查询销售订单")
        scoped = _validate_sale_order_query(query)

        if current.role == "member":
            if current.member_id is None:
                raise PermissionDenied("当前登录身份缺少会员档案")
            if query.member_id is not None and query.member_id != current.member_id:
                raise NotFoundError("订单不存在")
            scoped = SaleOrderQuery(
                member_id=current.member_id, kind=scoped.kind,
                operator_id=scoped.operator_id, window=scoped.window,
                paging=scoped.paging,
            )

        rows, total = SaleOrderRepository(session).list(scoped)
        return Page(
            items=[_order_view(order) for order in rows],
            total=total, page=scoped.paging.page,
            page_size=scoped.paging.page_size,
        )

    # ---------------- 读入口：按请求编号核实 ----------------

    def get_gym_card_sale_by_request(
        self, session: Session, actor: Actor, request_id: str,
    ) -> GymCardSaleResultView:
        """按请求编号核实售卡结果（合同 12.3.5）。

        只对创建该请求的操作者可见：非创建者一律按查无结果处理，不泄露
        请求的存在性。返回：GymCardSaleResultView。不修改业务数据。
        异常：InvalidInputError 编号格式不合法；NotFoundError 没有该编号的
        结果或结果对当前身份不可见；ConflictError 该编号对应其他操作
        （包括售课包的编号，需换售课包核实）；StorageError 原订单不完整。
        """
        current = self._auth.verify_actor(session, actor)
        canonical = normalize_request_id(request_id)
        record = self._visible_sale_record(
            session, current, canonical, "sell_gym_card",
        )
        aggregate = self._aggregate_for_request(session, record, "gym_card")
        return self._gym_card_result_from_aggregate(aggregate)

    def get_lesson_package_sale_by_request(
        self, session: Session, actor: Actor, request_id: str,
    ) -> LessonPackageSaleResultView:
        """按请求编号核实售课包结果；可见性与异常口径同售卡核实。"""
        current = self._auth.verify_actor(session, actor)
        canonical = normalize_request_id(request_id)
        record = self._visible_sale_record(
            session, current, canonical, "sell_lesson_package",
        )
        aggregate = self._aggregate_for_request(session, record, "lesson_package")
        return self._lesson_package_result_from_aggregate(aggregate)

    # ---------------- 内部：校验与锁定 ----------------

    def _validate_sale_input(
        self, data, expected_type, product_field: str, product_label: str,
    ) -> None:
        """校验销售输入：类型、会员编号、产品编号与收款方式（合同 12.8.1）。"""
        if not isinstance(data, expected_type):
            raise InvalidInputError("销售数据格式无效")
        require_positive_id(data.member_id, "会员编号")
        require_positive_id(getattr(data, product_field), product_label)
        if data.method not in _PAYMENT_METHODS:
            raise InvalidInputError("收款方式无效")

    def _lock_active_member(self, session: Session, member_id: int):
        """锁定会员档案并要求在档；归档会员不能办理新销售（合同 12.3.1）。"""
        member = MemberRepository(session).lock(member_id)
        if member is None:
            raise NotFoundError("会员不存在")
        if member.status != "active":
            raise InvalidState("会员档案已归档，不能办理新销售")
        return member

    def _lock_gym_card_product(self, session: Session, product_id: int):
        """锁定卡产品并按 kind 锁定条款子行，返回（根行, 期限条款, 次卡条款）。

        子行缺失是外键下的完整性错误，抛 StorageError（合同 12.3.5 步骤 4）。
        """
        products = GymCardProductRepository(session)
        root = products.lock(product_id)
        if root is None:
            raise NotFoundError("产品不存在")
        if not root.is_sale_enabled:
            raise InvalidState("产品已停售")
        duration = products.lock_duration(product_id) if root.kind == "duration" else None
        visit = products.lock_visit(product_id) if root.kind == "visit" else None
        if root.kind == "duration" and duration is None:
            raise StorageError("期限卡产品缺少期限设置")
        if root.kind == "visit" and visit is None:
            raise StorageError("次卡产品缺少次数设置")
        return root, duration, visit

    # ---------------- 内部：幂等回放 ----------------

    def _visible_sale_record(
        self, session: Session, current: Actor, canonical: str,
        expected_operation: str,
    ) -> OperationRecord:
        """读取请求记录并要求它由当前操作者创建且操作名与核实入口一致。

        非创建者一律按查无结果处理，不泄露请求的存在性；操作名与入口
        不一致（例如用售卡核实查售课包的编号）抛冲突，调用方按提示换
        对应的核实类型即可。
        """
        record = OperationRepository(session).get_by_request(canonical)
        if record is None:
            raise NotFoundError("该请求编号没有对应的销售结果")
        if record.actor_id != current.account_id:
            raise NotFoundError("该请求编号没有对应的销售结果")
        if record.operation != expected_operation:
            raise ConflictError("该请求编号对应其他操作")
        return record

    def _aggregate_for_request(
        self, session: Session, record: OperationRecord, kind: str,
    ) -> SaleOrderAggregate:
        """按请求记录的订单编号装载聚合，并核对订单种类与请求一致。"""
        aggregate = SaleOrderRepository(session).get_detail(record.result_id)
        if aggregate is None or aggregate.order.kind != kind:
            raise StorageError("原请求对应的销售订单不完整，无法核实结果")
        return aggregate

    def _replay_gym_card(
        self,
        session: Session,
        record: OperationRecord,
        current: Actor,
        payload_hash: str,
    ) -> GymCardSaleResultView:
        """核对已存在的请求记录并回放原售卡结果；内容不同时抛冲突。"""
        if (
            record.operation != "sell_gym_card"
            or record.actor_id != current.account_id
            or record.payload_hash != payload_hash
        ):
            raise ConflictError("该请求编号已用于其他内容，请使用新的请求编号")
        aggregate = SaleOrderRepository(session).get_detail(record.result_id)
        if (
            aggregate is None or aggregate.order.kind != "gym_card"
            or not aggregate.items
            or not any(
                card.card.purchase_sale_item_id == aggregate.items[0].id
                for card in aggregate.gym_cards
            )
        ):
            raise StorageError("原请求对应的销售订单不完整，无法回放结果")
        return self._gym_card_result_from_aggregate(aggregate)

    def _replay_lesson_package(
        self,
        session: Session,
        record: OperationRecord,
        current: Actor,
        payload_hash: str,
    ) -> LessonPackageSaleResultView:
        """核对已存在的请求记录并回放原售课包结果；内容不同时抛冲突。"""
        if (
            record.operation != "sell_lesson_package"
            or record.actor_id != current.account_id
            or record.payload_hash != payload_hash
        ):
            raise ConflictError("该请求编号已用于其他内容，请使用新的请求编号")
        aggregate = SaleOrderRepository(session).get_detail(record.result_id)
        if (
            aggregate is None or aggregate.order.kind != "lesson_package"
            or not aggregate.items
            or not any(
                package.purchase_sale_item_id == aggregate.items[0].id
                for package in aggregate.lesson_packages
            )
        ):
            raise StorageError("原请求对应的销售订单不完整，无法回放结果")
        return self._lesson_package_result_from_aggregate(aggregate)

    def _gym_card_result_from_aggregate(
        self, aggregate: SaleOrderAggregate,
    ) -> GymCardSaleResultView:
        """从订单聚合组装售卡结果视图：项目取首行，卡取购买来源那张。

        订单没有销售项目、或项目没有购买来源的卡，是存储不完整的订单，
        抛 StorageError。
        """
        if not aggregate.items:
            raise StorageError("销售订单不完整：没有销售项目")
        item = aggregate.items[0]
        card = next(
            (card for card in aggregate.gym_cards
             if card.card.purchase_sale_item_id == item.id),
            None,
        )
        if card is None:
            raise StorageError("销售订单不完整：销售项目缺少对应的产品来源")
        return GymCardSaleResultView(
            order=_order_view(aggregate.order),
            item=_item_view(item, card.card.product_id),
            payment=_payment_view(aggregate.payment),
            card=_card_view(card),
        )

    def _lesson_package_result_from_aggregate(
        self, aggregate: SaleOrderAggregate,
    ) -> LessonPackageSaleResultView:
        """从订单聚合组装售课包结果视图：赠送记录与赠卡按规则输出。

        订单没有销售项目、项目没有购买来源的课包、赠送记录没有对应的
        赠卡，都是存储不完整的订单，抛 StorageError。
        """
        if not aggregate.items:
            raise StorageError("销售订单不完整：没有销售项目")
        item = aggregate.items[0]
        package = next(
            (package for package in aggregate.lesson_packages
             if package.purchase_sale_item_id == item.id),
            None,
        )
        if package is None:
            raise StorageError("销售订单不完整：销售项目缺少对应的产品来源")
        grants = sorted(aggregate.gift_grants, key=lambda grant: grant.id)
        cards_by_grant = {
            card.card.gift_grant_id: card for card in aggregate.gym_cards
        }
        if any(grant.id not in cards_by_grant for grant in grants):
            raise StorageError("赠送记录缺少对应的赠卡")
        return LessonPackageSaleResultView(
            order=_order_view(aggregate.order),
            item=_item_view(item, package.product_id),
            payment=_payment_view(aggregate.payment),
            package=_package_view(package, aggregate.order.id, item.id),
            gift_grants=tuple(
                _grant_view(grant, aggregate.order.id,
                            cards_by_grant[grant.id].card.id)
                for grant in grants
            ),
            gifted_cards=tuple(
                _card_view(cards_by_grant[grant.id]) for grant in grants
            ),
        )

    def _detail_view(self, aggregate: SaleOrderAggregate) -> SaleOrderDetailView:
        """把订单聚合组装成详情视图；空集合用空元组（合同 12.2.5）。

        赠送记录没有对应的赠卡是存储不完整的订单，抛 StorageError；
        没有销售项目的订单保持返回空元组。
        """
        cards_by_grant = {
            card.card.gift_grant_id: card for card in aggregate.gym_cards
        }
        if any(grant.id not in cards_by_grant for grant in aggregate.gift_grants):
            raise StorageError("赠送记录缺少对应的赠卡")
        item_product_ids = _item_product_ids(aggregate)
        return SaleOrderDetailView(
            order=_order_view(aggregate.order),
            items=tuple(
                _item_view(item, item_product_ids[item.id])
                for item in aggregate.items
            ),
            payment=_payment_view(aggregate.payment),
            gym_cards=tuple(_card_view(card) for card in aggregate.gym_cards),
            lesson_packages=tuple(
                _package_view(package, aggregate.order.id,
                              package.purchase_sale_item_id)
                for package in aggregate.lesson_packages
            ),
            gift_grants=tuple(
                _grant_view(grant, aggregate.order.id,
                            cards_by_grant[grant.id].card.id)
                for grant in sorted(aggregate.gift_grants, key=lambda g: g.id)
            ),
        )


# ---------- 校验与转换 ----------

def _add_valid_days(valid_from: date, valid_days: int) -> date:
    """计算期限的到期日：有效期不含开始当天，从 valid_from 起第 valid_days 天过期。

    产品校验允许的有效天数上限超出日期可表示的范围时，加法溢出；这是
    存下来的产品配置不可用，抛 StorageError，异常留在事务内由调用方
    整体回滚。
    """
    try:
        return valid_from + timedelta(days=valid_days)
    except OverflowError as exc:
        raise StorageError("产品的有效期天数超出可表示的日期范围") from exc


def normalize_request_id(request_id: str) -> str:
    """请求编号必须是标准小写 UUID 字符串（36 位、带短横线）。

    合同 4.2 要求格式校验在进入事务前完成：Logic 开启会话前调用本函数，
    服务方法内保留同一校验作为防线。
    """
    if not isinstance(request_id, str):
        raise InvalidInputError("请求编号必须是字符串")
    try:
        parsed = uuid.UUID(request_id)
    except (AttributeError, TypeError, ValueError) as exc:
        raise InvalidInputError("请求编号必须是有效的 UUID") from exc
    canonical = str(parsed)
    if canonical != request_id:
        raise InvalidInputError("请求编号必须使用小写的标准 UUID 格式")
    return canonical


def _payload_hash(payload: dict) -> str:
    """按后端合同 12.7.1 计算请求内容摘要。

    载荷键按合同表内字段顺序写出，不含 request_id；使用
    separators=(",", ":")、ensure_ascii=False，再对 UTF-8 字节取
    SHA-256 小写十六进制。
    """
    encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _validate_sale_order_query(query: SaleOrderQuery) -> SaleOrderQuery:
    """校验订单查询条件并返回规格化副本（合同 12.8.1）。"""
    if not isinstance(query, SaleOrderQuery):
        raise InvalidInputError("查询条件不合法")
    member_id = (
        require_positive_id(query.member_id, "会员编号")
        if query.member_id is not None else None
    )
    operator_id = (
        require_positive_id(query.operator_id, "操作者编号")
        if query.operator_id is not None else None
    )
    if query.kind is not None and query.kind not in _SALE_KINDS:
        raise InvalidInputError("订单类型无效")
    if query.window is not None:
        if not isinstance(query.window, DateWindow):
            raise InvalidInputError("时间范围不合法")
        # 两端是同一个带夏令时的时区对象时，直接比较得到的是墙上时间的先后；
        # 这里比较校验函数换算到 UTC 的时刻。
        window_start = require_timestamp(query.window.start)
        window_end = require_timestamp(query.window.end)
        if window_start >= window_end:
            raise InvalidInputError("时间范围的开始必须早于结束")
    paging = _normalize_paging(query.paging)
    return SaleOrderQuery(
        member_id=member_id, kind=query.kind, operator_id=operator_id,
        window=query.window, paging=paging,
    )


def _normalize_paging(paging: PageRequest) -> PageRequest:
    """按后端合同校验分页：page 从 1 开始，page_size 取 1 到 100。"""
    if not isinstance(paging, PageRequest):
        raise InvalidInputError("分页参数不合法")
    if type(paging.page) is not int or paging.page < 1:
        raise InvalidInputError("页码必须是不小于 1 的整数")
    if type(paging.page_size) is not int or not 1 <= paging.page_size <= 100:
        raise InvalidInputError("每页条数必须为 1 到 100")
    return PageRequest(page=paging.page, page_size=paging.page_size)


def _item_product_ids(aggregate: SaleOrderAggregate) -> dict[int, int]:
    """为订单的每个销售项目找出产品编号：快照列在主行，编号在子表。

    购买卡按 purchase_sale_item_id 匹配卡，课包按 purchase_sale_item_id
    匹配课包；项目在卡与课包里都匹配不到属于持久化完整性错误。
    """
    product_ids: dict[int, int] = {}
    for card in aggregate.gym_cards:
        if card.card.purchase_sale_item_id is not None:
            product_ids[card.card.purchase_sale_item_id] = card.card.product_id
    for package in aggregate.lesson_packages:
        product_ids[package.purchase_sale_item_id] = package.product_id
    missing = [item.id for item in aggregate.items if item.id not in product_ids]
    if missing:
        raise StorageError("销售项目缺少对应的产品来源")
    return product_ids


def _order_view(order: SaleOrder) -> SaleOrderView:
    """把订单存储模型转换为对外的 SaleOrderView。"""
    return SaleOrderView(
        id=order.id, member_id=order.member_id, kind=order.kind,
        total_amount=order.total_amount, sold_at=order.sold_at,
        operator_id=order.operator_id,
    )


def _item_view(item: SaleItem, product_id: int) -> SaleItemView:
    """把销售项目存储模型转换为 SaleItemView；产品编号来自子表匹配。"""
    return SaleItemView(
        id=item.id, sale_order_id=item.sale_order_id, kind=item.kind,
        product_id=product_id, product_name=item.product_name,
        quantity=item.quantity, unit_price=item.unit_price,
        line_amount=item.line_amount,
    )


def _payment_view(payment: Payment) -> PaymentView:
    """把收款存储模型转换为对外的 PaymentView。"""
    return PaymentView(
        id=payment.id, sale_order_id=payment.sale_order_id,
        member_id=payment.member_id, amount=payment.amount,
        method=payment.method, paid_at=payment.paid_at,
        operator_id=payment.operator_id,
    )


def _card_view(card: GymCardAggregate):
    """把卡聚合转换为对外的 DurationGymCardView 或 VisitGymCardView。

    期限卡与次卡按 kind 组装；origin 由聚合自带（合同 12.9.2）。
    """
    root = card.card
    if card.duration is not None:
        return DurationGymCardView(
            kind="duration", id=root.id, member_id=root.member_id,
            product_id=root.product_id, name=root.name,
            valid_days=card.duration.valid_days,
            start_policy=card.duration.start_policy,
            valid_from=card.duration.valid_from,
            valid_until=card.duration.valid_until,
            status=root.status, origin=card.origin,
            created_at=root.created_at, updated_at=root.updated_at,
        )
    return VisitGymCardView(
        kind="visit", id=root.id, member_id=root.member_id,
        product_id=root.product_id, name=root.name,
        total_entries=card.visit.total_entries,
        remaining_entries=card.visit.remaining_entries,
        status=root.status, origin=card.origin,
        created_at=root.created_at, updated_at=root.updated_at,
    )


def _package_view(
    package: LessonPackage, sale_order_id: int, sale_item_id: int,
) -> LessonPackageView:
    """把课包存储模型转换为 LessonPackageView，补上订单与项目编号。"""
    return LessonPackageView(
        id=package.id, member_id=package.member_id,
        product_id=package.product_id, sale_order_id=sale_order_id,
        sale_item_id=sale_item_id, name=package.name,
        total_lessons=package.total_lessons,
        remaining_lessons=package.remaining_lessons,
        reserved_lessons=package.reserved_lessons,
        valid_from=package.valid_from, valid_until=package.valid_until,
        status=package.status, created_at=package.created_at,
        updated_at=package.updated_at,
    )


def _grant_view(
    grant: GiftGrant, sale_order_id: int, gym_card_id: int,
) -> GiftGrantView:
    """把赠送记录转换为 GiftGrantView；卡编号取赠卡根记录编号。"""
    return GiftGrantView(
        id=grant.id, member_id=grant.member_id,
        trigger_sale_order_id=sale_order_id,
        trigger_sale_item_id=grant.trigger_sale_item_id,
        gift_rule_id=grant.gift_rule_id, sequence=grant.sequence,
        gym_card_id=gym_card_id, granted_at=grant.granted_at,
    )
