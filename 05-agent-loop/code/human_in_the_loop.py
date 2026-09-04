"""人工确认：高危工具执行前先问人，拒绝作为结果回传给模型。

场景：客户反馈耳机到货无法开机，Agent 核实后可能发起退款。
"""

import json
import os
from datetime import date, timedelta

from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]

TODAY = date.today()

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_order",
            "description": "查询订单详情。只读操作，安全。",
            "parameters": {
                "type": "object",
                "properties": {"order_id": {"type": "string", "description": "订单号"}},
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "issue_refund",
            "description": "对订单发起退款，资金将退回买家。这是高危不可逆操作，"
                           "仅在核实确有退款理由时使用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "string", "description": "订单号"},
                    "amount": {"type": "number", "description": "退款金额，单位元"},
                    "reason": {"type": "string", "description": "退款理由"},
                },
                "required": ["order_id", "amount", "reason"],
            },
        },
    },
]

# 需要人工确认的危险工具清单
DANGEROUS_TOOLS = {"issue_refund"}


def get_order(order_id: str) -> str:
    return json.dumps({
        "order_id": order_id,
        "product": "蓝牙耳机",
        "amount_cny": 1299,
        "delivered_at": (TODAY - timedelta(days=20)).isoformat(),
        "status": "已签收",
        "note": "客户反馈到货后无法开机，属质量问题，要求全额退款",
    }, ensure_ascii=False)


def issue_refund(order_id: str, amount: float, reason: str) -> str:
    return f"订单 {order_id} 已发起退款 {amount} 元。理由：{reason}"


TOOL_IMPL = {"get_order": get_order, "issue_refund": issue_refund}


def execute_with_confirmation(name: str, args: dict) -> str:
    """危险工具先问人，普通工具直接执行。"""
    if name in DANGEROUS_TOOLS:
        print(f"\n[需要确认] Agent 请求执行高危操作：{name}")
        print(f"参数：{json.dumps(args, ensure_ascii=False, indent=2)}")
        answer = input("是否批准？(y/n): ").strip().lower()
        if answer != "y":
            # 拒绝不是报错：把结果告诉模型，它会调整策略
            return "操作被人工审核拒绝。请不要再次尝试，改为给出人工处理建议。"
    return TOOL_IMPL[name](**args)


def run_agent(task: str, max_iterations: int = 10) -> None:
    messages = [
        {"role": "system", "content": "你是网店客服 Agent。核实确有退款理由时可以发起退款，但要说明理由。"},
        {"role": "user", "content": task},
    ]
    for _ in range(max_iterations):
        msg = client.chat.completions.create(
            model=MODEL, tools=TOOLS, messages=messages
        ).choices[0].message

        if not msg.tool_calls:
            print("\n" + msg.content)
            return

        messages.append(msg)
        for call in msg.tool_calls:
            args = json.loads(call.function.arguments)
            print(f"  -> {call.function.name}({call.function.arguments})")
            messages.append({
                "role": "tool",
                "tool_call_id": call.id,
                "content": execute_with_confirmation(call.function.name, args),
            })
    print("达到最大迭代次数，任务未完成。")


if __name__ == "__main__":
    run_agent("客户小王的订单 ORD-3390（蓝牙耳机，1299 元）反馈到货无法开机，请核实并按需处理退款。")
