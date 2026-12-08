# EpsilonGG 日报生产流水线性能审计报告

> 审计基准：2026-12-07 三期日报（JST 数据窗口；CST 执行 23:10:28 → 02:09:11）。
> 总耗时：2 小时 58 分 43 秒。
> 审计范围：抓取/切片、V2 基础单元、主编、发布、长图、推送、CI/部署、三期调度、自动化恢复；以及「声优基础单元独立上传失败」专项。
> 审计方式：真实 CLI/源码、Git 对象、Actions 记录、会话时间线、产物文件的交叉核对。**第一阶段未修改任何生产代码。**
> 证据边界：模型内部 token、推理耗时、并发额度无法从现有日志精确还原；下文明确区分「已验证」与「推断/待埋点」。

---

## 1. 完整生产流程图（依据真实实现）

```text
[自动化 23:10，单任务串行三期]
        │
        ├─ Step 0 抓取：trigger_fetch.py / gplus_fetch.py
        │      └─ daily_prepare.py
        │            ├─ pull → xreader_slice.refresh()  ← 40 天窗口 + prune()【数据风险点】
        │            └─ 覆盖闸门（是否复用已有产物）
        │
        └─ 对每期（voice → galgame → gplus，严格串行）：
               │
               ├─ daily_v2.py base → base-index.json
               │      └─ 按 people/works 打包 d-NN / w-NN 单元（48KB/120 行/20 组）
               ├─ daily_v2.py preflight → quarantine.json（成人向/敏感原文隔离）
               ├─ daily_v2.py plan → state.json + prompts/detailed/*.md + dispatch.json
               │
               ├─【外部 Agent 调用，V2 CLI 本身不调用模型】
               │      ├─ detailed 单元 × N：逐单元读 .md，写 answers/detailed/<unit>.json
               │      ├─ new_works 单元 × 1：同上（拒答走 refuse 记账 + 收紧题面重试）
               │      └─ 每个单元都是独立的 Agent 工具调用，序列见 §3.1
               │
               ├─ daily_v2.py merge（detailed、new_works）
               ├─ daily_v2.py gate <issue> base
               │      └─ 写 enriched-index.json、gates/base.json，解锁 editorial
               │
               ├─ daily_v2.py editorial-input → editorial-input.json（约 530KB）
               ├─ daily_v2.py editor-prompt → 再次重建 editorial-input.json + GLOBAL.md（约 81KB）
               ├─【外部 Agent 调用】全局主编 1 次 → answers/editorial/GLOBAL.json
               ├─ daily_v2.py editor-apply → 4 组 answers/*-merged.json
               ├─ daily_v2.py gate <issue> editorial → production_ready
               ├─ daily_v2.py assemble → answer/all.json / out/gplus/reports/Gplus_NNN.json
               ├─ daily_v2.py check（只读 gate 状态）
               │
               ├─ legacy 出稿：daily_digest.py apply → ja --answer → confirm → publish
               │      └─ confirm 含 fidelity review（advisory，可 --accept-fidelity-review）
               │      └─ publish 含 schema/覆盖检查；Gplus 走 gplus_publish.py
               │
               ├─ 长图：scripts/daily-image/render.mjs 或 scripts/gplus-image/render.mjs
               │      → Playwright(msedge, DSF=2) fullPage PNG → sharp WebP q92/effort6
               │
               └─ scripts/push_site.py --path ... → git commit + push（7897 代理）
                      └─ GitHub Actions deploy.yml：paths-ignore: data/xreader/**
                             └─ npm test（含 source key 全量解析）→ astro build → deploy
```

关键实现位置：

| 环节 | 入口/文件 |
|---|---|
| V2 CLI | `scripts/daily_v2.py`、`scripts/v2/cli.py` |
| 基础索引/打包 | `scripts/v2/base_index.py`（`_pack_units` 160-233） |
| 单元题面 | `scripts/v2/prompts.py`（`build` 260-426） |
| 状态/闸门 | `scripts/v2/stages.py`（plan 462-512、base_gate 218-312、editorial_gate 315-459） |
| 主编输入/题面 | `scripts/v2/global_editor.py`（build_input 143-218、build_prompt 221-276） |
| 组装 | `scripts/v2/assemble.py`（182-443） |
| 排他与优先级 | `scripts/v2/priority.py`（64-182；Galgame/Gplus 必须等声优发布） |
| 发布 | `scripts/daily/publish.py`、`scripts/gplus_publish.py` |
| 源键解析 | `scripts/daily_clauses.py::SourceResolver`（205-386） |
| 切片留存 | `scripts/xreader_slice.py`（KEEP_DAYS=40；refresh 141-199、prune 123-138）、`scripts/gplus_slice.py` |
| 长图 | `scripts/daily-image/render.mjs`、`scripts/gplus-image/render.mjs` |
| 部署 | `.github/workflows/deploy.yml`、`scripts/push_site.py` |

**必须串行**：同一期的 `base → plan → merge → gate base → 主编 → gate editorial → assemble → publish`（严格产物依赖）；三期间还有 `priority.py` 的显式发布顺序锁。
**可以并行但当前未并行**：同一期内相互独立的 detailed / new_works 单元答题；不同期的抓取与本地答题（发布仍须串行）；部署等待与其他期的本地处理；主编输入构建与无关的单元重试。
**重复计算**：`editorial-input.json` 每次至少重建两次；`preflight` 在 CLI 与 `prompts.build` 各跑一次；`work_candidates` 全量重扫原文后又被主编输入清理掉；`gate base` 多次读写 `base-index/enriched-index`。
**外部等待**：抓取连接失败后的定时重试、部署轮询（12-07 收尾 6:21）。

---

## 2. 阶段耗时统计（已验证：来自 12-07 时间线与会话记录）

| 阶段 | 起止（CST） | 耗时 | 等待/执行 | 模型调用（可见） | 备注 |
|---|---|---:|---|---:|---|
| 自动化触发/429/抓取恢复 | 23:10:28–23:24:45 | 14:17 | 含后台等待、用户取消 | 0 | 用户取消的后台抓取未重启 |
| 声优基础单元+merge+base gate | 23:25:35–23:57:20 | 31:45 | 子代理按序返回 | 11（10 detailed + 1 new_works，含 1 次拒答重试） | 无法从现有日志精确拆推理/调度 |
| 声优主编输入/答案 | 23:57:20–00:03:16 | 05:56 | 1 次主编 Agent | 1 | editorial-input 重建两次 |
| 声优 apply/gate/assemble/check/日文/confirm/publish/长图 | 00:03:16–00:11:47 | 08:31 | 本地为主 | 0 | fidelity 8 flags 经核对为 advisory |
| 声优推送 | 00:11:47–00:12:56 | 01:09 | Git/Actions | 0 | `fcf4ead`；CI 随后失败 |
| Galgame 基础单元+merge+base gate | 00:12:56–00:38:11 | 25:15 | 与 CI 修复/部署轮询**重叠** | 6（5 detailed + 1 new_works） | 真正重叠发生在 00:16:57–00:38:27 |
| CI 源键修复+手动 dispatch | 00:16:57–00:25:19 | 08:22 | 与 Galgame 答题重叠 | 0 | `e678725`；471→0（本地复现值） |
| 部署轮询 | 00:25:19–00:38:27 | 13:08 | 后台等待；与答题重叠 | 0 | 一次轮询超时但部署继续 |
| Galgame 主编 | 00:38:11–00:43:26 | 05:15 | 1 次主编 Agent | 1 | apply 曾因 handle 拒绝 |
| Galgame apply/publish/长图返工 | 00:43:26–00:47:12 | 03:46 | 含临时裁剪重渲染 | 0 | 正本备份→临时裁剪→还原 |
| Gplus 抓取/切片/闸门/base | 00:47:12–00:51:05 | 03:53 | 本地+网络 | 0 | 489 items / 14 detailed |
| Gplus detailed+merge+base gate | 00:51:05–01:41:05 | 50:00 | 子代理按序返回 | 15（14 detailed + 1 new_works） | 最长单一区间 |
| Gplus 主编 | 01:41:05–01:52:54 | 11:49 | 1 次主编 Agent（highlights/insights 分开） | 1 | GLOBAL.md 81KB |
| Gplus apply/assemble/publisher 三轮修复/长图/推送 | 01:52:54–02:00:35 | 07:41 | 3 轮返工 | 0 | 23+16+残余错误逐批暴露 |
| 收尾部署轮询/页面检查/记忆 | 02:00:35–02:09:11 | 08:36 | 后台轮询 6:21 | 0 | 最终 run 47885438313 成功 |

**数据缺失（必须补充埋点）**：模型内部推理与 token 数、Agent 派发排队时间、每次调用重试次数、429 次数、并发上限、CI/部署排队与执行拆分。现有 `calls.jsonl` 的时间戳是一秒级补记，不可当作真实单元耗时。

---

## 3. 瓶颈排名与根因（按实际影响排序）

### B1｜Gplus 14 个 detailed 单元串行（50:00） — P0/P1
- **已验证根因**：V2 CLI 无模型调用、无并发原语（`scripts/v2/**` 无 Agent/subprocess/asyncio/thread）；会话 JSONL 中 37 次 Agent 调用均为独立 step，逐条返回。自动化 prompt 明文写「逐单元作答」，并以三期严格串行为默认。
- **不是根因**：单元题面过大（实测单单元 1.9–27.2KB，预算 48KB）、本地数据处理（merge/gate 秒级）、模型额度限流（本区间未见 429；429 发生在开场）。
- **风险**：盲目把并发提到 14 会放大 429、内容过滤拒答和修复成本；建议默认并发 3，可配置，单元级超时与失败隔离。
- **预计收益**：若单单元平均 ~3 分钟且调度开销稳定，并发 3 理论可把 50 分钟压到约 18–22 分钟；**必须用真实重跑测量**，不承诺。

### B2｜声优基础单元串行（31:45）、Galgame（25:15） — P1
- 同 B1；另有 new_works 拒答后收紧题面重试（23:52–23:55），说明敏感内容隔离必须保留，重试不能绕过 quarantine。
- 声优单元多（10 个）但每行输入更小；Galgame 单元 5 个但过滤/隔离规则多。

### B3｜源键留存破坏 CI（8:22 修复 + 13:08 重叠轮询） — P0
- **已验证根因**：`xreader_slice.py` 的 40 天窗口 `refresh()` 直接重写整日切片，再 `prune()` 删除窗口外文件；删除前**没有**任何引用完整性检查。`daily_prepare.py` 每次 pull 后自动执行；`push_site.py --path data/xreader/` 会把所有 kind 的切片变更一并提交。
- 发布报告仍引用被删切片；CI 无 `out/*.generate.json`（`.gitignore:34`），`SourceResolver` 的 generate 兜底只在本地生效 → 本地假通过、CI 失败。
- Git 对象重建：`fcf4ead` 树 352 unresolved；当时工作区（Galgame 切片也被并发 prune）复现 471；`e678725` 恢复后 0。CI 日志正文因 401 未能取回，**471 为本地复现值而非已证实的 CI 计数**。
- 402 个 `x:` key 同时出现在 voice/galgame 切片，跨种类删除会误伤声优报告。
- **这不是「声优基础单元不能独立上传」**：详见 §7 专项。

### B4｜Gplus publisher 三轮返工（约 4:13 + 主编 11:49） — P0
- **已验证根因**：三条硬规则只存在于 `gplus_publish.py::check`（77-130），V2 的 base_gate/editorial_gate 均不检查；全局主编题面（`global_editor.py:232-260`）未引用共享规则，`editorial-input.json:210-214` 还指向两个不存在的 highlights/interactions 规则文件。
- publisher 内部虽收集全部错误，但 `main()` 只打印前 12 条（156-163），23+16+残余错误必然分批暴露。
- publisher 用的显示名表是 `data/gplus-author-names.json`，V2 题面注入的是 `account_names`（含 `RT @… (by @…)` 原始串），二者不一致。
- `assemble.py:388` 直接写 `status: confirmed`，Gplus 没有 legacy confirm/validate 这一道拦截。
- Galgame 也出现 `bili_41883712` 混入叙述；`daily/validate.py` 只拦 `bili_<uid>`，无通用 `@handle` 规则。

### B5｜主编输入重复构建与冗余（每期至少两次） — P1
- `editorial-input` 与 `editor-prompt` 都调用 `global_editor.build_input()`；若 plan 重跑还会再触发两次。
- `editorial-input.json` 约 530KB：`source_index` 70KB、`detailed_groups` 154KB、`core_facts` 176KB，后两者源自同一批 detailed 结果，显著重叠。
- `_sha()` 含 `generated_at`，同一内容重算 hash 也变化，缓存无法命中。
- `prompts.py:367-385` 的 editorial 分片代码被 `:324-346` 的 early return 变成死代码。

### B6｜长图 WebP 高度超限返工（1:23） — P1
- 渲染器固定 DSF=2、fullPage PNG → sharp WebP q92/effort6；高度测量发生在截图**之后**（`render.mjs:316-318`），没有任何预检、断言、分段或备用格式。
- 日志「5612px @2x」其实是 CSS 高度；实际文件 11224px。三者实际尺寸：261207 = 2160×12598；261207-g = 2160×11224；261207-gp = 2160×12682。WebP 上限 16383px/边（libwebp 14 位字段，外部事实）；失败那次 CSS 高度必 >8191.5px，精确值未留存。
- 渲染器只读 `data/daily/<issue>/report.json`，本身不写报告；12-07 的临时裁剪是人工在仓库外做的，已还原且备份与正本字节一致。

### B7｜部署等待与路径过滤（6:21 + 手动 dispatch） — P2
- `deploy.yml` 的 `paths-ignore: data/xreader/**` 使纯切片修复必须手动 dispatch；`concurrency` 只排队不去重；`push_site.py` 无自动 dispatch。
- 无部署状态脚本；`trigger_fetch.py` 有 GitHub API 轮询示例（针对 X-Reader 仓），但站点部署仍靠 15 秒 sleep 轮询。
- 6:21 是 GitHub 排队+构建的真实等待，不是程序 bug；**不可误算为执行耗时**。

### B8｜三期严格串行与调度恢复 — P2
- 自动化 `f1fe582b` 每日 23:10 单任务跑三期，`priority.py` 强制 voice 发布后才能启动其余两期；抓取失败有 23:40 重试、push 最多重试两次；无 source-key 预检、无部署状态检查、prompt 仍写「1–2 分钟部署」。
- 取消的后台任务不会被重启（12-07 已遵守）。

---

## 4. 优化方案分级

### P0（必须优先）

| 编号 | 当前实现 | 根因 | 目标实现 | 涉及文件 | 预期收益 | 质量风险 | 回滚 | 验证 |
|---|---|---|---|---|---|---|---|---|
| P0-1 | 40 天 `prune()` 直接删切片；生成后才由 CI 发现 | 无删除前引用检查 | 删除/覆盖前按「仅切片」解析器检查被引用 key；未通过则保留文件并报警；新增严格预检命令，本地与 CI 同口径 | `scripts/xreader_slice.py`、`scripts/gplus_slice.py`、`scripts/daily_clauses.py`、`scripts/check_source_keys.py`（新）、测试 | 消除反复 8–25 分钟修复与一次失败部署 | 保留过期切片会增大仓库；不会放宽检查 | 还原守卫调用即可 | 用 git blob 在 `fcf4ead`/`e678725` 重算 unresolved，断言 352→0；测试模拟删除 |
| P0-2 | 规则只在 publisher，错误只打印前 12 条 | 生成/闸门无规则，错误分批 | 共享规则谓词 + 独立 `preflight` 一次性列出全部错误；publisher 最终检查不变且打印全部错误 | `scripts/publish_rules.py`（新）、`scripts/preflight_publish.py`（新）、`scripts/gplus_publish.py`、`scripts/v2/global_editor.py` | 消除 Gplus 三轮返工约 4 分钟及来回 apply/gate 成本 | 纯只读预检；规则不得放宽 | 保留 publisher 原路径，移除 preflight 调用即可 | 构造 23+16 错误样本断言一次列全；publisher 原测试全绿 |
| P0-3 | 声优推送扫全 `data/xreader/`；切片修复被 path-ignore 忽略 | 范围过宽 + 触发盲区 | 按 kind 限定 push 路径；切片修复推送显式 dispatch 或独立校验工作流 | `scripts/push_site.py`、自动化 prompt、`.github/workflows/deploy.yml` | 防止 12-07 类失败；减少误部署 | 需要 PAT Actions 权限（现有 PAT 已具备） | 恢复原 path 参数 | `git diff --cached --name-only` 断言只含本 kind |

### P1（重要优化）

| 编号 | 当前实现 | 目标实现 | 涉及文件 | 预期收益 | 风险/回滚/验证 |
|---|---|---|---|---|---|
| P1-1 | detailed 单元逐条 Agent 调用 | 受控并发（默认 3，可配）、单元级超时/重试/独立结果、merge 等全部完成 | 自动化 prompt（操作层）+ `scripts/v2/` 批次清单与状态记录 | Gplus 50 分钟区间有望降至约 20 分钟（待实测） | 429/拒答风险；低并发起步、失败单元单独重跑、已成功单元不重算；测试覆盖批次边界与 merge 等待 |
| P1-2 | 主编输入重建两次、hash 含时间戳、规则文件悬空 | 复用已生成输入；hash 排除时间戳；修规则路径；把归属/显示名规则写入主编题面 | `scripts/v2/global_editor.py`、`scripts/v2/prompts.py` | 每期省一次 530KB 构建与一次多余模型上下文误导 | 只影响题面构造；测试断言输入可复用且规则路径存在 |
| P1-3 | 长图先截图后测量、无预检 | 截图前测量 CSS 高 × DSF；`--measure-only`；`--report=` 隔离渲染数据；超限时给出明确失败码，分段策略保持内容完整 | `scripts/daily-image/render.mjs`、`scripts/gplus-image/render.mjs`、`scripts/daily/image.py` | 避免一次失败+裁剪+两次推送（约 2 分钟/期） | 浏览器字体差异；用实测浏览器测量，不做算术猜测；测试断言不写正式报告 |
| P1-4 | fidelity 日期格式误报、单一 review sink | 归一化 `2027.01.08` 等格式；每个答案独立 sink；insights 纳入检查 | `scripts/daily/validate.py`、`scripts/daily/cli.py` | 减少 confirm 前人工核对 | advisory 规则，不放宽硬闸门；测试覆盖等价日期 |

### P2（长期优化）

| 编号 | 目标 | 涉及文件 | 验证 |
|---|---|---|---|
| P2-1 | 每期 `performance.json` + 自动摘要，阶段级数据可跨期比较 | `scripts/performance.py`（新）、自动化 prompt | 对 12-07 三期回填 observed 数据并断言字段完整 |
| P2-2 | 用 `GET /actions/runs?head_sha=...` 状态驱动等待替代盲轮询 | 新脚本 + 自动化 prompt | 用已知 run ID 验证查询与结论解析 |
| P2-3 | 合并/去重部署、事件驱动通知 | `deploy.yml`、自动化 | 保留 `cancel-in-progress: false`，避免取消在跑的部署 |
| P2-4 | 为模型调用补 token/重试/并发埋点 | Agent 调用层、`calls.jsonl` 写入点 | 与账单/会话记录对照 |

---

## 5. 声优基础单元独立上传失败专项调查

### 5.1 结论

**未发现「声优基础单元必须等 Galgame 完成」的代码依赖；历史故障的真实根因是切片留存删除报告仍在引用的 source key，并在第一次触发 CI 的推送上暴露。**「等 Galgame 后一起推成功」是时间相关误判：修复动作是恢复切片 + 手动 dispatch，而这两件事恰好与 Galgame 基础单元完成时间重叠。按用户要求，**在获得可复现的独立上传失败证据前，保留「未证实为声优独立上传缺陷」状态**，并以 §5.4 的隔离测试持续监控。

### 5.2 两种场景逐项差异（已验证）

| 项目 | 场景 A：声优推送 `fcf4ead` 00:11:51 | 场景 B：用户观察到的「一起上传成功」 |
|---|---|---|
| 实际 commit | 声优报告×2 + 长图 + 全 `data/xreader/` 变更（删 voice 10-26..29，重写 12-01..12-08） | 无合并 commit。`e678725` 00:24:37 仅恢复切片（含 Galgame prune）；`c626d2d` 00:45:12 仅 Galgame 报告；`1143780` 00:46:40 仅图片 |
| staged files | `--path data/daily/ --path data/xreader/ --path public/images/daily/ --path data/bilibili/` | 修复用 `--path data/xreader/`；Galgame 用同样宽路径 |
| git add/commit/push | 均成功，远端有 `fcf4ead` | 均成功 |
| 异步写入 | 未发现未完成写文件；Galgame prepare 并发跑并继续 prune 切片 | 并发 prune 使本地复现从 352 涨到 471 |
| CI | run `47863484840` 在 Script tests 失败 | `e678725` 只改 `data/xreader/**` → `paths-ignore` 跳过；手动 dispatch `47866209794` 成功 |
| source key | `fcf4ead` 树 352 unresolved；本地含并发 prune 时 471；恢复后 0 | 0 |
| 共享文件 | `data/xreader/` 是跨期共享；`priority.py` 要求 Galgame 等声优，**没有反向依赖** | 因宽泛 `--path` 把 Galgame 切片变更扫进同一次 push |
| 路径过滤 | `data/daily/` 存在 → 触发 CI | 纯切片 → 不触发，必须手动 dispatch |

### 5.3 重点根因排查结果

1. Git 工作区/暂存区不一致：**否**（push 成功，commit 内容可重建）。
2. 声优文件未生成/未写完：**否**（base gate 通过，报告与图片均入库）。
3. 共用缓存/状态文件：**是，间接**——`data/xreader/` 跨 kind 共存，402 个 key 跨 voice/galgame；`push_site.py --path data/xreader/` 扫全部。
4. 异步任务仍在改文件：**是**——Galgame `daily_prepare` 并发 prune 切片，改变了本地 unresolved 计数。
5. commit/push 时机：**部分**——失败在 CI 而非 push；修复依赖手动 dispatch。
6. Actions 路径过滤遗漏：**是**——纯切片修复被忽略。
7. CI 依赖另一期共享数据：**是，通过切片/key 集合而非代码**。
8. source key 单独上传不完整：**是**——删除的切片仍被历史报告引用。
9. 本地 resolver 兜底掩盖：**是**——`out/*.generate.json` 仅在本地存在。
10. 共享部署锁：**否**（`concurrency` 只串行排队）。

### 5.4 可复现测试设计（隔离环境，未执行）

| 场景 | 操作 | 预期 |
|---|---|---|
| A | 仅声优基础单元 + 严格 source key 检查 + 推送模拟 | 通过；unresolved 0 |
| B | 仅 Galgame 基础单元 + 同上 | 通过 |
| C | 先声优后 Galgame，分开提交 | 两者独立通过 |
| D/E | 声优生成后等待/不等待再检查 | 结果一致，证明不依赖时序 |
| F | 两期独立 worktree | 均无对方产物也能 base/gate |
| G | 同一 worktree 分开提交 | 只提交本 kind 切片，互不扫入 |

证据采集：git status、staged files、commit diff、push 结果、Actions run ID、CI 日志、source key 检查输出、相关文件 mtime。测试在临时 worktree / fake origin 进行，不覆盖正式日报、不删除历史数据、不触碰线上页面。

### 5.5 修复目标与状态

- 已定位并修复方向：key-aware 留存守卫、按 kind 推送、严格本地预检、切片修复触发/校验。
- **仍未证实**：历史上是否存在一次真正的「声优单元代码级独立上传失败」。现有日志只支持 CI source key 失败解释。补充日志后继续观察；不以一次成功宣布彻底解决。

---

## 6. 验证口径与不可逾越的红线

- CI 与本地统一：`python -m unittest discover -s tests`（约 561 项），strict source key 检查必须以「仅切片」解析结果为准，不依赖 `out/`。
- 保留全部 publisher 硬性规则与 fidelity advisory 性质；不得放宽 attribution、显示名、roster、source 证据要求。
- 长图临时快照只能放在 `out/`，正式 `report.json` 只读。
- 不删除历史数据；切片守卫只能「少删」，不能静默丢弃引用。
- 性能收益必须以真实重跑测量；本报告中的预计收益均为**待验证假设**，不是成果。
