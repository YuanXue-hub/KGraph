"""LLM 返回 JSON 解析单元测试（_extract_json，纯函数）。

    cd pybackend && python3 -m unittest test.test_extraction_json -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.extraction_service import _extract_json


class TestExtractJson(unittest.TestCase):
    def test_plain_json(self):
        self.assertEqual({"a": 1}, _extract_json('{"a": 1}'))

    def test_markdown_fenced_json(self):
        content = '```json\n{"entities": [], "relations": []}\n```'
        self.assertEqual({"entities": [], "relations": []}, _extract_json(content))

    def test_fenced_without_language(self):
        content = '```\n{"ok": true}\n```'
        self.assertEqual({"ok": True}, _extract_json(content))

    def test_json_embedded_in_explanation(self):
        content = '抽取结果如下：\n{"name": "张三", "type": "人物"}'
        self.assertEqual({"name": "张三", "type": "人物"}, _extract_json(content))

    def test_invalid_content_raises_value_error(self):
        with self.assertRaises(ValueError):
            _extract_json("这不是 JSON")


if __name__ == "__main__":
    unittest.main(verbosity=2)
