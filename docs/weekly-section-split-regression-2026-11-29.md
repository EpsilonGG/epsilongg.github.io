# 为什么 vol.003.1 不再把「新作」与「作品情报」分开显示

> 结论先行：这不是有意改版式，也不是新作判定规则变了，而是 2026-11-29 第三阶段「review/drop 可恢复」改动引入的**展示层副作用**。规则裁决快照被当成人工裁决回读，导致全部条目标记 `human_locked`，新作整组上提被跳过。事实、来源与筛选结果没有因此被改写；vol_003 正本原样保留。
>
> 本文先做归因，第 7 节记录已实施的修复与回归测试。线上 vol.003 / vol.003.1 未改动。
>
> **后续更新（同日）**：试用结束后，修复后的 `vol_003_1` 内容已并入正式 `vol_003`，独立 `vol.003.1` 页面下线。下方「线上可并排查看」等表述保留为当时记录。

## 1. 现象对比

| 项目 | vol.003（旧版） | vol.003.1（新版） |
| --- | --- | --- |
| 目录 | `section-1 新作`、`section-2 作品情报` | 只有 `section-1 作品情报` |
| 栏目统计 | 新作 40 品牌 / 126 条；作品情报 104 品牌 / 269 条 | 作品情报 120 品牌 / 393 条 |
| 正本 `toc` | 两项 | 一项 |
| 窗口 / 源 | 2026-11-21 – 11-28 / 8 期日报 / 607 原始记录 | 完全相同 |

【已确认】两版使用同一窗口与同一份日报语料；差别集中在**展示栏目分流**，不在采集或事实文本。

## 2. 直接触发链

【已确认】下面五步是完整因果链，代码位于当前工作树（commit `8c222a4`）：

1. **裁决快照新增了 `record_verdicts`。**  
   `weekly/render.py:43-62` 的 `default_decisions()` 现在为筛选池中每条记录写入一条裁决，并明确标 `source: "rule"`：

   ```python
   "record_verdicts": {
       r["key"]: {
           "action": "admit" if r["verdict"] == "admit" else r["verdict"],
           "column": r.get("column") or "",
           "source": "rule",
       }
       for r in (data.get("review_pool") or [])
   },
   ```

   这一步是为「admit / review / drop 全部可见、可恢复」服务的，本身合理。`weekly/out/decisions.json` 实测写入 **583** 条，全部 `source="rule"`（admit 443 / review 114 / drop 26）。

2. **下一次 build 把这份规则快照回读为「人工裁决」。**  
   `weekly/cli.py:39-42`：

   ```python
   decisions_path = OUT / "decisions.json"
   prior_decisions = read_json(decisions_path) if decisions_path.is_file() else None
   result = pipeline.run(data_set, rules, decisions=prior_decisions)
   ```

   `weekly/render.py:512-532` 还会把旧裁决按 rid 合并后重新写回 `decisions.json`，所以快照一旦生成就会在后续 build 中持续存在。

3. **pipeline 不区分裁决来源，一律打上 `human_override`。**  
   `weekly/pipeline.py:907-930`：

   ```python
   overrides = (decisions or {}).get("record_verdicts") or {}
   for rec in deduped:
       override = overrides.get(rec["rid"])
       ...
       rec["verdict"] = target
       rec["human_override"] = override        # ← 不检查 source == "rule"
   ```

   注意：即使 `action` 与原规则裁决完全相同、`by`/`reason` 为空，这行仍会执行。`stats.human_overrides` 只统计**真正改变**的裁决，所以报告里显示「人工裁决 0」，但 583 条记录都已带 `human_override` 字段——这两个口径不一致是本次问题最容易被忽略的地方。

4. **每条展示条目继承成 `human_locked`。**  
   `weekly/pipeline.py:810`：

   ```python
   "human_locked": bool(rec.get("human_override")),
   ```

   实测 383 条 X 分句条目**全部** `human_locked=True`。

5. **新作上提被锁挡掉。**  
   `weekly/pipeline.py:877-885`：

   ```python
   labels = new_work_labels(sections, rules.get("game_routing") or {})
   ...
   if base == WORK and item["group_label"] in labels and not item.get("human_locked"):
       column = NEW
   ```

   `new_work_labels()` 仍然算出 **51 个游戏组**带新作标签，但第 882 行的 `not human_locked` 一律为假，于是没有任何条目进入 `NEW`。`render.py:262-267` 再按 `display_column` 出稿，`publish.py:139/189` 据正文生成目录，最终只剩一个「作品情报」栏目。

【已确认】`git diff 9ed2f1e..8c222a4 -- weekly/pipeline.py` 显示 `human_locked`、`not item.get("human_locked")`、`decisions` 参数与 `human_override` 赋值都是本轮新增；`9ed2f1e`（vol.003 基线）的 `run()` 还没有 `decisions` 参数。

## 3. 实测量化

用**发布时**的 `weekly/out/corpus.json`、`weekly/out/decisions.json`、`weekly/rules.json` 在内存中重跑（不写盘）：

| 运行方式 | 展示栏目 | 新作标签组 | human_locked |
| --- | --- | --- | --- |
| 线上 vol.003.1 的实际输入 | 作品情报 380 / 业界动向 3 | 51（被锁未用） | 383 / 383 |
| 只去掉 `source="rule"` 的 583 条快照 | 新作 128 / 作品情报 252 / 业界动向 3 | 51（生效） | 0 / 383 |

【已确认】去掉的只是规则快照，`action`/`column` 与规则原始裁决完全一致，`human_overrides` 两次都是 0；也就是说**没有任何人工意志被改变**，仅解除误锁即可恢复分开显示。旧版 126 条与此处 128 条的差异，来自 11-25 后 `keep_if` 信号扩充导致 admit 439→443，以及源粒度生日/过期豁免救回的条目，不是分栏逻辑差异。

## 4. 为什么不是新作判定规则改了

【已确认】`git diff 9ed2f1e..8c222a4 -- weekly/rules.json` 中：

- `new_work_signal_groups` 对应的 `game_routing.signals` 未改；
- `label_source` 仍为 `auto_suggestion`；
- 正本 `policy.new_work_label_source = auto`、`new_work_manual_overrides = 0` 与旧版一致；
- 改动集中在 `prefilter.keep_if` 扩充、`substantive` 增加「延长/延期/变更/追加」、过期基准改为 JST、新增 `merchandise_advice` 记录节。

`game_routing.new_work_labels()` 也仍算出 51 个标签组——标签层是好的，坏的是标签到展示栏的**应用闸门**。

## 5. 为什么测试没拦住

【已确认】`tests/test_weekly_review_pool.py:1-4` 钉的是「人工裁决优先于规则」：测试构造人工 `restore`/`drop`/改栏，验证优先级与留证。`tests/test_weekly_game_routing.py`、`tests/test_weekly_bilibili.py` 分别测标签本身和 B 站新作分流，但没有一条测试覆盖：

> `source="rule"` 的默认裁决快照不得触发 `human_locked`，也不得关掉新作上提。

于是「人工裁决优先」这条正确需求，与「规则默认快照不是人工裁决」这条边界条件之间出现了测试空洞。修复前全套 770 测试因此仍全绿；现已补第 771 条堵住该空洞。

## 6. 影响范围

- **受影响**：X 侧「新作 / 作品情报」的展示分栏；`filter-data.json` 与正本目录；`human_locked` 语义被污染。
- **未受影响**：归栏三值（`作品情报 / 品牌动向 / 业界动向`）证据、来源链接、quote 正文、生日与过期的源粒度判定、admit/review/drop 结论、B 站数据、转载身份与事实保真校验。
- **可对比性**：vol_003 文件哈希发布前后一致（`596c0636…ef156e`）；vol.003.1 仍在 https://epsilongg.github.io/weekly/vol_003_1/ ，可继续与 vol.003 并排查看。

## 7. 修复实施记录（2026-11-29 已执行）

【已确认】修复采用单一判定口径，放在 `weekly/config.py::is_human_verdict()`：

- `source != "rule"` → 真实人工裁决；
- `source == "rule"` 但带 `by` / `at` / `reason` → 兼容旧版编辑器在快照上直接改裁决的情况；
- 其余 `source == "rule"` 的默认快照一律不覆盖规则、不写 `human_override`。

具体改动：

| 文件 | 改动 |
| --- | --- |
| `weekly/config.py` | 新增 `is_human_verdict()`，作为 Python 侧唯一判定口径 |
| `weekly/pipeline.py` | `run()` 用该判定跳过规则快照，只有真实人工裁决才写 `human_override` |
| `weekly/render.py` | `render_all()` 合并旧 `decisions.json` 时只叠回真实人工裁决，规则快照按当前规则重算，避免旧快照冻结分栏 |
| `weekly/editor.py` | 点击裁决/改栏时显式写 `source='human'`，新导出不再依赖兼容分支 |
| `tests/test_weekly_review_pool.py` | 新增 `test_rule_snapshot_does_not_lock_new_work`：规则快照不得关掉新作上提；旧式带 `by` 的人工裁决仍要锁定 |

验收：

- `python -m pytest -q tests/` → **771 passed / 8622 subtests**；
- 重建 11/21–11/28 窗口 → 正式版恢复 **新作 40 品牌 / 126 条 + 作品情报 104 品牌 / 267 条**（vol.003 为 126 / 269，差额来自生日与过期规则修正）；
- `weekly.md` 标题恢复为 `## 新作` + `## 作品情报`；`decisions.json` 的 583 条快照仍保留供筛选页显示，但 `human_overrides = 0`、`human_locked = 0`；
- `python -m weekly.cli check` → OK（守恒 / 隔离 / 版式 / 事实 / 分流 / JS parity 全过）。

**覆盖约定**：用户明确要求在他说可以做 `_2` 之前，试用版一律直接覆盖 `vol_003_1`。本次已备份旧正本到 `weekly/out/vol_003_1-report-before-split-fix.json`（SHA-256 `26e84137…b5b`），再按既定同期重发流程重新 `publish --issue vol_003_1`（未用 `--force`）。新正本 SHA-256 `a97b2fa3…098`，`toc` 恢复「新作 / 作品情报」两栏；`vol_003` 哈希未变。**未创建 `vol_003_2`。**

## 8. 复现命令（只读）

```bash
python - <<'PY'
import json, sys
from collections import Counter
from pathlib import Path
sys.path.insert(0, '.')
from weekly import config, pipeline
rules = config.load_rules()
corpus = json.loads(Path('weekly/out/corpus.json').read_text(encoding='utf-8'))
dec = json.loads(Path('weekly/out/decisions.json').read_text(encoding='utf-8'))
rv = dec['record_verdicts']
print(len(rv), Counter(v.get('source') for v in rv.values()))
for name, d in (('as-is', dec),
                ('no-rule-snapshot', {'record_verdicts': {k: v for k, v in rv.items()
                                                          if v.get('source') != 'rule'}})):
    r = pipeline.run(corpus, rules, decisions=d)
    items = [i for s in r['sections'] for i in s['items']]
    print(name, Counter(i['display_column'] for i in items),
          sum(1 for i in items if i.get('human_locked')))
PY
```

## 9. 证据等级

- 【已确认】来自两期正本 JSON、`weekly/out` 实盘文件、`git diff` 与内存重跑结果。
- 【高度可能】若未来再次在 `record_verdicts` 写入非人工来源（如迁移脚本、批量导入），同样会触发本问题。
- 【已确认】修复后在同一窗口真实 build 已恢复两栏，条数见第 7 节；若换窗口或改信号仍需重新核对。
- 【建议】当前按用户约定覆盖 `vol_003_1`；只有用户明确说可以做 `_2` 后才改用新期号。`vol_003` 始终不动。
