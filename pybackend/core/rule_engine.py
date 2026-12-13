"""规则推理引擎 —— JSON 结构化 DSL + 朴素前向链 + Cypher 编译。

将规则条件（entity_type / property / relation / temporal）编译为 Cypher 片段，
交给 Neo4j 做图模式匹配；所有参数走参数化查询，变量名与比较操作符均来自白名单，
杜绝 Cypher 注入。

P0 阶段规则集先硬编码（西太平洋军事态势战法规则），P1 起改为从 MySQL 加载。
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

_VAR_RE = re.compile(r"^\?[A-Za-z_][A-Za-z0-9_]*$")
_PLACEHOLDER_RE = re.compile(r"\?[A-Za-z_]\w*")

# 属性比较操作符 → Cypher 比较符（白名单）
_OP_CYPHER = {
    "==": "=",
    "=": "=",
    "!=": "<>",
    ">": ">",
    ">=": ">=",
    "<": "<",
    "<=": "<=",
}

# goal 召回分词：按非「中文字 / 字母 / 数字 / 下划线」切分
_GOAL_SPLIT_RE = re.compile(r"[^\w\u4e00-\u9fff]+")


# ==================== 数据模型 ====================


@dataclass
class RuleCondition:
    kind: str
    var: str = ""
    params: Dict[str, Any] = field(default_factory=dict)


@dataclass
class RuleAction:
    kind: str
    content: str = ""
    confidence: float = 1.0
    head: str = ""       # derive_relation 专用：关系头实体占位符（?t）
    predicate: str = ""  # derive_relation 专用：关系谓词
    tail: str = ""       # derive_relation 专用：关系尾实体占位符（?action）


@dataclass
class Rule:
    id: str
    name: str
    priority: int = 0
    description: str = ""
    conditions: List[RuleCondition] = field(default_factory=list)
    actions: List[RuleAction] = field(default_factory=list)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Rule":
        conditions = [
            RuleCondition(
                kind=c["kind"],
                var=c.get("var", ""),
                params={k: v for k, v in c.items() if k not in ("kind", "var")},
            )
            for c in d.get("conditions", [])
        ]
        actions = [
            RuleAction(
                kind=a["kind"],
                content=a.get("content", ""),
                confidence=float(a.get("confidence", 1.0)),
                head=a.get("head", ""),
                predicate=a.get("predicate", ""),
                tail=a.get("tail", ""),
            )
            for a in d.get("actions", [])
        ]
        return cls(
            id=str(d.get("id", "")),
            name=d.get("name", ""),
            priority=int(d.get("priority", 0)),
            description=d.get("description", ""),
            conditions=conditions,
            actions=actions,
        )

    def describe(self) -> str:
        """规则的人类可读摘要，供 list_rules 展示。"""
        conds = []
        for c in self.conditions:
            p = c.params
            if c.kind == "entity_type":
                conds.append(f"{c.var} 是「{p.get('type', '')}」")
            elif c.kind == "property":
                conds.append(f"{c.var}.{p.get('attr', '')} {p.get('op', '=')} {p.get('value', '')}")
            elif c.kind == "relation":
                conds.append(f"{p.get('head', '')} -[{p.get('predicate', '')}]-> {p.get('tail', '')}")
            elif c.kind == "temporal":
                conds.append(f"时间约束 {p}")
        acts = [a.content for a in self.actions if a.kind == "recommend"]
        return f"[优先级{self.priority}] {self.name}（{self.description}）| 条件：{' 且 '.join(conds)} | 动作：{'；'.join(acts)}"


@dataclass
class Conclusion:
    rule_id: str
    rule_name: str
    content: str
    facts: List[str] = field(default_factory=list)
    kind: str = "recommend"


@dataclass
class ReasonResult:
    conclusions: List[Conclusion] = field(default_factory=list)
    evaluated_rules: int = 0      # 实际评估的规则数
    query_count: int = 0          # 图查询次数
    matched_bindings: int = 0     # 命中事实绑定组数
    elapsed_ms: int = 0           # 推理耗时（毫秒）
    pending_derived: int = 0      # 进入人工审核的推导关系数

    def to_text(self) -> str:
        diag = (f"评估规则 {self.evaluated_rules} 条 / 图查询 {self.query_count} 次"
                f" / 命中绑定 {self.matched_bindings} 组 / 耗时 {self.elapsed_ms}ms")
        if not self.conclusions:
            msg = f"未命中任何规则（{diag}），无法给出基于规则的推演结论。"
            if self.pending_derived:
                msg += f"\n另有 {self.pending_derived} 条推导关系已进入人工审核（pending）。"
            return msg
        lines = [f"规则推演共命中 {len(self.conclusions)} 条结论（{diag}）："]
        for i, c in enumerate(self.conclusions, 1):
            lines.append(f"\n【结论 {i}】命中规则「{c.rule_name}」")
            lines.append(f"  建议：{c.content}")
            if c.facts:
                lines.append("  依据事实：")
                for f in c.facts:
                    lines.append(f"    · {f}")
        if self.pending_derived:
            lines.append(f"\n另有 {self.pending_derived} 条推导关系已进入人工审核（pending）。")
        return "\n".join(lines)


# ==================== 硬编码 P0 规则集（西太平洋军事态势） ====================

_P0_RULES: List[Dict[str, Any]] = [
    {
        "id": "rule_threat_intercept",
        "name": "外部威胁目标拦截",
        "priority": 10,
        "description": "敌方作战平台威胁我方作战平台时，执行前出拦截反制",
        "conditions": [
            {"kind": "entity_type", "var": "?t", "type": "作战平台"},
            {"kind": "property", "var": "?t", "attr": "side", "op": "!=", "value": "中国"},
            {"kind": "relation", "head": "?t", "predicate": "威胁", "tail": "?asset", "direction": "out"},
            {"kind": "property", "var": "?asset", "attr": "side", "op": "=", "value": "中国"},
        ],
        "actions": [
            {"kind": "recommend", "content": "对「?t」执行前出拦截/反制，保护我方资产「?asset」"},
        ],
    },
    {
        "id": "rule_anti_carrier",
        "name": "反航母打击",
        "priority": 9,
        "description": "我方反舰武器可打击敌方航母时，实施反舰打击",
        "conditions": [
            {"kind": "entity_type", "var": "?w", "type": "武器"},
            {"kind": "property", "var": "?w", "attr": "weaponType", "op": "contains", "value": "反舰"},
            {"kind": "relation", "head": "?w", "predicate": "打击", "tail": "?ship", "direction": "out"},
            {"kind": "entity_type", "var": "?ship", "type": "作战平台"},
            {"kind": "property", "var": "?ship", "attr": "platformType", "op": "=", "value": "航空母舰"},
        ],
        "actions": [
            {"kind": "recommend", "content": "使用「?w」对「?ship」实施反舰打击"},
        ],
    },
    {
        "id": "rule_stealth_alert",
        "name": "隐身战机部署预警",
        "priority": 8,
        "description": "敌方隐身战斗机部署于某基地时，进行持续跟踪监视",
        "conditions": [
            {"kind": "entity_type", "var": "?f", "type": "作战平台"},
            {"kind": "property", "var": "?f", "attr": "platformType", "op": "contains", "value": "隐身"},
            {"kind": "property", "var": "?f", "attr": "side", "op": "=", "value": "美国"},
            {"kind": "relation", "head": "?f", "predicate": "部署于", "tail": "?base", "direction": "out"},
            {"kind": "entity_type", "var": "?base", "type": "军事基地"},
        ],
        "actions": [
            {"kind": "recommend", "content": "对部署于「?base」的「?f」进行持续跟踪监视"},
        ],
    },
]


# ==================== 引擎 ====================


class RuleEngine:
    """朴素前向链引擎：加载规则 → 条件编译 Cypher → 匹配 → 实例化 → 输出结论。"""

    @staticmethod
    def load_rules(model_id: Optional[int] = None) -> List[Rule]:
        """加载规则集。P1 起优先从 MySQL 按 model_id 读取启用规则；查库异常时回退硬编码兜底。"""
        try:
            from utils.db.mysql_client import MysqlClient

            rows = MysqlClient().get_rules(model_id)
            return [Rule.from_dict(d) for d in rows]
        except Exception as e:
            logger.warning("规则查库失败，回退硬编码兜底（model_id=%s）: %s", model_id, e)
            return [Rule.from_dict(d) for d in _P0_RULES]

    @staticmethod
    def _cvar(var: str) -> str:
        """校验变量名并去掉前缀 '?'，得到 Cypher 变量标识符。"""
        if not _VAR_RE.match(var or ""):
            raise ValueError(f"非法变量名: {var!r}")
        return var[1:]

    def build_query(self, rule: Rule, model_id: int) -> tuple[str, Dict[str, Any]]:
        """整条规则 → (完整 Cypher, 参数 dict)。所有用户输入均走参数化查询。"""
        matches: List[str] = []
        wheres: List[str] = []
        params: Dict[str, Any] = {"mid": model_id}
        introduced: set[str] = set()
        typed: set[str] = set()
        entity_vars: List[str] = []
        rel_vars: List[str] = []

        def ensure_entity(v: str) -> None:
            if v not in introduced:
                matches.append(f"({v}:Entity {{modelId: $mid}})")
                introduced.add(v)
                entity_vars.append(v)

        idx = 0
        for cond in rule.conditions:
            kind = cond.kind
            p = cond.params
            if kind == "entity_type":
                v = self._cvar(cond.var)
                if v in typed:
                    raise ValueError(f"变量 {cond.var} 被重复声明 entity_type")
                tkey = f"type_{idx}"
                params[tkey] = p.get("type", "")
                if v in introduced:
                    # 变量已由 relation 先引入（无类型约束），补充类型约束到 WHERE
                    wheres.append(f"{v}.type = ${tkey}")
                else:
                    matches.append(f"({v}:Entity {{modelId: $mid, type: ${tkey}}})")
                    introduced.add(v)
                    entity_vars.append(v)
                typed.add(v)
            elif kind == "property":
                v = self._cvar(cond.var)
                ensure_entity(v)
                op = p.get("op", "==")
                akey, vkey = f"attr_{idx}", f"value_{idx}"
                params[akey] = p.get("attr", "")
                params[vkey] = p.get("value", "")
                if op == "contains":
                    wheres.append(f"toString({v}[${akey}]) CONTAINS ${vkey}")
                elif op in _OP_CYPHER:
                    cypher_op = _OP_CYPHER[op]
                    expr = f"{v}[${akey}] {cypher_op} ${vkey}"
                    # 三值逻辑修正：属性缺失（NULL）时，!= 应视为“不相等”成立，
                    # 否则 `NULL <> '中国'` 结果为 null，会意外把无该属性的实体排除掉
                    if op == "!=":
                        expr = f"({v}[${akey}] IS NULL OR {expr})"
                    wheres.append(expr)
                else:
                    raise ValueError(f"不支持的属性比较操作符: {op!r}")
            elif kind == "relation":
                head = self._cvar(p.get("head", ""))
                tail = self._cvar(p.get("tail", ""))
                ensure_entity(head)
                ensure_entity(tail)
                rvar = f"r{len(rel_vars)}"
                rel_vars.append(rvar)
                hops = p.get("hops")
                if hops:
                    hmax = int(hops)
                    if hmax < 1:
                        raise ValueError("hops 必须 >= 1")
                    pat = f"[{rvar}:RELATION*1..{hmax}]" if hmax > 1 else f"[{rvar}:RELATION]"
                else:
                    pat = f"[{rvar}:RELATION]"
                if p.get("direction") == "in":
                    matches.append(f"({head})<-{pat}-({tail})")
                else:
                    matches.append(f"({head})-{pat}->({tail})")
                pkey = f"pred_{idx}"
                wheres.append(f"coalesce({rvar}.predicate, {rvar}.type) = ${pkey}")
                params[pkey] = p.get("predicate", "")
            elif kind == "temporal":
                if not rel_vars:
                    raise ValueError("temporal 条件必须位于至少一个 relation 条件之后")
                rvar = rel_vars[-1]
                if p.get("as_of"):
                    k = f"asof_{idx}"
                    params[k] = p["as_of"]
                    wheres.append(f"({rvar}.vt_from = '' OR {rvar}.vt_from <= ${k})")
                    wheres.append(f"({rvar}.vt_to = '' OR {rvar}.vt_to >= ${k})")
                if p.get("from_time"):
                    k = f"from_{idx}"
                    params[k] = p["from_time"]
                    wheres.append(f"({rvar}.vt_to = '' OR {rvar}.vt_to >= ${k})")
                if p.get("to_time"):
                    k = f"to_{idx}"
                    params[k] = p["to_time"]
                    wheres.append(f"({rvar}.vt_from = '' OR {rvar}.vt_from <= ${k})")
            else:
                raise ValueError(f"不支持的条件类型: {kind!r}")
            idx += 1

        returns = []
        for v in entity_vars:
            returns.append(f"coalesce({v}.name, {v}.canonicalName) AS {v}")
            returns.append(f"{v}.type AS {v}__type")
        for rvar in rel_vars:
            returns.append(f"coalesce({rvar}.predicate, {rvar}.type) AS {rvar}")

        cypher = "MATCH " + "\nMATCH ".join(matches)
        if wheres:
            cypher += "\nWHERE " + "\n  AND ".join(wheres)
        cypher += "\nRETURN " + ", ".join(returns)
        return cypher, params

    def match(self, rule: Rule, model_id: int) -> List[Dict[str, Any]]:
        """执行规则查询，返回所有满足条件的事实绑定组合。"""
        from core.agent_tools import _query  # 延迟导入，避免与 agent_tools → rule_tools 的循环依赖

        cypher, params = self.build_query(rule, model_id)
        return _query(cypher, **params)

    def _substitute(self, content: str, binding: Dict[str, Any]) -> str:
        """将文案中的 ?var 占位符替换为绑定到的实体名。"""
        return _PLACEHOLDER_RE.sub(
            lambda m: str(binding.get(m.group(0)[1:], m.group(0))),
            content,
        )

    def _build_facts(self, rule: Rule, binding: Dict[str, Any]) -> List[str]:
        """从规则条件 + 事实绑定构造可解释的依据事实。"""
        facts: List[str] = []
        for cond in rule.conditions:
            if cond.kind == "entity_type":
                v = self._cvar(cond.var)
                name = binding.get(v)
                if name is not None:
                    facts.append(f"{cond.var} = {name}（类型：{binding.get(f'{v}__type')}）")
        for cond in rule.conditions:
            if cond.kind == "relation":
                h = self._cvar(cond.params.get("head", ""))
                t = self._cvar(cond.params.get("tail", ""))
                hname, tname = binding.get(h), binding.get(t)
                if hname is not None and tname is not None:
                    facts.append(f"{hname} --[{cond.params.get('predicate', '')}]--> {tname}")
        return facts

    def reason(self, model_id: int, goal: str = "", max_rules: int = 5) -> ReasonResult:
        """前向链入口：按 goal 相关性 + 优先级排序，匹配规则，输出可解释结论。"""
        import time

        start = time.time()
        max_rules = 5 if max_rules is None else max(1, min(20, int(max_rules)))

        rules = self.load_rules(model_id)
        if goal and goal.strip():
            # B1：goal 召回 —— 与 goal 相关的规则排前（相关性优先，其次优先级）
            rules = sorted(rules, key=lambda r: (-self._goal_score(r, goal), -r.priority))
        else:
            rules = sorted(rules, key=lambda r: -r.priority)

        result = ReasonResult()
        query_count = 0
        matched_bindings = 0
        for rule in rules[:max_rules]:
            if not rule.conditions:
                # 无条件规则无法构建图查询（空 MATCH 会导致 Cypher 语法错误），跳过
                logger.warning("规则「%s」无条件，跳过匹配", rule.name)
                continue
            query_count += 1
            bindings = self.match(rule, model_id)
            matched_bindings += len(bindings)
            for binding in bindings:
                facts = self._build_facts(rule, binding)
                for action in rule.actions:
                    if action.kind == "recommend":
                        result.conclusions.append(
                            Conclusion(
                                rule_id=rule.id,
                                rule_name=rule.name,
                                content=self._substitute(action.content, binding),
                                facts=facts,
                                kind="recommend",
                            )
                        )
                    elif action.kind == "derive_relation":
                        # 推导关系：实例化 head/tail，写 reasoning_conclusion（pending，走人工审核）
                        head_name = self._substitute(action.head, binding)
                        tail_name = self._substitute(action.tail, binding)
                        content = f"{head_name} --[{action.predicate}]--> {tail_name}"
                        facts_json = json.dumps({
                            "head": head_name,
                            "predicate": action.predicate,
                            "tail": tail_name,
                            "confidence": action.confidence,
                            "facts": facts,
                        }, ensure_ascii=False)
                        self._save_derived_conclusion(model_id, rule, content, facts_json)
                        result.pending_derived += 1

        result.evaluated_rules = min(len(rules), max_rules)
        result.query_count = query_count
        result.matched_bindings = matched_bindings
        result.elapsed_ms = int((time.time() - start) * 1000)
        return result

    @staticmethod
    def _save_derived_conclusion(model_id: int, rule: Rule, content: str, facts_json: str) -> None:
        """写推导关系结论到 reasoning_conclusion（status=pending，待人工审核）。"""
        from utils.db.mysql_client import MysqlClient

        try:
            rule_id = int(rule.id) if str(rule.id).isdigit() else None
        except (TypeError, ValueError):
            rule_id = None
        try:
            MysqlClient().save_reasoning_conclusion(
                model_id=model_id,
                rule_id=rule_id,
                conclusion_type="derived_relation",
                content=content,
                facts_json=facts_json,
            )
        except Exception as e:
            logger.warning("写推理结论表失败（规则「%s」）: %s", rule.name, e)

    @staticmethod
    def _goal_score(rule: Rule, goal: str) -> int:
        """规则与 goal 的相关性：goal 关键词命中规则名/描述/条件值时累计得分。"""
        if not goal:
            return 0
        text = f"{rule.name} {rule.description or ''}"
        for c in rule.conditions:
            for val in c.params.values():
                if isinstance(val, str):
                    text += f" {val}"
        score = 0
        for kw in _GOAL_SPLIT_RE.split(goal):
            if not kw:
                continue
            # 中文词 >= 2 字参与匹配；纯 ASCII 词（英文/数字）>= 3 字符才参与，
            # 避免 "F-35" 被切成 "F"/"35" 后短词误匹配
            if kw.isascii():
                if len(kw) < 3:
                    continue
            elif len(kw) < 2:
                continue
            if kw in text:
                score += 1
        return score
