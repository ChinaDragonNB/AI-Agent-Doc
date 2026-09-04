"""上下文管理：实测历史膨胀，实现滑动窗口与摘要压缩两种策略。

两种策略都以「轮」为单位截断：一轮从一条 user 消息开始，到下一条 user 消息之前结束，
中间的 assistant(tool_calls) 和它的 tool 结果永远同去同留，不会被拆开。
"""

import os

from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]


def rough_tokens(messages: list[dict]) -> int:
    """粗略估算消息列表的 token 数，演示用；精确值以响应里的 usage 为准。"""
    return sum(len(str(m.get("content", ""))) for m in messages) // 2


def split_turns(convo: list[dict]) -> list[list[dict]]:
    """把非 system 消息按「轮」切开：每条 user 消息开启新的一轮。"""
    turns: list[list[dict]] = []
    current: list[dict] = []
    for m in convo:
        if m["role"] == "user" and current:
            turns.append(current)
            current = []
        current.append(m)
    if current:
        turns.append(current)
    return turns


# ---------- 策略一：滑动窗口 ----------
def sliding_window(history: list[dict], keep_turns: int = 3) -> list[dict]:
    """只保留最近 keep_turns 轮，system 消息单独保留在最前。

    简单、开销恒定；代价是丢弃早期信息，可能丢掉任务目标。
    按轮而不是按条截断，是为了不把 assistant(tool_calls) 和它的 tool 结果切开。
    """
    system = [m for m in history if m["role"] == "system"]
    convo = [m for m in history if m["role"] != "system"]
    recent = split_turns(convo)[-keep_turns:]
    return system + [m for turn in recent for m in turn]


# ---------- 策略二：摘要压缩 ----------
def summarize_history(history: list[dict], keep_turns: int = 2) -> list[dict]:
    """把较早的轮次压成一段摘要，只保留最近 keep_turns 轮原文。

    保留早期关键信息；代价是多一次模型调用，摘要可能丢细节。
    """
    system = [m for m in history if m["role"] == "system"]
    convo = [m for m in history if m["role"] != "system"]
    turns = split_turns(convo)

    if len(turns) <= keep_turns:
        return history

    to_compress = [m for turn in turns[:-keep_turns] for m in turn]
    recent = [m for turn in turns[-keep_turns:] for m in turn]

    text = "\n".join(f"{m['role']}: {m.get('content', '')}" for m in to_compress)
    summary = client.chat.completions.create(
        model=MODEL,
        max_tokens=500,
        messages=[{
            "role": "user",
            "content": f"用要点形式压缩以下对话历史，保留关键事实、决定、待办，丢弃寒暄：\n\n{text}",
        }],
    ).choices[0].message.content

    return system + [
        {"role": "user", "content": f"[早期对话摘要]\n{summary}"}
    ] + recent


# ---------- 演示：观察 token 膨胀 ----------
if __name__ == "__main__":
    history = [{"role": "system", "content": "你是助手。"}]
    topics = ["介绍 Python", "什么是装饰器", "举个例子", "解释闭包",
              "async 怎么用", "GIL 是什么", "再深入讲讲 GIL"]

    print(f"{'轮次':<6}{'原始历史 token':<16}{'滑窗后':<12}{'摘要后':<12}")
    print("-" * 46)
    for i, topic in enumerate(topics, 1):
        history.append({"role": "user", "content": topic})
        # 模拟模型回复；真实场景是 API 返回，这里省掉调用，填占位文本
        history.append({"role": "assistant", "content": f"关于「{topic}」的详细解答……" * 20})

        raw = rough_tokens(history)
        win = rough_tokens(sliding_window(history))
        # 摘要策略会真的调一次模型，只在最后一轮演示
        summ = rough_tokens(summarize_history(history)) if i == len(topics) else "-"
        print(f"{i:<6}{raw:<16}{win:<12}{str(summ):<12}")

    print("\n观察：")
    print("原始历史随轮次线性膨胀，成本和延迟都在涨。")
    print("滑动窗口把 token 压到常数级，但可能丢早期信息。")
    print("摘要压缩兼顾成本和记忆，代价是多一次模型调用。")
    print("生产建议：设一个 token 阈值，超过再触发摘要压缩，而不是每轮都压。")
