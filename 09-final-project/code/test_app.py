"""接口契约测试：用桩函数替代模型，不产生任何 API 调用。

运行：pip install pytest httpx && pytest -q
"""

import os

# agent.py 在导入时就会读环境变量并构造客户端；这里给一个占位值，测试不会真的调模型
os.environ.setdefault("LLM_API_KEY", "test")
os.environ.setdefault("LLM_MODEL", "test")

from fastapi.testclient import TestClient   # noqa: E402

import app as web   # noqa: E402


def fake_run_agent(history, session_id=None):
    """桩：不调模型，直接返回固定回答和一条工具记录。"""
    return "桩回答", [{"tool": "get_order_status", "args": {"order_id": "ORD-8817"},
                      "latency_ms": 0, "result_preview": "{}"}]


def test_health():
    client = TestClient(web.app)
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_chat_contract(monkeypatch):
    monkeypatch.setattr(web, "run_agent", fake_run_agent)   # app.py 按名字查 run_agent，替换后即生效
    client = TestClient(web.app)
    resp = client.post("/api/chat", json={"message": "订单 ORD-8817 到哪了"})
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == {"session_id", "answer", "tool_calls"}
    assert body["answer"] == "桩回答"
    assert body["tool_calls"][0]["tool"] == "get_order_status"


def test_multi_turn_shares_session(monkeypatch):
    monkeypatch.setattr(web, "run_agent", fake_run_agent)
    client = TestClient(web.app)
    first = client.post("/api/chat", json={"message": "第一句"}).json()
    second = client.post("/api/chat", json={"session_id": first["session_id"], "message": "第二句"}).json()
    assert second["session_id"] == first["session_id"]
    assert len(web.SESSIONS[first["session_id"]]) == 4    # 两轮 user + assistant


def test_bad_request_error_contract():
    client = TestClient(web.app)
    resp = client.post("/api/chat", json={})               # 缺 message 字段
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "bad_request"
