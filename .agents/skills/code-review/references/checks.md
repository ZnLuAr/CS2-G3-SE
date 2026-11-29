# 机械检查

规则正文在 AGENTS.md「说明要求」与 backend.md 对应章节，这里只列检查命令和规则位置。grep 命中不等于违规，逐条看；贴真实输出，失败就说失败。命令里的 `git diff` 按审计范围替换：工作区未提交改动照抄；已暂存改动用 `git diff --cached`；commit 范围用 `git diff <base>..<head>`。不替换的话，后两种范围在干净工作区下输出为空，会被当成没有违反。

## 返回类型与异常（AGENTS.md 说明要求；backend.md 4.1、10.1）

- 查询单条：找到返回 View，找不到抛 `NotFoundError`；查询列表返回 `Page`，空结果是 `Page(items=[], total=0)`；修改返回 View 或抛异常。失败不以 `None`、裸列表、`True` / `False` 返回。
- 异常选择对照 backend.md 10.1 的分类表：输入不合法 `InvalidInputError`；账号失效 `AuthenticationError`；没权限 `PermissionDenied`；记录不存在或对操作者不可见 `NotFoundError`；状态不允许 `InvalidState`；唯一值、重复请求或并发冲突 `ConflictError`；文件、终端或外部工具不可用 `ResourceError`；数据库失败 `StorageError`；提交确认丢失 `OutcomeUnknownError`（`StorageError` 的子类，携带 `request_id`）。不用通用 `Exception` 或 `ValueError`。

```bash
git diff | grep -n "return None"
git diff | grep -nE "return (True|False)" | grep -v "def _"
```

## 事务与锁（backend.md 4.4、6、12.4）

- 事务只在用例层（`*_logic.py`）通过 `src/db/connection.py` 的 `transaction` 提交或回滚；仓储（`*_repo.py`）不提交。一个业务操作涉及多个表时用同一事务。
- 并发操作用 `FOR UPDATE` 锁定读；多资源按固定顺序（通常按 ID 升序）加锁；锁内重新读取最新数据，不用锁外读的旧值。
- 典型锁顺序：销售产品锁定会员 → 产品 → 读最新到期日；预约课次锁定会员 → 课次 → 产品 → 读最新容量与余额；取消课次先收集预约列表，再按会员 ID 排序逐个锁定。

```bash
git diff src/db/*.py | grep -nE "session\.(commit|rollback)\(\)"
git diff | grep -nE "FOR UPDATE|lock_"   # 列出改动碰到的锁定读，逐个核顺序与锁内重读
```

## 字段类型（backend.md 4.2）

金额 `Decimal` 用字符串构造；纯日期 `date`，带时区时刻 `datetime`（内部 UTC）；状态值用 `Literal` 固定英文值；可空字段用 `None`，不用空字符串。

```bash
git diff | grep -n "float" | grep -iE "price|amount|balance"
git diff | grep -n "Decimal(" | grep -v 'Decimal("'
```

## 输入、SQL 与密码（AGENTS.md 安全检查；backend.md 12.8、13.9）

```bash
# f-string 里直接写 SQL
git diff | grep -nE "f[\"'].*(SELECT|INSERT|UPDATE|DELETE)"

# 密码进日志或输出
git diff | grep -n "password" | grep -iE "log|print"

# 调试残留
git diff | grep -nE "^\+.*\bprint\(|TODO|FIXME|XXX"
```

逐条看：

- 外部输入是否校验类型、长度、格式、范围（各领域的输入约束在 backend.md 对应章节）；批量操作是否对每条记录检查权限。
- 动态表名或字段名是否走固定白名单。
- 每个业务方法开头是否 `verify_actor`，数据范围是否符合角色：会员只能操作自己的数据；教练只操作自己的课次和有授权的会员；前台可代办会员业务；管理员按领域合同，体测明细仅会员本人与授权教练可见。
- 账号停用后现有 Actor 能否继续操作（服务层是否重新验证）；会员查询别人的数据是否返回 `NotFoundError`（不暴露存在性）。
- 错误消息与日志的脱敏范围对照 AGENTS.md 安全检查列出的几类敏感信息。

## 幂等（backend.md 12.7）

关键操作（销售、预约、入场、建档）带 `request_id`：相同 `request_id` 加相同输入返回原结果；输入不同抛 `ConflictError`；提交结果未知抛 `OutcomeUnknownError` 并携带 `request_id`，由调用方按编号核实。

## 业务规则对照

按改动涉及的领域读 backend.md 对应章节逐条核，规则正文不在这里重抄：

| 改动涉及 | 读 backend.md |
|---|---|
| 产品、销售、权益、会员档案 | 12.1 核心业务关系、12.3 服务接口与行为 |
| 预约与取消 | 13.3 |
| 签到、消课、缺席 | 13.4 |
| 门禁与预约特殊入场资格 | 13.5 |
| 账号、登录、档案关联、操作日志 | 9.2、11.1 |
| 器械与维修 | 14.2 |
| 候补、通知、推荐 | 16.2～16.4 |

## 性能（backend.md 12.9、13.10）

循环内查库（N+1）、列表是否强制分页且有默认与最大页大小、新查询条件是否有索引覆盖、缓存是否有失效、会话与文件句柄是否释放、长锁是否及时释放。

## 验证命令

入口与配置见 `tests/README.md`：

```bash
python -B -X utf8 -m src.cmd.test unit
python -m pytest tests/contracts tests/api -q
python -B -X utf8 -m src.cmd.test mysql --config config.test.json   # 或 all
```

数据库测试是推送 `origin` 前的必要环节，本地入口或 labs 通道二选一，基线与例外见 AGENTS.md「测试环境」。
