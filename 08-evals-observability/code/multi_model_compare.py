"""多模型对比：同一问题在两个模型上跑，比较回答、延迟与 token。

读两组环境变量 LLM_A_* 和 LLM_B_*，缺省时回落到 LLM_*。
例如 A 配 DeepSeek，B 配 OpenRouter 上的 Claude，即可跨厂商对比。
"""

import os
import time

from openai import OpenAI


def make_client(prefix: str) -> tuple[OpenAI, str]:
    """按前缀读一组环境变量，缺省回落到 LLM_*。"""
    api_key = os.getenv(f"{prefix}_API_KEY") or os.environ["LLM_API_KEY"]
    base_url = os.getenv(f"{prefix}_BASE_URL") or os.getenv("LLM_BASE_URL") or None
    model = os.getenv(f"{prefix}_MODEL") or os.environ["LLM_MODEL"]
    return OpenAI(api_key=api_key, base_url=base_url), model


CANDIDATES = [make_client("LLM_A"), make_client("LLM_B")]

QUESTION = (
    "用 3 句话向新入职的客服解释：什么是'七天无理由退货'，以及它的适用条件。"
)

for client, model in CANDIDATES:
    print(f"\n{'=' * 60}\n模型：{model}  端点：{client.base_url}\n{'=' * 60}")
    try:
        t0 = time.time()
        response = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": QUESTION}],
        )
        latency = time.time() - t0
        print(response.choices[0].message.content)
        print(f"\n[耗时 {latency:.1f}s | tokens: in={response.usage.prompt_tokens}, "
              f"out={response.usage.completion_tokens}]")
    except Exception as e:
        print(f"（跳过：{type(e).__name__}，请检查这组环境变量）\n{e}")

# 把 eval_harness.py 的用例集套进这个循环，同一评估集跑 N 个模型，
# 对比准确率、成本、延迟，就是一个模型选型基准测试。
