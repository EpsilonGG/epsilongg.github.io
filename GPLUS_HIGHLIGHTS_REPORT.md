# Gplus「今日要点」（highlights）选取规则审计报告与精简方案

日期：2026-12-08  
范围：V2 全局主编 → editorial gate → assemble → gplus_publish → 站点渲染  
基准：`data/daily/261207-gp/report.json`（118 条 today's highlights）

---

## 一、结论先行

1. **代码里没有「选哪几条」的硬规则。** `HIGHLIGHTS_RULES` 只写了价值取向，没有条数上限、没有单条字数上限、没有「不收什么」的清单。
2. **261207 的主编根本没看到规则正文。** `config.py` 里定义了 `HIGHLIGHTS_RULES`，但当时 `global_editor.py` 只在 `editorial-input.json` 写了**指向不存在文件的路径**；`GLOBAL.md` 正文里没有任何选取标准。工作区里现在的修复（生成规则文件、写到 `editorial-input.json`）是**未提交**改动，261207 生产时并未生效。
3. **编辑收到的候选池几乎是全量、无排序**：489 条 source index、427 个 detailed groups、452 条 core facts、233 个作品候选，没有任何相关性预筛；`GLOBAL.md` 里只嵌了前 60 组。
4. **闸门只查「有没有排序标记」，而且用的是 `any()`**：118 条里有 1 条 headline、32 条 major、85 条 minor，任意一条有 rank 就通过；`minor` 本身没有上限。装配时 `rank` 还被丢弃。
5. **单条 `text` 没有任何长度约束。** ≤70 字只约束页面副标题 `description`；`highlights[].text` 在 schema、publisher、站点渲染里都只有 `minLength: 1`。
6. **「不限条数」是 2026-11-26 的明确裁决**，写在自动化 prompt 和 `docs/daily-report-guide.md` 里。要改成上限，**必须先由你确认并同步改 prompt/文档**，否则模型仍被要求「有几条写几条」，程序和模型会互相打架。
7. 低价值条目的 source key **同时存在于 people 的 sources 里**，把它们从 highlights 移除不会丢证据、不会断链。

---

## 二、现在的规则到底是什么（逐层）

### 2.1 编辑层：`scripts/v2/config.py:73-88` `HIGHLIGHTS_RULES`

原文要点（逐条）：

| # | 规则 | 是否硬约束 |
|---|---|---|
| 1 | 输入是已完成的基础信息索引，不得离开索引重新收集 | 提示性 |
| 2 | 按价值筛选：重大新作/企划、重要作品发布发售进展、有影响力的行业或创作者动态、特殊意义活动合作 | 提示性，**无排除清单** |
| 3 | 不设必须凑足的条目数；没有够格的就空数组；同一事件只留一条 | 只有下限解除，**无上限** |
| 4 | 不重复详细栏；重新组织成简洁新闻摘要，说明事件**及值得关注的原因** | 提示性，**无字数** |
| 5 | 每条要有 sources / base_ids，可追溯 | 真实闸门检查 |
| 6 | 上两期头条与看点降级 | 提示性 |
| 7 | 只输出 JSON | 格式性 |

**缺失**：单条字数、栏目条数、minor 条数、禁收项（日期区间/营业时间/受理时段/画师署名/店铺特典/抽奖/生日/尺码）、转发来源名册长度。

### 2.2 输出模板

- `scripts/v2/config.py:228-235` `GLOBAL_EDITOR_OUTPUT`：`"text": "新闻摘要，写事件本身及值得关注的原因"`，无长度标注。
- `scripts/v2/prompts.py:54-58` `OUTPUT_SCHEMA["highlights"]`：同样无长度标注。
- `≤70 字` 只出现在 `summary` → `description`：`schemas/report.schema.json:38`、`src/content.config.ts:136`、`scripts/daily/schema.py:24`。装配层还先 `_clip(..., 60)`（`scripts/v2/assemble.py:23, 266, 404`），所以副标题实际 ≤60。

### 2.3 闸门：`scripts/v2/stages.py:361-381`

只检查四件事：

```python
if len(highlights) > 3 and not any(i.get("rank") for i in highlights):
    problems.append("highlights: no rank/主次标记")
```

- `any()` 语义：118 条里只要 1 条有 rank 就过。
- 没有条数上限、没有字数检查、没有低价值识别、没有「日期区间/署名」告警。
- 261207 的 `out/261207-gp/v2/gates/editorial.json`：`problems: []`，`highlights: 118`，`cross_column_duplicate_rate: 0.322`。

### 2.4 装配与出口

- `scripts/v2/assemble.py:332-336`（Gplus）只保留 `text` + `sources`，**丢掉 rank**。
- `scripts/daily/apply.py:214-225` 原样写入 `report["highlights"]`。
- `scripts/gplus_publish.py` 不检查 highlights 长度/条数。
- `src/layouts/DailyLayout.astro:381-382` 全量渲染，不截断。
- `schemas/report.schema.json:49-59`：`text` 只有 `minLength: 1`。

### 2.5 文档与自动化（**与「精简」冲突的现行口径**）

- `docs/daily-report-guide.md:491`：`highlights：**不限条数**（2026-11-26 用户裁决），有几条挂得住真实来源就写几条；…不要为了控篇幅删条目`
- 自动化 `f1fe582b-…`：`highlights（今日看点）…全部不限条数…上不封顶、下不设下限…不要为了控篇幅删条目`
- `README/reports/galplus-weekly-goal-plan.md:65`：同样写「不限条数」。
- 自动化给声优/Galgame 明确了取材范围（前 9 声优、厂商新作、行业事件），**给 Gplus 的 highlights 没有任何取材范围**，只说「今日看点」且与 insights 分开。

---

## 三、261207 实测：到底长在哪、无关在哪

### 3.1 数量与长度

| 指标 | 值 |
|---|---:|
| 条数 | 118 |
| 单条最短 / 中位 / 平均 / 最长 | 25 / 52 / 57 / 161 字 |
| >70 字 | 25 条 |
| >100 字 | 6 条 |
| >150 字 | 1 条 |
| 主编自标 rank | headline 1 / major 32 / minor 85 |
| 最终报告中的 rank | 0（装配丢弃） |

对比：261119–261130-gp 通常 5–14 条；261203–205 旧分块管线 208–367 条；261206-gp（V2）12 条但平均 92 字，句尾统一带「值得关注：…」。

### 3.2 具体无关信息（原文）

- **#115（用户点名例子，88 字）**：`kisaragiyu 转发了 泉彩　SAI　IZUMI 的消息，内容是大神ミオ8周年纪念商品橡胶垫受理期12月7日21时至2027年1月12日18时，ac______绘制插图。`  
  → 完整受理时段、画师署名、裸 handle；事件核心只有「大神ミオ 8 周年周边开始受理」。
- **#5（161 字，4 来源）**：`07th_official 转发了 exA-Arcadia、大阪南森町…コーハツ KO-HATSU 的消息，内容是…12月9日至15日在秋葉原Hey与大阪コーハツ试运营，新增第三风格「ゴールデン」，对战平衡全面更新，历代OP高清化并实现2帧输入。`  
  → 转发来源名册 + 完整日期 + 技术细节（2 帧输入）。
- **#10（104 字）**：POP UP SHOP 营业时间 11:00 至 20:00。
- **#112**：`#112 …12月25日发售，アリスNET特典由みわうに绘制湊晴香。` → 特典画师署名。
- **#78 / #81 / #117**：店铺特典清单、手办接单截止、衣服尺码 M～XXL。
- **#110 / #111**：同一个 WePlay 通贩话题拆成两条，来源不同，闸门按 source 去重看不到。
- **#92 / #116**：生日；**#48 / #50**：瓶盖、连体衣；**#33**：GTA6 鸽子 bug。

### 3.3 模式统计

118 条里：21 条含「转发了/引用了」，10 条含完整日期区间，9 条含时钟时间，5 条含画师/插画署名，15 条含受理/预约/截止/抽选/投票字样。**主编自己在 `decision` 里写了「个人日常、生日祝贺、抽奖转发与重复通贩信息重要性不足；同一事件的多篇转述已合并」**，但 85 条 minor 仍然全部进稿。

### 3.4 证据不会丢

抽查低价值条目 #5/#6/#10/#61/#78/#79/#81/#92/#97/#103/#105/#110–#117，其 source key **全部**也在 `people[].sources` 中。剔除这些看点不影响来源完整性。

---

## 四、为什么会这样（根因排序）

| 排序 | 根因 | 证据 |
|---|---|---|
| 1 | 编辑没看到 `HIGHLIGHTS_RULES`：rule 路径指向不存在的文件；`GLOBAL.md` 无规则正文 | `out/261207-gp/v2/prompts/shared/` 只有 detailed/new_works 两份；`GLOBAL.md:1-12` |
| 2 | 「不限条数」被理解成「凡是挂得住来源的都写」；且 Gplus 没有专属取材范围 | 自动化 prompt、`docs/daily-report-guide.md:491`；85 条 minor |
| 3 | 候选池无预排序、无价值分，编辑面对 427 组全量 | `editorial-input.json` counts；`global_editor.py:263-267` |
| 4 | 闸门只查 `any(rank)`，无字数/条数/minor 上限 | `stages.py:380-381` |
| 5 | detailed 层事实本身带完整日期/时段/署名，编辑直接搬进看点 | `GLOBAL.md` 里 detailed group 示例 |
| 6 | assemble 丢 rank，主次信息到页面层消失 | `assemble.py:336` |

---

## 五、可执行方案（分步，含确切文件与代码）

> ⚠️ **前置决策**：第 3、4 步会引入「Gplus ≤6 条 / 单条 ≤70 字 / minor ≤2」上限，**推翻 2026-11-26「不限条数」裁决**。必须先由你确认；确认后第 5 步同步改 prompt 与文档，否则模型和闸门会互相冲突。  
> 如果你只想「不改条数、只剔除无关信息」，可以**只做第 1、2、6 步 + 第 3 步里的字数与告警部分**，保留不限条数。

### 第 1 步：让主编真正看到规则（不依赖文件是否存在）

文件：`scripts/v2/global_editor.py`（`build_prompt()`，约 269-304 行）

现状工作区已有未提交修复：生成 shared 规则文件并在 `editorial-input.json` 写 `fingerprint`。这解决了「路径悬空」，但**规则正文仍未进 `GLOBAL.md`**。在 `build_prompt()` 的指令块里、在「只输出 JSON」之前插入：

```python
            "## 今日要点硬性规则（逐条遵守）",
            HIGHLIGHTS_RULES,
            "",
```

并在文件头 import：`from .config import GLOBAL_EDITOR_OUTPUT, HIGHLIGHTS_RULES, is_sensitive`。

效果：不管 `prompts/shared/highlights-rules.md` 是否存在，题面里一定有选材标准。

### 第 2 步：改写 `HIGHLIGHTS_RULES` 正文（不删除已有约束）

文件：`scripts/v2/config.py:73-88`

- 保留第 1、3、6、7 条。
- 第 2 条末尾追加排除清单：

```text
   **不收**：单账号日常/天气/生日、单条促销或受理截止时段、店铺特典清单、
   周边尺码、转发抽奖、无法确认重要性的小更新。同一事件只保留一个主要条目。
```

- 第 3 条改为（**需前置决策**）：`Gplus 本期最多 6 条、声优/Galgame 最多 8 条；宁缺毋滥。`
- 第 4 条追加：

```text
   每条 `text` ≤70 字（含标点），只写事件核心 + 一句「值得关注的原因」。
   **不写完整起止日期、营业时间、受理时段（如「12月7日21时至2027年1月12日18时」）、
   价格折扣明细、画师/声优署名清单、店铺名清单、转发来源名册**；
   这些细节留在 detailed / people，读者按 sources 可查原文。
```

- 新增第 8 条：`每条必须写 rank；minor 最多 2 条。超出上限时把低价值条目移出 highlights（来源仍在 detailed / people），不要靠删来源过闸门。`
- 新增第 9 条：`转发/引用写「A 转发了 B 的消息」，B 最多列 2 个显示名，不得把整串转发来源写进一条看点。`
- 同步改 `GLOBAL_EDITOR_OUTPUT["highlights"][0]["text"]`（`config.py:228-235`）与 `OUTPUT_SCHEMA["highlights"]`（`prompts.py:54-58`）的字段说明。

### 第 3 步：把规则变成闸门失败项

文件：`scripts/v2/config.py` 新增

```python
HIGHLIGHTS_LIMITS = {
    "gplus":   {"max_items": 6, "max_chars": 70, "max_minor": 2},
    "voice":   {"max_items": 8, "max_chars": 70, "max_minor": 2},
    "galgame": {"max_items": 8, "max_chars": 70, "max_minor": 2},
}
```

文件：`scripts/v2/stages.py`（`editorial_gate()`，约 380 行后）追加：

```python
    lim = HIGHLIGHTS_LIMITS[kind_of_issue(issue)]
    if len(highlights) > lim["max_items"]:
        problems.append(f"highlights: {len(highlights)} items > {lim['max_items']}")
    for i, item in enumerate(highlights):
        text = str(item.get("text") or "").strip()
        if len(text) > lim["max_chars"]:
            problems.append(f"highlights[{i}]: text {len(text)} > {lim['max_chars']} chars")
        if not item.get("rank"):
            problems.append(f"highlights[{i}]: missing rank")
    if sum(1 for i in highlights if i.get("rank") == "minor") > lim["max_minor"]:
        problems.append(f"highlights: too many minor items (>{lim['max_minor']})")
```

同时把旧的 `any()` rank 检查升级为逐条 `all()` 语义（上面已覆盖）。另加**非致命 warnings**，不硬失败合理事件日期：

```python
    for i, item in enumerate(highlights):
        t = str(item.get("text") or "")
        if re.search(r"\d{1,2}月\d{1,2}日.*至|受理期|绘制插图|绘制.*特典|营业时间", t):
            warnings.append(f"highlights[{i}]: boilerplate detail; move to detailed")
```

`warnings` 需要加到 gate 结果 `{"ok", "problems", ...}` 里（`stages.py:436-450`）。

### 第 4 步：publisher 兜底（Gplus）

文件：`scripts/gplus_publish.py`，在 `check()` 的 claims 检查处（约 69-87 行）追加：

```python
    for i, claim in enumerate(report.get("highlights", [])):
        text = str(claim.get("text") or "")
        if len(text) > 70:
            errors.append(f"highlights[{i}]: text > 70 chars ({len(text)})")
```

不加条数检查（V2 gate  owns 条数），保留历史 `--all` 行为。

### 第 5 步：同步文档与自动化（必须同批）

- `docs/daily-report-guide.md:491`：把「不限条数」替换为「Gplus ≤6 条 / 单条 ≤70 字；works / interactions / insights 仍不限条数；不写日期区间、受理时段、画师署名、店铺清单」。
- `README/reports/galplus-weekly-goal-plan.md:65`：同样替换。
- 自动化 `f1fe582b-…`：改「出稿条数」句；在「一次主编口径」加「每条 highlights 必须带 rank，minor ≤2；日期区间/受理时段/画师署名/店铺清单留详细栏」；**给 Gplus 补一条选材范围**（目前完全缺失），建议：`Gplus 今日要点优先：重大新作/企划、行业级动向、有影响力的创作者动态、特殊意义合作；名单内账号的日常与纯转发下沉详细栏。`
- `src/content.config.ts:137-145` 的注释是声优口径，可改成按 kind 说明（纯注释，不改运行时）。

### 第 6 步：验证（实施后必须跑）

1. `python -m unittest discover -s tests`（当前基线 926 OK）。
2. 离线 replay `261206-gp` / `261207-gp`：检查 `out/<issue>/v2/gates/editorial.json` 的新 `problems`/`warnings`，确认 `editorial-input.json` 有 `fingerprint`、`GLOBAL.md` 含规则正文。
3. 用真实答案离线 `assemble_gplus` 到**临时 target**，对比剔除前后 source key 集合，确认无来源丢失。
4. `python scripts/gplus_publish.py --issue Gplus_<NNN> --check-only`。
5. `npm run check:daily` 与 `npm run build`，确认站点 schema 与渲染无截断。
6. 人工抽查保留条目是否读起来像「事件 + 为什么值得关注」。

### 明确不做

- 不在 `DailyLayout.astro` / `daily-plain.ts` 做显示层截断（那是藏问题，不是修问题）。
- 不删 `sources` / `base_ids`，不动 quarantine，不动 `gplus_publish.py:77-87` 的转发归属检查。
- 不在预筛里删 `source_index` / `core_facts` 的行（只加可选 shortlist，全量仍留在文件里可追溯）。

---

## 六、当前状态（本轮实际做了什么 / 没做什么）

- **已实现**：显示名归一化（`scripts/account_names.py`），并接入 V2 出题、assemble、publisher、weekly、legacy digest；261207-gp 离线重装配后，`kisaragiyu 转发了 泉彩　SAI　IZUMI … ac______` 变成 `如月 ゆう 转发了 泉彩 … 泉彩`，publisher 复核 0 错误。
- **未实现**：本报告的 highlights 精简方案（等你确认「不限条数」是否改为上限）。
- **未验证**：真实模型重跑后的看点条数/长度；没有人工真值集，shortlist 的价值仍是假设。
