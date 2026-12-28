# -*- coding: utf-8 -*-
"""graph.py — StateGraph assembly: deterministic supervisor scheduling + Send parallel fan-out.

Graph shape (mirrors docs/graph.mmd):

    START -> (1) load_corpus -> (2) parse_split -> (3) enrich -> dispatch
    dispatch  --Send wave fan-out--> (4) annotate / judges   (WAVE parallel instances per wave)
    annotate/judge --> collect --tasks remain?--> dispatch   (wave loop = rate control)
                             └─ all done -> (6) adjudicate -> (7) statistics
                                          -> (8) human_review(interrupt) -> (9) report -> END

Design notes:
- Supervisor routing in code: dispatch/collect are plain functions; the path is fully
  deterministic (reproducible). The LLM never decides routing.
- Send API: each wave runs WAVE annotation tasks concurrently (3 judges × 4 batches = 12),
  avoiding API rate-limit blowups.
- Checkpointer (SqliteSaver): state is snapshotted to run_dir/checkpoints.sqlite after every
  superstep, supporting interrupt/resume and resumable runs.
- Resumability: (batch_idx, role) pairs already present in annotations_raw.jsonl are not re-sent.
"""
import sqlite3
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from .config import DEFAULT_WAVE, JUDGE_ROLES
from .io_utils import load_jsonl
from .nodes.annotate_nodes import annotate_node, judge_node
from .nodes.corpus_nodes import enrich, load_corpus, parse_split
from .nodes.merge_nodes import adjudicate
from .nodes.report_nodes import report
from .nodes.review_nodes import human_review
from .nodes.stats_nodes import statistics
from .state import GraphState

WAVE_SIZE = DEFAULT_WAVE  # annotation tasks dispatched per wave (adjust via CLI --wave)


def _targets_for_samples(samples: int) -> list[str]:
    return ["mipvu_annotator"] if samples == 1 else JUDGE_ROLES


def _pending_candidates(state: GraphState) -> list[dict]:
    """(role, batch_idx) combinations not yet completed (absent from the jsonl)."""
    run_dir = Path(state["run_dir"])
    done = {(r.get("batch_idx"), r.get("role")) for r in load_jsonl(run_dir / "annotations_raw.jsonl")}
    targets = _targets_for_samples(state["samples"])
    n_batches = len(state["batches"])
    return [{"role": role, "batch_idx": i}
            for role in targets for i in range(1, n_batches + 1)
            if (i, role) not in done]


def dispatch(state: GraphState) -> dict:
    """Dispatcher node: pick the next wave of pending tasks (deterministic supervisor,
    never LLM-routed)."""
    candidates = _pending_candidates(state)
    wave_size = max(1, int(state.get("wave_size") or WAVE_SIZE))
    wave = candidates[:wave_size]
    exhausted = len(candidates) <= wave_size
    if wave:
        roles_desc = ", ".join(f"{t['role']}#batch{t['batch_idx']}" for t in wave)
        print(f"[dispatch] fanning out {len(wave)} task(s): {roles_desc}", flush=True)
    return {"next_tasks": wave, "exhausted": exhausted}


def route_dispatch(state: GraphState):
    """Conditional edge: fan the next wave out into parallel workers via Send;
    with no tasks left, jump straight to adjudication."""
    tasks = state.get("next_tasks") or []
    if not tasks:
        return "adjudicate"
    runs = state["run_dir"]
    protocol = state["protocol"]
    batches = state["batches"]
    return [Send("annotate" if t["role"] == "mipvu_annotator" else "judge",
                 {"role": t["role"], "batch_idx": t["batch_idx"],
                  "batch": batches[t["batch_idx"] - 1],
                  "protocol": protocol, "run_dir": runs})
            for t in tasks]


def route_collect(state: GraphState):
    """Wave loop: tasks remain -> back to dispatch; everything done -> adjudication."""
    return "adjudicate" if state.get("exhausted") else "dispatch"


def collect(state: GraphState) -> dict:
    """Barrier node after each parallel wave (prints progress)."""
    print(f"[collect] wave complete (raw records so far: {len(state.get('raw_records') or [])})", flush=True)
    return {}


def build_graph(checkpointer: SqliteSaver | None = None):
    """Assemble and compile the state graph. A checkpointer is required
    (interrupt/resume depends on it)."""
    g = StateGraph(GraphState)
    g.add_node("load_corpus", load_corpus)
    g.add_node("parse_split", parse_split)
    g.add_node("enrich", enrich)
    g.add_node("dispatch", dispatch)
    g.add_node("annotate", annotate_node)   # (4) main annotation worker (Send target)
    g.add_node("judge", judge_node)         # three-judge worker (Send target, same engine, different role)
    g.add_node("collect", collect)
    g.add_node("adjudicate", adjudicate)    # (6) majority-vote merge + reliability
    g.add_node("statistics", statistics)    # (7) summary.json + Excel
    g.add_node("human_review", human_review)  # (8) human-review interrupt
    g.add_node("report", report)            # (9) report writing

    g.add_edge(START, "load_corpus")
    g.add_edge("load_corpus", "parse_split")
    g.add_edge("parse_split", "enrich")
    g.add_edge("enrich", "dispatch")
    g.add_conditional_edges("dispatch", route_dispatch, ["annotate", "judge", "adjudicate"])
    g.add_edge("annotate", "collect")
    g.add_edge("judge", "collect")
    g.add_conditional_edges("collect", route_collect, ["dispatch", "adjudicate"])
    g.add_edge("adjudicate", "statistics")
    g.add_edge("statistics", "human_review")
    g.add_edge("human_review", "report")
    g.add_edge("report", END)

    return g.compile(checkpointer=checkpointer)


def make_checkpointer(run_dir: Path) -> SqliteSaver:
    """One SQLite checkpointer per run (where interrupt/checkpoint snapshots are stored)."""
    conn = sqlite3.connect(str(Path(run_dir) / "checkpoints.sqlite"), check_same_thread=False)
    return SqliteSaver(conn)
