# 日报出稿切换 V2：替换「出题 → 答题」旧链路

日期：2026-12-07

## 一、这次改了什么

把日报正文的生产方式从旧链路「一份 `prompt/all.md` → 一份 `answer/all.json`」，
换成 V2 的「基础层分片 → 一次全局主编 → 程序闸门 → 装配」。

| 位置 | 改动 |
|---|---|
| `scripts/daily_v2.py`（新增） | 仓库根目录的 V2 入口薄壳：把 `scripts/` 放进导入路径后转给 `v2.cli`，让 `python scripts/daily_v2.py <命令>` 不再需要 `cd scripts` 或 `PYTHONPATH` |
| `scripts/daily.sh` | 步骤 3 的提示从「`prompt --flat`」换成 V2 八步；保留旧链路一行作为回退说明 |
| `docs/daily-report-guide.md` | 步骤 2 整节重写为 V2；补充 V2 文件地图、答题口径、闸门处置、回退；速查表与常见问题同步；旧分类出稿标为「旧链路」 |
| 自动化 `daily Work Report`（`f1fe582b…`） | 三期出稿步骤全部改为 V2；抓取、B 站、Ci-en、发布、推送、异常处理保留 |
| `tests/test_v2_pipeline.py` | 新增 `RootEntrypointTest`：从仓库根目录执行 `scripts/daily_v2.py --help` 必须成功 |

**没有改**：`scripts/v2/` 的业务逻辑、`scripts/daily/` 的既有闸门、日报 schema、
`report.json` 的结构、发布/推送脚本。V2 仍只写 `out/<期号>/v2/`，最后交既有
`apply` / `confirm` / `publish`（Gplus 交 `gplus_publish`）。

## 二、替换后的流程

三期通用：

```bash
python scripts/daily_v2.py base <期号>
python scripts/daily_v2.py preflight <期号>
python scripts/daily_v2.py plan <期号>
# 模型按 out/<期号>/v2/dispatch.json 的 units 逐单元作答
python scripts/daily_v2.py merge <期号> detailed
python scripts/daily_v2.py merge <期号> new_works
python scripts/daily_v2.py gate <期号> base
python scripts/daily_v2.py editorial-input <期号>
python scripts/daily_v2.py editor-prompt <期号>
# 模型写一份主编答案 out/<期号>/v2/editor-answer.json
python scripts/daily_v2.py editor-apply <期号> --answer out/<期号>/v2/editor-answer.json
python scripts/daily_v2.py gate <期号> editorial
python scripts/daily_v2.py assemble <期号>
python scripts/daily_v2.py check <期号>
```

之后仍是：

```bash
python scripts/daily_digest.py apply --issue <期号> --answer out/<期号>/answer/all.json
python scripts/daily_digest.py confirm --issue <期号>
python scripts/daily_digest.py ja --issue <期号>          # 仅声优版
python scripts/daily_digest.py publish --issue <期号>
```

Gplus 的 `assemble` 改为：

```bash
python scripts/daily_v2.py assemble <YYMMDD-gp> --gplus-id Gplus_<NNN>
python scripts/gplus_publish.py --issue Gplus_<NNN>
```

## 三、为什么用 V2 替换

| 旧链路 | V2 |
|---|---|
| 全天素材一份大 prompt（实测 146–180 KB） | 基础层按账号/作品分片；单题面显著变小 |
| 归纳、选头条、判新作一次完成 | 事实整理与编辑判断分成两层 |
| 一处拒答或格式错，整份重来 | 拒答按单元记账，只重跑该单元 |
| 没有阶段依赖 | `gate base` 不过，精选层题面不生成 |
| 结构错误只能等 `apply` | `gate base` / `gate editorial` 两道程序闸门 |
| 返工只能整期重做 | `repair` 只替换一个栏目 |

V2 在 2026-12-07 已用 261206 三期真实素材重出并发布过（含拒答隔离修复与全局主编改造），
本次只是把已经跑通的路径设为默认，不再作为 opt-in 旁路。

## 四、验证

- `python -m unittest tests.test_v2_pipeline.RootEntrypointTest -v`：通过。
- `python scripts/daily_v2.py editor-prompt 261206`：从仓库根目录执行成功，
  写出 `out/261206/v2/editorial-input.json` 与 `out/261206/v2/prompts/editorial/GLOBAL.md`
  （85,823 bytes；261206 已有完整 V2 状态）。
- `python scripts/daily_v2.py status 261206`：四栏目 done，prompt_version=2。
- `bash -n scripts/daily.sh`：语法通过。
- 全量回归：见文末「回归结果」。

**未验证**：没有做一次真实的端到端生产（抓取 → V2 → 发布 → 推送）。今晚 23:10 的自动化
将是第一次按新流程跑三期；耗时、拒答数、局部修复次数以 `out/<期号>/v2/calls.jsonl` 为准。

## 五、回退

旧链路一行没删：

```bash
python scripts/daily_digest.py prompt --issue <期号> --flat
# 写 out/<期号>/answer/all.json
python scripts/daily_digest.py apply --issue <期号> --answer out/<期号>/answer/all.json
```

如果 V2 在自动化里连续失败：
1. 把本期 `out/<期号>/v2/gates/*.json` 的 problems 与 `calls.jsonl` 原样报出；
2. 在自动化 Prompt 里把出稿段切回上面两行；
3. 不要同时改两条链路，也不要把 V2 的中间答案复制进 `report.json`。

## 六、风险与观察点

- **Gplus 的 `base` 直接读切片**，不再先出 `gplus_digest`。切片条数、账号数、最后一条时间
  要在 `base` 输出里核对；覆盖不足 2 小时仍应跳过，不出残稿。
- **内容量可能下降**：V2 主编只留编辑级要点，261206 实测声优 highlights 从 139 降到 6、
  Gplus insights 从 187 降到 6。这是「一次主编做取舍」的预期结果，不是丢数据；若不可接受，
  应调主编题面，不要退回旧链路。
- **首次跑的时间不可预估**：V2 单元数比旧分片多（声优 11 个基础单元 + 1 次主编），
  但单题面小、可并行；以本次真实生产记录为准。
- **`daily_prepare.py` 仍是保护文件**，脚本末尾仍打印旧链路的下一步提示。自动化已不读它，
  但人工照提示操作会回到旧链路；文档与 `daily.sh` 已改为 V2，后续若要改 `daily_prepare.py`
  需按保护集流程登记豁免。

## 七、回归结果

- CI 口径：`python -m unittest discover -s tests` → **Ran 872 tests, OK**（exit 0，56.3s）。
- `python -m pytest -q tests/test_v2_pipeline.py` → **32 passed**。
- `bash -n scripts/daily.sh` → 通过。
- `python scripts/daily_v2.py --help` / `status 261206` / `editor-prompt 261206` → 均从仓库根目录执行成功。
- 推送 commit `6e12862`（仅 5 个文件，其余 160 处工作区改动未提交）；Actions run
  [47808415459](https://github.com/EpsilonGG/epsilongg.github.io/actions/runs/47808415459) → **success**。
