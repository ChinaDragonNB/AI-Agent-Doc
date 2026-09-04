# 延伸阅读

这里列出的材料按章节顺序排列，都是正文里提到过或值得在读完对应章节后接着读的一手资料。规范类文档随版本更新，链接指向的是当前版本入口。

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

- MCP 规范当前版本。https://modelcontextprotocol.io/specification/latest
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
- Ollama 的 OpenAI 兼容说明。https://docs.ollama.com/openai

## 中文资料

- DeepSeek API 文档，含价格页与 OpenAI 兼容说明，[第二章](../02-setup/README.md)配置一的出处。https://api-docs.deepseek.com
- 阿里云百炼（通义千问）模型列表与 OpenAI 兼容模式说明。https://help.aliyun.com/zh/model-studio/models
- 智谱开放平台文档，含免费档模型说明。https://docs.bigmodel.cn
- 硅基流动模型广场，国内以开源模型为主的聚合平台。https://cloud.siliconflow.cn/models
- FlagEmbedding 仓库，BGE 系列中文嵌入与重排模型的官方实现和使用说明。https://github.com/FlagOpen/FlagEmbedding
- C-MTEB 中文嵌入榜单，在 MTEB 榜单页把语言筛选为 Chinese 即可查看，[第一章](../01-foundations/README.md)选嵌入模型一节的参考。https://huggingface.co/spaces/mteb/leaderboard
