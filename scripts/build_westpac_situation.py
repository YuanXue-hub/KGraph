#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""构建「西太平洋军事态势与目标分析」本体 + 图谱模型 + 结构化抽取数据。

参考 Palantir Gotham 军事情报分析方法论：多源公开情报（装备参数、部队部署、
态势事件）融合为统一作战图，支撑目标识别、威胁评估与辅助决策。

数据来源：公开报道（国防部例行记者会、新华网、人民网、USNI News、ChinaDaily 等）。
所有实体与参数均来自公开可查信息，非涉密数据。

流程（全部走 KGraph 现有 HTTP API，幂等可重复运行）：
  1. 登录 admin
  2. 查找/创建本体「西太平洋军事态势本体」
  3. 查找/创建 8 个实体类型、8 个关系类型
  4. 查找/创建项目「西太平洋军事态势分析」
  5. 查找/创建图谱模型（绑定本体）
  6. 逐实体类型、逐关系类型上传 CSV 并执行结构化抽取，写入 Neo4j
"""
import csv
import io
import sys

import requests

BASE = "http://localhost:8888/api"
ONTOLOGY_NAME = "西太平洋军事态势本体"
PROJECT_NAME = "西太平洋军事态势分析"
MODEL_NAME = "西太平洋态势图谱模型"

# ============================================================================
# 实体类型定义（Gotham 风格：平台/传感器/武器/基地/部队/事件/区域/作战方）
# ============================================================================
ENTITY_TYPES = [
    {"name": "作战平台", "description": "航母、驱逐舰、战机、导弹等作战单元", "color": "#409EFF"},
    {"name": "传感器", "description": "相控阵雷达、声呐等探测设备", "color": "#E6A23C"},
    {"name": "武器", "description": "导弹、鱼雷等打击武器", "color": "#F56C6C"},
    {"name": "军事基地", "description": "海军基地、空军基地等驻泊/部署节点", "color": "#67C23A"},
    {"name": "部队单位", "description": "舰队、编队、联队等编制单位", "color": "#909399"},
    {"name": "态势事件", "description": "训练、巡航、部署、编制调整等时态事件", "color": "#FF4D4F"},
    {"name": "地理区域", "description": "南海、台海、西太平洋等作战海域", "color": "#2F54EB"},
    {"name": "作战方", "description": "国家/地区等行为主体", "color": "#8B5CF6"},
]

# 关系类型定义：source/target 用实体类型 name（空字符串=任意类型）
RELATION_TYPES = [
    {"name": "装备", "description": "平台装备传感器或武器载荷", "source": "作战平台", "target": ""},
    {"name": "隶属", "description": "平台/单位对上级单位或作战方的隶属关系", "source": "", "target": ""},
    {"name": "部署于", "description": "平台部署/驻泊于某基地", "source": "", "target": "军事基地"},
    {"name": "探测", "description": "传感器探测到某平台目标", "source": "传感器", "target": "作战平台"},
    {"name": "打击", "description": "武器/平台打击某平台目标", "source": "", "target": "作战平台"},
    {"name": "威胁", "description": "武器/平台对某平台构成威胁", "source": "", "target": "作战平台"},
    {"name": "参与", "description": "平台参与某态势事件", "source": "作战平台", "target": "态势事件"},
    {"name": "发生于", "description": "事件发生于某地理区域", "source": "态势事件", "target": "地理区域"},
]

# ============================================================================
# 实体数据（公开真实参数，来源见行内注释）
# ============================================================================
ENTITY_DATA = {
    "作战平台": {
        "columns": ["name", "platformType", "side", "spec"],
        "rows": [
            # 中国海军（国防部/央广网公开）
            ["辽宁舰", "航空母舰", "中国", "舷号16，6万吨级，瓦良格号续建"],
            ["山东舰", "航空母舰", "中国", "舷号17，排水量6万余吨，常规动力，2019年入列"],
            ["福建舰", "航空母舰", "中国", "舷号18，满载排水量8万余吨，电磁弹射+阻拦装置"],
            ["055型珠海舰", "导弹驱逐舰", "中国", "排水量1万余吨，112个垂发单元，巡航导弹射程约1000公里"],
            ["052D驱逐舰", "导弹驱逐舰", "中国", "中华神盾，舰载相控阵雷达"],
            ["歼-20隐身战斗机", "隐身战斗机", "中国", "长21.2米，最大速度2.0马赫"],
            ["歼-15舰载战斗机", "舰载战斗机", "中国", "重型舰载机，辽宁舰/山东舰主力"],
            ["歼-35舰载隐身战斗机", "舰载隐身战斗机", "中国", "福建舰配套隐身舰载机"],
            # 美军（USNI/人民网/新华网公开）
            ["乔治华盛顿号航母CVN-73", "航空母舰", "美国", "尼米兹级核动力航母，母港日本横须贺"],
            ["F-35A闪电II", "隐身战斗机", "美国", "计划48架部署日本三泽基地，2026年3月首批4架抵达"],
            ["B-21突袭者", "战略轰炸机", "美国", "下一代隐身战略轰炸机"],
            ["B-52H同温层堡垒", "战略轰炸机", "美国", "远程战略轰炸机"],
        ],
    },
    "传感器": {
        "columns": ["name", "sensorType", "detectRangeKm"],
        "rows": [
            ["有源相控阵雷达", "有源相控阵雷达", 400],
            ["舰载相控阵雷达", "舰载有源相控阵雷达", 400],
        ],
    },
    "武器": {
        "columns": ["name", "weaponType", "rangeKm"],
        "rows": [
            ["霹雳-15空空导弹", "中远程空空导弹", 200],
            ["霹雳-15E空空导弹", "出口型空空导弹", 145],
            ["鹰击-18反舰导弹", "反舰巡航导弹", 540],
            ["东风-21D反舰弹道导弹", "反舰弹道导弹", 1500],
            ["东风-26中远程弹道导弹", "中远程弹道导弹", 4000],
            ["长剑-20巡航导弹", "巡航导弹", 1000],
        ],
    },
    "军事基地": {
        "columns": ["name", "location", "side"],
        "rows": [
            ["横须贺海军基地", "日本神奈川县", "美国"],
            ["三泽空军基地", "日本青森县", "美国"],
            ["圣迭戈海军基地", "美国加利福尼亚州", "美国"],
        ],
    },
    "部队单位": {
        "columns": ["name", "unitType", "side"],
        "rows": [
            ["辽宁舰航母编队", "航母编队", "中国"],
            ["山东舰航母编队", "航母编队", "中国"],
            ["第5舰载机联队CVW-5", "舰载机联队", "美国"],
            ["第35战斗机联队", "战斗机联队", "美国"],
            ["美国海军第九舰队", "舰队", "美国"],
        ],
    },
    "态势事件": {
        "columns": ["name", "eventType", "eventTime"],
        "rows": [
            ["福建舰电磁弹射舰载机训练", "训练", "2026"],
            ["辽宁舰编队远海实战化训练", "训练", "2026-06"],
            ["山东舰编队访问香港", "访问", "2026"],
            ["美国海军组建第九舰队", "编制调整", "2026"],
            ["F-35A部署三泽基地", "部署", "2026-03-28"],
            ["乔治华盛顿号航母南海巡航", "巡航", "2026-11-30"],
        ],
    },
    "地理区域": {
        "columns": ["name", "regionType"],
        "rows": [
            ["南海", "海域"],
            ["台海", "海域"],
            ["西太平洋", "大洋"],
            ["日本周边", "海域"],
        ],
    },
    "作战方": {
        "columns": ["name", "sideType"],
        "rows": [
            ["中国", "国家"],
            ["美国", "国家"],
            ["日本", "国家"],
        ],
    },
}

# ============================================================================
# 关系数据（head/tail 引用实体 name）
# ============================================================================
RELATION_DATA = {
    "装备": [
        ["歼-20隐身战斗机", "有源相控阵雷达"],
        ["歼-20隐身战斗机", "霹雳-15空空导弹"],
        ["055型珠海舰", "舰载相控阵雷达"],
        ["055型珠海舰", "鹰击-18反舰导弹"],
        ["055型珠海舰", "长剑-20巡航导弹"],
        ["052D驱逐舰", "舰载相控阵雷达"],
        ["052D驱逐舰", "鹰击-18反舰导弹"],
        ["F-35A闪电II", "有源相控阵雷达"],
    ],
    "隶属": [
        ["辽宁舰", "辽宁舰航母编队"],
        ["山东舰", "山东舰航母编队"],
        ["第5舰载机联队CVW-5", "乔治华盛顿号航母CVN-73"],
        ["辽宁舰航母编队", "中国"],
        ["山东舰航母编队", "中国"],
        ["第5舰载机联队CVW-5", "美国"],
        ["第35战斗机联队", "美国"],
        ["美国海军第九舰队", "美国"],
    ],
    "部署于": [
        ["乔治华盛顿号航母CVN-73", "横须贺海军基地"],
        ["F-35A闪电II", "三泽空军基地"],
        ["第35战斗机联队", "三泽空军基地"],
    ],
    "探测": [
        ["有源相控阵雷达", "F-35A闪电II"],
        ["有源相控阵雷达", "B-21突袭者"],
        ["舰载相控阵雷达", "F-35A闪电II"],
        ["舰载相控阵雷达", "B-52H同温层堡垒"],
    ],
    "打击": [
        ["东风-21D反舰弹道导弹", "乔治华盛顿号航母CVN-73"],
        ["东风-26中远程弹道导弹", "乔治华盛顿号航母CVN-73"],
        ["歼-20隐身战斗机", "F-35A闪电II"],
        ["055型珠海舰", "乔治华盛顿号航母CVN-73"],
    ],
    "威胁": [
        ["东风-21D反舰弹道导弹", "乔治华盛顿号航母CVN-73"],
        ["东风-26中远程弹道导弹", "横须贺海军基地"],
        ["B-21突袭者", "辽宁舰"],
        ["B-52H同温层堡垒", "山东舰"],
    ],
    "参与": [
        ["福建舰", "福建舰电磁弹射舰载机训练"],
        ["辽宁舰", "辽宁舰编队远海实战化训练"],
        ["山东舰", "山东舰编队访问香港"],
        ["乔治华盛顿号航母CVN-73", "乔治华盛顿号航母南海巡航"],
        ["F-35A闪电II", "F-35A部署三泽基地"],
    ],
    "发生于": [
        ["辽宁舰编队远海实战化训练", "西太平洋"],
        ["山东舰编队访问香港", "南海"],
        ["乔治华盛顿号航母南海巡航", "南海"],
        ["F-35A部署三泽基地", "日本周边"],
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

    # 2. 本体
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
        "description": "西太平洋军事态势与目标分析本体，参考 Palantir Gotham 情报分析框架，覆盖作战平台、传感器、武器、基地、部队、态势事件等要素，支撑目标识别与威胁评估",
        "domain": "军事态势",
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
        "projectDescription": "基于公开情报的西太平洋军事态势图谱，用于目标识别与威胁评估辅助决策",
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
        "modelDescription": "Palantir Gotham 风格西太平洋态势图谱，覆盖平台/传感器/武器/基地/部队/事件",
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
    for etype, spec in ENTITY_DATA.items():
        cols = spec["columns"]
        prop_maps = [{"sourceColumn": c, "targetProperty": c} for c in cols[1:]]
        em = [{"entityTypeName": etype, "nameColumn": cols[0], "propertyMappings": prop_maps}]
        fk = _upload(s, f"{etype}.csv", _csv_bytes(cols, spec["rows"]))
        _extract(s, project_id, model_id, fk, em, [])
        print(f"  实体[{etype}] 写入 {len(spec['rows'])} 个")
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
        _extract(s, project_id, model_id, fk, [], rm)
        print(f"  关系[{rtype}] 写入 {len(rows)} 条")


if __name__ == "__main__":
    main()
