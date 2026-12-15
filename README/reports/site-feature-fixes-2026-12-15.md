# 功能页修正与双项目同步 · 2026-12-15

> 本次只动**站点的功能页与共享组件**，不碰日报/周报的生产口径、名单与正本数据。
> 同步到两个仓库：`EpsilonGG/epsilongg.github.io`（个人主页，含日报与周报）与
> `EpsilonGG/blog-template`（主页模板，只有笔记线与共享组件）。

## 需求与落点

| # | 需求 | 个人主页 | blog-template |
| --- | --- | --- | --- |
| 1a | 笔记主页把 AVG / 美少女游戏 / Galgame 从「游戏」里独立成一条 tag | ✅ | ✅（配置同步；示例文章用「其它」） |
| 1b | 单篇笔记左上/吸顶菜单的「首页」指向笔记主页 | ✅ | ✅ |
| 2a | 日报归档首页每页 30 期 | ✅ | —（模板无日报线） |
| 2b | 日报左侧日期栏点选后跳到当月最新一期所在页 | ✅ | — |
| 2c | 周报归档首页每页 10 期 + 同款跨页跳转 | ✅ | — |
| 2d | 单篇日报/周报补上与单篇笔记同款菜单，「首页」指向各自归档首页 | ✅（日报新增、周报改属性） | — |
| 3 | 总结并更新两项目的 README 与相关 md | ✅ | ✅ |

## 改动清单（个人主页）

- `src/config/tags.json` / `src/config/tags.ts`：封闭 tag 集合 6 → 7，新增 `美少女游戏`，与 `游戏` 并列；schema 与筛选器共用这份配置。
- `src/content/blog/*.md`：14 篇存量文章把 `游戏` 改为 `美少女游戏`（成人向 / AVG / Galgame 主题），一般游戏稿仍用 `游戏`。
- `src/components/ArticleSidebar.astro`：新增 `homeHref` 属性（默认 `/`），「首页」按钮改用该属性；不再写死个人主页。
- `src/layouts/ArticleLayout.astro`：传 `homeHref="/blog/"`。
- `src/pages/weekly/[id].astro`：传 `homeHref="/weekly/"`。
- `src/layouts/DailyLayout.astro`：引入 `ArticleSidebar` 并置于网格左栏；给 6 个 `<h2>` 补 `id`，目录按当篇实际渲染的栏目生成（Gplus 版合并为「总结」）；传 `homeHref="/daily/"` 与新旧期链接。
- `src/scripts/archive-filter.ts`：每页条数改为读 `data-page-size`（默认 10、日报 30、周报 10）；新增左侧栏 `data-toc-link` 的跨页跳转处理（目标被筛掉时先清筛选，翻页后滚动并聚焦）。
- `src/scripts/article-sidebar.ts`：scroll spy 每次按当页可见分组重算，避免 hidden 分组被误判成「已滚过」。
- `src/pages/daily/index.astro`、`src/pages/weekly/index.astro`：过滤器分别声明 30 / 10。
- 文档：`README.md` 导航补周报；`README/reports/02-home-and-notes.md`、`03-daily.md`、`04-weekly.md` 增加「现行功能口径」小节；本报告为总账。

## 改动清单（blog-template）

共享文件与个人主页保持同一口径：`src/config/tags.json`、`src/config/tags.ts`、`src/components/ArticleSidebar.astro`、`src/layouts/ArticleLayout.astro`、`src/scripts/archive-filter.ts`、`src/scripts/article-sidebar.ts`。文档：`README.md`、`README/project.md`、`README/blog-guide.md`。模板无日报/周报页面，因此 2a–2d 只落在个人主页；共享脚本里的跨页跳转逻辑仍同步，便于以后在模板里加归档页。

## 验收

- 个人主页 `npm run build`：240 页构建成功，Pagefind 索引 102 页 / 26,540 词。
- 生成物核对：`dist/blog/index.html` 出现 7 个 tag 按钮（含 `美少女游戏`）；单篇笔记侧栏 `href="/blog/"`；日报/周报过滤器分别为 `data-page-size="30"` / `"10"`；`dist/daily/<期号>/` 出现左栏与 `<h2 id>`；单篇周报 `href="/weekly/"`。
- 模板 `npm run build` 成功；`python -m unittest discover -s tests` 60 项通过；`npm run test:md` 18 项通过。
- 个人主页 `npm run test:md` 41 项通过。`npm run check` 的 15,532 个 error 全部来自 `tools/templates/` 下未纳入构建的 React 模板（本机缺 `react` 类型包），与本次改动的 `src/` 无关；`src/` 下 0 error。

## 约定（后续维护）

1. tag 是封闭集合：新增前先改 `src/config/tags.json` 并同时同步两个仓库，再改文章 frontmatter；否则 `content.config.ts` 的 schema 会让构建失败。
2. 每页条数只写在归档页的 `data-page-size`，不要在 `archive-filter.ts` 里改默认值去迎合某一个栏目。
3. 「首页」按钮一律通过 `ArticleSidebar` 的 `homeHref` 指定：笔记 `/blog/`、日报 `/daily/`、周报 `/weekly/`、其余 `/`。
4. 改共享组件/脚本时两个仓库同步提交；模板缺日报/周报页，但共享脚本仍要跟齐。
