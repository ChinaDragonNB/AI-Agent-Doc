# 第五章 工具调用与 Agent 循环

前四章里，模型只接收文字、返回文字，不接触任何真实系统。这一章让它能查订单、查物流、翻政策，并根据查到的结果决定下一步。这种「调模型、执行工具、回传结果、再调模型」的循环，就是市面上所有 Agent 框架拆开之后的核心。读完这一章，你会亲手写出这个循环，并且知道它为什么必须长成这个样子。

这一章建立在[第三章「调用大模型：API 基本功」](../03-llm-api/README.md)的消息结构和[第四章「提示词工程与结构化输出」](../04-prompting/README.md)的 JSON 约束之上。**工具调用本质上是一种结构化输出**，只是这种输出被协议赋予了特殊含义。

{% hint style="info" %}
**本章要点**

- **模型只请求，代码才执行。** 模型用约定格式表达「我想调用什么」，真正执行的是你的函数。这条边界是所有安全措施的基础。
- 工具调用涉及**三种消息形态**：请求里的 `tools` 定义、响应里的 `tool_calls`、回传的 `role="tool"` 结果，靠 `tool_call_id` 配对。
- **Agent 循环**就是把「调模型、执行工具、回传结果」放进 `while`，直到模型不再请求工具。循环有**三条不变量**，违反任何一条都会报 400。
- 循环要有**三道保护**：轮数硬上限、原地打转检测、Token 熔断。模型请求了不存在的工具或给了非法参数，**以错误结果回传而不是崩溃**。
- 流式输出时 `tool_calls` **按 `index` 分片到达**，`arguments` 要逐片拼接，流结束后再解析。
- 工具设计四原则：**名字具体、描述写清何时用、参数用枚举、有副作用的操作单独建工具**。成功与失败返回**同一种 JSON 结构**，有副作用的工具可开 `strict`。
- 工程上的三大问题：**架构选择**（工作流 / 单 Agent / 多 Agent）、**上下文膨胀**（滑动窗口 / 摘要压缩 / 上下文卸载）、**循环终止与人工确认**。
{% endhint %}

## 模型只请求，代码才执行

- 模型不知道实时信息，但可以返回一个结构化的「调用请求」。
- 执行工具的永远是你的代码，模型从头到尾不执行任何东西。
- 执行权在你手里，所以可以在执行前校验参数、检查权限、记录日志、加人工确认。

### 一次工具调用的过程

用户问「上海今天多少度」。模型并不知道今天的天气，它的训练数据早就截止了。但如果你在请求里告诉它「有一个叫 `get_weather` 的工具可以查天气」，模型就不会瞎编，而是返回一个结构化的请求：调用 `get_weather`，参数 `city` 等于「上海」。

你的代码看到这个请求，去真正的天气接口查一下，拿到「22 度，多云」，再把结果发回给模型。模型看到结果，才写出最终回答。

```text
用户：上海今天多少度？
模型：finish_reason = tool_calls
      tool_calls = [{ name: "get_weather", arguments: '{"city": "上海"}' }]
代码：执行 get_weather("上海") → "22 度，多云"
      以 role="tool" 消息回传
模型：上海今天 22 度，多云。
```

### 请求方与执行方的边界

**模型从头到尾没有执行任何东西。** 它只是用一种约定好的格式表达了「我想做什么」，真正去查天气的是你的 Python 函数。模型是请求方，你的代码是执行方，两者之间隔着一条清晰的边界。

这条边界是整个 Agent 工程的安全基础。因为执行权在你手里，你可以：

- 在执行前检查参数、校验权限、记录日志。
- 在危险操作前停下来问一句「确定要这么做吗」。

本章后面讲的人工确认、专用工具、权限最小化，全部建立在这条边界之上。如果哪个框架声称「模型自己执行了工具」，拆开看，一定还是框架的代码在替模型执行。

{% hint style="danger" %}
**模型不是安全边界。** 权限校验和数据过滤必须写在你的代码里，不能指望在提示词里告诉模型「不要越权」它就真的不越权。提示词能影响模型的倾向，不能约束模型的行为。
{% endhint %}

## 工具调用的消息结构

- Chat Completions 协议里，工具调用涉及三种消息形态：**工具定义、调用请求、执行结果**。
- `arguments` 是 **JSON 字符串**，要 `json.loads`；工具结果的 `content` 也必须是字符串。
- 回传时要追加两条消息：模型的 assistant 消息原样入历史，再加一条 `role="tool"` 的结果。
- 流式输出时 `tool_calls` 分片到达，要按 `index` 拼接完再解析。

### 三种消息形态

```text
请求：tools = [{
        "type": "function",
        "function": { "name", "description", "parameters": <JSON Schema> }
      }]

响应：finish_reason == "tool_calls"
      message.content 通常为空
      message.tool_calls = [{ "id", "function": { "name", "arguments": <JSON 字符串> } }]

回传：{ "role": "tool", "tool_call_id": <对应的 id>, "content": <执行结果字符串> }
```

| 位置 | 字段 | 说明 |
|------|------|------|
| 请求 `tools[]` | `type` | 固定为 `function` |
| | `function.name` | 工具名，模型看名字猜用途 |
| | `function.description` | **写给模型看的**，模型完全靠它判断何时该用 |
| | `function.parameters` | JSON Schema，和[第四章](../04-prompting/README.md)结构化输出是同一套语言 |
| 响应 `message.tool_calls[]` | `id` | 本次调用的标识，回传时要用 |
| | `function.name` | 模型想调用的工具 |
| | `function.arguments` | **JSON 字符串**，不是对象 |
| 回传消息 | `role` | `tool` |
| | `tool_call_id` | 填模型给的 `id`，模型靠它把结果和请求配对 |
| | `content` | 执行结果，**必须是字符串** |

### 手动走一遍

下面这段代码不做循环，只把每一步的结构打印出来。`client` 和 `MODEL` 沿用[第二章](../02-setup/README.md)的前导代码。

```python
import json

TOOLS = [{
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": "查询指定城市的当前天气。当用户询问天气、温度、是否下雨时调用。",
        "parameters": {
            "type": "object",
            "properties": {"city": {"type": "string", "description": "城市名，如：上海"}},
            "required": ["city"],
        },
    },
}]

def get_weather(city: str) -> str:
    fake_db = {"上海": "22 度，多云", "北京": "18 度，晴"}
    return fake_db.get(city, f"{city}：暂无数据")

messages = [{"role": "user", "content": "上海今天天气怎么样？"}]

# 第一步：把工具定义和问题一起发过去
response = client.chat.completions.create(model=MODEL, tools=TOOLS, messages=messages)
msg = response.choices[0].message
print(response.choices[0].finish_reason)   # tool_calls，而不是平常的 stop

# 第二步：解析模型的调用请求
call = msg.tool_calls[0]
print(call.function.name)        # get_weather
print(call.function.arguments)   # '{"city": "上海"}'，这是一个 JSON 字符串
args = json.loads(call.function.arguments)

# 第三步：你的代码执行工具
result = get_weather(**args)

# 第四步：把模型的请求和工具的结果都追加进历史，再问一次
messages.append(msg)
messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
final = client.chat.completions.create(model=MODEL, tools=TOOLS, messages=messages)
print(final.choices[0].message.content)
```

回传结果时要追加两条消息：

1. **模型刚才那条 assistant 消息，原样放进历史。** 它记录了「模型请求了什么」。
2. **一条 `role` 为 `tool` 的结果消息。** `tool_call_id` 填模型给的 `id`，`content` 填执行结果的字符串。

{% hint style="warning" %}
`arguments` 是一个 JSON 字符串，不是已经解析好的对象。**忘记 `json.loads` 是新手最常踩的坑。** 反过来，工具结果的 `content` 也必须是字符串，如果你的函数返回字典，要先 `json.dumps`。
{% endhint %}

### 流式与工具调用的组合

[第三章](../03-llm-api/README.md)讲的流式输出和工具调用可以同时开。开了 `stream=True` 之后，模型的调用请求不再是一个完整对象，而是**拆成很多片顺序到达**：

| 分片内容 | 出现位置 | 说明 |
|---------|---------|------|
| `delta.tool_calls[i].index` | 每一片都有 | 标识这一片属于本轮第几个调用，**按它归并** |
| `delta.tool_calls[i].id`、`function.name` | 只在该调用的**第一片** | 后续分片里为空 |
| `delta.tool_calls[i].function.arguments` | 每一片一小段 | 是 JSON 字符串的**碎片**，要逐片拼接，拼完才能 `json.loads` |
| `finish_reason` | 最后一个 chunk | 值为 `tool_calls` 说明本轮要执行工具 |

按 `index` 归并、拼完再解析，代码大致如下：

```python
stream = client.chat.completions.create(
    model=MODEL, tools=TOOLS, messages=messages, stream=True
)
calls: dict[int, dict] = {}          # index -> {"id", "name", "arguments"}
text_parts: list[str] = []

for chunk in stream:
    if not chunk.choices:            # 有些端点会发只带 usage 的空 chunk
        continue
    delta = chunk.choices[0].delta
    if delta.content:
        text_parts.append(delta.content)          # 普通文本照常逐字打印
    for tc in delta.tool_calls or []:
        slot = calls.setdefault(tc.index, {"id": None, "name": None, "arguments": ""})
        if tc.id:
            slot["id"] = tc.id
        if tc.function and tc.function.name:
            slot["name"] = tc.function.name
        if tc.function and tc.function.arguments:
            slot["arguments"] += tc.function.arguments   # 只拼接，不解析

# 流结束后：重建 assistant 消息（不变量一），再逐个解析、执行
assistant_msg = {
    "role": "assistant",
    "content": "".join(text_parts) or None,
    "tool_calls": [
        {"id": c["id"], "type": "function",
         "function": {"name": c["name"], "arguments": c["arguments"]}}
        for _, c in sorted(calls.items())
    ],
}
messages.append(assistant_msg)
for c in assistant_msg["tool_calls"]:
    args = json.loads(c["function"]["arguments"])
    ...
```

{% hint style="warning" %}
流式下没有现成的 `msg` 对象可以直接 `messages.append`。**assistant 消息要由你自己按上面的形状重建**，`id`、`name`、拼好的 `arguments` 一个都不能少，否则下一轮请求会因为 tool 结果找不到对应的调用而报 400。练习 2 要给 `MiniAgent` 加流式，这一节就是它的前置。
{% endhint %}

### Responses API 的对应形状

OpenAI 的 Responses API 做同一件事，形状不同，思路完全一样：

| | Chat Completions | Responses API |
|--|-----------------|---------------|
| 工具定义 | 外层 `function` 包裹 | 扁平，无外层包裹 |
| 模型的调用请求 | `message.tool_calls[]` | 类型为 `function_call` 的输出项，带 `call_id`、`name`、`arguments` |
| 回传结果 | `role="tool"` 消息，用 `tool_call_id` 配对 | 类型为 `function_call_output` 的项，用 `call_id` 配对 |

本书全部用 Chat Completions，原因在[第三章「Chat Completions 与 Responses API」](../03-llm-api/README.md)一节里讲过：它是各家厂商兼容端点的事实标准。

## Agent 循环

- 聊天机器人一问一答就结束；**Agent 把三步放进循环**，直到模型不再请求工具。
- 循环有**三条不变量**：assistant 消息原样入历史、每个 `tool_call` 恰好一条结果、顺序不能乱。
- 必须有轮数上限。

### 从一次调用到循环

上一节做了一次工具调用就停了。Agent 的区别只有一处：它不停，而是把「调模型、执行工具、回传结果」这三步放进循环，直到模型不再请求工具为止。

```text
        ┌──────────────────────────────────────────────────────┐
        ▼                                                      │
  [组装消息] → [调用模型，附带 tools] → finish_reason ?         │
                                          │                    │
                    ┌─────────────────────┴──────────┐         │
                    ▼                                ▼         │
             tool_calls                            stop        │
                    │                                │         │
     [assistant 消息原样入历史]              [取 content 作为答案]
                    │                                │
     [逐个执行 tool_calls]                          [结束]
                    │
     [每个调用追加一条 role=tool 结果，带 tool_call_id]
                    │
            达到最大轮数？ ── 否 ───────────────────────────────┘
                    │
                    是 → [中断，返回未完成提示]
```

用伪代码写出来更短：

```python
while 轮数未超限:
    response = 调用模型(带工具定义 + 完整历史)
    if 没有 tool_calls:
        return 模型的文本      # 模型认为任务完成
    历史.append(模型的 assistant 消息)
    for call in tool_calls:
        历史.append(执行结果, role="tool", tool_call_id=call.id)
```

### 三条不变量

循环体虽短，有三条不变量不能违反。违反任何一条都会得到 **400 错误或行为异常**。

1. **模型返回的 assistant 消息，包括它里面的 `tool_calls`，必须原样进入历史。** 它是后面那些 tool 结果的「问题」，没有问题，答案就没有着落。
2. **每一个 `tool_call` 都要有恰好一条 `role` 为 `tool` 的结果消息，靠 `tool_call_id` 一一配对。** 模型在一轮里可能同时请求三个工具，你就得回三条结果。少一条会报错，多一条也会报错。
3. **顺序不能乱。** assistant 消息之后紧跟它对应的全部 tool 结果，然后才能出现下一轮的内容。

理解了这三条，就理解了为什么循环里 `messages.append(msg)` 必须写在执行工具之前，以及为什么处理并行调用时要先把所有结果凑齐再进入下一轮。

### 模型请求了不存在的工具怎么办

模型偶尔会请求一个你没有定义的工具名，或者给出一段解不开的 `arguments`。开源模型和较弱的兼容端点上这种情况更常见，即使用了受限解码也不能完全排除。直接 `TOOL_IMPL[name]` 会抛 `KeyError`，`json.loads` 会抛 `JSONDecodeError`，整个循环就崩了。

正确做法和「工具报错不崩溃」一样：**把错误当作工具结果回传给模型**，让它自己纠正。案例里的 `agent_loop.py` 把这一层包成了 `call_tool` 函数：

```python
def call_tool(name: str, raw_args: str) -> str:
    fn = TOOL_IMPL.get(name)
    if fn is None:
        return fail(f"未知工具 {name}，可用工具有：{', '.join(TOOL_IMPL)}")
    try:
        args = json.loads(raw_args)
    except json.JSONDecodeError as e:
        return fail(f"参数不是合法 JSON：{e}")
    return fn(**args)
```

模型收到「未知工具 xxx，可用工具有 …」这样的结果，下一轮通常会换成正确的工具名。

{% hint style="warning" %}
即使工具名不存在，**这个 `tool_call` 也必须有一条 `role="tool"` 的结果消息**。跳过它就违反了不变量二，下一轮请求直接 400。错误也是结果，照样回传。
{% endhint %}

## 工具怎么设计

- 工具定义是模型和真实世界之间的接口，写得好坏直接决定 Agent 的表现。
- 四条原则：**名字具体、描述写清「什么时候用」、参数用枚举、有副作用的操作单独建工具**。
- 有副作用的工具可以开 `strict` 严格模式；工具数量过多会降低模型选择的准确率。
- 工具的成功与失败返回**同一种 JSON 结构**，模型更容易识别。
- 两个协议旋钮：`tool_choice` 控制是否必须调用，`parallel_tool_calls` 控制一轮能否多个。

### 四条设计原则

| 原则 | 差的写法 | 好的写法 | 原因 |
|------|---------|---------|------|
| **名字要具体** | `query`、`do_action` | `get_order_status`、`issue_refund` | 模型看名字猜用途，命名模糊会让它在几个工具之间犹豫 |
| **描述写清「什么时候用」** | 「查询订单详情」 | 「根据订单号查询订单详情，包括商品、金额、下单时间和状态。处理任何售后请求时应首先调用」 | 模型选工具靠描述与用户意图的语义匹配。后者还告诉了使用时机和调用顺序 |
| **参数用枚举限定取值** | 自由字符串 | schema 里写 `enum`，必填项标进 `required` | 只有三种合法值时，模型就不会造出第四种 |
| **有副作用的操作单独建工具** | 万能的 `execute`、`run_sql` | 退款、删除、发送各自独立、参数类型化 | 专用工具的参数是结构化的，能在执行前看懂、加确认、审计、限额。万能工具拿到的只是字符串，很难细粒度管控 |

查询类操作可以宽泛一些，探索性的只读操作用万能工具很省事。**但凡有副作用的操作，一定拆成专用工具。** 只有结构化的参数才能被拦截、审计和限额。

### 严格模式与工具数量

[第四章](../04-prompting/README.md)讲过的 strict 模式也可以用在工具上。开启后服务端保证 `arguments` **严格符合 schema**：不会多字段、不会少字段、类型不会错。写法是把 `"strict": true` 放在 `function` 对象内，并让 schema 满足两个条件：

```python
{
    "type": "function",
    "function": {
        "name": "issue_refund",
        "description": "对订单发起退款……",
        "strict": True,                          # 放在 function 内，不是外层
        "parameters": {
            "type": "object",
            "properties": {
                "order_id": {"type": "string"},
                "amount": {"type": "number"},
                "reason": {"type": "string"},
            },
            "required": ["order_id", "amount", "reason"],   # 所有字段都必填
            "additionalProperties": False,                  # 不允许多余字段
        },
    },
}
```

| strict 的要求 | 说明 |
|-------------|------|
| `additionalProperties: false` | 每一层对象都要写 |
| 所有字段都在 `required` 里 | 可选字段用 `["string", "null"]` 这样的联合类型表达 |
| 只用受支持的 schema 子集 | 限制清单见[第四章](../04-prompting/README.md)的结构化输出一节 |

工具参数的 `strict` 与回答的 `response_format` 分开验证。例如 Claude 的 OpenAI 兼容层可以约束回答格式，同时忽略工具上的 `strict`。执行前用本地 Schema 和业务规则校验参数，涉及退款时还需检查授权和金额。[Anthropic 字段对照](https://platform.claude.com/docs/en/cli-sdks-libraries/libraries/openai-sdk)

工具数量也有经验值：**几十个工具同时暴露给模型，选择准确率会明显下降**，模型会在名字相近的工具之间犹豫，描述再好也压不住。应对办法有两种：

- **按场景分组**：售后场景只挂售后的工具，物流场景只挂物流的工具，用 system prompt 或代码决定这一轮挂哪组。
- **先路由再执行**：先用一次轻量调用判断用户意图属于哪一类，再把那一类的几个工具交给 Agent 循环。

### 统一返回结构

工具返回给模型的是一个字符串，格式由你定。常见的毛病是**每个工具各自一套**：这个返回 JSON，那个返回一句话，出错时有的返回 `{"error": ...}`，有的返回空字符串。模型要在这些形状之间来回切换，识别错误的概率随之上升。

稳妥的做法是全部工具共用一个信封：

```json
{"ok": true,  "data": {...}}
{"ok": false, "error": "未找到订单 ORD-0000"}
```

模型看到 `"ok": false` 就知道这一步失败了，不需要从措辞里猜。案例里的 `agent_loop.py` 用 `ok()` 和 `fail()` 两个小函数统一了全部四个工具的返回。判定类工具的结论也放进 `data`，用布尔字段（如 `eligible`）表达，而不是让模型从一句中文里解析「可以」还是「不可以」。

### 两个协议旋钮

**`tool_choice`：模型是否必须调用工具。**

| 取值 | 含义 |
|------|------|
| `none` | 这一轮禁止调用工具 |
| `auto` | 由模型自己决定（**默认值**） |
| `required` | 必须至少调用一个工具 |
| `{"type": "function", "function": {"name": "get_order"}}` | 强制调用指定的某一个工具 |

指定函数这一招常用来把工具调用当成结构化输出的替代品，或者在流程的某一步强制取数。

**`parallel_tool_calls`：一轮能否返回多个调用。**

- 默认开启。模型判断多个工具互不依赖时，会在一轮里同时返回多个调用请求。
- 设为 `false` 可以强制一次只请求一个。
- 有依赖关系的工具（先查订单，再根据订单里的日期判断能否退货），模型会自己分成多轮串行调用。
- 你的代码执行并行调用时可以真的并发（用 `asyncio` 同时跑），**但结果必须凑齐之后一起回传**。

并发执行的骨架如下。`asyncio.gather` 按传入顺序返回结果，所以直接 `zip` 回去就能保证 tool 消息的顺序和 `tool_calls` 一致：

```python
import asyncio

async def run_one(call) -> str:
    args = json.loads(call.function.arguments)
    return await asyncio.to_thread(TOOL_IMPL[call.function.name], **args)

async def run_round(msg) -> list[dict]:
    results = await asyncio.gather(*(run_one(c) for c in msg.tool_calls))
    return [
        {"role": "tool", "tool_call_id": c.id, "content": r}
        for c, r in zip(msg.tool_calls, results)
    ]

messages.append(msg)                       # 不变量一
messages.extend(asyncio.run(run_round(msg)))   # 凑齐之后一起追加
```

`asyncio.to_thread` 让同步的工具函数在线程里跑，不用把每个工具都改成 `async`。工具本身就是异步的（比如用 `httpx.AsyncClient` 查接口），直接 `await` 即可。

{% hint style="warning" %}
并非所有兼容端点都支持这两个参数。智谱的兼容层目前只接受 `tool_choice` 等于 `auto`，Ollama 不支持 `tool_choice`。写生产代码时要针对你选的服务商测一下。
{% endhint %}

## 为什么模型会调用工具

- 工具调用不是新能力，是**训练出来的输出格式**。
- 这解释了描述为什么重要、`arguments` 为什么总是合法 JSON、不同模型为什么行为不同。
- 今天的工具调用是 **ReAct 模式的原生化**，推理模型把「想一步」放进了内部思考。

### 训练出来的输出格式

模型内部并没有一个「调用函数」的开关。训练时喂了大量「看到这样的工具描述、这样的用户请求，就输出这样格式的 tool_calls」的样本，模型学到了这个模式。所以工具调用不是一种新能力，而是一种**训练出来的输出格式**。

这解释了三件事：

| 现象 | 原因 |
|------|------|
| 描述字段那么重要 | 模型在做语义匹配，描述越贴近使用场景，匹配越准 |
| `arguments` 总是合法 JSON | 底层用了[第四章](../04-prompting/README.md)讲过的受限解码，服务端在生成时屏蔽了会破坏 JSON 结构和 schema 的 Token |
| 不同模型对同样的工具有不同的调用积极性和顺序 | 训练数据不同，学到的倾向就不同。换一个模型，Agent 的行为可能悄悄变化，只有[第八章](../08-evals-observability/README.md)的评估集能告诉你变好了还是变坏了 |

### ReAct 与它的原生化

在工具调用普及之前，人们用 **ReAct**（Reasoning + Acting）模式让模型做多步任务：

```text
Thought（推理）→ Action（行动）→ Observation（观察结果）→ Thought → ...
```

它的洞见是「行动前想一步」能显著提升多步任务的成功率。纯思维链只推理不与外界交互，一步错步步错；不加推理地乱调工具又像无头苍蝇。

今天的工具调用是 ReAct 的原生化：

- **显式 ReAct**：模型在返回 `tool_calls` 前先输出一段文本作为推理。
- **推理模型**：把「想」这一步放进了内部的思考过程，不再外显。是否减少了重复调用，可以用同一批任务比较调用次数、成功率与延迟。

OpenAI 的提示指南给出了对应的调节方法：

| 目标 | 做法 |
|------|------|
| 让 Agent 更谨慎、少探索 | 降低 `reasoning_effort`，或在提示里给它一个工具调用次数的预算 |
| 让 Agent 更自主 | 提高 `reasoning_effort` |

用 Responses API 时还要注意：**推理模型返回的推理项要和工具结果一起回传**，否则模型会丢失上一步的思路。

## 工程上的取舍

- 架构按复杂度递增：**确定性工作流 → 单 Agent 加工具 → 多 Agent**。能用工作流解决的，工作流永远更好。
- **上下文膨胀**是 Agent 最大的成本来源和最常见的失败原因。三种应对：滑动窗口、摘要压缩、上下文卸载。
- **循环终止**要有硬上限、原地打转检测、Token 熔断。
- **人工确认**：危险工具执行前问人，拒绝后不抛异常，而是作为工具结果回传。

### 架构选择

| 架构 | 适用 | 特点 |
|------|------|------|
| **确定性工作流** | 流程已知。如「提取信息、翻译、写摘要」三步各调一次模型，顺序固定 | 最便宜、最可控、最好测。实践中大多数「AI 应用」是这一类 |
| **单 Agent 加工具**（本章） | 步骤未知，需要模型根据中间结果决定下一步。如售后处理，查完订单才知道要不要查物流 | 把决策权交给循环 |
| **多 Agent** | 任务可拆成几个相对独立的部分，每部分需要不同专长或隔离的上下文 | 几个 Agent 各干各的，再由协调者汇总 |

> **演进注解 · 从预先列步骤到按结果规划**　早期 ReAct 示例常让模型在文本里写出 Thought、Action、Observation，程序解析这些标记。函数工具把动作和参数变成结构化请求。运行时可以根据工具结果选择下一步，日志只需记录动作、观察和停止原因。[ReAct 原始论文](https://arxiv.org/abs/2210.03629) · [微软课程第 7 课：规划设计](https://github.com/microsoft/ai-agents-for-beginners/tree/main/07-planning-design)

**动手验证规划。** 用两笔订单向客服提同一个问题。已找到的订单应当基于查询或判定结果作答。把订单号改为不存在的 `ORD-0000`，观察它能否在收到「未找到」后请客户核对，再结束本轮。记下每次调用的工具、参数和观察结果；如果它反复查询同一订单，检查循环的轮数上限及重复调用处理。

多 Agent 的协调者有两种：

- **代码写死的编排**：可控、好测。**刚开始做多 Agent，优先用它。**
- **另一个模型动态分派**：灵活、难控。

下面是一个三专家流水线的骨架，每个专家就是一次带专属 system prompt 的独立调用：

```python
def run_specialist(role_prompt: str, task: str, max_tokens: int = 1500) -> str:
    resp = client.chat.completions.create(
        model=MODEL, max_tokens=max_tokens,
        messages=[{"role": "system", "content": role_prompt},
                  {"role": "user", "content": task}],
    )
    return resp.choices[0].message.content

RESEARCHER = "你是信息研究员。梳理订单与物流的关键事实和客户诉求，列成要点。"
POLICY_EXPERT = "你是退换货政策专家。判断本工单适用哪些条款，给出明确结论。"
REPLY_WRITER = "你是客服回复撰写员。把上游材料整合成给客户的答复，结论先行。"

def orchestrate(ticket: str) -> str:
    facts = run_specialist(RESEARCHER, f"梳理这个工单：\n{ticket}")
    policy = run_specialist(POLICY_EXPERT, f"判断适用的退换货条款：\n{ticket}")
    return run_specialist(
        REPLY_WRITER,
        f"订单事实：\n{facts}\n\n政策分析：\n{policy}\n\n请撰写给客户的答复。",
        max_tokens=2000,
    )
```

多 Agent 的得与失：

- **好处**：每个专家的上下文都是干净的，不会被无关工具和信息干扰；各自的提示词好单独调优和评估；研究员和政策专家互不依赖，可以用 `asyncio` 并发。
- **代价**：调用次数变多，成本更高，编排逻辑更复杂。

多个 Agent 之间传什么，是多 Agent 设计里最影响成本的决定：

| | 共享完整消息历史 | 只传摘要或结构化结果 |
|--|----------------|-------------------|
| 上下文成本 | 高。每个 Agent 都背着全部历史，Token 随 Agent 数量成倍增长 | 低。下游只收到几百 Token 的要点或一个 JSON |
| 信息丢失 | 无 | 有。摘要可能漏掉下游需要的细节 |
| 耦合度 | 高。任何一个 Agent 改了输出格式，其他都受影响 | 低。接口就是那份摘要或 JSON 的结构 |
| 适用场景 | Agent 少、任务短、需要完整上下文才能判断 | 流水线式分工，各阶段职责清楚 |

上面骨架里的协调者走的是第二种：研究员和政策专家各自只拿到工单原文，撰写员只拿到两份结论。**交接（handoff）时通常只传任务描述加必要的上下文，而不是整段历史**，需要更多信息时让下游 Agent 自己用工具去取。

任务不复杂时，一个 Agent 就够了。Anthropic 那篇《Building effective agents》的核心观点就是这个：不要一上来就上 Agent，**能用工作流解决的问题，工作流永远是更好的答案**。

### 什么时候不该用 Agent

- **流程固定的**：不用。
- **错误代价极高又无法回滚的**：慎用，或者至少加人工确认。
- **对延迟敏感的**：要掂量。一个跑十轮的 Agent 意味着十次往返，每次几秒，用户等不了。

### 会话、任务状态和长期记忆

> **演进注解 · 从完整聊天记录到按需取上下文**　早期聊天机器人通常把全部消息回传。本章的滑动窗口和摘要解决单次输入过长的问题。任务跨轮或跨会话时，还要决定哪些事实需要单独保存、何时取回。[微软课程第 12 课：上下文工程](https://github.com/microsoft/ai-agents-for-beginners/tree/main/12-context-engineering) · [第 13 课：记忆](https://github.com/microsoft/ai-agents-for-beginners/tree/main/13-agent-memory)

- **本轮上下文**包含当前问题、必要条款以及成对的工具调用和结果。截断历史时保留完整的调用往返。
- **任务状态**可以只记订单号、待核实的问题和已完成的步骤。重新打开同一工单时，用订单号重新查询签收状态，避免把早先的快照当成现状。
- **跨会话记忆**适合明确需要复用的信息，例如顾客主动设置的回复语言。按用户隔离、允许更正和清除。第九章的 `SESSIONS` 只保存当前进程中的会话历史。

### 上下文膨胀

这是 Agent 最大的成本来源，也是最常见的失败原因。

- 每一轮循环都要把全部历史重发一遍，而工具返回的结果往往又长又多。
- 一个查了十次数据库的 Agent，**第十轮的输入 Token 可能是第一轮的二十倍**。成本线性上涨，延迟跟着变长。
- 超出上下文窗口会直接报错。
- 旧一代模型还有「迷失在中间」的问题，对长上下文中段的信息注意力下降。长上下文新模型上已明显缓解，但**把重要信息放在开头和结尾**仍是稳妥的习惯。

三种应对办法：

| 策略 | 做法 | 优点 | 代价 | 本书位置 |
|------|------|------|------|---------|
| **滑动窗口** | 只保留最近若干轮 | 实现简单，开销恒定 | 可能丢掉早期的任务目标 | 本章案例 |
| **摘要压缩** | 历史超过阈值时让模型把旧历史压成一段要点 | 兼顾成本和记忆 | 多一次调用，摘要可能丢细节 | 本章案例 |
| **上下文卸载** | 工具的长结果存到外部文件或数据库，历史里只留引用标识，需要时再用工具取回 | 历史最短 | 多一次取回 | [第九章](../09-final-project/README.md) |

生产系统通常**设一个 Token 阈值，超过才触发压缩**，而不是每轮都压。

截断的单位也有讲究。按「条」截断最直观，但一条 assistant 消息带着 `tool_calls`，后面紧跟着它的几条 tool 结果，如果窗口边界恰好落在它们中间，留下的历史就成了「有答案没问题」或者「有问题没答案」，**违反不变量二，下一次请求直接 400**。

正确的做法是**按「轮」截断**：一轮从一条 user 消息开始，到下一条 user 消息之前结束，中间的 assistant 消息和 tool 结果作为一个整体同去同留。案例里的 `context_management.py` 用 `split_turns` 先把历史切成轮，再对轮做滑动窗口和摘要压缩。

{% hint style="warning" %}
**tool 结果必须和它的 assistant 消息同去同留。** 无论是滑动窗口、摘要压缩还是手工删历史，边界只能落在两轮之间，不能落在一轮内部。
{% endhint %}

### 循环终止

一个没有上限的循环就是一张没有上限的账单。三道保护都不复杂，每一个都救过人。三道保护都已并入案例的 `agent_loop.py`，下面是其中的关键几行。

**保护一：`max_iterations` 硬上限。** 必须有，`for i in range(1, max_iterations + 1)` 就是它。

**保护二：原地打转检测。** 模型连续两轮请求完全相同的工具和参数，说明它卡住了。记录上一轮的 `(name, arguments)` 集合，和本轮比较：

```python
last_calls: set[tuple[str, str]] = set()
...
this_calls = {(c.function.name, c.function.arguments) for c in msg.tool_calls}
if this_calls == last_calls:
    return "检测到模型连续两轮重复同样的工具调用，任务中止。"
last_calls = this_calls
```

**保护三：Token 熔断。** 每轮把 `response.usage.total_tokens` 累加起来，模型还想继续但累计量已超预算时停下。注意要放在「模型已给出最终答案」的判断之后，否则会把已经算出来的结论丢掉：

```python
total_tokens = 0
...
if response.usage:
    total_tokens += response.usage.total_tokens
if not msg.tool_calls:
    return msg.content                      # 先判断是否已完成
if total_tokens > token_budget:
    return f"累计消耗 {total_tokens} Token，超过预算 {token_budget}，任务中止。"
```

预算取多少取决于任务。案例里默认三万 Token，对一个查三四次工具的售后任务绰绰有余，真要触发说明模型已经在做无用功了。

### 人工确认

执行权在你手里，所以可以在任何工具执行前插一道人工审批：

1. 维护一个「危险工具」清单。
2. 模型请求这些工具时，先把参数展示给人看。
3. 批准了才执行。

{% hint style="warning" %}
**用户拒绝之后不要抛异常。** 把「操作被拒绝，请改为给出人工处理建议」当作工具结果回传给模型。模型看到这个结果，会自然地调整策略，收尾成一段解释和建议，整个对话不会崩掉。案例里的第三个脚本演示了这一点。
{% endhint %}

## 实战案例：电商客服 Agent

这一节把上面的内容落成四个可运行的脚本。四个脚本互不依赖，各自完整，都用同一套模拟的电商数据：

| 客户 | 订单 | 商品 | 状态 |
|------|------|------|------|
| 小王 | ORD-8817 | 星驰牌跑步鞋 | 三天前签收 |
| 小王 | ORD-3390 | 蓝牙耳机 | 二十天前签收，到货后无法开机 |

本节全部代码文件也放在本章的 `code/` 目录下，可直接运行。

### 准备

只需要一个依赖：

```bash
pip install openai
```

三个环境变量 `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL` 的配置见[第二章「环境准备」](../02-setup/README.md)。四个文件放在同一个目录即可，它们之间没有 import 关系。

```text
agent-demo/
├── agent_loop.py
├── mini_agent.py
├── human_in_the_loop.py
└── context_management.py
```

| 文件 | 演示内容 |
|------|---------|
| `agent_loop.py` | 手写完整 Agent 循环，四个工具，三条不变量，三道保护，未知工具防护，统一返回结构 |
| `mini_agent.py` | 循环封装成类，装饰器自动生成 schema，工具报错不崩溃 |
| `human_in_the_loop.py` | 高危工具人工确认，拒绝作为结果回传 |
| `context_management.py` | 量化上下文膨胀，按轮截断的滑动窗口与摘要压缩 |

### 代码

**第一个文件是本章的核心。** 它定义四个工具，实现一个完整的 Agent 循环，然后让模型自主处理一个退货请求。`run_agent` 函数就是上一节伪代码的直译，三条不变量都体现在其中。它还带了本章讲过的三道保护，`call_tool` 处理未知工具名和非法参数，`ok()` 和 `fail()` 把四个工具的返回统一成 `{"ok": ..., "data" | "error": ...}` 的信封。

{% code title="agent_loop.py" lineNumbers="true" %}
```python
"""手写完整的 Agent 循环：一个能查订单、查物流、翻政策的电商客服助手。

给它一个售后请求，它会自主决定先查什么、再查什么，最后给出结论。
"""

import json
import os
from datetime import date, timedelta

from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]

# ---------- 模拟数据：日期相对今天生成，保证示例长期有效 ----------
TODAY = date.today()
DELIVERED_AT = TODAY - timedelta(days=3)
SHIPPED_AT = TODAY - timedelta(days=5)

ORDERS = {
    "ORD-8817": {
        "order_id": "ORD-8817",
        "customer": "小王",
        "product": "星驰牌跑步鞋（42 码）",
        "amount_cny": 499,
        "ordered_at": (SHIPPED_AT - timedelta(days=1)).isoformat(),
        "delivered_at": DELIVERED_AT.isoformat(),
        "status": "已签收",
        "quality_issue": False,
    },
}

# ---------- 工具定义：OpenAI 协议格式 ----------
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_order",
            "description": "根据订单号查询订单详情，包括商品、金额、下单时间、签收时间和状态。"
                           "处理任何售后请求时应首先调用。",
            "parameters": {
                "type": "object",
                "properties": {"order_id": {"type": "string", "description": "订单号，如 ORD-8817"}},
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_shipping",
            "description": "根据订单号查询物流轨迹，包括发货、运输、签收等节点。",
            "parameters": {
                "type": "object",
                "properties": {"order_id": {"type": "string", "description": "订单号"}},
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_policy",
            "description": "按关键词查询退换货政策或常见问题，返回相关条款说明。",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "要查询的政策关键词"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_return_eligibility",
            "description": "根据订单号判断该订单当前能否退货，返回结论与原因。",
            "parameters": {
                "type": "object",
                "properties": {"order_id": {"type": "string", "description": "订单号"}},
                "required": ["order_id"],
            },
        },
    },
]


# ---------- 工具返回的统一结构：成功和失败长得一样，模型好识别 ----------
def ok(data) -> str:
    """成功：{"ok": true, "data": ...}"""
    return json.dumps({"ok": True, "data": data}, ensure_ascii=False)


def fail(error: str) -> str:
    """失败：{"ok": false, "error": "..."}"""
    return json.dumps({"ok": False, "error": error}, ensure_ascii=False)


# ---------- 工具实现：真正干活的是这些普通函数 ----------
def get_order(order_id: str) -> str:
    order = ORDERS.get(order_id)
    if order is None:
        return fail(f"未找到订单 {order_id}")
    return ok(order)


def get_shipping(order_id: str) -> str:
    if order_id not in ORDERS:
        return fail(f"未找到订单 {order_id}")
    return ok([
        {"time": f"{SHIPPED_AT.isoformat()} 18:20", "node": "商家已发货"},
        {"time": f"{(SHIPPED_AT + timedelta(days=1)).isoformat()} 09:05", "node": "运输中，到达本地分拣中心"},
        {"time": f"{DELIVERED_AT.isoformat()} 14:30", "node": "已签收，签收人：小王"},
    ])


def search_policy(query: str) -> str:
    return ok({
        "query": query,
        "policy": "商品签收之日起 7 天内可申请无理由退货，需保持商品、吊牌、包装完整。"
                  "存在质量问题的商品，签收之日起 15 天内可申请退换。"
                  "非质量问题退货的运费由买家承担。",
    })


def check_return_eligibility(order_id: str) -> str:
    order = ORDERS.get(order_id)
    if order is None:
        return fail(f"未找到订单 {order_id}")
    days = (TODAY - date.fromisoformat(order["delivered_at"])).days
    limit = 15 if order["quality_issue"] else 7
    kind = "质量问题退换" if order["quality_issue"] else "七天无理由退货"
    eligible = days <= limit
    return ok({
        "eligible": eligible,
        "days_since_delivery": days,
        "limit_days": limit,
        "rule": kind,
        "reason": f"签收至今 {days} 天，{kind}期限为 {limit} 天，{'未超期' if eligible else '已超期'}。",
    })


TOOL_IMPL = {
    "get_order": get_order,
    "get_shipping": get_shipping,
    "search_policy": search_policy,
    "check_return_eligibility": check_return_eligibility,
}

SYSTEM = (
    "你是电商网店的智能客服助手。收到客户的售后请求后，主动使用工具收集信息："
    "先查订单和物流，再查相关退换货政策，最后输出条理清晰的处理结论与给客户的答复。"
    "不要自己推算日期，日期相关的判断一律交给工具。"
)


def call_tool(name: str, raw_args: str) -> str:
    """执行一个工具调用。未知工具名和非法参数都以错误结果回传，不抛异常。"""
    fn = TOOL_IMPL.get(name)
    if fn is None:
        return fail(f"未知工具 {name}，可用工具有：{', '.join(TOOL_IMPL)}")
    try:
        args = json.loads(raw_args)               # arguments 是 JSON 字符串
    except json.JSONDecodeError as e:
        return fail(f"参数不是合法 JSON：{e}")
    return fn(**args)


# ---------- Agent 循环本体 ----------
def run_agent(task: str, max_iterations: int = 15, token_budget: int = 30_000) -> str:
    """调模型、执行工具、回传结果，循环直到模型不再请求工具。"""
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": task},
    ]
    total_tokens = 0                              # 保护三：Token 熔断的累计量
    last_calls: set[tuple[str, str]] = set()      # 保护二：上一轮的调用集合

    for i in range(1, max_iterations + 1):        # 保护一：轮数硬上限
        response = client.chat.completions.create(
            model=MODEL,
            tools=TOOLS,
            messages=messages,
        )
        msg = response.choices[0].message
        if response.usage:
            total_tokens += response.usage.total_tokens

        # 模型不再请求工具，说明任务完成
        if not msg.tool_calls:
            return msg.content

        # 保护三：模型还想继续，但累计 Token 已超预算，停下来
        if total_tokens > token_budget:
            return f"累计消耗 {total_tokens} Token，超过预算 {token_budget}，任务中止。"

        # 保护二：连续两轮请求完全相同的工具和参数，说明模型卡住了
        this_calls = {(c.function.name, c.function.arguments) for c in msg.tool_calls}
        if this_calls == last_calls:
            return "检测到模型连续两轮重复同样的工具调用，任务中止。"
        last_calls = this_calls

        # 不变量一：模型的 assistant 消息（含 tool_calls）原样进入历史
        messages.append(msg)

        # 不变量二、三：本轮每个 tool_call 都回一条结果，顺序紧跟其后
        for call in msg.tool_calls:
            print(f"  [第 {i} 轮] 调用 {call.function.name}({call.function.arguments})")
            messages.append({
                "role": "tool",
                "tool_call_id": call.id,
                "content": call_tool(call.function.name, call.function.arguments),
            })

    return "达到最大迭代次数，任务未完成。"


if __name__ == "__main__":
    print("任务：处理小王要退鞋的请求（订单 ORD-8817）\n")
    report = run_agent("客户小王想退掉订单 ORD-8817 的跑步鞋，请查清情况并给出能否退货的结论。")
    print("\n" + "=" * 60)
    print(report)
```
{% endcode %}

**第二个文件把循环封装成一个可复用的类。** 换一批工具就是另一个 Agent，这正是各种 Agent 框架的核心所在。两处值得注意：

- 装饰器 `tool` 从 Python 函数的类型标注和文档字符串自动生成 JSON Schema，不必再手写工具定义。
- 循环里多了一层异常捕获。**工具报错不会让程序崩掉**，而是把错误信息当作结果回传给模型，模型会据此调整策略。

{% code title="mini_agent.py" lineNumbers="true" %}
```python
"""把 Agent 循环封装成可复用的类，用装饰器注册工具。

理解了这个文件，再看任何 Agent 框架的源码都不会陌生。
"""

import inspect
import json
import os
from typing import Callable, get_type_hints

from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]

PY_TO_JSON = {str: "string", int: "integer", float: "number", bool: "boolean"}


class MiniAgent:
    """通用 Agent：注册工具、自动循环。"""

    def __init__(self, system: str, model: str = MODEL):
        self.system = system
        self.model = model
        self.tools: list[dict] = []            # OpenAI 协议的工具 schema
        self.impl: dict[str, Callable] = {}    # 工具名到真实函数的映射

    def tool(self, fn: Callable) -> Callable:
        """装饰器：把 Python 函数注册为工具，schema 从签名和 docstring 生成。"""
        hints = get_type_hints(fn)
        params = inspect.signature(fn).parameters
        properties = {
            name: {"type": PY_TO_JSON.get(hints.get(name, str), "string")}
            for name in params
        }
        self.tools.append({
            "type": "function",
            "function": {
                "name": fn.__name__,
                "description": (fn.__doc__ or "").strip(),
                "parameters": {
                    "type": "object",
                    "properties": properties,
                    "required": list(params),
                },
            },
        })
        self.impl[fn.__name__] = fn
        return fn

    def run(self, task: str, max_iterations: int = 15, verbose: bool = True) -> str:
        messages = [
            {"role": "system", "content": self.system},
            {"role": "user", "content": task},
        ]
        for _ in range(max_iterations):
            msg = client.chat.completions.create(
                model=self.model, tools=self.tools or None, messages=messages
            ).choices[0].message

            if not msg.tool_calls:
                return msg.content

            messages.append(msg)
            for call in msg.tool_calls:
                args = json.loads(call.function.arguments)
                if verbose:
                    print(f"  -> {call.function.name}({call.function.arguments})")
                try:
                    result = str(self.impl[call.function.name](**args))
                except Exception as e:
                    # 工具报错不崩溃：把错误告诉模型，它会调整策略
                    result = f"工具执行出错：{e}"
                messages.append({
                    "role": "tool", "tool_call_id": call.id, "content": result,
                })
        return "达到最大迭代次数，任务未完成。"


# ---------- 用法演示：十来行组装一个运维 Agent ----------
agent = MiniAgent(system="你是运维助手，善用工具解决问题。")


@agent.tool
def check_service_status(service_name: str) -> str:
    """查询服务的运行状态。"""
    return {"api-gateway": "DOWN，最近一次部署于 10 分钟前", "db": "正常"}.get(
        service_name, "未知服务"
    )


@agent.tool
def rollback_deployment(service_name: str) -> str:
    """回滚服务到上一个稳定版本。仅在服务异常且与最近部署相关时使用。"""
    return f"{service_name} 已回滚到上一版本，服务恢复正常"


if __name__ == "__main__":
    print(agent.run("api-gateway 好像挂了，帮我处理一下"))
```
{% endcode %}

**第三个文件演示人工确认。** 查询订单是只读操作，自动执行；发起退款是高危不可逆操作，执行前必须问人。关键在 `execute_with_confirmation` 函数：它把危险工具的参数打印出来等待输入，**拒绝时不抛异常，而是把拒绝作为工具结果回传**。

{% code title="human_in_the_loop.py" lineNumbers="true" %}
```python
"""人工确认：高危工具执行前先问人，拒绝作为结果回传给模型。

场景：客户反馈耳机到货无法开机，Agent 核实后可能发起退款。
"""

import json
import os
from datetime import date, timedelta

from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]

TODAY = date.today()

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_order",
            "description": "查询订单详情。只读操作，安全。",
            "parameters": {
                "type": "object",
                "properties": {"order_id": {"type": "string", "description": "订单号"}},
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "issue_refund",
            "description": "对订单发起退款，资金将退回买家。这是高危不可逆操作，"
                           "仅在核实确有退款理由时使用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "string", "description": "订单号"},
                    "amount": {"type": "number", "description": "退款金额，单位元"},
                    "reason": {"type": "string", "description": "退款理由"},
                },
                "required": ["order_id", "amount", "reason"],
            },
        },
    },
]

# 需要人工确认的危险工具清单
DANGEROUS_TOOLS = {"issue_refund"}


def get_order(order_id: str) -> str:
    return json.dumps({
        "order_id": order_id,
        "product": "蓝牙耳机",
        "amount_cny": 1299,
        "delivered_at": (TODAY - timedelta(days=20)).isoformat(),
        "status": "已签收",
        "note": "客户反馈到货后无法开机，属质量问题，要求全额退款",
    }, ensure_ascii=False)


def issue_refund(order_id: str, amount: float, reason: str) -> str:
    return f"订单 {order_id} 已发起退款 {amount} 元。理由：{reason}"


TOOL_IMPL = {"get_order": get_order, "issue_refund": issue_refund}


def execute_with_confirmation(name: str, args: dict) -> str:
    """危险工具先问人，普通工具直接执行。"""
    if name in DANGEROUS_TOOLS:
        print(f"\n[需要确认] Agent 请求执行高危操作：{name}")
        print(f"参数：{json.dumps(args, ensure_ascii=False, indent=2)}")
        answer = input("是否批准？(y/n): ").strip().lower()
        if answer != "y":
            # 拒绝不是报错：把结果告诉模型，它会调整策略
            return "操作被人工审核拒绝。请不要再次尝试，改为给出人工处理建议。"
    return TOOL_IMPL[name](**args)


def run_agent(task: str, max_iterations: int = 10) -> None:
    messages = [
        {"role": "system", "content": "你是网店客服 Agent。核实确有退款理由时可以发起退款，但要说明理由。"},
        {"role": "user", "content": task},
    ]
    for _ in range(max_iterations):
        msg = client.chat.completions.create(
            model=MODEL, tools=TOOLS, messages=messages
        ).choices[0].message

        if not msg.tool_calls:
            print("\n" + msg.content)
            return

        messages.append(msg)
        for call in msg.tool_calls:
            args = json.loads(call.function.arguments)
            print(f"  -> {call.function.name}({call.function.arguments})")
            messages.append({
                "role": "tool",
                "tool_call_id": call.id,
                "content": execute_with_confirmation(call.function.name, args),
            })
    print("达到最大迭代次数，任务未完成。")


if __name__ == "__main__":
    run_agent("客户小王的订单 ORD-3390（蓝牙耳机，1299 元）反馈到货无法开机，请核实并按需处理退款。")
```
{% endcode %}

**第四个文件不做完整的 Agent，而是把上下文膨胀量化出来。** 它模拟一段越来越长的对话历史，每轮打印原始历史、滑动窗口后、摘要压缩后的估算 Token 数。摘要压缩需要真的调一次模型，为了省钱只在最后一轮演示。两种策略都以「轮」为单位截断，`split_turns` 保证 tool 结果和它的 assistant 消息不会被拆开。

{% code title="context_management.py" lineNumbers="true" %}
```python
"""上下文管理：实测历史膨胀，实现滑动窗口与摘要压缩两种策略。

两种策略都以「轮」为单位截断：一轮从一条 user 消息开始，到下一条 user 消息之前结束，
中间的 assistant(tool_calls) 和它的 tool 结果永远同去同留，不会被拆开。
"""

import os

from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]


def rough_tokens(messages: list[dict]) -> int:
    """粗略估算消息列表的 token 数，演示用；精确值以响应里的 usage 为准。"""
    return sum(len(str(m.get("content", ""))) for m in messages) // 2


def split_turns(convo: list[dict]) -> list[list[dict]]:
    """把非 system 消息按「轮」切开：每条 user 消息开启新的一轮。"""
    turns: list[list[dict]] = []
    current: list[dict] = []
    for m in convo:
        if m["role"] == "user" and current:
            turns.append(current)
            current = []
        current.append(m)
    if current:
        turns.append(current)
    return turns


# ---------- 策略一：滑动窗口 ----------
def sliding_window(history: list[dict], keep_turns: int = 3) -> list[dict]:
    """只保留最近 keep_turns 轮，system 消息单独保留在最前。

    简单、开销恒定；代价是丢弃早期信息，可能丢掉任务目标。
    按轮而不是按条截断，是为了不把 assistant(tool_calls) 和它的 tool 结果切开。
    """
    system = [m for m in history if m["role"] == "system"]
    convo = [m for m in history if m["role"] != "system"]
    recent = split_turns(convo)[-keep_turns:]
    return system + [m for turn in recent for m in turn]


# ---------- 策略二：摘要压缩 ----------
def summarize_history(history: list[dict], keep_turns: int = 2) -> list[dict]:
    """把较早的轮次压成一段摘要，只保留最近 keep_turns 轮原文。

    保留早期关键信息；代价是多一次模型调用，摘要可能丢细节。
    """
    system = [m for m in history if m["role"] == "system"]
    convo = [m for m in history if m["role"] != "system"]
    turns = split_turns(convo)

    if len(turns) <= keep_turns:
        return history

    to_compress = [m for turn in turns[:-keep_turns] for m in turn]
    recent = [m for turn in turns[-keep_turns:] for m in turn]

    text = "\n".join(f"{m['role']}: {m.get('content', '')}" for m in to_compress)
    summary = client.chat.completions.create(
        model=MODEL,
        max_tokens=500,
        messages=[{
            "role": "user",
            "content": f"用要点形式压缩以下对话历史，保留关键事实、决定、待办，丢弃寒暄：\n\n{text}",
        }],
    ).choices[0].message.content

    return system + [
        {"role": "user", "content": f"[早期对话摘要]\n{summary}"}
    ] + recent


# ---------- 演示：观察 token 膨胀 ----------
if __name__ == "__main__":
    history = [{"role": "system", "content": "你是助手。"}]
    topics = ["介绍 Python", "什么是装饰器", "举个例子", "解释闭包",
              "async 怎么用", "GIL 是什么", "再深入讲讲 GIL"]

    print(f"{'轮次':<6}{'原始历史 token':<16}{'滑窗后':<12}{'摘要后':<12}")
    print("-" * 46)
    for i, topic in enumerate(topics, 1):
        history.append({"role": "user", "content": topic})
        # 模拟模型回复；真实场景是 API 返回，这里省掉调用，填占位文本
        history.append({"role": "assistant", "content": f"关于「{topic}」的详细解答……" * 20})

        raw = rough_tokens(history)
        win = rough_tokens(sliding_window(history))
        # 摘要策略会真的调一次模型，只在最后一轮演示
        summ = rough_tokens(summarize_history(history)) if i == len(topics) else "-"
        print(f"{i:<6}{raw:<16}{win:<12}{str(summ):<12}")

    print("\n观察：")
    print("原始历史随轮次线性膨胀，成本和延迟都在涨。")
    print("滑动窗口把 token 压到常数级，但可能丢早期信息。")
    print("摘要压缩兼顾成本和记忆，代价是多一次模型调用。")
    print("生产建议：设一个 token 阈值，超过再触发摘要压缩，而不是每轮都压。")
```
{% endcode %}

### 运行

四个脚本依次运行。人工确认那个脚本需要你在终端输入 y 或 n，交互式运行时直接敲键盘即可。下面用管道预先喂入答案，方便分别看两个分支。

```bash
pip install openai
python agent_loop.py
python mini_agent.py
echo y | python human_in_the_loop.py
echo n | python human_in_the_loop.py
python context_management.py
```

### 预期输出

模型不同，措辞和调用顺序会有差异，但结构一致。

**`agent_loop.py`**。前几行是循环打印的调用轨迹：模型先查订单，再并行查物流和政策，最后判断资格。

```text
任务：处理小王要退鞋的请求（订单 ORD-8817）

  [第 1 轮] 调用 get_order({"order_id": "ORD-8817"})
  [第 2 轮] 调用 get_shipping({"order_id": "ORD-8817"})
  [第 2 轮] 调用 search_policy({"query": "鞋类 无理由退货"})
  [第 3 轮] 调用 check_return_eligibility({"order_id": "ORD-8817"})

============================================================
处理结论：订单 ORD-8817 可以退货。
订单为星驰牌跑步鞋（42 码），金额 499 元，三天前签收，目前在 7 天无理由退货期内。
给客户的答复：小王您好，您的跑步鞋支持七天无理由退货，请保持鞋子未穿着、吊牌与鞋盒完整，
在订单页提交退货申请即可。因属非质量问题退货，退货运费需由您承担，感谢理解。
```

**`mini_agent.py`**。运维 Agent 先查状态，发现服务异常且与最近部署相关，再调用回滚。

```text
  -> check_service_status({"service_name": "api-gateway"})
  -> rollback_deployment({"service_name": "api-gateway"})
api-gateway 之前处于 DOWN 状态，与 10 分钟前的部署相关，已回滚到上一个稳定版本，服务恢复正常。
```

**`human_in_the_loop.py`，输入 y**。Agent 完成退款并收尾。

```text
  -> get_order({"order_id": "ORD-3390"})
  -> issue_refund({"order_id": "ORD-3390", "amount": 1299, "reason": "商品到货无法开机，属质量问题"})

[需要确认] Agent 请求执行高危操作：issue_refund
参数：{
  "order_id": "ORD-3390",
  "amount": 1299,
  "reason": "商品到货无法开机，属质量问题"
}
是否批准？(y/n):
已核实订单 ORD-3390 的蓝牙耳机到货无法开机，属质量问题，在 15 天退换期内。
已为您发起 1299 元全额退款，预计 3 到 5 个工作日到账。
```

**`human_in_the_loop.py`，输入 n**。拒绝作为工具结果回传，模型不会报错，而是改为给出人工处理建议。

```text
  -> get_order({"order_id": "ORD-3390"})
  -> issue_refund({"order_id": "ORD-3390", "amount": 1299, "reason": "商品到货无法开机，属质量问题"})

[需要确认] Agent 请求执行高危操作：issue_refund
参数：{
  "order_id": "ORD-3390",
  "amount": 1299,
  "reason": "商品到货无法开机，属质量问题"
}
是否批准？(y/n):
退款申请未通过人工审核。建议转交售后专员进一步核实设备故障情况，
并与客户确认是否接受换货或维修方案，核实完成后再由人工发起退款。
```

**`context_management.py`**。表格是确定性的，只有最后一格依赖模型摘要的长度。

```text
轮次  原始历史 token  滑窗后      摘要后
----------------------------------------------
1     207             207         -
2     380             380         -
3     532             532         -
4     684             479         -
5     888             511         -
6     1072            542         -
7     1276            595         424
```

## 速查

**三种消息形态**

| 位置 | 结构 |
|------|------|
| 请求 | `tools=[{"type": "function", "function": {"name", "description", "parameters": <JSON Schema>}}]` |
| 响应 | `finish_reason == "tool_calls"`，`message.tool_calls = [{"id", "function": {"name", "arguments": <JSON 字符串>}}]` |
| 回传 | `{"role": "tool", "tool_call_id": <id>, "content": <字符串>}` |

**两个字符串陷阱**：`arguments` 要 `json.loads`；工具结果 `content` 要 `json.dumps`。

**流式工具调用**：按 `delta.tool_calls[i].index` 归并；`id`、`name` 只在第一片；`arguments` 逐片拼接，流结束再 `json.loads`；assistant 消息要自己重建后入历史。

**未知工具 / 非法参数**：以 `{"ok": false, "error": ...}` 作为 tool 结果回传，不抛异常，不跳过。

**循环不变量**

1. assistant 消息（含 `tool_calls`）原样入历史。
2. 每个 `tool_call` 恰好一条 `role="tool"` 结果，靠 `tool_call_id` 配对。
3. assistant 消息之后紧跟它的全部 tool 结果，再进入下一轮。

**`tool_choice`**

| 取值 | 含义 |
|------|------|
| `none` | 禁止调用 |
| `auto` | 模型决定（默认） |
| `required` | 至少调用一个 |
| `{"type": "function", "function": {"name": "..."}}` | 强制调用指定工具 |

**`parallel_tool_calls`**：默认 `true`；并发执行可以，结果必须凑齐一起回传。

**工具设计四原则**：名字具体 · 描述写清何时用 · 参数用 `enum` 和 `required` · 有副作用的操作单独建工具

**strict 工具**：`"strict": true` 放在 `function` 内；每层 `additionalProperties: false`；所有字段进 `required`，可选用 `["string", "null"]`

**工具数量**：几十个会降低选择准确率 → 按场景分组，或先路由再执行

**统一返回信封**：`{"ok": true, "data": ...}` / `{"ok": false, "error": "..."}`，判定结论用布尔字段

**并行执行**：`asyncio.gather` + `asyncio.to_thread`，按 `tool_calls` 顺序 `zip` 回 tool 消息

**架构选择**：流程已知 → 确定性工作流；步骤未知 → 单 Agent；可拆分且需隔离上下文 → 多 Agent（先用代码编排）

**多 Agent 交接**：只传任务描述加必要上下文，不传整段历史；共享完整历史成本高、耦合高

**上下文管理**

| 策略 | 一句话 |
|------|--------|
| 滑动窗口 | 只留最近 N 轮，简单，可能丢目标；**按轮截断**，不拆开 assistant 与 tool 结果 |
| 摘要压缩 | 超阈值时压旧历史，多一次调用 |
| 上下文卸载 | 长结果存外部，历史只留引用 |

**循环保护**：`max_iterations` 硬上限 · 原地打转检测（比较连续两轮的 `(name, arguments)` 集合）· Token 熔断（累加 `usage.total_tokens`，判断放在「已完成」之后）

**人工确认**：危险工具清单 → 展示参数 → 批准才执行；**拒绝不抛异常，作为工具结果回传**

**ReAct 调节**：更谨慎 → 降 `reasoning_effort` 或给调用次数预算；更自主 → 升 `reasoning_effort`

## 练习

1. 给 `agent_loop.py` 增加一个 `get_coupon(order_id)` 工具，返回写死的优惠券金额，然后问「小王这单用券后实付多少，还能达到包邮门槛吗」，观察模型链式调用两个工具。
2. 给 `MiniAgent` 加流式输出支持，让最终答案逐字打印。
3. 把 `human_in_the_loop.py` 的确认策略改成只有金额超过 1000 元才需要确认，再把「原地打转」检测加进循环。
4. 把多 Agent 骨架里的研究员和政策专家改成 `asyncio` 并发执行，比较总耗时。
5. 换一家模型服务重跑 `agent_loop.py`，对比工具调用的次数和顺序。

## 自检

1. 模型是怎么「学会」调用工具的，这解释了描述字段为什么重要？
2. 手写循环里漏掉哪一步会导致 400 错误，为什么？
3. 一轮返回三个 `tool_calls` 时，你应该回传几条消息，怎么配对？
4. 什么任务应该用确定性工作流而不是 Agent，举一个你工作中的例子。
5. 一个跑了十五轮的 Agent，成本主要花在哪里，有哪三种办法压下来？
6. 高危操作为什么要做成专用工具而不是塞进万能执行器，用户拒绝之后为什么不该抛异常？
