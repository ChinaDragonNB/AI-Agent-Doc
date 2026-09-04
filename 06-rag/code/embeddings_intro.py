"""直观感受嵌入向量：语义相近的文本，向量夹角小，余弦相似度高。

首次运行会自动下载嵌入模型，之后走本地缓存。
"""

from embedding import get_embedding_function

embed = get_embedding_function()

sentences = [
    "客户想要申请退款",          # A
    "用户希望退货并拿回钱",      # B：和 A 语义几乎相同，但用词不同
    "今天天气真不错",            # C：完全无关
    "How do I get a refund?",   # D：跨语言，语义和 A 相同，考验模型的多语言能力
]

vectors = embed(sentences)
print(f"每个句子被编码成 {len(vectors[0])} 维向量\n")


def cosine(a, b) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = sum(x * x for x in a) ** 0.5
    norm_b = sum(x * x for x in b) ** 0.5
    return dot / (norm_a * norm_b)


base = sentences[0]
for i, s in enumerate(sentences[1:], start=1):
    sim = cosine(vectors[0], vectors[i])
    print(f"相似度 {sim:.3f} ：「{base}」vs「{s}」")

# 预期观察：
# B（同义改写）相似度最高，C（无关）应当明显偏低。
# D（英文同义）在多语言模型上会接近 B；在英文为主的默认模型上会很低，
# 这正说明嵌入模型的语言覆盖决定了它能不能跨语言对齐语义。
