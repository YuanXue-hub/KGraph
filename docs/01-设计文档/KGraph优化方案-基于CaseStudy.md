# KGraph 优化方案（基于 Case Study 真实缺陷）

> 输入：`docs/02-数据与案例/case_study/contract_dispute_001/`（7 份卷宗、176,596 tokens、698s 真实抽取结果）
> 原则：**不补边、不改因果、不改写原文字面值**；所有优化只做「确定性校验 + 显式映射 + 可审计标记」。
> 全部数字可由 `python3 build_case_view.py` 重算，见 `metrics.json` / `quality_findings.json`。

---

## 0. 结论先行

Case Study 暴露的不是「模型不够强」，而是**后处理层把正确结果改错了**：

| # | 缺陷 | 真实数据 | 根因（确定，非推测） |
|---|------|---------|---------------------|
| 1 | 日期/金额被换掉 | 22 次近邻合并中 **16 次涉及日期/金额**；货物金额 10/12 | `extraction_service._parse_relations` 的「名称包含 / Jaccard≥0.80」引用对齐 + `extraction_validator.validate_w3_entity_dedup` 的字符集相似度 |
| 2 | 17/52 条日期链接错位 | 关键事件日期准确率 **60%** | 两级改写串联：**13 条**先被引用对齐改写、再被 W3 二次改写；**4 条**单次 W3；**0 条**是模型乱猜 |
| 3 | 改写不可追溯 | 3 条非传递别名链、1 条 W3 后自环 | 别名映射是普通 dict（后写覆盖、非传递），改写无审计字段 |
| 4 | 跨文档同一主体多节点 | 202 次输出 → 171 表面形式 → 162 节点 | 只有文档内消歧，没有跨文档别名词典 |
| 5 | 谓词泛化 | 「发生于/涉及金额/…」137/275（**49.8%**） | 无业务谓词闭集与槽位模板 |
| 6 | 类型漂移 | 13/162 实体落在本体外 | Prompt 软约束，无闭集校验 |
| 7 | 分层接口不可用 | `_rebuild_stage1` 必抛 `ValidationError` | 仍用已删除字段 `mention/span/expr`，schema 已改为 `evidenceText` |

**优先级判断**：1→2→3 是一条因果链，修好第 1 项即可让 2 从 17 条降到 4 条、3 从 2/2 降到 0；
第 4 项决定业务可用性；5/6 决定「能不能直接用于问答/核赔」；7 只需半天。

**测试问题清单**：本轮实测发现 16 个产品问题（T1–T16，见 §1.4）、7 个测试方法自身的问题（M1–M7，见 §1.5）；
实际执行的验证与测试覆盖缺口见附录 A。

---

## 1. 缺陷证据（可直接复算）

### 1.1 W3 值改写

```
03_交货确认单  amount  50,000元   => 150,000元    sim 0.93
03_交货确认单  amount  400,000元  => 600,000元    sim 0.88
06_对账单      amount  850,000.00元 => 350,000.00元  sim 0.91
06_对账单      amount  19,975.00元 => 869,975.00元  sim 0.86
04_催款函      date    2023年6月15日 => 2023年5月16日   sim 1.00
05_微信聊天记录 date    2023年7月15日 => 2023年5月15日   sim 0.90
```

`is_date_like`/`is_amount_like` 分类后：**date 9 次 / amount 7 次 / 纯名称 6 次**。
日期只差一个数字时字符集合完全相同（`2023年5月16日` vs `2023年5月15日` → Jaccard = 1.00），
这解释了为什么「相似度阈值 0.85」在数值类实体上等于没有阈值。

### 1.2 关系引用混淆匹配（第二处同类缺陷）

```
05_微信聊天记录  REL_NAME_JACCARD_MATCHED  2023年5月8日  → 2023年5月20日  (0.88)
05_微信聊天记录  REL_NAME_JACCARD_MATCHED  2023年5月22日 → 2023年5月20日  (1.00)
05_微信聊天记录  REL_NAME_JACCARD_MATCHED  2023年7月5日  → 2023年7月15日  (0.89)
00_案件说明      REL_NAME_SUBSTRING_MATCHED 交货确认单 → 上海远景贸易有限公司签署交货确认单（事件）
```

共 **10 次**，全部是日期；随后被 W3 二次改写，形成完整链条：

```
5/8  --ref--> 5/20 --w3--> 5/15
5/22 --ref--> 5/20 --w3--> 5/15
7/5  --ref--> 7/15 --w3--> 5/15
```

### 1.3 其他可量化缺口

| 项 | 基线 | 位置 |
|---|---|---|
| 证据可回溯（实体/关系） | 202/202、275/275 | `evidence` |
| 关键事实覆盖 | 9/10 | `keyFacts` |
| 货物属性正确 | 10/12（2 项错因均为 W3） | `amounts` |
| 类型本体符合 | 149/162（91.98%） | `ontology` |
| 跨文档碎片化 | 9 组表面形式未归一 | `Q5` |
| 通用谓词占比 | 49.8% | `predicates` |
| 低置信关系 | 4/275 | `Q7` |
| 非传递别名链 | 3 条（04：6/15→5/16→5/15→4/15 等） | `validator.nonTransitiveChains` |
| W3 后自环 | 1 条（04 条款实体） | `validator.selfLoopAfterW3` |
| 跨文书矛盾 | 4 个（时间/质量/担保/违约金起算） | `conflicts` |

### 1.4 测试中发现的产品问题（按发现顺序）

> 每条都注明「在哪份文档/哪条数据上复现」以及「用什么方式确认」，避免把猜测写成结论。

| # | 问题 | 现场证据 | 确认方式 | 影响 |
|---|---|---|---|---|
| T1 | W3 把只差数字的日期/金额当成同一实体 | 03：`50,000元→150,000元`、`400,000元→600,000元`；06：`850,000→350,000`、`19,975→869,975`；04：`6月15日→5月16日`（sim=1.00） | 从 `raw/*.json` 的 `qualityReport` 逐条还原 loser→winner | 货物金额 10/12、日期错挂 |
| T2 | 关系引用对齐用「名称包含 / Jaccard≥0.80」改写值类字符串 | 05：`2023年5月8日→2023年5月20日`（0.88）、`5月22日→5月20日`（1.00）、`7月5日→7月15日`（0.89）；00：`交货确认单→…签署交货确认单（事件）` | 统计 `REL_NAME_JACCARD_MATCHED` / `REL_NAME_SUBSTRING_MATCHED` | 10 次改写，全部涉及日期 |
| T3 | 两级改写串联，导致「模型抽对了也显示错」 | 17/52 条日期错挂全部可复现：13 条为「引用混淆→W3」，4 条为单次 W3，无法归因 0 条 | `rewrite_steps()` 按真实执行顺序复现改写链 | 关键事件日期准确率仅 60% |
| T4 | 别名映射非传递 + 同一 loser 多个 winner（后写覆盖） | 04 出现 `6/15→5/16→5/15→4/15`、`5/20→5/15→4/15`、`5/16→5/15→4/15` 三条链；W3 记录里 `6/15` 同时映射到 `4/15`、`5/15`、`5/16` | `validator.nonTransitiveChains` | 同一日期可能被改到三个不同终点，不可预测 |
| T5 | W3 之后没有自环兜底 | 04：`电子产品买卖合同第二条第三款 --属于--> 电子产品买卖合同第二条第三款` | `validator.selfLoopAfterW3` | 1 条无效边入库 |
| T6 | 事件名合并不受约束，论元归属被改 | 01：事件「支付剩余货款 850,000」被挂上「首付款 350,000」（两事件名 sim=0.91） | `Q1` 抽样核对 | 金额与事件的对应关系失真 |
| T7 | 阶段 2 Prompt 不注入阶段 1 时间锚点 | `build_relation_messages()` 无锚点参数；`extract_relations()` 只传实体表 | 读代码 + 逐份 Prompt 对照 | 本批数据模型仍写对日期，但长文档/多日期场景无约束，属**潜在风险** |
| T8 | 证据偏移（span）恒为空，前端无法高亮 | `_to_api_payload` 中 `span=None`、`evidenceSpans=[]`；`validate_w1_spans` 只校验已弃用的 span | 读代码 + 响应字段检查 | 证据只能看文本，不能定位到原文坐标 |
| T9 | W1 不校验 `evidenceText` 是否真在原文 | `validate_w1_spans` 只在 span 存在时校验越界 | 读代码 | 本批 202/202、275/275 命中；但校验墙并未兜住，属**潜在风险** |
| T10 | 跨文档同一主体多节点 | `华盛公司` 与 `北京华盛科技有限公司` 在 9 组碎片中；171 表面形式 → 162 节点 | `Q5` + `business_view.parties` | 聚合查询重复计数 |
| T11 | 类型漂移 | 13/162 落在本体外（地点 6、机构 4、人物 2、文件 1） | `Q4` | 前端按类型过滤失效 |
| T12 | 谓词泛化 | 「发生于/涉及金额/涉及合同/涉及货物/涉及地点」137/275（49.8%），distinct 99 | `Q6` + `predicates.top` | 无法直接支撑业务问答 |
| T13 | 分层接口不可用：`_rebuild_stage1` 用已删除字段 | 实跑 `ExtractedEntity(mention=..., span=...)` → `ValidationError: evidenceText Field required`；`TimeAnchor(expr=...)` 同样报错 | `python3 -c` 直接构造复现 | `/api/extract/relations` 分层接口不可用 |
| T14 | Case Study 绕过 Java 编排 | 7 份文档均无 `extraction_task` 记录；token/耗时只存在于响应体 | 对照 `ExtractionTaskServiceImpl.createExtraction` 链路 | 任务列表、成本统计缺失 |
| T15 | `GraphModel.entityCount/relationCount` 口径错误 | 实为本体类型数量（`listByModelId().size()`），不是图谱节点数 | 读 `GraphModelServiceImpl` | 前端规模展示与实际不符 |
| T16 | `isBackEdge` 被查询但从未写入 | `agent_tools.py` 中 3 处 `coalesce(rel.isBackEdge,false)` 过滤；`graph_writer` 无该属性 | 全仓检索 | 永远为 false 的死过滤，误导排查 |

### 1.5 测试过程自身踩的坑（方法论问题）

> 这些不是产品缺陷，但会让结论失真；已在本轮全部修正，后续回归必须沿用修正后的口径。

| # | 踩坑 | 现象 | 修正 |
|---|---|---|---|
| M1 | 日期核对用「关键词命中」而非金标准 | 用“催款/付款”关键词判定事件日期，把「询问是否收到催款函」（实际 6/20）误标为错 | 改为逐条人工金标准（文档 + 事件名片段 + 原文日期），最终 10 条关键事件 |
| M2 | 聊天记录没有显式日期 | 第一版把 05 的对话事件全判为错 | 引入 `【时间戳】` 头匹配，`expectedKind=chat_timestamp`，报告标注「会话日」 |
| M3 | 中文日期格式不一致 | `2023 年 6 月 16 日` vs `2023-06-16` 导致关键事实匹配失败 | 新增 `iso_text()` 统一成 ISO 后再比对 |
| M4 | HTML 未闭合未被发现 | 嵌套 `<b>` 导致 `xmllint` 报 `Opening and ending tag mismatch` | 渲染后跑 HTMLParser 栈校验；`xmllint` 对 `section/header` 的告警需过滤，不能当作错误 |
| M5 | 报告数字手写导致漂移 | 修改统计口径后正文数字与 `metrics.json` 不一致 | 报告全部由 JSON 渲染，不手写统计值 |
| M6 | 单测固化了错误行为 | `test_near_duplicate_rewrites_relation_but_keeps_both_nodes` 断言「近似合并 + 改写引用」是正确行为 | 修 P0-1 时必须同步改写该用例，否则“测试全绿”会掩盖回归 |
| M7 | 归因先入为主 | 初版把货物金额错误写成「表格行串行」，未核对质量层记录 | 回查 `qualityReport` 后发现原值正确、是 W3 改写；**归因必须回到原始响应逐条比对** |

---

## 2. 根因定位（代码级）

| 文件 | 函数 | 问题 |
|---|---|---|
| `pybackend/core/extraction_service.py:238` | `_parse_relations` / `_resolve` | 第 3 级「名称包含」、第 4 级 `Jaccard≥0.80` 对**值类字符串**同样生效 |
| `pybackend/core/extraction_validator.py:220` | `_name_sim` | `max(字符集 Jaccard, SequenceMatcher)`，对只差数字的串接近 1.0 |
| `pybackend/core/extraction_validator.py:230` | `validate_w3_entity_dedup` | 无值类型白名单；`merged_aliases` 非传递、后写覆盖；改写不回查证据；改写后无自环兜底 |
| `pybackend/core/prompt_builder.py:212` | `build_relation_messages` | 未注入阶段 1 `timeAnchors`，模型无锚点可选，只能「猜」或吸附高频日期 |
| `pybackend/core/extraction_validator.py:92` | `validate_w1_spans` | 只校验 `span`（已弃用，恒空），从不校验 `evidenceText` 是否真在原文 |
| `pybackend/core/graph_writer.py:159` | `MERGE (Entity {canonicalName,type,modelId})` | 文档内已归并，跨文档无词典，`华盛公司` 与 `北京华盛科技有限公司` 仍是两节点 |
| `pybackend/api/extraction.py:222` | `_rebuild_stage1` | 仍读 `e["mention"]` / `e["span"]` / `a["expr"]`，schema 已废弃 → 必抛 `ValidationError` |

---

## 3. 优化原则与明确不做的事

**原则**

1. **原文优先**：任何实体/关系的「原文字面值」必须保留，归一结果只作为**附加字段**（`canonicalRef`），不覆盖原值。
2. **确定性优先**：能用规则判定的一律不进 LLM；LLM 只负责「抽取」，不负责「纠正」。
3. **可审计**：每一次映射/改写都要能回答「谁改的、改成什么、依据是什么、有没有被证据支撑」。
4. **宁可多节点，不可错挂**：值类实体合并的收益（少 1 个节点）远小于错挂的代价（日期/金额失真）。

**非目标（沿用既有决策）**

- 不自动补边（W3.5 事件承接 / W3.6 孤立实体补边不恢复）
- 不做因果 DAG 改写 / 不新增因果边
- 不用 LLM 二次改写抽取结果
- 不在本方案内做图算法推理（矛盾调和、责任推断）

---

## 4. P0：先止血（阻断值改写 + 补时间锚点 + 可审计）

### P0-1 值类型防火墙（两处入口一起改）

> 校验墙的完整重构设计（只标记不改写、规则清单、Issue 模型、落库与迁移）见
> [`校验墙重构设计-只标记不改写.md`](校验墙重构设计-只标记不改写.md)。
> **状态：v1 已实现**（`RULE_VERSION=2026.10-readonly-v1`，`pytest pybackend/test` 52 passed）。

**目标**：值类实体（日期/金额/数量/编号）只允许「规范化后完全相等」才合并；任何引用改写都必须被证据支撑。

**改动点 A：`extraction_service._parse_relations`**

```python
VALUE_TYPES = {"日期", "时间", "金额", "数量", "编号", "百分比", "金额区间"}

def is_value_like(name: str, etype: str | None) -> bool:
    if etype in VALUE_TYPES:
        return True
    return bool(re.search(r"\d{4}\s*[年-]\s*\d{1,2}\s*[月-]", name)
                or re.search(r"\d[\d,\.]*\s*[万元%]", name)
                or re.fullmatch(r"[A-Z]{2,}-\d{4}-\d{2,}", name))

# 第 3、4 级只对「非值类且同类型」的候选生效
if best_match and is_value_like(n, ctype):  # 值类 → 不参与包含/Jaccard
    best_match = None
```

**改动点 B：`extraction_validator.validate_w3_entity_dedup`**

```python
def _norm_value(name, etype):
    """值类实体的规范化键：日期→ISO、金额→数值、编号→去空白大写。"""
    if is_date_like(name):
        return ("DATE", norm_iso(name))
    if is_amount_like(name):
        return ("AMOUNT", f"{to_number(name):.2f}")
    return ("LITERAL", re.sub(r"\s+", "", name).upper())

# 3.2 近邻合并：
if is_value_like(ni, ti) or is_value_like(nj, tj):
    if _norm_value(ni, ti) != _norm_value(nj, tj):
        rep.add("WARNING", "W3_VALUE_NEAR_DUP_BLOCKED",
                f"值类实体禁止近邻合并：'{ni}' vs '{nj}'（sim={sim:.2f}）")
        continue          # 不写入 merged_aliases

# 名称类保留近邻合并，但要求「被合并掉的别名」在原文证据里真实出现过
if norm(loser) not in norm(evidence_text_of(loser)):
    rep.add("WARNING", "W3_ALIAS_NOT_IN_TEXT", f"别名 '{loser}' 未出现在原文，跳过合并")
    continue
```

**改动点 C：别名映射改为 union-find + 证据回查 + 自环兜底**

```python
parent: Dict[str, str] = {}
def find(x): ...
def union(loser, winner, score):
    """同组保留 score 最高者为根；冲突全部写入 rewriteAudit。"""

# 改写关系引用时逐条校验
new_subject = find(r.subject)
if new_subject != r.subject:
    if norm(new_subject) not in norm(r.evidenceText or ""):
        rep.add("WARNING", "W3_REWRITE_UNSUPPORTED_BY_EVIDENCE",
                f"改写 '{r.subject}'→'{new_subject}' 但证据句不含新引用，保留原值")
        new_subject = r.subject           # 不改写，只留审计
        r.subjectSurface = new_subject
    r.subjectCanonical = new_subject      # 建边用，原文值不丢
if r.subjectCanonical == r.objectCanonical:
    # 改写导致自环：回滚本条改写并标记，不丢关系
    rep.add("WARNING", "W3_REWRITE_SELF_LOOP_ROLLED_BACK", ...)
```

**改动点 D：审计字段**

- `QualityIssue` 增加 `detail: dict`（`loser / winner / sim / kind / reason / evidenceSupported`）
- `ExtractedRelation` 增加 `subjectSurface` / `objectSurface` / `subjectCanonical` / `objectCanonical`
- `graph_writer` 写关系时追加 `subjectSurface`、`objectSurface`、`rewriteApplied` 属性

**验收**：`metrics.validator.w3ValueMerges = 0`、`refRewrites = 0`、`selfLoopAfterW3 = 0`、`nonTransitiveChains = 0`；货物属性 12/12。
**风险**：严格相等会增加少量节点（预期 +1~3），符合「宁可多节点」原则。
**工作量**：2.5 人日（含单测）。

---

### P0-2 阶段 2 注入时间锚点 + W2.5 确定性校验

**目标**：让模型「有锚点可选」，并用确定性规则复核，而不是让它吸附高频日期。

**改动 1：`extraction_service.extract_relations` 把 `stage1.time_anchors` 传入 prompt**

```python
anchor_table = format_anchor_table(stage1.time_anchors)   # 新增
rel_msgs = build_relation_messages(text=text, entity_table_str=entity_table,
                                   ontology=ontology, anchor_table_str=anchor_table)
```

`format_anchor_table` 输出形如：

```
1. 2023-05-20 ｜ 交易日期：2023-05-20（day）
2. 2023-05-15 ｜ 合同约定 2023年5月15日 前付清（day）
3. 2023-06-15 ｜ 2023年6月15日发出催款函（day）
```

**改动 2：`build_relation_messages` 增加 3 条硬指令**

```
7. predicate 为「发生于 / 到账于 / 截至 / 交货日期为」时，object 必须**逐字**取自上方锚点清单的日期表达式；
   清单里没有该日期就留空并使用 evidenceText 中最接近的日期，禁止复用文档中出现频率更高的其他日期。
8. 聊天记录场景：事件发生日取该条消息的【时间戳】，不要取正文中提到的其他日期。
9. 无法确定日期时 vt_from 留 null，并在 confidence 中体现，禁止猜测。
```

**改动 3：新增 `validate_w2_5_event_dates(payload, text, anchors)`（只标记，不改写）**

```python
DATE_PREDICATES = {"发生于", "到账于", "截至", "截止日期", "交货日期为"}

def validate_w2_5_event_dates(payload, text, anchors, rep):
    anchor_dates = {a.normISO for a in anchors if a.normISO}
    for i, r in enumerate(payload.relations):
        if r.predicate not in DATE_PREDICATES:
            continue
        target = norm_iso(r.object or r.vt_from)
        ev_dates = extract_dates(r.evidenceText or "")
        if target and target not in ev_dates and target not in anchor_dates:
            rep.add("WARNING", "W2_5_EVENT_DATE_NOT_IN_EVIDENCE",
                    f"({r.subject},{r.predicate},{r.object}) 的日期 {target} 不在证据句/锚点集合 "
                    f"{sorted(ev_dates)[:3]}，请复核", relation_idx=i)
```

**验收**：日期链接错挂 17/52 → ≤5/52（剩余 4 条本来就是单次 W3，P0-1 修完即归零）；关键事件日期准确率 60% → ≥90%。
**成本**：锚点表 <800 tokens/文档，预计总 token 增幅 ≤3%。
**工作量**：1.5 人日。

---

### P0-3 证据严格命中 + 字符偏移回填（确定性，不改写）

**目标**：让 `evidenceText` 不只是「看起来有」，而是「可定位、可高亮」。

```python
def validate_w1_evidence(payload, text, rep):
    flat = re.sub(r"\s+", "", text)
    for i, e in enumerate(payload.entities):
        if norm(e.evidenceText) not in norm(text):
            rep.add("WARNING", "W1_EVIDENCE_NOT_IN_TEXT",
                    f"实体 '{e.canonicalName}' 的 evidenceText 未在原文命中", entity_idx=i)
    # 关系同理；命中后回填真实 offset（多次出现取离上下文最近的一处）
    r.evidenceSpans = [EvidenceSpan(start=s, end=s + len(ev)) for s in find_all(text, ev)]
```

- 写入 Neo4j 时恢复 `evidenceSpans` 属性（当前恒空，前端无法高亮）
- 关系 `evidenceText` 若命中失败 → 保留但标 `needReview=true`（不删边，符合既有原则）

**验收**：`evidenceRate` 保持 100%；`spanCoverage ≥ 95%`（新指标）。
**工作量**：1 人日。

---

### P0-4 跨文档实体归一（全局别名词典 + 审核表）

**目标**：`华盛公司` 与 `北京华盛科技有限公司` 在 Neo4j 中只有一个节点，且不破坏原文。

**表结构（MySQL）**

```sql
CREATE TABLE entity_alias (
  id BIGINT PRIMARY KEY AUTO_INCREMENT,
  model_id BIGINT NOT NULL,
  surface VARCHAR(255) NOT NULL,
  canonical VARCHAR(255) NOT NULL,
  entity_type VARCHAR(64),
  source VARCHAR(16) NOT NULL,      -- llm / rule / manual
  status TINYINT NOT NULL DEFAULT 0, -- 0 pending / 1 approved / 2 rejected
  evidence_count INT DEFAULT 0,
  UNIQUE KEY uk_model_surface (model_id, surface)
);
```

**流程**

1. 抽取前加载 `status=approved` 的词典，命中即用 `canonical`（改写仅作 `canonicalRef`，原值仍写 `surface`）
2. 抽取后由规则产生 `pending` 建议（仅三类高确定性规则）：
   - 组织后缀归一（`XX公司` ↔ `XX有限公司` ↔ 全称，需包含关系）
   - 阶段 1 `coreferenceChains` 的别名（同文档已人工可读）
   - 跨文档同类型 + 规范化后完全相同
3. **类型不一致不合并**；**值类实体不进词典**（日期/金额由 P0-1 处理）
4. 前端提供「别名审核台」：并排展示两个 surface + 各自证据，一键通过/拒绝

**验收**：Case Study 中 9 组碎片 → 0；跨文档聚合查询不重复计数；`entitiesCanonical` 不期望下降（因为原值保留为属性）。
**工作量**：3 人日（含审核 API + 前端列表页）。

---

### P0-5 编排闭环：Case Study 走 Java 链路 + 修死代码

| 问题 | 改法 | 验收 |
|---|---|---|
| Case Study 绕过 Java，`extraction_task` 无记录 | 改为 `POST /api/extraction/create`（`ExtractionTaskServiceImpl`）→ 落 task + token/duration/status | 7 份文档在任务列表可见，token/耗时与响应一致 |
| `_rebuild_stage1` 必抛 `ValidationError` | 改用 `evidenceText`：`ExtractedEntity(evidenceText=e["evidenceText"], canonicalName=..., type=...)`；时间锚点同理 | 分层接口 `/api/extract/relations` 可跑通，新增契约测试 |
| `GraphModelServiceImpl` 的 `entityCount/relationCount` 实为本体类型数 | 改为按 `modelId` 查 Neo4j 计数，或字段重命名为 `typeCount` | 前端展示与真实图谱规模一致 |
| `isBackEdge` 被查询但从未写入 | 要么在写入时落库，要么删除该过滤条件 | 不再存在「永远为 false 的过滤」 |

**工作量**：2 人日。

---

## 5. P1：从「能抽」到「能用」

### P1-1 业务谓词闭集与槽位模板

基线：通用谓词 137/275（49.8%），distinct predicate 99 个。

- 定义 5 个业务模板（不改边，只做谓词归一 + 槽位装配）：

| 模板 | 主谓 | 槽位 | Case Study 对应 |
|---|---|---|---|
| 付款 | 支付 / 已支付 / 应付 | (付款方, 收款方, 金额, 日期) | 35 万首付、85 万尾款 |
| 交货 | 交付 / 收货 / 验收 | (供方, 需方, 货物, 数量, 日期) | 4 类货物 |
| 担保 | 提供保证 / 承诺担保 | (保证人, 债权人, 债务人, 方式) | 鼎盛公司 |
| 催告 | 催告 / 发出催款函 | (催告方, 被催告方, 依据, 期限) | 04 催款函 |
| 违约 | 逾期 / 违反约定 | (违约方, 条款, 起算日) | 违约金 |

- 映射表 `predicate_map(model_id, raw_predicate, template, slot_rules, enabled)`，**只改谓词名与槽位标注，不改拓扑**
- 前端「业务视图」按模板渲染，不再暴露 99 个原始谓词

**验收**：业务谓词占比 ≥70%；「合同总价 / 已付 / 欠款」可由模板直接回答。
**工作量**：3 人日。

### P1-2 矛盾检测产品化

当前：4 个矛盾是 `build_case_view.py` 里的脚本，换案件跑不了。

- 规则 DSL（JSON 配置，按案件类型加载）：

```json
{"id":"PAYMENT_DATE_CONFLICT","type":"temporal",
 "left":{"template":"付款","slot":"日期"},
 "right":{"docRole":"bank_receipt","slot":"交易日期"},
 "compare":"date_neq","severity":"high"}
```

- 输出统一 schema：`{id, type, severity, claims[{docId,speaker,claim,quote}], graphBehavior, verdict}`
- 新增 `POST /api/case/{id}/conflicts`，前端展示「矛盾清单 + 双方原文」

**验收**：新案件零配置可跑出 ≥2 个矛盾；4 类规则全覆盖。
**工作量**：3 人日。

### P1-3 本体闭集 + 类型映射

基线：13/162（8%）落在本体外（地点/机构/人物/文件）。

- 二选一，不要两头空：
  - **A（推荐）**：扩展本体到 10 类（+地点/机构/人物/文件），闭集校验，超出 → `W4_TYPE_OUT_OF_ONTOLOGY` 并落 `未分类`
  - **B**：保持 6 类，提供 `type_map` 映射（机构→当事人、文件→合同）

**验收**：本体符合率 ≥95%，且前端可按类型过滤。
**工作量**：1 人日。

---

## 6. P2：长期项（在不破坏原则前提下）

1. **表格类文档行级对齐**：Case Study 证明金额错误**不是**表格解析问题（LLM 原值正确，是 W3 改的）。因此本项降级为 P2，在 P0-1 修完后用同一批数据验证是否仍有收益，再决定是否投入。
2. **质量看板**：把 `metrics.json` 的指标落到 `extraction_task.result`，前端按 task 展示「证据率 / 日期准确率 / 值改写 0 / 低置信数」。
3. **回归基线仓库**：新增 `test_cases/regression/`（合同纠纷 + 供应链 + 财报各 3 份），CI 里跑 `build_case_view.py` 并断言指标。
4. **`isBackEdge` 与历史文档清理**：`docs/LLM抽取分块机制设计方案.md` 等处的旧规则描述同步更新。

---

## 7. 验收指标（基线 → 目标）

| 指标 | 基线（Case Study） | 目标 | 计算来源 |
|---|---|---|---|
| W3 值改写次数 | 16 / 22 次合并 | **0** | `validator.w3ValueMerges` |
| 关系引用混淆改写 | 10 次 | **0** | `validator.refRewrites` |
| W3 后自环 | 1 | **0** | `validator.selfLoopAfterW3` |
| 非传递别名链 | 3 | **0** | `validator.nonTransitiveChains` |
| 日期链接错挂 | 17 / 52（32.7%） | **≤5 / 52** | `temporal.mislinked` |
| 关键事件日期准确率 | 60.0% | **≥90%** | `temporal.eventDateAccuracy` |
| 货物属性准确率 | 10 / 12 | **12 / 12** | `amounts.accuracy` |
| 关键事实覆盖 | 9 / 10 | **10 / 10** | `keyFacts.coverage` |
| 证据可回溯率 | 100% | **100%**（不允许回退） | `evidence` |
| 证据偏移回填率 | 0% | **≥95%** | 新指标 |
| 跨文档同一主体节点数 | 9 组碎片 | **1 节点 / 主体** | `Q5` |
| 本体类型符合率 | 91.98% | **≥95%** | `ontology.conformanceRate` |
| 业务谓词占比 | 50.2% | **≥70%** | `predicates.genericRate` |
| 抽取成本 | 176,596 tokens / 698s | **增幅 ≤10%** | `corpus` |
| 任务可追溯 | Case Study 无 task 记录 | **7/7 有 task + token/耗时** | `extraction_task` |

---

## 8. 实施排期与工作量

| 阶段 | 内容 | 工作量 | 关键产出 |
|---|---|---|---|
| 第 1 周 | P0-1 值类型防火墙（A/B/C/D 四处） | 2.5 人日 | 值改写归零 + 单测 |
| 第 1 周 | P0-5 编排闭环 + `_rebuild_stage1` | 2 人日 | Case Study 可复跑、分层接口可用 |
| 第 2 周 | P0-2 锚点注入 + W2.5 | 1.5 人日 | 日期准确率 ≥90% |
| 第 2 周 | P0-3 证据命中 + offset 回填 | 1 人日 | 前端可高亮 |
| 第 3 周 | P0-4 跨文档别名词典 + 审核台 | 3 人日 | 同主体单节点 |
| 第 4 周 | P1-1 谓词模板 / P1-2 矛盾规则 / P1-3 本体闭集 | 7 人日 | 业务视图 + 矛盾 API |
| 合计 | | **约 17 人日** | |

---

## 9. 回归测试与灰度

### 9.1 单测（`pybackend/test/test_extraction_validator.py`）

必须新增：

```python
test_date_near_dup_is_not_merged()          # 5月16日 vs 5月15日 → 0 次合并
test_amount_near_dup_is_not_merged()        # 50,000 vs 150,000 → 0 次合并
test_value_reference_rewrite_requires_evidence()   # 证据不含新值 → 不改写 + 标记
test_alias_chain_is_transitive()            # 6/15→5/16→5/15 只产生一个终点
test_self_loop_after_w3_is_rolled_back()
test_w2_5_event_date_outside_evidence_flagged()
test_w1_evidence_text_not_in_source_flagged()
test_rebuild_stage1_uses_evidence_text()    # 修 `_rebuild_stage1`
```

同时**改写**已有用例：`test_near_duplicate_rewrites_relation_but_keeps_both_nodes`
（当前它把「错别字组织名合并」当作期望行为；需改为「名称类允许、值类禁止」的对照断言）。

### 9.2 端到端回归（Case Study 作为金标准）

```bash
python3 docs/02-数据与案例/case_study/contract_dispute_001/build_case_view.py
python3 docs/02-数据与案例/case_study/contract_dispute_001/render_case_study.py
# 新增 assert_metrics.py：断言值改写=0、货物 12/12、关键事实 10/10、证据 100%
```

### 9.3 灰度策略（配置开关）

```yaml
quality:
  value_type_firewall: shadow   # shadow(只标记) → enforce(阻断) → 清理告警
  ref_fuzzy_for_value: false    # 值类不参与包含/Jaccard
  alias_transitive: true
  w25_event_date_check: warn    # warn / enforce
  rewrite_audit: true           # 写 rewriteAudit 到响应 + Neo4j
```

- **shadow 阶段**：只增加 `W3_VALUE_NEAR_DUP_BLOCKED` 告警、不改写，对比「若阻断会少合并多少」
- **enforce 阶段**：真阻断，跑 Case Study 金标准 + 3 份其他案件
- **清理阶段**：删掉 shadow 代码路径，指标进看板

---

## 10. 风险与回滚

| 风险 | 影响 | 缓解 |
|---|---|---|
| 严格相等导致节点增多 | 图谱节点数 +1~3/文档 | 符合「宁可多节点不可错挂」；用 P0-4 跨文档词典抵消 |
| 日期格式不统一（`2023/5/1`、`5月1日`）导致规范化失败 | 该合并的没合并 | 统一走 `norm_iso`，失败时按 `W3_VALUE_NORM_FAILED` 标记，人工可查 |
| 锚点表增加 token | 成本 +3% | 只注入 `normISO` 非空锚点，限 50 条 |
| 关系引用不再模糊匹配导致占位节点增加 | 少量孤立点 | 保留 `W6_PLACEHOLDER_NODE` 标记；后续用 P0-4 词典对齐 |
| 前端/Agent 依赖旧的 `head/tail` 原值 | 展示不一致 | 同时写 `subjectSurface` 与 `subjectCanonical`，**兼容期两者都返回** |

**回滚方式**：全部改动由 `quality.*` 配置开关控制，关闭即回到当前行为（但保留审计字段，不影响读取）。

---

## 11. 附：复现与验证命令

```bash
# 1) 重算 Case Study 指标（无需重新调用 LLM，直接读 raw/*.json）
cd docs/02-数据与案例/case_study/contract_dispute_001
python3 build_case_view.py
python3 render_case_study.py

# 2) 查看值改写明细与日期改写链
python3 -c "import json;v=json.load(open('metrics.json'))['validator'];print(v['w3MergesByKind'], v['refRewritesByKind'])"
python3 -c "import json;[print(x['expectedDate'],'->',x['targetDate'],x['rewriteChain']) for x in json.load(open('metrics.json'))['temporal']['mislinks']]"

# 3) 校验墙单测
cd ../../..
python3 -m pytest pybackend/test/test_extraction_validator.py -q
```

---

## 12. 一句话总结

**KGraph 的抽取能力已经够用，问题出在「后处理太主动」。**
本方案的核心只有一句：**把「猜测式合并」换成「确定性校验 + 显式映射 + 保留原值」**——
这样既能保住 100% 证据可回溯的优势，又能把日期/金额这类硬事实的错误率降到可交付水平。

---

## 附录 A：本轮测试执行记录（实际输出）

### A.1 已执行并确认的检查

| # | 命令 | 实际结果 | 结论 |
|---|---|---|---|
| A1 | `python3 build_case_view.py` | `docs=7 chars=4614 tokens=176596 duration=698.2s`；`entities raw=202 canonical=162 surfaces=171 relations=275`；`evidence entity=202/202 relation=275/275`；`date links=52 mislinked=17 eventDateAccuracy=60.0%`；`goods attrs=10/12`；`keyFacts=9/10`；`predicates distinct=99 generic=137/275`；`conflicts=4 qualityFindings=9` | 指标可复算，与报告一致 |
| A2 | `python3 render_case_study.py` | `case_study.md (13872 chars)`、`case_study.html (33566 chars)`；`kpis: docs=7 entities=162 relations=275 evidence=100.0% keyFacts=90.0% dateAcc=60.0%` | 报告与 JSON 同步 |
| A3 | HTMLParser 栈校验 `case_study.html` | `unclosed: [] mismatch: []` | 标签闭合正常（`xmllint` 的 `section/header invalid` 属 HTML4 解析器误报，已过滤） |
| A4 | `python3 -m pytest pybackend/test/test_extraction_validator.py -q` | `10 passed, 1 warning`（Pydantic V1 validator 弃用告警） | 现有测试全绿，但**未覆盖值类合并**（见 M6） |
| A5 | 构造 `ExtractedEntity(mention=..., span=...)` / `TimeAnchor(expr=...)` | 两者均抛 `ValidationError: evidenceText Field required` | 确认 T13 为真实故障，非代码阅读推断 |
| A6 | 逐份解析 `raw/*.json` 的 `qualityReport` | `W3_ENTITY_NEAR_DUP=22`、`REL_NAME_JACCARD_MATCHED=10`、`REL_NAME_SUBSTRING_MATCHED=4`、`REL_SELF_LOOP_DROPPED=2`、`W2_RELATION_VT_INVERTED=1` | 改写行为全部有原始记录可查 |
| A7 | `rewrite_steps()` 复现改写链 | 17 条日期错挂全部命中：13 条 `ref→w3`、4 条单次 `w3`、0 条未归因 | 归因结论可复现，不依赖人工判断 |

### A.2 测试覆盖缺口（本方案的结论边界）

| 未覆盖项 | 为什么不覆盖 | 后续验证方式 |
|---|---|---|
| 跨案件泛化 | 只有 1 个案件类型（买卖合同纠纷） | 第 9.2 节回归集：供应链 / 财报 / 劳动争议各 3 份 |
| 长文档分块 | 7 份文档均 <1200 字，未触发 `CHUNK_ENABLED` | 构造 8k+ 字合同，检查分块后锚点表是否跨块丢失 |
| 并发/多任务 | 逐份串行调用，无并发压测 | Java 侧并发 5 个 task，校验 `modelId` 隔离与写入冲突 |
| Neo4j 实写入计数 | 本方案只校验 API 响应与 `raw/*.json`，未回查图库节点数 | P0-4 完成后用 Cypher `count{}` 对照 `entityCount` |
| 前端展示 | 未验证证据高亮/矛盾页 | P0-3、P1-2 上线后在浏览器验收 |
| 上传链路（MinerU/PDF） | 只用纯文本，未走 PDF→文本 | 用 2 份扫描件验证 OCR 后的日期/金额抽取 |

### A.3 复现环境

- Python 3.11；FastAPI 服务 `localhost:8001`；Neo4j / MySQL 按 `docker-compose.yml` 启动
- 原始响应保存时间：7 份文档一次性跑完，`raw/*.json` 未做任何人工修改
- 指标生成脚本与渲染脚本均在本目录，可离线重算（不消耗 LLM token）

