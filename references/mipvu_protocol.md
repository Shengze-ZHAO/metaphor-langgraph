# MIPVU 标注协议（metaphor-identifier SKILL 参考）

本文件是标注阶段（Phase 2）的**唯一判定依据**。标注前通读一遍；遇到拿不准的情形回到第 4、7 节的决策树与边界情形清单。

> 方法出处：Steen, G. J., Dorst, A. G., Herrmann, J. B., Kaal, A. A., Krennmayr, T. J., & Pasma, T. (2010). *A Method for Linguistic Metaphor Identification: From MIP to MIPVU*. John Benjamins. 结合 Wmatrix 语义域方法（Rayson 2008, USAS 语义域体系）与向量化跨域距离参数。

## 快速导航

| 节 | 内容 | 何时查阅 |
|----|------|---------|
| 1 | MIPVU 五步程序 | 逐词判定时 |
| 2 | 语义域判定（USAS 21 大类）与跨域距离 | 填写 basic_domain / context_domain 时 |
| 3 | 词级标签体系（MRW indirect/direct/implicit、SIM、WIDLII） | 定型标签时 |
| 4 | 概念隐喻归纳（源域→目标域） | 填写 conceptual_metaphor 时 |
| 5 | 共鸣值与其他参数（脚本自动计算） | 了解统计口径时 |
| 6 | 标注输出规范（annotations.json schema） | 写标注文件前（**必读**） |
| 7 | 判定决策树（速查） | 每个词拿不准时 |
| 8 | 三裁判复核模式（信度检验） | 需要标注者间信度 / 论文方法节时 |
| 9 | 领域义项库与词典锚定 | 领域语料模式 / verify_wordnet 结果解读时 |

---

## 1. MIPVU 五步程序（对每个词汇单位执行）

1. **通读整句**（结合前后文）——建立语境义判断基础。
2. **确定语境义**：该词在这一语境中的当下含义。
3. **确定基本义**：该词更基本、更具体、更古老、更常用（body > behavior、concrete > abstract、precise > vague、historical basic > contextual）的含义。汉语判断参考"具体义/本义优先"：如"山"基本义=自然山体（H 域），"吃"基本义=进食（F 域）。
4. **跨域对比**：语境义能否通过与基本义的**跨域映射**来理解？即两者是否分属不同语义域（USAS 大类不同，或同大类但释义已发生范畴迁移）。
   - 是 → 该词为 **MRW（metaphor-related word，隐喻相关词）**
   - 否 → **non-MRW（非隐喻）**，不进输出表
5. **定型**：按第 3 节给 MRW 细分标签，并归纳概念隐喻（源域→目标域）。

## 2. 语义域判定（Wmatrix / USAS 21 大类）

基本义域与语境义域用 USAS 大类代码（A 一般抽象 / B 身体 / C 艺术 / E 情感 / F 食物 / G 政府军事 / H 自然物 / I 货币商业 / K 体育游戏 / L 生物 / M 运动旅程 / N 数量 / O 人名 / P 教育 / Q 心理状态 / S 社会行为 / T 时间 / U 建筑材料 / V 水液体声音 / W 天气 / X 心理行为感知 / Y 科技 / Z 地名）。

完整代码表见 `scripts/domain_lexicon.py` 顶部 `DOMAINS`（可随时查阅）。词典只提供预筛信号，**你的判断优先于词典**。

**跨域距离参数**：脚本会按"基本义域 vs 语境义域"自动计算 0~1 的向量距离（同大类 0.0；不同大类 0.85，经典映射对 0.15~0.65）。你只需给出两个域代码，距离与三档信号（强跨域 / 跨域存疑 / 基本同域）由脚本生成。

## 3. 词级标签体系（当前最典型的分类标准）

| 标签 | 隐喻类型 | 判定条件 | 示例 |
|---|---|---|---|
| `MRW, indirect` | 间接隐喻 | 语境义跨域理解，且源域以**非明示**方式出现（默认类别） | 汉语的"论点**崩塌**"（山体→观点）、英语 "defend a **position**"（战场→立场） |
| `MRW, direct` | 直接隐喻 | 语篇中**明示**了跨域比较，源域词直接出场且与目标域并置 | "**爱情是一场战争**"；"His **argument** **collapsed**"（argument 与 collapse 同句并置，war/building 域直接进入目标域语境）——注意：与 indirect 的区分在于语境本身包含源域要素（明喻词、或句子同时出现源域词与目标域词） |
| `MRW, implicit` | 隐含隐喻 | 语境义通过**指代/回指**调用前面已出场但该处未重述的源域词 | "The company offered him a **job**, and he **grabbed** it"（grab 手部动作→接受职位，源域词仅为回指 "it"） |
| `SIM` | 明喻 | 出现明喻标记词：**像、如、仿佛、好比、宛如 / like, as, as if, akin to** | "**像**一座**灯塔**般**指引**我们"；"**like a** knife" |
| `WIDLII` | 存疑隐喻（When In Doubt, Leave It In） | 按上述程序无法确定，但倾向隐喻；**宁可标入** | 语源死喻但基本义难以复原的词（如"**包袱**"=负担义） |
| `non-MRW` | 非隐喻 | 语境义=基本义（同域） | "山上有座庙" |

**注意**：
- MIPVU 把**共时层面基本义仍能激活**的死喻也计入 MRW（如汉语"瓶颈""核心""把握"，英语 "the foot of the mountain"）；只有基本义在共时语料中已不可及的完全石化词（如"东西"=thing）才判 non-MRW。
- 汉语**四字格与成语**（如"画龙点睛""如履薄冰"）整体作为一个词汇单位标注，不逐字拆分；来源域整体给出。
- 汉语离合词/动宾结构按整体语义判定（如"**投入**战斗"：投入→扔掷 V→参与 S/G）。
- 语法隐喻（名词化、被动化）不在本协议范围；只处理词汇隐喻。

## 4. 概念隐喻归纳（源域→目标域）

对每个 MRW，在标注中给出：
- `source_domain`：源域，英文大写习惯术语，如 BUILDING, JOURNEY, WAR, CONTAINER, PLANT, MACHINE, WEATHER, LIQUID, LIGHT, GAME, FOOD, BODY, DISEASE, ROAD, TOOL
- `target_domain`：目标域，如 ARGUMENT, LOVE, ECONOMY, THEORY, LIFE, EMOTION, POLITICS
- `conceptual_metaphor`：标准格式 `TARGET-DOMAIN IS SOURCE-DOMAIN`，如 `ARGUMENT IS A BUILDING`

同一句对中的中英文若指向同一概念映射，`source_domain`/`target_domain` **用同一套大写术语**，以便脚本合并计算共鸣值。

## 5. 源域共鸣值与统计参数（脚本自动计算）

- **共鸣值 resonance（Steen 2007 口径）**：支撑同一概念映射的隐喻相关词总数 = 该映射在文本中的词汇实现数量，反映映射的词汇实现广度。
- **共鸣值 CB（Charteris-Black 2004 口径）**：该映射下隐喻词的**形符数（tokens）× 类符数（types）**，中文文献译作"回鸣值"。CB 口径同时考虑频率与词汇多样性，数值一般显著高于 Steen 口径；两种口径在文献中并存，报告时注明即可。
- **mLFR 值（Metaphorical Lemma-form Ratio）**：类符 / 形符。**越低** = 少数隐喻词高频重复（常规/规约化隐喻）；**越高** = 词形多样（新奇隐喻）。用于区分常规隐喻与新奇隐喻；脚本仅对形符 ≥ 2 的映射计算极值，避免单次出现被误判为新奇。
- **隐喻密度**：MRW 数 ÷ 词元总数 × 1000（中英各算）。
- **平均跨域向量距离 / 强跨域占比**：见第 2 节。
- 形符统计口径：**每句每词一次**（同句重复词去重，跨句重复计入）。

## 6. 标注输出规范（annotations.json）

只输出**隐喻相关词（MRW/SIM/WIDLII）**；确认非隐喻的候选词不必输出（脚本默认为字面义）。JSON 结构：

```json
{
  "annotations": [
    {
      "pair_id": 1,
      "lang": "zh",
      "word": "崩塌",
      "contextual_meaning": "（论点体系）彻底失效",
      "basic_meaning": "（山体、建筑等在外力下）坍塌坠落",
      "basic_domain": "U",
      "context_domain": "A",
      "mipvu_label": "MRW, indirect",
      "conceptual_metaphor": "ARGUMENT IS A BUILDING",
      "source_domain": "BUILDING",
      "target_domain": "ARGUMENT",
      "dict_source": "现汉7",
      "confidence": 0.9,
      "note": ""
    }
  ]
}
```

字段规则：
- `pair_id`/`lang`/`word` 必填，word 与 session.json 分词结果**完全一致**（中文取分词单元，英文小写原形）。**多词表达**（如 fast lane、deep waters）写空格分隔的完整短语，脚本做连续 token 匹配，整体入表，不要拆成单词重复标注。
- `basic_domain`/`context_domain`：USAS 大类单字母代码（见第 2 节）。
- `mipvu_label`：取值只能是 `MRW, indirect` / `MRW, direct` / `MRW, implicit` / `SIM` / `WIDLII`。
- `conceptual_metaphor`/`source_domain`/`target_domain`：MRW 必填；SIM 也给（明喻的源域即喻体域）；WIDLII 若无法归纳可留空 `""`。
- `dict_source`（词典锚定，建议必填）：basic_meaning 的词典出处——中文 `现汉7`（《现代汉语词典》第 7 版）、英文 `LDCE` / `Oxford` / `WordNet 1st sense`；build_excel 会报告锚定覆盖率，缺失即降低可核查性。
- `confidence`（0~1）：你对本条判定的把握度。≥0.8 正常；<0.8 的词条自动进入"待人工裁决"Sheet，供人工抽检回填。
- 英文词的 `basic_meaning` **建议同时给英文释义**（如 "a swinging barrier closing an entrance"）：verify_wordnet.py 才能自动与 WordNet 第一义项比对（纯中文释义只能提示人工核对）。
- 同句同词只标一次。
- `note`：可选，放翻译对比观察（如"英文用字面表达，中文显化隐喻"）。

## 7. 判定决策树（速查）

```
该词语境义 = 基本义（同域）？ ──是──> non-MRW（不输出）
        │否
语境义能否经基本义跨域映射理解？ ──否（纯一词多义/同音，无映射）──> non-MRW
        │是
句中是否有明喻标记（像/如/仿佛/like/as）或源域词与目标域词并置？
        │是 ──> SIM（明喻标记）或 MRW, direct（并置）
        │否
语境义是否依赖对前文已出现源域词的指代？ ──是──> MRW, implicit
        │否
判定把握是否充足？ ──否──> WIDLII
        │是 ──> MRW, indirect
```

## 8. 三裁判复核模式（信度检验，可选）

MIPVU 规范要求标注者间信度检验（论文方法节通常需报告 kappa）。本技能以**同一标注任务三次独立判定 + 多数票合并**实现：

**裁判角色设定**（每次判定须独立会话式重跑，不共享中间判断）：
1. judge1 —— 认知语言学专家：严格按五步程序逐词判定
2. judge2 —— 语料库语言学学者：关注规约化程度与词形证据
3. judge3 —— 翻译学学者：关注中英对应表达的隐喻处理差异

**合并规则**（inter_judge.py 自动执行）：
- 3/3 一致 → 直接采纳，confidence=1.0
- 2/3 一致 → 采纳多数标签，confidence=0.67，列入待复核
- 三票互异 → 降级 `WIDLII`，confidence=0.5，列入待人工裁决

**信度指标**（脚本自动计算，全部随 merged 文件 meta 输出）：
- **三裁判一致率**：全程一致词条占比
- **Gwet's AC1**：对类别高度偏斜稳健（隐喻标注中"间接隐喻"通常占 80%+，kappa 受流行率悖论压低，**应以 AC1 与一致率为主要信度指标**——MIPVU 实务惯例）
- **Fleiss' kappa（3 裁判）与两两 Cohen's kappa**：传统口径，同时报告
- 解读惯例：AC1/kappa <0.4 较弱 | 0.4-0.6 中等 | 0.6-0.8 可观 | 0.8-1.0 几乎完全一致

**人工抽检回填**：分歧词与 confidence<0.8 的词进入 build_excel 的"待人工裁决"Sheet；人工裁决后直接改写 annotations.json 的 `mipvu_label`/`needs_review` 字段重跑 build_excel 即可。

## 9. 领域义项库与词典锚定（领域语料模式）

- **领域义项库**（`references/finance_lexicon.json`）：对领域语料分批运行本技能后，用 `build_domain_lexicon.py --merge` 沉淀。`domain_lexicon.lookup_domain` 会**优先命中**该库条目（含 candidate 弱信号），后续分析领域文本时 Agent 从"从零判断"变为"核对锚定"。义项库的 basic_domain 只是预筛信号，**你的 MIPVU 判断始终优先**。
- **词典锚定**：basic_meaning 必须能对应权威词典表述（中文《现汉7》、英文 LDCE/Oxford/WordNet），并在 `dict_source` 字段注明出处。英文侧可用 `verify_wordnet.py` 自动比对 WordNet 第一义项：
  - `MATCH` 与第一义项一致 → 可信
  - `PARTIAL` 部分重合 → 建议确认
  - `DIFF` 不一致 → 可能标了语境义而非基本义（注意：WordNet 义项排序以语料频率为准，其第一义项可能已是抽象义，此时 DIFF 属于预期差异而非标注错误，人工判断为准）
  - `ZH-GLOSS` 中文释义无法自动比对 → 建议补英文释义后重跑
