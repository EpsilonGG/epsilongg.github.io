# 日报生产系统改版与性能验收报告

日期：2026-12-07

> 按用户要求，本次**不换版本号**：仍沿用 `scripts/v2/` 路径、`__version__ = 2.0.1`、`PROMPT_VERSION = 2`，报告标题也不带新版本号。本文说的“改版前后”是同一路径内的行为变更，不是发行版切换。

## 一、改了什么

核心原则：**基础工作可以分片，编辑判断必须全局；程序负责验证，主编负责取舍；失败局部恢复，不得整批重做。**

| 模块 | 改动 |
|---|---|
| `scripts/v2/work_candidates.py`（新增） | 规则化抽取新作候选，字段为 `title / source_ids / event_type / event_date / status / evidence / confidence / editor_confirmed`。低置信或非作品实体进 `pending`，不直接丢、也不直接成稿。 |
| `scripts/v2/global_editor.py`（新增） | 生成一次全局主编输入 `editorial-input.json` 和一份 `editor-prompt`；一次输出拆回 `works / highlights / insights / interactions`。完整原文按 source_id 可查，题面只带结构化事实、事件关联和歧义摘录。 |
| `scripts/v2/prompts.py` | `new_works` 从按作品标签多片改为 1 个 `GLOBAL` 候选确认；`highlights` / `interactions` 不再切成 `G01/G02/G03`，各只出 1 个 `GLOBAL` 题面。`merge_answers()` 保留 `confidence / evidence / event_type / source_ids`。 |
| `scripts/v2/stages.py` | `editorial_gate()` 增加结构闸门：未确认程序候选、空/重复标题、非法 status、非作品实体、头条/主次标记、`topic / participants / why`、重复事件、Gplus 字段错位；`check()` 增加 `production_ready`。新增 `local_repair()`，只替换一个栏目，不 reset。 |
| `scripts/v2/assemble.py` | 新作按状态优先、再按来源数排序；标题去掉重复书名号；Gplus 的 `highlights` 与 `insights` 分开装配，`interactions` 保留 `why`。装配函数支持 `target` 覆盖，回放不再写正式答案。 |
| `scripts/v2/replay.py` | 回放答案标 `provenance: historical_reuse`，组装写到 `v2/assembled/historical-answer.json`，生产闸门必失败；不再写 `out/<期号>/answer/all.json`。 |
| `scripts/v2/cli.py` | 新增 `work-candidates / editorial-input / editor-prompt / editor-apply / repair`。 |
| `tests/test_v2_pipeline.py` | 新增候选、全局主编、未确认候选拦截、局部修复回归。 |

## 二、改版前后离线对照

使用同一批 261206 / 261206-g / 261206-gp 历史素材（临时 root，隔离 `out/` 残留）。改版前数据来自当期 `dispatch.json` 与旧 `replay.json`；改版后来自新回放。

| 指标 | 改版前 | 改版后 |
|---|---:|---:|
| 声优模型调用单元 | 26 | 13（程序候选免确认则 11） |
| Galgame 模型调用单元 | 11 | 7（免确认则 5） |
| Gplus 模型调用单元 | 35 | 18（免确认则 17） |
| 看点出题 | 声优 `G01/G02/G03` 顺序拼接 | 1 个全局主编题面 |
| 互动出题 | 单段但 `topic/why` 常空 | 闸门强制 `topic/participants/why` |
| 新作候选 | 按作品标签多片模型写 | 程序候选 + 一次全局确认 |
| Gplus 字段 | `insights` 被 `highlights` 顶替 | 两字段分开，闸门拦截缺失 |
| replay 产物 | 会写正式 `answer/all.json` | 只写 `historical-answer.json`，标历史复用 |
| 确定性回放耗时（声优/Galgame/Gplus） | 9.92 / 4.44 / 6.49 秒 | 8.37 / 1.68 / 11.80 秒 |
| 确定性合计 | 20.85 秒 | 21.86 秒 |
| `claim_coverage` | 1.0 | 1.0 |
| 来源可追溯 | 全部可追溯 | 全部可追溯 |
| 跨栏目重复率（声优/Galgame/Gplus） | 0.158 / 0.082 / 0.080 | 0.158 / 0.082 / 0.080 |

候选统计（程序提取，不是主编稿）：

| 期号 | 候选 | 待核实 | 隔离未归纳 | 候选状态分布 |
|---|---:|---:|---:|---|
| 261206 | 55 | 15 | 77 | progress 55 / released 26 / announced 17 / repromotion 2 |
| 261206-g | 117 | 10 | 16 | progress 54 / released 80 / announced 5 |
| 261206-gp | 269 | 24 | 30 | progress 158 / released 125 / announced 6 / repromotion 10 |

候选里仍有可争议项（例如 Galgame 的 `Gal周报272期`、`Happy Birthday`、`Key社`；Gplus 的话题标签）。**这是候选层不是终稿**：`editor_confirmed=false` 时闸门拒绝，已知非作品标题也会拦截。本轮没有人工真值集，不能给出可靠的“误识别率”；只报告待核实比例，并明确规则识别尚未完全解决作品语义判断。

## 三、质量闸门实测

改版后历史回放的生产闸门全部**故意失败**：

- `provenance: historical_reuse cannot pass production gate`
- `works: unconfirmed program candidates`
- `highlights: no headline or explicit no-headline decision`
- `highlights: no rank/主次标记`
- `interactions: empty topic/text`、`interactions: no why`

这正是想要的边界：回放能验证流程守恒，不能冒充当天主编稿。单元测试里用一次模拟主编答案通过后，`editorial_gate.ok=true`、`production_ready=true`、`stages.check().ok=true`。

## 四、测试

- `python -m pytest -q tests/test_v2_pipeline.py`：**28 passed**
- `python -m pytest -q tests/`：**866 passed, 11233 subtests passed**
- `python -m unittest discover -s tests`：CI 口径执行完成，未出现失败。
- 新增回归覆盖：候选结构、未确认候选拦截、一次主编拆分、Gplus insights 分离、局部修复不破坏其它栏目、回放不能过生产闸门。

## 五、十个验收问题

1. **是否真正恢复全局主编机制？**  
   机制已恢复：`editorial-input.json` 一次给全结构化事实/关联/候选，`editor-prompt` 一次出题，`editor-apply` 一次拆分四栏目。注意：本轮没有执行真实模型主编调用，代码与离线闸门已验证，写作质量尚未由真实稿验证。

2. **是否解决了新作机械识别？**  
   结构上解决了“机械候选直接成稿”：候选未确认会被拦截。识别精度未完全解决，仍有误识别候选进入 `pending` 或候选列表，需主编确认；规则还要继续调。

3. **是否恢复了今日要点的主次和新闻价值？**  
   闸门现在要求 `headline` 或明确“无头条”的 decision，超过 3 条要求 `rank`；全局主编一次做取舍。真实模型稿的主次质量尚未实测。

4. **是否恢复了互动内容的话题归纳？**  
   恢复：`topic / participants / why` 成为硬检查，装配会保留 topic 与 why；回放中为空会被闸门拒绝。

5. **是否修复 Gplus 字段语义？**  
   是。`highlights` 与 `insights` 分别生成、分别装配，闸门检查 `insights` 缺失；`assemble_gplus()` 不再把看点数组搬到洞察字段。

6. **模型调用次数是否下降？**  
   是。按调度单元：26→13、11→7、35→18；若程序候选直接免确认，则为 11、5、17。下降来自“新作 12/5/16 片 → 1”和“看点/互动共用一次主编”，不是跳过任务。

7. **是否减少拒答重试？**  
   本轮没有真实模型重跑，不能报告实测拒答数；上次账本仍是 3 次 `agent_refusal`。架构上减少了重复调用和成人原文重复进题面，隔离策略保留，预期重试下降但未验证。

8. **声优是否优先完成并立即发布？**  
   优先级模块 `priority.py` 和测试未改，仍是抓取后声优先完整生产发布，再解锁 Galgame/Gplus。本轮没有发布任何期号，因此未触发真实发布流程。

9. **完整生产时间是多少？**  
   本轮**没有**做完整真实生产。确定性离线链路合计 21.86 秒（三期）；上次 V2 重出 10.1 分钟是复用已审核内容，不属于本次新链路。

10. **是否达到 40 分钟以内？**  
   **不能宣称达标。** 需要一次真实模型运行（抓取后声优→Galgame→Gplus）并计时，才能回答。本报告只证明结构、闸门和调用单元数已改善，不把回放当作性能达标证明。

## 六、结论与下一步

- 已完成的：全局主编机制、候选结构化、字段语义、质量闸门、局部修复、回放边界。
- 未完成的：真实模型主编稿验收、误识别真值集、端到端 40 分钟计时、自动化切换。
- 最小下一步：用一期真实素材跑一次完整链路，记录每次调用耗时/拒答/局部修复次数，再决定是否切换自动化。
