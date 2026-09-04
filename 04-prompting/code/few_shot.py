"""少样本提示：客户咨询意图分类。"""

import os
from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]

# 这类任务换成轻量档模型通常也能胜任，成本可以低一个数量级。

SYSTEM = """你是咨询意图分类器。把客户的咨询消息归入以下类别之一，只输出类别名，不输出其他内容：
- 常规咨询
- 退货退款
- 物流催单
- 投诉建议

示例：
输入：请问这双鞋有 42 码的吗？现在下单几天能到？
输出：常规咨询

输入：鞋子买大了，想退货，怎么操作？
输出：退货退款

输入：订单都下了三天了怎么还没发货，能不能催一下？
输出：物流催单
"""

TEST_CASES = [
    "你好，星驰牌跑步鞋支持七天无理由退换吗？",
    "我要退货！鞋子穿着磨脚，退款怎么退到原账户？",
    "订单 ORD-8817 显示还没发货，快点帮我发一下！",
    "客服态度太差了，我要投诉，以后不会再来了",
]

if __name__ == "__main__":
    for case in TEST_CASES:
        response = client.chat.completions.create(
            model=MODEL,
            max_tokens=50,          # 只需要输出一个类别名
            temperature=0,          # 分类要确定性
            messages=[
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": case},
            ],
        )
        label = response.choices[0].message.content.strip()
        print(f"{label:<8} <- {case}")
