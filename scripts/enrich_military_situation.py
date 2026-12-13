#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""为「战术级军事仿真」图谱补充 态势层 + 战法规则层（纯数据，不改应用代码）。

思路：
  原图只有"能力"（谁搭载什么、谁能打谁），本脚本追加三类节点：
    态势事件  —— 某一时刻发生了什么（带 eventTime / phase / threatLevel）
    战法规则  —— 条件 → 动作 → 依据（把战法显式化，AI 可引用）
    战术动作  —— 具体执行动作，并克制某类目标
  新增五类关系（均写入 vt_from 时态锚点）：
    触发(态势事件→战法规则) / 执行(规则→动作) / 克制(动作→目标)
    依托(规则→平台·武器)     / 参与(动作→平台)
  这样图谱探索的"时间快照/时间线"和智能问答 Agent 都能直接使用。

幂等：实体走 MERGE，关系走 MERGE；重复运行不会产生重复数据。
"""
import csv
import io
import sys

import requests

BASE = "http://localhost:8888/api"
ONTOLOGY_NAME = "军事仿真本体"
MODEL_NAME = "军事仿真图谱模型"

# ============================================================================
# 1) 新增实体类型
# ============================================================================
NEW_ENTITY_TYPES = [
    {"name": "态势事件", "description": "某一时刻发生在战场上的态势变化事件", "color": "#F759AB"},
    {"name": "战法规则", "description": "条件-动作式作战规则，供辅助决策推理引用", "color": "#722ED1"},
    {"name": "战术动作", "description": "战法规则对应的具体战术执行动作", "color": "#13C2C2"},
]

# ============================================================================
# 2) 新增关系类型（source/target 为实体类型名，空=不限）
# ============================================================================
NEW_RELATION_TYPES = [
    {"name": "触发", "description": "态势事件满足条件，触发战法规则", "source": "态势事件", "target": "战法规则"},
    {"name": "执行", "description": "战法规则执行具体战术动作", "source": "战法规则", "target": "战术动作"},
    {"name": "克制", "description": "战术动作针对/克制某类目标", "source": "战术动作", "target": "目标"},
    {"name": "依托", "description": "战法规则所依托的平台或武器", "source": "战法规则", "target": ""},
    {"name": "参与", "description": "战术动作实际投入的平台", "source": "战术动作", "target": ""},
]

# ============================================================================
# 3) 实体数据
# ============================================================================
SITUATIONS = {
    "columns": ["name", "phase", "eventTime", "threatLevel", "description"],
    "rows": [
        ["敌预警机进入识别区", "预警阶段", "2026-12-05T08:00:00", "中",
         "蓝方E-3预警机自东向西进入东海防空识别区"],
        ["敌隐身编队抵近150公里", "预警阶段", "2026-12-05T08:05:00", "高",
         "蓝方F-35隐身编队抵近至150公里，意图隐蔽突防"],
        ["敌舰发射巡航导弹", "拦截阶段", "2026-12-05T08:12:00", "高",
         "蓝方伯克级驱逐舰在远海发射战斧巡航导弹"],
        ["敌轰炸机群进入攻击航路", "拦截阶段", "2026-12-05T08:20:00", "高",
         "蓝方B-52轰炸机群进入对海攻击航路"],
        ["巡航导弹抵近100公里", "近程防御阶段", "2026-12-05T08:35:00", "高",
         "战斧巡航导弹低空突防抵近至100公里"],
        ["敌编队被击退", "评估阶段", "2026-12-05T09:10:00", "低",
         "蓝方编队遭受损失后转向撤退"],
    ],
}

RULES = {
    "columns": ["name", "condition", "actionSummary", "basis", "priority"],
    "rows": [
        ["R1预警机前出预警", "敌空中编队进入防空识别区",
         "预警机前出并雷达开机，建立早期预警", "预警机可扩展探测距离，为拦截争取时间", 1],
        ["R2隐身目标前出拦截", "隐身目标距离≤200公里且预警机在空",
         "J-20前出至霹雳-15射程，先敌发射", "隐身目标需预警机引导，远程导弹先发制人", 1],
        ["R3远程防空拦截", "敌机进入红旗-9B射程200公里",
         "HQ-9营对来袭轰炸机实施远程拦截", "远程防空导弹覆盖200公里，优先打击高价值目标", 2],
        ["R4巡航导弹分层拦截", "巡航导弹进入防区",
         "HQ-9远程+HQ-17近程分层拦截", "巡航导弹低空突防，需多层火力网", 1],
        ["R5反舰饱和攻击", "敌水面舰艇进入鹰击-18射程540公里",
         "052D/054A/093多平台饱和攻击", "饱和攻击可突破宙斯盾防御", 2],
        ["R6电子压制", "敌预警机提供目标引导",
         "GJ-11前出实施电子干扰", "切断敌预警机数据链可瓦解其体系", 3],
    ],
}

ACTIONS = {
    "columns": ["name", "actionType", "effect"],
    "rows": [
        ["预警机前出", "侦察预警", "将探测范围扩展至450公里"],
        ["隐身目标前出拦截", "空中拦截", "争取先敌发射，压缩敌反应时间"],
        ["远程防空拦截", "火力拦截", "拦截200公里内的空中目标"],
        ["近程防空拦截", "火力拦截", "拦截15公里内漏防目标"],
        ["反舰饱和攻击", "海上打击", "多方向同时突防"],
        ["电子压制干扰", "电子战", "干扰敌方雷达与数据链"],
    ],
}

# ============================================================================
# 4) 关系数据（带 vt_from 时态）
# 每行：[head, tail, vt_from]
# ============================================================================
TRIGGERS = [
    ["敌预警机进入识别区", "R1预警机前出预警", "2026-12-05T08:00:00"],
    ["敌预警机进入识别区", "R6电子压制", "2026-12-05T08:00:00"],
    ["敌隐身编队抵近150公里", "R2隐身目标前出拦截", "2026-12-05T08:05:00"],
    ["敌舰发射巡航导弹", "R4巡航导弹分层拦截", "2026-12-05T08:12:00"],
    ["敌舰发射巡航导弹", "R5反舰饱和攻击", "2026-12-05T08:12:00"],
    ["敌轰炸机群进入攻击航路", "R3远程防空拦截", "2026-12-05T08:20:00"],
    ["巡航导弹抵近100公里", "R4巡航导弹分层拦截", "2026-12-05T08:35:00"],
]

EXECUTES = [
    ["R1预警机前出预警", "预警机前出", "2026-12-05T08:00:00"],
    ["R2隐身目标前出拦截", "隐身目标前出拦截", "2026-12-05T08:05:00"],
    ["R3远程防空拦截", "远程防空拦截", "2026-12-05T08:20:00"],
    ["R4巡航导弹分层拦截", "远程防空拦截", "2026-12-05T08:12:00"],
    ["R4巡航导弹分层拦截", "近程防空拦截", "2026-12-05T08:35:00"],
    ["R5反舰饱和攻击", "反舰饱和攻击", "2026-12-05T08:12:00"],
    ["R6电子压制", "电子压制干扰", "2026-12-05T08:00:00"],
]

COUNTERS = [
    ["隐身目标前出拦截", "蓝方F-35战机", "2026-12-05T08:05:00"],
    ["远程防空拦截", "蓝方B-52轰炸机", "2026-12-05T08:20:00"],
    ["近程防空拦截", "蓝方战斧巡航导弹", "2026-12-05T08:35:00"],
    ["反舰饱和攻击", "蓝方伯克级驱逐舰", "2026-12-05T08:12:00"],
    ["电子压制干扰", "蓝方E-3预警机", "2026-12-05T08:00:00"],
]

RELIANCES = [
    ["R1预警机前出预警", "KJ-2000预警机", "2026-12-05T08:00:00"],
    ["R2隐身目标前出拦截", "J-20隐身战斗机", "2026-12-05T08:05:00"],
    ["R2隐身目标前出拦截", "KJ-2000预警机", "2026-12-05T08:05:00"],
    ["R3远程防空拦截", "HQ-9防空导弹营", "2026-12-05T08:20:00"],
    ["R4巡航导弹分层拦截", "HQ-9防空导弹营", "2026-12-05T08:12:00"],
    ["R4巡航导弹分层拦截", "HQ-17近程防空连", "2026-12-05T08:12:00"],
    ["R4巡航导弹分层拦截", "火控雷达", "2026-12-05T08:35:00"],
    ["R5反舰饱和攻击", "052D驱逐舰", "2026-12-05T08:12:00"],
    ["R5反舰饱和攻击", "054A护卫舰", "2026-12-05T08:12:00"],
    ["R5反舰饱和攻击", "093攻击核潜艇", "2026-12-05T08:12:00"],
    ["R6电子压制", "GJ-11隐身无人机", "2026-12-05T08:00:00"],
]

PARTICIPATES = [
    ["预警机前出", "KJ-2000预警机", "2026-12-05T08:00:00"],
    ["隐身目标前出拦截", "J-20隐身战斗机", "2026-12-05T08:05:00"],
    ["远程防空拦截", "HQ-9防空导弹营", "2026-12-05T08:20:00"],
    ["近程防空拦截", "HQ-17近程防空连", "2026-12-05T08:35:00"],
    ["反舰饱和攻击", "052D驱逐舰", "2026-12-05T08:12:00"],
    ["反舰饱和攻击", "093攻击核潜艇", "2026-12-05T08:12:00"],
    ["电子压制干扰", "GJ-11隐身无人机", "2026-12-05T08:00:00"],
]


def main():
    s = requests.Session()
    r = s.post(f"{BASE}/user/login", json={"userAccount": "admin", "userPassword": "12345678"})
    if r.json().get("code") != 0:
        sys.exit(f"登录失败: {r.text}")
    print("[1/5] 登录成功")

    ontology_id = _find_ontology(s)
    project_id, model_id = _find_model(s)
    print(f"      本体={ontology_id} 项目={project_id} 模型={model_id}")

    entity_type_ids = _sync_entity_types(s, ontology_id)
    _sync_relation_types(s, ontology_id, entity_type_ids)
    print("[2/5] 本体类型扩展完成")

    _ingest_entities(s, project_id, model_id)
    print("[3/5] 态势/规则/动作 实体写入完成")

    _ingest_relations(s, project_id, model_id)
    print("[4/5] 触发/执行/克制/依托/参与 关系写入完成")

    print("[5/5] 校验：")
    _verify(s, model_id)


def _find_ontology(s):
    for o in s.get(f"{BASE}/ontology/list").json().get("data", []):
        if o.get("name") == ONTOLOGY_NAME:
            return o["id"]
    sys.exit(f"未找到本体 {ONTOLOGY_NAME}")


def _find_model(s):
    r = s.get(f"{BASE}/model/list", params={"pageNum": 1, "pageSize": 100})
    for m in r.json()["data"]["records"]:
        if m.get("modelName") == MODEL_NAME:
            return m["projectId"], m["id"]
    sys.exit(f"未找到模型 {MODEL_NAME}")


def _sync_entity_types(s, ontology_id):
    existing = {e["entityName"]: e["id"]
                for e in s.get(f"{BASE}/ontology/entityType/list",
                               params={"ontologyId": ontology_id}).json().get("data", [])}
    for order, et in enumerate(NEW_ENTITY_TYPES, 100):
        if et["name"] in existing:
            continue
        s.post(f"{BASE}/ontology/entityType/add", json={
            "ontologyId": ontology_id, "entityName": et["name"],
            "description": et["description"], "color": et["color"], "sortOrder": order,
        })
    return {e["entityName"]: e["id"]
            for e in s.get(f"{BASE}/ontology/entityType/list",
                           params={"ontologyId": ontology_id}).json().get("data", [])}


def _sync_relation_types(s, ontology_id, type_ids):
    existing = {e["relationName"] for e in
                s.get(f"{BASE}/ontology/relationType/list",
                      params={"ontologyId": ontology_id}).json().get("data", [])}
    for order, rt in enumerate(NEW_RELATION_TYPES, 100):
        if rt["name"] in existing:
            continue
        s.post(f"{BASE}/ontology/relationType/add", json={
            "ontologyId": ontology_id, "relationName": rt["name"],
            "description": rt["description"],
            "sourceEntityTypeId": type_ids.get(rt["source"]) if rt["source"] else None,
            "targetEntityTypeId": type_ids.get(rt["target"]) if rt["target"] else None,
            "sortOrder": order,
        })


def _csv_bytes(columns, rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(columns)
    for row in rows:
        w.writerow(row)
    return buf.getvalue().encode("utf-8")


def _upload(s, filename, content):
    r = s.post(f"{BASE}/extraction/structure/parse",
               files={"file": (filename, content, "text/csv")})
    data = r.json()
    if data.get("code") != 0:
        sys.exit(f"上传失败 {filename}: {data}")
    return data["data"]["fileKey"]


def _extract(s, project_id, model_id, file_key, entity_mappings, relation_mappings):
    r = s.post(f"{BASE}/extraction/structure", json={
        "projectId": project_id, "modelId": model_id, "fileKey": file_key,
        "entityMappings": entity_mappings, "relationMappings": relation_mappings,
    })
    data = r.json()
    if data.get("code") != 0:
        sys.exit(f"抽取失败: {data}")


def _ingest_entities(s, project_id, model_id):
    # 态势事件
    cols = SITUATIONS["columns"]
    props = [{"sourceColumn": c, "targetProperty": c} for c in cols[1:]]
    em = [{"entityTypeName": "态势事件", "nameColumn": cols[0], "propertyMappings": props}]
    fk = _upload(s, "situations.csv", _csv_bytes(cols, SITUATIONS["rows"]))
    _extract(s, project_id, model_id, fk, em, [])

    # 战法规则
    cols = RULES["columns"]
    props = [{"sourceColumn": c, "targetProperty": c} for c in cols[1:]]
    em = [{"entityTypeName": "战法规则", "nameColumn": cols[0], "propertyMappings": props}]
    fk = _upload(s, "rules.csv", _csv_bytes(cols, RULES["rows"]))
    _extract(s, project_id, model_id, fk, em, [])

    # 战术动作
    cols = ACTIONS["columns"]
    props = [{"sourceColumn": c, "targetProperty": c} for c in cols[1:]]
    em = [{"entityTypeName": "战术动作", "nameColumn": cols[0], "propertyMappings": props}]
    fk = _upload(s, "actions.csv", _csv_bytes(cols, ACTIONS["rows"]))
    _extract(s, project_id, model_id, fk, em, [])


def _ingest_relations(s, project_id, model_id):
    groups = [("触发", TRIGGERS), ("执行", EXECUTES), ("克制", COUNTERS),
              ("依托", RELIANCES), ("参与", PARTICIPATES)]
    for rtype, rows in groups:
        cols = ["head", "tail", "vt_from"]
        rm = [{
            "relationTypeName": rtype,
            "headNameColumn": "head", "tailNameColumn": "tail",
            "headEntityTypeName": None, "tailEntityTypeName": None,
            "propertyMappings": [{"sourceColumn": "vt_from", "targetProperty": "vt_from"}],
        }]
        fk = _upload(s, f"{rtype}.csv", _csv_bytes(cols, rows))
        _extract(s, project_id, model_id, fk, [], rm)


def _verify(s, model_id):
    # 通过探索接口验证时间线可用性
    tl = s.get(f"{BASE}/explore/timeline", params={"modelId": model_id}).json()
    print(f"      时间线事件数: {len(tl.get('data') or [])}")
    times = s.get(f"{BASE}/explore/times", params={"modelId": model_id}).json()
    print(f"      时间节点: {times.get('data')}")
    snap = s.get(f"{BASE}/explore/nodes",
                 params={"modelId": model_id, "limit": 1000, "asOf": "2026-12-05T08:20:00"}).json()
    d = snap.get("data") or {}
    print(f"      08:20 快照: 节点 {len(d.get('nodes') or [])} / 边 {len(d.get('edges') or [])}")


if __name__ == "__main__":
    main()
