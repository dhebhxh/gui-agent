# GUI Agent：基于多模态大模型的桌面 GUI 智能体

> 用自然语言下达任务，让智能体在真实桌面环境中完成“观察 → 验证 → 规划 → 执行”的闭环。

## 一、项目简介

**项目定位**：本项目是一个面向桌面环境的 GUI 智能体。用户输入自然语言任务后，Agent 通过目标机获取屏幕截图，结合多模态大模型判断上一步动作是否达成预期，再规划并执行下一步鼠标或键盘操作，循环验证直到任务完成。

**适用场景**：

- 在 Windows 10/11 桌面上完成打开应用、搜索、文件管理、系统设置等操作；
- 在浏览器和网页中完成搜索、表单填写、下载、收藏等交互；
- 在 Excel、PowerPoint 等办公软件中完成设置和简单编辑任务；
- 作为多模态大模型、Agent 工作流和桌面自动化的学习与研究项目。

**技术栈**：Qwen2.5-VL-7B-Instruct、LangGraph、vLLM、FastAPI、PyAutoGUI、mss、ScreenParser（YOLO）、Pydantic。

**项目状态**：当前仓库包含可运行的双机 Agent 原型、技能库、20 个任务的评测资料，以及基于 Mind2Web、ScreenAgent、WebArena-Verified 的 QLoRA SFT 微调代码。当前主流程的界面元素检测使用 ScreenParser YOLO。

> Agent 会真实移动鼠标、点击和输入文字，建议在测试环境或空桌面上运行，并提前保存重要文件。

## 二、功能特性

- 端到端闭环：`Perception → Verifier → SkillRouter → Planner → Executor`，每一步都从最新屏幕状态出发。
- 验证与规划分离：Verifier 和 Planner 分别调用 VLLM，Verifier 只判断上一步动作是否达成预期，不参与下一步规划。
- 独立验证证据：使用 OpenCV 计算动作前后的全局/局部像素差分，把客观指标和两张截图一起交给 Verifier。
- 技能库：以 `SKILL.md` 保存本地模型不熟悉的软件操作知识，按目标、窗口标题和屏幕状态检索，支持热更新。
- 支持 8 种规划动作：左键单击、右键单击、左键双击、左键拖拽、文本输入、快捷键、滚动、结束任务。
- 坐标换算：Planner 使用缩放后截图上的坐标，Executor 执行前按 `scale_x`、`scale_y` 还原到原始屏幕坐标。
- 双机部署：目标机负责截图和真实动作执行，推理机负责 Agent 循环和模型服务。
- 运行可观测：保存日志、原始截图、缩放截图、元素标注图和每一步的验证历史，并支持启动前自动清理旧产物。
- 模型微调与评测：包含 Mind2Web、ScreenAgent、WebArena-Verified 数据清洗、QLoRA SFT 实验和 20 个桌面/Office/网页任务评测资料。

## 三、整体架构

### 3.1 部署拓扑

```mermaid
flowchart LR
    subgraph Inference["推理机（GPU）"]
        direction TB
        Agent["Agent（LangGraph）<br/>Perception / Verifier<br/>SkillRouter / Planner / Executor"]
        VLLM["vLLM :8000<br/>Qwen2.5-VL-7B-Instruct"]
        Agent -->|"OpenAI 兼容接口"| VLLM
    end

    subgraph Target["目标机（Windows）"]
        direction TB
        Server["target_server.py :8001<br/>GET /screenshot<br/>GET /window<br/>POST /execute"]
        Dispatcher["ActionDispatcher<br/>PyAutoGUI / mss"]
        Server --> Dispatcher
    end

    Agent -->|"HTTP :8001（经 SSH -R 反向隧道）"| Server
```

- 目标机在 `gui_agent` 环境中运行 [target_server.py](app/target_server.py)，向 Agent 提供截图、前台窗口信息和动作执行接口。
- 推理机上 Agent 运行在 `gui_agent` 环境，vLLM 服务运行在 `vllm` 环境；Agent 通过 `config.local_server_url` 访问目标机服务。
- 两台机器部署时，从目标机发起 SSH 反向隧道，把目标机的 8001 端口映射到推理机的本地 8001 端口；同一台机器运行时不需要隧道。

### 3.2 Agent 工作流

```mermaid
flowchart LR
    Perception["Perception"] --> Verifier["Verifier"]
    Verifier --> SkillRouter["SkillRouter"]
    SkillRouter --> Planner["Planner"]
    Planner --> Executor["Executor"]
    Executor --> Perception
    Planner -->|"finish 或 step ≥ max_steps"| Done(["结束任务"])
```

- 每个 step 通常包含一次 Verifier 调用和一次 Planner 调用（除了第一次循环）。
- Planner 输出 `finish`，或 `step >= max_steps` 时结束任务。
- `SkillRouter` 不调用 VLM，只负责确定本步注入哪些技能。

### 3.3 节点职责

| 节点 | 文件 | 职责 |
|---|---|---|
| Perception | [perception.py](app/perception.py) | 获取目标机截图和前台窗口信息，保存截图，按配置缩放，检测界面元素，并保留上一帧供 Verifier 对比 |
| Verifier | [verifier.py](app/verifier.py) | 对比动作执行前后的截图，调用 VLLM 判断上一步动作是否达到预期，输出 `success` / `unexpected_change` / `no_change`、判断依据和当前屏幕描述 |
| SkillRouter | [skill_router.py](app/skill_router.py) | 根据目标、窗口信息和 `screen_state` 检索技能，维护当前生效技能 |
| Planner | [planner.py](app/planner.py) | 结合验证结论、当前屏幕、历史、窗口信息和技能，规划下一步动作 |
| Executor | [executor.py](app/executor.py) | 把缩放坐标还原为原图坐标，通过 HTTP 调用目标机执行动作，并维护步数 |

### 3.4 关键状态字段

`AgentState` 定义在 [state.py](app/state.py)，主要字段按职责分组如下：

- 任务控制：`goal`、`step`、`finished`。
- 感知结果：`orig_screenshot`、`resized_screenshot`、`resize_info`、`elements`、`window_info`、`old_resized_screenshot`、`old_elements`。
- 验证结果：`local_diff`、`global_diff`、`last_action_verdict`、`verification_reason`、`screen_state`。
- 技能上下文：`active_skills`、`loaded_skill_names`。
- 规划与执行：`action`、`plan_reasoning`、`expected_screen_state`。
- 历史与对话：`history`、`messages`。

## 四、仓库目录结构

```text
gui-agent/
├── app/                          # Agent 核心代码与目标机服务
│   ├── agent.py                  # 对外入口：编译工作流并流式执行任务
│   ├── graph.py                  # LangGraph 节点与循环关系
│   ├── state.py                  # 节点共享状态 AgentState
│   ├── config.py                 # 模型、服务地址和运行开关
│   ├── perception.py             # 截图、窗口信息、缩放和元素检测
│   ├── screen_parser.py          # ScreenParser YOLO 元素检测器
│   ├── screen_diff.py            # 动作前后截图的像素差分
│   ├── verifier.py               # 动作结果验证节点
│   ├── skill_router.py           # 技能检索和注入节点
│   ├── planner.py                # 下一步动作规划节点
│   ├── executor.py               # 远程动作执行节点
│   ├── action_dispatcher.py      # 目标机上的 PyAutoGUI/mss 动作分发
│   ├── target_server.py          # 目标机 FastAPI 服务
│   ├── skill_registry.py         # SKILL.md 加载、校验和检索
│   ├── schema.py                 # 动作模型和 Planner/Verifier 输出 Schema
│   ├── prompts.py                # Verifier/Planner 中文提示词模板
│   ├── formatters.py             # 提示词格式化函数
│   ├── llm_utils.py              # VLLM 输入构造与日志脱敏
│   ├── logging_config.py         # 日志配置
│   ├── cleanup.py                # 旧日志和截图清理
│   ├── cli.py                    # 命令行入口
│   ├── main.py                   # 示例任务入口
│   ├── logs/                     # 20 个任务的评测日志
│   ├── models/                   # 模型权重目录（不入库，首次运行自动下载）
│   └── tests/                    # pytest 测试、环境检查和服务/实验脚本
├── skills/                       # 可热更新的 SKILL.md 技能库
├── data/                         # 数据清洗、样本查看和微调代码
├── documents/                    # 调研报告、模块报告、测试报告、周报、评测脚本与可视化图片
├── video/                        # 演示视频
├── gui-agent-requirements.txt     # gui_agent 环境依赖清单（Agent、目标机服务、数据与测试）
├── inference-requirements.txt     # vllm 环境依赖清单（推理引擎）
└── README.md
```

`app/tests/` 下的文件按用途分为三类：

- `test_*.py`：pytest 测试和环境检查；
- `check_*.py`：需要手动运行的服务连通性检查；
- `eval_*.py`：需要模型或数据集的对比实验脚本。

## 五、快速开始

### 5.1 环境要求

- **目标机**：Windows 10/11，Python 3.10，可正常截屏并能使用 PyAutoGUI 控制鼠标键盘。
- **推理机**：Python 3.10，具备运行 Qwen2.5-VL-7B-Instruct 的 NVIDIA GPU；开发时推理和训练部署在 AutoDL 上。
- **模型**：准备 Qwen2.5-VL-7B-Instruct 权重；ScreenParser 权重在首次检测元素时自动从 Hugging Face 下载到 `app/models/screenparser/best.pt`。
- 目标机和推理机可以是两台机器，也可以运行在同一台机器上。

项目使用两个相互独立的 conda 环境；除 vLLM 服务本身外，其余工作都在 `gui_agent` 环境中完成：

| 环境 | 依赖清单 | 用途 |
|---|---|---|
| `gui_agent` | [gui-agent-requirements.txt](gui-agent-requirements.txt) | Agent 全部节点、目标机服务 `target_server.py`、技能库脚本、数据清洗与微调、pytest 与环境检查 |
| `vllm` | [inference-requirements.txt](inference-requirements.txt) | 只用于运行 vLLM 推理服务（Qwen2.5-VL-7B-Instruct 的 OpenAI 兼容接口） |

- 两个环境均基于 Python 3.10，清单为 Linux-64 平台导出：`gui_agent` 使用 PyTorch 2.2.1+cu121，`vllm` 使用 vLLM 0.8.5.post1、PyTorch 2.6.0。
- Agent 通过 HTTP 调用 vLLM，`gui_agent` 环境不需要安装 `vllm`；`vllm` 环境也不包含 LangGraph、PyAutoGUI、mss 等 Agent 与目标机依赖，不能用来运行 Agent 或目标机服务。

### 5.2 安装依赖

两个依赖清单都是 `conda list --export` 导出格式，既包含 conda 包，也包含大量通过 pip 安装的包（build 为 `pypi_0`）。`conda create --file` 无法直接解析 `pypi_0` 条目，因此先创建 Python 3.10 的 conda 环境，再把清单中的 PyPI 条目转换为 pip requirements 后安装。以下命令在仓库根目录执行：

创建 `gui_agent` 环境（Agent、目标机服务、数据清洗与训练、测试）：

```bash
conda create -n gui_agent python=3.10 -y
conda activate gui_agent
awk -F= '/=pypi_0$/ {print $1"=="$2}' gui-agent-requirements.txt > /tmp/gui_agent_pip.txt
pip install -r /tmp/gui_agent_pip.txt --extra-index-url https://download.pytorch.org/whl/cu121
```

创建 `vllm` 环境（只在推理机上需要）：

```bash
conda create -n vllm python=3.10 -y
conda activate vllm
awk -F= '/=pypi_0$/ {print $1"=="$2}' inference-requirements.txt > /tmp/vllm_pip.txt
pip install -r /tmp/vllm_pip.txt
```

说明：

- `gui_agent` 清单中的 PyTorch 版本带 `+cu121` 后缀，安装时必须保留 `--extra-index-url https://download.pytorch.org/whl/cu121`，否则 pip 找不到对应 wheel。
- 清单中不带 `pypi_0` 的条目是 conda 基础包（Python、系统库等），由 `conda create` 提供；Windows 上可用 Git Bash 执行上述命令。
- `gui_agent` 清单已包含清洗、查看和训练所需的 `peft`、`trl`、`accelerate`、`bitsandbytes`、`qwen-vl-utils`、`matplotlib` 等依赖，无需再单独安装；操作见 [data/README.md](data/README.md) 的“安装依赖”一节。
- 后续命令请先 `conda activate` 对应环境：Agent、目标机服务和测试使用 `gui_agent`，只有 `vllm serve` 使用 `vllm`。

### 5.3 配置模型与服务地址

编辑 [app/config.py](app/config.py)：

```python
model_name = "Qwen2.5-VL-7B-Instruct"
base_url = "http://127.0.0.1:8000/v1"
local_server_url = "http://127.0.0.1:8001/"
max_steps = 10
```

- 如果 vLLM 使用其他服务地址或模型名，需要同步修改 `base_url` 和 `model_name`。
- `local_server_url` 应指向 Agent 所在机器能够访问的目标机服务；使用 SSH 反向隧道时保持 `http://127.0.0.1:8001/` 即可。
- 技能注入和屏幕元素开关见 5.8 节。

### 5.4 启动目标机服务

在目标机的仓库根目录激活 `gui_agent` 环境后执行：

```bash
conda activate gui_agent
cd app
uvicorn target_server:app --host 0.0.0.0 --port 8001
```

如果是两台机器部署，还需要在目标机另开一个终端，建立指向推理机的 SSH 反向隧道：

```bash
ssh -CNg -R 8001:127.0.0.1:8001 -p <SSH端口> <用户名>@<推理机地址>
```

隧道建立后，推理机的 `127.0.0.1:8001` 会转发到目标机的 8001 端口。请保持隧道终端不要断开；如果推理机和目标机是同一台机器，可跳过这一步。

目标机服务提供以下接口：

- `GET /screenshot`：获取当前屏幕截图；
- `GET /window`：获取前台窗口标题和操作系统；
- `POST /execute`：执行鼠标或键盘动作；
- `/docs`：FastAPI 自动生成的接口文档。

### 5.5 启动 vLLM 服务

在推理机上激活 `vllm` 环境后启动 Qwen2.5-VL-7B-Instruct：

```bash
conda activate vllm
vllm serve /path/to/Qwen2.5-VL-7B-Instruct \
    --served-model-name Qwen2.5-VL-7B-Instruct \
    --trust-remote-code \
    --host 0.0.0.0 \
    --port 8000 \
    --dtype bfloat16 \
    --gpu-memory-utilization 0.90 \
    --max-model-len 8192 \
    --max-num-seqs 2
```

请将 `/path/to/Qwen2.5-VL-7B-Instruct` 替换为实际模型路径，并确保 `--served-model-name` 与 `app/config.py` 中的 `model_name` 一致。

如需将推理模型从基座模型替换为微调后的模型，见第八章 8.2 节；数据准备、清洗和训练流程见 [data/README.md](data/README.md)。

### 5.6 启动 Agent

在推理机的仓库根目录激活 `gui_agent` 环境后执行：

```bash
conda activate gui_agent
cd app
python cli.py "打开浏览器并搜索 python 教程"
```

- `cli.py` 默认会在启动前清理上一次运行留下的 `agent_run.log` 和 `screenshot/` 一级目录下的 PNG 文件；使用 `--no-clean` 可以跳过清理。
- 运行日志写入 `agent_run.log`，截图和标注图写入 `screenshot/`。由于这两个路径相对于当前工作目录，建议始终在 `app` 目录下启动 Agent。
- 也可以运行 `python main.py` 执行其中的示例任务；修改 `main.py` 里的 `goal` 即可更换目标。

### 5.7 环境检查与测试

本节命令均在 `gui_agent` 环境中执行。在仓库根目录激活环境后可运行：

```bash
conda activate gui_agent
pytest app/tests
```

直接运行环境自检脚本：

```bash
python app/tests/test_imports.py
python app/tests/test_functions.py
```

`test_functions.py` 中的 GUI/OCR 检查需要真实桌面环境；通过 pytest 运行时默认跳过，设置 `RUN_GUI_ENV_TESTS=1` 后再执行。

服务启动后，可以手动检查连通性：

```bash
python app/tests/check_target_server.py
python app/tests/check_vllm_service.py
```

`check_target_server.py` 默认检查 `http://127.0.0.1:8001`，可用 `TARGET_SERVER_URL` 覆盖；`check_vllm_service.py` 可用 `VLLM_BASE_URL` 和 `VLLM_MODEL_NAME` 覆盖默认配置。

模型相关的实验脚本：

```bash
python app/tests/eval_smart_resize.py
python app/tests/eval_screenparser_resize.py
```

这两个脚本需要本地模型、示例截图或数据集，属于手动评测工具。

### 5.8 常用开关

以下两个开关在 `app/config.py` 加载时读取：

| 环境变量 | 默认值 | 作用 |
|---|---:|---|
| `SKILLS_ENABLED` | `1` | 设为 `0` 关闭技能注入，用于和基线对比 |
| `ELEMENTS_IN_PROMPT_ENABLED` | `0` | 设为 `1` 把屏幕元素列表加入 Planner 提示词；默认不加入 |

Linux/macOS 下可以这样设置：

```bash
export SKILLS_ENABLED=0
export ELEMENTS_IN_PROMPT_ENABLED=1
```

Windows PowerShell 下使用：

```powershell
$env:SKILLS_ENABLED = "0"
```

也可以在 `app` 目录下创建 `.env` 文件写入上述变量。运行参数如 `max_steps`、`max_elements_in_prompt`、截图采样算法等也集中在 [app/config.py](app/config.py) 中。

## 六、核心模块说明

### 6.1 Perception

[perception.py](app/perception.py) 每轮从目标机获取截图，同时调用 `GET /window` 获取前台窗口信息；窗口信息获取失败时会降级为空，不影响后续流程。截图会保存到当前目录下的 `screenshot/`，并保留上一帧供 Verifier 对比。

界面元素检测由 [screen_parser.py](app/screen_parser.py) 完成：它加载 `docling-project/ScreenParser` 的 YOLO 权重，按 `interactive`、`interactive_and_container` 或 `all` 过滤元素。本地权重不存在时会自动下载。

截图缩放由 `resampling_algorithm` 控制，默认值为字符串 `"None"`，即不额外预缩放。配置为 `nearest`、`bilinear`、`bicubic`、`lanczos` 等算法时，会使用 Qwen 的 `smart_resize` 调整尺寸，并在 `resize_info` 中记录 `scale_x`、`scale_y`。Planner 输出的是缩放后截图上的坐标，Executor 会按这两个比例还原为原始屏幕坐标。

### 6.2 Verifier

[verifier.py](app/verifier.py) 只负责判断上一步动作是否达成预期，不提出下一步动作。它先通过 [screen_diff.py](app/screen_diff.py) 计算动作前后截图的全局差异和动作位置附近的局部差异，再把两张截图、动作、预期屏幕状态和差分指标一起交给 VLLM。

- 第一次循环没有上一步动作，直接返回 `first_step`，不调用 VLLM。
- 缺少上一步动作或前后截图时也跳过 VLLM。
- 正常运行时输出 `last_action_verdict`、`verification_reason` 和 `screen_state`，并负责把这条验证记录追加到 `history`。

### 6.3 SkillRouter

[skill_router.py](app/skill_router.py) 位于 Verifier 和 Planner 之间，不调用 VLM。它根据任务目标、前台窗口和 `screen_state` 对技能库打分，选择当前步骤要注入的技能：

- 默认最多保留 1 条技能，总字符数不超过 1200；
- 仍然相关的技能会保持（sticky），避免每一步频繁切换；
- 新候选分数必须比当前技能高至少 3 分才会切换；
- 技能文件变化后自动重新加载，无需重启 Agent。

技能的编写格式和触发规则见 [skills/README.md](skills/README.md)，完整设计见 [Skill技能库-设计方案.md](documents/Skill技能库-设计方案.md)。

### 6.4 Planner

[planner.py](app/planner.py) 读取 Verifier 的结论、当前屏幕截图、目标、历史记录、窗口信息和当前技能，通过 `with_structured_output` 让 Qwen2.5-VL 输出结构化结果：

- `reasoning`：当前进展和下一步动作的理由；
- `action`：下一步动作；
- `expected_screen_state`：动作完成后应达到的屏幕状态，供下一轮 Verifier 判断。

如果模型输出未通过 Pydantic Schema 校验（例如把鼠标按键误写进 `modifiers`），Planner 会把校验错误回喂给模型重试，最多尝试 3 次。提示词在 [prompts.py](app/prompts.py)，历史、技能和窗口信息的格式化在 [formatters.py](app/formatters.py)。

### 6.5 Executor 与 ActionDispatcher

[executor.py](app/executor.py) 是图里的执行节点：

- 收到 `finish` 时直接结束任务；
- 其余动作先根据 `resize_info` 把坐标还原为原始屏幕坐标；
- 通过 `POST /execute` 把动作发送给目标机，等待 2 秒后进入下一轮 Perception。

[action_dispatcher.py](app/action_dispatcher.py) 运行在目标机上，使用 PyAutoGUI、mss 和剪贴板完成真实操作，包括单击、双击、右键、拖拽、快捷键、文本输入和滚动。它同时提供截图、获取光标位置、鼠标移动和按键按下/抬起等底层接口；Planner 最终可选择的是 [schema.py](app/schema.py) 中定义的 8 种动作。

### 6.6 Schema

[schema.py](app/schema.py) 使用 Pydantic 定义动作模型和 Planner/Verifier 输出结构：

- `ActionType` 列出 Planner 可选动作；
- 坐标字段显式拒绝布尔值；
- `modifiers` 使用 `Literal` 限定修饰键取值范围；
- `type_text` 的文本不能为空；
- `hot_key` 支持单个按键或按键列表；
- `PlannerOutputSchema` 和 `VerifierOutputSchema` 约束两个节点各自只输出自己负责的内容。

### 6.7 日志与清理

[logging_config.py](app/logging_config.py) 同时把日志输出到控制台和 `agent_run.log`，文件日志会过滤第三方库的日志。[cleanup.py](app/cleanup.py) 在每次 CLI 启动前删除旧日志和 `screenshot/` 一级目录下的 PNG 文件，删除失败时只记录警告，不中断任务。

## 七、技能库（Skills）

技能库用于保存本地模型不熟悉、且会随软件版本变化的程序性知识，例如 Windows 快捷键、Office 菜单路径和浏览器设置入口。每条技能都是一份 `SKILL.md`，由 YAML frontmatter 和 Markdown 正文组成。

当前仓库包含：

| 技能 | 说明 |
|---|---|
| [windows/task-manager](skills/windows/task-manager/SKILL.md) | 在 Windows 10/11 中打开任务管理器、结束进程、确认进程状态 |
| [windows/open-terminal](skills/windows/open-terminal/SKILL.md) | 通过“开始”菜单搜索打开终端 |
| [windows/recycle-bin-restore](skills/windows/recycle-bin-restore/SKILL.md) | 从回收站恢复误删的文件或文件夹 |
| [windows/startup-apps](skills/windows/startup-apps/SKILL.md) | 关闭指定软件的开机自启动 |
| [browser/chrome-clear-browsing-data](skills/browser/chrome-clear-browsing-data/SKILL.md) | 清除 Chrome/Edge 指定时间范围的浏览数据 |
| [office/excel-summary-sheet](skills/office/excel-summary-sheet/SKILL.md) | 在 Excel 中新建汇总表并用 SUM 计算列合计 |
| [office/ppt-background](skills/office/ppt-background/SKILL.md) | 把 PowerPoint 所有幻灯片背景改为指定纯色 |

触发规则：

- 目标关键词每个匹配 +3 分；
- 目标正则每个匹配 +6 分；
- 窗口标题匹配 +4 分，同一个技能的多个别名不重复叠加；
- 屏幕描述关键词每个匹配 +2 分；
- 仅窗口标题命中、没有目标或屏幕文本信号时，分数封顶为 2；
- 默认阈值是 3 分。

常用命令：

```bash
cd app

# 校验所有技能
python skill_registry.py --validate

# 列出所有技能
python skill_registry.py --list

# 模拟检索
python skill_registry.py --match "结束 WPS Office 进程" --window "任务管理器"
```

设置 `SKILLS_ENABLED=0` 可以关闭技能注入进行 A/B 对比；新增或修改技能后，下一次检索会自动加载。

## 八、模型微调

本项目对 Qwen2.5-VL-7B-Instruct 进行 QLoRA SFT 微调，数据清洗覆盖 Mind2Web、ScreenAgent 和 WebArena-Verified 三个数据集。清洗时会把操作、截图和目标坐标转换成统一的新版 SFT 样本，并按 Qwen 的 `smart_resize` 规则同步缩放图片与动作坐标，保证模型看到的图像尺寸与训练标签的坐标系一致。

模型微调按“准备数据 → 清洗数据 → 查看样本 → 训练与报告”的流程组织，数据准备、清洗、查看和训练的完整步骤统一放在 [data/README.md](data/README.md) 中：依赖安装、原始数据和模型权重下载见“一、准备数据集与模型”，清洗与样本查看见“二、清洗数据”，训练与报告见“三、训练与报告”。仓库不包含原始数据集和原始模型权重，复现者需要自行下载 Qwen2.5-VL-7B-Instruct 以及 Mind2Web、ScreenAgent、WebArena-Verified 原始数据，并确保下载路径与 [data/config.py](data/config.py) 中的配置一致。

数据入口包括 [clean_mind2web.py](data/clean_mind2web.py)、[clean_screenagent.py](data/clean_screenagent.py)、[clean_webarena.py](data/clean_webarena.py) 和 [common.py](data/common.py)，数据集路径集中在 [data/config.py](data/config.py)，新版提示词直接复用 [app/prompts.py](app/prompts.py)。训练入口为 [train.py](data/train.py)。

### 8.1 训练配置与结果

项目使用 QLoRA 对 Qwen2.5-VL-7B-Instruct 做多数据集 SFT。训练入口 [train.py](data/train.py) 会合并三个数据集清洗后生成的 `part_*` 分片，数据路径和输出目录集中在 [data/config.py](data/config.py)。本次训练的核心配置如下：

| 项目 | 配置 |
|---|---|
| 基座模型 | Qwen2.5-VL-7B-Instruct |
| 量化方式 | 4-bit NF4、double quant，计算精度 bfloat16 |
| LoRA | `r=16`、`lora_alpha=32`、`lora_dropout=0.05` |
| 目标模块 | 注意力 `q/k/v/o_proj` 与 MLP `gate/up/down_proj`，共 7 类线性层 |
| 训练轮次 | 2 epochs |
| batch | `per_device_train_batch_size=1`，`gradient_accumulation_steps=16`（等效 16） |
| 学习率 | `2e-4` |
| 损失与打包 | `completion_only_loss=True`、`packing=False`、`max_length=None` |
| 精度与显存 | `bf16=True`、`gradient_checkpointing=True` |
| 日志与保存 | `logging_steps=10`、`save_steps=500`、`save_total_limit=3` |
| 训练环境 | RTX 4090 32GB、16 vCPU、62GB 内存；数据清洗约 2 小时，训练约 12 小时 |

第一次微调时曾出现明显的坐标定位漂移：Mind2Web 的长截图经过 Qwen 的 `smart_resize` 缩放，但对应的动作坐标没有同步缩放，导致图像尺寸与标签坐标系不一致。第二次清洗时同步缩放了动作坐标，并让推理阶段复用同一套缩放策略，坐标定位能力随之恢复。这个问题也说明，微调数据的图像预处理和动作标签必须在同一坐标系下闭环检查。

本次训练共完成 **876 步、2 个 epoch**，每 10 步记录一次 loss，共 87 条记录，并保存了 `checkpoint-500` 和 `checkpoint-876`。训练 loss 从第 10 步的 **7.306** 下降到第 870 步的 **0.827**，最低记录为第 680 步的 **0.788**，后期在 0.8 附近小幅波动，整体进入收敛平台。

![Qwen2.5-VL QLoRA 训练 loss 曲线](documents/images/第05周-训练损失曲线.png)

*图 8-1：训练 loss 曲线。左侧为完整训练过程，右侧为 step ≥ 300 的收敛阶段；仅记录训练损失，未配置验证集。*

训练产物保存在 `TRAIN_OUTPUT_DIR` 中，核心是 LoRA 适配器 `adapter_model.safetensors` 与配置文件 `adapter_config.json`，后者记录了 rank、alpha、target_modules 等加载所需参数，两者必须配套使用。

![LoRA 微调产物](documents/images/第05周-LoRA微调产物.png)

*图 8-2：第 5 周 LoRA 微调产物目录，包含两个 checkpoint、适配器权重、训练参数和 processor/tokenizer 配置。*

需要说明的是，当前训练日志没有验证集指标，也没有覆盖三个数据集的完整下游评测。因此，图 8-1 只能说明训练损失收敛和训练过程完整，不能单独证明模型在 20 个 GUI 任务上的泛化效果；微调模型的任务级表现仍需通过第九章的评测口径进一步复测。

### 8.2 使用微调后的推理模型

`train.py` 的最终产物保存在 [data/config.py](data/config.py) 的 `TRAIN_OUTPUT_DIR`（默认 `/root/autodl-tmp/qwen25vl_sft`），内容是 LoRA 适配器（核心文件为 `adapter_model.safetensors` 和 `adapter_config.json`），不能直接作为 `vllm serve` 的模型目录。使用微调模型有两种方式。

**方式一：先把 LoRA 适配器合并进基座模型（推荐）**

```bash
python - <<'PY'
import torch
from peft import PeftModel
from transformers import AutoModelForImageTextToText, AutoProcessor

base_dir = "/root/autodl-tmp/Qwen2.5-VL-7B-Instruct"
adapter_dir = "/root/autodl-tmp/qwen25vl_sft"
merged_dir = "/root/autodl-tmp/Qwen2.5-VL-7B-Instruct-sft"

model = AutoModelForImageTextToText.from_pretrained(
    base_dir,
    torch_dtype=torch.bfloat16,
    device_map="auto",
)
model = PeftModel.from_pretrained(model, adapter_dir)
model = model.merge_and_unload()
model.save_pretrained(merged_dir, safe_serialization=True)
AutoProcessor.from_pretrained(base_dir).save_pretrained(merged_dir)
PY
```

然后像 5.5 节启动基座模型一样启动合并后的模型，只替换模型目录和 `--served-model-name`：

```bash
vllm serve /root/autodl-tmp/Qwen2.5-VL-7B-Instruct-sft \
    --served-model-name qwen25vl-sft \
    --trust-remote-code \
    --host 0.0.0.0 \
    --port 8000 \
    --dtype bfloat16 \
    --gpu-memory-utilization 0.90 \
    --max-model-len 8192 \
    --max-num-seqs 2
```

**方式二：由 vLLM 在基座模型上直接加载 LoRA 适配器**

在当前 vLLM 版本支持 Qwen2.5-VL LoRA 时，可以保留基座模型，并额外注册适配器：

```bash
vllm serve /root/autodl-tmp/Qwen2.5-VL-7B-Instruct \
    --served-model-name Qwen2.5-VL-7B-Instruct \
    --enable-lora \
    --lora-modules qwen25vl-sft=/root/autodl-tmp/qwen25vl_sft \
    --max-lora-rank 16 \
    --trust-remote-code \
    --host 0.0.0.0 \
    --port 8000 \
    --dtype bfloat16 \
    --gpu-memory-utilization 0.90 \
    --max-model-len 8192 \
    --max-num-seqs 2
```

**让 Agent 使用微调模型**

按上面的命令启动时，两种方式请求微调模型使用的模型名都是 `qwen25vl-sft`。启动 Agent 前，将 [app/config.py](app/config.py) 中的 `model_name` 从 `"Qwen2.5-VL-7B-Instruct"` 改为 `"qwen25vl-sft"`（`base_url` 保持 `http://127.0.0.1:8000/v1` 不变）：

```python
model_name = "qwen25vl-sft"
base_url = "http://127.0.0.1:8000/v1"
```

方式一中，如果希望继续使用 `Qwen2.5-VL-7B-Instruct` 这个模型名，可以把启动命令里的 `--served-model-name` 改为 `Qwen2.5-VL-7B-Instruct`，此时 `app/config.py` 不需要修改，请求到的仍是合并了适配器的微调模型。方式二不能沿用基座模型名，否则请求到的是未加载适配器的基座模型；使用适配器时必须使用 `qwen25vl-sft`。

切换后可在仓库根目录执行以下命令检查服务是否以新模型名正常响应：

```bash
VLLM_MODEL_NAME=qwen25vl-sft python app/tests/check_vllm_service.py
```

另外，微调数据在 `data/common.py` 中会先用 `smart_resize` 缩放图片并同步换算坐标。为了让推理时的图像尺度与训练一致，建议将 [app/config.py](app/config.py) 的 `resampling_algorithm` 从默认的 `"None"` 改为已支持的缩放算法（如 `"bicubic"`），`min_pixels` 和 `max_pixels` 保持默认即可与 `data/common.py` 保持一致。

## 九、评测与结果

### 9.1 评测设置与口径

本章结果来自仓库内 [app/logs](app/logs) 的 20 份任务日志，每份日志对应一次独立运行。任务只向 Agent 提供自然语言目标，不提供操作步骤；执行结束后，根据最终屏幕状态和完成条件人工核验任务是否成功。具体设置如下：

| 项目 | 配置 |
|---|---|
| 评测时间 | 2026-12-12 至 2026-12-14 |
| 操作系统 | Windows 11，1920×1080 |
| 推理模型 | Qwen2.5-VL-7B-Instruct（基座模型，未加载 LoRA） |
| 推理服务 | vLLM，OpenAI 兼容接口 |
| Agent 框架 | LangGraph，`Perception → Verifier → SkillRouter → Planner → Executor` |
| 关键参数 | `max_steps=10`，每次动作执行后等待 2 秒 |
| 运行方式 | AutoDL 运行 Agent，本地 Windows 截图和执行动作，通过 SSH 隧道通信 |
| 成功判据 | 任务终态达到自然语言目标；由 Verifier 屏幕描述、Planner 最后动作和日志结束状态人工复核 |
| 任务分类 | 桌面/系统 4 个、Office 3 个、浏览器/网页 13 个 |

20 个任务覆盖文件操作、系统设置、Excel、PowerPoint、网页表单、地图路线、数据查询、浏览器设置、翻译、下载、PDF 导出、收藏夹和聊天发送等场景。技能库默认开启，第 3 个任务的日志中可以看到 `windows-startup-apps` 技能被注入 Planner。

需要特别说明：本次 20 任务日志中的模型字段全部是 `Qwen2.5-VL-7B-Instruct`，没有出现微调适配器。因此本章评测的是“当前 Agent 架构 + 基座模型”，不是第 6、7 周使用的 LoRA 微调模型；两者的关系见 9.5 节。

### 9.2 总体结果

20 个任务中 **19 个成功、1 个失败，任务成功率 95.0%**。失败任务为 P12“勾选网页全部复选框”，原因是只勾选了第一个复选框就提前结束。所有任务都在 10 步内以 `finish` 结束，没有出现第 7 周基线中的“步数耗尽”。

| 指标 | 结果 |
|---|---:|
| 成功任务 | 19 / 20（95.0%） |
| 规划总步数（含 `finish`） | 95 步 |
| 平均规划步数 | 4.75 步/任务 |
| 实际执行动作数 | 75 个 |
| 平均实际动作数 | 3.75 个/任务 |
| 单任务步数范围 | 3–8 步 |
| 总耗时 | 1323 秒（约 22 分钟） |
| 平均耗时 / 中位耗时 | 66.2 秒 / 54.5 秒 |
| 最长耗时任务 | P11 查询两地驾车路线，125 秒 |
| 最短耗时任务 | P05 Excel 计算表格总和，26 秒 |

![20 个 GUI 任务评测结果总览](documents/images/第09周-评测结果总览.png)

*图 9-1：总体成功率与分类成功率。桌面/系统 4/4、Office 3/3、浏览器/网页 12/13。*

动作层面，75 个实际动作中左键单击 58 次、文本输入 8 次、滚动 5 次、右键单击 2 次、左键双击 1 次、快捷键 1 次；左键拖拽在本次任务集中没有使用。规划步数共 95 个，其中 20 个是每个任务最后的结束动作 `finish`。

![各任务执行步数](documents/images/第09周-任务执行步数.png)

*图 9-2：各任务规划步数（含最终 `finish`）。最长任务为 8 步，均未触及 `max_steps=10`。*

![执行步数与任务耗时](documents/images/第09周-执行步数与耗时.png)

*图 9-3：执行步数与耗时的关系。红色叉号是唯一失败任务 P12；长程任务 P08、P11、P18、P20 的耗时明显更高。*

Verifier 共产生 95 条判断记录，其中每个任务第一步的 20 条为 `first_step`，不调用 VLM；其余 75 条是动作级校验，包含 `success` 69 条、`no_change` 3 条、`unexpected_change` 3 条。也就是说，**动作级成功率为 69/75 = 92.0%**，但这不等于任务成功率：P12 中单个复选框的勾选被判定为 `success`，任务却因为 Planner 提前输出 `finish` 而失败。

![动作类型与 Verifier 结论分布](documents/images/第09周-动作与验证分布.png)

*图 9-4：动作类型分布与 Verifier 结论分布。`success` 是动作级结论，不能直接当作任务级成功率。*

### 9.3 逐任务结果

下表按本次评测的 20 份日志汇总。规划步数包含最后的 `finish`；耗时取日志中 `run start` 到 `Agent 运行结束` 的时间，包含截图、模型调用和动作等待。

| # | 任务 | 类别 | 规划步数 | 耗时 | 结果 | 日志 |
|---:|---|---|---:|---:|---|---|
| 1 | 浏览器搜索 | 浏览器/网页 | 4 | 42 秒 | 成功 | [日志](app/logs/浏览器搜索.log.txt) |
| 2 | 删除 Unity 项目 | 桌面/系统 | 4 | 43 秒 | 成功 | [日志](app/logs/删除unity项目.log.txt) |
| 3 | 关闭 Calendar 开机自启动 | 桌面/系统 | 5 | 53 秒 | 成功 | [日志](app/logs/关闭开机自启动.log.txt) |
| 4 | 从回收站恢复文件 | 桌面/系统 | 3 | 28 秒 | 成功 | [日志](app/logs/恢复回收站文件.log.txt) |
| 5 | Excel 计算表格总和 | Office | 3 | 26 秒 | 成功 | [日志](app/logs/计算表格总和.log.txt) |
| 6 | PPT 统一背景 | Office | 4 | 56 秒 | 成功 | [日志](app/logs/设置幻灯片背景.log.txt) |
| 7 | Excel 设置货币格式 | Office | 6 | 84 秒 | 成功 | [日志](app/logs/设置单元格格式.log.txt) |
| 8 | 图片裁剪为身份证比例 | 桌面/系统 | 8 | 117 秒 | 成功 | [日志](app/logs/图片裁剪.log.txt) |
| 9 | 下载并打开网页文件 | 浏览器/网页 | 3 | 43 秒 | 成功 | [日志](app/logs/下载文件.log.txt) |
| 10 | 删除最近一小时浏览数据 | 浏览器/网页 | 6 | 91 秒 | 成功 | [日志](app/logs/删除浏览数据.log.txt) |
| 11 | 查询两地驾车路线 | 浏览器/网页 | 8 | 125 秒 | 成功 | [日志](app/logs/搜索两地间路程.log.txt) |
| 12 | 勾选网页全部复选框 | 浏览器/网页 | 3 | 43 秒 | **失败（提前结束）** | [日志](app/logs/勾选网页复选框.log.txt) |
| 13 | 选择网页下拉菜单 | 浏览器/网页 | 3 | 43 秒 | 成功 | [日志](app/logs/选择网页下拉菜单选项.log.txt) |
| 14 | 将网页加入收藏夹 | 浏览器/网页 | 3 | 43 秒 | 成功 | [日志](app/logs/将当前网页添加到收藏夹.log.txt) |
| 15 | 将网页保存为 PDF | 浏览器/网页 | 5 | 75 秒 | 成功 | [日志](app/logs/将当前网页保存为PDF版本.log.txt) |
| 16 | 翻译英文网页 | 浏览器/网页 | 5 | 75 秒 | 成功 | [日志](app/logs/翻译英文网页为中文.log.txt) |
| 17 | 聊天框输入并发送消息 | 浏览器/网页 | 4 | 60 秒 | 成功 | [日志](app/logs/在聊天框中输入你好并发送.log.txt) |
| 18 | 填写披萨订购表单 | 浏览器/网页 | 7 | 110 秒 | 成功 | [日志](app/logs/填写网页表单.log.txt) |
| 19 | 购物网站加入购物车 | 浏览器/网页 | 3 | 43 秒 | 成功 | [日志](app/logs/购物网站.log.txt) |
| 20 | 查询城市年度统计数据 | 浏览器/网页 | 8 | 123 秒 | 成功 | [日志](app/logs/查询城市年度统计数据.log.txt) |

汇总表同时以 CSV 形式保存在 [task_results.csv](documents/eval/task_results.csv) 中，包含日志中的原始目标、实际动作数和失败备注，便于二次分析。

### 9.4 与历史评测及微调结果的关系

早期结果主要记录在 [第05周-周报.md](documents/第05周-周报.md)、[第06周-周报.md](documents/第06周-周报.md)、[第06周-测试日志.md](documents/第06周-测试日志.md) 和 [第07周-周报.md](documents/第07周-周报.md) 中。它们与本次评测的关系可以概括为：

| 阶段 | 证据 | 结果或观察 |
|---|---|---|
| 早期单次 VLM 验证 + 规划 | 第 6 周 5.1、第 6 周测试日志 | 单击 Firefox 未打开后，模型仍重复单击，验证反馈没有有效转化为策略调整 |
| 引入独立 Verifier | 第 6 周 5.2 | 单击被判定 `no_change` 后，Planner 改为双击，3 步完成打开浏览器；重复测试流程一致 |
| 第一次 LoRA 微调 | 第 5 周 6.3、第 6 周 2.1 | 876 步训练完成，但坐标定位明显漂移 |
| 第二次 LoRA 微调 | 第 6 周 2.2–2.3 | 修正 `smart_resize` 后的坐标同步，定位能力恢复；缺少完整的 20 任务定量复测 |
| 第 7 周 20 任务基线 | 第 7 周 3.1–3.2 | 归纳出误判成功、误判失败、重复动作、提前结束、步数耗尽、定位偏差六类问题；未给出完整逐任务成功率表 |
| 本次 20 任务日志 | 本章 9.2 | 基座模型 19/20 成功；1 例提前结束；无步数耗尽；平均 4.75 个规划步 |

## 十、文档与演示

### 10.1 文档

- 项目结项：[GUI-Agent-项目结项报告.md](documents/GUI-Agent-项目结项报告.md)
- 技术调研：[GUI-Agent-调研报告.md](documents/GUI-Agent-调研报告.md)、[ScreenAgent与UI-TARS-技术对比报告.md](documents/ScreenAgent与UI-TARS-技术对比报告.md)
- 数据处理：[数据集-预处理报告.md](documents/数据集-预处理报告.md)
- 技能库：[Skill技能库-设计方案.md](documents/Skill技能库-设计方案.md)、[skills/README.md](skills/README.md)
- 动作模块：[ActionDispatcher-模块架构与动作清单.md](documents/ActionDispatcher-模块架构与动作清单.md)、[ActionDispatcher-测试报告.md](documents/ActionDispatcher-测试报告.md)
- 元素提取：[ScreenElementExtractor-模块说明.md](documents/ScreenElementExtractor-模块说明.md)、[ScreenElementExtractor-测试报告.md](documents/ScreenElementExtractor-测试报告.md)
- 评测与可视化：20 个任务日志见 [app/logs](app/logs)，汇总数据见 [task_results.csv](documents/eval/task_results.csv)，评测脚本见 [evaluate.py](documents/eval/evaluate.py)；早期测试记录见 [第06周-测试日志.md](documents/第06周-测试日志.md)
- 周报：[第01周-周报.md](documents/第01周-周报.md)、[第02周-周报.md](documents/第02周-周报.md)、[第03周-周报.md](documents/第03周-周报.md)、[第04周-周报.md](documents/第04周-周报.md)、[第05周-周报.md](documents/第05周-周报.md)、[第06周-周报.md](documents/第06周-周报.md)、[第07周-周报.md](documents/第07周-周报.md)
- 微调说明：[data/README.md](data/README.md)

## 十一、后续优化方向

- 提升 Verifier 对加载动画、局部变化和弹窗的辨认能力，让 Planner 更有效地利用验证结论；
- 完善长程任务的失败检测、重试和恢复策略；
- 在现有 20 任务评测基础上补充多次重复、微调模型对比和自动判分；
- 扩充技能库，覆盖更多 Windows 设置、Office 操作和网页应用；
- 适配多显示器、高 DPI 和更多模型；
- 进一步拆分和打包模块，补充自动化测试、配置示例和部署脚本。

## 十二、参考与致谢

### 12.1 论文与综述

项目使用过的论文、综述如下，均保留可访问的 arXiv 或 DOI 入口。

1. Yujia Qin 等. UI-TARS: Pioneering Automated GUI Interaction with Native Agents. arXiv:2501.12326, 2025. [链接](https://arxiv.org/abs/2501.12326)
2. Runliang Niu 等. ScreenAgent: A Vision Language Model-driven Computer Control Agent. arXiv:2402.07945, 2024. [链接](https://arxiv.org/abs/2402.07945)
3. Siyuan Hu 等. The Dawn of GUI Agent: A Preliminary Case Study with Claude 3.5 Computer Use. arXiv:2411.10323, 2024. [链接](https://arxiv.org/abs/2411.10323)
4. Dang Nguyen 等. GUI Agents: A Survey. arXiv:2412.13501, 2024. [链接](https://arxiv.org/abs/2412.13501)
5. 塔杰, 王亮, 刘进, 黄勃, 王一鹤. GUI-Agent：研究、应用与展望. 软件导刊, 2025, 24(8): 1-10. [DOI](https://doi.org/10.11907/rjdk.251140)
6. Bizhe Bai 等. Efficient GUI Agents: A Systems Survey of Observation, Memory, Action, and Runtime Optimization. arXiv:2609.02309, 2026. [链接](https://arxiv.org/abs/2609.02309)
7. Junan Hu 等. GUI Agents with Reinforcement Learning: Toward Digital Inhabitants. arXiv:2604.27955, 2026. [链接](https://arxiv.org/abs/2604.27955)
8. Shengcheng Yu 等. Software Engineering for and with GUI Agent. arXiv:2608.09278, 2026. [链接](https://arxiv.org/abs/2608.09278)
9. Yu Wu, Yi Yang. A Platform-Aware Survey of Execution, Verification, and Risk of Graphical User Interface Agents. Information Technology & Electronic Engineering, 2026, 27(7): 260103. [DOI](https://doi.org/10.1631/ENG.ITEE.2026.0103)

### 12.2 开源项目和工具

感谢以下开源项目和工具：

- pageeyes agent、astron-rpa、NexusDesk
- Qwen2.5-VL、vLLM、LangGraph、LangChain；
- ScreenParser（docling-project）、PyAutoGUI、mss、FastAPI；
- Claude Computer Use 官方文档和公开技术资料。

项目仓库：[github.com/dhebhxh/gui-agent](https://github.com/dhebhxh/gui-agent)。问题与建议欢迎通过 GitHub Issues 反馈。

## License

仓库目前未添加单独的 `LICENSE` 文件，默认保留所有权利。项目主要用于学习、研究和技术交流；如需用于其他场景，请先联系作者确认授权。
