"""Semantica 风格 Quality Layer：**只读审计**（只标记问题，不改答案）。

设计原则（2026-10 重构，详见 docs/校验墙重构设计-只标记不改写.md）：
  · 校验墙只读 payload，只向 QualityReport 追加 issue；
  · 实体名/类型/证据、关系的 s/p/o/vt/confidence、因果边一律不改；
  · 不删点、不删边、不合并、不补边；
  · 唯一允许产出的是「派生元数据」：证据字符坐标、置信标记、问题清单、建议动作。

规则编号：
  W1  证据（是否逐字在原文 + 坐标派生）
  W2  时态（vt_from <= vt_to，反序只报告）
  W3  实体同指（完全重复 / 值类近邻 / 名称近邻）
  W4  值与证据一致（金额/日期/字面值）
  W5  关系引用（未命中实体表 / 仅模糊命中）
  W6  低置信
  W7  实体类型是否在本体内
  W8  自环
  W9  事件名合并疑似（论元可能被改）
  W10 改写金丝雀（值不在证据且无合法改写来源）
  W11 重复三元组

兼容性：旧告警码（W1_RELATION_NO_EVIDENCE / W2_RELATION_VT_INVERTED /
W3_ENTITY_NEAR_DUP / W5_RELATION_CONF_LOW）通过 legacy_code 继续计入 stats，
前端可在一个版本周期内平滑迁移。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Tuple

from core.extraction_schema import (
    CONF_CAUSAL_KEEP,
    CONF_RELATION_KEEP,
    ExtractedEntity,
    ExtractedRelation,
    LlmExtractionPayload,
    TimeAnchor,
)

RULE_VERSION = "2026.10-readonly-v1"

# 近邻阈值：仅用于"发现候选/报错"，不再触发任何合并
NEAR_DUP_SIM = 0.85
EVENT_MERGE_SIM = 0.90

VALUE_TYPES = {"日期", "时间", "金额", "数量", "编号", "百分比", "金额区间"}
DATE_PREDICATES = {"发生于", "到账于", "截止日期", "截至", "交货日期为", "签订于", "起诉于"}
MONEY_PREDICATES = {"金额为", "单价为", "总价为", "欠款为", "支付"}

_CN_DATE_RE = re.compile(r"(\d{4})\s*[-年]\s*(\d{1,2})\s*[-月]\s*(\d{1,2})\s*日?")
_CN_MONTH_RE = re.compile(r"(\d{4})\s*[-年]\s*(\d{1,2})\s*月")
_AMOUNT_RE = re.compile(r"(?:[¥￥]\s*)?(\d[\d,]*(?:\.\d+)?)\s*(万)?\s*元?")
_CODE_RE = re.compile(r"^[A-Z]{2,}-\d{4}-\d{2,}$")

_PUNCT_MAP = {
    "“": '"', "”": '"', "‘": "'", "’": "'",
    "（": "(", "）": ")", "，": ",", "：": ":", "；": ";", "、": ",",
}


# ============================================================================
# 问题记录（只追加，不修改被测对象）
# ============================================================================
@dataclass
class QualityIssue:
    level: str = "WARNING"          # BLOCKER / ERROR / WARN / INFO
    code: str = ""
    message: str = ""
    entity_idx: Optional[int] = None
    relation_idx: Optional[int] = None
    causal_idx: Optional[int] = None
    anchor_idx: Optional[int] = None
    # v2 结构化字段
    target: Optional[Dict[str, Any]] = None
    actual: Optional[Any] = None
    expected: Optional[Any] = None
    evidence: Optional[Dict[str, Any]] = None
    detail: Optional[Dict[str, Any]] = None
    suggestion: Optional[Dict[str, Any]] = None
    auto_applicable: bool = False


@dataclass
class QualityReport:
    issues: List[QualityIssue] = field(default_factory=list)
    stats: Dict[str, int] = field(default_factory=dict)
    # 派生元数据（不属于答案，可安全下发）：证据坐标等
    derived: Dict[str, Any] = field(default_factory=dict)

    def add(self, level: str, code: str, message: str,
            legacy_code: Optional[str] = None, **kwargs) -> None:
        self.issues.append(QualityIssue(level=level, code=code, message=message, **kwargs))
        self.stats[code] = self.stats.get(code, 0) + 1
        if legacy_code:
            self.stats[legacy_code] = self.stats.get(legacy_code, 0) + 1


# ============================================================================
# 文本 / 值规范化工具（只用于比对，不回写）
# ============================================================================
def norm(s: str) -> str:
    s = re.sub(r"\s+", "", s or "")
    for a, b in _PUNCT_MAP.items():
        s = s.replace(a, b)
    return s


def is_date_like(s: str) -> bool:
    return bool(_CN_DATE_RE.search(s or "") or _CN_MONTH_RE.search(s or ""))


def to_date(s: str) -> Optional[str]:
    m = _CN_DATE_RE.search(s or "")
    if not m:
        return None
    y, mo, d = (int(x) for x in m.groups())
    return "%04d-%02d-%02d" % (y, mo, d)


def evidence_dates(text: str) -> List[str]:
    out = []
    for m in _CN_DATE_RE.finditer(text or ""):
        out.append("%04d-%02d-%02d" % tuple(int(x) for x in m.groups()))
    return out


def is_amount_like(s: str) -> bool:
    s = s or ""
    if is_date_like(s):
        return False
    if not re.search(r"\d", s):
        return False
    return bool(re.search(r"[¥￥]|元|万", s))


def to_amount(s: str) -> Optional[float]:
    if not s:
        return None
    t = s.replace(",", "").replace("，", "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*万\s*元?", t)
    if m:
        return float(m.group(1)) * 10000
    m = re.search(r"(\d+(?:\.\d+)?)", t)
    return float(m.group(1)) if m else None


def evidence_amounts(text: str) -> List[float]:
    """抽取证据中的金额候选：优先带『元/万』的严格匹配，否则退回纯数字（排除年份）。"""
    strict = []
    for m in re.finditer(r"(\d[\d,]*(?:\.\d+)?)\s*(万)?\s*元", text or ""):
        v = float(m.group(1).replace(",", ""))
        if m.group(2):
            v *= 10000
        strict.append(v)
    if strict:
        return strict
    loose = []
    for m in re.finditer(r"(\d[\d,]*(?:\.\d+)?)", text or ""):
        raw = m.group(1)
        v = float(raw.replace(",", ""))
        if "." not in raw and "," not in raw and 1900 <= v <= 2100:
            continue  # 年份，不是金额
        if v < 1:
            continue
        loose.append(v)
    return loose


def value_key(name: str, etype: Optional[str]) -> Optional[Tuple[str, str]]:
    """值类实体的规范化键；非值类返回 None（不参与值类比较）。"""
    if is_date_like(name):
        d = to_date(name)
        return ("DATE", d) if d else ("DATE_RAW", norm(name))
    if is_amount_like(name):
        v = to_amount(name)
        return ("AMOUNT", f"{v:.2f}") if v is not None else ("AMOUNT_RAW", norm(name))
    if (etype in {"编号", "单号", "文号"} or _CODE_RE.match((name or "").strip().upper())):
        return ("CODE", re.sub(r"\s+", "", name).upper())
    return None


def is_value_like(name: str, etype: Optional[str]) -> bool:
    return value_key(name, etype) is not None


def name_sim(a: str, b: str) -> float:
    sa, sb = set(a), set(b)
    if not sa and not sb:
        return 1.0
    jacc = len(sa & sb) / len(sa | sb) if (sa | sb) else 0.0
    return max(jacc, SequenceMatcher(None, a, b).ratio())


def _snippet(text: str, needle: str, width: int = 40) -> str:
    flat = re.sub(r"\s+", " ", text or "")
    i = flat.find(needle or "")
    if i < 0:
        return flat[: width * 2] + ("…" if len(flat) > width * 2 else "")
    a, b = max(0, i - width), min(len(flat), i + len(needle) + width)
    return ("…" if a > 0 else "") + flat[a:b] + ("…" if b < len(flat) else "")


def _find_span(text: str, evidence: str) -> Optional[List[int]]:
    if not evidence:
        return None
    start = (text or "").find(evidence)
    if start < 0:
        return None
    return [start, start + len(evidence) - 1]


# ============================================================================
# W1 证据：必须逐字出现在原文；命中后派生坐标（不回写）
# ============================================================================
def audit_evidence(payload: LlmExtractionPayload, text: str, rep: QualityReport) -> None:
    for i, e in enumerate(payload.entities):
        if not e.evidenceText or norm(e.evidenceText) not in norm(text):
            rep.add("BLOCKER", "W1_EVIDENCE_NOT_IN_TEXT",
                    f"实体 '{e.canonicalName}' 的 evidenceText 未在原文命中",
                    entity_idx=i, actual=e.evidenceText,
                    expected=_snippet(text, e.evidenceText or e.canonicalName),
                    target={"kind": "entity", "index": i, "field": "evidenceText"},
                    suggestion={"action": "review_evidence"})
            continue
        span = _find_span(text, e.evidenceText)
        if span:
            rep.derived.setdefault("entitySpans", {})[str(i)] = span
            rep.add("INFO", "W1_EVIDENCE_SPAN_DERIVED",
                    f"实体 '{e.canonicalName}' 证据坐标已派生",
                    entity_idx=i, detail={"span": span}, auto_applicable=True)

    for i, a in enumerate(payload.timeAnchors):
        if not a.evidenceText or norm(a.evidenceText) not in norm(text):
            rep.add("BLOCKER", "W1_EVIDENCE_NOT_IN_TEXT",
                    f"时间锚点 '{a.evidenceText}' 未在原文命中",
                    anchor_idx=i, actual=a.evidenceText,
                    target={"kind": "anchor", "index": i, "field": "evidenceText"},
                    suggestion={"action": "review_evidence"})
            continue
        span = _find_span(text, a.evidenceText)
        if span:
            rep.derived.setdefault("anchorSpans", {})[str(i)] = span

    for i, r in enumerate(payload.relations):
        if not r.evidenceText:
            rep.add("BLOCKER", "W1_EVIDENCE_EMPTY",
                    f"关系 ({r.subject},{r.predicate},{r.object}) 无 evidenceText",
                    relation_idx=i, legacy_code="W1_RELATION_NO_EVIDENCE",
                    target={"kind": "relation", "index": i, "field": "evidenceText"},
                    suggestion={"action": "review_evidence"})
            continue
        if norm(r.evidenceText) not in norm(text):
            rep.add("BLOCKER", "W1_EVIDENCE_NOT_IN_TEXT",
                    f"关系 ({r.subject},{r.predicate},{r.object}) 的 evidenceText 未在原文命中",
                    relation_idx=i, actual=r.evidenceText,
                    expected=_snippet(text, r.evidenceText),
                    target={"kind": "relation", "index": i, "field": "evidenceText"},
                    suggestion={"action": "review_evidence"})
            continue
        span = _find_span(text, r.evidenceText)
        if span:
            rep.derived.setdefault("relationSpans", {})[str(i)] = span
            rep.add("INFO", "W1_EVIDENCE_SPAN_DERIVED",
                    f"关系 ({r.subject},{r.predicate},{r.object}) 证据坐标已派生",
                    relation_idx=i, detail={"span": span}, auto_applicable=True)


# ============================================================================
# W2 时态：反序只报告，不交换
# ============================================================================
def _iso_cmp(a: Optional[str], b: Optional[str]) -> Optional[int]:
    if not a or not b:
        return None
    try:
        ax, bx = a.strip(), b.strip()
        return -1 if ax < bx else (1 if ax > bx else 0)
    except Exception:
        return None


def audit_temporal(payload: LlmExtractionPayload, rep: QualityReport) -> None:
    for i, r in enumerate(payload.relations):
        cmp_v = _iso_cmp(r.vt_from, r.vt_to)
        if cmp_v is not None and cmp_v > 0:
            rep.add("ERROR", "W2_VT_INVERTED",
                    f"关系 ({r.subject},{r.predicate},{r.object}) vt_from={r.vt_from} > vt_to={r.vt_to}",
                    relation_idx=i, legacy_code="W2_RELATION_VT_INVERTED",
                    target={"kind": "relation", "index": i, "field": "vt_from/vt_to"},
                    actual={"vt_from": r.vt_from, "vt_to": r.vt_to},
                    suggestion={"action": "swap", "value": {"vt_from": r.vt_to, "vt_to": r.vt_from}})


# ============================================================================
# W3 实体同指：完全重复 / 值类近邻 / 名称近邻（全部只报告）
# ============================================================================
def audit_entity_alias(payload: LlmExtractionPayload, rep: QualityReport) -> None:
    seen: Dict[Tuple[str, str], int] = {}
    for i, e in enumerate(payload.entities):
        key = (e.canonicalName.strip(), e.type.strip())
        if key in seen:
            first = seen[key]
            rep.add("INFO", "W3_EXACT_DUP",
                    f"实体重复: '{e.canonicalName}' <{e.type}>（与第 {first} 条相同）",
                    entity_idx=i,
                    target={"kind": "entity", "index": i, "field": "canonicalName"},
                    detail={"same_as_index": first},
                    suggestion={"action": "same_as", "index": first})
        else:
            seen[key] = i

    n = len(payload.entities)
    for i in range(n):
        for j in range(i + 1, n):
            a, b = payload.entities[i], payload.entities[j]
            if a.type != b.type:
                continue
            sim = name_sim(a.canonicalName, b.canonicalName)
            if sim < NEAR_DUP_SIM:
                continue
            ka = value_key(a.canonicalName, a.type)
            kb = value_key(b.canonicalName, b.type)
            if ka or kb:
                if ka == kb:
                    continue  # 值完全相同，无需任何动作（写入层 MERGE 天然幂等）
                rep.add("WARN", "W3_VALUE_NEAR_DUP",
                        f"值类实体相似但不等：'{a.canonicalName}' vs '{b.canonicalName}'（sim={sim:.2f}）；"
                        "仅作提醒，切勿合并（真实值错位由 W4/W10 判定）",
                        entity_idx=j, legacy_code="W3_ENTITY_NEAR_DUP",
                        target={"kind": "entity", "index": j, "field": "canonicalName"},
                        actual=b.canonicalName, expected=a.canonicalName,
                        detail={"sim": round(sim, 4), "key_a": ka, "key_b": kb,
                                "evidenceSupportsA": norm(a.canonicalName) in norm(a.evidenceText),
                                "evidenceSupportsB": norm(b.canonicalName) in norm(b.evidenceText)},
                        suggestion={"action": "keep_both"})
            else:
                rep.add("WARN", "W3_NAME_NEAR_DUP",
                        f"名称近似：'{a.canonicalName}' vs '{b.canonicalName}'（sim={sim:.2f}），仅作别名候选",
                        entity_idx=j, legacy_code="W3_ENTITY_NEAR_DUP",
                        target={"kind": "entity", "index": j, "field": "canonicalName"},
                        detail={"sim": round(sim, 4), "candidate": a.canonicalName},
                        suggestion={"action": "alias_candidate", "score": round(sim, 4)})


# ============================================================================
# W4 值与证据一致（当前完全缺失的关键规则）
# ============================================================================
def _relation_value_supported(r: ExtractedRelation) -> Tuple[bool, Optional[Any], str]:
    """返回 (是否被证据支持, 证据中的应有值, 值类型)。"""
    ev = r.evidenceText or ""
    if not ev:
        return True, None, "no_evidence"
    if is_date_like(r.object) or r.predicate in DATE_PREDICATES:
        d = to_date(r.object) if is_date_like(r.object) else to_date(r.vt_from or "")
        if not d:
            return True, None, "no_value"
        dates = evidence_dates(ev)
        if not dates:
            return True, None, "no_value_in_evidence"   # 证据里没有日期 → 无法核对，不误报
        has_day = bool(_CN_DATE_RE.search(r.object or "")) or bool(_CN_DATE_RE.search(r.vt_from or ""))
        if has_day:
            ok = d in dates
        else:
            ok = d[:7] in [x[:7] for x in dates]
        if ok:
            return True, None, "date"
        return False, dates or None, "date"
    if is_amount_like(r.object) or r.predicate in MONEY_PREDICATES:
        v = to_amount(r.object)
        if v is None:
            return True, None, "no_value"
        amounts = evidence_amounts(ev)
        if not amounts:
            return True, None, "no_value_in_evidence"
        if any(abs(v - x) < 0.01 for x in amounts):
            return True, None, "amount"
        return False, amounts, "amount"
    if is_value_like(r.object, r.objectType):
        return (norm(r.object) in norm(ev)), None, "literal"
    return True, None, "not_value"


def audit_value_consistency(payload: LlmExtractionPayload, rep: QualityReport,
                             anchors: Optional[List[TimeAnchor]] = None) -> None:
    anchor_dates = [a.normISO[:10] for a in (anchors or [])
                    if a.normISO and re.match(r"\d{4}-\d{2}-\d{2}", a.normISO)]
    for i, r in enumerate(payload.relations):
        ok, expected, kind = _relation_value_supported(r)
        if ok:
            continue
        if kind == "date" and r.predicate in DATE_PREDICATES:
            rep.add("WARN", "W4_DATE_NOT_SUPPORTED",
                    f"({r.subject},{r.predicate},{r.object}) 的日期不在证据/锚点集合",
                    relation_idx=i, actual=r.object, expected=expected,
                    target={"kind": "relation", "index": i, "field": "object"},
                    evidence={"evidenceText": _snippet((r.evidenceText or ""), r.object)},
                    detail={"anchorDates": anchor_dates[:10]},
                    suggestion={"action": "review"})
        else:
            rep.add("ERROR", "W4_VALUE_EVIDENCE_MISMATCH",
                    f"({r.subject},{r.predicate},{r.object}) 的值未被证据句支持",
                    relation_idx=i, actual=r.object, expected=expected,
                    target={"kind": "relation", "index": i, "field": "object"},
                    evidence={"evidenceText": _snippet((r.evidenceText or ""), r.object)},
                    suggestion={"action": "review"})


# ============================================================================
# W10 改写金丝雀：值不在证据、且无可审计的改写来源 → 判定为上游改写
# ============================================================================
def audit_upstream_mutation(payload: LlmExtractionPayload, rep: QualityReport) -> None:
    for i, r in enumerate(payload.relations):
        ok, expected, kind = _relation_value_supported(r)
        if ok or not expected:
            continue
        # 证据里出现了同类值，但不是当前值 → 高度疑似"值被替换"
        audit = getattr(r, "rewriteAudit", None)
        if audit:
            continue
        rep.add("BLOCKER", "W10_ANSWER_MUTATED_UPSTREAM",
                f"({r.subject},{r.predicate},{r.object}) 的值既不在证据中、也无改写审计，判定为上游改写",
                relation_idx=i, actual=r.object, expected=expected,
                target={"kind": "relation", "index": i, "field": "object"},
                evidence={"evidenceText": _snippet((r.evidenceText or ""), r.object)},
                detail={"valueKind": kind},
                suggestion={"action": "restore_expected", "value": expected})


# ============================================================================
# W5 关系引用：未命中实体表 / 仅模糊命中（由解析层写入 resolution 元数据）
# ============================================================================
def audit_reference(payload: LlmExtractionPayload, rep: QualityReport) -> None:
    for i, r in enumerate(payload.relations):
        for field_name, res in (("subject", getattr(r, "subjectResolution", None)),
                                ("object", getattr(r, "objectResolution", None))):
            if not isinstance(res, dict):
                continue
            method = res.get("method")
            if method == "fuzzy_rejected":
                rep.add("WARN", "W5_FUZZY_REF_MATCH",
                        f"关系引用 '{res.get('source')}' 与实体表 '{res.get('candidate')}' "
                        f"仅模糊命中（{res.get('match')}，score={res.get('score')}），未采用",
                        relation_idx=i,
                        target={"kind": "relation", "index": i, "field": field_name},
                        detail=res)
            elif method == "unresolved":
                rep.add("INFO", "W5_REF_NOT_IN_TABLE",
                        f"关系引用 '{res.get('source')}' 不在实体表，将落占位节点",
                        relation_idx=i,
                        target={"kind": "relation", "index": i, "field": field_name},
                        detail=res)
        if r.subject == r.object:
            rep.add("ERROR", "W8_SELF_LOOP",
                    f"自环关系：{r.subject} -[{r.predicate}]-> {r.object}",
                    relation_idx=i,
                    target={"kind": "relation", "index": i, "field": "subject/object"},
                    suggestion={"action": "review"})


# ============================================================================
# W6 低置信（只打标记）
# ============================================================================
def audit_low_confidence(payload: LlmExtractionPayload, rep: QualityReport) -> None:
    for i, r in enumerate(payload.relations):
        if r.confidence < CONF_RELATION_KEEP:
            rep.add("INFO", "W6_LOW_CONFIDENCE",
                    f"关系 ({r.subject},{r.predicate},{r.object}) conf={r.confidence:.2f} < "
                    f"{CONF_RELATION_KEEP}，标记 lowConfidence",
                    relation_idx=i, legacy_code="W5_RELATION_CONF_LOW",
                    target={"kind": "relation", "index": i, "field": "confidence"})
    for i, c in enumerate(payload.causalEdges):
        if c.confidence < CONF_CAUSAL_KEEP:
            rep.add("INFO", "W6_LOW_CONFIDENCE",
                    f"因果 ({c.causeEvent}->{c.effectEvent}) conf={c.confidence:.2f} < "
                    f"{CONF_CAUSAL_KEEP}，标记 lowConfidence",
                    causal_idx=i, legacy_code="W5_CAUSAL_CONF_LOW",
                    target={"kind": "causal", "index": i, "field": "confidence"})


# ============================================================================
# W7 / W9 / W11
# ============================================================================
def audit_types(payload: LlmExtractionPayload, rep: QualityReport,
                ontology_types: Optional[List[str]] = None) -> None:
    if not ontology_types:
        return
    allowed = set(ontology_types)
    for i, e in enumerate(payload.entities):
        if e.type not in allowed:
            rep.add("WARN", "W7_TYPE_OUT_OF_ONTOLOGY",
                    f"实体 '{e.canonicalName}' 类型 '{e.type}' 不在本体闭集内",
                    entity_idx=i, actual=e.type,
                    target={"kind": "entity", "index": i, "field": "type"},
                    detail={"ontologyTypes": sorted(allowed)})


def audit_event_name_merge(payload: LlmExtractionPayload, rep: QualityReport) -> None:
    events = [(i, e) for i, e in enumerate(payload.entities) if e.type == "事件"]
    for x in range(len(events)):
        for y in range(x + 1, len(events)):
            i, a = events[x]
            j, b = events[y]
            if a.canonicalName == b.canonicalName:
                continue
            sim = name_sim(a.canonicalName, b.canonicalName)
            if sim >= EVENT_MERGE_SIM:
                rep.add("WARN", "W9_EVENT_NAME_MERGED_SUSPECT",
                        f"事件名高度相似（sim={sim:.2f}），请确认论元是否被合并："
                        f"'{a.canonicalName}' vs '{b.canonicalName}'",
                        entity_idx=j,
                        target={"kind": "entity", "index": j, "field": "canonicalName"},
                        detail={"sim": round(sim, 4), "eventA": a.canonicalName,
                                "eventB": b.canonicalName},
                        suggestion={"action": "review"})


def audit_duplicate_triples(payload: LlmExtractionPayload, rep: QualityReport) -> None:
    seen: Dict[Tuple[str, str, str], int] = {}
    for i, r in enumerate(payload.relations):
        key = (r.subject, r.predicate, r.object)
        if key in seen:
            rep.add("INFO", "W11_DUPLICATE_TRIPLE",
                    f"重复三元组 {r.subject}-[{r.predicate}]->{r.object}（首次出现在第 {seen[key]} 条）",
                    relation_idx=i,
                    target={"kind": "relation", "index": i},
                    detail={"first_index": seen[key]},
                    suggestion={"action": "dedup_view"})
        else:
            seen[key] = i


# ============================================================================
# 主入口：只读审计（返回同一 payload，不做任何修改）
# ============================================================================
def run_quality_pipeline(
    payload: LlmExtractionPayload,
    text: str,
    anchors: Optional[List[TimeAnchor]] = None,
    ontology_types: Optional[List[str]] = None,
) -> Tuple[LlmExtractionPayload, QualityReport]:
    """执行只读审计。

    保证：返回的 payload 与传入对象**内容完全一致**（契约测试强制）。
    所有发现都以 QualityReport.issues 形式返回，不自动修改任何字段。
    """
    rep = QualityReport()
    rep.derived["ruleVersion"] = RULE_VERSION

    audit_evidence(payload, text, rep)
    audit_temporal(payload, rep)
    audit_entity_alias(payload, rep)
    audit_value_consistency(payload, rep, anchors or payload.timeAnchors)
    audit_upstream_mutation(payload, rep)
    audit_reference(payload, rep)
    audit_low_confidence(payload, rep)
    audit_types(payload, rep, ontology_types)
    audit_event_name_merge(payload, rep)
    audit_duplicate_triples(payload, rep)

    rep.stats["entities_final"] = len(payload.entities)
    rep.stats["timeAnchors_final"] = len(payload.timeAnchors)
    rep.stats["relations_final"] = len(payload.relations)
    rep.stats["causalEdges_final"] = len(payload.causalEdges)
    return payload, rep


# 兼容旧导入名（行为已改为只读）
validate_w1_spans = audit_evidence
validate_w2_temporal = audit_temporal
validate_w3_entity_dedup = audit_entity_alias
validate_w5_low_confidence = audit_low_confidence

__all__ = [
    "run_quality_pipeline",
    "QualityReport",
    "QualityIssue",
    "RULE_VERSION",
    "audit_evidence",
    "audit_temporal",
    "audit_entity_alias",
    "audit_value_consistency",
    "audit_upstream_mutation",
    "audit_reference",
    "audit_low_confidence",
    "audit_types",
    "audit_event_name_merge",
    "audit_duplicate_triples",
]
