"""V2 的版别规则与动态分片参数。

旧流程按「原始稿件数量」切片（声优 9 片 / Galgame 4 片 / Gplus 8 片），
V2 改为按「内容单元」切片：账号、人物、作品、互动主题。切片数由素材量
和字节预算决定，不设固定片数。

所有参数集中在这里，测试直接引用，避免散落在 prompt 文本里。
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Budget:
    """一个调用单元的输入预算。

    max_bytes 参考 Phase 2 实测的 48,000 字节上限（scripts/daily/batches.py），
    max_rows 参考 120 行。这里略收紧，因为 V2 的单元里还带引用规则。
    """

    max_bytes: int = 48_000
    max_rows: int = 120
    max_groups: int = 20


DEFAULT_BUDGET = Budget()

# 编辑精选层的输入是基础层产出的归纳索引，不是原始素材，所以预算可以更大。
# 题面除素材外还有规则引用和回答模板，按行预算 56KB 最终题面约 64KB，
# 留出一点余量避免再次出现 148KB 级别的巨型输入。
EDITORIAL_BUDGET = Budget(max_bytes=56_000, max_rows=400, max_groups=60)


DETAILED_RULES = """\
硬性要求（详细栏目 · 基础信息层）：
1. 覆盖本单元内每一条素材。**一条素材（或前后紧密相关的一组）写一组**：同账号
   先转发后又自己补了一句话，合在同一组并在 summary 里写清「先转发……随后本人
   补充……」的前后关系；互不相关的多条动态各写各组，不要并成一组，也不要
   用「等 N 项」压缩。不同账号即使围绕同一事件也各写各组，事件合并留给
   「今日看点」层。
2. 保留重要事实、时间、人物、作品名和来源归属。每条 sources 至少一条，且必须
   是本单元列出的 key；不得引用本单元以外的来源。
3. 禁止把原始抓取结果直接复制到日报。要写成中文转述；日文作品名/曲名/人名/
   品牌名照术语表原样保留，其余不得出现日文助词、谓语词尾或整句日文。
4. 不得编造素材里不存在的事实。请求不等于已完成，计划不等于已发生，否定不能丢。
5. 转发必须写成「A 转发了 B 的消息，内容是……」，B 的内容不算 A 的原创。
   `publisher` 才是原作者，时间线账号只是转发者。
6. 人名照材料写，不按读音猜成名单里相近的人。**账号一律写显示名**：把 handle
   换成题面「账号显示名」右列的名字，右列名字要去掉罗马字别名与「@接稿中」这类尾巴
   （`泉彩　SAI　IZUMI` 写 `泉彩`，`泉彩@C109日曜日` 写 `泉彩`）。**裸 handle 不算
   人名**：`kisaragiyu` 要写 `如月 ゆう`，`ac______` 要写 `泉彩`；没有显示名时照材料
   写人名，不要用裸 handle 顶替。
7. 每组 `summary` 写这一条（或这一组紧密相关素材）的**简要内容**，不超过 100 字
   （标点也算）。写长了会在句子中间被切掉；细节放不进去就挪到 `facts`。
   **整期详细栏不设总字数上限**——当天有几条就写几条，页面按账号归并后逐条编号展示。
8. 页面「详细」是**一行一个账号**：程序会把同一 handle 的所有组按时间顺序归并，
   每条 summary 逐条编号展示、每条来源都保留。`key` 写该账号 handle 或该组的
   主题名均可；**不许把某条素材排除在 groups 之外**，否则那一条在页面上彻底消失。
9. 只输出 JSON，不要 Markdown 代码围栏，不要在 JSON 前后写解释。
"""

NEW_WORKS_RULES = """\
硬性要求（新作情况 · 基础信息层）：
1. 从**全部**素材中独立提取作品信息，同一作品的多条消息合并成一个作品条目。
2. 必须明确区分四种状态，写到 status 字段：
   announced（当天首次公布） / released（当天正式发售或配信） /
   progress（已公布作品的新进展） / repromotion（仅再次宣传的既有作品）。
3. 保留作品名、发布主体、发布日期、发售日期、参与人员、作品链接（若有）。
   作品名完整照抄书名号内全部字符，不截断、不拼接说明。
4. 普通日常动态不得归入新作。影片/PV 本身不算新作，需交叉确认；汉化「决定」
   算新作，已发售不算。
5. item_ids 必须是素材里真实存在的 key；每条新作至少挂一个 key。
6. 只输出 JSON，不要 Markdown 代码围栏，不要在 JSON 前后写解释。
"""

HIGHLIGHTS_RULES = """\
硬性要求（今日要点 · 编辑精选层）：
1. 你的输入是**已经完成的基础信息索引**（详细栏目 + 新作情况的归纳结果），
   不是原始素材。不得离开这份索引重新收集或罗列消息。
2. 这是编辑判断，不是重新总结所有消息。按价值筛选：重大新作/企划、重要作品
   发布发售进展、有影响力的行业或创作者动态、特殊意义的活动合作、其他值得
   优先关注的事件。
3. 不设必须凑足的条目数；当天没有够格的就空数组。同一事件只保留一个主要条目。
4. 不重复详细栏目已经完整说明的内容。可以引用其核心信息，但要重新组织成简洁的
   新闻摘要，并说明事件本身**及其值得关注的原因**。避免空泛评价和主观夸大。
5. 每条要有 sources（来自索引里的 source_keys）和 base_ids（指向索引条目），
   能够追溯回基础素材与原始链接。每条具备独立阅读价值。
   若认为当天没有够格条目，highlights 可以为空数组，但必须在 decision 字段写明理由。
6. 上两期已用过的头条与看点一律降级；只有当天有新事实才值得再上。
7. 涉及账号时写显示名，不写裸 handle（英文/数字账号名）：`kisaragiyu` 写
   `如月 ゆう`，`ac______` 写 `泉彩`；有中日文名时去掉后面的罗马字别名与
   `@状态/赶稿中` 之类的尾巴。转发写「A 转发了 B 的消息」，A、B 都是显示名。
8. 只输出 JSON，不要 Markdown 代码围栏，不要在 JSON 前后写解释。
"""

INTERACTIONS_RULES = """\
硬性要求（互动内容 · 编辑精选层）：
1. 你的输入是**已经完成的基础信息索引**，不是原始素材。不得独立于基础信息层
   重新收集消息。
2. 提炼有代表性的交流、回应、讨论：创作者之间围绕作品的交流、声优与粉丝有实质
   内容的问答、多账号围绕同一事件的讨论、有代表性的补充与观点。
3. **转发本身不构成互动价值**。只有转发包含独立观点、有效补充、明确交流意图或
   代表性传播意义时才考虑收录。禁止按时间顺序罗列全部转发、简单列出所有回复、
   把普通点赞或表情反应当独立互动、为凑篇幅重复引用详细栏目。
4. 多个账号围绕同一话题的互动**合并成一个话题单元**。每个单元写：主题、参与
   账号或人物、交流核心内容、值得关注的原因、代表性原始链接。
5. 每条要有 sources 和 base_ids，能追溯回基础素材。目标是让读者理解当天发生了
   什么交流，不是读一份消息清单。
6. 人名写显示名，不写裸 handle；显示名按题面右列去掉罗马字别名与状态尾巴。
7. 只输出 JSON，不要 Markdown 代码围栏，不要在 JSON 前后写解释。
"""

RULES_BY_STAGE = {
    "detailed": DETAILED_RULES,
    "new_works": NEW_WORKS_RULES,
    "highlights": HIGHLIGHTS_RULES,
    "interactions": INTERACTIONS_RULES,
}

# 各版别的内容差异（共用流水线，规则按 kind 分）
KIND_RULES = {
    "voice": {
        "label": "声优日报",
        "detail_group_by": "account",
        "new_work_group_by": "work",
        "has_ja": True,
        "works_in_answer": True,
        "insights_in_answer": False,
    },
    "galgame": {
        "label": "Galgame 日报",
        "detail_group_by": "account",
        "new_work_group_by": "work",
        "has_ja": False,
        "works_in_answer": True,
        "insights_in_answer": False,
    },
    "gplus": {
        "label": "Gplus 日报",
        "detail_group_by": "account",
        "new_work_group_by": "work",
        "has_ja": False,
        # Gplus 没有作品动态栏目，作品信息并入详细；insights 承担总结。
        "works_in_answer": False,
        "insights_in_answer": True,
    },
}

# 拒答分类：区分原因才能「单单元重试、隔离素材、不整批重跑」。
REFUSAL_KINDS = (
    "content_filter",       # 提供方内容过滤（成人/同人音声等）
    "agent_refusal",        # 提供方只回一句泛化拒答，没有说明原因（需结合题面诊断）
    "context_overflow",     # 输入过大
    "format_error",         # 输出不是合法 JSON / 形状不符
    "validation_reject",    # 判卷拒绝（来源 key、长度、句柄等）
    "timeout",
    "unknown",
)

# 2026-12-07 实测：基础层题面直接带露骨原文时，子代理连「只读一个单元」
# 都回 "Sorry, I can't respond to this question."。这些词只用于**识别**
# 需要隔离的行，绝不被重新写进题面或日报。
SENSITIVE_MARKERS = (
    "FANZA", "同人", "ASMR", "R18", "お漏らし", "ふぇち", "巨乳",
    "脳イキ", "electro", "kneepillow", "momojiri", "nyugyo",
    "おまんこ", "オナニー", "中出し", "潮吹き", "耳舐め", "エロ",
    "孕ませ", "催眠音声", "性教育", "痴女",
    # 2026-12-07 真实题面漏检的词：候选标题/evidence 曾把这类原文带进主编题面。
    "NTR", "オナサポ", "おっぱい", "フェラ", "アナル", "射精", "性器",
    "まんこ", "ちんぽ", "パイズリ",
)


def is_sensitive(text: str) -> bool:
    """命中敏感标记即视为不能进入模型题面（只用于隔离判定，不用于改写）。"""
    upper = str(text or "").upper()
    return any(marker.upper() in upper for marker in SENSITIVE_MARKERS)

# 附加到基础层共享规则末尾：被隔离的行没有原文，模型不得凭空归纳。
QUARANTINE_RULES = """
8. `quarantined: true` 的行，原文因内容安全已从题面移除。不要猜写它的内容，
   不要把它写进 groups / works；把它的 id 放进 `unresolved_ids`，交人工裁决。
   原始素材仍完整保留在基础索引里，来源与链接可追溯。
"""

# 头条/作品标题提取：书名号 + 日文题名常见符号
TITLE_RE = r"[『《【]([^』》】]{2,80})[』》】]"

# 作品候选闸门：这些不是作品名，只是标签/动作/促销词。命中后不直接丢弃，
# 而是降为「待核实」，由一次全局主编决定；程序不替主编做编辑判断。
NON_WORK_TITLES = frozenset({
    "ランキング情報", "出演情報", "ASMR／KU100", "EarCleaning,Ear pressure/作業用",
    "DMM", "拡散お願いします！", "今日は何の日？", "【10周年記念作品",
    "お菓子代", "そのキャラが主役のラジオ特番", "どすけべプラン限定",
    "グループ", "一週間限定無料配布中‼️", "第26回！#神姫PROJECT 開発室",
    "魔王チロルニア/大山チロル", "㊗️マスターアップ済‼️", "水着ver.",
    "神衣ver.", "通常版", "Ｂ２タペストリー付き", "逆NTRってなに？",
})

NON_WORK_TITLE_PATTERNS = (
    r"^#",                       # 话题标签
    r"情報$",                    # 「…情報」是栏目/分类词
    r"(お願い|拡散|配布|限定|セール|まとめ買い)",
    r"(ver\.|バージョン|通常版|最新版)$",
    r"(タペストリー|グッズ|景品|特典)$",
    r"^\d{1,2}月\d{1,2}日",       # 日期不是标题
)

# 事件状态：程序只给候选，最终状态由全局主编确认。
WORK_EVENT_PATTERNS = (
    ("released", ("発売", "配信開始", "公開", "リリース", "販売開始", "発売中", "已发售")),
    ("announced", ("発表", "新作", "予告", "公開決定", "首次公布")),
    ("progress", ("新情報", "追加", "更新", "PV", "マスターアップ", "新进展")),
    ("repromotion", ("再配信", "再販", "セール", "割引", "まとめ買い", "再宣传")),
)

# 一次全局主编的最小输出；字段名保持不变，不新增版本号。
GLOBAL_EDITOR_OUTPUT = {
    "summary": "≤70 字，页面副标题；写今天最值得说的一件事",
    "headline": "本日头条；没有够格头条时写空字符串，并在 decision 说明",
    "decision": "头条取舍、事件归属与未选原因；不允许为空",
    "works": [
        {
            "title": "作品全名",
            "status": "announced|released|progress|repromotion",
            "publisher": "发布主体",
            "date": "发布/发售日期，没有就留空",
            "people": ["参与人员"],
            "summary": "一句话说明事件动作与新闻价值",
            "item_ids": ["x:…"],
            "evidence": ["source_ids 中最关键的一句原文"],
            "confidence": "high|medium|low",
        }
    ],
    "highlights": [
        {
            "text": "新闻摘要，写事件本身及值得关注的原因",
            "sources": ["x:…"],
            "base_ids": ["x:…"],
            "rank": "headline|major|minor",
        }
    ],
    "insights": [
        {
            "text": "跨账号观察或综合判断；Gplus 的「总结」用这一栏，不是逐条看点",
            "sources": ["x:…"],
            "base_ids": ["x:…"],
        }
    ],
    "interactions": [
        {
            "topic": "话题名，不能为空",
            "participants": ["账号或人物"],
            "text": "交流核心内容",
            "why": "值得关注的原因，不能为空",
            "sources": ["x:…"],
            "base_ids": ["x:…"],
        }
    ],
}
