# -*- coding: utf-8 -*-
"""deterministic — the deterministic script layer.

Iron rule: every statistic is computed by the pure functions in this package; LLM nodes
only perform semantic judgment and drafting, and may only quote the output of
statistics.compute_summary — never compute numbers themselves.
"""
