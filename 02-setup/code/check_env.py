"""连通性自检：确认三个环境变量配置正确，模型能回话。"""
import os
from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]

print(f"base_url = {client.base_url}")
print(f"model    = {MODEL}")

response = client.chat.completions.create(
    model=MODEL,
    messages=[{"role": "user", "content": "回复两个字：成功"}],
)
print(f"回复     = {response.choices[0].message.content}")
