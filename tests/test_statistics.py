# -*- coding: utf-8 -*-
"""Tests for deterministic.statistics (compute_summary) and deterministic.domain_lexicon
(distance rules, keyness)."""
import unittest

from metaphor_langgraph.deterministic.domain_lexicon import (
    cross_domain_distance, distance_signal, keyness_ll, lookup_domain,
)
from metaphor_langgraph.deterministic.statistics import compute_summary


def _session(zh_tok=100, en_tok=100, n_pairs=2):
    return {"meta": {"source": "test", "n_pairs": n_pairs,
                     "zh_word_tokens": zh_tok, "en_word_tokens": en_tok}, "pairs": []}


def _ann(pid, lang, word, label="MRW, indirect", cm="TASK IS JOURNEY", src="JOURNEY", conf=0.9):
    return {"pair_id": pid, "lang": lang, "word": word, "mipvu_label": label,
            "conceptual_metaphor": cm, "source_domain": src, "target_domain": "TASK",
            "confidence": conf, "note": ""}


class TestComputeSummary(unittest.TestCase):
    def test_density(self):
        anns = [_ann(1, "zh", "航船"), _ann(1, "en", "ship"),
                _ann(2, "zh", "w", label="WIDLII")]
        s = compute_summary(_session(zh_tok=1000, en_tok=1000), anns, evaluated_n=2)
        # WIDLII is excluded from the headline density: zh=1, en=1 per 1000 tokens
        self.assertEqual(s["zh_metaphor_density_per_1000"], 1.0)
        self.assertEqual(s["en_metaphor_density_per_1000"], 1.0)
        self.assertEqual(s["zh_widlii"], 1)

    def test_pair_contrast_strategies(self):
        anns = [
            _ann(1, "zh", "w1", cm="REFORM IS JOURNEY", src="JOURNEY"),
            _ann(1, "en", "w2", cm="REFORM IS JOURNEY", src="JOURNEY"),
            _ann(2, "zh", "w3", cm="FOUNDATION IS BUILDING", src="BUILDING"),
        ]
        s = compute_summary(_session(), anns, evaluated_n=2)
        self.assertEqual(s["pair_contrast"]["both_metaphorical"], 1)
        self.assertEqual(s["pair_contrast"]["zh_only"], 1)
        self.assertEqual(s["pair_contrast"]["en_only"], 0)

    def test_low_confidence_tracking(self):
        anns = [_ann(1, "zh", "w", conf=0.5)]
        s = compute_summary(_session(), anns, evaluated_n=1)
        self.assertEqual(s["low_confidence_count"], 1)
        self.assertIn("zh:w", s["low_confidence_words"])


class TestCrossDomainDistance(unittest.TestCase):
    def test_same_domain_zero(self):
        self.assertEqual(cross_domain_distance("I", "I"), 0.0)

    def test_different_classes_use_affinity(self):
        self.assertEqual(cross_domain_distance("B", "L"), 0.35)   # affinity 0.65 -> 1 - 0.65
        self.assertEqual(cross_domain_distance("L", "B"), 0.35)   # symmetric lookup

    def test_unknown_pair_default_affinity(self):
        self.assertEqual(cross_domain_distance("O", "P"), 0.85)   # 1 - 0.15

    def test_invalid_domains_zero(self):
        self.assertEqual(cross_domain_distance("", "I"), 0.0)
        self.assertEqual(cross_domain_distance("X1", "I"), 0.0)

    def test_distance_signal_levels(self):
        self.assertEqual(distance_signal(0.9), "strong-cross-domain")
        self.assertEqual(distance_signal(0.5), "borderline")
        self.assertEqual(distance_signal(0.1), "same-domain")


class TestKeyness(unittest.TestCase):
    def test_lookup_domain(self):
        self.assertEqual(lookup_domain("engine", "en"), "Y")
        self.assertEqual(lookup_domain("markets", "en"), "I")   # suffix-stripped
        self.assertEqual(lookup_domain("市场", "zh"), "I")
        self.assertIsNone(lookup_domain("zzzqqq", "en"))

    def test_keyness_orders_by_ll(self):
        observed = {"I": 50, "A": 5}
        res = keyness_ll(observed, total_obs=100, lang="en")
        self.assertEqual(res[0]["domain"], "I")
        self.assertTrue(res[0]["overused"])
        overused_a = next(r for r in res if r["domain"] == "A")
        self.assertFalse(overused_a["overused"])


if __name__ == "__main__":
    unittest.main()
