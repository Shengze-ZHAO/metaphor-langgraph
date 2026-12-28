# -*- coding: utf-8 -*-
"""io_utils.py — lightweight IO: JSONL read/append (the source of truth for resumable runs)
plus run-directory management."""
import json
import time
from pathlib import Path

from .config import OUTPUT_ROOT


def load_jsonl(path: Path) -> list[dict]:
    """Read a JSONL file (bad lines are skipped, so a partially written line
    never invalidates the whole file when resuming)."""
    if not Path(path).exists():
        return []
    recs = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            recs.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return recs


def append_jsonl(path: Path, rec: dict):
    """Append one record (each batch is flushed to disk immediately — after a crash,
    a re-run automatically skips completed batches)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def make_run_dir(base_name: str) -> Path:
    """Create a timestamped output directory: output/<corpus_name>_langgraph_<timestamp>."""
    ts = time.strftime("%Y%m%d_%H%M%S")
    d = OUTPUT_ROOT / f"{base_name}_langgraph_{ts}"
    d.mkdir(parents=True, exist_ok=True)
    return d
