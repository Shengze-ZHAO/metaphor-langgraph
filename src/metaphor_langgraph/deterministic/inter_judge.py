# -*- coding: utf-8 -*-
"""
inter_judge.py — three-judge adjudication (inter-annotator reliability + majority-vote merge)

The MIPVU protocol requires inter-annotator reliability checks. This script takes three
independent annotation sets (three role-based LLM passes, or a human+LLM mix) and produces:
  1. Majority-vote merged annotations (3/3 or 2/3 agreement adopted; three-way
     disagreement -> WIDLII + pending review)
  2. Inter-annotator reliability: Fleiss' kappa (3 raters) + pairwise Cohen's kappa
  3. The disagreement list (needs_review=True, confidence < 0.8) for the
     "Human Review Queue" sheet and manual spot-check backfill

kappa interpretation convention: < 0.4 weak | 0.4-0.6 moderate | 0.6-0.8 substantial | 0.8-1.0 almost perfect.

Standalone usage:
  python inter_judge.py --judges judge1.json judge2.json judge3.json \
      --output annotations_merged.json [--report adjudication_report.txt]

Input file structure: {"annotations": [...]} or [...] (the standard annotation format).
A judge with no entry for an item is treated as judging non-MRW (standard MIPVU
reliability practice).
"""
import argparse
import json
import os
from collections import Counter, defaultdict
from datetime import datetime

LABELS_ORDER = ["MRW, indirect", "MRW, direct", "MRW, implicit", "SIM", "WIDLII", "non-MRW"]


def load_annotations(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict) and "annotations" in data:
        return data["annotations"]
    if isinstance(data, list):
        return data
    raise SystemExit(f"[inter_judge] unrecognized annotation file structure: {path}")


def normalize_label(lbl):
    s = (lbl or "").strip()
    if not s or s.lower() in ("none", "non-mrw", "non_mrw"):
        return "non-MRW"
    return s


def build_matrix(judge_files):
    """index: (pair_id, lang, word) -> [ann_j1_or_None, ann_j2_or_None, ann_j3_or_None]"""
    index = defaultdict(lambda: [None, None, None])
    meta_files = []
    for j, path in enumerate(judge_files):
        meta_files.append(os.path.basename(path))
        for a in load_annotations(path):
            pid = a.get("pair_id")
            lang = (a.get("lang") or "").lower()
            word = (a.get("word") or "").strip().lower()
            if pid is None or lang not in ("zh", "en") or not word:
                continue
            index[(pid, lang, word)][j] = a
    return index, meta_files


def fleiss_kappa(matrix):
    """
    matrix: [[cat_j1, cat_j2, cat_j3], ...] (category strings)
    Returns (fleiss_kappa, percent_agreement). kappa is sensitive to highly skewed
    categories (the prevalence paradox): when one category exceeds 80%, read Gwet's AC1
    and percent agreement as the primary indicators.
    """
    cats = sorted({c for row in matrix for c in row})
    n_r = 3  # number of raters
    p_c = Counter()
    for row in matrix:
        p_c.update(row)
    total_n = len(matrix) * n_r
    p_e = sum((p_c[c] / total_n) ** 2 for c in cats)
    P = []
    for row in matrix:
        cnt = Counter(row)
        P.append((sum(v * v for v in cnt.values()) - n_r) / (n_r * (n_r - 1)))
    P_bar = sum(P) / len(P) if P else 0.0
    kappa = 1.0 if p_e == 1.0 else (P_bar - p_e) / (1 - p_e)
    return round(kappa, 4), round(P_bar, 4)


def gwet_ac1(matrix):
    """
    Gwet's AC1 (multiple categories, r=3): robust to highly skewed categories; the
    recommended indicator for high-prevalence MIPVU settings.
    pe(gamma) = (1/(k-1)) * sum_c pi_c (1 - pi_c)
    """
    cats = sorted({c for row in matrix for c in row})
    k = len(cats)
    if k <= 1:
        return 1.0
    p_c = Counter()
    for row in matrix:
        p_c.update(row)
    total_n = len(matrix) * 3
    pe = sum((p_c[c] / total_n) * (1 - p_c[c] / total_n) for c in cats) / (k - 1)
    P = []
    for row in matrix:
        cnt = Counter(row)
        P.append((sum(v * v for v in cnt.values()) - 3) / 6)
    P_bar = sum(P) / len(P) if P else 0.0
    if pe == 1.0:
        return 1.0
    return round((P_bar - pe) / (1 - pe), 4)


def cohen_kappa(a, b):
    """Pairwise Cohen's kappa (equal-length category sequences)."""
    assert len(a) == len(b)
    cats = sorted(set(a) | set(b))
    n = len(a)
    po = sum(1 for x, y in zip(a, b) if x == y) / n
    pa = Counter(a)
    pb = Counter(b)
    pe = sum((pa[c] / n) * (pb[c] / n) for c in cats)
    if pe == 1.0:
        return 1.0
    return round((po - pe) / (1 - pe), 4)


def interpret(k):
    if k >= 0.8:
        return "almost perfect"
    if k >= 0.6:
        return "substantial"
    if k >= 0.4:
        return "moderate"
    return "weak (review disagreements)"


def merge_key(key, judge_anns):
    """Majority-vote merge for one item. Returns the merged annotation dict
    (three-way disagreement -> WIDLII + pending review)."""
    labels = [normalize_label(a["mipvu_label"]) if a else "non-MRW" for a in judge_anns]
    cnt = Counter(labels)
    top_label, top_n = cnt.most_common(1)[0]
    three_way = top_n == 1 and len(cnt) == 3

    if three_way:
        adopted = "WIDLII"
        confidence = 0.5
        needs_review = True
        reason = "three judges fully disagree -> demoted to WIDLII, pending human adjudication"
    else:
        adopted = top_label if top_n >= 2 else top_label
        confidence = round(top_n / 3, 2) if top_n >= 2 else 0.5
        needs_review = top_n < 3
        reason = "" if top_n == 3 else f"only {top_n}/3 judges agree"

    # use a majority-side judge record as the field template (prefer the most informative)
    base = None
    for a, lbl in zip(judge_anns, labels):
        if a and lbl == adopted:
            base = a
            if a.get("basic_meaning") or a.get("conceptual_metaphor"):
                break
    if base is None:
        base = next((a for a in judge_anns if a), {})

    merged = {
        "pair_id": key[0], "lang": key[1],
        "word": base.get("word") or key[2],
        "mipvu_label": adopted,
        "contextual_meaning": base.get("contextual_meaning", ""),
        "basic_meaning": base.get("basic_meaning", ""),
        "basic_domain": base.get("basic_domain", ""),
        "context_domain": base.get("context_domain", ""),
        "conceptual_metaphor": base.get("conceptual_metaphor", ""),
        "source_domain": base.get("source_domain", ""),
        "target_domain": base.get("target_domain", ""),
        "note": base.get("note", ""),
        "dict_source": base.get("dict_source", ""),
        "confidence": confidence,
        "needs_review": needs_review,
        "review_reason": reason,
        "judge_labels": {f"judge{i+1}": lbl for i, lbl in enumerate(labels)},
        "agreement": f"{top_n}/3" if not three_way else "0/3",
    }
    return merged


def main():
    ap = argparse.ArgumentParser(description="Three-judge adjudication: majority-vote merge + reliability")
    ap.add_argument("--judges", nargs=3, required=True, metavar="JUDGE.json",
                    help="three independent annotation files (ordered judge1/2/3)")
    ap.add_argument("--output", default="annotations_merged.json", help="merged output path")
    ap.add_argument("--report", default=None, help="optional disagreement + reliability report txt")
    args = ap.parse_args()

    index, meta_files = build_matrix(args.judges)
    if not index:
        raise SystemExit("[inter_judge] no valid items in the three annotation files.")

    # --- reliability matrix: all items (missing verdict = non-MRW) ---
    rows = [[normalize_label(a["mipvu_label"]) if a else "non-MRW" for a in judge_anns]
            for judge_anns in index.values()]
    kappa_f, pct_agree = fleiss_kappa(rows)
    ac1 = gwet_ac1(rows)
    pairs = list(zip(*rows))
    kappas_c = {
        "judge1-judge2": cohen_kappa(pairs[0], pairs[1]),
        "judge1-judge3": cohen_kappa(pairs[0], pairs[2]),
        "judge2-judge3": cohen_kappa(pairs[1], pairs[2]),
    }
    # category skew: one category > 80% -> prevalence-paradox warning
    all_cats = Counter(c for row in rows for c in row)
    skew = max(all_cats.values()) / sum(all_cats.values()) if all_cats else 0

    # --- merge ---
    merged = []
    for key, judge_anns in sorted(index.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2])):
        merged.append(merge_key(key, judge_anns))
    n_review = sum(1 for m in merged if m["needs_review"])
    agree3 = sum(1 for m in merged if m["agreement"] == "3/3")

    result = {
        "meta": {
            "generated": datetime.now().isoformat(timespec="seconds"),
            "judges": meta_files,
            "n_items": len(merged),
            "unanimous": agree3,
            "needs_review": n_review,
            "percent_agreement_3judge": pct_agree,
            "fleiss_kappa": kappa_f,
            "fleiss_interpretation": interpret(kappa_f),
            "gwet_ac1": ac1,
            "gwet_interpretation": interpret(ac1),
            "cohen_kappa": kappas_c,
            "category_skew": round(skew, 3),
            "note": "Three-judge majority vote: 3/3 adopted outright, 2/3 adopted with reduced confidence, "
                    "three-way disagreement demoted to WIDLII and queued for human review. When categories are "
                    "heavily skewed (one category > 80%), kappa is depressed by the prevalence paradox — read AC1 "
                    "and percent agreement as the primary reliability indicators (standard MIPVU practice).",
        },
        "annotations": merged,
    }
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)

    print(f"[inter_judge] merged {len(merged)} items -> {os.path.abspath(args.output)}")
    print(f"  3-judge agreement = {pct_agree:.1%}; category skew = {skew:.1%}")
    print(f"  Gwet's AC1 = {ac1}  ({interpret(ac1)})"
          + ("  [categories skewed: read AC1/agreement as primary]" if skew > 0.8 else ""))
    print(f"  Fleiss' kappa = {kappa_f}  ({interpret(kappa_f)})")
    for k, v in kappas_c.items():
        print(f"  Cohen' kappa {k} = {v}  ({interpret(v)})")
    print(f"  unanimous {agree3}; pending human adjudication {n_review}")
    if n_review:
        review_words = [
            f"{m['word']}({'/'.join(m['judge_labels'].values())})"
            for m in merged if m["needs_review"]
        ]
        print("  disagreed items: ", ", ".join(review_words[:15]) + (" ..." if len(review_words) > 15 else ""))

    if args.report:
        with open(args.report, "w", encoding="utf-8") as f:
            f.write("Three-Judge Adjudication Report\n" + "=" * 60 + "\n")
            f.write(f"Fleiss' kappa = {kappa_f} ({interpret(kappa_f)})\n")
            for k, v in kappas_c.items():
                f.write(f"Cohen' kappa {k} = {v} ({interpret(v)})\n\n")
            f.write("Disagreed items (pending human adjudication)\n" + "-" * 60 + "\n")
            for m in merged:
                if m["needs_review"]:
                    f.write(f"P{m['pair_id']} [{m['lang']}] {m['word']} -> adopted: {m['mipvu_label']}\n")
                    for j, lbl in m["judge_labels"].items():
                        f.write(f"  {j}: {lbl}\n")
                    f.write(f"  reason: {m['review_reason']}\n\n")
        print(f"[inter_judge] report -> {os.path.abspath(args.report)}")


if __name__ == "__main__":
    main()
