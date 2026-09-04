"""把 MCP 服务的工具接进自己的 Agent 循环。

流程:
1. 以子进程方式启动 server.py,建立 MCP 会话
2. list_tools() 动态发现服务提供的工具,过一层白名单
3. 把 MCP 工具 schema 转换成 OpenAI 协议的工具格式
4. 读取资源 policy://return,放进 system prompt
5. 循环中模型请求工具时,转发给 MCP 服务执行

服务端新增工具,这个文件只需把工具名加进白名单。
"""

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters
from mcp.types import TextContent
from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]

SERVER = StdioServerParameters(
    command=sys.executable,
    args=[str(Path(__file__).with_name("server.py"))],
)

# 白名单:发现是自动的,授权是人工的。服务端新增的工具要先加到这里才会交给模型。
ALLOWED_TOOLS = {
    "get_order_status",
    "get_shipping_info",
    "check_return_eligibility",
    "get_invoice",
}

SYSTEM_PROMPT = (
    "你是电商客服助手。回答订单、物流、退货问题时必须先调用工具查询,"
    "不要凭空猜测;日期计算交给工具完成。最后用简洁的中文给出结论。"
)


def mcp_tools_to_openai(mcp_tools) -> list[dict]:
    """MCP 工具 schema 到 OpenAI 协议工具格式:两边都是 JSON Schema,几乎直译。"""
    return [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description or "",
                "parameters": t.input_schema,
            },
        }
        for t in mcp_tools
    ]


async def run_agent(task: str, max_iterations: int = 10) -> None:
    async with Client(SERVER) as mcp_client:
        print(f"已连接 MCP 服务 {mcp_client.server_info.name}"
              f"(协议版本 {mcp_client.protocol_version})")

        # 动态发现工具:Agent 不需要预先知道服务端有什么;发现之后过白名单
        discovered = (await mcp_client.list_tools()).tools
        mcp_tools = [t for t in discovered if t.name in ALLOWED_TOOLS]
        tools = mcp_tools_to_openai(mcp_tools)
        print(f"发现 {len(discovered)} 个工具,白名单放行 {len(tools)} 个:"
              f"{[t['function']['name'] for t in tools]}")

        # 资源:把退换货政策读进 system prompt
        resources = (await mcp_client.list_resources()).resources
        policy = (await mcp_client.read_resource("policy://return")).contents[0].text
        print(f"资源 {len(resources)} 个:{[str(r.uri) for r in resources]},已读入退换货政策")

        # 提示词模板:这里只列出名字,选用方式见正文
        prompts = (await mcp_client.list_prompts()).prompts
        print(f"提示词模板 {len(prompts)} 个:{[p.name for p in prompts]}\n")

        messages = [
            {"role": "system", "content": SYSTEM_PROMPT + "\n\n" + policy},
            {"role": "user", "content": task},
        ]
        for _ in range(max_iterations):
            msg = client.chat.completions.create(
                model=MODEL, tools=tools, messages=messages
            ).choices[0].message

            if not msg.tool_calls:
                print("\n" + (msg.content or ""))
                return

            messages.append(msg)
            for call in msg.tool_calls:
                args = json.loads(call.function.arguments)
                print(f"  -> 经 MCP 调用 {call.function.name}({call.function.arguments})")

                result = await mcp_client.call_tool(call.function.name, args)
                text = "\n".join(
                    block.text for block in result.content
                    if isinstance(block, TextContent)
                )
                if result.is_error:
                    text = f"工具执行出错:{text}"
                if result.structured_content is not None:
                    print(f"     结构化结果:{result.structured_content}")

                messages.append({
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": text,
                })

        print("\n达到最大轮数,停止。")


if __name__ == "__main__":
    asyncio.run(run_agent(
        "客户小王咨询订单 ORD-8817 的退货:请查询订单状态和物流轨迹,"
        "并判断这笔非质量问题的订单现在能否退货,最后给出结论。"
    ))
