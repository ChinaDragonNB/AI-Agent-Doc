"""混合检索：向量 + BM25 关键词，用 RRF 融合两个排名。

痛点：纯向量检索对精确词（法条编号、专有名词、金额、代号）不够敏感。
解法：同时跑向量检索（懂语义）和 BM25（懂关键词），只看排名做融合。
先运行 build_index.py。本脚本不调用语言模型。
"""

import math
import re
from collections import Counter
from pathlib import Path

import chromadb

from embedding import get_embedding_function

HERE = Path(__file__).resolve().parent
col = chromadb.PersistentClient(path=str(HERE / "chroma_db")).get_collection(
    "faq_docs", embedding_function=get_embedding_function()
)

# 取出全部文档块，BM25 需要在本地建词频索引
_all = col.get()
DOCS = _all["documents"]
METAS = _all["metadatas"]
IDS = _all["ids"]
INDEX_OF = {cid: i for i, cid in enumerate(IDS)}


def tokenize(text: str) -> list[str]:
    """极简分词：英文和数字按词，中文按字。生产环境请用 jieba 等专业分词。"""
    tokens = re.findall(r"[a-zA-Z0-9]+", text.lower())
    tokens += list(re.sub(r"[a-zA-Z0-9\s]", "", text))
    return tokens


# ---------- BM25 关键词检索的简易实现 ----------
def bm25_scores(query: str, k1: float = 1.5, b: float = 0.75) -> list[float]:
    docs_tokens = [tokenize(d) for d in DOCS]
    avg_len = sum(len(t) for t in docs_tokens) / len(docs_tokens)
    n = len(DOCS)
    q_tokens = set(tokenize(query))

    df = Counter()
    for toks in docs_tokens:
        for t in set(toks):
            df[t] += 1
    idf = {t: math.log((n - df[t] + 0.5) / (df[t] + 0.5) + 1) for t in df}

    scores = []
    for toks in docs_tokens:
        tf = Counter(toks)
        score = 0.0
        for t in q_tokens:
            if t not in tf:
                continue
            score += idf.get(t, 0) * (tf[t] * (k1 + 1)) / (
                tf[t] + k1 * (1 - b + b * len(toks) / avg_len)
            )
        scores.append(score)
    return scores


def bm25_ranking(query: str) -> list[int]:
    scores = bm25_scores(query)
    return sorted(range(len(DOCS)), key=lambda i: -scores[i])


# ---------- 向量检索排名 ----------
def vector_ranking(query: str) -> list[int]:
    res = col.query(query_texts=[query], n_results=len(DOCS))
    return [INDEX_OF[cid] for cid in res["ids"][0]]


# ---------- RRF 融合 ----------
def rrf_fuse(query: str, top_k: int = 3, k: int = 60) -> list[dict]:
    """每个文档的融合分 = 各检索器给它的 1 / (k + 排名) 之和。

    只看排名不看分数，不必处理两个检索器分数量纲不同的问题。
    """
    v_rank = {idx: r for r, idx in enumerate(vector_ranking(query))}
    b_rank = {idx: r for r, idx in enumerate(bm25_ranking(query))}

    fused = {}
    for idx in range(len(DOCS)):
        fused[idx] = 1 / (k + v_rank.get(idx, len(DOCS))) + 1 / (k + b_rank.get(idx, len(DOCS)))

    top = sorted(fused, key=lambda i: -fused[i])[:top_k]
    return [{"idx": i, "text": DOCS[i], "meta": METAS[i], "score": fused[i]} for i in top]


def label(idx: int) -> str:
    return f"{METAS[idx]['source']} / {METAS[idx]['section']}"


if __name__ == "__main__":
    # 对比：一个偏语义的问题，一个含精确词的问题
    for q in ["鞋子穿过了想退货怎么办", "满 99 元包邮吗"]:
        print(f"\n{'=' * 60}\n查询：{q}\n{'=' * 60}")

        print("\n[纯向量] top3：")
        for idx in vector_ranking(q)[:3]:
            print(f"  {label(idx)}")

        print("\n[纯 BM25] top3：")
        for idx in bm25_ranking(q)[:3]:
            print(f"  {label(idx)}")

        print("\n[混合 RRF] top3：")
        for r in rrf_fuse(q):
            print(f"  {label(r['idx'])}  (融合分 {r['score']:.4f})")

    print("\n观察：两路检索各有强项，融合后的排名比任何一路单独使用都更稳。")
    print("生产提示：BM25 用 Elasticsearch/OpenSearch 等成熟组件，融合后再加重排模型精排。")
