"""extraction_validator 只读审计单元测试（W1–W11）。

核心契约：**校验墙只标记，不改答案**。
纯函数测试，不依赖 LLM / Neo4j / MySQL：
    cd pybackend && python3 -m unittest test.test_extraction_validator -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.extraction_schema import (
    CausalEdge,
    ExtractedEntity,
    ExtractedRelation,
    LlmExtractionPayload,
)
from core.extraction_validator import (
    QualityReport,
    RULE_VERSION,
    run_quality_pipeline,
)


def make_entity(name: str, etype: str = "人物", evidence: str = None) -> ExtractedEntity:
    return ExtractedEntity(
        evidenceText=evidence if evidence is not None else name,
        canonicalName=name,
        type=etype,
    )


def make_relation(
    subject: str,
    predicate: str,
    obj: str,
    conf: float = 0.9,
    evidence: str = "",
    vt_from=None,
    vt_to=None,
    subject_resolution=None,
    object_resolution=None,
) -> ExtractedRelation:
    return ExtractedRelation(
        subject=subject,
        predicate=predicate,
        object=obj,
        confidence=conf,
        evidenceText=evidence,
        vt_from=vt_from,
        vt_to=vt_to,
        subjectResolution=subject_resolution,
        objectResolution=object_resolution,
    )


def codes(rep: QualityReport):
    return [i.code for i in rep.issues]


class TestReadOnlyContract(unittest.TestCase):
    def test_pipeline_never_mutates_payload(self):
        text = "2023年5月16日，张三向李四支付150,000元。"
        payload = LlmExtractionPayload(
            entities=[
                make_entity("2023年5月15日", "日期", evidence="2023年5月15日"),
                make_entity("2023年5月16日", "日期", evidence="2023年5月16日"),
                make_entity("50,000元", "金额", evidence="50,000元"),
                make_entity("150,000元", "金额", evidence="150,000元"),
                make_entity("张三", "人物", evidence="张三"),
            ],
            relations=[
                make_relation("张三", "支付", "150,000元",
                              evidence="张三向李四支付150,000元",
                              vt_from="2024-06", vt_to="2020-01"),
                make_relation("张三", "属于", "张三", evidence="张三"),
            ],
            causalEdges=[CausalEdge(causeEvent="A", effectEvent="B", confidence=0.05)],
        )
        before = payload.model_dump()
        out, rep = run_quality_pipeline(payload, text)

        self.assertIs(out, payload)
        self.assertEqual(before, out.model_dump(), "校验墙不得修改 payload 的任何字段")
        self.assertEqual(RULE_VERSION, rep.derived["ruleVersion"])
        self.assertTrue(rep.issues)
        # 派生坐标不写回 payload
        self.assertEqual([], payload.entities[4].evidenceSpans)


class TestW1Evidence(unittest.TestCase):
    def test_evidence_not_in_text_is_blocker(self):
        text = "张三于2024年3月加入甲公司。"
        payload = LlmExtractionPayload(entities=[make_entity("李四", evidence="李四")])
        _, rep = run_quality_pipeline(payload, text)

        self.assertIn("W1_EVIDENCE_NOT_IN_TEXT", codes(rep))
        self.assertEqual(1, rep.stats.get("W1_EVIDENCE_NOT_IN_TEXT"))
        self.assertEqual(1, len(payload.entities), "证据不命中也不得删除实体")

    def test_evidence_span_is_derived(self):
        text = "张三于2024年3月加入甲公司。"
        payload = LlmExtractionPayload(entities=[make_entity("张三")])
        _, rep = run_quality_pipeline(payload, text)

        self.assertEqual([0, 1], rep.derived["entitySpans"]["0"])
        self.assertIn("W1_EVIDENCE_SPAN_DERIVED", codes(rep))

    def test_empty_relation_evidence_kept_with_blocker(self):
        text = "张三起诉李四。"
        payload = LlmExtractionPayload(
            relations=[make_relation("张三", "起诉", "李四")]
        )
        _, rep = run_quality_pipeline(payload, text)

        self.assertIn("W1_EVIDENCE_EMPTY", codes(rep))
        self.assertEqual(1, rep.stats.get("W1_RELATION_NO_EVIDENCE"), "兼容旧统计码")
        self.assertEqual(1, len(payload.relations), "无证据也不得删除关系")


class TestW2Temporal(unittest.TestCase):
    def test_inverted_vt_is_marked_not_swapped(self):
        relation = make_relation(
            "张三", "任职于", "甲公司",
            vt_from="2024-06", vt_to="2020-01",
        )
        payload = LlmExtractionPayload(relations=[relation])
        _, rep = run_quality_pipeline(payload, "张三任职于甲公司。")

        self.assertIn("W2_VT_INVERTED", codes(rep))
        self.assertEqual("2024-06", relation.vt_from, "不得交换原值")
        self.assertEqual("2020-01", relation.vt_to)
        issue = next(i for i in rep.issues if i.code == "W2_VT_INVERTED")
        self.assertEqual("swap", issue.suggestion["action"])

    def test_valid_vt_is_untouched(self):
        relation = make_relation(
            "张三", "任职于", "甲公司", vt_from="2020-01", vt_to="2024-06"
        )
        payload = LlmExtractionPayload(relations=[relation])
        _, rep = run_quality_pipeline(payload, "张三任职于甲公司。")

        self.assertNotIn("W2_VT_INVERTED", codes(rep))


class TestW3EntityAlias(unittest.TestCase):
    def test_value_near_dup_is_marked_not_merged(self):
        payload = LlmExtractionPayload(
            entities=[
                make_entity("50,000元", "金额"),
                make_entity("150,000元", "金额"),
            ],
            relations=[make_relation("电阻器", "金额为", "50,000元", evidence="金额 50,000 元")],
        )
        _, rep = run_quality_pipeline(payload, "金额 50,000 元。")

        self.assertIn("W3_VALUE_NEAR_DUP", codes(rep))
        self.assertEqual(2, len(payload.entities), "值类实体严禁合并")
        self.assertEqual("50,000元", payload.relations[0].object, "关系引用不得改写")
        self.assertEqual(1, rep.stats.get("W3_ENTITY_NEAR_DUP"), "兼容旧统计码")

    def test_date_near_dup_is_marked_not_merged(self):
        payload = LlmExtractionPayload(entities=[
            make_entity("2023年5月15日", "日期"),
            make_entity("2023年5月16日", "日期"),
        ])
        _, rep = run_quality_pipeline(payload, "2023年5月15日。")

        self.assertIn("W3_VALUE_NEAR_DUP", codes(rep))
        self.assertEqual(2, len(payload.entities))

    def test_name_near_dup_is_alias_candidate_only(self):
        canonical = "广东省疾病预防控制中心"
        typo = "广东省疾病预防控制重心"
        payload = LlmExtractionPayload(
            entities=[make_entity(canonical, "组织"), make_entity(typo, "组织")],
            relations=[make_relation(typo, "发布", "疫情通报", evidence="疫情通报")],
        )
        _, rep = run_quality_pipeline(payload, "疫情通报。")

        self.assertIn("W3_NAME_NEAR_DUP", codes(rep))
        self.assertEqual(2, len(payload.entities))
        self.assertEqual(typo, payload.relations[0].subject, "名称类也不得改写引用")
        issue = next(i for i in rep.issues if i.code == "W3_NAME_NEAR_DUP")
        self.assertEqual("alias_candidate", issue.suggestion["action"])

    def test_exact_duplicate_is_marked_not_dropped(self):
        payload = LlmExtractionPayload(entities=[make_entity("张三"), make_entity("张三")])
        _, rep = run_quality_pipeline(payload, "张三。")

        self.assertIn("W3_EXACT_DUP", codes(rep))
        self.assertEqual(2, len(payload.entities), "完全重复也不得从列表删除")


class TestW4ValueConsistency(unittest.TestCase):
    def test_amount_mismatch_and_canary(self):
        text = "电阻器金额为 50,000 元。"
        payload = LlmExtractionPayload(
            entities=[make_entity("电阻器", "货物"), make_entity("150,000元", "金额")],
            relations=[make_relation("电阻器", "金额为", "150,000元", evidence=text)],
        )
        _, rep = run_quality_pipeline(payload, text)

        self.assertIn("W4_VALUE_EVIDENCE_MISMATCH", codes(rep))
        self.assertIn("W10_ANSWER_MUTATED_UPSTREAM", codes(rep))
        issue = next(i for i in rep.issues if i.code == "W10_ANSWER_MUTATED_UPSTREAM")
        self.assertEqual("BLOCKER", issue.level)
        self.assertEqual("150,000元", issue.actual)
        self.assertEqual([50000.0], issue.expected)

    def test_date_not_supported(self):
        text = "首付款于2023年5月20日到账。"
        payload = LlmExtractionPayload(
            relations=[make_relation("首付款", "到账于", "2023年5月15日", evidence=text)],
        )
        _, rep = run_quality_pipeline(payload, text)

        self.assertIn("W4_DATE_NOT_SUPPORTED", codes(rep))
        self.assertEqual(1, len(payload.relations), "日期不匹配也不得改值/删边")

    def test_amount_mismatch_in_table_evidence(self):
        """表格证据里金额不带『元』时也要能抓到值替换（Case Study 03 场景）。"""
        text = "电阻器 RES-10K 20,000 2.50 50,000"
        payload = LlmExtractionPayload(
            relations=[make_relation("电阻器", "金额为", "150,000元", evidence=text)],
        )
        _, rep = run_quality_pipeline(payload, text)

        self.assertIn("W4_VALUE_EVIDENCE_MISMATCH", codes(rep))
        self.assertIn("W10_ANSWER_MUTATED_UPSTREAM", codes(rep))
        self.assertNotIn(150000.0, next(
            i for i in rep.issues if i.code == "W10_ANSWER_MUTATED_UPSTREAM").expected)


class TestW5Reference(unittest.TestCase):
    def test_fuzzy_match_is_recorded_not_applied(self):
        payload = LlmExtractionPayload(
            relations=[make_relation(
                "2023年5月8日", "发生于", "质量异议",
                evidence="2023年5月8日 质量异议",
                subject_resolution={
                    "method": "fuzzy_rejected", "source": "2023年5月8日",
                    "candidate": "2023年5月20日", "score": 0.88, "match": "jaccard",
                },
            )],
        )
        _, rep = run_quality_pipeline(payload, "2023年5月8日 质量异议")

        self.assertIn("W5_FUZZY_REF_MATCH", codes(rep))
        self.assertEqual("2023年5月8日", payload.relations[0].subject, "模糊命中不得改写引用")

    def test_unresolved_reference_is_info(self):
        payload = LlmExtractionPayload(
            relations=[make_relation(
                "甲公司", "起诉", "乙公司", evidence="甲公司起诉乙公司",
                subject_resolution={"method": "unresolved", "source": "甲公司"},
            )],
        )
        _, rep = run_quality_pipeline(payload, "甲公司起诉乙公司")

        self.assertIn("W5_REF_NOT_IN_TABLE", codes(rep))
        self.assertEqual("INFO", next(i for i in rep.issues if i.code == "W5_REF_NOT_IN_TABLE").level)


class TestW6Confidence(unittest.TestCase):
    def test_low_confidence_kept_and_flagged(self):
        relation = make_relation("张三", "关联", "甲公司", conf=0.05, evidence="张三关联甲公司")
        causal = CausalEdge(causeEvent="A", effectEvent="B", confidence=0.05)
        payload = LlmExtractionPayload(relations=[relation], causalEdges=[causal])
        _, rep = run_quality_pipeline(payload, "张三关联甲公司")

        self.assertEqual(1, len(payload.relations))
        self.assertEqual(1, len(payload.causalEdges))
        self.assertEqual(2, rep.stats.get("W6_LOW_CONFIDENCE"))
        self.assertEqual(1, rep.stats.get("W5_RELATION_CONF_LOW"), "兼容旧统计码")


class TestW7W8W9W11(unittest.TestCase):
    def test_type_out_of_ontology(self):
        payload = LlmExtractionPayload(entities=[make_entity("北京", "地点")])
        _, rep = run_quality_pipeline(payload, "北京", ontology_types=["当事人", "事件"])

        self.assertIn("W7_TYPE_OUT_OF_ONTOLOGY", codes(rep))
        self.assertEqual("地点", payload.entities[0].type, "类型不得被改写")

    def test_self_loop_marked_not_dropped(self):
        payload = LlmExtractionPayload(
            relations=[make_relation("甲公司", "属于", "甲公司", evidence="甲公司")]
        )
        _, rep = run_quality_pipeline(payload, "甲公司")

        self.assertIn("W8_SELF_LOOP", codes(rep))
        self.assertEqual(1, len(payload.relations), "自环也不得删除")

    def test_event_name_similarity_suspect(self):
        payload = LlmExtractionPayload(entities=[
            make_entity("上海远景贸易有限公司向北京华盛科技有限公司支付剩余货款人民币850,000元", "事件"),
            make_entity("上海远景贸易有限公司向北京华盛科技有限公司支付首付款人民币350,000元", "事件"),
        ])
        _, rep = run_quality_pipeline(payload, "合同")

        self.assertIn("W9_EVENT_NAME_MERGED_SUSPECT", codes(rep))
        self.assertEqual(2, len(payload.entities))

    def test_duplicate_triple_marked_not_deduped(self):
        payload = LlmExtractionPayload(relations=[
            make_relation("张三", "起诉", "李四", evidence="张三起诉李四"),
            make_relation("张三", "起诉", "李四", evidence="张三起诉李四"),
        ])
        _, rep = run_quality_pipeline(payload, "张三起诉李四")

        self.assertIn("W11_DUPLICATE_TRIPLE", codes(rep))
        self.assertEqual(2, len(payload.relations), "重复三元组不得去重")


class TestPipeline(unittest.TestCase):
    def test_pipeline_reports_final_counts(self):
        text = "张三于2024年3月加入甲公司。"
        payload = LlmExtractionPayload(
            entities=[make_entity("张三"), make_entity("甲公司", "组织")],
            relations=[make_relation("张三", "加入", "甲公司", evidence="张三于2024年3月加入甲公司")],
        )
        payload, rep = run_quality_pipeline(payload, text)

        self.assertEqual(2, rep.stats["entities_final"])
        self.assertEqual(1, rep.stats["relations_final"])
        self.assertEqual(1, len(payload.relations))

    def test_adjacent_events_do_not_get_auto_chaining_edge(self):
        text = "3月1日举行发布会。4月1日项目签约。"
        payload = LlmExtractionPayload(
            entities=[make_entity("发布会举行", "事件"), make_entity("项目签约", "事件")],
            relations=[
                make_relation("发布会举行", "举办于", "甲公司", vt_from="2024-03-01"),
                make_relation("项目签约", "签约于", "乙公司", vt_from="2024-04-01"),
            ],
        )
        payload, rep = run_quality_pipeline(payload, text)

        self.assertEqual(2, len(payload.relations))
        self.assertFalse(any(r.predicate == "随后发生" for r in payload.relations))
        self.assertNotIn("W35_TEMPORAL_CHAINING_ADDED", rep.stats)

    def test_causal_cycle_is_kept_as_extracted(self):
        payload = LlmExtractionPayload(causalEdges=[
            CausalEdge(causeEvent="A", effectEvent="B", confidence=0.9),
            CausalEdge(causeEvent="B", effectEvent="C", confidence=0.8),
            CausalEdge(causeEvent="C", effectEvent="A", confidence=0.3),
        ])
        payload, rep = run_quality_pipeline(payload, "A导致B，B导致C，C导致A。")

        self.assertEqual(3, len(payload.causalEdges))
        self.assertEqual([0.9, 0.8, 0.3], [c.confidence for c in payload.causalEdges])
        self.assertIsNone(payload.causalEdges[2].vt_order)


if __name__ == "__main__":
    unittest.main(verbosity=2)
