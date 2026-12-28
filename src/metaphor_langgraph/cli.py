# -*- coding: utf-8 -*-
"""cli.py — command-line entry: run (a fresh run) / resume (continue after human review) / show (inspect results)."""
import argparse
import json
from pathlib import Path

from langgraph.types import Command

from .config import corpus_path_for
from .graph import build_graph, make_checkpointer
from .io_utils import make_run_dir


def _print_final(final: dict, run_dir: Path):
    """Final console brief."""
    summary = final.get("summary") or {}
    print("=" * 62)
    print(f"[done] output directory: {run_dir}")
    if summary:
        print(f"  metaphor density / 1k tokens: zh {summary.get('zh_metaphor_density_per_1000')} / "
              f"en {summary.get('en_metaphor_density_per_1000')}")
        print(f"  top source domains: {summary.get('top_source_domains', [])[:5]}")
        pc = summary.get("pair_contrast", {})
        print(f"  zh-en contrast: metaphorical in both {pc.get('both_metaphorical')} / "
              f"zh-only {pc.get('zh_only')} / en-only {pc.get('en_only')}")
        print(f"  pending human adjudication (confidence<0.8): {summary.get('low_confidence_count')}")
    meta = final.get("adjudication_meta") or {}
    if meta.get("mode") == "3-judge":
        print(f"  3-judge agreement {meta.get('percent_agreement_3judge'):.1%} | "
              f"Gwet's AC1 {meta.get('gwet_ac1')} | Fleiss' kappa {meta.get('fleiss_kappa')}")
    review = final.get("review_result") or {}
    if review.get("n_applied"):
        print(f"  human-review decisions applied: {review['n_applied']} (summary/Excel recomputed)")
    print(f"  deliverables: Metaphor_Analysis_*.xlsx + summary.json + annotations.json + metaphor_analysis_report.md")
    print(f"  tracing: thread_id = {run_dir.name} (use it to locate the run in LangSmith / resume)")


def main():
    ap = argparse.ArgumentParser(prog="metaphor-lg",
                                 description="LangGraph metaphor identification pipeline "
                                             "(MIPVU x Send parallelism x interrupt-based human review)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("run", help="start a fresh run")
    p.add_argument("--year", type=int, default=None,
                   help="corpus year: look for a *.txt containing N in the corpus directory (e.g. 2025)")
    p.add_argument("--input", default="", help="corpus file (interleaved TXT / aligned Excel; two TXT mode adds --file2)")
    p.add_argument("--file2", default="", help="English-side TXT (two-file paired mode)")
    p.add_argument("--limit", type=int, default=20, help="max sentence pairs to evaluate (0 = full text)")
    p.add_argument("--batch-size", type=int, default=8, help="sentence pairs per batch (default 8)")
    p.add_argument("--samples", type=int, default=1, choices=[1, 3],
                   help="1 = single main annotator; 3 = three independent judges + majority vote + reliability")
    p.add_argument("--wave", type=int, default=4, help="annotation tasks dispatched concurrently per wave (default 4)")
    p.add_argument("--output", default="", help="output directory (default output/<corpus>_langgraph_<timestamp>)")
    p.add_argument("--no-review", action="store_true", help="skip the human-review interrupt (pending items only go to Excel)")

    r = sub.add_parser("resume", help="resume after the human-review interrupt")
    r.add_argument("--run-dir", required=True, help="output directory of the run (contains checkpoints.sqlite)")
    g = r.add_mutually_exclusive_group(required=True)
    g.add_argument("--decisions", default=None, help="decisions.json: human adjudications to apply")
    g.add_argument("--skip", action="store_true", help="skip review and finalize as-is")

    s = sub.add_parser("show", help="inspect the results and artifacts of a run")
    s.add_argument("--run-dir", required=True)

    args = ap.parse_args()

    if args.cmd == "run":
        corpus = corpus_path_for(args.year, args.input)
        run_dir = Path(args.output) if args.output else make_run_dir(corpus.stem)
        run_dir.mkdir(parents=True, exist_ok=True)
        inputs = {
            "corpus_path": str(corpus),
            "file2": args.file2 or "",
            "samples": args.samples,
            "limit": args.limit,
            "batch_size": args.batch_size,
            "wave_size": args.wave,
            "no_review": bool(args.no_review),
            "run_dir": str(run_dir),
        }
        graph = build_graph(make_checkpointer(run_dir))
        config = {"configurable": {"thread_id": run_dir.name}, "recursion_limit": 500}
        print(f"[run] output directory = {run_dir}\n[run] thread_id = {run_dir.name} (same name in LangSmith)")
        final = graph.invoke(inputs, config)
        _print_final(final, run_dir)

    elif args.cmd == "resume":
        run_dir = Path(args.run_dir)
        if not (run_dir / "checkpoints.sqlite").exists():
            raise SystemExit(f"{run_dir / 'checkpoints.sqlite'} not found — this run has no checkpoint to resume.")
        if args.skip:
            payload = {"skip": True}
        else:
            payload = {"decisions": json.loads(Path(args.decisions).read_text(encoding="utf-8"))}
        graph = build_graph(make_checkpointer(run_dir))
        config = {"configurable": {"thread_id": run_dir.name}, "recursion_limit": 500}
        final = graph.invoke(Command(resume=payload), config)
        _print_final(final, run_dir)

    elif args.cmd == "show":
        run_dir = Path(args.run_dir)
        summary_p = run_dir / "summary.json"
        if not summary_p.exists():
            raise SystemExit(f"summary.json not found — has the run finished? ({run_dir})")
        summary = json.loads(summary_p.read_text(encoding="utf-8"))
        pending_p = run_dir / "pending_review.json"
        pending = json.loads(pending_p.read_text(encoding="utf-8")) if pending_p.exists() else []
        print(f"run directory: {run_dir}")
        print(f"  corpus: {summary.get('corpus')} | evaluated {summary.get('evaluated_pairs')}"
              f"/{summary.get('total_pairs')} pairs")
        print(f"  density / 1k tokens: zh {summary.get('zh_metaphor_density_per_1000')} / "
              f"en {summary.get('en_metaphor_density_per_1000')}")
        print(f"  top source domains: {summary.get('top_source_domains', [])[:5]}")
        print(f"  pending human adjudication: {len(pending)} item(s) (pending_review.json)")
        print("  files: " + ", ".join(sorted(x.name for x in run_dir.iterdir())))


if __name__ == "__main__":
    main()
