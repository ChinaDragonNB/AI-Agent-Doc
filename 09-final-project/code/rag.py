"""知识库模块：把 data/ 下的文档切块写入向量库，并提供检索。

直接运行：python rag.py      重建索引，并做一次试检索
被导入：  from rag import retrieve, kb_version
"""

import hashlib
from pathlib import Path

import chromadb

HERE = Path(__file__).parent
DATA_DIR = HERE / "data"
DB_DIR = str(HERE / "chroma_db")
COLLECTION = "cs_kb"

_client = chromadb.PersistentClient(path=DB_DIR)


def chunk_markdown(text: str, source: str) -> list[dict]:
    """按 Markdown 二级标题切块，每块记下来源文件与章节名。"""
    chunks, title, lines = [], "开头", []
    for line in text.splitlines():
        if line.startswith("## "):
            if lines:
                chunks.append({"text": "\n".join(lines).strip(), "source": source, "section": title})
            title, lines = line.lstrip("# ").strip(), [line]
        else:
            lines.append(line)
    if lines:
        chunks.append({"text": "\n".join(lines).strip(), "source": source, "section": title})
    return [c for c in chunks if len(c["text"]) > 20]


def kb_version() -> str:
    """知识库版本：data/ 下全部文档内容的哈希前 8 位。文档一改，版本就变，审计日志靠它溯源。"""
    h = hashlib.sha1()
    for md in sorted(DATA_DIR.glob("*.md")):
        h.update(md.read_bytes())
    return h.hexdigest()[:8]


def build_index() -> None:
    all_chunks = []
    for md in sorted(DATA_DIR.glob("*.md")):
        all_chunks.extend(chunk_markdown(md.read_text(encoding="utf-8"), md.name))

    try:
        _client.delete_collection(COLLECTION)      # 重建前清掉旧数据，保证幂等
    except Exception:
        pass
    col = _client.create_collection(
        COLLECTION,
        configuration={"hnsw": {"space": "cosine"}},   # 文本嵌入用余弦距离
    )
    col.add(
        ids=[f"c{i}" for i in range(len(all_chunks))],
        documents=[c["text"] for c in all_chunks],
        metadatas=[{"source": c["source"], "section": c["section"]} for c in all_chunks],
    )
    print(f"知识库索引完成：{col.count()} 块（来源目录：{DATA_DIR}）")


def retrieve(question: str, top_k: int = 4) -> str:
    """检索并格式化为可直接放进 prompt 的文本。"""
    try:
        col = _client.get_collection(COLLECTION)
    except Exception:
        return "知识库尚未建立索引，请先运行：python rag.py"

    result = col.query(query_texts=[question], n_results=top_k)
    if not result["documents"][0]:
        return "知识库中没有找到相关内容"

    return "\n\n".join(
        f"【来源：{meta['source']} - {meta['section']}】\n{doc}"
        for doc, meta in zip(result["documents"][0], result["metadatas"][0])
    )


if __name__ == "__main__":
    build_index()
    print("\n试检索「鞋子买了尺码不合适可以换货吗」：\n")
    print(retrieve("鞋子买了尺码不合适可以换货吗？", top_k=2)[:300], "...")
