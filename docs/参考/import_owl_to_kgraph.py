#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
import_owl_to_kgraph.py — 把教程配套的电商订单业务本体(OWL)导入 KGraph(Neo4j + MySQL)。

外部一次性脚本，不改动 KGraph 项目源码。幂等：重复运行前先按固定 ID 清理旧数据。

数据源: docs/参考/本体应用实战-源码与数据/03-本体应用工作台/data/业务本体.owl
  命名空间 urn:chengchuan:customer-order# (前缀 cc)，实例 IRI 形如
  urn:chengchuan:customer-order:entity:ClassName:ID，rdfs:label 带中文名。

KGraph 兼容要点：
  - Neo4j 节点 label 为 :Entity（并按 pybackend 惯例附加中文类型副 label），
    必备属性 modelId(Long)/name/type(中文实体类型)/canonicalName。
  - 关系 Neo4j 类型统一为 :RELATION（KGraph/pybackend 查询均按 type(r)='RELATION' 过滤）；
    实际关系名同时写入 relationType/type/predicate 三个属性（不同模块读取字段不同，双写全兼容）。
  - 关系属性 vt_from/vt_to(ISO 时间字符串)、evidenceText、confidence，
    物流事件时间等映射到相关边 vt_from，供时间线/时间快照使用。
  - 业务数据属性(orderNumber/eventTime 等)直接作为节点属性；cc:sourceEvidence
    汇总写入节点系统字段 evidenceTexts/mentions。
  - MySQL 元数据(graph_project/graph_model/graph_entity_type/graph_relation_type)
    直接 INSERT，ID 为手工固定的唯一 Long。

用法: python3 import_owl_to_kgraph.py
"""
import datetime as dtm
import json
import sys
from collections import Counter, OrderedDict

import pymysql
from neo4j import GraphDatabase
from rdflib import Graph, RDF, RDFS, OWL, URIRef, Literal

# ----------------------------------------------------------------------------
# 配置
# ----------------------------------------------------------------------------
OWL_PATH = ("/Users/Yuan/xy_workspace/2.projects/java/KGraph/docs/参考/"
            "本体应用实战-源码与数据/03-本体应用工作台/data/业务本体.owl")

MYSQL = dict(host="127.0.0.1", port=3306, user="root", password="123456",
             database="kgraph", charset="utf8mb4")
NEO4J = dict(uri="bolt://localhost:7687", user="neo4j", password="demodemo")

CC = "urn:chengchuan:customer-order#"

# 固定唯一 ID（手工生成，幂等重跑按这些 ID 清理重建）
PROJECT_ID = 2026110911300001          # graph_project.id
MODEL_ID = 2026110911300002            # graph_model.id
ET_ID_BASE = 2026110911300100          # graph_entity_type.id = base + 1..N
RT_ID_BASE = 2026110911300200          # graph_relation_type.id = base + 1..N

PROJECT_NAME = "电商订单教程项目"
MODEL_NAME = "咖啡机套装订单业务本体"
CREATE_BY = 1                          # admin 用户 ID

# 类名 → 中文实体类型名（OWL 内 rdfs:label 优先，此表兜底；未收录的类保留英文原名）
CLASS_ZH = {
    "Order": "订单", "Customer": "客户", "Product": "商品", "Parcel": "包裹",
    "Waybill": "运单", "LogisticsEvent": "物流事件", "OrderLine": "订单商品明细",
    "PackingAllocation": "装箱分配", "Ticket": "客服核查工单",
    "Receipt": "签收回执", "Warehouse": "仓库",
}
# 对象属性名 → 中文关系名（OWL 内 rdfs:label 优先，此表兜底）
PROP_ZH = {
    "hasLogisticsEvent": "具有事件", "hasLine": "具有明细", "lineProduct": "对应商品",
    "allocationLine": "对应明细", "allocationParcel": "装入包裹",
    "parcelWarehouse": "从仓库发出", "hasParcel": "具有包裹", "parcelWaybill": "关联运单",
    "placedOrder": "下单", "ticketOrder": "涉及订单", "ticketCustomer": "关联客户",
    "receiptWaybill": "对应运单",
}
# 实体类型 sortOrder（未列出的排后面）
CLASS_SORT = ["Customer", "Order", "OrderLine", "Product", "PackingAllocation",
              "Parcel", "Warehouse", "Waybill", "LogisticsEvent", "Receipt", "Ticket"]
# 关系类型 sortOrder
PROP_SORT = ["placedOrder", "hasLine", "lineProduct", "allocationLine", "allocationParcel",
             "hasParcel", "parcelWarehouse", "parcelWaybill", "hasLogisticsEvent",
             "receiptWaybill", "ticketOrder", "ticketCustomer"]
# 实体类型颜色/图标（均为 graph_entity_type 现有数据同类风格）
CLASS_COLOR = ["#165dff", "#00b42c", "#ff7d00", "#f53f3f", "#722ed1",
               "#14c9c9", "#f77234", "#3491fa", "#9fdb1d", "#d91ad9", "#0fc6c2"]
CLASS_ICON = {
    "Customer": "user", "Order": "tickets", "OrderLine": "list", "Product": "goods",
    "PackingAllocation": "grid", "Parcel": "box", "Warehouse": "house",
    "Waybill": "van", "LogisticsEvent": "location", "Receipt": "document",
    "Ticket": "service",
}
# 边 vt_from 规则：对象属性名 -> (取哪一端, 端点上哪个数据属性)。
# 物流事件时间/下单时间/发货时间/签收时间/工单创建时间映射到相关边，使时间线可用。
VT_FROM_RULES = {
    "hasLogisticsEvent": ("target", "eventTime"),
    "placedOrder": ("target", "orderedAt"),
    "hasLine": ("source", "orderedAt"),
    "hasParcel": ("target", "dispatchedAt"),
    "parcelWaybill": ("source", "dispatchedAt"),
    "parcelWarehouse": ("source", "dispatchedAt"),
    "receiptWaybill": ("source", "signedAt"),
    "ticketOrder": ("source", "ticketCreatedAt"),
    "ticketCustomer": ("source", "ticketCreatedAt"),
}

BATCH = 500


def sanitize_label(s):
    """与 pybackend graph_writer._entity_extra_label 相同的合法 label 规则。"""
    return "".join(c for c in (s or "") if c.isalnum() or "\u4e00" <= c <= "\u9fff").strip()


def conv_lit(lit):
    """rdflib Literal -> Neo4j 可存的原生值。"""
    try:
        v = lit.toPython()
    except Exception:
        return str(lit)
    if isinstance(v, bool):
        return v
    if isinstance(v, (dtm.datetime, dtm.date)):
        return v.isoformat()
    if isinstance(v, (int, float)):
        return v
    return str(v)


def local_name(uri):
    s = str(uri)
    return s.rsplit("#", 1)[-1].rsplit("/", 1)[-1]


# ----------------------------------------------------------------------------
# 1. 解析 OWL
# ----------------------------------------------------------------------------
def parse_owl():
    print(f"[1/6] 解析 OWL: {OWL_PATH}")
    g = Graph()
    g.parse(OWL_PATH, format="xml")
    print(f"      三元组总数: {len(g)}")

    cc = lambda u: str(u).startswith(CC)
    ln = lambda u: str(u)[len(CC):]

    # 类定义（label/comment）
    classes = OrderedDict()   # cls_uri -> dict(label, comment, count)
    for s in g.subjects(RDF.type, OWL.Class):
        if not cc(s):
            continue
        name = ln(s)
        label = g.value(s, RDFS.label)
        classes[s] = {
            "name": name,
            "label": str(label) if label else CLASS_ZH.get(name, name),
            "comment": str(g.value(s, RDFS.comment) or ""),
            "count": 0,
        }
    # 对象属性定义（label/domain/range）
    obj_props = OrderedDict()  # prop_uri -> dict(...)
    for s in g.subjects(RDF.type, OWL.ObjectProperty):
        if not cc(s):
            continue
        name = ln(s)
        label = g.value(s, RDFS.label)
        obj_props[s] = {
            "name": name,
            "label": str(label) if label else PROP_ZH.get(name, name),
            "domain": g.value(s, RDFS.domain),
            "range": g.value(s, RDFS.range),
            "count": 0,
        }

    # 实例与边
    instances = OrderedDict()   # iri -> dict(cls_uri, label, props, evidences)
    edges = []                  # (src_iri, prop_uri, dst_iri)
    data_prop_counter = Counter()
    for s in g.subjects(RDF.type, OWL.NamedIndividual):
        cls_uri = None
        for t in g.objects(s, RDF.type):
            if t in classes:
                cls_uri = t
                break
        if cls_uri is None:
            continue  # 跳过本体级个体(如 Ontology 自身)
        inst = {"cls": cls_uri, "label": "", "props": {}, "evidences": []}
        for p, o in g.predicate_objects(s):
            if p == RDF.type:
                continue
            if p == RDFS.label:
                inst["label"] = str(o)
                continue
            if not cc(p):
                continue
            pname = ln(p)
            if isinstance(o, URIRef):
                if p in obj_props:
                    edges.append((str(s), p, str(o)))
                    obj_props[p]["count"] += 1
            elif isinstance(o, Literal):
                if pname == "sourceEvidence":
                    inst["evidences"].append(str(o))
                else:
                    inst["props"][pname] = conv_lit(o)
                    data_prop_counter[pname] += 1
        if not inst["label"]:
            inst["label"] = str(s).rsplit(":", 1)[-1]
        instances[str(s)] = inst
        classes[cls_uri]["count"] += 1

    # 观测到的 domain/range 兜底（定义缺失时）
    for src, p, dst in edges:
        meta = obj_props.setdefault(p, {"name": ln(p), "label": PROP_ZH.get(ln(p), ln(p)),
                                        "domain": None, "range": None, "count": 0})
        if meta["domain"] is None:
            meta["domain"] = instances.get(src, {}).get("cls")
        if meta["range"] is None and dst in instances:
            meta["range"] = instances[dst]["cls"]

    # ---------- 打印统计 ----------
    print("\n===== OWL 统计 =====")
    print(f"类 {len(classes)} 种 / 实例 {sum(c['count'] for c in classes.values())} 个:")
    for cu, c in classes.items():
        print(f"  {c['name']:20s} -> {c['label']:8s} 实例数 {c['count']}")
    print(f"对象属性 {len(obj_props)} 种 / {sum(p['count'] for p in obj_props.values())} 条:")
    for pu, m in obj_props.items():
        d = local_name(m['domain']) if m['domain'] else '?'
        r = local_name(m['range']) if m['range'] else '?'
        print(f"  {m['name']:22s} -> {m['label']:6s} {d} -> {r}  条数 {m['count']}")
    print(f"数据属性 {len(data_prop_counter)} 种 / {sum(data_prop_counter.values())} 条"
          f"（sourceEvidence 另有 {sum(len(i['evidences']) for i in instances.values())} 条汇总进 evidenceTexts）")
    for pname, n in data_prop_counter.most_common():
        print(f"  {pname}: {n}")
    return g, classes, obj_props, instances, edges


# ----------------------------------------------------------------------------
# 2. 幂等清理
# ----------------------------------------------------------------------------
def cleanup_mysql():
    print("\n[2/6] 清理 MySQL 旧数据(幂等)...")
    conn = pymysql.connect(**MYSQL)
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM graph_relation_type WHERE modelId=%s", (MODEL_ID,))
            cur.execute("DELETE FROM graph_entity_type WHERE modelId=%s", (MODEL_ID,))
            cur.execute("DELETE FROM graph_relation_property WHERE relationTypeId BETWEEN %s AND %s",
                        (RT_ID_BASE + 1, RT_ID_BASE + 999))
            cur.execute("DELETE FROM graph_model WHERE id=%s OR projectId=%s", (MODEL_ID, PROJECT_ID))
            cur.execute("DELETE FROM graph_project WHERE id=%s", (PROJECT_ID,))
        conn.commit()
        print(f"      已按 modelId={MODEL_ID} / projectId={PROJECT_ID} 清理旧行")
    finally:
        conn.close()


def cleanup_neo4j(driver):
    print("[3/6] 清理 Neo4j 旧数据(幂等)...")
    with driver.session() as s:
        s.run("CREATE INDEX IF NOT EXISTS FOR (n:Entity) ON (n.modelId)").consume()
        # 删除前记录全库物理 id 峰值
        peak = s.run("MATCH (n) RETURN max(id(n)) AS m").single()["m"] or 0
        r = s.run("MATCH (n:Entity {modelId: $mid}) DETACH DELETE n "
                  "RETURN count(n) AS c", mid=MODEL_ID).single()
        print(f"      已删除 modelId={MODEL_ID} 旧节点 {r['c']} 个(含关系)，全库 id 峰值 {peak}")
        # 耗尽 freelist：删除释放的槽位会被复用且顺序不可控，会导致
        # 「前 N 个节点」按物理 id 排序时不按 BFS 插入序。用占位节点把
        # freelist 耗尽（新发 id > peak 即证明耗尽），后续真实节点即可
        # 全部获得尾部连续递增 id，物理 id 顺序 = BFS 插入顺序。
        pad = 0
        while True:
            iid = s.run("CREATE (p:TmpPad) RETURN id(p) AS iid").single()["iid"]
            pad += 1
            if iid > peak:
                break
        print(f"      占位节点 {pad} 个已耗尽 freelist（插入完成后删除）")


# ----------------------------------------------------------------------------
# 3. MySQL 元数据写入
# ----------------------------------------------------------------------------
def write_mysql(classes, obj_props, instances, edges):
    print("\n[4/6] 写入 MySQL 元数据...")
    now = "NOW()"
    conn = pymysql.connect(**MYSQL)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO graph_project (id, projectName, projectDescription, storageEngine,"
                " isConfiguredStorage, isGraphSpaceCreated, createBy, createTime, updateTime, isDeleted)"
                " VALUES (%s,%s,%s,'neo4j',1,1,%s," + now + "," + now + ",0)",
                (PROJECT_ID, PROJECT_NAME,
                 "教程《本体应用实战》配套：咖啡机套装电商订单业务本体（订单/客户/商品/装箱/包裹/运单/物流事件/签收/工单）",
                 CREATE_BY))

            cur.execute(
                "INSERT INTO graph_model (id, projectId, modelName, modelDescription, version,"
                " entityCount, relationCount, createBy, createTime, updateTime, isDeleted)"
                " VALUES (%s,%s,%s,%s,1,%s,%s,%s," + now + "," + now + ",0)",
                (MODEL_ID, PROJECT_ID, MODEL_NAME,
                 "导入自 业务本体.owl（urn:chengchuan:customer-order#），"
                 f"实例 {len(instances)} 个 / 关系 {len(edges)} 条",
                 len(classes), len(obj_props), CREATE_BY))

            # 实体类型
            cls_ids = {}
            ordered_cls = sorted(classes.items(),
                                 key=lambda kv: CLASS_SORT.index(kv[1]["name"])
                                 if kv[1]["name"] in CLASS_SORT else 999)
            for i, (cu, c) in enumerate(ordered_cls):
                et_id = ET_ID_BASE + i + 1
                cls_ids[cu] = et_id
                cur.execute(
                    "INSERT INTO graph_entity_type (id, modelId, entityName, description, color,"
                    " icon, sortOrder, createTime, updateTime, isDeleted)"
                    " VALUES (%s,%s,%s,%s,%s,%s,%s," + now + "," + now + ",0)",
                    (et_id, MODEL_ID, c["label"],
                     (c["comment"] or f"OWL 类 {c['name']}").strip(),
                     CLASS_COLOR[i % len(CLASS_COLOR)],
                     CLASS_ICON.get(c["name"], ""), i + 1))

            # 关系类型
            ordered_props = sorted(obj_props.items(),
                                   key=lambda kv: PROP_SORT.index(kv[1]["name"])
                                   if kv[1]["name"] in PROP_SORT else 999)
            for i, (pu, m) in enumerate(ordered_props):
                s_id = cls_ids.get(m["domain"])
                t_id = cls_ids.get(m["range"])
                cur.execute(
                    "INSERT INTO graph_relation_type (id, modelId, relationName, description,"
                    " sourceEntityTypeId, targetEntityTypeId, sortOrder, createTime, updateTime, isDeleted)"
                    " VALUES (%s,%s,%s,%s,%s,%s,%s," + now + "," + now + ",0)",
                    (RT_ID_BASE + i + 1, MODEL_ID, m["label"],
                     f"{m['name']}: {classes.get(m['domain'],{}).get('label','')} → "
                     f"{classes.get(m['range'],{}).get('label','')}",
                     s_id, t_id, i + 1))
        conn.commit()
        print(f"      graph_project 1 行 (id={PROJECT_ID}), graph_model 1 行 (id={MODEL_ID})")
        print(f"      graph_entity_type {len(cls_ids)} 行, graph_relation_type {len(ordered_props)} 行")
    finally:
        conn.close()


# ----------------------------------------------------------------------------
# 4. Neo4j 写入
# ----------------------------------------------------------------------------
def find_evidence(evidences, prop_uri, dst_iri):
    """从实例的 sourceEvidence 里找匹配该条对象属性断言的证据，返回摘要文本。"""
    for ev in evidences:
        try:
            d = json.loads(ev)
        except Exception:
            continue
        a = d.get("断言") or {}
        if str(a.get("谓语", "")) == str(prop_uri) and str(a.get("值", "")) == dst_iri:
            loc = d.get("定位") or {}
            loc_s = "; ".join(f"{k}={v}" for k, v in loc.items()) if isinstance(loc, dict) else str(loc)
            raw = d.get("原始字段")
            raw_s = json.dumps(raw, ensure_ascii=False) if raw is not None else ""
            return " | ".join(p for p in [str(d.get("文件", "")), loc_s, raw_s] if p)
    return ""


def write_neo4j(driver, classes, obj_props, instances, edges):
    print("\n[5/6] 写入 Neo4j 节点/关系...")
    now = dtm.datetime.now().isoformat(timespec="seconds")

    with driver.session() as s:
        # ---- 节点写入顺序：逐订单「故事块」序 ----
        # 背景：KGraph 前端默认加载按物理 id 排序的前 100 个节点及其内部边。
        # 数据中商品/仓库/客户是共享枢纽（咖啡机主机被 180 个订单共用），
        # 直接 BFS/Dijkstra 会在第 2~3 层把其他订单全拉进首屏。
        # 方案：把共享枢纽设为叶子（不向外扩散），以订单为单位组织连通块：
        #   订单 → 明细/包裹 → 商品/装箱分配/运单/仓库 → 物流事件 → 签收回执
        #   (+直连的客服工单/客户)，每笔订单约 20-30 节点、15-25 条边。
        # 首屏 100 节点 = 核心案例订单的完整履约故事 + 后续订单的邻域簇。
        import heapq
        adj = {}
        for src, p, dst in edges:
            adj.setdefault(src, []).append(dst)
            adj.setdefault(dst, []).append(src)
        cls_of = {iri: classes[inst["cls"]]["name"] for iri, inst in instances.items()}
        order_cls = {cu for cu, c in classes.items() if c["name"] == "Order"}
        # 优先选教程核心案例订单 20260919001042（主机签收、奶泡壶在途那笔）
        seed_iri = None
        for iri, inst in instances.items():
            if inst["cls"] in order_cls and any(
                    "20260919001042" in str(v) for v in inst["props"].values()):
                seed_iri = iri
                break
        LEAVES = {"Product", "Warehouse", "Customer", "Receipt", "Ticket"}
        # 边权重按目标类型：履约链路便宜、订单贵（防止故事块间过早互串）
        W = {"OrderLine": 1, "Parcel": 1, "PackingAllocation": 2, "Waybill": 2,
             "Product": 2, "LogisticsEvent": 3, "Warehouse": 3, "Receipt": 4,
             "Ticket": 5, "Customer": 6, "Order": 8}

        def dijkstra_block(start, done):
            """从 start 出发的连通块序（叶子枢纽不扩散）。"""
            dist = {start: 0}
            pq = [(0, 0, start)]
            seq, block = 0, []
            while pq:
                d, _, x = heapq.heappop(pq)
                if x in done:
                    continue
                done.add(x)
                block.append(x)
                if cls_of.get(x) in LEAVES:
                    continue  # 共享枢纽不再扩散，避免把其他订单拉进来
                for y in adj.get(x, ()):
                    nd = d + W.get(cls_of.get(y, ""), 3)
                    if y not in done and nd < dist.get(y, 1 << 60):
                        dist[y] = nd
                        seq += 1
                        heapq.heappush(pq, (nd, seq, y))
            return block

        done, order = set(), []
        # 第一个故事：核心案例订单
        order += dijkstra_block(seed_iri, done)
        first_block = len(order)
        # 后续故事：按 instances 顺序逐订单展开
        for iri, inst in instances.items():
            if iri in done or inst["cls"] not in order_cls:
                continue
            order += dijkstra_block(iri, done)
        order += [iri for iri in instances if iri not in done]  # 兜底
        print(f"      故事块序：种子={instances[seed_iri]['label']} "
              f"首块 {first_block} 节点，共 {len(order)} 节点")

        # ---- 节点（按 BFS 序，附加中文类型副 label，与 pybackend 写入惯例一致）----
        rows_all = []
        for iri in order:
            inst = instances[iri]
            cname = classes[inst["cls"]]["label"]
            rows_all.append({
                "iri": iri, "name": inst["label"], "type": cname,
                "extra": sanitize_label(cname),
                "evidenceTexts": sorted(inst["evidences"]),
                "props": inst["props"],
            })
        node_total = 0
        # 注意：不能按类型分组批量写——分组会在批内重排顺序，破坏故事块序，
        # 导致前端首屏节点互不相连。必须逐行保序写入（1983 次单条 MERGE）。
        for row in rows_all:
            extra = row["extra"]
            label_clause = f":Entity:`{extra}`" if extra else ":Entity"
            q = (f"UNWIND $rows AS row "
                 f"MERGE (n{label_clause} {{modelId: $mid, iri: row.iri}}) "
                 f"SET n.name = row.name, n.canonicalName = row.name, n.type = row.type, "
                 f"    n.source = 'owl_import', n.evidenceTexts = row.evidenceTexts, "
                 f"    n.mentions = row.evidenceTexts, "
                 f"    n.createTime = $now, n.updateTime = $now "
                 f"SET n += row.props")
            s.run(q, rows=[row], mid=MODEL_ID, now=now).consume()
            node_total += 1
        print(f"      节点写入 {node_total} 个 (逐行保序，故事块序生效)")

        # ---- 关系（:RELATION，实际关系名双写 relationType/type/predicate）----
        vt_miss = 0
        rel_rows = []
        for src, p, dst in edges:
            m = obj_props[p]
            vt = ""
            rule = VT_FROM_RULES.get(m["name"])
            if rule:
                side, key = rule
                endpoint = dst if side == "target" else src
                v = instances.get(endpoint, {}).get("props", {}).get(key, "")
                vt = str(v) if v else ""
            if rule and not vt:
                vt_miss += 1
            rel_rows.append({
                "src": src, "dst": dst, "relName": m["label"], "vtFrom": vt,
                "evidence": find_evidence(instances.get(src, {}).get("evidences", []), p, dst),
            })
        q = ("UNWIND $rows AS row "
             "MATCH (a:Entity {modelId: $mid, iri: row.src}) "
             "MATCH (b:Entity {modelId: $mid, iri: row.dst}) "
             "CREATE (a)-[r:RELATION {"
             "  modelId: $mid, relationType: row.relName, type: row.relName,"
             "  predicate: row.relName, source: 'owl_import',"
             "  vt_from: row.vtFrom, vt_to: '',"
             "  evidenceText: row.evidence, confidence: 1.0,"
             "  createTime: $now, updateTime: $now}]->(b)")
        rel_total = 0
        for i in range(0, len(rel_rows), BATCH):
            part = rel_rows[i:i + BATCH]
            s.run(q, rows=part, mid=MODEL_ID, now=now).consume()
            rel_total += len(part)
        print(f"      关系写入 {rel_total} 条 (:RELATION)，其中带 vt_from 的 "
              f"{sum(1 for r in rel_rows if r['vtFrom'])} 条（规则缺时间 {vt_miss} 条）")


# ----------------------------------------------------------------------------
# 5. 验证
# ----------------------------------------------------------------------------
def verify(driver):
    print("\n[6/6] Neo4j 验证:")
    with driver.session() as s:
        n = s.run("MATCH (n:Entity {modelId:$mid}) RETURN count(n) AS c", mid=MODEL_ID).single()["c"]
        r = s.run("MATCH ()-[r:RELATION {modelId:$mid}]->() RETURN count(r) AS c", mid=MODEL_ID).single()["c"]
        rt = s.run("MATCH ()-[r {modelId:$mid}]->() RETURN count(DISTINCT r.relationType) AS c",
                   mid=MODEL_ID).single()["c"]
        vt = s.run("MATCH ()-[r {modelId:$mid}]->() WHERE r.vt_from IS NOT NULL AND r.vt_from <> ''"
                   " RETURN count(r) AS c", mid=MODEL_ID).single()["c"]
        print(f"      节点数 {n}，关系数 {r}，distinct relationType {rt}，带 vt_from 关系 {vt}")
        print("      -- 抽样 5 个节点全部属性 --")
        for rec in s.run("MATCH (n:Entity {modelId:$mid}) RETURN properties(n) AS p "
                         "ORDER BY n.type, n.name LIMIT 5", mid=MODEL_ID):
            print(f"        {rec['p']}")
        print("      -- 抽样 3 条关系全部属性 --")
        for rec in s.run("MATCH (a:Entity {modelId:$mid})-[r:RELATION]->(b:Entity {modelId:$mid}) "
                         "WHERE r.vt_from <> '' RETURN a.name AS s, b.name AS t, properties(r) AS p, "
                         "type(r) AS neoType ORDER BY r.vt_from LIMIT 3", mid=MODEL_ID):
            print(f"        ({rec['s']}) -[{rec['neoType']}]-> ({rec['t']})")
            print(f"        {rec['p']}")

    print("\nMySQL 验证:")
    conn = pymysql.connect(**MYSQL)
    try:
        with conn.cursor() as cur:
            for sql, pid in [
                ("SELECT COUNT(*) FROM graph_project WHERE id=%s AND isDeleted=0", PROJECT_ID),
                ("SELECT COUNT(*) FROM graph_model WHERE id=%s AND isDeleted=0", MODEL_ID),
                ("SELECT COUNT(*) FROM graph_entity_type WHERE modelId=%s AND isDeleted=0", MODEL_ID),
                ("SELECT COUNT(*) FROM graph_relation_type WHERE modelId=%s AND isDeleted=0", MODEL_ID),
            ]:
                cur.execute(sql, (pid,))
                print(f"      {sql.split('FROM')[1].split('WHERE')[0].strip()}: {cur.fetchone()[0]} 行")
    finally:
        conn.close()


def main():
    g, classes, obj_props, instances, edges = parse_owl()
    if not instances or not edges:
        print("解析结果为空，终止", file=sys.stderr)
        sys.exit(1)
    driver = GraphDatabase.driver(NEO4J["uri"], auth=(NEO4J["user"], NEO4J["password"]))
    try:
        cleanup_mysql()
        cleanup_neo4j(driver)
        write_mysql(classes, obj_props, instances, edges)
        write_neo4j(driver, classes, obj_props, instances, edges)
        with driver.session() as s:
            s.run("MATCH (p:TmpPad) DETACH DELETE p").consume()
        verify(driver)
        print("\n===== 导入完成 =====")
        print(f"projectId = {PROJECT_ID}  modelId = {MODEL_ID}")
        print(f"实体 {len(instances)} 个 / 关系 {len(edges)} 条 / "
              f"实体类型 {len(classes)} 种 / 关系类型 {len(obj_props)} 种")
    finally:
        driver.close()


if __name__ == "__main__":
    main()
