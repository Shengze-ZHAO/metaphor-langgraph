# -*- coding: utf-8 -*-
"""annotate_nodes.py — (4) MIPVU annotation worker (the parallel unit fanned out via Send).

One function serves both kinds of role (contract QA built in, retries <= 2):
  annotate node: role = mipvu_annotator (the only judge when samples=1)
  judge    node: role = judge1/2/3 (the three-judge panel when samples=3, each judging the same batches)

A worker only receives its Send payload (AnnotateInput) — no shared state, no other judges'
output. Judge independence is guaranteed by the graph structure itself.
"""
from pathlib import Path

from ..config import MAX_ATTEMPTS
from ..deterministic.contracts import extract_json_object, validate_batch
from ..io_utils import append_jsonl
from ..llm import build_llm
from ..prompts import build_messages
from ..state import AnnotateInput


def annotation_worker(payload: AnnotateInput) -> dict:
    """Generic annotation worker: LLM judgment -> robust JSON extraction -> contract
    validation (retry <= 2 on failure).

    Persistence: each completed batch is appended to run_dir/annotations_raw.jsonl
    immediately (the source of truth for resumable runs).
    Returns: {"annotations": [...], "raw_records": [...], "logs": [...]} — merged back
    into the shared state by the reducers.
    """
    role = payload["role"]
    batch_idx = payload["batch_idx"]
    batch = payload["batch"]
    protocol = payload["protocol"]
    run_dir = Path(payload["run_dir"])

    # token map for validation + the per-pair payload for the LLM (source text + candidate words)
    token_map = {p["pair_id"]: {"zh": p["zh"]["tokens"], "en": p["en"]["tokens"]} for p in batch}
    items = [{
        "pair_id": p["pair_id"],
        "zh": p["zh"]["text"],
        "en": p["en"]["text"],
        "zh_candidates": [t["word"] for t in p["zh"]["tokens"] if t["is_candidate"]],
        "en_candidates": [t["word"] for t in p["en"]["tokens"] if t["is_candidate"]],
    } for p in batch]

    node_id = "annotate" if role == "mipvu_annotator" else "judge"
    judge_name = "main annotator" if role == "mipvu_annotator" else f"{role} (independent)"
    llm = build_llm()  # built fresh per call: judges share no session/context

    anns: list = []
    attempt = 0
    parsed = False
    for attempt in range(1, MAX_ATTEMPTS + 1):
        msgs = build_messages(node_id, role,
                              {"judge_name": judge_name, "batch": items}, protocol)
        resp = llm.invoke(msgs)
        obj = extract_json_object(resp.content if isinstance(resp.content, str) else "")
        if obj is None:
            print(f"    [retry] {role} batch {batch_idx}: attempt {attempt} output not parseable as JSON"
                  + ("; retrying..." if attempt < MAX_ATTEMPTS else "; retry limit reached"), flush=True)
            continue
        anns = validate_batch(obj, token_map)
        parsed = True
        break  # accept on first successful parse (0 valid annotations only triggers a warning)

    rec = {"batch_idx": batch_idx, "role": role, "attempt": attempt,
           "n": len(anns), "annotations": anns}
    append_jsonl(run_dir / "annotations_raw.jsonl", rec)  # resumability: flush immediately

    if not parsed:
        print(f"    [warning] {role} batch {batch_idx}: output could not be parsed, n=0 for this batch; "
              f"delete the matching jsonl line and re-run to re-annotate", flush=True)
    elif not anns:
        print(f"    [warning] {role} batch {batch_idx}: output parsed but contains no valid annotations", flush=True)
    print(f"  [annotate] {role} · batch {batch_idx} -> {len(anns)} annotation(s) (attempt {attempt})", flush=True)
    return {"annotations": anns, "raw_records": [rec],
            "logs": [f"{role}#batch{batch_idx}: n={len(anns)} attempt={attempt}"]}


def annotate_node(payload: AnnotateInput) -> dict:
    """(4) MIPVU annotation node (fanned out via Send; one parallel instance per batch)."""
    return annotation_worker(payload)


def judge_node(payload: AnnotateInput) -> dict:
    """Judge node (fanned out via Send when samples=3: 3 judges x N batches, all parallel)."""
    return annotation_worker(payload)
