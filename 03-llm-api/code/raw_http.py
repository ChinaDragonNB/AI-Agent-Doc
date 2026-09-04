"""不用 SDK，直接用 HTTP 调用大模型，看清协议的本来面目。"""

import json
import os

import httpx   # 需要单独安装：pip install httpx

API_KEY = os.environ["LLM_API_KEY"]
BASE_URL = (os.getenv("LLM_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
MODEL = os.environ["LLM_MODEL"]

HEADERS = {
    "Authorization": f"Bearer {API_KEY}",   # 鉴权就是一个 Bearer 头
    "Content-Type": "application/json",
}

# ---- 1. 非流式：一个普通的 POST ----
print("=" * 50)
print("非流式：原始请求与响应")
print("=" * 50)

body = {
    "model": MODEL,
    "messages": [{"role": "user", "content": "用 5 个字回答：天空为什么是蓝色？"}],
}
print("-> POST", f"{BASE_URL}/chat/completions")
print("-> body:", json.dumps(body, ensure_ascii=False))

resp = httpx.post(f"{BASE_URL}/chat/completions", headers=HEADERS, json=body, timeout=60)
resp.raise_for_status()
data = resp.json()

print("\n<- 响应 JSON（截取关键字段）:")
print(json.dumps({
    "choices": [{"message": data["choices"][0]["message"],
                 "finish_reason": data["choices"][0]["finish_reason"]}],
    "usage": data["usage"],
}, ensure_ascii=False, indent=2))

# ---- 2. 流式：逐行解析 SSE ----
print("\n" + "=" * 50)
print("流式：SSE 原始报文（前几行）与解析结果")
print("=" * 50)

body["stream"] = True
shown_raw = 0
answer = []

with httpx.stream("POST", f"{BASE_URL}/chat/completions",
                  headers=HEADERS, json=body, timeout=60) as r:
    for line in r.iter_lines():
        if not line.startswith("data: "):
            continue
        payload = line[len("data: "):]

        if shown_raw < 3:   # 展示前 3 条原始报文
            print(f"原始报文: {line[:110]}")
            shown_raw += 1

        if payload == "[DONE]":   # 流结束标记
            break
        obj = json.loads(payload)
        if "error" in obj:   # 流中途出错：HTTP 200 已经发出，错误只能以 data 块形式出现
            print(f"\n流中途出错: {obj['error']}")
            break
        choices = obj["choices"]
        if not choices:   # 可能是末尾的 usage 统计块
            continue
        delta = choices[0]["delta"]
        if delta.get("content"):
            answer.append(delta["content"])

print(f"\n拼接后的完整回答: {''.join(answer)}")

# SDK 里的 for chunk in stream，做的就是这里的逐行解析。
