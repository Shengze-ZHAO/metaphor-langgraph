# -*- coding: utf-8 -*-
"""metaphor-langgraph — MIPVU metaphor identification pipeline built on LangGraph.

Four stages:
  1. Corpus parsing    — deterministic/parse_input.py + domain_lexicon.py (pure functions)
  2. MIPVU annotation  — LangGraph Send-parallel fan-out with contract-QA retries;
                         --samples 3 switches on the three-judge panel
  3. Statistics        — deterministic/statistics.py + build_excel.py (all numbers from scripts)
  4. Report writing    — the LLM may only quote summary.json; computing numbers is forbidden
"""

__version__ = "0.1.0"
