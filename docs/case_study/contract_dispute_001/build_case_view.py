#!/usr/bin/env python3
"""合同纠纷 001 · 案例研究数据构建器。

输入：
  raw/*.json                          真实 LLM 抽取结果（POST /api/extract 原始响应）
  ../../../test_cases/contract_dispute_001/*.txt   同一批卷宗的原文

输出（全部落在本目录）：
  case_graph.json     跨文档合并图谱（实体归一 + 关系 + 证据 + 时态）
  business_view.json  业务视图（当事人、金额、货物、关键事实）
  timeline.csv        事件时间线（含日期错误标记）
  conflicts.json      文书间矛盾（付款时间 / 质量 / 担保 / 违约金起算日）
  metrics.json         可验证指标（证据可回溯率、类型漂移、谓词分布、日期错误率、金额准确率、关键事实覆盖率…）

设计原则：
  · 不补边、不改因果：本脚本只做**统计与归并展示**，不回写、不修改抽取结果。
  · 每个结论都可指回文档名与原文证据；无法回溯的事实一律不写。
"""
from __future__ import annotations

import csv
import json
import os
import re
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
RAW_DIR = os.path.join(HERE, "raw")
TEXT_DIR = os.path.abspath(os.path.join(HERE, "..", "..", "..", "test_cases", "contract_dispute_001"))

DOC_TITLES = {
    "00_案件说明": ("起诉状摘要", "诉讼请求与事实理由"),
    "01_买卖合同": ("买卖合同", "合同条款、金额、违约责任"),
    "02_付款凭证": ("银行回单", "首付款 35 万的到账凭证"),
    "03_交货确认单": ("交货确认单", "四类货物数量/单价/金额、验收结论"),
    "04_催款函": ("催款函", "付款期限、违约金起算日"),
    "05_微信聊天记录": ("聊天记录", "质量异议、付款争议、担保意向"),
    "06_对账单": ("对账单", "欠款本金、违约金、合计金额"),
}

DATE_PREDICATES = {"发生于", "到账于", "截止日期", "截至", "交货日期为"}
MONEY_PREDICATES = {"金额为", "单价为"}

# ----------------------------------------------------------------------------
# 归一化 / 解析工具
# ----------------------------------------------------------------------------
_PUNCT_MAP = {
    "“": '"', "”": '"', "‘": "'", "’": "'",
    "（": "(", "）": ")", "，": ",", "：": ":", "；": ";", "、": ",",
}


def norm(s: str) -> str:
    """去掉空白并统一标点，用于证据回原文比对（不做模糊匹配）。"""
    s = s or ""
    s = re.sub(r"\s+", "", s)
    for a, b in _PUNCT_MAP.items():
        s = s.replace(a, b)
    return s


def strip_book(s: str) -> str:
    return norm(s).replace("《", "").replace("》", "").replace("'", "").replace('"', "")


def iso_text(s: str) -> str:
    """把 '2023 年 6 月 16 日' 统一成 '2023-06-16'，再做 norm，供事实核对使用。"""
    s = re.sub(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日",
               lambda m: "%04d-%02d-%02d" % tuple(int(x) for x in m.groups()), s or "")
    return norm(s)


def to_date(s: str):
    """从任意文本抽出第一个日期，返回 YYYY-MM-DD；抽不到返回 None。"""
    if not s:
        return None
    m = re.search(r"(\d{4})\s*[-年]\s*(\d{1,2})\s*[-月]\s*(\d{1,2})\s*日?", s)
    if not m:
        return None
    y, mo, d = (int(x) for x in m.groups())
    return "%04d-%02d-%02d" % (y, mo, d)


def to_money(s: str) -> float | None:
    """把 '¥1,200,000.00元' / '人民币850,000元' / '尾款85万元' 解析成数值。"""
    if not s:
        return None
    t = s.replace(",", "").replace("，", "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*万\s*元?", t)
    if m:
        return float(m.group(1)) * 10000
    m = re.search(r"(\d+(?:\.\d+)?)", t)
    if m:
        return float(m.group(1))
    return None


def snippet(text: str, keywords: list[str], width: int = 70) -> str:
    """在证据原文中截取包含关键词的片段，用于报告引用。"""
    flat = re.sub(r"\s+", " ", text or "")
    for kw in keywords:
        i = flat.find(kw)
        if i >= 0:
            a = max(0, i - width)
            b = min(len(flat), i + len(kw) + width)
            return ("…" if a > 0 else "") + flat[a:b] + ("…" if b < len(flat) else "")
    return flat[: width * 2] + ("…" if len(flat) > width * 2 else "")


def doc_text(stem: str) -> str:
    path = os.path.join(TEXT_DIR, stem + ".txt")
    with open(path, encoding="utf-8") as f:
        return f.read()


def load_docs() -> dict[str, dict]:
    docs = {}
    for name in sorted(os.listdir(RAW_DIR)):
        if not name.endswith(".json"):
            continue
        stem = name[:-5]
        with open(os.path.join(RAW_DIR, name), encoding="utf-8") as f:
            raw = json.load(f)
        raw.setdefault("entities", [])
        raw.setdefault("relations", [])
        raw.setdefault("timeAnchors", [])
        docs[stem] = {"raw": raw, "text": doc_text(stem), "normText": norm(doc_text(stem))}
    return docs


# ----------------------------------------------------------------------------
# 实体归一字典（人工制定的同指词典；只做展示层归并，不回写图谱）
#   每条：别名 → 规范名, 类型, 是否属于"确定性归并"
# ----------------------------------------------------------------------------
CANON_RULES: list[tuple[list[str], str, str, bool]] = [
    (["北京华盛科技有限公司", "华盛公司", "华盛"], "北京华盛科技有限公司", "当事人", True),
    (["上海远景贸易有限公司", "远景公司", "远景"], "上海远景贸易有限公司", "当事人", True),
    (["深圳鼎盛担保有限公司", "鼎盛公司", "鼎盛"], "深圳鼎盛担保有限公司", "当事人", True),
    (["电子产品买卖合同", "华盛公司与远景公司之间的货物买卖合同"], "电子产品买卖合同", "合同", True),
    (["HS-2023-0310合同"], "HS-2023-0310 合同", "合同", True),
    (["HS-2023-0310交货确认单", "交货确认单"], "交货确认单", "合同", True),
    (["电子元器件", "电子产品"], "电子元器件（通用品类）", "货物", True),
    (["集成电路芯片（IC-X200）", "集成电路芯片"], "集成电路芯片（IC-X200）", "货物", True),
    (["电容器（CAP-100uF）", "电容器"], "电容器（CAP-100uF）", "货物", True),
    (["电阻器（RES-10K）", "电阻器"], "电阻器（RES-10K）", "货物", True),
    (["连接器（CON-TYPEC）", "连接器"], "连接器（CON-TYPEC）", "货物", True),
    (["王强", "王主管"], "王强（远景仓库主管）", "人物", False),  # 05 的"王主管"按上下文指王强
]

# 金额归并（仅用于业务视图汇总）
MONEY_LABELS = {
    1200000.0: "合同总价 1,200,000 元",
    350000.0: "首付款 350,000 元",
    850000.0: "欠款本金 850,000 元",
    19975.0: "违约金 19,975 元（截至 2023-07-01）",
    869975.0: "欠款合计 869,975 元",
}


def build_alias_index() -> dict[str, tuple[str, str, bool]]:
    idx = {}
    for aliases, canon, ctype, certain in CANON_RULES:
        for a in aliases:
            idx[strip_book(a)] = (canon, ctype, certain)
    return idx


def canon_of(name: str, alias_idx: dict) -> tuple[str, str, bool]:
    key = strip_book(name)
    if key in alias_idx:
        return alias_idx[key]
    return name, "", True


# ----------------------------------------------------------------------------
# 主构建
# ----------------------------------------------------------------------------
def main() -> None:
    docs = load_docs()
    alias_idx = build_alias_index()

    # ---------------- W3 近邻消歧审计（从原始响应的 qualityReport 还原改写行为） ----------------
    # 背景：validate_w3_entity_dedup 用字符集 Jaccard/SequenceMatcher，对"2023年5月16日"这类
    # 只差数字的字符串相似度极高，会把不同日期/金额当成同一实体，并改写关系引用。
    W3_RE = re.compile(r"关系中 '(.+?)'→'(.+?)'")

    def is_date_like(s: str) -> bool:
        return bool(re.search(r"\d{4}\s*[年-]\s*\d{1,2}\s*[月-]", s or ""))

    def is_amount_like(s: str) -> bool:
        s = s or ""
        if is_date_like(s):
            return False
        return bool(re.search(r"\d[\d,\.]*\s*[万元]", s))

    def digits_signature(s: str) -> str:
        return re.sub(r"\d+", "#", s or "")

    w3_map: dict[str, dict[str, str]] = {}
    w3_merges = []
    for stem, d in docs.items():
        w3_map[stem] = {}
        for issue in d["raw"].get("qualityReport", []):
            if issue.get("code") != "W3_ENTITY_NEAR_DUP":
                continue
            m = W3_RE.search(issue.get("message", ""))
            if not m:
                continue
            loser, winner = m.group(1).strip(), m.group(2).strip()
            w3_map[stem][loser] = winner
            kind = "name"
            if is_date_like(loser) and is_date_like(winner):
                kind = "date"
            elif is_amount_like(loser) and is_amount_like(winner):
                kind = "amount"
            elif re.search(r"\d", loser + winner) and digits_signature(loser) != digits_signature(winner):
                kind = "value"  # 含数字但差异不止于数字本身（如条款编号）
            elif digits_signature(loser) == digits_signature(winner):
                kind = "name"   # 纯名称/事件名合并，字面值未变
            sim = None
            sim_m = re.search(r"sim=([0-9.]+)", issue.get("message", ""))
            if sim_m:
                sim = float(sim_m.group(1))
            w3_merges.append({"docId": stem, "loser": loser, "winner": winner,
                              "kind": kind, "sim": sim})

    # 别名映射是否非传递：loser→winner 而 winner 本身又是另一个 loser
    non_transitive = []
    for stem, m in w3_map.items():
        for loser, winner in m.items():
            if winner in m:
                chain = [loser, winner]
                nxt = m.get(winner)
                while nxt and nxt not in chain and len(chain) < 5:
                    chain.append(nxt)
                    nxt = m.get(nxt)
                non_transitive.append({"docId": stem, "chain": chain})

    # ---------------- 关系引用解析审计（_parse_relations 的名称混淆匹配） ----------------
    # 阶段2 在把 LLM 写出的 subject/object 对齐到实体表时，会依次尝试
    # 精确 → 别名 → 名称包含 → Jaccard≥0.80 → 占位节点，后两级同样会改写原文字面值。
    REF_RE = re.compile(r"关系引用 '(.+?)' .+? 匹配到 canonical='(.+?)'")
    ref_map: dict[str, dict[str, str]] = {}
    ref_rewrites = []
    for stem, d in docs.items():
        ref_map[stem] = {}
        for issue in d["raw"].get("qualityReport", []):
            if issue.get("code") not in ("REL_NAME_JACCARD_MATCHED", "REL_NAME_SUBSTRING_MATCHED"):
                continue
            m = REF_RE.search(issue.get("message", ""))
            if not m:
                continue
            src, dst = m.group(1).strip(), m.group(2).strip()
            ref_map[stem][src] = dst
            ref_rewrites.append({"docId": stem, "code": issue["code"], "from": src, "to": dst,
                                 "kind": "date" if (is_date_like(src) and is_date_like(dst)) else
                                         "amount" if (is_amount_like(src) and is_amount_like(dst)) else "name"})

    def rewrite_steps(stem: str, name: str, target_date=None) -> tuple[list[dict], bool]:
        """按真实执行顺序复现改写链：先关系引用混淆匹配，再 W3 近邻合并。

        返回 (步骤列表, 是否到达 target_date)。W3 的别名表是后写覆盖的 dict，
        同一 loser 出现多个 winner 时只能保留最后一个——这本身也是缺陷（见优化方案 P0-2）。
        """
        cur, steps, hit = name, [], False
        for _ in range(6):
            if target_date and to_date(cur) == target_date:
                hit = True
                break
            nxt = ref_map.get(stem, {}).get(cur) or w3_map.get(stem, {}).get(cur)
            if not nxt or nxt == cur:
                break
            by = "ref" if ref_map.get(stem, {}).get(cur) else "w3"
            steps.append({"from": cur, "to": nxt, "by": by})
            cur = nxt
        if target_date and to_date(cur) == target_date:
            hit = True
        return steps, hit

    def rewrite_origin(stem: str, expected_date, target_date):
        """找出能把'原文应有日期'改写成'实际链接日期'的完整改写链。"""
        for source in (ref_map, w3_map):
            for loser in source.get(stem, {}):
                if to_date(loser) != expected_date:
                    continue
                steps, hit = rewrite_steps(stem, loser, target_date)
                if hit and steps:
                    return {"origin": loser, "final": steps[-1]["to"], "steps": steps,
                            "causedBy": sorted({s["by"] for s in steps})}
        return None


    # ---------------- 实体：证据校验 + 归一 ----------------
    nodes: dict[str, dict] = {}
    doc_stats = []
    entity_ok = entity_total = 0
    relation_ok = relation_total = 0
    evidence_failures = []

    for stem, d in docs.items():
        raw = d["raw"]
        doc_stats.append({
            "docId": stem,
            "title": DOC_TITLES[stem][0],
            "chars": len(d["text"]),
            "entities": len(raw["entities"]),
            "relations": len(raw["relations"]),
            "timeAnchors": len(raw["timeAnchors"]),
            "tokens": raw.get("tokenConsumed", 0),
            "durationMs": raw.get("duration", 0),
        })

        for e in raw["entities"]:
            name = e.get("name", "")
            ev = e.get("evidenceText", "")
            entity_total += 1
            traceable = bool(ev) and norm(ev) in d["normText"]
            if traceable:
                entity_ok += 1
            else:
                evidence_failures.append({"kind": "entity", "docId": stem, "name": name,
                                          "evidenceText": ev[:120]})

            canon, ctype, certain = canon_of(name, alias_idx)
            final_type = ctype or e.get("type", "未分类")
            nid = f"E:{canon}"
            node = nodes.get(nid)
            if node is None:
                node = {
                    "id": nid, "canonicalName": canon, "type": final_type,
                    "surfaceForms": [], "docs": [], "evidenceTexts": [],
                    "certainMerge": certain,
                }
                nodes[nid] = node
            if name not in node["surfaceForms"]:
                node["surfaceForms"].append(name)
            if stem not in node["docs"]:
                node["docs"].append(stem)
            if ev and ev not in node["evidenceTexts"]:
                node["evidenceTexts"].append(ev)

        # ---------------- 关系：证据校验 + 归一时态 ----------------
        for r in raw["relations"]:
            ev = r.get("evidenceText", "")
            relation_total += 1
            traceable = bool(ev) and norm(ev) in d["normText"]
            if traceable:
                relation_ok += 1
            else:
                evidence_failures.append({"kind": "relation", "docId": stem,
                                          "head": r.get("head"), "relation": r.get("relation"),
                                          "tail": r.get("tail"), "evidenceText": (ev or "")[:120]})

    # date mislink audit：两类金标准
    #   ① 证据原文中写到的日期（如"交易日期：2023-05-20"）
    #   ② 聊天记录的【时间戳】头（聊天场景下事件发生日 = 该条消息的日期）
    chat_blocks = {}
    for stem, d in docs.items():
        parts = re.split(r"【(\d{4}-\d{2}-\d{2})[^】]*】", d["text"])
        blocks = [(parts[i], parts[i + 1]) for i in range(1, len(parts) - 1, 2)]
        if blocks:
            chat_blocks[stem] = [(date, norm(body)) for date, body in blocks]

    def evidence_chat_date(stem: str, evidence: str):
        blocks = chat_blocks.get(stem)
        if not blocks or not evidence:
            return None, "no_chat_timestamp"
        ne = norm(evidence)
        if not ne:
            return None, "no_chat_timestamp"
        for date, body in blocks:
            if ne in body or ne[:40] in body:
                return date, "chat_timestamp"
        return None, "no_chat_timestamp"

    def month_day(s: str):
        m = re.search(r"(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]", s or "")
        return (int(m.group(1)), int(m.group(2))) if m else None

    def w3_date_hit(stem: str, target_date, evidence: str, ev_dates: set):
        """链接日期是否是 W3 近邻合并的 winner，且 loser 的原值出现在证据里。"""
        for loser, winner in w3_map.get(stem, {}).items():
            if to_date(winner) != target_date:
                continue
            loser_date = to_date(loser)
            md = month_day(loser)
            if (loser_date and loser_date in ev_dates) or (
                md and re.search(rf"{md[0]}\s*月\s*{md[1]}\s*[日号]", evidence or "")
            ):
                return {"loser": loser, "winner": winner}
        return None

    date_links = []
    for stem, d in docs.items():
        for r in d["raw"]["relations"]:
            if r.get("relation") not in DATE_PREDICATES:
                continue
            target_date = to_date(r.get("tail", ""))
            ev_dates = set()
            for m in re.finditer(r"(\d{4})\s*[-年]\s*(\d{1,2})\s*[-月]\s*(\d{1,2})\s*日?", r.get("evidenceText", "")):
                y, mo, dd = (int(x) for x in m.groups())
                ev_dates.add("%04d-%02d-%02d" % (y, mo, dd))
            chat_date, source = evidence_chat_date(stem, r.get("evidenceText", ""))
            expected = None
            reason = ""
            kind = ""
            if target_date and ev_dates and target_date not in ev_dates:
                expected = sorted(ev_dates)[0]
                reason = "证据原文日期与链接日期不一致"
                kind = "evidence_text"
            elif chat_date and target_date and target_date != chat_date:
                expected = chat_date
                reason = "聊天记录时间戳与链接日期不一致"
                kind = "chat_timestamp"
            w3_hit = w3_date_hit(stem, target_date, r.get("evidenceText", ""), ev_dates) if expected else None
            chain = rewrite_origin(stem, expected, target_date) if expected else None
            date_links.append({
                "docId": stem,
                "event": r.get("head"),
                "predicate": r.get("relation"),
                "target": r.get("tail"),
                "targetDate": target_date,
                "evidenceDates": sorted(ev_dates),
                "chatDate": chat_date,
                "chatDateSource": source,
                "vtFrom": r.get("vt_from"),
                "expectedDate": expected,
                "expectedKind": kind,
                "mislinked": expected is not None,
                "reason": reason,
                "w3Attribution": w3_hit,
                "rewriteChain": chain,
            })
    mislinks = [x for x in date_links if x["mislinked"]]
    w3_mislinks = [x for x in mislinks if x["w3Attribution"]]
    chain_mislinks = [x for x in mislinks if x["rewriteChain"]]
    ref_mislinks = [x for x in chain_mislinks if "ref" in x["rewriteChain"]["causedBy"]]
    model_mislinks = [x for x in mislinks if not x["w3Attribution"] and not x["rewriteChain"]]

    # ---------------- 金额/货物核对（03 交货确认单，原文表格为金标准） ----------------
    gt_rows = []
    for line in doc_text("03_交货确认单").splitlines():
        m = re.match(r"^(\d+)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(\S+)\s*\|\s*(\d+)\s*\|\s*([\d.]+)\s*\|\s*([\d,]+)\s*$", line)
        if m:
            gt_rows.append({
                "no": int(m.group(1)), "name": m.group(2), "spec": m.group(3),
                "unit": m.group(4), "qty": int(m.group(5)),
                "unitPrice": float(m.group(6)),
                "amount": float(m.group(7).replace(",", "")),
            })

    extracted_attrs = []
    for r in docs["03_交货确认单"]["raw"]["relations"]:
        pred = r.get("relation")
        if pred in MONEY_PREDICATES or pred == "数量为":
            extracted_attrs.append({
                "subject": r.get("head"), "predicate": pred, "object": r.get("tail"),
                "value": to_money(r.get("tail", "")),
            })

    goods_check = []
    attr_total = attr_correct = 0
    for row in gt_rows:
        # 用规范名精确匹配（subject 形如 集成电路芯片（IC-X200））
        match = [a for a in extracted_attrs if strip_book(a["subject"]) == strip_book(row["name"] + "（" + row["spec"] + "）")]
        qty = next((a for a in match if a["predicate"] == "数量为"), None)
        price = next((a for a in match if a["predicate"] == "单价为"), None)
        amt = next((a for a in match if a["predicate"] == "金额为"), None)
        checks = [
            ("数量", row["qty"], qty["value"] if qty else None, qty),
            ("单价", row["unitPrice"], price["value"] if price else None, price),
            ("金额", row["amount"], amt["value"] if amt else None, amt),
        ]
        items = []
        for label, expected, actual, node in checks:
            attr_total += 1
            ok = actual is not None and abs(float(actual) - float(expected)) < 0.01
            if ok:
                attr_correct += 1
            w3_hit = None
            if not ok:
                for loser, winner in w3_map.get("03_交货确认单", {}).items():
                    lv, wv = to_money(loser), to_money(winner)
                    if lv is not None and wv is not None and abs(lv - expected) < 0.01 and abs(wv - (actual or 0)) < 0.01:
                        w3_hit = {"loser": loser, "winner": winner}
                        break
            items.append({
                "attribute": label, "expected": expected, "extracted": actual,
                "ok": ok, "w3Attribution": w3_hit,
                "relation": f"{node['subject']} --{node['predicate']}--> {node['object']}" if node else None,
            })
        goods_check.append({
            "name": row["name"], "spec": row["spec"], "unit": row["unit"],
            "qty": row["qty"], "unitPrice": row["unitPrice"], "amount": row["amount"],
            "attributes": items,
        })

    # ---------------- 图谱关系归并 ----------------
    edges = []
    for stem, d in docs.items():
        for i, r in enumerate(d["raw"]["relations"]):
            head = r.get("head", "")
            tail = r.get("tail", "")
            ch, _ht, _hc = canon_of(head, alias_idx)
            ct, _tt, _tc = canon_of(tail, alias_idx)
            edges.append({
                "id": f"R:{stem}:{i}",
                "docId": stem,
                "head": head,
                "predicate": r.get("relation"),
                "tail": tail,
                "canonicalHead": ch,
                "canonicalTail": ct,
                "headType": r.get("subjectType"),
                "tailType": r.get("objectType"),
                "vtFrom": r.get("vt_from"),
                "vtTo": r.get("vt_to"),
                "confidence": r.get("confidence"),
                "evidenceText": r.get("evidenceText", ""),
                "evidenceTraceable": bool(r.get("evidenceText")) and norm(r.get("evidenceText")) in d["normText"],
            })

    # ---------------- 关键事实核对（金标准来自原文，不由模型生成） ----------------
    key_facts = [
        {"id": "KF01", "fact": "合同编号", "expected": "HS-2023-0310",
         "needles": ["HS-2023-0310"], "scope": "all"},
        {"id": "KF02", "fact": "签订日期", "expected": "2023-03-10",
         "needles": ["2023-03-10"], "scope": "all"},
        {"id": "KF03", "fact": "合同总价", "expected": "1,200,000 元",
         "needles": ["1,200,000"], "scope": "all"},
        {"id": "KF04", "fact": "交货日期", "expected": "2023-04-15",
         "needles": ["2023-04-15"], "scope": "all"},
        {"id": "KF05", "fact": "四类货物明细（品名/数量/单价/金额）", "expected": "12 项属性全部正确",
         "needles": ["集成电路芯片", "电容器", "电阻器", "连接器"], "scope": "all"},
        {"id": "KF06", "fact": "首付款金额与到账日", "expected": "350,000 元 / 2023-05-20",
         "needles": ["350,000", "2023-05-20"], "scope": "all"},
        {"id": "KF07", "fact": "欠款本金", "expected": "850,000 元",
         "needles": ["850,000"], "scope": "all"},
        {"id": "KF08", "fact": "违约金（起算日/费率/截至 7-1 金额）", "expected": "2023-05-16 / 日万分之五 / 19,975 元",
         "needles": ["2023-05-16", "万分之五", "19,975"], "scope": "all"},
        {"id": "KF09", "fact": "担保人与保证方式", "expected": "深圳鼎盛担保有限公司 / 连带责任保证",
         "needles": ["深圳鼎盛担保有限公司", "连带"], "scope": "all"},
        {"id": "KF10", "fact": "诉讼请求金额与违约金起算日", "expected": "850,000 元 / 2023-06-16",
         "needles": ["850,000", "2023-06-16"], "scope": "all"},
    ]

    all_names = [e["head"] for e in edges] + [e["tail"] for e in edges] + list(nodes.keys())
    all_texts = [e["evidenceText"] for e in edges] + [ev for n in nodes.values() for ev in n["evidenceTexts"]]
    haystack = [iso_text(x) for x in all_names + all_texts]
    fact_results = []
    for f in key_facts:
        found = all(any(n in x for x in haystack) for n in f["needles"])
        where = []
        for stem, d in docs.items():
            if all(n in iso_text(d["text"]) for n in f["needles"]):
                where.append(stem)
        fact_results.append({**f, "found": found, "docsContaining": where})

    # 货物 12 项属性的整体判定作为 KF05 的实际结果
    for f in fact_results:
        if f["id"] == "KF05":
            f["found"] = attr_correct == attr_total
            f["actual"] = f"{attr_correct}/{attr_total} 项属性正确"

    # ---------------- 主体、角色 ----------------
    parties = []
    party_specs = [
        ("北京华盛科技有限公司", "原告 / 卖方 / 甲方", ["张明（法定代表人）", "赵磊（销售经理）", "陈静（财务联系人）"]),
        ("上海远景贸易有限公司", "被告 / 买方 / 乙方", ["李华（总经理）"]),
        ("深圳鼎盛担保有限公司", "第三人（保证人，诉讼中主张连带保证）", ["鼎盛公司李总（聊天中提及的决策人）"]),
        ("中国工商银行", "付款账户开户行（证据出具方）", ["中国工商银行上海浦东分行", "中国工商银行北京朝阳支行"]),
    ]
    for name, role, people in party_specs:
        n = nodes.get(f"E:{name}")
        parties.append({
            "name": name, "role": role, "people": people,
            "surfaceForms": n["surfaceForms"] if n else [],
            "docs": sorted(n["docs"]) if n else [],
            "mentionCount": len(n["evidenceTexts"]) if n else 0,
        })

    # 角色/职务关系（只保留原文明确写出的）
    people = []
    for e in edges:
        pred = e["predicate"] or ""
        if pred in {"担任法定代表人", "担任总经理", "担任销售经理", "担任财务联系人", "签字确认", "收货确认"}:
            people.append({
                "person": e["head"], "role": pred, "company": e["tail"],
                "docId": e["docId"], "confidence": e["confidence"],
                "evidence": snippet(e["evidenceText"], [e["head"]]),
            })

    # ---------------- 时间线（事件 → 发生于 日期；同日同名事件合并） ----------------
    timeline_map: dict[tuple[str, str], dict] = {}
    for e in edges:
        if e["predicate"] != "发生于":
            continue
        date = to_date(e["tail"] or "")
        if not date:
            continue
        mislink = next((x for x in mislinks
                        if x["docId"] == e["docId"] and x["event"] == e["head"]), None)
        key = (date, e["head"] or "")
        item = timeline_map.get(key)
        if item is None:
            item = {
                "date": date,
                "event": e["head"],
                "docId": e["docId"],
                "docs": [e["docId"]],
                "confidence": e["confidence"],
                "dateMislinked": bool(mislink),
                "expectedDate": mislink["expectedDate"] if mislink else None,
                "expectedKind": mislink["expectedKind"] if mislink else "",
                "mislinkReason": mislink["reason"] if mislink else "",
                "w3Attribution": mislink["w3Attribution"] if mislink else None,
                "evidence": snippet(e["evidenceText"], [date, date.replace("-", "年")]),
            }
            timeline_map[key] = item
        else:
            if e["docId"] not in item["docs"]:
                item["docs"].append(e["docId"])
            item["confidence"] = max(item["confidence"] or 0, e["confidence"] or 0)
            if mislink:
                item["dateMislinked"] = True
                item["expectedDate"] = mislink["expectedDate"]
                item["expectedKind"] = mislink["expectedKind"]
                item["mislinkReason"] = mislink["reason"]
                item["w3Attribution"] = mislink["w3Attribution"]
    timeline = sorted(timeline_map.values(), key=lambda x: (x["date"], x["event"]))

    # 关键事件的日期正确率：逐条指定 (文档, 事件名片段, 原文日期)，
    # 只判定该事件自身的"发生于"链接，避免关键词误伤（如"询问是否收到催款函"发生在 6/20 是正确的）
    gt_eval = []
    gt_event_specs = [
        ("2023-03-10", "签订合同", "04_催款函", "签订"),
        ("2023-04-15", "交货（交货确认单）", "03_交货确认单", "交付集成电路芯片"),
        ("2023-04-18", "微信确认收货", "05_微信聊天记录", "王主管签署交货确认单"),
        ("2023-05-08", "质量异议（芯片烧毁）", "05_微信聊天记录", "芯片烧毁"),
        ("2023-05-20", "首付款到账（对账单口径）", "06_对账单", "支付首付款350,000"),
        ("2023-06-10", "催告尾款", "05_微信聊天记录", "催告远景公司支付逾期尾款"),
        ("2023-06-15", "发出催款函", "04_催款函", "发出催款函"),
        ("2023-07-01", "对账", "06_对账单", "出具对账单"),
        ("2023-07-05", "起诉警告", "05_微信聊天记录", "走法律程序"),
        ("2023-07-05", "承诺 8 月底付清", "05_微信聊天记录", "承诺2023年8月底前付清"),
    ]
    for expected, label, doc_id, pattern in gt_event_specs:
        rels = [e for e in edges
                if e["docId"] == doc_id and e["predicate"] == "发生于" and pattern in (e["head"] or "")]
        actual = sorted({to_date(e["tail"] or "") for e in rels if to_date(e["tail"] or "")})
        verdict = "correct" if expected in actual else ("misdated" if actual else "missing")
        gt_eval.append({
            "date": expected, "label": label, "docId": doc_id, "eventPattern": pattern,
            "actualDates": actual,
            "verdict": verdict,
            "evidence": snippet(rels[0]["evidenceText"], [expected]) if rels else "",
        })

    # ---------------- 矛盾检测 ----------------
    conflicts = []

    def evidence_hits(needles: list[str], docs_filter: list[str] | None = None, limit: int = 2):
        hits = []
        for stem, d in docs.items():
            if docs_filter and stem not in docs_filter:
                continue
            for e in d["raw"]["relations"]:
                ev = e.get("evidenceText", "")
                if all(n in ev for n in needles):
                    hits.append({
                        "docId": stem,
                        "assertion": f"{e['head']} --{e['relation']}--> {e['tail']}",
                        "quote": snippet(ev, needles),
                    })
                    break
            for en in d["raw"]["entities"]:
                ev = en.get("evidenceText", "")
                if all(n in ev for n in needles):
                    hits.append({"docId": stem, "assertion": f"实体：{en['name']}", "quote": snippet(ev, needles)})
                    break
            if len(hits) >= limit:
                break
        return hits

    conflicts.append({
        "id": "C1",
        "type": "时间矛盾",
        "title": "首付款支付时间：'5 月初' vs 银行回单 '5 月 20 日'",
        "severity": "高",
        "impact": "直接影响'是否逾期'与违约金起算，也影响被告抗辩可信度",
        "claims": [
            {"docId": "05_微信聊天记录", "speaker": "李华", "claim": "5 月初就打过去了，怎么才到账",
             "quote": "李华：应该的，5 月初就打过去了，怎么才到账？"},
            {"docId": "05_微信聊天记录", "speaker": "赵磊", "claim": "查账为 5 月 20 日到账",
             "quote": "赵磊：我们查到是 5 月 20 号到账的。"},
            {"docId": "02_付款凭证", "speaker": "银行回单", "claim": "交易日期 2023-05-20 14:32:18",
             "quote": "交易日期：2023-05-20"},
        ],
        "graphBehavior": "02 银行回单与 06 对账单把到账日写为 2023-05-20；但 05 的'首付款35万元 --到账于--> 2023年5月15日'把日期挂错，矛盾点在图谱里反而被掩盖",
        "verdict": "以银行回单为准：2023-05-20 到账；'5 月初'为被告方口头陈述",
        "evidenceHits": evidence_hits(["5月初"], ["05_微信聊天记录"], 1),
    })

    conflicts.append({
        "id": "C2",
        "type": "事实矛盾",
        "title": "货物质量：'质量合格' vs '芯片烧毁'",
        "severity": "高",
        "impact": "决定被告能否以质量瑕疵抗辩、能否主张减价/退货，是本案核心争点",
        "claims": [
            {"docId": "03_交货确认单", "speaker": "远景公司（盖章）", "claim": "检验数量、规格一致，质量合格；无损坏、无短缺",
             "quote": "本人已收到上述全部货物，经检验数量、规格与合同约定一致，质量合格。"},
            {"docId": "05_微信聊天记录", "speaker": "李华", "claim": "使用部分货物后发现芯片个别质量不稳定，有几块烧了",
             "quote": "李华：这批货我们用了一部分，发现集成电路芯片有个别质量不稳定，有几块烧了。"},
            {"docId": "05_微信聊天记录", "speaker": "李华", "claim": "当时未全检，后来使用才发现",
             "quote": "李华：当时没全检，后来用的时候才发现的。"},
        ],
        "graphBehavior": "03 的事件'收货并确认质量合格'与 05 的事件'发现质量不稳定/芯片烧毁'均完整保留，未做任何调和或删除",
        "verdict": "书证（交货确认单）优先，但被告质量异议已形成书面/聊天记录，需鉴定或售后记录佐证",
        "evidenceHits": evidence_hits(["烧"], ["05_微信聊天记录"], 1),
    })

    conflicts.append({
        "id": "C3",
        "type": "状态矛盾",
        "title": "担保是否已生效：诉状称'已提供连带保证' vs 聊天记录'仅口头同意'",
        "severity": "高",
        "impact": "决定第三人鼎盛公司是否承担连带责任；若无书面保证合同，诉请第 3 项缺乏依据",
        "claims": [
            {"docId": "00_案件说明", "speaker": "起诉状", "claim": "第三人鼎盛公司为被告债务提供连带责任保证",
             "quote": "第三人鼎盛公司为被告上述债务提供连带责任保证。"},
            {"docId": "05_微信聊天记录", "speaker": "李华（6/20）", "claim": "李总基本同意，过两天签保证协议",
             "quote": "李华：李总那边基本同意了，过两天签个保证协议。"},
            {"docId": "05_微信聊天记录", "speaker": "赵磊（7/5）", "claim": "保证协议仍未收到",
             "quote": "赵磊：已经 7 月份了，尾款还是没到账，保证协议也没收到。"},
        ],
        "graphBehavior": "00 的'深圳鼎盛担保有限公司 --担保--> 上海远景贸易有限公司' 与 05 的'鼎盛公司李总 --拟担保--> 尾款85万元'、'--拟签署--> 保证协议' 同时存在，图谱未把'拟担保'升级成'已担保'",
        "verdict": "诉状表述与沟通记录不一致，需调取保证合同；否则只能主张缔约过失/保证意向",
        "evidenceHits": evidence_hits(["保证协议"], ["05_微信聊天记录"], 1),
    })

    conflicts.append({
        "id": "C4",
        "type": "口径矛盾",
        "title": "违约金起算日：催款函/对账单 2023-05-16 vs 起诉状 2023-06-16",
        "severity": "中",
        "impact": "影响违约金金额：按日万分之五计，1 个月约 12,750 元；属于原告诉请口径不一致",
        "claims": [
            {"docId": "04_催款函", "speaker": "催款函", "claim": "自 2023 年 5 月 16 日起计算",
             "quote": "贵司应按日万分之五支付逾期付款违约金，自 2023 年 5 月 16 日起计算至实际清偿之日止"},
            {"docId": "06_对账单", "speaker": "对账单", "claim": "逾期 47 天（自 2023-05-16 起算），违约金 19,975 元",
             "quote": "逾期天数：47 天（自 2023 年 5 月 16 日起算）"},
            {"docId": "00_案件说明", "speaker": "起诉状", "claim": "自 2023 年 6 月 16 日起计算",
             "quote": "按日万分之五，自 2023 年 6 月 16 日起计算至实际清偿之日止"},
        ],
        "graphBehavior": "04 的 '--应付违约金-->' vt 起点为 2023-05-16；00 的'逾期付款违约金'作为金额实体被抽出，但'2023-06-16'未成为其属性边（诉请口径未结构化）",
        "verdict": "以合同约定与催款函为准（2023-05-16 起算）；起诉状改为 6-16 起算属于让步/口径调整，需在诉状中说明",
        "evidenceHits": evidence_hits(["2023"], ["00_案件说明"], 1),
    })

    # ---------------- 质量发现（抽取本身的问题，全部可复核） ----------------
    quality_findings = []

    # 0) W3 近邻消歧改写原文字面值（最高优先级根因）
    value_merges = [m for m in w3_merges if m["kind"] in ("date", "amount", "value")]
    quality_findings.append({
        "id": "Q0",
        "title": "W3 近邻消歧把不同日期/金额合并成同一实体，并改写关系引用",
        "count": len(value_merges),
        "rate": f"{len(value_merges)}/{len(w3_merges)} 次近邻合并",
        "examples": [
            {"docId": m["docId"], "type": m["kind"], "loser": m["loser"], "winner": m["winner"],
             "sim": m["sim"]}
            for m in value_merges[:8]
        ],
        "note": ("字符集 Jaccard/SequenceMatcher 对只差数字的字符串几乎满分："
                 "'2023年5月16日' vs '2023年5月15日' 字符集合相同 → sim=1.00；"
                 "'50,000元' vs '150,000元' → sim=0.93。"
                 "合并后关系里的引用被替换，证据句里的原文值却仍是旧值，审计时表现为'日期/金额挂错'。"),
    })

    # 1) W3 事件名合并导致的论元错挂 / 自环
    near_dup_cases = []
    for r in docs["01_买卖合同"]["raw"]["relations"]:
        if "首付款" in (r["tail"] or "") and "850,000" in (r["head"] or ""):
            near_dup_cases.append({
                "docId": "01_买卖合同",
                "relation": f"{r['head']} --{r['relation']}--> {r['tail']}",
                "problem": "事件 '支付剩余货款 850,000' 被挂上 '首付款 350,000' 金额：两个事件名相似度 0.91，W3 把它们合并后论元归属改变",
            })
    for r in docs["04_催款函"]["raw"]["relations"]:
        if r["head"] == r["tail"]:
            near_dup_cases.append({
                "docId": "04_催款函",
                "relation": f"{r['head']} --{r['relation']}--> {r['tail']}",
                "problem": "自环边：'电子产品买卖合同第二条' 与 '…第二条第三款' 被合并后，关系两端变成同一条款（W3 之后没有自环兜底）",
            })
    quality_findings.append({
        "id": "Q1",
        "title": "W3 事件名合并会改变论元归属，并可能产生自环",
        "count": len(near_dup_cases),
        "examples": near_dup_cases,
        "evidence": "01 中剩余货款事件挂首付款金额；04 中条款实体自环",
    })

    # 2) 日期挂错（区分 W3 改写 vs 模型猜错）
    quality_findings.append({
        "id": "Q2",
        "title": "事件日期挂错：'发生于' 的目标日期与证据原文日期不一致",
        "count": len(mislinks),
        "rate": f"{len(mislinks)}/{len(date_links)}",
        "w3Attributed": len(w3_mislinks),
        "refAttributed": len(ref_mislinks),
        "modelAttributed": len(model_mislinks),
        "examples": [{
            "docId": m["docId"], "event": m["event"], "linkedDate": m["targetDate"],
            "expectedDate": m["expectedDate"], "reason": m["reason"],
            "w3": f"{m['w3Attribution']['loser']}→{m['w3Attribution']['winner']}" if m["w3Attribution"] else None,
            "chain": " → ".join(f"{s['from']}({s['by']})" for s in m["rewriteChain"]["steps"])
                     if m["rewriteChain"] else None,
        } for m in mislinks],
        "pattern": (f"{len(chain_mislinks)}/{len(mislinks)} 条的链接日期都能由改写链完整复现："
                    f"{len(ref_mislinks)} 条是『关系引用混淆匹配（Jaccard≥0.80/名称包含）→ W3 近邻合并』的二次改写，"
                    f"其余 {len(chain_mislinks) - len(ref_mislinks)} 条为单次 W3 合并；"
                    f"无法归因到改写的 {len(model_mislinks)} 条"),
    })

    # 3) 货物金额错挂（03）
    amount_errors = []
    for g in goods_check:
        for a in g["attributes"]:
            if not a["ok"]:
                amount_errors.append({
                    "goods": g["name"], "attribute": a["attribute"],
                    "expected": a["expected"], "extracted": a["extracted"],
                    "w3": f"{a['w3Attribution']['loser']}→{a['w3Attribution']['winner']}" if a["w3Attribution"] else None,
                    "relation": a["relation"],
                })
    quality_findings.append({
        "id": "Q3",
        "title": "货物金额错挂：W3 把 50,000/400,000 改写成 150,000/600,000",
        "count": len(amount_errors),
        "rate": f"{attr_correct}/{attr_total}",
        "examples": amount_errors,
        "note": "两处错误的原值都以 loser 出现在 W3 改写记录里，说明 LLM 原始抽取的金额是对的；错误由质量层引入，而非表格串行",
    })

    # 4) 类型漂移
    ontology = json.load(open(os.path.join(HERE, "ontology.json"), encoding="utf-8"))
    on_types = {x["name"] for x in ontology.get("entities", [])}
    type_counts = Counter(n["type"] for n in nodes.values())
    off_types = {t: c for t, c in type_counts.items() if t not in on_types}
    quality_findings.append({
        "id": "Q4",
        "title": "实体类型漂移（本体外类型）",
        "count": sum(off_types.values()),
        "rate": f"{sum(off_types.values())}/{len(nodes)}",
        "examples": [{"type": t, "count": c} for t, c in sorted(off_types.items(), key=lambda x: -x[1])],
        "note": "本体仅定义 当事人/金额/合同/货物/日期/事件；模型额外产出 地点、机构、人物、文件，属于合理但不受控的扩展",
    })

    # 5) 跨文档实体未归一
    surface_total = sum(len(n["surfaceForms"]) for n in nodes.values())
    normalized_groups = [n for n in nodes.values() if len(n["surfaceForms"]) > 1]
    quality_findings.append({
        "id": "Q5",
        "title": "跨文档实体碎片化",
        "count": surface_total - len(nodes),
        "rate": f"归并后 {len(nodes)} 个节点 / 原始表面形式 {surface_total}",
        "examples": [{"canonical": n["canonicalName"], "surfaces": n["surfaceForms"], "docs": n["docs"]}
                     for n in normalized_groups][:8],
        "note": "图谱按 (canonicalName,type,modelId) MERGE，'华盛公司' 与 '北京华盛科技有限公司' 在 Neo4j 中仍是两个节点",
    })

    # 6) 谓词泛化
    pred_counts = Counter((e["predicate"] or "") for e in edges)
    generic = {"发生于", "涉及金额", "涉及合同", "涉及货物", "涉及地点"}
    generic_count = sum(c for p, c in pred_counts.items() if p in generic)
    quality_findings.append({
        "id": "Q6",
        "title": "谓词以'通用槽位'为主，业务谓词稀疏",
        "count": generic_count,
        "rate": f"{generic_count}/{len(edges)}",
        "examples": [{"predicate": p, "count": c} for p, c in pred_counts.most_common(12)],
        "note": "落地业务需要把'涉及金额/发生于'装配成业务模板（如 付款(合同, 金额, 日期)），否则图谱不可直接用于问答/核赔",
    })

    # 7) 低置信 / 自环
    low_conf = [e for e in edges if (e["confidence"] or 1) < 0.6]
    quality_findings.append({
        "id": "Q7",
        "title": "低置信关系需人工复核",
        "count": len(low_conf),
        "rate": f"{len(low_conf)}/{len(edges)}",
        "examples": [{"docId": e["docId"], "relation": f"{e['head']} --{e['predicate']}--> {e['tail']}",
                      "confidence": e["confidence"]} for e in low_conf[:8]],
    })

    # 8) 关系引用混淆匹配（阶段2 的 _resolve_ref 后两级）
    quality_findings.append({
        "id": "Q8",
        "title": "关系引用混淆匹配：把关系里的日期/名称改写成另一个实体",
        "count": len(ref_rewrites),
        "rate": f"{len(ref_rewrites)} 次改写，其中 {len([r for r in ref_rewrites if r['kind'] == 'date'])} 次涉及日期",
        "examples": ref_rewrites,
        "note": ("_parse_relations 在对齐 subject/object 时，第 3 级用『名称包含』、第 4 级用 Jaccard≥0.80，"
                 "两者都会把只有数字不同的日期（5/8→5/20、5/22→5/20、7/5→7/15）直接吸附到别的实体；"
                 "随后 W3 再把它们二次合并到 5/15，最终造成 13 条日期错挂。"),
    })

    # ---------------- 指标汇总 ----------------
    doc_chars = sum(s["chars"] for s in doc_stats)
    total_tokens = sum(s["tokens"] for s in doc_stats)
    total_duration = sum(s["durationMs"] for s in doc_stats)
    entity_rate = entity_ok / entity_total if entity_total else 0
    relation_rate = relation_ok / relation_total if relation_total else 0
    key_fact_coverage = sum(1 for f in fact_results if f["found"]) / len(fact_results) if fact_results else 0
    correct_dates = sum(1 for g in gt_eval if g["verdict"] == "correct")
    date_event_accuracy = correct_dates / len(gt_eval) if gt_eval else 0
    date_link_accuracy = (len(date_links) - len(mislinks)) / len(date_links) if date_links else 0

    metrics = {
        "case": {
            "id": "contract_dispute_001",
            "name": "北京华盛科技有限公司诉上海远景贸易有限公司买卖合同纠纷",
            "caseNo": "（2024）京0105民初12345号",
            "thirdParty": "深圳鼎盛担保有限公司",
            "corpus": "7 份卷宗（起诉状摘要 / 合同 / 回单 / 交货确认单 / 催款函 / 聊天记录 / 对账单）",
            "extractor": "SeedBoot Python LLM 两阶段抽取（阶段1 实体+时间锚点，阶段2 关系）",
            "pipeline": "W1 span 合法性 / W2 时态一致性 / W3 实体消歧 / W5 低置信标记（不补边、不改因果）",
        },
        "corpus": {
            "documents": len(doc_stats),
            "chars": doc_chars,
            "tokens": total_tokens,
            "durationMs": total_duration,
            "durationSec": round(total_duration / 1000, 1),
            "docStats": doc_stats,
        },
        "graph": {
            "entitiesRaw": entity_total,
            "relationsRaw": relation_total,
            "timeAnchorsRaw": sum(len(d["raw"]["timeAnchors"]) for d in docs.values()),
            "causalEdgesRaw": sum(len(d["raw"].get("causalEdges", [])) for d in docs.values()),
            "entitiesCanonical": len(nodes),
            "surfaceForms": surface_total,
            "nodesByType": dict(type_counts),
        },
        "evidence": {
            "entityTotal": entity_total, "entityTraceable": entity_ok,
            "entityRate": round(entity_rate, 4),
            "relationTotal": relation_total, "relationTraceable": relation_ok,
            "relationRate": round(relation_rate, 4),
            "failures": evidence_failures,
            "method": "去除空白/统一标点后，evidenceText 必须完全出现在对应文档原文中（不做模糊匹配）",
        },
        "validator": {
            "w3NearDupMerges": len(w3_merges),
            "w3ValueMerges": len(value_merges),
            "w3ValueMergeRate": round(len(value_merges) / len(w3_merges), 4) if w3_merges else 0,
            "w3MergesByKind": dict(Counter(m["kind"] for m in w3_merges)),
            "w3Merges": w3_merges,
            "nonTransitiveChains": non_transitive,
            "selfLoopAfterW3": sum(1 for e in edges if e["head"] == e["tail"]),
            "refRewrites": len(ref_rewrites),
            "refRewritesByKind": dict(Counter(r["kind"] for r in ref_rewrites)),
            "refRewriteItems": ref_rewrites,
            "dateMislinksAttributed": len(chain_mislinks),
            "dateMislinksByRef": len(ref_mislinks),
            "dateMislinksByW3": len(w3_mislinks),
            "dateMislinksUnattributed": len(model_mislinks),
            "method": ("从原始响应的 qualityReport 还原两级改写：_parse_relations 的关系引用混淆匹配"
                       "（REL_NAME_*）→ W3 近邻合并（W3_ENTITY_NEAR_DUP）；该字段仅用于审计，不回写抽取结果"),
        },
        "ontology": {
            "definedTypes": sorted(on_types),
            "observedTypes": dict(type_counts),
            "outOfOntologyTypes": off_types,
            "conformanceRate": round(sum(v for k, v in type_counts.items() if k in on_types) / len(nodes), 4) if nodes else 0,
            "definedRelationTypes": [x["name"] for x in ontology.get("relations", [])],
        },
        "predicates": {
            "top": dict(pred_counts.most_common(20)),
            "distinct": len(pred_counts),
            "genericCount": generic_count,
            "genericRate": round(generic_count / len(edges), 4) if edges else 0,
        },
        "temporal": {
            "dateLinks": len(date_links),
            "mislinked": len(mislinks),
            "linkAccuracy": round(date_link_accuracy, 4),
            "eventDateAccuracy": round(date_event_accuracy, 4),
            "eventEval": gt_eval,
            "mislinks": mislinks,
        },
        "amounts": {
            "goodsAttributes": attr_total,
            "correct": attr_correct,
            "accuracy": round(attr_correct / attr_total, 4) if attr_total else 0,
            "errors": amount_errors,
        },
        "keyFacts": {
            "total": len(fact_results),
            "covered": sum(1 for f in fact_results if f["found"]),
            "coverage": round(key_fact_coverage, 4),
            "items": fact_results,
        },
        "conflicts": {"count": len(conflicts), "items": [{"id": c["id"], "type": c["type"], "title": c["title"]} for c in conflicts]},
        "qualityFindings": [
            {"id": q["id"], "title": q["title"], "count": q["count"], "rate": q.get("rate")} for q in quality_findings
        ],
        "cost": {
            "tokensPerDocument": round(total_tokens / len(doc_stats)) if doc_stats else 0,
            "secondsPerDocument": round(total_duration / 1000 / len(doc_stats), 1) if doc_stats else 0,
            "tokensPer1kChars": round(total_tokens / (doc_chars / 1000), 1) if doc_chars else 0,
        },
    }

    # ---------------- 写出 ----------------
    case_graph = {
        "caseId": "contract_dispute_001",
        "note": "跨文档合并视图；关系保持抽取原样（predicate / head / tail / vt / evidence），只追加归一后的 canonicalHead/Tail 便于阅读",
        "nodes": sorted(nodes.values(), key=lambda n: (-len(n["docs"]), n["canonicalName"])),
        "edges": edges,
        "stats": {"nodes": len(nodes), "edges": len(edges), "docs": len(docs)},
    }

    business_view = {
        "caseId": "contract_dispute_001",
        "parties": parties,
        "people": people,
        "contract": {
            "no": "HS-2023-0310",
            "name": "电子产品买卖合同",
            "signedAt": "2023-03-10",
            "total": 1200000,
            "paymentTerm": "收货后 30 日内付清（即 2023-05-15 前）",
            "penalty": "逾期付款按日万分之五（合同第二条第三款）",
            "docs": ["01_买卖合同", "04_催款函", "06_对账单", "00_案件说明"],
        },
        "money": [
            {"label": "合同总价", "value": 1200000, "evidence": "01/04/06/00", "status": "一致"},
            {"label": "已付首付款", "value": 350000, "date": "2023-05-20", "evidence": "02 银行回单 / 06 对账单", "status": "一致"},
            {"label": "欠款本金", "value": 850000, "evidence": "00/04/06", "status": "一致"},
            {"label": "违约金（截至 2023-07-01）", "value": 19975, "evidence": "06 对账单（47 天 × 0.05%）", "status": "与 04/00 起算日口径冲突"},
            {"label": "欠款合计（截至 2023-07-01）", "value": 869975, "evidence": "06 对账单", "status": "一致"},
        ],
        "goods": goods_check,
        "timeline": timeline,
        "keyFacts": fact_results,
    }

    with open(os.path.join(HERE, "case_graph.json"), "w", encoding="utf-8") as f:
        json.dump(case_graph, f, ensure_ascii=False, indent=2)
    with open(os.path.join(HERE, "business_view.json"), "w", encoding="utf-8") as f:
        json.dump(business_view, f, ensure_ascii=False, indent=2)
    with open(os.path.join(HERE, "conflicts.json"), "w", encoding="utf-8") as f:
        json.dump({"caseId": "contract_dispute_001", "conflicts": conflicts}, f, ensure_ascii=False, indent=2)
    with open(os.path.join(HERE, "metrics.json"), "w", encoding="utf-8") as f:
        json.dump(metrics, f, ensure_ascii=False, indent=2)
    with open(os.path.join(HERE, "quality_findings.json"), "w", encoding="utf-8") as f:
        json.dump({"caseId": "contract_dispute_001", "findings": quality_findings}, f, ensure_ascii=False, indent=2)

    with open(os.path.join(HERE, "timeline.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "event", "docs", "confidence", "date_mislinked", "expected_date", "expected_kind",
                    "w3_rewrite", "evidence"])
        for t in timeline:
            w3 = f"{t['w3Attribution']['loser']}->{t['w3Attribution']['winner']}" if t.get("w3Attribution") else ""
            w.writerow([t["date"], t["event"], "|".join(t["docs"]), t["confidence"],
                        "Y" if t["dateMislinked"] else "N", t["expectedDate"] or "",
                        t.get("expectedKind", ""), w3, t["evidence"]])

    # ---------------- 控制台摘要 ----------------
    print(f"docs={len(docs)} chars={doc_chars} tokens={total_tokens} duration={total_duration/1000:.1f}s")
    print(f"entities raw={entity_total} canonical={len(nodes)} surfaces={surface_total} relations={relation_total}")
    print(f"evidence entity={entity_ok}/{entity_total} relation={relation_ok}/{relation_total}")
    print(f"date links={len(date_links)} mislinked={len(mislinks)} eventDateAccuracy={date_event_accuracy:.1%}")
    print(f"goods attrs={attr_correct}/{attr_total} keyFacts={sum(1 for f in fact_results if f['found'])}/{len(fact_results)}")
    print(f"predicates distinct={len(pred_counts)} generic={generic_count}/{len(edges)}")
    print(f"conflicts={len(conflicts)} qualityFindings={len(quality_findings)}")


if __name__ == "__main__":
    main()
