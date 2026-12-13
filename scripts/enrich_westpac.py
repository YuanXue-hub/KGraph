#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""西太平洋态势图谱 —— 数据补全。

补齐首轮验证暴露的两个数据缺口：
1. 军事基地与地理区域缺少「位于」关系（导致目标识别 Q1 无法定位美军平台区域）
2. F-35A 与第35战斗机联队缺少「隶属」关系（导致关联分析 Q4 部队归属缺失）
并补全中国方主要平台的归属关系，使辅助决策更完整。
"""
import csv
import io
import sys

import requests

BASE = "http://localhost:8888/api"
ONTOLOGY_NAME = "西太平洋军事态势本体"
MODEL_ID = 2131716886746906626
PROJECT_ID = 2131716886696574978

# 新增关系类型
NEW_RELATION_TYPES = [
    {"name": "位于", "description": "军事基地所在的地理区域", "source": "军事基地", "target": "地理区域"},
]

# 补充关系数据
RELATION_DATA = {
    "位于": [
        ["横须贺海军基地", "日本周边"],
        ["三泽空军基地", "日本周边"],
        ["圣迭戈海军基地", "美国西海岸"],
    ],
    "隶属": [
        ["F-35A闪电II", "第35战斗机联队"],
        ["歼-20隐身战斗机", "中国"],
        ["歼-15舰载战斗机", "中国"],
        ["歼-35舰载隐身战斗机", "中国"],
        ["福建舰", "中国"],
        ["055型珠海舰", "中国"],
        ["052D驱逐舰", "中国"],
        ["东风-21D反舰弹道导弹", "中国"],
        ["东风-26中远程弹道导弹", "中国"],
        ["乔治华盛顿号航母CVN-73", "美国"],
        ["B-21突袭者", "美国"],
        ["B-52H同温层堡垒", "美国"],
    ],
}

# 补充区域实体（美国西海岸）
NEW_REGION = ["美国西海岸", "海域"]


def main():
    s = requests.Session()
    r = s.post(f"{BASE}/user/login", json={"userAccount": "admin", "userPassword": "12345678"})
    if r.json().get("code") != 0:
        print("[失败] 登录失败")
        sys.exit(1)

    # 1. 找到本体
    r = s.get(f"{BASE}/ontology/list")
    ontology_id = None
    for o in r.json().get("data", []):
        if o.get("name") == ONTOLOGY_NAME:
            ontology_id = o["id"]
            break
    if not ontology_id:
        print("[失败] 未找到本体")
        sys.exit(1)

    # 2. 实体类型 id 映射
    r = s.get(f"{BASE}/ontology/entityType/list", params={"ontologyId": ontology_id})
    id_map = {e["entityName"]: e["id"] for e in r.json().get("data", [])}

    # 3. 补充「位于」关系类型
    r = s.get(f"{BASE}/ontology/relationType/list", params={"ontologyId": ontology_id})
    existing_rt = {e["relationName"] for e in r.json().get("data", [])}
    for rt in NEW_RELATION_TYPES:
        if rt["name"] in existing_rt:
            continue
        s.post(f"{BASE}/ontology/relationType/add", json={
            "ontologyId": ontology_id,
            "relationName": rt["name"],
            "description": rt["description"],
            "sourceEntityTypeId": id_map.get(rt["source"]),
            "targetEntityTypeId": id_map.get(rt["target"]),
            "sortOrder": 99,
        })
    print("[1/3] 关系类型补充完成")

    # 4. 补充「美国西海岸」区域实体
    _extract_entities(s, "地理区域", ["name", "regionType"], [[NEW_REGION[0], NEW_REGION[1]]])
    print("[2/3] 补充区域实体完成")

    # 5. 补充关系数据
    for rtype, rows in RELATION_DATA.items():
        _extract_relations(s, rtype, rows)
        print(f"  关系[{rtype}] 补充 {len(rows)} 条")
    print("[3/3] 关系数据补充完成")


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
        raise RuntimeError(f"上传失败: {data}")
    return data["data"]["fileKey"]


def _extract_entities(s, etype, cols, rows):
    prop_maps = [{"sourceColumn": c, "targetProperty": c} for c in cols[1:]]
    em = [{"entityTypeName": etype, "nameColumn": cols[0], "propertyMappings": prop_maps}]
    fk = _upload(s, f"{etype}_supp.csv", _csv_bytes(cols, rows))
    s.post(f"{BASE}/extraction/structure", json={
        "projectId": PROJECT_ID, "modelId": MODEL_ID, "fileKey": fk,
        "entityMappings": em, "relationMappings": [],
    })


def _extract_relations(s, rtype, rows):
    cols = ["head", "tail"]
    rm = [{
        "relationTypeName": rtype,
        "headNameColumn": "head", "tailNameColumn": "tail",
        "headEntityTypeName": None, "tailEntityTypeName": None,
        "propertyMappings": [],
    }]
    fk = _upload(s, f"{rtype}_supp.csv", _csv_bytes(cols, rows))
    s.post(f"{BASE}/extraction/structure", json={
        "projectId": PROJECT_ID, "modelId": MODEL_ID, "fileKey": fk,
        "entityMappings": [], "relationMappings": rm,
    })


if __name__ == "__main__":
    main()
