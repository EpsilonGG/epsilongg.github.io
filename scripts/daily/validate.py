"""M3.2 / M3.4 判卷：结构 + 三条硬规则，报错指到字段路径。

判卷比出题严格是故意的。模型答错一次只浪费一次生成，**判卷放过一次**却会让
一句没有出处的话进正本，之后再没人能分辨它是转述还是编的。

检查顺序（先便宜后贵）：

1. 形状：走 `schemas/generation.schema.json`（M1.4 的极简校验器，零依赖）。
2. 语言：整句写成日文的回答直接作废（2026-11-05 261105 事故）。
3. 来源：每条 claim 至少一个 `sources`，且每个 key 都真实存在于本期材料里。
4. 归属：`handle` 必须在名单内，且必须是本题 `handles` 里的（防止把 A 的话写进 B 的名下）。
5. 唯一：同一个 handle 不许出现两次。

第 2 条不是靠提示词自觉：`scripts/daily_lang.py` 数日语语法信号与中文独有标记，
只在「日文信号 ≥ 2 且中文标记 == 0」时判日文，所以日文作品名／人名不会误杀。
它和题面里的简体中文硬规则是一对——提示词会漂移，判卷不会。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

# `daily_lang` 与 `daily` 包同在 scripts/ 下；包能被 import 就说明 scripts/ 在 sys.path。
# 判卷层不依赖统一内容层，也不依赖任何第三方包。
import daily_lang  # noqa: E402

from .roster import Roster  # noqa: E402
from .schema import DESCRIPTION_MAX, SchemaError, load_schema, validate  # noqa: E402


@dataclass
class Problem:
    path: str
    message: str

    def __str__(self) -> str:
        return f"{self.path}: {self.message}"


@dataclass
class ValidationError(ValueError):
    problems: list[Problem] = field(default_factory=list)

    def __str__(self) -> str:
        head = f"回答不合格（{len(self.problems)} 处）："
        return "\n".join([head] + [f"  - {p}" for p in self.problems])


# B 站句柄是 `bili_<uid>`。名单里本来有显示名，但出题材料只带句柄，
# 模型会照抄进叙述——261118-g 的两条互动因此把「被炒的炒饭 / 33祖传上色」
# 写成了 `bili_16302815` / `bili_138256`。题面已加显示名表，这里再兜一道机械闸门。
_BILI_UID_RE = re.compile(r"(?<![A-Za-z0-9_])bili_\d{4,}(?![A-Za-z0-9_])")


def _uid_in_prose(answer: dict) -> list[tuple[str, str]]:
    """叙述字段里漏出的 `bili_<uid>`。handle 字段不算——那是它的正经写法。"""
    hits: list[tuple[str, str]] = []
    if isinstance(answer.get("summary"), str):
        hits.extend(
            (f"$.summary", m.group(0))
            for m in _BILI_UID_RE.finditer(answer["summary"])
        )
    works = answer.get("works") or []
    for i, line in enumerate(works if isinstance(works, list) else []):
        if isinstance(line, str):
            hits.extend(
                (f"$.works[{i}]", m.group(0))
                for m in _BILI_UID_RE.finditer(line)
            )
    for field_name in ("highlights", "interactions"):
        for i, claim in enumerate(answer.get(field_name) or []):
            text = claim.get("text") if isinstance(claim, dict) else None
            if isinstance(text, str):
                hits.extend(
                    (f"$.{field_name}[{i}]", m.group(0))
                    for m in _BILI_UID_RE.finditer(text)
                )
    for i, person in enumerate(answer.get("people") or []):
        text = person.get("summary") if isinstance(person, dict) else None
        if isinstance(text, str):
            hits.extend(
                (f"$.people[{i}].summary", m.group(0))
                for m in _BILI_UID_RE.finditer(text)
            )
    return hits


def _claims(answer: dict) -> list[tuple[str, dict]]:
    out: list[tuple[str, dict]] = []
    for i, claim in enumerate(answer.get("highlights") or []):
        out.append((f"$.highlights[{i}]", claim))
    for i, claim in enumerate(answer.get("interactions") or []):
        out.append((f"$.interactions[{i}]", claim))
    for i, person in enumerate(answer.get("people") or []):
        out.append((f"$.people[{i}]", person))
    return out


# -- 事实保真第二轮（2026-11-29）-------------------------------------------
# 这些检查只做「可疑 → 人工复核」，不假装能自动判定翻译对错。结构性错误
# （分句拼不回原句、sources 越界）仍是硬失败。

_REQUEST_RE = re.compile(r"Wishlist|Enter now|enter now|お願い|してください|ご応募|応募して|参加して|RTして")
_DONE_RE = re.compile(r"开放|已开放|已完成|已决定|已经|开始发售")
_META_RE = re.compile(r"用[^，。；]{0,3}语(?:发|写|说|发文)")
_NEG_RE = re.compile(r"ではなく|ではない|じゃない|ありません|ではないです|\bnot\b")
_NEG_ZH = re.compile(r"不|没|未|无|非")
_DATE_RE = re.compile(r"(\d{4})\s*[-/年]\s*(\d{1,2})\s*[-/月]\s*(\d{1,2})")
_NAME_RE = re.compile(r"^[A-Za-z0-9_.]{2,24}$|^[\u3040-\u30ff\u4e00-\u9fff]{2,8}$")


def _source_for(answer: dict, sources: dict[str, str], claim: dict) -> str:
    return "\n".join(str(sources.get(str(k), ""))
                     for k in (claim.get("sources") or []))


def fidelity_flags(answer: dict, sources: dict[str, str], roster: Roster) -> list[dict]:
    """返回需要人工复核的可疑点，每项 {path, code, message, evidence}。"""
    flags: list[dict] = []

    def add(path: str, code: str, message: str, evidence: str) -> None:
        flags.append({"path": path, "code": code, "message": message,
                      "evidence": str(evidence)[:160]})

    all_source = "\n".join(sources.values())
    # 品牌 / 媒体 / B站账号的名字经常只在中文里出现（简称、译名），拿它们当
    # 「人名被替换」会很吵；这一项只盯真正的声优 / 社团 / 个人名义。
    names = {str(getattr(a, "name", "") or "").strip()
             for a in (roster.accounts if hasattr(roster, "accounts") else [])
             if getattr(a, "category", "") not in {"manufacturer", "info", "bili_gal"}}
    names = {n for n in names if _NAME_RE.match(n)}

    for path, claim in _claims(answer):
        text = str(claim.get("text") or claim.get("summary") or "")
        src = _source_for(answer, sources, claim)
        if not text or not src:
            continue
        # 请求语气被写成已完成事实（SEVEN DAYS "Wishlist the game on Steam" 事故）。
        if _REQUEST_RE.search(src) and _DONE_RE.search(text):
            add(path, "request_as_fact",
                "材料是请求 / 招募语气，中文写成已完成或已决定；请逐字核对动作主体。",
                src)
        # 只写「用韩语发同一条活动」之类元描述，没有真正翻译外语内容。
        if _META_RE.search(text) and len(src) >= 12:
            add(path, "meta_description",
                "只描述了「用某语言发」，没有把外语原文的事实译出来。", text)
        # 人名替换（Ayumi. → 歩サラ 事故）与通用专名漂移。
        if "Ayumi." in src and "歩サラ" in text and "歩サラ" not in src:
            add(path, "person_substitution",
                "正文里的 Ayumi. 不得替换成读音相近的名单人名（歩サラ）。", text)
        if names:
            handle = str(claim.get("handle") or "")
            display = str((roster.account(handle).name if roster.account(handle) else "") or "")
            for name in sorted(names):
                if len(name) < 2 or name == display or name not in text:
                    continue
                if name in src or name in all_source:
                    continue
                add(path, "proper_noun_unverified",
                    f"中文里的专名「{name}」在来源原文里找不到，也不是该账号显示名；请核对是否替换了主体。",
                    text)
                break
        # 否定被吞掉。
        if _NEG_RE.search(src) and not _NEG_ZH.search(text):
            add(path, "negation_loss",
                "原文有否定表达，中文里没有对应否定；请核对肯定 / 否定。", src)
        # 日期漂移：中文写了来源里没有的年月日。
        src_dates = {"".join(m.groups()) for m in _DATE_RE.finditer(src)}
        for m in _DATE_RE.finditer(text):
            token = "".join(m.groups())
            if token not in src_dates:
                add(path, "date_drift",
                    f"中文日期 {m.group(0)} 在来源原文里找不到。", text)
                break
    return flags


def check_clause_sources(answer: dict) -> list[Problem]:
    """可选 `people[].clauses` 必须逐字拼回 summary，且 sources 不越界。"""
    problems: list[Problem] = []
    for i, person in enumerate(answer.get("people") or []):
        clauses = person.get("clauses")
        if clauses is None:
            continue
        path = f"$.people[{i}].clauses"
        summary = str(person.get("summary") or "")
        row_sources = set(person.get("sources") or [])
        if not isinstance(clauses, list) or not clauses:
            problems.append(Problem(path, "提供了 clauses 但为空；要么写全，要么整个字段不写"))
            continue
        texts: list[str] = []
        for j, clause in enumerate(clauses):
            if not isinstance(clause, dict):
                problems.append(Problem(f"{path}[{j}]", "分句必须是对象"))
                continue
            piece = clause.get("text")
            if not isinstance(piece, str) or not piece:
                problems.append(Problem(f"{path}[{j}].text", "分句文本不能为空"))
                continue
            texts.append(piece)
            srcs = clause.get("sources")
            if not isinstance(srcs, list) or not srcs:
                problems.append(Problem(f"{path}[{j}].sources", "分句必须至少有一个来源 key"))
            elif not set(srcs).issubset(row_sources):
                problems.append(Problem(f"{path}[{j}].sources",
                                        "分句来源必须是该人 sources 的子集，不许发明 key"))
        if "".join(texts) != summary:
            problems.append(Problem(path, "分句按序拼接必须逐字等于 summary"))
    return problems


def write_fidelity_review(path: Path | None, flags: list[dict], issue: str) -> None:
    """把可疑点落成人工复核队列；没有可疑点也写空队列，便于区分「没跑」与「跑过无问题」。"""
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "issue": issue,
        "status": "pending_review" if flags else "clean",
        "flags": flags,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def validate_answer(
    answer: dict,
    *,
    roster: Roster,
    known_keys: set[str],
    handles: set[str] | None = None,
    category: str | None = None,
    source_texts: dict[str, str] | None = None,
    review_sink: Path | None = None,
    issue: str = "",
) -> None:
    """不合格抛 `ValidationError`；可疑事实写人工复核队列，合格返回 None。"""
    problems: list[Problem] = []

    try:
        validate(answer, load_schema("generation"))
    except SchemaError as exc:
        problems.append(Problem(exc.path, exc.message))
        # 形状都不对，后面的检查没有意义（字段可能是字符串而不是列表）
        raise ValidationError(problems) from None

    # 语言闸门：材料全是日文推文，模型有时会顺着材料把整篇中文稿写成日文。
    # 单靠题面那句「请用简体中文」拦不住——这里是 apply 之前的机械判卷。
    drift = daily_lang.scan_answer(answer)
    for path, text in drift[:8]:
        problems.append(
            Problem(path, f"整句写成了日文，中文日报只收简体中文叙述：{text[:48]}")
        )
    if len(drift) > 8:
        problems.append(
            Problem("$", f"另有 {len(drift) - 8} 句日文漂移（本期合计 {len(drift)} 句）")
        )

    # 显示名闸门：句柄只许出现在 people[].handle，叙述里必须写名单里的显示名。
    for path, token in _uid_in_prose(answer)[:8]:
        problems.append(
            Problem(path, f"叙述里不要写 {token}，用账号显示名（句柄只放在 people[].handle）")
        )

    cid = str(answer.get("category") or category or "")
    if category and cid and cid != category:
        problems.append(Problem("$.category", f"本题是 {category}，回答写的是 {cid}"))

    # 「全局题」的 summary 会变成页面的 description，按副标题的上限判
    if cid == "all":
        summary = str(answer.get("summary") or "")
        if len(summary) > DESCRIPTION_MAX:
            problems.append(
                Problem(
                    "$.summary",
                    f"全局摘要会当成 description，上限 {DESCRIPTION_MAX} 字，实际 {len(summary)}",
                )
            )

    for path, claim in _claims(answer):
        sources = claim.get("sources")
        if not isinstance(sources, list) or not sources:
            problems.append(Problem(f"{path}.sources", "没有来源。每句话都必须能指回一条推文"))
            continue
        for j, key in enumerate(sources):
            if str(key) not in known_keys:
                problems.append(Problem(f"{path}.sources[{j}]", f"来源不存在：{key}"))

    seen: dict[str, int] = {}
    for i, person in enumerate(answer.get("people") or []):
        handle = str(person.get("handle") or "").strip()
        path = f"$.people[{i}].handle"
        if not roster.is_known(handle):
            problems.append(Problem(path, f"不在名单里：{handle}（模型不许发明账号）"))
        elif handles is not None and handle not in handles:
            problems.append(Problem(path, f"不在本题的 handles 里：{handle}"))
        if handle in seen:
            problems.append(Problem(path, f"重复出现：{handle}（第一次在 people[{seen[handle]}]）"))
        else:
            seen[handle] = i

    # 可选分句级出处：拼不回原句 / 越界 sources 是结构性错误，整份作废。
    problems.extend(check_clause_sources(answer))
    # 第二轮事实对照：可疑点只进人工复核队列，不冒充「校验通过」。
    if source_texts is not None:
        write_fidelity_review(review_sink, fidelity_flags(answer, source_texts, roster), issue)

    if problems:
        raise ValidationError(problems)
