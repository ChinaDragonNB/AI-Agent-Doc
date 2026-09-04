"""Web 层：FastAPI 服务、会话管理、总超时与统一错误体。

启动：
    python rag.py                       首次先建索引
    uvicorn app:app --port 8000
    浏览器打开 http://localhost:8000

会话状态只保存在这一层；Agent 本身无状态。
所有失败都返回同一种形状：{"error": {"code": "...", "message": "..."}}。
"""

import asyncio
import uuid
from pathlib import Path

import openai
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from agent import run_agent

app = FastAPI(title="智能客服助手")

# 会话存储：session_id -> 消息历史。演示用内存字典，生产环境换 Redis 等外部存储。
SESSIONS: dict[str, list[dict]] = {}
MAX_HISTORY = 20        # 最简单的上下文控制：只保留最近 N 条
REQUEST_TIMEOUT = 60    # 一次请求的总时长上限（秒），含全部模型调用与工具调用


class ChatRequest(BaseModel):
    session_id: str | None = None
    message: str


def error_response(status: int, code: str, message: str) -> JSONResponse:
    """统一错误体。前端只认这一种形状。"""
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


@app.exception_handler(RequestValidationError)
async def on_bad_request(request: Request, exc: RequestValidationError):
    return error_response(400, "bad_request", "请求参数不合法，请检查 message 字段")


@app.exception_handler(openai.RateLimitError)
async def on_rate_limit(request: Request, exc: openai.RateLimitError):
    return error_response(429, "rate_limited", "模型服务繁忙，请稍后再试")


@app.exception_handler(openai.APIError)
async def on_upstream_error(request: Request, exc: openai.APIError):
    return error_response(502, "upstream_error", "模型服务暂时不可用，请稍后再试")


@app.exception_handler(TimeoutError)
async def on_timeout(request: Request, exc: TimeoutError):
    return error_response(504, "timeout", "处理超时，请简化问题后重试")


@app.exception_handler(Exception)
async def on_unexpected(request: Request, exc: Exception):
    return error_response(500, "internal_error", "服务内部错误，请稍后再试")


@app.get("/")
def index():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.post("/api/chat")
async def chat(req: ChatRequest):
    session_id = req.session_id or uuid.uuid4().hex[:12]
    history = SESSIONS.setdefault(session_id, [])

    history.append({"role": "user", "content": req.message})
    try:
        # run_agent 是同步函数，放进线程池执行以免阻塞事件循环；整段限时 REQUEST_TIMEOUT 秒
        answer, tool_log = await asyncio.wait_for(
            asyncio.to_thread(run_agent, history[-MAX_HISTORY:], session_id),
            timeout=REQUEST_TIMEOUT,
        )
    except Exception:
        history.pop()          # 没拿到回答，把这条顾客消息撤回，避免历史里留下悬空的 user 消息
        raise                  # 交给上面的异常处理器转成统一错误体
    history.append({"role": "assistant", "content": answer})

    return {
        "session_id": session_id,
        "answer": answer,
        "tool_calls": tool_log,   # 前端据此展示助手做了什么
    }


@app.get("/api/health")
def health():
    return {"status": "ok", "sessions": len(SESSIONS)}
