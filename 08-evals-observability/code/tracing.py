"""极简追踪器：给带工具的 Agent 循环植入 trace。

一次任务一个 trace_id，每个 span 一行 JSON，落盘到当前目录的 traces.jsonl。
生产中换成 Langfuse、Phoenix 等平台即可，概念完全一样。
"""

import json
import os
import time
import uuid
from pathlib import Path

from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]

TRACE_FILE = Path("traces.jsonl")


class Tracer:
    """一个 trace 对应一次任务；span() 记录任务里的一个步骤。"""

    def __init__(self, task: str):
        self.trace_id = uuid.uuid4().hex[:16]
        self.root_span_id = uuid.uuid4().hex[:8]
        self.span("task", "task", span_id=self.root_span_id, input=task)

    def span(self, name: str, kind: str, span_id: str | None = None, **attrs) -> str:
        span_id = span_id or uuid.uuid4().hex[:8]
        is_root = span_id == self.root_span_id
        record = {
            "trace_id": self.trace_id,
            "span_id": span_id,
            "parent_span_id": None if is_root else self.root_span_id,   # 根 span 没有父节点
            "name": name,
            "type": kind,                       # llm / tool / task
            "ts": time.strftime("%H:%M:%S"),
            **attrs,
        }
        with open(TRACE_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        shown = {k: v for k, v in attrs.items() if k in ("latency_ms", "gen_ai.usage.input_tokens",
                                                          "gen_ai.usage.output_tokens", "args", "result_preview")}
        print(f"  [trace] {kind:<4} {name} {shown}")
        return span_id


TOOLS = [{
    "type": "function",
    "function": {
        "name": "search_policy",
        "description": "按关键词查询退换货政策。",
        "parameters": {
            "type": "object",
            "properties": {"keyword": {"type": "string", "description": "查询关键词"}},
            "required": ["keyword"],
        },
    },
}]


def search_policy(keyword: str) -> str:
    return f"关于「{keyword}」：非质量问题签收后 7 天内可无理由退货，来回运费由买家承担。"


def run_agent_traced(task: str) -> str:
    tracer = Tracer(task)
    messages = [
        {"role": "system", "content": "你是电商客服助手，善用工具。"},
        {"role": "user", "content": task},
    ]

    for round_no in range(1, 11):
        t0 = time.time()
        response = client.chat.completions.create(model=MODEL, tools=TOOLS, messages=messages)
        msg = response.choices[0].message

        # 每次模型调用一个 span：耗时与 token 是排查成本和延迟的依据。
        # 属性名沿用 OpenTelemetry 生成式 AI 语义约定。
        tracer.span(
            f"chat {MODEL}", "llm",
            round=round_no,
            latency_ms=int((time.time() - t0) * 1000),
            **{
                "gen_ai.request.model": MODEL,
                "gen_ai.usage.input_tokens": response.usage.prompt_tokens,
                "gen_ai.usage.output_tokens": response.usage.completion_tokens,
            },
        )

        if not msg.tool_calls:
            tracer.span("task_end", "task", output=(msg.content or "")[:80])
            return msg.content or ""

        messages.append(msg)
        for call in msg.tool_calls:
            args = json.loads(call.function.arguments)
            t0 = time.time()
            result = search_policy(**args)
            # 每次工具调用一个 span：入参与出参摘要是排查脏数据的依据。
            tracer.span(
                call.function.name, "tool",
                args=args,
                latency_ms=int((time.time() - t0) * 1000),
                result_preview=result[:60],
            )
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result})

    return "已达到最大轮数，任务未完成。"


if __name__ == "__main__":
    answer = run_agent_traced("买的鞋子小了能换吗，运费谁出？")
    print("\n最终回答：", answer)
    print(f"\n完整 trace 已写入 {TRACE_FILE.resolve()}")
    print("查看：python -m json.tool --json-lines traces.jsonl")
