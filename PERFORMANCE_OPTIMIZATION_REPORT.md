# EpsilonGG 日报流水线优化实施记录（2026-12-08）

> 配套审计：`PERFORMANCE_AUDIT_REPORT.md`。
> 本轮原则：不覆盖用户未提交修改、不删历史切片/报告、不改正式日报、不放宽任何质量闸门。
> **重要口径**：本轮完成的是可实现且可测试的安全优化；**没有真实重跑三期日报，因此不宣称端到端耗时已下降**。性能目标仍待下一轮实测。

---

## 1. 修改文件总览

### 新增（均为独立文件，未覆盖已有未提交内容）
| 文件 | 作用 |
|---|---|
| `scripts/check_source_keys.py` | CI 等价的严格 source key 检查（只认 `data/xreader/**`，不读 `out/` 兜底），一次输出按期号分布 |
| `scripts/slice_guard.py` | 切片删除/重写前的引用守卫：模拟删除找出会新增 unresolved 的文件；重写整天时保留仍被引用的旧行 |
| `scripts/preflight_publish.py` | 发布前只读预检，一次列出全部硬性规则错误；Gplus 直接复用 `gplus_publish.check()` |
| `scripts/v2/batching.py` | 受控并发批次清单（默认 3，可配、单批超时/重试/断点跳过），不调模型 |
| `scripts/deploy_status.py` | 按 push SHA 查询 Actions 状态的状态驱动等待，替代固定 sleep |
| `scripts/performance.py` | 阶段级性能记录构造与跨期对比 |
| `performance.json` | 2026-12-07 基准实测回填（含三期末尾等待，总计 10723 秒） |
| `tests/test_slice_guard.py`、`tests/test_preflight_publish.py`、`tests/test_v2_batching.py`、`tests/test_v2_editorial_reuse.py`、`tests/test_image_preflight.py`、`tests/test_performance.py`、`tests/test_deploy_status.py` | 20 项新增单测覆盖上述改动 |

### 修改
| 文件 | 改前 → 改后 |
|---|---|
| `scripts/daily_clauses.py` | `SourceResolver` 新增 `include_generate=False` 严格模式（默认行为不变）；`issue_keys()` 把 Gplus `insights` 的 sources 也纳入完整性检查 |
| `scripts/xreader_slice.py` | `prune()` 新增 `protected` 集合；`refresh()` 写入前合并仍被引用的旧行，删除前先模拟判危，被引用文件保留并告警 |
| `scripts/gplus_slice.py` | 40 天滚存删除前调用同一引用守卫，避免 Gplus 旧片误删 |
| `scripts/gplus_publish.py` | 原有全部规则不变，错误输出从「前 12 条 + N more」改为一次列全 |
| `scripts/v2/global_editor.py` | 主编输入加入内容指纹，相同输入直接复用；sha 排除时间戳；生成真实存在的 rules 文件并把 publisher 硬规则写进主编题面 |
| `scripts/v2/cli.py` | 新增 `v2 batch <issue> --max-concurrency N` 子命令 |
| `scripts/daily-image/render.mjs`、`scripts/gplus-image/render.mjs` | 截图前测量 `.page` 高度 × DSF=2 与 WebP 上限比较；新增 `--measure-only` 和 `--report=` 临时快照参数；日志同时打印 CSS 高与实际像素高 |
| `scripts/daily/image.py` | `render()` 增加可选 `report_path` / `measure_only`，默认参数完全兼容；登记到保护白名单 |
| `docs/daily-report-guide.md` | 增补批次、预检、严格源键、长图预检、部署状态命令 |
| `tests/daily-protection-waivers.json` | 为 `scripts/daily/image.py` 登记一条显式授权（用户 2026-12-08 的长图优化任务），未关闭保护闸门 |

---

## 2. 各优化项：前后差异与验证

### P0-1 数据完整性：切片留存守卫 + 严格检查
- **问题根因**：40 天窗口直接删/重写切片，历史报告仍引用；本地 `out/*.generate.json` 让测试假通过，CI 失败。
- **目标实现**：`slice_guard.protected_files()` 在删前模拟；`merge_referenced()` 在重写前保留被引用的旧行；`check_source_keys.py` 用严格口径本地复算。
- **验证**：
  - `python -m unittest discover -s tests` → **897 tests OK**。
  - `python scripts/check_source_keys.py` → `source keys: 15705 / slices: 125 / unresolved: 0`。
  - Git blob 重建：`fcf4ead` 352 unresolved（CI 树），本地含并发 Galgame prune 时复现 471，`e678725` 恢复后 0；CI 日志正文因 401 未取回，471 仍标记为本地复现值。
- **质量风险**：守卫只会「少删」，不会放宽 source key 解析；代价是过期切片可能保留更久。
- **回滚**：移除 `refresh()`/`gplus_slice.main()` 的守卫调用即可，默认解析器行为未变。

### P0-2 发布前一次性预检
- **问题根因**：规则只在 `gplus_publish.py`，V2 gates 不检查；错误只打印前 12 条，导致 23+16+残余错误分三轮暴露。
- **目标实现**：`preflight_publish.py` 只读候选并一次列全；Gplus 复用 publisher 谓词；publisher 输出也改为列全。
- **实测**：
  - Gplus 真实草稿 `Gplus_021` → `OK`。
  - 声优 `out/261207/report.json` → `FAIL (2 errors)`，两条都是 narrative 中的 `@handle`（`@ayu_yozo`、`@kawaiimusi`）。**未修改任何正式报告**；这与此前审计发现的 Galgame `@ntv_DayDay` 泄漏同类，说明 preflight 确实能在发布前发现真实缺陷。
- **质量风险**：纯只读，不替代 publisher；未新增自动改写，避免误改事实。
- **回滚**：不调用 preflight 即可，publisher 检查逻辑未删。

### P0-3 声优独立上传专项
- **复现结果**：无法复现「声优基础单元代码级独立上传失败」；能复现的是 CI 源键失败。
- **确认的根因**：`push_site.py --path data/xreader/` 把并发 Galgame prune 的切片变更一并提交；first CI run 暴露 352/471 unresolved；修复关键是恢复切片 + 手动 dispatch，而这与 Galgame 基础答题完成时间重叠。
- **修改文件**：`scripts/xreader_slice.py`、`scripts/gplus_slice.py`、`scripts/slice_guard.py`、`scripts/check_source_keys.py`、`docs/daily-report-guide.md`（窄化 path 建议）。
- **修复措施**：key-aware 留存守卫、严格本地预检、按 kind 推送路径建议；`priority.py` 的 Galgame→voice 依赖方向未动。
- **独立/合并上传测试**：本轮只完成只读差异重建与单测；**未执行** 9.4 表中 A–G 真实 Git worktree + fake origin + CI 全链路测试，状态为「部分完成」。
- **尚未排除的风险**：CI 日志正文 401，471 与 CI 实际计数的差异未闭环；若后续再次出现真实的独立上传失败，需按 9.4 表补做隔离实验。

### P1-1 受控并发
- **实现**：`v2 batch` 输出 `batches.json`，默认每批 3、单元超时 900s、重试上限 1；已完成单元自动跳过；`merge` 仍要求全部答案文件存在。
- **关键事实**：V2 CLI 不调用模型；真正并行必须由自动化把同一批单元作为并行工具调用派发。**本轮自动化 prompt 未切换**，生产仍是逐单元串行。
- **验证**：`tests/test_v2_batching.py` 验证批次边界、跳过已完成、merge 不提前。
- **收益**：未实测。并发 3 是保守默认值，未盲目提高；429/拒答恢复仍需观察。

### P1-2 主编输入复用与规则前置
- **改动**：相同内容指纹下 `editorial-input.json` 不再被 `editorial-input`/`editor-prompt`/两次 `plan` 反复重建；sha 排除 `generated_at`；rules 路径指向真实文件；publisher 硬规则进入主编题面。
- **验证**：`tests/test_v2_editorial_reuse.py` 验证二次构建不改 mtime、规则文件存在、prompt 含 publisher 约束；原有 `tests/test_v2_pipeline.py` 36 项仍全部通过。
- **收益**：省掉每期至少一次 530KB 重建；端到端时间未测。

### P1-3 长图预检与数据隔离
- **改动**：渲染前计算 CSS 高 ×2 与 16383-64 上限比较；`--measure-only` 只测量不截图；`--report=` 可读 out/ 临时快照，正式报告始终只读。
- **实测**：`node scripts/daily-image/render.mjs 261207 --final --measure-only` → `{"cssHeight":6299,"rasterHeight":12598,"fits":true}`，与 PIL 读取的 2160×12598 一致。
- **未实现**：自动分段/多图输出与站点模板联动、JPEG 备用格式。超限时会给出明确错误和快照路径建议，不再「先失败再裁剪」。
- **验证**：`tests/test_image_preflight.py`（命令构造、正式报告不被传 override）；两个 JS 文件 `node --check` 通过。

### P1-4 fidelity 日期误报
- **状态**：审计确认 `_DATE_RE` 不识别 `2027.01.08` 等点分日期，但本轮**未修改** `scripts/daily/validate.py`，避免在质量闸门上扩大改动面。列入下一阶段。

### P2 部署状态与性能记录
- `deploy_status.py` 用 `head_sha` 过滤 Actions run，状态驱动等待；`tests/test_deploy_status.py` 验证不发网络也能停止。
- `performance.json` 记录 12-07 三期 + 收尾的阶段级数据；`scripts/performance.py` 支持跨期对比；`tests/test_performance.py` 验证字段完整与总和一致。

---

## 3. 验收结果（如实区分）

| 验收项 | 状态 | 证据 |
|---|---|---|
| 原有测试全部通过 | **已完成** | `python -m unittest discover -s tests` → 897 OK |
| 新增测试覆盖并发/重试/恢复/数据一致性 | **部分完成** | 覆盖批次边界、跳过已完成、merge 等待、切片守卫、严格源键；未覆盖真实 API 429/模型重试 |
| 严格 source key 检查 | **已完成（当前 HEAD）** | unresolved 0 / 15705 keys / 125 slices |
| publisher 约束保留 | **已完成** | 规则未删改，仅输出全量错误；Gplus 草稿预检 OK |
| 长图不再因可预见尺寸直接失败 | **部分完成** | 预检存在且实测 261207 fits；超限分段/备用格式未实现 |
| 中断后可从已完成阶段恢复 | **部分完成** | 批次清单跳过已完成单元；未做真实中断重跑 |
| 不重复生成已成功单元 | **代码层完成** | `v2 batch` + 既有 state.json；生产未启用 |
| 三期独立生产发布 | **未验证** | 本轮未重跑任何一期 |
| 线上页面与长图正常 | **沿用上次运行结果** | 12-07 三期均 200；本轮未推送 |
| 正式报告与来源一致 | **未改动** | 本轮未写 `data/daily/**`；preflight 发现旧稿 2 条 @handle 未修 |

---

## 4. 尚未解决的问题 / 下一阶段

1. **自动化 prompt 仍是严格串行、逐单元作答**，新增的 `v2 batch` 尚未在生产启用；这是当前最大的剩余瓶颈。
2. **端到端性能收益未测**：没有真实重跑，不能给出 20%/35%/50% 达成结论。
3. **token / 推理 / Agent 调度埋点缺失**：`performance.json` 的 `token_usage` 为 null，模型耗时仍无法拆分。
4. **长图自动分段与站点模板联动未做**；目前只能提前失败并给出安全快照路径。
5. **CI 路径过滤**：切片修复 commit 仍需手动 dispatch；未改 workflow，避免破坏现有部署语义。
6. **fidelity 点分日期误报未修**。
7. **声优独立上传 A–G 隔离实验未执行**；保留「未证实为声优代码级缺陷」状态。
8. 当前工作区仍有大量用户原有的未提交修改（含 staged 的 `scripts/daily/{batch_cache,batches,compact,cost,ledger,main_prompt}.py`），本轮未覆盖、未提交、未 rebase。

---

## 5. 追加（2026-12-08）：代理卡点、推送验证与抓取失败本机兜底

### 5.1 代理卡点：此前没有真实通过测试，已修

证据：12-07 时间线 23:12:11 的 `trigger_fetch.py` 连接中断，实际请求走了会话注入的内部代理 55049，不是流水线要求的 7897。代码层有两处确定性问题：

| 文件 | 原实现 | 修后 |
|---|---|---|
| `scripts/daily_prepare.py::pull` | `env.setdefault("https_proxy", DAILY_PROXY)`：环境里已有内部代理时 DAILY_PROXY 永远不生效 | 直接覆盖 `https_proxy` / `http_proxy`；新增 `tests/test_daily_prepare_proxy.py` 模拟环境已有 56083，断言 pull 用的是 7897 |
| `scripts/trigger_fetch.py::_api` | `urllib.request.urlopen` 只看环境代理，完全不读 DAILY_PROXY | 新增 `api_routes()`：优先 DAILY_PROXY，连接层失败换直连一次；HTTPError（401/403/404）是业务响应，不重试；`tests/test_trigger_fetch_proxy.py` 覆盖路由与重试边界 |

真实验证（本机、只读）：`curl` 经 7897 带 token 访问 GitHub API → 200；`git ls-remote origin` 经 7897 → 成功，经会话内部代理 56083 → `CONNECT tunnel failed 502`，直连 → 成功；设 `DAILY_PROXY` 后 `trigger_fetch.py --report` 与 `--verify-only` 均退 0；`daily_v2.py check 261207` 与严格 `check_source_keys.py`（15705 keys / unresolved 0）正常。

### 5.2 推送卡点：路径已真实验证，未做真实 push

`push_site.py` 一直正确覆盖 `https_proxy=7897`，但文件头写的「代理连不上再退回直连」此前**没有实现**。现改为 `_push_once` + `push_attempts()`：只在连接层错误（CONNECT 502、schannel、Recv failure、timeout 等）换直连重试一次；权限/拒绝/非快进类错误不重试。`tests/test_push_site_fallback.py` 覆盖四种分支。

本轮用真实 PAT 做了 `git push --dry-run origin HEAD`（走 7897 + askpass）→ `Everything up-to-date`，并用同样的凭据做了 `git ls-remote` → 成功。**没有做真实 push**：工作区有大量用户原有未提交改动，本轮不提交、不推送、不卷入。

### 5.3 抓取失败 → 本机抓取：确实更快，已脚本化并接线

原先失败后等 23:40 再 dispatch 一次（从 23:10 起至少 30 分钟，再等 3–8 分钟 run）。本机兜底在 12-01/12-02 手工做过但没脚本。新增 `scripts/xreader_local_fetch.py`：先从站点名单重生成 `accounts*.yaml`，voice/galgame 各拆 8 片并行跑 `out/xreader-local/repo` 的 `main.py --json --no-rss --no-youtube`，按 `identity_key` 去重并入 `.xreader/data*/items/x.jsonl`；不碰 `data/daily/**`、`data/xreader/**` 和任何 report.json。

实测：单账号冷启动 45 秒；预热后 4 个账号 8.4 秒（约 2 秒/号），按 8 片并行估算全量 voice+galgame 约数分钟。1 账号和 4 账号两次真实抓取分别合并出 19 / 78 条新条目，未触发任何源键错误。逻辑回归由 `tests/test_xreader_local_fetch.py` 覆盖（分片、去重、保留旧行、失败分片计数）。

自动化 `f1fe582b…` 的第 0 步已改为：非 0（含 token 缺失）**立刻**跑本机兜底 → `--verify-only` 复核 → 仍失败才等 23:40 补抓；`docs/daily-report-guide.md` 同步。`scripts/daily_prepare.py` 属日报保护集，为这次代理修复在 `tests/daily-protection-waivers.json` 登记了逐条授权（日期、理由、范围），闸门本身未关闭。

### 5.4 重新运行 dailytask 的结论

启动链路（代理配置 → 覆盖检查 → GitHub API → V2 check → 严格源键）在本机逐条实跑通过；完整三期模型出稿**未在本轮重跑**，因此不能宣称端到端已验收。全量测试 `python -m unittest discover -s tests` → **912 OK**（新增 15 项）。

剩余未验证：全量 455 个账号的本机兜底没有实跑（只跑了 1 + 4 个账号的冒烟）；真实 `git push`（非 dry-run）与真实 dispatch 未执行；三轮独立上传 A–G 实验仍未做。

## 6. 回退存档、日报/周报接线与 GitHub 同步（2026-12-08 13:xx）

### 6.1 可回退存档
- 改动前基线 `693dd9c`（12-07 Gplus 正式推送）已打本地与远端 tag：`archive/pre-2026-12-08-improvements`（tag 对象 `f8eaf3d`）。
- 回退命令：`git reset --hard archive/pre-2026-12-08-improvements`。该 tag 只指向旧提交，不携带本轮任何改动；远端也保留同一 tag。
- 本轮改进提交 `e3a0393` 只含 45 个明确列出的文件；工作区原有的 6 个 staged 文件（`scripts/daily/{batch_cache,batches,compact,cost,ledger,main_prompt}.py`）与其它 155 处未提交改动保持原样，未被覆盖或卷入。

### 6.2 日报 / 周报接线
- 日报自动化 `f1fe582b…`、周报自动化 `7e015ff2…` 与 `docs/daily-report-guide.md` 同步加入显示名归一化口径：叙述不写裸 handle，混排别名只留 CJK 部分，转发句中的原作者写显示名；Gplus 的「不限条数」裁决未改，`GPLUS_HIGHLIGHTS_REPORT.md` 的精简方案仍待确认。
- 实测：`python -m weekly.cli check` 与 `check-site` 均 OK（113 品牌中标题 / 178 游戏小标题 / 267 小条目 / 7 期 / 955 源键）；三期 `daily_v2.py check` 均退 0；全量测试 926 OK；严格源键 15705 keys / unresolved 0。

### 6.3 GitHub 同步与本轮补修
- `e3a0393` 已真实推送到 `main`，远端 HEAD 与本地一致；Actions run `47993303673` → **completed / success**。
- 同步后发现 `scripts/deploy_status.py` 两个真实缺陷：短 SHA 直接传给 GitHub `head_sha` 过滤会查不到 run；urllib 不读 `DAILY_PROXY`，与脚本头部约定不一致。已修：本地 `git rev-parse` 解析完整 SHA、显式 ProxyHandler(7897) + 连接层失败退回直连（HTTPError 不重试），新增 3 项回归测试（现 6 项）。真实短 SHA 查询已返回 run `47993303673`。
- 仍未验证：全量账号本机兜底、真实 dispatch、三轮独立上传 A–G 实验、真实模型重跑后的耗时收益。
