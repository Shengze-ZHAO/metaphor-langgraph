# -*- coding: utf-8 -*-
"""Tests for deterministic.contracts (JSON extraction, schema validation, label repair)."""
import unittest

from metaphor_langgraph.deterministic.contracts import (
    extract_json_object, normalize_annotation, validate_batch,
)


class TestExtractJsonObject(unittest.TestCase):
    def test_plain_json(self):
        self.assertEqual(extract_json_object('{"annotations": []}'), {"annotations": []})

    def test_fenced_json_with_chatter(self):
        text = 'Here you go:\n```json\n{"annotations": [{"pair_id": 1}]}\n```\nHope that helps!'
        obj = extract_json_object(text)
        self.assertIsNotNone(obj)
        self.assertEqual(obj["annotations"][0]["pair_id"], 1)

    def test_nested_braces(self):
        self.assertEqual(extract_json_object('x {"a": {"b": 1}} y'), {"a": {"b": 1}})

    def test_garbage_returns_none(self):
        self.assertIsNone(extract_json_object("no json here"))
        self.assertIsNone(extract_json_object(None))


def _tokens(words):
    return [{"word": w, "lang": "en", "is_candidate": True} for w in words]


class TestNormalizeAnnotation(unittest.TestCase):
    def test_label_repair(self):
        a = {"pair_id": 1, "lang": "en", "word": "engine", "mipvu_label": "indirect metaphor"}
        fixed = normalize_annotation(a, {"en": _tokens(["the", "engine", "runs"])})
        self.assertEqual(fixed["mipvu_label"], "MRW, indirect")
        self.assertIn("fixed:label", fixed["issues"])

    def test_invalid_label_becomes_widlii(self):
        a = {"pair_id": 1, "lang": "en", "word": "x", "mipvu_label": "something-else"}
        fixed = normalize_annotation(a, {"en": _tokens(["x"])})
        self.assertEqual(fixed["mipvu_label"], "WIDLII")

    def test_word_verified_exact(self):
        a = {"pair_id": 1, "lang": "en", "word": "Engine", "mipvu_label": "MRW, indirect"}
        fixed = normalize_annotation(a, {"en": _tokens(["the", "engine", "runs"])})
        self.assertTrue(fixed["word_verified"])  # lowercased + matched

    def test_mwe_contiguous_match(self):
        a = {"pair_id": 1, "lang": "en", "word": "fast lane", "mipvu_label": "MRW, indirect"}
        fixed = normalize_annotation(a, {"en": _tokens(["the", "fast", "lane", "ends"])})
        self.assertTrue(fixed["word_verified"])

    def test_word_not_in_tokens(self):
        a = {"pair_id": 1, "lang": "en", "word": "missing", "mipvu_label": "MRW, indirect"}
        fixed = normalize_annotation(a, {"en": _tokens(["the", "engine"])})
        self.assertFalse(fixed["word_verified"])
        self.assertIn("word_not_in_tokens", fixed["issues"])

    def test_confidence_clamped(self):
        a = {"pair_id": 1, "lang": "en", "word": "x", "mipvu_label": "SIM", "confidence": 7}
        fixed = normalize_annotation(a, {"en": _tokens(["x"])})
        self.assertEqual(fixed["confidence"], 1.0)

    def test_domain_code_normalized(self):
        a = {"pair_id": 1, "lang": "en", "word": "x", "mipvu_label": "SIM",
             "basic_domain": "yy", "context_domain": "i"}
        fixed = normalize_annotation(a, {"en": _tokens(["x"])})
        self.assertEqual(fixed["basic_domain"], "Y")
        self.assertEqual(fixed["context_domain"], "I")


class TestValidateBatch(unittest.TestCase):
    def test_filters_unknown_pair_ids(self):
        raw = {"annotations": [
            {"pair_id": 1, "lang": "en", "word": "engine", "mipvu_label": "MRW, indirect"},
            {"pair_id": 99, "lang": "en", "word": "ghost", "mipvu_label": "MRW, indirect"},
            "not-a-dict",
        ]}
        out = validate_batch(raw, {1: {"en": _tokens(["engine"])}})
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["pair_id"], 1)


if __name__ == "__main__":
    unittest.main()
