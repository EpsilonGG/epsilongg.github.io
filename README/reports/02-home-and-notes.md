# 02 · 个人主页与笔记

> 对应板块：`/`（首页）、`/me/`（名片）、`/morelinks/`（链接库）、`/blog/`（笔记）
> 摘要日期：2026-11-17 · 原始报告存 `_archive-2026-11/`，未删除

## 板块结构

**个人主页**是纯手写配置，不自动、不进日报管线：

- `src/config/site.json` — 站点名、URL、导航
- `src/config/profile.json` — 个人简介、头像（`/me/`）
- `src/config/links.json` — 链接库（`/morelinks/`），四种排版可选
- `src/config/works.json` — 作品条目（`works[]`，432 条，目前全无 `sources`）
- `src/pages/index.astro`、`me.astro`、`morelinks.astro` — 三个静态页

**笔记**是 `src/content/blog/*.md`，文件名即 URL；`draft: true` 的文章不发布、不进归档/RSS/sitemap。译名规范见 `README/translation-style.md`，词表 `data/glossary.json`。

这一板块的原始报告只有 1 份——因为它是手写的，不需要调查性产物；改配置看 `README/project.md` 的第 4、5 节即可。

## 现行功能口径（2026-12-15 修正）

**标签是封闭集合**，真源 `src/config/tags.json`，schema（`src/content.config.ts`）和筛选器（`src/pages/blog.astro`）共用同一份。当前七类：

```
翻译访谈 / 视觉小说 / 美少女游戏 / 游戏 / 画集 / 声优 / 其它
```

- **「美少女游戏」与「游戏」并列**（2026-12-15）：成人向 / AVG / Galgame 相关的文章归 `美少女游戏`，一般游戏（主机/手游/独立/业界）归 `游戏`。两者是筛选器上两个独立按钮，不再从「游戏」里翻黄油稿。改动同时落到 `src/config/tags.json`（两项目一致）、`src/config/tags.ts` 的说明，以及 14 篇存量文章的 frontmatter（`automaton-crymelight-mugenzakura`、`cien-chipshishi`、`bugbug-watanabe`、`fanbox-watanabe-*` ×6、`gamespark-piper-of-dawn`、`mistilteinn-debanking`、`weibo-uchikoshi-broken-keys`、`ymgal-galgame-planning-guide`、`mages-asada-makoto`）。新文章按内容选其一；放不进具体分类仍写 `其它`。
- **单篇笔记的侧栏「首页」指向 `/blog/`**（2026-12-15）：`ArticleSidebar` 的 `homeHref` 属性决定落点，默认 `/`（个人主页）；`ArticleLayout` 传 `/blog/`，单篇日报传 `/daily/`，单篇周报传 `/weekly/`。侧栏仍在网格第 1 列，窄屏折成正文上方的吸附工具条。

## 唯一一份调查：笔记页底部分类模块

**结论：暂缓，现在不做。**（调查日期 2026-10-24）

- 全站当时只有 4 篇正式文章；按现有标签切，最细一层「声优 / 剧作 / 画集 / 视觉小说」每类正好 1 篇——一个每格只装一篇的「分类格子」，和正上方的文章列表是同一份内容。
- 加分类会和现有标签筛选打架，信息量撑不起来。
- 值得做的时间点：文章到 12 篇、且至少 4 个主题各有 3 篇以上。若只是想让访客「一眼看到有哪些主题」，有约 20 行代码的低成本做法（原报告第 5 节方案 B），不必动数据结构。
- 该方案**未采纳**；但已发布页 `public/docs/project-status.html` 引用了它作为判断依据，所以原始报告保留。

## 已知遗留（属全局待办，记在这里方便对照）

- `works[]` 的 432 条没有 `sources`，将来做「一句话对应哪条原推」时从 `out/clauses/**` 反补，不回改日报正本。
- 笔记页/首页的字体本地托管在 `public/fonts/`；中文用系统回退（PingFang SC / 微软雅黑），是有意取舍。

## 原始报告

| 原始报告（在 `_archive-2026-11/`） | 内容 | 状态 |
| --- | --- | --- |
| `category-module-proposal.html` | 笔记页底部分类模块可行性调查（2026-10-24） | 未采纳，留作决策痕迹；被已发布页引用 |

> 该原始报告曾被 `public/docs/project-status.html` 与 `public/docs/dailyrp-projectstatus.html` 按 `README/reports/…` 路径引用，本次已同步改到归档路径，未影响线上页面内容。
