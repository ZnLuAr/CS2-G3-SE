# 测试与调试笔记

> 记录测试策略、发现的问题、定位过程、修复方式。
> 技术报告需要体现测试如何影响设计，PoC 提交也依赖测试质量——本文档是素材库。
> 条目里没有注明运行环境的命令在 Windows 11 的 Git Bash 里执行，环境变量写在命令前面；PowerShell 下环境变量的写法见 `frontend/README.md`。在专用测试环境或其他环境上执行的命令，条目里另行写明。

---

## 测试思路与策略

### [2026-12-13] 文档审计修正后的本地检查与并入开发分支的结果核对

- 合并结果核对（合并提交 `4e8ced87`）：相对本侧父提交与另一侧父提交的文件集合、每个文件的增删行数和增删行内容，分别等于另一侧与本侧相对合并基 `a0bef734` 的差异；`tests/README.md` 自动合并后按行多重集合双向核对；冲突标记与回车符都是 0，结论通过。
- 本地检查（Windows 11 宿主，提交 `293c0e7b`，工作区里另有三份记录的新条目）：`python -B -X utf8 -m pytest tests/contracts -q` 43 项通过，`python -B -X utf8 -m unittest discover -s tests/contracts` 33 项通过；`19` 份说明与记录文件里的 `177` 个相对链接全部有效（同一文件只计一次；只统计目标写成相对路径的链接，文件逐个核对是否存在，指向 Markdown 文件的锚点与纯锚点链接按目标文件的标题核对，锚点按 GitHub 规则生成）；功能清单相对合并基仍是 133 行 174 格变化，只落在状态与开发备注两列，行数 224、12 列、UTF-8 BOM、回车符 0；三份记录没有重复标题，标题后缺空行与双空行的处数与合并基相同（测试笔记里本轮新增的一处多余空行已删）；相对开发分支头 `68bfa55d` 新增的 `230` 行记录用语扫描命中 0，到这个提交为止 `25` 个提交的消息命中 0；`python -B -X utf8 main.py --help` 退出码 0，`--tui` 输出提示并以退出码 1 结束（手工执行，没有自动化用例）；改动的文件均为 UTF-8、LF，`git diff --check` 通过。
- 配置文件被建成目录时的报错文字在 Windows 宿主上实际执行确认：临时目录里放一个名为 `config.json` 的目录，在其中调用 `load_config()`，得到 `InvalidInputError`「无法读取配置文件：config.json」，与写入部署说明的文字一致（宿主与容器走同一个 `OSError` 分支）；容器里没有实跑。
- 没有运行：前端全量、构建和浏览器用例，本分支相对开发分支只有文档与说明文件，推送后由持续集成运行；预约相关八个单元文件的用例数没有重跑（那棵检出里的 npm 依赖不完整），改为从测试说明里删去合计数字；MySQL 集成测试，结果另记。

### [2026-12-13] 导入闭包释义改准后的专用测试环境全套结果，与并入第二轮审计修正后的两次持续集成运行

- **环境与版本**：专用测试环境（真实 MySQL 8.4），`all` 模式，没有筛选参数。被测提交 `d8f1edd8`，即 `tests/README.md`「推送前的数据库测试」里导入闭包的括号释义改准之后的分支头。
- **全套**：`3837 passed, 201 warnings in 1435.23s (0:23:55)`，退出码 `0`；服务器报告文件名 `20261212-203013-ci48r2-d8f1edd.log`。
- **推送前的两条核对**（本条所在的提交相对 `d8f1edd8`）：只改了 `docs/` 下的开发记录；导入闭包的 158 个仓内模块与被测提交逐模块相同、模块内容没有差异。两条都成立，沿用上面的全套结果。此前几条里「数据库相关的 158 个后端模块导入的模块集合」是同一次核对的笼统说法，口径以 `tests/README.md` 现在的写法为准。
- **持续集成**（PR #48 的合并引用，即分支头并入当时的开发分支头；ubuntu-24.04、Chromium 143，每片 4 个工作进程）：
  - 头 `a0bef734`（并入第二轮审计修正的合并提交）并入开发分支头 `0bdf25f7` 的运行 https://github.com/ZnLuAr/CS2-G3-SE/actions/runs/49048781341 ：第 1 片 `241 passed (2.5m)`，作业 3 分 01 秒；第 2 片 `241 passed (1.6m)`，作业 2 分 36 秒；前端变更检测 9 秒，后端 2 分 01 秒，前端 1 分 27 秒，数据库 6 分 10 秒；两片的汇总行里没有失败、重试与跳过，产物 0 个。
  - 头 `d8f1edd8`（释义改准后的提交）并入开发分支头 `1ed005cf` 的运行 https://github.com/ZnLuAr/CS2-G3-SE/actions/runs/49053599716 ：第 1 片 `241 passed (1.7m)`，作业 2 分 41 秒；第 2 片 `241 passed (1.5m)`，作业 2 分 36 秒；前端变更检测 7 秒，后端 2 分 04 秒，前端 1 分 44 秒，数据库 7 分 56 秒；两片的汇总行里没有失败、重试与跳过，产物 0 个。
- **未验证**：本条所在的提交推送后的持续集成结果要等推送后才有；跳过路径同上一条。

### [2026-12-13] 文档收尾分支的专用测试环境全套结果、并入浏览器测试作业分支后的两条核对与合并结果的核对

- **环境与版本**：专用测试环境（真实 MySQL 8.4），`all` 模式，没有筛选参数。被测提交 `4cbb55a9`，是入口说明与两个技能的八句条文落盘之后的分支头。
- **全套**：`3837 passed, 201 warnings in 1517.69s (0:25:17)`，退出码 `0`；服务器报告文件名 `20261212-193858-wrapup5-4cbb55a.log`。
- **并入后的两条核对**：被测提交之后是合并提交 `9dc7f963`（并入 #48 分支的头 `a0bef734`）与本条所在的提交。从 `4cbb55a9` 到本条所在的提交有差异的文件共 7 个（`frontend/` 下 4 个，`docs/` 下 3 个）。按 `tests/README.md`「推送前的数据库测试」核对两条：导入闭包的 158 个仓内模块（`src/` 下 115 个，`tests/` 下 43 个）与被测提交逐模块相同、模块内容没有差异；白名单目录之外没有差异。两条都成立，沿用上面的全套结果，不另跑。
- **合并结果的核对**：合并提交 `9dc7f963` 的两个父提交是 `4cbb55a9` 与 `a0bef734`，合并基是 `bbf2150e`。提交前对三个冲突文件的解决结果与自动合并的测试笔记核对：合并结果对本侧的增删行等于另一侧对合并基的增删行，反向同理；小节最前几条的标题按写入时间倒序；冲突标记与回车符都是 0。提交后再对合并结果的树核对：相对每个父提交的文件集合与每个文件的增删行数等于另一侧相对合并基，增删行按行多重集合相同。`frontend/tests/README.md` 有一行两侧各改了不同位置，合并结果是合成的一行，这一处按整份文件的字符计数核对成立。
- **本地检查**（本条所在的提交）：三份开发记录的条目格式检查通过，没有重复标题；本条所在的提交只改三份开发记录，文件不含回车符，`git diff --check` 没有输出。
- **未验证**：本分支推送后的持续集成结果要等推送后才有。

### [2026-12-13] 焦点回落第二轮独立审计修正的验证与变异核对

- **环境与版本**：Windows 11，Git Bash，Edge 通道，`@playwright/test` 1.57.0；修正分支，本条所在的提交（父提交 `ad73ac6c`）。
- **相关单元与类型**（`frontend/` 目录）：`npx vitest run tests/unit/focus.test.ts tests/unit/list-table-focus.test.ts tests/unit/accounts-list-page.test.ts tests/unit/coach-list-page.test.ts tests/unit/room-list-page.test.ts` 5 个文件 75 项通过；`npx vue-tsc --noEmit` 退出码 0。
- **全量**：`npx vitest run` 129 个文件 1804 项通过（同日「持续集成上翻页后收起面板失败的定位与滚动位置改由页面计算的验证」一条里是 1801 项，多出的 3 项是新增用例），输出里没有窗口滚动的未实现提示；`npx vite build` 通过。
- **变异核对**（只跑 `focus.test.ts`，每处变异后还原文件并核对与开始时逐字节相同）：
  - 没有顶栏时不再把视口上沿当顶栏下沿（`?? 0` 改成 `?? -Infinity`）：1 项失败、其余 15 项通过，失败的是新增的「页面没有顶栏元素，整个容器在视口上方」。
  - 内核抛 `TypeError` 时不再退回（去掉退回调用，异常照常抛出）：1 项失败，失败的是新增的退回用例。
  - 间距不是像素值时不再按 0 算（去掉 `|| 0`）：1 项失败，失败的是新增的「容器上的间距不是像素值时按 0 算」。
- **浏览器用例**（本机运行，Edge 通道，`--workers=1`）：`npx playwright test tests/e2e/coaches.spec.ts tests/e2e/accounts.spec.ts tests/e2e/venues.spec.ts` 59 项通过（21 + 17 + 21，58.9 秒），含教练页「收起新建面板后表头不被吸顶顶栏盖住」、账号页「翻页后收起详情面板，焦点回到表格且表头不被吸顶顶栏盖住」、场地页「收起面板后表格与首卡的上沿不被吸顶顶栏盖住」。这三个列表页都在外壳内、顶栏恒在，页面上的滚动判断与改动前等价（上沿低于顶栏下沿或整个容器在视口下方才滚动）。
- **专用测试环境**：沿用开发分支被测提交 `4828f326` 的全套结果（3837 项通过）。推送前核对两条：被测提交到本条所在的提交在 `frontend/`、`docs/` 之外没有差异；数据库相关的后端模块导入的模块集合与被测提交相同、模块内容没有差异。
- **未验证**：较早内核对 `behavior: 'instant'` 抛错的行为没有在真实内核上验证，退回分支只由替身用例覆盖；没有顶栏的页面现在不存在，改后的判断同样只有单元用例覆盖。

### [2026-12-13] 浏览器测试作业分两片后的持续集成结果与失败产物的按片上传核对

- **环境与版本**：GitHub Actions，PR #48 的合并引用（分支头并入开发分支头 `0bdf25f7`），ubuntu-24.04、Node 22、Playwright 1.57.0 装的 Chromium 143.0.7499.4，无界面，每片 4 个工作进程。
- **两片都通过的运行**（https://github.com/ZnLuAr/CS2-G3-SE/actions/runs/49043054769 ，头 `34a12550`，即并入修正分支最终头的合并提交）：
  - 第 1 片：`241 passed (1.7m)`，作业 2 分 10 秒。持续集成上原先失败的「mock：翻页后收起详情面板，焦点回到表格且表头不被吸顶顶栏盖住」在这一片，滚动位置改成由页面自己算后通过。
  - 第 2 片：`241 passed (1.6m)`，作业 2 分 33 秒。两片都没有失败、重试与跳过，产物为空。
  - 同一运行的其余作业：前端变更检测 6 秒，后端（契约 + 单元 + API 适配）1 分 48 秒，前端（Vitest + 类型检查构建）1 分 49 秒，数据库（MySQL 8.4 集成）7 分 50 秒。浏览器测试作业含安装浏览器的耗时落在 issue #28 要求的「3 分钟左右」以内。
- **本机分片实跑**（Windows 宿主，Edge 通道，4 个工作进程，修正分支的 `e1074210`）：`--shard=1/2` 是 `241 passed`（1.4 分钟），`--shard=2/2` 是 `241 passed`（1.3 分钟）。
- **红路径**：临时分支的头 `614ab4e0`，在 `34a12550` 上只把 `frontend/tests/e2e/entries.spec.ts` 里「mock：无可用来源时显示空态」末尾的 `toHaveCount(0)` 改成 `toHaveCount(1)`（这条用例分在第 2 片）；用它开临时草稿 PR #90 指向 `dev`，运行 https://github.com/ZnLuAr/CS2-G3-SE/actions/runs/49043208867 的结论是失败（failure）：
  - 第 2 片作业失败：`1 failed`、`240 passed (2.3m)`，失败的那条重试一次（`retry #1`）仍失败，作业 2 分 49 秒。
  - 第 1 片作业通过：`241 passed (1.8m)`，作业 2 分 23 秒。
  - 产物只有 `playwright-failure-2`（1,956,398 字节，约 1.9 MB）；第 1 片没有上传产物。
  - 打开核对（Windows 11，无界面 Edge，`@playwright/test` 1.57.0）：`gh run download 49043208867 -n playwright-failure-2` 解压得到 `playwright-report/` 与 `test-results/`，后者只有这条用例的两个目录，带 `-retry1` 的是重试那次，各含 `trace.zip` 与 `error-context.md`。经本地静态服务器打开 `playwright-report/index.html`，汇总是「全部 241、通过 240、失败 1」；点这条用例旁的「View Trace」后，追踪查看器出现动作时间线与动作树（导航、三条 `toBeVisible`、失败的 `toHaveCount`）。第一次尝试的 `trace.zip` 有 24 个条目、10 张截图，失败断言的记录是「期望 1 个元素，实际解析到 0 个」，即故意改坏的那一处。
  - 验证后关闭 PR #90，删除临时分支、远端分支与工作树。
- **专用测试环境**：被测提交 `97bd5f9b`（并入修正分支之前），真实 MySQL 8.4，`all` 全套 3837 项通过、201 条警告，26 分 09 秒，退出码 0。此后到最终头只改 `frontend/`（9 个文件）与 `docs/`（3 个文件），按 `tests/README.md`「推送前的数据库测试」的两条核对沿用这次结果：数据库相关的 158 个后端模块导入的模块集合与被测提交相同、模块内容没有差异，白名单目录之外没有差异。
- **未验证**：跳过路径（不含前端改动的推送不运行浏览器测试作业）还没有在合并后的工作流上观察到。

### [2026-12-13] 收款合同与终端界面的说法对齐代码、功能清单状态收尾后的检查

- **环境与版本**：Windows 11 宿主上的独立工作树（分支 `docs/wrap-up`）。合并提交 `507ec195` 并入浏览器测试作业分支（#48）的头 `97bd5f9b`，被测的是提交 `9cfaab52`、`ee5e4598` 与本条所在的提交，都只改文档。检查在工作树根目录运行，不连数据库；没有运行前端全量、构建和浏览器用例。
- **合同测试**：`python -B -X utf8 -m pytest tests/contracts -q` 43 项通过；`python -B -X utf8 -m unittest discover -s tests/contracts` 33 项 OK，与改动前相同。合同测试读取后端分册、参与指引与功能清单，17.4 删去的两条路由和各处终端界面的说法不在断言范围内。
- **命令行入口实跑**：`python -B -X utf8 main.py --help` 列出 `--tui` 与 `--config` 两个参数，退出码 0；`python -B -X utf8 main.py --tui` 没有标准输出，向标准错误输出「TUI 尚未就绪，请使用默认 CLI 启动。」并以退出码 1 结束，没有读取配置文件，也没有连接数据库。两条都是手工执行，仓库里没有对应的自动化用例。
- **收款查询入口核对**：`src/web/` 下与收款有关的路由只有 `GET /export/payments`；`ReportLogic` 有 `list_payments`、`get_payment` 与 `export_payments` 三个入口，前两个由命令行报表菜单的「收款查询」「收款详情」调用；前端 `/front/payments` 路由没有挂载页面。
- **相对链接**：19 份说明与记录文件里的 177 个相对链接（含锚点）目标都存在；开发日志里指向本地归档目录的那个链接已去掉链接。
- **功能清单**：相对并入前的 `97bd5f9b` 逐格比对，含表头 224 行、12 列，UTF-8 BOM 与 LF 保留，编号顺序不变；有变化的 133 行共 174 格，全部落在状态（98 格）与开发备注（76 格）两列。状态合计：待验收 204、开发中 7、待开发 6、待确认 6。
- **文本结构**：本轮三个提交相对合并提交 `507ec195` 有差异的 9 个文件 UTF-8 有效、不含回车符、以单个换行结束；`git diff --check` 没有输出。
- **数据库结果的沿用核对**：最近一次专用测试环境全套的被测提交是 `4828f326`（3837 项通过，见「按独立审计补上账号表格的滚动间距与用例缺口后的验证」）。从 `4828f326` 到本轮最终头，`src/`、`tests/`、`main.py` 与依赖清单之间只有 `tests/README.md` 不同，被测代码与源码相同；但两条核对里只有第一条成立（后端导入闭包 158 个模块逐个相同），允许差异目录之外还有 `.github/workflows/ci.yml`、`LICENSE`、`README.md` 与 `tests/README.md` 四个文件不同，按口径不沿用。全套结果见同日较新的「文档收尾分支的专用测试环境全套结果、并入浏览器测试作业分支后的两条核对与合并结果的核对」。
- **记录检查**：三份开发记录的条目格式检查通过；本分支相对开发分支头新增的记录行与各提交的提交消息里没有内部协作措辞和本机信息。
- **未验证**：`--tui` 的提示与退出码、命令行里「本模块的操作尚待接入。」的提示没有自动化用例；命令行主流程演示（`TEST-03`）、真实接口的跨角色浏览器流程（`FE-TEST-01`）与数据量增长下的有界查询（`TEST-09`）没有执行记录，清单状态保持待开发。

### [2026-12-13] 持续集成上翻页后收起面板失败的定位与滚动位置改由页面计算的验证

- **环境与版本**：Windows 11，独立工作树（分支 `fix/web-e2e-linux-chromium`）。本机浏览器用例走 Edge 通道（`PLAYWRIGHT_CHANNEL=msedge`，Edge 159.0.4402.55，Node v25.2.1），复现时另用本机已有的 Playwright Chromium 无界面外壳（Chromium 149.0.7827.55）。Linux 上的数字取自持续集成的三次运行（头 `97bd5f9b`、`3d7150ed`、`d3848a8b`，ubuntu-24.04、Chromium 143.0.7499.4，每片 4 个工作进程）。
- **现象**：#48 的持续集成运行 `49036811767`（头 `97bd5f9b`，浏览器测试分两片）里第 1 片 241 项中 1 项失败：`accounts.spec.ts` 的「mock：翻页后收起详情面板，焦点回到表格且表头不被吸顶顶栏盖住」两次尝试都报「表格上缘（0）不低于吸顶顶栏的下缘（72）」；第 2 片 241 项全部通过。本机 Edge 通道上两片各 241 项全部通过（1.4 分钟与 1.3 分钟），Chromium 149 无界面外壳上这条用例连跑 3 次都通过。
- **定位**：在临时分支上给这条用例加诊断输出（记录每次 `scrollIntoView` 与 `focus` 的调用、调用前后的窗口滚动位置与元素上沿、断言时的布局数值），推送后看运行 `49038555232`，两次尝试的数据一致。详情面板：`scrollIntoView({ block: 'start' })` 后窗口滚动位置 691→205，面板上沿 -398→88。表格：同样的调用后窗口滚动位置 691→294，表格上沿 -397→0，而它计算样式里的 `scroll-margin-top` 是 88px；页面的滚动高度 1411、视口高 720，滚动位置 294 没有到上限。本机 Edge 159 与 Chromium 149 上带同样的诊断输出，表格停在 88（窗口滚动位置 689→204）。结论：持续集成的 Chromium 143 对这张表格的 `scrollIntoView` 没有应用 `scroll-margin-top`。更早的记录（「Linux Chromium 上两处浏览器用例失败的定位与修正后的验证」）里「`scrollIntoView` 会应用 `scroll-margin-top`」取自本机的结果；那次的持续集成运行里翻页用例还不存在，表格在这条路径上没有核对到。差别的来源没有定位：可能是内核版本（143 对 149 与 159）、平台（Linux 对 Windows）或元素类型（表格对面板）。
- **修正**：`focusBelowTopbar` 改为读容器上 `scroll-margin-top` 的计算值，`window.scrollTo({ top: window.scrollY + top - margin, behavior: 'instant' })`。单元用例 `focus.test.ts` 改为断言窗口滚动的位置并新增 4 项，`list-table-focus.test.ts` 与三个列表页的页面级用例改为断言窗口滚动。
- **单元与类型**：`npx vitest run` 129 个文件 1801 项通过（「按独立审计补上账号表格的滚动间距与用例缺口后的验证」一条里是 1797 项，多出的 4 项是新增用例），输出里没有窗口滚动的未实现提示；`npx vue-tsc --noEmit` 退出码 0。
- **变异核对**（五个相关单元文件共 72 项，基线全部通过，每次改错后都把源码恢复成改动前的内容）：把滚动分支退回 `container.scrollIntoView({ block: 'start' })`，15 项失败（`focus.test.ts` 9 项、`list-table-focus.test.ts` 3 项、三个列表页的页面级用例各 1 项）；把目标位置里减去间距的一步去掉，`focus.test.ts` 7 项失败。
- **浏览器用例**（本机 Edge 通道，`npm run test:e2e -- --workers=1`）：全量 482 项通过，7.9 分钟，没有失败、重试与跳过；其中「mock：翻页后收起详情面板，焦点回到表格且表头不被吸顶顶栏盖住」通过。
- **专用测试环境**：沿用开发分支上被测提交 `4828f326` 的全套结果（`3837 passed, 201 warnings`，24 分 02 秒，退出码 0）。从它到本分支最终头的两条核对都成立：后端导入闭包逐模块相同（158 个模块）；排除允许差异的目录（`frontend`、`docs`）后无差异，两条命令退出码均为 0。不在本分支另跑全套；合并前以并入 #48 的分支后另跑的全套为准。
- **后续**：修正后的这条用例在并入 #48 的分支后，于持续集成运行 49043054769 的第 1 片通过，见同日「浏览器测试作业分两片后的持续集成结果与失败产物的按片上传核对」一条。本机没有 Chromium 143。

### [2026-12-13] 浏览器测试作业并入开发分支头后的持续集成结果、耗时分析与失败产物的打开核对

- **环境与版本**：GitHub Actions，PR #48 的合并引用（分支头并入开发分支头 `0bdf25f7`），ubuntu-24.04、Node 22、Playwright 1.57.0 装的 Chromium 143，无界面。
- **修正前的运行**（https://github.com/ZnLuAr/CS2-G3-SE/actions/runs/49014284623 ，头 `52e24888`，默认的 2 个工作进程）：481 项里 479 项通过、2 项失败，没有不稳定的用例；作业 4 分 17 秒（含安装浏览器），HTML 报告记录的测试总耗时 3.4 分钟。失败的两条与修正见同日「Linux Chromium 上两处浏览器用例失败的定位与修正后的验证」一条。
- **失败产物的打开核对**（issue #28 验收第 1 条的「artifact 能打开 trace」）：Windows 11 上执行 `gh run download -n playwright-failure 49014284623`，解压得到 `playwright-report/`（`index.html`、`data/`、`trace/`）与 `test-results/`（两条失败用例各两个目录，带 `-retry1` 的是重试那次，内含 `trace.zip` 与 `error-context.md`），共 7.4 MB。用无界面 Edge（Edge 159.0.4402.55，`@playwright/test` 1.57.0）核对三件事：
  - 直接按本地文件打开 `playwright-report/index.html`：汇总正常（全部 481、通过 479、失败 2），点「View Trace」提示查看器必须经 HTTP 加载。
  - 用本地静态服务器提供 `playwright-report/` 后再打开：两条失败用例带「View Trace」，点开后出现动作时间线、动作树、页面快照与断言参数（记分牌高度那一步的期望值是 200）。
  - 用 `npx playwright show-trace` 内部的同一个查看器服务器（`playwright-core` 的 `startTraceViewerServer` 与根路径重定向，不打开系统浏览器）加载 `test-results/<用例目录>/trace.zip`：用例标题与动作树出现，没有错误横幅和失败的请求。
  - `npx playwright show-report` 与 `npx playwright show-trace` 两条命令本身没有在本机执行：它们最后一步会打开系统浏览器窗口。本机没装 Playwright 1.57 对应的 Chromium 修订版（1200），`show-trace` 不带 `--port` 时会因可执行文件不存在而失败，带 `--port` 时改由系统浏览器打开。
- **修正并入后的运行**（https://github.com/ZnLuAr/CS2-G3-SE/actions/runs/49027797022 ，头 `3fa99d48`，4 个工作进程）：浏览器测试 481 项全部通过（`481 passed (3.1m)`），没有失败与重试；作业 4 分 02 秒，其中测试段 3 分 08 秒。前端作业的 Vitest 129 个文件 1789 项通过；MySQL 作业 `3837 passed, 201 warnings`，5 分 42 秒。
- **耗时分析**（按作业日志里各用例完成的时刻统计）：
  - 2 个工作进程（修正前那次运行）：各用例耗时合计 385 秒，首条开始到末条完成 197 秒。
  - 4 个工作进程（修正后那次运行）：合计 711 秒，跨度 181 秒。合计涨了近一倍而跨度只少 16 秒，说明 4 个工作进程已经把运行器的 4 个核占满，再加并行只会加重争用；瓶颈是单个运行器的 CPU 总量，不是并行度。
  - 安装步骤 37 秒里，`install --with-deps` 装系统包（apt）约 30 秒，浏览器下载与解压约 6 秒；给浏览器下载做缓存最多省 6 秒。
  - 用 `vite preview` 的静态构建产物代替开发服务器做对照（本机 Edge 通道，同一批 192 条用例）：276 秒降到 241 秒，只省 13%，还要在作业里加一次构建。
  - 最慢的一条用例（器械修改页跟随后台刷新的值）31.5 秒，其余都在 5 秒以内。
- **分片的本地核对**（并入修正分支后，Windows 宿主，在 `frontend/` 执行 `npx playwright test --list`）：全量 482 项（29 个文件）；`--shard=1/2` 与 `--shard=2/2` 各 241 项，合计等于全量。分片按用例条数均分，`entitlements.spec.ts` 的 8 项被拆成 5 与 3。本机没有现成的 YAML 解析库，工作流里矩阵与命令的层级按缩进核对，表达式的实际渲染以推送后的持续集成为准。
- **专用测试环境**：被测提交 `3fa99d48`，真实 MySQL 8.4，`all` 全套 3837 项通过、201 条警告，26 分 43 秒，退出码 0。本轮余下的改动（分片与说明）之后在 `97bd5f9b` 上另跑的全套，以及到最终头的沿用核对，见同日「浏览器测试作业分两片后的持续集成结果与失败产物的按片上传核对」一条。
- **文档同步**：`frontend/tests/README.md` 的「持续集成」一节改成三步（下载、`show-report`、`show-trace`），补「前端变更检测」作业、构建产物（artifact）、trace 的含义与常见失败处理；作业分片后产物名带片号、报告按片各一份，说明同步改写。`frontend/README.md` 对应的一句同步。`tests/README.md` 的「推送前的数据库测试」补上沿用一次全套结果的两条核对。
- **后续**：分片后作业的实际耗时与按片上传的失败产物，见同日「浏览器测试作业分两片后的持续集成结果与失败产物的按片上传核对」一条。

### [2026-12-13] 按独立审计补上账号表格的滚动间距与用例缺口后的验证

- **环境与版本**：Windows 11，独立工作树（分支 `fix/web-e2e-linux-chromium`），浏览器用例走 Edge 通道（`PLAYWRIGHT_CHANNEL=msedge`，Edge 159.0.4402.55，Node v25.2.1）。被测的是两个修正提交 `867a3a43`（账号表格的滚动间距与浏览器用例）与 `560c2a87`（单元用例缺口与登记）。
- **审计发现**：PR #89 的两路独立审计（代码与设计一路，测试与文档数字一路）对修正提交 `ac7b851b` 各提出应修 2 项，没有阻塞项。① 样式里带 `scroll-margin-top` 的选择器只有账号面板，没有账号表格（`.account-table`）：账号页在「触发行不在文档里」的收起路径上走到滚动分支时，表格上沿贴到视口顶端，表头被吸顶顶栏盖住，与前端合同和设计决策写的不符。单元用例把 `scrollIntoView` 打桩成空操作，账号页又没有浏览器用例，所以拦不住。② 教练、账号两页「把焦点交给表格」的接线没有页面级用例：删掉两页的 `focusTable()` 调用，相关单元用例照样全过。③ `frontend/tests/README.md` 没有登记 `focus.test.ts` 与 `list-table-focus.test.ts`。另有两条建议被采纳：`focusBelowTopbar` 的两个等号边界与「整个容器在视口上方」没有用例；三个表格组件没有「上沿已在顶栏下方时不滚动」的用例。
- **修正**：`.account-table` 并入带 `scroll-margin-top` 的选择器。`accounts.spec.ts` 新增「mock：翻页后收起详情面板，焦点回到表格且表头不被吸顶顶栏盖住」：两页各 20 条、编号不重叠，滚到列表底部点最后一行打开详情，翻到第 2 页后滚回底部，用键盘收起面板，断言表格被聚焦且上沿不低于顶栏下沿。教练、账号两页各加一条页面级单元用例；`focus.test.ts` 的参数化用例加三行；`list-table-focus.test.ts` 给三张表各加「上沿已在顶栏下方时只聚焦、不动滚动位置」。
- **修正前的失败**：新增的浏览器用例在补样式前失败在「表格上缘不低于吸顶顶栏的下缘」这一步，前面的「表格被聚焦」通过；补上样式后通过。账号页 17 项浏览器用例全部通过（19.0 秒）。
- **单元与类型**：`npx vue-tsc --noEmit` 退出码 0；`npx vitest run` 129 个文件 1797 项通过，比修正前多 8 项。
- **变异核对**（五个相关单元文件共 68 项，基线全部通过，每次改错后都把源码恢复成提交内容）：把 `top < topbar.bottom` 改成 `<=`、把 `top >= window.innerHeight` 改成 `>`，各 1 项失败，失败的是新增的两个等号行；把场地、教练、账号表格的 `focusTable` 换成无条件滚动再聚焦，各 1 项失败，失败的是新增的「只聚焦不滚动」；把教练、账号表格的 `focusTable` 改成不做事，6 项失败；删掉教练页、账号页的 `focusTable()` 调用，各 1 项失败，失败的是新增的两条页面级用例。
- **Linux Chromium 上的确认**：「Linux Chromium 上两处浏览器用例失败的定位与修正后的验证」一条的修正提交 `ac7b851b` 经合并提交并入 #48 的分支后，持续集成运行 `49027797022`（头 `3fa99d48`，ubuntu-24.04、Chromium 143、4 个工作进程）的浏览器测试 481 项全部通过（3.1 分钟），其中那次修正的两条用例都通过。
- **专用测试环境**：沿用被测提交 `4828f326` 的全套结果（`3837 passed, 201 warnings`，24 分 02 秒，退出码 0）。从它到本分支最终头的两条核对都成立：后端导入闭包逐模块相同（158 个模块）；排除允许差异的目录（`frontend`、`docs`）后无差异。不在本分支另跑全套；合并前以并入 #48 的分支后另跑的全套为准。
- **未验证**：本次新增的浏览器用例只在本机 Edge 通道上跑过，Linux Chromium 上的结果要等本分支的下一次推送。它后来在持续集成运行 `49036811767` 的第 1 片上失败，定位与修正见同日较新的「持续集成上翻页后收起面板失败的定位与滚动位置改由页面计算的验证」。

### [2026-12-13] Linux Chromium 上两处浏览器用例失败的定位与修正后的验证

- **环境与版本**：Windows 11，独立工作树（分支 `fix/web-e2e-linux-chromium`，基于开发分支头 `0bdf25f7`），被测的是修正提交 `eed7bd77`（焦点回落）与 `3d58788b`（记分牌高度上限）。本机没有 Playwright 1.57 对应的 Chromium 修订版，浏览器用例走 Edge 通道（`PLAYWRIGHT_CHANNEL=msedge`，Edge 159.0.4402.55，Node v25.2.1）。Linux 上的数字取自持续集成运行 `49014284623`（修正前的头 `52e24888`，ubuntu-24.04、Node 22、Chromium 143，无界面模式）。
- **现象**：该次运行 481 项里 479 项通过、2 项失败。`design-system.spec.ts` 在 720 宽深色主题下报记分牌（列表页顶部的数据摘要条）高度 201 大于上限 200；`venues.spec.ts` 在 1440 宽走「确认收起」路径（建档结果待核实，点「取消」后在确认对话框点「仍然离开」）后报表格上沿 0 小于 71。两条在本机 Edge 通道上都通过。
- **定位**：
  - 焦点一条：该面板从筛选条的按钮打开，不是从表格行打开的，收起时没有触发行，页面把焦点交给表格容器；表格组件原来只调用 `focus()`。本机 Edge 上聚焦前后表格上沿都留在吸顶顶栏下方；持续集成的 Chromium 上聚焦后把表格上沿滚到 0，没有应用表格的 `scroll-margin-top`。两个浏览器的内核版本与平台都不同，没有进一步区分是版本差异还是平台差异。`scrollIntoView({ block: 'start' })` 在本机的浏览器上会应用 `scroll-margin-top`，所以改成由页面先滚动、再不带动滚动地聚焦；持续集成的 Chromium 143 对表格不应用这个间距，见同日较新的「持续集成上翻页后收起面板失败的定位与滚动位置改由页面计算的验证」。教练与账号两个表格组件在这条路径上是同一种写法，一并改掉。
  - 记分牌一条：用临时探针在 Edge 上量 720、768、1023 三档宽度，浅色主题都是 195px（第一行 103px、第二行 92px），深色主题都是 197px；失败现场附件的追踪（trace，Playwright 录制的操作与断言参数）里，Linux Chromium 在 720 档是浅色 199px（105 + 94）、深色 201px。两平台相差 4px，推断来自中文回退字体的行框高度，没有直接验证字体。
- **修正后的本地结果**（Edge 通道）：`npx vitest run` 跑五个相关单元文件 60 项通过（`focus.test.ts` 6 项，`list-table-focus.test.ts` 3 项，`room-list-page.test.ts` 15 项，`coach-list-page.test.ts` 16 项，`accounts-list-page.test.ts` 20 项）。变异核对两项：把 `RoomTable.vue` 临时退回只调用 `focus()`，`room-list-page.test.ts` 新增的一项失败（连同 `focus.test.ts` 共 21 项里 1 failed / 20 passed），恢复后通过；把 `CoachTable.vue` 与 `AccountTable.vue` 临时退回只调用 `focus()`，`list-table-focus.test.ts` 的两项失败（2 failed / 1 passed），恢复后通过。`npx vue-tsc --noEmit` 退出码 0。浏览器用例两条通过（`--trace on`）：`venues.spec.ts` 的「mock：收起面板后表格与首卡的上沿不被吸顶顶栏盖住」（三条收起路径 × 1440、1024、390 三档宽度）与 `design-system.spec.ts` 的「布局 720～1023 宽：记分牌条两行排布，三格避开条纹列且高度紧凑」，各 1 passed。
- **专用测试环境**：本分支只改 `frontend/`、前端合同与开发记录。开发分支上最近一次专用全套的被测提交是 `4828f326`（`3837 passed, 201 warnings`，24 分 02 秒，退出码 0）。从它到本分支最终头的两条核对：后端导入闭包逐模块相同；排除允许差异的目录（`frontend`、`docs`、`src/web`、`tests/api`、`tests/unit`、`tests/contracts`）后无差异，两条命令退出码均为 0。沿用该结果，不在本分支另跑全套。
- **后续**：修正后的两条用例在并入 #48 的分支后，于持续集成运行 49027797022 上通过；本机没有 Linux Chromium。教练列表与账号列表「触发行不在文档里」的收起路径没有浏览器用例，只有组件一级的单元用例。

### [2026-12-13] 读者文档去状态叙述后的本地检查、沿用核对与未验证项归并

- **环境与版本**：Windows 11 宿主上的独立工作树（分支 `docs/wrap-up`，基于开发分支头 `0bdf25f7`）。本轮提交为 `5b52da9d`、`a001ed49`、`cfbef3e3` 与 `31016994`，都只改文档；本地检查在本条目随附的提交上运行，被测的说明文件与 `31016994` 相同。检查在工作树根目录运行，不连数据库；没有运行前端全量、构建和浏览器用例。
- **合同测试**：`python -B -X utf8 -m pytest tests/contracts -q` 43 项通过；`python -B -X utf8 -m unittest discover -s tests/contracts` 33 项 OK，与改动前基线相同。合同测试读取后端分册、参与指引、功能清单、初始结构脚本和 `src/`，后端分册的节名与表格改动没有影响断言。
- **相对链接**：14 份读者文档里的 164 个相对链接（含锚点）目标都存在，改名或删除的标题没有被其他文件引用。
- **功能清单**：相对 `a001ed49` 逐格比对没有变化，含表头 224 行、12 列，UTF-8 BOM 与 LF 保留；相对 `0bdf25f7` 的 56 行变化全部来自 `5b52da9d`。
- **文本结构**：本轮相对开发分支头有差异的 15 个文件（含功能清单）UTF-8 有效、不含回车符、以单个换行结束；`git diff --check` 没有输出。
- **数据库结果的沿用核对**：被测提交为 `4828f326`（该提交上的专用测试环境全套 3837 项通过，见「最后一组页面检查点的五项全量与注释修正后的三项重跑」）。相对 `4828f326`，数据库相关的 158 个后端模块逐个比对，模块集合和内容一致；允许差异目录之外的差异文件有 `LICENSE`、`README.md` 和 `tests/README.md`，第二条核对不成立，按口径不沿用。全套结果见同日较新的「文档收尾分支的专用测试环境全套结果、并入浏览器测试作业分支后的两条核对与合并结果的核对」。
- **按已有记录删除的验证叙述**：部署说明「命令的验证状态」一节的六条已验证记录，分别对应本文件 2026-12-07 的「容器部署演练（issue #27）」和 2026-12-11、2026-12-12 的各条部署记录（含提交 `f82cbf7b`、`f1406bc3`、`6627a4b0`、`ecd940d8`）；前端测试说明里课程管理页浏览器用例的通过数与修正过程对应「课程管理页浏览器用例第一遍运行与修正」；架构总览和参与指引里持续集成与专用测试环境的数据库用例结果对应各单元的并入条目。这些说明连同指向本文件的链接一起删除，结果只记在本文件。
- **归并的未验证项**：读者文档里原有的「待验证 / 待执行 / 尚未实测」说明，在本文件和开发日志里查不到对应结果的列在下面；以后取得结果时在对应条目回填，并从本清单删除。
  1. 浏览器页面连接真实后端与数据库的联调没有执行，各页面只用模拟响应验证：登录与身份恢复、会员列表 / 详情 / 建档 / 修改资料、账号管理、权益查询、通知、销售订单与销售办理、体测、课程与课表、场地、预约与候补、评价、课程推荐、经营统计、排课、日志浏览；预约、销售、入场、签到、消课等关键流程的真实 API 联调，以及跨角色浏览器业务流程。
  2. 生产虚拟机上经网关只验证了演示会员登录、身份查询、评价列表与课程推荐查询；报表、日志和排课页面只检查了直接访问时的路由回退。
  3. 会员 `/api/members`、器械、会员通知、候补 `/api/waitlist` 与课次候补人数汇总、推荐查询 `/api/recommendations` 这几组 Web 路由只用替身路由测试验证，真实业务联调没有执行；消课与课包余额（PKG-05）、报表统计的联调没有验证。
  4. 推荐全量重算的性能目标（会员数千、课程模板数百、预约数万以内时秒级完成）没有实测。
  5. 参与指引里本地运行 Web API 的真实数据库启动步骤没有按文档逐步执行。
  6. `seed` 隐藏输入密码的过程只由测试替换输入函数验证，没有在真实终端手工执行。
  7. 保留旧结构数据库升级时，启动检查拒绝启动的提示与处置没有在生产环境实际触发。
  8. 在本工作区没有执行 Playwright 的 Chromium 安装命令（`npx playwright install chromium`），浏览器用例用 Edge 通道运行，Chromium 通道没有验证。
  9. 接入真实接口后需要重新执行权限、错误和结果核实验收（前端分册第 8 节的要求）。
- **从前端分册移入的验证记录**：第 8 节原「测试与交付顺序」里按单元和日期累积的八条，原文照录。
  - （原文）器械单元追加 Vitest 79 项（7 个文件：API 适配与视图守卫、输入规范化、列表、详情、建档、修改、报修页）与审计修正 5 项（提交 `24fb2e1`），合计 252 项（26 个文件）通过；`equipment.spec.ts` 新写 20 项与 `design-system.spec.ts` 追加 7 项浏览器用例在初稿只写未跑，后经三轮串行运行修正（失败全部是用例问题，无产品缺陷）全量通过：在提交 `5a358c0` 上 Edge Playwright 合计 70 项通过。视觉评审修正后再追加：Vitest 净增 1 项（提交 `7990c50`，合计 253 项，26 个文件）通过，`design-system.spec.ts` 器械部分补 4 项视觉核对（合计 11 项），带过滤器经本机浏览器测试脚本（Edge 通道，`--workers=1`）运行全部通过。第二轮视觉复核修正再追加：`equipment.spec.ts` 补 1 项（三列取合同上限时 1024～1280 宽不横向滚动、表格只在面板内滚动，合计 21 项，两次过滤运行通过），`design-system.spec.ts` 器械详情布局用例扩展到 720～1152 五档宽度并改查表宽不超过面板、「完成维修」完整可见与动作栏三列等宽，报修页用例补 1024 档与器械条、表单同宽断言（合计仍 11 项；其中详情用例在动作栏排布缺陷修正后以等价断言脚本核对通过）；Vitest 项数不变。第三轮修正再追加：维修记录表的描述列改为吸收面板余宽（720～1151 补 `width: 100%`），详情用例的宽度循环扩到六档（含 1100）并补动作说明顶缘不低于按钮行顶缘的断言，报修页用例末尾补维修中说明态刷新后状态卡与报修对象条同宽的断言（合计仍 11 项，经本机浏览器测试脚本一次通过）；Vitest 项数不变。该轮提交全部落地后（提交 `129ce4d`）统一运行全量浏览器测试：75 项通过（基线 43 项，器械单元新增 32 项——`equipment.spec.ts` 21 项与 `design-system.spec.ts` 器械核对 11 项），`pytest tests/api` 111 项通过，功能清单逐格比对只有器械七行第 7、9 列变化。
  - （原文）2026-12-09 会员权益单元（健身卡与课包列表及详情、作废、会员详情资格摘要）提交浏览器用例后的 `41ff421` 上，全量浏览器测试 97 项通过（按文件：`design-system.spec.ts` 44、`entitlements.spec.ts` 7、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7；较本单元合并基新增本单元的 `entitlements.spec.ts` 7 项、`design-system.spec.ts` 权益页面核对 1 项，`member-detail.spec.ts` 因详情页新增资格摘要与权益链接同步改写了断言；该分支未并入账号管理用例，文件明细里没有 `accounts.spec.ts`），Edge 通道、`--workers=1`；同提交上 Vitest 416 项通过（32 个文件，本单元新增 `entitlements-api.test.ts`、`entitlements-list-query.test.ts`、`gym-card-list-page.test.ts`、`package-list-page.test.ts`、`gym-card-detail-page.test.ts`、`package-detail-page.test.ts` 六个文件，并扩充 `member-detail-page.test.ts` 与 `member-edit-page.test.ts` 的断言）、生产构建通过；后端替身路由测试 `pytest tests/api` 142 项在 `a0eb9b1` 上全部通过（后端行为自 `a0eb9b1` 起未变，之后只有注释调整）。2026-12-09 并入 dev `84db674`（账号管理页面修复合入）后（合并提交 `c4d41dd`），全量浏览器测试 114 项通过 / 0 失败（按文件：`accounts.spec.ts` 16、`design-system.spec.ts` 45、`entitlements.spec.ts` 7、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7；Edge 通道、`--workers=1`），同提交上 Vitest 499 项通过（37 个文件）、生产构建通过，替身路由测试 `pytest tests/api` 213 项通过。完成首轮独立审计修正后，在代码与测试的最终提交 `65216ca` 上，全量浏览器测试仍为 114 项通过 / 0 失败（文件分布同上；Edge 通道、`--workers=1`，约 2.5 分钟），Vitest 512 项通过（37 个文件，修正新增 13 项单元用例），生产构建通过，替身路由测试 `pytest tests/api` 220 项通过（修正新增 7 个用例）。2026-12-10 入场登记单元（路由族、登记页、待核实接入）的代码与测试最终提交 `1535859` 上，Vitest 536 项通过（40 个文件，新增 `entries-api.test.ts`、`entry-register-page.test.ts`、`pending-register-entry.test.ts` 并扩充 `pending-commands.test.ts` 与 `shell.test.ts`）、生产构建通过，后端替身路由测试 `pytest tests/api` 243 项在 `9394ea8` 上全部通过（本单元后端行为自该提交后未变）；浏览器测试按单元过滤器运行通过（`entries.spec.ts` 6 项、`design-system.spec.ts` 46 项含追加的入场页布局核对 1 项）。完成首轮独立审计修正后，在 `b44aadb` 上全量复跑：全量浏览器测试 121 项通过 / 0 失败（按文件：`accounts.spec.ts` 16、`design-system.spec.ts` 46、`entitlements.spec.ts` 7、`entries.spec.ts` 6、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7；Edge 通道，约 2.2 分钟），Vitest 545 项通过（40 个文件，修正新增 9 项单元用例）、生产构建通过，替身路由测试 `pytest tests/api` 243 项通过。完成在途换会员的独立审计修正后，在 `da173cf` 上全量复跑：全量浏览器测试 121 项通过 / 0 失败（文件分布不变，没有新增或改动浏览器用例；Edge 通道，约 2.2 分钟），Vitest 548 项通过（40 个文件，修正新增 3 项单元用例，入场页测试文件 25 条）、生产构建通过，替身路由测试 `pytest tests/api` 243 项通过。其后按第三轮独立审计的一条建议补两条守护用例（提交在途、核实在途时更换会员后迟到的 409 不带进新会员的页面），在 `bd54c65` 上全量复跑：全量浏览器测试 121 项通过 / 0 失败（文件分布不变，没有新增或改动浏览器用例），Vitest 550 项通过（40 个文件，入场页测试文件 27 条）、生产构建通过，替身路由测试 `pytest tests/api` 243 项通过。视觉评审修正（列表布局、详情文案、作废口径两页共用与持卡人显示姓名，五个提交）后的 `7d56441` 上，全量浏览器测试 119 项通过 / 0 失败（按文件：`accounts.spec.ts` 16、`design-system.spec.ts` 49、`entitlements.spec.ts` 8、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7；Edge 通道、`--workers=1`，约 2.0 分钟），Vitest 525 项通过（37 个文件，权益六个单元文件 69 项：接口适配 5、地址栏查询 7、健身卡列表 15、健身卡详情 17、课包列表 11、课包详情 14），生产构建通过，替身路由测试 `pytest tests/api` 220 项通过（后端行为未变）。2026-12-10 首轮自动审计修正后并入 dev `94f5134`（销售功能后端），合并提交 `2eadc29` 上 Vitest 443 项通过（29 个文件）、生产构建通过、替身路由测试 `pytest tests/api` 162 项通过；`frontend/` 与并入前逐字相同，全量浏览器测试 107 项通过 / 0 失败（按文件：`accounts.spec.ts` 16、`design-system.spec.ts` 44、`member-create.spec.ts` 9、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7；Edge 通道）的结果沿用提交 `07b928e` 上的。
  - （原文）器械分支并入课表与登录页后，全量浏览器测试 122 项通过 / 0 失败（按文件：`design-system.spec.ts` 54、`schedule.spec.ts` 10、`equipment.spec.ts` 22、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`shell.spec.ts` 7），Vitest 434 项（31 个文件），替身路由测试 `pytest tests/api` 150 项通过。2026-12-08 第一轮自动审计的两组修正并线后（最终提交 `b7fb303`），全量浏览器测试 128 项通过 / 0 失败（按文件：`design-system.spec.ts` 54、`equipment.spec.ts` 28、`schedule.spec.ts` 10、`member-create.spec.ts` 8、`member-edit.spec.ts` 9、`member-detail.spec.ts` 6、`members-list.spec.ts` 6、`shell.spec.ts` 7），同一条提交链上 Vitest 449 项（31 个文件）、生产构建通过。第二轮自动审计的两组修正并到同一分支后（提交 `da770db`），全量浏览器测试 132 项通过 / 0 失败（按文件：`design-system.spec.ts` 54、`equipment.spec.ts` 32、`schedule.spec.ts` 10、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`shell.spec.ts` 7），同一条提交链上 Vitest 463 项（31 个文件）、生产构建通过。第三轮自动审计的三组修正后（最终提交 `af63b87`），全量浏览器测试 137 项通过 / 0 失败（按文件：`design-system.spec.ts` 54、`equipment.spec.ts` 37、`schedule.spec.ts` 10、`member-create.spec.ts` 8、`member-edit.spec.ts` 9、`member-detail.spec.ts` 6、`members-list.spec.ts` 6、`shell.spec.ts` 7；约 3.2 分钟；较上一轮新增的 5 项都在 `equipment.spec.ts`——修改页 2、详情页 1、报修页 2，`design-system.spec.ts` 里待核实动作格的说明用例已改成三枚按钮、项数不变），同一条提交链上 Vitest 472 项（31 个文件）、生产构建通过。第四轮自动审计的修正与报修页取消在途读取的补做之后（提交 `dfda7be`），全量浏览器测试 137 项通过 / 0 失败（按文件与上一句相同；`design-system.spec.ts` 的三条器械详情用例改了断言，项数不变），同一提交上 Vitest 506 项（31 个文件）与 `pytest tests/api` 150 项通过，生产构建通过。第五轮自动审计的两组修正后（提交 `9ae0283`），全量浏览器测试 137 项通过 / 0 失败（按文件与上一句相同；浏览器用例本轮未改、项数不变），同一提交上 Vitest 508 项（31 个文件）通过、生产构建通过；占位函数的类型改从直接依赖引入后（提交 `e8eb804`），详情页单元测试 39 项通过、生产构建再次通过。报修请求编号修正并入 dev `57608a4` 的合并提交 `ce0b711` 上统一运行全量：Vitest 38 个文件 629 项、生产构建、全量浏览器测试 156 项通过 / 0 失败（`equipment.spec.ts` 38 项）、替身路由测试 `pytest tests/api` 239 项。其后一轮自动审计修正的三个提交（`c2a1556`、`698bc4e`、`8a1d8be`）与补入参的 `0f149e6`：Vitest 38 个文件 644 项通过；产品代码与浏览器用例在 `8a1d8be` 上运行，生产构建通过，全量浏览器测试 161 项通过 / 0 失败（`equipment.spec.ts` 43 项），替身路由测试 `pytest tests/api` 239 项。其后独立审计第一轮的小修正（提交 `1851181`，报修页单元测试由 39 项补到 44 项）：`1851181` 上统一运行全量，Vitest 38 个文件 649 项通过，生产构建通过，全量浏览器测试 161 项通过 / 0 失败（`equipment.spec.ts` 43 项），替身路由测试 `pytest tests/api` 269 项（并入 dev 后多出课程标签的 30 项）；其后并入的提交只改文档与合同测试，前端目录与接口层逐字节相同。
  - （原文）课程管理页分支在 dev `16e94c4` 上另有 Vitest 93 项（7 个文件，`a84ae424` 上的实跑数）、Playwright 24 项（`courses.spec.ts`）与设计系统核对 11 项。场地管理页的单元测试 59 项（6 个文件，本轮换目标竞态修正新增 3 项后详情面板文件实跑 14 项通过）、浏览器测试 21 项（`venues.spec.ts`）与设计系统核对 9 项。
  - （原文）2026-12-12 赠卡规则分支并入销售分支的头 `1382cf4c`（含开发分支 `ba85852c`，合并提交 `acaf4212`）后：工作树根目录 `pytest tests/contracts` 18 项、`pytest tests/api` 526 项通过；`frontend/` 下全量 Vitest 964 项（65 个文件）通过，`navigation.test.ts` 的管理员入口断言按合并后的真实路由改为包含教练管理、前台订单与销售办理入口（定向运行 7 项通过）；合并时 `design-system.spec.ts` 的赠卡规则新建页用例缺失 for 循环与 test 块的两行闭合，补回后（提交 `f3d1f202`）生产构建通过，该文件以 `--list` 列出 76 项完成语法核对；全量浏览器测试在本批页面检查点的头统一运行并通过（见下方 2026-12-12 检查点句）。
  - （原文）2026-12-12 报表单元（经营统计页与导出，FE-REPORT-01～05）并入销售检查点头 `1382cf4c`（含开发分支 `ba85852c`）：分支基于 dev `87e63ef1`，交付时 `pytest tests/api/test_reports.py` 28 项通过（替身），Vitest 24 个文件 238 项通过（基线 168 / 19 文件；报表单元新增 `download`、`reports-query`、`reports-format`、`reports-page`、`reports-revenue-section` 5 个文件与 `navigation` 补充的已实现入口 `/admin/reports`，含视觉修正后补的 2 条导出提示用例），生产构建通过；Edge Playwright 全量 54 项通过（`reports.spec.ts` 10 项、`design-system.spec.ts` 的报表页布局与「正在更新」用例；提交 `a47bd52b`）
  - （原文）评价页另有 Vitest 26 项（`reviews-api.test.ts`、`reviews-page.test.ts`、`reviews-list-page.test.ts`）、Playwright 12 项（`reviews.spec.ts`，含长留言三宽度量测、多位编号不撑宽与 390 卡片列名三条），`design-system.spec.ts` 另加评价页布局与对比度核对 1 项
  - （原文）2026-12-12 评价、课程推荐、经营统计、排课、操作日志、顶栏窄屏修正与会员详情页修正这一批在同一分支上核对完毕：按顶栏窄屏修正、操作日志、会员详情页修正的顺序并入各单元的头，中途并入到课、入场、权益与赠卡规则批的检查点头 `3686c5fd`，再并入评价、课程推荐、经营统计与排课四个单元的组头 `51319197`，链上修正覆盖合并带入的面板滚动留白、开发记录措辞与课次详情页提示，最后并入开发分支头 `b512a212`（合并提交 `4828f326`）。两个 pytest 项在头 `4828f326` 上运行：工作树根目录 `pytest tests/contracts` 43 项、`pytest tests/api` 1127 项通过（两项合计 1170 项）；全量浏览器测试先在该头上运行一遍，481 条中 480 项通过、1 项失败（Edge 通道、单工作进程，约 9.0 分钟）：停售产品用例在点击「停售」前等待产品详情键值清单包含「销售中」超过 5 秒超时，`products.spec.ts` 随即定向重跑 14 项全部通过（含这条用例），这一批没有改动产品域代码与产品用例，超时原因未确定。其后按独立审核建议改写排课共用动作文件的一行注释（提交 `d3f35013`，只改 `frontend/` 下一个文件，`tests/` 与后端 `src/` 没有变化，两个 pytest 项不在其上重跑），三项前端全量在该提交上重跑：`frontend/` 下全量 Vitest 1779 项通过（127 个文件）、`npm run build`（含 vue-tsc 类型检查）通过、全量浏览器测试 481 项全部通过（Edge 通道、单工作进程，约 7.9 分钟；按文件：design-system 149、equipment 43、courses 24、venues 21、coaches 21、attendance 16、accounts 16、products 14、reviews 12、measurements 12、gift-rules 12、shell 11、schedule 10、reports 10、waitlist 9、recommendations 9、notifications 9、member-edit 9、member-create 9、bookings 9、logs 8、entitlements 8、member-archive 7、scheduling 6、members-list 6、member-detail 6、entries 6、sales 5、sale-orders 4）；用例清单 `npx playwright test --list` 列出 29 个文件 481 条（用例文件未改）。真实接口联调待测试环境；真实 MySQL 全套已由专用测试环境在头 `4828f326` 上运行并通过，其后的提交只改 `frontend/` 与 `docs/` 下的文件，全套结果继续适用。

### [2026-12-12] 统计单元独立审核意见落实后的验证

- **环境**：Windows 11，独立工作树（分支 `feat/equipment-measurement-statistics-final`，已并入开发分支头），用主检出的虚拟环境解释器在工作树根目录运行；本机不连数据库，各项检查串行执行。
- **用例变化**：`tests/unit/test_equipment_measurement_statistics.py` 从 12 条补到 18 条，覆盖审核列出的六条边界：分子为零但总数非零时百分比为 `Decimal("0.00")` 而不是 `None`；有器械但维修记录为空时解决率为 `None`；三状态均分时三个百分比合计为 99.99（各自独立舍入的固有性质）；同一测量时刻的两条体测记录按记录编号决定首末；器械、维修、体测三处非 View 输入各自抛 `InvalidInputError`；两个统计函数接受生成器输入（单次遍历的 Iterable）。
- **结果**：`python -B -X utf8 -m pytest tests/unit/test_equipment_measurement_statistics.py -q -p no:cacheprovider` 18 项通过；`python -B -X utf8 -m examples.statistics_demo` 退出码 0，输出与本文件既有条目记录的固定预期一致；`python -B -X utf8 -m pytest tests/contracts -q -p no:cacheprovider` 42 项通过；`python -B -X utf8 -m unittest discover -s tests/contracts -p "test_*.py"` 33 项 OK。开发记录的结构检查（相对基线提交的重复标题、重复正文与旧说法，以及合并残留的孤立标题）与 `git diff --check` 在本轮提交前通过。去掉第三方包路径再启动示例（`python -S -B -X utf8 -m examples.statistics_demo`），在导入阶段报 `No module named 'sqlalchemy'`，所以示例说明保留「先安装依赖」这一前提。
- **专用测试环境的正式结果**：被测提交 `784b78b3`（本分支并入开发分支头 `2e7d860f` 之后的最终头），全套 `3560 passed, 201 warnings`，用时 22 分 13 秒，退出码 0。本分支改动了允许差异目录之外的文件（`src/`、`examples/`、`tests/README.md`），所以不沿用开发分支被测提交的结果，在本分支的最终头上实跑。
- **遗留问题**：最后一轮独立审核（对象同一提交）没有阻塞和应修，有一条建议未采纳，见开发日志同日条目。

### [2026-12-12] 根说明与后端测试说明的收口变更（docs/wrap-up）

- **环境与版本**：Windows 11 宿主上的独立工作树（分支 `docs/wrap-up`，基于开发分支头 `ea3c0f26`）；本地检查用主检出的虚拟环境解释器在工作树根目录运行，不连数据库。数据库全套在专用测试环境（同机虚拟机上的真实 MySQL 8.4）运行。
- **改动范围**：`README.md` 的「当前状态」（含按审核意见补全的命令行入口清单）与 `tests/README.md` 的两处登记，都在允许差异的目录之外，所以推送前在覆盖它们的提交上另取专用测试环境的全套结果。
- **专用测试环境的第一次尝试**：被测提交是这批变更的早期版本，受宿主机内存不足拖累，开始后约每分钟 4 条，运行约一刻钟后主动结束，结果作废，不作为任何提交的验证依据。
- **专用测试环境的第二次尝试**：被测提交已含换行符处置的验证结果，进行到约两成时，因审核意见要求补全根说明里的命令行入口清单，被测提交不再是最终要推送的头，主动结束，结果作废。
- **专用测试环境的正式结果**：被测提交 `26834411`（含按独立审核意见补全的命令行入口清单与两处记录更正）。这个提交上的第一轮运行被宿主机卡死中断，不作依据；虚拟机重启后重跑，全套 `3186 passed, 201 warnings`，用时 21 分 15 秒，退出码 0。本地检查在 `26834411` 上复跑：合同 42 项通过、`unittest` 33 项 OK、`git diff --check` 无输出。
- **并入开发分支后的验证**：`df90fa4e` 并入 `b512a212` 后，在专用 MySQL 8.4 环境运行 `all` 全套，3727 项通过，201 条警告，用时 22 分 37 秒，退出码 0。
- **换行符处置的验证**：一次性仓库使用本项目的 `.gitattributes`，`core.autocrlf=true` 时清单检出为 CRLF。另取清单副本改动一处中文状态，分别保存为 LF、CRLF 和混合换行。在三个样本上运行 `tests/README.md` 的 Python 转换命令，结果都与包含该修改的 LF 副本逐字节相同，UTF-8 BOM 保留。
- **更正换行修复步骤、前后端分册和教练学员名单状态**：Windows 宿主执行 `python -B -X utf8 -m pytest tests/contracts -q -p no:cacheprovider`，43 项通过，其中功能清单 15 项。`python -B -X utf8 -m unittest discover -s tests/contracts -p "test_*.py"` 33 项通过，`git diff --check` 无输出。在 `d5c7ebb4` 上重跑专用 MySQL 8.4 环境的 `all` 全套，3727 项通过，201 条警告，用时 25 分 51 秒，退出码 0。
- **并入 PR #88 后的复核**：`140d8904` 并入 `0bdf25f7`。相对 `d5c7ebb4`，数据库相关的 158 个后端模块逐个比对，模块集合和内容一致；`frontend`、`docs`、`src/web`、`tests/api`、`tests/unit`、`tests/contracts` 六个目录之外无差异。两个检查均退出 0，沿用 `d5c7ebb4` 的数据库结果。合并后的清单保留两侧共 15 行、29 格改动；开发记录在两侧已有的标题、正文与顺序均保留。Windows 宿主复跑合同 43 项、`unittest` 33 项通过。
- **清单与架构勘误**：在 `140d8904` 的工作树中更正 55 条开发备注。相对 `0bdf25f7` 逐格比对，共 56 行、57 格变化：56 条开发备注及 `FE-BOOK-04` 的状态。清单含表头 224 行、12 列，UTF-8 BOM 与 LF 保留。核对前端 10 个待核实操作名、变更中的相对文件链接和两份记录的标题顺序。按上面的 Windows 命令复跑合同 43 项、`unittest` 33 项通过，`git diff --check` 无输出。
- **接口核对**：Windows 宿主在同一工作树执行 `python -B -X utf8 -m pytest <测试文件> -q -p no:cacheprovider --disable-warnings`。第一组为 `tests/api/` 下的 `test_auth.py`、`test_accounts.py`、`test_members.py`、`test_coaches.py` 和 `tests/unit/` 下的 `test_auth_logic.py`、`test_auth_service.py`，251 项通过、72 条警告。第二组为 `tests/api/` 下的 `test_products.py`、`test_equipment.py`、`test_notifications.py`、`test_attendance.py`、`test_logs.py`、`test_recommendations.py`、`test_reviews.py`，另加 `--maxfail=1`，273 项通过、1 条警告。第三组为 `tests/api/` 下的 `test_gift_rules.py`、`test_sales.py`、`test_bookings.py`，178 项通过、1 条警告。API 测试用替身验证 HTTP 路由与数据转换，不连接生产数据库。

### [2026-12-12] 保留生产数据库更新 API 和网页（VM）

- **环境与版本**：VM 生产环境由 `ea3c0f26` 升级到 `0bdf25f7`，站点仍绑定回环端口 30022，以 `/gym/` 为网关路径前缀。PR #88 的分支头 `ecd940d8` 与合并提交的文件树相同。
- **部署演练**：PR #88 的干净机器部署演练通过，耗时 1 分 29 秒。一次性环境使用 `WEB_BASE=/`、`SITE_PORT=8080`，完成配置校验、镜像构建、启动、登录页、匿名 401、`/profile` 回退和演示登录检查。重启服务后、销毁卷并重新初始化后，演示账号均可登录；没有用额外业务记录检查重启后的数据保留情况。
- **生产升级**：`docker compose config --quiet` 通过。`docker compose build api` 用时 9 秒，`docker compose build web` 用时 82 秒，`docker compose up -d --no-deps --no-build api web` 用时 8 秒。两个运行容器均使用新构建的镜像。数据库容器标识、启动时间、重启次数和 `gym_db-data` 挂载不变，状态为 healthy。API 挂载 `gym_backend-logs`，启动日志显示核对已有数据库、结构版本 4、演示数据已存在并跳过生成、应用启动完成。三个容器的重启次数均为 0。
- **VM 回环网关验收**：`/gym` 返回 308，跳转到 `/gym/`。首页返回 200，带前缀的静态资源请求 48 次均成功。登录页、个人资料页、评价、推荐、管理员日志、报表和排课共 7 个路径直接访问均返回应用首页。匿名访问会员接口返回 401，演示会员登录与 `/gym/api/auth/me` 返回 200，身份一致。该会员查询 `/gym/api/reviews` 与 `/gym/api/recommendations` 均返回 200，核对了列表、页码和总数的响应结构。
- **验证范围**：未复测 VPS 公网入口。管理员页面只检查路由回退，未验证业务操作；会员只读查询未覆盖提交评价或跨角色业务流程。

### [2026-12-12] 生产环境按全新数据库升级到开发头（VM）

- **环境与版本**：VM（生产环境，同机虚拟机上的 Docker 与 Compose）的部署目录检出开发分支头 `ea3c0f26`；`.env` 保持 `WEB_BASE=/gym/`、`SITE_BIND=127.0.0.1`、`SITE_PORT=30022` 与演示数据开关；访问经前置网关的 `/gym/` 前缀。
- **升级步骤**：旧数据库由早期脚本初始化，启动检查会拒绝，所以按全新数据库升级。`docker compose config --quiet` 通过后执行 `docker compose down -v` 删除容器与数据卷，再先构建 api、后构建 web（api 镜像 43 秒：依赖层沿用构建缓存，日志里只重建了复制源码之后的几层；web 镜像 2 分 16 秒），最后 `docker compose up -d`。
- **冷初始化耗时**：`up -d` 从执行到三个容器都运行 3 分 34 秒，其中数据库容器首次初始化到通过健康检查 3 分 13 秒，接口容器与站点容器随后启动；三个容器的重启次数均为 0。
- **接口日志**：依次为「目标数据库为空，开始初始化结构」「成功创建 35 张表」「数据库版本：4」「已生成演示数据：4 个账号、1 个会员档案、1 个教练档案」，随后 Uvicorn 开始监听。
- **验收**：经网关验收 `/gym` 返回 308 且跳转到 `/gym/`、首页返回 200 并引用 25 个带前缀的静态资源、`/gym/login` 与 `/gym/profile` 回退到首页、匿名访问 `/gym/api/members` 返回 401、演示会员登录后 `/gym/api/auth/me` 返回会员身份。演示密码只在验收脚本进程内读取，输出按该值过滤。
- **部署演练**：当前编排的「部署演练」工作流在 PR #50 的分支头 `6627a4b0` 上通过（`WEB_BASE=/`、显式 `SITE_PORT=8080`），一次性 runner 上完成编排配置校验、镜像构建、启动并等待演示账号可登录、登录页、未登录 401、`/profile` 回退和演示账号登录检查。重启服务后以及销毁数据卷、重新初始化后，演示账号均可登录。

### [2026-12-12] 容器部署分支并入开发分支头后的全套结果与最终头核对（deploy/compose）

- **环境与版本**：Windows 11 宿主上的独立工作树（分支 `deploy/compose`），本地检查用主检出的虚拟环境解释器在工作树根目录运行，不连数据库；数据库全套在专用测试环境（同机虚拟机上的真实 MySQL 8.4）运行。被测提交 `0d44dbbd`（部署分支并入教练建档操作名的结构检查修正之后的头）；其后的提交只有并入开发分支头的合并提交（`8673b1fc` 并入 `ba85852c`，`ffc2909c` 并入 `ca0cf73a`、`700cbba1` 并入 `1ed51f35`）与只改文档的提交，三份开发记录的冲突都按两边条目都保留解决。
- **专用测试环境结果**：被测提交 `0d44dbbd` 的全套 `3111 passed, 201 warnings`，用时 2 小时 47 分（04:17:45 开始，07:05:14 结束）。其中 04:23 到 06:57 前后受宿主机内存不足拖累（测试虚拟机的内存被换出到页面文件，约每分钟 2 条，06:57 时完成 690 条），此后恢复到正常速度。
- **最终头的两条核对**（被测提交 `0d44dbbd` 对最终头）：后端导入闭包 158 个模块逐模块相同；排除允许差异的目录（`frontend`、`docs`、`src/web`、`tests/api`、`tests/unit`、`tests/contracts`）后无差异，两条命令退出码均为 0。按后端测试说明的条文沿用被测提交的全套结果，不在最终头另跑全套。
- **本地结果**（合并提交 `700cbba1`，其后只有文档提交）：`python -B -X utf8 -m pytest tests/contracts -q -p no:cacheprovider` 42 项通过；`python -B -X utf8 -m unittest discover -s tests/contracts -p "test_*.py"` 33 项 OK；`python -B -X utf8 -m src.cmd.test unit` 2859 项通过、327 项按入口 deselect、74.51 秒；前端 `npm --prefix frontend run test -- --maxWorkers=4` 59 个文件 916 项通过；`VITE_BASE=/gym/ npm --prefix frontend run build`（含 `vue-tsc --noEmit`）通过；`git diff --check` 无输出。
- **合并提交的核对**（`700cbba1` 相对开发分支头 `1ed51f35`）：合并结果相对开发分支的差异只有本分支自己的 32 个文件；三份开发记录相对并入一侧只增加本分支的条目（非空行：设计决策 22、开发日志 32、测试笔记 45），相对并入前的头没有缺少的行，本分支独有条目的相对顺序不变，标题没有重复；功能清单相对开发分支没有差异。
- **持续集成与部署演练**：在 PR 的分支头上运行，结果见 PR #50 与对应的工作流记录。

### [2026-12-12] 销售办理页横幅重复显示与重复样式段修正后的全量重跑
- **环境**：Windows 11 独立工作树（分支 `feat/web-sale-orders`），被测提交 `2551e0a6`（修正提交 `0708b5b1` 与 `2551e0a6`）；Windows 宿主上不运行数据库全套，结果按两条核对沿用开发分支被测提交的全套结果。
- **命令与结果**（各项检查串行运行）：工作树根目录 `python -B -X utf8 -m pytest tests/contracts tests/api -q -rs -p no:cacheprovider` 513 项通过（1 条 httpx 弃用警告）。`frontend/` 下 `npx vitest run` 59 个文件 914 项通过（较修正前的 913 项多 1 项，即外壳横幅的新用例）、`npm run build` 通过。全量浏览器测试 238 项通过 / 0 失败（Edge 通道、单工作进程串行，约 4.8 分钟；项数与按文件分布与上一条检查点条目相同，`sales.spec.ts` 第 5 条改了核实时序与断言、条数不变）。
- **变异核对**：临时去掉接管函数里新加的销售办理页分支，`npx vitest run tests/unit/shell.test.ts` 中新用例失败（办理页上期望 1 条横幅、实际 2 条），同文件其余 6 项不受影响；恢复分支后 7 项通过。
- **数据库测试的沿用**：真实 MySQL 全套不在本分支重跑，按两条核对沿用开发分支被测提交 `04c6b1a4` 的结果：排除前端、文档、Web 适配层与替身测试目录后的差异比对退出 0；后端导入闭包比对退出 0（两侧各 158 个模块逐模块相同）。


### [2026-12-12] 顶栏窄屏修正并入销售检查点头后的验证与几何断言清欠
- **环境**：Windows 11、独立工作树、分支 `fix/web-topbar-narrow`。合并提交 `a97b916d`（父起点头 `30aca2ff` 与销售检查点头 `1382cf4c`，后者含开发分支 `ba85852c`），本机虚拟环境跑后端（无 MySQL，路由替身）。
- **合并核对**：对两个父提交均无删除文件、`git diff --check` 无输出、无冲突标记；三份开发记录条目为两父条目的并集（缺 0、多 0、正文不一致 0）；并入一侧固有的 6 处「同一段正文出现在两个条目下」按其原样保留，不在本次合并里修。
- **合并头快速验证**：工作树根目录 `pytest tests/contracts tests/api -q -rs -p no:cacheprovider` 513 项通过（1 条 httpx 弃用警告，与既往相同）；`frontend/` 下 `npm run build` 通过、`npx vitest run tests/unit/shell.test.ts --maxWorkers=4` 6 项通过（各项检查串行运行）。
- **清欠**：外壳用例 `shell.spec.ts` 里第二行几何断言的视口宽从 `window.innerWidth` 改为 `document.documentElement.clientWidth`，与量测同源；只改断言与注释，不起浏览器，`npx playwright test --list tests/e2e/shell.spec.ts` 列出 11 条用例（与本文件 11 条的登记一致）。
- **MySQL 沿用核对**：真实 MySQL 全套不在本分支重跑，按两条核对沿用开发分支被测提交 `04c6b1a4` 的结果：白名单目录外差异比对与后端导入闭包比对均退出 0（本条回填时实测）。

### [2026-12-12] 权益来源判别字段回正与第一轮复核修正的验证
- **环境**：Windows 11 独立工作树（分支 `feat/web-entry`）；各项检查串行运行。
- **命令与结果**：来源判别字段回正（提交 `f57ae4e9`）：`pytest tests/contracts tests/api` 594 项通过；全量 Vitest 68 个文件 1023 项通过；`npm run build` 通过；触及的浏览器用例文件只做用例清点（`entitlements.spec.ts` 8 项、`entries.spec.ts` 6 项）。第一轮复核修正（提交 `3a1483ec`）：定向单元测试 6 个文件 98 项通过（含新补的资格摘要形状不合规用例），生产构建通过，浏览器用例清点（`design-system.spec.ts` 79 项、`entitlements.spec.ts` 8 项、`entries.spec.ts` 6 项、`member-detail.spec.ts` 6 项）；路由说明修正（提交 `3202fe0a`）：`pytest tests/api` 576 项通过。

### [2026-12-12] 日志单元并入后的验证与清欠用例核对
- **环境**：Windows 11 独立工作树（分支 `feat/web-logs`，基于 `73778717`，并入 `1382cf4c` 后合并头 `87eb5bd3`，清欠提交 `01903a70`）。三份开发记录的合并核对（条目并集缺 0 多 0、同名条目取并入一侧）与记录结构检查（重复标题 0）退出 0。
- **命令与结果**（各项检查串行运行）：合并头 `87eb5bd3` 上工作树根目录 `python -B -X utf8 -m pytest tests/contracts tests/api -q -rs -p no:cacheprovider` 538 项通过（1 条 httpx 弃用警告）；`frontend/` 下 `npm run build` 通过、`npx vitest run tests/unit/logs-api.test.ts tests/unit/logs-page.test.ts tests/unit/navigation.test.ts --maxWorkers=4` 29 项通过（3 个文件）。清欠提交 `01903a70` 上 `npx playwright test --list tests/e2e/logs.spec.ts` 8 项、`tests/e2e/design-system.spec.ts` 74 项（只列用例不起浏览器）。最终头的全量 Vitest、构建与两条沿用核对见并入完成后的补记。
- **测试发现**：清欠建议 8 落地时核对了断言语义——表格自身 `scrollWidth <= clientWidth` 在面板滚动场景对表格内容恒成立，不能单独当溢出核对，改为页面级 `scrollWidth === clientWidth` 加面板内容不超出面板，与器械列表页既有写法一致。

### [2026-12-12] 销售订单与销售办理检查点的全量验证
- **环境**：Windows 11 独立工作树（分支 `feat/web-sale-orders`）。被测提交 `8a23ee81`：销售订单与销售办理经合并头 `9b973bb9`、`b9f5183f` 合入同一条链（链上另有修正 `116fc7b4` 与 `a1b4e54e`），其后并入开发分支 `4a950433`、`ba85852c`（合并头 `3e0d664e`、`b1d9c445`）；开发分支头核对时仍为 `ba85852c`，`frontend` 与 `src/web` 两个目录的树与并入时相同；Windows 宿主上不运行数据库全套，结果按两条核对沿用开发分支被测提交的全套结果。
- **命令与结果**（各项检查串行运行）：工作树根目录 `python -B -X utf8 -m pytest tests/contracts -q -rs -p no:cacheprovider` 18 项通过；`python -B -X utf8 -m pytest tests/api -q -rs -p no:cacheprovider` 495 项通过（1 条 httpx 弃用警告）。`frontend/` 下 `npx vitest run` 59 个文件 913 项通过、`npm run build` 通过。全量浏览器测试 238 项通过 / 0 失败（Edge 通道、`--workers=1`，约 4.8 分钟；按文件：`design-system.spec.ts` 73、`equipment.spec.ts` 43、`coaches.spec.ts` 21、`accounts.spec.ts` 16、`products.spec.ts` 14、`schedule.spec.ts` 10、`notifications.spec.ts` 9、`member-edit.spec.ts` 9、`member-create.spec.ts` 9、`shell.spec.ts` 7、`members-list.spec.ts` 6、`member-detail.spec.ts` 6、`member-archive.spec.ts` 6、`sales.spec.ts` 5、`sale-orders.spec.ts` 4）。
- **数据库测试的沿用**：真实 MySQL 全套不在本分支重跑，按两条核对沿用开发分支被测提交 `04c6b1a4` 的结果：排除前端、文档、Web 适配层与替身测试目录后的差异比对退出 0；后端导入闭包比对退出 0（两侧各 158 个模块逐模块相同）。
- **本条回填**：只改文档，被测提交之后没有改代码与用例，上述数字沿用。

### [2026-12-11] 体测单元修正轮（`e8a72473`）的用例补齐、变异核对与计数核对
- **环境**：同 2026-12-08 体测条目（Windows 11 独立工作树；Node 25.2.1，Vitest 4.1.12（jsdom，UTC+8），Playwright（Edge 通道，UTC+8）），本轮分支 `pre/fe4-measurements`。
- **用例变化**：`measurement-compare.test.ts` 补两条——选项查询失败显示错误说明与重试（断言不出现「记录不足」、不出下拉框、不发对比，重试成功后撤掉提示、出现两个下拉框并自动对比）、选项未返回时不先显示空态（选项查询挂起期间只有标题）。`measurement-record-form.test.ts` 补迟到的网络错误一条（换会员后放行拒绝，断言原会员的查询缓存失效、不进待核实面板），迟到的结果未知（带编号）用例补失效断言、迟到的 422 用例补缓存不动断言，422 行内用例改走真实后端分支；挂载夹具把 `QueryClient` 提升出来——列表页与对比区夹具返回它，录入表单夹具返回 `invalidateQueries` 的监视。`measurements-list-page.test.ts` 补三条——已有结果后的刷新失败保留表格与分页（失效列表键后断言行数与分页仍在、上方给出重试提示）、页码越界回第 1 页（地址栏回到无参数、按第 1 页重取）、切换每页条数回到第 1 页（地址栏只留 `pageSize`、按第 1 页 50 条重取）。`measurements-query.test.ts` 参数表补 `['0172','172.00']`、`['0065.50','65.50']`、`['0172.999','173.00']` 三行。
- **计数核对**：静态清点五个测试文件的用例数 20、28、15、26、14，合计 103（修正前 20、25、12、25、12，合计 94；净增九条即上段所列）。
- **实跑与来源**：`measurements.spec.ts` 过滤运行 12 项通过（2026-12-11，本机浏览器测试脚本、Edge 通道）；五个单元文件 103 项通过、两次变异核对（去掉迟到分支的失效调用后 2 条失败、去掉 422 行内赋值后 1 条失败，恢复后通过）、类型检查与生产构建通过，取自修复提交时的验证运行。本条目随其后的文档提交补记，补记时只做静态清点、未重跑测试；整库 Vitest、构建与全量浏览器测试按约定并入开发分支后统一补跑。

### [2026-12-12] 固定名称部署的 VM、VPS 与重启数据保留复测（deploy/compose）
- **环境与版本**：Windows 11 宿主只负责编排和记录；Docker、MySQL 8.4 与 Compose v2 在同机 VM 执行，VPS 提供公网入口。首次启动检出 `f51ae137`，固定名称重建、镜像构建与重启复测检出 `f1406bc3`；`fc94a091` 相对它只改两份开发记录，不改变运行代码或编排。VM 保留既有 `.env`、`config.json`、`gym_db-data` 和 `gym_backend-logs`，没有输出配置或凭据。
- **构建与启动**：`docker compose config --quiet` 通过；在 VM 依次执行 `docker compose build api`、`docker compose build web`，随后 `docker compose up -d` 成功。旧 `gym-db-1/gym-api-1/gym-web-1` 被 `gym-db/gym-api/gym-web` 替换；`docker compose ps` 显示 db healthy、api/web 运行，web 只发布回环 30022，两个命名卷仍存在。
- **网关与访问验收**：目标应用路由精确改为 `/gym` 308 到 `/gym/`、`handle_path /gym/*` 剥前缀转发到回环 30022，配置验证通过后按运维正源应用。相同标准库脚本分别经 VM 回环和 VPS 公网执行：308、首页 200（1851 字节）、22 个带前缀静态资源、登录页与个人页 history 回退、匿名会员列表 401、演示会员登录和 `/auth/me` 均通过；至少一个 JavaScript 分包含 `/gym/api`，`/auth/me` 与登录 actor 完全相等。
- **重启复测**：执行 `docker compose restart`，三个固定名称容器均恢复，接口就绪探测通过；随后 VM 回环再次完整通过上述检查，VPS 公网也再次完整通过。演示会员在重启后仍能登录且身份一致，作为本轮既有数据保留的业务验收证据。
- **失败定位**：首次 `up -d` 因旧健康窗口不足留下 api/web Created，数据库日志显示初始化仍推进，待其健康后第二次同一命令成功；没有 `down -v` 或删除卷。验收脚本第一次误要求每个 JavaScript 分包都含 `/gym/api`，第二次误读 Actor 合同中不存在的 `username`；修正为聚合检查 API 基址、按真实 Actor 合同核对后，旧部署与固定名部署的 VM/VPS 链路均通过。
- **未覆盖项**：固定名复测保留既有卷，不覆盖全新数据卷的冷初始化耗时；未做生产备份恢复。最终并线头的真实 MySQL 全套尚未运行，PR 部署演练与三项 CI 待最终头运行，不能用本次生产访问结果替代。

### [2026-12-11] 部署编排固定容器名与冷启动健康窗口的本地验证（deploy/compose）
- **环境**：Windows 11 的 Git Bash，独立工作树（分支 `deploy/compose`，基于部署候选头 `d6f4a5f3`），用主检出的虚拟环境解释器在工作树根目录运行；本轮在 Windows 宿主只做静态解析与替身验证，不启动容器、不连接 MySQL、不登录 VM、不推远端；本轮只改 `compose.yml`、`tests/contracts/` 与文档。
- **问题来源**：目标服务器（VM）首次 `docker compose up -d` 实测：`db` 的 MySQL 首次初始化未在当时的健康窗口（`start_period: 60s`，加 `retries: 20 × interval: 5s` 的重试预算共 160 秒）内完成，`api` 与 `web` 保持 Created；数据库随后实际转为健康，第二次执行同一命令成功，判定为冷启动窗口不足而非初始化失败。容器名来自用户询问生产环境是否保留 `gym-db-1` 这类 Compose 默认名，按固定单实例名称处理。
- **改动**：`compose.yml` 三个服务增加 `container_name: gym-db/gym-api/gym-web`；db 健康检查 `start_period` 60s 改 300s（`interval: 5s`、`timeout: 5s`、`retries: 20` 保留）。新增 `tests/contracts/test_compose_contracts.py`：标准库解析编排用到的受限 YAML 子集，不引入第三方依赖，固定服务名恰为 db/api/web、三个容器名、web 独占发布且默认回环 `127.0.0.1:30022`、db 健康探测走 TCP、冷启动窗口 ≥ 300 秒且其余参数保留、api 等 db healthy、web 等 api、顶层卷仍为 db-data 与 backend-logs，共 8 项。
- **本地结果**：系统解释器运行 `python -B -X utf8 -m unittest discover -s tests/contracts -p test_compose_contracts.py -v`，8 项通过；虚拟环境运行 `python -B -X utf8 -m pytest tests/unit/test_deploy_bootstrap.py tests/contracts -q`，47 项通过（21 项引导替身用例沿用，合同 26 项含新增 8 项）。测试源码只导入标准库；独立复核另以禁用 `yaml` 模块的方式重跑同一 unittest 入口，8 项通过，排除对 PyYAML 的隐式依赖。
- **变异核对**：临时删掉 `gym-web` 的 `container_name` 行，容器名用例失败（`'web': None != 'gym-web'`）；临时把 `start_period` 缩回 `60s`，冷启动窗口用例失败（`60 not greater than or equal to 300`）。两次变异均按字节还原（`cmp` 核对无差异）后复跑 8 项通过。独立复核加做第三组变异，把 web 默认绑定地址改为 `0.0.0.0`，回环发布用例按预期失败。
- **未执行项**：本条目只记录 Windows 本地验证，未执行目标服务器复测；后续 VM、VPS 与 restart 结果见 2026-12-12 条目。复测保留既有数据卷，不通过删除卷重造冷启动场景，全新数据卷的实测初始化耗时仍未取得。专用测试环境（真实 MySQL）未在本条目中运行——本轮不改 `deploy/bootstrap.py`、`src/` 与 `sql/`，依赖 MySQL 的测试模块闭包未变。

### [2026-12-11] 部署单元独立审核的历史验证状态修正
- **审核范围**：`399730fe..ecd8e2ad` 的 18 个文件。审核在提交快照中重跑 `tests/unit/test_deploy_bootstrap.py`，21 项通过；去掉 `close_engine` 后 6 项失败，翻转空库分支与演示数据开关后 2 项失败，说明资源关闭和分支开关断言有效。两次临时变异均按字节还原。
- **发现与修正**：`docs/deployment.md` 把 `f82cbf7b` 的历史演练归到了当时尚不存在的 `WEB_BASE=/` 配置，现把历史通过结果与当前编排的待复验项目分开写；`frontend/Caddyfile` 顶部注释改为只在需要按具体地址匹配站点时设置 `SITE_ADDRESS`，经前置网关转发通常不需要设置。本次没有修改可执行代码与配置值。
- **修正后验证**：在工作树重跑同一引导测试文件，21 项通过；`git diff --check` 干净。前端全量测试与两种构建没有因这两处文字修正重跑；本条目审核时真实 compose 演练、VM 部署与网关链路尚未执行，VM 与网关实测见 2026-12-12 条目，PR 部署演练仍以最终头运行为准。

### [2026-12-12] 功能清单格式契约扩展（状态白名单两值与模块内编号顺序）的验证
- **环境**：Windows 11，独立工作树（分支 `test/feature-list-contract`）；本机已安装依赖的虚拟环境 Python 3.13.9、pytest 8.4.2，不连数据库。功能改动基于保留组员提交 `cfdb461c` 并入 dev `bf8c0709` 的合并头，下列计数在本单元功能提交后的最终代码上实测。
- **用例**：`tests/contracts/test_feature_list.py` 新增 5 条（相对合并头的 10 项）——遍历 `STATUSES` 每个值单独出现都零问题；`STATUSES` 恰为 `docs/README.md` 约定的六个状态；SYS-01、SYS-03、SYS-02 构造倒序，断言唯一问题带行号、ID 与两个编号；SYS-01、SYS-02、UI-02、UI-03（同号不同前缀）与 MEM-05、MEM-06、BOOK-01、BOOK-02（跨模块重开小编号）都零问题；模块不连续用例在再次出现的会员行后又加一条同模块记录，钉住报出之后同块后续行不级联。跳过不可比较行的用例现有六组子样例：编号形态非法（DEMO-A）与「形态非法但以数字结尾」（DEMO_09，含下划线）各自只报形态问题——后者钉住参与比较按完整 ID 形态判定、不是只看以数字结尾；列数不对的短行编号用 DEMO-09（后缀大于两侧，若参与比较会误报倒序）、「列数不对且模块格错位」的 13 列宽行（模块格是另一模块名，若参与模块遍会把后续合法行误报成模块不连续），各自只报列数问题；另有两个子样例守护比较基准的维护——新模块首行编号形态非法（会员 MEM-05 后接预约 DEMO-A、BOOK-01）仍只报形态问题，同模块内非法行之后的真实倒序（基础 SYS-03、DEMO-A、SYS-02）在形态问题之外照常报倒序。原「白名单违规」用例的非法状态样例从「已完成」换成「已上线」（前者已合法）。
- **结果**：定向 `python -B -X utf8 -m pytest tests/contracts/test_feature_list.py -q` 15 项通过（合并头版本 10 项）；`pytest tests/contracts -q` 33 项通过；`python -B -X utf8 -m unittest discover -s tests/contracts -p "test_*.py"` 24 项 OK；完整入口 `python -B -X utf8 -m src.cmd.test unit` 2764 项通过、323 项按入口 deselect、55.35 秒。两轮独立审核补边界子样例与模块不连续用例的后续行之后，定向、contracts、unittest discover 与完整入口都在最终代码上重跑，计数不变（15 / 33 / 24 / 2764 通过、323 项 deselect）。并入开发分支头 `4a950433`（合并提交 `bccf0ef9`；其后 `59e513f2` 补回合并时在行对齐中丢失的遗留问题行，`b7473e6e` 补全换行符检出说明与节略引文）后在 `b7473e6e` 上重跑，环境同上（Windows 宿主、本地入口、不连数据库）：定向 15、contracts 33、unittest discover 24 计数不变，完整入口 2766 项通过、325 项 deselect、48.02 秒，较并入前通过数与 deselect 数各多 2 项，是开发分支带入的收款回读修正新增用例。回填这些结果的提交只改开发记录，没有再重跑。双父差异复核：合并头相对 `4a950433` 恰为本单元 6 个文件，相对合并前的本分支头恰为开发分支带入的 14 个文件；两份冲突的开发记录两侧条目逐字保留、无重复、顺序合理；功能清单与「`4a950433` 的版本仅把 UI-02 行移到 SYS-02 行之后」逐字节一致（UTF-8 BOM、无 CR、以 LF 结尾）。真实 MySQL 全套的结果沿用见本条最后一项。
- **变异核对**（临时改测试源码、跑完按字节还原并核对 SHA-256；只运行 `test_feature_list.py`）：m1——把倒序判别 `suffix < previous_number` 改成恒假，只有 `test_module_suffix_descending_is_reported` 失败；m2——把模块切换时的基准重置整段删去（跨模块沿用上一条），`test_module_suffix_equal_numbers_and_module_restart_are_allowed` 与真实清单检查 `test_real_feature_list_passes_all_checks` 两项失败；m3——把 `STATUSES` 退回旧四元组，`test_status_whitelist_covers_documented_values` 失败，且在变异生效期间于进程内加载变异模块构造含「已完成」「阻塞」的清单，两条白名单问题如数报出（真实清单当前没有这两个状态，此负例补上机器证据）。三次变异后均按字节还原，`test_feature_list.py` 的 SHA-256 均回到 8251d076239c72ebc595d51b1833d08bc0b8a9044816dcfcc336112b54421fa6，还原后定向 15 项复跑通过。第一轮独立审核后补两组基准维护变异：模块切换遇非法首行不重置基准时，BOOK-01 被拿去与上一模块的 MEM-05 比较而误报倒序，由「新模块首行编号形态非法」子样例抓住；同模块内跳过非法行时清空基准时，SYS-02 的真实倒序漏报，由「同模块内非法行之后的倒序仍报出」子样例抓住。第二轮独立审核后再补三组：参与比较的判定改成只看以数字结尾时，DEMO_09 使 SYS-02 误报「编号后缀 2 小于同模块前一条可比较记录（ID DEMO_09）的编号 9」，由「编号形态非法但以数字结尾」子样例抓住；模块遍不再跳过列数不对的行时，DEMO-09 短行误报倒序、模块格错位的 13 列宽行使后续合法行误报模块不连续，由「列数不对」与「列数不对且模块格错位」两个子样例抓住；模块重复报出后 continue、不更新模块状态时，再次出现块内的下一条会员记录 DEMO-04 被级联误报，由模块不连续用例的第三条记录抓住。各轮变异后均按字节还原，`test_feature_list.py` 当前内容的 SHA-256 为 2e58536d5890e6eb94ceaea633c4e1882144c13b410745f49268d5a0236edc7a，还原后定向 15 项复跑通过。
- **逐格机械核对**（脚本对照 HEAD 基线与工作树的 `docs/feature-list.csv`）：两版各 224 行（含表头）、每行 12 列、ID 集合一致（223 条无增删）；UI-02 行在基线第 8 行、工作树第 4 行，两处行内容逐格一致，工作树中前一行是 SYS-02；把两版各自的 UI-02 行删掉后序列逐格完全一致（其余 222 条记录的内容与相对顺序都没变）；全部 53 个模块块连续、块内编号后缀非降；两版都有 UTF-8 BOM、无 CR、以 LF 结尾。核对脚本与日志保存在本地工作目录，不进入交付树。
- **最终头的核对与结果沿用**（并入开发分支头 `ba85852c`、合并提交 `22252557` 之后）：`tests/README.md` 的两处登记移出本次提交范围（见开发日志同日条目）后，最终头相对开发分支只改 `docs/feature-list.csv`（只移动 UI-02 一行）、三份开发记录与 `tests/contracts/test_feature_list.py`；合并提交相对开发分支只增加记录条目，开发分支已有的行一行不少（相对第一父缺少的 13 行与 29 行都是开发分支后来改写措辞的旧行，开发分支里同样没有）。本地检查（Windows 宿主、项目虚拟环境、不连数据库）：定向 `python -B -X utf8 -m pytest tests/contracts/test_feature_list.py -q -p no:cacheprovider` 15 项通过；`python -B -X utf8 -m pytest tests/contracts -q -p no:cacheprovider` 33 项通过；`python -B -X utf8 -m unittest discover -s tests/contracts -p "test_*.py"` 24 项 OK；完整入口 `python -B -X utf8 -m src.cmd.test unit` 2826 项通过、325 项按入口 deselect、74.42 秒（补记后复跑，计数相同；补记前一次 77.56 秒）。真实 MySQL 全套按后端测试说明的条文沿用：最终头相对被测提交 `04c6b1a4`（专用测试环境全套 3076 项通过、2 小时 11 分）后端导入闭包 158 个模块逐模块相同，白名单目录（`frontend`、`docs`、`src/web`、`tests/api`、`tests/unit`、`tests/contracts`）之外无差异，两条命令退出码均为 0。
- **并入开发分支头 `ca0cf73a` 之后的核对**（合并提交 `82ff1c7e`，父 `9a546cf7` 与 `ca0cf73a`；销售前端一批先合并，三份开发记录冲突）：以开发分支的版本为底，放回只在本分支出现的条目（设计决策 2 条、开发日志 2 条、测试笔记 2 条），同标题条目保留开发分支的版本（两侧只差条目末尾的空行）。合并提交相对开发分支只增加记录条目（非空行：设计决策 12、开发日志 11、测试笔记 12），开发分支已有的行一行不少；相对并入前的分支头没有缺少的行，标题没有重复。功能清单相对开发分支仍只把 UI-02 一行移到 SYS-02 之后（224 行、每行 12 列、带 UTF-8 BOM、不含 CR、111786 字节）。本地检查（Windows 宿主、项目虚拟环境、不连数据库）在合并头上运行：定向 15 项通过；`python -B -X utf8 -m pytest tests/contracts -q -p no:cacheprovider` 33 项通过；`python -B -X utf8 -m unittest discover -s tests/contracts -p "test_*.py"` 24 项 OK；完整入口 `python -B -X utf8 -m src.cmd.test unit` 2826 项通过、325 项按入口 deselect、76.82 秒。合并头相对被测提交 `04c6b1a4` 后端导入闭包 158 个模块逐模块相同，白名单目录之外无差异，两条命令退出码均为 0，数据库全套按条文沿用。

### [2026-12-11] 部署单元：统一路径前缀、回环端口与容器引导测试的本地验证（deploy/compose）
- **环境**：Windows 11 的 Git Bash，独立工作树（分支 `deploy/compose`，已并入开发分支头 `399730fe`），用主检出的虚拟环境解释器在工作树根目录运行；Windows 宿主不直接运行 Docker（Docker、MySQL 与 Compose 在同机 VM 上执行），这一轮不跑 Playwright、不启动 5173、不连接 MySQL；前端全量测试、两次构建与 Python 全量单元串行执行。
- **定向引导测试**：`python -B -X utf8 -m pytest tests/unit/test_deploy_bootstrap.py -q -p no:cacheprovider` 21 项通过（新增文件，只测现有 `deploy/bootstrap.py`，全程替身：等待数据库的成功、重试两次第三次成功且 sleep 间隔 2 秒、达到尝试上限退出码 1；空库判断的表与视图统计口径；子命令零退出正常返回、非零退出码透传为 `SystemExit`；演示密码缺失、过短、非法字符、超长均退出且错误输出不回显输入，6 位与 32 位边界返回；演示数据已存在跳过且不读密码，不存在时以同一密码构造四字段输入并输出实际计数；主流程空库 init、非空 check、演示数据开关、init/check/ensure 任一步失败时 `close_engine` 仍调用一次）。
- **全量单元**：`python -B -X utf8 -m src.cmd.test unit` 2622 项通过、315 项未选、201 条警告（并入基线的 2601 项加新增 21 项引导用例）。
- **前端全量**：`npm test`（`frontend/` 内）42 个测试文件 705 项通过，含新增 2 项：`BASE_URL=/gym/` 时空 API 地址回退到 `/gym/api`（`vi.stubEnv('BASE_URL', ...)` 对 `import.meta.env.BASE_URL` 生效，用例后 `vi.unstubAllEnvs()`）；不传 history 时默认路由 base 跟随构建 `BASE_URL`（解析 `/login` 得 `/gym/login`，不做真实导航）。
- **两种构建**：默认 `npm run build` 通过，`dist/index.html` 的资源引用全部为 `/assets/...` 且不含 `/gym/`；`VITE_BASE=/gym/ npm run build` 通过，脚本与样式引用全部带 `/gym/` 前缀、不存在 `src="/assets/` 或 `href="/assets/`（两种均用 Python 脚本断言核对）。
- **静态核对（不启动容器）**：`compose.yml` 含 `api:`、`web:` 服务、`VITE_BASE: ${WEB_BASE:-/}` 构建参数与回环端口 `"${SITE_BIND:-127.0.0.1}:${SITE_PORT:-30022}:8080"`，不含 external `GATEWAY_NETWORK` 与旧服务名/旧上游（`backend-logs` 卷名按设计保留）；`frontend/Caddyfile` 上游为 `api:8000`；`.env.example` 的 `WEB_BASE=/`、`SITE_BIND=127.0.0.1`、`SITE_PORT=30022` 与 compose 默认一致。`docker compose config` 的真实校验在 PR 部署演练工作流与目标服务器上执行。
- **未执行项**：本条目提交时未执行 Docker 构建与启动、真实 compose 演练、VM 部署与经网关 `/gym/` 的端到端验证；后续生产复测见 2026-12-12 条目。专用测试环境（真实 MySQL）未在本条目中运行，本轮不改 `deploy/bootstrap.py`、`src/` 与 `sql/`，依赖 MySQL 的测试所用模块闭包未变。

### [2026-12-11] 排课单元第一轮独立审计后的修正与全量验证
- **环境**：Windows 11，独立工作树（分支 `feat/web-scheduling`）；修正后在最终头 `4444bd86` 上做全量验证。
- **修正**：`f1c3393e`——课次详情页去掉管理员分支与对应用例（两条结束课次用例改用教练身份）、「去列表查看」的既有用例补两个查询键的失效断言、删四处未使用的导入与变量（源码一处、用例三处）。`4444bd86`——6 处用例标题与说明改成与断言一致（不放宽也不新增断言），其中替身路由测试的 `test_complete_is_idempotent_and_returns_current_view` 改名 `test_complete_forwards_each_call_and_returns_current_view` 并补说明（幂等由 Service 的状态复核保证，用例只断言路由每次调用都转发并返回当前视图）；设计系统用例行高断言去掉对三条长名称行的排除（三列在表格形态下不折行后长名称行与其余行同为 48px）并补面板横向滚动三项断言，1440 与 1024 宽实测面板都超宽、两档都断言。
- **验证**：工作树根目录 `pytest tests/contracts` 12 项通过；`pytest tests/api` 150 项通过（1 个 warning，httpx 弃用提示，既有）。`frontend/` 下 `npx vitest run` 全量 31 个文件 478 项通过（修正前 479 项；按文件只有 `session-detail-page-actions.test.ts` 从 18 变 17，其余四个排课文件不变：`admin-schedule-page.test.ts` 41、`scheduling-api.test.ts` 10、`session-cancel-dialog.test.ts` 17、`session-complete-dialog.test.ts` 20，五个文件合计 105）；`frontend/` 下 `npm run build` 通过。开发服务器运行时 `frontend/` 下 `PLAYWRIGHT_CHANNEL=msedge npx playwright test --workers=1` 全量 99 项通过、0 失败（约 2.8 分钟；按文件：`design-system.spec.ts` 47、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`scheduling.spec.ts` 6、`shell.spec.ts` 7）。修正过程中本单元相关浏览器用例带过滤词运行（`scheduling.spec.ts`、`schedule.spec.ts`、`design-system.spec.ts` 三个文件 `-g "排课|课表|课次"` 选中 30 项，`schedule.spec.ts` 里标题不含这些词的三条另用 `-g "日期筛选写入地址栏|教练筛选"` 补跑 3 项），全部通过。
- **遗留问题**：真实后端联调待执行；并入前面的分支之后在全量上再跑一遍。

### [2026-12-12] 统计接入收款与教练链头：合并核对与本地验证
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/equipment-measurement-statistics-final`），用主检出的虚拟环境解释器在工作树根目录运行；本机没有 MySQL，集成用例只收集、未运行。
- **合并提交**：`244b36ed`，两个父提交是本分支原头 `ff89494d` 与并入对象 `04c6b1a4`（收款回读分支的最终头，父 `671de4aa`，已包含教练请求编号分支的最终头 `d150b186` 与开发分支的销售路由单元；合并基 `824e1bd4`）。实际冲突是三份开发记录；后端合同与测试说明由 git 自动合并。三份记录以并入一侧的整份记录为底，放回统计分支新增与改过的条目（本分支相对合并基新增：开发日志 6 条、设计决策 2 条、测试笔记 6 条，改过正文的 0 条）。
- **合并核对**：先克隆独立检出演练合并，再到本工作树用同一消息重放，两边合并树一致；核对脚本对两个父提交各自重放，不符 0 条，两侧条目先后都是合并结果的子序列，合并结果里没有重复标题；`git diff --check` 相对两个父提交无输出，相对两个父提交有变化的 66 个文件里行尾不是 LF 的 0 个，相对 `04c6b1a4` 的新增行里不该出现的词语命中 0 个。相对 `04c6b1a4` 的差异共 10 个文件、745 行新增（在合并头 `244b36ed` 上量得，其后新增的提交会使这个数字变大），全部是统计域内容（统计模型与服务、示例及其说明、12 条单元用例、合同 14.3、测试说明与三份开发记录）；功能清单不在差异中（无格子差异）。统计的模型、服务、示例与单元用例四个文件相对 `ff89494d` 无变化，`ff89494d` 一侧带入的其他差异只有收款链的后端合同与测试说明更新；对方的原始提交 `b2487295` 仍是合并头的祖先。
- **本地结果**（合并头 `244b36ed` 上，克隆演练检出与真实工作树各跑一遍，数字相同）：`python -B -X utf8 -m pytest tests/unit/test_equipment_measurement_statistics.py -q -p no:cacheprovider` 12 项通过；`python -B -X utf8 -m examples.statistics_demo` 退出码 0，输出 17 行，去回车后与上一轮存下的期望输出逐字节相同；`python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；`python -B -X utf8 -m pytest tests/contracts tests/api -q -p no:cacheprovider` 453 项通过（1 条警告）；`python -B -X utf8 -m pytest tests/integration --collect-only -q -p no:cacheprovider` 收集 325 条（本机无 MySQL，只收集、未运行）；`python -B -X utf8 -m src.cmd.test unit` 2763 项通过、325 项按入口 deselect（MySQL 标记）、201 条警告。
- **全套结果的沿用核对**：被测提交 `461787db` 到本头，白名单目录之外有 35 个文件差异；依赖 MySQL 的测试与命令行入口的导入闭包从 156 个模块变为 158 个：只在被测的 0，只在本头的 2 个（`tests.integration.test_coach_request`、`tests.integration.test_waitlist`），内容不同的 25 个。闭包不同，`461787db` 的专用测试环境全套结果不能沿用到本头；最终链头在专用测试环境（真实 MySQL）上另跑全套，由后续统一安排，本条不预写结果。

### [2026-12-11] 合同补百分比舍入口径与两条边界用例的验证
- **单元**：`python -B -X utf8 -m pytest tests/unit/test_equipment_measurement_statistics.py -q -p no:cacheprovider` 12 项通过（新增 2 条：`test_equipment_statistics_rejects_duplicate_maintenance_ids` 输入两条相同编号的维修记录、夹具其余字段合法，断言抛 `InvalidInputError`；`test_equipment_statistics_rounds_non_divisible_percentage` 三台器械中两台报废，断言 `retired_rate_pct == Decimal("66.67")`）。
- **非整除用例的选择**：审核建议的示例是 1/3=33.33，它在四舍五入与直接舍去两种模式下结果相同，区分不了舍入方式；本条有意改用 2/3（66.666…% 四舍五入到 66.67），把实现的舍入模式改成舍去时会得到 66.66、用例必须失败，变异核对证实了这一点。
- **示例、合同与全量**：`python -B -X utf8 -m examples.statistics_demo` 退出码 0，输出 17 行、去回车后与期望逐字一致；`python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；`python -B -X utf8 -m pytest tests/contracts tests/api -q -p no:cacheprovider` 332 项通过（1 条警告）；`python -B -X utf8 -m pytest tests/integration --collect-only -q -p no:cacheprovider` 收集 315 条（本机无 MySQL，只收集、未运行）；`python -B -X utf8 -m src.cmd.test unit` 2613 项通过、315 项未选中（MySQL 标记）、201 条警告。
- **变异核对**（在提交一回填之后的头上导出的快照副本里做，真实工作树的生产代码未动；两组变异各自按字节还原，还原后服务文件的 sha256 与基线一致）：
  - 把 `_rate` 的舍入模式从 `ROUND_HALF_UP` 改为 `ROUND_DOWN`（import 与使用处两处）：`test_equipment_statistics_rounds_non_divisible_percentage` 失败（断言 66.67 对 66.66），其余 11 项通过（1 failed / 11 passed）。
  - 去掉 `_maintenance_records` 里的维修重复编号检查（条件与 raise 两行）：`test_equipment_statistics_rejects_duplicate_maintenance_ids` 失败，失败原因是未抛 `InvalidInputError`（`DID NOT RAISE`，不是夹具错误），其余 11 项通过（1 failed / 11 passed）。
  - 还原后快照内重跑统计单测 12 项通过，demo 输出与期望逐字一致。

### [2026-12-11] 统计分支并入当前开发分支：合并核对与本地验证
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/equipment-measurement-statistics-final`），用主检出的虚拟环境解释器在工作树根目录运行；本机没有 MySQL，集成用例只收集、未运行。
- **合并提交**：`894f33b3` 并入开发分支的 `824e1bd4`（合并基 `1d48acf4`）。实际冲突只有开发日志与测试笔记；设计决策由 git 自动合并。三份开发记录以并入一侧的整份记录为底，放回统计分支新增与修改的条目。
- **合并核对**：在克隆里重现合并并对照真实合并树：两个父提交各自的重写结果与期望逐行相同（不符 0 条），克隆树与真实合并树只有冲突文件的对象号不同、内容一致；两侧的条目先后各是合并结果的子序列，合并结果里没有重复标题。`git diff --check` 相对 `824e1bd4` 无输出；相对两个父提交有变化的 70 个文件里行尾不是 LF 的 0 个；新增行里不该出现的词语命中 0 个。相对 `824e1bd4` 的差异共 10 个文件、694 行新增，功能清单不在差异中（无格子差异）。
- **本地结果**（`894f33b3` 上）：`python -B -X utf8 -m pytest tests/unit/test_equipment_measurement_statistics.py -q -p no:cacheprovider` 10 项通过；`python -B -X utf8 -m examples.statistics_demo` 退出码 0，输出 17 行、去回车后与期望逐字一致；`python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；`python -B -X utf8 -m pytest tests/contracts tests/api -q -p no:cacheprovider` 332 项通过（1 条警告）；`python -B -X utf8 -m pytest tests/integration --collect-only -q -p no:cacheprovider` 收集 315 条；`python -B -X utf8 -m src.cmd.test unit` 2611 项通过、315 项未选中（MySQL 标记）、201 条警告。
- **全套结果的沿用核对**：被测提交 `461787db` 到当前头，依赖 MySQL 的测试与命令行入口的导入闭包从 156 个模块变为 157 个：只在当前头的 1 个（`tests.integration.test_waitlist`），内容不同的 14 个（候补等并入单元的改动）。闭包不同，`461787db` 的专用测试环境全套结果不能沿用到当前头；最终链头在专用测试环境（真实 MySQL）上另跑全套，本条不预写结果。

### [2026-12-11] 器械统计结果补报废百分比之后的验证
- **单元**：`python -B -X utf8 -m pytest tests/unit/test_equipment_measurement_statistics.py -q -p no:cacheprovider` 10 项通过（断言补在原有两条用例里，用例数不变）。
- **示例**：`python -B -X utf8 -m examples.statistics_demo` 正常运行，器械统计里「已报废」一行是 `已报废：1（25.00%）`。
- **变异核对**（在用完即弃的快照副本里把报废百分比的分子换成可用数量）：`test_equipment_statistics_counts_status_locations_and_repairs` 失败，其余 9 项通过。
- **合同与接口**：`python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；`python -B -X utf8 -m pytest tests/contracts tests/api -q -p no:cacheprovider` 284 项通过（1 条警告）；三份开发记录的格式检查无输出、退出码 0。

### [2026-12-11] 统计函数分支并入开发分支：合并核对、本地结果与全套结果
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/equipment-measurement-statistics-final`），用主检出的虚拟环境解释器在工作树根目录运行；本机没有 MySQL，全套在专用测试环境（真实 MySQL）上运行。
- **合并提交**：`461787db` 并入开发分支的 `1d48acf4`，合并基 `87e63ef1`。冲突只有设计决策与开发日志；测试笔记由 git 自动合并后按同一条规则重写（本分支新增的 2 条按日期插回，内容不变）。三份开发记录以开发分支的整份记录为底，放回本分支新增的条目（开发日志 2 条、设计决策 1 条、测试笔记 2 条）。合并提交 `461787db` 相对开发分支 `1d48acf4` 的三份记录只有新增行（开发日志 13 行、设计决策 8 行、测试笔记 16 行）。
- **合并核对**：按标题逐条对照合并结果与两个父提交。条目数（合并基 / 本分支 / 开发分支 / 合并结果，`grep -c '^### \[20'`）：开发日志 69 / 71 / 199 / 201，设计决策 60 / 61 / 129 / 130，测试笔记 56 / 58 / 198 / 200。两边同标题而原文不同的条目共 11 条（开发日志 4、设计决策 3、测试笔记 4；其中 6 条只差条目末尾的换行，5 条是本分支文件里沿用合并基旧写法的旧条目），合并结果里全部与开发分支的版本逐字相同。源码、示例、单元用例、合同与两份说明文件由 git 自动合并，没有手工改动。
- **本地结果**（`461787db` 上）：`python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；`python -B -X utf8 -m pytest tests/contracts tests/api -q -p no:cacheprovider` 284 项通过（1 条警告）；`python -B -X utf8 -m pytest tests/integration --collect-only -q -p no:cacheprovider` 收集 292 条；`python -B -X utf8 -m pytest tests/unit/test_equipment_measurement_statistics.py -q -p no:cacheprovider` 10 项通过；`python -B -X utf8 -m examples.statistics_demo` 退出码 0，输出 17 行；`python -B -X utf8 -m src.cmd.test unit` 2329 项通过、292 项未选中（MySQL 标记）、201 条警告。
- **专用测试环境结果**（真实 MySQL；命令在服务器检出被测提交后的仓库根目录执行）：被测提交 `461787db` 的全套 `python -B -X utf8 -m src.cmd.test all --config config.test.json`（`PYTEST_ADDOPTS` 未设置，没有筛选参数）收集 2621 条，2620 passed、1 failed、201 warnings（1311.23 秒）；没有 error。唯一失败的是 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`，是 `AGENTS.md`「测试环境」写明的已知基线项（周期任务回调占位）；这条分支没有改动周期任务与命令行入口，不是本分支引入的，其余全部通过。服务器报告文件名 `20261210-163723-stat37-full-461787d-461787d.log`。
- **结果的沿用**：本条所在的提交只改 `docs/` 下的文档；被测提交 `461787db` 之后没有改任何 Python 文件与测试，合同与接口测试在改后的内容上重跑，结果同上（9 项、284 项通过）；依赖 MySQL 的测试与命令行入口所用到的模块（闭包 156 个）与被测提交逐字相同，上面的全套结果沿用。

### [2026-12-11] 收款回读修正两次并入：合并核对、本地验证与带入清单勘误
- **环境**：本地是 Windows 11，独立工作树（分支 `fix/payment-create-readback`），用主检出的虚拟环境解释器在工作树根目录运行；本机没有 MySQL，专用测试环境上的全套未在这两个头上运行。
- **第一次并入的核对与本地验证**（合并提交 `91a0c990`，父 `85ee2add` 与开发分支头 `824e1bd4`，合并基 `ca7f4965`）：冲突是三份开发记录，以并入一侧的整份记录为底放回本分支条目；合并核对脚本重放两个父提交的合并，不符 0 条。本地四项：`python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；`python -B -X utf8 -m pytest tests/contracts tests/api -q -p no:cacheprovider` 332 项通过；`python -B -X utf8 -m pytest tests/integration --collect-only -q -p no:cacheprovider` 收集 317 条；`python -B -X utf8 -m src.cmd.test unit` 2603 项通过、317 项按入口 deselect。合并结果相对 `824e1bd4` 只有本单元 14 文件 +200/-21，功能清单只有 CARD-02、CARD-08、PKG-04 三格开发备注变化。该头上对旧被测 `4fb3846e` 做沿用核对：白名单目录外 19 个文件有差异，测试闭包 156 对 157 个模块（1 个只在当前头、14 个内容不同）——旧的全套与子集结果不能冒充当前头的结果。
- **第二次并入的核对与本地验证**（合并头 `671de4aa`，父 `91a0c990` 与教练请求编号分支的最终头 `d150b186`，该头的第二父是开发分支 `c1fb5984`；合并基 `824e1bd4`）：先克隆独立检出演练合并，再到本工作树用同一消息重放，两边合并树一致；合并核对（两侧条目先后是合并结果的子序列、相对并入一侧的删除行数与本分支相对合并基一致、对两个父提交 `git diff --check`、行尾 LF、公开内容用语与逐格对照功能清单）全过，不符 0 条；真实合并的冲突两个文件——开发日志与测试笔记，设计决策、后端合同与功能清单由 git 自动合并。本地四项在演练检出与真实工作树各跑一遍，数字相同：合同 unittest 9 项通过；`pytest tests/contracts tests/api -q -p no:cacheprovider` 453 项通过；集成 `--collect-only` 收集 325 条；`src.cmd.test unit` 2751 项通过、325 项按入口 deselect。合并结果相对 `d150b186` 仍只有本单元 14 文件 +200/-21、功能清单同三格。最终头对旧被测 `4fb3846e` 的沿用核对：白名单目录外 27 个文件有差异，闭包 156 对 158 个模块（2 个新增、20 个内容不同），旧全套不能沿用；最终链头的专用测试环境全套待重跑，本条不预写其结果。
- **独立审核**：第一轮 0 阻塞、0 应修，建议已处理；第二轮换人 0 阻塞、0 应修、1 建议，建议即开发日志同日条目的带入清单勘误。第二轮在只读快照上定向复跑 153 项通过；两组变异（回读改回联表会员、售卡与售课包调用点把会员姓名改传空串）各自只让守护目标缺陷的用例失败，结束按字节还原并核对 SHA-256，复跑 78 项通过。

### [2026-12-11] 收款回读修正并入门禁入场后的开发分支：合并核对、最终头的全套结果与变异核对
- **环境**：本地是 Windows 11，独立工作树（分支 `fix/payment-create-readback`），用主检出的虚拟环境解释器在工作树根目录运行；本机没有 MySQL，全套、集成子集与变异核对在专用测试环境（真实 MySQL）上运行。
- **合并核对**（合并提交 `4fb3846e`，并入开发分支的 `1d48acf4`）：冲突两个文件——设计决策与开发日志；测试笔记由 git 自动合并，条目位置按规则重排。三份记录都以并入一侧的整份记录为底，放回本分支新增的条目（每份各 1 条，本分支改过正文的 0 条），合并结果相对并入一侧只有新增行（设计决策 9 行、开发日志 7 行、测试笔记 6 行，不含本条）。合同与功能清单由 git 自动合并，结果与并入一侧加上本分支改动后的内容逐项相同。
- **功能清单的口径更正**：CARD-02、CARD-08、PKG-04 三行备注里销售集成用例的条数按当前文件改准——`tests/integration/test_sales.py` 现有 19 条，其中 4 条属订单读入口；销售健身房卡 9 条、销售私教课包 5 条、期限卡接续 2 条。开发分支上这三格自 `f2f75b45`（订单归属修正加了一条读入口用例）起少记一条，本分支新增卡与课包各一条，合计按 19 条、读入口 4 条写；12-09 及之前的旧条目不回头改。
- **本地结果**（合并提交上）：`python -B -X utf8 -m pytest tests/unit/db/test_payment_repo.py tests/unit/db/test_report_repo.py tests/unit/db/test_report_service.py tests/unit/test_sales_service.py tests/unit/test_sales_logic.py -q -p no:cacheprovider` 153 项通过；`python -B -X utf8 -m pytest tests/contracts tests/api -q -p no:cacheprovider` 284 项通过（1 条警告）；`python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；`python -B -X utf8 -m pytest tests/integration/test_sales.py tests/integration/test_payment_query.py tests/integration/test_reports.py --collect-only -q -p no:cacheprovider` 收集 28 条；`python -B -X utf8 -m src.cmd.test unit` 2321 项通过、294 项未选中（MySQL 标记）。
- **专用测试环境结果**（真实 MySQL；命令在服务器检出被测提交后的仓库根目录执行）：被测提交 `4fb3846e`。集成子集：`PYTEST_ADDOPTS="tests/integration/test_sales.py tests/integration/test_payment_query.py tests/integration/test_reports.py -q -p no:cacheprovider" python -B -X utf8 -m src.cmd.test mysql --config config.test.json`，28 项通过（101.44 秒；报告文件名 `20261210-141156-payfix-sub-4fb3846-4fb3846-subset.log`）。全套：`python -B -X utf8 -m src.cmd.test all --config config.test.json`（`PYTEST_ADDOPTS` 未设置，没有筛选参数）收集 2615 条，1 failed、2614 passed、201 warnings，1075.76 秒；唯一失败是并入时 `AGENTS.md`「测试环境」写明的已知基线项 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`（命令行入口的周期任务回调占位），不是本分支引入的（报告文件名 `20261210-135200-payfix-full-4fb3846-4fb3846.log`）。
- **变异核对**（专用测试环境，各以被测提交为父的临时提交对象，不入分支；命令同集成子集）：(a) 把 `create` 的回读改回联表会员的普通读，2 failed、26 passed（100.14 秒），失败的是 `test_gym_card_sale_reads_member_committed_after_snapshot`、`test_lesson_package_sale_reads_member_committed_after_snapshot`（报告文件名 `20261210-141347-payfix-m1-0a14194-subset.log`）；(b) 售卡调用点给 `member_name` 传空串，4 failed、24 passed（97.14 秒），失败的是 `test_sell_gym_card_creates_single_order_item_payment_and_card`、`test_gym_card_sale_reads_member_committed_after_snapshot`、`test_same_request_id_replay_does_not_double_charge`、`test_get_sale_by_request_replays_committed_result`（报告文件名 `20261210-141535-payfix-m2a-8bf503e-subset.log`）；(c) 售课包调用点给 `member_name` 传空串，3 failed、25 passed（120.90 秒），失败的是 `test_lesson_package_sale_reads_member_committed_after_snapshot`、`test_gift_grants_and_cards_same_transaction`、`test_get_sale_by_request_replays_committed_result`（报告文件名 `20261210-141719-payfix-m2b-3652a4f-subset.log`）。
- **结果的沿用**：本条回填所在的提交只改 `docs/` 下的文档；被测提交之后没有改任何 Python 文件与测试，依赖 MySQL 的测试与命令行入口所用到的模块（闭包 156 个）与被测提交逐字相同，上面的结果沿用。

### [2026-12-11] 教练建档两条 1213 边界用例（非死锁错误与第二次死锁）的验证
- **用例**：`tests/unit/test_course_logic.py` 的 `CoachRequestTest` 新增两条——一条让服务替身抛错误码 1214 的 `OperationalError`（锁等待超时，不是死锁），断言抛 `StorageError("保存教练档案失败")`、异常的 `__cause__` 是这个 `OperationalError`、只开一个会话和一个事务、服务只被调用一次（替身预置的教练视图不被消费）、事务的 request_id 就是本编号、不记日志；另一条让替身连续抛两次 1213，断言第二次死锁不再换事务重试、转成 `StorageError`，恰好两个会话、两个事务、两次服务调用，两个事务的 request_id 都是本编号，两个会话都关闭，不记日志。
- **结果**：`python -X utf8 -m pytest tests/unit/test_course_logic.py -q -p no:cacheprovider` 28 项通过（此前 26）；五个定向单元文件逐文件为 `test_coach_service.py` 34、`test_course_logic.py` 28、`test_course_catalog_cli.py` 31、`test_course_session_cli.py` 11、`test_menu_operations.py` 17，合计 121 项通过（此前 119）；契约 `tests/contracts/test_backend_contracts.py`（unittest）9 项、`pytest tests/contracts tests/api` 66 项通过；集成 `pytest tests/integration --collect-only -q` 收集 204 项（与改前一致，本轮未改集成）；全量 `python -X utf8 -m src.cmd.test unit` 1563 项通过、204 项按入口 deselect。
- **变异核对**（临时改源码、跑完按字节还原并核对 SHA-256；只运行 `test_course_logic.py`）：m1——把 `_create_coach_once` 的 1213 判别改成「任意 OperationalError 都重试一次」，只有新用例 `test_non_deadlock_operational_error_raises_without_retry` 失败于 `StorageError not raised`（替身被重试、消费了预置的教练视图），其余 27 项通过；m2——把一次性开关改成计数 2（允许两次重试，有限变异），只有新用例 `test_second_deadlock_1213_raises_storage_error` 失败于 `StorageError not raised`（替身第三次返回视图、正常返回），其余 27 项通过，无挂起。两次变异后按字节还原，`src/logic/course_logic.py` 的 SHA-256 均回到 31c4ac5b75c60e32097c6a21f40d1be386477da0e16a2fa154640eeec90cd222。

### [2026-12-11] 教练请求编号补「非重复键的完整性错误」用例的验证
- **用例**：`tests/unit/test_course_logic.py` 的 `CoachRequestTest` 新增一条——服务替身抛错误码 1452 的 `IntegrityError`，断言抛 `StorageError("保存教练档案失败")`、异常的 `__cause__` 是这个 `IntegrityError`、只开一个会话和一个事务、服务只被调用一次（没有换事务重试）、不记日志。
- **结果**：`python -B -X utf8 -m pytest tests/unit/test_course_logic.py -q -p no:cacheprovider` 26 项通过（此前 25）；五个定向单元文件（`test_coach_service.py`、`test_course_logic.py`、`test_course_catalog_cli.py`、`test_course_session_cli.py`、`test_menu_operations.py`）合计 119 项通过（此前 118）；契约 `tests/contracts/test_backend_contracts.py` 9 项、`tests/contracts tests/api` 66 项通过；全量 `python -B -X utf8 -m src.cmd.test unit` 1561 项通过、204 项按入口 deselect。
- **变异核对**（临时改源码、跑完按字节还原并核对 SHA-256；只运行 `test_course_logic.py`）：把 `is_duplicate_key` 的判断取反，新用例与两条重复键用例（换事务回放、回放后仍冲突）共 3 项失败、其余 23 项通过；把非重复键分支改成原样上抛，只有新用例 1 项失败、其余 25 项通过。

### [2026-12-11] 产品管理分支的待核实缓存失效修正与两次并入：合并核对、用例补充与验证
- **环境**：Windows 11，独立工作树（分支 `feat/web-products`）；合同测试、后端替身路由测试、Vitest、生产构建与浏览器用例在本机运行，浏览器用例用模拟响应、不连数据库；前端命令在 `frontend/` 目录串行运行。
- **修正与用例补充**（`d32b6432` 与 `95a0f2a6`）：`d32b6432` 在创建结果未知进入待核实面板的分支里让本账号的产品查询过期（失效的键与创建成功后用的相同；建档页上没有在用的产品查询，失效只是把缓存标记为过期；列表页沿用应用默认的 30 秒保鲜期，挂载时重新读取）。`95a0f2a6` 补的用例：创建请求在途时确认离开（选「放弃」），请求随后以网络错误收场，断言本账号的产品查询被失效一次、地址栏停在列表页、没有跳转——这条路径此前没有用例守护，卸载标记只在创建成功与按编号核对一致的分支里读，以后有人在结果未知分支开头加「页面已卸载就返回」，其余用例都不会失败。同提交把上一条用例标题里断言没有覆盖的「回到列表会重新读取」改成「产品查询随即失效，选「放弃」后回到列表页」。
- **两次并入的合并核对**：`2dfda15f`（父 `d32b6432` 与 dev `d7167a84`）与 `856d896b`（父 `2dfda15f` 与候补分支头 `46d23262`）都对两个父提交各做差异复核，没有无法解释的删除、没有凭空多出的内容。三份开发记录以并入对象的版本为底、只加入本分支新增的条目；`856d896b` 相对候补头三份记录新增 45 / 54 / 56 行、删除 0，条目 148 / 241 / 232。功能清单相对候补头只有产品 8 行的第 7、9 列变化。候补分支带来的后端改动只新增一个异常类，产品路由的错误映射与错误体形状不变。
- **验证**（`856d896b`）：工作树根目录 `pytest tests/contracts -q -rs` 18 项通过；`pytest tests/api -q -rs` 359 项通过（本分支新增 45 条，全在 `tests/api/test_products.py`）；`frontend/` 下 `npx vitest run` 全量 48 个文件 788 项通过；`npm run build` 通过；`PLAYWRIGHT_CHANNEL=msedge npx playwright test --workers=1`（Edge 通道）197 项通过、0 失败。
- **验证**（`95a0f2a6`，只改建档页单元测试）：该文件 28 项通过（原 27 项）；全量 `npx vitest run` 48 个文件 789 项通过；产品六个单元测试文件合计 86 项（`products-api` 13、`product-validation` 5、`product-list-page` 9、`product-create-page` 28、`product-detail-page` 13、`product-edit-page` 18）。合同与替身路由测试在本条所在的文档提交上重跑，数字见本条所在提交的提交消息。
- **沿用专用测试环境结果的两条核对**（被测提交 `81e854e4`，对 `856d896b`）：依赖 MySQL 的测试与命令行入口所用到的模块闭包（157 个）与被测提交逐字相同；`frontend/`、`docs/`、`src/web/`、`tests/api/`、`tests/unit/`、`tests/contracts/` 之外没有差异（退出码 0）。全套结果：收集 2907 条、2907 通过、0 失败（测试基线已恢复全量通过）。
- **遗留问题**：真实联调待执行；服务端在客户端超时之后才落库时回到列表的重读可能早于落库（见开发日志同日条目）。

### [2026-12-11] 销售路由分支两次并入的合并核对与全套结果的沿用（SALE-01～04）
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/web-sales`）；合同测试与替身路由测试在本机用主检出的虚拟环境解释器在工作树根目录运行（替身 Logic，不连数据库）；本机没有 MySQL，全套只在专用测试环境（真实 MySQL）上运行。浏览器用例与全量单元测试在产品管理分支的最终头 `856d896b` 上全量重跑（该头与本分支的 `frontend/` 逐字节相同，数字沿用那次运行：浏览器用例 197 通过 0 失败，全量单元测试 48 个文件 788 项）。
- **合并核对**：并入开发分支的合并提交 `e6972464`（父提交 `46549257` 与 `d7167a84`，合并基 `e716da6d`）冲突文件 1 个；再并入产品管理分支的头 `856d896b` 的合并提交 `0485651c`（父提交 `e6972464` 与 `856d896b`，合并基 `d7167a84`）冲突文件 5 个。后端合同 17.2 的状态句在 `e6972464` 由 git 自动合并（非冲突、非误报：逐字符只有 4 处插入、两侧内容都保留）；真正冲突且经字符核对的是 `0485651c` 的后端合同，即上列 5 个冲突文件之一。三份开发记录以并入对象的版本为底、只加入本分支新增的条目；两次合并的 `git diff --check` 均无输出，白名单目录之外没有差异。
- **两条沿用命令的核对**（对被测提交 `81e854e4`，最终头 `0485651c`）：命令行入口与依赖 MySQL 的测试的导入闭包两边各 157 个模块、逐个相同（只在被测 0、只在头 0、内容不同 0）；排除 `frontend/`、`docs/`、`src/web/`、`tests/api/`、`tests/unit/`、`tests/contracts/` 之后没有差异（退出码 0）。功能清单与并入对象逐格相同（逐格对照 0 格变化）。
- **本地结果**（合并提交 `e6972464` 上）：`python -B -X utf8 -m pytest tests/contracts -q -p no:cacheprovider` 18 项通过；`python -B -X utf8 -m pytest tests/api -q -rs -p no:cacheprovider` 389 项通过。最终头 `0485651c` 上：合同 18 项、替身路由 435 项通过。
- **专用测试环境结果的沿用**：这一轮不重跑全套，沿用被测提交 `81e854e4` 的结果（真实 MySQL，收集 2907 条、2907 通过、0 失败；沿用依据见上面两条核对）。
- **遗留问题**：真实接口联调待执行；请求编号格式不合法的替身文案与结果未知用例的消息断言在本批测试补充里处理。

### [2026-12-11] 候补分支并入开发分支的查询参数声明守卫勘误：合并核对与全套结果的沿用（WAI-01～05、NOTIFY-04、JOB-01、JOB-02）
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/waitlist`），用主检出的虚拟环境解释器在工作树根目录运行；本机没有 MySQL，全套只在专用测试环境（真实 MySQL）上运行，这一轮没有重跑。
- **合并提交**：`07b2dc01` 并入开发分支的 `d7167a84`（查询参数声明守卫的勘误合入之后的头，PR #77），合并基 `e716da6d`，带入 8 个文件（`docs/` 下 6 个，`tests/contracts/` 与 `tests/api/` 各 1 个；新增 379 行、删除 46 行）。冲突 4 个文件。`docs/architecture.md` 以并入一侧的整份文件为底，放回本分支改写的状态表两行（「候补、通知与课程推荐」「周期任务」），并入一侧改的开头状态段末句与另外两行不变。三份开发记录以并入一侧的整份记录为底，放回本分支新增的条目：开发日志、设计决策、测试笔记分别 7、4、6 条，本分支改过正文的条目 0 条。
- **合并核对**：按标题逐条对照合并结果与两个父提交。条目数（合并基 / 本分支 / 开发分支 / 合并结果，`grep -c '^### \[20'`）：开发日志 218 / 225 / 225 / 232，设计决策 136 / 140 / 137 / 141，测试笔记 215 / 221 / 217 / 223。合并结果里没有重复标题，两个父提交的条目先后各是合并结果的子序列。两边同标题而正文不同的条目 6 条，都在测试笔记，都是本分支一侧与合并基相同、并入一侧改过的，取并入一侧的正文。相对并入一侧，三份记录只有新增行（设计决策 28 行、开发日志 45 行、测试笔记 55 行）。功能清单与并入前本分支的版本相同（并入没有带来功能清单的改动）。其余 4 个文件（`docs/README.md`、`docs/architecture/backend.md` 与两份测试文件）是 git 自动合并的结果，没有手工改动。
- **本地结果**（合并提交 `07b2dc01` 上）：`python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；`python -B -X utf8 -m pytest tests/contracts tests/api -q -p no:cacheprovider` 332 项通过（1 条警告；并入前本分支是 323 项，并入的勘误带来 9 项：`tests/contracts/test_web_query_declaration.py` 从 3 项到 6 项，`tests/api/test_query_constraints.py` 新增 6 项）；`python -B -X utf8 -m pytest tests/integration --collect-only -q -p no:cacheprovider` 收集 315 条；全量单元 `python -B -X utf8 -m src.cmd.test unit` 2601 项通过（收集 2916 条，315 项未选、201 条警告；这条命令运行单元、接口与合同用例，并入前是 2592 项，多出的 9 项就是上面两份测试文件带来的）。
- **专用测试环境结果的沿用**：这一轮不重跑全套，沿用被测提交 `81e854e4` 的结果（真实 MySQL；命令、数字与报告文件名见上一条「候补分支并入开发分支的站内通知页面」）。依据：合并提交相对被测提交 `81e854e4` 只在 `docs/`、`tests/contracts/`、`tests/api/` 之下有差异，白名单目录之外没有差异；两份测试文件不依赖 MySQL，由上面的本地结果覆盖；依赖 MySQL 的测试与命令行入口所用到的模块（闭包 157 个）与被测提交逐字相同。本条回填所在的提交只改 `docs/` 下的开发记录，最终头上这两条仍然成立，上面的全套结果沿用。

### [2026-12-11] 候补分支并入开发分支的站内通知页面：合并核对与最终头的全套结果（WAI-01～05、NOTIFY-04、JOB-01、JOB-02）
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/waitlist`），用主检出的虚拟环境解释器在工作树根目录运行；本机没有 MySQL，全套在专用测试环境（真实 MySQL）上运行。
- **合并提交**：`81e854e4` 并入开发分支的 `e716da6d`（站内通知页面合入之后的头，PR #45），合并基 `ca7f4965`。冲突只有开发日志与测试笔记；设计决策由 git 自动合并。三份开发记录以并入一侧的整份记录为底，放回本分支新增与改过的条目：开发日志、设计决策、测试笔记分别放回 6、4、5 条，本分支改过正文的条目 0 条；合并提交相对并入前的头 `394ec87f` 带入 28 个文件（新增 2002 行、删除 22 行）。
- **并入前的说明提交 `394ec87f`**：根 README 周期任务的一句由「任务调用的领域方法仍为占位。」改成「两个任务调用的业务方法已实现：候补核对每 300 秒一轮，推荐刷新每 30 秒检查一次有没有新的刷新请求；完成情况见功能清单 `JOB-01`、`JOB-02`。」，依据是 `src/app.py` 里两个周期任务分别调用 `logic.reservations.reconcile_waitlists` 与 `logic.recommendations.refresh_snapshot`，两个方法的正文不再抛 `NotImplementedError`；功能清单 ENG-01 开发备注的末句由「业务方法仍为占位」改成「候补核对与推荐刷新的业务方法已实现」，JOB-01 的状态由「开发中」改成「待验收」。
- **功能清单**：相对并入的开发分支头逐格对照，有差异的 12 行都是本分支自己的条目——ENG-01、COURSE-03、BOOK-01、BOOK-02 的开发备注，WAI-01～WAI-05、NOTIFY-04、JOB-01、JOB-02 的状态与开发备注（状态都是「待验收」）；行数 224、列数 12 与 UTF-8 BOM 都没有变。
- **本地结果**（合并提交 `81e854e4` 上）：`python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；`python -B -X utf8 -m pytest tests/contracts tests/api -q -p no:cacheprovider` 323 项通过（1 条警告，其中 22 项是并入带来的站内通知接口用例）；`python -B -X utf8 -m pytest tests/integration --collect-only -q -p no:cacheprovider` 收集 315 条；全量单元 `python -B -X utf8 -m src.cmd.test unit` 2592 项通过（315 项未选、201 条警告）。
- **专用测试环境结果**（真实 MySQL；被测提交 `81e854e4`）：`python -B -X utf8 -m src.cmd.test all --config config.test.json`（`PYTEST_ADDOPTS` 未设置，没有筛选参数）收集 2907 条，2907 条通过（0 失败、0 error），201 条警告，1391.81 秒；报告文件名 `20261210-213405-waitlist-full-81e854e-81e854e.log`。开发分支上作为已知项失败的 `test_mysql_cli_reaches_login_and_exits` 在这个提交上通过（周期任务的回调已实现）。
- **重跑全套的依据**：上一次的全套结果是被测提交 `9e8162d4` 的。并入之前这个头相对它在白名单目录之外只多出根 `README.md`（第 144 行周期任务的一句，见上面的说明提交），根 README 不在允许沿用结果的目录（`frontend/`、`docs/`、`src/web/`、`tests/api/`、`tests/unit/`、`tests/contracts/`）之内，沿用条件不成立，所以在最终头上重跑全套。
- **结果的沿用**：本条回填所在的提交只改 `docs/` 下的开发记录；最终头上依赖 MySQL 的测试与命令行入口的导入闭包与被测提交 `81e854e4` 逐字相同（157 个模块），白名单目录之外没有差异，上面的全套结果沿用。

### [2026-12-11] 候补分支并入开发分支：合并核对与最终头的全套结果（WAI-01～05、JOB-02）
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/waitlist`），用主检出的虚拟环境解释器在工作树根目录运行；本机没有 MySQL，全套与集成子集在专用测试环境（真实 MySQL）上运行。
- **合并提交**：`06a313f8` 并入开发分支的 `1d48acf4`，合并基 `8fc1e29d`。冲突只有开发日志；设计决策与测试笔记由 git 自动合并（没有报冲突），合并提交里相对自动合并的结果重排了条目；连同随后的 `9e0609c6`，三份记录与按同一条规则重写的内容逐字相同。三份开发记录以开发分支的整份记录为底，放回本分支新增的条目（每份各 4 条，本分支改过正文的 0 条）；两边同标题而正文不同的条目（设计决策 1 条、测试笔记 1 条）都是开发分支改过的，取开发分支的正文。到 `9e8162d4` 为止，相对开发分支三份记录只有新增行（设计决策 28 行、开发日志 27 行、测试笔记 32 行）。
- **合并核对**：按标题逐条对照合并结果与两个父提交。条目数（合并基 / 本分支 / 开发分支 / 合并结果，`grep -c '^### \[20'`）：开发日志 175 / 179 / 199 / 203，设计决策 123 / 127 / 129 / 133，测试笔记 173 / 177 / 198 / 202。合并结果里没有重复标题，开发分支的条目先后是合并结果的子序列，本分支新增的条目按日期插回。合并时 2026-12-10 的三条候补条目的先后与本分支文件不一致（本分支的第一条被排在了末位），随后的 `9e0609c6` 把它们按本分支原有先后排列（开发日志、测试笔记各移动 7 行，行内容不变）。合同与功能清单由 git 自动合并，没有手工改动。
- **本地结果**（`1d7b0c2a` 上；其后的 `9e8162d4` 只改 `tests/README.md` 的一行）：`python -B -X utf8 -m pytest tests/unit/test_reservation_logic.py tests/unit/test_reservation_logic_waitlist.py tests/unit/test_booking_service.py tests/unit/test_waitlist_service.py tests/unit/db/test_waitlist_repo.py tests/unit/test_booking_cli.py tests/unit/test_menu_operations.py -q -p no:cacheprovider` 418 项通过；`python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；`python -B -X utf8 -m pytest tests/contracts tests/api -q -p no:cacheprovider` 285 项通过（1 条警告）；`python -B -X utf8 -m pytest tests/integration/test_waitlist.py tests/integration/test_course_cancellation.py tests/integration/test_bookings.py tests/integration/test_gym_entries.py --collect-only -q -p no:cacheprovider` 收集 65 条；`python -B -X utf8 -m src.cmd.test unit` 2554 项通过、315 项未选中（MySQL 标记）。
- **专用测试环境结果**（真实 MySQL；命令在服务器检出被测提交后的仓库根目录执行）：
  - 基线用例单条运行（被测提交 `06a313f8`，并入开发分支之后）：`mysql` 模式只选 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits` 一个节点，1 项通过（8.69 秒；报告文件名 `20261210-135138-wl-cli-06a313f8-06a313f-subset.log`）。
  - 被测提交 `254d54c1` 的全套：`python -B -X utf8 -m src.cmd.test all --config config.test.json`（`PYTEST_ADDOPTS` 未设置，没有筛选参数）收集 2869 条，2865 通过、4 errors、201 条警告（1451.47 秒）；没有 failed，基线用例通过（报告文件名 `20261210-142843-waitlist-full-254d54c-254d54c.log`）。4 个 error 都在 `tests/integration/test_gym_entries.py` 的准备阶段，报 `TypeError: WaitlistService.__init__() missing 1 required keyword-only argument: 'timezone_name'`，出错的是 `test_cancel_booking_committed_first_rejects_booking_entry`、`test_entry_committed_first_blocks_booking_cancellation`、`test_cancel_session_committed_first_rejects_booking_entry`、`test_entry_kept_when_session_cancelled_after_entry`。原因：本分支把候补服务的构造改成必须传入时区，分支原有的调用点都同步了；门禁入场分支的集成用例按开发分支当时的写法 `WaitlistService(auth)` 装配预约用例层，这处写法是 2026-12-10 并入门禁入场分支的头 `8fc1e29d`（合并提交 `50792712`）时带进这个文件的，那次并入之后这个文件没有在真实 MySQL 上运行过（只在真实 MySQL 上单条运行过 `tests/integration/test_cli.py` 的基线用例），这次全套是它并入之后的第一次运行；本机没有 MySQL，`--collect-only` 不执行准备阶段的代码，并入后的本地核对没有发现。
  - 修正提交 `1d7b0c2a` 把这一行改成与同一处预约、通知服务一致的写法 `WaitlistService(auth, timezone_name=ZONE)`。修正后先只跑这个文件：`PYTEST_ADDOPTS="tests/integration/test_gym_entries.py -q -p no:cacheprovider" python -B -X utf8 -m src.cmd.test mysql --config config.test.json`，15 项通过（76.63 秒；报告文件名 `20261210-150429-waitlist-entry-1d7b0c2-1d7b0c2-subset.log`）；再在 `1d7b0c2a` 上重跑全套（命令同上）收集 2869 条，2869 通过、201 条警告（1457.84 秒；报告文件名 `20261210-150648-waitlist-full-1d7b0c2-1d7b0c2.log`）。
  - 之后的 `9e8162d4` 只把 `tests/README.md`「常见失败」里的「出现基线以外的失败时」改成「出现失败时」（基线句删掉之后，原句找不到所指的基线）。沿用结果要求依赖 MySQL 的测试与命令行入口的导入闭包与被测提交逐字相同，且 `frontend/`、`docs/`、`src/web/`、`tests/api/`、`tests/unit/`、`tests/contracts/` 之外没有差异；`tests/README.md` 不在其中，沿用不成立，所以在 `9e8162d4` 上重跑全套（命令同上）：收集 2869 条，2869 通过、201 条警告（1438.62 秒；报告文件名 `20261210-160158-waitlist-full-9e8162d-9e8162d.log`）。
- **基线说明与持续集成配置**：`b296954e` 删掉 `AGENTS.md`「测试环境」与 `tests/README.md` 里「当前基线：`test_mysql_cli_reaches_login_and_exits` 因周期任务回调占位而失败，视为已知项，其余全部通过即满足；占位交付后恢复全量通过要求」一句（`tests/README.md` 里的同一句到「其余全部通过即满足」为止，「视为已知项」之后是分号）；`254d54c1` 删掉 `.github/workflows/ci.yml` 头注释里对这项占位失败的说明和运行步骤里为它设的容忍分支，恢复为测试命令失败即失败。依据是上面的全套结果：这条用例在 `254d54c1`、`1d7b0c2a` 与 `9e8162d4` 上都通过。
- **结果的沿用**：本条回填所在的提交只改 `docs/` 下的文档；被测提交 `9e8162d4` 之后没有改任何 Python 文件与测试，依赖 MySQL 的测试与命令行入口所用到的模块（闭包 157 个）与被测提交逐字相同，上面的结果沿用。
- **补记（其后并入开发分支的会员档案页面）**：合并提交 `1dc154ed` 并入开发分支的 `ca7f4965`（会员档案的浏览器页面合入之后的头，PR #46），合并基 `1d48acf4`。冲突是开发日志、设计决策与 `tests/api/test_members.py` 的 import 行。三份开发记录以并入一侧的整份记录为底，放回本分支新增的条目（开发日志、设计决策、测试笔记分别 6、4、5 条）；两边同标题而正文不同的条目只有开发日志里「门禁入场评审意见的修正（CARD-11）」一条，本分支一侧只比合并基多末尾一个空行，取合并基的正文；合并结果里没有重复标题，并入一侧的条目先后是合并结果的子序列。import 行取两边新增名字的并集（`InvalidState` 与 `SessionNotFull`），两边的用例都保留。合并提交相对并入前的头 `1bbbcb15` 带入 17 个文件（新增 1468 行、删除 29 行）。结果的沿用：上面「结果的沿用」一段写的是回填当时的情况（被测提交 `9e8162d4` 之后只改过文档）。其后并入带进来的文件都在允许沿用结果的目录（`frontend/`、`docs/`、`src/web/`、`tests/api/`、`tests/unit/`、`tests/contracts/`）之内，从 `9e8162d4` 到 `1dc154ed` 共 19 个文件，依赖 MySQL 的测试与命令行入口所用到的模块（闭包 157 个）到 `1bbbcb15` 与 `1dc154ed` 都与被测提交逐字相同，被测提交 `9e8162d4` 的全套结果到 `1dc154ed` 为止沿用成立。再往后的 `394ec87f` 改了根 `README.md`，它不在允许沿用结果的目录之内，沿用不再成立，全套在被测提交 `81e854e4` 上重跑（见「候补分支并入开发分支的站内通知页面」一条）。合并提交 `1dc154ed` 的提交消息写了「合并核对与专用测试环境结果的沿用依据随后记入测试笔记」，这一段当时没有写，现在对着合并提交补记，提交不改写。

### [2026-12-11] 产品管理第三轮独立审计修正的验证

- **环境**：Windows 11，独立工作树（分支 `feat/web-products`）；合同测试、后端替身路由测试、Vitest、生产构建与浏览器用例在本机运行，浏览器用例用模拟响应、不连数据库；前端命令在 `frontend/` 目录串行运行。
- **修正提交的单元验证**（`a4bd93c1`、`f7f1cd64`）：建档页单元测试 26 项、修改页 18 项、详情页 13 项通过（修正前依次 22、13、10），六个产品单元测试文件合计 84 项。逐处去掉这次的改动做变异核对，共 14 处（放行全局跳转 1 处、修改页 7 处、建档页 2 处、详情页 4 处），每处至少让一条新用例失败，恢复后全部通过。
- **沿用专用测试环境结果的两条核对**（被测提交 `dd8a14f2`，对修正后的头 `f7f1cd64`）：命令行入口与依赖 MySQL 的测试的依赖闭包（156 个模块）与被测提交逐字相同；`frontend/`、`docs/`、`src/web/`、`tests/api/`、`tests/unit/`、`tests/contracts/` 之外没有差异。
- **验证**（`f7f1cd64`）：工作树根目录 `pytest tests/contracts -q -rs -p no:cacheprovider` 15 项通过；`pytest tests/api -q -rs -p no:cacheprovider` 352 项通过；`frontend/` 下 `npx vitest run` 全量 48 个文件 787 项通过；`npm run build` 通过；`PLAYWRIGHT_CHANNEL=msedge npx playwright test --workers=1`（Edge 通道，开发服务器运行在 5173 端口）197 项通过、0 失败，按文件与上一条相同（浏览器用例文件在两个修正提交里没有改动）。本条所在的提交只改文档与两处注释（浏览器用例文件一处、详情页组件一处），生产构建与详情页单元测试 13 项重跑通过，其余结果沿用 `f7f1cd64` 上的。
- **文档的更正**（本条所在的提交）：前端测试说明里列表页用例的说明与 `design-system.spec.ts` 里列表页用例的注释把分段写成「两级」，列表页只有一级类别分段（第二级只在建档页渲染），更正为「一级类别分段」；建档页的「两级分段切换」与实现一致，不改。前端合同第 8 节的浏览器测试计数此前停在提交 `e83b61f`（105 项），补上最终头的实测数字。详情页组件里换产品重置那段的注释有一个错字（「待核实面板」写成了别的词），一并更正，代码不变。
- **遗留问题**：真实联调待执行。

### [2026-12-11] 产品管理分支并入开发分支的头：合并核对、补记与全量验证

- **环境**：Windows 11，独立工作树（分支 `feat/web-products`）；合同测试、后端替身路由测试、Vitest、生产构建与浏览器用例在本机运行，浏览器用例用模拟响应、不连数据库；前端命令在 `frontend/` 目录串行运行。
- **并入开发分支的合并核对**（`d44e04f4`，父提交 `c39a1aa7` 与 dev `e716da6d`，合并基 `b3485267`）：冲突文件两个。前端合同第 8 节的测试计数段（合并后第 197 行，一万五千余字符）两侧各在段内改动：并入对象把通知单元的 Vitest 项数由 28 更正为 31、`notifications-page.test.ts` 的条数由 15 更正为 18，并在段末追加一句；本分支在段中插入产品管理单元测试一句，并在段末追加一句。两侧改动的位置不重叠，按字符级三方差分合成，结果相对本分支只多并入对象的 3 处、相对并入对象只多本分支的 2 处。前端测试说明里并入对象改了「通知相关用例」一行，本分支在它后面新增「产品管理相关用例」一行并改了「浏览器测试覆盖」一行，是相邻的行，结果三处都在。合并提交与 git 自动合并的结果相比，前端合同冲突块里两侧各一行合成为一行，前端测试说明冲突块里本分支一侧的旧「通知相关用例」一行换成并入对象改过的版本，除此之外没有差异。三份开发记录相对并入对象只有新增行（设计决策 21 行、开发日志 36 行、测试笔记 38 行），条目数 140 / 224 / 221；功能清单相对并入对象只有 8 个产品条目不同（FE-CARD-01/05/06/07、FE-PKG-01/02/03/07，各为状态与开发备注两格）。
- **补记叠放到通知分支头 `b3485267` 的合并**（`c39a1aa7`，父提交 `19298a40` 与 `b3485267`，合并基 `9ab7ec89`）：此前没有补记。并入对象是通知分支叠放到会员归档分支最终头 `8c0d426f` 之后的头，同时带入 dev 的门禁入场登记，相对合并基 24 个文件不同。冲突文件两个：前端合同第 8 节的测试计数段（两侧各在段内追加与更正，文字都保留）与开发日志（按开发记录的合并规则重写）；三份开发记录以并入对象的版本为底、只加入本分支新增的条目。`c39a1aa7` 上工作树根目录 `pytest tests/contracts` 15 项通过、`pytest tests/api` 352 项通过；`frontend/` 下全量 `npx vitest run` 48 个文件 772 项通过、`npm run build` 通过；全量浏览器测试 197 项通过、0 失败。
- **沿用专用测试环境结果的两条核对**（被测提交 `dd8a14f2`，对合并提交 `d44e04f4`）：命令行入口与依赖 MySQL 的测试的依赖闭包（156 个模块）与被测提交逐字相同；`frontend/`、`docs/`、`src/web/`、`tests/api/`、`tests/unit/`、`tests/contracts/` 之外没有差异。
- **验证**（合并提交 `d44e04f4`）：工作树根目录 `pytest tests/contracts -q -rs -p no:cacheprovider` 15 项通过；`pytest tests/api -q -rs -p no:cacheprovider` 352 项通过（并入对象 `e716da6d` 上 307 项，加 `test_products.py` 45 项）；`frontend/` 下 `npx vitest run` 全量 48 个文件 775 项通过（并入对象上 42 个文件 703 项）；`npm run build` 通过；`PLAYWRIGHT_CHANNEL=msedge npx playwright test --workers=1`（Edge 通道，开发服务器运行在 5173 端口）197 项通过、0 失败（按文件：设计系统 62、器械 43、账号 16、产品管理 14、课表 10、建档 9、修改资料 9、通知页 9、外壳 7、会员归档 6、会员详情 6、会员列表 6）。`git diff --check` 没有输出。
- **前端合同的两处补记**（本条所在的提交）：第 7 节详情页段「不一致退出面板显示当前状态，等待用户再次操作」补成「不一致退出面板显示当前状态并给警示说明上次变更没有确认生效，等待用户再次操作」，与实现一致（实现里启停核对不一致时显示这条警示）；第 8 节段末并入开发分支时两侧各追加的一句按时间先后调回，产品管理 12-09 的一句排在通知分支 12-11 的一句之前，两句的文字不变。本条所在的提交只改文档，代码与测试逐字相同。

### [2026-12-11] 销售路由分支并入开发分支之后：合并核对、付款视图字段的修正与验证

- **环境**：Windows 11，独立工作树（分支 `feat/web-sales`）；合同测试与后端替身路由测试在本机运行，替身路由测试用替身实现、不连数据库。这个工作树没有安装前端依赖，前端三项没有在这里重跑，沿用的依据见下。
- **合并核对**（合并提交 `2014ac28`，并入开发分支的头 `e716da6d`，分叉点 `1d349cd7`）：冲突文件 5 个，是三份开发记录、后端合同与 Web 应用的装配文件。三份开发记录相对并入对象只新增行，依次新增 10、14、16 行、删除 0 行，条目数依次 138、221、218；功能清单与并入对象逐字节相同，逐格对照变化 0 格。后端合同冲突的那一句（第 17 节的路由接入状态）两侧各追加的内容都保留，合并结果相对并入对象只多本单元自己的内容（路由清单里的销售办理与订单查询路由、路由表、允许角色与可见性的说明）；Web 应用的装配文件相对并入对象只多两行（销售路由的导入与注册）。
- **并入之后暴露的问题**：`pytest tests/api` 307 项通过、76 项报错，报错都是 `PaymentView.__init__() missing 2 required keyword-only arguments: 'member_name' and 'operator_name'`。原因是开发分支的提交 `e0881d1d`（收款视图带会员姓名与操作者显示名称）给付款视图加了两个必填字段，本分支替身用例里构造付款视图的三处没有带。文本合并没有冲突，问题要跑替身路由测试才看得出来。
- **修正**（提交 `cd2d31bd`）：`tests/api/test_sales.py` 的 `gym_card_result`、`lesson_package_result`、`detail_view` 三个替身函数里各补一行 `member_name=…, operator_name=…,`。Web 层销售路由的响应模型不带这两个字段，生产代码与合同不变。
- **验证**（头 `cd2d31bd`）：工作树根目录 `pytest tests/contracts -q -rs -p no:cacheprovider` 15 项通过；`pytest tests/api -q -rs -p no:cacheprovider` 383 项通过。
- **沿用专用测试环境结果的两条核对**（被测提交 `dd8a14f2`，对头 `cd2d31bd`）：命令行入口与依赖 MySQL 的测试的依赖闭包（156 个模块）与被测提交逐字相同；`frontend/`、`docs/`、`src/web/`、`tests/api/`、`tests/unit/`、`tests/contracts/` 之外没有差异。
- **前端三项沿用的依据**：本单元不改前端目录。并入对象 `e716da6d` 的树与通知单元的最终头 `3ec74ea2` 相同，`git diff --quiet 3ec74ea2 cd2d31bd -- frontend` 退出 0，所以全量单元测试（42 个文件 703 项）、生产构建与浏览器用例沿用通知单元在同日测试笔记条目里记录的结果。
- **遗留问题**：真实接口联调待执行。

### [2026-12-11] 通知单元自动审计三条意见修正后的验证

- **修正内容**（提交 `13a511f2`）：
  - 单条「标为已读」结果未知时显示的行内警告，在这条通知后来显示为已读时清掉；列表重取后仍是未读则保留，可以再点。单条通知组件新增对已读时间的监听。
  - 顶部的操作提示只在切换页签、翻页、改每页条数三个操作里清掉；页码越界自动回到第 1 页（例如在未读页签的第 2 页做全部已读，当前页变空）时保留，上一轮操作的结果不会一闪而过。
  - 两条「全部已读」浏览器用例在点开确认框之前先等顶栏未读数探测请求的应答落地（新增辅助函数 `waitUnreadProbe`），确认框正文里的条数不再间歇缺失。
- **补的单元用例与变异核对**（`notifications-page.test.ts` 15 → 18 项，每次变异后单跑这个文件）：
  - 「单条已读结果未知的行内警告在该条显示为已读后清掉；重取后仍是未读则保留」：注释掉新增的监听后失败（1 failed | 17 passed）。
  - 「页码越界自动回到第 1 页时保留上一轮操作的提示」：把原先随列表变化清提示的监听加回来后失败（1 failed | 17 passed）。
  - 「翻页与改每页条数清掉上一轮操作的提示」与既有的「全部已读结果未知显示警告并刷新列表；切换页签清掉上一轮提示」：分别删掉翻页、改每页条数、切换页签三处的清除后失败（每次 1 failed | 17 passed）。
- **本机验证**（Windows 11，独立工作树，解释器为项目虚拟环境，前端命令在 `frontend/` 目录串行运行，浏览器用 Edge 通道、`--workers=1`）：头 `13a511f2` 上工作树根目录 `pytest tests/contracts` 15 项通过、`pytest tests/api` 307 项通过；`frontend/` 下通知域三个单元测试文件 31 项通过（6、7、18），全量 `npx vitest run` 42 个文件 703 项通过，类型检查与 `npm run build` 通过；浏览器用例 `notifications.spec.ts` 9 项连续两次通过；重跑的四个文件（`notifications.spec.ts`、`design-system.spec.ts`、`member-archive.spec.ts`、`member-detail.spec.ts`）合计 80 项通过（1.8 分钟），其中到达通知页的是前两个（`design-system.spec.ts` 里有通知页布局与通知页对比度两条核对项），后两个是顺带重跑。修正只改了通知页的两个组件与它们的用例，其余七个浏览器用例文件（100 项）到达的页面代码没有变化。
- **补记与更正此前的两条记录**：
  - 补记：修正前的最终头 `b3485267` 上全量浏览器测试 180 项通过（4.3 分钟；按文件：`accounts.spec.ts` 16、`design-system.spec.ts` 59、`equipment.spec.ts` 43、`member-archive.spec.ts` 6、`member-create.spec.ts` 9、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`notifications.spec.ts` 9、`schedule.spec.ts` 10、`shell.spec.ts` 7）。上一条写全量结果来自 `0c86739d` 是当时的事实，这次是在 `b3485267` 上重跑了全量。
  - 更正：上一条在 `9f5ad627` 上重跑了 `member-archive.spec.ts` 与 `member-detail.spec.ts`，其中「会员详情页对应的浏览器用例就是这次重跑的两个文件」不准确：`design-system.spec.ts` 里还有会员详情页的两条核对项（详情页管理员态、待核实态窄屏），那次重跑没有包含它们；本条的 80 项包含这两条。
- **合并核对**：专用测试环境结果沿用入场修正头 `dd8a14f2` 的全套结果（全套收集 2610 项、2609 项通过，唯一失败是已知基线项 `test_mysql_cli_reaches_login_and_exits`）。命令行入口与依赖 MySQL 的后端源码相对被测提交没有变化，依赖闭包逐模块相同（156 个模块）；被测提交到本头在 `frontend/`、`docs/`、`src/web/`、`tests/api`、`tests/unit`、`tests/contracts` 之外没有差异。功能清单相对 `b3485267` 没有变化。
- **遗留问题**：真实接口联调待执行。

### [2026-12-11] 通知分支三次叠放到会员归档分支新头之后的合并核对与验证

- **合并核对**（三次合并提交各按两个父提交做差异核对，差异只有预期的冲突消解，没有无法解释的删除；三份开发记录都与按两个父提交重算的结果逐字节相同，相对并入对象只有新增行：设计决策 11 行、开发日志 50 行、测试笔记 53 行）：
  - `9f5ad627`（父提交 `2e9e009e` 与 `badca789`，合并基 `2a2669a8`）：冲突文件只有开发日志与测试笔记。
  - `b9d5b779`（父提交 `9f5ad627` 与 `6568b419`，合并基 `badca789`）：冲突文件是前端合同第 8 节的测试计数段（并入对象补上归档用例修正后的数量，本分支在段末追加通知分支的数字）与前端测试说明的用例登记（并入对象在会员归档一句末尾登记新增的两条用例，本分支在其后新增通知用例一段），合并结果与按三个版本独立重算的结果相同。
  - `e1fb1cec`（父提交 `b9d5b779` 与 `8c0d426f`，合并基 `6568b419`）：没有冲突文件，相对 `b9d5b779` 只变了测试笔记里并入对象改过的那一行。
  - 三次合并后功能清单相对并入对象都只有 FE-NOTIFY-01 / 02 / 03 三行的状态与开发备注两格不同（224 行 × 12 列）。
- **本机验证**（Windows 11，独立工作树，解释器为项目虚拟环境，前端命令在 `frontend/` 目录串行运行，浏览器用 Edge 通道、`--workers=1`）：
  - `9f5ad627`：工作树根目录 `pytest tests/contracts` 15 项通过、`pytest tests/api` 307 项通过；`frontend/` 下全量 `npx vitest run` 42 个文件 700 项通过、`npm run build` 通过；会员归档与会员详情两个浏览器用例文件 12 项通过（`member-archive.spec.ts` 6、`member-detail.spec.ts` 6，17.8 秒）。这次并入带进来的前端改动只有会员详情页与归档单元用例两个文件，浏览器只重跑这两个文件；全量浏览器测试 180 项通过（4.4 分钟）的结果来自 `0c86739d`，当时的前端与 `9f5ad627` 只差这两个文件，会员详情页对应的浏览器用例就是这次重跑的两个文件。
  - `b9d5b779`：合同测试 15 项、替身路由测试 307 项、`member-archive.test.ts` 单跑 23 项、生产构建通过。相对 `9f5ad627` 的前端差异只有会员详情页的三处注释、归档单元用例（已单跑）与前端测试说明，产品代码不变，全量单元测试与浏览器用例的结果沿用。
  - `e1fb1cec`：合同测试 15 项、替身路由测试 307 项通过；相对 `b9d5b779` 只多一行测试笔记，其余结果沿用。
- **专用测试环境结果沿用**：被测提交是入场修正头 `dd8a14f2`（全套收集 2610 项、2609 项通过，唯一失败是已知基线项 `test_mysql_cli_reaches_login_and_exits`；服务器报告文件名 `20261210-115836-entry-cr-full-dd8a14f.log`）。两条核对在本头上成立：命令行入口与依赖 MySQL 的后端源码相对被测提交没有变化，依赖闭包逐字相同（156 个模块）；被测提交到本头在 `frontend/`、`docs/`、`src/web/`、`tests/api`、`tests/unit`、`tests/contracts` 之外没有差异。本分支对后端的改动只在 `src/web/` 的 HTTP 适配与 `tests/api` 的替身路由测试，由本机的合同测试与替身路由测试覆盖；前端部分由上面的本机验证覆盖。
- **遗留问题**：真实接口联调待执行。

### [2026-12-11] 会员详情页四处修正后的验证

- **修正内容**（提交 `ec50db26`）：确认对话框绑定打开时的目标（状态已变或换人时关闭）；命令或核实读取发出前记下详情缓存的写入标记，请求在途期间缓存被写过时只失效、不覆盖；核实成功时清掉错误提示；320 宽下待核实提示条的按钮折行。设计与取舍见同日的开发日志与设计决策。
- **命令调用处的编号统一**（提交 `f2030325`）：确认对话框提交时，发起归档 / 恢复调用的那一处改成使用打开对话框时记下的会员编号，与结果归属判断用的是同一个。对话框可以提交的状态下它与页面当前会员相同，行为不变；这一处不再依赖「换人后关闭对话框的监听已经执行」。该头上 `member-archive.test.ts` 27 项通过，类型检查与 `npm run build` 通过；此后只有文档提交。
- **补的单元用例与变异核对**（`member-archive.test.ts` 23 → 27 项，每次变异后单跑这个文件，改回后与提交内容逐文件比对一致）：
  - 「确认对话框开着时详情刷新显示状态已变：对话框关闭不提交，重新点按钮按新状态确认」：注释掉状态已变就关对话框的监听后失败（1 failed | 26 passed）。
  - 「归档请求在途期间详情缓存被后台刷新写过：不用返回的档案覆盖，详情缓存失效后重取到最新档案」与「核实读取在途期间详情缓存被写过：同样只失效重取，不覆盖」：把写入标记的判断换成恒假后两条都失败（2 failed | 25 passed）；把命令发出前、核实读取发出前记标记的位置各自挪到请求返回之后，对应的那条失败（每次 1 failed | 26 passed）。
  - 「重新提交被明确拒绝后刷新核对：仍无法确认时错误提示保留，查到目标状态后换成成功提示」：删掉成功结论处清除错误提示的一行后失败（1 failed | 26 passed）。
- **补的浏览器用例与变异核对**（`member-archive.spec.ts` 6 → 7 项）：新增「mock：320 宽下待核实提示条的两个按钮各自不超出提示条，最小宽 120、高 44」，同一用例在 390 宽再量一遍，确认并排一行没有被改坏。实测：320 宽下提示条右边缘在 304，「刷新核对」与「重新归档」各宽 120、高 44，折成两行；390 宽下两枚按钮并排一行。注释掉新增的样式规则后失败（1 failed | 6 passed，「重新归档」右边缘 308 超出提示条右边缘 304）。
- **本机验证**（Windows 11，独立工作树，前端命令在 `frontend/` 目录串行运行，浏览器用 Edge 通道、`--workers=1`）：头 `b50b467c` 上（`ec50db26` 之后只有文档提交）全量 `npx vitest run` 39 个文件 676 项通过（开发分支 `ca7f4965` 上 672 项加本段 4 项），类型检查与 `npm run build` 通过；浏览器用例重跑到达会员详情页的两个文件与会员归档用例（`member-archive.spec.ts` 7、`design-system.spec.ts` 57、`member-detail.spec.ts` 6）合计 70 项通过（1.7 分钟）。修改资料页只把写入标记的两个函数改成从共用文件引用、行为不变，`member-edit.spec.ts` 没有重跑；其余浏览器用例文件到达的页面代码没有变化，沿用各自最近一次的结果。
- **专用测试环境结果的沿用**：本分支只改 `frontend/` 与 `docs/`，没有新增路由或替身用例，不需要新的全套结果。相对已取得全套结果的入场修正头 `dd8a14f2`（全套收集 2610 项、2609 项通过，唯一失败是已知基线项 `test_mysql_cli_reaches_login_and_exits`），命令行入口与依赖 MySQL 的后端源码的导入闭包逐模块相同（各 156 个模块）；排除 `frontend/`、`docs/`、`src/web`、`tests/api`、`tests/unit`、`tests/contracts` 后没有差异。
- **遗留问题**：会话失效后的归属判断在同一分支随后处理，落地后补用例；真实接口联调待执行。


### [2026-12-11] 会员归档分支自动审计第二轮修正后的验证

- **补充用例**：提交 `462f3318` 给 `member-archive.test.ts` 补一条「同一会员新一次命令的核实新发读取：不等同键在途的旧核实」：会员 A 第一次命令的自动核实挂起未返回，原地切到会员 B 再切回 A，发起第二次归档、结果未知，断言对 A 在第二次命令之后新发了一次读取，新读取查到目标状态后页面转成功，第一次核实始终没返回也不影响。提交 `35e0a82f` 补一条「待核实态下重新提交被明确拒绝（409）：待核实记录放回，缓存过期处理仍在」：点「重新归档」后命令被 409 拒绝，错误说明照常显示，待核实提示条与两个动作按钮仍在，放回的同时该会员的详情与列表缓存失效，带着它离开页面时详情缓存再次失效。另有一条现有用例的断言收紧：「结果未知且没有 recordId」一条里，核实调用的断言由「带任意第二参数」改成单参调用（直读后不带取消信号）。
- **变异核对**：临时还原核实直读、保留放回，第一条新用例失败于「第二次命令之后新发读取」的断言（对 A 的读取收到 3 次、期望 4 次）；临时还原放回、保留直读，第二条新用例失败于找不到待核实提示条；还原后该文件 23 项通过。
- **本机验证**：修正头 `35e0a82f` 上工作树根目录 `pytest tests/contracts` 15 项通过、`pytest tests/api` 285 项通过；`frontend/` 下全量 `npx vitest run` 39 个文件 672 项通过，全量浏览器测试 169 项通过 / 0 失败（4.3 分钟；`member-archive.spec.ts` 6 项、`member-detail.spec.ts` 6 项）。同一提交上 `npm run build` 的类型检查报新用例一处隐式 any（TS7006），其后的提交 `03ff0922` 只给这一处回调参数标上类型：在最终头上重跑合同测试 15 项、替身路由测试 285 项、全量 `npx vitest run` 39 个文件 672 项、`npm run build` 通过；浏览器用例文件与产品代码自 `35e0a82f` 起没有变化，沿用 169 项通过的结果。其后把重新提交被拒的样例由 409 改成 403（归档命令对同一目标幂等返回 200，真实可达的明确拒绝是 403 与 422），并给这条用例补上第三次及以后的读取：页面代码只改注释，其余用例文件与浏览器用例文件没有变化；单跑 `member-archive.test.ts` 23 项通过，`npm run build` 通过；临时去掉补上的读取，这条用例失败于「页面不出现会员资料刷新失败」的断言，还原后通过。全量单元测试、浏览器用例、合同与替身路由测试沿用上面的数字。
- **专用测试环境结果沿用**：两条沿用核对以入场修正头 `dd8a14f2` 的全套结果为被测结果（收集 2610 项、2609 项通过，唯一失败是已知基线项 `test_mysql_cli_reaches_login_and_exits`）：依赖闭包逐字相同（156 个模块）；被测提交到本头在 `frontend/`、`docs/`、`src/web/`、`tests/api/`、`tests/unit/`、`tests/contracts/` 之外没有差异。本分支对后端的改动只在 `src/web/` 的 HTTP 适配与 `tests/api/` 的替身路由测试，由本机的合同测试与替身路由测试覆盖。
- **已知局限**：重新提交之后新命令结果未知（由新记录接管待核实态）、404（重新拉详情）与被替换的重新提交迟到的明确拒绝不放回，三条结局没有单独的用例，已按代码逐行核对。
- **遗留问题**：真实接口联调待执行。

### [2026-12-11] 通知分支叠放到会员归档分支最终头之后的合并核对与验证

- **合并核对**：合并提交 `0c86739d`（父提交 `9ab7ec89` 与 `2a2669a8`，合并基 `22f93048`）。按两个父提交各做差异核对：差异只有预期的冲突消解，没有无法解释的删除；三份开发记录以并入对象的版本为底、只加入本分支新增的条目，与按两个父提交重算的结果逐字节相同，相对并入对象只有新增行（设计决策 11 行、开发日志 43 行、测试笔记 46 行）；后端合同、前端合同与功能清单由 git 自动合并，两侧的改动都完整保留。功能清单相对并入对象只有 FE-NOTIFY-01 / 02 / 03 三行的状态与开发备注两格不同（224 行 × 12 列）。
- **本机验证**（合并提交 `0c86739d`；Windows 11，独立工作树，解释器为项目虚拟环境，前端命令在 `frontend/` 目录串行运行，浏览器用 Edge 通道、`--workers=1`）：工作树根目录 `pytest tests/contracts` 15 项通过、`pytest tests/api` 307 项通过；`frontend/` 下全量 `npx vitest run` 42 个文件 698 项通过、`npm run build` 通过；全量浏览器测试 180 项通过、0 失败（4.4 分钟；按文件：设计系统 59、器械 43、账号 16、课表 10、建档 9、修改资料 9、通知 9、外壳 7、会员归档 6、会员详情 6、会员列表 6）。随并入对象带进来的是门禁入场登记与当日入场查询的后端实现及其测试、会员归档的页面与用例；本分支的页面代码、样式与用例在合并前后逐字节相同。
- **专用测试环境结果沿用**：被测提交是入场修正头 `dd8a14f2`（全套收集 2610 项、2609 项通过，唯一失败是已知基线项 `test_mysql_cli_reaches_login_and_exits`；服务器报告文件名 `20261210-115836-entry-cr-full-dd8a14f.log`）。两条核对在合并提交上成立：命令行入口与依赖 MySQL 的后端源码相对被测提交没有变化，依赖闭包逐字相同（156 个模块）；被测提交到本头在 `frontend/`、`docs/`、`src/web/`、`tests/api`、`tests/unit`、`tests/contracts` 之外没有差异。本分支对后端的改动只在 `src/web/` 的 HTTP 适配与 `tests/api` 的替身路由测试，由本机的合同测试与替身路由测试覆盖；前端部分由上面的本机验证覆盖。
- **遗留问题**：真实接口联调待执行。

### [2026-12-11] 会员归档分支追加用例与第二次并入开发分支的验证

- **补充用例**：提交 `9597ee75` 给 `member-archive.test.ts` 补两条用例：会员 A 的自动核实在途时切到会员 B 并发起 B 的归档，A 的旧核实随后以形状不符的响应返回（一条）或以异常结束（一条），B 仍停在「正在查询操作结果…」、两个动作按钮仍禁用，B 的核实返回后转成功。被替换核实的三个分支里，此前只有「仍是原状态」有用例守护。变异核对：临时去掉形状不符分支的归属判断，只有第一条新用例失败；临时去掉异常分支的归属判断，只有第二条新用例失败；还原后该文件 21 项通过。
- **本机验证**：追加修正头 `9597ee75` 上 `frontend/` 下全量 `npx vitest run` 第一次运行有一个工作进程启动失败（读取文件时出错），`application.test.ts` 没有运行，其余 38 个文件 665 项通过、退出码 1；原命令重跑一次 39 个文件 670 项全部通过，期间测试内容没有改动。`npm run build` 通过；全量浏览器测试沿用 `85af4f2d` 的 169 项通过、0 失败（之后只新增单元用例，产品代码与浏览器用例不变）。并入开发分支的头 `1d48acf4`（提交 `d2c859a6`）之后 `frontend/` 目录与 `9597ee75` 逐字节相同；在 `d2c859a6` 上工作树根目录 `pytest tests/contracts` 15 项通过、`pytest tests/api` 285 项通过，其后的提交只改文档。
- **专用测试环境结果沿用**：并入 `1d48acf4` 之后两条沿用核对改以入场修正头 `dd8a14f2` 为被测提交，沿用它的全套结果（收集 2610 项、2609 项通过，唯一失败是已知基线项 `test_mysql_cli_reaches_login_and_exits`；服务器报告文件名 `20261210-115836-entry-cr-full-dd8a14f.log`）：依赖闭包逐字相同（156 个模块）；被测提交到本头在 `frontend/`、`docs/`、`src/web/`、`tests/api/`、`tests/unit/`、`tests/contracts/` 之外没有差异。本分支对后端的改动只在 `src/web/` 的 HTTP 适配与 `tests/api/` 的替身路由测试，由本机的合同测试与替身路由测试覆盖；前端部分由上面的本机验证覆盖。
- **记录更正**：修正后的复核指出三处记录与修正前的代码或自动审计意见的条数不符，随本条提交更正：设计决策的背景句改为修正前的实际判断条件；「此后迟到的结果只把这两个缓存置为过期」改准为迟到的成功、结果未知与查到目标状态的核实（前端合同同一段同步）；开发日志的「原因」补上第五条意见（迟到的归档响应盖掉较新的会员数据）。
- **已知局限**：切换会员时缓存失效的先后依赖查询库监听器的触发顺序，当前查询库 5.104.5、Vue 3.5.44 下成立（由全量单元测试通过反推），升级查询库后需要重验；其余「命令已不拥有页面」的分支（迟到的进入待核实态、403 / 409 / 422、404、离开后再切回同一名会员）没有单独的用例，已逐行核对，行为正确。
- **遗留问题**：真实接口联调待执行。

### [2026-12-11] 门禁入场评审意见修正后的结果
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/gym-entry`），用主检出的虚拟环境解释器在工作树根目录运行；本机没有 MySQL，集成用例与全套在专用测试环境（真实 MySQL）上运行。
- **本地结果**（修正提交 `dd8a14f2` 与补期限卡用例的提交 `bd857b70`）：`python -B -X utf8 -m pytest tests/unit/test_access_service.py tests/unit/test_access_logic.py tests/unit/test_product_cli.py -q -p no:cacheprovider` 132 项通过（修正之前同一命令 127 项，新增 5 条用例）；`python -B -X utf8 -m pytest tests/contracts tests/api -q -p no:cacheprovider` 284 项通过；`python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；`python -B -X utf8 -m pytest tests/integration/test_gym_entries.py --collect-only -q -p no:cacheprovider` 收集 15 条。
- **集成用例的时钟**：入场服务的固定时钟由门店时间 10:00 挪到 08:00，早于取消时钟 08:30 与当天课次的开始时刻 09:00；15 条用例逐条读过，没有哪条依赖「入场发生在开课之后」，入场先提交的两条并发用例因此是课前入场。
- **专用测试环境结果**（真实 MySQL；命令在服务器检出被测提交后的仓库根目录执行）：被测提交 `dd8a14f2`。子集：`PYTEST_ADDOPTS="tests/integration/test_gym_entries.py -q -p no:cacheprovider" python -B -X utf8 -m src.cmd.test mysql --config config.test.json`，15 项通过（80.15 秒；报告文件名 `20261210-115706-entry-cr-sub-dd8a14f-subset.log`）。全套：`python -B -X utf8 -m src.cmd.test all --config config.test.json`（`PYTEST_ADDOPTS` 未设置，没有筛选参数）收集 2610 条，2609 passed、1 failed、201 warnings，1331.64 秒；唯一失败是 `AGENTS.md`「测试环境」写明的已知基线项 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`，不是本分支引入的；`tests/integration/test_gym_entries.py` 的 15 条在其中全部通过。服务器报告文件名 `20261210-115836-entry-cr-full-dd8a14f.log`。本条回填时的头相对被测提交只多了 `tests/unit/test_product_cli.py` 的一条用例与文档类改动（补期限卡分支的卡名转义用例、合同与开发记录），依赖 MySQL 的测试与命令行入口所用到的模块（156 个）与被测提交逐字相同，这份结果沿用。
- **变异核对**：(a) 专用测试环境上给登记的预约来源加上「课次必须已开课」的条件（以被测提交为父的临时提交对象，不入分支），只跑入场先提交的两条集成用例：`PYTEST_ADDOPTS="tests/integration/test_gym_entries.py::test_entry_committed_first_blocks_booking_cancellation tests/integration/test_gym_entries.py::test_entry_kept_when_session_cancelled_after_entry -q -p no:cacheprovider" python -B -X utf8 -m src.cmd.test mysql --config config.test.json`，2 failed，两条都抛 `BookingEntryNotEligible: 预约课次尚未开课`，15.63 秒；服务器报告文件名 `20261210-122622-entry-m3-2f0d0e0-subset.log`。(b) 本地快照里的变异，每次一组，做完按字节还原并核对 sha256：按请求核实改回「先判操作类型、再判操作者」时，`test_other_actor_other_operation_gets_not_found` 失败（服务用例文件 1 failed、49 passed）；「查询入场」次卡与期限卡两行各去掉一处转义时，对应的 `test_check_entry_escapes_control_characters_in_card_name` 与 `test_check_entry_escapes_control_characters_in_duration_card_name` 各自失败（产品命令行用例文件各 1 failed、64 passed，另一条仍通过）；锁定复核改回「先读取入场行、再核对」时，`test_locked_recheck_conflict_skips_winner_entry_lock` 失败（1 failed、49 passed）；预约来源改回「必须已开课」时，`test_booking_session_later_today_allowed` 失败（1 failed、49 passed）；把用例层的会话关闭断言改成恒真之后，再去掉提交未知路径上的会话关闭，用例层文件 17 项仍全部通过，恢复断言后 `test_outcome_unknown_carries_request_and_record_id` 失败（1 failed、16 passed）——这条断言是这个用例文件里唯一能抓住「提交未知时不关会话」的检查。
- **全量单元**：最终头上 `python -B -X utf8 -m src.cmd.test unit` 2319 项通过、292 项未选中（MySQL 标记）。

### [2026-12-11] 赠卡规则请求模型的合同一致性修正与全量验证
- **环境**：Windows 11，独立工作树（分支 `feat/web-gift-rules`）；在修正后的头 `ae2832f1` 上做全量验证。合同测试与替身路由测试在工作树根目录用项目虚拟环境运行，不连接数据库；前端命令在 `frontend/` 目录运行，单元与浏览器测试固定在 UTC+8。
- **修正**：`src/web/schemas.py` 删掉新定义的 `ProductStartPolicy` 与 `GiftRulePolicy`，五个字段改用合同数据类里已有的 `GymCardStartPolicy` 与 `GiftActivationPolicy`，取值不变。修正前 `pytest tests/contracts` 有 1 项失败（`test_public_fields_defaults_and_literals_match_design`，提示设计缺少 `ProductStartPolicy`）。
- **为什么之前没发现**：这项测试解析后端合同里的代码块，要求源码里每个顶层字面量类型别名都登记在某个代码块里。分支单独的头上只跑过替身路由测试，合同测试到并入开发分支的头（合并提交 `6baa259d`）之后才跑；两轮独立审计都没有覆盖到这个类型别名。此后合同测试在并入开发分支之后都会重跑一遍。
- **验证**（`ae2832f1`）：`pytest tests/contracts` 12 项通过；`pytest tests/api` 238 项通过。`frontend/` 下 `npx vitest run` 全量 43 个文件 589 项通过；`npm run build` 通过；`PLAYWRIGHT_CHANNEL=msedge npx playwright test --workers=1` 全量 139 项通过、0 失败（约 2.6 分钟；按文件：`accounts.spec.ts` 16、`design-system.spec.ts` 50、`gift-rules.spec.ts` 12、`member-create.spec.ts` 9、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`products.spec.ts` 14、`schedule.spec.ts` 10、`shell.spec.ts` 7）。相对 12-10 条目的数字（单元 574 项、浏览器 138 项）多出的部分来自并入开发分支带进来的其他单元的用例，本单元自己的用例数不变。本条所在的提交只改文档，代码与测试逐字相同。
- **遗留问题**：并入产品管理分支的后续提交之后再跑一遍全量；真实接口联调待执行。

### [2026-12-10] 赠卡规则详情页迟到结果追加修正的用例与变异核对
- **环境**：Windows 11，独立工作树（分支 `feat/web-gift-rules`），被测提交 `ed84583`。
- **处理**：详情页两处修正——启停成功的迟到结果先写回发起那条规则的详情缓存并失效规则查询；核对的不一致读数与核对成功后的面板关闭挪进编号守卫。详情页单元测试补两条挂起 Promise 的用例。变异核对：把两处修正分别临时改回原样，各运行一次详情页测试文件——改回启停那处时，新用例失败在「详情缓存等于放行的结果」断言（缓存仍是请求前的启用状态）；改回核对守卫那处时，新用例失败在「启停按钮仍禁用」断言（迟到的读数把新规则在途动作的按钮提前解禁）；恢复修正版后 12 项全通过。
- **验证**：在提交 `ed84583` 上：`frontend/` 目录 `npx vitest run tests/unit/gift-rule-detail-page.test.ts` 12 项通过（基线 10，新增 2）；全量 `npx vitest run` 43 个文件 574 项通过；`npm run build` 通过；工作树根目录 `pytest tests/api` 238 项通过；`npx playwright test`（Edge 通道）全量浏览器用例 138 项通过 / 0 失败（约 2.4 分钟），按文件 accounts 16、design-system 50、gift-rules 12、member-create 8、member-detail 6、member-edit 9、members-list 6、products 14、schedule 10、shell 7。

### [2026-12-10] 赠卡规则页面第一轮审计修正的分层验证
- **环境**：Windows 11，独立工作树（分支 `feat/web-gift-rules`），被测提交 `dda2c28`。
- **处理**：修正八处（产品目录查询键独立、两页自动核对读取失败、替换页图例双文案与刷新失败保表单、详情页编号重置与迟到结果、列表页越界回第 1 页、路由文档字符串、设计系统强断言）并新增 8 项守护用例。用例写法：目录键守护用例先在产品列表页的分页键下预置分页对象，再挂载使用 `useProductDirectory` 的组件，断言目录仍发出自己的请求、按两类产品视图建映射且不改写列表页键的缓存；查询 data 经 Vue 响应式代理包装，内容断言用 `toEqual` 不用 `toBe`；每页条数用例选 100 而不是 20（20 是默认值，写地址栏时被省略）；迟到结果用例用延迟 resolve 的详情查询扣住核对在途的窗口。
- **验证**：工作树根目录 `pytest tests/api` 238 项通过；`frontend/` 目录 `npx vitest run` 43 个文件 572 项通过；`npm run build` 通过；`npx playwright test`（Edge 通道）全量浏览器用例 138 项通过 / 0 失败（约 2.3 分钟），按文件 accounts 16、design-system 50、gift-rules 12、member-create 8、member-detail 6、member-edit 9、members-list 6、products 14、schedule 10、shell 7。赠卡表格 1024 宽改为断言面板内无横向溢出（`scrollWidth === clientWidth`）后直接通过，列宽未再调整。

### [2026-12-10] 赠卡规则页面的分层测试与首跑两处失败定位
- **环境**：Windows 11，独立工作树（分支 `feat/web-gift-rules`）。
- **分层**：替身路由测试 `pytest tests/api` 238 项通过（基线 207，本单元新增 31）；Vitest 六个文件（api / validation / list-page / create-page / detail-page / replace-page）41 项；生产构建 `npm run build`；全量浏览器测试 138 项通过 / 0 失败（其中 `gift-rules.spec.ts` 12 条、`design-system.spec.ts` 追加赠卡规则三页核对 3 条）。数字在 `f2eb0f9` 上取得（代码与测试自 `7abaa02` 起没有变化）。
- **发现与修复**：其一，浏览器首跑 1 项失败——设计系统核对断言赠卡表格面板在 1024 宽无横向溢出，而六列最小宽度合计 784px，超出 1024 视口扣除侧栏后的工作面；处理是把列宽收窄到合计 688px，并把断言改成与共享规则一致的正确不变量（页面级 `scrollWidth === clientWidth` 无横向滚动，超宽的表收在表格面板内横向滚动），不再断言面板恰好放下。其二，生产构建的类型检查报五处错误，页面实现提交时只跑了 Vitest 没跑构建（类型检查不在 Vitest 里）；其中数量帮助文案误把本地 computed 写成 `props.policyFixed`，运行时恒为 undefined、立即生效策略的提示一直显示普通文案，单元测试没断言这条文案所以没拦住，其余四处为纯类型收窄，运行时行为不变。
- **用例写法**：写操作结果未知的三条路径各设用例——创建 503 无编号停在未核对面板、「返回修改」后再提交收 409，断言全程创建请求恰两次且均为用户显式动作；替换 503 带回填编号时自动按该编号读取核对，进「新版本已建立」面板并可跳转该版本；停用 503 `verify` 自动按编号核对，详情 GET 的应答用请求计数跟随提交后的状态（第一次返回启用、之后返回停用）。替换页回填基线的详情拦截按路径编号区分旧版本与新版本，否则回填成新版本条款后，同值判定会认为没有改动而不发提交。

### [2026-12-10] 收款回读的单元用例与两会话集成用例
- **环境**：Windows 11，独立工作树（分支 `fix/payment-create-readback`，基于开发分支头 `c219a31f`），用主检出的虚拟环境解释器在工作树根目录运行；本机无 MySQL，集成用例只收集。
- **用例**：单元（内存 SQLite 夹具）——`test_payment_repo.py` 的 `add_payment` 助手把 `member_name` 传给 `create`，既有「写入返回的视图等于之后读到的视图」与三种操作者显示名称的断言保留；新增「为不存在会员行的编号（99）写入收款，`create()` 返回视图且 `member_name` 等于传入值，联表 `get(...)` 读不到」，模拟「会员行不在本事务读快照里」；新增「账号行不存在（编号 99，夹具不强制外键）时 `create()` 抛『保存后未能读取收款记录』且回滚后 `payments` 零行」。销售服务单元用例——替身记录收到的关键字参数，期限卡、次卡、课包三条销售路径各断言 `member_name` 等于被锁定会员的姓名；预查命中、锁定复核命中与课包回放三条回放用例各补一处「不写收款」断言。集成（`tests/integration/test_sales.py`）新增两条两会话用例（卡销售、课包销售）：甲会话先做一次普通读建立读快照，乙会话插入一个在档会员并提交，甲会话在同一个事务里把甲的会话传给销售服务入口，断言销售成功返回、`result.payment.member_name` 等于新会员的姓名、甲提交后新会话按订单编号读到的收款视图与 `result.payment` 相等；旧实现（插入后联表会员回读）下这两条用例在回读处抛 `StorageError('保存后未能读取收款记录')`。`test_payment_query.py` 与 `test_reports.py` 的四个写入调用点传种子数据里该会员的真实姓名，保持「写入返回的视图等于之后按订单读到的视图」这类既有断言成立。
- **本地结果**：`pytest tests/unit/db/test_payment_repo.py tests/unit/db/test_report_repo.py tests/unit/db/test_report_service.py tests/unit/test_sales_service.py tests/unit/test_sales_logic.py -q -p no:cacheprovider` 153 项通过；`pytest tests/contracts tests/api -q -p no:cacheprovider` 211 项通过（1 条警告；这是并入开发分支之前在 `c219a31f` 上跑出的数字，并入之后的合并提交 `4a19df00` 上同一命令 284 项通过，多出的 73 项是开发分支带进的器械接口用例）；`python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；`pytest tests/integration/test_sales.py tests/integration/test_payment_query.py tests/integration/test_reports.py --collect-only -q -p no:cacheprovider` 收集 28 项（新增 `test_gym_card_sale_reads_member_committed_after_snapshot`、`test_lesson_package_sale_reads_member_committed_after_snapshot` 两条）；全量单元 `python -B -X utf8 -m src.cmd.test unit` 2145 项通过、279 项被排除、201 条警告。
- **变异核对与专用测试环境结果**：见 2026-12-11 的条目。

### [2026-12-10] 候补分支并入门禁入场分支的当前头：合并核对
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/waitlist`），用主检出的虚拟环境解释器在工作树根目录运行；本机没有 MySQL。
- **合并提交**：`5079271` 并入门禁入场分支的 `8fc1e29`。冲突八个文件，解法见开发日志同日条目。git 不报冲突的语义冲突一处：开发分支一侧删掉了 `tests/unit/db/test_waitlist_repo.py` 里当时未使用的 `from_db_utc` 导入，本分支一侧新增了使用它的用例，合并后定向测试里 `test_from_db_utc_helper_keeps_utc` 报 `NameError`；在这个文件里补回导入，随合并提交一起提交，该文件与并入前本分支的版本逐字节相同。
- **合并核对**：三份开发记录按标题逐条对照合并结果与两个父提交。条目数（合并结果 / 本分支 / 并入一侧 / 合并基）：开发日志 178 / 112 / 176 / 110，设计决策 126 / 93 / 124 / 91，测试笔记 178 / 105 / 176 / 103；合并结果里没有重复标题，两个父提交的条目先后各是合并结果的子序列。两边同标题而正文不同的条目（开发日志 4 条、设计决策 2 条、测试笔记 10 条）都是本分支一侧与合并基相同、并入一侧改过的，全部取并入一侧的版本。相对并入一侧，三份记录只有新增行（开发日志 13 行、设计决策 14 行、测试笔记 12 行）；功能清单与并入一侧相同。`tests/unit/test_reservation_logic.py` 里并入一侧的 `test_cancel_session_rejects_when_waitlist_waiting` 在本分支已随行为变化删除（取消课次改为同事务关闭候补，由 `tests/unit/test_reservation_logic_waitlist.py` 覆盖），合并结果保持删除。
- **本地结果**：`python -B -X utf8 -m pytest tests/unit/test_reservation_logic.py tests/unit/test_reservation_logic_waitlist.py tests/unit/test_booking_service.py tests/unit/test_waitlist_service.py tests/unit/db/test_waitlist_repo.py tests/unit/test_booking_cli.py tests/unit/test_menu_operations.py -q -p no:cacheprovider` 418 项通过；`python -B -X utf8 -m pytest tests/contracts tests/api -q -p no:cacheprovider` 212 项通过；`python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；`python -B -X utf8 -m pytest tests/integration/test_waitlist.py tests/integration/test_course_cancellation.py tests/integration/test_bookings.py --collect-only -q -p no:cacheprovider` 收集 50 条（22 / 10 / 18）；`python -B -X utf8 -m src.cmd.test unit` 2476 项通过、315 项未选中（MySQL 标记）。
- **专用测试环境结果**：见 2026-12-11 的条目。

### [2026-12-10] 候补核实与回放可见范围的单元用例与变异核对
- **环境**：Windows 11，独立工作树（分支 `feat/waitlist`）；本地虚拟环境解释器运行，一次一个 pytest 进程。
- **用例**：`test_verify_hides_result_from_relinked_owner` 让账号 11 关联到会员档案 2 后按原请求编号核实属于会员档案 1 的候补，断言 `NotFoundError` 且文案与编号不存在相同；`test_replay_hides_result_from_relinked_owner` 让同一账号以同一编号重试，操作者、操作名与按档案 2 生成的内容摘要都对得上而候补行属于档案 1，断言 `NotFoundError` 且候补与操作记录各仍是 1 行。只加用例、未改实现时两条都失败于没有抛出异常。
- **变异核对**：临时删掉 `get_waitlist_by_request` 回读后的可见范围判断两行，`test_verify_hides_result_from_relinked_owner` 失败于 `Failed: DID NOT RAISE <class 'src.errors.business.NotFoundError'>`（test_waitlist_service.py:648）；临时删掉 `_replay_waitlist` 回读后的同两行，`test_replay_hides_result_from_relinked_owner` 失败于同一 `DID NOT RAISE`（test_waitlist_service.py:444）。每次改动前把 `src/services/waitlist_service.py` 按字节备份，跑完从备份还原，sha256 核对与备份一致，`git status --short` 无输出、`git diff` 为空。
- **结果**：`pytest tests/unit/test_waitlist_service.py -q -p no:cacheprovider` 100 项通过（修正前 98）；预约与候补两个单元文件合计 198 项通过；`pytest tests/unit tests/api -q -p no:cacheprovider -k waitlist` 255 项通过、1504 项排除；`pytest tests/contracts tests/api -q -p no:cacheprovider` 67 项通过；合同单元测试 9 项 OK。本轮不新增 MySQL 用例，全套结果在并入开发分支之后补记。

### [2026-12-10] SessionNotFull 的单元与接口映射用例
- **环境**：Windows 11，独立工作树（分支 `feat/waitlist`）；本地虚拟环境解释器运行，命令照开发日志同日条目所列（候补服务与预约 Logic 的单元、接口、合同四组一起跑）。
- **用例**：单元用例 `test_join_rejects_when_session_has_vacancy` 断言异常类型为 `SessionNotFull` 且文案含「该课次尚有空位」、两张表零行；新增 `test_session_not_full_is_an_invalid_state` 钉住子类关系，保证现有按 `InvalidState` 捕获的调用方与 Web 层的 409 映射不用改。接口映射用例 `test_session_not_full_maps_to_409_with_its_own_error_type` 借会员列表路由把异常送进统一错误处理，断言 409、`action == "continue"`、`errorType == "SessionNotFull"`、消息等于异常文案、`requestId` 与 `recordId` 为 `None`。集成用例 `test_join_requires_full_session` 改断言 `SessionNotFull` 并复核它仍是 `InvalidState` 实例。
- **变异核对**：`src/errors/business.py` 里 `SessionNotFull` 的基类临时改成 `GymError` 后，`test_session_not_full_is_an_invalid_state` 与 `test_session_not_full_maps_to_409_with_its_own_error_type` 都失败，后者失败于 `assert response.status_code == 409`（实际 500，落到兜底分支）；服务里余位判断的抛出临时改回 `InvalidState` 后，`test_join_rejects_when_session_has_vacancy` 失败。两处还原后重跑第一组命令 216 项通过，`git diff --check` 干净。
- **结果**：单元、接口与合同合计 216 项通过（修正前 214，服务单元与接口各新增 1 项）；`test_booking_cli.py` 48 项通过；合同 unittest 9 项 OK。MySQL 用例只收集未运行：`tests/integration/test_waitlist.py --collect-only -q` 收集 22 项，随候补分支并入预约分支后统一运行。

### [2026-12-10] 查询参数声明守卫勘误后的本地结果
- **环境**：本地是 Windows 11，独立工作树（分支 `fix/query-guard-docs-errata`），用主检出的虚拟环境解释器在工作树根目录运行；FastAPI 0.150.0、Pydantic 2.14.1。只改测试与文档，没有连接 MySQL。
- **运行期表现**（`tests/api/test_query_constraints.py`，6 项）：`x: BusinessId = Query()` 与 `x: Annotated[BusinessId, "description"] = Query()` 对 `x=0`、`x=abc` 都返回 200，别名上的约束丢失；`x: Annotated[BusinessId, Query()]`、`x: Annotated[BusinessId, Query]`、`x: BusinessId | None = Query(None)`、`x: Optional[BusinessId] = Query(None)` 对 `x=0`、`x=abc` 返回 422；`x: Annotated[BusinessId, Query()] = Query()` 在路由注册期抛 `AssertionError`。
- **结果**：改动之前 `python -B -X utf8 -m pytest tests/contracts tests/api -q -p no:cacheprovider` 211 项通过；改动之后同一命令 220 项通过（守卫文件 6 项、运行期用例 6 项），仓库现有路由 0 条违规；`python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；三份开发记录的格式检查无输出、退出码 0。
- **变异核对**（临时改动守卫文件，跑完按字节还原并核对 sha256 与提交里的一致）：(a) 把「`Annotated` 元数据带 `Query` 才算保留约束」改回「任何 `Annotated` 都算」，`test_violations_are_reported` 失败（元数据里没有 `Query` 的那个参数没有被报出），其余 5 项通过；(b) 把引用判断改回只按名字匹配，`test_violations_follow_import_bindings` 与对照用例 `test_same_name_from_other_modules_is_not_reported` 失败，其余 4 项通过；(c) 把「是不是 `Query(...)` 调用」的判断退化为只认裸名 `Query`、不认 `fastapi.Query` 属性写法，`test_violations_are_reported` 失败（默认值写成属性写法的那个参数没有被报出），其余 5 项通过。
- **并入开发分支**：合并提交 `81a18b47`，并入开发分支的 `ed741c8f`（器械页面与收款查询合入之后的头）。冲突只有三份开发记录，两边新增的条目都保留；合同、测试与功能清单是自动合并的结果。并入之后 `python -B -X utf8 -m pytest tests/contracts tests/api -q -p no:cacheprovider` 293 项通过（开发分支一侧带进器械接口的用例），`python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；功能清单与并入的开发分支头逐格相同。
- **专用测试环境结果沿用**：沿用收款的被测提交 `77baa67` 的全套结果（命令 `python -B -X utf8 -m src.cmd.test all --config config.test.json`，没有设置 `PYTEST_ADDOPTS`，没有筛选参数；收集 2420 项，2419 项通过，唯一失败是已知基线项 `test_mysql_cli_reaches_login_and_exits`；报告文件名 `20261210-070354-payment-query-77baa67-77baa67.log`）。依据是命令行入口与依赖 MySQL 的测试的依赖闭包（155 个模块）与被测提交逐字相同，且 `frontend/`、`docs/`、`src/web/`、`tests/api/`、`tests/unit/`、`tests/contracts/` 之外没有差异。
- **修正提交之后的说明对齐**：修正提交（守卫用例补上属性写法的默认值、放行规则的表述收紧到别名相关）由没有参与实现的成员复核，只看修正提交与前两轮各条意见的处理，结论通过。据此运行期用例的模块说明由「每一条放行规则」改为「别名相关的放行规则」，与开发记录一致；守卫的模块说明与设计决策补上「`Query` 改名导入后的调用识别不到」。这一步只改注释与文档，上面的测试数字不变。
- **并入开发分支（两次）**：合并提交 `3adbef42` 并入开发分支的 `1d48acf4`（门禁入场合入之后的头），冲突是设计决策与开发日志；合并提交 `a40d85c5` 并入开发分支的 `ca7f4965`（会员档案的浏览器页面合入之后），冲突只有设计决策。两次都以并入一侧的整份记录为底，放回本分支新增与改过的条目，合并结果相对并入一侧相同：开发日志新增 5 行、设计决策新增 9 行，测试笔记新增 14 行、删除 4 行，被替换的是本分支先前改过的 4 行——产品启停条目的全套结果一行与三条浏览器测试命令，合并结果取本分支的正文；合同、测试与功能清单是自动合并的结果。并入之后两条沿用核对以开发分支的被测提交 `dd8a14f2` 的全套结果为被测结果（收集 2610 项、2609 项通过，唯一失败是已知基线项 `test_mysql_cli_reaches_login_and_exits`）：两次合并提交上依赖闭包都与它逐字相同（156 个模块）；被测提交到合并提交在 `frontend/`、`docs/`、`src/web/`、`tests/api/`、`tests/unit/`、`tests/contracts/` 之外没有差异。本分支不改后端源码；其后的追加提交只改 `docs/` 下的文档。
- **补记（并入之后的追加提交）**：(1) 收款查询条目「修正之后的全套结果」一句（头 `77baa67`）补上「`PYTEST_ADDOPTS` 未设置，没有筛选参数」。起因是 PR #45 的自动审计意见：这一条原先只写了运行模式，而沿用它的条目依赖那次运行是不加筛选的全套。依据两项：那次运行的报告文件名不带 `-subset` 后缀，专用测试环境的运行脚本只在 `PYTEST_ADDOPTS` 非空时给报告名加这个后缀，脚本自 2026-12-08 起没有改动；不加筛选时该提交收集 2420 条（`python -B -X utf8 -m pytest tests --collect-only -q -p no:cacheprovider`），与报告的收集数相同。报告本身从 pytest 的会话头开始，没有记录命令与环境变量，所以依据是报告文件名与收集数。(2) `docs/README.md` 当前状态与 `docs/architecture.md` 状态表里会员档案的入口说明按实际状态改写（命令行会员菜单已接入）；状态表「CLI 启动、配置、资源装配和统一测试入口」一行按主菜单实际登记的 12 个入口改写。
- **本地结果**（追加提交之后的工作树）：`python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；`python -B -X utf8 -m pytest tests/contracts tests/api -q -p no:cacheprovider` 309 项通过（1 条警告）；三份开发记录的格式检查无输出、退出码 0。
- **补记（第四次并入开发分支之后）**：合并提交 `b9074a29`，并入开发分支的 `4e7b150c`（权益查询的卡侧查询与作废合入之后的头；相对 `ca7f4965` 只多开发日志 7 行与测试笔记 1 行，没有代码变化）。这次 git 自动合并没有报冲突，合并结果与按同一条规则（以并入一侧的整份记录为底，放回本分支新增与改过的条目）重写的内容逐字相同（合并提交 `b9074a29` 的提交消息里「冲突只在开发日志与测试笔记」一句写错了，这次没有冲突文件，以本条为准）；相对并入一侧，设计决策新增 9 行、开发日志新增 11 行，测试笔记新增 18 行、删除 5 行（被替换的是本分支先前改过的条目）。沿用核对：合并提交上依赖闭包与被测提交 `dd8a14f2` 逐模块相同（156 个模块），被测提交到合并提交在 `frontend/`、`docs/`、`src/web/`、`tests/api/`、`tests/unit/`、`tests/contracts/` 之外没有差异；其后的两个提交只改 `tests/contracts/` 下的一项用例样例与 `docs/` 下的文档，不改后端源码，全套结果继续沿用。
- **守卫用例补星号导入的样例**：导入绑定用例表补一项 `from src.web.schemas import *`，表上方的说明与用例说明同步。变异核对（在两份用完即弃的快照副本里，把守卫的「星号导入加入全部别名」分支改成不做任何事）：补样例之前守卫用例 6 项全部通过，补之后 `test_violations_follow_import_bindings` 失败（星号导入的那一项没有被报出），其余 5 项通过。
- **本地结果**（补样例之后的工作树）：`python -B -X utf8 -m pytest tests/contracts/test_web_query_declaration.py tests/api/test_query_constraints.py -q -p no:cacheprovider` 12 项通过（1 条警告）；`python -B -X utf8 -m pytest tests/contracts tests/api -q -p no:cacheprovider` 309 项通过（1 条警告）；`python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；三份开发记录的格式检查无输出、退出码 0。样例在 `tests/contracts/` 下，不改后端源码，专用测试环境的结果继续沿用被测提交 `dd8a14f2` 的全套。
- **补记（第五次并入开发分支之后）**：合并提交 `da8a7d88`，并入开发分支的 `e716da6d`（站内通知页面合入之后的头，#45；相对 `4e7b150c` 的 28 个文件都在 `frontend/`、`docs/`、`src/web` 与 `tests/api` 下，不含 `src/web` 之外的后端源码）。git 自动合并只在开发日志上报冲突，合并结果与按同一条规则重写的内容逐字相同；相对并入一侧仍是本分支原有的 8 个文件的差异。沿用核对：依赖闭包与被测提交 `dd8a14f2` 逐模块相同（156 个模块），被测提交到当前头在白名单目录之外没有差异，继续沿用它的全套。本地结果（并入之后的工作树）：`python -B -X utf8 -m pytest tests/contracts/test_web_query_declaration.py tests/api/test_query_constraints.py -q -p no:cacheprovider` 12 项通过（1 条警告）；`python -B -X utf8 -m pytest tests/contracts tests/api -q -p no:cacheprovider` 331 项通过（1 条警告；#45 带来 22 项站内通知的接口用例）；合同 9 项通过；全量单元 2366 项通过（292 项未选、201 条警告）；三份开发记录的格式检查无输出、退出码 0。
- **条目归属更正**：测试笔记里「权益查询（卡侧）推送前数据库测试（CARD-03/09/10/12）」那一行原先接在 2026-12-01 私教课包产品条目的「未覆盖」之后，现在单独成一条（[2026-12-08]）；位置与行内文字没有改，标题日期的依据见开发日志 2026-12-11 的说明。

### [2026-12-10] 门禁入场并入开发分支的器械页面头：合并核对与全套结果的沿用
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/gym-entry`），用主检出的虚拟环境解释器在工作树根目录运行；本机没有 MySQL，全套在专用测试环境（真实 MySQL）上运行。
- **合并提交** `9e97b45e`：并入开发分支的 `ed741c8f`（器械的浏览器页面与收款查询合入之后的头）。冲突两个文件：开发日志与测试笔记，两边都在小节顶部新增了条目。三份开发记录都以并入一侧的整份记录为底，放回本分支新增与改过的条目（每份各新增 3 条）；两边同名而正文不同的条目里，只有设计决策「作废会员卡返回视图的根记录与子表行取锁定当前读」一条取本分支的正文（并入一侧与合并基相同），其余都取并入一侧的版本。合并结果相对并入一侧，三份记录只有新增行（设计决策 21 行、开发日志 15 行、测试笔记 25 行，不含本条）。合同与功能清单是自动合并的结果，功能清单相对并入一侧只有 CARD-11 的状态与开发备注两格不同。
- **专用测试环境结果沿用**：并入之后沿用被测提交 `8fc1e29` 的全套结果（本节「门禁入场并入收款查询最终头」一条记录了那次运行：收集 2533 条，2532 passed、1 failed、201 warnings，1521.79 秒；命令 `python -B -X utf8 -m src.cmd.test all --config config.test.json`，`PYTEST_ADDOPTS` 未设置，没有筛选参数；唯一失败是已知基线项 `test_mysql_cli_reaches_login_and_exits`；报告文件名 `20261210-084407-entry-full-8fc1e29-8fc1e29.log`）。依据是命令行入口与依赖 MySQL 的测试所用到的模块（156 个）与被测提交逐字相同，且 `frontend/`、`docs/`、`src/web/`、`tests/api/`、`tests/unit/`、`tests/contracts/` 之外没有差异；并入一侧带进的后端文件都在 `src/web/` 与 `tests/api/` 下。
- **本地结果**（并入之后的最终头）：`python -B -X utf8 -m pytest tests/contracts tests/api -q -p no:cacheprovider` 284 项通过；`python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过。

### [2026-12-10] 门禁入场并入收款查询最终头：合并核对与交叉并发用例
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/gym-entry`），用主检出的虚拟环境解释器在工作树根目录运行；本机没有 MySQL，集成用例在专用测试环境（真实 MySQL）上运行。
- **合并提交**：`0bf7d41` 并入收款查询分支的 `e19239a`。冲突三个文件：`src/db/gym_entry_repo.py` 取本分支的实现，并入一侧相对合并基新增的 86 行里有 84 行已经包含在本分支的新增行里，其余两行是模块说明与一条导入，本分支有等价的写法；开发日志与测试笔记以并入一侧的整份记录为底，放回本分支新增与改过的条目；设计决策文件由 git 自动合并。
- **合并核对**：合并结果相对并入一侧，三份记录只有新增行（开发日志 10 行、设计决策 16 行、测试笔记 17 行）；两边同名而正文不同的条目（设计决策 3 条、开发日志 5 条、测试笔记 11 条）全部是并入一侧的版本；合并结果相对并入一侧有 19 个文件不同、相对本分支合并前的头有 71 个文件不同。功能清单相对并入一侧只多门禁入场那一行的状态与开发备注。
- **交叉并发用例**：`tests/integration/test_gym_entries.py` 新增四条，都把两路停在下一次取行锁之前、并在停住前做一次普通读把读快照钉在对方提交之前：(1) 取消预约先提交——入场在取会员行锁之前停住，取消提交后放行，入场抛 `BookingEntryNotEligible`；(2) 入场先提交——取消在取会员行锁之前停住，入场提交后放行，取消抛 `InvalidState("该预约已用于入场，不能取消")`；(3) 取消课次先提交——交错同 (1)，入场抛 `BookingEntryNotEligible`；(4) 入场先提交后取消课次——交错同 (2)，课次与预约取消、入场记录保留，今日入场查询仍返回这条记录。
- **本地结果**：`python -B -X utf8 -m pytest tests/integration/test_gym_entries.py --collect-only -q -p no:cacheprovider` 收集 15 条（原 11 条加 4 条）；`python -B -X utf8 -m pytest tests/unit/test_access_logic.py tests/unit/test_access_service.py tests/unit/test_booking_service.py tests/unit/test_reservation_logic.py tests/unit/db/test_gym_entry_repo.py -q -p no:cacheprovider` 227 项通过；`python -B -X utf8 -m pytest tests/contracts tests/api -q -p no:cacheprovider` 211 项通过；`python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；`python -B -X utf8 -m src.cmd.test unit` 2241 项通过、292 项未选中（MySQL 标记）。
- **专用测试环境结果**（真实 MySQL；命令在服务器检出被测提交后的仓库根目录执行）：被测提交 `8fc1e29`。子集：`PYTEST_ADDOPTS="tests/integration/test_gym_entries.py" python -B -X utf8 -m src.cmd.test mysql --config config.test.json`，15 项通过，含新增的四条交叉并发用例。变异核对用三个各只改一个文件的临时提交对象，每个对象只跑同一个文件：入场路对课次与预约的锁定读换成普通读时，「取消预约先提交」与「取消课次先提交」两条用例失败（2 failed、13 passed）；取消预约路核对入场的锁定读换成普通读时，「入场先提交」那条用例失败（1 failed、14 passed）；随课次取消预约时遇到入场记录就拒绝时，「入场先提交后取消课次」那条用例失败（1 failed、14 passed）。最终头的全套：`python -B -X utf8 -m src.cmd.test all --config config.test.json`（`PYTEST_ADDOPTS` 未设置，没有筛选参数）收集 2533 条，2532 passed、1 failed、201 warnings，1521.79 秒（25 分 21 秒）；唯一失败是 `AGENTS.md`「测试环境」写明的已知基线项 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`（周期任务回调仍是占位，标准错误输出里多了「后台任务执行失败」），不是本分支引入的；`tests/integration/test_gym_entries.py` 的 15 条在其中全部通过。服务器报告文件名 `20261210-084407-entry-full-8fc1e29-8fc1e29.log`。

### [2026-12-10] 门禁入场分支并入权益命令行并线提交之后的合并提交与全套结果
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/gym-entry`），用主检出的虚拟环境解释器在工作树根目录运行；全套在专用测试环境（真实 MySQL）上运行，被测提交 `e706776`（并入权益命令行分支的并线提交之后的头）。
- **合并提交**：`e706776` 并入权益命令行分支的 `afbe002`，它已经并入销售分支的 `efdd28c`，其中含开发分支 `7d0c26d` 的课表、赠卡规则、账号管理页面与报修请求编号等改动；开发分支随后合并销售功能得到的 `94f5134` 与 `efdd28c` 的树相同，所以这个头已经含有开发分支的全部内容。冲突只有三份开发记录：两边各自的条目都保留；两边同名的 8 条条目（三份记录合计，含权益查询与作废、销售事务的集成用例条目）内容不同，全部取并入一侧的版本，那一侧已经回填专用测试环境结果；销售分支一侧删掉的旧条目「锁后的状态判断与返回视图取锁定当前读，关联资料沿用事务快照」随之删除。其余文件自动合并。
- **合并提交上的本地验证**：`unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；`pytest tests/contracts tests/api tests/unit/test_menu_operations.py -q -p no:cacheprovider` 191 项通过；`python -B -X utf8 -m src.cmd.test unit` 1951 项通过、241 项未选中（MySQL 标记）。
- **模块比对**：相对合并前的头 `3c547b3`，依赖 MySQL 的测试与命令行入口所用到的模块由 151 个变为 152 个，多出的一个是 `tests/integration/test_equipment_request.py`；另有 19 个内容不同，是 `src/db/connection.py`、`src/db/gym_card_repo.py`、`src/db/lesson_package_gift_rule_repo.py`、`src/logic/equipment_logic.py`、`src/logic/product_logic.py`、`src/logic/sales_logic.py`、`src/models/contracts.py`、`src/services/equipment_service.py`、`src/services/gym_card_product_service.py`、`src/services/lesson_package_product_service.py`、`src/services/sales_service.py`、`src/ui/cli/handlers/equipment.py`、`src/ui/cli/handlers/product.py`、`src/ui/cli/menus.py`、`tests/integration/test_database_init.py`、`tests/integration/test_entitlements.py`、`tests/integration/test_equipment.py`、`tests/integration/test_gift_rules.py`、`tests/integration/test_sales.py`；建表脚本 `sql/001_initial_schema.sql` 也有改动。合并前的 MySQL 结果是在不包含这些改动的头上得到的，不能沿用，在这个合并提交上运行全套。
- **命令**：专用测试环境的 `all` 模式（`python -B -X utf8 -m src.cmd.test all --config <专用测试配置路径>`）。
- **全套**：收集 2192 条，2191 passed、1 failed、201 warnings，1080.07 秒；服务器报告文件名 `20261209-115609-entry-full-r1-e706776.log`。唯一失败是 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`，即 `AGENTS.md`「测试环境」写明的已知基线项（周期任务回调占位，标准错误输出里多了「后台任务执行失败」），不是本分支引入；本分支的 `tests/integration/test_gym_entries.py` 11 条，以及权益、销售、赠卡规则、器械、器械报修的集成文件全部通过。

### [2026-12-11] 会员详情页归档命令归属修正后的全量验证

- **环境**：Windows 11，独立工作树（分支 `feat/web-member-archive`）；在代码最终头 `85af4f2d` 上做全量验证。前端命令在 `frontend/` 目录运行，单元与浏览器测试固定在 UTC+8；合同测试与替身路由测试在工作树根目录用项目虚拟环境运行，不连接数据库。
- **用例补充**：`19e1fdb6` 在 `member-archive.test.ts` 补五条用例：A 的命令在途时切到 B 并发起 B 的命令，A 先返回时 B 仍进行中、不能再发，B 返回后正常进入成功态；被替换的核实先返回时不改新一次核实的阶段（两个动作按钮仍禁用），新核实返回后转成功；带待核实态卸载、带在途命令卸载时，该会员的详情缓存与会员列表缓存都置为过期；归档成功先取消在途的详情查询再写缓存，挂起的旧响应随后返回，缓存仍是已归档。两条既有用例按新口径改断言：卸载后迟到的成功不写页面状态也不写详情缓存；命令在途时切到另一名会员，旧会员的详情缓存被置为过期、没有写入。
- **浏览器用例**：`85af4f2d` 把 `member-archive.spec.ts` 归档与恢复两条用例的请求体断言挪到成功提示断言之后，断言内容不变。
- **验证**（`85af4f2d`）：`pytest tests/contracts` 15 项通过；`pytest tests/api` 285 项通过。`frontend/` 下 `npx vitest run` 全量 39 个文件 668 项通过；`npm run build` 通过。开发服务器运行时 `frontend/` 下 `PLAYWRIGHT_CHANNEL=msedge npx playwright test --workers=1` 全量 169 项通过、0 失败（约 3.9 分钟；按文件：`accounts.spec.ts` 16、`design-system.spec.ts` 57、`equipment.spec.ts` 43、`member-archive.spec.ts` 6、`member-create.spec.ts` 9、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7）。本条所在的提交只改文档，代码与测试逐字相同。
- **专用测试环境结果沿用**：本次修正只改 `frontend/` 与文档。命令行入口与依赖 MySQL 的后端源码相对被测提交 `77baa67` 没有变化，依赖闭包逐字相同（155 个模块）；被测提交到本头在 `frontend/`、`docs/`、`src/web/`、`tests/api/`、`tests/unit/`、`tests/contracts/` 之外没有差异。沿用 12-10 条目记录的那份全套结果。
- **遗留问题**：并入入场修正之后的开发分支头之后再跑一遍全量；真实接口联调待执行。

### [2026-12-11] 产品管理分支叠放到通知分支的头：合并核对、合同一致性修正与全量验证

- **环境**：Windows 11，独立工作树（分支 `feat/web-products`）；合同测试、后端替身路由测试、Vitest、生产构建与浏览器用例在本机运行，浏览器用例用模拟响应、不连数据库；前端命令在 `frontend/` 目录串行运行。
- **合并核对**（`7bb5dacc`，父提交 `d4dff569` 与 `9ab7ec89`，合并基 `17f959d`）：冲突文件 13 个。三份开发记录相对并入对象只有新增行（设计决策 21 行、开发日志 27 行、测试笔记 28 行），条目数 134 / 212 / 209；功能清单相对并入对象只有 8 个产品条目不同（FE-CARD-01/05/06/07、FE-PKG-01/02/03/07，各为状态与开发备注两格）；非冲突文件的合并结果与两侧改动的普通合并一致。
- **两侧都改过的同一行**：逐行核对 7 行，两边的内容都在——后端合同的实现状态句、前端合同的测试计数段、前端说明的目录表 3 行、前端测试说明 1 行；`navigation.test.ts` 里管理员的已实现入口按排序写成 `['/admin/accounts', '/admin/equipment', '/admin/members', '/admin/products', '/equipment', '/front/members']`。
- **合同一致性测试的失败与修正**：合并提交上合同测试 14 项通过、1 项失败。产品路由的请求与响应模型（提交 `ffbfb9a6`）在 `src/web/schemas.py` 里新定义了 `ProductStartPolicy` 字面量类型，取值与合同数据类里的 `GymCardStartPolicy` 相同，但后端合同的代码块里没有登记这个类型；合同一致性测试要求源码里每个字面量类型别名都出现在合同代码块里、取值相同。这个测试此前只在叠放后的头上运行过，分支单独的头没有跑，两轮独立审计也没有覆盖到。修正提交 `5318ee9a` 删掉新定义的类型，两处 `start_policy` 改用 `GymCardStartPolicy`，取值不变。
- **沿用专用测试环境结果的两条核对**（被测提交 `77baa67`，对修正后的头 `5318ee9a`）：命令行入口与依赖 MySQL 的测试的依赖闭包（155 个模块）与被测提交逐字相同；`frontend/`、`docs/`、`src/web/`、`tests/api/`、`tests/unit/`、`tests/contracts/` 之外没有差异。
- **验证**（合并提交 `7bb5dacc`）：工作树根目录 `pytest tests/api -q -rs -p no:cacheprovider` 352 项通过；`frontend/` 下 `npx vitest run` 48 个文件 763 项通过；`npm run build` 通过；`PLAYWRIGHT_CHANNEL=msedge npx playwright test --workers=1`（Edge 通道，开发服务器运行在 5173 端口）197 项通过、0 失败（按文件：设计系统 62、器械 43、账号 16、产品管理 14、课表 10、建档 9、修改资料 9、通知页 9、外壳 7、会员归档 6、会员详情 6、会员列表 6）。
- **修正后的复核**（`5318ee9a`）：只改 `src/web/schemas.py`，`frontend/` 与 `tests/` 逐字节不变，单元测试、构建与浏览器用例沿用 `7bb5dacc` 上的结果；工作树根目录 `pytest tests/contracts -q -rs -p no:cacheprovider` 15 项通过，`pytest tests/api -q -rs -p no:cacheprovider` 352 项通过，`git diff --check` 没有输出。本条所在的提交只改文档。

### [2026-12-11] 通知分支叠放到会员归档分支的头：合并核对与全量验证

- **环境**：Windows 11，独立工作树（分支 `feat/web-notifications`）；合同测试、后端替身路由测试、Vitest、生产构建与浏览器用例在本机运行，浏览器用例用模拟响应、不连数据库；前端命令在 `frontend/` 目录串行运行。
- **合并核对**（`d9025861`，父提交 `8f4867a2` 与 `22f93048`，合并基 `17f959d`）：冲突文件 10 个。三份开发记录相对并入对象只有新增行（设计决策 11 行、开发日志 34 行、测试笔记 38 行），条目数 131 / 207 / 204；功能清单相对并入对象只有 FE-NOTIFY-01～03 三行不同（状态与开发备注两格）。
- **两处人工定夺的合并结果**：`shell.test.ts` 保留本分支的多行挂载写法（查询库与通知接口替身都装进外壳），并入对象一侧的待核实记录并进上下文；`navigation.test.ts` 里会员已实现入口的期望值按排序写成 `['/equipment', '/notifications', '/profile', '/sessions']`。共享样式表、前端合同现状句、后端合同现状句与前端测试说明的合并结果逐段读过：两侧各自新增的段落都在，同一行里两侧都插入的文字按并入对象在前的顺序拼接。
- **沿用专用测试环境结果的两条核对**（被测提交 `77baa67`）：命令行入口与依赖 MySQL 的测试的依赖闭包（155 个模块）与被测提交逐字相同；`frontend/`、`docs/`、`src/web/`、`tests/api/`、`tests/unit/`、`tests/contracts/` 之外没有差异。
- **验证**（合并提交 `d9025861`）：工作树根目录 `pytest tests/contracts -q -rs -p no:cacheprovider` 15 项通过；`pytest tests/api -q -rs -p no:cacheprovider` 307 项通过；`frontend/` 下 `npx vitest run` 42 个文件 691 项通过；`npm run build` 通过；`PLAYWRIGHT_CHANNEL=msedge npx playwright test --workers=1`（Edge 通道，开发服务器运行在 5173 端口）180 项通过、0 失败（按文件：设计系统 59、器械 43、账号 16、课表 10、通知页 9、建档 9、修改资料 9、外壳 7、会员归档 6、会员详情 6、会员列表 6）。本条所在的提交只改文档，代码与测试逐字相同。

### [2026-12-10] 排课管理页的浏览器用例与首轮 5 项失败的定位修正
- **环境**：Windows 11，独立工作树（分支 `feat/web-scheduling`，基线 dev `21db7a5`）；浏览器用例在 `frontend/` 下开发服务器运行时执行 `PLAYWRIGHT_CHANNEL=msedge npx playwright test --workers=1`（Edge 通道），带过滤词只跑本单元的两个用例文件。
- **用例**：`scheduling.spec.ts` 6 条，名称以 `mock` 开头、全部用 `page.route()` 拦截 `/api/**`：管理员排课列表与筛选（状态分段、教练与场地候选、日期窗口的请求参数与地址栏同步，模拟数据按前含后不含的日期窗口过滤）、创建课次成功刷新列表（请求体的起止时间按浏览器时区 UTC+8 换算成带时区的 ISO 8601 字符串）、创建撞期展示错误并保留输入、创建结果未知进入待核实面板（「再查一次」按请求编号只发 GET，查不到时说明改从列表核对）、取消课次确认对话框含已约人数、结束课次仍有学员时提示去名单页结算。`design-system.spec.ts` 追加排课管理页 1440 / 1024 / 390 三种宽度的布局核对（无横向滚动、一页一个 `h1` 与主按钮、短名称行 48px、触控尺寸、动作区按钮不低于 44px）与课次详情页教练动作区两个按钮的核对。
- **失败定位与修正**：首轮运行 5 项失败，根因两类。四项是用例写错：① 创建表单候选下拉的选项文字是“名称（编号）”（如“李教练（13）”）、value 是编号，用例按纯名称 `selectOption({ label })` 找不到选项，改按编号选；筛选下拉选项文字是纯名称，一并改为按编号选。② 列表与筛选用例只拦了列表接口、没拦三个候选接口，教练与场地下拉读取失败没有选项，进页前补拦。③ 模拟列表没有按日期窗口过滤，填窗口后行数比断言多一条，mock 补 `[start, end)` 的日期过滤（模拟记录的日期与窗口同为 UTC 日期）。④ 待核实面板的摘要行用共用格式化函数的 MM-DD HH:mm 短格式，断言误写成带年份的完整格式，改断言短格式。一项是页面缺陷：1024 宽短名称行高 85——课表页允许课程、教练、场地列折行的规则在两栏布局的列表栏放不下；第一次修（单元格不折行、面板横向滚动）后页面被撑到 1438px，复核定位到表格块是列表栏网格的子项、默认最小尺寸跟随单元格内容，补 `min-width: 0` 后通过（提交 `b5dd722`）。修用例时另删除两处未使用的死代码（未调用的辅助函数与常量）。
- **验证**：在 `e97bd80` 上 `frontend/` 下全量 `npx vitest run` 479 项通过（31 个文件，其中排课单元新增 5 个文件 106 项，另在 `shell.test.ts` 补待核实横幅对排课与取消课次记录的用例、`pending-commands.test.ts` 新增 2 条（9 条变 11 条））；`frontend/` 下 `npm run build`（`vue-tsc --noEmit` 加生产构建）通过（253 个模块）；工作树根目录 `pytest tests/api` 150 项通过。浏览器用例带过滤串行运行：`scheduling.spec` 6 项通过（修正过程中与删除死代码后的终稿各一次）、「排课管理页布局」3 项通过（修正行高前后各一次，第二次全过）；修正前的最终头 `24af2753` 上全量运行 99 项通过。

### [2026-12-10] 会员归档分支并入开发分支（器械管理合入之后）：合并核对与全量验证

- **环境**：Windows 11，独立工作树（分支 `feat/web-member-archive`）；合同测试、后端替身路由测试、Vitest、生产构建与浏览器用例在本机运行，浏览器用例用模拟响应、不连数据库；前端命令在 `frontend/` 目录串行运行。
- **并入开发分支的合并核对**（`ebf39e19`，父提交 `db073ac9` 与 dev `ed741c8f`，合并基 `69ef7b1`）：冲突文件只有三份开发记录，以并入对象的版本为底，只加入本分支新增的条目；合并提交与 git 自动合并的结果相比没有多删的非空行；三份开发记录相对并入对象只有新增行（设计决策 24 行、开发日志 32 行、测试笔记 33 行），条目数 130 / 201 / 198；功能清单相对并入对象只有 FE-MEM-06 一行不同（状态与开发备注两格）。
- **沿用专用测试环境结果的两条核对**（被测提交 `77baa67`）：命令行入口与依赖 MySQL 的测试的依赖闭包（155 个模块）与被测提交逐字相同；`frontend/`、`docs/`、`src/web/`、`tests/api/`、`tests/unit/`、`tests/contracts/` 之外没有差异。
- **验证**（合并提交 `ebf39e19`）：工作树根目录 `pytest tests/contracts -q -rs -p no:cacheprovider` 15 项通过；`pytest tests/api -q -rs -p no:cacheprovider` 285 项通过；`frontend/` 下 `npx vitest run` 39 个文件 663 项通过；`npm run build` 通过；`PLAYWRIGHT_CHANNEL=msedge npx playwright test --workers=1`（Edge 通道，开发服务器运行在 5173 端口）169 项通过、0 失败。本条所在的提交只改文档，代码与测试逐字相同。
- **专用测试环境结果沿用**：沿用被测提交 `77baa67` 的全套结果（收集 2420 项、2419 项通过，唯一失败是已知基线项 `test_mysql_cli_reaches_login_and_exits`；报告 `20261210-070354-payment-query-77baa67-77baa67.log`），依据是上面两条核对；之后并入开发分支的头 `1d48acf4` 时这两条核对对 `77baa67` 不再成立，改用入场修正头 `dd8a14f2` 的全套结果，见上面的最新条目。专用测试那条依赖闭包内的后端源码相对被测提交没有变化，依赖闭包逐字相同；本分支对后端的改动只在 `src/web/` 的 HTTP 适配与 `tests/api/` 的替身路由测试，由本机的合同测试与替身路由测试覆盖；前端部分由上面的本机验证覆盖。

### [2026-12-10] 器械修正分支并入开发分支（收款查询合入之后）：合并核对、重跑的检查与全套结果的沿用

- **环境**：Windows 11，独立工作树（分支 `feat/web-equipment-r6`）；合同测试、后端替身路由测试、Vitest 与生产构建在本机运行，浏览器用例沿用此前全量运行的结果、这次没有重跑；前端命令在 `frontend/` 目录串行运行。
- **并入开发分支的合并核对**（`4d4abd6e`，父提交 `69ef7b1` 与 dev `c219a31`，合并基 `818a33a`）：冲突文件两个（开发日志、测试笔记），以并入对象的版本为底，只加入本分支新增的条目；设计决策由 git 自动合并后按同一规则重写。合并提交与 git 自动合并的结果相比没有多删的非空行；`frontend/`、`src/web/`、`tests/api/` 相对本分支并入前逐字节不变；三份开发记录相对并入对象只有新增行（设计决策 49 行、开发日志 143 行、测试笔记 163 行），条目数 127 / 195 / 193；功能清单相对并入对象只有 FE-EQ-01～07 七行不同。
- **验证**（合并提交 `4d4abd6e`）：工作树根目录 `pytest tests/contracts -q -rs -p no:cacheprovider` 15 项通过；`pytest tests/api -q -rs -p no:cacheprovider` 269 项通过；`frontend/` 下 `npx vitest run` 38 个文件 649 项通过；`npm run build` 通过；`frontend/` 目录与上一轮全量验证的提交 `4d35218` 逐字节相同，全量浏览器测试沿用那次的结果（161 项通过、0 失败）。本条所在的提交只改文档，代码与测试逐字相同。
- **专用测试环境结果沿用**：并入之后改用收款的被测提交 `77baa67` 的全套结果（收集 2420 项、2419 项通过，唯一失败是已知基线项 `test_mysql_cli_reaches_login_and_exits`；报告 `20261210-070354-payment-query-77baa67-77baa67.log`）。依据是命令行入口与依赖 MySQL 的测试的依赖闭包（155 个模块）与被测提交逐字相同，且 `frontend/`、`docs/`、`src/web/`、`tests/api/`、`tests/unit/`、`tests/contracts/` 之外没有差异。

### [2026-12-10] 收款查询并入开发分支：合并核对、全套结果与审计后的修正
- **环境**：本地 Windows 11，独立工作树，主检出的虚拟环境解释器；本机无 MySQL；全套在专用测试环境（真实 MySQL）上运行，被测提交 `91c98cd`（并入开发分支与产品启停修正之后的头）。
- **合并核对**：合并提交 `91c98cd`（父 `c4c1a67`、`b2e745e`）冲突四个文件（三份开发记录与 `tests/README.md`）；三份记录以并入对象的记录为底、放回本分支新增的条目，相对并入对象 `b2e745e` 只有新增行（开发日志 6 / 0、设计决策 10 / 0、测试笔记 5 / 0）；条目数开发日志合并 173（本分支 146 / 另一侧 172 / 合并基 145）、设计决策 121（108 / 120 / 107）、测试笔记 171（143 / 170 / 142），相对两个父提交的期望改动行数全部吻合，两边条目先后都是合并结果的子序列，合并结果无重复标题。
- **全套结果**（`91c98cd`，专用测试环境 `all` 模式）：收集 2419 项，2418 项通过、1 项失败，201 条警告，1220.17 秒（20 分 20 秒）。失败的是已知基线 `test_mysql_cli_reaches_login_and_exits`（周期任务回调仍是占位）。新增的 MySQL 用例文件 `tests/integration/test_payment_query.py` 五条与 `tests/integration/test_sales.py` 新增的姓名断言在其中通过。报告文件名 `20261210-061439-payment-query-91c98cd-91c98cd.log`。
- **第一次真实 MySQL 运行的更正**：集成用例第一次在真实 MySQL 上运行时两条失败，都是用例自己的问题：关联了会员档案的前台账号，操作者显示名称应为档案姓名，断言写成了用户名；会员与教练身份读取报表前要复核身份，种子数据缺这两类账号的档案关联行。按合同的取值规则改期望值，补上账号 3 与会员 10、账号 4 与一名教练的关联；被测代码不变。
- **审计后的修正**：第一轮独立审计通过（阻塞 0、应修 0、建议 3、界外 0）。建议 1 采纳：补单元用例钉住操作者显示名称按关联会员档案优先的取值顺序（见下一条目）；建议 2 不采纳：姓名空串被建表脚本的 CHECK 约束挡住，「是否为 None」的逐级判断与 `or` 连接在业务路径与约束下等价，现实现正确；建议 3 采纳：功能清单 PAY-01、PAY-02 的开发备注补一句视图带姓名。
- **本地结果**（审计修正之后的工作树）：`pytest tests/unit/db/test_payment_repo.py tests/unit/db/test_report_repo.py tests/unit/db/test_report_service.py tests/unit/db/test_sale_order_repo.py -q -p no:cacheprovider` 62 项通过；`pytest tests/unit/test_sales_service.py tests/unit/test_sales_logic.py tests/unit/test_report_cli.py tests/unit/test_product_cli.py tests/unit/test_menu_operations.py -q -p no:cacheprovider` 191 项通过；`pytest tests/contracts tests/api -q -p no:cacheprovider` 211 项通过（1 条警告）；`python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过。
- **修正之后的全套结果**（头 `77baa67`，专用测试环境 `all` 模式，`PYTEST_ADDOPTS` 未设置，没有筛选参数）：收集 2420 项，2419 项通过、1 项失败，201 条警告，1168.51 秒。失败的是已知基线 `test_mysql_cli_reaches_login_and_exits`（周期任务回调仍是占位）。审计后补的单元用例在其中通过。报告文件名 `20261210-070354-payment-query-77baa67-77baa67.log`。本条回填只改记录与功能清单，全套结果按被测提交 `77baa67` 沿用。

### [2026-12-10] 收款单元用例钉住操作者显示名称的取值顺序
- **环境**：Windows 11，独立工作树（分支 `feat/payment-query`，合并开发分支之后的头 `91c98cd`），用主检出的虚拟环境解释器在工作树根目录运行；本机无 MySQL。
- **处理**：独立审计发现操作者显示名称的取值顺序（关联会员档案优先、其次教练姓名、否则账号用户名）没有任何用例钉住——把两级判断对调后既有用例全部通过。补一条单元用例：同一个账号在 `member_account_links` 与 `coach_account_links` 里各有一行、会员档案姓名与教练姓名取不同的值且都不等于账号用户名，断言明细与列表返回的 `operator_name` 都等于会员档案姓名。账号服务在业务路径上只给一个账号建一类关联，这条用例用 SQL 直接插入的两类关联钉住合同 13.8.1 写明的取值顺序。
- **验证**：`pytest tests/unit/db/test_payment_repo.py -q -p no:cacheprovider` 9 项通过（原 8 条加新 1 条）；`pytest tests/unit/db/test_payment_repo.py tests/unit/db/test_report_repo.py tests/unit/db/test_report_service.py tests/unit/db/test_sale_order_repo.py -q -p no:cacheprovider` 62 项通过。
- **变异核对**：在导出快照的副本里把 `src/db/payment_repo.py` 的取值顺序对调（先教练、后会员）后重跑该文件，只有新用例失败，断言原文 `assert payment.operator_name == "Member Two"` 得到 `AssertionError: assert 'Coach Five' == 'Member Two'`，其余 8 条通过；按字节备份还原并核对 sha256 一致（`1c5f033e3cc9128598e73d4900ef3ae8f42b6ede8f363ae19ee53ef1cd430da7`），还原后重跑 9 项通过。

### [2026-12-10] 收款视图带姓名的单元验证与 MySQL 用例
- **环境**：Windows 11，独立工作树（分支 `feat/payment-query`，基于 dev `47b68d3`）；本机无 MySQL，MySQL 用例只做收集。
- **处理**：收款仓储改为联表直接返回视图后，SQLite 内存库夹具的 `members` 表加 `name` 列，并新增 `accounts`、`member_account_links`、`coach_account_links` 三张表；联表是内连接，`test_payment_repo.py` 用 autouse 夹具预置会员、账号与关联行并先行提交，用例里的 `rollback()` 只回滚收款，回滚后「读不到」的断言考的仍然是收款本身。`test_report_service.py` 与 `test_report_repo.py` 在建收款的用例里各自补齐这些行；按位置插入 `members` 的两处改成写明列名。替身与构造处改为带两个姓名的 `PaymentView`；命令行输出断言不变。新增 MySQL 用例文件 `tests/integration/test_payment_query.py` 五条：列表筛选与稳定排序（含分页、空结果与同一时刻按编号降序）、视图姓名的三种取值、账号停用后显示不变、明细权限与编号错误、`get_by_order` 与销售订单详情带姓名；账号与档案的关联行用 SQL 直接插入——账号服务不给员工账号建关联，这里测的是读取路径的显示规则。`test_sales.py` 的售卡与售课包用例各加 `member_name`、`operator_name` 两条断言。
- **验证**：`python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py`：Ran 9 tests，OK；`pytest`（8 个改动的单元文件，`tests/unit/db/` 四个与 `tests/unit/` 四个）`-q`：193 passed；`pytest tests/unit -q -k "payment or report or sale or product or sell"`：483 passed, 1079 deselected；`pytest tests/contracts tests/api -q`：174 passed；`pytest tests/integration/test_payment_query.py tests/integration/test_sales.py tests/integration/test_reports.py -q --collect-only`：26 collected（新文件 5 条）。MySQL 用例已收集、尚未在真实 MySQL 上运行，结果另行回填。

### [2026-12-10] 产品启停修正并入开发分支：合并提交核对与全套结果
- **环境**：本地是 Windows 11，独立工作树（分支 `fix/product-set-active-by-kind`），用主检出的虚拟环境解释器在工作树根目录运行；本机无 MySQL，全套在专用测试环境（真实 MySQL）上运行，被测提交 `ba3ecaa`。
- **合并核对**（合并提交 `ba3ecaa`，父提交 `f60f41c` 与 `57608a4`）：相对开发分支的差异是 4 个文件（51 行新增、2 行删除）；除两份冲突的开发记录外，其余文件与不手工解冲突的合并结果逐字节相同。合并后开发日志 162 条（本分支一侧 154、另一侧 161、合并基 153），测试笔记 164 条（151、163、150），都等于两边之和减合并基；两边条目的先后都是合并结果的子序列，没有重复标题。
- **本地结果**（`ba3ecaa`）：`pytest tests/unit/test_product_cli.py -q -p no:cacheprovider` 51 项通过；`pytest tests/unit/test_product_logic.py tests/unit/test_gym_card_product_service.py tests/unit/test_lesson_package_product_service.py -q -p no:cacheprovider` 147 项通过；`pytest tests/contracts tests/api -q -p no:cacheprovider` 178 项通过；`python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；三份开发记录的格式检查无输出、退出码 0。
- **全套结果**（`ba3ecaa`，专用测试环境，命令 `python -B -X utf8 -m src.cmd.test all --config config.test.json`，没有设置 `PYTEST_ADDOPTS`，没有筛选参数）：收集 2379 项，2378 项通过、1 项失败，201 条警告，1080.73 秒。失败的是已知基线 `test_mysql_cli_reaches_login_and_exits`（周期任务回调仍是占位）。报告文件名 `20261210-010316-product-active-ba3ecaa.log`。

### [2026-12-10] 产品启停按查到的产品种类判断赠送状态：新增单元用例与本地结果
- **环境**：本地是 Windows 11，独立工作树（分支 `fix/product-set-active-by-kind`，基于开发分支 `17f959d`），用主检出的虚拟环境解释器在工作树根目录运行。
- **用例的改动**：`tests/unit/test_product_cli.py` 新增两条——「入口选期限卡、编号是次卡」的用例守住销售状态照常提交、不调用赠送状态变更、输出里不出现「销售状态已单独提交」；「入口选次卡、编号是期限卡」的用例守住销售状态提交后仍进入赠送状态询问，按停售与停止赠送提交并展示「允许赠送：否」。既有卡产品启停五条用例与课包启停两条用例保持不变。
- **先加用例后改实现**：只加用例时 `pytest tests/unit/test_product_cli.py -q -p no:cacheprovider` 是 2 failed、49 passed，失败的正是两条新用例（前者在赠送状态询问处输入耗尽 StopIteration，后者赠送状态变更未被调用）；改完实现后同一命令 51 项通过。
- **本地结果**（并入开发分支之前，提交 `f60f41c` 的内容上）：`pytest tests/unit -q -p no:cacheprovider -k product` 238 项通过、1446 项被排除；`unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；三份开发记录的格式检查无输出、退出码 0。

### [2026-12-10] 会员归档叠放到器械管理分支之后的全量验证与类名冲突修正的验证

- **环境**：Windows 11，独立工作树（分支 `feat/web-member-archive`）；后端替身测试、Vitest 与生产构建在本机运行，浏览器用例用模拟响应、不连数据库。
- **叠放后的全量结果（合并提交 `4cf38446`，叠放到器械管理的 `69ef7b1` 上）**：工作树根目录 `pytest tests/contracts -q -rs -p no:cacheprovider` 15 项通过；`pytest tests/api -q -rs -p no:cacheprovider` 285 项通过；`frontend/` 下 `npx vitest run` 39 个文件 663 项通过；`npm run build` 通过；全量浏览器用例 169 项里 167 项通过、2 项失败：会员详情页管理员态 1024 宽「归档与恢复按钮互不重叠」，器械详情页 390 宽「三枚动作按钮等宽占满列」。
- **定位**：两个页面的动作容器用了同一个类名 `.detail-actions`。器械的规则在样式表中段（固定宽 160px，1024～1151 宽三等分，719 以下按钮占满列宽），会员的规则在文末（单列网格、按钮最小宽 120px）；叠放后两套规则同时作用于两个页面，两条失败用例分别在两个页面上，失败的都是动作按钮的布局。
- **修正**：会员侧的类名改成 `.member-detail-actions`，两套规则各只作用于自己的页面。
- **修正后的结果（本提交）**：`npx vitest run tests/unit/member-archive.test.ts tests/unit/equipment-detail-page.test.ts` 59 项通过；全量 `npx vitest run` 39 个文件 663 项通过；`npm run build` 通过；全量浏览器用例 `PLAYWRIGHT_CHANNEL=msedge npx playwright test --workers=1` 169 项通过、0 失败（用时 4.0 分钟）。
- **专用测试环境结果沿用**：沿用被测提交 `d590271` 的全套结果。叠放头 `4cf38446` 上，命令行入口与依赖 MySQL 的测试的依赖闭包（155 个模块）与被测提交逐个相同，其余目录没有差异；本提交只改前端目录下的文件与开发记录，不在这两个命令比较的范围里。

### [2026-12-10] 器械第二轮独立审计（页面与测试部分）修正后的全量验证

- **环境**：Windows 11，独立工作树（分支 `feat/web-equipment-r6`，已并入 dev `a60f307` 与文档勘误分支的最终头 `818a33a`）；后端替身测试、Vitest 与生产构建在本机运行，浏览器用例用模拟响应、不连数据库；前端命令在 `frontend/` 目录串行运行。
- **用例的改动**：`equipment-fault-report-page.test.ts` 的「整页刷新拦截」一条补上结果面板的一段（挂载前先清掉上一段留下的待核实记录，否则页面会接管它并自动核实，直接进入结果面板）；`equipment.spec.ts` 的「核实返回 409」一条把提交报修的 503 替身改成带请求编号的写法；`equipment-detail-page.test.ts` 一条用例的标题去掉后半句。三处都只改测试，用例条数不变（报修页单元测试 44 条、详情页单元测试 45 条、浏览器用例 161 条）。
- **变异核对**：把报修页的整页刷新拦截临时改成结果面板下也拦截，报修页单元测试 44 条里只有「整页刷新拦截」一条失败（1 失败、43 通过），失败在补上的那段断言上；核对后页面文件恢复成提交里的内容。
- **验证**（提交 `4d35218`）：工作树根目录 `pytest tests/contracts -q -rs -p no:cacheprovider` 15 项通过；`pytest tests/api -q -rs -p no:cacheprovider` 269 项通过；`frontend/` 下 `npx vitest run` 38 个文件 649 项通过；`npm run build` 通过；全量浏览器测试 161 项通过、0 失败（按文件：`accounts.spec.ts` 16、`design-system.spec.ts` 55、`equipment.spec.ts` 43、`member-create.spec.ts` 9、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7）。本条所在的提交只改文档，代码与测试逐字相同。
- **专用测试环境结果沿用**：沿用被测提交 `d590271` 的全套结果。命令行入口与依赖 MySQL 的测试的依赖闭包（155 个模块）与被测提交逐个相同，修正提交相对它的差异只在前端目录、文档与不依赖数据库的替身路由测试、单元测试、合同测试里。

### [2026-12-10] 器械报修页独立审计修正的验证与两次并入后的合并结果复核

- **环境**：Windows 11，独立工作树（分支 `feat/web-equipment-r6`）；后端替身测试、Vitest 与生产构建在本机运行，浏览器用例用模拟响应、不连数据库；前端命令在 `frontend/` 目录串行运行。
- **用例的改动**：`equipment-fault-report-page.test.ts` 由 39 条补到 44 条，新增提交收到 401（记录保留，进待核实面板，不自动核实）、核实收到 401（记录保留，面板说明不变，不记成暂时无法查询）、待核实面板里「按原内容重试」在途时面板说明说的是重新提交、重试在途时请求被取消（面板收起、表单可编辑，描述与已保存的记录都保留）、同一路由内换到另一件器械（描述有内容时先确认，继续填写留在原器械，放弃后切换并清空描述）；三处断言加强（再次提交的请求编号与上一次不同，两处核实参数断言为提交带出的请求编号）。`equipment-api.test.ts` 的用例「报修页的路由模式串与待核实登记用的常量逐字相同」加一条断言，把路由声明里报修页的路径与常量比较。
- **变异核对**：在 `frontend/` 的导出副本里逐处还原小修正的三处页面改动（去掉重试在途时的面板说明分支、去掉取消分支里复位面板的一行、去掉核实 401 时回到等待状态的一行），两个文件 55 项里分别只有对应用例失败（各 1 失败、54 通过）：「待核实面板里「按原内容重试」在途时，面板说明说的是重新提交，不是核实」「待核实面板里「按原内容重试」在途时请求被取消：面板收起、表单可编辑，描述与已保存的记录都保留」「核实收到 401：记录保留，面板说明不变，不记成暂时无法查询」。副本用后即弃，工作树源码没有改动。
- **验证**（提交 `1851181`，产品代码与浏览器用例的最终版本）：工作树根目录 `pytest tests/api -q -rs -p no:cacheprovider` 269 项通过；`frontend/` 下 `npx vitest run` 38 个文件 649 项通过；`npm run build` 通过；全量浏览器测试 161 项通过、0 失败（按文件：`accounts.spec.ts` 16、`design-system.spec.ts` 55、`equipment.spec.ts` 43、`member-create.spec.ts` 9、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7）。并入文档勘误分支最终头之后的头 `4d96335` 上重跑：`pytest tests/contracts -q -rs -p no:cacheprovider` 15 项通过（含随并入对象进来的查询参数声明守卫 3 项），其余各项与上面相同。本条所在的提交只改文档，代码与测试逐字相同。
- **并入开发分支的合并核对**（`dec74d3`，父提交 `ef16d59` 与 dev `a60f307`，合并基 `57608a4`）：冲突文件四个。后端合同的合并结果相对 dev 的三处改动与本分支自己的改动逐块相同，17.2 现状句里两侧各追加的一句都在；Web 入口的路由注册两侧各加的导入与注册都在、没有重复。三份开发记录以 dev 的版本为底，相对 dev 只有新增行（设计决策 49 行、开发日志 121 行、测试笔记 145 行），条目数 125 / 183 / 185；功能清单相对 dev 只有 FE-EQ-01～07 七行不同。
- **并入文档勘误分支最终头的合并核对**（`4d96335`，父提交 `1851181` 与 `818a33a`，合并基 `a60f307`）：冲突文件两个（设计决策、开发日志）。合并提交与 git 自动合并的结果相比没有多删的非空行；后端合同由 git 自动合并，相对并入对象的三处改动与本分支自己的改动逐块相同，相对本分支的改动与并入对象相对合并基的 11 处改动逐行相同；`frontend/`、`src/web/`、`tests/api/` 逐字节不变。三份开发记录相对并入对象只有新增行（49 / 121 / 145 行），条目数 126 / 189 / 186；两边同名而正文不同的 22 条（并入对象更正过正文、本分支没改过）全部取并入对象的正文。
- **专用测试环境结果沿用**：沿用被测提交 `d590271` 的全套结果。依据是命令行入口与依赖 MySQL 的测试的依赖闭包（155 个模块）与被测提交逐字相同，且 `frontend/`、`docs/`、`src/web/`、`tests/api/`、`tests/unit/`、`tests/contracts/` 之外没有差异（两次并入带来的改动只落在这些目录里）。

### [2026-12-10] 合同勘误分支并入开发分支：合并提交核对与全套结果的沿用
- **环境**：本地是 Windows 11，独立工作树（分支 `docs/contract-errata`），用主检出的虚拟环境解释器在工作树根目录运行。
- **处理**：并入开发分支的头 `57608a4`。冲突两个文件：设计决策与开发日志，两边都在小节顶部新增条目，两边条目都保留，本分支的条目在前。两个方向核对：开发日志合并后 166 条、设计决策合并后 120 条，都等于两边之和减合并基；两边条目的先后都是合并结果的子序列，没有重复标题。其余文件自动合并，与不手工解冲突的真实合并结果里同路径的文件逐字节相同；合同里会员列表关键词上限一句两个分支加了同一句，合并后只有一行。
- **命令**：`pytest tests/contracts tests/api -q -p no:cacheprovider`；`python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py`；`pytest tests/contracts/test_web_query_declaration.py -q -p no:cacheprovider`。
- **结果**：第一条命令 181 项通过；合同单元测试 9 项通过；第三条命令 3 项通过。本分支相对开发分支只改文档、新增一个合同测试文件，命令行入口的导入闭包与开发分支相同；开发分支这个头相对全套被测的提交 `d590271` 只多一个只改测试笔记的提交（`1df099d`，头是它的合并提交），文档目录之外没有差异，沿用该提交的全套结果（收集 2377 项，2376 项通过、1 项是已知失败）。新增的合同测试文件不在被测提交里，本机单独运行。

### [2026-12-10] 课程标签分支重组后的两次合并核对与并入开发分支之后的全套结果
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/api-course-tags`）；本机无 MySQL，全套在专用测试环境（真实 MySQL）上运行，被测提交 `6dc465b`（并入开发分支 `57608a4` 并补用例之后的头）。
- **合入预约分支（合并提交 `1ed2391`，七个文件手工解冲突）**：相对预约分支的最终提交 `3667719`，差异恰好是课程标签分支自己的 9 个文件（388 行新增、5 行删除）；相对本分支一侧的差异恰好是预约分支带来的内容；除七个冲突文件外的 440 个文件与不手工解冲突的合并结果逐字节相同。两份开发记录的条目数等于两边之和减合并基（开发日志 161 条、测试笔记 162 条），两边的先后都是合并结果的子序列。功能清单相对 `3667719` 只有 TAG-01～03 三行的开发备注一格不同。本地结果：`pytest tests/contracts tests/api -q -p no:cacheprovider` 207 项通过；`pytest tests/unit -q -p no:cacheprovider -k course_tag` 56 项通过。
- **并入开发分支（合并提交 `24be536`）**：没有冲突，结果与只读预演的树相同；另一侧带来的 4 个文件相对两个父提交的差异都对得上，两份开发记录合并后的条目数是 162 与 164。
- **补用例之后的本地结果（`6dc465b`）**：`pytest tests/api/test_course_tags.py -q -p no:cacheprovider` 30 项通过；`pytest tests/contracts tests/api -q -p no:cacheprovider` 208 项通过；合同单元测试 9 项通过。
- **全套结果（`6dc465b`，专用测试环境 `all` 模式）**：收集 2407 项，2406 项通过、1 项失败、201 条警告，1153.26 秒。失败的是已知基线 `test_mysql_cli_reaches_login_and_exits`（周期任务回调仍是占位）。课程标签的三个测试文件全部通过：替身路由测试 30 项、单元 56 项、集成 10 项。服务器报告文件名 `20261210-004259-course-tags-rebuilt-6dc465b.log`。

### [2026-12-10] 课程标签接口的提交结果未知用例与并入开发分支之后的本地结果
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/api-course-tags`），用主检出的虚拟环境解释器在工作树根目录运行。
- **用例的改动**：`tests/api/test_course_tags.py` 新增 `test_add_reports_unknown_outcome`：替身在新增标签时抛出不带编号的 `OutcomeUnknownError`，断言状态码 503、`action` 为 `verify`、`errorType` 为 `OutcomeUnknownError`、两个编号为 `null`、消息是合同固定的一句、异常自带的消息不在响应里。既有的 29 条用例保持不变。
- **否定自查**：在导出副本里把统一错误处理中提交结果未知的状态码与动作临时改成 500 与 `exit`，这条用例失败于 `assert response.status_code == 503`；副本用后即弃，工作树源码没有改动。
- **本地结果**：`pytest tests/api/test_course_tags.py -q -p no:cacheprovider` 30 项通过（原有 29 项加新增 1 项）；`pytest tests/contracts tests/api -q -p no:cacheprovider` 208 项通过；`unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；开发记录格式检查无输出、退出码 0。

### [2026-12-10] 器械页面自动审计修正的验证

- **环境**：Windows 11，独立工作树（分支 `feat/web-equipment-r6`）；后端替身测试、Vitest 与生产构建在本机运行，浏览器用例用模拟响应、不连数据库；前端命令在 `frontend/` 目录串行运行。
- **用例的改动**：`equipment-fault-report-page.test.ts` 新增 4 条、改写 1 条（详情读取失败而核实查到时结果面板与读取失败提示同时可见；详情读取失败且核实 404 时待核实面板可用；按原内容重试被 409 拒绝时记录保留并在再查 404 后恢复重试入口，这一条由原先断言记录被清除的用例改写；全局跳转不弹离开确认；整页刷新拦截），`equipment-detail-page.test.ts` 新增 6 条（报废在途、完成维修在途时「修改资料」是禁用按钮；报废、完成维修、待核实面板里的重新提交三处迟到的结果未知让器械查询缓存失效；迟到的明确拒绝不失效），`equipment-create-page.test.ts` 与 `equipment-edit-page.test.ts` 各新增 2 条（全局跳转不弹离开确认、整页刷新拦截），`shell.test.ts` 改 1 条（处理页只隐藏自己会接管的记录，别的记录照常显示），`form-components.test.ts` 的挂载补入参并新增 1 条（判定为当前页面会接管的记录不显示，其余照常显示）。`equipment.spec.ts` 新增 5 条、共 43 条：刷新后详情读取失败而核实查到、详情读取失败且核实 404、按原内容重试被 409 拒绝、器械 7 的报修页仍显示器械 6 的待核实横幅、报修表单有内容时整页刷新先确认；「修改资料」那条扩展为提交在途与待核实两种状态。报修的 503 模拟改为从请求体取 `requestId` 填进响应体（依据后端合同：结果未知的响应同时带提交的 `requestId`），核实 404 的 `errorType` 改为 `NotFoundError`。
- **变异核对**：把报修页模板里结果面板的显示条件临时改回依赖器械详情，`equipment-fault-report-page.test.ts` 的「接管了待核实记录而详情读取失败、核实查到：结果面板与读取失败提示同时可见，记录清除」失败（1 失败、38 通过）；把提交函数里重试被 409 拒绝的分支临时改回清记录，同一文件的「核实 404 后按原内容重试被 409 拒绝：记录保留、面板显示拒绝原句并收起重试；再查一次 404 后重试入口重新出现」失败（1 失败、38 通过）。两处均已改回，改回后该文件 39 项通过。
- **验证**（提交 `8a1d8be`，产品代码与浏览器用例的最终版本）：工作树根目录 `pytest tests/api -q -rs -p no:cacheprovider` 239 项通过；`frontend/` 下 `npm run build` 通过；全量浏览器测试 161 项通过、0 失败（按文件：`accounts.spec.ts` 16、`design-system.spec.ts` 55、`equipment.spec.ts` 43、`member-create.spec.ts` 9、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7）。全量 Vitest 首次运行 38 个文件 643 项，641 项通过、2 项失败：`form-components.test.ts` 里待核实横幅的两条用例直接挂载组件，没有传横幅改为逐条过滤后新增的 `isHandled` 入参（修正时只运行了相关的 6 个单元测试文件，全量运行才暴露）。提交 `0f149e6` 补上入参并新增一条用例后重跑全量 Vitest：38 个文件 644 项通过。该提交只改这一个单元测试文件，产品代码与浏览器用例文件和 `8a1d8be` 逐字相同。本条所在的提交只改文档，代码与测试逐字相同。

### [2026-12-10] 报修请求编号修正的验证（路由补参数、核实入口与报修页重写）

- **环境**：Windows 11，独立工作树（分支 `feat/web-equipment`）；后端替身测试、Vitest 与生产构建在本机运行，浏览器用例用模拟响应、不连数据库；前端命令在 `frontend/` 目录串行运行。
- **用例的改动**：`tests/api/test_equipment.py` 新增「替身与真实用例层方法签名一致」的对照用例，报修请求体用例补 `requestId` 与缺字段时的 422 字段断言，新增核实路由的查到、未登录与服务层错误映射用例，结果未知的响应带 `requestId` 而不带 `recordId`。前端 `equipment-fault-report-page.test.ts` 整文件重写（提交前保存记录、按编号核实、按原内容重试、刷新后恢复、账号与器械隔离、卸载后的迟到结果），`equipment.spec.ts` 改写 5 条原先按器械状态核对的用例（自动核实查不到、再查失败、按原内容重试、核实 409 回表单、再查进行中只显示查询中），新增 1 条待核实横幅用例，另 2 条补请求体 `requestId` 断言。
- **变异核对**：接口适配的请求体去掉 `requestId`，接口用例「报修、完成维修与报废各自发到资源路径下；完成维修带器械与维修记录两个编号；按请求编号查报修用 GET」失败；「按原内容重试」改成生成新编号，页面用例里断言「重试的请求体与首次完全相同」的那条失败。两处均已改回，改回后全量 Vitest 重跑通过。后端部分另做两轮变异核对，均由对应的替身用例失败拦住。
- **验证**（均在 `ce0b711`，即并入 dev `57608a4` 的合并提交）：工作树根目录 `pytest tests/api -q -rs -p no:cacheprovider` 239 项通过；`frontend/` 下 `npx vitest run` 38 个文件 629 项通过；`npm run build` 通过；全量浏览器测试 156 项通过、0 失败（`equipment.spec.ts` 38 项）。本条所在的提交只改文档与功能清单，代码与测试逐字相同。
- **并入开发分支的合并核对**：合并提交 `ce0b711` 的父提交是 `7306c36` 与 dev `57608a4`，冲突文件只有开发日志与测试笔记；三份开发记录以 dev 的版本为底、只加入本分支新增的条目，按两个父提交重算后与提交里的文件逐字节相同，相对 dev 只有新增行（设计决策 33 行、开发日志 107 行、测试笔记 130 行）；功能清单逐格对照相对 dev 只有 FE-EQ-01～07 的状态与开发备注（FE-EQ-03 另有验收要点）不同；其余文件与 git 自动合并的结果一致。

### [2026-12-10] 按原请求编号核实与同编号重放的修正提交上的全套结果
- **环境**：Windows 11，独立工作树（分支 `feat/booking`）；本机无 MySQL，全套在专用测试环境（真实 MySQL）上运行，被测提交 `d590271`。
- **处理**：修正改了 `src/services/booking_service.py`，它在命令行入口与依赖 MySQL 的测试的依赖闭包内，并入会员列表关键词上限分支之后的全套结果（被测提交 `109f55e`）不能沿用，所以在修正提交上重跑全套。
- **命令**：专用测试环境，`all` 模式（`python -B -X utf8 -m src.cmd.test all --config <专用测试配置路径>`）。
- **结果**：收集 2377 项，2376 项通过、1 项失败，用时 1171.67 秒。失败的是 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`，原因仍是周期任务回调占位，属于 `AGENTS.md`「测试环境」写明的已知项。报告：`20261209-233851-booking-vis-d590271.log`。

### [2026-12-10] 按原请求编号核实与同编号重放的可见范围：新增单元用例与本地结果
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/booking`），用主检出的虚拟环境解释器在工作树根目录运行。
- **用例的改动**：新增两条单元用例，共用一个「账号被换绑后」的身份常量（账号编号不变、仍是原操作者，会员档案换成 2）。`test_verify_hides_result_from_relinked_owner` 守按原请求编号核实：换绑后的原操作者得到与不可见一致的 `NotFoundError`；`test_cancel_replay_hides_result_from_relinked_owner` 守取消的同编号重放：同样拒绝，且课包占用未重复释放、请求记录未新增。既有的原操作者照常看到当前结果与照常回放的用例保持不变。
- **先加用例后改实现**：只加用例时 `tests/unit/test_booking_service.py` 实测 87 通过、2 失败，失败的正是两条新用例（均为「DID NOT RAISE NotFoundError」）；改完实现后同一命令 89 通过。
- **本地结果**：`pytest tests/unit -k "booking or member or course_session or cancellation"` 472 通过、1455 未选中；`pytest tests/contracts tests/api` 178 通过；`unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；开发记录格式检查无输出。
- **专用测试环境**：结果记在同日随后的全套记录里。

### [2026-12-10] 器械分支并入预约分支最终头后的合并结果复核与全量验证

- **环境**：Windows 11，同一独立工作树（分支 `feat/web-equipment`）；前端命令在 `frontend/` 目录串行运行，全量浏览器用例在合并提交上统一复跑（Edge 通道）。
- **处理**：合并提交 `d86c49e` 把预约分支的最终头 `3667719`（已并入 dev `17f959d`）并入本分支，冲突文件只有三份开发记录，按条目集合合并，两侧新增的条目都保留；其余文件自动合并。
- **合并结果核对**：三份开发记录按条目集合重算后与提交里的文件逐字节相同（设计决策 123 条、开发日志 176 条、测试笔记 176 条）；两侧都改过的功能清单逐格对账没有对不上的地方。`docs/architecture/backend.md` 两侧各自的改动行在合并结果里原样保留，但把两个父提交与合并结果按行的多重集合比较时，发现结果比并入侧少 11 个空行：早先并入 dev `17f959d` 的合并提交（`5b20417`）合并这个文件时把全文的连续空行压成了一个，开发分支在章节标题与代码示例前保留的双空行被压成单行。
- **专用测试环境结果**：沿用 `109f55e` 的全套结果（`all` 模式，收集 2375 条，2374 项通过、1 项是已知失败）。合并头相对它只改了前端目录、文档与 `src/web`、`tests/api` 下的文件，其余目录逐字节相同；`109f55e` 运行时导入的 Python 模块（导入闭包）共 155 个，在合并头上内容相同，所以全套结果可以沿用。
- **验证**（均在 `d86c49e`）：工作树根目录 `pytest tests/api -q -rs -p no:cacheprovider` 225 项通过；`frontend/` 下 `npx vitest run` 38 个文件 627 项全部通过；`npm run build` 通过；全量浏览器测试 155 项通过 / 0 失败（约 3.5 分钟：`accounts.spec.ts` 16、`design-system.spec.ts` 55、`equipment.spec.ts` 37、`member-create.spec.ts` 9、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7）。
- **补正**：随后一个只改文档的提交按开发分支的版本补回这 11 处空行，补回后这个文件相对预约分支的最终头 `3667719` 只剩本分支自己的改动（新增 4 行、删除 2 行）。两个文档提交没有改动代码与测试，验证结果沿用。

### [2026-12-10] 预约分支并入会员列表关键词上限分支之后的合并提交与全套结果
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/booking`），用主检出的虚拟环境解释器在工作树根目录运行；全套在专用测试环境（真实 MySQL）上运行，被测提交 `109f55e`（并入会员列表关键词上限分支的最终提交 `8cc3bbe` 之后的合并提交，合并基 `17f959d`）。
- **合并提交**：`109f55e` 并入会员列表关键词上限分支（PR #73）的最终提交 `8cc3bbe`。冲突四个文件：三份开发记录两边条目都保留；`tests/api/test_members.py` 两边各自改了同一行导入（本分支加 `LessonPackageNotEligible`，另一侧加 `InvalidInputError`），两个名字都保留。其余文件自动合并；会员服务的列表关键词长度上限校验与它的单元用例、接口用例随该分支带入，本分支没有新的功能改动。
- **合并提交的差异核对**：合并结果相对两个父提交各做一次比较（增删行按多重集合，开发记录按条目）。相对本分支的 `c7f62a0`，只多出另一侧带入的内容；相对另一侧的 `8cc3bbe`，只多出本分支的内容。开发日志有一处错位：顶部两条同日条目（本分支的「取消课次回放前核对三项」与另一侧的「会员列表关键词加上长度上限」）都以「遗留问题：无。」结尾，冲突块把这一行留在块外，解决冲突后这一行成了下一条的末行，上一条少了它；记录格式检查没有报出来，是按条目逐条比较时发现的。其后的提交 `939d4a5` 补回这一行，补回后三份记录的条目逐条等于各自一侧的父提交，条目数等于两边条目数之和减去合并基的条目数（设计决策 119、开发日志 160、测试笔记 160，不含本条），没有重复标题，两边条目的先后次序都是合并结果的子序列。
- **合并提交上的本地验证**：`unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；`pytest tests/contracts tests/api -q -p no:cacheprovider` 178 项通过（并入前 176，另一侧带入 2 条）；`pytest tests/unit/test_member_service.py -q -p no:cacheprovider` 63 项通过。
- **模块比对**：相对上一次被测的合并提交 `2bcbb18`，改动的 Python 文件 3 个：`src/services/member_service.py`（命令行入口与依赖 MySQL 的测试的依赖闭包内），`tests/api/test_members.py` 与 `tests/unit/test_member_service.py`（闭包外）；数据库输入没有变化，建表脚本没有改动。导入闭包有变化，所以全套在合并提交上重跑。其后的 `939d4a5` 与本条所在的提交只改开发记录，闭包与 `109f55e` 相同（155 个模块），全套结果沿用。
- **命令**：专用测试环境的 `all` 模式（`python -B -X utf8 -m src.cmd.test all --config <专用测试配置路径>`）。
- **全套**：收集 2375 条，2374 passed、1 failed、201 warnings，1224.49 秒；服务器报告文件名 `20261209-220240-booking-mkw-109f55e.log`。唯一失败是 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`，即 `AGENTS.md`「测试环境」写明的已知基线项（周期任务回调占位），不是本分支引入。本分支的三个集成文件在该次全部通过：`test_bookings.py` 18 项、`test_course_cancellation.py` 9 项、`test_course_sessions.py` 14 项。

### [2026-12-10] 预约分支并入权益命令行分支之后的合并提交与全套结果
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/booking`），用主检出的虚拟环境解释器在工作树根目录运行；全套在专用测试环境（真实 MySQL）上运行，被测提交 `2bcbb18`（并入开发分支 `17f959d` 之后的头，合并基 `94f5134`）。
- **合并提交**：`2bcbb18` 并入开发分支的 `17f959d`，其中已含建档页刷新拦截、共用组件与权益命令行三个分支的合并。冲突五个文件：三份开发记录两边条目都保留；`src/db/booking_repo.py` 里 `has_open_for_package` 是两个分支各自新增的，两边只差说明里的一行，取开发分支的那一行，本分支新增的 `lock_view` 保留；`tests/unit/db/test_booking_repo.py` 也是两个分支各自新建的，两边新增的用例都保留，本分支的替身会话改名 `_RowSession`，以免与开发分支的同名类冲突。其余文件自动合并。
- **合并提交的差异核对**：合并结果相对两个父提交各做一次比较。相对本分支的 `5e22f81`，只多出开发分支带入的内容和预约仓储的那一行说明、测试文件的首行说明与替身会话改名；相对开发分支的 `17f959d`，只多出本分支的内容和测试文件的首行说明、改名与去掉的一行重复导入。预约仓储的 `has_open_for_package` 在合并结果里签名与方法体同两个父提交，只有说明取开发分支的版本。三份记录的条目数等于两边条目数之和减去合并基的条目数（设计决策 118、开发日志 159、测试笔记 155，不含本条），没有重复标题，两边条目的先后次序都是合并结果的子序列。
- **合并提交上的本地验证**：`unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；`pytest tests/contracts tests/api -q -p no:cacheprovider` 176 项通过；`pytest tests/unit/db/test_booking_repo.py -q -p no:cacheprovider` 18 项通过；`pytest tests/unit -q -p no:cacheprovider -k "cli or menu or booking or reservation or course or session or entitlement or app"` 820 项通过、1103 项未选中。
- **模块比对**：相对合并前的头 `5e22f81`，改动的 Python 文件 16 个。其中命令行入口与依赖 MySQL 的测试的依赖闭包内 10 个（`src/app.py`、`src/db/booking_repo.py`、`src/db/sale_item_repo.py`、`src/logging/events.py`、`src/logic/entitlement_logic.py`、`src/services/entitlement_query_service.py`、`src/ui/cli/formatters.py`、`src/ui/cli/handlers/product.py`、`src/ui/cli/menus.py`、`tests/integration/test_entitlements.py`），闭包外 6 个都是开发分支带入的单元测试文件；数据库输入没有变化，建表脚本没有改动。闭包共 155 个模块。
- **命令**：专用测试环境的 `all` 模式（`python -B -X utf8 -m src.cmd.test all --config <专用测试配置路径>`）。
- **全套**：收集 2371 条，2370 passed、1 failed、201 warnings，938.79 秒；服务器报告文件名 `20261209-203505-booking-dev17f959d-2bcbb18.log`。唯一失败是 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`，即 `AGENTS.md`「测试环境」写明的已知基线项（周期任务回调占位，标准错误输出里多了「后台任务执行失败」），不是本分支引入。

### [2026-12-10] 取消课次回放核对的单元用例、变异核对与三个集成文件的专用测试环境结果
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/booking`），用主检出的虚拟环境解释器在工作树根目录运行；集成用例在专用测试环境（真实 MySQL）上运行，被测提交 `46956dc`。
- **用例的改动**：新增五条单元用例守住回放前的核对。同编号记录是别的操作、别的账号、别的课次时在预查处拒绝（`test_cancel_session_reused_id_of_other_operation_rejected_before_candidates`、`…_of_other_actor_…`、`…_of_other_session_…`）；并发冲突后读到别的请求的记录时拒绝（`test_cancel_session_1062_record_of_other_request_rejected`），仍读不到记录时按并发提交失败处理（`test_cancel_session_1062_winner_record_missing_maps_to_storage`）。另补一条取消预约的守卫用例（`test_cancel_release_one_condition_miss_detected`）。三个集成文件的课次日期由写死的日历日期改为相对当前时刻的窗口。
- **变异核对（`46956dc`）**：五次各改坏一处实现，每次只跑相关的单元文件。预查处去掉核对、有记录就回放：`tests/unit/test_reservation_logic.py tests/unit/test_booking_service.py` 3 failed, 136 passed，失败的是三条预查处拒绝的用例。共用的判断函数去掉操作者比较：同两个文件 2 failed, 137 passed，失败的是 `test_cancel_session_reused_id_of_other_actor_rejected_before_candidates` 与 `TestCourseCancelSession::test_cancel_session_same_request_actor_mismatch_conflicts`。并发冲突后的回放去掉核对：同两个文件 1 failed, 138 passed，失败的是 `test_cancel_session_1062_record_of_other_request_rejected`。取消预约去掉课包条件更新未命中的守卫：`tests/unit/test_booking_service.py` 1 failed, 86 passed，失败的是 `TestCancelBooking::test_cancel_release_one_condition_miss_detected`。命令行取消课次后的核实提示改回指向预约菜单：`tests/unit/test_booking_cli.py` 1 failed, 21 passed，失败的是 `test_cancel_session_confirms_scope_and_displays_result`。每次变异后用 `git checkout -- <文件>` 还原，`git status --short` 无输出；收尾跑 `pytest tests/unit/test_reservation_logic.py tests/unit/test_booking_service.py tests/unit/test_booking_cli.py -q -p no:cacheprovider` 161 项通过。
- **本地结果（`46956dc`）**：`pytest tests/unit/test_reservation_logic.py tests/unit/test_booking_service.py tests/unit/test_booking_cli.py tests/unit/test_course_logic.py tests/unit/db/test_booking_repo.py tests/unit/db/test_waitlist_repo.py tests/unit/test_course_session_service.py tests/unit/test_course_session_cli.py tests/unit/test_course_session_logic.py tests/unit/test_course_catalog_cli.py tests/unit/test_menu_operations.py -q -p no:cacheprovider` 302 项通过；`pytest tests/contracts tests/api -q -p no:cacheprovider` 176 项通过；合同 `unittest` 9 项通过；三个集成文件 `--collect-only` 收集 41 条；`python -B -X utf8 -m src.cmd.test unit` 1977 项通过、263 项未选中（MySQL 标记）。
- **命令**：专用测试环境的 `mysql` 模式，子集经环境变量传给 pytest：`PYTEST_ADDOPTS="tests/integration/test_bookings.py tests/integration/test_course_cancellation.py tests/integration/test_course_sessions.py" python -B -X utf8 -m src.cmd.test mysql --config <专用测试配置路径>`，三个整文件一起运行。测试入口只接受模式与配置路径、不接受用例路径。
- **第一次运行暴露的问题**：修正提交第一次落地后运行这三个文件，收集 41 条，39 passed、2 failed，265.34 秒，退出码 1。失败的是 `test_cancel_session_candidates_change_reopens`（等待「候选已读取」事件 60 秒超时）与 `test_cancel_session_concurrent_same_request_replays`（线程里抛 `TypeError`：`read_then_wait() takes 3 positional arguments but 4 were given`）。原因：修正给候选读取 `_read_candidates` 增收了 `actor` 参数，而这个文件里两个包装它的替身（`read_then_coordinate`、`read_then_wait`）与对原方法的转调还是三个参数，线程一调用替身就抛异常，前一条用例因此等不到事件。本机没有 MySQL，提交前只做了 `--collect-only`，导入用例不会调用替身，所以没有发现。这个提交还没有推送，把两个替身补上参数后重做提交（其余内容不变，另加这 4 行），最终提交是 `46956dc`。以后改私有方法的签名时，连同用 `monkeypatch.setattr` 包装它的替身一起全仓查找。
- **MySQL 结果（重做后的 `46956dc`）**：收集 41 条，41 passed、0 failed、0 skipped，204.21 秒，退出码 0。服务器报告文件名：重做前 `20261209-171117-booking-fix-r1-12741b3-subset.log`，重做后 `20261209-172705-booking-fix-r1b-46956dc-subset.log`。这是一次子集运行，不是全套；全套在并入开发分支后的最终头上重跑，结果另记。

### [2026-12-10] 会员列表关键词上限并入开发分支之后的子集验证
- **环境**：Windows 11，独立工作树（分支 `fix/member-keyword-limit`）；本机无 MySQL，子集在专用测试环境（真实 MySQL）上运行，被测提交 `2ed9161`（并入开发分支 `17f959d` 的合并提交）。
- **处理**：并入之后，依赖 MySQL 的测试与命令行入口所用到的模块由 148 个变为 149 个，其中 1 个新增、10 个内容不同，都来自开发分支带入的权益查询与作废（会员服务自身的改动只有并入前那一行注释）；全套结果不能直接沿用，按惯例重跑会员相关的两个集成文件，不重跑全套。
- **命令**：`PYTEST_ADDOPTS="tests/integration/test_member_idempotency.py tests/integration/test_member_profile.py" python -B -X utf8 -m src.cmd.test mysql --config <专用测试配置路径>`；本机 `pytest tests/contracts tests/api tests/unit/test_member_service.py -q -p no:cacheprovider`。
- **结果**：专用测试环境 12 项通过、0 失败，54.53 秒，报告 `20261209-202332-memberkw-m2-2ed9161-subset.log`；本机 239 项通过。

### [2026-12-10] 会员列表关键词上限在已推送头上的全套验证
- **环境**：Windows 11，独立工作树（分支 `fix/member-keyword-limit`）；本机无 MySQL，全套在专用测试环境（真实 MySQL）上运行，被测提交 `0035180`（已推送到协作远端的头，比上一条的 `2ed9161` 只多测试笔记的 6 行）。
- **处理**：上一条在并入开发分支之后只重跑了会员相关的两个集成文件，不满足 `tests/README.md`「推送前的数据库测试」对全套结果的要求：并入带来 10 个内容不同的模块，之前的全套结果不能沿用。首轮评审指出后，对同一个提交补跑全套。此后并入开发分支或修正代码之后，导入闭包有变化的提交都先在最终提交上跑全套再推送。
- **命令**：专用测试环境，`all` 模式（`python -B -X utf8 -m src.cmd.test all --config <专用测试配置路径>`）。
- **结果**：收集 2091 项，2090 项通过、1 项失败，用时 1055.01 秒。失败的是 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`，原因仍是周期任务回调占位，属于 `AGENTS.md`「测试环境」写明的已知项。报告：`20261209-212006-memberkw-full-0035180.log`。

### [2026-12-10] 关键词上限理由的措辞更正：比对注释改动前后的字节码
- **环境**：Windows 11，本机；不连接数据库。独立工作树（分支 `fix/member-keyword-limit`）。
- **处理**：`src/services/member_service.py` 的一行注释与开发日志、设计决策各一处，把「更长的关键词匹配不到任何姓名（档案）」改成「更长的关键词没有检索意义」。原说法依赖数据库比较时不忽略任何字符；`members` 表建表时没有指定排序规则，UCA 系排序规则会给软连字符这类字符零权重，所以这句话不严格成立。新说法只依赖姓名自身的长度上限。
- **比对**：源码只改这一行注释，行数不变。改动前后各读一次 `src/services/member_service.py`，用同一个文件路径执行 `compile(源码, 路径, "exec")`，再对结果执行 `marshal.dumps`，两段字节相同。所以这份源码的运行结果不变，数据库结果沿用专用环境在提交 `3c6e266` 上的全套（1959 项通过、1 项已知失败，见同日条目「会员列表关键词上限的用例与变异核对」），不重跑。
- **验证**（数字在本次改动的提交上计得）：`pytest tests/unit/test_member_service.py` 63 项通过，`python -m unittest tests.unit.test_member_service` 63 项通过；`pytest tests/contracts tests/api` 176 项。

### [2026-12-10] 会员列表关键词上限的用例与变异核对
- **环境**：Windows 11，独立工作树（分支 `fix/member-keyword-limit`，基于开发分支）；本机无 MySQL，全套在专用测试环境（真实 MySQL）上运行。
- **处理**：会员列表的关键词去首尾空白后超过 100 字按输入不合法拒绝。`tests/unit/test_member_service.py` 新增 2 条用例：超长关键词在调用仓储之前抛 `InvalidInputError`（消息「搜索关键词最多 100 字」）；恰好 100 字、以及只因首尾空白而总长超过 100 字的关键词原样下传。`tests/api/test_members.py` 新增 2 条用例：路由层不截断关键词；服务层拒绝时返回 422、`action` 为 `continue`、提示原样返回。
- **变异核对**（临时改源码，跑完立刻还原）：把上限阈值临时加 1000 后，`pytest tests/unit/test_member_service.py` 1 项失败、62 项通过，失败的是超长关键词那条用例（`InvalidInputError not raised`）；还原后 63 项通过。
- **验证**（代码提交与记录提交之间只有文档改动，以下数字在提交 `3c6e266` 上计得）：`pytest tests/unit/test_member_service.py` 63 项通过，`python -m unittest tests.unit.test_member_service` 63 项通过；`pytest tests/api/test_members.py` 32 项；`pytest tests/unit/test_member_cli.py tests/unit/test_member_logic.py tests/unit/test_member_conflict_retry.py` 45 项；`pytest tests/contracts tests/api` 176 项；全量单元 `python -B -X utf8 -m src.cmd.test unit` 1738 项通过、222 项按入口排除。
- **MySQL**：专用测试环境在 `3c6e266` 上以 `all` 模式运行全套（`python -B -X utf8 -m src.cmd.test all --config <专用测试配置路径>`），1959 项通过、1 项失败，用时 983.78 秒。失败的是 `test_mysql_cli_reaches_login_and_exits`，原因仍是周期任务回调占位（命令行进程的标准错误输出「后台任务执行失败」），属于已知项。报告：`20261209-162807-memberkw-full-3c6e266.log`。

### [2026-12-10] 通知页说明与用例注释按第二轮独立审计意见修正后的验证

- **环境**：Windows 11，独立工作树（分支 `feat/web-notifications`，已并入 dev `17f959d`）；后端替身测试、Vitest 与生产构建在本机运行，浏览器用例用模拟响应、不连数据库；前端命令在 `frontend/` 目录串行运行。
- **用例的改动**：`notifications-unread.test.ts` 只改末条用例的注释与标题，`notifications.spec.ts` 只改一条用例的标题；断言与用例数不变（单元测试 7 条、浏览器用例 9 条）。
- **验证**（本提交的工作区）：工作树根目录 `pytest tests/api -q -rs -p no:cacheprovider` 184 项通过；`frontend/` 下 `npx vitest run tests/unit/notifications-unread.test.ts` 7 项通过，全量 `npx vitest run` 34 个文件 496 项通过；`npm run build` 通过；`PLAYWRIGHT_CHANNEL=msedge npx playwright test --workers=1 tests/e2e/notifications.spec.ts`（Edge 通道，开发服务器运行在 5173 端口）9 项通过、0 失败。本次只跑了通知页这一个用例文件；全量浏览器用例在并入更新的开发分支版本后重跑。

### [2026-12-10] 通知页登记与未读数用例说明修正后的全量验证

- **环境**：Windows 11，独立工作树（分支 `feat/web-notifications`，已并入 dev `17f959d`）；后端替身测试、Vitest 与生产构建在本机运行，浏览器用例用模拟响应、不连数据库；前端命令在 `frontend/` 目录串行运行。
- **用例的改动**：`notifications-unread.test.ts` 只改说明——删掉第一条用例末尾没有对应断言的两行注释，末条用例的标题改成与断言一致；断言与用例数不变。另把 2026-12-08 合并验证条目里专用测试环境结果的核对说明写成核对的内容。
- **验证**（提交 `57f2276`）：工作树根目录 `pytest tests/api -q -rs -p no:cacheprovider` 184 项通过；`frontend/` 下 `npx vitest run` 34 个文件 496 项全部通过；`npm run build` 通过；`frontend/` 下 `PLAYWRIGHT_CHANNEL=msedge npx playwright test --workers=1`（Edge 通道，开发服务器运行在 5173 端口）118 项通过 / 0 失败（按文件：`accounts.spec.ts` 16、`design-system.spec.ts` 46、`member-create.spec.ts` 9、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`notifications.spec.ts` 9、`schedule.spec.ts` 10、`shell.spec.ts` 7）。本条所在的提交只改文档。

### [2026-12-10] 会员资格查询档案校验与分页类型校验的修正验证
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/entitlement-cli`），用主检出的虚拟环境解释器在工作树根目录运行；本机没有 MySQL，集成用例在专用测试环境（真实 MySQL）上运行，被测提交 `9e70d1f`。
- **用例**：单元用例新增三条——两个列表传 `paging=None` 时抛 `InvalidInputError` 且不进入仓储层，会员资格查询在目标档案不存在时抛 `NotFoundError`（消息「会员不存在」）且不进入卡仓储层；现有会员资格用例的替身补上一份档案。集成用例新增 `test_membership_of_missing_member_not_found`（前台与管理员查不存在的会员编号抛 `NotFoundError`；已有会员没有可用卡返回 `is_member=False`）。
- **命令**：`pytest tests/unit/test_entitlement_query_service.py tests/unit/test_entitlement_logic.py tests/contracts -q -p no:cacheprovider`；`pytest tests/unit/test_product_cli.py -q -p no:cacheprovider`；专用测试环境（真实 MySQL，`mysql` 模式，子集经环境变量 `PYTEST_ADDOPTS` 传给 pytest，`PYTEST_ADDOPTS="tests/integration/test_entitlements.py -q -p no:cacheprovider" python -B -X utf8 -m src.cmd.test mysql --config <专用测试配置路径>`）。
- **本地结果**：第一条命令 88 项通过（修正前 85：服务单元 61 → 64，用例层单元 12 项与合同 12 项不变）；第二条 49 项通过；集成用例本机只收集，9 条（修正前 8 条）。
- **变异核对**（本机，临时改动后还原）：注释掉档案存在性检查后，`test_missing_member_not_found` 失败（`NotFoundError not raised`）；注释掉分页对象的类型判断后，两条 `test_none_paging_rejected` 失败于 `AttributeError: 'NoneType' object has no attribute 'page'`。还原后重跑第一条命令 88 项通过。
- **专用测试环境结果**：`tests/integration/test_entitlements.py` 收集 9 条，9 passed、0 failed、0 skipped，47.31 秒；服务器报告文件名 `20261209-152426-entcli-fix-r1-9e70d1f-subset.log`。改了日期取法的 `test_sell_card_query_void_query` 与 `test_visit_card_membership_and_boundary`，以及新增的 `test_membership_of_missing_member_not_found`，都在这一轮通过。

### [2026-12-10] 权益命令行分支并入销售分支之后的合并提交与全套结果
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/entitlement-cli`），用主检出的虚拟环境解释器在工作树根目录运行；全套在专用测试环境（真实 MySQL）上运行，被测提交 `afbe002`（并入销售分支 `efdd28c` 之后的头）。
- **合并提交**：`afbe002` 并入销售分支的 `efdd28c`，其中已含开发分支 `7d0c26d` 的课表、赠卡规则、账号管理页面与报修请求编号等改动；开发分支随后合并销售功能得到的 `94f5134` 与 `efdd28c` 的树相同，所以这个头已经含有开发分支的全部内容。冲突五个文件：三份开发记录两边条目都保留；`docs/architecture/backend.md` 的 12.3.2、12.3.3、12.3.5 三处「实现状态」段落两侧都改过，按句子合并，两侧的改动都在；`src/ui/cli/handlers/product.py` 的导入表两侧各加一行，两行都保留。其余文件自动合并。
- **合并提交上的本地验证**：`unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；`pytest tests/contracts tests/api tests/unit/test_menu_operations.py -q -p no:cacheprovider` 191 项通过；`python -B -X utf8 -m src.cmd.test unit` 1853 项通过、230 项未选中（MySQL 标记）。
- **模块比对**：相对合并前的头 `6e25a2c`，依赖 MySQL 的测试与命令行入口所用到的模块由 148 个变为 149 个，多出的一个是 `tests/integration/test_equipment_request.py`；另有 18 个内容不同，是 `src/db/connection.py`、`src/db/gym_card_repo.py`、`src/db/lesson_package_gift_rule_repo.py`、`src/logic/equipment_logic.py`、`src/logic/product_logic.py`、`src/logic/sales_logic.py`、`src/models/contracts.py`、`src/services/equipment_service.py`、`src/services/gym_card_product_service.py`、`src/services/lesson_package_product_service.py`、`src/services/sales_service.py`、`src/ui/cli/handlers/equipment.py`、`src/ui/cli/handlers/product.py`、`src/ui/cli/menus.py`、`tests/integration/test_database_init.py`、`tests/integration/test_equipment.py`、`tests/integration/test_gift_rules.py`、`tests/integration/test_sales.py`；建表脚本 `sql/001_initial_schema.sql` 也有改动。合并前的 MySQL 结果是在不包含销售分支这些改动的头上得到的，不能沿用，在这个合并提交上运行全套。
- **命令**：专用测试环境的 `all` 模式（`python -B -X utf8 -m src.cmd.test all --config <专用测试配置路径>`）。
- **全套**：收集 2083 条，2082 passed、1 failed、201 warnings，1140.48 秒；服务器报告文件名 `20261209-113644-entcli-full-r1-afbe002.log`。唯一失败是 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`，即 `AGENTS.md`「测试环境」写明的已知基线项（周期任务回调占位，标准错误输出里多了「后台任务执行失败」），不是本分支引入；本分支的 `tests/integration/test_entitlements.py` 8 条，以及销售、赠卡规则、器械、器械报修的集成文件全部通过。

### [2026-12-10] 共用离开确认第四轮自动审计修正的验证
- **环境**：Windows 11，独立工作树（分支 `refactor/web-shared-components`）；本机无 MySQL。
- **处理**：`shared-leave-guard.test.ts` 新增 1 条用例：`dirty` 为真时发起参数导航（换到同一路由的另一条记录），导航挂起、确认对话框打开后把 `dirty` 置假，再发起只改 query 的更新，断言对话框已关（`confirming` 为假、确认框不在页面上）、第一次导航按「继续填写」了结（没有切到另一条记录）、query 更新已到达（地址栏带上新的 query 且路由参数仍是原记录）。变异核对（临时改源码，跑完立刻还原）：把路由更新守卫临时改回原来的一行写法（只改 query 的更新直接放行、不收场）后，仅新用例失败，失败在「`confirming` 为假」的断言（对话框没收场）；还原后全量通过。
- **验证（提交 `eea5b13`，`frontend/` 目录）**：`npx vitest run` 468 项通过（31 个文件；修正前 467，新增 1 条：`shared-leave-guard.test.ts` 由 13 项变 14 项）；生产构建（`npm run build`，含 `vue-tsc --noEmit`）通过；全量浏览器测试 `npx playwright test` 107 项通过 / 0 失败（按文件：`accounts.spec.ts` 16、`design-system.spec.ts` 44、`member-create.spec.ts` 9、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7，与修正前相同，本分支没有浏览器用例改动）。替身路由测试 `pytest tests/api` 162 项通过（本分支不改 `src`、`tests`，与 dev 相同）。
- **MySQL（真实 MySQL）**：本分支不改 `src`、`tests`、`sql`，依赖 MySQL 的测试所导入的模块与合并提交 `53e5679` 时相同，沿用 dev 自身在专用测试环境的结果，没有重跑。

### [2026-12-10] 共用组件第三轮自动审计修正的验证
- **环境**：Windows 11，独立工作树（分支 `refactor/web-shared-components`）；本机无 MySQL。
- **处理**：三条代码意见各配守护用例。候选表结构断言改为钉住 `.member-picker > .table-block > .sheet > table.data.member-picker__results` 嵌套：去掉结构修正后页面里没有 `.table-block`，两条结构断言失败。干净放行收尾用例把第一次导航设为同一条路由的参数更新（组件不卸载），确认框打开后把 `dirty` 置假再发起第二次更新：修正前 `confirming` 仍为真、对话框留在新记录上，断言（第二次到达目标、对话框已关、第一次导航的 promise 已了结）失败。重复参数用例在测试内现造 `/repeat/:chunks*` 路由：`/repeat/a%2Fb` 的参数解码后是 `['a/b']`（一段），`/repeat/a/b` 是 `['a', 'b']`（两段），旧写法拼成字符串比较会判成相同而直接放行、路由已变，断言（导航挂起、对话框打开、路由没变）失败。
- **验证（提交 `95b1aac`）**：`npx vitest run` 467 项通过（31 个文件；修正前 465，新增 2 条：`shared-leave-guard.test.ts` 由 11 项变 13 项）；生产构建（`npm run build`，含 `vue-tsc --noEmit`）通过。替身路由测试与全量浏览器测试的数字来自同一提交上的复核运行：`pytest tests/api` 162 项通过（本分支不改 `src`、`tests`，与 dev 相同）；全量浏览器测试 107 项通过 / 0 失败（Edge 通道、单 worker，约 1.9 分钟；按文件：`accounts.spec.ts` 16、`design-system.spec.ts` 44、`member-create.spec.ts` 9、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7，与修正前相同，本分支没有浏览器用例改动）。
- **MySQL（真实 MySQL）**：本分支不改 `src`、`tests`、`sql`，依赖 MySQL 的测试所导入的模块与合并提交 `53e5679` 时相同，沿用 dev 自身在专用测试环境的结果，没有重跑。

### [2026-12-10] 共用组件分支并入 dev 的账号管理、销售功能后端与建档页刷新拦截后的验证
- **环境**：Windows 11，独立工作树（分支 `refactor/web-shared-components`）；本机无 MySQL。
- **处理**：并入 dev `47b68d3`，合并提交 `53e5679`；冲突文件 5 个，解法见开发日志同日条目，其余文件自动合并。
- **验证（合并提交 `53e5679`）**：全量浏览器测试 107 项通过 / 0 失败（约 2.2 分钟；按文件：`accounts.spec.ts` 16、`design-system.spec.ts` 44、`member-create.spec.ts` 9、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7），项数与按文件分布和 dev `47b68d3` 相同（两个共用件目前没有页面使用）；`npx vitest run` 465 项通过（31 个文件，比 dev 多 21 项、2 个文件：`shared-leave-guard.test.ts` 与 `shared-member-picker.test.ts`）；生产构建（`npm run build`，含 `vue-tsc --noEmit`）通过；替身路由测试 `pytest tests/api` 162 项通过，与 dev `47b68d3` 相同。
- **MySQL（真实 MySQL）**：本分支不改 `src`、`tests`、`sql`，合并提交相对 dev 只改前端与文档；依赖 MySQL 的测试所导入的模块与 dev `47b68d3` 逐个相同（148 个），沿用 dev 自身在专用测试环境的结果，没有重跑。

### [2026-12-10] 建档页改向后不重复确认的回归用例
- **环境**：Windows 11，独立工作树（分支 `fix/member-create-unload-guard`）；本机无 MySQL。
- **处理**：建档页离开守卫补上提前放行（已确认的离开被全局守卫改向后的那次导航直接放行、不问第二遍）后，`member-create-page.test.ts` 新增 1 条回归用例：去前台会员列表的导航在 `beforeResolve` 被改向到管理员会员列表并扣在自己的 gate 上，确认「放弃」后断言不出现第二个确认框且刷新拦截不拦；在途期间另起一次去会员详情的独立导航（`redirectedFrom` 不是最初确认的目标），断言照旧弹出确认框、刷新拦截恢复。
- **变异核对**（临时改源码，跑完立刻还原）：把提前放行改成恒不命中后，仅新用例失败（第一条断言：改向后打开了第二个确认框）；还原后本文件 28 项通过。
- **验证**：`npx vitest run tests/unit/member-create-page.test.ts` 28 项通过（原 27 项）；全量 `npx vitest run` 444 项通过（29 个文件）；生产构建（含 `vue-tsc --noEmit`）通过；替身路由测试 `pytest tests/api` 162 项通过（以上在提交 `1f25fbf` 与文档改动后的同一树上运行，其后至本文档提交只有文档变更）。

### [2026-12-10] 建档页刷新拦截分支并入 dev 的销售功能后端后的验证
- **环境**：Windows 11，独立工作树（分支 `fix/member-create-unload-guard`）；本机无 MySQL。
- **处理**：分支在首轮自动审计的修正提交之上并入 dev `94f5134`，冲突只有开发日志与测试笔记，两边条目都保留。合并提交对两个父提交各核对一次：对 dev 的差异只有本分支的条目与建档页相关的文件，两份记录都只有插入、没有删改；对本分支的差异只有 dev 带来的内容。并入后 `frontend/` 目录与并入前的 `a1a5746` 逐字相同，`src`、`tests`、`sql` 三个目录与 dev 逐字相同。
- **验证（合并提交 `2eadc29`）**：`npx vitest run` 443 项通过（29 个文件）；生产构建（含 `vue-tsc --noEmit`）通过；替身路由测试 `pytest tests/api` 162 项通过；全量浏览器测试 107 项通过 / 0 失败的结果沿用提交 `07b928e` 上的（按文件：`accounts.spec.ts` 16、`design-system.spec.ts` 44、`member-create.spec.ts` 9、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7；Edge 通道），`frontend/` 目录在 `07b928e`、`a1a5746` 与 `2eadc29` 三个提交上逐字相同。
- **MySQL（真实 MySQL）**：本分支不改 `src`、`tests`、`sql`，并入后三个目录与 dev `94f5134` 逐字相同；依赖 MySQL 的测试所导入的模块与 dev 逐个相同（148 个），沿用 dev 自身的结果，没有重跑。

### [2026-12-10] 建档页离开标记只认已确认导航的用例与变异核对
- **环境**：Windows 11，独立工作树（分支 `fix/member-create-unload-guard`）。
- **处理**：建档页已确认离开的标记复位此前不认目标：`router.afterEach` 与 `router.onError` 收到任何一次导航的失败都复位。独立审计指出，两次都已确认的导航在途时，旧的那次被取代后的失败上报会误清最新一次，新导航在途期间刷新又弹确认框。修正照修改页的设计按目标路由对象识别（离开守卫发问记 `pendingTarget`、确认「放弃」时记 `departureTarget`，失败上报只认直接目标，或被守卫改向后的那次——改向链每一跳的 `redirectedFrom` 都指向最初目标）。单元用例的替身路由加了按路径替换组件的入口：目标页组件换成返回挂起 promise 的懒加载，promise 不落定导航就停在组件加载上（相当于目标页代码块迟迟没加载完），放行时 `resolve` 出组件、加载失败时 `reject`；直接调用 `router.push` 而导航会抛错的地方马上接 `catch`，不留未处理的 rejection。
- **新增用例**：`member-create-page.test.ts` 4 条——两次都已确认的导航在途、旧的那次被取代后才结束（`afterEach` 上报失败）不复位最新一次，新导航在途期间刷新不拦、放行后页面卸载；同样的先后但旧的那次加载抛错（`router.onError` 上报）同样不复位；已确认的导航自己的加载抛错而页面还在时恢复拦截（上报的目标就是记下的那个）；已确认的导航被 `beforeResolve` 改向到 `unavailable`、改向后的导航被 `beforeEach` 中止而页面还在时靠 `redirectedFrom` 认出并恢复拦截（改向本身不上报 `afterEach`，中止的这次才上报，测试守卫用后移除）。另把「只填姓名与只填联系方式各验证一次」拆成两条独立用例：拆分前第一个页面没有卸载、监听还在，去掉只填联系方式一侧的防护原用例仍通过。
- **变异核对**（临时改源码，每项跑完立刻还原，还原后本文件 27 项全过）：识别函数改成恒为真（不认目标）时，两条「两次都已确认」用例失败；去掉 `redirectedFrom` 那一半（只认直接目标）时，仅「守卫改向后失败」用例失败，说明该判断有效；`dirty` 改成只看姓名时，仅「只填联系方式」失败、「只填姓名」通过。
- **验证**：`npx vitest run tests/unit/member-create-page.test.ts` 27 项通过（原 22 项）；全量 `npx vitest run` 443 项通过（29 个文件）；生产构建（含 `vue-tsc --noEmit`）通过；全量浏览器测试 107 项通过 / 0 失败（约 2.2 分钟，用例文件本次未改，按文件：accounts 16、design-system 44、member-create 9、member-detail 6、member-edit 9、members-list 6、schedule 10、shell 7）；`pytest tests/api` 本分支不改 `src`、`tests`、`sql`，与 dev 逐字相同，沿用 dev 的 162 项通过。

### [2026-12-10] 前台课次链接与迟到结果修正的守护用例与反证

- **环境**：Windows 11，独立工作树（分支 `feat/web-booking`）；单元与构建命令在 `frontend/` 串行运行，浏览器测试 Edge 通道、`--workers=1`，开发服务器由测试脚本按工作树起停、运行前核对端口归属。
- **处理**：独立审计发现的三处问题在代码提交 `7ba143b` 一并修正：前台预约办理页表格的课程名改为纯文本（课次详情页路由只允许会员进入）；选会员的资料查询在途时页面卸载后，迟到的返回经作用域销毁标志直接返回，不再 `router.replace` 改写地址栏；课次详情页的预约提交在途时换课次，换课次的监听把提示、按钮状态与确认对话框复位，迟到的续体只做待核实记录的缓存写入与查询失效，不写提示、不动按钮与对话框。
- **守护用例与反证**：`front-bookings-page.test.ts` 新增两条——前台模式下课程名一格是纯文本不是链接；选会员的资料请求用手动控制的 Promise 挂起，卸载页面后再放行返回，断言 `router.replace` / `router.push` 未被调用、地址栏未被改写。`session-detail-page-book.test.ts` 新增一条——预约命令同样挂起，经路由参数换到另一个课次后放行返回，断言上一课次的缓存照常失效、新课次动作区没有「已预约」提示且「预约」按钮可用（挂载桩的 `getSession` 按编号返回两个课次的资料）。三条用例先在未修正的代码上运行确认失败（分别失败在课程名一格存在链接、`router.replace` 被调用一次、新课次动作区出现「已预约」提示条），恢复修正后通过。
- **验证**：提交 `7ba143b` 上（`frontend/` 目录）`npx vitest run` 全量 516 项通过（39 个文件，基线 513 加三条守护用例）、`npm run build` 通过；开发过程中两次带过滤的 `npx playwright test`（`bookings.spec` 9 项、`design-system.spec -g "预约"` 15 项）全部通过；同提交上全量浏览器测试 129 项通过 / 0 失败（按文件：`accounts.spec.ts` 16、`bookings.spec.ts` 9、`design-system.spec.ts` 58、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7；Edge 通道，约 2.2 分钟），替身路由测试 `pytest tests/api` 289 项通过（工作树根目录）。

### [2026-12-10] 预约页面视觉修正的断言与变异核对

- **环境**：Windows 11，独立工作树（分支 `feat/web-booking`，基线 `5a7cff3`）；单元与构建命令在 `frontend/` 串行运行，浏览器测试 Edge 通道、`--workers=1`，开发服务器由测试脚本按工作树起停、运行前核对端口归属。
- **新增断言**：`design-system.spec.ts` 预约两页布局用例的宽度循环从三档改为 1440 / 1024 / 390 / 375 四档，390 / 375 档对六项状态分段逐项量 `scrollWidth - clientWidth`，断言标签单行不被裁切（容差 1px）。另加三组用例：前台两栏的课程列在 1440 / 1366 / 1280 宽列宽不小于 80px、行高 48~72px（量 `tbody td.c-name` 与所在行，读数打进日志）；筛选条 1440 宽起止日期同一行（顶边差不大于 1px）、状态分段与查询按钮组同行、带筛选参数进入时表格位置不动（与不带筛选时比对 `.table-block` 顶边）；课次详情页预约主按钮 1440 宽小于面板宽、390 宽通栏（宽差不大于 1px）。单元用例新增两条：前台未选会员且列表为空的空态文案、会员签到待核实面板写明对象并说明不会重复签到（checkIn 503 `verify` 加 getBooking 404 场景）；前台签到相关断言随按钮文字改为「代签到」，另补必填图例断言。
- **变异核对**：四条布局规则各临时撤一次、跑同一过滤的浏览器用例确认失败、恢复后重跑通过。撤窄屏分段两行三列规则组：前台预约办理页布局 390 / 375 两条失败——撤组连带撤掉了组内的 `min-width: 0`，分段的 78px 起步宽在窄屏生效，六项 468px 撑出横向滚动，失败点落在旧断言「无横向滚动」（scrollWidth 486px 对视口 390 / 375）而不是新断言本身，新断言所在的用例整体失败。定宽列恢复旧值 128 / 112 / 104 / 132：课程列用例失败，1366 宽课程列 57.64px 小于 80px（同一变异下 1440 宽课程列 103.375px，收窄后 187.375px）。撤课次详情页主按钮按内容宽规则：主按钮宽度用例失败，按钮 1128px 通栏、要求小于面板宽 1128px。撤日期限宽与分段起步宽：筛选条用例失败，起止日期顶边差 89px 大于 1px。
- **验证**：提交 `99693d3` 上 `npx playwright test design-system.spec.ts -g "预约|课次详情"` 15 项通过（前台课程列读数：1440 宽 187.375px、1366 宽 141.641px、1280 宽 88.484px，行高均 48px）；提交 `86c8583` 上 `npx playwright test bookings.spec.ts` 9 项通过、`npx vitest run tests/unit/front-bookings-page.test.ts tests/unit/member-bookings-page.test.ts tests/unit/session-detail-page-book.test.ts` 32 项通过（3 个文件）、`npm run build` 通过。全量浏览器用例结果见后续回填。

### [2026-12-10] 候补单元的验证：浏览器两轮、单元类型修复与路由注册顺序

- **环境**：Windows 11，独立工作树（分支 `feat/web-waitlist`）；单元与构建命令在 `frontend/` 串行运行，浏览器测试 Edge 通道、`--workers=1`，开发服务器由测试脚本按工作树起停、运行前核对端口归属。
- **替身路由测试**：提交 `3007ec1` 上 `pytest tests/api` 全量 355 项通过（基线 289，候补路由新增 66）：加入（请求体带请求编号）、按请求编号核实、列表（参数顺序 page、pageSize、status、memberId、sessionId）、详情、退出（无请求体）与人数汇总（无参数），以及权限、分页与错误分支。
- **单元测试**：命令为 `frontend/` 下的 `npx vitest run`。提交 `d78831e` 上全量 555 项通过（43 个文件），覆盖三页交互、退出与加入两个结果未知路径（断言整个流程只发一次写请求、核实只发查询）、待核实记录跨页恢复与满员切换。`npm run build`（含 `vue-tsc --noEmit`）首跑暴露三个测试文件的类型错误（Vitest 不做类型检查，此前未被发现）：`pending-commands` 测试的本地规格表缺 `join_waitlist` 一项；`front-waitlist-page` 测试的错误工厂调用把 `errorType` 错放在 `action` 参数位（运行时行为等价：页面只对 `login`、`exit`、`verify` 有特殊分支）、表单存在性断言在 `get()` 的返回类型上调 `exists()`（应改 `find()`）；`book-dialog` 测试直接调 `wrapper.vm.switchMode`（`defineExpose` 成员不在包装器的静态类型上，改经类型断言的辅助函数调用）。修复后 Vitest 555 项与生产构建均通过（提交 `842fd1d`）。
- **浏览器测试**：命令为 `frontend/` 下的 `npx playwright test --workers=1`（Edge 通道；开发服务器由测试配置自动起停）。提交 `842fd1d` 上两轮运行（运行集覆盖全部 spec 文件 142 项）。第一轮 140 项通过、2 项失败：其一，`bookings.spec.ts` 的满员用例仍在等待「确认预约该课次？」标题，而满员课次打开对话框即候补确认态，用例前提失效，改写为断言直入候补确认且不发预约请求；其二，`waitlist.spec.ts` 的待核实用例里候补创建请求被列表路由以 200 空页应答（多个 `page.route` 匹配同一 URL 时后注册的先匹配，列表的 `/\/api\/waitlist(\?|$)/` 也能匹配裸 POST 路径），2xx 非合同形状被页面按结果未知处理、写请求计数为 0——把列表 route 先注册、创建 route 最后注册。第二轮 142 项全部通过（约 3.4 分钟；按文件：`accounts` 16、`bookings` 9、`design-system` 62（含候补三页 9 项）、`member-create` 8、`member-detail` 6、`member-edit` 9、`members-list` 6、`schedule` 10、`shell` 7、`waitlist` 9）。
- **教训**：列表与创建共用一个路径时，Playwright 的 route 注册顺序就是用例的一部分，注册顺序要写注释说明；单元测试通过不代表类型检查通过，`npm run build` 里的 `vue-tsc --noEmit` 是前端类型检查的正源，页面类改动合入前必须跑构建。

### [2026-12-09] 预约分支并入 dev 后的并线核对与首轮独立审计修正的验证

- **环境**：Windows 11，独立工作树（分支 `feat/web-booking`）；单元与构建命令在 `frontend/` 串行运行，浏览器测试 Edge 通道、`--workers=1`，开发服务器由测试脚本按工作树起停、运行前核对端口归属。
- **并线核对**：预约分支并入 dev `84db674` 的合并提交 `2ae6f96` 上，全量浏览器测试 124 项通过 / 0 失败、全量 Vitest 502 项通过（39 个文件）、替身路由测试 `pytest tests/api` 289 项通过。
- **首轮独立审计修正与新增用例**：并线后按独立审计报告完成首轮修正，代码与测试占三个提交（`1436b88`、`54ffd65`、`15a0a48`）：前台预约办理页左栏选中会员后，右栏记录列表自动带上这位会员的编号筛选并回到第 1 页（地址栏同步，清除选中时去掉筛选，浏览器用例改为断言地址栏与实际发出的列表请求）；预约与取消对话框在提交在途时 Esc 与遮罩点击不再关闭；取消请求在途时不接受第二次取消；前台预约办理页与我的预约页的代签到核实前先确认面板还是同一次操作，签到成功与现状提示带上预约编号；前台预约办理页的离开确认覆盖代签到待核实的面板，页脚写明时间按浏览器时区显示、日期筛选按门店营业时区计算；课次详情页换课次时清空上一课次的预约提示。新增单元用例 9 条：`front-bookings-page.test.ts` 6 条（记录列表跟随选中会员 3 条、代签到入口条件、代签到结果未知、结果未知后离开确认拦下），`book-dialog.test.ts` 与 `booking-cancel-dialog.test.ts` 各 1 条（提交在途时 Esc 与遮罩点击的关闭被拦住），`session-detail-page-book.test.ts` 1 条（预约成功后换课次清空提示）；另有 `navigation.test.ts` 补前台已实现入口的顺序断言、`member-bookings-page.test.ts` 的签到提示断言带上预约编号。
- **验证**：修正过程中带 `bookings` 过滤的浏览器用例 9 项通过；本轮不改 Python，`pytest tests/api` 289 项通过。代码与测试的最终提交 `15a0a48` 上，全量浏览器测试 124 项通过 / 0 失败（按文件：`accounts.spec.ts` 16、`bookings.spec.ts` 9、`design-system.spec.ts` 53、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7；Edge 通道），全量 Vitest 511 项通过（39 个文件，并线基线 502 项加本轮新增 9 条），生产构建（`npm run build`，含 `vue-tsc --noEmit`）通过，`pytest tests/api` 289 项通过。

### [2026-12-09] 预约流程浏览器用例的全量核对与课表旧断言改正

- **环境**：Windows 11 本机，Edge 通道、`--workers=1`，全量 107 项约 2.2 分钟；开发服务器由测试脚本按工作树起停，运行前核对 5173 端口的监听进程归属。
- **用例**：`bookings.spec.ts` 9 条（提交 `1316d41`），覆盖我的预约列表与状态筛选（「全部」不写 `status` 且命中缓存时不重发请求）、课次详情预约成功（请求体与请求编号、成功后缓存失效重取、余位变 0 后按钮消失）、满员与重复预约的拒绝说明显示在对话框内、取消预约确认与结果、预约结果未知待核实面板（自动核实一次、再查一次只发查询、查到后清除记录）、前台选会员后代预约与筛选、前台代取消与代签到、会员签到入口（未开课可取消、进行中可签到、已完成无动作）。`design-system.spec.ts` 同提交追加预约核对项：我的预约页与前台预约办理页在 1440 / 1024 / 390 宽的布局（按宽度循环展开共 6 项）、我的预约页主按钮（空库在空状态卡里、筛选无结果时是次按钮）、预约页对比度（浅色与深色主题下的正文、三种状态徽标、待核实面板与按钮配对）与课次详情页会员预约面板（面板在字段区之后、预约主按钮唯一且文字为「预约」）。
- **发现与处理**：提交 `1316d41` 上全量浏览器测试 107 项里 106 通过，失败的一项是 `schedule.spec.ts` 的「从课表点行进入课次详情，按课次视图渲染并可返回」：该用例断言课次详情页没有可见的主按钮，这是课表功能当时的口径；预约功能在课次详情页给会员加了预约动作区（会员登录、课次已排且未开课时显示「预约」主按钮，满员也显示）后断言过期。只改这一处断言为「有且只有一个主按钮且文字为『预约』」（提交 `1b23881`），预约流程本身由 `bookings.spec.ts` 核对；改后在同一提交上重跑全量浏览器测试 107 项全部通过（按文件：`bookings.spec.ts` 9、`design-system.spec.ts` 52、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7），退出码 0。
- **同提交其他验证**：提交 `1316d41` 上替身路由测试 `pytest tests/api` 218 项通过（11.36 秒），全量 Vitest 419 项通过（34 个文件），生产构建通过（2.61 秒）。

### [2026-12-09] 候补的 MySQL 集成用例与变异核对
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/waitlist`），本机没有 MySQL；集成用例在专用测试环境（真实 MySQL）上运行，命令在该环境检出被测提交后的仓库根目录执行。被测提交 `053acc2`（当时基于预约分支的 `18ec6dc`，尚未并入开发分支）。
- **用例**：`tests/integration/test_waitlist.py` 22 条——17 条串行（入队条件与各类拒绝、退出各状态、列表详情与人数查询的可见范围、递补同事务与失败回滚、没有空位不写入、队首资格失效关闭、核对任务关闭残留候补与单课次失败后继续）与 5 条并发（同号异人并发入队、同会员并发入队、取消预约与普通预约抢空位、两个递补争同一空位、递补与退出并发）；种子数据按建表脚本逐列插入。
- **结果**：`PYTEST_ADDOPTS="tests/integration/test_waitlist.py tests/integration/test_course_cancellation.py tests/integration/test_bookings.py -q -p no:cacheprovider" python -B -X utf8 -m src.cmd.test mysql --config config.test.json` 50 项通过（三个文件依次 22、10、18），215.26 秒；报告文件名 `20261209-004627-wl-main-053acc2-subset.log`。`AGENTS.md`「测试环境」列出的已知基线项 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits` 在这个提交上单独运行通过（1 项，8.66 秒，报告文件名 `20261209-013755-wl-cli-053acc2-subset.log`）：候补核对入口已是实现，周期任务的回调不再是占位。
- **变异核对**：变异对象是以 `053acc2` 为父的临时提交，各只改一个文件，不入分支；每次只跑被守护的那条用例。
  - 入队回放核对去掉操作者与内容摘要的比对：`test_concurrent_join_same_request_conflict` 失败（1 failed、21 deselected，5.18 秒），后到的一方按先到一方的操作记录回放、回读不到自己的候补，以 `StorageError('原请求的候补记录不存在，无法重放结果')` 结束而不是 `ConflictError`。
  - 等待中互斥检查的锁定读改成普通读：`test_concurrent_join_same_member_single_waiting` 失败（5.05 秒），后到的一方沿用等锁前的快照通过了互斥检查，没有抛 `ConflictError`。
  - 预约资格复核去掉容量复核：`test_cancel_vs_booking_race_keeps_waitlist` 失败（5.21 秒），空位已被普通预约占走，候补仍被改成 `promoted`。
  - 去掉同课次已有预约与容量两道检查：`test_concurrent_promotes_single_seat` 仍通过（1 passed，5.22 秒）——第二个递补被排在后面的撞期检查拦下，同样按资格失效关闭、不转正；对 `test_cancel_vs_booking_race_keeps_waitlist` 失败（5.68 秒）。
  - 同课次已有预约、容量与撞期三道检查一起去掉：`test_concurrent_promotes_single_seat` 失败（10.21 秒），第二个递补落到预约表同会员同课次的唯一约束上，以 `StorageError('候补递补失败')` 结束。
  - 递补写事务去掉锁到候补行后的状态判断与转正写入时的状态复核：`test_concurrent_promote_vs_leave_keeps_cancelled` 失败（4.90 秒），已退出的候补被改成 `promoted`。
- **结论**：五条并发用例各自守护的判断点被去掉后都会失败；「两个递补争同一空位」由三道资格检查共同守护，去掉其中一两道时剩下的检查仍然挡住第二个递补，三道一起去掉才落到唯一约束上。

### [2026-12-10] 入场登记两条补充用例的变异核对与验证
- **环境**：Windows 11，同一独立工作树（分支 `feat/web-entry`）；前端命令在 `frontend/` 目录串行运行，全量浏览器用例在提交上统一复跑（Edge 通道）。
- **处理**：提交 `bd54c65` 只改 `entry-register-page.test.ts`，新增两条用例：提交在途时更换会员后迟到的 409 不带进新会员的页面（待核实记录照常清除、表单恢复）；核实在途时更换会员后迟到的 409 不在新会员的页面提示编号被占用（待核实记录照常清除）。
- **变异核对**：临时去掉页面提交分支的会员一致条件，单文件运行只有「提交在途时更换会员」那一条失败（26 条通过）；临时去掉核实分支的会员一致条件，只有「核实在途时更换会员」那一条失败；源码还原后 `git diff --stat -- frontend/src` 没有输出，单文件 27 条全部通过。
- **验证**（均在 `bd54c65`）：工作树根目录 `pytest tests/api -q -rs -p no:cacheprovider` 243 项通过；`frontend/` 下 `npx vitest run` 40 个文件 550 项全部通过（`entry-register-page.test.ts` 27 条）；`npm run build` 通过；全量浏览器测试 121 项通过 / 0 失败（约 2.4 分钟，按文件与 `da173cf` 相同：`accounts.spec.ts` 16、`design-system.spec.ts` 46、`entitlements.spec.ts` 7、`entries.spec.ts` 6、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7）。

### [2026-12-10] 入场登记在途换会员修正的验证
- **环境**：Windows 11，同一独立工作树（分支 `feat/web-entry`，基线为首轮修正后的 `33ace2b`）；替身路由测试在工作树根目录用主检出的虚拟环境解释器运行，前端命令在 `frontend/` 目录串行运行，全量浏览器用例在修正提交上统一复跑（Edge 通道）。
- **处理**：修正提交 `da173cf` 只改前端页面与单元测试（2 个文件，+75/−11）：`confirmed()` 多收命令参数，账号级动作与按会员展示的写入分成两层；`send()` 明确拒绝分支与 `verify()` 的 404、409 分支的表单提示加「页面仍显示这次命令所属会员」的条件。入场页单元用例 22 → 25 条（新增在途换会员三条，一条标题改为与断言一致）。
- **变异核对**：临时去掉 `confirmed()` 的会员一致条件，单文件运行「提交在途时更换会员」失败在 `.entry-outcome` 不存在的断言上；去掉 `verify()` 404 分支的会员一致条件，「核实在途时更换会员」失败在 `.notice--err` 不存在的断言上；源码还原后单文件与全量都通过。
- **验证**（均在 `da173cf`）：工作树根目录 `pytest tests/api -q -rs -p no:cacheprovider` 243 项通过；`frontend/` 下 `npx vitest run` 40 个文件 548 项全部通过（`entry-register-page.test.ts` 25 条）；`npm run build` 通过；全量浏览器测试 121 项通过 / 0 失败（约 2.2 分钟，按文件：`accounts.spec.ts` 16、`design-system.spec.ts` 46、`entitlements.spec.ts` 7、`entries.spec.ts` 6、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7，没有新增或改动浏览器用例）。该提交不改 `src/`、`tests/`、`sql/`，依赖 MySQL 的专用测试环境全套沿用起点 `7e73e7f` 的结果。

### [2026-12-10] 独立审计发现的两处前端缺陷修正与守护用例的失败核对

- **环境**：Windows 11，独立工作树（分支 `feat/web-products`），提交 `00ba723`。
- **处理**：其一，建档页 503 `verify` 带编号后的自动核对原先直接等待按编号读取详情、外面没有 `try`，读取失败（网络错误、5xx、响应形状不对）时异常从提交函数抛出，页面停在「正在查询…」的禁用态；改为回填编号后走本页已有的 `verify()`，失败落到面板已有的「暂时无法查询」说明。其二，列表页没有越界守卫，地址栏页码超出总页数时后端按偏移返回空页，页面显示「还没有产品」；照会员列表页的写法对查询数据加 `watch`（含 `immediate`），落定空结果且页码大于 1 时写回第 1 页。
- **守护核对**：两条新用例先在未修正的源码上运行，均按缺陷现象失败（建档页面板停在未核实态且出现未处理的拒绝错误；列表页地址栏保持第 2 页），恢复修正后通过。
- **验证**：该提交上 `npx vitest run` 全量 35 个文件 504 项通过（较修正前多两条守护用例；产品管理六个文件合计 72 项），`npm run build` 通过。浏览器用例本轮未运行。


### [2026-12-09] 共用离开确认与会员选择器的单元用例、两处修正与全量核对
- **环境**：Windows 11，独立工作树（分支 `refactor/web-shared-components`，基线 dev `21db7a5`）；前端命令在 `frontend/` 目录串行运行。
- **新增用例**：`shared-leave-guard.test.ts` 11 项。在真实的路由实例里经 `RouterView` 挂一个使用 `useLeaveGuard` 的表单页替身，覆盖 `dirty` 为假时直接放行；为真时导航挂起、对话框打开，点“放弃”才离开；调 `resolveLeave(false)`、点“继续填写”、按 Esc 关闭对话框三种都留在原页并复位 `confirming`；`dirty` 为真时离开到登录页（登录失效的全局跳转）与服务不可用页直接放行、`confirming` 保持假；只改 query 的更新直接放行；路径参数变了要走确认；组件卸载时未回答的离开请求按放行结束（另挂一个只注册同一路由的空应用作锚：路由器随最后一个应用卸载会整体重置，把挂起的导航一并取消）；上一次未回答的请求被新请求取代时按“继续填写”收场、只保留最新的一次。`shared-member-picker.test.ts` 10 项。挂载 `MemberPicker`，覆盖提交按钮文字默认“查询”与经 `submitLabel` 改名；编号输入只保留数字；编号非法时显示错误文案且提交按钮禁用，合法后提交发出 `select`；点“搜索会员”调用 `searchMembers`（关键字先去首尾空白，超过 100 个码点按码点截到 100）；搜索期间显示进行状态并禁用搜索按钮；搜索失败显示可重试的错误态，点“重新搜索”再调用一次；没有匹配结果时显示提示语；表单按工作面排布（外层容器、必填图例、编号输入框不带占位符、姓名关键字输入框经 `aria-describedby` 关联帮助文字）；有结果时候选表显示号牌编号、姓名与状态徽标，四个单元格各带列类，点“选择”发出 `select`。两个文件合计 21 项：加入时 18 项，全局跳转放行补 2 项，面板排布补 1 项。
- **两处修正**：全局跳转放行——共用离开确认原先不看目标路由，登录失效时全局处理跳回登录页（`router.replace({ name: 'login' })`）、服务不可用时跳服务不可用页（`{ name: 'unavailable' }`），这两类跳转被守卫挂起，用户点“继续填写”后目标页出不来；代码核对发现（会员资料修改页自己的守卫对这两个路由名直接放行，共用版本没有），改为按目标路由名直接放行并补两条用例。面板排布——面板与既有表单工作面规格不一致（自带内边距与间距、不限宽、没有必填图例），候选表的会员编号是裸数字，窄屏下“选择”按钮落到第二行左对齐，编号输入框的占位符与标签重复；按课程推荐页视觉评审给出的口径修正，结构断言随之改写并新增一条排布用例。
- **验证**：在 `14d5571` 上两个文件单独运行 21 项通过；全量 `npx vitest run` 370 项通过（26 个文件；新增的两个文件共 21 项，其余 24 个文件 349 项）；`npm run build`（`vue-tsc --noEmit` 加生产构建）通过。构建此前失败在 `shared-member-picker.test.ts` 的一处写法：候选表结构断言用 `wrapper.get(...).exists()`，`get` 的返回类型上没有 `exists`，改为 `find(...).exists()` 后通过（提交 `14d5571`）。实现阶段未运行浏览器用例（两个共享件目前还没有页面使用）；本轮不含 Python 改动，实现阶段未运行 `pytest`。复核修正后的新头上全量 370 项通过、构建通过。最终提交 `7712854` 上补跑全量浏览器用例 89 项通过 / 0 失败（Edge 通道、`--workers=1`；两个共享件目前还没有页面使用，这一轮核对的是既有页面不受影响），工作树根目录 `pytest tests/api` 91 项通过。

### [2026-12-09] 建档页刷新拦截分支三次并入 dev 后的全量验证
- **环境**：Windows 11，独立工作树（分支 `fix/member-create-unload-guard`）；本机无 MySQL。
- **处理**：分支先后并入 dev `9c7af33`、dev `84db674` 与 dev `7d0c26d`，每次并入后都在合并提交上重新运行全量检查；三次并线的冲突都只有开发日志与测试笔记，两边条目都保留。每次合并提交都用字符级差异对两个父提交各复核一次：两份记录的条目数等于两个父提交的并集，只有插入、没有删除；最后一次并入后 `src`、`tests`、`sql` 三个目录相对 dev 没有变化。
- **验证（合并提交 `daee275`）**：全量浏览器测试 107 项通过 / 0 失败（按文件：`accounts.spec.ts` 16、`design-system.spec.ts` 44、`member-create.spec.ts` 9、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7；Edge 通道）；`npx vitest run` 438 项通过（29 个文件）；生产构建（含 `vue-tsc --noEmit`）通过；`pytest tests/api` 162 项通过，与 dev `7d0c26d` 相同。
- **MySQL（真实 MySQL）**：本分支不改 `src`、`tests`、`sql`；依赖 MySQL 的测试所导入的模块与 dev `7d0c26d` 逐个相同（137 个），沿用 dev 自身的结果，没有重跑。

### [2026-12-09] 建档页 beforeunload 拦截的用例写法与 jsdom 监听串扰
- **环境**：Windows 11，独立工作树（分支 `fix/member-create-unload-guard`）。
- **处理**：建档页补刷新与关闭标签页的 `beforeunload` 拦截及全局跳转放行（同日开发日志条目）。单元用例照修改页的写法派发可取消的 `beforeunload` 事件、断言 `defaultPrevented`：jsdom 不实现这个事件的默认行为，监听器照常触发。复核中发现窗口在同一测试文件内共享，建档页此前没有用例后卸载机制，前面用例留下的脏表单监听会让「不拦」的断言误判——照修改页测试加 `enableAutoUnmount(afterEach)`，每条用例结束后卸载组件、监听随卸载移除。全局跳转放行的用例在替身路由里加 `login` 与 `unavailable` 两个带名路由，按路由名 push，核对不弹离开确认直接放行。
- **新增用例**：`member-create-page.test.ts` 6 项——只填姓名与只填联系方式各拦一次、空表单与已建档不拦、提交在途与核实中及停在待核实面板三态拦、离开确认选「放弃」后不拦且已确认的导航失败（路由守卫中止）后恢复拦、页面卸载后不拦、全局跳转到 `login` / `unavailable` 直接放行；`member-create.spec.ts` 1 条——填了姓名后刷新弹出 `beforeunload` 确认，dismiss 后留在页面且输入保留、不发 `POST`，清空姓名后刷新不再拦、页面重载。
- **验证**：`npx vitest run tests/unit/member-create-page.test.ts` 22 项通过（原 16 项）；生产构建（含 `vue-tsc --noEmit`）通过；浏览器用例带过滤跑 `member-create.spec.ts` 3 项通过 / 0 失败（Edge 通道，Playwright 退出码 0）。

### [2026-12-09] 回放冲突用例的变异核对与第三轮评审修正后的测试结果
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/sales`），用主检出的虚拟环境解释器在工作树根目录运行；MySQL 用例在专用测试环境（真实 MySQL）上运行，被测提交 `7dd0f25`。
- **用例的问题**：售卡回放的「操作者不同」「操作名不同」两条冲突用例里，命中记录的内容摘要与本次销售不同。修正前做变异核对：去掉 `_replay_gym_card` 里的操作者判断或操作名判断，三条冲突用例仍各 3 passed——两个判断都没有被守住，因为摘要不符同样抛冲突。
- **修正后的用例**：两条用例改成摘要相同、只换一处条件，并备好可回放的完整订单；售课包一组补上同样三条。`pytest tests/unit/test_sales_service.py -k "SellGymCardServiceTests or SellLessonPackageServiceTests"` 修正后 37 passed（修正前 34）。
- **并发用例的说明**：`test_concurrent_same_request_id_single_commit` 的逻辑不变，只改说明文字（提交 `7dd0f25`）。两个线程的账号与会员都不同，败者读到胜者记录时操作者与内容摘要都不匹配，回放方法对其中任何一个条件都抛同一句冲突；方法说明原来写「按操作者不同回放」、断言前的注释写「按内容不符拒绝」，各只说对了一半，改成同一个准确说法。这个提交与 `d1e2278` 相比只有这个文件的两行文字不同，本地结果沿用 `d1e2278` 上的。
- **变异核对（修正后）**：四次分别去掉 `_replay_gym_card` 与 `_replay_lesson_package` 里的操作者判断、操作名判断，结果都是 1 failed, 36 passed；失败的依次是 `SellGymCardServiceTests::test_replay_conflict_on_different_actor`、`SellGymCardServiceTests::test_replay_conflict_on_operation_mismatch`、`SellLessonPackageServiceTests::test_replay_conflict_on_different_actor`、`SellLessonPackageServiceTests::test_replay_conflict_on_operation_mismatch`，失败原因都是 `AssertionError: ConflictError not raised`（去掉判断之后按原订单回放），不是别的异常；每次变异后按字节还原源码并核对摘要。
- **本地结果（`d1e2278`）**：`pytest tests/contracts tests/api tests/unit/test_menu_operations.py -q -p no:cacheprovider` 191 项通过；合同 `unittest` 9 项通过；`tests/unit/db/test_gym_card_repo.py` 30 项通过；`python -B -X utf8 -m src.cmd.test unit` 1734 项通过、222 项未选中（MySQL 标记）。
- **命令**：专用测试环境的 `mysql` 模式，子集经环境变量传给 pytest：`PYTEST_ADDOPTS="tests/integration/test_sales.py tests/integration/test_gym_card_repo.py" python -B -X utf8 -m src.cmd.test mysql --config <专用测试配置路径>`。测试入口只接受模式与配置路径、不接受用例路径；专用测试环境的运行脚本把子集参数放进这个环境变量，报告文件名带 `-subset`。两个整文件一起运行。
- **MySQL 结果（子集）**：收集 30 条，30 passed、0 failed、0 skipped，150.67 秒，退出码 0；其中 `tests/integration/test_sales.py` 17 条、`tests/integration/test_gym_card_repo.py` 13 条。服务器报告文件名 `20261209-102812-sales-r4-sub-7dd0f25-subset.log`。
- **为什么只跑这两个文件**：这是一次子集运行，不是全套；全套仍是合并提交 `c6e2695` 上那一次（见同日「销售分支并入报修请求编号之后的合并提交与全套结果」一条）。`c6e2695` 到 `7dd0f25` 之间只改了两个测试文件、一个仓储的方法说明与文档，`src/` 的可执行代码没有变（`src/db/gym_card_repo.py` 只改了方法说明），所以只复跑这两个集成文件：`tests/integration/test_sales.py` 这段时间改过用例，`tests/integration/test_gym_card_repo.py` 覆盖改了方法说明的仓储。

### [2026-12-09] 销售分支并入报修请求编号之后的合并提交与全套结果
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/sales`），用主检出的虚拟环境解释器在工作树根目录运行；全套在专用测试环境（真实 MySQL）上运行，被测提交 `c6e2695`（并入开发分支 `7d0c26d` 之后的头）。
- **合并提交**：`c6e2695` 并入开发分支 `7d0c26d`（报修带请求编号），冲突只有三份开发记录，两边条目都保留；`docs/architecture/backend.md`、`docs/feature-list.csv`、`src/models/contracts.py`、`src/ui/cli/menus.py` 由两边同时修改、自动合并，两边的改动逐行保留；`src/db/operation_repo.py` 两边加的是同一个按请求编号锁定读的方法，合并结果与开发分支相同。
- **合并提交上的本地验证**：`unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；`pytest tests/contracts tests/api tests/unit/test_menu_operations.py -q -p no:cacheprovider` 191 项通过；`python -B -X utf8 -m src.cmd.test unit` 1731 项通过、222 项未选中（MySQL 标记）。
- **模块比对**：相对合并前的头 `9bc6115`，依赖 MySQL 的测试与命令行入口所用到的模块多了一个（`tests/integration/test_equipment_request.py`，共 148 个），另有 8 个内容不同（`src/db/connection.py`、`src/logic/equipment_logic.py`、`src/models/contracts.py`、`src/services/equipment_service.py`、`src/ui/cli/handlers/equipment.py`、`src/ui/cli/menus.py`、`tests/integration/test_database_init.py`、`tests/integration/test_equipment.py`），都来自开发分支；建表脚本里操作约束的取值多了 `report_fault`。上一个合并提交 `0f31274` 上的全套结果不能沿用，在这个合并提交上重跑全套。
- **命令**：专用测试环境的 `all` 模式（`python -B -X utf8 -m src.cmd.test all --config <专用测试配置路径>`）。
- **全套**：1952 passed、1 failed、201 warnings，1006.78 秒；服务器报告文件名 `20261209-073858-sales-full-r4-c6e2695.log`。唯一失败是 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`，即 `AGENTS.md`「测试环境」写明的已知基线项（周期任务回调占位），不是本分支引入；本分支的销售、健身房卡仓储与私教课包仓储三个集成文件全部通过。

### [2026-12-09] 销售分支并入开发分支后的合并提交与全套结果
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/sales`），用主检出的虚拟环境解释器在工作树根目录运行；全套在专用测试环境（真实 MySQL）上运行，被测提交 `0f31274`。
- **合并提交**：`0f31274` 并入开发分支 `84db674`（账号管理页面的修正），冲突只有三份开发记录，两边条目都保留；`docs/architecture/backend.md` 与 `docs/feature-list.csv` 由两边同时修改、自动合并，两边的改动逐行保留。
- **合并提交上的本地验证**：`unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；`pytest tests/contracts tests/api tests/unit/test_menu_operations.py -q -p no:cacheprovider` 191 项通过（含开发分支这次带入的账号管理页面接口用例）；`python -B -X utf8 -m src.cmd.test unit` 1687 项通过、212 项未选中（MySQL 标记）。
- **模块比对**：依赖 MySQL 的测试与命令行入口所用到的 147 个模块，与合并前的头 `d0d5ac6` 逐个相同；开发分支这次改动的 4 个 Python 文件（`src/web/main.py`、`src/web/routers/accounts.py`、`src/web/schemas.py`、`tests/api/test_accounts.py`）都在这些模块之外。单文件结果因此可以先沿用，全套结果出来以后以全套为准。
- **命令**：专用测试环境的 `all` 模式（`python -B -X utf8 -m src.cmd.test all --config <专用测试配置路径>`）。
- **全套**：1898 passed、1 failed、201 warnings，1060.04 秒；服务器报告文件名 `20261209-050225-sales-full-r3-0f31274.log`。唯一失败是 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`，即 `AGENTS.md`「测试环境」写明的已知基线项（周期任务回调占位），不是本分支引入；本分支的销售、健身房卡仓储与私教课包仓储三个集成文件全部通过。

### [2026-12-09] 销售第二轮评审修正后的本地验证与专用测试环境结果
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/sales`），用主检出的虚拟环境解释器在工作树根目录运行；集成用例在专用测试环境（真实 MySQL）上运行，被测提交 `6ea3990`。
- **本地验证**：定向七个单元文件 `pytest tests/unit/test_sales_service.py tests/unit/test_sales_logic.py tests/unit/test_lesson_package_product_service.py tests/unit/test_gift_rule_cli.py tests/unit/test_product_logic.py tests/unit/test_product_cli.py tests/unit/test_menu_operations.py -q -p no:cacheprovider` 239 项通过（修正前 234）；`python -B -X utf8 -m src.cmd.test unit` 1617 项通过、212 项未选中（MySQL 标记）；`pytest tests/contracts tests/api -q -p no:cacheprovider` 104 项通过；`unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；集成用例在本地只收集，`tests/integration/test_sales.py` 17 条（新增 1 条）、`tests/integration/test_gift_rules.py` 19 条。
- **新增单元用例**（销售服务 5 条）：另一个会员查看缺少收款记录的订单得到「订单不存在」，并且没有装载明细；本人、前台与管理员查看同一订单抛存储错误，三种操作者各装载一次明细；会员查看不存在的订单不装载明细；秋季回拨当天跨过重复时段的窗口（01:45 第一次到 01:15 第二次）被接受，传给仓储的窗口保留原来的时区对象与 `fold`；同一天反向的窗口（01:15 第二次到 01:45 第一次）与春季拨快当天落在被跳过的本地时刻里的窗口（02:30 到 03:15）被拒绝，并且不查询。
- **本地变异核对**（临时改动工作树里的源码，跑完按字节还原并核对校验和，不入提交；每个变异只跑 `tests/unit/test_sales_service.py`）：会员的归属判断改成只判断订单存在、不比对归属，`test_member_views_own_order_only` 与 `test_other_members_incomplete_order_is_not_found` 两条失败（2 failed / 62 passed）；时间窗口的比较改回直接比较两端，`test_window_on_dst_fall_back_is_accepted` 与 `test_reversed_window_on_dst_days_is_rejected` 两条失败（2 failed / 62 passed）。还原后该文件 64 条全部通过。
- **新增集成用例**：`test_order_without_payment_hidden_from_other_members`——售卡后删去这笔订单的收款记录，另一个会员查看抛 `NotFoundError("订单不存在")`，本人、前台与管理员查看抛 `StorageError("订单缺少收款记录")`；文件里预置数据的 INSERT 逐列对照建表语句（列名都在、必填列都给出）。
- **命令**：专用测试环境的 `mysql` 模式，子集经环境变量传给 pytest：`PYTEST_ADDOPTS="tests/integration/test_sales.py -q -p no:cacheprovider" python -B -X utf8 -m src.cmd.test mysql --config <专用测试配置路径>` 与 `PYTEST_ADDOPTS="tests/integration/test_gift_rules.py -q -p no:cacheprovider" python -B -X utf8 -m src.cmd.test mysql --config <专用测试配置路径>`，两个整文件各运行一次。测试入口只接受模式与配置路径、不接受用例路径。
- **整文件**：`tests/integration/test_sales.py` 17 passed，77.97 秒，服务器报告文件名 `20261208-235201-sales-r2-6ea3990-subset.log`；`tests/integration/test_gift_rules.py` 19 passed，82.95 秒，服务器报告文件名 `20261209-000142-sales-r2-gift-6ea3990-subset.log`。两个文件全部通过，与上一轮两个文件的结果（16 条加 19 条）相比只多新增的一条。
- **结果的沿用**：本次修正相对修正前的分支头 `be23751` 只改了一个源码文件 `src/services/sales_service.py`（另有一个单元测试文件、一个集成测试文件与设计决策）。销售服务由 `tests/integration/test_sales.py` 直接覆盖；赠卡规则集成文件经用例层包的初始化（`src.logic` 导入 `LogicBundle`）加载销售服务模块，所以也在本次重跑。其余集成文件没有变化，沿用各自最近一次的结果。

### [2026-12-09] 销售首轮评审修正后的本地验证与专用测试环境结果
- **环境**：本地是 Windows 11，独立工作树（分支 `feat/sales`），用主检出的虚拟环境解释器在工作树根目录运行；集成用例在专用测试环境（真实 MySQL）上运行，被测提交 `8d9e1b0`。
- **本地验证**：定向七个单元文件 `pytest tests/unit/test_sales_service.py tests/unit/test_sales_logic.py tests/unit/test_lesson_package_product_service.py tests/unit/test_gift_rule_cli.py tests/unit/test_product_logic.py tests/unit/test_product_cli.py tests/unit/test_menu_operations.py -q -p no:cacheprovider` 234 项通过（修正前 209）；`python -B -X utf8 -m src.cmd.test unit` 1611 项通过、211 项未选中（MySQL 标记）；`pytest tests/contracts tests/api -q -p no:cacheprovider` 103 项通过；`unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；集成用例在本地只收集，`tests/integration/test_sales.py` 16 条、`tests/integration/test_gift_rules.py` 19 条。
- **新增单元用例**：用例层 8 条（两个写入口各四条：仓储包成存储错误的 1213 重试一次后成功、连续两次只重试一次、包装后的 1205 不重试、提交结果未知不重试）；销售服务 13 条（两个核实入口交叉核实各一条、不完整订单六条、到期日溢出三条、时间窗口类型一条、销售时规则奖励数量超限一条）；规则服务 4 条（创建与替换各两条：数量 100 通过、101 被拒）；命令行里奖励数量超过上限的一条用例改为按业务上限。
- **本地变异核对**（临时改动工作树里的源码，跑完按字节还原并核对校验和，不入提交）：去掉「提交结果未知不重试」的判断，用例层的「提交结果未知不重试」一条失败；去掉销售时对规则奖励数量的锁内复核，销售服务的「奖励数量超限被拒且没有写入」一条失败；让死锁识别不走异常原因链，两个入口的「包装后的 1213 重试一次后成功」与「连续两次只重试一次」四条失败。还原后用例层 34 条、销售服务 59 条全部通过。
- **集成用例的改动**：五处期望营业日期不再取用例开头的采样值，改为从各笔销售返回的 `order.sold_at` 换算到门店时区——服务在取得全部业务锁之后才生成售出时间，门店零点落在采样与提交之间时期望会错一天；并发用例的交错与断言没有改动。
- **命令**：专用测试环境的 `mysql` 模式，子集经环境变量传给 pytest：`PYTEST_ADDOPTS="tests/integration/test_sales.py tests/integration/test_gift_rules.py -q -p no:cacheprovider" python -B -X utf8 -m src.cmd.test mysql --config <专用测试配置路径>`。测试入口只接受模式与配置路径、不接受用例路径。两个整文件一起运行。
- **整文件**：35 passed（`tests/integration/test_sales.py` 16 条、`tests/integration/test_gift_rules.py` 19 条，含销售并发 4 条），173.02 秒，退出码 0；服务器报告文件名 `20261208-201552-sales-r1-8d9e1b0-subset.log`。
- **全套结果的沿用**：最近一次全套是对 `e181238` 运行的（1785 通过、1 项已知基线失败，见 2026-12-08「销售事务的单元与 MySQL 集成用例」条目）；之后并入 dev 的赠卡规则合并提交，在 `4aaf034` 上复跑五个集成文件 70 项全部通过，`c559bce` 只多文档。本次修正相对 `c559bce`，依赖 MySQL 的测试与命令行入口所用到的模块里改了五个源码文件：`src/logic/sales_logic.py` 与 `src/services/sales_service.py` 由 `test_sales.py` 覆盖，`src/services/lesson_package_product_service.py` 由 `test_gift_rules.py` 覆盖；`src/models/contracts.py` 只新增常量 `MAX_GIFT_REWARD_QUANTITY`，`src/ui/cli/handlers/product.py` 只把赠卡规则两处输入提示的上限换成这个常量，由命令行单元用例覆盖，没有集成用例经过它。其余模块与 `c559bce` 逐字相同，建表语句与测试配置样例没有改。全套结果沿用，不重跑。

### [2026-12-09] 视觉评审修正的用例同步与新增列表行点击用例的首跑失败定位

- **环境**：Windows 11，独立工作树（分支 `feat/web-products`）。
- **用例同步**：单元测试按页面改动逐处更新——详情页正常态断言「修改条款」链接带主按钮类且是表单操作区唯一主按钮、待核实面板态的主按钮计数改在操作区范围内取（「再查一次」是主按钮、「修改条款」降为次按钮）；列表用例改写为「行里没有单独的详情按钮」，断言表体没有按钮与操作列单元格、名称链接与整行点击都进详情，空态与无权访问态断言不出现停售说明脚注；建档页新增「名称帮助的示例随条款形状切换」用例（三种形状各一条全等断言），面板脚注第二句只在还能返回修改的面板出现（found 与 created 面板断言不出现）；修改页的表单名、主按钮文案与提交状态断言统一为「修改条款」「保存修改」。浏览器用例新增列表行点击用例，详情用例断言可见主按钮恰一个，设计系统用例补 1024 宽下表格横向不溢出与详情左纸面单列的断言。
- **发现与修复**：浏览器首跑 1 项失败——新增的列表行点击用例调用打开列表的辅助函数时只传了一条产品记录，而「每行一个名称链接、共两个」的断言按两条写（`tbody a` 期望 2、实得 1）；改为不传参取辅助函数默认的两条数据后重跑全部通过。失败在用例数据，不在页面实现。
- **验证**：Vitest 全量 419 项通过（30 个文件，较上次 418 多一条建档页示例切换用例）；浏览器测试 `products.spec.ts`（14 条）与 `design-system.spec.ts`（46 项）合计 60 项通过 / 0 失败；生产构建通过（用例文件参加构建的类型检查）。

### [2026-12-09] 产品管理浏览器用例全量运行的两处失败定位与实跑数登记

- **环境**：Windows 11，独立工作树（分支 `feat/web-products`）；全量浏览器测试 105 项、单工作进程串行运行；修正提交 `e83b61f` 只改浏览器用例与 `frontend/tests/README.md`。
- **发现与修复**：其一，设计系统核对把产品列表页筛选区的全部按钮算进 44px 最小点击区域，其中「清除筛选」是低调按钮、按设计是 32px，运行报高度不足；改为主按钮与常规控件核对 44px、低调按钮排除在外（与全局用例的既有写法同一口径），分段项高度按 42px 断言，低调按钮的可读性仍由原有的底色透明与文字对比度用例核对。其二，建档页「查到同值记录」面板的断言里「返回产品列表」链接命中两个元素（页头的返回链接与面板里的同名链接）；改为限定在建档表单内取面板里的链接，面板断言按页面实际动作改写（该面板提供「查看该产品」与「返回产品列表」，不提供「返回修改」，单元测试同位置同样断言）。其三，非管理员路由守卫用例里的未登录场景构造不出（登录替身每次导航都重写会话），从守卫用例中移除，未登录转登录页由外壳用例与导航单元测试覆盖。
- **验证**：修正后的工作树内容上全量浏览器测试 105 项通过 / 0 失败（按文件：`design-system.spec.ts` 46、`products.spec.ts` 13、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7）；生产构建通过（浏览器用例文件参加构建的类型检查）。`pytest tests/api` 136 项通过与 Vitest 418 项通过（30 个文件）是前一提交 `df5cbe8` 上的实跑数，本次修正只改浏览器用例文件与测试说明，结果沿用。
- **此前待办的处理**：下方同日「分层测试」条目中「浏览器用例只编写未运行」一项由本条目的全量运行完成；编写期的用例数修正后为 `products.spec.ts` 13 条、`design-system.spec.ts` 46 项。

### [2026-12-09] 产品管理页面的分层测试与两处实现缺陷的发现过程

- **环境**：Windows 11，独立工作树（分支 `feat/web-products`）。替身路由测试 `pytest tests/api` 136 项；Vitest 六个文件（api / validation / list-page / create-page / detail-page / edit-page）61 项；生产构建 `npm run build`。浏览器用例编写后经全量运行与修正，实跑结果见上方同日「全量运行」条目。
- **发现与修复**：其一，建档页按名称核对的列表响应形状校验最初直接对整个分页响应调产品视图守卫——守卫要求的是单个产品对象，分页对象必然不通过，导致所有按名称核对都被当成「查询失败」；改为分页守卫（分页字段为正整数、元素逐个过形状）。其二，修改页的核对面板最初只在「核对失败」态提供「再查一次」，网络中断停在「未核对」态时无法手动触发核对，与详情页的同构行为不一致；改为两个状态都提供「再查一次」主按钮。
- **自动核对的触发口径**：错误体带 `action=verify`（服务端明确要求核对）时自动核对一次——建档带 `recordId` 按编号重读详情，不带时停面板手动查；网络中断与无编号的 5xx 都停在未核对面板。单元用例相应拆成两段断言：先断言停面板（文案与按钮），再点「再查一次」断言结论。
- **待运行**：浏览器用例 12 条与设计系统核对 3 条只编写未运行，待统一执行后把结果补进本条。

### [2026-12-09] 结构检查识别旧约束的单元与 MySQL 用例
- **环境**：Windows 11，独立工作树（分支 `feat/equipment-request-id`）；本机无 MySQL，集成用例只收集。
- **本地**：`python -B -X utf8 -m pytest tests/unit/test_database_commands.py tests/unit/test_app_events.py tests/unit/test_resource_cleanup.py -q` 65 项通过（`test_database_commands.py` 33 → 38：约束判定纯函数两条、约束过旧拒绝、约束查询失败三个用例，共用消息参数化加第六种状态）；契约 `python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项 OK；`python -B -m pytest tests/contracts tests/api tests/unit/test_menu_operations.py -q` 121 项通过；集成只收集 `python -B -X utf8 -m pytest tests/integration/test_database_init.py --collect-only -q` 14 条（原 13 + 1），无导入错误；全量单元 `python -B -X utf8 -m src.cmd.test unit` 1482 项通过、184 项未选中。
- **否定自查**（临时改源码，跑完按字节备份还原并核对 sha256）：去掉判定里「反斜杠加单引号还原成单引号」这一步，`tests/unit/test_database_commands.py` 3 failed（按真实文本写死的用例、依赖常量的字面量用例、完整 v4 无改动用例）；判定改成恒返回空元组，4 failed（纯函数两条、约束过旧拒绝、共用消息第六状态）；去掉 `read_schema_version` 里的约束查询与判定（整块），4 failed（期望语句列表、约束过旧拒绝、共用消息第六状态、查询失败转换各一条）。还原后 38 项全过。
- **专用测试环境上的发现与修正**：判定函数的第一版把数据库报告的定义当作 `_ascii'report_fault'` 这种写法，直接取单引号里的字面量，单元用例的替身也照这种写法写，本地全部通过；专用测试环境单跑 `tests/integration/test_database_init.py` 却是 2 failed / 11 passed / 1 error（73.62 秒，服务器报告文件名 `20261209-020703-eqcheck-init-fc29149-subset.log`），新建的 v4 库也被拒绝。实测 MySQL 8.4.13 的 `check_clause` 里字面量带字符集前缀 `_utf8mb4`，每个单引号前多一个转义用的反斜杠，旧解析取到的是带尾随反斜杠的名字。修正并入同一个提交：判定先把「反斜杠加单引号」还原成单引号再取字面量；单元用例的替身改用真实文本，并加一条把真实文本写死、不引用常量的用例；集成用例在换回旧定义之前先断言新建的库通过结构检查，对读回定义的断言改走同一个判定函数。单元用例的替身要照数据库实际报告的文本写；解析依赖环境事实时，先取一次真实样本再定写法。
- **MySQL（真实 MySQL）**：与 `tests/README.md` 的专用 MySQL 入口是同一条命令，设置 `PYTEST_ADDOPTS="tests/integration/test_database_init.py -q -p no:cacheprovider"`，运行 `python -B -X utf8 -m src.cmd.test mysql --config <专用测试配置路径>`。被测提交 `834c448`：14 passed，99.68 秒（含把约束换回旧定义后 check 与普通启动都拒绝、库不被改动、恢复后重新通过的那一条），服务器报告文件名 `20261209-041414-eqcheck-init-r2-834c448-subset.log`。
- **全套**：并入开发分支之后的合并提交 `9c742a4` 在专用测试环境（真实 MySQL）上跑全套，模式 `all`（`python -B -X utf8 -m src.cmd.test all --config <专用测试配置路径>`）：1735 passed、1 failed、201 warnings，1003.31 秒，服务器报告文件名 `20261209-042908-eqreq-full-r2-9c742a4.log`。唯一失败是 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`，即 `AGENTS.md`「测试环境」写明的已知基线项（周期任务回调占位），不是本分支引入。
- **结论**：单元用例证明新核对被调用、措辞与既有检查一致、查询失败走安全转换；集成用例在真实 MySQL 上证明旧约束的库被拒绝且不被改动，新建的库照常通过。

### [2026-12-09] 报修请求编号的集成用例在并入开发分支之后的专用测试环境结果
- **环境**：专用测试环境（真实 MySQL），被测提交 `49fedd3`（并入开发分支的合并提交；两次并入的冲突都只在三份开发记录，两边条目都保留）。
- **为什么重跑**：上一次整文件运行的被测提交 `fa176a5` 只含本分支自己的改动与当时的开发分支。两次并入之后，这两个集成文件导入的 70 个文件（`src` 下的模块与两个测试文件）里有 2 个带进了开发分支一侧的改动（`src/logging/events.py`、`src/logic/product_logic.py`，都来自赠卡规则），合成后的代码没有在真实 MySQL 上跑过。
- **命令**：与 `tests/README.md` 的专用 MySQL 入口是同一条命令，在专用测试环境检出被测提交后的仓库根目录执行：设置 `PYTEST_ADDOPTS="tests/integration/test_equipment_request.py tests/integration/test_equipment.py -q -p no:cacheprovider"`，运行 `python -B -X utf8 -m src.cmd.test mysql --config <专用测试配置路径>`，两个整文件一起运行。
- **整文件**：27 passed（9 条加 18 条），137.21 秒，与 `fa176a5` 上的 27 项一致；服务器报告文件名 `20261208-234232-eqreq-dev4-49fedd3-subset.log`。
- **合并提交上的本地验证**：契约 `unittest` 9 项通过；`pytest tests/contracts tests/api tests/unit/test_menu_operations.py` 121 项通过；全量单元 1477 项通过、183 项未选中（MySQL 标记）。
- **全套**：同一个提交 `49fedd3` 在专用测试环境（真实 MySQL）上跑全套，模式 `all`（`python -B -X utf8 -m src.cmd.test all --config <专用测试配置路径>`）：1659 passed、1 failed、201 warnings，803.85 秒；服务器报告文件名 `20261209-003229-eqreq-full-49fedd3.log`。唯一失败是 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`（标准错误「后台任务执行失败」），即 `AGENTS.md`「测试环境」写明的已知基线项（周期任务回调占位），不是本分支引入；其余全部通过，含本分支的两个集成文件。

### [2026-12-09] 报修提交结果未知的用例补「没有成功日志」断言
- **发现**：独立审计做单元级变异核对时，把报修的成功日志从提交之后挪到提交之前（`src/logic/equipment_logic.py` 的 `_report_fault_once`），`tests/unit/test_equipment_logic.py` 37 项全部通过。原因是「提交结果未知」的用例只断言了不带请求编号的日志通道为空，而报修的成功日志走的是带请求编号的 `log_event` 通道。
- **处理**：该用例补一行 `assert request_logged == []`，只改测试，不改源码。
- **验证**：补断言后重做同一变异，该文件 1 failed / 36 passed，失败在补上的断言；按字节还原源码（sha256 与变异前一致）后 37 项通过。

### [2026-12-09] 器械报修请求编号的单元、契约与 MySQL 用例
- **环境**：Windows 11，独立工作树（分支 `feat/equipment-request-id`，基线 `21db7a5`）；MySQL 用例本机不运行，在专用测试环境（真实 MySQL）上运行：`mysql` 模式，子集经环境变量 `PYTEST_ADDOPTS` 传给 pytest，`PYTEST_ADDOPTS="tests/integration/test_equipment_request.py tests/integration/test_equipment.py -q -p no:cacheprovider" python -B -X utf8 -m src.cmd.test mysql --config <专用测试配置路径>`，两个整文件一起运行。测试入口只接受模式与配置路径、不接受用例路径。
- **本地**：全量单元 `python -B -X utf8 -m src.cmd.test unit` 1378 项通过、164 项排除（基线 1339 / 155）；增量 39 条 = 本单元新增的 25 个测试函数参数化展开后的 41 条 − 报修从两个既有参数化用例的参数列表移出的 2 条，被排除的 164 = 155 + 新集成文件的 9 条。定向五个单元文件（器械服务、器械用例、器械命令行、操作记录仓储与菜单登记）169 项通过。契约 `python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项 OK；`python -B -m pytest tests/contracts tests/api -q -p no:cacheprovider` 103 项通过。集成文件只做收集检查：`pytest tests/integration/test_equipment_request.py tests/integration/test_equipment.py --collect-only -q` 收集到 27 条（9 + 18），无导入错误。
- **否定自查**（临时改源码，跑完按备份字节还原，sha256 一致）：去掉取得器械行锁之后的锁定复核（`src/services/equipment_service.py` 第 236～238 行），`tests/unit/test_equipment_service.py` 2 failed / 84 passed——`test_report_fault_happy_path_lock_order_and_single_now` 的调用顺序断言与 `test_report_fault_locked_recheck_hit_replays_with_locking_read` 的锁定复核命中后回放。去掉 `OperationName` 里的 `report_fault`，契约 `unittest` FAILED (failures=2)——`test_public_fields_defaults_and_literals_match_design` 的字面量与合同代码块不一致、`test_storage_fields_types_and_nullability_match_sql` 与建表语句的 CHECK 不一致。
- **专用测试环境（真实 MySQL）**：被测提交 `fa176a5`，`tests/integration/test_equipment_request.py`（9 条）与 `tests/integration/test_equipment.py`（18 条）两个文件整跑，27 项通过，用时 116.69 秒。同编号并发用例 `test_concurrent_same_request_different_actors_loser_gets_idempotency_conflict` 做了两项变异核对（变异对象是临时提交，不在任何分支上；每个只跑这一条用例）：变异一去掉取得器械行锁之后的锁定复核，1 failed / 8 deselected，用时 5.00 秒，失败在 `tests/integration/test_equipment_request.py:316` 的文案断言——后到线程实际抛「这件器械已有未完成的维修，不能重复报修」，期望「该请求编号已用于其他内容，请使用新的请求编号」；变异二把锁定复核改成普通读（沿用等锁前的事务快照，看不到先到线程提交的操作记录），1 failed / 8 deselected，用时 7.17 秒，失败位置与实际文案同上。两项都是文案断言失败、不是超时，说明并发用例守护的是「等锁之后以锁定当前读复核」这条路径，而不只是「调用发生过」。
- **结论**：单元用例只能核对「锁定复核的调用发生过」；路径是否真的被守护，要靠真实 MySQL 上的并发用例和变异核对。

### [2026-12-09] 账号管理页首轮自动审计修正的验证（PR #47）
- **环境**：Windows 11，独立工作树（分支 `feat/web-accounts`，基线 `f30d560`）；前端命令在 `frontend/` 执行，后端命令在工作树根目录用主检出的虚拟环境解释器执行。
- **提交与用例**（括号内是相对基线新增的单元用例数）：`37c1b1e` 详情面板分键、按提交的账号编号核实、核实期间锁定动作（`accounts-detail-panel` +4、`accounts-list-page` +2）；`f606d83` 关联与移交（`accounts-link-panel` +7）；`2dcd406` 新建面板与会话存储断言（`accounts-create-panel` +2）；`3e40702` 列表页三条（`accounts-list-page` +3）；`c1bbced` `is_active` 严格布尔（`tests/api/test_accounts.py` 的参数化补 4 组）；`2d067af` 关联面板测试宿主组件的类型修正（用例不变）；`80ff2c9` 浏览器用例 +2；`62c7421` 新建面板「输入冻结」的断言（用例数不变）。
- **运行结果**：账号相关单元用例 76 项通过（`accounts-api` 11、`accounts-create-panel` 10、`accounts-detail-panel` 19、`accounts-link-panel` 18、`accounts-list-page` 18；基线 58 项）；Vitest 全量 425 项通过（29 个文件，基线 407 项）；`npm run build`（`vue-tsc --noEmit` 与打包）通过；`pytest tests/api` 161 项通过（基线 157 项）。
- **浏览器用例**：`accounts.spec.ts` 12 项通过（15.4 秒，Edge 通道、`--workers=1`，退出码 0；基线 10 项，新增「停用的响应丢失、没有编号时按账号编号核实并显示已停用」与「停用 A 的请求在途时切到 B，B 的面板不带上一个账号的待核实状态」）。运行在提交 `80ff2c9` 上，其后只有单元测试文件与文档的改动。第二条用例的否定断言要等迟到结果处理完才下结论：卸载的面板按 A 的编号核实会再取一次 A 的详情，等这次应答回来并渲染两帧后再断言 B 的面板。现有用例会改模块级的模拟账号（停用用例把 `ALICE.isActive` 置为假），新用例改用局部常量。两次运行的日志保存在本地 `tmp/` 目录。
- **浏览器变异核对**：临时去掉详情面板的 `:key`，并让「没有编号时不核实」，同一入口运行 10 项通过 / 2 项失败（28.4 秒，退出码 1），失败的正是两条新用例：第一条停在「结果待核实」而没有「已停用账号 alice。」，第二条的 B 面板出现「刚刚查询过，账号仍是启用状态…重新提交」。源码随后还原。
- **单元与路由变异核对**：每个对象只改一处源码、只运行对应的测试文件，随后还原；21 处都失败在对应用例的断言上：

| 变异 | 改法 | 失败的用例与失败点 |
|---|---|---|
| 详情分键 | 列表页去掉 `<AccountDetailPanel>` 的 `:key` | 「停用 A 的请求在途时切到 B：A 迟到的结果未知不出现在 B 的面板上」：B 的面板出现「结果待核实」；「先打开自己的账号再切到 B，停用 B 后不登出」：清除会话被调用了 1 次 |
| 状态核实取编号 | `recordId ?? accountId` 改回只取错误里的编号 | 「503 verify 且 recordId 为空时同样按账号编号核实」：停在「暂时无法查询」 |
| 状态核实·连接中断 | 非 `ApiError` 的分支不核实 | 「停用的响应丢失、没有编号时按提交的账号编号核实，查回已停用进成功提示」 |
| 状态核实·形状不对 | 2xx 响应体不是账号对象时不核实 | 「停用返回 2xx 但响应体不是账号对象时，同样按提交的账号编号核实」 |
| 状态核实·锁 | 「再查一次」不持有忙碌标记 | 「核实进行中再确认一次状态命令不发请求」：按钮没有禁用 |
| 关联核实·连接中断 | 非 `ApiError` 的分支不核实 | 「关联的响应丢失、没有编号时按提交的账号编号核实」：详情没有按账号编号被取 |
| 关联核实·比较对象 | 比较改回可编辑的选择项 | 「核实比较的是提交时的选择」：显示「与提交的档案不一致」 |
| 关联核实·锁 | 「再查一次」不持有忙碌标记 | 「核实进行中不能再提交」：「确认关联」没有禁用 |
| 关联成功提示 | 按详情刷新后的关联状态组句 | 「首次关联的成功提示是「已关联」…」：实际是「已移交 会员 34 · 林晓棠。」 |
| 关联 409 | 「目标账号已关联」时不让详情缓存失效 | 「首次关联返回「目标账号已关联」的 409：重取详情、切到移交，不发 PUT」：详情只取了 1 次 |
| 关联 404 | 「教练档案不存在」改回「没有找到这个账号。」 | 「404 按后端说明区分账号不存在与会员、教练档案不存在，不按账号角色推断」 |
| 会员搜索 | 去掉请求代号的判断 | 「会员搜索只采用最后一次提交的结果」：结果里没有后一次搜索的会员 |
| 新建·冻结 | 冻结条件改回只在提交期间 | 「结果待核实期间不能再次提交」：用户名输入不是只读。补这条断言之前，这个对象在创建面板的 10 项里全部通过 |
| 新建·提交按钮 | 待核实期间照常显示「创建账号」 | 「结果待核实期间不能再次提交」「没有 recordId 的结果未知停在「待核实」…不能再次提交」 |
| 新建·提交入口 | `submit()` 在待核实期间照常受理 | 同上两条：创建请求被发了 2 次 |
| 新建·返回表单 | 只在查到 404 时显示「返回表单」 | 「暂时无法查询时也提供返回表单」「没有 recordId 的结果未知停在「待核实」…」 |
| 会话存储 | 提交前把密码写进 `sessionStorage` | 「提交成功进入结果面板：…不进 sessionStorage」 |
| 清除筛选 | 空状态里的入口不清关键字草稿 | 「空状态里的「清除筛选」也清掉输入框里的关键字草稿」：输入框仍是 `alice` |
| 表格修饰类 | 去掉 `data--row-click` | 「账号表格带行点击修饰类，行显示手形光标」「窄屏下详情面板动作按钮为触控高度、账号表格的用户名格允许折行」 |
| 关闭面板的焦点 | 关闭新建面板后不把焦点交回筛选条 | 「新建面板关闭后焦点回到筛选条上的「新建账号」」 |
| 路由入参 | `StrictBool` 改回 `bool` | `test_invalid_active_shape_lists_fields` 的 `"false"`、`"true"`、`0`、`1` 四组失败（4 failed / 66 passed） |

- **发现**：jsdom 27.4.0 里给 `window.sessionStorage.setItem` 赋值不会替换方法（写进的是一个名为 `setItem` 的存储项），原先「密码不进会话存储」的断言恒真；监视要挂在 `Object.getPrototypeOf(window.sessionStorage)` 上，挂在全局 `Storage.prototype` 上监视不到。Vitest 的 `vi.fn()` 类型不带调用签名，测试的宿主组件里直接调用它会让 `vue-tsc --noEmit` 报 TS2348，按测试目录既有的写法先断言成带签名的函数再调用（`2d067af`）。
- **未覆盖**：核实取回的账号编号与核实用的编号不符的分支没有用例（详情面板与关联面板各一处）；账号管理的真实联调（真实后端与数据库）待执行。
- **并入 dev 后的复跑**：并入 dev `58ae3b1`（合并提交 `2a66be8`，冲突只在三份开发记录、两边条目都保留）后，全量浏览器测试 102 项通过 / 0 失败（按文件：`accounts.spec.ts` 12、`design-system.spec.ts` 44、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7；Edge 通道、`--workers=1`，约 1.8 分钟），Vitest 全量 425 项（29 个文件）、`npm run build` 与 `pytest tests/api` 162 项（并入前 161 项，多出的 1 项来自 dev 带来的用例）通过。

### [2026-12-09] 提交结果未知日志的实际输出核对
- **发现**：评审意见指出这条日志的诊断字段没有输出。本地探测：用 `logging.config.dictConfig` 载入 Uvicorn 的默认日志配置后，在 `src.web.errors` 日志器上以 `extra` 带四个字段记一条 ERROR，标准错误只出现「提交结果未知」一行——应用只为操作日志器配置了文件处理器，这个日志器没有处理器，记录一路传到根日志器，由 Python 的兜底处理器输出，而兜底只输出消息。原用例断言的是 `caplog.records` 上的属性，属性在格式化之前就在记录上，所以用例通过而输出里没有这些字段。
- **处理**：把请求编号、记录编号与异常自带的消息写进日志消息本身（见开发日志与设计决策同日条目）；HTTP 响应不变。
- **验证**：`test_create_reports_unknown_outcome_with_identifiers` 给 `src.web.errors` 临时挂一个输出到内存流的 `StreamHandler`（不设格式器，输出与兜底处理器相同，只有消息），断言写出的文本恰是 `提交结果未知 request_id=<用例的请求编号> record_id=12 detail=提交结果未知` 加一个换行；仍用 `caplog` 断言恰有一条该日志器的 ERROR 记录。变异自查：把三个占位符参数去掉、消息改回固定文案「提交结果未知」，该文件只有这一条失败，失败在写出文本的断言；还原后通过。`pytest tests/contracts tests/api` 104 项通过，契约 `unittest` 9 项 OK。

### [2026-12-08] 平板档对比板最小高度的回归断言与页脚显隐用例
- **环境**：Windows 11，独立工作树（分支 `feat/web-measurements`）；Node 25.2.1，Vitest 4.1.12（jsdom，UTC+8），Playwright（Edge 通道，UTC+8）；重型命令（Vitest 全量、构建、浏览器过滤运行）串行执行。
- **量测前后读数**：修复前 1023 宽下对比板 925×192、网格行 `161.25px 30.75px`、三格下方约 31px 空带（1440 / 1024 / 390 正常，桌面板高约 130.5）；修复后板高回到约 130.5 的单行，浏览器用例在 1440 / 1024 / 1023 三档断言整条高度小于 200 且计算样式 `min-height` 为 `96px`（取 `getComputedStyle` 序列化后的固定形式，比像素读数稳定）。
- **新增断言**：体测布局用例宽度档从 1440 / 1024 / 390 扩到 1440 / 1024 / 1023 / 390；单元用例对会员页补页脚显隐断言——有列表的态断言「时间按浏览器时区显示。」渲染，空库 / 首次加载失败 / 数据级 403 / 无档案态断言 `.footnote` 不存在（教练页的原有断言不变）。
- **运行结果**：`npm test` Vitest 399 项通过（25 个文件）；`npm run build`（`vue-tsc --noEmit` + `vite build`）通过；浏览器用例过滤运行（`design-system.spec.ts`、过滤器「体测」）第 1 次即 1 项通过 / 0 失败，退出码 0。

### [2026-12-08] 体测页视觉评审修正轮验证
- **环境**：同 2026-12-07 条目（独立工作树 `feat/web-measurements`）；本轮不拍截图，评审报告第 1～8 条的预期数字改用量测脚本取计算样式与几何（临时开发服务器 127.0.0.1:5198，`page.route` 拦截接口，Playwright Edge headless），结果记入量测与截图结果文件（工作树临时文件，不入库）。
- **后端替身**：`npx pytest tests/api`，99 项通过（本轮未改 Python，与上一轮一致）。
- **前端单元**：`npx vitest run`，24 个文件 262 项通过；新增断言：零条记录不渲染对比分节、一条照常渲染，教练数据级 403 撤录入表单与主按钮，入口态渲染成 `form` 元素且 `submit` 触发进入（jsdom 点击 submit 按钮不触发提交事件，单元里直接触发 `submit`，真实点击路径由浏览器用例覆盖），成功卡带会员编号，待核实时五个字段帮助位统一为冻结提示。`npm run build` 通过（串行执行）。
- **量测与评审预期逐条对照**（评审报告编号）：
  1. 390 卡片：身高 / 体重 / 体脂格 `::before` 为「身高 (cm) / 体重 (kg) / 体脂率 (%)」，13px、rgb(102,106,112)（`--text-3`）；「详情」按钮 78×44，与记录编号同一网格行（第一行末列；同行各格因 `align-items: center` 包围盒 y 不同，行归属看 computed `grid-row`）；教练页多「会员编号 」行且在数值行之前；三页横向滚动 0。
  2. 表单网格：图例底→首字段标签 1440 为 16、390 为 24；字段间距 [32,32,32,32]（取「下一字段标签顶 − 上一字段输入框底」）；末输入框→按钮 32；按钮→页脚 32。
  3. 教练 403：状态块顶 y=152、「返回首页」y=264（与评审预期一致）、可见主按钮 0、`form` 0、页脚 0。
  4. 对比板桌面：1440 轨道 `16px / 348.66px×3`、板高 130.5 单行、每格内容宽 300.66；1024 轨道 `16px / 210px×3`、内容宽 162；斜纹轨 `::before` 宽 16。
  5. 对比明细小字：rgb(142,146,152)（`--text-rail-dim`），板底按透明度合成后对比度 5.51:1（评审预期 5.51）。
  6. 390 对比板：板高 229.5（= 三格 60.5 + 行距 2×8 + 上下内边距 32），标签行 12px 独占一行、数值行第二行；三格格宽 260 / 239.69 / 235.2，与评审者自己的量测数据（`measure.json` → `labelOwnLine` 的 cellBox）逐位一致——报告正文「三格都拉伸到内容宽 260、右缘对齐」与其原始数据不符，只有首格内容自然宽度到 260（深底连成一块，视觉无参差）。
  7. 390 展开详情：`tr.expanded-row` 计算为 `display: block`，详情块宽 324（卡片盒宽 358 − 左右各 1px 边框 − 16px 内边距）、右缘 357 对齐卡片内容右缘；`.kv` 两列 `96px 140px`（kv 内容宽 260 = 324 − 展开卡内边距 64，再减列距 24 得 140）。报告正文的「96px 228px」是 324−96 的直接相减，未扣展开卡内边距与列距；评审者的当前态数据（286 宽 → 值列 102.03px）同样符合本公式。
  8. 入口页（1440 / 390）页脚 0、无横向滚动；403 态页脚 0。
- **浏览器用例（本机浏览器测试脚本，Edge 通道、`--workers=1`，过滤器 `measurements.spec.ts`）**：本单元该文件过滤运行共两次。第一次 10 过 2 挂（同行格 y 相等的错误断言，见下）；第二次 11 过 1 挂——挂的是会员页 390 展开详情断言的算式：`cardWidth − 32` 忘了卡片盒宽含左右各 1px 边框（358 − 2 − 32 = 324），页面值 324 与评审预期、量测脚本一致，属测试算式错误而非页面缺陷；断言改为从卡片计算样式推导内容宽后未再复跑，修正依据为量测数据。`design-system.spec.ts` 体测段本轮过滤运行一次（挂在间距公式错误上）；公式修正与窄屏标签断言（flex 子项 `display: inline` 块化为 `block`）的依据同样是量测数据，修正后未复跑，随整库回归确认。
- **发现与修正（均为测试写法，非页面缺陷）**：
  1. 断言同一行不能比包围盒 y：卡片行 `align-items: center` 使按钮（44px）与文本（23px）的 y 不同，行归属改看 computed `gridRowStart`，y 只用于跨行排序。
  2. 字段间距公式首版取「下一输入框顶 − 上一输入框底」，量到 88.5（32 网格行距 + 下一字段的标签 21 + 帮助 20 与两处 8 间距），属公式错误；改为「下一字段标签顶 − 上一字段输入框底」后为 32。
  3. design-system 窄屏标签断言 `display: inline` 不成立：`inline` 写进 CSS 但作为 flex 子项计算后块化为 `block`（评审者数据同样为 block），断言改为 `block`，独占一行由 `flex-basis: 100%` 保证。
  4. 展开详情宽度断言 `cardWidth − 32` 漏掉卡片 1px 边框，改为按计算样式（边框 + 内边距）推导内容宽再相等。
  5. 量测脚本的临时 vite 启动等待 stdout 的 `Local:` 字样，事件分块会漏掉导致永久挂起（挂 8 分钟无输出）；改为 spawn 即返回、fetch 轮询就绪，并加 150 秒看门狗。

### [2026-12-08] 创建教练请求编号幂等的验证（单元、集成子集、变异核对与并入后的全套）
- **环境**：Windows 11 独立工作树（分支 `feat/coach-request-id`，基于合并提交 `9f5e9ac`）；解释器用主检出的虚拟环境；MySQL 集成用例在专用测试环境（真实 MySQL）上运行。
- **单元**（在 `c716a62e` 上逐个文件运行）：`pytest tests/unit/test_coach_service.py` 34 项、`tests/unit/test_course_logic.py` 25 项、`tests/unit/test_course_catalog_cli.py` 30 项、`tests/unit/test_course_session_cli.py` 11 项、`tests/unit/test_menu_operations.py` 17 项，五个文件合计 117 项通过（此后 `9369bc0e` 给 `test_course_catalog_cli.py` 增到 31 项，五个文件合计 118 项）；契约 `tests/contracts/test_backend_contracts.py` 9 项、`tests/api` 52 项通过；全量 `src.cmd.test unit` 1312 项通过、170 项按入口 deselect（同在 `c716a62e` 上）。
- **MySQL 集成**：新建 `tests/integration/test_coach_request.py` 8 条（落行与操作记录、归一化输入重放、同号不同内容与不同操作者拒绝、CHECK 拒绝未登记操作名、提交结果未知前后核实、同号并发单教练、异号并发 1213 重试双成功），`--collect-only` 核对条数一致。修正后的提交在专用测试环境运行同三个集成文件，42 条全部通过（930.30 秒，2026-12-08）。并发写法遵守既有规则：两个线程用不同管理员账号（无会员或教练档案关联，不在账号行锁与档案关联上互挡）；固定窗口用第二个 Barrier（`threading.local` 只在线程首次调用处等待）与 Event；所有同步原语与结果收集带超时。服务层替身断言预查、锁定复核、回放三核对与操作记录写入的调用次序。
- **首轮结果**：三个集成文件（建档请求编号、课程目录、排课）合计 42 条，24 通过 18 失败；17 条失败是课程目录与排课的既有用例仍按旧签名调用创建教练（缺少请求编号参数），1 条失败是建档核实用例把 pytest 的异常信息对象当成 unittest 的上下文读取；已在后续修正提交里逐处补上请求编号并改正读取方式。
- **发现与修正**：① 服务层替身预置的操作记录最初用占位摘要（64 个 `a`），与服务按 `CoachInput` 现算的 SHA-256 不一致，回放用例以 `ConflictError` 失败——加 `_matching_hash` 助手按同一函数现算摘要，预置记录全部改用；② `CourseLogicTestBase` 原本只替换事务边界与成功日志，`create_coach` 改走更名后的 `_log_request_operation`（`log_event`）后单测会触达真实日志——基类补 `log_event` 替身并记入独立列表，不与成功日志混淆；③ `test_course_session_cli.py` 的课程菜单编号断言（21 排课、22 核实课次、23 结束课次）随新菜单项插入顺移为 22/23/24，设计清单未列该文件，全量单元跑出该失败后同步修正。
- **变异点**（写入两条并发用例的 docstring，已在专用测试环境核对）：同号用例去掉 `_replay_create` 的三项冲突核对——败者拿到记录后直接按 `result_id` 读教练行，回放里的一致性读沿用等锁前快照读不到胜者提交的教练行，败者以 `StorageError("原请求的教练档案不存在，无法重放结果")` 收场；异号用例去掉 `_create_coach_once` 的 1213 重试开关——被回滚一方不再重试，以 `StorageError("保存教练档案失败")` 收场，间歇窗口下也可能双方如此。
- **变异核对**（专用测试环境，每条变异单独运行一次，均失败在被守护的路径上、不是超时）：去掉 1213 重试开关的变异运行 `test_concurrent_different_requests_deadlock_retries_both_succeed`，1 failed / 7 deselected（22.71 秒），失败在 `tests/integration/test_coach_request.py:351` 的 `assert [status for status, _ in outcomes] == ["ok", "ok"]`，实际是 `['ok', 'error']`——被数据库回滚的一方不再重试、以错误收场；去掉回放三项核对的变异运行 `test_concurrent_same_request_single_coach_loser_conflicts`，1 failed / 7 deselected（22.40 秒），失败在 `tests/integration/test_coach_request.py:263` 的 `assert isinstance(errors[0], ConflictError)`，实际错误是 `StorageError('原请求的教练档案不存在，无法重放结果')`——败者不做冲突核对、直接回放，读不到胜者提交的教练行。两条守护均有效。
- **并入排课与预约分支之后的全套**（专用测试环境、真实 MySQL，2026-12-08）：对 `9369bc0`（合并排课与预约分支之后再修正命令行打印顺序的提交）运行全部用例，1761 通过、1 项失败（已知基线 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`），855.30 秒，服务器报告文件名 `<时间戳>-<审计标签>-full.log`（标签含单元代号）；`test_coach_request.py` 8 条全部通过。

### [2026-12-08] 门禁入场的单元、命令行与 MySQL 集成用例（CARD-11）
- **单元**：仓储 22 条断言 SQL 文本（`FOR UPDATE` 位置、参数名）、UTC 转换、来源互斥校验与按预约聚合的组装；服务 47 条按验收要点覆盖三路来源的资格校验、同日与同请求幂等回放、归档会员卡来源拒绝与预约放行、角色与归属权限、载荷摘要快照——替身固定「等锁前的普通读返回旧值、锁定读返回新值」，断言回放与返回视图取锁定读的返回值；用例层 17 条覆盖事务模板（唯一约束 1062 换新事务回放、死锁 1213 同编号重试一次且第二次转存储错误、1205 不重试、提交结果未知挂入场编号、提交成功记操作日志）；命令行 61 条（新增 12 条、1 条改名扩展）按输入序列驱动三路来源登记、确认后生成并打印请求编号、当日查询与按编号核实交互。
- **MySQL 集成**：`tests/integration/test_gym_entries.py` 11 条已在专用测试环境通过（2026-12-08）——同会员同日并发登记恰一条成功且败者回放同一条记录；余额 1 的次卡卡路与预约路并发只扣一次且余额不为负；扣次与操作记录同回滚；同日换来源保首次来源；提交结果未知后按请求编号核实返回原记录；归档会员卡来源拒绝；归档会员归档前的预约放行且 `completed` 预约拒绝（一条用例含两个断言场景）；来源列违反三路互斥 `CHECK`（错误码 3819）；同一预约二次入场违反 `uq_entry_booking`（1062）；不同操作者同一请求编号并发登记按 `ConflictError` 收场；固定窗口死锁重试（两个不同会员同日登记，两个事务在锁定复核后用 Barrier 会合再插入，必然死锁，重试后两份视图都返回且登记调用共 3 次；变异点为去掉重试后败者以存储错误收场）。预约与课次夹具按建表语句逐列直接 INSERT，全部等待带超时。
- **结果**：定向单元 147 条通过（仓储 22、服务 47、用例层 17、命令行 61）；菜单操作契约 17 条、契约测试（unittest 9 条、pytest 12 条）、API 52 条通过；MySQL 集成用例收集 11 条；全量单元 1756 条通过、227 条按标记跳过（既有赠卡规则命令行用例的菜单键集合断言已随新增的键 21～23 同步，同步前为 1749 条通过、2 条失败）。复核后修正两条并发用例：同会员同日用例的两个线程改用不同操作者（同一操作者会在身份复核的账号行锁上提前串行化，测不到争抢会员锁的交错）；两路来源并发扣次用例固定为预约来源先提交、次卡来源后到，交错不再依赖线程调度。
- **并发登记用例的窗口加固**：专用测试环境首轮（被测 `e40a95e`）同日两路并发登记用例在去掉 `lock_for_day` 的 `FOR UPDATE` 后仍通过——用例只有起跑屏障，后到者做幂等预查时的快照是否早于先到者提交取决于线程时序，快照落在提交之后时普通读同样读得到当日记录。已按固定窗口改写：后到者取会员行锁之前先在本事务里做一次普通读（断言读到当日无记录）并宣布到达，先到者取得会员行锁后等该宣布再写入提交，交错由事件顺序保证；改写后的用例与重造的变异对象在专用测试环境第二轮运行，结果见下面两条。
- **专用测试环境结果**（2026-12-08，真实 MySQL）：首轮对 `e40a95e` 运行 `tests/integration/test_gym_entries.py` 整文件，11 条全部通过（249.69 秒）；同日两路并发登记用例按固定窗口改写后（`80f3ad2`），再次运行整文件 11 条全部通过（71.43 秒）。`80f3ad2` 只改了这一条并发用例与两份开发记录，没有改被测源码，也没有改回放操作者核对与死锁重试两条变异所用的用例，这两条沿用首轮对象的结果。
- **变异核对**（变异对象是以被测提交为父的临时提交，不入分支；每条单独一次最窄子集运行）：当日入场记录的锁定读 `lock_for_day` 去掉 `FOR UPDATE`——首轮对象下同日两路并发登记用例仍通过（原因见上一条），用例改写后以 `80f3ad2` 为父重造同一变异，该用例失败，后到者抛 `GymCardNotEligible("次卡余额不足")`（沿用等锁前的快照走首次登记的路径，资格校验读到已扣减的余额）；同日路径对次卡来源再扣一次——首个对象把追加扣次的条件写成「当日首次记录与本次来源是同一张次卡」，在该用例的交错里首次记录来自预约，条件恒为假、变异没有生效，改成「本次来源是次卡」后重造，次卡与预约并发扣次用例失败于余额断言（实际 0，期望 1）；回放去掉操作者核对——同号异操作者并发登记用例失败于「恰一个成功、一个冲突」的断言（实际两个都成功）；入场用例层去掉 1213 的同编号重试——固定窗口死锁重试用例里被死锁回滚的一方以 `StorageError("登记入场失败")` 收场。最终对象下四条变异都被对应用例抓住，失败都落在被守护的路径上，不是等待超时。
- **发现与修正**：独立审计后的修正——当日入场查询的会员编号格式校验移到查询范围判断之前，与会员资格查询入口一致；登记入场的请求编号改在用户确认后生成并打印，与销售入口一致，取消登记时不再产生编号；集成用例固定服务时钟，原「今天」在模块收集时按真实时刻求值，收集与执行跨过门店零点时种子与服务各用一个日期，会确定性假失败；并发用例的屏障会合超时从裸 `BrokenBarrierError` 转成写明会合步骤的断言失败；命令行用例计数更正为 61 条（纯新增 12 条，另有 1 条是既有用例改名扩展）。

### [2026-12-08] 预约的课包不适用业务错误映射用例与否定自查
- **环境**：Windows 11，独立工作树（分支 `feat/booking`）；接口测试用本地虚拟环境解释器运行 `pytest tests/api -q -p no:cacheprovider`。
- **用例**：`tests/api/test_members.py` 新增 `test_lesson_package_not_eligible_maps_to_409`，两条参数各验一次：`LessonPackageNotEligible` 从会员列表接口抛出时返回 409、`action == "continue"`、`errorType == "LessonPackageNotEligible"`、消息等于异常自带消息、`requestId` 与 `recordId` 为 `None`。
- **否定自查**：临时删掉 `src/web/errors.py` 409 分支元组里的 `LessonPackageNotEligible` 再跑该用例，两条参数都失败于 `assert response.status_code == 409`（实际 500，落到兜底分支，`action` 为 `exit`、消息为统一文案）——确认用例守护的是这行映射。立刻还原该文件后复跑，54 项通过（原 52 加新增 2）。
- **结果**：`pytest tests/api` 54 项通过、0 失败；`git diff --check` 干净。本轮不涉及 SQL、约束与并发，未跑 MySQL 用例。

### [2026-12-08] 作废会员卡锁定读口径的替身用例与本地变异核对
- **替身改造**：`_FakeGymCardRepo` 原来在置状态之后让普通读返回已作废的聚合，相当于假设「别人提交的修改对普通读可见」，恰好掩盖了等锁后用旧快照拼视图的缺陷；改为普通读的聚合与锁定读的根行、子表行分别设置，置状态方法按真实仓储语义返回锁定回读的根行。
- **新增用例**：普通读返回「有效」聚合、锁定读返回已作废根行时，幂等分支返回的视图状态是「已作废」且不触发置状态；幂等分支的调用轨迹是根行锁、子表行锁、聚合读；次卡写入分支锁定行余额为 4、普通读聚合余额为 5 时视图取 4、状态取置状态回读行；非管理员加非法编号按新顺序断言权限拒绝且仓储零调用；命令行补一条赠送状态变更抛错时首次销售结果已在输出中、错误照常抛出的用例。
- **本地变异核对**：临时把幂等分支改回用聚合读的根记录与子表行拼视图，「幂等分支返回锁定根行状态」一条用例以状态断言失败（实际值「有效」，期望「已作废」），失败在被守护的锁定口径路径上，不是超时；还原后定向单元全部通过。MySQL 子集与并发用例变异核对已在专用测试环境（真实 MySQL）完成：`tests/integration/test_entitlements.py` 整文件 8 条通过；去掉 `GymCardRepository.lock` 的 `FOR UPDATE` 后，并发作废用例失败于「两个调用返回的视图状态都是已作废」的断言——后到者沿用快照读到「有效」并再写一次，写入值与已提交的相同、行不产生新版本，随后的回读仍是普通一致性读，返回的视图状态还是「有效」——不是超时；去掉 `BookingRepository.has_open_for_package` 的 `FOR UPDATE` 后，同一用例在「作废应抛状态异常」处以未抛出预期异常失败，不是超时。变异一的失败位置与用例说明原先写的不一致（原写先失败于两个视图相等的断言），说明已按实测更正。

### [2026-12-08] 权益查询与作废的单元、命令行与 MySQL 集成用例（CARD-03、05、06、07、09、10、12；PKG-01、02、03、05、06、07、08；SALE-01 命令行部分）
- **单元**：服务层用替身仓储按调用轨迹断言作废课包的加锁顺序（锁定会员行 → 锁定课包行 → 幂等复核 → 占用计数与开放预约检查 → 置状态）；冻结时刻只注入需要固定「今天」的单个用例，避免破坏替身与真视图的 isinstance 断言；用例层验证事务模板（查询入口只读会话、作废入口提交后记操作日志）；命令行按输入序列驱动（产品种类选项、确认问句、日期筛选与分页交互），断言提示与输出不泄露联系电话、体测明细；交付前对改动的每个 Python 文件跑 AST 名字检查（用到的名字都有定义）。
- **MySQL 集成**：`tests/integration/test_entitlements.py` 8 条——售卡后查询与作废后再查询、次卡耗尽资格与期限卡边界日期（生效日当天命中、到期日当天与次日不命中）、筛选与稳定分页（含赠卡来源）、不限期课包（到期日为空）、开放预约拒绝作废的两条消息、两名管理员重复作废的幂等、会员越权按不存在返回，以及 `test_concurrent_void_single_writer` 一条固定窗口并发用例内含两个场景：并发作废只落一次写（对置状态仓储方法 `set_status` 做包装计数，断言只对目标卡执行一次）；作废锁定读撞上并发插入的预约（包装会员行锁把作废线程停在锁定读之前，主线程提交新预约后放行，作废按「存在未结束的预约」拒绝）。预约行不经业务入口、按建表语句直接 INSERT 预置（模块 docstring 说明）；全部等待带超时，超时抛写明步骤的 AssertionError；变异点写进用例 docstring（去掉卡行锁则置状态执行两次，去掉锁定读的 FOR UPDATE 则作废误放行）。
- **结果**：单元用例新增 75 条（连同既有共 81 条）、命令行处理器 48 条（新增 39 条）、菜单操作契约 17 条、契约测试 12 条、API 52 条通过；MySQL 集成 8 条已在专用测试环境通过（2026-12-08，真实 MySQL）。集成用例首轮 7 通过 1 失败，失败是限期课包到期日筛选用例的查询参数写错（已改用晚于到期日的日期）；并发作废用例第一段补了固定窗口（快照先于先到者提交），修正后复跑 8 条全部通过。

### [2026-12-08] 销售事务的单元与 MySQL 集成用例（CARD-02、CARD-08、PKG-04、SALE-01 服务部分）
- **单元**：服务层 46 条（替身仓储加冻结时刻：接续日期从最大到期日衔接、赠卡逐张接续不重叠、锁内复核奖励产品的赠送资格与只赠不卖产品的处理、订单与核实查询的会员范围和错误口径）；用例层 26 条（替身事务上下文：1062 唯一约束冲突换新会话重试回放、第二次冲突转存储错误、1213 死锁用同一编号换新会话重试一次、第二次死锁与非 1213 的 1205 锁等待超时转存储错误、提交结果未知携带请求编号与订单编号、提交成功后记日志且日志失败不影响业务结果）；仓储 25 条（替身会话断言 SQL 文本与绑定参数、聚合装配与不自行提交）；命令行 9 条（输入序列、请求编号在确认后生成并先于提交打印、否认不调用用例层）。死锁重试做过变异自查：临时去掉 `_once` 里的 1213 重试条件，四条死锁相关用例全部以 StorageError 失败，还原后恢复通过。
- **MySQL 集成**：`tests/integration/test_sales.py` 16 条（并发 4 条），每条预置数据的 INSERT 逐列对照建表语句；并发用例沿用会员幂等用例的模式——两个线程用不同前台账号，预查未命中后的 Barrier 固定竞态窗口，需要确定后续交错处再叠加 Event 或对称 Barrier。并发同编号用例：新库操作记录表几乎为空，两条事务的锁定复核（FOR UPDATE）落在同一索引间隙，同时插入会以死锁收场、结局不确定，因此用 Event 把交错钉死——胜者线程插入操作记录后放行，败者线程才进入锁定复核、阻塞在胜者未提交的行上，胜者提交后读到胜者记录按操作者不同回放冲突；变异点：去掉回放 `_replay_gym_card` 的整个冲突判断（操作者、内容摘要与操作名三条件的那个 if），败者拿等锁前的一致性读快照读不到胜者刚提交的订单，败者的「原请求对应的销售订单不完整」存储错误从收结果处（future.result()）直接抛出——线程函数只捕获 ConflictError，用例以该异常收场（只去掉操作者一个条件不会失败：两线程会员与产品不同，内容摘要那一条仍会拒绝）。并发接续用例的变异点：把最大到期日读取的 FOR UPDATE 去掉改成普通一致性读，后到线程沿用等锁前快照读不到先到线程刚提交的卡，「第二张的生效日等于第一张的到期日」断言必然失败。死锁重试两条（售卡与售课包各一，不同操作者、不同会员与产品、不同请求编号）：包装锁定复核让两个事务都在其返回后到 Barrier 会合（threading.local 的 done 标记，死锁牺牲者重试时不再等），两个事务都拿到同一索引间隙的间隙锁后再各自插入操作记录，必然 1213 回滚其一，牺牲者经重试也提交；断言两个结果都是视图、服务层调用共 3 次（胜者 1 + 牺牲者 2，重试在 `_once` 内部循环完成，不再多调 `_once`）、两个编号各自的出现次数排序后是 [1, 2]、订单付款卡或课包各 2 行且操作记录各对应一个请求编号；变异点：去掉 1213 重试，被回滚一方的「保存销售订单失败」存储错误从收结果处直接抛出，用例以该异常收场，而不是超时。
- **运行结果与变异核对**（2026-12-08，专用测试环境、真实 MySQL，对修正后的提交）：整文件 16 条全部通过（含并发 4 条）；四条变异核对逐条运行、临时提交对象不入分支，全部失败在被守护的路径上而不是超时——去掉回放的整个冲突判断后，同编号用例以败者的「原请求对应的销售订单不完整，无法回放结果」存储异常收场；去掉最大到期日读取的 FOR UPDATE 后，接续用例失败于「第二张的生效日等于第一张的到期日」断言；售卡与售课包写入口分别去掉 1213 重试后，对应死锁用例以被回滚一方的「保存销售订单失败」存储异常收场。
- **首轮运行暴露的用例缺陷**：修正前首轮 16 条里 5 条失败，全是用例自身问题——预查未命中后的 Barrier 等待调用带了不存在的关键字参数（一处调用点，同编号与接续两条并发用例各经过它一次、各失败一次）、两条死锁用例按 Logic 内部方法计数导致重试后计数恒少 1（改为按服务层调用计数）、教练身份的 Actor 少带档案编号使身份复核在权限判断前失效；修正提交后整文件通过，产品代码未暴露缺陷。
- **结果**：全量单元、契约与 API 1539 条通过（含本批新增）；MySQL 集成用例 16 条在专用测试环境通过（2026-12-08）；之后对提交 `19cbf37` 在专用测试环境（真实 MySQL）跑全部用例：1746 通过、1 项失败（已知基线 `test_mysql_cli_reaches_login_and_exits`）、201 条警告，用时 6038.93 秒，服务器报告文件名 `20261208-013109-be6a-pre-19cbf37.log`，其中本分支三个集成文件（销售 16 条、卡仓储 13 条、课包仓储 8 条）全部通过。随后并入 dev 最新的课表提交，得到合并提交 `368d16f`，冲突只在三份开发记录；并入后 `src/`、`tests/` 与被测提交的差异只有 dev 侧的四个文件且内容与 dev 相同，本分支未改动 `src/web/` 下的任何文件。课次查询路径经过的 Logic、Service、Repository、模型以及 `src/web/deps.py`、`src/web/security.py` 本分支均未改，该路径只读写 `course_sessions`、`courses`、`coaches`、`rooms`、`bookings` 五张表，与本分支改动的仓储所用的表没有交集，本分支也没有迁移或 DDL 改动，因此全套结果沿用被测提交的那一次；并入后在合并提交 `368d16f` 上本地重跑：`pytest tests/contracts tests/api tests/unit/test_menu_operations.py` 120 条通过，合同 unittest 9 项通过，全量单元 1578 条通过、208 项未选中。
- **并入 dev 之后的全套**（2026-12-08，专用测试环境、真实 MySQL）：对提交 `e181238`（`368d16f` 之上只改文档的回填提交，已含 dev 的课表合并）运行全部用例：1785 通过、1 项失败（已知基线 `test_mysql_cli_reaches_login_and_exits`），用时 1117.43 秒，服务器报告文件名 `20261208-100001-be6a-full-e181238.log`；唯一失败是已知基线，其余（含本分支的三个集成文件）全部通过。


### [2026-12-09] 器械页第五轮修正后的全量验证

- **环境**：Windows 11，独立工作树（分支 `feat/web-equipment`）；第五轮修正两个提交：详情页 `a61d121`（换器械后不沿用上一件翻页期间的占位行）、报修页 `9ae0283`（核对遇到并发改写时等重新读取完成再下结论），另有类型引入修正 `e8eb804`（`Query` 类型改从 `@tanstack/vue-query` 引入，类型导入运行时擦除）。全量 Vitest 与全量浏览器测试在 `9ae0283` 上运行，构建与详情页单元测试在 `e8eb804` 上重跑。本轮只改 `frontend/` 与文档，没有 Python 与 SQL 改动。
- **运行**：提交 `9ae0283` 上 Vitest 全量 `npx vitest run` 508 项通过（31 个文件）；全量浏览器测试 137 项通过，0 项失败 / 不稳定 / 跳过（按文件：`design-system.spec.ts` 54、`equipment.spec.ts` 37、`schedule.spec.ts` 10、`member-create.spec.ts` 8、`member-edit.spec.ts` 9、`member-detail.spec.ts` 6、`members-list.spec.ts` 6、`shell.spec.ts` 7；Edge 通道、`--workers=1`，约 3.4 分钟，退出码 0）。生产构建 `npm run build`（含 `vue-tsc --noEmit`）在 `9ae0283` 与 `e8eb804` 上都通过；详情页单元测试在 `e8eb804` 上 39 项通过。全量 Vitest 第一次运行时 `status-page.test.ts` 的 worker 进程启动失败（文件系统读取错误 `errno -4094 UNKNOWN`，与同时运行的浏览器测试竞争 IO），该文件未执行、退出码 1；资源空出后重跑全部通过。
- **单元（详情页，38 → 39 项）**：新增「上一件器械的第二页还在加载时切到另一件器械：新器械的详情先到也不显示上一件的占位行，新器械的记录返回后才显示」（`a61d121`）。这条用例先在改页面之前运行：失败在「切到新器械后表格 0 行」的断言上，实际 1 行——查询库沿用了上一件翻页期间的占位行（记录「跑带打滑」显示在新器械下面）；改页面后通过。用例构造里换器械时查询键先变为新器械的第 2 页、分页状态回 1 后再变第 1 页，产生两次新器械查询，替身对这两次共用同一个手动返回的 Promise。
- **单元（报修页，34 → 35 项）**：新增「核对期间详情缓存被并发改写且重新读取失败：不给状态结论、不提供「发起新报修」；「刷新状态」重试成功后给出结论」（`9ae0283`）。这条用例先在改页面之前运行：失败在「面板含『暂时无法查询，请稍后再试。』」的断言上，实际面板显示「器械当前状态：可用。……需要报修请发起新报修。」——旧代码立刻按缓存里的过期「可用」下了结论；改页面后通过。另有两条既有用例按新行为改写：「核对期间详情缓存被并发改写：不写入核对取回的旧视图，让详情查询失效；结论按缓存里的当前状态」改为「……等详情查询重新读取完成后按读到的状态下结论」，重新读取改为手动返回的 Promise，补断言读取在途时面板只显示「正在查询器械当前状态…」、按钮禁用，去掉对 `invalidateQueries` 的断言（该分支不再调用它）；「等待取消期间缓存又被别的查询写过：不写入核实视图，让详情查询失效后按缓存里的当前状态下结论」同样改为「……等详情查询重新读取完成后按读到的状态下结论」，`invalidateQueries` 断言去掉。并发改写的模拟写入用内容不同的新对象（查询库对内容相同的结果保留原引用，写同内容不会改变引用、触发不了并发分支）。
- **浏览器用例**：没有改动，本轮没有运行带过滤的浏览器用例；全量结果见「运行」。
- **数据库测试结果的沿用**：本轮没有 Python 与 SQL 改动，未运行 `pytest` 与数据库测试；推送前按既有流程取得 MySQL 测试结果。

### [2026-12-09] 器械页第四轮修正后的全量验证

- **环境**：Windows 11，独立工作树（分支 `feat/web-equipment`）；第四轮修正的 13 个提交（详情页、修改资料页与报修页三组分支并线后的头 `111ebb8`，加报修页取消在途读取的补做 `dfda7be`），全量验证在 `dfda7be` 上运行。本轮只改 `frontend/` 与文档，没有 Python 与 SQL 改动。
- **运行**（提交 `dfda7be`）：Vitest 全量 `npx vitest run` 506 项通过（31 个文件）；生产构建 `npm run build`（含 `vue-tsc --noEmit`）通过；全量浏览器测试 137 项通过，0 项失败 / 不稳定 / 跳过（按文件：`design-system.spec.ts` 54、`equipment.spec.ts` 37、`schedule.spec.ts` 10、`member-create.spec.ts` 8、`member-edit.spec.ts` 9、`member-detail.spec.ts` 6、`members-list.spec.ts` 6、`shell.spec.ts` 7；Edge 通道、`--workers=1`，约 3.2 分钟，退出码 0）；替身路由测试 `pytest tests/api` 150 项通过。
- **单元（详情页，27 → 38 项）**：新增 11 条：换到另一件器械、新器械的维修请求未返回时不沿用上一件的维修行，返回后显示新器械的记录；同一件器械翻页期间仍显示上一页的数据，新页返回后替换（以上 `4044a5f`）；提交在途时请求被取消：回到可提交状态，不进待核实，也不发核对请求（`9614c80`）；核对翻查的命中项形状不合法（只有编号）时跳过继续找，翻完仍找不到按无法核对处理；核对翻查的命中项属于别的器械时同样跳过继续找；完成维修的直接响应形状合法但没有完成时间时进待核实、不显示成功，核对到仍未完成时说明尚未生效；核对翻查到一半换器械时不再翻旧器械后面的页，已发出请求的中止信号已置位；卸载页面时中止核对的翻查（以上 `893eb9a`）；待核实面板里重新提交报废被 409 拒绝（原因是有未完成维修）时保留待核实并记下原因、核对期间动作禁用、被拒处理不另发详情请求；同样被 409 拒绝且核对到已报废时说明无需重复操作，不声称这次成功；重新提交报废被 403 拒绝时待核实面板保留并显示原因，不再被清掉（以上 `d766578`）。
- **单元（修改页，25 → 41 项）**：新增 16 条：提交在途时请求被取消（如会话清除时中止旧请求）时回到可提交状态，不转入待核实，也不发核对请求；待核实面板点「刷新核对」时请求被取消，面板保留、核对说明不变，不记成核对失败（以上 `b087cad`）；草稿只多了首尾空白时提交发出的仍是服务端值，不算改动，离开页面不弹确认对话框；草稿只多了首尾空白、后台刷新改了这个字段时不记冲突，草稿跟随新值，随后只改位置可以保存；草稿修剪后是另一个名称、后台刷新也改了这个字段时照常记冲突，改成带首尾空白的服务端值后冲突清除；草稿改成带首尾空白的 B、刷新也带回 B 时修剪后与服务端值相同，不算冲突（以上 `6e3a54d`）；待核实面板里「重新保存」被明确拒绝时面板与核对说明保留，拒绝原因单独显示，按钮照常可用；被拒后再次重新保存时上一次的拒绝说明不再显示；首次提交被 403 拒绝时表单保持可编辑并在顶部显示后端说明，不进待核实面板（以上 `efb0164`）；PUT 在途时详情缓存被后台刷新写过，成功后不写入响应里的资料，重新读取当前资料并以它进入结果态；PUT 在途时缓存被写过且重新读取失败，仍进入成功态，显示响应里的资料并说明最新资料读取失败；保存成功后的重新读取期间离开页面，不写页面状态，保存照样让器械缓存失效；核实在途时另有一个详情读取没返回，写入核实视图前取消它，迟到的旧值不会盖回缓存与表单；等待取消在途读取期间换了器械，核实视图不写缓存、不写页面状态，只让器械查询失效；等待取消在途读取期间离开页面，同样不写缓存与页面状态；等待取消期间缓存又被别的查询写过，不写入核实视图，改为重新读取后按最新值下结论（以上 `c1a61b5`）。另有两条既有用例的替身由核实视图改为返回反映这次 PUT 的视图，断言由「资料已保存」改为结果面板里的名称与位置就是这次保存的值（`99465a1`）：「结果未知后核实：名称未生效、位置被他人改过（用户没改位置）→ 待核实面板，「重新保存」的位置取跟随后的新值」「结果未知、用户改过的位置核实发现被他人改过：「以我的修改保存」直接按用户的位置发 PUT」。
- **单元（报修页，27 → 34 项）**：新增 7 条：提交在途时请求被取消（如会话清除时中止旧请求）时回到可提交状态，不转入待核实，也不发核对请求；待核实面板点「刷新状态」时请求被取消，面板保留、结论不变，不记成暂时无法查询（以上 `b087cad`）；409 之后详情刷新成维修中时状态卡不替换表单，后端的拒绝说明与已填的描述都保留，提交保持禁用；409 锁定期间详情再读到其他状态时保持锁定，读到器械恢复可用时解除锁定、清掉拒绝说明，可以再次提交（以上 `23ca6dc`）；详情读取在途时核对取回维修中，写入核实视图前取消在途的详情读取，迟到的旧值不会把面板结论盖回可用；等待取消在途读取期间换了器械，核实视图不写缓存、不写页面状态，只让器械查询失效；等待取消期间缓存又被别的查询写过，不写入核实视图，让详情查询失效后按缓存里的当前状态下结论（以上 `dfda7be`）。其中「详情读取在途时核对取回维修中…」一条先在改页面之前运行，失败在「在途读取的中止信号已置位」的断言上，改页面后通过。
- **浏览器用例（项数不变）**：`design-system.spec.ts` 的三条器械详情用例改了断言（`b30c2a5`）：「器械详情页布局（管理员）1440 / 390 宽：资产卡与键值面板按断点排布、维修记录表触控尺寸」与「器械详情页（管理员）390 宽：三枚动作按钮等宽占满列，维修记录卡片没有只含破折号的行」在量测之前先用 `toHaveCount(2)` 等两条维修行渲染出来，量不到行不再算通过；「器械详情页（管理员）720～1152 宽：折行与值列、维修记录表放进面板且「完成维修」完整可见、动作栏三列等宽」的动作说明核对改为先断言两条说明都在，再把每条说明的顶缘与三枚按钮底缘的最大值比较，说明压在按钮上或缺失都过不了。`equipment.spec.ts` 没有改动。
- **数据库测试结果的沿用**：本轮没有 Python 与 SQL 改动；依赖 MySQL 的导入闭包与被测提交 `f08f381`（dev）逐个相同：相对 dev 改动的 Python 文件 4 个（器械路由、响应类型、应用入口与路由测试）都在闭包之外、数据库输入 0 个，闭包各 136 个模块、只在被测 0、只在头 0、内容不同 0（两条核对命令都退出 0）。被测提交的全套结果（赠卡规则用例文件 19 项全部通过，其余模块 1560 通过、1 项已知基线失败 `test_mysql_cli_reaches_login_and_exits`）沿用，没有重跑。

### [2026-12-09] 器械页第三轮修正的验证

- **环境**：Windows 11，独立工作树（分支 `feat/web-equipment`），修正分三个提交：修改页 `5d186f5`、报修页 `3ee0f23`、详情页 `72bed74`；另有一个用例标题修正 `af63b87`，全量验证在它之上运行。本轮只改 `frontend/` 与文档，没有 Python 与 SQL 改动，未运行 `pytest` 与数据库测试。
- **运行**（最终提交 `af63b87`）：Vitest 全量 `npx vitest run` 472 项通过（31 个文件）；生产构建 `npm run build`（含 `vue-tsc --noEmit`）通过；全量浏览器测试 137 项通过，0 项失败 / 不稳定 / 跳过（按文件：`design-system.spec.ts` 54、`equipment.spec.ts` 37、`schedule.spec.ts` 10、`member-create.spec.ts` 8、`member-edit.spec.ts` 9、`member-detail.spec.ts` 6、`members-list.spec.ts` 6、`shell.spec.ts` 7；约 3.2 分钟，退出码 0）。落地过程中另运行：三个页面的单元测试 `npx vitest run tests/unit/equipment-edit-page.test.ts tests/unit/equipment-fault-report-page.test.ts tests/unit/equipment-detail-page.test.ts` 79 项通过（修改页 25、报修页 27、详情页 27）；浏览器用例带过滤串行运行三次——`equipment.spec.ts` 两次，修改页修正后（提交 `5d186f5`）34 项通过、报修页与详情页修正后 37 项通过（Edge 通道、`--workers=1`，各约 1.5～1.7 分钟）；`design-system.spec.ts` 一次，用例标题修正后 1 项通过。
- **单元（修改页，23 → 25 项）**：新增「核对期间详情缓存被并发改写：不写入核对取回的旧视图、表单不跟回旧值，重新读取后按最新值下结论」「核对期间缓存被并发改写且重新读取失败：停在面板说明暂时无法查询，「重新保存」不可用；刷新核对成功后恢复可用」。原「未改动任何字段时保存：按最新观察到的服务端值提交」改写为「表单值与当前资料相同时点保存：不发请求、不显示「资料已保存」，表单顶部说明没有需要保存的改动」。另有四条用例的结尾按新行为改写（表单值等于服务端值时保存不再发请求，改为显示说明）：「「放弃我的修改」：冲突字段恢复服务端值并解除冲突；此时表单与服务端值相同，保存不发请求」（原用例名以「随后保存提交服务端值」结尾）、「结果未知、用户改过的位置核实发现被他人改过：面板里出现冲突提示条，「重新保存」禁用；放弃我的修改后表单等于服务端值，重新保存不发请求」（原用例名以「放弃我的修改后带服务端位置重发」结尾，原断言是发第二次 `PUT`）、「草稿改成 B、刷新也带回 B：不算冲突，保存可用，提交发出的名称是 B」（原断言是提交名称 B）、「记下冲突后把草稿改成服务端值：冲突清除，保存恢复可用（草稿已等于服务端值时不发请求）」（原断言是提交服务端值）。
- **单元（报修页，23 → 27 项）**：新增「点「发起新报修」先重取详情：进行中按钮显示「正在刷新…」且不开框，重取成功且仍可用才打开确认框」「点「发起新报修」重取失败：不开确认框，未确认结果面板保留，上方显示刷新失败的原因」「上一次核对失败后再点「刷新状态」：进行中只显示核对中的说明，不显示上一次的「暂时无法查询」」「核对期间详情缓存被并发改写：不写入核对取回的旧视图，让详情查询失效；结论按缓存里的当前状态」。上一轮的两条按「先重取、后开框」改写：「打开「发起新报修」确认框会重取详情：重取到维修中时面板结论换成当前状态，确认后保留面板、描述仍只读」改为「点「发起新报修」重取到维修中：不开确认框，面板结论换成当前状态，「发起新报修」不再提供」，「打开确认框重取到器械已报废：确认后同样保留待核实面板」改为「点「发起新报修」重取到器械已报废：不开确认框，待核实面板保留」。「器械可用时「发起新报修」先确认：取消停在面板，确认后表单恢复、描述保留、无待核实面板」只在点「发起新报修」后多等一次重取再找确认框，断言不变。
- **单元（详情页，24 → 27 项）**：新增「待核实时「修改资料」是禁用按钮并引用共用说明，点击不跳转；核实完成后恢复为进入修改页的链接」「待核实面板里「重新提交」完成维修收到 401：不发维修记录查询，面板保留，不显示拒绝提示」「报废提交与待核实面板里重新提交报废收到 401：不失效缓存、不显示拒绝提示，待核实面板保留」。「报废结果未知：自动核对未生效停在待核实面板，动作禁用；「刷新核对」查到已生效后按报废完成展示」按新行为改写三处：引用共用说明的按钮由取第一枚断言为「报修」改为按顺序断言「修改资料」「报修」「报废」三枚，说明文字改为含「修改资料」，核实完成后补断言「修改资料」恢复为链接。
- **浏览器用例（`equipment.spec.ts` 32 → 37 项）**：新增「mock：修改页没有改动时点保存不发请求，只说明没有需要保存的改动」「mock：修改页待核实时放弃全部冲突修改后，重新保存不发请求并回到表单」「mock：详情待核实时「修改资料」是禁用按钮并说明原因，核实完成后恢复为链接」「mock：发起新报修先重取详情，重取到器械已转维修中时不开确认框、保留未确认提示」「mock：再次核对进行中只显示核对中的说明，不显示上一次的失败结论」；既有用例的断言没有改。`design-system.spec.ts` 的「器械详情页（管理员）待核实态：两枚禁用按钮指向同一条非空说明，页面上没有空的 .action-note」按「报修」「报废」的名字取元素，多出第三枚禁用按钮（「修改资料」）不影响原断言；标题与断言在提交 `af63b87`（`test(frontend-e2e): 待核实动作格的说明用例改成三枚按钮`，1 个文件，+6 / −2）改成三枚——按「修改资料」「报修」「报废」的顺序各取一枚，逐个断言禁用且 `aria-describedby` 指向同一条非空说明，项数不变，改后单独过滤运行 1 项通过。

### [2026-12-09] 器械页第二轮修正后的全量验证

- **环境**：Windows 11，独立工作树（分支 `feat/web-equipment`）；第二轮修正的四个提交在同一条链上（表单组 `dedf87a`、`253178a`，拣选自另一分支的核实组 `df69a02`、`4854c27`），文档对齐提交 `da770db` 只改 `docs/architecture/frontend.md` 一行，`frontend/`、`src/`、`tests/`、`sql/` 子树与 `4854c27` 相同（`git diff 4854c27 HEAD --stat -- frontend src tests sql` 无输出），全量结果沿用到 `da770db`。
- **运行**：提交 `4854c27` 上全量浏览器测试 132 项通过，0 项不稳定 / 失败 / 跳过（按文件：`design-system.spec.ts` 54、`equipment.spec.ts` 32、`schedule.spec.ts` 10、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`shell.spec.ts` 7；Edge 通道、`--workers=1`，约 3.3 分钟）；Vitest 全量 463 项通过（31 个文件）；生产构建 `npm run build`（含 `vue-tsc --noEmit`）通过；替身路由测试 `pytest tests/api` 150 项通过。
- **数据库测试结果的沿用**：本轮改动只在 `frontend/` 与文档，无 Python 与 SQL 改动；集成测试与命令行入口导入的模块与被测提交 `2219eae` 逐个相同（两条导入闭包核对都通过），该提交的全套结果共 1689 项，1688 项通过、1 项已知基线失败（`test_mysql_cli_reaches_login_and_exits`，周期任务回调占位所致），结果沿用。两条核对命令输出的最后一行：「改动 Python 文件 4 个，闭包内 0 个；数据库输入 0 个；其他改动按目录：{'docs': 6, 'frontend/src': 17, 'frontend/tests': 11}」；「被测 2219eae 闭包 133 个模块，头 da770db 闭包 133 个模块；只在被测 0，只在头 0，内容不同 0」。

### [2026-12-11] 销售办理页第一轮独立审计后的用例补充与全量验证

- **环境**：Windows 11，独立工作树（分支 `feat/web-sales-desk`）；在最终头 `7a290c5f` 上做全量验证。前端命令在 `frontend/` 目录运行，单元与浏览器测试固定在 UTC+8；合同测试与替身路由测试在工作树根目录用项目虚拟环境运行，不连接数据库。
- **用例补充**：`7a290c5f` 在 `sales-desk-page.test.ts` 末尾补两条。浏览器存储不可用：点「确认销售」后出现「浏览器存储不可用」的提示，销售接口没有被调用，存储里没有待核实记录，已选的会员、产品与付款方式保留。提交返回 401：停在待核实面板，待核实记录保留一条，核实接口没有被调用，也没有重发提交。产品代码不变。
- **数字更正**：12-10 条目「销售办理页的本地验证」里「与相邻四个销售相关文件合计 49 项」应为「相邻三个」：49 项是 `sales-desk-page.test.ts` 15、`sales-api.test.ts` 13、`sales-pending.test.ts` 6 与 `pending-commands.test.ts` 运行 15 之和，办理页文件单列之后相邻的是后三个。补两条用例之后这四个文件合计 51 项。
- **验证**（`7a290c5f`）：`pytest tests/contracts` 12 项通过；`pytest tests/api` 164 项通过。`frontend/` 下 `npx vitest run` 全量 31 个文件 428 项通过；`npm run build` 通过。开发服务器运行时 `frontend/` 下 `PLAYWRIGHT_CHANNEL=msedge npx playwright test --workers=1` 全量 101 项通过、0 失败（约 1.9 分钟；按文件：`design-system.spec.ts` 46、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`sale-orders.spec.ts` 4、`sales.spec.ts` 5、`schedule.spec.ts` 10、`shell.spec.ts` 7）。
- **遗留问题**：真实接口联调待执行；并入前面的分支之后在全量上再跑一遍。

### [2026-12-10] 销售办理页最终头的全量验证与类型修正

- **环境**：Windows 11，独立工作树（分支 `feat/web-sales-desk`）；前端命令在 `frontend/` 目录串行运行，单元与浏览器测试固定在 UTC+8；后端替身路由测试用项目虚拟环境运行，不连接数据库。
- **处理**：文档提交 `fb5efc0` 上全量验证失败：生产构建（含 `vue-tsc --noEmit`）报 15 处类型错误，全量 Vitest 2 项失败（导航守卫与外壳的用例把 `/front/sales` 当作未实现入口），全量浏览器测试 101 项里 1 项失败（会员列表页用例对销售办理链接的变暗样式断言）。修正提交 `80049d3`（5 个文件，新增 22 行、删除 7 行）与 `a67f8af`（3 个文件，新增 3 行、删除 3 行）之后重跑，全部通过。
- **命令与结果**（均在 `a67f8af`）：
  - 工作树根目录 `pytest tests/api -q -rs -p no:cacheprovider`：164 项通过（本单元不改 Python 代码）。
  - `frontend/` 下 `npx vitest run`：31 个文件 426 项通过。
  - `frontend/` 下 `npm run build`：类型检查与打包通过。
  - `frontend/` 下先启动开发服务器（`npx vite --host 127.0.0.1 --port 5173 --strictPort`），再运行 `PLAYWRIGHT_CHANNEL=msedge npx playwright test --workers=1`：101 项通过、0 项失败，约 2 分钟。按文件：`design-system.spec.ts` 46、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`sale-orders.spec.ts` 4、`sales.spec.ts` 5、`schedule.spec.ts` 10、`shell.spec.ts` 7。
- **说明**：`members-list.spec.ts`、`navigation.test.ts`、`shell.test.ts` 的更正只是把销售办理从「未实现入口」名单里拿掉，用例条数不变。真实接口联调待执行。

### [2026-12-10] 销售办理页的本地验证
- **环境**：Windows 11，独立工作树（分支 `feat/web-sales-desk`，起点并入销售订单分支后的合并提交）；前端依赖已安装，单元与浏览器测试固定在 UTC+8、串行运行。
- **命令与结果**：在 `frontend/` 执行 Vitest——起点合并提交上全量 29 个文件 400 项通过；接口与待核实登记提交（`c949401`）后 `sales-api.test.ts`（追加 5 项）与 `sales-pending.test.ts`（6 项）通过；页面提交（`daaa295`）后 `sales-desk-page.test.ts` 15 项通过与相邻三个销售相关文件合计 49 项通过。Playwright 过滤集（`sales.spec.ts` 与 `design-system.spec.ts`）在浏览器用例提交 `5995fdc` 上通过：首轮 48 项通过、3 项失败（根因与修正见下，都在用例侧），修正后 51 项全部通过（本机浏览器测试脚本、Edge 通道、串行运行，约 1.2 分钟）。本轮不含 Python 改动，未运行 `pytest`。
- **踩过的点**：
  - 确认对话框打开时的可见主按钮不是「确认」而是「再检查一下」：确认对话框的安全选项（取消）是主按钮、确认按钮非破坏性时是次按钮，对话框打开时页面自己的主按钮降为次按钮；设计系统用例改按「再检查一下」断言这一层级。
  - 提交网络中断与 503 `verify` 同样按结果未知处理：HTTP 适配把网络错误包成没有状态码的 `ApiError`，结果未知的判断对「没有状态码」同样成立，页面照样自动按编号核实；用例最初按「网络错误不自动核实」写，改为「核实一次、404 停在待核实面板、记录保留」后与实现一致。
  - 结果面板赠卡行的 `toHaveText` 按整段 `textContent` 比较：序号、名称与生效期是相邻 `span`、中间没有空白文本节点，拼接后没有空格（「1赠周卡2026-12-10 至 2026-12-17」），带 `\s+` 的正则不匹配，改用精确字符串断言。

### [2026-12-10] 销售订单页面独立审计意见修正的验证（含越界空页文案的变异核对）
- **环境**：Windows 11，独立工作树（分支 `feat/web-sale-orders`）；前端依赖已安装，单元与浏览器测试固定在 UTC+8。
- **处理**：独立审计发现的修正——次卡来源类型与三处测试样例按合同收窄为购买形（赠送只出现在期限卡上，样例对调成「次卡购买、期限卡赠送」的组合）、订单列表空状态补越界空页文案（照会员列表页的三分支写法）、两个订单单元测试文件各补一条 403 用例与越界空页文案、每页条数切换等断言，并把 503 样例与几处用例标题改成与合同、断言一致的写法。
- **命令与结果**：在 `frontend/` 执行 `npx vitest run`，全量 27 个文件 379 项通过（`sales-api.test.ts` 8、`order-list-page.test.ts` 14、`order-detail-page.test.ts` 8）；`npm run build`（类型检查与生产构建）通过，来源类型收窄未引发编译错误；`npx playwright test` 全量 95 项通过、0 失败（`sale-orders.spec.ts` 4、`design-system.spec.ts` 45）；替身路由 `pytest tests/api` 164 项通过（仓库根目录）。以上全量数字在代码提交 `8f341bd` 上运行确认；修正期间的单元与浏览器过滤集（`sale-orders.spec`、`design-system.spec -g "订单"` 2 项）在提交前运行通过。
- **变异核对**：把 `OrderListPanel.vue` 空状态的越界空页分支临时去掉后运行 `order-list-page.test.ts`，越界空页用例失败在标题断言（期望「这一页没有订单记录」，实际显示空库文案「还没有销售订单」）；恢复分支后该文件 14 项全部通过，改动与本次修正一致。

### [2026-12-10] 销售订单查询与详情页的本地验证
- **环境**：Windows 11，独立工作树（分支 `feat/web-sale-orders`，已并入销售路由分支 `feat/web-sales`）；前端依赖已安装，单元与浏览器测试固定在 UTC+8。
- **命令与结果**：在 `frontend/` 执行 `npm test`，全量 Vitest 376 项通过（27 个文件；较合并基线新增 27 项——`sales-api.test.ts` 8、`order-list-page.test.ts` 12、`order-detail-page.test.ts` 7，`navigation.test.ts` 的已实现入口清单断言随之更新）；`npm run build`（类型检查与生产构建）通过；Playwright 过滤集（`sale-orders.spec.ts` 与 `design-system.spec.ts`）49 项通过（本机浏览器测试脚本、Chromium 通道、单 worker，约 1 分钟；`sale-orders.spec.ts` 4 项、`design-system.spec.ts` 含追加的订单列表与详情页核对项）。以上在代码提交 `9b601f7` 的工作树上运行。替身路由 `pytest tests/api` 164 项通过（仓库根目录、专用虚拟环境解释器，合并提交与文档提交各跑一次）。
- **踩过的点**：
  - Playwright 报告里的用例行号与源文件行号有固定偏移（同一文件两次运行偏移一致），核对用例的内容版本以用例名为准，不要按报告行号回源文件对行。
  - 390 宽移动端表格的列名前缀是 CSS `::before` 生成内容、不是 DOM 文本，断言用 `getComputedStyle(element, '::before').content` 取值。
  - `.seg button` 在全局 `box-sizing: border-box` 下实际高度 42px（既有分段控件），触控尺寸断言按 ≥ 42px 写，与 `design-system.spec.ts` 既有用例一致。
  - Scoreboard 相邻 `span` 的文本连接后没有空格，页码断言写「第2 / 2页」。
  - Vue Test Utils 的 `get(...)` 返回没有 `.exists()`，可能不存在的元素用 `find(...).exists()`；导航触发的 `router.replace` 要 `await flushPromises()` 等路由落定后再读查询参数。

### [2026-12-09] 赠卡规则第四轮评审修正后提交的专用测试环境结果（含替换启用版本时在售复核的变异核对）
- **环境**：专用测试环境（真实 MySQL），被测提交 `1c7e123`；相对上次整文件运行的 `cd32efa`，本分支改动的源码文件是 `src/services/lesson_package_product_service.py`（替换启用中的规则前复核触发课包在售；文档字符串）与 `src/ui/cli/handlers/product.py`（提示上限与停用确认文案），都在赠卡规则模块里。
- **命令**：与 `tests/README.md` 的专用 MySQL 入口是同一条命令，在专用测试环境检出被测提交后的仓库根目录执行：设置 `PYTEST_ADDOPTS="tests/integration/test_gift_rules.py -q -p no:cacheprovider"`，运行 `python -B -X utf8 -m src.cmd.test mysql --config <专用测试配置路径>`。
- **整文件**：`tests/integration/test_gift_rules.py` 19 passed（原 18 条加新增 1 条），74.81 秒。
- **变异核对**：变异对象以被测提交为父、只改 `src/services/lesson_package_product_service.py`，临时构造、不入分支；单独运行一次，同一条命令并在 `PYTEST_ADDOPTS` 里加 `-k test_replace_requires_saleable_trigger_when_inheriting_active` 只选那一条用例。对象失败在用例守护的断言上，不是超时：

| 变异 | 对象 | 改法 | 被守护的用例与失败点 | 结果 |
|---|---|---|---|---|
| m6 | `1374099de9caba397bc41e29e7bfaad5e475f874` | 替换规则时去掉「原版本启用而触发课包已停售则拒绝」的判断 | `test_replace_requires_saleable_trigger_when_inheriting_active` 失败于 `DID NOT RAISE InvalidState`（`match="触发课包产品已停售"` 处没有抛出预期异常） | 1 failed / 18 deselected，5.46 秒 |

- **全套结果的沿用**：相对上次整文件运行的 `cd32efa`，本分支自己的改动是赠卡规则模块的两个源码文件（见环境）、三个单元测试文件与文档：赠卡规则模块由上面的整文件结果覆盖，命令行提示的上限与文案没有 MySQL 集成用例、由单元用例覆盖。其间并入的 dev 提交逐字等于 dev（`21db7a5`，课表查询），并入前后赠卡规则模块及其依赖的源码逐字相同。全套结果的沿用理由与 `cd32efa` 一条相同，不重跑。

### [2026-12-09] 赠卡规则第四轮评审修正的本地验证
- **环境**：Windows 11，独立工作树（分支 `feat/gift-rules-pr`）；用主检出的虚拟环境解释器在工作树根目录运行。
- **本地验证**：`python -B -X utf8 -m src.cmd.test unit` 1437 项通过；`python -B -X utf8 -m pytest tests/contracts -q -p no:cacheprovider` 12 项通过；`python -B -X utf8 -m pytest tests/api -q -p no:cacheprovider` 91 项通过；`python -B -X utf8 -m pytest tests/integration/test_gift_rules.py --collect-only -q -p no:cacheprovider` 收集 19 项（新增一条：原版本启用而触发课包停售时替换被拒且无数据变更、停用原版本后替换成功、恢复在售后启用成功）。
- **新增单元用例**：服务层三条（原版本启用而触发课包停售时替换被拒且没有任何写入、原版本停用时照常替换、课包在售时照常替换）；命令行三条（奖励数量超过有符号 INT 上限在提示处被拒后重输、规则编号超过有符号 BIGINT 上限在提示处被拒后重输、列表的触发课包编号 0 仍表示全部），另把停用确认文案的断言换成「已有的赠送不变」并断言不再出现「销售」。集成用例在专用测试环境运行的结果见上一条。

### [2026-12-08] 器械表单页第二轮自动审计修正的验证

- **环境**：Windows 11，独立工作树（分支 `feat/web-equipment`），基线提交 `01b170f`；修改页与两组测试在提交 `dedf87a`，建档页、前端合同与开发记录在其后的提交。
- **运行**：单元测试按文件运行：修改页 23 项、建档页 19 项，共 42 项通过。生产构建 `npm run build`（含 `vue-tsc --noEmit`）通过。浏览器用例按「建档|修改页|修改资料」过滤运行 `equipment.spec.ts`：第一次 10 项通过、1 项失败——新增的「修改页结果未知后位置被他人改过，重新保存不带旧位置」构造有误，核对取回的详情把名称写成了提交值，页面按「用户要改的字段都已是提交值」直接进入结果态，待核实面板不停留，断言面板文案超时；把核对取回的视图改为旧名称加他人改过的新位置（体现「这次保存还没有生效」）后，第二次运行 11 项全部通过（chromium，45.1 秒）。
- **范围说明**：本轮改动只在 `frontend/` 与文档，不涉及后端与数据库，未运行数据库测试，结果沿用基线。

### [2026-12-08] 器械页第二轮自动审计修正（详情页与报修页）的验证

- **环境**：Windows 11，独立工作树（分支 `fix/web-equipment-verify`，先快进到器械分支 `01b170f`）；本轮只改 `EquipmentDetailPage.vue`、`EquipmentFaultReportPage.vue`、两个单元测试文件与 `equipment.spec.ts` 的详情页与报修页用例区段，无 Python 改动，未跑数据库测试。
- **单元**：`equipment-detail-page.test.ts` 新增「待核实面板里『重新提交』完成维修被 409 拒绝：保留待核实并立即核对，核对到已完成按成功展示且不再重发」「重发被 409 拒绝且记录仍未完成：面板保留并显示拒绝原因」，成功路径的断言改为「维修记录 35 已标记为已完成。」并断言不含「恢复为可用」（22 → 24 项）；`equipment-fault-report-page.test.ts` 新增「2xx 形状不对进面板：说明可以点『刷新状态』查询而不是暂时无法查询」「结果未知的响应是服务要求退出：进入待核实面板后不再发任何请求」「上一次核对到可用、再次核对失败：结论回到暂时无法查询，不再提供『发起新报修』」「打开『发起新报修』确认框会重取详情：重取到维修中时面板结论换成当前状态，确认后保留面板、描述仍只读」「打开确认框重取到器械已报废：确认后同样保留待核实面板」（18 → 23 项）。`npx vitest run tests/unit/equipment-detail-page.test.ts tests/unit/equipment-fault-report-page.test.ts` 47 项通过；`npm run build`（`vue-tsc --noEmit` + `vite build`）通过。
- **浏览器用例**：`equipment.spec.ts` 新增「mock：完成维修结果未知，重新提交被拒后核对到记录已完成」「mock：报修结果未知且核对失败时不给发起新报修」，原「完成维修确认后记录完成且器械恢复可用」补成功提示只报记录状态的断言。按过滤 `-g "报修|完成维修|报废|待核实|未确认|新报修"` 运行 13 项通过（Edge 通道）。首轮 12 项通过、1 项失败：新用例把「刷新状态」按钮当作待核实提示条的子元素去定位，报修页该按钮在表单操作区而不在提示条内，改用页面级定位后全过。

### [2026-12-08] 器械页两组修正并线后的全量验证

- **环境**：Windows 11，独立工作树（分支 `feat/web-equipment`），最终提交 `b7fb303`（提交链：合并提交 `464880e` → 开发记录提交 `c0d2905` → 浏览器用例修正 `b7fb303`，后者只改 `frontend/tests/e2e/equipment.spec.ts` 一条用例：该用例开头单独放宽超时到 60 秒——等待要超过详情查询 30 秒的新鲜期——并把 `visibilitychange` 事件改为带冒泡派发，查询库监听的是 `window` 上的事件，原先在 `document` 上派发不冒泡的事件到不了那里，后台刷新不会触发）。
- **运行**：开发记录提交 `c0d2905` 上 Vitest 全量 449 项通过（31 个文件）；生产构建 `npm run build` 通过；替身路由测试 `pytest tests/api` 150 项通过。`b7fb303` 只改浏览器用例文件，不在这三项的输入里，结果沿用。最终提交 `b7fb303` 上全量浏览器测试 128 项通过 / 0 失败，约 3.2 分钟（按文件：`design-system.spec.ts` 54、`equipment.spec.ts` 28、`schedule.spec.ts` 10、`member-create.spec.ts` 8、`member-edit.spec.ts` 9、`member-detail.spec.ts` 6、`members-list.spec.ts` 6、`shell.spec.ts` 7；Edge 通道、`--workers=1`）。
- **数据库测试结果的沿用**：单元测试（`src.cmd.test unit`）1398 项通过、155 项按选择模式排除，在并线前的基线提交 `be82f57` 上运行；`git diff be82f57..b7fb303 -- src tests sql` 无差异，结果沿用。集成测试与命令行入口导入的模块与被测提交 `2219eae` 逐个相同（两条导入闭包核对都通过），该提交的全套结果是 1688 项通过、1 项已知基线失败（`test_mysql_cli_reaches_login_and_exits`，周期任务回调占位所致），结果沿用。两条核对命令输出的最后一行：「改动 Python 文件 4 个，闭包内 0 个；数据库输入 0 个；其他改动按目录：{'docs': 6, 'frontend/src': 17, 'frontend/tests': 11}」；「被测 2219eae 闭包 133 个模块，头 b7fb303 闭包 133 个模块；只在被测 0，只在头 0，内容不同 0」。

### [2026-12-08] 器械页 PR #61 第一轮自动审计八条意见的修正验证与合并核对

- **环境**：Windows 11，两条并行修正分支共用基线 `be82f57`：建档、修改资料、离开守卫与关键字的修正在 `feat/web-equipment`（7 个提交），报修、完成维修、设计决策与前端合同的修正在 `fix/web-equipment-verify`（4 个提交）；合并提交 `464880e`（父提交 `f40cedb`、`4d5d306`）。
- **合并冲突的核对**：冲突两处。前端合同第 7 节器械段一行两侧各改了不同的句子，按「建档句、修改句与行尾离开确认句取建档侧改写，报修句取报修侧改写」拼合，拼后逐句核对：旧的「查到进入详情」「转为维修中即已登记」「“重新提交”遇 409 按已登记处理」等说法不再出现，每个句子只出现一次；同段上下文里只有一侧改动的列表关键词句（最长 100 个码点）与详情页完成维修翻查句自动合并，通读确认句子完整。`equipment.spec.ts` 两侧在相邻位置各插用例，自动合并后共 28 条（原 22 条 + 新增 6 条），文件顶部的 import 与辅助常量各只有一份；保留的两处「报修已登记」断言都在拿到服务端维修记录编号的成功面板用例里。
- **运行**：单元测试按文件分两组：建档页、修改页、列表页与接口 4 个文件 55 项通过；报修页 18 项、详情页 22 项共 2 个文件 40 项通过。浏览器用例按过滤运行，两侧各 10 项通过（Edge 通道）。合并提交上文件级 Vitest（上述 6 个单元测试文件）95 项全部通过，生产构建 `npm run build`（含 `vue-tsc --noEmit`）通过。

### [2026-12-08] 器械分支并入课表与登录页后的合并验证

- **环境**：Windows 11，独立工作树（分支 `feat/web-equipment`），合并提交 `a6e3f70`（父提交：器械分支 `4a04e59` 与 dev `21db7a5`，dev 侧含课表、登录页及课表的两轮自动审计修正）。
- **合并结果**：冲突 12 个文件。代码与合同文件取并集，其中 `src/web/main.py`、`src/web/schemas.py`、`frontend/src/app/createApplication.ts`、`frontend/tests/unit/navigation.test.ts` 与 `docs/architecture/backend.md` 与上次预合并的内容逐字相同（导入与路由注册按字母序、器械模型在前课次模型在后、会员已实现入口含器械与课次路由族）；`styles.css` 器械分节在前、课表分节在后，器械分节末尾补回窄屏媒体块的闭合括号；`design-system.spec.ts` 两处冲突均为器械核对在前、课表与课次详情核对在后，两侧共用的布局骨架行各复制一份；三份开发记录两侧条目都保留（dev 条目在前、本分支条目在后，同标题的两条全量核对条目中器械一条加「（器械分支）」后缀）；`frontend/tests/README.md` 的三个共享段落取 dev 新版、器械两段保留；`frontend.md` 第 8 节以 dev 整段为底插入器械的验证句串（保留 dev 的 63 项数字）。功能清单自动合并，相对 dev 仅器械七行（FE-EQ-01～07 的状态与开发备注，FE-EQ-03 另含验收要点）变化。
- **运行**：`pytest tests/api` 150 项通过（16:52:28–16:52:38）；`src.cmd.test unit` 1398 项通过、155 项按选择模式排除（16:52:48–16:53:22）；Vitest 全量 434 项通过（31 个文件，16:53:33–16:54:15）；生产构建通过（16:54:37–16:54:57）；全量浏览器测试 122 项通过 / 0 失败，约 2.2 分钟（按文件：design-system 54、schedule 10、equipment 22、member-create 8、member-detail 6、member-edit 9、members-list 6、shell 7；16:55:11–16:57:44）。各项验证串行运行。
- **数据库测试结果的沿用**：全套数据库测试已在预合并提交 `8d7c52b` 上取得 1552 项通过、1 项已知基线失败（`test_mysql_cli_reaches_login_and_exits`，周期任务回调占位所致）；本次合并提交的 `src/`、`tests/` 子树与该提交逐字相同（`git diff 8d7c52b HEAD -- src tests` 无差异），结果沿用。

### [2026-12-08] 账号管理分支并入当前 dev 后的合并验证

- **环境**：Windows 11，独立工作树（分支 `feat/web-accounts`）；合并提交 `25eb5f3`（账号管理 `181b190` 并入 dev `21db7a5`，冲突 13 个文件，`docs/feature-list.csv` 自动合并），修正提交 `4886f99` 补回合并时丢失的三行开发记录（见下）。
- **合并处理**：代码文件取并集——`src/web/main.py` 与 `schemas.py` 的导入按字母序、路由注册按既有顺序，`createApplication.ts` 与 `navigation.test.ts` 的路由与导航期望两边合并；`styles.css` 的 dev 分节在前、本单元「账号管理」分节追加在文件末尾（`{` 与 `}` 各 362 个）；`design-system.spec.ts` 两侧用例都保留（共 33 个 `test(`）；两个 README 以 dev 版为底补回本单元段落；`frontend.md` 第 8 节以 dev 整段为底，本单元的句子不带并线前计数追加，新计数在本条与该节末句记录；三份开发记录两边条目都保留，git 对齐产生的孤立标题（完整条目在公共区）删除。
- **合并核对**：本地的合并比对脚本对合并提交报出的「父提交有而结果没有」的行逐条核对，除一处外都是被另一侧改写；真实丢失是开发日志三行（第四轮审计条目的「变更内容」「原因」两行与建档页条目的「变更内容」行），`fix(accounts)` 提交 `4886f99` 从 dev 版补回，补后开发日志相对 dev 无删行。本地的字符级比对脚本对两个父提交逐文件核对：对账号管理父提交的差异只有 dev 带来的内容（其中 `frontend.md` 第 8 节按约定删除了本单元并线前的计数字串），对 dev 父提交的差异只有本单元的账号内容。
- **命令与结果**：`pytest tests/api` 157 项通过（dev 91 + 本单元 66）；`src.cmd.test unit` 1405 项通过、155 项排除；Vitest 全量 407 项通过（29 个文件）；生产构建通过；全量浏览器测试 100 项通过 / 0 失败（按文件：`accounts.spec.ts` 10、`design-system.spec.ts` 44、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7；Edge 通道、`--workers=1`）。
- **集成测试结果的沿用理由**：本分支只增加 Web 路由、路由测试与页面；本地的导入闭包核对脚本以 `check` 模式确认改动的 Python 文件（`src/web/main.py`、`src/web/routers/accounts.py`、`src/web/schemas.py`、`tests/api/test_accounts.py`）都不在依赖 MySQL 的导入闭包里（闭包内 0 个）；以 `same` 模式确认闭包内 133 个模块与被测提交 `2219eae` 逐个相同（只在被测 0，只在头 0，内容不同 0），而 `2219eae` 与专用测试环境全套的被测提交 `0f0f370` 的闭包差异只有两个产品服务文件的文档字符串（该轮修正提交只改文档字符串与注释），全套结果沿用 `0f0f370` 那次：1494 项中 1493 项通过、1 项已知基线失败 `test_mysql_cli_reaches_login_and_exits`（周期任务回调占位），满足「其余全部通过」的要求。
- **两条核对命令的输出末行**：`改动 Python 文件 4 个，闭包内 0 个；数据库输入 0 个；其他改动按目录：{'docs': 6, 'frontend/README.md': 1, 'frontend/src': 15, 'frontend/tests': 10}`；`被测 2219eae 闭包 133 个模块，头 4886f99 闭包 133 个模块；只在被测 0，只在头 0，内容不同 0`。

### [2026-12-08] 结果未知 503 固定消息的用例断言与变异自查
- **环境**：Windows 11，独立工作树（分支 `fix/web-outcome-unknown-message`，基于 dev `21db7a5`）；被测对象是 `src/web/errors.py` 的 `gym_error_handler` 与 `tests/api` 三处用例。
- **新增断言**：`test_members.py::test_create_reports_unknown_outcome_with_identifiers` 补 `body["message"]` 等于固定消息「请求结果尚未确认，请查询原请求」、`"提交结果未知" not in response.text`，并加 `caplog` 夹具（`caplog.at_level(logging.ERROR, logger="src.web.errors")`）断言 `caplog.records` 里恰有一条 logger 名 `src.web.errors`、级别 ERROR、`getMessage() == "提交结果未知"`、`extra` 四项 `error_type="OutcomeUnknownError"`、`request_id` 等于用例常量、`record_id == 12`、`detail == "提交结果未知"`（`extra` 字段用 `getattr(record, "…", None)` 取）；`test_auth.py::test_unknown_commit_error_preserves_record_id_as_string` 补 `response.json()["message"]` 等于固定消息；`test_sessions.py::test_business_errors_keep_the_shared_contract` 在 `if status < 500:` 之后补 `else` 分支，断言其余 5xx 统一输出「服务暂时不可用，请联系维护人员检查。」。
- **变异自查**（两轮，各自临时改回再还原）：变异一把消息选择改回原样（5xx 一律固定文案）并去掉日志调用，两条「请求结果尚未确认」断言失败（`2 failed`）；变异二保留固定消息选择、只去掉日志调用，auth 用例通过而会员用例的 `caplog` 断言失败（`1 failed, 1 passed`）。还原正式实现后全部恢复通过。
- **本地数字**：`pytest tests/api` 91 项通过；契约 `pytest tests/contracts` 12 项通过、`unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项 OK；全量 `src.cmd.test unit` 1339 项通过、155 项 MySQL 排除、0 失败。改动文件另做了 AST 名字定义检查，无未定义名字。
- **独立审计后的补充**：共享错误契约用例的参数表补一行未分类的业务异常（异常基类 `GymError`）→ 500、`action = exit`、统一的服务不可用文案，把兜底分支也钉住；否定自查把兜底分支的状态码临时改成 503，这一行失败于 `assert 503 == 500`，还原后通过；补后 `pytest tests/api` 92 项通过。

### [2026-12-08] 赠卡规则评审修正后提交的专用测试环境结果（含翻页页号断言的变异核对）
- **环境**：专用测试环境（真实 MySQL），被测提交 `cd32efa`（`cd32efa92d8dc8ba863843b7b7ae4ec3016e191f`）；相对下一条的被测提交 `66f21a6` 只改了文档和集成用例的断言，`src/` 逐字相同。
- **命令**：与 `tests/README.md` 的专用 MySQL 入口是同一条命令，在专用测试环境检出被测提交后的仓库根目录执行：设置 `PYTEST_ADDOPTS="tests/integration/test_gift_rules.py -q -p no:cacheprovider"`，运行 `python -B -X utf8 -m src.cmd.test mysql --config <专用测试配置路径>`。
- **整文件**：`tests/integration/test_gift_rules.py` 18 passed，320.97 秒。
- **变异核对**：每个变异对象以被测提交为父、只改一个源码文件，临时构造、不入分支；每个对象单独运行一次，同一条命令，`PYTEST_ADDOPTS` 里加 `-k <被守护的用例名>` 只选那一条用例。五个对象都失败在用例守护的断言上，不是超时：

| 变异 | 对象 | 改法 | 被守护的用例与失败点 | 结果 |
|---|---|---|---|---|
| m1 | `537d21c2f7c9a30f23bdbe2eb25e7417d890a24a` | 替换规则时新版本的启用状态改取锁前快照行 | `test_replace_and_toggle_concurrency_max_one_active` 失败于 `assert replaced.is_active is True`（实际 False） | 1 failed / 17 deselected，25.94 秒 |
| m2 | `6ced722889e20f4477f6f05e53dd99f18ab15495` | 启用规则时不检查奖励产品的赠送资格 | `test_gift_disable_vs_activate_concurrency` 失败于 `DID NOT RAISE InvalidState` | 1 failed / 17 deselected，25.04 秒 |
| m3 | `8e3755db3018bcee2a3ea1a51626b9a0286a05ae` | 引用翻页退回按当页条数判断结束 | `test_gift_disable_rejects_101_reference_rules` 失败于用例的防挂断言「引用规则的翻页超过 3 页仍未结束」 | 1 failed / 17 deselected，25.48 秒 |
| m4 | `2a3b00f792ccde8a192dbc7d775f9950238fc39b` | 启停写入后的回读改回普通一致性读 | `test_replace_same_value_deactivate_readback_uses_locked_row` 失败于 `assert all(rule.is_active is False for rule in set_active_returns)` | 1 failed / 17 deselected，26.53 秒 |
| m5 | `cce046af408bbef3c1c547bd5c892e88fa35b513` | 引用翻页的页号恒为 1（第 1 页被读两次） | `test_gift_disable_rejects_101_reference_rules` 失败于新补的 `assert pages == [1, 2]`（实际 `[1, 1]`） | 1 failed / 17 deselected，8.41 秒 |

- **m5 的用意**：m3 只能说明翻页能读到最后一页并到达锁定复核；评审意见指出只断言调用次数时分不清「第 1 页请求两次」，所以用例补了页号序列与锁定的触发课包编号两处断言。m5 专为新补的页号断言而造：页号恒为 1 时第 1 页被读两次、累计 200 条即结束，锁定复核仍读到 101 条引用而拒绝（拒绝消息与调用次数两处断言照样满足），只有 `assert pages == [1, 2]` 能抓住它——实测正是失败在这一句。
- **全套结果的沿用**：本提交相对 `66f21a6` 只动文档与集成用例的断言（`src/` 与 `tests/unit/` 逐字相同），全套结果沿用下一条的说明，不重跑。

### [2026-12-08] 赠卡规则修正后提交的专用测试环境结果
- **环境**：专用测试环境（真实 MySQL），被测提交 `66f21a6`（`66f21a6683899a37d67708838b5e6bd09e04fad4`）。
- **命令**：同上一条——设置 `PYTEST_ADDOPTS="tests/integration/test_gift_rules.py -q -p no:cacheprovider"`，运行 `python -B -X utf8 -m src.cmd.test mysql --config <专用测试配置路径>`；变异对象单独运行时在 `PYTEST_ADDOPTS` 里加 `-k <被守护的用例名>`。
- **整文件**：`tests/integration/test_gift_rules.py` 18 passed，383.47 秒。
- **变异核对**：四处修正各做过一次单独运行，去掉或改回修正后各 1 failed / 17 deselected，都失败在用例守护的断言上、不是超时（变异对象临时构造、不入分支）：
  - 替换规则时新版本的启用状态改取锁前快照行：`test_replace_and_toggle_concurrency_max_one_active` 失败于 `assert replaced.is_active is True`（实际 False），22.52 秒。
  - 启用规则时不检查奖励产品的赠送资格：`test_gift_disable_vs_activate_concurrency` 失败于 `DID NOT RAISE InvalidState`，22.91 秒。
  - 引用翻页退回按当页条数判断结束：`test_gift_disable_rejects_101_reference_rules` 失败于用例的防挂断言「引用规则的翻页超过 3 页仍未结束」，24.00 秒。
  - 启停写入后的回读改回普通一致性读：`test_replace_same_value_deactivate_readback_uses_locked_row` 失败于 `assert all(rule.is_active is False for rule in set_active_returns)`，22.74 秒。
- **全套结果的沿用**：并入 dev 后的全套是对提交 `cfdce6f` 跑的（1560 passed / 1 failed，唯一失败是已知基线 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`）；之后的评审修正提交（`0959088`、`c8a88c3`、`5853881`、`d82fbed`、`66f21a6`）只改了三个源码文件——`src/db/lesson_package_gift_rule_repo.py`、`src/logic/product_logic.py`、`src/services/gym_card_product_service.py`（都是赠卡规则模块）——以及它们的用例和文档，其余模块与 `cfdce6f` 逐字相同；赠卡规则模块由上面的整文件结果覆盖，全套结果沿用、不重跑。
- **补断言**：评审意见指出本用例只断言调用次数时分不清「第 1 页请求两次」，已补页号序列与锁定的触发课包编号两处断言；本条只改用例，`src/` 未动。

### [2026-12-08] 赠卡规则修正的本地验证与并发用例窗口改法
- **环境**：Windows 11，独立工作树（分支 `feat/gift-rules-pr`）；用主检出的虚拟环境解释器在工作树根目录运行。
- **修正前失败形态**：先只加用例再改源码各跑一次。引用翻页回归用例（分页替身 101 条、每页 100）失败于防挂断言 `AssertionError: 引用规则的翻页没有结束`，不是挂死；启停回读用例失败于回读 SQL 不含 `FOR UPDATE`；规则写入编号回填用例失败于 `AssertionError: None != 11`（提交结果未知时异常不带规则编号）。
- **本地验证**：改源码后定向单元 `pytest tests/unit/test_lesson_package_product_service.py tests/unit/db/test_lesson_package_gift_rule_repo.py tests/unit/test_product_logic.py tests/unit/test_gym_card_product_service.py tests/unit/test_gift_rule_cli.py -q` 171 项通过；`pytest tests/contracts tests/api tests/unit/test_menu_operations.py -q` 81 项通过；`unittest discover -s tests/contracts -p test_backend_contracts.py` 9 项通过；`pytest tests/integration/test_gift_rules.py --collect-only -q` 收集 18 项（含新增两条：101 条引用的停用拒绝、替换路径同值停用的锁定回读核对），集成用例随后在专用测试环境运行，结果见上一条。
- **并发用例窗口改法**：替换与启用并发、停赠与启用并发两条用例由 Barrier 同时起跑改为双向握手的固定窗口——带 `gate.hold` 标记的被测线程在首次普通读（REPEATABLE READ 快照建立）后 `snapshot_ready.set()` 并等 `release`，竞争线程等 `snapshot_ready` 后写入、`finally` 里 `release.set()`——保证竞争写入落在被测线程快照建立之后；`_lock_after_snapshot_window` 定义上移到第一条使用它的用例之前，函数体不变。规则初始停用的并发用例改断言恰一方成功、失败方只能是业务拒绝或 1213 死锁；无引用路径回归的启用线程等待超时即抛 AssertionError，用例收尾再等线程退出。


### [2026-12-08] 赠送启停返回视图根记录的替身用例与固定窗口并发用例（GIFT-01～03）
- **替身单元用例**：把 `_FakeRepo.get` 换成返回旧快照根记录（可销售）的函数，`repo.root` 是锁定行（已停售），四条路径（启用、无引用停用、锁定复核时引用已消失的停用、幂等分支）各断言返回视图的 `is_sale_enabled is False`——根记录若取快照行会带回可销售状态，断言按方向写、不恒真。
- **MySQL 并发用例**：`test_gift_disable_view_reflects_concurrent_sale_toggle`——固定窗口助手 `_lock_after_snapshot_window` 加 `repo_class` 参数并包装 `GymCardProductRepository.get`（原三条用例的规则仓储窗口行为不变）：停赠线程在首次普通读（快照建立）后宣布并等放行，停售线程（OTHER_ADMIN）等宣布后停售产品 7 并提交，提交后在 `finally` 放行。断言两头：停赠返回视图 `is_sale_enabled is False` 且 `is_gift_enabled is False`；新连接查库根表销售状态与子表赠送状态都关闭。等待全部带 60 秒超时，超时抛 `AssertionError` 并写明是哪一步。
- **结果**：定向单元 170 条通过；新增的 MySQL 并发用例 `test_gift_disable_view_reflects_concurrent_sale_toggle` 在专用测试环境（真实 MySQL）通过（对提交 `e7ea14b` 运行 `tests/integration/test_gift_rules.py -k gift_disable_view_reflects`，1 passed / 15 deselected，30.77 秒）；变异核对用临时提交把 `GymCardProductService._set_gift` 的视图根记录改回锁前的普通读（`return _to_view(locked_root, child)` 改成 `return _to_view(products.get(target_id), child)`），同一子集 1 failed / 15 deselected，30.09 秒，失败于 `tests/integration/test_gift_rules.py:797` 的 `assert disabled.is_sale_enabled is False`（实际值 `True`），并发用例抓住了变异，临时提交不入历史；对提交 `cfdce6f` 跑全套：1560 passed / 1 failed / 201 warnings，5099.41 秒，唯一失败是已知基线 `test_mysql_cli_reaches_login_and_exits`，其中 `tests/integration/test_gift_rules.py` 16 条全部通过；之后并入 dev 的登录页合并（只改前端与文档），`src` 与 `tests` 不变，沿用这次全套结果。


### [2026-12-07] 验证持续集成浏览器测试作业的绿、红路径与跳过路径的检验情况
- **环境**：GitHub Actions（PR #48 / #49 / #51，分支 `ci/frontend-e2e` 与临时分支 `ci/e2e-red-check`、`ci/e2e-skip-check`）；浏览器测试作业固定 `ubuntu-24.04`、Node 22、Playwright 1.57 安装的 Chromium，绿路径不改用例；当时合并引用上的浏览器用例是 5 个文件、41 项。
- **绿路径**：https://github.com/ZnLuAr/CS2-G3-SE/actions/runs/47750224126 ——「前端变更检测」命中（改动含 `frontend/`），浏览器测试作业 1 分 14 秒通过；现有 backend / frontend / mysql 三作业同时通过（mysql 2 分 43 秒，与新作业并行，不互相阻塞）。
- **红路径**：https://github.com/ZnLuAr/CS2-G3-SE/actions/runs/47750707347 ——临时分支把 `shell.spec.ts` 登录页标题断言的期望文案改错，作业 1 分 07 秒失败；用例先失败、自动重试 1 次仍失败（配置的 `retries: process.env.CI ? 1 : 0` 在 CI 生效）。`gh run download -n playwright-failure` 取回产物，含 `playwright-report/index.html`（可直接打开）与 `test-results/<用例>/trace.zip`（含 retry1 目录，可用 `npx playwright show-trace` 回放）。
- **跳过路径**：临时 PR #51（分支基于当时的 dev 头 `df0d61ae`，只多一个空提交，不含任何 `frontend/` 改动）触发的运行 https://github.com/ZnLuAr/CS2-G3-SE/actions/runs/47751840225 里只有现有三个作业，照常通过。PR 事件运行的是合并引用上的工作流，这个分支的工作流取自 dev、没有新增的两个作业，所以这次运行没有检验到跳过行为；跳过路径要等工作流改动合入后，由不含前端改动的推送或 PR 检验。PR 事件的路径过滤看的是 PR 的累计差异：PR #48 追加只改 `docs/` 的提交后浏览器测试仍会运行（https://github.com/ZnLuAr/CS2-G3-SE/actions/runs/47751323482，51 秒再次通过），这符合预期。
- **踩坑**：第一版作业用 `ubuntu-latest`，该标签已指向 26.04，Playwright 1.57 的 `install --with-deps` 不支持给 ubuntu26.04 装系统依赖，作业 13 秒即失败（https://github.com/ZnLuAr/CS2-G3-SE/actions/runs/47749690158）；作业固定到 `ubuntu-24.04` 后通过。

### [2026-12-07] 体测记录验证（FE-MEASURE-01～03）
- **环境**：Windows 11，独立工作树（分支 `feat/web-measurements`，基于 dev 的 `87e63ef`）；后端 pytest（替身数据库）与前端 Node 25.2.1、Vitest 4.1.12（jsdom，`TZ=Asia/Shanghai`）；`npm ci`、全量 vitest、`npm run build` 串行执行。
- **后端替身**：`npx pytest tests/api`，99 项通过（基线 52 + 新增 47）。覆盖 camelCase 输出、Decimal 字符串转换、naive 时刻 422（无 `fields`）、数值格式 422 的 `fields` 不回显体测值、403 / 404 / 409、503 `verify` 的 `recordId`、`/compare` 先于 `/{id}` 匹配、非法路径编号。
- **前端单元**：`npx vitest run`，24 个文件 262 项通过（基线 168；新增 `measurements-api` 20、`measurements-query` 25、`measurements-list-page` 12、`measurement-record-form` 25、`measurement-compare` 12，`navigation` 计数同步过渡入口）。覆盖守卫正反例、API 参数与取消信号、数值规范化与进位、地址栏分页、列表页两角色的渲染与错误态、录入表单状态机（校验、成功、422 行内、结果未知双分支）、对比选项排序与差值符号、直跳换会员的重置。
- **构建**：`npm run build`（`vue-tsc --noEmit` + `vite build`）通过。
- **未运行**：`measurements.spec.ts` 10 项与 `design-system.spec.ts` 体测布局 1 项已编写未执行（任务范围只写不跑）；真实 API 联调 0 项。
- **发现与修正**：
  1. FastAPI 0.150 里 `member_id: BusinessId = Query(alias="memberId")` 这种默认值写法会丢掉 Pydantic 的 Annotated 约束（`"abc"` 能穿过校验进路由），改为 `Annotated[BusinessId, Query(alias=...)]` 后 422 正常。界外发现：`members.py` 既有的可选参数联合形式 `Query(None)` 保留 pattern 但丢 `AfterValidator`，两种写法行为不同，值得后续核对。
  2. 数值正则 `^\d{1,5}\.\d{2}$` 因回溯放过 `"0172.00"`（`\d{1,5}` 退回匹配 4 位），改为 `^(0|[1-9]\d{0,4})\.\d{2}$`；前端守卫同步。
  3. 教练页的 403 专用错误态（带「返回首页」）原来嵌在 `v-else-if="data"` 模板内，数据级 403 没有数据、走不到这个分支，只显示无动作的通用错误；把该分支提到错误链顶层。
  4. 对比区的 `pair` 计算属性对刚录入、还没进选项列表的记录编号做非空断言，列表重取前会抛错；改为缺失时返回 `null`（对比查询暂停），列表重取后自动发出。`selectRecord` 的分支方向与其文档说明相反（新记录晚于当前较早一条时却设置了较早框），修正后补用例覆盖两个方向。
  5. 测试写法：普通对象里的 `ref` 不解包，`auth` 替身要用 `reactive` 包（照 `member-detail-page.test.ts` 先例）；假时钟下 `setValue` 必须 `await`，否则字段错误的 `watch` 在提交之后才跑、把错误删掉；jsdom 的 `datetime-local` 不接受带秒的值（`"2026-12-07T10:00:30"` 被清空），用分钟精度。
  6. 审计修正：对比下拉与成功提示原直接截取 UTC 字符串，跨天时与浏览器时区差一天、与页面脚注自相矛盾，改用 `shared/format` 的格式化函数；e2e 只读断言用 `toBeDisabled` 语义错（该匹配器只认 `disabled` 属性，只读输入真跑必超时），改 `toBeEditable({ editable: false })`；前端守卫 `TWO_DECIMALS` 收紧到与后端同一条正则并补前导零用例（第 2 条的「前端守卫同步」至此落实）；同一路由直跳换会员（手改地址栏）时组件不重挂载，待核实面板的冻结输入与对比下拉选中值原样残留，重新提交会把请求发给旧会员——改为表单整体重置、对比查询键内嵌响应式会员编号（原一次性求值导致换会员后不重取）并清掉不在新选项里的旧选中值。迟到结果的守卫先只拦了成功分支，复审后补全到全部分支：引入提交代号（开始提交、重置、卸载时自增），`send` / `verify` 在每个 `await` 之后先核对代号，不一致的失败与结果未知直接丢弃、成功只失效查询缓存；共补单元测试 8 项与浏览器用例 1 项（提交在途时经地址栏换会员），重跑全量通过。

### [2026-12-07] 课程管理页创建结果按模板编号核实与写操作在途防护（审计修正）
- **环境**：同前两段（独立工作树 `feat/web-courses`，基线 `f339105`）；Vitest、`npm run build` 与过滤浏览器用例在工作树 `frontend/` 经本机浏览器测试脚本（Edge 通道，`--workers=1`）运行，后端路由测试用主检出虚拟环境、替身 Logic。
- **现象与改法**（独立审计逐条裁定后采纳的修正）：
  1. 创建在提交阶段失败时结果未知：后端提交已发起后抛出的 `OutcomeUnknownError` 带 `record_id`，Web 层 503 `verify` 错误体回填 `recordId`。新建面板拿到编号后自己按编号查询详情（独立核实键，禁用缓存与重试），与提交内容（名称、说明、默认时长）比对：一致按成功处理，写入详情缓存并进入详情面板；按编号查不到（404）或不一致停在待核实，前者提示「提交大概率没有生效」并保留重新提交；没有编号的（服务返回前失败、网络错误、超时）保留原做法，把列表按提交名称筛选由管理员人工核对。`tests/api` 新增带编号的 503 映射用例，Vitest 与浏览器用例各补带编号分支。
  2. 写操作在途时面板不可关闭或切换：新建面板提交中或核实中时关闭与离开确认返回「不允许」；详情面板暴露写操作在途标志（保存、归档、恢复或核实在途为真），页面点行与「新建模板」时据此拦下。
  3. 标签分区的待核实状态随分区卸载清除：进编辑态时分区被卸载、收不到完成通知，编辑入口直接重置；在途请求完成时分区已卸载则不再向页面发出状态变更。
  4. 删两处走不到的目标模板监听（页面换目标是整块重建面板，监听收不到变化）与对应单元用例。
  5. 其余小修正：修改遇 404 切回查看态再重新拉详情；待核实分支的「收起」在写操作在途时禁用；移除按钮的可访问名称带上标签名；表格名称格加 `title` 提示完整名称；删新建面板没有调用方的关闭接口。
  6. 文档与清单：`src/web` 课程路由的模块说明删掉指向尚未存在的标签路由文件一句（随标签路由分支加回）；功能清单 FE-COURSE-04 / 05 / 06 删掉复制来的标签进度句与浏览器用例运行数字，FE-TAG-01 / 02 / 03 各写各功能并改「开发中」，改后用逐格核对脚本对照基线提交确认七行各只有状态与备注两格变化；前端合同补课程页用例计数句。
- **实际运行**：`pytest tests/api -q` 112 项通过（基线 111，新增 1 项）；`npm test` 全量 250 项通过、零未处理错误（26 个文件；课程页 7 个文件 82 项——此数对应 `07a23654` 之后的运行时点，本轮随后三个提交又新增用例 4 项，轮末为全量 254 项、课程页 86 项；新增/改写见上文各条）；过滤浏览器用例 `courses.spec.ts` 20 项全部通过、`design-system.spec.ts` 课程页 10 项全部通过（各第一遍 19/20 与 9/10，唯一失败同因：移除按钮可访问名称变化后用例定位没跟上，更新定位后通过）；`npm run build` 通过。
- **未运行**：全量浏览器用例待在最终提交上重跑；真实 API 联调 0 项。

### [2026-12-07] 课程管理页浏览器用例第一遍运行与修正
- **环境**：独立工作树（分支 `feat/web-courses`，提交 `a802156`），经本机浏览器测试脚本单 worker 全量运行（Edge 通道），随后用同一脚本带过滤器运行课程页用例修正。
- **第一遍结果**：全量 50 通过、22 失败。逐条对照运行日志归因，分项合计 22：18 条是用例写错（`openCourses()` 没先登录，表格等不到行 7 条；`FormField` 把必填星号放在 `<label>` 里，`getByLabel` 精确匹配取不到必填字段 7 条，改按控件角色取，不改共享组件；列表失败拦截 `route.abort()` 后继续 `fulfill` 报「Route is already handled」1 条；「清除筛选」「无权访问」严格模式命中多个元素 2 条；待核实标题断言用 `heading` 角色而提示条标题实为 `p` 元素 1 条），1 条对比度配对取错背景元素（分区本身只有分隔线没有底色，透明被量测当黑色，改取真正带底色的所在面板），3 条是页面缺陷（1024 宽横向溢出，`scrollWidth` 1186 对视口 1024）。
- **页面修正与量测**：1024 下六列全禁折行的表格最小内容宽 906 超过主区可用 744（长名称格 452 是主因），页面被撑出横向滚动。中窄屏（720-1279）给课程名称列限宽 280px 省略（行高保持表格统一的 48px，1024 下名称列不窄于 120px），720-1023 侧栏收抽屉后内边距占比更大再收到 240px。一次性脚本量测：1440/1280/1024/720/719/390 六档 `scrollWidth === clientWidth`，≥720 行高 48、表头 40，≤719 沿用折行规则。
- **修正后的深层用例错误**（登录修好后页面真正渲染才暴露）：列表加载失败用例的「后台刷新失败」分支写的是切分段，但切分段是换查询键，占位数据下失败只走替换式分支，改走真实触发路径（详情面板开着时点「新建模板」让列表缓存失效重新验证）；修改模板的详情替身没有按 PUT 分流、也没模拟服务端持久化，面板回读拿到旧资料；标签分区换目标的行选择没限定课程表格（面板里的标签表格也有 `tbody`）；添加结果待核实用例的 POST 拦截无条件回 503，「重新提交」也拿到 503，按提交次数分流。
- **过滤运行结果**：`courses.spec.ts` 19 项，三次运行 14→16→18 通过，最后一次的 1 项失败是刚修的提交分流（两次 503、重新提交 409），对照页面代码路径修正后未再单独验证；`design-system.spec.ts` 课程页 10 项全部通过（含三档布局、对比度）。Vitest 全量 242 项通过、`npm run build` 通过（每轮修正后都重跑）。
- **未运行**：全量浏览器用例待在最终提交上重跑；真实 API 联调 0 项。

### [2026-12-07] 课程标签分区验证（第二段）
- **环境**：同第一段（独立工作树 `feat/web-courses`，Vitest jsdom 与 `npm run build` 在工作树 `frontend/` 运行，不连 MySQL、不占用 5173）。
- **准备**：`course-tag-section.test.ts` 直接挂载分区组件，`provide` 四个标签方法（`listCourseTags`、`addCourseTag`、`removeCourseTag`、`listAllCourseTags`）的 `vi.fn()` 对象；对话框打桩沿用第一段写法。结果未知用例通过让全量列表返回「含 / 不含目标标签」控制比对结论，2000 条上限用恰好 2000 个标签的数组验证。
- **前端单元**：`npm test`（Vitest）全量 242 项通过、零未处理错误（第一段基线 224，新增 18 项）。
- **前端构建**：`npm run build` 通过。
- **浏览器用例（已写；当日第一遍全量运行，50 通过、22 失败，见上文「课程管理页浏览器用例第一遍运行与修正」）**：`courses.spec.ts` 追加 5 项（标签分区翻页与换目标回第 1 页、添加格式校验与成功、409 重复提示、移除确认与 `removed: false` 与 403 保留、添加结果待核实按全量比对与 409 退出），共 19 项；`design-system.spec.ts` 追加标签分区布局（三宽度触控与表格行高、分区标题是唯一 h3）与标签分区对比度（浅色与深色）2 项，课程页共 10 项。
- **发现与修正**：
  1. `resubmit` 遇 409（重复添加，说明上一次已生效）没有退出待核实，错误提示条被待核实警告条遮住：409 分支补 `setPending(null)`，并用单元测试固定「重新提交遇 409 → 退出待核实」。
  2. 「刷新失败保留表格」的单元用例先写成换每页条数（查询键变化走挂起态而非刷新），改用 `refetchQueries` 让同一条查询真的失败一次。
  3. `npm run build` 类型检查抓出 3 处：`FormField` 的 `error` 属性不接受 `null`（改 `?? undefined`）、两个浏览器用例的 `new Response(409)` 构造参数错误（改 `new Response(null, { status })`）。
- **未运行**：浏览器用例累计 29 项（14 + 8 + 5 + 2；两段任务都只写不跑，当日已开始运行，见上文）；真实 API 联调 0 项。

### [2026-12-07] 容器部署演练（issue #27）

- **环境**：GitHub Actions 一次性 ubuntu runner（自带 Docker 与 Compose v2），`.github/workflows/deploy-rehearsal.yml`；用只含占位值的 `.env`（演练里显式把 `SEED_DEMO_DATA` 改为 1，模板默认关闭）与容器版 `config.json` 模拟干净机器部署。对提交 `f82cbf7`（其后的提交只改本笔记）以 `workflow_dispatch` 手动触发（当时 PR #50 与 dev 在三份开发记录上有合并冲突，GitHub 在 PR 有合并冲突时不运行 `pull_request` 事件的工作流，所以推送分支不会自动触发演练；手动触发不影响验证内容）；运行 47759953881，全部通过，总耗时约 77 秒。
- **各项结论**：`docker compose config` 校验、`docker compose build`、`docker compose up -d` 通过；启动后轮询 `POST /api/auth/login` 第 3 次探测成功（站点就绪，`up -d` 已按健康检查等到 MySQL 就绪）；`GET /login` 返回 200 且含应用挂载点（Caddy 托管页面）；未登录 `GET /api/members` 返回 401；直接刷新 `GET /profile` 返回 200 且为 `index.html` 回退；演示账号 `demo_member` 登录返回 `accessToken`；`docker compose restart` 后第 3 次探测仍可登录（数据卷保留）；`docker compose down -v` 后重新 `up -d`，第 3 次探测登录成功（引导脚本重新建表与生成演示数据）。
- **发现与修复（三次失败，均在演练工作流上定位）**：第一次（运行 47751357714，44 秒失败）backend 容器 `exec: "/app/deploy/entrypoint.sh": permission denied`——Windows 检出不保留 git 可执行位，脚本以 0644 进入镜像，Dockerfile 增加 `chmod +x`。第二次（47751658781，取 compose 日志产物定位）backend 循环重启、每轮输出 `数据库错误：无法读取数据库初始化脚本`——Dockerfile 的 `COPY main.py sql/ ./` 对目录只复制内容，初始化脚本被铺到 `/app` 根而 `db init` 在 `/app/sql/` 下找不到，改为 `COPY main.py ./` 与 `COPY sql/ ./sql/` 两行。第三次（47756486935，51 秒失败）frontend 容器 `unable to find user caddy`——`caddy:2-alpine` 官方镜像默认以 root 运行、没有创建 caddy 用户，容器启动时 Docker 在镜像 `/etc/passwd` 里解析 `USER caddy` 失败，改为按数值 `USER 1000:1000` 运行（不依赖镜像用户表；`/srv` 产物与 Caddyfile 只读即可，数据目录已在 `/tmp`）。
- **覆盖范围**：演练只验证独立运行方式（compose 直接发布站点端口、纯 HTTP）；接入既有 Caddy 网关（外部网络、网关侧站点片段、TLS 证书签发）与真实服务器部署未在目标环境执行。后续经网关发布与真实服务器部署的实测见 2026-12-12 的「固定名称部署的 VM、VPS 与重启数据保留复测（deploy/compose）」条目；TLS 证书签发未覆盖。

### [2026-12-07] 课程模板路由族与课程管理页验证（第一段）
- **环境**：Windows 11，独立工作树（分支 `feat/web-courses`，基线 `3402b40`）；后端解释器用主检出虚拟环境，路由测试用替身 Logic、不连 MySQL；前端 Vitest（jsdom）与 `npm run build` 在工作树 `frontend/` 运行。
- **准备**：替身路由测试用 `FakeCourseLogic` 按脚本返回 View/Page 或抛业务异常，断言路由方法、路径参数、查询参数与状态码映射；页面单元测试 `provide` 功能域 API 的 `vi.fn()` 对象与应用上下文替身，挂载用 `createMemoryHistory`；浏览器用例用 `page.route()` 拦截五类地址（列表与创建共用一个正则、按请求方法区分；详情、状态动作、标签、移除标签各自独立），结果待核实的中间态用未 resolve 的 Promise 扣住请求。
- **后端**：`pytest tests/api -q` 111 项通过（基线 52，新增 59 项：四种角色读接口与可见范围、创建 / 编辑 / 状态动作的参数校验与权限、异常到状态码的映射）。
- **前端单元**：`npx vitest run` 224 项通过、零未处理错误（基线 168，新增 56 项）。`courses-api` 12 项（请求方法、路径、查询参数、取消信号、`isCourseView` 形状校验）；`course-list-query` 6 项（地址栏读写、非法值静默回落、越界守卫）；`course-validation` 5 项（名称与说明按码点计长、时长区间与规范化）；`course-create-panel` 8 项（校验不通过不发请求、422 行内与表单级、待核实的刷新核对与重新提交）；`course-detail-panel` 17 项（渲染、修改、归档恢复、结果未知各分支）；`course-list-page` 8 项（空库主按钮、越界回跳提示、面板切换与缓存失效）。
- **前端构建**：`npm run build` 通过。
- **浏览器用例（已写；当日第一遍全量运行，50 通过、22 失败，见上文「课程管理页浏览器用例第一遍运行与修正」）**：`courses.spec.ts` 14 项（列表渲染与导航高亮、筛选地址栏与刷新还原、越界回第 1 页、失败替换式与后台保留、空库与筛选无结果、创建成功、创建 422、创建结果待核实、详情打开收起与焦点归还、归档、恢复、修改、归档结果待核实、非管理员无权访问）；`design-system.spec.ts` 追加 8 项（列表 / 新建 / 详情三个布局、一页一个主按钮、表格行焦点环、浅色与深色对比度、390 宽长名称折行与动作按钮）。
- **发现与修正**：
  1. 单元测试替换注入的 API 对象时，对 `appContext.provides` 记录直接赋值写不到注入对象上：VTU 的 `global.provide` 落在应用上下文，组件实例的 `provides` 是其原型链子对象；要按注入键取出 api 对象本身再覆盖它的方法（临时探针测试定位）。
  2. 详情面板的核实查询最初复用详情缓存键：查不到（404）把错误写进同一条缓存，正在观察详情的 `useQuery` 被连带打成错误态、整个面板被替换，停不到待核实；改用独立的核实键（`['course', owner, courseId, 'verify']`）。
  3. 新建面板结果未知分支的守卫用 `busy`（恒真）使「重新提交」永远被拦、按钮文案被替换；改用提交中的标志判断，并补「取消」按钮。
  4. jsdom 没有实现 `scrollIntoView`，相关用例先在 `Element.prototype` 打桩；焦点断言要 `attachTo: document.body`。
  5. 列表越界空页的提示条在占位期间闪没：空态改按「取回结果自己的页码」判定而不是地址栏页码，占位期间不显示空态。
  6. `npm run build` 类型检查抓出 4 处：对话框不存在的 `cancelLabel` 绑定、`aria-pressed` 的类型不重叠、`DOMWrapper.get` 没有 `exists`、`vue` import 重复。
- **未运行**：浏览器用例 22 项（本段任务只写不跑，不占用 5173 端口；当日已开始运行，见上文）；真实 API 联调 0 项。

### [2026-12-07] 课程标签 Web 路由验证（TAG-01～03）

- **环境**：Windows 11，独立工作树（分支 `feat/api-course-tags`，基于 `e1e38a0`）；解释器为项目虚拟环境；本单元只改 HTTP 适配层，不改 SQL，无 MySQL 集成用例。
- **API 用例**：`pytest tests/api` 81 项通过（基线 52，新增 `tests/api/test_course_tags.py` 29 项）。覆盖：三条路由成功路径的 camelCase 字段、字符串编号与分页结构 `{items, total, page, pageSize}`；管理员、前台、教练、会员四种操作者原样传入用例层；前台添加被替身 `PermissionDenied` 拒绝得 403；`NotFoundError` 404、重复标签 `ConflictError` 409、未登录 401；路径编号非法（非数字、前导零、0、负数、小数、超 BIGINT 上界）在触达用例层前 422；查询 `page`/`pageSize` 越界 422；请求体缺 `tag`、非字符串 `tag`、未知字段 422 且错误响应不回显输入值；无时区 `created_at` 按 UTC 输出 `Z` 后缀。
- **契约与全量**：`tests/contracts` unittest 9 项、pytest 12 项通过；`python -m src.cmd.test unit` 全量 968 项通过、100 项按标记跳过。
- **发现与修正**：bigint 编号用例初版断言替身的共享预设分页，条目仍是替身初始化的小编号课程——替身的返回值是按用例替换的对象，共享预设不会随路径编号变；用例里先替换 `logic.page` 再请求后通过。

### [2026-12-08] 通知分支并入当前 dev 后的合并验证

- **环境**：Windows 11，独立工作树（分支 `feat/web-notifications`）；合并提交 `4d443ca`（父提交：本分支并入前的 head `e01f58c`、dev `21db7a5`），以下运行都在这个提交上。
- **合并与复核**：预演与实际一致，冲突 11 个文件：代码文件取并集（导入与路由注册按字母序并入，前端装配与导航期望沿用文件既有顺序、并用单元测试核对与应用里导航的实际渲染顺序一致），`styles.css` dev 的课表分节在前、通知分节追加在后（`.btn` 基类保留本分支的透明底色修正、并入 dev 新增属性），`frontend/tests/README.md` 以 dev 版为底补回通知相关段落，三份开发记录两侧条目都保留，两份架构分册的状态句按两侧最新事实合成。逐文件与两个父提交做字符级比对复核：相对 dev 父提交的差异只含本单元内容，相对分支父提交的差异只含 dev 带来的内容，无段落错位与丢失。
- **运行**：`pytest tests/api` 113 项通过（约 5 秒；dev 91 + 本单元 22）；单元测试 1361 项通过、155 项按 MySQL 标记排除（dev 1339 + 22）；Vitest 全量 377 项通过（27 个文件；dev 349 + 28）；生产构建（含 `vue-tsc --noEmit`）通过；全量浏览器测试 100 项通过 / 0 失败（dev 89 + 本单元 11；按文件：`design-system.spec.ts` 45、`notifications.spec.ts` 9、`schedule.spec.ts` 10、`member-create.spec.ts` 8、`member-edit.spec.ts` 9、`member-detail.spec.ts` 6、`members-list.spec.ts` 6、`shell.spec.ts` 7），Edge 通道、`--workers=1`、约 2.4 分钟。合并后没有出现需要修代码或用例的失败。
- **集成结果沿用**：本分支相对 dev 只新增 Web 通知路由、路由测试与前端页面——导入闭包核对报「改动 Python 文件 4 个，闭包内 0 个；数据库输入 0 个；其他改动按目录：{'docs': 6, 'frontend/src': 9, 'frontend/tests': 8}」，逐模块内容比对报「被测 2219eae 闭包 133 个模块，头 4d443ca 闭包 133 个模块；只在被测 0，只在头 0，内容不同 0」，两条核对都通过（退出码 0），即集成测试与命令行入口导入的模块与被测提交 `2219eae` 逐个相同；该提交的全套结果 1688 项通过、1 项已知基线失败 `test_mysql_cli_reaches_login_and_exits`（周期任务回调占位），沿用，没有另跑。

### [2026-12-11] 名单页视觉修正的用例守护与验证（分支 `feat/web-attendance`）

- **用例更新**：`booking-actions.test.ts` 补一条用例，对消课与标记缺席两条确认框正文整句相等（`.toBe`，13 项变 14 项）；`session-roster-page.test.ts` 更新断言（仍 20 项）：表头 `toEqual` 钉住「课包编号」，消课与缺席的正文整句相等，未达成句改为「名单上这条预约仍是已预约……点「再查一次」只会重新读取名单，不会重复提交上次的操作。」，达成态标题「已核对服务端记录」并 `not.toContain('操作结果待核实')`；`attendance.spec.ts` 补两条浏览器用例（14 条变 16 条）：「1024 宽下名单表不超出面板，行内动作按钮不被裁切」断言表格滚动宽不超面板宽与动作按钮右缘在面板内，「390 宽下名单卡片的课包与两个时间字段带列名」断言三个 `data-label` 列名 `::before` 的 content；既有浏览器用例的消课与缺席补正文 `toContainText`。
- **变异核对**：去掉核实提示常量后 `booking-actions.test.ts` 5 项失败、达成态标题回退后 1 项失败，恢复后用例通过。
- **守护依赖**：去掉名单表样式修正后「1024 宽」用例的两条断言都会失败；去掉 390 卡片列名规则后三个列名的 `::before` content 为 `none`、用例失败；表头「课包编号」由单元用例的 `toEqual` 钉住。
- **验证**：浏览器用例 67 项全部通过（`attendance.spec.ts` 16 条、`design-system.spec.ts` 51 项，Edge 通道，实跑）。单元用例数字为静态计数（含参数化展开）：到课域五个文件 61 项（`attendance-api` 7、`attendance-list-query` 10、`attendance-session-list-page` 10、`session-roster-page` 20、`booking-actions` 14），全量 Vitest 410 项（29 个文件）；本轮未重跑 Vitest 全量与构建。

### [2026-12-11] 到课单元整单元审查的结论与修正后的验证（分支 `feat/web-attendance`）

- **审计结论**：阻塞 0、应修 3、建议 5、界外 3、待确认 1；核心实现（五条路由、动作显隐、结果未知后的核实流程）没有发现功能错误；以往 6 条应修在对象头 `cd458369` 上全部已关闭。
- **应修全部采纳**：浏览器用例文件头注释里没有定义的内部代号删掉；三处文档数字或措辞改正（测试笔记分项数字改为「适配器 7 项、地址栏解析 10 项」；合同「到课域 Vitest 408 项」改为「全量 Vitest 408 项」；「四个写动作」改为「四个写接口对应的五个动作」）；补一条名单页用例「课次头已有数据后刷新失败：保留课次头与名单，重试成功后撤掉提示」。
- **建议采纳 3 条、只记录 2 条**：替身路由的错误映射参数化补到场更正路由（`POST /api/bookings/{id}/attendance`）；到课列表页用例提供登录身份的形状改成解包形状，与名单页用例一致；前端测试说明对浏览器用例覆盖面的措辞收窄为「教练从我的课表进入学员名单」。「换课次重置与迟到提交结果丢弃两条分支没有用例守护」与「核实只在名单当前页里找目标预约」两条记录在案，不补用例：前者只有经浏览器历史在两条名单地址之间切换才可达，后者需要单个课次的预约超过一页，私教课容量固定为 1、当前不可达。待确认 1（课表域用例文件 `session-list-page.test.ts` 的两处改动）已追认，保留。
- **验证**：`pytest tests/api/test_attendance.py` 54 项通过（补参数化前 50 项）；到课域五个单元测试文件 60 项通过（`attendance-api` 7、`attendance-list-query` 10、`attendance-session-list-page` 10、`session-roster-page` 20、`booking-actions` 13）；`npx vue-tsc --noEmit` 与 `npm run build` 通过。浏览器用例文件只改了一行头注释，浏览器用例没有单独重跑，并入开发分支后在合并结果上重跑。
- **变异核对**：对名单页 `SessionRosterPage.vue` 做了两处变异，新用例都要失败：课次头刷新失败的提示条件加上「没有数据」时，1 项失败、19 项通过；重试改绑到名单查询上时，1 项失败、19 项通过。恢复后文件哈希与变异前相同，该文件 20 项通过。

### [2026-12-11] 课程推荐第一轮独立审计的采纳项修正与全量验证
- **环境**：Windows 11，独立工作树（分支 `feat/web-recommendations`，修正前头 `faae38ba`）；本地虚拟环境跑 `pytest`，`frontend/` 下跑 Vitest、构建与 Edge 通道浏览器测试；串行运行。
- **发现与定位**：审计指出选会员面板「姓名关键字」框的回车按 HTML 隐式提交规则触发表单的「查询推荐」——编号框留有草稿时（「更换会员」按设计保留草稿）回车按旧编号查询推荐并收起面板、搜索没有执行，编号框为空时按钮禁用、回车无反应；按姓名选中会员后编号草稿不同步，点「查询推荐」查到的是旧草稿编号。另指出编号输入框缺 `aria-required`、结果区组件注释描述了不会发生的「换会员期间沿用占位」、2xx 响应体的形状校验没有页面级用例、替身路由测试声明了管理员角色却没有用例。
- **修正**：关键字框加回车处理只调搜索（搜索进行中不重复触发），浏览器用例里对应一处改为在关键字框按回车、钉住真实浏览器行为；点「选择」时编号草稿先同步成所选会员；补 `aria-required`；三处注释按实际行为改写；补两条页面级 Vitest（关键字回车不发出选择、草稿同步）与一条 2xx 形状校验的页面级用例（缺字段的 200 响应体按加载失败处理、重试可恢复）；替身路由测试补管理员角色用例。
- **验证**：`pytest tests/api` 109 项通过（`test_recommendations.py` 18 项：四角色可见性、参数 422、业务 403 / 404 / 503、教练联系方式不出现、naive datetime 按 UTC 序列化）；Vitest 全量 386 项通过（27 个文件，本单元 `recommendations-api.test.ts` 11、`member-recommendations-page.test.ts` 12、`front-recommendations-page.test.ts` 13）；`npm run build`（`vue-tsc --noEmit` 加 vite build）通过；全量浏览器测试 106 项通过（Edge 通道、串行，约 2.1 分钟）。

### [2026-12-09] 签到与消课单元独立审计结论的复核与修正（分支 `feat/web-attendance`）
- **审计结论**：阻塞 0、应修 6、建议 8、界外 2；核心实现（五条路由与两条硬要求在页面、单元与浏览器用例三层的落实）核对无误。
- **应修全部采纳**：①`attendance.spec.ts` 签到闭环与③管理员代签两条用例补 `check-in` 写接口替身拦截（原用例确认后写请求会真实发往开发服务器，页面按结果未知进核实面板，成功提示断言无法通过）；②消课用例替身响应体补齐合同形状（补 `id` 与 `lessonsUsed`、去掉合同外的 `sessionId`，形状不过校验会进核实面板而非成功提示）；④`design-system.spec.ts` 到课列表页与学员名单页的「无口号式引言」断言豁免 `.footnote` 脚注（两页的脚注段落是 `.page` 直接子元素，原计数断言必失败，共 8 项宽度实例）；⑤测试笔记上一条目的环境句删去本机工具名，改「命令在本机串行执行」；⑥`SessionRosterPage.vue` 补 `watch(sessionId)`：同一路由记录只换课次编号时组件实例复用，重置提示条、核实面板、在途动作与名单页码，提交序号自增使在途提交的迟到响应不写新课次状态（沿会员修改页显式重置的既有口径，不用 `:key` 重建组件）。
- **建议采纳 7 条、不改 1 条**：建议 1 提交在途时全表按钮禁用（`BookingActions` 增 `anyBusy`，确认入口同步守卫），替代「确认后被静默丢弃」；建议 2 核实面板更正、消课、缺席三个已确认分支补句尾「结果以服务端记录为准。」；建议 3 缺席用例课次头改为初始已约 1、重取后 0，名单替身与写动作联动返回缺席行，「1 变 0」与徽标更换才证明失效重取发生；建议 4 结果未知用例在名单拦截里真计数（初始加载与提交后自动核实共 2 次、再查一次恰好多 1 次、写请求保持 1 次），删掉未使用的占位变量；建议 5 功能清单 FE-ATT-01 备注补「会员本人签到与前台代签到的页面入口待预约页面接入」；建议 7 课次头起止时间提为 `sessionTime` computed，模板只读一次；建议 8 `frontend.md` §7 到课段补「名单分页保存在页面内，不进地址栏」。建议 6 不改：备注「HTTP 路由与页面经替身响应的单元与浏览器用例验证」在本轮浏览器用例实际通过后已与事实一致。
- **运行新发现**：越角色用例断言的「禁止访问」在页面上不存在——无权访问状态页是外壳顶栏 h1 与状态卡 h2 同名「无权访问」，正文为「当前账号无法进入此页面，请从菜单选择可用功能。」；用例改为按层级断言 h1 与正文句（中间一版按名字断言命中两个同名标题，触发 strict mode 失败）。与应修 1～4 同类：用例编写后未运行，断言与实际行为的出入只有运行才暴露。
- **验证**：`pytest tests/api` 141 项通过；Vitest 全量 408 项通过（29 个文件；`booking-actions.test.ts` 补 `anyBusy` 一项后 13 项）；生产构建通过；浏览器用例 `attendance.spec.ts` 14 条与 `design-system.spec.ts` 51 项（含到课页核对 8 项实例）全部通过（Edge 通道）。浏览器用例共运行三次：前两次各 65 项中 64 通过、1 失败（同一用例先后暴露两处断言缺陷：文案与选择器歧义），第三次全部通过。

### [2026-12-09] 独立审计定位课程推荐 e2e 失败用例：新查询键的失败不是后台刷新失败
- **环境**：Windows 11，独立工作树（分支 `feat/web-recommendations`，审计基点 `ab870e2`）；Edge 通道浏览器测试，串行运行。
- **发现与定位**：审计指出 `recommendations.spec.ts` 的失败用例后半段把「点选显示数量、新查询键的请求失败」当成「已有结果后的后台刷新失败」断言（期望保留卡片），而 `RecommendationsView` 依赖的 TanStack Query 只在查询处于 pending 时应用上一份数据作占位，新键失败后 `data` 回到 `undefined`，组件走替换式「课程推荐加载失败」——该用例正式运行必然失败。「保留卡片并在上方提示」的行为只在同一查询键的后台刷新失败时出现：单元测试 `member-recommendations-page.test.ts` 用同键 `refetchQueries` 模拟后台刷新，覆盖的就是这条路径，该用例仍然成立、未改。
- **修正**：e2e 用例后半段改为断言替换式错误态（标题「课程推荐加载失败」、卡片计数 0、重试可恢复），用例名同步改写；`frontend.md` §7 前台段把编号输入的校验时点从「失焦或提交时校验」改为与 `MemberPicker` 实际一致的「输入即校验（非数字当场剥掉，剩下的值不规范立即提示）」；上一条目的环境句按记录规范删去工具侧说法。
- **验证**：Vitest 全量 379 项通过（27 个文件，含修正后的 `navigation.test.ts` 清单断言——两条推荐路由挂上页面后管理员与会员的已实现入口各多一个）；`npm run build` 通过；`pytest tests/api` 108 项通过（`main.py` 装配顺序调整后复跑）；`recommendations.spec.ts` 8 项全部通过，`design-system.spec.ts` 本单元追加条目按关键词复跑通过。

### [2026-12-08] 签到与消课单元的 Vitest 与构建验证（分支 `feat/web-attendance`）
- **环境**：Windows 11 独立工作树（分支 `feat/web-attendance`，基线 dev `21db7a5`）；命令在本机串行执行；不连后端、不跑 Playwright。
- **新增用例**：`tests/api/test_attendance.py` 50 项（名单查询与四个写操作的路由替身，含形状校验、状态机拒绝与权限）；前端五个 Vitest 文件——`attendance-api.test.ts` 7 项（适配器路径与请求体、守卫坏形状、状态表）、`attendance-list-query.test.ts` 10 项（地址栏解析与写回、`9999-12-31` 拒绝、参数转换）、`attendance-session-list-page.test.ts` 10 项（默认「全部」、分段、日期窗口、空态两版、越界回写、两种错误态、坏形状、管理员态）、`session-roster-page.test.ts` 19 项（渲染、404、空态、显隐矩阵、确认对话框、409 / 403、未知结果面板与再查一次、核实三结论、busy、翻页、代签）、`booking-actions.test.ts` 12 项（组件级矩阵、对话框文案、busy、核实面板文案全表）。
- **验证**：后端 `pytest tests/api` 141 项通过（基线 91 + 新增 50）；前端 Vitest 全量 407 项通过（29 个文件，含课表域回归）；`npm run build`（`vue-tsc --noEmit` + vite build）通过。浏览器用例（`attendance.spec.ts` 14 条、design-system 追加 8 项实例）当时只编写未运行，运行结果见 2026-12-09 复核条目。
- **发现并修正**：①页面 `invalidateQueries` 的键里传了 computed ref，vue-query 不解包失效键，失效从未命中——名单不重取、面板停在「正在核对」；改传 `sessionId.value`。②名单重取结果与上次深相等时结构共享让 `data` 引用不变，只监听 `data` 的核实 watch 不触发；补 `dataUpdatedAt` 进监听源。③确认对话框渲染在 `.roster-actions` 容器内部，选择器数到对话框按钮；移出为兄弟节点。④ Pinia store 实例上的 `actor` 是解包后的值，页面误加 `.value`（类型报错暴露），测试提供方同步改为解包形状。⑤「到课列表响应体形状不对」的文案沿用课表域校验的「课次数据格式不正确」，测试期望随之修正。

### [2026-12-08] 课程推荐单元的替身路由测试、前端单元测试与两条实现期发现
- **环境**：Windows 11，独立工作树（分支 `feat/web-recommendations`，基线 dev `21db7a5`）；本地虚拟环境跑 `pytest`，`frontend/` 下跑 Vitest 与构建；串行运行。
- **命令与结果**：`pytest tests/api -q` 108 项通过（基线 91，`test_recommendations.py` 新增 17 项：四角色可见性、`memberId` / `topN` 参数 422、业务 403 / 404 / 503、教练联系方式不出现在响应、naive datetime 按 UTC 序列化）；`npx vitest run` 三个新文件 30 项通过（`recommendations-api.test.ts` 11、`member-recommendations-page.test.ts` 10、`front-recommendations-page.test.ts` 9，均为模拟响应）；`npm run build`（`vue-tsc --noEmit` 加 vite build）通过。浏览器用例（`recommendations.spec.ts` 8 项与 `design-system.spec.ts` 推荐页核对项）只写未跑。
- **发现与修复**：FastAPI 0.150 下 `BusinessId = Query(...)` 旧式注解对查询参数不生效校验（`memberId=abc` 返回 200，最小应用复现后确认），改用语义等价的 `Annotated[BusinessId, Query(alias="memberId")]`；5xx 响应的消息由全局错误处理器统一替换，替身测试只在状态码小于 500 时断言消息原文；vue-router 的 query 值恒为字符串，`parseTopN` 先转数字再校验，否则 `?topN=7` 被误判为非法回落 3；前台选会员面板的编号输入在 `input` 事件剥掉非数字字符，字段错误提示只对「纯数字但不规范」的值（如以 0 开头）出现，测试输入相应取这类值。
- **口径**：后端验证用替身 Logic、前端验证用拦截接口的模拟响应，均未接入真实 MySQL 与真实推荐快照；真实联调与浏览器测试执行待后续回填。

### [2026-12-08] 课表页 PR #59 第一轮自动审计四条意见的处理
- **环境**：Windows 11，独立工作树（分支 `feat/web-schedule`）；四条审计意见先逐条用现有代码复现，再按复现结果修正。
- **处理**：采纳 4 条。教练筛选标签与标签上的移除按钮在宽屏下从 32px 提到不低于 44px，移除按钮取 44×44（与触屏宽度的既有尺寸一致），窄屏覆盖只保留通栏与右贴声明，筛选条底对齐不变；会员课表教练列的文字按钮用 `min-height` 补足 44px，行高 48px 放得下，负外边距保持文字位置不变；起止都是 `9999-12-31` 的单日窗口发不出合法请求（结束日期无法再加一天、接口只接受开始早于结束），地址栏解析按无效日期回落，表单校验给行内错误、不发请求，多日范围到最大日期仍原样发送；空状态里的「清除筛选」改为先重置筛选条里的日期草稿再清地址栏条件（只按教练筛选时地址栏日期没有变化，同步的 watch 不触发），筛选条自己的清除按钮行为不变。
- **新增用例**：`session-list-query.test.ts` 补 `9999-12-31` 单日置空与普通单日加一天；`session-list-page.test.ts` 补 `9999-12-31` 不发请求并提示、只按教练筛选的空结果清除草稿后再查询不带日期；`schedule.spec.ts` 补清除筛选后日期输入框为空、再查询不带日期；`design-system.spec.ts` 补 1280 / 1024 / 390 宽下教练标签、移除按钮与教练名按钮不低于 44px，宽屏核对标签与同行控件底对齐——1024 宽筛选条本来折两行（标签加宽 12px 之前也折），标签与「查询」按钮同在第二行，对齐对象按同行取。
- **验证**：`pytest tests/api` 91 项通过（本轮两个修正提交不含 Python 改动）；Vitest 全量 349 项通过（24 个文件）；生产构建通过；全量浏览器测试 89 项通过 / 0 失败（按文件：`design-system.spec.ts` 43、`schedule.spec.ts` 10、`member-create.spec.ts` 8、`member-edit.spec.ts` 9、`member-detail.spec.ts` 6、`members-list.spec.ts` 6、`shell.spec.ts` 7），Edge 通道。首轮全量运行中两条新用例的断言有误并已修正：清除筛选后地址栏回到与首次加载相同的查询键，列表直接用缓存、不再发请求，改核对地址栏与请求记录里都没有日期参数；1024 宽的对齐对象从日期输入换成同行按钮。


### [2026-12-08] 登录页说明修正的代码复核结论与处理
- **复核结论与处理**：在 `1bd89a2` 上做的独立代码审计给出阻塞 0、应修 2、建议 2、界外 2；代码（样式、模板、用例）未发现正确性、安全性或可访问性缺陷。应修 2——前端合同第 5 节把窄屏表单面板写成一律「限宽居中、不贴视口边」，与 `styles.css` 719 块的 `max-width: none`（占满贴边）不符，更正为「720～1023 限宽居中，719 及以下占满视口宽、靠内边距留白」；建议 1——前端测试说明里「（深色主题同样核对）」紧跟 768 分句而 768 用例没有深色分支（深色断言在 1440 / 1024 用例尾部与 390 用例的两主题循环），改写为「1440 / 1024 与 390 的用例在浅色与深色两主题下核对，768 宽的留白只在浅色量测」；建议 2——设计决策里本分支新标题前缺一个空行，已补。应修 1（第 8 节段首「当前……Edge Playwright 63 项通过」未随段末 66 更新）不改：该句是各页面分支共用的现状句，按第 8 节「只追加不改写」的约定不动，最终数字等所有分支并完后统一改。
- **界外（只记录）**：应用没有深色主题的用户切换入口——`frontend/src` 中没有设置 `data-theme` 的代码，深色样式只能由测试或手动改 DOM 启用，登录页深色分隔线与既有深色覆盖同样待主题切换功能交付时解决；前端合同第 8 节把历次全量用例数的历史句链与「当前」句放在同一行重复维护，是应修 1 这类不一致的成因。
- **处理提交**：仅文档（前端合同、前端测试说明、设计决策空行与本条记录），不涉及代码与用例，未重跑测试。


### [2026-12-08] 产品基线 PR #54 第二轮自动审计七条意见的处理
- **环境**：Windows 11，独立工作树（分支 `feat/product-base`）；本轮两个提交都只改文档与注释——一个是开发记录的修正与补记，另一个只改两个产品服务文件的文档字符串与注释。
- **处理**：采纳 5 条——设计决策里快照建立时机的表述（身份复核先锁定账号行，普通读关联编号才建立快照）、开发日志对测试笔记的引用（指向补记的 2026-12-07 条目）、两个产品服务公开方法的文档字符串（异常、锁与事务归属、重复调用的行为）、列表路径「外键保证子表存在」的错误注释（外键只保证子表行必有根记录；这条分支有单元用例，去掉覆盖豁免）。不采纳 2 条——分页偏移上界：分页页码不设上界是此前已定的口径，各服务保持一致。
- **验证**：`python -B -X utf8 -m src.cmd.test unit` 1300 项通过、155 项排除（MySQL 标记）；`pytest tests/contracts` 12 项通过、`unittest` 9 项通过；`pytest tests/api` 52 项通过。
- **结果沿用**：本轮不改可执行代码——用 `ast` 比较两个服务文件去掉文档字符串后的语法树，与 `21d37a4`（它的 `src/`、`tests/` 子树与 `e31b6da` 相同）一致，注释不进语法树；`tests/` 子树相同。沿用 `e31b6da` 那次的全套结果，没有另跑。


### [2026-12-08] 产品基线再并入 dev 后的结果沿用
- **环境**：Windows 11，独立工作树（分支 `feat/product-base`）；当前提交是合并提交 `f436ae4`（产品基线 `6fd01c9` 并入 dev `2a5e9a8`，即共享页面网格合入后的 dev），没有冲突，相对本分支只多架构分册里的一句话，再加本条记录的文档提交。
- **结果沿用**：`f436ae4` 的 `src/`、`tests/` 子树哈希与被测提交 `e31b6da` 相同，差异只有 `frontend/` 下的三个文件（`styles.css`、`tests/README.md`、`tests/e2e/design-system.spec.ts`）与三份文档（架构分册前端部分、开发日志、测试笔记）；全套会读取的三份文档（`docs/architecture/backend.md`、`docs/README.md`、`docs/feature-list.csv`）不在差异里。沿用 `e31b6da` 那次的全套结果（1455 项中 1454 项通过、1 项已知基线失败），没有另跑一轮。


### [2026-12-08] 产品基线并入共享页面网格分支后的全套测试（专用测试环境，`all` 模式）
- **环境**：Windows 11，独立工作树（分支 `feat/product-base`）；被测提交是合并提交 `e31b6da`（产品基线 `88c817c` 并入共享页面网格分支 `d298fa1`，冲突只在三份开发记录，两边条目都保留）。MySQL 集成在专用测试环境（labs）上串行运行全套：`bash /tmp/gym-audit-run.sh e31b6da product-r3 all ''`。
- **结果**：1455 项中 1454 项通过、1 项失败，失败项是已知基线 `test_mysql_cli_reaches_login_and_exits`（周期任务回调占位），满足「其余全部通过」的推送条件。用时 4580 秒（约 1 小时 16 分；与上一轮相同，前约 70 分钟只跑到约 14%，之后恢复常速），报告 `20261207-173207-product-r3-e31b6da.log`。
- **结果沿用**：被测之后分支只多两个不涉及后端代码的提交——并入网格分支修正提交 `f618375` 的合并提交 `43c0647`（冲突只在测试笔记，两边条目都保留）和本条记录的文档提交。`43c0647` 的 `src/`、`tests/` 子树哈希与 `e31b6da` 相同，差异只有 `frontend/` 下的两个文件与四份文档；全套会读取的三份文档（`docs/architecture/backend.md`、`docs/README.md`、`docs/feature-list.csv`）不在差异里。这次全套的结果对推送的最终提交同样成立，没有另跑一轮。


### [2026-12-08] 产品基线并入 dev 后的全套测试（专用测试环境，`all` 模式）
- **环境**：Windows 11，独立工作树（分支 `feat/product-base`）；被测提交是合并提交 `7e6b332`（产品基线 `b9891bc` 并入 dev `345f98a`，冲突只在三份开发记录，逐条对照两个父提交确认没有丢条目）。MySQL 集成在专用测试环境（labs）上串行运行全套：`bash /tmp/gym-audit-run.sh 7e6b332 product-r2 all ''`。
- **结果**：1455 项中 1454 项通过、1 项失败，失败项是已知基线 `test_mysql_cli_reaches_login_and_exits`（周期任务回调占位），满足「其余全部通过」的推送条件。用时 4559 秒（约 1 小时 16 分；前 65 分钟只跑到约 13%，当时虚拟机内 `mysqld` 占满两个 vCPU、没有用 swap，之后恢复常速），报告 `20261207-152209-product-r2-7e6b332.log`。


### [2026-12-08] 破坏性按钮悬停与按下状态的对比度量测
- **环境**：Windows 11，Edge 通道，串行运行（`--workers=1`）。量测时按仓库的减少动效规则关掉过渡（`page.emulateMedia({ reducedMotion: 'reduce' })`），读到的是过渡结束时的颜色。
- **用例**：`design-system.spec.ts` 的「对比度：破坏性动作红字次按钮与确认对话框实色红确认按钮在静止、悬停、按下时都达到 4.5:1」。两档按钮各量静止、悬停、按下三个状态：悬停用 `hover()`，按下用 `mouse.down()`；量完先把鼠标移到页面 `h1` 或对话框标题上再松开——按下与松开落在不同元素上时 click 派发到两者的共同祖先，不会点中按钮（对话框里的「放弃」被点中会确认离开）。每个状态先比对「压暗系数、底色、文字色」三项，确认悬停与按下确实生效，再用 `paintedContrast()` 算对比度：计算样式里的颜色不随 `filter: brightness()` 变化，压暗系数要乘到文字与底色上再算。
- **变异核对**：暂时还原样式修改再跑这条用例，浅色主题实色红按钮的悬停一项量到 1.12:1，失败；恢复修正后通过。页面上红字次按钮的三个状态在修正前后都通过（它的两条状态规则本来就用红字）。
- **全量**：全量浏览器测试 63 项通过 / 0 失败（按文件 `design-system.spec.ts` 27、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`shell.spec.ts` 7；用例数不变，只扩展了原有的一条）；Vitest 305 项通过（20 个文件）；生产构建 `npm run build` 通过。

### [2026-12-08] 顶栏小修正的独立审计结论与修正后的复核读数
- **审计结论与处理**：独立审计对顶栏窄屏小修正给出四条意见（阻塞 0、应修 2、建议 2、界外 1）：应修 1——开发记录把纯文档提交写成最后一次改前端代码与用例的提交，在 `9bbf160` 更正；应修 2——前端合同第 8 节段首「当前……Edge Playwright 63 项通过」现状句不改，该句是各页面分支共用的同一段、各分支只追加计数句，最终数字等所有分支并完后统一改；建议 1（顶栏第二行三项补左缘断言）与建议 2（高度断言改为精确值）在 `9f904c5` 落地；界外 1——教练、场地、课程三个分支各有一行 `calc(var(--topbar-h) + var(--s-6))` 的窄屏留白覆盖，并入本分支后会偏大 32px，由它们并线时删除。
- **复核读数**（在 `9f904c5` 上逐项核对截图与量测；全量浏览器测试 67 项通过 / 0 失败，Edge 通道、`--workers=1`，约 1.2 分钟，按文件：`design-system.spec.ts` 27、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`shell.spec.ts` 11）：320 宽 19 位账号 × 前台角色——顶栏高 113、徽章 44×24 单行、账号省略号截断（可见 106px）、退出按钮 106×44 完整、右缘距顶栏右边 16；360 宽管理员角色——徽章 57×24 单行、账号截断、按钮完整；390 宽——顶栏 113、第二行三项都在盒内、无溢出，「跳转到内容」后主区顶边与顶栏下沿差 0、焦点环 2px 实线；1280 宽——顶栏 72 单行、跳转后差 0；719 宽折成两行高 113、720 宽单行 72，断点两侧静止态与上一轮截图逐像素一致。
- **再并入与验证**：把 dev `2a5e9a8`（共享页面网格合入后）并入本分支，合并提交 `fcfc16f`（父 `e34d647` + `2a5e9a8`），冲突在架构分册第 8 节、`frontend/tests/README.md` 与两份开发记录，两边内容都保留；在 `fcfc16f` 上 Vitest 305 项通过（20 个文件）、生产构建通过；在合并提交上全量浏览器测试 67 项通过 / 0 失败（Edge 通道、`--workers=1`，约 1.1 分钟，按文件：`design-system.spec.ts` 27、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`shell.spec.ts` 11）；Python 子树无变化。本轮回填数字，未改代码。

### [2026-12-08] 窄屏顶栏高度与「跳转到内容」落点的量测

- **背景**：719px 以下顶栏折成两行，实际高度由内容决定（8px 上内边距 + 44px 控件两行 + 8px 行间 + 8px 下内边距 + 1px 底线 = 113px），而变量 `--topbar-h` 仍是 72px；「跳转到内容」的落点没有滚动留白，激活后被吸顶顶栏盖住。
- **量测读数**：修正前（只加用例、未改样式）过滤运行 `shell.spec.ts`：390 宽跳转后 `#main-content` 上沿比顶栏下沿低 113px（间距 −113px，主区整段被盖住）；1280 宽落点间距 −72px；320 宽 19 位账号下 `.acct` 未被裁剪（`height: auto` 时溢出由顶栏盒子承担）。修正后同一命令：10 项通过 / 0 失败（本文件原有 7 项 + 新增 3 项），390 宽顶栏高量到 113px、落点间距 0（贴住顶栏下沿）、320 宽 `.acct` 出现省略且顶栏盒纵横都不溢出。
- **命令**：`frontend/` 目录下按带过滤的浏览器测试入口运行 `shell.spec.ts` 两次（修正前 7 通过 / 3 失败，修正后 10 通过 / 0 失败）；Vitest 全量 305 项通过（20 个文件）；生产构建通过；`shell.spec.ts` 文末新增 3 条量测用例（390 / 1280 / 320 宽各一条，修正前读数记在本条「量测读数」里）。在 `9f904c5` 上全量浏览器测试 67 项通过（最后一次改前端代码与用例的提交是 `9f904c5`） / 0 失败（Edge 通道、`--workers=1`，约 1.2 分钟）。
- **限制**：教练 / 场地 / 课程分支的三处窄屏 `scroll-margin-top` 余量覆盖行未在本分支处理（它们尚未合入 `dev`），由最终并线时删除，让 `calc(var(--topbar-h) + var(--s-2))` 在所有宽度生效。

### [2026-12-08] 窄屏角色徽章折行的发现与修正

- **现象**：聚焦视觉评审在 320～375 宽、16 位与 19 位账号 × 前台 / 管理员的组合下，发现「前台」等两字徽章被压到约 39px 宽、「前」「台」叠成两行并溢出 24px 高的徽章框（正常单行约 44px 宽）。
- **原因**：`.who .role` 允许折行，最小内容宽度只有单字加内边距约 31px；第二行放不下时徽章与账号一起收缩，两行文字超出徽章框。徽章改为不折行后另发现连带问题：第二行 `.who` 的最小内容宽随之抬高，作为 flex 项不再收缩到顶栏内容宽，整行从顶栏左侧溢出（320 宽量到 `.who` 宽 328、可用 288），账号的省略安全网反而不触发。
- **改法**：`.who .role` 加 `white-space: nowrap` 保持单行；`.who` 加 `min-width: 0` 解除最小内容宽阻塞，宽度差仍由账号的省略号吸收。
- **验证**：过滤运行标题含「顶栏」的 4 条用例通过 / 0 失败；生产构建通过。修正前的量测读数记在本页上一条；徽章单行用 Range 行盒顶边计数断言，360 宽 × 前台 / 管理员、退出按钮完整度在同组断言覆盖。在 `9f904c5` 上全量浏览器测试 67 项通过（最后一次改前端代码与用例的提交是 `9f904c5`） / 0 失败（Edge 通道、`--workers=1`，约 1.2 分钟；按文件 `shell.spec.ts` 11）。

### [2026-12-08] 并入共享页面网格分支与 dev 后的全量用例核对

- **环境**：Windows 11，Node 25.2.1，同一工作树（分支 `feat/web-schedule`，合并提交 `f1cdc7b`：共享页面网格 `fe02122` 与 dev `16e94c4` 先后并入）。
- **命令与结果**：`frontend/` 下 `npm test`、`npm run build` 与 `npm run test:e2e`（Edge 通道、`--workers=1`）。全量浏览器测试 84 项通过 / 0 失败，约 1.7 分钟（按文件：`design-system.spec.ts` 39、`schedule.spec.ts` 9、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`shell.spec.ts` 7）；Vitest 全量 346 项通过（24 个文件）、生产构建通过、替身路由测试 `pytest tests/api` 91 项通过。
- **核对**：合并冲突在 `design-system.spec.ts`（文末相邻追加，两边用例都在）、前端架构分册第 8 节与前端测试说明，按两边都保留解决；本条目只记合并后的全量数字，合并前各轮的数字以各自条目为准。

### [2026-12-08] 课表并入 dev 后的全套测试结果沿用（专用测试环境）

- **环境**：Windows 11 独立工作树（分支 `feat/web-schedule`）；被测提交 `0f0f370`（课表并入产品基线分支的合并提交），MySQL 集成在专用测试环境（真实 MySQL）上以 `all` 模式串行运行全套。
- **结果**：1494 项中 1493 项通过、1 项失败，失败项是已知基线 `test_mysql_cli_reaches_login_and_exits`（周期任务回调占位），满足「其余全部通过」的推送条件；用时 4486 秒，报告 `20261207-203807-fe18-pre-0f0f370.log`。1494 = 产品基线 1455 + 课表 39。
- **结果沿用**：并入 dev `ddff85b` 后的提交 `cfbc7fa` 相对被测提交，`tests/` 子树相同，`src/` 的差异只有注释与文档字符串（去掉文档字符串后的语法树相同，涉及两个产品服务文件），`frontend/` 子树相同，所以沿用被测提交的全套结果，没有重跑。
- **结果沿用**：合并提交 `3910b80`（并入 dev `f72377f` 的登录页说明修正）的 `src/`、`tests/` 子树与 `e3a08df` 相同，专用测试环境全套结果沿用上面这一次；同一提交上本机全量浏览器测试 87 项通过（按文件：`design-system.spec.ts` 42、`schedule.spec.ts` 9、`member-create.spec.ts` 8、`member-edit.spec.ts` 9、`member-detail.spec.ts` 6、`members-list.spec.ts` 6、`shell.spec.ts` 7；Edge 通道、`--workers=1`，约 1.6 分钟），Vitest 346 项通过（24 个文件），生产构建通过，`pytest tests/api` 91 项通过。
- **本机**：`pytest tests/api` 在 `cfbc7fa` 上 91 项通过。

### [2026-12-08] 视觉复核后两处样式修正的读数

- 修正后量测（浅色，Edge）：详情字段表「余位」行的数字与「已满」徽标间距 8px（`var(--s-1)`）；标识区日期时段 16px 后，1024 宽下状态徽标折到时段下一行、元信息行高 64px，1440 与 390 下徽标与时段仍同行，无溢出。纯样式修正，用例无行高断言，不需要改用例。

### [2026-12-08] 并入共享页面网格后的对齐验证与过滤运行

- **环境**：Windows 11，同一工作树（分支 `feat/web-schedule`，合并提交 `f1cdc7b`：共享页面网格 `fe02122` 与 dev `16e94c4` 先后并入）。
- **单元与构建**：Vitest 全量 346 项通过（24 个文件，无 `it.todo` 占位），较上次并入后的 340 项多的 6 项由 dev 侧会员资料修改页带入（3 条占位转正、3 条新增）；`npm run build`（含 `vue-tsc --noEmit`）通过。各项检查串行运行。
- **浏览器过滤运行**：`schedule.spec.ts` 9 项通过、`design-system.spec.ts` 课表部分 12 项通过（Edge 通道、`--workers=1`；合计 3 次运行用满上限）。新断言覆盖：会员课表行手形光标 `pointer` 与教练课表默认光标 `auto`（共享规则四之下不再有局部覆盖）、课次详情页 ≥1024 两栏并排且 1440 宽列宽比 0.618 : 1（第二位小数内，容差约 1%）、<1024 单列且标识区在字段表上方、标识区课程名 / 日期时段 / 状态徽标 / 课次编号的内容断言。
- **一次失败与修正**：`design-system.spec.ts` 课表过滤首跑 11 过 1 失败——课次详情页对比度用例里 `dl.kv .badge-ok` 配对取不到元素（`getComputedStyle` 收到 null）：状态徽标随标识区移出了键值面板，键值面板里的徽标只剩余位为 0 时的「已满」，而详情页种子数据余位为 1。把配对选择器改为 `.session-identity__meta .badge-ok`（徽标在纸面上无自身背景，底色仍是详情纸面），重跑 12 项全部通过。
- **遗留**：全量浏览器用例与最终数字回填跑完后另行记录。

### [2026-12-08] 并入 dev 后的全量用例结果

- **环境**：Windows 11，同一工作树（分支 `feat/web-schedule`，合并提交 `cb2a74d`，基线 dev `345f98a`）。
- **结果**：全量浏览器用例 76 项通过 / 0 失败（Edge 通道、`--workers=1`，约 1.4 分钟）。按文件：`design-system.spec.ts` 33、`schedule.spec.ts` 9、`member-create.spec.ts` 8、`member-edit.spec.ts` 8、`member-detail.spec.ts` 6、`members-list.spec.ts` 6、`shell.spec.ts` 6；dev 侧 `345f98a` 为 55 项，按文件相减本分支课表相关 21 项（课表用例 9、设计系统的课表核对 12）。同提交上 Vitest 全量 340 项通过（24 个文件，另 3 条 `it.todo` 占位）、`npm run build`（含 `vue-tsc --noEmit`）通过、替身路由测试 `pytest tests/api` 91 项通过。
- **核对**：合并的语义冲突自查确认 dev 的样式改动（记分牌骨架条的对比度与基准宽度、修改页表单的上下文行）不触及课表分节，dev 未改课表路由；三份开发记录与前端架构分册的冲突按两边都保留解决。

### [2026-12-07] 课表页教练筛选标签修正的量测与验证

- **环境**：Windows 11，同一工作树（分支 `feat/web-schedule`，基线 `9af6d54`，已并入 dev）；量测脚本在 `127.0.0.1:5197` 短起 Vite 开发服务器（msedge 通道，接口用 `page.route` 模拟，数据全部虚构），量完关闭并确认端口释放；Vitest 与构建串行执行。
- **量测结果**（浅色，1440×900 与 390×844）：会员 `/sessions?coachId=13` 1440 下教练标签 y=258–290、移除按钮 32×32，与「清除筛选」（y=258–290）同一水平带，筛选条 1128×73；教练 `/coach/sessions` 1440 下筛选条 1128×73（修正前 133 两行），「查询」底边 339.5 与日期输入框底边 339.5 对齐，范围说明独立成段落在记分牌与筛选条之间；390 下标签 358×46（`min-height: var(--ctl-h)` 生效）、移除按钮 44×44 且右缘落在标签右端 padding 内，会员与教练页 `scrollWidth === clientWidth` 无横向滚动；教练名未知（coachId 无结果）时记分牌摘要读作「筛选 教练：编号 99」、标签「教练 99」，无「教练：教练 99」叠字。
- **单元与浏览器**：Vitest 全量 209 项通过（`session-list-page.test.ts` 补「教练：编号 99」断言与 `not.toContain('教练：教练 99')`）；`npm run build`（含 `vue-tsc --noEmit`）通过；`schedule.spec.ts` 9 项通过（新增「教练筛选无结果时，摘要与标签用教练编号兜底且不叠字」，直接导航 `/sessions?coachId=13` 加空结果拦截覆盖）；`design-system.spec.ts` 课表过滤 11 项通过（范围说明移出表单后 `.session-scope` 对 `body` 的对比度配对与移除按钮触控尺寸断言不变，均仍通过）。两个浏览器过滤运行各在第 1 次通过（上限各 2 次）。
- **措辞核对**：摘要无教练名时的写法在合同 `frontend.md` 与页面设计定案里都没有固定（定案只固定了有名称时「教练：王教练」），按「教练：编号 <编号>」修正；标签无名称写法「教练 <编号>」由设计定案固定，保留。
- **全量与复核（`53a131d`）**：全量浏览器用例 64 项通过 / 0 失败（本机浏览器测试脚本、Edge 通道、`--workers=1`，约 1.1 分钟）；`pytest tests/api` 91 项通过。视觉聚焦复核通过，四项修正都达到验收口径（应修 0）：标签中心与同行控件偏移 0、移除按钮 390 下 44×44 贴标签右端 / 1440 下 32×32 且焦点环四边完整、范围说明独立段落 13px（对比度浅色 7.58:1 / 深色 9.78:1）、摘要与标签无叠字。复核建议 A（教练课表筛选条「一行」只在 1440 及以上成立，1366 / 1280 下仍折两行）不采纳：教练模式一行要 1120px、视口 ≥ 1432 才放得下，评审建议把日期字段收到 232px，但字段里是两个日期输入、未必放得下，与 1024 的折行同一处理，留作跨页面事项。

### [2026-12-07] 课次查询路由与课表页面验证

- **环境**：Windows 11，独立工作树（分支 `feat/web-schedule`，基于 dev `3402b40`）；后端解释器用主检出虚拟环境（`.venv/Scripts/python.exe -m pytest`），前端在 `frontend/` 用 `npm run build`、`npx vitest run`（串行运行）。
- **准备**：基线提交 `3402b40`；`npm ci` 完成依赖安装。
- **单元**：pytest tests/api 90 项通过（基线 52 + 新增 38，`test_sessions.py`）；Vitest 209 项通过（基线 168 + 新增 41，`sessions-api.test.ts` 4 项、`session-list-query.test.ts` 8 项、`session-list-page.test.ts` 21 项、`session-detail-page.test.ts` 8 项）；`npm run build`（含 `vue-tsc --noEmit`）通过。
- **结果**：全部通过，无跳过。发现并修正三处：① `isCourseSessionPage` 初版对 `page` 的 1.5 没有拒绝（只查了非负），改用 `Number.isSafeInteger` 且 `page`、`pageSize` ≥ 1；② `SessionFilters.vue` 的教练标签移除按钮引用了未定义的 `removeCoach` 函数，emit 走 `remove-coach` 需要一个桥接函数；③ 设计稿对「翻页失败保留表格」的描述在 TanStack Query 下不成立（error 态 `data` 为 `undefined`，没有占位数据），翻页失败按替换式「加载失败」处理，与会员列表页基线行为一致，Vitest 与 Playwright 用例按实际行为断言。
- **遗留**：Playwright 用例（`schedule.spec.ts` 8 条、`members-list.spec.ts` 与 `shell.spec.ts` 的两处改写、`design-system.spec.ts` 追加 6 条声明）已写未跑，随后在 `53a131d` 上全量运行通过：64 项通过 / 0 失败（本机浏览器测试脚本、Edge 通道、`--workers=1`，约 1.1 分钟，含后续修正轮新增用例）；`pytest tests/api` 同提交上 91 项通过（基线 52，课表路由新增 39）。真实路由联调待测试环境。

### [2026-12-12] 场地详情换目标竞态修正的守护用例与变异核对

- **环境**：Windows 11，独立工作树（分支 `pre/fe19-venues`，代码版本 `6f5fb3bb`）；单测 `npx vitest run`（jsdom）。
- **发现**：换目标竞态由整单元审计的探针实证（审计期间用临时探针文件复现，跑完即删）：停用 13 号返回结果未知后换到 7 号，迟到的核实结论会把 13 号的档案写进 7 号的详情缓存，之后在面板上的启停与保存全部以 7 号的编号发给服务端、内容却是 13 号的；迟到的结果未知会把旧命令挂到新目标上，「重新提交」把旧输入发给新编号。单元用例此前没有一条覆盖「在途时换目标」。
- **修复后结果**：`room-detail-panel.test.ts` 新增三条守护用例（用受控 Promise 扣住请求落定时机，`setProps` 换目标后放行）：迟到的核实结论不写新目标的缓存、面板仍显示新目标且不挂提示；迟到的结果未知不在新目标上挂待核实，也没有「重新提交」入口；迟到的成功不挂提示、不动新目标的界面与缓存、不发 refresh-list。该文件 14 项通过、`room-list-page.test.ts` 14 项通过（均为第 1 次运行，退出码 0）。
- **变异核对**：删掉六处目标守卫（保存、启停、核实各自的 try 与 catch）后重跑，三条新用例全部失败（3 failed / 11 passed，失败断言都是新目标上出现了旧场地的提示或待核实）；恢复守卫后 14 项通过。全量 Vitest、构建与浏览器用例并入后统一验证。
- **教训**：同一个组件实例就地换编号的写法（挂载点不带 `:key`），所有在途异步都要在 await 之后核对发起时的目标；只靠换目标的监听清界面状态拦不住已经越过 await 的迟到结果。守护这类竞态的用例要能扣住请求的落定时机，否则换目标的操作会先于结果到达、测不出污染。

### [2026-12-08] 场地页不可用按钮改 aria 标注后的单元用例与全量数字回填

- **环境**：Windows 11，独立工作树（分支 `feat/web-venues`，代码版本 `8925519`、文档版本 `70b62e8`）；浏览器用例经本机浏览器测试脚本（Edge 通道，`--workers=1`，自起开发服务器）运行，单测 `npx vitest run`。
- **用例**：单元补两条——详情面板查询中的「重新确认」带 `aria-disabled="true"` 与 `aria-busy="true"`、不带 `disabled`，查询在途再点不发第二次核实请求；新建面板不一致结论下点「重新提交」不发第二次建档请求（按钮带 `aria-disabled="true"`，点击被入口守卫挡住）。既有层级断言同步：新建面板不一致与详情面板查不到两处由断言原生 `disabled` 存在改为断言 `aria-disabled` 存在、`disabled` 不存在并核对 `title` 说明。实现侧两处入口守卫补上与按钮标注同一条件的判断：aria 标注不再挡点击，入口守卫接手原生 `disabled` 原先挡住的并发与不安全重发。
- **命令与结果**：`npx vitest run` 361 项（26 个文件）全过；`npm run build` 通过（版本 `8925519`）；全量浏览器测试 93 项通过 0 失败（`design-system.spec.ts` 36、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`shell.spec.ts` 7、`venues.spec.ts` 21），Edge 通道、`--workers=1`，约 1.6 分钟（版本 `70b62e8`）；`pytest tests/api` 107 项（本轮不改 Python）。聚焦视觉复核的结论：应修 2 条、建议 7 条——应修 1（详情面板查询中键盘焦点掉回 body）与建议 1（两处「重新提交」原生 disabled）已落在 `8925519`；应修 2（390 面板与表格落点离顶栏底 7px）来自待核实分节 ≤719 的留白覆盖行，外壳顶栏窄屏高度修正合入 dev 后由本分支最终并线时删除；建议 2～7 留作跨页面统一处理。

### [2026-12-08] 场地页对齐共享网格规则后的类名断言与收起面板量测

- **环境**：Windows 11，独立工作树（分支 `feat/web-venues`）；浏览器用例经本机浏览器测试脚本（Edge 通道，`--workers=1`，自起开发服务器）运行，单测 `npx vitest run`。
- **用例**：单元侧新建面板补两条——查询中的「重新确认」用 `aria-disabled` / `aria-busy` 标注、不带 `disabled` 且保持可聚焦（焦点不回 body，查询在途再点不发第二次请求），键盘流焦点在「创建场地」上提交、停在待核实后焦点在「重新确认」（jsdom 不实现回车在提交按钮上的默认提交，用焦点放按钮上再触发 `submit` 事件代表键盘流；挂载宿主补 `attachTo: document.body`，不附到 document 时 `focus()` 不会改 `document.activeElement`，焦点断言会失败）；详情面板按钮类名断言改按两档口径（页面红字次按钮、对话框实色红）。浏览器侧 `venues.spec.ts` 补收起面板量测用例：待核实时点「取消」再点「仍然离开」、点「到列表核对」、普通「取消」三条收起路径 × 1440 / 1024 / 390 三档，断言收起后 `.room-table` 获得焦点且表头上沿 ≥ 顶栏下沿（390 视口量第一张卡；按提交的名称区分待核实应答，「仍然离开」对话框只在未核对时出现、「到列表核对」按钮只在结论不一致时出现）；另补 390 抽屉打开期间弹出离开确认对话框时 Esc 只关对话框、再按一次才关抽屉的用例（照外壳用例口径）。列表用例补行手形光标断言，停用与恢复用例补按钮类名断言。
- **命令与结果**：`npx vitest run` 359 项（26 个文件）全过；`venues.spec.ts` 21 项全过（第 1 次，退出码 0）；`npm run build` 通过（✓ built in 2.22s）。全量浏览器测试的最终数字在最终提交上另跑回填。

### [2026-12-08] 场地页第五修正轮：按钮主次跟结论走的用例与量测

- **环境**：Windows 11，独立工作树（分支 `feat/web-venues`）；浏览器用例经本机浏览器测试脚本（Edge 通道，`--workers=1`，自起开发服务器）运行，单测 `npx vitest run`。
- **现象与改法**：首轮按结论生成按钮清单用 `v-for` 渲染，单测暴露 1 失败——待核实提示条里点「重新提交」没有反应，控制台报 `resubmit2 is not a function`：computed 里声明的局部常量 `resubmit`（按钮对象）遮蔽了同名的 `async function resubmit()`，对象字面量里 `run: () => void resubmit()` 捕获的是正在初始化的这个常量自己，点击时调用的是对象不是函数；此前的用例只断言提示条仍在、没断言请求真的发出，坏绑定一直没暴露。改法按评审意见落定：按钮 DOM 顺序固定（「重新确认」「重新提交」恒在，第三个按钮按结论出现）、主次只切换类名（`primaryKind`），不再按结论重建元素，遮蔽随之消失；结论落定后主动把焦点放回「重新确认」。改名「重新确认」同步 9 个文件（两个面板组件、列表页注释、合同与四个测试文件），开发记录历史条目不改写。
- **用例**：新建面板补三种结论的按钮层级断言（没有结论 → 主「重新确认」；查不到 → 主「重新提交」；不一致 → 主「到列表核对」且「重新提交」禁用）与「点『到列表核对』：先发 verify 让列表按名称筛选再收起、不弹确认」用例；详情面板在既有用例的三个结论段各补一条层级断言；`venues.spec.ts` 19 项全过（第 1 次，退出码 0，「带编号不一致后重新提交」场景改为「查不到 → 主按钮重新提交 → 核实一致进详情」，不一致收起场景改点「到列表核对」）；`design-system.spec.ts` 场地 9 项全过（第 1 次，退出码 0，新增纵排用例：1440 / 1024 / 390 三档 `.notice__actions` 上沿 ≥ `.notice__text` 下沿、页面无横向滚动，量测数字 `console.log` 打进日志）；`npx vitest run` 220 项（25 个文件）；`pytest tests/api` 107 项（本轮不改 Python）；`npm run build` 通过。
- **量测**（1440 / 1024 / 390，浅色；三档按钮行上沿与正文下沿的间隔都是 24px，按钮行高 44px）：新建面板待核实正文列宽 563 / 506 / 248；详情面板待核实正文列宽 994 / 578 / 232。
- **教训**：同名函数与局部常量在同一个作用域里，对象字面量内引用的名字解析到最近的绑定——遮蔽错误在运行时才暴露，而且能被断言弱的用例长期掩盖；「点击后断言请求真的发出」比「断言界面还在」更能抓住这类坏绑定。结论驱动的按钮组不要按结论重建元素：焦点保持与 DOM 稳定都靠元素固定，主次用类名表达就够。

### [2026-12-08] 场地页第四修正轮：离开守卫里的地址栏改写会把跳转取消掉

- **环境**：Windows 11，独立工作树（分支 `feat/web-venues`）；浏览器用例经本机浏览器测试脚本（Edge 通道，`--workers=1`，自起开发服务器）运行，单测 `npx vitest run`。
- **发现**：第三轮代码复核时定位：待核实未核对时点侧栏离开本页，点「仍然离开」后管理员并不离开。链路是面板的 `confirmLeave` 复用了关闭路径——确认通过后先发出 `verify` 让页面 `router.replace` 把地址栏关键词改成提交的名称；离开守卫还在等待确认期间，这个 `replace` 另起一次导航，vue-router 在离开守卫之后检查「挂起的导航是否还是当前这次」，不是就把原来的跳转按「已取消」丢掉。`「仍然离开」` 此前在浏览器用例里零命中，单测也没有覆盖离开路径，问题从第三轮的取消口径改动起就存在。修法是把离开确认与面板关闭分开：离开的确认只决定是否离开，确认后不改地址栏、不收起面板（页面随路由卸载），守卫等待期间没有任何地址栏改写，跳转正常完成。
- **修复后结果**：`venues.spec.ts` 19 项全过（第 1 次，退出码 0，新用例点侧栏「排课管理」→「仍然离开」→ 地址栏是 `/admin/sessions`，回到场地页没有残留的名称筛选）；单元两条经 `RouterView` 的守卫用例（仍然离开：`currentRoute` 是目标路由、`verify` 没有发出、`query` 为空；留在此页：停在 `/admin/rooms`、面板还在）；`npx vitest run` 218 项（25 个文件）；`pytest tests/api` 107 项；`npm run build` 通过。全量运行：70 通过 / 0 失败 @ 8506d13（Edge 通道，`--workers=1`，约 1.1 分钟；基线 43，新增 27：`venues.spec.ts` 19、`design-system.spec.ts` 8）。
- **教训**：路由离开守卫的确认流程里，等待期间不能做任何会触发导航的副作用（写地址栏的 `router.replace` 也算）——vue-router 完成守卫后会核对挂起导航的身份，期间另起的导航会把原跳转静默取消。「同一个确认函数服务两条路径」看起来是复用，实际把收起的副作用（筛选列表）带进了离开路径；两种去向的确认要分开写，各自的确认只做各自去向需要的事。测试上，守卫分支的行为差异（跳不跳、地址栏变不变）要各给一条用例，只测「弹不弹对话框」抓不到这类副作用。

### [2026-12-08] 场地页第三修正轮：停用后焦点丢失的浏览器定位与列宽量测

- **环境**：Windows 11，独立工作树（分支 `feat/web-venues`）；浏览器用例经本机浏览器测试脚本（Edge 通道，`--workers=1`，自起开发服务器）运行，单测 `npx vitest run`，取证脚本自起开发服务器，用后关闭。
- **发现**：`venues.spec.ts` 首跑 17 通过 1 失败，失败的「停用成功后焦点在恢复按钮」断言 `locator(':focus')` 无匹配——`document.activeElement` 是 `body`。根因不在实现的原有焦点逻辑，而在浏览器行为：确认对话框关闭时原生 `dialog.close()` 会把焦点还给打开前的按钮，但按钮此刻已因请求在途被设为 `disabled`（Vue 异步渲染让禁用生效在焦点归还之后），Chromium 在聚焦元素被禁用的瞬间把焦点交回 `body`，响应返回解除禁用后焦点不会自动恢复。jsdom 不复现「禁用踢焦点」，单测一直是过的，这类问题只有真实浏览器抓得到。修复是把启停成功后的焦点主动放回状态按钮（停用与恢复是同一个 `<button>` 元素，只换文案与类名，放回它语义不变）；单测删掉手动 `focus()` 桩、断言验证实现主动放回。
- **修复后结果**：`venues.spec.ts` 18 项全过（第 2 次，退出码 0，停用后焦点落在「恢复场地」按钮上）；`design-system.spec.ts` 场地 8 项全过（第 1 次，退出码 0，上一轮剩余三条未重跑的用例一并闭环）；`pytest tests/api` 107 项（新增建档带编号的错误体回显用例 1 项，不改 Python）；`npx vitest run` 216 项（25 个文件，场地六个文件 48 项）；`npm run build` 通过。720～1151 名称列上限 240 的量测：760px 名称 240.00 / 位置 177.97、1024px 名称 240.00 / 位置 161.97（上一轮 280 上限时此档只剩约 122，两行截断放不下几个字）、1151px 名称 240.00 / 位置 288.97，三档表格 `scrollWidth === clientWidth` 无横向滚动。
- **教训**：「同一按钮元素保住焦点」的假设在真实浏览器不成立——禁用聚焦中的元素是浏览器主动转移焦点的触发器，解除禁用不恢复；涉及禁用态切换的焦点断言必须放回真实浏览器验证，jsdom 单测测不出。量测类断言在 `console.log` 输出实测数字（名称列、位置列、`scrollWidth`），比只断言上限多留一份证据。

### [2026-12-08] 场地管理页视觉评审修正轮的验证与取证

- **环境**：Windows 11，独立工作树（分支 `feat/web-venues`）；浏览器用例经本机浏览器测试脚本（Edge 通道，`--workers=1`，自起开发服务器）运行，单测 `npx vitest run`，取证脚本自起开发服务器，用后关闭。
- **发现**：`venues.spec.ts` 首跑 13 通过 3 失败，全部是测试夹具与断言口径错、不是实现错：① 两条按编号核实用例的应答档案用 `ROOMS[0]` 展开（位置「3 层东侧」），用例只填名称、提交位置为 `null`，`matchesSubmitted` 比位置永远不一致，面板永远进不了详情——应答改用位置为 `null` 的 `ROOMS[1]` 展开；② 收起行的断言写 `toHaveAttribute('aria-expanded', 'false')`，而实现是收起后整个移除属性（aria 布尔属性写 `"false"` 会被读作「可展开但收着」，与详情面板矛盾）——断言改 `getAttribute(...) === null`。单测夹具当时用 `location: null`，按文件过滤的运行 `npx vitest run tests/unit/room-create-panel.test.ts tests/unit/room-detail-panel.test.ts tests/unit/room-list-page.test.ts` 30 项全过（这条过滤器里三个文件的替身都是短文本，合同上限文本只在浏览器夹具里），浏览器夹具没对齐同一口径。
- **修复后结果**：`venues.spec.ts` 16 项全过（第 2 次，退出码 0）；`design-system.spec.ts` 场地 8 项全过（第 1 次）；`pytest tests/api` 106 项（不改 Python）；`npx vitest run` 212 项；`npm run build` 通过。取证 20 张截图与量测结果，验收数字全部达标：1440/1024 行高 48（长名称行也是 48，`text-overflow: ellipsis` 生效、单元格 scrollWidth 1432 但列宽 280）；位置列 1440 宽 537.97、1024 宽 121.97；1024 整页与表格 `scrollWidth === clientWidth`（712=712、710=710，共享规则引起的横向溢出不再出现）；390 位置两行 42px、行高 254.5 无溢出；详情面板 y=88 < 表格 y=473；当前行 `box-shadow: inset 3px 0 0 0 rgb(198,240,0)`；越界提示 1 行；提交中帮助行 2/2；待核实正文 1440 宽 563 / 390 宽 248 六行；浅深 10 对 MD5 全不同。
- **教训**：组件比对「提交的输入」时，浏览器夹具与单元夹具必须按同一规则构造（本例位置省略= `null`）；断言 DOM 状态先确认实现的语义（属性移除 vs 置 `"false"`），别按印象写期望值。另发现：`fetchQuery` 默认 `networkMode: 'online'` 在离线时挂起不调 `queryFn`，用 `onlineManager.setOnline(false)` 加拒收 mock 的单元用例可以在没有真实网络的情况下验证「不挂起、直接落失败提示」。

### [2026-12-07] 场地管理页浏览器用例首次运行与修正

- **环境**：Windows 11，独立工作树（分支 `feat/web-venues`，并线后 HEAD `e5a9ba5`，合并了 dev `5ef462a`）；浏览器用例经本机浏览器测试脚本执行（Edge 通道，`--workers=1`，自起开发服务器），单测 `npx vitest run` 25 个文件 208 项。
- **发现**：`venues.spec.ts` 首跑 8 通过 5 失败，`design-system.spec.ts` 场地分节首跑 3 通过 5 失败。两处是实现缺陷：① 对比度用例的详情拦截 GET 分支固定返回第一个场地，点瑜伽室行详情仍显示操房 A——改为按编号从列表数据取应答；② 新建面板标题 `h2` 缺 `ref="heading"`，`focusPanel` 只滚不聚焦，浏览器用例「面板打开后焦点在标题」抓到（jsdom 单测没覆盖这条链路，补了单元断言：打开新建面板后 `document.activeElement` 是面板标题）。三处是测试口径与竞态：③ 布局用例共用含 40 字名称场地的数据，长文本把表格最小宽度撑到 1240（1024 宽横向溢出）、把位置列挤到折行（行高 64 与 1260.5）——布局断言改用不含长文本行的短文本子集（设计 9.4 的「位置用短文本，行高恰为 48」本就是布局用例的前提）；④ 新建面板布局在「待核实提示条」段仍断言主按钮是「创建场地」，而组件此时正确地进入待核实态、主按钮让位给「刷新核对」——断言按两态区分；⑤ 两处「列表重新请求」断言把计数基准取在动作完成之后，invalidate 触发的重取在等提示条断言期间往往已完成，`> before` 永远不成立——基准提前到点按钮之前。另有建档成功 mock 返回旧名称与「无权访问」标题选择器不唯一两处小修。
- **修复后结果**：`venues.spec.ts` 13 项通过（Playwright 退出码 0）；`design-system.spec.ts` 场地分节两次运行机会用完时 5 通过 3 失败，剩余三条（新建面板布局、浅色与深色对比度）的修复（待核实态断言、补 422 拦截）已落地但未重跑。
- **教训**：从未运行过的浏览器用例首跑失败率极高（本例 21 项里 10 项失败），写完就跑一次能省掉成串的返工；mock 应答必须与断言同一来源推导（详情按编号应答、建档按提交内容应答），「固定返回第一个」的捷径会同时骗过组件和用例。

### [2026-12-08] 教练建档带请求编号一轮的独立复核与全量运行记录

- **环境**：Windows 11，独立工作树（分支 `feat/web-coaches`）；Node 25.2.1，Vitest 4.1.12（jsdom，UTC+8），Playwright 1.57.0（Edge 通道，UTC+8）。重型命令串行执行。
- **命令与结果**：本轮独立代码复核（阻塞 0、应修 1、建议 0）后，在修正提交 `28b0e9b` 上：`npm test` Vitest 361 项通过（26 个文件）；`npm run build` 通过；浏览器过滤运行 `coaches.spec.ts` 21 项通过 / 0 失败；随后全量浏览器测试 92 项通过 / 0 失败（Edge 通道、`--workers=1`，约 1.6 分钟，按文件：`coaches.spec.ts` 21、`design-system.spec.ts` 35、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`shell.spec.ts` 7）。
- **发现与修复**：复核的应修 1——两条浏览器用例（侧栏离开本页、抽屉期间的 Esc 行为）在提交结果未知后没有拦截自动发出的按请求编号核实请求，请求落到开发服务器的 `/api` 代理：本机 8000 端口无服务时代理失败回 500、有服务时可能回 404，两条环境得出不同的核实结论，后者会让离开确认对话框弹不出来、用例超时。修法是补上核实路由拦截（回 500）并加注释说明，用例结论不再取决于运行机器上 8000 端口的环境。核对同文件全部「提交回 503」的用例：其余会发出核实请求的都已拦截，唯一没拦的「收起新建面板后表头不被吸顶顶栏盖住」没有提交动作、不发核实请求，不需要拦。
- **限制**：核实接口的替身按合同形状返回，真实后端的建档路由收 `requestId` 与核实路由待后端改动进 dev 后联调（同上一条）。

### [2026-12-08] 教练建档带请求编号的用例改写与运行记录

- **环境**：Windows 11，独立工作树（分支 `feat/web-coaches`）；Node 25.2.1，Vitest 4.1.12（jsdom，UTC+8），Playwright 1.57.0（Edge 通道，UTC+8）。重型命令（Vitest 全量、构建、浏览器过滤运行）串行执行。
- **命令与结果**：`npm test` Vitest 361 项通过（26 个文件、0 条 `todo`）；`npm run build`（`vue-tsc --noEmit` + `vite build`）通过；浏览器过滤运行 `coaches.spec.ts` 21 项通过 / 0 失败（Edge 通道）。单测删改按编号核实与按姓名筛选的旧用例，新增按请求编号核实的三态（查到按成功、404、查询失败）、重新提交沿用同一请求编号与请求体、全新提交换新编号、核实期间输入只读、离线落到查询失败、迟到的旧核实不产生第二个 created、在途核实点「重新确认」复用同键查询；浏览器用例把建档待核实场景改为拦截 `/api/coaches/by-request/*` 返回 200 / 404 / 500，断言重新提交的请求体与首次相同。
- **发现与修复**：改写中发现自动核实挂起时点「重新确认」被在途标志挡住（点了没有响应）——手动重新确认改为作废在途轮次（加代次、收走标志）后启动新一轮；同键在途的查询被 TanStack Query 复用（`fetchQuery` 不再发第二个请求），用例按「复用在途查询」断言而不是「发出第二个请求」。
- **限制**：核实接口的替身按合同形状返回，真实后端的建档路由收 `requestId` 与核实路由待后端改动进 dev 后联调。

### [2026-12-08] 后端合同补充的文档提交

- **说明**：本条对应纯文档提交（后端合同 §17.5 补教练域写操作的核实口径、§13.2.1 补 `InvalidState` 异常说明），没有运行测试；上一轮的全量结果见上一条。

### [2026-12-08] 窄屏聚焦落点与提示条按钮焦点保持修正的验证
- **环境**：同前（独立工作树 `feat/web-courses`，本轮起点 `a253eba`）；Vitest、`npm run build` 与过滤浏览器用例在工作树 `frontend/` 经本机浏览器测试脚本（Edge 通道，`--workers=1`）串行运行，后端路由测试用主检出虚拟环境、替身 Logic。
- **现象与改法**：390 宽从已滚动的列表进入编辑态，聚焦的名称输入框停在实际 113px 的两行吸顶顶栏下面——浏览器的聚焦滚动只看目标元素在不在视口内，`scroll-margin-top` 只加在表单容器上，聚焦的输入框上没有，被顶栏盖住时不会滚。新增共享的 `revealThenFocus(container, target)`（先把带 `scroll-margin-top` 的容器滚到顶栏下方，再 `focus({ preventScroll: true })`），进入编辑态与详情、新建面板打开聚焦标题都改为同一写法。详情面板待核实提示条四个按钮与标签分区「重新提交」在查询或提交在途时从 `disabled` 改 `aria-disabled` 加 `aria-busy`、点击由守卫拦住（详情面板的 `close()` 补守卫），查不到结论下的「重新提交」保留禁用外观并附 `title`。
- **单元测试写法**：详情面板两条既有用例改写——在途用例断言三个在场按钮（收起在查不到结论下才出现在提示条里）的 `aria-disabled`、`aria-busy` 与无 `disabled` 属性，点「重新确认」后焦点仍在该按钮（在途时按钮文字是「正在查询…」，按别名精确匹配；`mountPanel` 需 `attachTo: document.body`，焦点断言才成立），解析恢复后 aria 属性移除；查不到用例断言「重新提交」的 `aria-disabled="true"`、`title` 等于说明文案、无 `disabled` 属性。标签分区补 1 条「提交在途时『重新提交』置 aria 属性且焦点保持在按钮上」（第二次 `addCourseTag` 用 `mockImplementationOnce` 返回不 resolve 的 Promise 挂起）。浏览器用例补 1 条：390 宽先滚动列表再进入编辑态，断言焦点在名称输入框、输入框与「课程名称」标签的中心 `elementFromPoint` 命中自身、输入框顶边不小于吸顶顶栏底边（jsdom 没有 `scrollIntoView`，单元里用空实现打桩，量测只在浏览器用例做）。
- **过滤运行**：390 编辑态聚焦落点 1 项通过；面板打开路径（「新建模板」、点行打开详情、390 编辑态）3 项通过——面板打开改为先滚到顶栏下方，点行与「新建模板」的既有用例补跑确认交互不受影响；「待核实」组 5 项通过（含归档结果待核实，直接走详情面板提示条按钮）。`npm run build` 第 1 次失败是浏览器用例命中测试函数的参数类型（`Element` 收不进 `HTMLElement` 参数），放宽为 `Element` 后通过。
- **实际运行**：Vitest 全量 396 项通过（27 个文件；详情面板改写两条不增数，dev 基线 305 + 本分支 90 + 标签分区新增 1 = 396）；`pytest tests/api -q` 112 项通过（沿用上一轮，本轮未改 Python）。全量浏览器用例在 `8f847f7` 上以 Edge 通道单 worker 运行，98 项全部通过（按文件：`courses.spec.ts` 24、`design-system.spec.ts` 38、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`shell.spec.ts` 7）。
- **未运行**：真实 API 联调 0 项。

### [2026-12-08] 课程管理页第五轮修正的验证
- **环境**：同前（独立工作树 `feat/web-courses`，本轮起点 `d02784e`）；Vitest、`npm run build` 与过滤浏览器用例在工作树 `frontend/` 经本机浏览器测试脚本（Edge 通道，`--workers=1`）运行，后端路由测试用主检出虚拟环境、替身 Logic。
- **现象与改法**（聚焦复核两项应修与采纳建议）：校验失败滚动从滚到出错字段改为滚到 `.field` 整块并 `block: 'center'`（jsdom 没有布局，滚动行为只在浏览器用例里量：1440 与 390 宽下断言第一个出错输入框中心 `document.elementFromPoint` 命中输入框本身、第一条错误说明顶边不小于吸顶顶栏底边）；关闭确认拆「面板内收起」与「离开本页」两种口径，单元经 `RouterView` 与 `onBeforeRouteLeave` 各补一条（「仍然离开」跳到目标页且不发 `verify` / `close`、「留在此页」停在原地），浏览器用例补点侧栏离开的对话框文案与返回后的地址栏断言；「放弃修改」后焦点交还面板标题（jsdom 断言 `document.activeElement`）；长标签撑破面板改样式解决（719 以下标签列折行、「操作」列固定 120px），设计系统用例补四个宽度档的量测断言。
- **第二轮追加暴露的两个用例缺陷**：其一，`courses.spec.ts` 的不一致用例仍点「重新提交」，而该结论下这个按钮已按新规则禁用，用例失败一次后改写为「去列表核对」收起筛选、清除筛选后重新打开面板再提交（顺带覆盖新出路与「重新确认」次按钮的层级断言）；其二，提示条纵向排布断言的容差写错——量到正文列与提示条整体宽差 68px，起初按 16px 内边距写的 40px 上限，实际 `.notice` 左右内边距是 `--s-4`（32px）加 4px 边条，修正上限为 72px，这不是页面缺陷。
- **过滤运行**：`courses.spec.ts` 21 项通过（追加后两次过滤运行：第 1 次 20 通过 1 失败即上述不一致用例，第 2 次全过）；`design-system.spec.ts` 课程页 11 项通过（追加后两次：第 1 次 10 通过 1 失败即上述容差，第 2 次全过）。待核实提示条的正文列宽在 1440 / 1024 / 390 三档由用例量出并存测试附件，数字见 development-log 同日条目。
- **实际运行**：课程页 7 个文件单元 89 项通过（本轮只改写断言不新增用例数；上一批 +2 后的实数，前两轮文档写 83 / 85 项有误，基线用例数实为 87）；`npm test` 全量 257 项通过（26 个文件）；`npm run build` 通过（第 1 次类型错误是上一批用例里对 `get('dialog')` 返回值调 `.exists()`——该类型已 Omit 掉 `exists`，`get` 本身找不到就抛错，断言多余，删除后通过）；`pytest tests/api -q` 112 项通过（本轮未改 Python）。
- **未运行**：全量浏览器用例待在最终提交上重跑；真实 API 联调 0 项。

### [2026-12-08] 课程管理页独立视觉评审修正的验证
- **环境**：同前（独立工作树 `feat/web-courses`，本轮起点 `24c524b`）；Vitest、`npm run build` 与过滤浏览器用例在工作树 `frontend/` 经本机浏览器测试脚本（Edge 通道，`--workers=1`）运行，后端路由测试用主检出虚拟环境、替身 Logic。
- **现象与改法**：视觉评审裁定后修详情面板标题（查看态显示模板名、编辑态标题可见）、说明与标签表限宽、列表脚注与编号号牌、720-1151 档名称列收窄到 240、新建面板待核实动作移进提示条、取消收起面板先按提交名称筛选、面板收起后焦点交还「新建模板」、类型字段改只读输入框、前端校验失败滚到第一个出错字段。单元新增 1 项（新建面板收起后焦点交还筛选条的「新建模板」）；校验失败滚到出错字段不补单元用例——jsdom 没有布局，`scrollIntoView` 只有调用与否可断言。
- **过滤运行暴露的用例遗漏**：详情标题改模板名后，`courses.spec.ts` 有四处「创建成功进入详情」的标题断言（`heading 课程模板详情`）没跟上，第一轮 16 通过、4 失败，逐处改为断言对应模板名；第二轮再暴露一处待核实提示旧文案断言（19 通过、1 失败），改为新文案；第三轮 20 项全部通过。
- **实际运行**：`pytest tests/api -q` 112 项通过（本轮未改 Python）；`npm test` 全量 255 项通过（26 个文件，课程页 7 个文件 83 项）；`courses.spec.ts` 20 项通过（三次过滤运行）；`design-system.spec.ts` 课程页过滤运行通过（本轮有注释措辞更新需实跑验证）；`npm run build` 通过。
- **未运行**：全量浏览器用例待在最终提交上重跑；真实 API 联调 0 项。

### [2026-12-08] 并入共享页面网格分支与 dev 后的全量用例运行记录

- **环境**：Windows 11，独立工作树（分支 `feat/web-coaches`）；Node 25.2.1，Vitest 4.1.12（jsdom，UTC+8），Playwright 1.57.0（Edge 通道，UTC+8）。重型命令（Vitest 全量、构建）串行执行。
- **命令与结果**：并入共享页面网格分支 `d298fa1`（已含 dev `16e94c4`），合并提交 `6e1e644`，对齐与文档提交 `328257d`、`fe91904` 之后为纯文档变更。全量浏览器测试 `npm run test:e2e` 91 项通过 / 0 失败（约 1.6 分钟，按文件：`coaches.spec.ts` 20、`design-system.spec.ts` 35、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`shell.spec.ts` 7）；`npm test` Vitest 360 项通过（26 个文件、0 条 `todo`）；`npm run build`（`vue-tsc --noEmit` + `vite build`）通过；`pytest tests/api` 107 项通过。
- **限制**：视觉复核提出的「面板打开期间页面继续下滚后收起，表头不回到吸顶顶栏下方」未在本分支处理——浏览器对已在视口内的聚焦元素不滚动是既有行为，各页面一致，留作跨页面的统一修正。

### [2026-12-08] 第三次并入 dev 后的全量用例运行记录
- **环境**：Windows 11，合并提交 `63a9b51`（`fix/web-page-grid` 分支第三次并入 dev `16e94c4` 后）；Edge 通道全量浏览器测试串行运行（`--workers=1`）。
- **全量浏览器测试**：63 项通过 / 0 失败，约 1.1 分钟。按文件：`design-system.spec.ts` 27、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`shell.spec.ts` 7。dev `16e94c4` 为 58 项，本分支新增 5 项与前两次并入相同。
- **单元与构建**：Vitest 全量 305 项通过、没有 `it.todo`（20 个文件）；生产构建 `npm run build`（`vue-tsc --noEmit` + `vite build`）通过。
- **合并说明**：`frontend/tests/README.md` 的浏览器段以本分支版为基并进 dev 的两处（`member-edit.spec.ts` 的刷新确认一句、共享样式修正的「另有两条」），架构分册第 8 节以 dev 段为主体接本分支的追加句；两份文档都对两个父提交做了字符级差异复核，确认只有预期改动。


### [2026-12-08] 并入共享页面网格分支与 dev 后的全量用例核对（器械分支）

- **环境**：工作树 `feat/web-equipment`（本轮从 `080a016` 起回填）；全量浏览器测试 Edge 通道、`--workers=1`。
- **命令与结果**：全量浏览器测试 96 项通过 / 0 失败（约 1.8 分钟；按文件：`design-system.spec.ts` 38、`equipment.spec.ts` 22、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`shell.spec.ts` 7）；Vitest 全量 390 项通过（27 个文件，无 `it.todo`）；生产构建通过；替身路由测试 `pytest tests/api` 111 项通过。器械单元过滤运行 `equipment.spec.ts` 22 项一次通过，开发记录结构检查通过。

### [2026-12-08] 器械分支并入 dev（345f98a）后的合并验证

- **合并冲突解法**：三份开发记录两边条目取并集（同日本分支在前，各删一条孤立标题）；`frontend.md` 第 8 节两段全量基线句各自保留；`frontend/tests/README.md` 浏览器测试段取 dev 超集版、器械用例段保留、结尾段合并；`feature-list.csv`、`styles.css`、`design-system.spec.ts` 自动合并，dev 的样式改动（记分牌与会员修改页表单）与器械分节无交集。
- **合并提交 `e2019dd` 的验证**：Vitest 384 项通过另有 3 条 `it.todo` 占位（27 个文件）、生产构建通过（串行运行）；全量浏览器测试 87 项通过 / 0 失败（约 1.8 分钟；按文件：design-system 32、equipment 21、member-create 8、member-detail 6、member-edit 8、members-list 6、shell 6，其中器械单元 32 项）、`tests/api` 111 项通过；开发记录结构检查与功能清单逐格比对（基线 `4ee3e27`：器械各行与 FE-MEM-03，FE-EQ-03 含第 8 列）通过。

### [2026-12-08] 器械页面第三轮修正的验证（描述列吸收余宽、说明态面板同宽与说明位置断言）

- **环境**：工作树 `feat/web-equipment`（本轮基线 `99acd66`）；Vitest 与生产构建串行运行，浏览器用例带过滤器经本机浏览器测试脚本（Edge 通道，`--workers=1`）运行；本轮不拍截图（描述列的新数字已由评审者注入验证，用例断言覆盖后无需再量测）。
- **描述列吸收余宽**：720～1151 收窄规则补 `width: 100%` 并把区间改为显式的 `min-width: 720px`；描述列宽按评审者注入量测为 720 → 114.7、768 → 162.7、1024 → 138.7、1100 → 214.7（720、1152、390 不变），30 字描述的行数 768 由 6 变 4、1024 由 6 变 5、1100 由 6 变 3；「完成维修」完整可见、表宽等于面板可见宽、页面不横向滚动。既有用例没有描述列宽度或行数的固定值断言，无需调整。
- **用例**：报修页用例（1440 / 1024 / 390 档）末尾把详情响应改为维修中后 `page.reload()`，在 1440 与 1024 断言 `.fault-page > .state` 与 `.fault-target` 外宽相等（用例标题补「说明态面板同宽」，仍是 11 项、不另起条数）；详情用例的宽度循环加 1100 档（六档），并在 1024～1151 两档补「每条 `.action-note` 顶缘不低于三枚按钮顶缘最大值」的断言。
- **运行**：`tests/api` 111 项通过（本轮不改 Python）；Vitest 253 项（26 文件）通过；生产构建通过；`design-system.spec.ts -g 器械` 11 项经本机浏览器测试脚本一次通过（16.7s，日志不入库）；开发记录结构检查脚本通过。全部提交后统一运行全量浏览器测试：75 项通过 / 0 失败（基线 43 项，本单元新增 32 项——`equipment.spec.ts` 21 项、`design-system.spec.ts` 器械核对 11 项），串行约 1.4 分钟；`pytest tests/api` 111 项、功能清单逐格比对（相对合并基线 `4ee3e27` 只有器械七行第 7、9 列变化）、开发记录结构检查与 `git diff --check` 同轮复核通过。

### [2026-12-08] 并入 dev 后的全量用例运行记录
- **环境**：Windows 11，合并提交 `201f4b8`（`fix/web-page-grid` 分支并入 dev `345f98a` 后）；Edge 通道全量浏览器测试串行运行（`--workers=1`）。
- **全量浏览器测试**：60 项通过 / 0 失败，约 1.1 分钟。按文件：`design-system.spec.ts` 25、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 8、`members-list.spec.ts` 6、`shell.spec.ts` 7。dev `345f98a` 为 55 项，本分支新增 5 项：页面网格两条（长姓名三档视口、短数据宽度一致）、破坏性按钮两档对比度、表格行手形光标、外壳 Esc 跳过模态对话框。
- **单元与构建**：Vitest 全量 299 项通过，另 3 条 `it.todo`（20 个文件）；生产构建 `npm run build`（`vue-tsc --noEmit` + `vite build`）通过；`pytest tests/api` 52 项通过（dev 侧带入，本分支不含 Python 改动）。
- **合并说明**：三份开发记录的合并冲突按「两边条目都保留、按条目时间降序取并集」解决，`frontend/tests/README.md` 浏览器段以本分支版为基并入 dev 的会员资料修改页一句；本条目是合并后的数字补记，合并前各轮的数字以各自条目为准。


### [2026-12-08] 再并入 dev 后的全量用例运行记录
- **环境**：Windows 11，合并提交 `f206490`（`fix/web-page-grid` 分支再并入 dev `8922a99` 后）；Edge 通道全量浏览器测试串行运行（`--workers=1`）。
- **全量浏览器测试**：62 项通过 / 0 失败，约 1.1 分钟。按文件：`design-system.spec.ts` 27、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 8、`members-list.spec.ts` 6、`shell.spec.ts` 7。dev `8922a99` 为 57 项，本分支新增 5 项与上次并入相同（页面网格两条、破坏性按钮两档对比度、表格行手形光标、抽屉对话框里的 Esc）。
- **单元与构建**：Vitest 全量 299 项通过，另 3 条 `it.todo`（20 个文件）；生产构建 `npm run build`（`vue-tsc --noEmit` + `vite build`）通过；`pytest tests/api` 52 项通过（dev 侧带入，本分支不含 Python 改动）。
- **合并说明**：`styles.css` 的 `.btn-danger` 区块保留本分支两档并带上共享样式修正给 `.btn-quiet` 加的透明底；`design-system.spec.ts` 文末 dev 两条在前、本分支四条在后；架构分册第 8 节以 dev 段为主体接本分支追加句；两份开发记录取并集。本条目是合并后的数字补记，之前各轮的数字以各自条目为准。


### [2026-12-08] 外壳 Esc 跳过模态对话框的变异核对
- **修正前实测**：390 视口建档页填姓名后打开抽屉、点侧栏链接弹出「放弃已填写的内容？」对话框，按 Esc 后对话框关闭但抽屉也被外壳一起收起——新用例断言「对话框关闭后抽屉仍打开」失败，期望 `true` 实际 `false`（`.app` 已不带 `is-open`），与界外复核看到的现象一致。
- **用例**：`shell.spec.ts` 新增一条：建档页填姓名 → 打开抽屉（断言主区 `inert`）→ 点一条离开建档页的侧栏链接（断言对话框可见、`.app` 仍带 `is-open`）→ 第一次 Esc 断言对话框消失、抽屉仍打开、主区仍 `inert`、焦点不在 `BODY` 且落回点开对话框的那条侧栏链接 → 第二次 Esc 断言抽屉关闭、焦点回 `#menu-button`、主区不再 `inert`。
- **修正后复跑**：`App.vue` 的 `onKeydown` 开头加 `dialog[open]` 早退后同一用例通过（1 passed，Playwright 退出码 0；修正前那次 1 failed，退出码 1）。期间另有一次过滤器词与用例标题没对上的空跑（No tests found），没有产生断言结论。
- **其余**：Vitest 全量 168 项通过（19 个文件）；生产构建 `npm run build`（`vue-tsc --noEmit` + `vite build`）通过。本分支本轮不含 Python 改动，未运行 pytest 与数据库测试。


### [2026-12-08] 表格行手形光标按表格启用的量测
- **量测**：会员列表行的 `cursor` 计算值为 `pointer`（整行点击的表格带 `.data--row-click` 修饰类）；同一页面临时插入一张不带修饰类的 `.data` 表格，其行 `cursor` 计算值为默认的 `auto`，量完即移除。悬停底色等其他行规则未动，不需另量。
- **用例**：`design-system.spec.ts` 末尾新增一条，先打开会员列表断言行光标为 pointer，再在 `.table-block` 后临时插入不带修饰类的 `.data` 表格断言行为默认光标（写法参照破坏性按钮对比度用例的临时插入）。
- **运行**：过滤器运行 `design-system.spec.ts` 匹配「手形光标」的 1 条新增用例通过，Playwright 退出码 0；Vitest 全量 168 项通过（19 个文件）；生产构建 `npm run build`（`vue-tsc --noEmit` + `vite build`）通过。
- **说明**：本分支本轮不含 Python 改动，未运行 pytest 与数据库测试。


### [2026-12-08] 修改页 beforeunload 拦截与待办用例清理的验证（PR #31 合并后的界外小修正）
- **环境**：Windows 11，同一工作树（分支 `fix/member-edit-followups`）。Node 25.2.1、Vitest 4.1.12（jsdom）、Playwright（msedge channel）。Vitest 全量、构建与浏览器用例串行运行，浏览器测试先起开发服务器、再全量运行。
- **前端单元**：`member-edit-page.test.ts` 新增 5 条（124 → 129）：jsdom 没有实现 `beforeunload` 的默认行为、监听器照常触发，`fireBeforeUnload` 助手派发 `cancelable: true` 的 `beforeunload` 事件后断言 `defaultPrevented`。覆盖：表单脏、保存在途（PUT 未返回）、核实未得出结论 → 被拦；表单干净且空闲 → 不拦（同一条里点「返回详情」离开页面后再派发也不拦，核对监听随卸载移除）；已确认离开（`departing`，导航用 `holdNavigation` 扣在 `beforeResolve`）→ 不拦。
- **变异核对**：先写测试再改实现。改之前 3 条「被拦」用例失败（`defaultPrevented` 收到 false——页面还没有监听 `beforeunload`），2 条「不拦」用例通过（没有监听器时本来就不拦）；加上监听与判定后 5 条全过。判定抽成 `noLeaveGuard()` 供站内两个守卫与 `beforeunload` 复用，守卫合并判定后全量行为不变（129 项全绿）。
- **待办用例清理**：3 条 `it.todo` 逐条核对均有实测试覆盖，直接删——「未修改时按钮禁用、不发 PUT」（Q1）对应「比较用规范化口径」用例：原值未动时断言按钮禁用、绕过按钮直接提交表单断言 `updateMember` 未被调用（e2e 里另有未修改禁用、改姓名才可点的用例）；「PUT 网络失败后 getMember 也失败」（Q2）对应「PUT 网络失败后核实 GET 也以网络错误失败」用例：未得出结论态的黄条、禁用与只读、再提交不发 PUT、「重新确认」只再调 getMember（文案与待办里拟的「请稍后再试」不同，以实现的「请稍后点“重新确认”」为准）；「保存中点“返回详情”弹同一对话框」（Q4）对应紧邻的「保存中（PUT 未返回）点「返回详情」」用例。
- **前端构建**：`npm run build`（`vue-tsc --noEmit` 加 `vite build`）通过（`BeforeUnloadEvent` 的 `returnValue` 赋值无类型报错）。
- **浏览器测试**：`member-edit.spec.ts` 新增 1 条：改姓名后 `page.reload()` 配合 `waitForEvent('dialog')`，断言 `dialog.type() === 'beforeunload'`，`dismiss()`（留在页面）后 URL 与输入值都不变；改回原值再刷新不弹、页面直接重载。Edge 通道无头模式下 `fill` 的输入即构成用户激活，对话框正常弹出，没有改用 `keyboard.type`。实现细节：被 `beforeunload` 中止的导航不会让 Playwright 的 `reload()` 结算，等它会在 30 秒测试超时后以「页面已关闭」收场，用例不 await reload 的 promise，以页面状态断言收尾。全量 56 项通过（基线 55）。第一次全量（56 项通过）用的是独立开发服务器，标为「需重跑」；随后重跑，56 项通过，以重跑结果为准。
- **全量数字**：`npx vitest run` 20 个文件 305 项通过、无 `it.todo`（3 条已删）。


### [2026-12-08] 会员详情页形状检查修正的验证（PR #31 合并后的界外小修正）
- **环境**：Windows 11，独立工作树（分支 `fix/member-edit-followups`，基于 dev `345f98a`）。Node 25.2.1、Vitest 4.1.12（jsdom）。
- **前端单元**：`npx vitest run`，20 个文件 300 项通过、3 项 `it.todo`（基线 299；`member-detail-page` 14 → 15）。新增 1 条：`getMember` 解析成 `{ id: '1043' }`（缺 `name`）时页面显示「会员资料加载失败」与原因「服务返回的会员资料格式不正确。」，不是「没有找到这名会员」；`queryClient.getQueryData(['member', '3', '1043'])` 为 `undefined`（畸形对象不进缓存——修改页共用这个键载入原值）；点重试后 `getMember` 第二次被调用，返回合法档案后正常显示。
- **变异核对**：先写测试再改实现。改之前这条用例失败：`Unable to get [role="alert"]`——页面把畸形对象当正常数据渲染（`MemberCard` 读 `undefined` 的时间字段），既没有错误态、缓存里也有值；改之后通过。这同时验证了缓存断言的抓手：畸形对象当时已写进 `getQueryData`。
- **前端构建**：`npm run build`（`vue-tsc --noEmit` 加 `vite build`）通过（`malformedMemberView` 挪到 `api.ts` 后修改页 import 无类型报错）。


### [2026-12-08] 会员资料修改页第十三轮审计修正的验证（PR #31，对应 CodeRabbit 第十三轮增量审计）
- **环境**：Windows 11，同一独立工作树（分支 `feat/frontend-member-edit`，在 `f94551c` 之上追加本轮修正）。Node 25.2.1、Vitest 4.1.12（jsdom）、Playwright（msedge channel，先起 `npm run dev -- --port 5173 --strictPort` 再全量串行，未遇到开发服务器中途退出）。
- **前端单元**：`npx vitest run`，20 个文件 299 项通过、3 项 `it.todo`（基线 298；`member-edit-page` 123 → 124）。新增 1 条：路由表补中间路由 `/front`（`front-home`，自身不会被渲染），新助手 `redirectTwice` 与 `redirectHome` 同款 deferred 扣在全局 `beforeEach`，放行后把 `/` 先改向到 `/front`、`/front` 再改向到会员列表——改向链共两跳，两跳的 `redirectedFrom` 都是最初的 `/` 目标；用例在保存仍在途时 `departHome` 选「放弃」，放行改向后断言链尾导航被扣在 `beforeResolve`（`gateNavigation`）期间没有第二个确认框、输入保持只读，保存返回后绿条「资料已保存。」、仍未弹确认框，放行链尾后页面随导航卸载、路由落在会员列表。先写测试后改代码：守卫还把 `departureTarget` 换成改向后的路由时，新用例在第一跳放行后的 `expect(h.page.find('dialog').exists()).toBe(false)` 失败——第二跳的 `redirectedFrom` 仍是最初目标，对不上换过的 `departureTarget`，落到确认框上；守卫改成只 `return true` 后通过。
- **from 比较不可达核对**：删掉 `afterEach` 的 `from.fullPath !== departurePath.value` 比较与 `departurePath` / `pendingDeparture` 前后各跑一次全量，结果相同（20 个文件 298 项通过、另 3 条 `it.todo`；`member-edit-page` 123 项）——离开守卫只在去另一条路由记录时才被调用，`from` 不可能等于离开目标；换会员的原地导航完成后 `watch(memberId)` 触发的 `reset()` 已把 `departing` 清掉，轮不到 `afterEach`。该比较是第十一轮按「守卫改向后的离开目标会进入 `from`」的错误前提加的。
- **前端构建**：`npm run build`（`vue-tsc --noEmit` 加 `vite build`）通过（`afterEach` 的 `from` 参数改名为 `_from` 后无未使用参数报错）。
- **浏览器测试**：等 5173 监听后在 Git Bash 里运行 `PLAYWRIGHT_CHANNEL=msedge npm run test:e2e -- --workers=1`（PowerShell 的写法见 `frontend/README.md`：先 `$env:PLAYWRIGHT_CHANNEL = 'msedge'`，再 `npm run test:e2e -- --workers=1`），55 项通过（基线 55）；开发服务器由脚本结束时 taskkill（后台任务退出码 1 属预期）。本分支不改 e2e 用例。


### [2026-12-08] 破坏性按钮两档的对比度核对
- **令牌量测**：红字次按钮的文字用 `--err`，按 WCAG 2.x 公式对底色 `--bg-surface` 计算：浅色 #B3261E 对 #FFFFFF 为 6.54，深色 #FF8E85 对 #1C1D21 为 7.59；悬停底色 `--bg` 上为 5.84 / 8.37，都 ≥ 4.5:1，红字令牌不需要另选。实色红（文字 `--bg-surface` 对底 `--err`）浅色 6.54、深色 7.59。
- **用例**：`design-system.spec.ts` 新增一条对比度用例：列表页临时插入一枚不带修饰符的 `.btn-danger`（当前页面还没有破坏性动作入口），沿用文件里的对比度辅助量红字对底色，浅、深各一次，量完移除；再从建档页填姓名后点「返回会员列表」打开「放弃」对话框，断言确认按钮带 `btn-danger--solid` 并量实色红文字对底色，浅、深各一次。单元测试 `form-components.test.ts` 补两档类名断言：危险确认按钮带 `btn-danger--solid`，非危险确认是 `btn-secondary` 且不带 `btn-danger`。
- **运行**：过滤器运行 `design-system.spec.ts` 匹配「对比度」的 4 条（3 条既有 + 1 条新增）全部通过，Playwright 退出码 0；Vitest 全量 168 项通过（19 个文件）；生产构建 `npm run build`（`vue-tsc --noEmit` + `vite build`）通过。
- **说明**：本分支本轮不含 Python 改动，未运行 pytest 与数据库测试。


### [2026-12-07] 器械页面第二轮视觉评审修正的验证（列表横滚、维修表按钮与动作栏三列）

- **环境**：工作树 `feat/web-equipment`（本轮基线 `a47d060`，修正后 HEAD 为本轮提交）；Vitest 与生产构建串行运行，浏览器用例带过滤器经本机浏览器测试脚本（Edge 通道，`--workers=1`）运行；取证脚本起临时开发服务器于 5198（带 `--host 127.0.0.1`），用完 taskkill 并确认端口释放。
- **修正前实测（决定扩展 720～1023 的依据）**：评审报告只覆盖 1024～1124；对 1023 / 768 / 720 三档实测，720 与 768 下「完成维修」按钮右缘 812 也超出面板可见右缘（702 / 750），被裁与 1024 同因——故把收窄规则从区间查询改写为 `@media (max-width: 1151px)`；1023 不裁（面板 989 ≥ 表宽）。128 在 720 下表 699 仍溢出面板 13px，按定案「取能放下的最小值、不低于 96」实测收到 112：六档 720 / 768 / 1023 / 1024 / 1100 / 1152 表宽全部等于面板可见宽（686 / 734 / 989 / 710 / 786 / 838），按钮完整可见，页面无横向滚动。
- **量测（本轮四项的验收数字，取自本地量测输出）**：列表三列取合同上限（50 / 100 / 100 字符）在 1024 / 1152 / 1280 的 `scrollWidth` 均等于 `clientWidth`，面板内滚动（内容 1112 > 可见 710 / 838 / 966），记分牌、筛选条、分页条三块同宽（712 / 840 / 968），1440 既有结果不变（表 1126 = 面板 1126，不滚）；短值数据 1024 下面板不滚动、三块同宽 712。30 字故障描述在 1024 与 720 下折 7 行（单元格宽 80、行高 21px、高 147）。动作栏三列等宽：1024 三枚 199px 同一顶缘、高 115（待核实态 80）；1100 三枚 225px。报修页器械条、说明态面板与表单三者在 1440 / 1024 下同宽 640。深色截图 5 张均在导航后 `page.evaluate` 设置主题并等 400ms，读回 `dark`，与浅色 MD5 全不同。
- **过程发现（产品缺陷，非用例问题）**：动作栏改三列后首跑用例失败——两枚禁用说明 `<p>` 在 DOM 里位于「报修」与「报废」之间，`.action` 展平（`display: contents`）后整行说明成为网格光标障碍，把「报废」顶到第二行。修法是给说明 `order: 2`（按钮默认 0），放置顺序变三按钮先行、说明殿后；说明不可聚焦，视觉顺序与 Tab 顺序一致。390 的 `.detail-actions .btn { width: 100% }` 不受影响。另：给面板前缀的选择器（三个类）会压过 719 块里两个类的 `min-width: 0`，媒体查询先后顺序救不了层叠，收窄规则保持与 240px 那条同构的无前缀 `.data .c-desc`（该列只在维修记录表出现）。
- **用例**：`equipment.spec.ts` 新增 1 项「列表三列取合同上限时 1024～1280 宽不横向滚动，表格只在面板内滚动」（含短值不滚的对照），`design-system.spec.ts` 详情用例扩到 720～1152 五档并补表宽不超面板、按钮完整可见、三枚按钮同顶缘等宽的断言，报修页用例加 1024 档并补器械条与表单同宽断言。运行：`equipment.spec.ts` 21 项通过（order 修正前一次、修正后复跑一次，均 21 项）；`design-system.spec.ts -g 器械` 11 项中 1 项失败即上述动作栏缺陷（两次过滤运行用于定位该缺陷），修正后用等价断言脚本逐项复现该用例五档 27 项断言全部通过；全量浏览器测试在本单元全部提交后统一运行，75 项通过。
- **其他检查**：`tests/api` 111 项通过（本轮不改 Python）；Vitest 全量 253 项（26 文件）通过；`npm run build` 通过；功能清单逐格对照相对 dev 只有器械各行第 7、9 列不同。

### [2026-12-07] 器械 Web 路由替身与前端单元验证（EQ-01～07 Web 线）

- **环境**：Windows 11 独立工作树（分支 `feat/web-equipment`，基于 `1cbd49b`）；后端替身测试与前端 Vitest、生产构建本机运行；浏览器用例初稿只写未跑，后经三轮修正全量通过（见同日「器械浏览器用例三轮运行与修正」条目）。
- **API 替身**：`tests/api/test_equipment.py` 59 项，覆盖四角色权限矩阵（查询与报修对全部已登录角色、其余动作仅管理员）、关键词与状态筛选、分页与非法参数回落、404 / 403 / 409 / 422 映射、状态门禁（非可用不能报修、已报废不能报废、有未完成维修不能报废）、维修历史分页与完成维修幂等；`tests/api` 合计 111 项通过。
- **前端单元**：新增 7 个文件 79 项，覆盖 API 适配与形状守卫、按码点长度校验、列表页筛选与越界、详情页动作栏与维修记录、建档 / 修改 / 报修页全流程、迟到结果守卫（换路由参数、重置、卸载后，在途请求迟到的成功只让缓存失效再丢弃、迟到的失败不提示）、结果未知按自然键核对（含当页找不到回退第 1 页的「暂时无法核对」附注）、离开确认；合计 247 项 26 文件通过，`npm run build` 通过。
- **发现与修正**：报修页模板一度把状态说明块放在结果面板之前，核对生效后器械已转为维修中，结果面板被空态抢占；修正为结果面板优先渲染。挂载工厂的双参数签名与用例的单 options 调用不匹配，导致 vue-router 报「No match」、11 项失败；统一为单 options 参数（url 放在 options 里）。结果未知的自动核对沿用建档页先例：仅 5xx 与 `action=verify` 自动核对，网络异常与形状不对的 2xx 只停待核实面板，不自动重发。
- **遗留**：浏览器用例 27 条（`equipment.spec.ts` 20 项与 `design-system.spec.ts` 追加 7 项）经三轮修正后全部通过（见同日「器械浏览器用例三轮运行与修正」条目）；真实联调待执行。

### [2026-12-07] 器械页面视觉评审修正的验证

- **环境**：工作树 `feat/web-equipment`（本轮基线 `5f99a2f`）；Vitest 与生产构建串行运行，浏览器用例带过滤器经本机浏览器测试脚本（Edge 通道，`--workers=1`）运行（本轮例外允许，全量在本单元全部提交后统一运行 75 项通过）。
- **Vitest**：253 项通过（26 文件；上轮 252，净增 1 项：详情页待核实态说明被 `aria-describedby` 引用且 `.action-note` 只有一条）。首跑前 `vue-tsc` 查出列表页 `hasTable` 判空处 `data.value` 可能为 `undefined` 的类型错误，改可选链后通过。
- **design-system 器械部分（11 项）**：三轮达到全过，前两轮共 3 条失败全部是用例的量测基线写错，不是产品缺陷：其一，1152 宽恢复两栏后 `dl.kv dd` 实测 126px（改动前的既有宽度，验收只要求「不窄于改动前」，160 的下限只适用 1024 折行区间），断言改为分宽度取基线；其二，1440 下三列取合同上限的超长文本被 `.cell-clip` 截断在 264px 内，表并不比面板宽，`scrollWidth > clientWidth` 的前提不成立，改为核对截断列宽 ≤ 264 与 `title` 里的完整值；其三，390 动作按钮实测 292px（视口减页面与面板内边距），300 的阈值是拍脑袋写的，改 280。第三轮 11 项全过（15.7s）。`equipment.spec.ts` 20 项首跑全过（22.0s）。
- **深浅截图**：本轮重拍的每张深色图与浅色图 MD5 不同、导航后 `page.evaluate` 读回 `data-theme` 为 `dark`，两项核对写进量测文件；旧一轮的深色图与浅色逐字节相同（未设主题的截图流程缺陷），依据它们写的深色结论本轮已用带断言的用例替代，不引用旧图。

### [2026-12-07] 器械 Web 线审计修正的验证（状态残留与用例修正）

- **背景**：代码审计对已提交的器械 Web 线给出应修 5 条、建议 7 条，决定采纳应修全部与建议 1～4、7；两处涉及测试本身正确性，值得记下发现方式。
- **审计发现的两处用例缺陷**：其一，修改资料 e2e 用例的模拟标志翻转写在 422 分支提前返回之后，是死代码——该用例一旦运行必然超时失败。这正是「翻转标志要放进触发那次请求的 route 回调里、`await route.fulfill(...)` 之后」规则的变体：翻转标志写在提前 `return` 之后才是死代码，写在 `return` 之前会执行，原用例的问题是写在了 422 分支提前 `return` 之后；因用例自述「只写不跑」而未暴露，说明只写不跑的用例更要静态自查控制流可达性。同文件完成维修、报废两处翻转写法核对无误。其二，前端测试说明声称报修页量了对比度而实际没有，属文档先于实现写成。
- **代码修正与用例**：修改资料页换器械重置补撤 404 标志（补「换器械重置」用例）；建档页 409 核对返回前比对当前输入框编号（补「改编号丢弃核对」用例，用 deferred 让核对在改编号之后才 resolve）；核对翻页前校验列表响应 `total` 为有限非负整数，否则停止翻页按核对失败处理（409 与结果未知两条路径各验一次不翻页）；报修页 409 改按 `errorType` 区分（`ConflictError` 按已登记、`InvalidState` 按拒绝），补两条用例——`InvalidState` 走拒绝路径时详情重取须返回可用状态，否则状态说明块会按设计替换表单、断言找不到错误提示条（本条用例首跑即踩中），另有 `errorType` 不在识别集合时消息文案兜底的用例。
- **验证**：每段提交前 Vitest 与生产构建串行运行并通过（247→252 项，26 文件）；`tests/api` 111 项通过；功能清单逐格对照无变化。浏览器用例仍已写、未运行（运行结果见同日「器械浏览器用例三轮运行与修正」条目）。

### [2026-12-07] 器械浏览器用例三轮运行与修正

- **环境**：本机浏览器测试脚本（Edge 通道，`--workers=1`）串行运行（本机起 Vite 开发服务器于 5173、Edge 单 worker），工作树 `feat/web-equipment`。第一遍跑在 `9bd4de1`，随后两遍跑在 `c1b73ae` 与 `5a358c0`。
- **第一遍（60 过 10 败，全部是用例问题）**：定位方法是把 Playwright 失败时附带的无障碍页面快照与用例意图对照，直接看页面实际渲染了什么，而不是猜选择器。10 条归并为五个根因：其一，用例 goto 写了不存在的 `/admin/equipment/:id` 路由（器械详情页对全部角色都在 `/equipment/:equipmentId`，管理员的 404 返回链接回器械管理），涉及 6 条；其二，`.detail-block .badge` 同时命中卡片头部与键值面板两枚徽标，strict mode 拒绝，2 条；其三，修改页资产编号是只读文本（`.field__value`）而非输入框，对 `readonly` 属性的断言对象不存在；其四，报修页对非可用器械按设计不渲染表单，mock 器械为维修中与「提交被 409 拒」的用例场景矛盾，须 mock 为可用、由服务端拒绝；其五，设计系统用例漏填前端必填的位置字段，422 分支不可达。
- **第二遍（67 过 3 败，次级用例问题）**：修正后用例走到更深断言，暴露三处：修改资料用例没把 422 拒绝的那次保存计入提交记录（两条相同提交体，断言只写了一条）；报废确认用例的 `getByText('维修记录')` 同时命中标题与报废说明句，改认 heading；维修中详情的徽章对比度把 `querySelector` 取到的第一枚徽标（卡片头部、画在深色栏上）对着浅色面板配对量，得对比度 1，改为限定键值面板内的徽标 `dl.kv .badge-warn` 对 `.sheet.detail`。
- **第三遍（70 过 0 败，1.4 分钟）**：收尾复核 `tests/api` 111 项通过、功能清单逐格复核仅 189～195 行第 7、9 列为预期变化。无产品缺陷；维修中徽章的两处配色各自合格，第二遍的失败纯属量测对象选错。
- **经验**：只写不跑的用例里，「路由是否存在」「选择器唯一性」「断言的元素在页面上是什么形态」三类错误静态自查很难发现，第一遍运行是性价比最高的用例审查。

### [2026-12-08] 会员资料修改页第十二轮审计修正的验证（PR #31，对应 CodeRabbit 第十二轮增量审计）
- **环境**：Windows 11，同一独立工作树（分支 `feat/frontend-member-edit`，在 `194cd77` 之上追加本轮修正）。Node 25.2.1、Vitest 4.1.12（jsdom）、Playwright（msedge channel，先起 `npm run dev -- --port 5173 --strictPort` 再全量串行，未遇到开发服务器中途退出）。
- **前端单元**：`npx vitest run`，20 个文件 298 项通过、3 项 `it.todo`（基线 294；`member-edit-page` 119 → 123）。新增 4 条，共用新助手：路由表补 `/`（首页）记录；`redirectHome` 在全局 `beforeEach` 用 deferred 扣住去 `/` 的导航（复现应用的首页改向发生在 `await restoreSession()` 之后的时序），release 时放行并把 `/` 改向到会员列表；`departHome` 直接 `router.push('/')`（测试路由表没有指向 `/` 的链接，rejection 自己吞掉）并在离开确认里选「放弃」——它不能把导航 promise 作为 async 函数的返回值（会被展平，等它就等于等改向闸放行，用例自己锁死自己），包在对象里返回。四条用例：改向后保存已返回、改向后的导航抛错（`crashNavigation` 让 `beforeResolve` reject）→ `router.onError` 凭 `redirectedFrom` 复位，页面留下、只读解除、保存按钮禁用（已保存不脏）、绿条换「没能返回详情页」措辞；同场景但导航以中止结束（`gateNavigation` 放行 false）→ `afterEach` 同样复位；保存还在途时放行改向 → 离开守卫不弹第二个确认框（`dialog` 不存在）、导航扣住期间输入只读、保存返回后页面留在原地等导航结束、中止后只读解除；放行成功 → 页面随改向后的导航卸载、路由落在会员列表。事实核验：修正前跑新用例，沿用用例失败原因是第二个确认框出现（证明改向后的导航重新触发离开守卫）；修正后若改向的 failure 会上报 `afterEach`（`to` 为原目标、直接命中 `isConfirmedDeparture`），`departing` 会被提前清掉、沿用分支失效、第二个确认框仍会出现——沿用用例通过说明改向本身确实不上报 `afterEach`（与 4.6.4 源码 `pushWithRedirect` 改向分支提前递归、跳过 `triggerAfterEach` 一致）。
- **变异核对**：本轮 2 个变异（临时改页面源码、跑 `member-edit-page` 后还原，最后整文件重跑全绿确认）：`isConfirmedDeparture` 去掉 `redirectedFrom` 比较（只比 `===`）后两条复位用例失败（输入仍只读），沿用用例通过——沿用分支在放行时已把 `departureTarget` 换成改向后的路由，`===` 即可认出，该用例的变异抓手是守卫分支而不是识别函数；去掉两个守卫的沿用分支后沿用用例失败（`dialog` 出现，第二个确认框）。「两个修正都不做」的等价组合在先写测试后改代码的红跑中验证：三条用例全部失败。
- **前端构建**：`npm run build`（`vue-tsc --noEmit` 加 `vite build`）通过（`to.redirectedFrom` 与 `departureTarget` 直接 `===` 比较无类型报错，不需要转 `unknown`）。
- **浏览器测试**：等 5173 监听后在 Git Bash 里运行 `PLAYWRIGHT_CHANNEL=msedge npm run test:e2e -- --workers=1`（PowerShell 的写法见 `frontend/README.md`：先 `$env:PLAYWRIGHT_CHANNEL = 'msedge'`，再 `npm run test:e2e -- --workers=1`），55 项通过（基线 55）；开发服务器由脚本结束时 taskkill（后台任务退出码 1 属预期）。本分支不改 e2e 用例。
- **发现与修正**：
  1. `departHome` 最初把导航 promise 直接作为 async 助手的返回值，`await departHome(h)` 实为等导航结束，而改向闸还没放行——四条新用例全部超时；改为返回 `{ going }` 对象后恢复。这是 jsdom 用例里少见的「await 的对象在等一个由用例后文放行的闸」死锁，后续再造同类助手时同样要避免让 async 助手直接返回会被挂起的 promise。


### [2026-12-08] 会员资料修改页第十一轮审计修正的验证（PR #31，对应 CodeRabbit 第十一轮增量审计）
- **环境**：Windows 11，同一独立工作树（分支 `feat/frontend-member-edit`，在 `181c11c` 之上追加本轮修正）。Node 25.2.1、Vitest 4.1.12（jsdom）、Playwright（msedge channel，先起 `npm run dev -- --port 5173 --strictPort` 再全量串行，未遇到开发服务器中途退出）。
- **前端单元**：`npx vitest run`，20 个文件 294 项通过、3 项 `it.todo`（基线 290；`member-edit-page` 115 → 119）。新增 4 条：重读在途时详情缓存又被 `setQueryData` 写进与读数对不上的档案（SAVED_B），读数（OTHER）不回填、进「未取回」（只读、保存禁用、黄条、不发第二次 PUT），「重新确认」重做重读（第二次期间没有别的写入）后回填读回值并恢复可编辑；已确认的离开对应的导航抛错——新助手 `crashNavigation` 让 `beforeResolve` 返回 reject 的 promise（相当于目标页代码块加载失败），RouterLink 吞掉 rejection，`router.onError` 复位后页面留下、只读解除、绿条换措辞，再改姓名保存自动回详情；同一路径先后两次确认离开且都未结束——新助手 `gateNavigations` 按调用次数给闸（第 n 次导航用第 n 个），放行较早那次（它以「被取代」失败上报）后表单仍只读、最新这次以中止结束才恢复，以及最新这次放行成功页面随导航卸载（该用例开头先读掉模块内存里遗留的「资料已保存」标记，结尾断言不新留标记）。改写 2 条：「PUT 在途竞争写入重读」的替身改为按「PUT 返回前后」给值——加了竞争守卫后，失效触发的本页重取（带 signal）若仍返回保存前的值，会构成一次与重读对不上的竞争写入，用例会误进「未取回」；真实环境里这次重取在 PUT 之后才发出、不会读到保存前的值，替身让 PUT 之后的带 signal 读取与重读一致，用例仍断言「返回后回填读回的值（不脏、可编辑）」。「重读抛网络错误」的替身由返回 `ApiError` 值改为 `Promise.reject(...)`——原用例实际走的是「响应体不是会员对象」分支，没走 catch，其余断言不动。
- **变异核对**：本轮 4 个变异（临时改页面源码、按用例名过滤跑 `member-edit-page` 后还原，最后整文件重跑全绿确认），全部被抓：`reloadLatest` 的 `competesWith` 守卫恒为 false，新用例在黄条断言失败（`.notice--warn` 不存在，页面直接回填并显示绿条）；`onError` 监听恒不复位，「导航抛错」用例在绿条措辞断言失败（仍是「资料已保存。」）；`afterEach` 的 to 一侧换回只比路径，「确认去列表两次」两条用例的只读断言失败（较早那次的上报误清了最新一次的 `departing`）；`reloadLatest` 的 catch 分支不调用 `reloadFailed`，「重读抛网络错误」用例在黄条断言失败（证明替身 reject 后确实走到 catch 分支）。
- **前端构建**：`npm run build`（`vue-tsc --noEmit` 加 `vite build`）通过。
- **浏览器测试**：等 5173 监听后在 Git Bash 里运行 `PLAYWRIGHT_CHANNEL=msedge npm run test:e2e -- --workers=1`（PowerShell 的写法见 `frontend/README.md`：先 `$env:PLAYWRIGHT_CHANNEL = 'msedge'`，再 `npm run test:e2e -- --workers=1`），55 项通过（基线 55，1.1 分钟）；开发服务器由脚本结束时 taskkill（后台任务退出码 1 属预期）。本分支不改 e2e 用例。
- **发现与修正**：
  1. `savedNotice` 的标记只存在模块内存里、不随用例清理：某条以「第二次保存成功回详情」收尾的既有用例会留下标记，「两次确认离开、最新放行成功」用例开头先 `takeMemberSaved('1043')` 读掉遗留，让结尾的断言只看本用例。


### [2026-12-07] 随课次取消幂等分支锁定读回读的验证
- **单元**：`pytest tests/unit/test_booking_service.py` 85 项通过（新增 3 项）。`test_cancel_for_session_replays_with_locking_read` 用 `get` 替身返回过时的 `reserved`（模拟旧快照），断言幂等分支返回 `cancelled` 且课包占用不变；另两条调用顺序断言用包装方法记录调用序列，钉住 `book` 与 `cancel` 的请求编号锁定复核恰好调用一次、排在全部业务行锁与业务检查之后、`reserve_one` / `release_one` 写入之前（合同 12.4.2 的锁序）。收尾提交上契约 12 项 + 9 项、`tests/api` 52 项、`test_menu_operations` 17 项通过。
- **变异核对**（本地，临时改跑完还原）：① 幂等分支换回普通读 `repo.get` → 锁定读用例失败在 `AssertionError: assert 'reserved' == 'cancelled'`；② 把 `book` / `cancel` 的请求编号锁定复核挪到取齐业务锁之后、业务检查之前 → 两条顺序用例分别失败在 `AssertionError: assert 3 > 7` 与 `assert 4 > 5`（复核先于业务检查命中）。以上失败都落在被守护的路径上，守护有效。
- **MySQL（labs）**：提交 `136b347` 上运行预约与取消课次两个集成文件子集，27 项全部通过（耗时 33 分 15 秒，无失败无跳过）；服务器报告文件名 `<时间戳>-<审计标签>-subset.log`，标签为运行时指定的名称。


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
- **并入 dev 与销售分支之后的 MySQL 全量**（2026-12-09，专用测试环境、真实 MySQL）：对合并提交 `e72c570`（先并入 dev `21db7a5` 得到 `763fd5d`，再并入销售分支 `e013a51`）以 `mysql` 模式运行全部集成用例：249 项中 248 项通过、1 项失败，用时 817.89 秒，服务器报告文件名 `20261208-122833-booking-pre-e72c570.log`；唯一失败是已知基线 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`（周期任务回调占位）。本单元的两个集成文件 `test_bookings.py` 18 项与 `test_course_cancellation.py` 9 项全部通过，销售分支的 `test_sales.py` 16 项与 `test_gift_rules.py` 16 项也全部通过。同一提交上本地 `python -B -X utf8 -m src.cmd.test unit` 1814 项通过、249 项 MySQL 用例未选中；标准库契约入口 9 项、`python -m pytest tests/contracts tests/api -q` 105 项通过。


### [2026-12-07] 排课、按请求编号核实与结束课次验证（COURSE-02、COURSE-10）
- **环境**：Windows 11，独立工作树（分支 `feat/course-sessions`，基于 dev `3402b40`）；解释器用主检出虚拟环境。MySQL 用例在 labs 推送测试通道执行。
- **准备**：Service 单测用类级替身仓储按模块替换构造符号，替身记录锁调用次序（`events == ["lock", "now"]` 断言全部业务锁取得后才生成当前时刻）；`payload_hash` 用测试内独立复算的规范载荷 SHA-256 与服务输出比对。Logic 单测仿 `test_member_logic.py`：伪装 1062 唯一冲突与 1213 死锁异常验证双事务回放、同编号重试一次与提交未知上报（`OutcomeUnknownError` 带 `request_id` 与 `record_id`）；排课与结束课次的 `log_failure` 保留已提交结果、业务错误不记日志各有用例。CLI 测试 `monkeypatch` 内置 `input`：排课每个输入位各来一次 `q` 断言 Logic 未被调用、排课打印请求编号且是标准 UUID、结束课次确认前先展示当前课次（「可用名额」出现两次）、拒绝确认不调 Logic；菜单可见性按标签集合断言（管理员三项、教练仅结束课次、会员与前台零项），避开管理员与教练菜单键位撞号。集成用例种子含第二管理员账号，教练统一用 20 号使教练身份权限成立；过去时刻用例动态取当前时刻前 25～26 小时防固定日期时间腐化。
- **单元**（以下数字在提交 `7236817` 上计得）：`python -m unittest tests.unit.test_course_session_service tests.unit.test_course_session_logic` 51 项通过；`pytest tests/unit/test_course_session_cli.py tests/unit/test_course_catalog_cli.py tests/unit/test_menu_operations.py` 53 项；`tests/contracts` 12 项；`tests/api` 52 项；收尾全量 unit 1109 项通过、134 项按入口 deselect。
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
- **占用计数复用既有共享锁方法（提交 ca7f49e）**：复核后 `count_open_for_session` 恢复原共享锁当前读版本（`with_for_update(read=True)`）——该方法本为签到消课流程重算余量而设，同课次并发签到在计数阶段靠共享锁并行；结束课次幂等分支只需要读到最新已提交版本，且事务已持有课次行锁，不新增等待与死锁路径。恢复后单元（排课 51 项 + 签到 66 项）与契约 12 项通过。恢复后的整文件复跑第一次出现 `test_concurrent_create_session_disjoint_resources_both_succeed` 失败（`['ok', 'error']`）：该用例靠 1213 死锁由 Logic 重试一次，输家重试后再撞即异常外溢，属概率性抖动，与本提交无关（该方法不在排课路径上；此前排他锁版本同用例的整文件运行也没出现过）。同一用例单独复跑通过，整文件复跑 14 条全过（约 85 秒）。
- **跨资源排课用例的重试节拍（提交 6831402）**：上面那次抖动的窗口在用例自身——屏障让双方都持有很宽的间隙锁后互挡，败者回滚立刻重试时，胜者可能还停在二级索引的插入阶段（已插聚簇行与教练索引项、未插场地索引项），败者重试的锁定读又在相邻间隙加锁，双方再次互挡，第二次 1213 就没有重试机会了。修法是给重试加节拍：两个线程的工作函数都包 `try/finally` 置同一个 `threading.Event`，会话工厂包一层按线程计数（`threading.local`），同线程第二次及以后取会话前 `event.wait(timeout=60)`，超时抛 `AssertionError("另一线程未在限时内结束")`；重试因此不再与对方的事务重叠，断言保持 `["ok", "ok"]`、重试次数不变。验证：`-k disjoint_resources` 在专用测试环境连续 3 次运行全部通过（第一次约 90 秒、第二次约 79 秒、第三次约 76 秒，服务器报告文件名 `<时间戳>-<审计标签>-subset.log`，标签为运行时指定的名称）；变异核对把 `_create_session_once` 的重试初值临时改为 `False`（不重试）再跑同一子集，以 `AssertionError: assert ['ok', 'error'] == ['ok', 'ok']` 失败（败者首次尝试即抛 `StorageError("排课失败")`），证明用例守护的是重试路径；还原后回到正式提交。结束课次幂等单元用例的占用数断言改用非零替身值 2，钉住占用数取自计数方法（补充审计建议）。
- **发现与修正**：
  1. labs 第 1 轮失败定位到测试自身：`test_create_session_rejects_when_time_gap_differs_from_course` 用 60 分 1 秒（非整分钟差）构造输入，被输入预校验「起止时间差必须是整分钟且等于模板时长」拦截，用例却断言锁内复核消息「起止时间差必须等于模板时长」——两条真实校验消息不同、路径不同，单元测试只覆盖了锁内复核路径所以本机全绿。修正为两条断言各测一条路径（非整分钟差 → 输入校验；90 分钟整分钟差 → 锁内复核）。
  2. 排课幂等回放的 Logic 单测初版用 `instances[0]` 断言目录仓储未被实例化，回放路径确实不实例化任何仓储，改为断言 `instances == []`。
  3. 管理员菜单键 9 是课程模板详情、教练菜单键 9 是结束课次，键位排他断言在跨角色参数化下不成立，菜单断言改为按标签集合。
  4. 已知基线 `test_mysql_cli_reaches_login_and_exits`（周期任务回调占位）不在本子集，不受影响。


### [2026-12-07] 健身房卡与私教课包仓储 MySQL 集成用例（卡销售与权益衔接）
- **环境**：labs 推送测试通道（真实 MySQL 8.4），推送临时引用后 `bash /tmp/gym-audit-run.sh <SHA> <label> mysql '-k "gym_card_repo or lesson_package_repo"'`，服务端 flock 串行；fixture 为 function 级、每用例重建库。本机无 MySQL，集成用例只经 labs 执行。
- **用例设计**：健身卡 13 条——三种创建的根表加子表原子写入与 CHECK 拒绝（日期跨度不匹配、次卡带赠送来源）、同一购买来源只开一张卡（唯一键）、六表连接装配聚合与左闭右开日期边界、根表先于子表的锁定顺序、会员期限卡集并发接续（两个事务锁定同一套卡后计算接续日期，结果不重叠）、最大失效日忽略作废卡、次卡并发扣次恰好用尽不超卖、余额为 0 被条件更新拒绝、列表筛选与稳定分页、资格 UNION（到期日当天、余额 0、作废卡的取舍）、作废与重复作废；课包 8 条——快照列与生成列一致、日期与余额 CHECK、购买来源唯一、筛选（含生成列谓词与分页）、并发预约最后一节恰一个事务胜出、余额不足不改行返回当前记录、作废。
- **失败轮次与修复**：第一轮 4 failed 17 passed——① `lock_member_duration_cards_affecting_start` 的选择列未带表别名前缀，JOIN 下 `member_id`、`kind` 两表同名报 1052 列名歧义：仓储真实缺陷，照设计 SQL 原文补 `d.` 前缀（单表查询复用的列清单常量不受影响）；②③ 最大失效日与资格用例的销售项目与产品配对错位，违反复合外键 `fk_gym_cards_purchase_origin`（1452）：种子按「销售项目 → 产品」映射表改正；④ 课包筛选用例两条课包未传失效日、落到默认日期，`valid_on` 断言总数翻倍：补各自的 `valid_until`。第二轮只剩并发接续用例失败：第一轮它死在更早的 1052 没走到 INSERT，修好歧义后才暴露 503 配 product 8 的同类 1452，线程函数改为接收与映射一致的配对参数。
- **结果**：第三轮 21 条全部通过（131.17 秒，专用测试环境、真实 MySQL）。
- **经验**：MySQL 集成用例的种子先立一张「销售项目 → 产品」映射表常量，所有用例参数从映射推导——复合外键（销售项目、会员、产品三元）最容易配错；修好一处错误后再跑可能暴露下一层错误，失败清单只显示第一处，不要假设一次修复覆盖全部；多表 JOIN 的锁定查询选择列必须带表别名前缀，单表复用的列清单常量不能直接搬进 JOIN。另：ssh 触发命令的 pytest 选项是带空格的表达式，嵌套引号写错会把表达式拆成多个词（pytest 把 `or` 当测试路径，报 file not found、collected 0 items），照已验证可行的写法原样复用，不要新造引号组合。

### [2026-12-07] 赠卡快照交错并发用例与变异核对（GIFT-01～03）
- **背景**：锁后读口径的审计指出（三条应修）`replace_gift_rule` 与 `set_gift_rule_active` 锁后仍用锁前快照判断与组装视图。新增三条 MySQL 并发用例守护修正：`test_replace_after_concurrent_deactivate_inherits_disabled`（并发停用先提交，替换的新版本必须为停用）、`test_deactivate_after_concurrent_activate_writes_disabled`（规则原停用，并发启用先提交，之后的停用必须照常写入且最终数据库为停用）、`test_activate_after_concurrent_deactivate_writes_enabled`（规则原启用，并发停用先提交，之后的启用必须照常写入且最终数据库为启用）。单元侧补 5 条替身用例（幂等双向交错、写入方向断言、启用检查奖励产品编号取锁定行）。
- **窗口缺陷与修正**：第一版窗口只在「后到线程锁前普通读之后等先到者提交」处单向等待，先到线程不等宣布、可能抢先提交；变异 1（新版本继承改回锁前快照行）在专用测试环境用例通过（1 passed），证明用例没测到交错。改成双向握手：后到线程首次普通读（快照建立）后 set `snapshot_ready`，先到线程等 `snapshot_ready` 再执行写入，提交后 set `release` 放行后到者取锁。
- **取锁顺序**：替换/启停事务按课包产品 → 全部规则行 →（启用时）奖励产品根/子表锁；停用事务同一顺序，交错在课包产品行锁，锁序一致不死锁。两线程用不同管理员账号（ADMIN=1、OTHER_ADMIN=2），身份锁不排队。
- **变异核对**（每条一次最窄子集，临时提交推专用测试环境、跑完回正式提交）：三条全部失败在守护断言上，核对成立。① 替换的新版本继承改回锁前快照行——`test_replace_after_concurrent_deactivate_inherits_disabled` 失败，`assert replaced.is_active is False` 实际 True（新版本被快照启用状态复活）；② 停用幂等判断改回快照行——`test_deactivate_after_concurrent_activate_writes_disabled` 失败，最终数据库 `assert bool(is_active) is False` 实际 True（该停用被快照判成幂等空操作，未写入）；③ 启用幂等判断改回快照行——`test_activate_after_concurrent_deactivate_writes_enabled` 失败，最终数据库 `assert bool(is_active) is True` 实际 False（该启用被快照判成幂等空操作，未写入）。核对本后 `git reset --hard` 回正式提交，工作树干净。
- **结果**：窗口修正后对修正后的代码运行 `tests/integration/test_gift_rules.py` 整文件，**15 项全部通过**（1056.86 秒）；服务器报告文件名 `<时间戳>-<审计标签>-subset.log`，标签为运行时指定的名称。


### [2026-12-07] 赠卡并发用例换操作者与固定窗口，三条变异核对
- **背景**：服务层写入口的身份复核先 `SELECT … FOR UPDATE` 锁操作者自己的账号行并持有到事务结束。原三条并发用例（替换与启停、停赠与启用、停赠与启用-初始停用）两个线程都用 ADMIN(1)，第二个事务在账号行锁上排队到第一个提交，被测的竞争面走不到，用例空转通过。
- **改动**：三条用例各把启用侧线程换成 OTHER_ADMIN(2)（fixture 已有）。`test_replace_and_toggle_concurrency_max_one_active` 与 `test_gift_disable_vs_activate_concurrency` 另加固定窗口：monkeypatch `LessonPackageGiftRuleRepository.get`，用 `threading.local` 只在该线程首次普通读之后、取得任何业务行锁之前等对方事务提交（Event，60 秒超时），照 `test_gift_disable_without_reference_rejects_reference_added_before_lock` 的窗口注入先例；前一条断言替换用锁定读继承启用事务提交后的状态（新版本启用、原版本停用、恰一行启用），后一条断言启用被锁内复核出的 `InvalidState("奖励产品未启用赠送资格")` 拒绝且不变量成立。`test_gift_disable_vs_activate_from_disabled_concurrent` 不加窗口（停赠事务的规则锁定读在空结果上留间隙锁，自然挡住启用事务的规则行更新直到停赠提交，构成间隙锁与卡产品行锁的交错面），保留 1213 StorageError 允许结局。
- **取锁顺序核对**（换操作者后两事务不在身份锁上排队）：替换事务（账号 1）按课包 3 行锁 → 该触发产品全部规则行锁 → 奖励卡产品根/子表锁；启用事务（账号 2）同一顺序，交错发生在课包 3 行锁上，锁序一致不死锁。停赠事务（账号 1）按规则表 `lock_active_for_reward` 锁定读（空结果留间隙锁）→ 卡 7 根/子表锁；启用事务（账号 2）按课包 3 → 规则行锁 → 卡 7 根/子表锁，交错发生在规则表与卡产品之间。
- **变异核对**（每条一次最窄子集，临时提交用 `git commit-tree` 不动分支）：① 去掉 `replace_gift_rule` 事务内「先停用原版本再插入新版本」的 UPDATE——用例失败，`E  ConflictError: 赠卡规则版本冲突，请刷新后重试`（生成列唯一约束 1062 的兜底路径）；② 去掉 `set_gift_rule_active` 启用路径「奖励产品未启用赠送资格」复核——用例失败，`E  Failed: DID NOT RAISE <class 'src.errors.business.InvalidState'>`；③ 去掉停用侧无引用路径 `lock_active_for_reward` 复核、有引用路径 `referenced` 拒绝与启用侧赠送资格复核（变异单独留下任一处都会靠另一处守住不变量，三处一起失效才让不变量失去保证方）——用例失败，`E  assert 1 == 0`（不变量断言「产品停赠时启用规则数须为零」）。核对本后 `git status` 干净、生产文件无 diff。
- **结果**：`-k "concurrency or from_disabled"` 子集 7 项通过（含目标 3 条；另 4 条为 auth 并发共享用例，`concurrency` 一并命中），50.95 秒。


### [2026-12-07] 赠送停用无引用复核的交错回归与已知死锁代价
- **背景**：审计发现赠送停用的无引用路径不锁规则表，「普通查询返回空之后、写入之前有并发事务启用引用规则」的交错会让产品停赠且规则仍启用。修正后无引用路径在锁根表前先做 `lock_active_for_reward` 锁定读复核。
- **确定性交错用例**：`test_gift_disable_without_reference_rejects_reference_added_before_lock`——用 `monkeypatch` 包装模块级 `_find_active_reference_triggers`：原函数返回空之后，起另一个线程用另一个管理员账号把规则启用并提交，然后把空列表交回停用事务。断言停用抛 `InvalidState`、产品仍可赠送、规则为启用。修正前这条必然失败（停用成功），是回归价值所在；两个账号是为了避开身份复核锁串行化。
- **并发用例**：`test_gift_disable_vs_activate_from_disabled_concurrent`——规则初始停用，Barrier 同步并发停赠与启用。允许结局：一方成功另一方 `InvalidState`；或一方死锁失败（`StorageError`，`__cause__` 是 `OperationalError` 且 `orig.args[0] == 1213`）另一方成功。不变量：不允许「产品停赠且规则启用」。无引用路径的锁定读在空结果集上留间隙锁，与先持根表锁的事务有死锁面，1213 按全局决定不重试、转 `StorageError`——这是接受已知代价换取不变量无窗口，不是用例不稳定；若 labs 上出现允许集合之外的结局，停下来报告，不靠调等待时间硬过。
- **其余补充**：启停与替换的锁内行判断各补替身用例（`get` 与 `lock_versions_for_trigger` 返回不同 `is_active`，断言以锁内行为准）；在生成列唯一用例里补「非最新版本替换被拒」与「重复停用幂等且 `updated_at` 不变」两段断言。


### [2026-12-07] 赠卡规则 MySQL 集成用例（GIFT-01/02/03、CARD-07 衔接）
- **环境**：labs（Debian VM 上的真实 MySQL 8.4）推送测试通道，`bash /tmp/gym-audit-run.sh <SHA> <label> mysql '-k gift_rules'`，串行运行；本机无 MySQL，集成用例只经 labs 执行。
- **用例设计**：`tests/integration/test_gift_rules.py` 共 10 条——约束四条（生成列唯一 `uq_gift_rule_active_trigger`、版本唯一 `uq_gift_rule_trigger_version`、奖励外键只允许期限卡、CHECK `ck_gift_rule_immediate_quantity`）、SQL 正确性两条（端到端创建回读全部列含生成列、替换后原版本条款原样且 `gift_grants` / `gym_cards` 不变）、筛选分页一条、并发三条（并发创建恰一个胜出、替换与启停并发后同触发产品至多一条启用行、停赠资格与启用规则并发不出现「产品已停赠但规则仍启用」）。fixture 插入账号与三个卡产品、两个课包产品后返回装配好的 `ProductLogic`。
- **五轮迭代与修复**：第一轮 9 条 NameError——用例函数体直接引用 fixture 名，fixture 只能作函数参数传入，签名补 `initialized_mysql_database`；第二轮 2 条——(a) 断言 `replaced.is_active is True` 与「新版本继承原版本启用状态」的定案不符（先停用再替换应得停用的新版本），改断言并补「启用状态下替换」的正路径用例，(b) MySQL 8 的 CHECK 违反报 3819、pymysql 归类为 `OperationalError` 而非 `IntegrityError`，改 `pytest.raises((IntegrityError, OperationalError))`（唯一键 1062 与外键 1452 仍是 `IntegrityError`，不改）；第三轮 1 条——并发用例里 `activate_rule` 线程可能撞 `InvalidState("奖励产品未启用赠送资格")`（停赠先提交时启用规则被正确拒绝），线程函数的 except 补 `InvalidState`；第五轮 10 条全过（48.47 秒 → 51.70 秒）。
- **结果**：`-k gift_rules` 选中 10 项全部通过（服务器报告文件名 `<时间戳>-<审计标签>-subset.log`，标签为运行时指定的名称）；服务端日志里的「操作日志记录失败（gift_rule.create，RuntimeError）」是 labs 环境的日志写入差异，`log_success` 设计上吞异常，不影响业务断言。
- **经验**：写 MySQL 集成用例时先核对异常类型映射（CHECK 与唯一键/外键在 pymysql 里分属不同异常类），并发用例要把业务上所有合法的拒绝异常都列入捕获；fixture 依赖全部走参数，函数体内不引用 fixture 名。


### [2026-12-07] 产品基线 PR #54 第一轮自动审计八条修正的验证（CARD-05/06/07、PKG-02/03）
- **环境**：Windows 11，独立工作树（分支 `feat/product-base`），修正提交 `05f152d`；本机没有 MySQL，MySQL 集成用例在专用测试环境（labs）上运行。
- **单元**：`python -B -X utf8 -m src.cmd.test unit` 1300 项通过、155 项排除（MySQL 标记），较修正前的 1288 项多 12 项：用例层 3（提交结果未知时七个写入口带产品编号、只读入口不带）、卡产品服务 4（列表混排、两种条款并存、缺少子表、次卡产品启停用锁定读）、卡产品仓储 5（修改、赠送启停、销售启停的回读含 `FOR UPDATE`，`lock` 的子表校验，`get` 不加锁，`lock` 时子表缺失抛 `StorageError`）。`pytest tests/contracts` 12 项通过、`unittest` 9 项通过；`pytest tests/api` 52 项通过（本分支不改 `src/web`）。
- **变异核对**：把用例层换回修正前的版本，2 条新用例失败；还原后通过。
- **MySQL 集成**：`tests/integration/test_product_repos.py` 由 9 项增至 16 项，新增 7 项——五个写入口在快照过期后的回读读到当前值（`card_sale`、`card_gift`、`card_terms`、`package_sale`、`package_terms`），`lock` 读到快照之后才创建的期限卡与次卡。新增 7 项没有单独运行，随之后两次全套一起通过：`7e6b332`（报告 `20261207-152209-product-r2-7e6b332.log`）与 `e31b6da`（报告 `20261207-173207-product-r3-e31b6da.log`）都是 1455 项中 1454 项通过、1 项已知基线失败，没有跳过项，16 项都在通过项里。


### [2026-12-07] 产品仓储与服务审计修正验证（CARD-01/05/06/07、PKG-01/02/03/07）
- **环境**：Windows 11，独立工作树（分支 `feat/product-base`，基线 `01e18e9` 为 dev `e1e38a0` 加 PR #33、#36，本次修正至 `98686eb`）；解释器为主检出的项目虚拟环境；单元本机运行，MySQL 集成在专用测试环境（labs）运行。
- **单元**：`python -m src.cmd.test unit` 1041 项通过，较基线 1025 新增 16 项：`test_product_logic.py` 14 项——7 个写入口提交后恰好一条 INFO 成功日志且启停各断言两个方向、成功日志断言先提交后记录、4 个只读入口不记日志、业务异常不记日志、SQLAlchemyError 转 `StorageError`、`log_event` 抛异常仍返回结果且 `report_log_failure` 上报一次；卡服务补销售启停非管理员拒绝用例 1 项；卡仓储补两种条款子表并存的 `StorageError` 用例 1 项。两个服务测试文件另补「失败后未写入」断言与先锁后写顺序断言（锁后失败断 `["lock"]`、锁前失败断 `[]`），不新增用例数。`tests/contracts` 9 项通过。
- **变异核对**：① 注释卡产品服务 update 与赠送启停两处 `lock` 调用 → 6 项失败；② 把 update 的 kind 校验挪到 `update_visit_terms` 之后 → 4 项失败；③ 删除替身 `lock` 的调用记录 → 1 项失败。三组均确认有用例抓住后 `git checkout --` 还原。
- **MySQL 集成**：新增 `tests/integration/test_product_repos.py` 9 项：创建回读（DECIMAL 精度、TINYINT 归一 bool、DATETIME(6) 按 UTC 补时区、根子表同事务）、`valid_days=0` 违反 CHECK 时根子表一起回滚、关键词 `%` `_` `\` 字面量匹配（漏转义时 `50%` 会多命中 `50xy` 的用例）与同 WHERE 手工 COUNT 对照、跨页 `name ASC, id ASC` 稳定与越界空页、课包关键词与停售过滤、四组行锁阻塞（根表、期限子表、次卡子表、课包各一对：A 持锁期间 B 的 `FOR UPDATE` 1 秒内未完成，释放后 B 拿到同一行）、直接删子表行后 `get` 抛 `StorageError`。行锁用 `before_cursor_execute` 监听按线程 ident 过滤第二连接的锁定读语句，避免与第一连接的语句混淆。
- **专用测试环境**：提交 `9d0da8b` 首轮按 `-k product` 运行 7 过 2 败，两个失败均为测试写法问题：MySQL 3819（CHECK 违反）在 PyMySQL 驱动下包装为 `OperationalError` 而非 `IntegrityError`（两者同为 `SQLAlchemyError` 子类，服务层转 `StorageError` 不受影响）；关键词 `50_` 的期望值写错——预置名 "B Beta 50%_\" 中 `50` 后面是 `%`，字面量 `50_` 正确结果就是零命中，漏转义时它作为模式反而会命中两条。修正提交 `98686eb` 重跑 `bash /tmp/gym-audit-run.sh 98686eb product-fix-2 mysql '-k product'`：**9 项全部通过**（56.92 秒，报告落盘服务器报告目录）。已知基线 `test_mysql_cli_reaches_login_and_exits` 不在本子集，不受影响。
- **全套复核**：接管修正收尾时（提交 `dda9ca0`）两次以 `all` 模式运行全套，除已知基线外各有 4 条 `test_lock_blocks_second_connection_until_first_commits` 失败（1145 通过）；单独重跑 `-k lock_blocks` 子集仍有 1 条失败（`[root-root-duration]`）。定位为测试连接池的会话级设置泄漏：并发用例设在池连接上的 `innodb_lock_wait_timeout = 1` 随连接归还留在池里，之后取到这条连接的行锁用例只等 1 秒就以 1205 结束（见「测试连接池的会话级设置泄漏修复与验证」条目，PR #43 修复），不是产品仓储的缺陷。合入 dev `df0d61a` 后对最终提交 `6ef513a` 重跑全套：**1153 项中 1152 项通过、1 项失败**，失败项是已知基线 `test_mysql_cli_reaches_login_and_exits`，用时 738 秒，报告 `20261206-214212-product-base-5-6ef513a.log`；单元 1044 项通过，多出的 3 项来自 dev 的 #43。
- **教训**：子表存储模型（`DurationGymCardProduct` / `VisitGymCardProduct`）没有价格与时间列，集成断言要先对照真实模型选断言对象（首版把价格断言写在子表返回值上，实施时移到根记录与课包记录）；写库语句必须包 `transaction` 上下文，裸 `Session` close 会回滚。


### [2026-12-07] 页面网格列宽修正的浏览器用例与量测
- **现象**：会员列表取 93 个汉字的姓名（合同上限 100 个码点内）时，1024 / 1152 / 1280 / 1440 四档视口整页横向滚动（滚动宽都量到 2028），记分牌、筛选条、面板、分页条外宽都被抬到 1747.58；面板自身也被撑宽（`scrollWidth === clientWidth === 1746`，`overflow-x` 为 `hidden`），面板内滚动没有发生。短数据（默认夹具）下无此现象。数字复核：姓名格 14px、字体栈首选 Noto Sans SC（本机实际渲染的计算样式），93 个汉字的文本宽实测 1302px（每字 14px，1em 步进），姓名格含左右内边距 32px 共 1334px；表格布局宽 1745.58 中其余四列虽声明了固定 `width`，面板限宽后被压到各自最小内容宽合计约 411.58，与姓名格相加即得表格宽，整页滚动宽 2028 即表格右缘加面板边框。
- **用例**：`design-system.spec.ts` 末尾新增两条。用例 A（长姓名夹具，1024 / 1152 / 1280 三档循环）断言视口已切到目标宽度、整页 `scrollWidth === clientWidth`、面板 `scrollWidth > clientWidth` 且 `overflow-x` 计算值为 `auto`、记分牌 / 筛选条 / 分页条外宽等于 `.page` 内容盒宽度、表格右缘超出面板可见右缘；修正前运行该用例失败，失败数字为 1024 档整页滚动宽 2028 对视口 1024。用例 B（默认短数据夹具，1024 / 390 两档）断言记分牌、筛选条、面板、分页条外宽等于 `.page` 内容盒宽度且无页面级横向滚动，修正前后都通过。
- **中间取证（决定配套规则）**：只加列定义后四档视口整页不再横向滚动，但表格右缘 2026.58 超出面板可见右缘 992（1024 档），面板 `overflow-x` 仍是 `hidden`——内容被裁、无法滚动；据此加配套规则 `.table-block > .sheet { overflow-x: auto; }`，加后面板 `overflow-x` 为 `auto`。
- **运行**：过滤器运行 `design-system.spec.ts` 的页面网格两条用例：修正前 1 failed 1 passed（Playwright 退出码 1），修正后 2 passed（退出码 0）。Vitest 全量 168 项通过（19 个文件）。生产构建 `npm run build`（`vue-tsc --noEmit` + `vite build`）通过：第一次因用例里两处 `widthOf` 参数缺类型标注被 `vue-tsc` 拦下（TS7006 隐式 any），补上 `(selector: string): number | null` 后重跑通过。长数据四档、短数据三档、1024 深色与筛选条特写的量测文件在工作树 `tmp/` 下（不进仓库）。
- **说明**：改动是两条纯样式规则，组件脚本不变，未新增单元测试；本分支不含 Python 改动，未运行 pytest 与数据库测试。


### [2026-12-07] 共享样式修正（低调按钮底色、窄屏记分牌筛选标签）的取证与验证
- **环境**：Windows 11 独立工作树（分支 `fix/web-shared-styles`，基线 `4ee3e27`），Playwright 1.57 用 Edge 通道（`PLAYWRIGHT_CHANNEL=msedge`，本机未安装 Chromium）真实渲染；开发服务器固定 `--host 127.0.0.1` 起在临时端口，用完关闭。
- **取证写法**：`git stash` 暂存两行修正后对未修正页面量「修正前」，`git stash pop` 恢复后量「修正后」，两轮同一脚本、同一组场景（390 宽两个筛选条件、390 宽一个筛选条件、1440 宽带筛选的清除筛选按钮浅色与深色）。
- **低调按钮量测**：修正前按钮计算底色浅色 rgb(240, 240, 240)、深色 rgb(107, 107, 107)（深色下按钮文字 rgb(185, 188, 195) 对这个中灰底的对比度只有 2.8:1，不合格；对页面底色量则分别是 7.58:1 与 9.78:1，说明问题出在按钮自己的底色上）。修正后两个主题的按钮底色都是 `rgba(0, 0, 0, 0)`，文字对页面底色对比度不变：浅色 7.58:1、深色 9.78:1，均 ≥ 4.5:1。
- **窄屏记分牌量测**：390 宽两个筛选条件时「筛选」标签修正前 23.02×36px（折成两行）、`white-space: normal`、`flex-shrink: 1`，记分牌高 145.38px；修正后 24×18px、`nowrap`、`flex-shrink: 0`。一个筛选条件时修正前后都是 24×18px、记分牌高 111px——两个条件与一个条件的高度差约 34px 来自摘要本身折成两行，是内容决定的，不属于本修正，用例只断言标签不折行、不给记分牌加高度上限。
- **用例设计**：两条都追加在 `design-system.spec.ts`。用例 A（低调按钮）带一个筛选条件让「清除筛选」出现，断言两个主题下计算底色为 `rgba(0, 0, 0, 0)` 且文字对页面底色（`body`，筛选条与页面容器都没有自己的底色）≥ 4.5:1；`.btn` 基类有 0.12 秒颜色过渡，在 `page.emulateMedia({ reducedMotion: 'reduce' })` 下量测避免量到中途值。用例 B（窄屏记分牌）用长关键字加状态把摘要确实压成两行（断言摘要行高度 ≥ 36px，保证缺陷条件成立、用例有区分度），再断言标签 `white-space` 为 `nowrap`、`flex-shrink` 为 `0`、盒子 ≤ 20px 高且 ≥ 24px 宽、页面无横向滚动。
- **Vitest 不新增用例的原因**：两条都是纯 CSS 规则，组件脚本没有变化，jsdom 不做布局计算，单元层没有可断言的计算样式。
- **命令与结果**：`npm test` 168 项通过（19 个文件）；`npm run build`（含 `vue-tsc --noEmit`）通过；按文件过滤运行 `design-system.spec.ts` 两条新用例，2 passed（4.0 秒），Playwright 退出码 0。纯样式修正，功能清单无对应功能 ID，不改。


### [2026-12-07] 会员资料修改页第八轮审计修正的验证（PR #31，对应 CodeRabbit 第十轮增量审计）
- **环境**：Windows 11，同一独立工作树（分支 `feat/frontend-member-edit`，在已推送的合并提交 `9444a35` 之上追加本轮修正）。Node 25.2.1、Vitest 4.1.12（jsdom）、Playwright 1.56（msedge channel，先起 `npm run dev -- --port 5173 --strictPort` 再跑，未遇到开发服务器中途退出）。
- **前端单元**：`npx vitest run`，20 个文件 290 项通过、3 项 `it.todo`（基线 282；`member-edit-page` 107 → 115）。新增 9 条：详情查询首次返回缺 `name` 的 `{ id }` 按加载失败处理、重试后正常回填（意见 3）；保存中确认「放弃」去会员列表（`gateNavigation` 在 `beforeResolve` 扣住，可放行可中止，是 `holdNavigation` 的可中止变体）后 `PUT` 成功不再回详情、表单只读绿条「资料已保存。」、放行后随导航卸载；同一场景导航失败后绿条换措辞、恢复可编辑、再保存会回详情（意见 4）；同一场景 `PUT` 422 在导航结束前保持只读与行内错误、结束后恢复可编辑可改完再保存（意见 6）；已确认离开挂起时一次无关导航失败（不脏状态下由全局 `beforeEach` 中止，不经过本页守卫）不误清只读（变异 ④ 的抓手）；确认去列表后又点「返回详情」选「继续修改」，被取代的旧导航失败上报后表单恢复可编辑且草稿保留（任务书第 9 条）；`PUT` 在途详情缓存被 `setQueryData` 写入竞争值（后台刷新与按编号重读的 `getMember` 以是否带 `signal` 区分）且回详情被拦：重读期间只读、读回后回填读回值，再只改姓名保存时发出的联系方式是读回值（意见 5 主体）；重读抛网络错误与重读响应体不是会员对象两分支进「未取回」态，「重新确认」只再调 `getMember` 不发 `PUT`、成功后恢复（意见 5 失败分支）。删 1 条：`<dialog>` 替身模拟的焦点断言（意见 7，替身保留）；「回详情被拦」的恢复断言补不重读核对（`getMember` 仍只调载入一次）。
- **变异核对**：本轮 5 个变异（页面文件先备份、逐个改回旧逻辑后跑 `member-edit-page`、再从备份还原并全绿确认），全部被抓：去掉 `departing` 对 `router.push` 的拦截 3 项失败（已确认离开后回详情、其失败分支、无关导航失败里对 push 的期待落空）；`locked` 不并入 `departing` 5 项失败（已确认离开期间的只读断言全数落空）；留在页面且有竞争写入时改回直接 `fill(view)` 3 项失败（重读没发生、发出的联系方式回到旧值、失败分支不进未取回态）；`afterEach` 不比较路径直接复位 1 项失败（无关导航失败误清只读）——先试过只比较 `to.fullPath` 的弱化变异，既有用例抓不住（本页场景里 `from` 恰是守卫改向时目标所在），改成完全去掉比较后才由「无关导航失败」用例抓住；去掉 `queryFn` 的 `isMemberView` 校验 1 项失败（缺 `name` 响应让 `fill` 计算原值时抛错）。
- **前端构建**：`npm run build`（`vue-tsc --noEmit` 加 `vite build`）通过。
- **浏览器测试**：`PLAYWRIGHT_CHANNEL=msedge npm run test:e2e -- --workers=1`，52 项通过（基线 52）。离开确认用例补真实焦点断言：焦点在「返回详情」上按 Enter 打开对话框，「继续修改」`toBeFocused()`；点「继续修改」或 Esc 关闭后焦点回到「返回详情」。`ConfirmDialog.vue` 未改——真实浏览器（Edge）里 `showModal` 的初始焦点落在 DOM 中第一个可聚焦元素「继续修改」上，jsdom 替身与之一致。
- **发现与修正**：
  1. 意见 2 的计数考古：`git log -S` 定位 2026-11-30 条目的提交 `a49585b`，在临时工作树（`node_modules` 用目录联接指向当前工作树）跑 `npx vitest run tests/unit/member-edit-page.test.ts`，原始输出 `44 passed | 3 todo (47)`——「47 项」确把 3 条 `it.todo` 计入；rebase 后全量按 168 + 44 + 2 + 1 + 2 = 217 对齐（原始输出与推算互相印证），development-log 与本文件同日条目就地更正。


### [2026-12-07] 会员资料修改页第七轮审计修正的验证（PR #31，对应 CodeRabbit 第九轮增量审计）
- **环境**：Windows 11，同一独立工作树（分支 `feat/frontend-member-edit`，在合入 dev 的合并提交 `5846af6` 之上追加本轮修正）。Node 25.2.1、Vitest 4.1.12（jsdom）；本轮没有重跑浏览器测试（改动都在单元可达的路径上，5173 端口由其他工作占用）。
- **前端单元**：`npx vitest run`，20 个文件 282 项通过、3 项 `it.todo`（基线 280；`member-edit-page` 105 → 107）。新增 2 条（`vi.useFakeTimers({ toFake: ['Date'] })` 冻结 `Date.now` 后用 `vi.setSystemTime` 拨回 5 秒，再 `setQueryData` 写入第三方值——`dataUpdateCount` 在手动写入时同样加一，造出「时间变小、次数变大」的写入）：`PUT` 在途时系统时钟回拨、缓存随后被写入第三方值，成功后不覆盖只失效、照常回详情留标记（含详情键不被 `setQueryData` 写入的断言）；核实时系统时钟回拨、缓存随后被写入第三方值而核实读到提交前的值，自动再读一次取回第三方值后提示冲突（首次载入、核实读、自动再读各一次）。改写 2 条（第九轮审计意见 4）：「`PUT` 在途被写入竞争值」的后台刷新与同毫秒两条用例，在放行 `PUT` 前监视 `queryClient.setQueryData`，断言完成时没有以详情查询键调用过（防止「先写入再失效」的实现蒙混过关——刷新替身恒返回第三方值，错写提交值也会被随后的重取盖回，末值与失效断言都测不出），保留末值与失效断言。
- **变异核对**：本轮 2 个变异，各自改回旧逻辑后跑 `member-edit-page`（文件用 `git checkout --` 还原），全部被抓：`writtenSince` 换回「时间变大、或时间相同而次数变大」时恰为 2 条新用例失败（旧判定把时间变小、次数变大的写入当成「没被写过」——`PUT` 成功后直接覆盖缓存、核实不自动再读）；`syncCache` 改成无条件先写详情键再失效时 35 项失败，含意见 ④ 的两条目标用例（`setQueryData` 以详情键被调用）与同路径的其余缓存写入用例。
- **前端构建**：`npm run build`（`vue-tsc --noEmit` 加 `vite build`）通过。
- **发现与修正**：
  1. `frontend/tests/README.md` 的写法提示仍写「同一毫秒里的两次写入按次数分先后，等值时间不会误判先后」，与本轮的「任一变化」判定不冲突（该文件不在本轮改动范围，未修改）；造「时间变小」的写入不再依赖等值时间，用拨回时钟的 `setQueryData` 更直接。


### [2026-12-07] 会员资料修改页第六轮审计修正的验证（PR #31，对应 CodeRabbit 第八轮增量审计）
- **环境**：Windows 11，同一独立工作树（分支 `feat/frontend-member-edit`，在上一轮文档提交 `cf33416` 之上追加本轮修正）。Node 25.2.1、Vitest 4.1.12（jsdom）；本轮没有重跑浏览器测试（改动都在单元可达的路径上，5173 端口由其他工作占用）。
- **修正前的结果**：把 `MemberEditPage.vue` 换回 `cf33416` 的版本、保留新用例，跑 `npx vitest run tests/unit/member-edit-page.test.ts`，108 项里 2 项失败、103 项通过、3 项 `it.todo`，失败的都是新增的同毫秒用例（冻结 `Date.now` 后旧实现把同毫秒写入当成快照之前的值：核实读到不一致缓存时不自动再读；`PUT` 成功后直接把手里的值盖掉缓存）；换回修正后的源码重跑：105 项通过、3 项 `it.todo`。对照输出没有落盘，失败用例的清单以本条记录为准。
- **前端单元**：`npx vitest run`，20 个文件 280 项通过、3 项 `it.todo`（基线 278；`member-edit-page` 103 → 105）。新增 2 条（都用 `vi.useFakeTimers({ toFake: ['Date'] })` 冻结 `Date.now`，造出与快照同一毫秒的缓存写入——时间相同而写入次数变大，同样算「请求在途期间被写过」）：`PUT` 在途时后台刷新在同毫秒写入第三方值，`PUT` 成功后不覆盖只失效、照常回详情留标记；核实时后台刷新在同毫秒写入第三方值而核实读到提交前的值，自动再读一次取回第三方值后提示冲突。改写 1 条（第八轮审计意见 5）：自动再读一次取回提交值、读数在途期间缓存又被写入第三方值的用例，在放行第二次读数前监视 `queryClient.setQueryData`，断言详情键没有被写入（防止「先写入再失效」的实现蒙混过关），保留失效断言。
- **变异核对**：本轮 3 个变异，各自改回旧逻辑后跑 `member-edit-page` 与 `member-detail-page`（文件改回后 sha256 核对），全部被抓：核实比较回到只按写入时间（同毫秒不算竞争，同毫秒核实用例失败）；缓存写入判定回到只按时间（同毫秒直接覆盖，同毫秒 `PUT` 用例失败）；`syncCache` 先写入详情键再失效（24 项失败，含意见 5 的用例）。
- **前端构建**：`npm run build`（`vue-tsc --noEmit` 加 `vite build`）通过。
- **发现与修正**：
  1. 上一轮测试笔记里「用后台刷新造更新的快照前先等几毫秒，否则可能落在同一毫秒里比较相等」的写法提示随本轮修正作废：等值时间不再被当成「快照之前写的」，同一毫秒按写入次数分先后；造等值时间改用冻结 `Date.now`，已同步更新 `frontend/tests/README.md`。


### [2026-12-07] 记分牌加载态骨架条视觉评审修正验证
- **环境**：Windows 11，同一工作树（分支 `fix/scoreboard-skeleton`，在 `3f5f85b` 之上）；前端 Playwright 1.57 用 Edge 通道，测量用 5196 端口的临时开发服务器（不占 5173，用完即关并确认端口释放）。
- **实测取证（两主题）**：只读测量脚本（工作树 `tmp/`，不进仓库）在门闩扣住的加载态里用 `page.evaluate` 把主题设成 `dark` 再量测（`document.documentElement.dataset.theme` 读回为 `dark`），对 1440 / 1023 / 720 / 390 四档 × 浅色与深色：三档桌面与平板骨架条 160×16，390 档 96×16；深色几何与浅色一致，仅 `.board` 在深色下的 1px 边框带来 1px 以内的偏移（如 390 档骨架条 y 由 149 到 150）；加载态整条高 96 / 192 / 192 / 56px、完成态 103 / 195 / 195 / 66px（深色完成态 105 / 197 / 197 / 68px），四档两主题均无横向滚动。
- **对齐与对比度**：390 档两条骨架条修正前顶边 y 相差 4px（149 与 145），给「每页」格的内容行补 `align-self: center` 后两条都是 149（深色都是 150），整条高度仍 56，完成态整条 66 与页码格（y=149、高 26）等几何不变；1440 / 1023 / 720 档两条骨架条与所在格标签左缘对齐（相差 0）。骨架条底色从轨面悬停色换成轨面内线色后，实际渲染色 `rgba(255, 255, 255, .14)` 混合到记分牌底色（浅色 rgb(26, 27, 30)、深色 rgb(10, 11, 12)）上，按 WCAG 2.x 相对亮度公式算得对比度浅色 1.54:1、深色 1.43:1，高于换色前的 1.15:1 与 1.21:1，与同页列表区骨架条（1.44:1 与 1.31:1）同量级；加载状态另有「正在加载会员列表…」文字承担提示，这不是 WCAG 1.4.11 的合规失败，按可见性问题处理。
- **生效方式核对**：390 档骨架条在窄屏块只写 `width: 96px` 时读到的计算样式是 `flex-basis: 160px`、`flex-shrink: 1`、实际宽 96px——基础规则的 `flex: 0 1 160px` 没有被覆盖，宽度是行被格子压到 96px 之后靠收缩得到的；窄屏块改成 `flex: 0 0 96px; width: 96px` 后基准宽度与声明宽度一致，宽度不再依赖收缩。
- **用例与回归**：`design-system.spec.ts` 的骨架条用例宽度列表加 1023 档（1440 / 1023 / 720 / 390），并按档新增对齐断言：大于 719px 的档位两条骨架条各自与所在格标签左缘相差不超过 1px，手机档两条骨架条顶边 y 相差不超过 1px；`npx vitest run` 168 项通过（19 个文件，不改组件脚本，项数不变），`npm run build` 通过（样式提交 `2c82db7`）；Edge 通道全量浏览器用例在提交 `ddccd68` 上统一运行（`npm run test:e2e -- --workers=1`），46 项通过（0 失败，53.5 秒，日志保存在仓库之外的本机目录），含上述骨架条用例的四档对齐断言。


### [2026-12-07] 记分牌加载态骨架条宽度修正验证
- **环境**：Windows 11，独立工作树（分支 `fix/scoreboard-skeleton`，基于 `fix/scoreboard-tablet` 的 `8a7ad14`）；前端 Node 25.2.1、Playwright 1.57 用 Edge 通道，测量用 5193 端口的临时开发服务器（不占 5173）。
- **实测取证**：只读测量脚本（工作树 `tmp/`，不进仓库）门闩扣住列表应答，对 1440 / 1023 / 720 / 390 四档加载态量测：1440 / 1023 / 720 三档骨架条 160×16，390 档 96×16、两条并排同一行（会员格 96px、页码格 121px，含 1px 分隔线与间距）；每条骨架条都落在所在格内，四档 `scrollWidth === clientWidth` 无横向滚动，加载态整条高度 96 / 192 / 192 / 56px 与修复前一致，既有加载态高度用例的边界不受影响。本轮的深色截图无效：脚本把主题设置放在 `addInitScript` 里，初始化脚本运行时 `<html>` 还没有解析出来，主题没有设上，四张深色图与浅色逐字节相同；随后在同一分支上改为导航后用 `page.evaluate` 设置主题补拍两主题量测，深色几何与浅色一致，结果见上方视觉评审修正一节。
- **定位过程**：首版只给骨架条加 `flex: 0 1 160px`，桌面与平板三档正常、390 档骨架条仍为 0 宽。计算样式诊断显示骨架条的 `flex-basis` 已是 160px 但所在行宽 0：手机档记分牌条是按内容定宽的换行 flex，空骨架条的内在宽度是 0，`flex-basis` 不参与格子这层尺寸解析。用注入候选规则的对照实验证实窄屏块里追加 `flex-basis: 96px` 无效、`width: 96px` 有效，最终窄屏块用定宽。
- **用例与回归**：`design-system.spec.ts` 新增加载态骨架条宽度用例（宽下限 48 取实测最小值 96 的一半、高 15～17 按样式表 16px 加 ±1 渲染误差、格内边界、无横向滚动、数据到达后骨架条消失且总数显示 128）；`npx vitest run` 168 项通过（19 个文件，本单元不改组件源码，项数不变），`npm run build` 通过；Edge 通道 `npm run test:e2e -- --workers=1` 在提交 `e01c8fd` 上全量 46 项通过（0 失败，47.0 秒，日志保存在仓库之外的本机目录）。


### [2026-12-07] 共享记分牌条平板宽度修正验证
- **环境**：Windows 11，独立工作树（分支 `fix/scoreboard-tablet`，基于 dev `e1e38a0`）；前端 Node 25.2.1、Playwright 1.57 用 Edge 通道，测量用 5190 端口的临时开发服务器（不占 5173）。
- **实测取证**：只读测量脚本（工作树 `tmp/`，不进仓库）对 720 / 768 / 1023 / 1440 / 390 五档视口、浅色与深色各量一遍 `.board` 与三格包围盒：修正前 720～1023 区间整条被逐字换行撑到 369px；修正后 195px（深色 197px，多 1px 边框），第二行两格在 720 档各 336px、768 档 360px、1023 档 487.5px，页码行与总数行高度 34 / 45px 均为单行量级，三格左缘都在 16px 条纹列之后，各档无横向滚动；1440 档 103px 与 390 档 66px（单行 flex）与修正前一致，回归无漂移。
- **用例与回归**：`design-system.spec.ts` 新增一条 720 / 768 / 1023 宽核对（高度上限 200px、格宽下限 320px、两主题高度差 ≤ 2px 等断言取实测值加裕量），视觉评审后另新增一条加载态核对：门闩扣住列表应答，720 与 1023 档加载态与已加载态的整条高度差不超过 8px，390 档两态高度都不超过 72px（未被最小高度撑高）；`npx vitest run` 168 项通过（19 个文件，本单元不改 `src/`，项数不变），`npm run build` 通过；Edge 通道 `npm run test:e2e -- --workers=1` 在提交 c6a4a39 上全量 45 项通过（基线 44 项加新增 1 项），加载态实测 192px / 已加载 193.19px（相差 1.19px），390 档 56 / 64px 与改前一致，1440 档 96 / 101.19px 与桌面既有水平一致。


### [2026-12-07] 器械域第一轮审计修正验证（PR #39）
- **环境**：Windows 11 独立工作树（分支 `feat/equipment`，基线 `1cbd49b`），本机虚拟环境；本机无 MySQL，MySQL 集成用例在专用测试环境（labs，真实 MySQL）运行。
- **单元与契约**：基线 `python -B -X utf8 -m src.cmd.test unit` 1063 passed, 117 deselected；修正后 1070 passed, 118 deselected（新增：用例层 1213 重试 3 例与提交未知带编号 2 例、服务层状态筛选类型 1 例、CLI 提示转义 1 例；仓储替身的 update 用例改写为断言回读语句带 FOR UPDATE，计数不变）。`unittest discover -s tests/contracts -p test_backend_contracts.py` 前后均 9 OK；`pytest tests/contracts -q` 前后均 12 passed。
- **变异核对**（改回旧逻辑确认对应用例失败，再还原）：① `report_fault` 去掉重试 → 两个 1213 重试用例失败；② `create_equipment` / `report_fault` 不补 `record_id` → 两个提交未知用例失败；③ 状态筛选退回先判成员 → `EquipmentQuery(status=[])` 用例失败；④ 提示语退回不转义 → 提示转义用例失败；⑤ `finish_maintenance` 与 `report_fault` 的锁序对调 → 两个跨仓储锁序用例（父替身统一调用列表）失败；⑥ `update` 回读退回普通 `get()` → 仓储替身的回读语句断言失败。第 6 项最初集成用例本机不可跑，靠补上的 SQL 形状断言在单元层完成核对。
- **MySQL 集成用例**：18 条就位（原 17 条 + 新增 `test_concurrent_fault_reports_on_different_equipment_both_commit`：空 `maintenance_records` 上两台不同器械并发报修，断言两条都提交且各有一条未解决记录）；同器械并发报修后者被拒的既有用例为 `test_concurrent_fault_reports_leave_single_record`。成对 CHECK 负向用例改为断言错误号 3819 并补对照插入、竞争与锁序断言收紧后，行为预期不变。
- **专用环境结果**（提交 `404e618`）：`tests/integration/test_equipment.py` 18 passed，109.80 秒；全套 1 failed（已知基线 `test_mysql_cli_reaches_login_and_exits`）/ 1187 passed，746.12 秒。
- **新并发用例的变异核对**：`report_fault` 去掉重试（`retry_deadlock` 固定为 `False`）时该用例以 1213 失败在 `INSERT INTO maintenance_records`，重试保留时通过。用例的两个线程用会员与教练两个不同操作者，并在 `has_open` 之后用第二个 Barrier 让两个事务都取得间隙锁后再插入，死锁每次必现、不依赖线程时序。
- **并发用例的两个线程要用不同操作者**：服务层写入口的 `verify_actor` 先锁定操作者自己的账号行（`SELECT ... FOR UPDATE`，锁到事务结束），两个线程用同一个账号时第二个事务在账号行锁上排队，用例声称的竞争面（间隙锁、业务行锁）走不到。本用例第一版两个线程都用教练账号，第二个线程在账号行锁上等到 30 秒客户端读超时（2013），变异与真跑都失败但原因不是死锁；改用不同操作者后两者才分别呈现「1213 死锁」与「通过」。判断并发用例是否有效，要看变异后的失败原因是否就是被守护的那条路径。
- **并发用例上界的说明**：四条并发用例都有 Barrier 的 60 秒超时，两个线程凑不齐时 Barrier 破裂、用例失败而不是挂住。其中 `test_concurrent_fault_reports_on_different_equipment_both_commit` 与 `test_concurrent_retire_races_fault_report` 另有 `future.result(timeout=60)`：它只在收集结果的线程里抛超时，工作线程继续运行，退出 `with ThreadPoolExecutor` 时仍会等它结束；`test_create_concurrent_same_asset_code_one_wins` 与 `test_concurrent_fault_reports_leave_single_record` 用 `pool.map` 收集结果，没有这一层。卡在数据库调用上的线程最终由测试引擎继承生产引擎的客户端 30 秒读写超时兜底（`create_engine` 的 `connect_args`）。逐用例超时未引入：本机 Windows 无 SIGALRM，pytest-timeout 的 signal 模式不可用、thread 模式只报告不中断；改动 CI 配置影响全部单元，超出本单元范围。
- **第二轮审计的三条更正**：`_locked_view` 的说明原写「UPDATE 之后普通读看到自己写入的版本」，漏了值没有变化的 UPDATE 不改写行、普通读仍回到快照这一情况，已按此改写；开发日志「遗留问题」原写 `set_status` 与 `finish` 的回读「其余列无并发更新路径」不准确（两处返回整份视图，名称、位置可被并发的修改器械改动），改为写明实际依赖的引擎行为；本条上界说明原写四条用例共用三层上界，改为逐用例写明。只改注释与文档，行为不变；修正后专用测试环境对 `d900986` 重跑 `tests/integration/test_equipment.py`，18 passed，101.79 秒。


### [2026-12-07] 器械域 MySQL 集成验证（EQ-01～07）
- **环境**：Windows 11 独立工作树（分支 `feat/equipment`，基线 `87e63ef`）；本机无 MySQL，MySQL 集成用例通过 labs 测试通道在真实 MySQL 8.4 上运行（推非分支 ref（审计标签）后由服务器脚本串行执行 `-k equipment` 子集，跑完删除临时 ref；标签为运行时指定的名称，仅用于服务器侧串行排队）。
- **单元与替身**：服务 61、用例层 22、CLI 18、仓储替身 23 项通过；仓储 SQL 用替身会话逐字核对（LIKE 转义、FOR UPDATE、参数绑定与分页），因为 labs 当时不可达，仓储语句不能只靠集成用例。收尾全量 `python -B -X utf8 -m src.cmd.test unit`：1029 passed, 112 deselected。
- **集成用例**：17 条（`tests/integration/test_equipment.py`），覆盖资产编号唯一与并发同编号恰一胜、LIKE 通配符按字面、稳定分页与一致性读（断言列表语句不带 FOR UPDATE）、报修记录与状态同事务且注入写入失败全回滚、完成维修成对写入与重复完成幂等、解决字段成对的 CHECK 负向（直接写未成对的行断言数据库拒绝，锁定 schema 不漂移）、历史降序与已修复/未修复区分、报废终态与历史保留、并发报修与并发报废竞争、`before_cursor_execute` 验证锁序。
- **labs 四轮**：
  1. 首轮（`8775eb2`）13 条出结果 11 失败：根因是 fixture 只建账号没建 member/coach 档案关联，`verify_actor` 复核失败抛 AuthenticationError；2 个通过的是纯 admin 用例，印证根因。修复为 fixture 预置 `members(10)`/`coaches(20)` 与双向关联、Actor 带编号（`ca0e844`）。
  2. 首轮第 15 条并发用例挂起 26 分钟占住测试锁，堵住其他分支的测试排队；CPU 时间不涨确认进程死锁后杀进程解锁。根因是测试代码 `pool.submit(retire).result()` 先收结果再提交第二个任务，retire 停在 Barrier(2) 等不到队友；且函数体漏写业务调用，只返回字面量。修复：两个任务都提交后再收结果、三处 Barrier.wait 与 result 都加 60 秒超时兜底（`e5e384b`）。
  3. 第二轮（`e5e384b`）12 过 4 败：回滚用例的 `set_status` 替身设在类上缺 `self`；并发报废用例漏调业务方法；列表一致性读断言把身份复核的锁账号语句也算进去了（收窄到 `FROM equipment`）；以及一条真实行为问题——报废器械上重复完成维修被幂等返回静默吞掉。
  4. 第三轮（`888a5cc`）15 过 1 败：复核顺序改过头，正常重复完成时器械已回到 available，先判状态一致性把合法幂等误拒。最终顺序定为报废优先、幂等返回次之、状态一致性最后（`ad5d130`），第四轮 16 条全部通过。
- **发现与修正**：
  1. 报废后完成维修的幂等遮蔽：合同写「状态不允许时抛 InvalidState」，但实现先判「记录已完成直接返回」，报废器械上的完成请求被静默吞掉。修正为报废优先于幂等，并补单元用例「记录已完成且器械已报废仍拒绝」。
  2. 并发测试的模式教训：Barrier 同步的两个任务必须都提交后再收结果，替身方法设在类上要带 `self`，捕获语句的断言要排除身份复核等前置语句。
- **结果**：labs 第四轮（`ad5d130`）`-k equipment` 当时 16 条全部通过（服务器报告文件名 `<时间戳>-<审计标签>-subset.log`，标签为运行时指定的名称）；第五轮对补 CHECK 负向用例后的提交重跑，17 条全部通过。已知基线失败 `test_mysql_cli_reaches_login_and_exits` 不在该子集内。功能清单 EQ-01～07 更新为待验收。


### [2026-12-08] 教练管理页第七轮修正的验证：待核实主次、提示条布局与收焦滚动

- **环境**：同第三轮（独立工作树，分支 `feat/web-coaches`，本轮基于 `f32979b`）。
- **现象**：第二轮聚焦复核发现——新建面板收起后焦点已落在「新建教练」但页面停在面板打开时的滚动位置，按钮在视口 y 20～64（390 为 52～96）被吸顶顶栏（0～72，390 为 0～113）盖住；待核实提示条的按钮与正文同排，两列时正文列被压窄；说明栏第二段在 900 / 1100 折出两字孤字、1440 第一段仍有两字成行；「刷新核对」与其他页面的重试命名不一致。评审裁定三页统一按结论切换主次、提示条按钮排到正文下方、重试按钮统一叫「重新确认」。
- **改法**：主次切换不重建按钮——「重新确认」「重新提交」常驻（`v-show` 隐藏），主次用 computed 切换类名，「到列表核对」只在不一致结论下出现，结论变化后焦点自然保持在「重新确认」上；提示条用限定到本页两个待核实条的本页规则纵向排布（共享提示条组件与无按钮提示条不受影响）；`focusCreate` 里按钮上沿高于顶栏下沿时先 `scrollIntoView` 再 `focus({ preventScroll: true })`，筛选条补两档 `scroll-margin-top`（与面板一致：`--topbar-h` 加 `--s-2`，719 以下加 `--s-6`）；脚注孤字选 `text-wrap: balance`（`pretty` 在 900 / 1100 第二段、1440 第一段仍会孤字）。单元新增 2 条主次用例（新建面板覆盖没有结论、查不到、不一致三种；详情面板覆盖没有结论、不一致、查不到三种），既有 mismatch 用例补「到列表核对」点击后收起不弹确认与焦点保持断言；jsdom 里附到 `document.body` 的用例焦点会残留给同文件下一条（挂载参数加 `attachTo` 后出现），两个面板测试文件补 `afterEach` 归位，跨场景的手动 `blur` 保留。浏览器在既有待核实场景补主按钮文本断言与 160 用例改造（不一致时「到列表核对」收起并按提交姓名筛选，三幕覆盖宽窄两档收起后按钮在顶栏下方）；`design-system.spec.ts` 教练段三档循环里补「按钮行上沿 ≥ 正文下沿」断言。
- **量测**（一次性脚本，5199 端口、msedge，量测后关闭）：提示条——1440 / 1024 / 390 三档，新建面板待核实正文列宽 993.98 / 577.98 / 248，详情面板 994 / 578 / 232，按钮行在正文下方 24px（间距 `--s-3`）、左缘 36，三档无横向滚动；收起后「新建教练」按钮上沿 88 / 148 / 285，顶栏下沿 72 / 72 / 113；脚注 `balance` 断行——900 三段最窄行 216 / 144 / 228，1100 为 216 / 144 / 228，1440 为 216 / 300 / 228，均 ≥ 48px（4 个 12px 字）。首次量收起后位置时详情场景点列表首行没被路由拦到（只拦了档案 13 的详情地址，模拟行用了别的编号）而超时，把首行编号改回 13 后通过。
- **验证**：`pytest tests/api` 107 项通过；`npm test` 223 项通过（25 个文件）；`npm run build` 通过；本机浏览器测试脚本 `coaches.spec.ts` 18 条第 1 次全部通过、`design-system.spec.ts -g 教练` 8 条全部通过（运行日志保存在工作树本地目录，不入库）。

### [2026-12-08] 教练管理页第六轮修正的验证：收起焦点、两列断点与离开确认

- **环境**：同第三轮（独立工作树，分支 `feat/web-coaches`，本轮基于 `29ef5d1`）。
- **现象**：第五轮修正后的视觉聚焦复核发现——新建面板收起后 `restoreFocus()` 把焦点交给表格容器，页面下跳、表头被吸顶顶栏盖住、`.sheet { overflow: hidden }` 裁掉焦点环、空列表落 BODY；720～1279 单列表单把短字段输入框拉到 622～925px，1280 处断点跳跃（901 → 542.64）；说明段 900 宽折出孤字。第四轮代码复核另发现离开守卫复用 `requestClose`：确认「仍然离开」后 `emit('verify')` 让页面 `router.replace` 另起导航，vue-router 4.6.4 在离开守卫队列之后的取消检查把原跳转按「已取消」丢掉，人还留在本页。
- **改法**：收起焦点——`CoachListFilters` 暴露 `focusCreate`，页面在面板卸载的 `nextTick` 后聚焦「新建教练」，两条既有用例补焦点断言；两列断点——`design-system.spec.ts` 分支条件改 720 起，补黄金比例断言（说明栏宽减主列输入框宽 ≥ 24，宽度比与 1 / 0.618 之差 < 0.01）；离开确认——`confirmLeave` 独立实现（需要确认时只弹对话框，不改地址栏不收起），新增单元用例「待核实的面板在离开本页时：确认只决定是否离开，不筛选列表也不收起面板」（经 RouterView 挂列表页覆盖两条路径；组件引用要在离开前取好，路由切换后 `findComponent` 不再找得到）与浏览器用例「mock：待核实的面板点侧栏离开本页，确认后正常到达目标页」。
- **量测**（一次性脚本，5198 端口、msedge，量测后关闭）：五档（720 / 900 / 1024 / 1279 / 1280）× 三态（填写 / 422 / 带编号待核实）。主列输入框 369.58 / 480.83 / 384.42 / 542.02 / 542.64，说明栏 228.41 / 297.17 / 237.56 / 334.97 / 335.34（比值均 0.618），提示条横跨两列与卡片内容区同宽（621.98 / 802 / 645.98 / 900.98 / 901.98）；全部档位无横向滚动，待核实条内「刷新核对」「重新提交」同排 44px 高、右缘余 32px，表单底部按钮不换行不裁切。首次脚本把表单底部按钮与提示条按钮混在一组量「是否换行」得到误报，拆开按组量后澄清。
- **验证**：`pytest tests/api` 107 项通过；`npm test` 221 项通过（25 个文件）；`npm run build` 通过；本机浏览器测试脚本 `coaches.spec.ts` 18 条全部通过、`design-system.spec.ts -g 教练` 8 条全部通过（运行日志保存在工作树本地目录，不入库）。

### [2026-12-08] 教练管理页第五轮修正的验证：离线核实、独立键与收起筛选

- **环境**：同第三轮（独立工作树，分支 `feat/web-coaches`，本轮基于 `04475d3`）。
- **现象**：独立审计第三、四轮修正发现——两处一次性核实 `fetchQuery` 没写 `networkMode`，离线时查询挂起等联网，界面停在「正在核对」；详情面板核实共用详情键，404 时详情键状态被记成错误、资料上方多渲染「教练资料刷新失败」；不一致提示让管理员「点取消后按姓名搜索再重新提交」，但取消后面板卸载、列表不按姓名筛选、没有「重新提交」入口；在途标志靠「输入没换」清，「重新提交」先把编号置回 null，POST 在途期间提示条短暂落到「下方列表已按姓名筛选」；请求在途时管理员把焦点移到别处后，迟到的失败会把焦点拉回面板。
- **改法**：单元新增 5 条——建档面板「离线时按编号核实不挂起」（`onlineManager.setOnline(false)`，还原放 `finally`，后面的用例共用这个单例）、「带编号核实停在待核实后点取消：先发 verify(提交的姓名) 再发 close；普通表单态只发 close」、「不一致态点重新提交：POST 在途期间提示不落到下方列表已按姓名筛选」（POST 用永不应答的 promise 卡在途），404 用例补详情键 `undefined` 与核实键 `error` 的独立键断言；详情面板「启停结果未知后核实 404：只停在待核实说明，不渲染教练资料刷新失败」与「离线时按编号核实不挂起」（详情接口共调 2 次）。浏览器补「新建带编号核实不一致时点取消收起面板，列表按提交的姓名筛选」。测试环境两个发现：jsdom 里 `body.focus()` 不移动焦点（body 无 tabindex 不是可聚焦区），多条用例连续 mount 不卸载时上一条的焦点会残留给下一条，详情面板测试补 `afterEach` 里对 `document.activeElement` 调 `blur()` 归位、焦点用例的场景之间卸载旧面板；`emitted()` 的键除组件事件外还混有 `input`、`submit` 等原生事件，验证事件先后要用键的 `indexOf` 比较而不是全量相等。
- **验证**：`pytest tests/api` 107 项通过；`npm test` 219 项通过（25 个文件）；`npm run build` 通过；本机浏览器测试脚本 `coaches.spec.ts` 17 条全部通过（运行日志保存在工作树本地目录，不入库）。

### [2026-12-07] 教练管理页第四轮修正的验证：核实独立键、在途标志与提示口径

- **环境**：同第三轮（独立工作树，分支 `feat/web-coaches`，本轮基于 `27f1b7a`）。
- **现象**：第三轮改动复核发现三点——`verifyById` 与详情面板共用详情查询键，404 会把详情键的查询状态记成错误；「一致」分支把 `pendingRecordId` 置回 null 后 `finally` 的「编号没换」判断不再成立，`verifyChecking` 停在 true（页面收到 `created` 会卸载面板所以线上不可见，单元环境复用组件实例时下一次带编号的结果未知会被入口在途守卫挡在「正在按教练编号核对档案…」）；mismatch 提示「请到下方列表按姓名核对」与实际不符——带编号流程里列表既没有按姓名筛选也没有刷新。
- **改法**：核实键改为 `['coach', owner, recordId, 'verify']`（与课程页、场地页同一写法），核实成功后仍 `setQueryData` 写详情键；「一致」分支就地清 `verifyChecking`（注释写明 finally 判断与编号置空的先后关系）；mismatch 文案改为「可以点「取消」后在列表里按姓名搜索这位教练…」；接口用例说明字符串写明编号由 Logic 回填、只测 Web 层映射。
- **验证**：单元新增「结果未知带档案编号核实一致后，面板复用时再一次带编号的结果未知仍能核实」（`getCoach` 调用两次、`created` 发出两次）覆盖复用场景；`pytest tests/api` 107 项通过；`npm test` 214 项通过（25 个文件）；`npm run build` 通过；本机浏览器测试脚本 `coaches.spec` 16 条全部通过、`design-system.spec.ts -g 教练` 8 条全部通过（运行日志保存在工作树本地目录，不入库）。

### [2026-12-07] 教练管理页第三轮修正的验证：两列布局、焦点去向与按编号核实

- **环境**：Windows 11，独立工作树（分支 `feat/web-coaches`，基于 `976bbe7`）；`tests/api` 用主检出虚拟环境解释器运行，Vitest 与构建串行运行，浏览器用例经本机浏览器测试脚本执行（msedge 通道、单 worker）。
- **现象**：把新建与详情面板移到筛选条与列表之间、1280px 起分两列后，design-system 的教练新建面板用例在 1440 档失败——旧断言「提示条与输入框同宽」量出 420.45px 差（提示条横跨两列 1062px，输入框只在主列）。单元层另发现「待核实到刷新核对」的焦点断言拿到的是提示条外壳而不是按钮。
- **原因**：design-system 用例的预期落后于本轮已采纳的两列裁定，属预期更新而非页面缺陷；焦点丢失的根因是「刷新核对」按钮带 `:disabled="verifyChecking"`——disabled 元素不能聚焦、聚焦中的元素被禁用时焦点掉回 body（jsdom 与浏览器行为一致），用一次性探针测试（放 `tests/unit/` 下、包装 `focus` 记录调用，确认后删除）定位。
- **改法**：design-system 用例按断点分档——1280 起提示条与卡片内容区同宽且宽于主列输入框，单列断点仍断言与输入框同宽；「刷新核对」去掉 disabled（`verifyOnce` 入口的在途守卫已挡重复查询），进入待核实时先把焦点放到按钮、再启动核实。按编号核实补三层用例：`tests/api` 一条（503 错误体 `recordId`）、Vitest 三条（核实一致 / 不一致 / 404）、Playwright 一条（带 `recordId` 自动核实一致进详情，`mock` 开头）。
- **量测**（一次性脚本，5199 端口、msedge）：1440 两列 642px : 396px（比值 0.618、间距 24px、提示条 1062px 横跨两列）；文档坐标面板上沿在「新建教练」按钮下沿下方 24px，未滚动视口（900 高）内记分牌 96～199、筛选条 223～267、面板 291～702 全可见；待核实点「刷新核对」后筛出行 top 693 > 面板 bottom 628 且在视口内。1024 默认 / 筛选 / 面板展开三态各区块（记分牌、筛选条、表格容器、分页条、脚注、面板）右缘均 992px、`scrollWidth === clientWidth`。390 联系方式帮助一行 308px、无横向滚动。
- **验证**：`pytest tests/api` 107 项通过；`npm test` 213 项通过（25 个文件）；`npm run build` 通过；本机浏览器测试脚本运行 `coaches.spec.ts` 16 条全部通过、`design-system.spec.ts` 全文件 25 条全部通过。
- **测试环境注意**：本机浏览器测试脚本的过滤词作为 playwright 的位置参数按路径子串匹配，本工作树目录名含「coaches」，写「coaches」会匹配到全部 6 个用例文件（一次过滤运行实际跑了全量 67 条：66 过 1 败，即上述 design-system 用例）；过滤应写「coaches.spec」这类含扩展名的词。

### [2026-12-07] 教练管理页浏览器用例八条失败的定位与修正

- **环境**：Windows 11，独立工作树（分支 `feat/web-coaches`，基于合并提交 `9a04891`）；前端测试用工作树内已安装依赖的 node_modules 运行，浏览器用例经本机浏览器测试脚本执行（本机 msedge 通道、单 worker）。
- **起点**：全量浏览器用例在 `9a04891` 上运行，64 条里 56 通过、8 条失败。逐条定位后归为五类：四类是用例问题，一类是页面缺陷；复跑时另暴露一个页面缺陷。
- **用例侧修正**（四类）：
  1. 脱敏期望手抄号码与夹具不符（开发工具的输出会改写 11 位手机号的显示，手抄即错）：期望改为由固定数据推出——`phone.slice(0,3) + '****' + phone.slice(7)` 拼接，并补形状断言 `/^\d{3}\*{4}\d{4}$/`；新建用例的输入与请求体断言同样从固定数据取值，不再出现手写号码。
  2. 空库用例点「新建教练」与筛选条上的同名按钮构成 strict mode 冲突：点击目标限定为 `.state--empty .btn-primary`（空状态卡里的主按钮）。
  3. 停用与修改两条用例的列表请求计数基线取在成功提示出现之后，列表的重取可能已经完成、再等增长必然超时：`const before = listRequests.length` 移到点击「确认停用」/「保存」之前。
  4. 非管理员用例的标题断言未限定层级，页面有 h1「无权访问」与错误态的 h2「无权访问」两个匹配：加 `level: 1`（对齐基线 shell 用例的写法）。
- **页面侧修正一（表格被长姓名撑宽）**：40 个汉字的姓名在表格共享的 `white-space: nowrap` 规则下把表格 min-content 宽度撑到约 1004px，外层记分牌、筛选格、表格容器全被带偏，1024 宽下整页 `scrollWidth` 1286 > `clientWidth` 1024，1440 宽建档时间列被裁。修正：姓名格内容包 `span.name-clip`（单行省略、`max-width: 280px`、完整姓名放 `title` 悬停可见），720～1279 宽收窄教练表格固定列宽，719 以下放开折行（窄屏姓名折行显示，不做截断）。
- **页面侧修正二（新建面板焦点从未移入，复跑暴露）**：空库用例的焦点断言失败后用探针排查——包装 `HTMLElement.prototype.focus` 与 `Element.prototype.scrollIntoView` 记录调用，发现 `scrollIntoView` 被调、`focus` 一次都没调，即 `focusPanel` 走到了 `await nextTick()` 之后但 `heading.value` 为 null。根因：新建面板模板的 h2 标题漏绑 `ref="heading"`（详情面板两处 h2 都绑了，唯独新建面板漏）；补上绑定后焦点按设计落到面板标题。
- **量测**：一次性脚本在 1024 / 1440 / 390 三档宽度列出右边界超出视口的元素。修复前 1024 档 `board`、筛选格、`table-block`、`sheet`、表格全部 right=1286（表格 min-content 1004）；修复后三档 `scrollWidth === clientWidth`，720 以上每行行高保持 48px，长姓名显示省略号且 `title` 可见全名，建档时间列完整可见。
- **验证**：`npx vitest run` 208 项通过（25 个文件）；`npm run build` 通过；`coaches.spec.ts` 经本机浏览器测试脚本复跑 13 条全部通过（第一次运行 12 过 1 败，即焦点缺陷；修复后全过）；`design-system.spec.ts -g "教练"` 8 条全部通过（含三档无横向滚动、面板标题可聚焦两条）。全量浏览器用例的复跑统一执行，结果另行补记。
- **待外部确认**：全量 64 条复跑结果（统一执行）。

### [2026-12-07] 教练管理页验证

- **环境**：Windows 11，独立工作树（分支 `feat/web-coaches`，基于 `3402b40`）；前端测试用工作树内已安装依赖的虚拟环境与 node_modules 运行；后端替身路由测试用主检出虚拟环境。浏览器用例只写未运行，待放行时隙执行。
- **命令与结果**：`pytest tests/api` 106 项通过（基线 52 + 本单元新增 54：`tests/api/test_coaches.py` 18 函数，参数化展开后 54 项，覆盖五条路由的权限、编号校验、请求体形状、动作接口返回 200 并带 View 与 409 / 422 / 403 拒绝路径）；`npx vitest run` 208 项通过（25 个文件 = 基线 168 项 19 个文件 + 新增 40 项 6 个文件：coaches-api 6、coach-list-query 3、coach-validation 4、coach-list-page 9、coach-create-panel 6、coach-detail-panel 12）；`npm run build` 通过（含 `vue-tsc --noEmit`，测试文件同受类型检查）。`coaches.spec.ts` 13 条与 `design-system.spec.ts` 追加 8 条已写、未运行。
- **发现与修正**：
  1. 详情 404 的核实会毁掉已有资料的面板：notFound 原来只看 isError + 404，已有资料后档案被删的核实 404 会把面板整个替换成「没有找到」。改为加 `data === undefined` 条件——已有资料保留，由待核实提示说明。
  2. 409 拒绝停用的后端消息不带句号时拼接突兀：拼接前按句号边界补齐。
  3. 面板输入用 v-model 绑 const reactive 的草稿对象，整体赋值丢响应性：改为 `:model-value` + 逐字段落值的 `patchDraft`，新建与详情两个面板同改。
  4. jsdom 27 没有 `scrollIntoView` 与 `dialog.showModal`：测试打桩为空操作 / 属性补加并用触发事件；mount 不附到 document 时 `document.activeElement` 不变，焦点断言的用例加 `attachTo: document.body`；provide 应用上下文用 `{ actor: ref(ADMIN) }` 时 ref 不解包、owner 落 'anonymous'，改 `reactive({ actor: ADMIN })`。
  5. 建档成功落地详情的成功提示初版漏做（设计第 560 行）：补 `initialNotice` 传递与「点行打开详情不带提示」的用例。
  6. 审计修正轮（同日）：写操作与自动核实改为发请求前记查询键、`await` 后键或目标变了就丢弃迟到结果，换目标时重置在途标志、`finally` 只在键没变时清标志，配套新增三个在途单元用例（迟到结果不写新目标缓存不显示提示；新面板按钮不被禁用、旧请求返回不误清新面板在途标志；同目标在核实在途时重新提交，新命令的自动核实不被丢在「正在查询」）；`coach-list-page` 的 refresh-list 用例改写为真实保存路径断言列表经缓存失效重新请求；浏览器用例脱敏期望值对齐夹具实际输出、对比度用例的详情应答按流程返回当前状态。验证：pytest 106、Vitest 208 项（25 个文件）、`npm run build` 均通过。
- **待真实联调项**：权限、错误与结果核实的真实后端行为（替身路由只验证请求形状与映射）、教练编号在大列表下的分页表现、按编号查询（后端查询条件不支持，未实现）。

### [2026-12-07] PR #40 第一轮审计五条修正的验证
- **环境**：Windows 11，独立工作树（分支 `feat/coach-course-catalog`，基线 `3402b40`）；解释器用主检出虚拟环境。本机无 MySQL，集成用例在专用测试环境（labs，真实 MySQL 8.4）运行。
- **单元与 CLI**：四个受影响模块 `python -m unittest tests.unit.test_course_logic tests.unit.test_coach_service tests.unit.test_course_service tests.unit.test_room_service` 85 项通过（新增创建提交未知带编号 1 项、同状态返回锁定行 3 项并改写旧同状态用例、窗口 UTC 比较 1 项）；`pytest tests/unit/test_course_catalog_cli.py -q` 28 项通过（新增 3 项：`9999-12-31` 作范围终点可用、单日无次日经操作边界提示输入错误、处理器层抛 `InvalidInputError`）。收尾 `python -m src.cmd.test unit` 全量通过。
- **固定服务时钟的原因**：会员可见性以「课次开始晚于服务当前时刻」判定，`get_session` 与 `list_sessions` 都调用 `course_service` 模块内的 `datetime.now(timezone.utc)`；固定日期的种子课次不固定时钟，用例会在种子日期过后随真实时间失效（集成的 12-20、12-25 课次与单元的 2027-01-01 课次）。修正后把 `course_service.datetime` 固定到种子时刻之间：集成 `FROZEN_NOW = 2026-12-10 12:00 UTC`（晚于「过去课次」12-02、早于被测未来课次 12-20 与 12-25，`tests/support/clock.py` 新增参数化替身 `utc_clock_at`）；单元固定在 2026-12-15，介于 `NOW`（已开始）与 `FUTURE`（未开始）之间。「固定时刻之后才可见 / 之前不可见」的对照断言由既有断言覆盖：集成里 99（固定时刻后）会员可见、100（固定时刻前）会员不可见，单元里 `FUTURE` 可见、`NOW` 不可见，无需重复补。
- **变异核对**：逐处还原修正前写法后对应用例均以断言失败的方式失败——创建回 `raise` 不带编号 → `record_id None != 9`；三服务同状态回读 `get()` → 返回旧快照名称；窗口按墙上时间比较 → 跨 fold 合法窗口被 `InvalidInputError` 打断；CLI 还原整窗换算与无保护的次日加法 → 三项日期用例因 `OverflowError` 失败；单元固定时刻改到 `FUTURE` 之后（等效变异，证明测试时钟而非真实时间驱动断言）→ 会员可见分支抛 `NotFoundError`。还原修正后全部通过。
- **专用测试环境结果**：全套 `all` 模式在提交 `773ca83` 上 1171 项中 1170 项通过、1 项失败（已知基线 `test_mysql_cli_reaches_login_and_exits`，周期任务回调占位），用时 787 秒，报告 `20261206-184824-course-r1-773ca83.log`。其中 `tests/integration/test_course_catalog.py` 两条改时钟的用例（`counts_occupied`、`member_scope`）通过：会员可见性断言（99 可见、100 不可见、详情可见）由固定时刻驱动，与运行日期无关。


### [2026-12-07] 场地管理页验证（FE-COURSE-07/08/09/11 Web 部分）

- **环境**：Windows 11，独立工作树（分支 `feat/web-venues`，基线 `3402b40`）；后端用主检出虚拟环境，前端依赖经 `npm ci` 安装（220 包）。
- **后端替身路由测试**：新建 `tests/api/test_rooms.py`，`FakeCourseLogic` 记录入参并按预设返回或抛异常，`FakeRuntime` 包成 `SimpleNamespace(courses=…)`，client 夹具把路由换成 `rooms_router`。`pytest tests/api` 106 项通过（基线 52 + 新增 54，参数化展开），覆盖查询参数映射与 camelCase、默认分页、四角色读、401 / 403 / 404 / 409 映射、六种非法路径编号 × 三条路由（`fields == ["room_id"]` 且替身未触达）、请求体形状（`fields` 只列字段名、响应体不回显输入值）、`2**53+1` 大整数往返、`set_active` 旗标透传、503 `verify` 的 `recordId`（建档 null、修改与启停为编号）、`StorageError` 503 `exit`、服务层 422 无 `fields`、naive 时间按 UTC 序列化。
- **前端单元**：`npx vitest run` 208 项通过（基线 168 + 场地 40，6 个新文件）。新增用例覆盖场地 API 五方法（路径、方法、`location` 留空显式发 `null`、`isActive` 只在筛选时出现在查询串）、`isRoomView` 形状判定、地址栏解析回落与默认值省略、码点计长校验（含代理对字符）、列表页地址栏同步 / 越界守卫 / 空库与筛选无结果两态 / 面板互斥与焦点归还 / 新建面板打开后焦点在标题、建档面板校验与三种结果未知不自动重发、详情面板六字段渲染 / 换编号重查（查询键 `computed`）/ 换目标时旧编号缓存失效 / 停用恢复确认 / 409 不发第二次请求 / 结果未知按编号核实并比对目标。
- **类型检查与构建**：`npm run build` 通过。首跑发现 `RoomListPage` 调用了 `RoomCreatePanel` 未 `defineExpose` 的 `hasVerified()`（TS2339），在面板 expose 里补上后通过——教训：跨组件调用的 expose 方法要和引用方一起过类型检查，页面与面板拆开写完不自查就会漏。
- **浏览器用例**：`venues.spec.ts` 13 项与 `design-system.spec.ts` 追加 8 项已写，首次真实运行的经过与修正见上方「场地管理页浏览器用例首次运行与修正」条目，覆盖列表与地址栏同步、加载失败重试、空库入口、建档校验与成功进入详情、建档结果待核实、详情打开与焦点归还、停用与恢复确认、未结束课次拒绝停用、修改资料、详情不存在、非管理员直接访问；设计系统核对三个断点的布局、主按钮唯一性、焦点环与浅深两主题对比度。
- **待真实联调**：权限（非管理员 403 / 404）、停用 409 的课次约束、503 `verify` 的编号回填都由替身模拟；接入真实 API 后按功能清单备注重新执行验收。


### [2026-12-07] 教练、课程模板与场地管理及课次查询验证
- **环境**：Windows 11，独立工作树（分支 `feat/coach-course-catalog`，基于 dev `87e63ef`）；解释器用主检出虚拟环境。MySQL 用例在 labs 推送测试通道执行。
- **准备**：Service / Logic 单测用类级替身替换仓储（`patch.object` 按模块替换构造符号），服务替身按预设脚本逐次返回或抛异常，用于断言锁序调用次序（`["lock", "update"]`、非法参数不触达仓储）；Logic 测试仿 `test_member_logic.py` 捕获事务参数（`record_id` 只在修改与启停传入）与日志字段。CLI 测试仿 `test_measurement_cli.py`，`monkeypatch` 掉 `builtins.input`，重点覆盖取消路径不调用 Logic、确认拒绝不写数据、翻页沿用同一筛选、场地详情的本地日期换算（Asia/Shanghai 12-02 → UTC 12-01 16:00 到 12-02 16:00 窗口）。
- **单元**：`python -m unittest tests.unit.test_coach_service tests.unit.test_room_service tests.unit.test_course_service tests.unit.test_course_logic` 83 项通过；`pytest tests/unit/test_course_catalog_cli.py -q` 25 项；`test_menu_operations.py` 17 项（枚举引用与两层核对）；`pytest tests/contracts` 12 项（后端合同 9 项，另含外键、索引两条 SQL 合同文件）；`tests/api` 52 项；收尾 `src.cmd.test unit` 全量通过：1013 项通过、115 项按入口 deselect（MySQL 用例只在 mysql 入口跑）
- **MySQL（labs）**：`tests/integration/test_course_catalog.py` 20 条，覆盖持久化回读、校验失败保留原值、停用检查拒绝与通过两态、归档模板课次仍可查询、修改模板不改课次快照列与起止、修改场地不改课次关联与起止、`occupied_count` 统计 `reserved`/`checked_in`、会员过去课 `NotFoundError`、教练范围覆盖查询参数、`starts_at ASC, id ASC` 稳定分页、停用只改 `is_active` 不删历史、目录关键词按字面匹配 `%` 与 `_`、三张基础表的 CHECK 约束拒绝非法行、锁定读不沿用先前快照。结果：20 条全部通过（1 分 26 秒）。此前五轮记录：第 1 轮种子漏 INSERT coaches 全部外键失败；第 2 轮 `_utc_now` 的 `datetime.timezone` 引用错误使写路径全部崩溃（单元替身不触达该函数，真实数据库才暴露）；第 3 轮 12 通过 4 失败（种子默认启用资源使列表断言过严、预约缺签到与结束时刻违反表约束、课次排给他人教练、并发用例在持锁期间让另一连接插入被间隙锁阻塞）；第 4 轮 14 通过 2 失败（三条预约同一会员违反唯一键、教练范围期望漏掉本人历史课次）；第 5 轮 16 条全部通过并修正教练查询的教练编号覆盖语义（透传与合同矛盾）。并发用例其后按审计意见重写为同一事务先普通读建快照再锁定读，并补快照不变、LIKE 转义与 CHECK 用例各两条后重跑；变异自检：临时去掉停用检查的 `FOR UPDATE` 后并发用例失败（未抛 InvalidState），恢复后通过，证明用例能区分锁定读与快照读。
- **发现与修正**：
  1. Logic 测试初版在子测试间复用同一 `logged` 列表导致累积断言失败：断言前清空；同类问题也出现在按方向记日志的两步用例。
  2. CLI 测试初版用 admin 角色跑「空列表占位符」用例，多问了一次筛选确认导致输入序列错位：改用 member 角色（非管理员不问筛选）。
  3. CSV 更新脚本初版把备注列当作第 9 列（实际第 8 列，第 9 列是层级），断言失败在写文件前发现，未损坏文件；重跑时补 BOM / LF / 224 行 × 12 列断言。


### [2026-12-07] 经营统计页视觉修正的验证

- **单元与构建**：按视觉评审的六条应修分四个提交（记分牌三格与分区间距、统计卡窄桌面单列、导出提示进分区、表头对齐与时间字体）。每个提交前 `npx vitest run` 与 `npm run build` 全绿：修正 1 后 236 项（24 个文件），修正 3 起为 238 项（新增教练统计导出提示在分区内、课次统计失败提示标题两条用例）。
- **浏览器（模拟响应）**：Windows 11，Playwright 1.57 用 Edge 通道（`PLAYWRIGHT_CHANNEL=msedge`）`--workers=1`，提交 `a47bd52` 上全量 54 项通过 / 0 失败，用时 59.0 秒（`reports.spec.ts` 较修正前多 1 条教练导出用例；`design-system.spec.ts` 的报表页布局用例在 1024 档补了统计卡单列断言）。跑前确认 5173 端口空闲，开发服务器起在本工作树，跑完结束进程。
- **修正后量测**（修正前后各跑一遍）：1440 宽记分牌三格一行 103px（标签与日期各 1 行，与列表页记分牌同形）；四个分区直接子元素两两间距全部 24px；改日期范围后的三处「正在更新…」（实收 y=401、到课 y=1251、教练 y=1591）下方第一个不透明底都是画布 `rgb(243,242,238)`，不再压记分牌与按钮；`.stat-grid` 在 1024 / 1023 / 720 / 390 / 1279 宽单列、1280 宽三列；数字列表头 `textAlign: right`，表头文字右缘与数值右缘同列对齐；开始时刻的 font-family 是 Barlow Condensed。教练导出成功与失败提示各只有一条 `.notice`，落在教练分区内，失败标题「导出教练统计失败」。修正后截图 14 张（默认态五宽度浅色 + 1440/390 深色 + 三处更新中 + 导出三种 + 1024 权益区）。
- **说明**：视觉评审的复核另行安排，本条只记录实现侧验证。

### [2026-12-07] 报表与导出验证（FE-REPORT-01～05）

- **环境**：Windows 11，独立工作树（分支 `feat/web-reports`，基于 `dev` 的 `87e63ef`）。后端 pytest 用主检出的虚拟环境解释器，前端 Node 25.2.1、Vitest 4.1.12（jsdom，`TZ=Asia/Shanghai`）；`npm ci`、全量 Vitest 与 build 串行执行。
- **后端替身测试**：`pytest tests/api/test_reports.py -q`，28 项通过。`FakeReportsLogic` 记录调用并回显实际分页参数（`query.paging.page/page_size`），`FakeRuntime` 保留 `settings` 属性并挂 `logic_bundle.reports`；窗口换算断言用固定时区 `Asia/Shanghai` 的 UTC 边界（`2026-12-01` 零点是前一天 `16:00Z`），跨域用例单独用 `WebConfig(allowed_origins=("https://a.example",))`；文件名回落用替身返回带分号的 `filename` 断言响应头是 `export.csv`；openapi 路径注册从 `/openapi.json` 读取（不是 `/api/openapi.json`）。
- **前端单元**：`npx vitest run`，24 个文件 236 项通过（基线 168 / 19 文件；新增 `download` 27、`reports-query` 12、`reports-format` 8、`reports-page` 19、`reports-revenue-section` 2，`navigation` 基线补已实现的 `/admin/reports`）。下载测试的要点：axios 只对 `AxiosError` 之外的对象自动包错误，模拟失败响应要显式 `Promise.reject(new axios.AxiosError(...))` 且错误体传字符串（对象会被 Blob 变成 `[object Object]`）；`saveBlob` 的延迟释放用假时钟 `advanceTimersByTime(1100)` 验证；涉及「今天」的期望值一律从 `defaultRange(new Date())` 派生，不写死日期，避免时钟跨日让测试失效。
- **两个真 bug 被单测抓到**：`client.ts` 的 `toDownloadError` 用了未 import 的 `ApiError`（jsdom 下 `ReferenceError` 被 Promise 吞掉，错误悄悄变成 resolved）；jsdom 的 Blob 没有 `text()` 方法，读 blob 响应体改用 `FileReader`（浏览器与 jsdom 都支持）。
- **前端构建**：`npm run build`（vue-tsc 加 vite build）通过；期间修了四处类型错误：mock 适配器签名收窄为 `AxiosPromise`、`ApiStub` 的 `satisfies` 目标、Blob 错误体重建的 `AxiosResponse` 缺 `status`、`ExportParams` 改交叉类型以匹配查询参数的索引签名。
- **前端浏览器（模拟响应）**：Windows 11，Playwright 1.57 用 Edge 通道（`PLAYWRIGHT_CHANNEL=msedge`）串行（`--workers=1`），先起 `npm run dev`（127.0.0.1:5173）再在另一终端跑 `npx playwright test`；全量 53 项通过（`reports.spec.ts` 9 项：四张报表渲染与默认范围、空数据口径、到课率破折号、筛选翻页回地址栏、导出成功与文件名、超限 422、`route.abort()` 网络失败提示检查网络后重试、403 不影响已加载报表、分区错误态与重试；`design-system.spec.ts` 18 项含报表页布局与「正在更新」提示）。上一遍 52 通过 / 1 失败（`design-system.spec.ts` 的「重新请求期间表格右上方显示『正在更新』」用例）；排查发现两层根因——营收分区的 queryKey 放了 `props.params` 的 setup 时快照，改日期范围后整个分区不重新请求（对照课次、教练分区改用 computed 引用），以及提示条件叠加的 `settled` 在 `keepPreviousData` 重新请求期间恒为假——修正并补营收分区组件测试后本遍全过。跑浏览器测试前先确认 5173 端口空闲。

### [2026-12-07] 测试连接池的会话级设置泄漏修复与验证
- **环境**：Windows 11，独立工作树（分支 `fix/test-pool-session-settings`，基于 `e1e38a0`）；解释器为项目虚拟环境；MySQL 集成用例在专用测试环境（labs）的 MySQL 8.4 上运行。
- **现象**：产品基线分支（`feat/product-base`）新增的行锁用例 `test_lock_blocks_second_connection_until_first_commits` 断言「第一连接持锁期间第二连接的锁定读一直等待」，全套运行中 4 个参数化用例的第二连接都以 `OperationalError` 提前结束。在用例里取出异常并打印会话变量后确认：第二连接的 `@@session.innodb_lock_wait_timeout` 是 1、全局值是 50，异常是 `1205 Lock wait timeout exceeded`。
- **根因**：`tests/integration/` 下 5 个并发用例（`test_course_tags.py`、`test_measurements.py`、`test_reviews.py`、`test_notifications.py`、`test_attendance_closeout.py`）为了观察锁等待超时，在从连接池取出的连接上执行 `SET SESSION innodb_lock_wait_timeout = 1`；用例结束后连接原样回到池里，会话级设置留在连接上，下一个取到这条连接的用例继承 1 秒的锁等待超时。连接按先进先出分发，哪条连接被哪个用例取到取决于此前所有用例的使用顺序，所以既有全套时而通过、时而失败。
- **修复**：`tests/support/mysql.py` 的 `mysql_engine` fixture 给测试引擎注册 `checkin` 监听，连接归还时执行 `SET SESSION innodb_lock_wait_timeout = DEFAULT`；连接已经断开时恢复失败被忽略，池在下一次取出时丢弃并重建这条连接。新增 `tests/integration/test_session_settings.py` 守护：在一条连接上把超时改成 1 并归还，再把池里的空闲连接全部取出，逐条断言等于全局值。
- **审计后补充**（提交 `525024f`）：连接被池判定失效后，SQLAlchemy 调用 `checkin` 监听时传入的连接为空，监听原先直接调用 `cursor()` 会抛 `AttributeError`；现在空连接直接返回，池在下一次取出时重建这条连接。监听从 fixture 内部提到模块级，新增 `tests/unit/test_mysql_engine_hygiene.py` 3 条替身用例（空连接跳过、只恢复 `innodb_lock_wait_timeout` 并关闭游标、断连时容忍）。恢复范围只有 `innodb_lock_wait_timeout` 一项，`tests/README.md` 已写明。
- **验证**：专用测试环境子集（`-k "session_setting or lock"`，含守护用例与 3 个设置短超时的并发用例）：只有守护用例、不加修复时 **1 失败（`assert 1 == 50`）、3 通过**；加上修复 **4 通过**。全套（`all` 模式）：对 `2d439a0` 运行 **1039 通过、1 失败**，691 秒；唯一失败是已知基线 `test_mysql_cli_reaches_login_and_exits`（`bash /tmp/gym-audit-run.sh 2d439a0 test-pool all ''`，报告落盘服务器报告目录）。审计补充后（提交 `525024f`）：`python -B -X utf8 -m src.cmd.test unit` 942 passed（新增 3 条）；去掉空连接分支后新用例以 `AttributeError` 失败，还原后通过；全套 1042 通过、1 失败（已知基线），658 秒。

### [2026-12-06] 会员资料修改页第五轮审计修正的验证（PR #31）
- **环境**：Windows 11，同一独立工作树（分支 `feat/frontend-member-edit`，在上一轮文档提交 `1dbc2d6` 之上追加本轮修正）。Node 25.2.1、Vitest 4.1.12（jsdom），Playwright 1.57 用 Edge 通道；浏览器测试照旧先起 `npm run dev`、跑完按 PID 停掉并确认 5173 端口释放。
- **准备**：核实读数用 `deferred` 扣住，发出后让页面自己的详情查询后台刷新并把指定的值写进缓存，再放行读数。两种读取分开数：核实读数不带取消信号（`getMember('1043')`），详情查询的取数带取消信号；另用一个经 `useQuery` 订阅同一个键的探针（`detailProbe`）核对页面还挂着时有没有重新取数。未得出结论时确认离开的用例把导航扣在 `router.beforeResolve`（换会员确认之后、路由提交之前），页面仍挂载时直接断言失效标记与读取次数。
- **修正前的结果**：把 `MemberEditPage.vue` 换回 `1dbc2d6` 的版本、保留新用例，跑 `npx vitest run tests/unit/member-edit-page.test.ts`，106 项里 12 项失败、91 项通过、3 项 `it.todo`，全部是断言失败（本地保存的单元测试日志）：载入最新值把联系方式回填成提示里的旧值 `13800000000`（期望缓存里的 `13800000001`）；未得出结论时确认离开让本页的详情查询立刻重取（读取 3 次而非 2）、在途的后台刷新没有被取消（4 次而非 3）；核实期间缓存被写过的四种组合都没有自动再读（核实读数 1 次而非 2）；核实中确认离开后读数返回时留下了“已保存”标记；再读期间缓存又被写入的用例按钮已回到“保存修改”（没有进入再读）；核实中点“返回详情”确认放弃、核实中确认换会员后请求在跳转提交前才失败，原会员的详情键 `isInvalidated` 为 false。换回修正后的源码重跑：103 项通过、3 项 `it.todo`（本地保存的单元测试日志）。
- **前端单元**：`npx vitest run`，20 个文件 278 项通过、3 项 `it.todo`（基线 268；`member-edit-page` 93 → 103）。改写 3 条、新增 10 条：核实期间后台刷新写入提交值 / 第三方值 / 原值 / 保存前的值而核实读到另一个值 → 各自动再读一次，第二次读数是提交值时回详情留标记、是第三方值时提示冲突并可“载入最新值”；缓存写入与读数相同的值 → 不读第二次；核实中确认离开后读数才返回 → 页面已不拥有，不再读第二次、让原会员的详情与列表缓存失效（实现两键都失效，该用例只断言详情键）；再读期间缓存又被写入不一致的值 → 第二次读数是提交值时视为已保存、是原值时进入“未得出结论”，“重新确认”取回第三方值后提示冲突；“载入最新值”用缓存里更新的值，只改名再保存时 `PUT` 带的是更新后的联系方式；未得出结论时确认离开不触发本页重取、离开后进入详情页才重新取数，在途的后台刷新先被取消，迟到的读数不写进缓存、不清失效标记；核实中确认离开（页面卸载）与确认换会员（重置表单）后核实请求在跳转提交前才失败 → 原会员的详情与列表键同样失效。
- **变异核对**：本轮 16 个变异，各自改回旧逻辑后跑 `member-edit-page` 与 `member-detail-page`（文件改回后 sha256 核对），全部被抓，括号里是失败的用例数：“载入最新值”不看缓存（1）；离开时的失效触发本页重取（2）、不取消在途读取（1）、换会员重置时不检查未得出结论（1）、卸载时不检查（1）、确认离开时不检查（2）、任何阶段确认离开都失效（8）、对话框关掉时也按离开处理（8）；读数与缓存对不上时不再读（7）、相同的值也再读（1）、页面已不拥有时照常读第二次（3）、第二次仍对不上时按读数下结论（1）、第二次是提交值仍进未得出结论（1）、一直读下去（2）、忽略请求在途期间的缓存写入（9）、提交成功写缓存前不取消在途查询（3）。
- **前端构建**：`npm run build`（`vue-tsc --noEmit` 加 `vite build`）通过。
- **前端浏览器（模拟响应）**：预起 `npm run dev`（`--port 5173 --strictPort`），`PLAYWRIGHT_CHANNEL=msedge npm run test:e2e -- --workers=1`，52 项通过（本地保存的浏览器测试日志）；跑完按 PID 停掉，5173 只剩 TIME_WAIT。本轮没有改动浏览器用例，重跑确认页面改动没有破坏既有流程。
- **发现与修正**：
  1. 把导航扣在确认之后起初用 `router.beforeEach`：它跑在页面的 `onBeforeRouteUpdate` 之前，换会员的确认弹不出来（取不到对话框），改用 `router.beforeResolve`。
  2. “在途读取被取消”起初用 `await` 等它结束，变异下用例以超时结束而不是断言失败；改为 `Promise.race` 配 50 毫秒限时，并把读取次数的断言挪到等待之前。
  3. 读取次数把后台刷新也算进去（期望 3、实为 4）：改按“不带取消信号的 1043 读取”数核实读数，全部读取另行断言并注明构成。
  4. 第一版给冲突提示加了一个“缓存写入时间”字段，用它决定回填哪一份；对应的两个变异（比较这个时间、核对缓存里的会员编号）都存活，是起不了作用的防御代码，删掉字段，简化成“缓存里是会员对象就用缓存”。
  5. 核实循环的“留在表单”分支漏了 `return`，设完提示后又进第二轮（15 条失败），补上。
  6. 再读期间的用例起初选的是“第二次读数是提交值”，按设计这正是“已保存”而不是未得出结论；改写为第二次读数是原值、缓存是第三方值，另加一条覆盖第二次是提交值。
  7. “载入最新值时缓存里是非会员对象”的回填场景不成立：页面的 `watch(data)` 会把那个对象回填进表单而报错，删掉这条用例，缓存不是会员对象的情况只在核实比较里覆盖。
- **未运行**：真实 API 联调 0 项；Chromium 通道未验证。

### [2026-12-07] 会员归档浏览器用例的运行与修正（FE-MEM-06）

- **环境**：Windows 11，提交 `b421ac0`；`PLAYWRIGHT_CHANNEL=msedge npx playwright test --workers=1`，开发服务器为 Vite，用例以 `page.route()` 拦截 `/api/**` 给模拟数据。
- **发现与修正**：第一、二遍各有 1 条失败——归档态对比度核对命中了会员卡上的同名徽标类（`.badge-muted`），改为限定到键值面板内、并按按钮自身底色测量（提交 `622fc58`、`92ecf97`）；第三遍在 `92ecf97` 上 50 项全过；第四遍前的两处测试修正在 `b421ac0`：对比度量测前 `page.emulateMedia({ reducedMotion: 'reduce' })`（`.btn` 的颜色有 0.12 秒过渡，切主题后立刻量会量到过渡中途值；过渡检查移到该用例全部对比度量测之后、只在已归档状态页做），`member-create.spec.ts` 的待处理横幅用例补 390×844 段（「去处理」链接折到第二行后仍可见可用、高度 ≥ 44px、无横向滚动）。
- **结果**：51 项通过 / 0 失败 / 0 跳过，49.8 秒（基线 43 + `member-archive.spec.ts` 6 + `design-system.spec.ts` 管理员态与待核实态 390 宽核对项各 1）；同一提交上 Vitest 182 项通过（20 个文件）、`npm run build` 通过。页面实现在视觉修正（`7943dac`、`ef08620`、`55d9263`、`e597f0f`、`481971c`）之后未再改动，修正只落在测试用例。
- **未运行**：真实后端联调（全部用例基于模拟应答）；Chromium 通道。

### [2026-12-07] 归档页待核实态视觉修正验证（FE-MEM-06）

- **环境**：同下一条（独立工作树、模拟响应、不连数据库）；本地布局测量脚本在 5190 端口短暂起 Vite 读取 Edge 计算样式，读完即关，不占 5173。
- **布局实测**：空闲（「归档档案」）/ 提交中（「正在归档…」）/ 待核实三态下，动作区列宽与「修改资料」宽度恒为 120px；1440 宽键值 dd 列恒 454px、1024 宽恒 38px（修正前在 52↔38 间抖动）；待核实与核实中的提示条按钮组宽度恒 256px（修正前 228↔256 位移）。390 宽待核实提示条高 176px（修正前 591px 竖排）、标题一行 21px、两个动作按钮折到第二行且各 120×44、无横向滚动。外壳横幅 1440 宽与修正前逐像素一致（高 60px、链接同行 x=1284）；390 宽「去处理」链接折到第二行、横幅高 79→126px，文字列反而更宽（182→298px）。
- **单元**：Vitest 182 项通过（20 个文件；`member-archive.test.ts` 同步新文案断言并新增恢复方向命名用例，共 14 项）。
- **构建**：`npm run build` 通过（含 `vue-tsc --noEmit`）。
- **浏览器用例（运行结果见 2026-12-07 的运行条目）**：`design-system.spec.ts` 补待核实态 390 宽核对项（提示条高度上限 200px、标题至多两行 ≤ 48px、「刷新核对」「重新归档」可见且 ≥ 44px、无横向滚动）。

### [2026-12-07] 会员归档与恢复 Web 入口验证（FE-MEM-06）

- **环境**：Windows 11，独立工作树（分支 `feat/web-member-archive`，基于 `e1e38a0`）；解释器与 Python 依赖来自主检出的虚拟环境，前端依赖在 `frontend/` 安装；全部用替身 Logic 与模拟响应，不连数据库。
- **路由替身**：`pytest tests/api` 68 项通过（基线 52 + 新增 16）。新增覆盖：`POST /{id}/status` 的请求体映射与 camelCase 输出（`active` / `archived` 参数化、BIGINT 编号）、422 的 `fields`（缺字段 / 非法字面量 / 类型不符 / 多余字段，进 Logic 前拒绝、`calls` 为空）、非法路径编号 422、401、403 message 透传、404、409 `InvalidState` 映射、503 `verify` 带 `recordId` 且 `requestId` 为 null（状态动作不带请求编号）、`/by-request/{request_id}` 不被 `/{id}/status` 吞。
- **单元**：Vitest 181 项通过（20 个文件，新增 `member-archive.test.ts` 13 项）。覆盖：管理员与前台 / 会员的入口可见性、详情面板内唯一主按钮、确认对话框两种文案与取消不提交、成功后详情缓存写入与列表按账号失效（提示、徽标、归档时间随之更新）、待核实（仍是原状态）后重新提交固定原目标、403 显示后端说明数据不变、404 重新拉详情按「没有找到」处理、503 `verify` 自动核实且命令只调用一次、核实等于原状态给两动作且「刷新核对」转成功、无 `recordId` 按本页编号核实、页面卸载后的迟到成功只写缓存 / 迟到失败不提示不动缓存、路由参数原地切换清空命令状态、在途命令返回后只写旧会员的缓存。
- **构建**：`npm run build` 通过（含 `vue-tsc --noEmit` 类型检查）。
- **浏览器用例（运行结果见 2026-12-07 的运行条目）**：新增 `member-archive.spec.ts` 6 项（归档确认与更新、已归档恢复、前台与会员无入口、结果未知自动核实、核实原状态两动作与重新提交、403 提示）与 `design-system.spec.ts` 详情页管理员态核对项 1 项（三种宽度布局、可见主按钮恰一个、按钮尺寸与互不重叠、对比度、reduced-motion）。
- **发现**：`ConfirmDialog` 常驻 DOM，未打开时取消按钮（主按钮样式）在 jsdom 里仍能被找到——详情页既有用例的主按钮计数因此多出 1；把对话框改为只随管理员视角渲染（前台与会员本就没有该操作）后计数恢复，Playwright 侧主按钮计数统一改用 `.btn-primary:visible`。

### [2026-12-07] 通知页浏览器用例的运行与修正（FE-NOTIFY-01～03）

- **环境**：Windows 11，独立工作树（分支 `feat/web-notifications`）。Playwright 1.57 用 Edge 通道（环境变量 `PLAYWRIGHT_CHANNEL=msedge`），命令 `npx playwright test --workers=1`；开发服务器是 Vite（`127.0.0.1:5173`），用例用 `page.route()` 拦截 `/api/**` 返回模拟数据，不连真实后端与数据库。
- **发现与修正**：失败均定位为用例问题，样式与页面实现没有改动。
  1. 第一遍 52 项通过 / 2 项失败（提交 `52390e6` 修正）：通知页布局用例的主按钮计数把常驻 DOM、未打开的确认对话框（共享组件 `ConfirmDialog`）的取消按钮也数了进去，Playwright 里改按 `.btn-primary:visible` 计数；「未读分页签请求 unreadOnly=true，无未读时显示空态」用例的拦截写法有误，改为单个拦截内按请求参数区分应答。
  2. 修正后重跑两遍均 53 项通过 / 1 项失败，失败都在「单条标记已读」用例：`click()` 之后、用例代码里切换模拟数据与列表重取有竞态，重取进 staleTime 后不再发请求；改为把切换放进触发那次请求的 `page.route` 回调里、`await route.fulfill(...)` 之后（提交 `b840d6b`）。
  3. 第三遍（提交 `4d61c7d` 后）52 项通过 / 2 项失败（提交 `4c875b4` 修正）：深色主题下 `.notice-item .btn-quiet` 对 `.sheet` 的对比度量得 3.97，低于 4.5，根因是量在了 `.btn` 基类 0.12 秒颜色过渡的中途——实测切主题后 5 毫秒为 1.98、52 毫秒为 3.15、81 毫秒为 6.98，过渡结束后稳定在 8.86，改为用例开头 `await page.emulateMedia({ reducedMotion: 'reduce' })` 关闭过渡后量稳定色值（`test.use({ reducedMotion })` 在 Playwright 1.57 + Edge 通道下没有生效，沿用文件里已有的 `emulateMedia` 写法）；`getByText('没有未读通知')` 同时命中空态标题（h2）与说明文字「还没有未读通知。」，标题是说明文字的子串，触发 strict mode violation，改为 `getByRole('heading', { name: '没有未读通知' })`。
- **经验**：前景或背景落在带过渡的元素上时，量测前先关闭过渡再取色值，否则会量到过渡中途的数值；这条对以后写对比度核对项同样适用。
- **结果**：最终一遍在提交 `4c875b4` 上全量 54 项通过 / 0 失败 / 0 跳过（51.3 秒，基线 43 项 + 本单元 11 项：`notifications.spec.ts` 9 项、`design-system.spec.ts` 通知页布局与对比度 2 项）。
- **未运行**：Chromium 通道未验证（本机只用 Edge 通道）；真实后端加数据库的联调待执行。

### [2026-12-06] 通知路由与通知页验证（FE-NOTIFY-01～03）

- **环境**：Windows 11，独立工作树（分支 `feat/web-notifications`，基于 `dev` 的 `87e63ef`）。后端 pytest（替身路由测试，不连数据库）；前端 Node、Vitest 4（jsdom）与 `npm run build`。
- **准备**：后端替身测试沿用 `tests/api` 模式：`FakeNotificationLogic` 记录调用断言参数传递（`unread_only`、分页、通知编号），`FakeRuntime` 替换 `App`，monkeypatch 环境变量后用 `TokenManager` 造 Bearer；编号边界（2^53+1 大数、`abc` / `01` / `0` / 负数 / 超上界等非法路径编号 → 422 `fields=["notification_id"]`）、401 / 403 / 404 / 503（`verify` 带原 `recordId`）与 naive datetime 按 UTC 输出都在断言里。前端 jsdom 没实现 `<dialog>`，`showModal` / `close` 打桩后测确认对话框；轮询用 `vi.useFakeTimers` 推进 30 秒断言第二次请求。
- **前端单元发现与修正**：`useUnreadCount` 首轮实现用了条件调用——把「查询库是否装配」放进 `enabled` 并在装配缺失时返回数据壳，但 `useQuery` 内部无条件调 `useQueryClient()`，enabled 挡不住装配缺失仍抛错；审计后改为生产代码无条件调用 `useQuery`（API 经 `useNotificationApi` 取用），装配缺失的场景不再存在于生产装配路径，外壳用例挂载 `App` 时补上 VueQueryPlugin 与不会被调用的通知 API 替身。替身的 `auth.actor` 用普通对象而不是 `ref`（组合式函数直接读 `auth.actor`）。
- **结果**：`pytest tests/api` 74 项通过（基线 52 + 新增 22）；Vitest 196 项通过（基线 168 + 新增 28：notifications-api 6、notifications-page 15、notifications-unread 7；`navigation.test.ts` 的会员已实现入口断言随通知页挂页更新）；`npm run build` 通过。Playwright 用例（`notifications.spec.ts` 9 项、`design-system.spec.ts` 通知页布局与对比度 2 项）的运行结果见 2026-12-07 条目。
- **遗留问题**：模拟响应验证，真实联调待执行。

### [2026-12-07] 功能清单格式契约检查（tests/contracts/test_feature_list.py）

- **背景**：功能清单 `docs/feature-list.csv` 由多条分支并行修改，此前一次更新八行时把「待验收」插在状态列后面而不是替换状态列，文件仍是 224 行 × 12 列，实际结果为状态没变、「验收要点」整段变成「待验收」、原「交付类别」的值被开发备注覆盖；当时的契约测试只核对文档章节引用，这类列错位、取值漂移和引用缺失都发现不了。
- **新增检查**：把检查逻辑写成纯函数（输入文件字节、返回问题描述），核对七组契约：字节层 UTF-8 BOM、无回车符、以换行结束；表头 12 列及顺序；每行 12 列且 ID 唯一、字母开头以数字结尾；「状态」「优先级」「交付类别」取值白名单（新增取值时同步改测试顶部的常量）；「关联ID」「依赖ID」按英文分号拆分后每个编号存在于本清单；「功能名称」「功能描述」「验收要点」非空且「验收要点」不得等于任何状态取值（专抓列错位）；同一模块的记录连续排列，模块隔段再次出现时报出再次出现的那一行。用例同时覆盖真实清单（应零问题）与构造的坏样本（应报出带行号、编号、列名与实际值的问题）。
- **未纳入**：模块内按编号递增排序一项暂不加：当前清单「基础」模块块内编号不递增（SYS-01～SYS-06 之后是 UI-02），按「清单现状不满足的检查不硬加」处理，待清单排序整理后再补。
- **验证**：Windows 11，独立工作树（分支 `test/feature-list-contract`，基于 `e1e38a0`），解释器为项目虚拟环境。`python -B -X utf8 -m unittest discover -s tests/contracts -p "test_*.py"` 19 项通过（既有 9 项 + 新增 10 项；该命令只收集 `unittest.TestCase` 风格，两个 SQL 契约文件为函数风格、不在此计数）；`python -B -m pytest tests/contracts -q` 22 项通过（既有 12 项 + 新增 10 项）；`test_backend_contracts.py` 单独运行 9 项通过；`python -B -X utf8 -m src.cmd.test unit` 949 项通过、100 项按 MySQL 标记排除。CI 后端任务执行的就是最后这条命令，其内部从仓库根运行 pytest（`-m "not mysql"`），新文件按 `unittest.TestCase` 风格编写，两种运行方式都能收集。事故形态自检：把八行真实记录按「状态列后插入待验收、去掉最后一列」改写进清单后，新检查报出 24 条问题（每行三条：交付类别取值不在白名单、验收要点等于状态取值、关联ID 引用不存在的编号），每条带行号、编号、列名与实际值；还原后工作区只余本次新增文件。模块归组自检：把清单里「测试」模块的一行挪到「会员」模块块前，报出一条「第 217 行（ID TEST-01）的模块「测试」此前已出现过，同一模块的记录应连续排列」。提交前对本地各特性分支工作树的清单运行同一函数，全部零问题，这些分支的现状都能通过这项检查。

### [2026-12-06] 会员归档恢复与 CLI 会员菜单验证（MEM-01～04、MEM-06）

- **环境**：Windows 11，独立工作树（分支 `feat/member-archive`，基于 `87e63ef`）；解释器为项目虚拟环境；单元与 CLI 用例本机运行，MySQL 集成用例在专用测试环境（labs）的 MySQL 上运行。
- **单元**：`python -m unittest tests.unit.db.test_member_repo tests.unit.test_member_service tests.unit.test_member_logic`，106 项通过（新增 service `SetMemberStatusTest` 8 项、repo `SetStatusTest` 4 项并删除占位用例、logic `SetMemberStatusTest` 6 项）。覆盖：管理员归档与恢复的参数与返回、前台教练会员（含档案关联的会员本人）被拒、编号与状态值在触库前校验、同状态幂等返回、UPDATE 三列绑定与按主键回读、恢复绑定空归档时刻、行消失抛 `StorageError`、事务带 record_id、方向日志、业务异常不记日志。
- **CLI 交互**：新建 `tests/unit/test_member_cli.py` 17 项通过（Mock 用例入口 + 模拟输入）。覆盖：建档打印请求编号（标准小写 UUID）与会员编号、空姓名重输、确认不通过不调 Logic、详情与查询入口提示行、列表筛选跨页保持、会员角色免问编号、修改先展示当前值、归档与恢复两条流、菜单按角色可见项与连续编号。
- **菜单与合同核对**：`tests/unit/test_menu_operations.py` 17 项、`tests/contracts` 12 项、`pytest tests/api/test_members.py` 30 项通过——会员 Web API 回归不受影响（本单元不改 `src/web`）。
- **MySQL 集成**：`tests/integration/test_member_profile.py` 新增 5 项（文件共 9 项）：归档写入满足 `ck_members_archive_state` 且恢复清空、非管理员与非法输入在真实库上被拒且不落库、归档前后预约卡课包收款逐行一致、两线程并发归档与改资料无死锁无丢失更新、重复归档归档时刻不刷新。专用测试环境按 `-k member_profile` 子集运行：首次对 `1bc2562` 跑 8 过 1 败，修正 seed 后对 `e3d2690` 重跑 **9 项全部通过**（`bash /tmp/gym-audit-run.sh <提交> <标签> mysql '-k member_profile'`，约 80 秒，报告落盘服务器报告目录）。已知基线 `test_mysql_cli_reaches_login_and_exits` 不在本子集，不受影响。
- **发现与修正**：仓储替身的行工厂补了状态与归档时刻参数（归档用例要预置 archived 行）；logic 替身补 `set_member_status` 记录调用；测试里生成归档时刻的断言改用「提交前后区间」而不是替身时钟（服务层 datetime 为方法内局部导入，patch 模块属性打不中）；预置课次的 INSERT 漏了 `course_sessions.capacity`（非空无默认列），首次 labs 运行触发 MySQL 1364 使关联数据保留用例失败，补 `capacity=1` 后通过——教训：本机跑不了 MySQL 时，seed 的每条 INSERT 要逐列对照建表语句里的非空无默认列。


### [2026-12-03] 合并统计实现与示例后的验证

- **环境**：Windows，Python 3.10.20，pytest 8.4.2，SQLAlchemy 2.0.58，tzdata 2026.6；隔离依赖目录运行，不连接数据库。
- **范围**：PR #32 的统计模型、服务、测试和文档，合并 PR #35 的示例整理；最终只保留 `examples/statistics_demo.py`，删除不含骨架的单文件重复实现。
- **结果**：`python -m pytest tests/unit/test_equipment_measurement_statistics.py -q` 为 10 项通过；后端合同检查 9 项通过；`python -B -X utf8 -m examples.statistics_demo` 输出与固定数据预期一致；`git diff --check` 通过。
- **未运行**：labs 真实 MySQL 全套测试尚未执行。当前环境没有项目发起人提供的 labs 地址和凭据；数据库测试结果应在推送前补入本文件，文件路径与提交号以最终推送版本为准。

### [2026-12-01] 会员资料修改页第四轮审计修正的验证（PR #31）
- **环境**：Windows 11，同一独立工作树（分支 `feat/frontend-member-edit`，在第五轮及其复核补充的 `5b64145` 之上追加本轮修正）。Node 25.2.1、Vitest 4.1.12（jsdom），Playwright 1.57 用 Edge 通道；浏览器测试照旧先起 `npm run dev`、跑完按 PID 停掉并确认 5173 端口释放。
- **准备**：核实期间让页面自己的详情查询后台刷新（`queryClient.refetchQueries`，刷新前等 5 毫秒）并把指定的值写进缓存，核实 `GET` 用 `deferred` 扣住、稍后放行另一个读数，造出“缓存与核实读数不同”；未得出结论的用例把 `getMember` 替身之后的重新取数扣住不返回——确认离开时的失效发生在跳转之前，页面自己的详情查询有订阅者，重新取数一返回失效标记就被清掉。
- **前端单元**：`npx vitest run`，20 个文件 268 项通过、3 项 `it.todo`（基线 261；`member-edit-page` 86 → 93）。改写 2 条：核实期间后台刷新写入提交值 B 而核实读到 A → 路由到详情、标记被读到、缓存仍是 B、详情键被失效（页面仍挂着时失效会立刻触发重新取数并清掉标记，所以核对 `invalidateQueries` 的调用）；“正在确认…”用例（`PUT` 以非 `ApiError` 结束）改为核实 `GET` 扣住，断言按钮文字与禁用、路由仍在修改页，放行取回提交值后再断言回详情与标记。新增 7 条：缓存写入第三方值 → 冲突提示并“载入最新值”回填顾清清；缓存写入原值而核实读到提交值 → 仍提示“保存没有成功”、留在表单、不留标记；缓存被写入不是会员对象的值 → 退回核实读数、视为已保存回详情；未得出结论时点“返回详情”确认放弃、点侧栏确认放弃、换会员确认放弃各让原会员的详情键与列表键 `isInvalidated` 为 true、数据仍是保存前的值、`updateMember` 只调用一次；打开确认又“继续修改” → `invalidateQueries` 没有被调用、仍在未得出结论态、`getMember` 仍只调用两次。
- **变异核对**：第六轮新增 6 个变异，各自改回旧逻辑后跑 `member-edit-page` 与 `member-detail-page`（文件改回后 sha256 核对），全部被抓：`verify` 不用缓存里的观察值（3）、不看写入时间（7）、用缓存值不校验是会员对象（1）；确认离开时不失效缓存（3）、对话框关掉时也失效（2）、任何阶段确认离开都失效（6——换会员用例里多出一次对原会员的重新取数，422 与核实 404 的“不失效”用例抓到）。第五轮的 18 个变异重跑仍全部被抓。
- **前端构建**：`npm run build`（`vue-tsc --noEmit` 加 `vite build`）通过。
- **前端浏览器（模拟响应）**：预起 `npm run dev`，`PLAYWRIGHT_CHANNEL=msedge npm run test:e2e -- --workers=1`，52 项通过；跑完按 PID 停掉，5173 只剩 TIME_WAIT。本轮没有改动浏览器用例，重跑确认页面改动没有破坏既有流程。
- **发现与修正**：
  1. 第一版把缓存值直接赋回 `let view: unknown`，`vue-tsc` 报后续 `canonicalMemberInput(view)` 等四处参数是 `unknown`（赋值后类型收窄丢失）；改为新的 `const observed = isMemberView(cached) ? cached : view`，后续只用 `observed`。
  2. 四条新用例一开始直接断言详情键 `isInvalidated` 为 true，实际为 false：这些失效发生在页面仍挂载时（确认离开的回调里、回详情跳转之前），页面自己的详情查询有订阅者，失效立刻触发重新取数并把标记清掉；确认离开的三条把重新取数扣住（`getMember` 替身之后的调用返回挂起的 Promise）后标记留得住，“已保存”那条改核对 `invalidateQueries` 的调用。
  3. 测试里 `page.get('dialog').exists()` 过不了类型检查（`get` 的返回类型去掉了 `exists`），改用 `find`。
- **未运行**：真实 API 联调 0 项；Chromium 通道未验证。


### [2026-12-01] 会员资料修改页第三轮审计修正的验证（PR #31）
- **环境**：Windows 11，同一独立工作树（分支 `feat/frontend-member-edit`，在第四轮的 `09cc6ad` 之上追加本轮修正，复核后再补 4 条单元用例）。Node 25.2.1、Vitest 4.1.12（jsdom），Playwright 1.57 用 Edge 通道；浏览器测试照旧先起 `npm run dev`、跑完按 PID 停掉并确认 5173 端口释放。
- **准备**：挂载夹具把 `reactive({ actor })` 暴露为 `harness.auth`，用例直接改 `actor`（置 `null` 模拟接口适配在登录失效时清掉会话，换成另一个账号模拟换账号），前一种再 `queryClient.clear()` 对齐 `clearPrivateState`；列表缓存先 `setQueryData(['members', '3'], …)` 放一条，失效与否才观察得到（失效只作用于已存在的查询）；“第一次回详情迟迟没结束”用 `vi.spyOn(router, 'push')` 把去详情路径的跳转挂起在 `deferred` 上，其他跳转照常，用例决定各自何时、以成功还是失败结束；“缓存被别的查询写过”用 `queryClient.refetchQueries` 让页面自己的详情查询在 `PUT` 在途或核实时后台刷新，刷新前等 5 毫秒——写入时间按毫秒记，不等的话可能落在同一毫秒里比较相等。
- **前端单元**：`npx vitest run`，20 个文件 261 项通过、3 项 `it.todo`（基线 244；`member-edit-page` 70 → 86，`member-detail-page` 13 → 14）。`member-edit-page` 新增 16 条：保存中会话被清空、跳转登录页前 `PUT` 成功——详情条目不被重建、列表失效调用照旧、无标记、不跳转；换账号后成功只失效（页面仍挂着时详情查询有订阅者，失效会立刻触发重新载入并清掉失效标记，所以核对 `invalidateQueries` 的调用）；换会员确认挂起时保存成功——确认被收掉、导航中止、自动回详情，回详情被守卫中止时没有残留对话框、表单恢复；第一次回详情迟到以失败结束不清掉第二次保存的标记（两次跳转都挂起，先让第一次失败，再放行第二次，详情页仍能读到标记）；换会员后 `PUT` 网络错误 / 2xx 畸形响应 / 核实请求失败 / 核实畸形响应各让原会员的详情与列表键 `isInvalidated` 为 true，`updateMember` 只调用一次、不再为核实取原会员，新会员页面无提示；核实被拒绝（404）不失效；`PUT` 在途时后台刷新写入别的值，成功后缓存仍是刷新值且详情被失效、照常回详情留标记；核实时后台刷新写入已提交值而核实读到原值，缓存仍是刷新值且被失效；`PUT` 在途时刷新写过、核实取回提交值时以核实发出前的时间为准照常写入（详情不再失效）；复核后补 4 条——`PUT` 以接口适配之外的异常（`updateMember` 替身抛 `TypeError`）结束时同样转入核实：发 `GET`、不重发 `PUT`，核实取回提交值后照常回详情留标记；换会员后 `PUT` 以它结束同样让原会员的详情与列表键 `isInvalidated` 为 true、不核实、新会员页面无提示；核实 `GET` 以它结束时进入“未得出结论”态（保存禁用、输入只读、再提交不发 `PUT`）；换会员后核实 `GET` 以它结束同样让原会员缓存失效。改写 2 条：422 后不失效；核实请求失败后失效。`member-detail-page` 的 `clearMemberSaved` 用例改为凭证口径（自己的凭证清自己的；之后又一次保存留下新标记后旧凭证清不掉；标记被读掉后再留的新标记也不受旧凭证影响），另加 1 条。
- **变异核对**：18 个变异各自改回旧逻辑后跑 `member-edit-page` 与 `member-detail-page`（文件改回后 sha256 核对），全部被抓：`owns` 不看登录账号（2）、只在会话被清理时算不拥有（1）；回详情前不收掉换会员确认（1）；`clearMemberSaved` 不认凭证（3，含详情页 2 条）、`markMemberSaved` 复用旧凭证（2）、不落在详情页时不清标记（5）；`submit` 失败路径未知时不失效（1）、明确拒绝时也失效（1）、`submit` 2xx 畸形不失效（1）、`verify` 失败路径不失效（1）、明确拒绝时也失效（1）、`verify` 2xx 畸形不失效（1）、`expireCache` 不失效列表（4）；`syncCache` 不看缓存写入时间（2）、`verify` 不重新记写入时间（2）、`PUT` 发出前不记写入时间（6）；`submit` 失败路径只看 `isUnknownOutcome`、非 `ApiError` 不算未知（2）、`verify` 失败路径把非 `ApiError` 当作明确拒绝（2）。
- **变异抽查**：另抽 10 处变异，9 处被用例抓住；存活的 1 处是 `submit` 失败路径里去掉 `|| !(error instanceof ApiError)`（非 `ApiError` 不算未知），96 条用例全过——“接口适配之外抛出的异常按结果未知处理”在仍拥有与换会员后两条路径上都没有用例钉住，补上前两条用例后该变异被抓（两条都失败）。同一规则在 `verify` 失败路径上也没有用例钉住（把非 `ApiError` 当作明确拒绝的变异存活），一并补了后两条。
- **前端构建**：`npm run build`（`vue-tsc --noEmit` 加 `vite build`）通过。
- **前端浏览器（模拟响应）**：`PLAYWRIGHT_CHANNEL=msedge npm run test:e2e -- --workers=1`，52 项通过（`npx playwright test --list` 同为 6 个文件 52 项）；本轮没有改动浏览器用例，重跑确认页面改动没有破坏既有流程；复核后只补单元用例与文档（源码未改），没有再跑。
- **发现与修正**：
  1. 第一版把 `syncCache` 的“不写”分支合并成只调 `expireCache`，成功写入时列表缓存不再失效（既有用例“`PUT` 返回 200 … 列表查询被失效”抓到）：列表缓存的失效与写入与否无关，改回无论如何都失效，只有详情键按归属与写入时间决定写还是失效。
  2. “换账号后成功只失效”“后台刷新写入别的值”两条用例一开始断言详情键 `isInvalidated` 为 true，实际为 false：页面仍挂在 1043 的修改页上，详情查询有订阅者，失效立刻触发重新载入并把标记清掉；改为核对 `invalidateQueries` 对详情键的调用。换会员与卸载的用例里详情键没有订阅者，`isInvalidated` 仍可直接断言。
  3. “`verify` 不重新记写入时间”的变异先被另一条既有用例抓到（“重新确认”后多出一次重新载入），为本轮补的那条用例最初断言 `isInvalidated` 为 false，在同一次重新载入之后两种实现都成立；改成断言详情键没有被失效后才抓到。
- **未运行**：真实 API 联调 0 项；Chromium 通道未验证。


### [2026-12-01] 会员资料修改页第二轮审计修正的验证（PR #31）
- **环境**：Windows 11，同一独立工作树（分支 `feat/frontend-member-edit`，在第三轮的 `94a7db6` 之上追加本轮修正）。Node 25.2.1、Vitest 4.1.12（jsdom），Playwright 1.57 用 Edge 通道；浏览器测试照旧先起 `npm run dev`、跑完按 PID 停掉并确认 5173 端口释放。
- **准备**：挂载替身加 `queryClient` 选项，第二次挂载沿用第一次的查询缓存（真实应用里同一个 `QueryClient` 伴随整个会话），用来造“确认离开后再进同一会员保存”的迟到响应；加第二名会员 `BOB`（1044）与按编号返回的 `getMember` 替身，用来换到另一名会员的修改页；路由换会员的用例要等守卫的 Promise——先 `router.push`，断言路由没变、对话框已出现，点按钮后再 `await` 那个跳转。“取消在途查询期间登录失效”用 `vi.spyOn(queryClient, 'cancelQueries')` 的替身在返回前跳到 `login` 并 `queryClient.clear()`；替身跨两轮事件循环，提交后要多刷几轮（`settle()`）再断言，否则断言跑在替身完成之前（第一版就在这里误判：`getQueryData` 读到的是清理之前的旧条目）。
- **前端单元**：`npx vitest run`，20 个文件 244 项通过、3 项 `it.todo`（基线 232；`member-edit-page` 58 → 70）。改写 4 条（`PUT` 在途时换到另一名会员、`PUT` 在途时确认离开后成功、核实中确认离开后取回第三方值 / 提交值：原来断言“缓存仍写到原会员的键”，现在断言不写缓存、原会员的详情键 `isInvalidated` 为 true、数据仍是保存前的值、不留标记、不跳转，换会员的那条先弹“已发出”正文的确认，“放弃”后表单重置并回填新会员）。新增 12 条：经“返回详情”确认放弃后 `PUT` 成功同样只失效（路由仍带同一编号，提交记录不会被路由重置清掉，只能靠卸载标记拦）；换会员后 `PUT` 被拒绝（422）、核实取回第三方值、核实请求失败三种结果都不带到新会员的页面（无提示、输入可用、不脏）；迟到的 `PUT` 1 不盖掉 `PUT` 2 的缓存；取消查询期间登录失效后 `getQueryData` 为 `undefined`；回详情的跳转抛错 / 被守卫中止时标记已清、输入可用、保存按钮因不脏禁用、绿条说明、之后点“返回详情”不弹确认；有脏草稿换会员先确认、“继续修改”留在原页且草稿不动、“放弃”后重置回填、`updateMember` 全程未被调用；不脏时直接放行并回填；新会员资料仍在缓存且未过期（测试用 `staleTime: 30_000` 对齐应用）时直接回填、不发请求；回详情跳转未完成时换会员直接放行，跳转随后失败也不把新会员的离开确认关掉。
- **变异核对**：24 个变异各自改回旧逻辑后跑 `member-edit-page`（文件改回后 sha256 核对），23 个被抓：`owns` 忽略卸载（2 条失败）、忽略提交被替换（6）、写缓存不看归属（8）、不拥有时也不失效（6）、`submit` 成功路径 / 核实取回提交值 / 取回第三方值后不查归属（5 / 1 / 1）、核实冲突分支直接写缓存（2）、`submit` / `verify` 失败路径不查归属（各 1）、跳转不包 `try/catch`（2）、不落在详情页时不清标记（4）、不恢复表单（2）、不检查是否落在详情页（4）、恢复时不回填（2）、没有路由更新守卫（5）、更新守卫直接放行（5）、换会员不重置（6）、重置时不清提交记录 / 原值与输入 / 提示与阶段 / `leaving`（6 / 6 / 5 / 1）、更新守卫不看 `leaving`（1）。未被抓的 1 个是“重置改成 pre-flush watch”：`watch(data)` 的回填在同一轮刷新里排在重置之后，行为相同，属等价变异；保留 `flush: 'sync'` 是为了顺序有保证，不靠刷新队列里同 `id` 任务的插入次序。
- **前端构建**：`npm run build`（`vue-tsc --noEmit` 加 `vite build`）通过。
- **前端浏览器（模拟响应）**：`PLAYWRIGHT_CHANNEL=msedge npm run test:e2e -- --workers=1`，52 项通过（`npx playwright test --list` 同为 6 个文件 52 项）；本轮没有改动浏览器用例，重跑确认页面改动没有破坏既有流程。
- **发现与修正**：
  1. 第一版重置没有复位 `leaving`：回详情的跳转还没完成时换会员，`leaveAsSaved` 的续体因不再拥有提交而直接返回，新会员的草稿从此离开不确认；补 `leaving = false` 并加用例（变异 M23 / M24 各抓 1 条）。
  2. `owns` 只判 `attempt === current` 的变异一开始没被抓到：卸载用例都经侧栏去列表，`memberId` 消失时路由重置本来就清掉了 `attempt`；补“经‘返回详情’离开”的用例后抓到。
- **未运行**：真实 API 联调 0 项；Chromium 通道未验证。


### [2026-11-30] 器械与体测统计纯计算验证

- **环境**：Windows，Python 3.10.20，pytest 8.4.2。项目声明的完整虚拟环境依赖未在当前机器安装，单元测试使用隔离的依赖目录运行。
- **准备数据**：4 台器械覆盖可用、维修中和报废状态，分布在“力量区”和“有氧区”；2 条维修记录各覆盖未完成和已完成；4 条体测记录覆盖 2 名会员、乱序输入、缺体脂和单条记录。
- **执行与期望**：器械总数为 4，可用 2 台，维修中 1 台，报废 1 台，可用率 50.00%，维修解决率 50.00%，位置分组稳定；会员 7 按时间排序后体重从 80.00 kg 变为 75.00 kg，首末任一体脂为空时变化为 `None`；会员 8 只有一条记录，身高和体重变化为 `None`。
- **结果**：`python -m pytest tests/unit/test_equipment_measurement_statistics.py -q`，10 项通过；`python -B -X utf8 -m examples.statistics_demo` 输出与上述结果一致。
- **边界与失败**：空器械列表返回零值和未定义百分比；空体测列表返回零记录和空会员元组；重复器械、重复体测、维修指向范围外器械、非法器械状态、维修完成字段不成对和体测时刻缺时区均抛 `InvalidInputError`；体脂首末均存在时计算差值；UTC 20:00 的测量时刻按上海门店时区显示为次日 04:00。
- **未运行**：未连接 MySQL，未验证真实器械查询和体测授权数据接入；未运行项目完整 pytest 套件，因为当前机器缺少项目声明的完整测试环境。

### [2026-11-30] 会员资料修改页审计修正的验证（PR #31）
- **环境**：Windows 11，独立工作树（分支 `feat/frontend-member-edit`，基于 dev 的 `01369c5`，在 `a49585b` 之上追加本轮修正）。Node 25.2.1、Vitest 4.1.12（jsdom），Playwright 1.57 用 Edge 通道（`PLAYWRIGHT_CHANNEL=msedge`）；浏览器测试先起 `npm run dev`（等到 `Local:` 就绪行），跑完按 PID 停掉并确认 `netstat -ano | grep :5173` 没有 `LISTENING`。
- **准备**：修改页的挂载替身新增两条命名路由（`login` → `/login`、`unavailable` → `/service-unavailable`）用来验证全局跳转不弹离开确认；“确认离开后迟到的响应”用例改为经根模板里的侧栏链接去 `/front/members`（那条路由没有 `memberId` 参数，离开后路由参数确实消失；原来回详情路径 `/front/members/:memberId` 时参数还在，实时读到的查询键与提交时记下的键相同，区分不出读错键）；“跳转没落在详情页”用 `router.beforeEach` 把详情路径改向列表来模拟守卫重定向；“写缓存前取消在途查询”用 `vi.spyOn(router, 'push')` 让在途的 `GET` 在写缓存之后、页面卸载之前返回旧值；核实未得出结论时输入只读，VTU 的 `setValue` 不作用在禁用元素上，模拟“用户改回原值”要手动 `dispatchEvent(new Event('input', { bubbles: true }))`。
- **前端单元**：`npx vitest run`，20 个文件 232 项通过、3 项 `it.todo`（基线 217；`member-edit-page` +14、`member-detail-page` +1）。新增覆盖：有草稿时后台刷新以网络错误失败保留表单与草稿、上方提示“会员资料刷新失败”与“重试”（提示在表单上方、重试成功撤掉、草稿不动）、刷新 404 按“没有找到这名会员”；核实 `GET` 也失败或响应体不是会员对象时进入未得出结论态（保存按钮禁用、输入只读、再提交不发 `PUT`、“重新确认”可用，得出“没有保存”后恢复）；比较基准是提交时记下的原值（原值 A、提交 B、核实失败、改回 A、后台刷新回填 C、重新确认取回 C → 冲突提示 + “载入最新值”）；写缓存前取消在途查询；`PUT` 在途时换到另一名会员的修改页 / 确认离开后 `PUT` 成功 / 核实中确认离开后取回第三方值或提交值，缓存都写到原会员的键、`['member', '3', undefined]` 不被写入、标记属于原编号、不再跳转；跳转没落在详情页时 `takeMemberSaved` 为 false；对话框正文草稿态与保存中 / 核实中 / 未得出结论态各一条、未得出结论且不脏时仍确认；`to.name` 为 `login` / `unavailable` 时直接放行；`clearMemberSaved` 只清同名会员的标记。
- **变异核对**：15 个变异各自改回旧逻辑后跑 `member-edit-page` 与 `member-detail-page` 两个文件，全部被抓（文件改回后 sha256 核对）：刷新失败仍用替换式错误态（1 条失败）、不显示刷新失败提示（1）、对话框正文不区分（3）、写缓存前不取消在途查询（1）、成功路径 / 标记与详情路径 / 核实与冲突分支读实时路由参数与查询键（3 / 2 / 2）、跳转不落在详情页时不清标记（1）、核实失败回到 `idle`（4）、未得出结论态 `submit` 不拦（1，`updateMember` 被调 2 次）、输入不只读（2）、比较基准读实时原值（1）、全局跳转仍弹确认（1，超时）、未得出结论且不脏时离开不确认（1）、`clearMemberSaved` 清任何标记（1）。其中三个变异第一版没被抓到，都是用例的窗口没对上：去掉 `cancelQueries` 时页面卸载本身会取消在途查询（`queryFn` 读了 `signal`），迟到的旧值不会写进缓存，改为让旧值在写缓存之后、卸载之前返回；核实分支读实时查询键时离开到详情路径参数还在（见「准备」）；`clearMemberSaved` 的用例在详情页测试文件里，变异脚本只跑了修改页文件，改为两个文件一起跑。变异下另见用例间状态泄漏：前一条用例在消费自己留下的一次性标记之前断言失败时，后一条用例会读到这个标记而连带失败（只在变异下出现）。
- **前端构建**：`npm run build`（`vue-tsc --noEmit` 加 `vite build`）通过。
- **前端浏览器（模拟响应）**：`PLAYWRIGHT_CHANNEL=msedge npm run test:e2e -- --workers=1`，52 项通过（`npx playwright test --list` 同为 6 个文件 52 项：`design-system` 18、`member-create` 8、`member-edit` 8、`member-detail` 6、`members-list` 6、`shell` 6）；本轮没有新增或改动浏览器用例，离开确认用例断言的仍是草稿态文案“返回后这次修改不会保存。”。
- **发现与修正**：
  1. 原有用例「核实 GET 返回缺状态与时间字段的对象」断言的是核实失败后仍可编辑，与审计修正（未得出结论态禁用保存、输入只读）相反，按新行为改断言；「核实比较基准」用例里“用户改回原值”在未得出结论态下实际做不到（输入只读），用程序化事件模拟，只为验证比较基准不随表单回填而变。
  2. 提示条与表单的先后关系断言第一次写反了方向（`compareDocumentPosition` 的调用方与参数），改为 `alert.compareDocumentPosition(form)`。
- **未运行**：真实 API 联调 0 项；Chromium 通道未验证。


### [2026-11-30] 会员资料修改页验证（FE-MEM-03）
- **环境**：Windows 11，独立工作树（分支 `feat/frontend-member-edit`，基于 `feat/frontend-member-create` 开发，PR #30 合并后 rebase 到 dev 的 `01369c5`，计数为 rebase 并追加本轮修正后的实测）。Node 25.2.1、Vitest 4.1.12（jsdom），Playwright 1.57 用 Edge 通道（`PLAYWRIGHT_CHANNEL=msedge`）；浏览器测试先在另一终端启动 `npm run dev`（等到 `Local:` 就绪行），跑完后停掉并用 `netstat -ano | grep :5173` 确认端口释放。
- **准备**：页面单元测试沿用建档页的挂载方式（`createMemoryHistory` + `RouterView`，`provide` `memberApiKey`（`getMember` / `updateMember` 的 `vi.fn()`）与应用上下文替身），根模板多放一个指向会员列表的链接代替侧栏入口；权限守卫用例走真实的 `createAppRouter`，经 `createAuthStore` 登录后 `router.push`；浏览器测试用 `page.route()` 拦截 `/api/members/<编号>`，按 `route.request().method()` 区分 `GET`（载入、核实）与 `PUT`（保存），`PUT` 的请求体从 `postDataJSON()` 读出核对。
- **前端单元**：`npx vitest run`，20 个文件 217 项通过、3 项 `it.todo`（基线 168；新增 `member-edit-page` 44 项通过与 3 条 `it.todo`，`member-validation` +2、`members-api` +1、`member-detail-page` +2。2026-12-07 第八轮审计修正时按 `a49585b` 的原始输出核对：当时实为 44 通过 + 3 todo，合计 47）。覆盖：载入与回填、404 与按角色返回、加载失败重试、非法编号不发请求、前端校验与规范化提交、保存中与成功（缓存写回、列表失效、一次性标记）、422 行内与表单级、403 / 404、网络错误与 503 `verify` 自动核实的三个结论、“载入最新值”与冲突态再保存、401 / 503 `exit` 全局处理、权限守卫、离开确认与焦点归还；本轮补的响应体校验 2 项。
- **变异核对**：分别去掉 `PUT` 响应体校验与核实 `GET` 响应体校验，对应用例各失败 1 项（去掉 `PUT` 校验时另一条用例因前一条中途失败、没消费掉自己留下的一次性标记而连带失败，属用例间的状态泄漏；修正后的代码里每条用例都消费了自己的标记）。写用例时发现：核实 `GET` 返回 `{ id }` 这种缺姓名的值，旧代码会在 `canonicalMemberInput` 里抛 `TypeError` 落到同一个“核实失败”分支，单测抓不到缺口；换成缺状态与时间字段、姓名是提交值的对象，旧代码会把它当作已保存并跳回详情页，用例才能区分。
- **前端构建**：`npm run build`（`vue-tsc --noEmit` 加 `vite build`）通过，修改页是独立的懒加载块。
- **前端浏览器（模拟响应）**：`PLAYWRIGHT_CHANNEL=msedge npm run test:e2e -- --workers=1`，52 项通过（基线 43；新增 `member-edit.spec.ts` 8 项与 `design-system.spec.ts` 修改页布局 1 项）：从列表进详情再进修改页（详情与修改页共用一次 `GET`）、保存成功回详情页提示一次“资料已保存”且刷新后消失、422 字段错误行内显示与修正后重提、503 `verify` 与网络中断后自动核实的三种结论、“载入最新值”回填、离开确认（页面链接与浏览器后退）；修改页 1440 / 390 宽无横向滚动、一个 `h1` 与一个主按钮、控件 ≥ 44px、上下文行在必填说明上方、字段“标签 → 帮助 → 输入”上下排布、表单纸 ≤ 640，字段说明 / 错误行 / err 与 warn 提示条 / 上下文行与号牌在浅色与深色下对比度 ≥ 4.5:1。
- **发现与修正**：
  1. 浏览器测试第一版三处失败都是用例写法：提示条 `toHaveText` 要的是整块文字（含“载入最新值”按钮），改对着 `.notice__body` 断言；布局核对把提示条写在上下文行下方，实际它在表单最上方，改断言方向；离开确认用例在历史记录只有一条时调 `page.goBack()` 不会导航，拆成“页面链接”与“浏览器后退（从详情进入）”两条。
  2. 修改页对 `PUT` 与核实 `GET` 的 2xx 响应体没有校验（PR #30 给建档页补同类修正时顺带核对发现）：空响应体会被写进详情缓存并当作已保存跳回详情页，核实返回形状不对的值会被拿去比较、写缓存或回填。补 `isMemberView` 校验与 2 项单测。
- **未运行**：真实 API 联调 0 项；Chromium 通道未验证。

### [2026-12-08] 日志页全量回归（FE-LOG-04 修正收尾）

- **环境与提交**：Windows 11，独立工作树（分支 `feat/web-logs` @ `43da723`，日志页全部修正提交后），全量用例集统一运行后回填数字。
- **命令与结果**：`pytest tests/api` 77 项通过（后端未改，项数不变）；`npm test`（Vitest，jsdom，`TZ=Asia/Shanghai`）190 项通过（21 个文件，日志功能域新增 22 项）；浏览器用例（Playwright，模拟响应）52 项通过、0 失败（基线 43，日志功能域新增 9：`logs.spec.ts` 8 项、`design-system.spec.ts` 日志页布局 1 项），耗时约 57 秒。

### [2026-12-07] 日志页视觉修正的量测取证与过滤运行（FE-LOG-04 修正轮）

- **环境**：Windows 11，独立工作树（分支 `feat/web-logs` @ `f3a9dfd`）。临时开发服务器固定端口 5207（`node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5207 --strictPort`，用完 `taskkill` 并 `netstat` 确认释放）；量测与截图脚本（Edge 通道，`page.route()` 拦截快照与条目接口，深色主题在导航之后经 `page.evaluate` 设置并等 400ms——`addInitScript` 里设置对首屏不生效）。
- **取证方式**：本轮验收以量测数字为准，截图只存档、不作为验收依据：三个宽度 × 两个主题，覆盖状态一（展开长调用帧条目：整页与表格的 `scrollWidth` / `clientWidth`、帧右缘与展开块内容盒右缘、帧高与行数）、状态二（快照键值栅格的计算列宽、三个值的高与 `getClientRects().length`、标签左缘）、状态三（键盘：`outline-style` / `outline-offset` / `:focus-visible`、回车与空格后的 `aria-expanded`、`scrollY` 不变）。
- **量测结果（要点）**：390 宽展开后表格 356/356、帧右缘 293 = 展开块内容盒右缘（修正前 381/409 对 356，溢出被裁）；1440 / 1024 帧高 22.5 单行（1024 第二帧 45，路径超值列宽折两行）；1440 / 1024 快照键值 `96px 812px` / `96px 396px`、值高 24 各一行（96px 标签列在 1024 不引起折行，按裁定保留）；390 快照键值单列、值高 24 各一行、标签左缘一致；键盘聚焦 `solid / -2px / :focus-visible=true`，回车展开、空格收起，`scrollY` 前后不变。
- **过滤运行**：起固定 5173 端口跑 `tests/e2e/logs.spec.ts` 8 项通过、`design-system.spec.ts -g 日志` 1 项通过（Playwright 退出码 0）；Vitest 190 项通过（21 个文件，`logs-page` 补键盘展开 1 项）；`npm run build` 通过；`pytest tests/api` 77 项通过（不改 Python，项数不变）。全量用例集未随本轮运行。
- **发现与修正**：量测脚本的初版把深色主题放在量测之后设置，截图文件名与实际主题不符，重写为先设深色再量；`getClientRects().length` 对块级元素恒为 1，调用帧是否折行改以高度判断（22.5 单行 / 45 两行）。

### [2026-12-07] 管理员日志浏览验证（FE-LOG-04）

- **环境**：Windows 11，独立工作树（分支 `feat/web-logs`，基于 dev 的 `87e63ef`）。后端 Python + pytest（`tests/api` 替身路由测试）；前端 Node 25、Vitest 4（jsdom，`TZ=Asia/Shanghai` 固定）；浏览器用例只编写未执行（需先起开发服务器，按本笔记 2026-11-30 条目的教训不随本轮跑）。
- **后端（替身路由测试）**：`pytest tests/api` 77 项通过（基线 52，新增 `test_logs.py` 25 项）。替身 `FakeAuthLogic` 替换 `LogicBundle.auth`，按请求方法区分 POST / GET 断言 Logic 收到的参数（分页、窗口、级别、编号）。覆盖：200 响应的 camelCase 字段与 UTC 时间、401 无令牌、403 非管理员（快照创建直接被替身拒绝；条目查询预置本人快照让请求穿过保存处到替身抛 `PermissionDenied`，验证 403 映射而非 404）、404（旧标识被替换、他人快照、不存在的标识）、409（有效期设为 0 的保存处判过期且只删本人条目）、422 字段与单边时间窗口、503 `ResourceError`、两个应用实例的保存处互相隔离。
- **前端单元**：Vitest 21 个文件 189 项通过（基线 168；新增 `logs-api` 7、`logs-page` 14）。页面用例与建档页同一套挂载写法（memory router + `provide` 假 API + 应用上下文替身），覆盖自动建快照、详情展开、operations 下拉、级别 / 操作立即生效、文本筛选提交、窗口校验不发请求、空快照与筛选无结果区分、页码越界、翻页写地址栏、刷新快照（第二次 POST、失效操作回落）、聚焦 / 重连 / online 不重建而重新挂载重建、409 与 404 失效恢复、其他错误替换式与保留表格、快照创建失败与形状不对。
- **前端构建**：`npm run build`（`vue-tsc --noEmit` 加 `vite build`）通过，日志页是独立的懒加载块。
- **发现与修正**：
  1. 后端替身快照 `captured_at` 用固定时刻（2026-12-06 02:00 UTC）时，第一轮 7 项失败全部返回 409：保存处按真实时钟判 10 分钟有效期，替身时刻早于真实时钟被判过期。改为 `make_snapshot()` 每次用 `datetime.now(timezone.utc)` 动态生成，`capturedAt` 断言从替身实例现算。
  2. 后端 403 用例先返回 404：快照 ID 格式不合法会被路由 422 挡住、合法但未保存则落到保存处的 404，到不了替身。预置 `store.save(他人账号)` 让请求路径完整穿过保存处。
  3. 前端替身快照同样改为动态 `capturedAt`（同一坑）；`outcome` 断言「已拒绝」实际是「失败」（`outcome='failed'` 的标签）；页码默认值 1 不进地址栏（`toLogLocationQuery` 过滤默认值），翻页用例改用 total=128 让第二页存在。
  4. 「刷新快照」的写回竞态：先 `refetch` 快照再写回第 1 页时，旧条目查询的 data 还是第 2 页，旧页码被写回地址栏。`writeQuery` 改为 `await router.replace(...)` 落地后返回，刷新流程先 `await writeQuery({ page: 1 })` 再 `refetch`。
  5. `useQuery` 的 error 泛型默认是 `Error`，直接取 `.status` / `.payload` 报类型错误：条目查询显式标注 `useQuery<Page<LogEntryView>, ApiError>` 后收窄。
  6. `.gitignore` 的 `logs/`（运行时日志目录）误伤 `frontend/src/features/logs/`。直接在 `logs/` 之后写 `!frontend/src/features/logs/` 不生效——git 规则是目录被排除后其下文件无法再重新包含，否定规则必须放在文件末尾才能作用于路径匹配。加规则后用 `git check-ignore -v` 核实。
- **未运行**：浏览器测试 0 项（`logs.spec.ts` 6 项与 `design-system.spec.ts` 日志页核对项只编写未执行，需先起开发服务器）；真实 API 联调 0 项；MySQL 集成测试未随本单元运行（`tests/api` 为替身测试，不需要数据库）。

### [2026-12-11] 评价页待核实面板状态机修正与错误文案对齐

- **环境**：工作树 `feat/web-reviews`（Windows 本地，Node 25.2.1、Vitest 4.1.12 jsdom、Playwright 1.57 Edge 通道）；前端命令串行运行。
- **面板状态机修正**：2026-12-11 的设计评审（对象为第二轮修正后的评价页，提交 `7874e4d2`）指出待核实面板只在 `pending` 一个状态渲染——核实与重发在途时用户看到的被换回表单（自动核实期间表单变回可编辑且点击被丢弃、面板点「再查一次」后换成空表单、重发被拒后原内容不可见），面板里「正在查询…」「正在提交…」两个按钮文案永不出现。修正为面板在待核实（pending）、核实进行中（verifying）、面板发起的重发（resending）三个状态保持渲染，`phase` 增加 `resending` 区分两侧发起的提交；重发被拒绝时留在面板显示原因（面板自己的错误提示条），只读清单里的原内容仍可见；再次重发的在途期间上一次的拒绝原因保留显示，提交确认成功时清掉。
- **新增用例（延迟 Promise 控制在途时刻）**：`reviews-page` 补 3 项——503 `verify` 自动核实进行中面板保持渲染并显示原内容、两个按钮禁用；待核实面板点「再查一次」后核实进行中面板不被空表单替换、原内容保留、查到后进成功面板；面板「按原内容重试」被拒留在面板显示原因且原内容可见，再次重发在途期间原因仍显示、成功确认后清掉。「网络错误重试收到 409」既有用例补断言：留在待核实面板、清单原内容仍可见。
- **错误文案对齐**：单元与浏览器用例的替身消息换成后端真实消息（404「预约不存在或不可见」、未完成 409「只有已完成的预约可以评价」，来自 `ReviewService.create_review`），断言随之改；前端合同评价段改为「显示后端返回的 404 / 409 说明；重复评价 409 固定显示并刷新本人列表」。
- **回归**：Vitest 22 个文件 194 项通过（191 + 新增 3）、`npm run build` 通过、Edge Playwright 全量 56 项通过（开发服务器起在本工作树、5173 监听进程的命令行核对过指向本工作树后才跑）。

### [2026-12-08] 评价页第二轮修正：留言列固定宽度与卡片顶对齐的量测

- **环境**：同视觉修正轮条目（工作树 `feat/web-reviews`，Windows 本地）；2026-12-08 对视觉修正后评价页（提交 `f5856afa`）的设计评审复核给出的两条 P2 出在本轮取证没覆盖的数据上——上限长度留言配 4 位以上编号（表格形态）与长留言的 390 卡片。改法在该轮设计评审复核里已用样式注入验证，本轮照落地并复测。
- **留言列改固定宽度**：auto 布局里格的 `max-width` 同时压低最大内容宽度、列的最小内容宽度仍由内容决定，`max-width: 340px` 实际成了留言列的下限，4 位编号配 1000 字留言在 1024 整页 1044/1024、10 位 1172/1024（1152 同样 1172/1152）。改为 `width`（1024/1152 档 340、`min-width: 1280px` 档 540）加承载层 `width: 0; min-width: 100%`（留言内容不参与列的最小宽度）后复测：1000 字留言 × 编号 1～2 位 / 10 位 × 1024/1152/1440 整页与面板（`.sheet`）全部 `scrollWidth === clientWidth`（1024 面板 710、1152 面板 838、1440 面板 1126），留言格 1～2 位 283/340/540、10 位 141/245/514，均单行省略；10 位配短留言不省略、不撑宽。该轮设计评审复核提醒且复测证实：只给承载层加 `width: 0; min-width: 100%` 而保留 `td` 的 `max-width` 不行（1440 下留言列反而缩到 179.94）。
- **390 卡片顶对齐**：共享折卡片规则的 `align-items: center` 让评分格相对整行（含第一行编号）居中，65 字留言下评分格顶在行顶 +78.75、1000 字时 +666.75。加 `.review-table td { align-self: start }` 后复测：65 字与 1000 字留言下评分格与留言格顶缘都在 268.0（同行第一行编号顶缘 236.0），行高 175.5 / 910.5，行内与整页无横滚。
- **浏览器用例**：`reviews.spec.ts` 新增多位编号（6 位与 10 位）配 60 字留言的用例，断言 1024 与 1440 宽整页与面板无横滚、每行留言省略；390 下 10 位编号号牌自身的溢出是另案，不进该用例断言。待核实清单断言改为对三个 `dd` 逐项核对（`'8'`、`'★4 星'`、留言原文）并核对清单上方说明句。起固定 5173 端口跑 `reviews.spec.ts` 12 项全过（含上一轮断言修正后的 390 卡片用例）、`design-system.spec.ts -g 评价` 1 项通过；新断言先在独立端口的开发服务器上按用例逻辑等效执行 15 项全过，再起固定 5173 端口执行。
- **回归**：Vitest 22 个文件 191 项通过、`npm run build` 通过、`tests/api`（主检出解释器）88 项通过。最终提交上的全量浏览器测试：56 项通过 / 0 失败（基线 43，本分支新增 13——`reviews.spec.ts` 12 项与 `design-system.spec.ts` 评价核对 1 项）。量测输出为 `measure.json`，截图存档不进仓库。

### [2026-12-07] 评价页视觉修正的量测取证与两条用例断言缺陷

- **环境**：同上一条（工作树 `feat/web-reviews`，Windows 本地）；取证用独立端口的 Vite 开发服务器加一次性 Playwright 脚本，修正前后各跑一遍，量测输出为 `measure.json`，前后截图存档不进仓库。
- **量测取证**：60 字留言在 1440 / 1024 / 390 三个宽度核对整页 `scrollWidth === clientWidth` 与留言格表现。修正前 1440 与 1024 整页 1520 撑出横滚、390 卡片留言格 255px 硬裁；修正后留言列上限 340px（1024 六列内容区 712px，420 会到 786 撑出横滚，按量测定为 340），1440 / 1024 留言省略（承载层 span `scrollWidth > clientWidth`，clip 506/840、308/840），390 折行显示全文（行高 176.5、行内无横滚）。省略量测对象是格内 span 而不是 td：td `overflow: visible` 时 `td.scrollWidth` 不反映子元素的裁切，1440 下 surplus 分配可让格宽超过 max-width（实测 538px），量 td 会得到「未省略」的假象。
- **用例断言缺陷两条**（`reviews.spec.ts` 390 卡片用例，起固定 5173 端口跑两遍各 10/11，失败均为该新用例）：① Chromium 的 `innerText` 不序列化 `::before` 生成内容，用 `row.innerText()` 断言卡片列名永远失败——改按 `getComputedStyle(td, '::before').content` 核对（计算样式实测返回 `"会员 "` 等且 aria 快照里列名可见，视觉本身正常）；② `locator.evaluateAll` 不等待元素出现，`goto` 后立即取格时数据行还没渲染（`evaluateAll` 返回空数组）——先等 `tbody tr td.c-comment .comment-clip` 出现再取。修正后该用例逻辑在独立端口的开发服务器上按原样逐步执行 7 项断言全过；最终提交上的全量浏览器测试 56 项通过，含该用例。
- **评分单选的隐藏方式**：`clip-path: inset(50%)` 会把 1×1 radio 的命中区域一起裁掉，Playwright `.check()` 报「glyph intercepts pointer events」；改 `appearance: none` 只去原生圆点、保留命中区域，`.check()` 无需改动。
- **回归**：Vitest 22 个文件 190 项通过（两遍：全量确认与提交拆分后的恢复复核）、`npm run build` 通过；`tests/api` 用主检出解释器 88 项通过；起固定 5173 端口跑 `design-system.spec.ts -g 评价` 1 项通过。

### [2026-12-07] 评价域浏览器用例实测与成功态列表保留修正

- **环境**：同上一条（工作树 `feat/web-reviews`，Vitest 4.1.12 jsdom）；Playwright 全量共两遍实测，本条记录其结果。
- **浏览器用例实测**：第一遍 48 / 5，三个根因——① 成功面板外层 section 与结果面板内层都带 `.result-block` 类，`page.locator('.result-block')` 命中两个元素（strict mode violation），页面改为外层不带该类、只留内层；② `design-system.spec.ts` 的拦截对 POST 也返回 Page 形状，页面 `isReviewView` 守卫按结果未知进了待核实面板，拦截改按方法区分（GET 返回 Page、POST 返回一条 `ReviewView`）；③ 首个用例填完字段没点第二次「提交评价」就等 `waitForRequest`。第二遍 51 / 2，暴露真缺陷——成功态 `<template v-if="phase !== 'success'">` 把「我的评价」列表段整个卸载，成功面板「查看我的评价」的 `scrollIntoView` 锚点为 null，点击无效；按设计定稿去掉该 `v-if`（成功面板替换表单位置、列表段保留，与待核实等其他状态列表可见一致）。
- **单元补测**：`reviews-page` 补 1 项「提交成功后列表段保留：「查看我的评价」滚动到列表锚点，成功面板不退出」——jsdom 没实现 `scrollIntoView`，记原值后用 `Element.prototype.scrollIntoView` 替身替换、用完恢复（TS2790：`delete` 操作数必须是可选属性，不能直接 `delete`）；去掉 `v-if` 时这条用例失败，锁住行为。重跑 Vitest 22 个文件 190 项、`npm run build` 通过。
- **对比度口径**：选中星填充 `--signal`（青柠）对浅色卡片底约 1.32，物理达不到 3:1；星形可见边界由 1px 文字描边提供，核对按描边色（`textShadow`，即 `--text`）对卡片底测量，阈值不变；对比度断言挪到表单态——成功面板替换表单后评分控件与留言计数消失。

### [2026-12-06] 评价域验证（FE-REVIEW-01～04）

- **环境**：Windows 11，独立工作树（分支 `feat/web-reviews`，基于 dev 的 `87e63ef`）；pytest 用主检出 `.venv` 的 Python 3.13，前端 Node 25.2.1、Vitest 4.1.12（jsdom）。pytest、`npm ci`、`npx vitest run`、`npm run build` 串行执行，同一时间只运行其中一条命令。
- **准备**：路由测试用 `FakeReviewLogic`（记录调用参数、可注入异常）加 `FakeRuntime`（`SimpleNamespace(reviews=…)`），断言「查询串 camelCase → `ReviewQuery` 映射、不触发逻辑的请求返回 422 且 `calls == []`」；页面单元测试用 `createMemoryHistory` 加 `RouterView` 挂载会员页，`provide` `reviewApiKey`（`createReview` / `getReview` / `listReviews` 的 `vi.fn()`）与应用上下文替身，`findComponent(MemberReviewsPage)` 取页面实例断言内部状态，DOM 断言用宿主 wrapper——组件卸载后 `findComponent` 查不到元素，`get` 会抛错，卸载后的提示条改在宿主上找。
- **后端路由**：`pytest tests/api`，36 项新用例全部通过（连同既有路由测试共 88 项）。覆盖列表参数映射（`page` / `pageSize` / `memberId` / `coachId`）、默认值、422 参数化（类型错、缺字段、多余字段时 `logic().calls == []`）、三种 401、前台列表 403、教练创建 403、前台详情 403、404、503 `exit`、创建体原样透传（留言带首尾空格不截断，`rating=4.5` / `"4"` / `true` / `0` / `6` 均 422）、`OutcomeUnknownError` 503 带 `recordId`、路径编号非法 422（`fields=["review_id"]`）、2^53+1 边界编号透传（查询参数与路径编号超出 JS 安全整数仍按字符串完整传递）与超出数据库上限一位（2^63）的编号 422、naive 时间补 `Z`。
- **前端单元**：`npx vitest run`，22 个文件 190 项通过（新增 `reviews-api` 3、`reviews-page` 13、`reviews-list-page` 6，`navigation` 既有用例补入两个新实现入口，用例数不变）。覆盖：接口形状守卫 `isReviewView`（编号、评分整数 1～5、时间字符串）；页面状态机空闲 → 前端校验（编号去前导 0、未选评分、留言超 1000 字）→ 提交成功（体不带 `requestId`、留言不 strip）→ 422 行内与顶部 / 404 / 403 / 409 两种文案 / 503 `verify` 自动按 `recordId` 核实 → 核实 404 停待核实面板 → 重试 409 视为已评价并刷新 / 网络错误无 `recordId` 只重试 / 2xx 响应体不是评价对象按未知处理 / 提交在途离开（迟到成功只失效缓存、迟到失败不报错，断言卸载后 DOM）/ 失败回表单保留输入；列表面板按 `variant`（教练无筛选条与会员列、管理员非法编号不发请求、合法筛选写地址栏回第 1 页、清除筛选、空库与筛选无结果文案、越界回第 1 页且 `listReviews` 共调 2 次、后台刷新失败保留表格）。
- **前端构建**：`npm run build`（`vue-tsc` 加 `vite build`）通过。
- **未运行**：Playwright e2e 9 项（`reviews.spec.ts`）与 `design-system.spec.ts` 评价页布局 1 项只写未跑（按任务范围不起浏览器）；真实 API 联调 0 项。
- **发现与修正**：
  1. 页面组件模板里 `phase` 收窄后比较 `'pending'` 与 `'verifying'` 报 TS2367：加 `verifying` / `resending` 两个 computed 供面板按钮文案用，模板不再直接比较 phase 字面量。
  2. 断言「未选评分」时上次用例选过的 radio 保留了值：校验用例各自独立挂载，另补「编号输入只保留数字并去前导 0」用例。
  3. 越界页空态断言两次失败后确认是断言错而非实现错：守卫回第 1 页后替身仍返回空数据，显示空态文案是正确行为，改为断言地址栏 query 清空且 `listReviews` 调 2 次。

### [2026-11-30] 会员建档页验证（FE-MEM-01）

- **环境**：Windows 11，独立工作树（分支 `feat/frontend-member-create`，基于 `feat/frontend-member-detail` 的 `8a71adc` 开发，复核后 rebase 到 `39ad15d`，合并前再 rebase 到 `d6e4c1b`（详情页分支挪到 dev 之后），PR #26 合并后再 rebase 到 dev 的 `53e9781`，计数为最后一次 rebase 后的实测）。前端 Node 25.2.1、Vitest 4.1.12（jsdom），Playwright 1.57 用 Edge 通道（`PLAYWRIGHT_CHANNEL=msedge`）；跑浏览器测试前用 `netstat -ano | grep :5173` 确认端口空闲，不复用别的工作树起的服务。
- **准备**：页面单元测试用 `createMemoryHistory` 加 `RouterView` 挂载建档页（`onBeforeRouteLeave` 要经路由渲染才生效），`provide` `memberApiKey`（`createMember` / `getMemberByRequest` 的 `vi.fn()`）与应用上下文替身（`auth`、`fatalMessage`、`pendingCommands`、`pendingSpecs`）；模拟“刷新后已有记录”就在创建 store 前往 `sessionStorage` 写种子记录，模拟存储写入失败就传入 `setItem` 抛 `QuotaExceededError` 的 `Storage` 实现；jsdom 没实现 `<dialog>` 的 `showModal` / `close`，`beforeAll` 打桩。浏览器测试用 `page.route()` 拦截 `POST /api/members`（与列表共用路径，按 `route.request().method()` 区分）和 `/api/members/by-request/{requestId}`，从 `sessionStorage` 读回待核实记录的键名核对重试是否复用编号。
- **前端单元**：`npx vitest run`，19 个文件 168 项通过（基线 107；新增 `pending-commands` 15、`requests` 9、`member-validation` 5、`form-components` 9、`member-create-page` 16，`api` / `members-api` / `application` 各补 2 / 3 / 1，`shell` 补 1）。覆盖：存储的启动加载、按账号隔离、坏键与七种损坏记录忽略、保存与清除同步、写入失败上抛、清除失败不中断、按时间排序；编号格式与无 `crypto.randomUUID` 的回退生成；码点长度、空白修剪、`null` 电话；页面状态机空闲 → 提交中 → 成功 / 422 行内 / 422 表单级 / 503 `verify` 自动核实 / 结果未知 + 核实 404 的待核实面板 → 同编号重试 / 核实 409、403、200 / 刷新恢复 / 别的账号不接管 / 401 与 503 `exit` 记录保留 / 存储不可用 / 离开确认 / 接口适配之外抛出的异常不卡在「正在…」。
- **前端构建**：`npm run build`（`vue-tsc --noEmit` 加 `vite build`）通过，建档页是独立的懒加载块。
- **前端浏览器（模拟响应）**：`PLAYWRIGHT_CHANNEL=msedge npm run test:e2e -- --workers=1`，43 项通过（基线 34；新增 `member-create.spec.ts` 8 项与 `design-system.spec.ts` 建档页布局 1 项）：成功与继续建档（两次 POST 编号不同、留空电话显式 `null`）、422 字段错误行内显示与修正后换新编号、503 `verify` 自动按同一编号核实、POST 中断后核实 404 的待核实面板与同编号同请求体重试、刷新后列表页横幅与「去处理」、核实 409、空姓名不发请求与离开确认对话框（继续填写 / Esc / 放弃）、管理员返回入口与记录归属账号 4；建档页 1440 / 390 宽无横向滚动、一个 `h1` 与一个主按钮、控件 ≥ 44px、字段「标签 → 帮助 → 输入」上下排布且左缘对齐、提示条与输入框同宽，字段说明 / 错误行 / 待核实提示条在浅色与深色下对比度 ≥ 4.5:1。
- **发现与修正**：
  1. 首次提交时按钮区显示成了待核实面板的「查询建档结果 / 按原内容重试」（布局按 `record` 是否存在判断）：引入 `panel` 状态，只有结果未知或接管已有记录时才进面板布局；由「提交中」用例暴露。
  2. 前端校验的错误说明在用户改动输入后不消失，要到下次提交才清（浏览器测试「离开确认」用例暴露）：加 `watch` 在字段变化时清掉该字段的错误，表单顶部说明留到下次提交。
  3. `UUID_PATTERN` 原本只接受 v4，而后端 `normalize_request_id` 版本不限；对齐后端规则，否则刷新后恢复的记录可能因编号被拒而无法核实。
  4. 测试写法：`vi.spyOn(sessionStorage, 'setItem')` 在 jsdom 里不生效（`Storage` 是 Proxy），改为传自定义 `Storage`；`ConfirmDialog` 用 `setProps({ open: true })` 重开无效（prop 一直是 `true`，`watch` 不触发），改用宿主组件走 `v-model:open`；Playwright 的 `boundingBox()` 对不存在的元素会等到超时，先 `count()` 再取位置。
  5. 复核修正（rebase 到 `39ad15d` 之后）：外壳判断「建档页不显示横幅」时直接 import 了会员领域的路径常量，改为 `app/pendingOperations.ts` 提供 `isPendingHandler(path)` 按登记表里的处理页路径判断，外壳不再直接依赖功能域；进入页面时只接管 `create_member` 的记录（原来取 `listFor(owner)[0]`，操作多起来会接错）；`send` / `verify` 遇到不是 `ApiError` 的异常时直接 `return`，会停在「正在建档…」/「正在查询…」，改为分别进待核实面板与说明暂时无法查询，补单元测试 1 项（rebase 到 `39ad15d` 后重跑：Vitest 157、`vue-tsc`、`npm run build`、Edge Playwright 41 全部通过）。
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

- **环境**：Windows 11，临时工作树（分支 `feat/frontend-design-system`，rebase 到 `6a3868e` 后的 `ec336de` 之上），Node 25.2.1，Playwright 1.57 用 Edge 通道。自动审计在 rebase 后的 head 上做了全量审查（`full review`），给出 5 条意见，逐条核对都成立。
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
- **验证**：Windows 11，独立工作树（分支 `refactor/shared-helpers`，基于 `432545e`），主检出的 `.venv`（Python 3.13.9、pytest 8.4.2）。基线 `python -B -X utf8 -m src.cmd.test unit` 870 项通过；第 1 个提交（日志辅助、菜单枚举与合同 11.1）后 880 项通过（菜单用例 9 → 17，`test_logging.py` +2）；第 2 个提交（1062 判断、UTC 转换、编号与时刻校验）后 905 项通过，三处提示文字变化没有使用例失败（`tests/unit` 841、`tests/contracts` 12、`tests/api` 52；MySQL 用例 95 项排除）；`pytest tests/contracts tests/api -q` 64 项通过，与基线相同。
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

- **用例设计**：`tests/integration/test_database_init.py`（13 项）不复制建表脚本，而是由 `tests/support/schema_script.py` 解析 `sql/001_initial_schema.sql` 得到每张表的列、主键、索引和外键，再与 `information_schema` 的 `tables`、`columns`、`key_column_usage`、`statistics`、`table_constraints`、`referential_constraints` 比对。脚本声明的索引必须存在且唯一性、列一致；脚本未声明的索引只允许两类：`MODIFY COLUMN … UNIQUE` 另建的同列唯一索引（名称为 `<列名>_2`，出现时必须是只含该列的唯一索引），以及 MySQL 为没有声明前缀索引的外键自动建的索引。后一类必须与这些外键一一对应：列与该外键完全相同、非唯一，命名外键的索引名等于约束名（当前脚本有 27 个，如 `fk_member_account_links_linked_by`，未命名外键 `course_sessions` 的 `course_id`）。独立审计指出原规则只要求列前缀与某个外键一致、过松（审计变异 A15、A26、A29、A30、A32 的具体定义未随意见提供），按评审意见收紧为上述规则，并用 `tests/unit/test_schema_script_rules.py` 12 项固定：对构造的索引结果，自动索引多一列、同一外键两个索引、已覆盖外键多出索引、自动索引为唯一、缺少自动索引、命名外键的索引改名、声明索引缺失或列不符都会被报出；真实脚本推算的 27 个自动索引名都不与本表已声明的索引重名。真实 MySQL 上的确认见下一条 labs 运行。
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

- **评审来源**：CodeRabbit 对 PR #18 给出 3 条意见（目标为 `dev` 的 PR 默认跳过，两次均为手动触发），全部成立并修正；改写历史后复审再给 1 条，成立并修正。另按审计技能分别审代码（含 15 个变异）与文档双向一致性。
- **修正与补测**：
  - 占位哈希原在请求内惰性生成，进程内第一个“账号不存在”的请求多跑一次哈希运算，时间仍可区分。改为 `AuthService` 构造时预热（`prepare_dummy_hash`），请求内只校验；补 2 项用例（构造后请求路径内 `hash_password` 不被调用；未预热时抛 `ResourceError`）。变异“删构造预热”“恢复惰性生成”均被捕获。
  - 轮转用例的期望值 `range(11, 11-len, -1)` 从结果自身推导：变异“快照忽略全部备份”在旧断言下 **7 项全过**（漏抓）。期望值改为直接读三个文件独立推导后，变异“忽略全部备份”“只忽略最旧备份”“排序不反转”均被捕获。
  - 登录的 5 个拒绝分支原只断言异常类型：变异“`is_active` 判断移到 Argon2 之前”（M-k）在旧用例下存活。改为每个分支都断言 Argon2 恰好执行一次（计数器打在 `auth_service` 模块上，因 `AuthService` 直接绑定 `verify_password`）；M-k 与“未知角色判断提前返回”均被捕获。“删密码格式短路”变异存活但属等价：删掉后两条分支都是 0 次 Argon2，对称性不变。
  - 复审指出 `lock_active_admins` 的 docstring 与合同 12.5.3 写“不会额外锁定未指定的会员、教练或前台账号”，这是对锁范围的过度承诺：引擎隔离级别为 REPEATABLE READ，锁定读会锁住执行计划扫过的行，未指定的账号不在返回结果中但可能被锁住。两处改为只描述返回行范围，并说明不保证这些账号在事务期间可用。
- **验证**：本地 `python -m src.cmd.test unit` 511 项通过、33 项 MySQL 用例排除；`python -m pytest tests/contracts -q` 10 项通过。环境：Windows 11，Python 3.13.9，pytest 8.4.2。专用测试环境（labs）以 `all` 模式运行全套，544 项中 543 项通过、1 项失败，用时 274 秒，唯一失败是已知基线 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`。
- **教训**：期望值不能从被测结果自身推导，否则“漏读”“为空”这类退化实现照样通过；等时性修正要对每个拒绝分支分别锁住，只锁一个分支等于没锁住目标。

### [2026-11-28] PR #15 审计：变异测试与补测

- **方法**：PR #15 合并后按审计技能分模块审计（日志、服务与仓储、Logic 与入口、测试、文档）。测试部分在 `git archive HEAD` 的临时副本上做 95 个变异（把实现改错后跑测试，看是否仍通过），存活变异再用独立进程探测真实行为；基线 unit 487 项通过。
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

### [2026-12-08] 登录页分栏与说明行数量测

- 用 Playwright（Edge 通道）对登录页在 1440 / 1024 / 390 宽 × 浅色 / 深色六组量测并截图，两组主题的数值一致。
- 两列宽度：1440 下说明栏 550px、表单栏 890px（550/890 = 0.6180）；1024 下说明栏 391.1px、表单栏 632.9px（0.6180）；与 0.618 : 1 的偏差小于 0.01%。
- `h1`「健身房管理系统」（字号 32px）六组均为一行，首轮高度 43.2px 等于行高 43.2px（32 × 1.35）。修正过程中发现中文 32px 字体的自然行框高度约 1.32em：行高 1.2 时标题高 42.2px、超过一行行高 38.4px，行框基线叠加时到 46.6px；行高提到 1.35 并让 `h1` 自身作 flex 容器后，高度回到一行行高。评审修正轮给品牌链接补 44px 触控目标后，`h1` 高度为 44px，仍在「一行行高 + 1px」（44.2px）阈值内。
- 说明段（16px、行高 24px）：1440 与 1024 下两句共 3 行（72px，宽屏不限行数）；390 下第二句隐藏后 1 行（24px），说明栏下沿 294.6px 不高于表单面板上沿 364.8px。
- 六组 `scrollWidth === clientWidth`，无横向滚动；390 下说明栏与表单面板都占满 390px 单列宽。
- 回归：`design-system.spec.ts` 按名称过滤运行登录相关 3 项通过（含原有品牌链接焦点环断言）；Vitest 168 项（19 个文件）通过，生产构建通过。

### [2026-12-08] 登录页评审修正轮量测

- 用 Playwright（Edge 通道）在 1440 / 1024 / 960 / 768 / 390 宽量测并补浅色截图；两主题几何一致。
- 均衡断行（`text-wrap: balance`）：1440 与 1024 下说明段三行、每行 272px；此前 1440 末行只有 36px 的「管理。」孤字行。末行宽度为最宽行的 100%。
- 触控目标：品牌链接 `min-height: 44px` 后高度 44px，`h1` 随之为 44px，仍在「一行行高 43.2px + 1px」阈值内。
- 深色分隔线：两栏下说明栏 `border-right` 1px（浅色 0px）；390 单列深色下 `border-bottom` 1px、右边框归零。边框画在盒内，说明栏外框宽 550 / 391.1 不变，分栏比例断言不受影响。
- 单列断点 1023：768 下说明栏占满 768px、表单面板 480px 居中、左右留白各 144px；960 下左右各 240px；两档标题一行（44px）、无横向滚动。390 首句一行（墨迹 304px）、面板占满 390px，与修正前一致。
- 回归：`design-system.spec.ts` 按名称过滤运行登录页相关 4 项通过（含品牌链接焦点环断言）。
- 再并 dev（共享页面网格合入后的 `2a5e9a8`，合并提交 `e5433f4`）后的验证：Vitest 全量 305 项通过（20 个文件）、生产构建通过；全量浏览器测试 66 项通过 / 0 失败（1.1 分钟，Edge 通道，`--workers=1`，按文件：`design-system.spec.ts` 30、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`shell.spec.ts` 7）。Python 子树无变化，`pytest` 沿用 52 项通过。


### [2026-12-01] 健身房卡产品实现与推送前数据库测试（CARD-01 / 05 / 06 / 07）

- **实现范围**：`GymCardProductRepository` 的创建（根表与子表同事务写入）、条款更新、销售启停、详情与列表读取；`GymCardProductService` 的管理员写权限、前台可销售范围、条款与分页校验；`ProductLogic` 的 6 个用例入口。
- **本地替身测试**：本机未安装 sqlalchemy 与 MySQL，`tests/unit/db/test_gym_card_product_repo.py`（14 项）与 `tests/unit/test_gym_card_product_service.py`（30 项）以带标记的替身运行，44 项通过。
- **推送前数据库测试**：按 `AGENTS.md`「测试环境」接入专用测试环境（labs），在提交 `43608a6` 上执行 `git push test HEAD`，服务器以 `all` 模式运行全套：1044 项中 1043 项通过、1 项失败，用时 500.21 秒，唯一失败是已知基线 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`（周期任务回调仍为占位），报告 `20261201-032621-feat-product-management-43608a6.log`。
- **审计修正后复跑**：按代码审计补上仓储 `get` / `lock` 的子表完整性校验、同步设计文档与功能清单后，在提交 `6c1c23c` 上再次执行 `git push test HEAD`：1045 项中 1044 项通过、1 项失败，用时 471.13 秒，唯一失败仍是已知基线 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`，报告 `20261201-035701-feat-product-management-6c1c23c.log`。
- **缺陷记录**：首次推送后 CI 的后端与数据库作业失败，根因是 `test_bulk_reads_use_single_in_query` 断言 `str(TextClause)` 含字面 `IN :ids`；真实 SQLAlchemy 下 `str()` 会编译语句，expanding 参数显示为 `IN (__[POSTCOMPILE_ids])`。改为优先读取 `statement.text`（真实包）或 `statement.sql`（替身）的字面 SQL 后通过。该缺陷本应由 labs 在推送前暴露，首次推送未走 labs，属流程缺失。
- **评审修正后复跑（#33）**：按 #36 评审的同类问题修正布尔归一、分页校验与共用测试替身后，在提交 `6b00814` 上执行 `git push test HEAD:refs/heads/labs-card-fix-retry2-6b00814`：1048 项中 1047 项通过、1 项失败，用时 484.82 秒，唯一失败仍是已知基线 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`，报告 `20261202-193850-labs-card-fix-retry2-6b00814-6b00814.log`。
- **未覆盖**：卡产品的 MySQL 并发与约束用例未单独编写（属 TEST-06）；CLI 与 Web 入口未接入。

### [2026-12-01] 私教课包产品实现与推送前数据库测试（PKG-01 / 02 / 03 / 07）

- **实现范围**：`LessonPackageProductRepository` 的创建、详情、锁定读、列表与条款/启停更新（单表，无子表）；`LessonPackageProductService` 的创建、修改、详情、列表与销售启停；`ProductLogic` 的 5 个用例入口。
- **本地替身测试**：本机未安装 sqlalchemy 与 MySQL，`tests/unit/db/test_lesson_package_product_repo.py`（11 项）与 `tests/unit/test_lesson_package_product_service.py`（25 项）以带标记的替身运行，36 项通过；断言取字面 SQL（`statement.text` / `.sql`），不使用 `str(TextClause)`。
- **推送前数据库测试**：按 `AGENTS.md`「测试环境」接入 labs。首次 `git push test HEAD` 在服务器跑测试、回传结果时连接中断（`curl 18`），分支已建立但输出丢失；改用临时 ref 重跑：`git push test HEAD:refs/heads/labs-run-20261201`，在提交 `822c8d4` 上以 `all` 模式运行全套——1036 项中 1035 项通过、1 项失败，用时 414.59 秒，唯一失败是已知基线 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`（周期任务回调仍为占位），报告 `20261201-084425-labs-run-20261201-822c8d4.log`。用例数与基线一致：dev 基线 1000 项 + 本次新增 36 项。
- **评审修正后复跑（#36）**：按 CodeRabbit 意见修正布尔归一、分页校验与共用测试替身后，在提交 `88558d9` 上执行 `git push test HEAD:refs/heads/labs-pkg-review-88558d9`：1038 项中 1037 项通过、1 项失败，用时 514.84 秒，唯一失败仍是已知基线 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`，报告 `20261202-050707-labs-pkg-review-88558d9.log`。
- **未覆盖**：赠卡规则的 5 个服务方法仍为占位（GIFT-01/02/03）；课包产品的 MySQL 并发与约束用例未单独编写（属 TEST-06）；CLI 与 Web 入口未接入。

### [2026-12-08] 权益查询（卡侧）推送前数据库测试（CARD-03/09/10/12）
- **权益查询（卡侧）推送前数据库测试（CARD-03/09/10/12）**：在提交 `da685b4` 上执行 `git push test HEAD:refs/heads/labs-entitlement-card-da685b4`，服务器以 `all` 模式运行全套：1528 项中 1527 项通过、1 项失败，用时 707.84 秒；唯一失败是已知基线 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`，报告 `20261208-114105-labs-entitlement-card-da685b4-da685b4.log`。

### [2026-12-09] 销售路由的替身测试

- **环境**：Windows 11、独立工作树、分支 `feat/web-sales`、项目虚拟环境；路由用替身 Logic，不需要数据库。
- **命令**：在工作树根目录执行 `python -B -X utf8 -m pytest tests/api -q -rs -p no:cacheprovider`。
- **结果**：164 项通过，其中 `tests/api/test_sales.py` 73 项。
- **覆盖点**：两条写入的成功形状（编号转字符串、金额两位小数、时间转 UTC，`requestId` 原样透传给 Logic）与失败状态——请求体缺字段、取值越界、多余字段的 422 逐字段带 `fields`，逻辑层的 403 / 404 / 409 / 503 共用错误结构，提交结果未知返回 503 并回显 `requestId` 与 `recordId`；售课包的成功响应带赠送记录（`giftGrants`）与赠卡（`originKind` 为 `gift`）。两条按请求编号核实的 200 形状，查不到与别人的编号统一 404 且消息相同，请求编号对应其他操作返回 409，路径编号非标准小写 UUID（含大写与花括号编码）返回 422 不带 `fields`，且编号原样交给 Logic。订单列表核对查询参数别名映射、无过滤时默认第 1 页 20 条，字段级 422 带 `fields`（`pageSize` 101、日期格式不合法等），日期只给一个或次序颠倒的 422 不带 `fields`，教练越权与无会员档案返回 403，会员显式查他人与订单不存在统一 404。订单详情核对全分节形状（含超过双精度安全整数的大数编号字符串往返）、403 / 404 / 503 与路径编号格式不合法的 422。六条路由未登录统一 401（`action` 为 `login`）；无时区信息的朴素时间按 UTC 序列化。
- **已知**：替身 Logic 按 dev 上 `SalesLogic` 的占位签名编写；请求编号的格式规则取自会员服务的 `normalize_request_id`，真实销售 Logic 合入后需要联调。

### [2026-12-10] 销售路由首轮独立审计修正的验证

- **环境**：Windows 11，同一独立工作树（分支 `feat/web-sales`）；路由用替身 Logic，不需要数据库。
- **处理**：独立审计后补充与更正四处：两条写入路由的错误参数化各加一例 Logic 判定请求编号不合法的 422（`action` 为 `continue`、不带 `fields`、`errorType` 为 `InvalidInputError`）；订单列表补结束日期为最大日历日期的用例（仍返回 200，交给 Logic 的窗口两端是门店营业时区当天零点）；按请求编号核实的 404 用例改为对另一个角色、另一个编号断言整份错误体相同，说明只写路由保证的部分，「别人的编号不做区分」由服务层保证；一处注释把令牌校验的位置由签发侧更正为解析侧。
- **命令**：在工作树根目录执行 `python -B -X utf8 -m pytest tests/api -q -rs -p no:cacheprovider`（项目虚拟环境）。
- **结果**：167 项通过，其中 `tests/api/test_sales.py` 76 项（修正前 164 项与 73 项）。

### [2026-12-07] 账号管理切片的验证记录

- **环境**：本机虚拟环境（无 MySQL）；数据库测试推送前另行执行。
- **命令**：后端 `pytest tests/api/test_accounts.py`（替身路由测试）；前端 `npx vitest run`（24 个文件 218 项）、`npm run build`（vue-tsc 类型检查 + 打包）。
- **结果**：三项全部通过。
- **发现**：jsdom 挂载 vue-router 时 `router.isReady()` 必须先 `router.push()` 否则永久挂起；Pinia setup store 经实例访问时 ref 已解包，测试替身须用普通对象而非包 Ref；`isActive` 布尔与分段字符串值直接比较恒为 false，需先转换同类型。前端 Playwright mock 用例（`accounts.spec.ts` 10 项）随后在本机 Edge 真实浏览器运行通过，见下方运行记录。
- **浏览器用例运行记录**（Edge，`--workers=1`，账号接口用 `page.route()` 拦截返回模拟响应）：
  - 第一遍 47 通过 / 7 失败（约 2.1 分钟）：均为用例问题，不是实现缺陷。当时的拦截返回固定数据——创建成功后详情面板的 `GET /api/accounts/{id}` 没有模拟应答，面板显示加载失败，连带关联档案用例找不到“关联档案”按钮；停用确认后列表拿到的还是拦截返回的旧数据，看不出停用。断言也与页面不一致：把“会员 12”这类角色加编号子串、“已停用”当作整格文案，而页面编号列是纯编号、状态徽标文案是“停用”；移交用例 `locator('dialog')` 同时命中页面上残留的关闭态对话框（严格模式冲突）；管理员外壳用例还在断言账号页“相关功能未实现”的占位标题，而该页已实现。修正落在 `57c0a9e`（账号页用例改用有状态拦截并补详情请求拦截）与 `f53484d`、`2c90f6c`（管理员外壳用例改为断言账号页真实内容并补账号列表模拟应答）。
  - 第二遍 52 通过 / 2 失败（约 1.1 分钟）：剩余两处失败同为断言文案问题——期望“已停用”而页面状态徽标文案是“停用”（列表渲染与停用同步两条用例）；`c81e550` 把断言对齐徽标文案。
  - 第三遍 54 通过 / 0 失败（52.3 秒）：对齐后首次全过。
  - 第四遍 54 通过 / 0 失败（54.3 秒）：跑在提交 `aeeee94` 上，确认视觉评审修正没有引入回归。
  - 第五遍 54 通过 / 0 失败（51.3 秒）：跑在收尾修正后的最终提交 `a870130` 上。五遍运行日志保存在本地 `tmp/` 目录（`e2e-*.log`，按运行顺序编号）。
- **已知项**：`test_mysql_cli_reaches_login_and_exits` 因周期任务回调占位失败，为仓库基线已知项。

### [2026-12-09] 账号管理 PR 第二轮审阅意见的修正与验证

- **环境**：Windows 11、独立工作树、分支 `feat/web-accounts`、基于 `c80bfd3` 叠加修正提交。
- **修正**：详情与关联面板的核实改为每次直接发起读取，不再与在途请求共用同一次读取；会话取消（登出或切换身份）中断停用、恢复、关联或移交请求后不再发起核实；新建结果面板的状态一栏随创建或核实返回的账号显示；关联面板提交新搜索时先清掉上一次的结果行；状态分段不带输入框里未提交的关键字草稿；表格不在时收起详情面板把焦点移到「新建账号」；创建面板两条成功用例的替身改为返回被查询的账号。
- **单元测试**：`accounts-detail-panel.test.ts` 21 项、`accounts-link-panel.test.ts` 20 项（断言更新与新增用例先在旧实现上确认失败，再改实现后全部通过）、`accounts-create-panel.test.ts` 11 项、`accounts-list-page.test.ts` 20 项；全量 Vitest 29 个文件 432 项通过；`npm run build` 类型检查与构建通过（首跑发现新增用例向测试挂载辅助传了未声明的选项，补上后通过）。
- **浏览器测试**：`accounts.spec.ts` 16 项通过；首次运行 15 项通过、1 项失败，失败原因是新用例断言的错误文案与实际分支不符（拦截中断后的错误经公共客户端转换走另一条文案），修正断言后第二次运行全部通过。
- **后端**：`pytest tests/api` 162 项通过（本轮不改后端，确认路由替身不受影响）。
- **专用测试环境**：全套在 `c80bfd3` 上实跑（真实 MySQL，模式 `all`，服务器上执行 `src.cmd.test all`），结果 1681 通过、1 失败、201 警告，用时 770.82 秒；唯一失败 `tests/integration/test_cli.py::test_mysql_cli_reaches_login_and_exits`（断言 `not result.stderr` 不成立，标准错误输出「后台任务执行失败」），是仓库说明里的已知基线（周期任务回调占位，占位交付后恢复全量通过要求），不是本分支引入；报告文件 `20261209-001242-acct-full-r2-c80bfd3.log`（服务器报告目录）。之后的修正提交只改前端、测试与文档，不改闭包内的 Python 文件，结果沿用这一次。
- **导入闭包**：本轮只改前端与文档，被测提交 `c80bfd3` 的后端闭包不变。


### [2026-12-09] 会员权益单元并入 dev 后的核对与首轮独立审计修正的验证
- **环境**：Windows 11，同一独立工作树（分支 `feat/web-entitlements`）；前端命令在 `frontend/` 目录串行运行，浏览器用例串行运行（Edge 通道、`--workers=1`）。
- **并入后的核对**：分支并入 dev `84db674` 后，在合并提交 `c4d41dd` 上全量浏览器测试 114 项通过 / 0 失败（按文件：`accounts.spec.ts` 16、`design-system.spec.ts` 45、`entitlements.spec.ts` 7、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7），同提交上 Vitest 499 项通过（37 个文件）、生产构建通过，替身路由测试 `pytest tests/api` 213 项通过。
- **首轮独立审计修正的验证**：修正分三个提交——作废提示与在途标记（详情页提示条挪出详情状态分支、结果未知按当前详情状态计算、作废在途时按钮禁用）、筛选分段与员工文案（分段点击只带地址栏已生效的日期、员工视角状态文案去掉「我的」、资格摘要改用带无障碍名称的 section）、补用例（列表页后台刷新失败保留表格、详情页作废成功后的缓存失效范围、替身路由拒绝路径）。代码与测试的最终提交 `65216ca` 上：`pytest tests/api` 220 项通过（新增 7 个用例函数：健身卡详情教练 403、作废 409 与 404，课包列表未登录 401 与教练 403、详情教练 403 与 404、作废 404）；全量 Vitest 512 项通过（37 个文件，新增 13 项——健身卡详情 3、课包详情 2、健身卡列表 4、课包列表 4）；`npm run build`（`vue-tsc --noEmit` 与生产构建）通过；全量浏览器测试 114 项通过 / 0 失败（文件分布同上，Edge 通道约 2.5 分钟，运行记录保存在工作树本地日志）。
- **过滤词再次撞车**：本轮本想带 `entitlements member-detail` 过滤只跑两个文件，实际又执行了全量 114 项（全部通过）：与首次交付时同一现象，工作树目录名含「entitlements」，命令行文件过滤按绝对路径做正则匹配时命中仓库里所有文件；结果按全量记录，没有为跑子集重试。

### [2026-12-09] 会员权益单元的验证：替身路由、单元、浏览器用例与过滤词撞车
- **环境**：Windows 11，独立工作树（分支 `feat/web-entitlements`，基线为共用组件分支并入后的 `28bd7b5`）；前端命令在 `frontend/` 目录串行运行，浏览器用例串行运行（Edge 通道、`--workers=1`）。
- **替身路由测试**：`pytest tests/api` 142 项全部通过（新增 `tests/api/test_entitlements.py` 覆盖卡与课包的列表筛选参数、角色门槛、详情 404 口径、作废成功返回当前 View 与 409 原因；`test_members.py` 补资格摘要路由）。后端行为自 `a0eb9b1` 起未变，之后只有注释调整，本单元后续前端提交沿用这一结果。
- **单元测试**：全量 `npx vitest run` 416 项通过（32 个文件）。本单元新增六个文件——`entitlements-api.test.ts`（HTTP 参数序列化、类型守卫拒绝残缺响应）、`entitlements-list-query.test.ts`（地址栏解析与回写的回落规则）、`gym-card-list-page.test.ts` 与 `package-list-page.test.ts`（员工定位会员、分段与日期筛选、占位数据不当成空库、越界页码回第 1 页、首次失败替换式错误态与后台刷新失败保留表格）、`gym-card-detail-page.test.ts` 与 `package-detail-page.test.ts`（判别联合分派、来源明细、作废确认正文、409 原句、作废后失效列表与资格缓存、结果未知重读核实）；另扩充 `member-detail-page.test.ts`（资格摘要块、权益链接带 `memberId`）与 `member-edit-page.test.ts`。
- **浏览器用例**：`entitlements.spec.ts` 七条——列表筛选写地址栏与接口请求、次卡剩余次数与课包余额三分类、卡详情购买与赠送两形、管理员经确认对话框作废成功、课包被占用作废 409 显示服务原句、教练被路由门槛拦下不发权益请求、会员详情资格摘要与按会员定位进入列表；`design-system.spec.ts` 追加权益页面的触控尺寸、行高、一页一个主按钮与黄金比例分栏核对。
- **过滤词撞车**：第一轮本想带 `entitlements design-system` 过滤只跑两个文件，实际跑了全量 97 项。原因是 Playwright 的命令行文件过滤按绝对路径做正则匹配，本工作树目录名含「entitlements」，过滤词命中仓库里所有文件。这次撞车提前给出了全量基线：97 项里 93 项通过、4 项失败，失败的全是 `member-detail.spec.ts`——该文件自己的 `DETAIL_URL` 正则没有 `$` 锚定，把会员详情页新增的资格请求 `/api/members/{id}/gym-membership` 吞进详情拦截，导致请求计数与断言错位；「关联业务都不是链接」的断言也因详情页新增权益链接而过时。修正：详情正则加 `$` 锚定、新增资格摘要的拦截与替身、六处断言同步改写。第二轮在同一脚本加 `--last-failed` 只重跑这 4 项，全部通过；最终提交（`41ff421`）上的全量运行 97 项全部通过（退出码 0）。给后续分支的提示：过滤词不要与工作树目录名撞车，撞车时过滤等效全量。
- **其余验证**：`npm run build`（`vue-tsc --noEmit` 加生产构建）通过；`import_closure.py check 28bd7b5` 退出 0（改动 Python 文件 6 个、数据库输入 0、其余为 docs 与 frontend 改动）。

### [2026-12-10] 课程标签无时区时间戳序列化用例的修正

- **环境**：本机虚拟环境（无 MySQL，路由替身测试）；独立工作树、分支 `feat/api-course-tags`。
- **问题**：课程标签路由第一轮自动审计指出 `test_naive_created_at_is_serialized_as_utc` 没有经过无时区时间戳的归一化——用例把无时区的 `created_at` 视图放在添加接口的替身结果上，实际发的却是列表请求；列表返回替身 `page` 里带时区的时间戳，断言不覆盖归一化路径。
- **修正**：无时区时间戳的视图改放进列表的替身 `page`，仍走列表请求并断言同一输出。
- **本地结果**：`tests/api/test_course_tags.py` 30 项通过；`tests/api` 全目录 196 项通过。
- **变异核对**：临时把 `CourseTagResponse.from_view` 里的 `to_utc(view.created_at)` 改为直接使用 `view.created_at`，该用例失败，`createdAt` 实际输出 `2026-10-19T02:00:00`（无 Z 后缀）；按字节还原后复跑通过。
- **范围**：本轮只改测试文件与测试笔记，后端导入闭包不变；专用测试环境的结果沿用本分支并入开发分支之后的头上的全套。

### [2026-12-10] 权益页面视觉评审修正的验证与变异核对
- **环境**：Windows 11，同一独立工作树（分支 `feat/web-entitlements`，基线 `7e73e7f`）；前端命令在 `frontend/` 目录串行运行，浏览器用例串行运行（Edge 通道、`--workers=1`），后端替身路由测试在工作树根目录用主检出的虚拟环境解释器执行。
- **处理与分提交验证**：修正分五个代码提交，前两个在各提交上实跑验证，后三个按用例增减静态推算并由当前头全量实跑兜底。`eac98a3`（列表与布局）上：`pytest tests/api` 220 项通过（本修正无 Python 改动，与基线一致）、全量 `npx vitest run` 513 项通过（37 个文件，较基线 512 新增课包列表选人面板一条）、`npm run build` 通过、`npx playwright test design-system.spec.ts -g "权益"` 5 项通过（新增多宽度无横向滚动、选人按钮可见可命中、390 卡片列名、详情纵向相邻左缘对齐四条，原权益触控尺寸一条保留）。`4ee2150`（详情页与文案）上：`pytest tests/api` 220 项通过、全量 `npx vitest run` 516 项通过（37 个文件，较上一提交新增顶栏标题按角色取词、健身卡「重新核实」只读、课包员工返回入口三条）、`npm run build` 通过、`npx playwright test entitlements.spec` 8 项通过（新增员工视角标题与卡详情返回一条，会员详情定位进入的既有用例断言同步改为员工标题）。`7ee2c0b`（作废口径提成 `voidOutcome.ts` 两页共用）上：新增课包详情「重新核实」单元用例一条（静态推算 Vitest 517 项），提交时对修正前代码跑失败完成区分力核对（提交说明记录）；课包详情补齐入口无浏览器用例增减。`c1ab10d`（课包表两列放开折行）上：无用例增减（Vitest 517 项不变），`design-system.spec.ts` 权益多宽度用例 1440 档「表格面板无横向溢出」断言自本提交起依赖两列折行才成立，断言注释更新钉住该依赖。`7d5644`（持卡人显示姓名与编号）上：两个详情页各新增单元用例四条（员工视角查到会员详情显示「姓名（编号）」、403 回落只显示编号且链接不变、会员视角不另查、作废正文带姓名，静态推算 Vitest 525 项），浏览器用例无增减，两条既有断言改写（作废确认正文与员工卡详情持卡人一栏带姓名）。
- **当前头的全量验证**：2026-12-11 在五个提交落地的 `7d5644` 上统一实跑：全量 `npx vitest run` 525 项通过（37 个文件，其中权益六个单元文件 69 项：`entitlements-api` 5、`entitlements-list-query` 7、`gym-card-list-page` 15、`gym-card-detail-page` 17、`package-list-page` 11、`package-detail-page` 14），`npm run build` 通过，全量浏览器测试 119 项通过 / 0 失败（按文件：`accounts.spec.ts` 16、`design-system.spec.ts` 49、`entitlements.spec.ts` 8、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7；Edge 通道、`--workers=1`，约 2.0 分钟），替身路由测试 `pytest tests/api` 220 项通过。静态推算链（512 → 513 → 516 → 517 → 517 → 525）与实跑 525 一致。
- **浏览器用例的一次返工**：`entitlements.spec` 首次运行 7 项通过、新用例失败——用例从 `?memberId=1043` 进入但 mock 卡数据的持卡会员是 12，返回链接按详情数据里的会员编号计算，落到了 `?memberId=12`；统一 mock 数据与进入路径的会员编号后单独重跑该用例通过。
- **变异核对**：对第 1 项（右栏列定义）与第 3 项（详情纸面单列定义）各删一次列定义验证用例区分力。删右栏列定义单独运行时 1440 / 1024 两档没有失败——去掉操作列加余额折行后课包表的最小内容宽已低于 1440 的右栏宽，1024 又已折单列，该列定义在这两个场景不再是唯一防线；为此给多宽度用例补 1280 档断言（右栏约 564px 窄于表格最小宽约 632px，无列定义时 auto 轨道撑出页面级横向滚动）。两个变异合并在一次运行里（分别影响列表页与详情页，互不接触）：1280 档的页面级横向滚动断言（scrollWidth 1374 > 1280）与详情的左缘对齐断言（偏差 958px）各自失败，恢复列定义后全绿。变异核对合计三次运行，加上两次正常验证共五次，比计划多一次（变异 1 的单独运行未给出区分、用例返工重跑一次），均已如实记录。
- **文档提交的自查**：权益六个单元文件的条数按 `grep -c` 静态核对（合计 69，与分项实跑一致），浏览器分项数字从运行日志统计；功能清单本轮未改（五个提交为视觉与文案修正，不改变功能级备注与状态）；开发记录无 CR 行尾；新增行敏感词扫描无命中。


### [2026-12-12] 教练建档操作名登记补齐的验证

- **环境**：Windows 宿主直接运行本地测试入口，不连 MySQL；MySQL 集成用例只在专用测试环境运行。独立工作树，分支 `fix/coach-operation-schema-check`，基于 `bf8c0709`。
- **变异核对（三组，均在修正后的代码上进行）**：第一组把登记改回 `("report_fault",)`，6 项失败——既有纯函数用例新增的断言 2 项、新增参数化用例 2 项（`missing-create-coach` 与 `coach-missing-operation-check`）、新增守护 2 项（单元样例同步守护与契约登记脚本同步守护）；第二、三组分别从集成旧约束样例（教练建档合入（#81）之前的脚本样例与只缺报修的样例）去掉一个应保留的登记值，制造样例与缺失元组不同步，各由样例同步守护 1 项失败拦下。每组从备份按字节还原并比对一致后复跑通过。运行日志保存在本地工作目录，不进入交付树。
- **命令与结果**：`pytest tests/unit/test_database_commands.py` 41 项通过；`pytest tests/contracts` 19 项通过；`pytest tests/integration --collect-only` 收集 325 项（旧约束拒绝用例含 `missing-both`、`missing-report-fault`、`missing-create-coach` 三个场景）；`python -B -X utf8 -m src.cmd.test unit` 2753 项通过、325 项 MySQL 用例按预期排除、201 个既有 DeprecationWarning。
- **第一轮独立审核后的修正**：审核发现集成用例的旧约束样例与登记值不同步——九取值样例（两个登记操作名都缺）按只缺报修拼期望，真实 MySQL 上的提示会按登记顺序并列两个操作名，该断言在专用测试环境必失败，而本地入口排除集成目录暴露不了；已改为三场景参数表（样例与缺失元组一一对应），并补两条守护：单元目录的样例同步守护（导入集成参数表，不连库）与契约目录的登记脚本同步守护（初始脚本取值减 v4 首发九个操作名等于登记值）。
- **独立审核**：第一轮发现集成样例与登记值不同步且本地暴露不了（修正见上条）；第二轮针对最终提交返回阻塞 0、应修 3，均为注释与开发记录中的事实错误（章节指向、脚本历史措辞、影响清单），已随本条修正。真实 MySQL 集成与全套不在本地入口内，结果以专用测试环境为准。

### [2026-12-12] 教练管理页并入开发分支后的全量验证

- **环境**：Windows 11、独立工作树、分支 `feat/web-coaches`；合并 dev `bf8c0709` 得合并提交 `5c89ac68`，其后 `8b765cb2`（后端接线）、`fe667d78`（前端修正）、`66089ce7`（用例常量改名）。本机虚拟环境跑后端（无 MySQL，路由替身）；重型命令串行运行；浏览器测试由服务器与用例两个脚本先后完成（起服务器前核对 5173 端口无监听）。
- **后端**：`pytest tests/contracts` 18 项通过；`pytest tests/api` 495 项通过（dev 侧 `#71`/`#80`/`#81` 等单元合入后基线增长，本分支教练替身 60 项）。替身更新一处：`#81` 把 `OutcomeUnknownError` 的 503 消息改为「请求结果尚未确认，请查询原请求」，旧断言按新文案对齐。
- **前端单元**：全量 Vitest 851 项通过（54 个文件，56.05 秒）。S-2 用例初跑失败一次：ConfirmDialog 的取消按钮是 `.btn-primary`、确认（仍然离开）是 `.btn-danger`，修正选择器后通过；三条提交在途出口用例随该轮一起通过。
- **生产构建**：首跑失败——`design-system.spec.ts` 两个父提交各自引入了同名 `COACH_ROWS`（dev 侧课表块是教练课表行，本分支教练管理页块是档案行），TS2451 重复声明；本分支一侧改名 `COACH_PROFILE_ROWS`（提交 `66089ce7`）后重跑通过（5.46 秒）。
- **浏览器测试**：`66089ce7` 上全量 226 项通过 / 0 失败（Edge 通道、`--workers=1`、4.4 分钟；按文件：design-system 70、equipment 43、coaches 21、accounts 16、products 14、schedule 10、notifications 9、member-edit 9、member-create 9、shell 7、members-list 6、member-detail 6、member-archive 6）。服务器脚本起开发服务器，用例脚本跑完并收尾（停服务器、删锁、释放闸）；服务器进程被结束时其脚本退出码 1 属预期。
- **MySQL 沿用核对**：闭包比对对旧基线 `81e854e4` 退出 1（新增 1 个集成测试模块、7 个模块内容不同，即 `#81` 等已合入 dev 单元带入的后端与集成测试）；对 dev 父 `bf8c0709` 退出 0（158 个模块逐模块相同），即本分支与合并没有改任何闭包内模块。排除式差异（`81e854e4..最终头`，排除前端、docs、Web 适配层与替身测试）命中 10 个文件 +616/-75，与 dev 父相对同一基线的排除式差异逐字节相同，本分支在非前端路径零增量。真实 MySQL 全套沿用 `#81` 在 dev 上的结果。
- **静态扫描**：开发记录新增行与提交消息两项扫描对全历史口径 `d298fa15..最终头` 有历史命中（39 与 23 处），逐条归属后全部来自 dev 侧已合入条目或本分支早期轮次的记录；本分支早期的 14 行（协作称谓、本地路径写法、事件触发措辞）本轮一并改为中性表述，本次并入新增的条目与提交消息命中 0，提交消息无 AI 署名。

### [2026-12-12] 建档面板「重新提交」在途出口确认的修正与全量验证

- **环境**：Windows 11、独立工作树、分支 `feat/web-coaches`，修正提交 `d95469aa`（父 `104ebbca`）。本机虚拟环境跑后端（无 MySQL，路由替身）；重型命令串行运行；浏览器测试由服务器与用例两个脚本先后完成（起服务器前核对 5173 端口无监听）。
- **问题**：第二轮独立审核发现：建档提交结果未知后，自动核实或手动「重新确认」得出「查不到」都会把核对状态记为已核对，此后点「重新提交」发出新的 POST，在途期间面板阶段仍是待核实而核对状态仍是已核对，关闭判定返回假——点「取消」直接收起、点表格行或再点「新建教练」直接切换、离开本页直接放行，三条出口都不再确认；迟到的「结果未知且核实失败」没有人接，列表缓存不失效、下一次全新提交换新请求编号，可能建出重复档案。
- **修正**：`CoachCreatePanel.vue` 的 `resubmit()` 通过入参检查后把核对状态复位为未核对——重新提交是一次新的在途建档命令，在途期间三条出口与全新提交同样先确认；同步补 `verifyAsked` 与 `needsConfirm` 两处注释。成功路径与结果未知路径本就复位该标志，401 与被拒路径回到表单态不受影响，提示条文字与按钮主次只依赖核实结论、不受影响。
- **守护用例与变异核对**：面板级「取消」出口一条（`coach-create-panel.test.ts`：对话框取消后留下面板、提示保持查不到的结论、「重新提交」仍显示正在建档并禁用，确认收起才发出 `close`）；页面级辅助函数（首次 POST 503、核实 404、第二次 POST 挂起）覆盖离开本页、再点「新建教练」、点表格行三条出口（`coach-list-page.test.ts`）。变异核对：临时去掉复位行后四个新用例全部失败（失败点均为确认对话框未出现，`coach-create-panel.test.ts:356` 与 `coach-list-page.test.ts:351/365/383` 的 `get('dialog')`），恢复后两文件 33 项全部通过；变异不提交。
- **全量验证**（`d95469aa` 上实跑）：`pytest tests/contracts` 18 项、`pytest tests/api` 495 项通过（1 条 Starlette/httpx 弃用警告，与既往相同）；全量 Vitest 855 项通过（54 个文件）；生产构建通过；全量浏览器测试 226 项通过 / 0 失败（Edge 通道、`--workers=1`、5.0 分钟，按文件分布与上一轮相同）。服务器脚本起开发服务器，用例脚本跑完并收尾（停服务器、删锁）；服务器进程被结束时其脚本退出码 1 属预期。
- **MySQL 沿用核对**：本轮只改前端，真实 MySQL 全套不在本分支重跑，沿用 `#81` 在 dev 上的结果。`d95469aa` 上复核两条命令：对 dev 父 `bf8c0709` 的导入闭包比对退出 0（两侧各 158 个模块逐模块相同）；排除前端、文档、Web 适配层与替身测试目录后的差异比对退出 0（其余路径零差异）。
- **静态扫描**：相对 `104ebbca` 的新增行与两个新提交的消息按公共说明词表扫描 0 命中，提交消息无 AI 署名；功能清单无变化（224 行 × 12 列、UTF-8 BOM，逐格核对无格变化）。

### [2026-12-12] 并入开发分支收款修正头后的验证

- **环境**：Windows 11、独立工作树、分支 `feat/web-coaches`，合并提交 `975a5e9e`（父 `c77c42e7` 与开发分支头 `4a950433`），本机虚拟环境跑后端（无 MySQL，路由替身）。
- **合并核对**：自动合并无冲突；对两个父提交均无删除文件、`git diff --check` 无输出；三份开发记录的条目为两父条目的并集（缺 0、多 0、正文不一致 0）。
- **后端**（合并头实跑）：`pytest tests/contracts` 18 项通过；`pytest tests/api` 495 项通过（1 条 Starlette/httpx 弃用警告，与既往相同）。
- **前端沿用**：`frontend` 与 `src/web` 两个目录的树与 `c77c42e7` 相同，全量 Vitest、生产构建与浏览器用例按树相同沿用 `d95469aa` 的结果（855 项 / 54 个文件、构建通过、226 项 / 0 失败）。
- **MySQL 沿用核对**：真实 MySQL 全套不在本分支重跑，按白名单目录外无差异、后端导入闭包相同沿用开发分支被测提交 `04c6b1a4` 的结果。两条命令复核：排除前端、文档、Web 适配层与替身测试目录后的差异比对对 `04c6b1a4` 与 `4a950433` 均退出 0；导入闭包比对退出 0（两侧各 158 个模块逐模块相同）。

### [2026-12-12] 候补分支并入开发分支与销售订单链头后的合并修正、清欠与收尾验证

- **环境**：Windows 11，独立工作树、分支 `feat/web-waitlist`；合并提交 `e9c487e0`（父 `3cf64c33` 与 dev `4a950433`）与 `b952e4ce`（父 `e9c487e0` 与销售订单分支头 `a1b4e54e`，含 dev `bf8c0709`、教练管理页与销售订单页）。dev 其后又前进到 `ba85852c`，按吸收任务的范围不再追加并入。后端命令在工作树根目录执行，前端的构建与单元测试依次运行，浏览器用例本轮不跑。
- **并入前头的全量数字（引用）**：`3cf64c33` 上 `python -B -X utf8 -m pytest tests/contracts -q -rs -p no:cacheprovider` 12 项通过；`pytest tests/api`（同参数）356 项通过；`frontend/` 下 `npx vitest run` 全量 586 项通过（43 个文件）；`npm run build`（含 vue-tsc 类型检查）通过；全量浏览器用例 148 项通过（Edge 通道、`npx playwright test --workers=1`；按文件 accounts 16、bookings 9、design-system 67、member-create 9、member-detail 6、member-edit 9、members-list 6、schedule 10、shell 7、waitlist 9）。首轮独立审核修正（`d02f0066`、`77ebcf13`、`3cf64c33`）的定向验证与变异核对随各提交完成。
- **合并修正一（`23ce62ae`）**：`b952e4ce` 上 `npx playwright test --list`（只收集用例，不启动浏览器）对 9 个被触及的浏览器用例文件做语法核对，design-system 文件报 Unexpected end of file。逐提交回查：上游 `9b973bb9` 把销售订单用例插入该文件时，订单列表与订单详情两个用例的结尾闭合行没有跟过来（对照 `7342193d` 的销售段原文，110 行只插入了 107 行），错误在并入前就存在。在合并结果上按原文补回 4 行，修正后 9 个文件全部收集成功，共 210 个用例。
- **合并修正二（`73f145d3`）**：定向跑候补相关八个单元文件时 `shell.test.ts` 两条挂整个外壳的横幅用例失败。其一为装配缺失：并入的顶栏未读数轮询要求查询库与通知 API 已装配，两条用例照同文件既有写法补插件与替身（替身的列表调用返回一页空结果）。其二为行为退化：横幅过滤改用逐条判定的 `isHandledOnRoute` 后只保留了建档与报修分支，本分支的预约、取消预约与加入候补三个操作的处理页接管没有跟过来；按同一结构补回两条分支（我的预约页接管 book 与 cancel_booking，我的候补页接管 join_waitlist）。修正后八个文件合计 93 项通过（waitlist-api 10、member-waitlist-page 12、coach-waitlist-page 6、front-waitlist-page 13、book-dialog 10、front-bookings-page 23、session-detail-page-book 11、shell 8）。
- **合并修正三（`6d551b56`）**：收尾全量 Vitest 首跑 999 项中 1 项失败——navigation 的「只有声明了页面的入口算已实现」用例，前台已实现入口的实际值比断言多一个 `/equipment`。改写该断言时漏了开发分支已实现的器械与报修页（管理员与会员两条断言数组原本就含它）；按侧栏渲染顺序补到前台数组末尾，定向复跑 7 项通过后全量复跑 999 项通过。
- **清欠（一个只改文档的提交）**：后端分册 17.2 / 17.4 / 17.5 按路由与服务实现补全候补的角色、查询参数与失败清单（见设计决策同日条目）；12-10 候补条目的来源短号 `d78831d` 更正为 `d78831e`（`d78831d` 在仓库里不存在），并补全量单元测试与浏览器测试的命令行；前端测试说明登记候补的四个新增单元文件（合计 41 项）与三个既有文件的补充用例。
- **收尾四项（合并与修正之后的树上）**：`pytest tests/contracts` 18 项通过；`pytest tests/api` 689 项通过；`frontend/` 下 `npx vitest run` 全量 999 项通过（69 个文件）；`npm run build` 通过（4.01 秒）。
- **独立审核建议不采纳（测试写法与提交历史类）**：S15——中间两个提交（`9e50ce3`、`d78831e`）的测试文件带类型错误，修正落在 `842fd1d`，逐提交检出不能独立过构建；历史不改写，教训（提交前先跑构建）已记在 12-10 候补条目。S16——候补浏览器用例的列表与创建两条拦截规则都匹配同一地址，靠注册顺序区分（后注册先匹配）；其中一处已写注释说明顺序（12-10 条目记录过第一轮因此失败），改为按请求方法分派或收紧匹配会改动已通过的用例，保留顺序写法，后续新增用例沿用同一约定并写注释。

### [2026-12-12] 到课单元并入销售检查点头后的验证

- **环境**：Windows 11、独立工作树、分支 `feat/web-attendance`；合并提交 `292be6a1`（父 `76deb2f5` 与 `1382cf4c`），其后为文档回填提交。本机虚拟环境跑后端（路由替身）；重型命令串行运行，前端单元测试限 4 个工作进程。
- **双父核对**：相对 `1382cf4c` 差异 39 个文件，全部属于到课域新文件、被触及的共享文件与文档；删除行逐条可解释（进度句合并版、路由总表名单路径修正、记录条目重排的 diff 呈现、占位路由删除、浏览器段与导航清单替换）。相对 `76deb2f5` 的删除行为销售检查点侧的措辞修正（共享样式重排、README 与 import 单行化、设计记录孤立标题删除）。backend.md 相对 `1382cf4c` 的 58 行删除逐条核对，无到课内容丢失（到课路由族段完整保留）。双向 `git diff --check` 干净；`package.json` 与锁文件无变化，无需安装。
- **后端**（合并头实跑）：`pytest tests/contracts` 18 项通过（1.38 秒）；`pytest tests/api` 549 项通过（50.85 秒，1 条 Starlette/httpx 弃用警告，与既往相同），数字为销售检查点 495 项加到课域 54 项。
- **前端单元**：全量 Vitest 974 项通过（64 个文件，36.88 秒），数字为销售检查点 913 项加到课域 61 项（`attendance-api` 8、`attendance-list-query` 10、`attendance-session-list-page` 9、`session-roster-page` 20、`booking-actions` 14）；`navigation.test.ts` 定向 7 项通过（管理员已实现清单并集断言）。
- **生产构建**：通过（5.00 秒，含类型检查）。
- **浏览器用例**：不启动浏览器；被合并触及的 11 个用例文件 `--list` 收集 214 条无语法错误，全量浏览器运行留待后续检查点统一执行。

### [2026-12-12] 体测、课程、场地与预约候补检查点的五项全量验证

- **环境**：Windows 11，独立工作树；检查点合并提交 `f585f0a2`（父为链上清理提交 `f29de703` 与开发分支头 `1ed51f35`）。后端命令在工作树根目录执行，前端的构建、单元测试与浏览器用例依次运行，浏览器用例经 Edge 通道单 worker 运行。
- **命令与结果**：在 `f585f0a2` 上：`python -B -X utf8 -m pytest tests/contracts -q -rs -p no:cacheprovider` 33 项通过；`pytest tests/api`（同参数）851 项通过（约 1 分 34 秒）；`frontend/` 下 `npx vitest run --maxWorkers=4` 全量 1287 项通过（89 个文件，43.69 秒）；`npm run build`（含 vue-tsc 类型检查）通过（5.92 秒）；全量浏览器用例 357 项通过 / 0 失败（Edge 通道、`--workers=1`，约 8.2 分钟；按文件：design-system 117、equipment 43、courses 24、coaches 21、venues 21、accounts 16、products 14、measurements 12、schedule 10、shell 7、sales 5、sale-orders 4、bookings 9、waitlist 9、notifications 9、member-create 9、member-edit 9、members-list 6、member-detail 6、member-archive 6）。分组核对与各单元记录一致：体测 5 个文件 103 项、课程 7 个文件 93 项、场地 6 个文件 59 项、教练 6 个文件 66 项。
- **数据库测试**：本分支未重跑真实 MySQL 全套；链分支相对开发分支只有 `frontend/`、`docs/`、`src/web/` 与前端测试目录的差异，`frontend/` 与 `src/web` 的树与并入前相同，按既定口径沿用开发分支被测提交的全套结果。
- **记录口径**：2026-12-08 有一条标题带单元名后缀的旧条目「并入共享页面网格分支与 dev 后的全量用例运行记录」未在本链保留：它的数字与开发日志同日的体测并入条目（合并提交 `adca727` 那次全量运行）相同，运行记录由那条承载，不另留一份。

### [2026-12-10] 入场登记单元的验证

- **环境**：Windows 11、独立工作树、分支 `feat/web-entry`、起点 `7e73e7f`；前端命令在本机串行执行。
- **后端**：`pytest tests/api` 243 项通过（起点 220，入场路由新增 23）。首跑 5 失败均为用例问题：三分支各需显式设置替身返回的视图；422 的 fields 实际带判别键值（如 `source.visit_gym_card.gymCardId`），按实际行为修订期望后全过。
- **单元**：全量 Vitest 536 项通过（40 个文件；起点 512/37）。新增 `entries-api.test.ts` 6 项、`entry-register-page.test.ts` 13 项、`pending-register-entry.test.ts` 4 项，并扩充 `pending-commands.test.ts`（规格登记补入场项，类型检查覆盖该文件）与 `shell.test.ts`（入场横幅用例）。页面用例首跑暴露两处实现问题：`invalidateQueries` 的键不解包响应式引用（改传当前值）、离开确认对话框需要打桩 `showModal` / `close`。
- **构建**：`npm run build` 通过；类型检查拦下两处（`owner` 以响应式引用传给 `string` 参数、守卫测试把 `authorization: null` 写进 `Partial` 覆盖）。
- **浏览器**：按单元过滤器运行 `npx playwright test`（入场与设计系统两个文件）。`entries.spec` 首跑 4/6，两处失败一为断言与实现不一致（结果卡来源未带卡名，页面补 `sourceNameFor` 后显示「次卡 30 次卡（编号 32）」）、一为核实编号是页面新生成的随机 UUID（断言改按 UUID 形状），第二跑 6/6；`design-system.spec` 46/46（含新增入场页布局核对 1 项）。
- **已知项**：全量浏览器测试 121 项通过 / 0 失败，在首轮独立审计修正后的 `b44aadb` 上运行（见下方修正条目）；`test_mysql_cli_reaches_login_and_exits` 仍为仓库基线已知失败项。

### [2026-12-10] 入场登记单元首轮独立审计修正的验证
- **环境**：Windows 11，同一独立工作树（分支 `feat/web-entry`）；前端命令在本机串行运行。
- **处理**：独立审计发现两条阻塞与若干应修：结果未知且自动核实也失败时页面落回登记表单、换会员后显示上一位会员的结果卡、带记录进入时地址栏与待核实内容脱节、卡详情缓存不失效、会员加载失败状态未实现、多处失败分支无用例。修正集中在页面状态机（核实先进面板再核实、换会员重置、地址栏对准后再核实、定论与拒绝后的缓存失效、会员详情错误态），配套单元用例新增九条、改写一条；浏览器用例「横幅跳转处理页」改写末尾断言。
- **验证**：`5cf35da` 上 `pytest tests/api` 243 项通过、`frontend/` 目录 `npx vitest run` 全量 545 项通过（40 个文件，入场页文件 22 项）、`npm run build` 通过、`npx playwright test` 按单元过滤器运行入场 6 项与设计系统入场布局 1 项通过；`b44aadb`（结果卡说明对三种来源成立）上入场页测试文件 22 项通过，并在此提交上复跑全量：`pytest tests/api` 243 项通过、全量 Vitest 545 项通过（40 个文件）、`npm run build` 通过、全量浏览器测试 121 项通过 / 0 失败（Edge 通道，约 2.2 分钟；按文件：`accounts.spec.ts` 16、`design-system.spec.ts` 46、`entitlements.spec.ts` 7、`entries.spec.ts` 6、`member-create.spec.ts` 8、`member-detail.spec.ts` 6、`member-edit.spec.ts` 9、`members-list.spec.ts` 6、`schedule.spec.ts` 10、`shell.spec.ts` 7）。
- **导入闭包**：本轮只改前端、测试与文档；`b44aadb` 上依赖 MySQL 的测试所导入的模块与起点 `7e73e7f` 相同（各 136 个模块），数据库测试沿用起点口径，本轮未重跑。

### [2026-12-12] 容器部署说明的闭合复核与修正

- **环境**：Windows 宿主，独立工作树，只改文档；核对对象是并入开发分支头 `ba85852c` 之后的合并提交 `8673b1fc`。本轮不启动容器、不连接 MySQL。
- **复核结论**：独立评审对照代码与三份开发记录核对生产复测的文档增量，阻塞 0 项、应修 1 项、建议 3 项。应修的一项是部署说明的升级步骤与常见失败没有跟上结构检查的登记修正（`a8f6106a`）：结构检查除了必需表和结构版本，还核对操作记录表的操作约束是否列出全部登记操作名（`report_fault` 与 `create_coach`）。
- **事实依据**：`src/db/connection.py` 的 `outdated_operation_check_message` 在缺少登记操作名时输出「数据库结构过期，操作记录表的操作约束不含 <操作名>」，缺多个时按登记顺序逗号并列，并指向全新数据库重新初始化；引导脚本对非空库执行 `db check`，子命令失败后 Web API 不启动。现有生产数据卷是首次部署（检出 `f51ae137`）时初始化的，当时的建表脚本不含 `create_coach`，按原文档升级会被拒绝启动。这一条来自读代码与该修正自带的集成场景，本轮没有在真实 MySQL 上执行升级；对应场景的结果以专用测试环境的全套运行为准。
- **修正**：`docs/deployment.md` 的升级说明同时覆盖结构版本与操作约束两类拒绝，并写明旧脚本建成的数据库会落在后一类；常见失败一条改为「数据库已非空、结构版本不符或操作约束过期」，补第三种提示文案与处置，并把第二类的处置与它统一（都没有迁移脚本；确认不要旧数据时 `docker compose down -v` 后重新启动，数据库按全新库初始化，演示数据需在 `.env` 开启；要保留旧数据时导出导入不在本说明范围）；「在目标服务器上部署」的第 5 步补一句在已有数据卷上升级可能被启动检查拒绝的提示。`docs/README.md` 启动 Web API 的排错一句补上操作约束过期。`frontend/README.md` 生产部署段的过时前提改为「可用的数据库和已生成的演示账号」。
- **记录口径**：部署分支自己的 2026-12-11 条目里，「这些外部验证」写明所指为真实 compose 演练、VM 部署与网关链路；「本机没有 Docker」改为「Windows 宿主不直接运行 Docker（Docker、MySQL 与 Compose 在同机 VM 上执行）」，小标题改为「静态核对（不启动容器）」；2026-12-07 的部署演练条目补指向 2026-12-12 的「固定名称部署的 VM、VPS 与重启数据保留复测（deploy/compose）」条目，并注明 TLS 证书签发未覆盖。开发分支带入条目里的同类表述与内部用语不在这次修正范围内。
- **关闭确认**：修正后由另一名评审复核，应修 1 确认关闭（提示文案与代码生成结果逐码点相同；`f51ae137` 的建表脚本确实不含 `create_coach`，生产数据卷升级准确落在「操作约束过期」）。复核指出记录里两处陈述不实：登记修正 `a8f6106a` 不是随开发分支头 `ba85852c` 带入的，而是经本分支的合并提交 `0d44dbbd` 进入；「没有重跑测试」与实际跑过合同测试不符。两处已改正，建议项（沿用写成条件句、升级提示、第二类与第三类处置统一、指向写明条目标题）一并处理。
- **验证**：只改文档，前端测试与 MySQL 集成用例没有重跑；改后在 Windows 宿主运行 `pytest tests/contracts -q`，27 项通过，`git diff --check` 无输出。被测提交 `0d44dbbd` 的真实 MySQL 全套在专用测试环境运行中；该全套通过后，这次只改 `docs/` 与 `frontend/` 下文档的提交按两条命令沿用其结果：后端导入闭包逐模块相同（两侧各 158 个模块）、前端 / 文档 / Web 适配层 / 替身测试目录之外无差异。

### [2026-12-12] 体测、课程、场地与预约候补并入开发分支新头后的五项复验

- **环境**：Windows 宿主，独立工作树；实跑头 `87e46033`（并入开发分支头 `ea3c0f26` 的合并提交 `f1ed46a5` 之后只改文档的提交，代码与合并提交相同）。后端命令在工作树根目录执行，前端的构建、单元测试与浏览器用例依次运行，浏览器用例经 Edge 通道单 worker 运行。
- **命令与结果**：`python -B -X utf8 -m pytest tests/contracts tests/api -q -rs -p no:cacheprovider` 893 项通过（96.57 秒；开发分支新增 `test_compose_contracts.py` 8 项、既有的 `test_backend_contracts.py` 补 1 项，比上一检查点的 884 项多 9 项）；`pytest tests/contracts/test_feature_list.py` 单独运行 15 项通过；`frontend/` 下 `npx vitest run --maxWorkers=4` 全量 1289 项通过（89 个文件）；`npm run build`（含 vue-tsc 类型检查）通过（5.88 秒）；全量浏览器用例 357 项通过 / 0 失败（Edge 通道、`--workers=1`，约 7.6 分钟；用例文件与上一检查点相同）。
- **数据库测试**：未在本头重跑真实 MySQL 全套；按「白名单目录外无差异、后端导入闭包相同」沿用被测提交 `0d44dbbd` 在专用测试环境的全套结果（3111 项通过）。

### [2026-12-12] 到课、入场、权益与赠卡规则这一批检查点的五项全量验证

- **环境**：Windows 宿主，独立工作树，不连数据库。全量浏览器用例在头 `efafdc73` 上运行；其余四项在并入开发分支头 `2e7d860f` 之后的合并提交 `dc029843` 上运行，并入前后 `frontend/` 与 `src/web` 的树相同。后端命令在工作树根目录执行，前端命令在 `frontend/` 下执行；浏览器用例经 Edge 通道单 worker 运行。
- **命令与结果**：`python -B -X utf8 -m pytest tests/contracts tests/api -q -p no:cacheprovider` 1060 项通过（85.41 秒）；`npx vitest run --maxWorkers=2` 全量 1512 项通过（109 个文件，90.96 秒）；`npm run build`（含 vue-tsc 类型检查）通过（5.00 秒）；`npx playwright test --list` 列出 24 个文件 416 条；全量浏览器用例 416 项通过 / 0 失败（约 5.1 分钟；按文件：design-system 134、equipment 43、courses 24、coaches 21、venues 21、accounts 16、attendance 16、products 14、gift-rules 12、measurements 12、schedule 10、bookings 9、member-create 9、member-edit 9、notifications 9、waitlist 9、entitlements 8、shell 7、entries 6、member-archive 6、member-detail 6、members-list 6、sales 5、sale-orders 4）。分组核对与各自记录一致：到课 16 项、入场 6 项、权益 8 项、赠卡规则 12 项。
- **数据库测试**：未在本头重跑真实 MySQL 全套；按「允许差异的目录之外无差异、后端导入闭包相同」沿用被测提交 `0d44dbbd` 在专用测试环境的全套结果（3111 项通过）。

### [2026-12-12] 报表单元并入销售检查点头后的验证

- **环境**：Windows 11、独立工作树、分支 `feat/web-reports`，合并提交 `ec1adb6b`（父 `57a7d4b9` 与销售检查点头 `1382cf4c`，后者已含开发分支头 `ba85852c`），本机虚拟环境跑后端（无 MySQL，路由替身）。
- **合并核对**：冲突文件 12 个按「两侧新增都保留、共有以并入对象为准、并入对象顺序在前」解决；对并入对象无删除文件；三份开发记录条目为两父并集（缺 0、多 0、正文不一致 0），对两父的行级逐段比对无丢段错位。
- **后端**（合并头实跑）：`pytest tests/contracts` 18 项通过；`pytest tests/api` 523 项通过（并入对象基线 495 项加报表 28 项，1 条 Starlette/httpx 弃用警告与既往相同）。
- **前端**（合并头实跑）：全量 Vitest 983 项通过（64 个文件，`--maxWorkers=4`；报表单元 70 项）。
- **合并缺陷修正**：`design-system.spec.ts` 顶部冲突解决时丢失 `openAccounts` 的结束括号，报表常量与 `openReports` 被嵌进函数体内，`vue-tsc` 报 TS1005（文件尾缺 `}`）；恢复该括号（提交 `5231e1ac`）后生产构建通过，触及的 `design-system.spec.ts` 与 `reports.spec.ts` 经 `npx playwright test --list` 列出 84 项（语法核对，不起浏览器）。
- **MySQL 沿用核对**：真实 MySQL 全套不在本分支重跑，按白名单目录外无差异、后端导入闭包相同沿用开发分支被测提交 `04c6b1a4` 的结果。两条命令复核：排除前端、文档、Web 适配层与替身测试目录后的差异比对对 `04c6b1a4` 退出 0；导入闭包比对退出 0（两侧各 158 个模块逐模块相同）。

### [2026-12-12] 到课这一批修正后在最终头上重跑的五项全量

- **环境**：Windows 宿主，独立工作树，不连数据库。本轮修正两项：删除并入入场登记页时带回的重复会员选择器样式分节，补回两份说明里并入时丢失的浏览器用例登记与接口拦截概览句。五项全部在修正后的头 `3686c5fd` 上串行运行。
- **命令与结果**：`python -B -X utf8 -m pytest tests/contracts -q -rs -p no:cacheprovider` 43 项通过（1.35 秒）；同参数 `pytest tests/api` 1017 项通过（114.71 秒），两项合计 1060 项，与检查点合计相同；`frontend/` 下 `npx vitest run --maxWorkers=2` 全量 1512 项通过（109 个文件，93.66 秒）；`npm run build`（含 vue-tsc 类型检查）通过（5.62 秒）；`npx playwright test --list` 列出 24 个文件 416 条；全量浏览器用例 416 项通过 / 0 失败（Edge 通道、单工作进程，约 7.3 分钟）。
- **数据库测试**：本轮未连接数据库；修正后的头与被测提交 `0d44dbbd` 之间允许差异的目录之外无差异、后端导入闭包相同（两侧各 158 个模块），其专用测试环境全套结果（3111 项通过）继续适用。

### [2026-12-12] 最后一组页面检查点的五项全量与注释修正后的三项重跑

- **环境**：Windows 宿主，独立工作树（分支 `stack/fe-g5b`，范围起点 `acd24aeb`），不连数据库。两个 pytest 项在头 `4828f326`（并入开发分支头 `b512a212` 的合并提交）上运行；其后按独立审核建议改写排课共用动作文件的一行注释（提交 `d3f35013`，只改 `frontend/` 下一个文件，`tests/` 与后端 `src/` 无变化），全量 Vitest、生产构建与全量浏览器用例在该提交上重跑，两个 pytest 项不在其上重跑。
- **命令与结果**：`python -B -X utf8 -m pytest tests/contracts -q -rs -p no:cacheprovider` 43 项通过（1.34 秒）；同参数 `pytest tests/api` 1127 项通过（129.58 秒），两项合计 1170 项，均在 `4828f326` 上；`npx playwright test --list` 列出 29 个文件 481 条（用例文件未改，两个提交上相同）。头 `4828f326` 上全量浏览器用例 481 条中 480 项通过、1 项失败（Edge 通道、单工作进程，约 9.0 分钟）：「mock：停售产品先弹确认对话框写明后果，确认后显示成功提示并更新状态徽标，只有一次请求」（`products.spec.ts`）在点击「停售」前等待产品详情键值清单包含「销售中」超过 5 秒超时；产品域代码与用例自 `b512a212` 起无改动（`git diff b512a212..4828f326 -- frontend/src/features/products frontend/tests/e2e/products.spec.ts frontend/tests/unit/products` 无输出），`products.spec.ts` 定向重跑 14 项全部通过（14.3 秒，含该用例），超时原因未确定。提交 `d3f35013` 上 `npx vitest run --maxWorkers=2` 全量 1779 项通过（127 个文件，110.20 秒）；`npm run build`（含 vue-tsc 类型检查）通过（5.33 秒）；全量浏览器用例 481 项全部通过 / 0 失败（Edge 通道、单工作进程，约 7.9 分钟；按文件：design-system 149、equipment 43、courses 24、venues 21、coaches 21、attendance 16、accounts 16、products 14、reviews 12、measurements 12、gift-rules 12、shell 11、schedule 10、reports 10、waitlist 9、recommendations 9、notifications 9、member-edit 9、member-create 9、bookings 9、logs 8、entitlements 8、member-archive 7、scheduling 6、members-list 6、member-detail 6、entries 6、sales 5、sale-orders 4）。
- **数据库测试**：本轮未连接数据库；专用测试环境在头 `4828f326` 上的真实 MySQL 全套结果为 3837 项通过、201 条警告、24 分 02 秒、退出码 0，`d3f35013` 与其后的提交只改 `frontend/` 与 `docs/` 两个目录的文件（允许差异的目录之外无差异、后端导入闭包相同），全套结果继续适用。
