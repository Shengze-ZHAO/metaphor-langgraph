# -*- coding: utf-8 -*-
"""state.py — graph state definitions (the heart of LangGraph: state graph = State + node updates).

GraphState      : the shared state threaded through the whole graph. Nodes return
                  "partial update dicts"; LangGraph merges them.
Annotated[...]  : fields with a reducer — when the Send-parallel workers write to these
                  fields concurrently, _add_lists concatenates them (the "reduce" side of
                  map-reduce).
AnnotateInput   : the isolated input fanned out to each annotation worker via Send.
                  Workers cannot see the shared state — everything they need is in the
                  payload, which also guarantees the three judges never share judgments.
"""
import operator
from typing import Annotated, TypedDict


def _add_lists(left: list | None, right: list | None) -> list:
    """Reducer: concatenate two lists (the merge rule for concurrent writes)."""
    return list(left or []) + list(right or [])


# Semantic alias, easier to read when reviewing the graph
add_list = Annotated


class GraphState(TypedDict):
    # ---- run configuration (injected at invoke time) ----
    corpus_path: str        # corpus file path
    file2: str              # English-side TXT for two-file mode (optional)
    samples: int            # 1 = single main annotator; 3 = independent three-judge panel
    limit: int              # max sentence pairs to evaluate (0 = full text)
    batch_size: int         # sentence pairs per batch
    wave_size: int          # annotation tasks dispatched concurrently per wave (rate control)
    no_review: bool         # True = skip the human-review interrupt
    run_dir: str            # output directory for this run (jsonl / Excel / report / checkpoints)

    # ---- stage artifacts ----
    protocol: str           # full MIPVU protocol text (loaded by load_corpus, injected into every prompt)
    session: dict           # parse_split + enrich output (pairs / tokens / keyness)
    batches: list           # sentence-pair batches [[pair, ...], ...]

    # ---- parallel collection (reducer concatenates) ----
    annotations: Annotated[list, _add_lists]   # annotations returned by each worker
    raw_records: Annotated[list, _add_lists]   # mirror of records written to annotations_raw.jsonl
    logs: Annotated[list, _add_lists]          # observability log lines

    # ---- dispatch (wave loop) ----
    next_tasks: list        # next wave of tasks to fan out [{role, batch_idx, ...}]
    exhausted: bool         # whether every task has been dispatched

    # ---- merging & statistics ----
    merged_annotations: list    # merged annotations (samples=1: aggregate; =3: majority vote)
    adjudication_meta: dict     # reliability metadata (AC1 / kappa ...)
    summary: dict               # statistical summary (script-computed; the only number source for the report)
    pending_review: list        # items queued for human adjudication
    review_result: dict         # human-review outcome
    report_path: str            # path of the final report


class AnnotateInput(TypedDict):
    """Isolated input sent to each annotation worker via Send."""
    role: str        # mipvu_annotator | judge1 | judge2 | judge3
    batch_idx: int   # 1-based batch number
    batch: list      # list of sentence pairs (a slice of session["pairs"], with tokens)
    protocol: str    # full MIPVU protocol text
    run_dir: str     # output directory (worker appends to annotations_raw.jsonl)
