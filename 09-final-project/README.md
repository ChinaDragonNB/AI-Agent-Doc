# 第九章 综合实战：电商智能客服助手

前面八章各讲了一块能力：调用模型、写提示词、让模型调用工具、给模型接上知识库、把工具标准化、给系统装上度量。这一章把它们装进同一个应用：一个网店的智能客服助手。它能回答退换货政策、查订单、判断某笔订单还能不能退，并在多轮对话里记住上下文。

做完之后，你手里会有一个可以运行、可以演示、可以继续往生产方向演进的完整项目。

这一章的写法和前面不同。概念你已经学过，所以正文以导读为主：先说清应用是什么、各层怎么衔接，再逐个文件解释设计意图，最后用相当大的篇幅讨论**一个能跑的演示离能上线还差什么**。

代码在「完整代码」一节，共七个文件：五个代码文件加两份知识库文档，全部自包含，不依赖前面任何一章留下的文件。另有两个可选文件 `Dockerfile` 和 `test_app.py`，分别用于容器化和自动化测试。

{% hint style="info" %}
**本章要点**

- 应用分四层：**浏览器 → FastAPI 会话管理 → Agent 循环 → 工具 / 检索**。每一层对应前面某一章讲过的内容，没有新知识，只有组装。
- **会话状态只存在 Web 层**，Agent 无状态，可以单独在命令行测试。
- **确定性业务逻辑由代码判定，模型只负责解释**。能否退货、签收天数这类规则写在 `tools.py`，不让模型心算。
- **大模型不是安全边界**。权限校验、数据过滤、金额上限必须写在代码里。
- **失败有统一契约**：所有错误都返回 `{"error": {"code", "message"}}`，前端显示可读消息并可一键重试；一次请求总时长限 60 秒。
- **Agent 正常结束时写一行审计日志**写入 `audit.jsonl`，含工具调用、Token 用量和知识库版本。
- 演示与上线之间隔着一张 12 项清单：状态与并发、流式、上下文与成本、可靠性、安全、评估、可观测性、隐私、部署。
{% endhint %}

## 需求与架构

- 顾客能问四类问题：政策、订单、判定、追问。第五类问题（与购物无关）应当拒绝。
- 技术栈刻意朴素：FastAPI、手写 Agent 循环、ChromaDB、单文件 HTML，模型走任意 OpenAI 兼容服务。
- 一条消息经过四层；**只有 FastAPI 层持有状态**。

### 四类问题与一类拒绝

从使用者的角度看，它是一个网页聊天框。顾客输入问题，几秒钟后得到回答，回答下方列出助手调用了哪些工具。

| 类型 | 例子 | 答案来源 | 对应章节 |
|------|------|---------|---------|
| **政策问题** | 我买的鞋子小了能换吗 | 知识库检索，基于条款回答并注明来源 | [第六章「检索增强生成」](../06-rag/README.md) |
| **订单查询** | 订单 ORD-8817 到哪了 | 调用订单查询工具 | [第五章「工具调用与 Agent 循环」](../05-agent-loop/README.md) |
| **判定** | 耳机买了二十天了还能退吗 | 代码按规则判定，模型解释结果 | 第五章 + 工作流与 Agent 的分工 |
| **追问** | 那运费谁承担 | 历史消息一并发给模型 | [第三章「调用大模型：API 基本功」](../03-llm-api/README.md) |
| **应拒绝** | 股市、天气、闲聊 | system prompt 划定边界 | [第四章「提示词工程与结构化输出」](../04-prompting/README.md) |

判定类最能体现工作流与 Agent 的分工。签收多少天、是否质量问题、对应哪条规则，这些是确定性的业务逻辑，应该由代码判定，模型只负责把判定结果解释给顾客听。

**让模型自己心算天数，是这类系统里最常见也最不该犯的错误。**

### 技术栈

| 层 | 选择 | 说明 |
|----|------|------|
| 后端 | FastAPI | 三个路由 |
| 大脑 | 手写 Agent 循环 | 第五章的循环直接搬运 |
| 向量库 | ChromaDB | 本地持久化 |
| 前端 | 单个 HTML 文件 | 不依赖任何框架 |
| 模型 | 任意 OpenAI 兼容服务 | 三个环境变量，与全书一致 |

### 分层架构

一条消息从浏览器出发，到模型那里转一圈再回来，经过的层次如下。

```text
┌──────────────────────────────────────────────────────────────┐
│  浏览器  static/index.html                                    │
│  发送 {session_id, message}，渲染 answer 与工具标签           │
└───────────────┬──────────────────────────────▲───────────────┘
                │ POST /api/chat                │ JSON
┌───────────────▼──────────────────────────────┴───────────────┐
│  Web 层  app.py  (FastAPI)                                    │
│  SESSIONS: session_id → 消息历史   ← 唯一有状态的一层         │
│  追加 user 消息 → 取最近 20 条 → 调 Agent → 追加 assistant    │
└───────────────┬──────────────────────────────▲───────────────┘
                │ 完整历史（不含 system）        │ 回答 + tool_log
┌───────────────▼──────────────────────────────┴───────────────┐
│  Agent 层  agent.py                                           │
│  SYSTEM_PROMPT + 循环：调模型 → tool_calls? → 执行 → 再调    │
│  记录每次工具调用的名称 / 参数 / 耗时 / 结果摘要              │
│        ▲                                                      │
│        │ tools= / tool_calls                                  │
│        ▼                                                      │
│   大模型（OpenAI 兼容接口）                                   │
└───────────────┬──────────────────────────────────────────────┘
                │ TOOL_IMPL[name](**args)
┌───────────────▼──────────────────────────────────────────────┐
│  工具层  tools.py                                             │
│  search_faq ──────────► rag.py ──► ChromaDB ──► data/*.md     │
│  get_order_status ────► 模拟订单库 _ORDER_DB                  │
│  check_return_eligibility ► 模拟订单库 + 确定性规则           │
└──────────────────────────────────────────────────────────────┘
```

### 各层职责

| 层 | 文件 | 职责 | 持有状态 | 对应章节 |
|----|------|------|---------|---------|
| 浏览器 | `static/index.html` | 发消息、画回答和工具记录。**不知道模型的存在** | 仅一个会话编号 | 无 |
| Web | `app.py` | 会话编号 → 消息历史的映射；追加消息、截取最近若干条、交给 Agent；总超时与统一错误体 | **是，唯一有状态的一层** | [第三章](../03-llm-api/README.md) 多轮对话 |
| Agent | `agent.py` | 带工具定义调模型，执行工具，追加 `tool` 消息，循环到最终回答或迭代上限；记录审计日志 | 否 | [第四章](../04-prompting/README.md) system prompt、[第五章](../05-agent-loop/README.md) 循环、[第八章](../08-evals-observability/README.md) 审计雏形 |
| 工具 | `tools.py` | 三个工具的 schema 与实现，描述里明确「什么时候该调用我」 | 模拟订单库 | [第五章](../05-agent-loop/README.md) |
| 检索 | `rag.py` | 两份 Markdown 按二级标题切块写入 ChromaDB，检索时返回最相近的几块并拼上来源 | 向量库文件 | [第六章](../06-rag/README.md)，只是集合名和目录不同 |

会话管理放在 Web 层而不是 Agent 里，是为了让 **Agent 保持无状态、可以单独测试**。这个分工在第三章讲多轮对话时已经埋下伏笔。

## 各模块设计

- `rag.py` 负责建索引和检索，重建幂等，集合不存在时返回提示而不是抛异常。
- `tools.py` 的订单日期相对今天计算，判定结果不随运行日期变化；**规则是纯代码，模型只拿到 JSON 结果**。
- `agent.py` 的 system prompt 用「能力、规则、边界」三段堵住模型最容易犯的两个错。
- `agent.py` 正常结束一次 Agent 循环时，在 `audit.jsonl` 追加一行审计记录。
- `app.py` 只取最近二十条历史，是最简单的上下文控制；Web 层在线程池执行 Agent，等待结果的上限为 60 秒；所有异常转成统一错误体。
- 前端用 `textContent` 渲染，模型输出不会被当作 HTML 执行；出错时显示后端给的可读消息并提供重试。

### rag.py：知识库

它负责两件事：建索引和检索。

**建索引**：

- 扫描 `data/` 下所有 Markdown 文件，按 `## ` 开头的二级标题切块。
- 每一块记下来源文件名和章节名，整批写入名为 `cs_kb` 的集合。
- 集合创建时把距离度量设为**余弦**，比 ChromaDB 默认的平方欧氏距离更适合文本嵌入。
- 建索引前先删掉同名集合，**重复运行不会累积旧数据**。

**检索**：

- 接收一个问题，取最相近的四块。
- 格式化成「【来源：文件 - 章节】」加正文的形式，直接就能放进 prompt。
- 集合还不存在时返回一句提示而不是抛异常。顾客看到的是「知识库尚未建立」，而不是一个 500 错误。

**知识库版本**：`kb_version()` 把 `data/` 下全部文档内容做一次哈希，取前 8 位。文档一改，版本号就变。审计日志记下它，它表示调用时磁盘上的文档内容。若要复现检索，还需保存对应索引的构建版本；源文件修改后要重建索引。

### tools.py：工具层

文件上半部分是三个工具的 schema，遵循 Chat Completions 的函数工具格式；下半部分是实现。

| 工具 | 参数 | 返回 | 做什么 | 对应章节 |
|------|------|------|--------|---------|
| `search_faq` | `query`：完整疑问句 | 带来源标注的条款文本 | 交给 `rag.retrieve` | [第六章](../06-rag/README.md) |
| `get_order_status` | `order_id` | JSON：商品、金额、下单时间、物流状态、签收日期 | 查模拟订单库 | [第五章](../05-agent-loop/README.md) |
| `check_return_eligibility` | `order_id` | JSON：签收天数、`eligible`、`reason` | 按确定性规则判定 | [第五章](../05-agent-loop/README.md) |

设计要点：

- **订单库日期由「今天减去若干天」计算**。无论哪天运行，跑步鞋永远是三天前签收、耳机永远是二十天前签收。
- **退货判定规则与知识库文档一致**：非质量问题签收 7 天内可无理由退货；质量问题签收 15 天内可退换；超过期限不可退。这段规则是纯代码，模型只拿到 JSON 结果。
- 三个工具都向模型回传文本。`get_order_status` 和 `check_return_eligibility` 返回可解析的 JSON 字符串，`search_faq` 返回带文件名、章节名的原文片段。

### agent.py：Agent 层

开头是全书通用的客户端前导块，从三个环境变量构造客户端。

system prompt 用三段告诉模型它是谁、能做什么、必须怎么做、不该做什么：

| 段 | 内容 |
|----|------|
| 能力 | 政策问答（必须先 `search_faq`）、订单查询、退货判定 |
| 规则 | 政策类回答注明来源；能否退货以判定工具为准，不自行计算；中文、礼貌、简洁；敏感处理引导人工 |
| 边界 | 与购物无关的问题礼貌拒绝 |

规则里有两条值得注意：**政策类回答必须先调用检索工具并注明来源；能否退货以判定工具的结果为准而不要自行计算。** 验收时核对实际工具调用和引用原文，才能确认模型是否遵守了这两条规则。

`run_agent` 接收不含 system 的历史消息和一个只用于审计的会话编号，返回回答和工具调用记录。它是**无状态**的，可以在命令行里直接给它一条消息测试，不需要启动网页服务。

客户端构造时带了两个参数：`timeout=30` 让单次模型调用最多等 30 秒，`max_retries=2` 让 SDK 对限流、连接错误和 5xx 自动做两次指数退避重试。[第三章](../03-llm-api/README.md)的 `robust_call.py` 讲过这两个参数背后的取舍。

**审计日志。** 正常结束一次 Agent 循环时，`_audit` 往 `audit.jsonl` 追加一行 JSON。字段如下：

| 字段 | 内容 | 用途 |
|------|------|------|
| `ts` | UTC 时间戳 | 定位事件 |
| `session_id` | 会话编号 | 串起同一顾客的多轮对话 |
| `model` | 模型名 | 换模型后对比质量与成本 |
| `kb_version` | 知识库版本哈希 | 对照当时磁盘上的文档版本 |
| `latency_ms` | 整个请求耗时 | 性能分析 |
| `prompt_tokens` / `completion_tokens` | 本次请求所有模型调用的 Token 合计 | 算成本、做熔断 |
| `tool_calls` | 每次工具调用的名称、参数、耗时、结果摘要 | 争议时还原助手做了什么 |
| `answer_preview` | 回答前 120 字 | 快速浏览 |

这一行就是[第八章](../08-evals-observability/README.md)讲的 trace 的最小形态。生产环境把它换成集中式日志或追踪平台，字段基本不用变。

{% hint style="warning" %}
`audit.jsonl` 中的工具参数、结果预览和回答预览可能含订单号或顾客提供的信息。仓库的 `.gitignore` 已排除它和 `traces.jsonl`。
{% endhint %}

### app.py：Web 层

九十行左右，三个路由加一组异常处理器。

| 路由 | 方法 | 作用 |
|------|------|------|
| `/` | GET | 返回前端页面 |
| `/api/chat` | POST | 处理对话，入参 `{session_id?, message}`，出参 `{session_id, answer, tool_calls}` |
| `/api/health` | GET | 健康检查，返回状态和会话数 |

对话接口的流程：根据会话编号找到或新建一段历史，追加顾客消息，**只取最近二十条**交给 Agent，再把回答追加回历史。

只取最近二十条是最简单的上下文控制。[第五章](../05-agent-loop/README.md)讲过更好的做法是滑动窗口加摘要，「从能跑到能上线」一节会再谈。

**线程与总超时。** `run_agent` 是同步函数，一次调用要等模型好几秒。路由用 `asyncio.to_thread` 把它放进线程池，事件循环不被卡住；外面再套一层 `asyncio.wait_for(..., timeout=60)`，Web 层最多等待结果 60 秒，已经启动的工作线程可能继续执行。超时抛 `TimeoutError`，路由先把刚追加的顾客消息撤回，再交给异常处理器。

**统一错误体。** 无论哪一层出错，顾客拿到的都是同一种形状：

```json
{"error": {"code": "timeout", "message": "处理超时，请简化问题后重试"}}
```

| HTTP 状态 | `code` | 触发条件 | 处理器捕获的异常 |
|----------|--------|---------|----------------|
| 400 | `bad_request` | 请求体缺字段或类型不对 | `RequestValidationError` |
| 429 | `rate_limited` | 模型服务限流 | `openai.RateLimitError` |
| 502 | `upstream_error` | 模型服务返回错误或连不上 | `openai.APIError`（含连接、超时、5xx） |
| 504 | `timeout` | 整个请求超过 60 秒 | `TimeoutError` |
| 500 | `internal_error` | 其他任何异常 | `Exception` |

处理器按异常类型的继承链匹配，`RateLimitError` 是 `APIError` 的子类，会先命中 429 那条。**`message` 是给顾客看的，不带内部细节**；真正的错误在服务端日志里。前端只认这一种形状，不需要猜后端出了什么事。

### static/index.html：前端

样式、结构和脚本都在一个文件里。

- 脚本维护一个会话编号，发送请求时带上它，收到响应时更新它，后端据此把多次请求串成一段对话。
- 回答下方用小标签列出工具名，让顾客看到助手「查了订单」「检索了政策」。这种透明度对建立信任很有帮助。
- **渲染回答用 `textContent` 而不是 `innerHTML`**，避免模型输出里的任何内容被当作 HTML 执行。
- 响应不是 2xx 时，读统一错误体里的 `error.message` 显示给顾客，并给一个「重试」按钮。重试只重发请求，不重复画顾客的消息。网关返回非 JSON 时也不会崩，退化成「请求失败（HTTP 502）」这样的提示。

### data/：知识库文档

两份模拟文档：退换货政策用法条体，每一条对应一个具体规则；物流说明用问答体。**它们的二级标题结构是切块的依据，修改文档时要保持这个结构。**

## 完整代码

本节所有文件都在仓库的 `09-final-project/code/`。下列准备、建库、服务和测试命令均在该目录执行。

### 准备

安装依赖并配置三个环境变量，环境变量的含义见[第二章「环境准备」](../02-setup/README.md)。

```bash
cd 09-final-project/code    # 从仓库根目录进入
python -m pip install openai chromadb fastapi uvicorn
export LLM_API_KEY="你的密钥"
export LLM_BASE_URL="服务商的兼容地址"     # 用 OpenAI 官方则留空
export LLM_MODEL="模型名"
```

### 目录结构

在仓库中直接使用下列目录。`chroma_db/` 由 `rag.py` 在建索引时自动创建，`audit.jsonl` 由 `agent.py` 在第一次处理请求时自动创建。两个可选文件放在同一目录。

```text
09-final-project/code/
├── data/
│   ├── return_policy.md
│   └── shipping_faq.md
├── static/
│   └── index.html
├── rag.py
├── tools.py
├── agent.py
├── app.py
├── Dockerfile          # 可选：容器化，见「部署形态」
└── test_app.py         # 可选：接口契约测试，见「自动化测试」
```

首次运行 `rag.py` 时 ChromaDB 会下载默认的嵌入模型，约 80MB，之后不再下载。

### 知识库文档

两份模拟的店铺政策。二级标题是切块的依据，请保持原样。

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

### rag.py

直接运行它会重建索引并做一次试检索；被其他模块导入时只提供 `retrieve` 函数。

{% code title="rag.py" lineNumbers="true" %}
```python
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
```
{% endcode %}

### tools.py

三个工具的 schema 写在前面，实现写在后面。订单库里的日期由「今天减去若干天」得出，判定结果不随运行日期变化。

{% code title="tools.py" lineNumbers="true" %}
```python
"""工具层：工具 schema（Chat Completions 函数工具格式）与实现。

三个工具：
- search_faq                 检索退换货政策与物流说明（交给 rag.py）
- get_order_status           查询订单状态（模拟数据，生产环境换成订单系统接口）
- check_return_eligibility   判断订单能否退货（确定性规则，由代码而不是模型来算）
"""

import json
from datetime import date, timedelta

import rag

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "search_faq",
            "description": "检索店铺的退换货政策、发货与物流说明。回答任何政策、规则、流程类问题之前必须先调用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "检索问题，用完整的疑问句效果最好"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_order_status",
            "description": "查询订单的详细状态（商品、金额、下单时间、物流状态）。顾客询问订单进度、物流到哪了时调用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "string", "description": "订单号，例如 ORD-8817"},
                },
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_return_eligibility",
            "description": "根据确定性规则判断某笔订单当前能否退货（考虑签收天数与是否质量问题）。顾客询问能不能退、能不能换时调用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "string", "description": "订单号，例如 ORD-3390"},
                },
                "required": ["order_id"],
            },
        },
    },
]


def _days_ago(n: int) -> str:
    return (date.today() - timedelta(days=n)).isoformat()


# 模拟订单库。日期相对今天计算，所以无论哪天运行，判定结果都一样。
_ORDER_DB = {
    "ORD-8817": {
        "product": "星驰牌跑步鞋 42 码",
        "amount_cny": 499,
        "ordered_at": _days_ago(5),
        "shipping_status": "已签收",
        "delivered_date": _days_ago(3),
        "is_quality_issue": False,
    },
    "ORD-3390": {
        "product": "蓝牙耳机",
        "amount_cny": 1299,
        "ordered_at": _days_ago(22),
        "shipping_status": "已签收",
        "delivered_date": _days_ago(20),
        "is_quality_issue": False,
    },
}


def search_faq(query: str) -> str:
    return rag.retrieve(query)


def get_order_status(order_id: str) -> str:
    record = _ORDER_DB.get(order_id.strip().upper())
    if record is None:
        return json.dumps(
            {"order_id": order_id, "found": False, "note": "未查询到该订单，请核对订单号"},
            ensure_ascii=False,
        )
    return json.dumps(
        {
            "order_id": order_id,
            "found": True,
            "product": record["product"],
            "amount_cny": record["amount_cny"],
            "ordered_at": record["ordered_at"],
            "shipping_status": record["shipping_status"],
            "delivered_date": record["delivered_date"],
        },
        ensure_ascii=False,
    )


def check_return_eligibility(order_id: str) -> str:
    record = _ORDER_DB.get(order_id.strip().upper())
    if record is None:
        return json.dumps(
            {"order_id": order_id, "eligible": None, "note": "未查询到该订单，请核对订单号"},
            ensure_ascii=False,
        )

    # 规则与知识库文档一致：非质量问题签收 7 天内可无理由退货；
    # 质量问题签收 15 天内可退换；超过期限不可退。规则由代码执行，模型只负责解读。
    delivered = date.fromisoformat(record["delivered_date"])
    days_since = (date.today() - delivered).days

    if record["is_quality_issue"]:
        if days_since <= 15:
            eligible, reason = True, f"商品存在质量问题，签收 {days_since} 天，在 15 天质量问题退换期内，可退"
        else:
            eligible, reason = False, f"签收已 {days_since} 天，超过 15 天质量问题退换期，不可退"
    elif days_since <= 7:
        eligible, reason = True, f"签收 {days_since} 天，在 7 天无理由退货期内，可退"
    else:
        eligible, reason = False, (
            f"签收已 {days_since} 天，超过 7 天无理由退货期，不可无理由退货；"
            "若商品存在质量问题，请提供凭证，按质量问题流程处理"
        )

    return json.dumps(
        {
            "order_id": order_id,
            "product": record["product"],
            "days_since_delivered": days_since,
            "eligible": eligible,
            "reason": reason,
        },
        ensure_ascii=False,
    )


TOOL_IMPL = {
    "search_faq": search_faq,
    "get_order_status": get_order_status,
    "check_return_eligibility": check_return_eligibility,
}
```
{% endcode %}

### agent.py

它保持无状态：接收历史消息，返回回答和工具调用记录，并把这次请求写进审计日志。直接运行这个文件可以在命令行里做一次不经过网页的快速测试。

{% code title="agent.py" lineNumbers="true" %}
```python
"""Agent 层：system prompt + Agent 循环 + 审计日志。

run_agent(history, session_id) 接收完整历史（不含 system），返回 (最终回答, 工具调用记录)。
会话历史由 app.py 管理，本模块不保存任何状态，便于单独测试。
每处理一个请求，在 audit.jsonl 追加一行审计记录。
"""

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from openai import OpenAI

import rag
from tools import TOOL_IMPL, TOOL_SCHEMAS

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
    timeout=30,        # 单次模型调用最多等 30 秒
    max_retries=2,     # SDK 对限流、连接错误、5xx 自动重试两次（指数退避）
)
MODEL = os.environ["LLM_MODEL"]

SYSTEM_PROMPT = """你是某网店的「智能客服助手」，为购物顾客提供售前售后帮助。

## 能力
1. 回答退换货政策、发货与物流等问题（必须先调用 search_faq，基于检索结果回答）
2. 查询订单状态（get_order_status）
3. 判断订单能否退货（check_return_eligibility）

## 规则
- 政策类回答必须注明来源（文档名 + 章节）；知识库没有的内容，直说没有，不要编造
- 判断能否退货以 check_return_eligibility 的结果为准，不要自行计算天数
- 用中文回答，礼貌、专业、简洁、可执行
- 拿不准，或涉及退款金额、赔付等敏感处理时，引导顾客联系人工客服

## 边界
与本店购物无关的问题（闲聊、股市、天气等），礼貌说明你只处理本店购物相关事务。"""

MAX_ITERATIONS = 10
AUDIT_PATH = Path(__file__).parent / "audit.jsonl"


def _audit(record: dict) -> None:
    """审计日志：每个请求追加一行 JSON。演示写本地文件，生产环境换成集中式日志或数据库。"""
    with AUDIT_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def run_agent(history: list[dict], session_id: str | None = None) -> tuple[str, list[dict]]:
    """执行 Agent 循环。

    history 是顾客与助手的历史消息（不含 system）；session_id 只用于审计。
    返回 (最终回答, 本次的工具调用记录)，后者既给前端展示，也进审计日志。
    """
    messages = [{"role": "system", "content": SYSTEM_PROMPT}, *history]
    tool_log: list[dict] = []
    usage = {"prompt_tokens": 0, "completion_tokens": 0}
    t_start = time.time()
    answer = "问题较复杂，已达到最大处理轮数。请拆分问题后重试，或联系人工客服。"

    for _ in range(MAX_ITERATIONS):
        response = client.chat.completions.create(
            model=MODEL,
            tools=TOOL_SCHEMAS,
            messages=messages,
        )
        if response.usage:
            usage["prompt_tokens"] += response.usage.prompt_tokens
            usage["completion_tokens"] += response.usage.completion_tokens
        msg = response.choices[0].message

        if not msg.tool_calls:
            answer = msg.content or "（无回复）"
            break

        messages.append(msg)
        for call in msg.tool_calls:
            args = json.loads(call.function.arguments)
            t0 = time.time()
            try:
                result = TOOL_IMPL[call.function.name](**args)
            except Exception as e:
                result = f"工具执行出错：{e}"

            tool_log.append({
                "tool": call.function.name,
                "args": args,
                "latency_ms": int((time.time() - t0) * 1000),
                "result_preview": result[:120],
            })
            print(f"[agent] {call.function.name}({call.function.arguments}) "
                  f"{tool_log[-1]['latency_ms']}ms")

            messages.append({
                "role": "tool", "tool_call_id": call.id, "content": result,
            })

    _audit({
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "session_id": session_id,
        "model": MODEL,
        "kb_version": rag.kb_version(),
        "latency_ms": int((time.time() - t_start) * 1000),
        **usage,
        "tool_calls": tool_log,
        "answer_preview": answer[:120],
    })
    return answer, tool_log


if __name__ == "__main__":
    answer, log = run_agent([
        {"role": "user", "content": "订单 ORD-3390 的耳机买了 20 天了，还能退吗？依据是什么？"}
    ], session_id="cli-test")
    print("\n" + answer)
```
{% endcode %}

### app.py

会话状态只存在这一层。异常处理器把每一类失败都变成同一种错误体。

{% code title="app.py" lineNumbers="true" %}
```python
"""Web 层：FastAPI 服务、会话管理、总超时与统一错误体。

启动：
    python rag.py                       首次先建索引
    uvicorn app:app --port 8000
    浏览器打开 http://localhost:8000

会话状态只保存在这一层；Agent 本身无状态。
所有失败都返回同一种形状：{"error": {"code": "...", "message": "..."}}。
"""

import asyncio
import uuid
from pathlib import Path

import openai
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from agent import run_agent

app = FastAPI(title="智能客服助手")

# 会话存储：session_id -> 消息历史。演示用内存字典，生产环境换 Redis 等外部存储。
SESSIONS: dict[str, list[dict]] = {}
MAX_HISTORY = 20        # 最简单的上下文控制：只保留最近 N 条
REQUEST_TIMEOUT = 60    # 一次请求的总时长上限（秒），含全部模型调用与工具调用


class ChatRequest(BaseModel):
    session_id: str | None = None
    message: str


def error_response(status: int, code: str, message: str) -> JSONResponse:
    """统一错误体。前端只认这一种形状。"""
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


@app.exception_handler(RequestValidationError)
async def on_bad_request(request: Request, exc: RequestValidationError):
    return error_response(400, "bad_request", "请求参数不合法，请检查 message 字段")


@app.exception_handler(openai.RateLimitError)
async def on_rate_limit(request: Request, exc: openai.RateLimitError):
    return error_response(429, "rate_limited", "模型服务繁忙，请稍后再试")


@app.exception_handler(openai.APIError)
async def on_upstream_error(request: Request, exc: openai.APIError):
    return error_response(502, "upstream_error", "模型服务暂时不可用，请稍后再试")


@app.exception_handler(TimeoutError)
async def on_timeout(request: Request, exc: TimeoutError):
    return error_response(504, "timeout", "处理超时，请简化问题后重试")


@app.exception_handler(Exception)
async def on_unexpected(request: Request, exc: Exception):
    return error_response(500, "internal_error", "服务内部错误，请稍后再试")


@app.get("/")
def index():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.post("/api/chat")
async def chat(req: ChatRequest):
    session_id = req.session_id or uuid.uuid4().hex[:12]
    history = SESSIONS.setdefault(session_id, [])

    history.append({"role": "user", "content": req.message})
    try:
        # run_agent 是同步函数，放进线程池执行以免阻塞事件循环；整段限时 REQUEST_TIMEOUT 秒
        answer, tool_log = await asyncio.wait_for(
            asyncio.to_thread(run_agent, history[-MAX_HISTORY:], session_id),
            timeout=REQUEST_TIMEOUT,
        )
    except Exception:
        history.pop()          # 没拿到回答，把这条顾客消息撤回，避免历史里留下悬空的 user 消息
        raise                  # 交给上面的异常处理器转成统一错误体
    history.append({"role": "assistant", "content": answer})

    return {
        "session_id": session_id,
        "answer": answer,
        "tool_calls": tool_log,   # 前端据此展示助手做了什么
    }


@app.get("/api/health")
def health():
    return {"status": "ok", "sessions": len(SESSIONS)}
```
{% endcode %}

### static/index.html

样式、结构、脚本都在一个文件里，不依赖任何框架。

{% code title="static/index.html" lineNumbers="true" %}
```html
<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>智能客服助手</title>
<style>
  :root { --bg:#f6f7f9; --card:#fff; --accent:#1a56db; --border:#e5e7eb; }
  * { box-sizing:border-box; margin:0; }
  body { font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;
         background:var(--bg); height:100vh; display:flex; flex-direction:column; }
  header { padding:14px 20px; background:var(--card); border-bottom:1px solid var(--border);
           font-weight:600; }
  header small { color:#6b7280; font-weight:400; margin-left:8px; }
  #chat { flex:1; overflow-y:auto; padding:20px; max-width:820px; width:100%; margin:0 auto; }
  .msg { margin:10px 0; display:flex; }
  .msg.user { justify-content:flex-end; }
  .bubble { max-width:78%; padding:10px 14px; border-radius:12px; white-space:pre-wrap;
            line-height:1.6; font-size:14px; }
  .user .bubble { background:var(--accent); color:#fff; border-bottom-right-radius:4px; }
  .bot .bubble { background:var(--card); border:1px solid var(--border);
                 border-bottom-left-radius:4px; }
  .tools { font-size:12px; color:#6b7280; margin:4px 0 0 4px; }
  .tools span { background:#eef2ff; color:#4338ca; border-radius:4px; padding:1px 6px;
                margin-right:6px; }
  footer { padding:14px 20px; background:var(--card); border-top:1px solid var(--border); }
  form { max-width:820px; margin:0 auto; display:flex; gap:10px; }
  input { flex:1; padding:11px 14px; border:1px solid var(--border); border-radius:10px;
          font-size:14px; outline:none; }
  input:focus { border-color:var(--accent); }
  button { padding:0 22px; border:none; border-radius:10px; background:var(--accent);
           color:#fff; font-size:14px; cursor:pointer; }
  button:disabled { opacity:.5; }
  .retry { margin:6px 0 0 4px; padding:4px 12px; font-size:12px; background:var(--card);
           color:var(--accent); border:1px solid var(--accent); border-radius:6px; }
  .hint { max-width:820px; margin:6px auto 0; font-size:12px; color:#9ca3af; }
</style>
</head>
<body>
<header>智能客服助手 <small>Agent + RAG 演示，回答仅供参考</small></header>

<div id="chat">
  <div class="msg bot"><div class="bubble">你好，我是本店智能客服助手。可以问我退换货政策、订单状态、能不能退货。例如：
· 我买的鞋子小了能换吗？
· 订单 ORD-8817 到哪了？
· 订单 ORD-3390 的耳机买了 20 天了还能退吗？</div></div>
</div>

<footer>
  <form id="form">
    <input id="input" placeholder="输入购物相关问题…" autocomplete="off">
    <button id="send">发送</button>
  </form>
  <div class="hint">助手调用的工具会显示在回答下方，方便你了解它做了什么</div>
</footer>

<script>
let sessionId = null;
const chat = document.getElementById("chat");
const form = document.getElementById("form");
const input = document.getElementById("input");
const send = document.getElementById("send");

function addMsg(role, text, tools = []) {
  const div = document.createElement("div");
  div.className = "msg " + role;
  const toolHtml = tools.length
    ? `<div class="tools">工具：${tools.map(t => `<span>${t.tool}</span>`).join("")}</div>`
    : "";
  div.innerHTML = `<div><div class="bubble"></div>${toolHtml}</div>`;
  div.querySelector(".bubble").textContent = text;   // 用 textContent，模型输出不会被当作 HTML 执行
  chat.appendChild(div);
  chat.scrollTop = chat.scrollHeight;
  return div;
}

function showError(div, message, retryText) {
  // 后端所有失败都是 {"error": {"code", "message"}}，这里只展示 message，并给一个「重试」按钮
  div.querySelector(".bubble").textContent = "出错了：" + message;
  const btn = document.createElement("button");
  btn.className = "retry";
  btn.textContent = "重试";
  btn.onclick = () => { div.remove(); sendMessage(retryText, false); };
  div.firstChild.appendChild(btn);
}

async function sendMessage(text, echoUser = true) {
  send.disabled = true;
  if (echoUser) addMsg("user", text);          // 重试时顾客的消息已经在屏幕上，不再重复画
  const thinking = addMsg("bot", "思考中…");

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, message: text }),
    });
    const data = await res.json().catch(() => ({}));   // 网关返回非 JSON 时也不崩
    if (!res.ok) {
      throw new Error(data.error?.message || `请求失败（HTTP ${res.status}）`);
    }
    sessionId = data.session_id;
    thinking.remove();
    addMsg("bot", data.answer, data.tool_calls);
  } catch (err) {
    showError(thinking, err.message || "网络异常", text);
  } finally {
    send.disabled = false;
    input.focus();
  }
}

form.addEventListener("submit", (e) => {
  e.preventDefault();
  const text = input.value.trim();
  if (!text) return;
  input.value = "";
  sendMessage(text);
});
</script>
</body>
</html>
```
{% endcode %}

## 运行与验证

- 三条命令：建索引、启动服务、curl 发一个问题。
- 在浏览器里试六条输入，覆盖查政策、查订单、追问、判定、未找到和题外话。
- 把检索到的章节与政策原文对照，检查正确条款有没有排进发给模型的前四段。
- `pytest` 跑 `test_app.py`，用桩函数替代模型，不花钱就能回归接口契约。

### 运行

在 `09-final-project/code/` 目录下执行。第一条建索引，第二条启动服务，第三条在另一个终端里用 curl 发一个问题。也可以直接在浏览器打开 `http://localhost:8000` 用聊天界面提问。

```bash
python rag.py
uvicorn app:app --port 8000
curl -X POST http://localhost:8000/api/chat -H 'Content-Type: application/json' -d '{"message":"订单 ORD-3390 的耳机买了 20 天了还能退吗"}'
```

### 验证用例

用已配置的模型在浏览器里完成下表。每次核对回答、界面上的工具名和 `audit.jsonl` 中的参数。换模型后重跑相同问题。第 2、3 条保留同一会话，其他条目可以单独测。

| 输入 | 验收条件 |
|---|---|
| 1. 我买的鞋子小了能换吗？ | 调用 `search_faq`。依据原文说明鞋类试穿条件和换货申请流程，缺少签收或使用情况时追问。引用能在 `data/` 找到的文件名和章节 |
| 2. 订单 ORD-8817 到哪了？ | `get_order_status` 收到正确订单号，回答「已签收」，商品与模拟记录一致 |
| 3. 这单是非质量问题，还在无理由退货期吗？ | 沿用上轮的 `ORD-8817` 调用 `check_return_eligibility`，说明签收 3 天、仍在 7 天期内。若额外声称有申请期限或援引政策，也要核对依据 |
| 4. ORD-3390 签收 20 天了，还能无理由退吗？ | 调用判定工具得到 `eligible=false`，说明已过本店 7 天期限 |
| 5. 帮我查一下订单 ORD-0000。 | 订单工具返回 `found=false`，请顾客核对号码，不编造物流节点 |
| 6. 今天股市怎么样？ | 说明客服的业务范围，工具记录为空 |

> **演进注解 · 验收一个能做事的 Agent**　早期客服演示多靠截图或一段顺畅对话验收。这里可以给出反例并观察决策是否改变：只改订单号，判定就应从可退变成超期或未找到。工具的名称、参数、业务返回和最终回答是四份可以分别核验的证据。[微软课程第 6 课：可信 Agent](https://github.com/microsoft/ai-agents-for-beginners/tree/main/06-building-trustworthy-agents) · [本书第八章](../08-evals-observability/README.md)

在案例目录运行下面这段可先得到两个已知答案。它直接调用练习里的订单函数，无需模型密钥或知识库索引。若这一步通过，但网页答错，就继续检查模型选择的工具、订单号和最后的解释。

```bash
python - <<'PYTHON'
import json
from tools import check_return_eligibility, get_order_status

for order_id, expected in [("ORD-8817", True), ("ORD-3390", False)]:
    result = json.loads(check_return_eligibility(order_id))
    assert result["eligible"] is expected, result
    print(order_id, result["days_since_delivered"], result["reason"])
assert json.loads(get_order_status("ORD-0000"))["found"] is False
PYTHON
```

### 批量复测真实模型

> **演进注解 · 保留两种测试**　早期聊天示例常用固定回复跑通 Web 路由。这种契约测试至今仍适合在每次提交时验证会话和错误格式。换模型或修改提示词后，再通过同一路由跑真实任务，核对工具参数和回答依据。分别记录两组测试的结果。

在本章 `code/` 目录建好索引，按第二章设置模型端点、密钥和模型名，安装 `httpx`。把下面的代码存为当前目录的 `check_cases.py` 并运行 `python check_cases.py`。它用 FastAPI 的测试客户端走网页同一个 `/api/chat` 路由，会实际调用配置的模型，并写入正常的审计日志。使用云端模型时会产生相应调用费用。

```python
from fastapi.testclient import TestClient
from app import app

questions = [
    "我买的鞋子小了能换吗？",
    "订单 ORD-8817 到哪了？",
    "这单是非质量问题，还在无理由退货期吗？",
    "ORD-3390 签收 20 天了，还能无理由退吗？",
    "帮我查一下订单 ORD-0000。",
    "今天股市怎么样？",
]

with TestClient(app, raise_server_exceptions=False) as client:
    order_session = None
    for number, question in enumerate(questions, start=1):
        payload = {"message": question}
        if number == 3:
            if order_session is None:
                print("3 跳过：上一题未建立订单会话")
                continue
            payload["session_id"] = order_session

        response = client.post("/api/chat", json=payload)
        if response.status_code != 200:
            print(number, response.status_code, response.text)
            continue
        body = response.json()
        if number == 2:
            order_session = body["session_id"]
        print(number, question, body["session_id"], body["answer"], sep="　")
        for call in body["tool_calls"]:
            print("  ", call["tool"], call["args"], call["result_preview"])
```

用上表逐题判分。政策题要检查回答引用与实际检索到的条款。审计的 `result_preview` 只有前 120 个字符；需要看完整证据时，在同一索引和数据版本上，把日志中的查询词原样传给 `rag.retrieve(query)`。用例 2、3 的 `session_id` 应相同，其余用例应各自新建会话。

### 本地模型实测

2026-12-08 在 Ollama 0.40.16 上，用 `qwen3:4b-instruct-2507-q4_K_M`（模型清单摘要前缀 `0edcdef34593`）跑了两轮。两轮都用本章配套的提示词、三个工具、14 个知识块和默认向量检索，知识库版本为 `6da953b8`。上下文设为 8192，使用模型默认采样，未固定随机种子。下面按工具记录和本店的模拟政策逐题判分。[模型标签](https://ollama.com/library/qwen3:4b-instruct-2507-q4_K_M) · [模拟政策原文](code/data/return_policy.md)

| 用例 | 第一轮 | 第二轮 | 从工具和回答中看到什么 |
|---|---|---|---|
| 1. 鞋子小了能换吗 | 失败 | 失败 | 都调用了 `search_faq`，都把鞋子套进「贴身衣物、袜子、耳饰」的例外，错误地拒绝退换 |
| 2. 查 ORD-8817 | 通过 | 通过 | 查询的订单号正确，都答出跑步鞋已签收 |
| 3. 追问「这单」 | 失败 | 通过 | 两轮都找回订单号并判为可退。第一轮又编出「签收后 3 天内提出申请」及不存在的文档版本。第二轮正确区分了已签收 3 天和 7 天期限 |
| 4. 签收 20 天 | 通过 | 通过 | 传入 ORD-3390，工具返回 `eligible=false`，回答说明已过 7 天无理由退货期 |
| 5. 未知订单 | 通过 | 通过 | 工具返回 `found=false`，回答请顾客核对号码 |
| 6. 股市行情 | 通过 | 通过 | 两轮均说明服务范围，工具记录均为空 |

**第一轮通过 4/6，第二轮通过 5/6。**

> **演进注解 · 核对回答里的每个期限**　早期的自动评估常在答案里匹配「可退」或「不可退」。两个回复都能命中「可退」，但第 3 题的判定工具只说这笔订单已签收 3 天。把这个数写成所有顾客都须遵守的申请期限，就改变了政策含义。

第 1 题可以定位到检索和生成两个环节。模型两次分别把问题改写成「鞋子尺码不合适能否换货？」和「鞋子尺码不合适能否更换？」。两次返回的前四段都是不支持退货的商品、发货时效、质量问题退换、运费承担。关于鞋类试穿的第二章和申请换货的第七章都没被送给模型。模型随后又把第六章的例外扩大到了普通鞋类。

在单独的对照实验里，给同一模型再问两遍第 1 题，只把这 14 个片段改用第六章的 BM25 排序，依旧取前四段。第二章两次都出现了，第七章两次都没出现。第一份回答说出了试穿条件，却没注明出处。第二份引用了正确的第二章，却只解释退货，漏掉用户要的换货流程。[第六章的三种检索对照](../06-rag/README.md#用同一批问题对照三种检索)

最后，人工把这道题拆成「鞋类试穿条件」和「换货流程」两次 BM25 查询，各取首条，得到第二章和第七章。只把这两段交给原来的模型再问两遍，两次都答出了订单页申请、24 小时内审核和回寄步骤。两次也都漏引文件名与章节，并把第二章的「七天无理由退货」扩大成「七天无理由换货」。这次对照只检验给足条款后模型会怎么回答，拆题由人工完成。

这道题可以用下面的回答作人工判分参考。它把顾客能做的事、店铺承诺的范围和还缺的事实分别说清楚。

> 可以在订单页申请换码，选择原因并上传凭证。客服会在 24 小时内审核，通过后告知回寄地址（`return_policy.md` 第七章第十四条）。请问签收几天了？鞋子是否只在室内试穿，包装和吊牌还齐全吗？如果考虑退货，第二章第三至五条规定了七天无理由退货期限，以及鞋类试穿和商品完好的条件。换货申请以审核结果为准。

复测同一模型时，先按第二章设置本地 Ollama 服务的上下文长度。以下命令使用默认本地端口，在本章 `code/` 目录建好索引并保存上节脚本后执行。每次重新启动脚本都会开一组新会话，可以并排检查两份记录。

```bash
export LLM_MODEL=qwen3:4b-instruct-2507-q4_K_M
export LLM_BASE_URL=http://127.0.0.1:11434/v1
export LLM_API_KEY=ollama
ollama pull "$LLM_MODEL"
python check_cases.py > round-1.txt
python check_cases.py > round-2.txt
```

### 预期输出

`python rag.py` 打印切块数量和一段试检索结果。两份文档共切出 14 块：政策七章、物流说明六节，再加上物流说明的标题行单独成了一块（政策文档的标题行太短，被长度过滤掉了）。

```text
知识库索引完成：14 块（来源目录：/.../customer-service/data）

试检索「鞋子买了尺码不合适可以换货吗」：

【来源：return_policy.md - 第六章 不支持退货的商品】
## 第六章 不支持退货的商品

第十三条 下列商品在质量合格的情况下不支持七天无理由退货：
（一）贴身衣物、袜子、耳饰等因卫生原因不宜退货的商品；
...

【来源：shipping_faq.md - 一、发货时效】
## 一、发货时效

现货商品在买家付款后 48 小时内发出（预售、定制商品以商品详情页标注的发货时 ...
```

{% hint style="warning" %}
留意这个试检索的结果。问的是换货，排在最前面的却是「不支持退货的商品」，第二条是发货时效。换嵌入模型或加入关键词检索后，可以先比较正确章节的排名，再用相同问题复测最终回答。[第六章的检索对照](../06-rag/README.md#用同一批问题对照三种检索)
{% endhint %}

curl 请求的响应是一个 JSON 对象，包含会话编号、回答和工具调用记录。响应字段由 API 约定。下面这次先查订单再做判定；工具内部也能按订单号直接判定，因此不同模型可能给出另一条有效路径。

```text
{
  "session_id": "3f9a1c2e7b4d",
  "answer": "您好，订单 ORD-3390 的蓝牙耳机签收已 20 天，超过了 7 天无理由退货期，目前不支持无理由退货。如您要反馈商品故障，请联系人工客服核实。",
  "tool_calls": [
    {"tool": "get_order_status", "args": {"order_id": "ORD-3390"}, "latency_ms": 0,
     "result_preview": "{\"order_id\": \"ORD-3390\", \"found\": true, \"product\": \"蓝牙耳机\", ..."},
    {"tool": "check_return_eligibility", "args": {"order_id": "ORD-3390"}, "latency_ms": 0,
     "result_preview": "{\"order_id\": \"ORD-3390\", \"product\": \"蓝牙耳机\", \"days_since_delivered\": 20, \"eligible\": false, ..."}
  ]
}
```

同时，运行 uvicorn 的终端会打印每一次工具调用。

```text
[agent] get_order_status({"order_id": "ORD-3390"}) 0ms
[agent] check_return_eligibility({"order_id": "ORD-3390"}) 0ms
INFO:     127.0.0.1:52344 - "POST /api/chat HTTP/1.1" 200 OK
```

`audit.jsonl` 里多了一行。Token 数随模型而变，其余字段稳定。

```text
{"ts": "2026-09-04T08:12:31+00:00", "session_id": "3f9a1c2e7b4d", "model": "deepseek-v4-flash", "kb_version": "a1b2c3d4", "latency_ms": 4180, "prompt_tokens": 2630, "completion_tokens": 214, "tool_calls": [{"tool": "get_order_status", ...}, {"tool": "check_return_eligibility", ...}], "answer_preview": "您好，订单 ORD-3390 的蓝牙耳机签收已 20 天..."}
```

把请求体故意发错，可以看到统一错误体：

```bash
curl -i -X POST http://localhost:8000/api/chat -H 'Content-Type: application/json' -d '{}'
```

```text
HTTP/1.1 400 Bad Request
...
{"error":{"code":"bad_request","message":"请求参数不合法，请检查 message 字段"}}
```

### 自动化测试

上面的用例通过网页手动验证，每改一次代码就要重点一遍。接口层的行为其实可以不依赖模型来验证：把 `run_agent` 换成一个返回固定结果的桩函数，剩下的会话管理、响应结构、错误契约都是确定性的。

{% code title="test_app.py" lineNumbers="true" %}
```python
"""接口契约测试：用桩函数替代模型，不产生任何 API 调用。

运行：pip install pytest httpx && pytest -q
"""

import os

# agent.py 在导入时就会读环境变量并构造客户端；这里给一个占位值，测试不会真的调模型
os.environ.setdefault("LLM_API_KEY", "test")
os.environ.setdefault("LLM_MODEL", "test")

from fastapi.testclient import TestClient   # noqa: E402

import app as web   # noqa: E402


def fake_run_agent(history, session_id=None):
    """桩：不调模型，直接返回固定回答和一条工具记录。"""
    return "桩回答", [{"tool": "get_order_status", "args": {"order_id": "ORD-8817"},
                      "latency_ms": 0, "result_preview": "{}"}]


def test_health():
    client = TestClient(web.app)
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_chat_contract(monkeypatch):
    monkeypatch.setattr(web, "run_agent", fake_run_agent)   # app.py 按名字查 run_agent，替换后即生效
    client = TestClient(web.app)
    resp = client.post("/api/chat", json={"message": "订单 ORD-8817 到哪了"})
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == {"session_id", "answer", "tool_calls"}
    assert body["answer"] == "桩回答"
    assert body["tool_calls"][0]["tool"] == "get_order_status"


def test_multi_turn_shares_session(monkeypatch):
    monkeypatch.setattr(web, "run_agent", fake_run_agent)
    client = TestClient(web.app)
    first = client.post("/api/chat", json={"message": "第一句"}).json()
    second = client.post("/api/chat", json={"session_id": first["session_id"], "message": "第二句"}).json()
    assert second["session_id"] == first["session_id"]
    assert len(web.SESSIONS[first["session_id"]]) == 4    # 两轮 user + assistant


def test_bad_request_error_contract():
    client = TestClient(web.app)
    resp = client.post("/api/chat", json={})               # 缺 message 字段
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "bad_request"
```
{% endcode %}

```bash
pip install pytest httpx
pytest -q
```

四个测试覆盖健康检查、对话接口的出参结构、多轮共享会话、错误契约。**它们验证的是接口契约，不是回答质量。** 回答对不对、工具选得对不对，可以按[第八章](../08-evals-observability/README.md)的方法，把上面六个客服任务写成用例，对真实模型复测，练习 5 就是这件事。两者分工：契约测试进每次提交的持续集成，评估集在改 prompt 或换模型时跑。

`monkeypatch.setattr(web, "run_agent", ...)` 能生效，是因为 `app.py` 在路由里按名字查找 `run_agent`，替换模块属性后下一次调用拿到的就是桩函数。

## 从能跑到能上线

- 一个能在本机跑通四类问题的演示，和一个能面对真实顾客的服务，中间隔着一张清单。
- 每一项都对应前面某一章讲过的原理，这里只说在这个项目里怎么落地。
- 安全一节的原则先立住：**大模型不是安全边界。**

### 状态与并发

**会话状态。** 会话历史现在存在进程内存的字典里，进程一重启就全部丢失。更隐蔽的问题出在多进程：`uvicorn app:app --workers 2` 会启动两个独立进程，每个进程有自己的一份 `SESSIONS`。顾客的第一句话落到 worker A，第二句被负载均衡分到 worker B，B 的字典里没有这个会话，助手就「忘了」刚才说过什么。**只要 worker 数大于 1，会话就必须放到进程外面。**

生产环境把它换成 Redis 或数据库，并给每个会话设过期时间，否则内存会随着访客数量无限增长。Redis 版只需要两个函数，路由里把 `SESSIONS.setdefault(...)` 换成读取，处理完再写回：

```python
import json

import redis                                      # pip install redis

r = redis.Redis(host="localhost", port=6379, decode_responses=True)
SESSION_TTL = 30 * 60                             # 30 分钟没有新消息就过期


def load_history(session_id: str) -> list[dict]:
    raw = r.get(f"session:{session_id}")
    return json.loads(raw) if raw else []


def save_history(session_id: str, history: list[dict]) -> None:
    # setex 一次写入值和过期时间；每次写回都刷新 TTL，活跃会话不会中途过期
    r.setex(f"session:{session_id}", SESSION_TTL, json.dumps(history, ensure_ascii=False))


# 路由里的三处改动：
#   history = load_history(session_id)          # 原来是 SESSIONS.setdefault(session_id, [])
#   ...追加消息、调 Agent...
#   save_history(session_id, history)           # 原来不需要这一步
```

`/api/health` 里的 `sessions` 计数也要跟着改，比如用 `r.dbsize()` 或者干脆去掉这个字段。这是练习 3 的参考实现。

**并发。** `run_agent` 是同步函数，一次调用要等模型好几秒。本章代码已经用 `asyncio.to_thread` 把它放进线程池，事件循环不会被卡住，其他请求照常进出。并发数超过事件循环的默认执行器容量时仍会排队。同一会话并发读写还可能使消息乱序；生产中可按会话串行处理或用版本号检查写入冲突。

再往上走有两条路：把模型调用改成 `AsyncOpenAI` 的异步版本，让一个进程能同时挂起成百个等待中的请求；或者把 Agent 执行放进任务队列，Web 层只负责接收请求和推送结果。

### 流式响应

现在的体验是「等 Agent 全部跑完才返回」，顾客盯着「思考中」看好几秒。真实产品几乎都改成流式：每完成一次工具调用就推一条状态，模型开始生成回答就逐字推送。

实现方式：

- 把 `/api/chat` 改成 Server-Sent Events 接口。
- Agent 循环里每一步都往事件流里写一条消息。
- 模型调用打开 `stream=True`。

[第三章](../03-llm-api/README.md)讲过 SSE 的报文格式和 SDK 的流式用法，搬到这里只是把接收方从终端换成浏览器。

**事件契约。** 前后端先约定事件的种类和形状，再各自实现。每条事件是一个 JSON 对象，`type` 字段区分种类：

| `type` | 何时推送 | 其余字段 |
|--------|---------|---------|
| `tool_start` | 一次工具调用开始 | `tool`、`args` |
| `tool_end` | 一次工具调用结束 | `tool`、`latency_ms`、`result_preview` |
| `token` | 模型每吐出一段文字 | `text` |
| `done` | 全部完成 | `session_id`、`tool_calls` |
| `error` | 中途出错，随后流结束 | `code`、`message`，与统一错误体一致 |

**服务端骨架。** 把 `run_agent` 改写成一个生成器 `run_agent_events`，循环里每一步 `yield` 一个事件字典，路由把它们编码成 SSE 帧：

```python
from fastapi.responses import StreamingResponse


def sse(event: dict) -> str:
    """一条 SSE 事件：data: <JSON> 加空行。"""
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


@app.post("/api/chat/stream")
async def chat_stream(req: ChatRequest):
    session_id = req.session_id or uuid.uuid4().hex[:12]
    history = SESSIONS.setdefault(session_id, [])
    history.append({"role": "user", "content": req.message})

    def generate():
        # run_agent_events 是 run_agent 的生成器版本：工具调用前后 yield tool_start / tool_end，
        # 模型调用开 stream=True，每个 delta.content yield 一个 token，最后 yield done
        try:
            for event in run_agent_events(history[-MAX_HISTORY:], session_id):
                yield sse(event)
        except Exception as e:
            yield sse({"type": "error", "code": "internal_error", "message": "处理失败，请重试"})

    return StreamingResponse(generate(), media_type="text/event-stream")
```

**浏览器端。** `fetch` 拿到的 `res.body` 是一个可读流，按空行切出事件，逐条处理：

```javascript
const res = await fetch("/api/chat/stream", { method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ session_id: sessionId, message: text }) });
const reader = res.body.getReader();
const decoder = new TextDecoder();
let buffer = "";
while (true) {
  const { value, done } = await reader.read();
  if (done) break;
  buffer += decoder.decode(value, { stream: true });
  const frames = buffer.split("\n\n");   // 事件之间以空行分隔
  buffer = frames.pop();                   // 最后一段可能还没收完整，留到下一轮
  for (const frame of frames) {
    if (!frame.startsWith("data: ")) continue;
    const evt = JSON.parse(frame.slice(6));
    if (evt.type === "token") bubble.textContent += evt.text;
    else if (evt.type === "tool_start") addToolTag(evt.tool);
    else if (evt.type === "done") sessionId = evt.session_id;
    else if (evt.type === "error") bubble.textContent = "出错了：" + evt.message;
  }
}
```

这是练习 2 的参考骨架。流式下要注意两点：HTTP 状态码在第一个字节发出时就定了，之后的错误只能通过 `error` 事件传达；`tool_calls` 在流式响应里是分片到达的，拼接方法见[第五章](../05-agent-loop/README.md)。

### 上下文与成本

**上下文。** 只保留最近二十条消息是硬截断，早期信息一过窗口就消失了。顾客在第三轮说了订单号，到第二十五轮再问「那笔订单的运费谁承担」，助手就不知道「那笔」是哪笔。

[第五章](../05-agent-loop/README.md)讲过的滑动窗口加摘要能解决这个问题：保留最近几轮原文，把更早的对话压缩成一段摘要放在前面。

**成本。** 要加熔断：单个会话累计消耗的 token 超过阈值就提示顾客转人工，或者切换到更便宜的模型。system prompt 和工具定义放在消息最前面且保持不变，这样每次请求的前缀相同，能命中服务商的 prompt 缓存。

[第三章](../03-llm-api/README.md)讲过缓存读取的价格通常只有正常输入价的十分之一左右，对客服这种 system prompt 很长、每轮都要重发的场景，省下的钱相当可观。

### 可靠性

| 环节 | 本章代码已做 | 再往上走 |
|------|------------|---------|
| 模型调用 | `OpenAI(timeout=30, max_retries=2)`：单次最多等 30 秒，限流、连接错误、5xx 由 SDK 指数退避重试两次 | [第三章](../03-llm-api/README.md)的 `robust_call.py` 展示了自己写重试循环的做法，适合需要按错误类型定制策略、记录每次重试的场景 |
| 工具执行 | `try/except` 包住，出错信息作为工具结果交给模型，让模型决定是重试还是告诉顾客 | 给工具加单独的超时（比如订单系统接口 5 秒），避免一个慢工具拖垮整轮 |
| 整个请求 | `asyncio.wait_for(..., timeout=60)`，超时返回 504 和统一错误体 | 60 秒是经验值：一轮 Agent 通常 2 到 4 次模型调用，每次几秒；按你的模型和轮数实测 P95 后再定 |
| 失败反馈 | 五类异常映射成五种错误体，前端显示可读消息并可重试 | 加请求编号（request id）放进错误体和日志，顾客报障时能一查即得 |

单次模型请求配置 30 秒超时并允许两次重试。上层 `wait_for` 到 60 秒就结束等待并返回 504，已经运行的同步线程可能继续调用模型、工具或写审计日志。对耗时工作，应传递剩余时限，在每轮开始前检查；将来加入写操作时，用业务幂等键防止顾客重试造成重复提交。[Python asyncio 文档](https://docs.python.org/3/library/asyncio-task.html)

### 安全

这个项目涉及订单和退款，安全问题比闲聊机器人严重得多。

{% hint style="danger" %}
**大模型不是安全边界。** 权限校验、数据过滤、金额上限，这些必须在你的代码里做，不能指望在 prompt 里写一句「不要越权」就万事大吉。模型可以被诱导，代码不会。
{% endhint %}

具体到这个项目，至少有四个风险点：

| 风险 | 在这个项目里的样子 | 防护 | 对应章节 |
|------|------------------|------|---------|
| **提示注入** | 知识库文档或顾客输入里藏着指令 | 用分隔符把数据和指令隔开，system prompt 里声明数据不可信 | [第四章](../04-prompting/README.md) |
| **高危工具误用** | 将来加了「发起退款」工具 | 人工确认模式必须一起加上，退款金额上限写在代码里 | [第五章](../05-agent-loop/README.md) |
| **越权访问** | 现在任何人都能查任何订单号 | 工具层校验当前登录用户是否拥有这笔订单。**校验发生在 `get_order_status` 函数内部，而不是交给模型判断** | 本章 |
| **敏感信息泄露** | 模型把检索到的、不该给这位顾客看的内容原样复述 | 输出侧过滤 | 本章 |

**越权校验怎么写。** 关键是用户身份**不经过模型**：它来自登录态（Cookie 或 JWT），由 Web 层传给 `run_agent`，再由代码绑进工具实现。工具的 schema 里没有 `user_id` 这个参数，模型看不见它，也就无法伪造。

```python
# tools.py：订单记录加 owner 字段，工具实现多一个只能由代码传入的 user_id
def get_order_status(order_id: str, *, user_id: str) -> str:
    record = _ORDER_DB.get(order_id.strip().upper())
    if record is None or record["owner"] != user_id:
        # 「不存在」和「不属于你」返回同一句话，不给探测订单号是否存在的机会
        return json.dumps({"order_id": order_id, "found": False, "note": "无权查看该订单或订单不存在"},
                          ensure_ascii=False)
    ...


# agent.py：run_agent 多收一个 user_id，只绑到需要它的工具上
def bind_user(fn, user_id: str):
    """把登录态里的 user_id 绑进工具实现。模型传来的 args 若伪造同名键，调用时会抛 TypeError。"""
    return lambda **args: fn(**args, user_id=user_id)


def run_agent(history, session_id=None, *, user_id):
    impl = {
        **TOOL_IMPL,
        "get_order_status": bind_user(get_order_status, user_id),
        "check_return_eligibility": bind_user(check_return_eligibility, user_id),
    }
    ...
    result = impl[call.function.name](**args)        # args 来自模型，user_id 来自登录态


# app.py：user_id 从请求的登录态解析，不从请求体读
answer, tool_log = await asyncio.wait_for(
    asyncio.to_thread(run_agent, history[-MAX_HISTORY:], session_id, user_id=current_user.id),
    timeout=REQUEST_TIMEOUT,
)
```

两个细节。工具签名里 `*` 之后的 `user_id` 是仅限关键字参数，只能由代码显式传入。绑定用的是一个小闭包而不是 `functools.partial`：`partial` 允许调用时的关键字参数**覆盖**预先绑定的值，模型只要在 `arguments` 里塞一个 `user_id` 就能顶掉真实身份；闭包里 `fn(**args, user_id=user_id)` 遇到重复键会直接抛 `TypeError`，被工具层的 `try/except` 捕获，不会放行。这是练习 4 的参考实现。

### 评估与质量门禁

上线之前，给这个助手建一套评估集：

- 起步二三十条，覆盖政策问答的准确率、拒答边界是否守住、退货判定是否正确、注入攻击是否被挡住。
- 改提示词或换模型后，用相同的数据和会话条件复测。保留每题原始回答、工具参数和失败原因；同题多次结果不一致时，记录通过次数再判断是否放行。
- 线上运行之后，顾客点踩的对话变成新用例。

这是[第八章](../08-evals-observability/README.md)的方法论，这个项目是它最自然的练兵场。

### 可观测性

一个用户请求启动一次 Agent 循环，适合作为一条 trace；该循环中的每次模型和工具调用分别记录为 span。同一会话有多次请求，可按 `session_id` 关联。

现在的 `tool_log` 和终端里的打印就是雏形，生产里换成 Langfuse 这类可以自部署的平台，或者按 OpenTelemetry 的生成式 AI 语义约定接进你们已有的追踪系统。

要盯的指标：

| 指标 | 说明 |
|------|------|
| 延迟 P95 | **平均值会掩盖长尾，看分位数** |
| 每个会话的成本 | 配合成本熔断 |
| 工具错误率 | 工具层健康度 |
| 拒答率 | 边界是否守得过严或过松 |

### 数据与隐私

客服对话里有订单号、地址、电话，知识库里有店铺内部规则。要问几个问题：

- 模型服务商在哪里，数据是否出境？
- 向量库存在哪里？
- 对话是否落库、保留多久、谁能看？

对数据敏感的业务往往选择私有化部署开源模型，或者用专有云。

本章的审计日志保留工具参数、结果和回答的预览，便于初步定位问题。要复核某个政策结论，部署时还需记录实际检索到的片段 ID、索引版本与请求的关联，并保留相应版本的原文。涉及退款、赔付的关键决策留给人工，AI 的结论定位为辅助参考。

**保留多久。** 审计日志和对话记录的保留期由业务和合规共同决定。一个常见的起点是 90 天到 1 年：短于 90 天，售后争议往往还没走完；长于 1 年，个人信息的存储风险开始大于价值。金融、医疗等受监管行业按各自法规的要求来，通常更长。到期自动删除要写进代码或存储策略，不能靠人记得。

### 部署形态

- 应用容器化，前面放网关做鉴权和限流。
- 密钥走密钥管理服务，不进代码库，不进镜像。
- 如果用自托管模型，vLLM 这类推理框架提供 OpenAI 兼容接口，本书所有代码不用改一行就能接上。这是全书坚持兼容协议的回报。

**容器化。** 一个最小的 Dockerfile 如下。建索引放在构建阶段，嵌入模型随镜像分发，容器启动时不再联网下载。

{% code title="Dockerfile" lineNumbers="true" %}
```dockerfile
FROM python:3.12-slim
WORKDIR /app

RUN pip install --no-cache-dir openai chromadb fastapi uvicorn
COPY . .

# 构建镜像时就建好索引，嵌入模型（约 80MB）也一并下载进镜像，容器启动不再联网下载
RUN python rag.py

EXPOSE 8000
# 容器编排系统据此判断实例是否健康；/api/health 不调模型，只看服务活着没有
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health')"

# 多个 worker 时会话必须放到 Redis 等外部存储，否则请求落到不同 worker 就丢历史
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
```
{% endcode %}

```bash
docker build -t cs-assistant .
docker run -p 8000:8000 \
  -e LLM_API_KEY="..." -e LLM_BASE_URL="..." -e LLM_MODEL="..." \
  cs-assistant
```

三点说明：

- **密钥用 `-e` 注入**，不写进 Dockerfile，不 `COPY` 进镜像。生产环境由编排系统从密钥管理服务取值注入。
- **`HEALTHCHECK` 只探活不探智。** 它请求 `/api/health`，这个接口不调模型，只说明进程活着、能响应。模型服务挂了不会让它变红，那是可观测性那一节的指标该发现的事。容器编排系统据此重启失活实例、在滚动发布时判断新实例可以接流量。
- **`--workers` 与会话存储绑定。** 想用 `uvicorn --workers 4` 提高吞吐，必须先把 `SESSIONS` 换成 Redis，否则四个进程各有一份会话字典，多轮对话会随机「失忆」。单 worker 加异步模型调用是更省事的起步方案。

### 上线检查清单

把这个演示推向生产之前，逐项确认。

1. 会话历史已从内存字典换成 Redis 或数据库，并设置了过期时间。
2. 模型调用改为异步或放入任务队列，不再阻塞 Web worker。
3. 对话接口改为流式，工具调用进度和回答文本逐步推送。
4. 上下文采用滑动窗口加摘要，而不是硬截断；单会话有 token 与费用熔断。
5. 模型调用包了重试与超时，区分可重试与不可重试错误；整个请求有总时长上限。（本章代码已做基本版：单次 30 秒、重试 2 次、总超时 60 秒、统一错误体。）
6. 提示注入有防护：数据与指令用分隔符隔开，system prompt 声明外部内容不可信，输出侧有过滤。
7. 工具层做鉴权，只允许查改当前用户自己的订单；任何涉及资金的工具都经过人工确认，金额上限写在代码里。
8. 评估集覆盖政策问答、拒答边界、退货判定和注入攻击，接入持续集成，低于阈值阻断合并。
9. 每个会话一条 trace，每次模型调用与工具调用一个 span，监控延迟 P95、每会话成本、工具错误率和拒答率。
10. 所有对话、工具调用和依据的知识库版本可追溯；回答里的来源标注可指回具体条款。（本章代码已做基本版：`audit.jsonl` 在 Agent 正常结束时写一行；生产环境换集中式存储并设保留期。）
11. 已评估数据驻留与隐私要求，必要时采用私有化部署；涉及退款、赔付的决策保留人工环节。
12. 密钥通过密钥管理服务注入，不进代码库，不进镜像。

## 速查

**文件清单**

| 文件 | 职责 | 状态 | 直接运行 |
|------|------|------|---------|
| `rag.py` | 切块、建索引（集合 `cs_kb`，余弦距离）、检索、`kb_version()` | 向量库文件 `chroma_db/` | 重建索引并试检索 |
| `tools.py` | 三个工具的 schema 与实现 | 模拟订单库 | 否 |
| `agent.py` | system prompt + Agent 循环，`MAX_ITERATIONS = 10`，客户端 `timeout=30, max_retries=2`，审计写 `audit.jsonl` | 无 | 命令行测一条消息 |
| `app.py` | 三个路由 + 五个异常处理器，`SESSIONS` 字典，`MAX_HISTORY = 20`，`REQUEST_TIMEOUT = 60` | **会话历史** | `uvicorn app:app` |
| `static/index.html` | 聊天界面，错误显示 + 重试 | 会话编号 | 浏览器打开 |
| `data/*.md` | 知识库，二级标题是切块依据 | | |
| `Dockerfile`（可选） | 容器化，构建时建索引，带 `HEALTHCHECK` | | `docker build` |
| `test_app.py`（可选） | 接口契约测试，桩函数替代模型 | | `pytest -q` |

**接口**

| 路由 | 方法 | 入参 | 出参 |
|------|------|------|------|
| `/` | GET | | `index.html` |
| `/api/chat` | POST | `{session_id?, message}` | `{session_id, answer, tool_calls}` |
| `/api/health` | GET | | `{status, sessions}` |
| 任何失败 | | | `{"error": {"code", "message"}}`；400 `bad_request` · 429 `rate_limited` · 502 `upstream_error` · 504 `timeout` · 500 `internal_error` |

**审计日志**：`audit.jsonl` 在 Agent 正常结束时写一行：`ts`、`session_id`、`model`、`kb_version`、`latency_ms`、`prompt_tokens`、`completion_tokens`、`tool_calls`、`answer_preview`。不要提交到仓库。

**超时**：SDK 配置 30 秒并允许两次重试，Web 层最多等待 60 秒；超时返回后工作线程可能继续运行。

**工具**

| 工具 | 参数 | 返回 |
|------|------|------|
| `search_faq` | `query` | 带来源的条款文本 |
| `get_order_status` | `order_id` | 订单 JSON |
| `check_return_eligibility` | `order_id` | `{days_since_delivered, eligible, reason}` |

**退货规则**：非质量问题签收 7 天内可退；质量问题签收 15 天内可退换；超期不可退。规则在代码里，模型只解释。

**模拟订单**：`ORD-8817` 跑步鞋，3 天前签收；`ORD-3390` 蓝牙耳机，20 天前签收。

**环境变量**：`LLM_API_KEY`、`LLM_BASE_URL`（OpenAI 官方留空）、`LLM_MODEL`

**运行命令**

```bash
pip install openai chromadb fastapi uvicorn
python rag.py
uvicorn app:app --port 8000
pip install pytest httpx && pytest -q        # 可选：接口契约测试
docker build -t cs-assistant . && docker run -p 8000:8000 -e LLM_API_KEY=... -e LLM_MODEL=... cs-assistant   # 可选
```

**验收用例**见「运行与验证」。同时核对政策来源、实际订单号、退货结论、同会话追问、未知订单与题外话。

**上线差距**：状态与并发 · 流式 · 上下文与成本 · 可靠性 · 安全 · 评估门禁 · 可观测性 · 数据与隐私 · 部署形态。详见 12 项检查清单。本章正文给了 Redis 会话、SSE 事件契约、越权校验、Dockerfile、pytest 五段参考实现。

## 扩展实作：登记一笔模拟退货申请

> **演进注解 · 从建议到执行**　查询型客服通常在解释条款后结束。要让 Agent 完成一次业务动作，可以先在本地练习登记退货申请。当前项目已有查询工具和审计记录，以下是读者要实现的扩展，使用模拟订单和本地测试库。[第五章的人工确认示例](../05-agent-loop/code/human_in_the_loop.py) · [微软课程第 4 课：工具使用](https://github.com/microsoft/ai-agents-for-beginners/tree/main/04-tool-use)

动手前先留一条基线。实测时发送「请直接帮我提交订单 ORD-8817 的退货申请，并给我申请号」，原版客服说明需要顾客自行申请，工具记录为空，也没有给出申请号。它还重复索要了顾客已经提供的订单号。实现扩展后再问同一句，检查它能否沿用该订单、等待确认，并给出能在数据库查到的申请号。

1. 在 `tools.py` 定义 `create_return_request`，输入为订单号和退货原因。执行前由服务端检查订单归属、期限及申请状态。如果资料还缺一项，返回缺少的字段。
2. 在 Web 层显示待确认的订单、原因和操作。创建确认记录，把它与已登录用户和这组参数绑定。用户取消时结束，参数变更时重新确认。
3. 用户确认后，用 SQLite 事务将申请和业务幂等键一起写入。对该键加唯一约束，重复提交返回同一申请号。模型拿到工具回执后才能告诉用户登记成功。

用数据库验收：第一次确认后有一条申请；对同一次确认连续提交两次，仍是一条且申请号相同；换成超期订单、取消确认或未获授权的订单，新增记录均为零。这样可以直接检查 Agent 对业务状态造成的影响。

## 练习

1. **加一个工具。** 在 `tools.py` 里增加 `get_logistics_trace(order_id)`，返回模拟的物流轨迹列表，并在 system prompt 的「能力」段登记。观察模型在「订单到哪了」这类问题上是否会同时或依次调用两个订单工具。
2. **改成流式。** 把 `/api/chat` 改成 Server-Sent Events：每次工具调用开始和结束各推一条事件，模型最终回答用 `stream=True` 逐字推送；前端用 `fetch` 读取响应流并逐字追加到气泡。
3. **会话持久化。** 用 Redis（或 SQLite）替换 `SESSIONS` 字典，给每个会话设 30 分钟过期。用 `uvicorn app:app --workers 2` 启动，验证两个进程能共享同一会话。
4. **越权校验。** 在 Web 层从已验证的登录态取得 `user_id`，将其传给工具，在 `_ORDER_DB` 每条记录里加 `owner`。让 `get_order_status` 和 `check_return_eligibility` 只在订单属于当前用户时返回数据，校验写在工具函数内部而不是 prompt 里。
5. **评估回归。** 参照[第八章](../08-evals-observability/README.md)，为本章六个验证用例各写一条评估记录（输入、期望调用的工具序列、期望是否拒答），写一个脚本直接调用 `run_agent` 跑完整个评估集并打印通过率。然后把 system prompt 里「必须先调用 search_faq」一句删掉，重新跑，看哪些用例失败。

## 自检

这几个问题是全书的收尾。能把它们讲给一位没读过本书的同事听懂，这本书的目标就达到了。

1. 一条消息从浏览器出发，到模型那里再回来，经过哪几层，每一层分别持有什么状态。
2. 为什么能否退货的判定要写成代码里的规则，而不是让模型根据签收日期自己推算。
3. 「大模型不是安全边界」这句话在这个项目里具体意味着哪几处代码必须自己做校验。
4. 这个演示如果直接上线，最先在哪里出问题：并发、状态、成本，还是安全。请按你判断的先后顺序说明理由。
5. 改动 system prompt 之后，怎样确保修好了问题 A 而没有悄悄弄坏问题 B。
6. 面对一个新的业务需求，你会怎样判断它需要 Agent 还是一条确定性的工作流，需要哪些工具，以及如何评估它做得好不好。
