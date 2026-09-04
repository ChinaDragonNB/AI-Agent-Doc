"""本目录所有脚本共用的嵌入模型配置。

建库与查询必须用同一个模型，所以统一放在这里。三种方式按优先级：
1. 设置了环境变量 EMBED_MODEL（如 text-embedding-3-small、text-embedding-v4）：
   走 OpenAI 兼容的 /embeddings 接口。地址和密钥读 EMBED_BASE_URL / EMBED_API_KEY，
   没设就回落到 LLM_BASE_URL / LLM_API_KEY。
2. 下面的 LOCAL_MODEL 填了 Hugging Face 模型名：本地 sentence-transformers 模型，
   需 pip install sentence-transformers，例如 "BAAI/bge-m3"（1024 维，约 2.2GB）
   或 "paraphrase-multilingual-MiniLM-L12-v2"（384 维，约 470MB）。
3. 都没有：ChromaDB 默认的 all-MiniLM-L6-v2（英文为主，384 维，约 80MB）。
换了模型必须重新运行 build_index.py 重建索引。
"""

import os

LOCAL_MODEL = ""


def get_embedding_function():
    api_model = os.getenv("EMBED_MODEL")
    if api_model:
        from chromadb.utils.embedding_functions import OpenAIEmbeddingFunction
        return OpenAIEmbeddingFunction(
            api_key=os.getenv("EMBED_API_KEY") or os.environ["LLM_API_KEY"],
            api_base=os.getenv("EMBED_BASE_URL") or os.getenv("LLM_BASE_URL") or None,
            model_name=api_model,
        )
    if LOCAL_MODEL:
        from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction
        return SentenceTransformerEmbeddingFunction(model_name=LOCAL_MODEL)
    from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
    return DefaultEmbeddingFunction()
