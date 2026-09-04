"""错误处理与重试：区分可重试与不可重试，指数退避加抖动，总时长兜底。"""

import os
import random
import time

import openai
from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]

# 余额不足时错误体里常见的标识。各家措辞不同，以官网为准
QUOTA_HINTS = ("insufficient_quota", "insufficient balance", "insufficient_balance", "billing")


def is_quota_error(e: openai.APIStatusError) -> bool:
    """429 可能是限流也可能是余额不足，靠错误体分辨；DeepSeek 用 402 表示余额不足。"""
    if e.status_code == 402:
        return True
    text = str(e).lower()
    return any(hint in text for hint in QUOTA_HINTS)


def call_llm_robust(
    messages: list[dict],
    model: str = MODEL,
    max_attempts: int = 4,
    total_budget: float = 60.0,
) -> str:
    """带完整错误处理的调用封装：单次 20 秒超时，整次调用不超过 total_budget 秒。"""
    last_error = None
    deadline = time.monotonic() + total_budget

    for attempt in range(max_attempts):
        try:
            # max_retries=0：关掉 SDK 自带的重试，由这个循环统一负责，避免两层重试叠加
            response = client.with_options(timeout=20.0, max_retries=0).chat.completions.create(
                model=model,
                messages=messages,
            )
            return response.choices[0].message.content

        # 不可重试：立刻失败，重试只会浪费钱
        except openai.AuthenticationError:
            raise RuntimeError("API Key 无效，检查 LLM_API_KEY") from None
        except openai.PermissionDeniedError:
            raise RuntimeError(f"没有权限使用模型 {model}，检查账号开通情况") from None
        except openai.NotFoundError:
            raise RuntimeError(f"模型 {model} 不存在，检查 LLM_MODEL") from None
        except openai.BadRequestError as e:
            raise RuntimeError(f"请求格式错误，修代码而不是重试: {e}") from None

        # 429：先分辨是限流还是余额不足，后者重试无用
        except openai.RateLimitError as e:
            if is_quota_error(e):
                raise RuntimeError(f"余额不足或配额用尽，去充值而不是重试: {e}") from None
            last_error = e
            retry_after = e.response.headers.get("retry-after")   # 优先听服务端的建议
            delay = float(retry_after) if retry_after else 2 ** attempt

        # 其他状态码：只有 5xx 才重试，402 / 409 / 422 这类 4xx 直接抛出
        except openai.APIStatusError as e:
            if is_quota_error(e):
                raise RuntimeError(f"余额不足（HTTP {e.status_code}），去充值而不是重试: {e}") from None
            if e.status_code < 500:
                raise RuntimeError(f"HTTP {e.status_code}，不可重试: {e}") from None
            last_error = e
            delay = 2 ** attempt   # 1, 2, 4, 8 秒

        # 网络层：连不上、超时，可重试
        except openai.APIConnectionError as e:
            last_error = e
            delay = 2 ** attempt

        # 随机抖动，防止多个实例同时重试造成重试风暴
        delay += random.uniform(0, 1)

        # 总时长兜底：等完这一轮就会超过预算的话，直接放弃
        if time.monotonic() + delay > deadline:
            raise RuntimeError(f"总时长将超过 {total_budget} 秒，放弃: {last_error}")
        print(f"  第 {attempt + 1} 次失败（{type(last_error).__name__}），{delay:.1f} 秒后重试")
        time.sleep(delay)

    raise RuntimeError(f"重试 {max_attempts} 次后仍失败: {last_error}")


if __name__ == "__main__":
    # 正常调用
    print(call_llm_robust([{"role": "user", "content": "一句话介绍指数退避"}]))

    # 故意写错模型名，看不可重试错误如何被立刻抛出
    print("\n---- 故意用一个不存在的模型 ----")
    try:
        call_llm_robust([{"role": "user", "content": "你好"}], model="nonexistent-model")
    except RuntimeError as e:
        print(f"捕获到错误: {e}")

    # SDK 本身对 429、5xx 和连接错误默认自动重试 2 次，默认超时 600 秒。
    # 全局修改的写法：OpenAI(api_key=..., base_url=..., max_retries=3, timeout=60.0)
    # 这个封装的价值是让你看到 SDK 替你做了什么，以及如何加入自己的策略，
    # 比如分辨余额不足、设总时长预算、连续失败后切到备用服务商。
