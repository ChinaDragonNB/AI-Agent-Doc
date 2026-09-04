"""手写完整的 Agent 循环：一个能查订单、查物流、翻政策的电商客服助手。

给它一个售后请求，它会自主决定先查什么、再查什么，最后给出结论。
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

# ---------- 模拟数据：日期相对今天生成，保证示例长期有效 ----------
TODAY = date.today()
DELIVERED_AT = TODAY - timedelta(days=3)
SHIPPED_AT = TODAY - timedelta(days=5)

ORDERS = {
    "ORD-8817": {
        "order_id": "ORD-8817",
        "customer": "小王",
        "product": "星驰牌跑步鞋（42 码）",
        "amount_cny": 499,
        "ordered_at": (SHIPPED_AT - timedelta(days=1)).isoformat(),
        "delivered_at": DELIVERED_AT.isoformat(),
        "status": "已签收",
        "quality_issue": False,
    },
}

# ---------- 工具定义：OpenAI 协议格式 ----------
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_order",
            "description": "根据订单号查询订单详情，包括商品、金额、下单时间、签收时间和状态。"
                           "处理任何售后请求时应首先调用。",
            "parameters": {
                "type": "object",
                "properties": {"order_id": {"type": "string", "description": "订单号，如 ORD-8817"}},
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_shipping",
            "description": "根据订单号查询物流轨迹，包括发货、运输、签收等节点。",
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
            "name": "search_policy",
            "description": "按关键词查询退换货政策或常见问题，返回相关条款说明。",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "要查询的政策关键词"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_return_eligibility",
            "description": "根据订单号判断该订单当前能否退货，返回结论与原因。",
            "parameters": {
                "type": "object",
                "properties": {"order_id": {"type": "string", "description": "订单号"}},
                "required": ["order_id"],
            },
        },
    },
]


# ---------- 工具返回的统一结构：成功和失败长得一样，模型好识别 ----------
def ok(data) -> str:
    """成功：{"ok": true, "data": ...}"""
    return json.dumps({"ok": True, "data": data}, ensure_ascii=False)


def fail(error: str) -> str:
    """失败：{"ok": false, "error": "..."}"""
    return json.dumps({"ok": False, "error": error}, ensure_ascii=False)


# ---------- 工具实现：真正干活的是这些普通函数 ----------
def get_order(order_id: str) -> str:
    order = ORDERS.get(order_id)
    if order is None:
        return fail(f"未找到订单 {order_id}")
    return ok(order)


def get_shipping(order_id: str) -> str:
    if order_id not in ORDERS:
        return fail(f"未找到订单 {order_id}")
    return ok([
        {"time": f"{SHIPPED_AT.isoformat()} 18:20", "node": "商家已发货"},
        {"time": f"{(SHIPPED_AT + timedelta(days=1)).isoformat()} 09:05", "node": "运输中，到达本地分拣中心"},
        {"time": f"{DELIVERED_AT.isoformat()} 14:30", "node": "已签收，签收人：小王"},
    ])


def search_policy(query: str) -> str:
    return ok({
        "query": query,
        "policy": "商品签收之日起 7 天内可申请无理由退货，需保持商品、吊牌、包装完整。"
                  "存在质量问题的商品，签收之日起 15 天内可申请退换。"
                  "非质量问题退货的运费由买家承担。",
    })


def check_return_eligibility(order_id: str) -> str:
    order = ORDERS.get(order_id)
    if order is None:
        return fail(f"未找到订单 {order_id}")
    days = (TODAY - date.fromisoformat(order["delivered_at"])).days
    limit = 15 if order["quality_issue"] else 7
    kind = "质量问题退换" if order["quality_issue"] else "七天无理由退货"
    eligible = days <= limit
    return ok({
        "eligible": eligible,
        "days_since_delivery": days,
        "limit_days": limit,
        "rule": kind,
        "reason": f"签收至今 {days} 天，{kind}期限为 {limit} 天，{'未超期' if eligible else '已超期'}。",
    })


TOOL_IMPL = {
    "get_order": get_order,
    "get_shipping": get_shipping,
    "search_policy": search_policy,
    "check_return_eligibility": check_return_eligibility,
}

SYSTEM = (
    "你是电商网店的智能客服助手。收到客户的售后请求后，主动使用工具收集信息："
    "先查订单和物流，再查相关退换货政策，最后输出条理清晰的处理结论与给客户的答复。"
    "不要自己推算日期，日期相关的判断一律交给工具。"
)


def call_tool(name: str, raw_args: str) -> str:
    """执行一个工具调用。未知工具名和非法参数都以错误结果回传，不抛异常。"""
    fn = TOOL_IMPL.get(name)
    if fn is None:
        return fail(f"未知工具 {name}，可用工具有：{', '.join(TOOL_IMPL)}")
    try:
        args = json.loads(raw_args)               # arguments 是 JSON 字符串
    except json.JSONDecodeError as e:
        return fail(f"参数不是合法 JSON：{e}")
    return fn(**args)


# ---------- Agent 循环本体 ----------
def run_agent(task: str, max_iterations: int = 15, token_budget: int = 30_000) -> str:
    """调模型、执行工具、回传结果，循环直到模型不再请求工具。"""
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": task},
    ]
    total_tokens = 0                              # 保护三：Token 熔断的累计量
    last_calls: set[tuple[str, str]] = set()      # 保护二：上一轮的调用集合

    for i in range(1, max_iterations + 1):        # 保护一：轮数硬上限
        response = client.chat.completions.create(
            model=MODEL,
            tools=TOOLS,
            messages=messages,
        )
        msg = response.choices[0].message
        if response.usage:
            total_tokens += response.usage.total_tokens

        # 模型不再请求工具，说明任务完成
        if not msg.tool_calls:
            return msg.content

        # 保护三：模型还想继续，但累计 Token 已超预算，停下来
        if total_tokens > token_budget:
            return f"累计消耗 {total_tokens} Token，超过预算 {token_budget}，任务中止。"

        # 保护二：连续两轮请求完全相同的工具和参数，说明模型卡住了
        this_calls = {(c.function.name, c.function.arguments) for c in msg.tool_calls}
        if this_calls == last_calls:
            return "检测到模型连续两轮重复同样的工具调用，任务中止。"
        last_calls = this_calls

        # 不变量一：模型的 assistant 消息（含 tool_calls）原样进入历史
        messages.append(msg)

        # 不变量二、三：本轮每个 tool_call 都回一条结果，顺序紧跟其后
        for call in msg.tool_calls:
            print(f"  [第 {i} 轮] 调用 {call.function.name}({call.function.arguments})")
            messages.append({
                "role": "tool",
                "tool_call_id": call.id,
                "content": call_tool(call.function.name, call.function.arguments),
            })

    return "达到最大迭代次数，任务未完成。"


if __name__ == "__main__":
    print("任务：处理小王要退鞋的请求（订单 ORD-8817）\n")
    report = run_agent("客户小王想退掉订单 ORD-8817 的跑步鞋，请查清情况并给出能否退货的结论。")
    print("\n" + "=" * 60)
    print(report)
