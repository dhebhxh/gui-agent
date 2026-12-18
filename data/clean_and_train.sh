#!/bin/bash
set -e

cd "$(dirname "$0")"

# 激活环境
# source /root/miniconda3/bin/activate gui_agent

# 1. 清洗 Mind2Web 的 27 个分片
for i in {0..26}; do
    echo "===== 正在处理 Mind2Web 分片 $i ====="
    python clean_mind2web.py --index $i
done

# 2. 清洗 ScreenAgent 和 WebArena
echo "===== 正在处理 ScreenAgent ====="
python clean_screenagent.py

echo "===== 正在处理 WebArena ====="
python clean_webarena.py

# 3. 开始训练
echo "===== 数据生成完毕，开始训练 ====="
python train.py

# 4. 训练结束
echo "===== 训练完成 ====="
