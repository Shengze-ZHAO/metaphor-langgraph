# Metaphor LangGraph

**English** | [简体中文](README.zh-CN.md)

**MIPVU-compliant metaphor identification for Chinese–English parallel corpora, orchestrated as a LangGraph state machine — deterministic supervisor routing, `Send`-based parallel annotation, checkpointed resumability, and interrupt-driven human review.**

Metaphor LangGraph implements the [MIPVU protocol](https://doi.org/10.1075/z.156) (Metaphor Identification Procedure Vrije Universiteit; Steen et al. 2010) as a four-stage pipeline: deterministic corpus parsing, parallel LLM annotation with a three-judge panel, script-only statistics, and an LLM-written contrastive report. It turns raw bilingual text into word-level MIPVU annotations, inter-judge reliability metrics (Gwet's AC1, Fleiss' κ), a 6-sheet Excel workbook, and a readable analysis of how Chinese metaphors are rendered into English.

> **Design principle: all statistics are computed by deterministic scripts; LLM agents judge semantics only.**

Every number in the final report (metaphor density, label counts, top source domains, resonance values) is produced by the pure functions in `deterministic/` — never by the LLM. The report node is hard-constrained to quote `summary.json` verbatim. This keeps results reproducible and auditable, while the LLM does what machines alone cannot: deciding whether a word is used metaphorically.

## Pipeline at a glance

```mermaid
flowchart TD
    S(("START")) --> LC["1 · load_corpus<br/>read corpus + full MIPVU protocol<br/>(TXT / Excel via METAPHOR_CORPUS_DIR)"]
    LC --> PS["2 · parse_split<br/>tokenize (jieba / regex) · pre-screen candidates<br/>split into batches"]
    PS --> DF["3 · enrich<br/>USAS domain frequencies · sense lexicon<br/>LL keyness → session.json"]
    DF --> DP{"dispatch · deterministic supervisor<br/>pick next wave of pending<br/>(role, batch) tasks"}
    DP ==>|"Send API · batch-parallel fan-out"| AN["4 · annotate<br/>main annotator (single-rater mode)<br/>contract QA · retry ≤ 2"]
    DP ==>|"Send · judges × batches"| J1["judge1 · cognitive linguistics<br/>conceptual mapping"]
    DP ==>|"Send · judges × batches"| J2["judge2 · corpus linguistics<br/>USAS tagging · basicness"]
    DP ==>|"Send · judges × batches"| J3["judge3 · translation studies<br/>zh-en rendering gaps → note"]
    AN -.->|"SqliteSaver checkpointer<br/>resumable"| CK[("annotations_raw.jsonl")]
    J1 -.-> CK
    J2 -.-> CK
    J3 -.-> CK
    AN --> VA{"contract QA · validate<br/>JSON extraction · field repair · label normalization"}
    VA -->|"retry ≤ 2"| AN
    VA -->|"pass"| CO["collect · wave barrier"]
    J1 --> CO
    J2 --> CO
    J3 --> CO
    CO -->|"tasks remain → next wave (rate control)"| DP
    CO -->|"all done"| CG{"samples = 3 ?"}
    CG ==>|"yes · majority vote"| AD["6 · adjudicate<br/>3/3 adopt · 2/3 lower confidence<br/>3-way differ → WIDLII + review<br/>Gwet AC1 / Fleiss κ / Cohen κ"]
    CG -->|"no · aggregate"| AD
    AD --> ST["7 · statistics<br/>summary.json + 6-sheet Excel<br/>numbers only from scripts"]
    ST --> HR{"8 · items pending<br/>human adjudication?"}
    HR -->|"yes · interrupt()"| HV["human_review<br/>decisions.json → resume<br/>summary & Excel recomputed"]
    HR -->|"no"| RP["9 · report<br/>LLM writes analysis report<br/>quoting summary.json only"]
    HV --> RP
    RP --> E(("END"))

    classDef terminal fill:#EDE9FE,stroke:#8B5CF6,stroke-width:2px,color:#1F2937
    classDef parse fill:#CFFAFE,stroke:#0891B2,stroke-width:1px,color:#1F2937
    classDef llm fill:#DBEAFE,stroke:#2563EB,stroke-width:2px,color:#1F2937
    classDef judge fill:#DCFCE7,stroke:#16A34A,stroke-width:1px,color:#1F2937
    classDef stats fill:#CCFBF1,stroke:#0D9488,stroke-width:1px,color:#1F2937
    classDef gate fill:#FEF9C3,stroke:#CA8A04,stroke-width:1px,color:#1F2937
    classDef data fill:#F1F5F9,stroke:#64748B,stroke-width:1px,color:#1F2937
    classDef human fill:#FCE7F3,stroke:#DB2777,stroke-width:1px,color:#1F2937
    class S,E terminal
    class LC,PS,DF parse
    class AN llm
    class J1,J2,J3 judge
    class AD,ST,RP stats
    class DP,VA,CG,HR gate
    class CK,CO data
    class HV human
```

The Mermaid source lives in [`docs/graph.mmd`](docs/graph.mmd) (paste into [mermaid.tools](https://www.mermaid.tools/) or any Mermaid renderer).

| Graph element | Code | What it does |
|---|---|---|
| 1 `load_corpus` | `nodes/corpus_nodes.py` | Loads the full MIPVU protocol text (injected into every annotation prompt) |
| 2 `parse_split` | `nodes/corpus_nodes.py` | Routes three corpus formats, tokenizes (jieba/regex), pre-screens candidates, batches |
| 3 `enrich` | `nodes/corpus_nodes.py` | USAS domain frequencies + log-likelihood keyness (Wmatrix-style); writes `session.json` |
| `dispatch` / `collect` | `graph.py` | **Deterministic supervisor**: wave-based scheduling and rate control — the LLM never decides routing |
| 4 `annotate` / `judge` | `nodes/annotate_nodes.py` | Same engine, different roles; **fanned out in parallel via `Send`**; each worker sees only its own payload |
| contract QA (retry ≤ 2) | `annotate_nodes.py` + `deterministic/contracts.py` | Robust JSON extraction, field repair, label normalization, word-vs-tokenization consistency |
| Checkpointer | `graph.py::make_checkpointer` | SqliteSaver snapshots + `annotations_raw.jsonl` as the append-only source of truth |
| 6 `adjudicate` | `nodes/merge_nodes.py` | Majority vote (3/3 adopt; 2/3 lower confidence; 3-way differ → WIDLII) + Gwet's AC1 / Fleiss' κ |
| 7 `statistics` | `nodes/stats_nodes.py` | `summary.json` + 6-sheet Excel — **numbers only from scripts** |
| 8 `human_review` | `nodes/review_nodes.py` | `interrupt()` pauses the graph → human decisions → automatic recomputation |
| 9 `report` | `nodes/report_nodes.py` | LLM writes the report; allowed to quote `summary.json` only |

## Single annotator vs. three-judge mode

- `--samples 1` (default): one main annotator judges every batch.
- `--samples 3`: three judges with **different theoretical stances** (cognitive linguistics, corpus linguistics, translation studies) judge **independently** — each judge is an isolated `Send` instance that receives only its own payload, so independence is guaranteed by the graph structure, not by good intentions. `deterministic/inter_judge.py` merges verdicts by majority vote (3/3 → adopted; 2/3 → adopted with lower confidence; all differ → demoted to WIDLII + queued for review) and reports inter-judge reliability (Gwet's AC1, Fleiss' κ, pairwise Cohen's κ).

Runs are **resumable**: completed `(batch, role)` pairs recorded in `annotations_raw.jsonl` are skipped on re-run, so an interrupted job can simply be restarted with the same command.

## Web Console (browser UI)

`web/index.html` is a **single-file web console** that reproduces the full CLI pipeline (parse → enrich → annotate → adjudicate → statistics → review → report) in the browser — same prompts, same JSON schemas, same majority-vote and reliability formulas.

```bash
# optional but recommended: zero-dependency companion server
python web/server.py            # serves http://127.0.0.1:8765
```

| Environment | Backend | Key needed | Connection |
|---|---|---|---|
| Company intranet | **Intranet A100** (Qwen4-35B-A3B) / **Intranet Muse** (muse-glimmer-1.5-30b) presets | no | local proxy (`/api/proxy`) |
| Anywhere with internet | **DeepSeek API** preset | your own key | browser direct (CORS-enabled) |
| Campus / dorm | **InternLM · 书生端砚** preset | university token | direct or local proxy |

- The page auto-detects the environment: on the intranet it enables the A100/Muse presets, elsewhere it shows a bilingual banner telling you to pick DeepSeek/InternLM and paste your own key. A missing `/v1` suffix in the base URL is appended automatically.
- UI language: **EN / 中文** toggle in the top bar (preference remembered). The left config panel can be collapsed ("Hide config"), any results tab can be opened full-screen ("⛶ Full view"), the pipeline stepper is clickable (per-stage input/output detail), and the **Metrics** tab shows per-call latency & token usage for every LLM node.
- With `web/server.py` running you additionally get **exact jieba tokenization + LL keyness** (`/api/parse`) so browser numbers match the CLI; without it the console falls back to a browser-only approximation and says so.
- API keys stay in this browser's localStorage (opt-in) and are never sent anywhere except the endpoint you configure.
- Exports: `annotations.json`, `annotations_raw.jsonl`, `summary.json`, a **6-sheet Excel workbook** (same layout as the CLI), `annotations.csv`, `report.md`, and a full run JSON — all generated client-side, no network needed.
- `web/selftest.cjs` is a Node headless test that loads the page script with a DOM shim and exercises adjudication, statistics and Excel generation end-to-end.

**LAN sharing & custom hostname**: share the console with colleagues like af-mqm (`http://192.168.0.67:18183`) does —

```bash
python web/server.py --host 0.0.0.0        # prints http://<this-machine-ip>:8765/
```

For a memorable address like `http://metaphor.zsz.edu.cn`, either ① ask IT to add an internal DNS record `metaphor.zsz.edu.cn → your machine's IP`, or ② have each colleague add `<your-ip>  metaphor.zsz.edu.cn` to their hosts file (no DNS needed). The console is then reachable at that hostname.

## Installation

Requires Python ≥ 3.10. Using [uv](https://docs.astral.sh/uv/) (recommended):

```bash
git clone https://github.com/Shengze-ZHAO/metaphor-langgraph.git
cd metaphor-langgraph
uv sync
```

Or with pip:

```bash
pip install -e .
```

Verify:

```bash
uv run metaphor-lg --help
uv run python -m unittest discover -s tests -v   # deterministic-layer tests, no API key needed
```

## Configuration

```bash
cp .env.example .env    # then edit .env
```

| Variable | Purpose |
|---|---|
| `LLM_MODEL` / `LLM_BASE_URL` / `LLM_API_KEY` | **Option A**: OpenAI-compatible endpoint (vLLM, Ollama, OpenRouter, Qwen DashScope-compat…). Setting `LLM_MODEL` activates it; `base_url` must include `/v1` |
| `LLM_DISABLE_THINKING` | Set `true` for reasoning models on vLLM (Qwen3/Qwen4…): emits the JSON content directly instead of chain-of-thought |
| `LLM_STREAMING` | Set `true` to stream via SSE — avoids NAT/proxy idle disconnects during long generations |
| `DEEPSEEK_API_KEY` | **Option B**: DeepSeek native fallback when `LLM_MODEL` is empty |
| `LLM_TEMPERATURE` | Sampling temperature (≤ 0.2 recommended for annotation; default `0.2`) |
| `METAPHOR_CORPUS_DIR` | Folder holding corpus files for `--year` mode (default `./corpus/`) |
| `LANGSMITH_TRACING` / `LANGSMITH_API_KEY` | Optional: report every node and LLM call to LangSmith |

Any OpenAI-compatible endpoint works — local vLLM, Ollama, or a hosted API. Only the annotation prompts and their model must be reachable; nothing else leaves your machine (unless you opt into LangSmith).

## Corpus preparation

Three formats are supported (auto-detected):

1. **Interleaved TXT** (default): each Chinese sentence followed by its English translation, one per line, alternating. Name the file so it contains the year, e.g. `corpus_2025.txt`, and put it in the corpus directory. See [`examples/sample_corpus_2024.txt`](examples/sample_corpus_2024.txt) for a minimal example.
2. **Aligned Excel**: at least two columns (zh/en headers recognized automatically, or detected by content). Pass with `--input`.
3. **Two monolingual TXTs**: line-aligned zh + en. Pass with `--input zh.txt --file2 en.txt`.

Place files in `./corpus/` (created at runtime) or point `METAPHOR_CORPUS_DIR` at an existing folder. The `corpus/` and `output/` directories are git-ignored — your data never enters the repo.

## Usage

```bash
# Quick tour: first 20 pairs of the 2025 corpus, single annotator
uv run metaphor-lg run --year 2025 --limit 20

# Publication-grade: full text + three-judge panel + reliability report
uv run metaphor-lg run --year 2025 --limit 0 --samples 3

# Try the bundled example corpus
uv run metaphor-lg run --input examples/sample_corpus_2024.txt --limit 8

# Aligned Excel input
uv run metaphor-lg run --input pairs.xlsx --limit 30

# Skip the human-review interrupt (pending items only go to Excel; the graph never pauses)
uv run metaphor-lg run --year 2025 --samples 3 --no-review
```

| Flag | Default | Meaning |
|---|---|---|
| `--year` / `--input` | one required | Corpus locator |
| `--limit` | 20 | Max sentence pairs to evaluate (`0` = full text) |
| `--batch-size` | 8 | Sentence pairs per annotation batch |
| `--samples` | 1 | `1` = main annotator; `3` = three-judge panel (+ reliability) |
| `--wave` | 4 | Concurrent annotation tasks per wave (lower it on rate-limit errors) |
| `--no-review` | off | Skip the human-review interrupt |
| `--output` | auto | Custom output directory |

## Output files

Everything lands in `output/<corpus>_langgraph_<timestamp>/`:

| File | Content |
|---|---|
| `session.json` | Parsed corpus: pairs, tokens, candidates, key semantic domains |
| `annotations_raw.jsonl` | Append-only raw worker output (drives resume & audit) |
| `judge1/2/3.json`, `annotations_merged.json`, `adjudication_report.txt` | Three-judge mode: per-judge verdicts, merged labels, reliability |
| `annotations.json` | Final word-level MIPVU annotations |
| `summary.json` | All statistics (densities per 1,000 tokens, label counts, top conceptual metaphors & source domains, zh–en contrast rows) — the report's only number source |
| `Metaphor_Analysis_<corpus>.xlsx` | 6-sheet workbook: sentence annotations, type stats, source-domain resonance (two measures + mLFR), key domains (Wmatrix-style LL), analysis parameters, human-review queue |
| `metaphor_analysis_report.md` | Contrastive analysis report written by the LLM |
| `checkpoints.sqlite` | LangGraph state snapshot (used by `resume`) |

## Resumable runs

Each batch is flushed to `annotations_raw.jsonl` the moment it completes. If anything crashes, **re-run the same command** — completed `(batch, role)` pairs are skipped automatically and only the gaps are re-annotated.

To re-annotate one batch: delete its line from the jsonl (each line is one JSON record; find it by `batch_idx` + `role`) and re-run.

## Human review (interrupt / resume)

In default and `--samples 3` modes, any item with `needs_review=True` (judges disagree) or `confidence < 0.8` makes node 8 **pause the whole graph** via `interrupt()` and print review instructions. Two ways to proceed:

**Option A — apply decisions.** Create `decisions.json`:

```json
{
  "decisions": [
    {"pair_id": 4, "lang": "zh", "word": "收官", "mipvu_label": "MRW, indirect", "note": "confirmed by hand"},
    {"pair_id": 7, "lang": "en", "word": "pressure", "mipvu_label": "WIDLII"}
  ]
}
```

```bash
uv run metaphor-lg resume --run-dir "output/corpus_2025_langgraph_20260101_101500" --decisions decisions.json
```

Summary and Excel are recomputed automatically after backfill — numbers still come only from scripts.

**Option B — skip.** Pending items stay as-is:

```bash
uv run metaphor-lg resume --run-dir "output/..." --skip
```

Inspect the queue anytime: `uv run metaphor-lg show --run-dir "output/..."` (also in the Excel *Human Review Queue* sheet).

## LangSmith tracing (optional)

1. Create an account at [smith.langchain.com](https://smith.langchain.com/) and generate an API key (Settings → API Keys → Personal Access Token).
2. In `.env` set `LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY=...` and optionally `LANGSMITH_PROJECT` (default `metaphor-langgraph`).
3. Re-run; every node transition and LLM call (full system/user messages, token usage, latency) appears in the LangSmith console. Each run's `thread_id` equals its output directory name.

> **Endpoint note:** the API host depends on your deployment region. If your app UI is at `aws.smith.langchain.com`, set `LANGSMITH_ENDPOINT=https://aws.api.smith.langchain.com` — the default GCP endpoint rejects AWS-hosted tenants with 403.

## Why are the prompts in Chinese?

The annotation payloads in `prompts.py` (role profiles, task instructions, injection guard) and the MIPVU protocol reference in `references/mipvu_protocol.md` are intentionally written in Chinese: the pipeline targets **Chinese–English contrastive annotation**, and keeping the payloads verbatim preserves reproducibility of published results. Everything machine-facing is English: MIPVU labels, USAS domain codes, JSON schema field names, all statistics, logs, and reports structure. Prompts live in one file — translating them to your use case is a contained edit.

## Project structure

```
metaphor-langgraph/
├── src/metaphor_langgraph/
│   ├── graph.py           # StateGraph assembly: supervisor routing + Send fan-out + checkpointer
│   ├── state.py           # GraphState / AnnotateInput (reducers for parallel writes)
│   ├── cli.py             # run / resume / show commands
│   ├── config.py          # paths, .env loading, constants
│   ├── llm.py             # LLM factory (OpenAI-compatible endpoint or DeepSeek)
│   ├── prompts.py         # role profiles + node instructions + schemas -> [system, user] messages
│   ├── io_utils.py        # JSONL read/append + run directories
│   ├── nodes/             # one function per graph node (corpus, annotate, merge, stats, review, report)
│   └── deterministic/     # every number is computed here — pure functions only
│       ├── parse_input.py     # corpus parsing & tokenization
│       ├── domain_lexicon.py  # USAS-style semantic-domain engine (LL keyness, cross-domain distance)
│       ├── contracts.py       # output QA: JSON extraction, field repair, label validation
│       ├── inter_judge.py     # majority-vote merge + reliability (AC1 / Fleiss / Cohen)
│       ├── statistics.py      # compute_summary: all report statistics
│       └── build_excel.py     # 6-sheet Excel workbook generator
├── references/
│   ├── mipvu_protocol.md      # the annotation protocol injected into every task
│   ├── finance_lexicon.json   # financial sense lexicon (domain anchoring)
│   └── corpus_ref_freq.json   # reference domain frequencies (aggregate counts only, no text)
├── tests/                     # deterministic-layer tests (no API key needed)
├── examples/sample_corpus_2024.txt
├── docs/graph.mmd             # Mermaid pipeline diagram
└── output/                    # created at runtime, git-ignored
```

## Design notes (for maintainers)

1. **Supervisor routing in code**: `dispatch`/`collect` are plain functions — the path is fully deterministic and reproducible. LLM-decided routing (agent handoff) was rejected deliberately: it breaks reproducibility.
2. **Judge independence by construction**: each judge is a separate `Send` instance whose payload contains only the protocol + its batch. No shared state, no cross-visibility.
3. **The numbers iron rule, twice over**: ① every statistic is computed by pure functions in `deterministic/`; ② the report node's system message hard-constrains it to quote `summary_json`. Post-review recomputation means stale numbers can never survive.
4. **Double-layer resumability**: human-readable JSONL (delete a line to re-annotate) + checkpointer snapshots (powering `interrupt`/`resume`).
5. **Structured messages**: `prompts.py::build_messages` builds system (role + injection guard + task + protocol + schema) and user (`{"node_id", "input"}`) for every node. Switching models = editing `.env`; changing rules = editing `references/mipvu_protocol.md`; changing node behavior = editing `NODE_INSTRUCTIONS`.

## FAQ

| Symptom | Fix |
|---|---|
| `429 / rate limit` | Lower `--wave` (default 4) or `--batch-size` |
| `output not parseable as JSON` | Auto-retried ≤ 2; if the batch still fails it records n=0 — delete the jsonl line and re-run |
| κ low but AC1 high | Category skew (indirect MRW often > 80%) triggers the prevalence paradox; read AC1 and percent agreement as primary — standard MIPVU practice |
| `resume` says no checkpoint | The run never reached node 8; `--run-dir` must contain `checkpoints.sqlite` |
| Reasoning model returns `content: null` | Set `LLM_DISABLE_THINKING=true` (Qwen3/Qwen4 on vLLM) |
| Long requests drop on intranet/proxy | Set `LLM_STREAMING=true` |
| LangSmith uploads 403 | Your tenant is region-hosted; see the endpoint note above |

## Citation

If you use Metaphor LangGraph in academic work, please cite:

```bibtex
@software{metaphor_langgraph_2026,
  title  = {Metaphor LangGraph: MIPVU-Compliant Metaphor Identification
            as a Resumable LangGraph State Machine},
  author = {Shengze Zhao},
  year   = {2026},
  url    = {https://github.com/Shengze-ZHAO/metaphor-langgraph}
}
```

The annotation protocol implemented here is:

> Steen, G. J., Dorst, A. G., Herrmann, J. B., Kaal, A. A., Krennmayr, T. J., & Pasma, T. (2010). *A Method for Linguistic Metaphor Identification: From MIP to MIPVU.* John Benjamins.

Semantic-domain pre-screening and keyness follow the Wmatrix/USAS approach:

> Rayson, P. (2008). *From key words to key semantic domains.* PhD thesis, Lancaster University.

## License

[MIT](LICENSE) — the MIPVU protocol reference text in `references/` follows its original academic terms; corpus texts you process remain subject to their own rights.

## Acknowledgments

Built on [LangGraph](https://github.com/langchain-ai/langgraph), [jieba](https://github.com/fxsjy/jieba), and the MIPVU methodology developed at Vrije Universiteit Amsterdam.
