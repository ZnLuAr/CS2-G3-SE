# 测试与调试笔记

> 记录测试策略、发现的问题、定位过程、修复方式。
> 技术报告需要体现测试如何影响设计，PoC 提交也依赖测试质量——本文档是素材库。

---

## 测试思路与策略

### [2026-12-08] 创建教练请求编号幂等的验证（单元、集成子集与变异核对已完成）
- **环境**：Windows 11 独立工作树（分支 `feat/coach-request-id`，基于合并提交 `9f5e9ac`）；解释器用主检出的虚拟环境；MySQL 集成用例在专用测试环境（真实 MySQL）上运行。
- **单元**：`pytest tests/unit/test_coach_service.py` 34 项、`tests/unit/test_course_logic.py` 与相邻两文件合计 68 项、`tests/unit/test_course_catalog_cli.py` 与 `tests/unit/test_menu_operations.py` 合计 47 项、契约 `tests/contracts/test_backend_contracts.py` 9 项、`tests/api` 52 项通过；收尾全量 `src.cmd.test unit` 1312 项通过、170 项按入口 deselect。
- **MySQL 集成**：新建 `tests/integration/test_coach_request.py` 8 条（落行与操作记录、归一化输入重放、同号不同内容与不同操作者拒绝、CHECK 拒绝未登记操作名、提交结果未知前后核实、同号并发单教练、异号并发 1213 重试双成功），`--collect-only` 核对条数一致。修正后的提交在专用测试环境运行同三个集成文件，42 条全部通过（930.30 秒，2026-12-08）。并发写法遵守既有规则：两个线程用不同管理员账号（无会员或教练档案关联，不在账号行锁与档案关联上互挡）；固定窗口用第二个 Barrier（`threading.local` 只在线程首次调用处等待）与 Event；所有同步原语与结果收集带超时。服务层替身断言预查、锁定复核、回放三核对与操作记录写入的调用次序。
- **首轮结果**：三个集成文件（建档请求编号、课程目录、排课）合计 42 条，24 通过 18 失败；17 条失败是课程目录与排课的既有用例仍按旧签名调用创建教练（缺少请求编号参数），1 条失败是建档核实用例把 pytest 的异常信息对象当成 unittest 的上下文读取；已在后续修正提交里逐处补上请求编号并改正读取方式。
- **发现与修正**：① 服务层替身预置的操作记录最初用占位摘要（64 个 `a`），与服务按 `CoachInput` 现算的 SHA-256 不一致，回放用例以 `ConflictError` 失败——加 `_matching_hash` 助手按同一函数现算摘要，预置记录全部改用；② `CourseLogicTestBase` 原本只替换事务边界与成功日志，`create_coach` 改走更名后的 `_log_request_operation`（`log_event`）后单测会触达真实日志——基类补 `log_event` 替身并记入独立列表，不与成功日志混淆；③ `test_course_session_cli.py` 的课程菜单编号断言（21 排课、22 核实课次、23 结束课次）随新菜单项插入顺移为 22/23/24，设计清单未列该文件，全量单元跑出该失败后同步修正。
- **变异点**（写入两条并发用例的 docstring，已在专用测试环境核对）：同号用例去掉 `_replay_create` 的三项冲突核对——败者拿到记录后直接按 `result_id` 读教练行，回放里的一致性读沿用等锁前快照读不到胜者提交的教练行，败者以 `StorageError("原请求的教练档案不存在，无法重放结果")` 收场；异号用例去掉 `_create_coach_once` 的 1213 重试开关——被回滚一方不再重试，以 `StorageError("保存教练档案失败")` 收场，间歇窗口下也可能双方如此。
- **变异核对**（专用测试环境，每条变异单独运行一次，均失败在被守护的路径上、不是超时）：去掉 1213 重试开关的变异运行 `test_concurrent_different_requests_deadlock_retries_both_succeed`，1 failed / 7 deselected（22.71 秒），失败在 `tests/integration/test_coach_request.py:351` 的 `assert [status for status, _ in outcomes] == ["ok", "ok"]`，实际是 `['ok', 'error']`——被数据库回滚的一方不再重试、以错误收场；去掉回放三项核对的变异运行 `test_concurrent_same_request_single_coach_loser_conflicts`，1 failed / 7 deselected（22.40 秒），失败在 `tests/integration/test_coach_request.py:263` 的 `assert isinstance(errors[0], ConflictError)`，实际错误是 `StorageError('原请求的教练档案不存在，无法重放结果')`——败者不做冲突核对、直接回放，读不到胜者提交的教练行。两条守护均有效。

### [2026-12-07] 随课次取消幂等分支锁定读回读的验证
- **单元**：`pytest tests/unit/test_booking_service.py` 85 项通过（新增 3 项）。`test_cancel_for_session_replays_with_locking_read` 用 `get` 替身返回过时的 `reserved`（模拟旧快照），断言幂等分支返回 `cancelled` 且课包占用不变；另两条调用顺序断言用包装方法记录调用序列，钉住 `book` 与 `cancel` 的请求编号锁定复核恰好调用一次、排在全部业务行锁与业务检查之后、`reserve_one` / `release_one` 写入之前（合同 12.4.2 的锁序）。收尾提交上契约 12 项 + 9 项、`tests/api` 52 项、`test_menu_operations` 17 项通过。
- **变异核对**（本地，临时改跑完还原）：① 幂等分支换回普通读 `repo.get` → 锁定读用例失败在 `AssertionError: assert 'reserved' == 'cancelled'`；② 把 `book` / `cancel` 的请求编号锁定复核挪到取齐业务锁之后、业务检查之前 → 两条顺序用例分别失败在 `AssertionError: assert 3 > 7` 与 `assert 4 > 5`（复核先于业务检查命中）。以上失败都落在被守护的路径上，守护有效。
- **MySQL（labs）**：提交 `136b347` 上运行预约与取消课次两个集成文件子集，27 项全部通过（耗时 33 分 15 秒，无失败无跳过）；服务器报告文件名 `<时间戳>-<审计标签>-subset.log`，标签含单元代号。


### [2026-12-07] 预约、取消预约与取消课次验证（BOOK-01～05、COURSE-03）
- **环境**：Windows 11，独立工作树（分支 `feat/booking`，基于排课分支的首个提交 `3de6651`，排课的仓储、服务与用例入口）；解释器用主检出虚拟环境；MySQL 用例在专用测试环境（labs）按子集运行：预约与取消课次两个集成文件共 27 条；取消课次用例的最终版本一轮 9 条；变异核对每条单独运行。
- **准备**：Service 单测用类级替身替换仓储，断言锁序调用次序与异常翻译；SQLite 上用 `before_cursor_execute` 钩子剥离 SQL 里的字面 `FOR UPDATE`，让锁定读的夹具（占用清零、候补 `waiting` 行、入场记录直插）能在单元层生效；CLI 测试 monkeypatch `builtins.input` 后 Mock 不回显提示标签，断言提示文案改为把全部输入调用的参数拼接成一段再检索。并发集成用例按写法规则：并发线程用不同操作者账号（身份核验首步锁定操作者账号行，同账号两线程会在账号行锁上排队空转）；竞态窗口用第二个 Barrier 固定（monkeypatch 包原方法 + `threading.local` 只在首次调用处等待），起跑屏障带 60 秒超时，线程 join 上限兜底，避免用例自身挂死。
- **单元**：`pytest tests/unit/test_booking_service.py` 82 项、`tests/unit/test_reservation_logic.py` 47 项、`tests/unit/test_booking_cli.py` 22 项、`tests/unit/db/test_booking_repo.py` 14 项、`tests/unit/db/test_waitlist_repo.py` 4 项、`tests/contracts` 12 项通过；最终提交上 `src.cmd.test unit` 全量 1252 项通过、147 项按入口 deselect。
- **MySQL 集成**：`tests/integration/test_bookings.py` 18 项 + `tests/integration/test_course_cancellation.py` 9 项，覆盖预约落行与操作记录、撞期半开区间、日期资格、归档拒绝、失败无残留、外键防线、取消释放与重复取消、入场后拒绝取消、列表生命周期、教练名单、候补互斥、取消课次整体释放、候选漂移 Event 编排重开、并发同编号回放、取消与创建并发。专用环境按两个文件子集运行，前三轮分别为 20/5/1 失败、第四轮 27 项全部通过（158.56 秒）；第四轮之后取消课次用例文件经过强化与修正，最终版本单独运行 9 项全部通过（55.93 秒），预约用例文件自第四轮起没有再改动——三轮失败的根因全部是种子与用例自身缺陷，实现代码零改动：种子课包复用同一 `purchase_sale_item_id` 触发唯一键 1062（SQLite 不建该唯一索引，本地跑不出来）、`gym_entries.source_kind` 写 `'duration'` 不满足 CHECK（合法值 `'duration_gym_card'`）、候补行复合外键 `(lesson_package_id, member_id)` 指向他人课包触发 1452、课包日期资格用例对同一课次同时断言「被拒」与「成功」、候补互斥用例候补行与预约不是同一会员、教练按请求编号核实查本人课次本就可见、胜者课包不确定时只断言单课包占用、两场景各提交一条操作记录却断言总数 1。
- **变异核对**（labs，逐条单独跑最窄子集，去掉被测保护后用例必须失败，临时提交跑完 `git reset --hard` 还原）：最后一席去掉容量计数的 `FOR UPDATE` 后两单都成功（`assert 2 == 1`）；不同行并发去掉 1213 重试后一方 `StorageError('预约失败')`；同会员同课次去掉锁内重复检查后无 `ConflictError`（败者由唯一约束最后防线拦下转 `StorageError`）；并发同编号取消去掉课次锁内复核后，后手误判「课次已取消」抛 `InvalidState`——四条守护均有效。候选漂移去掉重取集合比对后用例原版仍通过（只断言最终数据，而写事务内的开放预约列表本身是锁定当前读，新预约照样被取消，最终数据碰巧相同）；随后给用例补了区分度——断言候选快照恰好读两次、重开轮次在最后一次课次行锁之前锁定过新预约的会员——同样的变异立即失败在「快照只读了一次」（`assert len(reads) == 2` 报 `AssertionError: [1]`），重开守护有效；这轮变异核对在该强化后的用例版本上运行。同请求编号并发回放用例去掉 `book` 开头的幂等预查回放后，后到者不再回放胜者结果、走到锁内重复预约检查，用例失败在一方 `ConflictError('该会员在该课次已有预约记录')`（专用测试环境的变异核对报告），幂等回放守护有效。取消与创建并发用例不做单独变异：它断言的是两种串行化结局的最终状态，没有单一保护措施可去，课次行锁串行化与候选漂移重开的证据分别是上文的同编号取消变异与候选漂移变异。
- **发现与修正**：
  1. 最后一席并发用例初版把第二个 Barrier 放在 `count_occupied` 之后，但两个线程预约同一课次时后到者停在课次行锁上到不了计数步骤，先手等满屏障超时直接失败：Barrier 移到幂等预查 `get_by_request` 之后——两个事务都已建立读取快照、尚未取任何业务锁，放行后败者在课次锁上等胜者提交，再靠计数的锁定当前读抛 `CapacityExceeded`。
  2. 并发同编号取消用例的 `lock_then_wait` 原本对该线程每次 `SessionRepository.lock` 都等待，而取消路径上 lock 至少被调两次（编排一次、领域服务状态检查一次），第二次进屏障已无对手，等满 60 秒超时：改为 `threading.local` done 标志，只在线程的首次调用处等待，事务重开再进 lock 不再等。
  3. 名为 `test_cancel_vs_entry_concurrent_one_wins` 的用例实际是顺序执行（直插入场记录后再取消），名字与执行方式不符：改名为 `test_cancel_rejected_after_entry`，起跑屏障全部补 60 秒超时。
  4. 本机 SQLite 跑不了的部分（唯一索引、CHECK 约束、复合外键）在种子直插上连环暴露：教训与会员归档单元相同——seed 的每条 INSERT 要逐列对照建表语句的约束，不只非空列；唯一键与复合外键在 SQLite 夹具上不生效，用例在 MySQL 上首跑才算数。
  5. 取消与创建并发用例的「book 胜出」分支最初不可达：课次容量由建表语句 CHECK 固定为 1（私教课一节一人），预置的一笔预约使 book 无论先后拿到课次锁都不可能成功——先拿锁在满员复核被拒，后拿锁读到已取消课次被拒，候选漂移重开连同新预约一起取消的结局从未发生。改为场景 B 不预置预约、课次 6 初始为空：book 先拿到课次锁时有席位可提交，取消侧重取候选发现漂移、回滚重开后把新预约一并取消；cancel 先拿到则 book 抛 `InvalidState`。其间一次尝试把种子容量改成 2 来腾席位，一轮运行里 9 个用例全部在预置数据处失败——3819 `course_sessions_chk_4`，容量 2 违反 CHECK (capacity = 1)，与实现无关；此后把种子逐列对照建表语句的全部 CHECK 复核一遍，确认再无违反。专用环境的运行记录不到这条用例两个结局里走到哪一支；「预约先提交、随后被重开一并取消」的最终状态由候选漂移用例确定性地断言。


### [2026-12-07] 排课、按请求编号核实与结束课次验证（COURSE-02、COURSE-10）
- **环境**：Windows 11，独立工作树（分支 `feat/course-sessions`，基于 dev `3402b40`）；解释器用主检出虚拟环境。MySQL 用例在 labs 推送测试通道执行。
- **准备**：Service 单测用类级替身仓储按模块替换构造符号，替身记录锁调用次序（`events == ["lock", "now"]` 断言全部业务锁取得后才生成当前时刻）；`payload_hash` 用测试内独立复算的规范载荷 SHA-256 与服务输出比对。Logic 单测仿 `test_member_logic.py`：伪装 1062 唯一冲突与 1213 死锁异常验证双事务回放、同编号重试一次与提交未知上报（`OutcomeUnknownError` 带 `request_id` 与 `record_id`）；排课与结束课次的 `log_failure` 保留已提交结果、业务错误不记日志各有用例。CLI 测试 `monkeypatch` 内置 `input`：排课每个输入位各来一次 `q` 断言 Logic 未被调用、排课打印请求编号且是标准 UUID、结束课次确认前先展示当前课次（「可用名额」出现两次）、拒绝确认不调 Logic；菜单可见性按标签集合断言（管理员三项、教练仅结束课次、会员与前台零项），避开管理员与教练菜单键位撞号。集成用例种子含第二管理员账号，教练统一用 20 号使教练身份权限成立；过去时刻用例动态取当前时刻前 25～26 小时防固定日期时间腐化。
- **单元**：`python -m unittest tests.unit.test_course_session_service tests.unit.test_course_session_logic` 66 项通过；`pytest tests/unit/test_course_session_cli.py tests/unit/test_course_catalog_cli.py tests/unit/test_menu_operations.py` 53 项；`tests/contracts` 12 项；`tests/api` 52 项；收尾全量 unit 1109 项通过、134 项按入口 deselect。
- **MySQL（labs）**：`tests/integration/test_course_sessions.py` 14 条（设计全清单）：持久化与操作记录、撞期与相邻时段可排、非整分钟与超模板时长拒绝、停用资源拒绝三态、模板改名不改课次快照、冲突检查忽略已取消课次、同一请求编号并发双事务回放胜者、并发撞期恰一胜者、排课对教练停用串行（恰一方成功且错误全为 `InvalidState`）、结算后结束课次（各预约终态、`updated_at` 刷新、`reserved` 拒绝且状态不变、教练仅限本课）、完成态并发幂等双方成功、按请求编号核实四角色可见性与取消记录、预约 CHECK 约束守住名额统计。结果：第 1 轮 12 过 1 败，第 2 轮 **13 条全部通过**（约 80 秒）。另一条不同模板、教练、场地并发排课都成功的用例（第 14 条）在提交 7236817 追加，在专用测试环境上的运行结果随全量套件运行记录。
- **并发用例修正与变异核对（提交 7218815）**：五条并发用例此前两个线程共用同一管理员，服务层 `verify_actor` 的账号行锁把第二个事务串行到第一个提交之后，用例没有测到并发。修正后跨资源排课、重叠排课与结束课次幂等一路 `ADMIN` 一路 `ADMIN2`（管理员无档案关联，不在账号行或档案行上排队）；同一请求编号回放按合同 12.7.2 保留同一操作者，docstring 写明被测保护是账号行锁串行；排课对停用教练排课侧 `ADMIN`、停用侧 `ADMIN2`。固定窗口：跨资源排课在 `SessionRepository.has_conflict` 返回后双方会合（都持间隙锁、都未写入）；排课对停用用第二个 Barrier——排课线程在 `has_conflict` 返回后等、停用线程在 `CoachRepository.lock` 调用前等，两条调用链都会经过教练锁包装，`threading.local` 里按线程角色区分等待点；重叠排课与结束课次幂等不需要窗口（资源行锁、课次行锁天然串行）。
- **变异核对（专用测试环境逐条单独跑）**：
  1. c1 禁用 `CourseLogic._create_session_once` 的 1213 重试（条件改恒假）→ 跨资源排课一方 `("error", StorageError("排课失败"))`，`["ok", "ok"]` 断言失败。
  2. c2 去掉 `CourseService.create_session` 开头的操作记录普通读与锁内锁定读两道回放 → 后到者走到撞期检查抛 `ScheduleConflict`，`assert status == "ok"` 失败。
  3. c3 `SessionRepository.has_conflict` 恒返回无撞期 → 两节都成功，`len(ok) == 1 and len(errors) == 1` 失败。
  4. c4 `SessionRepository.has_scheduled_for_coach` 恒返回无未结束课次 → 排课与停用都成功（出现「停用成功又有新排课」中间态），`len(created) + len(deactivated) == 1` 失败。
  5. c5 去掉 `complete_session` 的「已完成直接返回」分支——见下方「正式失败与根因」与修复条目。
- **正式失败与根因（产品代码缺陷，已修复）**：修正后的正式提交 7218815 在专用测试环境上 13 过 1 败（约 105 秒），失败为 `test_complete_session_idempotent_concurrent` 一方拿到 `scheduled`（`assert 'scheduled' == 'completed'`）。根因：两个管理员并发结束时，后到者的 `verify_actor` 先建立事务快照（课次尚为 scheduled），等到课次行锁后锁定当前读看到 completed 走幂等分支，分支内的 `sessions.get` 是普通一致性读、沿用先前快照，返回过时的 scheduled 视图，违背合同 13.2.4「课次已完成时返回当前 View」。旧版用例两线程同一管理员，账号行锁把后到者整个事务推迟到先者提交之后才开始（快照里已是 completed），该缺陷被空转用例掩盖。
- **幂等分支修复与补充验证（提交 fa4c716 + b59235e）**：修法为返回视图里课次自身字段取当前读——幂等分支的状态与更新时间取锁定行、占用数取开放预约的锁定当前读（复用既有的 `BookingRepository.count_open_for_session` 共享锁当前读计数，签到消课流程的锁模式不变），关联资料沿用事务快照；正常完成路径占用数取锁内开放预约检查的结论，不沿用 `set_status` 快照回读。不给课程、教练、场地行加锁，锁序不变。单元层：改写 `test_complete_session_idempotent_returns_current_view`（get 故意返回过时快照，断言 status/updated_at/occupied_count 取锁定行与锁定读）与 `test_complete_session_updates_status_only`（断言返回占用数 0 且不多查计数），本地变异（幂等分支临时改回 `return sessions.get(target_id)`）幂等用例以 `scheduled == completed` 失败，还原后 51 项单元通过。
  c5 变异核对（labs 单独跑该用例）：初版用例不固定时序窗口，变异连续两次存活（两次运行均通过）——旧用例「两个管理员并发」时后到者快照建立与先到者提交的先后仍是竞态，此前 7218815 的失败只是时序碰巧。给用例补固定窗口（提交 b59235e）：先到者写状态前等后到者快照建立（包装 `SessionRepository.set_status` + Barrier），后到者取锁前用独立连接轮询等先到者提交完成（包装 `SessionRepository.lock`）；重跑变异以 `assert 'scheduled' == 'completed'` 失败。修正后的完整文件在新 head b59235e 上 14 条全过（约 88 秒）。
- **占用计数复用既有共享锁方法（提交 ca7f49e）**：复核裁定 `count_open_for_session` 恢复原共享锁当前读版本（`with_for_update(read=True)`）——该方法本为签到消课流程重算余量而设，同课次并发签到在计数阶段靠共享锁并行；结束课次幂等分支只需要读到最新已提交版本，且事务已持有课次行锁，不新增等待与死锁路径。恢复后单元（排课 51 项 + 签到 66 项）与契约 12 项通过。恢复后的整文件复跑第一次出现 `test_concurrent_create_session_disjoint_resources_both_succeed` 失败（`['ok', 'error']`）：该用例靠 1213 死锁由 Logic 重试一次，输家重试后再撞即异常外溢，属概率性抖动，与本提交无关（该方法不在排课路径上；此前排他锁版本同用例的整文件运行也没出现过）。同一用例单独复跑通过，整文件复跑 14 条全过（约 85 秒）。
- **跨资源排课用例的重试节拍（提交 6831402）**：上面那次抖动的窗口在用例自身——屏障让双方都持有很宽的间隙锁后互挡，败者回滚立刻重试时，胜者可能还停在二级索引的插入阶段（已插聚簇行与教练索引项、未插场地索引项），败者重试的锁定读又在相邻间隙加锁，双方再次互挡，第二次 1213 就没有重试机会了。修法是给重试加节拍：两个线程的工作函数都包 `try/finally` 置同一个 `threading.Event`，会话工厂包一层按线程计数（`threading.local`），同线程第二次及以后取会话前 `event.wait(timeout=60)`，超时抛 `AssertionError("另一线程未在限时内结束")`；重试因此不再与对方的事务重叠，断言保持 `["ok", "ok"]`、重试次数不变。验证：`-k disjoint_resources` 在专用测试环境连续 3 次运行全部通过（第一次约 90 秒、第二次约 79 秒、第三次约 76 秒，服务器报告文件名 `<时间戳>-<审计标签>-subset.log`，标签含单元代号）；变异核对把 `_create_session_once` 的重试初值临时改为 `False`（不重试）再跑同一子集，以 `AssertionError: assert ['ok', 'error'] == ['ok', 'ok']` 失败（败者首次尝试即抛 `StorageError("排课失败")`），证明用例守护的是重试路径；还原后回到正式提交。
- **发现与修正**：
  1. labs 第 1 轮失败定位到测试自身：`test_create_session_rejects_when_time_gap_differs_from_course` 用 60 分 1 秒（非整分钟差）构造输入，被输入预校验「起止时间差必须是整分钟且等于模板时长」拦截，用例却断言锁内复核消息「起止时间差必须等于模板时长」——两条真实校验消息不同、路径不同，单元测试只覆盖了锁内复核路径所以本机全绿。修正为两条断言各测一条路径（非整分钟差 → 输入校验；90 分钟整分钟差 → 锁内复核）。
  2. 排课幂等回放的 Logic 单测初版用 `instances[0]` 断言目录仓储未被实例化，回放路径确实不实例化任何仓储，改为断言 `instances == []`。
  3. 管理员菜单键 9 是课程模板详情、教练菜单键 9 是结束课次，键位排他断言在跨角色参数化下不成立，菜单断言改为按标签集合。
  4. 已知基线 `test_mysql_cli_reaches_login_and_exits`（周期任务回调占位）不在本子集，不受影响。


### [2026-12-07] PR #40 第一轮审计五条修正的验证
- **环境**：Windows 11，独立工作树（分支 `feat/coach-course-catalog`，基线 `3402b40`）；解释器用主检出虚拟环境。本机无 MySQL，集成用例在专用测试环境（labs，真实 MySQL 8.4）运行。
- **单元与 CLI**：四个受影响模块 `python -m unittest tests.unit.test_course_logic tests.unit.test_coach_service tests.unit.test_course_service tests.unit.test_room_service` 85 项通过（新增创建提交未知带编号 1 项、同状态返回锁定行 3 项并改写旧同状态用例、窗口 UTC 比较 1 项）；`pytest tests/unit/test_course_catalog_cli.py -q` 28 项通过（新增 3 项：`9999-12-31` 作范围终点可用、单日无次日经操作边界提示输入错误、处理器层抛 `InvalidInputError`）。收尾 `python -m src.cmd.test unit` 全量通过。
- **固定服务时钟的原因**：会员可见性以「课次开始晚于服务当前时刻」判定，`get_session` 与 `list_sessions` 都调用 `course_service` 模块内的 `datetime.now(timezone.utc)`；固定日期的种子课次不固定时钟，用例会在种子日期过后随真实时间失效（集成的 12-20、12-25 课次与单元的 2027-01-01 课次）。修正后把 `course_service.datetime` 固定到种子时刻之间：集成 `FROZEN_NOW = 2026-12-10 12:00 UTC`（晚于「过去课次」12-02、早于被测未来课次 12-20 与 12-25，`tests/support/clock.py` 新增参数化替身 `utc_clock_at`）；单元固定在 2026-12-15，介于 `NOW`（已开始）与 `FUTURE`（未开始）之间。「固定时刻之后才可见 / 之前不可见」的对照断言由既有断言覆盖：集成里 99（固定时刻后）会员可见、100（固定时刻前）会员不可见，单元里 `FUTURE` 可见、`NOW` 不可见，无需重复补。
- **变异核对**：逐处还原修正前写法后对应用例均以断言失败的方式失败——创建回 `raise` 不带编号 → `record_id None != 9`；三服务同状态回读 `get()` → 返回旧快照名称；窗口按墙上时间比较 → 跨 fold 合法窗口被 `InvalidInputError` 打断；CLI 还原整窗换算与无保护的次日加法 → 三项日期用例因 `OverflowError` 失败；单元固定时刻改到 `FUTURE` 之后（等效变异，证明测试时钟而非真实时间驱动断言）→ 会员可见分支抛 `NotFoundError`。还原修正后全部通过。
- **专用测试环境结果**：全套 `all` 模式在提交 `773ca83` 上 1171 项中 1170 项通过、1 项失败（已知基线 `test_mysql_cli_reaches_login_and_exits`，周期任务回调占位），用时 787 秒，报告 `20261206-184824-course-r1-773ca83.log`。其中 `tests/integration/test_course_catalog.py` 两条改时钟的用例（`counts_occupied`、`member_scope`）通过：会员可见性断言（99 可见、100 不可见、详情可见）由固定时刻驱动，与运行日期无关。



### [2026-12-07] 教练、课程模板与场地管理及课次查询验证

- **环境**：Windows 11，独立工作树（分支 `feat/coach-course-catalog`，基于 dev `87e63ef`）；解释器用主检出虚拟环境。MySQL 用例在 labs 推送测试通道执行。
- **准备**：Service / Logic 单测用类级替身替换仓储（`patch.object` 按模块替换构造符号），服务替身按预设脚本逐次返回或抛异常，用于断言锁序调用次序（`["lock", "update"]`、非法参数不触达仓储）；Logic 测试仿 `test_member_logic.py` 捕获事务参数（`record_id` 只在修改与启停传入）与日志字段。CLI 测试仿 `test_measurement_cli.py`，`monkeypatch` 掉 `builtins.input`，重点覆盖取消路径不调用 Logic、确认拒绝不写数据、翻页沿用同一筛选、场地详情的本地日期换算（Asia/Shanghai 12-02 → UTC 12-01 16:00 到 12-02 16:00 窗口）。
- **单元**：`python -m unittest tests.unit.test_coach_service tests.unit.test_room_service tests.unit.test_course_service tests.unit.test_course_logic` 83 项通过；`pytest tests/unit/test_course_catalog_cli.py -q` 25 项；`test_menu_operations.py` 17 项（枚举引用与两层核对）；`pytest tests/contracts` 12 项（后端合同 9 项，另含外键、索引两条 SQL 合同文件）；`tests/api` 52 项；收尾 `src.cmd.test unit` 全量通过：1013 项通过、115 项按入口 deselect（MySQL 用例只在 mysql 入口跑）
- **MySQL（labs）**：`tests/integration/test_course_catalog.py` 20 条，覆盖持久化回读、校验失败保留原值、停用检查拒绝与通过两态、归档模板课次仍可查询、修改模板不改课次快照列与起止、修改场地不改课次关联与起止、`occupied_count` 统计 `reserved`/`checked_in`、会员过去课 `NotFoundError`、教练范围覆盖查询参数、`starts_at ASC, id ASC` 稳定分页、停用只改 `is_active` 不删历史、目录关键词按字面匹配 `%` 与 `_`、三张基础表的 CHECK 约束拒绝非法行、锁定读不沿用先前快照。结果：20 条全部通过（1 分 26 秒）。此前五轮记录：第 1 轮种子漏 INSERT coaches 全部外键失败；第 2 轮 `_utc_now` 的 `datetime.timezone` 引用错误使写路径全部崩溃（单元替身不触达该函数，真实数据库才暴露）；第 3 轮 12 通过 4 失败（种子默认启用资源使列表断言过严、预约缺签到与结束时刻违反表约束、课次排给他人教练、并发用例在持锁期间让另一连接插入被间隙锁阻塞）；第 4 轮 14 通过 2 失败（三条预约同一会员违反唯一键、教练范围期望漏掉本人历史课次）；第 5 轮 16 条全部通过并修正教练查询的教练编号覆盖语义（透传与合同矛盾）。并发用例其后按审计意见重写为同一事务先普通读建快照再锁定读，并补快照不变、LIKE 转义与 CHECK 用例各两条后重跑；变异自检：临时去掉停用检查的 `FOR UPDATE` 后并发用例失败（未抛 InvalidState），恢复后通过，证明用例能区分锁定读与快照读。
- **发现与修正**：
  1. Logic 测试初版在子测试间复用同一 `logged` 列表导致累积断言失败：断言前清空；同类问题也出现在按方向记日志的两步用例。
  2. CLI 测试初版用 admin 角色跑「空列表占位符」用例，多问了一次筛选确认导致输入序列错位：改用 member 角色（非管理员不问筛选）。
  3. CSV 更新脚本初版把备注列当作第 9 列（实际第 8 列，第 9 列是层级），断言失败在写文件前发现，未损坏文件；重跑时补 BOM / LF / 224 行 × 12 列断言。


### [2026-12-07] 测试连接池的会话级设置泄漏修复与验证

- **环境**：Windows 11，独立工作树（分支 `fix/test-pool-session-settings`，基于 `e1e38a0`）；解释器为项目虚拟环境；MySQL 集成用例在专用测试环境（labs）的 MySQL 8.4 上运行。
- **现象**：产品基线分支（`feat/product-base`）新增的行锁用例 `test_lock_blocks_second_connection_until_first_commits` 断言「第一连接持锁期间第二连接的锁定读一直等待」，全套运行中 4 个参数化用例的第二连接都以 `OperationalError` 提前结束。在用例里取出异常并打印会话变量后确认：第二连接的 `@@session.innodb_lock_wait_timeout` 是 1、全局值是 50，异常是 `1205 Lock wait timeout exceeded`。
- **根因**：`tests/integration/` 下 5 个并发用例（`test_course_tags.py`、`test_measurements.py`、`test_reviews.py`、`test_notifications.py`、`test_attendance_closeout.py`）为了观察锁等待超时，在从连接池取出的连接上执行 `SET SESSION innodb_lock_wait_timeout = 1`；用例结束后连接原样回到池里，会话级设置留在连接上，下一个取到这条连接的用例继承 1 秒的锁等待超时。连接按先进先出分发，哪条连接被哪个用例取到取决于此前所有用例的使用顺序，所以既有全套时而通过、时而失败。
- **修复**：`tests/support/mysql.py` 的 `mysql_engine` fixture 给测试引擎注册 `checkin` 监听，连接归还时执行 `SET SESSION innodb_lock_wait_timeout = DEFAULT`；连接已经断开时恢复失败被忽略，池在下一次取出时丢弃并重建这条连接。新增 `tests/integration/test_session_settings.py` 守护：在一条连接上把超时改成 1 并归还，再把池里的空闲连接全部取出，逐条断言等于全局值。
- **审计后补充**（提交 `525024f`）：连接被池判定失效后，SQLAlchemy 调用 `checkin` 监听时传入的连接为空，监听原先直接调用 `cursor()` 会抛 `AttributeError`；现在空连接直接返回，池在下一次取出时重建这条连接。监听从 fixture 内部提到模块级，新增 `tests/unit/test_mysql_engine_hygiene.py` 3 条替身用例（空连接跳过、只恢复 `innodb_lock_wait_timeout` 并关闭游标、断连时容忍）。恢复范围只有 `innodb_lock_wait_timeout` 一项，`tests/README.md` 已写明。
- **验证**：专用测试环境子集（`-k "session_setting or lock"`，含守护用例与 3 个设置短超时的并发用例）：只有守护用例、不加修复时 **1 失败（`assert 1 == 50`）、3 通过**；加上修复 **4 通过**。全套（`all` 模式）：对 `2d439a0` 运行 **1039 通过、1 失败**，691 秒；唯一失败是已知基线 `test_mysql_cli_reaches_login_and_exits`（`bash /tmp/gym-audit-run.sh 2d439a0 test-pool all ''`，报告落盘服务器报告目录）。审计补充后（提交 `525024f`）：`python -B -X utf8 -m src.cmd.test unit` 942 passed（新增 3 条）；去掉空连接分支后新用例以 `AttributeError` 失败，还原后通过；全套 1042 通过、1 失败（已知基线），658 秒。


### [2026-12-06] 会员归档恢复与 CLI 会员菜单验证（MEM-01～04、MEM-06）

- **环境**：Windows 11，独立工作树（分支 `feat/member-archive`，基于 `87e63ef`）；解释器为项目虚拟环境；单元与 CLI 用例本机运行，MySQL 集成用例在专用测试环境（labs）的 MySQL 上运行。
- **单元**：`python -m unittest tests.unit.db.test_member_repo tests.unit.test_member_service tests.unit.test_member_logic`，106 项通过（新增 service `SetMemberStatusTest` 8 项、repo `SetStatusTest` 4 项并删除占位用例、logic `SetMemberStatusTest` 6 项）。覆盖：管理员归档与恢复的参数与返回、前台教练会员（含档案关联的会员本人）被拒、编号与状态值在触库前校验、同状态幂等返回、UPDATE 三列绑定与按主键回读、恢复绑定空归档时刻、行消失抛 `StorageError`、事务带 record_id、方向日志、业务异常不记日志。
- **CLI 交互**：新建 `tests/unit/test_member_cli.py` 17 项通过（Mock 用例入口 + 模拟输入）。覆盖：建档打印请求编号（标准小写 UUID）与会员编号、空姓名重输、确认不通过不调 Logic、详情与查询入口提示行、列表筛选跨页保持、会员角色免问编号、修改先展示当前值、归档与恢复两条流、菜单按角色可见项与连续编号。
- **菜单与合同核对**：`tests/unit/test_menu_operations.py` 17 项、`tests/contracts` 12 项、`pytest tests/api/test_members.py` 30 项通过——会员 Web API 回归不受影响（本单元不改 `src/web`）。
- **MySQL 集成**：`tests/integration/test_member_profile.py` 新增 5 项（文件共 9 项）：归档写入满足 `ck_members_archive_state` 且恢复清空、非管理员与非法输入在真实库上被拒且不落库、归档前后预约卡课包收款逐行一致、两线程并发归档与改资料无死锁无丢失更新、重复归档归档时刻不刷新。专用测试环境按 `-k member_profile` 子集运行：首次对 `1bc2562` 跑 8 过 1 败，修正 seed 后对 `e3d2690` 重跑 **9 项全部通过**（`bash /tmp/gym-audit-run.sh <提交> be5-e3d2690 mysql '-k member_profile'`，约 80 秒，报告落盘服务器报告目录）。已知基线 `test_mysql_cli_reaches_login_and_exits` 不在本子集，不受影响。
- **发现与修正**：仓储替身的行工厂补了状态与归档时刻参数（归档用例要预置 archived 行）；logic 替身补 `set_member_status` 记录调用；测试里生成归档时刻的断言改用「提交前后区间」而不是替身时钟（服务层 datetime 为方法内局部导入，patch 模块属性打不中）；预置课次的 INSERT 漏了 `course_sessions.capacity`（非空无默认列），首次 labs 运行触发 MySQL 1364 使关联数据保留用例失败，补 `capacity=1` 后通过——教训：本机跑不了 MySQL 时，seed 的每条 INSERT 要逐列对照建表语句里的非空无默认列。


### [2026-11-30] 会员建档页验证（FE-MEM-01）

- **环境**：Windows 11，独立工作树（分支 `feat/frontend-member-create`，基于 `feat/frontend-member-detail` 的 `8a71adc` 开发，负责人复审后 rebase 到 `39ad15d`，合并前再 rebase 到 `d6e4c1b`（详情页分支挪到 dev 之后），PR #26 合并后再 rebase 到 dev 的 `53e9781`，计数为最后一次 rebase 后的实测）。前端 Node 25.2.1、Vitest 4.1.12（jsdom），Playwright 1.57 用 Edge 通道（`PLAYWRIGHT_CHANNEL=msedge`）；跑浏览器测试前用 `netstat -ano | grep :5173` 确认端口空闲，不复用别的工作树起的服务。
- **准备**：页面单元测试用 `createMemoryHistory` 加 `RouterView` 挂载建档页（`onBeforeRouteLeave` 要经路由渲染才生效），`provide` `memberApiKey`（`createMember` / `getMemberByRequest` 的 `vi.fn()`）与应用上下文替身（`auth`、`fatalMessage`、`pendingCommands`、`pendingSpecs`）；模拟“刷新后已有记录”就在创建 store 前往 `sessionStorage` 写种子记录，模拟存储写入失败就传入 `setItem` 抛 `QuotaExceededError` 的 `Storage` 实现；jsdom 没实现 `<dialog>` 的 `showModal` / `close`，`beforeAll` 打桩。浏览器测试用 `page.route()` 拦截 `POST /api/members`（与列表共用路径，按 `route.request().method()` 区分）和 `/api/members/by-request/{requestId}`，从 `sessionStorage` 读回待核实记录的键名核对重试是否复用编号。
- **前端单元**：`npx vitest run`，19 个文件 168 项通过（基线 107；新增 `pending-commands` 15、`requests` 9、`member-validation` 5、`form-components` 9、`member-create-page` 16，`api` / `members-api` / `application` 各补 2 / 3 / 1，`shell` 补 1）。覆盖：存储的启动加载、按账号隔离、坏键与七种损坏记录忽略、保存与清除同步、写入失败上抛、清除失败不中断、按时间排序；编号格式与无 `crypto.randomUUID` 的回退生成；码点长度、空白修剪、`null` 电话；页面状态机空闲 → 提交中 → 成功 / 422 行内 / 422 表单级 / 503 `verify` 自动核实 / 结果未知 + 核实 404 的待核实面板 → 同编号重试 / 核实 409、403、200 / 刷新恢复 / 别的账号不接管 / 401 与 503 `exit` 记录保留 / 存储不可用 / 离开确认 / 接口适配之外抛出的异常不卡在「正在…」。
- **前端构建**：`npm run build`（`vue-tsc --noEmit` 加 `vite build`）通过，建档页是独立的懒加载块。
- **前端浏览器（模拟响应）**：`PLAYWRIGHT_CHANNEL=msedge npm run test:e2e -- --workers=1`，43 项通过（基线 34；新增 `member-create.spec.ts` 8 项与 `design-system.spec.ts` 建档页布局 1 项）：成功与继续建档（两次 POST 编号不同、留空电话显式 `null`）、422 字段错误行内显示与修正后换新编号、503 `verify` 自动按同一编号核实、POST 中断后核实 404 的待核实面板与同编号同请求体重试、刷新后列表页横幅与「去处理」、核实 409、空姓名不发请求与离开确认对话框（继续填写 / Esc / 放弃）、管理员返回入口与记录归属账号 4；建档页 1440 / 390 宽无横向滚动、一个 `h1` 与一个主按钮、控件 ≥ 44px、字段「标签 → 帮助 → 输入」上下排布且左缘对齐、提示条与输入框同宽，字段说明 / 错误行 / 待核实提示条在浅色与深色下对比度 ≥ 4.5:1。
- **发现与修正**：
  1. 首次提交时按钮区显示成了待核实面板的「查询建档结果 / 按原内容重试」（布局按 `record` 是否存在判断）：引入 `panel` 状态，只有结果未知或接管已有记录时才进面板布局；由「提交中」用例暴露。
  2. 前端校验的错误说明在用户改动输入后不消失，要到下次提交才清（浏览器测试「离开确认」用例暴露）：加 `watch` 在字段变化时清掉该字段的错误，表单顶部说明留到下次提交。
  3. `UUID_PATTERN` 原本只接受 v4，而后端 `normalize_request_id` 版本不限；对齐后端规则，否则刷新后恢复的记录可能因编号被拒而无法核实。
  4. 测试写法：`vi.spyOn(sessionStorage, 'setItem')` 在 jsdom 里不生效（`Storage` 是 Proxy），改为传自定义 `Storage`；`ConfirmDialog` 用 `setProps({ open: true })` 重开无效（prop 一直是 `true`，`watch` 不触发），改用宿主组件走 `v-model:open`；Playwright 的 `boundingBox()` 对不存在的元素会等到超时，先 `count()` 再取位置。
  5. 负责人复审修正（rebase 到 `39ad15d` 之后）：外壳判断「建档页不显示横幅」时直接 import 了会员领域的路径常量，改为 `app/pendingOperations.ts` 提供 `isPendingHandler(path)` 按登记表里的处理页路径判断，外壳不再直接依赖功能域；进入页面时只接管 `create_member` 的记录（原来取 `listFor(owner)[0]`，操作多起来会接错）；`send` / `verify` 遇到不是 `ApiError` 的异常时直接 `return`，会停在「正在建档…」/「正在查询…」，改为分别进待核实面板与说明暂时无法查询，补单元测试 1 项（rebase 到 `39ad15d` 后重跑：Vitest 157、`vue-tsc`、`npm run build`、Edge Playwright 41 全部通过）。
  6. rebase 到 `d6e4c1b` 后，dev 新增的外壳抽屉用例要挂载 `App`，`shell.test.ts` 的应用上下文替身没有 `pendingCommands`，外壳横幅读 `listFor` 时报错：替身补一个恒为空的存储。重跑 Vitest 161、`vue-tsc`、`npm run build`、Edge Playwright 42 全部通过。
  7. PR #26（含审计修正）合并后再 rebase 到 dev 的 `53e9781`：代码无冲突，详情页两边的改动（刷新失败保留资料、会员卡抽成 `MemberCard` 组件）自动合并；`docs/architecture/frontend.md` 第 8 节、`frontend/README.md` 浏览器测试段、`frontend/tests/README.md` 三处冲突按两边内容合并。重跑 Vitest 163（19 个文件）、`vue-tsc`、`npm run build`、Edge Playwright 43 全部通过。
  8. PR #30 审计修正（CodeRabbit 五条 Minor）：① 外壳判断处理页用地址栏字符串精确比较，带尾斜杠的 `/front/members/new/` 会把横幅叠在待核实面板上方，改为按路由记录（`route.matched` 叶子的 `path`）比较；② 提交在途时离开页面，新实例按 404 停在待核实面板，旧实例的请求随后成功却从共享存储删掉记录，刷新后记录与表单都没了，再提交会重复建档——改为页面卸载后请求成功时不清除记录（列表缓存照样失效），回到建档页时按编号查到这次成功；③ `POST` 与核实 `GET` 的 2xx 响应体没校验，空响应体会先删记录再带着它进成功态——加 `isMemberView`（编号、姓名、联系方式、状态、三个时间的形状），`send()` 与 `verify()` 都在 `confirmed()` 之前校验，不通过按结果未知处理；④ `isMemberInput` 只看原始长度，`{ name: '   ', phone: null }` 能通过并原样重试——改为读回的值必须原样通过 `normalizeMemberInput`；⑤ `design-system.spec.ts` 里待核实提示条的对比度对着表单卡片底色量，改为对着提示条自己的 `--warn-bg`。每条都做了变异核对（改回旧逻辑时对应用例失败）。重跑 Vitest 19 个文件 168 项、`npm run build`、Edge Playwright 43 项全部通过；这次 e2e 先起 `npm run dev` 再跑，避免 Playwright 自带的服务器中途退出。
- **未运行**：真实 API 联调 0 项（本轮按任务范围只做前端模拟验证，未启动后端与数据库）；Chromium 通道未验证。

### [2026-11-30] 会员详情页验证（FE-MEM-04）

- **环境**：同上一条（Windows 11，Node 25.2.1，Playwright 1.57 Edge 通道，主检出 `.venv`）；分支 `feat/frontend-member-detail`，基于 `feat/frontend-design-system`（`3317046`）。
- **前端单元**：`npx vitest run`，14 个文件 98 项通过（基线 90，新增 `member-detail-page.test.ts` 8 项）；`members-api.test.ts` 补 `getMember` 带取消信号的断言，`navigation.test.ts` 的已实现入口期望加上会员的 `/profile`。
- **前端构建**：`npm run build` 通过，详情页是独立的懒加载块。
- **前端浏览器（模拟响应）**：`PLAYWRIGHT_CHANNEL=msedge npm run test:e2e -- --workers=1`，31 项通过（基线 25，新增 `member-detail.spec.ts` 5 项与 `design-system.spec.ts` 详情布局 1 项）：从列表点行进入详情、浏览器后退后地址栏筛选仍在、404 与返回入口、加载失败与重试、会员 `/profile`、非法编号零请求；详情页在 1440 / 390 宽下无横向滚动、一个 `h1`、一个主按钮、按钮 ≥ 44px，会员卡 320 × 200 与键值面板并排或折成单列、关联业务两列或单列、每行 ≥ 56px。
- **后端**：本分支未改后端代码；`pytest tests/api -q` 重跑 52 项通过。
- **发现与修正**：`shell.spec.ts` 点“我的资料”的用例原本靠 Vite 代理失败落到占位断言，详情页接入后会真的请求 `/api/members/<编号>`；给该用例补 `page.route` 拦截并断言会员卡出现。
- **PR #26 审计修正**（CodeRabbit 两条 Minor）：① 详情页已有资料后后台刷新失败时，模板把错误分支排在数据分支之前，整块换成错误页；改为只在没有任何资料时用替换式错误态，刷新失败保留资料并在上方显示“会员资料刷新失败”与重试，刷新时改回 404 仍按“没有找到这名会员”处理。补 Vitest 2 项（先成功再刷新失败：详情仍在、出现提示、重试后撤掉；刷新 404）与 Playwright 1 项（`page.clock.install()` 后推进 31 秒让数据过期——应用给查询设了 30 秒过期时间，30 秒内窗口重新可见不会刷新——再派发 `visibilitychange` 触发后台刷新）。② 单元与浏览器测试固定在 UTC+8 时区运行：`vitest.config.ts` 设 `test.env.TZ`，`playwright.config.ts` 设 `timezoneId`，夹具注释同步；实际验证过配置生效——临时改成 Pacific/Auckland 时单测的建档日期断言变成 10-20，改成 America/Sao_Paulo 时浏览器断言变成 10-18。修正后重跑：Vitest 14 个文件 107 项、`npm run build`、Edge Playwright 34 项全部通过。
- **未运行**：真实 API 联调 0 项（本机无 MySQL）；Chromium 通道未验证。

### [2026-11-30] PR #25 第二轮审计意见修正与复核

- **环境**：Windows 11，临时工作树 `cs2-group3-se-design`（分支 `feat/frontend-design-system`，rebase 到 `6a3868e` 后的 `ec336de` 之上），Node 25.2.1，Playwright 1.57 用 Edge 通道。CodeRabbit 在 rebase 后的 head 上 `full review` 给出 5 条意见，逐条核对都成立。
- **外壳**：
  1. 390px 打开抽屉再放大到 1440px，`menuOpen` 仍为 `true`：桌面布局下侧栏常驻、遮罩与菜单按钮隐藏，但主区一直 `inert`。监听 `matchMedia('(min-width: 1024px)')` 的 `change`，进入桌面布局时 `closeMenu(false)`，卸载时移除监听。单元用例用可控制的 `matchMedia` 替身挂载 `App.vue`：打开抽屉后主区 `inert`，触发断点变化后撤掉且 `is-open` 移除，没有抽屉时再触发无副作用，卸载后监听集合为空（jsdom 没有 `inert` 的反射，断言同时认 HTML 属性）。浏览器用例在真实渲染上放大视口后核对菜单按钮与遮罩隐藏、主区 `inert` 为 `false`、筛选框能获得焦点。
- **样式与无障碍**：
  2. 窄屏（≤719px）`.data thead { display: none }` 让表头离开无障碍树，单元格没有 `aria-label`。改为对 `th` 做视觉隐藏（1px 盒、`clip`），`thead` 没有在流内容、高度为 0，Playwright 仍判为隐藏；`page.getByRole('columnheader', { name: '姓名' })` 在 390px 下计数为 1，说明 Chromium 在 `tr` 改为 `grid`、`td` 改为 `block` 后仍保留表格语义。`design-tokens.test.ts` 读取 `styles.css` 的窄屏段，断言不再出现 `display: none`、表头规则含 `position: absolute` 与 `clip`。
- **会员列表页**：
  3. 只按状态筛选、输入未提交的关键词再点「清除筛选」：`keyword` / `memberId` props 不变、`watch` 不触发，输入框留着「Bob」。清除处理先清空两个草稿再 emit。单元用例从 `?status=active` 挂载，输入后清除，断言输入框为空、地址栏为空、摘要为「未筛选」。
  4. `keepPreviousData` 期间记分牌显示上一查询的 `total`，与新的筛选摘要并排（筛选无结果后清除筛选会显示「0 位会员 | 未筛选」）。总数改绑 `settled && data ? data.total : null`，占位期间记分牌给骨架条；后台刷新期间 `settled` 为真、总数保留（既有用例已断言刷新失败时总数仍为 3）。在既有「筛选无结果后清除筛选」用例里补断言：占位期间 2 个骨架条、没有 `.board__big`，数据到达后总数为 3。
  5. 两条会员列表路由共用查询键，退回到越界页时挂载即命中缓存的空结果，`watch(data)` 不触发，页面停在「正在回到第 1 页」。加 `{ immediate: true }`，保留 `settled` 守卫。单元用例先用管理员路由在第 3 页缓存空结果并卸载，再用同一 QueryClient 在 `/front/members?page=3` 挂载，断言地址栏回到 `{}`、不显示越界空状态。
- **变异核对**：去掉 `immediate` → 用例 5 失败；总数改回 `data?.total ?? null` → 用例 4 的骨架断言失败；清除筛选改回直接 emit → 用例 3 失败；去掉断点监听 → 用例 1 失败。四处各只挂一项，均已恢复。
- **结果**：`npx vitest run` 13 个文件 97 项通过（新增 3 项：清除草稿、命中缓存空页、抽屉断点；既有用例补断言）；`npm run build` 通过；`PLAYWRIGHT_CHANNEL=msedge npx playwright test --workers=1` 27 项通过（新增 1 项，390px 布局用例补列标题角色断言）。
- **未运行**：没有改后端，未跑 pytest 与 MySQL 集成；真实 API 联调 0 项；Chromium 通道未验证。

### [2026-11-30] PR #25 审计意见修正与复核（设计系统、外壳与会员列表页）

- **环境**：Windows 11，临时工作树（分支 `feat/frontend-design-system`，基于 `3317046`），Node 25.2.1、npm 11.6.2，Playwright 1.57 用 Edge 通道。7 条意见逐条核对后都成立，修正与对应验证如下。
- **外壳与路由**：
  1. 窄屏抽屉打开期间 Tab 仍能走到背景控件：内容区加 `inert`，Tab 与 Shift+Tab 在抽屉链接之间循环，Esc 关闭后焦点回到菜单按钮。关闭时要等一帧再聚焦，否则菜单按钮还在 `inert` 子树里拿不到焦点。浏览器用例核对：打开前内容区没有 `inert`，打开后有；对背景里的退出按钮调用 `focus()` 无效；Shift+Tab 从第一个导航项退到品牌链接、再退绕到最后一个，Tab 从最后一个绕回品牌链接；Esc 后菜单按钮获得焦点、`inert` 撤掉。
  2. `/forbidden`、`/service-unavailable` 与未匹配路由没有 `meta.title`，页面没有 `h1`：补上标题（无权访问 / 服务暂时不可用 / 页面不存在）；已登录走外壳时顶栏 `h1` 显示标题，未登录没有外壳时在内容区渲染只给读屏软件的 `h1`。用例按标题级别分别断言 `h1` 与状态卡的 `h2`。
  3. `.content:focus-visible { outline: none }` 让「跳转到内容」的落点没有焦点环：改为 2px 环画在内侧（贴着视口边缘不被裁掉）。用例在跳转链接上按回车后断言 `#main-content` 获得焦点且环为 2px 实线。
- **会员列表页**（单元测试用 QueryClient 直接触发后台刷新，覆盖三条分支）：
  4. 已有数据时后台刷新失败，整页换成错误态、表格与分页消失：只有当前查询还没有自己的结果时才用替换式错误态；已有结果时保留表格与分页，在上方补「会员列表刷新失败」与「重试」，重试成功后撤掉。
  5. 筛选无结果后清除筛选，占位的空结果触发「还没有会员档案」：空状态只对当前查询自己的完整结果下结论，占位期间渲染空表格并显示「正在更新…」，主按钮仍只有筛选条上的「建档」。
  6. 监听 `[data, list]` 时占位的空数据加旧页码会抢在加载前改写地址栏：只监听 `data`，页码从当前查询读，并且只在完整结果上判断越界。用例先让筛选无结果，再退到没有缓存的第 3 页：请求挂起期间地址栏保持 `page=3`，拿到完整的空结果后才回到第 1 页。
- **文档**：`docs/README.md` 的状态句原写「CLI 与 Web 入口待接入」；核对 `src/web/main.py` 已注册会员路由、`src/cli/` 没有建档入口后，改为「已接入 Web 路由，CLI 入口待接入」。`frontend.md`、`frontend/README.md`、`frontend/tests/README.md` 同步上述行为与计数。
- **结果**：`npx vitest run` 13 个文件 93 项通过（列表页新增 3 项，「加载失败」用例补断言替换式错误态下没有表格）；`npm run build` 通过；`PLAYWRIGHT_CHANNEL=msedge npm run test:e2e -- --workers=1` 26 项通过（新增 1 项，3 个既有用例补状态页标题与落点焦点环断言）；在最终文件状态上重跑一遍结果相同。
- **未运行**：本次没有改后端（`src/web`、`tests/api` 未动），未跑 pytest 与 MySQL 集成；真实 API 联调 0 项；Chromium 通道未验证。

### [2026-11-30] 设计系统与会员列表页验证（FE-SYS-01/02、FE-MEM-02、API-03 会员路由）

- **环境**：Windows 11，独立工作树（分支 `feat/frontend-design-system`，基于 `dev`）。前端 Node 25.2.1、npm 11.6.2，Playwright 1.57 用 Edge 通道（`PLAYWRIGHT_CHANNEL=msedge`，本机未安装 Chromium）；后端用主检出的 `.venv`（Python 3.13.9、pytest 8.4.2）。
- **原型侧**：用本地脚本（未入库）对最终原型测得 1440 / 390 宽下无横向滚动、行高 48、表头 40、控件 44、分段项 42、每页一个 `h1`；对比度按 WCAG 2.x 公式算浅色主体、炭黑面、深色主题三组共 72 对配对全部达标（最低是成功提示条左条 3.77:1，图形要求 3:1；悬停行上的「有效」徽章 4.80:1）。
- **前端单元**：`frontend/` 下 `npx vitest run`，13 个文件 90 项通过（本轮新增 `pagination-bar.test.ts` 5 项、`design-tokens.test.ts` 2 项，列表页回退第 1 页、接口取消信号、关键字去空白各 1 项；外壳与列表页的既有断言随类名调整）。
- **前端构建**：`npm run build`（`vue-tsc --noEmit` 加 `vite build`）通过，产物含 Barlow Condensed 四个字体文件（woff2 每个约 22 KB）。
- **前端浏览器（模拟响应）**：`PLAYWRIGHT_CHANNEL=msedge npm run test:e2e -- --workers=1`，25 项通过（基线 11 项，新增 14 项 `design-system.spec.ts`）：1440 / 1024 / 390 三种宽度下无横向滚动、每页一个 `h1`、行高 48 / 表头 40、按钮 / 输入框 / 下拉 / 分页按钮 / 导航项 ≥ 44px、分段项 ≥ 42px、侧栏常驻或收进抽屉；记分牌的总数、页码、筛选摘要与加载骨架条；一页只有一个主按钮；跳到内容链接、侧栏当前项与表格行的焦点环，炭黑侧栏与登录页左栏的焦点环用青柠且按公式对底色 ≥ 3:1；浅色与深色主题各 14 对配对的计算对比度 ≥ 4.5:1；`prefers-reduced-motion` 下过渡为 `0s`、旋转圈无动画；窄屏抽屉的 `aria-expanded`、焦点移入与归还、Esc 与路由变化关闭；字体随包且页面无外部请求。
- **后端（模拟 Logic）**：工作树根目录 `python -B -X utf8 -m pytest tests/api -q`，52 项通过（含 `tests/api/test_members.py` 30 项）。
- **发现与修正**：
  1. `toHaveText('位')` 读到「位会员」：`toHaveText` 比较的是 `textContent`，包含 `display: none` 的 `.board__unit-extra`（只在窄屏显示的「会员」）；改用 `{ useInnerText: true }`。
  2. 「筛选无结果时没有主按钮」的断言与定案相反：筛选条上的「建档」在筛选无结果时保持主按钮，只有空库且无筛选时才降为次按钮；按定案修正断言。
  3. 「正在更新…」不可见：它放在 `.sheet` 内，而 `.sheet` 为了圆角 `overflow: hidden`，`top: -22px` 的提示被裁掉。把提示移到外层 `.table-block`（`position: relative`），`.sheet` 只包表格。
  4. 扣住「第二次请求」的用例找不到 `.updating`：同一接口先后注册两个 `page.route()` 时后注册的先匹配，初始列表请求已由第一个拦截返回，第二个拦截的首次调用就是带 `status` 的请求，按调用次序计数扣错了；改为按 query 是否带 `status` 判断。
  5. `test.use({ reducedMotion: 'reduce' })`（describe 级与文件级）在 Playwright 1.57 + Edge 通道下没有生效，`matchMedia('(prefers-reduced-motion: reduce)').matches` 仍为 `false`；改用 `page.emulateMedia({ reducedMotion: 'reduce' })`。
  6. 审计后修正：炭黑面（侧栏、登录页左栏）上的焦点环原是墨黑，对炭黑底几乎看不见；改为青柠，分段控件选中项的环色取当前文字色，环画在内侧避免被圆角裁掉，用例按 WCAG 公式核对环色对底色 ≥ 3:1。
  7. 审计后修正：列表查询键补上当前账号，查询函数把 TanStack Query 的取消信号交给接口适配，与前端合同一致（原先查询键只有参数，旧请求也不中止）；单元测试断言请求带 `signal`。
  8. 审计后修正：地址栏页码超出范围（数据变少后打开收藏链接）时原先停在一张空页；现在自动回到第 1 页，并补第三种空状态文案「这一页没有会员记录」；`keyword` 去首尾空白并按上限截断。
  9. 审计后清理：删掉未被调用的 `invalidFields()`（随建档表单与测试一起回来）、未使用的 `.btn-sm` / `.group` / `.input-id` 类；登录页主区补 `#main-content` 落点，`theme-color` 改为炭黑，隐藏搜索框原生的清除按钮。
  10. 变异核对：去掉侧栏 `aria-current`、把未实现入口设为不可点、`.btn` 最小高度改 36px，分别被 `shell.test.ts`、`members-list.spec.ts`「管理员外壳与占位页」、`design-system.spec.ts`「布局 1440 宽」抓住；还原后文件与备份逐字节一致。
  11. 文档与实际不一致：`frontend/README.md` 写着「浏览器测试会 grep 核对」组件里不写颜色，实际只有提交前手动 grep；补 `design-tokens.test.ts` 读取组件源码核对这条规则和「字体包只在 `main.ts` 导入」（变异核对：往组件里塞 `#fff`、`data-theme`、`@fontsource` 后两项都失败）。在 jsdom 环境下 `import.meta.url` 不是 `file` 协议，改用 `process.cwd()` 定位 `src/`。
- **rebase 后回归**：rebase 到 `origin/dev`（`1a8b0ff`，含 #22 通知、#23 推荐）后重跑上述四项，结果相同（Vitest 90、Playwright 25、`pytest tests/api` 52）；冲突只在三份开发记录，两侧条目都保留，本分支条目在前。
- **未运行**：真实 API 联调 0 项（本轮未启动真实后端与数据库；认证 Logic 与会员路由已实现，列表页的真实联调待执行）；MySQL 集成测试未在本分支运行（本分支的后端改动只有 `src/web` 会员路由与 `tests/api`，Logic、Service、Repository 未改动）；Chromium 通道未验证（本机未安装）。

### [2026-11-30] 跨模块辅助函数合并与菜单操作名枚举化的单元验证

- **范围**：`tests/unit/test_menu_operations.py` 17 项（原 9 项，重写为核对全部菜单），`tests/unit/test_validation.py` 20 项（新文件），`tests/unit/test_logging.py` 新增 2 项，`tests/unit/test_auth_service.py` 新增 3 项、`test_course_tags.py` 新增 2 项、`test_recommendation_query.py` 的无效会员编号用例补 `match` 断言，以及 `tests/unit/test_auth_logic.py`、`test_notification_logic.py`、`test_course_tags.py`、`test_recommendation.py`、`test_reviews.py`、`test_measurement.py` 中 20 处 `monkeypatch.setattr` 的目标（19 处 `log_event`、1 处 `report_log_failure`）从各用例层模块改为 `src.logging.events`。
- **思路**：菜单用例分两层。运行时层：`MENU_BUILDERS` 列出 `menus.py` 全部 12 个 `*_menu` 构造函数（含评价、体测、报表的子菜单），每个在会员、教练、前台、管理员 4 个角色下构建，断言每个 `MenuItem` 的 `operation` 都在 `Operation` 枚举值集合里；另有一条用例把 `dir(menus)` 里所有 `*_menu` 可调用对象与 `MENU_BUILDERS` 比较，一条用例把 `MENU_BUILDERS` 与 `app.py` 经 `menus.<名字>_menu` 实际登记进主菜单的构造函数比较，新增菜单构造函数而没有登记时失败。静态层：用 `ast.parse` 读 `src/ui/cli` 下全部源码（登录菜单项写在 `app.py`，不在菜单函数里），收集所有 `MenuItem(...)` 调用的 `operation` 关键字，断言每个都是 `Operation.<成员>.value` 形状的属性访问，且没有调用缺 `operation` 关键字；另有一条用例禁止给 `MenuItem` 改名（赋值或带 `as` 的导入），否则按名字收集调用的静态核对会漏掉。两层都需要，因为字面量 `"review.get"` 与 `Operation.REVIEW_GET.value` 运行时相等，只比较值的用例抓不住回退。`test_logging.py` 配置真实日志目录后调用 `log_success`/`log_failure`，读 `app.log` 断言级别（INFO / ERROR）、结果类别、`actor_id`/`request_id`/`result_id` 与 `error_type`，未知异常的消息不进日志；另一条让文件处理器写入抛异常，断言两个入口只向标准错误输出固定提示。`test_validation.py` 直接调用 `require_positive_id` 与 `require_timestamp`：合法值原样返回（含 `MAX_ID`），0、负数、`MAX_ID + 1`、`True`、`False`、`1.0`、`"1"`、`None` 都抛 `InvalidInputError` 且提示恰为「会员编号必须是有效的正整数」，默认 `label` 为「编号」；`require_timestamp` 把 +08:00 的时刻换算成 UTC，不带时区、非 `datetime`、`None` 抛「时刻必须包含时区信息」，换算后早于 1000 年或超出 `datetime` 上限（换算溢出）抛「时刻超出数据库可用范围」。认证服务、课程标签与推荐查询的既有无效编号用例只断言异常类型，本次各补提示文字断言，固定这两个服务保留的字段名（账号 / 会员 / 教练 / 课程编号）。
- **变异核对**：只比较值的菜单用例写完后，把 `menus.py` 第 153 行的 `Operation.REVIEW_GET.value` 改回字面量 `"review.get"`，15 项全部通过（变异存活）；补上静态用例后同一变异恰好 1 项失败（`test_menu_operations_reference_the_enum_instead_of_literals`，断言信息指向第 153 行的 `'review.get'`）。在最终代码树上重做：同一处变异 1 项失败、16 项通过；报表子菜单第 199 行的 `Operation.REPORT_REVENUE.value` 改回 `"report.revenue"`，同样 1 项失败、16 项通过。独立审计指出两处未被钉住的行为，补用例后重做变异：`log_success` 改为 WARNING、`log_failure` 改为 INFO，此前 896 项仍全部通过，补 `test_logging.py` 用例后各 1 项失败（`test_log_success_and_log_failure_pin_level_and_fields`）；静态用例只读 `menus.py` 时看不到 `app.py` 的登录项，扩展后把 `app.py` 的 `Operation.LOGIN.value` 改回 `"auth.login"` 1 项失败，在 `menus.py` 加 `Item = MenuItem`、把 `app.py` 的导入改成 `MenuItem as Item` 各 1 项失败（`test_menu_item_is_not_renamed_in_cli_sources`），从 `MENU_BUILDERS` 去掉 `review_menu` 2 项失败。认证服务把「账号编号」「会员编号」改回默认「编号」各 1 项失败；推荐服务把「课程编号」改回默认 2 项失败、把「会员编号」改回默认 6 项失败。所有变异都用脚本写回原文，`git status --short` 核对没有留下额外改动。
- **验证**：Windows 11，工作树 `cs2-group3-se-refactor`（分支 `refactor/shared-helpers`，基于 `432545e`），主检出的 `.venv`（Python 3.13.9、pytest 8.4.2）。基线 `python -B -X utf8 -m src.cmd.test unit` 870 项通过；第 1 个提交（日志辅助、菜单枚举与合同 11.1）后 880 项通过（菜单用例 9 → 17，`test_logging.py` +2）；第 2 个提交（1062 判断、UTC 转换、编号与时刻校验）后 905 项通过，三处提示文字变化没有使用例失败（`tests/unit` 841、`tests/contracts` 12、`tests/api` 52；MySQL 用例 95 项排除）；`pytest tests/contracts tests/api -q` 64 项通过，与基线相同。
- **未运行与专用环境验证**：本机没有 MySQL，`tests/integration` 未运行；`tests/integration/test_notifications.py:210` 的 `monkeypatch.setattr("src.logic.notification_logic.log_event", ...)` 目标在合并后不存在，已改为 `src.logging.events.log_event`（第 218 行的断言不变）。MySQL 集成在专用测试环境（labs，Debian 13，Python 3.13.5、pytest 8.4.2、SQLAlchemy 2.0.58，本机 MySQL 8.4 的 `gym_system_test` 库）以 `all` 模式运行全套两次：重建提交历史前的 `92512a9` 上 991 项中 990 项通过、1 项失败（2299 秒，报告 `20261130-030032-refactor-1-92512a9.log`）；最终提交 `0743e48` 上 1000 项中 999 项通过、1 项失败（492 秒，报告 `20261130-082705-refactor-2-0743e48.log`），比前一次多的 9 项是审计后补的单元用例（菜单 +2、日志 +2、认证 +3、课程标签 +2），MySQL 用例两次都是 95 项。两次唯一失败都是已知基线 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`（周期任务回调占位）。

### [2026-11-30] 操作名枚举与已读成功日志的单元验证

- **范围**：`tests/unit/test_notification_logic.py` 22 项（本次新增 8 项），`tests/unit/test_notification_service.py` 49 项（已读幂等用例补断言），`tests/unit/test_menu_operations.py` 9 项（新文件），`tests/integration/test_notifications.py` 12 项（已读幂等用例补成功日志计数断言）。
- **思路**：用例层用 `Mock(spec=Session)` 与替身服务，`session.info` 换成真实字典，`transaction` 用生产代码；`log_event` 用 monkeypatch 换成只收集关键字参数的替身，断言收集到的字典与固定值完全相等（操作名、结果类别、操作者编号、通知编号），不从结果反推预期。「本事务是否写入」由用例在 `session.info` 预置 `NOTIFICATION_READ_KEY` 控制，分别覆盖提交成功、提交结果未知（`session.commit` 抛 `SQLAlchemyError`）和仓储抛错三条路径，后两条不记日志；`mark_all_read` 的提交结果未知用例同样断言不记日志。仓储侧在已有已读幂等用例里补断言：首次写入后标记为 `True`，重复标记后标记不存在。菜单用例对通知与推荐两个菜单各跑 4 个角色，断言每个菜单项的 `operation` 都在 `Operation` 枚举值集合里，并断言会员的通知菜单与管理员的推荐菜单的操作名顺序。日志故障用例把 `log_event` 换成抛 `OSError("private path")` 的 Mock，断言业务结果照常返回、标准错误只有一行「操作日志记录失败（notification.read_all，OSError）」且不含异常文本。MySQL 侧的已读幂等用例把 `log_event` 换成 Mock，用真实 Session 走完用例层 → 服务 → 仓储，断言首次标记后恰有 1 条 `notification.read / success`、重复标记与三次越权或不存在访问后仍是 1 条，核对仓储置位的 `session.info` 标记跨提交保留、提交后被用例层读取并清除。
- **变异核对**：把 `mark_read` 改成在提交后、`try` 块内无条件记日志，2 项失败；把 `mark_all_read` 的判断改为 `>= 0`，1 项失败；去掉仓储里的标记，1 项失败。审计时另核对：把 `mark_all_read` 的成功日志移进事务块（提交前）并删掉提交后那条，原有用例全部通过（变异存活），因此给「提交结果未知」用例补 `events` 夹具并断言不记日志，补后同一变异 1 项失败。四处均已恢复。
- **验证**：本地 `python -m src.cmd.test unit` 840 项通过（`tests/unit` 806、`tests/contracts` 12、`tests/api` 22；MySQL 用例排除）；`python -m pytest tests/contracts -q` 12 项通过（Windows 11，Python 3.13.9）。MySQL 集成在专用测试环境（labs，MySQL 8.4）以 `all` 模式运行全套：`13be253` 上 935 项中 934 通过、1 失败为已知基线 `test_mysql_cli_reaches_login_and_exits`；补断言后的提交 `70a0e33` 上同样 934 通过、1 失败（2273 秒，报告 `20261130-011424-opnames-2-70a0e33.log`；同一提交的第一次运行在 6% 处因 SSH 连接重置中断，确认服务器无残留进程后重跑）。rebase 到 dev `3f2ae65`（含 #25）后重跑本地：单元 870 项通过（多出的 30 项是 #25 新增的 `tests/api/test_members.py`），`pytest tests/contracts tests/api` 64 项通过；rebase 前后本分支改动的 10 个代码文件 blob 一致。

### [2026-11-30] 初始脚本索引契约：bookings 组合索引与单列唯一声明

- **用例设计**：`tests/contracts/test_sql_indexes.py`（2 项，不需要数据库）按 `test_sql_foreign_keys.py` 的方式用正则切出 CREATE TABLE 块。一项断言 `bookings` 声明了列顺序为 `(member_id, status, session_id)` 的索引（合同 13.10 第 6 条、15.2.7）；另一项先取出所有 `ALTER TABLE … MODIFY COLUMN … UNIQUE` 的（表, 列），断言这些列没有在 CREATE TABLE 里被声明为单列唯一（列定义内联 `UNIQUE`，或只含一列的表级唯一索引），再断言 `accounts.username`、`equipment.asset_code`、`reviews.booking_id` 在 CREATE TABLE 里声明唯一。`tests/integration/test_schema_indexes.py`（2 项，MySQL）用 `initialized_mysql_database` 夹具在空库执行初始化脚本后查 `information_schema.statistics`，按 `index_name` 分组、按 `seq_in_index` 排序列，断言 `bookings` 上存在该列顺序的索引，且三列各自的唯一索引恰为 `[(列名,)]`——只有一个唯一索引且只含该列，`<列名>_2` 重复索引和唯一性丢失两种回归都会被抓到。TEST-08 的结构比对用例 `tests/integration/test_database_init.py` 以脚本为准逐个核对索引，另在 `_assert_key_constraints` 固定断言 `ix_booking_member_status_session` 非唯一且列顺序为 `member_id → status → session_id`，防止后续改脚本时丢掉。
- **变异核对**：用 `git show HEAD:sql/001_initial_schema.sql` 取修正前的脚本喂给同一组解析函数：`bookings` 索引不存在、三对 `MODIFY COLUMN … UNIQUE` 全部被报出，两条静态用例对旧脚本都失败。对修正后的脚本把 `accounts` 的 `MODIFY COLUMN` 加回 `UNIQUE`、或删掉 CREATE TABLE 里 `username` 的内联 `UNIQUE`，分别被对应用例抓到。解析器对全脚本 81 条表级索引行解析出 81 项，`CONSTRAINT 名 UNIQUE (…)` 与 `[UNIQUE] KEY 名 (…)` 两种写法的唯一性判定正确。
- **验证**：Windows 11，Python 3.13.9，pytest 8.4.2，SQLAlchemy 2.0.55，本机无 MySQL。仓库根目录 `python -B -X utf8 -m src.cmd.test unit` 513 项通过、35 项 MySQL 用例排除（改前 511 通过、33 排除）；`python -B -X utf8 -m pytest tests/contracts -q` 12 项通过（改前 10 项）。rebase 到合并 #20 之后的 dev 后 `unit` 568 项通过。专用测试环境（labs，MySQL 8.4）：提交 `4602aac` 以 `all` 模式运行全套，617 项中 616 项通过、1 项失败，用时 213 秒，唯一失败是已知基线 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`，两条新 MySQL 用例通过，报告 `20261129-142430-sqlfix-4602aac.log`。rebase 到合并 #21 之后的 dev（含结构比对用例）并并入 `_assert_key_constraints` 断言后：`unit` 823 项通过、`pytest tests/contracts tests/api -q` 34 项通过；提交 `3469a42` 以 `all` 模式运行全套，918 项中 917 项通过、1 项失败（同一已知基线），用时 451 秒，`test_database_init.py` 13 项与 `test_schema_indexes.py` 2 项全部通过，报告 `20261129-225652-sqlfix-4-3469a42.log`。

### [2026-11-30] 结构初始化一致性、新环境复现与数据库命令提示统一

- **用例设计**：`tests/integration/test_database_init.py`（13 项）不复制建表脚本，而是由 `tests/support/schema_script.py` 解析 `sql/001_initial_schema.sql` 得到每张表的列、主键、索引和外键，再与 `information_schema` 的 `tables`、`columns`、`key_column_usage`、`statistics`、`table_constraints`、`referential_constraints` 比对。脚本声明的索引必须存在且唯一性、列一致；脚本未声明的索引只允许两类：`MODIFY COLUMN … UNIQUE` 另建的同列唯一索引（名称为 `<列名>_2`，出现时必须是只含该列的唯一索引），以及 MySQL 为没有声明前缀索引的外键自动建的索引。后一类必须与这些外键一一对应：列与该外键完全相同、非唯一，命名外键的索引名等于约束名（当前脚本有 27 个，如 `fk_member_account_links_linked_by`，未命名外键 `course_sessions` 的 `course_id`）。独立审计指出原规则只要求列前缀与某个外键一致、过松（审计变异 A15、A26、A29、A30、A32 的具体定义未随意见提供），按协调意见收紧为上述规则，并用 `tests/unit/test_schema_script_rules.py` 12 项固定：对构造的索引结果，自动索引多一列、同一外键两个索引、已覆盖外键多出索引、自动索引为唯一、缺少自动索引、命名外键的索引改名、声明索引缺失或列不符都会被报出；真实脚本推算的 27 个自动索引名都不与本表已声明的索引重名。真实 MySQL 上的确认见下一条 labs 运行。
- **专用测试环境（labs）运行**：labs，Debian 13，Python 3.13.5、pytest 8.4.2，本机 MySQL 8.4 的 `gym_system_test` 库；以 `all` 模式经 `PYTEST_ADDOPTS=tests/integration/test_database_init.py -q` 只运行该文件。提交 `6a7568a` 上 10 项全部通过，用时 51 秒，报告 `20261129-123740-systest-6a7568a-subset.log`。此前三次各 9 项通过、1 项失败（报告 `20261129-123006-systest-b3bd6f9-subset.log`、`20261129-123329-systest-b950a98-subset.log`、`20261129-123603-systest-b8b2321-subset.log`），都是比对逻辑与 MySQL 实际行为不符：`b3bd6f9` 把 `accounts.username_2` 判为多余索引；`b950a98` 的外键集合带了表名前缀；`b8b2321` 按约束名推断自动索引名，而未命名外键 `course_sessions_ibfk_1` 的索引名是列名 `course_id`。第三次失败后在本地用一次性脚本构造假的 `information_schema` 查询结果先把整条比对流程跑通，再上 labs 一次通过。随后在同一提交上以 `all` 模式运行全套（`python -B -X utf8 -m src.cmd.test all --config config.test.json`）：561 项中 560 项通过、1 项失败，用时 239 秒，唯一失败是已知基线 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`，报告 `20261129-125043-systest-6a7568a.log`。收紧索引规则、补连接失效与缺版本记录、连接失败用例（13 项）后，在提交 `a8c64ae` 上再跑子集：13 项全部通过，用时 45 秒，报告 `20261129-133004-systest-a8c64ae-subset.log`；随后在同一提交上以 `all` 模式运行全套：594 项中 593 项通过、1 项失败，用时 201 秒，唯一失败仍是已知基线 `test_mysql_cli_reaches_login_and_exits`，报告 `20261129-133325-systest-a8c64ae.log`。
- **实测行为**：`init` 在已有业务行的库上输出“数据库不为空，请使用全新数据库”且行不变；删掉 `reviews` 表后 `check` 与 `main.py` 启动都输出“数据库结构不完整，缺少：reviews；请使用全新数据库重新运行：python -m src.cmd.db init”；删掉版本行后输出“数据库版本记录缺失；请使用全新数据库重新运行：python -m src.cmd.db init”，`seed` 在读取密码前给出同一句，再次 `init` 仍被“数据库不为空”拒绝；把版本改为 3、5 后都只报告“数据库结构版本为 3（或 5），要求版本为 4；请使用符合目标结构版本的数据库”，不修复也不改版本行；连不上 MySQL 时 `init`、`check`、`seed` 都输出“数据库错误：数据库连接失败”，启动输出“启动失败：数据库连接失败”。在 `CREATE TABLE coaches (` 处注入失败后再运行 `init`，输出“初始化失败：建表失败（已确认完成 3 张表）；已确认完成：schema_versions、accounts、members；失败步骤：coaches；结果未知：否”；注入的异常带 `connection_invalidated = True` 时只有“结果未知：是”不同，库中仍只有那三张表；在 `INSERT INTO schema_versions` 处注入失败时输出“初始化失败：写入结构版本记录失败（已确认完成 35 张表）；…；失败步骤：schema_versions.version；结果未知：否”。以上失败后再次 `init` 都被拒，`check` 指出缺少的表或版本记录缺失。`seed` 无法在非交互环境运行（`getpass` 不能隐藏输入时抛 `ResourceError`），改为进程内调用 `main()` 并替换密码输入函数验证。
- **新环境复现（TEST-07）**：Windows 11，用系统 Python 3.13.9 执行 `python -m venv tmp/venv-test07`，按 `requirements/all.txt`、`requirements/dev.txt` 安装（解析到 SQLAlchemy 2.0.58、PyMySQL 1.2.4、fastapi 0.165.0、pytest 8.4.2 等较新版本）。`python -B -X utf8 main.py --help` 返回 0；无 `config.json` 时输出“启动失败：找不到配置文件：config.json”，缺 `database.port` 时输出“启动失败：database.port 必须是 1-65535 的整数”，连不上 MySQL 时输出“启动失败：数据库连接失败”，均返回 1；`--tui` 输出“TUI 尚未就绪，请使用默认 CLI 启动。”。首次复现时 `python -B -X utf8 -m src.cmd.test unit` 与 `python -m src.cmd.test` 均为 518 项通过、43 项 MySQL 用例排除；加入 fix(db) 的单元用例和索引规则用例后，按同样步骤重新新建虚拟环境运行 `python -B -X utf8 -m src.cmd.test unit`，548 项通过、46 项 MySQL 用例排除，78 条警告都来自第三方依赖（SQLAlchemy 的 sqlite 日期适配器弃用提示、Starlette 对 httpx 的弃用提示）。另确认不带 `-X utf8` 时本机（代码页 936）经管道输出的中文是 GBK 编码，Git Bash 中显示乱码；加 `-X utf8` 或设置 `PYTHONUTF8=1` 后为 UTF-8。验证结束后已删除该虚拟环境。
- **本地回归**：仓库 `.venv`（Python 3.13.9、SQLAlchemy 2.0.55、pytest 8.4.2），仓库根目录 `python -B -X utf8 -m src.cmd.test unit` 548 项通过、46 项 MySQL 用例排除。
- **审计后补测**：CodeRabbit 指出「库里只有部分表、没有版本表」时仍提示运行 init。补两条用例：空库提示运行 init 且不含「全新数据库」；只有 `accounts` 表时提示与「表都在但版本记录缺失」相同的一句话，并且只查询了一次表清单；共用提示的参数化用例从四种状态扩为五种。把判断改回「没有版本表一律提示运行 init」时新用例失败。
- **复审版本验证**：审计修正提交 `8ea2cb8` 本地 `python -m src.cmd.test unit` 821 项通过、`pytest tests/contracts tests/api` 32 项通过；专用测试环境（labs）`all` 模式全套 914 项中 913 项通过、1 项失败（已知基线），用时 513 秒，报告 `20261129-205514-systest-4-8ea2cb8.log`。

### [2026-11-30] 课程标签与基础推荐的单元与 MySQL 验证

- **范围**：单元 `tests/unit/test_course_tags.py` 54 项（标签校验、权限、锁顺序、唯一冲突保留原记录、重复删除、分页、日志与刷新请求），`test_recommendation.py` 21 项（快照输入去重与权重、刷新请求消费、10 分钟期限、失败保留旧快照与日志），`test_recommendation_query.py` 34 项（推荐查询），`test_recommendation_cli.py` 26 项，`test_recommendation_snapshot.py` 1 项；MySQL 集成 `tests/integration/test_course_tags.py` 10 项、`test_recommendation.py` 11 项。
- **单元策略**：推荐查询单元用 SQLite 内存库和固定时钟（`tests/support/recommendation.py` 替换服务层与用例层的 `datetime`），夹具含课程、教练、场地、课次、预约、候补和标签。断言写具体数值而不是从结果反推：会员 100 的结果为 Zumba 1.0（共现）、课程 3「Spin」0.5 与课程 7「Boxing」0.5（同分按课程编号，两个名称故意与编号顺序相反，按名称排序的实现会被区分出来），新会员为 Zumba 1.0、HIIT 0.6667；可约课次夹具同时放入已满、已取消、已开始和超出 3 个上限的课次，断言只附 502、503、504。重复标签的 `ConflictError` 映射依赖 MySQL 错误码 1062，SQLite 用包装 Session 把 `sqlite3.IntegrityError` 改写成 `Exception(1062, ...)`，并单独用 Mock 参数化 1062 与 1452 两条分支。
- **MySQL 发现**：reco-2 轮次 1 项失败是测试缺陷：集成用例先断言 `store.take_refresh_request() is True`，消费掉了刷新请求，随后的 `refresh_snapshot()` 按设计跳过重建；改为比较前后快照对象。reco-3 轮次 1 项失败是预期错误：用例以为会员 11 预约了 Boxing 1301 后仍会推荐 Boxing 1302，合同 16.4.2 要求按课程整体排除已预约课程，实现正确；用例改为预期空 Page。两处修正都只改测试。
- **独立审计后的修正**：`_rank` 排除历史课程的子句写成 `course.id not in history`，而 `history` 是「(课程编号, 权重)」元组组成的元组，整数对它做成员测试恒为假，等于没有排除历史课程（当时 135 项相关用例全部通过，没有一条能发现）。改为先取 `history_ids` 集合再判断，并补一条用例：会员 106 上过的课程 4 在预约被更正为取消、课程改为启用后仍不进入结果；删掉该子句时这条用例失败。标签校验顺序的两条用例原用 lambda 替身做身份复核，改为 Mock 并断言校验失败时 `verify_actor` 未被调用。
- **审计后补测**：CodeRabbit 指出推荐输出的可约课次一行直接拼接教练与场地名称，不经 `_text`。补一条用例：教练名含 `ESC[2J`、场地名含 `BEL` 时，输出里是转义文本 `\x1b[2J` 与 `\x07`，不含原始控制字符；去掉教练名上的 `_text` 该用例失败。
- **验证**：本地 `python -m src.cmd.test unit` 646 项通过、54 项 MySQL 用例排除；`python -m pytest tests/contracts -q` 10 项通过（Windows 11，Python 3.13.9）。专用测试环境（labs）：reco-1（`79fee64`，`tests/integration/test_course_tags.py`）10 项通过；reco-2（`ace60d2`，两个推荐集成文件）11 通过 1 失败（用例缺陷）；reco-4（`401e126`，两个推荐集成文件）21 项通过，报告 `20261129-131755-reco-4-401e126-subset.log`；`401e126` 以 `all` 模式运行全套 699 项中 698 项通过、1 项失败，用时 240 秒，报告 `20261129-132037-reco-5-401e126.log`；整理后的最终代码提交 `61a56ab`（含历史课程排除修正）再次以 `all` 模式运行全套，700 项中 699 项通过、1 项失败，用时 224 秒，报告 `20261129-134731-reco-61a56ab.log`，失败项与基线相同。唯一失败是已知基线 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`（标准错误只有一行「后台任务执行失败」，来自仍为占位的候补核对入口）。
- **复审版本验证**：审计修正提交 `1d301d0` 本地 `python -m src.cmd.test unit` 781 项通过、`tests/contracts` 10 项通过；专用测试环境（labs）`all` 模式全套 861 项中 860 项通过、1 项失败（已知基线），用时 443 秒，报告 `20261129-174317-reco-7-1d301d0.log`。
- **教训**：集成用例不要把“刷新请求已存在”这类中间状态当成前置断言消费掉，否则被测入口会按设计走另一条分支；对过滤语义拿不准时先回到合同条文（按课程排除还是按课次排除），再决定改实现还是改用例。

### [2026-11-30] 站内通知单元验证（NOTIFY-01～04）

- **思路**：服务层用 SQLite 内存库验证范围、排序、未读总数、已读幂等和事务提交/回滚；仓储用 `select().with_for_update()`，SQLAlchemy 在 SQLite 上省略 `FOR UPDATE`、在 MySQL 上照常发出，单测与集成用例共用同一份仓储代码。锁序通过包装 `Session.execute` 记录 MySQL 方言编译语句来断言：标记已读先锁 `members` 再锁通知行，全部已读按 `notifications.id` 升序锁未读行，`create` 先锁会员再锁课次后插入。用例层用 `Mock(spec=Session)` 与替身服务验证提交、回滚、提交未知（`OutcomeUnknownError.record_id`）与异常映射；CLI 用替身 Logic 验证仅看未读筛选在翻页间保持、取消与拒绝确认不调用写用例、主菜单 `11` 进入通知子菜单。
- **审计补测**：独立审计指出两处测试缺口。「输入校验先于数据库访问」用例原只断言 `session.execute` 未调用，而生产环境访问数据库的是 `verify_actor`（账号锁、关联读、会员锁），替身不经过 session，把复核挪到校验前用例仍通过；改为 `verify = Mock(return_value=MEMBER)` 并断言 `verify.assert_not_called()`。员工 Actor 的 `member_id` 都为空，分不开「角色判断」与「会员编号为空」；补一例替身身份返回 `Actor(role="coach", member_id=10)`，断言三个用例都 `PermissionDenied`。两处变异（复核提前、去掉角色判断）复跑均被捕获。
- **门店时区补测**：候补通知正文的开始时刻改为按门店时区生成后，补 4 个参数化用例（上海跨到次日、洛杉矶退回前一天、柏林夏令时与冬令时各一）和 1 个无效时区名用例；柏林夏冬的期望相差一小时，固定偏移无法同时满足，证明换算走的是 `zoneinfo`。MySQL 用例的正文断言改为按同一门店时区换算后的时刻。
- **MySQL 用例**（`tests/integration/test_notifications.py`，11 项）：本人范围与未读总数；员工角色、伪造范围与停用账号被拒；单条已读幂等，他人与不存在编号统一 `NotFoundError`；全部已读只改本人未读行并写入已读时刻，重复操作更新数为 0；候补关闭的业务写入与通知一起提交或回滚；长课程名截断到列宽；全部已读与单条已读都等待会员行锁（`innodb_lock_wait_timeout=1` 超时 1205 后没有写入，释放后重试只更新剩余未读行）；CHECK `read_at >= created_at` 与课次删除后 `session_id` 置空。
- **验证**：本地 `python -m src.cmd.test unit` 588 项通过、44 项 MySQL 用例排除；`python -m pytest tests/contracts -q` 10 项通过。环境：Windows 11，Python 3.13.9，pytest 8.4.2。专用测试环境（labs）记录：整理提交前的中间版本以 `mysql` 模式只跑通知用例，第一次 11 项全部失败，原因是测试种子把无时区时刻传给服务（服务要求带时区）；第二次 4 项失败，原因是种子把通知创建时刻设在未来，`mark_all_read` 写入的当前时刻早于 `created_at` 被 CHECK 拒绝；改为过去的不同秒数后 11 项全部通过（报告 `20261129-124938-notify-032432e-subset.log`），随后 `all` 全套 626 项中 625 项通过、1 项失败（报告 `20261129-125144-notify-032432e.log`）。整理为两个提交时，合同测试 `test_service_repository_and_example_signatures_match` 在只含代码、不含 16.6 签名变更的提交上失败（连同已知基线共 2 项，报告 `20261129-132123-notify-1a3aa04.log`），于是把 16.6 的 `mark_read` 签名与 `StorageError` 映射说明并入实现提交；门店时区修正前的代码提交 `79d4a8e` 以 `all` 模式运行全套（报告 `20261129-132907-notify-79d4a8e.log`）：627 项中 626 项通过、1 项失败，用时 196 秒，唯一失败是已知基线 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`。
- **教训**：MySQL 的 CHECK 约束让「时刻在未来的测试数据」到写入时才失败，SQLite 不检查这类约束；需要确定性排序时用过去的时刻，不用未来时刻。合同签名的变更必须与代码在同一个提交里，否则合同测试在该提交上必然失败；「不访问数据库」的断言要打在真正访问数据库的那一层；跨时区换算用 `zoneinfo`，并用夏冬偏移不同的时区写用例，固定偏移的实现过不了。
- **审计后修正**：按 CodeRabbit 对 PR #22 的意见补测。单元新增「创建时刻在未来的通知单条标记取创建时刻」「全部已读时该行不影响其余行」两项：去掉 UPDATE 里的 `CASE …` 或去掉单条路径的 `max(…, created_at)` 各有一项失败；MySQL 新增用例在真实 CHECK 约束下验证两条路径都不被拒绝（之前造数只能避开未来时刻）。修正后本地 `unit` 645 项通过。增量审计指出服务 docstring 仍写「全部已读写入同一已读时刻」，已改为「各行取当前时刻与创建时刻的较晚者」，功能清单备注同步。

### [2026-11-30] 消课与缺席处理的验证

- **思路**：结算的风险在并发与回滚，而不是状态判断本身。单元层用内存 SQLite 固定状态规则（下课后才可结算、重复请求幂等、课包过期或作废仍可结算、课包余额或占用与预约不一致时拒绝、结算后拒绝更正与签到），并替换 `BookingRepository.set_state`、`ConsumptionRepository.create` 注入写入失败与 1062 冲突；用 Mock 调用顺序守卫「会员、课次、课包、预约四把锁之后才生成结算时刻」（把 `now` 挪到加锁前时，消课与缺席两个用例都失败）；MySQL 层验证真实锁顺序、唯一约束、并发与课包仓储条件更新的语义。
- **单元**：新增 `tests/unit/test_attendance_closeout.py`（29 项，含参数化；另覆盖条件更新未命中时抛 `InvalidState` 且不写入、课包缺失时抛 `InvalidState`、调用顺序守卫、课次关闭后缺席重试的余量为 0）与 `tests/unit/test_attendance_closeout_cli.py`（26 项，含参数化；取消与拒绝确认不写入、错误输入重输后继续、确认提示说明扣 1 节且不可更正、消课记录按门店时区展示、菜单只对教练与管理员显示、错误经共享边界处理）。本地 `python -m src.cmd.test unit` 566 项通过、47 项 MySQL 用例排除（基线 511）；环境 Windows 11，Python 3.13.9，pytest 8.4.2。
- **MySQL（labs，`all` 模式）**：`tests/integration/test_attendance_closeout.py` 14 项通过。覆盖：各表首次加锁顺序为 members → course_sessions → lesson_packages → bookings（条件更新后的课包回读对已持有的课包锁再发一次 FOR UPDATE，出现在预约锁之后；重复消课再加 consumption_records）；两个线程同时消课只产生一条消课记录，余额与占用各减 1；两个线程同时标记缺席只释放一次占用；同一课包上两个预约并发消课各扣一次；课包过期并作废仍可结算；`set_state` 写入失败时预约、课包、消课记录整体回滚；预约仍为已签到却残留消课记录时，1062 回滚后换事务核实，仍取不到原结果则抛 `StorageError` 且不扣减；会员与前台被拒，非本课教练看不到预约，本课教练与管理员可处理；结算后拒绝更正与签到；停用账号被拒；课包锁定读在 MySQL 上阻塞其他事务（1205）；`LessonPackageRepository` 的 `lock` 对不存在的编号返回 `None`，`consume_reserved_one`、`release_one` 在条件不满足时不改动任何行并返回最新已提交值（另一事务在快照建立后改掉占用，回读不沿用旧快照），回滚后本事务改动全部撤销；结算前后健身房卡、次卡余量与门禁记录不变。集成造数的课次时间用 `DATE_SUB(NOW(6), …)` 生成，「已下课」不依赖运行日期。
- **全套回归（labs，`all` 模式）**：612 项中 611 项通过、1 项失败，用时 225 秒，报告 `20261129-131202-att-1e3dd8e.log`；唯一失败是已知基线 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`（周期任务回调占位，stderr 出现「后台任务执行失败」）。
- **审计后修正**：按 CodeRabbit 对 PR #20 的两条意见修正。课包回读改为锁定读，否则 REPEATABLE READ 下普通读取沿用事务先前的快照，条件更新未命中时返回旧值；非 scheduled 课次的余量按 0 返回，与 `SessionRepository.get` 一致。单元新增课次关闭后缺席重试余量为 0 的用例（去掉状态判断时用例失败）；锁顺序断言改为按各表首次加锁判断，并断言课包回读这条 FOR UPDATE 出现在预约锁之后。修正后本地 `unit` 566 项通过；推送前在修正提交上复跑 labs `all`（label `att`），结果记录在交接报告。

### [2026-11-28] PR #18 评审修正

- **评审来源**：CodeRabbit 对 PR #18 给出 3 条意见（目标为 `dev` 的 PR 默认跳过，两次均为手动触发），全部成立并修正；改写历史后复审再给 1 条，成立并修正。另按审计技能派两个子代理分别审代码（含 15 个变异）与文档双向一致性。
- **修正与补测**：
  - 占位哈希原在请求内惰性生成，进程内第一个“账号不存在”的请求多跑一次哈希运算，时间仍可区分。改为 `AuthService` 构造时预热（`prepare_dummy_hash`），请求内只校验；补 2 项用例（构造后请求路径内 `hash_password` 不被调用；未预热时抛 `ResourceError`）。变异“删构造预热”“恢复惰性生成”均被捕获。
  - 轮转用例的期望值 `range(11, 11-len, -1)` 从结果自身推导：变异“快照忽略全部备份”在旧断言下 **7 项全过**（漏抓）。期望值改为直接读三个文件独立推导后，变异“忽略全部备份”“只忽略最旧备份”“排序不反转”均被捕获。
  - 登录的 5 个拒绝分支原只断言异常类型：变异“`is_active` 判断移到 Argon2 之前”（M-k）在旧用例下存活。改为每个分支都断言 Argon2 恰好执行一次（计数器打在 `auth_service` 模块上，因 `AuthService` 直接绑定 `verify_password`）；M-k 与“未知角色判断提前返回”均被捕获。“删密码格式短路”变异存活但属等价：删掉后两条分支都是 0 次 Argon2，对称性不变。
  - 复审指出 `lock_active_admins` 的 docstring 与合同 12.5.3 写“不会额外锁定未指定的会员、教练或前台账号”，这是对锁范围的过度承诺：引擎隔离级别为 REPEATABLE READ，锁定读会锁住执行计划扫过的行，未指定的账号不在返回结果中但可能被锁住。两处改为只描述返回行范围，并说明不保证这些账号在事务期间可用。
- **验证**：本地 `python -m src.cmd.test unit` 511 项通过、33 项 MySQL 用例排除；`python -m pytest tests/contracts -q` 10 项通过。环境：Windows 11，Python 3.13.9，pytest 8.4.2。专用测试环境（labs）以 `all` 模式运行全套，544 项中 543 项通过、1 项失败，用时 274 秒，唯一失败是已知基线 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`。
- **教训**：期望值不能从被测结果自身推导，否则“漏读”“为空”这类退化实现照样通过；等时性修正要对每个拒绝分支分别锁住，只锁一个分支等于没锁住目标。

### [2026-11-28] PR #15 审计：变异测试与补测

- **方法**：PR #15 合并后按审计技能派 5 个子代理分模块审计（日志、服务与仓储、Logic 与入口、测试、文档）。测试部分在 `git archive HEAD` 的临时副本上做 95 个变异（把实现改错后跑测试，看是否仍通过），存活变异再用独立进程探测真实行为；基线 unit 487 项通过。
- **发现**：8 处变异存活，即错误实现仍能通过全部测试——登录的 5 个拒绝分支、`link_*` 的角色匹配、`relink_coach` 的幂等与停用顺序、日志失败不影响主流程、`log_event` 写失败返回 `False`、翻页沿用同一快照、`AuthLogic.query_logs` 透传快照、日志查询的管理员权限。其中 `relink_coach` 是真实缺陷：停用判断在幂等判断之前，对已停用教练重复提交相同关联会抛 `InvalidState`，与合同 9.2「目标关联已是当前关联时返回当前结果」不符；其余是测试缺口。
- **修复与验证**：修正 `relink_coach` 顺序；补 22 项单元用例。对每处新用例重做变异（共 10 个）确认全部被捕获。本地 `python -m src.cmd.test unit` 509 项通过、33 项 MySQL 用例排除；`python -m pytest tests/contracts -q` 10 项通过；环境 Windows 11，Python 3.13.9，pytest 8.4.2。专用测试环境（labs）结果见 [2026-11-28] PR #18 评审修正条目。
- **教训**：变异测试暴露的缺口集中在“分支存在但没有用例走到”，而不是断言写错；补测时按分支列表逐条对照，比按功能点补更可靠。

### [2026-11-28] 会员路由与会员列表页验证（FE-MEM-02、API-03）

- **环境**：Windows，独立工作树（分支 `feat/frontend-members`，基于 `dev` 的 `c23d81b`）。后端用主检出的 `.venv`（Python 3.13.9、pytest 8.4.2）；前端 Node 25.2.1、npm 11.6.2，浏览器用 Edge 通道。
- **后端（模拟 Logic）**：工作树根目录运行 `python -B -X utf8 -m src.cmd.test unit`，446 项通过，24 项 MySQL 用例按模式排除。其中新增 `tests/api/test_members.py` 30 项，用 Logic 替身检查：查询参数映射与默认值、camelCase 与 `…Z` 序列化、非法查询参数在进入 Logic 前返回 422 并列出字段名、五条路由未登录返回 401、`PermissionDenied` / `NotFoundError` / `ConflictError` 映射 403 / 404 / 409、`OutcomeUnknownError` 映射 503 `verify` 并带 `requestId` 与 `recordId`、非法请求体列出字段名且不回显取值、非法路径编号返回 422 `fields == ["member_id"]`、BIGINT 编号保持整数、无时区时间按 UTC 输出。
- **前端单元（模拟响应）**：`frontend/` 下 `npx vitest run`，11 个文件 81 项通过（基线 56 项，新增 25 项）：`navigation`（四种角色分组与条目数、入口实现状态、各角色首页）、`format`（脱敏与时间格式）、`members-api`（请求方法、路径与参数）、`member-list-page`（首次加载、筛选写回地址栏与接口参数、状态分段、编号校验、空库与筛选无结果、失败原因与重试、分页与进入详情）、`shell`（侧栏当前项、未实现入口、占位块）、`states`（重试文案与空结果动作插槽）。
- **前端构建**：`npm run build`（`vue-tsc --noEmit` 加 `vite build`）通过。
- **前端浏览器（模拟响应）**：`PLAYWRIGHT_CHANNEL=msedge npm run test:e2e -- --workers=1`，11 项通过（基线 5 项，新增 6 项）。`members-list.spec.ts` 用 `page.route()` 拦截 `/api/auth/me` 与 `/api/members`，覆盖前台首页进入列表、表格与脱敏、侧栏分组与未实现入口变暗、管理员与教练首页、筛选写入地址栏与刷新还原、加载失败与重试、403 提示；`shell.spec.ts` 的占位文案与顶栏断言随外壳调整更新。
- **未运行**：真实 API 联调 0 项。认证 Logic 仍为占位，无法用真实登录取得令牌调用 `/api/members`；MySQL 集成测试未在本分支运行（本轮未改动 Logic、Service、Repository）。
- **发现与修正**：`vue-tsc` 报 `RouteMeta.roles` 必填，补齐测试路由的 `meta`；e2e 首次断言默认请求不带 `page`/`pageSize`，实际 `toListParams` 始终发送两者（合同默认值由后端兜底），按实际行为修正断言。

### [2026-11-28] 合并 origin/dev 后回归

- 将 `origin/dev`（`c23d81b`）合入 `feat/auth-log`，冲突只涉及 `development-log.md`、`testing-notes.md` 和 `feature-list.csv` 三个文档；源码与测试没有冲突。功能清单按行保留 AUTH/LOG 的「待验收」和 MEM-01～03 的「开发中」。
- 合并后在仓库根目录执行 `python -m pytest tests -m 'not mysql' -q -rs`，变基前 458 项通过、29 项 MySQL 用例排除；变基到 PR #16 合并后的 `dev` 后 487 项通过、33 项排除。
- 在同一 MySQL 8.4.10 专用测试库 `gym_auth_test` 上执行 `python -B -X utf8 -m src.cmd.test mysql --config <临时测试配置路径>`，变基前 28 项通过、1 项失败、458 项按模式排除；唯一失败仍是已知的 `test_mysql_cli_reaches_login_and_exits`（周期任务回调占位，两条「后台任务执行失败」写入标准错误）。账号并发用例单独复跑 4 项全部通过。
- 推送后在专用测试环境（labs）以 `all` 模式运行全套（提交 `541d4d4`，报告 `20261127-124856-feat-auth-log-541d4d4.log`）：520 项中 519 项通过、1 项失败，用时 159 秒，唯一失败是同一已知基线。
- GitHub Actions 在同一提交上的 CI（run `46045144792`）三个 job 全部通过，其中数据库作业按既有规则容忍上述已知失败；更早在整理提交前的合并结果 `6ef262a` 上的 CI（run `46031637536`）同样三个 job 全部通过。
- 测试配置和密码保存在仓库外的临时文件，测试库表由夹具清理。

### [2026-11-27] PR #15 二轮意见修正

- 处理 review 标「需修正」的 4 处：并发停用用例断言改为 `sorted(outcomes) == ["AuthenticationError", "success"]`；锁定范围用例固定两条语句，并校验第二条来自 `lock_many`（`id IN` 前缀、`ORDER BY id FOR UPDATE` 后缀）；移交回滚用例限定错误消息为「关联会员档案失败」，并用替身确认 `delete_member_link` 以账号 3 调用一次；启动成功用例在 `worker.start` 内断言事件仍为空，证明成功日志写在资源就绪之后。
- 落实不阻塞建议：生命周期替身记录级别，失败事件断言 `logging.ERROR`；日志查询处理器用例断言时区参数和同一快照；补首次教练关联、`open_log_snapshot`/`query_logs` 直接调用和各写操作日志名的用例；新增 `tests/integration/test_auth_queries.py` 覆盖 MySQL 的 `LOCATE` 关键字分支。
- 登录路径补关联复核：`lock_profile_links(recheck=True)` 在锁定档案行后对已存在的关联行做锁定读，避免登录事务沿用账号锁之前的读视图返回移交前的档案编号。
- 在仓库根目录执行 `python -m pytest tests -m 'not mysql' -q -rs`，388 项通过、23 项 MySQL 用例排除。
- 随后在本机仅监听回环地址的 MySQL 8.4.10 实例上，使用独立测试库 `gym_auth_test` 和临时测试配置执行 `python -B -X utf8 -m src.cmd.test mysql --config <临时测试配置路径>`。5 项账号并发、移交回滚与关键字查询用例全部通过；MySQL 套件 22 项通过、1 项失败，388 项按模式排除。失败项为已知的 `test_mysql_cli_reaches_login_and_exits`：候补核对与推荐刷新回调仍是占位，两条「后台任务执行失败」写入标准错误，触发空输出断言。测试配置和密码保存在仓库外的临时文件，测试库表由夹具清理。

### [2026-11-27] AUTH/LOG 合并回归与 PR #15 复审验证

- 环境为 Windows、Python 3.13.12；项目虚拟环境未就绪，使用临时目录安装的 pytest、argon2-cffi 依赖，通过 `PYTHONPATH` 运行，未修改仓库环境。
- 在仓库根目录执行 `python -m pytest tests -m 'not mysql' -q -rs`，380 项通过、22 项 MySQL 用例排除。新增账号服务用例覆盖重复关联已停用教练、移交释放旧关联、停用恢复、列表筛选和旧身份复核；用例层用例覆盖提交顺序、提交未知保留记录编号和失败不写成功日志；CLI 用例覆盖菜单固定动作、公共日志查询输入和本机日志命令。
- 日志用例新增 U+2028 不拆行与极端时间戳按损坏行跳过；交互用例覆盖操作名和请求编号超长时重新输入；菜单用例固定停用、恢复两个操作名。生命周期用例覆盖启动成功在装配完成后记录、启动失败记 `failed`、退出失败记 `failed`。
- 新增 `tests/integration/test_auth_concurrency.py`：两位管理员在空关联表上同时关联不同会员、并发互相停用管理员、锁定语句范围与移交失败回滚。本机没有可用的 MySQL 8.4 测试库，4 项按模式排除，待 `python -m src.cmd.test mysql --config config.test.json` 运行。

### [2026-11-27] 审计遗留项回归

- **本地**：Windows，仓库 `.venv`（Python 3.13.9、pytest 8.4.2），在独立工作树（分支 `fix/audit-leftovers`，基于 `dev` 的 `218fafe`）根目录运行 `python -B -X utf8 -m src.cmd.test unit`，416 项通过，21 项 MySQL 用例按模式排除。签到单元测试新增 `test_committed_correction_reports_log_exception_and_keeps_result`：`log_event` 抛 `RuntimeError` 时标准错误只有一行固定提示、异常消息不出现，更正结果已提交；该用例在修正前的代码上失败（输出为旧提示文字）。契约测试 `python -B -X utf8 -m unittest discover -s tests/contracts -p "test_*.py"` 9 项通过。
- **labs 环境运行**：专用测试环境（labs，Debian 13，Python 3.13.5、pytest 8.4.2，本机 MySQL 8.4 的 `gym_system_test` 库）。先在提交前的工作树快照上以 `mysql` 模式只跑 `tests/integration/test_db_error_mapping.py`（经 `PYTEST_ADDOPTS` 指定路径），3 项通过：唯一键重复（1062）与外键失败（1452）为 `IntegrityError`；CHECK 违反（3819）不是 `IntegrityError`，驱动抛出的是 `OperationalError`。再在提交 `4e0d23b` 上以 `all` 模式运行全套，命令 `python -B -X utf8 -m src.cmd.test all --config config.test.json`，440 项中 439 项通过、1 项失败，用时 123 秒，唯一失败是已知基线 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`，报告 `20261127-092247-audit-leftovers-4e0d23b.log`。
- 集成测试中没有覆盖到课更正业务流程的用例，日志失败分支由单元测试覆盖。

### [2026-11-27] PR #11 合并后的会员域复查

- **CI 记录**：PR #11（`feat/member-crud-v2`，提交 `81b92fb`）的 GitHub Actions 运行 45960781449，以及合并提交 `218fafe` 推送 `dev` 后的运行 45964942044，结论均为 success。数据库作业在 MySQL 8.4 服务容器执行 `python -B -X utf8 -m src.cmd.test all --config config.test.json`，两次均为 435 项通过、1 项失败；唯一失败是已知基线 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`（周期任务回调占位），由工作流按规则容忍。`tests/integration/test_member_idempotency.py` 的 3 个同编号并发建档用例在通过项内。工作流容忍分支的提示文字原本写死“363/364”，本轮改为只说明唯一失败为已知占位项。
- **本地回归**：Windows，仓库 `.venv`（Python 3.13.9、SQLAlchemy 2.0.55、PyMySQL 2.2.8、pytest 8.4.2），分支 `fix/member-audit`（基于 `dev` 的 `218fafe`）。仓库根目录执行 `.venv/Scripts/python.exe -B -X utf8 -m src.cmd.test unit`，444 项通过，25 项 MySQL 用例按模式排除，其中 4 项为本轮新增的会员档案集成用例。会员域五个单元测试文件单独运行 98 项通过，修正前为 69 项。`.venv/Scripts/python.exe -B -X utf8 -m unittest discover -s tests/contracts -p "test_*.py"` 9 项通过。
- **修正内容**：建档重试只认 MySQL 1062；请求编号格式校验移到开启会话之前（合同 4.2），服务层保留校验作为防线；改资料提交未知时带上会员编号；操作日志调用带 `request_id`（`log_event` 仍为占位），日志失败经 `report_log_failure` 输出固定提示、不影响已提交结果；五份会员测试删除 sqlalchemy 替身，改为断言完整 SQL 文本、参数和 UTC 时间戳来源，并补输入校验、重试使用新会话、日志失败等用例。
- **变异检查**：用未入库的一次性脚本在内存中改写会员域源码后逐项运行会员域单元测试，不改动源码文件。自备脚本 26 项全部被测试发现：INSERT 列与参数、SELECT 列清单、UPDATE 多改状态、COUNT 与分页条件不一致、分页丢筛选参数、LIMIT/OFFSET 以外的 WHERE 拼接、建档/改资料/操作记录用本机时间、1062 判断放宽、重试不带原编号、日志字段与兜底范围、建档与改资料的提交未知（含记录编号）、建档与核实不在事务前校验编号、服务层的幂等命中三条件、记录改取传入身份、重放跳过复核、核实接口不规范化编号、去掉 admin 写权限、删状态与关键词校验、删会员无档案守卫。另用单元测试审计脚本 71 项复核：修正前存活 11 项，按发现补测试后除两处外全部被发现——一处为等价变异（把输入校验挪到构造仓储之后，仍在加锁之前），一处经 `verify_actor` 不可达（列表对四种角色以外的身份）。最后把两处 UTC 时间替身合并为 `tests/support/clock.py`，回读用例改用库里生成的编号与时间戳作断言；合并后两套变异的结论不变。仓储回读改用 `from_db_utc` 后，自备 26 项与涉及两个仓储的 18 项审计变异重跑结论不变，其中“回读不补时区”的两项按新写法重新锚点。
- **labs 环境运行**：专用测试环境（labs，Debian 13，Python 3.13.5、pytest 8.4.2，本机 MySQL 8.4 的 `gym_system_test` 库）。分支变基到合并 PR #16 后的 `dev`（`c23d81b`）之后，在提交 `e77fa03`（分支上最后一个改动代码与测试的提交）上以 `all` 模式运行全套，命令 `python -B -X utf8 -m src.cmd.test all --config config.test.json`，473 项中 472 项通过、1 项失败，用时 169 秒，唯一失败是已知基线 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`，报告 `20261127-101430-fix-member-audit-member-rebased-e77fa03.log`。变基前在 `a158443` 上以同样方式运行，469 项中 468 项通过、1 项失败，用时 137 秒，报告 `20261127-093034-fix-member-audit-a158443.log`；更早在中间提交上跑过一次只含会员集成用例的子集（`mysql` 模式，7 项通过）和四次全套（同为 468 项通过、1 项已知失败），报告同在服务器报告目录。通过项包含 `test_member_profile.py` 的 4 项（列表分页、筛选与 LIKE 转义按字面量匹配，会员只能查到本人、教练被拒绝、管理员可查全部，非法输入不覆盖旧值，建档时间戳按 UTC 写入）和 `test_member_idempotency.py` 的 3 项，修正后的建档重试路径随并发用例复跑。CHECK 违反（MySQL 3819）在 PyMySQL 中归入 `OperationalError` 一点，起初只依据驱动错误码表，后由 `tests/integration/test_db_error_mapping.py` 在同一环境的真实库上验证（PR #16）：唯一键重复（1062）与外键失败（1452）为 `IntegrityError`，3819 不是；单元测试用外键失败（1452）代表“非唯一键的 IntegrityError”。

### [2026-11-20] 签到与评价合并回归

- 在评价工作树根目录，使用 Windows 上的 Python 3.10.6 虚拟环境运行 `python -B -X utf8 -m src.cmd.test unit`。契约、单元和 API 共 346 项通过，18 项 MySQL 用例按模式排除，Starlette 发出 1 条 HTTPX 弃用提示。
- 使用 MySQL 方言编译预约锁查询并模拟会话，核对单一锁方法、预约主键参数绑定、`FOR UPDATE` 和未命中时返回 `None`。
- 完整后端回归实测 363 项通过、1 项已知失败。MySQL 评价集成用例 11 项全部通过，覆盖同一预约并发提交防重和不同预约并发提交。已知失败为 `test_mysql_cli_reaches_login_and_exits`，后台任务的错误输出触发了标准错误流为空的断言。

### [2026-11-20] PR #13 复核验证

- 在 Windows 上使用原仓库的 Python 3.10.6 虚拟环境，从评价工作树根目录执行 `python -B -X utf8 -m src.cmd.test unit`。317 项通过，其中 36 项为评价单元测试。18 项 MySQL 用例按模式排除，Starlette 发出 1 条 HTTPX 弃用提示。
- 单元回归覆盖停用账号的评价提交、详情与列表，验证授权使用复核后的身份。操作日志失败时检查脱敏提示、已提交评价和体测结果，以及统一异常处理返回的核实编号。另有用例覆盖标准错误流不可写时的体测结果。
- 使用仅监听 `127.0.0.1` 的临时 MySQL 8.4.13 和独立的 `gym_pr13_test` 库。在 PowerShell 中设置 `$env:PYTEST_ADDOPTS = 'tests/integration/test_reviews.py'`，运行 `python -B -X utf8 -m src.cmd.test mysql --config <临时测试配置路径>`，11 项全部通过。验证评分与留言持久化、授权总数与分页、停用账号复核、行锁等待、写入回滚、同一预约并发防重和不同预约并发提交。
- 清除 `PYTEST_ADDOPTS` 后通过同一命令运行完整 MySQL 套件。17 项通过、1 项失败，317 项按模式排除，退出码为 1。失败项为 `test_mysql_cli_reaches_login_and_exits`。CLI 正常显示登录菜单并以 0 退出，候补对账和推荐快照刷新占位回调产生的两条「后台任务执行失败」触发了标准错误空输出断言。

### [2026-11-17] PR #13 本地 MySQL 验收

- 在 `feat/reviews` 的 `8f0ffd5` 上，使用 Windows、Python 3.10.6、pytest 8.4.2 和仅监听本机的 MySQL 8.4.13 临时实例。在仓库根目录执行 `python -B -X utf8 -m src.cmd.test mysql --config <临时测试配置路径>`，使用独立的 `gym_acceptance_test` 库。
- 6 项通过、1 项失败，退出码为 1。320 项按 MySQL 模式排除。通过项覆盖体测授权与行锁、订单与收款回滚、订单付款唯一约束、营收导出时间边界和可重复读快照。
- CLI 启动退出用例显示登录菜单且退出码为 0。候补对账和推荐快照刷新回调均抛出 `NotImplementedError`，导致标准错误输出两条「后台任务执行失败」，触发空输出断言。课程评价的同一预约防重及不同预约并发提交仍待专用 MySQL 用例验证。

### [2026-11-17] PR #13 课程评价评审回归

- 在评价工作树根目录使用 Windows 上原仓库的 Python 3.10.6 虚拟环境运行 `python -B -X utf8 -m src.cmd.test unit`。320 项通过，其中 41 项为评价回归。7 项 MySQL 用例按模式排除，Starlette 发出 1 条 HTTPX 弃用提示。
- 新增 3 项使用真实身份复核服务的 SQLite 用例，覆盖停用账号的评价提交、详情和列表。日志回归验证提交后的故障提示只包含操作名和异常类型。MySQL 入口因缺少 `config.test.json` 在连接数据库前退出。

### [2026-11-17] PR #12 签到评审回归

- Windows、Python 3.10.6。在仓库根目录运行 `.venv/Scripts/python.exe -B -X utf8 -m src.cmd.test unit`，308 项通过，其中 29 项为签到测试。7 项 MySQL 用例按模式排除，1 条 Starlette TestClient 的 HTTPX 弃用提示。API 用例在允许 Windows 本地回环连接的环境运行。
- 新增课后签到重试、过期余量模拟、UTC 写入拒绝无时区值及审计写入失败回退用例。权限测试对比范围外预约和不存在的预约。CLI 用例核对失败日志字段及对应的菜单动作。
- 专用 MySQL 模式因缺少 `config.test.json` 在连接前退出。待在专用数据库验证同一预约并发签到和并发更正只写入一次，等待课次锁后读取当前余量，以及更正与结算竞争。

### [2026-11-08] 签到与评价本地联调

- 两个分支均基于远端 dev 的 771aff7。以签到仓储的预约锁和评价分支的统一异常处理组装临时副本，运行 Python 3.10.6 的 `python -B -X utf8 -m src.cmd.test unit`，344 项通过，7 项 MySQL 用例按模式排除，1 条 Starlette HTTPX 弃用提示。
- 临时 SQLite 用例预置身份及预约，分别执行开课签到和课后补签。评价在签到状态下被拒绝，写入模拟结算结果后可提交和查询，重复提交返回冲突。真实登录、预约、消课和日志文件待接入验证。

### [2026-11-08] 课程评价验证（REVIEW-01、REVIEW-02）

- 环境为 Windows、Python 3.10.6。在评价工作树中使用原仓库的 `.venv` 执行 `python -B -X utf8 -m src.cmd.test unit`。317 项通过，其中 38 项为评价回归，7 项 MySQL 用例按模式排除。Starlette 的 `TestClient` 发出 1 条 HTTPX 弃用提示。
- 使用 SQLite 预置已完成预约，验证提交与回滚、原评价保留、评分和留言边界、跨会员与跨教练的数据隔离、稳定分页、分页总数、CLI 取消及缺失记录提示。用 MySQL 方言编译锁定查询，并模拟 MySQL 的重复键和死锁错误验证异常映射与重试。回归还核对评价提交后才发送成功事件，事件只含操作标识及编号，日志故障不影响评价结果。
- 待专用 MySQL `_test` 库和测试配置就绪后，运行 `python -B -X utf8 -m src.cmd.test mysql --config config.test.json` 验证数据库环境。当前命令因缺少本地配置而在连接数据库前退出。现有 MySQL 套件需补评价用例，验证同一预约的重复提交及不同预约并发写入。真实消课和登录待联调。

### [2026-11-08] 普通签到与到场更正回归（ATT-01、ATT-04）

- Windows、Python 3.10.6。在仓库根目录运行 `.venv/Scripts/python.exe -B -X utf8 -m src.cmd.test unit`，304 项通过，其中 25 项为本轮新增签到用例。7 项 MySQL 用例按模式排除，另有 1 条 Starlette TestClient 的 HTTPX 弃用提示。
- 使用 SQLite 合成预约验证开课与下课边界、角色范围、重复操作保留原时刻、课后补签和取消签到。核对课包余额及门禁记录，注入写入故障后验证回滚，验证更正提交后输出审计和日志输出故障时保留业务结果。CLI 用例覆盖确认、取消及结果展示。
- MySQL 测试命令因缺少专用 config.test.json 在连接前退出。现有 MySQL 套件需补签到行锁与到场更正和结算竞争的用例。真实登录、教练学员名单及审计日志文件待联调。

### [2026-11-08] 签到开发基线（ATT-01、ATT-04）

- 从同步后的 `origin/dev`（`771aff7`）建立 `feat/attendance`。在 Windows 上使用 Python 3.10.6 创建仓库本地 `.venv`，以 UTF-8 模式安装 `requirements/all.txt` 和 `requirements/dev.txt`。`pip check` 通过。
- 在仓库根目录运行 `.venv/Scripts/python.exe -B -X utf8 -m src.cmd.test unit`。契约、单元和 API 适配共 279 项通过，7 项 MySQL 专用用例按模式排除。Starlette 的 `TestClient` 发出 1 条 HTTPX 弃用警告。

### [2026-10-23] PR #9 修复与功能清单排序验证

- **环境与基线**：Windows，使用仓库 `.venv/Scripts/python.exe`。PR #9 的独立临时副本回归为 273 项通过、7 项 MySQL 用例排除、1 条 TestClient 依赖弃用提示；该结果与原测试记录一致。
- **针对性回归**：在仓库根目录执行 `.venv/Scripts/python.exe -B -X utf8 -m pytest tests/unit/db tests/unit/test_report_cli.py tests/unit/test_actor_verification.py tests/unit/test_measurement.py tests/contracts -q -p no:cacheprovider --tb=short --basetemp tmp/pr9-focused-tests`，182 项通过。
- **完整回归**：在仓库根目录执行 `.venv/Scripts/python.exe -B -X utf8 -m pytest tests -m 'not mysql' -q -rs --tb=short --basetemp tmp/pr9-regression-tests -p no:cacheprovider`，279 项通过、7 项 MySQL 用例排除，1 条 FastAPI/Starlette TestClient 的依赖弃用提示。
- **新增 6 项**：纽约夏令时回拨覆盖 UTC 正序及倒序，真实 SQL 同时验证半开结束边界；跨批次导出模拟时钟跨过课次结束时刻，验证两条课次仍使用同一统计时刻；身份复核分别在账号表、会员关联表与教练关联表查询失败时返回安全 `StorageError`，并把事务交给调用方处理。
- **调用方与清单**：合同测试核对权益导出及仓储统计签名；CLI 测试确认权益导出直接传入身份。CSV 与合并版本逐行内容核对：223 条记录、223 个唯一 ID、53 个模块，完整记录多重集合一致，同一模块连续且按 ID 自然顺序排列，UTF-8 BOM 和 LF 换行保留。
- **后续验证前提**：当前缺少专用 `config.test.json`，真实 MySQL 的事务、锁与快照仍待专用入口验证；登录和统一错误处理接入后继续运行 CLI 完整流程。

### [2026-10-21] 体测、收款和报表迁移回归

- **环境与命令**：Windows、Python 3.13.14，在仓库根目录安装 `requirements/all.txt` 与 `requirements/dev.txt` 后，执行 `.venv/Scripts/python.exe -B -X utf8 -m src.cmd.test unit`：273 项通过、7 项 MySQL 用例按模式排除。FastAPI/Starlette TestClient 的 HTTPX 弃用提示为 1 条依赖警告。
- **新增覆盖**：体测 57 项、当前身份复核 43 项、CLI 36 项、收款与报表 SQL 17 项、报表服务与会话 27 项，共新增 180 项。SQLite 用真实表和查询验证授课截止、再次预约、互斥权益分类、教练课次去重、筛选分页及当前账号关联变化。CLI 测试覆盖取消、确认、翻页、权限菜单和导出文件失败。
- **导出与事务**：验证实际 SQL 跨 500 行批次保持筛选，10,000 行成功与 10,001 行拒绝，空数据只含表头，中文与 UTF-8 BOM、文本公式前缀及负数金额、编码失败、读取错误转换和 Session 关闭释放。
- **发现与修复**：修正导出读取失败的异常类型、当前权益导出的历史时刻输入、超大分页导致驱动溢出，以及时间转换超出 UTC/MySQL 范围。体测还验证回滚与提交结果未知携带原记录编号；日志写入失败保留已提交的体测结果并给出安全提示。
- **MySQL 验证准备**：`tests/integration/test_measurements.py` 增加 2 项，`test_reports.py` 增加 4 项，覆盖体测授权和行锁、付款与订单回滚、每订单唯一付款及跨批次一致性快照。单独收集这两份文件得到 6 项显式跳过，提示使用专用测试入口。当前缺少 `config.test.json` 和专用 `_test` 数据库，真实 MySQL 尚未运行。
- **后续执行前提**：准备按 `config.test.json.example` 创建的专用测试配置与 `TEST_DB_PASSWORD`，在仓库根目录运行 `.venv/Scripts/python.exe -B -X utf8 -m src.cmd.test mysql --config config.test.json`；预期专用用例实际执行并回收测试表，配置或连接失败时先检查测试库后缀、标记与凭据。真实登录、销售与日志依赖接入后再记录完整 CLI 主流程结果。

### [2026-10-20] 架构、骨架与全文档最终审计

- **范围与方法**：按 `code-review` 分模块检查后端领域与基础设施、浏览器代码，按 `doc-audit` 双向比较总览、前后端分册、公开签名、数据字段和实际文件，再按 `doc-writing` 修正参与指引。新增功能均有入口与合同，业务占位和真实执行结果分别记录。
- **发现与修复**：补三个新仓储、内部预约与通知协作、统一候补结束时刻、消课持久化及四个销售来源复合外键；修正旧卡字段、停用限制、归档与关联说明。健身房卡详情与列表改用根记录和类型子表聚合，连接层缺表检查加入回归覆盖。补会员资料订单、签到和结束课次入口；修复退出迟到覆盖新会话、大整数编号丢精度、默认 HTTP 404/405 错误格式与空版本表错误转换。
- **后端验证**：仓库根目录执行 `.venv/Scripts/python.exe -B -X utf8 -m src.cmd.test unit`，93 项通过、1 项 MySQL 用例排除，其中 API 22 项、合同 10 项。另执行 `python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py -v`，9 项通过。测试覆盖来源外键、35 表初始化声明、HTTP 大编号/非法编号/统一错误、Worker 默认启停及超时重试、快照交换期间刷新请求保留、聚合数据类字段和连接层缺表处理。
- **前端验证**：`frontend/` 下 `npm test` 56 项通过、`npm run build` 通过。启动 `npm run dev` 后，在另一终端设置 `PLAYWRIGHT_CHANNEL=msedge` 并执行 `npm run test:e2e -- --workers=1`，5 项通过且进程以 0 退出；认证响应使用模拟数据。浏览器端尚未覆盖身份恢复重试成功后的导航，业务认证仍未与真实后端联调。
- **静态验证**：Python `compileall` 通过。24 份 Markdown、173 处本地文件及标题链接通过，包含总览按负责人定位与后端会员建档查阅路径；CSV 223 项、12 列、ID 唯一、引用有效、依赖无环。清除 `AGENTS.md` 行尾空格后 `git diff --check` 通过。本地设计草稿不纳入提交。
- **环境提示与限制**：FastAPI TestClient 提示 HTTPX 兼容方式弃用，pytest 缓存目录权限警告均未影响断言结果。真实 MySQL DDL、CHECK/外键执行、事务回滚、锁与并发、真实登录和领域端到端流程尚未验证；生产反向代理配置明确为待部署验证示例。

### [2026-10-20] 测试迁移与认证回归

- **后端分类回归**：使用 `.venv/Scripts/python.exe -B -X utf8 -m src.cmd.test unit`，契约、单元和 API 共 72 项通过，1 项 MySQL 专用用例按默认模式排除。使用 `python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py -v`，9 项契约测试通过。
- **JWT 回归发现**：补齐 FastAPI、PyJWT、HTTPX 后，原认证测试中正常会员令牌的 `/me` 返回 401。PyJWT `require` 对 `member_id` 或 `coach_id` 的 null 值视作缺失；代码合同要求声明存在但允许合法空档案值。
- **修复与覆盖**：JWT 必填集合只包含非空声明，应用层检查两个档案声明都存在，再按角色校验正整数或 null。API 测试现覆盖会员、教练、前台、管理员令牌往返及档案声明缺失，`tests/api` 共 10 项通过。
- **其他检查**：Python `compileall` 通过；`git diff --check` 仅报告既有 `AGENTS.md:23` 行尾空格。真实 MySQL 未连接。
- **验证边界**：API 使用 Logic 替身验证 HTTP/JWT 行为；认证 Logic 仍是占位。浏览器测试不代替真实业务 API 联调；MySQL 初始化、事务及并发用例尚未执行。

### [2026-10-20] 浏览器骨架构建与路由回归

- **安装**：在 `frontend/` 执行 `npm ci --cache ../tmp/npm-cache`，安装完成后 npm 报告 0 项漏洞；Node 支持范围与 jsdom、Vitest 要求统一。
- **构建与单元测试**：执行 `npm run build`，TypeScript 检查及 Vite 生产构建通过；执行 `npm test -- --reporter=dot`，5 个测试文件、33 项通过。
- **浏览器测试**：在一个终端执行 `npm run dev`，另一个终端设置 `PLAYWRIGHT_CHANNEL=msedge` 并执行 `npm run test:e2e -- --workers=1`；5 项 Edge 浏览器测试通过，测试进程正常退出并复用 Vite 服务。
- **发现与修复**：空 API 基址回退到同源 `/api`；令牌恢复请求遇到 `action=exit` 时，路由守卫优先保留服务不可用页面；退出错误也清除凭据并保留安全提示。新增对应单元和浏览器用例。
- **验证边界**：浏览器认证路由使用模拟响应，认证 Logic 和业务页仍为占位；真实后端登录、业务 API、MySQL 与并发验收未运行。

### [2026-10-20] requirements 分组迁移检查

- **检查范围**：`requirements/core.txt`、`web.txt`、`dev.txt`、`all.txt` 的组间引用，以及文档和测试入口中的安装路径。
- **依赖结构检查**：`all.txt` 组合 `core.txt` 与 `web.txt`；各被引用文件均存在；`web.txt` 只声明 Web 运行依赖，需和 `core.txt` 一起安装；`dev.txt` 只声明测试工具。
- **路径检查**：仓库内未发现旧根目录依赖文件路径的实际引用。
- **回归结果**：默认单元测试 62 项通过、1 项跳过、1 项排除；`compileall` 通过；`git diff --check` 除既有 `AGENTS.md` 行尾空格外无新增问题。

### [2026-10-19] Web API 与周期 Worker 骨架回归

- **检查范围**：新增 Web 登录/身份/退出路由、JWT 解析、App ASGI 生命周期、周期调度、配置解析和既有 CLI/Logic 骨架。
- **默认单元测试**：仓库根目录执行 `python -B -X utf8 -m src.cmd.test unit`，62 项通过、1 项跳过、1 项 MySQL 专用用例按模式排除。直接运行 `pytest` 会触发 MySQL fixture 的显式模式检查，不作为默认测试入口。
- **语法检查**：`python -B -X utf8 -m compileall -q main.py src tests` 通过。
- **API 测试状态**：`tests/test_web_api.py` 因环境缺少 FastAPI 与 PyJWT 而跳过；HTTPX 已安装。API 路由、令牌签发和 ASGI 生命周期尚未在当前环境执行。
- **验证限制**：未连接 MySQL，未验证真实 ASGI 服务、数据库启动关闭、并发或领域流程。

### [2026-10-19] 后端文档审计修正回归

- **检查范围**：Logic 注解名称、候补历史约束、候补系统 Service 签名、App/Worker 生命周期状态和源码文档引用。
- **审计与修复**：审计确认 119 个用户 Logic 签名、现有 Service 合同和 v4 版本声明一致；发现五个 Logic 模块缺类型导入、候补历史唯一约束固定了未确认规则、递补操作缺 Service 合同，以及生命周期描述超前于代码。已补齐导入和系统方法占位、移除唯一约束，并把 API/Worker 标为目标合同。
- **契约测试**：`python -B -X utf8 -m unittest discover -s tests -p test_contract_consistency.py -v`，9 项通过。新增检查确保 Logic 注解引用可解析，且 DDL 与后端分册都不以 `(member_id, session_id)` 唯一索引决定候补历史规则。
- **单元和语法检查**：`python -B -X utf8 -m src.cmd.test unit`，55 项通过，1 项 MySQL 专用用例排除；`python -B -m compileall -q main.py src tests` 通过。
- **验证限制**：未连接 MySQL，未验证 v4 DDL 执行、事务和并发；Web API、Worker、TUI 及真实业务流程仍未实现。

### [2026-10-19] v4 与 Logic 骨架同步回归

- **检查范围**：后端合同中的公共类型、Service/Repository 签名、Logic 映射、SQL 字段与版本；CLI 资源释放和基础交互格式化。
- **契约测试**：仓库根目录执行 `python -B -X utf8 -m unittest discover -s tests -p test_contract_consistency.py -v`，7 项全部通过。检查覆盖 16 个 Service 的 Session 参数、Logic 入口映射、v4 SQL 和公共类型。
- **单元测试**：执行 `python -B -X utf8 -m src.cmd.test unit`，53 项通过，1 项需显式 MySQL 模式的用例按测试入口规则排除。
- **静态检查**：`python -B -m compileall -q main.py src tests` 通过；格式化器所读 View 字段与 `contracts.py` 声明核对无缺失。
- **验证限制**：未连接真实 MySQL。DDL、外键、CHECK、事务隔离、锁竞争和业务流程需在独立 MySQL 测试库验证。直接运行完整 `pytest tests` 会触发 MySQL fixture 的显式模式保护；应使用 `python -m src.cmd.test unit` 或带配置的 `mysql/all` 模式。

### [2026-10-19] 架构分册迁入后的合同基线

- **检查范围**：后端分册接口与 SQL、前端功能 ID 和权限入口、CSV 编号及依赖、项目 Markdown 本地链接、契约测试文档路径。
- **清单结果**：`feature-list.csv` 共 223 行数据、12 列、223 个唯一 ID；类别分别为后端业务 96、前端 98、工程 17、测试 9、扩展 3。独立审计核对原有 100 个 ID 的负责人和状态均保留或可追溯，依赖无环。
- **文档结果**：后端 16 段 SQL 代码块迁入后保持原文；前端引用的功能 ID 均存在。17 份项目 Markdown 的本地文件和标题链接检查通过。
- **契约测试**：仓库根目录执行 `python -B -X utf8 -m unittest discover -s tests -p test_contract_consistency.py -v`，7 项运行、4 个测试方法通过、3 个测试方法中共 19 个断言失败。差异涉及新增 Logic 与领域数据类、`join_waitlist` 和 `waitlist_entry` 操作值、Service 的 Session 参数以及 v4 SQL 尚未进入源码。预约重复检查顺序、身份锁合同、结构版本消费者和当前导航测试通过；未删减这些断言。
- **其他检查**：`python -B -X utf8 -m compileall -q main.py src tests` 通过。当前 SQL 仍为结构版本 3；未连接 MySQL，未执行 v4 建表、事务、并发或业务流程验证。

### [2026-09-28] 契约测试从 10 个断言失败修复到 7/7 全通过

- **起点**：09-25 记录的基线——文档已是 v3、代码仍是 v2，`test_contract_consistency.py` 出现 10 个断言失败。本轮目标是让代码追上文档，把 7 个测试方法全部修绿。
- **定位方法**：写一次性只读诊断脚本，复用测试自身的 `parse_file`/`fields`/`sql_columns` 等辅助函数与 `setUpClass`，把三类差异（dataclass 字段、service/repo 签名、SQL 列）一次性列成清单，避免逐个跑测试试错。诊断脚本用完即删，不留在仓库。
- **逐测试修复**：
  - `test_current_schema_version`：代码 `CURRENT_SCHEMA_VERSION` 升到 3；测试原本硬编码 `2` 且只认 `ast.Assign`，改为同时支持带类型注解的 `ast.AnnAssign` 并接受 `int = 3` 字面量。
  - `test_booking_checks_duplicate_before_capacity` / `test_identity_revalidation`：v3 文档结构变了（无独立"预约规则"章节、身份锁契约写进各方法），更新测试正则匹配新结构。**注意**：中途发现自己一度误删了 4 句仍然有效的锁契约代码断言，核对到这 4 句原话在 `auth_service.py`/`account_repo.py` 里仍存在后恢复，避免放水。
  - `test_public_fields`：删除源码里文档未定义的类。
  - `test_service_repository`：拆分/新建 service 类、删 `ProductService`、逐个对齐方法签名和 repository。
  - `test_storage_fields`：删 v2 遗留表、对齐 12 张表列、修 18 个模型字段、补 11 个缺失模型。
- **命令与结果**：`python -m pytest tests/test_contract_consistency.py -v` → **7 passed**，逐条确认无放水。全量 `python -m pytest tests/` → 31 passed、19 failed、1 error。
- **验证边界**：契约测试只证明"文档=代码声明"一致，不代表 v3 SQL 在 MySQL 建表成功、并发锁正确或业务行为通过——所有业务方法仍是 `NotImplementedError`。失败的 19 项主要是 `test_sys_base.py` 按 v2 结构写的数据库迁移用例（v2→v3 大改后待同步）和 CLI 子进程用例，未连接真实 MySQL。

### [2026-09-25] v3 架构两轮静态审计

- **检查范围**：从业务场景反推会员归档、健身房卡与课包销售、赠卡、预约、取消、签到、消课、门禁、体测、评价和报表合同；从实现角度检查公共类型、SQL 复合外键、MySQL CHECK、索引、幂等负载、锁顺序和 v2→v3 历史映射。
- **第一轮发现与修正**：统一 `AccessService` 和登记权限；把入场来源改为可由数据库验证的判别字段与 XOR CHECK；补齐订单查询、赠卡规则版本、产品销售/赠送状态、课程快照、异常集合、账号关联、全局锁序和停机迁移协议。
- **第二轮发现与修正**：增加期限卡与次卡判别子类型，无损保留旧次卡总次数和剩余次数；补齐教练、课程模板和场地的公开合同与目标 SQL；限定普通签到为 `starts_at <= now < ends_at`；补充评价范围、收入分类、导出接口和体测授权索引。
- **静态结果**：最终独立复审未发现阻塞或高风险设计问题；`git diff --check` 通过，Markdown 代码围栏成对，旧混合权益接口术语扫描未发现需要处理的正式合同引用。
- **验证范围**：本轮没有执行 v3 MySQL 建表、迁移、服务行为或并发测试。后续实现需要在独立 MySQL 测试库验证三类门禁来源 XOR、最后一次次卡并发扣减、最后一节课并发预约、销售赠卡原子回滚、精确课次时长 CHECK 和迁移重跑。
- **现有契约测试结果**：在仓库根目录执行 `python -B -X utf8 -m unittest discover -s tests -p test_contract_consistency.py -v`，7 个测试方法中出现 10 个断言失败。失败集中在当前代码和测试仍要求结构版本 2、`CardKind/CardStatus`、旧 `OperationName`、`AccountLinkInput`、`ProductService` 及旧章节文本；存储字段与现有 SQL 的 v2 一致性检查仍通过。该结果作为 v3 实现同步的基线，不能表示 v3 SQL、服务或并发行为已经验证。

### [2026-09-24] 身份锁与数据库版本 2 迁移回归

- **检查范围**：核对 `verify_actor`、账号停用和档案移交的账号锁顺序、完整档案锁定行与事务持锁范围；核对版本 1 建表、版本 2 八个结构步骤、新库初始化、已有库迁移、应用启动、seed 与 fixture 的版本要求。
- **迁移用例**：替代连接覆盖新库从版本 1 连续升级到版本 2、部分索引已存在时跳过并完成剩余步骤、DDL 中途失败时保留已确认步骤，以及修复失败条件后再次执行。契约测试同时双向检查公开 Service 方法和架构签名。
- **命令与结果**：仓库根目录执行 `python -B -X utf8 -m unittest discover -s tests -p test_contract_consistency.py -v`，7 项通过；执行 `python -X utf8 -m src.cmd.test unit`，50 项通过、1 项 MySQL 用例排除；执行 `python -m compileall -q main.py src tests` 与 `git diff --check`，均通过。pytest 因工作区 `.pytest_cache` 无写权限产生 2 条缓存警告，不影响用例结果。
- **验证范围**：当前未连接真实 MySQL；DDL 隐式提交、CHECK 对已有数据的校验、索引执行计划和两个连接下的锁等待顺序仍需在独立测试库验证。账号相关业务方法仍是明确占位，契约测试只验证其签名和锁规则说明。

### [2026-09-24] 跨模块契约审计回归

- **检查范围**：按账号、会员/产品、课程/预约、签到/评价、体测/器械、报表、日志/基础框架分组，双向核对公开类型、服务与仓储签名、权限范围、状态流转、事务、锁顺序、幂等记录及统计口径。
- **发现与修复**：修正重复预约判断顺序、课次可见范围、账号档案关联当前读、课程模板快照语义、报表筛选与到课率、日志轮转/操作名/脱敏规则，并补齐任务归属和当前导航。最终语义扫描又发现“数据边界规则”的摘要仍先写容量、后写重复预约，已同步为先查重复预约，避免私教课满员时遮蔽 `ConflictError`。
- **命令与结果**：仓库根目录执行 `python -B -X utf8 -m unittest discover -s tests -p test_contract_consistency.py -v`，5 项通过；执行 `python -X utf8 -m src.cmd.test unit`，44 项通过、1 项 MySQL 用例排除；`git diff --check` 通过。pytest 因工作区 `.pytest_cache` 无写权限产生 2 条缓存警告，不影响用例结果。
- **验证范围**：契约测试只证明文档与声明一致；并发锁、权限执行、提交未知及真实 MySQL 快照行为仍需在各占位方法实现后验证。

### [2026-09-23] 文档契约与次卡空值约束复核

- **检查范围**：公共数据类字段和默认值、服务与 Repository 方法签名、SQL 列类型与可空性、功能列表 CSV 列数，以及默认测试入口。
- **命令与结果**：仓库根目录执行 `python -B -X utf8 -m unittest discover -s tests -p test_contract_consistency.py -v`，3 项通过；执行 `python -B -X utf8 -m src.cmd.test`，38 项通过、1 项 MySQL 用例排除；功能列表 88 行数据均为 9 列，`git diff --check` 通过。
- **验证范围**：本轮未连接 MySQL；次卡 CHECK 的 NULL 三值逻辑修复仍需在独立 MySQL 测试库执行建表和非法插入用例。

### [2026-09-23] 关闭失败与子进程回收回归

- **发现与修复**：从 dispose 注入异常时，原实现吞掉失败且清空 App 的引擎引用；现改为 StorageError 向上传播、失败保留引擎，命令输出原故障和安全关闭提示并返回 1。CLI 测试子进程补固定输入、超时及回收，测试库清理先回收本用例进程。
- **覆盖**：dispose 普通异常、EOF、Ctrl+C；部分启动失败与关闭失败同时发生；关闭失败后的重新清理；维护结果保留；测试库锁释放顺序；真实 CLI 帮助、管道输入、超时及中断；强制终止与非法超时参数。
- **命令与结果**：仓库根目录执行 `python -X utf8 -m src.cmd.test`，38 项通过、1 项 MySQL 用例排除；环境 Windows / Python 3.13.9 / pytest 8.2.0。`git diff --check` 通过。
- **验证范围**：真实 MySQL 登录菜单启动用例等待可用测试库；Windows 进程树强制结束与 POSIX 信号路径需要对应环境进一步实测，当前用例已核对本机强制结束的目标参数和等待顺序。

> 本节记录我们写测试时的总体思路（待项目骨架建立后补充，先占位）。

### 1. 测试分层（占位）

| 层级 | 测什么 | 工具（待定） |
|------|--------|--------------|
| 单元测试 | 独立函数 / 类的行为与边界 | — |
| 集成测试 | 模块间协作、接口契约 | — |
| 端到端测试 | 核心用户流程走通 | — |

### 2. 写法约定（占位）

- 按行为场景分组用例，而不是按被测函数罗列
- 接口格式是验收的一部分：列表零条、一条、多条均返回 Page，items 中为约定的 View；详情找不到或无权限时抛约定异常，不临时改成字典、列表、None 或错误文字。
- 涉及文件系统 / 数据库 / 网络的测试使用临时目录、独立测试库或模拟对象，不污染真实数据。模拟对象只代替某个依赖返回约定结果，例如模拟业务服务测试菜单；数据库事务仍需真实 MySQL 验证。

---

## 模板（复制以下结构添加新条目）

### [YYYY-MM-DD] 问题标题

- **现象**：观察到什么异常行为 / 测试怎么失败的
- **定位**：怎么找到根因的（日志、断点、二分、最小复现……）
- **根因**：问题的本质原因
- **修复**：怎么改的，为什么这样改
- **验证**：修复后用什么测试确认（新增了哪个回归测试）
- **教训**：（可选）下次怎么避免

---

## 问题记录

### [2026-09-20] 次卡、自动续购与 20/64/256 节赠课复核

- **变更**：有效期维持 30/90/365 天，赠课改为 20/64/256 节；次卡无期限、不赠课、每日只扣一次。新增每日入场记录和签名，SaleInput 删除手选生效日，首版结算后不再修改签到。
- **静态验证**：根目录运行 `python -B -X utf8 -m unittest discover -s tests -p test_contract_consistency.py -v`，3 项通过；65 个应用文件可按 Python 3.10 语法解析并在无第三方包路径时导入，376 个手写方法仍只抛 NotImplementedError。清单保持 88 项、9 列、编号唯一与 UTF-8 BOM。
- **SQL 样例验证**：直接提取设计中的 card_products 和 gym_entries 建表语句及续购末尾日期 SELECT，用一次性 SQLite 内存脚本核对 14 组固定配额/空值、4 组续购查询、6 组入场唯一约束/归属/扣减量场景，均通过。涵盖旧配额被拒绝、次卡不得赠课、未来卡参与接续、作废卡与次卡排除、同日换卡仍不能重复登记、隔日和不同会员可分别登记。
- **工具适配与限制**：首次试跑遇到 SQLite 不支持 MySQL 的 ON UPDATE 和 CHAR_LENGTH，检查脚本移除自动更新时间语法并补等价函数后通过；同时适配自增、索引名称及 FOR UPDATE。仓库 SQL 保留 MySQL 格式。该检查不验证 MySQL、并发或业务方法；同日最后一次再入场、跨午夜请求重试、并发续购和结算不可更正仍需后续业务测试。

### [2026-09-20] 赠课到期与永久历史查看规则复核

> 此条保留当时检查结果；赠课数量和剩余边界随后已按上方新记录调整。

- **变更**：固定月/季/年赠课 30/90/365 节，赠课随来源卡到期失效；教练提供未结算预约的补签入口；体测保留历史查看权，无有效预约时停止更新，再次预约恢复。公开返回类型保持不变，体测仓储补可信查询范围和时间参数。
- **静态检查**：根目录运行 `python -B -X utf8 -m unittest discover -s tests -p test_contract_consistency.py -v`，3 项通过；65 个应用 Python 文件可按 Python 3.10 语法解析、禁用第三方包路径时导入，363 个手写方法仍仅抛 NotImplementedError。CSV 保持 88 项、9 列、编号唯一和 UTF-8 BOM。
- **查询逻辑检查**：一次性脚本直接提取架构第 3.6 节 SELECT，在 SQLite 内存数据库注册具有相同空值规则的 LEAST 后执行；14 个场景通过，覆盖无预约、有效期间、下课自动截止、延迟消课/缺席、取消、原记录恢复预约、补录旧测量日期、多次预约、再次预约和其他教练的隔离。
- **验证边界**：上述查询检查只验证样例数据下的 SQL 筛选逻辑，不代表 MySQL 执行计划、事务隔离或整个权限流程通过。业务方法仍未实现，MySQL 建表、固定赠课 CHECK、会员行锁与并发读写尚未实测；卡到期后补签及结算需在实现后补行为测试。

### [2026-09-20] 门禁、私教赠课与 150 分钟上限复核

> 本条记录先前复核；赠课期限与数量等后续确认见上条，不能把旧待定项当作当前规则。

- **发现**：原来笼统的“次数”同时指向入场和消课；旧卡日期检查会使“不限使用期限”的赠课无法继续使用；签到原话未说明截止点。将后两项保留为待确认，未将建议写成已决定。
- **修正**：区分入场余额与私教节数；补次卡入场用尽的报表分类；私教模板为 1–150 整数分钟，排课时间差严格匹配；SQL 显式检查可空字段，避免 NULL 绕过固定天数规则；消课每次恰好 1 节，缺席不写扣课记录。
- **已执行**：仓库根目录运行 `python -B -X utf8 -m unittest discover -s tests -p test_contract_consistency.py -v`，3 项静态一致性检查通过。另用一次性脚本检查 65 个应用 Python 文件可按 Python 3.10 语法解析、禁用第三方包路径时可导入；362 个手写方法仍仅抛 NotImplementedError。
- **文档验证**：94 处本地文件及标题链接通过；私教章节改名后目录锚点确有遗漏，已修复。另修正一次性链接检查器对文件名内括号的解析，PDF 引用本身有效。功能清单为 88 项、9 列，编号唯一且保留 UTF-8 BOM；`git diff --check` 通过。
- **后续业务用例，尚未执行**：最后有效日 23:59:59.999999 与次日 00:00；30/90/365 天跨月及闰年；150 分钟与多 1 秒；空值绕过卡约束；取消/缺席只释放私教占用；体测边界及越界；最后一节赠课的并发预约。这些需要业务实现和独立 MySQL 测试库，静态通过不能代替它们。

### [2026-09-20] 数据格式的语义复核与持续检查

- **发现与修正**：空分页参数、卡提醒有效日期、档案移交、历史统计含义、课程快照、课次收尾、提交未知编号和查询入口存在缺口；修正设计并同步骨架。补充整数/Decimal/时间边界、状态对应的空值、报表口径与请求摘要格式。
- **已执行**：在仓库根目录运行 `python -B -X utf8 -m unittest discover -s tests -p test_contract_consistency.py -v`，3 项检查通过；核对公共数据字段/默认值/枚举、服务及数据访问方法签名、16 张业务表与模型的列类型和可空性。schema_versions 是结构版本元数据，不对应业务模型。
- **骨架验证**：65 个应用 Python 文件可按 Python 3.10 语法解析，并在禁用第三方包路径时导入；360 个手写方法仍仅抛 NotImplementedError，未加入业务实现。
- **当时边界**：静态检查只能发现文档与声明不一致。未执行 MySQL 建表、并发事务或业务行为测试；当时未定规则的后续确认与遗留问题见上条记录及架构第 10 节。

### [2026-09-20] 文件骨架与签名一致性检查

- **检查范围**：检查骨架结构和类型，未运行业务测试，也未执行 MySQL 建表。
- **结果**：65 个 Python 文件可在禁用第三方包路径的环境中导入；350 个手写函数或方法均有参数与返回类型注解，函数体仅抛 NotImplementedError。
- **接口对齐**：原设计中的 75 个服务及收款数据访问签名逐项匹配；50 个共用数据类的字段、默认值与装饰器匹配；全部手写函数的类型引用可解析。
- **后续验证**：这些检查只能说明骨架可导入且签名一致，不能代替未来的权限、事务、并发或 CLI 流程测试。

### [2026-09-20] 设计文档与接口格式检查

- **检查范围**：本次是文档检查，未启动应用或执行真实 MySQL 业务测试。
- **Python 示例**：19 个代码块通过语法解析，50 个数据类可在内存中加载，85 个接口方法的类型引用可解析；检查了统一异常处理的继续、重新登录、退出、结果核实，以及取消不记错、异常只记录一次、日志不含异常敏感原文、日志失败保持核实动作。
- **SQL 静态检查**：17 张表的名称不重复，外键引用的表、字段与类型匹配。尚未在 MySQL 执行，不能据此断言约束、事务与并发行为已通过。
- **功能清单**：86 行、9 列，保留全部原有 40 个 ID；负责人符合暂定分工，状态未因分配任务而改为已实现；UTF-8 BOM 与功能编号引用有效。
- **文档一致性**：核对本地链接和标题锚点，清除旧技术栈文件及 errors.py 的引用；后续改返回类型时同时更新调用方与格式测试。

### [2026-09-23] SYS 基础实现审计报告复核

> 本条记录审计当时的结果；连接池关闭行为和测试数量已由本页顶部同日记录更新。

- **复核结果**：确认初始化完成表的记录时机、只读结构检查的多余提交、连接池关闭容错、密码验证异常范围和配置路径说明需要修正。配置解析按数据库、日志和通用字段拆分，公开 `load_config()` 签名保持不变。
- **排除误报**：`gym_entries.(membership_id, member_id)` 已复合引用 `memberships.(id, member_id)`，而 `memberships.member_id` 又引用 `members.id`，不能写入不存在或不属于该卡的会员；架构规定的 5 个查询索引也都存在。空 `DB_PASSWORD` 覆盖和空数据库密码是已经确认的部署配置语义，补充到架构说明后保留。
- **当时验证**：运行 `python -m compileall -q src tests`、`python -B -X utf8 -m unittest discover -s tests -v` 和 `git diff --check`，当时 3 项契约检查通过。另用临时配置核对文件密码、显式空环境变量和相对日志目录，用模拟连接核对第三张表失败时只报告前两张已确认表；当时连接池关闭异常不会向外传播，现已改为抛出 `StorageError` 并保留引擎供重试。
- **限制**：当前环境未安装 Argon2 运行依赖，也未连接真实 MySQL；外键执行、DDL 隐式提交、连接中断和查询执行计划仍需在独立 MySQL 测试库验证。

> 后续发现问题继续追加，保留旧记录与失败的定位过程。


### [2026-09-23] SYS 基础功能检查

> 本条记录统一测试入口刚建立时的结果；当前结果见本页顶部同日记录。

- **命令**：仓库根目录执行 python -X utf8 -m src.cmd.test。
- **当时结果**：pytest 收集 3 项静态契约检查并全部通过；检查字段默认值、接口签名、SQL 列类型和可空性，不连接数据库。
- **补充检查**：python -X utf8 -m src.cmd.test --help 可在无配置时显示帮助；mysql 模式缺少 --config 返回 1；python -m compileall -q main.py src tests 通过。
- **未运行**：本机没有可用的独立 MySQL 8.4 测试服务，未执行真实建表、锁、事务、seed 或并发场景；日志和统一错误处理不在本轮范围内。


### [2026-10-26] 会员域单测发现的三个缺陷

- **命令**：`py -3 -B -X utf8 tests\unit\db\test_member_repo.py`、`tests\unit\test_member_service.py`、`tests\unit\test_member_logic.py`（本机未安装 pytest 与 sqlalchemy）。
- **缺陷 1**：`MemberView` 只传了 `id` / `name` / `phone` / `status`，漏掉 `archived_at`、`created_at`、`updated_at`，构造即 `TypeError`。修复：按 `contracts.py` 补齐 7 个字段。
- **缺陷 2**：测试里的 `sqlalchemy` 替身会遮蔽仓库已安装的真包。修复：替身加 `__dsh_stub__` 标记，检测到真包即跳过注入。
- **缺陷 3**：`import src.logic.member_logic` 会先执行 `src/logic/__init__.py`，它 import `LogicBundle`，进而把全部 Logic、Service、仓储拉进来；其中 `measurement_repo` 在顶层 `from sqlalchemy import DateTime, Numeric, bindparam, text`，`payment_repo` 在顶层 `from sqlalchemy import Numeric, bindparam, text`（2026-11-27 复核更正：原记录把两个文件的导入写成同一行），替身只提供 `text` 时报 `ImportError: cannot import name 'Numeric'`。修复：替身补齐这四个名字。
- **结果**：三个文件分别 Ran 14 / 36 / 10，全部 OK。
- **限制**：本机未连接真实 MySQL，未验证 CHECK 约束、`DATETIME(6)` 精度与 `SELECT ... FOR UPDATE` 行锁；这些属 TEST-02、TEST-06、TEST-08。


### [2026-10-30] OperationRepository 与幂等竞态单测

- **命令**：`py -3 -B -X utf8 tests\unit\db\test_operation_repo.py`、`tests\unit\test_member_conflict_retry.py` 与三份会员测试（本机未安装 pytest 与 sqlalchemy，使用带标记的替身）。
- **新增覆盖**：`get_by_request` 未命中与行映射；`lock_by_request` 生成 `FOR UPDATE`；`create` 的列与参数、写入后回读失败抛 `StorageError`；`create_member` 遇 `IntegrityError` 重试一次、连续两次冲突转 `StorageError`、其他数据库错误不重试直接转 `StorageError`。
- **结果**：仓储 14 + 服务 36 + 用例 10 + 竞态 3 + 请求记录 6，合计 69 个用例通过。
- **限制**：替身无法验证真实唯一约束、锁等待与并发回放；这些属 TEST-06、TEST-08，需独立 MySQL 测试库。

### [2026-10-30] 会员建档请求并发验证

- 在隔离的 MySQL 8.4.13 测试库使用项目 MySQL 测试入口，验证相同内容、不同内容和不同操作者的同编号并发建档，3 项通过。测试同步两次首次查询，确认一次写入触发唯一键冲突；冲突事务回滚后检查最终只有一条会员记录和一条操作记录，并按原编号核实结果。
- 不同操作者场景使用真实身份复核；同一操作者场景使用身份替身，使请求能同时到达唯一键竞态。
- 会员仓储、服务、用例重试与合同测试共 65 项通过。完整 MySQL 测试套件未在本次运行。
