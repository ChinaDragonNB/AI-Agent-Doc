"""trace 报表：读 traces.jsonl，按 trace 汇总 Token 与成本，算延迟分位数。

单价通过环境变量传入，单位是「美元 / 百万 Token」：
  PRICE_IN=1 PRICE_OUT=4 python trace_report.py
这就是可观测性平台里「成本」和「延迟」两个面板的原理。
"""

import json
import os
import statistics
from collections import defaultdict
from pathlib import Path

TRACE_FILE = Path("traces.jsonl")
PRICE_IN = float(os.getenv("PRICE_IN", "1"))     # 输入单价：美元 / 1M Token
PRICE_OUT = float(os.getenv("PRICE_OUT", "4"))   # 输出单价：美元 / 1M Token

# 按 trace_id 聚合：一个 trace 就是一次完整任务。
usage = defaultdict(lambda: {"in": 0, "out": 0, "llm_ms": 0, "tool_ms": 0, "rounds": 0})
for line in TRACE_FILE.read_text(encoding="utf-8").splitlines():
    span = json.loads(line)
    t = usage[span["trace_id"]]
    if span["type"] == "llm":
        t["in"] += span["gen_ai.usage.input_tokens"]
        t["out"] += span["gen_ai.usage.output_tokens"]
        t["llm_ms"] += span["latency_ms"]
        t["rounds"] += 1
    elif span["type"] == "tool":
        t["tool_ms"] += span["latency_ms"]

costs, latencies = [], []
print(f"{'trace_id':<18}{'rounds':>7}{'in':>7}{'out':>6}{'cost($)':>10}{'ms':>7}")
for trace_id, t in usage.items():
    cost = t["in"] / 1e6 * PRICE_IN + t["out"] / 1e6 * PRICE_OUT   # 第一章的计费公式
    total_ms = t["llm_ms"] + t["tool_ms"]
    costs.append(cost)
    latencies.append(total_ms)
    print(f"{trace_id:<18}{t['rounds']:>7}{t['in']:>7}{t['out']:>6}{cost:>10.5f}{total_ms:>7}")

print(f"\n共 {len(costs)} 个 trace，总成本 ${sum(costs):.5f}，平均每次 ${sum(costs) / len(costs):.5f}")
if len(latencies) >= 2:
    cuts = statistics.quantiles(latencies, n=20)   # 19 个切点，第 10 个是 P50，第 19 个是 P95
    print(f"延迟 P50={cuts[9]:.0f}ms  P95={cuts[18]:.0f}ms  最大={max(latencies)}ms")
else:
    print("只有一个 trace，多运行几次 tracing.py 再算分位数。")
