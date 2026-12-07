# 开发日志

> 时间线式记录关键变更：什么时候改了什么、为什么改。
> 用于各次 project update 与技术报告，证明项目是迭代演进的。

---

## 模板

### [YYYY-MM-DD] 简短标题

- **变更内容**：做了什么
- **原因**：为什么要做
- **遗留问题**：（可选）有没有引入新问题或待办

---

## 日志

### [2026-12-08] 第三次并入 dev 后的全量用例核对
- **变更内容**：dev 前进到 `16e94c4`（会员资料修改页合并后的小修正合入），第三次并入，合并提交 `63a9b51`。冲突都在文档：架构分册第 8 节与 `frontend/tests/README.md` 以两边内容都保留解决（并进 dev 的详情页形状检查、`beforeunload` 确认两处说法与测试说明末段总结，保留本分支的追加句与三处用例说明）；三份开发记录取条目并集。本条目只补记合并后的全量数字。
- **原因**：本分支合入前吸收 dev 的最新改动，核对合并结果并把全量数字落进记录。
- **测试**：全量浏览器测试 63 项通过 / 0 失败（Edge 通道，按文件：`design-system.spec.ts` 27、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`shell.spec.ts` 7；dev `16e94c4` 为 58 项，本分支新增 5 项与前两次并入相同）；Vitest 全量 305 项通过、没有 `it.todo`（20 个文件）；生产构建通过。

### [2026-12-08] 并入 dev 后的全量用例核对
- **变更内容**：把 dev（`345f98a`，含会员资料修改页 PR #31 的全部改动）并入本分支，合并提交 `201f4b8`。冲突在三份开发记录与 `frontend/tests/README.md`：开发记录两边条目都保留（按条目时间降序取并集，dev 侧内容原样），测试说明的浏览器段以本分支版为基并入会员资料修改页一句，`design-system.spec.ts` 自动合并无冲突。本条目只补记合并后的全量数字，不重复写两边已记录的页面功能。
- **原因**：共享外壳与样式的行为修正在并线前并入 dev 的最新进度，核对合并结果并把全量数字落进记录。
- **测试**：全量浏览器测试 60 项通过 / 0 失败（Edge 通道，按文件：`design-system.spec.ts` 25、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 8、`members-list.spec.ts` 6、`shell.spec.ts` 7；dev `345f98a` 为 55 项，本分支新增 5 项：页面网格两条、破坏性按钮两档对比度、表格行手形光标、外壳 Esc 跳过模态对话框）；Vitest 全量 299 项通过另 3 条 `it.todo`（20 个文件）；生产构建通过；`pytest tests/api` 52 项通过（dev 侧带入的接口测试，本分支不含 Python 改动）。


### [2026-12-08] 再并入 dev 后的全量用例核对
- **变更内容**：dev 前进到 `8922a99`（共享样式修正合入），再次并入，合并提交 `f206490`。冲突五个文件：`styles.css` 的 `.btn-danger` 区块保留本分支两档形态，并带上共享样式修正给 `.btn-quiet` 加的透明底；`design-system.spec.ts` 文末 dev 两条用例在前、本分支四条在后；架构分册第 8 节以 dev 段为主体接本分支的追加句；两份开发记录取条目并集。本条目只补记合并后的全量数字，不重复写两边已记录的功能。
- **原因**：本分支并线前吸收 dev 的共享样式修正，核对合并结果并把全量数字落进记录。
- **测试**：全量浏览器测试 62 项通过 / 0 失败（Edge 通道，按文件：`design-system.spec.ts` 27、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 8、`members-list.spec.ts` 6、`shell.spec.ts` 7；dev `8922a99` 为 57 项，本分支新增 5 项与上次并入时相同）；Vitest 全量 299 项通过另 3 条 `it.todo`（20 个文件）；生产构建通过；`pytest tests/api` 52 项通过（dev 侧带入的接口测试，本分支不含 Python 改动）。


### [2026-12-08] 外壳的 Esc 处理跳过打开的模态对话框
- **变更内容**：`App.vue` 的 `onKeydown` 开头先查页面上有没有打开的模态对话框（`dialog[open]`），有则整段返回，Esc 与 Tab 两段都不处理；`shell.spec.ts` 新增一条用例，覆盖「对话框打开时 Esc 只关对话框、抽屉不动，再按一次 Esc 才关抽屉」。
- **原因**：390 宽下抽屉打开时点侧栏链接弹出离开确认对话框，按 Esc 后外壳的 Esc 处理把抽屉一起收起，焦点落到 `BODY`；对话框的 Esc 本应由浏览器关闭对话框并把焦点还给打开前的控件。
- **测试**：修正前变异核对按预期失败（抽屉被一起关掉），修正后同一用例通过；Vitest 全量与生产构建通过（数字见测试笔记）。


### [2026-12-08] 表格行手形光标按表格启用
- **变更内容**：`.data tbody tr` 共享规则里的 `cursor: pointer` 挪到新修饰类 `.data--row-click tbody tr`；会员列表的表格（`MemberTable.vue`，当前唯一走整行点击的表格）加上该修饰类；`design-system.spec.ts` 新增用例，断言会员列表行的光标计算值为 pointer、不带修饰类的 `.data` 表格行为默认光标。
- **原因**：共享规则让不走整行点击的表格（体测列表等）也显示手形光标，误导读者以为行可点。
- **测试**：过滤器运行新增用例通过；Vitest 全量与生产构建通过（数字见测试笔记）。


### [2026-12-08] 修改页刷新或关闭标签页前确认，去掉三条已落地决定的待办用例（PR #31 合并后的界外小修正）
- **变更内容**：`MemberEditPage.vue` 补 `beforeunload` 拦截——「不需要拦截」的判定抽成 `noLeaveGuard()`（保存已确认回详情、档案已不存在、表单干净且空闲任一成立），站内的离开守卫与路由更新守卫复用同一判定；`beforeunload` 另加「已确认离开（`departing`）导航在途时不拦」。挂载时监听、卸载时移除，需要拦时 `preventDefault()` 并给 `returnValue` 赋值（Chromium 与 Firefox 的既有写法都要），确认框由浏览器自带，页面不自定义对话框也不写提示文案。测试：`member-edit-page.test.ts` 新增 5 条（jsdom 派发可取消的 `beforeunload` 断言 `defaultPrevented`），删 3 条 `it.todo`（Q1 / Q2 / Q4 的行为均已有实测试覆盖）；`member-edit.spec.ts` 新增 1 条浏览器用例。文档：`frontend.md` 修改页合同离开句、第 8 节覆盖清单与计数（Vitest 299 → 305、`it.todo` 3 → 0、Playwright 55 → 56），`frontend/README.md` 与 `frontend/tests/README.md` 的拦截说法与待办句同步。
- **原因**：#31 的「待决定」Q3 已确认为「刷新或关闭标签页也拦截」，原实现只拦站内导航，刷新与关闭依赖浏览器默认行为；Q1 / Q2 / Q4 落地后为它们留的 3 条 `it.todo` 占位不再有待确认的内容。
- **测试**：Vitest 全量 20 个文件 305 项通过（无 `it.todo`）；`npm run build` 通过；Edge Playwright 56 项通过（重型命令走闸、浏览器测试两段式）。


### [2026-12-08] 会员详情页的查询结果先过形状检查再写缓存（PR #31 合并后的界外小修正）
- **变更内容**：`malformedMemberView()` 从 `MemberEditPage.vue` 挪到 `members/api.ts` 并导出（它描述的是「响应体不是会员对象」，属于接口适配层的错误），修改页改为从 `../api` 引入、行为不变；`MemberDetailPage.vue` 的详情查询对 2xx 响应体先过 `isMemberView`，形状不对抛这个错进入错误态（「会员资料加载失败」与重试，不是「没有找到这名会员」），畸形对象不写查询缓存。测试：`member-detail-page.test.ts` 新增 1 条（缺 `name` 的响应体按加载失败处理、缓存为空、重试拿到合法档案后正常显示）。文档：`frontend.md` 第 7 节详情页合同补「2xx 响应体先过 `isMemberView`，形状不对按加载失败处理，不写查询缓存」。
- **原因**：详情与修改资料页共用查询键 `['member', owner, memberId]`，修改页只对自己发出的请求过形状检查，从缓存里拿到的数据不过检查——详情页放进缓存的畸形对象（例如缺 `name`）会原样流进修改页表单（PR #31 第十一轮自动审计的界外意见，核对成立；第十三轮的开发记录已把它列为待界外修正的已知局限）。


### [2026-12-08] 会员资料修改页的第十三轮审计修正（PR #31，对应 CodeRabbit 第十三轮增量审计）
- **变更内容**：`MemberEditPage.vue` 两处：① 离开守卫与路由更新守卫的沿用分支不再把 `departureTarget` 换成改向后的路由，只 `return true`——改向链上每一跳的 `redirectedFrom` 都指向最初的目标，目标对象保持不变就能认出整条链，换成改向后的路由反而让第二跳对不上；② 删掉 `afterEach` 里恒为假的 `from.fullPath !== departurePath.value` 比较与只为它存在的 `departurePath` / `pendingDeparture`（`from` 是发起导航时的当前路由，离开守卫只在去另一条路由记录时才被调用，`from` 不可能等于离开目标），`afterEach` / `onError` / `departureTarget` / `pendingTarget` 的注释改成只按目标路由对象识别。文档：`docs/architecture/frontend.md` 修改页合同里改向沿用的说明从「放行时替换目标、`from` 上比较路径」改为「目标对象保持为最初确认的目标，改向链上每一跳的 `redirectedFrom` 都指向它」与「`from` 不参与识别」，保存响应从 `PUT` 返回时的值改为「这次 `PUT` 在事务里写入的值，不是服务器此刻的值」，第 8 节覆盖清单补新用例、计数 298 → 299；设计决策第十一、十二轮与 2026-12-07 条目、开发日志既有条目里的 `from` 与保存响应旧说法就地更正（不改计数历史）。测试：`member-edit-page.test.ts` 新增 1 条（123 → 124）：路由表补中间路由 `/front`，新助手 `redirectTwice` 把去首页 `/` 的导航先改向到它、再改向到会员列表——保存在途时在离开确认里选「放弃」，改向链两跳都不弹新的确认框，保存返回后随导航卸载、路由落在会员列表。设计决策、开发日志与测试笔记各一条。
- **原因**：CodeRabbit 第十三轮增量审计 3 条，逐条核实成立：① 改向链上的第二次改向会让换过目标的沿用分支对不上第二跳的 `redirectedFrom`（仍是最初目标），保存在途时再弹一次确认框（Minor，今天路由只改向一次不触发）；② 「守卫改向后的离开目标会进入 `from`」不成立——`from` 始终是修改页路由，该路径比较恒为假（Minor，注释与文档）；③ `PUT` 响应是事务里写入的那份值，事务提交后、响应到达前别人还能再改，「返回时的值」的旧说法过了头，「无竞争时与服务器当前值一致」也没限定到本浏览器缓存（Minor，文档）。
- **测试**：`member-edit-page.test.ts` 124 项通过（另 3 条 `it.todo`）。先写测试后改代码：新用例在守卫修正前失败（第二跳弹出确认框——`dialog` 出现，改向链中断在离开确认上），修正后通过。`from` 比较不可达：离开守卫只在去另一条路由记录时才被调用，`from` 不可能等于离开目标；删掉 `from` 比较与 `departurePath` 前后各跑一次全量，结果相同（20 个文件 298 项通过、另 3 条 `it.todo`；`member-edit-page` 123 项）。Vitest 全量 299 项通过（20 个文件，另 3 条 `it.todo`）、`npm run build`（含 `vue-tsc --noEmit`）通过；Edge Playwright 55 项通过。
- **遗留问题**：无新增；上一轮已记的「畸形会员响应经详情页缓存让修改页崩溃」仍是合并后另开独立修正的已知局限。

### [2026-12-08] 破坏性按钮分两档
- **变更内容**：`styles.css` 的 `.btn-danger` 由实色红改为红字次按钮——纸白底、红字红边，层级与 `.btn-secondary` 相同，悬停换 `--bg` 底、按下换 `--line` 底；实色红（原外观：`--err` 底、`--bg-surface` 字）移到新修饰符 `.btn-danger--solid`。两条都在 `.btn:disabled` 之前，禁用态仍用共享灰底。`ConfirmDialog.vue` 的危险确认按钮改带 `--solid` 修饰符。
- **原因**：页面上的破坏性动作（报废、归档、停用）需要红色提示但没有次按钮层级的红色形态，直接用实色红则层级与主按钮相同；跨单元口径定为页面用红字次按钮、实色红只留给确认对话框里的二次确认。
- **测试**：红字用 `--err`，对 `--bg-surface` 浅色 6.54、深色 7.59（悬停底上 5.84 / 8.37），都 ≥ 4.5:1。单元测试补两档类名断言；`design-system.spec.ts` 新增两档对比度用例（列表页临时插入红字按钮 + 建档页「放弃」对话框的实色红）。Vitest 168 项通过（19 个文件），过滤器运行「对比度」4 条通过（3 条既有 + 1 条新增），生产构建通过。


### [2026-12-08] 会员资料修改页的第十二轮审计修正（PR #31，对应 CodeRabbit 第十二轮增量审计）
- **变更内容**：`MemberEditPage.vue` 两处：① 已确认离开的失败复位补「守卫改向」识别——新增 `isConfirmedDeparture(to)`：`to === departureTarget || to.redirectedFrom === departureTarget`（Vue Router 4.6.4 里守卫改向后 `afterEach` / `onError` 收到的 `to` 是改向后的导航，其 `redirectedFrom` 指向原目标；原目标自己因改向产生的失败不上报这两个回调），`router.afterEach` 与 `router.onError` 都改用它；② 离开守卫与路由更新守卫在早返回之后、进入确认流程之前加沿用分支：`departing` 为 true 且 `to.redirectedFrom === departureTarget` 时（已确认离开被改向的延续）不再弹第二个确认框，直接放行。文档：`docs/architecture/frontend.md` 修改页合同两处「当前值」改为限定表述（这次 `PUT` 在事务里写入的值 / 读取那一刻的值，之后仍可能被别人改），失败复位句补改向沿用的行为与「改向本身不上报 `afterEach`」的事实，第 8 节覆盖清单补新用例、计数 294 → 298；2026-12-07 设计决策条目三处同样不加限定的「当前值」照改。测试：`member-edit-page.test.ts` 新增 4 条（119 → 123，路由表补 `/`，新增 `redirectHome`（把去首页的导航扣在全局 `beforeEach`、放行时改向到会员列表）与 `departHome` 助手）：保存已返回时改向后的导航抛错（`onError`）与以中止结束（`afterEach`）都凭 `redirectedFrom` 复位——页面留下、只读解除、绿条换成「没能返回详情页」措辞；保存还在途时放行改向，离开守卫不弹第二个确认框，导航中止结束后复位；改向后放行成功页面随导航卸载。设计决策、开发日志与测试笔记各一条。
- **原因**：CodeRabbit 第十二轮增量审计 2 条，逐条核实成立：① 保存中确认「放弃」去首页后，全局守卫把 `/` 改向到 `/front/members`，改向后的导航若在保存返回后跑离开守卫（表单干净直接放行、不更新 `departureTarget`），其失败（列表页代码块加载失败）在 `onError` 里按 `to !== departureTarget` 被忽略，`departing` 永不复位、输入永久只读；保存还在途时还会被再问第二遍确认（Minor，功能性正确）；② 合同把 `PUT` 响应描述成「服务器上的当前值」、把重读描述成「读到的是当前值」，不加时间点限定——跨用户的并发修改本浏览器发现不了，回填后只改姓名的保存会把旧联系方式发回去（Minor，数据完整性，文档）。
- **测试**：`member-edit-page.test.ts` 123 项通过（另 3 条 `it.todo`）。先写测试后改代码：修正前 3 条新用例失败（两条复位用例输入仍只读、沿用用例出现第二个确认框——顺带证明改向后的导航确实重新触发离开守卫），改向后放行成功的用例修正前后都通过。变异核对：去掉 `redirectedFrom` 比较后两条复位用例失败（沿用用例通过——当时的沿用分支放行时会把目标替换为改向后的路由，该替换已在第十三轮修正移除，`===` 即可认出，该用例的抓手是修正 ②）；去掉守卫沿用分支后沿用用例失败（第二个确认框出现）；各自还原后重跑全绿。Vitest 全量 298 项通过（20 个文件，另 3 条 `it.todo`）、`npm run build`（含 `vue-tsc --noEmit`）通过；Edge Playwright 55 项通过。
- **遗留问题**：无新增；上一轮已记的「畸形会员响应经详情页缓存让修改页崩溃」仍是合并后另开独立修正的已知局限。


### [2026-12-08] 会员资料修改页的第十一轮审计修正（PR #31，对应 CodeRabbit 第十一轮增量审计）
- **变更内容**：`MemberEditPage.vue` 两处：① `reloadLatest` 在 `syncCache` 与 `owns` 判断之后加 `competesWith` 守卫——重读在途期间详情缓存又被别的查询写过、且写进去的档案与读数对不上时先后无法确定，读数不能当表单原值，进「未取回」态（只读、黄条提示重读失败、「重新确认」重做重读、`reloadPending` 保持 true），值相同时照常回填；② 已确认离开的失败复位改按导航识别：离开守卫与路由更新守卫把收到的 `to` 记为 `pendingTarget`，确认「放弃」时连同 `departurePath` 一起记为 `departureTarget`；`afterEach` 的 `to` 一侧按对象比较（`from` 不参与识别），导航抛错（Vue Router 4.6.4 里不经过 `afterEach`，只调用 `onError` 的监听）新增 `router.onError` 监听复位，两段复位抽成 `endDeparture()` 共用，`onBeforeUnmount` 里与 `removeAfterEach` 一起移除，`reset()` 换会员时清掉 `departureTarget`；`reloadLatest` / `staySaved` / `leaveAsSaved` / `departing` / `afterEach` 的注释同步改到与实现一致。测试：`member-edit-page.test.ts` 新增 4 条（115 → 119）——重读期间竞争写入进「未取回」并经「重新确认」恢复、导航抛错由 `onError` 复位（页面留下、绿条换措辞、再保存回详情）、同一路径两次确认离开的两个收场（最新这次中止结束才恢复 / 放行成功随导航卸载）；改写 2 条：「PUT 在途竞争写入重读」的替身按「PUT 返回前后」给值（PUT 之后的带 `signal` 重取与重读一致）、「重读抛网络错误」的替身改为真的 reject；新增 `crashNavigation`（可 reject 的 `beforeResolve` 闸）与 `gateNavigations`（按调用次数分闸）两个助手。文档：`frontend/README.md` 修改页段补三处（重读失败与读数对不上时只读黄条、保存中已确认「放弃」后不再回详情、明确拒绝的迟到响应不改任何缓存）；前端架构分册第 7 节失败复位机制与重读「未取回」情形、第 8 节清单与计数（Vitest 290 → 294）；设计决策同日新增条目、上一轮条目的决定与理由改到与实现一致并补当前值保证的边界；开发日志与测试笔记各一条。
- **原因**：CodeRabbit 第十一轮增量审计 3 条代码意见与 1 条测试意见，逐条核实全部成立：① `reloadLatest` 忽略 `syncCache` 的返回值，重读期间缓存被写过时仍拿读数回填表单，下一次只改姓名的保存会把读数里的旧联系方式发回去（Major）；② 导航被守卫或路由组件加载抛错打断时 `afterEach` 不被调用、`departing` 不复位、表单一直只读，注释与设计决策写的「守卫抛错由 `afterEach` 复位」与实现不符；③ `afterEach` 只比较路径，同一路径先后两次确认离开且都未结束时，较早那次被取代后的上报会误清最新一次的 `departing`；④ 「重读抛网络错误」用例的替身把 `ApiError` 当普通值返回，实际走的是「响应体不是会员对象」分支。
- **测试**：`member-edit-page.test.ts` 119 项通过（另 3 条 `it.todo`）。变异核对 4 项全部被用例抓住：`competesWith` 守卫恒为 false 后新用例在黄条断言失败；`onError` 恒不复位后「导航抛错」用例在绿条措辞断言失败；`afterEach` 换回只比路径后「确认去列表两次」两条的只读断言失败；catch 分支不调用 `reloadFailed` 后「重读抛网络错误」用例失败（证明 reject 后走到 catch）。Vitest 全量 294 项通过（20 个文件，另 3 条 `it.todo`）、`npm run build`（含 `vue-tsc --noEmit`）通过；Edge Playwright 55 项通过。
- **遗留问题**：无新增；上一轮已记的「畸形会员响应经详情页缓存让修改页崩溃」仍是合并后另开独立修正的已知局限。

### [2026-12-07] 产品基线 PR #54 第一轮自动审计的八条修正（CARD-05/06/07、PKG-02/03）
- **变更内容**：卡产品仓储的四个写入方法（`update_duration_terms`、`update_visit_terms`、`set_sale_enabled`、`set_duration_gift_enabled`）与课包仓储的 `update_terms`、`set_sale_enabled`，写后回读改锁定当前读；卡产品仓储 `lock` 对匹配子表的校验改当前读，对另一张子表的反向检查保持普通读。卡产品服务修改后的根记录改用 `lock` 回读，销售启停的条款改用 `lock_duration` / `lock_visit`，列表按当页全部编号读取两张子表并逐行判定「缺少匹配子表」与「两种条款并存」。产品用例层七个写入口在提交结果未知时带上产品编号：修改与启停把编号传给事务，两个创建入口回填服务返回的编号。同步修正开发记录里的三处表述（会员域条目下错位的产品修正、卡产品条目的异常映射、测试笔记对连接池修复条目的指向）与 backend.md 的 12.3.2、12.3.3、12.5.4、12.5.6。
- **原因**：审计指出五处代码与合同不符，根因是 REPEATABLE READ 的快照——服务事务的第一条普通读是身份复核，快照在取产品锁之前固定；写入的值与库里现值相同时行不被本事务改写，之后的普通读回到旧快照。于是启停与修改的回读可能返回过时的开关或条款，`lock` 会把快照之后才提交的子表行判成缺失；列表没有做 12.5.4 要求的并存校验；提交结果未知时没有按 6.2 带产品编号。三处文档表述与事实不符。
- **测试**：单元由 1288 项增至 1300 项。用例层补提交结果未知的 7 个写入口（带编号）与只读入口（不带编号）3 项；卡产品服务补列表混排、并存、缺子表与次卡产品启停 4 项，并改写修改与启停的调用序列断言；两个仓储测试补回读与 `lock` 子表校验的 `FOR UPDATE` 断言 5 项。集成用例由 9 项增至 16 项：五个写入口在快照过期后的回读（`card_sale`、`card_gift`、`card_terms`、`package_sale`、`package_terms`），`lock` 读到快照之后才创建的期限卡与次卡。变异核对：把用例层换回修正前的版本，2 条新用例失败后还原。专用测试环境的运行结果记在测试笔记对应条目。
- **遗留问题**：赠送停用的「引用规则检查」仍待 GIFT-01 交付后接入；CLI 与 Web 入口未接入。


### [2026-12-07] 产品领域审计修正：子表完整性校验、LIKE 转义、写入口操作日志与测试补齐（CARD-01/05/06/07、PKG-01/02/03/07）
- **变更内容**：按独立审计报告 9 条「应修」补齐健身房卡产品与私教课包产品。`GymCardProductRepository._require_child` 按合同 12.5.4 补「另一张子表也有行」抛 `StorageError`（反向存在性检查放在匹配子表读取之后）；`list` 关键词 LIKE 补 `ESCAPE '\\'`；根表时间转换换共享 `from_db_utc` 并删除仓储内的 `_timestamps`；`Operation` 枚举在产品销售分节后追加 6 个操作名（`product.create`、`product.update`、`product.sale_activate`、`product.sale_deactivate`、`product.gift_activate`、`product.gift_deactivate`）；`ProductLogic` 7 个写入口改为写事务提交成功后记操作日志，销售与赠送启停按 `enabled` 方向选操作名，详情与列表只读入口不记日志，赠卡 5 个占位入口不动。
- **原因**：审计发现双子表并存状态在仓储层没有防御、LIKE 未转义导致 `%` `_` `\` 被当作通配符、写入口没有操作日志，与合同 12.5.4、11.1 不符。
- **测试**：两个产品服务单元文件补「失败后未写入」断言、`lock` 记入调用序列并断言先锁后写、补销售启停非管理员拒绝用例；新增 `tests/unit/test_product_logic.py`（事务边界、方向日志、只读不记日志、日志失败不改变业务结果）；新增 `tests/integration/test_product_repos.py` 9 项（创建回读、同事务回滚、关键词字面量与分页稳定、四组行锁阻塞、真实库删子表行后完整性报错）；变异核对三组（注释 lock、挪校验到写入后、去掉未写入断言）分别 6 / 4 / 1 项用例失败后还原。专用测试环境（labs）全套 `all` 模式在最终提交 `6ef513a` 上 1153 项中 1152 项通过、1 项失败（已知基线 `test_mysql_cli_reaches_login_and_exits`），报告 `20261206-214212-product-base-5-6ef513a.log`。
- **遗留问题**：赠送停用的「引用规则检查」待 GIFT-01 交付后接入；CLI 与 Web 入口未接入。


### [2026-12-07] 列表页超宽表格的页面网格列宽修正
- **现象**：器械管理、场地管理、教练管理三个页面的独立视觉评审量到同一问题——表格里有一列取较长值时 1024～1280 宽整页横向滚动（器械页 1024 下超出视口约 370px、场地页 216px、教练页 13.58px），「超宽的表格在面板内横向滚动」没有发生。
- **原因**：`.page` 是没有列模板的隐式单轨网格，网格项默认 `min-width: auto`，轨道宽取各网格项的最小内容宽；表格所在区块没有限宽，不折行的单元格把最小内容宽抬进轨道，记分牌、筛选条、表格、分页条一起被撑宽。会员列表用 93 个汉字的姓名夹具（合同上限 100 个码点内）实测：1024 / 1152 / 1280 / 1440 四档视口的整页滚动宽都是 2028（四档视口宽分别是 1024 / 1152 / 1280 / 1440），四个区块外宽都被抬到 1747.58。
- **改法**：根因在网格轨道的最小尺寸，在容器上修一次——`.page` 显式写 `grid-template-columns: minmax(0, 1fr)`，`.page` 的轨道不再被任何深度的内容撑开，超宽内容是被裁切还是可以滚动取决于它外层的面板。只加这条列定义时表格不再撑宽页面，但改为被 `overflow: hidden` 的面板裁掉右缘（1024 档表格右缘 2026.58 对面板可见右缘 992，面板 `overflow-x` 计算值仍是 `hidden`），从「整页横滚」变成「内容被裁」更糟，据此配套给列表区块的面板加 `.table-block > .sheet { overflow-x: auto; }`（横向可滚、纵向仍裁切，圆角照旧裁切内容；特异度高于 `.sheet`，不用 `!important`）。
- **实测**：两条规则都加上后，长姓名夹具四档视口整页 `scrollWidth === clientWidth`，面板 `scrollWidth` 1746 对 `clientWidth` 710 / 838 / 966 / 1126，`overflow-x` 计算值为 `auto`，表格右缘收在面板滚动范围内；短数据下记分牌、筛选条、面板、分页条外宽与修正前一致（1024 档 712、390 档 358、1440 档 1128），筛选条里搜索框 496、编号框 200、按钮 78 的宽度不变。


### [2026-12-07] 共享样式修正：低调按钮底色与窄屏记分牌筛选标签
- **变更内容**：`frontend/src/app/styles.css` 两处——`.btn-quiet` 追加 `background: transparent;`（此前只设高度、内边距与文字色，按钮落下浏览器默认底色：深色主题是中灰实心块 rgb(107, 107, 107)，浅色是 rgb(240, 240, 240) 的淡方底）；≤719px 段 `.board__cell--filter .board__label` 追加 `flex: none; white-space: nowrap;`（此前标签 `flex-shrink: 1`、`white-space: normal`，390 宽筛选摘要两段放不下时标签被挤掉不到 1px 后跟着折成两行）。`frontend/tests/e2e/design-system.spec.ts` 追加两条浏览器用例守住这两条规则。`.btn-quiet` 悬停态自带底色、禁用态由优先级更高的 `.btn:disabled` 决定仍显示禁用底色，均不受影响。
- **原因**：独立视觉评审在课表页（会员 `/sessions`、教练 `/coach/sessions`）发现两处共享样式缺陷，根因都在 dev 的共享规则里；会员列表页复测时两处都复现（窄屏标签是本次修正前量测确认的）。dev 上用 `.btn-quiet` 的只有会员列表筛选条的「清除筛选」。
- **验证**：Vitest 全量 168 项通过（19 个文件）；生产构建（含 `vue-tsc --noEmit`）通过；统一入口带过滤器的浏览器用例 2 条全部通过。取证量测见测试笔记同日条目。
- **遗留问题**：无。



### [2026-12-07] 会员资料修改页的第八轮审计修正（PR #31，对应 CodeRabbit 第十轮增量审计）
- **变更内容**：`MemberEditPage.vue` 三块：① 详情查询的 `queryFn` 对 2xx 响应体过 `isMemberView`，不通过抛 `ApiError`（502、消息「服务返回的会员资料格式不正确。」）让查询进错误态（页面显示加载失败与重试，不回填表单）；② 新增已确认的离开 `departing`（与目标路径 `departurePath`）：离开确认选「放弃」时置位，导航结束（成功随卸载清理、失败或被取代由 `router.afterEach` 按路径复位、新守卫调用先复位）前输入只读、保存禁用，保存成功后不再发起回详情的跳转去取代它，页面直接进入已保存状态（绿条「资料已保存。」，导航失败后换成既有的「没能返回详情页」措辞）；③ `syncCache` 返回是否写入了详情缓存，留在页面回填统一走 `staySaved`：有竞争写入时不能拿 `PUT` 返回值当表单原值（会把旧联系方式随下次只改姓名的保存发回去），改为按编号重读（`reloadLatest`，读取期间 `verifying` 只读），失败或响应体不是会员对象进「未取回」态（`unresolved`、黄条提示、`reloadPending` 让「重新确认」重做重读而不是三方比较核实）。模板的重新确认按钮改调 `reconfirm()`。测试：单元新增 9 条、删 1 条（107 → 115）、既有「回详情被拦」的恢复断言补不重读核对；浏览器测试的离开确认用例补真实焦点断言（键盘打开对话框、「继续修改」获得焦点、关闭后焦点回「返回详情」），jsdom 替身模拟的焦点断言删除（替身本身保留）。文档：前端架构分册第 7 节（已确认离开、留在页面的回填规则、初始响应校验、写入标记限定说法）与第 8 节计数、`frontend/tests/README.md` 覆盖句；设计决策新增两个取舍条目；开发日志与测试笔记各一条。同轮更正 2026-11-30 条目的测试计数：`member-edit-page` 当时实为 44 项通过（另 3 条 `it.todo`，合计 47；原始输出核对），rebase 后全量 Vitest 为 217 + 3 todo（原记 215 系笔误，按 168 + 44 + 2 + 1 + 2 = 217 对齐同日验证条目与测试笔记）。
- **原因**：CodeRabbit 第十轮增量审计 7 条，逐条核实全部成立：① 开发日志对写入标记「重建由另一个标记显出来」说得过满，两标记恰好都相同的写入认不出来（Minor，措辞加限定，同步代码注释与两份文档）；② 同上条目的测试计数自相矛盾（47 应为 44 通过 + 3 todo，215 应为 217；Minor，考古核对原始输出后更正）；③ 初始 `getMember` 的 2xx 响应缺 `name` 会让 `fill` 计算原值时抛错（Minor，`queryFn` 校验）；④ 保存中确认「放弃」后 `PUT` 成功，回详情的跳转会取代用户已确认的导航（Minor，`departing` 拦截）；⑤ 回详情被拦且详情缓存被竞争写入时，`PUT` 返回值被当表单原值回填，下次只改姓名的保存会把旧联系方式发回去（Major，按编号重读）；⑥ 保存中确认「放弃」后 `PUT` 被拒，`rejected` 把表单解锁，导航随后提交会无声丢弃新草稿（Minor，`departing` 期间保持只读）；⑦ 单元测试靠 `<dialog>` 替身模拟的焦点断言只证明替身行为（Minor，移到浏览器测试）。
- **测试**：`member-edit-page.test.ts` 新增 9 条（初始响应缺 `name` 的加载失败与重试、已确认离开后 `PUT` 成功不回详情、其导航失败后恢复可编辑、`PUT` 被拒期间保持只读、无关导航失败不误清、被取代的导航不误留只读、竞争写入时按编号重读并发出的联系方式是读回值、重读失败的网络错误与畸形响应体两分支）、删 1 条焦点替身断言（107 → 115）。变异核对 5 项全部被用例抓住：去掉 `departing` 对 `router.push` 的拦截 3 项失败；`locked` 不并入 `departing` 5 项失败；有竞争写入时改回直接 `fill(view)` 3 项失败；`afterEach` 不比较路径直接复位 1 项失败；去掉 `queryFn` 的 `isMemberView` 校验 1 项失败。Vitest 290 项通过（20 个文件，另 3 条 `it.todo`）、`npm run build` 通过；Edge Playwright 52 项通过（含新焦点断言；`ConfirmDialog.vue` 无需改动，真实浏览器初始焦点已落在「继续修改」）。
- **遗留问题**：无新增。


### [2026-12-07] 会员资料修改页的第七轮审计修正（PR #31，对应 CodeRabbit 第九轮增量审计）
- **变更内容**：`MemberEditPage.vue` 一处：详情缓存「在请求期间有没有被写过」的判定（`writtenSince`，`syncCache` 与 `competesWith` 共用）从「时间变大、或时间相同而次数变大」放宽为「时间或写入次数任一变化即算写过」，相关注释同步。文档：前端架构分册第 7 节的写入标记判定，后台刷新的例子从「没被写过」移到「缓存已被写过」的情形并写明返回值不得覆盖缓存条目；第 8 节清单与计数；设计决策同日条目改为最终判定并补时钟回拨的动机，2026-11-30 修改资料条目补「结果未知后再保存可能被迟到的上一次 `PUT` 覆盖」的局限，上一条的更新说明同步；开发日志与测试笔记各一条。功能清单本轮不动。
- **原因**：CodeRabbit 第九轮增量审计 4 条，逐条核实全部成立：① 合同把「时间与次数都没变」写成「没被写过」，却把「后台刷新已经读到保存后的值」放在这个分支当例子，而刷新本身是一次缓存写入，读者会推成返回值可以覆盖该缓存条目（Minor，只改措辞）；② 系统时钟回拨时，快照之后的一次写入可能时间更小、次数更大，「时间优先」把它判成「没被写过」，`syncCache` 会用核实取回的值覆盖竞争值——`dataUpdatedAt` 与 `dataUpdateCount` 都只在成功写入时变化，任一变化即算写过：回拨（时间变小）与缓存清空后重建（次数重置）多数情况分别由另一个标记显出来；两个标记恰好都相同的写入（例如重建后的首次写入与快照同毫秒且次数同为 1）认不出来，后果是详情缓存短暂留着较旧的值，直到下次刷新（Minor）；③ 设计决策写「结果未知后改输入再保存不丢数据」，这只在前一次 `PUT` 先提交时成立：后端 `update_member` 行锁后无条件 `UPDATE`、没有版本号或请求编号，超时的那次 `PUT` 若仍在服务器上排队，可能晚于后一次保存提交并把它覆盖，而页面已显示后一次保存成功（Minor，只补局限说明，杜绝对策属合同变更另行决定）；④ 两条「`PUT` 在途被写入竞争值」的用例里刷新替身恒返回第三方值，若保存完成时错先写入提交值再失效，随后的重取会把第三方值取回来，末值与失效两个断言都测不出「写入了详情键」（Minor，补 `setQueryData` 断言）。
- **测试**：`member-edit-page.test.ts` 新增 2 条、改写 2 条（105 → 107）：拨回时钟（`vi.setSystemTime`）后写入第三方值（时间变小、次数变大）的 `PUT` 路径与核实路径；两条在途竞争用例在放行 `PUT` 前监视 `queryClient.setQueryData`、断言完成时没有以详情查询键调用过。变异核对 2 项全部被用例抓住：`writtenSince` 换回旧判定时恰为 2 条新用例失败；`syncCache` 改成先写详情键再失效时 35 项失败（含意见 ④ 的两条用例与同路径的其余缓存写入用例）。Vitest 282 项通过（另 3 条 `it.todo`）、`npm run build` 通过；本轮没有重跑浏览器测试（改动都在单元可达的路径上）。
- **遗留问题**：③ 的局限要杜绝需给 `update_member` 加版本号或请求编号，属合同变更，另行决定；PR 正文「已知局限」随本条补充。


### [2026-12-07] 会员资料修改页的第六轮审计修正（PR #31，对应 CodeRabbit 第八轮增量审计）
- **变更内容**：`MemberEditPage.vue` 一处：详情缓存「在请求期间有没有被写过」的判据从单个写入时间改成写入标记（时间加写入次数，`dataUpdateCount` 每次成功写入缓存都加一）。提交与核实每轮发出请求前记下标记（`Attempt.snapshot`，原 `snapshotAt`；`cacheWriteMark`，原 `cacheWrittenAt`），返回后按「时间变大、或时间相同而次数变大」判断（`writtenSince`），`syncCache` 与 `competesWith` 共用；其余规则不变。文档：前端架构分册第 7 节的写入标记措辞与「重新确认」的两轮规则（上一轮合同里「只再查一次」与实现不符）、第 8 节清单与计数；`frontend/README.md` 补「再读之后仍对不上时进“未得出结论”」的情形；`frontend/tests/README.md` 的覆盖与写法提示（等几毫秒的旧提示作废）；设计决策新增条目并给上一轮条目加被取代说明；功能清单 FE-MEM-03 计数。
- **原因**：CodeRabbit 第八轮增量审计 5 条，逐条核实全部成立：① 「重新确认」后 `verify()` 仍按两轮规则读，合同却写「只再查一次」（Minor，只改措辞）；② 写入时间只记到毫秒，同一毫秒里落在快照之后的写入被 `writtenAt <= snapshotAt` 当成「快照之前写的」——核实跳过第二次读取，`syncCache` 还可能用核实取回的值覆盖竞争值；直接改 `<` 会让「没被写过」的常态（等值时间）被误判成竞争，改用写入次数分先后（Minor）；③ 测试笔记写「只让原会员的详情失效」，实现对详情与列表两键都失效，该用例只断言详情键（Minor，只改措辞）；④ `frontend/README.md` 的「结论照常」没写「第二次读数不是提交值、又与缓存对不上时进“未得出结论”」的情形（Minor，只改措辞）；⑤ 「再读取回提交值」的用例没断言缓存不被写入，实现若先写入再失效也能通过（Minor，补 `setQueryData` 断言）。
- **测试**：`member-edit-page.test.ts` 新增 2 条、改写 1 条（103 → 105）：冻结 `Date.now` 造同毫秒写入的核实与 `PUT` 两条路径；「再读取回提交值」用例补详情键不被写入的断言。把源码换回上一轮时这 2 条新用例失败；变异核对 3 项全部被用例抓住（比较与写入判定分别回到只按时间、`syncCache` 先写入再失效）。Vitest 280 项通过（另 3 条 `it.todo`）、`npm run build`；本轮没有重跑浏览器测试。
- **遗留问题**：同毫秒写入出现在核实第一轮时多一次读取、出现在结论处时把写入换成失效，都是罕见边界上的保守行为。



### [2026-12-07] 记分牌加载态骨架条视觉评审修正
- **变更内容**：视觉评审在三处需要修正，都在样式与用例层：`styles.css` 不超过 719px 的块里给「每页」格的内容行补 `align-self: center`，加载态两条骨架条不再上下错开 4px；`.board .skeleton i` 的底色从轨面悬停色换成轨面内线色，对记分牌底色的实测对比从浅色 1.15:1 / 深色 1.21:1 提高到 1.54:1 / 1.43:1（与列表区骨架条同量级）；窄屏块里骨架条由 `width: 96px` 改为 `flex: 0 0 96px; width: 96px`，390 档宽度不再依赖收缩生效。`design-system.spec.ts` 的骨架条用例宽度列表加 1023 档，并按档断言对齐：桌面与平板档两条骨架条各自与所在格标签左缘相差不超过 1px，手机档两条骨架条顶边 y 相差不超过 1px。
- **原因**：首轮修正让骨架条可见后，评审发现手机档两条骨架条上下错位、骨架条对底色对比度过低；首轮取证的深色截图因脚本在 `addInitScript` 里设置主题而全部失效，同轮补拍两主题量测并更正测试笔记。
- **测试**：补拍脚本在导航之后用 `page.evaluate` 设置主题，对四档 × 浅色与深色量测（数值见测试笔记同日「视觉评审修正验证」条目）；Vitest 168 项通过（19 个文件），`npm run build` 通过；Edge 通道全量浏览器用例由负责人在提交 `ddccd68` 上统一运行（`--workers=1`），46 项通过（0 失败，53.5 秒），骨架条用例的四档对齐断言通过。


### [2026-12-07] 记分牌加载态骨架条宽度修正
- **变更内容**：`styles.css` 记分牌规则组里给 `.board .skeleton` 补 `flex: 0 1 160px`——桌面与平板的记分牌条是网格，格子宽度由轨道分配，骨架条不再塌成 0；≤719px 块里另给 `.board .skeleton` 定宽 96px（与 32px 的数字相称），手机档记分牌条按内容定宽，`flex-basis` 不参与格子这层内在尺寸解析，只改基准宽度格子仍会塌成 0，定宽后格子才撑得开。`design-system.spec.ts` 在加载态高度用例之后新增一条独立用例：四档加载态各有两条骨架条，内部条宽不低于 48、高在 15～17 之间、落在所在格内、页面无横向滚动，数据到达后骨架条消失且总数显示。
- **原因**：骨架条里只有一个空元素、内容宽度为 0，作为 flex 子项不伸长时整条宽度就是 0，视觉评审发现加载态标签下方一直是一片空白，三档宽度都看不见骨架条。
- **测试**：临时开发服务器实测 1440 / 1023 / 720 / 390 四档加载态（浅色；深色截图当时因主题设置时机不对而无效，随后在视觉评审修正一轮补拍了两主题量测，见上方条目与测试笔记同日条目）；Vitest 168 项通过（19 个文件），`npm run build` 通过；Edge 通道全量浏览器用例在 `e01c8fd` 上 46 项通过（0 失败，47.0 秒，日志见工作树 `tmp/e2e-scoreboard-skeleton.log`）。


### [2026-12-07] 共享记分牌条平板宽度排布修正
- **变更内容**：`styles.css` 的 `@media (max-width: 1023px)` 块内给记分牌条补齐窄网格放置规则：条纹跑道 `grid-row: 1 / span 2` 贯穿两行，「每页」格与「筛选」格显式写 `grid-column`，「每页」不再被自动放置进 16px 的条纹列；视觉评审后同块 `.board` 规则补 `min-height: 192px`（桌面单行 96px 的两倍），两行结构下加载与翻页的骨架态不再从 195px 缩到 156px；`design-system.spec.ts` 列表页三档循环后插入一条 720 / 768 / 1023 宽的核对用例（无横向滚动、三格避开条纹列、格宽与整条高度在紧凑范围、两主题整条高度差不超过 2px），另插一条加载态用例（平板两档加载与已加载整条高度差不超过 8px，390 档两态都不超过 72px）。
- **原因**：720～1023px 宽下「每页」格只有 16px 宽，文字逐字换行把记分牌条撑到 369px 高，右侧大片空置；平板宽度的排布此前没有核对用例。两行结构没有配套最小高度，请求期间整条 195 → 156 → 195，下方工具栏与表格上下跳 39px（桌面单行档只有 7px）。
- **测试**：临时开发服务器实测五档视口（720 / 768 / 1023 / 1440 / 390）浅色与深色的记分牌与三格包围盒，修正区间整条高度回到 195px（深色 197px），1440 与 390 档尺寸不变；最小高度补上后加载态 192px、已加载 193.19px，两态相差 1.19px，390 档 56 / 64px 与改前一致、1440 档 96 / 101.19px 与桌面既有水平一致；Vitest 168 项通过（19 个文件），Edge 通道 `--workers=1` 全量浏览器用例在提交 c6a4a39 上 45 项通过。



### [2026-12-07] 器械域第一轮审计修正（PR #39）
- **变更内容**：处理 CodeRabbit 对器械与维修单元的第一轮 11 条意见。`src/db/equipment_repo.py`：`update` 写入后的回读从普通 `get()` 改为同事务按主键的 `SELECT ... FOR UPDATE`（新私有方法 `_locked_view`），`has_open` 的 docstring 写清锁定读不能换普通读的原因与间隙锁代价；`src/logic/equipment_logic.py`：模块注释撤回「不需要 1213 死锁重试」的说法，`report_fault` 对 MySQL 死锁错误 1213 用新会话重试一次（与评价创建同款），`create_equipment` 与 `report_fault` 在提交未知时把服务已返回的主键补到 `OutcomeUnknownError.record_id`；`src/services/equipment_service.py`：状态筛选先判字符串类型再判取值，列表等不可哈希值抛 `InvalidInputError` 而非 `TypeError`；`src/ui/cli/formatters.py` 的 `_text` 转为公开的 `escape_text`，修改器械的两条提示语对存储名称与位置转义后再拼接。
- **测试修正**：集成用例——成对 CHECK 负向用例断言 MySQL 错误号 3819 并补成对齐备的对照插入；修改器械断言返回视图的新名称与位置；报修 vs 报废竞争用例的终态断言与赢家绑定；锁序断言比较第一条器械锁与第一条维修记录锁的捕获位置；新增空表上两台不同器械并发报修双提交用例（两个线程用会员与教练两个操作者，第二个 Barrier 让两个事务都取得间隙锁后再插入）；四个并发用例的上界注释改为写明真实来源（Barrier 超时、其中两条用例的结果收集超时、客户端 30 秒读写超时）。单元用例——仓储替身断言 update 回读语句带 FOR UPDATE；用例层补 1213 重试三例与提交未知带编号两例；服务层替身挂同一父替身断言跨仓储锁序；CLI 补提示转义用例。
- **原因**：`has_open` 的锁定读在未命中时留间隙锁，空表上不同器械的并发报修互相等待成环、被 MySQL 以 1213 回滚其一（专用环境实测：去掉重试后并发用例以 1213 失败在 `INSERT INTO maintenance_records`）；`update` 的回读改锁定读的原因是值没有变化的 UPDATE 不改写行，本事务的普通读仍回到事务快照，而修改器械时用户可能提交与现值相同的名称或位置，普通回读会带回旧资料；提交失败路径丢掉核实编号违反「提交失败携带核实编号」的项目规范；状态筛选与提示转义是输入校验与终端自卫缺口。
- **验证**：`python -B -X utf8 -m src.cmd.test unit` 1070 passed（基线 1063）；契约两入口不变；每处修正做了变异核对，细节见测试笔记同日条目。MySQL 集成用例 18 条在 labs 通过（提交 `404e618`：`tests/integration/test_equipment.py` 18 passed，109.80 秒；全套 1 failed（已知基线 `test_mysql_cli_reaches_login_and_exits`）/ 1187 passed，746.12 秒）。
- **遗留问题**：`EquipmentRepository.set_status` 与 `MaintenanceRepository.finish` 的回读仍是普通一致性读。两处只在状态确实变化时执行（同状态在前置复核处被拒），行被本事务改写后普通读看到的是以取得行锁时的最新已提交版本为基础的行，名称、位置等其他列在取锁前提交的并发修改会一并带回；这依赖「本事务改写过的行对普通读可见」这一引擎行为，值没有变化的 UPDATE 不适用。本次没有把这两处改成锁定读。并发竞争用例的逐用例超时未引入（Windows 无 SIGALRM），上界由客户端读写超时保证。


### [2026-12-07] PR #40 第一轮自动审计的五条修正
- **变更内容**：① `CourseLogic` 的三个创建方法在提交结果未知时把服务返回的新记录编号回填到 `OutcomeUnknownError`（沿用 `member_logic` / `auth_logic` 的既有做法；创建的编号在服务返回前未知，无法像修改与启停那样预先传入事务）；② 三个目录服务的同目标状态启停分支不再 `repository.get()` 回读，改为直接用锁定行构造 View 返回——REPEATABLE READ 下普通一致性读沿用事务先前快照，锁定行才是本次观察到的事实；③ `list_sessions` 的时间窗口起止改为比较 `require_timestamp` 归一化后的 UTC 值，夏令时回拨的重复小时内不再按墙上时间误判（跨 fold 合法窗口被拒、反向窗口漏拒）；④ CLI 课表浏览的日期范围两端只计算当天 00:00（不含终点不需要次日），单日窗口遇到 `9999-12-31` 无次日时抛 `InvalidInputError` 交操作边界提示重输，不再让 `OverflowError` 当未知异常退出 CLI；⑤ 固定日期的可见性用例（集成两条、单元一条）把 `course_service.datetime` 固定到种子时刻之间的固定时刻（`tests/support/clock.py` 新增参数化的 `utc_clock_at`），用例不再随真实时间在种子日期过后失效。
- **原因**：PR #40 第一轮自动审计提出五条意见（一条 Major 关于测试时钟、四条 Minor），逐条对照代码核实后场景均成立，全部采纳。
- **测试**：单元新增 5 项（创建提交未知带编号、三服务同状态返回锁定行、窗口 UTC 比较）并改写三条同状态旧用例，CLI 新增 3 项日期上界用例；每处修正做过变异核对（还原旧写法对应用例以断言失败的方式失败）。本机全量 `src.cmd.test unit` 通过；专用测试环境（labs，真实 MySQL）全套 `all` 模式在提交 `773ca83` 上 1171 项中 1170 项通过、1 项失败（已知基线 `test_mysql_cli_reaches_login_and_exits`），报告 `20261206-184824-course-r1-773ca83.log`。
- **遗留问题**：无新增。


### [2026-12-07] 教练、课程模板与场地管理及课次只读查询
- **变更内容**：`src/db/course_repo.py` 实现 `CoachRepository` / `CourseRepository` / `RoomRepository` 的增改查启停与 `SessionRepository` 的课次只读查询（`list` 接收 `scope_coach_id` 与 `bookable_after` 范围参数，COUNT 与当页共用同一筛选）及停用前的 scheduled 锁定当前读检查（`SELECT 1 … LIMIT 1 FOR UPDATE`）；`coach_service` / `course_service` / `room_service` 完成输入校验、管理员权限与非管理员只看启用资源的服务层过滤；`course_logic` 装配会话与事务，写入口带 1213 死锁重试一次与提交未知上报，提交后按方向记 `coach.activate/deactivate` 等日志；`src/logging/events.py` 补 12 个目录与课次查询的操作名；`list_sessions` 教练传入的 `coach_id` 查询条件覆盖为本人编号（初版透传，与合同与自身注释矛盾，labs 验证时修正）；CLI 课程菜单管理员 20 项、其他角色 8 项，场地详情可按门店日期换算 UTC 窗口查看课次。
- **原因**：交付功能清单 COACH-01/03/04/05、COURSE-01/04/05/06/07/08/09/11 与 COURSE-10 的查询部分；为排课功能提供锁序与课次查询合同。
- **遗留问题**：创建、取消与结束课次（COURSE-02、COURSE-03、COURSE-10）仍为占位，随后续排课与预约的功能交付；账号与教练档案的关联由 AUTH-05 的 `AuthService.link_coach` 承接。



### [2026-12-07] 修复测试连接池的会话级设置泄漏
- **变更内容**：测试引擎在连接归还连接池时把 `innodb_lock_wait_timeout` 恢复为服务器默认值（`tests/support/mysql.py`）；新增守护用例 `tests/integration/test_session_settings.py`；`tests/README.md` 补充连接池与会话级设置的说明。审计后补充：归还监听对已失效的连接（SQLAlchemy 以空连接调用 `checkin`）直接返回，监听提到模块级并补 3 条替身单元用例；README 写明恢复范围只有 `innodb_lock_wait_timeout`。
- **原因**：并发用例把锁等待超时调到 1 秒后，连接带着这个会话级设置回到池里，后续取到它的用例继承了 1 秒超时；产品仓储的行锁用例因此以 1205（锁等待超时）失败，而且随连接分发顺序时过时不过。
- **遗留问题**：无。


### [2026-12-06] 会员资料修改页的第五轮审计修正（PR #31）
- **变更内容**：`MemberEditPage.vue` 三处：① `verify()` 改为最多读两轮，比较只用核实读数——读数返回后详情缓存在请求期间被别的查询写过、且写进去的档案与读数对不上时自动再读一次；第二次读数等于提交值视为已保存，不是提交值且仍与缓存对不上则进入“未得出结论”；写进缓存的值与读数相同时不读第二次，页面已不拥有这次提交时不读第二次。“取消在途查询后取缓存写入时间”从 `syncCache` 拆成 `settleCache`，保存成功与核实共用，`syncCache` 改为同步并接收写入时间。② `loadLatest()`（“载入最新值”）先取详情缓存里当前的会员档案，是会员对象就用它回填，否则用提示里的快照。③ 新增 `expireCacheOnLeave()`：先取消在途的详情查询，再做不触发重取的失效（`refetchType: 'none'`）；`expireIfUnresolved()` 在提交记录存在且阶段为 `unresolved` 时调用它，入口是 `resolveLeave(true)`、`reset()` 与 `onBeforeUnmount`。页面已不拥有时的迟到结果路径（`expireCache`）保持默认失效。文档：前端架构分册第 7 节把“不再拥有”与“缓存已被写过”拆成两句（上一轮日志记录的拆句当时没有落到合同段落），核实段改为自动再读的规则，离开时的失效补上“先取消在途、不触发本页重取”与卸载、重置两个入口，第 8 节清单与计数；设计决策新增条目并给上一轮条目加被取代说明；功能清单 FE-MEM-03 的说明与计数；`frontend/tests/README.md` 的覆盖与写法提示。
- **原因**：PR #31 上一轮审计修正之后 CodeRabbit 的增量审计 4 条，逐条核实都成立：① 合同把“页面已不拥有”与“缓存已被写过”并成一句，读成缓存被写过就不回详情（Minor；实现与决定记录都是“只有不拥有才不回详情”，只改措辞）；② 按缓存写入时间选比较用的观察值会选到过时的值——写入时间只说明响应何时到达，保存之前发出的后台刷新可能读得更早、回来得更晚（Minor）；③ “载入最新值”只用提示里冻结的快照，提示之后缓存被后台刷新更新时，只改名再保存会把之后的变化覆盖回去（Major）；④ 未得出结论时确认离开的默认失效让仍挂载的本页查询立刻重取，读到保存前的值并被标成新鲜；核实中确认离开、请求在跳转提交前失败时，页面带着“未得出结论”卸载或重置，没有人失效（Minor，两段）。
- **测试**：`member-edit-page.test.ts` 改写 3 条、新增 10 条（核实期间缓存写入的四种组合各自动再读、相同值不读第二次、页面已不拥有时不读第二次、再读期间缓存又被写入的两种结果、载入最新值用缓存里更新的值、未得出结论时离开不重取与先取消在途读取、核实中离开后请求才失败的卸载与换会员两个入口），93 → 103；把源码换回上一轮时这 12 条失败；变异核对 16 项全部被用例抓住。Vitest 278 项通过（另 3 条 `it.todo`）、`npm run build`、Edge Playwright 52 项通过（用例未改，重跑确认）。
- **遗留问题**：核实时读数与缓存对不上要多读一次；后台刷新频繁时第二次仍可能对不上，这时进入“未得出结论”，由用户点“重新确认”。

### [2026-12-06] 器械台账、报修、完成维修与报废（EQ-01～07）
- **变更内容**：实现器械域全链路。`src/db/equipment_repo.py`：`EquipmentRepository`（get/list/create/update/set_status/lock）与 `MaintenanceRepository`（get/lock/list/create/finish/has_open），LIKE 关键词转义，列表按 id 升序、历史按 reported_at 降序稳定分页，`has_open` 以 `FOR UPDATE` 检查未完成维修；`src/services/equipment_service.py`：8 个方法按合同 14.2 做身份复核、角色权限矩阵（创建、修改、完成维修、报废与查看维修明细仅管理员，查询与报修对所有已登录角色开放）与状态机；`src/logic/equipment_logic.py`：8 个入口管理事务、异常映射（重复资产编号转 `ConflictError` 不重试）与提交后的成功日志；`src/ui/cli/handlers/equipment.py` 8 个处理器带筛选交互与确认，`equipment_menu` 8 项按角色过滤，`format_maintenance` 增加「未修复/已修复」状态行，`events.py` 增查询操作名 `EQUIPMENT_QUERY`。
- **状态机与锁序**：available → maintenance → available（报修、完成维修）、available → retired（报废，要求没有未完成维修），retired 是终态；修改资料对三种状态都允许且只写名称与位置。锁序固定为器械行锁在前、维修记录锁在后，报修与完成维修的时刻都在全部业务锁取得并复核后单次生成。
- **测试**：新增 `tests/unit/test_equipment_service.py`（61 项）、`test_equipment_logic.py`（22 项）、`test_equipment_cli.py`（18 项）、`tests/unit/db/test_equipment_repo.py`（23 项）与 `tests/integration/test_equipment.py`（17 项，MySQL，含解决字段成对 CHECK 的负向用例）；菜单与契约测试、`tests/api` 全量通过；收尾全量 `src.cmd.test unit` 1029 项通过。
- **labs 验证**（2026-12-07）：MySQL 集成用例经 labs 通道四轮后全部通过。首轮失败根因是 fixture 缺 member/coach 档案关联（`verify_actor` 复核失败）；期间还修掉并发用例的 Barrier 死锁（先收结果再提交第二个任务、函数体漏调业务方法，补 60 秒超时兜底）；第二轮暴露真实行为问题——报废器械上重复完成维修被幂等返回静默吞掉，改为报废优先于幂等返回并补单元用例；第三轮复核顺序改过头误拒正常重复完成，最终定为报废优先、幂等次之、状态一致性最后。审计后补 CHECK 负向用例并重跑，17 条全部通过。细节见测试笔记同日条目。
- **遗留问题**：Web 路由未接入（前端线另行接入）。

### [2026-12-06] 会员归档与恢复三层及 CLI 会员菜单（MEM-01～04、MEM-06）

- **变更内容**：实现 `MemberRepository.set_status`（行锁内写 status、archived_at、updated_at 三列并按主键回读）、`MemberService.set_member_status`（仅管理员；锁定后复核状态，已是目标状态幂等返回当前视图，非法状态值与编号在触库前拒绝）、`MemberLogic.set_member_status`（单事务提交，提交未知带会员编号核实，成功后归档记 member.deactivate、恢复记 member.activate）；`Operation` 枚举会员分节追加 `MEMBER_QUERY` 与 `MEMBER_SET_STATUS`；`MemberHandler` 实现建档、详情、列表、修改、归档恢复五个处理器并新增按请求编号核实入口，`member_menu` 按角色登记六个菜单项（会员可见详情与列表，前台与管理员可建档修改，仅管理员可归档恢复）。
- **原因**：MEM-06 三层停在占位；MEM-01～04 的服务与用例层已实现但命令行没有入口，命令行用户无法使用会员功能。
- **测试**：单元新增 service 8 项、repo 4 项、logic 6 项、CLI 17 项；MySQL 集成新增 5 项（归档恢复写入与约束、权限与非法输入拒绝、归档不动预约卡课包收款、并发归档与改资料、重复归档幂等），在专用测试环境按 `-k member_profile` 运行。
- **遗留问题**：归档后拒绝新销售、新预约与卡来源入场的校验随预约、销售与入场功能落地后验收；MySQL 集成用例的专用测试环境运行结果以测试笔记为准。


### [2026-12-01] 会员资料修改页的第四轮审计修正（PR #31）
- **变更内容**：`MemberEditPage.vue` 两处：① `verify()`——核实 `GET` 返回并通过 `isMemberView` 后，若详情缓存在发出 `GET` 之后被别的查询写过（`cacheWrittenAt > snapshotAt`）且缓存里是会员对象，就用缓存里那份作为比较与 `syncCache` 的输入（`observed`）：等于提交值 → 已保存、回详情留标记；第三方值 → 冲突提示并可“载入最新值”；等于原值 → 仍是“保存没有成功”；`syncCache` 照旧只失效不覆盖；缓存里没有可用的值时退回核实读数。② `resolveLeave(true)` 在 `attempt` 存在且 `phase === 'unresolved'` 时先 `expireCache(attempt)`；`resolveLeave(false)` 不失效；不重发 `PUT`。合同措辞：前端架构分册第 7 节把“页面已不拥有这次提交”与“缓存已被写过”拆开——`PUT` 已被服务器确认时即使缓存被写过也照常回详情并留标记，只有页面已不拥有才不改界面。
- **原因**：PR #31 第五轮修正后 CodeRabbit 的增量审计 4 条：① 核实期间缓存被刷新写成提交值 B 后，`verify()` 仍拿核实读到的 A 比较，提示“保存没有成功”并允许再保存，与缓存矛盾（Major）；② 核实失败进入“未得出结论”后页面上没有在途请求，用户确认离开或换会员后不再有人失效原会员缓存，30 秒内详情显示保存前的值；③ 合同把两种情况混在一句；④ “正在确认…”用例的 `getMember` 替身立即返回，一次 `flushPromises` 后核实、缓存同步与回详情都完成，断言读到的是卸载前的最后一个标签。
- **测试**：`member-edit-page.test.ts` 改写 2 条（核实期间缓存写入提交值 → 已保存并回详情留标记、缓存仍是提交值；“正在确认…”用例改为扣住核实 `GET`，断言按钮文字与禁用后再放行）、新增 7 条（缓存写入第三方值 → 冲突并可载入最新值、缓存写入原值 → 保存没有成功、缓存里不是会员对象 → 退回核实读数；未得出结论时确认离开经“返回详情”/ 侧栏 / 换会员各让原会员的详情与列表键失效，“继续修改”不失效不发请求），86 → 93；变异核对新增 6 项全部被用例抓住，连同前 18 项重跑仍全抓。Vitest 268 项通过（另 3 条 `it.todo`）、`npm run build`、Edge Playwright 52 项通过（用例未改，重跑确认）。
- **遗留问题**：缓存里等于原值时仍按“保存没有成功”处理（已知局限：这个读数不是保存没生效的证明）；真实联调待执行。


### [2026-12-01] 会员资料修改页的第二轮审计修正（PR #31）
- **变更内容**：`MemberEditPage.vue` 三处：① 缓存写入的归属规则——新增 `owns(current)`（没卸载且 `attempt` 仍是这次提交），`syncCache` 在 `await cancelQueries` 之后按归属决定写缓存还是只 `invalidateQueries` 原会员的详情键，`submit` / `verify` 的每条结果路径在 `syncCache` 之后、改界面或跳转之前再查一次归属；核实的冲突分支也改走 `syncCache`（先取消在途查询）。② 回详情没走成的恢复——`leaveAsSaved` 把 `router.push` 包进 `try/catch`，以当前路径是否等于详情路径判断是否回成；没回成就清标记，页面仍挂载且仍拥有提交时恢复 `leaving`、阶段回 `idle`、回填保存后的值，顶部绿条“资料已保存，但没能返回详情页，可以点顶部“返回详情”。”。③ 换到另一名会员时丢弃草稿——加 `onBeforeRouteUpdate`（同一编号放行；保存已确认或档案不存在放行；不脏且空闲放行；其余复用离开确认的对话框，“继续修改”中止导航），放行或“放弃”后由 `watch(memberId, …, { flush: 'sync' })` 调 `reset()` 清掉提交记录、原值、输入、错误、提示、阶段与 `leaving`，新会员的查询返回后回填。
- **原因**：PR #31 第三轮修正后的 CodeRabbit 增量审计 6 条：`await cancelQueries` 期间页面可能已卸载（登录失效清掉了缓存），续体仍 `setQueryData` 会在清理之后重建上一会话的条目；确认离开后再进同一会员保存，迟到的旧 `PUT` 响应会盖掉新保存的缓存；核实取回第三方值的分支没有先取消在途查询就写缓存；回详情的跳转被守卫中止或抛错时标记残留、表单停在 `saving` 没有提示；路由换 `memberId` 时复用页面实例，上一名会员的草稿会被发往新会员的 `PUT`；架构分册第 8 节把“换会员”和“卸载”两种用例的结果写成同一句，与当时用例的实际期望不一致。另按追评把设计决策里“等于原值视为没有保存”改成“按‘没有保存’处理，但这个读数不是保存没生效的证明”。
- **测试**：`member-edit-page.test.ts` 改写 4 条、新增 12 条（卸载或换会员后不写缓存、结论不带到新页面 5 条，迟到响应不盖掉新保存 1 条，回详情失败 2 条，换会员的确认与重置 4 条），挂载工具加 `queryClient` 选项以复用同一份缓存；变异核对 24 项，23 项被用例抓住，1 项（重置改成 pre-flush watch）等价。Vitest 244 项通过（另 3 条 `it.todo`）、`npm run build`、Edge Playwright 52 项通过（用例未改，重跑确认）。


### [2026-12-01] 会员资料修改页的第三轮审计修正（PR #31）
- **变更内容**：`MemberEditPage.vue` 五处：① `owns(current)` 加会话身份——实时读 `auth.actor?.accountId`（取不到按 `'anonymous'`）与页面建立时记下的 `owner` 比较，账号变了或会话被清理都按不拥有处理；② `leaveAsSaved` 在 `router.push(详情)` 前调 `resolveLeave(false)`，还没回答的换会员确认按“继续修改”收掉、对话框关闭；③ 标记按次持有——`savedNotice.ts` 的 `markMemberSaved(id)` 返回凭证 `SavedMark`，`clearMemberSaved(mark)` 只在当前标记正是这一次时清，`takeMemberSaved` 读掉时凭证一并作废，页面在 `leaveAsSaved` 里持本次的凭证；④ 新增 `expireCache(current)`（失效详情键与列表键），`submit` / `verify` 每条“页面不拥有”分支里结果未知（网络错误、5xx、非 `ApiError`、2xx 响应体不是会员对象、核实请求非 4xx 失败）时先调它再返回，明确被拒绝（4xx）照旧直接返回；⑤ 不覆盖更新的快照——`Attempt` 加 `snapshotAt`，发出 `PUT` 前与每次发出核实 `GET` 前记下详情缓存的 `dataUpdatedAt`，`syncCache` 在 `await cancelQueries` 后页面仍拥有且写入时间没变大才 `setQueryData`，否则只失效（列表缓存无论如何都失效）。
- **原因**：PR #31 第四轮修正后的 CodeRabbit 增量审计 6 条：登录失效时接口适配先清会话与查询缓存、页面要等跳转登录页的导航提交才卸载，这之间 `PUT` 成功会把上一会话的资料写回刚清空的缓存；换会员的确认还没回答时保存成功，对话框会留到回详情之后，残留的“放弃”会去完成一次已取消的换会员导航；`clearMemberSaved` 按编号清，早先一次回详情迟到以失败结束时会清掉后来同一会员又一次保存的标记；换会员后迟到的未知结果只是返回，`PUT` 可能已经提交而 30 秒内再进原会员详情会显示保存前的值；核实读数可能比缓存里后台刷新写入的值旧，`cancelQueries` 拦不住已写进缓存的结果。第六条是 `frontend/tests/README.md` 的指引与改写后的用例漂移（侧栏离开现在只失效不写入），改写指引。
- **测试**：`member-edit-page.test.ts` 新增 16 条（会话身份 2、收掉确认 2、标记按次持有 1、未知结果失效 4、不覆盖快照 3、接口适配之外的异常 4——主会话复核后补）、改写 2 条（422 不失效、核实失败失效），挂载夹具暴露 `auth`；`member-detail-page.test.ts` 的 `clearMemberSaved` 用例改写为凭证口径并新增 1 条。变异核对 18 项全部被用例抓住；主会话另抽 10 处，9 处被抓，存活的 1 处（`submit` 失败路径去掉非 `ApiError` 这一项）由复核后补的用例抓住。Vitest 261 项通过（另 3 条 `it.todo`）、`npm run build`、Edge Playwright 52 项通过（用例未改，重跑确认；复核后补用例时源码未改，没有再跑）。


### [2026-11-30] 会员资料修改页的审计修正（PR #31）
- **变更内容**：`MemberEditPage.vue` 五处：① 已有资料后后台刷新失败不再换成错误态，保留表单与草稿，表单上方显示“会员资料刷新失败”与“重试”（刷新时 404 仍按“没有找到这名会员”，首次加载失败仍是替换式错误态）；② 离开确认正文按修改是否已经发出区分——草稿保持“返回后这次修改不会保存。”，保存中、核实中、核实未得出结论时改为“这次修改已经发出，返回后页面不再跟进保存结果。”；③ 写缓存前先 `cancelQueries` 取消在途的详情查询，编号、详情查询键、详情路径、提交值与原值在发出 `PUT` 时记成一份 `Attempt`，之后的核实、缓存写入与回详情只用它，不再在 `await` 之后读路由参数；④ 新增阶段 `unresolved`（核实没得出结论）：保存按钮禁用、输入只读、`submit()` 直接返回，只留“重新确认”（只 `GET`）与离开，核实得出任一结论后解除；⑤ 离开守卫对全局跳转（`to.name` 为 `login` 或 `unavailable`）直接放行。`savedNotice.ts` 加 `clearMemberSaved(id)`：跳转完成后当前路由不在详情路径时清掉标记；`styles.css` 加 `.form-state`（刷新失败提示与表单同宽）。
- **原因**：PR #31 的 CodeRabbit 审计 8 条（2 条 Major）：刷新失败替换表单后草稿没法继续编辑，与合同“查询失败保留上一次可用数据并显示刷新入口”不符；对话框承诺“不会保存”与实际不符（放弃后 `PUT` 仍在途、可能成功）；`PUT` 之前发出的详情 `GET` 可能在写缓存之后返回旧值把刚保存的档案盖掉，`await` 之后读路由参数会把缓存写到另一名会员的键；核实未得出结论时还能再发 `PUT`，而第一次可能已经生效，重发会覆盖他人的修改；草稿守卫把登录失效的全局跳转拦成确认对话框；跳转被守卫改向时“资料已保存”标记跨会话残留。
- **测试**：`member-edit-page.test.ts` +14（刷新失败 2、未得出结论 2、缓存写入与提交上下文 6、对话框文案与全局跳转 4），`member-detail-page.test.ts` +1；每条修正做了变异核对（改回旧逻辑时对应用例失败，见测试笔记）。Vitest 232 项通过（另 3 条 `it.todo`）、`npm run build`、Edge Playwright 52 项通过。
- **文档**：前端架构分册第 7 节修改页段落与第 8 节计数、`frontend/README.md`、`frontend/tests/README.md`、`frontend/src/features/README.md`、功能清单 FE-MEM-03 备注；设计决策补核实读不等行锁的已知局限与“未得出结论”态的取舍。
- **遗留问题**：建档页 `MemberCreatePage.vue` 的草稿守卫有同样的全局跳转缺口（在 dev 上、不在本 PR 范围，未改）；未修改时按钮禁用（Q1）、核实失败进入未得出结论态（Q2）、保存中离开也确认（Q4）仍是默认实现，待用户确认，对应 3 条 `it.todo` 占位保留；核实读到“等于原值”不能证明保存没生效（`update_member` 的行锁到提交才释放、核实读不等锁），接受的理由记在设计决策。


### [2026-11-30] 会员资料修改页（FE-MEM-03）
- **变更内容**：新增 `frontend/src/features/members/pages/MemberEditPage.vue` 挂到 `/front/members/:memberId/edit`（前台与管理员，不进侧栏，从详情页的“修改资料”进入）；`api.ts` 加 `updateMember`（`PUT /api/members/{id}`，请求体只有姓名与联系方式）；`validation.ts` 加 `canonicalMemberInput` / `sameMemberInput` 作为原值、提交值与核实取回值的比较口径；`savedNotice.ts` 存保存成功后交给详情页的一次性“资料已保存”标记（模块内存，读到一次即清）；`styles.css` 加 `.form__context`（号牌 + 姓名行）。
- **页面行为**：编号经 `isEntityId` 校验，不合法不发请求；原值与详情页共用查询键；未修改时“保存修改”禁用；提交前过与建档页相同的前端校验；成功后写回详情缓存、让列表缓存失效并回详情页提示一次；422 按 `fields` 行内显示、403 / 404 表单顶部提示，都保留输入；结果未知（网络、5xx、`action=verify`）时不重发 `PUT`，自动按编号取最新值做三方比较——等于提交值视为已保存，等于原值提示“保存没有成功”，都不是提示被他人修改并提供“载入最新值”；核实失败留在表单给“重新确认”；有未保存修改或保存 / 核实进行中时离开先弹确认；页面卸载后迟到的响应只同步缓存。
- **本轮补的响应体校验**：`PUT` 与核实 `GET` 的 2xx 响应体先过 `isMemberView`（PR #30 给建档页加的同一函数）——`PUT` 不通过按结果未知走核实，不写缓存、不跳转；核实不通过按核实失败处理，不把来路不明的值写进缓存或拿去回填。补单测 2 项，分别去掉两处校验时对应用例失败。
- **测试**：Vitest 新增 `member-edit-page` 44 项通过（另 3 条 `it.todo`，合计 47；2026-12-07 第八轮审计修正时按原始输出核对更正），`member-validation` +2、`members-api` +1、`member-detail-page` +2；Playwright 新增 `member-edit.spec.ts` 8 项与 `design-system.spec.ts` 修改页布局 1 项。
- **rebase**：分支基于 `feat/frontend-member-create` 开发，PR #30 合并后 `git rebase --onto` 到 dev 的 `01369c5`，三个提交 patch 不变（`range-diff` 全部 `=`），rebase 后 Vitest 217 + 3 todo（2026-12-07 按新增各项 168 + 44 + 2 + 1 + 2 对齐更正，原记 215 系笔误）、Edge Playwright 43 通过。
- **文档**：前端架构分册第 1、7、8 节补修改页段落与计数；`frontend/README.md`、`frontend/tests/README.md`、`frontend/src/features/README.md` 与功能清单 FE-MEM-03 同步；`tests/README.md` 的详情页覆盖句补上 PR #26 审计修正的两条单测。
- **遗留问题**：真实联调待执行；未修改时按钮禁用、核实失败的提示、保存中离开也确认等为默认实现，待用户确认（PR #31 待决定项），对应 3 条 `it.todo` 占位；页内“返回会员列表”与详情页一样不还原来时的筛选条件。

### [2026-11-30] 会员建档页与待核实命令存储（FE-MEM-01）

- **变更内容**：新增 `frontend/src/shared/pendingCommands.ts`（待核实记录的 Pinia store：键 `gym.pending.{账号}.{操作}.{requestId}`，启动时读入 `sessionStorage`，键名或记录形状不对的条目忽略，保存先写存储再更新内存）与 `shared/requests.ts`（请求编号生成与格式校验，规则与后端 `normalize_request_id` 一致：小写带短横线的标准 UUID，版本不限）；共享组件新增 `NoticeBar`（提示条，错误变体是 `role=alert`）、`FormField`（标签、必填标记、帮助、错误说明与 `aria-*` 的连接）、`ConfirmDialog`（原生 `<dialog>` 确认框）、`PendingCommandsBanner`（外壳顶部的待核实横幅）；会员卡从详情页抽成 `features/members/components/MemberCard.vue`；新增 `features/members/pages/MemberCreatePage.vue` 挂到 `/front/members/new`，`validation.ts` 做建档输入校验，`api.ts` 加 `createMember(input, requestId)` 与 `getMemberByRequest`；`app/pendingOperations.ts` 登记建档操作（输入校验、横幅文案、处理页），`AppContext` 加 `pendingCommands` 与 `pendingSpecs`，`createApplication.ts` 装配 store，`App.vue` 在内容区顶部挂横幅（操作自己的处理页按登记表里的路径判断、不重复显示）；`styles.css` 加 `.field*`、`.form*`、`.result-block`、`.notice*`、`.dialog*`、`.btn-danger`、`.input[readonly]` 与 `--shadow-float`，原 `.field-error` 改名 `.field__error`（`MemberListFilters.vue` 同步）。
- **页面行为**：前端校验不通过不发请求，改动字段后该字段的错误说明消失；提交时先生成请求编号写进存储再 `POST /api/members`，写失败提示恢复浏览器存储且不发请求；成功进结果面板（会员卡、「查看详情」、「继续建档」）并让列表缓存失效；422 按 `fields` 行内显示、其余在表单顶部，都清记录并保留输入；结果未知（网络、5xx、`action=verify`）时自动 `GET /api/members/by-request/{requestId}`：200 进结果面板，404 停在待核实面板（输入冻结、「按原内容重试」用同一编号与请求体），409 提示重新提交；401 与 503 `exit` 记录保留交给全局处理；进入页面时接管本账号已有记录并自动查询一次；表单有内容时离开先弹确认。
- **测试**：Vitest 新增 `pending-commands` 15 项、`requests` 9 项、`member-validation` 4 项、`form-components` 9 项、`member-create-page` 14 项，`api` / `members-api` / `application` 各补 2 / 2 / 1 项；Playwright 新增 `member-create.spec.ts` 8 项与 `design-system.spec.ts` 建档页布局 1 项。
- **负责人复审**（rebase 到 `feat/frontend-member-detail` 的 `39ad15d` 之后）：外壳判断「建档页不显示横幅」改为 `app/pendingOperations.ts` 的 `isPendingHandler(path)`，不再直接依赖会员领域的路径常量；进入页面时只接管 `create_member` 的记录；`send` / `verify` 遇到非 `ApiError` 的异常不再卡在「正在…」，补 1 项单元测试。
- **合并前 rebase**（详情页分支挪到 dev 之后，rebase 到 `d6e4c1b`）：代码无冲突；dev 新增的外壳抽屉用例要挂载 `App`，`shell.test.ts` 的应用上下文替身补 `pendingCommands`（恒为空的存储替身）；三份文档的冲突按两边内容合并，测试计数改为 rebase 后的实测。PR #26 合并后再 rebase 到 dev 的 `53e9781`：代码无冲突，前端架构分册第 8 节、`frontend/README.md` 与 `frontend/tests/README.md` 三处冲突按两边内容合并，计数改为 163 / 43。
- **PR #30 审计修正**：外壳横幅按路由记录判断处理页（带尾斜杠的地址不再叠加横幅）；建档页卸载后请求才成功时不清除待核实记录，避免刷新后重复建档；`POST` 与核实的 2xx 响应体先过 `isMemberView` 再进成功态；读回的冻结输入必须原样通过规范化；设计系统测试里待核实提示条的对比度对着自己的背景量。补单测 5 项；Vitest 168 项、`npm run build`、Edge Playwright 43 项通过，细节见测试笔记同日条目。
- **文档**：前端架构分册补建档页段落与测试计数；`frontend/README.md`、`frontend/tests/README.md`、`frontend/src/features/README.md` 与功能清单 FE-MEM-01 / 02 同步。
- **遗留问题**：真实联调（真实后端加数据库）待执行；记录只存 `sessionStorage`，标签页关闭即丢失；定案 5.12 的文字（标签 → 输入 → 提示或错误）与原型截图（帮助在输入框上方）不一致，按截图实现，待用户确认；结果面板脚注「办理销售：相关功能未实现」随 FE-CARD-02 实现后换成入口。

### [2026-11-30] 会员详情页（FE-MEM-04）

- **变更内容**：新增 `frontend/src/features/members/pages/MemberDetailPage.vue`，`/front/members/:memberId` 与会员的 `/profile` 两条路由声明挂上同一页面；`api.ts` 的 `getMember` 接受取消信号；`styles.css` 新增 `.member-card`、`.detail-grid`、`.kv`、`.section-title`、`.related` 与返回链接 `.back`。
- **页面行为**：编号经 `isEntityId` 校验，不合法不发请求；后端对档案不存在与越权统一返回 404，页面合并为“没有找到这名会员”并按角色给返回入口；「修改资料」只对前台与管理员显示；「关联业务」八行只列名称，目标页面实现前不做成链接。
- **测试**：`member-detail-page.test.ts` 10 项、`member-detail.spec.ts` 6 项、`design-system.spec.ts` 详情布局 1 项；`shell.spec.ts` 的“我的资料”用例补上详情接口拦截。
- **遗留问题**：页内“返回会员列表”回各自的列表首页，不还原来时的筛选条件（浏览器后退能保留，筛选在地址栏）；会员在 `/profile` 看到同一组“关联业务”名称；条码纹是 90° 条纹而非 45° 跑道斜线；真实联调待执行。
- **PR #26 审计修正**：已有资料后后台刷新失败时保留会员卡与键值，只在上方显示“会员资料刷新失败”与重试（原来整块换成错误页）；刷新时改回 404 仍按“没有找到这名会员”处理；单元与浏览器测试固定在 UTC+8 时区运行（Vitest `test.env.TZ`、Playwright `timezoneId`），日期断言不随运行机器的时区变化。

### [2026-11-30] 处理 PR #25 第二轮审计意见（桌面断点、表头无障碍、筛选草稿、记分牌与越界守卫）

- **变更内容**：外壳：抽屉打开期间窗口进入桌面布局（≥1024px）时收起抽屉，主区不再 `inert`（监听 `matchMedia` 断点变化，卸载时移除监听）。会员列表页：「清除筛选」先清掉输入框里未提交的关键词与编号再通知父级；记分牌的总数与页码在翻页、改条件的占位期间显示骨架条，不拿上一查询的总数和新的筛选摘要并排（已有结果后的后台刷新仍保留）；页码越界守卫改为立即执行一次，挂载时直接命中另一条会员路由缓存的空页也会回到第 1 页。样式：窄屏卡片式表格的表头改为视觉隐藏（不再 `display: none`），读屏软件仍按列名读值。文档同步 `frontend.md`、`frontend/README.md`、`frontend/tests/README.md`。
- **原因**：PR #25 rebase 后 CodeRabbit 的 5 条意见，逐条核对都成立：放大窗口后主区一直 `inert`；`display: none` 让表头离开无障碍树，而单元格没有 `aria-label`；只按状态筛选时 props 不变、`watch` 不触发；`keepPreviousData` 的旧总数与新筛选并排；两条路由共用查询缓存时挂载即命中空页、`watch` 不触发。
- **验证**：Vitest 97 项、Edge Playwright 27 项、`npm run build` 通过；每处修正都做了变异核对，细节见测试笔记同日条目。
- **遗留问题**：窄屏卡片式布局里可见用户仍看不到列名（表头只对读屏软件保留），是否改为按单元格显示列名待设计确认。

### [2026-11-30] 处理 PR #25 审计意见（外壳无障碍与会员列表页状态）

- **变更内容**：外壳：窄屏抽屉打开期间内容区带 `inert`，Tab 与 Shift+Tab 在抽屉链接之间循环，Esc 关闭后焦点回到菜单按钮；状态路由（无权访问、服务暂时不可用、页面不存在）补 `meta.title`，未登录没有外壳时内容区渲染只给读屏软件的 `h1`；「跳转到内容」的落点 `#main-content` 改为 2px 焦点环画在内侧。会员列表页：区分「当前查询已有完整结果」与「占位数据」——已有结果后的后台刷新失败保留表格与分页、只在上方补错误与重试，占位期间不显示空状态，页码越界守卫只监听 `data` 并只对完整结果改写地址栏。文档同步 `frontend.md`、`frontend/README.md`、`frontend/tests/README.md`，`docs/README.md` 的状态句改为「会员路由已接入 Web，CLI 入口待接入」。
- **原因**：PR #25 的审计意见指出抽屉打开时键盘能走到背景控件、跳转落点没有焦点环、状态页没有 `h1`，以及列表页在后台刷新失败或占位数据期间把表格换成错误态 / 空状态、并在加载前改写地址栏；逐条核对都成立。
- **验证**：Vitest 93 项、Edge Playwright 26 项、`npm run build` 通过，细节见测试笔记同日条目。
- **遗留问题**：列表页的真实联调待执行；`inert` 属性在 Chrome 102、Firefox 112、Safari 15.5 之前的版本不受支持，那些旧浏览器里背景只被 Tab 循环挡住，可访问性树仍可达，没有为它们做退化处理。

### [2026-11-30] 前端设计系统、外壳与会员列表页重做（FE-SYS-01、FE-SYS-02、FE-MEM-02）

- **变更内容**：按设计定案（方向 A「运动表现 / 记分牌」）重写 `frontend/src/app/styles.css`：设计令牌（颜色、字体、字号、间距、圆角、固定尺寸，浅 / 深两套）与外壳、筛选条、表格与号牌、状态徽章、分页条、状态块的样式类。外壳拆出 `TopBar.vue`（页标题 `h1`、角色、账号、退出登录）与 `AppSidebar.vue`（炭黑导航轨、按角色分组、当前项指示条），`App.vue` 只做布局与抽屉开关（≤1023px 侧栏收进抽屉，收起时 `visibility: hidden` 让链接离开 Tab 序）。会员列表页加记分牌条（`Scoreboard.vue`：总数、页码、每页条数、筛选摘要，加载期显示骨架条），筛选条改为姓名搜索 + 会员编号 + 状态分段 + 按钮组，窄屏纵向堆叠、表格行变卡片；`StatusTag.vue` 替换为共享 `StatusBadge.vue`（`onDark` 时为青柠挂牌）；「正在更新…」从 `.sheet` 内移到外层 `.table-block`（`.sheet` 为了圆角裁切溢出，原来把它裁掉）。数字字体随包：`@fontsource/barlow-condensed@5.3.0` 的 latin-600 / latin-700，`main.ts` 两行导入。
- **原因**：用户要求视觉重新做成契合健身房主题、可识别、且可扫描性与可用性不降；外壳与列表页是前台和管理员登录后看到的第一屏，先把它们和公共组件定下来，详情 / 建档 / 修改三页与后续列表页直接复用样式类。
- **遗留问题**：深色主题只通过 `<html data-theme="dark">` 生效，切换界面与记住偏好未做；列表仍只用模拟响应验证，真实联调（真实后端加数据库）待执行；设计文档、原型与截图在本地 `docs/design-drafts/`，入库与路径待定；方向 A 的最终确认、字体随包还是系统字体由用户决定；详情、建档、修改三页在后续 PR 按设计文档 5.9～5.12、5.14 节实现。

### [2026-11-30] 跨模块合并重复的辅助函数，菜单操作名全部引用枚举

- **变更内容**：六类只差名字、实现相同的私有辅助函数合并为共享实现，调用方改引用，业务行为不变（差异见下）。日志：`src/logic/auth_logic.py`、`recommendation_logic.py`、`notification_logic.py` 各有一份 `_log_success`，推荐用例层另有 `_log_failure`，并入日志模块 `src/logging/events.py`，命名 `log_success(operation, *, actor_id, result_id=None)` 与 `log_failure(operation, error)`；`review_logic.py` 与 `measurement_logic.py` 提交后内联的同形状 `log_event` 调用同样改引用，共五个用例层改引用。菜单：`src/ui/cli/menus.py` 评价、体测、报表菜单及子菜单的 17 个字面量操作名改引用 `Operation` 枚举（操作名枚举，值是「模块.动作」形式的固定字符串），枚举补 16 个成员（评价 2、体测 3、报表 11；`measurement.record` 原已有）。数据库层：`member_logic.py` 与 `attendance_logic.py` 的 `_is_duplicate_key` 并入 `src/db/support.py`，改名 `is_duplicate_key`，`review_repo.py` 与 `recommendation_repo.py` 两处内联的 1062 判断改引用它；体测、通知、消课三个仓储的私有 `_utc`/`_stored` 改用同模块既有的 `from_db_utc`/`to_db_utc`。服务层：通知、体测、报表、推荐、认证五个服务的 `_positive_id` 与 `_MAX_ID` 并入新建的 `src/services/validation.py`（`require_positive_id(value, label="编号")`、`MAX_ID`），通知与体测服务逐行相同的 `_timestamp` 并为同模块的 `require_timestamp`。测试：`tests/unit/test_menu_operations.py` 重写为核对全部 12 个菜单构造函数在 4 个角色下的操作名，并新增按语法树（AST，Python 把源码解析成的树结构）核对写法的静态用例，覆盖 `src/ui/cli` 下全部源码（含 `app.py` 的登录菜单项），禁止给 `MenuItem` 改名，并把登记表与主菜单实际引用的构造函数对齐；`tests/unit/test_logging.py` 补两条用例钉住两个日志入口的级别与字段；新增 `tests/unit/test_validation.py`；认证服务、课程标签、推荐查询的测试补上编号提示文字断言；六个用例层测试文件里 20 处 `monkeypatch.setattr` 的目标改到 `src.logging.events`，`tests/integration/test_notifications.py` 的 `log_event` 替身目标同样改到 `src.logging.events`（断言不变）。合同 11.1 补 `log_success`/`log_failure` 的签名与说明。
- **原因**：通知条目与设计决策「成功日志在用例层提交后记录」都把 `_log_success`、`_utc/_stored`、`_positive_id/_timestamp` 的合并记为另开 PR；评价、体测、报表菜单的 17 个字面量与合同 11.1「`log_event` 接收固定操作名」的要求不一致。合并 `_stored` 前逐个调用点核对传入时刻的来源：`_stored` 对不带时区的值按本地时间换算，`to_db_utc` 对此抛 `ValueError`；写入时刻都经服务层 `_timestamp` 校验为带时区，或由 `datetime.now(timezone.utc)` 生成，没有不带时区的传入路径。
- **行为差异**：编号校验的提示文字统一为「{label}必须是有效的正整数」：通知由「编号必须是数据库范围内的正整数」、体测由「记录编号必须是有效的正整数」、报表由「编号必须为 BIGINT 范围内的正整数」变为「编号必须是有效的正整数」。校验范围（1 到 2^63−1，`bool` 不算整数）与异常类型 `InvalidInputError` 不变；其余路径没有差异，五个服务、三个仓储与两个用例层的既有单元测试在未改断言的情况下全部通过。
- **验证**：本地 `python -m src.cmd.test unit` 905 项通过（基线 870；新增 35 项为菜单用例 +8、`test_validation.py` +20、`test_logging.py` +2、认证服务 +3、课程标签 +2），95 项 MySQL 用例排除；`pytest tests/contracts tests/api -q` 64 项通过；变异核对见测试笔记同日条目。
- **遗留问题**：MySQL 用例未在本机运行（本机没有数据库），结果以专用测试环境为准。同类重复未纳入本次范围：`review_service.py` 的 `_validate_id`/`_MAX_ID`（提示文字与旧通知版相同）；`account_repo.py` 的 `_utc`、`payment_repo.py` 与 `report_repo.py` 的 `_utc_input`/`_utc_output`（接受字符串或 `None`，签名不同）；`cmd/db.py` 的重复判断（还匹配异常文本 duplicate）；`attendance_logic.py` 的 `_log_settlement`（接收 `Operation` 与 `Actor`，形状不同）。部分「断言不出现日志」的用例只依赖替身收集到的记录，替身失效时仍会通过（基线即如此），本次未收紧。

### [2026-11-30] 通知与标签推荐补操作名，已读标记记录成功日志

- **变更内容**：`Operation` 枚举新增 8 个操作名：`notification.list`、`notification.read`、`notification.read_all`、`course_tag.list`、`course_tag.add`、`course_tag.remove`、`recommendation.query`、`recommendation.refresh`。推荐服务与推荐用例层原有的日志调用（查询失败、标签添加与删除成功、快照刷新失败）改为引用枚举；CLI 通知菜单与推荐菜单的操作名同步改为枚举，CLI 记录失败与拒绝时用同一个名字。通知用例层补成功日志：`mark_read` 在事务提交成功后、仓储在本事务内实际写入了已读时刻时记录一次 `notification.read`（`result_id` 为通知编号）；`mark_all_read` 在实际更新数大于 0 时记录一次 `notification.read_all`。日志写入失败只向标准错误输出固定提示，不改变业务结果。
- **原因**：合同 11.1 要求 `log_event` 接收固定操作名记录成功、拒绝与失败，但通知与标签推荐此前没有操作名，CLI 用字面量记失败与拒绝，用例层成功路径不记。按用户决定补齐，另开 PR。
- **文档**：合同 `backend.md` 不列操作名，功能清单 LOG-02「业务操作日志」的验收要求与备注仍准确，均不改；测试笔记与设计决策各加一条；通知条目的遗留问题删去日志一项。
- **遗留问题**：评价、体测、报表菜单仍有 17 个字面量操作名（`review.get`、`review.list`、`measurement.get`、`measurement.list`、`measurement.compare`、`measurement.record`、`report.*` 11 个）未改为枚举引用，其中 `measurement.record` 枚举已有、菜单仍用字面量，其余待补枚举，另开 PR；`notification_logic.py` 与 `recommendation_logic.py` 各有一个 `_log_success`，跨模块合并另开 PR。

### [2026-11-30] 补齐 bookings 组合索引并去掉脚本冗余的唯一声明

- **变更内容**：`sql/001_initial_schema.sql` 在 `bookings` 建表段新增 `KEY ix_booking_member_status_session (member_id, status, session_id)`；`accounts.username`、`equipment.asset_code`、`reviews.booking_id` 三处 `MODIFY COLUMN` 去掉 `UNIQUE`，类型、排序规则、NOT NULL 和 COMMENT 不变。新增 `tests/contracts/test_sql_indexes.py`（静态核对脚本）与 `tests/integration/test_schema_indexes.py`（空库初始化后查 `information_schema.statistics`）；TEST-08 的结构比对用例 `tests/integration/test_database_init.py` 把该索引加进固定断言的索引列表。
- **原因**：后端合同 13.10 第 6 条与 15.2.7 要求 `bookings(member_id, status, session_id)` 索引，脚本缺失，也没有契约测试检查。三列的唯一性在 CREATE TABLE 的列定义里已内联 `UNIQUE`，`MODIFY COLUMN … UNIQUE` 是第二次声明，MySQL 会为它另建一个同列唯一索引（`<列名>_2`）；这是 TEST-08 在真实 MySQL 上初始化空库时实测发现的。
- **文档**：合同文本不变；权衡见设计决策 [2026-11-30]，验证记录见测试笔记 [2026-11-30]。
- **验证**：专用测试环境（labs，MySQL 8.4）全套 `all` 模式在提交 `4602aac` 上 617 项中 616 项通过、1 项失败（已知基线 `test_mysql_cli_reaches_login_and_exits`），报告 `20261129-142430-sqlfix-4602aac.log`；rebase 到合并 #21 之后的 dev 并并入结构比对断言后的提交 `3469a42` 上 918 项中 917 项通过、1 项失败（同一已知基线），用时 451 秒，报告 `20261129-225652-sqlfix-4-3469a42.log`。
- **遗留问题**：已按旧脚本初始化的数据库不会自动获得新索引，需重新初始化。

### [2026-11-30] 结构初始化一致性用例、运行指引与数据库命令提示统一

- **变更内容**：新增 `tests/integration/test_database_init.py`（TEST-08，13 项 MySQL 用例）：空库 `init` 后从 `information_schema` 核对 35 张表的列顺序、主键、索引、外键、CHECK 与 `sql/001_initial_schema.sql` 一致且版本为 4；重复 `init` 被拒且已有账号、会员行不变；删表、删版本记录或把版本改为 3、5 后 `check`、普通启动与 `seed` 给出同一提示且不修复；连不上 MySQL 时三个命令与启动都报告连接失败；`init` 中途失败（含驱动报告连接失效）与版本记录写入失败后列出已完成表与失败步骤，再次 `init` 提示改用全新数据库；`seed` 生成 4 个演示账号且第二次执行拒绝。解析脚本与比对索引的规则放在 `tests/support/schema_script.py`：脚本声明的索引逐个核对，未声明的索引必须与没有声明前缀索引的外键一一对应（列完全相同、非唯一），`MODIFY COLUMN … UNIQUE` 另建的 `<列名>_2` 只允许出现在脚本中有该语句的表上；`tests/unit/test_schema_script_rules.py` 用构造的索引结果固定这条规则。为按 `python -m` 形式启动子进程，`tests/support/cli.py` 抽出共用的进程启动与回收逻辑并新增 `run_module_process` 与 `run_module` fixture，`tests/unit/test_cli_process_cleanup.py` 补 7 项用例。fix(db)：`check`、启动与 `seed` 共用连接层的 `read_schema_version` 和一套提示（缺表、缺版本记录时提示改用全新数据库；版本高于或低于 4 用同一句），`seed` 先检查连接，`init` 在版本记录写入失败时按步骤措辞；单元测试补齐各分支（见设计决策同日条目）。按 TEST-07 在新建虚拟环境中实际执行安装、`--help`、缺配置启动和默认测试，把 `docs/README.md`「安装与测试命令」改写为带前提、目录、预期结果和常见失败的运行指引；根 README 的数据库命令段落改为链接到该节，`tests/README.md` 的用例目录表补上结构初始化与演示数据。
- **原因**：功能清单 TEST-07、TEST-08 要求记录脚本、结构检查和独立 MySQL 测试库的实际结果，原运行文档把数据库命令标为“待验证”；SYS-03、SYS-04 要求缺表或版本不符时给出明确结果、连接失败不给出伪成功，而原提示彼此不一致且有一条照做无法恢复。
- **审计后修正**：按 CodeRabbit 对 PR #21 的两条意见修正。`read_schema_version` 原先只要没有 `schema_versions` 表就提示「数据库未初始化，请先运行 init」，但库里有部分表（init 中途失败留下的）时 init 会拒绝非空库，用户照提示做仍无法恢复；改为只有空库才提示运行 init，已有表却缺版本表时提示换全新数据库。运行指引「安装与测试命令」的前提补上账号所需的数据库权限（`init` 要 `CREATE`、`ALTER`、`INDEX`、`INSERT`，`check` 只要 `SELECT`，`seed` 要 `INSERT`）。
- **遗留问题**：`seed` 在真实终端隐藏输入密码的过程只由替换输入函数的测试覆盖；以下两点待负责人决定——脚本中 `accounts`、`equipment`、`reviews` 三处 `MODIFY COLUMN … UNIQUE` 在 MySQL 上各多建一个同列唯一索引；后端合同 13.10 第 6 条与 15.2.7 要求的 `bookings` 上 `member_id`、`status`、`session_id` 组合索引在脚本中不存在，也没有契约测试检查。

### [2026-11-30] 课程标签与基础推荐落地（TAG-01～03、REC-02、REC-01）

- **变更内容**：推荐域三层从占位改为实现。仓储 `recommendation_repo.py` 提供标签增删查、快照输入读取（课程、行为、标签）、推荐查询所需的实时过滤读取（会员已预约、已签到、已完成或候补中的课程；每门课程最多 3 个有余量的 `scheduled` 课次）。服务 `recommendation_service.py` 提供标签三个用例、`load_snapshot_source`（去重取最高权重）和 `recommend_courses`（校验、权限、快照不可用降级、分层打分与理由）。新增 `recommendation_snapshot.py`：纯函数 `build_recommendation_snapshot` 计算整数共现矩阵 BᵀB、会员画像、热门统计和标签，`RecommendationSnapshotStore` 只同步快照引用与刷新请求。用例层 `recommendation_logic.py` 提供标签用例（提交后申请刷新）、`recommend_courses` 和系统入口 `refresh_snapshot`（独立 Session 读取、关闭后计算、一次替换；失败保留旧快照并记录脱敏日志）。CLI 菜单 12 新增「课程推荐」，会员、前台、管理员可用；管理员的标签查询、添加、删除顺延为 2～4。
- **原因**：合同 16.4～16.6 与 16.5 要求的标签维护、快照刷新和推荐查询此前都是占位方法，Worker 每 30 秒调用的 `refresh_snapshot` 没有真实入口。
- **文档**：功能清单 TAG-01、TAG-02、TAG-03、REC-01、REC-02 改为「待验收」并填写开发备注，JOB-01 备注改为推荐刷新 Logic 已实现、候补核对仍为占位；合同 `backend.md` 只更新 16.5 与 16.6 的实现状态说明（`refresh_snapshot` 与推荐仓储已实现，候补核对与通知、候补仓储仍为占位），合同规则不变；测试笔记与设计决策各加一条。
- **审计后修正**：按 CodeRabbit 对 PR #23 的意见，`format_recommended_course` 可约课次一行里的教练与场地名称改为经 `_text` 输出，名称中的终端控制字符显示为转义文本，与本模块其他自由文本字段一致；补 1 项单元用例。
- **遗留问题**：REC-03（SVD 向量）未做，快照中 `course_vectors` 与 `member_vectors` 为空映射；Web 路径未接入；CLI 的 `prompt_text` 把 q/Q 视为取消，无法输入字面量为 q 或 Q 的标签。

### [2026-11-30] 站内通知查询、已读与候补通知生成（NOTIFY-01～04）

- **变更内容**：实现 `NotificationRepository`（查询与更新都在 SQL 中带会员编号；标记已读用锁定当前读，单条只锁目标行，通知不存在或属于他人时返回 `None`，全部已读按通知编号升序锁未读行后一次写入已读时刻）、`NotificationService`（范围取自复核后的身份，非会员按角色拒绝；标记已读先锁会员再锁通知行，并把仓储的 `None` 转换为 `NotFoundError`；`create_waitlist_notification` 按课次快照生成固定标题正文并截断到列宽）、`NotificationLogic`（每个用例独立会话与事务，提交结果未知时附上通知编号），以及 CLI 会员菜单的「通知列表 / 单条已读 / 全部已读」三个入口和对应展示函数。新增 72 项单元用例（服务 42、用例层 14、CLI 16）与 11 项 MySQL 集成用例。
- **原因**：候补递补与关闭（WAI-04、WAI-05、COURSE-03）要在同一事务内写入通知，会员要查看本人通知并标记已读；此前这六个文件只有占位实现。独立审计后按分层合同 16.6 把「未找到抛 `NotFoundError`」改为仓储返回 `None`、服务转换。
- **文档**：后端合同 16.6 的 `mark_read` 返回类型改为 `NotificationView | None`，实现状态备注改为通知仓储已实现、SQL 失败由调用方 Logic 映射；16.2 正文补一句「正文中的开始时刻按门店时区生成」；功能清单 NOTIFY-01～03 改为「待验收」、NOTIFY-04 改为「开发中」并更新开发备注；测试笔记与设计决策各补一条。
- **后续修正**：按用户决定，候补通知正文的开始时刻改为按门店时区（配置项 `timezone_name`，`NotificationService` 构造函数新增同名的关键字参数，`src/app.py` 装配时传入）生成、不再带 `UTC` 后缀；补 5 项单元用例（跨日期边界、夏令时换算、无效时区名在装配阶段失败），MySQL 用例的正文断言同步，单元用例累计 77 项（服务 47、用例层 14、CLI 16）。
- **审计后修正**：按 CodeRabbit 对 PR #22 的意见修正。已读时刻不早于通知的创建时刻：通知由另一台机器上的事务写入，对方时钟超前时读取方的当前时刻可能早于 `created_at`，`mark_read` 会被 `ck_notifications_read_time` 拒绝直到时钟追上，`mark_all_read` 则整批失败。单条标记在仓储取传入时刻与 `created_at` 的较晚者写入；全部已读在 UPDATE 里逐行比较（`CASE WHEN created_at > :read_at THEN created_at ELSE :read_at END`，单测用的 SQLite 也支持）。合同 16.2.1 补一句规则，代码块不变；单元 +2、MySQL +1。增量审计指出 `mark_all_read` 的 docstring 仍写「同一已读时刻」，已改为逐行取较晚者。
- **遗留问题**：Web API（`GET /api/notifications` 等）未接入；候补业务尚未调用 `create_waitlist_notification`，调用时注意该方法在服务内按 members → course_sessions 的顺序做锁定读，候补 Logic 须已持有这两把锁或按同一顺序取锁（WAI-04、WAI-05、COURSE-03）；`_utc/_stored`、`_positive_id/_timestamp` 与体测服务重复，跨模块合并另开 PR。

### [2026-11-30] 实现消课与缺席处理

- **变更内容**：`AttendanceService` 新增 `complete`（消课）与 `mark_no_show`（缺席处理），`AttendanceLogic` 新增同名入口并在预约编号唯一约束冲突时回滚、换新事务核实；按合同 12.5.8 在 `LessonPackageRepository` 实现 `lock`、`consume_reserved_one`、`release_one`（条件更新，不提交），`ConsumptionRepository` 只含 `get_by_booking` 与 `create`；CLI 签到菜单对教练与管理员增加「办理消课」「标记缺席」，新增 `format_consumption` 展示消课记录。原 `_lock_booking` 拆成 `_lock_scope` 与 `_lock_booking_row`，签到、更正与结算共用同一套范围校验和锁顺序。
- **原因**：ATT-02、ATT-03 是「购买 → 约课 → 签到 → 消课 → 评价」链路的最后一环，评价（REVIEW-01）与课次出勤统计依赖预约进入 completed / no_show 终态。
- **文档**：功能清单 ATT-02、ATT-03 改为待验收；测试笔记与设计决策各加条目。
- **审计后修正**：按 CodeRabbit 对 PR #20 的两条意见修正。课包仓储余额方法的回读改为锁定读：REPEATABLE READ 下普通读取沿用事务先前一致性读的快照（服务定位课包编号的普通读取更早），条件更新未命中时会返回旧值，服务无法对照锁定值复核；调用方已持有该行锁，再取一次不等待。`_with_current_seats` 对非 scheduled 课次的余量按 0 返回，与 `SessionRepository.get` 一致，影响「预约已缺席、课次随后关闭」时重复请求返回的 View。
- **遗留问题**：`LessonPackageRepository` 的 `create`、`get`、`list`、`reserve_one`、`set_status` 仍是占位，PKG-04 实现其余方法时沿用已落地的三个方法；CLI 确认前无法显示课次信息（缺查询入口）；成功日志按 11.1 惯例记录，合同 13.4.4/13.4.5 未明文规定；与 PKG-05、REPORT-04/05 的联调待对方交付。

### [2026-11-28] PR #15 审计发现修正

- **变更内容**：修正 `relink_coach` 的校验顺序（先查档案存在，再对“提交相同关联”返回当前结果，最后才拒绝停用档案；原先停用判断在幂等判断之前，对已停用教练的重复提交会误报失败）；登录时账号不存在也执行一次同参数的 Argon2 校验使两条分支响应时间一致，占位哈希在 `AuthService` 构造时预热、请求内只校验（评审指出惰性生成会让进程内第一个请求多一次哈希运算）；`login`、`create_account` 的 docstring 补齐 `ResourceError`。补 24 项单元用例覆盖登录各拒绝分支的等时性、档案关联角色匹配、移交幂等、日志失败不影响主流程、日志快照权限、日志写入失败返回值、轮转与备份读取、日志命令退出码、翻页沿用同一快照、输入校验与记录不存在分支；原翻页用例改为两次翻页都断言沿用同一快照。
- **原因**：PR #15 合并后按审计技能派子代理做变异测试（95 个变异），8 处“错误实现仍能通过”全部对应真实缺口；`relink_coach` 顺序是唯一被测试缺口掩盖的真实缺陷。审计中发现的文档漂移一并修正。
- **文档**：后端合同 5.4 补 `app.start`/`app.exit` 记录时机，11.1 补 `app.log.lock` 锁文件与轮转规则，12.5 新增 `AccountRepository` 小节（原 12.5.3 起各节顺延，`OperationRepository` 现为 12.5.13）；架构总览、功能清单与测试笔记把账号与日志的 MySQL 验证环境改记为专用测试环境（labs），回填 PR #15 变基后的 CI 与 labs 结果；参与指引补 `logs/` 目录说明。
- **遗留问题**：登录限流、`ACCOUNT_UPDATE`/`LOGOUT` 两个未接线的操作枚举、`lock_active_admins` 锁定全部启用管理员（账号量小时可接受）留待后续决定；Web 路径的结构化错误日志与日志查询路由仍待 Web/API 负责人接入。

### [2026-11-28] 会员列表页与应用外壳（FE-MEM-02、API-03 会员路由）

- **后端路由**：新增 `src/web/routers/members.py`，把会员 Logic 接到 `/api/members` 路由族（列表、建档、按请求编号核实、详情、修改），在应用工厂注册；`src/web/schemas.py` 增加 `PageResponse[T]`、`MemberCreateRequest`、`MemberUpdateRequest`、`MemberResponse`（camelCase 别名、`BusinessId` 编号、`to_utc` 输出 `…Z`）。Logic、Service、Repository 未改动。
- **应用外壳**：按会员页面设计定案（设计稿存于本地 `docs/design-drafts/`，未入库）重做 `App.vue`、`styles.css`（设计 token 与样式类）、`navigation.ts`（按角色分组、`roleHome`、`navigationFor`）和共享组件（`AppSidebar`、`NotImplementedState`、`PaginationBar`，`EmptyState` 加动作插槽、`ErrorState` 加 `retryLabel`）；未实现页面统一显示“相关功能未实现”，管理员首页先指 `/admin/members`。
- **会员列表页**：`features/members/` 新增 `api.ts`（`listMembers`、`getMember`，`provide/inject` 装配）、`listQuery.ts`（地址栏 query 与接口参数互转）、筛选条、表格、分页条和 `MemberListPage.vue`；`routes.ts` 补 `/front/members/new`、`/front/members/:memberId`、`/front/members/:memberId/edit` 三条声明（页面随后续功能实现）。
- **原因**：会员列表是前台和管理员登录后的首页，也是建档、详情、修改资料的入口；外壳先落地，后续页面直接复用样式类与状态组件。
- **遗留问题**：列表只用模拟响应验证，真实联调待认证 Logic 完成；跨页待核实横幅与待核实记录存储随 FE-MEM-01 实现；`keyword` 的服务端长度上限、门店时区的前端配置来源、路径参数 422 字段名（`member_id`）待合同确认。

### [2026-11-28] 合并 origin/dev 并回归

- **变更内容**：把 `origin/dev`（`c23d81b`）合入 `feat/auth-log`。冲突只涉及开发日志、测试笔记和功能清单三个文档；按「两侧条目都保留、功能清单按行取」处理，AUTH/LOG 保留「待验收」，MEM-01～03 采用主干的「开发中」。合并后重跑非数据库与 MySQL 套件，回填架构总览和功能清单的验证结果。
- **原因**：分支落后主干 10 个提交；二轮修正的测试结果是在合并前取得的，合并带入会员与审计遗留用例后需要重新确认。
- **遗留问题**：PR 描述已更新，提交已推送并经 PR #15 合入 `dev`；Web 路径的结构化错误日志与日志查询路由仍待 Web/API 负责人接入。

### [2026-11-27] PR #15 二轮意见修正

- **变更内容**：修正并发停用、锁定范围和移交回滚用例的断言；生命周期事件用例在 `worker.start` 内检查事件顺序并断言失败级别为 `ERROR`；补首次教练关联、日志快照直接调用、写操作日志名和 MySQL 关键字查询用例；登录在锁定档案行后复核关联行。
- **原因**：并发停用断言把 `sorted` 的下标写反，行为正确时必然失败；锁定范围与移交回滚的断言可被其他语句或错误原因满足；登录事务的读视图早于账号行锁，档案移交后可能返回旧编号。
- **遗留问题**：MySQL 用例已在本机专用测试库运行（5 项账号用例通过；全量 22 项通过、1 项已知失败）；提交历史已整理为原子提交，PR 描述已更新。

### [2026-11-27] AUTH/LOG 合并与 PR #15 复审修正

- 按 `review.md` 处理 PR #15：删除与本功能无关的 `ai/` 忽略项和越界的 `docs/对接问题清单.md`；启动成功事件移到资源与 CLI 装配完成之后，启动失败先记 `failed` 再抛出；退出事件按数据库资源释放结果记录。
- 关联归属查询改为普通读，避免两个管理员为不同会员并发关联时因间隙锁与插入意向锁互相等待；`lock_profile_links` 改为先读关联编号、再按主键锁定档案，空关联表不再产生间隙锁。
- CLI 菜单拆分为「停用账号」和「恢复账号」，分别登记 `account.deactivate` 与 `account.activate`；日志查询的输入收集合并到 `src/ui/cli/log_prompts.py`，操作名和请求编号在输入处校验长度。
- 修复日志快照的 U+2028 拆行和极端时间戳溢出；重复关联已停用教练返回当前结果；档案移交后的旧身份在详情和管理操作中统一抛 `AuthenticationError`。
- 补充账号、用例层事务、日志输入校验、生命周期事件、CLI 交互和 MySQL 两会话用例。非 MySQL 套件 380 项通过、22 项 MySQL 用例排除；本机没有可用 MySQL 8.4，新增的并发与回滚用例待专用测试库运行。

### [2026-11-27] 清理审计遗留项

- **到课更正的日志失败提示**：`AttendanceLogic._log_correction` 在 `log_event` 抛出非占位异常时改为调用 `report_log_failure`，输出固定提示（操作名与异常类型），不再自行打印“操作日志记录失败”；与评价、体测的用例层一致。占位期（`NotImplementedError`）和写入返回失败时输出结构化更正记录的行为不变，合同 13.4.3 补充异常分支的说明。
- **MySQL 完整性错误的类别**：会员域审计确认“建档重试只认唯一键重复”依赖驱动对错误码的归类，当时只依据驱动错误码表。新增 `tests/integration/test_db_error_mapping.py`，在真实 MySQL 上固定唯一键重复（1062）与外键失败（1452）为 `IntegrityError`、CHECK 违反（3819）不是 `IntegrityError`。
- **保留未动**：分页页码上界与会员无档案守卫按评审意见不改；1062 判定三处里 `cmd/db.py` 的一处是演示数据的冲突识别，另带字符串匹配，与仓储写法语义不同，仍等出现第四处同形写法再抽公共模块；`log_event` 实装后的 `except Exception` 收窄、CLI 与 Web 入口接入时的联系方式脱敏随对应交付处理。
- 两项在独立分支上进行，不并入会员域审计分支。

### [2026-11-20] 评价分支合入签到

- 将包含签到与到场更正的 `origin/dev`（`c0719d9`）合入 `feat/reviews`，复用签到侧的预约行锁及详情、锁目标查询、状态更新和余量统计方法。
- 合并回归覆盖签到 CLI 的脱敏错误日志及菜单动作。签到和到场更正继续使用原有的错误处理。

### [2026-11-20] PR #13 复核与 MySQL 用例迁移

- 核对创建评价的死锁重试范围、测试命令格式及仓储会话职责。服务测试用真实身份复核逻辑验证停用账号，并检查三个评价入口使用复核后的身份。
- 评价、体测和统一异常处理共用日志失败提示。提示只含操作名和异常类型，标准错误流不可写时仍返回原业务结果或异常处理结果。
- 评价持久化、分页、行锁、回滚和并发提交使用专用 MySQL 测试库。单元测试使用替身验证服务校验、用例重试和 CLI 交互。

### [2026-11-17] 处理 PR #13 课程评价评审意见

- 将死锁重试合同限定在创建评价路径。评价提交后，日志异常通过标准错误流报告操作名和异常类型，业务仍返回已提交的评价。
- 使用真实身份复核服务验证停用账号的评价提交、详情和列表入口。恢复评价仓储的会话职责说明，修复测试笔记的命令格式。

### [2026-11-17] 修正 PR #12 的签到与到场更正

- 范围外教练和不存在的预约使用同一提示。课次仍开放时，已签到预约在课后重试会保留原时刻。签到与更正持有课次锁时重新统计余量。
- CLI 为失败操作记录操作名和异常类型。更正提交后检查日志写入结果，失败时输出脱敏审计事件。

### [2026-11-08] 课程评价提交与查询（REVIEW-01、REVIEW-02）

- 从已核对的远端 `dev`（`771aff7`）建立独立的 `feat/reviews` 工作树，使用预置的已完成预约实现会员评价、授权详情和分页。
- CLI 支持确认提交、查看详情和翻页。为评价的重复提交和记录缺失接入共享异常转换，使用已有错误合同输出提示并返回菜单。
- 真实登录、日志初始化与写入、消课到评价的完整流程，以及专用 MySQL 验证待联调。

### [2026-11-08] 实现普通签到与到场更正

- 在 `feat/attendance` 上实现 ATT-01、ATT-04。签到和更正复核账号及预约归属，依次锁定会员、课次和预约，使用锁后的 UTC 时刻判断操作时间。
- CLI 使用预约编号办理签到和更正。教练和管理员可在结算前课后补签或取消签到，实际更正提交后输出审计记录。
- 待联调项包括教练学员名单、真实登录、日志文件及专用 MySQL 上的结算竞争验证。

### [2026-10-23] 同步代理协作规范与提交工作流程

- **协作规范**：同步多入口分层、Worker 生命周期及功能清单的模块排序约定；补远程同步、范围确认、实现验证、代码审计、文档核对和每轮 1～3 个原子提交的流程，并在参与指引与项目规范中引用。
- **环境状态**：记录项目发起人正在搭建 VPS 测试环境，当前验证以本地实际结果为准；专用环境就绪后继续执行 MySQL 集成、并发与完整流程验证。
- **审核流程**：合入 `dev` 从特性分支提出 PR 并由组员审核；过大的 PR 按依赖尝试 Stack PR，说明基础分支与合并顺序。
- **提交范围**：协作说明、参与指引、项目规范与功能清单排序形成独立 docs 提交；报表修复及其合同、测试记录组成对应业务变更。重写已推送分支历史使用 `--force-with-lease`。

### [2026-10-23] 审查 PR #9 并修正报表时间与身份异常合同

- **调查范围**：对照合并前 `25a544b` 与 PR #9 的 `9b363d5`，核对架构正文、服务及仓储注释、调用方、测试和 SQL。导出批次及体测范围参数支持原有需求；统计时刻的生成位置在原文档与骨架中已有冲突，本轮统一由服务生成并显式传给仓储。
- **代码修正**：报表时间窗口使用 UTC 判断先后；身份复核把数据库异常转换为安全的 `StorageError`；权益导出统一调用当前统计流程，清理无效时间参数；课次列表及导出通过必填 `as_of` 参数计算到课率，一次导出各批次共用同一时刻。删除空作业文件。
- **文档与清单**：同步后端方法签名与统计时刻合同；功能清单按模块归组、模块内按 ID 自然顺序排列，223 条记录的字段和依赖保持一致；审查评论按既有格式保存在本地 `tmp/pr9-comment-mingjin.md`。
- **验证结果**：针对性回归 182 项通过；合同、单元和 API 回归 279 项通过、7 项 MySQL 用例排除。新增 6 项覆盖夏令时回拨、跨批次统一统计时刻及身份复核故障。真实 MySQL、登录与统一错误处理依赖的完整联调仍待完成。

### [2026-10-21] 迁移 Mingjin LI 的体测、收款与报表实现

- **同步与迁移**：在 `feat/my-code-final` 合并重构后的 `origin/dev`（`25a544b`）。远程 HTTPS fetch 遇连接重置后，从已成功 fetch 的桌面副本同步同一远程引用。删除 `src/` 根下旧的五份仓储与服务文件，实现 `src/db/`、`src/services/`、`src/logic/` 与 CLI 中对应的九个核心文件，并注册菜单。
- **体测**：实现录入、详情、历史分页及两次对比；权限按当前身份及历史预约的 `created_at` 截止在 SQL 中统一过滤。补会员锁、当前有效授课关系检查；录入成功后发送只含记录编号的日志事件，日志持久化仍依赖公共日志模块。
- **收款与报表**：付款引用销售订单并复用调用方事务；实现流水查询、实收分类、权益分类与余额、课次到课率和教练统计。五类 CSV 使用 UTF-8 BOM、文本公式转义和固定列；明细每批 500 行、最多 10,000 行，使用同一读取事务和主键游标。
- **依赖与验证**：实现这些入口所需的 `AuthService.verify_actor` 与账号、档案锁定读取。统一入口通过 273 项测试、排除 7 项 MySQL 用例；本轮新增的 6 项 MySQL 用例覆盖体测授权、锁、收款回滚、唯一收款和导出快照，待专用测试库执行。登录、销售事务编排与日志持久化按对应负责人的模块继续联调。

### [2026-10-20] 核对完整架构、补齐骨架并统一参与导航

- **核对顺序**：先检查后端新增候补、通知、推荐和任务设计的覆盖与可实施性，再检查前端权限入口、请求恢复和部署合同；随后按架构逐项审查代码，最后使用 `doc-audit` 与 `doc-writing` 同步文档。跨模块审计分为后端领域、基础设施和前端，主流程汇总修正与验证。
- **后端修正**：补内部递补预约、课次预约关闭、通知创建、候补互斥与统一操作时刻合同；建立三个新增仓储和存储模型。补 `consumption_records` 保存唯一消课结果及操作者，v4 初始结构共 35 表；补齐销售来源和规则版本复合外键。健身房卡详情与列表统一返回包含类型子表的聚合，以组装固定 View 并批量读取；数据库连接层补缺表检查回归覆盖。推荐输入、计算和共享快照分离，CLI 与 Web 默认启动 Worker。
- **前端修正**：会员增加本人资料与订单入口，架构补会员和前台签到及结束课次动作。HTTP 业务编号统一十进制字符串，避免大整数精度损失；修复旧账号退出请求迟到后清空新身份的问题。
- **文档与分工**：总览恢复按负责人、功能 ID、领域章节和代码入口查任务的导航；后端分册补会员建档的查阅步骤。功能清单保留 223 项和原分工，修正场地位置、教练电话及验收文字。更新前后端 README、项目规范、技能说明和测试记录，清除正式文档对本地草稿的依赖；`docs/design-drafts/` 保留本地并忽略。会议记录补充导师 YiNing Hua 关于项目竞争力的反馈，以及增加候补、通知和浏览器前端的决定；会议日期与到场成员待补。
- **验证与状态**：后端 93 项通过，1 项 MySQL 专用用例排除；后端架构合同 9 项通过。前端 56 项单元测试、5 项 Edge 模拟浏览器测试与生产构建通过。24 份 Markdown 的 173 处本地文件及标题引用通过；Python 语法与差异空白检查通过。真实 MySQL 建表、事务并发、认证 Logic 和业务页面仍按功能清单推进，候补历史重入及空位分配继续待确认。

### [2026-10-20] 建立浏览器与分类测试骨架，整理公共工具职责

- **前端骨架**：在 `frontend/` 建立 Vue 3、TypeScript、Vite 应用装配；接入角色路由、登录及身份恢复、公共 HTTP 客户端、统一错误状态和业务占位页。浏览器单元测试覆盖 API、身份、路由与页面状态，Playwright 提供浏览器冒烟入口。后端 API Logic 尚为占位，业务页显示待实现状态。
- **后端测试**：把测试按 contracts、unit、api、integration 和 support 分类，保留原有 CLI、配置、资源清理、Worker 与 API 测试；MySQL 用例要求统一测试入口和专用 `_test` 数据库。
- **公共工具**：将密码实现移至 `src/security/passwords.py`；将日志拆分到 `src/logging/` 的事件、生命周期与快照模块，并保留包级公开名称。
- **浏览器测试**：生产构建通过，Vitest 33 项通过，Edge 浏览器冒烟 5 项通过；依赖安全检查报告 0 项漏洞。身份恢复遇到服务错误时保留服务不可用页面，API 地址为空时回退至 `/api`。
- **验证与修正**：安装完整 Python 运行及测试依赖后，发现 JWT 把允许为空的档案声明当成非空必填值，导致合法会员身份返回 401。修复为要求档案声明存在并按角色校验其值；API 测试扩展至四角色及缺字段场景。最终回归结果见测试笔记。
- **状态**：浏览器登录调用真实 API 适配，但后端认证 Logic 与业务 Logic 仍为占位，业务页显示待实现状态。MySQL 和领域端到端流程仍待验证。

### [2026-10-20] 按功能分组整理 Python 依赖

- **变更内容**：参考组员 [个人项目](https://github.com/ZnLuAr/ZincNya_bot) 的组织方式，将依赖迁入 `requirements/` 目录：`core.txt` 保存默认 CLI 与数据库依赖，`web.txt` 保存 Web API 运行依赖，`dev.txt` 保存开发测试工具，`all.txt` 汇总全部运行依赖。
- **同步内容**：更新 README、文档索引、后端架构、架构调整计划、测试入口提示和 Web 包说明，安装命令统一使用新的路径。
- **验证结果**：已检查仓库内对旧根目录 requirements 文件的引用；将运行测试和语法检查作为后续依赖安装后的回归项目。

### [2026-10-19] 接入 Web 登录 API 与周期 Worker 骨架

- **代码变更**：新增 FastAPI 应用工厂、登录/身份/退出路由和 JWT 校验；API 生命周期负责创建并关闭 App 与 Worker。新增单线程周期调度器，支持周期执行、单任务异常隔离和超时停止。扩展 Web 配置，Web 相关依赖放入独立 requirements 文件，默认 CLI 不加载 Web 库。
- **分层接线**：新增候补、通知、推荐领域服务占位和对应 Logic 入口；CLI/TUI 及 App 装配调整为通过 Logic 调用。相关业务方法仍为 `NotImplementedError` 占位。
- **文档同步**：更新总架构、后端合同、前端合同、功能清单及开发和设计记录；API-01、API-02、JOB-01 标记为开发中。API 目前只接入认证路由，领域 API 和后台业务任务仍待实现。
- **验证结果**：`python -B -X utf8 -m src.cmd.test unit` 为 62 项通过、1 项跳过、1 项排除；`python -B -X utf8 -m compileall -q main.py src tests` 通过。API 测试因当前环境缺少 FastAPI、PyJWT 与 HTTPX 被跳过。
- **验证限制**：未连接 MySQL，未执行真实 ASGI 服务、认证端到端、数据库生命周期或并发测试。直接运行 `pytest` 会触发 MySQL 专用 fixture；默认测试应使用统一测试入口。

### [2026-10-19] 按审计结果修正候补合同与骨架差异

- **审计发现**：后端分册与代码的公开 Logic/Service 签名及 v4 版本合同一致；审计指出 Logic 注解缺少类型导入、候补历史唯一约束提前决定未确认规则、系统递补没有完整 Service 合同，且部分生命周期段落表述为当前实现。
- **代码与文档修正**：移除候补表的会员与课次历史唯一约束，保留预约关联唯一约束；补齐五个 Logic 模块的类型导入和候补核对、锁定、转正、关闭 Service 占位方法。更新生命周期状态说明和源码内后端文档引用。
- **验证结果**：契约测试增加注解名称与候补唯一约束检查，9 项通过；默认单元测试入口 55 项通过，1 项 MySQL 专用用例排除；`compileall` 通过。真实 MySQL 建表、事务和并发仍待验证。
- **当前状态**：迁入计划 E 继续进行；Web API、Worker、TUI 与业务方法仍待实现。候补历史重新入队及普通预约与递补之间的空位顺序继续待确认。

### [2026-10-19] 同步 v4 数据库与完整 Logic 骨架

- **代码变更**：16 个 Service 的公开方法显式接收调用方 Session；新增 15 个 Logic 类与 `LogicBundle`，声明 119 个用户用例入口和 2 个系统入口。App 创建服务并装配 Logic 与 CLI，CLI 处理器改为接收 Logic。业务方法保持 `NotImplementedError` 占位。
- **数据库变更**：`sql/001_initial_schema.sql` 加入课程标签、站内通知和候补表，当前结构版本定为 4；初始化按 34 张表执行，`migrate` 只校验 v4。
- **类型与交互同步**：补充通知、候补、标签和推荐的公共类型；为通知和推荐建立 CLI 处理器骨架；格式化器改为读取当前 View 的字段，并维持联系方式脱敏。
- **当前状态**：v4 SQL、Logic 声明、Service Session 合同及 App/CLI 装配已进入源码。Web API 和周期 Worker 仍按迁入计划待接入；浏览器前端按前端分册由 Lvzhen ZHOU 实现。候补历史重入及空位分配规则保留待确认。
- **验证结果**：契约、资源清理和基础测试 39 项通过；统一单元测试入口 53 项通过、1 项 MySQL 专用用例排除；Python 语法检查通过。未连接 MySQL，未验证真实 DDL、并发或业务事务。

### [2026-10-19] 迁入完整分层架构并同步功能与说明文档

- **变更内容**：将后端详细合同拆入 `docs/architecture/backend.md`，增加 119 个用户 Logic 入口、2 个系统入口、Web API 和共享 Session 合同；新建前端分册，明确页面路由、角色入口、请求恢复和类型映射；将 `docs/architecture.md` 整理为系统总览。
- **功能清单**：更新为 223 项、12 列，包含后端业务 96 项、前端 98 项、工程 17 项、测试 9 项和扩展 3 项；保留原业务负责人与状态，增加前后端关联和依赖编号，并补齐教练与管理员的评价查询入口。
- **配套文档**：同步根 README、docs 索引、项目规范、架构迁入计划、专题设计索引及契约测试的文档路径和预约流程标题定位。候补历史重入与空位分配规则仍待确定。
- **当前状态**：本轮完成架构和说明文档迁入。源码仍是结构版本 3，Logic、Web API 和 v4 SQL 尚未实现；后续按迁入计划重写项目骨架。
- **验证结果**：CSV 221 行、12 列、ID 唯一；17 份项目 Markdown 的本地链接检查通过。契约测试运行 7 项，19 个断言失败集中在目标 Logic、新领域类型、请求操作名、Service Session 参数和 v4 SQL 尚未同步；4 项测试方法通过。未运行 MySQL 或业务测试。

### [2026-10-19] 细化功能清单组织与前端任务映射

- **变更内容**：在架构调整草稿中核对现有 100 项功能，保留可独立验收的业务粒度；将会员搜索、健身房卡状态筛选和收款筛选并入对应分页查询，拆分账号档案关联、课包作废、场地启停、到场更正和赠卡规则查询等独立操作；补充候补、通知、标签、推荐和后台任务的建议条目。
- **前端安排**：按业务操作建立前端功能表，覆盖会员、教练、前台、管理员及候补、通知、推荐等入口，全部由 Lvzhen ZHOU 负责，并为每项标出后端功能 ID 和 API 依赖。
- **文档安排**：确认 `src/db/` 与 `src/db/connection.py` 保持不变；架构采用 `docs/architecture.md` 总览、`docs/architecture/backend.md` 后端分册和 `docs/architecture/frontend.md` 前端分册的组织方式。正式清单与分册将在后续批次更新。
- **当前状态**：本轮只更新调整草稿和过程记录，未修改功能 CSV、正式架构文档或应用代码。草稿中的新增 ID 和拆合映射等待讨论收敛。
- **验证结果**：已检查 100 个原始 ID 均有保留或映射；草稿列出 96 个前端操作 ID 和 23 个后端或工程建议 ID，均无重复，代码围栏成对；业务测试安排在接口和实现批次记录。

### [2026-10-19] 编写完整 Logic 分层的调整计划

- **讨论结论**：项目发起人选择完整模式，业务写入、查询和结果核实统一从 Logic 进入；Logic 管理用例、会话与共享事务，Service 保留权限、归属和领域规则，Repo 负责数据访问。
- **本轮产出**：在本地整理架构组织与文档调整计划，整理目录命名、用例拆分、事务并发、文档同步、功能清单和后续执行批次，分别标记已确认结论和讨论项。
- **核对发现**：`src/db/` 同时包含仓储和数据库运行工具；功能表仍保留候补待确认及旧结构迁移条目；契约与资源释放测试包含数据访问路径引用。计划逐项记录了这些依赖。
- **当前状态**：本轮工作为计划和决策记录。代码仍采用现有服务装配及结构版本 3；架构正文包含前次局部流程层草案，完整合同待按计划继续讨论和统一。
- **验证结果**：7 处本地链接及 15 个现有功能 ID 检查通过，计划行尾空白和两份过程记录的差异空白检查通过。全工作区检查指出 `AGENTS.md:23` 既有修改中的 Markdown 行尾空格。业务合同与真实 MySQL 验证安排在对应实现批次记录。

### [2026-09-29] 数据库改为"天生 v3"，剥离迁移痕迹并标注表归属

- **背景**：09-28 让代码追上 v3 后，数据库仍是"经历过一次浩劫"的样子——`001`(v2 基础表) + `002`(v2 索引增量迁移) + `003`(v2→v3 迁移，含 7 张 `v3_*_map` 影子映射表 + `schema_migration_runs`)。本项目是全新构建、没有真实 v2 数据要迁移，这套迁移机制纯属噪音。本轮把它改成"数据库天生即 v3"的干净结构。执行顺序：先定表格式 → 再改文档 → 最后落代码。
- **归档迁移方案（不删只搬）**：曾规划的停机迁移方案（命名锁、可重入影子结构、7 张新旧编号映射表、回填与原子切换步骤）整体搬到 [`docs/archive/schema/v2-to-v3-migration.md`](../archive/schema/v2-to-v3-migration.md)，供将来万一需从真实 v2 部署导数据时参考，不再占用主线。
- **SQL 重建**：合并 `001`+`003` 的业务表为单一 `001_initial_schema.sql`，按外键依赖顺序一次建成 31 张 v3 表；删除 `002`/`003`。清理表内迁移痕迹：删 `operation_records.payload_version`（区分 v3/legacy-v2 的列）；`bookings.membership_id` → `lesson_package_id`，悬空外键（指向已删的 `memberships`）改指 `lesson_packages`；补上 `gym_entries` 依赖的 `uq_booking_owner` 唯一键（原 v2 遗漏，契约测试不执行 SQL 未暴露）。
- **文档对齐**：第 15 章从"v3 迁移与实施同步"改为"结构版本与实施同步"，15.1 重写为 born-v3 叙事，15.2 的 822 行迁移 SQL 换成指向归档的说明；第 6 章删掉 §6.11/6.12（v2→v3 增量 ALTER）、§6.15（影子结构校验），修正节号；删 `LegacyOperationResultView`、`get_legacy_operation_result` 及引言里的"影子迁移"句。
- **代码对齐**：删 `src/models/migration.py`（7 个迁移映射模型）；`contracts.py` 删 `LegacyOperationResultView`；`OperationRecord` 删 `payload_version` 字段、`Booking` 改 `lesson_package_id`；契约测试改为只读单一 `001`；`cmd/db.py` 的 `expected_tables` 改到 v3 的 31 表、`init` 建表后直接写版本 3、`migrate_database` 改为 born-v3 无操作（不再读已删的 `002`）。
- **表归属标注**：按 `feature-list.csv` 分工，给本次重构范围外的表加注释——器械/维修/体测（Tuao SONG、Mingjin LI，EQ-*/MEASURE-*）、评价（Yihao QIAN，REVIEW-*）——写明负责人和"本次未改动，保留完整结构供填充"。全员共享的 schema 保持 31 张表完整定义，不砍成空占位（砍表会让对应 View/Service 语义脱节、破坏其他组员开发基础）。
- **验证**：`test_contract_consistency.py` 7/7 全通过；`init` 解析器正确跳过新注释行，`expected_tables` 与 SQL 表序完全一致。全量测试 32 通过、18 失败、1 错误（较上轮 31 通过略增），失败仍集中在按 v2 迁移行为写的 `test_sys_base.py` 迁移用例——其前提（迁移链）在 born-v3 下已不成立，属预期失效，待后续按 born-v3 重写。未连接真实 MySQL。

### [2026-09-28] 让代码骨架追上 v3 架构合同，契约测试 7/7 全通过

- **背景**：09-25 只重写了 `architecture.md` 的 v3 设计，未同步代码；`test_contract_consistency.py` 因此出现 10 个断言失败（见测试笔记同日基线）。本轮把代码骨架、接口签名和 SQL 全部对齐到 v3 权威文档。
- **文档侧（仅补齐，不改契约）**：
  - 修复第 12 章 `Literal` 代码块里的中文智能引号（会导致契约测试解析跳过该块）。
  - 给 12 个 service 类补 `# src/services/xxx.py` 路径注释；把 `EquipmentService/MeasurementService/ReportService/ReviewService` 从"裸函数带 self"补成显式 `class X:` 声明（这些方法本就带 `self`，只是原文档漏写了类声明行）。这些改动不涉及任何签名/字段，只是补齐文档格式。
- **服务与仓储对齐**：
  - 拆分 `CourseService` → 独立的 `CoachService`、`RoomService`、`CourseService`（v3 文档定义为三个类）。
  - 删除 v2 的 `ProductService`（v3 已拆成 `GymCardProductService` + `LessonPackageProductService` + `SalesService` + `AccessService`），重构 `app.py` 装配和 CLI handler 到 v3 服务。
  - `MemberService.create_member` 补 `request_id` 并新增 `get_member_by_request`，`set_member_active` → `set_member_status`；`AuthService.link_profile` 拆成 `link_member/link_coach/relink_member/relink_coach`；`ReportService.export_memberships` 补 `as_of`；`ReviewService.list_reviews` 改 `ReviewQuery`。
  - `MemberRepository`、`PaymentRepository` 从 v2 的返回 View 改为返回领域模型 `Member`/`Payment`，方法名与签名对齐 v3。
- **数据结构对齐**：
  - 删除 v2 已被替换的遗留表 `card_products`、`memberships`、`consumptions`（及 001 里被 003 覆盖的死代码版 `payments`/`gym_entries`），实现干净 v3（决策见设计记录同日条目）。
  - 对齐 001 里 5 张基础表（members/coaches/courses/rooms/operation_records）和 003 里 7 张迁移/映射表的列定义到文档。
  - 修正 18 个存储模型字段，新增 11 个缺失模型（account_link、sale_item 子项、7 张迁移映射表）。
- **验证**：`test_contract_consistency.py` 7/7 全通过，且逐条核对未放水（恢复了之前误删的 4 句锁契约断言）。业务方法仍为 `NotImplementedError` 骨架。
- **遗留问题**：`test_sys_base.py` 的 7 个数据库迁移测试仍失败——它们是按 v2 结构写的，v2→v3 大改后需要同步；`formatters.py` 暂用 `SaleView = SaleOrderView` 别名兼容，待迁移到 v3 View。全量测试 31 通过、19 失败、1 错误，失败集中在上述 sys 迁移与 CLI 子进程用例。未连接真实 MySQL。

### [2026-09-25] 重写权益、销售、预约与门禁架构合同

- **变更内容**：功能逻辑有变，这是因为设计的时候沟通不足。设计者缺乏对健身房的实际经验，经过小组成员纠正后，重写 `docs/architecture.md`，将会员档案、期限健身房卡、入场次卡、私教课包、销售订单、付款和赠卡拆成独立实体；预约与消课改为固定使用课包，门禁登记区分期限卡、次卡和预约三种来源。补齐公开类型、服务方法、SQL 约束、复合外键、索引、全局锁顺序、幂等核实接口、报表分类和 v3 迁移步骤。
- **并发与安全**：购买、付款、权益和赠卡在同一事务提交；最后一次次卡入场和最后一节课预约使用锁内复核；入场与取消预约采用同一锁顺序。权限范围在 SQL 分页前应用，日志和错误隐藏完整联系方式、课包余额和体测明细。
- **审计结果**：先按业务冲突、代码/SQL 冲突和预约/签到流程并行扫描，再进行两轮独立架构审计。审计发现的入场来源约束、历史次卡迁移、课程基础表、签到时间边界、收入分类和导出合同已经写入最终方案；最终复审未发现阻塞或高风险问题。
- **当前状态**：本轮完成目标设计和文档同步，未实现业务代码或 v3 SQL 脚本。实际完成状态继续以代码、迁移和测试结果为准。

### [2026-09-24] 固定身份复核并发契约与数据库版本 2 迁移

- **身份复核**：`verify_actor` 在业务事务中先锁当前账号，再通过 `lock_profile_links` 锁定并读取完整会员或教练档案，以锁内的关联编号和 `is_active` 复核身份。账号停用与档案移交把涉及账号去重后按 `account_id` 升序一次锁定，档案锁一直持有到业务提交或回滚。
- **结构版本**：`001_initial_schema.sql` 固定为 18 张表的版本 1，`002_query_indexes_and_equipment_location.sql` 增加 7 个查询索引和器械位置非空白 CHECK。`CURRENT_SCHEMA_VERSION` 统一当前版本要求；新库初始化连续应用到版本 2，已有版本 1 数据库通过 `python -m src.cmd.db migrate --config CONFIG_PATH` 升级。
- **失败恢复**：初始化和迁移共用数据库级结构命名锁；迁移逐项查询 `information_schema`，跳过已确认存在的结构。`MigrationError` 保存已确认步骤、失败步骤和结果状态，支持 MySQL DDL 部分生效后的再次执行。
- **验证**：契约测试 7 项通过；统一单元测试 50 项通过、1 项 MySQL 用例排除；`python -m compileall -q main.py src tests` 与 `git diff --check` 通过。真实 MySQL DDL、执行计划和身份锁竞争场景由独立 MySQL 测试库继续验收。

### [2026-09-24] 全面复核跨模块接口与并发契约

- **发现**：重复预约的异常顺序会被容量判断提前截断；会员课表缺少可在 SQL 分页前应用的可见范围；账号跨会员/教练档案关联缺少锁后当前读接口。报表筛选、到课率、日志轮转与日志操作名也存在跨文件口径差异。
- **处理**：先检查同会员同课次历史，再判断容量；为课次列表增加教练范围和会员可预约时刻参数；增加账号档案关联锁定当前读接口。同步固定报表筛选、到课率、日志配置与安全异常消息规则，并补齐功能清单、README 目录和稳定章节标题引用。
- **状态**：本轮修正设计与占位契约，业务方法仍保持 `NotImplementedError`；权限、事务、并发和真实 MySQL 行为由各模块实现后验证。

### [2026-09-23] 修正文档审计发现的契约与业务规则冲突

- **发现**：架构示例仍使用旧依赖和跨服务查询，消课与缺席的锁顺序相反，签到、消课和课次完成的重复调用顺序互相矛盾；取消课次、排课时长、评价范围、体测录入、器械报废和空报表格式也存在不同章节口径不一的问题。
- **处理**：保持已确定的公开方法签名，统一事务内 Repository 用法、产品到预约的锁顺序、幂等状态检查和业务边界；同步“购买私教课获得门禁”的产品口径、CLI 待接入提示、文档链接与测试入口说明。次卡 SQL 增加 access_uses 非空约束，避免 NULL 绕过固定 10 次规则。
- **遗留问题**：日志快照类型及相关方法已有设计，但骨架尚未同步；日志与统一错误处理仍由原负责人按分工接入。本轮没有实现这些功能。

### [2026-09-23] 修复关闭失败契约与交互式测试进程回收

- **发现**：SYS 计划要求验证关闭失败，但现有 close_engine 吞掉 dispose 异常，App 还会提前丢弃引擎引用；新增 CLI 子进程测试也需要明确如何结束和回收。
- **处理**：先更新架构中的异常和资源归属，再修正关闭接口、App、应用入口、数据库维护及测试命令。增加受控 CLI 进程 fixture，以及在数据库清理前回收子进程的顺序约束，同步计划。
- **验证**：Windows、Python 3.13.9、pytest 8.2.0 下执行 `python -X utf8 -m src.cmd.test`，38 项通过，默认排除 1 项 MySQL 用例。已用真实短进程验证标准输入关闭、输出收集、超时及中断回收，并验证清理失败时暂停测试库清理。
- **后续验收**：真实 MySQL 启动用例已加入，等待独立测试库；进程树强制终止分支目前使用替身验证，保留真实环境复核项。

### [2026-09-22] 补齐账号格式与安全审查要求

- **变更内容**：统一用户名为规范化后的 3～50 位小写 ASCII 字母、数字和下划线；同步密码 6～32 位规则、账号表 CHECK 约束和相关接口说明。在协作要求及审计技能中增加输入、SQL、密码、权限和脱敏五项基础安全检查。
- **原因**：暂存代码审计发现用户名字符范围没有集中固定，且安全审计缺少与课程项目规模相匹配的判断尺度。
- **当前状态**：规则与骨架说明已经同步；账号服务仍按既定计划保留占位实现，后续实现时使用同一正则校验。

### [2026-09-21] 设计审计与架构重新设计

- **变更内容**：
  - 重写架构文档，采用"任务导向 + 新手友好"的风格，按负责人分组说明各模块的具体实现要求
  - 统一"买课送卡"业务定义：`CardService` → `ProductService`，`sell_card` → `sell_product`
  - 补充业务规则详解、数据库设计、公共类型定义等参考资料
  - 明确日志系统的细粒度设计（操作名称枚举、日志失败处理、文件轮转规则）
  
- **遇到的问题**：
  1. **低估业务模块交互及边界情况**：初步定下健身房管理系统大纲时，以为只是简单的增删查改。实际讨论中发现课程、教练、会员卡系统等有大量交互，忽略了许多边界情况。例如：已结算预约的更正涉及课节余额冲突（会员可能已用释放的课节预约其他课）、到期产品的退课节问题、评价处理等复杂业务逻辑。经过讨论，我们决定首版允许教练在结算前更正，结算后更正留待 P2，通过明确提示和确认来避免误操作。
  
  2. **基础启动接口设计不足**：初版架构只考虑了实际业务模块（会员、产品、预约等），欠考虑了系统基础模块启动所需的接口，以及日志等模块的具体细粒度。只关注业务逻辑，导致制定实施计划时还要在设计文档中狼狈增添固定格式。本轮补充了程序启动流程、命令行参数、配置管理、数据库维护命令、演示数据规范等基础设施设计。

- **当前状态**：设计审计完成，骨架文件已同步术语统一。架构文档约 3900 行，包含 9 个模块的详细实现指南。业务方法仍为 NotImplementedError 占位，待后续实施。

### [2026-09-21] 架构审查与文档代码一致性检查

- **变更内容**：
  - 对架构文档与实际代码进行全面审计，使用 sub-agents 并行检查各模块
  - 重构 logging 模块：`src/logging_config.py` → `src/utils/logging_config.py`
  - 添加配置文件模板 `config.example.json` 和安全机制（.gitignore 排除实际配置）
  - 修正架构文档中的目录结构、文件命名、接口定义等问题

- **发现的问题**：
  1. **架构审查过程中发现许多实际问题，进行大型的重新设计**：
     - 目录结构描述与实际不符（errors/ 拆分为 base/business/storage，db/ 无 repositories 子目录）
     - 文件命名不一致（product.py → membership.py，handlers.py → handler.py）
     - 接口定义错误（OperationName 使用 sell_card 而代码是 sell_product）
     - 函数签名不匹配（query_logs 参数展开 vs 封装）
  
  2. **配置安全问题**：初版设计缺少配置文件模板和安全机制，数据库密码等敏感信息可能被误提交

- **解决方案**：
  - 系统性修正架构文档的 P0/P1 级别问题（共修正 7 处严重不一致）
  - 将 logging 作为基础设施工具移至 utils/ 目录
  - 提供配置模板，支持 JSON 配置 + 环境变量覆盖敏感字段
  - 更新 README 工作流，添加配置文件初始化步骤

- **当前状态**：架构文档与代码已基本一致，P0/P1 问题已修复，P2 优化项待后续完善。配置安全机制已就绪。

### [2026-09-20] 归档首版边界情况与问题讨论

- **复核结果**：本轮卡权益、日期、续购、入场、预约、签到结算和体测可见范围已明确，未发现还需发起人决策的业务阻塞项；实现工具及依赖版本仍需搭建时验证，后续扩展不纳入首版。
- **素材整理**：在现有 design-decisions.md 按问题、决定及影响归纳九项讨论，保留具体日期、最后一次入场、结算后更正等边界例子；注明来源为本次设计协作，未虚构组会、导师反馈或测试结果。
- **文档衔接**：素材索引增加入口；架构第 10 节改为“已确认的业务边界与实现待办”，旧待定项保留在历史记录并指向最终结论。
- **清单状态**：复核后将首版其余 73 项沿用的“待确认”改为“待开发”；当前 84 项首版功能待开发，可选 TUI、冻结、候补、退款共 4 项 P2 候选保留待确认。此次未修改源码，状态调整表示需求已明确，不表示实现或验收完成；已有验证结论不变。

### [2026-09-20] 赠课配额调整与门禁、续购签名补齐

- **规则更新**：月/季/年赠课改为 20/64/256 节，有效天数不变；次卡无期限、不赠课、每日只扣一次；期限卡自动续接；结算后的签到更正不进入首版。
- **接口同步**：移除 SaleInput 的手选日期，补每日入场数据与唯一约束、请求结果核实、续购末尾日期查询、次卡扣次仓储和 CLI 说明。既有服务和目录继续使用，所有新增方法仍抛 NotImplementedError。
- **边界说明**：上午用掉最后一次仍可同日入场；换用自己的卡不能同日再扣；跨午夜原请求重试只核实原结果；未来生效期限卡可提前约课；私教不足提醒排除不赠课的次卡。
- **任务状态**：清单仍为 88 项，相关 11 项已明确规则，状态改为待开发；负责人保持原有分工。设计、README、功能清单和历史材料同步；检查结果见测试笔记。

### [2026-09-20] 落实赠课数量、教练补签及体测停止更新规则

> 以下为前一次规则与验证状态；赠课配额和三项待定规则已经在上方最新记录中更新。

- **变更内容**：月/季/年赠课固定为 30/90/365 节，赠课随来源卡到期，不能组合新旧卡。同步卡 SQL、预约说明、提醒筛选、README 与功能清单。
- **权限细化**：教练永久保留此前体测的查看权，无有效预约后停止更新，再次预约恢复；详情、分页总数、列表内容、对比均按录入时间截止。使用已有表，补仓储查询范围参数和当前授课关系检查签名。
- **交互说明**：写明教练修改签到的 CLI 步骤；下课后可补签未结算预约，原卡事后到期不阻止合法课程结算。补签不延长体测可见范围。
- **当前状态**：88 项功能清单；数据和签名已同步，未加入业务实现，未执行 MySQL。次卡细则、续购生效日及已结算后签到更正等仍列为待确认，验证记录见测试笔记。

### [2026-09-20] 根据业务回答调整会员卡、私教和签到规则

> 此条是前一次调整的历史记录；赠课期限、赠课数量与体测权限后来已进一步明确，以上方最新条目为准。

- **变更内容**：会员卡区分门禁权益和不限期限的私教赠课；月/季/年固定 30/90/365 天，次卡暂定 10 次入场；课程仅私教且最长 150 分钟，不限制营业时段。补门禁资格查询、入场登记与扣次两项，清单现为 88 项，记录和接口格式仍待设计。
- **规则同步**：开课前取消未签到预约，缺席不扣私教节数；体测范围与教练查看范围同步。签到更正增加签名，最晚处理时间明确标为建议待确认，避免把课程时长当签到窗口。
- **复核修正**：修复私教章节目录锚点；修正卡 SQL 对 NULL 的 CHECK 漏洞、日期天数约束和消课每次 1 节的约束；报表增加入场次数用尽分类；赠课不足提醒包含零余额且不受门禁过期过滤。
- **遗留问题**：旧赠课与新门禁卡是否可组合；各类型赠课数量、次卡期限及入场扣次；签到更正截止；授课关系结束后的体测权限。集中列在设计第 10 节。
- **验证范围**：仅静态声明、语法及文档检查，结果见测试笔记；仍无业务实现，未执行 MySQL 和门禁扣次测试。


### [2026-09-20] 落实已确认的预约日期与密码格式

- **变更内容**：把“上课日期必须在卡有效期内”从建议改为确定规则；固定密码允许字符和 32 位上限，空密码拒绝，暂不做强度检测。更新相关服务注释、功能清单验收要求及设计决策。
- **当时未定部分**：有效期算法、续购生效日和哈希库；有效期后来已明确为固定天数，见上条记录。新增超管或权限位属于讨论，未据此改角色字段。
- **当前状态**：仅修改设计及接口说明，没有加入密码校验或预约业务实现。

### [2026-09-20] 复核并同步数据与接口约定

- **变更内容**：修正分页、提醒筛选、账号移交、当前会员统计与时区传递；补课程快照、课次收尾、请求结果核实及异常编号；明确数值边界、预约时间空值与状态、报表统计和请求摘要格式。
- **同步范围**：更新现有架构、相关字段与签名、CLI 调用示例及功能清单；增加 tests/test_contract_consistency.py，在参与指引写入已验证的检查命令。
- **状态**：65 个应用 Python 文件、360 个手写函数仍是签名占位；3 项静态检查通过，SQL 文件仍仅有注释。业务、MySQL 约束与并发验证尚未完成，功能清单状态未因此改为完成。

### [2026-09-20] 补齐文件骨架与函数签名

- **变更内容**：建立入口、配置、应用管理、模型、服务、数据访问、CLI 处理器、可选 TUI 入口及异常日志文件；沿用共用输入输出类型，补齐辅助接口约定。
- **占位方式**：所有手写方法（含构造方法与计算属性）仅有中文说明和 NotImplementedError；数据类仅声明字段，初始 SQL 文件仅有注释。
- **当前状态**：可以按分工补充方法体，尚无业务实现；CSV 不因有了签名而改为已完成。README 与参与指引已同步到文件骨架阶段。

### [2026-09-20] 建立目录骨架并完善阅读导航

- **变更内容**：保留架构文档前置阅读指引，将简短入口替换为覆盖各节与小节的详细目录，并与 docs 索引衔接；建立 src 分层包、tests 分类目录和 sql 目录。
- **说明同步**：README 更新实际结构与当前实现状态，核对成员分工和 Git 协作说明；文档统一使用中性表述，保留术语解释、操作步骤与业务例子。
- **当时状态**：目录中为包说明与占位文件，启动入口、业务功能、建表脚本和测试用例仍待实现；未将仅有目录的功能标记为完成。

### [2026-09-20] 暂定分工、细化功能与固定接口格式

- **变更内容**：同步成员暂定分工，将功能清单由 40 项细化为 86 项，保留原 ID 和待确认状态；技术栈简并至 README 后部，更新索引。
- **设计补充**：数据与接口表格改为具体 Python 类型、接口声明、关键方法体示例和 MySQL 建表 SQL；补充统一 errors 处理入口。先固定数据格式，再实现接口，业务列表统一 Page、详情统一 View、失败抛异常。
- **原因**：项目发起人指出上学期有函数在字典和列表间改变返回类型，影响协作；因此补齐字段定义与具体代码示例，便于各模块按同一格式实现。
- **当时状态**：文档中的接口和 SQL 是实现依据，应用框架尚未创建；未执行真实 MySQL 建表或业务测试。共同负责的课程、预约、体测由对应成员继续协调具体条目。

### [2026-09-19] 架构确认与阅读指引

- **变更内容**：将当前架构标为已确认；目录注释、关系图、字段和接口说明补充中文；加入术语解释、会员建档任务示例与阅读步骤。
- **原因**：说明需要明确前提、操作步骤和预期结果；持续要求记录在项目规范和 `AGENTS.md`。
- **当时状态**：仅文档更新，代码框架尚未实现；具体业务细则与依赖版本后续明确。

### [2026-09-19] 整理健身房项目文档与功能清单

- **变更内容**：补充功能 CSV、技术栈、项目规范、简要框架方案；更新根 README 与 docs 索引。按项目发起人要求明确默认 CLI、`--tui` 可选，核心功能以 CLI 验收。
- **方案补充**：CLI 从单文件调整为按职责拆分的目录，分开交互循环、菜单、输入、格式化与业务操作处理器；尚未创建代码。
- **设计扩展**：参考 OOP 设计文档扩充 `architecture.md`，加入实体字段、状态迁移、服务签名、事务、CLI 模块契约与异常处理；同步索引，业务细则仍标待确认。
- **原因**：沿用上学期可协作、可积累报告素材的文档方式，保持内容简洁。
- **当时遗留问题**：功能范围和负责人待评审认领，框架方案待批准。架构后来已获确认，见上方的架构确认与阅读指引记录。

### [2026-09-08] 项目初始化

- **变更内容**：
  - 创建 GitHub 仓库 `CS2-G3-SE`
  - 编写根目录 `README.md`：项目简介、课程时间线、小组成员（占位）、协作规范（分支管理、commit 格式、Git 工作流 FAQ）
  - 添加 `.gitignore`、`.gitattributes`，统一换行符与忽略规则
  - `docs/` 收录 Practical 1 讲义 PDF 及其完整中文翻译
- **原因**：提供清晰的协作流程与操作指引；仓库先于代码可用
- **遗留问题**：成员表待填写；项目主题待定（分组 9-14 截止、提案 9-25 截止）

---

### [2026-09-10] 建立文档体系

- **变更内容**：
  - 新建 `docs/README.md`：文档总览与索引
  - 新建 `docs/dev-materials-for-report/`：设计决策记录、开发日志、测试笔记、会议记录四个模板文件
  - 协作规范扩充为教学式 Git 指南（覆盖 pull/push、冲突解决、误操作恢复）
- **原因**：课程评分重点在**过程**（proposal → updates → 报告 → PoC → 答辩），文档体系让"边做边记"有落点，期末有话可说
- **遗留问题**：`requirements.md` / `architecture.md` 等需求设计文档待选题确定后建立

---

### [2026-09-10] 协作规范补充 PR 工作流

- **变更内容**：README 协作规范新增「Pull Request 工作流」一节：何时该开 PR、完整流程（分支 → push → PR → review → 合并）、PR 描述模板（概述 / 变更内容 / 自查清单）、review 检查点，并链接上学期 OOP 仓库的三个真实 PR 作示例（教学 PR #2、规范功能 PR #16、PR + Code Review 迭代案例 #13）
- **原因**：本学期组员构成有变化，PR 流程是 OOP 仓库验证过有效但尚未文档化的经验；真实 PR 比抽象描述更有说服力；PR 与 review 留档也是报告里团队协作 / 质量保证过程的现成证据
- **遗留问题**：无

---

### [2026-09-10] README 增加文档导航

- **变更内容**：README「项目简介」下新增「文档导航」小节：按"你想做什么"组织四条常用入口（作业要求 / Git 协作 / 设计文档 / 报告素材），并醒目提示报告素材要边开发边写
- **原因**：文档体系分散在 `docs/` 与 README 各处，新组员首次进仓库需要一个"从哪读起"的入口；把"边开发边记"的提醒放在显眼位置，比藏在 docs 里更容易被看到
- **遗留问题**：无


### [2026-09-23] SYS 基础流程实现与依赖边界

- **完成内容**：按已确认接口实现启动参数解析、配置读取、应用生命周期、服务与 CLI 处理器装配、公共输入、分页浏览和统一测试命令；数据库连接检查补充严格表类型与事务中断处理，初始化脚本增加固定表名及顺序核对。
- **依赖边界**：日志配置、统一异常处理和账号登录业务仍由原负责人交付。本轮只保存这些依赖并在入口传播占位状态，不把占位方法误报为已完成业务功能。
- **测试入口**：python -m src.cmd.test 默认运行不连接 MySQL 的测试；mysql/all --config 使用独立 _test 数据库、环境变量密码和整轮命名锁。测试 fixture 只在显式请求时建立连接，并在清理前核对数据库对象。
- **验证**：python -m compileall -q main.py src tests、python -m src.cmd.test 和三项接口/SQL 静态检查通过；本机未连接真实 MySQL，未宣称初始化、并发和真实登录通过。


### [2026-10-26] 会员域三层实现（MEM-01 / MEM-02 / MEM-03）

- **完成内容**：实现 `member_repo` 的 `create` / `get` / `list` / `update_profile`（沿用既有 `lock`），`member_service` 的建档、按请求核实、详情、列表与资料修改，以及 `member_logic` 的对应用例入口。仓储只使用传入会话，不提交、不转异常。
- **权限与校验**：建档与修改限前台和管理员；会员列表强制查本人，越权查询直接返回空 `Page`；`page_size` 限定 1–100；姓名去首尾空白后 1–100 字符，联系方式为 `None` 或去空白后 1–32 字符（空字符串不合法）。
- **幂等**：规范载荷按后端合同 12.7.1 的字段顺序计算摘要；相同 `request_id`、操作者与摘要返回原结果，任一不同抛 `ConflictError`。
- **测试**：新增 60 个单元测试（仓储 14、服务 36、用例 10），在未安装 sqlalchemy 的本机以带标记的替身运行通过。
- **遗留问题**：幂等并发由唯一约束与回滚重放保证（原计划的 `lock_by_request` 已按评审删除）；CLI 与 Web 入口未接入；真实 MySQL 的约束、行锁与并发用例待运行。


### [2026-10-30] 处理 PR #11 审查意见（会员域）

- **完成内容**：实现 `OperationRepository` 的 `get_by_request` / `lock_by_request` / `create`。此前构造函数直接抛 `NotImplementedError`，导致 `create_member` 与 `get_member_by_request` 在授权通过后必然失败。
- **并发幂等**：`operation_records.result_id` 为 `NOT NULL`，无法预占位；改为依赖 `UNIQUE(request_id)` 作为最终防线——后到事务写入请求记录时抛 `IntegrityError`，Logic 回滚整个事务（连同已建会员行）后换新事务重试一次，读到胜者记录即回放结果，操作者或摘要不一致则抛 `ConflictError`。
- **文档修正**：架构总览与状态表改为如实描述：依赖已同批实现、并发按唯一约束回放、入口仍未接入。
- **测试**：新增 `OperationRepository` 6 个用例与竞态回放 3 个用例；五份测试文件合计 69 个用例通过。
- **遗留问题**：CLI 与 Web 入口未接入；真实 MySQL 的唯一约束、锁等待与并发回放仍需在 TEST-06 覆盖。

### [2026-10-30] 验证会员建档请求并发

- 核对现有操作记录仓储及唯一键冲突后的事务回滚和重放路径，补充 TEST-06 的 MySQL 并发测试，覆盖相同内容、不同内容及不同操作者。
- 更新后端锁顺序说明与建档服务注释，明确会员建档使用唯一约束处理并发；保留其他业务的锁定复查要求。执行结果记录在测试笔记。

### [2026-10-30] PR #11 复审修复已推送

- **提交**：`3ecf4e8` 推到 `feat/member-crud-v2`。PR #11 现含 2 个提交、14 个文件，`mergeable` 为 clean。
- **复审处置**：三条 CodeRabbit 意见逐条处理——实现 `OperationRepository` 解除占位依赖；并发同 `request_id` 改为依赖唯一约束回滚后重放胜者结果；架构总览与 §6 状态表按实际状态更正；TEST-06 开发备注登记该竞态。
- **测试**：五份会员测试文件分别 Ran 6 / 14 / 36 / 10 / 3，合计 69 个用例通过，工作区干净。
- **待办**：在 PR 上回复并标记三条评论为已解决；会员 CLI 与 Web 入口未接入；真实 MySQL 的唯一约束、锁等待与并发回放待 TEST-06 覆盖。


### [2026-11-06] 会员域进度与 PR #11 当前状态

- **PR 状态**：PR #11 仍为 open，共 3 个提交、16 个文件，`mergeable` 为 clean，尚未合并进 `dev`。
- **自动修复提交**：第三个提交 `fa4de528` 由 CodeRabbit 生成，新增 `tests/integration/test_member_idempotency.py`（109 行），并在 `docs/architecture/backend.md` 同步锁顺序说明；该集成用例需在真实 MySQL 上执行。
- **本模块范围**：建档、按请求核实、详情、列表与资料修改在仓储 / 服务 / 用例三层完成；`OperationRepository` 同批实现；并发同 `request_id` 依赖唯一约束回滚后重放胜者结果。会员相关 CLI 与 Web 入口仍未接入。
- **测试**：会员域五份单元测试合计 69 个用例通过（本机未安装 sqlalchemy，使用带标记的替身）；MySQL 集成用例本机未运行。
- **待办**：同步远端分支后推送本条日志；合并 PR #11；接入会员 CLI 与 Web 入口；在 MySQL 测试库执行 TEST-06 的并发用例。


### [2026-11-17] 按 ZnLuAr 评审意见修正会员域

- **major**：`phone` 空字符串不再静默转 `None`，改为抛 `InvalidInputError`（合同 12.2.2「空字符串不合法」）。单测改为断言异常，并单独保留"姓名去空白"的用例。
- **minor**：`get_member_by_request` 先判可见范围（`NotFoundError`）、再判操作类型（`ConflictError`），与 12.7.1 的顺序一致；新增"不可见优先于操作类型不匹配"用例。
- **minor**：删除 `OperationRepository.lock_by_request`——全仓库只有单元测试在调用，`create_member` 按 12.4.2 是免锁操作，`FOR UPDATE` 对不存在的行也无效。
- **minor**：`_log_operation` 改用 `logging.getLogger(__name__).exception`，输出 operation / actor_id / result_id，去掉 `print` 与 `sys` 依赖。
- **minor**：`_MEMBER_CREATE_ROLES` 更名为 `_MEMBER_WRITE_ROLES`，注释同步为"建档与改资料"。
- **测试**：五份会员测试文件 Ran 4 / 14 / 38 / 10 / 3，合计 69 个用例通过；本机无 `.venv` 与 MySQL，真实依赖的全量测试与集成用例由评审环境执行。
- **遗留问题**：`tests/integration/test_member_idempotency.py` 需在 MySQL 测试库运行；会员 CLI 与 Web 入口未接入。

### [2026-11-27] PR #11 合并后的会员域审计修正

- **背景**：PR #11（会员建档、按请求核实、详情、列表与资料修改）已合入 `dev`（`218fafe`）。在合并树上并行做四路审计（源码对合同、单元测试有效性、新增集成用例、文档一致性），按后端架构合同修正。
- **用例层**：`MemberLogic.create_member` 只对 MySQL 1062（唯一键重复）回滚并换新事务重放，其他完整性错误转 `StorageError`；请求编号的格式校验移到开启会话之前（合同 4.2），服务层校验函数改为公开的 `normalize_request_id` 并保留为防线；改资料提交未知时带上会员编号（`record_id`，合同 6.2）；操作日志调用带 `request_id`（`log_event` 仍为占位），日志失败改为调用 `report_log_failure` 输出固定提示，与评价、体测的用例层一致，不影响已提交结果；该调用方约束写入合同 11.1（`report_log_failure` 的签名与固定提示格式、`log_event` 抛异常时由调用方转交）。
- **仓储**：`MemberRepository` 与 `OperationRepository` 的回读改用 `src/db/support.py` 的 `from_db_utc`，去掉内联的时区补全和为此传入的 `timezone` 参数；变异检查中“回读不补时区”“补成错误时区”两项按新写法重新锚点后仍被测试发现。
- **测试**：五份会员测试文件删除 sqlalchemy 替身，改用仓库依赖中的真实包；补 SQL 全串与参数、UTC 时间戳来源、输入类型校验、重试使用新会话、日志失败等断言。单元测试有效性审计用 71 处变异核对，按其发现补齐 `MemberRepository.lock` 的 FOR UPDATE 语句、LIMIT 与 OFFSET 可区分的绑定、改资料提交未知、`_to_view` 的状态与时间戳字段、列表按编号筛选的校验、核实接口对会员和教练不可见、失败路径会话释放、日志级别等断言。会员域单元测试由 69 项增至 98 项，非 MySQL 全套 444 项通过。新增 `tests/integration/test_member_profile.py`（4 项，覆盖管理员、非法输入不覆盖旧值、能发现漏转义的关键字），已在专用测试环境（labs）的 MySQL 8.4 上通过。
- **文档**：后端架构补 12.3.1 `get_member_by_request` 小节与各小节的异常、事务说明，12.5.12 `OperationRepository` 与 12.7.3 会员建档例外；功能清单 MEM-01～MEM-04 的状态与备注、根 README、参与指引和架构总览按实际更新，负责人列未改；几处“MySQL 建表待验证”的过期表述按 CI 实际结果改写；测试说明补“推送前的数据库测试”与 labs 测试通道的接入步骤；CI 数据库作业的已知失败提示不再写死用例数。
- **遗留问题**：CLI 与 Web 入口未接入；1062 判断在 `cmd/db.py`、`review_repo.py` 和 `member_logic.py` 各有一处，出现第四处时再抽到公共模块。



### [2026-12-01] 健身房卡产品实现与推送前 labs 验证

- **完成内容**：实现 CARD-01 创建、CARD-05 查询、CARD-06 修改、CARD-07 启停。仓储在同一事务内写根表与子表，列表按 `name ASC, id ASC` 稳定排序且总数与分页共用过滤条件；服务校验管理员写权限、前台可销售范围与条款字段；`ProductLogic` 接上 6 个用例入口，数据库异常（`SQLAlchemyError`）转 `StorageError`；`InvalidInputError` 等业务异常原样抛出；提交结果未知时抛出 `OutcomeUnknownError`（`StorageError` 子类）。
- **接口扩展**：骨架只声明 `lock_duration` / `lock_visit`，详情与列表查询不应加锁，新增 `get_duration`、`get_visit`、`durations`、`visits`；后两者按编号批量读取，避免列表 N+1。
- **测试**：新增 44 项单元测试（仓储 14、服务 30）。
- **推送前数据库测试**：提交 `43608a6` 经 labs 以 `all` 模式运行全套，1044 项中 1043 项通过、1 项失败（已知基线），用时 500.21 秒，报告 `20261201-032621-feat-product-management-43608a6.log`。
- **评审修正**：PR #33 首次推送的 CI 失败于 `test_bulk_reads_use_single_in_query`——真实 SQLAlchemy 的 `str(TextClause)` 返回编译结果，expanding 参数为 `IN (__[POSTCOMPILE_ids])`。改为读取 `statement.text` / `statement.sql` 的字面 SQL。
- **评审修正**：仓储 `_to_duration` 把 MySQL 的 `is_gift_enabled`（TINYINT）归一为 `bool`。
- **代码审计修正**：按 backend.md 12.5.4「一次调用装载根表与匹配子表」在仓储 `get` / `lock` 内补子表校验（缺子表抛 `StorageError`），同步 12.5.4 的四个只读方法声明与说明、功能清单状态；仓储用例增至 15 项，单元合计 45 项。修正后在 `6c1c23c` 上复跑 labs：1045 项中 1044 项通过、1 项失败（已知基线），用时 471.13 秒。
- **遗留问题**：`set_gym_card_product_gift_enabled` 的「停用仍被启用赠卡规则引用」校验待 GIFT-01 落地后补；卡产品 MySQL 并发与约束用例属 TEST-06；CLI 与 Web 入口未接入。


### [2026-12-01] 私教课包产品实现（PKG-01 / 02 / 03 / 07）

- **完成内容**：实现 `LessonPackageProductRepository` 的 `create` / `get` / `lock` / `list` / `update_terms` / `set_sale_enabled`（单表，无子表）；`LessonPackageProductService` 的创建、修改、详情、列表与销售启停；`ProductLogic` 的 5 个用例入口，每入口一个事务、数据库异常统一转 `StorageError`。
- **合同对齐**：按 12.3.3 与 12.5.6——产品管理仅管理员，前台只能查询可销售产品；`lesson_credits` 正整数，`valid_days` 为 `None` 或正整数；列表按 `name ASC, id ASC` 稳定排序，`COUNT` 与分页共用同一组过滤条件；关键词 LIKE 按字面量转义并使用 `ESCAPE`；`is_sale_enabled` 只影响后续销售。
- **与卡产品的差异**：课包产品是单表，不存在 12.5.4 那样的根表与子表完整性校验；服务不引入额外的只读方法，全部读写走 12.5.6 已声明的六个方法。
- **测试**：新增 36 项单元测试（仓储 11、服务 25），以带标记的替身运行；断言取字面 SQL（`statement.text` / `.sql`），不使用 `str(TextClause)`。
- **推送前数据库测试**：提交 `822c8d4` 经 labs 以 `all` 模式运行全套（推送到临时 ref `labs-run-20261201` 触发）：1036 项中 1035 项通过、1 项失败，用时 414.59 秒，唯一失败为已知基线 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`，报告 `20261201-084425-labs-run-20261201-822c8d4.log`。
- **评审修正（CodeRabbit #36）**：仓储 `_to_product` 把 MySQL 的 `is_sale_enabled`（TINYINT）归一为 `bool`；服务 `_normalize_query` 在读取分页字段前校验 `PageRequest` 实例，`paging=None` 改抛 `InvalidInputError`；两个测试模块改用共用的 `tests/support/sqlalchemy_stub.py`，不再互相覆盖替身（同进程两种导入顺序均通过，38 项）。
- **待办**：赠卡规则的 5 个服务方法仍为占位，属 GIFT-01/02/03；CLI 与 Web 入口未接入。
