"""splitter 包单元测试：4 策略 × 中文/无结构/超长单句/空文本/自定义分隔符/偏移量正确性。

运行：cd pybackend && python3 -m unittest test.test_splitter -v
"""
import unittest
from typing import List

from splitter import STRATEGY_REGISTRY
from splitter.base import Chunk, make_chunk


def make_cn_text(sentence: str, count: int) -> str:
    """生成重复中文句子文本（每句 20 字 + 句号 = 21 字）。"""
    return (sentence * count)


LONG_SENT = "广东省疾病预防控制中心今日通报了一起突发公共卫生事件"  # 24 字
CN_TEXT = "广东省疾病预防控制中心今日通报。" * 80  # 15字句 × 80 = 1200 字
STRUCTURED_TEXT = "\n".join([
    "# 疫情防控总体方案",
    LONG_SENT + "。" * 1,
    "各部门需要协同配合开展工作。" * 30,
    "## 二、监测预警机制",
    "建立多点触发的监测预警体系。" * 40,
    "### （三）应急处置",
    "疫情发生后立即启动应急响应。" * 40,
])
UNSTRUCTURED_TEXT = CN_TEXT  # 无标题无换行


class OffsetInvariantMixin:
    """所有策略必须满足的偏移量不变式：text[start:end+1] == content。"""

    def assert_offsets_valid(self, text: str, chunks: List[Chunk]):
        for c in chunks:
            self.assertEqual(text[c.startOffset:c.endOffset + 1], c.content,
                             f"块#{c.index} 偏移量与内容不一致")
        for i, c in enumerate(chunks):
            self.assertEqual(c.index, i, "块序号必须从 0 连续递增")
            self.assertEqual(c.charCount, len(c.content))

    STRATEGY = None

    def _split(self, text, size=500, overlap=50, separator=None):
        return STRATEGY_REGISTRY[self.STRATEGY].split(text, size, overlap, separator)


class TestOffsetCommon(unittest.TestCase):
    """跨策略公共行为。"""

    def _all(self, text, size=300, overlap=30):
        for name, strategy in STRATEGY_REGISTRY.items():
            with self.subTest(strategy=name):
                chunks = strategy.split(text, size, overlap)
                for c in chunks:
                    self.assertEqual(text[c.startOffset:c.endOffset + 1], c.content,
                                     f"{name} 块#{c.index} 偏移量错位")
                    self.assertEqual(c.charCount, len(c.content))
                for i, c in enumerate(chunks):
                    self.assertEqual(c.index, i)

    def test_empty_text(self):
        for name, strategy in STRATEGY_REGISTRY.items():
            self.assertEqual(strategy.split("", 500, 50), [], f"{name} 空文本应返回空")
            self.assertEqual(strategy.split("   \n  \t ", 500, 50), [], f"{name} 纯空白应返回空")

    def test_short_text_single_chunk(self):
        text = "这是一段短文本，不需要分块。"
        for name, strategy in STRATEGY_REGISTRY.items():
            chunks = strategy.split(text, 1000, 100)
            self.assertEqual(len(chunks), 1, f"{name} 短文本应为单块")
            self.assertEqual(chunks[0].content, text)

    def test_long_cn_offsets(self):
        self._all(CN_TEXT, size=300, overlap=30)

    def test_structured_offsets(self):
        self._all(STRUCTURED_TEXT, size=400, overlap=40)


class TestFixedStrategy(OffsetInvariantMixin, unittest.TestCase):
    STRATEGY = "fixed"

    def test_chunk_size_respected(self):
        chunks = self._split(CN_TEXT, size=300, overlap=0)
        for c in chunks:
            self.assertLessEqual(c.charCount, 300)

    def test_progress_and_coverage(self):
        """overlap=0 时块间不重叠且首尾覆盖全文非空白区域。"""
        chunks = self._split(CN_TEXT, size=300, overlap=0)
        self.assertGreater(len(chunks), 1)
        for a, b in zip(chunks, chunks[1:]):
            self.assertGreater(b.startOffset, a.endOffset)
        self.assertEqual(chunks[0].startOffset, 0)
        self.assertEqual(chunks[-1].endOffset, len(CN_TEXT) - 1)

    def test_overlap_applied(self):
        chunks = self._split(CN_TEXT, size=300, overlap=60)
        overlapped = [b for a, b in zip(chunks, chunks[1:]) if b.startOffset <= a.endOffset]
        self.assertTrue(overlapped, "相邻块应存在重叠")


class TestSentenceStrategy(OffsetInvariantMixin, unittest.TestCase):
    STRATEGY = "sentence"

    def test_sentence_boundary_preserved(self):
        chunks = self._split(CN_TEXT, size=300, overlap=0)
        for c in chunks:
            self.assertTrue(c.content.endswith("。") or c.content.endswith("\n"),
                            f"句子感知块应以句号结尾: ...{c.content[-5:]}")

    def test_single_long_sentence_hardcut(self):
        text = "长" * 1000  # 无任何标点的超长单句
        chunks = self._split(text, size=300, overlap=0)
        self.assertGreater(len(chunks), 1)
        self.assert_offsets_valid(text, chunks)
        for c in chunks:
            self.assertLessEqual(c.charCount, 300)


class TestRecursiveStrategy(OffsetInvariantMixin, unittest.TestCase):
    STRATEGY = "recursive"

    def test_paragraph_split(self):
        text = "\n\n".join(["段落" + str(i) + "内容。" * 20 for i in range(10)])
        chunks = self._split(text, size=300, overlap=0)
        self.assertGreater(len(chunks), 1)
        self.assert_offsets_valid(text, chunks)

    def test_custom_separator(self):
        text = "###".join(["第%d节" % i + "内容文本。" * 10 for i in range(8)])
        chunks = self._split(text, size=200, overlap=0, separator="###")
        self.assertGreater(len(chunks), 1)
        self.assert_offsets_valid(text, chunks)
        # 自定义分隔符等价于把 ### 替换为 \n\n 后的默认递归切分
        # （归一化分隔符字面量并 rstrip 尾部——### 非空白不会被 strip，\n\n 会被 strip，语义等价）
        baseline = STRATEGY_REGISTRY["recursive"].split(text.replace("###", "\n\n"), 200, 0)
        normalized = [c.content.replace("###", "\n\n").rstrip() for c in chunks]
        self.assertEqual(normalized, [c.content.rstrip() for c in baseline])

    def test_separator_escape_restore_is_api_level(self):
        """转义还原在 API 层完成，策略层直接吃真实字符。"""
        text = "A\n\nB\n\nC" + "填充。" * 100
        chunks = self._split(text, size=200, overlap=0, separator="\n\n")
        self.assert_offsets_valid(text, chunks)


class TestStructureStrategy(OffsetInvariantMixin, unittest.TestCase):
    STRATEGY = "structure"

    def test_section_startswith_title(self):
        chunks = self._split(STRUCTURED_TEXT, size=2000, overlap=200)
        self.assertGreaterEqual(len(chunks), 3)
        heads = [c.content for c in chunks]
        self.assertTrue(any(c.startswith("# 疫情防控总体方案") for c in heads))
        self.assertTrue(any(c.startswith("## 二、监测预警机制") for c in heads))
        self.assertTrue(any(c.startswith("### （三）应急处置") for c in heads))

    def test_long_section_sliding_fallback(self):
        """超长节内部滑窗兜底：首块含标题，后续块偏移仍正确。"""
        text = "# 标题\n" + (LONG_SENT + "。") * 30  # 约 750 字超长单节
        chunks = self._split(text, size=300, overlap=30)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(chunks[0].content.startswith("# 标题"))
        self.assert_offsets_valid(text, chunks)

    def test_no_title_fallback_recursive(self):
        text = UNSTRUCTURED_TEXT
        via_structure = self._split(text, size=300, overlap=30)
        via_recursive = STRATEGY_REGISTRY["recursive"].split(text, 300, 30)
        self.assertEqual([c.content for c in via_structure],
                         [c.content for c in via_recursive])

    def test_preamble_before_first_title(self):
        text = "文档引言部分。" * 10 + "\n# 第一章\n" + "正文内容。" * 50
        chunks = self._split(text, size=2000, overlap=100)
        self.assertTrue(chunks[0].content.startswith("文档引言部分。"))
        self.assertTrue(any(c.content.startswith("# 第一章") for c in chunks))


class TestMakeChunk(unittest.TestCase):
    def test_strip_offset_recalc(self):
        text = "  \n hello world \n "
        c = make_chunk(0, text, 0, len(text))
        self.assertEqual(c.content, "hello world")
        self.assertEqual(c.startOffset, text.index("h"))
        self.assertEqual(c.endOffset, text.index("d"))
        self.assertEqual(text[c.startOffset:c.endOffset + 1], "hello world")

    def test_whitespace_returns_none(self):
        self.assertIsNone(make_chunk(0, "  \n\t ", 0, 5))


if __name__ == "__main__":
    unittest.main(verbosity=2)
