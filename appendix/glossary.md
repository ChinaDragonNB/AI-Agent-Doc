# 术语表

这份术语表只做一件事：给全书出现过的术语一句话定义，并指出它在正文里被讲解的位置。原理、由来和取舍都在对应章节里，这里不重复。条目按主题分组，同一组内大致按正文出现的先后排列。

## 模型与推理

- **大语言模型（Large Language Model, LLM）** — 用海量文本训练、能按上下文生成文字的模型，是 Agent 的决策核心。见[第一章「给语言模型定位」](../01-foundations/README.md)。
- **推理模型（Reasoning Model）** — 在生成最终答案前使用推理预算的模型。部分型号允许调节预算，能否关闭、会返回哪些字段取决于接口。见[第一章「给语言模型定位」](../01-foundations/README.md)。
- **视觉语言模型（Vision Language Model, VLM）** — 能同时理解图片和文字输入的多模态模型。见[第一章「模型不止一种」](../01-foundations/README.md)。
- **嵌入模型（Embedding Model）** — 把文本变成语义向量的模型，是检索系统的地基，与生成文字的模型是两类东西。见[第六章「嵌入与向量检索」](../06-rag/README.md)。
- **重排模型（Rerank Model）** — 把查询和候选文档放在一起打分、给检索结果做二次精排的模型。见[第六章「一条完整的 RAG 管线」](../06-rag/README.md)。
- **混合专家（Mixture of Experts, MoE）** — 总参数量很大、但每次推理只激活其中一部分的架构，用来兼顾能力与速度。见[第一章「给语言模型定位」](../01-foundations/README.md)。
- **蒸馏（Distillation）** — 用大模型的输出去训练小模型，让小模型以低得多的成本接近大模型的能力。见[第一章「给语言模型定位」](../01-foundations/README.md)。
- **规模定律（Scaling Law）** — 模型能力随参数量、数据量和算力增长而可预测地提升的经验规律。见[第一章「给语言模型定位」](../01-foundations/README.md)。
- **扩散模型（Diffusion Model）** — 从随机噪声逐步去噪生成图像或视频的技术，与语言模型的逐字生成完全不同。见[第一章「模型不止一种」](../01-foundations/README.md)。
- **Transformer 与注意力（Attention）** — 现代大模型的底层架构，生成每个词时动态决定该关注上文的哪些部分。见[第三章「为什么 API 长这样」](../03-llm-api/README.md)。
- **预填充与解码（Prefill / Decode）** — 处理输入的并行阶段和逐字生成输出的串行阶段，解释了输出为什么比输入贵。见[第三章「为什么 API 长这样」](../03-llm-api/README.md)。
- **键值缓存（Key-Value Cache, KV Cache）** — 推理时缓存已经算过的注意力中间结果以避免重算，是提示词缓存的物理基础。见[第三章「为什么 API 长这样」](../03-llm-api/README.md)。
- **幻觉（Hallucination）** — 模型自信地编造不存在的事实，是生成机制的内生现象，只能约束不能根除。见[第三章「为什么 API 长这样」](../03-llm-api/README.md)。

## Token 与参数

- **词元（Token）** — 模型处理文本的最小单位，不等于字也不等于词，计费、上下文长度和输出上限都以它计。见[第一章「Token：模型的计量单位」](../01-foundations/README.md)。
- **分词器与字节对编码（Tokenizer / Byte Pair Encoding, BPE）** — 把文本切成 Token 的规则和主流算法，各家模型不通用。见[第三章「为什么 API 长这样」](../03-llm-api/README.md)。
- **上下文窗口（Context Window）** — 一次请求中输入加输出的 Token 总上限，旗舰模型已普遍达到百万级。见[第一章「Token：模型的计量单位」](../01-foundations/README.md)。
- **提示词缓存（Prompt Caching）** — 服务端复用相同前缀的计算结果，命中部分按远低于正常输入价计费。见[第三章「为什么 API 长这样」](../03-llm-api/README.md)。
- **采样与温度（Sampling / Temperature）** — 从概率分布中抽取下一个 Token 的过程，以及控制这个过程随机程度的参数。见[第一章「调用参数」](../01-foundations/README.md)。
- **核采样（Nucleus Sampling, top_p）** — 只在累计概率达到阈值的候选集合里抽样，是另一种控制随机性的参数。见[第一章「调用参数」](../01-foundations/README.md)。
- **推理强度（reasoning_effort）** — 控制推理模型思考多少的参数，取值按模型支持的档位而不同。见[第一章「调用参数」](../01-foundations/README.md)。
- **输出上限（max_tokens / max_completion_tokens）** — 单次生成的 Token 上限。早期 Chat Completions 常用前者；OpenAI Chat Completions 用后者，Responses 用 max_output_tokens，推理 Token 也会占预算。见[第一章「调用参数」](../01-foundations/README.md)与[第三章「工程上的取舍」](../03-llm-api/README.md)。
- **停止原因（finish_reason）** — 返回里说明模型为什么停下的字段：`stop` 正常结束、`length` 被上限截断、`tool_calls` 请求调用工具、`content_filter` 触发过滤。生产代码必须检查 `length`。见[第一章「调用参数」](../01-foundations/README.md)。
- **流式增量（chunk / delta）** — 流式输出时服务端分片推送的每一小段，`delta.content` 是本片新增的文字，`finish_reason` 只在最后一片出现。见[第三章「一次调用长什么样」](../03-llm-api/README.md)。
- **速率限制（Rate Limit, RPM / TPM）** — 服务商对每分钟请求数和每分钟 Token 数的上限，撞上返回 429，新账户通常更低。见[第一章「算一笔账」](../01-foundations/README.md)与[第三章「SDK 之下是 HTTP」](../03-llm-api/README.md)。
- **首字延迟与生成速度（Time To First Token, TTFT / Tokens Per Second, TPS）** — 多久出现第一个字与每秒生成多少字，是两个独立的体验指标。见[第三章「SDK 之下是 HTTP」](../03-llm-api/README.md)。

## 提示词与输出

- **系统、用户与助手消息（System / User / Assistant）** — 对话接口的三种消息角色，在模型内部是带特殊标记的同一段文本。见[第四章「三种角色」](../04-prompting/README.md)。
- **开发者消息（Developer Message）** — OpenAI 为新一代模型引入的角色，用于向支持的模型传递应用级指令。见[第四章「三种角色」](../04-prompting/README.md)。
- **少样本与上下文学习（Few-shot / In-Context Learning）** — 在提示词里给几个示例，让模型当场学会某种模式，不需要重新训练。见[第四章「用示例教模型」](../04-prompting/README.md)。
- **结构化输出（Structured Output）** — 让模型输出符合指定格式的内容，常用提示约定、JSON 模式或严格 JSON Schema；SDK 的 parse 封装严格 Schema 并解析出对象。见[第四章「结构化输出的四级阶梯」](../04-prompting/README.md)。
- **JSON Schema** — 描述 JSON 数据结构的标准，规定字段名、类型、必填项和取值范围；既用于约束模型输出，也用于声明工具参数。见[第四章「结构化输出的四级阶梯」](../04-prompting/README.md)与[第五章「工具调用的消息结构」](../05-agent-loop/README.md)。
- **Pydantic** — Python 的数据校验库，用类定义数据结构并自动生成 JSON Schema；SDK 的 `parse` 直接接受 Pydantic 模型并返回校验过的对象。见[第四章「结构化输出的四级阶梯」](../04-prompting/README.md)。
- **受限解码（Constrained Decoding）** — 采样时把违反 schema 的 Token 概率归零，从机制上保证输出合法。见[第四章「提示词在模型眼里是什么」](../04-prompting/README.md)。
- **提示词注入（Prompt Injection）** — 外部数据里夹带指令诱导模型偏离任务，靠隔离和权限最小化缓解，无法绝对防住。见[第四章「工程上的取舍」](../04-prompting/README.md)。

## Agent 与工具

- **智能体（Agent）** — 能根据目标自主决定下一步动作、调用工具并观察结果的程序，大模型提供了它的决策能力。见[第五章「模型只请求，代码才执行」](../05-agent-loop/README.md)。
- **工具调用（Tool Calling / Function Calling）** — 模型以结构化格式表达要调用哪个函数、传什么参数，真正执行的是你的代码。见[第五章「工具调用的消息结构」](../05-agent-loop/README.md)。
- **工具调用标识（tool_call_id）** — 模型每次工具调用请求带的唯一编号，回传结果时必须原样填入 `role="tool"` 消息，用来把结果和请求配对。见[第五章「工具调用的消息结构」](../05-agent-loop/README.md)。
- **工具选择（tool_choice）** — 控制模型是否使用工具的参数：`none` 禁用、`auto` 由模型决定、`required` 必须调用，也可指定必须调用某一个工具。见[第五章「工具怎么设计」](../05-agent-loop/README.md)。
- **智能体循环（Agent Loop）** — 调用模型、执行它请求的工具、把结果送回、再调用模型，直到模型不再请求工具为止的循环。见[第五章「Agent 循环」](../05-agent-loop/README.md)。
- **推理与行动（Reasoning and Acting, ReAct）** — 推理一步、行动一步、观察结果再推理的交替模式，是 Agent 循环的思想来源。见[第五章「为什么模型会调用工具」](../05-agent-loop/README.md)。
- **人在回路（Human-in-the-Loop, HITL）** — 在高风险操作执行前插入人工确认，拒绝也作为工具结果返回给模型。见[第五章「工程上的取舍」](../05-agent-loop/README.md)。
- **上下文膨胀（Context Bloat）** — 多轮对话与工具结果不断累积导致成本上升、质量下降，用滑动窗口或摘要压缩应对。见[第五章「工程上的取舍」](../05-agent-loop/README.md)。
- **编排者与工作者（Orchestrator / Worker）** — 一种多 Agent 结构，由一个编排者拆分任务，交给各有独立上下文的专家分别完成。见[第五章「工程上的取舍」](../05-agent-loop/README.md)。
- **工作流（Workflow）** — 步骤顺序由代码写死、模型只负责其中某些环节的结构，与让模型自己决定步骤的 Agent 相对。见[第五章「工程上的取舍」](../05-agent-loop/README.md)。
- **上下文工程（Context Engineering）** — 为当前步骤挑选任务目标、证据、工具与必要历史，同时保留协议要求成对出现的消息。见[第五章](../05-agent-loop/README.md)。
- **长期记忆（Long-term Memory）** — 跨会话保存并按需取回的事实或偏好。会话内的聊天记录另有生命周期。见[第五章](../05-agent-loop/README.md)。

## 检索

- **检索增强生成（Retrieval-Augmented Generation, RAG）** — 先从外部资料里检索相关片段，再让模型基于这些片段回答。见[第六章「为什么需要 RAG」](../06-rag/README.md)。
- **Agentic RAG** — Agent 可以选择何时检索、如何改写查询，以及证据不足时追问或结束。固定检索管线可作为评估基线。见[第六章](../06-rag/README.md)。
- **嵌入（Embedding）** — 文本对应的语义向量，意思相近的文本向量也相近。见[第六章「嵌入与向量检索」](../06-rag/README.md)。
- **余弦相似度（Cosine Similarity）** — 用两个向量夹角衡量语义远近的度量，向量检索最常用的距离。见[第六章「嵌入与向量检索」](../06-rag/README.md)。
- **向量数据库（Vector Database）** — 存储嵌入向量并按语义相似度检索的数据库。见[第六章「嵌入与向量检索」](../06-rag/README.md)。
- **近似最近邻与 HNSW（Approximate Nearest Neighbor, ANN / Hierarchical Navigable Small World, HNSW）** — 向量库用少量召回率换取数量级速度提升的检索算法，所以向量检索是近似的。见[第六章「嵌入与向量检索」](../06-rag/README.md)。
- **分块（Chunking）** — 把文档切成适合检索的片段，大小和重叠是核心权衡。见[第六章「一条完整的 RAG 管线」](../06-rag/README.md)。
- **BM25（Best Matching 25）** — 基于词频的传统关键词检索算法，精确匹配强、不懂近义。见[第六章「一条完整的 RAG 管线」](../06-rag/README.md)。
- **混合检索（Hybrid Search）** — 向量检索与关键词检索两路并行，再融合排名。见[第六章「一条完整的 RAG 管线」](../06-rag/README.md)。
- **倒数排名融合（Reciprocal Rank Fusion, RRF）** — 把多路检索的排名按倒数加权合并的融合算法。见[第六章「一条完整的 RAG 管线」](../06-rag/README.md)。
- **交叉编码器重排（Cross-encoder Rerank）** — 把查询和文档拼在一起送进模型打分的重排方式，比向量检索精但慢。见[第六章「一条完整的 RAG 管线」](../06-rag/README.md)。
- **忠实度（Faithfulness）** — 回答是否只基于检索到的内容而不编造，是 RAG 质量的核心指标。见[第六章「工程上的取舍」](../06-rag/README.md)。
- **命中率@k 与平均倒数排名（Hit Rate@k / Mean Reciprocal Rank, MRR）** — 检索质量的两个指标：前者看正确片段有没有出现在前 k 条里，后者看它平均排在第几位（排名倒数的均值，越接近 1 越好）。见[第六章「一条完整的 RAG 管线」](../06-rag/README.md)。

## 协议与生态

- **OpenAI 兼容协议（OpenAI-Compatible API）** — 本书示例采用 Chat Completions 的请求与响应格式。兼容范围随端点、模型和参数而异。见[第二章「如何检查接口兼容性」](../02-setup/README.md)。
- **Anthropic 的 OpenAI 兼容层** — 供 OpenAI SDK 调用 Claude 的适配端点。回答的严格 JSON Schema、函数工具的 strict 和推理参数各有支持范围。见[第二章「选一家模型服务」](../02-setup/README.md)。
- **Responses API** — 用条目表示输入、模型输出和工具往返的接口。OpenAI 支持会话续接与托管工具，Ollama 提供部分兼容能力。见[第三章「Chat Completions 与 Responses API」](../03-llm-api/README.md)。
- **服务器推送事件（Server-Sent Events, SSE）** — 流式输出的传输格式，服务端逐行推送以 `data:` 开头的事件。见[第三章「SDK 之下是 HTTP」](../03-llm-api/README.md)。
- **指数退避（Exponential Backoff）** — 请求失败后等待时间成倍增长并加随机抖动再重试的策略。见[第三章「SDK 之下是 HTTP」](../03-llm-api/README.md)。
- **模型上下文协议（Model Context Protocol, MCP）** — 把工具和数据封装成标准服务、供任何 Agent 客户端接入的开放协议，2026-07-28 修订使用无状态请求。见[第七章「MCP 解决什么问题」](../07-mcp/README.md)。
- **JSON-RPC 2.0** — MCP 底层使用的消息规范，请求带方法、可选参数和编号，响应带同一编号及结果或错误，通知没有编号。见[第七章「协议层：JSON-RPC 与传输」](../07-mcp/README.md)。
- **stdio 传输** — MCP 的本地传输方式，客户端以子进程方式启动服务端并通过标准输入输出交换消息。见[第七章「协议层：JSON-RPC 与传输」](../07-mcp/README.md)。
- **Streamable HTTP** — MCP 的远程传输方式，基于 HTTP 并以 OAuth 2.1 授权，取代了早期的 HTTP 加 SSE 方案。见[第七章「协议层：JSON-RPC 与传输」](../07-mcp/README.md)。
- **工具、资源与提示词（Tools / Resources / Prompts）** — MCP 服务端提供的三类原语。见[第七章「架构与原语」](../07-mcp/README.md)。
- **征询（Elicitation）** — MCP 中服务端向用户追问信息的客户端原语，2026-07-28 修订以多轮请求承载征询，Sampling 和 Roots 在该修订中已标记弃用。见[第七章「架构与原语」](../07-mcp/README.md)。
- **MCP Inspector** — MCP 官方的调试界面，以 `mcp dev server.py` 启动，可以手动列出工具、发起调用并查看原始 JSON-RPC 报文，需要机器上有 `npx`。见[第七章「实战案例：客服工具箱 MCP 服务」](../07-mcp/README.md)。
- **多厂商统一层（Unified LLM Gateway）** — 在多家模型服务之上提供统一调用、路由与降级的中间层，如 LiteLLM、OpenRouter 或自建网关。见[第八章「工程上的取舍」](../08-evals-observability/README.md)。

## 评估与运维

- **评估集（Evaluation Set）** — 用来量化质量的用例集合，包含正常、边界和对抗三类用例。见[第八章「评估集怎么建」](../08-evals-observability/README.md)。
- **回归测试（Regression Testing）** — 每次改动后全量重跑评估集，防止修好一处坏掉另一处。见[第八章「三种评估方法」](../08-evals-observability/README.md)。
- **模型即裁判（LLM-as-Judge）** — 用另一个模型给开放式回答打分，存在位置、长度和自我偏好等偏差，需要校准。见[第八章「三种评估方法」](../08-evals-observability/README.md)。
- **离线与在线评估（Offline / Online Evaluation）** — 在固定评估集上回归与在线上真实流量上监控，两者互补。见[第八章「三种评估方法」](../08-evals-observability/README.md)。
- **可观测性（Observability）** — 记录系统每一步的输入、输出、耗时与用量，用于排错和监控。见[第八章「可观测性」](../08-evals-observability/README.md)。
- **追踪与跨度（Trace / Span）** — 一次完整任务的记录与其中一个子步骤的记录，是可观测性的核心数据模型。见[第八章「可观测性」](../08-evals-observability/README.md)。
- **OpenTelemetry GenAI 语义约定** — 为大模型调用的追踪数据规定统一属性名的开放标准，使用时需核对所选版本中各属性的稳定性。见[第八章「可观测性」](../08-evals-observability/README.md)。
- **分位数延迟（P95 / P99 Latency）** — 有 95% 或 99% 的请求比它快的延迟值，比平均值更能反映最差体验。见[第八章「可观测性」](../08-evals-observability/README.md)。
- **质量门禁（Quality Gate）** — 在持续集成里给评估分数设阈值，低于阈值就阻止发布。见[第八章「工程上的取舍」](../08-evals-observability/README.md)。
- **路由与降级（Routing / Fallback）** — 按任务把请求分发到不同模型，以及主模型故障时自动切换备用模型。见[第八章「工程上的取舍」](../08-evals-observability/README.md)。
- **审计日志（Audit Log）** — 记录每次工具调用的名称、参数、结果摘要、耗时以及所依据的知识库版本，用于事后追溯和争议还原；与面向排错的 trace 相关但目的不同。见[第九章「各模块设计」](../09-final-project/README.md)与[第九章「从能跑到能上线」](../09-final-project/README.md)。

## 安全

- **权限最小化（Least Privilege）** — 只给 Agent 完成任务所必需的权限，即使被诱导也做不了破坏。见[第九章「从能跑到能上线」](../09-final-project/README.md)。
- **模型不是安全边界** — 权限校验和数据过滤必须在代码里完成，不能寄望于提示词里的禁令。见[第九章「从能跑到能上线」](../09-final-project/README.md)。
- **工具投毒（Tool Poisoning）** — 恶意 MCP 服务在工具描述里夹带指令操纵模型的攻击方式。见[第七章「生态与安全」](../07-mcp/README.md)。
- **混淆代理（Confused Deputy）** — 拥有权限的中间方被诱导替攻击者执行操作的经典安全问题，MCP 规范专门列为最佳实践条目。见[第七章「生态与安全」](../07-mcp/README.md)。
- **数据驻留（Data Residency）** — 数据和模型是否离开指定地域或机构，对敏感行业常意味着必须私有化部署。见[第九章「从能跑到能上线」](../09-final-project/README.md)。

## 英文缩写索引

按字母排序，方便从英文文档反查本表条目。

| 缩写 | 全称 | 中文条目 |
|------|------|---------|
| ANN | Approximate Nearest Neighbor | 近似最近邻 |
| BM25 | Best Matching 25 | BM25 关键词检索算法 |
| BPE | Byte Pair Encoding | 字节对编码（分词器） |
| HITL | Human-in-the-Loop | 人在回路 |
| HNSW | Hierarchical Navigable Small World | 向量检索的近似最近邻算法 |
| JSON-RPC | JSON Remote Procedure Call | MCP 底层的消息规范 |
| KV Cache | Key-Value Cache | 键值缓存 |
| LLM | Large Language Model | 大语言模型 |
| MCP | Model Context Protocol | 模型上下文协议 |
| MoE | Mixture of Experts | 混合专家 |
| MRR | Mean Reciprocal Rank | 平均倒数排名 |
| MTEB / C-MTEB | Massive Text Embedding Benchmark（及其中文子榜） | 嵌入模型评测榜单 |
| OTel | OpenTelemetry | OpenTelemetry GenAI 语义约定 |
| P95 / P99 | 95th / 99th Percentile | 分位数延迟 |
| RAG | Retrieval-Augmented Generation | 检索增强生成 |
| ReAct | Reasoning and Acting | 推理与行动 |
| RPM / TPM | Requests / Tokens Per Minute | 速率限制 |
| RRF | Reciprocal Rank Fusion | 倒数排名融合 |
| SSE | Server-Sent Events | 服务器推送事件 |
| STT / TTS | Speech-to-Text / Text-to-Speech | 语音转文字 / 文字转语音（第一章「模型不止一种」） |
| TTFT | Time To First Token | 首字延迟 |
| TPS | Tokens Per Second | 生成速度 |
| VLM | Vision Language Model | 视觉语言模型 |
