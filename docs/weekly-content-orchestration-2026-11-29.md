# 周报内容编排专项优化报告（2026-11-29）

> 目标：语义去重 / 事件合并、时效性治理、作品消息纯度、图片治理、栏目顺序。
> 原则：保留现有架构，不删原始数据，不覆盖正式发布周报，人工裁决优先，不确定进入 review。
>
> 本轮最终试用版按用户约定覆盖 `vol_003_1`；`vol_003` 始终不动。
>
> **后续更新（同日）**：用户确认试用结束后，`vol_003_1` 的内容已原样并入正式 `vol_003`（仅改 `issue.id` / `title` / `previous`），独立 `vol_003_1` 页面已下线。本文下方仍按当时试版过程记录。

---

## A. 现状审计（只读，先于任何代码修改）

### A.1 处理链路

```
原始 X/Nitter JSONL + B站正本
  → out/clauses/<期号>.json（source_refs / candidates）
  → 日报 Agent 写中文整行（answer → data/daily/<期号>/report.json）
  → weekly/corpus.py::build()（source_refs + candidates + daily_rows）
  → weekly/pipeline.py:
       _records()         按 (issue, 整行归一) 聚成记录
       content_groups()   原推正文归一完全相同 → 内容组
       dedupe_records()   两道：内容组留最新 / 整行文字留最新
       annotate()         来源粒度生日 / 实质 / 过期
       prefilter()        admit / review / drop
       classify()         归栏三值 + work_canonical
       build_sections()   品牌→游戏→条目
       apply_display_columns() 品牌动向并入作品情报 + 新作整组上提
  → weekly/render.py      按 display_columns 出 weekly.md / filter-data.json / decisions.json
  → weekly/draft_export.py + image_preview.py   按 item_key 挂图 → weekly.html
  → weekly/publish.py     data/weekly/vol_XXX/report.json（markdown 无图，content_html 有图）
```

图片分支独立于主链：`weekly/image_preview.py::load_media()` 读原始 JSONL，`weekly/media_backfill.py` 补 vxtwitter sidecar，结果只存在于 `weekly/out/image-preview-data.json:eligible`，靠 `tweet_key=x:<id>` 与 `item_key=w:品牌::日期::hash` 在出稿时挂图，**不写回 source_refs / candidates / records**。

### A.2 十个必答问题

**1. 重复记录在哪一阶段识别？**  
【已确认】两处：`pipeline.py:50-71 content_groups()` 对原推正文 `_norm_text()` 完全相同的 source key 分组；`pipeline.py:132-171 dedupe_records()` 做两道合并（内容组、整行中文文字）。合并证据写在 `weekly/out/evidence/dedupe.json`，源键全部保留在 `source_index_all`。

**2. 当前去重依据是什么？**  
【已确认】只有「原推正文归一后完全相同」和「日报中文整行归一后完全相同」两种，**没有**文本相似度、语义向量、作品名或事件级判据。`_newest()` 按 `(day, 最新 published_at, rid)` 选保留项，确实存在“机械选最新”的问题。

**3. 是否有作品级 / 事件级 / 来源级区分？**  
【已确认】来源级有（`source_flags()` 按 source key 判生日/实质/过期）；作品级只在 `classify()` 后得到 `work_canonical`，用于分组与排序；**事件级完全不存在**。当前只有 `cgNNNN` 内容组和 `duplicate_groups`，没有 event_id / event_type / event_status。

**4. 同一作品多次宣传如何进入最终稿？**  
【已确认】只要中文整行不同，就各自成为独立记录；`classify()` 给相同 `work_canonical`；`build_sections()` 把它们放进同一个 `#### 『作品名』` 组，但**每条仍是一行**。真实例子：`weekly/out/weekly.md` 中『ワンナイトアフター』有 6 条独立小条目（预约/倒计时/发售日/明日发售/本日发售+实体中止/门店发售），图片累计 6 张。

**5. 生日、品牌、作品消息合并时是否丢失原始粒度？**  
【已确认】部分存在。来源粒度判定已修（`source_flags()`），但展示粒度仍是整行：『虚妄爱丽丝』一条是「给黑泽真希过生日，同时放出…11月27日Steam发售」，生日祝贺被 `substantive` 豁免一起带进作品条目；VISUAL ARTS 三条宣传被压进一个条目，但“制作完成 / 后天发售 / 今日发售”没有事件状态区分。

**6. 过期信息如何判断和处理？**  
【已确认】`weekly/expiry.py::find_expired()` 只认「写明结束日 + 截止词 + 贩售词」，成形基准为 JST（`config.py::jst_today()`）。在 `annotate()` 里按来源粒度判定：全部来源过期才整条 drop，部分过期保留其余来源。生日-only 条目 admit 但默认勾删。**没有**「已过期直播改过去时」「周年历史回顾」这类时态/长期价值治理。

**7. 游戏图片从哪里获取？是否重复收录？**  
【已确认】原始 JSONL 的 `media[]`（185 张）多因 nitter RSS 丢失，实际 112 条候选来自 `weekly/out/media-sidecar.json`（vxtwitter 补采，133 张）。每推只取第一张（`image_preview.py:157-165`），按 `item_key` 去重插入。当前正本 64 张图片 URL **无重复**；但同一游戏因多条宣传累计多张：『養花師の背徳愛』9 张、『ワンナイトアフター』6 张、『小金井荘と金色の揚羽蝶』5 张、『ハッピーウィークエンド』4 张。

**8. 图片如何与作品关联？**  
【已确认】`image_preview.build_preview()` 只收 `column==作品情报`、`group_label` 非空、`work_canonical` 真、`tier∈{1,2}`、X 来源的条目；把 `tweet_key` 命中的图片挂到该条目的 `game=group_label`。关联键是 `item_key` + `game` 文本，**不是**规范作品 ID；标题变体（３/3、廃村少女／外伝）会把同一作品的图片拆开。

**9. 图片数量 / 排序 / 展示由哪个模块控制？**  
【已确认】`image_preview.py` 定“每推首图”和合格池；`draft_export.py:126-179 _image_index()/_insert_images()` 按句子匹配插入，一条 bullet 最多一张；`draft_export.py:229-231 _img_tag()` 控制 alt/onerror；`publish.py:125-128` 用同一索引给正本 `content_html` 插热链图。**没有**按作品汇总、限量 1–3 张、主视觉/角色/Logo/纯促销分类。

**10. 游戏作品与品牌动向的栏目顺序在哪里定义？**  
【已确认】归栏三值在 `rules.json:columns`，展示顺序在 `rules.json:display_columns = ["新作","作品情报","业界动向","B站动态"]`，由 `render.py:211/318` 决定输出顺序。品牌动向**不是独立展示栏**：`pipeline.py:880` 把 `MOVEMENT` 并入 `WORK`；在作品情报栏内，`section_sort_key()`（`pipeline.py:852-865`）按同一份 rank 混排作品大单元和品牌大单元，真实正本里 `#### 品牌动向` 出现在第 1、11、12、13…位，早于许多作品组。因此「游戏作品在品牌动向之前」目前**不满足**。

### A.3 审计结论与最小修改落点

| 问题 | 当前缺口 | 最小落点 |
| --- | --- | --- |
| 语义去重 / 事件合并 | 只有完全相同去重，无事件级 | `pipeline.py` 在 `classify()` 后加事件合并步骤；规则放 `rules.json:event_merge` |
| 作品消息纯度 | 整行一起进作品条目 | `annotate()`/`classify()` 增加事实归属标记；`build_sections()` 前做有限拆分与 review |
| 时效性 | 只处理过期贩售 | `annotate()` 增加 `temporal_class` / `editorial_action`，改写过去时态并留证 |
| 图片治理 | 按条目挂图、无分类限量 | `image_preview.py` 增作品级汇总、`draft_export.py` 按 canonical 限量插页、输出 `image-coverage.json` |
| 栏目顺序 | 品牌大单元混排在作品组内 | `pipeline.py:section_sort_key()` 加作品/品牌优先级，不动 display_columns |

【建议】不做独立“品牌动向”第五栏：那会牵动 `config.py` 的 3/4 栏约束、`editor.py` 的位置映射、`cli.py` 顺序断言和 `parity.js`，与“不建平行系统”冲突。本轮解释为：**保留现有「新作 / 作品情报」分栏，在作品情报栏内让作品大单元排在品牌大单元之前**。

---

---

## B. 修改说明

### B.1 新增 / 修改文件

| 文件 | 作用 |
| --- | --- |
| `weekly/content.py`（新建） | 事件签名、事实完整度、生日前缀剥离、跨作品标记、时态分类，全部确定性规则 |
| `weekly/rules.json` | 新增 `event_merge` / `purity` / `temporal` / `image_governance` 四个规则节 |
| `weekly/pipeline.py` | `annotate()` 做纯度/时态处理；`classify()` 后做事件合并并对合并后来源重算筛查；`section_sort_key()` 改为作品大单元先于品牌大单元 |
| `weekly/render.py` | `build_review_pool()` 暴露新字段；写出 `event-merges.json` / `purity.json` / `temporal.json`；旧 decisions 的陈旧 item key 不再挡掉新条目 |
| `weekly/image_preview.py` | 作品归一键、图片角色分类、强制配图覆盖统计、同作品低耦合复用候选（`reused`） |
| `weekly/draft_export.py` | 图片索引按规范作品名汇总，按角色优先级排序，每部游戏最多 3 张 |
| `weekly/cli.py` | 去重守恒纳入事件合并；校验复用图片来源合法 |
| `tests/test_weekly_content_orchestration.py`（新建） | 11 条回归测试；另更新 `tests/test_weekly_game_routing.py` 的栏目顺序断言 |
| `docs/weekly-content-orchestration-2026-11-29.md` | 本报告 |

### B.2 如何识别重复事件

签名 = `作品规范名 + 事件类型 + 对象 + 批次/渠道 + 归一日期`。日期把「11月30日」和来源发布日的「后天23时59分」归一到同一天；**批次/渠道和时刻只作为补充事实，不进签名**，所以同一受注批次不会被拆成两条。没有事件类型或对象时**不合并**，避免只凭作品名把整个生命周期压成一条。

### B.3 如何合并而不丢事实

- 选主条按信息完整度（显式日期、时刻、批次、条件、来源数），不按最新或最长；
- 其余条目的独有事实以「（补充：…）」挂到主条；
- 所有来源并入 `source_index_all`，证据写入 `evidence/event-merges.json`；
- 合并后重新跑 `annotate()` / `prefilter()`，避免并进来的过期来源漏判；
- review / drop 记录不参与合并，也不会被同签名的 admit 拖走。

### B.4 作品消息纯度

- 生日 + 作品事实时只剥句首生日前缀（`给X过生日，同时…`），作品事实与来源留在原记录；
- 其它 `『作品名』` 出现在同一条时只标 `needs_review`，不猜测拆分；
- 所有标记写入 `evidence/purity.json` 与筛选池行，便于人工裁决。

### B.5 时效性

- 周年词 → `history / keep`，保留历史语态；
- 已过预告 + 长期价值（评论栏目、staff 内容）→ 只把「预告」改为「曾预告」，**不写成已举行**；
- 无长期价值且状态不明 → review；
- 部分来源过期但其余没有未来发售 → review，不自动删、不进初稿；
- 全部来源过期 → 仍按原规则 drop，证据保留。

### B.6 图片治理

- `game_key()` 把全半角、书名号、空格等归一，避免同一作品图片被标题变体拆散；
- 角色按文本启发式分 `key_visual / character / logo / gameplay / promo`，**不读图像内容**，判断不了记 `gameplay`；
- 每部游戏按角色优先级排序，最终最多 3 张；
- 强制配图对象＝新作标签作品或文本含多语言信号的 PC 游戏；缺图逐部列在 `image-coverage.json`；
- 补图只复用本期 X 图片池中 `origin_titles` 命中的同作品图，不跨期、不联网、不伪造 URL；B站图片仍不进图片栏。

### B.7 栏目顺序

保留现有「新作 / 作品情报」两栏，不再让品牌大单元按 rank 插在作品大单元之前：`section_sort_key()` 增加 `column == MOVEMENT` 作为第二排序键。品牌动向不另起第五栏，避免牵动 `config.py` 的 3/4 栏约束、编辑器位置映射与 parity 校验。

---

## C. 测试报告

- `python -m pytest -q tests/` → **782 passed / 8622 subtests**（新增 11 条内容编排回归，另改 1 条栏目顺序断言）。
- `python -m weekly.cli build --since 2026-11-21 --until 2026-11-28` → 成功。
- `python -m weekly.cli check` → **OK**（守恒 / 隔离 / 版式 / 事实 / 分流 / JS parity 全过）。

真实案例覆盖：

| 案例 | 结果 |
| --- | --- |
| A ゆずソフト抱枕套 | 2 条并 1 条，保留 11月30日、第四弹、23时59分、完全受注生产与 2 个来源 |
| B ワンナイトアフター | 预约/倒计时/发售日 4 条并 1 条（含 7 个来源与「优惠券」）；「本日发售 + 实体中止」「门店发售」独立保留 |
| C 不同角色店面活动 | 签名含日期/对象/批次，不同日期不合并；回归测试覆盖 |
| D 过期直播预告 | 「预告11月28日20时…」→「曾预告…」，未写成已举行 |
| E 智代アフター21周年 | 归为 `history / keep`，不删、不改年数 |
| F 普通生日祝贺 | 仍由生日默认勾删处理，原始记录与来源保留 |
| G 虚妄爱丽丝 | 生日前缀剥离，生日不再进作品条目；VISUAL ARTS 与 StuartRiki 的独立事实保留，制作完成与发售未写成同一事件 |
| H 多语言 PC 游戏缺图 | 输出逐部缺图清单；本期 60 部强制配图作品中 12 部有图，48 部列出原因 |
| I 主机端游戏 | 不强制配图，未误判异常 |
| J 同一游戏图片过多 | 单游戏上限 3 张；『養花師』9→3、『ワンナイトアフター』6→3、『小金井荘』5→3 |
| K 栏目顺序 | 作品大单元先于品牌大单元，无重复收录 |

---

## D. 优化前后对比（同一窗口 11/21–11/28）

| 指标 | 优化前 | 优化后 |
| --- | --- | --- |
| 原始记录 / 去重后 | 607 / 583 | 607 / **572** |
| admit / review / drop | 443 / 114 / 26 | **428 / 119 / 25** |
| 事件合并组 / 被并记录 | 0 / 0 | **9 组 / 11 条** |
| 合并新增事实 | 0 | **4** |
| 最终条目（正文 `- ` 行） | 393 | **385** |
| 新作 / 作品情报 | 126 / 267 | **119 / 266** |
| 正本图片总数 | 64 | **49** |
| 单游戏最多图片 | 9 | **3** |
| 跨作品/生日混写标记 | 无 | **85 条 review 标记** |
| 时态改写 | 无 | **1 条**（かぎコメ直播预告） |
| 过期贩售 | 删 8 / 保 2（历史基线）；本期删 5 / 保 5 | 删 5 / 保 5，部分过期无未来发售进 review |
| 栏目顺序 | 品牌大单元与作品大单元混排 | **作品大单元在前** |

条目减少主要来自 11 条同事件重复宣传合并，不是删事实：合并保留 4 条独有新增事实和全部来源；review 从 114 增至 119，是「部分过期无未来发售」与归属不明内容的显式待审队列。

---

## E. 实际周报预览

- 纯文字 Markdown：`weekly/out/weekly.md`
- 带图 HTML：`weekly/out/weekly.html`
- 正本 JSON：`data/weekly/vol_003_1/report.json`（按用户约定覆盖试用版）
- 证据：`weekly/out/evidence/event-merges.json`、`purity.json`、`temporal.json`、`weekly/out/image-coverage.json`

示例（均可在上述文件核对）：

- 多次宣传合并：`#### 『ライムライト・レモネードジャム』` 下仅 1 条，含「第四弹 / 23时59分 / 完全受注生产 / 11月30日」。
- 作品消息纯度：`#### 『虚妄爱丽丝-岐梦重缘-』` 下不再出现「给黑泽真希过生日」。
- 过期但有价值：`曾预告11月28日20时的直播，并公开 staff 评论栏目「かぎコメ」新一篇`。
- 图片限量：同一游戏最多 3 张，角色优先级写入 `image-preview-data.json:eligible[].image_role`。
- 栏目顺序：`## 新作` 在前，`## 作品情报` 在后；作品情报栏内作品大单元先于 `#### 品牌动向`。

---

## F. 未解决问题

1. **语义去重仍是确定性签名**：不读语义，只认事件类型/对象/批次/日期。换种说法但无共同对象或日期的重复宣传不会自动合并。
2. **48 部强制配图作品仍缺图**：本期 X 图片池没有对应 `origin_titles`；B站图片因无 `/photo/1` 入口仍排除。跨期复用和官网抓取按“避免耦合 / 不伪造 URL”原则未做。
3. **图片角色来自文本启发式**：没有图像内容识别，主视觉/角色/Logo 的判断依赖推文文字；判不出统一记 `gameplay`，可能低估纯促销图。
4. **85 条跨作品标记仅进 review**：没有自动拆分事实，避免误删；需要人工在筛选页裁决。
5. **栏目顺序按最小改动解释**：未新增独立「游戏作品 / 品牌动向」两个展示栏，而是在现有「新作 / 作品情报」两栏内让作品大单元先于品牌大单元。若你要的是字面第五栏，需要另行确认并放宽 `config.py` 的 3/4 栏约束。
6. **部分过期来源保守进 review**：如 Triangle 抱枕受注 + 同日节目，避免把仍有信息的来源整条删掉；需人工判断是否保留节目事实。
