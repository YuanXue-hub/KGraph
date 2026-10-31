"""extraction_validator W1~W5 确定性校验单元测试。

纯函数测试，不依赖 LLM / Neo4j / MySQL：
    cd pybackend && python3 -m unittest test.test_extraction_validator -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.extraction_schema import (
    CausalEdge,
    EvidenceSpan,
    ExtractedEntity,
    ExtractedRelation,
    LlmExtractionPayload,
)
from core.extraction_validator import (
    QualityReport,
    run_quality_pipeline,
    validate_w1_spans,
    validate_w2_temporal,
    validate_w3_entity_dedup,
    validate_w4_causal_dag,
    validate_w5_low_confidence,
)


def make_entity(name: str, etype: str = "人物", spans=None) -> ExtractedEntity:
    return ExtractedEntity(
        evidenceText=name,
        canonicalName=name,
        type=etype,
        evidenceSpans=[EvidenceSpan(start=s, end=e) for s, e in (spans or [])],
    )


def make_relation(
    subject: str,
    predicate: str,
    obj: str,
    conf: float = 0.9,
    evidence: str = "",
    spans=None,
    vt_from=None,
    vt_to=None,
    prec_from: str = "unknown",
    prec_to: str = "unknown",
) -> ExtractedRelation:
    return ExtractedRelation(
        subject=subject,
        predicate=predicate,
        object=obj,
        confidence=conf,
        evidenceText=evidence,
        evidenceSpans=[EvidenceSpan(start=s, end=e) for s, e in (spans or [])],
        vt_from=vt_from,
        vt_to=vt_to,
        vt_precision_from=prec_from,
        vt_precision_to=prec_to,
    )


class TestW1Spans(unittest.TestCase):
    def test_out_of_range_span_clamped_but_entity_kept(self):
        text = "张三于2024年3月加入甲公司。"
        payload = LlmExtractionPayload(
            entities=[make_entity("张三", spans=[(100, 200)])]
        )
        rep = QualityReport()
        validate_w1_spans(payload, text, rep)

        span = payload.entities[0].evidenceSpans[0]
        self.assertTrue(0 <= span.start <= span.end < len(text))
        self.assertEqual(1, rep.stats.get("W1_ENTITY_SPAN_OOB"))
        # 宽松策略：只夹紧 span，不丢弃实体
        self.assertEqual(1, len(payload.entities))

    def test_relation_without_evidence_kept_with_warning(self):
        text = "张三起诉李四。"
        payload = LlmExtractionPayload(
            relations=[make_relation("张三", "起诉", "李四")]
        )
        rep = QualityReport()
        validate_w1_spans(payload, text, rep)

        self.assertEqual(1, rep.stats.get("W1_RELATION_NO_EVIDENCE"))
        self.assertEqual(1, len(payload.relations))


class TestW2Temporal(unittest.TestCase):
    def test_inverted_vt_is_swapped(self):
        relation = make_relation(
            "张三", "任职于", "甲公司",
            vt_from="2024-06", vt_to="2020-01",
            prec_from="month", prec_to="year",
        )
        payload = LlmExtractionPayload(relations=[relation])
        rep = QualityReport()
        validate_w2_temporal(payload, rep)

        self.assertEqual("2020-01", relation.vt_from)
        self.assertEqual("2024-06", relation.vt_to)
        self.assertEqual("year", relation.vt_precision_from)
        self.assertEqual("month", relation.vt_precision_to)
        self.assertEqual(1, rep.stats.get("W2_RELATION_VT_INVERTED"))

    def test_valid_vt_is_untouched(self):
        relation = make_relation(
            "张三", "任职于", "甲公司", vt_from="2020-01", vt_to="2024-06"
        )
        payload = LlmExtractionPayload(relations=[relation])
        rep = QualityReport()
        validate_w2_temporal(payload, rep)

        self.assertEqual("2020-01", relation.vt_from)
        self.assertEqual("2024-06", relation.vt_to)
        self.assertNotIn("W2_RELATION_VT_INVERTED", rep.stats)


class TestW3EntityDedup(unittest.TestCase):
    def test_exact_duplicate_merged(self):
        payload = LlmExtractionPayload(
            entities=[make_entity("张三"), make_entity("张三")]
        )
        rep = QualityReport()
        validate_w3_entity_dedup(payload, rep)

        self.assertEqual(1, len(payload.entities))
        self.assertEqual(1, rep.stats.get("W3_ENTITY_DEDUP"))

    def test_near_duplicate_rewrites_relation_but_keeps_both_nodes(self):
        canonical = "广东省疾病预防控制中心"
        typo = "广东省疾病预防控制重心"
        payload = LlmExtractionPayload(
            entities=[make_entity(canonical, "组织"), make_entity(typo, "组织")],
            relations=[make_relation(typo, "发布", "疫情通报")],
        )
        rep = QualityReport()
        validate_w3_entity_dedup(payload, rep)

        # 宽松策略：实体节点全部保留，仅把关系引用替换为标准名
        self.assertEqual(2, len(payload.entities))
        self.assertEqual(1, rep.stats.get("W3_ENTITY_NEAR_DUP"))
        self.assertEqual(canonical, payload.relations[0].subject)


class TestW4CausalDag(unittest.TestCase):
    def test_cycle_marks_lowest_confidence_edge_without_dropping(self):
        payload = LlmExtractionPayload(causalEdges=[
            CausalEdge(causeEvent="A", effectEvent="B", confidence=0.9),
            CausalEdge(causeEvent="B", effectEvent="C", confidence=0.8),
            CausalEdge(causeEvent="C", effectEvent="A", confidence=0.3),
        ])
        rep = QualityReport()
        validate_w4_causal_dag(payload, rep)

        self.assertEqual(3, len(payload.causalEdges))
        back_edge = payload.causalEdges[2]
        self.assertEqual(0.15, back_edge.confidence)
        self.assertEqual("UNKNOWN", back_edge.vt_order)
        self.assertGreaterEqual(rep.stats.get("W4_CAUSAL_CYCLE_MARKED", 0), 1)

    def test_acyclic_graph_untouched(self):
        payload = LlmExtractionPayload(causalEdges=[
            CausalEdge(causeEvent="A", effectEvent="B", confidence=0.9),
            CausalEdge(causeEvent="B", effectEvent="C", confidence=0.8),
        ])
        rep = QualityReport()
        validate_w4_causal_dag(payload, rep)

        self.assertEqual(0.9, payload.causalEdges[0].confidence)
        self.assertNotIn("W4_CAUSAL_CYCLE_MARKED", rep.stats)


class TestW5LowConfidence(unittest.TestCase):
    def test_low_confidence_kept_and_flagged(self):
        relation = make_relation("张三", "关联", "甲公司", conf=0.05)
        causal = CausalEdge(causeEvent="A", effectEvent="B", confidence=0.05)
        payload = LlmExtractionPayload(relations=[relation], causalEdges=[causal])
        rep = QualityReport()
        validate_w5_low_confidence(payload, rep)

        self.assertEqual(1, len(payload.relations))
        self.assertEqual(1, len(payload.causalEdges))
        self.assertEqual(1, rep.stats.get("W5_RELATION_CONF_LOW"))
        self.assertEqual(1, rep.stats.get("W5_CAUSAL_CONF_LOW"))


class TestW35TemporalChaining(unittest.TestCase):
    def test_adjacent_events_get_follow_up_edge(self):
        text = "3月1日举行发布会。4月1日项目签约。"
        payload = LlmExtractionPayload(
            entities=[
                make_entity("发布会举行", "事件"),
                make_entity("项目签约", "事件"),
            ],
            relations=[
                make_relation("发布会举行", "举办于", "甲公司", vt_from="2024-03-01"),
                make_relation("项目签约", "签约于", "乙公司", vt_from="2024-04-01"),
            ],
        )
        payload, rep = run_quality_pipeline(payload, text)

        chained = [r for r in payload.relations if r.predicate == "随后发生"]
        self.assertEqual(1, len(chained))
        self.assertEqual("发布会举行", chained[0].subject)
        self.assertEqual("项目签约", chained[0].object)
        self.assertEqual(1, rep.stats.get("W35_TEMPORAL_CHAINING_ADDED"))


class TestPipeline(unittest.TestCase):
    def test_pipeline_reports_final_counts_and_keeps_assertions(self):
        text = "张三于2024年3月加入甲公司。"
        payload = LlmExtractionPayload(
            entities=[make_entity("张三"), make_entity("甲公司", "组织")],
            relations=[make_relation("张三", "加入", "甲公司", evidence="张三于2024年3月加入甲公司")],
        )
        payload, rep = run_quality_pipeline(payload, text)

        self.assertEqual(2, rep.stats["entities_final"])
        self.assertEqual(1, rep.stats["relations_final"])
        self.assertEqual(1, len(payload.relations))


if __name__ == "__main__":
    unittest.main(verbosity=2)
