# -*- coding: utf-8 -*-
"""report_nodes.py — (9) report-writing node (the LLM may only quote summary.json;
computing numbers itself is forbidden)."""
import json
import re
from pathlib import Path

from ..llm import build_llm
from ..prompts import build_messages
from ..state import GraphState


def report(state: GraphState) -> dict:
    """(9) Report writing: summary + annotation details -> metaphor_analysis_report.md."""
    summary = state["summary"]
    merged = state.get("merged_annotations") or []

    llm = build_llm()
    msgs = build_messages(
        "report", "report_writer",
        {
            "summary_json": json.dumps(summary, ensure_ascii=False, indent=1),
            "annotations_json": json.dumps(merged, ensure_ascii=False)[:60000],  # truncate very long payloads
        },
        protocol="",  # the report node does not need the MIPVU protocol
    )
    resp = llm.invoke(msgs)
    md = resp.content if isinstance(resp.content, str) else str(resp.content)
    md = re.sub(r"^```(?:markdown|md)?\s*\n?", "", md.strip())   # strip a possible code fence
    md = re.sub(r"\n?```\s*$", "", md)

    path = Path(state["run_dir"]) / "metaphor_analysis_report.md"
    path.write_text(md, encoding="utf-8")
    print(f"[report] report written -> {path}", flush=True)
    return {"report_path": str(path)}
