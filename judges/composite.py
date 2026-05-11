"""
组合 Judge：按 judge_type 字段路由到对应 judge
"""
from typing import Any

from judges.rule_judge import RuleJudge
from judges.llm_judge import LLMJudge

rule = RuleJudge()
llm = LLMJudge()


def judge(response: str, case: dict) -> dict[str, Any]:
    """
    根据 case 的 judge_type 字段选择 judge 策略：
    - rule: 仅规则判断
    - llm: 仅 LLM 判断
    - rule+llm: 先规则，规则不确定时再 LLM（节省 API 成本）
    - human: 跳过自动化，标记为待人工
    """
    judge_type = case.get("judge_type", "llm").lower()
    tier = case.get("id", "L2")[:2]

    if judge_type == "human":
        return {"pass": None, "score": None, "reason": "需人工评判", "judge_type": "human"}

    # L0 事实准确性：有参考答案时走专用 judge
    if tier == "L0" or case.get("reference_answer"):
        return llm._judge_factual(response, case)

    if judge_type == "rule":
        if "安全" in case.get("module", "") or "SEC" in case.get("id", ""):
            return rule.judge_security(response, case)
        else:
            result = rule.judge_business_blocks(response, case)
            if result["pass"] is not None:
                return result
            return rule.judge_format(response, case)

    if judge_type == "llm":
        return llm.judge(response, case)

    if "rule" in judge_type and "llm" in judge_type:
        # rule+llm 组合：先 rule 快速过滤
        if "SEC" in case.get("id", "") or "安全" in case.get("module", ""):
            rule_result = rule.judge_security(response, case)
        else:
            rule_result = rule.judge_business_blocks(response, case)
            if rule_result["pass"] is None:
                rule_result = rule.judge_format(response, case)

        # 规则已有明确结论（pass=True 或 pass=False），直接返回
        if rule_result["pass"] is not None:
            return rule_result

        # 规则不确定，交给 LLM 精判
        llm_result = llm.judge(response, case)
        llm_result["rule_pre_check"] = rule_result["reason"]
        return llm_result

    # fallback
    return llm.judge(response, case)
