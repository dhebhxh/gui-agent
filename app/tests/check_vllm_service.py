"""vLLM 服务连通性检查（需要已启动的 vLLM 服务）。

手动运行：
    python app/tests/check_vllm_service.py

可用环境变量覆盖：
    VLLM_BASE_URL（默认 http://127.0.0.1:8000/v1）
    VLLM_MODEL_NAME（默认 Qwen2.5-VL-7B-Instruct）
"""

import os

from openai import OpenAI

BASE_URL = os.getenv("VLLM_BASE_URL", "http://127.0.0.1:8000/v1")
MODEL_NAME = os.getenv("VLLM_MODEL_NAME", "Qwen2.5-VL-7B-Instruct")


def main():
    client = OpenAI(base_url=BASE_URL, api_key="dummy")

    print("正在测试纯文本...")
    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[{"role": "user", "content": "你好"}],
        temperature=0.7,
        max_tokens=100,
    )
    print("文本回复:", response.choices[0].message.content)

    print("\n正在测试图片...")
    response_img = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "图片里有什么？"},
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": "https://qianwen-res.oss-cn-beijing.aliyuncs.com/Qwen-VL/assets/demo.jpeg"
                        },
                    },
                ],
            }
        ],
        temperature=0.7,
        max_tokens=200,
    )
    print("图片回复:", response_img.choices[0].message.content)


if __name__ == "__main__":
    main()
