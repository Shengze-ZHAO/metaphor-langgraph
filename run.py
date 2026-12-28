# -*- coding: utf-8 -*-
"""run.py — quick CLI entry: `python run.py ...` (equivalent to the installed `metaphor-lg ...`)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from metaphor_langgraph.cli import main

if __name__ == "__main__":
    main()
