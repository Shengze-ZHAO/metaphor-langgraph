# -*- coding: utf-8 -*-
"""config.py — global configuration: path constants, .env loading, pipeline constants.

.env variables:
  LLM_MODEL / LLM_BASE_URL / LLM_API_KEY / LLM_TEMPERATURE   (OpenAI-compatible endpoint)
  LLM_DISABLE_THINKING / LLM_STREAMING                        (vLLM reasoning-model & network robustness switches)
  DEEPSEEK_API_KEY / DEEPSEEK_BASE_URL / DEEPSEEK_MODEL      (DeepSeek native fallback)
  METAPHOR_CORPUS_DIR                                        (corpus directory)
"""
import os
from pathlib import Path

from dotenv import load_dotenv

# Package repository root (the folder containing src/, references/, corpus/, ...)
REPO_ROOT = Path(__file__).resolve().parents[2]

# Prefer metaphor-langgraph/.env when present
load_dotenv(REPO_ROOT / ".env")

REFERENCES_DIR = REPO_ROOT / "references"
OUTPUT_ROOT = REPO_ROOT / "output"

# Corpus directory: METAPHOR_CORPUS_DIR overrides; default is ./corpus (put TXT/Excel files here)
DEFAULT_CORPUS_DIR = Path(os.getenv("METAPHOR_CORPUS_DIR", "") or REPO_ROOT / "corpus")

JUDGE_ROLES = ["judge1", "judge2", "judge3"]
MAX_ATTEMPTS = 3           # max attempts per batch (first try + retries <= 2; the "retry" edge in the diagram)
LOW_CONF_THRESHOLD = 0.8   # annotations below this confidence enter the human-review queue
DEFAULT_WAVE = 4           # annotation tasks dispatched concurrently per wave (rate control)


def corpus_path_for(year: int | None, input_path: str) -> Path:
    """Locate the corpus file via --year or --input.

    --year N looks for any *.txt whose filename contains N inside the corpus
    directory (e.g. corpus_2025.txt or 2025_press_zh_en.txt).
    """
    if input_path:
        p = Path(input_path)
    elif year:
        matches = sorted(DEFAULT_CORPUS_DIR.glob(f"*{year}*.txt"))
        if not matches:
            raise SystemExit(
                f"No corpus file matching year {year} found in {DEFAULT_CORPUS_DIR}.\n"
                f"  Place a bilingual TXT file whose filename contains the year\n"
                f"  (e.g. corpus_{year}.txt) into that directory, or set METAPHOR_CORPUS_DIR\n"
                f"  in .env to point at your corpus folder.")
        p = matches[0]
    else:
        raise SystemExit("Either --input or --year must be provided.")
    if not p.exists():
        raise SystemExit(f"Corpus file not found: {p}")
    return p
