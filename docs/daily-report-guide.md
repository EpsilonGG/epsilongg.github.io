# X 每日推特日报 — 日常运营指南与维护指南

> 适用项目：EpsilonGG 个人站（`github.com/EpsilonGG/epsilongg.github.io`，本机路径 `Desktop\github page work`）
> 配套工具：X-Reader（抓取+规范化）。本机 checkout 在 `github page work/.xreader`（2026-11-01 起；
> 原先的 `Desktop/X-rss-workspace/X-Reader` 两天里被清掉两次，别再放回桌面）。
> 最后更新：2026-12-07（出稿改走 `scripts/v2/`：基础层 → 一次全局主编 → 两道闸门 → 装配；
> 旧的 `prompt --flat` 链路保留作回退。`confirm` 定稿前仍会自动判卷一次）

---

## 0. 项目概览（混合架构，先读这段）

日报采用 **「CI 抓取 + 本地 LLM 摘要 + 站点 CI 部署」** 的混合方案，把"需要 LLM"的那一步留在你本机的 WorkBuddy，其余全自动、免费、不需要服务器。

涉及三个角色：

| 角色 | 位置 | 负责什么 |
| --- | --- | --- |
| **X-Reader（抓取侧）** | GitHub 上的 X-Reader 仓库；本机 checkout 在 `github page work/.xreader` | 每日自动抓取 X 推文，规范化为 `NormalizedItem`，写入并提交 `data/items/*.jsonl` |
| **本地组装 + 本地 LLM** | 站点仓库 `scripts/daily_digest.py`（骨架与既有闸门）+ `scripts/daily_v2.py`（V2 出稿）+ `scripts/daily.sh`，外加本机 WorkBuddy | 先把 `data/items` 确定性组装成 `out/<期号>/report.json` 骨架，再由 V2 走「基础层 → 一次全局主编 → 装配」，产出 `out/<期号>/answer/all.json`，交既有 `apply` / `confirm` 落正本 |
| **站点仓库（发布侧）** | `Desktop\github page work` = `epsilongg.github.io` | 存放脚本与 `data/daily/<期号>/report.json`；`git push` 后 Actions 自动构建部署到 GitHub Pages |

**数据流（每天一次）：**

```
X-Reader CI (每日 04:05 / 15:05 UTC)
   └─ fetch → 写 data/items/x.jsonl → git commit/push 进 X-Reader 仓库
        │
   本地：git pull X-Reader 仓库（拿到最新 data/items）
        │
   本地：python scripts/daily_digest.py --items-dir <X-Reader>/data/items
        └─ 产出 out/<期号>/report.json（四段全空的骨架）+ briefing
        │
   本地 V2：base → preflight → plan → 基础层答题 → gate base
        → 一次全局主编 → gate editorial → assemble → check
        └─ 产出 out/<期号>/answer/all.json（四段内容齐全）
        │
   本地：confirm 定稿 → publish 搬到 data/daily/<期号>/report.json
        │
   本地：git add data/daily/<期号>/ && commit && push
        │
   站点 Actions (deploy.yml)：astro check → test:md → build → links → check:daily → test → 部署
```

**为什么这么设计：** X-Reader 与站点的 Actions 都在 GitHub 免费额度内；CI 里**不跑 LLM**、不需要 API key、不需要 VPS。只有"写摘要"这一步在你本机 WorkBuddy 完成一次，零额外成本。

> ⚠️ **Sotwe 作为补充 X 源：** 已做过可行性评估，结论为**不可行**（时间线为 JS 渲染，`selectolax` 无法提取；无公开 API；无头浏览器违反项目约束）。按规范已 STOP，未改动任何代码。扩充来源请优先在 X-Reader 内加 provider/route。

---

## 日报的文件、期号与存档

**期号就是被覆盖的那一天 + 哪一版，也是网址。** 一期日报对应一个目录（M4 之前是一个 `.md` 文件）：

```
data/daily/261031/report.json      →   /daily/261031/       声优版
data/daily/261031-g/report.json    →   /daily/261031-g/     Galgame 版
           ││││││
           │││└┴───── 31 日
           │└──────── 10 月
           └───────── 26 年
```

格式 `YYMMDD`，六位数字，**日本时间（JST）**。2026-10-31 的声优版 = `261031`，
Galgame 版 = `261031-g`。

**为什么不再带小时。** 旧格式是 `YYMMDDHH`，小时固定写 22:00——那是「名义发布时间」，
不是真实发布时刻。一天的数据要到 JST 24:00 才闭合（X-Reader 的 CI 每天 15:05 UTC 抓最后一次），
真实出稿必然落在次日凌晨（`provenance.generated_at` 通常是 01:2x）。于是「发布于 22:00」
比实际早约 3.5 小时，和内容覆盖的 00:00–24:00 自相矛盾。把小时从期号里拿掉之后，
期号只说「这是哪一天、哪一版」，真实发布时刻交给 `issue.published_at`，两边不再打架。

**后缀一共两种，可以叠**：

| 期号 | 意思 |
| --- | --- |
| `261031` | 声优版第 1 期（**不带后缀的永远是声优版**，10-29 之前的旧档都是它） |
| `261031-g` | Galgame 版第 1 期 |
| `261031-2` | 同一天的第二个声优版 |
| `261031-g2` | 同一天的第二个 Galgame 版 |

第 1 期不写后缀，`261031-1` / `261031-g1` 都是写错。默认 `build` 撞上已存在的期号会拒绝覆盖
（等于删一期存档），确实要出第二期时加 `--new`，脚本自己排到下一个空号。

`report.json` 里**没有 `title`、也没有 `pubDate`**：

- 标题由期号推导：`X 日报 · 2026-10-31 声优` / `X 日报 · 2026-10-31 Galgame`
  （同日第 N 期再加「（第 N 期）」）；
- 发布时间取 `issue.published_at`，缺失时退回期号对应的那天（`src/lib/daily.ts` 的 `resolvePublishedAt`）。

期号不合规（不是六位、`26103231` 这种不存在的日期、`-1` / `-g1` 这种多余后缀）会让**构建直接失败**并指出是哪一期。

### 两版怎么分工

| | 声优版（`YYMMDD`） | Galgame 版（`YYMMDD-g`） |
| --- | --- | --- |
| 名单 | `src/config/daily-roster.json` | `src/config/daily-roster-galgame.json` |
| 栏目 | 声优 128 条 / 音声社团 109 条 | 游戏制造商 174 条 / 信息号 3 条 |
| 「详细」按钮 | 声优 · 音声社团（默认声优） | 游戏制造商 · 信息号（默认制造商） |
| Ci-en 出口 | 有 | **没有**（`.ja.txt` 只给声优版） |
| 抓取 | X-Reader `accounts.yaml` | X-Reader `accounts.galgame.yaml` |

两版是**两次独立的 build**，各自读自己的 `data/items` 库，互不影响；一份失败不会拖住另一份。
渲染时名单是**合并查询**的（`src/lib/roster.ts`）——历史期号（`261025`–`261028`）是合并名单时代的产物，
`people` 里有厂商，只读声优版会让那些旧页面上的人名全部退回裸 `@handle`。

### 六个出口

| 路由 | 是什么 |
| --- | --- |
| `/daily/` | 归档列表，按月分组，一行一期（日期 + 看点简报）；顶部有「看最新一期」与月份锚点 |
| `/daily/<期号>/` | 单期详情，`getStaticPaths` 从内容集合生成，没有手写路由；页头只写「发布于」——覆盖哪天已经在标题里 |
| `/daily/rss.xml` | **归档 feed**，独立于主 `/rss.xml`（那个只收「笔记」）；`pubDate` 用真实的 `published_at` |
| `/daily/<期号>.json` | **JSON**，与 `data/daily/<期号>/report.json` 逐字节相同（含 `sources`），给第三方/脚本 |
| `/daily/<期号>.txt` | **纯文字版（GFM Markdown）**，可直接贴到 kungal 等论坛；`#`/`##` 标题（标题**文字**按论坛规则套 `**`，如 `## **详细**`）+ 列表，账号挂主页链接、「详细」每条附 `[原文](绝对 URL)`，不出图片。只换格式，不重新概括 |
| `/daily/<期号>.ja.txt` | **Ci-en 版**，首行是固定标题 `【声優Xまとめ M/D】…`，然后中日双语（中文在前、日文在后），按 Ci-en 记法排过版，只收声优栏目；每期都由 `daily ja` 产出，缺了 `publish` 会提醒。**只有声优版有**，`-g` 的期号不生成 |

> 独立 feed 的理由：日报每天一期且是 AI 整理的，混进主 feed 会改变既有订阅者收到的东西。分开后，归档页能翻，feed 能被阅读器收走。
>
> 后三个出口由 `npm run check:daily` 守着：有一份 `report.json` 就必须有三份产物，且 JSON 与正本逐字节相同；日语版则反过来查「有 `.ja.txt` 就必须有 `report.ja.json`」。链接检查看不见这些文件——没有别处引用它们。

---

## 日报的版式（四段，顺序固定）

站点只渲染 `report.json` 的结构化字段，没有 Markdown 正文。四段的顺序和格式都是定死的：

| 顺位 | 字段 | 内容 | 没有内容时 |
| --- | --- | --- | --- |
| 1 | `highlights` | **今日看点**：只写三样东西——①名单前 9 的声优提到的重点 ②内容里本人对自己热度／排行的讨论 ③特别活动（生誕祭、线下活动、销量里程碑） | 页面显示「今日看点待补充」，构建日志警告 |
| 2 | `works` | **作品动态**：**一条一个作品**（制作中 / 正式发售 / 预约 / 销量里程碑 / 上架），页面上按条渲染成列表。**开始发售或开放预约的那条必须写出作品名**。可以点名是谁说的，**不加来源链接** | 整节不渲染 |
| 3 | `interactions` | **互动**：名单内多人之间的互动，每项一条，写成文字 | 整段不渲染 |
| 4 | `people` | **详细**：每人一句话，渲染成 `[声优名](主号链接) ：一句话` | `summary` 为空的条目自动不渲染 |

另有两个字段，目前各期都是空的，**空则整节不渲染**——它们是给「按分类出稿」的那天准备的：

| 字段 | 渲染成 | 什么时候有值 |
| --- | --- | --- |
| `categories[].summary` | 「分类摘要」一节，每个分类一行 | 一期按「聊人 / 聊音声 / 聊事情」分开出题时 |
| `insights` | 「洞察」一节，跨分类的观察 | 全局题（`prompt --reduce`）产出 |

还有一个副标题字段 `description`，显示在标题下方：

| 字段 | 内容 | 约束 |
| --- | --- | --- |
| `description` | **今日看点的简报**，一句话说清今天最值得看的事 | **≤ 70 字**；超长构建直接失败；不写日期、不罗列账号名、不写「XX侧」 |

几条硬规则：

- **看点不是「详细」的加长版**。它只负责挑出当天最该被看见的 2–3 件事：前 9 名（按作品数）的人说了什么、有没有人聊自己的热度／排行、有没有特别活动。**其余全部下沉到「详细」**——一条一条写在那儿，读者想细看再往下翻。以前把五个人塞进一段（「其余几位各有各的节奏：……」）正是这次要修掉的问题。
- **作品动态是一条一个作品，且不带链接**。页面上渲染成 `<ul>` 列表，一条只说一个作品（或一件事），别把两三个作品塞进同一行。**开始发售／开放预约的那条必须写出作品名**——「多部作品同日发售」「一批新作开预约」这种概括等于把读者唯一想知道的东西吞掉。同一件事牵涉好几个人时可以写在一条里（「伊倉える 与 眠音りま 的新作同样当天开卖」），但几部**作品**就要几条。**不要加来源网址**——人名在「详细」里已经链到主号，再给每条加引用会让这一段变成链接堆。
- **副标题不是「日期 + 摘要（@账号1 / @账号2）」**。日期在标题和「发布于」里已经有了，账号名读者扫一眼「详细」就知道，占掉这 70 字很浪费。写成 `柚木つばめ生誕祭前夜，「FIRST FLIGHT」明日会场生配信，几位放出新作预告` 这样。
- **副标题优先写具体的人或公司，不要写「声优侧 / 厂商侧」**。「侧」是我们内部的栏目叫法，读者看不到那条边界，读起来只会觉得隔了一层。只有当天整体趋势确实比任何单个事件都重要（例如全行业同日冲发售日）才写整体，那时直接说「厂商」「声优」，也不加「侧」：`声优侧生誕祭与九周年直播撑场，厂商侧集体冲 10 月 30 日发售` 应写成 `声优生誕祭与九周年直播撑场，厂商集中冲 10 月 30 日发售`。
- **「详细」里的一行是 `声优名（链接） ：一句话`**。名字由名单 `src/config/daily-roster.json` 的 `name` 提供，链接由 `handle` 拼成 `https://x.com/<handle>`，**模型既不写名字也不写网址**——写成字段后模型只负责句子，两样都不可能错。
- **`summary` 里不要再写 `@handle`**。名字已经显示在行首了，句子里再写一遍等于同一行出现两次账号。
- **当日没有活动的人直接省略**：`summary` 留空即可，不需要删条目。
- **不展示互动量**（点赞、转发、阅读数）。这些数字只在 `out/<期号>.briefing.txt` 里给模型判断轻重用，不进站点内容。
- 正文里的 `@handle` 会自动变成主页链接，但**只认名单里的人**（`accounts` + `people` 里的 handle），名单外的 @ 保持纯文本。

> 为什么四段是结构化字段而不是一段 Markdown 正文：上百人时这些字段要拿去做分类视图、JSON 输出和筛选，藏在正文里就取不出来。M4 之前它们放在 frontmatter 里，M4 之后放在 `report.json` 里，理由一样。详见 [日报扩容方案](daily-scaling-plan.md)。

---

## Ci-en 版（中日双语）

同一期还有一份 **Ci-en 版**（页面上按钮就叫「Ci-en」），唯一用途是贴到 Ci-en 当播报。**格式已经固定下来**，每期一样：首行是标题，然后 `# 中文版`、`# 日本語版`，正文按 Ci-en 的记法排过版，而且**只收声优栏目**。

**文件**：`data/daily/<期号>/report.ja.json`（可选，没有就不生成出口、页面上也不挂按钮）

| 字段 | 对应中文版 | 说明 |
| --- | --- | --- |
| `hook` | — | **标题后半句，不设字数上限**（2026-11-06 起）。Ci-en 列表会截长标题，但删哪里由发布时人工决定，脚本不预先删内容；只要求单行纯文本。前缀 `【声優Xまとめ M/D】` 由代码按发布时间拼，别自己写——手写日期迟早和中身对不上 |
| `description` | — | 日语副标题，≤ 140 字。**分句数必须和 `description_zh` 一样**（`、` `。` `，` 断句，≤ 3 句） |
| `description_zh` | `description` | 中文副标题。**空则用正本的 `description`**；正本写的是「五家厂商同日发售」这类整体话时，Ci-en 版只谈声优，需要在这里改写一句。**和 `description` 一句对一句** |
| `highlights` | `highlights[]` | 日语看点，一条一段，**不写 `@handle` 以外的格式** |
| `highlight_indexes` | `highlights[]` | **选中文版哪几条进 Ci-en 版**（0 起算）。厂商侧独占的看点在这里落选；空则全要。**条数必须和 `highlights` 一样** |
| `works` | `works` | 一段话 |
| `interactions` | `interactions[]` | **不再输出**（Ci-en 播报只要声优那部分），留着是为了老数据能过 schema |
| `people[].handle` | `people[].handle` | **必须和中文版对得上**；`summary` 一行一人 |
| `insights` | `insights[]` | 一般空着，不输出 |

几条约定：

- **标题不替人删改**。`hook` 没有字数上限、也不参与分句数判卷；Ci-en 列表视图会截长标题，但截哪里是发布时的人为判断。只拦「`hook` 里有换行」——标题只有一行。
- **中日副标题一句对一句**。`description`（日文）与 `description_zh`（中文）的分句数必须一样（1–3 句），句序也一样：片方 2 句片方 3 句，读者读到的就是两篇不同的稿子。261028 原来日文 3 句、中文 2 句，就是这个问题。句数由 `scripts/daily/ja.py` 的 `_clauses()` 数（`、` `。` `，` `,` `！` `？` 断句），判卷直接拦下；`tests/cien/cien.test.mjs` 另有一条回归测试扫全部已发布的期号。
- **末尾有联系邮箱，但不在数据里**。渲染器（`src/lib/cien.ts`）在文章最后加一节 `## お問い合わせ / 联系方式` + `ご連絡は <email> まで。`，地址取自 `src/config/profile.json` 的 `email`。**`report.ja.json` 里不存这个字段**——每期让它写一遍，迟早出现一个打错的地址；答案里写了也会被判卷拒掉（会在 Ci-en 上出现两遍）。这一节在两个语言版之外，所以标题用双语并排。
- **只出声优栏目**。制造商 / 社团那两栏是给站内看的，贴到 Ci-en 只会把「今天谁有动静」埋掉。筛选在 `lib/daily.ts` 里做（`categoryOf(handle) === 'seiyuu'`），`lib/cien.ts` 只管格式——它连名单都不知道。
- **「厂商侧」的看点要手动挑掉**。哪条是厂商侧只有看内容才知道，所以不做关键词自动判定，而是用 `highlight_indexes` 点名。漏挑了闸门不会报（它只查条数对不对），但读者一眼能看出来。
- **日期只写在标题里**（2026-11-06 起）。标题已有 `M/D`，所以 `# 中文版` 之后**不再有独立日期行**（原来的 `2026-10-27（日本时间）` 已去掉）；日文版当然也没有。**时刻两版都不写**：这是 1 天份的总结，几点发的对读者没有信息量。`## 出处 / 出典` 里的 `00:00〜24:00 JST` 是「投稿的采集窗口」，不是日期签名，保留。
- **顺序与人数跟中文版走**。输出时按中文版 `people` 的顺序排，日语版缺的人在中日两版里都不出现，日语版里多出来的 handle（写错了）也不会出现。缺人不会让构建失败，但 `DailyLayout` 会在构建日志里报「日语版缺 N 人」——漏翻是允许的，漏了不知道不行。
- **单独一份文件，不进 `report.json`**：正本由 `daily publish` 从 `out/` 搬过来，手写内容放进去会被下次重发冲掉；而且正本要过判卷（`apply` / `confirm`），翻译不该走那道闸门。
- **翻译是固定的一道工序**（`daily ja`，不跑 API——模型只在本机）：V2 的题面与 `answer/all.json` 里都没有日语字段，别去那里找。**每期都要做**，`apply` 之后、`confirm` 之前补这份文件，否则那期就没有 Ci-en 出口。`scripts/daily.sh` 和日报自动化都把它列进了流程；Galgame 版（`-g`）没有这一步，`daily ja` 会直接拒绝。

### Ci-en 的记法

Ci-en 的编辑器接近 Markdown 但不完整，实际能用的只有这几种（`src/lib/cien.ts` 顶部有同一份说明）：

| 要什么 | 写法 |
| --- | --- |
| 文章标题 | 首行纯文本 `【声優Xまとめ 10/27】柚木つばめ生誕祭、川乃瀬由羽は9周年` |
| 语言标题 | `# 中文版` / `# 日本語版` |
| 小标题 | `## 今日の注目` |
| 链接 | `[柚木つばめ](https://x.com/re_re_tsubame)` |
| 人名（加粗） | `[**柚木つばめ**](https://x.com/re_re_tsubame)` |
| 字号 | `<span style="font-size: 150%">…</span>`（**当前输出不用**——首行已经是标题，没有要放大的东西了） |
| 商品卡 | `<product id='RJ01490952' />`（**本期没用**，日报数据里没有 RJ 码） |

**不要用**：`- 列表`（用 `・`）、`<a>`、`<iframe>`（chobit 播放器那类以后再说）。`**` **只许写在人名链接的标签里**——正文里用会在 Ci-en 上原样显示星号。这些都由 `tests/cien/cien.test.mjs` 钉成失败条件。

生成的正文长这样：

```
【声優Xまとめ 10/27】柚木つばめ生誕祭、川乃瀬由羽は9周年

# 中文版

柚木つばめ生誕祭与川乃瀬由羽九周年直播撑场

## 今日看点
・…

## 详细
・[**柚木つばめ**](https://x.com/re_re_tsubame)：…（另有 [@sub_one](https://x.com/sub_one)）

## 出处
据 X 各账号的帖子整理（2026-10-27 00:00〜24:00 JST）。

# 日本語版

生誕祭と9周年が並んだ一日。

## 今日の注目
・…

## 詳細
・[**柚木つばめ**](https://x.com/re_re_tsubame)：…（ほかに [@sub_one](https://x.com/sub_one)）

## 出典
X の各アカウントのポスト（2026年10月27日 00:00〜24:00 JST）をもとにまとめました。

## お問い合わせ / 联系方式
ご連絡は epsilongg.work@gmail.com まで。
```

### 校验

```bash
npm run test:cien     # 记法契约 + 标题/中日在前的顺序（CI 也跑）
npm run check:daily   # 有 report.ja.json 就必须有 .ja.txt；查标题日期与期号是否一致、
                      # ** 跑出人名链接、- 列表、<a>、缺「# 日本語版」、还有「やりとり」段、
                      # 混进了声优以外的号、highlight_indexes 与 highlights 条数不一致
npm run build         # 缺人、handle 写错都在构建日志里报
```

---

## 一、日常运营指南（每天生成日报）

每天（早晨或你方便的时间）生成前一天/当天的推特日报，只需 4 步。

### 步骤 0 — 确认/获取当天数据

digest 读取的目录是 **X-Reader checkout 的两个库之一**：声优版 `data/items`、Galgame 版 `data-galgame/items`。两种方式拿到数据：

- **方式 A（推荐，用 CI 已抓的数据）：** 在 `.xreader/` 里执行 `git pull`，拉取 CI 提交的 `data/` 与 `data-galgame/`。
- **方式 B（本地现抓）：** 在 `.xreader/` 里执行 `python main.py --json`（声优版）或
  `python main.py --json --config config/config.galgame.yaml --accounts accounts.galgame.yaml`（Galgame 版，需要该仓库的依赖与凭证）。

> **远端抓取失败就立刻本机兜底（2026-12-08）。** `trigger_fetch.py` 非 0 时不要先等到
> 23:40，直接跑 `python scripts/xreader_local_fetch.py --kind both`。它复用
> `out/xreader-local/repo` + venv，先从站点名单重新生成账号表，voice/galgame 各拆 8 片
> 并行执行 `main.py --json --no-rss --no-youtube`，按 `identity_key` 去重并入
> `.xreader/data*/items/x.jsonl`，最后报新增条数和失败分片。只写抓取侧条目库，不碰
> `data/daily/**` / `data/xreader/**` / 任何 report.json。实测 4 个账号 8.4 秒（约 2 秒/号），
> 8 片并行全量约数分钟，快过「等到 23:40 再 dispatch 一次」半小时。抓完用
> `python scripts/trigger_fetch.py --verify-only --kind both` 复核覆盖；本机兜底也失败
> （退出 1/2）或覆盖不全时，再按原流程等到 23:40 补抓一次，仍失败就照实报告、不出残稿。
>
> **代理**：`DAILY_PROXY` 现在会覆盖会话注入的内部代理（56083/55049），`trigger_fetch.py`
> 与 `daily_prepare.py` 都用它；连接层失败会改直连重试一次。推送的 `push_site.py` 也改成
> 代理不通时自动退回直连，权限/拒绝类错误不重试。

> **`.xreader/` 不在了也能出稿。** 拉完数据会顺手把最近 14 天切成
> `data/xreader/voice/YYYY-MM-DD.jsonl`（`scripts/xreader_slice.py`，`daily_prepare`
> 自动调用），这份切片**随站点仓库版本化**，克隆下来就有。`daily_prepare` 挑数据源
> 的顺序是「`.xreader/` 全量库 → `data/xreader/` 切片」，两条都没有才退 2。
>
> 切片只是「够用」，不是「全量」：它滚存 14 天，十年历史仍在 `.xreader/` 那份库里。
> 想把窗口改长：`python scripts/xreader_slice.py --keep 30`。

> CI 每天 **`04:05` 与 `15:05` UTC** 各跑一次（Galgame 版是 `04:15` / `15:15`，错开十分钟）。
> `15:05 UTC` = **JST 00:05**，那一刻 JST 自然日刚好闭合——但**数据不会在那时落地**。
>
> **实测（2026-10-26 ~ 10-31，12 次定时运行）：GitHub 的 `schedule` 每次都比 cron 晚
> 4.2–6.9 小时才创建 run**，而 job 本身只要 3–19 分钟。所以「15:00 那轮」实际是
> JST 04:00–07:00 才 push，23:40 出稿时拿到的永远只有 18:30 之前的数据。
> 261031 就是这么丢的：全天 542 条只进了 291 条，柚木つばめ 20:21 的ぬいぐるみ再販
> 正好落在缺口里，四个半小时后才被 CI 抓到。
>
> **别等 cron，按一下：**
>
> ```bash
> export XREADER_TOKEN=github_pat_xxx   # fine-grained PAT：Actions = Read and write
> python scripts/trigger_fetch.py       # 立刻 dispatch 两版 → 等完成 → git pull → 验覆盖
> ```
>
> `workflow_dispatch` 的 run 是**立刻创建**的，不用赌 scheduler。2026-11-01 12:46 实测：
>
> | 事件 | 距按下 |
> |---|---|
> | run 被创建 | **7 秒**（声优版）/ 9 秒（Galgame） |
> | Galgame 跑完 | 3 分 27 秒 |
> | 声优版跑完 | 5 分 51 秒 |
> | 数据到本地（含 `git pull`） | **约 6 分钟** |
>
> 对照：同一时段的定时那轮（04:05 UTC 计划）到 04:56 仍未出现，已晚 51 分钟。
>
> 没有 token 时退回「等 cron」，那就得接受数据可能只到 18:30——`daily_prepare` 会因此返回 5。
> 复核这条结论还成不成立：`python scripts/trigger_fetch.py --report`。
>
> **结论已定（2026-11-01）：** cron 从整点 `0 3,15` 挪到 `5 4,15`（12:05 / 23:05 北京）
> 并没有把排队压下来——12:05 那轮到 12:56 仍未出现。**偏离整点这条路已证伪**，
> 定时任务只当「笔记本没开时的保底」，准点一律走 `workflow_dispatch`。
>
> **最终时点（2026-11-02 定）：** 触发留在 **北京 23:15**（= JST 00:15），但抓取已经并进日报
> 自动化，不再是一个独立任务：23:15 抓 → 约 23:21 落地 → **等 5 分钟** → 23:26 出稿 → 23:32 左右上线。
> 抓取退出码非 0（token 缺失除外）就等到 **23:40 补抓一次**再出稿，补抓仍失败就不出残稿。
> 原定 23:05 只给 nitter 留 5 分钟索引余量，最后几分钟发的推可能还没进 feed；15 分钟更稳。
> cron 同步成 `15 4,15`（声优）/ `25 4,15`（Galgame），只作兜底。

**一条命令做完步骤 0–1（自动化走的就是这条）：**

```bash
DAILY_PROXY=http://127.0.0.1:7897 python scripts/trigger_fetch.py   # 先让抓取立刻跑完
DAILY_PROXY=http://127.0.0.1:7897 python scripts/daily_prepare.py --kind voice
DAILY_PROXY=http://127.0.0.1:7897 python scripts/daily_prepare.py --kind galgame
```

它做三件事：`git pull` 抓取仓库 → 按 JST 自然日数一遍条数 → 调 digest 出骨架。
`--kind` 选哪一版（`voice` 默认 / `galgame`），同时决定期号后缀、用哪份名单、读哪个库。
默认处理「昨天的 JST 自然日」，`--date 2026-10-25` 可指定，`--no-pull` 跳过拉取（第二版不必再拉一次）。

| 退出码 | 含义 | 该怎么办 |
|---|---|---|
| 0 | 骨架已生成 | 继续步骤 2 |
| 2 | 目标日在数据里**一条都没有**（或该版的库还不存在） | 抓取侧没跑或失败，**不要写这一期**；Galgame 版第一次跑 `update-galgame.yml` 之前 `data-galgame/` 不存在，也走这个码 |
| 3 | 抓取仓库拉取失败 | 检查网络/代理，同样不要写 |
| 5 | 这一天**只抓到一半**（最后一条距 24:00 超过 2 小时） | 先 `trigger_fetch.py` 补抓再重跑；确认要出残稿才加 `--allow-partial` |

> `daily_prepare.py` 末尾仍会打印旧链路的 `prompt --flat` 提示；它在日报保护集里，暂未改。
> **以本指南步骤 2 的 V2 命令为准**，不要照脚本末尾那两行操作。

### 步骤 1 — 组装日报草稿（确定性、无 LLM）

```bash
cd "Desktop/github page work"
# 声优版（声优 + 音声社团）
python scripts/daily_digest.py --items-dir ".xreader/data/items"
# Galgame 版（游戏制造商 + 信息号）——库和名单都是另一份
python scripts/daily_digest.py build --kind galgame --items-dir ".xreader/data-galgame/items"
```

- `--kind voice|galgame`：**哪一版**，默认 `voice`。它同时决定期号带不带 `-g`、用哪份名单、
  「详细」里默认亮哪个栏目。后面的 `prompt` / `apply` / `confirm` / `publish` **不用再给**——
  期号里已经写着类型（`261031-g`）。
- `--date YYYY-MM-DD`：可选，**汇总哪一天的数据**（默认取数据里最新一天）。**这一天的日期就是期号**：`2026-10-31` → `261031` / `261031-g`。
- `--at "2026-10-31 22:00"`：可选，写进 `issue.published_at` 的**真实发布时间**（JST），页面「发布于」和 RSS `pubDate` 用它。**它不决定期号**——期号只到天。
- `--new`：同一天同一版已经出过一期时，用它排到 `-2` / `-g2`。不加就撞号，`build` 会拒绝覆盖。
- `--force`：默认**拒绝覆盖已存在的期号**——覆盖等于删掉一期存档。确实要重写同一期时才加。
- `--per-account N`：可选，briefing 里每个账号最多写几条，**默认不截**（有几条写几条）。给了数就按（互动数, 发布时间）从高到低截。只在「某人一天刷了 30 条把 briefing 撑爆」时才用。
- **`active: false` 的账号照旧进名单，但条目不进这一期**：脚本会把跳过的账号名打到 stderr。
  2026-10-29 起两版名单里**全部是 `active: true`**（社团也开了），这条只在临时暂停某人时用得上。
- **名单四类实体，分两份文件**：声优版 `daily-roster.json` = `seiyuu`（声优，128 条 / 98 人）+ `circle`（音声社团，109 条）；
  Galgame 版 `daily-roster-galgame.json` = `manufacturer`（游戏厂商，174 条，含 Moepedia 情报站）+ `info`（信息号，5 条：
  `@seiya_saiga` / `@youtan0309` / `@aikouka23` 三个个人向，加 `@getchucom`（发售日历）/
  `@bugbug_info`（新作介绍）两个媒体号）。**一个 handle 只建一条**——同一个号既是厂商的又是社团的
  （`@cube_staff`、`@pachipachisoft`），或本来就是某位声优的主号（`@ayakaigasaki`），只保留已有那条，另一重身份写进 `note`。
  身份靠 `tags` 区分：声优 `["声优","创作者"]`、社团 `["创作者","音声"]`、厂商 `["创作者","游戏"]`、
  信息号 `["游戏情报","个人向"]`，有社团号的声优补 `"音声"`，近十年拿过萌えゲーアワード的厂商补 `"Moe Award"`。
- **`--items-dir` 拿错库会告警**：条目属于另一版时，脚本打一行「N 个账号属于另一版（voice），条目已跳过」并继续。
- 产出：
  - `out/<期号>/report.json` —— 站点内容的**正本骨架**：`accounts` 已按名单序排好，`highlights` / `interactions` 是空数组、`works` 是空串，`people` 每人一条 `summary: ""`（主号一行、其余号进 `via`），`issue.status` 是 `draft`。
  - `out/<期号>.briefing.txt` —— 喂给 LLM 的事实摘要（推文原文 + 互动数都在这里，已被 `.gitignore` 忽略，属本地中间产物）。
  - `out/<期号>.generate.json` —— 分类与条目 key；V2 的 `base` 用它建索引（旧链路的 `prompt` / `apply` 也用它）。
- **注意：脚本不再把推文原文写进正本**，只写骨架。要写摘要必须看 `briefing.txt`。
- **站点读的不是这个文件。** 站点读 `data/daily/<期号>/report.json`，由步骤 2.6 的 `publish` 搬过去。草稿留在 `out/`，构建永远看不到它。
- **空跑预览（无真实数据）：** 直接 `./scripts/daily.sh 2026-10-24`，会用仓库内的 `scripts/sample_items/` 样例数据生成一份预览，方便测试流程。补一期过去的用 `AT="2026-10-24 21:00" ./scripts/daily.sh 2026-10-24`。

### 步骤 2 — V2 出稿：基础层 → 一次全局主编 → 装配（唯一需要 LLM 的地方）

2026-12-07 起，正文不再走「一整份题面 → 一整份回答」。改走 `scripts/v2/`：
**基础工作分片，编辑判断全局；程序负责验证，主编负责取舍；失败只修一格，不整批重做。**

对 WorkBuddy 说：**"按 V2 出今天的日报"**。三期通用的一组命令：

```bash
python scripts/daily_v2.py base <期号>          # 1. 基础索引（不调模型）
python scripts/daily_v2.py preflight <期号>     # 2. 隔离敏感原文（不调模型）
python scripts/daily_v2.py plan <期号>          # 3. 基础层题面 + dispatch.json
#    模型按 dispatch.json 逐单元作答，写 out/<期号>/v2/answers/<栏目>/<单元>.json
python scripts/daily_v2.py merge <期号> detailed
python scripts/daily_v2.py merge <期号> new_works
python scripts/daily_v2.py gate <期号> base      # 4. 基础层闸门；不过不出精选层题
python scripts/daily_v2.py editorial-input <期号>
python scripts/daily_v2.py editor-prompt <期号>  # 5. 一次全局主编题面
#    模型写一份主编答案，例如 out/<期号>/v2/editor-answer.json
python scripts/daily_v2.py editor-apply <期号> --answer out/<期号>/v2/editor-answer.json
python scripts/daily_v2.py gate <期号> editorial # 6. 精选层闸门
python scripts/daily_v2.py assemble <期号>       # 7. 装配成 out/<期号>/answer/all.json
python scripts/daily_v2.py check <期号>          # 8. 发布前总检查
```

**并发批次（2026-12-08 新增，默认 3）**：`plan` 之后先生成批次清单，再把同一批次内互不依赖的单元并行派发；批次之间串行等待，`merge` 必须等该 stage 全部单元完成。已成功且答案文件仍在的单元自动跳过，失败单元单独恢复：

```bash
python scripts/daily_v2.py batch <期号> --max-concurrency 3
#   产物：out/<期号>/v2/batches.json（含每单元答案路径、超时、重试上限）
```

**发布前一次性预检**：publisher 的三类硬性规则（转发归因、原作者显示名、正文 @handle）已可在写正本前一次列全；这是只读检查，不替代最终 publisher：

```bash
python scripts/preflight_publish.py <期号>
python scripts/preflight_publish.py <期号> --gplus-id Gplus_<NNN>
```

**严格 source key 检查**：本地 `out/*.generate.json` 会让 `npm test` 假通过；推送前用「只认切片」口径复算：

```bash
python scripts/check_source_keys.py
```

`scripts/daily_v2.py` 只是入口薄壳：`v2` 是包，直接 `python -m v2` 要求当前目录是
`scripts/`，而文档与自动化都在仓库根目录执行。用这个入口，`out/`、`data/` 始终相对仓库根解析。

**为什么换。** 旧链路把全天素材塞进一份 `prompt/all.md`（实测 146–180 KB），模型既要逐人归纳、
又要挑头条、还要判新作；任何一处拒答或格式错，整份重来，题面越大越容易触发内容过滤。
V2 把「事实整理」和「编辑判断」拆开：

| 层 | 栏目 | 谁做 | 产物 |
| --- | --- | --- | --- |
| 基础层 | `detailed`（详细）/ `new_works`（新作） | 按账号/作品动态分片，可并行 | 每单元一份答案 |
| 精选层 | `highlights`（今日要点）/ `insights`（Gplus）/ `interactions`（互动） | **一次全局主编**，看全量结构化事实 | 一份主编答案 |

精选层的题面在基础层闸门通过前**不会生成**（`dispatch.json` 的 `editorial_blocked=true`）；
即使提前写了，`gate editorial` 也会拦下。

**每一步的文件在哪：**

| 步骤 | 读 | 写 |
| --- | --- | --- |
| `base` | `data/xreader/<kind>/<YYYY-MM-DD>.jsonl`、`out/<期号>.generate.json`（Gplus 直接读切片） | `out/<期号>/v2/base-index.json` |
| `preflight` | base-index | `out/<期号>/v2/quarantine.json` |
| `plan` | base-index + 隔离清单 | `out/<期号>/v2/prompts/<栏目>/<单元>.md`、`dispatch.json` |
| 答题 | 题面 `.md` | `out/<期号>/v2/answers/<栏目>/<单元>.json` |
| `merge` | 该栏目全部单元答案 | `out/<期号>/v2/answers/<栏目>-merged.json` |
| `gate base` | 两份 merged | `out/<期号>/v2/gates/base.json`；通过后回填 `enriched-index.json` |
| `editor-*` | enriched-index + 候选 + 事件关联 | `editorial-input.json`、`prompts/editorial/GLOBAL.md`、四份 merged |
| `gate editorial` | 四份 merged | `gates/editorial.json`（含 `production_ready`） |
| `assemble` | 全部 merged | `out/<期号>/answer/all.json`；Gplus 是 `out/gplus/reports/<Gplus_NNN>.json` |
| `check` | state + 两道 gate | 只读；不全就退出 1 |

**答题口径**（题面末尾有 JSON 模板，结构照抄）：

- `detailed`：一个单元一组，`summary` 覆盖本单元全部有效素材；`item_ids` 必须指向题面里真实存在的 key。
- `new_works`：只做**候选确认**（合并同作品、剔除误识别、确认 `status` 与日期），不写最终文案；
  最终新作条目由主编统一生成。
- 一次主编：`summary`（≤70 字）、`headline` + `decision`（没有头条也要写理由）、`works`、
  `highlights`、`insights`（Gplus）、`interactions`。`highlights` 超过 3 条必须带 `rank`；
  `interactions` 必须有 `topic / participants / why`；每条都要挂 `sources`。
- **隔离行不许猜写**：`quarantine.json` 里的 id 只在 `unresolved_ids` 里交回，等人工裁决；
  不能凭空归纳，也不能假装已覆盖。
- **拒答按单元处理**：`python scripts/daily_v2.py refuse <期号> <stage> <unit> "<原因>"` 记账；
  修完隔离清单后只重跑该单元，不 reset 整期。
- **只返工一个栏目**：
  ```bash
  python scripts/daily_v2.py repair <期号> interactions --answer <单栏目答案.json>
  ```
  可选栏目：`new_works` / `highlights` / `insights` / `interactions`。

**装配之后仍走既有闸门**：
`daily_digest.py apply --answer out/<期号>/answer/all.json` → `ja`（声优版）→ `confirm` / `audit`
→ `publish`。V2 不碰 `report.json`，也不改发布接口；来源、长度、语言检查一条没少。

**回退。** 旧链路没有删：`daily_digest.py prompt --issue <期号> --flat` → 写 `answer/all.json`
→ `apply`。V2 出问题就把自动化切回这一段；不要同时改两条链路。

编辑口径（这部分是人的决定，判卷管不了）：

- `summary`：**今日看点的 70 字以内简报**，不写日期、不罗列账号名、不写「XX侧」。超长直接判失败。
- `highlights`：**不限条数**（2026-11-26 用户裁决），有几条挂得住真实来源就写几条；
  选材仍以名单前 9 的重点 / 自述热度 / 特别活动优先，其余下沉到「详细」。
- `works`：**一条一个作品**，不带来源链接（人名在 `people` 里已经链到主号）；**不限条数**。
- `interactions`：名单内谁和谁有互动，每项一条；**三期都不限条数**（2026-11-26 用户裁决）：
  有几条站得住就写几条，上不封顶、下不设下限，没有就留空数组。Gplus 的 `insights` 同理。
- `people[].summary`：每人一句话，**不写 @handle**（行首已经显示名字了）；**当日没活动的留空**。
- **叙述里写账号显示名，不写句柄。** 题面有「账号显示名」对照表（名单里的 `name`），
  右列就是写法；`bili_138256` 这类句柄只能出现在 `people[].handle`。`apply` 会拦住
  漏进 `summary` / `highlights` / `interactions` / `works` / `people[].summary` 的
  `bili_<uid>`（2026-11-19：261118-g 两条互动因此被重出）。
- **显示名已归一化（2026-12-08）**：`scripts/account_names.py` 统一处理三期与周报的显示名，题面右列已是短名，照抄即可，不要还原成原始别名或句柄。中日混排只留 CJK 部分（`泉彩　SAI　IZUMI` → `泉彩`、`泉彩@C109日曜日` → `泉彩`、`まさん masanlive` → `まさん`）；纯罗马字名（`YURiKA`、`47NEWS`）与 `SMEE／スミー` 这类并列名照写。转发句里的真正作者也写显示名（`kisaragiyu` → `如月 ゆう`），不写推特链接里的英数字名。URL 与 `@handle` 不参与替换；装配层做兜底，`gplus_publish` 会把「有更好显示名却写裸 handle」判为错误。
- 不要改 `accounts` / `people[].handle` / `people[].via`——脚本推导的。标题与发布时间由期号推导，不在数据里。

**一人一行，不管他今天用了几个号。** 名单里同 `name` 的主号、小号、社团号在
`build_report` 里已经合成一行：行首是主号，其余号写进 `via`，页面在句末渲染成
小一号、颜色变淡的 `@handle` 链接（显示账号名，不显示人名）。
所以写摘要时要把几个号的内容**串成一句话**，别按号拆开；写成小号 handle 也会并回同一行：

```json
{
  "handle": "ayumi_sarah",
  "summary": "预告 potte 新作（与 北見六花 共演）…；社团号补上新作预告收藏破 200、11 月中旬发售。",
  "via": ["potte1919"]
}
```

**转发条目归到转发者名下。** 名单外的 handle 不会进 `people`——它们是名单内成员转发的
原发账号（`metadata.retweeted_by` 可读）。写的时候挂在转发者那一行，用「转发了…的内容」
「转发提到了…」「动态是…」这类说法，怎么通顺怎么来，不要生硬地一律「转发了」。

> 这一步就是"用 WorkBuddy 本地跑完需要 LLM 的部分"。LLM 不碰 API、不进 CI。
> `apply` 之后可以直接构建预览：`npm run dev` 看 `/daily/<期号>/`。

### 步骤 2.5 — 判卷（随时可跑，也能查已发布的期）

> V2 的两道 `gate` 是**出稿闸门**（覆盖、来源、结构、重复）；这里的 `audit` 是**落盘闸门**
> （正本 schema、语言、长度、handle）。两者不互相替代：`apply` 与 `confirm` 时仍会自动跑。

```bash
python scripts/daily_digest.py audit --issue <期号>                 # 查工作区
python scripts/daily_digest.py audit --issue <期号> --published     # 查 data/daily/ 里那份
```

两种严格度：新写的稿子默认 `--strict`（每条 claim 必须有来源）；
`daily.migrate` 迁移来的旧正本自动走宽松模式（没有来源只提醒，来源写错仍然算错）。
`confirm` 定稿前会自动跑一次，不过就不许定稿；确实要跳过加 `--no-audit`。

`audit` 会报两类东西，别混：

| 级别 | 例子 | 会拦定稿吗 |
| --- | --- | --- |
| 错误 | 来源 key 不存在、handle 不在名单、重复出现、副标题超 70 字、**整句写成日文** | 会 |
| 提醒 | 没有来源（宽松模式）、名单里有但本期没条目、摘要为空 | 不会 |

「名单里有但本期没条目」只算提醒是有意的：重复判定、从提及里补录，都会造成这种情况，
两者都合法。**凭空造人**会先撞上「不在名单里」。

#### 语言闸门（2026-11-06 起）

261030-g / 261105 / 261105-g 出过同一场事故：题面是中文、材料（X 推文）几乎全是日文，
模型顺着材料把 `summary`／`highlights`／`works`／`people[].summary` 整篇写成了日文，
`apply` → `confirm` → `publish` 三层都没看出来。**只靠题面写一句「请用中文」不够**，
所以现在有两道机械检查：

| 层 | 位置 | 拦什么 |
| --- | --- | --- |
| 回答落盘前 | `scripts/daily/validate.py::validate_answer()` | `daily apply` 时逐句扫回答，命中即整份作废 |
| 已发布正本 | `scripts/check_daily_site.py::check()` | build 后扫全部 `data/daily/*/report.json`，历史数据也兜住 |

判定实现在 `scripts/daily_lang.py`：**日语语法信号 ≥ 2 且中文独有标记 == 0** 才判日文。
不是「有没有假名」——站内中文稿本来就要保留 `柚木つばめ`、`『廃村少女［弐］外伝』`
这类日文原名。引号按外层成对剥离，中文标记只收简体中文独有的字词
（`出演`／`新作`／`同日` 这类中日同形词不算证据）。真实语料标定：291 句日文事故文案
召回 90.4%，1774 句干净中文文案误报 0；按整份判，三期事故全数命中。

题面规则变了要同步 `scripts/daily/cache.py::PROMPT_VERSION` +1，否则旧缓存会继续用
没有语言规则的题面。已发布正本的一次性订正脚本是
`scripts/daily_repair_language.py`（对照表 `README/reports/_archive-2026-11/daily-language-repair-2026-11-06.json`），
它只改文案字符串，`sources`／`handle`／数组顺序一个字节都不动。

### 附 — 分类出稿（旧链路，V2 不使用）

V2 的「基础层 / 精选层」已经按栏目拆开，不再走下面的分类题面；这一段只留作旧链路参考。

现在一期就是一篇（`category="all"`），所以旧链路用 `--flat`。等真要按「聊人 / 聊音声 / 聊事情」分栏时，
改用分类链路，判卷完全通用：

```bash
python scripts/daily_digest.py prompt --issue <期号>            # 每个分类一份题
#   …回答存成 out/<期号>/answer/<分类>.json…
python scripts/daily_digest.py prompt --issue <期号> --reduce   # 分类答完再出全局题（description + 今日看点）
python scripts/daily_digest.py apply  --issue <期号>            # 一次合并全部回答
```

`report.json` 的 `categories` / `insights` 两个字段就是给这条路留的，现在是空的（页面整节不渲染）。

### 步骤 2.6 — 发布（把正本搬到站点读的位置）

```bash
python scripts/daily_digest.py publish --issue <期号>
```

`out/<期号>/report.json` → `data/daily/<期号>/report.json`。三条规矩：

- **只发定稿**：`status` 不是 `confirmed` 直接拒绝——草稿进 `data/daily/` 就等于上线；
- **默认不覆盖**：已经发布过的期号再发要显式 `--force`，避免「补一句摘要」悄悄改掉一份可能被引用过的 JSON；
- **落盘前先过 schema**：字段写错在这里报，而不是等到 `npm run build`。

`publish` 还会**顺手把 `out/<期号>/report.ja.json` 一起搬过去**（有的话）；没有就打印一行提醒，
不会静默少一个出口。

发布完 `npm run build`（本地要先 `mv dist` 绕开安全删除阈值）就能看到这一期。**没有 publish 这一步，站点不会变**——这是 M4 之前最常踩的坑。

### 步骤 2.7 — 出 Ci-en 版（每期都要做，M5 起有命令）

**排在 `apply` 之后、`confirm` 之前**：日文版按已通过 `apply` 的中文正本翻译，翻译完再一起定稿。
先 `confirm` 再翻会多一次重开正本，也会让 Ci-en 版错过定稿前的检查。

```bash
python scripts/daily_digest.py ja --issue <期号>                              # 出题
python scripts/daily_digest.py ja --issue <期号> --answer out/<期号>.ja.json  # 判卷落盘
```

这一步以前是「手写 `data/daily/<期号>/report.ja.json`」，没有任何检查，也没有人负责——
261028 那期 CI 出稿之后压根没人记得写，当天就没有 Ci-en 稿可发。现在它是一道固定工序：

- **不给 `--answer` 就出题**：写 `out/<期号>.ja-task.md`，里面是中文正本 + 规则 + 输出骨架。
  题面已经标好哪些人是声优、哪些「跳过（制造商）」，还会附上本期用到的术语
  （`data/glossary.json` 里 `zh` 出现在原文的那些），避免同一个人两天两种译法。
- **给了 `--answer` 就判卷**：一次报出所有问题——`description`／`description_zh` 长度与
  **两者分句数不一致**（中日副标题要一句对一句；`hook` 不设长度上限、不参与句数判定，只拦换行）、
  `highlight_indexes` 越界或与 `highlights` 条数不等、`people` 的 handle 不在本期正本里、
  **不是声优**、顺序和中文版不一致、正文里出现 `**`／`- `／`<a>`／`<span>`／`<iframe>`，
  以及正文里写了联系邮箱（末尾那节由渲染器统一加，写了会重复）。
  通过后写 `out/<期号>/report.ja.json`（工作区，不是站点）。
- 之后 `publish` 自动把它一起搬到 `data/daily/<期号>/`。

**要点**：`highlight_indexes` 要挑掉「厂商侧独占」的看点，Ci-en 版只谈声优；`description_zh`
是中文副标题的改写（正本那句可能在讲厂商，比如「CHAOS-R 新作完工」），**改完句数要和日文那句
一样**；联系邮箱不用管，渲染器从 `profile.json` 取。字段细节见上面「Ci-en 版」一节。

写完 `npm run build`，构建日志会报「日语版缺 N 人」；`npm run check:daily` 会查标题日期与期号
是否一致、`highlight_indexes` 与 `highlights` 条数是否相等。

### 步骤 3 — 提交并推送站点仓库

```bash
# 声优版 / Galgame 版
python scripts/push_site.py -m "daily: <期号>" \
  --path data/daily/ --path data/xreader/ --path public/images/daily/ --path data/bilibili/
# Gplus 版
python scripts/push_site.py -m "gplus: <YYMMDD-gp>" \
  --path data/daily/ --path data/xreader/gplus/ --path public/images/gplus/ --path data/gplus-author-names.json
```

`--path data/xreader/` 是 2026-11-01 起加上的：那天新增的切片（`daily_prepare`
在 `git pull` 之后自动写）要跟着这一期一起进仓库，否则它只留在本机，换台机器
就退回「没有数据」。长图在 `public/images/daily|gplus/`，B 站动态正本在 `data/bilibili/`，
都是这一期的产物，要同批提交；否则页面/图会 404。

**必须带 `--path`**：不带时脚本是 `git add -A`，工作区里任何未提交的改动都会卷进这一期日报的
commit（2026-10-26 就把一篇 496 行的新访谈卷进了「docs: 抓取侧改成每天两跑」，提交信息与内容对不上）。
带上之后只提交该路径，其余改动留在工作区并打印出来。

**2026-12-08 补充（避免跨期误提交与部署盲等）**：
- 推送前跑 `python scripts/check_source_keys.py`；unresolved 必须 0，且不要用本地 `out/` 兜底解释通过。
- 声优/Galgame 的切片尽量分别用 `--path data/xreader/voice/`、`--path data/xreader/gplus/` 等更窄路径；宽泛的 `data/xreader/` 会把另一版正在 prune 的切片变更扫进本期 commit（12-07 的 471 unresolved 就是这样被放大且误判成「声优必须等 Galgame」）。
- 长图生成前先做尺寸预检：`export PATH="/c/Program Files/nodejs:$PATH" && node scripts/daily-image/render.mjs <期号> --final --measure-only`；返回 `fits:false` 时用 `--report=<out/ 下的临时快照>` 分段渲染，绝不裁剪正式 `report.json`。
- 推完后用 `python scripts/deploy_status.py --sha <commit> --wait --timeout 600` 按状态等待，不要按「1–2 分钟」猜部署时间；纯 `data/xreader/**` 修复 commit 会被 `paths-ignore` 跳过，需要手动 dispatch 或跑只含 source key 检查的校验工作流。

**不要直接 `git push`**：这台机器上它会在走到 `git-credential-manager.exe` 时被 SIGTERM 掉，
连 `--dry-run` 都过不去。`push_site.py` 换成「GCM 取 token → 临时 askpass 脚本 → 推完立刻删」，
直连会 schannel 握手失败，所以默认走 `127.0.0.1:7897` 代理（`--proxy` 可改）。

推送后 `deploy.yml` 会自动构建并部署到 GitHub Pages，**无需手动构建**。
本机 `npm run build` 会撞上安全删除阈值（单轮 ≥50 文件）而失败，真要本地构建先把 `dist` 移走。

### 步骤 4（可选）— 在站点核对

部署完成后访问：
- 列表页：`/daily/`
- 详情页：`/daily/<期号>/`
确认各段都渲染了：今日看点 → 互动 → 分类摘要 → 长图 → 洞察 → 详细（2026-11-26 起，声优 / Galgame）；原「作品动态」已经折进「详细」的「新作」按钮，点开才是逐条新作；「详细」默认只展开「新作」，点别的栏目才出现账号简介；账号主页链接带 `/all`（原创 + 转发）。「详细」里没有空链接、句子开头不再重复 @handle；副标题是一句 70 字以内的看点简报，不是「日期 + 账号名」，也没有「XX侧」。

### 日常常见问题

| 情况 | 处理 |
| --- | --- |
| 某天没有新推文 | digest 仍会生成骨架，但 `accounts` 为空；这种日子直接跳过、不发布即可（骨架页会显示「今日看点待补充」） |
| 数据还没抓到 | 先 `git pull` X-Reader 仓库，或等 CI（17:10 UTC）跑完再操作 |
| `.xreader/` 整个不见了 | 不影响出稿：`daily_prepare` 会自动改用 `data/xreader/` 的切片（最近 14 天）。要更早的数据再重建 checkout：`git clone --depth 1 https://github.com/EpsilonGG/X-Reader .xreader` |
| 想补过去的某天 | 用 `--date YYYY-MM-DD` 选数据（这一天就是期号），`--at` 只写真实发布时间；数据 append-only 会保留历史 |
| 想换 Python 解释器 | `daily.sh` 顶部 `PY="${PYTHON:-python3}"`，可改为本机 Python 路径；或直接用 `PY=... bash scripts/daily.sh` |
| `apply` 报「来源不存在」 | 回答里的 key 抄错了。合法值是 `out/<期号>/v2/base-index.json` 里的 `id`（旧链路看 `prompt/all.md` 的 `[x:…]`），不要自己拼 |
| V2 `gate base` 报「required rows uncovered」 | 有单元漏答或 `item_ids` 写错；按 `problems` 指出的 id 补对应单元，再 `merge` → `gate` |
| V2 `gate editorial` 报「no headline / rank」 | 主编答案缺 `headline` 或超过 3 条没写 `rank`；补 `decision` 说明或调整条数，不要删真实事件凑数 |
| `confirm` 说判卷没过 | 按输出的路径改正本/回答；真要让缺来源的稿子过去才用 `--no-audit`（会记一笔） |
| 构建日志出现「N 行不是合法 JSON，已跳过」 | 抓取文件里有坏行。先看是哪几行（脚本会打印 `文件名#行号`），再看 X-Reader 那边是不是写到一半被杀 |
| 金文件红了（`check:daily` 报 diff） | 先看 diff 是「版式真的变了」还是「内容真的改了」。确认是有意的，再 `npm run golden:daily:switch` 换基准；**不要为了让它变绿而无脑重抓** |

---

## 二、维护指南（改东西 / 出问题时看这里）

### 2.1 文件地图（站点仓库 `github page work`）

| 文件 | 作用 |
| --- | --- |
| `scripts/daily_digest.py` | ★ **骨架 + 既有闸门的命令门面**：`build` 出骨架，`apply` / `audit` / `confirm` / `ja` / `publish` 仍是定稿与发布入口。**不要再改 `X-rss-workspace/daily-report/digest.py`**，那是被取代的旧原型 |
| `scripts/daily_v2.py` | ★ **V2 出稿入口**：把 `scripts/` 放进导入路径后转给 `v2.cli`，让 `python scripts/daily_v2.py <命令>` 能在仓库根目录直接跑 |
| `scripts/v2/` | ★ V2 流水线：`base_index` / `prompts` / `stages` / `global_editor` / `work_candidates` / `refusal` / `assemble` / `priority` / `replay` / `cli`。只写 `out/<期号>/v2/`，最后交既有 `apply` / `confirm` / `publish` |
| `out/<期号>/v2/` | V2 中间产物：`base-index.json`、`quarantine.json`、`prompts/`、`answers/`、`gates/`、`editorial-input.json`、`state.json`、`calls.jsonl` |
| `scripts/daily_prepare.py` | ★ **自动化入口**：`git pull` 抓取仓库 → 数目标日条数（0 条退 2，只抓到一半退 5）→ 调 digest 出骨架。`--kind voice/galgame` 选哪一版（决定期号后缀、名单、读 `data/` 还是 `data-galgame/`）。确定性、无 LLM |
| `scripts/trigger_fetch.py` | ★ 用 `workflow_dispatch` **立刻**触发 X-Reader 抓取（两版），等 run 完成 → `git pull` → 验目标日覆盖到几点。`--report` 复核 cron 延迟，`--verify-only` 只查本地数据。需要 `XREADER_TOKEN` |
| `scripts/xreader_slice.py` | 把 `.xreader/` 的全量库切成 `data/xreader/<kind>/YYYY-MM-DD.jsonl`（按 JST 分日、按 `identity_key` 去重、滚存 14 天）。`daily_prepare` 拉完数据自动调它；`--date` 补单天，`--keep` 改窗口 |
| `data/xreader/` | 上面那份切片。**日报原料，不进 `dist/`**——`data/` 不在 `public/` 里，`deploy.yml` 也对它设了 `paths-ignore`。见目录内 `README.md` |
| `scripts/daily_condense.py` | 把 briefing 压成编辑视图（去 URL／互动数／纯转发，关键词优先）。5.2 万 → 1.5 万 token |
| `scripts/daily/` | M1–M4 的包：`build` / `window` / `incremental` / `dedupe` / `order` / `export` / `prompt` / `apply` / `validate` / `audit` / `confirm` / `publish` / `migrate`。V2 只复用后半段闸门；`prompt` 留给旧链路回退 |
| `scripts/daily/audit.py` | ★ M3.9 事后判卷：来源 key 是否真实、handle 是否名单内且本期有条目、长度。`confirm` 定稿前自动跑 |
| `scripts/daily_golden.py` | M4.8 金文件：抓 `.prose` 纯文本比对；基准期在 `tests/golden/current.json`，`--switch` 换基准 |
| `scripts/check_daily_site.py` | M4 出口闸门：三种产物齐全、JSON 与正本逐字节相同、两个 Feed 不混、跑金文件 |
| `schemas/report.schema.json` | 正本的唯一裁判（Python 与 Zod 都按它） |
| `schemas/generation.schema.json` | 模型回答的形状（含整期题的 `works`） |
| `tests/golden/current.json` | 金文件基准指针（`{"id": "261025"}`），换基准用 `npm run golden:daily:switch` |
| `README/reports/_archive-2026-11/daily-m5-m6-options.html` | M5（图片）/ M6（视频稿）的选型比较、代价与顺序。开工前先读 |
| `scripts/push_site.py` | 提交并推送，绕开本机 `git push` 被 SIGTERM 的问题（GCM 取 token → 临时 askpass → 推完即删）。**日报要带 `--path data/daily/ --path data/xreader/`**，否则 `git add -A` 会卷进无关改动 |
| `scripts/sync_xreader_accounts.py` | 站点名单 → `X-Reader/accounts.yaml` + `accounts.galgame.yaml`（两版分开写，只收 `active != false`）。`--check` 只比对 |
| `scripts/daily.sh` | 一键流程包装：组装骨架 → 打印 V2 出稿命令（`base` / `plan` / `merge` / `gate` / `editor-*` / `assemble`）→ 打印定稿与 git 命令 |
| `scripts/build_roster_overview.py` | 两版名单合并成一张只读总表 `README/reports/_archive-2026-11/daily-roster-2026-10.html`（四个大类 + 未入册候选） |
| `scripts/rss_to_items.py` | 把 X-rss-main 的**真实** RSS feeds（`output/feeds_processed/*.xml`）转成 NormalizedItem JSONL（账号/原文链接/内容均为真实；该 RSS 源不含媒体与互动数） |
| `scripts/sample_items/x.jsonl` | 预览/测试数据。现由 `rss_to_items.py` 从 X-rss-main 真实 feeds 生成（**真实推文**，非编造） |
| `src/content.config.ts` | `dailyReports` 集合：`glob({ base: './data/daily', pattern: '*/report.json' })` + Zod（**没有** `title` / `pubDate`，两者由期号推导） |
| `src/lib/daily.ts` | 期号解析（`parseDailyId` / `toDailyId`）、`getDailyReports()`、按月分组、`dailyPath()`、`plainText()`（`.txt` 出口） |
| `src/lib/roster.ts` | 名单查询：`nameOf()` / `displayNameOf()`，页面与 `.txt` 共用 |
| `src/layouts/DailyLayout.astro` | 日报详情页布局（复用 `BaseLayout`，含"AI 整理"徽章、纯文字版链接、上/下篇导航） |
| `src/pages/daily/index.astro` | `/daily/` 归档列表（按月分组） |
| `src/pages/daily/[...id].astro` | `/daily/<期号>/` 详情页（`getStaticPaths`） |
| `src/pages/daily/rss.xml.ts` | `/daily/rss.xml` 归档 feed（独立于主 feed） |
| `src/pages/daily/[id].json.ts` | `/daily/<期号>.json`：与正本逐字节相同的 JSON 出口 |
| `src/pages/daily/[id].txt.ts` | `/daily/<期号>.txt`：纯文字出口（GFM Markdown，复制粘贴 / M6 视频稿） |
| `src/lib/daily-plain.ts` | 纯文字版的 Markdown 排版（可脱离 Astro 测）；只做格式转换，不碰正本内容 |
| `src/config/navigation.json` | 顶部导航的"日报"入口 |
| `data/daily/<期号>/report.json` | **产出（已发布）**：站点读的正本，目录名即覆盖日 |
| `out/<期号>/report.json` | 工作区正本（草稿/已定稿），`publish` 才搬到 `data/daily/` |
| `scripts/daily/ja.py` | M5 Ci-en 版：出题（`build_task`）与判卷（`validate` / `apply`），产出 `report.ja.json` |
| `data/daily/<期号>/report.ja.json` | Ci-en 版（可选但**每期都该有**）：`.ja.txt` 出口的数据源 |

### 2.2 X-Reader 端（抓取侧）

- **仓库：** `github page work/.xreader`（= `github.com/EpsilonGG/X-Reader`，**是真正的 git clone**，`git pull` 能拿到 CI 提交的数据）。
  放仓库目录内、写进 `.gitignore`：桌面那个位置 2026-10-31 和 11-01 各被清掉一次，
  每次都要重克隆 14 MB。`daily_prepare.py` 的 `default_xreader()` 会先找 `.xreader/`，
  找不到才退回老的 `../X-rss-workspace/X-Reader`。
- **CI：两个 workflow，各管一版。** 2026-10-29 拆分，因为声优版加进 109 个社团后已经顶到单条 20 分钟超时线。
  - `update.yml`（声优版，237 个账号）：每日 **`04:05` 与 `15:05` UTC** 各跑一次，`timeout-minutes: 30`，写 `data/`。
  - `update-galgame.yml`（Galgame 版，185 个账号）：每日 **`04:15` 与 `15:15` UTC**（错开 10 分钟，避免两边抢同一个 push），
    用 `--config config/config.galgame.yaml --accounts accounts.galgame.yaml`，写 `data-galgame/`，超时 20 分钟。
  - `15:05 UTC` = **JST 00:05**，是 JST 自然日闭合的时刻——**但 run 不是那时创建的**。
    2026-10-26 ~ 10-31 的 12 次定时运行全部晚 4.2–6.9 小时（job 本身 3–19 分钟），
    所以这一天真正落地要到 JST 04:00–07:00。要当天闭合就用 `scripts/trigger_fetch.py`
    走 `workflow_dispatch`（立刻创建，5–15 分钟跑完），**别指望 cron**。
    一天两跑的理由仍在：Nitter RSS 每个账号最多返回约 20 条，单跑会丢掉话多的人最早那几条。
  - 两个库分开之后，两边 `git add` 不会互相 rebase，也不会因为一边超时拖死另一边。
- **数据：** 规范存储是 `data/items/<source_id>.jsonl`（`NormalizedItem`，**append-only**）。X 数据 `source_id` 为 `x`，
  声优版落在 `data/items/x.jsonl`（14 MB / 11438 条，最早 2016-10-13），Galgame 版落在 `data-galgame/items/x.jsonl`（5.3 MB）。
  另有 `data/accounts/`（30 MB）存每个账号的原始推文归档，日报用不到，**不进站点仓库**。
- **站点仓库里的镜像：** `data/xreader/<kind>/YYYY-MM-DD.jsonl`，最近 14 天的按日切片。
  全量库 append-only，整份提交等于每天存一份新文件（一天 20 MB），所以只切窗口内的天：
  一天约 550 KB，滚存 14 天约 9 MB，git 里 zlib 后一天约 150 KB。写入见 `scripts/xreader_slice.py`。
- **加/减监控账号：** **不要手改 `accounts*.yaml`**，它们由站点名单生成：
  ```bash
  python scripts/sync_xreader_accounts.py \
      --out "<X-Reader>/accounts.yaml" --galgame-out "<X-Reader>/accounts.galgame.yaml"
  python scripts/sync_xreader_accounts.py --out ... --galgame-out ... --check   # 只比对，不一致退 1
  ```
  只写 `active != false` 的条目，按各自名单的顺序排：`accounts.yaml` **237 个**（128 声优 + 109 社团），
  `accounts.galgame.yaml` **185 个**（178 厂商 + 7 信息号，2026-11-01 补了 akaeroCore 四个语言号与 hiro_in / AKOUtw）。
  `category` 不参与「抓不抓」，它决定条目落在页面哪个栏目，而栏目由日报页的筛选按钮分开看。
  正本里的 `accounts` 由数据**自动推导**，同样不用手改。
- **实例可靠性：** 公共 Nitter 实例大半已死（410 / 451 / 403 / 人机验证页）。2026-10-26 实测 13 个里只有 1 个能出 feed，
  `config/config.yaml` 里按「能用的排前面」重排过。`providers/nitter.py` 会校验响应**是不是 feed**——
  200 但内容是验证页时记为这个实例失败并继续下一个，否则会静默返回「今天没人发推」。
- **加 RSS / YouTube 源：** 改 `X-Reader/config/config.yaml`。⚠️ 注意：digest 当前读取 `items/` 目录下**所有** `*.jsonl`；若以后引入非 X 源，日报会混入它们。要么只传 `data/items/x*.jsonl`，要么给 digest 加 `--source x` 过滤（见 §2.6）。

### 2.3 正本 schema（`data/daily/<期号>/report.json` + `content.config.ts` 的 `dailyReports`）

两份定义必须同步：`schemas/report.schema.json`（Python 侧，`apply` / `publish` 用它校验）与
`src/content.config.ts` 的 Zod（构建期用它校验）。**只加不改**——改名字要升 `schema_version` 并写迁移。

```jsonc
{
  "schema_version": 1,
  "issue": {
    "id": "261023",                          // YYMMDD，必须和目录名一致
    "published_at": "2026-10-23T22:00:00+09:00",
    "window": { "start": "...", "end": "..." },  // JST 自然日 [00:00, 次日 00:00)
    "status": "draft | confirmed",           // publish 只认 confirmed
    "confirmed_at": "..." | null
  },
  "counts": { "items": 0, "accounts": 6, "late": 0, "skipped_duplicate": 0 },
  "description": "≤70 字，今日看点简报（写具体的人或公司，不写「XX侧」）",
  "highlights":   [{ "text": "...", "sources": ["x:123"] }],
  "insights":     [{ "text": "...", "sources": ["x:123"] }],   // 空则整节不渲染
  "interactions": [{ "text": "...", "sources": ["x:123"] }],   // 空则整段不渲染
  "works": "一段话，不带来源链接",
  "categories": [{ "id": "people", "label": "聊人", "summary": "..." }],  // 空则整节不渲染
  "accounts": ["handle", "..."],             // 正文 @提及 的链接白名单
  "people": [{ "handle": "...", "category": "", "summary": "...", "via": ["..."], "sources": ["x:123"] }],
  "provenance": { "generator": "daily.build", "prompt_version": 1, "cache_key": "", "generated_at": "" }
}
```

- **`sources` 是唯一能回溯的凭据**：页面不显示，但 `/daily/<期号>.json` 会原样输出。
- **`title` / `pubDate` 不在数据里**：由期号推导，多存一份就多一处能和 URL 对不上的地方。
- **改字段：** 先改 `schemas/report.schema.json`，再改 `content.config.ts` 的 Zod，然后：
  - `scripts/daily/build.py` 的 `build_report()`（骨架输出）；
  - `scripts/daily/apply.py` 的 `new_report()` / `_merge_people()`（合并时的兜底形状）；
  - `DailyLayout.astro` 与 `src/lib/daily.ts` 的 `plainText()`（两处都要展示新字段）。
- **没有 `draft` 字段**：草稿留在 `out/`，进 `data/daily/` 就是已发布。位置本身就是状态。

### 2.4 digest.py 与 NormalizedItem 字段映射（维护关键点）

digest 实际使用的字段：

| 用途 | 字段 |
| --- | --- |
| 推文正文 | `content`（回退 `title`） |
| 账号显示名 | `publisher`（回退 `metadata.account`） |
| "原文"链接 | `canonical_url` |
| 互动数（仅排序 + briefing） | `metadata.stats.{likes,retweets,replies,views}` |
| 媒体 | `media[].url` → 渲染为纯链接 `[媒体](url)`（**不**触发本地图片优化流水线） |
| 按日期分组 | `published_at`（回退 `fetched_at`） |
| 过滤 | `is_meaningful === false` 的条目会被跳过 |

> 若 X-Reader 改了 `NormalizedItem` 字段名，**这里是对应修改点**。`src/content.config.ts` 一般不需要动，除非你要新增对外展示的字段。

### 2.5 CI / 部署失败排查（站点仓库 `deploy.yml`）

流水线顺序：`astro check` → `test:md` → `build`（含 `optimize_images`）→ `links` → `test`。

| 阶段 | 常见原因 / 处理 |
| --- | --- |
| `astro check` 失败 | 多半是 `dailyReports` 的 Zod 与某份 `report.json` 不符（如 `description` 超过 70 字）。**目录名不是 `YYMMDD` 会在 `build` 阶段抛错**，报错信息里带期号 |
| 改了摘要但线上没变 | 忘了 `publish`：站点读 `data/daily/`，不读 `out/`。这是 M4 之前最常踩的坑 |
| 构建说「data/daily 里没有任何 report.json」 | `glob` 的 base 指错了，或 `data/daily/` 被清空。这条是硬失败——日报是每天自动发的，空了就是链路断了 |
| `test:md` 失败 | 只跑 `tests/markdown/*.test.mjs`，**与日报无关**，基本不会因日报触发 |
| `build` 失败 | 图片/链接语法问题；日报媒体只用纯链接，风险低 |
| `links` 失败 | `check_links.py` 查站内死链。日报"原文"指向 `x.com`，一般可用；若个别帖子 404 会报死链——可在 links 配置把 `x.com` 加例外，或确认链接正确 |
| `test` 失败 | Python unittest，与日报无关 |

> 本机没有 `gh` CLI 时无法在本地 poll CI 状态；直接去 GitHub 仓库的 **Actions** 页面查看运行结果。

### 2.6 成本与边界

- **整个方案零额外成本：** X-Reader 与站点的 Actions 都在 GitHub 免费额度内；不需要 VPS、不需要 LLM API key（LLM 只在本机 WorkBuddy 跑一次）。
- **Sotwe 源：** 可行性评估已判定不可行，未改动代码（见 §0 提示）。
- **LLM 自动化（可选改进）：** 若想进一步减少手动步骤，可把"步骤 2 填摘要"脚本化（例如接本地 LLM/API），但需注意这会把 key/额度带进本地流程——当前刻意保留手动，便于你审校摘要质量。

### 2.7 旧副本说明

`X-rss-workspace/daily-report/digest.py` 是早期原型，**已被 `github page work/scripts/daily_digest.py` 取代**。以后一律以站点仓库内的为准；旧文件可删除或仅留作参考，**不要基于它继续改**。

### 2.8 金文件：怎么换基准期（一条命令）

`npm run check:daily` 除了核对三种出口，还会拿一期的「正文纯文本」和快照逐字比对，
用来保证「改数据源 / 改渲染之后，读者看到的字一个没变」。

基准期**不写在代码里**，在 `tests/golden/current.json`：

```json
{ "id": "261025", "captured_at": "2026-10-26T12:11:38+00:00" }
```

换基准就一条命令（`--id` 省略时自动取 `data/daily/` 里最新的一期）：

```bash
npm run golden:daily:switch            # 换成最新一期
npm run golden:daily:switch -- --id 261025
```

它做两件事：从 `dist` 重抓一份 `tests/golden/daily-<期号>.txt`，再把 `current.json` 指过去。
旧快照保留不删——切回去是免费的，删了就得重新 build 才能抓。

**什么时候该换**：改版式（新增区块、调整顺序）且确认是有意的；或者要修改某一期的内容。
**什么时候不该换**：金文件红了但你不知道为什么红——那说明有东西变了，先查清楚。

### 2.9 可能的改进（非必须）

1. 给 `daily_digest.py` 加 `--source x` 过滤，避免以后混入 RSS/YouTube 数据。
2. V2 已取代「步骤 2 填摘要」的旧链路；下一步是用 `out/<期号>/v2/calls.jsonl` 统计端到端耗时与拒答，再决定是否继续压缩单元数。
3. 给 `daily.sh` 增加自动 `git add/commit/push`（目前只打印命令，避免误提交）。
4. `counts.items` 在迁移的七期里是 0（原始条目库已清）。只有 `261025` 的真值还能从
   `out/261025.generate.json` 里读回来（342 条），其余六期补不了——要么接受，要么在
   JSON 出口里加一句说明。
5. `report.json` 的 `categories` 仍为空（分类出稿没启用）；`insights` 只有 Gplus 用。
   页面空节不渲染，这是给分类视图留的口子，不是 bug。

### 2.10 账号级降噪（名单里的 `filter` 段）

情报站（Moepedia）和大厂官号一天能发几十条，其中大半是转发抽奖、店铺特典、
「○年前的本日发售」这种自动化回顾。它们不是不重要，是**重复**或**没有信息**。
规则写在名单的账号条目里（`daily-roster.json` / `daily-roster-galgame.json` 都支持），
由 `scripts/daily/filter.py` 在 `daily build` 时执行（`_pipeline` 里，merge 之后、`accounts` 之前）：

```jsonc
"filter": {
  "drop_kinds": ["repost"],                  // 整类丢掉
  "drop_if": ["プレゼント", "^moepedia\\.net/"],  // 正文命中就丢（正则，忽略大小写）
  "keep_if": ["予約", "発売", "周年"],          // 白名单：给了就只留命中的（空 = 不启用）
  "prefer_if": ["新作", "発売", "体験版"],      // 封顶时优先保（**不是**必要条件）
  "max_items": 5                             // 一期最多几条
}
```

五条规则按顺序：`drop_kinds` → `drop_if` → `keep_if` → `prefer_if` 排序 → `max_items` 封顶。

- **匹配用的是去掉 URL、折平换行的正文**。链接里带 `sale`、`campaign` 这类词
  很常见，拿它当证据会误伤，所以先剥掉。
- **`prefer_if` 只影响排序，不构成条件**。写成必要条件会漏掉「只写了作品名和链接」
  的真公告（实测 `【あざらしそふと＋1】…ADV『さくらぶトライアングル』` 就没有任何
  保留词）。封顶时先按「是否命中 `prefer_if`」、再按发布时间倒序取。
- **`keep_if` 是白名单，不是加强版 `prefer_if`**。给了它，没命中的条目**直接丢**，
  原因记作「不命中 keep_if（只收指定内容）」。媒体号用它：一天几十条里，杂谈、
  店铺广告、转发抽奖混在一起，黑名单永远列不全，白名单一行就说得清。
  现在只有两个号用——`@getchucom` 只收发售日历（预约／发售／体验版／特典／倒数／
  CG 更新／周年），`@bugbug_info` 只收新作介绍与周年。个人号**不设**白名单：
  他们的价值就在「想到什么说什么」，收窄了等于关掉。
- **`drop_if` 先于 `keep_if`**。一条「新作发售，转发抽奖」两个都命中 → 丢：
  抽奖部分是这条里唯一会过期的东西。白名单回答「是不是这一类」，黑名单回答
  「这一类里有没有该剔的」。
- **丢掉的条目会记进 `out/<期号>.generate.json` 的 `filtered`**（key / 账号 / 原因 /
  正文前 80 字）。「今天 Moepedia 一条都没有」必须能查：是它没发，还是规则全筛了。
  白名单尤其要这样查——`keep_if` 写窄了，表现是「这个号从没出现过」，不是报错。
- 一个号如果当天只剩这类条目，它**不会**出现在 `people` 里——不会出现「有名字没内容」的行。
- 规则写错（正则不闭合）会在 `daily build` 当场报错，不会留到线上。

**为什么不放在抓取侧**：Nitter 的 RSS 没有「只要公告」这种服务端过滤；而
`data/items/x.jsonl` 是只追加的原始库，抓的时候就丢等于永久丢失。规则放在展示侧，
改一条正则、重跑 `daily build` 就能重出任何一期，不用重新抓。

---

## 三、一句话速查

```
每天三期，一版一期；三期都走 V2，声优版多一道 Ci-en：

  0) 出骨架（--kind 决定期号后缀、名单、数据目录）
     python scripts/daily_prepare.py --kind voice      # 声优版 → 261031
     python scripts/daily_prepare.py --kind galgame    # Galgame 版 → 261031-g
     （Gplus 先 gplus_fetch → gplus_replies → gplus_slice，期号 261031-gp）
     （退出码 2 = 那天没数据 / 该版还没开始抓，跳过这一版，不要写空稿）

  1) V2 出稿（三期同一组命令）
     python scripts/daily_v2.py base <期号>
     python scripts/daily_v2.py preflight <期号>
     python scripts/daily_v2.py plan <期号>
     → 模型按 out/<期号>/v2/dispatch.json 写 answers/<栏目>/<单元>.json
     python scripts/daily_v2.py merge <期号> detailed
     python scripts/daily_v2.py merge <期号> new_works
     python scripts/daily_v2.py gate <期号> base
     python scripts/daily_v2.py editorial-input <期号>
     python scripts/daily_v2.py editor-prompt <期号>
     → 模型写主编答案 out/<期号>/v2/editor-answer.json
     python scripts/daily_v2.py editor-apply <期号> --answer out/<期号>/v2/editor-answer.json
     python scripts/daily_v2.py gate <期号> editorial
     python scripts/daily_v2.py assemble <期号>       # Gplus 加 --gplus-id Gplus_NNN
     python scripts/daily_v2.py check <期号>

  2) python scripts/daily_digest.py apply --issue <期号> --answer out/<期号>/answer/all.json
  3) python scripts/daily_digest.py ja --issue <期号>        # 只有声优版；Galgame 版跳过
     让 WorkBuddy 按 out/<期号>.ja-task.md 翻好，存成 out/<期号>.ja.json
     python scripts/daily_digest.py ja --issue <期号> --answer out/<期号>.ja.json
  4) python scripts/daily_digest.py confirm --issue <期号>   # 定稿（会再判一次卷）
  5) python scripts/daily_digest.py publish --issue <期号>   # 搬到 data/daily/（声优版连 ja 一起）
  6) python scripts/push_site.py -m "daily: <期号>" --path data/daily/ --path data/xreader/

期号：YYMMDD = 声优版，YYMMDD-g = Galgame 版，YYMMDD-gp = Gplus 版（都是 JST 被覆盖的那一天）。
      2026-10-31 → 261031 / 261031-g / 261031-gp → /daily/261031/ · /daily/261031-g/ · /daily/261031-gp/
同日第二期：261031-2 / 261031-g2 / 261031-gp2（用 --new 排号）
存档：/daily/（按月分组） 订阅：/daily/rss.xml
出口：/daily/<期号>.json（正本逐字节相同） · /daily/<期号>.txt（纯文字版，GFM Markdown）
      · /daily/<期号>.ja.txt（Ci-en，需 report.ja.json，只有声优版有）
判卷：python scripts/daily_digest.py audit --issue <期号> [--published]
回退：python scripts/daily_digest.py prompt --issue <期号> --flat（旧链路，仅 V2 故障时）
```

### 为什么同一天可以有多期

一天一期是常态，但「早上抓了一次、晚上数据补齐了想再出一版」是允许的：加 `--new`
就排成 `261031-2`，两个文件、两个网址，互不覆盖。归档列表按天**不合并**，一行一期，
第二期后面标「第 2 期」，扫一眼就知道某天出了几期。

期号不再带小时，所以重复运行不会悄悄多出一期：撞号时 `build` 直接拒绝，
要覆盖同一期得显式 `--force`。
