# -*- coding: utf-8 -*-
"""review_nodes.py — (8) human-review node (LangGraph interrupt, human-in-the-loop).

No pending items -> pass straight through;
pending items -> interrupt() pauses the whole graph (state already persisted by the
checkpointer); resume with `python run.py resume --run-dir <dir> --decisions decisions.json`.

Resume payload format (the content of decisions.json):
  {"decisions": [{"pair_id": 4, "lang": "zh", "word": "some word",
                  "mipvu_label": "MRW, indirect", "note": "optional"}]}
  or {"skip": true} to skip review and finalize as-is.

After decisions are applied, summary and the Excel workbook are recomputed automatically
(numbers still come only from scripts) before entering the report node.
"""
import json
from pathlib import Path

from langgraph.types import interrupt

from ..config import LOW_CONF_THRESHOLD
from ..state import GraphState
from .stats_nodes import write_outputs


def human_review(state: GraphState) -> dict:
    """(8) Human review: interrupt -> apply decisions -> recompute statistics."""
    pending = state.get("pending_review") or []
    if state.get("no_review"):
        print("[human_review] --no-review: skipping the human-review interrupt", flush=True)
        return {"review_result": {"skipped": True, "n_applied": 0, "no_review": True}}
    if not pending:
        print("[human_review] no pending items, finalizing without review", flush=True)
        return {"review_result": {"skipped": True, "n_applied": 0}}

    answer = interrupt({
        "message": f"{len(pending)} annotation(s) need human adjudication (needs_review or confidence<{LOW_CONF_THRESHOLD})",
        "full_list_file": str(Path(state["run_dir"]) / "pending_review.json"),
        "pending_preview": pending[:30],
        "resume_hint": "python run.py resume --run-dir <run_dir> --decisions decisions.json (or --skip)",
        "decisions_format": [{"pair_id": 0, "lang": "zh|en", "word": "word",
                              "mipvu_label": "MRW, indirect", "note": "optional"}],
    })

    if not isinstance(answer, dict) or answer.get("skip"):
        print("[human_review] reviewer chose to skip", flush=True)
        return {"review_result": {"skipped": True, "n_applied": 0}}

    decisions = answer.get("decisions") or []
    merged = list(state.get("merged_annotations") or [])
    index = {(a["pair_id"], a["lang"], (a.get("word") or "").lower()): a for a in merged}
    applied = 0
    for d in decisions:
        try:
            a = index.get((int(d["pair_id"]), str(d["lang"]).lower(), str(d["word"]).lower()))
        except (TypeError, ValueError):
            continue
        if a is None:
            print(f"    [warning] review item not found: {d}", flush=True)
            continue
        a["mipvu_label"] = d["mipvu_label"]
        a["needs_review"] = False
        a["confidence"] = 1.0
        a["review_reason"] = "human review"
        if d.get("note"):
            a["note"] = d["note"]
        applied += 1

    # Rewrite annotations.json + recompute summary + regenerate Excel
    # (iron rule: numbers still come only from scripts)
    summary, xlsx_path = write_outputs(state["session"], merged, Path(state["run_dir"]),
                                       state["corpus_path"], state["limit"])
    pending2 = [a for a in merged
                if a.get("needs_review")
                or (a.get("confidence") is not None and float(a["confidence"]) < LOW_CONF_THRESHOLD)]
    (Path(state["run_dir"]) / "pending_review.json").write_text(
        json.dumps(pending2, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"[human_review] applied {applied}/{len(decisions)} decision(s) -> summary and Excel recomputed", flush=True)
    return {"merged_annotations": merged, "summary": summary, "pending_review": pending2,
            "review_result": {"skipped": False, "n_applied": applied}}
