"""日报生产系统 V2：基础信息层 + 编辑精选层 + 统一校验。

设计依据见 README/reports/daily-v2-refactor-2026-12-07.md。

V2 是一个**新增的、可回退的层**：它不修改 scripts/daily/ 里的任何稳定模块，
只在 out/<期号>/v2/ 下写中间产物，最后复用 daily apply / confirm / publish
（或 gplus_publish）这些既有闸门落正本。关掉 V2 就等于回到旧链路。

四个栏目分成两层，依赖是硬约束：
    基础信息层：detailed（详细） + new_works（新作）    <- 只依赖抓取结果
    编辑精选层：highlights（今日要点） + interactions（互动） <- 依赖基础信息层全部完成
    统一校验 -> 定稿 -> 长图 -> 发布

三个版别共用代码，规则按 kind 区分（voice / galgame / gplus）。
"""
from __future__ import annotations

__version__ = "2.0.1"
SCHEMA_VERSION = 1

# V2 自己的 prompt 版本。与 scripts/daily/cache.py::PROMPT_VERSION 分开：
# 旧题面仍在生产中使用，V2 题面变更只影响 V2 的缓存指纹。
PROMPT_VERSION = 2

FORMAT_BASE = "epsilongg.v2.base-index/1"
FORMAT_STATE = "epsilongg.v2.state/1"
FORMAT_PLAN = "epsilongg.v2.dispatch/1"

KINDS = ("voice", "galgame", "gplus")

# 四个栏目。前两个是基础层，后两个是精选层。
STAGES_BASE = ("detailed", "new_works")
STAGES_EDITORIAL = ("highlights", "interactions")
STAGES = STAGES_BASE + STAGES_EDITORIAL

# 精选层依赖基础层全部完成；这是流程图的核心约束，写成常量便于测试引用。
STAGE_DEPENDENCIES = {
    "detailed": (),
    "new_works": (),
    "highlights": STAGES_BASE,
    "interactions": STAGES_BASE,
}


def kind_of_issue(issue_id: str) -> str:
    """从期号判断版别。Gplus_NNN 与 YYMMDD-gp -> gplus。"""
    if str(issue_id).startswith("Gplus_") or str(issue_id).endswith("-gp"):
        return "gplus"
    if "-" in str(issue_id):
        return "galgame"
    return "voice"
