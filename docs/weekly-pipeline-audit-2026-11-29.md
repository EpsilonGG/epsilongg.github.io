# 周报系统全链路逆向审计与信息保真度报告

审计日期：2026-11-29　｜　审计对象：`C:/Users/lenovo/Desktop/github page work`　｜　样本：`data/weekly/vol_003/report.json`（窗口 2026-11-21 ~ 2026-11-28，JST）

**证据标记约定**：【已确认】= 代码/配置/真实数据直接支持（本报告绝大多数结论属于此类）；【高度可能】= 由调用关系推断，缺完整运行证据；【待验证】= 材料不足，需补充文件；【建议】= 改进方向。

**审计边界**：本次只读调查，未修改任何文件、配置、数据或运行流程。所有统计均由本地 JSON/JSONL 直接计算，未编造。

---

## 01. 项目全景概述

【已确认】当前"周报系统"不是一套独立的抓取—写作系统，而是**建立在日报产物之上的二次编译层**：

```
外部 X-Reader 仓库的 Nitter 抓取  →   agarose 风格的 JST 日切片  →  日报（LLM agent 写中文）
                                                                        ↓
                                        周报 = 聚合日报中文句子 + 原文 source_refs + B站行 → 规则筛选/分类 → Markdown/HTML
```

关键定位判断：

1. 【已确认】周报**没有自己的推文抓取器**。`weekly/corpus.py:19` 只认 `YYMMDD-g<N>` 期号，从 `data/daily/*-g*/report.json` 与 `out/clauses/<issue>.json` 取数（`weekly/corpus.py:80-126`）；B站数据是第二输入（`weekly/bilibili.py:392-445`）。
2. 【已确认】周报 Python 代码里**没有任何 LLM 调用**（`weekly/source_grounding.py:1`、`weekly/highlight.py:3-7` 明说"zero LLM"；全仓 grep 无 LLM API 端点）。中文句子由**本机 WorkBuddy 自动化（23:15，ID `2dd4cc0c…`）中的 agent**读 `scripts/daily/prompt.py` 生成的题面写 `out/<issue>/answer/all.json`，再 `daily apply` 合并进日报。
3. 【已确认】周报**不做翻译**，只做"机械组装 + 规则裁决 + 链接回填"。它保留的是日报 agent 已经写好的中文句子，原文日文/英文只存在 `out/clauses/` 与 `weekly/out/corpus.json` 的 `source_refs[].text` 中供规则取证，**不出现在最终稿件**。
4. 【已确认】所谓"筛选页/候选池"是**确定性规则引擎 + 可点按的 decisions.json**，不是人工编辑投票。`decisions.json:policy.human_confirmed = 0`。
5. 【已确认】仓库内存在多套未启用的平行实现，是审计时最容易误判的部分：

| 目录 | 状态 | 证据 |
|---|---|---|
| `weekly/`（根包） | **在用** | `weekly/cli.py:913-940` 入口；`data/weekly/vol_003/report.json:published_at=2026-11-29T01:24:28+00:00` |
| `.xreader/`（外部仓库 checkout） | **在用**（上游抓取） | `.xreader/.github/workflows/update-galgame.yml:85-97`；`main.py:255-293` |
| `scripts/trigger_fetch.py`, `daily_prepare.py`, `xreader_slice.py`, `daily_clauses.py` | **在用**（桥接） | `scripts/trigger_fetch.py:59-67,136-148`；`scripts/xreader_slice.py:81-120` |
| `scripts/gplus_*` | 在用，但只服务 `-gp` 日报，周报正则不匹配 | `weekly/corpus.py:19` 只匹配 `-g` |
| `scripts/weekly.py` + `scripts/weekly/` | **休眠**（自称未正式启用，拒绝 publish） | `scripts/weekly/__init__.py:1-9`；`scripts/weekly.py:120-125` |
| `scripts/weekly_material.py` | **休眠**（冻结快照不存在） | `data/period-sources/` 只有 `backfill-links.json` |
| `x-daily-weekly-pipeline/` | **休眠的独立原型**（自带 `.git`、仅 2 账号、fixture 数据） | `README.md:1-3`；`config/accounts.yaml`；全仓无跨仓 import |

【已确认】系统已经形成完整闭环（抓取 → 日报 → 周报 → 站点发布 → 校验），但**闭环的每一层都把上一层的信息压缩一次**：抓取层丢媒体（RSS 占 99.4%），日报层把日文压成一句中文，周报层把多源中文压进一个条目并去掉原文。这个"三级压缩"是后期周报信息密度与保真度的根本约束。

---

## 02. 项目目录与模块职责

### 2.1 实际参与周报的目录（精简树）

```
C:/Users/lenovo/Desktop/github page work/
├── .xreader/                         # 外部 X-Reader 仓库 checkout（上游抓取）
│   ├── .github/workflows/
│   │   ├── update.yml                # 声优日报账号定时抓取（workflow_dispatch）
│   │   └── update-galgame.yml        # Galgame 账号抓取，周报 X 数据的真正来源
│   ├── config/
│   │   ├── config.yaml               # 14 个 Nitter 实例、routes=[rss,html]、limit=20、retries=1
│   │   └── config.galgame.yaml       # 同上，data_dir=data-galgame
│   ├── providers/nitter.py           # 实例选择 / challenge 页识别 / RSS/HTML 路由
│   ├── parsers/nitter_rss.py         # RSS → RawTweet（只取 enclosure 媒体）
│   ├── parsers/nitter_html.py        # HTML → RawTweet（可取 stats/quote/reply/pinned/媒体）
│   ├── app/runner.py                 # provider×route 循环、去重、落盘、运行记录
│   ├── data/items/x.jsonl            # 声优标准化存储（45,035 条原始记录中大部分）
│   ├── data-galgame/items/x.jsonl    # Galgame 标准化存储
│   └── data*/accounts/*.jsonl        # 原始记录，保留 raw 字段
├── scripts/
│   ├── trigger_fetch.py              # 触发上游 Actions + git pull + 覆盖率校验
│   ├── sync_xreader_accounts.py      # src/config/daily-roster*.json → .xreader/accounts*.yaml
│   ├── daily_prepare.py              # 拉取全量存储并检查 JST 当日新鲜度
│   ├── xreader_slice.py              # 按 JST 日切片到 data/xreader/{voice,galgame}/
│   ├── daily_clauses.py              # 生成 out/clauses/<issue>.json（原文索引）
│   ├── daily/prompt.py               # 生成 out/<issue>/prompt/*.md（喂给 agent 的题面）
│   ├── daily/validate.py, apply.py   # 校验 agent 答案 / 合并进日报正本
│   ├── gplus_fetch.py, gplus_slice.py, gplus_digest.py   # -gp 专用（周报不消费）
│   └── bilibili_daily.py             # B站动态抓取 → data/bilibili/galgame/
├── data/
│   ├── xreader/galgame/<date>.jsonl  # 周报的 X 原始切片（JST 日期命名）
│   ├── bilibili/galgame/<date>.jsonl # 周报的 B站原始切片
│   ├── daily/<issue>/report.json     # 已发布日报（周报的文本来源）
│   ├── period-sources/backfill-links.json  # 历史补链（无正文）
│   └── glossary.json                 # 术语表（注入日报题面）
├── out/
│   ├── clauses/<issue>.json          # 分句索引：source_refs[].text 是唯一保真原文
│   └── <issue>/{prompt,answer}/      # 题面与 agent 答案（未入库的工作文件）
├── weekly/                           # 周报规则引擎（核心）
│   ├── cli.py                        # 命令入口：build/backfill-media/check/check-site/publish
│   ├── config.py                     # 规则加载/校验
│   ├── corpus.py                     # 读日报 + clauses → 候选池（corpus.json）
│   ├── bilibili.py                   # B站行归并/过期判定/摘要
│   ├── source_grounding.py           # 原文清洗：去 RT 前缀、去引用推、去 URL、压空白
│   ├── pipeline.py                   # 标注 → 预筛 → 分类 → 去重 → 分节 → 新作提升
│   ├── identity.py, titles.py, brackets.py, expiry.py, game_routing.py
│   ├── render.py, editor.py          # Markdown / 筛选页 HTML / 证据文件
│   ├── image_preview.py, media_backfill.py, draft_export.py
│   ├── publish.py                    # 生成 data/weekly/vol_XXX/report.json
│   ├── rules.json, brand_rules.json  # 规则真源
│   └── out/                          # 全部中间产物与证据（见 §6.6）
├── data/weekly/vol_00N/report.json   # 最终站点稿件
├── src/content/blog/                 # Astro 站点源（周报页面）
├── schemas/, tests/                  # JSON Schema、回归测试
└── docs/, README/reports/            # 说明文档（仅辅助证据）
```

### 2.2 各模块职责与输入输出

| 环节 | 文件/函数 | 输入 | 输出 | 是否改信息 |
|---|---|---|---|---|
| 账号同步 | `scripts/sync_xreader_accounts.py:82-114` | `src/config/daily-roster*.json` | `.xreader/accounts*.yaml` | 过滤 `active=false`、`source=bilibili` |
| 抓取 | `.xreader/providers/nitter.py:81-135` | handle + 14 实例 | RSS/HTML 响应 | challenge 页拒绝 |
| 解析 | `.xreader/parsers/nitter_rss.py`, `nitter_html.py` | 响应正文 | RawTweet（23 字段） | RSS 丢 media/stats/quote/reply |
| 标准化 | `.xreader/normalizers/x.py:48-118` | RawTweet | NormalizedItem（含 `metadata`） | 丢 `raw` 证据字段 |
| 切片 | `scripts/xreader_slice.py:81-120` | items/x.jsonl | `data/xreader/galgame/<JST日>.jsonl` | 原样拷贝，按 JST 分组 |
| 分句索引 | `scripts/daily_clauses.py:221-250,346-447` | 切片 + 日报 people/sources | `out/clauses/<issue>.json` | **丢 `quoted_text`**，只留 `quoted_tweet_id` |
| 题面生成 | `scripts/daily/prompt.py:246-248,421-526` | 日报骨架 + clauses + glossary | `prompt/*.md`（喂 agent） | 原文按账号分组展示 |
| agent 写稿 | 自动化 `2dd4cc0c…`（仓库外） | 题面 md | `answer/all.json` | **日文 → 中文，一句概括多条** |
| 合并日报 | `scripts/daily/apply.py:136-193` | answer + 日报骨架 | `data/daily/<issue>/report.json` | 只保留中文句子 + source keys |
| 语料构建 | `weekly/corpus.py:72-219` | 日报 + clauses + B站 | `weekly/out/corpus.json` | 生成 candidates/context |
| 规则引擎 | `weekly/pipeline.py:825-921` | corpus + rules | records/evidence | 标注、丢弃、改栏、并组 |
| 渲染 | `weekly/render.py:438-490` | result | draft.md, evidence/*.json | 证据文本截断至 160/220/180 字 |
| 发布 | `weekly/publish.py:183-220` | weekly.md + decisions | `data/weekly/vol_003/report.json` | 剥栏目、插图、写 content_html |

---

## 03. 完整数据流转图（按实际调用链）

```
[EpsilonGG/X-Reader 外部仓库]
 X 账号(handle)  ──trigger_fetch.py:59-67──▶ GitHub Actions update-galgame.yml
   │
   ▼
 NitterProvider._preferred 实例轮转  (.xreader/providers/nitter.py:81-135)
   │  14 实例；challenge 页(Regex)拒绝；404 短路；HTTP retry=1
   ▼
 route=rss（首选，44,749/45,035=99.4%）  ──失败/空──▶ route=html（286 条）
   │  RSS: link/guid/title/description/pubDate/enclosure
   │  HTML: timeline-item/tweet-content/quote/stats/media
   ▼
 RawTweet（.xreader/data*/accounts/*.jsonl，23 字段 + raw）
   ▼ normalizers/x.py
 NormalizedItem（data*/items/x.jsonl，metadata{} 含 is_retweet/quote/stats）
   ▼ xreader_slice.py:81-120（按 published_at.astimezone(JST).date()）
 data/xreader/galgame/<JST-date>.jsonl   （X 数据）
 data/bilibili/galgame/<date>.jsonl      （B站并行数据源）
   │
   ├──▶ daily build → source_refs 索引（scripts/daily_clauses.py）
   │        ※ 此处丢 quoted_text，只保留 quoted_tweet_id
   ▼
 out/<issue>/prompt/*.md  （日文原文 + source key + glossary）
   ▼ 【仓库外】23:15 WorkBuddy agent 写 answer/all.json
   ▼ daily validate + apply → data/daily/<issue>/report.json（中文句子 + sources）
   │
   ▼ weekly/corpus.py:72-219
 weekly/out/corpus.json { source_refs:857, candidates:1063, daily_rows:224 }
   ▼ weekly/bilibili.py（170 行 → 82 行 B站条目）
   ▼ weekly/pipeline.py
   ├─ annotate()        ：生日/过期/实质词/强制栏目
   ├─ prefilter()       ：drop_if / keep_if / 类目白名单 → admit/review/drop
   ├─ classify()        ：作品情报/品牌动向/业界动向 + 强制改写
   ├─ dedupe_records()  ：content_group(原文归一化) + identical_text(中文句)
   ├─ game_routing      ：整游戏提升为「新作」
   └─ build_sections()  ：380 条 → 130 节 / 232 游戏组
   ▼ render.py → draft.md / draft-selected.md / evidence/*.json / decisions.json
   ▼ draft_export.py → weekly.md（论坛版）→ public_markdown() 剥格式
   ▼ publish.py → data/weekly/vol_003/report.json
   ▼ .github/workflows/deploy.yml → Astro 构建 → GitHub Pages
```

**分流点说明**：

- 【已确认】B站行有**独立通道**：`weekly/bilibili.py:392-445` 在 corpus 之后附加 `bilibili_refs`，最终用 `weekly/bilibili.py:537-542` 预置 `column`，**不经过 X 侧的 prefilter 裁决**（案例 6A 实证）。
- 【已确认】`highlights`/`interactions` 走 `feeds`（59 条），只进筛选页，**永不进最终周报**（`weekly/pipeline.py:846`、`weekly/render.py:77-102`）。
- 【已确认】`review`（119 条）与 `drop`（25 条）只写在 `records.json`/`material.md`，不进 `filter-data.json`，因此筛选页无法恢复（`weekly/pipeline.py:842-847`）。

---

## 04. 原始推文数据格式

### 4.1 真实存档结构：`.xreader/data*/accounts/*.jsonl`（RawTweet）

【已确认】全仓 45,035 条记录**恰好 23 个顶层键**（`domain/models/tweet.py:91-117`）。

| 字段 | 类型 | 来源 | 必需 | 用途 | 后续是否保留 | 可能丢失 |
|---|---|---|---|---|---|---|
| `tweet_id` | str | link/guid `/status/(\d+)` | 是 | 唯一 ID | → `item_id` | 低 |
| `account` | str | 抓取账号 handle | 是 | 归属 | → `metadata.account` | 见 §4.4 归属漂移 |
| `url` | str | 规范化 x.com 链接 | 是 | 溯源 | → `canonical_url` | 无 |
| `text` | str | RSS description / HTML tweet-content | 是 | 正文 | → `content` | **URL/引用尾随被剥** |
| `created_at` | str\|null | pubDate / date title | 是 | 时间 | → `published_at`（UTC） | 无 |
| `created_at_raw` | str | 源串 | 是 | 证据 | → `published_at_raw` | 标准化后消失 |
| `author_username` | str | permalink / a.username | 是 | 原作者 | → `publisher` | RSS 常为抓取账号 |
| `author_name` | str | title 前缀 / a.fullname | 是 | 显示名 | → `metadata.author_name` | 见 §4.4 |
| `is_retweet` | bool | RT by @ / retweet-header | 是 | 转推标记 | → `metadata.is_retweet` | RSS 旧数据常 false |
| `retweeted_by` | str\|null | 同上 | 是 | 转推者 | → `metadata.retweeted_by` | 值可能错 |
| `is_reply` | bool | HTML `div.replying-to` | 是 | 回复标记 | → `metadata.is_reply` | **RSS 恒 false** |
| `reply_to` | str\|null | HTML 回复锚 | 是 | 回复对象 | → `metadata.reply_to` | RSS 恒 null |
| `is_quote` | bool | HTML `div.quote` | 是 | 引用标记 | → `metadata.is_quote` | **RSS 恒 false** |
| `quoted_tweet_id` | str\|null | HTML quote link | 是 | 引用 ID | → `metadata.quoted_tweet_id` | → clauses 时保留 |
| `quoted_author` | str\|null | HTML quote a.username | 是 | 引用作者 | → `metadata.quoted_author` | **clauses 丢弃** |
| `quoted_text` | str\|null | HTML quote-text | 是 | 引用正文 | → `metadata.quoted_text` | **clauses 丢弃** |
| `is_pinned` | bool | HTML `div.pinned` | 是 | 置顶 | → `metadata.is_pinned` | RSS 恒 false |
| `media` | list[obj] | enclosure / 附件 | 是 | 图片视频 | → `media[]` | **RSS 几乎恒空** |
| `stats` | object | HTML tweet-stat | 是 | 互动数据 | → `metadata.stats` | **RSS 四项全 null** |
| `provider` | str | runner 打戳 | 是 | 来源 | → `metadata.provider` | 无 |
| `route` | str | runner 打戳 | 是 | rss/html | → `metadata.route` | 无 |
| `fetched_at` | str | 抓取时刻 UTC | 是 | 诊断 | → `fetched_at` | 切片后消失 |
| `raw` | object | 未解析响应片段 | 是 | 证据 | **normalize 时丢弃** | 只在 accounts/ 留存 |

真实样本（HTML 路由，`mmegumu`，`2120050129608868299`）：`stats={"replies":19,"retweets":null,"likes":30227,"views":1696299}`，`is_retweet=true`，`author_username="ming_92815"`，`retweeted_by="森野めぐむ🐈🌈"`；RSS 路由样本（`adahemas`，`2125605583999123580`）`media=[]`、`stats` 四项 null。

### 4.2 标准化存储：`.xreader/data*/items/x.jsonl`

【已确认】归一化后 `raw` 被丢弃；新增 `identity_key`（`x:<id>`）、`published_precision`、`title`。真实记录（Galgame）：

```json
{"identity_key":"x:2123433014139170874","source_id":"x","item_id":"2123433014139170874",
 "title":null,"content":"うおー！転まお２発売おめでとうございますー！",
 "publisher":"c2tiduru","canonical_url":"https://x.com/c2tiduru/status/2123433014139170874",
 "published_at":"2026-11-19T15:07:36+00:00","published_at_raw":"Thu, 19 Nov 2026 15:07:36 GMT",
 "published_precision":"second","fetched_at":"2026-11-20T13:24:25.715604+00:00",
 "media":[],"metadata":{"account":"KUMANOMISoft","author_name":"RT @c2tiduru (by @KUMANOMISoft)",
 "is_retweet":false,"retweeted_by":null,"is_reply":false,"reply_to":null,
 "is_quote":false,"quoted_tweet_id":null,"quoted_author":null,"quoted_text":null,
 "is_pinned":false,"stats":{"replies":null,"retweets":null,"likes":null,"views":null},
 "provider":"nitter","route":"rss"}}
```

### 4.3 明确不存在的字段（禁止脑补）

【已确认】任何层的 X 记录都没有：`lang`、`possibly_sensitive`、`source`、`user{}`、`entities{}`、顶层 `favorite_count/retweet_count/view_count`、`quoted_status`、`in_reply_to_*`、顶层 `video`、顶层 `pinned`。视频只作为 `media[].type="video"` 出现（全量 16 条）；GIF 代码支持但存档中 0 条。B站记录另有 `metadata.uid/dynamic_type/tag` 与有值的 `stats`。

### 4.4  RSS / HTML 能力对照表

| 能力 | RSS（99.4% 实际占比） | HTML（0.6%） | 统一到 RawTweet？ |
|---|---|---|---|
| 正文 | description，`<br>`→换行、剥标签、HTML unescape | `div.tweet-content` | 是 |
| 作者 handle | 从 permalink 提取 | `a.username` | 是 |
| 显示名 | title 前缀，**常为 `RT @orig` 伪名** | `a.fullname` | 是（但值不可靠） |
| 转推 | `^RT by @handle:` → `is_retweet=true` | `div.retweet-header` | 部分：旧数据 inline `RT @` 仍 false |
| 引用推 | **不支持**（parser 明说） | 完整 `quoted_*` 三字段 | 否 → 引用推事实丢失 |
| 回复关系 | **不支持** | `reply_to` | 否 |
| 置顶 | **不支持** | `is_pinned` | 否 |
| 媒体 | 仅 `<enclosure>` | 图片/GIF/视频+缩略图 | 是，但 RSS 几乎空 |
| 互动数据 | **全 null** | replies/likes/views（retweets 常 null） | 是，但无值 |
| 话题标签/提及 | 不结构化，留在正文 | 不结构化 | 否 |
| 链接卡片 | 无 | 只进 `raw.card`，不进模型 | 否 |

【已确认】同一条推文走 RSS 与 HTML 会得到**不一致**的数据；没有跨格式合并逻辑。runner 第一条非空 route 即返回，因此 HTML 永远只是 RSS 失败时的兜底。

---

## 05. 抓取与数据获取策略

### 5.1 账号配置

【已确认】声优日报 252 个账号（`src/config/daily-roster.json`），Galgame 206 个（`daily-roster-galgame.json`）；同步到 `.xreader/accounts.yaml`（250 条）与 `accounts.galgame.yaml`（205 条）时只保留 `active != false` 且 `source` 为 x/缺省的账号（`scripts/sync_xreader_accounts.py:46-49,82-114`）。B站号（63 个）由 `bilibili_daily.py` 单独抓，不进 X-Reader。

【已确认】**没有单账号差异化抓取规则**：YAML 每条只有 `username`，account 模型只有 `username`/`enabled`（`.xreader/domain/models/account.py:10-20`）。下游日报层有 `filter.drop_kinds`/`drop_if`（如 `Moepedia_net` 丢 repost），但那是清洗层不是抓取层。

### 5.2 实例选择与健康判定

【已确认】14 个 Nitter 实例按固定顺序配置（`.xreader/config/config.yaml:43-59`；注释写"13"属过期）。机制（`providers/nitter.py:81-135`）：

1. 本次运行中曾成功的实例 `_preferred` 提到队首，且**不按账号重置** → 一个好实例惠及后续账号。
2. 逐实例请求；`ProviderError` 记录原因后继续；**HTTP 404 立即 break**（账号不存在）。
3. `_looks_like_payload()` 用正则识别反爬页（`making sure you're not a bot`、`anubis`、`cf-browser-verification` 等），并要求 RSS 有 `<rss`/`<channel`、HTML 有 `class="timeline`/`timeline-item`。**200 的挑战页被判实例失败**，这一步做得对。
4. 第一个"看起来像 payload"的实例获胜。

【已确认】**但 HTTP 200 + 合法 RSS 壳 + 0 条 `<item>` 被判成功**：payload 校验只看外壳，不要求条目。runner 把该 route 记为 `empty` 并尝试下一 route；若所有 route 都 empty，单元状态 `no_tweets` 被 `AccountOutcome.healthy` 视为健康（`.xreader/app/runner.py:693-699,783-789`）。真实运行日志 `.xreader/data/runs/2026-11-07.jsonl`：`POISON_EX1992` 两个 `attempt.status="empty"`、`error_kind=null`。声优库有 84 个 `no_tweets`、107 个 `attempt:empty`。**这是"抓取成功但零数据"静默通过的典型缺口。**

### 5.3 重试、失败、日志

【已确认】`timeout=20`、`retries=1`、指数退避 1s/2s；400/401/403/404/410/451 不重试，408/425/429/5xx 重试（`.xreader/infrastructure/http/client.py:39-109`）。每个 attempt 记录 provider/route/status/error_kind/url/duration_ms 到 `.xreader/data*/runs/<UTC日>.jsonl`；`store_raw_response: on_error` 保留失败响应体（如 `raw/AQUAPLUS_JP/20261108T112729Z__nitter__rss.xml`）。CI 中失败单元出 `::warning::` 而非 job 失败。真实失败例：`.xreader/data-galgame/runs/2026-11-11.jsonl` 的 `Moepedia_net`，14/14 实例全败（403/429/挑战页）。

【已确认】第二 provider `xtf`（search 接口）只在 `import xtf` 成功时注册；`requirements.txt` 无此包，本地 import 失败，因此实际几乎总是只有 Nitter 一家。【待验证】CI 是否预装 `xtf`，需查 Actions 安装日志。

### 5.4 抓取限制与补抓

【已确认】`fetch.limit=20` 每账号（`.xreader/config/config.yaml:117`；`runner.py:668-687` 按发布时间倒序截断），无真正分页。数据按 JST 日切片、保留 40 天（`scripts/xreader_slice.py:58-63`）。历史补抓受限于：40 天外的正文只在 `.xreader` 全量库；`data/period-sources/backfill-links.json` 只有 URL/作者/时间/RT 标记，**无正文**（`scripts/weekly_material.py:26-29`）。时间窗用 JST，存储时间用 UTC（`+00:00`），换算明确。

---

## 06. 清洗、筛选、去重和排序规则

### 6.1 清洗（`weekly/source_grounding.py:49-58`，逐行）

```python
def primary_text(ref):
    text = str((ref or {}).get("text") or "")        # 只读 text，不读作者/时间/RT 标记
    for pat in (_QUOTE_SEP, _QUOTE_AUTHOR):          # — https:// 与 ***(@handle) 行
        m = pat.search(text)
        if m: text = text[:m.start()]                 # 硬截断，引用正文全丢
    text = _RT_PREFIX.sub("", text)                   # ^RT @handle:
    text = _URL.sub(" ", text)                        # https?://\S+ → 空格
    return " ".join(text.split())                     # 所有空白压成单空格
```

【已确认】**没有** HTML unescape（唯一的 `_unescape()` 用于品牌名，`pipeline.py:448-456`）、没有语言过滤、没有互动数门槛、没有全文截断（截断只在证据 160 字、material 220/180 字、B站摘要 150 字）。Emoji 保留在正文，只在标题候选判定中被排除（`source_grounding.py:46,72`）。

【已确认】`_QUOTE_AUTHOR` 会在**任意**前 100 字含 `(@handle)` 的行处截断，不只针对真正的引用推——普通正文提到某人 handle 也会把后半段切掉。

### 6.2 时间筛选

【已确认】`--last-days N`：end = JST 昨天，start = end-(N-1)，含边界（`weekly/corpus.py:82-88`）；`--since/--until` 同样含边界。`window` 字段写的是**实际有期号的首末日**，不写缺口。vol_003 的 8 天窗口来自显式 `--since 2026-11-21 --until 2026-11-28`（`.workbuddy/memory/2026-11-29.md:19-21`），不是默认 7 天。

【已确认】过期贩售判定用**宿主机本地 `date.today()`**（`weekly/pipeline.py:193`、`bilibili.py:402`、`game_routing.py:47`），与窗口的 JST 不一致，跨日边界可能差一天。

### 6.3 去重

【已确认】两级，且都在**记录层**而非源层：

1. `content_groups()`（`pipeline.py:49-70`）：按 `_norm_text(ref["text"])`（去空白的**原始** source_refs 文本，不是 `origin_text`）分桶。URL、RT 前缀、引用尾随都影响分组。
2. `dedupe_records()`（`pipeline.py:130-169`）：键 A = `tuple(sorted(内容组ID集合))`，键 B = `_norm_text(中文句子)`；保留 `_newest()`（期号、最大源时间、rid），把输家的全部 source keys 并入赢家 `source_index_all`。

【已确认】不用 `identity_key`/tweet ID 作去重键。跨账号同文会合并（真实组 `cg0446`：某幻觉类同文的原推与 HOOKSOFT 转推）；跨周不合并（只取窗口内 refs）。实测：846 个内容组、11 个重复组、24 条记录被合并（全部 stage=`content_group`，`identical_text` 0 条），原始 607 → 583。

### 6.4 内容筛选规则表（全部实际生效者）

| 规则 | 定义位置 | 触发 | 动作 | 记原因 | 可恢复 | 误杀风险 |
|---|---|---|---|---|---|---|
| `prefilter.apply_to` | `rules.json:23-28` | 类目 ∈ info/creator/other | 进 drop/keep 池；manufacturer 直接 admit | 是 | 否 | **厂商号广告帖绕过广告过滤**（实测 319 条 admit） |
| `prefilter.drop_if` | `rules.json:29-59`，30 正则 | 命中证据文本 | drop | 是（前 3 条） | 否 | `抽奖`/`グッズ`/`特典`/`\bOFF\b` 过宽 |
| `prefilter.keep_if` | `rules.json:60-105`，44 正则 | 命中且无 drop | admit | 是 | 否 | `周年/海外/翻译` 可放行非新闻 |
| 未命中且非 manufacturer | `pipeline.py:267` | 默认 | **review** | 是 | **否**（不进筛选页） | 119 条静默出局 |
| `birthday` | `rules.json:133-150` | 生日词 | admit 但 `default_deleted` | 是 | 是（点击恢复） | 与实质新闻合并时豁免失效（案例 6C） |
| `substantive` | `rules.json:108-131` | 发售/更新/特典词 | 生日豁免 | 是 | 间接 | 不含"延长/加长"等词 |
| `column_forced` / `yield` | `rules.json:152-204` | 通贩/店特/ドラマCD 等 | 强制改栏 | 是 | 否 | 首个匹配优先；位置判断脆弱 |
| `no_subject` | `rules.json:206-219` | 观后感句式且无实质 | default_deleted | 是 | 是 | 真评论被藏 |
| `bare_title` | `rules.json:221-245` | 作品名原文直现 | 认定作品 | 是 | 否 | 15 条 |
| `default_excluded` | `rules.json:247-255` | 未标注作品/品牌 | default_deleted | 是 | 是 | 真新闻被藏 |
| `title_merge` | `rules.json:296-327` | 别名表 | 合并显示名 | title-groups.json | 否 | 5 字自动合并默认关 |
| `game_routing` | `rules.json:507-554` | 信号/否定/日期 | 整游戏升「新作」 | preview | 否 | 影片不算、汉化决定算 |
| `never_new_publishers` | `rules.json:585-590` | B站发布者名归一命中 | 强制落作品情报 | never_new 标记 | 否 | 18 条命中 |
| `expiry` | `rules.json:594-602` | 结束日+截止词+已过 | drop | 是（但**未落盘**） | 否 | 8 条删、2 条留 |
| `disabled_display_columns` | `rules.json:565-568` | 发布时 | 剥「业界动向」 | 发布日志 | 否 | 3 条记录永不公开 |
| `merchandise_advice` | `rules.json:604-619` | **从未执行** | — | — | — | 明示 advisory |
| `title_min_len`, `max_items_per_unit` | `rules.json:572-573` | **从未读取** | — | — | — | 配置漂移 |

【已确认】无语言过滤、无互动数门槛、无 LLM 判断过滤、无关键词黑名单之外的语义判断。

### 6.5 分类与排序

【已确认】证据层 3 类（`作品情报`/`品牌动向`/`业界动向`），展示层 4 类（多一个「新作」）。`classify()`（`pipeline.py:278-412`）从**中文句子**用 `FIND_RE` 找作品名（『』/《》 优先于「」），用原文标题修补被截断的中文标题（仅子串匹配，7 条 `source_conflict` 保留中文），基础栏目 = 有作品无运营词 → 作品情报；有作品+运营词/品牌信号 → 品牌动向；否则业界动向；`forced_column` 可覆盖。一条只有一个 `column`。账号类目**不参与**分类（`cli.py:326-331` 有断言）。

【已确认】排序：`(标题归一 rank, official-first, 期号, key)`（`pipeline.py:762-764`）；节序 `(is_industry, tier, -条目数, label)`（`pipeline.py:774-800`）。`decisions.json` 是确定性生成（`human_confirmed=0`），不是人工编辑。互动数据、LLM 都不参与排序。

### 6.6 证据文件与损耗统计

【已确认】真实统计（本次复核一致）：

| 阶段 | 数量 | 相比上一阶段 | 原因 | 证据文件 |
|---|---:|---:|---|---|
| X 原始切片（8 天） | 3,455 | — | — | `data/xreader/galgame/2026-11-{21..28}.jsonl` |
| 不同 `x:` source keys（8 期） | 748 | −2,707 | 只留下日报实际引用的推文 | `out/clauses/26{1121..1128}-g.json` |
| corpus source_refs（含 B站） | 857 | +109 | 并入 B站引用 | `weekly/out/corpus.json` |
| clause 候选 | 1,063 | — | 一部分推文生成多候选 | `corpus.json:stats.candidates` |
| 日报行（work/highlight/interaction） | 224（144/55/25） | — | — | `corpus.json:stats.daily_rows_by_origin` |
| 进入 pipeline 的记录 | 607 | — | 候选+日报行按 context 归组 | `manifest.json:stats.raw_records` |
| 去重后 | 583 | −24 | 内容组重复 | `evidence/dedupe.json` |
| 预筛 admit/review/drop | 439 / 119 / 25 | −144 出列 | drop_if / 未命中 | `evidence/prefilter.json` |
| 分类后（作品/品牌/业界） | 306 / 130 / 3 | — | 首栏数 | `manifest.json:stats.columns` |
| 节内条目（默认排除前） | 380 | — | 130 节 / 232 游戏组 | `manifest.json:stats.items` |
| 默认删除 | 67 | −67 | 生日词/未标注作品 | `decisions.json:deleted_items` |
| X 侧保留 | 313 | — | 380−67 | 实算 |
| B站行 → 展示行 | 170 → 82 | −88 | 过期/归并/认亲 | `corpus.json:stats.bilibili_rows` |
| **最终周报条目** | **395** | — | 313+82 | `report.json:stats.items` |
| 带 `[原文]` 的行 | 313 | — | X 侧每条必有 | 实算 markdown |
| 图片（仅 HTML） | 64 | — | markdown 中 0 张 `![` | `report.json:stats.images` |

【已确认】**没有**"逐阶段 source key 数量"的现成文件——`prefilter.json` 统计的是**记录**不是源；857→607 也不是去重，而是从 clause 候选与日报行重组。要精确统计源损耗，需新增每阶段 source-index 快照（现存文件不足以给出）。

---

## 07. 数据损耗分析（结论）

【已确认】损耗是**逐层累积且不可完全回退**的：

1. **抓取层**：RSS 占 99.4% → `media`/`stats`/`quoted_*`/`reply_to`/`is_pinned` 几乎恒空。即使原推有图，周报语料里也看不到，只能靠事后 vxtwitter 回填 URL。
2. **索引层**：`scripts/daily_clauses.py:238-250` 只带 `quoted_tweet_id`，**丢 `quoted_text`/`quoted_author`**。窗口内 7 条 `is_quote=true` 的记录在 clause index 与 corpus 中**全部缺席**（本次逐条复核）。
3. **写稿层**：agent 把多条日文压成一句中文。典型：10 条 source keys 共用一条中文句子，`precision="row"`；55.0% 的行 clause 数与 source 数不等（`README/reports/05-…:268`）。哪条链接支持哪个分句无法机器验证。
4. **周报规则层**：119 条 `review`、25 条 `drop`、67 条 `default_deleted` 不进最终稿；其中 6C 案例把一条实质服务变更与生日祝福一起删掉。
5. **呈现层**：最终正文只有中文，不含原文；`markdown` 0 图片、`content_html` 64 图片；`业界动向` 3 条在发布时剥除。

【已确认】可恢复的部分：67 条 `default_deleted` 有 `decisions.json` 路径可点恢复；24 条去重输家的 source keys 保留在 `source_index_all` 与 `material.md`。**不可恢复的部分**：`review`/`drop` 在 UI 无入口、引用推正文、媒体在 RSS 阶段从未进入语料、中文句子压缩时丢失的限定语/日期/人名。

---

## 08. 摘要与翻译机制

### 8.1 是否有 LLM

【已确认】**Python 代码零 LLM 调用**。`scripts/daily/prompt.py:1-5`、`scripts/daily/build.py:1-11`、`scripts/daily_digest.py:12` 均明说脚本不碰模型；全仓 grep 只找到归档的 `archive/audio-translate/mt.py`（本地 Ollama，与周报无关）。生成者是自动化 `2dd4cc0c…`（FREQ=DAILY;BYHOUR=23;BYMINUTE=15）中的 WorkBuddy agent，写 `out/<issue>/answer/all.json`。

【待验证】自动化条目的完整 system prompt 不在仓库内（`.workbuddy/` 只有记忆笔记）；本报告对 agent 行为的描述来自生成的题面文件、文档与记忆，属于【已确认】的题面事实 + 【高度可能】的运行时推断。

### 8.2 摘要机制

【已确认】**按账号逐人摘要 + 全期 highlights/works/interactions**，不是按事件聚合，也不是逐条推文摘要。题面规则（`scripts/daily/prompt.py:63-118`，真实产物 `out/261128-g/prompt/all.md:7-54`）：

1. 简体中文；日文作品名 `『』`、曲名 `「」`、人名/品牌名按术语表原样保留；禁止日文助词/词尾。
2. 每句必须有来源 key，`sources` 至少一条；"日报是转述不是创作——补一句听起来合理的话是最容易犯也最致命的错"。
3. handle 必须来自本期 `handles` 列表。
4. `summary ≤70` 字，单人不超 60；highlights/works/interactions **不限条数**（2026-11-26 裁决）。注意 `schemas/generation.schema.json:10` 仍写 60，与题面 70 冲突，实际校验按 60。
5. 术语表注入：`data/glossary.json` 96 条，题面 `limit=80` 截断（`prompt.py:167-182,498-500`）；如"マスターアップ → 装盘完成（不要：大师升级）"。
6. 重复抑制：前两期头条/看点降权（`prompt.py:91-95`）。
7. 转推/引用措辞规则（rule 12）："A 转发了 B 的消息"而非 B 的原创；rule 13（2026-11-29 新增）：人名照材料写，不许按读音猜成名单相近者（因 `Ayumi.` 被写成歩サラ 的事故）。

【已确认】大题面按账号分片（`scripts/gplus_chunks.py` 用于 gplus；galgame 用 `prompt/chunks/` 子代理分片），合并后由主 agent 写 summary/works/看点/互动。`PROMPT_VERSION=11`（`scripts/daily/cache.py:22`，含变更日志）。

### 8.3 翻译机制

【已确认】**没有独立翻译阶段**：同一个 agent 直接读日文写中文，没有 `translate()`，日报 JSON 无 `origin_text`/`source_text` 字段。原文只留在题面与 clause index。术语表在**写前注入题面**，而非写后校验；`scripts/check_glossary.py` 只扫 `src/content/blog/`，日报/周报正文不做术语校验。

【已确认】事实限定类规则缺失：题面里**没有**明确要求保留否定、不确定性、时间关系、主谓关系；QA 也没有语义比对（见 §8.5）。这是翻译失真的制度性缺口。

典型失真（真实案例，见 §10）：

- 韩语推文被写成"用韩语发同一条活动"——**元描述而非翻译**，原句的"If you wake up and a strange girl is lying next to you…"完全未译。
- 英文 "Wishlist the game on Steam"（请求读者加愿望单）→ "开放Steam愿望单"（陈述已开放），主体与语气被改变。
- "게임 코드" → "游戏序号"（game code 应为游戏激活码/序号，此处尚可但偏硬）。
- 转推归属冲突：`x:2125790892758081726` 原始 `is_retweet=false`、`author_name="RT @k_a_n_a_u (by @HOOKSOFT)"`，clause 却写 `is_retweet=true`、`retweeted_by="jinan_sanzan"`，题面标 `@HOOKSOFT · repost`，最终链接指向 `k_a_n_a_u`——三套归属互不一致。

### 8.4 信息保真度的结构性风险

【已确认】

- `scripts/daily/apply.py:179-184` 把 `provenance.prompt_version` **硬编码为 1**，而已生成题面为 v10、当前代码为 v11 → 发布物无法追溯实际用了哪版题面。
- `weekly/out/corpus.json` 的候选 `precision="row"` 意味着一条中文句子继承整行 source keys，非逐句对齐。
- 周报不重新摘要：`pipeline.py:73-120` 把日报中文行整句搬到 `rec["text"]`，`render.py:167-185` 只加 `[原文N]` 尾巴。

### 8.5 QA 闸门实际校验什么

【已确认】

- `weekly check`（`weekly/cli.py:142-859`）：栏目结构、URL 白名单、无裸 URL/无 `x:` key 泄漏、B站数据守恒、dedupe/verdict 守恒、逐行文本与确定性期望值相等、**每行至少一个来源链接**、`node weekly/parity.js` 双出口逐字节一致。
- `scripts/check_weekly_publish.py:73-150`：报告 id/status/日期、描述长度 ≤70、必需字段、无内部标记、无禁用栏目、`content_html` 片段、`<img>` 有 `onerror` 且绝对 URL、`toc` 与 `<h2 id>` 对应。
- `scripts/daily/validate.py:99-173`：结构、日文漂移检测（`daily_lang.py:95-102`）、`bili_<uid>` 不得出现在叙述、每条有已知 source key、handle 合法。
- **以上全部是结构性/来源性校验，没有任何一项比较中文句子与日文原文的事实一致性**（否定、不确定性、日期、主体关系都不查）。唯一"语义相关"的检测是语言漂移，只判语言不判忠实度。

---

## 09. 周报组织与出稿格式

### 9.1 组织结构

【已确认】层级：`## 栏目 → ### [品牌](主页) → #### 『作品名』 → - 条目`。列顺序由 `rules.json:display_columns` 与 `render.py:237-274` 决定；本期只有 `## 新作` 与 `## 作品情报`（`业界动向` 被 `publish.disabled_display_columns` 剥除）。多账号同事件靠**日报中文句子本身合并**（agent 把多条写进一个 `people[].summary`），周报不主动做跨账号事件聚合。

【已确认】`highlight` 由 `weekly/highlight.py:3-12` 的确定性规则取第一栏最大游戏组，不是 LLM 摘要。`draft.md` 与 `draft-selected.md` 字节一致（SHA-256 均为 `93dffa7f…`），说明所谓"选择"在本期没有任何文本改动。

### 9.2 真实输出格式

【已确认】`data/weekly/vol_003/report.json` 顶层键：`schema_version, generator, issue, description, highlight, toc, columns, stats, policy, source_issues, markdown, content_html`。`issue.window = 2026-11-21 ~ 2026-11-28`，`stats = {source_issues:8, brands:144, items:395, images:64, raw_records:607}`。

markdown 真实节选（逐字）：

```markdown
## 新作

### [Key](https://x.com/key_official)

#### 『虚妄爱丽丝-岐梦重缘-』

- 给黑泽真希过生日，同时放出『虚妄爱丽丝 -岐梦重缘-』11月27日Steam发售 [原文1](https://www.bilibili.com/opus/1273177773586776065) …

#### 『虹彩都市』

- 公布『虹彩都市』Steam版发售决定，サマポケ新作装盘完成并定12月18日发售 [原文1](https://x.com/key_official/status/2126524050398949809) … [原文10](https://x.com/key_official/status/2126677495546044920)
```

B站行格式不同：`- [ALICESOFT公式](B站链接)：原文摘要…`（发布者行首链接，**没有** `[原文]` 尾）。

图片只在 `content_html`：`<a href="…/photo/1"><img src="https://pbs.twimg.com/media/…jpg" alt="首图" loading="lazy" onerror="…［图片暂不可用］…"></a>`（`weekly/draft_export.py:137-179,221-231`），规则限定 X 原推首图、每 `#### 作品` 组最多一张。

### 9.3 编辑质量判断

【已确认】这是一份**经过规则编辑的日报摘录合集**，不是传统意义的调查型新闻周报：

- 优点：每条必有来源链接；作品/品牌层级清晰；确定性强、可重放；B站与 X 分源可辨。
- 缺点：正文没有原文/译文对照；没有事件-level 导语或因果串联（highlight 只是规则取最大组）；一条挂 10 个 `[原文N]` 时读者无法判断哪条支撑哪个分句；图片只在 HTML、markdown 出口没有；节目效果/贺图/生放送等同质内容大量平铺（144 个品牌、395 条）。
- 【已确认】`weekly/out/decisions.json:policy.note` 明说"发布前无需人工确认"，即**没有真正的人工终审**。

---

## 10. 端到端案例追踪（6 条真实记录）

> 所有引文来自本地文件；"无产物"表示该 key 在对应文件中确实不存在（已逐条检索）。

### 案例 1：普通日文文字推文（无媒体）——`x:2124014639558295669`

| 环节 | 实际内容 |
|---|---|
| 原始抓取 | `data/xreader/galgame/2026-11-21.jsonl:150`：`sprite第4作『小金井荘と金色の揚羽蝶』オープニングムービー\n\n\n\n https://nitter.cf/t.co/7hirmmkY1I`；`media=[]`、stats 全 null、route=rss |
| 原始字段 | `is_retweet=false`，但 `author_name="RT @sprite_fairys (by @sprite_fairys)"`（伪 RT 标记） |
| 清洗结果 | clause 文本含展开的 `youtu.be` URL、完整声优cast、"15周年記念作品"及 11/26 发售日（与原始切片快照不同，无重抓产物） |
| 筛选结果 | `prefilter:r0023/r0529=admit`，前者理由"manufacturer 不过筛除池"；`classification:r0023` 列=作品情报 |
| 去重结果 | `cg0162`，单 key，未合并 |
| 摘要输入 | `out/261121-g/prompt/all.md:1375`：`- [x:2124014639558295669] @sprite_fairys · 2026-11-21T05:38:47+00:00 · post` |
| 摘要输出 | `answer/all.json:people[22]`："公开第4作『小金井荘と金色の揚羽蝶』OP视频，并为2027钢琴音乐会追加周边"（sources 2 条） |
| 翻译输出 | 同上（无独立翻译层）；声优名、发售日、平台、URL 全部丢失 |
| 最终周报 | markdown L47：`- 公开第4作『小金井荘と金色の揚羽蝶』OP视频，并为2027钢琴音乐会追加周边 [原文1](…15669) [原文2](…38910)` |
| 信息变化 | 原文事实（cast/日期/平台）→ 无；第二条来源的"2027 钢琴音乐会周边"已混入同一句，读者只能靠两条链接自行分辨 |

### 案例 2：带图片推文——`x:2126633667271512548`

| 环节 | 实际内容 |
|---|---|
| 原始抓取 | `data/xreader/galgame/2026-11-28.jsonl:273`：`【お知らせ】『Summer pockets Sunnyside Stories』マスターアップしました！🎉 2026年12月18日（金）の発売をお楽しみに！…#サマポケ`；`media=[]`（RSS 丢图） |
| 清洗结果 | clause 文本保留原文；URL 被缩链替换 |
| 筛选结果 | `r0475/r0591=admit`；`r0475` 被归到 `work=虹彩都市`（与 `source_work=SummerPockets` 不同但 `source_conflict=false`）；`r0591` 才是 `work=SummerpocketsSunnysideStories` |
| 去重结果 | `cg0326`，单 key |
| 摘要输出 | `answer:highlights[0]`："Key宣布『Summer pockets Sunnyside Stories』装盘完成，预定2026年12月18日发售。" |
| 媒体回填 | `weekly/out/media-sidecar.json`：`has_media=true`，图片 `HYNQ8RHboAERE3x.jpg`（vxtwitter 成功） |
| 最终周报 | markdown L13 为 10 源合并行，本 key 是 `[原文4]`；`content_html` 给该 `####` 组插入的图片是 `[原文1]` 的 `HYLuL0ebwAAEtbD.jpg`，**不是本条回填图**；markdown 0 图片 |
| 信息变化 | 🎉、预约链接、hashtag 丢失；回填图虽成功但被"每组首图"规则挤掉，**无日志说明该选择** |

### 案例 3：转推/引用推——两条对照

**3a. 伪 RT（进入周报）`x:2125790892758081726`**

- 原始：`author_name="RT @k_a_n_a_u (by @HOOKSOFT)"`、`is_retweet=false`、正文含 `— https://nitter.cf/AirVelo2026/status/2125605678874243438` 的引用尾（声优祝贺 AirVelocity 发售）。
- clause：`is_retweet=true`、`retweeted_by="jinan_sanzan"`（**与原始和 prompt 都不一致**）、`quote_of=…8743438`；引用正文被内联进 `text`。
- prompt：`out/261126-g/prompt/manufacturer.md:612` 标 `@HOOKSOFT · repost`，真实作者 `k_a_n_a_u` 未作为作者出现。
- 日报：`highlights[1]` 保留"HOOKSOFT 转发 AirVelocity 的发售公告，自家声优也发文祝贺"；但 `people[7]` 被压成"预告 SMEE 新作发售前夜生放送，并转发 AirVelocity 发售贺图"——**声优本人祝贺、CS版、三处商店链接全丢**。
- 周报：markdown L23 用 `people[7]` 的句子；`[原文1]` 指向 `k_a_n_a_u`（原始作者），署名却是 HOOKSOFT。

**3b. 真引用推（全程丢失）`x:2125926674336481527`**

- 原始：`data/xreader/galgame/2026-11-26.jsonl:494`，`is_quote=true`、`quoted_text="明日、11/27パッケージ版が発売だよ🎉🎉 要チェックですよーーー！🫵☺️❤️"`、`quoted_author="ringoxmatsuri"`，还带 video+thumbnail 与 `stats.likes=3/views=421`，`route=html`。
- clause index / prompt / answer / 日报 / corpus / evidence / 最终 markdown：**全部无产物**（本次逐文件检索确认）。窗口内 7 条 `is_quote=true` 记录全部如此。【高度可能】因 `route=html` 未进 clause 索引，但无明确规则文件说明。

### 案例 4：多账号同事件合并——`x:2124027579858633167` + `x:2124101569113440534`

| 环节 | 实际内容 |
|---|---|
| 原始 | A（FANDC_Staff）：展示『Canvas3』制服制作 POP 与等身大立牌；B（HANAMIYABI8）：11/21 初日感谢、次日继续。`media=[]`、stats null |
| 清洗 | clause 保留两条原文；B 的 `metadata.account="FANDC_Staff"`、`author_name="RT @HANAMIYABI8 (by @FANDC_Staff)"` |
| 摘要输入 | `out/261121-g/prompt/all.md:1062` 与 `:1153`，**B 被列在 @FANDC_Staff 名下** |
| 摘要输出 | `answer:people[17]`："在HANAMIYABI活动展示『Canvas3』制服制作POP与等身大立牌，活动为期两天"（2 sources） |
| 去重 | A→`cg0086`、B→`cg0765`，均未合并；合并发生在候选条目层 |
| 最终周报 | markdown L632 同上句 + `[原文1](FANDC_Staff/…8633167) [原文2](HANAMIYABI8/…3440534)` |
| 变化 | 两事实都在；"制服の作成風景"→"制服制作POP"；B 的感谢语、天气祝愿、引用案内链接丢失；B 的真实账号只在 URL 可见 |

### 案例 5：外语本地化——韩语 `x:2124813583737332165` + 英语 `x:2126137146146967614`

| 环节 | 实际内容 |
|---|---|
| 原始 KO | "눈을 떠보니 옆에 낯선 미소녀가 누워 있다니(숨 쉴 때마다 움직이는 가슴)… 이거 뭔가 잘못된 거 아니야?(;ﾟ∀ﾟ)💦 🎁이벤트에 참여하고 게임 코드 + DLsite 포인트 2,000P 추첨…" |
| 原始 EN | "2 weeks left to join our SEVEN DAYS: Strange Locked-Room Life giveaway… Each winner will receive: 1 Steam Key / 2,000 DLsite Points… Wishlist the game on Steam"；`author_name` 被误解析为首句 "2 weeks left to join our SEVEN DAYS" |
| 摘要输出 | KO："用韩语发同一条活动，抽游戏序号与DLsite 2000点"；EN："akaeroCore的新作抽奖还剩两周，奖品为Steam激活码与2000 DLsite积分，并开放Steam愿望单。" |
| 去重 | KO→`cg0755` 单 key；EN→`cg0056`，与 `x:2124907441607594220` 合并为 duplicate，最终行未挂被合并源的链接 |
| 最终周报 | L804 / L806 如上中文句 + 各自 `[原文]` |
| 变化 | 韩语正文**完全未翻译**，只写"用韩语发"；英语标题被压成"新作"（但 L806 被归在 `#### 『SEVENDAYS』` 下）；"Wishlist the game"→"开放Steam愿望单"改变动作主体 |

### 案例 6：被过滤/默认删除

**6A. drop 但绕过**：`bilibili:1273108205834076210`（多娜多娜上海快闪，正文含"即可参与抽奖！"）→ `prefilter:r0531=drop`，理由"宣传/广告词：抽奖"（`rules-snapshot.json:drop_if` 含字面量 `抽奖`）；但**最终 markdown L572 原样出现**该 B站行（含抽奖文案）。【已确认】B站通道不消费 X 侧 drop 裁决。

**6B. drop 生效**：`x:2124835381669708195`（FANZA 同人 10％OFF 促销）→ `r0143=drop`，理由"宣传/广告词：\bOFF\b"；题面里有该 key，但 answer、日报、周报全无产物。作品名、品牌 tag、12/20 截止日期全丢。

**6C. 生日规则误删实质新闻**：`w:Key::2026-11-23::e5e61975` 合并两条 B站源（尾道文弥生日 + 红烧天堂英文服异时层 EX 周期延长）→ `r0150=admit` 但 `birthday=true`、`substantive=false`（词表不含"延长"）→ `decisions.json:deleted_items[0]` → 最终稿无此句。9 张图片一并消失；《规则》写了 `birthday.exempt_if_substantive=true` 却未触发。

---

## 11. 主要问题与风险清单

> 【已确认】本次审计**未发现 P0**（没有单点导致周报无法生成或全局数据丢失）。最接近 P0 的两项列在 P1 首位。

### P1-1　引用推正文在索引层被系统性丢弃

1. **问题名称**：`quoted_text` 断链
2. **环节**：clause 索引（抓取后第一次结构化）
3. **表现**：窗口内 7 条 `is_quote=true` 的原始记录（含完整引用正文、视频、互动数）在 clause index、corpus、日报、周报中均无产物；另有一批伪 RT 的引用正文被内联后又被 `source_grounding.py:30-33` 截断
4. **证据**：`scripts/daily_clauses.py:238-250` 只写 `quoted_tweet_id`；`weekly/source_grounding.py:12,30-33,52-55`；案例 3b 逐文件检索
5. **原因**：索引器字段白名单遗漏 + 清洗器把 `— https://` 当截断标记
6. **影响**：引用推承载的事实（发售日、活动公告）完全不进周报
7. **信息损失**：整条推文（含被引用方原话）
8. **建议**：clause index 增 `quoted_text`/`quoted_author`；清洗时把引用正文作为独立字段而非硬截断
9. **优先级**：P1（最高）

### P1-2　翻译/摘要无语义保真校验，已出现实名误认与语气改写

1. **问题名称**：事实保真无闸门
2. **环节**：agent 写 `answer/all.json` → 日报 → 周报
3. **表现**：`Ayumi.` 被写成歩サラ（记忆已记录）；韩语推不翻译只写"用韩语发"；"Wishlist the game"→"开放Steam愿望单"
4. **证据**：`scripts/daily/prompt.py:66-117`（无否定/不确定性/时间关系规则）；`weekly/cli.py:770-798` 只校验逐行字符串相等；案例 5；`.workbuddy/memory/2026-11-29.md:8-13`
5. **原因**：QA 全是结构性校验；来源 key 只证明"有出处"不证明"译得对"
6. **影响**：读者可能把误认/推测当事实；周报无更正机制
7. **信息损失**：限定条件、否定、主体关系、专名身份
8. **建议**：题面增加保真条款；对高风险行做"中文句 ↔ 原文"抽检/双 agent 复核；把 prompt_version 写入发布物
9. **优先级**：P1（最高）

### P1-3　119 条 review / 25 条 drop 无恢复入口

1. **环节**：`weekly/pipeline.py:842-847`
2. **表现**：代码注释称未命中规则者"进候选池待人工"，但 `build_sections()` 只取 `admit`，`filter-data.json` 里无这些行，UI 无法点击恢复
3. **证据**：`pipeline.py:267,842-847`；`decisions.json` 键列表无 review/drop 项；实测 119+25 条
4. **原因**：裁决层与筛选页数据契约不一致
5. **影响**：约 25% 的记录静默出局
6. **损失**：中间地带内容（可能是真新闻）全部丢失
7. **建议**：把 review 行写入 `filter-data.json` 的独立区并允许 decisions 恢复
8. **优先级**：P1

### P1-4　`review`/`drop` 与 `default_deleted` 的合并误伤

1. **环节**：规则引擎（生日/过期/实质词）
2. **表现**：一条中文句子合并多条来源时，只要整句没命中实质词表，生日/未标注规则就把整条（含实质新闻）一起删
3. **证据**：案例 6C；`rules.json:133-150,108-131`；`classification:r0150.substantive=false`
4. **原因**：判定粒度是"记录/句子"，不是"来源"
5. **影响**：67 条默认删除中至少 1 条含实质服务变更
6. **建议**：按 source 逐条判定生日/实质，再决定是否整条隐藏
7. **优先级**：P1

### P1-5　RSS 主导导致媒体/互动/上下文字段近乎恒空；200+空结果被判健康

1. **环节**：抓取层
2. **表现**：RSS 44,749/45,035；`no_tweets` 被视为 healthy；84 个声优号、1 个 galgame 号出现 `no_tweets`
3. **证据**：`.xreader/providers/nitter.py:51-56,123-130`；`runner.py:693-699,783-789`；案例 2
4. **原因**：payload 校验只看外壳；route 短路
5. **影响**：图片靠事后回填、互动数不可用、引用/回复关系缺失、零数据号静默
6. **建议**：空 RSS 视为需换实例/告警；对有媒体价值的账号强制 HTML 或补一次 API
7. **优先级**：P1

### P1-6　归属信息在三层间互相矛盾

1. **环节**：raw → clause → prompt → 日报 → 周报
2. **表现**：同一条推文出现 3 套 `is_retweet`/`retweeted_by`/作者（案例 3a）
3. **证据**：案例 3a 的逐层引文
4. **原因**：旧 parser 的 `RT @` 内联文本与新版 flag 并存；clause 用另一套推断
5. **影响**：读者看到的署名可能不是原作者
6. **建议**：统一以 raw `publisher`+`author_name` 为真源，clause 不再二次推断；回填 flags
7. **优先级**：P1

### P2-1　内容生成完全依赖仓库外自动化，题面版本未入发布物

- 证据：`scripts/daily/prompt.py:1-5`；`apply.py:179-184` 硬编码 `prompt_version=1`；生成题面 v10 / 当前代码 v11；自动化完整 prompt 不在仓库。
- 影响：无法从发布物复现用了哪版规则，事故回溯困难。建议：写入真实版本与题面哈希。

### P2-2　配置漂移与规则未执行

- 证据：`rules.json:title_min_len`、`max_items_per_unit`、`merchandise_advice` 从未读取；`brand_rules.json` 多数字段未被 `config.load_rules()` 合并（`config.py:104-113`）；`game_routing.label_source` 值不一致；`evidence/expiry.json` 计算但未落盘（`pipeline.py:858-863` vs `render.py:453-470`）。
- 影响：调配置可能"以为生效其实没变"。建议：启动时对未识别键告警。

### P2-3　期刊选择形同虚设、来源粒度不清

- 证据：`draft.md` 与 `draft-selected.md` 字节一致；`precision="row"` 的 10 链接行；markdown 0 图片、`content_html` 64 图片。
- 影响：选题/审校环节没有留下人的判断；读者无法把分句对应到链接。建议：分句级 precision 与链接锚点。

### P2-4　过期判定与截止时间窗时区不一致

- 证据：`pipeline.py:193`/`bilibili.py:402` 用 `date.today()`，窗口用 JST。
- 影响：临界时间可能差一天。建议：全局统一 JST。

### P2-5　多套休眠实现与包名冲突

- 证据：`scripts/weekly.py`、`scripts/weekly/`（自称未启用）、`scripts/weekly_material.py`、`x-daily-weekly-pipeline/`；`scripts/weekly/` 与 `weekly/` 同名易 shadow。
- 影响：新维护者极易改错文件。建议：归档或删除前先得到用户确认（本次不修改）。

### P3-1　题面 `summary ≤70` 与 schema 60 冲突；`image-preview-data.json` 标 experimental 却已用于发布；sidecar 全局缓存的"未探测≠无媒体"语义未文档化。

### 设计取舍（不是问题）

- 周报只消费 `-g` 日报、不含 Gplus：已明确定位，非缺陷。
- 只用 RSS 优先、HTML 兜底：性能取舍明确，但需配合 P1-5 的告警。
- 确定性 decisions 而非人工终审：与现有自动化排期一致，属取舍；但应在文档里明确"无人工终审"事实。

---

## 12. 项目质量评分

| 维度 | 分数 | 依据 |
|---|---:|---|
| A. 数据采集可靠性 | **6 / 10** | 14 实例轮转、challenge 识别、重试与运行日志齐备；但 RSS 99.4% 使媒体/互动/引用近乎恒空，200+空结果判健康、无单账号规则、无真正分页（§5） |
| B. 数据处理质量 | **6 / 10** | 规则引擎细致且证据文件齐备、确定性可重放；但清洗截断过宽、去重基于原始文本、review/drop 不可恢复、生日/过期按记录粒度误伤（§6） |
| C. 内容生产质量 | **4 / 10** | 题面规则细致（禁捏造、术语表、署名、转推措辞）；但无独立翻译与语义校验、引用推丢失、`Ayumi.` 误认、韩语元描述、prompt_version 失真（§8、§10） |
| D. 最终周报质量 | **6 / 10** | 每条有来源、层级清晰、双出口校验；但无原文对照、无事件级导语、10 链接行无法定位分句、图片只在 HTML、无人工终审（§9） |
| E. 工程维护质量 | **6 / 10** | 入口/规则/证据/测试/文档齐全；但多套休眠实现、配置漂移、题面在仓库外、逐阶段源快照缺失、发布物无法追溯题面版本（§11 P2） |

【已确认】所有分数均基于本节列出的具体文件与统计，非印象分。最弱环节是**内容生产质量（4/10）**，即"日文原文 → 中文句子"这一步。

---

## 13. 分阶段改进建议

### 第一阶段：修复明显缺陷（最高优先）

| 建议 | 解决问题 | 现有模块 | 改动范围 | 收益 | 数据结构变化 | 兼容风险 |
|---|---|---|---|---|---|---|
| clause index 增 `quoted_text`/`quoted_author`/`media`；`source_grounding` 保留引用为独立字段 | P1-1 | `scripts/daily_clauses.py`, `weekly/source_grounding.py` | 中 | 引用推事实不再整条消失 | 是（clause 增字段，向后兼容） | 低（旧 clause 无新字段需默认值） |
| 把真实 `PROMPT_VERSION` 与题面哈希写入日报 provenance，去掉硬编码 1 | P2-1 | `scripts/daily/apply.py`, `cache.py` | 小 | 发布物可追溯 | 是（provenance 增字段） | 低（schema 需同步） |
| review/drop 进入 `filter-data.json` 独立区并允许 decisions 恢复 | P1-3 | `weekly/pipeline.py`, `render.py`, `editor.py` | 中 | 约 144 条记录可人工救回 | 是（筛选页数据结构） | 中（前端需适配） |
| 生日/实质判定改为按 source 粒度，再决定是否隐藏整条 | P1-4 | `weekly/pipeline.py`, `expiry.py` | 中 | 避免合并误伤 | 否 | 低 |
| 空 RSS（`no_tweets`/`attempt:empty`）升级为告警并强制换实例 | P1-5 | `.xreader/providers/nitter.py`, `app/runner.py` | 中（外部仓库） | 零数据号不再静默 | 否 | 中（可能增加请求量） |

### 第二阶段：提高信息处理能力

- 建立**分句级 source precision**：在 agent 答案中要求每条分句带 source key（`clauses` 结构已部分存在），使 10 链接行可定位到具体分句。对应 `out/clauses/` 与 `weekly/render.py`；收益最大但需改 agent 输出 schema（数据结构变化：是；风险：中）。
- 增加**翻译保真抽检**：对含日期、数字、否定、专有名词的中文句子，用第二个 agent 对照 `source_refs[].text` 做"事实一致性"检查，只记录不阻断。解决 P1-2；对应 `scripts/daily/validate.py` 与自动化流程；无需改 schema（风险低）。
- 统一归属真源：以 raw `publisher`/`author_name` 为准回填 `is_retweet`/`retweeted_by`，消除三层矛盾（P1-6）。对应 `weekly/corpus.py` 与 `scripts/daily_clauses.py`。

### 第三阶段：提高编辑与输出质量

- 为每条 `#### 作品` 生成 1~2 句事件导语（基于同组多条中文行的确定性合并，不引入新 LLM 调用），让读者不必读 10 个链接才懂事件。
- 图片出口统一：让 markdown 也带 `![首图](…)` 或明确声明"图片仅在网页版"，消除两出口差异（P2-3）。
- 把 `highlight` 从"取最大组"升级为"覆盖本周最大 3 个事件组"的确定性规则；同时把 `review` 区里高价值条目纳入编辑视野。

### 第四阶段：提高长期可维护性

- 统一中间数据格式：让 `out/clauses/`、`weekly/out/corpus.json`、日报 `source_refs` 共享一个 schema，并写入 `schemas/`。
- 新增**逐阶段 source 快照**（原始/索引/候选/预筛/去重/发布各一份 key 列表），使 §7 的损耗表可从文件直接生成。
- 清理休眠实现：与用户确认后归档 `scripts/weekly*`、`x-daily-weekly-pipeline/`；消除 `weekly/` 与 `scripts/weekly/` 同名 shadow。
- 配置加载时对未识别键（如 `title_min_len`、`merchandise_advice`）和 `evidence/expiry.json` 未落盘问题出告警；把 prompt 模板纳入版本库（当前自动化 prompt 是最大黑盒）。

---

## 14. 最终结论

1. **是否实现完整闭环？**【已确认】是。X-Reader 抓取 → JST 切片 → clause 索引 → agent 写日报 → 周报规则引擎 → 站点发布 → 双重校验，链路真实存在且 vol_003 可复现（607 原始记录 → 395 最终条目）。
2. **哪些环节成熟？**【已确认】规则引擎与证据留痕（`evidence/*.json`、`decisions.json`、`rules-snapshot.json`）、双出口逐字节校验（`parity.js`）、时间窗与期号体系、实例轮转与失败日志。
3. **哪些只是勉强实现？**【已确认】媒体回填（sidecar 是事后补救，且"每组首图"规则会挤掉回填图）、来源 precision（`"row"` 粒度）、"候选池"（review 实际不可选）、题面版本管理（硬编码 1）、休眠的 `scripts/weekly*`。
4. **哪些环节存在严重信息损耗？**【已确认】① 引用推（7/7 全丢）；② 日文 → 中文单句压缩（cast/日期/平台/条件语常丢）；③ `review`+`drop`+`default_deleted`（211 条记录未进最终稿，其中至少 1 条含实质服务变更）；④ RSS 阶段的媒体与互动数据。
5. **周报质量差的最主要原因？**【已确认】不是规则或排版，而是**上游"每条推文 → 一句中文"的压缩发生在没有语义保真校验的环境里**：agent 在仓库外运行、题面版本不入发布物、QA 只查结构不查事实、来源 key 只证明有出处而不证明译得对。规则层再精细也只能在这层已压缩的文本上工作。
6. **只能优先改三处？**【建议】① clause 索引补 `quoted_text`/`quoted_author` 并停止硬截断；② 给 agent 答案加分句级 source precision 与事实一致性抽检、把真实 prompt_version 写入发布物；③ 让 review/drop 可恢复、把生日/实质判定下沉到 source 粒度。
7. **架构是否值得保留？**【已确认】值得。分层清晰（抓取/日报/周报/站点）、规则可重放、证据齐备；问题主要在字段契约与校验缺口，不在整体结构。**不要推倒重来。**
8. **下一步先做哪一项？**【建议】先做第 1 项中最轻的一步：**在 `out/clauses/<issue>.json` 与 `weekly/out/corpus.json` 补 `quoted_text`/`quoted_author`/`media` 字段并加回归测试**（`tests/` 已有解析相关测试可参照），然后用案例 `x:2125926674336481527` 做端到端验收——它现在应该能进 clause index，且引用正文能被读者看到。

---

## 附录：本次审计的证据缺口（材料不足，未作结论）

1. 自动化 `2dd4cc0c…` 的完整 prompt 与运行日志不在仓库；agent 行为由生成题面与记忆推断。
2. 当前 Nitter 实例健康状态需 CI probe 运行日志确认；本地只有配置与历史 runs。
3. `.xreader` checkout 本地有未提交改动（accounts.yaml 等），HEAD 与实际使用文件可能有差异。
4. `xtf` 是否在 CI 可用需查 Actions 安装日志（本地 import 失败）。
5. `out/gplus/raw|replies` 被 gitignore，Gplus 抓取完整性无法审计（且不属于周报输入）。
6. 没有逐阶段 source key 快照，"源在各阶段减少多少"只能用记录数与 key 数近似，无法给出精确链路。
7. `image-preview-data.json` 标 `experimental / integrated_into_draft=false`，但实际被 `_insert_images()` 使用（P3-1），文档与实现需对齐。
