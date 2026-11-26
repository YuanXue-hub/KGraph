#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_legal_demo.py — 构建「法律本体」OWL(真实法规数据集)并导入 KGraph(Neo4j + MySQL)，
验证命题 A：法规效力状态与沿革追踪。

外部一次性脚本，不改动 KGraph 项目源码。幂等：重复运行前按固定 ID 清理旧数据。

法律本体命名空间 urn:chengchuan:legal# (前缀 legal)，实例 IRI 形如
urn:chengchuan:legal:entity:ClassName:ID。

数据：约 20+ 部真实法律法规(法律/行政法规/司法解释)，覆盖劳动法/民法/商法/
社会保险/知识产权/刑法/行政法等领域，含修订沿革、废止替代、司法解释、条款、术语。

用法: python3 run_legal_demo.py
"""
import datetime as dtm
import sys
from collections import Counter, OrderedDict

import pymysql
from neo4j import GraphDatabase
from rdflib import Graph, Namespace, RDF, RDFS, OWL, URIRef, Literal
from rdflib.namespace import XSD

# ----------------------------------------------------------------------------
# 配置
# ----------------------------------------------------------------------------
NS = "urn:chengchuan:legal#"
ENT = "urn:chengchuan:legal:entity:"
legal = Namespace(NS)

OUT_DIR = "/Users/Yuan/xy_workspace/2.projects/java/KGraph/docs/参考/legal"
OWL_PATH = OUT_DIR + "/法律本体.owl"

MYSQL = dict(host="127.0.0.1", port=3306, user="root", password="123456",
             database="kgraph", charset="utf8mb4")
NEO4J = dict(uri="bolt://localhost:7687", user="neo4j", password="demodemo")

PROJECT_ID = 2026112500001
MODEL_ID = 2026112500002
ET_ID_BASE = 2026112500100
RT_ID_BASE = 2026112500200

PROJECT_NAME = "法律本体演示项目"
MODEL_NAME = "法律规范效力追踪本体"
CREATE_BY = 1

CLASS_ZH = {
    "LegalNorm": "法律规范", "Law": "法律", "AdministrativeRegulation": "行政法规",
    "JudicialInterpretation": "司法解释", "RegulationVersion": "法规版本",
    "Article": "条款", "Term": "术语", "Authority": "发布机关", "Topic": "主题领域",
}
PROP_ZH = {
    "hasVersion": "有版本", "revisedFrom": "修订自", "repeals": "废止",
    "interprets": "解释", "issuedBy": "发布机关", "hasSubject": "主题",
    "hasArticle": "含条款", "definesTerm": "定义术语", "references": "引用",
}
RANK_ZH = {"Law": "法律", "AdministrativeRegulation": "行政法规",
           "JudicialInterpretation": "司法解释"}
CLASS_SORT = ["Topic", "Authority", "LegalNorm", "Law", "AdministrativeRegulation",
              "JudicialInterpretation", "RegulationVersion", "Article", "Term"]
PROP_SORT = ["hasSubject", "issuedBy", "hasVersion", "revisedFrom", "repeals",
             "interprets", "references", "hasArticle", "definesTerm"]
CLASS_COLOR = ["#165dff", "#00b42c", "#ff7d00", "#722ed1", "#14c9c9",
               "#f53f3f", "#3491fa", "#9fdb1d", "#d91ad9"]
CLASS_ICON = {
    "Topic": "tag", "Authority": "bank", "LegalNorm": "book", "Law": "book",
    "AdministrativeRegulation": "book", "JudicialInterpretation": "document",
    "RegulationVersion": "clock", "Article": "list", "Term": "dictionary",
}
VT_FROM_RULES = {"hasVersion": ("target", "effectiveDate")}

BATCH = 500


# ----------------------------------------------------------------------------
# 数据：主题 / 机关 / 术语 / 法律法规
# ----------------------------------------------------------------------------
TOPICS = ["劳动法", "民法", "商法", "社会保险", "知识产权", "刑法", "行政法", "诉讼法"]

AUTHORITIES = {
    "全国人大": "全国人民代表大会",
    "全国人大常委会": "全国人民代表大会常务委员会",
    "国务院": "国务院",
    "人社部": "人力资源和社会保障部",
    "最高法": "最高人民法院",
    "最高检": "最高人民检察院",
    "市场监管总局": "国家市场监督管理总局",
    "司法部": "司法部",
}

TERMS = {
    "用人单位": "与劳动者建立劳动关系的企业、个体经济组织、民办非企业单位等组织。",
    "劳动者": "与用人单位建立劳动关系的自然人。",
    "劳动关系": "用人单位招用劳动者为其成员，劳动者在用人单位的管理下提供有报酬的劳动而产生的权利义务关系。",
    "劳动合同": "劳动者与用人单位确立劳动关系、明确双方权利和义务的协议。",
    "工作时间": "劳动者为用人单位提供劳动的时间。",
    "工资": "用人单位依据劳动合同约定，以货币形式支付给劳动者的劳动报酬。",
    "社会保险": "国家通过立法建立的，对劳动者在年老、疾病、工伤、失业、生育等情况下提供物质帮助的社会保障制度。",
    "工伤": "职工在工作时间和工作场所内，因工作原因受到的事故伤害和职业病。",
    "劳动争议": "劳动者与用人单位之间因劳动权利义务发生的争议。",
    "民事主体": "依照法律规定，能够享有民事权利和承担民事义务的自然人、法人和非法人组织。",
    "法人": "具有民事权利能力和民事行为能力，依法独立享有民事权利和承担民事义务的组织。",
    "合同": "平等主体的自然人、法人、其他组织之间设立、变更、终止民事权利义务关系的协议。",
    "知识产权": "民事主体对智力劳动成果依法享有的专有权利。",
    "专利": "专利权人对发明创造依法享有的专有权利。",
    "商标": "用于区别商品或服务来源的标志。",
    "行政处罚": "行政机关依法对违反行政管理秩序的公民、法人或者其他组织，以减损权益或增加义务的方式予以惩戒的行为。",
}

# 法律法规：versions 里 revisedFrom 是前一个版本索引(0-based)；articles 是 (条号, 内容, [定义术语])
LAWS = [
    dict(cls="Law", name="劳动法", docNumber="主席令第28号", title="中华人民共和国劳动法",
         issueDate="1994-07-05", topic="劳动法", authority="全国人大常委会",
         versions=[
             dict(label="劳动法（1995施行版）", effective="1995-01-01", expiry="2009-08-27"),
             dict(label="劳动法（2009修正版）", effective="2009-08-27", expiry="2018-12-29", revisedFrom=0),
             dict(label="劳动法（2018修正版）", effective="2018-12-29", revisedFrom=1),
         ],
         articles=[
             ("第三条", "劳动者享有平等就业和选择职业的权利、取得劳动报酬的权利、休息休假的权利、获得劳动安全卫生保护的权利、接受职业技能培训的权利、享受社会保险和福利的权利、提请劳动争议处理的权利以及法律规定的其他劳动权利。", ["劳动者"]),
             ("第三十六条", "国家实行劳动者每日工作时间不超过八小时、平均每周工作时间不超过四十四小时的工时制度。", ["工作时间"]),
             ("第五十条", "工资应当以货币形式按月支付给劳动者本人。不得克扣或者无故拖欠劳动者的工资。", ["工资"]),
         ]),
    dict(cls="Law", name="劳动合同法", docNumber="主席令第65号", title="中华人民共和国劳动合同法",
         issueDate="2007-06-29", topic="劳动法", authority="全国人大常委会",
         versions=[
             dict(label="劳动合同法（2008施行版）", effective="2008-01-01", expiry="2013-06-30"),
             dict(label="劳动合同法（2012修正版）", effective="2013-07-01", revisedFrom=0),
         ],
         articles=[
             ("第二条", "中华人民共和国境内的企业、个体经济组织、民办非企业单位等组织（以下称用人单位）与劳动者建立劳动关系，订立、履行、变更、解除或者终止劳动合同，适用本法。", ["用人单位", "劳动关系"]),
             ("第十条", "建立劳动关系，应当订立书面劳动合同。已建立劳动关系，未同时订立书面劳动合同的，应当自用工之日起一个月内订立书面劳动合同。", ["劳动合同"]),
             ("第八十二条", "用人单位自用工之日起超过一个月不满一年未与劳动者订立书面劳动合同的，应当向劳动者每月支付二倍的工资。", []),
         ],
         references=["劳动法"], repeals=["企业职工奖惩条例"]),
    dict(cls="Law", name="社会保险法", docNumber="主席令第35号", title="中华人民共和国社会保险法",
         issueDate="2010-10-28", topic="社会保险", authority="全国人大常委会",
         versions=[
             dict(label="社会保险法（2011施行版）", effective="2011-07-01", expiry="2018-12-29"),
             dict(label="社会保险法（2018修正版）", effective="2018-12-29", revisedFrom=0),
         ],
         articles=[
             ("第二条", "国家建立基本养老保险、基本医疗保险、工伤保险、失业保险、生育保险等社会保险制度，保障公民在年老、疾病、工伤、失业、生育等情况下依法从国家和社会获得物质帮助的权利。", ["社会保险"]),
             ("第五十八条", "用人单位应当自用工之日起三十日内为其职工向社会保险经办机构申请办理社会保险登记。", []),
         ]),
    dict(cls="Law", name="劳动争议调解仲裁法", docNumber="主席令第80号", title="中华人民共和国劳动争议调解仲裁法",
         issueDate="2007-12-29", topic="劳动法", authority="全国人大常委会",
         versions=[dict(label="劳动争议调解仲裁法（2008施行版）", effective="2008-05-01")],
         articles=[
             ("第二条", "中华人民共和国境内的用人单位与劳动者发生的下列劳动争议，适用本法：因确认劳动关系发生的争议；因订立、履行、变更、解除和终止劳动合同发生的争议等。", ["劳动争议"]),
             ("第五条", "发生劳动争议，当事人不愿协商、协商不成或者达成和解协议后不履行的，可以向调解组织申请调解；不愿调解、调解不成或者达成调解协议后不履行的，可以向劳动争议仲裁委员会申请仲裁；对仲裁裁决不服的，可以向人民法院提起诉讼。", []),
         ]),
    dict(cls="Law", name="就业促进法", docNumber="主席令第70号", title="中华人民共和国就业促进法",
         issueDate="2007-08-30", topic="劳动法", authority="全国人大常委会",
         versions=[
             dict(label="就业促进法（2008施行版）", effective="2008-01-01", expiry="2015-04-24"),
             dict(label="就业促进法（2015修正版）", effective="2015-04-24", revisedFrom=0),
         ],
         articles=[("第三条", "劳动者依法享有平等就业和自主择业的权利。劳动者就业，不因民族、种族、性别、宗教信仰等不同而受歧视。", [])]),
    dict(cls="AdministrativeRegulation", name="劳动合同法实施条例", docNumber="国务院令第535号",
         title="中华人民共和国劳动合同法实施条例", issueDate="2008-09-18", topic="劳动法", authority="国务院",
         versions=[dict(label="劳动合同法实施条例（2008施行版）", effective="2008-09-18")],
         articles=[
             ("第六条", "用人单位自用工之日起超过一个月不满一年未与劳动者订立书面劳动合同的，应当依照劳动合同法第八十二条的规定向劳动者每月支付两倍的工资，并与劳动者补订书面劳动合同。", []),
         ],
         references=["劳动合同法"]),
    dict(cls="AdministrativeRegulation", name="工伤保险条例", docNumber="国务院令第375号",
         title="工伤保险条例", issueDate="2003-04-27", topic="社会保险", authority="国务院",
         versions=[
             dict(label="工伤保险条例（2004施行版）", effective="2004-01-01", expiry="2010-12-20"),
             dict(label="工伤保险条例（2010修订版）", effective="2010-12-20", revisedFrom=0),
         ],
         articles=[
             ("第十四条", "职工有下列情形之一的，应当认定为工伤：在工作时间和工作场所内，因工作原因受到事故伤害的；工作时间前后在工作场所内，从事与工作有关的预备性或者收尾性工作受到事故伤害的等。", ["工伤"]),
         ]),
    dict(cls="AdministrativeRegulation", name="女职工劳动保护特别规定", docNumber="国务院令第619号",
         title="女职工劳动保护特别规定", issueDate="2012-04-28", topic="劳动法", authority="国务院",
         versions=[dict(label="女职工劳动保护特别规定（2012施行版）", effective="2012-04-28")],
         articles=[("第六条", "用人单位不得因女职工怀孕、生育、哺乳降低其工资、予以辞退、与其解除劳动或者聘用合同。", [])]),
    dict(cls="AdministrativeRegulation", name="企业职工奖惩条例", docNumber="国发〔1982〕59号",
         title="企业职工奖惩条例", issueDate="1982-04-10", topic="劳动法", authority="国务院",
         versions=[dict(label="企业职工奖惩条例（1982施行版）", effective="1982-04-10", expiry="2008-01-15")],
         articles=[("第三条", "企业实行奖惩制度，必须把思想政治工作同经济手段结合起来。", [])]),
    dict(cls="Law", name="民法典", docNumber="主席令第45号", title="中华人民共和国民法典",
         issueDate="2020-05-28", topic="民法", authority="全国人大",
         versions=[dict(label="民法典（2021施行版）", effective="2021-01-01")],
         articles=[
             ("第二条", "民法调整平等主体的自然人、法人和非法人组织之间的人身关系和财产关系。", ["民事主体"]),
             ("第五十七条", "法人是具有民事权利能力和民事行为能力，依法独立享有民事权利和承担民事义务的组织。", ["法人"]),
         ],
         repeals=["婚姻法", "合同法", "物权法", "侵权责任法", "民法通则"]),
    dict(cls="Law", name="婚姻法", docNumber="主席令第9号", title="中华人民共和国婚姻法",
         issueDate="1980-09-10", topic="民法", authority="全国人大",
         versions=[
             dict(label="婚姻法（1981施行版）", effective="1981-01-01", expiry="2001-04-28"),
             dict(label="婚姻法（2001修正版）", effective="2001-04-28", expiry="2021-01-01", revisedFrom=0),
         ],
         articles=[("第五条", "结婚必须男女双方完全自愿，不许任何一方对他方加以强迫或任何第三者加以干涉。", [])]),
    dict(cls="Law", name="合同法", docNumber="主席令第15号", title="中华人民共和国合同法",
         issueDate="1999-03-15", topic="民法", authority="全国人大",
         versions=[dict(label="合同法（1999施行版）", effective="1999-10-01", expiry="2021-01-01")],
         articles=[("第二条", "本法所称合同是平等主体的自然人、法人、其他组织之间设立、变更、终止民事权利义务关系的协议。", ["合同"])]),
    dict(cls="Law", name="物权法", docNumber="主席令第62号", title="中华人民共和国物权法",
         issueDate="2007-03-16", topic="民法", authority="全国人大",
         versions=[dict(label="物权法（2007施行版）", effective="2007-10-01", expiry="2021-01-01")],
         articles=[("第二条", "因物的归属和利用而产生的民事关系，适用本法。", [])]),
    dict(cls="Law", name="侵权责任法", docNumber="主席令第21号", title="中华人民共和国侵权责任法",
         issueDate="2009-12-26", topic="民法", authority="全国人大常委会",
         versions=[dict(label="侵权责任法（2010施行版）", effective="2010-07-01", expiry="2021-01-01")],
         articles=[("第二条", "侵害民事权益，应当依照本法承担侵权责任。", [])]),
    dict(cls="Law", name="民法通则", docNumber="主席令第37号", title="中华人民共和国民法通则",
         issueDate="1986-04-12", topic="民法", authority="全国人大",
         versions=[dict(label="民法通则（1987施行版）", effective="1987-01-01", expiry="2021-01-01")],
         articles=[("第四条", "民事活动应当遵循自愿、公平、等价有偿、诚实信用的原则。", [])]),
    dict(cls="Law", name="公司法", docNumber="主席令第15号", title="中华人民共和国公司法",
         issueDate="1993-12-29", topic="商法", authority="全国人大常委会",
         versions=[
             dict(label="公司法（1994施行版）", effective="1994-07-01", expiry="2006-01-01"),
             dict(label="公司法（2005修订版）", effective="2006-01-01", expiry="2014-03-01", revisedFrom=0),
             dict(label="公司法（2013修正版）", effective="2014-03-01", expiry="2018-10-26", revisedFrom=1),
             dict(label="公司法（2018修正版）", effective="2018-10-26", expiry="2024-07-01", revisedFrom=2),
             dict(label="公司法（2023修订版）", effective="2024-07-01", revisedFrom=3),
         ],
         articles=[("第三条", "公司是企业法人，有独立的法人财产，享有法人财产权。公司以其全部财产对公司的债务承担责任。", ["法人"])]),
    dict(cls="Law", name="著作权法", docNumber="主席令第26号", title="中华人民共和国著作权法",
         issueDate="1990-09-07", topic="知识产权", authority="全国人大常委会",
         versions=[
             dict(label="著作权法（1991施行版）", effective="1991-06-01", expiry="2010-04-01"),
             dict(label="著作权法（2010修正版）", effective="2010-04-01", expiry="2021-06-01", revisedFrom=0),
             dict(label="著作权法（2020修正版）", effective="2021-06-01", revisedFrom=1),
         ],
         articles=[("第三条", "本法所称的作品，是指文学、艺术和科学领域内具有独创性并能以一定形式表现的智力成果。", ["知识产权"])]),
    dict(cls="Law", name="专利法", docNumber="主席令第8号", title="中华人民共和国专利法",
         issueDate="1984-03-12", topic="知识产权", authority="全国人大常委会",
         versions=[
             dict(label="专利法（1985施行版）", effective="1985-04-01", expiry="2021-06-01"),
             dict(label="专利法（2020修正版）", effective="2021-06-01", revisedFrom=0),
         ],
         articles=[("第二条", "本法所称的发明创造是指发明、实用新型和外观设计。发明，是指对产品、方法或者其改进所提出的新的技术方案。", ["专利"])]),
    dict(cls="Law", name="商标法", docNumber="主席令第2号", title="中华人民共和国商标法",
         issueDate="1982-08-23", topic="知识产权", authority="全国人大常委会",
         versions=[
             dict(label="商标法（1983施行版）", effective="1983-03-01", expiry="2019-11-01"),
             dict(label="商标法（2019修正版）", effective="2019-11-01", revisedFrom=0),
         ],
         articles=[("第三条", "经商标局核准注册的商标为注册商标，商标注册人享有商标专用权，受法律保护。", ["商标"])]),
    dict(cls="Law", name="刑法", docNumber="主席令第83号", title="中华人民共和国刑法",
         issueDate="1979-07-01", topic="刑法", authority="全国人大",
         versions=[
             dict(label="刑法（1980施行版）", effective="1980-01-01", expiry="1997-10-01"),
             dict(label="刑法（1997修订版）", effective="1997-10-01", revisedFrom=0),
         ],
         articles=[("第三条", "法律明文规定为犯罪行为的，依照法律定罪处刑；法律没有明文规定为犯罪行为的，不得定罪处刑。", [])]),
    dict(cls="Law", name="行政处罚法", docNumber="主席令第63号", title="中华人民共和国行政处罚法",
         issueDate="1996-03-17", topic="行政法", authority="全国人大",
         versions=[
             dict(label="行政处罚法（1996施行版）", effective="1996-10-01", expiry="2021-07-15"),
             dict(label="行政处罚法（2021修订版）", effective="2021-07-15", revisedFrom=0),
         ],
         articles=[("第二条", "行政处罚是指行政机关依法对违反行政管理秩序的公民、法人或者其他组织，以减损权益或者增加义务的方式予以惩戒的行为。", ["行政处罚"])]),
    dict(cls="JudicialInterpretation", name="劳动争议司法解释（一）", docNumber="法释〔2020〕26号",
         title="最高人民法院关于审理劳动争议案件适用法律问题的解释（一）",
         issueDate="2020-12-29", topic="劳动法", authority="最高法",
         versions=[dict(label="劳动争议司法解释（一）（2021施行版）", effective="2021-01-01")],
         articles=[("第一条", "劳动者与用人单位之间发生的下列纠纷，属于劳动争议，当事人不服劳动争议仲裁机构作出的裁决，依法提起诉讼的，人民法院应予受理。", ["劳动争议"])],
         interprets=["劳动合同法", "劳动法", "劳动争议调解仲裁法"]),
    dict(cls="JudicialInterpretation", name="民法典时间效力规定", docNumber="法释〔2020〕15号",
         title="最高人民法院关于适用《中华人民共和国民法典》时间效力的若干规定",
         issueDate="2020-12-29", topic="民法", authority="最高法",
         versions=[dict(label="民法典时间效力规定（2021施行版）", effective="2021-01-01")],
         articles=[("第一条", "民法典施行后的法律事实引起的民事纠纷案件，适用民法典的规定。", [])],
         interprets=["民法典"]),
]


def slug(s):
    return "".join(c for c in (s or "") if c.isalnum() or "\u4e00" <= c <= "\u9fff")


# ----------------------------------------------------------------------------
# 1. 构建法律本体 OWL（数据驱动）
# ----------------------------------------------------------------------------
def build_owl():
    print("[0/6] 构建法律本体 OWL(内存)...")
    g = Graph()
    g.bind("legal", legal)

    # 类
    for name, zh, parent in [
        ("LegalNorm", "法律规范", None), ("Law", "法律", "LegalNorm"),
        ("AdministrativeRegulation", "行政法规", "LegalNorm"),
        ("JudicialInterpretation", "司法解释", "LegalNorm"),
        ("RegulationVersion", "法规版本", None), ("Article", "条款", None),
        ("Term", "术语", None), ("Authority", "发布机关", None), ("Topic", "主题领域", None),
    ]:
        c = legal[name]
        g.add((c, RDF.type, OWL.Class))
        g.add((c, RDFS.label, Literal(zh, lang="zh-CN")))
        if parent:
            g.add((c, RDFS.subClassOf, legal[parent]))

    # 对象属性
    for name, zh, dom, rng in [
        ("hasVersion", "有版本", "LegalNorm", "RegulationVersion"),
        ("revisedFrom", "修订自", "RegulationVersion", "RegulationVersion"),
        ("repeals", "废止", "LegalNorm", "LegalNorm"),
        ("interprets", "解释", "JudicialInterpretation", "LegalNorm"),
        ("issuedBy", "发布机关", "LegalNorm", "Authority"),
        ("hasSubject", "主题", "LegalNorm", "Topic"),
        ("hasArticle", "含条款", "RegulationVersion", "Article"),
        ("definesTerm", "定义术语", "Article", "Term"),
        ("references", "引用", "LegalNorm", "LegalNorm"),
    ]:
        p = legal[name]
        g.add((p, RDF.type, OWL.ObjectProperty))
        g.add((p, RDFS.label, Literal(zh, lang="zh-CN")))
        g.add((p, RDFS.domain, legal[dom]))
        g.add((p, RDFS.range, legal[rng]))
    g.add((legal["revisedFrom"], RDF.type, OWL.IrreflexiveProperty))
    g.add((legal["repeals"], RDF.type, OWL.IrreflexiveProperty))

    # 数据属性
    for name, dom in [
        ("documentNumber", "LegalNorm"), ("title", "LegalNorm"), ("rank", "LegalNorm"),
        ("issueDate", "LegalNorm"), ("effectiveDate", "RegulationVersion"),
        ("expiryDate", "RegulationVersion"), ("articleNumber", "Article"),
        ("content", "Article"), ("preferredLabel", "Term"), ("definition", "Term"),
    ]:
        p = legal[name]
        g.add((p, RDF.type, OWL.DatatypeProperty))
        g.add((p, RDFS.domain, legal[dom]))

    def ind(cls, iid):
        iri = URIRef(ENT + cls + ":" + iid)
        g.add((iri, RDF.type, OWL.NamedIndividual))
        g.add((iri, RDF.type, legal[cls]))
        return iri

    def dp(iri, prop, val, dtype=XSD.string):
        g.add((iri, legal[prop], Literal(val, datatype=dtype)))

    def op(src, prop, dst):
        g.add((src, legal[prop], dst))

    # 主题
    topic_iri = {}
    for t in TOPICS:
        iri = ind("Topic", slug(t))
        g.add((iri, RDFS.label, Literal(t, lang="zh-CN")))
        topic_iri[t] = iri

    # 机关
    auth_iri = {}
    for short, full in AUTHORITIES.items():
        iri = ind("Authority", slug(short))
        g.add((iri, RDFS.label, Literal(full, lang="zh-CN")))
        auth_iri[short] = iri

    # 术语（去重）
    term_iri = {}
    for t, defn in TERMS.items():
        iri = ind("Term", slug(t))
        g.add((iri, RDFS.label, Literal(t, lang="zh-CN")))
        dp(iri, "preferredLabel", t)
        dp(iri, "definition", defn)
        term_iri[t] = iri

    # 法律法规 + 版本 + 条款
    law_iri = {}
    for L in LAWS:
        name, cls = L["name"], L["cls"]
        display = f"{name}（{L['docNumber']}）"
        iri = ind(cls, slug(name))
        g.add((iri, RDFS.label, Literal(display, lang="zh-CN")))
        dp(iri, "documentNumber", L["docNumber"])
        dp(iri, "title", L["title"])
        dp(iri, "rank", RANK_ZH[cls])
        dp(iri, "issueDate", L["issueDate"], XSD.date)
        op(iri, "issuedBy", auth_iri[L["authority"]])
        op(iri, "hasSubject", topic_iri[L["topic"]])
        law_iri[name] = iri

        ver_iris = []
        for i, v in enumerate(L["versions"]):
            viri = ind("RegulationVersion", slug(name) + "_v" + str(i + 1))
            g.add((viri, RDFS.label, Literal(v["label"], lang="zh-CN")))
            dp(viri, "effectiveDate", v["effective"], XSD.date)
            if v.get("expiry"):
                dp(viri, "expiryDate", v["expiry"], XSD.date)
            op(iri, "hasVersion", viri)
            ver_iris.append(viri)
        for i, v in enumerate(L["versions"]):
            if "revisedFrom" in v:
                op(ver_iris[i], "revisedFrom", ver_iris[v["revisedFrom"]])

        latest = ver_iris[-1]
        for j, (art_no, content, defines) in enumerate(L.get("articles", [])):
            airi = ind("Article", slug(name) + "_art" + str(j + 1))
            g.add((airi, RDFS.label, Literal(f"{name} {art_no}", lang="zh-CN")))
            dp(airi, "articleNumber", art_no)
            dp(airi, "content", content)
            op(latest, "hasArticle", airi)
            for tn in defines:
                op(airi, "definesTerm", term_iri[tn])

    # 文件间关系：repeals / interprets / references
    for L in LAWS:
        src = law_iri[L["name"]]
        for r in L.get("repeals", []):
            op(src, "repeals", law_iri[r])
        for it in L.get("interprets", []):
            op(src, "interprets", law_iri[it])
        for ref in L.get("references", []):
            op(src, "references", law_iri[ref])

    return g


# ----------------------------------------------------------------------------
# 2. 提取（复用）
# ----------------------------------------------------------------------------
def extract(g):
    print("[1/6] 解析 OWL Graph...")
    cc = lambda u: str(u).startswith(NS)
    ln = lambda u: str(u)[len(NS):]

    classes = OrderedDict()
    for s in g.subjects(RDF.type, OWL.Class):
        if not cc(s):
            continue
        name = ln(s)
        label = g.value(s, RDFS.label)
        classes[s] = {"name": name, "label": str(label) if label else CLASS_ZH.get(name, name),
                      "comment": "", "count": 0}

    obj_props = OrderedDict()
    for s in g.subjects(RDF.type, OWL.ObjectProperty):
        if not cc(s):
            continue
        name = ln(s)
        label = g.value(s, RDFS.label)
        obj_props[s] = {"name": name, "label": str(label) if label else PROP_ZH.get(name, name),
                        "domain": g.value(s, RDFS.domain), "range": g.value(s, RDFS.range),
                        "count": 0}

    instances = OrderedDict()
    edges = []
    data_counter = Counter()
    for s in g.subjects(RDF.type, OWL.NamedIndividual):
        cls_uri = None
        for t in g.objects(s, RDF.type):
            if t in classes:
                cls_uri = t
                break
        if cls_uri is None:
            continue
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
                    try:
                        v = o.toPython()
                    except Exception:
                        v = str(o)
                    if isinstance(v, (dtm.date, dtm.datetime)):
                        v = v.isoformat()
                    inst["props"][pname] = v
                    data_counter[pname] += 1
        if not inst["label"]:
            inst["label"] = str(s).rsplit(":", 1)[-1]
        instances[str(s)] = inst
        classes[cls_uri]["count"] += 1

    print(f"===== OWL 统计 =====")
    for cu, c in classes.items():
        print(f"  {c['name']:24s} -> {c['label']:6s} 实例数 {c['count']}")
    print(f"  对象属性 {len(obj_props)} 种 / 实例 {len(instances)} 个 / 关系 {len(edges)} 条 / "
          f"数据属性 {len(data_counter)} 种")
    return classes, obj_props, instances, edges


# ----------------------------------------------------------------------------
# 3-5. 清理 + 写入（复用）
# ----------------------------------------------------------------------------
def cleanup_mysql():
    print("[2/6] 清理 MySQL 旧数据(幂等)...")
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
        r = s.run("MATCH (n:Entity {modelId: $mid}) DETACH DELETE n RETURN count(n) AS c",
                  mid=MODEL_ID).single()
        print(f"      已删除 modelId={MODEL_ID} 旧节点 {r['c']} 个(含关系)")


def write_mysql(classes, obj_props, instances, edges):
    print("[4/6] 写入 MySQL 元数据...")
    now = "NOW()"
    conn = pymysql.connect(**MYSQL)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO graph_project (id, projectName, projectDescription, storageEngine,"
                " isConfiguredStorage, isGraphSpaceCreated, createBy, createTime, updateTime, isDeleted)"
                " VALUES (%s,%s,%s,'neo4j',1,1,%s," + now + "," + now + ",0)",
                (PROJECT_ID, PROJECT_NAME,
                 "法律本体演示：法规效力状态与沿革追踪（20+部法律/行政法规/司法解释，含修订沿革、废止替代、司法解释、条款、术语）",
                 CREATE_BY))
            cur.execute(
                "INSERT INTO graph_model (id, projectId, modelName, modelDescription, version,"
                " entityCount, relationCount, createBy, createTime, updateTime, isDeleted)"
                " VALUES (%s,%s,%s,%s,1,%s,%s,%s," + now + "," + now + ",0)",
                (MODEL_ID, PROJECT_ID, MODEL_NAME,
                 f"导入自 法律本体.owl（urn:chengchuan:legal#），实例 {len(instances)} 个 / 关系 {len(edges)} 条",
                 len(classes), len(obj_props), CREATE_BY))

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
                    (et_id, MODEL_ID, c["label"], f"OWL 类 {c['name']}",
                     CLASS_COLOR[i % len(CLASS_COLOR)], CLASS_ICON.get(c["name"], ""), i + 1))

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
        print(f"      graph_project 1 行, graph_model 1 行, "
              f"graph_entity_type {len(cls_ids)} 行, graph_relation_type {len(ordered_props)} 行")
    finally:
        conn.close()


def sanitize_label(s):
    return "".join(c for c in (s or "") if c.isalnum() or "\u4e00" <= c <= "\u9fff").strip()


def write_neo4j(driver, classes, obj_props, instances, edges):
    print("[5/6] 写入 Neo4j 节点/关系...")
    now = dtm.datetime.now().isoformat(timespec="seconds")
    with driver.session() as s:
        for iri, inst in instances.items():
            cname = classes[inst["cls"]]["label"]
            extra = sanitize_label(cname)
            label_clause = f":Entity:`{extra}`" if extra else ":Entity"
            ev = sorted(inst["evidences"])
            q = (f"MERGE (n{label_clause} {{modelId: $mid, iri: $iri}}) "
                 f"SET n.name = $name, n.canonicalName = $name, n.type = $type, "
                 f"    n.source = 'owl_import', n.evidenceTexts = $ev, n.mentions = $ev, "
                 f"    n.createTime = $now, n.updateTime = $now "
                 f"SET n += $props")
            s.run(q, iri=iri, name=inst["label"], type=cname, ev=ev,
                  props=inst["props"], mid=MODEL_ID, now=now).consume()
        print(f"      节点写入 {len(instances)} 个")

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
            rel_rows.append({"src": src, "dst": dst, "relName": m["label"], "vtFrom": vt})
        q = ("UNWIND $rows AS row "
             "MATCH (a:Entity {modelId: $mid, iri: row.src}) "
             "MATCH (b:Entity {modelId: $mid, iri: row.dst}) "
             "CREATE (a)-[r:RELATION {"
             "  modelId: $mid, relationType: row.relName, type: row.relName,"
             "  predicate: row.relName, source: 'owl_import',"
             "  vt_from: row.vtFrom, vt_to: '',"
             "  evidenceText: '', confidence: 1.0,"
             "  createTime: $now, updateTime: $now}]->(b)")
        for i in range(0, len(rel_rows), BATCH):
            part = rel_rows[i:i + BATCH]
            s.run(q, rows=part, mid=MODEL_ID, now=now).consume()
        print(f"      关系写入 {len(rel_rows)} 条 (:RELATION)")


# ----------------------------------------------------------------------------
# 6. 验证（适配大数据：总量统计 + 抽样）
# ----------------------------------------------------------------------------
def verify(driver):
    print("\n[6/6] 验证：效力状态与沿革追踪")
    with driver.session() as s:
        n = s.run("MATCH (n:Entity {modelId:$mid}) RETURN count(n) AS c", mid=MODEL_ID).single()["c"]
        r = s.run("MATCH ()-[r:RELATION {modelId:$mid}]->() RETURN count(r) AS c", mid=MODEL_ID).single()["c"]
        print(f"  节点数 {n}，关系数 {r}")

        print("  实体类型分布:")
        for rec in s.run("MATCH (n:Entity {modelId:$mid}) RETURN n.type AS t, count(*) AS c "
                         "ORDER BY c DESC", mid=MODEL_ID):
            print(f"    {rec['t']:8s} {rec['c']}")

        print("  关系类型分布:")
        for rec in s.run("MATCH ()-[r:RELATION {modelId:$mid}]->() RETURN r.relationType AS t, count(*) AS c "
                         "ORDER BY c DESC", mid=MODEL_ID):
            print(f"    {rec['t']:8s} {rec['c']}")

        print("\n  (a) 公司法版本沿革链（最长沿革，5 个版本）:")
        for rec in s.run(
                "MATCH (a:Entity {modelId:$mid, name:'公司法（主席令第15号）'})"
                "-[:RELATION {relationType:'有版本'}]->(v:Entity)"
                "OPTIONAL MATCH (v)-[:RELATION {relationType:'修订自'}]->(prev:Entity)"
                "RETURN v.name AS 版本, v.effectiveDate AS 生效, prev.name AS 修订自 ORDER BY 生效", mid=MODEL_ID):
            print(f"    {rec['版本']} | 生效 {rec['生效']} | 修订自 {rec['修订自'] or '—'}")

        print("\n  (b) 民法典废止的旧法（repeals）:")
        for rec in s.run(
                "MATCH (x:Entity {modelId:$mid})<-[r:RELATION {relationType:'废止'}]-(y:Entity)"
                "RETURN y.name AS 废止者, x.name AS 被废止 ORDER BY 被废止", mid=MODEL_ID):
            print(f"    {rec['废止者']} 废止了 《{rec['被废止']}》")

        print("\n  (c) 司法解释 → 被解释法律:")
        for rec in s.run(
                "MATCH (i:Entity {modelId:$mid})-[:RELATION {relationType:'解释'}]->(l:Entity)"
                "RETURN i.name AS 司法解释, l.name AS 被解释法律 ORDER BY 司法解释, 被解释法律", mid=MODEL_ID):
            print(f"    {rec['司法解释']} → {rec['被解释法律']}")

        print("\n  (d) 现行有效法律数量（版本链末端 + 未被废止）:")
        rec = s.run(
            "MATCH (a:Entity {modelId:$mid})-[:RELATION {relationType:'有版本'}]->(v:Entity) "
            "WHERE NOT (v)<-[:RELATION {relationType:'修订自'}]-(:Entity) "
            "AND NOT (a)<-[:RELATION {relationType:'废止'}]-(:Entity) "
            "RETURN count(DISTINCT a) AS c", mid=MODEL_ID).single()
        print(f"    现行有效的法规文件 {rec['c']} 部")

        print("\n  (e) 术语定义抽样（前 5 个）:")
        for rec in s.run(
                "MATCH (art:Entity {modelId:$mid})-[:RELATION {relationType:'定义术语'}]->(t:Entity)"
                "RETURN t.name AS 术语, t.definition AS 定义 LIMIT 5", mid=MODEL_ID):
            print(f"    「{rec['术语']}」= {rec['定义']}")


def main():
    g = build_owl()
    g.serialize(destination=OWL_PATH, format="xml")
    print(f"      OWL 已序列化: {OWL_PATH}")

    classes, obj_props, instances, edges = extract(g)
    if not instances or not edges:
        print("解析结果为空，终止", file=sys.stderr)
        sys.exit(1)

    driver = GraphDatabase.driver(NEO4J["uri"], auth=(NEO4J["user"], NEO4J["password"]))
    try:
        cleanup_mysql()
        cleanup_neo4j(driver)
        write_mysql(classes, obj_props, instances, edges)
        write_neo4j(driver, classes, obj_props, instances, edges)
        verify(driver)
        print("\n===== 导入完成 =====")
        print(f"projectId = {PROJECT_ID}  modelId = {MODEL_ID}")
        print(f"实体 {len(instances)} 个 / 关系 {len(edges)} 条 / "
              f"实体类型 {len(classes)} 种 / 关系类型 {len(obj_props)} 种")
        print("前端刷新即可在「法律本体演示项目」下查看该图。")
    finally:
        driver.close()


if __name__ == "__main__":
    main()
