# -*- coding: utf-8 -*-
"""corpus_nodes.py — (1) corpus loading -> (2) corpus parsing -> (3) semantic-domain features.

All three nodes are deterministic code (calling pure functions from deterministic/) and
never touch the LLM: numbers and textual features are fixed here; the LLM only judges
semantics afterwards.
"""
import json
from collections import Counter
from pathlib import Path

from ..config import JUDGE_ROLES
from ..deterministic import contracts
from ..deterministic import domain_lexicon as dl
from ..deterministic import parse_input as pi
from ..state import GraphState


def load_corpus(state: GraphState) -> dict:
    """(1) Load corpus metadata: read the full MIPVU protocol text (injected into every
    annotation prompt later)."""
    path = Path(state["corpus_path"])
    protocol = contracts.load_protocol()
    print(f"[load_corpus] corpus: {path.name} | MIPVU protocol loaded ({len(protocol)} chars)", flush=True)
    return {"protocol": protocol, "logs": [f"load_corpus: {path}"]}


def parse_split(state: GraphState) -> dict:
    """(2) Parse corpus: route among three formats + jieba/regex tokenization +
    candidate-word pre-screening + batching.

    All work is delegated to pure functions in deterministic/parse_input.py.
    """
    path = Path(state["corpus_path"])
    file2 = state.get("file2") or ""

    if path.suffix.lower() in (".xlsx", ".xls"):
        pairs_raw = pi.parse_excel(str(path))
        desc = f"aligned Excel: {path.name}"
    elif file2:
        pairs_raw = pi.parse_two_txt(str(path), file2)
        desc = f"two TXT files: {path.name} + {Path(file2).name}"
    else:
        pairs_raw = pi.parse_interleaved_txt(str(path), None)
        desc = f"interleaved TXT: {path.name}"

    # Tokenize + pre-screen candidates (deterministic)
    pairs = []
    zh_tok_total = en_tok_total = 0
    for i, p in enumerate(pairs_raw, start=1):
        zh_tokens, zh_dc = pi.analyze_tokens(pi.tokenize_zh(p["zh"]), "zh")
        en_tokens, en_dc = pi.analyze_tokens(pi.tokenize_en(p["en"]), "en")
        zh_tok_total += len(zh_tokens)
        en_tok_total += len(en_tokens)
        pairs.append({
            "pair_id": i,
            "zh": {"text": p["zh"], "tokens": zh_tokens, "domain_counts": dict(zh_dc)},
            "en": {"text": p["en"], "tokens": en_tokens, "domain_counts": dict(en_dc)},
        })

    session = {
        "meta": {
            "source": desc,
            "n_pairs": len(pairs),
            "zh_word_tokens": zh_tok_total,
            "en_word_tokens": en_tok_total,
            "schema_version": "1.0-langgraph",
            "note": "Tokens with is_candidate=True require MIPVU judgment; lexicon_domain is a pre-screening signal only.",
        },
        "pairs": pairs,
    }

    # Evaluation scope and batching (limit truncates, batch_size slices)
    limit = state.get("limit") or 0
    evaluated = pairs[:limit] if limit and limit > 0 else pairs
    batch_size = max(1, int(state.get("batch_size") or 8))
    batches = [evaluated[i:i + batch_size] for i in range(0, len(evaluated), batch_size)]

    print(f"[parse_split] {desc} | {len(pairs)} pairs in total (evaluating {len(evaluated)}) | "
          f"zh {zh_tok_total} tokens / en {en_tok_total} tokens | {len(batches)} batch(es)", flush=True)
    return {"session": session, "batches": batches,
            "logs": [f"parse_split: {len(pairs)} pairs, {len(batches)} batches"]}


def enrich(state: GraphState) -> dict:
    """(3) Semantic-domain features: USAS domain frequencies + LL keyness
    (deterministic/domain_lexicon.py). Also writes session.json for auditability."""
    session = state["session"]
    run_dir = Path(state["run_dir"])

    zh_dc, en_dc = Counter(), Counter()
    for p in session["pairs"]:
        for t in p["zh"]["tokens"]:
            if t.get("lexicon_domain"):
                zh_dc[t["lexicon_domain"]] += 1
        for t in p["en"]["tokens"]:
            if t.get("lexicon_domain"):
                en_dc[t["lexicon_domain"]] += 1
    session["keyness_zh"] = dl.keyness_ll(zh_dc, session["meta"]["zh_word_tokens"], lang="zh")
    session["keyness_en"] = dl.keyness_ll(en_dc, session["meta"]["en_word_tokens"], lang="en")
    session["candidates_zh"] = sorted({t["word"] for pr in session["pairs"]
                                       for t in pr["zh"]["tokens"] if t["is_candidate"]})
    session["candidates_en"] = sorted({t["word"].lower() for pr in session["pairs"]
                                       for t in pr["en"]["tokens"] if t["is_candidate"]})

    # Domain sense-lexicon load info (finance_lexicon.json is plug-and-play)
    for info in dl.LEXICON_LOAD_INFO:
        print(f"  [lexicon] {info}", flush=True)

    (run_dir / "session.json").write_text(
        json.dumps(session, ensure_ascii=False, indent=1), encoding="utf-8")

    top_zh = session["keyness_zh"][:3]
    top_en = session["keyness_en"][:3]
    top_zh_str = ", ".join(f"{r['domain']}({r['log_likelihood']})" for r in top_zh)
    top_en_str = ", ".join(f"{r['domain']}({r['log_likelihood']})" for r in top_en)
    print(f"[enrich] key semantic domains (LL) -> zh: {top_zh_str} | en: {top_en_str}", flush=True)
    roles = ["mipvu_annotator"] if state["samples"] == 1 else JUDGE_ROLES
    print(f"  mode: samples={state['samples']} ({'main annotator' if state['samples'] == 1 else 'three judges'}) x "
          f"{len(state['batches'])} batch(es) x {len(roles)} rater(s)", flush=True)
    return {"session": session,
            "logs": [f"enrich: keyness computed, session.json written"]}
