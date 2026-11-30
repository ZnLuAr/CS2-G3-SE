# 前端测试

在 `frontend/` 安装 npm 依赖后，执行 `npm test` 运行 `unit/` 下的 Vitest 测试；执行 `npm run build` 完成类型检查与生产构建。Playwright 通过 `npm run test:e2e` 运行 `e2e/` 下的浏览器测试，需要可用的 Edge 或 Chromium。已验证的两终端启动步骤和浏览器安装命令见[前端参与说明](../README.md#浏览器测试)。

单元测试覆盖认证输入合同、身份持久化、刷新复核、并发恢复、迟到响应与退出隔离、退出失败清理、HTTP 错误与请求中止、字符串 ID 边界、私有查询缓存、角色路由和公共状态组件。会员 `/profile`、`/orders`、`/orders/:orderId` 入口均检查角色范围。测试中的身份与 HTTP 响应由测试明确提供：功能域 API 用 `vi.fn()` 对象经 `provide/inject` 注入，Axios 适配用 `adapter` 替换，不另建假数据层。

会员列表相关用例：`navigation.test.ts` 检查四种角色的侧栏分组与条目数、入口实现状态和各角色首页；`format.test.ts` 检查联系方式脱敏与时间格式；`members-api.test.ts` 检查请求方法、路径、参数与取消信号；`member-list-page.test.ts` 挂载列表页，覆盖首次加载、筛选写回地址栏与接口参数、状态分段、编号校验、空库与筛选无结果、页码超出范围回到第 1 页（含挂载时直接命中另一条路由缓存的空页）、清除筛选时一并清掉输入框里的草稿、失败原因与重试（首次失败用替换式错误态；已有结果后的后台刷新失败保留表格与分页并给出重试）、占位数据不当成空库也不改写页码、占位期间记分牌显示骨架条而不是上一查询的总数、分页和进入详情；`member-detail-page.test.ts` 挂载详情页，覆盖加载与渲染、完整号码与“—”、归档时间、404 与按角色返回、403 / 网络错误重试、非法编号不发请求、会员 `/profile` 与“修改资料”唯一主按钮；`pagination-bar.test.ts` 检查页码窗口、`aria-current`、首末页禁用与每页条数；`shell.test.ts` 检查侧栏当前项、未实现入口、占位块，以及抽屉打开期间进入桌面布局时主区撤掉 `inert`、监听随卸载移除；`design-tokens.test.ts` 读取 `src` 下的组件源码，核对没有 hex / `rgb()` 颜色、`data-theme` 选择器和外链字体，`@fontsource` 只在 `main.ts` 导入，窄屏表格的表头只是视觉隐藏（不用 `display: none`）。

浏览器测试覆盖登录页、404 与状态页标题的实际渲染，名称带 `mock` 的用例覆盖模拟认证下的导航、刷新、大整数账号显示、资料和订单入口、401 与退出服务不可用反馈，以及窄屏抽屉打开期间内容区 `inert`、脚本聚焦背景无效、Tab 与 Shift+Tab 只在抽屉链接间循环、Esc 关闭后焦点回到菜单按钮。`members-list.spec.ts` 用 `page.route()` 拦截 `/api/members` 返回合同形状的 `Page<MemberView>`，覆盖外壳分组、未实现入口变暗、各角色首页、列表表格与脱敏、筛选写入地址栏与刷新还原、加载失败与重试、403 提示。`member-detail.spec.ts` 拦截 `/api/members/<编号>`，覆盖从列表点行进入详情、浏览器后退后筛选仍在、404 与返回入口、加载失败与重试、数据过期后窗口重新可见触发的后台刷新失败时保留资料并提示重试（用 `page.clock` 推进 31 秒让数据过期，再派发 `visibilitychange`）、会员 `/profile`、非法编号不发请求。Windows 上运行浏览器测试时，使用两个终端分别管理 Vite 和 Playwright 服务。

`e2e/support.ts` 的 `signIn(page, actor)` 把登录态写进 `sessionStorage` 并拦下 `/api/auth/me` 与 `/api/auth/logout`，各用例再按需拦截业务接口。`design-system.spec.ts` 不带 `mock` 前缀，因为它核对的是真实渲染出来的样式而不是业务响应（数据仍是拦截返回的固定 20 条）：1440 / 1024 / 390 三种宽度下 `scrollWidth === clientWidth`、每页一个 `h1`、表格行 48px（表头 40px）、按钮 / 输入框 / 下拉 / 分页按钮 / 导航项 ≥ 44px、分段项 ≥ 42px、侧栏常驻或收进抽屉、「回车」键帽只在 ≥ 768px 显示，390px 下表头视觉隐藏但按角色仍能找到列标题；记分牌条的总数、页码、筛选摘要与加载骨架条；一页只有一个 `.btn-primary`；跳到内容链接、它的落点 `#main-content`（按回车后焦点落在这里）、侧栏当前项与表格行的焦点环（炭黑面上按 WCAG 公式核对环色对底色 ≥ 3:1）；浅色与深色主题下 14 组配对按 WCAG 2.x 公式计算的对比度 ≥ 4.5:1；`prefers-reduced-motion: reduce` 下过渡为 `0s`、旋转圈无动画；抽屉的 `aria-expanded`、焦点移入与归还、Esc 与路由变化关闭、打开后放大到桌面布局收起；字体随包（页面无外部请求，Barlow Condensed 600 / 700 已加载）。

写这类用例时两个已踩过的点：`toHaveText` 比较的是 `textContent`，包含 `display: none` 的子元素，含隐藏节点的元素要用 `{ useInnerText: true }`；`test.use({ reducedMotion: 'reduce' })` 在 Playwright 1.57 加 Edge 通道下没有生效（`matchMedia` 仍返回 `false`），改用 `page.emulateMedia({ reducedMotion: 'reduce' })`。同一个接口注册多个 `page.route()` 时后注册的先匹配，用门闩扣住“第二次请求”的写法要按请求特征（如 query 带 `status`）判断，不要按调用次序计数。

带请求编号的命令存储、刷新恢复与核实、自然幂等操作、通知轮询，以及真实后端的认证、数据库权限、会员列表、预约、销售和到课流程，随领域页面增加对应测试并独立记录联调结果；会员列表与登录的真实联调需要真实后端与数据库，待执行。
