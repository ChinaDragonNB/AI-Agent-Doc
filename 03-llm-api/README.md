# 第三章 调用大模型：API 基本功

前两章把概念和环境都准备好了，从这一章起正式写代码。这一章只做一件事：把「调用一次大模型」这个动作拆开看清楚。

先发出最简单的一次请求，读懂返回的每个字段，然后一层层往下剥：SDK 底下是一个普通的 HTTP POST，流式输出底下是一种叫 SSE 的文本格式。API 之所以设计成这样，又能从模型推理的两个阶段里找到解释。

读完这一章，你能熟练完成四件基本功：单次调用、流式输出、多轮对话、成本核算，并且知道请求失败时该重试还是该放弃。[第五章「工具调用与 Agent 循环」](../05-agent-loop/README.md)里的每一轮循环，本质上仍然是这一章讲的这一次调用。

本章全部代码基于 OpenAI 兼容协议，用官方 `openai` Python SDK 编写。换模型服务只需改[第二章「环境准备」](../02-setup/README.md)里的三个环境变量，代码一行不改。

{% hint style="info" %}
**本章要点**

- 一次调用 = 发一个 `messages` 列表，收一条新消息。返回值里最常用的是 **`content`、`finish_reason`、`usage`** 三个字段。
- **API 是无状态的。** 多轮对话靠应用层每次重发完整历史，对话越长每轮越贵。
- SDK 之下就是一个 **HTTP POST**，流式输出之下是 **SSE**。任何能发 HTTP 的工具都能调大模型。
- 错误分两类：**400 / 401 / 403 / 404 不可重试，429 / 5xx 指数退避加抖动重试。** 429 要先分辨是限流还是余额不足，后者重试无用；整次调用要有总时长上限。
- 工具回合要保留协议要求的调用记录和推理条目，展示给用户的回答单独读取。
- 推理分 **prefill（并行读输入）和 decode（串行写输出）** 两阶段，这解释了输出为什么贵、流式为什么自然、首字延迟和生成速度为什么独立。
- **提示词缓存匹配的是前缀**：稳定内容放前面，变化内容放后面。
{% endhint %}

## 一次调用长什么样

- 输入是一个 `messages` 列表，每条消息有 `role` 和 `content` 两个字段。
- 输出最常用三个字段：`choices[0].message.content`、`choices[0].finish_reason`、`usage`。
- **API 是无状态的**，多轮对话是应用层每次重发完整历史。
- `stream=True` 让返回值变成迭代器，逐段吐出增量文本。

### 最小的一次调用

大模型的对话接口收的是一个消息列表，返回的是一条新消息：

```python
response = client.chat.completions.create(
    model=MODEL,
    messages=[
        {"role": "system", "content": "你是一个耐心的编程老师，回答简洁。"},
        {"role": "user", "content": "用一个生活中的类比解释什么是 API"},
    ],
)
print(response.choices[0].message.content)
```

### 消息的角色

`messages` 里每条消息有两个字段：`role` 说明这句话是谁说的，`content` 是内容。

| role | 含义 |
|------|------|
| `system` | 开发者写给模型的行为准则 |
| `user` | 用户的输入 |
| `assistant` | 模型之前的回答 |
| `developer` | OpenAI 部分模型用于接收应用开发者指令，使用前核对模型文档 |

三种角色怎么分工、怎么写得好，是[第四章「提示词工程与结构化输出」](../04-prompting/README.md)的主题。`system` 在所有兼容端点上都仍然可用，**本书统一用 `system`**。

`content` 除了字符串，还可以是一个列表，用来在同一条消息里混合文字和图片：

```python
{"role": "user", "content": [
    {"type": "text", "text": "这张发票的金额是多少？"},
    {"type": "image_url", "image_url": {"url": "https://example.com/invoice.png"}},
    # 本地图片用 data URL：{"url": "data:image/png;base64,<base64 编码>"}
]}
```

只有带视觉能力的模型接受这种写法，纯文本模型会返回 400。一张图折算成几百到上千个 Token，具体见[第一章「维度四：多模态」](../01-foundations/README.md)。本书的案例只用字符串形式。

### 返回值里的三个字段

| 字段 | 含义 |
|------|------|
| `choices[0].message.content` | 模型的回答正文 |
| `choices[0].finish_reason` | 模型为什么停下来，见下表 |
| `usage` | 本次真实消耗的 Token 数：`prompt_tokens`、`completion_tokens`、`total_tokens` |

`finish_reason` 的取值：

| 取值 | 含义 |
|------|------|
| `stop` | 模型自己说完了 |
| `length` | 撞到 `max_tokens` 上限被截断 |
| `tool_calls` | 模型想调用工具（[第五章](../05-agent-loop/README.md)的主角） |
| `content_filter` | 被服务商的内容过滤拦下 |

{% hint style="warning" %}
看到 `finish_reason == "length"` 时，你拿到的是半句话，**不能当成完整回答处理**。这是新手最常忽略的一个字段。
{% endhint %}

`usage` 由服务端按自家分词器统计，**是跨厂商最准确的计数来源**。算成本、查上下文膨胀，都靠它。

### API 是无状态的

服务端不记得你上一次说了什么。所谓多轮对话，是你每次把完整的历史消息重新发过去，模型看到的永远是一整段对话的文本，然后续写下一句。你在聊天产品里感受到的「记忆」，是应用层用一个列表维护出来的。

```text
第 1 轮请求: [system, user1]
第 2 轮请求: [system, user1, assistant1, user2]
第 3 轮请求: [system, user1, assistant1, user2, assistant2, user3]
```

直接后果：**对话越长，每次请求的输入 Token 越多，费用和延迟随之上涨。**

用一组假设的数字看增长速度：system 300 Token，每轮用户消息 100 Token、助手回复 100 Token。

| 轮次 | 本轮请求的输入 Token | 累计已付费的输入 Token |
|------|--------------------|---------------------|
| 1 | 400 | 400 |
| 2 | 600 | 1,000 |
| 3 | 800 | 1,800 |
| 5 | 1,200 | 4,000 |
| 10 | 2,200 | 13,000 |

单次输入是线性增长，**累计输入是平方级增长**：十轮对话实际付费的输入 Token 是「十轮内容总和」的好几倍，因为前面的每一句都被重发了很多次。对话超过十几轮就必须裁剪历史，[第五章](../05-agent-loop/README.md)讲滑动窗口和摘要压缩时会回到这个问题。

### 流式输出

默认情况下服务端等模型把整段话生成完才一次性返回，用户可能要盯着空白屏幕等十几秒。

加上 `stream=True` 之后，返回值变成一个迭代器，每次吐出一小段增量文本。边收边打印，第一个字几百毫秒就能出现。所有聊天产品都是这么做的。

流式模式下 `usage` 默认不返回，需要额外传 `stream_options={"include_usage": True}`，服务端会在流的末尾多发一块只含 `usage` 的数据。

## SDK 之下是 HTTP

- `client.chat.completions.create(...)` 就是一个 **POST 到 `{base_url}/chat/completions`**，鉴权是一个 `Authorization: Bearer` 头。
- 「OpenAI 兼容」兼容的是这个 HTTP 接口的形状。
- 流式输出的底层是 **SSE**，每块以 `data: ` 开头、空行结束，最后一条是 `data: [DONE]`。
- HTTP 状态码决定重试策略；SDK 把状态码映射成类型化异常，**按类型捕获，不要匹配错误字符串**。

### 一个普通的 POST

SDK 只做了一件事：把参数拼成 JSON，发一个 HTTP POST，再把返回的 JSON 解析成 Python 对象。

{% tabs %}
{% tab title="SDK 写法" %}
```python
from openai import OpenAI

client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
response = client.chat.completions.create(
    model=MODEL,
    messages=[{"role": "user", "content": "你好"}],
)
print(response.choices[0].message.content)
```
{% endtab %}
{% tab title="等价的 HTTP 请求" %}
```http
POST {base_url}/chat/completions
Authorization: Bearer sk-xxx
Content-Type: application/json

{"model": "...", "messages": [{"role": "user", "content": "你好"}], "stream": false}
```
返回一个 JSON，里面有 `choices`、`usage`、`model`、`id` 等字段。
{% endtab %}
{% endtabs %}

鉴权就是一个 `Authorization: Bearer` 头，请求体就是一个 JSON。任何能发 HTTP 的语言和工具，curl、Postman、Java、Go，都能调大模型。

**所谓「OpenAI 兼容」，兼容的就是这个 HTTP 接口的形状**：同样的路径、同样的请求体结构、同样的响应结构。DeepSeek、通义、Gemini、Ollama 都实现了这一套，所以同一段代码换个 `base_url` 就能用。

SDK 提供的价值是类型提示、自动重试、流解析和错误分类这些便利，仅此而已。

### 流式输出的底层：SSE

SSE 全称 Server-Sent Events，是一种基于普通 HTTP 的单向推送格式。服务端不关闭连接，持续写入文本，每条消息以 `data: ` 开头、以空行结束：

```text
data: {"id":"chatcmpl-...","object":"chat.completion.chunk","choices":[{"index":0,"delta":{"role":"assistant","content":""},"finish_reason":null}]}

data: {"id":"chatcmpl-...","object":"chat.completion.chunk","choices":[{"index":0,"delta":{"content":"今天"},"finish_reason":null}]}

data: {"id":"chatcmpl-...","object":"chat.completion.chunk","choices":[{"index":0,"delta":{},"finish_reason":"stop"}]}

data: {"id":"chatcmpl-...","object":"chat.completion.chunk","choices":[],"usage":{"prompt_tokens":12,"completion_tokens":8,"total_tokens":20}}

data: [DONE]
```

| 位置 | 内容 | 说明 |
|------|------|------|
| 每一块 | `delta.content` | 增量文本 |
| 最后一块有内容的 chunk 之后 | `delta` 为空、`finish_reason` 非空 | **`finish_reason` 只在这里出现**，前面所有块都是 `null` |
| 倒数第二块 | `choices` 为空数组，带 `usage` | 开了 `stream_options={"include_usage": True}` 后 OpenAI 多发的统计块，不开就没有 |
| 最后一块 | `data: [DONE]` | 流结束 |

SDK 里的 `for chunk in stream` 做的就是逐行读这个格式、去掉 `data: ` 前缀、解析 JSON。

{% hint style="warning" %}
**流式代码里访问 `chunk.choices[0]` 之前要先判断 `chunk.choices` 非空**，因为统计块的 `choices` 是空数组。

兼容性细节：DeepSeek 在每一块里都带 `usage` 字段，只是除最后一块外都是 `null`。写代码时用「谁非空就取谁」的方式处理，两家都能兼容。
{% endhint %}

**流中途出错怎么办？** 非流式请求出错时你会收到一个 4xx / 5xx 状态码。流式请求不同：HTTP 200 和响应头在第一块数据之前就已经发出，之后再出错，服务端只能用两种方式告诉你：

| 方式 | 表现 | 处理 |
|------|------|------|
| 错误块 | 一条 `data: {"error": {"message": ..., "code": ...}}`，然后流结束 | 解析每块时先检查有没有 `error` 键 |
| 连接中断 | 没收到 `finish_reason` 也没收到 `[DONE]`，读取抛异常 | 按 `APIConnectionError` 处理，已收到的半截文本要标记为不完整 |

判断一个流是否正常结束，看的是**有没有收到 `finish_reason`**，而不是有没有收到 `[DONE]`。本节末尾的 `raw_http.py` 加了对 `error` 键的防御分支。

为什么用 SSE 而不是 WebSocket？大模型场景是单向推送，客户端发一次请求，服务端持续回数据，中途不需要客户端再说话。SSE 就是普通 HTTP，穿透代理和防火墙毫无障碍，实现也简单得多。

```mermaid
sequenceDiagram
    participant C as 客户端
    participant S as 模型服务
    C->>S: POST /chat/completions (stream=true)
    S-->>C: data: {"delta":{"content":"今"}}
    S-->>C: data: {"delta":{"content":"天"}}
    S-->>C: data: {"delta":{},"finish_reason":"stop"}
    S-->>C: data: {"choices":[],"usage":{...}}
    S-->>C: data: [DONE]
```

### HTTP 状态码与重试

请求失败时，服务端用 HTTP 状态码告诉你出了什么事。**分清「该重试」和「不该重试」是生产代码和演示代码的第一个区别。**

| 状态码 | 含义 | 应对 |
|---|---|---|
| 400 | 请求格式错误，参数名或消息结构不对 | 修代码，重试无用 |
| 401 | 密钥无效 | 检查配置，重试无用 |
| 403 | 没有权限，常见于账号未开通该模型 | 检查权限，重试无用 |
| 404 | 模型名不存在 | 查官网模型列表，重试无用 |
| 402 | 余额不足（DeepSeek 等厂商用它） | 充值，重试无用 |
| 429 | 限流（每分钟请求数或 Token 数超限），**也可能是余额不足** | 先分辨：限流则指数退避重试，优先读 `Retry-After` 头；余额不足则报警 |
| 500 / 502 / 503 | 服务商故障 | 指数退避重试，考虑降级到备用服务 |

**429 要分辨两种情况。** OpenAI 把「限流」和「余额不足」都用 429 返回，区别在错误体：限流的 `message` 是 `Rate limit reached ...`，余额不足的 `code` 是 `insufficient_quota`。DeepSeek 用独立的 402 表示余额不足。限流等几秒就好，余额不足等多久都没用，**重试逻辑里要先读错误体再决定**。`robust_call.py` 里的 `is_quota_error` 就是做这件事的。

**指数退避**：失败后等 1 秒、2 秒、4 秒、8 秒再试，每次等待时间翻倍，并加一点随机抖动。

**总时长上限**：重试次数之外还要有一条总预算，比如整次调用不超过 60 秒。四次重试加上每次 20 秒的超时，最坏情况可能拖到一分半，而调用方通常等不了那么久。做法是开始时记下截止时间，每次准备等待前先检查「等完这一轮还来得及吗」，来不及就直接放弃。这条规则在 Agent 循环里尤其重要，一次调用卡死会拖住整个任务。

{% hint style="warning" %}
**抖动很重要。** 如果你的服务有二十个实例同时收到 429，它们同时等 2 秒再同时重试，服务端会再次被打爆，这叫**重试风暴**。
{% endhint %}

### SDK 的异常类型

`openai` SDK 把状态码映射成了类型化的异常。**写 `except` 时按类型捕获，不要去匹配错误信息字符串。**

| 异常 | 对应 | 可重试 |
|------|------|--------|
| `AuthenticationError` | 401 | 否 |
| `PermissionDeniedError` | 403 | 否 |
| `NotFoundError` | 404 | 否 |
| `BadRequestError` | 400 | 否 |
| `RateLimitError` | 429 | 是 |
| `InternalServerError` | 500 以上 | 是 |
| `APIConnectionError` | 网络层连不上 | 是 |
| `APITimeoutError` | `APIConnectionError` 的子类，超时 | 是 |

继承关系如下，写 `except` 时从具体到宽泛排列：

```text
openai.APIError                       所有异常的根类
├── APIStatusError                    收到了 HTTP 响应，status_code 可读
│   ├── BadRequestError (400)
│   ├── AuthenticationError (401)
│   ├── PermissionDeniedError (403)
│   ├── NotFoundError (404)
│   ├── ConflictError (409)
│   ├── UnprocessableEntityError (422)
│   ├── RateLimitError (429)
│   ├── InternalServerError (>= 500)
│   └── 其他状态码（如 402）直接是 APIStatusError
└── APIConnectionError                没收到响应：连不上、被重置
    └── APITimeoutError               超时
```

{% hint style="warning" %}
`robust_call.py` 关闭 SDK 自动重试，自行处理连接错误、限流和 5xx，遇到 409 或 422 会抛出异常。这是本例采用的策略。使用 SDK 默认策略时，408 和 409 也会触发重试。给写操作设计重试前要核对业务幂等性。[openai-python 的重试规则](https://github.com/openai/openai-python#retries)
{% endhint %}

### SDK 自带的重试与超时

- SDK 对连接错误和 HTTP 408、409、429、5xx **默认自动重试 2 次**，带指数退避。
- **默认超时 600 秒。**
- 两者都可在创建客户端时改，也可针对单次调用用 `client.with_options(timeout=60.0, max_retries=5)` 覆盖。

超时有两个维度需要分开想：

| 维度 | 含义 | 建议 |
|------|------|------|
| 连接超时 | 几秒内建立不了 TCP 连接 | 设短一点 |
| 读超时 | 流式模式下指**两块数据之间的间隔**，不是整个请求的总时长 | 一个慢慢生成十分钟的流可能永远不触发读超时 |

所以生产环境里的 Agent 还要**在应用层再设一个总时长兜底**，防止某一次调用把整个流程卡死。非流式调用用 `timeout` 就够；流式调用要在读循环里自己计时：

```python
import time

DEADLINE = 30.0                      # 整个流最多允许 30 秒
start = time.monotonic()
truncated = False
for chunk in stream:
    if time.monotonic() - start > DEADLINE:
        truncated = True
        stream.close()               # 主动断开，服务端随即停止生成
        break
    if chunk.choices and chunk.choices[0].delta.content:
        print(chunk.choices[0].delta.content, end="", flush=True)
if truncated:
    print("\n[超过总时长，输出不完整]")
```

超时截断的输出和 `finish_reason == "length"` 一样，**是半截回答，不能当完整结果往下传**。`streaming.py` 里带了这段逻辑。

{% hint style="info" %}
`openai` SDK 从 3.0 起底层 HTTP 库换成了 `httpx2`，安装 SDK 时不再自动安装 `httpx`。本章最后一个案例要用 `httpx` 直接发请求，所以要单独安装它。

如果你在旧文章里看到把 `httpx.Timeout` 对象传给 SDK 的写法，在新版本上要换成 `httpx2.Timeout`。
{% endhint %}

## Chat Completions 与 Responses API

本书用 Chat Completions 显式传递消息。OpenAI 对新项目推荐 Responses，它用条目表示消息、推理和工具动作。Ollama 等兼容服务实现了其中一部分，选择接口时要核对端点、模型和所需功能。[OpenAI 迁移指南](https://developers.openai.com/api/docs/guides/migrate-to-responses) · [Ollama 兼容性说明](https://docs.ollama.com/api/openai-compatibility)

### 两套接口的差异

| 概念 | Chat Completions | Responses |
|---|---|---|
| 输入 | `messages` 列表 | `input`（字符串或条目列表），加顶层 `instructions` |
| 输出 | `choices[0].message` | `output` 条目列表，SDK 提供 `output_text` 便捷属性 |
| 多轮 | 自己维护并回传全部历史 | 可用 `previous_response_id` 让服务端接上文 |
| 结构化输出 | `response_format` | `text.format` |
| 工具定义 | `{"type":"function","function":{"name":...}}` 两层嵌套 | `{"type":"function","name":...}` 扁平 |
| 工具调用往返 | `message.tool_calls` 与 `role: "tool"` 消息 | `function_call` 条目与 `function_call_output` 条目 |

同一个「问一句话」在两套接口下写出来：

```python
# Chat Completions
r = client.chat.completions.create(
    model=MODEL,
    messages=[{"role": "system", "content": "回答简洁"},
              {"role": "user", "content": "什么是 API"}],
)
print(r.choices[0].message.content)

# Responses（使用支持该请求的端点和模型）
r = client.responses.create(
    model=MODEL,
    instructions="回答简洁",
    input="什么是 API",
)
print(r.output_text)
```

### 迁移一轮工具调用

> **演进注解 · 工具结果如何配对**　Chat Completions 把工具请求放在 assistant 消息里，用 `role="tool"` 和 `tool_call_id` 交还结果。Responses 使用 `function_call_output`，其中的 `call_id` 对应原 `function_call.call_id`。早期 Assistants API 的 thread/run 模式已于 2026-08-26 下线。[函数调用指南](https://developers.openai.com/api/docs/guides/function-calling) · [Assistants 迁移指南](https://developers.openai.com/api/docs/assistants/migration)

在 OpenAI Responses 中，读完 `response.output` 里的全部调用，再执行本地工具。使用托管状态时，用 `previous_response_id=response.id` 续接，将各条工具结果放进下一次 `input`；有应用级 `instructions` 时每次请求都传入。手动管理历史时，保留服务端返回的输出条目，再追加工具结果。循环以最终答复、轮数或预算为停止条件。[OpenAI 函数调用示例](https://developers.openai.com/api/docs/guides/function-calling)

### 推理模型的返回多了什么

用推理模型跑本章的代码，返回值会多出一些字段。各家的做法不同：

| 厂商 / 接口 | 思考内容在哪 | 思考量在哪 |
|------------|-------------|-----------|
| DeepSeek 等（Chat Completions） | `message.reasoning_content`，流式时在 `delta.reasoning_content` | 计入 `usage.completion_tokens` |
| OpenAI（Chat Completions） | 默认不返回思考内容 | `usage.completion_tokens_details.reasoning_tokens` |
| OpenAI（Responses） | `output` 里独立的 `reasoning` 条目 | `usage.output_tokens_details.reasoning_tokens` |

读取时用 `getattr` 防字段不存在，这样同一段代码在推理模型和普通模型上都能跑：

```python
msg = response.choices[0].message
thinking = getattr(msg, "reasoning_content", None)
if thinking:
    print("思考过程:", thinking[:200], "...")
print("最终回答:", msg.content)
details = getattr(response.usage, "completion_tokens_details", None)
print("思考 Token:", getattr(details, "reasoning_tokens", "未提供"))
```

{% hint style="warning" %}
**演进注解 · 工具回合要保留什么**　早期纯文本聊天常只保存用户问题和助手正文。OpenAI Responses 的推理模型手动管理历史时，工具往返需保留随调用返回的 reasoning 条目。DeepSeek 思考模式在请求带 `tools` 时要求后续请求完整回传 `reasoning_content`，包括模型未调用工具的回合。可按官方示例保留完整 assistant 消息；顾客界面只展示最终答复。第九章的跨轮会话只存正文，接这类端点时需扩展历史存储。[DeepSeek 思考模式的工具调用](https://api-docs.deepseek.com/guides/thinking_mode/) · [OpenAI 推理模型工具回传](https://developers.openai.com/api/docs/guides/function-calling)
{% endhint %}

思考内容按输出 Token 计费，一道难题的思考量可能是最终答案的几倍到几十倍，成本核算时要把它算进去。

## 为什么 API 长这样

- 推理分 **prefill** 和 **decode** 两个阶段，本节的全部解释都从这里出发。
- **KV Cache** 决定了上下文窗口上限，也是提示词缓存的原理。
- **采样**解释了 `temperature=0` 为什么不保证一致，也解释了幻觉从哪里来。
- **BPE 分词**解释了各家 Token 数为什么不通用。

上面讲的是「怎么调」。这一节往下再挖一层，看模型推理的过程，很多 API 层面的设计和计费规则都能从这里找到解释。

### 两个阶段：prefill 与 decode

```text
输入 token ──► [ prefill：并行算完全部输入 ] ──► [ decode：逐 token 串行生成 ] ──► 输出 token
                 吃算力，输入越长越慢，但整体并行        每生成一个都要回看前文，瓶颈在显存带宽
```

| 阶段 | 做什么 | 特点 | 瓶颈 |
|------|--------|------|------|
| prefill | 把全部输入 Token 一次性算完，建立对上文的理解 | 并行，很快 | 算力 |
| decode | 一个 Token 一个 Token 往外生成，每个都要回看前面全部内容 | 串行，慢 | 显存带宽 |

这两个阶段解释了三件事：

1. **为什么输出 Token 比输入 Token 贵好几倍。** 逐步解码与并行读取的计算开销不同，实际单价由服务商按型号和档位公布。
2. **为什么大模型天然适合流式输出。** Token 本来就是一个一个蹦出来的，攒齐了再发才是浪费。
3. **为什么「首字延迟」和「生成速度」是两个独立的指标。** 首字延迟主要取决于 prefill，输入越长越慢；生成速度取决于 decode，和输入长度关系不大。做性能优化时，得先判断慢在哪个阶段。

### KV Cache 与提示词缓存

Transformer 架构生成每个新 Token 时，都要和前面所有 Token 做注意力计算，中间会用到每个 Token 的 Key 和 Value 两组矩阵。为了不重复算，这些矩阵被缓存在显存里，这就是 **KV Cache**。

直接后果：**上下文窗口的上限，很大程度上就是显存能装下多少 KV Cache。**

KV Cache 也是**提示词缓存**（prompt caching）的原理。多个请求如果开头一段完全相同，服务商可以直接复用那一段的 KV Cache，跳过重新 prefill。在需要多轮调用的 Agent 里，可以观察复用前缀是否降低了延迟和输入费用。

{% hint style="info" %}
**演进注解 · 提示词缓存**　早期实践多依赖服务自动识别稳定前缀。现在部分 OpenAI 模型与接口还允许显式标记缓存断点。将工具定义和固定规则放在可复用的前缀里，用户本轮问题随后追加。如果中间某处变化，之前仍然匹配且满足条件的断点可以命中。比较费用时分别查目标模型的缓存读取、写入和普通输入价格。[OpenAI 提示词缓存指南](https://developers.openai.com/api/docs/guides/prompt-caching)
{% endhint %}

```text
[ system prompt ][ 工具定义 ][ 参考资料 ] | [ 时间戳 ][ 用户问题 ]
 ◄──────── 稳定前缀，可命中缓存 ────────►   ◄── 每次变化 ──►
```

缓存不是自动命中的，各家有各自的条件：

| 条件 | 说明 |
|------|------|
| 最短前缀 | 阈值取决于模型。OpenAI 指南对 GPT-5.6 及之后的型号给出 1024 个可见输入 Token，较早型号需核对请求设置 |
| 前缀匹配 | 工具描述、顺序或消息内容的变化可能缩短可复用前缀 |
| 保留时长 | 通常几分钟到一小时，闲置即失效，长时间没有请求的前缀要重新预热 |
| 命中字段 | OpenAI：`usage.prompt_tokens_details.cached_tokens`；DeepSeek：`usage.prompt_cache_hit_tokens` 和 `prompt_cache_miss_tokens` |

要验证缓存是否真的命中，连续发两次前缀相同的请求，读第二次的 `usage`：

```python
u = response.usage
details = getattr(u, "prompt_tokens_details", None)
cached = getattr(details, "cached_tokens", None)               # OpenAI 及多数兼容层
if cached is None:
    cached = getattr(u, "prompt_cache_hit_tokens", None)       # DeepSeek
print(f"输入 {u.prompt_tokens} Token，其中缓存命中 {cached if cached is not None else '未提供'}")
```

第一次命中数应为 0，第二次应接近稳定前缀的长度。如果第二次仍是 0，多半是前缀里混进了每次变化的内容，或者前缀长度不够。

这个原理全书只在这里讲一次，后面几章提到「利用缓存」时，指的都是这件事。

### 采样

模型在每一步输出的其实不是一个词，而是整个词表上的概率分布。真正选哪个词，要经过几步：

1. 把分布除以 `temperature`。温度低于 1 让分布更尖锐，高概率的词更突出；温度高于 1 把分布拉平，冷门词也有机会。
2. 用 `top_p` 或 `top_k` 把长尾截掉。
3. 按概率随机抽一个。

**`temperature=0` 近似于永远选概率最高的那个词，但仍然不保证两次结果完全一致**，因为浮点并行计算的顺序、批处理时同批其他请求的组合都会带来微小差异。

参数的具体用法在[第一章「基础认知：模型、Token 与参数」](../01-foundations/README.md)已经讲过，这里只补机制。

### 幻觉从哪里来

模型被训练成「给出概率最高的续写」，而「我不知道」在训练数据里往往不是高概率的续写。所以**幻觉不是 bug，是机制内生的**。

它只能用外部手段约束：接检索（[第六章「检索增强生成」](../06-rag/README.md)）、接工具、要求引用来源，无法从根上消除。

### 分词器

主流模型用 **BPE（字节对编码）**：把训练语料里高频出现的字节序列合并成一个 Token。

| 内容 | 大约 Token 数 |
|------|--------------|
| 英文常用词 | 一词一个 |
| 中文 | 一到两个字一个 |
| 生僻字、emoji | 可能三个以上 |

每家模型的词表都不同，同一段话在不同模型下的 Token 数不同，拿 OpenAI 的 `tiktoken` 去数 DeepSeek 或通义的 Token 会差一截。**要精确计数，最可靠的办法是发一次请求读 `usage`。**

早期模型不擅长「strawberry 里有几个 r」这类数字母的任务，根源就在这里：它看到的是 Token 而不是字母。新一代模型在这类问题上已经好了很多，但原理没变。

## 工程上的取舍

- 面向人的界面用流式，后台任务和要完整 JSON 的场景用非流式。
- 先分清可重试和不可重试，再谈重试策略；高可用要求下在应用层加降级。
- 成本控制第一步是**把 `usage` 记下来**。
- 模型中立的代价是参数支持度不一致，用高级参数前查文档并做好异常处理。

### 流式还是非流式

| 场景 | 选择 | 原因 |
|------|------|------|
| 面向人的聊天界面 | 流式 | 用户对首字延迟极其敏感 |
| 后台任务、批处理 | 非流式 | 代码更简单 |
| 需要拿到完整 JSON 再解析 | 非流式 | 不用处理半截 JSON |

流式还有一个附带好处：长输出的非流式请求容易撞上网关或负载均衡器的空闲超时，流式因为一直有数据在传输，不容易被掐断。

### 重试策略

- 400、401、403、404 这类错误重试只会浪费钱和时间，**应当立刻抛出并让人看到**。
- 429 和 5xx 用指数退避加抖动。
- SDK 默认的 2 次重试够应付偶发抖动。
- 对可用性要求高的服务，在应用层再加一层带降级的重试：主服务连续失败后切到备用服务商。在模型中立的架构下这只是换一组环境变量的事。

### 成本控制

第一步是**把 `usage` 记下来**。每次调用的输入输出 Token 数都存到日志里，一个月后你会清楚地看到钱花在哪个环节。

| 手段 | 做法 | 详见 |
|------|------|------|
| 提示词缓存 | 稳定内容放前面 | 本章「KV Cache 与提示词缓存」 |
| 模型分级 | 简单任务用轻量档模型 | [第四章](../04-prompting/README.md) |
| 控制历史长度 | 滑动窗口或摘要压缩 | [第五章](../05-agent-loop/README.md) |

[第八章](../08-evals-observability/README.md)讲如何量化地看这些数字。

### 参数支持度的差异

模型中立带来一个小代价：不同厂商对参数的支持不完全一致。

- 推理模型通常忽略 `temperature` 和 `top_p`。
- `seed` 只有部分厂商支持。
- OpenAI 的推理模型要求用 `max_completion_tokens` 代替 `max_tokens`，其他端点按模型文档选择字段。

用高级参数之前查一下目标服务的文档，代码里对可能不支持的参数做好异常处理，本章最后一个案例会演示这一点。

{% hint style="warning" %}
本章的案例每一个都会真实调用模型并产生费用。实际费用取决于模型和用量，`parameters.py` 会连续发多次请求。建议先用便宜的轻量档模型或本地 Ollama 跑通，再切换到目标模型。
{% endhint %}

## 实战案例：七个基本功脚本

本节全部代码文件也放在本章的 `code/` 目录下，可直接运行。

这一节把上面讲的内容落成七个可以直接运行的脚本，每个脚本聚焦一个点。它们互相独立，任意顺序运行都可以，但按下面的顺序读最顺。

| 脚本 | 聚焦 |
|------|------|
| `hello_llm.py` | 最小调用，读懂响应字段 |
| `streaming.py` | 流式输出，流末尾读 `usage` |
| `multi_turn.py` | 多轮对话，应用层维护历史 |
| `token_cost.py` | 用 `usage` 测 Token 密度，估算成本 |
| `robust_call.py` | 错误分类、指数退避加抖动 |
| `raw_http.py` | 不用 SDK，直接看 HTTP 与 SSE 报文 |
| `parameters.py` | 亲手感受 `temperature`、`max_tokens`、`stop`、`seed` |

### 准备

安装依赖：

```bash
pip install openai httpx
```

`openai` 是官方 SDK，`httpx` 只有最后的 `raw_http.py` 用到。运行前确认[第二章「环境准备」](../02-setup/README.md)里的三个环境变量已经配置好：`LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`。

每个脚本的开头都是同一段客户端初始化代码，从环境变量读配置。这段代码有意在每个文件里重复出现，让每个脚本都能单独复制走。

### 代码

**第一个脚本**发出最简单的一次调用，然后把响应里值得关注的字段逐个打印出来。

{% code title="hello_llm.py" lineNumbers="true" %}
```python
"""最小可用的大模型调用，以及如何读懂响应。"""

import os

from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]

response = client.chat.completions.create(
    model=MODEL,
    messages=[
        {"role": "system", "content": "你是一个耐心的编程老师，回答简洁，善用类比。"},
        {"role": "user", "content": "用一个生活中的类比解释什么是 API"},
    ],
)

choice = response.choices[0]
print(choice.message.content)

print("\n---- 元信息 ----")
print(f"模型      : {response.model}")
print(f"停止原因  : {choice.finish_reason}")   # stop 表示说完；length 表示被 max_tokens 截断
print(f"输入 token: {response.usage.prompt_tokens}")
print(f"输出 token: {response.usage.completion_tokens}")

# 试一试：加上 max_tokens=30 再跑一次，观察 finish_reason 的变化。
```
{% endcode %}

**第二个脚本**把同一类调用改成流式。注意最后一块统计数据的 `choices` 是空列表，所以访问前先判断。它还演示了两件事：`finish_reason` 只在最后一块有内容的 chunk 之后出现；流式调用要在读循环里自己设总时长兜底。

{% code title="streaming.py" lineNumbers="true" %}
```python
"""流式输出：边生成边打印，读 finish_reason 与 usage，并在应用层设总时长兜底。"""

import os
import time

from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]

DEADLINE = 60.0   # 整个流最多允许的秒数。SDK 的读超时只管两块数据的间隔，管不了总时长

print("模型回答（文字会逐渐出现）：\n")

stream = client.chat.completions.create(
    model=MODEL,
    stream=True,
    stream_options={"include_usage": True},   # 让流末尾带上 usage，多数服务支持
    messages=[
        {"role": "user", "content": "写一个 200 字的小故事，主题：一个 AI 第一次学会说「我不知道」"}
    ],
)

usage = None
finish_reason = None
truncated = False
start = time.monotonic()

for chunk in stream:
    if time.monotonic() - start > DEADLINE:   # 总时长兜底
        truncated = True
        stream.close()                        # 主动断开，服务端随即停止生成
        break
    # 统计块的 choices 为空，DeepSeek 则在每块都带 usage 键，这里两种都能处理
    if chunk.choices:
        delta = chunk.choices[0].delta
        if delta.content:
            print(delta.content, end="", flush=True)
        if chunk.choices[0].finish_reason:    # 只在最后一块有内容的 chunk 之后出现一次
            finish_reason = chunk.choices[0].finish_reason
    if chunk.usage:
        usage = chunk.usage

print("\n\n---- 统计 ----")
if truncated:
    print(f"超过 {DEADLINE} 秒，输出已截断，不是完整回答")
else:
    print(f"停止原因: {finish_reason}")   # 没有 finish_reason 说明流被异常中断
if usage:
    print(f"输入 token: {usage.prompt_tokens}")
    print(f"输出 token: {usage.completion_tokens}")
else:
    print("当前服务的流式模式不返回 usage，可用非流式调用验证。")
```
{% endcode %}

**第三个脚本**用一个二十行的类演示多轮对话。关键在于每次都把完整历史发过去，并把模型的回复也追加进历史。

{% code title="multi_turn.py" lineNumbers="true" %}
```python
"""多轮对话：API 是无状态的，记忆由应用层维护。"""

import os

from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]


class Conversation:
    """一个极简的对话管理器，所有聊天应用的骨架都是它。"""

    def __init__(self, system: str = ""):
        self.messages: list[dict] = []
        if system:
            self.messages.append({"role": "system", "content": system})

    def send(self, user_input: str) -> str:
        # 1. 把用户消息追加进历史
        self.messages.append({"role": "user", "content": user_input})

        # 2. 把完整历史发给模型
        response = client.chat.completions.create(
            model=MODEL,
            messages=self.messages,
        )

        # 3. 把模型回复也追加进历史，否则下一轮模型就不记得自己说过什么
        reply = response.choices[0].message.content
        self.messages.append({"role": "assistant", "content": reply})
        return reply


if __name__ == "__main__":
    chat = Conversation(system="你是一个友好的助手，回答简短。")

    print("第 1 轮:", chat.send("我叫小王，我在学 Agent 开发。"))
    print("第 2 轮:", chat.send("我叫什么名字？我在学什么？"))   # 能答对，因为历史被带上了

    print(f"\n当前历史消息数: {len(chat.messages)}")

    # 试一试：注释掉 send() 里的第 3 步再跑一次，看模型还记得吗。
```
{% endcode %}

**第四个脚本**用 `usage` 字段实测中英文的 Token 密度，再按单价估一笔账。`max_tokens=1` 是一个省钱的小技巧：只让模型输出一个 Token，费用几乎全在输入侧。

{% code title="token_cost.py" lineNumbers="true" %}
```python
"""用 usage 字段测 token 数，并估算成本。"""

import os

from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]

# 单价示例，单位：美元 / 每百万 token。请按你实际使用的模型改，以官网价目页为准。
PRICE_INPUT = 1.0
PRICE_OUTPUT = 4.0
USD_TO_CNY = 7.2   # 汇率按 7.2 估算，以实时为准

text_cn = "人工智能代理是能够自主感知环境、做出决策并执行动作的软件系统。" * 10
text_en = "An AI agent is a software system that can autonomously perceive its environment. " * 10


def measure(text: str) -> int:
    """发一次请求，读 usage.prompt_tokens。max_tokens=1 让输出几乎为零。"""
    resp = client.chat.completions.create(
        model=MODEL,
        max_tokens=1,
        messages=[{"role": "user", "content": text}],
    )
    return resp.usage.prompt_tokens


cn = measure(text_cn)
en = measure(text_en)
print(f"中文: {len(text_cn)} 字   -> {cn} tokens（约 {len(text_cn) / cn:.2f} 字/token）")
print(f"英文: {len(text_en)} 字符 -> {en} tokens（约 {len(text_en) / en:.2f} 字符/token）")

# 成本预估：假设一次问答输入两千 token、输出八百 token
input_tokens, output_tokens = 2000, 800
cost = input_tokens / 1e6 * PRICE_INPUT + output_tokens / 1e6 * PRICE_OUTPUT
print(f"\n单次问答成本预估: ${cost:.5f}（约 {cost * USD_TO_CNY:.4f} 元）")
print(f"日活 1000 人、人均 10 次对话的月成本: ${cost * 1000 * 10 * 30:,.0f}")

# 降本的三个常规手段：
# 1. prompt 缓存：稳定内容放前面，按目标模型的缓存读取费率估算
# 2. 模型分级：简单任务用轻量档模型
# 3. 控制历史长度：滑动窗口或摘要压缩
```
{% endcode %}

**第五个脚本**是一个可以直接抄进项目的健壮调用封装。它按异常类型区分可重试和不可重试，对 429 先分辨是限流还是余额不足，对其他状态码只重试 5xx，对可重试的错误做指数退避加抖动，整次调用有总时长上限，并演示一次故意写错模型名时的报错。

{% code title="robust_call.py" lineNumbers="true" %}
```python
"""错误处理与重试：区分可重试与不可重试，指数退避加抖动，总时长兜底。"""

import os
import random
import time

import openai
from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]

# 余额不足时错误体里常见的标识。各家措辞不同，以官网为准
QUOTA_HINTS = ("insufficient_quota", "insufficient balance", "insufficient_balance", "billing")


def is_quota_error(e: openai.APIStatusError) -> bool:
    """429 可能是限流也可能是余额不足，靠错误体分辨；DeepSeek 用 402 表示余额不足。"""
    if e.status_code == 402:
        return True
    text = str(e).lower()
    return any(hint in text for hint in QUOTA_HINTS)


def call_llm_robust(
    messages: list[dict],
    model: str = MODEL,
    max_attempts: int = 4,
    total_budget: float = 60.0,
) -> str:
    """带完整错误处理的调用封装：单次 20 秒超时，整次调用不超过 total_budget 秒。"""
    last_error = None
    deadline = time.monotonic() + total_budget

    for attempt in range(max_attempts):
        try:
            # max_retries=0：关掉 SDK 自带的重试，由这个循环统一负责，避免两层重试叠加
            response = client.with_options(timeout=20.0, max_retries=0).chat.completions.create(
                model=model,
                messages=messages,
            )
            return response.choices[0].message.content

        # 不可重试：立刻失败，重试只会浪费钱
        except openai.AuthenticationError:
            raise RuntimeError("API Key 无效，检查 LLM_API_KEY") from None
        except openai.PermissionDeniedError:
            raise RuntimeError(f"没有权限使用模型 {model}，检查账号开通情况") from None
        except openai.NotFoundError:
            raise RuntimeError(f"模型 {model} 不存在，检查 LLM_MODEL") from None
        except openai.BadRequestError as e:
            raise RuntimeError(f"请求格式错误，修代码而不是重试: {e}") from None

        # 429：先分辨是限流还是余额不足，后者重试无用
        except openai.RateLimitError as e:
            if is_quota_error(e):
                raise RuntimeError(f"余额不足或配额用尽，去充值而不是重试: {e}") from None
            last_error = e
            retry_after = e.response.headers.get("retry-after")   # 优先听服务端的建议
            delay = float(retry_after) if retry_after else 2 ** attempt

        # 其他状态码：只有 5xx 才重试，402 / 409 / 422 这类 4xx 直接抛出
        except openai.APIStatusError as e:
            if is_quota_error(e):
                raise RuntimeError(f"余额不足（HTTP {e.status_code}），去充值而不是重试: {e}") from None
            if e.status_code < 500:
                raise RuntimeError(f"HTTP {e.status_code}，不可重试: {e}") from None
            last_error = e
            delay = 2 ** attempt   # 1, 2, 4, 8 秒

        # 网络层：连不上、超时，可重试
        except openai.APIConnectionError as e:
            last_error = e
            delay = 2 ** attempt

        # 随机抖动，防止多个实例同时重试造成重试风暴
        delay += random.uniform(0, 1)

        # 总时长兜底：等完这一轮就会超过预算的话，直接放弃
        if time.monotonic() + delay > deadline:
            raise RuntimeError(f"总时长将超过 {total_budget} 秒，放弃: {last_error}")
        print(f"  第 {attempt + 1} 次失败（{type(last_error).__name__}），{delay:.1f} 秒后重试")
        time.sleep(delay)

    raise RuntimeError(f"重试 {max_attempts} 次后仍失败: {last_error}")


if __name__ == "__main__":
    # 正常调用
    print(call_llm_robust([{"role": "user", "content": "一句话介绍指数退避"}]))

    # 故意写错模型名，看不可重试错误如何被立刻抛出
    print("\n---- 故意用一个不存在的模型 ----")
    try:
        call_llm_robust([{"role": "user", "content": "你好"}], model="nonexistent-model")
    except RuntimeError as e:
        print(f"捕获到错误: {e}")

    # SDK 本身对 429、5xx 和连接错误默认自动重试 2 次，默认超时 600 秒。
    # 全局修改的写法：OpenAI(api_key=..., base_url=..., max_retries=3, timeout=60.0)
    # 这个封装的价值是让你看到 SDK 替你做了什么，以及如何加入自己的策略，
    # 比如分辨余额不足、设总时长预算、连续失败后切到备用服务商。
```
{% endcode %}

**第六个脚本**不用 SDK，直接用 `httpx` 发 HTTP 请求。它把发出去的请求体和收到的原始响应都打印出来，然后再发一次流式请求，展示 SSE 报文的真实样子，并对流中途出错的 `error` 块做了防御。看懂这个文件，用任何语言接大模型都不会慌。

{% code title="raw_http.py" lineNumbers="true" %}
```python
"""不用 SDK，直接用 HTTP 调用大模型，看清协议的本来面目。"""

import json
import os

import httpx   # 需要单独安装：pip install httpx

API_KEY = os.environ["LLM_API_KEY"]
BASE_URL = (os.getenv("LLM_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
MODEL = os.environ["LLM_MODEL"]

HEADERS = {
    "Authorization": f"Bearer {API_KEY}",   # 鉴权就是一个 Bearer 头
    "Content-Type": "application/json",
}

# ---- 1. 非流式：一个普通的 POST ----
print("=" * 50)
print("非流式：原始请求与响应")
print("=" * 50)

body = {
    "model": MODEL,
    "messages": [{"role": "user", "content": "用 5 个字回答：天空为什么是蓝色？"}],
}
print("-> POST", f"{BASE_URL}/chat/completions")
print("-> body:", json.dumps(body, ensure_ascii=False))

resp = httpx.post(f"{BASE_URL}/chat/completions", headers=HEADERS, json=body, timeout=60)
resp.raise_for_status()
data = resp.json()

print("\n<- 响应 JSON（截取关键字段）:")
print(json.dumps({
    "choices": [{"message": data["choices"][0]["message"],
                 "finish_reason": data["choices"][0]["finish_reason"]}],
    "usage": data["usage"],
}, ensure_ascii=False, indent=2))

# ---- 2. 流式：逐行解析 SSE ----
print("\n" + "=" * 50)
print("流式：SSE 原始报文（前几行）与解析结果")
print("=" * 50)

body["stream"] = True
shown_raw = 0
answer = []

with httpx.stream("POST", f"{BASE_URL}/chat/completions",
                  headers=HEADERS, json=body, timeout=60) as r:
    for line in r.iter_lines():
        if not line.startswith("data: "):
            continue
        payload = line[len("data: "):]

        if shown_raw < 3:   # 展示前 3 条原始报文
            print(f"原始报文: {line[:110]}")
            shown_raw += 1

        if payload == "[DONE]":   # 流结束标记
            break
        obj = json.loads(payload)
        if "error" in obj:   # 流中途出错：HTTP 200 已经发出，错误只能以 data 块形式出现
            print(f"\n流中途出错: {obj['error']}")
            break
        choices = obj["choices"]
        if not choices:   # 可能是末尾的 usage 统计块
            continue
        delta = choices[0]["delta"]
        if delta.get("content"):
            answer.append(delta["content"])

print(f"\n拼接后的完整回答: {''.join(answer)}")

# SDK 里的 for chunk in stream，做的就是这里的逐行解析。
```
{% endcode %}

**第七个脚本**用四组对比实验让你亲手感受参数的效果：温度对随机性的影响、`max_tokens` 的截断、`stop` 序列，以及 `seed` 的可复现性。

{% code title="parameters.py" lineNumbers="true" %}
```python
"""亲手感受 temperature、max_tokens、stop、seed 的效果。"""

import os

from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]


def ask(prompt: str, **params) -> tuple[str, str]:
    """发一次请求，返回 (内容, finish_reason)。"""
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        **params,
    )
    return resp.choices[0].message.content, resp.choices[0].finish_reason


# ---- 实验 1：temperature 的随机性 ----
print("=" * 60)
print("实验 1：同一问题问 3 次，对比低温与高温")
print("=" * 60)

PROMPT = "给一家 AI 智能客服科技公司起个名字，只回名字，不要解释"

print("\ntemperature=0（3 次应几乎相同）：")
for i in range(3):
    text, _ = ask(PROMPT, temperature=0, max_tokens=30)
    print(f"  {i + 1}. {text.strip()}")

print("\ntemperature=1.3（3 次应明显不同）：")
for i in range(3):
    text, _ = ask(PROMPT, temperature=1.3, max_tokens=30)
    print(f"  {i + 1}. {text.strip()}")

# ---- 实验 2：max_tokens 截断 ----
print("\n" + "=" * 60)
print("实验 2：max_tokens 太小会截断，看 finish_reason")
print("=" * 60)

for mt in [10, 500]:
    text, reason = ask("详细解释什么是七天无理由退货", max_tokens=mt)
    print(f"\nmax_tokens={mt}: finish_reason={reason}")
    print(f"  输出: {text[:80]}{'...(被截断)' if reason == 'length' else ''}")
# finish_reason=length 表示被 max_tokens 砍断，不是模型说完了

# ---- 实验 3：stop 停止序列 ----
print("\n" + "=" * 60)
print("实验 3：stop 序列，生成到指定标记就停")
print("=" * 60)

text, reason = ask(
    "列出 3 条网店客服回复的要点，每条一行，最后写 END",
    max_tokens=300,
    stop=["END"],   # 遇到 END 立即停止，END 本身不会出现在输出里
)
print(f"输出（遇到 END 停止，reason={reason}）：\n{text}")

# ---- 实验 4：seed 可复现性 ----
print("\n" + "=" * 60)
print("实验 4：固定 seed 加低温，尽量可复现（部分服务支持）")
print("=" * 60)

try:
    for i in range(2):
        text, _ = ask("随便说一个数字", temperature=0, seed=42, max_tokens=20)
        print(f"  第 {i + 1} 次（seed=42）: {text.strip()}")
    print("  两次应尽量一致；只是尽量，硬件差异仍可能带来微小不同。")
except Exception as e:
    print(f"  当前服务可能不支持 seed 参数: {type(e).__name__}")

# 推理模型通常忽略 temperature、top_p，属正常现象。
# OpenAI 的推理模型要求用 max_completion_tokens 代替 max_tokens，多数兼容端点仍用 max_tokens。
```
{% endcode %}

### 运行

把七个文件放在同一个目录，在该目录下依次执行：

```bash
pip install openai httpx
python hello_llm.py
python streaming.py
python multi_turn.py
python token_cost.py
python robust_call.py
python raw_http.py
python parameters.py
```

### 预期输出

下面是裁剪后的输出示意。模型不同、时间不同，回答的措辞会变化，但字段结构和行为是一致的。

`hello_llm.py`：

```text
API 就像餐厅里的服务员。你不需要知道厨房怎么做菜，只要按菜单点单，服务员把请求传给厨房，再把做好的菜端给你。菜单就是接口文档，点单就是请求，端上来的菜就是响应。

---- 元信息 ----
模型      : ......
停止原因  : stop
输入 token: 47
输出 token: 86
```

`streaming.py` 的文字会一小段一小段出现，结束后打印统计：

```text
模型回答（文字会逐渐出现）：

小 AI 第一次被问到一个它不知道的问题……

---- 统计 ----
停止原因: stop
输入 token: 34
输出 token: 213
```

`multi_turn.py`：

```text
第 1 轮: 你好小王，很高兴认识你。Agent 开发是很有前景的方向，有什么问题随时问我。
第 2 轮: 你叫小王，你在学 Agent 开发。

当前历史消息数: 5
```

五条消息分别是一条 system、两条 user、两条 assistant。

`token_cost.py`：

```text
中文: 310 字   -> 214 tokens（约 1.45 字/token）
英文: 810 字符 -> 172 tokens（约 4.71 字符/token）

单次问答成本预估: $0.00520（约 0.0374 元）
日活 1000 人、人均 10 次对话的月成本: $1,560
```

具体数字随分词器变化，但中文大约一到两字一个 Token、英文大约四到五个字符一个 Token，这个量级在各家模型上都成立。

`robust_call.py`：

```text
指数退避是一种重试策略：每次失败后等待时间成倍增长，并加入随机抖动，避免大量客户端同时重试压垮服务端。

---- 故意用一个不存在的模型 ----
捕获到错误: 模型 nonexistent-model 不存在，检查 LLM_MODEL
```

`raw_http.py`：

```text
==================================================
非流式：原始请求与响应
==================================================
-> POST https://api.deepseek.com/chat/completions
-> body: {"model": "...", "messages": [{"role": "user", "content": "用 5 个字回答：天空为什么是蓝色？"}]}

<- 响应 JSON（截取关键字段）:
{
  "choices": [
    {
      "message": {
        "role": "assistant",
        "content": "阳光散射所致"
      },
      "finish_reason": "stop"
    }
  ],
  "usage": {
    "prompt_tokens": 18,
    "completion_tokens": 6,
    "total_tokens": 24
  }
}

==================================================
流式：SSE 原始报文（前几行）与解析结果
==================================================
原始报文: data: {"id":"...","object":"chat.completion.chunk","created":1757000000,"model":"...","choices":[{"index":0,"delta":{"role":"assistant","content":""},...
原始报文: data: {"id":"...","object":"chat.completion.chunk","created":1757000000,"model":"...","choices":[{"index":0,"delta":{"content":"阳光"},"finish_reason":null}]}
原始报文: data: {"id":"...","object":"chat.completion.chunk","created":1757000000,"model":"...","choices":[{"index":0,"delta":{"content":"散射"},"finish_reason":null}]}

拼接后的完整回答: 阳光散射所致
```

`parameters.py` 的四组实验预期：

| 实验 | 预期现象 |
|------|---------|
| 1 temperature | 低温三次几乎相同，高温三次明显不同 |
| 2 max_tokens | `max_tokens=10` 那次 `finish_reason` 为 `length`，输出是半句话 |
| 3 stop | 输出里不会出现 END |
| 4 seed | 如果服务支持 `seed`，两次结果通常一致 |

## 速查

**请求与响应**

| 项目 | 内容 |
|------|------|
| 端点 | `POST {base_url}/chat/completions` |
| 鉴权 | `Authorization: Bearer <key>` |
| 请求体 | `{"model", "messages", "stream", ...}` |
| 消息角色 | `system` / `user` / `assistant`（部分模型使用 `developer` 承载应用指令） |
| 回答正文 | `response.choices[0].message.content` |
| 停止原因 | `response.choices[0].finish_reason`：`stop` / `length` / `tool_calls` / `content_filter` |
| 用量 | `response.usage.prompt_tokens` / `completion_tokens` / `total_tokens` |
| 流式 | `stream=True`，加 `stream_options={"include_usage": True}` 才有 `usage` |
| 流式增量 | `chunk.choices[0].delta.content`，**先判断 `chunk.choices` 非空** |
| 流式结束判定 | 收到非空 `finish_reason` 才算正常结束；`data: {"error": ...}` 块或连接中断表示中途出错 |
| SSE 结束 | `data: [DONE]` |
| 多模态消息 | `content` 为列表：`{"type": "text", ...}` + `{"type": "image_url", "image_url": {"url": ...}}`，仅带视觉的模型接受 |
| 推理内容 | `getattr(msg, "reasoning_content", None)`；`usage.completion_tokens_details.reasoning_tokens`；按目标协议保留工具回合需要的推理条目 |

**错误处理**

| 状态码 | SDK 异常 | 策略 |
|--------|---------|------|
| 400 | `BadRequestError` | 修代码 |
| 401 | `AuthenticationError` | 检查密钥 |
| 403 | `PermissionDeniedError` | 检查权限 |
| 404 | `NotFoundError` | 检查模型名 |
| 402 | `APIStatusError`（无专用类） | 余额不足，充值 |
| 429 | `RateLimitError` | 先读错误体：`insufficient_quota` 是余额不足，报警；否则指数退避 + 抖动，优先读 `Retry-After` |
| 409 / 422 | `ConflictError` / `UnprocessableEntityError` | 本例均抛出；SDK 默认会重试 409 |
| 5xx | `InternalServerError` | 指数退避 + 抖动，考虑降级 |
| 网络 | `APIConnectionError` / `APITimeoutError` | 重试 |
| 兜底 | `APIStatusError` 分支里 **`e.status_code >= 500` 才重试** | 根类是 `openai.APIError` |

重试之外设**总时长预算**（如 60 秒），开始时记下截止时间，每次等待前检查是否来得及。

**SDK 默认值**

| 项目 | 默认 | 覆盖方式 |
|------|------|---------|
| 自动重试 | 2 次（408、409、429、5xx、连接错误） | `OpenAI(max_retries=...)` 或 `client.with_options(max_retries=...)` |
| 超时 | 600 秒 | `OpenAI(timeout=...)` 或 `client.with_options(timeout=...)` |
| 流式读超时 | 两块数据之间的间隔 | 应用层在读循环里用 `time.monotonic()` 计时，超时 `stream.close()` |

**机制一句话**

| 机制 | 一句话 |
|------|--------|
| prefill / decode | 读输入并行、写输出串行，二者分别影响 TTFT 和生成速度 |
| KV Cache | 缓存注意力中间结果，决定上下文上限，也是提示词缓存的原理 |
| 提示词缓存 | 前缀匹配，读写价格、最短前缀和保留时长按模型核对，稳定内容放前面；命中数看 `usage.prompt_tokens_details.cached_tokens`（DeepSeek：`prompt_cache_hit_tokens`） |
| 多轮成本 | 单轮输入线性增长，累计输入平方级增长，十几轮后必须裁剪历史 |
| 采样 | 除温度、截长尾、随机抽；`temperature=0` 不保证一致 |
| 幻觉 | 机制内生，只能靠检索、工具、引用来源约束 |
| BPE | 各家词表不同，Token 数不通用，精确计数看 `usage` |

**命令**

```bash
pip install openai httpx
python hello_llm.py      # 最小调用
python streaming.py      # 流式
python multi_turn.py     # 多轮
python token_cost.py     # 成本
python robust_call.py    # 重试
python raw_http.py       # 原始 HTTP / SSE
python parameters.py     # 参数实验
```

## 练习

1. 修改 `hello_llm.py`，让模型用莎士比亚的风格回答。提示：改 system 消息。
2. 把 `multi_turn.py` 改成命令行聊天程序：循环读取输入，输入 `quit` 退出，退出时打印本次对话总共消耗了多少 Token。
3. 换一家模型服务，只改三个环境变量，重跑全部七个脚本，观察哪些行为有差异，尤其是 `streaming.py` 的统计块和 `parameters.py` 的 `seed`。
4. 给 `robust_call.py` 加一个「降级」分支：主模型连续失败两次后，自动切到第二组环境变量指定的备用模型。
5. 用 `raw_http.py` 的思路，用 curl 命令直接调一次接口，观察 `-N` 参数对流式输出的影响。

## 自检

1. 「API 是无状态的」意味着什么？它对多轮对话的费用有什么影响？
2. 流式输出为什么用 SSE 而不是 WebSocket？`data: [DONE]` 之前那一块空 `choices` 的数据是什么？
3. 收到 429 和收到 400 时，重试策略为什么完全不同？指数退避里的抖动是为了防止什么？
4. 为什么输出 Token 比输入 Token 贵？从 prefill 和 decode 两个阶段解释。
5. 提示词缓存为什么要求前缀完全一致？从 KV Cache 的角度解释，并说出它对消息排列顺序的要求。
6. 为什么 `temperature=0` 也不能保证两次输出完全一致？
7. 本书为什么用 Chat Completions 而不是 Responses API？什么情况下你会切换？
