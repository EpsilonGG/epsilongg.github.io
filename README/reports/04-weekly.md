# 04 · 周报

> 对应板块：`/weekly/`（含未启动的月报 M7）
> 摘要日期：2026-11-17 · 原始报告存 `_archive-2026-11/`，未删除

## 板块现状（截至 2026-11-16）

- `vol_001` 已上线：窗口 11-07～11-13，48 品牌 64 条（新作 11 / 作品情报 17 / B 站动态 36），5 张首图。
- 链路（2026-11-21 起）：`scripts/daily_clauses.py sync --all` + `check --all` → `python -m weekly build --last-days 7` → `python -m weekly backfill-media --no-preview` → **再 build 一次** → `check` → `publish` → `scripts/push_site.py --path data/weekly/`。回填放在首轮 build 之后，因为它读本轮 `corpus.json` / `filter-data.json` 取候选，第二次 build 才把图片插进正文；`publish` 是唯一写 `data/weekly/<vol_XXX>/report.json` 的出口，没有覆盖开关（同号重发需先移走旧正本再用 `--issue vol_002`，不要用 `--force`）。
- **事实源（2026-11-21 裁决）**：归栏、作品名、新作信号一律先看**原推本推正文**（`out/clauses/<期号>.json → source_refs[].text`，经 `weekly/source_grounding.py` 剥掉引用推 / RT / URL），日报中文只剩「表述层」。中文题名被截短时按原推补全；两边题名完全不同时保留中文并记 `source_conflict` 待核。全程纯字符串规则，**不新增 LLM 调用、不联网重抓**。
- **配图源（2026-11-21 裁决）**：图片栏目只认 X 原推（`x:<id>` / `x.com/status`），每推首图走 `/photo/1`。B站动态即使认亲成功并进 X 侧品牌-游戏子集，也只参与文本归栏，不进图片栏目（B站没有 `/photo/1` 入口，硬拼会出坏链）。规则真源在 `weekly/rules.json:image_preview.source_scope`，回归见 `tests/test_weekly_image_preview.py`。
- **每条原文链接（2026-11-21 裁决）**：每条小条目末尾挂小号 `[原文](url)`，多来源依次编号 `[原文1](url1) [原文2](url2)`，URL 取自 `item["sources"]` 并去重。实现在 `weekly/render.py::source_links()`，JS 镜像在 `weekly/editor.py::buildMarkdown()`（须逐字节一致，`weekly/parity.js` 验），`weekly check` 逐条断言。插图匹配前会先剥掉链接尾（`draft_export._SOURCE_TAIL`），否则配图对不上。
- **HIKARIFIELD / Galgame批评 不进新作（2026-11-21 临时口径）**：`rules.json:bilibili.never_new_publishers`，命中的发布者即使认亲到新作游戏组也强制留在作品情报（`never_new: true`）。HIKARI-FIELD 是发行/代理方；Galgame批评是第三方周报汇总号，视频（AV）/ 专栏（ARTICLE）/ 动态（DRAW）/ 转发（FORWARD）都按同一口径处理——一条【Gal周报】会同时提到十几部新作，按作品名认亲必被误提。`check` 除逐行看 column 外，还会扫成稿「新作」栏（`bilibili.new_section_hits()`），防「行说作品情报、正文却排进新作」。回归见 `tests/test_weekly_bilibili.py` 的 `GateRoutingTests` / `NewSectionGuardTests`。**只拦这两个号自己发的**（2026-11-22 裁决）：判定只比对 `publisher`，不扫正文关键词，别家号转述 HIKARIFIELD 的翻译版消息不拦。
- **新作判定：影片不算、汉化算（2026-11-22 裁决）**：OP 影片 / PV / 开场动画公开本身不是新作证据，需要交叉确认——它常顺带回顾原作发售日（`2019年1月25日发售`），写法与定档一样，旧口径会把老作整组提进新作（SMEE『向阳＊甜恋』）。现在 `rules.json:game_routing.date_signals` 里这几个按日期判定的信号，在同一段文本写了**已过去**的显式年月日时不予采信（`game_routing.has_past_release_date()`，只认带年份的写法）。反向，「汉化 / 中文化 / 多语 / 海外版 / 翻译版的**决定**」算新作（信号 `本地化决定`），完成时的「已发售」不算。回归见 `tests/test_weekly_game_routing.py::RetrospectiveDateAndLocalizationTests`。
- **过期贩售整条删（2026-11-21 裁决，2026-11-22 提到周报级）**：写明结束日、且成形时已结束的贩售消息不进报。判据 `weekly/expiry.py::find_expired()`，X 侧（`pipeline.annotate` → `prefilter` 置 drop）与 B 站侧（`bilibili.attach`）共用；`weekly check` 再逐行扫成稿兜底。只认「结束日 + 截止/为止/まで/至/到/结束」且同句带贩售词；**没有结束日的常驻在售不猜**。两种保留：结果通报（完成抽奖 / 已通知中奖者 / `抽選を行い…ご連絡致しました`）、另一句有未来发售（写明理由）。支持 `11月16日截止`、`到 11/16`、`受注到 12/1`、`到29日`、`12/2日为止`、`到今晚二十四点`。正本记 `policy.expired_sales_dropped`。回归见 `tests/test_weekly_expiry.py`。
- 自动化每周六 12:00（WorkBuddy ID `7e015ff2…`），11-16 从旧实例迁来。契约与排查见 `docs/weekly-report.md`，规则真源 `weekly/rules.json`。

## 归档页与单篇页面功能（2026-12-15 修正）

- **`/weekly/` 每页 10 期**：`src/pages/weekly/index.astro` 的归档过滤器挂 `data-page-size="10"`（与日报共用 `archive-filter.ts`，但两者各自声明每页条数）。
- **左侧期号栏点选即跨页跳转**：与日报同规则——目标是某期的 `<li id="vol_XXX">`（它自己就是搜索条目），`archive-filter.ts` 拦下 `data-toc-link`，算出该期在命中序列里的页号，翻页后滚动聚焦；目标被筛掉时先清筛选。`article-sidebar.ts` 只对当页可见条目做滚动高亮。
- **单篇周报的侧栏「首页」指向 `/weekly/`**：`src/pages/weekly/[id].astro` 给 `ArticleSidebar` 传 `homeHref="/weekly/"`，与单篇笔记传 `/blog/`、单篇日报传 `/daily/` 同一属性；顶部的「返回周报」链接不变。

## 方案沿革：从 v6 到正式版

- **v6（11-04，最终口径）**：把「全览」和「正文」彻底分开——全览是制作者的工作文档，不上线、不截断、真正全量；预览版与终版是给读者的产品，同一套页面同一个 URL。难点从「怎么压缩到 60 行」变成「怎么把 2,370 条去重成 216 条」（事件级压缩比 11×）。样本：`data/xreader/galgame/` 2,370 条（10-22 → 11-04）、作品名 492 个。v1–v5 已在 `archive/reports/`。
- **两套目录的分工（11-08）**：`scripts/weekly/` 与 `weekly_studio/` 是上下两层，**不合并**；断点不在目录，在「删完的结果没回流成稿件」，后来补了桥接。用户当天逐条裁决 B1–B4 / C1–C4 八项，P2-18 存量账号留在名单里不删。
- **M1–M5 交付与审计（11-06）**：周报建成但未启用；作品生命周期事件是根本性架构缺陷（D3 审计），人工看稿复核（卡点 D）没做。真实仓库验收用 `out/weekly_studio/` 实际产物，不是 dry-run。
- **正式版运作模式（11-10）**：数据从哪来、在哪一步被砍、为什么是三栏、为什么新作第一栏而品牌动向不见了。口径：Galgame 全集、窗口 10-29～11-09、12 期日报正本；generator `weekly/9`（rules schema 9）、corpus `weekly/corpus/1`；展示三栏 = 新作 / 作品情报 / 业界动向，归栏三值 = 作品情报 / 品牌动向 / 业界动向（只作证据）。**不许改的东西**见原报告末节。

## 分类重构底稿（未动代码）

`weekly-reclass-spec`（11-09）是给「新项目」的实施底稿，状态仍是**未动代码、仅统计与规格**，复现脚本 `out/_dryrun_reclass.py`（只读）。要点：

- **账号 → 品牌**做一级维度可靠：783 条候选分句里 686 条（88%）能映射到品牌，覆盖 173 个品牌，查表 O(1)。
- **作品归属只做正向补强**：VNDB 不能当否定判据——`刀剣乱舞無双` 是真游戏但 VNDB 无条目；实测 19 件里 4 件查不实（69.6%）。
- **「非品牌官号 → 业界动向」会切掉内容**：Moepedia 贡献 21 条作品情报，其中 4 个作品只靠它（`サクラノ詩`、`ネコぱら`、`美少女万華鏡`、`anemoi`），必须改成「先按作品归，归不到才按账号分」。
- 动代码前必须先定第 5 节的风险与第 8 节的待裁决项。

## 「业界动向」整栏 · 账号筛选建议（待裁决）

详见原始报告 `industry-column-source-screening-2026-11-16.md`（本轮已随其他报告归档）。核心结论：

1. **11-14 抓的名单标签假阳性严重**。「经常聊业界信息」的打标词混进了 `周年 / 不具合 / パッチ / 攻略`。187 个日报 Galgame 号里 23 个带该标签，逐条看推文后真信源只有 2 个：`bugbug_info`（info_r=1.00，記事/レビュー/ランキング/速報）与 `aikouka23`（流通/廃盤/版本考据）。其余多为厂商自家公告、攻略站、发售日历广告、怀旧回顾。4,017 个创作者号里的 18 个「业界号」全是音乐/原画/剧本/声优个人号——**创作者身份 ≠ 业界信源**，一个都别用。
2. **比选账号更要紧的是两道开关**。即便账号选对，现在也不会上线：
   - `weekly/rules.json` → `default_excluded.columns=[]`，无作品名的业界条目归「未标注作品」被默认排除。最小改法：改成 `["作品情报","品牌动向"]`。
   - `weekly/rules.json` → `publish.disabled_display_columns=["业界动向"]`，发布层整栏剥除。删掉即可。
   - 配套：`prefilter.keep_if` 没有 `記事/レビュー/速報/ニュース/スクープ`，不补词则 `bugbug_info` 的信号只进 review 桶、不自动入稿。
   - 三处全在 `weekly/` 与 `rules.json`，**不在日报保护集、不用改 pipeline 代码**。
3. **建议分两步**：先做纯 `rules.json` 最小改动、可回退，连看 2–3 期质量；满意再 `publish` → push，不满意就回退三行。栏目日常 0–2 条、偶尔空栏应视为正常。若长期太薄，再走正规流程扩源（加进 `daily-roster-galgame.json` 设 `category=info` → `sync_xreader_accounts.py` → 过 `tests/test_roster_identity.py`），别直接改抓取侧 YAML。

**待你裁决**：栏目能否接受常空 · 现在就开还是自己改 · 怀旧回顾（`youtan0309`）算不算业界。未改任何名单正本或代码。

## 近期待做与长期项

- 近期：恢复「业界动向」整栏；35 个 handle 显示名（`display-names.json` 留空是有意，走 handle 兜底）；首图自托管（`pbs.twimg.com` 部分网络不可达）；月度汇总。
- 等授权：M6 日报接入周报（卡在保护集改动范围）；M7 月报 + 页面 + 调度（需单独授权，`scripts/monthly/` 空桩，`FORMALLY_ENABLED` 要翻 True）。
- 排期后：`works[]` 补 `sources`（432 条全无，从 `out/clauses/**` 反补）；B3 基线重跑 `s004 → s005`；周报栏目映射（属 M7）；Moepedia「周年」过滤口径。
- 已知噪声：「未标注作品」0 条是合法的（11-14 已把断言条件化）；`publish` 目标期号已存在会直接报错，不要删正本硬覆盖。

## 原始报告（都在 `_archive-2026-11/`）

| 原始报告 | 内容 | 状态 |
| --- | --- | --- |
| `weekly-report-plan-v6-2026-11-04.html` | v6 方案：全览是工作台，预览版是产品 | 最终口径；v1–v5 在 `archive/reports/` |
| `weekly-structure-and-p0-review-2026-11-08.html` | 两套目录分工、卡点 D 与 B/C 裁决释义、P2-18 名单 | 现行（`docs/backlog.md` 曾引用，已同步路径） |
| `weekly-operating-model-2026-11-10.html` | 正式版运作模式图解 | 现行口径图解 |
| `weekly-reclass-spec-2026-11-09.md` | 分类重构 dry-run 与实施规格 | 未动代码，动分类前必读第 5、8 节 |
| `industry-column-source-screening-2026-11-16.md` | 业界动向账号筛选建议书 | 待你裁决（三件事） |
| `project-progress-2026-11-06.md` | M1–M5 交付与 D3 审计 | 证据（`docs/architecture/` 曾引用，已同步路径） |
| `weekly-vol-002-vs-bilibili-270.html` | vol_002 与 B 站 cv54030114（Gal周报270期）逐条互校：B 站 18 条里 1 覆盖 / 7 部分 / 10 缺失，图片 29 vs 37 且零 URL 重合 | 2026-11-22 一次性对照，未改正本 |
