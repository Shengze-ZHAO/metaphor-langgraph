# -*- coding: utf-8 -*-
"""contracts.py — annotation contracts: load the MIPVU protocol + validate/normalize
output against the schema.

Division of labor: semantic judgment is performed by the LLM according to the protocol;
this module only does deterministic validation (required fields, label enum, valid domain
codes, word-vs-tokenization consistency) and never rewrites judgment conclusions.
"""
import json
import os
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
PROTOCOL_PATH = REPO_ROOT / "references" / "mipvu_protocol.md"

VALID_LABELS = {"MRW, indirect", "MRW, direct", "MRW, implicit", "SIM", "WIDLII"}
# USAS 21 major-class one-letter codes (the keys of DOMAINS in domain_lexicon.py)
VALID_DOMAINS = set("ABCEFGHIKLMNOPQSTUVWXYZ")

REQUIRED_FIELDS = [
    "pair_id", "lang", "word", "contextual_meaning", "basic_meaning",
    "basic_domain", "context_domain", "mipvu_label",
    "conceptual_metaphor", "source_domain", "target_domain",
    "dict_source", "confidence", "note",
]


def load_protocol() -> str:
    """Read the full MIPVU protocol text — injected into prompts as the judgment basis."""
    return PROTOCOL_PATH.read_text(encoding="utf-8")


def extract_json_object(text: str):
    """Robustly extract a JSON object from model output (tolerates ```json fences and
    surrounding chatter)."""
    if text is None:
        return None
    # strip markdown fences
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1)
    # find the outermost { ... }
    start = text.find("{")
    if start < 0:
        return None
    depth = 0
    for i in range(start, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[start:i + 1])
                except json.JSONDecodeError:
                    return None
    return None


def _word_in_tokens(word: str, tokens: list, lang: str) -> bool:
    """Is the annotated word consistent with this sentence's tokenization?
    (English case-insensitive; supports contiguous multi-word-expression matching.)"""
    words = [t["word"] for t in tokens]
    if lang == "en":
        words_l = [w.lower() for w in words]
        w = word.lower()
    else:
        words_l = words
        w = word
    if w in words_l:
        return True
    if " " in w:  # multi-word expression: contiguous token match
        parts = w.split()
        n = len(parts)
        for i in range(len(words_l) - n + 1):
            if words_l[i:i + n] == parts:
                return True
    return False


def normalize_annotation(a: dict, pair_tokens: dict) -> dict:
    """Validate and normalize one annotation. Returns the dict with validation flags;
    schema violations are repaired where possible."""
    issues = []
    # required fields
    for f in REQUIRED_FIELDS:
        if f not in a:
            a[f] = "" if f not in ("confidence",) else 0.5
            issues.append(f"missing:{f}")
    # types and values
    try:
        a["pair_id"] = int(a["pair_id"])
    except (TypeError, ValueError):
        issues.append("bad:pair_id")
    lang = str(a.get("lang", "")).lower()
    if lang not in ("zh", "en"):
        issues.append("bad:lang")
    a["lang"] = lang
    a["word"] = str(a.get("word", "")).strip()
    if lang == "en":
        a["word"] = a["word"].lower()
    label = str(a.get("mipvu_label", "")).strip()
    if label not in VALID_LABELS:
        # repair common variants
        low = label.lower()
        fixed = None
        if "indirect" in low:
            fixed = "MRW, indirect"
        elif "direct" in low:
            fixed = "MRW, direct"
        elif "implicit" in low:
            fixed = "MRW, implicit"
        elif low == "sim" or "simile" in low:
            fixed = "SIM"
        elif "widlii" in low or "doubt" in low:
            fixed = "WIDLII"
        if fixed:
            label = fixed
            issues.append(f"fixed:label")
        else:
            issues.append("bad:mipvu_label")
            label = "WIDLII"  # prefer marking as doubtful over dropping
    a["mipvu_label"] = label
    for dom_field in ("basic_domain", "context_domain"):
        d = str(a.get(dom_field, "")).strip().upper()
        if len(d) >= 1 and d[0] in VALID_DOMAINS:
            a[dom_field] = d[0]
        else:
            a[dom_field] = a.get(dom_field, "")
            issues.append(f"bad:{dom_field}")
    try:
        conf = float(a.get("confidence", 0.5))
    except (TypeError, ValueError):
        conf = 0.5
        issues.append("bad:confidence")
    a["confidence"] = max(0.0, min(1.0, conf))
    # conceptual metaphor: required for MRW labels (may be empty for WIDLII)
    if label in ("MRW, indirect", "MRW, direct", "MRW, implicit", "SIM"):
        if not str(a.get("conceptual_metaphor", "")).strip():
            issues.append("missing:conceptual_metaphor")
    # word-vs-tokenization consistency
    tokens = pair_tokens.get(lang, [])
    a["word_verified"] = (not tokens) or _word_in_tokens(a["word"], tokens, lang)
    if not a["word_verified"]:
        issues.append("word_not_in_tokens")
    a["issues"] = list(dict.fromkeys(issues))  # dedupe, keep order
    return a


def validate_batch(raw_obj, batch_pairs: dict) -> list:
    """Validate and normalize one batch of output. batch_pairs: {pair_id: {"zh": tokens, "en": tokens}}"""
    if not isinstance(raw_obj, dict):
        return []
    anns = raw_obj.get("annotations", [])
    if not isinstance(anns, list):
        return []
    out = []
    for a in anns:
        if not isinstance(a, dict):
            continue
        try:
            pid = int(a.get("pair_id"))
        except (TypeError, ValueError):
            continue
        if pid not in batch_pairs:
            continue
        out.append(normalize_annotation(a, batch_pairs[pid]))
    return out
