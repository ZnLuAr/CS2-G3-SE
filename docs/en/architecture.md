# System architecture overview

This document is the architecture entry point of the gym management system, describing the system scope, runtime entry points, layering relationships, common conventions and the location of the detailed chapters. Backend fields, interfaces, SQL, transactions and permissions are governed by the [backend architecture](architecture/backend.md); browser-side pages, routes, states and API usage are governed by the [frontend architecture](architecture/frontend.md).

## Find the feature you need to do

After entering from the root README, first filter your own name and delivery category in the [feature list](../feature-list.csv), choose a feature ID, and check the status, acceptance points and dependency IDs. For entries with joint responsibility, write down in the development notes which methods each person is responsible for. Then enter the design chapters according to the table below:

| Responsibility and feature IDs | Owner | Design and code entry |
|---|---|---|
| Accounts, permissions and logs `AUTH-*`, `LOG-*` | Jiafeng YE | Backend [account permissions](architecture/backend.md#9-accounts-identity-and-permissions), [errors](architecture/backend.md#10-error-handling), [logging](architecture/backend.md#11-logging-system); `auth_logic.py`, `auth_service.py`, `src/errors/`, `src/logging/` |
| Members, cards, packages, gift cards, gym entry `MEM-*`, `CARD-*`, `PKG-*`, `GIFT-*` | Xingzhou PENG; for the sales and payment parts, collaborate with Mingjin LI according to the list | Backend [members and entitlements](architecture/backend.md#12-members-products-sales-and-entitlements-domain); `member_logic.py`, `product_logic.py`, `sales_logic.py`, `entitlement_logic.py`, `access_logic.py` |
| Payments, orders and reports `PAY-*`, `SALE-*`, `REPORT-*` | Mingjin LI | Backend [sales and payment types](architecture/backend.md#1225-sales-payment-and-gift-types), [reports and export](architecture/backend.md#138-reports-and-exports); `sales_logic.py`, `report_logic.py` and the corresponding services and repositories |
| Coaches `COACH-*`; courses and bookings `COURSE-*`, `BOOK-*` | Coaches by Weijie ZHOU; courses and bookings jointly by Weijie ZHOU and Yuxi ZHU | Backend [course booking](architecture/backend.md#13-courses-bookings-attendance-and-related-business); `course_logic.py`, `reservation_logic.py` and the corresponding services and repositories |
| Attendance settlement and reviews `ATT-*`, `REVIEW-*` | Yihao QIAN; items such as session consumption and absence are taken over by Lvzhen ZHOU according to the list | Backend [check-in and session consumption](architecture/backend.md#134-check-in-session-consumption-and-no-show), [reviews](architecture/backend.md#137-reviews); `attendance_logic.py`, `review_logic.py` |
| Body measurements `MEASURE-*`; equipment `EQ-*` | Body measurements by Tuao SONG and Mingjin LI; equipment by Tuao SONG | Backend [body measurement authorisation](architecture/backend.md#136-body-measurement-authorisation), [equipment maintenance](architecture/backend.md#14-equipment-and-maintenance); `measurement_logic.py`, `equipment_logic.py` |
| Waitlist, notifications, recommendations and background tasks `WAI-*`, `NOTIFY-*`, `REC-*`, `TAG-*`, `JOB-*` | Lvzhen ZHOU | Backend [waitlist, notifications and course recommendations](architecture/backend.md#16-waitlists-notifications-and-course-recommendations); `reservation_logic.py`, `notification_logic.py`, `recommendation_logic.py`, `src/tasks/` |
| Browser side `FE-*` and Web API `API-*` | Lvzhen ZHOU | Frontend [feature domains](architecture/frontend.md#6-feature-domains-and-feature-id-mapping), [role routes](architecture/frontend.md#3-identity-routes-and-role-entry-points), backend [Web API](architecture/backend.md#17-web-api); `frontend/src/features/`, `src/web/` |
| Basic assembly, schema and testing `SYS-*`, `ENG-*`, `TEST-*` | Coordinated by Lvzhen ZHOU, with each module completing its own verification | Backend [startup](architecture/backend.md#5-configuration-and-program-startup), [database tools](architecture/backend.md#6-database-connections-and-transactions), [verification contract](architecture/backend.md#15-schema-version-and-verification-contract); `src/app.py`, `tests/` |

The owners in the table are used for locating; the division of work, priority and status of each row are governed by the feature list. For common backend types, first read [common interface conventions](architecture/backend.md#4-common-interface-contracts), then find Logic and the corresponding Service according to [all use-case entry points](architecture/backend.md#45-all-user-use-case-entries). Each domain chapter gives the input, result, nullable fields, permissions, exceptions, transactions and SQL; after finding the target, you can tell which methods to implement and which modules to cooperate with.

For example, `MEM-01` member registration: the CLI member menu and the browser registration page (`FE-MEM-01`, via `POST /api/members`) call the same registration use case `MemberLogic.create_member`. From the input `MemberInput` and the return value `MemberView`, you can trace to the member service, the member repository and the `members` table. When completing it, check legal registration, empty name, permission refusal, retrying the same request and rollback on failure, and synchronise the list and test records. Environment preparation, specific commands and complete steps are in the [participation guide](README.md#how-to-complete-a-feature-in-the-skeleton).

## 1. System scope

The system manages members, accounts, gym cards, personal training packages, sales payments, gym entry, coaches, class schedules, bookings, waitlists, check-in, session consumption, reviews, body measurements, equipment, in-site notifications, course recommendations and business reports.

There are two user entry points: the command-line interface (CLI, the default entry point) and the independent Web entry point of the browser side. Both user entry points share the backend business use cases; background tasks obtain the right to call system use cases through internal application assembly. Interaction entries are responsible for collecting input and displaying results, and business rules and SQL are executed by services and repositories respectively. The optional terminal interface (TUI, `--tui`) is not implemented: when passed, it only outputs a message and ends with exit code 1.

The CLI main menu registers 12 entries: members, products and gym entry, courses, bookings, check-in, reviews, equipment, body measurements, reports, accounts, in-site notifications and course recommendations, displayed by role (reviews are limited to members, coaches and administrators, body measurements to members and coaches, reports to administrators and front desk, accounts to administrators, in-site notifications to members, and course recommendations to members, front desk and administrators); body measurements, payment lookup, reports and the five kinds of CSV export are under the "Body measurements" and "Reports" entries, account maintenance and log queries are under the "Accounts" entry, and login is completed before entering the main menu.

When the CLI and the Web API start, periodic tasks run in separate threads: the waitlist check runs a round every 300 seconds, and the recommendation snapshot refresh checks for refresh requests every 30 seconds; both execute immediately on startup, a failure of a single task is only logged, and when the application shuts down, it first waits for the tasks to stop.

Member and entitlement statistics read the snapshot of the current transaction, and the service generates the statistics time and the store business date. The idempotent record of member registration relies on the operation record repository (OperationRepository); for concurrent requests with the same number, Logic rolls back and, in a new transaction, replays the winner's result.

The sales use cases handle gym card and personal training package sales, verifying results by request number, and querying order lists and details; the browser side provides sale processing and order lookup. Administrators can query operation logs; failed Web requests do not write structured application logs.

Database scripts and schema checks conform to the v4 contract.

## 2. Overall layering

```mermaid
flowchart TB
    User["Members · coaches · front desk · administrators"]
    CLI["Command-line interface (CLI)"]
    Browser["Web frontend"]
    Web["Web API"]
    Job["Background tasks"]
    App["App assembly and lifecycle"]
    Logic["Logic: use-case orchestration, Session and transactions"]
    Service["Service: permissions, data scope, domain rules"]
    DB["DB: Repository, connections, transaction tools"]
    MySQL[("MySQL")]
    User --> CLI
    User --> Browser
    Browser --> Web
    CLI --> Logic
    Web --> Logic
    Job --> Logic
    App -. "assembly" .-> Logic
    Logic --> Service
    Service --> DB
    DB --> MySQL
```

Logic is the unified entry point of all business use cases, including writes, details, lists and result verification. Logic creates and closes the database Session required by the use case and decides the transaction boundaries and the order of service calls. Service receives the Session provided by the caller and checks identity, role, data ownership and domain rules. The Repository receives the same Session and performs parameter binding, SQL, locking reads, pagination and persistence. The connection pool, Session factory, transaction context, schema checks and resource release are provided by `src/db/connection.py`.

Take the sale of a lesson package as an example: the entry collects the member, the product and the request number, and Logic orchestrates the member lock, product rules, order, payment, package and gift card in one transaction; Service checks permissions, amounts and eligibility; the Repository writes to the database. Card issuance, payment collection and entitlement generation either succeed together or roll back together.

## 3. Code and documentation entry points

| Content | Location | Description |
|---|---|---|
| Application assembly | `src/app.py` | The assembly point of configuration resources, database, Logic, Service and interaction entries |
| Flow entry | `src/logic/*_logic.py` | Cross-service orchestration, Session lifecycle and transactions organised by use case |
| Domain services | `src/services/*_service.py` | Permission, data scope, eligibility, state and amount rules |
| Repositories | `src/db/*_repo.py` | Parameter binding, SQL, pagination, locks and persistence |
| Database tools | `src/db/connection.py` | Engine, session factory, transactions, schema version checks and release |
| Command-line interface (CLI) | `src/ui/` | Input, menus, operation handlers and formatting; `src/ui/tui/` is the placeholder entry contract of the terminal interface, with methods not implemented |
| Data types | `src/models/contracts.py` | Input, Query, View, Page, Actor and fixed state values |
| Exceptions | `src/errors/` | Business exceptions, storage exceptions, unknown commit results and unified error results |
| Passwords and logging | `src/security/`, `src/logging/` | Password hashing tools and log lifecycle, redaction events, snapshot contract |
| Browser application | `frontend/src/` | Vue assembly, role routes, identity and API adapters |
| Testing | `tests/`, `frontend/tests/` | Backend contract, unit, API and MySQL verification, and frontend unit and browser tests |
| Backend contract | [`architecture/backend.md`](architecture/backend.md) | Complete backend fields, methods, SQL, permissions, transactions and test matrix |
| Frontend contract | [`architecture/frontend.md`](architecture/frontend.md) | Web pages, routes, states, API usage and frontend tests |
| Feature list | [`feature-list.csv`](../feature-list.csv) | ID, module, owner, priority, status and acceptance points |
| Participation steps | [`README.md`](README.md) | Documentation entry, development steps and verification commands |

`src/db/` and `src/db/connection.py` keep their existing names. The `db` package contains both repositories and database runtime tools, distinguished by file responsibility.

## 4. Common contract summary

### Data returns

- Lists uniformly return `Page[T]`, where `items` is always a list, and an empty result returns an empty list.
- Single queries and write operations return fixed View types; failures throw project exceptions.
- Input, query and result types stay consistent in `src/models/contracts.py` and the backend chapter.
- Time is stored as UTC and converted to the store time zone for display; date ranges use the inclusive-start, exclusive-end format.
- Amounts use `Decimal` and the database `DECIMAL`; IDs are positive integers in Python and SQL, and canonical decimal strings in HTTP and TypeScript to preserve precision.

### Identity and permissions

The entry extracts the current actor (Actor) and passes it to Logic. Logic and Service together complete use-case orchestration and domain validation, and Service is the final security boundary for roles and data ownership. Members can only access their own data, coaches can only manage authorised courses and trainees, and front desk and administrators access the business scope according to the backend contract. Hidden menus, route guards and CLI menus cannot replace server-side validation.

### Transactions and request numbers

Services and repositories involved in the same atomic operation use one shared Session. Logic commits on success, and rolls back and releases resources on exception. The writes of sales, payments, card issuance, packages and gift cards share a transaction; booking and package occupancy, and session consumption and package deduction, each share a transaction. Cancelling a booking first commits the cancellation transaction, then opens a separate backfill transaction; promotion from the waitlist, the booking, package occupancy and the notification succeed together or roll back together within the backfill transaction.

Member creation, coach registration, sales, session creation and cancellation, booking and cancellation, entry, fault reports and waitlist enqueue receive a `request_id` (request number). When the commit result is unknown, first verify the original record by request number, and then decide whether to allow a retry. Check-in, read-marking, tags and state maintenance are handled according to their own natural primary keys, states or conflict contracts, and the target record is refreshed before retrying. Operation logs are recorded after the business commit; error logs hide passwords, connection strings, complete contact details and body measurement details.

## 5. Look up the architecture by feature

### Backend development

Look up the Input, View or Page, permissions, exceptions, SQL and transaction boundaries of the target feature in the [backend architecture](architecture/backend.md). The backend chapter describes the contracts of Logic, Service, the database skeleton and the Web API.

### Frontend development

Look up pages, routes, role entry points, query caching and error recovery in the [frontend architecture](architecture/frontend.md); fields, permissions, error actions and request verification refer to the backend chapter. The frontend uses feature IDs to associate with backend tasks; a page can combine features but does not change the business contract.

### Other documents

- [Documentation index](README.md): participation order, how to fill in the feature list, skeleton development steps and verification commands.
- [Project standards](project-standards.md): code, SQL, permissions, exceptions, testing and completion criteria.
- [Waitlist, notifications and recommendations](architecture/backend.md#16-waitlists-notifications-and-course-recommendations): business scope, collaboration interfaces and data contract.
