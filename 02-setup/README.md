# 第二章 环境准备

上一章讲的都是概念，从下一章起就要动手了。这一章的任务很单纯：装好 Python 环境，拿到一个可用的模型接口，配置三个环境变量，跑通一个十几行的自检脚本。整章大约二十分钟，大部分时间花在注册账号和等待依赖下载上。

全书所有代码通过同一套约定连接模型，所以这一章只需要做一次。更换兼容的文本端点通常只需修改环境变量，工具调用和结构化输出另有能力要求。

{% hint style="info" %}
**本章要点**

- **Python 3.11 以上**，推荐 3.12 或 3.13，用虚拟环境隔离依赖。
- 基础配置使用**三个环境变量**：`LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`。可以用 `.env` 文件管理，多套配置随时切换。
- 全书代码基于 **OpenAI 兼容协议（Chat Completions）**，具体模型的工具和参数支持范围需要单独核对。
- 每章案例自带一行 `pip install`，**没有统一的依赖清单**。
- 跑通 `check_env.py` 就算本章完成。
{% endhint %}

## Python 与虚拟环境

- 要求 Python 3.11 或更高，新装直接选 3.12 或 3.13。
- 用 `venv` 建虚拟环境，把本书依赖和其他项目隔开。
- Windows 的激活命令和 PowerShell 执行策略单独说明。
- 依赖按章安装，不提供统一清单。

### 版本要求

本书要求 **Python 3.11 或更高版本**。本次复核使用 Python 3.12。3.10 已结束官方维护；安装其他版本时应核对依赖包是否提供对应平台的发行包。[Python 版本维护状态](https://devguide.python.org/versions/)

```bash
python3 --version
```

### 建虚拟环境

在你打算存放本书代码的目录里建一个虚拟环境。虚拟环境把本书的依赖和系统里其他 Python 项目隔开，避免版本互相干扰。

```bash
# 在已下载的本书仓库根目录运行
python3 -m venv .venv
source .venv/bin/activate        # Windows 用 .venv\Scripts\activate
```

激活后命令行提示符前面会出现 `(.venv)`，此后 `pip install` 装的东西都只进这个目录。如果你习惯用 `uv`，`uv venv` 加 `uv pip install` 可以做同样的事，而且快得多，本书的命令都能直接替换。

### Windows 用户

Windows 上的差别集中在三处：激活命令、PowerShell 的执行策略、环境变量的写法。

| 终端 | 激活命令 |
|------|---------|
| PowerShell | `.venv\Scripts\Activate.ps1` |
| cmd | `.venv\Scripts\activate.bat` |
| Git Bash / WSL | `source .venv/Scripts/activate`（WSL 内和 Linux 一样用 `source .venv/bin/activate`） |

PowerShell 默认禁止运行脚本，第一次激活可能报「无法加载文件，因为在此系统上禁止运行脚本」。给当前用户放开一次即可：

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

环境变量在 PowerShell 里不用 `export`：

```powershell
$env:LLM_API_KEY = "你的密钥"
$env:LLM_BASE_URL = "服务商地址"
$env:LLM_MODEL = "模型名"
```

这种写法同样只在当前窗口有效。要持久化，用 `setx`（写入用户级环境变量，**新开的窗口才生效**），或者在「系统属性 → 高级 → 环境变量」里手动添加：

```powershell
setx LLM_API_KEY "你的密钥"
setx LLM_BASE_URL "服务商地址"
setx LLM_MODEL "模型名"
```

本书后面所有 `export` 命令，Windows 读者都按这里的对应写法替换。更省事的办法是下一节的 `.env` 文件，三个平台写法完全一样。

### 依赖安装方式

本书**不提供统一的依赖清单**。每一章的实战案例都自带一行 `pip install`，只装那一章需要的库。这样你读[第三章](../03-llm-api/README.md)时不必先下载[第六章](../06-rag/README.md)才用得上的向量数据库。

下表记录 Python 3.12.10 独立虚拟环境的实测版本。模型端使用本地 Ollama；换端点或模型时，可用本章的三个脚本分别检查文本回复、工具调用和结构化输出。

| 依赖 | 本轮版本 | 本地验证范围 |
|---|---|---|
| openai | 3.65.0 | 第四章用 `chat.completions.parse` 取得工单，第五章完成一次含三个工具调用的循环，第九章跑了两轮真实模型问答 |
| chromadb | 1.5.9 | 第九章用配套语料建立 14 块索引并返回带来源的片段 |
| mcp | 2.3.0 | 通过 stdio 发现并调用工具，HTTP 列出四个工具，验证征询的接受和取消分支 |
| fastapi | 0.165.2 | 第九章四个接口契约测试通过，六个客服用例也经由同一 `/api/chat` 路由逐题复测 |

> **演进注解 · 复现环境**　旧版记录的是 openai 3.x、chromadb 1.5、mcp 2.1 和 fastapi 0.141。遇到旧教程里的 MCP 导入语句时，先核对 SDK 主版本。复现实验可按上表指定版本，并用 `python -m pip show openai chromadb mcp fastapi` 查看实际安装结果。[MCP Python SDK 迁移指南](https://py.sdk.modelcontextprotocol.io/migration/)

## 三个环境变量

- 三个变量对应任何模型服务都必须告诉你的三件事：**你是谁、往哪发、要哪个模型**。
- 密钥和模型名缺失时**直接报错**，不拿默认值碰运气。
- 只有 `LLM_BASE_URL` 允许留空，留空表示走 OpenAI 官方。
- 用 `.env` 文件管理配置，跨平台一致，多套配置可切换。

```bash
export LLM_API_KEY="你的密钥"
export LLM_BASE_URL="服务商的 OpenAI 兼容地址"
export LLM_MODEL="模型名"
```

| 变量 | 回答的问题 | 能否留空 |
|------|-----------|---------|
| `LLM_API_KEY` | 你是谁 | 不能 |
| `LLM_BASE_URL` | 往哪发 | 能，留空走 OpenAI 官方 |
| `LLM_MODEL` | 要哪个模型 | 不能 |

### 前导代码

每章案例文件的开头都会有同样一段代码把它们读进来：

```python
import os
from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]
```

这段代码故意对密钥和模型名用 `os.environ[...]` 而不是带默认值的 `os.getenv`。**没配的时候直接报 `KeyError`，而不是拿一个写死的模型名去碰运气。**

### 持久化

`export` 只在当前终端窗口有效。想长期保存，把这三行追加到 shell 的配置文件里，例如 `~/.zshrc` 或 `~/.bashrc`，然后重新打开终端。

{% hint style="danger" %}
不要把密钥写进代码文件，更不要提交到 git 仓库。
{% endhint %}

### 用 .env 文件管理

改 shell 配置文件有两个不便：换一家服务商要重新编辑、重开终端，Windows 和 macOS 的写法还不一样。更常见的做法是把三个变量写进项目根目录的 `.env` 文件，由代码在启动时读入。

```bash
pip install python-dotenv
```

在项目根目录建一个 `.env` 文件：

```text
LLM_API_KEY=sk-...
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-v4-flash
```

然后在前导代码最前面加两行：

```python
from dotenv import load_dotenv
load_dotenv()                      # 把 .env 里的键值灌进环境变量，已有的环境变量不会被覆盖

import os
from openai import OpenAI
client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,
)
MODEL = os.environ["LLM_MODEL"]
```

`load_dotenv` 做的事只有一件：读 `.env`，把里面的键值放进 `os.environ`。仓库脚本只读进程环境。如果只建了 `.env`，请使用下面的 `dotenv run` 命令，或在本机脚本开头显式调用 `load_dotenv()`。两种方式可以并存，已经 `export` 过的变量优先，`.env` 只补缺。

多套配置切换：每家服务商各存一个文件，启动时指定读哪个。

```text
.env.deepseek      # DeepSeek 官方
.env.openrouter    # OpenRouter
.env.ollama        # 本地 Ollama
```

```python
load_dotenv(".env.openrouter")     # 换一行就换一家
```

命令行里也可以不改代码直接切换：`dotenv -f .env.openrouter run -- python 02-setup/code/check_env.py`（`python-dotenv` 自带的 `dotenv` 命令，安装时用 `pip install "python-dotenv[cli]"`）。

{% hint style="danger" %}
`.env` 文件里是明文密钥，**必须加入 `.gitignore`**。建仓库的第一件事就是加上这一行：

```text
.env
.env.*
```

可以另外提交一份不含真实密钥的 `.env.example`，写明需要哪些变量，方便别人照着配。
{% endhint %}

## 选一家模型服务

- 几乎所有主流模型服务都提供 OpenAI 兼容端点。
- 想省事选聚合平台，想省钱选 DeepSeek、智谱免费档或本地 Ollama，已有账号就直接用。
- Anthropic 的兼容层只适合学习和测试，不适合生产。

### 模型服务入口

模型名迭代很快，表里只给地址和查询页，具体型号到各家的模型列表页确认。

| 服务商 | LLM_BASE_URL | 模型与价格页 | 说明 |
|---|---|---|---|
| OpenRouter | `https://openrouter.ai/api/v1` | https://openrouter.ai/models | 国际聚合平台，一个密钥可调 Claude、GPT、Gemini 等数百个模型 |
| 硅基流动 | `https://api.siliconflow.cn/v1` | https://cloud.siliconflow.cn/models | 国内聚合平台，以开源模型为主，额度以账号控制台为准 |
| OpenAI | 留空 | https://developers.openai.com/api/docs/models | 协议的原产地 |
| Anthropic | `https://api.anthropic.com/v1/` | https://platform.claude.com/docs/en/about-claude/models/overview | 官方兼容层，定位是测试对比，见下文 |
| Google Gemini | `https://generativelanguage.googleapis.com/v1beta/openai/` | https://ai.google.dev/gemini-api/docs/models | 官方兼容端点 |
| DeepSeek | `https://api.deepseek.com` | https://api-docs.deepseek.com/quick_start/pricing | 价格低，结构化输出只支持 JSON 模式 |
| 阿里云百炼 | `https://dashscope.aliyuncs.com/compatible-mode/v1` | https://help.aliyun.com/zh/model-studio/models | 通义千问，官方已推荐迁移到工作空间专属域名，旧地址仍可用 |
| 智谱 | `https://open.bigmodel.cn/api/paas/v4` | https://docs.bigmodel.cn/cn/guide/start/model-overview | 有免费的 Flash 档 |
| Ollama | `http://localhost:11434/v1` | https://ollama.com/search | 本地运行，免费，数据不出机器，密钥填任意非空值 |

其他厂商，比如 Kimi、豆包、百度千帆、腾讯混元、MiniMax、xAI、Mistral、Groq、Together，几乎都提供兼容端点，在它们的文档里搜 OpenAI compatible 就能找到地址。

### 怎么选

| 你的诉求 | 推荐 |
|---------|------|
| 省事 | 注册一个聚合平台，一个密钥试遍所有模型 |
| 省钱 | 本地 Ollama，或检查账户中可用的免费额度和模型能力 |
| 已有账号 | 直接用 |

### 怎么拿到密钥

各家控制台长得不一样，但流程是同一套：

1. **注册账号**。国内平台多数要求实名认证，国际平台通常要绑定国际信用卡；没有国际信用卡的读者走聚合平台或国内厂商更省事。
2. **找到密钥页**。控制台里通常叫「API Keys」「密钥管理」「API 密钥」，多数在账号设置或左侧导航里。
3. **新建密钥并立刻复制保存**。**多数平台只完整显示一次**，关掉页面就只能看到前几位，丢了只能重新生成。
4. **充值或领取免费额度**。先查看账号的可用额度和有效期，再决定是否充值。余额为零时调用会报 `RateLimitError` 或余额不足的错误。

拿到密钥后就填进 `LLM_API_KEY`。密钥一旦泄露（不小心贴进聊天、提交到公开仓库），**立刻回控制台吊销并重新生成**，不要指望删掉记录就没事，公开仓库的历史提交会被爬虫秒级扫描。

### 三种典型配置

型号名以各家官网为准。

```bash
# 配置一：DeepSeek 官方
export LLM_API_KEY="sk-..."
export LLM_BASE_URL="https://api.deepseek.com"
export LLM_MODEL="deepseek-v4-flash"          # 以官网为准
```

```bash
# 配置二：OpenRouter，换模型只需改最后一行
export LLM_API_KEY="sk-or-..."
export LLM_BASE_URL="https://openrouter.ai/api/v1"
export LLM_MODEL="<从模型页复制的提供方/模型 ID>"  # 以官网为准，格式为 厂商/模型
```

```bash
# 配置三：本地 Ollama，先执行 ollama pull qwen3:8b
export LLM_API_KEY="ollama"                   # 任意非空值即可
export LLM_BASE_URL="http://localhost:11434/v1"
export LLM_MODEL="qwen3:8b"                   # 以官网为准
```

### 关于 Anthropic 兼容层

Claude 的原生接口是 Messages API，和 OpenAI 的形状不同。Anthropic 官方提供了一个 OpenAI SDK 兼容层，把 `base_url` 指向它就能用本书的代码直接调 Claude。但官方明确说这个兼容层主要用于测试和对比模型能力，**不是长期的生产方案**。

> **演进注解 · Claude 的兼容层**　旧版将 `response_format` 列为忽略项。当前文档列出支持的写法为 `json_schema` 加 `strict: true`，并限制可用的 Schema 特性。`json_object` 会返回 400。函数工具定义里的 `strict` 和请求参数 `reasoning_effort` 仍被忽略。这几个同名或相似的字段要分别检查。[Anthropic 兼容层字段表](https://platform.claude.com/docs/en/cli-sdks-libraries/libraries/openai-sdk)

在生产中依赖 Claude 特有能力时，按原生 Messages API 的文档实现并测试；经第三方网关调用时，还需核对网关实际透传的字段。

{% hint style="warning" %}
云端按服务商的计费规则收费，本地 Ollama 推理占用自己的计算资源。学习阶段可以先用轻量模型把代码跑通，确认逻辑没问题后再切到旗舰档看效果差异。[第一章](../01-foundations/README.md)的算账一节给了估算方法。
{% endhint %}

## 如何检查接口兼容性

本书的可运行脚本使用 Chat Completions。OpenAI 对新集成推荐 Responses API，两者都支持函数调用。Ollama 也实现了 Responses 的一部分，其中包括无状态文本请求；服务端续接对话、托管工具等能力要逐项核对。[OpenAI 迁移指南](https://developers.openai.com/api/docs/guides/migrate-to-responses) · [Ollama 兼容性说明](https://docs.ollama.com/api/openai-compatibility)

| 从仓库根目录运行 | 检查什么 | 通过的标志 |
|---|---|---|
| `python 02-setup/code/check_env.py` | 密钥、地址、模型名 | 收到一条文本回复 |
| `python 05-agent-loop/code/agent_loop.py` | 该模型的函数工具与结果回传 | 能看到工具名、执行结果被送回后的最终答复 |
| `python 04-prompting/code/structured_output.py` | 服务端格式约束和本地校验 | 记下实际使用的方案 A、B 或 C，并看到完整工单字段 |

先安装相应章节的依赖。服务商返回参数不支持时，核对报错中的字段及模型文档。测试成功的组合可记为「端点、模型 ID、SDK 版本、已通过的案例」，留作换模型时的对照。

> **演进注解 · 接口选型**　早期跨厂商示例多围绕 `/chat/completions` 编写，OpenAI 平台上的托管 Agent 还曾使用 Assistants API。后者已于 2026-08-26 下线。维护兼容端点上的手写循环可以继续使用 Chat Completions，迁移托管工具时再核对 Responses 的状态和工具接口。[Assistants 迁移指南](https://developers.openai.com/api/docs/assistants/migration) · [本书两套接口对照](../03-llm-api/README.md)

## 大文件说明

| 章节 | 依赖 | 大小 | 位置 |
|------|------|------|------|
| [第六章](../06-rag/README.md)、[第九章](../09-final-project/README.md) | chromadb 默认嵌入模型 all-MiniLM-L6-v2 | 约 80MB | `~/.cache/chroma/onnx_models/` |
| 选用本地 Ollama 时 | `ollama pull qwen3:8b` | 约 5.2GB | `~/.ollama/models/` |

chromadb 第一次生成向量时会自动下载嵌入模型，只下载一次。网络受限时可以手动下载：

```text
https://chroma-onnx-models.s3.amazonaws.com/all-MiniLM-L6-v2/onnx.tar.gz
```

解压到 `~/.cache/chroma/onnx_models/all-MiniLM-L6-v2/onnx/`。其余章节没有大文件依赖。

### Ollama 的硬件要求

先查具体模型标签的下载体积，再用实际客服请求观察运行时占用。以 `qwen3:4b-instruct-2507-q4_K_M` 为例，量化权重约 2.5 GB；运行时还要容纳上下文和推理缓冲区。显存或统一内存吃紧时，模型可能变慢、部分计算转到 CPU，或者直接加载失败。[模型标签](https://ollama.com/library/qwen3:4b-instruct-2507-q4_K_M) · [Ollama 上下文长度说明](https://docs.ollama.com/context-length)

> **演进注解 · 给本地 Agent 估算内存**　早期单轮聊天教程常按参数量给一张「能跑哪档模型」的表。工具型 Agent 每轮还要读工具定义、查询结果和必要历史。即使能回答一句「你好」，带上这批内容也可能超出上下文预算。

1. 用目标模型运行本章的 `check_env.py`，模型加载后在另一终端执行 `ollama ps`，查看 `PROCESSOR` 和 `CONTEXT`。
2. 再运行第五章的工具示例。记录是否确实调用了函数、应用是否收到工具调用后的最终答复。若客服忘了上一轮的订单号，先查输入里是否还保留了订单号，再查上下文配置。
3. 需要增加上下文时，先在 Ollama 服务端设置 `OLLAMA_CONTEXT_LENGTH`，再用同一个问题复测延迟和内存。macOS 桌面应用和命令行启动的服务各自读取启动环境。[Ollama FAQ](https://docs.ollama.com/faq)

本书实测使用 Apple M1、16 GiB 统一内存和 Ollama 0.40.16。将上述 4B 模型的上下文设为 8192 后，`check_env.py` 收到「成功」，`/api/ps` 返回的 `size_vram` 约为 3.55 GiB。这个数字描述该配置下 Ollama 报告的模型占用，预算还需给操作系统、Python 服务和向量库留空间。同一个模型接上知识库后，六个客服问题中仍有答错的案例。[Ollama 运行状态字段](https://docs.ollama.com/api/ps) · [第九章实测](../09-final-project/README.md#本地模型实测)

## 实战案例：连通性自检

这个脚本只做一件事：用你配好的三个环境变量发一条最短的消息，确认整条链路是通的。它也是全书所有案例的最小骨架，后面每个文件的开头都长得和它一样。本节代码也放在本章的 `code/` 目录下，可直接运行。

### 准备

```bash
pip install openai
export LLM_API_KEY="你的密钥"
export LLM_BASE_URL="服务商地址"
export LLM_MODEL="模型名"
```

### 代码

{% code title="check_env.py" lineNumbers="true" %}
```python
"""连通性自检：确认三个环境变量配置正确，模型能回话。"""
import os
from openai import OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]

print(f"base_url = {client.base_url}")
print(f"model    = {MODEL}")

response = client.chat.completions.create(
    model=MODEL,
    messages=[{"role": "user", "content": "回复两个字：成功"}],
)
print(f"回复     = {response.choices[0].message.content}")
```
{% endcode %}

### 运行

```bash
python 02-setup/code/check_env.py
```

### 预期输出

```text
base_url = https://api.deepseek.com/
model    = deepseek-v4-flash
回复     = 成功
```

### 常见错误

| 报错 | 原因 | 处理 |
|------|------|------|
| `KeyError: 'LLM_API_KEY'` | 环境变量没在当前终端生效 | 重新 `export` 或重开终端 |
| `AuthenticationError` | 密钥不对 | 核对密钥 |
| `NotFoundError` | 模型名写错 | 去服务商的模型列表页核对 |
| `RateLimitError` | 触发限流，或余额不足 | 稍后重试；余额不足去控制台充值。第三章会讲怎么分辨两者 |
| `APIConnectionError` | 网络不通，或需要代理 | 检查能否访问 `LLM_BASE_URL`；需要代理时设置 `HTTPS_PROXY` 环境变量，或换国内可直达的服务商 |
| `PermissionDeniedError` | 地区限制，或密钥没有该模型的权限 | 换服务商或聚合平台；到控制台确认该密钥是否开通了这个模型 |

这些错误的含义和处理策略在[第三章](../03-llm-api/README.md)会系统讲到。

## 速查

**环境变量**

```bash
export LLM_API_KEY="..."      # 必填
export LLM_BASE_URL="..."     # 可留空，走 OpenAI 官方
export LLM_MODEL="..."        # 必填
```

**Windows PowerShell**

```powershell
.venv\Scripts\Activate.ps1                                  # 激活；报禁止运行脚本时先执行下一行
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
$env:LLM_API_KEY = "..."                                     # 当前窗口有效
setx LLM_API_KEY "..."                                       # 持久化，新窗口生效
```

**.env 文件**

```text
LLM_API_KEY=...
LLM_BASE_URL=...
LLM_MODEL=...
```

```python
from dotenv import load_dotenv
load_dotenv()                      # 或 load_dotenv(".env.openrouter") 切换配置
```

`.env` 和 `.env.*` 必须进 `.gitignore`。

**前导代码**

```python
client = OpenAI(api_key=os.environ["LLM_API_KEY"], base_url=os.getenv("LLM_BASE_URL") or None)
MODEL = os.environ["LLM_MODEL"]
```

**常用 base_url**

| 服务商 | 地址 |
|-------|------|
| OpenRouter | `https://openrouter.ai/api/v1` |
| DeepSeek | `https://api.deepseek.com` |
| 智谱 | `https://open.bigmodel.cn/api/paas/v4` |
| 阿里云百炼 | `https://dashscope.aliyuncs.com/compatible-mode/v1` |
| Ollama | `http://localhost:11434/v1` |

**版本**：Python ≥ 3.11 · 本轮依赖版本见本章「依赖安装方式」 · python-dotenv（可选）

**自检命令**：`pip install openai && python 02-setup/code/check_env.py`

**报错速判**：`KeyError` 变量没生效 · `AuthenticationError` 密钥错 · `NotFoundError` 模型名错 · `RateLimitError` 限流或欠费 · `APIConnectionError` 网络或代理 · `PermissionDeniedError` 地区或权限

## 自检

1. 为什么本书要求 Python 3.11 以上，而不是接受任何 3.x？
2. 三个环境变量分别回答了模型服务的哪三个问题？
3. 前导代码为什么对 `LLM_API_KEY` 用 `os.environ[...]`，对 `LLM_BASE_URL` 却用 `os.getenv`？
4. Anthropic 的 OpenAI 兼容层为什么不适合生产环境？
5. Responses API 比 Chat Completions 更新，本书为什么仍然选择后者？
6. `load_dotenv()` 之后前导代码为什么一行都不用改？`.env` 文件为什么必须进 `.gitignore`？
