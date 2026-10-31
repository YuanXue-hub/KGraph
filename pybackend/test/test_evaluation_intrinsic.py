"""评估核心内在指标单元测试（0 次 LLM 调用）。

    cd pybackend && python3 -m unittest test.test_evaluation_intrinsic -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.evaluation_core import compute_intrinsic, sample_items


class TestComputeIntrinsic(unittest.TestCase):
    def test_empty_input_returns_zero_metrics(self):
        result = compute_intrinsic("", [], [])

        self.assertEqual(0, result["entityCount"])
        self.assertEqual(0, result["relationCount"])
        self.assertEqual(0.0, result["isolatedRate"])
        self.assertEqual(0.0, result["avgDegree"])
        self.assertEqual(0.0, result["evidenceCoverage"])
        self.assertIsNone(result["lowConfidenceRate"])

    def test_isolated_entity_degree_and_confidence_metrics(self):
        entities = [{"name": "张三"}, {"name": "甲公司"}, {"name": "乙公司"}]
        relations = [
            {
                "head": "张三", "tail": "甲公司",
                "evidenceText": "张三加入甲公司", "confidence": 0.9,
            },
            {
                "head": "张三", "tail": "甲公司",
                "evidenceText": "", "confidence": 0.5,
            },
        ]

        result = compute_intrinsic("张三加入甲公司。", entities, relations)

        self.assertEqual(3, result["entityCount"])
        self.assertEqual(2, result["relationCount"])
        self.assertEqual(["乙公司"], result["isolatedEntities"])
        self.assertEqual(0.3333, result["isolatedRate"])
        self.assertEqual(1.3333, result["avgDegree"])
        self.assertEqual(0.5, result["evidenceCoverage"])
        self.assertEqual(0.5, result["lowConfidenceRate"])

    def test_evidence_span_counts_as_evidence(self):
        entities = [{"name": "张三"}, {"name": "甲公司"}]
        relations = [{
            "head": "张三", "tail": "甲公司",
            "evidenceSpans": [{"start": 1, "end": 3}],
        }]

        result = compute_intrinsic("张三加入甲公司。", entities, relations)

        self.assertEqual(1.0, result["evidenceCoverage"])
        self.assertIsNone(result["lowConfidenceRate"])

    def test_invalid_confidence_string_is_ignored(self):
        relations = [{"head": "A", "tail": "B", "confidence": "not-a-number"}]

        result = compute_intrinsic("A与B。", [{"name": "A"}, {"name": "B"}], relations)

        self.assertIsNone(result["lowConfidenceRate"])


class TestSampleItems(unittest.TestCase):
    def test_non_positive_or_large_sample_returns_all(self):
        items = list(range(5))
        self.assertEqual(items, sample_items(items, 0))
        self.assertEqual(items, sample_items(items, -1))
        self.assertEqual(items, sample_items(items, 10))

    def test_sample_returns_requested_size_and_subset(self):
        items = list(range(5))
        sampled = sample_items(items, 2)

        self.assertEqual(2, len(sampled))
        self.assertTrue(set(sampled).issubset(set(items)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
