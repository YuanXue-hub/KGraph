"""LangChain 规则推理工具 —— 暴露规则查询与演绎推理能力给 Agent。"""

from langchain_core.tools import tool

from core.rule_engine import ReasonResult, RuleEngine

_engine = RuleEngine()


def run_reason(model_id: int, goal: str, max_rules: int = 5) -> ReasonResult:
    """执行演绎推理并返回结构化结果（含推导关系候选）。

    供 reason_with_rules 工具与对话流的自定义工具节点复用：工具仅取 to_text()，
    而工具节点还需要拿到 derivations 候选明细用于中断确认。
    """
    if not goal or not goal.strip():
        raise ValueError("goal 不能为空。")
    max_rules = max(1, min(10, int(max_rules)))
    return _engine.reason(model_id, goal=goal, max_rules=max_rules)


@tool
def list_rules(model_id: int, keyword: str = "") -> str:
    """列出当前图谱模型可用的推理规则（战法/判定规则），供判断有哪些规则可调用。

    参数：
      - model_id: 图谱模型 ID
      - keyword:  可选，按规则名称或描述过滤

    用法：当用户问"该怎么做/下一步/如何应对/依据什么规则"时，先调用本工具了解可用规则，
          再调用 reason_with_rules 执行演绎推理。
    """
    rules = _engine.load_rules(model_id)
    if keyword:
        kw = keyword.strip()
        rules = [r for r in rules if kw in r.name or kw in r.description]
    if not rules:
        return "当前图谱模型暂无可用规则。"
    rules = sorted(rules, key=lambda r: -r.priority)
    lines = [f"当前可用的推理规则（共 {len(rules)} 条，按优先级降序）："]
    for r in rules:
        lines.append(f"- {r.describe()}")
    return "\n".join(lines)


@tool
def reason_with_rules(model_id: int, goal: str, max_rules: int = 5) -> str:
    """基于图谱事实和规则集演绎推理，返回命中规则、依据事实和结论。

    参数：
      - model_id:  图谱模型 ID
      - goal:      推理目标（如"如何应对敌方威胁""有哪些反制手段"）
      - max_rules: 最多评估的规则数，默认 5

    返回每条结论对应「命中规则 + 建议 + 依据事实」，可解释可追溯。
    """
    try:
        return run_reason(model_id, goal, max_rules).to_text()
    except ValueError as e:
        return f"错误：{e}"
