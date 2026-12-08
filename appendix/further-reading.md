# 延伸阅读

这里列出的材料按章节顺序排列，都是正文里提到过或值得在读完对应章节后接着读的一手资料。涉及具体版本变化时同时给出修订日期或迁移指南。

## 按本书进度选读微软课程

[AI Agents for Beginners 中文入口](https://github.com/microsoft/ai-agents-for-beginners/blob/main/translations/zh-CN/README.md) 提供课程导览。下面按本书客服项目遇到的问题选课，每读一项就回到本地代码验证一次。

| 本书进度 | 到微软课程看什么 | 带回客服项目的练习 |
|---|---|---|
| 第五章，能执行第一个工具 | [第 4 课：工具使用](https://github.com/microsoft/ai-agents-for-beginners/tree/main/04-tool-use) · [第 7 课：规划](https://github.com/microsoft/ai-agents-for-beginners/tree/main/07-planning-design) | 对比订单存在、查无此单两种返回，标出 Agent 从哪一步开始改变行动 |
| 第六章，能检索政策 | [第 5 课：Agentic RAG](https://github.com/microsoft/ai-agents-for-beginners/tree/main/05-agentic-rag) | 对比固定检索与按需调用检索工具的查询次数、命中条款和延迟 |
| 第五、九章，能多轮追问 | [第 12 课：上下文工程](https://github.com/microsoft/ai-agents-for-beginners/tree/main/12-context-engineering) · [第 13 课：记忆](https://github.com/microsoft/ai-agents-for-beginners/tree/main/13-agent-memory) | 找出必须保留的订单号和待确认事项，再决定哪些过期信息应重新查询 |
| 第八、九章，准备验收 | [第 6 课：可信 Agent](https://github.com/microsoft/ai-agents-for-beginners/tree/main/06-building-trustworthy-agents) · [第 10 课：生产实践](https://github.com/microsoft/ai-agents-for-beginners/tree/main/10-ai-agents-production) | 为一次错误判定留下输入、工具实参、返回结果和预期结论，作为回归用例 |
| 手写循环已跑通，希望学习框架 | [第 14 课：Microsoft Agent Framework](https://github.com/microsoft/ai-agents-for-beginners/tree/main/14-microsoft-agent-framework) | 选一条只读订单任务，用框架实现后，复用第九章同一套验收条件 |

> **演进注解 · 微软的框架示例**　早期微软教程常见 Semantic Kernel 的插件和 AutoGen 的多 Agent 对话。微软现在提供到 Microsoft Agent Framework 的迁移指南，框架支持单个 Agent 与显式工作流。读旧示例时先认出工具、状态和执行顺序，再对照新 API；本书已有的手写循环可以作为行为基线。[框架概览](https://learn.microsoft.com/en-us/agent-framework/overview/) · [官方迁移指南](https://learn.microsoft.com/en-us/agent-framework/migration-guide/)

## 基础与 API

- Vaswani 等，《Attention Is All You Need》，Transformer 的原始论文。https://arxiv.org/abs/1706.03762
- Sennrich 等，《Neural Machine Translation of Rare Words with Subword Units》，字节对编码（BPE）用于分词的原始论文，[第一章](../01-foundations/README.md)和[第三章](../03-llm-api/README.md)讲分词器的出处。https://arxiv.org/abs/1508.07909
- OpenAI 的在线分词器，输入一段文字即可看到它被切成哪些 Token，只对 OpenAI 自家模型准确。https://platform.openai.com/tokenizer
- OpenAI 提示词缓存指南，命中条件、最短前缀与计费规则。https://developers.openai.com/api/docs/guides/prompt-caching
- OpenAI 平台文档中的模型列表与价格页，[第一章](../01-foundations/README.md)讲的家族与档次以此为准。https://developers.openai.com/api/docs/models
- OpenAI Chat Completions 接口参考，[第三章](../03-llm-api/README.md)所有参数的权威说明。https://developers.openai.com/api/docs/api-reference/chat/create
- OpenAI 从 Chat Completions 迁移到 Responses API 的指南，第三章对照小节的出处。https://developers.openai.com/api/docs/guides/migrate-to-responses
- openai-python 仓库的 helpers 文档，`parse()` 与结构化输出辅助函数的说明。https://github.com/openai/openai-python/blob/main/helpers.md

## 提示词与结构化输出

- OpenAI 结构化输出指南，`json_schema` 与 strict 模式的规则。https://developers.openai.com/api/docs/guides/structured-outputs
- Anthropic 的提示词工程文档，虽然面向 Claude，但原则通用。https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/overview

## Agent

- Anthropic，《Building effective agents》，讨论工作流与 Agent 的边界，以及几种常见模式。https://www.anthropic.com/engineering/building-effective-agents
- Anthropic，《Effective context engineering for AI agents》，上下文管理的工程实践。https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents
- Anthropic，《Writing effective tools for agents》，工具设计的经验。https://www.anthropic.com/engineering/writing-tools-for-agents
- Yao 等，《ReAct: Synergizing Reasoning and Acting in Language Models》。https://arxiv.org/abs/2210.03629
- OpenAI 函数调用指南。https://developers.openai.com/api/docs/guides/function-calling

## 检索增强生成

- Lewis 等，《Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks》，RAG 的原始论文。https://arxiv.org/abs/2005.11401
- Robertson 与 Zaragoza，《The Probabilistic Relevance Framework: BM25 and Beyond》，BM25 算法的权威综述，[第六章](../06-rag/README.md)混合检索一节的关键词那一路。
- Cormack、Clarke 与 Buettcher，《Reciprocal Rank Fusion outperforms Condorcet and individual Rank Learning Methods》（SIGIR 2009），倒数排名融合（RRF）的原始论文。
- Malkov 与 Yashunin，《Efficient and robust approximate nearest neighbor search using Hierarchical Navigable Small World graphs》，HNSW 算法的原始论文。https://arxiv.org/abs/1603.09320
- Chroma 官方文档。https://docs.trychroma.com
- MTEB 榜单，比较嵌入模型效果的常用参考。https://huggingface.co/spaces/mteb/leaderboard

## MCP

- 本书使用的 MCP 修订版及后续版本入口。[2026-07-28 规范](https://modelcontextprotocol.io/specification/2026-07-28) · [当前规范](https://modelcontextprotocol.io/specification/latest)
- MCP 规范变更记录，了解各修订版之间的差异。https://modelcontextprotocol.io/specification/latest/changelog
- MCP 安全最佳实践。https://modelcontextprotocol.io/specification/latest/basic/security_best_practices
- MCP 官方 Python SDK 文档。https://py.sdk.modelcontextprotocol.io
- Invariant Labs 关于工具投毒攻击的分析。https://invariantlabs.ai/blog/mcp-security-notification-tool-poisoning-attacks

## 评估与可观测性

- Zheng 等，《Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena》，系统讨论用模型做裁判的偏差。https://arxiv.org/abs/2306.05685
- Wang 等，《Large Language Models are not Fair Evaluators》，位置偏差的实证。https://arxiv.org/abs/2305.17926
- Anthropic，《How we built our multi-agent research system》，其中有一节专门讲 Agent 的评估。https://www.anthropic.com/engineering/multi-agent-research-system
- OpenTelemetry 生成式 AI 语义约定。https://github.com/open-telemetry/semantic-conventions-genai
- Langfuse 文档，开源可自托管的可观测性平台。https://langfuse.com/docs

## 工具与库

- OpenAI 兼容的多模型聚合与统一层：OpenRouter（https://openrouter.ai/docs）、LiteLLM（https://docs.litellm.ai）。
- FastAPI 文档。https://fastapi.tiangolo.com
- Ollama 的兼容端点与支持字段。[OpenAI 兼容性说明](https://docs.ollama.com/api/openai-compatibility)

## 中文资料

- DeepSeek API 文档，含价格页与 OpenAI 兼容说明，[第二章](../02-setup/README.md)配置一的出处。https://api-docs.deepseek.com
- 阿里云百炼（通义千问）模型列表与 OpenAI 兼容模式说明。https://help.aliyun.com/zh/model-studio/models
- 智谱开放平台文档，含免费档模型说明。https://docs.bigmodel.cn
- 硅基流动模型广场，国内以开源模型为主的聚合平台。https://cloud.siliconflow.cn/models
- FlagEmbedding 仓库，BGE 系列中文嵌入与重排模型的官方实现和使用说明。https://github.com/FlagOpen/FlagEmbedding
- C-MTEB 中文嵌入榜单，在 MTEB 榜单页把语言筛选为 Chinese 即可查看，[第一章](../01-foundations/README.md)选嵌入模型一节的参考。https://huggingface.co/spaces/mteb/leaderboard
