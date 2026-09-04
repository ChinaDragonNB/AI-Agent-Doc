"""亲手感受 temperature、max_tokens、stop、seed 的效果。"""

import os

from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]


def ask(prompt: str, **params) -> tuple[str, str]:
    """发一次请求，返回 (内容, finish_reason)。"""
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        **params,
    )
    return resp.choices[0].message.content, resp.choices[0].finish_reason


# ---- 实验 1：temperature 的随机性 ----
print("=" * 60)
print("实验 1：同一问题问 3 次，对比低温与高温")
print("=" * 60)

PROMPT = "给一家 AI 智能客服科技公司起个名字，只回名字，不要解释"

print("\ntemperature=0（3 次应几乎相同）：")
for i in range(3):
    text, _ = ask(PROMPT, temperature=0, max_tokens=30)
    print(f"  {i + 1}. {text.strip()}")

print("\ntemperature=1.3（3 次应明显不同）：")
for i in range(3):
    text, _ = ask(PROMPT, temperature=1.3, max_tokens=30)
    print(f"  {i + 1}. {text.strip()}")

# ---- 实验 2：max_tokens 截断 ----
print("\n" + "=" * 60)
print("实验 2：max_tokens 太小会截断，看 finish_reason")
print("=" * 60)

for mt in [10, 500]:
    text, reason = ask("详细解释什么是七天无理由退货", max_tokens=mt)
    print(f"\nmax_tokens={mt}: finish_reason={reason}")
    print(f"  输出: {text[:80]}{'...(被截断)' if reason == 'length' else ''}")
# finish_reason=length 表示被 max_tokens 砍断，不是模型说完了

# ---- 实验 3：stop 停止序列 ----
print("\n" + "=" * 60)
print("实验 3：stop 序列，生成到指定标记就停")
print("=" * 60)

text, reason = ask(
    "列出 3 条网店客服回复的要点，每条一行，最后写 END",
    max_tokens=300,
    stop=["END"],   # 遇到 END 立即停止，END 本身不会出现在输出里
)
print(f"输出（遇到 END 停止，reason={reason}）：\n{text}")

# ---- 实验 4：seed 可复现性 ----
print("\n" + "=" * 60)
print("实验 4：固定 seed 加低温，尽量可复现（部分服务支持）")
print("=" * 60)

try:
    for i in range(2):
        text, _ = ask("随便说一个数字", temperature=0, seed=42, max_tokens=20)
        print(f"  第 {i + 1} 次（seed=42）: {text.strip()}")
    print("  两次应尽量一致；只是尽量，硬件差异仍可能带来微小不同。")
except Exception as e:
    print(f"  当前服务可能不支持 seed 参数: {type(e).__name__}")

# 推理模型通常忽略 temperature、top_p，属正常现象。
# OpenAI 的推理模型要求用 max_completion_tokens 代替 max_tokens，多数兼容端点仍用 max_tokens。
