# GUI Agent 技能（Skill）模块设计方案

> 适用代码：`app/`（LangGraph 版 Agent，Verifier / Planner 分离后的版本）
> 日期：2026-12-11
> 状态：Phase 1-3 已实现（技能库 + 路由节点 + 窗口上下文），Phase 4 评估待跑

---

## 0. 摘要

**现象**：让 Agent 打开任务管理器，模型选择 `Win+R` → 输入 `taskmgr` → 回车，而不是直接按 `Ctrl+Shift+Esc`。前者在 Windows 10/11 上仍然可用，但多一步、依赖输入焦点，在 `max_steps=10` 的预算下是次优路径。

**判断**：这不是"模型不知道一个快捷键"这么简单。它暴露的是四层缺口：

1. **知识层**：7B 模型的预训练知识是"平均路径"，不是"当前机器的最优路径"；LoRA 数据又以网页任务为主，Windows 桌面操作覆盖少。
2. **环境层**：Agent 不知道目标机的 OS 版本、前台应用、系统语言、已装软件，只能从截图猜。
3. **架构层**：Planner 每一步都从截图重新决策，没有跨任务的程序性记忆，坏习惯会反复出现。
4. **验证层**：Verifier 只判断"屏幕有没有按预期变化"，不判断"路径是否最优"，所以次优路径不会被纠正。

**方案**：增加一层**非参数化的技能库**（Skill Layer）：

- 技能文件：`skills/**/SKILL.md`，YAML frontmatter + 短正文，随时增删、无需改代码、无需重训；
- 检索：用目标文本 + 前台窗口 + Verifier 的屏幕描述做确定性匹配，不走向量库、不增加 VLM 调用；
- 注入：命中后在 Planner 的 system prompt 中注入技能正文，并明确"技能优先于先验知识"；
- 闭环：技能写清"推荐做法 / 备选做法 / 过时做法 / 成功判据 / 常见坑"，同时改善动作选择和 `expected_screen_state`；
- 评估：保留 `skills_enabled` 开关，做基线 / 开技能 A/B，量化步数、成功率、禁用动作次数。

**核心结论**：技能层与 LoRA 微调是互补关系，不是替代关系。LoRA 学"动作格式、界面理解、通用操作模式"；技能库存"易变、长尾、与具体软件版本强相关的操作知识"。前者进权重，后者进文本。

---

## 1. 问题分析

### 1.1 现象拆解

以任务 1"结束 WPS Office 进程"为例：

| 路径 | 动作序列 | 步数 | 风险 |
|------|----------|------|------|
| 模型当前路径 | `hot_key(win+r)` → `type_text(taskmgr)` → `hot_key(enter)` → 右键 WPS → 结束任务 → 确认 | 6~7 | 运行框焦点丢失、输入落到错误窗口、多消耗 2~3 步 |
| 更优路径 | `hot_key([ctrl,shift,esc])` → 右键 WPS → 结束任务 → 确认 | 4 | 快捷键被少数远程桌面/安全软件拦截 |

所以真正的问题不是"`Win+R` 不可用"，而是：

- 模型不知道**当前环境**下存在更短路径；
- 即使知道，也缺少一个**稳定的机制**让它在决策时优先采用；
- 这个知识会随 Windows / Office / 浏览器版本变化，**不能写死在权重里**。

### 1.2 为什么微调解决不了

| 手段 | 能解决什么 | 解决不了什么 |
|------|------------|--------------|
| 继续 LoRA 微调 | 动作格式、常见界面模式、领域语言 | 每个软件版本的长尾操作；知识更新要重新造数据、重训、重部署 |
| 换更大模型 | 通用知识更多 | 仍然不知道目标机的具体版本、语言、已装软件；长尾依然覆盖不到 |
| 把知识全塞进 system prompt | 短期有效 | 上下文膨胀、技能冲突、7B 注意力稀释、无法按需、无法维护 |
| 让模型自己读文件/调工具 | 灵活 | 需要额外的工具调用循环；7B 容易选错、来回读、消耗步数 |
| **技能库 + 检索注入** | **长尾、易变、可维护的程序性知识** | 不能教会模型全新的动作能力；不能替代感知和验证 |

### 1.3 四个层面的缺口

1. **知识缺口**：模型知道"任务管理器"这个概念，但不知道当前 Windows 11 上最省步数的打开方式。
2. **环境缺口**：Agent 运行在 AutoDL（Linux），被操作的电脑是本地 Windows；Agent 侧拿不到前台窗口、OS 版本，只能靠截图。
3. **架构缺口**：Planner 的输入只有截图、元素、历史、目标；没有"这类任务应该怎么做"的稳定上下文。
4. **验证缺口**：Verifier 判断的是"动作有没有产生预期变化"，不是"这个动作是不是最优解"；次优但成功的路径不会被纠正。

### 1.4 为什么"加一段文字说明"还不够

用户的初步想法方向是对的，但要把"文字说明"做成一个**功能**，至少要回答五个工程问题：

1. **什么时候加载？** 任务开始时？窗口变化时？模型主动要求时？
2. **加载哪些？** 技能多了以后不能全量注入，否则上下文爆炸、互相冲突。
3. **怎么让 7B 真的照做？** 技能与模型先验冲突时，谁优先？放在 prompt 的什么位置？
4. **怎么控制成本？** 每步都注入全文，10 步就是 10 倍开销；`max_model_len=8192` 还要放截图和历史。
5. **怎么证明有效？** 没有开关、日志、A/B 指标，就无法判断技能是帮忙还是添乱。

本方案就是围绕这五个问题设计的。

### 1.5 结论

需要一层**独立于模型权重的程序性知识层**：

- 它不是"文档库"，而是"操作规程库"：每条技能都短、可执行、有成功判据、有明确的禁止项；
- 它不是"把所有知识塞进 prompt"，而是"按需检索 + 受控注入"；
- 它不是"替代微调"，而是"把易变知识从权重里拿出来"，让微调专注稳定的能力。

---

## 2. 设计目标与边界

### 2.1 目标

1. **可扩展**：新增一个技能只需要新增一个 `SKILL.md`，不改代码、不重启、不重训。
2. **可检索**：根据目标文本、前台窗口、当前屏幕描述，稳定命中相关技能。
3. **可控制**：默认只注入 1 个技能，正文有长度上限，上下文开销可度量。
4. **可观测**：每一步记录命中了哪些技能、分数、注入字符数。
5. **可回滚**：`skills_enabled=False` 时行为与当前版本完全一致，便于 A/B。
6. **可评估**：有离线检索测试和端到端任务对比，能回答"到底有没有用"。
7. **与现有架构兼容**：不破坏 Verifier / Planner 分离，不改变动作空间，不增加 VLM 调用次数。

### 2.2 非目标

- 不做通用 RAG / 文档问答；
- 不做技能市场、远程下载、自动安装；
- 不引入绕过 GUI 的系统 API 来"作弊"完成任务；
- 不替代感知、Verifier、微调；
- MVP 不让模型自由读取文件（见 6.5）。

### 2.3 设计原则

1. **技能是操作规程，不是说明文档**：能直接映射到现有动作（`hot_key` / 点击 / 输入 / 滚动）。
2. **渐进披露**：元数据可常驻，正文按需注入；默认只给最相关的 1 条。
3. **确定性检索优先，模型决策兜底**：能规则判断的，不消耗 VLM 调用。
4. **当前屏幕优先于技能假设**：技能是"一般情况下应该怎么做"，屏幕是"现在实际是什么"。
5. **不写死坐标**：坐标随分辨率变化；技能写控件语义、菜单路径、快捷键。
6. **技能必须可验证**：每条技能都要有"怎么算成功"，并能转成 Planner 的 `expected_screen_state`。
7. **危险操作要显式确认**：删除、格式化、结束系统进程等技能必须写确认步骤和风险提示。

---

## 3. 方案总览

### 3.1 架构变化

当前循环：

```text
Perception → Verifier → Planner → Executor → Perception → ...
```

改后循环：

```text
Perception → Verifier → SkillRouter → Planner → Executor → Perception → ...
                          ↑
                    skills/**/SKILL.md
```

- **SkillRouter** 是纯 Python 节点，不调用 VLM，耗时 < 5ms；
- 放在 Verifier 之后，是因为它可以利用 Verifier 刚产出的 `screen_state`（当前屏幕的静态描述）做上下文匹配；
- 它只写 `active_skills` / `loaded_skill_names`，不改变 Verifier 和 Planner 的职责；
- Planner 仍然只做一件事：根据当前屏幕和验证结论规划下一步；技能只是它的输入之一。

### 3.2 一次任务的生命周期

以"结束 WPS Office 进程"为例：

```text
step 1
  Perception: 截图，拿到前台窗口 "桌面" / 或 "任务管理器"
  Verifier:   首次循环，跳过 VLM，verdict=first_step
  SkillRouter: goal 命中 "结束进程" → 加载 windows-task-manager
  Planner:    system prompt 含技能正文 → 选择 hot_key([ctrl,shift,esc])
  Executor:   执行快捷键
step 2
  Perception: 截图，窗口标题 "任务管理器"
  Verifier:   验证 → success，screen_state 描述任务管理器界面
  SkillRouter: 技能仍然相关 → 保持 active
  Planner:    → 右键 WPS → 结束任务
...
step 4
  Planner:    目标已达成 → finish
```

### 3.3 三种"按需加载"时机

| 时机 | 触发信号 | 成本 | 可靠性 | 适用 |
|------|----------|------|--------|------|
| 任务级加载 | 第 1 步的 goal + 前台窗口 | 0 次额外 VLM | 高 | 大多数任务 |
| 上下文级加载 | 窗口标题变化 / Verifier 的 `screen_state` 出现新对话框 | 0 次额外 VLM | 高 | 跨应用、弹窗、保存/下载等 |
| 模型主动读取 | Planner 输出 `request_skill` | +1 次 VLM / 请求 | 中（7B 易选错） | 长尾、检索漏网 |

**推荐**：MVP 做前两种；第三种作为 Phase 3 的逃生通道，默认关闭。

原因：

- 7B 模型在"从技能目录里挑一个名字"这件事上并不可靠，容易选错或反复请求；
- 每次请求都要重新带截图调一次 VLM，在 10 步预算里代价很高；
- 规则检索可以做得很透明：命中/未命中都能在日志里解释，便于调试。

> 所以"模型根据需要读取"落地为：**系统根据目标、窗口、屏幕替模型检索，模型只负责使用**。如果后续确实需要模型主动读，再加 `request_skill` 字段和一次回环。

---

## 4. 技能格式规范

### 4.1 目录结构

```text
skills/
├── README.md                      # 技能库说明（可选）
├── windows/
│   ├── task-manager/
│   │   └── SKILL.md
│   ├── startup-apps/
│   │   └── SKILL.md
│   └── recycle-bin-restore/
│       └── SKILL.md
├── office/
│   ├── excel-summary-sheet/
│   │   └── SKILL.md
│   └── ppt-background/
│       └── SKILL.md
└── browser/
    └── chrome-clear-browsing-data/
        └── SKILL.md
```

- 文件名固定为 `SKILL.md`，目录名用 kebab-case，与 frontmatter 的 `name` 保持一致；
- 一个技能只讲一件事（一个应用 / 一个对话框 / 一个操作簇），不要把整个 Windows 写进一条；
- 技能可以引用图片/脚本，但 MVP 只加载正文，不执行附件。

### 4.2 SKILL.md 模板

```markdown
---
name: windows-task-manager
description: 在 Windows 10/11 中打开任务管理器、结束进程、确认进程状态。
version: 2
priority: 80
os: [windows]
apps: ["任务管理器", "Task Manager", "Taskmgr"]
triggers:
  goal_keywords: [任务管理器, 任务管理, 结束进程, 结束任务, task manager, taskmgr]
  goal_patterns: ["(结束|关闭|杀掉).*(进程|任务)"]
  screen_keywords: [任务管理器, Task Manager, 进程]
  exclude_keywords: [手机, Android]
last_verified: 2026-12-11
---

## 适用范围

Windows 10 / Windows 11。用于打开任务管理器、结束某个应用进程、确认进程是否还在运行。

## 推荐做法：打开任务管理器

1. 直接按 `Ctrl + Shift + Esc`。这是 Windows 10/11 的全局快捷键，一步打开。
2. 如果当前屏幕已经存在任务管理器窗口，不要重复打开。

## 备选做法（仅当快捷键无效时）

- `Ctrl + Alt + Delete` → 点击“任务管理器”。
- `Win + R` → 输入 `taskmgr` → 回车。

## 过时 / 不推荐

- 不要默认使用 `Win + R` 再输入 `taskmgr`：会多一个“运行”对话框步骤，输入焦点容易落到错误窗口，在 10 步预算内不划算。
- 如果已经打开了“运行”对话框，就直接输入 `taskmgr` 回车，不要中途放弃再换路径。

## 结束进程

1. 确认当前在“进程”页签。
2. 在列表中找到目标应用；列表较长时先滚动或按名称排序。
3. 右键目标 → “结束任务”。
4. 如出现确认弹窗，点击“结束进程”。

## 成功判据

- 打开成功：屏幕上存在标题为“任务管理器”的窗口，能看到“进程 / 性能 / 应用历史记录 / 启动”等页签。
- 结束成功：目标进程从“进程”列表消失，且对应应用窗口关闭。

## 常见坑

- 任务管理器可能以精简模式打开，只显示应用列表；点击“更多详细信息”展开“进程”页签。
- 中文系统是“结束任务”，英文系统是“End task”。
- 不要误点“结束进程树”，除非任务明确要求结束子进程。
- 任务管理器可能被其他窗口遮挡；结束进程后回看屏幕确认目标窗口是否消失。
```

### 4.3 字段说明

| 字段 | 必填 | 说明 |
|------|------|------|
| `name` | 是 | 全局唯一，kebab-case，建议与目录名一致 |
| `description` | 是 | 一句话，≤ 120 字，用于日志和技能索引 |
| `version` | 否 | 技能内容版本，默认 1；修改后递增 |
| `priority` | 否 | 冲突时的排序依据，默认 50；越大越优先 |
| `os` | 否 | `[windows]` / `[macos]` / `[linux]`；为空表示不限 |
| `apps` | 否 | 前台窗口标题的子串，大小写不敏感 |
| `triggers.goal_keywords` | 否 | 目标文本关键词，命中 +3/个 |
| `triggers.goal_patterns` | 否 | 目标文本正则，命中 +6/个 |
| `triggers.screen_keywords` | 否 | Verifier 的 `screen_state` 关键词，命中 +2/个 |
| `triggers.exclude_keywords` | 否 | 目标/屏幕出现则直接排除该技能 |
| `last_verified` | 否 | 最近一次人工验证日期，`--validate` 会提示过期 |
| `risk` | 否 | `low` / `medium` / `high`，默认 low；high 需人工评审并写确认步骤 |

### 4.4 写作规范

1. **一条技能只解决一类问题**，单条正文控制在 600 字以内；注入总上限由 `skills_max_chars` 控制（默认 1200 字），超过就拆。
2. **第一段就是推荐做法**，不要先讲背景；7B 模型注意力有限，最重要的信息放最前面。
3. **明确写"不要做什么"**：过时路径、危险操作、容易误点的按钮。
4. **写成功判据**，并且是屏幕上可观察的静态状态，便于 Planner 转成 `expected_screen_state`。
5. **写常见坑**：精简模式、确认弹窗、加载等待、中文/英文标签差异。
6. **不写绝对坐标**，写控件名称、菜单路径、快捷键；坐标由感知模块决定。
7. **给出备选路径**：快捷键被拦截、菜单改版、弹窗遮挡时的退路。
8. **给出中间状态的处理**：如果已经打开了某个对话框，是继续还是退出重来。
9. **不写密钥、账号、内网地址**；不写"删除所有文件"这类无确认的高风险指令。
10. **标注适用版本**：`Windows 11 22H2+`、`Office 365`、`Chrome 120+` 等，方便过期后更新。

### 4.5 示例二：Chrome 清除浏览数据

```markdown
---
name: chrome-clear-browsing-data
description: 在 Chrome/Edge 中清除指定时间范围的浏览数据。
version: 1
priority: 70
os: [windows]
apps: ["Chrome", "Edge", "浏览器"]
triggers:
  goal_keywords: [清除浏览数据, 删除浏览数据, 清理缓存, 浏览记录, clear browsing data]
  goal_patterns: ["(删除|清除|清理).*(浏览|历史|缓存)"]
  screen_keywords: [清除浏览数据, Clear browsing data, 历史记录]
last_verified: 2026-12-11
---

## 推荐做法

1. 按 `Ctrl + Shift + Delete`，直接打开“清除浏览数据”对话框。
2. 时间范围选择“过去一小时”（或任务指定的范围）。
3. 勾选任务要求的类别；只要求“浏览数据”时，默认勾选“浏览历史记录”。
4. 点击“清除数据”。

## 备选做法

- 右上角三点 → 更多工具 → 清除浏览数据。

## 过时 / 不推荐

- 不要先打开设置页再逐级找“隐私和安全”，快捷键可以一步到位。

## 成功判据

- 对话框关闭，页面提示“已清除浏览数据”；或“清除数据”按钮变为不可用。

## 常见坑

- 时间范围默认不是“过去一小时”，必须显式选择任务要求的范围。
- 不要误勾“密码”和“自动填充”，除非任务明确要求。
```

### 4.6 示例三：Excel 汇总表

```markdown
---
name: excel-summary-sheet
description: 在 Excel 中新建汇总工作表，并用 SUM 计算列合计。
version: 1
priority: 60
os: [windows]
apps: ["Excel", "工作簿"]
triggers:
  goal_keywords: [Excel, 工作表, 汇总, 合计, 求和, SUM, 收入, 支出]
  goal_patterns: ["(新建|创建).*(工作表|汇总表)"]
  screen_keywords: [Excel, 工作簿, 公式栏]
last_verified: 2026-12-11
---

## 推荐做法

1. 按 `Shift + F11` 新建工作表（或点击底部 `+`）。
2. 双击新表标签，输入 `Summary`，按回车。
3. 点击 A1，输入 `Total Revenue`，按 Tab 到 B1，输入 `Total Expenses`。
4. A2 输入 `=SUM(原表名!A2:A100)`，B2 同理；先确认原表名和实际数据范围。
5. 选中 A2:B2，开始 → 数字格式 → 货币。

## 成功判据

- 底部出现 `Summary` 标签；A1/B1 文本正确；A2/B2 显示数值且为货币格式。

## 常见坑

- 原表名含空格时，公式要加单引号：`='Raw Data'!A2:A100`。
- 不要手动逐行相加；优先用 SUM。
- 输入公式前确认单元格处于编辑状态，否则可能把公式当文本。
```

---

## 5. 系统集成

### 5.1 新增 / 修改文件清单

| 文件 | 操作 | 说明 |
|------|------|------|
| `skills/**/SKILL.md` | 新增 | 技能内容 |
| `app/skill_registry.py` | 新增 | 加载、校验、检索、热更新 |
| `app/skill_router.py` | 新增 | LangGraph 节点，决定本步 active_skills |
| `app/test_skill_registry.py` | 新增 | 离线单元测试 |
| `app/state.py` | 修改 | 增加 `window_info` / `active_skills` / `loaded_skill_names` |
| `app/graph.py` | 修改 | 插入 `skill_router` 节点 |
| `app/agent.py` | 修改 | 初始 state 增加技能字段 |
| `app/perception.py` | 修改 | 请求本地 `/window`，写入 `window_info` |
| `app/planner.py` | 修改 | 构造 system prompt 时注入技能块；用户模板加窗口信息 |
| `app/prompts.py` | 修改 | Planner system 增加"技能优先级"规则；模板加 `{window_info}` |
| `app/formatters.py` | 修改 | 增加 `format_skills` / `format_window_info` |
| `app/config.py` | 修改 | 增加技能开关、目录、上限 |
| `app/server.py` | 修改 | 增加 `GET /window` 端点 |

### 5.2 AgentState 变更

```python
class AgentState(TypedDict):
    goal: str

    # 新增：被操作电脑的前台窗口信息
    # {"title": "任务管理器", "os": "Windows-11-10.0.22631-SP0"}
    window_info: Optional[dict]

    # 新增：当前生效的技能（含正文），跨 step 保持
    active_skills: List[dict]
    loaded_skill_names: List[str]

    ...
```

`active_skills` 里每一项建议存：

```python
{
    "name": "windows-task-manager",
    "version": 2,
    "description": "...",
    "body": "...",
    "score": 9,
    "reasons": ["goal:结束进程", "app:任务管理器"],
}
```

存正文而不是只存名字，是为了让 Planner 不依赖 registry，也方便日志回放。

### 5.3 Graph 变更

```python
g.add_node("skill_router", build_skill_router_node(cfg))

g.add_edge("perception", "verifier")
g.add_edge("verifier", "skill_router")
g.add_edge("skill_router", "planner")
g.add_edge("executor", "perception")
```

顺序说明：

- 放在 Verifier 之后，可以用 `state["screen_state"]` 做上下文匹配；
- 放在 Planner 之前，保证注入发生在构造 prompt 之前；
- 不改变 `planner -> executor` 的条件边。

### 5.4 检索算法

对每个技能计算分数：

```text
score = 0

# 1. 目标文本
for kw in goal_keywords:
    if kw.lower() in goal.lower(): score += 3

for pattern in goal_patterns:
    if re.search(pattern, goal): score += 6

# 2. 前台窗口（别名只记一次）
for app in apps:
    if app.lower() in window.title.lower(): score += 4; break

# 3. 当前屏幕描述（Verifier 产出）
for kw in screen_keywords:
    if kw.lower() in screen_state.lower(): score += 2

# 4. 排除
for kw in exclude_keywords:
    if kw in goal or kw in screen_state: score = 0; break

# 5. OS 过滤（注意：用目标机的 OS，不是 Agent 所在机器的 OS）
if skill.os and window.os:
    if not any(o in window.os.lower() for o in skill.os): score = 0

# 6. 只有窗口命中、没有任何文本信号时，封顶 2 分
if not (goal 命中 or pattern 命中 or screen 命中):
    score = min(score, 2)
```

排序：`(score, priority)` 降序。

阈值：`score >= skills_min_score`（默认 3）。

窗口标题只做**加分项**：如果没有任何 goal / pattern / screen 文本信号，分数封顶 2，低于默认阈值。这样不会仅仅因为“当前打开了 Chrome / Excel”就注入一条具体操作技能，避免误报。

**为什么用规则而不是向量检索**：

- 技能数量少（20~50 条），关键词 + 正则足够；
- 规则可解释：日志能说清"为什么命中"，出问题好调；
- 不引入 embedding 模型和额外依赖；
- 中文目标的关键词由技能作者显式维护，比通用 embedding 更准。
- 等技能超过 200 条、目标表达非常多样时，再考虑 BM25 或 embedding 混合检索。

### 5.5 技能路由节点

```python
def build_skill_router_node(cfg):
    registry = SkillRegistry(resolve_skills_dir(cfg))

    def skill_router_node(state: AgentState) -> dict:
        if not cfg.skills_enabled:
            return {"active_skills": [], "loaded_skill_names": []}

        matches = registry.match_all(
            goal=state.get("goal") or "",
            window=state.get("window_info") or {},
            screen_state=state.get("screen_state") or "",
        )
        candidates = [m for m in matches if m.score >= cfg.skills_min_score]

        active = select_active(
            candidates=candidates,
            previous=state.get("active_skills") or [],
            max_active=cfg.skills_max_active,
            max_chars=cfg.skills_max_chars,
        )

        logger.info(
            "skill route | step=%d active=%s scores=%s",
            state.get("step"),
            [s["name"] for s in active],
            {m.skill.name: m.score for m in candidates},
        )
        return {
            "active_skills": active,
            "loaded_skill_names": sorted(
                set(state.get("loaded_skill_names") or [])
                | {s["name"] for s in active}
            ),
        }

    return skill_router_node
```

`select_active` 的规则：

1. **sticky（粘性）**：已加载且仍然相关的技能优先保留，避免每步抖动；
2. **补充**：按分数补新技能，直到 `max_active`；
3. **切换**：`max_active=1` 时，如果新候选分数比当前高 3 分以上，允许切换；
4. **裁剪**：按总字符数 `max_chars` 裁剪，先丢低分技能，再截断正文。

### 5.6 Prompt 注入

在 `planner.py` 中：

```python
skill_block = format_skills(
    state.get("active_skills") or [],
    max_chars=cfg.skills_max_chars,
)

system_prompt = PLANNER_SYSTEM_PROMPT
if skill_block:
    system_prompt += "\n\n" + skill_block
```

`format_skills` 输出：

```text
<skills>
以下是与当前任务相关的技能说明，来自项目技能库。
技能优先于你的先验知识；当技能与你的记忆冲突时，以技能为准。
如果当前屏幕与技能描述不一致，以当前屏幕为准。

## 技能：windows-task-manager（v2）
...正文...

</skills>

如果本步动作参考了技能，请在 reasoning 开头写 [skill: 技能名]。
```

同时在 user 模板里加一行：

```text
当前前台窗口：{window_info}
```

`window_info` 为空时输出"未知（以截图为准）"。

**为什么放 system + user 指针**：

- system 给"权威性"：技能是规则，不是参考；
- user 给"近因性"：7B 对靠近问题的内容更敏感；
- 两者结合，比只放一处更稳。

### 5.7 窗口上下文

`GET /window` 在**被操作的 Windows 电脑**上运行（`app/server.py`）：

```python
import platform
import pygetwindow as gw

@app.get("/window")
def get_window():
    title = ""
    try:
        win = gw.getActiveWindow()
        title = win.title if win is not None else ""
    except Exception:
        pass
    return {
        "status": "success",
        "title": title,
        "os": platform.platform(),   # 例如 Windows-11-10.0.22631-SP0
    }
```

`perception.py` 每步请求一次，失败不影响主流程：

```python
window_info = {}
try:
    resp = requests.get(f"{local_server_url}/window", timeout=3)
    resp.raise_for_status()
    window_info = resp.json()
except Exception as e:
    logger.warning("get window info failed | %s", e)

return {
    # ... 其他字段
    "window_info": window_info,
}
```

**关键点**：OS 过滤必须用 `window_info["os"]`，不能用 `platform.system()`。因为 Agent 跑在 AutoDL Linux 上，用本机 OS 会把所有 Windows 技能误过滤掉。如果 `/window` 不可用，OS 过滤直接跳过，宁可多匹配也不要全丢。

生产环境可以把 `pygetwindow` 换成 `psutil` + `win32gui` 拿进程名，匹配更准；MVP 用窗口标题足够。

### 5.8 配置项

```python
@dataclass
class AgentConfig:
    ...
    skills_enabled: bool = os.getenv("SKILLS_ENABLED", "1") == "1"
    skills_dir: str = "skills"          # 相对仓库根目录
    skills_max_active: int = 1          # 默认只注入 1 条
    skills_max_chars: int = 1200        # 注入正文总字符上限
    skills_min_score: int = 3
```

`skills_enabled` 支持环境变量，方便 A/B：

```bash
SKILLS_ENABLED=0 python -m cli run "结束 WPS Office 进程"
```

### 5.9 日志与可观测性

每一步至少记录：

```text
skill route | step=1 active=['windows-task-manager'] scores={'windows-task-manager': 9}
skill inject | step=1 chars=812 names=['windows-task-manager']
```

建议再加：

- `loaded_skill_names`：本任务加载过的技能；
- `skill_block_chars`：每步注入字符数；
- `window_info`：每步前台窗口；
- 可选 `skill_trace.jsonl`：`{thread_id, step, active, scores, action_type, verdict}`，用于离线分析。

这些日志是后面 A/B 评估和报告数据的基础。

### 5.10 热加载与校验 CLI

`SkillRegistry` 在每次 `match_all` 前比较所有 `SKILL.md` 的 `(mtime, size)`，变化则自动重载。效果：

- 运行中的 Agent 可以直接新增/修改技能，下一步生效；
- 不需要重启 vLLM、不需要重启 Agent。

注意：正式 A/B 评测前要冻结技能版本，并在日志里记录 `skills_hash`（`name:version` 排序后的哈希）。否则中途改技能会让两组结果不可比。

`skill_registry.py` 自带 CLI：

```bash
cd app

# 校验所有技能
python skill_registry.py --validate

# 列出技能
python skill_registry.py --list

# 模拟检索
python skill_registry.py --match "结束 WPS Office 进程" \
  --window "任务管理器" \
  --screen "任务管理器窗口，进程列表可见"
```

输出命中技能、分数、命中原因，方便技能作者调试触发词。

---

## 6. 关键设计决策

### 6.1 为什么规则检索而不是向量库

- 技能是作者精心维护的短文本，关键词/正则的精度足够；
- 规则可解释，出问题能定位到"哪个关键词误触发"；
- 不需要 embedding 模型、不需要向量库、不需要额外内存；
- 当前 20 个任务、几十条技能，规则维护成本远低于向量检索调参。

向量检索不是不能做，而是现在做属于过度设计。等技能数量上来、目标表达非常口语化，再上 BM25 / embedding 混合。

### 6.2 为什么默认只注入 1 个技能

- `max_model_len=8192`：Planner 还要放 1 张截图（约 1k~1.3k tokens）、元素列表、历史；
- 技能正文 600~1200 字，约 600~1200 tokens；两个技能就可能把上下文推到临界；
- 大多数任务同一时刻只需要一个操作规程；
- 跨应用任务可以靠 sticky + 窗口变化切换，不必同时保留两个。

需要时把 `skills_max_active` 调到 2，但要用 `skills_max_chars` 卡总长度。

### 6.3 为什么技能只给 Planner，不给 Verifier

- Verifier 的职责是"对比前后截图，判断是否达到预期"，注入技能会引入先验偏见；
- 技能里的成功判据通过 Planner 的 `expected_screen_state` 传给 Verifier，链路更干净；
- Verifier 已经有两张图，再加技能文本会显著增加上下文压力。

### 6.4 为什么技能是 sticky

同一任务里，技能通常跨多步有效（打开任务管理器 → 找进程 → 结束任务）。如果每步重新检索，可能因为屏幕描述变化而丢掉技能，导致模型回到旧习惯。

sticky 的代价是可能保留一个已经不需要的技能；用 `max_active` 和"新候选分数高出 3 分才切换"控制。

### 6.5 为什么 MVP 不让模型自由读文件

- Planner 没有工具调用循环，要加"读技能"就得改 schema、加节点回环、处理无效技能名和重复请求；
- 每次请求都多一次带截图的 VLM 调用，10 步预算下很贵；
- 7B 从技能目录里选名字的准确率不如规则检索；
- 规则检索漏掉的，可以靠后续 `request_skill` 逃生通道补，不必一开始就做。

### 6.6 为什么技能不能写死坐标

- 分辨率、缩放、窗口位置、语言都会变；
- 感知模块已经提供元素检测，坐标应由 Planner 根据当前屏幕决定；
- 写死坐标的技能在换机器后 100% 失效，比没有技能更糟。

### 6.7 冲突与优先级

- 同一应用只保留一条主技能，避免"两个技能都说自己是对的"；
- 多条命中时，按 `score` 排序，`priority` 只做同分裁决；
- 如果两条技能确实需要同时生效（例如"Excel + 另存为对话框"），把 `max_active` 调到 2，并确保正文总长度不超限；
- 技能正文里可以写"如果同时加载了 X 技能，以 X 为准"，但这是最后手段，优先靠触发词和 scope 隔离。

---

## 7. 风险与对策

| 风险 | 表现 | 对策 |
|------|------|------|
| 7B 不遵守技能 | 看到了 `Ctrl+Shift+Esc`，仍输出 `Win+R` | 技能第一条就是推荐做法；system + user 双位置；加"禁止做法"；Phase 3 加 preferred_action 守卫 |
| 上下文超限 | 后期 step 报错或截断 | 默认 1 条技能；正文 ≤ 600 字；`skills_max_chars` 裁剪；必要时压缩历史 |
| 检索误命中 | 无关任务加载了技能，误导 Planner | 阈值、`exclude_keywords`、`apps` 约束、held-out 任务测误报 |
| 技能过时 | 软件改版后菜单路径失效 | `version` / `last_verified`；`--validate` 提示过期；技能写备选路径 |
| 技能冲突 | 两条技能给出不同做法 | 一条技能一件事；priority；max_active=1；必要时人工合并 |
| 安全风险 | 技能包含删除、格式化等危险操作 | 只从仓库加载；人工评审；高风险技能写确认步骤和 `risk` 标记 |
| 评估偏差 | 只测了技能覆盖的任务，误报没暴露 | 20 个任务全量跑；留 3~5 个 held-out 任务；记录误命中 |
| 依赖不兼容 | `pygetwindow` / `/window` 在某些环境不可用 | 失败降级为 `{}`；OS 过滤跳过；不影响主流程 |

---

## 8. 评估方案

### 8.1 离线检索评测

构造一张表，覆盖 20 个任务：

| goal | window title | 期望命中 | 期望不命中 |
|------|--------------|----------|------------|
| 结束 WPS Office 进程 | 桌面 | windows-task-manager | — |
| 禁止软件开机自启动 | 设置 | windows-startup-apps | — |
| 从回收站恢复文件 | 回收站 | windows-recycle-bin-restore | — |
| 给视频发表评论 | Chrome | — | windows-task-manager |
| 下载网页文件并打开 | Chrome | chrome-download | — |

指标：

- Recall@1 / Recall@2：相关任务中，正确技能排第一/前二的比例；
- False Positive Rate：无关任务中，错误加载技能的比例；
- 平均注入字符数。

离线测试不需要 GPU、不需要截图，改完技能立刻能跑。

### 8.2 端到端 A/B

同一模型、同一任务、同一初始画面，跑三组：

| 组 | 配置 | 目的 |
|----|------|------|
| A 基线 | `SKILLS_ENABLED=0` | 当前行为 |
| B 仅技能 | 技能开，`/window` 关 | 验证纯文本注入的效果 |
| C 技能 + 窗口 | 技能开，`/window` 开 | 验证上下文匹配的增量 |

优先跑受影响的 6 个任务：1、3、6、7、9、20；再跑全量 20 个任务看回归。

每个任务建议跑 3 次，记录：

- 是否成功；
- 总步数；
- 首次动作是否命中技能推荐动作；
- 是否出现技能明确禁止的动作（如任务管理器场景下的 `win+r`）；
- 总耗时；
- 技能注入字符数。

### 8.3 指标

| 指标 | 定义 | 期望 |
|------|------|------|
| 任务成功率 | 完成判据达成 / 总运行 | 不下降，相关任务上升 |
| 平均步数 | 总步数 / 运行次数 | 相关任务下降 1~3 步 |
| 首次动作命中率 | 第一步动作 == 技能首选动作 | ≥ 2/3 |
| 禁用动作率 | 出现技能禁止动作的步数 / 相关步数 | 显著下降 |
| 误命中率 | 无关任务加载技能的比例 | < 10% |
| 上下文开销 | 每步技能字符数 | ≤ 1200 |
| 耗时增量 | 技能开启 vs 关闭的单步耗时 | 可忽略（无额外 VLM 调用） |

### 8.4 预期结果

- 任务 1：基线 6~7 步，技能开启后 4~5 步；`win+r` 禁用动作率显著下降；
- 任务 20：`Ctrl+Shift+Delete` 省 2~3 步；
- 任务 3：`Win+I` 省 1~2 步；
- 任务 7/9：菜单路径更稳定，减少误点；
- 网页任务：无技能命中时行为不变，成功率不下降。

如果相关任务没有改善，优先检查：

1. 技能是否真的被注入（看 `skill inject` 日志）；
2. 模型是否忽略（看 `reasoning` 和实际动作）；
3. 技能正文是否太长/太靠后；
4. 触发词是否太窄/太宽。

---

## 9. 实施计划

| 阶段 | 内容 | 预估 | 验收 |
|------|------|------|------|
| Phase 1 | `skill_registry.py` + 5~6 条技能 + 单元测试 + CLI | 0.5~1 天 | `--validate` 通过；检索用例全过 |
| Phase 2 | `skill_router` 节点 + state/graph/config + Planner 注入 | 0.5 天 | 日志能看到命中；prompt 出现 `<skills>` |
| Phase 3 | `/window` 端点 + perception 集成 + OS 过滤 | 0.5 天 | 窗口标题正确；Linux Agent 不误过滤 Windows 技能 |
| Phase 4 | A/B 评估 + 技能调优 + 报告数据 | 1 天 | 相关任务步数/成功率有改善，全量无回归 |
| Phase 5（可选） | `request_skill` 模型主动读取；preferred_action 守卫；BM25/embedding；技能挖掘 | 1~2 天 | 按需要 |

总计约 2.5~3 人日，适合作为一周的增量任务。

### Phase 1 交付物

- `skills/windows/task-manager/SKILL.md`
- `skills/windows/startup-apps/SKILL.md`
- `skills/windows/recycle-bin-restore/SKILL.md`
- `skills/office/excel-summary-sheet/SKILL.md`
- `skills/office/ppt-background/SKILL.md`
- `skills/browser/chrome-clear-browsing-data/SKILL.md`
- `app/skill_registry.py`
- `app/test_skill_registry.py`

### Phase 2 交付物

- `app/skill_router.py`
- `app/state.py`、`app/graph.py`、`app/agent.py`、`app/planner.py`、`app/prompts.py`、`app/formatters.py`、`app/config.py` 修改
- `skills_enabled` 开关

### Phase 3 交付物

- `app/server.py` 的 `/window`
- `app/perception.py` 的窗口信息请求
- OS 过滤和降级逻辑

### Phase 4 交付物

- A/B 数据表
- 失败案例分析
- 周报/技术报告中的"技能库"章节

---

## 10. 与现有工作的关系

### 10.1 与第七周 Verifier / Planner 重构的关系

第七周把"验证"和"规划"拆成两个独立 VLM 调用，解决了"同一次调用既当裁判又当运动员"的问题。

技能层不改变这个结构：

- Verifier 仍然只验证；
- Planner 仍然只规划；
- SkillRouter 是第三个节点，但它是**非 VLM 的检索节点**，不参与判断，只提供上下文。

### 10.2 与 LoRA 微调的关系

- LoRA 学的是**参数化能力**：动作格式、界面元素理解、常见交互模式；
- 技能库存的是**非参数化知识**：具体软件版本的最优路径、菜单位置、快捷键、坑；
- 技能可以反过来生成更好的轨迹数据：技能引导下的成功轨迹，可以作为下一轮 SFT 的数据来源；
- 两者不是二选一，而是"稳定的进权重，易变的进文本"。

### 10.3 在报告里怎么讲

可以这样表述：

> 针对本地 7B 模型对 Windows 11 长尾操作知识不足、且知识随软件版本快速变化的问题，设计并实现了可热更新的技能库（Skill Library）与检索注入机制。技能以 `SKILL.md` 形式维护，通过目标文本、前台窗口和屏幕描述进行确定性检索，在不增加 VLM 调用次数的前提下注入 Planner。在 20 个桌面任务上，技能开启后快捷键类任务的平均步数由 X 降至 Y，任务成功率由 A% 提升至 B%，且对网页任务无回归。

这段话把"加 text"提升为"知识层设计 + 检索 + 评估"，更适合作为实习项目的技术贡献。

---

## 11. 实际实现落点（2026-12-11）

| 文件 | 作用 |
|------|------|
| `app/skill_registry.py` | 解析 / 校验 / 检索 / 热加载 / CLI |
| `app/skill_router.py` | LangGraph 的 `skill_router` 节点，选择 `active_skills` |
| `app/formatters.py` | `format_skills` / `format_window_info` |
| `app/planner.py` | 将技能块注入 system prompt，将窗口信息注入 user 文本 |
| `app/prompts.py` | Planner 技能优先级规则和窗口占位符 |
| `app/perception.py` | 每步请求 `/window`，失败时降级为空 |
| `app/server.py` | `GET /window`，返回前台窗口标题和目标机 OS |
| `app/state.py` / `app/graph.py` / `app/agent.py` / `app/config.py` | 状态、节点、初始状态和配置 |
| `app/test_skill_registry.py` | 27 个离线测试：解析、检索、OS 过滤、热加载、路由、Prompt 渲染 |
| `skills/**/SKILL.md` | 6 条初始技能 |
| `skills/README.md` | 技能作者指南 |

离线校验结果：`python app/skill_registry.py --validate` 输出 `skills: 6 | errors: 0 | warnings: 0`；`pytest app/test_skill_registry.py` 27 项通过。端到端 A/B 仍需在本地 Windows + vLLM 环境运行。

---

## 附录 A：代码骨架

### A.1 `app/skill_registry.py`

```python
"""技能库：加载、校验、检索 SKILL.md。"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

logger = logging.getLogger(__name__)

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")
FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)
DEFAULT_SKILLS_DIR = Path(__file__).resolve().parent.parent / "skills"


@dataclass
class Skill:
    name: str
    description: str
    body: str
    path: Path
    version: int = 1
    priority: int = 50
    os: list[str] = field(default_factory=list)
    apps: list[str] = field(default_factory=list)
    goal_keywords: list[str] = field(default_factory=list)
    goal_patterns: list[str] = field(default_factory=list)
    screen_keywords: list[str] = field(default_factory=list)
    exclude_keywords: list[str] = field(default_factory=list)


@dataclass
class SkillMatch:
    score: int
    skill: Skill
    reasons: list[str]


class SkillRegistry:
    def __init__(self, root: Path = DEFAULT_SKILLS_DIR):
        self.root = Path(root)
        self._skills: list[Skill] = []
        self._errors: list[str] = []
        self._signature: tuple = ()
        self.reload()

    # ---------- 加载 ----------

    def _scan(self) -> tuple:
        if not self.root.exists():
            return ()
        return tuple(
            (str(p), p.stat().st_mtime_ns, p.stat().st_size)
            for p in sorted(self.root.rglob("SKILL.md"))
        )

    def _maybe_reload(self) -> None:
        signature = self._scan()
        if signature != self._signature:
            self.reload()

    def reload(self) -> None:
        self._skills, self._errors = [], []
        if not self.root.exists():
            logger.warning("skills dir not found: %s", self.root)
            self._signature = ()
            return

        for path in sorted(self.root.rglob("SKILL.md")):
            try:
                self._skills.append(self._parse(path))
            except Exception as exc:
                self._errors.append(f"{path}: {exc}")
                logger.warning("skip invalid skill | path=%s error=%s", path, exc)

        names = [s.name for s in self._skills]
        for name in sorted({n for n in names if names.count(n) > 1}):
            logger.warning("duplicate skill name: %s", name)

        self._signature = self._scan()
        logger.info("skills loaded | count=%d root=%s", len(self._skills), self.root)

    def _parse(self, path: Path) -> Skill:
        text = path.read_text(encoding="utf-8-sig")
        match = FRONTMATTER_RE.match(text)
        if not match:
            raise ValueError("missing YAML frontmatter")

        meta = yaml.safe_load(match.group(1)) or {}
        name = str(meta.get("name") or "").strip()
        if not NAME_RE.match(name):
            raise ValueError(f"invalid name: {name!r}")

        description = str(meta.get("description") or "").strip()
        if not description:
            raise ValueError("description is required")

        body = text[match.end():].strip()
        if not body:
            raise ValueError("body is empty")

        triggers = meta.get("triggers") or {}
        return Skill(
            name=name,
            description=description,
            body=body,
            path=path,
            version=int(meta.get("version") or 1),
            priority=int(meta.get("priority") or 50),
            os=[str(x).lower() for x in (meta.get("os") or [])],
            apps=[str(x) for x in (meta.get("apps") or [])],
            goal_keywords=[str(x) for x in (triggers.get("goal_keywords") or [])],
            goal_patterns=[str(x) for x in (triggers.get("goal_patterns") or [])],
            screen_keywords=[str(x) for x in (triggers.get("screen_keywords") or [])],
            exclude_keywords=[str(x) for x in (triggers.get("exclude_keywords") or [])],
        )

    # ---------- 检索 ----------

    def _score(self, skill: Skill, goal: str, window: dict, screen: str):
        score, reasons = 0, []
        goal_l = (goal or "").lower()
        screen_l = (screen or "").lower()
        title_l = ((window or {}).get("title") or "").lower()
        os_l = ((window or {}).get("os") or "").lower()

        if skill.os and os_l and not any(o in os_l for o in skill.os):
            return 0, ["os-mismatch"]

        for kw in skill.exclude_keywords:
            if kw.lower() in goal_l or kw.lower() in screen_l:
                return 0, [f"exclude:{kw}"]

        for kw in skill.goal_keywords:
            if kw.lower() in goal_l:
                score += 3
                reasons.append(f"goal:{kw}")

        for pattern in skill.goal_patterns:
            try:
                if re.search(pattern, goal or "", re.I):
                    score += 6
                    reasons.append(f"pattern:{pattern}")
            except re.error as exc:
                logger.warning("invalid pattern | skill=%s pattern=%r error=%s",
                               skill.name, pattern, exc)

        for app in skill.apps:
            if app.lower() in title_l:
                score += 4
                reasons.append(f"app:{app}")

        for kw in skill.screen_keywords:
            if kw.lower() in screen_l:
                score += 2
                reasons.append(f"screen:{kw}")

        return score, reasons

    def match_all(self, goal: str, window: dict | None = None,
                  screen_state: str | None = None) -> list[SkillMatch]:
        self._maybe_reload()
        window = window or {}
        matches = []
        for skill in self._skills:
            score, reasons = self._score(skill, goal, window, screen_state or "")
            if score > 0:
                matches.append(SkillMatch(score=score, skill=skill, reasons=reasons))
        matches.sort(key=lambda m: (m.score, m.skill.priority), reverse=True)
        return matches
```

### A.2 `app/formatters.py` 新增

```python
def format_window_info(window: dict | None) -> str:
    if not window:
        return "未知（以截图为准）"
    title = window.get("title") or "未知窗口"
    os_name = window.get("os") or "未知系统"
    return f"{title}（{os_name}）"


def format_skills(skills: list[dict], max_chars: int = 1200) -> str:
    if not skills:
        return ""

    header = (
        "<skills>\n"
        "以下是与当前任务相关的技能说明，来自项目技能库。"
        "技能优先于你的先验知识；当技能与你的记忆冲突时，以技能为准。"
        "如果当前屏幕与技能描述不一致，以当前屏幕为准。\n"
    )
    footer = (
        "\n</skills>\n"
        "如果本步动作参考了技能，请在 reasoning 开头写 [skill: 技能名]。"
    )

    parts, used = [], len(header) + len(footer)
    for skill in skills:
        block = (
            f"\n## 技能：{skill['name']}（v{skill.get('version', 1)}）\n"
            f"{skill['body'].strip()}\n"
        )
        if used + len(block) > max_chars:
            remain = max_chars - used - 100
            if remain < 200:
                break
            block = block[:remain] + "\n……（技能正文已截断）\n"
        parts.append(block)
        used += len(block)

    if not parts:
        return ""
    return header + "".join(parts) + footer
```

### A.3 `app/skill_router.py`

```python
import logging

from skill_registry import SkillRegistry, SkillMatch

logger = logging.getLogger(__name__)


def _to_state(match: SkillMatch) -> dict:
    return {
        "name": match.skill.name,
        "version": match.skill.version,
        "description": match.skill.description,
        "body": match.skill.body,
        "score": match.score,
        "reasons": match.reasons,
    }


def _select(candidates, previous, max_active, max_chars):
    previous = previous or []
    previous_names = {s["name"] for s in previous}
    selected = list(previous)[:max_active]

    # 切换：max_active=1 时，新候选明显更强才替换，避免每步抖动
    if selected and max_active == 1 and candidates:
        current_score = max((s.get("score", 0) for s in selected), default=0)
        best_new = candidates[0]
        if best_new.skill.name not in previous_names and best_new.score >= current_score + 3:
            selected = [_to_state(best_new)]
            previous_names = {best_new.skill.name}

    # 补充新技能
    for match in candidates:
        if len(selected) >= max_active:
            break
        if match.skill.name in previous_names:
            continue
        selected.append(_to_state(match))

    # 按字符上限裁剪：先丢低分，再交给 format_skills 截断
    selected.sort(key=lambda s: s.get("score", 0), reverse=True)
    total = 0
    kept = []
    for skill in selected:
        size = len(skill.get("body") or "")
        if kept and total + size > max_chars:
            break
        kept.append(skill)
        total += size
    return kept
```

> 完整版还需要处理 `loaded_skill_names`、日志和异常；这里只展示骨架。

### A.4 Planner 注入

```python
from formatters import format_skills, format_window_info

skill_block = format_skills(
    state.get("active_skills") or [],
    max_chars=cfg.skills_max_chars,
)
system_prompt = PLANNER_SYSTEM_PROMPT
if skill_block:
    system_prompt = system_prompt + "\n\n" + skill_block

user_text = PLANNER_USER_TEMPLATE.format(
    # ... 其他字段
    window_info=format_window_info(state.get("window_info")),
)
```

---

## 附录 B：技能作者 checklist

新增一条技能前，逐项确认：

- [ ] 这条技能只解决一类问题，正文 ≤ 600 字；
- [ ] 第一段就是"推荐做法"，不是背景介绍；
- [ ] 写清了"过时/不推荐"的做法；
- [ ] 写清了成功判据，且是屏幕上可观察的静态状态；
- [ ] 写清了常见坑和备选路径；
- [ ] 没有写死坐标；
- [ ] 触发词覆盖了用户可能的目标表达（中文 + 英文 + 同义词）；
- [ ] `apps` 用了窗口标题的实际子串；
- [ ] `os` 标注正确；
- [ ] YAML 中的中文和特殊字符用引号包好，避免 `:` / `#` 截断；
- [ ] 高风险操作有确认步骤；
- [ ] `last_verified` 是今天；
- [ ] `python skill_registry.py --validate` 通过；
- [ ] `--match` 模拟检索能命中，且无关目标不命中；
- [ ] 至少跑过一次真实任务，确认技能没有误导模型。
