"""分块并建立向量索引（RAG 的离线半边）。

流程：读取 data/ 下的文档 -> 按标题分块 -> 存入 ChromaDB（自动向量化）
产出：本目录下的 chroma_db/ 持久化索引，供 rag_qa.py 与 hybrid_search.py 使用。
"""

from pathlib import Path

import chromadb

from embedding import get_embedding_function

HERE = Path(__file__).resolve().parent
DATA_DIR = HERE / "data"
DB_DIR = HERE / "chroma_db"
COLLECTION = "faq_docs"


def chunk_markdown(text: str, source: str) -> list[dict]:
    """按 Markdown 二级标题切分，第一个二级标题之前的文档标题不入库。

    生产中常用固定 token 数加重叠、递归字符分割、按语义分段等策略。
    对结构清晰的制度文档，按章节切往往效果最好，每块语义完整。
    """
    chunks = []
    current_title, current_lines = None, []

    def flush() -> None:
        if current_title is not None and current_lines:
            chunks.append({
                "text": "\n".join(current_lines).strip(),
                "source": source,
                "section": current_title,
            })

    for line in text.splitlines():
        if line.startswith("## "):
            flush()
            current_title, current_lines = line.lstrip("# ").strip(), [line]
        else:
            current_lines.append(line)
    flush()
    return [c for c in chunks if len(c["text"]) > 20]  # 过滤过短的碎片


def main() -> None:
    # 1. 读取并分块所有文档
    all_chunks = []
    for md_file in sorted(DATA_DIR.glob("*.md")):
        chunks = chunk_markdown(md_file.read_text(encoding="utf-8"), md_file.name)
        print(f"{md_file.name}: 切出 {len(chunks)} 块")
        all_chunks.extend(chunks)

    # 2. 建集合。先删再建保证幂等；距离度量用余弦；嵌入模型来自 embedding.py
    client = chromadb.PersistentClient(path=str(DB_DIR))
    try:
        client.delete_collection(COLLECTION)
    except Exception:
        pass
    collection = client.create_collection(
        COLLECTION,
        embedding_function=get_embedding_function(),
        configuration={"hnsw": {"space": "cosine"}},
    )

    # 3. 写入。add 时自动调用嵌入模型向量化
    collection.add(
        ids=[f"chunk-{i}" for i in range(len(all_chunks))],
        documents=[c["text"] for c in all_chunks],
        metadatas=[{"source": c["source"], "section": c["section"]} for c in all_chunks],
    )
    print(f"\n索引建立完成：共 {collection.count()} 块，存储于 {DB_DIR}")

    # 4. 快速验证：做一次检索
    result = collection.query(query_texts=["鞋子穿了一次能退吗？"], n_results=2)
    print("\n试检索「鞋子穿了一次能退吗？」，最相关的 2 块：")
    for doc, meta, dist in zip(
        result["documents"][0], result["metadatas"][0], result["distances"][0]
    ):
        print(f"  [{meta['source']} - {meta['section']}] 距离 {dist:.3f}  {doc[:40]}...")


if __name__ == "__main__":
    main()
