#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""构建「战术级军事仿真」本体 + 图谱模型 + 结构化抽取数据。

参考 AFSIM（Advanced Framework for Simulation, Integration, and Modeling）
领域模型，构造一个可支撑 AI 辅助决策的战术级军事仿真知识图谱。

流程（全部走 KGraph 现有 HTTP API，幂等可重复运行）：
  1. 登录 admin
  2. 查找/创建本体「军事仿真本体」
  3. 查找/创建 9 个实体类型、6 个关系类型
  4. 查找/创建图谱项目「战术级军事仿真」
  5. 查找/创建图谱模型（绑定本体）
  6. 逐实体类型、逐关系类型上传 CSV 并执行结构化抽取，写入 Neo4j
"""
import csv
import io
import sys

import requests

BASE = "http://localhost:8888/api"
ONTOLOGY_NAME = "军事仿真本体"
PROJECT_NAME = "战术级军事仿真"
MODEL_NAME = "军事仿真图谱模型"

# ============================================================================
# 实体类型定义
# ============================================================================
ENTITY_TYPES = [
    {"name": "空中平台", "description": "战斗机、预警机、轰炸机、无人机等空中作战单元", "color": "#409EFF"},
    {"name": "地面平台", "description": "防空导弹、坦克、雷达站等地面作战单元", "color": "#67C23A"},
    {"name": "水面平台", "description": "驱逐舰、护卫舰、航母、潜艇等水面/水下作战单元", "color": "#36CFC9"},
    {"name": "传感器", "description": "雷达、红外、声呐、电子侦察等探测设备", "color": "#E6A23C"},
    {"name": "武器", "description": "导弹、鱼雷、炮弹等打击武器", "color": "#F56C6C"},
    {"name": "指挥中心", "description": "各级作战指挥所", "color": "#909399"},
    {"name": "目标", "description": "敌方来袭平台与武器目标", "color": "#FF4D4F"},
    {"name": "任务区域", "description": "作战任务区域/空域", "color": "#2F54EB"},
    {"name": "通信链路", "description": "数据链、卫星通信等通信手段", "color": "#8B5CF6"},
]

# 关系类型定义：source/target 用实体类型 name（空字符串=任意类型）
RELATION_TYPES = [
    {"name": "搭载", "description": "平台搭载传感器或武器载荷", "source": "", "target": ""},
    {"name": "探测", "description": "传感器探测到目标", "source": "传感器", "target": "目标"},
    {"name": "打击", "description": "平台使用武器打击目标", "source": "", "target": "目标"},
    {"name": "指挥", "description": "指挥中心对平台的指挥隶属关系", "source": "指挥中心", "target": ""},
    {"name": "编队", "description": "平台间编队协同", "source": "", "target": ""},
    {"name": "通信", "description": "平台间通信链路", "source": "", "target": ""},
]

# ============================================================================
# 实体数据（每类一张表：columns[0] 必须为 name）
# ============================================================================
ENTITY_DATA = {
    "空中平台": {
        "columns": ["name", "platformClass", "speedKmh", "rangeKm"],
        "rows": [
            ["KJ-2000预警机", "预警机", 550, 5000],
            ["J-16战斗机", "多用途战斗机", 2500, 3900],
            ["J-20隐身战斗机", "隐身战斗机", 2100, 5500],
            ["H-6K轰炸机", "战略轰炸机", 850, 8000],
            ["GJ-11隐身无人机", "隐身无人攻击机", 1000, 4000],
        ],
    },
    "地面平台": {
        "columns": ["name", "platformClass", "speedKmh", "rangeKm"],
        "rows": [
            ["HQ-9防空导弹营", "远程防空系统", 0, 200],
            ["HQ-17近程防空连", "近程防空系统", 0, 15],
            ["99A主战坦克营", "主战坦克", 70, 500],
            ["远程预警雷达站", "固定雷达站", 0, 0],
            ["机动雷达车", "机动雷达", 60, 600],
        ],
    },
    "水面平台": {
        "columns": ["name", "platformClass", "speedKmh", "rangeKm"],
        "rows": [
            ["052D驱逐舰", "导弹驱逐舰", 56, 8000],
            ["054A护卫舰", "护卫舰", 50, 7000],
            ["辽宁号航母", "航空母舰", 55, 12000],
            ["093攻击核潜艇", "攻击核潜艇", 55, 20000],
        ],
    },
    "传感器": {
        "columns": ["name", "sensorType", "detectRangeKm"],
        "rows": [
            ["相控阵预警雷达", "有源相控阵雷达", 450],
            ["火控雷达", "火控雷达", 150],
            ["红外搜索跟踪系统", "红外光电", 90],
            ["舰载相控阵雷达", "舰载有源相控阵雷达", 400],
            ["拖曳声呐", "拖曳阵列声呐", 120],
            ["电子侦察设备", "电子侦察", 300],
        ],
    },
    "武器": {
        "columns": ["name", "weaponType", "weaponRangeKm"],
        "rows": [
            ["红旗-9B防空导弹", "远程防空导弹", 200],
            ["霹雳-15空空导弹", "中远程空空导弹", 200],
            ["鹰击-18反舰导弹", "反舰导弹", 540],
            ["鱼-8反潜鱼雷", "反潜鱼雷", 50],
            ["长剑-20巡航导弹", "巡航导弹", 2500],
            ["125毫米坦克炮", "坦克炮", 3],
        ],
    },
    "指挥中心": {
        "columns": ["name", "commandLevel"],
        "rows": [
            ["红方联合指挥中心", "联合战役级"],
            ["蓝方联合指挥中心", "联合战役级"],
        ],
    },
    "目标": {
        "columns": ["name", "targetType", "threatLevel"],
        "rows": [
            ["蓝方F-35战机", "隐身战斗机", "高"],
            ["蓝方B-52轰炸机", "战略轰炸机", "高"],
            ["蓝方战斧巡航导弹", "巡航导弹", "高"],
            ["蓝方伯克级驱逐舰", "导弹驱逐舰", "中"],
            ["蓝方E-3预警机", "预警机", "中"],
        ],
    },
    "任务区域": {
        "columns": ["name", "areaType"],
        "rows": [
            ["东海防空识别区", "防空识别区"],
            ["台海警戒区", "警戒区"],
        ],
    },
    "通信链路": {
        "columns": ["name", "linkType"],
        "rows": [
            ["战术数据链", "数据链"],
            ["卫星通信链路", "卫星通信"],
            ["短波通信网", "短波通信"],
        ],
    },
}

# ============================================================================
# 关系数据（每类一张表：head/tail 引用实体 name）
# ============================================================================
RELATION_DATA = {
    "搭载": [
        ["KJ-2000预警机", "相控阵预警雷达"],
        ["KJ-2000预警机", "电子侦察设备"],
        ["J-16战斗机", "火控雷达"],
        ["J-16战斗机", "霹雳-15空空导弹"],
        ["J-20隐身战斗机", "红外搜索跟踪系统"],
        ["J-20隐身战斗机", "霹雳-15空空导弹"],
        ["H-6K轰炸机", "长剑-20巡航导弹"],
        ["GJ-11隐身无人机", "电子侦察设备"],
        ["HQ-9防空导弹营", "红旗-9B防空导弹"],
        ["99A主战坦克营", "125毫米坦克炮"],
        ["远程预警雷达站", "相控阵预警雷达"],
        ["机动雷达车", "火控雷达"],
        ["052D驱逐舰", "舰载相控阵雷达"],
        ["052D驱逐舰", "鹰击-18反舰导弹"],
        ["054A护卫舰", "鹰击-18反舰导弹"],
        ["辽宁号航母", "舰载相控阵雷达"],
        ["093攻击核潜艇", "鱼-8反潜鱼雷"],
    ],
    "探测": [
        ["相控阵预警雷达", "蓝方F-35战机"],
        ["相控阵预警雷达", "蓝方B-52轰炸机"],
        ["相控阵预警雷达", "蓝方E-3预警机"],
        ["火控雷达", "蓝方战斧巡航导弹"],
        ["舰载相控阵雷达", "蓝方B-52轰炸机"],
        ["舰载相控阵雷达", "蓝方伯克级驱逐舰"],
        ["拖曳声呐", "蓝方伯克级驱逐舰"],
        ["红外搜索跟踪系统", "蓝方F-35战机"],
    ],
    "打击": [
        ["J-16战斗机", "蓝方F-35战机"],
        ["J-20隐身战斗机", "蓝方E-3预警机"],
        ["H-6K轰炸机", "蓝方伯克级驱逐舰"],
        ["HQ-9防空导弹营", "蓝方战斧巡航导弹"],
        ["HQ-9防空导弹营", "蓝方B-52轰炸机"],
        ["052D驱逐舰", "蓝方伯克级驱逐舰"],
        ["093攻击核潜艇", "蓝方伯克级驱逐舰"],
        ["GJ-11隐身无人机", "蓝方B-52轰炸机"],
    ],
    "指挥": [
        ["红方联合指挥中心", "KJ-2000预警机"],
        ["红方联合指挥中心", "J-16战斗机"],
        ["红方联合指挥中心", "HQ-9防空导弹营"],
        ["红方联合指挥中心", "052D驱逐舰"],
        ["红方联合指挥中心", "远程预警雷达站"],
        ["红方联合指挥中心", "辽宁号航母"],
        ["蓝方联合指挥中心", "蓝方F-35战机"],
        ["蓝方联合指挥中心", "蓝方伯克级驱逐舰"],
    ],
    "编队": [
        ["J-16战斗机", "J-20隐身战斗机"],
        ["052D驱逐舰", "054A护卫舰"],
        ["KJ-2000预警机", "J-16战斗机"],
    ],
    "通信": [
        ["KJ-2000预警机", "J-16战斗机"],
        ["052D驱逐舰", "辽宁号航母"],
        ["HQ-9防空导弹营", "远程预警雷达站"],
    ],
}


def main():
    s = requests.Session()

    # 1. 登录
    r = s.post(f"{BASE}/user/login", json={"userAccount": "admin", "userPassword": "12345678"})
    data = r.json()
    if data.get("code") != 0:
        print(f"[失败] 登录失败: {data}")
        sys.exit(1)
    print(f"[1/6] 登录成功: {data['data']['userName']}")

    # 2. 查找/创建本体
    ontology_id = _find_or_create_ontology(s)

    # 3. 实体类型（幂等）
    entity_id_map = _sync_entity_types(s, ontology_id)

    # 4. 关系类型（幂等）
    _sync_relation_types(s, ontology_id, entity_id_map)

    # 5. 项目 + 模型
    project_id = _find_or_create_project(s)
    model_id = _find_or_create_model(s, project_id, ontology_id)

    # 6. 结构化抽取
    _extract_all(s, project_id, model_id)

    print("\n================ 构建完成 ================")
    print(f"本体 ID: {ontology_id}")
    print(f"项目 ID: {project_id}")
    print(f"图谱模型 ID: {model_id}")
    print(f"实体类型: {len(ENTITY_TYPES)} 个 | 关系类型: {len(RELATION_TYPES)} 个")
    total_e = sum(len(v['rows']) for v in ENTITY_DATA.values())
    total_r = sum(len(v) for v in RELATION_DATA.values())
    print(f"实体数据: {total_e} 个 | 关系数据: {total_r} 条")


# ============================================================================
def _find_or_create_ontology(s):
    r = s.get(f"{BASE}/ontology/list")
    for o in r.json().get("data", []):
        if o.get("name") == ONTOLOGY_NAME:
            print(f"[2/6] 复用已有本体: {ONTOLOGY_NAME} (id={o['id']})")
            return o["id"]
    r = s.post(f"{BASE}/ontology/add", json={
        "name": ONTOLOGY_NAME,
        "description": "战术级军事仿真领域本体，参考 AFSIM 建模框架，覆盖平台、传感器、武器、指挥、目标等要素，支撑 AI 辅助决策",
        "domain": "军事仿真",
    })
    oid = r.json()["data"]["id"]
    print(f"[2/6] 创建本体: {ONTOLOGY_NAME} (id={oid})")
    return oid


def _sync_entity_types(s, ontology_id):
    r = s.get(f"{BASE}/ontology/entityType/list", params={"ontologyId": ontology_id})
    existing = {e["entityName"]: e["id"] for e in r.json().get("data", [])}
    for order, et in enumerate(ENTITY_TYPES, 1):
        if et["name"] in existing:
            continue
        s.post(f"{BASE}/ontology/entityType/add", json={
            "ontologyId": ontology_id,
            "entityName": et["name"],
            "description": et["description"],
            "color": et["color"],
            "sortOrder": order,
        })
    # 重新拉取 id 映射
    r = s.get(f"{BASE}/ontology/entityType/list", params={"ontologyId": ontology_id})
    id_map = {e["entityName"]: e["id"] for e in r.json().get("data", [])}
    print(f"[3/6] 实体类型就绪: {len(id_map)} 个")
    return id_map


def _sync_relation_types(s, ontology_id, entity_id_map):
    r = s.get(f"{BASE}/ontology/relationType/list", params={"ontologyId": ontology_id})
    existing = {e["relationName"] for e in r.json().get("data", [])}
    for order, rt in enumerate(RELATION_TYPES, 1):
        if rt["name"] in existing:
            continue
        s.post(f"{BASE}/ontology/relationType/add", json={
            "ontologyId": ontology_id,
            "relationName": rt["name"],
            "description": rt["description"],
            "sourceEntityTypeId": entity_id_map.get(rt["source"]),
            "targetEntityTypeId": entity_id_map.get(rt["target"]),
            "sortOrder": order,
        })
    print(f"[4/6] 关系类型就绪: {len(RELATION_TYPES)} 个")


def _find_or_create_project(s):
    r = s.get(f"{BASE}/project/list", params={"pageNum": 1, "pageSize": 100})
    for p in r.json()["data"]["records"]:
        if p.get("projectName") == PROJECT_NAME:
            print(f"[5/6] 复用已有项目: {PROJECT_NAME} (id={p['id']})")
            return p["id"]
    r = s.post(f"{BASE}/project/add", json={
        "projectName": PROJECT_NAME,
        "projectDescription": "战术级军事仿真知识图谱，用于 AI 辅助作战决策",
    })
    pid = r.json()["data"]["id"]
    print(f"[5/6] 创建项目: {PROJECT_NAME} (id={pid})")
    return pid


def _find_or_create_model(s, project_id, ontology_id):
    r = s.get(f"{BASE}/model/list", params={"pageNum": 1, "pageSize": 100, "projectId": project_id})
    for m in r.json()["data"]["records"]:
        if m.get("modelName") == MODEL_NAME:
            print(f"[5/6] 复用已有模型: {MODEL_NAME} (id={m['id']})")
            return m["id"]
    r = s.post(f"{BASE}/model/add", json={
        "projectId": project_id,
        "modelName": MODEL_NAME,
        "modelDescription": "AFSIM 风格战术级军事仿真图谱，覆盖平台/传感器/武器/指挥/目标要素",
        "ontologyId": ontology_id,
    })
    mid = r.json()["data"]["id"]
    print(f"[5/6] 创建模型: {MODEL_NAME} (id={mid})")
    return mid


def _csv_bytes(columns, rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(columns)
    for row in rows:
        w.writerow(row)
    return buf.getvalue().encode("utf-8")


def _upload(s, filename, content_bytes):
    r = s.post(f"{BASE}/extraction/structure/parse",
               files={"file": (filename, content_bytes, "text/csv")})
    data = r.json()
    if data.get("code") != 0:
        raise RuntimeError(f"文件上传失败: {data}")
    return data["data"]["fileKey"]


def _extract(s, project_id, model_id, file_key, entity_mappings, relation_mappings):
    r = s.post(f"{BASE}/extraction/structure", json={
        "projectId": project_id,
        "modelId": model_id,
        "fileKey": file_key,
        "entityMappings": entity_mappings,
        "relationMappings": relation_mappings,
    })
    data = r.json()
    if data.get("code") != 0:
        raise RuntimeError(f"结构化抽取失败: {data}")
    return data["data"]


def _extract_all(s, project_id, model_id):
    print("[6/6] 结构化抽取开始...")
    # 实体抽取
    for etype, spec in ENTITY_DATA.items():
        cols = spec["columns"]
        prop_maps = [{"sourceColumn": c, "targetProperty": c} for c in cols[1:]]
        em = [{"entityTypeName": etype, "nameColumn": cols[0], "propertyMappings": prop_maps}]
        fk = _upload(s, f"{etype}.csv", _csv_bytes(cols, spec["rows"]))
        res = _extract(s, project_id, model_id, fk, em, [])
        result = res.get("result") or "{}"
        print(f"  实体[{etype}] 写入完成, taskId={res.get('id')}")
    # 关系抽取
    for rtype, rows in RELATION_DATA.items():
        cols = ["head", "tail"]
        rm = [{
            "relationTypeName": rtype,
            "headNameColumn": "head",
            "tailNameColumn": "tail",
            "headEntityTypeName": None,
            "tailEntityTypeName": None,
            "propertyMappings": [],
        }]
        fk = _upload(s, f"{rtype}.csv", _csv_bytes(cols, rows))
        res = _extract(s, project_id, model_id, fk, [], rm)
        print(f"  关系[{rtype}] 写入完成, taskId={res.get('id')}")


if __name__ == "__main__":
    main()
