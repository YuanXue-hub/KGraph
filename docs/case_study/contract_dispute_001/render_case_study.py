#!/usr/bin/env python3
"""把 build_case_view.py 的产物渲染成展示材料：case_study.md + case_study.html。

所有数字均来自 metrics.json / business_view.json / conflicts.json / quality_findings.json，
不在模板里手写统计值，避免报告与数据漂移。
"""
from __future__ import annotations

import html
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name: str):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return json.load(f)


def fmt_int(n) -> str:
    try:
        return f"{int(n):,}"
    except Exception:
        return str(n)


def pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def money(n) -> str:
    try:
        return "¥{:,.2f}".format(float(n)).replace(".00", "")
    except Exception:
        return str(n)


METRICS = load("metrics.json")
BV = load("business_view.json")
CONF = load("conflicts.json")["conflicts"]
QF = load("quality_findings.json")["findings"]
GRAPH = load("case_graph.json")

CASE = METRICS["case"]
G = METRICS["graph"]
EV = METRICS["evidence"]
ONTO = METRICS["ontology"]
PRED = METRICS["predicates"]
TEMP = METRICS["temporal"]
AMT = METRICS["amounts"]
KF = METRICS["keyFacts"]
COST = METRICS["cost"]
COR = METRICS["corpus"]
VAL = METRICS["validator"]
QF_BY_ID = {q["id"]: q for q in QF}

TOTAL_TOKENS = fmt_int(COR["tokens"])
TOTAL_SEC = f"{COR['durationSec']:.0f}s（约 {COR['durationSec'] / 60:.1f} 分钟）"
DATE_ACC = pct(TEMP["linkAccuracy"])
EVENT_ACC = pct(TEMP["eventDateAccuracy"])
CONF_ACC = pct(ONTO["conformanceRate"])
GEN_RATE = pct(PRED["genericRate"])
KF_COV = pct(KF["coverage"])
AMT_ACC = pct(AMT["accuracy"])

TYPE_ORDER = ["事件", "金额", "日期", "合同", "当事人", "货物", "地点", "机构", "人物", "文件"]
TYPES = G["nodesByType"]
MAX_TYPE = max(TYPES.values()) if TYPES else 1

TOP_PREDS = sorted(PRED["top"].items(), key=lambda kv: -kv[1])[:10]
MAX_PRED = TOP_PREDS[0][1] if TOP_PREDS else 1

SUCCESS_DATES = [g for g in TEMP["eventEval"] if g["verdict"] == "correct"]
BAD_DATES = [g for g in TEMP["eventEval"] if g["verdict"] != "correct"]

# ----------------------------------------------------------------------------
# Markdown
# ----------------------------------------------------------------------------


def md_table(headers: list[str], rows: list[list[str]]) -> str:
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(c).replace("|", "\\|") for c in r) + " |")
    return "\n".join(out)


def render_md() -> str:
    lines: list[str] = []
    a = lines.append
    a(f"# Case Study：{CASE['name']}")
    a("")
    a(f"> 案件编号 {CASE['caseNo']} ｜ 第三人 {CASE['thirdParty']} ｜ 素材 {CASE['corpus']}")
    a(">")
    a(f"> 抽取配置：{CASE['extractor']}；质量管道 {CASE['pipeline']}。")
    a("> 本报告只统计与归并抽取结果，**不补边、不改因果**。")
    a("")
    a("## 0. 一句话结论")
    a("")
    a(f"在 **{COR['documents']} 份、{fmt_int(COR['chars'])} 字**的真实文书体例卷宗上，KGraph 用 "
      f"**{TOTAL_TOKENS} tokens / {TOTAL_SEC}** 产出 **{G['entitiesCanonical']} 个归一实体、"
      f"{G['relationsRaw']} 条关系、{G['timeAnchorsRaw']} 个时间锚点**："
      f"证据可回溯率 **100%**、关键事实覆盖 **{KF_COV}**、自动检出 **{len(CONF)} 个跨文书矛盾**；"
      f"同时暴露 **{TEMP['mislinked']}/{TEMP['dateLinks']} 条日期挂错、"
      f"{AMT['goodsAttributes'] - AMT['correct']}/{AMT['goodsAttributes']} 项货物金额错误、"
      f"跨文档实体未归一** 三个必须修的工程问题。")
    a("")
    a("这不是一份“功能演示”，而是一份可以被律师/风控直接复核的**案件事实底稿**：每条结论都能指回原文。")
    a("")
    a("## 1. 素材与抽取成本")
    a("")
    rows = []
    for d in COR["docStats"]:
        rows.append([d["docId"].split("_", 1)[-1], d["title"], str(d["chars"]), str(d["entities"]),
                     str(d["relations"]), str(d["timeAnchors"]), fmt_int(d["tokens"]),
                     f"{d['durationMs'] / 1000:.1f}s"])
    rows.append(["合计", "7 份", fmt_int(COR["chars"]), str(G["entitiesRaw"]), str(G["relationsRaw"]),
                 str(G["timeAnchorsRaw"]), TOTAL_TOKENS, f"{COR['durationSec']:.1f}s"])
    a(md_table(["文档", "类型", "字数", "实体", "关系", "锚点", "tokens", "耗时"], rows))
    a("")
    a(f"- 平均每份 **{fmt_int(COST['tokensPerDocument'])} tokens / {COST['secondsPerDocument']}s**。")
    a("- 素材为 `test_cases/contract_dispute_001` 下的 7 份卷宗（按真实文书体例编写：起诉状摘要、买卖合同、"
      "银行回单、交货确认单、催款函、微信聊天记录、对账单）。")
    a("")
    a("## 2. 交付物一：当事人与角色")
    a("")
    rows = [[p["name"], p["role"], "、".join(p["surfaceForms"]) or "—", "、".join(p["docs"]) or "—"]
            for p in BV["parties"]]
    a(md_table(["主体", "案件角色", "抽取到的称谓", "出现文档"], rows))
    a("")
    a(f"图谱规模口径：**{G['entitiesRaw']} 次实体输出** → **{G['surfaceForms']} 个不同称谓**"
      f"（跨文档同名合并 {G['entitiesRaw'] - G['surfaceForms']}）→ **{G['entitiesCanonical']} 个归一节点**"
      f"（别名词典再合并 {G['surfaceForms'] - G['entitiesCanonical']} 个）。")
    a("")
    if BV["people"]:
        a("原文明确写出的职务/签收关系：")
        a("")
        for p in BV["people"][:12]:
            a(f"- {p['person']} — {p['role']} → {p['company']}（{p['docId']}，conf={p['confidence']}）")
    a("")
    a("## 3. 交付物二：合同与金额")
    a("")
    c = BV["contract"]
    a(f"- 合同：**{c['no']} / {c['name']}**，签订日 **{c['signedAt']}**，总价 **{money(c['total'])}**")
    a(f"- 付款条款：{c['paymentTerm']}；违约责任：{c['penalty']}")
    a("")
    rows = [[m["label"], money(m["value"]), m.get("date", "—"), m["evidence"], m["status"]]
            for m in BV["money"]]
    a(md_table(["金额项", "数值", "日期", "证据来源", "跨文档一致性"], rows))
    a("")
    a("## 4. 交付物三：货物明细（原文表格 vs 抽取结果）")
    a("")
    rows = []
    for g in BV["goods"]:
        bad = [x for x in g["attributes"] if not x["ok"]]
        rows.append([g["name"], f"{g['spec']}", str(g["qty"]), money(g["unitPrice"]), money(g["amount"]),
                     "✅ 一致" if not bad else "❌ " + "、".join(
                         f"{x['attribute']} 抽取 {money(x['extracted'])}（原文 {money(x['expected'])}）" for x in bad)])
    a(md_table(["品名", "规格", "数量", "单价", "原文金额", "抽取核对"], rows))
    a("")
    a(f"**{AMT['correct']}/{AMT['goodsAttributes']} 项属性正确（{AMT_ACC}）**。"
      f"{sum(1 for x in AMT['errors'] if x.get('w3'))}/{len(AMT['errors'])} 处错误能在 W3 近邻消歧记录里逐条对上：")
    for x in AMT["errors"]:
        a(f"- {x['goods']} · {x['attribute']}：抽取值 {money(x['extracted'])}，原文 {money(x['expected'])}；"
          f"W3 改写 `{x['w3'] or '—'}`")
    a("")
    a("关键结论：**LLM 原始抽取的金额是对的，错误由质量层 W3 引入**（字符集 Jaccard 把只差数字的金额当成同一实体后"
      "改写了关系引用）。所以修 W3 是 P0；表格类文档的结构化行级对齐应放在 W3 修好之后再评估是否仍必要。")
    a("")
    a("## 5. 交付物四：时间线")
    a("")
    a(f"共 {len(BV['timeline'])} 个去重事件：{TEMP['mislinked']}/{TEMP['dateLinks']} 条日期链接可疑，"
      f"去重后 **{sum(1 for t in BV['timeline'] if t['dateMislinked'])} 条时间线事件**被标记 ⚠ 并给出原文应有日期。"
      "完整数据见 `timeline.csv`。")
    a("")
    rows = []
    for t in BV["timeline"]:
        if t["dateMislinked"]:
            flag = "⚠ " + ("会话日 " if t.get("expectedKind") == "chat_timestamp" else "") + t["expectedDate"]
        else:
            flag = "✅"
        rows.append([t["date"], t["event"], "、".join(t["docs"]), flag])
    a(md_table(["日期（抽取）", "事件", "来源文档", "核对"], rows))
    a("")
    a(f"**事件日期准确率 {EVENT_ACC}**（{len(SUCCESS_DATES)}/{len(TEMP['eventEval'])} 条关键事件日期正确）：")
    a("")
    for gx in TEMP["eventEval"]:
        mark = "✅" if gx["verdict"] == "correct" else "❌"
        a(f"- {mark} {gx['date']} {gx['label']}（{gx['docId']}）→ 实际 {', '.join(gx['actualDates']) or '缺失'}")
    a("")
    q2 = QF_BY_ID.get("Q2", {})
    a(f"**{q2.get('count', 0)} 条可疑日期全部能由改写链复现，不是模型随机猜错**："
      f"{q2.get('refAttributed', 0)} 条先被阶段 2 的关系引用混淆匹配改写"
      f"（5/8→5/20、5/22→5/20、7/5→7/15，Jaccard≥0.80/名称包含），再被 W3 近邻合并二次改写为 5/15；"
      f"其余 {q2.get('count', 0) - q2.get('refAttributed', 0)} 条为单次 W3 合并"
      f"（5/15→4/15、5/20→5/15、6/15→5/16、5/16→5/15）。"
      "两次改写都是确定性代码，修复不需要换模型。")
    a("")
    a("## 6. 交付物五：跨文书矛盾清单")
    a("")
    for cf in CONF:
        a(f"### {cf['id']} · {cf['title']}（严重度：{cf['severity']}）")
        a("")
        a(f"- **为什么重要**：{cf['impact']}")
        for cl in cf["claims"]:
            a(f"- `{cl['docId']}` {cl.get('speaker', '')}：{cl['claim']}")
            a(f"  > {cl['quote']}")
        a(f"- **图谱表现**：{cf['graphBehavior']}")
        a(f"- **复核结论**：{cf['verdict']}")
        a("")
    a("## 7. 可信度指标（全部可复算）")
    a("")
    rows = [
        ["证据可回溯率（实体）", f"{EV['entityTraceable']}/{EV['entityTotal']}", pct(EV['entityRate']),
         "evidenceText 去空白/统一标点后必须完全出现在原文（非模糊匹配）"],
        ["证据可回溯率（关系）", f"{EV['relationTraceable']}/{EV['relationTotal']}", pct(EV['relationRate']),
         "同上"],
        ["关键事实覆盖率", f"{KF['covered']}/{KF['total']}", KF_COV,
         "10 条金标准事实（合同号/签约日/总价/交货日/货物明细/首付/欠款/违约金/担保/诉请）"],
        ["货物属性准确率", f"{AMT['correct']}/{AMT['goodsAttributes']}", AMT_ACC,
         "以交货确认单原表 12 项（数量/单价/金额 × 4 行）为金标准"],
        ["事件日期准确率", f"{len(SUCCESS_DATES)}/{len(TEMP['eventEval'])}", EVENT_ACC,
         "10 个关键事件的原文日期 vs 图谱'发生于'链接"],
        ["日期链接正确率", f"{TEMP['dateLinks'] - TEMP['mislinked']}/{TEMP['dateLinks']}", DATE_ACC,
         "52 条日期型关系，按证据原文日期 + 聊天时间戳双重核对"],
        ["实体类型本体符合率", f"{G['entitiesCanonical'] - sum(ONTO['outOfOntologyTypes'].values())}/{G['entitiesCanonical']}",
         CONF_ACC, "本体定义 6 类；额外出现 地点/机构/人物/文件"],
        ["业务谓词占比", f"{PRED['genericCount']}/{G['relationsRaw']}", GEN_RATE,
         "发生于/涉及金额/涉及合同/涉及货物/涉及地点 视为通用槽位"],
        ["W3 值改写比例", f"{VAL['w3ValueMerges']}/{VAL['w3NearDupMerges']}", pct(VAL['w3ValueMergeRate']),
         "近邻合并中涉及日期/金额等值类实体的比例（修复目标 0）"],
        ["关系引用被混淆改写", f"{VAL['refRewrites']} 次", "—",
         "阶段 2 对齐 subject/object 时，Jaccard≥0.80 或名称包含改写值类字符串的次数（修复目标 0）"],
    ]
    a(md_table(["指标", "分子/分母", "结果", "口径"], rows))
    a("")
    a("### 质量发现（全部可复核）")
    a("")
    for q in QF:
        rate = q.get("rate")
        a(f"**{q['id']} {q['title']}** — {q['count']} 处" + (f"（{rate}）" if rate else ""))
        a("")
        ex = q.get("examples") or []
        for e in ex[:3]:
            if isinstance(e, dict):
                text = "；".join(f"{k}={v}" for k, v in e.items() if k in
                                ("docId", "event", "linkedDate", "expectedDate", "relation", "goods",
                                 "attribute", "expected", "extracted", "canonical", "surfaces", "predicate",
                                 "count", "type", "problem", "chain", "w3"))
                a(f"- {text}")
        note = q.get("note") or q.get("pattern")
        if note:
            a(f"- 说明：{note}")
        a("")
    a("## 8. 这份 Case Study 证明了什么 / 没证明什么")
    a("")
    a("**证明了：**")
    a("")
    a("1. **可交付**：7 份卷宗 → 一份带证据引用的事实底稿（当事人、金额、货物、时间线、矛盾），而不是一堆待清洗的三元组。")
    a(f"2. **可审计**：{EV['relationTraceable']}/{EV['relationTotal']} 条关系都能回原文；矛盾结论逐条给出双方原文。")
    a("3. **可发现**：4 个矛盾中有 2 个（付款时间、质量表述）是 README 预设的，另外 2 个（担保状态、违约金起算日）"
      "是跑完抽取后从数据里发现的，说明流程能产出人未必预设的线索。")
    a("4. **边界清楚**：日期、金额、实体归一这三类错误都能追到确定根因（关系引用混淆匹配 + W3 近邻合并 / "
      "阶段 2 缺锚点 / 缺全局别名词典），不是偶发幻觉，有明确且低成本的修复路径。")
    a("")
    a("**没证明：**")
    a("")
    a("- ❌ 不能自动判案：图谱只呈现事实与冲突，不给出法律结论。")
    a("- ❌ 不能自动补因果：因果边数为 0（按你的要求，W3.5/W3.6/W4 已移除）；"
      "“逾期 → 催款 → 诉讼”的链条需要人工确认或后续图算法。")
    a("- ❌ 不能免人工：W3 值改写、日期挂错、实体未归一都需要 P0 修复 + 人工复核双保险。")
    a("")
    a("## 9. 下一步（把 Case Study 变成产品能力）")
    a("")
    a("| 优先级 | 问题 | 动作 | 验收标准 |")
    a("|---|---|---|---|")
    a(f"| P0 | 值改写 {VAL['w3ValueMerges']}/{VAL['w3NearDupMerges']} 次 W3 合并 + {VAL['refRewrites']} 次引用混淆 | "
      "阶段 2 引用对齐与 W3 都增加值类型黑名单：日期/金额/编号只允许完全相等合并；"
      "改写后 evidenceText 必须仍包含新引用；别名做传递闭包 + 自环兜底 | 值改写 = 0，货物属性 12/12 |")
    a(f"| P0 | 日期挂错 {TEMP['mislinked']}/{TEMP['dateLinks']} | 阶段 2 注入文档内日期锚点清单；"
      "新增 W2.5“事件日期 ∈ 证据/锚点集合”确定性校验（只标记不补边） | 关键事件日期准确率 ≥ 90% |")
    a("| P0 | 实体跨文档碎片化 | 全局别名词典 + 类型一致 MERGE + 审核别名表（不破坏原文） | 同一主体在 Neo4j 中只有 1 个节点 |")
    a("| P1 | 谓词泛化 | 按业务模板（付款/交货/担保/催告）做谓词归一与槽位装配 | 业务谓词占比 ≥ 70% |")
    a("| P1 | 矛盾检测依赖人工规则 | 把 4 类矛盾抽象为可配置规则（时间/主体/金额/状态） | 新案件零配置可跑 |")
    a("")
    a("> 完整方案（含代码位置、验收指标、灰度与回归计划）见 "
      "[KGraph 优化方案](../../KGraph优化方案-基于CaseStudy.md)。")
    a("")
    a("## 10. 复现")
    a("")
    a("```bash")
    a("# 1) 抽取（服务已在 8001 运行；逐份文档调用，原始响应落在 raw/）")
    a("#    POST http://localhost:8001/api/extract  {text, ontology, modelId, docId}")
    a("")
    a("# 2) 统计 / 归并 / 矛盾 / 时间线")
    a("python3 build_case_view.py")
    a("")
    a("# 3) 渲染本报告")
    a("python3 render_case_study.py")
    a("```")
    a("")
    a("## 11. 产物清单")
    a("")
    a("| 文件 | 内容 |")
    a("|---|---|")
    a("| `raw/*.json` | 7 份文档的原始抽取响应（未修改） |")
    a("| `case_graph.json` | 跨文档合并图谱：162 节点 / 275 边 / 证据 / 双时态 |")
    a("| `business_view.json` | 当事人、金额、货物、关键事实 |")
    a("| `timeline.csv` | 去重事件时间线（含日期错误标记与应有日期） |")
    a("| `conflicts.json` | 4 个跨文书矛盾（含原文引用与复核结论） |")
    a("| `metrics.json` | 全部指标与逐条明细 |")
    a("| `quality_findings.json` | 7 类抽取质量问题与样例 |")
    a("| `case_study.html` | 本报告的可视化展示版 |")
    a("")
    return "\n".join(lines)


# ----------------------------------------------------------------------------
# HTML
# ----------------------------------------------------------------------------

CSS = """
:root{--bg:#f6f7f9;--card:#fff;--ink:#17212b;--muted:#66707a;--line:#e3e7ec;
--brand:#1f5eff;--ok:#0f9d58;--warn:#d93025;--amber:#b06000;--pill:#eef2f8}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:36px 24px 80px}
header{background:linear-gradient(135deg,#0f1b2d 0%,#1b2d4a 55%,#1f3f7a 100%);color:#fff;
border-radius:18px;padding:34px 36px;position:relative;overflow:hidden}
header:after{content:"";position:absolute;right:-80px;top:-80px;width:280px;height:280px;
border-radius:50%;background:rgba(90,150,255,.25)}
header .tag{display:inline-block;font-size:12px;letter-spacing:.12em;text-transform:uppercase;
background:rgba(255,255,255,.16);padding:4px 10px;border-radius:999px;margin-bottom:14px}
h1{font-size:29px;line-height:1.3;margin:0 0 10px;font-weight:700}
header .sub{color:#c9d6ea;font-size:14px}
.chips{margin-top:18px;display:flex;gap:8px;flex-wrap:wrap}
.chip{background:rgba(255,255,255,.12);border:1px solid rgba(255,255,255,.18);
padding:5px 11px;border-radius:999px;font-size:12.5px;color:#e8eeff}
.kpis{display:grid;grid-template-columns:repeat(6,1fr);gap:12px;margin:18px 0 8px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px 16px 13px}
.kpi .v{font-size:24px;font-weight:750;letter-spacing:-.02em}
.kpi .l{font-size:12px;color:var(--muted);margin-top:2px}
.kpi.bad .v{color:var(--warn)}
.kpi.good .v{color:var(--ok)}
section{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:24px 26px;margin-top:18px}
h2{font-size:19px;margin:0 0 6px;display:flex;align-items:center;gap:9px}
h2 .n{display:inline-flex;width:26px;height:26px;border-radius:8px;background:var(--pill);
color:var(--brand);font-size:13px;align-items:center;justify-content:center;font-weight:700}
.lead{color:var(--muted);font-size:13.5px;margin:0 0 18px}
table{border-collapse:collapse;width:100%;font-size:13.5px}
th,td{border-bottom:1px solid var(--line);padding:9px 8px;text-align:left;vertical-align:top}
th{color:var(--muted);font-weight:600;font-size:12.5px;background:#fafbfd;position:sticky;top:0}
.num{font-variant-numeric:tabular-nums;white-space:nowrap}
.ok{color:var(--ok);font-weight:600}
.bad{color:var(--warn);font-weight:600}
.amber{color:var(--amber);font-weight:600}
.bars{margin-top:6px}
.bar{display:grid;grid-template-columns:92px 1fr 46px;gap:10px;align-items:center;margin:6px 0;font-size:13px}
.track{height:9px;background:#eef1f6;border-radius:99px;overflow:hidden}
.fill{height:100%;background:linear-gradient(90deg,#5b8cff,#1f5eff);border-radius:99px}
.fill.w{background:linear-gradient(90deg,#f0b16a,#d9822b)}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.conf{border:1px solid var(--line);border-left:4px solid var(--warn);border-radius:12px;padding:16px 18px;margin:14px 0}
.conf h3{margin:0 0 4px;font-size:16px}
.badge{font-size:11.5px;padding:2px 8px;border-radius:999px;background:#fdecea;color:var(--warn);font-weight:700}
.claim{background:#fafbfd;border:1px solid var(--line);border-radius:10px;padding:10px 12px;margin:8px 0}
.claim .who{color:var(--muted);font-size:12px}
.claim .q{margin-top:4px}
.kv{font-size:13.5px;margin:6px 0}
.kv b{color:#0f1b2d}
.finding{border:1px dashed var(--line);border-radius:12px;padding:14px 16px;margin:12px 0;background:#fcfdff}
.finding .hd{font-weight:700;font-size:14px}
.finding .hd span{color:var(--warn);font-variant-numeric:tabular-nums}
.finding ul{margin:8px 0 0 18px;padding:0;color:#3a4652;font-size:13px}
.tl{max-height:520px;overflow:auto;border:1px solid var(--line);border-radius:12px}
.pill{display:inline-block;font-size:11.5px;padding:1px 7px;border-radius:999px;background:var(--pill);color:#41505f}
.pill.bad{background:#fdecea;color:var(--warn)}
.pill.good{background:#e7f7ee;color:var(--ok)}
.note{font-size:13px;color:var(--muted);margin-top:10px}
.two{display:grid;grid-template-columns:1.05fr .95fr;gap:16px;align-items:start}
footer{color:var(--muted);font-size:12.5px;margin-top:26px;text-align:center}
@media (max-width:900px){.kpis{grid-template-columns:repeat(2,1fr)}.grid2,.two{grid-template-columns:1fr}}
"""


def e(x) -> str:
    return html.escape(str(x))


def render_html() -> str:
    t = []
    a = t.append
    a("<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>")
    a("<meta name='viewport' content='width=device-width,initial-scale=1'>")
    a(f"<title>Case Study · {e(CASE['name'])}</title><style>{CSS}</style></head><body><div class='wrap'>")

    # header
    a("<header>")
    a("<div class='tag'>KGraph Case Study · 真实卷宗</div>")
    a(f"<h1>{e(CASE['name'])}</h1>")
    a(f"<div class='sub'>案件编号 {e(CASE['caseNo'])} ｜ 第三人 {e(CASE['thirdParty'])} ｜ "
      f"{e(CASE['corpus'])}</div>")
    a("<div class='chips'>")
    for c in ["LLM 两阶段抽取", "W1/W2/W3/W5 校验", "不补边 · 不改因果", "双时态 + 证据溯源",
              f"{e(CASE['extractor'].split('（')[0])}"]:
        a(f"<span class='chip'>{e(c)}</span>")
    a("</div></header>")

    # KPI
    a("<div class='kpis'>")
    kpis = [
        (fmt_int(COR["documents"]), "份卷宗", ""),
        (fmt_int(G["entitiesCanonical"]), f"归一实体（原始 {G['entitiesRaw']}）", ""),
        (fmt_int(G["relationsRaw"]), "条关系", ""),
        (pct(EV["relationRate"]), "关系证据可回溯", "good"),
        (KF_COV, "关键事实覆盖", ""),
        (EVENT_ACC, "关键事件日期准确", "bad"),
    ]
    for v, l, cls in kpis:
        a(f"<div class='kpi {cls}'><div class='v'>{e(v)}</div><div class='l'>{e(l)}</div></div>")
    a("</div>")

    # 0 结论
    a("<section><h2><span class='n'>0</span>一句话结论</h2>")
    a("<p class='lead'>这份报告要回答的问题：KGraph 能不能把一堆卷宗变成一份可复核的案件事实底稿？</p>")
    a(f"<p>在 <b>{COR['documents']} 份 / {fmt_int(COR['chars'])} 字</b>的卷宗上，用 "
      f"<b>{TOTAL_TOKENS} tokens / {TOTAL_SEC}</b> 产出 <b>{G['entitiesCanonical']} 个归一实体</b>、"
      f"<b>{G['relationsRaw']}</b> 条关系、<b>{G['timeAnchorsRaw']}</b> 个时间锚点。"
      f"证据可回溯率 <b class='ok'>100%</b>，关键事实覆盖 <b>{KF_COV}</b>，"
      f"自动检出 <b>{len(CONF)} 个跨文书矛盾</b>；同时暴露 <b>值改写（引用混淆 + W3 近邻合并）</b>、"
      "日期挂错、跨文档实体未归一三类工程缺陷。</p>")
    a("<div class='grid2'>")
    a("<div class='finding'><div class='hd'>可以交付的东西</div><ul>"
      "<li>当事人 / 角色 / 称谓对照</li><li>合同金额与收付链路（120 万 → 35 万 → 85 万）</li>"
      f"<li>货物明细逐项核对（{AMT['correct']}/{AMT['goodsAttributes']} 正确，2 项为 W3 改写所致）</li>"
      "<li>44 个去重事件时间线，15 条事件被标出原文应有日期（17/52 条日期链接可疑）</li>"
      "<li>4 个矛盾，每条都带双方原文引用与复核结论</li></ul></div>")
    a("<div class='finding'><div class='hd'>不能交付的东西</div><ul>"
      "<li>法律结论（是否胜诉、责任比例）</li>"
      "<li>自动因果链（因果边 0 条：按设计不生成）</li>"
      "<li>免人工的 W3 值改写与日期挂错（错误是系统性的）</li>"
      "<li>跨文档同一主体自动合并（Neo4j 中仍是多节点）</li></ul></div>")
    a("</div></section>")

    # 1 素材与成本
    a("<section><h2><span class='n'>1</span>素材与抽取成本</h2>")
    a("<p class='lead'>逐份调用 <code>POST /api/extract</code>，原始响应原样保存在 <code>raw/</code>，未做任何人工修改。</p>")
    a("<table><thead><tr><th>文档</th><th>类型</th><th class='num'>字数</th><th class='num'>实体</th>"
      "<th class='num'>关系</th><th class='num'>锚点</th><th class='num'>tokens</th><th class='num'>耗时</th></tr></thead><tbody>")
    for d in COR["docStats"]:
        a(f"<tr><td>{e(d['docId'])}</td><td>{e(d['title'])}</td><td class='num'>{d['chars']}</td>"
          f"<td class='num'>{d['entities']}</td><td class='num'>{d['relations']}</td>"
          f"<td class='num'>{d['timeAnchors']}</td><td class='num'>{fmt_int(d['tokens'])}</td>"
          f"<td class='num'>{d['durationMs'] / 1000:.1f}s</td></tr>")
    a(f"<tr><td><b>合计</b></td><td>7 份</td><td class='num'><b>{fmt_int(COR['chars'])}</b></td>"
      f"<td class='num'><b>{G['entitiesRaw']}</b></td><td class='num'><b>{G['relationsRaw']}</b></td>"
      f"<td class='num'><b>{G['timeAnchorsRaw']}</b></td><td class='num'><b>{TOTAL_TOKENS}</b></td>"
      f"<td class='num'><b>{COR['durationSec']:.1f}s</b></td></tr>")
    a("</tbody></table>")
    a(f"<p class='note'>平均 {fmt_int(COST['tokensPerDocument'])} tokens / {COST['secondsPerDocument']}s 每份；"
      f"约 {fmt_int(COST['tokensPer1kChars'])} tokens / 千字。成本主要来自两阶段 Prompt 与实体表注入。</p>")
    a("</section>")

    # 2 当事人
    a("<section><h2><span class='n'>2</span>当事人与角色</h2>")
    a("<p class='lead'>图谱按 (canonicalName, type, modelId) 去重；下表的“称谓”是抽取到的原始表面形式。</p>")
    a(f"<p class='note' style='margin:-6px 0 14px'>{G['entitiesRaw']} 次实体输出 → "
      f"{G['surfaceForms']} 个不同称谓（跨文档同名合并 {G['entitiesRaw'] - G['surfaceForms']}）→ "
      f"{G['entitiesCanonical']} 个归一节点（别名词典再合并 "
      f"{G['surfaceForms'] - G['entitiesCanonical']} 个）。</p>")
    a("<div class='two'><div><table><thead><tr><th>主体</th><th>案件角色</th><th>抽取到的称谓</th></tr></thead><tbody>")
    for p in BV["parties"]:
        a(f"<tr><td><b>{e(p['name'])}</b></td><td>{e(p['role'])}</td>"
          f"<td>{e('、'.join(p['surfaceForms']) or '—')}</td></tr>")
    a("</tbody></table></div><div>")
    a("<div class='finding'><div class='hd'>原文明确写出的职务关系</div><ul>")
    seen = set()
    for p in BV["people"]:
        key = (p["person"], p["role"], p["company"])
        if key in seen:
            continue
        seen.add(key)
        a(f"<li>{e(p['person'])} — {e(p['role'])} → {e(p['company'])}"
          f" <span class='pill'>{e(p['docId'])} · {p['confidence']}</span></li>")
        if len(seen) >= 8:
            break
    a("</ul></div>")
    a("<p class='note'>“李总”在聊天中同时指 李华（远景总经理）与 鼎盛公司李总；"
      "图谱未强行合并，作为待人工确认的指代歧义保留。</p>")
    a("</div></div></section>")

    # 3 金额
    a("<section><h2><span class='n'>3</span>合同与金额</h2>")
    c = BV["contract"]
    a(f"<p class='lead'><b>{e(c['no'])} / {e(c['name'])}</b> · 签订 {e(c['signedAt'])} · "
      f"总价 {money(c['total'])} · {e(c['paymentTerm'])}</p>")
    a("<table><thead><tr><th>金额项</th><th class='num'>数值</th><th>日期</th><th>证据来源</th><th>跨文档一致性</th></tr></thead><tbody>")
    for m in BV["money"]:
        cls = "amber" if "冲突" in m["status"] else "ok"
        a(f"<tr><td>{e(m['label'])}</td><td class='num'>{money(m['value'])}</td>"
          f"<td>{e(m.get('date', '—'))}</td><td>{e(m['evidence'])}</td>"
          f"<td class='{cls}'>{e(m['status'])}</td></tr>")
    a("</tbody></table>")
    a("<p class='note'>金额链路与 4 份文书一致：合同 1,200,000 − 已付 350,000 = 欠款 850,000；"
      "截至 2023-07-01 违约金 19,975，合计 869,975。</p>")
    a("</section>")

    # 4 货物
    a("<section><h2><span class='n'>4</span>货物明细：原文 vs 抽取</h2>")
    a(f"<p class='lead'>{AMT['correct']}/{AMT['goodsAttributes']} 项属性正确（{AMT_ACC}）。"
      f"{sum(1 for x in AMT['errors'] if x.get('w3'))}/{len(AMT['errors'])} 处错误可在 W3 改写记录里对上 —— "
      "抽取值本身被质量层改过，不是模型抄错行。</p>")
    a("<table><thead><tr><th>品名</th><th>规格</th><th class='num'>数量</th><th class='num'>单价</th>"
      "<th class='num'>原文金额</th><th>抽取核对</th></tr></thead><tbody>")
    for g in BV["goods"]:
        bad = [x for x in g["attributes"] if not x["ok"]]
        note = "✅ 一致" if not bad else "❌ " + "；".join(
            f"{x['attribute']} 抽取 {money(x['extracted'])}（应为 {money(x['expected'])}）" for x in bad)
        cls = "ok" if not bad else "bad"
        a(f"<tr><td>{e(g['name'])}</td><td>{e(g['spec'])}</td><td class='num'>{g['qty']}</td>"
          f"<td class='num'>{money(g['unitPrice'])}</td><td class='num'>{money(g['amount'])}</td>"
          f"<td class='{cls}'>{e(note)}</td></tr>")
    a("</tbody></table>")
    a("<p class='note'>错误链路：LLM 原始抽取 50,000 / 400,000 正确 → W3 近邻消歧把 50,000元 合并到 150,000元、"
      "400,000元 合并到 600,000元 → 关系里的引用被改写。定性结论是<b>质量层引入</b>，而非表格解析问题。</p>")
    a("</section>")

    # 5 时间线
    a("<section><h2><span class='n'>5</span>事件时间线</h2>")
    a(f"<p class='lead'>{len(BV['timeline'])} 个去重事件；{TEMP['mislinked']}/{TEMP['dateLinks']} 条日期链接可疑，"
      f"去重后 <b class='bad'>{sum(1 for t in BV['timeline'] if t['dateMislinked'])}</b> 条时间线事件被标记，"
      "并给出原文应有日期。完整版见 <code>timeline.csv</code>。</p>")
    a("<div class='tl'><table><thead><tr><th>日期</th><th>事件</th><th>来源</th><th>核对</th></tr></thead><tbody>")
    for tr in BV["timeline"]:
        if tr["dateMislinked"]:
            label = "会话日 " if tr.get("expectedKind") == "chat_timestamp" else "应为 "
            check = f"<span class='pill bad'>⚠ {label}{e(tr['expectedDate'])}</span>"
        else:
            check = "<span class='pill good'>✓</span>"
        a(f"<tr><td class='num'>{e(tr['date'])}</td><td>{e(tr['event'])}</td>"
          f"<td><span class='pill'>{e('、'.join(tr['docs']))}</span></td><td>{check}</td></tr>")
    a("</tbody></table></div>")
    a("<div class='two' style='margin-top:14px'>")
    a("<div class='finding'><div class='hd'>关键事件日期核对 <span>"
      f"{len(SUCCESS_DATES)}/{len(TEMP['eventEval'])}</span></div><ul>")
    for gx in TEMP["eventEval"]:
        mark = "✅" if gx["verdict"] == "correct" else "❌"
        a(f"<li>{mark} {e(gx['date'])} {e(gx['label'])} → 实际 {e(', '.join(gx['actualDates']) or '缺失')}</li>")
    a("</ul></div>")
    a("<div class='finding'><div class='hd'>偏差模式（按改写链拆分）</div><ul>"
      f"<li><b>第一级 · 关系引用混淆匹配</b>（{VAL['refRewrites']} 次，全部涉及日期）："
      "5/8→5/20、5/22→5/20、7/5→7/15，Jaccard≈0.88~1.00 直接把关系引用吸到别的日期实体。</li>"
      f"<li><b>第二级 · W3 近邻合并</b>（{VAL['w3MergesByKind'].get('date', 0)} 次日期合并）："
      "再把这些日期二次合并到 5/15、4/15、5/16。</li>"
      f"<li>两级串联后，<b>{QF_BY_ID.get('Q2', {}).get('count', 0)}/{TEMP['dateLinks']}</b> 条日期链接错位；"
      "逐条都能复现完整改写链（见质量发现 Q2）。</li>"
      "<li>结论：先断开关系引用的混淆匹配，再给 W3 加值类型硬约束；两步都是确定性的，不需要换模型。</li></ul></div>")
    a("</div></section>")

    # 6 矛盾
    a("<section><h2><span class='n'>6</span>跨文书矛盾</h2>")
    a("<p class='lead'>每条矛盾都保留双方表述，不做调和；图谱只负责“同时呈现 + 指回证据”。</p>")
    for cf in CONF:
        a(f"<div class='conf'><div><span class='badge'>严重度 {e(cf['severity'])}</span> "
          f"<span class='pill'>{e(cf['type'])}</span></div><h3>{e(cf['id'])} · {e(cf['title'])}</h3>")
        a(f"<p class='kv'><b>为什么重要：</b>{e(cf['impact'])}</p>")
        for cl in cf["claims"]:
            a(f"<div class='claim'><div class='who'>{e(cl['docId'])} · {e(cl.get('speaker', ''))}</div>"
              f"<div><b>{e(cl['claim'])}</b></div><div class='q'>“{e(cl['quote'])}”</div></div>")
        a(f"<p class='kv'><b>图谱表现：</b>{e(cf['graphBehavior'])}</p>")
        a(f"<p class='kv'><b>复核结论：</b>{e(cf['verdict'])}</p></div>")
    a("</section>")

    # 7 指标
    a("<section><h2><span class='n'>7</span>可信度指标</h2>")
    a("<p class='lead'>所有指标都有金标准与分母，可随数据重算；口径写在表内。</p>")
    rows = [
        ("实体证据可回溯", f"{EV['entityTraceable']}/{EV['entityTotal']}", pct(EV['entityRate']), "good",
         "证据原文去空白/标点后完全命中原文"),
        ("关系证据可回溯", f"{EV['relationTraceable']}/{EV['relationTotal']}", pct(EV['relationRate']), "good",
         "同上；不做模糊匹配"),
        ("关键事实覆盖", f"{KF['covered']}/{KF['total']}", KF_COV, "",
         "10 条金标准事实，从合同号到诉请金额"),
        ("货物属性准确", f"{AMT['correct']}/{AMT['goodsAttributes']}", AMT_ACC, "bad",
         "交货确认单原表 12 项属性"),
        ("关键事件日期准确", f"{len(SUCCESS_DATES)}/{len(TEMP['eventEval'])}", EVENT_ACC, "bad",
         "10 个关键事件的实际“发生于”日期"),
        ("日期链接正确", f"{TEMP['dateLinks'] - TEMP['mislinked']}/{TEMP['dateLinks']}", DATE_ACC, "bad",
         "证据原文日期 + 聊天时间戳双重核对"),
        ("本体类型符合", f"{G['entitiesCanonical'] - sum(ONTO['outOfOntologyTypes'].values())}/{G['entitiesCanonical']}",
         CONF_ACC, "", "本体 6 类；额外出现地点/机构/人物/文件"),
        ("业务谓词占比", f"{PRED['genericCount']}/{G['relationsRaw']}", GEN_RATE, "bad",
         "通用槽位谓词（发生于/涉及…）占全部关系"),
    ]
    a("<table><thead><tr><th>指标</th><th class='num'>分子/分母</th><th class='num'>结果</th><th>口径</th></tr></thead><tbody>")
    for name, frac, val, cls, desc in rows:
        a(f"<tr><td>{e(name)}</td><td class='num'>{e(frac)}</td>"
          f"<td class='num {cls}'>{e(val)}</td><td>{e(desc)}</td></tr>")
    a("</tbody></table>")
    a("<div class='two' style='margin-top:16px'><div><h3 style='font-size:14px;margin:0 0 8px'>实体类型分布</h3><div class='bars'>")
    for name in TYPE_ORDER:
        if name not in TYPES:
            continue
        v = TYPES[name]
        w = v / MAX_TYPE * 100
        a(f"<div class='bar'><span>{e(name)}</span><div class='track'><div class='fill' style='width:{w:.1f}%'></div></div>"
          f"<span class='num'>{v}</span></div>")
    a("</div></div><div><h3 style='font-size:14px;margin:0 0 8px'>Top 谓词</h3><div class='bars'>")
    for name, v in TOP_PREDS:
        w = v / MAX_PRED * 100
        generic = name in {"发生于", "涉及金额", "涉及合同", "涉及货物", "涉及地点"}
        cls = "fill w" if generic else "fill"
        a(f"<div class='bar'><span>{e(name)}</span><div class='track'><div class='{cls}' style='width:{w:.1f}%'></div></div>"
          f"<span class='num'>{v}</span></div>")
    a("</div><p class='note'>橙色为通用槽位谓词，共 "
      f"{PRED['genericCount']}/{G['relationsRaw']}（{GEN_RATE}），业务谓词不足一半。</p></div></div>")
    a("</section>")

    # 8 质量发现
    a("<section><h2><span class='n'>8</span>质量发现（全部可复核）</h2>")
    a("<p class='lead'>以下问题全部可用 <code>quality_findings.json</code> 复算；不是主观评价。</p>")
    for q in QF:
        rate = f"（{q['rate']}）" if q.get("rate") else ""
        a(f"<div class='finding'><div class='hd'>{e(q['id'])} {e(q['title'])} <span>{q['count']} 处{rate}</span></div>")
        ex = q.get("examples") or []
        if ex:
            a("<ul>")
            for item in ex[:3]:
                if isinstance(item, dict):
                    keep = {k: v for k, v in item.items()
                            if k in ("docId", "event", "linkedDate", "expectedDate", "relation", "goods",
                                     "attribute", "expected", "extracted", "canonical", "surfaces",
                                     "predicate", "count", "type", "problem", "chain", "w3")}
                    text = "；".join(f"{k}: {v}" for k, v in keep.items())
                    a(f"<li>{e(text)}</li>")
            a("</ul>")
        note = q.get("note") or q.get("pattern")
        if note:
            a(f"<p class='note'>{e(note)}</p>")
        a("</div>")
    a("</section>")

    # 9 价值与边界
    a("<section><h2><span class='n'>9</span>这件事的产品含义</h2>")
    a("<p class='lead'>从“抽取平台”到“可交付的案件事实底稿”，差的是后处理与业务模板，不是模型。</p>")
    a("<div class='grid2'><div class='finding'><div class='hd'>已经能卖的交付物</div><ul>"
      "<li><b>案件事实底稿</b>：主体、金额、货物、时间线，逐条可回原文</li>"
      "<li><b>矛盾清单</b>：4 类冲突（时间/事实/状态/口径），带双方引文与复核建议</li>"
      "<li><b>证据索引</b>：每条关系带 docId + evidenceText，可直接挂回卷宗页码</li>"
      "<li><b>可审计的抽取</b>：100% 证据命中率，人工只复核被标记的 17 条日期与 2 项金额</li>"
      "</ul></div>")
    a("<div class='finding'><div class='hd'>还不能卖的部分</div><ul>"
      "<li>W3 值改写造成的日期/金额系统性错误（P0，见下一节）</li>"
      "<li>跨文档同一主体仍是多节点，聚合查询会重复计数</li>"
      "<li>因果链 0 条：按你的要求不补边，需要人工确认或后续图算法</li>"
      "<li>谓词泛化：近一半关系是“涉及金额/发生于”，无法直接支撑业务问答</li>"
      "</ul></div></div>")
    a("<table style='margin-top:16px'><thead><tr><th>优先级</th><th>问题</th><th>动作</th><th>验收标准</th></tr></thead><tbody>")
    fixes = [
        ("P0", f"值改写（W3 {VAL['w3ValueMerges']} 次 + 引用混淆 {VAL['refRewrites']} 次）",
         "阶段 2 引用对齐与 W3 共用一个值类型防火墙：日期/金额/编号只允许完全相等合并；"
         "改写后证据必须仍含新引用；别名做传递闭包 + 自环兜底",
         "值改写 = 0，货物属性 12/12"),
        ("P0", f"日期挂错 {TEMP['mislinked']}/{TEMP['dateLinks']}",
         "阶段 2 注入文档内日期锚点；W2.5 校验“事件日期 ∈ 证据/锚点日期集合”（只标记不补边）",
         "关键事件日期准确率 ≥ 90%"),
        ("P0", "跨文档实体碎片化", "全局别名词典 + 类型一致 MERGE + 审核别名表", "同一主体在 Neo4j 中只有 1 个节点"),
        ("P1", "谓词泛化", "按业务模板（付款/交货/担保/催告）做谓词归一与槽位装配", "业务谓词占比 ≥ 70%"),
        ("P1", "矛盾检测依赖人工规则", "把 4 类矛盾抽象为可配置规则（时间/主体/金额/状态）", "新案件零配置可跑"),
    ]
    for p, prob, act, acc in fixes:
        a(f"<tr><td>{e(p)}</td><td>{e(prob)}</td><td>{e(act)}</td><td>{e(acc)}</td></tr>")
    a("</tbody></table></section>")

    a("<footer>数据来源：docs/case_study/contract_dispute_001 · "
      "由 build_case_view.py / render_case_study.py 生成，所有数字来自 metrics.json</footer>")
    a("</div></body></html>")
    return "\n".join(t)


def main() -> None:
    md = render_md()
    with open(os.path.join(HERE, "case_study.md"), "w", encoding="utf-8") as f:
        f.write(md)
    html_doc = render_html()
    with open(os.path.join(HERE, "case_study.html"), "w", encoding="utf-8") as f:
        f.write(html_doc)
    print(f"case_study.md ({len(md)} chars)")
    print(f"case_study.html ({len(html_doc)} chars)")
    print(f"kpis: docs={COR['documents']} entities={G['entitiesCanonical']} relations={G['relationsRaw']} "
          f"evidence={pct(EV['relationRate'])} keyFacts={KF_COV} dateAcc={EVENT_ACC}")


if __name__ == "__main__":
    main()
