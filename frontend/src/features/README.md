# 功能域

> English version: [README.en.md](README.en.md)

每个功能域以 `routes.ts` 声明页面路径、显示名称、说明和角色范围，页面组件、API 类型、请求函数与查询都放在所属域内；公共装配将声明注册到 Vue Router，带 `page` 加载器的路径渲染功能页，`navigation: false` 的路径不进侧栏。认证域调用后端认证路径，提供登录表单和身份状态。没有 `page` 加载器的路径（只有收款记录页 `/front/payments`）渲染共享占位块“相关功能未实现”。

| 目录 | 负责内容 |
|---|---|
| `auth/` | 登录、退出与身份恢复 |
| `accounts/` | 管理员账号管理：账号列表与详情、新建、停用、档案关联与移交 |
| `members/` | 会员 `/profile` 本人资料及员工建档、查询与管理；会员列表页（`/front/members`、`/admin/members`）、会员详情页（`/front/members/:memberId`、会员的 `/profile` 共用页面）、会员建档页（`/front/members/new`）与会员资料修改页（`/front/members/:memberId/edit`），后两者前台与管理员共用；`api.ts` 提供 `listMembers`、`getMember`、`createMember(input, requestId)`、`getMemberByRequest`、`updateMember` 与响应体校验 `isMemberView`，`listQuery.ts` 在地址栏 query 与接口参数之间转换，`validation.ts` 做建档输入的前端校验并给出修改资料的比较口径，`savedNotice.ts` 存修改成功后交给详情页的一次性标记（详情页读一次即清；跳转没有落在详情页时由修改页凭留下标记时的凭证清掉，不动之后又一次保存留下的标记），`components/MemberCard.vue` 是详情页与建档结果共用的会员卡 |
| `products/` | 卡、课包、权益与赠卡规则 |
| `sales/` | 会员 `/orders`、`/orders/:orderId` 与员工的销售办理、订单查询、入场登记 |
| `courses/` | 教练、课程、场地、课次、学员名单与结束课次 |
| `reservations/` | 本人或代办预约、候补与候补人数 |
| `attendance/` | 会员本人签到、前台代签到、教练或管理员到课结算与更正 |
| `reviews/` | 会员评价、教练课次评价与管理员查询 |
| `measurements/` | 本人体测与教练授权录入、查询 |
| `equipment/` | 器械查询、报修与维护 |
| `reports/` | 经营统计与 CSV 导出 |
| `operation-logs/` | 管理员按固定快照查询脱敏后的运行日志 |
| `notifications/` | 本人通知与已读状态 |
| `recommendations/` | 本人及选定会员的课程推荐 |

领域 API 使用 HTTP 的 `camelCase` 字段。业务 ID 保持 `EntityId` 十进制字符串，可空字段使用 `null`，列表统一 `Page<T>`。查询键包含当前账号、目标和规范化筛选条件，查询取消信号交给公共客户端；写入成功后刷新相关功能域的查询。

功能域的 API 适配通过 `provide/inject` 提供：例如会员域导出 `memberApiKey` 与 `createMemberApi(client)`，由 `app/createApplication.ts` 用公共客户端装配，组件用 `useMemberApi()` 取得；单元测试直接提供模拟对象。列表页把筛选与分页写进地址栏 query（`router.replace`），TanStack Query 的查询键带上规范化后的参数，翻页时用 `keepPreviousData` 保留上一页并在筛选条与表格之间显示“正在更新…”。

页面组件不写颜色：样式全部来自 `app/styles.css` 的全局类与 CSS 变量（见[前端说明](../../README.md#设计系统)）。列表类页面可直接复用 `shared/components/` 里的 `Scoreboard`（顶部记分牌条：总数、页码、筛选摘要）、`PaginationBar`、`StatusBadge` 和四种状态块；状态块（`LoadingState`、`EmptyState`、`ErrorState`、`NotImplementedState`）承担加载、空、错误与未实现的文案和动作位。

带 `requestId` 的业务表单按架构合同保存当前标签页内的冻结输入和原请求编号，退出或切换账号时清理当前页面和缓存，待核实记录按操作者隔离保存。记录由 `shared/pendingCommands.ts` 的 store 管理，每个操作在 `app/pendingOperations.ts` 登记（输入校验、横幅文案、处理页），外壳横幅据此列出记录并提供“去处理”入口；页面提交时先把记录写进存储再发请求，结果未知时只按编号核实或用同一编号重试。会员建档页（`MemberCreatePage.vue`）按同样方式登记。会员签到入口由 `/bookings` 承接，前台代签到由 `/front/bookings` 承接，结束课次由教练和管理员的课次页承接，复用到课和课次 API。

功能范围、负责人和交付状态见[功能清单](../../../docs/feature-list.csv)，输入输出与权限遵循[前端架构](../../../docs/architecture/frontend.md)和[后端 API 合同](../../../docs/architecture/backend.md#17-web-api)。
