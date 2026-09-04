"""工具层：工具 schema（Chat Completions 函数工具格式）与实现。

三个工具：
- search_faq                 检索退换货政策与物流说明（交给 rag.py）
- get_order_status           查询订单状态（模拟数据，生产环境换成订单系统接口）
- check_return_eligibility   判断订单能否退货（确定性规则，由代码而不是模型来算）
"""

import json
from datetime import date, timedelta

import rag

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "search_faq",
            "description": "检索店铺的退换货政策、发货与物流说明。回答任何政策、规则、流程类问题之前必须先调用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "检索问题，用完整的疑问句效果最好"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_order_status",
            "description": "查询订单的详细状态（商品、金额、下单时间、物流状态）。顾客询问订单进度、物流到哪了时调用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "string", "description": "订单号，例如 ORD-8817"},
                },
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_return_eligibility",
            "description": "根据确定性规则判断某笔订单当前能否退货（考虑签收天数与是否质量问题）。顾客询问能不能退、能不能换时调用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "string", "description": "订单号，例如 ORD-3390"},
                },
                "required": ["order_id"],
            },
        },
    },
]


def _days_ago(n: int) -> str:
    return (date.today() - timedelta(days=n)).isoformat()


# 模拟订单库。日期相对今天计算，所以无论哪天运行，判定结果都一样。
_ORDER_DB = {
    "ORD-8817": {
        "product": "星驰牌跑步鞋 42 码",
        "amount_cny": 499,
        "ordered_at": _days_ago(5),
        "shipping_status": "已签收",
        "delivered_date": _days_ago(3),
        "is_quality_issue": False,
    },
    "ORD-3390": {
        "product": "蓝牙耳机",
        "amount_cny": 1299,
        "ordered_at": _days_ago(22),
        "shipping_status": "已签收",
        "delivered_date": _days_ago(20),
        "is_quality_issue": False,
    },
}


def search_faq(query: str) -> str:
    return rag.retrieve(query)


def get_order_status(order_id: str) -> str:
    record = _ORDER_DB.get(order_id.strip().upper())
    if record is None:
        return json.dumps(
            {"order_id": order_id, "found": False, "note": "未查询到该订单，请核对订单号"},
            ensure_ascii=False,
        )
    return json.dumps(
        {
            "order_id": order_id,
            "found": True,
            "product": record["product"],
            "amount_cny": record["amount_cny"],
            "ordered_at": record["ordered_at"],
            "shipping_status": record["shipping_status"],
            "delivered_date": record["delivered_date"],
        },
        ensure_ascii=False,
    )


def check_return_eligibility(order_id: str) -> str:
    record = _ORDER_DB.get(order_id.strip().upper())
    if record is None:
        return json.dumps(
            {"order_id": order_id, "eligible": None, "note": "未查询到该订单，请核对订单号"},
            ensure_ascii=False,
        )

    # 规则与知识库文档一致：非质量问题签收 7 天内可无理由退货；
    # 质量问题签收 15 天内可退换；超过期限不可退。规则由代码执行，模型只负责解读。
    delivered = date.fromisoformat(record["delivered_date"])
    days_since = (date.today() - delivered).days

    if record["is_quality_issue"]:
        if days_since <= 15:
            eligible, reason = True, f"商品存在质量问题，签收 {days_since} 天，在 15 天质量问题退换期内，可退"
        else:
            eligible, reason = False, f"签收已 {days_since} 天，超过 15 天质量问题退换期，不可退"
    elif days_since <= 7:
        eligible, reason = True, f"签收 {days_since} 天，在 7 天无理由退货期内，可退"
    else:
        eligible, reason = False, (
            f"签收已 {days_since} 天，超过 7 天无理由退货期，不可无理由退货；"
            "若商品存在质量问题，请提供凭证，按质量问题流程处理"
        )

    return json.dumps(
        {
            "order_id": order_id,
            "product": record["product"],
            "days_since_delivered": days_since,
            "eligible": eligible,
            "reason": reason,
        },
        ensure_ascii=False,
    )


TOOL_IMPL = {
    "search_faq": search_faq,
    "get_order_status": get_order_status,
    "check_return_eligibility": check_return_eligibility,
}
