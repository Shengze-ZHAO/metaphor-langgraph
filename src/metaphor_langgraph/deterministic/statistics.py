# -*- coding: utf-8 -*-
"""statistics.py — statistical summary (compute_summary).

Iron rule: every statistic is computed here, by scripts; the report LLM may only quote
these numbers — never compute its own.
"""
from collections import Counter, defaultdict


def compute_summary(session: dict, annotations: list[dict], evaluated_n: int) -> dict:
    """All statistics computed here (script-only); the report LLM may only quote them."""
    zh_tok = session["meta"].get("zh_word_tokens", 1)
    en_tok = session["meta"].get("en_word_tokens", 1)
    mrw = [a for a in annotations if a["mipvu_label"] != "WIDLII"]  # WIDLII is doubtful; excluded from headline density
    zh_mrw = [a for a in mrw if a["lang"] == "zh"]
    en_mrw = [a for a in mrw if a["lang"] == "en"]

    label_zh = Counter(a["mipvu_label"] for a in zh_mrw)
    label_en = Counter(a["mipvu_label"] for a in en_mrw)
    cm_zh = Counter()
    cm_en = Counter()
    src_dom = Counter()
    for a in mrw:
        cm = str(a.get("conceptual_metaphor", "")).strip().upper()
        if not cm:
            continue
        src_dom[str(a.get("source_domain", "")).strip().upper() or "UNKNOWN"] += 1
        (cm_zh if a["lang"] == "zh" else cm_en)[cm] += 1

    # zh-en translation contrast: grouped per sentence pair (zh has a metaphor — how is it handled in en?)
    pair_ann = defaultdict(lambda: {"zh": [], "en": []})
    for a in mrw:
        pair_ann[a["pair_id"]][a["lang"]].append(a)
    both = zh_only = en_only = 0
    contrast_rows = []
    for pid, m in pair_ann.items():
        zh_cm = {a.get("conceptual_metaphor", "") for a in m["zh"]}
        en_cm = {a.get("conceptual_metaphor", "") for a in m["en"]}
        zh_cm.discard("")
        en_cm.discard("")
        if zh_cm and en_cm:
            both += 1
            shared = zh_cm & en_cm
            strategy = "metaphor-to-metaphor (shared mapping)" if shared else "metaphor-to-metaphor (remapped)"
        elif zh_cm:
            zh_only += 1
            strategy = "zh metaphor, none detected in en (possibly omitted / literalized / missed)"
        else:
            en_only += 1
            strategy = "en metaphor, none detected in zh (possibly added explicitly)"
        contrast_rows.append({
            "pair_id": pid,
            "zh_metaphors": sorted({a["word"] for a in m["zh"]}),
            "en_metaphors": sorted({a["word"] for a in m["en"]}),
            "shared_mapping": sorted(zh_cm & en_cm) if zh_cm and en_cm else [],
            "strategy": strategy,
            "notes": [a.get("note", "") for a in (m["zh"] + m["en"]) if a.get("note")],
        })

    notes_n = sum(1 for a in annotations if str(a.get("note", "")).strip())
    low_conf = [a for a in annotations if a.get("confidence", 1) < 0.8]
    return {
        "corpus": session["meta"].get("source", ""),
        "evaluated_pairs": evaluated_n,
        "total_pairs": session["meta"].get("n_pairs", 0),
        "zh_word_tokens": zh_tok,
        "en_word_tokens": en_tok,
        "zh_metaphor_density_per_1000": round(len(zh_mrw) / max(1, zh_tok) * 1000, 2),
        "en_metaphor_density_per_1000": round(len(en_mrw) / max(1, en_tok) * 1000, 2),
        "zh_label_counts": dict(label_zh),
        "en_label_counts": dict(label_en),
        "zh_widlii": sum(1 for a in annotations if a["lang"] == "zh" and a["mipvu_label"] == "WIDLII"),
        "en_widlii": sum(1 for a in annotations if a["lang"] == "en" and a["mipvu_label"] == "WIDLII"),
        "top_conceptual_metaphors_zh": cm_zh.most_common(10),
        "top_conceptual_metaphors_en": cm_en.most_common(10),
        "top_source_domains": src_dom.most_common(10),
        "pair_contrast": {"both_metaphorical": both, "zh_only": zh_only,
                          "en_only": en_only, "rows": contrast_rows},
        "translation_note_count": notes_n,
        "low_confidence_count": len(low_conf),
        "low_confidence_words": sorted({f"{a['lang']}:{a['word']}" for a in low_conf})[:30],
    }
