# Feature domains

Each feature domain declares its page paths, display names, descriptions and role scopes in `routes.ts`, and the page components, API types, request functions and queries all live within the owning domain; the shared assembly registers the declarations with Vue Router, paths with a `page` loader render the feature page, and paths with `navigation: false` do not appear in the sidebar. The authentication domain calls the backend authentication paths and provides the login form and identity state. A path without a `page` loader (only the payment records page `/front/payments`) renders the shared placeholder block "Related feature not implemented".

| Directory | Responsibility |
|---|---|
| `auth/` | Login, logout and identity restoration |
| `accounts/` | Administrator account management: account list and details, creation, deactivation, profile linking and transfer |
| `members/` | The member `/profile` own profile and staff creation, query and management; the member list page (`/front/members`, `/admin/members`), the member detail page (`/front/members/:memberId`, a page shared with the member's `/profile`), the member creation page (`/front/members/new`) and the member profile edit page (`/front/members/:memberId/edit`), with the latter two shared by the front desk and administrators; `api.ts` provides `listMembers`, `getMember`, `createMember(input, requestId)`, `getMemberByRequest`, `updateMember` and the response body check `isMemberView`, `listQuery.ts` converts between the address-bar query and the API parameters, `validation.ts` does frontend validation of creation input and gives the comparison criteria for profile edits, `savedNotice.ts` stores the one-time marker handed to the detail page after a successful save (read once and cleared by the detail page; when the navigation does not land on the detail page the edit page clears it with the credentials present when the marker was left, without touching a marker left by a later save), and `components/MemberCard.vue` is the member card shared by the detail page and the creation result |
| `products/` | Cards, packages, entitlements and gift-card rules |
| `sales/` | The member `/orders`, `/orders/:orderId` and staff sales processing, order query and entry registration |
| `courses/` | Coaches, courses, venues, sessions, rosters and ending sessions |
| `reservations/` | Own or on-behalf bookings, waitlists and waitlist counts |
| `attendance/` | Members' own check-in, front-desk check-in on behalf, and coaches' or administrators' session settlement and correction |
| `reviews/` | Member reviews, coach session reviews and administrator queries |
| `measurements/` | Own body measurements and coach-authorised entry and query |
| `equipment/` | Equipment query, fault reports and maintenance |
| `reports/` | Business statistics and CSV export |
| `operation-logs/` | Administrators querying masked runtime logs by a fixed snapshot |
| `notifications/` | Own notifications and read state |
| `recommendations/` | Course recommendations for oneself and for a selected member |

Domain APIs use HTTP `camelCase` fields. Business IDs keep the `EntityId` decimal string, nullable fields use `null`, and lists use `Page<T>`. Query keys include the current account, the target and the normalised filter conditions, and the query cancellation signal is handed to the shared client; after a successful write, the relevant domain's queries are refreshed.

Domain API adapters are provided through `provide/inject`: for example, the members domain exports `memberApiKey` and `createMemberApi(client)`, assembled by `app/createApplication.ts` with the shared client and obtained by components with `useMemberApi()`; unit tests supply mock objects directly. List pages write filters and pagination into the address-bar query (`router.replace`), TanStack Query's query keys carry the normalised parameters, and when paging, `keepPreviousData` keeps the previous page and shows "Updating…" between the filter bar and the table.

Page components do not hard-code colours: all styles come from the global classes and CSS variables in `app/styles.css` (see the [frontend guide](../../README.en.md#design-system)). List-type pages can reuse `Scoreboard` (the scoreboard strip at the top: total, page number, filter summary), `PaginationBar`, `StatusBadge` and the four state blocks in `shared/components/`; the state blocks (`LoadingState`, `EmptyState`, `ErrorState`, `NotImplementedState`) carry the text and action slots for loading, empty, error and not-implemented.

Business forms with a `requestId` save the frozen input and the original request number for the current tab according to the architecture contract; logging out or switching accounts clears the current page and caches, and pending records are stored isolated by operator. Records are managed by the store in `shared/pendingCommands.ts`, each operation is registered in `app/pendingOperations.ts` (input validation, banner text, handling page), and the shell banner lists the records on that basis and offers a "Handle" entry; when the page submits it writes the record to storage before sending the request, and when the result is unknown it only verifies by ID or retries with the same ID. The member creation page (`MemberCreatePage.vue`) is registered in the same way. The member check-in entry is served by `/bookings`, front-desk check-in on behalf by `/front/bookings`, and ending sessions by the session pages of coaches and administrators, reusing the attendance and session APIs.

Feature scope, owners and delivery status are in the [feature list](../../../docs/feature-list.csv), and inputs, outputs and permissions follow the [frontend architecture](../../../docs/en/architecture/frontend.md) and the [backend API contract](../../../docs/en/architecture/backend.md#17-web-api).
