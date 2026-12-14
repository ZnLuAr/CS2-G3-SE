# Backend Architecture and Interface Contracts

This chapter maintains the complete contract for the backend implementation: Logic (process orchestration), Service (domain rules), DB (database connections and repositories), CLI adaptation, background tasks, data types, exceptions, transactions, locks, SQL and backend verification. The system scope, front-end/back-end relationship and chapter index are in the [overall architecture](../architecture.md). Page, routing and state usage on the browser side are in the [front-end architecture](frontend.md).

When developing a business feature, first find the corresponding Input, View or Page, permissions and transaction boundary in this chapter, then implement along "interaction entry → Logic → Service → DB". Database operations use the Session passed in by the caller; Logic uniformly manages the session and commit for a single use case. Lists return `Page[T]`, details return a fixed View, and failures raise project exceptions.

Product management and sales of gym cards and personal training session packages are reachable from both the command line and the Web API. After a product write transaction commits successfully, an operation log is recorded. Database initialisation scripts and startup checks use structure version v4. Feature IDs referenced in the text are listed in the [feature list](../../feature-list.csv).

## Backend Contents

- [1. Project Overview](#1-project-overview): technology stack, default CLI and time conventions
- [2. How the Code Is Organised (Layered Architecture)](#2-how-the-code-is-organised-layered-architecture): Logic, Service, DB, App and interaction entries
- [3. Directory and File Responsibilities](#3-directory-and-file-responsibilities): source locations and dependency direction
- [4. Common Interface Contracts](#4-common-interface-contracts): Input, View, Page, fields, errors and request IDs
- [5. Configuration and Program Startup](#5-configuration-and-program-startup): configuration reading, App assembly and lifecycle
- [6. Database Connections and Transactions](#6-database-connections-and-transactions): Session, commit, rollback and resource release
- [7. Database Maintenance Commands](#7-database-maintenance-commands): initialisation, structure checks and demo data
- [8. Common CLI](#8-common-cli): input, menus, pagination and formatting
- [9. Accounts, Identity and Permissions](#9-accounts-identity-and-permissions): Actor, authentication and data scope
- [10. Error Handling](#10-error-handling): exception classification, result conversion and unknown commit outcomes
- [11. Logging System](#11-logging-system): business logs, system errors and administrator queries
- [12. Members, Products, Sales and Entitlements Domain](#12-members-products-sales-and-entitlements-domain)
- [13. Courses, Bookings, Attendance and Related Business](#13-courses-bookings-attendance-and-related-business)
- [14. Equipment and Maintenance](#14-equipment-and-maintenance)
- [15. Schema Version and Verification Contract](#15-schema-version-and-verification-contract)
- [16. Waitlists, Notifications and Course Recommendations](#16-waitlists-notifications-and-course-recommendations)
- [17. Web API](#17-web-api): HTTP identity, types, routes, result verification and error mapping

Feature IDs and owners are defined by [`feature-list.csv`](../../feature-list.csv). The rules for waitlist history re-entry and for slot allocation between an ordinary booking and a promoted waitlist entry are in Chapter 16.

### Finding the Implementation Location by Feature

First locate the feature ID you are responsible for from the [task navigation in the overview](../architecture.md#find-the-feature-you-need-to-do) or the feature list, then look up the contract in the following order. Take `MEM-01` as an example:

1. Look up [member types](#1222-member-profile-types) to determine the fields and nullability of `MemberInput` and `MemberView`.
2. Look up the [member service](#1231-memberservice) and read the permissions, exceptions, request IDs and data changes of `create_member`.
3. Look up [all use-case entries](#45-all-user-use-case-entries) and determine that the caller uses `MemberLogic.create_member`; the service explicitly receives this Session.
4. Look up the [member repository](#1251-memberrepository) and the [member table](#1261-member-profiles) to determine parameter binding, record persistence and idempotent query dependencies.
5. Look up the [verification matrix](#152-test-matrix), and per the [contribution guide](../README.md#how-to-complete-a-feature-in-the-skeleton) implement the repository, domain service, Logic, interaction adapter and run the relevant verification.

Cross-module features also require reading the chapters of the dependent parties. For example, selling a session package involves the order, payment, session package and gift card at the same time, coordinated by a single Logic transaction; each owner implements according to the same input and result contract. The browser side connects to the same use cases through the Chapter 17 API, and front-end tasks are tracked by the corresponding `FE-*` IDs.

## 1. Project Overview

This system manages gym members, accounts, product sales, gym entry, course scheduling, bookings, waitlist promotion, in-site notifications, course recommendations, check-in, session consumption, reviews, body measurements, equipment and business reports. The interaction entries are a command-line interface (CLI, the default entry) and a browser application, both sharing the application flow and business services; the optional terminal user interface (TUI) is not implemented, and when `--tui` is passed it only prints a notice and exits with code 1.

### Technology Stack

- **Programming language**: Python 3.10+
- **Database**: MySQL 8.4
- **Interface**: command line (CLI); the browser application is in `frontend/` and calls via the Web API
- **Testing**: pytest
- **Web API**: FastAPI and Pydantic 2; dependency installation is in `requirements/web.txt`

Time is stored uniformly in UTC and converted to the Shanghai time zone for display. Date ranges are `[start, end)`, including the start day and excluding the end day.

---

## 2. How the Code Is Organised (Layered Architecture)

```mermaid
flowchart TB
    App["Application assembly and resource lifecycle<br/>src/app.py"]
    CLI["Default CLI<br/>src/ui/cli/"]
    TUI["Terminal interface entry contract (placeholder)<br/>src/ui/tui/"]
    API["HTTP API<br/>src/web/"]
    Worker["Background periodic tasks<br/>src/tasks/"]
    Logic["Process orchestration layer<br/>src/logic/"]
    Services["Domain service layer<br/>src/services/"]
    DB["Connections, transactions and repositories<br/>src/db/"]
    Database[(MySQL)]
    App -. assemble .-> CLI
    App -. assemble .-> API
    App -. assemble .-> Worker
    App -. assemble .-> Logic
    App -. assemble .-> Services
    CLI --> Logic
    API --> Logic
    Worker --> Logic
    Logic --> Services
    Logic --> DB
    Services --> DB
    DB --> Database
```

Solid lines indicate business calls, dotted lines indicate application assembly. The terminal interface (TUI) node is a placeholder entry contract with no lines on the diagram: `src/ui/tui/` only declares the entry method, the method is not implemented, it is not assembled and does not call Logic, and when `--tui` is passed it only prints a notice and exits with code 1. All business use cases, including writes, details, lists and result verification, enter uniformly through Logic. Database maintenance commands use the dedicated connection and maintenance interfaces described in Chapter 7.

### A Member Buys a Gym Card

1. The CLI collects the member, product and payment method, and calls `SalesLogic.sell_gym_card(...)`.
2. The sales flow creates this Session and begins a transaction.
3. The sales service re-verifies identity, permissions and member status in the passed Session, and calculates the payment amount using the product price under the lock.
4. The service calls the repository under the same Session to write the order, payment, gym card and operation record.
5. Logic commits the transaction and closes the Session, and the CLI displays the returned order and card View.

Card purchase and payment collection are in one transaction: both succeed together, and if any step fails, both roll back together. If the commit outcome is unknown, the result is queried along the original request ID.

### Responsibilities of Each Layer

| Layer | File Location | Responsibility |
|---|---|---|
| Interaction adapter | `src/ui/cli/`, `src/web/` (`src/ui/tui/` is the placeholder entry contract for the terminal interface) | Collect and parse input, extract trusted identity, call Logic, convert to display or HTTP responses |
| Process orchestration | `src/logic/` | Handle complete use cases, manage the read-write Session and transactions, coordinate service calls, cross-domain lock order, result verification and post-commit follow-up actions |
| Domain service | `src/services/` | Re-verify accounts, roles, data scope and domain rules, and perform domain reads and writes within the caller's Session |
| Data access | `src/db/` | Manage connection facilities and provide parameter binding, queries, row locks and persistence interfaces |
| Background scheduling | `src/tasks/` | Call system Logic use cases according to the period and stop event |
| Application assembly | `src/app.py` | Create and connect dependencies, and manage the current terminal identity and the startup and shutdown order of resources |

Logic holds the session factory, creates an independent Session for each call, and releases it after success or failure. Service and Repository receive this Session, and Logic uniformly performs transaction commit, rollback and re-opening. The mutual-exclusion check between booking and waiting on the waitlist, the booking write and the waitlist status change use the same transaction; the specific lock order is in Chapter 12.

## 3. Directory and File Responsibilities

| Path | Responsibility |
|---|---|
| `main.py`, `src/app.py`, `src/config.py` | Entry, lifecycle, assembly and configuration |
| `src/db/` | Connections, transactions, structure checks and Repository |
| `src/errors/` | Project exceptions, error results and safe conversion |
| `src/models/` | Common contracts and internal storage models |
| `src/logic/` | All business use-case entries, Session lifecycle and read-write transactions |
| `src/services/` | Permissions, data scope, domain rules and domain reads and writes within the passed Session |
| `src/tasks/` | Periodic tasks, thread lifecycle and shutdown coordination |
| `src/security/passwords.py` | Password format validation, Argon2 hashing and verification |
| `src/logging/` | Log lifecycle, fixed operation events and the common entry for log snapshots |
| `src/ui/cli/` | Default CLI (command-line interface) |
| `src/ui/tui/` | Placeholder entry contract for the terminal interface: only declares the entry method, which is not implemented; when `--tui` is passed, `main` only prints a notice and exits with code 1 |
| `tests/contracts/`, `tests/unit/`, `tests/api/` | Public declarations, basic behaviour and HTTP adapter tests |
| `tests/integration/`, `tests/support/` | Standalone MySQL integration tests and shared test resources |
| `sql/`, `docs/` | Database structure and project documentation |

The backend contract is maintained centrally in this chapter; the overview entry is `docs/architecture.md`, the contribution steps are maintained in `docs/README.md`, and the engineering standards are maintained in `docs/project-standards.md`. Development progress, design decisions and test findings are recorded in `docs/dev-materials-for-report/development-log.md`, `design-decisions.md` and `testing-notes.md` respectively.

The public logging names are exported by `src/logging/__init__.py`. The lifecycle interfaces are in `lifecycle.py`, the operation enumerated types, redacted events and log-failure notices are in `events.py`, and fixed snapshot reading and queries are in `snapshots.py`. The password utilities are provided by `src/security/passwords.py`. Logs follow the contract in Chapter 11: the use-case layer writes an operation log on the success path (for example, submitting a review in `src/logic/review_logic.py`), the CLI failure path writes through `src/errors/handler.py`, and failed requests to Web routes are uniformly converted by `src/web/errors.py` into the contract error responses of Section 17.5; this path does not write structured application logs (details of unknown outcomes only go into the server-side runtime log).

## 4. Common Interface Contracts

### 4.1 Return Types

- Detail methods return the corresponding `View`; when the target does not exist or is not visible to the current operator, they raise `NotFoundError`.
- List methods return `Page[T]`; an empty result is `Page(items=[], total=0, page=..., page_size=...)`.
- Create and update methods return the written View or a dedicated result View.
- Failures are expressed through project exceptions, and the return type stays consistent across all execution branches.

```python
T = TypeVar("T")

@dataclass(frozen=True, kw_only=True)
class PageRequest:
    page: int = 1
    page_size: int = 20

@dataclass(frozen=True, kw_only=True)
class Page(Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int

@dataclass(frozen=True, kw_only=True)
class DateWindow:
    start: datetime
    end: datetime

@dataclass(frozen=True, kw_only=True)
class NamedQuery:
    keyword: str = ""
    is_active: bool | None = None
    paging: PageRequest = field(default_factory=PageRequest)
```

`PageRequest.page` starts from 1 and `page_size` ranges from 1 to 100. Lists are paginated under a unique and stable ordering rule; by default `id` ascending is used. Interfaces that need business ordering, such as reports, define the secondary unique sort key explicitly in the corresponding module.

### 4.2 Field Rules

- Database IDs and related IDs use positive integers `int`.
- Amounts and precise business decimals use `Decimal`, constructed from decimal strings and quantised according to the field precision.
- Instants use timezone-aware `datetime`, converted to UTC before entering the persistence layer.
- Pure dates use `date`.
- Finite states use fixed English values of `Literal` or `Enum`.
- Nullable fields use `T | None`; after text enters the service it is stripped of leading and trailing whitespace and its length is validated according to the field rules.
- `request_id` uses a standard UUID string, and format validation is completed before entering the transaction.

### 4.3 Method Documentation

The type signature and documentation of every public service method must specify:

1. Input fields and complete submission semantics;
2. Return type;
3. Role permissions and data visibility scope;
4. Project exceptions that may be raised;
5. Data that is written, updated or deleted;
6. Transaction, idempotency and concurrency locking rules.

### 4.4 Logic, Service and Session Contracts

Logic is the complete use case called by interaction entries and background tasks. For each call Logic creates a Session, the read-write flow commits or rolls back at the end, and the Session is closed in `finally` or on context exit. All business methods of Service explicitly receive `session: Session` after `self`; the parameters and return types of public use cases match the corresponding Service, and only Logic holds the Session. Constructors only receive stable dependencies: Logic receives the session factory and the required domain services, and Service receives the dependencies it actually uses, such as the identity service, logging configuration, store time zone or recommendation snapshot storage.

```python
# Use cases facing the CLI and API
class SalesLogic:
    def sell_gym_card(
        self, actor: Actor, data: GymCardSaleInput, request_id: str,
    ) -> GymCardSaleResultView: ...

# Domain service: validate, read and write within the same caller Session
class SalesService:
    def sell_gym_card(
        self, session: Session, actor: Actor,
        data: GymCardSaleInput, request_id: str,
    ) -> GymCardSaleResultView: ...
```

Write use cases commit uniformly through `transaction` in `src/db/connection.py`; the View returned to the interaction entry has already been committed. Service creates Repository within this Session. When bounded retries or verification of the concurrent winner are needed, Logic rolls back and re-opens the Session. An unknown commit outcome raises `OutcomeUnknownError` directly, and the result is verified along the original request or record ID.

Query use cases also go through Logic. The domain service for a logged-in user first calls `AuthService.verify_actor(session, actor)` and re-verifies the latest identity with a locking current read; ordinary business reads then use the same REPEATABLE READ snapshot. The scope conditions, `total` and current page of a list, the two records compared in a body measurement, and report aggregation all use the same snapshot and the same `as_of`. The short transaction releases the identity lock, cursor and Session when it ends. A log snapshot is copied into immutable in-memory data, and subsequent page turns use a new short Session to re-verify identity and read the existing snapshot.

Service retains role, data ownership, status and domain validation. When account management needs to lock multiple accounts, it first merges all accounts in ascending order according to Chapter 9 and acquires the locks; other services only re-verify within the scope of the locks already acquired. Before cross-domain writes, Logic determines all lock resources for this use case, so that the call order of each Service conforms to the global lock order in Section 12.4.2.

### 4.5 All User Use-Case Entries

The table below lists the public entries of `src/logic/` and their correspondence to domain services. Signatures omit `self`; return types, input rules, permissions, exceptions and data changes are fully defined by the corresponding domain chapters later. Logic also manages the Session for reads and result verification; "write" in the table means Logic opens a business write transaction. All member functions keep this return type, and failures raise project exceptions.

Accounts and identity: `AuthLogic` (`src/logic/auth_logic.py`).

| Public entry and return type | Domain service | Session use |
|---|---|---|
| `login(username: str, password: str) -> Actor` | `AuthService.login` | read |
| `get_current_actor(actor: Actor) -> Actor` | `AuthService.verify_actor` | read |
| `create_account(actor: Actor, data: AccountInput) -> AccountView` | `AuthService.create_account` | write |
| `get_account(actor: Actor, account_id: int) -> AccountView` | `AuthService.get_account` | read |
| `list_accounts(actor: Actor, query: NamedQuery) -> Page[AccountView]` | `AuthService.list_accounts` | read |
| `set_account_active(actor: Actor, account_id: int, active: bool) -> AccountView` | `AuthService.set_account_active` | write |
| `link_member(actor: Actor, data: MemberAccountLinkInput) -> AccountView` | `AuthService.link_member` | write |
| `link_coach(actor: Actor, data: CoachAccountLinkInput) -> AccountView` | `AuthService.link_coach` | write |
| `relink_member(actor: Actor, account_id: int, member_id: int) -> AccountView` | `AuthService.relink_member` | write |
| `relink_coach(actor: Actor, account_id: int, coach_id: int) -> AccountView` | `AuthService.relink_coach` | write |
| `open_log_snapshot(actor: Actor) -> LogSnapshot` | `AuthService.open_log_snapshot` | read |
| `query_logs(actor: Actor, query: LogQuery, *, snapshot: LogSnapshot) -> Page[LogEntry]` | `AuthService.query_logs` | read |

Member profiles: `MemberLogic` (`src/logic/member_logic.py`).

| Public entry and return type | Domain service | Session use |
|---|---|---|
| `create_member(actor: Actor, data: MemberInput, request_id: str) -> MemberView` | `MemberService.create_member` | write |
| `get_member_by_request(actor: Actor, request_id: str) -> MemberView` | `MemberService.get_member_by_request` | read |
| `get_member(actor: Actor, member_id: int) -> MemberView` | `MemberService.get_member` | read |
| `list_members(actor: Actor, query: MemberQuery) -> Page[MemberView]` | `MemberService.list_members` | read |
| `update_member(actor: Actor, member_id: int, data: MemberInput) -> MemberView` | `MemberService.update_member` | write |
| `set_member_status(actor: Actor, member_id: int, status: MemberStatus) -> MemberView` | `MemberService.set_member_status` | write |

Products and gift rules: `ProductLogic` (`src/logic/product_logic.py`).

| Public entry and return type | Domain service | Session use |
|---|---|---|
| `create_gym_card_product(actor: Actor, terms: GymCardProductTerms) -> GymCardProductView` | `GymCardProductService.create_gym_card_product` | write |
| `update_gym_card_product(actor: Actor, product_id: int, terms: GymCardProductTerms) -> GymCardProductView` | `GymCardProductService.update_gym_card_product` | write |
| `get_gym_card_product(actor: Actor, product_id: int) -> GymCardProductView` | `GymCardProductService.get_gym_card_product` | read |
| `list_gym_card_products(actor: Actor, query: NamedQuery) -> Page[GymCardProductView]` | `GymCardProductService.list_gym_card_products` | read |
| `set_gym_card_product_sale_enabled(actor: Actor, product_id: int, enabled: bool) -> GymCardProductView` | `GymCardProductService.set_gym_card_product_sale_enabled` | write |
| `set_gym_card_product_gift_enabled(actor: Actor, product_id: int, enabled: bool) -> GymCardProductView` | `GymCardProductService.set_gym_card_product_gift_enabled` | write |
| `create_lesson_package_product(actor: Actor, terms: LessonPackageProductTerms) -> LessonPackageProductView` | `LessonPackageProductService.create_lesson_package_product` | write |
| `update_lesson_package_product(actor: Actor, product_id: int, terms: LessonPackageProductTerms) -> LessonPackageProductView` | `LessonPackageProductService.update_lesson_package_product` | write |
| `get_lesson_package_product(actor: Actor, product_id: int) -> LessonPackageProductView` | `LessonPackageProductService.get_lesson_package_product` | read |
| `list_lesson_package_products(actor: Actor, query: NamedQuery) -> Page[LessonPackageProductView]` | `LessonPackageProductService.list_lesson_package_products` | read |
| `set_lesson_package_product_sale_enabled(actor: Actor, product_id: int, enabled: bool) -> LessonPackageProductView` | `LessonPackageProductService.set_lesson_package_product_sale_enabled` | write |
| `get_gift_rule(actor: Actor, rule_id: int) -> LessonPackageGiftRuleView` | `LessonPackageProductService.get_gift_rule` | read |
| `list_gift_rules(actor: Actor, query: LessonPackageGiftRuleQuery) -> Page[LessonPackageGiftRuleView]` | `LessonPackageProductService.list_gift_rules` | read |
| `create_gift_rule(actor: Actor, data: LessonPackageGiftRuleInput) -> LessonPackageGiftRuleView` | `LessonPackageProductService.create_gift_rule` | write |
| `replace_gift_rule(actor: Actor, rule_id: int, data: GiftRuleRevisionInput) -> LessonPackageGiftRuleView` | `LessonPackageProductService.replace_gift_rule` | write |
| `set_gift_rule_active(actor: Actor, rule_id: int, active: bool) -> LessonPackageGiftRuleView` | `LessonPackageProductService.set_gift_rule_active` | write |

Entitlements: `EntitlementLogic` (`src/logic/entitlement_logic.py`).

| Public entry and return type | Domain service | Session use |
|---|---|---|
| `get_gym_card(actor: Actor, gym_card_id: int) -> GymCardView` | `EntitlementQueryService.get_gym_card` | read |
| `list_gym_cards(actor: Actor, query: GymCardQuery) -> Page[GymCardView]` | `EntitlementQueryService.list_gym_cards` | read |
| `get_lesson_package(actor: Actor, lesson_package_id: int) -> LessonPackageView` | `EntitlementQueryService.get_lesson_package` | read |
| `list_lesson_packages(actor: Actor, query: LessonPackageQuery) -> Page[LessonPackageView]` | `EntitlementQueryService.list_lesson_packages` | read |
| `get_gym_membership(actor: Actor, member_id: int, business_date: date \| None=None) -> GymMembershipView` | `EntitlementQueryService.get_gym_membership` | read |
| `void_gym_card(actor: Actor, gym_card_id: int) -> GymCardView` | `EntitlementQueryService.void_gym_card` | write |
| `void_lesson_package(actor: Actor, lesson_package_id: int) -> LessonPackageView` | `EntitlementQueryService.void_lesson_package` | write |

Sales and orders: `SalesLogic` (`src/logic/sales_logic.py`).

| Public entry and return type | Domain service | Session use |
|---|---|---|
| `get_sale_order(actor: Actor, sale_order_id: int) -> SaleOrderDetailView` | `SalesService.get_sale_order` | read |
| `list_sale_orders(actor: Actor, query: SaleOrderQuery) -> Page[SaleOrderView]` | `SalesService.list_sale_orders` | read |
| `sell_gym_card(actor: Actor, data: GymCardSaleInput, request_id: str) -> GymCardSaleResultView` | `SalesService.sell_gym_card` | write |
| `sell_lesson_package(actor: Actor, data: LessonPackageSaleInput, request_id: str) -> LessonPackageSaleResultView` | `SalesService.sell_lesson_package` | write |
| `get_gym_card_sale_by_request(actor: Actor, request_id: str) -> GymCardSaleResultView` | `SalesService.get_gym_card_sale_by_request` | read |
| `get_lesson_package_sale_by_request(actor: Actor, request_id: str) -> LessonPackageSaleResultView` | `SalesService.get_lesson_package_sale_by_request` | read |

Course resources and scheduling: `CourseLogic` (`src/logic/course_logic.py`).

| Public entry and return type | Domain service | Session use |
|---|---|---|
| `create_coach(actor: Actor, data: CoachInput, request_id: str) -> CoachView` | `CoachService.create_coach` | write |
| `update_coach(actor: Actor, coach_id: int, data: CoachInput) -> CoachView` | `CoachService.update_coach` | write |
| `get_coach(actor: Actor, coach_id: int) -> CoachView` | `CoachService.get_coach` | read |
| `list_coaches(actor: Actor, query: NamedQuery) -> Page[CoachView]` | `CoachService.list_coaches` | read |
| `set_coach_active(actor: Actor, coach_id: int, is_active: bool) -> CoachView` | `CoachService.set_coach_active` | write |
| `get_coach_by_request(actor: Actor, request_id: str) -> CoachView` | `CoachService.get_coach_by_request` | read |
| `create_course(actor: Actor, data: CourseInput) -> CourseView` | `CourseService.create_course` | write |
| `update_course(actor: Actor, course_id: int, data: CourseInput) -> CourseView` | `CourseService.update_course` | write |
| `get_course(actor: Actor, course_id: int) -> CourseView` | `CourseService.get_course` | read |
| `list_courses(actor: Actor, query: NamedQuery) -> Page[CourseView]` | `CourseService.list_courses` | read |
| `set_course_active(actor: Actor, course_id: int, is_active: bool) -> CourseView` | `CourseService.set_course_active` | write |
| `create_session(actor: Actor, data: SessionInput, request_id: str) -> SessionView` | `CourseService.create_session` | write |
| `get_session(actor: Actor, session_id: int) -> SessionView` | `CourseService.get_session` | read |
| `list_sessions(actor: Actor, query: SessionQuery) -> Page[SessionView]` | `CourseService.list_sessions` | read |
| `get_session_by_request(actor: Actor, request_id: str) -> SessionView` | `CourseService.get_session_by_request` | read |
| `complete_session(actor: Actor, session_id: int) -> SessionView` | `CourseService.complete_session` | write |
| `create_room(actor: Actor, data: RoomInput) -> RoomView` | `RoomService.create_room` | write |
| `update_room(actor: Actor, room_id: int, data: RoomInput) -> RoomView` | `RoomService.update_room` | write |
| `get_room(actor: Actor, room_id: int) -> RoomView` | `RoomService.get_room` | read |
| `list_rooms(actor: Actor, query: NamedQuery) -> Page[RoomView]` | `RoomService.list_rooms` | read |
| `set_room_active(actor: Actor, room_id: int, is_active: bool) -> RoomView` | `RoomService.set_room_active` | write |

Bookings, waitlists and session cancellation: `ReservationLogic` (`src/logic/reservation_logic.py`).

| Public entry and return type | Domain service | Session use |
|---|---|---|
| `cancel_session(actor: Actor, session_id: int, request_id: str) -> SessionView` | `CourseService.cancel_session` | write |
| `book(actor: Actor, data: BookingInput, request_id: str) -> BookingView` | `BookingService.book` | write |
| `cancel(actor: Actor, booking_id: int, request_id: str) -> BookingView` | `BookingService.cancel` | write |
| `get_booking(actor: Actor, booking_id: int) -> BookingView` | `BookingService.get_booking` | read |
| `get_booking_by_request(actor: Actor, request_id: str) -> BookingView` | `BookingService.get_booking_by_request` | read |
| `list_bookings(actor: Actor, query: BookingQuery) -> Page[BookingView]` | `BookingService.list_bookings` | read |
| `join_waitlist(actor: Actor, data: WaitlistInput, request_id: str) -> WaitlistView` | `WaitlistService.join_waitlist` | write |
| `leave_waitlist(actor: Actor, waitlist_id: int) -> WaitlistView` | `WaitlistService.leave_waitlist` | write |
| `get_waitlist(actor: Actor, waitlist_id: int) -> WaitlistView` | `WaitlistService.get_waitlist` | read |
| `get_waitlist_by_request(actor: Actor, request_id: str) -> WaitlistView` | `WaitlistService.get_waitlist_by_request` | read |
| `list_waitlist(actor: Actor, query: WaitlistQuery) -> Page[WaitlistView]` | `WaitlistService.list_waitlist` | read |
| `get_waitlist_summary(actor: Actor, session_id: int) -> WaitlistSummaryView` | `WaitlistService.get_waitlist_summary` | read |

Attendance and settlement: `AttendanceLogic` (`src/logic/attendance_logic.py`).

| Public entry and return type | Domain service | Session use |
|---|---|---|
| `check_in(actor: Actor, booking_id: int) -> BookingView` | `AttendanceService.check_in` | write |
| `correct_attendance(actor: Actor, booking_id: int, present: bool) -> BookingView` | `AttendanceService.correct_attendance` | write |
| `complete(actor: Actor, booking_id: int) -> ConsumptionView` | `AttendanceService.complete` | write |
| `mark_no_show(actor: Actor, booking_id: int) -> BookingView` | `AttendanceService.mark_no_show` | write |

Gym entry: `AccessLogic` (`src/logic/access_logic.py`).

| Public entry and return type | Domain service | Session use |
|---|---|---|
| `get_today_entry(actor: Actor, member_id: int) -> EntryView` | `AccessService.get_today_entry` | read |
| `register_entry(actor: Actor, data: EntryInput, request_id: str) -> EntryView` | `AccessService.register_entry` | write |
| `get_entry_by_request(actor: Actor, request_id: str) -> EntryView` | `AccessService.get_entry_by_request` | read |

Body measurements: `MeasurementLogic` (`src/logic/measurement_logic.py`).

| Public entry and return type | Domain service | Session use |
|---|---|---|
| `record(actor: Actor, data: MeasurementInput) -> MeasurementView` | `MeasurementService.record` | write |
| `get_measurement(actor: Actor, measurement_id: int) -> MeasurementView` | `MeasurementService.get_measurement` | read |
| `list_measurements(actor: Actor, query: MeasurementQuery) -> Page[MeasurementView]` | `MeasurementService.list_measurements` | read |
| `compare(actor: Actor, before_id: int, after_id: int) -> MeasurementComparison` | `MeasurementService.compare` | read |

Reviews: `ReviewLogic` (`src/logic/review_logic.py`).

| Public entry and return type | Domain service | Session use |
|---|---|---|
| `create_review(actor: Actor, data: ReviewInput) -> ReviewView` | `ReviewService.create_review` | write |
| `get_review(actor: Actor, review_id: int) -> ReviewView` | `ReviewService.get_review` | read |
| `list_reviews(actor: Actor, query: ReviewQuery) -> Page[ReviewView]` | `ReviewService.list_reviews` | read |

Reports and exports: `ReportLogic` (`src/logic/report_logic.py`).

| Public entry and return type | Domain service | Session use |
|---|---|---|
| `get_payment(actor: Actor, payment_id: int) -> PaymentView` | `ReportService.get_payment` | read |
| `list_payments(actor: Actor, query: PaymentQuery) -> Page[PaymentView]` | `ReportService.list_payments` | read |
| `revenue(actor: Actor, window: DateWindow) -> RevenueView` | `ReportService.revenue` | read |
| `membership_stats(actor: Actor) -> MembershipStats` | `ReportService.membership_stats` | read |
| `session_stats(actor: Actor, query: SessionQuery) -> Page[SessionStatsView]` | `ReportService.session_stats` | read |
| `coach_stats(actor: Actor, window: DateWindow, paging: PageRequest) -> Page[CoachStatsView]` | `ReportService.coach_stats` | read |
| `export_payments(actor: Actor, query: PaymentQuery) -> CsvExport` | `ReportService.export_payments` | read |
| `export_revenue(actor: Actor, window: DateWindow) -> CsvExport` | `ReportService.export_revenue` | read |
| `export_memberships(actor: Actor) -> CsvExport` | `ReportService.export_memberships` | read |
| `export_sessions(actor: Actor, query: SessionQuery) -> CsvExport` | `ReportService.export_sessions` | read |
| `export_coaches(actor: Actor, window: DateWindow) -> CsvExport` | `ReportService.export_coaches` | read |

Equipment and maintenance: `EquipmentLogic` (`src/logic/equipment_logic.py`).

| Public entry and return type | Domain service | Session use |
|---|---|---|
| `create_equipment(actor: Actor, data: EquipmentInput) -> EquipmentView` | `EquipmentService.create_equipment` | write |
| `get_equipment(actor: Actor, equipment_id: int) -> EquipmentView` | `EquipmentService.get_equipment` | read |
| `list_equipment(actor: Actor, query: EquipmentQuery) -> Page[EquipmentView]` | `EquipmentService.list_equipment` | read |
| `update_equipment(actor: Actor, equipment_id: int, data: EquipmentUpdateInput) -> EquipmentView` | `EquipmentService.update_equipment` | write |
| `report_fault(actor: Actor, equipment_id: int, description: str, request_id: str) -> MaintenanceView` | `EquipmentService.report_fault` | write |
| `get_fault_report_by_request(actor: Actor, request_id: str) -> MaintenanceView` | `EquipmentService.get_fault_report_by_request` | read |
| `finish_maintenance(actor: Actor, maintenance_id: int) -> MaintenanceView` | `EquipmentService.finish_maintenance` | write |
| `retire_equipment(actor: Actor, equipment_id: int) -> EquipmentView` | `EquipmentService.retire_equipment` | write |
| `list_maintenance(actor: Actor, equipment_id: int, paging: PageRequest) -> Page[MaintenanceView]` | `EquipmentService.list_maintenance` | read |

In-site notifications: `NotificationLogic` (`src/logic/notification_logic.py`).

| Public entry and return type | Domain service | Session use |
|---|---|---|
| `list_notifications(actor: Actor, query: NotificationQuery) -> Page[NotificationView]` | `NotificationService.list_notifications` | read |
| `mark_read(actor: Actor, notification_id: int) -> NotificationView` | `NotificationService.mark_read` | write |
| `mark_all_read(actor: Actor) -> NotificationReadResultView` | `NotificationService.mark_all_read` | write |

Tags and recommendations: `RecommendationLogic` (`src/logic/recommendation_logic.py`).

| Public entry and return type | Domain service | Session use |
|---|---|---|
| `add_course_tag(actor: Actor, data: CourseTagInput) -> CourseTagView` | `RecommendationService.add_course_tag` | write |
| `remove_course_tag(actor: Actor, course_id: int, tag: str) -> CourseTagRemovalView` | `RecommendationService.remove_course_tag` | write |
| `list_course_tags(actor: Actor, course_id: int, paging: PageRequest) -> Page[CourseTagView]` | `RecommendationService.list_course_tags` | read |
| `recommend_courses(actor: Actor, query: RecommendationQuery) -> Page[RecommendedCourseView]` | `RecommendationService.recommend_courses` | read |

### 4.6 Cross-Domain Collaboration and System Entries

The reservation flow uniformly coordinates ordinary bookings, waitlists and session cancellation:

| Flow | Order that Logic is responsible for | Content that the domain services are responsible for |
|---|---|---|
| Ordinary booking and joining the waitlist | Acquire the identity, member and session resource locks in the same transaction, coordinate mutual exclusion between valid bookings and `waiting` waitlist entries, then perform the writes | The booking service checks the session, balance, time slot and duplicate bookings; the waitlist service queries and maintains the waitlist status |
| Waitlist promotion | Locate the head of the queue, acquire all locks needed by this use case in global order, call the booking write, update the waitlist and notifications, and commit uniformly | The booking service reuses the booking eligibility rules and creates the formal booking; the waitlist service re-verifies the queue head and status; the notification service writes a fixed-type notification |
| Cancelling a booking | Commit the cancellation and session-slot release, then open an independent promotion transaction | The booking service completes the cancellation rules and releases the occupied slot, and the waitlist service takes part in the subsequent promotion |
| Cancelling a session | Obtain a stable candidate set and all locks, and call the course, booking, waitlist and notification services within a single transaction | The course service maintains the session and operation record, the booking service releases slots and closes bookings, the waitlist service closes the queue, and the notification service inserts notifications last |

Mutual exclusion relies on the member and session serialisation locks already held. Logic first acquires the lesson package and booking locks needed by this use case, then executes a locking current read through the waitlist service; when it subsequently calls the booking service, the already-acquired locks are reused. The booking service performs this domain's booking checks; reading the waitlist table and coordinating mutual exclusion are done by Logic calling the waitlist service. Thus, when the same member books and joins the queue concurrently, the use case that acquires the lock later judges according to the state after the previous transaction committed, and the waitlist lock always comes after the booking lock.

Cross-service collaboration methods use the current Session and explicitly typed domain inputs, Views or restricted internal results; the candidate results of internal batch writes may be expressed as immutable tuples. User queries continue to return `Page[T]`. The internal methods for course cancellation and waitlist promotion execute with the system call rights granted by application assembly, and the input scope is determined by prior location and re-verification under the lock. System tasks reuse the domain eligibility, balance and lock-order rules, and the idempotency basis for system-generated bookings is the waitlist status and the formal booking association.

```python
# System use cases called only by the application startup flow and the Worker
class ReservationLogic:
    def reconcile_waitlists(self) -> None: ...

class RecommendationLogic:
    def refresh_snapshot(self) -> None: ...
```

`reconcile_waitlists` locates future free slots and waiting waitlist entries based on the persisted state of the database, and also closes residual waitlist entries for sessions that have started; for each candidate Logic manages an independent write transaction that modifies the waitlist, booking, lesson package and notifications, and on failure rolls back this transaction and raises a project exception. `refresh_snapshot` obtains its input in an independent read snapshot, then after closing the read session computes and swaps in the complete immutable snapshot; on failure it keeps the original snapshot and raises `StorageError` or `ResourceError`. The Worker records redacted errors and retries in the next period. The system entries are held by the App's internal assembly and the Worker.

## 5. Configuration and Program Startup

### 5.1 Configuration Types

```python
@dataclass(frozen=True, kw_only=True)
class StartupOptions:
    tui: bool = False
    config_path: str | None = None

@dataclass(frozen=True, kw_only=True)
class DatabaseConfig:
    host: str
    port: int
    database: str
    username: str
    password: str = field(repr=False)
    charset: str = "utf8mb4"
    pool_size: int = 5

@dataclass(frozen=True, kw_only=True)
class LogConfig:
    directory: Path = Path("logs")
    level: str = "INFO"
    max_bytes: int = 5 * 1024 * 1024
    backup_count: int = 3

@dataclass(frozen=True, kw_only=True)
class WebConfig:
    host: str = "127.0.0.1"
    port: int = 8000
    allowed_origins: tuple[str, ...] = ()
    issuer: str = "cs2-group3-se"
    audience: str = "cs2-group3-se-web"
    token_lifetime_seconds: int = 7200
    jwt_secret_env_var: str = "GYM_JWT_SECRET"

@dataclass(frozen=True, kw_only=True)
class AppSettings:
    database: DatabaseConfig
    timezone_name: str = "Asia/Shanghai"
    log: LogConfig = field(default_factory=LogConfig)
    web: WebConfig = field(default_factory=WebConfig)
```

The configuration file is UTF-8 JSON. The root object only accepts `database`, `timezone_name`, `log` and `web`; each sub-object also only accepts defined fields, so that spelling mistakes are turned into explicit errors at startup.

Configuration constraints:

- `database.port` ranges from 1 to 65535.
- `database.charset` is fixed to `utf8mb4`.
- `database.pool_size` ranges from 1 to 20.
- `log.level` is `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL`.
- `log.max_bytes` ranges from 1 byte to 5 MiB, `backup_count` ranges from 0 to 3, and the total log file capacity is capped at 20 MiB.
- `timezone_name` must be an IANA time zone name recognised by `zoneinfo`.
- `web.port` ranges from 1 to 65535; the token lifetime ranges from 60 to 86400 seconds, with a default of 7200 seconds; cross-origin sources are an array of origin strings.
- `web.jwt_secret_env_var` is the name of the environment variable holding the signing key, defaulting to `GYM_JWT_SECRET`; at startup the Web API requires that variable to provide a random key of at least 32 bytes.
- A relative log directory is resolved into an absolute path relative to the directory where the configuration file is located.
- When the environment variable `DB_PASSWORD` is present, it overrides the database password in the configuration file.

### 5.2 `load_config`

```python
def load_config(config_path: str | None = None) -> AppSettings: ...
```

- Input: an optional JSON path; `None` means `config.json` in the current directory.
- Returns: the `AppSettings` that has passed type, range, unknown-field and time zone validation.
- Exceptions: raises `InvalidInputError` when the file is missing, UTF-8 decoding fails, the JSON has a syntax error, a field is missing or a value is invalid.
- Data changes: none; reading the configuration does not create directories, files or database resources.

### 5.3 Main Entry

```python
def parse_args(argv: list[str] | None = None) -> StartupOptions: ...
def main(argv: list[str] | None = None) -> int: ...
```

`parse_args` accepts `--config PATH`, `--tui` and `--help`, and returns `StartupOptions`; the exit code for help is 0 and the exit code for argument errors is 2. When `--tui` is passed, `main` prints "TUI is not ready yet; please start with the default CLI." to standard error before loading configuration and connecting to the database, and returns 1.

`main` runs in the following order:

1. Parse the arguments;
2. Load the configuration;
3. Create the `App`;
4. Start the infrastructure and business services;
5. Run the default CLI;
6. Shut down the application resources.

Normal exit, EOF and Ctrl+C return 0; failures in configuration, startup, running or resource shutdown return 1. Project exceptions print their safe Chinese message to the terminal; unknown exceptions print a fixed notice, and the details are handed to the logging system.

### 5.4 `App` Lifecycle

`App.start` creates the database resources and assembles `LogicBundle` and the CLI, and by default also starts the periodic tasks. Both the CLI and the Web API gain the recommendation snapshot refresh and waitlist recovery capabilities; tests can explicitly pass `with_worker=False`. `App.close` first stops and waits for the Worker, then cleans up the identity and database resources.

```python
class App:
    def __init__(self, settings: AppSettings) -> None: ...
    def start(self, *, with_worker: bool = True) -> None: ...
    def run(self, *, tui: bool = False) -> int: ...
    def close(self) -> None: ...
    def get_actor(self) -> Actor: ...
    def set_actor(self, actor: Actor) -> None: ...
    def logout(self) -> None: ...
```

#### `App.__init__`

- Input: the validated `AppSettings`.
- Returns: a new application instance.
- Exceptions: no business exceptions.
- Data changes: only stores the configuration and initialises empty resource references.

#### `App.start`

- Input: `with_worker` specifies whether the periodic tasks are also started, defaulting to `True`.
- Returns: `None`.
- Exceptions: starting twice raises `InvalidState`; unavailable log resources or password hashing utilities raise `ResourceError`; a database connection failure raises `StorageError`; an incomplete structure, a version mismatch or an operation constraint on the operation record table missing a registered operation name raises `InvalidState`.
- Data changes: creates the database engine and session factory, checks the database structure, and assembles the domain services, `LogicBundle`, CLI Handlers and `GymCLI`; when `with_worker=True` it separately starts the waitlist reconciliation and recommendation refresh tasks. A Worker task failure only records the task name and exception type, and the application can still start. Structure upgrades are performed by the database maintenance commands; ordinary startup only reads the structure to check it.
- Logging: the operation log is initialised before assembly (written to `app.log`); after assembly is fully completed, one `app.start` success event is recorded, and when assembly raises any exception, an `app.start` failure event is recorded first and then the exception is re-raised unchanged.

#### `App.run`

- Input: `tui` specifies the entry: `False` (default) runs the default CLI; the terminal interface corresponding to `True` is not implemented.
- Returns: when `tui=False` it is the exit code of the interface process; when `tui=True` it prints "TUI is not ready yet; please start with the default CLI." to standard output and returns 1.
- Exceptions: when `tui=False` and the application has not started, raises `InvalidState`, and interactive run exceptions propagate to the main entry and are converted by it; when `tui=True` it does not check whether the application has started and does not raise.
- Data changes: business data changes are performed by the Logic use cases called by the interface; `App.run` only manages the interactive flow.

#### `App.close`

- Input: none.
- Returns: `None`.
- Exceptions: when the Worker has not stopped within 30 seconds or releasing the database connection pool fails, raises `ResourceError` or `StorageError`; an interruption exception propagates to the main entry.
- Data changes: first asks the Worker to stop accepting periodic tasks and waits for the current task to end, then clears the identity, interface, Logic and service references, clears the session factory reference and releases the database engine. If the Worker times out while still using the session factory, the Logic, service, session factory and engine references are kept and another call to `close` is allowed; this path does not write application logs, and the main entry prints "Failed to shut down application resources; please check and start again." to standard error and exits with code 1; after the engine is released successfully the references are cleared.
- Logging: one `app.exit` event is recorded according to the engine release result (success is recorded as success, an exception during release is recorded as failure), after which the operation log is closed; when the Worker stop times out and raises `ResourceError`, `app.exit` is not recorded, and the retained resources are released by calling `close` again.

#### `App.get_actor`

- Input: none.
- Returns: the current `Actor`.
- Exceptions: raises `AuthenticationError` when not logged in.
- Data changes: none.

#### `App.set_actor`

- Input: the trusted `Actor` returned by `AuthLogic.login`.
- Returns: `None`.
- Exceptions: no business exceptions.
- Data changes: updates the current identity within the process without writing to the database.

#### `App.logout`

- Input: none.
- Returns: `None`.
- Exceptions: no business exceptions.
- Data changes: clears the current identity within the process and the interface state associated with the login session, without writing to the database.

### 5.5 Logic Assembly

```python
@dataclass(frozen=True, kw_only=True)
class LogicBundle:
    auth: AuthLogic
    members: MemberLogic
    products: ProductLogic
    sales: SalesLogic
    entitlements: EntitlementLogic
    access: AccessLogic
    courses: CourseLogic
    reservations: ReservationLogic
    attendance: AttendanceLogic
    reviews: ReviewLogic
    equipment: EquipmentLogic
    measurements: MeasurementLogic
    reports: ReportLogic
    notifications: NotificationLogic
    recommendations: RecommendationLogic
```

In the target assembly, the App first creates the domain services and then injects the session factory to assemble each Logic. The CLI and HTTP routes obtain the Logic they need; the Worker obtains the waitlist reconciliation and recommendation refresh entries. The identity service lets other domain services re-verify accounts, roles and linked profiles. The product flow combines the two product services, and the course flow combines the coach, course and room services; the reservation flow combines the booking, waitlist, course and notification services. The App keeps the lifecycle reference of the session factory, and business calls have Logic create the Session; business services receive this Session in method parameters.

## 6. Database Connections and Transactions

### 6.1 Engine and Sessions

```python
CURRENT_SCHEMA_VERSION: int = 4
OPERATION_CHECK_CONSTRAINT: str = "ck_operation_records_operation"
REQUIRED_OPERATION_CHECK_VALUES: tuple[str, ...] = ("report_fault", "create_coach")

def create_engine(settings: AppSettings) -> Engine: ...
def create_session_factory(engine: Engine) -> Callable[[], Session]: ...
def check_connection(engine: Engine) -> None: ...
def check_schema(
    engine: Engine, required_version: int = CURRENT_SCHEMA_VERSION,
) -> None: ...
def missing_operation_check_values(check_clauses: Sequence[str]) -> tuple[str, ...]: ...
def outdated_operation_check_message(missing: list[str]) -> str: ...
def close_engine(engine: Engine) -> None: ...
```

`check_schema` reads the definition of the operation constraint on the operation record table from `information_schema.check_constraints` by constraint name, and only recognises the literals inside single quotes in the definition (in the definition reported by the database, single quotes are preceded by an escaping backslash, which is restored before comparison). When the structure script modifies the CHECK values in place (for example, adding `report_fault` to the operation constraint), the newly added values are registered in `REQUIRED_OPERATION_CHECK_VALUES` in step; when the constraint lacks a registered operation name, the structure check rejects `check` and ordinary startup, with a hint to reinitialise a brand-new database.

`create_engine` creates the connection pool with a `mysql+pymysql` URL object, and the connection string does not enter ordinary logs. The connection pool is configured as follows:

- `pool_size` takes the configuration value;
- `max_overflow=0`;
- the pool wait and connection timeouts are 5 seconds;
- the read and write timeout is 30 seconds;
- `pool_pre_ping=True`;
- the isolation level is `REPEATABLE READ`;
- new connections use UTC;
- the SQL mode uses strict transaction table mode and rejects zero dates.

Interface contracts:

- `create_engine` takes `AppSettings` and returns `Engine`; creation failure raises `StorageError`; it only creates the connection pool object.
- `create_session_factory` takes `Engine` and returns a factory that produces an independent Session on each call; there are no data changes.
- `check_connection` executes `SELECT 1`, returns `None` on success and raises `StorageError` on failure; there are no data changes.
- `check_schema` reads the required tables, the latest structure version and the definition of the operation constraint on the operation record table, and returns `None` on success; a missing table, missing version, mismatched version or a constraint missing a registered operation name raises `InvalidState`, and a query failure raises `StorageError`; there are no data changes.
- `close_engine` releases the connection pool and returns `None`; failure raises `StorageError`, and EOF and KeyboardInterrupt continue to propagate.

### 6.2 Transaction Interface

```python
def transaction(
    session: Session,
    *,
    request_id: str | None = None,
    record_id: int | None = None,
) -> AbstractContextManager[Session]: ...
```

- Input: the current business Session, and the request ID or record ID used for verification when the commit outcome is unknown.
- Returns: a transaction context manager.
- Exceptions: when the transaction body or `flush()` fails, it rolls back and re-raises the original exception; when `commit()` fails, it rolls back the local session and raises `OutcomeUnknownError` carrying the verification IDs. Read-only entries (use-case entries that only query and do not write data, calling `transaction` without IDs) likewise raise `OutcomeUnknownError` with both IDs empty when `commit()` fails; read-only entries write nothing and can simply be retried.
- Data changes: when the context exits normally it first calls `flush()` and then `commit()`; the exception path rolls back the current transaction.

Idempotent write operations with a `request_id` pass the original request ID into `transaction`. Operations that change the status of an existing record may pass a `record_id`. When the commit outcome is unknown, the interface guides the user to query the result using the original ID.

## 7. Database Maintenance Commands

### 7.1 Result Types

```python
@dataclass(frozen=True, kw_only=True)
class InitResult:
    tables_created: int
    schema_version: int

@dataclass(frozen=True, kw_only=True)
class SchemaCheckResult:
    current_version: int
    required_version: int

@dataclass(frozen=True, kw_only=True)
class SeedResult:
    accounts_created: int
    members_created: int
    coaches_created: int

@dataclass(frozen=True, kw_only=True)
class DemoPasswordInput:
    member_password: str = field(repr=False)
    coach_password: str = field(repr=False)
    receptionist_password: str = field(repr=False)
    admin_password: str = field(repr=False)
```

### 7.2 `init_database`

```python
def init_database(connection: Connection) -> InitResult: ...
```

- Input: the dedicated connection held by the database command.
- Returns: the number of tables successfully created and the final structure version.
- Exceptions: raises `InvalidState` when the target database already has objects or the structure lock is occupied; raises `StorageError` when reading or validating the script fails; raises `InitializationError` when execution fails, carrying the confirmed completed tables, the failed step and an unknown-outcome flag.
- Data changes: executes `sql/001_initial_schema.sql` in dependency order, and records structure version 4 after the structure validation completes.

Initialisation uses a MySQL named lock based on a digest of the database name. The same connection holds the named lock, executes the DDL and writes the version record. The statement types, table order and table names in the initial script are validated by a command whitelist.

### 7.3 `check_database_schema`

```python
def check_database_schema(connection: Connection) -> SchemaCheckResult: ...
```

- Input: the dedicated connection held by the database command.
- Returns: the current structure version and the required structure version.
- Exceptions: raises `InvalidState` when a required table or the version record is missing, the version is not 4, or the operation constraint on the operation record table lacks a registered operation name; raises `StorageError` when reading the database fails.
- Data changes: none; checks the required tables and reads `schema_versions` to confirm the structure version is 4, and reads the definition of the operation constraint on the operation record table to confirm that every registered operation name is in the constraint.

The target structure is created by `sql/001_initial_schema.sql`. When the table, version or constraint checks fail, the command suggests reinitialising an empty database or using a database that conforms to the target structure.

### 7.4 `seed_demo_data`

```python
def seed_demo_data(
    session: Session,
    passwords: DemoPasswordInput,
    *,
    seed: int | None = None,
) -> SeedResult: ...
```

- Input: the caller's transaction Session, the plaintext passwords of the four kinds of demo account and an optional random seed.
- Returns: the number of accounts, member profiles and coach profiles created.
- Exceptions: raises `InvalidState` when the database is not initialised; raises `ConflictError` when a demo account already exists or a unique constraint conflicts; raises `InvalidInputError` when a password is invalid; raises `StorageError` when writing fails.
- Data changes: creates member, coach, receptionist and administrator accounts, stores password hashes using independent random salts, and creates one member profile and one coach profile. Commit or rollback is done by the caller's transaction.

### 7.5 Database Command Entry

```python
def main(argv: list[str] | None = None) -> int: ...
```

Supports:

- `python -m src.cmd.db init --config PATH`
- `python -m src.cmd.db check --config PATH`
- `python -m src.cmd.db seed --config PATH [--seed N]`

Returns 0 on success, 1 on run failure and 2 on argument errors. When the user cancels password input it returns 0. When reading the four kinds of password, `seed` uses hidden input and asks for confirmation a second time.

## 8. Common CLI

### 8.1 Input Collection

`src/ui/cli/prompts.py` provides the following interfaces:

- `prompt_password(label) -> str`: reads the raw password without echo; raises `ResourceError` when the terminal cannot hide the input.
- `prompt_text(label, allow_empty=False) -> str`: strips leading and trailing whitespace and validates that the field is required.
- `prompt_optional_text(label) -> str | None`: returns `None` for empty input.
- `prompt_int(label, minimum=None, maximum=None) -> int`: reads a decimal integer and validates it against a closed interval.
- `prompt_decimal(label, minimum=None) -> Decimal`: reads a finite decimal number with at most two decimal places.
- `prompt_date(label) -> date`: reads a `YYYY-MM-DD` date.
- `prompt_datetime(label, timezone_name) -> datetime`: reads `YYYY-MM-DD HH:MM` in the store time zone, rejects instants that are repeated or non-existent because of daylight saving time, and returns UTC.
- `prompt_confirm(label) -> bool`: reads a confirmation result.
- `prompt_member_id() -> int`: reads a positive-integer member ID.

The text, number, date and confirmation interfaces interpret `q` or `Q` as cancellation and raise `InputCancelled`; password input keeps the original character semantics. EOF and Ctrl+C propagate to the process entry.

### 8.2 Menus and Operation Calls

```python
@dataclass(frozen=True, kw_only=True)
class MenuItem:
    key: str
    label: str
    operation: str
    action: Callable[[], None]

@dataclass(frozen=True, kw_only=True)
class CliHandlers:
    auth: AuthHandler
    member: MemberHandler
    product: ProductHandler
    course: CourseHandler
    booking: BookingHandler
    attendance: AttendanceHandler
    review: ReviewHandler
    equipment: EquipmentHandler
    measurement: MeasurementHandler
    report: ReportHandler
    notification: NotificationHandler
    recommendation: RecommendationHandler
```

```python
def invoke_action(
    action: Callable[[], None],
    *,
    operation: str,
    actor_id: int | None = None,
    request_id: str | None = None,
) -> ErrorResult: ...
```

An Handler's constructor receives the corresponding Logic, as well as the reading, setting and logout callbacks of the current identity and the display time zone. Business methods, pagination callbacks and result verification uniformly call Logic.

The read-only `current_role` property of the review, body measurement and report Handlers serves the menu selection entry. Members can submit a rating and a comment in the review menu, and members, coaches and administrators can view details or browse pages. Members can query their own body measurements, coaches can record and query authorised body measurements, front desk can query payments, and administrators can query payments and business statistics and export them. For CSV, the Handler displays the suggested file name, and after obtaining the save path and confirmation writes it with exclusive creation; if the file already exists or output fails, it raises `ResourceError`.

After logging in, enter the booking ID from the "check-in" menu and, after confirmation, perform an ordinary check-in. Coaches and administrators can additionally choose present or absent and, after confirmation, submit a correction. On success, the booking and check-in times are displayed in the store time zone. Entering `q` or declining confirmation returns to the menu.

`invoke_action` executes one Handler operation. On success or deliberate cancellation it returns `ErrorResult(message="", action="continue")`; project exceptions and unknown exceptions are handed to `handle_error`; EOF and Ctrl+C continue to propagate.

`GymCLI.run()` is responsible for the login menu, the role module menus, submenus, logging out and exiting the program. Menu visibility is used to simplify navigation, and the service layer continues to enforce permission checks. `ErrorResult.action` is:

- `continue`: show a notice and stay at the current interaction level;
- `login`: clear the current identity and return to the login entry;
- `exit`: end the CLI and return a failure exit code;
- `verify`: display the request ID or record ID and guide the user to verify the result.

### 8.3 Browsing Pages

```python
def browse_pages(
    fetch_page: Callable[[PageRequest], Page[T]],
    format_page: Callable[[Page[T]], str],
    *,
    page_size: int = 20,
) -> None: ...
```

- Input: the paginated query callback, the page formatting callback and the number of items per page.
- Returns: `None`.
- Exceptions: raises `InvalidInputError` for an invalid page size; deliberate cancellation raises `InputCancelled`; query exceptions propagate to the operation boundary.
- Data changes: none.

On first entry it queries page 1; `n` and `p` move forward and backward, and `0` returns. After the filter conditions change, a new browsing process is created and it returns to page 1.

### 8.4 Formatting

Detail Formatters receive one explicit View and list Formatters receive `Page[View]`, both returning a Chinese `str`. Uniform display rules:

- amounts are shown with two decimal places;
- statuses are mapped into Chinese;
- empty values are shown as "—";
- instants are converted to the store time zone and shown with the offset;
- pure dates are shown in ISO date form;
- the middle four digits of member phone numbers are masked;
- control characters from business data are converted into visible escape text;
- paginated results show the current page, the total and an empty-page notice.

## 9. Accounts, Identity and Permissions

### 9.1 Common Types

```python
Role = Literal["member", "coach", "receptionist", "admin"]
CourseKind = Literal["private"]
MemberStatus = Literal["active", "archived"]
GymCardStatus = Literal["active", "void"]
LessonPackageStatus = Literal["active", "void"]
SessionStatus = Literal["scheduled", "completed", "cancelled"]
BookingStatus = Literal[
    "reserved", "checked_in", "completed", "cancelled", "no_show"
]
PaymentMethod = Literal["cash", "card", "transfer"]
GymCardStartPolicy = Literal["immediate", "append"]
GiftActivationPolicy = Literal["immediate", "append"]
GymCardKind = Literal["duration", "visit"]
EntrySourceKind = Literal["duration_gym_card", "visit_gym_card", "booking"]
EquipmentStatus = Literal["available", "maintenance", "retired"]
WaitlistStatus = Literal["waiting", "promoted", "cancelled", "closed"]
NotificationKind = Literal["waitlist_promoted", "waitlist_closed"]
CONFIRMED_BOOKING_STATUSES: frozenset[BookingStatus] = frozenset(
    {"reserved", "checked_in"}
)
OperationName = Literal[
    "create_member",
    "create_coach",
    "sell_gym_card",
    "sell_lesson_package",
    "create_session",
    "cancel_session",
    "book",
    "cancel_booking",
    "register_entry",
    "join_waitlist",
    "report_fault",
]

@dataclass(frozen=True, kw_only=True)
class Actor:
    account_id: int
    role: Role
    member_id: int | None
    coach_id: int | None

@dataclass(frozen=True, kw_only=True)
class AccountInput:
    username: str
    password: str = field(repr=False)
    role: Role

@dataclass(frozen=True, kw_only=True)
class AccountView:
    id: int
    username: str
    role: Role
    is_active: bool
    member_id: int | None
    coach_id: int | None

@dataclass(frozen=True, kw_only=True)
class MemberAccountLinkInput:
    account_id: int
    member_id: int

@dataclass(frozen=True, kw_only=True)
class CoachAccountLinkInput:
    account_id: int
    coach_id: int
```

Identity invariants:

- The `member` role is linked to one member profile: `member_id` is set and `coach_id` is `None`; both `active` and `archived` profiles can log in and query their own history.
- The `coach` role is linked to one enabled coach profile: `coach_id` is set and `member_id` is `None`.
- `receptionist` and `admin` are not linked to a member or coach profile, and both profile IDs are `None`.
- Identity verification fails when the account is disabled, the role does not match the profile or the linked coach profile is disabled. Archiving a member profile is refused by the write services for new business and does not invalidate the identity.

The username is stripped of leading and trailing whitespace and converted to lowercase, and only 3 to 50 ASCII letters, digits and underscores are allowed. The password is validated as given, with a length of 6 to 32 characters, and only ASCII letters, digits, hyphens and underscores are allowed.

### 9.2 `AuthService`

```python
# src/services/auth_service.py
class AuthService:
    def __init__(self, *, log_config: LogConfig) -> None: ...
```

The constructor input is the validated logging configuration, and it returns an `AuthService` instance; the database Session is passed explicitly on each call. The constructor stores the configuration and pre-heats the placeholder hash used for constant-time validation at login (see 9.3); if the hashing utilities are unavailable it raises `ResourceError`; accounts, identity and log queries are executed at call time.

The current identity query is handled by `AuthLogic.get_current_actor(actor) -> Actor`. Logic creates a short Session, calls `verify_actor` and returns the identity verified against the database; when the account is disabled or the role or association has changed, it raises `AuthenticationError`. This query is used for restoring the terminal display and for `GET /auth/me`.

#### `login`

```python
def login(self, session: Session, username: str, password: str) -> Actor: ...
```

- Input: the username and the plaintext password.
- Returns: an `Actor` that satisfies the role-profile invariants.
- Permissions: public login entry.
- Exceptions: raises `AuthenticationError` when any of the input format, credentials, account status, profile association or profile status checks fails; raises `ResourceError` when the password utilities are unavailable; raises `StorageError` on a storage failure.
- Data changes: no business data changes; records one redacted login-result log.

After normalising the username, the service reads the account, verifies the password using Argon2id, and obtains the associated profile. When the account does not exist, it likewise performs one Argon2id verification on a format-valid password and discards the result, so that the response time matches the wrong-password branch and does not reveal whether the account exists. When obtaining the associated profile it first locks the account row, then locks the existing profile row by primary key; after locking, it performs one locking read to re-verify the existing association row, and if the association has been handed over it returns the new profile. The terminal prompt uses a consistent authentication-failure message for a non-existent username, a wrong password and an abnormal account status.

#### `create_account`

```python
def create_account(self, session: Session, actor: Actor, data: AccountInput) -> AccountView: ...
```

- Input: the current operator and the complete `AccountInput`.
- Returns: the `AccountView` of the new account.
- Permissions: administrator.
- Exceptions: raises `AuthenticationError` when the identity is invalid; raises `PermissionDenied` for a non-administrator; raises `InvalidInputError` when the username or password format is invalid; raises `ConflictError` when the username is duplicated; raises `ResourceError` when the hashing utilities are unavailable; raises `StorageError` or `OutcomeUnknownError` on a storage failure.
- Data changes: normalises the username, generates a password hash with a random salt using Argon2id, and creates an enabled account; the plaintext password is not stored; records a redacted operation log.

#### `get_account`

```python
def get_account(self, session: Session, actor: Actor, account_id: int) -> AccountView: ...
```

- Input: the current operator and the target account ID.
- Returns: `AccountView`.
- Permissions: administrator.
- Exceptions: raises `AuthenticationError` when the identity is invalid; raises `PermissionDenied` for a non-administrator; raises `NotFoundError` when the account does not exist; raises `StorageError` on a storage failure.
- Data changes: none.

#### `list_accounts`

```python
def list_accounts(self, session: Session, actor: Actor, query: NamedQuery) -> Page[AccountView]: ...
```

- Input: the current operator, and the username keyword, enabled status and pagination conditions.
- Returns: a `Page[AccountView]` paginated stably by account `id` ascending.
- Permissions: administrator.
- Exceptions: raises `AuthenticationError` when the identity is invalid; raises `PermissionDenied` for a non-administrator; raises `InvalidInputError` when the query or pagination conditions are invalid; raises `StorageError` on a storage failure.
- Data changes: none.

#### `set_account_active`

```python
def set_account_active(
    self, session: Session,
    actor: Actor,
    account_id: int,
    active: bool,
) -> AccountView: ...
```

- Input: the current operator, the target account ID and the target enabled status.
- Returns: the modified `AccountView`.
- Permissions: administrator.
- Exceptions: raises `AuthenticationError` when the identity is invalid; raises `PermissionDenied` for a non-administrator; raises `NotFoundError` when the account does not exist; raises `InvalidState` when disabling the last enabled administrator; raises `StorageError` or `OutcomeUnknownError` on a storage failure.
- Data changes: updates the target account's `is_active` and records a redacted operation log.

Concurrency rule: the operator and the target account are acquired in ascending `account_id` order in one locking current read. When disabling an administrator, the same query also locks all enabled administrators; after the complete lock set is acquired, it re-verifies the operator, the target status and the number of enabled administrators.

#### `link_member`

```python
def link_member(
    self, session: Session,
    actor: Actor,
    data: MemberAccountLinkInput,
) -> AccountView: ...
```

- Input: the current operator, the member account ID and the member profile ID.
- Returns: the target `AccountView` after linking; re-submitting the same link returns the current result.
- Permissions: administrator.
- Exceptions: raises `AuthenticationError` when the identity is invalid; raises `PermissionDenied` for a non-administrator; raises `NotFoundError` when the account or profile does not exist; raises `InvalidState` when the account role is not `member`; raises `ConflictError` when the account or profile already has another association; raises `StorageError` or `OutcomeUnknownError` on a storage failure.
- Data changes: creates a `member_account_links` record and records a redacted operation log.

Concurrency rule: the operator account and the target account are locked in ascending ID order, then the member profile is locked; the database's bidirectional unique constraint serves as the final safeguard against duplicates.

#### `link_coach`

```python
def link_coach(
    self, session: Session,
    actor: Actor,
    data: CoachAccountLinkInput,
) -> AccountView: ...
```

- Input: the current operator, the coach account ID and the coach profile ID.
- Returns: the target `AccountView` after linking; re-submitting the same link returns the current result.
- Permissions: administrator.
- Exceptions: the same as `link_member`; the account role must be `coach`.
- Data changes: creates a `coach_account_links` record and records a redacted operation log.
- Concurrency rule: the operator account and the target account are locked in ascending ID order, then the coach profile is locked; the database's bidirectional unique constraint serves as the final safeguard against duplicates.

#### `relink_member` and `relink_coach`

```python
def relink_member(
    self, session: Session, actor: Actor, account_id: int, member_id: int,
) -> AccountView: ...
def relink_coach(
    self, session: Session, actor: Actor, account_id: int, coach_id: int,
) -> AccountView: ...
```

- Input: the target account and the ID of the new profile of the same role; the account may currently have no association or an association to another profile.
- Returns: the `AccountView` after correcting the association; if the target association is already the current association it returns the current result.
- Permissions: administrator only.
- Exceptions: raises `NotFoundError` when the account or profile does not exist; raises `InvalidState` when the role does not match or the coach profile is disabled; raises `ConflictError` when the new profile is already associated with another account; identity or storage failures follow the unified exception handling of the account service.
- Data changes: in one transaction, deletes the target account's original association and creates a new association, keeping the account and profiles, and records a structured audit log that does not contain names, phone numbers or body measurement details.
- Transaction: first locks the operator account and the target account in ascending `account_id` order, then locks the old profile and the new profile in ascending profile primary key order; under the locks it re-verifies the role, the current relationship and bidirectional uniqueness. The member and coach interfaces use symmetric flows.

#### `verify_actor`

```python
def verify_actor(self, session: Session, actor: Actor) -> Actor: ...
```

- Input: the Session of the caller's current transaction and the in-process Actor.
- Returns: the latest `Actor` verified against the database.
- Permissions: called by all business services within a transaction.
- Exceptions: raises `AuthenticationError` when the account does not exist, is disabled, the role has changed, the profile association has changed, the coach profile is disabled or the role-profile invariants do not hold; raises `StorageError` on a storage failure. When the linked member is `archived` it still returns a trusted `Actor`.
- Data changes: none; locks the account and the associated profile until the caller's transaction ends.

Identity locks are acquired in global order, and the locking current read re-verifies the latest account status, role and profile association; the locks are kept until Logic ends this transaction. Read-only use cases likewise verify identity first, then read the business snapshot in the same short Session. Business queries for details, pagination and reports use ordinary consistent reads; the count and the data of the same pagination use the same snapshot.

#### `open_log_snapshot`

```python
def open_log_snapshot(self, session: Session, actor: Actor) -> LogSnapshot: ...
```

- Input: the current operator.
- Returns: a fixed `LogSnapshot` used for one log browsing session.
- Permissions: administrator.
- Exceptions: raises `AuthenticationError` when the identity is invalid; raises `PermissionDenied` for a non-administrator; raises `ResourceError` when the log files or the cross-process lock are unavailable.
- Data changes: none; reads the current log and the backups up to the number allowed by the configuration and copies them into an in-memory snapshot.

#### `query_logs`

```python
def query_logs(
    self, session: Session,
    actor: Actor,
    query: LogQuery,
    *,
    snapshot: LogSnapshot,
) -> Page[LogEntry]: ...
```

- Input: the current operator, the filter and pagination conditions, and the fixed snapshot returned by `open_log_snapshot`.
- Returns: a `Page[LogEntry]` in reverse chronological order, and for the same time in reverse file-record order.
- Permissions: administrator; identity is re-verified on every filter and page turn.
- Exceptions: raises `AuthenticationError` when the identity is invalid; raises `PermissionDenied` for a non-administrator; raises `InvalidInputError` when the conditions are invalid; raises `ResourceError` when the log resources are unavailable.
- Data changes: none; filtering and page turns within the same browsing session reuse the same snapshot, and a refresh creates a new snapshot.

### 9.3 Password Interfaces

```python
def hash_password(password: str) -> str: ...
def verify_password(password: str, password_hash: str) -> bool: ...
def prepare_dummy_hash() -> None: ...
def verify_against_dummy(password: str) -> None: ...
```

`hash_password` validates that the password is 6 to 32 ASCII letters, digits, hyphens or underscores, and returns an Argon2id hash containing the algorithm, parameters and a random salt; an invalid format raises `InvalidInputError`, and unavailable dependencies raise `ResourceError`.

`verify_password` verifies a plaintext password that matches the above format, returning `True` on a match and `False` on a mismatch or an invalid input format; a corrupted stored hash raises `StorageError`, and unavailable dependencies raise `ResourceError`.

`prepare_dummy_hash` generates and caches a fixed placeholder hash, and repeated calls have no effect; it must be called before accepting login requests (in the `AuthService` constructor), and unavailable dependencies raise `ResourceError`. `verify_against_dummy` runs one validation with the same parameters as `verify_password` against that placeholder hash for a format-valid password and discards the result, for the branch used at login when the account does not exist, so that this branch has the same response time as the wrong-password branch; when `prepare_dummy_hash` has not been called it raises `ResourceError`, does not generate a hash within the request, and otherwise raises the same exceptions as `verify_password`.

## 10. Error Handling

### 10.1 Exception Classification

All project exceptions that can be safely displayed inherit from `GymError`, whose `message` is a safe Chinese notice.

| Exception | Usage scenario |
|---|---|
| `InvalidInputError` | The type, format, length, range or combination of conditions is invalid |
| `AuthenticationError` | Login failed or the current trusted identity is invalid |
| `PermissionDenied` | The role or data ownership has no permission for the operation |
| `NotFoundError` | The record does not exist or is not visible to the operator |
| `InvalidState` | The current state does not allow the operation |
| `ConflictError` | A unique value, duplicate request or concurrent state conflict |
| `GymCardNotEligible` | The gym card whose ownership has been confirmed has a status or date that does not satisfy entry |
| `BookingEntryNotEligible` | The booking whose ownership has been confirmed has a status or business date that does not satisfy entry |
| `LessonPackageNotEligible` | The lesson package whose ownership has been confirmed has a status or session date that does not satisfy booking |
| `InsufficientLessonCredits` | The personal training session package does not have enough available session credits |
| `ScheduleConflict` | The member, coach or room has a time conflict |
| `CapacityExceeded` | The session does not have enough capacity |
| `SessionNotFull` | The session still has free places and cannot be joined as a waitlist entry; a subclass of `InvalidState`, on which the caller switches to a direct booking |
| `ResourceError` | Files, terminal capabilities or external tools are unavailable |
| `StorageError` | Database access or resource release failed |
| `OutcomeUnknownError` | The commit confirmation was lost and the result must be verified by ID |
| `InitializationError` | Initialisation was partially completed, carrying the completed tables and the failed step |

`InputCancelled` indicates that the user deliberately cancelled the input, and the interaction layer returns to the parent menu.

### 10.2 Handling Results

```python
ErrorAction = Literal["continue", "login", "exit", "verify"]

@dataclass(frozen=True, kw_only=True)
class ErrorResult:
    message: str
    action: ErrorAction
    request_id: str | None = None
    record_id: int | None = None
```

Exception classification and interface actions are uniformly provided by `handle_error` according to the rules in Section 10.3; check-in and attendance correction no longer have dedicated branches.

### 10.3 `handle_error`

```python
def handle_error(
    error: Exception,
    *,
    operation: str,
    actor_id: int | None = None,
    request_id: str | None = None,
    fatal: bool = False,
) -> ErrorResult: ...
```

- Input: the exception, the fixed operation name, the optional operator ID, the request ID and the fatal flag.
- Returns: a safe Chinese notice, the interface action and the optional verification IDs.
- Exceptions: the handling function absorbs log write failures and returns the action required by the original business; EOF and KeyboardInterrupt propagate directly from the call boundary.
- Data changes: records one redacted log; it does not touch business transactions or the database session.

Classification rules: a business rejection uses WARNING and `continue`; an invalid identity uses WARNING and `login`; a storage or unknown system error uses ERROR and `exit`; `OutcomeUnknownError` uses ERROR and `verify`. When `fatal=True` the action is fixed to `exit`.

## 11. Logging System

### 11.1 Log Records

```python
def configure_logging(settings: AppSettings) -> None: ...

def log_event(
    level: int,
    *,
    operation: str,
    outcome: str,
    actor_id: int | None = None,
    request_id: str | None = None,
    result_id: int | None = None,
    error: Exception | None = None,
    attendance_change: AttendanceChange | None = None,
) -> bool: ...

def log_success(operation: str, *, actor_id: int, result_id: int | None = None) -> None: ...

def log_failure(operation: str, error: Exception) -> None: ...

def report_log_failure(operation: str, error: Exception) -> None: ...

def close_logging() -> None: ...
```

`configure_logging` creates the log directory and the rotating handler, and the log file is `settings.log.directory / "app.log"`. An initialisation failure raises `ResourceError`, stopping the startup flow.

Writing and rotation hold a cross-process exclusive lock on the lock file `app.log.lock` in the same directory (on Windows `msvcrt` is used, on other platforms `fcntl`, acquiring the lock in non-blocking mode, retrying every 50 milliseconds when it cannot be acquired, waiting at most 5 seconds, and after a timeout failing this write); each write opens, appends and closes within the lock without keeping the log file handle for long; when the current file plus the new log exceeds the limit, `app.log` is renamed in turn to `app.log.1` through `app.log.<backup_count>`, and when `backup_count` is 0 it is truncated directly.

`log_event` receives the fixed operation name, the result category and the non-sensitive IDs, returns `True` on success, and returns `False` on a runtime write failure and prints a fixed notice to standard error. Log fields include:

- the UTC timestamp;
- the log level;
- `operation`;
- `outcome`: `success`, `rejected`, `failed` or `unknown`;
- `actor_id`, `request_id`, `result_id`;
- the exception type and the safe error message;
- the optional check-in status change;
- the stack frame composed of file name, line number and function name;
- the truncation marker.

A single log is at most 16 KiB. Passwords, connection strings, full contact details, SQL parameters, complete SQL, body measurement details and lesson package balances do not enter the logs. `GymError.message` may be used as the safe message; an unknown exception only records the type and the redacted stack location.

`report_log_failure(operation, error)` outputs the fixed notice for a log failure: it writes one line `操作日志记录失败（{operation}，{异常类型名}）` (operation log record failed) to standard error, containing only the operation name and the exception type; when the standard error stream is not writable it returns directly.

Caller convention: a log failure does not change the business result. When `log_event` raises an exception, the caller catches it and calls `report_log_failure` with the same operation name, and does not print, record a stack or write a separate log by itself; when it returns `False`, the fixed notice has already been printed by `log_event` and the caller does not repeat it. In both cases the exception does not enter the business flow. Exceptions are the outputs otherwise specified by the business contract, such as the structured correction record in 13.4.3.

`log_success` and `log_failure` are two fixed entries implemented according to the above convention: `log_success` records `success` at `INFO` level, with the field being the operation name, the operator account ID and the optional result ID, for the use-case layer to call after the transaction commits successfully; `log_failure` records `failed` at `ERROR` level, without the operator ID, request ID and result ID, with the exception field recording the type and safe message per the `log_event` convention, for system entries without an operator to call. When `log_event` raises an exception, both transfer to `report_log_failure` and do not raise to the caller.

`close_logging` flushes and releases the log file handle and allows repeated calls. A shutdown failure prints a fixed safe notice to standard error.

### 11.2 Log Query Types

```python
@dataclass(frozen=True, kw_only=True)
class AttendanceChange:
    before: Literal["reserved", "checked_in"]
    after: Literal["reserved", "checked_in"]
    before_checked_in_at: datetime | None = None
    after_checked_in_at: datetime | None = None
    corrected_at: datetime | None = None

@dataclass(frozen=True, kw_only=True)
class LogFrame:
    filename: str
    line_number: int
    function_name: str

@dataclass(frozen=True, kw_only=True)
class LogEntry:
    timestamp: datetime
    level: str
    operation: str
    outcome: str
    actor_id: int | None
    request_id: str | None
    result_id: int | None
    error_type: str | None
    error_message: str | None
    attendance_change: AttendanceChange | None = None
    frames: tuple[LogFrame, ...] = ()
    truncated: bool = False

@dataclass(frozen=True, kw_only=True)
class LogSnapshot:
    captured_at: datetime
    entries: tuple[LogEntry, ...]
    skipped_lines: int

@dataclass(frozen=True, kw_only=True)
class LogQuery:
    window: DateWindow | None = None
    level: str | None = None
    operation: str | None = None
    actor_id: int | None = None
    request_id: str | None = None
    paging: PageRequest = field(default_factory=PageRequest)
```

```python
def read_log_snapshot(directory: Path, *, backup_count: int) -> LogSnapshot: ...
def query_log_snapshot(snapshot: LogSnapshot, query: LogQuery) -> Page[LogEntry]: ...
```

`read_log_snapshot` copies the current log and `app.log.1` through `app.log.<backup_count>` within a cross-process file lock and parses them after releasing the lock. When there are no logs it returns an empty snapshot, lines with a corrupted format are counted in `skipped_lines`, and when the files or the lock are unavailable it raises `ResourceError`.

`query_log_snapshot` validates the query conditions, then filters, sorts stably and paginates within the fixed snapshot, returning `Page[LogEntry]`; invalid conditions raise `InvalidInputError`, and there are no data changes.

### 11.3 Local Log Command

```python
def main(argv: list[str] | None = None) -> int: ...
```

`python -m src.cmd.logs --config PATH` reads the log directory corresponding to the configuration under the local file permissions and enters the query interaction. A normal exit returns 0, a read failure returns 1 and argument errors return 2.


## 12. Members, Products, Sales and Entitlements Domain

The functional division for this chapter is in the [feature list](../../feature-list.csv), and the use-case entries are in Section 4.5.

### 12.1 Core Business Relationships

The system expresses the business with the following relationships:

1. The member profile Member is kept permanently, for relating purchases, bookings, entries and history.
2. The login account Account is responsible for authentication and roles, and member accounts are linked to profiles through MemberAccountLink.
3. The gym card GymCard provides ordinary gym membership and gym-entry eligibility.
4. The lesson package LessonPackage provides personal training session credits that can be booked, occupied and consumed.
5. Buying a lesson package can generate a gifted gym card according to a LessonPackageGiftRule.
6. A personal training booking can provide entry eligibility on the day of the session.
7. One sale creates a SaleOrder, SaleItem, Payment and the corresponding entitlements.

**Example: front desk buys 20 personal training sessions for a member**

The system completes within one transaction:
- creating the sale order and the personal training session sale item
- creating a 20-session lesson package
- creating one payment
- creating the gift grant and gym card when a gift rule is hit
- creating a duplicate-prevention operation record

The sales Logic coordinates the order, payment, lesson package and gift within the same transaction: all succeed, or they roll back together.

#### 12.1.1 Domain Boundaries

| Domain | Responsibilities |
|---|---|
| Identity and profiles | Account authentication, member profiles, account-profile associations |
| Gym cards | Card products, issued cards, validity periods, card origin |
| Lesson packages | Package products, sold packages, balances, booking occupation |
| Sales and payments | Orders, sale items, payments, gift origin |
| Bookings and session consumption | Bookings, occupation, cancellation, check-in, session consumption |
| Entry authorisation | Verifying one entry source based on a card or booking |

Modules connect to each other through IDs and View types. Business lists return `Page[T]`, details return a fixed View, and failures raise business exceptions.

#### 12.1.2 Derived States (Computed in Real Time from Data)

These states are computed from data and do not exist in the database:

- **Ordinary membership eligibility**: an available gym card on the specified date
  - Duration card: `status=”active”` and `valid_from <= date < valid_until`
  - Visit card: `status=”active”` and `remaining_entries > 0`
- **Duration card display status**: derives `not_started/active/expired` from `valid_from/valid_until`
- **Visit card display status**: derives `active/exhausted` from `remaining_entries`
- **Lesson package available credits**: `remaining_lessons - reserved_lessons`
- **Lesson package date eligibility**: `status=”active”`, and the session date falls within the valid period

The database only stores `active` or `void`; the other display states are computed at query time.

### 12.2 Common Types and Interface Contracts

#### 12.2.1 Enumerations and Type Aliases

This domain reuses `MemberStatus`, `GymCardStatus`, `LessonPackageStatus`, `PaymentMethod` and others defined in Section 9.1. This section adds the sales and entitlement origin types:

```python
EntitlementOriginKind = Literal["purchase", "gift"]
SaleKind = Literal["gym_card", "lesson_package"]
SaleItemKind = Literal["gym_card", "lesson_package"]
OperationResultKind = Literal[
    "member", "sale_order", "course_session", "booking", "gym_entry",
    "waitlist_entry",
]
```

`MemberStatus` indicates whether the profile accepts new business; it does not indicate whether the account can log in, nor whether it has ordinary membership.

#### 12.2.2 Member Profile Types

```python
@dataclass(frozen=True, kw_only=True)
class MemberInput:
    name: str
    phone: str | None

@dataclass(frozen=True, kw_only=True)
class MemberView:
    id: int
    name: str
    phone: str | None
    status: MemberStatus
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime

@dataclass(frozen=True, kw_only=True)
class MemberQuery:
    member_id: int | None = None
    keyword: str = ""
    status: MemberStatus | None = None
    paging: PageRequest = field(default_factory=PageRequest)

@dataclass(frozen=True, kw_only=True)
class MemberAccountLinkView:
    account_id: int
    member_id: int
    linked_at: datetime
    linked_by: int
```

Nullability conventions:

- phone=None means there is no contact detail, and an empty string is invalid.
- archived_at has a value only when status="archived".
- MemberView does not contain account_id; account associations are returned as MemberAccountLinkView through an independent query.

#### 12.2.3 Gym Card Product and Instance Types

```python
@dataclass(frozen=True, kw_only=True)
class DurationGymCardProductTerms:
    kind: Literal["duration"]
    name: str
    price: Decimal
    valid_days: int
    start_policy: GymCardStartPolicy

@dataclass(frozen=True, kw_only=True)
class VisitGymCardProductTerms:
    kind: Literal["visit"]
    name: str
    price: Decimal
    total_entries: int

GymCardProductTerms = (
    DurationGymCardProductTerms | VisitGymCardProductTerms
)

@dataclass(frozen=True, kw_only=True)
class DurationGymCardProductView:
    kind: Literal["duration"]
    id: int
    terms: DurationGymCardProductTerms
    is_sale_enabled: bool
    is_gift_enabled: bool
    created_at: datetime
    updated_at: datetime

@dataclass(frozen=True, kw_only=True)
class VisitGymCardProductView:
    kind: Literal["visit"]
    id: int
    terms: VisitGymCardProductTerms
    is_sale_enabled: bool
    created_at: datetime
    updated_at: datetime

GymCardProductView = (
    DurationGymCardProductView | VisitGymCardProductView
)

@dataclass(frozen=True, kw_only=True)
class PurchasedGymCardOriginView:
    sale_order_id: int
    sale_item_id: int

@dataclass(frozen=True, kw_only=True)
class GiftedGymCardOriginView:
    gift_grant_id: int
    trigger_sale_order_id: int
    trigger_sale_item_id: int
    gift_rule_id: int

GymCardOriginView = PurchasedGymCardOriginView | GiftedGymCardOriginView

@dataclass(frozen=True, kw_only=True)
class DurationGymCardView:
    kind: Literal["duration"]
    id: int
    member_id: int
    product_id: int
    name: str
    valid_days: int
    start_policy: GymCardStartPolicy
    valid_from: date
    valid_until: date
    status: GymCardStatus
    origin: GymCardOriginView
    created_at: datetime
    updated_at: datetime

@dataclass(frozen=True, kw_only=True)
class VisitGymCardView:
    kind: Literal["visit"]
    id: int
    member_id: int
    product_id: int
    name: str
    total_entries: int
    remaining_entries: int
    status: GymCardStatus
    origin: PurchasedGymCardOriginView
    created_at: datetime
    updated_at: datetime

GymCardView = DurationGymCardView | VisitGymCardView

@dataclass(frozen=True, kw_only=True)
class GymCardQuery:
    member_id: int | None = None
    kind: GymCardKind | None = None
    status: GymCardStatus | None = None
    origin_kind: EntitlementOriginKind | None = None
    valid_on: date | None = None
    expires_before: date | None = None
    paging: PageRequest = field(default_factory=PageRequest)

@dataclass(frozen=True, kw_only=True)
class GymMembershipView:
    member_id: int
    business_date: date
    is_member: bool
    eligible_card_ids: tuple[int, ...]
```

`GymCardProductTerms` and `GymCardView` are closed unions discriminated by `kind`. Duration cards provide eligibility by date and visit cards provide eligibility by remaining entries; both belong to the gym card domain and do not provide personal training session credits.

A duration card's `valid_until` excludes that date, and `valid_from` counts as the first day. For example, with `valid_from=2026-09-25` and `valid_days=30`, `valid_until=2026-10-25`, and the last valid day is 2026-10-24.

The meaning of start_policy:

- immediate: starts from the store's current day when the sale or gift transaction is created.
- append: starts from max(the store's current day, the maximum valid_until of all non-voided duration cards of that member).

A visit card requires `total_entries > 0`, the instance initially has `remaining_entries=total_entries`, and it has no effective date or expiry date. Product changes only affect subsequent issuance. A duration card stores a snapshot of the name, valid days, start and end dates and policy; a visit card stores a snapshot of the name and total entries.

#### 12.2.4 Lesson Package Products, Gift Rules and Instance Types

```python
@dataclass(frozen=True, kw_only=True)
class LessonPackageProductTerms:
    name: str
    price: Decimal
    lesson_credits: int
    valid_days: int | None

@dataclass(frozen=True, kw_only=True)
class LessonPackageProductView:
    id: int
    terms: LessonPackageProductTerms
    is_sale_enabled: bool
    created_at: datetime
    updated_at: datetime

# Business upper bound on the gift rule reward quantity: validated when creating and replacing rules, and re-verified on the locked rule when selling.
MAX_GIFT_REWARD_QUANTITY = 100

@dataclass(frozen=True, kw_only=True)
class LessonPackageGiftRuleInput:
    trigger_product_id: int
    reward_gym_card_product_id: int
    reward_quantity: int
    activation_policy: GiftActivationPolicy

@dataclass(frozen=True, kw_only=True)
class GiftRuleRevisionInput:
    reward_gym_card_product_id: int
    reward_quantity: int
    activation_policy: GiftActivationPolicy

@dataclass(frozen=True, kw_only=True)
class LessonPackageGiftRuleView:
    id: int
    trigger_product_id: int
    reward_gym_card_product_id: int
    reward_quantity: int
    activation_policy: GiftActivationPolicy
    version: int
    is_active: bool
    created_at: datetime
    updated_at: datetime

@dataclass(frozen=True, kw_only=True)
class LessonPackageGiftRuleQuery:
    trigger_product_id: int | None = None
    reward_gym_card_product_id: int | None = None
    is_active: bool | None = None
    paging: PageRequest = field(default_factory=PageRequest)

@dataclass(frozen=True, kw_only=True)
class LessonPackageView:
    id: int
    member_id: int
    product_id: int
    sale_order_id: int
    sale_item_id: int
    name: str
    total_lessons: int
    remaining_lessons: int
    reserved_lessons: int
    valid_from: date
    valid_until: date | None
    status: LessonPackageStatus
    created_at: datetime
    updated_at: datetime

    @property
    def available_lessons(self) -> int:
        return self.remaining_lessons - self.reserved_lessons

@dataclass(frozen=True, kw_only=True)
class LessonPackageQuery:
    member_id: int | None = None
    status: LessonPackageStatus | None = None
    valid_on: date | None = None
    expires_before: date | None = None
    available_lessons_at_most: int | None = None
    paging: PageRequest = field(default_factory=PageRequest)
```

Nullability conventions:

- LessonPackageProductTerms.valid_days=None means the lesson package has no date deadline; session credits are still constrained by the balance and the voided status.
- LessonPackageView.valid_until=None corresponds only to products without a deadline.
- A product with a deadline uses valid_until = valid_from + valid_days, and valid_until excludes that date.

An enabled `LessonPackageGiftRule` means that each purchase of one lesson package product specified by `trigger_product_id` triggers one gift, generating `reward_quantity` duration gym cards. The reward product must be a `DurationGymCardProductView` with `is_gift_enabled=True`, and visit cards cannot be gifts. A rule only applies to a single purchased package and does not accumulate purchase quantities across orders. With `activation_policy="immediate"`, `reward_quantity` must be 1; with `activation_policy="append"`, multiple cards are allowed to continue in sequence. The gift card name and valid days are taken from the duration card product locked within the sales transaction and saved as a snapshot, and the activation policy is saved as a rule snapshot.

#### 12.2.5 Sales, Payment and Gift Types

```python
@dataclass(frozen=True, kw_only=True)
class GymCardSaleInput:
    member_id: int
    gym_card_product_id: int
    method: PaymentMethod

@dataclass(frozen=True, kw_only=True)
class LessonPackageSaleInput:
    member_id: int
    lesson_package_product_id: int
    method: PaymentMethod

@dataclass(frozen=True, kw_only=True)
class SaleOrderView:
    id: int
    member_id: int
    kind: SaleKind
    total_amount: Decimal
    sold_at: datetime
    operator_id: int

@dataclass(frozen=True, kw_only=True)
class SaleOrderQuery:
    member_id: int | None = None
    kind: SaleKind | None = None
    operator_id: int | None = None
    window: DateWindow | None = None
    paging: PageRequest = field(default_factory=PageRequest)

@dataclass(frozen=True, kw_only=True)
class SaleItemView:
    id: int
    sale_order_id: int
    kind: SaleItemKind
    product_id: int
    product_name: str
    quantity: int
    unit_price: Decimal
    line_amount: Decimal

@dataclass(frozen=True, kw_only=True)
class PaymentView:
    id: int
    sale_order_id: int
    member_id: int
    member_name: str
    amount: Decimal
    method: PaymentMethod
    paid_at: datetime
    operator_id: int
    operator_name: str

@dataclass(frozen=True, kw_only=True)
class GiftGrantView:
    id: int
    member_id: int
    trigger_sale_order_id: int
    trigger_sale_item_id: int
    gift_rule_id: int
    sequence: int
    gym_card_id: int
    granted_at: datetime

@dataclass(frozen=True, kw_only=True)
class SaleOrderDetailView:
    order: SaleOrderView
    items: tuple[SaleItemView, ...]
    payment: PaymentView
    gym_cards: tuple[GymCardView, ...]
    lesson_packages: tuple[LessonPackageView, ...]
    gift_grants: tuple[GiftGrantView, ...]

@dataclass(frozen=True, kw_only=True)
class GymCardSaleResultView:
    order: SaleOrderView
    item: SaleItemView
    payment: PaymentView
    card: GymCardView

@dataclass(frozen=True, kw_only=True)
class LessonPackageSaleResultView:
    order: SaleOrderView
    item: SaleItemView
    payment: PaymentView
    package: LessonPackageView
    gift_grants: tuple[GiftGrantView, ...]
    gifted_cards: tuple[GymCardView, ...]
```

Each current sales interface creates one paid item with `quantity=1`. When no gift is triggered, `gift_grants`, `gifted_cards` and the corresponding collections in the detail return empty tuples rather than `None`. Gift cards do not generate a second payment, nor a zero-amount payment.

#### 12.2.6 Booking, Session Consumption and Entry Authorisation Types

```python
@dataclass(frozen=True, kw_only=True)
class BookingInput:
    member_id: int
    session_id: int
    lesson_package_id: int

@dataclass(frozen=True, kw_only=True)
class BookingView:
    id: int
    member_id: int
    member_name: str
    lesson_package_id: int
    session: SessionView
    status: BookingStatus
    booked_at: datetime
    checked_in_at: datetime | None
    closed_at: datetime | None

@dataclass(frozen=True, kw_only=True)
class ConsumptionView:
    id: int
    booking_id: int
    lesson_package_id: int
    lessons_used: int
    completed_at: datetime
    operator_id: int

@dataclass(frozen=True, kw_only=True)
class DurationGymCardEntrySourceInput:
    kind: Literal["duration_gym_card"]
    gym_card_id: int

@dataclass(frozen=True, kw_only=True)
class VisitGymCardEntrySourceInput:
    kind: Literal["visit_gym_card"]
    gym_card_id: int

@dataclass(frozen=True, kw_only=True)
class BookingEntrySourceInput:
    kind: Literal["booking"]
    booking_id: int

EntrySourceInput = (
    DurationGymCardEntrySourceInput
    | VisitGymCardEntrySourceInput
    | BookingEntrySourceInput
)

@dataclass(frozen=True, kw_only=True)
class EntryInput:
    member_id: int
    source: EntrySourceInput

@dataclass(frozen=True, kw_only=True)
class DurationGymCardEntryAuthorization:
    kind: Literal["duration_gym_card"]
    entry_id: int
    member_id: int
    business_date: date
    gym_card_id: int
    authorized_at: datetime

@dataclass(frozen=True, kw_only=True)
class VisitGymCardEntryAuthorization:
    kind: Literal["visit_gym_card"]
    entry_id: int
    member_id: int
    business_date: date
    gym_card_id: int
    remaining_entries: int
    authorized_at: datetime

@dataclass(frozen=True, kw_only=True)
class BookingEntryAuthorization:
    kind: Literal["booking"]
    entry_id: int
    member_id: int
    business_date: date
    booking_id: int
    authorized_at: datetime

EntryAuthorization = (
    DurationGymCardEntryAuthorization
    | VisitGymCardEntryAuthorization
    | BookingEntryAuthorization
)

@dataclass(frozen=True, kw_only=True)
class EntryView:
    id: int
    member_id: int
    authorization: EntryAuthorization
    business_date: date
    entered_at: datetime
    operator_id: int
```

`EntryInput` uses three named source types, and the caller must explicitly choose a duration card, a visit card or a booking. The output is always `EntryView`, and `authorization` is a closed union with a `kind` discriminator field.

A booking only references a LessonPackage. Session consumption only modifies the session credits of the LessonPackage and does not read or modify the GymCard.

### 12.3 Service Interfaces and Behaviour

#### 12.3.1 MemberService

```python
# src/services/member_service.py
class MemberService:
    def create_member(
        self, session: Session, actor: Actor, data: MemberInput, request_id: str
    ) -> MemberView: ...

    def get_member_by_request(
        self, session: Session, actor: Actor, request_id: str
    ) -> MemberView: ...

    def get_member(
        self, session: Session, actor: Actor, member_id: int
    ) -> MemberView: ...

    def list_members(
        self, session: Session, actor: Actor, query: MemberQuery
    ) -> Page[MemberView]: ...

    def update_member(
        self, session: Session,
        actor: Actor,
        member_id: int,
        data: MemberInput,
    ) -> MemberView: ...

    def set_member_status(
        self, session: Session,
        actor: Actor,
        member_id: int,
        status: MemberStatus,
    ) -> MemberView: ...
```

#### create_member

- Permissions: front desk, administrator.
- Input: the name after stripping leading and trailing whitespace is 1 to 100 characters; phone is None or 1 to 32 characters after stripping leading and trailing whitespace; request_id is a canonical UUID whose format is validated before entering the transaction (see 4.2).
- Returns: the newly created active profile; retrying with the same operator, operation name and input returns the original `MemberView`.
- Exceptions: PermissionDenied, InvalidInputError, ConflictError, StorageError, OutcomeUnknownError.
- Data changes: creates members and `operation_records(operation='create_member', result_id=members.id)`; no account or membership is created automatically.
- Transaction: identity verification, profile creation and the operation record are in the same transaction; when the commit outcome is unknown, call `get_member_by_request` with the original request_id to verify. The verification interface only allows the original operator and administrators; a missing or invisible record raises `NotFoundError`, and a mismatched operation type raises `ConflictError`.

#### get_member_by_request

- Permissions: the original operator and administrators; other identities are treated as unable to see it.
- Input: request_id is a canonical UUID whose format is validated before entering the transaction (see 4.2).
- Returns: the `MemberView` corresponding to that ID.
- Exceptions: InvalidInputError, NotFoundError, ConflictError, StorageError.
- Data changes: none.
- Transaction: a read-only short transaction; after verifying identity it performs ordinary reads of `operation_records` and the original member row, without additional locking.

#### get_member

- Permissions: a member can only query the profile associated with the current account; front desk and administrators can query all.
- Returns: a fixed `MemberView`.
- Exceptions: `NotFoundError` is used for both non-existence and unauthorised access, to avoid revealing whether a profile exists; raises `InvalidInputError` when member_id is not an integer from 1 to 2^63-1; raises `StorageError` when reading the database fails.
- Data changes: none.

#### list_members

- Permissions: a member only gets their own profile; front desk and administrators can paginate by conditions.
- Input: `keyword` after stripping leading and trailing whitespace is at most 100 characters (matching the name length limit); exceeding it raises `InvalidInputError` rather than silently truncating.
- Returns: stable pagination by id ascending; an empty result returns an empty Page.
- Exceptions: PermissionDenied for a coach or a member identity missing a linked profile; InvalidInputError when the filter or pagination parameters are invalid; raises `StorageError` when reading the database fails.
- Data changes: none.

#### update_member

- Permissions: front desk, administrator.
- Input: complete submission of the name and phone.
- Exceptions: PermissionDenied, NotFoundError, InvalidInputError, StorageError, OutcomeUnknownError.
- Data changes: only modifies member profile fields, without modifying accounts, cards or lesson packages.
- Transaction: locks the profile and returns the latest values under the lock after writing; when the commit outcome is unknown, carry the member ID (record_id) and the interface verifies by ID.

#### set_member_status

- Permissions: administrator.
- An `archived` profile keeps all its history and account associations; it can log in and query its own history, but new sales and bookings are refused. New entry registrations from a card source are refused; `reserved/checked_in` bookings that already existed before archiving can still serve as an entry source on the session's business date.
- Exceptions: NotFoundError, PermissionDenied, InvalidInputError, StorageError, OutcomeUnknownError.
- Data changes: modifies status and archived_at, deletes no records, and does not revoke existing cards or lesson packages.
- Transaction: locks the profile and re-verifies the current status.
- Archiving does not delete existing bookings; existing bookings can still be checked in by the member, the coach of that session, front desk or an administrator under their original permissions, and can be settled, marked as no-show or cancelled by a coach or administrator.
- When the member profile is already in the target status, setting it again returns the current view without a repeated write (consistent with the wording of 13.2.1 "repeated enabling or disabling to the same target status returns the current View"); an invalid status value is input-validation per 12.8.1 and raises `InvalidInputError`. The checks that refuse new sales, new bookings and card-source entry after archiving are implemented by the corresponding domains (12.8.2, 13.5.1, 15.2.5).

#### 12.3.2 GymCardProductService

```python
# src/services/gym_card_product_service.py
class GymCardProductService:
    def create_gym_card_product(
        self, session: Session, actor: Actor, terms: GymCardProductTerms
    ) -> GymCardProductView: ...

    def update_gym_card_product(
        self, session: Session,
        actor: Actor,
        product_id: int,
        terms: GymCardProductTerms,
    ) -> GymCardProductView: ...

    def get_gym_card_product(
        self, session: Session, actor: Actor, product_id: int
    ) -> GymCardProductView: ...

    def list_gym_card_products(
        self, session: Session, actor: Actor, query: NamedQuery
    ) -> Page[GymCardProductView]: ...

    def set_gym_card_product_sale_enabled(
        self, session: Session, actor: Actor, product_id: int, enabled: bool
    ) -> GymCardProductView: ...

    def set_gym_card_product_gift_enabled(
        self, session: Session, actor: Actor, product_id: int, enabled: bool
    ) -> GymCardProductView: ...
```

Rules:

- Creating, modifying, sale enabling/disabling and gift enabling/disabling are administrator only.
- Name 1 to 100 characters; price 0.01 to 99999999.99 with at most two decimal places; a duration card's `valid_days` is a positive integer and a visit card's `total_entries` is a positive integer.
- The list `keyword` after stripping leading and trailing whitespace is at most 100 characters; exceeding it raises `InvalidInputError`.
- `update` only affects subsequent sales and gifts; issued cards use the snapshot taken at issuance.
- Front desk can only view products with `is_sale_enabled=True`; administrators can query all products and both enabled states.
- `is_sale_enabled=False` only blocks direct sales. `is_gift_enabled` exists only on duration cards and controls gifts; visit cards cannot be gifts. Enabling or disabling does not void issued cards.
- Before changing `is_gift_enabled` to `False`, the service locks and checks the enabled gift rules that reference the product; if any exist it raises `InvalidState` and does not modify the product.
- Exceptions: PermissionDenied, InvalidInputError, NotFoundError, InvalidState, ConflictError.

All six methods above verify identity first. Create and update return the written fixed `GymCardProductView`; a missing detail raises `NotFoundError`; lists return `Page[GymCardProductView]` ordered by `name ASC, id ASC`; an invalid boolean parameter or product terms raise `InvalidInputError`. Create, update and sale enabling/disabling each use one transaction and lock the target product. Gift disabling first resolves the referencing rules and their trigger package products with an ordinary query, then locks and re-verifies in the write transaction in the order `lesson_package_product -> gift_rule -> gym_card_product`, to avoid acquiring locks out of order. Queries do not modify data.

The list reads the two child tables for all products on the current page and validates them row by row; a missing matching child table or two kinds of terms existing at once raises `StorageError` as on the detail path (12.5.4); the root record and terms returned by update, sale enabling/disabling and gift enabling/disabling come from locking reads, where the gift enabling/disabling root record is the return value of the product's locked row and the terms come from the post-write locked re-read, without falling back to the ordinary read before locking. `set_gym_card_product_gift_enabled(False)` first determines via an ordinary query the trigger package products to lock, and whether to refuse is decided by the locked re-verification before the write: when `lock_active_for_reward` finds a still-enabled reference, it raises `InvalidState` and does not modify the product; when there are no references it likewise first re-verifies with a `lock_active_for_reward` locking read, then disables along the single-table path; if references have disappeared during the locked re-verification it continues to disable; a repeated disable returns idempotently with the current View. Enabling gift eligibility (`True`) performs no reference check. The refusal message is the same for a non-empty locked re-verification as for the path with references; a locking read on an empty result blocks concurrent transactions enabling referencing rules until this transaction commits, which presents a deadlock surface with transactions holding the root table lock first, and deadlocks are not retried per the global decision and become `StorageError`; after a rollback a concurrent enable may already have committed, and retrying directly would yield `InvalidState`, so the administrator should look at the product's rules again before deciding whether to retry, and if the reference is still enabled, first disable the rule and then disable gift eligibility. The product use-case entries are in the product use-case layer (`ProductLogic`): after the write transaction of create, update, sale enabling/disabling and gift enabling/disabling commits successfully, an operation log is recorded per 11.1 (`product.create`, `product.update`, `product.sale_activate`, `product.sale_deactivate`, `product.gift_activate`, `product.gift_deactivate`), while details and lists are not logged; when the commit outcome is unknown, carry the product ID per 6.2, update and enabling/disabling pass the ID to the transaction, and a newly created product fills in the ID returned by the service. Product list, detail, create, update and enabling/disabling are reachable from the command line and the Web API (`/api/gym-card-products`).

#### 12.3.3 LessonPackageProductService and Gift Rules

```python
# src/services/lesson_package_product_service.py
class LessonPackageProductService:
    def create_lesson_package_product(
        self, session: Session, actor: Actor, terms: LessonPackageProductTerms
    ) -> LessonPackageProductView: ...

    def update_lesson_package_product(
        self, session: Session,
        actor: Actor,
        product_id: int,
        terms: LessonPackageProductTerms,
    ) -> LessonPackageProductView: ...

    def get_lesson_package_product(
        self, session: Session, actor: Actor, product_id: int
    ) -> LessonPackageProductView: ...

    def list_lesson_package_products(
        self, session: Session, actor: Actor, query: NamedQuery
    ) -> Page[LessonPackageProductView]: ...

    def set_lesson_package_product_sale_enabled(
        self, session: Session, actor: Actor, product_id: int, enabled: bool
    ) -> LessonPackageProductView: ...

    def get_gift_rule(
        self, session: Session, actor: Actor, rule_id: int
    ) -> LessonPackageGiftRuleView: ...

    def list_gift_rules(
        self, session: Session, actor: Actor, query: LessonPackageGiftRuleQuery
    ) -> Page[LessonPackageGiftRuleView]: ...

    def create_gift_rule(
        self, session: Session, actor: Actor, data: LessonPackageGiftRuleInput
    ) -> LessonPackageGiftRuleView: ...

    def replace_gift_rule(
        self, session: Session,
        actor: Actor,
        rule_id: int,
        data: GiftRuleRevisionInput,
    ) -> LessonPackageGiftRuleView: ...

    def set_gift_rule_active(
        self, session: Session, actor: Actor, rule_id: int, active: bool
    ) -> LessonPackageGiftRuleView: ...
```

Rules:

- Product and gift rule management are administrator only.
- lesson_credits is a positive integer; valid_days is None or a positive integer.
- The list `keyword` after stripping leading and trailing whitespace is at most 100 characters; exceeding it raises `InvalidInputError`.
- A package product's `is_sale_enabled` only controls subsequent sales and does not change sold packages.
- Both products referenced by a gift rule must exist; when enabling a rule, the package product must be sellable and the reward product must be a duration card product that allows gifting. Replacing an enabled version likewise requires the package product to be sellable, otherwise it raises `InvalidState`; replacing when the original version is disabled is not subject to this limit.
- `create_gift_rule` creates version 1 for the input trigger product. The input of `replace_gift_rule` does not include the trigger product; it always follows the original rule's `trigger_product_id` to create `version=<original version>+1` and disables the original version; historical versions cannot be modified in place.
- The same `trigger_product_id` has at most one enabled version at a time. `set_gift_rule_active(True)` locks all rules of that trigger product and refuses coexistence with another enabled version.
- `activation_policy="immediate"` requires `reward_quantity=1`; `append` requires `reward_quantity` to be an integer from 1 to 100 (the business upper bound `MAX_GIFT_REWARD_QUANTITY`), continuing in `sequence=1..reward_quantity` order within one sale. When selling, this upper bound is re-verified on the locked rule; if a rule saved before the limit took effect exceeds the limit it raises `InvalidState` without writing any data.
- Discontinuing sale of a product does not change sold lesson packages, issued cards or historical GiftGrants.
- When selling, only enabled gift rules are read; if a rule is modified concurrently with the sale, the rule seen under the sales transaction's lock prevails.
- `get` returns a fixed View and `list` returns `Page[LessonPackageGiftRuleView]`; non-existence or unauthorised access raises a project exception rather than returning `None`.

The create, update, detail, list and sale enabling/disabling of package products keep the same return types, pagination and exception contracts as gym card products. Rule detail takes a positive-integer ID; the rule list is paginated stably by `trigger_product_id ASC, version DESC, id DESC`. `replace_gift_rule` returns the new version View, and `set_gift_rule_active` returns the latest View of the target version. Rule write operations lock in the order `lesson_package_product -> gift_rule -> gym_card_product` within one transaction, and creating the new version and disabling the old version are committed together; any validation failure leaves no data change. The operation log is written per 11.1 after the write transaction commits successfully, not in the same transaction as the rule change: if the process exits between the two steps, the rule change has committed and the corresponding success log may be missing.

After the write transaction of a product commits successfully, the product use-case layer (`ProductLogic`) records an operation log per 11.1 with the same operation names as 12.3.2, and when the commit outcome is unknown it likewise carries the product ID. Among the five gift methods (`get_gift_rule`, `list_gift_rules`, `create_gift_rule`, `replace_gift_rule`, `set_gift_rule_active`), the query methods are administrator only; the write methods are called by the same-named `ProductLogic` entries within one transaction, the unique-key conflict (1062) of an `IntegrityError` maps to `ConflictError` and other database exceptions map to `StorageError`, and the reward quantity is validated against the business upper bound when creating and replacing rules. The new version of `replace_gift_rule` inherits the original version's enabled state, the enabled state and version number compare take the target rule row from the locking current read set and require the original rule to be the latest version (otherwise `ConflictError` is raised), and when the original version is enabled but the trigger package has been discontinued it raises `InvalidState` (a replacement of an enabled version is treated as an enabled rule); the idempotency check, returned view and reward product ID used for the enable check of `set_gift_rule_active` all take the target rule row from the locking current read set, and repeated disabling and repeated enabling both return the current View idempotently. Gift rules and lesson package products are reachable from the command line and the Web API (`/api/gift-rules`, `/api/lesson-package-products`).

#### 12.3.4 EntitlementQueryService

```python
# src/services/entitlement_query_service.py
class EntitlementQueryService:
    def get_gym_card(
        self, session: Session, actor: Actor, gym_card_id: int
    ) -> GymCardView: ...

    def list_gym_cards(
        self, session: Session, actor: Actor, query: GymCardQuery
    ) -> Page[GymCardView]: ...

    def get_lesson_package(
        self, session: Session, actor: Actor, lesson_package_id: int
    ) -> LessonPackageView: ...

    def list_lesson_packages(
        self, session: Session, actor: Actor, query: LessonPackageQuery
    ) -> Page[LessonPackageView]: ...

    def get_gym_membership(
        self, session: Session,
        actor: Actor,
        member_id: int,
        business_date: date | None = None,
    ) -> GymMembershipView: ...

    def void_gym_card(
        self, session: Session, actor: Actor, gym_card_id: int
    ) -> GymCardView: ...

    def void_lesson_package(
        self, session: Session, actor: Actor, lesson_package_id: int
    ) -> LessonPackageView: ...
```

Permissions:

- A member can only query their own entitlements.
- Front desk and administrators can query all.
- Coaches do not view members' purchases and payment information in bulk through these interfaces; a coach only obtains the data needed to deliver a session through the booking authorisation.
- When business_date=None, the service uses the store date converted from the current UTC instant, without accepting a date computed by the interface itself.

Queries do not modify data. A member's unauthorised access and a missing record uniformly raise NotFoundError.

The date filter conventions for lists: `valid_on=d` means valid on date d, where duration cards are matched with the half-open interval `valid_from <= d AND d < valid_until`, and visit cards and packages without an expiry date have no expiry limit and are matched as usual; `expires_before=d` means expiring before date d, matched by `valid_until < d`, and visit cards and packages without an expiry date are not matched.

Only administrators can call the void interfaces, which return the fixed View after voiding. Voiding is irreversible; when already voided it returns the current View. `void_gym_card` locks the card and sets `status="void"`, keeping historical orders, payments and entries. `void_lesson_package` locks in the order member, package, booking, and requires `reserved_lessons=0` and no `reserved/checked_in` bookings, otherwise it raises `InvalidState`; on success it sets `status="void"`, keeping historical orders, payments and session consumptions. Both interfaces record a structured audit log; non-existence raises `NotFoundError`, unauthorised access raises `PermissionDenied`, and a storage failure raises a project storage exception.

The seven methods are provided by `src/services/entitlement_query_service.py`, and the same-named `EntitlementLogic` entries manage the session and transactions (`src/logic/entitlement_logic.py`); after the void write transaction commits successfully, an operation log is recorded per 11.1 (`gym_card.void`, `lesson_package.void`), and when the commit outcome is unknown the record ID is carried per 6.2; query entries do not record a success log. The command-line entries "member card list", "member card detail", "lesson package list and balances", "lesson package detail", "membership eligibility query", "void member card" and "void lesson package" are in `src/ui/cli/handlers/product.py`, menu keys 10 to 16. The store's current day for `business_date=None` is converted using the time zone injected at construction (`src/app.py` assembles `timezone_name`). When a member calls a list without `member_id`, it queries for themselves; explicitly passing someone else's ID and a missing record uniformly raise `NotFoundError`, without silent rewriting; the membership eligibility query likewise raises `NotFoundError` ("member does not exist") for unauthorised access and a missing target profile. The open-booking check of `void_lesson_package` uses a locking current read (`BookingRepository.has_open_for_package`), not a consistent-read snapshot taken before waiting for the lock; repeated calls of the two void interfaces on an already voided record both return the current View idempotently. Unit cases are in `tests/unit/test_entitlement_query_service.py` and `tests/unit/test_entitlement_logic.py`, and MySQL integration cases are in `tests/integration/test_entitlements.py`.

#### 12.3.5 SalesService

```python
# src/services/sales_service.py
class SalesService:
    def get_sale_order(
        self, session: Session, actor: Actor, sale_order_id: int
    ) -> SaleOrderDetailView: ...

    def list_sale_orders(
        self, session: Session, actor: Actor, query: SaleOrderQuery
    ) -> Page[SaleOrderView]: ...

    def sell_gym_card(
        self, session: Session,
        actor: Actor,
        data: GymCardSaleInput,
        request_id: str,
    ) -> GymCardSaleResultView: ...

    def sell_lesson_package(
        self, session: Session,
        actor: Actor,
        data: LessonPackageSaleInput,
        request_id: str,
    ) -> LessonPackageSaleResultView: ...

    def get_gym_card_sale_by_request(
        self, session: Session, actor: Actor, request_id: str
    ) -> GymCardSaleResultView: ...

    def get_lesson_package_sale_by_request(
        self, session: Session, actor: Actor, request_id: str
    ) -> LessonPackageSaleResultView: ...
```

Front desk and administrators can query sale orders within their permission scope; a member can only query their own orders; coaches have no query permission. A detail returns the order, the single payment, the paid item and the resulting entitlements and gift records at once, with empty tuples for empty collections. Lists are paginated stably by `sold_at DESC, id DESC`. Non-existence or unauthorised access raises `NotFoundError`, and queries do not modify data.

#### sell_gym_card

Permissions: front desk, administrator.

Flow under lock:

1. Validate request_id and the input format, and re-verify the current account.
2. Check the role and access to the target member.
3. Query existing operation_records; on a hit, check actor, operation and payload_hash and return the original result.
4. Lock the member profile and re-verify the profile's operating status.
5. Lock the gym card product root record and its unique subtype, and re-verify `is_sale_enabled=True` and the price.
6. For a duration card with `start_policy="append"`, lock all non-voided duration cards of that member in ascending gym_card.id order and read the maximum `valid_until`; visit cards do not perform the date continuation query.
7. Re-verify operation_records under the lock; on a miss, generate a unique now_utc and the store business_date.
8. Duration cards compute `valid_from/valid_until`; visit cards take the product snapshot and set `remaining_entries=total_entries`.
9. Create the SaleOrder and the gym card SaleItem.
10. Create a purchased `DurationGymCard` or `VisitGymCard` according to the product discriminator type.
11. Create the Payment with an amount equal to the order total.
12. Create operation_records with result_id pointing to the SaleOrder, and commit within the same transaction.

Returns: GymCardSaleResultView.

Exceptions:

- InvalidInputError: the ID, request_id, amount or payment method format is invalid.
- PermissionDenied: the role has no sales permission.
- NotFoundError: the member or product does not exist.
- InvalidState: the profile cannot conduct new business or the product is disabled.
- ConflictError: request_id conflicts with other input.
- OutcomeUnknownError: the commit confirmation was lost, carrying request_id.
- StorageError: a storage failure whose result is confirmed not to have committed.

#### sell_lesson_package

Permissions: front desk, administrator.

Flow under lock:

1. Complete the identity, role, input and request_id re-verification.
2. Lock the member profile.
3. Lock the lesson package product.
4. Lock the currently enabled gift rules of that product in ascending gift_rule.id order; each trigger product matches at most one version.
5. Lock the duration card product root record and duration child table referenced by the rule, re-verify `is_gift_enabled=True`, and re-verify that the rule's reward quantity does not exceed the upper bound.
6. When the rule uses `append`, lock the member's related gym cards in ascending gym_card.id order and read the latest maximum valid_until.
7. After all locks are acquired, generate a unique now_utc and the store business_date.
8. Create the SaleOrder, the personal training session SaleItem and the LessonPackage.
9. Create the Payment.
10. Save the rule version, activation policy and duration card product snapshot; create the GiftGrants in sequence order, then create the corresponding `DurationGymCard`s.
11. Append gift cards continue one after another; each starts from the previous one's valid_until, avoiding overlap within the same order.
12. Create operation_records with result_id pointing to the SaleOrder.
13. Commit within the same transaction.

Returns: LessonPackageSaleResultView. The gift collections are stably ordered by gift_rule.id and sequence.

Besides the exception types listed for sell_gym_card, there are also:

- InvalidState: the package product is not sellable, or an enabled gift rule references a gym card product that does not allow gifting, or the reward quantity of an enabled gift rule exceeds the upper bound.
- ConflictError: the gift rule is duplicated or request_id conflicts.

#### Verifying the Result by Request

- Only the result of a request created by the current operator may be queried.
- A mismatched operation type raises ConflictError.
- Non-existence or invisibility raises NotFoundError; not finding it does not prove that the original submission necessarily failed.
- Queries do not write data and do not collect payment, issue cards or issue packages again.

The six `SalesService` methods and the same-named `SalesLogic` entries are in `src/services/sales_service.py` and `src/logic/sales_logic.py`; the command-line entries are "sell product", "verify sale by request ID", "order detail" and "order list". Selling a card and selling a package write the order, paid item, card or package, payment and operation record in the same transaction; a continuation sale first locks the duration cards that affect continuation and then reads the maximum expiry date, and after all business locks are acquired the current instant is generated only once; idempotency uses a pre-check plus locked re-verification replay, and a unique-constraint conflict retries once in a new transaction; when the locked re-verification misses, a gap lock is left on `operation_records`, so concurrent sales with different IDs on an empty table or a shared gap may wait on each other in a cycle and have one rolled back by MySQL with 1213, and both write entries retry 1213 once in a new transaction with the same ID (the same as fault reporting and review creation), with 1213 wrapped as `StorageError` by the repository layer likewise identified along the exception cause chain and retried; the unknown-commit-outcome error carries the request ID and the order ID; when the product's valid days push the expiry date beyond the representable date range it raises `StorageError` and is handled as a storage failure (transaction rollback); gift cards do not produce a second payment, and the locked re-verification of the reward product only requires gifting to be allowed, not sellability. Query entries do not record a success log. The Web API sales and verification by request ID are at `/api/sales`, and order details and lists are at `/api/sale-orders`. MySQL integration cases are in `tests/integration/test_sales.py`.

#### 12.3.6 BookingService and AttendanceService Integration

All read and write methods of the booking and attendance domains receive the `Session` held by Logic. Booking, cancellation, waitlists and related queries are handled by `ReservationLogic`; check-in, session consumption and no-show are handled by `AttendanceLogic`. The full entry mapping is in Section 4.5.

```python
# src/services/booking_service.py
class BookingService:
    def book(
        self, session: Session, actor: Actor, data: BookingInput, request_id: str
    ) -> BookingView: ...

    def cancel(
        self, session: Session, actor: Actor,
        booking_id: int, request_id: str,
    ) -> BookingView: ...

    def get_booking(
        self, session: Session, actor: Actor, booking_id: int
    ) -> BookingView: ...

    def get_booking_by_request(
        self, session: Session, actor: Actor, request_id: str
    ) -> BookingView: ...

    def list_bookings(
        self, session: Session, actor: Actor, query: BookingQuery
    ) -> Page[BookingView]: ...

    def reserve_for_waitlist(
        self, session: Session, data: BookingInput, booked_at: datetime,
    ) -> BookingView: ...

    def cancel_for_session(
        self, session: Session, booking_id: int, closed_at: datetime,
    ) -> BookingView: ...


# src/services/attendance_service.py
class AttendanceService:
    def check_in(
        self, session: Session, actor: Actor, booking_id: int
    ) -> BookingView: ...

    def correct_attendance(
        self, session: Session, actor: Actor, booking_id: int, present: bool
    ) -> BookingView: ...

    def complete(
        self, session: Session, actor: Actor, booking_id: int
    ) -> ConsumptionView: ...

    def mark_no_show(
        self, session: Session, actor: Actor, booking_id: int
    ) -> BookingView: ...
```

BookingService.book receives BookingInput.lesson_package_id and performs:

1. Lock the member, session, lesson package and booking candidate records.
2. Validate that the package belongs to the member and status="active".
3. Convert the session start instant to the store date and check the package date eligibility.
4. Check available_lessons > 0.
5. Create the booking and perform reserved_lessons += 1.
6. Commit the booking and the session credit occupation in the same transaction.

BookingService.cancel performs:

- A reserved booking can be cancelled within the allowed cancellation time;
- reserved_lessons -= 1;
- Check whether a `gym_entries.booking_id` already points to the booking;
- It cannot be cancelled after an entry has been made using the booking, which raises `InvalidState`;
- Commit the booking status, the occupation release and the duplicate-prevention record in the same transaction.

AttendanceService.complete performs:

- Lock the booking and its LessonPackage;
- remaining_lessons -= 1;
- reserved_lessons -= 1;
- Consumption.lesson_package_id records the source of the deduction;
- Commit the consumption record, the booking's completed status and the balance change in the same transaction.

AttendanceService.mark_no_show performs:

- reserved_lessons -= 1;
- remaining_lessons is unchanged;
- No consumption record is created.

Package date eligibility is judged by the session's occurrence date. When a valid booking is consumed afterwards, the original booking can be completed and its session deducted even if the package has expired by the settlement day.

In `BookingService.book/cancel/get_booking/get_booking_by_request/list_bookings` and `cancel_for_session`, reprocessing an already cancelled record re-reads with a locking current read and returns the current result; `book` follows the lock order `member -> course_session -> lesson_package` from this section, and the occupation is applied with a conditional update via `LessonPackageRepository.reserve_one` and the balance re-verified; `cancel` checks the entry fact with a locking current read via `lock_by_booking` and then releases the occupation via `release_one`. MySQL integration cases are in `tests/integration/test_bookings.py`.

#### 12.3.7 AccessService

```python
# src/services/access_service.py
class AccessService:
    def get_today_entry(
        self, session: Session, actor: Actor, member_id: int
    ) -> EntryView: ...

    def register_entry(
        self, session: Session,
        actor: Actor,
        data: EntryInput,
        request_id: str,
    ) -> EntryView: ...

    def get_entry_by_request(
        self, session: Session, actor: Actor, request_id: str
    ) -> EntryView: ...
```

Permissions: only front desk and administrators can register entries. A member can only query their own entries, and front desk and administrators can query all; coaches have no permission to register or query entry records.

General flow:

1. Re-verify the current account, role and ownership of the target member.
2. Perform an ordinary query of operation_records; on a hit, check the operation, operator and payload and return the original result, and on a miss, do not lock the operation record.
3. Lock the member profile, and by source type lock the duration card, the visit card, or the session and booking; re-verify the source's existence and membership.
4. Generate a unique `now_utc` and `business_date`, and lock the current `gym_entries` record or unique-key range for `(member_id, business_date)` that day; at this point only the source's existence and ownership are re-verified, without first deciding failure on a balance that may already have been changed by a concurrent winner.
5. After all business locks are acquired, finally re-verify operation_records with a locking current read; on a hit, rebuild the original result directly and end the transaction.
6. When there is already an entry that day, create an operation record for this new `request_id` pointing to the original `gym_entries.id` and return the original `EntryView`, without changing the first source or deducting the visit card again. If the original record and this one are both the same visit card, the original record is used directly even if the balance has already been deducted to 0 by the first entry; other sources return the original record after completing the status and eligibility checks under the lock.
7. When there is no record that day, complete the source status and date eligibility checks under the lock; for visit cards, additionally perform the conditional `remaining_entries -= 1`. Then create the `GymEntry`, writing `source_kind` and exactly one of `duration_gym_card_id`, `visit_gym_card_id` or `booking_id` in the same row.
8. Create operation_records and commit together; if any step fails, the deduction and the entry record roll back together.

Duration card source checks:

- The member profile must be `active`; lock the card root record and the duration child table;
- The card must belong to the target member, with `status="active"` and `valid_from <= business_date < valid_until`;
- Save the source in `gym_entries.duration_gym_card_id`.

Visit card source checks:

- The member profile must be `active`; lock the card root record and the visit card child table;
- The card must belong to the target member, with `status="active"` and `remaining_entries > 0`;
- When there is no entry that day yet, deduct once atomically and save the source in `gym_entries.visit_gym_card_id`; a repeated registration on the same day reuses the first record without deducting again.

Booking source checks:

- After reading the booking's session_id, lock the session and the booking in a fixed order;
- The booking must belong to the target member; when the member is `archived`, the booking must have existed before archiving and its current status must be `reserved/checked_in`;
- The session's store date must equal business_date;
- The booking status must belong to the set that allows entry;
- The current store business date must equal the store business date of the session's `starts_at`; registration is possible all day on that business date, with no hour-level window;
- An active member's booking status must belong to `reserved/checked_in/completed`; an archived member only allows `reserved/checked_in`. The session status must belong to `scheduled/completed`;
- Re-check the status within the booking lock, to prevent cancellation and entry from passing each other concurrently;
- Save the source in `gym_entries.booking_id`, without deducting session credits.

Concurrent cancellation handling:

- register_entry and cancel_booking both lock in the same order of member, session and booking.
- After `register_entry` first acquires the booking lock and commits, the cancellation sees the existing `gym_entries.booking_id` and refuses the cancellation.
- After cancel_booking commits first, register_entry re-reads the cancelled status and refuses authorisation.

When the same day has both card and booking eligibility, the caller explicitly provides the source. The first successful source is written into the EntryView, and later entries on the same day reuse it without changing the source.

Exceptions:

- GymCardNotEligible: the status or date of the gym card whose ownership has been confirmed does not satisfy entry.
- BookingEntryNotEligible: the status, business date or window of the booking whose ownership has been confirmed does not satisfy entry.
- When the member, gym card or booking does not exist or does not belong to the member, raises `NotFoundError` (as in 13.5.1, without revealing the existence of others' records); there are also `PermissionDenied`, `InvalidState` and `ConflictError`.
- OutcomeUnknownError carries request_id.

A gym card eligibility failure uses `GymCardNotEligible`, and a booking entry eligibility failure uses `BookingEntryNotEligible`. When the package is not applicable to the booking, `LessonPackageNotEligible` is used, and when there are insufficient session credits, `InsufficientLessonCredits` is used.

The three `AccessService` methods and the same-named `AccessLogic` entries are in `src/services/access_service.py` and `src/logic/access_logic.py`; the command-line entries are "today's entry query", "register entry" and "verify entry record by request ID" (menu keys 21 to 23). The store business date and the current instant are converted using the time zone injected at construction (`src/app.py` assembles `timezone_name`), and after all business locks are acquired the current instant is generated only once; idempotency uses a pre-check plus locked re-verification replay, both hits first check the operation type, operator and payload digest and only read the entry row after the check passes; the replay read after a locked re-verification hit and the returned view take the return value of the primary-key locking read `GymEntryRepository.lock` — the entry row pointed to by the winner may only commit while waiting on the lock and is not in the transaction's earlier consistent-read snapshot, so the pre-check replay before locking still uses an ordinary read; concurrent conflicts of the same-day unique key and the same-booking unique key arrive as 1062, and Logic rolls back and then verifies and replays by the original request ID in a new transaction; the locked re-verification and the same-day locking read leave gap locks on the unique index when the record does not exist, so concurrent registrations with different request IDs on an empty table or a shared gap may wait on each other in a cycle and have one rolled back by MySQL with 1213, and the registration entry retries 1213 once in a new transaction with the same request ID (the same as fault reporting and review creation); the unknown-commit-outcome error carries the request ID and the entry ID. Known limitation: when a repeated registration on the same day chooses a source different from the first entry, the remaining count of the visit card used for the first entry in the returned view is assembled from an ordinary read (no card lock can be taken after the entry row lock, see 12.4.2) and is only used for display, so it is a stale value when the transaction's read snapshot predates that deduction; a concurrent registration whose read snapshot predates that card's sale ends with a storage error because it cannot read the card and rolls back as a whole without writing any row, and registering again after verifying by request ID is enough. Query entries do not record a success log. Unit cases are in `tests/unit/test_access_service.py`, `tests/unit/test_access_logic.py` and `tests/unit/test_product_cli.py`, and MySQL integration cases are in `tests/integration/test_gym_entries.py`.

### 12.4 Transactions, Concurrency and Lock Order

#### 12.4.1 Transaction Boundaries

The following operations each have the corresponding Logic open one database transaction, and the services complete domain validation and data changes within that transaction:

- Creating, updating or archiving a member profile;
- Creating, updating or enabling/disabling products and gift rules;
- Purchasing a gym card;
- Purchasing a lesson package and executing the gift;
- Booking and occupying session credits;
- Cancelling a booking and releasing the occupation;
- Consuming a session and deducting session credits;
- Entry authorisation and entry records;
- Creating idempotent operation records.

Transactions are committed or rolled back by Logic, and Service and Repository reuse the passed Session. Read-only lists, details and result verification first acquire the identity lock and complete verification in a short session, and business rows use ordinary consistent reads; the count, the current page and result assembly are completed within the same snapshot, and the identity lock and session are released immediately after reading.

#### 12.4.2 Global Lock Order

The `accounts`, `member_account_links`, `coach_account_links` and coach profile locks required for identity verification are a fixed prefix of every write transaction. After entering the business lock stage, all services use the following global order; multiple rows in the same table are in ascending primary key order:

1. members;
2. course_sessions;
3. lesson_package_products;
4. lesson_package_gift_rules;
5. gym_card_products root table and its duration/visit child tables;
6. lesson_packages;
7. gym_cards root table and its duration/visit child tables;
8. bookings;
9. waitlist_entries;
10. gym_entries;
11. operation_records;
12. notifications.

`courses`, `coaches` and `rooms` are used only in scheduling transactions, as a fixed resource group after the identity prefix and before `course_sessions`, with the same group in ascending table name and primary key order. `sale_orders`, `sale_items`, `payments` and `gift_grants` are all new rows created after the required business locks are acquired, and are not prerequisite resources for other transactions to acquire additional locks.

Notes:

- Sales do not need to lock sessions and bookings.
- Bookings lock in the order member, session, package, booking.
- Joining, leaving and promotion of the waitlist lock in the order member, session, package, booking, waitlist record; the waitlist record comes after the booking.
- Session consumption locks in the order member, session, package, booking.
- Booking entry locks in the order member, session, booking, entry record.
- Purchasing a package with a gift locks in the order member, package product, gift rule, gym card product, existing gym cards.
- The first read of operation_records can only be an ordinary query; on a miss, except for member profile creation, acquire all business row locks needed for this operation first, then re-verify operation_records with a locking current read. Member profile creation uses a unique constraint to handle concurrency: the conflicting transaction rolls back the member row, and Logic checks and replays the committed result in a new transaction. No path may first lock operation_records and then continue to acquire business locks; after a locked re-verification hit it only replays the result, without status checks or writes, and ends the transaction. The replay must read the result row committed by the winner while waiting on the lock, and must not reuse the snapshot from before waiting for the lock; reading the result row with a locking current read or an ordinary read are both acceptable. When using a locking current read, execute per 12.4.4: this lock comes after the business locks already acquired by this operation and operation_records, locks a row in the table that the operation's normal path writes, and fault reporting does exactly this for the replay read of the maintenance record after a locked re-verification hit. When using an ordinary read, every ordinary read by this transaction before reading the result row must occur after the corresponding business lock is acquired, so that the transaction's snapshot is established after the winner commits. In the five entries with a pre-check — booking, cancelling a booking, scheduling, selling a gym card and selling a lesson package — the corresponding business lock is the account row lock of identity verification: the entry first locks the operator's account row during identity verification and holds it until the transaction ends, and only then reads the account associations and pre-checks operation records; the replay first checks the operator, operation name and payload digest, raising `ConflictError` without reading the result row if the three do not match, and when the three match the winner is the same operator doing the same kind of operation, whose lock on this account row is likewise held until commit. The corresponding business lock for cancelling a session is the session row lock: the write transaction has no pre-check, and the request record is pre-checked only in the short read-only transaction before it; the write transaction performs its first ordinary read (re-fetching the booking and waitlist sets) only after acquiring the session row lock, and only then does the locked re-verification; when the three match, the winner cancels the same session, whose lock on this session row is likewise held until commit, and the replay re-read uses an ordinary read.
- Notification reads and writes first complete the identity and member scope checks, then lock `notifications`; batch updates are in ascending notification primary key order. When a write transaction inserts notifications it likewise comes after business writes such as waitlists, bookings and operation records.
- Course tag maintenance first locks the course template, then writes `course_tags`; building the recommendation snapshot only reads business data and holds no row locks.

#### 12.4.3 Concurrency Scenarios

#### Two Front Desk Staff Buy Continuable Gym Cards for the Same Member at the Same Time

The two transactions first compete for the same members row. The transaction that acquires the member lock later re-reads the latest duration card `valid_until` under the lock, so the new duration card continues from the already committed duration card.

#### Two Lesson Package Sales Trigger a Gift at the Same Time

The member lock serialises the gift start and end date calculation for the same member. Rules and products are re-verified under the lock; each package sale produces an independent `GiftGrant` according to the enabled rule that is hit.

#### Concurrent Bookings for the Last Session

The two transactions compete for the same LessonPackage. The transaction that commits first increases reserved_lessons; the transaction that acquires the lock later reads the latest available_lessons and raises InsufficientLessonCredits.

#### Concurrent Booking Entry and Booking Cancellation

Both use the same lock order of member, session, booking. Under the lock they re-check the booking status and whether the authorisation exists, ensuring that only one result takes effect.

#### Concurrent Session Cancellation and Booking Entry

Both likewise use the lock order of member, session, booking, and the result is determined by the commit order. When the entry commits first, the session cancellation proceeds as usual: that booking is cancelled with the session and the package occupation is released, while the entry record is kept (13.2.5). The entry record does not block an originally valid cancellation; only unfinished bookings are cancelled with the session, releasing their package occupation; the session cancellation itself is still subject to the session start time, and at the start time it raises `InvalidState` as usual regardless of whether there is an entry record. When the session cancellation commits first, the booking has already been cancelled with the session, and an entry that acquires the row lock afterwards raises `BookingEntryNotEligible` at the booking source check, with no entry record.

#### Concurrent Gym Card Entry and Same-Day Booking Entry

The `UNIQUE(member_id, business_date)` of `gym_entries` is the final line of defence. After one transaction succeeds, the other Logic call rolls back this insertion and reads the winner's result in a new transaction; the single-table discriminator structure does not leave orphaned source rows.

#### 12.4.4 REPEATABLE READ Requirements

Queries that need to make a decision after waiting for a business lock must use SELECT ... FOR UPDATE or an equivalent locking current read, and must not reuse the consistent-read snapshot established before waiting. This includes:

- The member profile status;
- The enabled state of products and gift rules;
- The maximum duration card `valid_until`;
- The LessonPackage balance and occupation;
- The Booking status;
- The GymEntry of the current day;
- The concurrent hit result of operation_records.

### 12.5 Repository Responsibilities

All Repositories receive the current Session and are only responsible for parameter binding, query construction, row locks and persistence, without permission checks, business notices, transaction commits or store time zone conversion.

The following storage input types express the validated values needed for one persistence. Service is responsible for permissions, status, amounts, balances, dates and gift rule version decisions; Logic is responsible for the Session and transaction boundaries.

```python
@dataclass(frozen=True, kw_only=True)
class PurchasedDurationGymCardCreate:
    member_id: int
    product_id: int
    purchase_sale_item_id: int
    name: str
    valid_days: int
    start_policy: GymCardStartPolicy
    valid_from: date
    valid_until: date
    status: GymCardStatus


@dataclass(frozen=True, kw_only=True)
class PurchasedVisitGymCardCreate:
    member_id: int
    product_id: int
    purchase_sale_item_id: int
    name: str
    total_entries: int
    remaining_entries: int
    status: GymCardStatus


@dataclass(frozen=True, kw_only=True)
class GiftedDurationGymCardCreate:
    member_id: int
    product_id: int
    gift_grant_id: int
    name: str
    valid_days: int
    start_policy: GymCardStartPolicy
    valid_from: date
    valid_until: date
    status: GymCardStatus


@dataclass(frozen=True, kw_only=True)
class LessonPackageCreate:
    member_id: int
    product_id: int
    purchase_sale_item_id: int
    name: str
    total_lessons: int
    remaining_lessons: int
    reserved_lessons: int
    valid_from: date
    valid_until: date | None
    status: LessonPackageStatus


@dataclass(frozen=True, kw_only=True)
class GymCardSaleItemProductSnapshot:
    product_name: str


@dataclass(frozen=True, kw_only=True)
class LessonPackageSaleItemProductSnapshot:
    product_name: str


@dataclass(frozen=True, kw_only=True)
class GiftRuleSnapshot:
    gift_rule_id: int
    reward_gym_card_product_id: int
    version: int
    activation_policy: GiftActivationPolicy


@dataclass(frozen=True, kw_only=True)
class RewardGymCardProductSnapshot:
    product_name: str
    valid_days: int
```

#### 12.5.1 MemberRepository

```python
class MemberRepository(Protocol):
    def __init__(self, session: Session) -> None: ...

    def create(self, data: MemberInput) -> Member: ...

    def get(self, member_id: int) -> Member | None: ...

    def lock(self, member_id: int) -> Member | None: ...

    def list(self, query: MemberQuery) -> tuple[list[Member], int]: ...

    def update_profile(
        self,
        member_id: int,
        name: str,
        phone: str | None,
    ) -> Member: ...

    def set_status(
        self,
        member_id: int,
        status: MemberStatus,
        archived_at: datetime | None,
    ) -> Member: ...
```

#### 12.5.2 MemberAccountLinkRepository

```python
class MemberAccountLinkRepository(Protocol):
    def __init__(self, session: Session) -> None: ...

    def get_by_account(
        self, account_id: int
    ) -> MemberAccountLink | None: ...

    def get_by_member(
        self, member_id: int
    ) -> MemberAccountLink | None: ...

    def lock_by_account(
        self, account_id: int
    ) -> MemberAccountLink | None: ...

    def create(
        self,
        account_id: int,
        member_id: int,
        linked_by: int,
        linked_at: datetime,
    ) -> MemberAccountLink: ...

    def delete(self, account_id: int) -> None: ...
```

Deleting an association does not delete the account or profile. The service layer validates that the account has `role="member"` and that neither the account nor the profile has another association.

#### 12.5.3 AccountRepository

`AccountRepository` is used directly by `AuthService` (not through a `Protocol`) and is responsible for reading and writing the account table and the two kinds of association tables. Methods with the `lock` prefix append `FOR UPDATE` as a locking current read on MySQL and do not add it in SQLite unit tests; none of them commit, and the locks are held until the Logic transaction ends.

```python
class AccountRepository:
    def __init__(self, session: Session) -> None: ...

    def get(self, account_id: int) -> Account | None: ...
    def get_view(self, account_id: int) -> AccountView | None: ...
    def get_actor(self, account_id: int) -> Actor | None: ...
    def find_by_username(self, username: str) -> Account | None: ...

    def lock(self, account_id: int) -> Account | None: ...
    def lock_many(self, account_ids: tuple[int, ...]) -> tuple[Account, ...]: ...
    def lock_active_admins(
        self, account_ids: tuple[int, ...]
    ) -> tuple[Account, ...]: ...

    def lock_profile_links(
        self, account_id: int, *, recheck: bool = False
    ) -> tuple[Member | None, Coach | None]: ...
    def lock_member(self, member_id: int) -> Member | None: ...
    def lock_coach(self, coach_id: int) -> Coach | None: ...
    def lock_members(self, member_ids: tuple[int, ...]) -> tuple[Member, ...]: ...
    def lock_coaches(self, coach_ids: tuple[int, ...]) -> tuple[Coach, ...]: ...

    def get_member_account_id(self, account_id: int) -> int | None: ...
    def get_coach_account_id(self, account_id: int) -> int | None: ...
    def get_member_link_owner(self, member_id: int) -> int | None: ...
    def get_coach_link_owner(self, coach_id: int) -> int | None: ...

    def create(
        self,
        *,
        username: str,
        password_hash: str,
        role: Role,
    ) -> Account: ...
    def list(self, query: NamedQuery) -> Page[AccountView]: ...
    def set_active(self, account_id: int, active: bool) -> AccountView: ...

    def create_member_link(
        self,
        *,
        account_id: int,
        member_id: int,
        linked_by: int,
        linked_at: datetime,
    ) -> None: ...
    def delete_member_link(self, account_id: int) -> bool: ...
    def create_coach_link(
        self,
        *,
        account_id: int,
        coach_id: int,
        linked_by: int,
        linked_at: datetime,
    ) -> None: ...
    def delete_coach_link(self, account_id: int) -> bool: ...
```

- `lock_many` deduplicates and then orders by ascending account ID, acquiring all rows with one locked read ordered by `ORDER BY id`; `lock_active_admins` uses one locked read to acquire the union of the specified accounts (regardless of role) and all enabled administrators (`is_active = 1 AND role = 'admin'`), for disabling an account to lock the operator and the target account at the same time and re-verify the last administrator; unspecified member, coach or receptionist accounts are not in the returned result, but the locked read locks the rows scanned by the execution plan without guaranteeing that they are available during the transaction.
- `lock_profile_links` requires the account row to already be locked: it first performs an ordinary read of the two kinds of association IDs, then locks the existing profile rows in turn by primary key, without gap locks when there is no association; it returns `(member, coach)` with `None` for unassociated items. `recheck=True` is for login and performs one more locking read to re-verify an existing association row, returning the new profile when the association has been handed over.
- `get_member_link_owner` and `get_coach_link_owner` use an ordinary consistent read to query the account ID currently associated with the profile, without gap locks; duplicate prevention is handled by the bidirectional unique constraint in 12.6.3, and conflicts are converted by the service into `ConflictError`.
- `list` is paginated stably by ascending `a.id`, with the keyword matching literally using `LOCATE` (`instr` in SQLite), and the `is_active` filter and pagination take effect independently; the returned `AccountView` does not contain the password hash.
- Write methods do not commit: `create` stores the already hashed password and the role; unique constraint conflicts of `create_member_link` and `create_coach_link` are converted by the service; `delete_*_link` returns whether a row was actually deleted.

#### 12.5.4 GymCardProductRepository

```python
class GymCardProductRepository(Protocol):
    def __init__(self, session: Session) -> None: ...

    def create_duration(
        self, terms: DurationGymCardProductTerms
    ) -> DurationGymCardProduct: ...

    def create_visit(
        self, terms: VisitGymCardProductTerms
    ) -> VisitGymCardProduct: ...

    def get(self, product_id: int) -> GymCardProduct | None: ...

    def lock(self, product_id: int) -> GymCardProduct | None: ...

    def lock_duration(
        self, product_id: int
    ) -> DurationGymCardProduct | None: ...

    def lock_visit(
        self, product_id: int
    ) -> VisitGymCardProduct | None: ...

    def list(
        self, query: NamedQuery
    ) -> tuple[list[GymCardProduct], int]: ...

    def update_duration_terms(
        self,
        product_id: int,
        terms: DurationGymCardProductTerms,
    ) -> DurationGymCardProduct: ...

    def update_visit_terms(
        self,
        product_id: int,
        terms: VisitGymCardProductTerms,
    ) -> VisitGymCardProduct: ...

    def set_sale_enabled(
        self, product_id: int, enabled: bool
    ) -> GymCardProduct: ...

    def set_duration_gift_enabled(
        self, product_id: int, enabled: bool
    ) -> DurationGymCardProduct: ...

    def get_duration(
        self, product_id: int
    ) -> DurationGymCardProduct | None: ...

    def get_visit(
        self, product_id: int
    ) -> VisitGymCardProduct | None: ...

    def durations(
        self, product_ids: list[int]
    ) -> dict[int, DurationGymCardProduct]: ...

    def visits(
        self, product_ids: list[int]
    ) -> dict[int, VisitGymCardProduct]: ...
```

The Repository loads the root table and the child table matching `kind` in one call; a missing child table or both child tables existing at once is treated as a persistence integrity error. Modifying a product must not change its `kind`; to change the kind, create a new product and disable the old one.

The read-only paths of details and lists use the unlocked `get_duration` / `get_visit` and `durations` / `visits`: the former reads a single child table row by ID, and the latter reads the child tables of the products on the current page in bulk, avoiding row locks or per-row queries in read-only transactions. The list performs the same validation as the detail for each row on the current page: a missing child table matching `kind`, or the other child table also having rows, raises `StorageError`.

`lock` and the four write methods (`update_duration_terms`, `update_visit_terms`, `set_sale_enabled`, `set_duration_gift_enabled`) use a locking current read (`FOR UPDATE`) for the read-back after acquiring the lock or writing. Reason: the service transaction has already performed an ordinary read (identity verification) before acquiring the product lock, so under REPEATABLE READ the snapshot is fixed at that point; when the written value equals the current value in the database the row is not modified by this transaction, and an ordinary read returns to the old snapshot, reading back a stale switch or terms. `lock` likewise uses a current read to validate the matching child table; otherwise, when the snapshot predates the commit that created the product, a just-committed child table row would be judged missing.

After `get` reads the root record it validates the child table with ordinary reads per the contract: a missing matching child table raises `StorageError`, and rows in the other child table likewise raise `StorageError`. `lock` validates the matching child table with a locking current read and keeps an ordinary read for the reverse check on the other child table (it is only defensive; a locking read would add gap locks on the other child table's index range). The child table foreign key `(product_id, kind)` references the root table `(id, kind)`, so rows of a mismatched kind cannot be inserted on normal paths, and the reverse existence check is a persistence-integrity defence kept per the contract. The row-by-row validation of the list is done in the service layer using the bulk results of `durations` / `visits`, without increasing the number of queries.

#### 12.5.5 GymCardRepository

```python
class GymCardRepository(Protocol):
    def __init__(self, session: Session) -> None: ...

    def create_purchased_duration(
        self, data: PurchasedDurationGymCardCreate
    ) -> GymCardAggregate: ...

    def create_purchased_visit(
        self, data: PurchasedVisitGymCardCreate
    ) -> GymCardAggregate: ...

    def create_gifted_duration(
        self, data: GiftedDurationGymCardCreate
    ) -> GymCardAggregate: ...

    def get(self, gym_card_id: int) -> GymCardAggregate | None: ...

    def lock(self, gym_card_id: int) -> GymCard | None: ...

    def lock_duration(
        self, gym_card_id: int
    ) -> DurationGymCard | None: ...

    def lock_visit(
        self, gym_card_id: int
    ) -> VisitGymCard | None: ...

    def lock_member_duration_cards_affecting_start(
        self, member_id: int
    ) -> list[DurationGymCard]: ...

    def latest_term_end_locked(self, member_id: int) -> date | None: ...

    def decrement_visit_entry(
        self, gym_card_id: int
    ) -> VisitGymCard: ...

    def list(
        self, query: GymCardQuery
    ) -> tuple[list[GymCardAggregate], int]: ...

    def list_eligible_ids(
        self, member_id: int, business_date: date
    ) -> tuple[int, ...]: ...

    def set_status(
        self, gym_card_id: int, status: GymCardStatus
    ) -> GymCard: ...
```

Details and paginated lists return the complete `GymCardAggregate`, containing the card root record and the corresponding duration or visit card details; the service can use it to build the fixed `GymCardView`, and bulk queries avoid reading child tables card by card. `latest_term_end_locked` only counts non-voided duration cards, including duration cards not yet effective, and returns the maximum `valid_until` with a locking current read. `decrement_visit_entry` requires the visit card row lock to be held already, and atomically decrements by one under the condition `remaining_entries > 0`; a miss maps to `GymCardNotEligible`.

The three create methods write the root table and then the child table within the same transaction, writing the other column that is mutually exclusive with `kind` and the origin as literals in SQL (a purchased card has `gift_grant_id` as `NULL`, and a gifted card has `purchase_sale_item_id` as `NULL`), and read back along the detail assembly path after writing; `get` and `list` load `card`, `duration`, `visit` and `origin` at once with a fixed six-table `LEFT JOIN` (root table, the two type child tables, the purchase sale item, the gift grant and its trigger sale item), and a missing child table or origin column raises `StorageError`. Locking reads only exist in methods with a `lock` in the name and in `latest_term_end_locked`: `lock` locks the single root table row, `lock_duration` and `lock_visit` lock the child table row (the caller locks the root table first), `lock_member_duration_cards_affecting_start` locks all non-voided duration cards of the member in ascending card ID order, and `latest_term_end_locked` returns the row with the greatest expiry date with `ORDER BY valid_until DESC LIMIT 1 FOR UPDATE`; `LIMIT 1` only limits the number of returned rows, and the other duration card rows scanned are also locked for the duration of the statement; the caller holds the member row lock first, and concurrent continuation is serialised on the member row, without relying on only one row being locked here. `decrement_visit_entry` locks a read-back after a conditional update with `remaining_entries > 0`, and raises `GymCardNotEligible` on a miss. The list filters only reference persisted columns, with derived states computed by the service; the count and pagination use the same conditions and sort by `id ASC`. `list_eligible_ids` returns deduplicated card IDs in ascending order with two `UNION` segments, without deducting or paginating. `set_status` has no current-status condition, locks a read-back after updating, and raises `StorageError` when the row does not exist. Unit cases are in `tests/unit/db/test_gym_card_repo.py`, and MySQL cases are in `tests/integration/test_gym_card_repo.py`.

#### 12.5.6 LessonPackageProductRepository

```python
class LessonPackageProductRepository(Protocol):
    def __init__(self, session: Session) -> None: ...

    def create(
        self, terms: LessonPackageProductTerms
    ) -> LessonPackageProduct: ...

    def get(
        self, product_id: int
    ) -> LessonPackageProduct | None: ...

    def lock(
        self, product_id: int
    ) -> LessonPackageProduct | None: ...

    def list(
        self, query: NamedQuery
    ) -> tuple[list[LessonPackageProduct], int]: ...

    def update_terms(
        self,
        product_id: int,
        terms: LessonPackageProductTerms,
    ) -> LessonPackageProduct: ...

    def set_sale_enabled(
        self, product_id: int, enabled: bool
    ) -> LessonPackageProduct: ...
```

`update_terms` and `set_sale_enabled` use a locking current read (`FOR UPDATE`) for the read-back after writing: the service transaction of lesson package products also performs an ordinary read before acquiring the product lock, and when the written value equals the current value an ordinary read returns to the old snapshot (reason as in 12.5.4).

#### 12.5.7 LessonPackageGiftRuleRepository

```python
class LessonPackageGiftRuleRepository(Protocol):
    def __init__(self, session: Session) -> None: ...

    def get(
        self, rule_id: int
    ) -> LessonPackageGiftRule | None: ...

    def lock(
        self, rule_id: int
    ) -> LessonPackageGiftRule | None: ...

    def list(
        self, query: LessonPackageGiftRuleQuery
    ) -> tuple[list[LessonPackageGiftRule], int]: ...

    def lock_versions_for_trigger(
        self, trigger_product_id: int
    ) -> list[LessonPackageGiftRule]: ...

    def lock_active_for_trigger(
        self, trigger_product_id: int
    ) -> LessonPackageGiftRule | None: ...

    def lock_active_for_reward(
        self, reward_gym_card_product_id: int
    ) -> list[LessonPackageGiftRule]: ...

    def create_version(
        self,
        data: LessonPackageGiftRuleInput,
        version: int,
        is_active: bool,
    ) -> LessonPackageGiftRule: ...

    def set_active(
        self, rule_id: int, active: bool
    ) -> LessonPackageGiftRule: ...
```

The rule lock results are returned in ascending `id` order. The service layer first locks the trigger package product, then the rules, and finally the root record and child table of the reward duration card product; replacing a rule is done by adding a new version and disabling the old version.

The repository is `src/db/lesson_package_gift_rule_repo.py`, with nine methods in total. All SQL is parameter-bound, the time column and the generated column `active_trigger_product_id` are maintained by the database; boolean columns are normalised to `bool` in the repository layer. MySQL integration cases are in `tests/integration/test_gift_rules.py`.

#### 12.5.8 LessonPackageRepository

```python
class LessonPackageRepository(Protocol):
    def __init__(self, session: Session) -> None: ...

    def create(self, data: LessonPackageCreate) -> LessonPackage: ...

    def get(
        self, lesson_package_id: int
    ) -> LessonPackage | None: ...

    def lock(
        self, lesson_package_id: int
    ) -> LessonPackage | None: ...

    def list(
        self, query: LessonPackageQuery
    ) -> tuple[list[LessonPackage], int]: ...

    def reserve_one(self, lesson_package_id: int) -> LessonPackage: ...

    def release_one(self, lesson_package_id: int) -> LessonPackage: ...

    def consume_reserved_one(
        self, lesson_package_id: int
    ) -> LessonPackage: ...

    def set_status(
        self,
        lesson_package_id: int,
        status: LessonPackageStatus,
    ) -> LessonPackage: ...
```

The balance methods only issue conditional updates or updates on an already locked row, and do not commit. The service layer is responsible for first checking the status, ownership and date and for mapping exceptions.

`lock`, `release_one` and `consume_reserved_one` are used by the session consumption and no-show handling in 13.4.4 and 13.4.5: `lock` reads the whole row with `FOR UPDATE`; the two balance methods do not change any row when the condition is not met and return the current record, which `AttendanceService` maps to `InvalidState` against the balance seen when locking. `create` only writes the 10 business columns (the `available_lessons` generated column and the two time columns are not written) and locks a read-back; `get` is an ordinary read that returns the generated column value directly; the count and pagination of `list` use the same conditions and sort by `id ASC`, `valid_on` always matches packages without a deadline and `expires_before` never matches packages without a deadline, and `available_lessons_at_most` uses the generated column as a predicate; `reserve_one` conditionally updates with `reserved_lessons + 1 <= remaining_lessons`, and when the condition is not met it does not change any row and returns the current record, which the service re-verifies against the balance seen when locking (on concurrent booking of the last session, the transaction that acquires the lock later refuses accordingly); `set_status` has no current-status condition and locks a read-back after updating. Unit cases are in `tests/unit/db/test_lesson_package_repo.py`, and MySQL cases are in `tests/integration/test_lesson_package_repo.py`.

#### 12.5.9 SaleOrderRepository and SaleItemRepository

```python
class SaleOrderRepository(Protocol):
    def __init__(self, session: Session) -> None: ...

    def create(
        self,
        member_id: int,
        kind: SaleKind,
        total_amount: Decimal,
        sold_at: datetime,
        operator_id: int,
    ) -> SaleOrder: ...

    def get(self, order_id: int) -> SaleOrder | None: ...

    def get_detail(
        self, order_id: int
    ) -> SaleOrderAggregate | None: ...

    def list(
        self, query: SaleOrderQuery
    ) -> tuple[list[SaleOrder], int]: ...


class SaleItemRepository(Protocol):
    def __init__(self, session: Session) -> None: ...

    def create_gym_card_item(
        self,
        sale_order_id: int,
        member_id: int,
        product_id: int,
        product_snapshot: GymCardSaleItemProductSnapshot,
        price: Decimal,
    ) -> SaleItem: ...

    def create_lesson_package_item(
        self,
        sale_order_id: int,
        member_id: int,
        product_id: int,
        product_snapshot: LessonPackageSaleItemProductSnapshot,
        price: Decimal,
    ) -> SaleItem: ...

    def list_for_order(self, order_id: int) -> list[SaleItem]: ...

    def list_by_ids(self, sale_item_ids: Sequence[int]) -> list[SaleItem]: ...
```

`get_detail` loads with fixed JOINs and bounded bulk queries, without per-item queries in a loop. `list_by_ids` reads the sale item main rows in one bulk by an ID set (`IN` expansion), returns them in ascending id order and returns an empty list for empty input; entitlement queries use it to look up order IDs by the sale item IDs of a package.

The two repositories are `src/db/sale_order_repo.py` and `src/db/sale_item_repo.py`. `get_detail` loads in a fixed order: items are read once by order ID, the payment is read as a single row via `PaymentRepository.get_by_order`, gift grants are read once by sale item ID set, and gifted cards and packages are each read once by their own ID sets; each collection uses one query, without per-item queries in a loop. A missing payment record raises `StorageError`.

#### 12.5.10 PaymentRepository

```python
class PaymentRepository(Protocol):
    def __init__(self, session: Session) -> None: ...

    def create(
        self,
        sale_order_id: int,
        member_id: int,
        amount: Decimal,
        method: PaymentMethod,
        paid_at: datetime,
        operator_id: int,
        *,
        member_name: str,
    ) -> PaymentView: ...

    def get(self, payment_id: int) -> PaymentView | None: ...

    def get_by_order(self, sale_order_id: int) -> PaymentView | None: ...

    def list(
        self, query: PaymentQuery
    ) -> tuple[list[PaymentView], int]: ...

    def list_batch(
        self, query: PaymentQuery, *, after_id: int = 0, limit: int = 500,
    ) -> list[PaymentView]: ...

    def aggregate(
        self,
        window: DateWindow,
        method: PaymentMethod | None,
    ) -> PaymentTotals: ...
```

`Payment` only references `SaleOrder`. The Repository does not accept `gym_card_id` or `lesson_package_id`.

`list_batch` is for internal export use and keeps the time, member and payment method filters, reading with `id > after_id`, ascending primary key and `limit`. The UI page number and page size passed by the caller are used by the paginated list, and export batches are controlled separately by the service.

All five repository methods return `PaymentView`. The four read methods `get`, `get_by_order`, `list` and `list_batch` share the same joined query, and `member_name` and `operator_name` are obtained by joining at read time, joined by primary key without per-row queries; `list` sorts by `paid_at` descending and, for the same instant, by `id` descending, with the total and the current page using the same set of filter conditions, and the total only queries `payments`. The joins do not multiply rows: both `member_account_links` and `coach_account_links` use `account_id` as the primary key, with at most one association per account. After `create` inserts, it only reads back the single `payments` table: `member_name` takes the value passed by the caller (the sales transaction already obtained the member row with a locking read), and `operator_name` is read by `operator_id` through the same set of associations, only for display and without locking. The sales transaction's read snapshot is established before the member row is locked, and an ordinary joined read cannot see a member row committed after the snapshot, which would miss the just-inserted payment, so the read-back does not join the member.

#### 12.5.11 GiftGrantRepository

```python
class GiftGrantRepository(Protocol):
    def __init__(self, session: Session) -> None: ...

    def create(
        self,
        trigger_sale_item_id: int,
        member_id: int,
        trigger_product_id: int,
        gift_rule_snapshot: GiftRuleSnapshot,
        reward_product_snapshot: RewardGymCardProductSnapshot,
        sequence: int,
        granted_at: datetime,
    ) -> GiftGrant: ...

    def list_for_sale_item(
        self, sale_item_id: int
    ) -> list[GiftGrant]: ...

    def get_with_card(
        self, grant_id: int
    ) -> GiftGrantAggregate | None: ...
```

The repository is `src/db/gift_grant_repo.py`. `create` writes the rule version, activation policy and reward product snapshot: `granted_at` takes the gift instant passed by the caller (timezone-aware, converted to UTC before writing), and `created_at` is not in the inserted columns and is generated by the database default; `list_for_sale_item` returns in ascending sequence and primary key order; `get_with_card` reuses the gym card aggregate loading, and a gift grant missing its corresponding gift card raises `StorageError`. MySQL integration cases are in `tests/integration/test_sales.py`.

#### 12.5.12 GymEntryRepository

```python
class GymEntryRepository(Protocol):
    def __init__(self, session: Session) -> None: ...

    def get_for_day(
        self, member_id: int, business_date: date
    ) -> GymEntry | None: ...

    def lock_for_day(
        self, member_id: int, business_date: date
    ) -> GymEntry | None: ...

    def create(
        self,
        member_id: int,
        source_kind: EntrySourceKind,
        duration_gym_card_id: int | None,
        visit_gym_card_id: int | None,
        booking_id: int | None,
        business_date: date,
        entered_at: datetime,
        operator_id: int,
    ) -> GymEntry: ...

    def get(self, entry_id: int) -> GymEntry | None: ...

    def lock(self, entry_id: int) -> GymEntry | None: ...

    def get_by_booking(
        self, booking_id: int
    ) -> EntryAggregate | None: ...

    def lock_by_booking(
        self, booking_id: int
    ) -> EntryAggregate | None: ...
```

`create` only accepts the one source ID matching `source_kind`; the Repository writes to the single table with parameter binding, and the database's three-way XOR `CHECK` and composite foreign keys validate the source discriminator and membership again.

The aggregate return types always contain the corresponding record and its related fields. `GymCardAggregate` contains `card: GymCard`, `duration: DurationGymCard | None`, `visit: VisitGymCard | None` and `origin: GymCardOriginView`; the detail for the card kind has a value and the other detail is `None`; each card has exactly one origin (purchase or gift, guaranteed by the root table's origin mutual-exclusion check), so `origin` is a `PurchasedGymCardOriginView` or a `GiftedGymCardOriginView` and is a required field. Sale order creation and query, gift results, and gym card details and paginated lists all return the complete `GymCardAggregate`, so the fixed `GymCardView` can be assembled. `SaleOrderAggregate` contains `order: SaleOrder`, `items: tuple[SaleItem, ...]`, `payment: PaymentView`, `gym_cards: tuple[GymCardAggregate, ...]`, `lesson_packages: tuple[LessonPackage, ...]` and `gift_grants: tuple[GiftGrant, ...]`; `GiftGrantAggregate` contains `grant: GiftGrant` and `gym_card: GymCardAggregate`. `EntryAggregate` contains `entry: GymEntry`, `duration_gym_card: DurationGymCard | None`, `visit_gym_card: VisitGymCard | None` and `booking: Booking | None`, where the related field corresponding to `source_kind` has a value and the others are `None`.

```python
# src/models/gym_card.py
@dataclass(frozen=True, kw_only=True)
class GymCardAggregate:
    card: GymCard
    duration: DurationGymCard | None
    visit: VisitGymCard | None
    origin: GymCardOriginView
```

The repository is `src/db/gym_entry_repo.py`. `lock` performs a locking current read by primary key (`FOR UPDATE`), used for the replay and view assembly after a locked re-verification hit — the entry row pointed to by the winner may only commit while waiting on the lock and is not in the transaction's earlier consistent-read snapshot; the pre-check replay before locking still uses the ordinary read `get`. `get_by_booking` and `lock_by_booking` load the aggregate by booking ID with an ordinary read and a locking current read respectively, so that cancelling a booking and registering an entry are mutually exclusive on the same booking. Unit cases are in `tests/unit/db/test_gym_entry_repo.py`, and MySQL integration cases are in `tests/integration/test_gym_entries.py`.

#### 12.5.13 OperationRepository

```python
# src/db/operation_repo.py
class OperationRepository(Protocol):
    def __init__(self, session: Session) -> None: ...

    def get_by_request(self, request_id: str) -> OperationRecord | None: ...

    def get_by_request_for_update(self, request_id: str) -> OperationRecord | None: ...

    def create(
        self,
        *,
        request_id: str,
        actor_id: int,
        operation: OperationName,
        payload_hash: str,
        result_id: int,
    ) -> OperationRecord: ...
```

`get_by_request` performs an ordinary consistent read of `operation_records` by `request_id`, returning `None` on a miss, and the service decides whether to create or replay. `get_by_request_for_update` re-verifies the same table with a locking current read after acquiring all business row locks, without reusing the consistent-read snapshot from before waiting for the lock; a hit means a concurrent winner committed while waiting, and the service only replays its result, without status checks or writes; the replay must read the result row committed by the winner and must not reuse the snapshot from before waiting, and the read method and each entry's approach are in 12.4.2. `create` writes the operator, operation name, payload digest and result ID, and must commit in the same transaction as the business record; `created_at` is generated by the application in UTC; after inserting it reads back by request ID the row actually stored by the database. The unique constraint `uq_operation_request` on `request_id` rejects the transaction that arrives later, and the `IntegrityError` it raises (MySQL 1062) is rolled back as a whole by Logic and handled per 12.7.3. The returned `OperationRecord` corresponds to the storage fields of `operation_records`: `id、request_id、actor_id、operation、payload_hash、result_id、created_at`.

#### 12.5.14 BookingRepository

```python
# src/db/booking_repo.py
class BookingRepository(Protocol):
    def __init__(self, session: Session) -> None: ...

    def get(self, booking_id: int) -> BookingView | None: ...

    def find_lock_targets(self, booking_id: int) -> tuple[int, int] | None: ...

    def list(
        self,
        query: BookingQuery,
        *,
        scope_member_id: int | None,
        scope_coach_id: int | None,
    ) -> Page[BookingView]: ...

    def find_for_member_session(self, member_id: int, session_id: int) -> Booking | None: ...

    def has_open_for_member(self, member_id: int) -> bool: ...

    def list_open_for_session(self, session_id: int) -> tuple[Booking, ...]: ...

    def has_open_for_session(self, session_id: int) -> bool: ...

    def create(self, data: BookingInput, booked_at: datetime) -> BookingView: ...

    def set_state(
        self,
        booking_id: int,
        *,
        status: BookingStatus,
        checked_in_at: datetime | None,
        closed_at: datetime | None,
    ) -> BookingView: ...

    def count_occupied(self, session_id: int) -> int: ...

    def count_open_for_session(self, session_id: int) -> int: ...

    def has_member_conflict(self, member_id: int, window: DateWindow) -> bool: ...

    def has_current_coaching_booking(
        self, member_id: int, coach_id: int, *, at: datetime,
    ) -> bool: ...

    def lock(self, booking_id: int) -> Booking | None: ...

    def lock_view(self, booking_id: int) -> BookingView | None: ...

    def has_open_for_package(self, lesson_package_id: int, member_id: int) -> bool: ...
```

`get`, `find_lock_targets` and `list` use ordinary consistent reads; the total and the current page of `list` use the same set of filter conditions and are paginated stably by the related session's `starts_at` descending and the booking primary key descending. `find_for_member_session`, `has_open_for_member`, `has_open_for_session`, `count_occupied`, `has_member_conflict` and `has_open_for_package` are locking current reads (`FOR UPDATE`), and the caller must have already acquired the corresponding resource locks according to the lock order in Section 12.4.2, without reusing the consistent-read snapshot from before acquiring the locks; `count_open_for_session` keeps a shared locking read for check-in and correction statistics. The "uncancelled booking" convention is uniformly that the status belongs to `reserved` and `checked_in`. `create` writes to the single table with the status `reserved` and reads back the detail, and `booked_at` is generated by the application in UTC; `uq_booking_member_session` and the composite foreign key `(lesson_package_id, member_id)` are the database's safeguard for concurrency and ownership. `set_state` and `lock` only act on rows that are already locked. `lock_view` reads back the booking's own fields with a locking current read and assembles the detail view (the member name and the session view use ordinary reads from the transaction snapshot), for the idempotent branch cancelled with the session to take the current status.

### 12.6 SQL Tables, Fields, Constraints and Indexes

The following is the MySQL 8.4 target structure. Amounts uniformly use `DECIMAL(10,2)`, business instants use UTC `DATETIME(6)`, and store business dates use `DATE`. Tables and constraints are created in foreign key dependency order.

#### 12.6.1 Member Profiles

```sql
CREATE TABLE members (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    name VARCHAR(100) NOT NULL,
    phone VARCHAR(32) NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'active',
    archived_at DATETIME(6) NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),
    CONSTRAINT ck_members_name
        CHECK (CHAR_LENGTH(TRIM(name)) BETWEEN 1 AND 100),
    CONSTRAINT ck_members_phone
        CHECK (phone IS NULL OR CHAR_LENGTH(TRIM(phone)) BETWEEN 1 AND 32),
    CONSTRAINT ck_members_status
        CHECK (status IN ('active', 'archived')),
    CONSTRAINT ck_members_archive_state
        CHECK (
            (status = 'active' AND archived_at IS NULL)
            OR
            (status = 'archived' AND archived_at IS NOT NULL)
        ),
    KEY ix_member_profile_status_id (status, id),
    KEY ix_member_profile_name_id (name, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

```

#### 12.6.2 Coach, Course and Room Base Tables

```sql
CREATE TABLE coaches (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    name VARCHAR(100) NOT NULL,
    phone VARCHAR(32) NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),
    CONSTRAINT ck_coaches_name
        CHECK (CHAR_LENGTH(TRIM(name)) BETWEEN 1 AND 100),
    CONSTRAINT ck_coaches_phone
        CHECK (phone IS NULL OR CHAR_LENGTH(TRIM(phone)) BETWEEN 1 AND 32),
    CONSTRAINT ck_coaches_active
        CHECK (is_active IN (0, 1)),
    KEY ix_coach_active_name_id (is_active, name, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE courses (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    name VARCHAR(100) NOT NULL,
    description VARCHAR(1000) NULL,
    kind VARCHAR(16) NOT NULL DEFAULT 'private',
    duration_minutes INT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),
    CONSTRAINT ck_courses_name
        CHECK (CHAR_LENGTH(TRIM(name)) BETWEEN 1 AND 100),
    CONSTRAINT ck_courses_description
        CHECK (
            description IS NULL
            OR CHAR_LENGTH(description) BETWEEN 1 AND 1000
        ),
    CONSTRAINT ck_courses_kind
        CHECK (kind = 'private'),
    CONSTRAINT ck_courses_duration
        CHECK (duration_minutes BETWEEN 1 AND 150),
    CONSTRAINT ck_courses_active
        CHECK (is_active IN (0, 1)),
    KEY ix_course_active_kind_name_id (is_active, kind, name, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE rooms (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    name VARCHAR(100) NOT NULL,
    location VARCHAR(200) NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),
    CONSTRAINT ck_rooms_name
        CHECK (CHAR_LENGTH(TRIM(name)) BETWEEN 1 AND 100),
    CONSTRAINT ck_rooms_location
        CHECK (
            location IS NULL
            OR CHAR_LENGTH(location) BETWEEN 1 AND 200
        ),
    CONSTRAINT ck_rooms_active
        CHECK (is_active IN (0, 1)),
    KEY ix_room_active_name_id (is_active, name, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

```

#### 12.6.3 Member and Coach Account Associations

```sql
CREATE TABLE member_account_links (
    account_id BIGINT PRIMARY KEY,
    member_id BIGINT NOT NULL,
    linked_at DATETIME(6) NOT NULL,
    linked_by BIGINT NOT NULL,
    CONSTRAINT uq_member_account_links_member UNIQUE (member_id),
    CONSTRAINT fk_member_account_links_account
        FOREIGN KEY (account_id) REFERENCES accounts(id),
    CONSTRAINT fk_member_account_links_member
        FOREIGN KEY (member_id) REFERENCES members(id),
    CONSTRAINT fk_member_account_links_linked_by
        FOREIGN KEY (linked_by) REFERENCES accounts(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE coach_account_links (
    account_id BIGINT PRIMARY KEY,
    coach_id BIGINT NOT NULL,
    linked_at DATETIME(6) NOT NULL,
    linked_by BIGINT NOT NULL,
    CONSTRAINT uq_coach_account_links_coach UNIQUE (coach_id),
    CONSTRAINT fk_coach_account_links_account
        FOREIGN KEY (account_id) REFERENCES accounts(id),
    CONSTRAINT fk_coach_account_links_coach
        FOREIGN KEY (coach_id) REFERENCES coaches(id),
    CONSTRAINT fk_coach_account_links_linked_by
        FOREIGN KEY (linked_by) REFERENCES accounts(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

Consistency between the account role and the association table type requires reading `accounts.role` and cannot be expressed by a single-table `CHECK`; `AuthLogic` provides the transaction, `AuthService` validates in the same Session, and the structure contract tests confirm that a member account is only associated with a member and a coach account only with a coach.

#### 12.6.4 Gym Card Products

```sql
CREATE TABLE gym_card_products (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    kind VARCHAR(16) NOT NULL,
    name VARCHAR(100) NOT NULL,
    price DECIMAL(10,2) NOT NULL,
    is_sale_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),
    CONSTRAINT uq_gym_card_product_kind UNIQUE (id, kind),
    CONSTRAINT ck_gym_card_products_kind
        CHECK (kind IN ('duration', 'visit')),
    CONSTRAINT ck_gym_card_products_name
        CHECK (CHAR_LENGTH(TRIM(name)) BETWEEN 1 AND 100),
    CONSTRAINT ck_gym_card_products_price
        CHECK (price BETWEEN 0.01 AND 99999999.99),
    CONSTRAINT ck_gym_card_products_sale_enabled
        CHECK (is_sale_enabled IN (0, 1)),
    KEY ix_gym_card_product_sale_kind_name_id
        (is_sale_enabled, kind, name, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE duration_gym_card_products (
    product_id BIGINT PRIMARY KEY,
    kind VARCHAR(16) NOT NULL DEFAULT 'duration',
    valid_days INT NOT NULL,
    start_policy VARCHAR(16) NOT NULL,
    is_gift_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT uq_duration_product_identity UNIQUE (product_id, kind),
    CONSTRAINT fk_duration_product_root
        FOREIGN KEY (product_id, kind)
        REFERENCES gym_card_products(id, kind),
    CONSTRAINT ck_duration_product_kind
        CHECK (kind = 'duration'),
    CONSTRAINT ck_duration_product_valid_days
        CHECK (valid_days > 0),
    CONSTRAINT ck_duration_product_start_policy
        CHECK (start_policy IN ('immediate', 'append')),
    CONSTRAINT ck_duration_product_gift_enabled
        CHECK (is_gift_enabled IN (0, 1)),
    KEY ix_duration_product_gift (is_gift_enabled, product_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE visit_gym_card_products (
    product_id BIGINT PRIMARY KEY,
    kind VARCHAR(16) NOT NULL DEFAULT 'visit',
    total_entries INT NOT NULL,
    CONSTRAINT uq_visit_product_identity UNIQUE (product_id, kind),
    CONSTRAINT fk_visit_product_root
        FOREIGN KEY (product_id, kind)
        REFERENCES gym_card_products(id, kind),
    CONSTRAINT ck_visit_product_kind
        CHECK (kind = 'visit'),
    CONSTRAINT ck_visit_product_total_entries
        CHECK (total_entries > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

```

#### 12.6.5 Lesson Package Products and Gift Rules

```sql
CREATE TABLE lesson_package_products (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    name VARCHAR(100) NOT NULL,
    price DECIMAL(10,2) NOT NULL,
    lesson_credits INT NOT NULL,
    valid_days INT NULL,
    is_sale_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),
    CONSTRAINT ck_lesson_package_products_name
        CHECK (CHAR_LENGTH(TRIM(name)) BETWEEN 1 AND 100),
    CONSTRAINT ck_lesson_package_products_price
        CHECK (price BETWEEN 0.01 AND 99999999.99),
    CONSTRAINT ck_lesson_package_products_credits
        CHECK (lesson_credits > 0),
    CONSTRAINT ck_lesson_package_products_valid_days
        CHECK (valid_days IS NULL OR valid_days > 0),
    CONSTRAINT ck_lesson_package_products_sale_enabled
        CHECK (is_sale_enabled IN (0, 1)),
    KEY ix_lesson_product_sale_name_id (is_sale_enabled, name, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE lesson_package_gift_rules (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    trigger_product_id BIGINT NOT NULL,
    reward_gym_card_product_id BIGINT NOT NULL,
    reward_quantity INT NOT NULL DEFAULT 1,
    activation_policy VARCHAR(16) NOT NULL,
    version INT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    active_trigger_product_id BIGINT
        GENERATED ALWAYS AS (
            CASE WHEN is_active = TRUE THEN trigger_product_id ELSE NULL END
        ) STORED,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),
    CONSTRAINT uq_gift_rule_trigger_version
        UNIQUE (trigger_product_id, version),
    CONSTRAINT uq_gift_rule_active_trigger
        UNIQUE (active_trigger_product_id),
    CONSTRAINT uq_gift_rule_identity
        UNIQUE (
            id,
            trigger_product_id,
            reward_gym_card_product_id,
            version
        ),
    CONSTRAINT fk_gift_rule_trigger_product
        FOREIGN KEY (trigger_product_id)
        REFERENCES lesson_package_products(id),
    CONSTRAINT fk_gift_rule_reward_duration_product
        FOREIGN KEY (reward_gym_card_product_id)
        REFERENCES duration_gym_card_products(product_id),
    CONSTRAINT ck_gift_rule_quantity
        CHECK (reward_quantity > 0),
    CONSTRAINT ck_gift_rule_activation_policy
        CHECK (activation_policy IN ('immediate', 'append')),
    CONSTRAINT ck_gift_rule_immediate_quantity
        CHECK (activation_policy <> 'immediate' OR reward_quantity = 1),
    CONSTRAINT ck_gift_rule_version
        CHECK (version > 0),
    CONSTRAINT ck_gift_rule_active
        CHECK (is_active IN (0, 1)),
    KEY ix_gift_rule_trigger_active_id
        (trigger_product_id, is_active, id),
    KEY ix_gift_rule_reward_product
        (reward_gym_card_product_id, is_active, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

That a `gym_card_products` root record has "exactly one child subtype row matching kind" is a cross-table existence constraint that a MySQL single-table `CHECK` cannot express. The product creation service must write the root table and the single child table in the same transaction; the structure contract tests check for missing child tables and dual child table records.

#### 12.6.6 Sale Orders and Sale Items

```sql
CREATE TABLE sale_orders (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    member_id BIGINT NOT NULL,
    kind VARCHAR(24) NOT NULL,
    total_amount DECIMAL(10,2) NOT NULL,
    sold_at DATETIME(6) NOT NULL,
    operator_id BIGINT NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    CONSTRAINT uq_sale_order_owner UNIQUE (id, member_id),
    CONSTRAINT uq_sale_order_owner_kind UNIQUE (id, member_id, kind),
    CONSTRAINT fk_sale_orders_member
        FOREIGN KEY (member_id) REFERENCES members(id),
    CONSTRAINT fk_sale_orders_operator
        FOREIGN KEY (operator_id) REFERENCES accounts(id),
    CONSTRAINT ck_sale_orders_kind
        CHECK (kind IN ('gym_card', 'lesson_package')),
    CONSTRAINT ck_sale_orders_total_amount
        CHECK (total_amount BETWEEN 0.01 AND 99999999.99),
    KEY ix_sale_order_member_time_id (member_id, sold_at, id),
    KEY ix_sale_order_time_id (sold_at, id),
    KEY ix_sale_order_operator_time (operator_id, sold_at, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE sale_items (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    sale_order_id BIGINT NOT NULL,
    member_id BIGINT NOT NULL,
    kind VARCHAR(24) NOT NULL,
    product_name VARCHAR(100) NOT NULL,
    quantity INT NOT NULL,
    unit_price DECIMAL(10,2) NOT NULL,
    line_amount DECIMAL(10,2) NOT NULL,
    CONSTRAINT uq_sale_item_order_kind UNIQUE (sale_order_id, kind),
    CONSTRAINT uq_sale_item_order_owner
        UNIQUE (id, sale_order_id, member_id),
    CONSTRAINT uq_sale_item_owner_kind UNIQUE (id, member_id, kind),
    CONSTRAINT fk_sale_items_order_owner_kind
        FOREIGN KEY (sale_order_id, member_id, kind)
        REFERENCES sale_orders(id, member_id, kind),
    CONSTRAINT ck_sale_items_kind
        CHECK (kind IN ('gym_card', 'lesson_package')),
    CONSTRAINT ck_sale_items_product_name
        CHECK (CHAR_LENGTH(TRIM(product_name)) BETWEEN 1 AND 100),
    CONSTRAINT ck_sale_items_quantity
        CHECK (quantity = 1),
    CONSTRAINT ck_sale_items_unit_price
        CHECK (unit_price BETWEEN 0.01 AND 99999999.99),
    CONSTRAINT ck_sale_items_line_amount
        CHECK (line_amount = unit_price),
    KEY ix_sale_item_order_id (sale_order_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE gym_card_sale_items (
    sale_item_id BIGINT PRIMARY KEY,
    member_id BIGINT NOT NULL,
    kind VARCHAR(24) NOT NULL DEFAULT 'gym_card',
    gym_card_product_id BIGINT NOT NULL,
    CONSTRAINT uq_gym_card_sale_origin
        UNIQUE (sale_item_id, member_id, gym_card_product_id),
    CONSTRAINT fk_gym_card_sale_item
        FOREIGN KEY (sale_item_id, member_id, kind)
        REFERENCES sale_items(id, member_id, kind),
    CONSTRAINT fk_gym_card_sale_product
        FOREIGN KEY (gym_card_product_id)
        REFERENCES gym_card_products(id),
    CONSTRAINT ck_gym_card_sale_item_kind
        CHECK (kind = 'gym_card'),
    KEY ix_gym_card_sale_product
        (gym_card_product_id, sale_item_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE lesson_package_sale_items (
    sale_item_id BIGINT PRIMARY KEY,
    member_id BIGINT NOT NULL,
    kind VARCHAR(24) NOT NULL DEFAULT 'lesson_package',
    lesson_package_product_id BIGINT NOT NULL,
    CONSTRAINT uq_lesson_sale_origin
        UNIQUE (sale_item_id, member_id, lesson_package_product_id),
    CONSTRAINT fk_lesson_package_sale_item
        FOREIGN KEY (sale_item_id, member_id, kind)
        REFERENCES sale_items(id, member_id, kind),
    CONSTRAINT fk_lesson_package_sale_product
        FOREIGN KEY (lesson_package_product_id)
        REFERENCES lesson_package_products(id),
    CONSTRAINT ck_lesson_package_sale_item_kind
        CHECK (kind = 'lesson_package'),
    KEY ix_lesson_sale_product
        (lesson_package_product_id, sale_item_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

```

#### 12.6.7 Payments and Gift Records

```sql
CREATE TABLE payments (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    sale_order_id BIGINT NOT NULL,
    member_id BIGINT NOT NULL,
    amount DECIMAL(10,2) NOT NULL,
    method VARCHAR(16) NOT NULL,
    paid_at DATETIME(6) NOT NULL,
    operator_id BIGINT NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    CONSTRAINT uq_payments_sale_order UNIQUE (sale_order_id),
    CONSTRAINT fk_payments_order_owner
        FOREIGN KEY (sale_order_id, member_id)
        REFERENCES sale_orders(id, member_id),
    CONSTRAINT fk_payments_operator
        FOREIGN KEY (operator_id) REFERENCES accounts(id),
    CONSTRAINT ck_payments_amount
        CHECK (amount BETWEEN 0.01 AND 99999999.99),
    CONSTRAINT ck_payments_method
        CHECK (method IN ('cash', 'card', 'transfer')),
    KEY ix_payment_time_id (paid_at, id),
    KEY ix_payment_method_time_id (method, paid_at, id),
    KEY ix_payment_operator_time (operator_id, paid_at, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE gift_grants (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    trigger_sale_item_id BIGINT NOT NULL,
    trigger_product_id BIGINT NOT NULL,
    gift_rule_id BIGINT NOT NULL,
    member_id BIGINT NOT NULL,
    reward_gym_card_product_id BIGINT NOT NULL,
    gift_rule_version INT NOT NULL,
    activation_policy VARCHAR(16) NOT NULL,
    reward_product_name VARCHAR(100) NOT NULL,
    reward_valid_days INT NOT NULL,
    sequence INT NOT NULL,
    granted_at DATETIME(6) NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    CONSTRAINT uq_gift_grant_sequence
        UNIQUE (trigger_sale_item_id, gift_rule_id, sequence),
    CONSTRAINT uq_gift_grant_card_origin
        UNIQUE (id, member_id, reward_gym_card_product_id),
    CONSTRAINT fk_gift_grant_trigger_sale_item
        FOREIGN KEY (
            trigger_sale_item_id,
            member_id,
            trigger_product_id
        )
        REFERENCES lesson_package_sale_items(
            sale_item_id,
            member_id,
            lesson_package_product_id
        ),
    CONSTRAINT fk_gift_grant_rule_version
        FOREIGN KEY (
            gift_rule_id,
            trigger_product_id,
            reward_gym_card_product_id,
            gift_rule_version
        )
        REFERENCES lesson_package_gift_rules(
            id,
            trigger_product_id,
            reward_gym_card_product_id,
            version
        ),
    CONSTRAINT fk_gift_grant_member
        FOREIGN KEY (member_id) REFERENCES members(id),
    CONSTRAINT ck_gift_grant_version
        CHECK (gift_rule_version > 0),
    CONSTRAINT ck_gift_grant_activation_policy
        CHECK (activation_policy IN ('immediate', 'append')),
    CONSTRAINT ck_gift_grant_product_name
        CHECK (CHAR_LENGTH(TRIM(reward_product_name)) BETWEEN 1 AND 100),
    CONSTRAINT ck_gift_grant_valid_days
        CHECK (reward_valid_days > 0),
    CONSTRAINT ck_gift_grant_sequence
        CHECK (sequence > 0),
    KEY ix_gift_grant_member_time (member_id, granted_at, id),
    KEY ix_gift_grant_rule (gift_rule_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

`payments.amount = sale_orders.total_amount` requires a cross-table comparison, and a MySQL `CHECK` cannot reference other tables; the sales service writes the same amount in the same transaction, and it is re-checked by the structure contract and integration tests.

#### 12.6.8 Gym Card Root Records

```sql
CREATE TABLE gym_cards (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    member_id BIGINT NOT NULL,
    product_id BIGINT NOT NULL,
    kind VARCHAR(16) NOT NULL,
    purchase_sale_item_id BIGINT NULL,
    gift_grant_id BIGINT NULL,
    name VARCHAR(100) NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'active',
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),
    CONSTRAINT uq_gym_cards_purchase_sale_item UNIQUE (purchase_sale_item_id),
    CONSTRAINT uq_gym_cards_gift_grant UNIQUE (gift_grant_id),
    CONSTRAINT uq_gym_card_owner UNIQUE (id, member_id),
    CONSTRAINT uq_gym_card_owner_kind UNIQUE (id, member_id, kind),
    CONSTRAINT fk_gym_cards_member
        FOREIGN KEY (member_id) REFERENCES members(id),
    CONSTRAINT fk_gym_cards_product_kind
        FOREIGN KEY (product_id, kind)
        REFERENCES gym_card_products(id, kind),
    CONSTRAINT fk_gym_cards_purchase_origin
        FOREIGN KEY (purchase_sale_item_id, member_id, product_id)
        REFERENCES gym_card_sale_items(
            sale_item_id,
            member_id,
            gym_card_product_id
        ),
    CONSTRAINT fk_gym_cards_gift_origin
        FOREIGN KEY (gift_grant_id, member_id, product_id)
        REFERENCES gift_grants(
            id,
            member_id,
            reward_gym_card_product_id
        ),
    CONSTRAINT ck_gym_cards_kind
        CHECK (kind IN ('duration', 'visit')),
    CONSTRAINT ck_gym_cards_name
        CHECK (CHAR_LENGTH(TRIM(name)) BETWEEN 1 AND 100),
    CONSTRAINT ck_gym_cards_status
        CHECK (status IN ('active', 'void')),
    CONSTRAINT ck_gym_cards_origin_xor
        CHECK (
            (purchase_sale_item_id IS NOT NULL)
            <> (gift_grant_id IS NOT NULL)
        ),
    CONSTRAINT ck_gym_cards_visit_purchase_only
        CHECK (kind = 'duration' OR gift_grant_id IS NULL),
    KEY ix_gym_card_member_kind_status
        (member_id, kind, status, id),
    KEY ix_gym_card_product (product_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

```

#### 12.6.9 Duration and Visit Card Instances

```sql
CREATE TABLE duration_gym_cards (
    gym_card_id BIGINT PRIMARY KEY,
    member_id BIGINT NOT NULL,
    kind VARCHAR(16) NOT NULL DEFAULT 'duration',
    valid_days INT NOT NULL,
    start_policy VARCHAR(16) NOT NULL,
    valid_from DATE NOT NULL,
    valid_until DATE NOT NULL,
    CONSTRAINT uq_duration_card_owner UNIQUE (gym_card_id, member_id),
    CONSTRAINT fk_duration_card_root
        FOREIGN KEY (gym_card_id, member_id, kind)
        REFERENCES gym_cards(id, member_id, kind),
    CONSTRAINT ck_duration_card_kind
        CHECK (kind = 'duration'),
    CONSTRAINT ck_duration_card_valid_days
        CHECK (valid_days > 0),
    CONSTRAINT ck_duration_card_start_policy
        CHECK (start_policy IN ('immediate', 'append')),
    CONSTRAINT ck_duration_card_dates
        CHECK (
            valid_from < valid_until
            AND DATEDIFF(valid_until, valid_from) = valid_days
        ),
    KEY ix_duration_card_member_end
        (member_id, valid_until, gym_card_id),
    KEY ix_duration_card_member_range
        (member_id, valid_from, valid_until, gym_card_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE visit_gym_cards (
    gym_card_id BIGINT PRIMARY KEY,
    member_id BIGINT NOT NULL,
    kind VARCHAR(16) NOT NULL DEFAULT 'visit',
    total_entries INT NOT NULL,
    remaining_entries INT NOT NULL,
    CONSTRAINT uq_visit_card_owner UNIQUE (gym_card_id, member_id),
    CONSTRAINT fk_visit_card_root
        FOREIGN KEY (gym_card_id, member_id, kind)
        REFERENCES gym_cards(id, member_id, kind),
    CONSTRAINT ck_visit_card_kind
        CHECK (kind = 'visit'),
    CONSTRAINT ck_visit_card_total_entries
        CHECK (total_entries > 0),
    CONSTRAINT ck_visit_card_remaining_entries
        CHECK (remaining_entries BETWEEN 0 AND total_entries),
    KEY ix_visit_card_member_remaining
        (member_id, remaining_entries, gym_card_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

```

#### 12.6.10 Lesson Package Instances

```sql
CREATE TABLE lesson_packages (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    member_id BIGINT NOT NULL,
    product_id BIGINT NOT NULL,
    purchase_sale_item_id BIGINT NOT NULL,
    name VARCHAR(100) NOT NULL,
    total_lessons INT NOT NULL,
    remaining_lessons INT NOT NULL,
    reserved_lessons INT NOT NULL,
    available_lessons INT
        GENERATED ALWAYS AS (remaining_lessons - reserved_lessons) STORED,
    valid_from DATE NOT NULL,
    valid_until DATE NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'active',
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),
    CONSTRAINT uq_lesson_packages_purchase_sale_item
        UNIQUE (purchase_sale_item_id),
    CONSTRAINT uq_lesson_package_owner UNIQUE (id, member_id),
    CONSTRAINT fk_lesson_packages_member
        FOREIGN KEY (member_id) REFERENCES members(id),
    CONSTRAINT fk_lesson_packages_product
        FOREIGN KEY (product_id) REFERENCES lesson_package_products(id),
    CONSTRAINT fk_lesson_packages_purchase_origin
        FOREIGN KEY (purchase_sale_item_id, member_id, product_id)
        REFERENCES lesson_package_sale_items(
            sale_item_id,
            member_id,
            lesson_package_product_id
        ),
    CONSTRAINT ck_lesson_packages_name
        CHECK (CHAR_LENGTH(TRIM(name)) BETWEEN 1 AND 100),
    CONSTRAINT ck_lesson_packages_total
        CHECK (total_lessons > 0),
    CONSTRAINT ck_lesson_packages_balances
        CHECK (
            reserved_lessons >= 0
            AND reserved_lessons <= remaining_lessons
            AND remaining_lessons <= total_lessons
        ),
    CONSTRAINT ck_lesson_packages_dates
        CHECK (valid_until IS NULL OR valid_from < valid_until),
    CONSTRAINT ck_lesson_packages_status
        CHECK (status IN ('active', 'void')),
    KEY ix_lesson_package_member_status_end_id
        (member_id, status, valid_until, id),
    KEY ix_lesson_package_member_available
        (member_id, status, available_lessons, id),
    KEY ix_lesson_package_product (product_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

That each `gym_cards` root record has "exactly one instance child table row matching kind" is a cross-table existence constraint, guaranteed by the card issuance transaction and the structure contract tests. The database prevents a mismatched child table kind through the `kind` composite foreign key, and prevents a visit card from using a gift origin through the root table `CHECK`.

#### 12.6.11 Gym Entry Records

```sql
CREATE TABLE gym_entries (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    member_id BIGINT NOT NULL,
    source_kind VARCHAR(24) NOT NULL,
    duration_gym_card_id BIGINT NULL,
    visit_gym_card_id BIGINT NULL,
    booking_id BIGINT NULL,
    business_date DATE NOT NULL,
    entered_at DATETIME(6) NOT NULL,
    operator_id BIGINT NOT NULL,
    CONSTRAINT uq_entry_owner UNIQUE (id, member_id),
    CONSTRAINT uq_entry_member_day UNIQUE (member_id, business_date),
    CONSTRAINT uq_entry_booking UNIQUE (booking_id),
    CONSTRAINT fk_gym_entries_member
        FOREIGN KEY (member_id) REFERENCES members(id),
    CONSTRAINT fk_gym_entries_operator
        FOREIGN KEY (operator_id) REFERENCES accounts(id),
    CONSTRAINT fk_gym_entries_duration_card_owner
        FOREIGN KEY (duration_gym_card_id, member_id)
        REFERENCES duration_gym_cards(gym_card_id, member_id),
    CONSTRAINT fk_gym_entries_visit_card_owner
        FOREIGN KEY (visit_gym_card_id, member_id)
        REFERENCES visit_gym_cards(gym_card_id, member_id),
    CONSTRAINT fk_gym_entries_booking_owner
        FOREIGN KEY (booking_id, member_id)
        REFERENCES bookings(id, member_id),
    CONSTRAINT ck_gym_entries_source_kind
        CHECK (
            source_kind IN (
                'duration_gym_card',
                'visit_gym_card',
                'booking'
            )
        ),
    CONSTRAINT ck_gym_entries_source_xor
        CHECK (
            (
                source_kind = 'duration_gym_card'
                AND duration_gym_card_id IS NOT NULL
                AND visit_gym_card_id IS NULL
                AND booking_id IS NULL
            )
            OR
            (
                source_kind = 'visit_gym_card'
                AND visit_gym_card_id IS NOT NULL
                AND duration_gym_card_id IS NULL
                AND booking_id IS NULL
            )
            OR
            (
                source_kind = 'booking'
                AND booking_id IS NOT NULL
                AND duration_gym_card_id IS NULL
                AND visit_gym_card_id IS NULL
            )
        ),
    KEY ix_entry_business_date_id (business_date, id),
    KEY ix_entry_operator_time (operator_id, entered_at, id),
    KEY ix_entry_duration_card (duration_gym_card_id, id),
    KEY ix_entry_visit_card (visit_gym_card_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

`UNIQUE (member_id, business_date)` is the final line of defence for at most one entry record per member per store business date. The visit card deduction and the `gym_entries` insertion must be completed within the same Logic transaction; the database foreign keys and `CHECK` only validate the source type and ownership and cannot express "deduct only once on the first successful entry of the day".

#### 12.6.12 Idempotent Operation Records

```sql
CREATE TABLE operation_records (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    request_id CHAR(36)
        CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    actor_id BIGINT NOT NULL,
    operation VARCHAR(50)
        CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    payload_hash CHAR(64)
        CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    result_id BIGINT NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    CONSTRAINT uq_operation_request UNIQUE (request_id),
    CONSTRAINT fk_operation_records_actor
        FOREIGN KEY (actor_id) REFERENCES accounts(id),
    CONSTRAINT ck_operation_records_operation
        CHECK (
            operation IN (
                'create_member',
                'create_coach',
                'sell_gym_card',
                'sell_lesson_package',
                'create_session',
                'cancel_session',
                'book',
                'cancel_booking',
                'register_entry',
                'join_waitlist',
                'report_fault'
            )
        ),
    CONSTRAINT ck_operation_records_payload_hash
        CHECK (payload_hash REGEXP '^[0-9a-f]{64}$'),
    KEY ix_operation_actor_time (actor_id, created_at, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

`result_id` is a polymorphic ID discriminated by `operation`, and a MySQL foreign key cannot make the same column reference different target tables per row value. The service must store the result ID according to a fixed mapping when writing; the verification-by-request interfaces and the structure contract tests must validate that the target result of each record exists and has a matching type.

### 12.7 Idempotency and Unknown Commit Outcomes

#### 12.7.1 request_id

- Interfaces accept a standard lowercase UUID with hyphens.
- request_id does not go into payload_hash.
- payload_hash uses the normalised business input, including member_id, product ID, payment method, or entry source type and source ID.
- The JSON object is written in the field order in the table below, using `separators=(",", ":")` and `ensure_ascii=False`, without inserting extra whitespace.
- Decimals are converted to two-decimal strings, dates use the ISO format, and the SHA-256 of the UTF-8 bytes is computed.

| Operation name | Canonical payload field order | Result verification Logic entry | Return type |
|---|---|---|---|
| `create_member` | `name, phone` | `MemberLogic.get_member_by_request` | `MemberView` |
| `create_coach` | `name, phone` | `CourseLogic.get_coach_by_request` | `CoachView` |
| `sell_gym_card` | `member_id, gym_card_product_id, method` | `SalesLogic.get_gym_card_sale_by_request` | `GymCardSaleResultView` |
| `sell_lesson_package` | `member_id, lesson_package_product_id, method` | `SalesLogic.get_lesson_package_sale_by_request` | `LessonPackageSaleResultView` |
| `create_session` | `course_id, coach_id, room_id, starts_at, ends_at` | `CourseLogic.get_session_by_request` | `SessionView` |
| `cancel_session` | `session_id` | `CourseLogic.get_session_by_request` | `SessionView` |
| `book` | `member_id, session_id, lesson_package_id` | `ReservationLogic.get_booking_by_request` | `BookingView` |
| `cancel_booking` | `booking_id` | `ReservationLogic.get_booking_by_request` | `BookingView` |
| `register_entry` | `member_id, source`; the source object is `kind, gym_card_id` or `kind, booking_id` | `AccessLogic.get_entry_by_request` | `EntryView` |
| `join_waitlist` | `member_id, session_id, lesson_package_id` | `ReservationLogic.get_waitlist_by_request` | `WaitlistView` |
| `report_fault` | `equipment_id, description` | `EquipmentLogic.get_fault_report_by_request` | `MaintenanceView` |

`get_session_by_request` accepts both creating and cancelling a session, and `get_booking_by_request` accepts both creating and cancelling a booking; the other verification entries only accept the corresponding operation in the table. Verification first re-verifies the current identity, the original operator and the result visibility scope; a mismatched operation type raises `ConflictError`, and a missing or invisible result raises `NotFoundError`. A committed result is rebuilt into the fixed return type from the current records. Interfaces such as check-in, read and tags query the result by their target record, and repeated submission follows their respective natural idempotency or conflict rules.

#### 12.7.2 Hit Rules

- Same request_id, actor_id, operation and payload_hash: return the original result.
- Same request_id but any field different: ConflictError.
- An existing result must be rebuilt into the fixed View through the order or entry aggregate query.
- Every retry re-verifies the account and object-level permissions first; a disabled account cannot read the result using an existing `request_id`.

#### 12.7.3 Concurrent Unique Conflicts

After the first query misses, first acquire all business locks needed for this operation, and finally re-verify operation_records with a locking current read. On a locked re-verification hit, rebuild the winner's result directly, without re-judging eligibility against a balance or status that the winner has already changed. If two transactions still insert the same request_id at the same time:

1. Logic rolls back the transaction that failed the unique constraint, undoing all business changes.
2. Logic creates a new Session and read transaction and calls the service to read the winner's operation_records.
3. If all four items match exactly, it returns the winner's result.
4. If they do not match, it raises ConflictError.
5. If the winner's record still cannot be found after rollback, it raises StorageError.

Member profile creation does not acquire business row locks (see 12.4.2), and concurrent submission is cut off by the `operation_records` unique constraint `uq_operation_request`: the transaction that arrives later receives a duplicate key (MySQL 1062, `IntegrityError`) when writing the operation record, and Logic rolls back and retries once in a new transaction. The retry still goes through the profile creation use case: the new transaction reads the winner's record and replays the result or raises `ConflictError` per steps 3 and 4; if the retry still hits a duplicate key it raises `StorageError`. Other integrity errors are not concurrent replay and, like other database errors, are converted to `StorageError`.

#### 12.7.4 OutcomeUnknownError

The transaction raises OutcomeUnknownError only when an exception occurs in the commit stage, and carries request_id. The interface calls the corresponding verification interface according to the table above; when the verification interface cannot find the record it indicates that the result is still unknown, and does not automatically repeat the write operation.

An `OutcomeUnknownError` raised by a read-only query carries no IDs, needs no verification, and can simply be retried.

Write entries without a request ID have no `request_id` when the commit outcome is unknown: those with a `record_id` in the use-case layer (passed on the call, or filled in when the commit outcome is unknown) verify by record ID through the detail query of that record (on the Web side it is the detail route; for reviews only the use-case-layer `ReviewLogic.get_review` exists); entries without a detail query call this method again with the same ID, and repeated submission follows natural idempotency (notification read); finishing maintenance first judges whether the equipment has been retired and then whether the maintenance record is already completed, and if the maintenance completion has committed but the response was lost and the equipment is then retired, a retry with the same ID raises `InvalidState` because the equipment is retired, and in that case verification is done instead through the equipment's maintenance history (`list_maintenance`). For entries with no ID to fill in (mark all as read, adding and removing course tags), handle per 17.5: refresh the target record first, and then decide whether to redo it based on the state and input of that operation.

### 12.8 Security and Permissions

#### 12.8.1 External Input

- All IDs are ints from 1 to 2^63-1, rejecting bool, 0 and negative numbers.
- Decimals must be finite and positive with at most two decimal places, rejecting float, NaN and Infinity.
- Quantities are positive ints, and balances are non-negative ints.
- Names are 1 to 100 characters after stripping leading and trailing whitespace.
- phone is None or 1 to 32 characters, and it is redacted when output to ordinary logs and lists.
- request_id is strictly validated against the canonical UUID form.
- Enumerations only accept fixed English values.

#### 12.8.2 Permissions

- AuthService.verify_actor re-queries and locks the current account within every public service method, and must not merely trust the passed Actor.
- A member account obtains member_id through MemberAccountLink; without an association it cannot perform member business.
- An account's is_active only determines whether it can authenticate, and does not revoke GymCards, LessonPackages or historical records.
- Gym access eligibility is derived from a valid duration card or an available visit card with a balance greater than 0; the entry exception for archived profiles only applies to open bookings that already existed before archiving.
- Front desk and administrators can handle sales and entries; products, gift rules and profile archiving are administrator only.
- A member can only query their own profile, entitlements, orders, bookings and entries.
- A coach cannot enumerate member spending through product or payment list interfaces.

#### 12.8.3 Data Access and Logging

- All SQL values use parameter binding.
- Dynamic sort fields use a fixed whitelist and do not concatenate external strings.
- Error notices do not contain SQL, connection strings, password hashes, full phone numbers or other members' records.
- Audit logs record actor_id, operation, business record ID and a safe failure reason, and do not record the complete form.
- Product and entitlement Views do not expose the internal payload_hash.

#### 12.8.4 Status and Origin Integrity

- Online sales can only create GiftGrants according to rules enabled and locked within the transaction; the gift record keeps the rule version used.
- GymCard must have exactly one purchase or gift origin.
- LessonPackage must have one personal training session sale item origin.
- Payment must belong to a SaleOrder, and the amount must match the order.
- GymEntry must consist of `source_kind` and exactly one source ID, and is written at once within the registration transaction.
- The service layer checks the source type, ownership and eligibility before writing, and the database composite foreign keys and `CHECK` serve as the final line of defence.

### 12.9 Performance Design

#### 12.9.1 Pagination and Stable Ordering

- All business lists require PageRequest, with page_size from 1 to 100.
- The default is stable ascending ordering by id; time lists are ordered by business time and id.
- The total count and the current page use the same filter conditions.
- No public service returns all members, cards, packages, orders or entry records at once.

#### 12.9.2 Avoiding N+1

- The origin of GymCardView is loaded at once with fixed LEFT JOINs to the purchase origin and the gift origin.
- LessonPackageSaleResultView bulk-queries the order, items, payment, package, gifts and cards by sale_order_id.
- The order list first paginates order IDs, then bulk-queries the items and payments by that page's IDs.
- EntryView uses `source_kind` to choose one bulk JOIN, without calling the Repository in a loop for each record.

#### 12.9.3 Hotspots and Lock Scope

- Sales for the same member are serialised by the member row lock, and only database reads, date calculations and writes are executed under the lock, without network or terminal interaction.
- The product list may be cached read-only in the short term outside the service; balances, card eligibility, gift rules and idempotent results must not use a possibly stale cache for write decisions.
- The maximum duration card expiry date query hits the duration card child table's `(member_id, valid_until, gym_card_id)` index; the visit card eligibility query hits `(member_id, remaining_entries, gym_card_id)`.
- Booking the last session hits the LessonPackage primary key, without scanning historical bookings to compute the balance.
- Same-day entries are located by UNIQUE(member_id, business_date).

#### 12.9.4 Reports

- The revenue report uses payments.paid_at as the time basis, and joins sale_orders and sale_items to distinguish gym card and personal training session revenue.
- Gift cards are not counted as revenue, and no zero-amount record is written to payments.
- The number of people with gym access eligibility is the union of members who have a valid duration card on the specified date and available visit cards with a balance greater than 0, deduplicated by member_id; visit cards do not enter future or expiry statistics.
- The personal training session balance report reads LessonPackage.available_lessons, without deriving it from the sales products.

## 13. Courses, Bookings, Attendance and Related Business

The functional division for this chapter is in the [feature list](../../feature-list.csv), and the use-case entries are in Section 4.5.

### 13.1 Common Types

```python
@dataclass(frozen=True, kw_only=True)
class CoachInput:
    name: str
    phone: str | None

@dataclass(frozen=True, kw_only=True)
class CoachView:
    id: int
    name: str
    phone: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime

@dataclass(frozen=True, kw_only=True)
class CourseInput:
    name: str
    description: str | None
    kind: CourseKind
    duration_minutes: int

@dataclass(frozen=True, kw_only=True)
class CourseView:
    id: int
    name: str
    description: str | None
    kind: CourseKind
    duration_minutes: int
    is_active: bool
    created_at: datetime
    updated_at: datetime

@dataclass(frozen=True, kw_only=True)
class RoomInput:
    name: str
    location: str | None

@dataclass(frozen=True, kw_only=True)
class RoomView:
    id: int
    name: str
    location: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime

@dataclass(frozen=True, kw_only=True)
class SessionInput:
    course_id: int
    coach_id: int
    room_id: int
    starts_at: datetime
    ends_at: datetime

@dataclass(frozen=True, kw_only=True)
class SessionView:
    id: int
    course: CourseView
    coach: CoachView
    room: RoomView
    course_name: str
    kind: CourseKind
    duration_minutes: int
    starts_at: datetime
    ends_at: datetime
    capacity: int
    occupied_count: int
    available_count: int
    status: SessionStatus
    created_at: datetime
    updated_at: datetime

@dataclass(frozen=True, kw_only=True)
class SessionQuery:
    kind: CourseKind | None = None
    coach_id: int | None = None
    room_id: int | None = None
    window: DateWindow | None = None
    status: SessionStatus | None = None
    paging: PageRequest = field(default_factory=PageRequest)

@dataclass(frozen=True, kw_only=True)
class BookingQuery:
    member_id: int | None = None
    session_id: int | None = None
    lesson_package_id: int | None = None
    window: DateWindow | None = None
    status: BookingStatus | None = None
    paging: PageRequest = field(default_factory=PageRequest)
```

Course templates currently only accept `kind="private"`, and `duration_minutes` is an integer from 1 to 150. When creating a session, the service copies the `course_name`, `kind` and `duration_minutes` snapshot from the template and validates that `ends_at - starts_at` matches the duration. `SessionInput` does not contain capacity, and the capacity of a personal training session is fixed at 1 by the service. `occupied_count` counts `reserved/checked_in`, and `available_count=max(capacity-occupied_count, 0)`, which can only be greater than 0 when `scheduled`. Course, room, coach and session details return the corresponding View, and lists return `Page[View]`. The optional description and location are `None` when they have no value. Time ranges are uniformly `[starts_at, ends_at)`.

### 13.2 Course Templates, Rooms and Scheduling

#### 13.2.1 Coach, Course Template and Room Management

```python
# src/services/coach_service.py
class CoachService:
    def create_coach(
        self, session: Session, actor: Actor, data: CoachInput, request_id: str,
    ) -> CoachView: ...
    def update_coach(
        self, session: Session, actor: Actor, coach_id: int, data: CoachInput,
    ) -> CoachView: ...
    def get_coach(self, session: Session, actor: Actor, coach_id: int) -> CoachView: ...
    def get_coach_by_request(self, session: Session, actor: Actor, request_id: str) -> CoachView: ...
    def list_coaches(
        self, session: Session, actor: Actor, query: NamedQuery,
    ) -> Page[CoachView]: ...
    def set_coach_active(
        self, session: Session, actor: Actor, coach_id: int, is_active: bool,
    ) -> CoachView: ...

# src/services/course_service.py
class CourseService:
    def create_course(self, session: Session, actor: Actor, data: CourseInput) -> CourseView: ...
    def update_course(
        self, session: Session, actor: Actor, course_id: int, data: CourseInput,
    ) -> CourseView: ...
    def get_course(self, session: Session, actor: Actor, course_id: int) -> CourseView: ...
    def list_courses(
        self, session: Session, actor: Actor, query: NamedQuery,
    ) -> Page[CourseView]: ...
    def set_course_active(
        self, session: Session, actor: Actor, course_id: int, is_active: bool,
    ) -> CourseView: ...

# src/services/room_service.py
class RoomService:
    def create_room(self, session: Session, actor: Actor, data: RoomInput) -> RoomView: ...
    def update_room(
        self, session: Session, actor: Actor, room_id: int, data: RoomInput,
    ) -> RoomView: ...
    def get_room(self, session: Session, actor: Actor, room_id: int) -> RoomView: ...
    def list_rooms(
        self, session: Session, actor: Actor, query: NamedQuery,
    ) -> Page[RoomView]: ...
    def set_room_active(
        self, session: Session, actor: Actor, room_id: int, is_active: bool,
    ) -> RoomView: ...
```

Creating, modifying and enabling/disabling are administrator only; administrators can query all resources, and other roles allowed to browse sessions can only query enabled resources. Create and update return the written fixed View, and lists return `Page[View]`; non-existence or object-level unauthorised access raises an exception rather than returning `None`. Repeated enabling/disabling to the same target status returns a View built from the locked row, without another read-back. When disabling a coach or room, lock the target resource first, then check its `scheduled` sessions with a locking current read; if there is a session that has not yet ended it raises `InvalidState`. A disabled resource keeps its historical sessions and snapshots.

Coach names are 1 to 100 characters, and phone is `None` or 1 to 32 characters; course names are 1 to 100 characters, the description is `None` or 1 to 1000 characters, the kind is fixed to `private`, and the duration is 1 to 150 minutes; room names are 1 to 100 characters, and the location is `None` or 1 to 200 characters. The `keyword` of the three lists is at most 100 characters after stripping leading and trailing whitespace; exceeding it raises `InvalidInputError`. The `request_id` of `create_coach` is a canonical UUID whose format is validated before entering the transaction (see 4.2). Write methods have the corresponding Logic open a transaction, and update and enabling/disabling lock the target row and record a redacted audit. Exceptions cover `PermissionDenied`, `InvalidInputError`, `NotFoundError`, `InvalidState`, `StorageError` and `OutcomeUnknownError`; `InvalidState` corresponds to 409 at the Web layer (see 17.5). `create_coach` is idempotent by request ID: retrying with the same operator, operation name and input returns the original `CoachView`, a different content or operator with the same ID raises `ConflictError`, and an unknown commit outcome raises `OutcomeUnknownError` (when the commit outcome is unknown, call `get_coach_by_request` with the original `request_id` to verify; the verification interface allows the original operator and administrators, a missing or invisible record raises `NotFoundError`, and a mismatched operation type raises `ConflictError`), plus `ConflictError` and `StorageError`. The pre-check, locked re-verification, coach row insertion and operation record of coach creation are completed within the same transaction; the coach profile has no lockable business row, so repeated submission is safeguarded by the `uq_operation_request` unique constraint.

Write entries retry a deadlock once and report an unknown commit (the unknown result of a create carries the new record ID, and update and enabling/disabling pass in the target ID); the CLI course menu provides all maintenance entries for administrators (including "end session", menu key 24), offers "end session" to the coach of that session (menu key 9), and members and front desk only have query entries. `get_coach_by_request` verifies `create_coach`-type operation records and replays the result. MySQL integration cases are in `tests/integration/test_course_catalog.py` and `tests/integration/test_coach_request.py`.

#### 13.2.2 `CourseService.create_session`

```python
def create_session(
    self, session: Session, actor: Actor, data: SessionInput, request_id: str,
) -> SessionView: ...
```

- **Input**: the IDs of the enabled course template, coach and room, timezone-aware start and end instants, and a standard UUID request ID; the capacity is fixed at 1 by the service.
- **Returns**: the `SessionView` after creation; retrying with the same operator, operation name and input returns the current View of the original session.
- **Permissions**: administrator.
- **Exceptions**: an invalid input format raises `InvalidInputError`; a missing resource raises `NotFoundError`; disabled resources or a start time that has arrived raise `InvalidState`; a coach or room conflict raises `ScheduleConflict`; a request ID conflict raises `ConflictError`; an unknown commit outcome raises `OutcomeUnknownError`.
- **Data changes**: creates one `course_sessions` record, storing the course name, kind, duration and fixed capacity snapshot; creates one `operation_records` record with `result_id=course_sessions.id`.
- **Transaction**: after verifying identity, locks the coach, course template and room; resources of the same kind are in ascending ID order. After all locks are acquired, the UTC current instant is generated once, the enabled state, course duration and conflicts are re-checked, and then the session is created.

The validation that the start-end difference is a whole number of minutes is completed in the input pre-validation (a difference over 150 minutes or not a whole number of minutes raises `InvalidInputError`), and the second-level equality re-check with the template duration uses the duration read under the lock; the request ID is normalised before the database session starts, and when the commit outcome is unknown it is re-raised with `request_id` and `record_id`.

#### 13.2.3 Session Queries

```python
def get_session(self, session: Session, actor: Actor, session_id: int) -> SessionView: ...
def list_sessions(self, session: Session, actor: Actor, query: SessionQuery) -> Page[SessionView]: ...
def get_session_by_request(
    self, session: Session, actor: Actor, request_id: str,
) -> SessionView: ...
```

- A member can only directly browse `scheduled` sessions that have not yet started; the subsequent status of a booked session is queried through the booking interface.
- A coach can only view their own sessions; front desk and administrators can view all sessions.
- Out of the data scope and non-existence both raise `NotFoundError`; the list scope is applied before the SQL count and pagination.
- `SessionView.occupied_count` counts `reserved` and `checked_in`; `available_count` is only computed for `scheduled` sessions, otherwise it is 0.
- Lists are paginated stably by `starts_at ASC, id ASC`.

In `get_session` and `list_sessions`, the scope filters for members and coaches are applied in the service layer, and the repository list receives the `scope_coach_id` and `bookable_after` scope parameters; a `coach_id` query condition passed by a coach is overridden with their own ID, so the result is always their own schedule. `get_session_by_request` verifies the two kinds of operation records `create_session` and `cancel_session` and replays the result.

#### 13.2.4 `CourseService.complete_session`

```python
def complete_session(self, session: Session, actor: Actor, session_id: int) -> SessionView: ...
```

- **Permissions**: the coach of this session or an administrator.
- **Returns**: the `SessionView` after completion; when the session is already completed it returns the current View.
- **Exceptions**: a missing session or coach unauthorised access raises `NotFoundError`; `ends_at` not yet reached, an already cancelled session or remaining `reserved/checked_in` bookings raise `InvalidState`.
- **Data changes**: only changes `course_sessions.status` to `completed`.
- **Transaction**: locks the session, generates the current instant after locking, then checks the open bookings with a locking current read. The repository does not commit the transaction. When the session is already completed, the returned view's status and update time take the locked row and the occupied count takes the locking current read of the open bookings (`BookingRepository.count_open_for_session`), with related data from the transaction snapshot; on normal completion the occupied count takes the conclusion of the open-booking check under the lock, without reading back from the snapshot.

The open-booking check uses `BookingRepository.has_open_for_session` (counting `reserved` and `checked_in`); ending a session carries no request ID and is idempotent through the status re-check.

#### 13.2.5 `ReservationLogic.cancel_session` and `CourseService.cancel_session`

```python
# src/logic/reservation_logic.py
class ReservationLogic:
    def cancel_session(
        self, actor: Actor, session_id: int, request_id: str,
    ) -> SessionView: ...

# src/services/course_service.py
class CourseService:
    def cancel_session(
        self, session: Session, actor: Actor, session_id: int, request_id: str,
    ) -> SessionView: ...
```

- **Permissions**: administrator.
- **Returns**: the `SessionView` after cancellation; retrying the same request returns the current View.
- **Exceptions**: non-existence raises `NotFoundError`; a completed session, a repeated cancellation by a different request, or the current instant having reached `starts_at` raises `InvalidState`; the candidate set changing consecutively three times raises `ConflictError`; an unknown commit raises `OutcomeUnknownError`.
- **Data changes**: changes open bookings to `cancelled` and sets `closed_at`, releasing the corresponding package's `reserved_lessons` booking by booking; changes all `waiting` waitlist entries of the session to `closed` and creates in-site notifications; changes the session to `cancelled` and creates an operation record.
- **Entry integration**: cancelling a session does not delete existing `gym_entries`; an entry record keeps the legal fact at the time of registration. A booking that has not yet entered no longer provides special entry eligibility after cancellation.

`ReservationLogic.cancel_session` coordinates session cancellation and calls the course, booking, waitlist and notification domain services. Logic manages candidate reading, whole-transaction rollback and at most three re-openings; each service only handles domain reads and writes within the passed Session. The candidate set contains both open bookings and `waiting` waitlist entries, and a stable set and the required locks are acquired in the following order:

1. In a short read-only transaction, check the existing `request_id`; on a miss, read the session's `reserved` bookings and `waiting` waitlist entries, saving their primary keys, members, packages and statuses, and close the transaction.
2. Open a write transaction, lock the candidate members by `member_id ASC`, then lock the session.
3. After acquiring the session lock, the write transaction's first ordinary consistent read re-acquires the booking and waitlist sets; when the set changes, roll back the whole transaction and reopen from step 1, at most three times.
4. Once the set is stable, lock the packages by `lesson_package_id ASC`, then lock the bookings by `booking_id ASC`, and finally lock the waitlist records by waitlist `id ASC`.
5. After all locks are acquired, generate the same UTC current instant, and re-check the session status, the start boundary, the booking associations, statuses and the occupation to be released per package.
6. Batch-update the packages and bookings, change the still-`waiting` waitlist entries to `closed`, then update the session and write the operation record; finally insert a `waitlist_closed` notification for each closed record and commit.

When the candidates are empty it still locks the session and completes the cancellation. The domain services update their respective records at the same UTC instant and notifications are written last; Logic commits uniformly. When the result is unknown at the commit stage, the caller uses the original `request_id` to call `CourseLogic.get_session_by_request` to verify.

The "re-check session status" in step 5: after acquiring the session lock, first re-verify the operation records with a locking read, and when it hits the same request with a matching operation name, operator and payload digest, return the current View — a concurrent same-ID cancellation of an empty session does not go through a candidate-drift reopening, corresponding to "retrying the same request returns the current View" (see the design decisions). Both the pre-check and the concurrent replay of session cancellation likewise check the operation name, operator and payload digest, raising `ConflictError` without replaying if any differ. When the candidates include `waiting` waitlist entries, they are closed in the same transaction and `waitlist_closed` notifications are written. Logic's drift reopening is at most three times, a 1213 deadlock reopens independently once, and 1062 replay and an `OutcomeUnknownError` carrying `record_id` follow the conventions in this section. MySQL integration cases are in `tests/integration/test_course_cancellation.py`.

### 13.3 Bookings and Booking Cancellation

#### 13.3.1 `BookingService.book`

```python
def book(
    self, session: Session, actor: Actor, data: BookingInput, request_id: str,
) -> BookingView: ...
```

- **Permissions**: a member can only book for themselves; front desk and administrators can book on behalf; coaches cannot book on behalf of members.
- **Input**: the member, session, explicitly chosen package ID and a standard UUID request ID.
- **Returns**: a `BookingView` with status `reserved`; retrying the same request returns the current View of the original booking.
- **Exceptions**: a format error raises `InvalidInputError`; unauthorised access raises `PermissionDenied`; out of scope or a missing record raises `NotFoundError`; a session or entitlement status that does not allow it raises `InvalidState`; an existing booking for the same session or a request ID conflict raises `ConflictError`; a package not applicable to the session raises `LessonPackageNotEligible`; insufficient available credits raise `InsufficientLessonCredits`; a member time conflict raises `ScheduleConflict`; a full session raises `CapacityExceeded`.
- **Data changes**: `reserved_lessons += 1` on the package, creates `bookings`, creates `operation_records`.

Transaction steps:

1. Validate the input and role, and perform the idempotency verification by request ID first.
2. Parse the member, session and package IDs with non-locking reads; after entering the write transaction, lock in the global order `member -> course_session -> lesson_package`.
3. After locking, confirm that the member is enabled, the session is `scheduled`, and the package belongs to the member and is `active`.
4. After all business locks are acquired, generate the UTC current instant once; require `now < session.starts_at`.
5. Convert the session start instant into the store date, and check `valid_from <= session_date` and `valid_until is None or session_date < valid_until`.
6. Check the history of the same member and session with a locking current read; any status existing raises `ConflictError`.
7. Compute the session's `reserved/checked_in` count and the member's open bookings in the same time range with a locking current read; perform the capacity and time conflict checks separately.
8. Check `remaining_lessons - reserved_lessons >= 1`, update the occupation and create the booking and operation record.

The package validity period is judged only by the session start date, so a package effective in the future can book sessions within its validity period in advance; the gym card status and validity period do not take part in the booking eligibility check.

`book` follows the transaction steps in this section: the coach role raises `PermissionDenied` (a coach cannot book on behalf of a member); the duplicate check in step 6 covers historical bookings of any status with a locking read, and the capacity count and conflict scan in step 7 both use locking current reads. The idempotency pre-check, locked re-verification, 1062 replay and single 1213 deadlock retry are handled by `ReservationLogic`. The CLI entry is in the booking menu (members use their own profile, staff can book on behalf); MySQL integration cases are in `tests/integration/test_bookings.py`.

#### 13.3.2 Booking Queries

```python
def get_booking(self, session: Session, actor: Actor, booking_id: int) -> BookingView: ...
def get_booking_by_request(
    self, session: Session, actor: Actor, request_id: str,
) -> BookingView: ...
def list_bookings(
    self, session: Session, actor: Actor, query: BookingQuery,
) -> Page[BookingView]: ...
```

- A member can only view their own bookings; a coach can only view bookings of their own sessions; front desk and administrators can query all by conditions.
- Unauthorised detail access uniformly raises `NotFoundError`, without revealing whether the booking, package or member exists.
- `BookingQuery.lesson_package_id` remains limited to the member's own scope for members, and cannot be used to expand the scope by ID.
- Lists are paginated stably by the related session's `starts_at DESC, booking.id DESC`; an empty result returns `Page(items=[], total=0, ...)`.

Unauthorised access to details and verification by request ID uniformly raises `NotFoundError`; verification by request ID accepts the two kinds of operation records `book` and `cancel_booking` (12.7.1); the scope filter of the list is applied before the SQL count and pagination, with the total and the current page from the same snapshot. The CLI booking list does not ask members and coaches for a member ID (the service forces it to their own), and offers optional filters to front desk and administrators.

#### 13.3.3 `BookingService.cancel`

```python
def cancel(
    self, session: Session, actor: Actor, booking_id: int, request_id: str,
) -> BookingView: ...
```

- **Permissions**: a member can only cancel their own booking; front desk and administrators can cancel on behalf.
- **Returns**: a `BookingView` with status `cancelled`; retrying the same request returns the current View.
- **Exceptions**: non-existence or out of scope raises `NotFoundError`; a status other than `reserved`, the session start instant already reached, or the booking already used as a special entry entitlement raises `InvalidState`; a request ID conflict raises `ConflictError`.
- **Data changes**: `reserved_lessons -= 1` on the package, the booking changes to `cancelled` with `closed_at` set, and an operation record is created. After `ReservationLogic.cancel` commits the cancellation transaction, it attempts waitlist promotion in a separate transaction; a failed promotion writes a redacted log, and the waitlist check job retries it later.
- **Transaction**: first reads the locating keys, then locks in the order `member -> course_session -> lesson_package -> booking`; items of the same kind in ascending ID order. After locking, re-checks ownership, status, package association and the current instant, and uses a locking current read to check whether any `gym_entries.booking_id=booking_id` exists. Promotion is opened by `ReservationLogic` in a separate transaction and follows the global lock order of Section 12.4.2.

Once a member has registered entry through that booking, they can no longer cancel it, either themselves or through the front desk, so that someone cannot obtain entry eligibility first and then release the occupied lesson. Session cancellation by an administrator is not subject to this restriction, because it handles a cancellation on the venue side and keeps the entry audit records.

The permissions of `cancel` are tightened as listed in this section to the member themselves, the front desk and administrators (the coach role always raises `NotFoundError`, without revealing whether the record exists); the entry-fact check only uses the locking current read of `lock_by_booking`, and a hit raises `InvalidState`, while releasing the occupation uses the conditional update of `release_one` and re-checks the balance. The CLI entry first shows the booking, then asks for confirmation of cancellation, and prints the request ID and a verification hint before submitting; MySQL integration cases are in `tests/integration/test_bookings.py`.

### 13.4 Check-in, Session Consumption and No-show

#### 13.4.1 State Machine

```text
reserved --check_in/correct_attendance(present=True)--> checked_in
reserved --cancel/cancel_session---------------------> cancelled
reserved --mark_no_show------------------------------> no_show
checked_in --correct_attendance(present=False)--------> reserved
checked_in --complete---------------------------------> completed
```

- `completed`, `cancelled` and `no_show` are terminal states.
- `checked_in_at` is non-empty only for `checked_in/completed`.
- `closed_at` is non-empty only for terminal states.
- `complete` requires a check-in and that the session has already ended; `mark_no_show` requires no check-in and that the session has already ended.

#### 13.4.2 `AttendanceService.check_in`

```python
def check_in(self, session: Session, actor: Actor, booking_id: int) -> BookingView: ...
```

- **Permissions**: the member themselves, the coach of this session, the front desk, administrators.
- **Returns**: the `BookingView` with status `checked_in`; while the session is still `scheduled`, retrying after the session ends for an already checked-in booking also returns the current View and keeps the original check-in instant.
- **Exceptions**: the booking ID must be a valid positive integer, otherwise `InvalidInputError` is raised. A missing record or one outside the member's or coach's visible scope raises `NotFoundError`. A first check-in must satisfy `starts_at <= now < ends_at`; outside the window, a closed session or a terminal booking raises `InvalidState`.
- **Data changes**: changes `reserved` to `checked_in` and sets `checked_in_at=now`; does not change the package balance and does not create entry records.
- **Transaction**: `BookingRepository.find_lock_targets(booking_id)` returns `(member_id, session_id)` or `None` through an ordinary query. It locks in the order `member -> course_session -> booking` and re-checks status and ownership; a first check-in generates the current instant inside the lock and checks the session boundary. Both check-in and correction, while holding the session lock, read the IDs of `reserved/checked_in` bookings under a shared lock and count the current occupation, computing the remaining capacity from the locked session's capacity.

#### 13.4.3 `AttendanceService.correct_attendance`

```python
def correct_attendance(
    self, session: Session, actor: Actor, booking_id: int, present: bool,
) -> BookingView: ...
```

- **Permissions**: the coach of this session or an administrator.
- **Returns**: the corrected `BookingView`; when the target status equals the current status it returns the current View.
- **Exceptions**: an invalid booking ID or a non-boolean target status raises `InvalidInputError`. A missing booking or one outside the coach's visible scope raises `NotFoundError`, a role without correction permission raises `PermissionDenied`, and a time before the session starts, a closed session or a terminated booking raises `InvalidState`.
- **Data changes**: on `reserved -> checked_in` it sets the current instant, on `checked_in -> reserved` it clears `checked_in_at`; a late check-in after the session can only be performed by the coach of this session or an administrator through this method. A structured audit records the operator, booking, original status, target status, correction instant and original/new `checked_in_at`, without recording contact details or review text; it does not change entry or package records.
- **Transaction**: locks in the order `member -> course_session -> booking`; correction is only allowed before session consumption, no-show or cancellation.

After the correction transaction commits successfully, Logic fills the status and UTC instant into `AttendanceChange`, and records the booking ID as `result_id`. The same choice directly returns the current booking. When the unified log is not integrated or writing fails, the structured correction record is output to standard error; when `log_event` raises another exception, only a fixed failure message is output (operation name and exception type), without the structured record. Neither case changes the committed correction.

#### 13.4.4 `AttendanceService.complete`

```python
def complete(self, session: Session, actor: Actor, booking_id: int) -> ConsumptionView: ...
```

- **Permissions**: the coach of this session or an administrator.
- **Returns**: the newly created `ConsumptionView`; when the booking is already completed it obtains and returns the original consumption record with a locking current read.
- **Exceptions**: unauthorised access or non-existence is handled by scope; a booking that is not `checked_in`, a session that has not yet ended or an inconsistent package occupation raises `InvalidState`; an underlying unique-constraint error is converted, after verification, into a duplicate result or `StorageError`.
- **Data changes**: `remaining_lessons -= 1` and `reserved_lessons -= 1` on the package; creates a consumption record with a fixed `lessons_used=1`; the booking changes to `completed` with `closed_at=now`.
- **Transaction**: locks in the order `member -> course_session -> lesson_package -> booking`; generates the current instant after all locks are acquired; looks up the consumption record with a locking current read. Settling an already occupied lesson does not again require the package to still be within its validity period or `active`, but it must re-check the balance and occupation invariants.

#### 13.4.5 `AttendanceService.mark_no_show`

```python
def mark_no_show(self, session: Session, actor: Actor, booking_id: int) -> BookingView: ...
```

- **Permissions**: the coach of this session or an administrator.
- **Returns**: the `BookingView` with status `no_show`; when the booking is already a no-show it returns the current View.
- **Exceptions**: a first-time status that is not `reserved`, a session that has not yet ended or an inconsistent package occupation raises `InvalidState`.
- **Data changes**: only `reserved_lessons -= 1` on the package, while `remaining_lessons` is unchanged; the booking changes to `no_show` with `closed_at=now`.
- **Transaction**: locks in the order `member -> course_session -> lesson_package -> booking`, generates the current instant after locking and re-checks.

#### 13.4.6 Consumption Record Persistence

Session consumption changes the booking to `completed`, deducts the package balance and writes the unique settlement record within the same transaction. The record keeps the actual settlement operator; repeated consumption looks up the original record by booking and returns the `ConsumptionView`. The fields of `ConsumptionRecord` in `src/models/consumption.py` correspond to the table below item by item.

```sql
CREATE TABLE consumption_records (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    booking_id BIGINT NOT NULL,
    lesson_package_id BIGINT NOT NULL,
    lessons_used INT NOT NULL,
    completed_at DATETIME(6) NOT NULL,
    operator_id BIGINT NOT NULL,
    CONSTRAINT uq_consumption_booking UNIQUE (booking_id),
    CONSTRAINT fk_consumption_booking_package
        FOREIGN KEY (booking_id, lesson_package_id)
        REFERENCES bookings(id, lesson_package_id),
    CONSTRAINT fk_consumption_operator
        FOREIGN KEY (operator_id) REFERENCES accounts(id),
    CONSTRAINT ck_consumption_lessons CHECK (lessons_used = 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

The repository uses the already locked booking and package, and reads the original record with a locking current read; a miss returns `None`, and the service decides whether to create. `create` saves one lesson-deduction fact and returns a fixed View; a unique conflict is left to Logic to roll back and then verify the original result, and a database failure raises `StorageError`.

```python
# src/db/attendance_repo.py
class ConsumptionRepository:
    def get_by_booking(self, booking_id: int) -> ConsumptionView | None: ...
    def create(
        self, *, booking_id: int, lesson_package_id: int, lessons_used: int,
        completed_at: datetime, operator_id: int,
    ) -> ConsumptionView: ...
```

The CLI attendance menu offers "process consumption" and "mark no-show" to coaches and administrators. Package locking and balance updates are done through the `LessonPackageRepository` of 12.5.8: the package ID is obtained from an ordinary read of the booking, and after locking the booking it re-checks that the association is unchanged. On a booking-ID unique-constraint conflict, Logic rolls back and then verifies the original record in a new transaction (12.7.3); if the original record still cannot be obtained it raises `StorageError`.

### 13.5 Gym Access and Special Entry Entitlement from Bookings

Gym access is managed by a separate `AccessService`, whose public methods are `register_entry`, `get_today_entry` and `get_entry_by_request`.

#### 13.5.1 `AccessService.register_entry`

```python
def register_entry(
    self, session: Session, actor: Actor, data: EntryInput, request_id: str,
) -> EntryView: ...
```

- **Permissions**: front desk and administrators; members cannot write entry records themselves.
- **Input**: the member ID and a typed `DurationGymCardEntrySourceInput`, `VisitGymCardEntrySourceInput` or `BookingEntrySourceInput`; when persisted it is converted into a three-valued `source_kind` and exactly one source ID.
- **Returns**: the `EntryView` of the first registration; repeating the registration for the same request or the same member on the same business date returns the original record, with the entitlement source unchanged.
- **Exceptions**: an illegal source type raises `InvalidInputError`; a missing member or entitlement record, or a mismatched owner, raises `NotFoundError`; a failed card entitlement raises `GymCardNotEligible`; a failed booking entitlement raises `BookingEntryNotEligible`; a conflict between the request ID and the input raises `ConflictError`.
- **Data changes**: a first entry with a duration card or a booking only creates `gym_entries`; a first entry with a visit card also atomically deducts one credit. A repeated entry on the same day returns the first record without deducting again. Every newly processed successful request creates an operation record pointing to that entry record.

This section reuses the complete transaction, entitlement and lock-order contract of Section 12.3.7: lock the member first, then the duration-card root and child tables, the visit-card root and child tables, or the session and booking; then lock the day's `gym_entries` records or the unique-key range; after acquiring all business locks, re-check `operation_records` last. Duration cards are checked by date, visit cards by balance and deduct once only on the first successful entry of the day, and bookings by the session business date and status. Archived members are rejected for card sources; only booking sources that already existed before archiving and are still `reserved/checked_in` are allowed. When the record does not exist, the locked re-check and the locking read of the day's `gym_entries` leave gap locks in the unique-index gaps; on an empty table or a shared gap, concurrent registrations with different request IDs may wait on each other in a cycle, and MySQL rolls one of them back with 1213. The entry endpoint retries a 1213 once in a new transaction with the same request ID (the same as repairs and review creation).

#### 13.5.2 Querying Entries

```python
def get_today_entry(self, session: Session, actor: Actor, member_id: int) -> EntryView: ...
def get_entry_by_request(
    self, session: Session, actor: Actor, request_id: str,
) -> EntryView: ...
```

- Front desk and administrators can query; members themselves can query their own entry result for the day, but cannot obtain other members' information.
- When there is no record for the day it raises `NotFoundError`, not returning `None`.
- `get_entry_by_request` only allows verification by the original operator; a mismatched operation type raises `ConflictError`.

### 13.6 Body Measurement Authorisation

```python
@dataclass(frozen=True, kw_only=True)
class MeasurementInput:
    member_id: int
    measured_at: datetime
    height_cm: Decimal
    weight_kg: Decimal
    body_fat_pct: Decimal | None

@dataclass(frozen=True, kw_only=True)
class MeasurementView:
    id: int
    member_id: int
    coach_id: int
    measured_at: datetime
    created_at: datetime
    height_cm: Decimal
    weight_kg: Decimal
    body_fat_pct: Decimal | None

@dataclass(frozen=True, kw_only=True)
class MeasurementQuery:
    member_id: int
    window: DateWindow | None = None
    paging: PageRequest = field(default_factory=PageRequest)

@dataclass(frozen=True, kw_only=True)
class MeasurementComparison:
    before: MeasurementView
    after: MeasurementView
    height_delta_cm: Decimal
    weight_delta_kg: Decimal
    body_fat_delta_pct: Decimal | None
```

```python
# src/services/measurement_service.py
class MeasurementService:
    def record(self, session: Session, actor: Actor, data: MeasurementInput) -> MeasurementView: ...
    def get_measurement(
        self, session: Session, actor: Actor, measurement_id: int,
    ) -> MeasurementView: ...
    def list_measurements(
        self, session: Session, actor: Actor, query: MeasurementQuery,
    ) -> Page[MeasurementView]: ...
    def compare(
        self, session: Session, actor: Actor, before_id: int, after_id: int,
    ) -> MeasurementComparison: ...
```

`body_fat_pct=None` means body fat was not measured; the comparison result is non-empty only when both records have a non-empty body fat. Height ranges from 100.00 to 250.00 cm, weight from 30.00 to 150.00 kg, and body fat from 0.00 to 100.00%. Authorisation is based entirely on the booking relationship between the member and the current coach; packages and gym cards do not take part. Input, permission or time-order errors raise project exceptions, and a body measurement record cannot be modified or deleted once created.

#### 13.6.1 Write Permission

When a coach records a body measurement:

1. `MeasurementInput.member_id` specifies the member, and `coach_id` is taken from the trusted `Actor`.
2. The identity stage holds the current coach profile lock, and the business stage then locks the target member; after both are done, a trusted `created_at` is generated once.
3. Uses `BookingRepository.has_current_coaching_booking(coach_id, member_id, at)` to check that a related session has this coach, that the booking belongs to the member, and that `booked_at <= at < min(session.ends_at, booking.closed_at or session.ends_at)`.
4. Booking cancellation, session cancellation, no-show or completion all end the current write authorisation through `closed_at` or `session.ends_at`; terminal states only take part in computing the history read cut-off, and provide no new permission.
5. `measured_at` must carry a timezone and be no later than `created_at`; height, weight and body fat are validated against the existing ranges.

Without current authorisation it raises `PermissionDenied`; once a record is created it cannot be edited or deleted.

#### 13.6.2 History Read Permission

- Members can only read all of their own body measurements.
- Front desk and administrators cannot read personal details through the body measurement interface.
- A coach's visible cut-off instant is computed from their bookings with the member: for each booking take `min(session.ends_at, booking.closed_at or session.ends_at)`, then take the maximum over all bookings, and take the smaller of that and the query's `as_of`.
- Body measurements judge visibility by the immutable `created_at <= visible_until`, not by the back-fillable `measured_at`.
- Details, and the list's `total` and its data, and the two comparison records must all use the same `as_of` and the same SQL scope; if any record is invisible it raises `NotFoundError`.

Session cancellation, booking cancellation and no-show tighten the cut-off through `closed_at`; when an effective booking with the same coach is later established again, the new, later cut-off automatically restores a broader history range.

#### 13.6.3 Body Measurement Repository

```python
# src/db/measurement_repo.py
class MeasurementRepository:
    def __init__(self, session: Session) -> None: ...
    def get(
        self, measurement_id: int, *, scope_member_id: int | None,
        scope_coach_id: int | None, as_of: datetime,
    ) -> MeasurementView | None: ...
    def list(
        self, query: MeasurementQuery, *, scope_member_id: int | None,
        scope_coach_id: int | None, as_of: datetime,
    ) -> Page[MeasurementView]: ...
    def create(
        self, data: MeasurementInput, coach_id: int, *, created_at: datetime,
    ) -> MeasurementView: ...
```

A query must pass exactly one trusted identity scope: a member ID restricts ownership, and a coach ID restricts `created_at` through the booking scope. A member ID in the query conditions can only narrow the scope further. Lists are paginated stably by `measured_at DESC, id DESC`; when details do not exist or are invisible the Service converts the repository's `None` into `NotFoundError`. On creation it passes the `created_at` that the service generated under the member lock, and Logic is responsible for committing.

### 13.7 Reviews

```python
@dataclass(frozen=True, kw_only=True)
class ReviewInput:
    booking_id: int
    rating: int
    comment: str

@dataclass(frozen=True, kw_only=True)
class ReviewView:
    id: int
    booking_id: int
    member_id: int
    session_id: int
    coach_id: int
    rating: int
    comment: str
    created_at: datetime

@dataclass(frozen=True, kw_only=True)
class ReviewQuery:
    member_id: int | None = None
    coach_id: int | None = None
    paging: PageRequest = field(default_factory=PageRequest)
```

```python
# src/services/review_service.py
class ReviewService:
    def create_review(self, session: Session, actor: Actor, data: ReviewInput) -> ReviewView: ...
    def get_review(self, session: Session, actor: Actor, review_id: int) -> ReviewView: ...
    def list_reviews(
        self, session: Session, actor: Actor, query: ReviewQuery,
    ) -> Page[ReviewView]: ...
```

#### 13.7.1 Creating a Review

```python
def create_review(self, session: Session, actor: Actor, data: ReviewInput) -> ReviewView: ...
```

- **Permissions**: members themselves only.
- **Input**: the ID of the member's own booking, an integer rating from 1 to 5, and a comment of at most 1000 characters after stripping leading and trailing whitespace; an empty comment may be saved as an empty string.
- **Returns**: a `ReviewView`.
- **Exceptions**: a booking outside the member's own scope uniformly raises `NotFoundError`; a booking that is not `completed` raises `InvalidState`; a duplicate review raises `ConflictError`; an invalid field raises `InvalidInputError`.
- **Data changes**: one `reviews` row; does not change the booking, package or session.
- **Transaction**: `BookingRepository.lock` locks the booking by primary key, and after re-checking ownership and status, `ReviewRepository.has_for_booking` checks for a review with a locking current read. The database's `UNIQUE(booking_id)` handles concurrent deduplication. When creating a review, if booking locking or a repository operation encounters a MySQL deadlock error (1213), the use case retries once in a new session. When the commit outcome is unknown, the exception carries the review ID for verification. After a successful commit it emits an operation event containing the operator and review ID, and the log file is written by the unified log module. When the log call raises an exception, it attempts to output the operation name and exception type to the standard error stream, and still returns the committed review.

#### 13.7.2 Querying Reviews

- Members can only view their own reviews; coaches can only view ratings and comments where `course_sessions.coach_id=Actor.coach_id`; administrators can view all; the front desk calling detail or list raises `PermissionDenied`.
- A member or coach going beyond the object scope and a missing record uniformly raise `NotFoundError`. `ReviewQuery.member_id/coach_id` can only narrow the Actor's existing scope, not expand it.
- `ReviewRepository.get` filters by review ID and the member or coach scope specified by the service. `ReviewRepository.list` receives `ReviewQuery` and the same scope, computes `COUNT(*)` and the current page with consistent conditions in the same transaction, and returns `Page[ReviewView]` ordered by `created_at DESC, id DESC`.
- Anonymous business reports only aggregate ratings; comments do not enter reports, exports or ordinary logs. A review links the member, session and coach through the booking, without relying on package fields to explain course ownership.

### 13.8 Reports and Exports

#### 13.8.1 Types

`ReportService.membership_stats` returns three groups of metrics: members, gym cards and lesson packages:

```python
@dataclass(frozen=True, kw_only=True)
class MembershipStats:
    as_of: datetime
    business_date: date
    active_member_profiles: int
    archived_member_profiles: int
    valid_duration_gym_card_count: int
    usable_visit_gym_card_count: int
    members_with_gym_access: int
    future_duration_gym_cards: int
    expired_duration_gym_cards: int
    exhausted_visit_gym_cards: int
    void_gym_cards: int
    remaining_visit_entries: int
    active_lesson_package_count: int
    future_lesson_packages: int
    expired_lesson_packages: int
    void_lesson_packages: int
    exhausted_lesson_packages: int
    remaining_lessons: int
    available_lessons: int
    reserved_lessons: int

@dataclass(frozen=True, kw_only=True)
class SessionStatsView:
    session_id: int
    starts_at: datetime
    reserved_count: int
    checked_in_count: int
    completed_count: int
    no_show_count: int
    cancelled_count: int
    attendance_rate: Decimal | None

@dataclass(frozen=True, kw_only=True)
class PaymentQuery:
    window: DateWindow | None = None
    member_id: int | None = None
    method: PaymentMethod | None = None
    paging: PageRequest = field(default_factory=PageRequest)

@dataclass(frozen=True, kw_only=True)
class PaymentTotals:
    payment_count: int
    total_amount: Decimal

@dataclass(frozen=True, kw_only=True)
class RevenueBreakdownView:
    sale_kind: SaleKind
    payment_count: int
    total_amount: Decimal

@dataclass(frozen=True, kw_only=True)
class RevenueView:
    window: DateWindow
    total_payment_count: int
    total_amount: Decimal
    breakdowns: tuple[RevenueBreakdownView, ...]

@dataclass(frozen=True, kw_only=True)
class CoachStatsView:
    coach_id: int
    coach_name: str
    completed_sessions: int
    attended_members: int

@dataclass(frozen=True, kw_only=True)
class CsvExport:
    filename: str
    content: bytes
    row_count: int
```

`remaining_lessons` totals the book balance of non-void packages, and `reserved_lessons` totals the booking occupation within them; `available_lessons` only totals `remaining_lessons - reserved_lessons` of packages that are already effective on this business date, not yet expired and `status=active`. The package status classification order is `void -> future -> expired -> exhausted -> active`, `exhausted` requires `remaining_lessons=0`, and each package falls into exactly one class; a package without an expiry date does not enter expired.

Duration cards fall into valid, future or expired by business date; visit cards fall into usable or exhausted only by balance, and do not enter future/expired. `members_with_gym_access` is the deduplicated union of members with a valid duration card and members with a usable visit card. `remaining_visit_entries` totals the balance of non-void visit cards. `RevenueView.breakdowns` returns exactly two items in the fixed order `gym_card`, `lesson_package`; a class with no data returns a count of 0 and `Decimal("0.00")`, and the counts and amounts of the two classes sum respectively to the total count and total amount.

`PaymentView.member_name` is the profile name of the paying member, and `operator_name` is the operator's display name: if the operator account is linked to a member profile it takes the profile name, otherwise if it is linked to a coach it takes the coach name, otherwise it takes the account's username. Both names are obtained by joining at read time (except for the view returned after a `create` write, see 12.5.10), and are not snapshots taken at the time of payment; account rows, member profiles and coach profiles are never deleted, so the values always exist. `list_payments` returns payments in descending payment time, and payments at the same instant in descending ID.

#### 13.8.2 Service Methods

```python
# src/services/report_service.py
class ReportService:
    def get_payment(self, session: Session, actor: Actor, payment_id: int) -> PaymentView: ...
    def list_payments(
        self, session: Session, actor: Actor, query: PaymentQuery,
    ) -> Page[PaymentView]: ...
    def revenue(self, session: Session, actor: Actor, window: DateWindow) -> RevenueView: ...
    def membership_stats(self, session: Session, actor: Actor) -> MembershipStats: ...
    def session_stats(
        self, session: Session, actor: Actor, query: SessionQuery,
    ) -> Page[SessionStatsView]: ...
    def coach_stats(
        self, session: Session, actor: Actor, window: DateWindow, paging: PageRequest,
    ) -> Page[CoachStatsView]: ...
    def export_payments(
        self, session: Session, actor: Actor, query: PaymentQuery,
    ) -> CsvExport: ...
    def export_revenue(
        self, session: Session, actor: Actor, window: DateWindow,
    ) -> CsvExport: ...
    def export_memberships(
        self, session: Session, actor: Actor,
    ) -> CsvExport: ...
    def export_sessions(
        self, session: Session, actor: Actor, query: SessionQuery,
    ) -> CsvExport: ...
    def export_coaches(
        self, session: Session, actor: Actor, window: DateWindow,
    ) -> CsvExport: ...
```

- Payments link to sales orders through `Payment.sale_order_id`; `PaymentView` returns `sale_order_id` and `member_id`, and `member_name` and `operator_name` are obtained by joining at repository read time (except for the view returned after a `create` write, see 12.5.10); the value rules are in 13.8.1.
- Revenue statistics total each actual payment by `paid_at` and `[start, end)`, and classify by `Payment -> SaleOrder.kind`; when an order produces both a lesson package and a gift card at the same time, only the package payment is counted, and the gift card produces no extra revenue.
- `ReportLogic.membership_stats` manages one REPEATABLE READ read transaction; `ReportService` generates one UTC statistics instant `as_of` after identity verification, computes the store `business_date` from it, and aggregates the two entitlement tables separately. `export_memberships` reuses the current entitlement statistics flow and returns a CSV of this read snapshot.
- Session statistics are grouped by the booking's current status; only when the session has ended and there are no open bookings is the attendance rate computed as `completed / (completed + no_show)`, returning `None` when the denominator is 0.
- Coach statistics are computed by completed sessions and `completed` bookings; which package a personal training booking uses does not change the coach performance measure.
- Report details and list failures both raise unified business exceptions, not returning temporary dictionaries, bare lists or `None`.

All five export methods are for administrators only and all return `CsvExport`. Payment and session exports reuse the corresponding list filters, but the list page size is not an export limit; each export has `ReportLogic` create a REPEATABLE READ read transaction with a fixed `as_of` or query window. Payments, sessions and coaches are read in batches by primary-key cursor, and revenue and entitlements return bounded aggregate results. More than 10,000 rows raises `InvalidInputError`, and truncation is not allowed; no permission raises `PermissionDenied`; an encoding, snapshot or output resource failure raises `ResourceError`. With no data it still returns the fixed header and `row_count=0`. The `export_memberships` header matches the `MembershipStats` fields; all text columns prefix values starting with `= + - @` with a single quote to prevent CSV formula injection.

#### 13.8.3 Report Repository

The report repository reuses the caller's Session. Public business lists return `Page`, export-internal batches return fixed-type lists; revenue and entitlement queries return fixed statistics objects. Database failures are mapped to `StorageError`, which the export service converts to `ResourceError`.

```python
# src/db/report_repo.py
class ReportRepository:
    def __init__(self, session: Session) -> None: ...
    def revenue(self, window: DateWindow) -> RevenueView: ...
    def membership_stats(
        self, as_of: datetime, *, business_date: date,
    ) -> MembershipStats: ...
    def session_stats(
        self, query: SessionQuery, *, as_of: datetime,
    ) -> Page[SessionStatsView]: ...
    def coach_stats(
        self, window: DateWindow, paging: PageRequest,
    ) -> Page[CoachStatsView]: ...
    def session_stats_batch(
        self, query: SessionQuery, *, as_of: datetime, after_id: int = 0, limit: int = 500,
    ) -> list[SessionStatsView]: ...
    def coach_stats_batch(
        self, window: DateWindow, *, after_id: int = 0, limit: int = 500,
    ) -> list[CoachStatsView]: ...
```

Session batches keep all `SessionQuery` filters and are read in ascending session ID order; coach batches are read in ascending coach ID order. The service reads at most 500 rows per batch and reports an over-limit as soon as the 10,001st row is read. The `as_of` of the session list and exports is a timezone-aware UTC instant generated by the service and passed to the repository as a required parameter; all batches of one export use the same value. For example, if a session happens to end during the export, each batch still judges the attendance rate by this fixed instant. A query failure raises `StorageError`, which the export path converts to `ResourceError`; reads use the same transaction managed by Logic, and the session and identity lock are released at the end.

### 13.9 Permissions, Security and Privacy

#### 13.9.1 Permission Matrix

| Operation | Member | Coach | Front desk | Administrator |
|---|---|---|---|---|
| Browse bookable sessions | Allowed | Only own sessions | Allowed | Allowed |
| Create or cancel own booking | Allowed | Not allowed | Can book on behalf | Can book on behalf |
| Check-in | Own only | Own sessions only | Can act on behalf | Can act on behalf |
| Correct check-in, consumption, no-show | Not allowed | Own sessions only | Not allowed | Allowed |
| Register entry | Not allowed | Not allowed | Allowed | Allowed |
| View body measurement details | Own only | Authorised by booking | Not allowed | Not allowed |
| Create review | Own completed bookings only | Not allowed | Not allowed | Not allowed |
| View reviews | Own only | Own sessions only | Not allowed | All |
| Payments and entitlement reports | Not allowed | Not allowed | Payment details only | Allowed |

The service layer re-verifies the account's enabled status and role at the start of every public method. When a member or coach accesses details that are not theirs, it returns `NotFoundError`, preventing enumeration of bookings, packages, body measurements or reviews through consecutive IDs.

#### 13.9.2 Input and Logging

- All IDs are positive integers; the page number and page size have lower and upper bounds; `request_id` must be a canonical lowercase UUID.
- Times must carry a timezone and windows must satisfy `start < end`; they are immediately converted to UTC internally.
- The rating is limited to 1–5; the comment is limited to 1000 Unicode characters; names and query terms are stripped of leading and trailing whitespace and length-limited first.
- Logs record the operation name, operator ID, result ID, request ID, status changes and redacted exception types, but not passwords, full contact details, body measurement values, full review text or the full purchase form.
- Error messages do not contain raw SQL, connection strings, package balance snapshots or whether another person's record exists.

### 13.10 Performance Design

1. Session lists, booking lists, reviews, body measurements and reports all count, filter and paginate at the SQL layer, without loading all records first.
2. `SessionView` and `BookingView` are assembled through bounded JOINs or a single batch query; the N+1 pattern of querying the member, session and package again for each booking is prohibited.
3. Session cancellation reads the candidate set once, computes the release amount grouped by package, and uses batch reads and batch updates; no single-row queries are made in the loop.
4. Capacity and time-conflict queries for bookings cover only open statuses and use the existing composite indexes; the database still uses session and member row locks to serialise the judgement of the last place and of a member's time conflict.
5. Report exports reuse one read snapshot, are processed in batches by primary-key cursor up to 10,000 rows, and raise `InvalidInputError` beyond the limit instead of silently truncating.
6. The body measurement authorisation cut-off is computed by joining `bookings(member_id, status, session_id)` and `course_sessions(coach_id, starts_at, id)`; the visible cut-off and stable pagination are applied through `body_measurements(member_id, created_at, id)`.
7. The same-day gym access query hits `UNIQUE(member_id, business_date)`; the reverse lookup by booking source hits `UNIQUE(booking_id)`.

## 14. Equipment and Maintenance

### 14.1 Common Types

```python
@dataclass(frozen=True, kw_only=True)
class EquipmentInput:
    asset_code: str
    name: str
    location: str

@dataclass(frozen=True, kw_only=True)
class EquipmentUpdateInput:
    name: str
    location: str

@dataclass(frozen=True, kw_only=True)
class EquipmentView:
    id: int
    asset_code: str
    name: str
    location: str
    status: EquipmentStatus
    created_at: datetime
    updated_at: datetime

@dataclass(frozen=True, kw_only=True)
class EquipmentQuery:
    keyword: str = ""
    status: EquipmentStatus | None = None
    paging: PageRequest = field(default_factory=PageRequest)

@dataclass(frozen=True, kw_only=True)
class MaintenanceView:
    id: int
    equipment_id: int
    description: str
    reported_at: datetime
    resolved_at: datetime | None
    operator_id: int
    resolved_by: int | None
```

`resolved_at` and `resolved_by` being both empty means the maintenance is not complete, and being both non-empty means it is complete.

### 14.2 EquipmentService

```python
# src/services/equipment_service.py
class EquipmentService:
    def create_equipment(
        self, session: Session, actor: Actor, data: EquipmentInput,
    ) -> EquipmentView: ...
    def get_equipment(
        self, session: Session, actor: Actor, equipment_id: int,
    ) -> EquipmentView: ...
    def list_equipment(
        self, session: Session, actor: Actor, query: EquipmentQuery,
    ) -> Page[EquipmentView]: ...
    def update_equipment(
        self, session: Session, actor: Actor, equipment_id: int, data: EquipmentUpdateInput,
    ) -> EquipmentView: ...
    def report_fault(
        self, session: Session, actor: Actor, equipment_id: int, description: str, request_id: str,
    ) -> MaintenanceView: ...
    def get_fault_report_by_request(
        self, session: Session, actor: Actor, request_id: str,
    ) -> MaintenanceView: ...
    def finish_maintenance(
        self, session: Session, actor: Actor, maintenance_id: int,
    ) -> MaintenanceView: ...
    def retire_equipment(
        self, session: Session, actor: Actor, equipment_id: int,
    ) -> EquipmentView: ...
    def list_maintenance(
        self, session: Session, actor: Actor, equipment_id: int, paging: PageRequest,
    ) -> Page[MaintenanceView]: ...
```

Creating, modifying, finishing maintenance, retiring and viewing maintenance details are performed by administrators only. All signed-in roles can query equipment and submit fault reports. `asset_code` is 1 to 50 characters and case-sensitive; the name and location are 1 to 100 characters; the fault description is 1 to 1000 characters. The list `keyword` is at most 100 characters after stripping leading and trailing whitespace; exceeding it raises `InvalidInputError`.

Reporting a fault locks the equipment, requires its status to be `available` and that there is no unfinished maintenance, and then creates a maintenance record and changes the status to `maintenance` in the same transaction. The unfinished-maintenance check uses a locking current read: the ordinary read before the equipment row lock (the identity re-check reading associations) has already established the transaction snapshot, and an ordinary consistent read after taking the lock cannot see an unresolved record committed before the lock, so an ordinary read cannot be substituted. When that locking read misses, it leaves a gap lock in `maintenance_records`; after acquiring the equipment row lock, the locking re-check of `operation_records` likewise leaves a gap lock on the unique index; on an empty table or a shared gap, concurrent fault reports for different equipment may wait on each other in a cycle and MySQL rolls one of them back with 1213; the fault-report use case retries a 1213 once in a new session (the same as review creation). Finishing maintenance first resolves the equipment ID, then locks in the order equipment, maintenance record, fills the completion fields and changes the status to `available` in the same transaction. Retiring requires no unfinished maintenance and permanently changes the status to `retired`. A missing detail raises `NotFoundError`, a duplicate asset code or a duplicate unfinished maintenance raises `ConflictError`, and a status that does not allow the operation raises `InvalidState`.

Fault reports carry a request ID (`report_fault` in 12.7.1). After identity verification and input validation, an ordinary read pre-checks the operation record, and a hit replays the current view of the original maintenance record; on a miss it locks the equipment row, re-checks with a locking current read after acquiring the lock, and replays on a hit (a mismatched operator, operation name or payload digest raises `ConflictError`), without re-judging by the equipment state already changed by the winner, and the replay reads the maintenance record with a locking current read; only on a miss does it perform the status check and write the maintenance record and operation record; a concurrent insert with the same ID is rejected by the unique constraint, and the use-case layer retries once in a new transaction; a 1213 is still retried once in a new session. The verification entry `get_fault_report_by_request` is only queryable by the original operator or an administrator, returns the current view of the maintenance record, raises `NotFoundError` when there is no record or it is invisible to the current identity, and raises `ConflictError` when the ID corresponds to another operation.

This section is implemented by the 9 methods of `EquipmentService`, `EquipmentRepository` and `MaintenanceRepository` (including the unfinished-maintenance check `has_open` shared by fault reporting and retirement), the same-named entries of `EquipmentLogic` and the CLI equipment menu. Fault reports carry a request ID, are idempotent and support verification by request ID: the command-line fault report generates and prints the request ID after confirmation and before submission, and the equipment menu offers "verify a fault report by request ID". A fault report locks the equipment row and re-checks that there is no unfinished maintenance with a locking current read, and a 1213 deadlock is retried as in the previous paragraph; the re-check order inside the lock when finishing maintenance is retirement first, an idempotent return of an already-completed record second, and status and record consistency last, so a normal repeated completion returns the current record without writing again, while a completion request on a retired item still raises `InvalidState`. The equipment and maintenance tables are not listed in the global lock order of 12.4.2, and the internal order of this domain is the equipment row lock first and the maintenance record lock after. After an equipment profile update, it reads back with a locking read by primary key in the same transaction, and the read-back result is the current profile inside the row lock. MySQL integration cases are in `tests/integration/test_equipment.py` (including a negative case for the paired CHECK on the resolution fields and a double-commit case for concurrent fault reports on different equipment) and `tests/integration/test_equipment_request.py` (including a case for concurrent fault reports with the same ID).

### 14.3 Equipment and Body Measurement Statistics (Calculation Functions and Example)

Read-only statistics are computed by `src/services/statistics_service.py`, and the result types are defined in `src/models/statistics.py`. This is a group of calculation helper functions without command-line or web entries, for internal calculations and examples, called by example scripts and unit tests. The statistics functions receive already retrieved `EquipmentView`, `MaintenanceView` and `MeasurementView` items, do not open database connections and do not bypass the body measurement visibility scope. Before calling the body measurement statistics, the records must already have been retrieved by `MeasurementService` under the authorisation of the member themselves or a coach's booking.

```python
# src/services/statistics_service.py
def summarize_equipment(
    equipment: Iterable[EquipmentView],
    maintenance: Iterable[MaintenanceView] = (),
) -> EquipmentStatistics: ...

def summarize_measurements(
    measurements: Iterable[MeasurementView],
) -> MeasurementStatistics: ...
```

- `EquipmentStatistics` totals the counts and percentages of available, under-maintenance and retired equipment, and gives the total number of maintenance records, the number unfinished, the number resolved and the resolution rate. Percentages keep two decimal places and are computed with rounding half up (`ROUND_HALF_UP`), and are `None` when the denominator is zero; `by_location` is in ascending location text order and gives all four counts for each location.
- A maintenance record must point to equipment in the input, and the completion instant and completer must be both empty or both present. An inconsistent record type, duplicate ID, equipment status or maintenance field raises `InvalidInputError`.
- `MeasurementStatistics` totals, in ascending member ID order, the record count, the body fat record count and the change from the first measurement to the last. Within a member records are sorted ascending by `(measured_at, id)`; with only one record, the height, weight and body fat changes are all `None`; when either of the first and last body fat rates is empty, the body fat change is `None`.
- The body measurement input must be the complete set of records in the same authorisation scope and the same query snapshot, not just the first page of a paginated result; an inconsistent record type, duplicate body measurement ID or a measurement instant without a timezone raises `InvalidInputError`. With a large amount of data, the complete range should first be read within that snapshot by SQL aggregation or keyset pagination before displaying the result: keyset pagination does not locate by page-number offset but takes values by the body measurement query's sort keys (measurement instant, record ID) to locate the start of the next page, and these two keys never change after the record is created, so records inserted or deleted by other sessions during the read do not make already-read rows appear again, nor cause unread rows to be skipped.

The statistics examples can be run at the repository root with fixed demonstration data:

```bash
python -B -X utf8 -m examples.statistics_demo
```

The example does not connect to the database and does not read real member profiles. Before calling, obtain the authorised View records first.

Unit cases are in `tests/unit/test_equipment_measurement_statistics.py`, and the example is `examples/statistics_demo.py`.

## 15. Schema Version and Verification Contract

### 15.1 Schema Version

The target schema is v4: `sql/001_initial_schema.sql` creates 35 tables in foreign-key dependency order, including `notifications`, `waitlist_entries`, `course_tags` and `consumption_records`. `CURRENT_SCHEMA_VERSION`, `check_schema`, the database maintenance commands and the schema contract test all require version 4. Initialising an empty database runs the initial script and writes schema version 4 after creating the tables.

The schema script is modified in place without bumping the schema version and without migration scripts. When modifying CHECK values in place (for example, adding `report_fault` to the operation constraint of the operation record table), also register the new values in `REQUIRED_OPERATION_CHECK_VALUES` of `src/db/connection.py`: the schema check uses this to recognise a database built with an old script, refusing it in `check` and on normal startup with a prompt to reinitialise with a brand-new database.

`schema_versions` stores the current schema version:

```sql
CREATE TABLE schema_versions (
    version INT PRIMARY KEY,
    applied_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

Initialisation creates tables in foreign-key dependency order, writes one `version=4` row after passing the schema check. MySQL DDL implicitly commits; database commands record completed steps and the failure point as in Chapter 7.


### 15.2 Test Matrix

#### 15.2.1 Domain and Interface Contracts

| Scenario | Expected |
|---|---|
| `BookingInput` uses a package ID | Creating the booking and the View everywhere returns the same `lesson_package_id` |
| List with no data | Returns an empty `Page`, not a bare list or `None` |
| Detail missing or unauthorised | Raises `NotFoundError` |
| Package without an expiry date | The validity check only examines `valid_from` |
| Package effective in the future but the session is within its validity period | Booking in advance is allowed |
| Gym card valid, package exhausted | Can enter the gym, cannot book |
| Package has credits, no gym card | Can book; entry only on the lesson business date through the booking |
| Package does not belong to the member or the date does not apply | `LessonPackageNotEligible`, or `NotFoundError` under the hidden-existence rule |

#### 15.2.2 Bookings and Balances

| Scenario | Expected |
|---|---|
| Two people concurrently book the last place of a personal training session | One succeeds, the other gets `CapacityExceeded` |
| The same member concurrently books overlapping sessions | At most one succeeds, the other gets `ScheduleConflict` |
| Concurrent booking of the last lesson from the same package | At most one succeeds, and the balance is not negative |
| The same member books the same session again after cancelling | `ConflictError`, and the historical unique record is unchanged |
| Using another member's package ID | `NotFoundError`, with no balance change |
| Successful booking | `reserved_lessons + 1`, `remaining_lessons` unchanged |
| Cancelling a booking | `reserved_lessons - 1`, with the status and `closed_at` correct |
| Cancelling after entering the gym through the booking | `InvalidState`, and the booking occupation is not released |
| Retrying with the same `request_id` and the same input | Returns the same booking |
| Same `request_id` with different input | `ConflictError` |

#### 15.2.3 Session Cancellation

| Scenario | Expected |
|---|---|
| Cancelling with no bookings | The session is cancelled directly |
| Bookings across multiple packages and members | All bookings are cancelled, and each package is released by its actual count |
| A new booking committed after the candidates are read | The snapshot changes, the whole transaction is rolled back and reopened |
| `starts_at` crossed while waiting for a lock | `InvalidState`, with no operation record |
| A booking was previously used for entry | The session can still be cancelled by an administrator, and the entry records are kept |
| Candidates keep changing or the release fails | `ConflictError` or the original exception, with the session, bookings and packages fully rolled back |

#### 15.2.4 Check-in, Session Consumption and No-show

| Scenario | Expected |
|---|---|
| First check-in before the session starts | `InvalidState` |
| Reaching `ends_at` or the first check-in after the session ends | `InvalidState` |
| Late check-in by the session's coach or an administrator after the session | Correction succeeds and writes a structured audit |
| Repeated check-in while the session is still `scheduled` (including after the session) | Returns the current booking and keeps the original check-in time |
| A coach correcting a booking of another coach's session, or a missing booking | Both raise `NotFoundError` |
| Correcting a check-in to absent | Returns to `reserved` and clears `checked_in_at` |
| Consumption before the session ends | `InvalidState` |
| Two concurrent consumptions of the same booking | Only one consumption record is created and only one lesson is deducted |
| Concurrent consumption of two bookings from the same package | The two deductions are serialised, with no lost update |
| Completing a booking | remaining and reserved each decrease by 1 |
| No-show | Only reserved decreases, remaining is unchanged |
| Correcting the check-in of a terminal booking | `InvalidState` |

#### 15.2.5 Gym Access

| Scenario | Expected |
|---|---|
| Entry with a valid duration card | Records the `duration_gym_card` source without deducting a count |
| Visit card sale | `remaining_entries=total_entries` with no start or end dates |
| First entry of the day with a visit card | Records the `visit_gym_card` source and atomically deducts 1 |
| Repeated entry with the same visit card on the same day | Returns the first record without deducting again |
| Concurrent entry on the last visit-card credit | Only deducted once, the balance is not negative, and the concurrent request returns the same same-day record |
| Duration card not yet effective, expired or void, or visit-card balance exhausted | `GymCardNotEligible` |
| Entry with a valid booking for the day | Records the `booking` source |
| `archived` member using a card source | `InvalidState` |
| `archived` member using an open booking that existed before archiving | Entry from the booking source is allowed |
| Booking date mismatch, cancelled or no-show | `BookingEntryNotEligible` |
| Booking cancellation or session cancellation committed first, and the entry then acquires the row lock | `BookingEntryNotEligible`, with no entry record |
| Concurrent double registration for the same member on the same day | Only one record, and the same first result is returned |
| Illegal source type or a source belonging to someone else | `InvalidInputError` or `NotFoundError` |

#### 15.2.6 Body Measurements, Reviews and Reports

| Scenario | Expected |
|---|---|
| A coach with a current effective booking records a body measurement | Succeeds, with coach_id from the Actor |
| Recording after the booking is cancelled | `PermissionDenied` |
| Back-filling measured_at into the authorisation period with created_at already past | Invisible to the coach |
| A member reviews their own completed booking | Succeeds |
| Concurrent duplicate reviews | One succeeds, the other gets `ConflictError` |
| A member queries another's review, or a coach queries reviews of another coach's sessions | `NotFoundError`, and the paging total excludes unauthorised records |
| A coach queries reviews of their own sessions, an administrator queries all | Returned by role scope; a front desk query raises `PermissionDenied` |
| One purchase producing a package and a gift card | Revenue counts only one payment, and entitlement statistics count each separately |
| No data in any revenue class | `breakdowns` still returns the two zero-value classes `gym_card` and `lesson_package` |
| No report data or statistics packages | Zero-value types are stable, available and reserved are separate columns, and the classes are mutually exclusive |
| The five exports | Administrators only; the same snapshot; an error above 10,000 rows; text formula prefixes escaped |

#### 15.2.7 SQL and Security

| Scenario | Expected |
|---|---|
| The booking's package does not belong to the member | Rejected by the composite foreign key |
| The consumption record's package is inconsistent with the booking | Rejected by the composite foreign key |
| More than one or none of the three entry sources has a value | Rejected by the three-way XOR CHECK |
| Two entries for the same member on the same day | Rejected by the unique constraint |
| Package balance out of range | Rejected by CHECK |
| A GiftRule referencing a visit-card product | Rejected by the service check or by the duration-product foreign key |
| Session duration with extra seconds or microseconds | Rejected by the exact-microsecond CHECK |
| v4 visit-card product and entitlement fields | `total_entries/remaining_entries` are non-negative integers, and there are no duration-card date fields |
| Booking authorisation index contract | `(member_id, status, session_id)` exists with the same column order |
| v4 initial schema contract | All fields, nullability, foreign keys, check constraints and indexes checked against the initial script |
| SQL special characters or CSV formula prefixes | Bound as parameters and treated as text, and formula injection escaped in exports |
| Package balance while on the waitlist | Neither joining nor leaving the queue changes `reserved_lessons` |
| Waitlist entry entitlement becomes invalid | The head changes to `closed` and a notification is written, and the next one is promoted in a new transaction |
| Successful promotion | The `booking`, the session occupation, the waitlist `promoted` status and the notification commit or roll back in the same transaction |
| Two promotion jobs competing for one free place | At most one waitlist entry is promoted, and the package occupation does not exceed the balance |
| Process exits after cancellation but before promotion | A later reconcile finds the free place and the waitlist entry and completes the promotion |
| Waitlist entries exist when a session is cancelled | The session, open bookings, package occupation, waitlist closure and closure notifications commit consistently |
| A member reads another's waitlist entry or notification | `NotFoundError`, and the paging total does not leak unauthorised records |
| A coach queries the waitlist of their own sessions | Returns only the waitlist count, not member identities or package information |
| Concurrent marking of a notification as read | The result stays idempotent and the unread count is not negative |
| The notification's session association is deleted | The notification is kept and `session_id` is set to null |
| Illegal tag format or duplicate values | Rejected by the SQL format CHECK or unique constraint |
| Concurrent reads and replacement of the recommendation snapshot | Each reader sees either the complete old snapshot or the complete new snapshot |
| Recommendation data unavailable | The recommendation entry returns an empty `Page`, and other operations such as booking remain usable |
| A running task exists when the Worker shuts down | Stop accepting new cycles first, then wait for tasks; on timeout, do not release the engine still in use |

## 16. Waitlists, Notifications and Course Recommendations

Waitlist promotion, in-site notifications, course recommendations and periodic tasks use `Actor`, `View`, `Page[T]`, parameter binding and Logic-managed transactions. The database schema version is v4.

### 16.1 Service and Data Boundaries

| Service | Responsibility | Data access |
|---|---|---|
| Notification service (`notification_service`) | Members view and mark in-site notifications; internal writes are invoked by business transactions | `notification_repo` |
| Waitlist service (`waitlist_service`) | Join, leave and query the waitlist; promote the eligible queue head | `waitlist_repo`, booking and package Repository |
| Recommendation service (`recommendation_service`) | Manage course tags and generate course recommendations | `recommendation_repo`, course and booking Repository |
| Background tasks (`src/tasks/worker.py`) | Refresh the recommendation snapshot and reconcile waitlist state | Calls `RecommendationLogic.refresh_snapshot` and `ReservationLogic.reconcile_waitlists` |

In the implementation, `App` assembles the notification, waitlist and recommendation domain services and their Logic, and then hands the system Logic entry points to the Worker. Each background use case has Logic create and close an independent Session; user entries re-verify identity first, and system entries obtain the right to call through the application's internal assembly. Recommendation business data uses ordinary consistent reads, and waitlist and notification writes have transactions managed uniformly by Logic.

Cross-domain internal methods are called by the assembled Logic and are declared separately from user use cases. They use the same Session, locked resources and UTC operation instant passed in by Logic; user routes connect to the entries of Section 4.5.

- `BookingService.reserve_for_waitlist(session, data, booked_at)` receives the member, session and package and returns a `BookingView`. Logic has already acquired all resource locks in the global order and verified the queue head; the service reuses the ordinary booking's rules for member status, session, package, booking history, capacity and time-slot eligibility, creates the booking and increases the session occupation. Duplicate handling of system promotions is verified through the waitlist status and the `booking_id` association.
- `BookingService.cancel_for_session(session, booking_id, closed_at)` returns a `BookingView`. Logic has already obtained a stable candidate set and all locks; the service changes the open booking to `cancelled` and releases the package occupation, and on duplicate handling of an already-cancelled record it reads back with a locking current read and returns the current result, while a completed or no-show record raises `InvalidState`.
- `WaitlistService.has_waiting_for_member_session` re-checks the mutual-exclusion condition with a locking current read; the member, session, package and booking locks are already held before the call, and it returns a fixed boolean.
- `NotificationService.create_waitlist_notification` receives the member, session, fixed notification kind and operation instant and returns a `NotificationView`. The service generates fixed, safe titles and bodies and calls the notification repository to write; it shares the transaction with the waitlist status change that triggers the notification. A wrong member or session raises `NotFoundError`, and an illegal kind or time raises `InvalidInputError`.

When the above write methods fail, they propagate the corresponding exceptions of Chapters 13 and 16 and Logic rolls back; SQL failures are mapped to `StorageError`. The user identity and role checks are done by the corresponding user use cases, and the right to call on behalf of the system is granted by the App's internal assembly.

### 16.2 In-site Notifications

#### 16.2.1 Common Types and Interfaces

```python
@dataclass(frozen=True, kw_only=True)
class NotificationQuery:
    unread_only: bool = False
    paging: PageRequest = field(default_factory=PageRequest)

@dataclass(frozen=True, kw_only=True)
class NotificationView:
    id: int
    member_id: int
    session_id: int | None
    kind: NotificationKind
    title: str
    body: str
    created_at: datetime
    read_at: datetime | None

@dataclass(frozen=True, kw_only=True)
class NotificationReadResultView:
    member_id: int
    updated_count: int
    read_at: datetime

# src/services/notification_service.py
class NotificationService:
    def list_notifications(
        self, session: Session, actor: Actor, query: NotificationQuery,
    ) -> Page[NotificationView]: ...
    def mark_read(
        self, session: Session, actor: Actor, notification_id: int,
    ) -> NotificationView: ...
    def mark_all_read(
        self, session: Session, actor: Actor,
    ) -> NotificationReadResultView: ...

    def create_waitlist_notification(
        self, session: Session, member_id: int, session_id: int,
        kind: NotificationKind, created_at: datetime,
    ) -> NotificationView: ...
```

Members can only query and mark their own notifications. Other roles cannot read notification bodies. Unauthorised access to details is handled as `NotFoundError`; calling a write interface as a non-member raises `PermissionDenied`. Lists are paginated stably by `created_at DESC, id DESC`, and an empty list returns an empty `Page`. Repeatedly marking as read returns the current `NotificationView`; batch marking with no unread records returns `updated_count=0`. The read instant is the caller's current UTC instant and is not earlier than the notification's creation instant: when the clocks of the writer's and reader's machines differ, `ck_notifications_read_time` in 16.2.2 still holds.

Notifications are written inside the waitlist business transaction, and no UI-facing creation method is provided. When a promotion succeeds, a waitlist entry closes because of an eligibility or time-slot conflict, or a session cancellation closes the queue, the notification and the corresponding status change commit in the same transaction. A member leaving the waitlist voluntarily does not send a notification. Notifications are kept permanently; no expiry cleanup task is set. A notification body contains only the session and the operation result, not full contact details, passwords or body measurement details; the session start instant in the body is generated in the store timezone (configuration item `timezone_name`) and shown to the minute.

Marking as read first locks the current member, then locks the unread rows in ascending `notifications.id` order; marking a single one locks only the target notification. New notification inserts come after the corresponding business records and operation records. Notifications, like sales orders, do not become prerequisite resources for other transactions' supplementary locks when a new row is inserted.

#### 16.2.2 `notifications` Table

```sql
CREATE TABLE notifications (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    member_id BIGINT NOT NULL,
    session_id BIGINT NULL,
    kind VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    title VARCHAR(100) NOT NULL,
    body VARCHAR(500) NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    read_at DATETIME(6) NULL,
    CONSTRAINT fk_notifications_member
        FOREIGN KEY (member_id) REFERENCES members(id),
    CONSTRAINT fk_notifications_session
        FOREIGN KEY (session_id) REFERENCES course_sessions(id)
        ON DELETE SET NULL,
    CONSTRAINT ck_notifications_kind
        CHECK (kind IN ('waitlist_promoted', 'waitlist_closed')),
    CONSTRAINT ck_notifications_title
        CHECK (CHAR_LENGTH(TRIM(title)) BETWEEN 1 AND 100),
    CONSTRAINT ck_notifications_body
        CHECK (CHAR_LENGTH(TRIM(body)) BETWEEN 1 AND 500),
    CONSTRAINT ck_notifications_read_time
        CHECK (read_at IS NULL OR read_at >= created_at),
    KEY ix_notification_member_unread (member_id, read_at, id),
    KEY ix_notification_session (session_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

The member profile keeps a foreign-key restriction, and deleting a session only clears `session_id`, so notification history is kept. `kind` is a fixed value set; adding a notification category requires updating the type, the SQL check and the consumers together.

### 16.3 Waitlist Queue and Automatic Promotion

#### 16.3.1 Common Types and Interfaces

```python
@dataclass(frozen=True, kw_only=True)
class WaitlistInput:
    member_id: int
    session_id: int
    lesson_package_id: int

@dataclass(frozen=True, kw_only=True)
class WaitlistQuery:
    member_id: int | None = None
    session_id: int | None = None
    status: WaitlistStatus | None = None
    paging: PageRequest = field(default_factory=PageRequest)

@dataclass(frozen=True, kw_only=True)
class WaitlistView:
    id: int
    member_id: int
    session_id: int
    lesson_package_id: int
    status: WaitlistStatus
    booking_id: int | None
    joined_at: datetime
    closed_at: datetime | None
    queue_position: int | None

@dataclass(frozen=True, kw_only=True)
class WaitlistSummaryView:
    session_id: int
    waiting_count: int

# src/services/waitlist_service.py
class WaitlistService:
    def join_waitlist(
        self, session: Session, actor: Actor, data: WaitlistInput, request_id: str,
    ) -> WaitlistView: ...
    def leave_waitlist(
        self, session: Session, actor: Actor, waitlist_id: int,
    ) -> WaitlistView: ...
    def get_waitlist(
        self, session: Session, actor: Actor, waitlist_id: int,
    ) -> WaitlistView: ...
    def get_waitlist_by_request(
        self, session: Session, actor: Actor, request_id: str,
    ) -> WaitlistView: ...
    def list_waitlist(
        self, session: Session, actor: Actor, query: WaitlistQuery,
    ) -> Page[WaitlistView]: ...
    def get_waitlist_summary(
        self, session: Session, actor: Actor, session_id: int,
    ) -> WaitlistSummaryView: ...
    def has_waiting_for_member_session(
        self, session: Session, member_id: int, session_id: int,
    ) -> bool: ...
    def list_reconciliation_session_ids(
        self, session: Session, as_of: datetime,
    ) -> tuple[int, ...]: ...
    def list_waiting_for_session(
        self, session: Session, session_id: int,
    ) -> tuple[WaitlistView, ...]: ...
    def lock_waitlist_entry(
        self, session: Session, waitlist_id: int,
    ) -> WaitlistView: ...
    def promote_waitlist(
        self, session: Session, waitlist_id: int, booking_id: int, closed_at: datetime,
    ) -> WaitlistView: ...
    def close_waitlist(
        self, session: Session, waitlist_id: int, closed_at: datetime,
    ) -> WaitlistView: ...
```

`queue_position` has a value only for `waiting` records, computed from 1 in the same session's `(joined_at, id)` order. Unauthorised access to details raises `NotFoundError`. Members can only join, leave and query their own records; front desk and administrators can act on behalf and view the full queue; coaches can only query the `WaitlistSummaryView` of their own sessions, without reading member identities or package information.

`get_waitlist_by_request` only allows the original operator to verify a `join_waitlist` request and returns the current `WaitlistView` of the corresponding record; a mismatched operation type raises `ConflictError`, and a missing or invisible record raises `NotFoundError`. The original operator is also judged by the current visible scope of details: after an administrator rebinds the account to another member profile, they can no longer see the original member profile's waitlist entry by the original request ID. The query only reads the waitlist entry and its operation record.

System waitlist processing uses separate methods and does not receive a user `Actor`. `list_reconciliation_session_ids` returns, by a fixed `as_of`, the session IDs that need processing; `list_waiting_for_session` returns the candidates by `(joined_at, id)`. After Logic acquires the member, session, package and booking locks in the global order, it calls `lock_waitlist_entry` to re-check the waitlist status. On a successful promotion it calls `promote_waitlist`, and on invalidation or session closure it calls `close_waitlist`; both status writes are done in Logic's current transaction, a non-`waiting` status raises `ConflictError`, and a missing record raises `NotFoundError`.

#### 16.3.2 Joining and Leaving

Joining the waitlist requires the session to be in the `scheduled` state and not yet started and that the booking capacity is full. When the session still has places it raises `SessionNotFull` — a subclass of `InvalidState`, with unchanged prompt wording; the Web layer returns it as 409 with `errorType` of `SessionNotFull`, and the caller recognises this case by it and books directly instead. A member or a staff member acting on their behalf must explicitly choose the member and the lesson package to be used for promotion. The service validates the member's and package's ownership, the member status, the package's `active` status, the session's date eligibility, at least one available lesson, that there is no effective booking for the same session, and that there is no time slot overlapping with other confirmed bookings. Confirmed booking statuses are uniformly `reserved` and `checked_in`; overlapping intervals are judged by `[starts_at, ends_at)`. When any validation fails, no waitlist record is written.

The waitlist does not increase `reserved_lessons` while waiting. `join_waitlist` is idempotent with a standard UUID `request_id`, and `operation_records.operation` is `join_waitlist` with `result_id` pointing to the waitlist record. Retrying with the same request ID returns the record's current View. Before replay it is likewise judged by the current visible scope of details, and when the original operator can no longer see this waitlist entry it raises `NotFoundError`. When submitting again with a different request ID, Logic coordinates `WaitlistService` after acquiring the member and session locks; an existing `waiting` record for the same member and session raises `ConflictError` without creating a second active waitlist entry. An effective booking (`reserved/checked_in`) and a `waiting` waitlist entry are mutually exclusive; after promotion the entry keeps its `promoted` history and is linked to the formal booking. A `cancelled` waitlist entry allows the same member to join the same session again, with each join being a new record; a `closed` entry does not, and Logic raises `InvalidState` when it finds a `closed` record for the same member and session after acquiring the session lock. Historical bookings cannot be booked again.

`leave_waitlist` only changes `waiting` to `cancelled` with `closed_at` set, and repeated leaving returns the current View. A record that is already `promoted` raises `InvalidState`, and the member releases the lesson through the ordinary booking cancellation flow. `cancelled` and `closed` records stay terminal.

After a booking returns `CapacityExceeded`, the CLI may prompt the user to join the waitlist; after confirmation it calls `join_waitlist` separately, and the two steps do not share a transaction.

#### 16.3.3 State and Promotion Transaction

```text
waiting --automatic promotion succeeds--> promoted (linked to the formal booking)
waiting --member leaves-----------------> cancelled
waiting --session cancelled/starts------> closed
waiting --eligibility lost/conflict-----> closed
promoted / cancelled / closed are terminal states
```

`ReservationLogic.cancel` commits the cancellation transaction first, then opens a separate transaction and calls the waitlist and booking domain services to attempt promotion. After the cancellation transaction completes, the promotion use case reads the FIFO queue head as the locating candidate and locks in the global order of member, session, package, booking and waitlist record. Inside the lock it re-checks that the waitlist entry is still the queue head, that the session has not yet started and has a free place, that the package and member still meet the booking conditions, that the member has no booking for the same session, and reuses the booking's confirmed time-conflict judgement.

On a successful promotion, it creates a `reserved` booking, increases the package's `reserved_lessons`, changes the waitlist entry to `promoted` and fills in `booking_id`, and finally creates a `waitlist_promoted` notification, all in the same transaction. If any step fails, the whole promotion transaction rolls back. System-generated bookings do not write `operation_records`; transaction retries stay idempotent through the session lock, the capacity re-check and the `waiting → promoted` status change.

When the member at the head of the queue no longer meets the eligibility, or conflicts with another confirmed booking, the waitlist service changes that record to `closed`, and Logic calls the notification service to write a `waitlist_closed` notification and commits. To try the next one, Logic opens a new transaction and starts from the member lock. Processing continues until one person is promoted, the queue is empty, the session is no longer bookable, or the re-check finds no free place; each completed transaction keeps its own result. The Worker checks the stop signal between tasks, and a running callback exits after finishing its current batch. Ordinary bookings take precedence over the waitlist: when a session has a `waiting` queue, an ordinary booking is still accepted and takes the free place, which is not reserved for waitlist entries.

Cancellation and promotion use two transactions, and there is a free-place window between the two commits; a free place in the window may be taken by an ordinary booking first, and the promotion transaction re-checks capacity inside the session lock and makes no writes when there is no free place, leaving the waitlist entry `waiting`. The free-place reconciliation task makes up for promotions missed by a process interruption. `cancel` still returns a `BookingView`; the front desk checks the waitlist list to confirm the promotion result, and the member learns of the promotion through an in-site notification.

#### 16.3.4 `waitlist_entries` Table

```sql
CREATE TABLE waitlist_entries (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    member_id BIGINT NOT NULL,
    session_id BIGINT NOT NULL,
    lesson_package_id BIGINT NOT NULL,
    status VARCHAR(16) NOT NULL,
    booking_id BIGINT NULL,
    joined_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    closed_at DATETIME(6) NULL,
    CONSTRAINT uq_waitlist_booking UNIQUE (booking_id),
    CONSTRAINT fk_waitlist_member
        FOREIGN KEY (member_id) REFERENCES members(id),
    CONSTRAINT fk_waitlist_session
        FOREIGN KEY (session_id) REFERENCES course_sessions(id),
    CONSTRAINT fk_waitlist_package_owner
        FOREIGN KEY (lesson_package_id, member_id)
        REFERENCES lesson_packages(id, member_id),
    CONSTRAINT fk_waitlist_booking_owner
        FOREIGN KEY (booking_id, member_id)
        REFERENCES bookings(id, member_id),
    CONSTRAINT ck_waitlist_status
        CHECK (status IN ('waiting', 'promoted', 'cancelled', 'closed')),
    CONSTRAINT ck_waitlist_state
        CHECK (
            (status = 'waiting' AND closed_at IS NULL AND booking_id IS NULL)
            OR (status = 'promoted' AND closed_at IS NOT NULL AND booking_id IS NOT NULL)
            OR (status IN ('cancelled', 'closed')
                AND closed_at IS NOT NULL AND booking_id IS NULL)
        ),
    KEY ix_waitlist_session_queue (session_id, status, joined_at, id),
    KEY ix_waitlist_member_status (member_id, status, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

The composite foreign keys guarantee that the package and the promoted booking both belong to the same member; `UNIQUE(booking_id)` guarantees that one booking is generated by at most one waitlist record. Waitlist records are kept as history, and the re-join rules are in 16.3.2.

#### 16.3.5 Waitlist History and Free-Place Allocation Rules

| Rule | Convention |
|---|---|
| Waitlist history and re-joining | `promoted`, `cancelled` and `closed` are all terminal; records are kept as history and are neither deleted nor reused. A `cancelled` member can join the same session again, with each join being a new record; a `closed` member cannot join the same session again. The only unique constraint is `UNIQUE(booking_id)`, and at most one `waiting` entry per member and session is checked by Logic inside the session lock. |
| Free-place allocation | When a session has a `waiting` queue, ordinary bookings take precedence: an ordinary booking takes the free place as usual, and the free place is not reserved for waitlist entries. When the free place is taken by an ordinary booking between the cancellation commit and the promotion commit, the promotion makes no writes, the waitlist entry stays `waiting` and waits for the next free place. |

### 16.4 Course Recommendations

#### 16.4.1 Common Types and Interfaces

```python
@dataclass(frozen=True, kw_only=True)
class CourseTagInput:
    course_id: int
    tag: str

@dataclass(frozen=True, kw_only=True)
class CourseTagView:
    course_id: int
    tag: str
    created_at: datetime

@dataclass(frozen=True, kw_only=True)
class CourseTagRemovalView:
    course_id: int
    tag: str
    removed: bool

@dataclass(frozen=True, kw_only=True)
class RecommendationQuery:
    member_id: int
    top_n: int = 3

@dataclass(frozen=True, kw_only=True)
class RecommendedCourseView:
    course_id: int
    course_name: str
    score: float
    reason: str
    upcoming_sessions: tuple[SessionView, ...]

# src/services/recommendation_service.py
class RecommendationService:
    def add_course_tag(
        self, session: Session, actor: Actor, data: CourseTagInput,
    ) -> CourseTagView: ...
    def remove_course_tag(
        self, session: Session, actor: Actor, course_id: int, tag: str,
    ) -> CourseTagRemovalView: ...
    def list_course_tags(
        self, session: Session, actor: Actor, course_id: int, paging: PageRequest,
    ) -> Page[CourseTagView]: ...
    def recommend_courses(
        self, session: Session, actor: Actor, query: RecommendationQuery,
    ) -> Page[RecommendedCourseView]: ...
```

Only administrators maintain tags. Members can only query recommendations for themselves; front desk and administrators can specify a member to query for; coaches raise `PermissionDenied`. Unauthorised access to a course or member is handled as `NotFoundError`. `top_n` is 1 to 20, and results are sorted by `score DESC, course_id ASC` and returned as `Page[RecommendedCourseView]` with `page=1` and `page_size=top_n`; `Page.total` is the total number of recommendable course templates after filtering. Each item is accompanied by at most 3 bookable sessions sorted ascending by `starts_at, id`. Course tags are 1 to 32 lowercase ASCII identifiers, allowing only letters, digits, underscores and hyphens, and must start with a letter.

Course tag queries, additions and removals can be reached from the command line and Web routes (the `/api/courses/{course_id}/tags` route family); recommendation queries (`recommend_courses`) can be reached from the command line and the Web API (`/api/recommendations`).

#### 16.4.2 Recommendation Signals and Ranking

A member's signal on a course template is counted only once: a completed booking has weight `1.0`, and a checked-in but not completed booking has weight `0.5`; cancellations and no-shows produce no signal. When the same member has taken the same course several times, the highest status weight is taken, so repeated sessions do not inflate the preference.

Base co-occurrence recommendations correspond to `REC-02`. The participation matrix `B[member, course]` only records whether the member has a `completed/checked_in` signal for the course, 1 for a signal and 0 for none; counting is done by an integer matrix as `C = BᵀB`. Thus `C[i][j]` is the number of distinct members who have taken both courses i and j, and a member taking the same course repeatedly is counted once. Base recall uses dictionaries and counters or an equivalent integer matrix, totals candidate courses by the number of co-occurring members of the member's history courses, combines them with tags and a popular-course fallback, and the recommendation result, filtering and reasons are verified independently.

Vector-based recommendation enhancement corresponds to `REC-03`. The system uses NumPy to perform a truncated SVD (singular value decomposition) on the member co-occurrence matrix `C`, keeping at most 32 non-zero components; course vectors are formed by multiplying the left singular vectors by the square root of the singular values. The `1.0/0.5` behaviour weights above are used for the history profile: the member vector is the weighted mean of the history course vectors, and the tag profile is the weighted sum of the history course tags. Vector recommendations use positive cosine similarity as `score`, and vector construction and ranking are verified independently on top of the base co-occurrence flow.

The displayed scores of co-occurrence ranking, vector similarity, tag matching and popular results are all normalised to 0–1; non-positive cosine results do not enter the vector recommendation list. The number of common members in recommendation reasons directly uses the integer co-occurrence count.

Recommendations are ranked by course template, and the display is accompanied by upcoming `scheduled` sessions of that course with `available_count > 0`. Logic first completes identity verification, then obtains session availability in the same read snapshot, excluding courses the member has booked, waitlisted or completed. The normal refresh target is 10 minutes; when expired or the refresh fails, the most recent successful snapshot is reused and the next round of reconstruction is requested. Course availability, booking and waitlist filtering use the database state at request time.

When a new member has no history signals, popular courses are recommended by the number of completed bookings. New courses with no co-occurrence signals go through tag matching: the member profile is the sum of history course tags weighted by behaviour, and new courses are sorted by tag overlap. When there is no usable profile or tag match, popular courses are used; when there is no recommendable session it returns an empty `Page`.

Recommendation reasons can only be based on aggregate results. Only when at least 3 members have taken the relevant courses together is a reason such as "members who often take Course A also booked Course B" shown; when the sample is insufficient, a generic preference note is shown, without revealing member identities or individual members' records.

The data-volume assumption is several thousand members, hundreds of course templates and up to tens of thousands of bookings. Full recomputation is targeted to complete at the seconds level.

#### 16.4.3 Snapshot and `course_tags` Table

`RecommendationLogic.refresh_snapshot` creates an independent read Session, calls the recommendation service to obtain the behaviour and tag data within the same snapshot, and performs the matrix computation after closing the database Session. The recommendation snapshot contains the generation time, course vectors, member profiles, popular-course statistics and course tags. The snapshot and its internal mappings are read-only once built; the temporary computation arrays are converted to immutable tuples before publication. Reader and writer threads exchange snapshot references through a short in-process lock, and no database reads or matrix computations are performed inside the lock. When it is expired, requests continue to use the old snapshot and request a refresh; the Worker checks the refresh entry every 30 seconds and rebuilds when the snapshot is 10 minutes old. Tag changes request a refresh. A failed refresh keeps the old snapshot and writes a redacted log.

The App assembles the same `RecommendationSnapshotStore` for recommendation queries and refreshes. Input and snapshots use the following internal contract, and HTTP uses the recommendation View of Section 16.4.1. Mappings are wrapped by the build function as read-only mappings, and vectors use immutable tuples.

```python
# src/models/recommendation.py
@dataclass(frozen=True, kw_only=True)
class RecommendationSignal:
    member_id: int
    course_id: int
    weight: float

@dataclass(frozen=True, kw_only=True)
class RecommendationSource:
    as_of: datetime
    courses: tuple[CourseView, ...]
    signals: tuple[RecommendationSignal, ...]
    tags: tuple[CourseTagView, ...]

@dataclass(frozen=True, kw_only=True)
class RecommendationSnapshot:
    generated_at: datetime
    course_vectors: Mapping[int, tuple[float, ...]]
    member_vectors: Mapping[int, tuple[float, ...]]
    member_weights: Mapping[int, tuple[tuple[int, float], ...]]
    cooccurrence: Mapping[int, Mapping[int, int]]
    popularity: Mapping[int, int]
    course_tags: Mapping[int, tuple[str, ...]]

# src/services/recommendation_service.py
class RecommendationService:
    def load_snapshot_source(
        self, session: Session, as_of: datetime,
    ) -> RecommendationSource: ...

# src/services/recommendation_snapshot.py
def build_recommendation_snapshot(
    source: RecommendationSource,
) -> RecommendationSnapshot: ...

class RecommendationSnapshotStore:
    def current(self) -> RecommendationSnapshot | None: ...
    def replace(self, snapshot: RecommendationSnapshot) -> None: ...
    def request_refresh(self) -> None: ...
    def take_refresh_request(self) -> bool: ...
```

`load_snapshot_source` reads courses, deduplicated behaviour weights and tags under the same database snapshot and `as_of`, returning immutable input; a failure raises `StorageError`. After closing the read Session, Logic calls the pure computation function `build_recommendation_snapshot` and replaces the snapshot once on success; a computation failure raises `ResourceError` and keeps the original snapshot. The snapshot store holds its lock only when reading and exchanging references; before building, Logic atomically reads and clears the current refresh request with `take_refresh_request`, requests a refresh again on failure, and requests arriving during building are kept for the next refresh. The Worker calls the refresh entry every 30 seconds, and Logic decides whether to rebuild based on the refresh request and the 10-minute snapshot deadline.

When the recommendation snapshot is unavailable, the recommendation service returns an empty `Page` and records a system error; the CLI shows "no recommendations available". This degradation only affects the recommendation entry and does not affect bookings or other business services.

```sql
CREATE TABLE course_tags (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    course_id BIGINT NOT NULL,
    tag VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    CONSTRAINT uq_course_tag UNIQUE (course_id, tag),
    CONSTRAINT fk_course_tags_course
        FOREIGN KEY (course_id) REFERENCES courses(id),
    CONSTRAINT ck_course_tags_format
        CHECK (tag REGEXP '^[a-z][a-z0-9_-]{0,31}$'),
    KEY ix_course_tags_tag_course (tag, course_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

Adding a duplicate tag raises `ConflictError`; removing a non-existent tag returns `removed=False`. Courses are not physically deleted; disabling a course does not delete its tags or historical recommendation signals.

### 16.5 Background Tasks and Shutdown

This section defines the Worker lifecycle contract. `src/tasks/worker.py` provides single-threaded periodic scheduling, task exception isolation and stop-and-wait; the CLI and Web API start the Worker by default with `App.start()`. After startup each task runs once immediately, then runs on the periods in the table below, so that even a standalone CLI process can build recommendation snapshots and restore persisted waitlist state. The acceptance items of `JOB-01` are as follows:

| Task | Period | Processing |
|---|---:|---|
| Recommendation refresh check | 30 seconds | When there is a refresh request or the snapshot reaches the 10-minute deadline, rebuild the co-occurrence matrix, course vectors and member profiles and atomically replace the snapshot |
| Waitlist reconciliation | 5 minutes | Call promotion for future sessions that have a free place and still have `waiting` entries; close waitlist entries left on sessions that have started and write closure notifications |

No cleanup task is set for notifications. Waitlist records are persistent state that can be rebuilt; when the process exits after committing a booking cancellation, the next reconciliation round finds the free place and the `waiting` records in the database and continues promotion. When closing waitlist entries of started sessions, the waitlist status and the notification commit in the same transaction. When two Workers process the same session at the same time, the session lock, the capacity re-check and the waitlist status transition guarantee that at most one booking is created.

Each Worker schedule only calls system Logic entries; Logic creates an independent Session for the task and is responsible for rolling back and closing on exceptions. What is passed across threads is immutable configuration and complete snapshot references. When a single task fails, only the task name and exception type are recorded, and then it waits for the next period to retry; the recommendation snapshot is replaced only after a complete build succeeds, and waitlist processing relies on the waitlist status in the database. Of the recommendation refresh entry `RecommendationLogic.refresh_snapshot` and the waitlist reconciliation entry `ReservationLogic.reconcile_waitlists`, reconciliation starts processing at most 100 sessions per round with a 5-second time budget, and a failure of a single session is only logged and processing continues.

`App.close` first sets the stop event; the Worker checks the event between tasks, stops starting new periodic tasks and waits for the current callback to complete, for at most 30 seconds. Only after the Worker stops are the Logic, services, session factory and database engine released; on timeout it raises `ResourceError` and keeps references to these resources, allowing shutdown to be executed again.

The App guarantees only one Worker per application process. Multiple CLI or API processes each refresh their own process's recommendation snapshot; waitlist reconciliation is coordinated by the session lock, the capacity re-check and the waitlist status change, and repeated processing reuses the committed result.

### 16.6 Repository Contracts for the New Domains

The following Repositories receive the caller's Session and keep a reference in the constructor. Lists return `Page`, internal batch processing returns immutable tuples, and an internal single-row read that finds nothing returns `None`, which the Service converts into a business exception. SQL uses parameter binding; SQL failures are propagated as-is by the repository, and the caller's Logic maps them to `StorageError`, and transactions are also committed and rolled back by Logic.

```python
# src/db/notification_repo.py
class NotificationRepository:
    def get(self, notification_id: int, member_id: int) -> NotificationView | None: ...
    def list(self, member_id: int, query: NotificationQuery) -> Page[NotificationView]: ...
    def create(
        self, member_id: int, session_id: int, kind: NotificationKind,
        title: str, body: str, created_at: datetime,
    ) -> NotificationView: ...
    def mark_read(
        self, notification_id: int, member_id: int, read_at: datetime,
    ) -> NotificationView | None: ...
    def mark_all_read(self, member_id: int, read_at: datetime) -> int: ...

# src/db/waitlist_repo.py
class WaitlistRepository:
    def get(self, waitlist_id: int) -> WaitlistView | None: ...
    def list(
        self, query: WaitlistQuery, *, scope_member_id: int | None,
    ) -> Page[WaitlistView]: ...
    def get_summary(self, session_id: int) -> WaitlistSummaryView: ...
    def find_waiting_for_member_session(
        self, member_id: int, session_id: int,
    ) -> WaitlistView | None: ...
    def list_reconciliation_session_ids(self, as_of: datetime) -> tuple[int, ...]: ...
    def list_waiting_for_session(self, session_id: int) -> tuple[WaitlistView, ...]: ...
    def lock(self, waitlist_id: int) -> WaitlistView | None: ...
    def create(self, data: WaitlistInput, joined_at: datetime) -> WaitlistView: ...
    def set_state(
        self, waitlist_id: int, *, status: WaitlistStatus,
        booking_id: int | None, closed_at: datetime,
    ) -> WaitlistView: ...
    def has_closed_for_member_session(self, member_id: int, session_id: int) -> bool: ...

# src/db/recommendation_repo.py
class RecommendationRepository:
    def list_courses(self) -> tuple[CourseView, ...]: ...
    def list_behaviors(self, as_of: datetime) -> tuple[tuple[int, int, BookingStatus], ...]: ...
    def list_tags(self) -> tuple[CourseTagView, ...]: ...
    def list_course_tags(self, course_id: int, paging: PageRequest) -> Page[CourseTagView]: ...
    def add_tag(self, data: CourseTagInput) -> CourseTagView: ...
    def remove_tag(self, course_id: int, tag: str) -> bool: ...
```

Notification queries and marking as read both carry the member scope; marking a single one as read returns `None` when the notification does not exist or belongs to someone else, which the Service converts into `NotFoundError`; batch read returns the actual update count, and the lock order follows Section 16.2. Waitlist lists are filtered by the explicit scope of the caller; the mutual-exclusion check and `lock` use locking current reads, and the queue is sorted by `(joined_at, id)`. Waitlist status writes are verified by the Service against the original status first, and the repository saves the explicit new status and time. The recommendation behaviour tuples are, in order, the member ID, the course ID and the booking status, and the Service is responsible for deduplication and behaviour weights. A tag addition conflict is mapped to `ConflictError`, and removal returns whether it removed this time, which the Service turns into a `CourseTagRemovalView`.

The storage models `Notification`, `WaitlistEntry` and `CourseTag` are in `src/models/notification.py`, `waitlist.py` and `course_tag.py` respectively, with fields, types and nullability corresponding item by item to the three tables in this chapter; the waitlist position is computed at query time.

## 17. Web API

The Web API is the HTTP adaptation layer through which the browser side calls Logic, and the target implementation uses FastAPI and Pydantic 2. The entry extracts identity and typed input from the request, calls one Logic use case, and converts the View or Page into JSON. Roles, data ownership and domain rules are checked in the Service, and sessions and transactions are managed by Logic.

### 17.1 Directories and Runtime Resources

```text
src/web/
├── main.py          # create_app: ASGI application, lifecycle and route registration
├── deps.py          # obtains LogicBundle from the application state, resolves the current request identity
├── security.py      # issues and verifies access tokens
├── schemas.py       # HTTP field aliases, Input/View/Page type adaptation
├── errors.py        # HTTP mapping of project exceptions and request validation errors
├── log_snapshots.py # in-process log snapshot store and request dependencies
└── routers/         # connects routes to Logic methods by functional domain

src/tasks/worker.py  # single-threaded periodic scheduling and shutdown
```

The application creates the database resources and LogicBundle at startup, and at shutdown waits for running tasks to exit and releases resources. Request identity exists only in the request context; the CLI's current account state is held by the CLI itself. The API and the CLI each call the same dependency assembly, service objects only hold dependencies, and the Session is created by each Logic call. Synchronous database calls are executed by ordinary synchronous routes, avoiding blocking the asynchronous event loop.

The deployment configuration adds Web listen address, allowed cross-origin sources, token issuer, audience, validity duration and the environment variable name of the signing key. The key is read from an environment variable; the configuration file only stores the environment variable name. The CLI by default uses `requirements/core.txt`; the Web API's FastAPI, Pydantic 2, Uvicorn and PyJWT dependencies are provided by `requirements/web.txt` and installed together with the core dependencies through `requirements/all.txt`. Test tooling is installed by `requirements/dev.txt`.

To run the API locally, first install `requirements/all.txt` at the repository root, or install `requirements/core.txt` and then `requirements/web.txt`, prepare a MySQL configuration containing the v4 schema, set a random signing key of at least 32 bytes, and then run `python -m src.web.main`. After a successful start, Uvicorn listens on `web.host` and `web.port`, and the API docs are at `/docs`. When dependencies are missing, install `requirements/all.txt`; when the signing key is missing or too short, set the environment variable specified by `web.jwt_secret_env_var`; when a database connection or schema check fails, first check `config.json` and the v4 initialisation result. The login and current-identity routes call `AuthLogic`, and the logout route verifies the token and returns a client session-end confirmation. Account maintenance is used by the account route family `/api/accounts`, log queries are used by the log snapshot route family (17.6), and the application lifecycle creates the log snapshot store at startup; failed requests of Web routes are converted uniformly by `src/web/errors.py` into the contract error responses of Section 17.5, while structured application logs are written on the use-case success path and the CLI failure path, and the Web failure path does not write structured application logs.

Browser production assets are served by a static server at the site root or under a uniform path prefix. The same build base drives the asset URLs, the route history base and the default API base at once: in a root-path build the API base is still `/api`; in a prefixed build (such as `/gym/`) the base is `/gym/api`, the prefix is stripped by the front gateway before forwarding, so the static service and API in the container both receive unprefixed paths, `/api/` requests are reverse-proxied to the API with that path kept, and page addresses are served by the static server falling back to `index.html`. For direct cross-origin access, `web.allowed_origins` lists the browser's exact origins, and the cross-origin configuration allows the `Authorization` and `Content-Type` request headers. Prerequisites for the static service and proxy are in [the front-end participation guide](../../../frontend/README.en.md#production-deployment).

The container deployment form (backend image, Compose orchestration, configuration injection and database initialisation bootstrap) is provided by `Dockerfile`, `compose.yml` and the `deploy/` directory at the repository root, and usage is in [container deployment](../deployment.md). The production environment terminates TLS through the existing Caddy gateway, strips the uniform path prefix and forwards to the host loopback port published by the container. The Web API contract itself does not change because of container deployment.

### 17.2 Identity and Login Response

Identity is passed with a Bearer JWT (signed access token), and the signing algorithm is fixed to HS256; the key contains at least 32 random bytes. When parsing, it verifies the signature, fixed algorithm, issuer, audience and validity period. Tokens are issued from the trusted Actor returned by the login use case and contain the account, role, member or coach ID, and the issue and expiry times. The validity duration is specified by configuration, 2 hours by default.

Each protected business request passes the parsed Actor to Logic, and the Service re-checks the account, role, enabled/disabled state and profile association under the identity lock contract. After an account or association change, subsequent business requests are handled according to the latest database state.

| Route | Input | Returns |
|---|---|---|
| `POST /api/auth/login` | `{username: string, password: string}`, format and length as in the account contract | `{accessToken: string, tokenType: "bearer", expiresAt: string, actor: Actor}` |
| `GET /api/auth/me` | Bearer token | The re-verified Actor |
| `POST /api/auth/logout` | The current token | `{loggedOut: true}`; the client clears credentials and private caches |

The `actor` of the login response and the direct response of the identity query both use the HTTP type `ActorResponse`: `accountId` is a business ID string, `role` is one of the four roles of Section 9.1, and `memberId` and `coachId` are business ID strings or `null`. The API converts the backend integer IDs through `ActorResponse.from_actor`. Access tokens are stored and passed by the client as opaque strings, and database identity re-checks use the internal `Actor` type.

The logout response confirms that the client can end the current session; access tokens are verified by validity period, and business calls continue to be re-checked against account state. Identity failure uniformly returns `401` with `action="login"`.

### 17.3 HTTP Types and Serialisation

Python fields and SQL keep `snake_case`, while HTTP request, query parameter and response fields are uniformly `camelCase`, converted by API type aliases. Enum values keep the English values of the business Literal, such as `checked_in`. Pydantic request models forbid extra fields and validate nested fields and nullability, and output models only declare public View fields.

| Data | HTTP representation |
|---|---|
| Input / Query | The corresponding business input fields; path IDs and query fields are validated by the domain contract, and the operator is extracted from the Bearer token |
| Database record ID (including Actor, path, association and error `recordId`) | Canonical positive decimal string, range `1` to `9223372036854775807`; the API validates it and converts it to a Python `int`, and converts it back to a string in responses, e.g. `"9007199254740993"` |
| Counts and paging parameters | JSON integers, with the non-negative or positive bounds of the type contract respectively |
| Decimal amounts | Fixed two-decimal strings, e.g. `"199.00"` |
| datetime | Timezone-aware ISO 8601 string, output in UTC, e.g. `"2026-10-19T02:00:00Z"` |
| date | `YYYY-MM-DD` string |
| Nullable fields | JSON `null`, and whether a field is required follows the Input contract |
| View | The JSON object of that View, returned directly |
| Page[T] | `{items: T[], total: number, page: number, pageSize: number}` |
| tuple fields | JSON array, with an empty tuple corresponding to an empty array |
| CsvExport | Download bytes, `Content-Type: text/csv; charset=utf-8`, and `Content-Disposition` uses the safe `filename` to supply the download file name |

List routes use `page`, `pageSize` and the filter fields of the corresponding Query; date windows use `start` and `end`, mapped to DateWindow, with `start` and `end` as `YYYY-MM-DD`, converted to midnight of that day in the store business timezone, with the window including the start and excluding the end. Business details, queries and successful commands uniformly return `200`. Downloads send their content after reading it completely and closing the query session. Paging ranges, text lengths, discriminants, amounts and time validation follow Chapter 4 and the corresponding business chapters.

The HTTP ID type `BusinessId` validates the decimal format and the BIGINT upper bound, and the front end uses `EntityId` to keep the same string values. Non-nullable query parameters whose annotations use a constrained type alias (such as `BusinessId`) are declared in the form `Annotated[type, Query(...)]`, not in the default-value form `parameter = Query(...)` (this form loses all constraints on the alias; the same applies to an annotation written as `Annotated[type, ...]` with metadata containing no `Query` and then given a separate `Query(...)` default). Ordinary type parameters whose constraints are written directly on `Query(...)` (such as `page: int = Query(1, ge=1)`) are not subject to this limit; nullable query parameters keep the union annotation form `type | None = Query(...)`. `requestId` remains a canonical UUID, and the log `snapshotId` uses a snapshot handle string; counts and paging continue to be transmitted as JSON integers. The CSV download's cross-origin middleware exposes the download file name response header to the browser through `expose_headers=["Content-Disposition"]`.

### 17.4 Business Route Organisation

Paths uniformly use the `/api` prefix. Lists and details use `GET`, creation and state actions use `POST`, and full-field editing uses `PUT`; request models are mapped respectively to the Input or Query of this chapter, and actions return the corresponding View. Lists and details of the same query page share the domain contract.

| Functional domain and IDs | Route families and operations | Response basis |
|---|---|---|
| Accounts `AUTH-03`–`AUTH-05`, `AUTH-07` | `/accounts` list, create, detail; `/{id}/active`; `/{id}/profile-link` | AccountView, Page and association result |
| Members `MEM-01`–`MEM-04`, `MEM-06` | `/members` list, create, detail, edit; `/{id}/status` (administrators only) | MemberView, Page |
| Gym card products `CARD-01`, `CARD-05`–`CARD-07` | `/gym-card-products` list, create, detail, edit; `POST /{id}/sale-enabled`, `POST /{id}/gift-enabled`, body `{enabled: boolean}` | Duration / visit card views discriminated by `kind`, Page |
| Lesson package products `PKG-01`–`PKG-03`, `PKG-07` | `/lesson-package-products` list, create, detail, edit; `POST /{id}/sale-enabled`, body `{enabled: boolean}` | LessonPackageProductView, Page |
| Gift rules `GIFT-01`–`GIFT-03` | `/gift-rules` list, create version, detail; `POST /{id}/replace` replaces with a new version; `POST /{id}/active`, body `{active: boolean}` | LessonPackageGiftRuleView, Page |
| Sales `CARD-02`, `CARD-08`, `PKG-04`, `SALE-01` | `POST /sales/gym-cards`, `POST /sales/lesson-packages` and their `by-request/{requestId}` verification; `GET /sale-orders` and `/{id}` | GymCardSaleResultView / LessonPackageSaleResultView; queries return SaleOrderView, SaleOrderDetailView or Page |
| Cards, packages and entitlements `CARD-03`, `CARD-09`, `CARD-10`, `CARD-12`, `PKG-05`, `PKG-06`, `PKG-08` | `/gym-cards`, `/lesson-packages` list and detail, `/{id}/void`; `GET /members/{id}/gym-membership` | Card, package, entitlement View, Page |
| Entry `CARD-11` | `POST /entries`, `GET /entries/today?memberId=...` | EntryView |
| Coaches `COACH-01`–`COACH-05` | `/coaches` list, create (body carries `requestId`: canonical UUID, and repeating submission with the same request ID returns the first-created profile), detail, edit, `/{id}/active` (body `{isActive: boolean}`, returns CoachView); `GET /coaches/{id}/sessions` | CoachView, SessionView, Page |
| Courses and rooms `COURSE-01`, `COURSE-04`–`COURSE-09`, `COURSE-11` | `/courses` (state action `POST /{id}/active`, body `{isActive: boolean}`, returns CourseView, administrators only), `/rooms` (state action `POST /rooms/{room_id}/active`, body `{isActive: boolean}`, returns RoomView, administrators only) list, create, detail, edit, state actions | CourseView, RoomView, Page |
| Sessions `COURSE-02`, `COURSE-03`, `COURSE-10` | `/sessions` list, create, detail; `POST /sessions/{id}/cancel`, `/complete`; `GET /sessions/by-request/{requestId}` | SessionView, Page |
| Bookings `BOOK-01`–`BOOK-05` | `/bookings` create, list, detail; `POST /bookings/{id}/cancel`; `GET /bookings/by-request/{requestId}` | BookingView, Page |
| Attendance `ATT-01`–`ATT-04` | `GET /sessions/{id}/bookings`; `POST /bookings/{id}/check-in`, `/attendance`, `/complete`, `/no-show` | BookingView or ConsumptionView, fixed by operation |
| Reviews `REVIEW-01`, `REVIEW-02` | `/reviews` create, query by role scope; `/{review_id}` detail | ReviewView, Page |
| Body measurements `MEASURE-01`–`MEASURE-03` | `/measurements` create, list, detail; `GET /measurements/compare` | MeasurementView, MeasurementComparison, Page |
| Equipment `EQ-01`–`EQ-07` | `/equipment` list, create, detail, edit; `/{id}/faults`, `/faults/by-request/{requestId}` (fault reporting and verifying the fault report result by request ID), `/{id}/retire`; `/{id}/maintenance` list and `/{id}/maintenance/{maintenanceId}/finish` | EquipmentView, MaintenanceView, Page |
| Reports `REPORT-01`–`REPORT-05` | `GET /reports/revenue`, `/entitlements`, `/sessions`, `/coaches`; `GET /export/payments`, `/export/revenue`, `/export/memberships`, `/export/sessions`, `/export/coaches` | Fixed report View or CsvExport |
| Waitlist `WAI-01`–`WAI-03` | `POST /waitlist` (member themselves / receptionist / admin; body memberId, sessionId, lessonPackageId, requestId); `GET /waitlist/by-request/{requestId}`; `GET /waitlist` list (member themselves / receptionist / admin, coach 403); `GET /waitlist/{id}` detail (member themselves / receptionist / admin, coach and unauthorised uniformly 404); `POST /waitlist/{id}/leave` (member themselves / receptionist / admin, coach and unauthorised uniformly 404; no body, naturally idempotent); `GET /sessions/{id}/waitlist-summary` (the session's coach / receptionist / admin) | WaitlistView, Page; the coach's count query returns WaitlistSummaryView |
| Notifications `NOTIFY-01`–`NOTIFY-03` | `GET /api/notifications` (`unreadOnly`, `page`, `pageSize`) returns Page[NotificationView]; `POST /api/notifications/{notification_id}/read` returns NotificationView; `POST /api/notifications/read-all` returns NotificationReadResultView; the only allowed role is member, determined by the notification service | NotificationView, NotificationReadResultView, Page |
| Tags and recommendations `TAG-01`–`TAG-03`, `REC-01` | `GET/POST /courses/{id}/tags` query and add; `POST /courses/{id}/tags/remove` with body containing `tag`; `GET /recommendations?memberId=...` | CourseTagView, CourseTagRemovalView, recommendation Page |
| Logs `LOG-04` | `POST /log-snapshots`; `GET /log-snapshots/{snapshotId}/entries` | Snapshot identifier and Page[LogEntry] |

The query entries for payment transactions and details (`PAY-01`, `PAY-02`) are "payment query" and "payment detail" in the command-line reports menu (front desk and administrators), calling `ReportLogic.list_payments` and `ReportLogic.get_payment` respectively; the Web side provides CSV export through `GET /export/payments`.

Route families and the use-case layer entries they call:

| Route family | Use-case layer entry |
|---|---|
| Authentication `/api/auth`, accounts `/api/accounts`, log snapshots `/api/log-snapshots` | `AuthLogic` (snapshot store in 17.6) |
| Members `/api/members` | `MemberLogic`; `/api/members/{id}/gym-membership` calls `EntitlementLogic` |
| Cards and packages `/api/gym-cards`, `/api/lesson-packages` | `EntitlementLogic` |
| Gym card products, lesson package products and gift rules `/api/gym-card-products`, `/api/lesson-package-products`, `/api/gift-rules` | `ProductLogic` |
| Sales and orders `/api/sales`, `/api/sale-orders` | `SalesLogic` |
| Entry `/api/entries` | `AccessLogic` |
| Course templates, coaches and rooms `/api/courses`, `/api/coaches`, `/api/rooms` | `CourseLogic` |
| Sessions `/api/sessions` | Queries, creation and completion call `CourseLogic`, and cancellation calls `ReservationLogic` |
| Bookings `/api/bookings` | `ReservationLogic` |
| Student rosters and attendance actions `/api/sessions/{id}/bookings`, `/api/bookings/{id}/check-in`, `/attendance`, `/complete`, `/no-show` | The roster calls `ReservationLogic`, and check-in, correction, consumption and no-show call `AttendanceLogic` |
| Waitlist `/api/waitlist` and `GET /api/sessions/{id}/waitlist-summary` | `ReservationLogic` |
| Course tags `/api/courses/{id}/tags`, recommendations `/api/recommendations` | `RecommendationLogic` |
| Reviews `/api/reviews` | `ReviewLogic` |
| Body measurements `/api/measurements` | `MeasurementLogic` |
| Equipment `/api/equipment` | `EquipmentLogic` |
| Notifications `/api/notifications` | `NotificationLogic` |
| Reports and exports `/api/reports`, `/api/export` | `ReportLogic` |

Product editing and enabling/disabling, and gift rule write operations, do not record a request ID; when the commit outcome is unknown, the caller verifies by re-reading by the product ID, or by the rule ID together with the triggering product.

Fixed-action routes such as `/measurements/compare` take precedence over `/{id}` matching. The complete request type, return type and allowed roles of a path are registered in the route declaration together with the corresponding Logic's field and permission contracts, and the OpenAPI is generated from the same type declarations. Public routes connect only user use cases; promotion, queue closure, snapshot refresh and Worker scheduling are executed as system use cases.

The course template route family `/api/courses`: the list `GET` (query parameters `page`, `pageSize`, `keyword`, `isActive`) and the detail `GET /{id}` are open to all four roles, and non-administrators only get enabled templates; creation `POST`, editing `PUT /{id}` and the state action `POST /{id}/active` are for administrators only. The request and response types are `CourseInputRequest`, `CourseActiveRequest`, `CourseResponse` and `CoursePageResponse` in `src/web/schemas.py`.

For the session query routes `GET /api/sessions`, `GET /api/sessions/{session_id}` and `GET /api/coaches/{coach_id}/sessions`, the allowed roles are member, coach, receptionist and admin, and the data scope is determined by the Service: members only get scheduled sessions that have not yet started, a coach ID passed by a coach is overridden by their own ID as a forced scope, and the front desk and administrators have no scope restriction; sessions that a member cannot find or views without authority are uniformly handled as 404. The list route's query parameters are `page`, `pageSize` (1–100), `kind`, `coachId`, `roomId`, `start`, `end` and `status`, and the coach schedule route does not declare a `coachId` query parameter, with the coach ID in the path handed to the Service to determine ownership. The response type is `CourseSessionResponse`, whose embedded coach contains only the ID, name, enabled flag and creation and update times, without contact details, which is its only difference from `SessionView`. `start` and `end` form a date window that includes the start and excludes the end: the front end adds one day to the user-selected end date and sends it as `end`, and the backend converts the two dates to midnight of that day in the store business timezone.

For the course recommendation query route `GET /api/recommendations`, the allowed roles are member, receptionist and admin, and the data scope is determined by the Service: coaches get 403; members can only query themselves, and when `memberId` is not the member linked to the account it is handled as 404 just like a missing member; the front desk and administrators can specify any member. The query parameters are `memberId` (required, business ID string) and `topN` (optional, an integer from 1 to 20, default 3, mapped to `RecommendationQuery.top_n`). Recommendation queries have no paging parameters: the returned `Page` always has `page=1` and `pageSize=topN`, and `total` is the total number of recommendable course templates after filtering. The response type is a page of `RecommendedCourseResponse`: `courseId`, `courseName`, `score` (a ranking score from 0 to 1, a JSON number), `reason` and `upcomingSessions` (at most 3 session response objects, ascending by start time). Recommendations are a pure query with no writes and no request ID; the recommendation snapshot is refreshed periodically by a background task, and an empty Page is returned when the snapshot is unavailable.

The body measurement route family is connected as in the table above. When the `measuredAt` of `POST /measurements` lacks timezone information, the route layer directly returns `422` (the response contains no `fields`) with the prompt "the instant must include timezone information"; the numeric fields are fixed two-decimal strings, and body measurement values outside Decimal amounts use the same representation. When the `GET` query or path IDs fail validation, the error structure of Section 17.5 is returned with `422`.

The session write routes hand scheduling and state actions to the session and booking logic: `POST /api/sessions` creates a session, with body `{courseId, coachId, roomId, startsAt, endsAt, requestId}`, IDs as business ID strings, start and end times as ISO 8601 strings of at most 35 characters, and the allowed role admin; `POST /api/sessions/{session_id}/cancel` cancels a session, with body `{requestId}`, the allowed role admin, and releasing booking occupations, closing waitlists and cancelling are completed in the same transaction; `POST /api/sessions/{session_id}/complete` ends a session, with no body, allowed roles being the session's coach or admin, other roles and non-existent sessions uniformly handled as 404, and repeated calls returning the current session status. `GET /api/sessions/by-request/{requestId}` verifies a session result by request ID, is declared before the session detail route, accepts both creation and cancellation operation records, and the path ID is an ordinary string passed to the use case as-is, with allowed roles being the original operator themselves or admin. The response type of all four routes is the same as the session detail, `CourseSessionResponse`; roles and data scope are determined by the Service, and the routes add no additional role checks.

The booking routes `POST /api/bookings`, `GET /api/bookings`, `GET /api/bookings/{booking_id}`, `POST /api/bookings/{booking_id}/cancel` and `GET /api/bookings/by-request/{requestId}` call `ReservationLogic`'s `book`, `list_bookings`, `get_booking`, `cancel` and `get_booking_by_request`. The create body is `{memberId, sessionId, lessonPackageId, requestId}` and the cancel body is `{requestId}`; the response is `BookingResponse`, whose embedded session follows the redacted form of the schedule route (no coach contact details). The list query parameters are `page`, `pageSize` (1–100), `memberId`, `sessionId`, `lessonPackageId`, `status`, and a `start`, `end` date window with the same meaning as the schedule list (calendar dates in the store business timezone, including the start and excluding the end; providing only one or in reversed order returns 422). Allowed roles: creation and cancellation are member (themselves only), receptionist and admin, booking for another member as a member or booking on behalf as a coach returns 403, and coach cancellation is uniformly handled as 404; lists and details are open to all four roles, with members forced to their own bookings and coaches forced to bookings of their sessions, and unauthorised details and non-existent bookings uniformly return 404 "booking not found".

The attendance route family calls Logic: the student roster `GET /api/sessions/{session_id}/bookings` has query parameters `page` and `pageSize` (1–100) and returns `Page[BookingResponse]`, with allowed roles member, coach, receptionist and admin and the data scope determined by the Service (members get only their own bookings, coaches only bookings of their sessions, and the front desk and administrators get all). The roster page shows bookings in all statuses per session, so it declares no status or member filter parameters. The `BookingResponse` response type's embedded session follows the redacted form of `CourseSessionResponse` (no coach contact details). Check-in `POST /api/bookings/{booking_id}/check-in` allows member (their own booking only), coach (this session), receptionist and admin, has no body and returns the `BookingResponse` after check-in; an ordinary check-in is only processed after the session starts and before it ends, while a late check-in after the session and an attendance correction both use `POST /api/bookings/{booking_id}/attendance` with body `{"present": boolean}` (a strict JSON boolean; missing, non-boolean or extra fields return 422), allowed for coach (this session) and admin, with `present=true` resulting in checked-in and `present=false` clearing the check-in time and returning to reserved. Consumption `POST /api/bookings/{booking_id}/complete` and no-show `POST /api/bookings/{booking_id}/no-show` allow coach (this session) and admin and both have no body; consumption returns `ConsumptionResponse` (`id`, `bookingId`, `lessonPackageId`, `lessonsUsed` fixed at 1, `completedAt`, `operatorId`), and no-show returns `BookingResponse`. Only checked-in bookings can be consumed, after the session ends; a checked-in booking cannot be marked no-show and must first be corrected to absent.

#### Account Route Details

The account route family `/api/accounts` is connected as in the table above, with each request and response as follows (the allowed role is administrators only in every case, checked by the account service, and the route layer does not repeat the check). A single response uses the HTTP type `AccountResponse`: `id`, `memberId` and `coachId` are business ID strings, an unlinked profile ID is `null`, and the remaining fields are `username: string`, `role: "member" | "coach" | "receptionist" | "admin"` and `isActive: boolean`.

| Method and path | Request | Response |
|---|---|---|
| `GET /api/accounts` | Query parameters `page` (integer ≥1, default 1), `pageSize` (integer 1–100, default 20), `keyword` (string, default empty, ≤50 characters after the server strips leading and trailing whitespace), `isActive` (`true` / `false`, nullable, no filter by default) | `Page[AccountResponse]` |
| `POST /api/accounts` | Body `{username, password, role}`: `username` is a required string that, after stripping leading and trailing whitespace and lowercasing, matches `^[a-z0-9_]{3,50}$`; `password` is a required string of 6–32 characters matching `^[A-Za-z0-9_-]{6,32}$`, not echoed in responses or logs; `role` is one of the four required role enums | `AccountResponse` (the new account, with `memberId` / `coachId` as `null`) |
| `GET /api/accounts/{accountId}` | The path ID `accountId` is a `BusinessId` (`^[1-9][0-9]{0,18}$` and ≤ 2^63-1; invalid gives 422 with `fields=["account_id"]`, and path parameters enter `fields` by their function parameter name) | `AccountResponse` |
| `POST /api/accounts/{accountId}/active` | Path ID as above; body `{isActive: boolean}` (required, non-boolean 422) | `AccountResponse` (the updated account) |
| `POST /api/accounts/{accountId}/profile-link` | First-time linking. Path ID as above; body fields are `memberId` and `coachId` (both `BusinessId`, nullable, default `null`), exactly one of which must be provided, otherwise 422 "exactly one of memberId and coachId must be provided"; the body contains no account ID field, and the account ID is only in the path, so there is no duplicate handling of the path ID | `AccountResponse` (the linked account) |
| `PUT /api/accounts/{accountId}/profile-link` | Transfer. Path ID and body as in the previous row; the account may currently be unlinked or linked to another profile, and when the target is already the current association it returns the current result | `AccountResponse` |

Failure mappings follow the unified structure of §17.5. 422 (`action="continue"`): request field or ID format validation failure (with `fields`), `keyword` over 50 characters after stripping leading and trailing whitespace, or a link body not providing exactly one profile ID (fixed message, no `fields`). 403: non-administrator. 404: account not found; a missing member or coach profile in linking and transfer also returns 404. 409: disabling the last enabled administrator (only the disable direction of `POST /{accountId}/active`); the target account already linked to another profile on first linking; the new profile already linked to another account on transfer; a mismatch between the account role and the profile type, or a disabled coach profile (`InvalidState`). 503 `verify`: the commit outcome is unknown, `recordId` is the target account ID string, verify by the detail route; 503 `exit`: a storage failure. When first linking repeatedly submits the same link, or the transfer target is the same as the current association, the service returns the current `AccountResponse` and treats it as success.

The product route family `GET/POST /api/gym-card-products`, `GET/PUT /api/gym-card-products/{product_id}`, `POST /api/gym-card-products/{product_id}/sale-enabled` and `/gift-enabled`, and the corresponding five routes under `/api/lesson-package-products`, have these allowed roles: lists and details are receptionist and admin, and creation, editing and enabling/disabling are admin only. The data scope is determined by the Service: the front desk only gets saleable products, the detail of a withdrawn product is handled as 404, and members and coaches get 403 for both reads and writes. The list route's query parameters are `page`, `pageSize` (1–100), `keyword` and `isActive` (accepts only `true` or `false`, corresponding to `NamedQuery.is_active`, i.e. the sale status). The request body flattens the product terms: gym card products are discriminated by `kind` (`duration` / `visit`), duration cards carry `validDays` and `startPolicy`, visit cards carry `totalEntries`, and fields of the other kind are not allowed, with a missing or mixed one returning 422; the lesson package product's `validDays` is a required key, with `null` meaning no expiry. `price` is a fixed two-decimal string (`0.01`–`99999999.99`). Responses likewise flatten the terms and discriminate by `kind`, with duration cards carrying `isGiftEnabled` and visit cards not. Edit requests contain neither enablement state, which is changed only through the two action routes. Product write operations do not record a request ID: when the commit outcome is unknown and 503 `verify` is returned, `recordId` is the new product ID filled in by the service on creation, or the product ID in the path on editing or enabling/disabling; the caller re-reads the detail by that ID and compares the terms or state, without automatically resending.

The gift rule route family `GET/POST /api/gift-rules`, `GET /api/gift-rules/{rule_id}`, `POST /api/gift-rules/{rule_id}/replace` and `POST /api/gift-rules/{rule_id}/active` is available to administrators only (queries and writes alike), with the data scope determined by the Service and all other roles getting 403. The list query parameters are `page`, `pageSize` (1–100), `triggerProductId`, `rewardGymCardProductId` and `isActive` (accepts only `true` or `false`), sorted stably by `triggerProductId ASC, version DESC, id DESC`. The creation body contains `triggerProductId`, `rewardGymCardProductId`, `rewardQuantity` (1–2147483647) and `activationPolicy` (the quantity must be 1 when `immediate`); the replace body contains no triggering product, creating the next version of the original rule and disabling the original version. The enable/disable body is `{active: boolean}`, and repeatedly setting the same state returns the current view. Gift rule write operations do not record a request ID: when the commit outcome is unknown and 503 `verify` is returned, `recordId` is the rule ID of the new version created or replaced (or `null` when the service did not return one), or the rule ID in the path on enabling/disabling; the caller re-reads and checks by that ID or by the triggering product, without automatically resending.

For the sales processing and order query routes the allowed roles are: the two writes (`POST /api/sales/gym-cards`, `POST /api/sales/lesson-packages`) and the two verifications by request ID (`GET /api/sales/gym-cards/by-request/{requestId}`, `GET /api/sales/lesson-packages/by-request/{requestId}`) are receptionist and admin; the order list and detail (`GET /api/sale-orders`, `GET /api/sale-orders/{sale_order_id}`) are member, receptionist and admin. The card sale body is `{requestId, memberId, gymCardProductId, method}` and the package sale body is `{requestId, memberId, lessonPackageProductId, method}`; `requestId` is only required to be a non-empty string at the HTTP layer, and format validation is done by Logic before opening the session, returning 422 (without `fields`) if invalid. Verification is only visible to the operator who created the request, and another person's request ID returns 404 just like a missing one; an invalid request ID format in the path likewise returns 422 (without `fields`), and only a valid format with no record returns 404. The order list query parameters are `page`, `pageSize` (1–100, default 20), `memberId`, `kind` (`gym_card` or `lesson_package`), `operatorId`, `start`, `end`; `start` and `end` are `YYYY-MM-DD`, must be provided in pairs with `start` earlier than `end`, and form a window including the start and excluding the end over calendar dates in the store business timezone, returning 422 when not satisfied, with an explanatory message giving the reason and no `fields` (`fields` is only used for validation of request fields themselves, consistent with other invalid input determined by Logic). When a member queries without `memberId` it queries themselves, and an explicit query of another person and a non-existent order are uniformly handled as 404; a member account without a member profile returns 403. The sort is fixed as descending sale time and is not exposed as a parameter.


The entitlement query routes `GET /api/gym-cards`, `GET /api/lesson-packages` and their details and void actions, together with `GET /api/members/{member_id}/gym-membership`, have allowed roles member, receptionist and admin (coach 403), with the data scope determined by the Service: when a member queries, the `memberId` condition is narrowed to themselves, and viewing another person's entitlements is handled as 404 just like a non-existent record. The origin object in the gym card response carries a discriminant field `originKind`: a purchased card is `purchase`, and a card given by an enabled gift rule is `gift`, each form outputting only its own fields, sharing the same origin model as the sales routes; duration and visit cards are still discriminated by `kind`. The gym card list query parameters are `page`, `pageSize` (1–100), `memberId`, `kind`, `status`, `originKind`, `validOn` and `expiresBefore`, and the package list replaces kind and origin with `availableLessonsAtMost` (the upper limit of usable lessons, 0 or more); sorting is returned by the service layer as agreed in §12.9.1. The void actions `POST /api/gym-cards/{gym_card_id}/void` and `POST /api/lesson-packages/{lesson_package_id}/void` are available to admin only, have no body and are naturally idempotent (repeated voiding returns the current result); voiding is rejected with 409 and a reason when the package still has lessons occupied by bookings or has unfinished bookings. The entitlement summary route accepts an optional `businessDate` query parameter, and when it is absent it converts the current day in the store business timezone.

The entry route family `/api/entries` is connected as in the table above. `POST /api/entries` is available only to receptionist and admin (member and coach 403 "only the front desk and administrators can register entry"), with body `{requestId, memberId, source}`: `requestId` is a lowercase canonical UUID, and `source` is a three-form union discriminated by `kind` (the `duration_gym_card` and `visit_gym_card` forms carry `gymCardId`, and the `booking` form carries `bookingId`). `GET /api/entries/today` has a required `memberId` query parameter, and the business date is generated by the service as the current day in the store timezone; allowed roles are member (themselves only, querying another person handled as 404 just like a missing profile), receptionist and admin, coach 403, and no record today gives 404 "this member has no entry record today". `GET /api/entries/by-request/{request_id}` is available only to the original operator who made that registration (no administrator exception; other accounts are handled as 404 just like a missing ID, without leaking existence), and an ID corresponding to another operation gives 409. All three return `EntryView`: `id`, `memberId`, `authorization` (a three-form discriminated by `kind`, with the visit card form adding the post-deduction `remainingEntries`), `businessDate`, `enteredAt` and `operatorId`, all IDs as strings. Replaying the same request ID and repeating the registration for the same member on the same day both return the first record (contract 12.7), and the visit card deduction and operation record are in the same transaction. Origin entitlement rejection returns 409: `GymCardNotEligible` ("the gym card kind does not match the selected source", "the gym card is void", "the gym card is not within its validity period", "the visit card balance is insufficient"), `BookingEntryNotEligible` ("the booking status does not allow it as an entry source", "the booked session is cancelled", "the booked session is not today") and `InvalidState` ("the member is archived and cannot enter with a gym card"); when the gym card or booking does not belong to that member it is handled as non-existent (404). When the commit outcome is unknown, 503 verify is returned, with `recordId` as the established entry record ID, to be verified by the `by-request` route.


#### Reports and Exports (`src/web/routers/reports.py`)

There are nine `GET` routes for reports and exports, accessible to administrators only (checked by `_authorize` in the service layer). The four reports return `RevenueResponse`, `MembershipStatsResponse`, `Page[SessionStatsResponse]` and `Page[CoachStatsResponse]`, with field shapes as in §13.8.1: amounts are fixed two-decimal strings, the attendance rate `attendanceRate` is a four-decimal string, and it is `null` when the session cannot yet have its attendance rate computed. The five `/export/...` routes return download bytes with `Content-Type: text/csv; charset=utf-8` and `Content-Disposition` providing the download file name, which contains no unsafe characters such as quotes, semicolons or newlines (whitelist validation, falling back to `export.csv` when the shape does not match).

The date window query parameters `start` and `end` take `YYYY-MM-DD` dates, and the route layer uses the store timezone from the application configuration to convert them into a timezone-aware `DateWindow` at midnight of that day (including the start and excluding the end); `start` not earlier than `end` returns 422. The date windows of `/reports/sessions` and `/export/sessions` are optional but must appear in pairs. The paging and filter parameters (`status`, `coachId`, `roomId`) only apply to session statistics and session export; `/export/payments` additionally accepts the optional `memberId` and `method` filters (mapped to `PaymentQuery`; the current page provides no controls and the interface is reserved). The export interfaces have no paging and return 422 when over 10,000 rows.

The five export routes, contract by contract (all paths with the `/api` prefix):

| Route | Query parameters | Use-case layer arguments | Response | Role | Conditions returning 422 |
|---|---|---|---|---|---|
| `GET /export/payments` | Optional `start`, `end` (must be paired), `memberId`, `method` (`cash` / `card` / `transfer`) | `PaymentQuery` (without paging) | CSV download of `CsvExport` | Administrator | A date that is not `YYYY-MM-DD`; only one of `start`, `end`; `start` not earlier than `end`; `method` outside the enum; result over 10,000 rows |
| `GET /export/revenue` | Required `start`, `end` | `DateWindow` | CSV download of `CsvExport` | Administrator | A date that is not `YYYY-MM-DD`; a missing `start` or `end`; `start` not earlier than `end`; result over 10,000 rows |
| `GET /export/memberships` | None | None (current snapshot) | CSV download of `CsvExport` | Administrator | Result over 10,000 rows |
| `GET /export/sessions` | Optional `kind` (`private` only), `coachId`, `roomId`, `status` (`scheduled` / `completed` / `cancelled`), `start`, `end` (must be paired) | `SessionQuery` (without paging) | CSV download of `CsvExport` | Administrator | A date that is not `YYYY-MM-DD`; only one of `start`, `end`; `start` not earlier than `end`; `kind` or `status` outside the enum; `coachId` or `roomId` not a valid ID; result over 10,000 rows |
| `GET /export/coaches` | Required `start`, `end` | `DateWindow` | CSV download of `CsvExport` | Administrator | A date that is not `YYYY-MM-DD`; a missing `start` or `end`; `start` not earlier than `end`; result over 10,000 rows |

### 17.5 Request Recovery and Error Responses

`requestId` is passed in the command request body and converted to a Python `request_id`. Creating a member, creating a coach, selling a card, selling a package, creating or cancelling a session, booking, cancelling a booking, entry, fault reporting and joining the waitlist record their operation result by OperationName. Responses keep the request fields of each View; an unknown commit outcome returns the fixed error structure below.

In the equipment domain only fault reporting carries `requestId`: the body of `POST /equipment/{equipmentId}/faults` is `{ description, requestId }`, and idempotency, replay and the `409` for mismatched content with the same ID follow Section 12.7.1, with the unknown-outcome response also carrying `requestId`; verification goes through `/equipment/faults/by-request/{requestId}` in the table below. Creating a record, modifying, finishing maintenance and retiring do not carry `requestId` (the operation result registry only accepts fixed operation names) and provide no verification route by request ID; when the commit outcome is unknown, `recordId` carries the corresponding business ID — modifying, finishing maintenance and retiring pass the equipment or maintenance record ID when opening the transaction, while the primary keys of creating a record and fault reporting are only determined after the service returns and are filled into the error by Logic when the commit is unknown.

Result verification is provided per resource, and each route returns the fixed result type of the original use case:

| Verification route (all GET, with the `/api` prefix) | Fixed result |
|---|---|
| `/members/by-request/{requestId}` | MemberView |
| `/coaches/by-request/{requestId}` | CoachView |
| `/sales/gym-cards/by-request/{requestId}` | GymCardSaleResultView |
| `/sales/lesson-packages/by-request/{requestId}` | LessonPackageSaleResultView |
| `/sessions/by-request/{requestId}` | SessionView |
| `/bookings/by-request/{requestId}` | BookingView |
| `/entries/by-request/{requestId}` | EntryView |
| `/waitlist/by-request/{requestId}` | WaitlistView |
| `/equipment/faults/by-request/{requestId}` | MaintenanceView |

Verification reuses the Logic result query methods of Section 12.7.1; creation and cancellation verify their corresponding operation records respectively, and a mismatched type returns `409`. When no record is found it returns `404`, and permissions follow the original-operator or administrator rule of each use case. When the first verification finds nothing, the page allows querying again; on a confirmed retry it continues to use the original request ID and the original payload. Entry registration is an exception to this convention: when the first verification finds nothing, the page removes the pending verification record and the new registration uses a new request ID; the basis is the same-day repeated registration handling of entry registration (step 6 of the general flow in Section 12.3.7).

The request ID format for session creation and cancellation is validated before entering the transaction, and an invalid one returns `422`. The start and end times of session creation are ISO 8601 strings of at most 35 characters; a missing course template, coach or room returns `404`, a coach or room conflict or an already-used request ID returns `409`, a course type that does not support scheduling or a start-end difference that does not match the template duration returns `422`, and a disabled template, coach or room, or a start instant that has passed, returns `409`. Cancelling a session returns `404` when the session does not exist and `409` when the session is already completed or cancelled. Ending a session carries no request ID: a non-existent session or an operator who is not the session's coach or an administrator uniformly returns `404`, a cancelled session, not yet reached the end instant or still having unsettled students returns `409`, and a repeated call returns the current session status. An unknown commit outcome of creation and cancellation is returned as `503 verify`, with `recordId` being the new session ID and the session ID respectively; when the outcome of ending a session is unknown, `recordId` is the session ID.

In `/sessions/by-request/{requestId}`, an invalid request ID format in the path returns `422`, a valid format with no record returns `404`, an ID corresponding to another operation returns `409`, and permissions follow the original-operator or administrator rule.

The booking verification route accepts both creation and cancellation request IDs: the original operator sees it directly, and other identities are judged by the same visible scope as booking details; an invalid request ID format in the path returns `422`, a valid format with no record returns `404`, and an ID corresponding to another operation returns `409`. Booking creation conflicts include a full session, an existing booking for the same member and session, another booking of the same member in the same time slot, insufficient package lessons, and a disallowed member or session status, while booking cancellation conflicts include a rejected status such as already checked in or terminated, all returning `409` with the server-side wording; when the booking commit outcome is unknown, `recordId` is the booking ID.

The waitlist verification route only accepts join-waitlist request IDs: the original operator (member themselves, receptionist, admin) sees it directly, and a non-original operator is handled as `404`; an invalid request ID format in the path returns `422`, a valid format with no record returns `404`, and an ID corresponding to another operation returns `409`. When the join-waitlist commit outcome is unknown, `recordId` is the waitlist record ID.

The waitlist list, detail and leave are open to member (themselves), receptionist and admin. The list returns `403` for the coach role (the count query goes through the summary route), and a member account not linked to a member profile also returns `403`; members are forced to their own records, and filtering by another person's ID does not error but only returns an empty result within their own scope. The list query parameters are `page`, `pageSize` (1–100, default 20), `memberId`, `sessionId` and `status` (`waiting`, `promoted`, `cancelled`, `closed`), sorted in the same order as the queue, with the first row being the queue head. In detail and leave, coaches and unauthorised records are uniformly handled as `404` "waitlist record not found", without leaking existence. Leaving the waitlist has no body, carries no request ID and writes no operation record: leaving a `waiting` entry succeeds, repeated calls for `cancelled` and `closed` return the current view, and `promoted` returns `409`; when the outcome is unknown, the client re-reads the detail by the waitlist ID and compares the status. The session waitlist count summary has no query parameters, and the response contains only the session ID and the current waiting count, with unauthorised and non-existent sessions uniformly handled as `404`.

Join-waitlist failures are mapped by the business rules of 16.3.2: a missing member profile, session or personal training package returns `404`; a coach joining on behalf of a member, or a member joining for another person, returns `403`; the cases returning `409` are an existing booking for the same session or a waitlist entry already in the queue (`ConflictError`), a `closed` history that does not allow joining again, an archived member, a session not in a bookable state or whose start time has arrived (`InvalidState`), a void package or a lesson date that does not apply (`LessonPackageNotEligible`), insufficient package lessons (`InsufficientLessonCredits`), a conflict with another confirmed booking (`ScheduleConflict`), a session that still has free places (`SessionNotFull`, where the caller recognises this case by `errorType` and books directly instead), and a request ID corresponding to another operation or the same ID with different content (`ConflictError`).

The card and package sale verification routes are only visible to the operator who created the request, and another person's request ID returns 404 just like a missing one; an invalid request ID format in the path returns 422 (`action` is `continue`, without `fields`). Cards in the response carry the discriminant field `originKind`: a purchased card is `purchase`, and a card given by an enabled gift rule is `gift`, each form outputting only its own fields; duration and visit cards are discriminated by `kind`. Amounts are fixed two-decimal strings, date-times are ISO strings in UTC, and dates are `YYYY-MM-DD`.

The review route family is in `src/web/routers/reviews.py` (interface tests in `tests/api/test_reviews.py`): the body of `POST /api/reviews` is `{bookingId, rating, comment}`, with `rating` a JSON integer from 1 to 5 (non-integer values such as `4.0` or `"4"` give 422), and the body does not carry `requestId`; `GET /api/reviews?memberId=&coachId=&page=&pageSize=` and `GET /api/reviews/{review_id}` return `ReviewResponse` (IDs converted to strings, times output in UTC). Allowed roles: creation is member only; lists and details are member, coach and admin, determined by `ReviewService` at the service layer, and the routes add no additional role gate (the allowed roles are written in the route function docstring). Reviews are not in the request-ID operation name set of Chapter 4: when the commit outcome is unknown, the `recordId` in the 503 verify body is used to call the detail route outside the table above to verify the primary-key detail — this is a contract refinement of result verification, not a `by-request` route. Comment length (≤ 1000 code points after stripping leading and trailing whitespace) is validated only at the service layer, and the route passes it through as-is.

Operations such as check-in, settlement, marking as read, tags and enabling/disabling return the current result or a fixed conflict according to natural primary keys, status checks or unique constraints. After a timeout, first refresh the target record; whether to retry is decided by that operation's state and input. Attendance operations have no request ID, and when the commit outcome is unknown the student roster is re-read by the booking ID and the result is verified by comparing the status fields.

The coach domain's create operation carries `requestId`, records its operation result under the `create_coach` operation name, and provides a verification route by request ID; modification and enabling/disabling do not carry `requestId`, and when the commit outcome is unknown `recordId` carries the coach ID (passed in when opening the transaction).

```json
{
  "message": "请求结果尚未确认，请查询原请求",
  "action": "verify",
  "errorType": "OutcomeUnknownError",
  "requestId": "550e8400-e29b-41d4-a716-446655440000",
  "recordId": null
}
```

| Exception class | HTTP status | action |
|---|---|---|
| Input, type or request field validation failure | 422 | continue |
| Missing identity, invalid token or invalid account identity | 401 | login |
| Role rejection | 403 | continue |
| Record not found or unauthorised detail | 404 | continue |
| Route not found or request method not supported | 404 or 405 | continue |
| Conflict, insufficient places, insufficient balance or disallowed status | 409 | continue |
| Commit outcome unknown | 503 | verify |
| Database unavailable or resource initialisation failure | 503 | exit |
| Unexpected exception | 500 | exit |

The error structure always contains `message`, `action`, `errorType`, `requestId` and `recordId`, with `null` used for optional IDs; a non-empty `recordId` is output as a business ID string. `errorType` is the exception class name, and callers that need to distinguish cases under the same status code judge by it, for example when joining the waitlist while the session still has free places returns 409 with `errorType` of `SessionNotFull`. When request field validation fails, an additional `fields: string[]` of safe field paths is provided, and the prompt uses a unified message; `fields` uses the request declaration names: request bodies and query parameters use camelCase aliases (such as `["memberId"]` and `["heightCm"]`), and path parameters use Python parameter names (such as `["measurement_id"]`). Logs, errors and OpenAPI examples hide passwords, access tokens, connection strings and full sensitive data. When the browser receives `exit` it stops the current operation and shows a service-unavailable message; the CLI ends the interaction flow per the error handling contract. The 503 response for an unknown commit outcome always outputs "the request result has not yet been confirmed; please query the original request", the same as the message in the example above, and the exception's own message is only written to the server log; responses with other status codes of 500 or above uniformly output "the service is temporarily unavailable, please contact the maintainer to check.".

### 17.6 Log Snapshots and Notification Polling

Log browsing first obtains an administrator-only snapshot ID, and subsequent pages carry the same ID and filter conditions. The API keeps the snapshot owner, fixed entries and creation instant in-process; a snapshot is valid for 10 minutes, each account keeps at most one snapshot, and a refresh replaces the old snapshot. An expired ID returns `409` with a prompt to create it again, and access by another account returns `404`. Snapshot content follows the existing redaction and size-limit rules, and snapshots are released when the process shuts down. The snapshot response carries `operations`: the deduplicated ascending list of operation names of the entries in the snapshot, for the front end's operation dropdown.

In the snapshot route family, the `LogSnapshotStore` in the store `log_snapshots.py` is created at application startup, `snapshotId` is a 32-character hex handle, and the time window of the entry query must be provided in pairs, with a one-sided window returning `422`.

The unread notification count uses the `total` of `GET /api/notifications?unreadOnly=true&page=1&pageSize=1`. When the member identity changes, the original notification query cache is cleared; periodic refreshing is managed by the front end, and the backend keeps notifications and read state. Notifications are kept permanently.
