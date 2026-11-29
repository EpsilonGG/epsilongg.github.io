# 周报系统专项优化落地报告（2026-11-29）

依据 `docs/weekly-pipeline-audit-2026-11-29.md` 的审计结论实施。
范围严格限定在第一 / 第二 / 第三阶段；第四阶段及以后（采集治理、RSS/HTML 补采、
事件聚合、栏目重构、重要性排序、工程清理、历史重编译、发布审核）**未实施**。

原则：保留现有架构；不改外部 X-Reader；不删有效数据；不静默丢弃来源、候选或事实；
不用推测替代原文事实；每项改动都有回归测试。

> **后续更新（同日）**：试用结束后，最终 `vol.003.1` 内容已并入正式 `vol_003`，独立的 `vol_003_1` 正本与线上页面已移除；版本后缀能力本身保留备用。

---

## 一、总体结果

| 项目 | 结果 |
| --- | --- |
| 代码改动 | 18 个生产文件 + 5 个新测试 + 3 个测试改动 + 1 份豁免清单 |
| 测试 | `python -m pytest -q tests/` → **766 passed, 8614 subtests passed** |
| 周报重建 | `python -m weekly.cli build --since 2026-11-21 --until 2026-11-28` 成功 |
| 一致性校验 | `python -m weekly.cli check` → **OK**（守恒 / 隔离 / 版式 / 事实 / 分流 / JS-Python parity 全通过） |
| 未发布 | 只重建 `weekly/out/`，**未运行 publish**，`data/weekly/` 正本未动 |

---

## 二、第一阶段：原始信息完整性 / Quote / 身份 / Schema 版本

### 2.1 根因

1. `scripts/daily_clauses.py` 的 `SourceResolver` 只保留文本与链接，把
   `quoted_text` / `quoted_author` / `is_retweet` / `retweeted_by` 等结构化字段全丢。
2. `weekly/source_grounding.py` 用宽正则 `_QUOTE_SEP` / `_QUOTE_AUTHOR` 截正文，
   把普通 `@handle` 行和 URL 也当成引用边界，误删本推事实。
3. 真实 Nitter 扁平引用推是「本推正文 → 作者行 → 引用正文 → `— https://…/status/<id>`」，
   旧实现以为引用正文在标记**之后**，方向反了。
4. `daily apply` 把 `prompt_version` 硬编码为 `1`，发布物无法追溯实际题面。
5. 身份层从中文摘要推断原作者，审计中出现了浅生詠 / `Ayumi.` 之类的错认。

### 2.2 实现

- `scripts/daily_clauses.py`
  - 新增 `INDEX_SCHEMA_VERSION = 2`（`SCHEMA_VERSION = 1` 仍给历史链接台账，
    避免破坏 `test_ledger_has_only_links_and_metadata`）。
  - 新增 `FLATTENED_QUOTE` / `QUOTE_AUTHOR_LINE` / `IDENTITY_FIELDS` /
    `split_flattened_quote()`：只认**行首破折号 + 完整 status URL**为引用锚点。
  - `SourceResolver._merge()` / `_read_xreader()` / `_read_generate()` 保留结构化字段；
    `build_index()` 写 `quoted_records` / `quote_origin` / `unknown_identity` 统计。
- `weekly/source_grounding.py`
  - 删掉宽正则；`primary_text()` 优先用索引已算好的 `origin_text`，
    否则只按显式标记拆引用；`quoted_text()` 单独返回引用正文。
  - `source_facts()` 新增 `quoted_text` 字段，与 `text` 分开放。
- `weekly/corpus.py`：每个 `source_refs[]` 补 `origin_quoted_text`。
- `weekly/identity.py`
  - `origin_handle()` 只读原始 `author_username` → URL → 干净 `author`，
    **不再从中文摘要猜作者**。
  - `effective_handle()` 返回 `identity_confidence`：
    `raw` / `legacy_rt_prefix` / `unknown_retweeter` / `unknown`。
- 版本追踪：`scripts/daily/cache.py` 的 `PROMPT_VERSION = 12`；
  `scripts/daily/apply.py` 用 `_provenance()` 写题面版本、两版题面哈希、输入哈希、
  schema 哈希与 `weekly/rules.json` 哈希；`weekly/publish.py` 写 `policy.versions`
  （rules / corpus / decisions / draft / schema 哈希）。

### 2.3 数据结构变化

| 位置 | 新字段 |
| --- | --- |
| `out/clauses/<期号>.json` | `schema_version: 2`；`source_refs[].quoted_text` / `quoted_author` / `is_retweet` / `retweeted_by` / `author_username` / `identity_confidence`；`stats.quoted_records` / `quote_origin` / `unknown_identity` |
| `weekly/out/corpus.json` | `source_refs[].origin_quoted_text`；`stats.quoted_sources` |
| `data/daily/<期号>/report.json` | `provenance.versions`（原为硬编码 `prompt_version: 1`） |
| `data/weekly/<vol>/report.json` | `policy.versions`（发布时写入） |

### 2.4 实测

- 重建后的窗口中 **857 个源键里有 69 个带引用正文**，
  证明引用字段已从原始记录贯通到周报事实层。
- 真实回归 `tests/test_quote_chain_regression.py` 用
  `data/xreader/galgame/2026-11-26.jsonl` 的 `x:2125926674336481527`
  重放全链路通过。该推从未被任何已发布日报引用，因此真实 corpus 里没有它，
  这是正确行为，不是断链。
- `tests/test_version_tracking.py` 校验真实 prompt 版本与哈希非空。

---

## 三、第二阶段：事实保真 / 分句级出处 / 语义校验

### 3.1 根因

旧题面只要求「概括」，`validate` 只查 roster、出处 key 存在性与字数，
没有任何机制拦住：请求语气改成既成事实、元描述替代翻译、人名替换、
否定丢失、日期漂移。审计里的 `Ayumi.` → 歩サラ 就是典型。

### 3.2 实现

- `scripts/daily/prompt.py`
  - 规则 14「事实保真优先于好读」：主体、动作、否定、条件、时间、数量、
    不确定性、请求语气逐项对回材料；禁止把请求写成已完成事实；
    禁止用「内容概述」替代翻译。
  - 规则 15：可选 `people[].clauses`，每句自己的 `sources`；题面骨架同步加字段。
- `scripts/daily/validate.py`
  - `fidelity_flags()` 检测：
    `request_as_fact` / `meta_description` / `person_substitution` /
    `proper_noun_unverified` / `negation_loss` / `date_drift`。
  - `check_clause_sources()`：提供 `clauses` 时必须逐字拼回 `summary`，
    sources 不得越出整行 sources；不合格整行退回，不许部分采用。
  - `write_fidelity_review()` 写 `out/<期号>/fidelity-review.json` 人工队列。
  - 专名检查只限 `creator` / `circle` 等人物类栏目；
    `manufacturer` / `info` / `bili_gal` 不参与，避免品牌名误报。
- `scripts/daily/cli.py`
  - `apply` 从 generate 项构造 `source_texts` 并写 review 队列；
    `confirm` 有未处理 flag 时阻断，除非显式 `--accept-fidelity-review`。
- `scripts/daily_clauses.py::_explicit_rows()`：L0-b 结构必须
  「分句数一致 + 逐字一致 + sources 是整行子集」才采用，否则整行 `row`。
- **本轮补齐的分句级可见性**：
  - `weekly/pipeline.py::run()` 新增 stats：
    `precision.{clause,row,unresolved}` 与 `clause_sourced_records`。
  - `weekly/render.py::build_review_pool()` 新增 `clauses[]`
    （`clause_id` / `text` / `precision` / 该句自己的 `sources`）。
  - `weekly/editor.py::renderReviewPool()` 只在 `precision === "clause"` 时
    逐句显示归属，不伪造更细的出处。

### 3.3 实测

- `python -m pytest -q tests/test_daily_fidelity.py`：全通过，
  覆盖请求语气、元描述、`Ayumi.` 替换、否定丢失、日期漂移、clause 闸门与队列。
- 新增端到端回归 `tests/test_clause_precision_chain.py`：
  `answer → out/clauses → weekly corpus → pipeline record → review_pool`
  五段逐句 sources 均为 `[["x:1"], ["x:2"]]`，stats 报 `clause=2`。
- 真实数据上 `precision = {"clause": 0, "row": 1009, "unresolved": 0}`：
  **当前 8 期没有一条 L0-b 显式分句**，因为 `PROMPT_VERSION=12` 之后
  还没有新期号出稿。这是覆盖率事实，不是断链——新一期出稿后该计数应上升。

### 3.4 保护集

`tests/test_daily_protection.py` 保护 `scripts/daily/`。本轮因用户明确要求改这些文件，
在 `tests/daily-protection-waivers.json` 登记了 5 条豁免
（`prompt.py` / `validate.py` / `cache.py` / `cli.py` / `apply.py`），
每条带日期、授权依据与理由。该测试 9 passed。

---

## 四、第三阶段：review/drop 恢复 / 筛选误删 / 来源粒度治理

### 4.1 根因

1. `filter-data.json` 只收 `admit`。审计窗口里 119 条 `review`、25 条 `drop`
   静默出局，界面既看不到也恢复不了。
2. 生日词 / 实质新闻 / 过期贩售判定在**合并后的中文行**上做。
   r0150 把「尾道文弥生日」与「红烧天堂英文服 EX 周期延长」合成一行，
   中文句里没有词表里的「发售/更新」，整行被生日默认排除，实质新闻跟着消失。
3. 过期贩售只看整行：另一句写了未来发售日期时也整条删。
4. 成形日混用 `date.today()`（本机时区）与 JST。

### 4.2 实现

- `weekly/pipeline.py`
  - `source_flags()`：生日 / 实质 / 过期都在**来源粒度**判定，
    用 `jst_today()` 与来源自身 `published_at` 的 JST 日期。
  - `annotate()`：任一来源有实质事实 → `birthday_exempt`；
    部分来源过期 → 保留其余来源事实；全部来源过期 → 整条 drop。
  - `run(corpus, rules, decisions=None)`：
    `decisions["record_verdicts"]` 优先于规则裁决；
    支持 `restore` / `admit` / `review` / `drop` 与改栏；
    写 `rec["human_override"]`、`item["human_locked"]`（人工改栏后不再被自动上提为新作），
    `evidence.human_overrides`、`stats.verdicts_before_override`。
    `stats.human_overrides` 按**被改判的记录数**计（逐条操作仍全留 evidence）。
- `weekly/render.py`
  - `build_review_pool()`：admit / review / drop **全部**进筛选数据，
    带原文、引用正文、逐来源文本、命中规则与裁决原因。
  - `render_all(result, out_dir, decisions=None)`：读回上一轮 decisions 并合并；
    换新窗口时丢弃旧裁决，避免跨期误恢复。
  - 证据写到 `out_dir/evidence`：生产里 `out_dir == OUT`，
    与旧路径 `OUT/evidence` 逐字节一致；测试用临时目录不再污染共享目录。
- `weekly/editor.py`：新增「候选池（admit / review / drop · 人工裁决优先）」区，
  每行有「恢复入稿 / 保留待审 / 删除」按钮与栏目下拉框；
  导出 `decisions.json` 带 `window` 与 `record_verdicts`。
- `weekly/cli.py::cmd_build()`：读上一轮 `decisions.json`，
  打印规则原始裁决与人工改判数。
- `weekly/rules.json`：`substantive.patterns` 补 `延长 / 延期 / 变更 / 追加`；
  过期依据文字改为「成形日（JST 自然日）」。
- `weekly/config.py` 新增 `JST` / `jst_today()`；`bilibili.py`、
  `game_routing.py` 改用 JST 日期。

### 4.3 实测：真实数据前后对比

同一窗口 `2026-11-21 – 2026-11-28`（8 期 / 857 源键 / 607 原始记录 / 583 去重后）：

| 指标 | 改前（审计基线） | 改后 | 变化原因 |
| --- | --- | --- | --- |
| admit / review / drop | 439 / 119 / 25 | **443 / 114 / 26** | 来源粒度实质豁免让 4 条 review→admit；1 条全来源过期由 review→drop |
| 品牌中标题 / 游戏小标题 / 小条目 | 130 / 232 / 380 | **128 / 233 / 383** | 恢复的实质条目进入出稿结构 |
| 生日词命中 | 19 | 19 | 不变 |
| 生日默认隐藏 / 豁免 | 16 / 3 | **15 / 4** | 关键案例 r0150 与 r0100 得到豁免 |
| 过期贩售删除 / 保留 | 8 / 2 | **5 / 5** | 部分来源过期不再整条删；另一句有未来发售的保留 |
| 人工裁决数 | — | 0 | 本轮没有人工介入，规则裁决原样 |

具体真实案例（重建后 `weekly/out/records.json`）：

- **r0150**（审计里的 Key 事故）：
  `给『anemoi』的尾道文弥过生日，另报红烧天堂英文服也把异时层EX周期拉长`
  → `birthday_exempt=true`、`verdict=admit`；
  两个来源分别是「生日」与「EX 周期延长（substantive）」。
- **r0100**：黑泽真希生日 + 『虚妄爱丽丝』11/27 Steam 发售，同样豁免入稿。
- **r0032 / r0159 / r0484**：一条来源过期、另一条仍有效 → 整条保留并记
  `expired_sources`。
- **r0089**：部分来源过期但其余来源命中广告词 → 仍 drop，未被误保留。

### 4.4 测试

- `tests/test_weekly_source_granularity.py`：4 项全过，
  覆盖生日+实质豁免、纯生日仍隐藏、部分过期保留、全过期仍删。
- `tests/test_weekly_review_pool.py`：4 项全过，
  覆盖三种裁决都进筛选池、人工 drop 覆盖规则 admit、
  人工 restore 覆盖规则 review 且留证据、decisions 读回优先级。
- 过程中修正的三处测试自身问题：
  1. 夹具用 `Moepedia_net`（`role=other`）却断言规则裁决为 `admit`；
     补 `keep_if` 信号「业界/销量/排行」后才真正构造出 admit。
  2. `stats.human_overrides` 原按操作数计（一次改 verdict+column 记 2）；
     改为按记录数计，与 `verdicts` / `classes` 口径一致。
  3. 测试把裸 `record_verdicts` 映射当作 `decisions.json` 写盘；
     改为写完整 decisions 对象（带 `window`），与编辑器真实行为一致。

---

## 五、未解决问题与后续依赖

1. **L0-b 覆盖率仍为 0**。机制已通，但需要等 `PROMPT_VERSION=12` 之后的新期号
   实际产出带 `clauses` 的答案，才能拿到真实覆盖率。不建议为了凑数回填历史期。
2. **事实保真 flag 是确定性启发式**，不是语义等价证明。
   `proper_noun_unverified` 只查人物 / 社团栏目，品牌与媒体号不查；
   人名替换若写成名单内另一人且形态相近，仍可能漏报。
3. **review/drop 的人工裁决目前只在本机 `decisions.json`**，
   没有跨设备同步与发布审批流（属第四阶段，本轮未做）。
4. **`weekly check` 只校验最终稿件一致性**，不会重新判定被人工恢复的条目是否
   违反规则；人工恢复需要 reviewer 自己负责。
5. **优化阶段本身未运行 publish**：修改期只验证 build/check，避免改动已上线正本。
   用户随后单独要求上线，见第七节的 `vol_003_1` 发布记录。

---

## 六、文件清单

**生产代码（18）**
`scripts/daily_clauses.py`、`scripts/daily/apply.py`、`scripts/daily/cache.py`、
`scripts/daily/cli.py`、`scripts/daily/prompt.py`、`scripts/daily/validate.py`、
`weekly/source_grounding.py`、`weekly/corpus.py`、`weekly/pipeline.py`、
`weekly/identity.py`、`weekly/config.py`、`weekly/rules.json`、`weekly/bilibili.py`、
`weekly/game_routing.py`、`weekly/render.py`、`weekly/editor.py`、`weekly/cli.py`、
`weekly/publish.py`

**新测试（6）**
`tests/test_quote_chain_regression.py`、`tests/test_daily_fidelity.py`、
`tests/test_version_tracking.py`、`tests/test_weekly_source_granularity.py`、
`tests/test_weekly_review_pool.py`、`tests/test_clause_precision_chain.py`

**改动测试与配置（3）**
`tests/test_daily_clauses.py`、`tests/test_weekly_source_grounding.py`、
`tests/daily-protection-waivers.json`

**文档（2）**
`docs/weekly-pipeline-audit-2026-11-29.md`（审计）、
`docs/weekly-pipeline-optimization-2026-11-29.md`（本报告）

---

## 七、后续：vol.003.1 修订版上线（同日）

用户要求在个人主页上把优化后的结果与 vol.003 并排对比，期号定为 `vol_003_1`
（页面显示 **vol.003.1**）。`vol_003` 正本**原样保留**，发布前后 SHA-256 均为
`596c0636f893598480f36cc3d030ba223415305ab830cbbc33075ed0eaef156e`。

- 期号规则：现有 `vol_XXX` 正则不接受点号，故在
  `weekly/publish.py`、`scripts/check_weekly_publish.py`、`src/lib/weekly.ts`
  三处同步放宽为 `vol_XXX_N`；`issue_title()` 把目录名 `vol_003_1` 显示为
  `vol.003.1`。修订号不占主号，下一期仍是 `vol_004`；`previous` 指向 `vol_003`。
  回归测试 `tests/test_weekly_revision_issue.py`。
- 发布：`python -m weekly.cli build --since 2026-11-21 --until 2026-11-28`
  → `publish --issue vol_003_1` → `check-site` 全过（4 期正本、HTML/JSON 出口齐备）。
- 正本：`data/weekly/vol_003_1/report.json`，同窗口 8 期、857 源键、
  **144 品牌 / 393 条 / 64 张首图**（vol_003 为 144 品牌 / 395 条 / 64 张）；
  关键差异即第四节的生日豁免与过期保留。
- 对比入口：归档页 `/weekly/` 按期号倒序列出 `vol_003_1` 与 `vol_003`；
  详情页 `/weekly/vol_003_1/` 与 `/weekly/vol_003/`。

### 7.1 同日覆盖：恢复「新作 / 作品情报」分栏

用户确认更喜欢分栏展示，并要求在明确允许 `_2` 之前，所有试用版都直接覆盖
`vol_003_1`。分栏消失的归因与修复见
`docs/weekly-section-split-regression-2026-11-29.md`。

- 旧 `vol_003_1/report.json` 已备份到 `weekly/out/vol_003_1-report-before-split-fix.json`
  （SHA-256 `26e84137…b5b`），不在发布目录内。
- 按既定同期重发流程移走旧正本后重新 `publish --issue vol_003_1`（未用 `--force`）；
  新正本 SHA-256 `a97b2fa3…098`，`toc` 恢复为
  **新作 40 品牌 / 126 条 + 作品情报 104 品牌 / 267 条**。
- `vol_003` 哈希仍为 `596c0636…ef156e`，未被覆盖。
- 本轮约定：**在用户明确说可以做 `_2` 之前，试用版一律覆盖 `vol_003_1`。**
