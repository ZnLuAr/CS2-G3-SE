# Skills 库

项目协作技能库，供各种 agent 工具使用。放在 `.agents/skills/` 是因为它是项目协作资产而不是个人配置，需要版本控制和团队共享。入口在根目录 `AGENTS.md` 的「工作流程」表：什么阶段读哪个 skill、读完产出什么。

## 清单

适用范围以各目录 `SKILL.md` 的 `description` 为准，这里不重抄。

| skill | 管什么 |
|---|---|
| [code-design](code-design/SKILL.md) | 动手前的设计方法与设计目标 |
| [code-review](code-review/SKILL.md) | 对一份 diff 做代码审计 |
| [doc-audit](doc-audit/SKILL.md) | 架构文档与代码双向一致性审计 |
| [doc-writing](doc-writing/SKILL.md) | 面向读者文档的表达规范 |
| [frontend-design](frontend-design/SKILL.md) | 新建或调整界面时的视觉方向 |

## 目录约定

```
.agents/skills/<name>/
  SKILL.md          frontmatter 只有 name 和 description；正文只有方法、判据、输出要求
  templates/        产出物的骨架：报告、操作指引
  references/       到某一步才用的清单和分类：自查清单、检查命令、边界分类
```

- `description` 是决定读不读这个 skill 的唯一依据：一到两句，写清管什么、什么时候用、产出什么，范围写准（写宽了误读，写窄了漏读）。
- `SKILL.md` 写明到哪一步读哪个 `templates/` 或 `references/` 文件。只是到某一步才用的清单和骨架不放在正文里；判断方法和正反例留在正文。
- 一条规则只在一个文件里定义：项目硬规则在 `AGENTS.md`，设计判断在 code-design，审计判断与纪律在 code-review，文档表达在 doc-writing，测试入口与命令在 `tests/README.md`。别处需要时写一句指向，不重抄。

## 添加新 skill

1. 在 `.agents/skills/` 下建目录，写 `SKILL.md`，frontmatter 的 `name` 与目录名一致。
2. 需要时加 `templates/`、`references/`，在 `SKILL.md` 里写明读取时机。
3. 在 `AGENTS.md`「工作流程」表里登记阶段与产出，在上面的清单加一行。
