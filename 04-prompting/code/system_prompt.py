"""同一个问题，三种 system prompt，观察输出差异。"""

import os
from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]

QUESTION = "客户买的鞋子大了想退，但已经穿过一次，怎么回复？"

PROMPTS = {
    "无 system": "",
    "普通助手": "你是一个友好的通用助手，回答尽量简短。",
    "客服专家": (
        "你是某网店的智能客服助手，负责售后与咨询。\n"
        "你能做的事：解答商品、物流、退换货政策方面的问题，给出可直接使用的话术。\n"
        "你不能做的事：不承诺超出售后政策的处理，不讨论与本店无关的话题。\n"
        "回答方式：用中文，语气礼貌专业，用编号列表组织要点，不超过五条。\n"
        "结尾提醒客户，本回答仅供参考，具体以店铺售后政策为准。\n"
        "如果问题与客服工作无关，礼貌说明你只处理客服相关问题。"
    ),
}


def ask(system: str, question: str) -> str:
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": question})
    response = client.chat.completions.create(model=MODEL, messages=messages)
    return response.choices[0].message.content


if __name__ == "__main__":
    for name, system in PROMPTS.items():
        print(f"\n{'=' * 60}\n[{name}]\n{'=' * 60}")
        print(ask(system, QUESTION))
