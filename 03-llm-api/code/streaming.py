"""流式输出：边生成边打印，读 finish_reason 与 usage，并在应用层设总时长兜底。"""

import os
import time

from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]

DEADLINE = 60.0   # 整个流最多允许的秒数。SDK 的读超时只管两块数据的间隔，管不了总时长

print("模型回答（文字会逐渐出现）：\n")

stream = client.chat.completions.create(
    model=MODEL,
    stream=True,
    stream_options={"include_usage": True},   # 让流末尾带上 usage，多数服务支持
    messages=[
        {"role": "user", "content": "写一个 200 字的小故事，主题：一个 AI 第一次学会说「我不知道」"}
    ],
)

usage = None
finish_reason = None
truncated = False
start = time.monotonic()

for chunk in stream:
    if time.monotonic() - start > DEADLINE:   # 总时长兜底
        truncated = True
        stream.close()                        # 主动断开，服务端随即停止生成
        break
    # 统计块的 choices 为空，DeepSeek 则在每块都带 usage 键，这里两种都能处理
    if chunk.choices:
        delta = chunk.choices[0].delta
        if delta.content:
            print(delta.content, end="", flush=True)
        if chunk.choices[0].finish_reason:    # 只在最后一块有内容的 chunk 之后出现一次
            finish_reason = chunk.choices[0].finish_reason
    if chunk.usage:
        usage = chunk.usage

print("\n\n---- 统计 ----")
if truncated:
    print(f"超过 {DEADLINE} 秒，输出已截断，不是完整回答")
else:
    print(f"停止原因: {finish_reason}")   # 没有 finish_reason 说明流被异常中断
if usage:
    print(f"输入 token: {usage.prompt_tokens}")
    print(f"输出 token: {usage.completion_tokens}")
else:
    print("当前服务的流式模式不返回 usage，可用非流式调用验证。")
