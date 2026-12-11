# 技能库（Skills）

这里的每个 `SKILL.md` 都是一条可被 Agent 按需加载的操作规范，用来存放“本地离线模型不一定知道、并且会随软件版本变化”的程序性知识，例如 Windows 11 的快捷键、Office 菜单路径、浏览器设置入口。

技能是**操作规程**，不是说明文档：每条都要能直接映射到现有的鼠标 / 键盘动作，并写清成功判据和禁止做法。

## 目录约定

```text
skills/
├── windows/
│   └── task-manager/
│       └── SKILL.md
├── office/
│   └── excel-summary-sheet/
│       └── SKILL.md
└── browser/
    └── chrome-clear-browsing-data/
        └── SKILL.md
```

- 文件名固定为 `SKILL.md`；
- 目录名用 kebab-case；建议与 frontmatter 的 `name` 一致，或作为 `name` 的后缀（例如 `windows/task-manager` 对应 `name: windows-task-manager`）；
- 一条技能只讲一件事（一个应用 / 一个对话框 / 一个操作簇）。

## 最小模板

```markdown
---
name: windows-task-manager
description: 在 Windows 10/11 中打开任务管理器、结束进程。
version: 1
priority: 80
risk: low
os: [windows]
apps: ["任务管理器", "Task Manager"]
triggers:
  goal_keywords: [任务管理器, 结束进程, taskmgr]
  goal_patterns: ["(结束|关闭).*(进程|任务)"]
  screen_keywords: [任务管理器, 进程]
last_verified: 2026-12-11
---

## 推荐做法

直接按 `Ctrl + Shift + Esc` 打开任务管理器。

## 过时 / 不推荐

不要默认用 `Win + R` → `taskmgr` 中转。

## 成功判据

屏幕上出现标题为“任务管理器”的窗口。

## 常见坑

任务管理器可能以精简模式打开，需要点击“更多详细信息”。
```

## 字段说明

| 字段 | 必填 | 说明 |
|------|------|------|
| `name` | 是 | 全局唯一，小写 kebab-case |
| `description` | 是 | 一句话，≤ 120 字 |
| `version` | 否 | 内容版本，默认 1；修改后递增 |
| `priority` | 否 | 冲突排序，默认 50；越大越优先 |
| `risk` | 否 | `low` / `medium` / `high`，默认 low |
| `os` | 否 | `[windows]` / `[macos]` / `[linux]`；为空表示不限 |
| `apps` | 否 | 前台窗口标题的子串；只作为加分项，单独命中不会触发技能 |
| `triggers.goal_keywords` | 否 | 目标文本关键词，命中 +3/个 |
| `triggers.goal_patterns` | 否 | 目标文本正则，命中 +6/个 |
| `triggers.screen_keywords` | 否 | `screen_state` 关键词，命中 +2/个 |
| `triggers.exclude_keywords` | 否 | 目标/屏幕/窗口出现则直接排除 |
| `last_verified` | 否 | 最近一次人工验证日期 |

## 触发规则

- 目标关键词 +3/个，目标正则 +6/个，窗口标题 +4/个，`screen_state` 关键词 +2/个；
- 默认阈值 3：单个目标关键词或单个目标正则就能触发；单个 `screen` 关键词只有 2 分，通常需要配合 `apps` 或第二个关键词；
- 窗口标题只做加分项：如果没有任何 goal / pattern / screen 文本命中，分数封顶 2，低于阈值；
- 所以不要写“只靠 apps 触发”的技能，至少提供一个目标或屏幕信号。

## 写作规则

1. 一条技能只解决一类问题，正文建议 ≤ 600 字；超过就拆。
2. 第一段就是“推荐做法”，不要先讲背景。
3. 必须写“过时 / 不推荐”的做法，因为模型往往会沿用旧习惯。
4. 必须写“成功判据”，并且是屏幕上可观察的静态状态。
5. 写常见坑：精简模式、确认弹窗、中文/英文标签差异、加载等待。
6. **不要写死坐标**；写控件名称、菜单路径、快捷键。
7. 给出备选路径，以及“已经处于中间状态”时怎么继续。
8. 高风险操作（删除、格式化、结束系统进程）必须写确认步骤，并把 `risk` 标成 `high`。
9. YAML 里的中文和特殊字符建议用引号包好，避免 `:` / `#` 截断。

## 校验与检索

```bash
cd app

# 校验所有技能（字段、正则、重复 name、正文长度等）
python skill_registry.py --validate

# 列出技能
python skill_registry.py --list

# 模拟检索：目标 + 前台窗口 + 屏幕描述
python skill_registry.py --match "结束 WPS Office 进程" --window "任务管理器" --screen "任务管理器窗口"
```

## 加载机制

- `SkillRouter` 在 `Verifier` 之后、`Planner` 之前运行，不调用 VLM；
- 检索信号：目标关键词/正则 + 前台窗口标题 + `screen_state`；
- 默认只注入 1 条技能，注入正文总长 ≤ 1200 字；
- 新增 / 修改技能后，下一步会自动生效（热加载）；
- 设置环境变量 `SKILLS_ENABLED=0` 可关闭技能注入，用于基线对比。

更完整的设计说明见 [`documents/Skill技能库模块设计方案.md`](../documents/Skill技能库模块设计方案.md)。
