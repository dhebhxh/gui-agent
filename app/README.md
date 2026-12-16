被截图和操作的电脑：
进到app目录
uvicorn target_server:app --host 0.0.0.0 --port 8001
ssh -CNg -R 8001:127.0.0.1:8001 -p 43700 root@connect.westd.seetacloud.com

跑agent循环和推理的电脑：
基模：
vllm serve /root/autodl-tmp/Qwen2.5-VL-7B-Instruct-clean \
    --served-model-name Qwen2.5-VL-7B-Instruct \
    --trust-remote-code \
    --host 0.0.0.0 \
    --port 8000 \
    --dtype bfloat16 \
    --gpu-memory-utilization 0.90 \
    --max-model-len 8192 \
    --max-num-seqs 2
微调（基模+适配器）：
vllm serve /root/autodl-tmp/Qwen2.5-VL-7B-Instruct-clean \
    --host 0.0.0.0 \
    --port 8000 \
    --trust-remote-code \
    --enable-lora \
    --lora-modules mind2web=/root/autodl-tmp/mind2web_qwen25vl_sft-clean \
    --max-lora-rank 16 \
    --max-model-len 8192 \
    --gpu-memory-utilization 0.9

技能库（Skill）：
- 技能文件在仓库根目录 `skills/`，写法见 `skills/README.md`；
- 校验：`cd app && python skill_registry.py --validate`；
- 模拟检索：`python skill_registry.py --match "结束 WPS Office 进程" --window "任务管理器"`；
- 默认启用技能注入；设置 `SKILLS_ENABLED=0` 可关闭，用于 A/B 基线；
- 屏幕元素列表默认不加入 Planner 提示词；设置 `ELEMENTS_IN_PROMPT_ENABLED=1` 可开启，用于 A/B 对比；
- 新增/修改技能后下一步自动生效，无需重启 Agent；
- 目标机需要运行包含 `GET /window` 的最新 `target_server.py`；如果该端点不可用，Agent 会降级为只按目标和屏幕描述检索，不影响主流程。