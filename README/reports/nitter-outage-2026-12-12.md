# Nitter 实例巡检（2026-12-12 09:30–10:10 CST）

## 结论

**当前公开 Nitter 实例没有一个是可用的 RSS 源。** 不是本地代理单点故障，  
而是整个生态在 2026-12 的状态：原有 4 个实例属于同一运营方（Teapawt），  
全部被 Cloudflare Turnstile "Quick check" 挡住；新找到的实例要么要求  
Anubis 验证后仍显示「RSS feed is disabled / Profile views disabled」，  
要么上游无 token、被限流或域名已弃用。因此 261211 / 261211-gp 无法用  
真实素材出稿，不能凭空补写。

## 证据

本机经 7890 代理、以真实 roster 账号 `@Jinan_Sanzan` 的 `/rss` 路由逐一探测：  
`python scripts/gplus_fetch.py --probe --handles Jinan_Sanzan --proxy http://127.0.0.1:7890`

| 分组  | 实例                                                                                                                               | 结果                                                                                        |
| --- | -------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------- |
| 原配置 | nitter.cf / nitter.gq / xitter.gq / teapawt.org                                                                                  | 429，Cloudflare Turnstile「Quick check」；四站同一 CSP/sitekey，属同一上游                              |
| 原配置 | nitter.meowing.monster                                                                                                           | TLS 握手失败 / URLError                                                                       |
| 新候选 | nitter.xitter.cc / xnologin.com / shi.meowing.de / nitter.tiekoetter.is                                                          | 200 但为 Anubis PoW 页；解 PoW 后 Nitter 报「RSS feed is disabled」，HTML 报「Profile views disabled」 |
| 新候选 | xnotme.com / xxcancel.com / twiiit.com                                                                                           | 跳转或 HTML 页，不返回 RSS                                                                        |
| 新候选 | ruf.st（原 nitter.mizuki.st）/ nitter.netbub.com / nitter.mie.foundation                                                            | RSS 404 或上游限流                                                                             |
| 新候选 | nitter.r4fo.com / nitter.click / nitter.catsarch.com / shitter.thepixora.com / goyimx.com / teapaw.org / teapawt.net / xitter.cf | 403/429/握手失败                                                                              |

服务端交叉验证：Status.d420.de 在 2026-12-11 23:07 UTC 将所有列示实例标为不健康；  
WebFetch 直连 `nitter.mie.foundation/NASA/rss` 返回「Instance has been rate limited」，  
`nitter.cf/NASA/rss` 返回 502，`nitter.xitter.cc/NASA/rss` 返回「RSS feed is disabled」。

另试过 Anubis PoW 求解（difficulty=4，约 0.1–0.5 秒可解，cookie 写入成功）、  
Google Translate 代理、allorigins / codetabs / Jina / CORS 中继、Twilog 归档、  
Wayback CDX（无 12-11 RSS 快照）、本机 Chrome + CDP（Turnstile 控件未渲染），  
均无法拿到有效推文数据。

## HTML 路由复测（用户要求）

用本机 Chrome（走 7890 代理）逐一打开 `/<handle>` 而不是 `/rss`：  
Teapawt 四站仍停在 Turnstile「Quick check」；Anubis 站在浏览器内自动解 PoW 后  
显示「Profile views disabled」；`nitter.xitter.cc` 报「no auth tokens / rate limited」；  
`ruf.st`、`nitter.netbub.com`、`nitter.privacyredirect.com` 停在验证页；  
`nitter.catsarch.com` 说账号已停；`nohup.cz` 无 token。**没有任何站点给出  
timeline-item 或 status 链接。**

按用户要求把 `goyimx.com` 提到活跃列表：它的 JS 检查在浏览器里能通过，

|                                                     |                            |
| --------------------------------------------------- | -------------------------- |
| 但随后所有账号（含 NASA）都返回「Rate limited                     | GOYiM-X」/「Our shabbos goys |
| are all busy」，RSS 同样不可用。故标记为活跃但低优先级，恢复与否由 `--probe` |                            |
| 的实际 item 数决定。                                       |                            |

## 用户补充的运维口径（2026-12-12）

- `teapawt.org` / `nitter.gq` / `nitter.cf` / `xitter.cf` 视为 **HTML 可用实例**：  
  RSS 可能 429，但浏览器过一次 Cloudflare Quick check 后 profile HTML 可能恢复。  
  四站已全部放入活跃 `ENDPOINTS`；`gplus_replies.py` 自动沿用该列表抓 HTML。
- `nitter.netbub.com` 视为 RSS 不健康但可用的 HTML 备用，已入活跃列表末段。
- 以后 Nitter 全线失效时先看 \*\*<https://status.d420.net\*\*（实例健康跟踪），>  
  再决定是否重排 `ENDPOINTS`；不要只看本地代理能否连通。

## 00:10 GitHub 抓取的 200 为什么没有变成数据

回看 Actions run `48821898576` / `48821905255`（2026-12-11 16:10 UTC = 北京 00:10）  
的完整日志，答案很明确：**HTTP 200 是验证页/中转页，不是 RSS 或 timeline**。

- `nitter.tiekoetter.com`、`nitter.xitter.cc`、`tw.eir-nya.gay` 等返回  
  `HTTP/1.1 200 OK`；X-Reader 的 `providers/nitter.py::_looks_like_payload()`  
  检查 RSS 是否含 `<rss`/`<channel`、HTML 是否含 `class="timeline`，并过滤  
  Anubis / Cloudflare / “Just a moment” 关键字。日志逐账号给出的判定是  
  `challenge/interstitial (200 but not a payload)`。声优 run 里有 409 行  
  `HTTP/1.1 200 OK`、815 行 challenge 判定、58 个账号 `all providers failed`；  
  Galgame run 是 294 / 588 / 42。
- 每个账号把 14 个实例的 RSS 与 HTML 两条路由都试完，仍全失败；  
  `nitter.cf` 是 429，`xcancel.com` 是 451，`nitter.net` 是 410，  
  `nitter.meowing.monster` 等 DNS 已解析失败。
- 两个 run 在 30 分钟上限（16:40:40 / 16:30:40）被取消；`report.json` 被  
  截断，Summarise 步骤读 JSON 抛 `JSONDecodeError`。Commit 步骤仍提交了  
  58 / 42 行**失败记录**（`data/runs/2026-12-11.jsonl` /  
  `data-galgame/runs/2026-12-11.jsonl`），不是推文数据。
- 所以“看到 200”和“抓取成功”不是一回事：200 只证明隧道/反爬页面响应了，  
  X-Reader 只认能解析出 `<item>` 或 `timeline-item` 的 payload。

## 实例表已同步到 GitHub

- 2026-12-12 10:40 CST 通过 GitHub API 将本地  
  `out/xreader-local/repo/config/config.yaml` 提交到 `EpsilonGG/X-Reader` main，  
  commit `4fb92f1`（父提交 `9b0c46b`）；远端文件与本地逐字节一致。
- 已派发两路验证：完整抓取 `update.yml` / `update-galgame.yml`（run 见  
  `out/github_fetch_20261212.log`），以及 `probe-nitter.yml`（`re_re_tsubame`，  
  limit 5），用 GitHub 的干净出口直接复测 RSS/HTML。

## 代码变更

- `scripts/gplus_fetch.py`：新增 `--probe` / `--probe-html`，分别只在解析出真实  
  RSS item 或 timeline-item 时才判定实例可用；用户指定的 HTML 实例与 RSS 备用  
  列入活跃 `ENDPOINTS`，其余新实例列入 `CANDIDATES`；默认代理端口从  
  7897 改为当前在用的 7890，`pick_proxy` 只探测前 4 个实例。
- `scripts/gplus_replies.py`：复用 `gplus_fetch.ENDPOINTS`，不再维护第二份列表。
- 恢复出稿的前提：至少有一个实例在 `--probe` 中 items > 0，或改用可用的  
  X API / 登录态数据源。

## GitHub 复测结果（同步后 10:41–10:44 CST）

- `probe-nitter` run `48920719574`（`re_re_tsubame`，GitHub 直连出口）成功跑完探针，  
  但 **`rss=ok: 0/33`**，因此没有进入真抓阶段。
  - 现役 endpoints：`0/20` 可用。用户点名的 Teapawt 四站 + `xitter.cf` 全是  
    `http-429`；`nitter.netbub.com` 是 `http-403`；`goyimx.com` 是  
    `not-feed`（RSS 21 KB 拦截页，HTML challenge）。
  - 候选名单：`0/21` 可用；Anubis 站全部 challenge，`ruf.st` 404，  
    `xnotme.com` 不是 feed。
  - HTML 路由也没有一个给出 timeline：最好也只是 `nitter.net` 的  
    `no-timeline 12`，其余是 challenge / 403 / 429 / unreachable。
- 完整抓取 run `48920697199`（声优）/ `48920704972`（Galgame）已派发，  
  但探针已经证明 33 个实例无一返回 payload，继续跑到 30 分钟超时没有意义，  
  于 10:43 主动取消；两次都以 `cancelled` 结束。
- 结论：**把实例表同步到 GitHub 也没有改变结果**。问题不在本地代理，而在上游  
  没有可用的公开 Nitter feed。1211 两期仍不能靠这条链路补齐。

## 对 1211 两期的影响

- `data/xreader/voice/2026-12-11.jsonl` 仅 18 条 / 8 个账号 / JST 00:00–00:30；
- `data/xreader/gplus/2026-12-11.jsonl` 不存在；
- 两次 CI 派发（48836502981 / 48836510388）均 cancelled；本地 8 分片抓取新增 0 条。
- 10:20 起本机 7890 代理也停止监听，环境代理 58419 返回 CONNECT 502，直连超时；  
  `pick_proxy()` 已改为依次探测 7890 / 7897 / 环境代理 / 直连。

按既有规则（不造残稿、不把 12-10 缓存当 12-11 发），原本 261211 与 261211-gp  
都要跳过；261211-g 已发布且线上 200，无需重做。

## 后续处置（用户批准后 10:52–11:0x CST）

- 声优版：用已提交脚本刷新 `data/xreader/voice/2026-12-11.jsonl`，从旧 18 条补到  
  **56 条 / 19 个账号**，但最后一条仍停在 **04:16 JST**（距 24:00 约 19.7 小时）。  
  `daily_prepare.py --kind voice --date 2026-12-11 --no-pull --no-slice --allow-partial`  
  退出 0；用户明确确认接受残稿后，V2 全流程出稿：10 条看点 / 6 部作品 / 3 条互动  
  / 17 人详细，附 Ci-en 译文与长图。
- 推送 `ec81536`，Actions `48923007034` success；  
  `/daily/261211/`、`.json`、`.ja.txt`、长图均线上 200。  
  定稿前 3 条事实复核告警均为名单显示名替换（ayakaigasaki69 / poplar_berm / hoshinora1212）  
  的假阳性，已逐条核对后用 `--accept-fidelity-review` 定稿。
- Gplus 版：`gplus_reuse.py` 从 X-Reader 缓存回灌 71 账号 / 541 条，但落在 12-11 JST  
  的只有 **27 条 / 17 个账号**，最后一条 03:38 JST；公开探针仍 0/33 可用。  
  不足以支撑一期真实日报，**261211-gp 继续跳过**，不用残料硬凑。

