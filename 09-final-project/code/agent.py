"""Agent 层：system prompt + Agent 循环 + 审计日志。

run_agent(history, session_id) 接收完整历史（不含 system），返回 (最终回答, 工具调用记录)。
会话历史由 app.py 管理，本模块不保存任何状态，便于单独测试。
每处理一个请求，在 audit.jsonl 追加一行审计记录。
"""

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from openai import OpenAI

import rag
from tools import TOOL_IMPL, TOOL_SCHEMAS

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
    timeout=30,        # 单次模型调用最多等 30 秒
    max_retries=2,     # SDK 对限流、连接错误、5xx 自动重试两次（指数退避）
)
MODEL = os.environ["LLM_MODEL"]

SYSTEM_PROMPT = """你是某网店的「智能客服助手」，为购物顾客提供售前售后帮助。

## 能力
1. 回答退换货政策、发货与物流等问题（必须先调用 search_faq，基于检索结果回答）
2. 查询订单状态（get_order_status）
3. 判断订单能否退货（check_return_eligibility）

## 规则
- 政策类回答必须注明来源（文档名 + 章节）；知识库没有的内容，直说没有，不要编造
- 判断能否退货以 check_return_eligibility 的结果为准，不要自行计算天数
- 用中文回答，礼貌、专业、简洁、可执行
- 拿不准，或涉及退款金额、赔付等敏感处理时，引导顾客联系人工客服

## 边界
与本店购物无关的问题（闲聊、股市、天气等），礼貌说明你只处理本店购物相关事务。"""

MAX_ITERATIONS = 10
AUDIT_PATH = Path(__file__).parent / "audit.jsonl"


def _audit(record: dict) -> None:
    """审计日志：每个请求追加一行 JSON。演示写本地文件，生产环境换成集中式日志或数据库。"""
    with AUDIT_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def run_agent(history: list[dict], session_id: str | None = None) -> tuple[str, list[dict]]:
    """执行 Agent 循环。

    history 是顾客与助手的历史消息（不含 system）；session_id 只用于审计。
    返回 (最终回答, 本次的工具调用记录)，后者既给前端展示，也进审计日志。
    """
    messages = [{"role": "system", "content": SYSTEM_PROMPT}, *history]
    tool_log: list[dict] = []
    usage = {"prompt_tokens": 0, "completion_tokens": 0}
    t_start = time.time()
    answer = "问题较复杂，已达到最大处理轮数。请拆分问题后重试，或联系人工客服。"

    for _ in range(MAX_ITERATIONS):
        response = client.chat.completions.create(
            model=MODEL,
            tools=TOOL_SCHEMAS,
            messages=messages,
        )
        if response.usage:
            usage["prompt_tokens"] += response.usage.prompt_tokens
            usage["completion_tokens"] += response.usage.completion_tokens
        msg = response.choices[0].message

        if not msg.tool_calls:
            answer = msg.content or "（无回复）"
            break

        messages.append(msg)
        for call in msg.tool_calls:
            args = json.loads(call.function.arguments)
            t0 = time.time()
            try:
                result = TOOL_IMPL[call.function.name](**args)
            except Exception as e:
                result = f"工具执行出错：{e}"

            tool_log.append({
                "tool": call.function.name,
                "args": args,
                "latency_ms": int((time.time() - t0) * 1000),
                "result_preview": result[:120],
            })
            print(f"[agent] {call.function.name}({call.function.arguments}) "
                  f"{tool_log[-1]['latency_ms']}ms")

            messages.append({
                "role": "tool", "tool_call_id": call.id, "content": result,
            })

    _audit({
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "session_id": session_id,
        "model": MODEL,
        "kb_version": rag.kb_version(),
        "latency_ms": int((time.time() - t_start) * 1000),
        **usage,
        "tool_calls": tool_log,
        "answer_preview": answer[:120],
    })
    return answer, tool_log


if __name__ == "__main__":
    answer, log = run_agent([
        {"role": "user", "content": "订单 ORD-3390 的耳机买了 20 天了，还能退吗？依据是什么？"}
    ], session_id="cli-test")
    print("\n" + answer)
