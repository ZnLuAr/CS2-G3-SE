# 浏览器前端

本目录提供 Vue 3、TypeScript 和 Vite 浏览器应用，包含应用外壳（按角色分组的侧栏、顶栏与待核实横幅）、登录表单、身份恢复、角色导航、会员列表页、会员详情页、会员建档页、会员资料修改页、订单查询页（会员侧为“我的订单”）和订单详情页、销售办理页、健身卡与课包的权益列表页和详情页、管理员账号管理页、会员的通知页、我的体测页、会员体测页（教练侧）、课程安排页、课次详情页、我的课表页、课程管理页、场地管理页、我的预约页、预约办理页、我的候补页、课次候补人数页、候补办理页、到课记录页、到课管理页、学员名单页、前台入场登记页、赠卡规则列表、新建、详情与替换页、会员提交评价与评价列表页、课程推荐页（会员与前台）、管理员经营统计页、排课管理页与日志浏览页，以及公共加载、空结果、错误、分页、提示条、表单字段、确认对话框、会员选择器和占位组件。认证请求连接后端 `/api/auth/login`、`/api/auth/me` 和 `/api/auth/logout`，会员列表请求连接 `GET /api/members`，详情与修改资料请求连接 `GET /api/members/{memberId}` 与 `PUT /api/members/{memberId}`，建档请求连接 `POST /api/members` 与 `GET /api/members/by-request/{requestId}`，订单列表请求连接 `GET /api/sale-orders`、订单详情请求连接 `GET /api/sale-orders/{orderId}`，销售办理请求连接 `POST /api/sales/gym-cards`、`POST /api/sales/lesson-packages`、`GET /api/sales/{kind}/by-request/{requestId}` 与两条候选产品列表接口，通知请求连接 `GET /api/notifications`、`POST /api/notifications/{notificationId}/read` 与 `POST /api/notifications/read-all`，权益页面连接 `GET /api/gym-cards`、`GET /api/lesson-packages` 及其详情与作废路径和 `GET /api/members/{memberId}/gym-membership` 资格摘要；体测请求连接 `/api/measurements`（历史、详情、对比与录入），课表与课次请求连接 `/api/sessions` 与 `/api/coaches/{coachId}/sessions`，预约请求连接 `/api/bookings`（创建、列表、详情、取消与按请求编号核实），候补请求连接 `/api/waitlist` 与 `GET /api/sessions/{sessionId}/waitlist-summary`，课程模板、教练与场地管理请求连接 `/api/courses`、`/api/coaches` 与 `/api/rooms` 路由族；评价请求连接 `/api/reviews`（列表、提交与详情），课程推荐请求连接 `GET /api/recommendations`，经营统计与导出请求连接 `/api/reports/*` 四张报表和 `/api/export/{kind}`，排课管理请求连接课次的创建、按请求编号核实、取消与结束路径（`POST /api/sessions`、`GET /api/sessions/by-request/{requestId}`、`POST /api/sessions/{sessionId}/cancel`、`POST /api/sessions/{sessionId}/complete`），日志浏览请求连接 `POST /api/log-snapshots` 与 `GET /api/log-snapshots/{snapshotId}/entries`；其余业务页面显示“相关功能未实现”。后端认证 Logic 已实现，真实登录、会员列表、详情、建档、修改资料、账号管理、权益查询、通知、销售订单与销售办理、体测、课程与课表、场地、预约与候补、评价、课程推荐、经营统计、排课与日志浏览的真实联调待执行；这些页面目前只用测试里的模拟响应验证。

## 安装与运行

准备 Node.js 20.x（至少 20.19）、22.x（至少 22.12）或 24 以上版本，并使用 Node.js 自带的 npm。以下命令在仓库的 `frontend/` 目录执行；依赖版本由 `package-lock.json` 固定。

已验证的安装、检查命令：

```powershell
npm ci --cache ../tmp/npm-cache
npm run build
npm test
```

`build` 先进行 TypeScript 类型检查，再把静态资源输出到 `dist/`。`test` 使用 Vitest 执行单元、组件和角色路由测试。

开发服务器命令已验证可启动：

```powershell
Copy-Item .env.example .env.local
npm run dev
```

打开 `http://127.0.0.1:5173`，应进入登录页。开发服务器默认把 `/api` 请求代理到 `http://127.0.0.1:8000`。按后端参与说明准备数据库、环境变量和 API 服务后，再执行真实认证联调。

`.env.local` 中，`API_PROXY_TARGET` 设置开发代理目标，`VITE_API_BASE_URL` 设置浏览器请求基址，默认 `/api`。跨域直连时，将后者设为包含 `/api` 的完整 URL，并在后端配置允许的浏览器来源。`VITE_` 开头的配置会进入浏览器资源，应只填写公开配置。

## 目录与职责

| 目录 | 职责 |
|---|---|
| `src/app/` | 装配 Vue、路由、Pinia 身份状态、待核实记录存储和 TanStack Query 查询缓存，展示全局错误；`App.vue` 是外壳布局，`styles.css` 存放设计令牌与样式类，`pendingOperations.ts` 登记每个带请求编号的操作（输入校验、横幅文案、处理页） |
| `src/shared/api/` | Axios 请求客户端、Bearer 身份头、请求取消、HTTP 错误和公共类型 |
| `src/shared/pendingCommands.ts`、`src/shared/requests.ts` | 待核实记录存储（按账号、操作与请求编号隔离的 `sessionStorage` 键，启动时读入，损坏记录忽略）与请求编号的生成、格式校验 |
| `src/shared/components/` | 顶栏与侧栏、记分牌条、状态徽章、分页条、提示条、表单字段外壳、确认对话框、待核实横幅，以及加载、空结果、错误和“相关功能未实现”状态块 |
| `src/shared/navigation.ts`、`src/shared/format.ts` | 按角色的侧栏分组与各角色首页；时间格式化与列表联系方式脱敏 |
| `src/features/` | 按功能域组织页面、API 适配、查询与路由声明；权益功能域 `src/features/products/entitlements/` 的 `api.ts` 与 `listQuery.ts` 适配健身卡与课包接口和地址栏查询，`components/` 提供筛选面板、状态徽标与健身卡表格，`pages/` 提供健身卡与课包的列表页和详情页 |
| `tests/unit/` | Vitest 单元、组件、身份恢复、缓存清理、路由、待核实记录、请求编号、建档输入校验与修改资料的比较口径、会员列表页、详情页、建档页、修改页、订单查询与详情页、销售办理页、账号管理页、通知接口、通知页、未读数轮询、产品管理页、赠卡规则页、课表页、课次详情页、排课管理页、权益功能域的接口适配、查询解析、列表页与详情页和设计令牌规则测试 |
| `tests/e2e/` | Playwright 浏览器测试（外壳与窄屏顶栏、会员列表、详情、建档、修改资料、归档与恢复、账号管理、订单查询与详情、销售办理、通知、产品管理、权益、赠卡规则、器械、教练管理、体测、课程模板管理、场地管理、课表、排课管理、预约、候补、到课、入场登记、评价、课程推荐、经营统计、日志浏览与设计系统，共 29 个用例文件）；使用模拟网络的用例名称以 `mock` 开头 |

身份凭据保存于当前标签页的 `sessionStorage`。页面刷新后先调用 `/auth/me` 复核身份，再进入角色页面；身份失效、退出或切换账号会取消旧请求并清除私有查询缓存，登录、身份恢复与退出操作的迟到结果在清理后不再生效。侧栏按角色分组提供业务入口：当前页高亮，已实现的入口正常显示，未实现的入口只变暗、仍可点击；顶栏显示页面标题、角色、账号和退出按钮。权限由后端校验。

开发服务器不提供假数据：登录后的页面请求真实的 `/api`，页面行为由测试用例里的模拟响应验证（见[前端测试](tests/README.md)）。

API 详情使用固定对象类型，列表使用 `Page<T>` 分页结构，可空字段保留 `null`。业务 ID 通过 `EntityId` 保留规范正十进制字符串，范围为 `1`～`9223372036854775807`；Actor、路径和错误 `recordId` 使用相同规则，计数与分页保留 `number`。金额使用两位小数字符串，时间和错误动作按后端合同接入。新增领域页面时，在所属 `features/` 目录添加类型、API 和组件；列表缓存按当前账号、目标与查询条件区分。

领域表单接入时，带 `requestId` 的命令按[前端架构](../docs/architecture/frontend.md#4-api-调用约定)保存当前标签页内的待核实记录，刷新后外壳按当前账号恢复待核实横幅，进入对应的处理页（会员建档页、该器械的报修页）时接管记录并按请求编号核实。记录由 `src/shared/pendingCommands.ts` 的 Pinia store 管理（键 `gym.pending.{账号}.{操作}.{requestId}`，记录冻结输入与保存时间，与登录凭据放在同一个 `sessionStorage`），每个操作在 `src/app/pendingOperations.ts` 登记输入校验、横幅文案与处理页，外壳的待核实横幅按当前账号列出记录并提供“去处理”入口。会员建档页与器械报修页已按同样方式登记（报修记录带器械编号，横幅的“去处理”按它拼出该器械的报修页地址；在别的器械的报修页上，这件器械的横幅照常显示）；其他领域表单接入时按同样方式登记。

会员列表页（`src/features/members/`）由前台 `/front/members` 和管理员 `/admin/members` 共用：筛选条件与分页同步到地址栏，联系方式在列表里脱敏，时间按浏览器时区显示并在页脚注明；会员详情页 `/front/members/:memberId` 与会员的 `/profile` 已实现（会员卡、键值面板、“关联业务”入口名称，“修改资料”只对前台与管理员显示）；会员建档页 `/front/members/new` 已实现（前端校验、请求编号先写入待核实记录再提交、结果未知时按编号核实或用同一编号重试、422 字段错误行内显示、离开确认，“查看详情”进入详情页、“继续建档”回到空表单）；会员资料修改页 `/front/members/:memberId/edit` 已实现（从详情页进入并回填原值，后台刷新失败时保留表单与草稿并提示重试，前端校验后 `PUT /api/members/{memberId}`，成功回详情页显示一次“资料已保存”并刷新详情与列表缓存（保存还在途时用户已在离开确认里选了“放弃”的除外：保存成功后不再回详情，页面直接进入已保存状态，用户确认的那次导航照常进行），422 字段错误行内显示，结果未知时按会员编号取最新值与发出 `PUT` 时记下的提交值、原值做三方比较——视为已保存、没有保存或被他人修改并提供“载入最新值”，核实本身失败时锁定表单只留“重新确认”（此时确认离开或换会员会让原会员的详情与列表缓存失效，失效前先取消在途读取、不触发本页重取），有未保存修改或修改已发出时离开确认，同样的状态下刷新或关闭标签页由浏览器自带的离开确认拦截（已确认离开、保存成功后回详情、档案已不存在、表单干净且空闲时不拦）；页面卸载、换到另一名会员或登录账号已变后不再写详情缓存，只让原会员的详情与列表缓存失效（迟到的网络错误、畸形响应与核实失败同样失效，被服务器明确拒绝的 422、403、404 迟到响应不改任何缓存），请求在途期间详情缓存被后台刷新写过时不覆盖只失效、结论照常（核实的比较只用核实读数，读数与请求在途期间写进缓存的档案对不上时自动再读一次；自动再读一次取回的读数不是提交值、又与之后写进缓存的档案对不上时不按普通比较下结论，与核实失败一样进入“未得出结论”，锁定表单只留“重新确认”；“载入最新值”回填详情缓存里当前的档案），回详情的跳转没走成时留在表单显示保存后的值与绿条说明（只清掉自己留下的那一次“资料已保存”标记；`PUT` 在途期间详情缓存被写过时改为按编号重读，重读失败、返回的响应体不是会员对象或读数与重读期间写进缓存的档案对不上时，页面只读、显示带“重新确认”的黄条，不显示保存后的值与绿条），换到另一名会员的修改页同样先确认并丢弃上一名会员的草稿，保存成功回详情前先收掉还没回答的换会员确认）。

权益功能域（`src/features/products/entitlements/`）提供健身卡与课包的查询与作废页面：会员视角查本人，员工视角先经选择器面板或地址栏 `memberId` 定位会员，页面标题与筛选面板的称谓按视角取词（员工不带“我的”，列表路由带 `staffTitle`）；列表页的筛选与分页同步到地址栏，表格没有单独的操作列（整行与名称链接进详情），详情页展示条款快照、来源明细与剩余次数或余额，顶部有返回入口（员工带 `memberId` 回同一会员的列表），持卡人一栏员工视角按编号另查会员详情显示“姓名（编号）”（查不到只显示编号，作废确认正文同样带姓名）；管理员作废走确认对话框、课包被预约占用时 409 显示服务端拒绝原句、结果未知时按编号重读详情核实，提示旁的“重新核实”只做查询；会员详情页上方另显示健身资格摘要，“关联业务”里的权益两行换成进入权益列表的链接。页面布局与部件用 `styles.css` 权益小节的样式类：列表页按 0.618 : 1 分栏的 `.entitlements-layout`（筛选列 `.entitlements-side`、列表列 `.entitlements-main`；1200px 起两栏，以下折成单列，选人态左栏最小 408px）、筛选面板 `.entitlement-filters` 与连体分段 `.entitlement-filters__seg`、定位会员面板 `.entitlements-picker`、员工视角的上下文条 `.entitlements-context`、课包余额分段 `.entitlement-balance`、折卡片时带列名的 `.entitlement-table`、单列排布的详情纸面 `.sheet.detail--entitlement`，以及会员详情页的资格摘要条 `.entitlement-summary`。

入场登记页（`src/features/sales/entries/`，路由 `/front/entries`，前台与管理员）按「定位会员 → 核实今日记录 → 选择来源提交 → 核实未知结果」四段组织：未定位会员时左栏是共用建档页的会员选择面板，地址栏 `memberId` 可直接进入，会员详情读取失败时显示错误态：404 为「没有找到这名会员」且不提供重试，其他错误显示原因与重试；已定位时左栏显示资格摘要与健身卡入口，右栏先查今日记录——已有记录时只展示首次入场结果，同日不再提供登记；尚无记录时列出与资格名单交集后的期限卡、次卡候选（次卡注明入场扣减 1 次），当日预约来源在预约查询接口合入前显示占位说明。提交前把带请求编号的命令写入待核实记录再发送；明确被拒时显示后端原句并恢复表单，改选来源后按新请求编号重试；结果未知时停在待核实面板，只提供按请求编号的只读核实（200 显示「找到入场记录」、404 显示「本次登记未建立」），其他页面的待核实横幅提示「入场登记结果待核实」并跳转本页。布局沿用权益页的 0.618 : 1 双栏与 `styles.css` 入场登记小节的样式类。

销售订单查询页（`src/features/sales/`）由前台与管理员的 `/front/orders` 和会员的 `/orders`（我的订单）共用：筛选（员工态含会员编号、种类分段、操作者编号与起止日期，会员态只有种类与日期、服务端只查本人）与分页同步到地址栏，日期窗口按含首尾的自然日填写、发送时结束日期加一天对齐后端前含后不含的口径，列表只显示编号、不另发请求拼姓名，空库与筛选无结果分开提示；订单详情页 `/front/orders/:orderId` 与 `/orders/:orderId` 共用，串联订单头、销售项目、付款、产生的健身房卡（期限卡显示服务端算出的生效期与生效策略、次卡显示总次数与剩余次数、来源区分购买与赠送）、私教课包（不设期限显示“长期”）与赠送记录，前台与管理员可从详情进入会员档案，订单不存在或越权查看统一按“订单不存在”空态处理并提供按入口的返回链接。

通知页（`src/features/notifications/`）只对会员开放，地址 `/notifications`，从顶栏的“通知”入口（带未读数数字牌，每 30 秒刷新）或侧栏进入。“全部 / 未读”页签、每页条数与页码写入地址栏，页码超出范围时回到第 1 页；单条“标为已读”成功后重新拉取列表，不做乐观更新；“全部标为已读”先经确认对话框，再按后端实际更新的条数提示；首次加载失败显示错误态与“重试”。

销售办理页 `/front/sales` 由前台与管理员共用：左辅列显示所选摘要与销售待核实笔数，右主列按“选会员（公共 `MemberPicker`）→ 单选在售候选产品（产品种类分段切换健身房卡与私教课包，候选取在售第一页）→ 金额与付款方式”三步渐进出现，金额与生效期只在服务端计算、页面不推算，三项选齐后“确认销售”先弹摘要确认对话框再提交（提交前把请求编号与冻结输入写进待核实记录）。成功后结果面板展示订单、付款与产生的权益（售课包按赠送记录逐张列出赠卡生效期）；结果未知时自动按编号核实——查到进结果面板、404 停在待核实面板（可稍后再查或“按原内容重试”，重试复用同一编号与同一载荷，不产生第二笔销售）、409 清记录回表单，核实自身失败保留记录并提示稍后再查；明确被拒绝时恢复表单、保留已选并显示后端原句。进入页面时若已有本账号的销售待核实记录，收养最早一条自动核实一次（只发查询不重发提交），处理完再收养下一条。表单有未提交内容时离开先确认，提交在途、待核实与结果面板阶段直接离开。

预约功能（`src/features/reservations/`：`api.ts`、`listQuery.ts`、`validation.ts`、`routes.ts`，页面 `pages/MemberBookingsPage.vue` 与 `pages/FrontBookingsPage.vue`，组件 `components/` 下的 `BookDialog.vue`、`BookingCancelDialog.vue`、`BookingStatusBadge.vue`、`BookingTable.vue`）：会员在我的预约页 `/bookings` 按状态与日期分页查看本人预约，行内提供取消与签到（按预约状态与课次时间给出），预约与取消的结果未知按请求编号核实；课次详情页给会员提供预约动作区，满员课次同样显示「预约」，提交后由后端拒绝并说明；前台预约办理页 `/front/bookings` 左栏选会员后代预约、右栏筛选查询预约记录并提供代取消与代签到，两栏布局在 1280 视口以下折成单列。请求连接 `POST /api/bookings`、`GET /api/bookings`、`GET /api/bookings/{bookingId}`、`POST /api/bookings/{bookingId}/cancel` 与 `GET /api/bookings/by-request/{requestId}`；签到调用 `POST /api/bookings/{bookingId}/check-in`，这条路由属于到课功能。这些页面目前只用测试里的模拟响应验证，待真实联调。

## 设计系统

视觉方向是「运动表现 / 记分牌」：炭黑导航轨、骨白工作区、电光青柠信号色（只做填充和大面积形状，上面压黑字）和窄体记分牌数字；主题落在记分牌条、会员号牌和跑道斜线上，不用插画或表情符号。规则都写在 `src/app/styles.css`，页面组件只做三件事：用全局样式类、用 `var(--…)` 变量、给数字加 `.num` 类。

- 令牌：颜色、字体、字号、间距（8 的倍数）、圆角（4px / 8px）和固定尺寸（侧栏 248px、顶栏 72px、表格行 48px、控件 44px）都是 `:root` 里的 CSS 变量；`[data-theme="dark"]` 覆盖深色值并切换 `color-scheme`。组件里不写 hex、`rgb()`、`data-theme` 选择器或外链资源，单元测试 `tests/unit/design-tokens.test.ts` 逐个读取组件源码核对。
- 页面网格 `.page` 的列定义改为 `minmax(0, 1fr)`，网格项可以收缩到容器宽度，不再被表格的最小内容宽撑开；列表面板（`.table-block`）里的表格出现超长值时只在面板内横向滚动，不会把记分牌、筛选条、分页条一起撑宽、让整页横向滚动；更深的嵌套网格需要各自带同样的列定义。
- 深色主题：在 `<html>` 上设置 `data-theme="dark"` 即生效；号牌、分段控件选中项和分页当前页在深色下反转为浅底深字。切换界面与记住偏好尚未实现。
- 字体：中文走系统无衬线；数字用 `@fontsource/barlow-condensed`（SIL Open Font License）随构建打包的 600 / 700 两个字重，`src/main.ts` 里的两行导入是字体包唯一的导入点（同一单元测试核对），删掉后数字回退到 Bahnschrift 或系统无衬线。页面不请求外部字体。
- 窄屏：≤1023px 侧栏收进抽屉（打开期间内容区带 `inert`，Tab 与 Shift+Tab 只在抽屉的链接之间循环，Esc 或遮罩关闭并把焦点还给菜单按钮），记分牌折成两行（条纹跑道贯穿两行，成员格独占第一行，「每页」与「筛选」并排在第二行），加载与翻页期间整条高度不变（最小高度 192px）；≤767px 隐藏搜索框里的「回车」键帽；≤719px 筛选条纵向堆叠、表格行变卡片、记分牌改折成一行。
- 无障碍：正文对比度 ≥ 4.5:1、图形 ≥ 3:1；可聚焦元素有 2px `:focus-visible` 环（浅色面墨黑；炭黑侧栏与登录页左栏用青柠，分段控件选中项取当前文字色；「跳转到内容」的落点 `#main-content` 也画环）；`prefers-reduced-motion: reduce` 时关闭全部过渡与动画；一页只有一个 `.btn-primary`（空库时“建档”在空状态块里，筛选条上的降为次按钮）；一页只有一个 `h1`，状态页（无权访问、服务暂时不可用、页面不存在）也带标题，没有外壳时给读屏软件渲染隐藏的 `h1`。

新增页面时沿用 `styles.css` 里已有的类（`.sheet`、`.data`、`.btn*`、`.input`、`.select`、`.seg`、`.state`、`.loading`、`.field`（标签 / 必填标记 / 帮助 / 错误说明 `.field__label`、`.field__hint`、`.field__error`）、`.form`、`.form__legend`、`.form__context`（修改资料表单的号牌与姓名行）、`.form__actions`、`.form-state`（修改资料表单上方的刷新失败提示，与表单同宽）、`.result-block`、`.notice`（`--ok` / `--warn` / `--err` / `--info` 四种语义色）、`.dialog`、`.form-error`、`.roster-actions`（学员名单动作单元格的按钮组，flex 换行布局）），课程推荐页另有 `.rec-*` 分节（摘要行 `.rec-summary__*`、推荐卡 `.rec-card__*`、前台上下文标签 `.rec-member`、选会员面板 `.member-picker__*`，见 `styles.css` 的「课程推荐」分节），预约功能域另有 `.booking-layout`（前台预约办理页的两栏，1280 视口以下折成单列）、`.booking-col`、`.booking-context`、`.booking-panel`、`.booking-filters`（筛选条，日期字段用 `.field--date` 修饰类限宽 320px）、`.booking-table`、`.booking-actions`，候补功能域另有 `.waitlist-table`（我的候补与前台候补队列的表格列宽与窄屏折卡片）、`.waitlist-summary-table`（教练课次候补人数页的人数列）、`.waitlist-intro`（页首平实说明）；缺样式先加令牌和类，不在组件里补颜色。表单页用 `shared/components/` 的 `FormField`（标签、帮助、错误说明与 `aria-*` 的连接）、`NoticeBar`（提示条，错误变体是 `role=alert`）和 `ConfirmDialog`（原生 `<dialog>` 的确认框）拼装。`tests/e2e/design-system.spec.ts` 在真实渲染结果上核对这些数字，改令牌后要让它继续通过。

产品管理页面新增的 `product-` 前缀类：`.product-type-seg`（两级分段容器，类别与种类上下排布）、`.product-filters`（筛选条，搜索框限宽）、`.product-table`（列宽：`c-name` 名称 / `c-kind` 种类 / `c-price` 价格 / `c-terms` 条款 / `c-sale` 销售状态，窄屏折卡片时带 `data-label` 前缀）、`.product-detail-grid`（详情两栏 1200 起按 0.618 : 1，更窄单栏）、`.product-identity`、`.product-identity__name`、`.product-identity__meta`、`.product-identity__id`（标识区）、`.sheet.detail--stack`（详情左纸面单列，标识区与键值表上下堆叠）与 `.product-actions-panel`、`.product-actions`、`.product-action`、`.product-action__label`、`.product-action__state`（启停操作区）。

赠卡规则页面新增的 `gift-` 前缀类：`.gift-filters`（筛选条，触发产品与启用状态两个条件）、`.gift-filter-error`（筛选条上的行内错误）、`.gift-table`（六列列宽合计约 688px，1024 宽工作面内放下，浏览器用例断言表格面板无横向溢出；窄屏折卡片时带 `data-label` 前缀）、`.gift-detail-grid`（详情两栏 1200 起按 0.618 : 1，更窄单栏）、`.gift-actions-panel`、`.gift-actions`、`.gift-actions-note`（启停操作区；标签与状态行沿用 `.product-action__label` / `.product-action__state`，不另设 `gift-` 类）、`.gift-history`、`.gift-history__title`、`.gift-history__current`、`.gift-history__here`（版本记录列表）、`.gift-terms`、`.gift-terms__pair`（条款字段组与键值行）、`.gift-readonly`（触发课包只读展示）、`.gift-picker`、`.gift-picker__search`、`.gift-picker__picked`、`.gift-picker__note`、`.gift-picker__list`、`.gift-picker__row`（含 `--selected` / `--disabled` 修饰类）、`.gift-picker__name`、`.gift-picker__id`、`.gift-picker__terms`、`.gift-picker__badges`（产品选择器）与 `.gift-policy`、`.gift-policy__option`、`.gift-policy__note`（生效策略单选组）。

## 浏览器测试

Playwright 测试运行真实浏览器，覆盖登录页、404 与状态页标题、角色拒绝，以及模拟认证响应后的刷新复核、大整数账号显示、会员资料和订单导航、401 与退出服务不可用反馈；`members-list.spec.ts` 用 `page.route()` 拦截 `/api/members`，覆盖外壳分组、未实现入口变暗、各角色首页、会员列表的表格与脱敏、筛选写入地址栏与刷新还原、空结果、加载失败与重试、403 提示；`member-detail.spec.ts` 拦截 `/api/members/<编号>`，覆盖从列表进入详情、404 与返回入口、加载失败与重试、数据过期后后台刷新失败时保留资料并提示重试、会员 `/profile` 与非法编号；`member-create.spec.ts` 拦截 `POST /api/members` 与 `/api/members/by-request/{requestId}`，覆盖建档成功与继续建档、422 字段错误、503 `verify` 自动核实、结果未知后的待核实面板与同编号重试、刷新后的待核实横幅与“去处理”、核实 409、离开确认对话框与管理员返回入口；`member-edit.spec.ts` 拦截 `GET / PUT /api/members/<编号>`，覆盖从列表与详情进入、保存成功回详情页提示一次“资料已保存”（刷新后消失）、422 字段错误、503 `verify` 与网络中断后自动核实的三种结论、“载入最新值”、离开确认（页面链接与浏览器后退）与刷新时 `beforeunload` 确认；`sale-orders.spec.ts` 拦截 `GET /api/sale-orders` 与 `GET /api/sale-orders/<编号>`，覆盖订单查询的种类与日期筛选写入地址栏（发出的结束日期加一天）、刷新还原与翻页写回页码、订单详情串联付款、产生的卡、课包与赠送记录、会员只查本人且没有员工筛选与档案入口、订单不存在空态与返回；`accounts.spec.ts` 拦截 `/api/accounts**`，覆盖账号列表渲染与筛选还原、详情面板开合、创建与停用的确认对话框、关联 POST 与移交 PUT；`bookings.spec.ts` 拦截 `/api/bookings` 相关接口，覆盖我的预约列表与状态筛选、课次详情预约成功与满员拒绝、取消预约、预约结果未知待核实面板、前台代预约与筛选、前台代取消与代签到、会员签到入口；`notifications.spec.ts` 拦截 `/api/notifications` 下的列表、单条已读与全部已读请求，覆盖通知页加载渲染、未读页签参数与空态、顶栏未读数与非会员没有入口、单条标为已读成功与 404、请求中断的结果未确认提示、全部已读经确认后显示实际更新数、没有未读时的提示、首次加载失败重试；`products.spec.ts` 拦截 `/api/gym-card-products` 与 `/api/lesson-package-products` 两个域的列表、详情、编辑与启停接口，覆盖产品列表的分页筛选与地址栏同步、课包页签与「长期有效」条款、期限卡与次卡的详情差异（赠送状态行与开关）、新建期限卡与新建课包（价格补足两位、留空天数发 `null`）、修改条款的结果块、停售确认对话框、409 保留原状态与后端原句、创建结果未知的两条核对路径（无编号时按名称查列表的 found 面板与「返回修改」后的显式新提交；503 `verify` 带编号时按编号核对进「产品已创建」确认面板）与非管理员的路由守卫；`gift-rules.spec.ts` 拦截 `/api/gift-rules` 族接口（列表与创建共用路径，按请求方法区分；详情、替换与启停按路径区分），覆盖规则列表的筛选写地址栏与空库文案、新建页的候选目录过滤与提交体、创建 503 无编号的未核对面板、详情页的条款与历史版本、替换页的触发课包只读与替换 503 带编号自动核对、启用撞并存 409、停用确认与结果未知自动核对、非管理员的路由守卫；`scheduling.spec.ts` 拦截课次、候选与名单接口，覆盖排课管理页的列表与筛选、创建课次的请求体形状与时区换算、撞期保留输入、结果未知进入待核实面板、取消课次确认对话框的已约人数与结束课次仍有学员时的提示；`reviews.spec.ts` 拦截 `/api/reviews`（列表与提交共用路径）与 `/api/reviews/<编号>`，覆盖会员提交成功与前端校验、核实 404 的待核实面板与按原内容重试、409 两种提示、教练课次评价列表、管理员编号筛选、前台被路由守卫拦截，以及长留言在多宽度下无横向滚动；`recommendations.spec.ts` 拦截 `/api/recommendations`，覆盖会员推荐卡渲染与课次详情链接、空状态、加载失败与重试、显示数量写地址栏、前台按姓名搜索选择会员、404 与重新选择会员、从课次详情经“返回课程推荐”回推荐页；`reports.spec.ts` 拦截 `/api/reports/*` 与导出接口，覆盖四张报表渲染与默认范围参数、筛选与翻页写回地址栏、导出成功提示条、超限 422 警告、网络失败重试与 403 保留已加载报表；`logs.spec.ts` 拦截 `POST /api/log-snapshots` 与条目接口，覆盖自动建快照后渲染、展开详情、筛选写地址栏、条目 409 失效提示与“重新创建”、390 宽长调用帧折行与表格行键盘展开；`design-system.spec.ts` 在 1440 / 1024 / 390 三种宽度下核对无横向滚动、每页一个 `h1`、行高与 44px 触控目标、抽屉开关与焦点归还、抽屉打开后放大到桌面布局时收起、记分牌内容、一页一个主按钮、焦点环（含「跳转到内容」的落点）、浅色与深色主题的计算对比度、减少动效和字体随包、低调按钮的底色与对比度、窄屏筛选标签不折行，并核对建档页与修改页的字段排布、提示条与错误行的对比度、通知页的条目布局与两主题对比度、入场登记页的来源单选行高与 0.618 : 1 分栏，以及赠卡规则列表页（表头与徽标对比度浅深两主题、1024 宽表格面板内无横向溢出）、详情页（停用为 `.btn-danger`、条款区 0.618 : 1 分栏与 900 宽单列）和新建页（选择行、策略项与搜索框 ≥ 44px、行内错误可读），以及我的预约页、前台预约办理页与课次详情页预约面板的核对项；`entries.spec.ts` 拦截 `/api/entries` 族与会员详情、资格摘要、健身卡列表三个初始加载接口，覆盖选择次卡登记并显示扣减后余额、同日重复入场展示首次记录、结果未知按请求编号核实、核实未建立后重新登记、无可用来源空态与待核实横幅跳转；`shell.spec.ts` 另有窄屏抽屉打开期间背景 `inert`、Tab 与 Shift+Tab 只在抽屉内循环的用例。认证、会员列表、账号管理与详情、建档、修改资料、通知、产品管理、赠卡规则、销售订单、预约、排课、评价、课程推荐、经营统计与日志浏览接口响应均使用模拟网络；真实认证和业务流程的端到端验收随后端实现与数据库联调执行。

本机已安装 Microsoft Edge 时，下列 PowerShell 命令已验证：

```powershell
npm run dev
```

保持开发服务器运行，在另一终端切换至 `frontend/` 目录后运行：

```powershell
$env:PLAYWRIGHT_CHANNEL = 'msedge'
npm run test:e2e -- --workers=1
```

测试会复用 `http://127.0.0.1:5173` 的本地 Vite 服务。结束后可在运行服务的终端按 Ctrl+C 关闭。

在 Windows 上运行浏览器测试时，使用两个终端分别启动 Vite 和 Playwright，可独立管理服务生命周期。

其他环境先安装 Playwright 的 Chromium 后，启动 `npm run dev` 并在另一终端运行浏览器测试。以下安装命令已提供，当前工作区采用 Edge 验证：

```powershell
npx playwright install chromium
```

安装完成后按上面的两终端步骤启动开发服务器和测试。

持续集成在指向 `dev` 的 PR 与 `dev` / `main` 推送上运行同样的浏览器测试：Linux Chromium、全套分两片在两个运行器上并行、失败自动重试 1 次，改动涉及 `frontend/**` 或 `.github/workflows/ci.yml` 时触发，某一片失败时把这一片的 HTML 报告与 trace（Playwright 录制的操作、截图与网络请求记录）打包为构建产物（artifact，保留 7 天，产物名 `playwright-failure-<片号>`）；下载后用 `npx playwright show-report playwright-report` 打开报告，或用 `npx playwright show-trace <trace.zip>` 回放，步骤见[前端测试](tests/README.md#持续集成)的「持续集成」一节。CI 的 Node.js 版本是 22，建议本地同样使用 22。

## 生产部署

部署采用容器方案：`frontend/Dockerfile` 多阶段构建（Node 22 执行 `npm ci && npm run build`，产物交给以非 root 用户运行的 Caddy 托管），由根目录的 `compose.yml` 与后端、MySQL 一起拉起。镜像内的 `frontend/Caddyfile` 负责：托管静态资源、页面地址回退 `index.html`（页面路由使用 History 模式）、把 `/api/` 原路径反向代理到 `api:8000`、响应压缩。资源地址、路由 base 与默认 API 基址由同一构建 base 驱动，经镜像构建参数 `VITE_BASE` 注入（compose 变量 `WEB_BASE`）：根路径构建为 `/`、`/api`；`/gym/` 前缀构建为 `/gym/`、`/gym/api`，由前置网关剥掉前缀后转发。

两种发布形态（前提、步骤、预期结果与常见失败都写在[容器部署](../docs/deployment.md)）：

- 独立运行（干净机器演示）：`WEB_BASE=/` 根路径构建，compose 把站点发布到宿主机端口（默认回环 30022），纯 HTTP，`docker compose up -d` 后浏览器打开 `/login` 用演示账号登录验收。
- 经前置网关的路径前缀发布（生产环境）：`WEB_BASE=/gym/` 前缀构建，web 发布宿主机回环端口，网关站点块以 `handle_path /gym/*` 剥前缀转发到该端口，TLS 由网关终结；网关配置的修改与重载由环境管理员执行。

验收时应能打开 `/login`，直接刷新 `/profile` 或 `/orders/17` 应进入身份复核与对应页面，`/api/auth/me` 应由后端返回 JSON。真实登录验收需要可用的数据库和已生成的演示账号。

跨域直连 API 时，在构建前设置公开的 `VITE_API_BASE_URL` 并重新构建，后端配置准确的浏览器来源。下载功能接入时按 `Content-Disposition` 读取后端文件名，跨域响应头暴露配置随后端 API 合同执行。

## 常见问题

- npm 缓存目录报 `EPERM`：在 `frontend/` 执行 `npm ci --cache ../tmp/npm-cache`，使用仓库内可写缓存。
- 开发服务器提示端口占用：关闭占用 5173 的旧开发进程后重试。浏览器测试使用同一端口。
- `/api` 连接失败：确认后端已监听代理目标地址，并检查 `.env.local`；修改配置后重启开发服务器。
- 登录返回服务不可用：检查后端认证 Logic 实现与数据库初始化结果。
- 会员列表显示“暂时无法连接服务”：检查后端是否监听代理目标地址、`/api/members` 是否返回 JSON；页面本身不内置示例数据。
- Playwright 提示找不到浏览器：使用已安装的 Edge 通道，或执行 Chromium 安装命令。
- 浏览器用例通过后进程仍等待退出：检查 Playwright 自动启动的 Vite，并通过两终端方式分别管理服务和测试。
- 刷新身份失败：重新登录，并检查 `/api/auth/me` 响应与令牌有效期。
- 生产页面直接刷新返回 404：检查静态服务的 `index.html` 路由回退；API 返回 HTML 时检查 `/api/` 转发规则。

前后端合同见[前端架构](../docs/architecture/frontend.md)和[后端架构](../docs/architecture/backend.md#17-web-api)。
