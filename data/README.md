# 数据清洗与微调

本文档按“准备数据 → 清洗数据 → 查看样本 → 训练与报告”的流程说明整个数据链路。
除特别说明外，`data/` 下的脚本都在 `data/` 目录执行（脚本会自动把项目根目录加入
`sys.path`）；安装依赖和下载模型、原始数据的命令按注释在仓库根目录执行。

## 目录说明

| 文件/目录 | 作用 |
| --- | --- |
| [config.py](config.py) | 原始数据、清洗输出、模型与训练报告的路径配置 |
| [common.py](common.py) | 新版 SFT 样本结构、提示词拼装、图片缩放与动作坐标换算 |
| [clean_mind2web.py](clean_mind2web.py) | 按分片序号清洗 Mind2Web Parquet，输出 `part_<分片号>` |
| [clean_screenagent.py](clean_screenagent.py) | 清洗 ScreenAgent 本地 Session，输出 `part_screenagent` |
| [clean_webarena.py](clean_webarena.py) | 清洗 WebArena Parquet（无截图，使用占位图），输出 `part_webarena` |
| [clean_and_train.sh](clean_and_train.sh) | 串行清洗 Mind2Web 的 27 个分片、ScreenAgent、WebArena，然后训练 |
| [view_utils.py](view_utils.py) | 查看样本的公共逻辑：定位分片、加载数据集、打印样本、保存预览图 |
| [view_sample_mind2web.py](view_sample_mind2web.py)、[view_sample_screenagent.py](view_sample_screenagent.py)、[view_sample_webarena.py](view_sample_webarena.py) | 分别查看三个数据集清洗后的 SFT 样本 |
| [train.py](train.py) | QLoRA SFT 训练 |
| [read_trainer_state.py](read_trainer_state.py) | 导出 loss 曲线和训练摘要 |
| [__init__.py](__init__.py) | 使 `data` 可作为 Python 包被导入（`from data.xxx import ...`） |
| `report/` | 默认训练报告目录，存放 `loss_curve.csv` 和 `loss_curve.png` |

## 流程概览

1. **准备**：安装依赖，下载基座模型和三个原始数据集，并按 `config.py` 的配置放置。
2. **清洗**：运行 `clean_*.py` 或 `clean_and_train.sh`，生成统一格式的 `part_*` 数据集。
3. **查看**：用 `view_sample_*.py` 抽查清洗后的样本。
4. **训练与报告**：运行 `train.py` 训练，再用 `read_trainer_state.py` 导出 loss 曲线和摘要。训练产物是 LoRA 适配器，推理时从基座模型切换到微调模型的方式见根目录 [README.md](../README.md) 第八章 8.2。

## 一、准备数据集与模型

### 1.1 路径配置

原始数据、清洗输出、模型与训练报告的位置都集中在 [config.py](config.py)，默认沿用
AutoDL 数据盘布局：

```text
/root/autodl-tmp/
├── mind2web_raw/data/train-*.parquet
├── mind2web_sft/part_*
├── screenagent_raw/train/
├── screenagent_sft/part_screenagent
├── webarena_raw/*.parquet
├── webarena_sft/part_webarena
├── Qwen2.5-VL-7B-Instruct/
└── qwen25vl_sft/
```

输出目录（`mind2web_sft`、`screenagent_sft`、`webarena_sft`、`qwen25vl_sft`）和
`report/` 无需预先创建。更换位置时可直接修改 `config.py`，也可以用环境变量覆盖：

| 环境变量 | 含义 |
| --- | --- |
| `GUI_AGENT_DATA_ROOT` | 数据盘根目录 |
| `MIND2WEB_RAW_DIR` / `MIND2WEB_OUT_DIR` | Mind2Web 输入/输出 |
| `SCREENAGENT_RAW_DIR` / `SCREENAGENT_OUT_DIR` | ScreenAgent 输入/输出 |
| `SCREENAGENT_SPLIT` | ScreenAgent 使用的 split，默认 `train` |
| `WEBARENA_RAW_DIR` / `WEBARENA_OUT_DIR` | WebArena 输入/输出 |
| `MODEL_PATH` / `TRAIN_OUTPUT_DIR` | 训练基座模型/LoRA 输出 |
| `REPORT_DIR` | loss 报告目录，默认 `data/report` |

### 1.2 安装依赖

数据清洗和训练复用根目录 `gui_agent` 环境，依赖清单为 [gui-agent-requirements.txt](../gui-agent-requirements.txt)，创建方式见根目录 [README.md](../README.md) 的 5.2 节。清单已包含 `peft`、`trl`、`accelerate`、`bitsandbytes`、`qwen-vl-utils`、`matplotlib` 等依赖，无需单独安装；后续命令均在该环境中执行：

```bash
conda activate gui_agent
```

### 1.3 下载原始数据与模型权重

仓库**不包含**原始数据集和原始模型权重，复现本项目时需要自行下载。下载后请按
`config.py` 的默认布局放置，或通过环境变量覆盖，保证实际路径与配置一致。

| 内容 | 下载来源 | 配置项 | 默认位置/结构 |
| --- | --- | --- | --- |
| 基座模型 | Hugging Face `Qwen/Qwen2.5-VL-7B-Instruct` | `MODEL_PATH` | `/root/autodl-tmp/Qwen2.5-VL-7B-Instruct/` |
| Mind2Web 原始数据 | Hugging Face `osunlp/Multimodal-Mind2Web` 的训练集（`train` split）Parquet 分片 | `MIND2WEB_RAW_DIR` | `/root/autodl-tmp/mind2web_raw/data/train-*.parquet` |
| ScreenAgent 原始数据 | [niuzaisheng/ScreenAgent](https://github.com/niuzaisheng/ScreenAgent) 仓库的 `data/ScreenAgent/` | `SCREENAGENT_RAW_DIR`、`SCREENAGENT_SPLIT` | `/root/autodl-tmp/screenagent_raw/train/<session>/...` |
| WebArena-Verified 原始数据 | Hugging Face `AmineHA/WebArena-Verified` 的 `full` split Parquet | `WEBARENA_RAW_DIR` | `/root/autodl-tmp/webarena_raw/*.parquet` |

> WebArena-Verified 在下文和清洗脚本中也简称 WebArena。

目录要求：

- **基座模型**：需要完整的 Qwen2.5-VL-7B-Instruct 权重、配置与 processor 文件。
  可用以下命令下载，目标目录与 `MODEL_PATH` 的默认值一致：

  ```bash
  huggingface-cli download Qwen/Qwen2.5-VL-7B-Instruct \
      --local-dir /root/autodl-tmp/Qwen2.5-VL-7B-Instruct
  ```

- **Mind2Web**：Parquet 分片文件名需匹配 `train-*.parquet`。清洗脚本按文件名排序后用
  `--index` 选择分片，`clean_and_train.sh` 共处理 27 个分片；每条记录需包含
  `screenshot`、`operation`、`pos_candidates`、`annotation_id`、`confirmed_task` 字段。

- **ScreenAgent**：把官方仓库 `data/ScreenAgent/` 下的 split 目录放到
  `SCREENAGENT_RAW_DIR` 下；默认使用 `train`，因此最终结构为
  `/root/autodl-tmp/screenagent_raw/train/<session>/`，每个 session 内包含 JSON 标注和
  `images/`：

  ```bash
  git clone https://github.com/niuzaisheng/ScreenAgent.git
  mkdir -p /root/autodl-tmp/screenagent_raw
  cp -r ScreenAgent/data/ScreenAgent/train /root/autodl-tmp/screenagent_raw/
  ```

- **WebArena-Verified**：把 `full` split 保存为 Parquet 文件放入 `WEBARENA_RAW_DIR`
  即可；原始数据没有截图，清洗时会生成占位图。

如果下载到了其他位置，请设置对应环境变量（见 1.1）或修改 `config.py`，不要只移动文件而
忘记更新配置。可在 `data/` 目录下执行以下命令确认配置解析结果：

```bash
python -c "import config as c; print(c.MODEL_PATH, c.MIND2WEB_RAW_DIR, c.SCREENAGENT_RAW_DIR, c.WEBARENA_RAW_DIR)"
```

## 二、清洗数据

### 2.1 清洗命令

```bash
# Mind2Web，按分片序号处理（train-*.parquet 排序后的序号，共 27 个分片）
python clean_mind2web.py --index 0

# ScreenAgent（split 由 SCREENAGENT_SPLIT 控制，默认 train）
python clean_screenagent.py

# WebArena
python clean_webarena.py

# 全部串行清洗并训练
bash clean_and_train.sh
```

### 2.2 输出格式与统计

每个数据集输出到各自 `*_OUT_DIR` 下的 `part_*` 目录：Mind2Web 为
`part_<分片号>`（如 `part_00000`），ScreenAgent 为 `part_screenagent`，
WebArena 为 `part_webarena`。格式统一为：

```python
{
    "prompt": [...],       # system + user 消息，含 image 占位块
    "completion": [...],   # assistant 消息，内容为 JSON 字符串
    "images": [PIL.Image],
    "goal_id": "...",
    "source": "...",
}
```

对应的 `<part>_stats.json`（如 `part_00000_stats.json`）记录清洗统计。
重复执行时，已存在的 `part_*` 目录会直接跳过。

### 2.3 提示词、标签与图片缩放

旧版 `sft_prompts.py` 已移除。三个清洗脚本统一从 [app/prompts.py](../app/prompts.py) 读取：

- 系统提示词：`PLANNER_SYSTEM_PROMPT`
- 首步用户提示词：`INITIAL_PLANNER_USER_TEMPLATE`
- 可用动作列表：`AVAILABLE_ACTIONS_PROMPT`

completion 对齐 [app/schema.py](../app/schema.py) 的 `PlannerOutputSchema`：

```json
{
  "reasoning": "",
  "action": {"type": "left_single_click", "x": 100, "y": 200},
  "expected_screen_state": ""
}
```

动作类型与 `ActionType` 保持一致（如 `left_single_click`、`type_text`、`hot_key`）。
原始数据集没有 `reasoning` 和 `expected_screen_state` 标注，因此这两个字段暂时留空；
如有后续标注，可在 `build_sft_sample` 调用处回填。

图片按 Qwen 的 `smart_resize` 规则缩放，动作坐标会同步换算到缩放后的图片坐标系。
推理端使用微调模型时，也应让 [app/config.py](../app/config.py) 的 `resampling_algorithm`
走同一套 `smart_resize` 链路（如设为 `bicubic`），具体见根目录 [README.md](../README.md)
第八章 8.2。

### 2.4 查看清洗后的样本

```bash
python view_sample_mind2web.py --index 0    # 默认输出 preview_mind2web.png
python view_sample_screenagent.py --index 0  # 默认输出 preview_screenagent.png
python view_sample_webarena.py --index 0     # 默认输出 preview_webarena.png
```

脚本会打印 prompt/completion，并把第一张图片保存为当前目录下的
`preview_<数据集>.png`。也可以用 `--dataset` 指定 `part_*` 目录，
用 `--preview` 指定图片输出路径。清洗完成后建议先查看样本，确认提示词、动作和坐标正确，
再开始训练。

## 三、训练与报告

```bash
python train.py
python read_trainer_state.py
python read_trainer_state.py --path /path/to/trainer_state.json
python read_trainer_state.py --out_dir /path/to/report --smooth 20
```

`train.py` 会合并配置中三个 `*_OUT_DIR` 下的全部 `part_*` 数据集。
`read_trainer_state.py` 默认在 `TRAIN_OUTPUT_DIR` 中查找最近的 `trainer_state.json`，
并把 `loss_curve.csv` 和 `loss_curve.png` 写到 `REPORT_DIR`（默认 `data/report`）。
可用 `--path` 指定状态文件、`--out_dir` 指定输出目录、`--smooth` 调整 loss 滑动平均窗口
（默认 10）。

### 3.1 训练产物与推理模型切换

`train.py` 的最终产物保存在 `TRAIN_OUTPUT_DIR`（默认 `/root/autodl-tmp/qwen25vl_sft`），
其中核心文件是 LoRA 适配器 `adapter_model.safetensors` 和 `adapter_config.json`，不是可
直接用 `vllm serve` 加载的完整基座权重。训练完成后，将推理模型从基座模型替换为微调模型的
具体命令（先合并适配器再用 vLLM 启动，或由 vLLM 以 LoRA 方式加载，以及修改
`app/config.py` 中 `model_name` 的步骤）见根目录 [README.md](../README.md) 第八章 8.2。

## 四、已知限制

- WebArena 原始数据没有截图，当前用黑底白字占位图构造样本，且 `eval` 等字段未写入训练样本。
- ScreenAgent 只转换能映射到动作 Schema 的鼠标/键盘事件；计划、评估等纯文本事件会被跳过。
- 所有样本都使用首步提示词模板，不包含历史轨迹和技能注入。
