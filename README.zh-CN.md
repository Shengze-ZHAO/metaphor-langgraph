# Metaphor LangGraph

**简体中文** | [English](README.md)

**符合 MIPVU 协议的隐喻识别工具，面向中英平行语料，以 LangGraph 状态机编排——确定性 Supervisor 路由、基于 `Send` 的并行标注、检查点断点续跑、中断式人工复核。**

Metaphor LangGraph 将 [MIPVU 协议](https://doi.org/10.1075/z.156)（Metaphor Identification Procedure Vrije Universiteit；Steen et al. 2010）实现为一条四阶段流水线：确定性语料解析 → LLM 并行标注（三裁判评审）→ 纯脚本统计 → LLM 撰写对比分析报告。它把原始双语语料变成词级 MIPVU 标注、裁判间信度指标（Gwet's AC1、Fleiss' κ）、一份 6 个工作表的 Excel 工作簿，以及一份分析“汉语隐喻如何被译入英语”的可读报告。

> **设计原则：所有数字只出自确定性脚本；LLM 智能体只负责语义判断。**

最终报告里的每一个数字（隐喻密度、标签计数、TOP 源域、共振值）都由 `deterministic/` 目录下的纯函数计算——绝不来自 LLM。报告节点被硬约束为逐字引用 `summary.json`。这保证了结果可复现、可审计，同时让 LLM 去做机器无法单独完成的事：判断一个词在语境中是否为隐喻用法。

## 流水线总览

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

Mermaid 源文件位于 [`docs/graph.mmd`](docs/graph.mmd)（可粘贴到 [mermaid.tools](https://www.mermaid.tools/) 或任意 Mermaid 渲染器）。节点名与代码中的函数一一对应，故图中保留英文。

| 图中元素 | 代码 | 作用 |
|---|---|---|
| 1 `load_corpus` | `nodes/corpus_nodes.py` | 加载完整 MIPVU 协议文本（注入每一次标注提示词） |
| 2 `parse_split` | `nodes/corpus_nodes.py` | 识别三种语料格式、分词（jieba/正则）、预筛候选词、切分批次 |
| 3 `enrich` | `nodes/corpus_nodes.py` | USAS 语义域频次 + 对数似然率（LL）关键性（Wmatrix 风格）；写出 `session.json` |
| `dispatch` / `collect` | `graph.py` | **确定性 Supervisor**：波次调度与并发限流——路由永远由代码决定，不由 LLM 决定 |
| 4 `annotate` / `judge` | `nodes/annotate_nodes.py` | 同一引擎不同角色；**经 `Send` 并行扇出**；每个 worker 只能看到自己的载荷 |
| 输出契约质检（重试 ≤ 2） | `annotate_nodes.py` + `deterministic/contracts.py` | 健壮 JSON 提取、字段修复、标签归一化、词-分词一致性校验 |
| Checkpointer | `graph.py::make_checkpointer` | SqliteSaver 状态快照 + 作为追加式“唯一事实来源”的 `annotations_raw.jsonl` |
| 6 `adjudicate` | `nodes/merge_nodes.py` | 多数票仲裁（3/3 采纳；2/3 采纳但降低置信度；三方各异 → WIDLII）+ Gwet's AC1 / Fleiss' κ |
| 7 `statistics` | `nodes/stats_nodes.py` | `summary.json` + 6 表 Excel——**数字只出自脚本** |
| 8 `human_review` | `nodes/review_nodes.py` | `interrupt()` 暂停整图 → 人工裁决 → 自动重算 |
| 9 `report` | `nodes/report_nodes.py` | LLM 撰写报告；只允许引用 `summary.json` |

## 单标注员模式 vs 三裁判模式

- `--samples 1`（默认）：一名主标注员判定所有批次。
- `--samples 3`：三名持**不同理论立场**的裁判（认知语言学、语料库语言学、翻译研究）**独立**判定——每位裁判都是隔离的 `Send` 实例，只接收自己的载荷，独立性由图结构保证而非靠自觉。`deterministic/inter_judge.py` 按多数票合并裁定（3/3 → 采纳；2/3 → 采纳但降低置信度；三方各异 → 降级为 WIDLII 并转入复核队列），并输出裁判间信度（Gwet's AC1、Fleiss' κ、两两 Cohen's κ）。

运行**可断点续跑**：`annotations_raw.jsonl` 中已完成的 `(batch, role)` 组合在重跑时自动跳过，中断的任务直接用同一条命令重新启动即可。

## 网页控制台（浏览器版）

`web/index.html` 是一个**单文件网页控制台**，在浏览器里复现完整的 CLI 流水线（parse → enrich → annotate → adjudicate → statistics → review → report）——提示词、JSON Schema、多数票合并与信度公式与 CLI 完全一致。

```bash
# 可选但推荐：零依赖伴生服务器
python web/server.py            # 启动 http://127.0.0.1:8765
```

| 使用环境 | 后端 | 需要密钥 | 连接方式 |
|---|---|---|---|
| 公司内网 | **Intranet A100**（Qwen4-35B-A3B）/ **Intranet Muse**（muse-glimmer-1.5-30b）预设 | 不需要 | 本地代理（`/api/proxy`） |
| 任意联网环境 | **DeepSeek API** 预设 | 自己的密钥 | 浏览器直连（支持 CORS） |
| 学校 / 宿舍 | **InternLM · 书生端砚** 预设 | 校园令牌 | 直连或本地代理 |

- 页面会**自动检测环境**：在内网自动启用 A100 / Muse 预设；在校外显示双语提示横幅，引导选择 DeepSeek / InternLM 并粘贴自己的密钥。base URL 缺少 `/v1` 后缀时自动补全。
- **界面中英文一键切换**（顶栏按钮，偏好自动记住）；左侧配置面板可折叠（"收起配置"）；任意结果标签页可全屏查看（"⛶ 全屏查看"）；流程节点（stepper）可点击查看各阶段输入/输出详情；**调用看板**（Metrics）展示每个 LLM 节点的延迟与 Token 消耗。

**内网共享与自定义域名**：像 af-mqm（`http://192.168.0.67:18183`）一样分享给同事——

```bash
python web/server.py --host 0.0.0.0        # 启动时打印 http://<本机IP>:8765/
```

想要 `http://metaphor.zsz.edu.cn` 这类好记的地址，需要二选一：① 请公司/学校 IT 在内网 DNS 加一条 `metaphor.zsz.edu.cn → 你的机器IP` 记录；② 让每位同事在 hosts 文件里加一行 `<你的IP>  metaphor.zsz.edu.cn`（无需 DNS）。之后同事浏览器直接访问该域名即可。
- `web/server.py` 运行时可额外获得**精确 jieba 分词 + LL 关键域**（`/api/parse`），浏览器数字与 CLI 完全一致；不启动时控制台回退到浏览器近似分词并明确标注。
- API 密钥只存在本浏览器 localStorage（需你勾选同意），除你配置的端点外不发送到任何地方。
- 导出：`annotations.json`、`annotations_raw.jsonl`、`summary.json`、**六表 Excel 工作簿**（与 CLI 版式一致）、`annotations.csv`、`report.md` 以及完整运行 JSON——全部在浏览器本地生成，无需联网。
- `web/selftest.cjs` 是 Node 无头测试：用 DOM shim 加载页面脚本，端到端跑通仲裁、统计与 Excel 生成。

## 安装

需要 Python ≥ 3.10。使用 [uv](https://docs.astral.sh/uv/)（推荐）：

```bash
git clone https://github.com/Shengze-ZHAO/metaphor-langgraph.git
cd metaphor-langgraph
uv sync
```

或使用 pip：

```bash
pip install -e .
```

验证安装：

```bash
uv run metaphor-lg --help
uv run python -m unittest discover -s tests -v   # 确定性层测试，无需 API key
```

## 配置

```bash
cp .env.example .env    # 然后编辑 .env
```

| 变量 | 用途 |
|---|---|
| `LLM_MODEL` / `LLM_BASE_URL` / `LLM_API_KEY` | **方案 A**：OpenAI 兼容端点（vLLM、Ollama、OpenRouter、Qwen DashScope 兼容模式……）。设置 `LLM_MODEL` 即启用；`base_url` 必须含 `/v1` |
| `LLM_DISABLE_THINKING` | vLLM 部署推理型模型（Qwen3/Qwen4…）时设为 `true`：直接输出 JSON 内容，跳过思维链 |
| `LLM_STREAMING` | 设为 `true` 走 SSE 流式——避免长生成期间被 NAT/代理空闲切断 |
| `DEEPSEEK_API_KEY` | **方案 B**：`LLM_MODEL` 为空时的 DeepSeek 官方兜底 |
| `LLM_TEMPERATURE` | 采样温度（标注任务建议 ≤ 0.2；默认 `0.2`） |
| `METAPHOR_CORPUS_DIR` | `--year` 模式的语料目录（默认 `./corpus/`） |
| `LANGSMITH_TRACING` / `LANGSMITH_API_KEY` | 可选：把每个节点与每次 LLM 调用上报到 LangSmith |

任何 OpenAI 兼容端点均可——本地 vLLM、Ollama 或托管 API。只有标注提示词及其调用的模型需要联网；此外没有任何数据离开你的机器（除非你主动启用 LangSmith）。

## 语料准备

支持三种格式（自动识别）：

1. **交错 TXT**（默认）：每行一句，中文句与其英文译文逐行交替。文件名含年份即可，如 `corpus_2025.txt`，放入语料目录。最小示例见 [`examples/sample_corpus_2024.txt`](examples/sample_corpus_2024.txt)。
2. **对齐 Excel**：至少两列（自动识别 zh/en 表头，或按内容判断）。用 `--input` 传入。
3. **两个单语 TXT**：行对齐的中文 + 英文。用 `--input zh.txt --file2 en.txt` 传入。

语料放入 `./corpus/`（运行时自动创建），或把 `METAPHOR_CORPUS_DIR` 指向现有目录。`corpus/` 与 `output/` 均已 git-ignore——你的数据永远不会进入仓库。

## 使用方法

```bash
# 快速体验：2025 语料前 20 句对，单标注员模式
uv run metaphor-lg run --year 2025 --limit 20

# 论文级配置：全文 + 三裁判评审 + 信度报告
uv run metaphor-lg run --year 2025 --limit 0 --samples 3

# 用自带示例语料试跑
uv run metaphor-lg run --input examples/sample_corpus_2024.txt --limit 8

# 对齐 Excel 输入
uv run metaphor-lg run --input pairs.xlsx --limit 30

# 跳过人工复核中断（待复核项只进 Excel，图不会暂停）
uv run metaphor-lg run --year 2025 --samples 3 --no-review
```

| 参数 | 默认值 | 含义 |
|---|---|---|
| `--year` / `--input` | 二选一必填 | 语料定位方式 |
| `--limit` | 20 | 最多处理的句对数（`0` = 全文） |
| `--batch-size` | 8 | 每个标注批次的句对数 |
| `--samples` | 1 | `1` = 主标注员；`3` = 三裁判评审（+ 信度指标） |
| `--wave` | 4 | 每波次并发的标注任务数（遇到限流报错就调低） |
| `--no-review` | 关闭 | 跳过人工复核中断 |
| `--output` | 自动 | 自定义输出目录 |

## 输出文件

全部落在 `output/<corpus>_langgraph_<timestamp>/`：

| 文件 | 内容 |
|---|---|
| `session.json` | 解析后的语料：句对、分词、候选词、关键语义域 |
| `annotations_raw.jsonl` | 追加式 worker 原始输出（断点续跑与审计的依据） |
| `judge1/2/3.json`、`annotations_merged.json`、`adjudication_report.txt` | 三裁判模式：各裁判判定、合并标签、信度 |
| `annotations.json` | 最终词级 MIPVU 标注 |
| `summary.json` | 全部统计数据（每千词隐喻密度、标签计数、TOP 概念隐喻与源域、中英对比行）——报告唯一数字来源 |
| `Metaphor_Analysis_<corpus>.xlsx` | 6 表工作簿：句级标注、类型统计、源域共振（双指标 + mLFR）、关键语义域（Wmatrix 风格 LL）、分析参数、人工复核队列 |
| `metaphor_analysis_report.md` | LLM 撰写的对比分析报告 |
| `checkpoints.sqlite` | LangGraph 状态快照（`resume` 使用） |

## 断点续跑

每个批次完成的瞬间即落盘到 `annotations_raw.jsonl`。任何崩溃之后，**用同一条命令重跑即可**——已完成的 `(batch, role)` 组合自动跳过，只补标缺口。

若想重标某个批次：从 jsonl 中删除对应行（每行一条 JSON 记录，按 `batch_idx` + `role` 定位），再重跑。

## 人工复核（interrupt / resume）

在默认模式与 `--samples 3` 模式下，任何 `needs_review=True`（裁判分歧）或 `confidence < 0.8` 的条目都会让节点 8 通过 `interrupt()` **暂停整张图**并打印复核指引。两种继续方式：

**方式 A —— 回填裁决。** 创建 `decisions.json`：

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

回填后 summary 与 Excel 自动重算——数字依然只出自脚本。

**方式 B —— 跳过。** 待复核项保持原样：

```bash
uv run metaphor-lg resume --run-dir "output/..." --skip
```

随时查看复核队列：`uv run metaphor-lg show --run-dir "output/..."`（也可看 Excel 的 *Human Review Queue* 工作表）。

## LangSmith 轨迹追踪（可选）

1. 在 [smith.langchain.com](https://smith.langchain.com/) 注册并生成 API key（Settings → API Keys → Personal Access Token）。
2. 在 `.env` 中设置 `LANGSMITH_TRACING=true`、`LANGSMITH_API_KEY=...`，可选 `LANGSMITH_PROJECT`（默认 `metaphor-langgraph`）。
3. 重新运行；每个节点流转与每次 LLM 调用（完整 system/user 消息、token 用量、耗时）都会出现在 LangSmith 控制台。每次运行的 `thread_id` 等于其输出目录名。

> **端点提示：** API 域名取决于部署区域。若你的界面在 `aws.smith.langchain.com`，请设 `LANGSMITH_ENDPOINT=https://aws.api.smith.langchain.com`——默认 GCP 端点会以 403 拒绝 AWS 托管租户。

## 为什么提示词是中文的？

`prompts.py` 中的标注载荷（角色设定、任务指令、防注入守卫）与 `references/mipvu_protocol.md` 的 MIPVU 协议参考文本刻意保留中文：本流水线面向**中英对比标注**，保持载荷原文可以复现已发表的结果。所有面向机器的部分均为英文：MIPVU 标签、USAS 语义域代码、JSON schema 字段名、全部统计、日志与报告结构。提示词集中在一个文件里——迁移到你的研究场景只需小范围改这一个文件。

## 项目结构

```
metaphor-langgraph/
├── src/metaphor_langgraph/
│   ├── graph.py           # StateGraph 组装：supervisor 路由 + Send 扇出 + checkpointer
│   ├── state.py           # GraphState / AnnotateInput（并行写入的 reducer）
│   ├── cli.py             # run / resume / show 子命令
│   ├── config.py          # 路径、.env 加载、常量
│   ├── llm.py             # LLM 工厂（OpenAI 兼容端点或 DeepSeek）
│   ├── prompts.py         # 角色设定 + 节点指令 + schema -> [system, user] 消息
│   ├── io_utils.py        # JSONL 读取/追加 + 运行目录
│   ├── nodes/             # 每个图节点一个函数（corpus, annotate, merge, stats, review, report）
│   └── deterministic/     # 所有数字在这里计算——纯函数
│       ├── parse_input.py     # 语料解析与分词
│       ├── domain_lexicon.py  # USAS 风格语义域引擎（LL 关键性、跨域距离）
│       ├── contracts.py       # 输出质检：JSON 提取、字段修复、标签校验
│       ├── inter_judge.py     # 多数票合并 + 信度（AC1 / Fleiss / Cohen）
│       ├── statistics.py      # compute_summary：全部报告统计
│       └── build_excel.py     # 6 表 Excel 工作簿生成器
├── references/
│   ├── mipvu_protocol.md      # 注入每个任务的标注协议
│   ├── finance_lexicon.json   # 财经义项库（语义域锚定）
│   └── corpus_ref_freq.json   # 参照语义域频次（仅聚合计数，无原文）
├── tests/                     # 确定性层测试（无需 API key）
├── examples/sample_corpus_2024.txt
├── docs/graph.mmd             # Mermaid 流水线图
└── output/                    # 运行时创建，已 git-ignore
```

## 设计笔记（面向维护者）

1. **Supervisor 路由写在代码里**：`dispatch`/`collect` 是普通函数——路径完全确定、可复现。有意否决了 LLM 决定路由（agent handoff）的方案：它破坏可复现性。
2. **裁判独立性由构造保证**：每位裁判是独立的 `Send` 实例，载荷只含协议 + 自己的批次。无共享状态，互不可见。
3. **“数字铁律”双重加固**：① 每个统计量由 `deterministic/` 中的纯函数计算；② 报告节点的 system 消息硬约束其只能引用 `summary_json`。复核后自动重算，过期数字不可能留存。
4. **双层断点续跑**：人类可读的 JSONL（删一行即重标）+ checkpointer 快照（支撑 `interrupt`/`resume`）。
5. **结构化消息约定**：`prompts.py::build_messages` 为每个节点构建 system（角色 + 防注入 + 任务 + 协议 + schema）与 user（`{"node_id", "input"}`）。换模型 = 改 `.env`；改规则 = 改 `references/mipvu_protocol.md`；改节点行为 = 改 `NODE_INSTRUCTIONS`。

## 常见问题

| 症状 | 处理 |
|---|---|
| `429 / rate limit` | 调低 `--wave`（默认 4）或 `--batch-size` |
| `output not parseable as JSON` | 自动重试 ≤ 2 次；批次仍失败则记录 n=0——删除 jsonl 对应行重跑 |
| κ 低但 AC1 高 | 类别分布偏斜（间接 MRW 常超过 80%）触发流行率悖论（prevalence paradox）；按 MIPVU 惯例以 AC1 与百分比一致率为主要指标 |
| `resume` 提示无检查点 | 运行未到达节点 8；`--run-dir` 必须包含 `checkpoints.sqlite` |
| 推理模型返回 `content: null` | 设置 `LLM_DISABLE_THINKING=true`（vLLM 上的 Qwen3/Qwen4） |
| 内网/代理下长请求被断 | 设置 `LLM_STREAMING=true` |
| LangSmith 上报 403 | 你的租户按区域托管；见上方端点提示 |

## 引用

若你在学术工作中使用 Metaphor LangGraph，请引用：

```bibtex
@software{metaphor_langgraph_2026,
  title  = {Metaphor LangGraph: MIPVU-Compliant Metaphor Identification
            as a Resumable LangGraph State Machine},
  author = {Shengze Zhao},
  year   = {2026},
  url    = {https://github.com/Shengze-ZHAO/metaphor-langgraph}
}
```

本工具实现的标注协议：

> Steen, G. J., Dorst, A. G., Herrmann, J. B., Kaal, A. A., Krennmayr, T. J., & Pasma, T. (2010). *A Method for Linguistic Metaphor Identification: From MIP to MIPVU.* John Benjamins.

语义域预筛与关键性计算遵循 Wmatrix/USAS 方法：

> Rayson, P. (2008). *From key words to key semantic domains.* PhD thesis, Lancaster University.

## 许可证

[MIT](LICENSE)——`references/` 中的 MIPVU 协议参考文本遵循其原有学术使用条款；你处理的语料文本仍受其自身权利约束。

## 致谢

基于 [LangGraph](https://github.com/langchain-ai/langgraph)、[jieba](https://github.com/fxsjy/jieba) 与阿姆斯特丹自由大学开发的 MIPVU 方法构建。
