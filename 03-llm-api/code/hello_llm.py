"""最小可用的大模型调用，以及如何读懂响应。"""

import os

from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]

response = client.chat.completions.create(
    model=MODEL,
    messages=[
        {"role": "system", "content": "你是一个耐心的编程老师，回答简洁，善用类比。"},
        {"role": "user", "content": "用一个生活中的类比解释什么是 API"},
    ],
)

choice = response.choices[0]
print(choice.message.content)

print("\n---- 元信息 ----")
print(f"模型      : {response.model}")
print(f"停止原因  : {choice.finish_reason}")   # stop 表示说完；length 表示被 max_tokens 截断
print(f"输入 token: {response.usage.prompt_tokens}")
print(f"输出 token: {response.usage.completion_tokens}")

# 试一试：加上 max_tokens=30 再跑一次，观察 finish_reason 的变化。
