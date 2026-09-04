"""把 Agent 循环封装成可复用的类，用装饰器注册工具。

理解了这个文件，再看任何 Agent 框架的源码都不会陌生。
"""

import inspect
import json
import os
from typing import Callable, get_type_hints

from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]

PY_TO_JSON = {str: "string", int: "integer", float: "number", bool: "boolean"}


class MiniAgent:
    """通用 Agent：注册工具、自动循环。"""

    def __init__(self, system: str, model: str = MODEL):
        self.system = system
        self.model = model
        self.tools: list[dict] = []            # OpenAI 协议的工具 schema
        self.impl: dict[str, Callable] = {}    # 工具名到真实函数的映射

    def tool(self, fn: Callable) -> Callable:
        """装饰器：把 Python 函数注册为工具，schema 从签名和 docstring 生成。"""
        hints = get_type_hints(fn)
        params = inspect.signature(fn).parameters
        properties = {
            name: {"type": PY_TO_JSON.get(hints.get(name, str), "string")}
            for name in params
        }
        self.tools.append({
            "type": "function",
            "function": {
                "name": fn.__name__,
                "description": (fn.__doc__ or "").strip(),
                "parameters": {
                    "type": "object",
                    "properties": properties,
                    "required": list(params),
                },
            },
        })
        self.impl[fn.__name__] = fn
        return fn

    def run(self, task: str, max_iterations: int = 15, verbose: bool = True) -> str:
        messages = [
            {"role": "system", "content": self.system},
            {"role": "user", "content": task},
        ]
        for _ in range(max_iterations):
            msg = client.chat.completions.create(
                model=self.model, tools=self.tools or None, messages=messages
            ).choices[0].message

            if not msg.tool_calls:
                return msg.content

            messages.append(msg)
            for call in msg.tool_calls:
                args = json.loads(call.function.arguments)
                if verbose:
                    print(f"  -> {call.function.name}({call.function.arguments})")
                try:
                    result = str(self.impl[call.function.name](**args))
                except Exception as e:
                    # 工具报错不崩溃：把错误告诉模型，它会调整策略
                    result = f"工具执行出错：{e}"
                messages.append({
                    "role": "tool", "tool_call_id": call.id, "content": result,
                })
        return "达到最大迭代次数，任务未完成。"


# ---------- 用法演示：十来行组装一个运维 Agent ----------
agent = MiniAgent(system="你是运维助手，善用工具解决问题。")


@agent.tool
def check_service_status(service_name: str) -> str:
    """查询服务的运行状态。"""
    return {"api-gateway": "DOWN，最近一次部署于 10 分钟前", "db": "正常"}.get(
        service_name, "未知服务"
    )


@agent.tool
def rollback_deployment(service_name: str) -> str:
    """回滚服务到上一个稳定版本。仅在服务异常且与最近部署相关时使用。"""
    return f"{service_name} 已回滚到上一版本，服务恢复正常"


if __name__ == "__main__":
    print(agent.run("api-gateway 好像挂了，帮我处理一下"))
