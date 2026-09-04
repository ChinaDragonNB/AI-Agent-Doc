"""完整 RAG 问答（RAG 的在线半边）。

流程：问题 -> 向量检索 top-k -> 距离阈值兜底 -> 把检索结果拼进提示词 -> 模型基于资料回答并引用来源
先运行 build_index.py 建好索引。
"""

import os
from pathlib import Path

import chromadb
from openai import OpenAI

from embedding import get_embedding_function

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]

HERE = Path(__file__).resolve().parent
collection = chromadb.PersistentClient(path=str(HERE / "chroma_db")).get_collection(
    "faq_docs", embedding_function=get_embedding_function()
)

# 最近一块的距离超过这个值，就认为知识库里没有相关内容，直接回固定话术、不调模型。
# cosine 距离越小越相关。阈值必须按你用的嵌入模型实测：把一批「有答案」和「没答案」的问题
# 各跑一遍，看打印出来的距离，在两组之间取一个值。默认 1.0 相当于不启用。
MAX_DISTANCE = float(os.getenv("RAG_MAX_DISTANCE", "1.0"))
NOT_FOUND = "知识库中没有找到相关规定。"

SYSTEM = """你是某网店的客服知识库助手。

规则：
1. 只根据 <资料> 中的内容回答，不要使用你自己的知识补充
2. 回答末尾列出引用来源，每条单独一行，格式为【来源：文档名 - 章节】，只能引用 <资料> 里出现过的来源
3. 如果资料中没有相关内容，直接说"知识库中没有找到相关规定"，不要编造
"""

CONDENSE = (
    "根据对话历史，把用户最后的问题改写成一句不依赖上文、可以独立理解的完整问题。"
    "只输出改写后的问题。"
)


def retrieve(question: str, top_k: int = 4) -> list[dict]:
    """向量检索：返回最相关的 top_k 个文档块，带距离。"""
    result = collection.query(query_texts=[question], n_results=top_k)
    return [
        {"text": doc, "source": meta["source"], "section": meta["section"], "distance": dist}
        for doc, meta, dist in zip(
            result["documents"][0], result["metadatas"][0], result["distances"][0]
        )
    ]


def standalone_question(history: list[dict], question: str) -> str:
    """多轮对话时，把「它多久到账」这类依赖上文的追问改写成独立问题再去检索。"""
    if not history:
        return question
    dialogue = "\n".join(f"{m['role']}: {m['content']}" for m in history[-6:])
    response = client.chat.completions.create(
        model=MODEL,
        temperature=0,
        messages=[
            {"role": "system", "content": CONDENSE},
            {"role": "user", "content": f"对话历史：\n{dialogue}\n\n最后的问题：{question}"},
        ],
    )
    return response.choices[0].message.content.strip()


def answer(question: str, history: list[dict] | None = None) -> str:
    # 0. 多轮对话：先把追问改写成独立问题，检索用它，回答仍针对原问题
    query = standalone_question(history or [], question)

    # 1. 检索
    chunks = retrieve(query)
    print("检索到的资料块：")
    for c in chunks:
        print(f"  - {c['source']} / {c['section']}  (距离 {c['distance']:.3f})")

    # 2. 兜底：最相关的一块都离得太远，说明知识库里没有，不必再花一次模型调用
    if chunks[0]["distance"] > MAX_DISTANCE:
        return NOT_FOUND

    # 3. 组装提示词：资料 + 问题
    context = "\n\n".join(
        f"【来源：{c['source']} - {c['section']}】\n{c['text']}" for c in chunks
    )
    prompt = f"<资料>\n{context}\n</资料>\n\n问题：{question}"

    # 4. 生成
    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": prompt},
        ],
    )
    return response.choices[0].message.content


if __name__ == "__main__":
    questions = [
        "鞋子穿了一次能退吗？退款多久到账？",
        "订单一直不发货，怎么查物流、怎么催单？",
        "你们店支持货到付款吗？",  # 知识库里没有，模型应该老实承认
    ]
    for q in questions:
        print(f"\n{'=' * 60}\n问：{q}\n{'=' * 60}")
        print("\n" + answer(q))
