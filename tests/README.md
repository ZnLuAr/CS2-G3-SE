# 后端测试

> English version: [README.en.md](README.en.md)

测试按验证范围分类，公共资源由 `conftest.py` 装配。新增用例放入对应目录，并在开发备注中关联功能 ID，例如 `BOOK-01` 的预约用例或 `TEST-06` 的并发检查。

| 目录 | 职责 | 用例 |
|---|---|---|
| `contracts/` | 通过静态解析核对类型、公开签名、SQL、架构、容器编排与功能清单交付格式合同 | 后端声明与 v4 结构一致性；部署 Compose 的服务名、容器名、回环发布与冷启动健康窗口；功能清单格式契约（编码与换行、列结构与必填说明列、编号形态与唯一性、取值白名单、引用完整性、模块归组与模块内编号顺序）；初始结构脚本的外键、预约授权索引与单列唯一声明；Web 查询参数约束的声明形式和 `src/web/schemas.py` 顶层定义的唯一性 |
| `unit/` | 使用替身隔离数据库、输入和外部资源 | 各领域的用例层（Logic）、领域服务（Service）与命令行交互；配置、数据库命令、容器引导脚本、日志、资源清理、周期任务（Worker）与初始脚本的索引比对规则；`db/` 下各仓储和报表服务的 SQL 形状、绑定参数与装配 |
| `api/` | 使用 FastAPI TestClient 与 Logic 替身验证 HTTP 适配 | 登录、身份、退出、令牌和错误响应；会员、教练、课程模板、标签、场地、课次与排课、预约与候补、到课、评价、入场、销售、产品与赠卡规则、权益、器械、体测、站内通知、课程推荐、报表、账号与日志查询各路由的请求转参、返回类型与异常映射；查询参数约束的运行期表现 |
| `integration/` | 使用独立 MySQL 测试库验证持久化与完整调用 | 在 MySQL v4 结构上验证各领域的落行、约束、幂等回放、锁与并发、事务回滚，覆盖会员、账号、教练、课程模板与标签、场地与课次查询、排课与取消课次、预约与候补、消课与缺席处理、门禁入场、销售、产品仓储与赠卡规则、权益、器械与报修、体测、站内通知、课程推荐、评价、收款查询与报表；另有结构初始化与版本检查、演示数据、合同索引、完整性错误的异常类别、CLI 启停和连接池的会话设置 |
| `support/` | 共享 fixture、替身与比对规则（测试准备与清理资源） | CLI 与数据库命令子进程回收、MySQL 结构与数据清理、时间替身（含课程推荐的时刻换算）、初始脚本解析与索引比对规则、sqlalchemy 替身 |

浏览器端测试放在 [`frontend/tests/`](../frontend/tests/)，命令见[前端说明](../frontend/README.md)。

## 准备与执行

前提：Python 3.10 以上。在仓库根目录创建虚拟环境并激活，随后安装所需运行依赖和测试工具：

```bash
python -m pip install -r requirements/all.txt -r requirements/dev.txt
python -B -X utf8 -m src.cmd.test unit
```

默认入口执行契约、单元和 API 适配测试，成功返回 0。API 测试需要 Web 依赖；出现跳过时先查看原因，再按上面的命令补齐依赖。单独核对公共声明时，可只用标准库运行：

```bash
python -B -X utf8 -m unittest discover -s tests/contracts -p test_backend_contracts.py -v
```

单独定位一类测试时，使用当前虚拟环境的 pytest：

```bash
python -m pytest tests/unit -q
python -m pytest tests/api -q -rs
python -m pytest tests/contracts -q
```

测试报告列出运行数、失败数和跳过原因。断言失败时同时检查业务输入、返回值和副作用；导入失败时确认已激活虚拟环境，且终端所在目录包含 `main.py`。

完整合同目录还核对销售来源与规则版本的复合外键；单文件的标准库命令只运行公开声明检查。单元测试包含推荐快照交换期间保留新刷新请求的用例；API 测试包含 BIGINT 字符串编号和统一错误响应。

功能清单的格式测试按字节检查换行符。Windows 上 Git 可能将 `docs/feature-list.csv` 检出为 CRLF，导致测试提示“文件包含回车符（CR）”。先保存编辑器里的修改，在仓库根目录运行以下命令，将文件中的 CRLF 转为 LF，再复测清单。转换会保留 UTF-8 BOM 和已保存的内容。

```bash
python -c "from pathlib import Path; p = Path('docs/feature-list.csv'); p.write_bytes(p.read_bytes().replace(b'\r\n', b'\n'))"
python -m pytest tests/contracts/test_feature_list.py -q
```

如果仍提示含有回车符，用编辑器检查是否存在单独的 CR。修改后以 UTF-8 BOM 编码和 LF 换行保存。

## MySQL 集成测试

准备可连接的 MySQL 8.4 实例和专用的 `_test` 数据库。复制 `config.test.json.example` 为 `config.test.json`，保留 `test_database: true`，填写连接信息。PowerShell 在仓库根目录执行：

```powershell
$env:TEST_DB_PASSWORD = Read-Host '测试库密码' -MaskInput
python -m src.cmd.test mysql --config config.test.json
python -m src.cmd.test all --config config.test.json
```

`Read-Host -MaskInput` 需要 PowerShell 7.1 以上；其他终端可通过本地测试配置填写密码。测试会清理专用库的结构或业务数据，应选择仅用于测试的数据库。

统一入口先持有数据库命名锁，再启动 pytest；fixture 复核测试库名、连接和锁归属。CLI 子进程停止后才清理数据库，测试结束释放连接。用例在连接上把会话级锁等待超时（`innodb_lock_wait_timeout`）调短后，连接归还连接池时这一项恢复为服务器默认值，由 `integration/test_session_settings.py` 守护；其他会话级设置不在恢复范围内，用例改了要自行还原。配置缺失、库名不符或锁被占用时命令返回失败；先检查配置和占用测试进程，再重新执行。直接 pytest 时 MySQL 用例显示显式跳过提示。

## 推送前的数据库测试

推送分支到协作远端 `origin` 前，先取得覆盖当前提交范围的 MySQL 测试结果：在上面的本地入口运行全套测试（`mysql` 或 `all` 模式），或使用下面的 labs 测试通道，并把环境、命令、通过数与失败原因记入测试笔记。

分支上已有一次全套结果、被测提交是当前提交的祖先时，先做两条核对再决定是否沿用：

- 从被测提交到当前提交只改了 `frontend/`、`docs/`、`src/web/`、`tests/api/`、`tests/unit/` 与 `tests/contracts/` 下的文件。在仓库根目录用 Git Bash 执行下面的命令，把 `<被测提交>` 换成那次全套结果的被测提交，没有输出即成立：

  ```bash
  git diff --name-only <被测提交>..HEAD -- . ':!frontend' ':!docs' ':!src/web' ':!tests/api' ':!tests/unit' ':!tests/contracts'
  ```

- 后端的导入闭包（从数据库集成测试、测试支撑代码和命令行入口出发，沿导入关系能到达的仓内模块组成的集合）与被测提交逐模块相同，模块组成与每个模块的内容都没有差异。比对脚本不在仓库里；脚本名与结果记入测试笔记，没有脚本时按不成立处理。

两条都成立可以沿用那次结果；任一条不成立，或改动了上述目录之外的文件（例如 `.github/`、本文件）时，在最终提交上重跑全套。子集结果不能替代全套。

### labs 测试通道

专用测试环境（labs）在真实 MySQL 8.4 上串行运行 `all` 模式的全套测试。通道检出并测试的是推送上去的提交，先提交再推送。

前提：向项目发起人索取 git 主机地址与 `labs` 账号密码。首次使用时在仓库根目录添加远端，随后推送待测分支：

```bash
git remote add test https://labs@<git 主机>/cs2-group3-se.git
git push test HEAD
```

首次推送按提示输入密码，之后由凭据管理器保存。推送期间远端逐行回显测试输出，结束时给出一行“完成”，带分支、提交、退出码与服务器上的报告路径。

常见失败：

- 提示“已有测试在运行”时，分支已更新但本次没有运行测试，等对方结束后重新推送；
- 认证失败时核对 `labs` 账号密码和远端地址；
- 出现失败时，按回显中的用例名定位，修复后重新推送。

## 补充业务用例

Logic 和 Service 的正常、边界、权限拒绝测试放在 `unit/`，按领域命名文件，例如 `test_member_logic.py`；一次操作检查返回的 View、事务结果和失败后资源释放。仓储 SQL、原子写入与并发用例放在 `integration/`，该目录自动标记 `mysql`，使用 `initialized_mysql_database` fixture 准备结构。需要观察锁等待超时的并发用例直接在取出的连接上执行 `SET SESSION innodb_lock_wait_timeout = 1`，用例里不必恢复。

器械与体测的汇总计算不连接数据库，相关正常、空数据、重复编号和跨会员用例见 `tests/unit/test_equipment_measurement_statistics.py`。仓库根目录可运行 `python -B -X utf8 -m examples.statistics_demo` 查看固定数据的统计输出。

课程评价单元测试覆盖服务校验、用例重试和 CLI 交互。评价集成测试使用预置预约，在 MySQL 中验证持久化、授权分页、账号停用、行锁、写入回滚和并发防重。

会员档案单元测试覆盖输入校验、权限、幂等命中与冲突、用例层事务和日志；CLI 交互用例见 `test_member_cli.py`（建档、详情、列表筛选、修改、归档恢复与按请求编号核实）；集成测试使用预置账号与档案，在 MySQL 中验证建档同一请求编号并发的唯一约束回放；列表筛选分页、角色可见范围、改资料与时间戳，以及归档恢复的写入、权限、关联数据保留与并发的用例见 `test_member_profile.py`。

器械单元测试覆盖输入校验、权限矩阵、状态机、锁序、用例层日志与 CLI 交互，仓储 SQL 用替身会话核对形状（`tests/unit/db/test_equipment_repo.py`）；集成测试 `tests/integration/test_equipment.py` 在 MySQL 中验证资产编号唯一与并发同编号恰一胜、报修记录与状态同事务及失败全回滚、完成维修成对写入与解决字段成对的 CHECK 约束、历史排序与报废终态、并发报修与报废竞争；`tests/integration/test_equipment_request.py` 验证报修请求编号的落行与回放、按请求编号核实、同编号并发。

门禁入场单元测试覆盖输入校验、权限、幂等回放、同日复用与次卡扣次、用例层重试与 CLI 交互，仓储 SQL 用替身会话核对形状、参数与来源互斥校验（`tests/unit/db/test_gym_entry_repo.py`）；集成测试 `tests/integration/test_gym_entries.py` 在 MySQL 中验证同一会员同日并发只产生一条入场、次卡余额只扣一次、扣次与操作记录一同回滚、同日再次登记保留首次来源、同编号回放、归档会员的来源限制、来源三选一约束与预约唯一约束、同编号不同操作者冲突、首日并发登记的死锁重试，以及预约来源入场与取消预约、取消课次交叉时按提交先后得到的结果。

例如办卡与收款的原子性测试，应在收款写入处注入故障，再检查订单、付款与卡记录一同回滚。API 用例检查 HTTP 字段与错误动作，并使用替身控制业务结果。
