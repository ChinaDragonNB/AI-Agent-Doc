# 第六章 检索增强生成

前一章的 Agent 已经能查订单、看物流，但它回答「鞋子穿过一次还能退吗」时没有依据。退换货规则不在模型的训练数据里，也不该写死在 system prompt 里，因为规则会改，而且真正的店铺有几十份这样的文档。

这一章解决的就是这个问题：让模型基于你自己的文档回答，答案能指回原文出处，文档更新不需要重训模型。这套方法叫**检索增强生成（Retrieval-Augmented Generation，RAG）**，是企业里最高频的 LLM 应用形态。内部知识库、法规问答、客服助手，底层几乎都是它。

读完本章，你会理解嵌入向量为什么能做语义搜索，会画出 RAG 离线建索引和在线问答两条链路，知道分块大小和检索方式的权衡，并且亲手搭出一个带来源引用的本地知识库问答程序。

[第九章](../09-final-project/README.md)的客服助手会把这一章的检索能力封装成一个工具，交给[第五章](../05-agent-loop/README.md)的 Agent 循环去调用。

{% hint style="info" %}
**本章要点**

- RAG 解决模型的三个先天问题：**不知道私有数据、有知识截止日期、会编造**。做法是先检索出相关片段，再让模型只根据片段作答。
- 补充事实知识三条路：**提示词**适合临时少量信息，**微调**适合改风格和能力，**RAG** 适合会更新、要溯源的事实。
- **嵌入（embedding）** 把文本映射成向量，语义相近则向量方向相近，用**余弦相似度**衡量。向量检索用 **HNSW** 等近似算法，快但不保证找到最近邻。
- 管线分**离线建索引**（分块 → 编码 → 入库）和**在线问答**（改写 → 检索 → 融合 → 重排 → 生成 → 引用校验）两条链路。
- **分块决定 RAG 上限的一半**；向量检索不擅长精确匹配，要用 **BM25 + RRF** 混合检索补足。
- **建库和查询必须用同一个嵌入模型**；中文语料必须选多语言或中文嵌入模型。评估要把检索和生成分开测，检索用**命中率@k**。
- 能上线还差四件事：**元数据过滤**缩小检索范围、**增量更新**代替全量重建、**距离阈值兜底**不让模型面对空资料硬答、**引用校验**用代码核对来源。
{% endhint %}

## 为什么需要 RAG

- 模型的知识来自训练数据，有三个它自己解决不了的问题：不知道私有数据、有截止日期、会编。
- 把所有文档塞进提示词只在文档很少时可行。
- RAG 拆成两步：先检索相关片段，再让模型基于片段作答。

### 模型的三个先天问题

| 问题 | 表现 | 例子 |
|------|------|------|
| **不知道私有数据** | 从未出现在公开语料里的内容一无所知 | 店铺退换货政策、公司报销制度、产品内部文档 |
| **有知识截止日期** | 模型定型之后世界还在变 | 新法规、新价格、新流程 |
| **会编（幻觉）** | 不知道答案时，「我不知道」往往不是概率最高的输出，于是用一段听起来合理的话填上 | 编一条不存在的政策 |

[第三章「为什么 API 长这样」](../03-llm-api/README.md)讲过，**幻觉是自回归生成机制内生的，靠提示词只能压制，无法根除**。

### 为什么不直接把文档塞进提示词

文档不多的时候这确实可行，本章「工程上的取舍」一节会专门讨论什么时候应该这么做。但它有三个限制：

- 文档总量超过上下文窗口就放不下。
- 放得下，每次请求都带着几十万 Token 的成本也难以承受。
- 大量无关内容堆进上下文，会**稀释模型对关键信息的注意力**，答案质量反而下降。

### RAG 的思路

RAG 拆成两步：先从文档库里检索出与问题最相关的几段，再把这几段连同问题一起交给模型，并要求它只根据给定资料作答。

好处有三点：

- **知识可随时更新**：只要重建索引，不用碰模型。
- **成本可控**：模型只看到与问题相关的少量文本。
- **可溯源**：回答被约束在资料范围内，还能标注来源，读者可以核对。

对客服这类场景，最后一点尤其重要。**「答案能指回原文」是合规和信任的底线。**

## RAG、微调与提示词三条路

- 给模型补充它不知道的东西有三条路，各有适用范围。
- 原则：**补会变的事实选 RAG；改说话方式或能力选微调；临时少量信息直接写进提示词**。
- 实际项目里三者经常组合。

| | 直接写进提示词 | 微调（fine-tuning） | RAG |
|--|--------------|------------------|-----|
| 做法 | 把信息放进当次请求 | 拿你的数据继续训练，改变模型权重 | 知识放在外部库，按需检索后喂给模型 |
| 擅长 | 信息量小、只用一次（总结贴进来的会议纪要、告知今天日期） | 改变风格、语气、输出格式和某些能力（公司客服话术、稳定输出特定结构） | 会更新的事实性知识（制度、法规、产品文档、FAQ） |
| 不擅长 | 信息一多就贵，受上下文长度限制，每次都得重复携带 | **补充事实知识是弯路**：训练成本高、知识一变就要重训、训练进去的事实仍可能记错、无法溯源 | 改变模型固有能力或说话方式 |
| 更新成本 | 无 | 重训 | 重建索引 |
| 可溯源 | 是 | 否 | 是 |

实际项目里三者经常组合：用微调调出合适的语气，用 RAG 提供事实，用提示词传递当次请求的临时上下文。客服和知识库场景几乎总是落在 RAG 上，因为知识常变，并且答案必须能指回原文。

### 让 Agent 决定何时检索

> **演进注解 · 固定 RAG 与 Agentic RAG**　早期知识库问答常对每个问题执行一次检索，再用前 k 条结果生成答案。本章的 `rag_qa.py` 适合建立这个基线。在第九章，检索成为 `search_faq` 工具，由 Agent 根据问题决定是否查资料，也能结合订单工具继续处理。[微软课程第 5 课：Agentic RAG](https://github.com/microsoft/ai-agents-for-beginners/tree/main/05-agentic-rag)

试着问「ORD-8817 能退吗？寄回运费谁承担？」。订单判定能解释这笔模拟订单是否在期限内；运费由谁承担要查政策。核对回答中每条结论能否对应到工具返回值或条款原文。如果首次检索只命中发货时效，可在扩展练习中让 Agent 用「退货回寄运费」再查一次，并限制改写次数。两次都缺少依据时，让它说明还缺什么信息。这比一味增加 top-k 更容易查清错误出在哪一步。

## 嵌入与向量检索

- 关键词搜索不懂同义，「钱什么时候回来」与条款标题「退款到账时效」的关键词重合很少。
- **嵌入模型**把文本映射成向量，语义相近则向量方向相近，用**余弦相似度**衡量。
- 嵌入模型和对话模型是两类模型，选型看**语言、维度、一致性**三件事。
- 向量检索是**近似**的，HNSW 用少量召回率换几个数量级的速度。

### 嵌入：让检索理解语义

RAG 的核心动作是「找出与问题最相关的几段」。传统的关键词搜索做不好这件事，因为「钱什么时候回来」与条款标题「退款到账时效」的关键词重合很少，倒排索引找不到它们之间的联系。让检索理解语义，靠的是**嵌入（embedding）**。

嵌入模型是一类专门的神经网络，它把一段文本映射成一个固定长度的数字列表，也就是一个高维空间中的向量。训练目标很单纯：**语义相近的文本，向量方向相近**。

于是「怎么退款」和「如何申请退货」被映射到彼此靠近的位置，「今天天气真不错」落在很远的地方。语言也不构成障碍，多语言嵌入模型会把「How do I get a refund?」和「客户想要申请退款」放在一起。

这个想法可以追溯到 2013 年的 word2vec，它证明了稠密向量能够表达语义，替代了此前维度爆炸且任意两词等距的 one-hot 编码。今天的嵌入模型建立在 Transformer 之上，编码的是整段文本而不是单个词。

### 余弦相似度

衡量两个向量有多近，通常用**余弦相似度**。它计算两个向量夹角的余弦值，**只看方向，不看长度**，取值范围 -1 到 1，越接近 1 越相似。

向量数据库里存的就是文档片段的向量，检索就是把问题也编码成向量，然后找出与它夹角最小的若干个。

### 嵌入模型的选型

嵌入模型与对话用的语言模型是两类不同的模型，要分开选。

| 阵营 | 代表模型 |
|------|---------|
| 闭源 API | OpenAI text-embedding-3 系列、Google Gemini embedding、Voyage voyage-4 系列、阿里 text-embedding-v4 |
| 开源可自托管 | 智源 bge-m3（1024 维）、阿里 Qwen3-Embedding 系列、ChromaDB 默认自带的 all-MiniLM-L6-v2（384 维） |

选型看三件事：

- **语言**。all-MiniLM-L6-v2 主要用英文语料训练，中文文档要选多语言或中文模型，否则「怎么退款」和「如何退货」在它眼里未必相近。
  - 本章案例为了零配置可运行默认仍用它，预期输出一节会用真实数字展示英文模型处理中文的短板。
  - 案例也给出了两行代码换成多语言模型的开关。
- **维度**。常见 384、768、1024 乃至更高。使用相同数值精度时，维度越高，每个向量占用的空间越大。检索质量可以用本店标注的中文问题实测。
- **一致性**。见下面的警告。

MTEB 是嵌入模型的公认评测榜，选型时可以参考。

嵌入模型跑在哪里，是另一个独立的决定：

| | 本地模型（sentence-transformers） | 云端接口（OpenAI 兼容 `/embeddings`） |
|--|------------------------------|-----------------------------------|
| 中文效果 | 用同一批中文问题评估所选模型 | 用同一批问题比较服务提供的具体模型 |
| 成本 | 一次下载，之后免费，但吃 CPU 或 GPU | 按 Token 计费，通常远低于对话模型 |
| 数据 | 不出机器 | 文档全文要发给服务商 |
| 部署 | 要装依赖、下载几百 MB 到几 GB 的模型文件 | 零安装，改环境变量即可 |
| 适合 | 数据敏感、离线环境、调用量大 | 快速起步、中文效果优先、不想维护模型文件 |

本章案例的 `embedding.py` 同时支持三种方式：默认模型、本地多语言模型、云端接口，切换时其余脚本一行不改。云端接口走的是 OpenAI 兼容协议的 `/embeddings` 端点，[第二章](../02-setup/README.md)表里的服务商大多提供，模型名到各家的模型列表页查。

{% hint style="warning" %}
**建库和查询必须用同一个嵌入模型。** 不同模型的向量空间互不相通，换模型意味着重建整个向量数据库。本章案例把嵌入配置单独放在 `embedding.py`，四个脚本都从这里取，就是为了保证这一点。
{% endhint %}

### 向量检索是近似的

精确找出最近邻需要计算问题向量与库中每一个向量的距离，文档到了百万级就慢得无法接受。向量数据库因此普遍采用**近似最近邻（Approximate Nearest Neighbor，ANN）算法**，最常见的是 **HNSW（Hierarchical Navigable Small World）**。

HNSW 把向量组织成一张多层图，查询时从顶层粗略跳到目标区域，再逐层精搜。代价是用一点点召回率的损失，换取几个数量级的速度提升。

这意味着**向量检索不保证百分之百找到真正最相关的片段，「漏检」是 RAG 出错的来源之一**。后面讲混合检索和重排时，你会看到工程上如何补这个漏洞。

## 一条完整的 RAG 管线

- RAG 分**离线建索引**和**在线问答**两条链路。离线只在文档变化时运行，在线每次提问都执行。
- 最简 RAG 只有骨架：分块、编码、入库；向量检索、拼提示词、生成。
- 能上线的 RAG 把每个环节做厚：查询改写、混合检索、重排、引用校验。
- 评估要把**检索和生成分开测**，否则答错了不知道该修哪一边。

```text
离线：建索引（文档变化时运行）

┌──────────┐   ┌──────┐   ┌──────────────┐   ┌────────────┐
│ 原始文档 │──>│ 分块 │──>│ 嵌入模型编码 │──>│ 向量数据库 │
└──────────┘   └──────┘   └──────────────┘   └─────┬──────┘
                                                   │ 检索时两路都从库中取文档块
在线：问答（每次提问执行）                         │
                                                   v
┌──────────┐   ┌──────────┐   ┌──────────────┐      ┌──────────────┐
│ 用户问题 │──>│ 查询改写 │──>│ 向量检索     │      │ 关键词 BM25  │
└──────────┘   └──────────┘   └──────┬───────┘      └──────┬───────┘
                                     │                     │
                                     └──────────┬──────────┘
                                                v  两路排名
                                     ┌───────────────┐   ┌──────┐   ┌────────────┐
                                     │   RRF 融合    │──>│ 重排 │──>│ 拼装提示词 │
                                     └───────────────┘   └──────┘   └─────┬──────┘
                                                                          v
                                                         ┌──────────────┐   ┌──────────┐
                                                         │ 语言模型生成 │──>│ 引用校验 │
                                                         └──────────────┘   └──────────┘
```

下面按顺序讲每个环节解决什么问题。

### 分块

**分块决定了 RAG 上限的一半。** 文档必须切成小段再入库，因为检索的粒度就是块的粒度。

| 块大小 | 问题 |
|--------|------|
| 太大 | 一块里混着多个主题，命中后塞进提示词的无关内容多，既费 Token 又干扰模型 |
| 太小 | 一条规则被拆到两块里，检索到的是半句话，语义断裂 |

常见经验值：**每块 300 到 800 个 Token，相邻块重叠 10% 到 20%**。重叠是为了避免关键句正好卡在边界被切断。

比固定长度硬切更好的做法是**按语义边界切**。对结构清晰的制度文档，按标题切往往效果最好，每块天然是一个完整的条款或章节。本章案例就是按 Markdown 的二级标题切分，语料里的 `## ` 标题是分块的依据。

三种常用策略的对比：

| 策略 | 做法 | 适合 | 不适合 |
|------|------|------|--------|
| **按标题切** | 以 Markdown 标题、法条编号、FAQ 问题为边界 | 制度、法规、FAQ、技术文档这类结构清晰的文本 | 没有标题的长文，或一节长达几千字 |
| **固定长度加重叠** | 每 N 个 Token 切一块，相邻块重叠 10% 到 20% | 结构不明的长文、日志、转录稿；作为其他策略的兜底 | 会把一条规则切成两半，语义断裂 |
| **递归分割** | 先按段落切，超长的再按句切，仍超长再按字符切，直到每块不超过上限 | 通用场景，多数框架的默认策略 | 需要多一点实现，边界仍可能落在句中 |

固定长度加重叠的最小实现如下。这里按字符数切分。要遵守嵌入模型的 Token 上限，应改用该模型的分词器实测（见[第一章](../01-foundations/README.md)）：

```python
def chunk_fixed(text: str, size: int = 500, overlap: int = 80) -> list[str]:
    """固定长度切块，相邻块重叠 overlap 个字符，避免关键句正好卡在边界。"""
    assert 0 <= overlap < size, "overlap 必须小于 size，否则会原地打转"
    chunks, start = [], 0
    while start < len(text):
        end = start + size
        chunks.append(text[start:end])
        if end >= len(text):
            break
        start = end - overlap          # 下一块从上一块尾部往回退 overlap 个字符开始
    return [c.strip() for c in chunks if c.strip()]
```

递归分割在此基础上多一层判断：先用 `\n\n` 把文本切成段落，长度合格的段落直接成块；超长的段落再用句号、问号、分号切成句子并聚合到目标长度；仍然超长的句子最后交给 `chunk_fixed`。分隔符从「粗」到「细」依次尝试，所以叫递归。它的好处是尽量在自然边界上切，只有实在切不开时才硬切。

{% hint style="warning" %}
不管用哪种策略，**每块都要带上来源和章节标题写进 metadata**。切块时把标题拼进块正文开头也是常见做法，这样一块脱离上下文单独被检索到时，模型仍知道它属于哪一节。
{% endhint %}

### 元数据过滤

向量检索是在整个库里找最像的。但很多问题事先就知道答案只可能在某个范围里：顾客问的是这家店的规则，不是平台上另一家店的；问的是运费，不必去翻发货时效。**元数据过滤**让检索只在满足条件的块里比距离，既提高准确率，也避免不同店铺、不同商品线的规则互相串。

前提是建索引时把这些字段写进每块的 metadata。本章案例只写了 `source` 和 `section`，真实项目通常还会有店铺 id、商品线、生效日期、文档版本。查询时用 `where` 参数过滤：

```python
# 只在退换货政策这份文档里找
collection.query(
    query_texts=["运费谁承担"],
    n_results=4,
    where={"source": "return_policy.md"},
)

# 多条件：某家店铺、且属于售后或物流两类文档
collection.query(
    query_texts=["运费谁承担"],
    n_results=4,
    where={"$and": [{"shop_id": "shop-001"}, {"category": {"$in": ["after_sales", "shipping"]}}]},
)
```

ChromaDB 的 `where` 支持 `$eq`、`$ne`、`$gt`、`$gte`、`$lt`、`$lte`、`$in`、`$nin`，可以用 `$and`、`$or` 组合；`where_document={"$contains": "关键词"}` 则按块正文过滤。具体语法以官方文档为准，其他向量数据库都有等价能力。

多租户场景下，**按租户过滤不是可选优化，而是安全要求**：A 店的顾客不该检索到 B 店的内部规则。这个过滤要写在代码里，不能靠提示词。

### 混合检索：向量 + BM25

向量检索有一个明显的弱点：**不擅长精确匹配**。查产品型号「SKU-88213」、人名、专有缩写、法条编号时，语义模型可能把「88213」和「88231」看成差不多的东西，而关键词算法会精确命中。

| | 向量检索 | BM25 关键词检索 |
|--|---------|----------------|
| 原理 | 语义向量比距离 | 词频 × 逆文档频率 |
| 强项 | 懂同义、跨语言 | 精确词命中（型号、编号、人名、金额） |
| 弱项 | 精确词不敏感 | 完全不懂同义 |

两者互补，于是有了**混合检索**：同时跑向量检索和 BM25，再把两份排名融合。融合常用**倒数排名融合（Reciprocal Rank Fusion，RRF）**：每个文档的得分等于它在各个检索器中排名的倒数之和，公式里的常数 k 通常取 60。

```text
RRF 分数 = Σ 1 / (k + 该文档在检索器 i 中的排名)，k 通常取 60
```

RRF 的好处是**只看排名不看分数**，不用操心两个检索器的分数量纲不同，简单且鲁棒。

### 重排

重排（rerank）解决的是「召回了但排序不准」。

| | 嵌入检索（双塔） | 重排（交叉编码器） |
|--|----------------|------------------|
| 做法 | 文档和问题各自独立编码，再比距离 | 问题和候选文档拼在一起送进 cross-encoder，逐对判断 |
| 速度 | 快 | 慢 |
| 精度 | 粗 | 准 |

常见做法是**先用混合检索召回前 20 到 50 条，再用重排模型精排取前几条**。代表性的重排模型有 Cohere rerank v4、智源 bge-reranker-v2-m3、阿里 Qwen3-Reranker、Voyage rerank-2.5。

### 查询改写

查询改写发生在检索之前。用户的口语提问，比如「那个退钱的事儿怎么弄」，并不适合直接拿去检索。

可以让语言模型先把它改写成一个或几个更规范的检索式，比如「退款流程」「退款到账时间」，分别检索后合并结果。这一步用轻量档模型即可，成本很低。

下面是一个可以直接放进 `rag_qa.py` 的实现。改写用 JSON 模式返回列表（[第四章](../04-prompting/README.md)讲过，提示词里必须出现「JSON」这个词）；多路检索的结果按文档块 id 去重，保留首次出现的顺序：

```python
import json

REWRITE_PROMPT = """把用户的口语提问改写成 2 到 3 个适合检索知识库的简短检索式。
要求：去掉口语和情绪词，保留关键实体和意图，每条不超过 15 个字。
只输出 JSON，格式：{"queries": ["检索式一", "检索式二"]}"""


def rewrite(question: str) -> list[str]:
    response = client.chat.completions.create(
        model=MODEL,                      # 生产上换成轻量档模型，这一步不需要旗舰
        temperature=0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": REWRITE_PROMPT},
            {"role": "user", "content": question},
        ],
    )
    return json.loads(response.choices[0].message.content)["queries"]


def retrieve_multi(question: str, top_k: int = 4) -> list[dict]:
    """原问题加改写后的检索式各查一次，按块 id 去重合并。"""
    seen, merged = set(), []
    for q in [question] + rewrite(question):
        result = collection.query(query_texts=[q], n_results=top_k)
        for cid, doc, meta in zip(result["ids"][0], result["documents"][0], result["metadatas"][0]):
            if cid not in seen:
                seen.add(cid)
                merged.append({"text": doc, "source": meta["source"], "section": meta["section"]})
    return merged[: top_k * 2]           # 合并后仍要限制总量，否则提示词会膨胀
```

「那个退钱的事儿怎么弄」经这一步大约会变成 `["退款流程", "退款到账时间", "退货退款条件"]`。合并时除了简单去重，也可以把每路的排名交给前面讲的 RRF 融合，多个检索式就相当于多个检索器。

代价是多一次模型调用和几倍的检索量，所以**先用评估集确认改写确实提高了命中率再上线**，口语化不严重的场景未必需要它。

### 引用校验

引用校验发生在生成之后。即便提示词要求模型标注来源，它仍可能检索了 A 却引用了不存在的 B。工程上的做法：

1. 让模型以固定格式输出引用。
2. 用代码核对引用的文档名和章节是否真的在检索结果里。
3. 不在就打回或标记。

这是防止「看起来有出处、实际上瞎编」的最后一道闸。

参考实现如下。前提是 system prompt 要求模型按固定格式引用，本章案例用的是「每条单独一行，格式为【来源：文档名 - 章节】」，代码用正则把它们解析出来，与本次检索结果的 metadata 集合比对：

```python
import json
import re

CITATION = re.compile(r"【来源：([^\s】]+)\s*-\s*([^】]+)】")


def check_citations(answer: str, chunks: list[dict]) -> list[dict]:
    """核对回答里的每条引用是否真的来自本次检索结果。"""
    retrieved = {(c["source"], c["section"]) for c in chunks}
    report = []
    for source, section in CITATION.findall(answer):
        key = (source.strip(), section.strip())
        report.append({"source": key[0], "section": key[1], "valid": key in retrieved})
    return report


# 在 rag_qa.py 的 answer() 拿到回答之后调用：
# report = check_citations(text, chunks)
# print(json.dumps(report, ensure_ascii=False, indent=2))
# invalid = [r for r in report if not r["valid"]]
```

输出是一个固定结构的 JSON 列表，每项带 `valid` 字段。`valid` 为假的引用有两种处理：打回去让模型重答一次，并在提示词里指出「引用了不存在的来源」；或者照常返回回答，但在界面上把这条引用标成「引用无效」。回答里一条引用都没有也值得警告，多半是模型忘了规则。

练习 4 会让你把这段接进 `rag_qa.py`。

### 评估：检索和生成分开测

| 环节 | 指标 | 回答的问题 |
|------|------|-----------|
| 检索 | 召回率、命中率@k | 该找到的片段有没有出现在前 k 条里 |
| 生成 | 忠实度、答案相关性 | 回答是否只基于检索内容、有没有编造；是否切题 |

分开评估的价值在于定位问题。**RAG 答错了，你得知道是没检索到，还是检索到了但模型没用好，这两种情况的修法完全不同。** 评估的方法论在[第八章「评估与可观测性」](../08-evals-observability/README.md)展开。

检索环节最容易先测起来，因为不需要调用语言模型。**命中率@k** 的定义：一批问题各自标注「期望命中的章节」，检索前 k 条里包含期望章节就算命中，命中数除以问题数。下面这段保存为 `eval_retrieval.py` 放在案例目录下即可运行，评估集直接用章节标题当标注：

```python
from pathlib import Path

import chromadb

from embedding import get_embedding_function

HERE = Path(__file__).resolve().parent
collection = chromadb.PersistentClient(path=str(HERE / "chroma_db")).get_collection(
    "faq_docs", embedding_function=get_embedding_function()
)

EVAL_SET = [
    {"q": "鞋子穿了一次能退吗", "expect": "第二章 七天无理由退货"},
    {"q": "退款多久到账", "expect": "第五章 退款到账时效"},
    {"q": "退货运费谁承担", "expect": "第四章 运费承担"},
    {"q": "袜子能退吗", "expect": "第六章 不支持退货的商品"},
    {"q": "换货怎么操作", "expect": "第七章 换货流程"},
    {"q": "商品有质量问题怎么办", "expect": "第三章 质量问题退换"},
    {"q": "什么时候发货", "expect": "一、发货时效"},
    {"q": "怎么查快递", "expect": "二、如何查物流"},
    {"q": "物流两天没动了", "expect": "三、物流停滞怎么办"},
    {"q": "会员包邮吗", "expect": "五、会员发货权益"},
]


def hit_rate_at_k(k: int) -> float:
    hits = 0
    for case in EVAL_SET:
        result = collection.query(query_texts=[case["q"]], n_results=k)
        sections = [m["section"] for m in result["metadatas"][0]]
        hits += case["expect"] in sections
    return hits / len(EVAL_SET)


for k in (1, 3, 5):
    print(f"命中率@{k} = {hit_rate_at_k(k):.0%}")
```

十条问题算不上严谨的评估集，但已经足够把「换嵌入模型」「改分块」「加查询改写」这些改动的效果变成可比较的数字。第八章会讲评估集该怎么扩到几十上百条、怎么覆盖边界和对抗用例。

另一个常用指标是 **MRR（Mean Reciprocal Rank，平均倒数排名）**：每个问题取期望章节在结果里的排名的倒数（排第一得 1，排第二得 0.5，没出现得 0），再对所有问题取平均。它比命中率多考虑了「排得靠不靠前」。

评估最终回答时，先把其中的事实、期限和引用与原文逐项核对。大批量评估也可以让模型裁判初筛，再用人工标注检查它的判分。[第九章的换货案例](../09-final-project/README.md#本地模型实测)

#### 用同一批问题对照三种检索

> **演进注解 · 给混合检索留一个关键词基线**　早期 RAG 教程常只展示向量库返回的前几段。加入混合检索后，可以沿用同一份标注，分别给向量、关键词和融合排序打分，查清是哪一路找到了依据。

2026-12-08 用本章自带的 13 个片段、默认嵌入模型 all-MiniLM-L6-v2 和上面的 10 条问题复测。`Hit@3` 表示指定章节排进前三；每题只计一次。

| 方法 | 命中题数 | 「换货怎么操作」的目标章节排名 |
|---|---:|---:|
| 纯向量 | 2 / 10 | 10 |
| BM25（案例的中文按字切分） | 10 / 10 | 2 |
| RRF（向量与 BM25 等权融合） | 7 / 10 | 6 |

「换货怎么操作」的标注是《退换货政策》第七章。单看 BM25，它能进入发给模型的前三段；融合后却掉到第六。遇到这一类回答错误，先查目标章节的排名，再决定要改分词、嵌入模型、融合权重还是生成提示词。这十题来自同一份小知识库，换语料时要重新标注和测量。

复测时，把下面这段接在上例的 `eval_retrieval.py` 末尾，在 `06-rag/code/` 目录运行。两个脚本读取同一个索引。

```python
from hybrid_search import METAS, bm25_ranking, rrf_fuse, vector_ranking

hits = {"向量": 0, "BM25": 0, "RRF": 0}
for case in EVAL_SET:
    question, expected = case["q"], case["expect"]
    rankings = {
        "向量": vector_ranking(question)[:3],
        "BM25": bm25_ranking(question)[:3],
        "RRF": [row["idx"] for row in rrf_fuse(question, top_k=3)],
    }
    for method, indices in rankings.items():
        if any(METAS[i]["section"] == expected for i in indices):
            hits[method] += 1
print(hits, "总题数", len(EVAL_SET))
```

## 工程上的取舍

- 要不要用 RAG：文档少、问答频繁时，全文塞入加提示词缓存 可能更好。
- 向量数据库：学习用 ChromaDB，有 PostgreSQL 用 pgvector，大规模再上专用库。
- 距离度量：显式指定 cosine，`distances` 是距离不是相似度。
- 分块策略和 top-k 没有通用答案，用评估集调。
- 文档多了以后用稳定 id 加 `upsert` 做增量更新，换嵌入模型才全量重建。
- 成本大头在生成环节，top-k 和块大小直接决定每次问答的价格。

### 要不要用 RAG

RAG 是「大海捞针」的工具，不是万金油。

| 场景 | 选择 | 原因 |
|------|------|------|
| 文档总量几万 Token 以内、问答频繁 | **全文塞入 + 提示词缓存** | 没有检索漏召回的问题；旗舰模型上下文普遍到百万 Token，缓存读价约为正常输入价的十分之一 |
| 需要全局理解（如「总结整份合同」） | **长上下文** | RAG 只提供片段，很容易漏 |
| 文档几十万 Token 以上、问题只涉及局部、需频繁更新且必须溯源 | **RAG** | RAG 的主场 |

### 向量数据库的选择

| 阶段 | 选择 | 说明 |
|------|------|------|
| 学习、小规模 | **ChromaDB** | 纯本地运行、零配置、自带嵌入模型，`pip install` 后即用 |
| 已有 PostgreSQL | **pgvector** | 省掉一套新组件 |
| 大规模、高并发 | **Qdrant、Milvus** 或云厂商托管服务 | 专用向量数据库 |

原则：**先用最简单的能跑通，规模上来了再换**。向量数据库的接口都很相似，迁移成本不高。

### 距离度量

ChromaDB 建集合时默认用平方欧氏距离（l2），但嵌入模型的训练目标通常对应余弦相似度。两者在向量归一化之后排序一致，未归一化时可能有差异。

- 稳妥做法：建集合时显式指定 `configuration={"hnsw": {"space": "cosine"}}`，本章案例就是这么做的。
- 查询结果里的 **`distances` 是距离而不是相似度**。cosine 空间下距离等于 1 减去余弦相似度，**越小越相关**。

### 分块策略与检索数量

- 按标题切适合结构化文档。对长段落的非结构化文本，用「分块」一节的固定长度加重叠或递归分割。
- 检索取前几条（top-k）通常在 **3 到 8** 之间。太少会漏，太多会把无关内容带进提示词。
- 这两个参数没有通用答案，要用[第八章](../08-evals-observability/README.md)的评估集去调。

### 增量更新索引

本章案例的 `build_index.py` 每次先删掉集合再整体重建。文档只有两份时这最简单也最不容易出错，但文档到了几百份、几万块，每改一处就全量重跑既慢又贵，因为每一块都要重新过一遍嵌入模型。

增量更新的关键是**给每块一个稳定的 id**。案例里的 `chunk-{i}` 是按写入顺序编号的，文档一增删顺序就变，没法对应。两种常见做法：

| id 方案 | 例子 | 优点 | 注意 |
|--------|------|------|------|
| 文件名加章节序号 | `return_policy.md#3` | 直观，同一位置的块覆盖更新 | 章节增删会让后面的序号错位 |
| 内容哈希 | `sha1(source + text)[:16]` | 内容不变 id 不变，天然去重 | 内容改了会生成新 id，旧块要另外删 |

有了稳定 id，就可以用 `upsert` 代替 `add`：id 存在则更新，不存在则插入。某份文档改了，先按 `source` 删掉它的全部旧块，再把新块写入，别的文档不受影响：

```python
import hashlib


def chunk_id(source: str, text: str) -> str:
    return hashlib.sha1(f"{source}\n{text}".encode("utf-8")).hexdigest()[:16]


def reindex_document(collection, source: str, chunks: list[dict]) -> None:
    """只重建一份文档：删掉它的旧块，写入新块，其他文档不动。"""
    collection.delete(where={"source": source})
    collection.upsert(
        ids=[chunk_id(source, c["text"]) for c in chunks],
        documents=[c["text"] for c in chunks],
        metadatas=[{"source": source, "section": c["section"]} for c in chunks],
    )
```

再往前一步是**只重算变化的块**：先按哈希查出哪些 id 已经在库里，只对新出现的哈希调用嵌入模型。文档量大、改动频繁时这一步能省下绝大部分嵌入成本。

{% hint style="warning" %}
换嵌入模型时增量更新不适用，**必须全量重建**，因为旧块的向量和新模型的向量空间互不相通。把嵌入模型名也写进集合的 metadata，启动时核对一下，可以避免混用。
{% endhint %}

### 成本

- 嵌入模型的调用量：离线建索引时是文档总量，在线时是每个问题一次，都很便宜。
- **真正的成本在生成环节**：检索出的片段全部要作为输入 Token 计费，所以 top-k 和块大小直接决定每次问答的价格。
- system prompt 稳定放在前面，可以吃到提示词缓存的折扣。[第三章「为什么 API 长这样」](../03-llm-api/README.md)一节有完整解释。

## 实战案例：本地知识库问答

这个案例搭一个网店客服知识库：两份模拟文档（退换货政策和发货物流 FAQ），一个公共的嵌入模型配置，四个脚本依次演示嵌入相似度、建索引、带引用的问答和混合检索。

它完全独立于其他章节，只依赖当前目录下的文件。本节全部代码文件也放在本章的 `code/` 目录下，可直接运行。

| 文件 | 作用 | 调用 LLM |
|------|------|---------|
| `data/return_policy.md`、`data/shipping_faq.md` | 两份模拟语料，按 `## ` 分块 | |
| `embedding.py` | 公共嵌入模型配置，保证建库和查询用同一模型；支持默认模型、本地多语言模型、云端接口三种方式 | |
| `embeddings_intro.py` | 四句话编码后手算余弦相似度 | |
| `build_index.py` | 离线链路：分块 → 入库 ChromaDB | |
| `rag_qa.py` | 在线链路：检索 top-4 → 距离阈值兜底 → 拼提示词 → 带固定格式引用回答；附多轮追问改写 | 是 |
| `hybrid_search.py` | 向量 + 简易 BM25 + RRF 融合，三路排名对比 | |

### 准备

安装依赖，并按[第二章「环境准备」](../02-setup/README.md)配置三个环境变量：

```bash
pip install openai chromadb
```

{% hint style="warning" %}
首次运行会自动下载 ChromaDB 默认的嵌入模型 all-MiniLM-L6-v2，约 80MB，缓存到 `~/.cache/chroma/onnx_models/`，之后走本地缓存。网络受限时，可以先在能上网的机器上运行一次，再把这个目录复制过去。
{% endhint %}

默认模型在本章十道中文题里只有两题把目标章节排进前三。可以通过以下两种方式替换嵌入模型，重建索引后再跑同一批题。

- **本地多语言模型**：多装一个包，并在 `embedding.py` 里把 `LOCAL_MODEL` 填成多语言模型名。

```bash
pip install sentence-transformers
```

- **云端嵌入接口**：设置环境变量 `EMBED_MODEL`，走 OpenAI 兼容的 `/embeddings` 端点。地址和密钥默认沿用 `LLM_BASE_URL` 和 `LLM_API_KEY`，嵌入服务与对话服务不是同一家时再单独设 `EMBED_BASE_URL` 和 `EMBED_API_KEY`。

```bash
export EMBED_MODEL="text-embedding-3-small"    # 模型名以服务商的模型列表页为准
```

无论哪条路，换了模型都要重新运行 `build_index.py`。

仓库的 `06-rag/code/` 目录已有下列文件，`data/` 里的两份语料要保留 `## ` 二级标题，分块靠它们。

```text
06-rag/code/
├── data/
│   ├── return_policy.md
│   └── shipping_faq.md
├── embedding.py
├── embeddings_intro.py
├── build_index.py
├── rag_qa.py
└── hybrid_search.py
```

### 代码

**语料。** 两份模拟文档，仅供学习，但结构模仿了真实店铺的制度文本：政策按章条编号，FAQ 按问题分节。

{% code title="data/return_policy.md" %}
```text
# 退换货政策(模拟文档,仅供学习)

## 第一章 总则

第一条 为保障买家权益、规范售后流程,依据《消费者权益保护法》及本店服务承诺,制定本政策。

第二条 本政策适用于本店在网店平台销售的全部商品，买家在本店下单即视为知悉并接受本政策。

## 第二章 七天无理由退货

第三条 商品签收之日起 7 天内，买家可申请无理由退货，无需说明理由。

第四条 适用七天无理由退货的商品，须同时满足下列条件：
（一）商品本身、吊牌、包装、赠品、发票保持完整；
（二）商品未经使用、未经洗涤，不影响二次销售；
（三）鞋类、服饰仅可试穿，不得户外穿着或留有使用痕迹。

第五条 鞋子、衣物若已实际穿着使用（如鞋底磨损、沾染污渍），不再符合"不影响二次销售"的条件，不支持七天无理由退货，但因质量问题的按第三章处理。

## 第三章 质量问题退换

第六条 商品存在质量问题（如破损、功能失效、与描述不符）的，买家可在签收后 15 天内申请退货或换货。

第七条 因质量问题产生的退换货，买家可先提供照片或视频举证，客服核实后为其办理，无需承担任何费用。

第八条 质量问题换货的，本店在收到退回商品后 48 小时内寄出新品；库存不足时，经买家同意可改为退款。

## 第四章 运费承担

第九条 七天无理由退货的，退回商品的运费由买家承担；买家已购买运费险的，由保险按约定赔付。

第十条 因质量问题、发错货、漏发货等本店责任导致的退换货，往返运费均由本店承担。

## 第五章 退款到账时效

第十一条 本店在收到退回商品并验收通过后 48 小时内发起退款。

第十二条 退款原路退回，到账时效以支付渠道为准：
（一）平台余额、账户钱包：实时到账；
（二）银行卡、信用卡：一般 1 至 7 个工作日到账；
（三）遇节假日或银行系统结算延迟的，到账时间相应顺延。

## 第六章 不支持退货的商品

第十三条 下列商品在质量合格的情况下不支持七天无理由退货：
（一）贴身衣物、袜子、耳饰等因卫生原因不宜退货的商品；
（二）定制类商品（如刻字、改尺寸）；
（三）拆封后易影响人身安全或商品品质的食品、化妆品；
（四）在商品详情页已明确标注"不支持无理由退货"并经买家下单确认的商品。

## 第七章 换货流程

第十四条 换货流程如下：
（一）买家在订单页提交换货申请，选择换货原因并上传凭证；
（二）客服在 24 小时内审核，审核通过后告知退回地址；
（三）买家寄回原商品，并在申请中填写回寄单号；
（四）本店收到并验收通过后寄出新品，同步更新订单物流信息。

第十五条 同一订单同一商品原则上只支持一次换货；如换出的商品仍存在质量问题，可转为退货退款。
```
{% endcode %}

{% code title="data/shipping_faq.md" %}
```text
# 发货与物流 FAQ(模拟文档,仅供学习)

## 一、发货时效

现货商品在买家付款后 48 小时内发出（预售、定制商品以商品详情页标注的发货时间为准）。遇大促、节假日等订单高峰期，发货时间可能顺延 1 至 2 天，本店会在店铺公告中提前说明。付款成功后订单状态会由"待发货"变为"已发货"，并生成物流单号。

## 二、如何查物流

商品发出后，买家可在"我的订单 → 查看物流"中看到实时物流轨迹，也可复制物流单号到对应快递公司官网或小程序查询。若订单显示"已发货"但迟迟查不到轨迹，通常是快递揽收后尚未扫描上网，一般 12 至 24 小时内会更新，属于正常现象。

## 三、物流停滞怎么办

若物流轨迹连续 48 小时没有更新，或长时间停留在同一中转站，可能是快递中转积压或信息更新延迟。买家可先自行查询最新轨迹，若确认异常，联系本店客服，我们会代为向快递公司发起查件，一般 1 至 3 个工作日给出结果。如包裹确认丢失，本店按已发商品为买家补发或退款。

## 四、催单

如订单超过承诺发货时效仍未发货，买家可在订单页点击"提醒发货"，或直接联系在线客服催单。客服会核实库存与打包进度并优先安排发出。因缺货无法按时发货的，本店会主动联系买家，协商换货、等待或退款。

## 五、会员发货权益

本店会员享有以下发货相关权益：
- 全场包邮：普通订单满 99 元包邮，会员不限金额全场包邮；
- 优先发货：会员订单在仓库进入优先打包队列，通常比普通订单更早发出；
- 专属客服通道：会员咨询与催单享优先响应；
- 运费券：每月发放运费券，可用于退换货回寄或未达包邮门槛的订单。

## 六、签收异常处理

签收环节如出现异常，请按下列方式处理：
- 包裹外观明显破损：建议当场拒收或拍照留证后再签收，并第一时间联系客服；
- 少件、错发：签收后 48 小时内联系客服并提供开箱视频，核实后补发或退款；
- 快递显示"已签收"但本人未收到：请先查看代收点或门卫，仍未找到的联系客服，我们会协助向快递公司核实派送记录；
- 长期无人签收被退回：包裹退回本店后，可协商重新发货或办理退款。
```
{% endcode %}

**嵌入模型配置。** 四个脚本都从这个文件取嵌入函数，保证建库和查询用的是同一个模型。三种方式按优先级：

- 设置了环境变量 `EMBED_MODEL`：走 OpenAI 兼容的 `/embeddings` 接口，用 ChromaDB 自带的 `OpenAIEmbeddingFunction`，地址和密钥缺省回落到 LLM 的三个环境变量。参数名以 ChromaDB 官方文档为准。
- 常量 `LOCAL_MODEL` 填了 Hugging Face 模型名，比如 `BAAI/bge-m3` 或体积更小的 `paraphrase-multilingual-MiniLM-L12-v2`：本地多语言模型，代价是额外安装 `sentence-transformers` 并下载模型文件。
- 都没有：ChromaDB 默认的 all-MiniLM-L6-v2，零配置可跑。

{% code title="embedding.py" lineNumbers="true" %}
```python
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
```
{% endcode %}

**脚本一：嵌入相似度。** 不涉及数据库，只把四句话编码成向量，再手算余弦相似度。它让你直观看到「语义相近的句子向量也相近」，同时用一个英文句子探测模型的跨语言能力。

{% code title="embeddings_intro.py" lineNumbers="true" %}
```python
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
```
{% endcode %}

**脚本二：建索引（离线链路）。** 读取 `data/` 下的文档，按二级标题分块，写入本地持久化的 ChromaDB 集合。

集合显式指定余弦距离；每次运行先删除旧集合再重建，保证幂等。写入时 ChromaDB 会自动调用嵌入模型把每块文本向量化。

{% code title="build_index.py" lineNumbers="true" %}
```python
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
```
{% endcode %}

**脚本三：RAG 问答（在线链路）。** 这是最接近真实应用的一段。每个问题先做向量检索取前四块，把它们连同来源标注拼进提示词，再让模型在「只根据资料回答、末尾按固定格式列出引用、没有就说没有」三条规则约束下作答。

比最简版本多了两处工程处理：

- **距离阈值兜底**。检索结果带着距离一起返回并打印。最相关的一块距离都超过 `MAX_DISTANCE`，表示本次检索的证据较弱，直接返回固定话术，省一次模型调用，也不给模型面对空资料硬答的机会。阈值必须按你用的嵌入模型实测：把一批有答案和没答案的问题各跑一遍，看打印出来的距离，在两组之间取值。本例使用余弦距离，阈值默认为 1.0，最近距离大于 1.0 时也会被拦下。用环境变量 `RAG_MAX_DISTANCE` 调整。[Chroma 距离定义](https://docs.trychroma.com/docs/collections/configure)
- **多轮追问改写**。`answer()` 接受对话历史。顾客先问「鞋子能退吗」再追问「多久到账」，第二句单独拿去检索什么都找不到。`standalone_question` 先让模型把追问改写成「鞋子退货后退款多久到账」这样的独立问题，检索用改写后的，回答仍针对原问题。主程序没有传历史，这个函数走的是直通分支。

第三个问题「支持货到付款吗」是故意设计的，知识库里没有这条，用来检验模型是否老实承认。开启阈值后它会被兜底拦下；未开启时则考验模型是否遵守规则。

{% code title="rag_qa.py" lineNumbers="true" %}
```python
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
# 各跑一遍，看打印出来的距离，在两组之间取一个值。大于默认阈值 1.0 也会被拦下。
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
```
{% endcode %}

**脚本四：混合检索。** 从集合里取出全部文档块，用一个不依赖第三方库的简易 BM25 建关键词索引，再和向量检索的排名做 RRF 融合。BM25 的分词在这里极简处理，英文按词、中文逐字，生产环境应该换成 jieba 这类专业分词器。

两个查询一个偏语义、一个含精确词「99 元」，分别打印纯向量、纯 BM25 和融合后的前三名，让你看清两路检索各自的长短。

{% code title="hybrid_search.py" lineNumbers="true" %}
```python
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
```
{% endcode %}

### 运行

四个脚本按顺序执行。第二步会在当前目录生成 `chroma_db/` 文件夹，第三、四步依赖它。

```bash
cd 06-rag/code     # 从仓库根目录运行
pip install openai chromadb
python embeddings_intro.py
python build_index.py
python rag_qa.py
python hybrid_search.py
```

### 预期输出

下面的输出分两组。第一组是默认嵌入模型 all-MiniLM-L6-v2 的真实结果，第二组是把 `embedding.py` 里的常量改成 `paraphrase-multilingual-MiniLM-L12-v2` 之后的真实结果。

两组放在一起看，比任何一段解释都更能说明「**嵌入模型要选对语言**」这件事。

#### 第一组：默认模型 all-MiniLM-L6-v2

**嵌入相似度。** 同义改写得到 0.985 没有问题，但英文同义句只有 0.075，比无关的天气句还低。这个模型不认识中文和英文之间的语义对应，它给中文句子的向量更多取决于字面。

```text
每个句子被编码成 384 维向量

相似度 0.985 ：「客户想要申请退款」vs「用户希望退货并拿回钱」
相似度 0.357 ：「客户想要申请退款」vs「今天天气真不错」
相似度 0.075 ：「客户想要申请退款」vs「How do I get a refund?」
```

**建索引。** 切出 13 块，这一步与模型无关。但试检索的结果暴露了问题：问「鞋子穿了一次能退吗」，默认模型把发货时效和查物流排在最前，与退货有关的两章一个都没进前二。

```text
return_policy.md: 切出 7 块
shipping_faq.md: 切出 6 块

索引建立完成：共 13 块，存储于 /path/to/rag-demo/chroma_db

试检索「鞋子穿了一次能退吗？」，最相关的 2 块：
  [shipping_faq.md - 一、发货时效] 距离 0.467  ## 一、发货时效

现货商品在买家付款后 48 小时内发出（预售、定制商品以商...
  [shipping_faq.md - 二、如何查物流] 距离 0.493  ## 二、如何查物流

商品发出后，买家可在"我的订单 → 查看物流"中看到实时...
```

**混合检索。** 三路排名并排打印，问题看得更清楚。对「鞋子穿过了想退货怎么办」，纯 BM25 靠「鞋」「退」「货」几个字精确命中了第二章，纯向量却给出三条物流条目。

融合之后向量那一路的噪声被带了进来，第二章仍然没有进前三。

这不是 RRF 的错。**融合只能取长补短，前提是至少有一路是可靠的信号**，而这里向量那一路在中文上接近随机。

```text
============================================================
查询：鞋子穿过了想退货怎么办
============================================================

[纯向量] top3：
  shipping_faq.md / 四、催单
  shipping_faq.md / 二、如何查物流
  shipping_faq.md / 一、发货时效

[纯 BM25] top3：
  return_policy.md / 第二章 七天无理由退货
  shipping_faq.md / 三、物流停滞怎么办
  return_policy.md / 第七章 换货流程

[混合 RRF] top3：
  shipping_faq.md / 四、催单  (融合分 0.0323)
  shipping_faq.md / 三、物流停滞怎么办  (融合分 0.0323)
  return_policy.md / 第六章 不支持退货的商品  (融合分 0.0315)
```

#### 第二组：多语言模型 paraphrase-multilingual-MiniLM-L12-v2

把 `embedding.py` 的 `LOCAL_MODEL` 改成 `"paraphrase-multilingual-MiniLM-L12-v2"`，执行 `pip install sentence-transformers`，重新运行 `build_index.py`，再跑其余脚本。首次运行会下载约 470MB 的模型文件。

**嵌入相似度。** 同样是 384 维，相似度的格局完全变了：英文同义句升到 0.616，无关句降成负数。

```text
每个句子被编码成 384 维向量

相似度 0.811 ：「客户想要申请退款」vs「用户希望退货并拿回钱」
相似度 -0.134 ：「客户想要申请退款」vs「今天天气真不错」
相似度 0.616 ：「客户想要申请退款」vs「How do I get a refund?」
```

**建索引与问答。** 试检索直接命中「七天无理由退货」与「不支持退货的商品」两章。问答脚本为第一个问题检索到的四块全部来自退换货政策，涵盖退货条件、到账时效和运费承担，模型据此就能给出完整回答。

```text
试检索「鞋子穿了一次能退吗？」，最相关的 2 块：
  [return_policy.md - 第二章 七天无理由退货] 距离 0.599  ## 第二章 七天无理由退货
  ...
  [return_policy.md - 第六章 不支持退货的商品] 距离 0.642  ## 第六章 不支持退货的商品
  ...

============================================================
问：鞋子穿了一次能退吗？退款多久到账？
============================================================
检索到的资料块：
  - return_policy.md / 第二章 七天无理由退货  (距离 ...)
  - return_policy.md / 第五章 退款到账时效  (距离 ...)
  - return_policy.md / 第四章 运费承担  (距离 ...)
  - return_policy.md / 第六章 不支持退货的商品  (距离 ...)

鞋子如果只是试穿、没有户外穿着或留下使用痕迹，签收 7 天内可以无理由退货；
若已实际穿着（鞋底磨损、沾染污渍），就不再符合无理由退货条件，除非是质量问题。
退款在本店收到退回商品并验收通过后 48 小时内发起，平台余额实时到账，
银行卡一般 1 至 7 个工作日。

【来源：return_policy.md - 第二章 七天无理由退货】
【来源：return_policy.md - 第五章 退款到账时效】
```

回答的文字随模型不同而变化，但结构应该一致：基于检索片段作答，末尾每行一条固定格式的引用。距离的具体数值随模型而变，这里省略。

第三个问题「支持货到付款吗」在知识库里没有答案。默认阈值下检索照样会返回四块最接近的内容，这时考验的是模型是否遵守「没有就说没有」的规则，**合格的回答是一句「知识库中没有找到相关规定」**。对比前两个问题打印出的距离，你会发现这个问题的最近距离明显更大，把 `RAG_MAX_DISTANCE` 设在两组之间，它就会被代码直接拦下，不再消耗模型调用。

**混合检索。** 多语言模型下两路信号都可靠，融合排名把第二章稳稳放在第一位。对含精确数字的「满 99 元包邮吗」，三路都把会员发货权益排在第一，融合分也最高。

```text
============================================================
查询：鞋子穿过了想退货怎么办
============================================================

[纯向量] top3：
  return_policy.md / 第二章 七天无理由退货
  return_policy.md / 第六章 不支持退货的商品
  return_policy.md / 第五章 退款到账时效

[纯 BM25] top3：
  return_policy.md / 第二章 七天无理由退货
  shipping_faq.md / 三、物流停滞怎么办
  return_policy.md / 第七章 换货流程

[混合 RRF] top3：
  return_policy.md / 第二章 七天无理由退货  (融合分 0.0333)
  return_policy.md / 第六章 不支持退货的商品  (融合分 0.0323)
  return_policy.md / 第七章 换货流程  (融合分 0.0318)

============================================================
查询：满 99 元包邮吗
============================================================

[纯向量] top3：
  shipping_faq.md / 五、会员发货权益
  return_policy.md / 第五章 退款到账时效
  return_policy.md / 第二章 七天无理由退货

[纯 BM25] top3：
  shipping_faq.md / 五、会员发货权益
  return_policy.md / 第二章 七天无理由退货
  shipping_faq.md / 六、签收异常处理

[混合 RRF] top3：
  shipping_faq.md / 五、会员发货权益  (融合分 0.0333)
  return_policy.md / 第二章 七天无理由退货  (融合分 0.0325)
  return_policy.md / 第五章 退款到账时效  (融合分 0.0320)
```

#### 两组对照的结论

| | all-MiniLM-L6-v2（英文为主） | paraphrase-multilingual-MiniLM-L12-v2 |
|--|---------------------------|-------------------------------------|
| 维度 | 384 | 384 |
| 模型大小 | 约 80MB | 约 470MB |
| 中英同义句相似度 | 0.075（低于无关句） | 0.616 |
| 「鞋子穿了一次能退吗」top-2 | 两条物流条目 | 两章退货政策 |
| 混合检索是否救得回来 | 不能，向量一路接近随机 | 能，两路都可靠 |

**RAG 出问题，先怀疑嵌入模型和语料语言是否匹配，再去调 top-k、分块和提示词。** [第八章](../08-evals-observability/README.md)会教你用评估集把这类判断变成可重复的数字，而不是靠肉眼看几个例子。

## 速查

**管线两条链路**

| 链路 | 步骤 | 何时运行 |
|------|------|---------|
| 离线建索引 | 读文档 → 分块 → 嵌入编码 → 入向量数据库 | 文档变化时 |
| 在线问答 | 查询改写 → 向量检索 + BM25 → RRF 融合 → 重排 → 拼提示词 → 生成 → 引用校验 | 每次提问 |

**三条路怎么选**：补会变的事实选 RAG；改说话方式或能力选微调；临时少量信息直接写进提示词。

**参数经验值**

| 参数 | 经验值 |
|------|--------|
| 块大小 | 300 到 800 Token |
| 块重叠 | 10% 到 20% |
| 结构化文档分块 | 按标题切 |
| top-k | 3 到 8 |
| 混合检索召回 | 前 20 到 50 条，再重排取前几条 |
| RRF 常数 k | 60 |
| 全文塞入的阈值 | 文档总量几万 Token 以内且问答频繁 |

**分块策略**：结构化文档按标题切 · 无结构长文用固定长度加重叠 · 通用场景用递归分割（段落 → 句子 → 字符）· 每块 metadata 带来源和章节

**嵌入模型三个检查项**：语言（中文语料选多语言或中文模型）· 维度（384 / 768 / 1024）· 一致性（建库和查询同一模型，换模型重建库）

**嵌入模型跑在哪**：本地（数据不出机器、要装依赖）· 云端 `/embeddings`（零安装、中文好、数据出境）· 案例用 `EMBED_MODEL` / `EMBED_BASE_URL` / `EMBED_API_KEY` 切换

**上线前四件事**

| 事项 | 做法 |
|------|------|
| 元数据过滤 | 建索引时写 `shop_id`、`category` 等字段，查询时 `where={...}`；多租户下是安全要求 |
| 增量更新 | 稳定 id（`文件名#序号` 或内容哈希）+ `upsert`；改了哪份文档就 `delete(where={"source": ...})` 再写入 |
| 距离阈值兜底 | 最近距离超过阈值直接回固定话术；阈值按嵌入模型实测，在有答案和没答案两组距离之间取值 |
| 引用校验 | 提示词规定格式【来源：文档名 - 章节】，正则解析后与检索结果 metadata 比对，无效引用打回或标记 |

**查询改写**：轻量档模型 + JSON 模式，口语问题改成 2 到 3 个检索式，各查一次按块 id 去重合并；多轮追问先改写成独立问题再检索

**ChromaDB 要点**

| 项 | 做法 |
|----|------|
| 距离度量 | 建集合时显式 `configuration={"hnsw": {"space": "cosine"}}` |
| `distances` 含义 | 距离，cosine 空间下 = 1 − 余弦相似度，越小越相关 |
| 默认嵌入模型 | all-MiniLM-L6-v2，384 维，约 80MB，英文为主 |
| 缓存路径 | `~/.cache/chroma/onnx_models/` |
| 幂等重建 | 先 `delete_collection` 再 `create_collection` |

**评估指标**

| 环节 | 指标 | 怎么算 |
|------|------|--------|
| 检索 | 命中率@k | 前 k 条里含期望章节的问题数 ÷ 问题总数 |
| 检索 | MRR | 期望章节排名的倒数取平均，没出现算 0 |
| 生成 | 忠实度、答案相关性 | 模型裁判打分，见第八章 |

**排错顺序**：嵌入模型与语料语言是否匹配 → 是否检索到（召回） → 检索到了模型有没有用好（忠实度） → 再调 top-k、分块、提示词

## 练习

1. 往 `data/` 里加一篇你自己写的文档，任何主题都行，重跑 `build_index.py` 和 `rag_qa.py`，验证新知识能否被问出来。
2. 把 `rag_qa.py` 里的 `top_k` 从 4 分别改成 1 和 10，观察回答质量和输入 Token 数的变化，体会检索数量与成本的关系。
3. 问一个知识库里没有的问题，看模型是否老实说「没有找到」。如果它编了，修改 system prompt 直到它不编，记录你改了什么。
4. 给 `rag_qa.py` 加一步引用校验：解析模型回答末尾的引用，核对每个「文档名 - 章节」是否出现在本次检索结果里，不在的打印警告。
5. 把 `hybrid_search.py` 的分词换成 jieba，对比中文查询下 BM25 排名的变化。

## 自检

1. 向量检索为什么不保证找到真正最近的片段？HNSW 用什么换来了速度？
2. 分块太大和太小各有什么问题？重叠是为了防止什么？
3. 查「第十二条」这样的精确匹配，为什么纯向量可能不如 BM25？混合检索是怎么融合两者的？
4. 建库用了 A 模型，查询时换成 B 模型会发生什么？为什么？
5. 文档只有两万 Token，问答很频繁，你会用 RAG 还是全文塞入？依据是什么？
6. RAG 答错了，你怎么判断是没检索到，还是检索到了但模型没用好？两种情况分别怎么修？
