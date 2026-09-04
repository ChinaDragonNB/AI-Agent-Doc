"""用 usage 字段测 token 数，并估算成本。"""

import os

from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]

# 单价示例，单位：美元 / 每百万 token。请按你实际使用的模型改，以官网价目页为准。
PRICE_INPUT = 1.0
PRICE_OUTPUT = 4.0
USD_TO_CNY = 7.2   # 汇率按 7.2 估算，以实时为准

text_cn = "人工智能代理是能够自主感知环境、做出决策并执行动作的软件系统。" * 10
text_en = "An AI agent is a software system that can autonomously perceive its environment. " * 10


def measure(text: str) -> int:
    """发一次请求，读 usage.prompt_tokens。max_tokens=1 让输出几乎为零。"""
    resp = client.chat.completions.create(
        model=MODEL,
        max_tokens=1,
        messages=[{"role": "user", "content": text}],
    )
    return resp.usage.prompt_tokens


cn = measure(text_cn)
en = measure(text_en)
print(f"中文: {len(text_cn)} 字   -> {cn} tokens（约 {len(text_cn) / cn:.2f} 字/token）")
print(f"英文: {len(text_en)} 字符 -> {en} tokens（约 {len(text_en) / en:.2f} 字符/token）")

# 成本预估：假设一次问答输入两千 token、输出八百 token
input_tokens, output_tokens = 2000, 800
cost = input_tokens / 1e6 * PRICE_INPUT + output_tokens / 1e6 * PRICE_OUTPUT
print(f"\n单次问答成本预估: ${cost:.5f}（约 {cost * USD_TO_CNY:.4f} 元）")
print(f"日活 1000 人、人均 10 次对话的月成本: ${cost * 1000 * 10 * 30:,.0f}")

# 降本的三个常规手段：
# 1. prompt 缓存：稳定内容放前面，命中部分按大约一成计费
# 2. 模型分级：简单任务用轻量档模型
# 3. 控制历史长度：滑动窗口或摘要压缩
