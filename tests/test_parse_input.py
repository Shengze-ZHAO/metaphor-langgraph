# -*- coding: utf-8 -*-
"""Tests for deterministic.parse_input (parsing, tokenization, candidate screening)."""
import os
import tempfile
import unittest

from metaphor_langgraph.deterministic.parse_input import (
    analyze_tokens, detect_interleaved, is_mostly_zh, parse_interleaved_txt, parse_two_txt,
)

SAMPLE = "\n".join([
    "实体经济是发展的根基。",
    "The real economy is the foundation of development.",
    "改革的航船驶入深水区。",
    "The ship of reform has sailed into deep waters.",
])


class TestInterleavedParsing(unittest.TestCase):
    def test_is_mostly_zh(self):
        self.assertTrue(is_mostly_zh("实体经济是发展的根基"))
        self.assertFalse(is_mostly_zh("The real economy is the foundation."))

    def test_detect_interleaved(self):
        lines = [l for l in SAMPLE.split("\n")]
        ok, order = detect_interleaved(lines)
        self.assertTrue(ok)
        self.assertEqual(order, "zh-en")

    def test_parse_interleaved_txt(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "corpus_2024.txt")
            with open(p, "w", encoding="utf-8") as f:
                f.write(SAMPLE)
            pairs = parse_interleaved_txt(p, None)
        self.assertEqual(len(pairs), 2)
        self.assertEqual(pairs[0]["zh"], "实体经济是发展的根基。")
        self.assertEqual(pairs[0]["en"], "The real economy is the foundation of development.")
        self.assertEqual(pairs[1]["en"], "The ship of reform has sailed into deep waters.")

    def test_parse_two_txt_aligns_by_line(self):
        with tempfile.TemporaryDirectory() as td:
            zh = os.path.join(td, "zh.txt")
            en = os.path.join(td, "en.txt")
            with open(zh, "w", encoding="utf-8") as f:
                f.write("第一句\n第二句\n第三句\n")
            with open(en, "w", encoding="utf-8") as f:
                f.write("First sentence\nSecond sentence\n")
            pairs = parse_two_txt(zh, en)
        self.assertEqual(len(pairs), 2)  # aligned to the shorter side
        self.assertEqual(pairs[1]["zh"], "第二句")

    def test_bad_format_raises(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "mono.txt")
            with open(p, "w", encoding="utf-8") as f:
                f.write("all english line one\nall english line two\n")
            with self.assertRaises(SystemExit):
                parse_interleaved_txt(p, None)


class TestTokenization(unittest.TestCase):
    def test_zh_candidates(self):
        tokens, _ = analyze_tokens(["实体经济", "是", "根基", "。"], "zh")
        by_word = {t["word"]: t for t in tokens}
        self.assertTrue(by_word["实体经济"]["is_candidate"])
        self.assertFalse(by_word["是"]["is_candidate"])  # stopword

    def test_en_candidates(self):
        tokens, _ = analyze_tokens(["The", "engine", "of", "growth", "is", "running"], "en")
        by_word = {t["word"]: t for t in tokens}
        self.assertTrue(by_word["engine"]["is_candidate"])
        self.assertFalse(by_word["The"]["is_candidate"])  # stopword, too short
        self.assertFalse(by_word["of"]["is_candidate"])

    def test_lexicon_domain_lookup(self):
        tokens, dc = analyze_tokens(["engine", "market"], "en")
        domains = {t["word"]: t["lexicon_domain"] for t in tokens}
        self.assertEqual(domains["engine"], "Y")
        self.assertEqual(domains["market"], "I")
        self.assertIn("Y", dc)
        self.assertIn("I", dc)


if __name__ == "__main__":
    unittest.main()
