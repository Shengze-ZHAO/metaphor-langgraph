# -*- coding: utf-8 -*-
"""Tests for deterministic.inter_judge (reliability metrics + majority-vote merge)."""
import unittest

from metaphor_langgraph.deterministic.inter_judge import (
    cohen_kappa, fleiss_kappa, gwet_ac1, merge_key, normalize_label,
)


def _ann(label):
    return {"mipvu_label": label, "word": "w", "lang": "en", "pair_id": 1,
            "basic_meaning": "b", "conceptual_metaphor": "T IS S"}


class TestReliability(unittest.TestCase):
    def test_perfect_agreement(self):
        rows = [["MRW, indirect"] * 3 for _ in range(10)]
        kappa, pct = fleiss_kappa(rows)
        self.assertEqual(kappa, 1.0)
        self.assertEqual(pct, 1.0)
        self.assertEqual(gwet_ac1(rows), 1.0)

    def test_disagreement_lower_than_agreement(self):
        rows = [["MRW, indirect", "non-MRW", "WIDLII"] for _ in range(5)]
        kappa, pct = fleiss_kappa(rows)
        self.assertEqual(pct, 0.0)
        self.assertLess(kappa, 0.0)

    def test_cohen_kappa_perfect(self):
        self.assertEqual(cohen_kappa(["A"] * 5, ["A"] * 5), 1.0)

    def test_normalize_label(self):
        self.assertEqual(normalize_label(""), "non-MRW")
        self.assertEqual(normalize_label("NON_MRw"), "non-MRW")
        self.assertEqual(normalize_label("MRW, indirect"), "MRW, indirect")


class TestMergeKey(unittest.TestCase):
    def test_unanimous_adopted(self):
        m = merge_key((1, "en", "w"), [_ann("MRW, indirect")] * 3)
        self.assertEqual(m["mipvu_label"], "MRW, indirect")
        self.assertEqual(m["agreement"], "3/3")
        self.assertFalse(m["needs_review"])
        self.assertEqual(m["confidence"], 1.0)

    def test_two_thirds_adopted_with_review(self):
        m = merge_key((1, "en", "w"), [_ann("MRW, indirect"), _ann("MRW, indirect"), _ann("non-MRW")])
        self.assertEqual(m["mipvu_label"], "MRW, indirect")
        self.assertEqual(m["agreement"], "2/3")
        self.assertTrue(m["needs_review"])
        self.assertEqual(m["confidence"], 0.67)

    def test_three_way_disagreement_demoted_to_widlii(self):
        m = merge_key((1, "en", "w"), [_ann("MRW, indirect"), _ann("MRW, direct"), _ann("non-MRW")])
        self.assertEqual(m["mipvu_label"], "WIDLII")
        self.assertEqual(m["agreement"], "0/3")
        self.assertTrue(m["needs_review"])
        self.assertEqual(m["confidence"], 0.5)
        self.assertIn("WIDLII", m["review_reason"])

    def test_missing_judge_counts_as_non_mrw(self):
        # Convention: a judge with no entry votes non-MRW, so 2 x non-MRW outvotes 1 x SIM.
        m = merge_key((1, "en", "w"), [None, _ann("SIM"), None])
        self.assertEqual(m["mipvu_label"], "non-MRW")
        self.assertEqual(m["judge_labels"]["judge1"], "non-MRW")
        self.assertEqual(m["judge_labels"]["judge3"], "non-MRW")
        self.assertEqual(m["agreement"], "2/3")
        self.assertTrue(m["needs_review"])


if __name__ == "__main__":
    unittest.main()
