# -*- coding: utf-8 -*-
"""merge_nodes.py — (6) adjudication / merge node.

Data source = run_dir/annotations_raw.jsonl (the complete source of truth for resumable
runs; read from disk rather than from state, so records are intact no matter which wave
a crash happened in).

samples=1: aggregate all main-annotator annotations directly.
samples=3: three-judge majority-vote merge (pure functions from deterministic/inter_judge.py) —
           3/3 adopted; 2/3 adopted with reduced confidence; three-way disagreement demoted
           to WIDLII and queued for human review; Gwet's AC1 / Fleiss' kappa / pairwise
           Cohen's kappa computed alongside.
"""
import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from ..config import JUDGE_ROLES
from ..deterministic.inter_judge import (
    cohen_kappa, fleiss_kappa, gwet_ac1, interpret, merge_key, normalize_label,
)
from ..io_utils import load_jsonl
from ..state import GraphState


def _adjudicate_three_judges(recs: list[dict], run_dir: Path) -> tuple[list, dict]:
    """Three-judge merge (in-memory version of inter_judge.main; produces the same files)."""
    index = defaultdict(lambda: [None, None, None])   # (pid, lang, word) -> [j1, j2, j3]
    per_judge = defaultdict(list)
    for r in recs:
        role = r.get("role", "")
        if role not in JUDGE_ROLES:
            continue
        j = JUDGE_ROLES.index(role)
        for a in r.get("annotations", []):
            pid, lang = a.get("pair_id"), (a.get("lang") or "").lower()
            word = (a.get("word") or "").strip().lower()
            if pid is None or lang not in ("zh", "en") or not word:
                continue
            index[(pid, lang, word)][j] = a
        per_judge[role].extend(r.get("annotations", []))

    # judge{s}.json archives (provenance)
    for s, role in enumerate(JUDGE_ROLES, start=1):
        (run_dir / f"judge{s}.json").write_text(
            json.dumps({"annotations": per_judge.get(role, [])}, ensure_ascii=False, indent=1),
            encoding="utf-8")

    if not index:
        return [], {"mode": "3-judge", "n_items": 0}

    # --- reliability (missing verdict = non-MRW, the usual MIPVU convention) ---
    rows = [[normalize_label(a["mipvu_label"]) if a else "non-MRW" for a in v]
            for v in index.values()]
    kappa_f, pct_agree = fleiss_kappa(rows)
    ac1 = gwet_ac1(rows)
    pairs = list(zip(*rows))
    kappas_c = {
        "judge1-judge2": cohen_kappa(pairs[0], pairs[1]),
        "judge1-judge3": cohen_kappa(pairs[0], pairs[2]),
        "judge2-judge3": cohen_kappa(pairs[1], pairs[2]),
    }
    all_cats = Counter(c for row in rows for c in row)
    skew = max(all_cats.values()) / sum(all_cats.values()) if all_cats else 0

    # --- majority-vote merge ---
    merged = [merge_key(key, judge_anns)
              for key, judge_anns in sorted(index.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2]))]
    n_review = sum(1 for m in merged if m["needs_review"])
    agree3 = sum(1 for m in merged if m["agreement"] == "3/3")

    meta = {
        "mode": "3-judge",
        "generated": datetime.now().isoformat(timespec="seconds"),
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
                "heavily skewed (one category > 80%), kappa is depressed by the prevalence paradox — "
                "read AC1 and percent agreement as the primary reliability indicators.",
    }

    # adjudication_report.txt
    with open(run_dir / "adjudication_report.txt", "w", encoding="utf-8") as f:
        f.write("Three-Judge Adjudication Report\n" + "=" * 60 + "\n")
        f.write(f"Fleiss' kappa = {kappa_f} ({interpret(kappa_f)})\n")
        for k, v in kappas_c.items():
            f.write(f"Cohen' kappa {k} = {v} ({interpret(v)})\n\n")
        f.write("Disagreed items (pending human adjudication)\n" + "-" * 60 + "\n")
        for m in merged:
            if m["needs_review"]:
                f.write(f"P{m['pair_id']} [{m['lang']}] {m['word']} -> adopted: {m['mipvu_label']}\n")
                for jname, lbl in m["judge_labels"].items():
                    f.write(f"  {jname}: {lbl}\n")
                f.write(f"  reason: {m['review_reason']}\n\n")

    print(f"[adjudicate] merged {len(merged)} items | 3-judge agreement {pct_agree:.1%} | "
          f"Gwet's AC1 = {ac1} ({interpret(ac1)}) | Fleiss' kappa = {kappa_f}", flush=True)
    print(f"  unanimous {agree3}; pending human adjudication {n_review}", flush=True)
    return merged, meta


def adjudicate(state: GraphState) -> dict:
    """(6) Adjudication: read the full annotations_raw.jsonl -> merge -> annotations.json."""
    run_dir = Path(state["run_dir"])
    recs = load_jsonl(run_dir / "annotations_raw.jsonl")

    if state["samples"] == 3:
        merged, meta = _adjudicate_three_judges(recs, run_dir)
    else:
        merged = [a for r in recs if r.get("role") == "mipvu_annotator" for a in r.get("annotations", [])]
        meta = {"mode": "single", "n_records": len(recs),
                "n_annotations": len(merged),
                "generated": datetime.now().isoformat(timespec="seconds")}
        print(f"[adjudicate] single-annotator mode: aggregated {len(merged)} annotations", flush=True)

    (run_dir / "annotations.json").write_text(
        json.dumps({"meta": meta, "annotations": merged}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    print(f"  -> annotations.json ({len(merged)} annotations)", flush=True)
    return {"merged_annotations": merged, "adjudication_meta": meta}
