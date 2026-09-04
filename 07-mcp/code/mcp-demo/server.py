"""客服工具箱 MCP 服务。

用 @mcp.tool() 把普通函数暴露成标准 MCP 工具:类型标注和文档字符串
自动变成工具 schema。另外各有一个 Resource 和 Prompt 的示例。
这个服务可以被自己的 Agent、Claude Code、Cursor 等任何 MCP 客户端接入。

调试界面:mcp dev server.py(需要 npx)
注意:stdio 传输下 stdout 属于协议,调试信息要写到 stderr。
"""

import sys
from datetime import date, timedelta
from typing import TypedDict

from mcp.server import MCPServer

mcp = MCPServer(
    "customer-service-toolbox",
    instructions="电商客服工具箱:查询订单、查询物流、判断退货资格、开具发票。",
)


def days_ago(n: int) -> str:
    return (date.today() - timedelta(days=n)).isoformat()


# ---- 模拟数据(生产中替换成真实数据库 / API)----
ORDERS = {
    "ORD-8817": {
        "product": "星驰牌跑步鞋(42码)",
        "amount_cny": 499,
        "delivered_at": days_ago(3),
        "status": "已签收",
    },
    "ORD-3390": {
        "product": "蓝牙耳机",
        "amount_cny": 1299,
        "delivered_at": days_ago(20),
        "status": "已签收",
    },
}

SHIPPING = {
    "ORD-8817": [
        f"{days_ago(6)} 已下单,等待商家发货",
        f"{days_ago(5)} 已揽收,从杭州仓发出",
        f"{days_ago(4)} 到达广州转运中心",
        f"{days_ago(3)} 已签收,签收人:本人",
    ],
    "ORD-3390": [
        f"{days_ago(23)} 已下单,等待商家发货",
        f"{days_ago(22)} 已揽收,从深圳仓发出",
        f"{days_ago(20)} 已签收,签收人:门卫代收",
    ],
}

RETURN_POLICY = """退换货政策(摘要)
1. 非质量问题:签收后 7 天内可无理由退货,商品须不影响二次销售。
2. 质量问题:签收后 15 天内可退货或换货,运费由商家承担。
3. 超过上述期限不支持退货;定制、生鲜类商品不支持无理由退货。
4. 退款在收到退回商品并验收后 3 个工作日内原路返还。
"""


class OrderInfo(TypedDict):
    order_id: str
    product: str
    amount_cny: int
    delivered_at: str
    status: str
    error: str


@mcp.tool()
def get_order_status(order_id: str) -> OrderInfo:
    """查询订单状态,包括商品、金额、签收日期与物流状态。"""
    key = order_id.strip().upper()
    order = ORDERS.get(key)
    if not order:
        return {"order_id": key, "product": "", "amount_cny": 0,
                "delivered_at": "", "status": "", "error": "未找到该订单"}
    return {"order_id": key, **order, "error": ""}


@mcp.tool()
def get_shipping_info(order_id: str) -> str:
    """查询订单的物流轨迹,返回从下单到签收的完整节点。"""
    track = SHIPPING.get(order_id.strip().upper())
    if not track:
        return f"未找到订单 {order_id} 的物流信息"
    return "\n".join(track)


@mcp.tool()
def check_return_eligibility(order_id: str, is_quality_issue: bool) -> str:
    """根据订单的签收日期和是否为质量问题,判断能否退货。

    规则:非质量问题签收 7 天内可无理由退货;质量问题 15 天内可退;超期不可退。
    """
    order = ORDERS.get(order_id.strip().upper())
    if not order:
        return f"未找到订单 {order_id}"
    days = (date.today() - date.fromisoformat(order["delivered_at"])).days
    limit = 15 if is_quality_issue else 7
    reason = "质量问题" if is_quality_issue else "非质量问题"
    if days <= limit:
        return f"可退货:{reason},签收 {days} 天,在 {limit} 天期限内"
    return f"不可退货:{reason},签收已 {days} 天,超过 {limit} 天期限"


@mcp.tool()
def get_invoice(order_id: str) -> str:
    """为已签收的订单开具电子发票,返回发票编号。订单不存在时抛出异常。"""
    key = order_id.strip().upper()
    if key not in ORDERS:
        # 演示:工具抛异常时,SDK 会把 is_error 置为 true,异常文本放进 content
        raise ValueError(f"未找到订单 {key},无法开具发票")
    return f"发票编号 INV-{key[-4:]}-{date.today():%Y%m%d},已发送至下单邮箱"


@mcp.resource("policy://return")
def return_policy() -> str:
    """退换货政策全文,供客户端读入模型上下文。"""
    return RETURN_POLICY


@mcp.prompt()
def customer_service_opening(customer_name: str) -> str:
    """客服开场提示词模板:客户端可像快捷指令一样选用。"""
    return (
        f"你正在接待客户{customer_name}。先致以问候,询问需要帮助的订单号,"
        "然后调用工具查询,不要凭空猜测订单信息。"
    )


if __name__ == "__main__":
    print("customer-service-toolbox 启动,等待客户端连接", file=sys.stderr)
    mcp.run()   # 默认 stdio 传输;远程部署见正文「Streamable HTTP 对照代码」
