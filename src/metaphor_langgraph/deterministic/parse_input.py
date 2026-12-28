# -*- coding: utf-8 -*-
"""
parse_input.py — input parser for metaphor analysis.
Supports three input formats (auto-detected):
  1) A single TXT: interleaved Chinese/English lines (zh line, then its en translation)
  2) Two TXT files: monolingual zh + monolingual en, aligned by line
  3) One Excel: an aligned table (zh/en columns auto-detected)

Output session.json:
  { "meta": {...}, "pairs": [ {pair_id, zh: {text, tokens, domain_counts},
                                en: {text, tokens, domain_counts}}, ... ],
    "keyness_zh": [...], "keyness_en": [...],
    "candidates_zh": [...], "candidates_en": [...] }

Standalone usage:
  python parse_input.py input.txt [--output session.json] [--lang-order zh-en|en-zh]
  python parse_input.py zh.txt --file2 en.txt [--output session.json]
  python parse_input.py aligned.xlsx [--output session.json]
"""
import argparse
import json
import re
import sys
import os
from collections import Counter

from . import domain_lexicon as dl

CJK_RE = re.compile(r'[\u4e00-\u9fff\u3400-\u4dbf]')
EN_WORD_RE = re.compile(r"[A-Za-z][A-Za-z'\-]*")


def is_mostly_zh(line: str) -> bool:
    cjk = len(CJK_RE.findall(line))
    letters = len(EN_WORD_RE.findall("".join(ch for ch in line if ch.isascii())))
    return cjk > letters


def read_lines(path: str) -> list:
    with open(path, "r", encoding="utf-8-sig") as f:
        return [ln.rstrip("\n").rstrip("\r") for ln in f]


def detect_interleaved(lines: list):
    """Decide whether a single TXT is standard zh/en interleaving. Returns (ok, order),
    order: 'zh-en' or 'en-zh'."""
    pattern = []
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        pattern.append("zh" if is_mostly_zh(s) else "en")
    if len(pattern) < 2:
        return False, None
    # strict alternation check
    strict = all(pattern[i] != pattern[i + 1] for i in range(len(pattern) - 1))
    if strict:
        return True, pattern[0] + "-" + pattern[1]
    # tolerate < 10% detection jitter: find the dominant rhythm
    starts_zh = sum(1 for i, p in enumerate(pattern) if p == ("zh" if i % 2 == 0 else "en"))
    starts_en = sum(1 for i, p in enumerate(pattern) if p == ("en" if i % 2 == 0 else "zh"))
    n = len(pattern)
    if max(starts_zh, starts_en) / n >= 0.9:
        return True, "zh-en" if starts_zh >= starts_en else "en-zh"
    return False, None


def parse_interleaved_txt(path: str, order_hint=None):
    lines = read_lines(path)
    ok, order = detect_interleaved(lines)
    if not ok:
        raise SystemExit(
            "[parse_input] The TXT file is not in standard interleaved zh/en line format.\n"
            "  Check: does each Chinese sentence follow immediately with its English translation?\n"
            "  If you have two monolingual files instead, pass the second one via --file2.")
    if order_hint:
        order = order_hint
    pairs = []
    buf = []
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        buf.append(s)
        if len(buf) == 2:
            zh = buf[0] if order == "zh-en" else buf[1]
            en = buf[1] if order == "zh-en" else buf[0]
            pairs.append({"zh": zh, "en": en})
            buf = []
    if buf:
        print(f"[parse_input] warning: one unpaired trailing line ignored: {buf[0][:40]}...")
    return pairs


def parse_two_txt(zh_path: str, en_path: str):
    zh_lines = [l.strip() for l in read_lines(zh_path) if l.strip()]
    en_lines = [l.strip() for l in read_lines(en_path) if l.strip()]
    if len(zh_lines) != len(en_lines):
        print(f"[parse_input] warning: line counts differ (zh={len(zh_lines)}, en={len(en_lines)}); "
              f"aligned to the shorter side, extra lines ignored.")
    n = min(len(zh_lines), len(en_lines))
    return [{"zh": zh_lines[i], "en": en_lines[i]} for i in range(n)]


def parse_excel(path: str):
    import pandas as pd
    df = pd.read_excel(path, header=0)
    df = df.dropna(how="all").reset_index(drop=True)
    if df.shape[1] < 2:
        raise SystemExit("[parse_input] The Excel sheet needs at least two columns (zh + en).")
    zh_col, en_col = None, None
    for col in df.columns:
        name = str(col).strip().lower()
        if name in ("zh", "cn", "chinese", "中文", "原文", "源文"):
            zh_col = col
        elif name in ("en", "english", "英文", "译文", "目标文"):
            en_col = col
    if zh_col is None or en_col is None:
        # decide by content: sample each column to detect its language
        # (all-empty columns are skipped to avoid being misread as the English column)
        cols = list(df.columns)
        for col in cols:
            sample = " ".join(str(v) for v in df[col].dropna().head(20)).strip()
            if not sample or sample.lower() == "nan":
                continue
            if is_mostly_zh(sample):
                zh_col = zh_col or col
            else:
                en_col = en_col or col
    if zh_col is None or en_col is None:
        zh_col, en_col = df.columns[0], df.columns[1]
        print(f"[parse_input] column names/language not recognized; falling back to "
              f"first column = zh ({zh_col}), second column = en ({en_col})")
    pairs = []
    for _, row in df.iterrows():
        zh = str(row[zh_col]).strip() if zh_col in df.columns else ""
        en = str(row[en_col]).strip() if en_col in df.columns else ""
        if zh in ("nan", "") and en in ("nan", ""):
            continue
        pairs.append({"zh": "" if zh == "nan" else zh, "en": "" if en == "nan" else en})
    return pairs


# ---------------------------------------------------------------------------
# Tokenization and candidate-word pre-screening
# ---------------------------------------------------------------------------
def tokenize_zh(text: str):
    import jieba
    words = [w for w in jieba.cut(text) if w.strip()]
    return words


def tokenize_en(text: str):
    return EN_WORD_RE.findall(text)


def analyze_tokens(words: list, lang: str):
    """Words -> token list (with candidate flags and coarse lexicon domains).
    Returns (tokens, domain_counter)."""
    tokens = []
    domain_counter = Counter()
    stopwords = dl.STOPWORDS_ZH if lang == "zh" else dl.STOPWORDS_EN
    for w in words:
        w_clean = w.strip()
        if not w_clean or all(ch in "，。！？；：、""''（）《》,.!?;:()<>\"'“”‘’—…·" for ch in w_clean):
            continue
        lex_domain = dl.lookup_domain(w_clean, lang)
        if lang == "zh":
            sw = w_clean in stopwords
            if sw:
                cand = False
            elif len(w_clean) >= 2:
                cand = True
            else:
                cand = bool(lex_domain)  # single-character content words stay candidates if lexicon-listed
        else:
            wl = w_clean.lower()
            sw = wl in stopwords or len(wl) < 2
            cand = (not sw) and (len(wl) >= 3 or lex_domain is not None)
        if lex_domain:
            domain_counter[lex_domain] += 1
        tokens.append({
            "word": w_clean,
            "lang": lang,
            "lexicon_domain": lex_domain,
            "is_candidate": bool(cand),
        })
    return tokens, domain_counter


def build_session(pairs: list, source_desc: str) -> dict:
    zh_tok_total = en_tok_total = 0
    zh_dom_total, en_dom_total = Counter(), Counter()
    session = {
        "meta": {
            "source": source_desc,
            "n_pairs": len(pairs),
            "schema_version": "1.0",
            "note": "Tokens with is_candidate=True require MIPVU judgment; lexicon_domain is a pre-screening signal only.",
        },
        "pairs": [],
    }
    for i, p in enumerate(pairs, start=1):
        zh_tokens, zh_dc = analyze_tokens(tokenize_zh(p["zh"]), "zh")
        en_tokens, en_dc = analyze_tokens(tokenize_en(p["en"]), "en")
        zh_tok_total += len(zh_tokens)
        en_tok_total += len(en_tokens)
        zh_dom_total.update(zh_dc)
        en_dom_total.update(en_dc)
        session["pairs"].append({
            "pair_id": i,
            "zh": {"text": p["zh"], "tokens": zh_tokens, "domain_counts": dict(zh_dc)},
            "en": {"text": p["en"], "tokens": en_tokens, "domain_counts": dict(en_dc)},
        })
    session["keyness_zh"] = dl.keyness_ll(zh_dom_total, zh_tok_total, lang="zh")
    session["keyness_en"] = dl.keyness_ll(en_dom_total, en_tok_total, lang="en")
    session["candidates_zh"] = sorted({t["word"] for pr in session["pairs"] for t in pr["zh"]["tokens"] if t["is_candidate"]})
    session["candidates_en"] = sorted({t["word"].lower() for pr in session["pairs"] for t in pr["en"]["tokens"] if t["is_candidate"]})
    session["meta"]["zh_word_tokens"] = zh_tok_total
    session["meta"]["en_word_tokens"] = en_tok_total
    return session


def main():
    ap = argparse.ArgumentParser(description="Input parser for metaphor analysis")
    ap.add_argument("input", help="input file (TXT/XLSX)")
    ap.add_argument("--file2", help="second TXT (monolingual English text, when input is the Chinese side)")
    ap.add_argument("--lang-order", choices=["zh-en", "en-zh"], help="language order hint for interleaved TXT")
    ap.add_argument("--output", default="session.json", help="output session.json path")
    args = ap.parse_args()

    ext = os.path.splitext(args.input)[1].lower()
    if ext in (".xlsx", ".xls"):
        pairs = parse_excel(args.input)
        desc = f"aligned Excel: {args.input}"
    elif args.file2:
        pairs = parse_two_txt(args.input, args.file2)
        desc = f"two TXT files: {args.input} + {args.file2}"
    else:
        pairs = parse_interleaved_txt(args.input, args.lang_order)
        desc = f"interleaved TXT: {args.input}"

    session = build_session(pairs, desc)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(session, f, ensure_ascii=False, indent=1)

    # console summary
    print("=" * 60)
    print(f"[parse complete] {desc}")
    if dl.LEXICON_LOAD_INFO:
        for info in dl.LEXICON_LOAD_INFO:
            print(f"  [lexicon] {info}")
    print(f"  pairs: {session['meta']['n_pairs']}  zh tokens: {session['meta']['zh_word_tokens']}  "
          f"en tokens: {session['meta']['en_word_tokens']}")
    top_zh = session["keyness_zh"][:5]
    top_en = session["keyness_en"][:5]
    print("  zh key semantic domains (LL):", ", ".join(f"{r['domain']}({r['log_likelihood']})" for r in top_zh))
    print("  en key semantic domains (LL):", ", ".join(f"{r['domain']}({r['log_likelihood']})" for r in top_en))
    print(f"  zh candidate words: {len(session['candidates_zh'])}; en candidate words: {len(session['candidates_en'])}")
    print(f"[output] {os.path.abspath(args.output)}")


if __name__ == "__main__":
    main()
