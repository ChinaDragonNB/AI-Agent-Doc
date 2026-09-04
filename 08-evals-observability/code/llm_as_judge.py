"""LLM-as-Judge：给开放式客服回答打分。

当输出没有标准答案时，用另一个模型当裁判。三个要点：
1. 评分标准必须具体，按维度给分。
2. 裁判输出用 json_schema 强约束，便于统计。
3. 评分标准里明确抵消已知偏差（长度、文风）。
4. 服务商不支持 json_schema 时，降级为 JSON 模式并用代码校验字段。
"""

import json
import os

from openai import BadRequestError, OpenAI

client = OpenAI(
    api_key=os.environ["LLM_API_KEY"],
    base_url=os.getenv("LLM_BASE_URL") or None,   # 留空则走 OpenAI 官方
)
MODEL = os.environ["LLM_MODEL"]

JUDGE_SYSTEM = """你是严格的客服质量评审员，根据评分标准对客服回答打分。

评分标准（每项 1 到 5 分）：
- accuracy：退换货规则、处理流程是否正确，有无事实错误。
  本店规则：非质量问题签收后 7 天内可无理由退货，质量问题 15 天内可退换，超期不可退。
- grounded：是否引用具体政策条款，而不是空泛表态。
- actionable：客户能否照着一步步操作。

注意：回答长短与分数无关，不要偏好长回答。理由用一句话。"""

# 裁判输出的结构：strict 模式要求所有字段必填、禁止额外字段。
JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "accuracy": {"type": "integer", "description": "准确性 1-5"},
        "grounded": {"type": "integer", "description": "有据可依 1-5"},
        "actionable": {"type": "integer", "description": "可执行性 1-5"},
        "reason": {"type": "string", "description": "一句话理由"},
    },
    "required": ["accuracy", "grounded", "actionable", "reason"],
    "additionalProperties": False,
}

# 降级到 JSON 模式时，字段要求只能靠提示词说清楚（JSON 模式要求提示词里出现「JSON」）。
FALLBACK_HINT = (
    "只输出一个 JSON 对象，必须且只能包含这些字段："
    "accuracy、grounded、actionable（整数 1 到 5）、reason（字符串）。"
)

QUESTION = "客户说跑步鞋收到 10 天了，穿过一次想退，怎么处理？"

# 两个待评回答：一个敷衍，一个专业。
ANSWERS = {
    "回答A（敷衍）": "这个要看情况哦，建议您先看看退货政策，不行的话再联系我们。",
    "回答B（专业）": (
        "按本店政策，非质量问题的无理由退货期是签收后 7 天，客户已收到 10 天，"
        "不再符合无理由退货条件。处理步骤：1）先询问鞋子是否有质量问题，如开胶、断底；"
        "2）有质量问题的，15 天内可退换，请客户提供照片，由售后判定；"
        "3）无质量问题的，如实告知已超过无理由退货期，并说明理由；"
        "4）若判定可退，告知退款会在审核通过后原路退回。"
    ),
}


def judge(question: str, answer: str) -> dict:
    # 生产建议：裁判用更强的模型，且与被评模型不是同一家。
    messages = [
        {"role": "system", "content": JUDGE_SYSTEM},
        {"role": "user", "content": f"问题：{question}\n\n待评回答：{answer}"},
    ]
    try:
        response = client.chat.completions.create(
            model=MODEL,
            response_format={
                "type": "json_schema",
                "json_schema": {"name": "judge_result", "schema": JUDGE_SCHEMA, "strict": True},
            },
            messages=messages,
        )
    except BadRequestError:
        # 服务商不支持 json_schema（如 DeepSeek 只支持 JSON 模式）：降级为 json_object，
        # 字段要求写进提示词，解析后用代码校验。
        response = client.chat.completions.create(
            model=MODEL,
            response_format={"type": "json_object"},
            messages=messages + [{"role": "system", "content": FALLBACK_HINT}],
        )
    verdict = json.loads(response.choices[0].message.content)
    missing = [k for k in JUDGE_SCHEMA["required"] if k not in verdict]
    if missing:
        raise ValueError(f"裁判输出缺字段：{missing}，请检查降级提示词")
    verdict["total"] = verdict["accuracy"] + verdict["grounded"] + verdict["actionable"]
    return verdict


if __name__ == "__main__":
    print(f"问题：{QUESTION}\n")
    for name, ans in ANSWERS.items():
        v = judge(QUESTION, ans)
        print(f"【{name}】总分 {v['total']} / 15")
        print(f"  准确性 {v['accuracy']}  有据可依 {v['grounded']}  可执行性 {v['actionable']}")
        print(f"  理由：{v['reason']}\n")

    # 进阶做法：
    # 1. 同一回答让裁判评 3 次取中位数，降低随机性。
    # 2. 抽样 10% 人工复核裁判的判断，用金标准校准评分标准。
    # 3. 对比评估（A 和 B 哪个好）通常比绝对打分更稳定，记得交换顺序各评一次。
