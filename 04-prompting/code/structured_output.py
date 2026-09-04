"""结构化输出：从客户售后留言中抽取工单信息，三级兜底。"""

import json
import os
import sys

from openai import OpenAI
from pydantic import BaseModel, ConfigDict, Field, ValidationError

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]


class TicketInfo(BaseModel):
    """严格模式要求：所有字段必填，不允许额外字段。"""
    model_config = ConfigDict(extra="forbid")

    customer_name: str = Field(description="客户名")
    order_id: str = Field(description="订单号，无法确定时填空字符串")
    product: str = Field(description="商品名称，含规格")
    issue_type: str = Field(description="问题类型简述")
    request: str = Field(description="客户诉求：退货、换货、退款或催发货")
    expected: str = Field(description="期望的处理方式")


MESSAGE = """
你好，我是小王。我在你们店买的订单 ORD-8817，一双星驰牌跑步鞋（42 码），
499 元，上周下的单，现在已经签收了。鞋子穿着有点磨脚，不太合适，
我想退货退款，钱能退回我原来的支付账户吗？麻烦尽快处理，谢谢。
"""

PROMPT = f"从以下客户售后留言中抽取工单信息：\n{MESSAGE}"


def extract_with_parse() -> TicketInfo:
    """方案 A：SDK 的 parse 方法，schema 生成、校验、反序列化全部自动完成。"""
    completion = client.chat.completions.parse(
        model=MODEL,
        messages=[{"role": "user", "content": PROMPT}],
        response_format=TicketInfo,
    )
    return completion.choices[0].message.parsed


def extract_with_json_schema() -> TicketInfo:
    """方案 B：显式发送 json_schema 并打开 strict，自己做反序列化。"""
    completion = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": PROMPT}],
        response_format={
            "type": "json_schema",
            "json_schema": {
                "name": "ticket",
                "schema": TicketInfo.model_json_schema(),
                "strict": True,
            },
        },
    )
    return TicketInfo.model_validate_json(completion.choices[0].message.content)


def extract_with_json_mode(retries: int = 1) -> TicketInfo:
    """方案 C：JSON 模式只保证语法，字段靠提示词约定，校验失败重试。"""
    fields = json.dumps(TicketInfo.model_json_schema()["properties"], ensure_ascii=False)
    messages = [{
        "role": "user",
        "content": PROMPT + "\n\n以 JSON 输出，必须包含且只包含这些字段：" + fields,
    }]
    for attempt in range(retries + 1):
        completion = client.chat.completions.create(
            model=MODEL,
            response_format={"type": "json_object"},
            messages=messages,
        )
        raw = completion.choices[0].message.content
        try:
            return TicketInfo.model_validate_json(raw)
        except ValidationError as e:
            if attempt == retries:
                raise
            # 把错误信息喂回去，让模型修正
            messages.append({"role": "assistant", "content": raw})
            messages.append({"role": "user", "content": f"输出不符合要求：{e}。请只输出修正后的 JSON。"})


def extract() -> TicketInfo:
    for name, fn in (("A: parse", extract_with_parse),
                     ("B: json_schema", extract_with_json_schema),
                     ("C: json_object", extract_with_json_mode)):
        try:
            ticket = fn()
            print(f"(使用方案 {name})\n")
            return ticket
        except ValidationError as e:
            print(f"(方案 {name} 返回的数据不合法：{e.error_count()} 处错误，退到下一级)")
        except Exception as e:
            print(f"(方案 {name} 不可用：{type(e).__name__}，退到下一级)")
    sys.exit("三级方案全部失败，请检查模型服务是否支持 JSON 输出。")


if __name__ == "__main__":
    ticket = extract()
    print(f"客户名  ：{ticket.customer_name}")
    print(f"订单号  ：{ticket.order_id}")
    print(f"商品    ：{ticket.product}")
    print(f"问题类型：{ticket.issue_type}")
    print(f"诉求    ：{ticket.request}")
    print(f"期望处理：{ticket.expected}")
    # ticket 是强类型对象，可以直接进数据库或调工单系统：
    # db.insert(ticket.model_dump())
