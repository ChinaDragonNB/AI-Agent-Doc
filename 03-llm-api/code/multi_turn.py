"""多轮对话：API 是无状态的，记忆由应用层维护。"""

import os

from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]


class Conversation:
    """一个极简的对话管理器，所有聊天应用的骨架都是它。"""

    def __init__(self, system: str = ""):
        self.messages: list[dict] = []
        if system:
            self.messages.append({"role": "system", "content": system})

    def send(self, user_input: str) -> str:
        # 1. 把用户消息追加进历史
        self.messages.append({"role": "user", "content": user_input})

        # 2. 把完整历史发给模型
        response = client.chat.completions.create(
            model=MODEL,
            messages=self.messages,
        )

        # 3. 把模型回复也追加进历史，否则下一轮模型就不记得自己说过什么
        reply = response.choices[0].message.content
        self.messages.append({"role": "assistant", "content": reply})
        return reply


if __name__ == "__main__":
    chat = Conversation(system="你是一个友好的助手，回答简短。")

    print("第 1 轮:", chat.send("我叫小王，我在学 Agent 开发。"))
    print("第 2 轮:", chat.send("我叫什么名字？我在学什么？"))   # 能答对，因为历史被带上了

    print(f"\n当前历史消息数: {len(chat.messages)}")

    # 试一试：注释掉 send() 里的第 3 步再跑一次，看模型还记得吗。
