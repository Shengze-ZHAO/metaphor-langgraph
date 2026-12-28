# -*- coding: utf-8 -*-
"""
build_excel.py — metaphor annotation results -> multi-sheet Excel report
Input: session.json (from parse_input.py) + annotations.json (MIPVU annotation output)
Output: an Excel workbook with 6 sheets:
  1 Sentence Annotations   2 Metaphor Type Stats   3 Source-Domain Resonance
  4 Key Domains (Wmatrix)  5 Analysis Parameters   6 Human Review Queue

Standalone usage:
  python build_excel.py session.json annotations.json --output metaphor_analysis.xlsx
"""
import argparse
import json
import os
import sys
from collections import Counter, defaultdict

from . import domain_lexicon as dl

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

# ---------- styles ----------
HEADER_FILL = PatternFill("solid", fgColor="2F5597")
HEADER_FONT = Font(name="Microsoft YaHei", size=10, bold=True, color="FFFFFF")
CELL_FONT = Font(name="Microsoft YaHei", size=9)
TITLE_FONT = Font(name="Microsoft YaHei", size=12, bold=True, color="1F3864")
META_FILL = PatternFill("solid", fgColor="D9E2F3")
META_FONT = Font(name="Microsoft YaHei", size=9, bold=True, color="1F3864")
THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WRAP = Alignment(vertical="center", wrap_text=True)
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)

MRW_FILL = PatternFill("solid", fgColor="FFF2CC")      # metaphor rows: light yellow
WIDLII_FILL = PatternFill("solid", fgColor="FCE4D6")   # uncertain: light orange
SIM_FILL = PatternFill("solid", fgColor="E2EFDA")      # simile: light green

TYPE_LABELS = {
    "MRW, indirect": "Indirect MRW",
    "MRW, direct": "Direct MRW",
    "MRW, implicit": "Implicit MRW",
    "SIM": "Simile",
    "WIDLII": "Uncertain (WIDLII)",
    "non-MRW": "Non-metaphorical",
}


def _style_row(ws, row_idx, n_cols, font=CELL_FONT, fill=None):
    for c in range(1, n_cols + 1):
        cell = ws.cell(row=row_idx, column=c)
        cell.font = font
        cell.border = BORDER
        cell.alignment = WRAP
        if fill:
            cell.fill = fill


def _write_header(ws, headers, widths):
    for c, (h, w) in enumerate(zip(headers, widths), start=1):
        cell = ws.cell(row=1, column=c, value=h)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = CENTER
        cell.border = BORDER
        ws.column_dimensions[get_column_letter(c)].width = w
    ws.freeze_panes = "A2"


# ---------------------------------------------------------------------------
def load_annotations(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict) and "annotations" in data:
        return data["annotations"]
    if isinstance(data, list):
        return data
    raise SystemExit(f"[build_excel] unrecognized annotations.json structure: expected {{'annotations': [...]}} or [...]")


def _make_row(pid, lang, sentence, word, a, t):
    """Build one table row from a single annotation + token info."""
    label = (a.get("mipvu_label") or "").strip()
    if label.lower() in ("", "none", "non-mrw", "non_mrw"):
        return None  # explicitly non-metaphorical -> not listed
    b_dom = (a.get("basic_domain") or (t.get("lexicon_domain") if t else None) or "").strip().upper()
    c_dom = (a.get("context_domain") or b_dom or "").strip().upper()
    dist = dl.cross_domain_distance(b_dom, c_dom)
    emb = a.get("embed_distance")
    return {
        "pair_id": pid,
        "lang": lang,
        "sentence": sentence,
        "word": word,
        "contextual_meaning": a.get("contextual_meaning", ""),
        "basic_meaning": a.get("basic_meaning", ""),
        "basic_domain": b_dom,
        "context_domain": c_dom,
        "distance": dist,
        "signal": dl.distance_signal(dist) if dist > 0 else "-",
        "embed_distance": round(float(emb), 3) if emb is not None else "-",
        "mipvu_label": label,
        "metaphor_type": TYPE_LABELS.get(label, a.get("metaphor_type", label)),
        "conceptual_metaphor": a.get("conceptual_metaphor", ""),
        "source_domain": a.get("source_domain", ""),
        "target_domain": a.get("target_domain", ""),
        "dict_source": a.get("dict_source", ""),
        "confidence": a.get("confidence"),
        "note": a.get("note", ""),
    }


def gather_rows(session, annotations):
    """Merge annotations into the token stream: supports single-word annotations and
    multi-word expressions (MWE, contiguous token match)."""
    ann_map = defaultdict(dict)
    for a in annotations:
        pid = a.get("pair_id")
        lang = (a.get("lang") or "").lower()
        word = (a.get("word") or "").strip()
        if pid is None or lang not in ("zh", "en") or not word:
            print(f"[build_excel] warning: annotation missing pair_id/lang/word, skipped: {a}")
            continue
        ann_map[(pid, lang)][word.lower()] = a

    rows = []
    for p in session["pairs"]:
        pid = p["pair_id"]
        for lang in ("zh", "en"):
            side = p[lang]
            tokens = side["tokens"]
            lower_words = [t["word"].lower() for t in tokens]
            ann_for = ann_map[(pid, lang)]
            claimed = [False] * len(tokens)

            # 1) multi-word expressions: contiguous token match (e.g. "fast lane")
            for wkey, a in ann_for.items():
                if " " not in wkey:
                    continue
                parts = wkey.split()
                n = len(parts)
                for i in range(len(lower_words) - n + 1):
                    if lower_words[i:i + n] == parts:
                        row = _make_row(pid, lang, side["text"], wkey, a, tokens[i])
                        if row:
                            rows.append(row)
                        for j in range(i, i + n):
                            claimed[j] = True
                        break

            # 2) single-word annotations (skip positions claimed by an MWE and not
            #    separately annotated; the same word is listed once per sentence)
            seen_words = set()
            for idx, t in enumerate(tokens):
                wkey = t["word"].lower()
                if wkey in seen_words:
                    continue
                a = ann_for.get(wkey)
                if a is None:
                    continue
                seen_words.add(wkey)
                if claimed[idx] and wkey not in ann_for:
                    continue
                row = _make_row(pid, lang, side["text"], t["word"], a, t)
                if row:
                    rows.append(row)
    return rows


def sheet_annotation(ws, rows):
    headers = ["Pair ID", "Lang", "Sentence", "MRW", "Contextual meaning", "Basic meaning",
               "Basic domain", "Context domain", "Cross-domain distance", "Distance signal",
               "Embedding distance (optional)", "MIPVU label", "Metaphor type",
               "Conceptual metaphor (source -> target)", "Source domain", "Target domain", "Note"]
    widths = [7, 6, 40, 12, 22, 22, 9, 9, 11, 14, 12, 14, 13, 26, 12, 12, 16]
    _write_header(ws, headers, widths)
    for i, r in enumerate(rows, start=2):
        vals = [r["pair_id"], r["lang"], r["sentence"], r["word"],
                r["contextual_meaning"], r["basic_meaning"], r["basic_domain"], r["context_domain"],
                r["distance"], r["signal"], r["embed_distance"], r["mipvu_label"], r["metaphor_type"],
                r["conceptual_metaphor"], r["source_domain"], r["target_domain"], r["note"]]
        for c, v in enumerate(vals, start=1):
            ws.cell(row=i, column=c, value=v)
        fill = None
        lbl = r["mipvu_label"].upper()
        if "WIDLII" in lbl:
            fill = WIDLII_FILL
        elif lbl.startswith("SIM"):
            fill = SIM_FILL
        elif lbl.startswith("MRW"):
            fill = MRW_FILL
        _style_row(ws, i, len(headers), fill=fill)


def sheet_type_stats(ws, rows, zh_tokens, en_tokens):
    headers = ["Metaphor type", "MIPVU label", "zh count", "en count", "Total", "Share of all MRW"]
    widths = [18, 16, 10, 10, 8, 16]
    _write_header(ws, headers, widths)
    cnt = defaultdict(lambda: {"zh": 0, "en": 0})
    for r in rows:
        cnt[r["mipvu_label"]][r["lang"]] += 1
    order = ["MRW, indirect", "MRW, direct", "MRW, implicit", "SIM", "WIDLII"]
    total = sum(cnt[k]["zh"] + cnt[k]["en"] for k in order)
    i = 2
    for k in order:
        z, e = cnt[k]["zh"], cnt[k]["en"]
        share = (z + e) / total if total else 0
        vals = [TYPE_LABELS[k], k, z, e, z + e, f"{share:.1%}"]
        for c, v in enumerate(vals, start=1):
            ws.cell(row=i, column=c, value=v)
        _style_row(ws, i, len(headers))
        i += 1
    # zh-en density
    i += 1
    zh_mrw = sum(cnt[k]["zh"] for k in order)
    en_mrw = sum(cnt[k]["en"] for k in order)
    ws.cell(row=i, column=1, value="Metaphor density (MRW per 1,000 tokens)").font = META_FONT
    ws.cell(row=i, column=3, value=round(zh_mrw * 1000 / max(zh_tokens, 1), 1))
    ws.cell(row=i, column=4, value=round(en_mrw * 1000 / max(en_tokens, 1), 1))
    for c in (1, 3, 4):
        ws.cell(row=i, column=c).font = META_FONT
        ws.cell(row=i, column=c).border = BORDER


def sheet_resonance(ws, rows):
    """
    Source-domain resonance sheet — two measures + mLFR:
    - Resonance (Steen 2007): total MRW supporting the conceptual mapping (lexical breadth)
    - Resonance CB (Charteris-Black 2004): tokens x types
    - mLFR (Metaphorical Lemma-form Ratio): types / tokens. Lower = a few metaphorical words
      repeat at high frequency (conventionalized metaphors); higher = varied word forms (novel metaphors).
    Tokens counted once per word per sentence (repeats within a sentence deduplicated;
    cross-sentence repetitions counted).
    """
    headers = ["Conceptual metaphor", "Source domain", "Target domain", "Resonance (Steen)",
               "zh tokens", "zh types", "zh resonance CB", "zh mLFR",
               "en tokens", "en types", "en resonance CB", "en mLFR",
               "zh supporting words", "en supporting words"]
    widths = [30, 14, 14, 11, 8, 8, 11, 9, 8, 8, 11, 9, 26, 26]
    _write_header(ws, headers, widths)
    res = defaultdict(lambda: {"zh": [], "en": []})
    for r in rows:
        if not r["source_domain"] or r["mipvu_label"].upper().startswith("WIDLII"):
            continue
        key = (r["source_domain"].upper(), r["target_domain"].upper())
        res[key][r["lang"]].append(r["word"])
    order = sorted(res.items(), key=lambda kv: -(len(kv[1]["zh"]) + len(kv[1]["en"])))
    i = 2
    for (src, tgt), d in order:
        zt, zn = len(d["zh"]), len(set(d["zh"]))
        et, en_ = len(d["en"]), len(set(d["en"]))
        vals = [f"{src} -> {tgt}", src, tgt, zt + et,
                zt, zn, zt * zn, round(zn / zt, 3) if zt else 0,
                et, en_, et * en_, round(en_ / et, 3) if et else 0,
                ", ".join(d["zh"]), ", ".join(d["en"])]
        for c, v in enumerate(vals, start=1):
            ws.cell(row=i, column=c, value=v)
        _style_row(ws, i, len(headers), fill=MRW_FILL if (zt + et) >= 3 else None)
        i += 1
    notes = [
        "Measures: Resonance (Steen 2007) = total MRW supporting the mapping; Resonance CB (Charteris-Black 2004) = tokens x types.",
        "mLFR = types / tokens: lower means a few metaphorical words repeat at high frequency (conventionalized); higher means varied forms (novel).",
        "Tokens counted once per word per sentence; mappings supported >= 3 times are highlighted.",
    ]
    for note in notes:
        i += 1
        ws.cell(row=i, column=1, value=note).font = META_FONT


def sheet_keyness(ws, session):
    headers = ["Domain", "Domain name (zh)", "Domain name (en)", "zh observed", "zh expected", "zh LL",
               "en observed", "en expected", "en LL", "Overused"]
    widths = [8, 18, 30, 12, 12, 10, 12, 12, 10, 10]
    _write_header(ws, headers, widths)
    kz = {r["domain"]: r for r in session["keyness_zh"]}
    ke = {r["domain"]: r for r in session["keyness_en"]}
    for i, code in enumerate(sorted(dl.DOMAINS.keys()), start=2):
        z, e = kz.get(code, {}), ke.get(code, {})
        vals = [code, dl.DOMAINS[code]["name_zh"], dl.DOMAINS[code]["name_en"],
                z.get("observed", 0), z.get("expected", 0), z.get("log_likelihood", 0),
                e.get("observed", 0), e.get("expected", 0), e.get("log_likelihood", 0),
                "yes" if (z.get("overused") or e.get("overused")) else ""]
        for c, v in enumerate(vals, start=1):
            ws.cell(row=i, column=c, value=v)
        _style_row(ws, i, len(headers), fill=META_FILL if vals[9] == "yes" else None)


def sheet_params(ws, session, rows, zh_tokens, en_tokens, ann_meta=None, annotations=None):
    mrw = [r for r in rows if r["mipvu_label"].upper().startswith("MRW")]
    all_meta = [r for r in rows if not r["mipvu_label"].upper().startswith("WIDLII")]
    dists = [r["distance"] for r in all_meta if r["distance"] > 0]
    strong = sum(1 for d in dists if d > dl.THRESHOLD_STRONG)
    n_ds = sum(1 for r in mrw if r.get("dict_source"))
    n_emb = sum(1 for r in rows if r.get("embed_distance") not in ("-", None))
    n_review = sum(1 for a in (annotations or []) if a.get("needs_review") or
                   (a.get("confidence") is not None and float(a["confidence"]) < 0.8))
    headers = ["Parameter", "Value", "Note"]
    widths = [30, 18, 52]
    _write_header(ws, headers, widths)
    ref_used = ("corpus reference frequencies" if (dl.REF_FREQ_ZH or dl.REF_FREQ_EN) else "generic approximate distribution")
    if dl.LEXICON_LOAD_INFO:
        load_note = "; ".join(dl.LEXICON_LOAD_INFO)
    else:
        load_note = "(finance_lexicon.json / corpus_ref_freq.json not found)"
    params = [
        ("Input source", session["meta"]["source"], "one of the three supported formats"),
        ("Sentence pairs", session["meta"]["n_pairs"], "aligned zh-en sentence pairs"),
        ("zh word tokens", zh_tokens, "jieba segmentation"),
        ("en word tokens", en_tokens, "regex tokenization"),
        ("Total metaphor-related words (MRW+SIM+WIDLII)", len(rows), "words listed in Sentence Annotations"),
        ("Metaphor density - zh (MRW/1k tokens)", round(sum(1 for r in mrw if r['lang'] == 'zh') * 1000 / max(zh_tokens, 1), 2), "standard MIPVU corpus measure"),
        ("Metaphor density - en (MRW/1k tokens)", round(sum(1 for r in mrw if r['lang'] == 'en') * 1000 / max(en_tokens, 1), 2), "standard MIPVU corpus measure"),
        ("Mean cross-domain distance", round(sum(dists) / len(dists), 3) if dists else 0, "basic vs contextual domain, 0-1; higher = more metaphorical"),
        ("Strong cross-domain share (>0.75)", f"{strong}/{len(dists)} = {strong / len(dists):.1%}" if dists else "-", "Wmatrix-style domain-gap signal"),
        ("Total conceptual mappings", len({(r['source_domain'].upper(), r['target_domain'].upper()) for r in mrw if r['source_domain']}), "unique source->target pairs"),
        ("Highest-resonance mapping", _top_resonance(mrw), "Steen measure: MRW supporting the mapping"),
        ("Most conventionalized mapping (lowest mLFR)", _extreme_mlfr(rows, lowest=True), "few metaphorical words repeat at high frequency"),
        ("Most novel mapping (highest mLFR)", _extreme_mlfr(rows, lowest=False), "varied word forms (mappings with >= 2 tokens only)"),
        ("LL reference baseline", ref_used, load_note),
        ("Dictionary anchoring coverage", f"{n_ds}/{len(mrw)}" if mrw else "-", "share of MRW with dict_source (LDCE/Oxford/WordNet/CCD etc.); 100% recommended"),
        ("Embedding-assisted evidence", f"{n_emb}/{len(rows)} rows" if rows else "-", "embedding distances (optional layer, reported alongside domain distance)"),
        ("Pending human adjudication", n_review, "needs_review or confidence<0.8, see the Human Review Queue sheet"),
    ]
    for i, (k, v, note) in enumerate(params, start=2):
        ws.cell(row=i, column=1, value=k)
        ws.cell(row=i, column=2, value=v)
        ws.cell(row=i, column=3, value=note)
        _style_row(ws, i, 3, fill=META_FILL if i == 2 else None)


def sheet_adjudication(ws, annotations):
    """
    Human Review Queue sheet — the entry point for manual spot-check backfill:
    lists every annotation with needs_review=True (e.g. three-way judge disagreement)
    or confidence < 0.8. After manual adjudication, update mipvu_label/needs_review in
    annotations.json (or use the resume command) and regenerate.
    """
    headers = ["Pair ID", "Lang", "Word", "Adopted label", "Judge 1", "Judge 2", "Judge 3",
               "Agreement", "Confidence", "Reason / suggestion"]
    widths = [8, 6, 16, 16, 16, 16, 16, 8, 8, 40]
    _write_header(ws, headers, widths)
    pending = [a for a in annotations
               if a.get("needs_review") or (a.get("confidence") is not None and float(a["confidence"]) < 0.8)]
    i = 2
    if not pending:
        ws.cell(row=i, column=1, value="(none) all annotations agree and confidence >= 0.8").font = META_FONT
        return 0
    for a in pending:
        jl = a.get("judge_labels") or {}
        vals = [a.get("pair_id"), a.get("lang"), a.get("word"),
                a.get("mipvu_label"), jl.get("judge1", "-"), jl.get("judge2", "-"),
                jl.get("judge3", "-"), a.get("agreement", "-"),
                a.get("confidence", "-"),
                a.get("review_reason") or a.get("note") or "low confidence"]
        for c, v in enumerate(vals, start=1):
            ws.cell(row=i, column=c, value=v)
        _style_row(ws, i, len(headers), fill=WIDLII_FILL)
        i += 1
    return len(pending)


def _top_resonance(mrw):
    cnt = Counter()
    for r in mrw:
        if r["source_domain"]:
            cnt[(r["source_domain"].upper(), r["target_domain"].upper())] += 1
    if not cnt:
        return "-"
    (src, tgt), n = cnt.most_common(1)[0]
    return f"{src} -> {tgt} (resonance={n})"


def _extreme_mlfr(rows, lowest=True):
    """
    Find the extreme-mLFR mapping (only mappings with >= 2 tokens are considered, so a
    single occurrence is never misread as 'novel').
    lowest=True returns the most conventionalized mapping; False the most novel one.
    """
    agg = defaultdict(list)
    for r in rows:
        if not r["source_domain"] or r["mipvu_label"].upper().startswith("WIDLII"):
            continue
        key = (r["source_domain"].upper(), r["target_domain"].upper())
        agg[key].append((r["lang"], r["word"]))
    scored = []
    for key, occ in agg.items():
        if len(occ) < 2:
            continue
        mlfr = len(set(occ)) / len(occ)
        scored.append((key, mlfr, len(occ)))
    if not scored:
        return "-"
    key, mlfr, n = min(scored, key=lambda x: x[1]) if lowest else max(scored, key=lambda x: x[1])
    return f"{key[0]} -> {key[1]} (mLFR={mlfr:.2f}, tokens={n})"


def generate_excel(session, annotations, out_path):
    """Programmatic entry point: called directly by the graph node (same behavior as CLI main).
    Returns the output path."""
    zh_tokens = session["meta"].get("zh_word_tokens", 1)
    en_tokens = session["meta"].get("en_word_tokens", 1)
    rows = gather_rows(session, annotations)

    wb = Workbook()
    ws1 = wb.active
    ws1.title = "Sentence Annotations"
    sheet_annotation(ws1, rows)
    ws2 = wb.create_sheet("Metaphor Type Stats")
    sheet_type_stats(ws2, rows, zh_tokens, en_tokens)
    ws3 = wb.create_sheet("Source-Domain Resonance")
    sheet_resonance(ws3, rows)
    ws4 = wb.create_sheet("Key Domains (Wmatrix)")
    sheet_keyness(ws4, session)
    ws5 = wb.create_sheet("Analysis Parameters")
    sheet_params(ws5, session, rows, zh_tokens, en_tokens, ann_meta={}, annotations=annotations)
    ws6 = wb.create_sheet("Human Review Queue")
    n_pending = sheet_adjudication(ws6, annotations)

    wb.save(str(out_path))
    print(f"[build_excel] workbook written -> {os.path.abspath(str(out_path))}")
    print(f"  annotated-word rows: {len(rows)}; type distribution: {dict(Counter(r['mipvu_label'] for r in rows))}")
    print(f"  pending human adjudication: {n_pending}" + (" (see the Human Review Queue sheet)" if n_pending else ""))
    return str(out_path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("session", help="session.json")
    ap.add_argument("annotations", help="annotations.json")
    ap.add_argument("--output", default=None, help="output Excel path")
    args = ap.parse_args()

    with open(args.session, "r", encoding="utf-8") as f:
        session = json.load(f)
    with open(args.annotations, "r", encoding="utf-8") as f:
        raw = json.load(f)
    if isinstance(raw, dict) and "annotations" in raw:
        annotations = raw["annotations"]
    elif isinstance(raw, list):
        annotations = raw
    else:
        raise SystemExit("[build_excel] unrecognized annotations.json structure: expected {'annotations': [...]} or [...]")

    out = args.output or "metaphor_analysis.xlsx"
    generate_excel(session, annotations, out)
    if dl.LEXICON_LOAD_INFO:
        for info in dl.LEXICON_LOAD_INFO:
            print(f"  [lexicon] {info}")


if __name__ == "__main__":
    main()
