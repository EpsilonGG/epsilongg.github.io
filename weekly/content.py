"""内容编排的确定性规则：事件签名 / 作品纯度 / 时效性。

2026-11-29 专项优化。这里**不做语义理解**：所有判断都来自可读的明文规则与
已抽出的作品名，无法可靠判定的一律留 review 证据，不静默删除事实。
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from .config import JST

_DATE = re.compile(r"(?:20\d{2}\s*[年/.-]\s*)?(\d{1,2})\s*[月/.-]\s*(\d{1,2})")
_TIME = re.compile(r"(\d{1,2})\s*[时時:]\s*(\d{2})")
_RELATIVE = (("明後日", 2), ("后天", 2), ("後日", 2), ("明日", 1), ("明天", 1),
             ("今日", 0), ("本日", 0))
_WEEKDAY = re.compile(r"周[一二三四五六日天]|曜日")


def _compile(patterns: list[str] | tuple[str, ...]) -> list[re.Pattern]:
    return [re.compile(str(p)) for p in patterns if p]


def _first(patterns: list[re.Pattern], text: str) -> str:
    for pattern in patterns:
        match = pattern.search(text)
        if match:
            return match.group(0)
    return ""


def _all(patterns: list[re.Pattern], text: str) -> list[str]:
    found: list[str] = []
    for pattern in patterns:
        for match in pattern.finditer(text):
            value = match.group(0)
            if value not in found:
                found.append(value)
    return found


def ref_day(value: str, fallback: date) -> date:
    raw = str(value or "")
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return fallback
    return parsed.astimezone(JST).date() if parsed.tzinfo else fallback


def source_days(refs: dict, keys: list[str], fallback: date) -> list[date]:
    return [ref_day((refs.get(k) or {}).get("published_at"), fallback) for k in keys]


def event_date(text: str, days: list[date]) -> str:
    """把显式日期与相对日都归一成 MM-DD；相对日按来源发布日算，不按成形日。"""
    match = _DATE.search(str(text or ""))
    if match:
        return f"{int(match.group(1)):02d}-{int(match.group(2)):02d}"
    for word, delta in _RELATIVE:
        if word in str(text or "") and days:
            return (min(days) + timedelta(days=delta)).strftime("%m-%d")
    return ""


def event_signature(rec: dict, refs: dict, cfg: dict, today: date) -> dict | None:
    """同一作品 + 同一事件类型 + 同一对象 + 同一批次 + 同一日期才算同一事件。

    `version` 只进证据不进签名：同一受注批次的「11月30日」和「后天23时59分」
    是同一事件，时间差是补充事实而不是两个事件。
    """
    if not cfg.get("enabled", True):
        return None
    work = str(rec.get("work_canonical") or "")
    if not work and cfg.get("require_work", True):
        return None
    column = str(rec.get("column") or "")
    if cfg.get("apply_to") and column not in cfg["apply_to"]:
        return None
    primary = str(rec.get("text") or "")
    text = " ".join([primary, str(rec.get("source_text") or "")])
    etype = ""
    for entry in cfg.get("event_types") or []:
        if _first(_compile(entry.get("patterns") or []), text):
            etype = str(entry.get("name") or "")
            break
    obj = ""
    for entry in cfg.get("objects") or []:
        if _first(_compile(entry.get("patterns") or []), text):
            obj = str(entry.get("name") or "")
            break
    variant = ""
    for entry in cfg.get("versions") or []:
        if _first(_compile(entry.get("patterns") or []), text):
            variant = str(entry.get("name") or "")
            break
    days = source_days(refs, rec.get("source_index_all") or rec.get("sources") or [], today)
    # Steam 登陆公告的「发售日待定」是事件本身的属性；原文里常夹着旧作周年日，
    # 只能看中文概括有没有写死日期，否则同一批公告会因背景日期被拆成多条。
    day = event_date(primary if etype == "platform_launch" else text, days)
    # 没有事件类型或对象就绝不合并：只靠作品名会把同一作品的所有消息压成一条。
    if not etype or not obj:
        return None
    if etype in {"order_deadline", "release", "store_event"} and not day:
        return None
    if etype in {"production_complete", "sales_change"} and not day:
        return None
    return {
        "work": work, "event_type": etype, "object": obj,
        "variant": variant, "date": day,
        "key": "|".join((work, etype, obj, variant, day)),
    }


def fact_score(rec: dict, sig: dict) -> int:
    """信息完整度：日期 / 时刻 / 批次 / 条件 / 来源数，不按新旧或字数。"""
    text = " ".join([str(rec.get("text") or ""), str(rec.get("source_text") or "")])
    time_hit = _TIME.search(text)
    explicit = bool(_DATE.search(str(rec.get("text") or "")))
    return (
        (2 if sig.get("date") else 0)
        + (1 if explicit else 0)
        + (2 if time_hit else 0)
        + (1 if sig.get("variant") else 0)
        + (1 if rec.get("substantive") else 0)
        + min(len(rec.get("source_index_all") or rec.get("sources") or []), 3)
    )


def merge_events(records: list[dict], refs: dict, rules: dict, today: date) -> tuple[list[dict], list[dict], dict]:
    """事件级合并：同签名合并、来源全留、独有事实补齐，不确定进 review。"""
    cfg = rules.get("event_merge") or {}
    if not cfg.get("enabled", True):
        return records, [], {"enabled": False}
    fact_patterns = _compile(cfg.get("fact_patterns") or [])
    buckets: dict[str, list[dict]] = {}
    signatures: dict[str, dict] = {}
    for rec in records:
        sig = event_signature(rec, refs, cfg, today)
        if not sig:
            continue
        rec["event_signature"] = sig
        # review/drop 不参与自动合并：不能让一条无关 drop 把同签名的 admit
        # 全部拖进 review，那是把筛选裁决当成事件证据用了。
        if str(rec.get("verdict") or "") != "admit":
            continue
        signatures[rec["rid"]] = sig
        buckets.setdefault(sig["key"], []).append(rec)

    evidence: list[dict] = []
    kept: list[dict] = []
    consumed: set[str] = set()
    stats = {"enabled": True, "merged_groups": 0, "merged_records": 0,
             "review_groups": 0, "facts_added": 0}
    for key, group in buckets.items():
        if len(group) < 2:
            continue
        consumed.update(r["rid"] for r in group)
        sig = signatures[group[0]["rid"]]
        # clause 行才进 sections；让 highlight 赢会把合并后的整组从正文带走。
        # 来源与独有事实仍从所有行并入赢家，不会因改主条而丢证据。
        winner = max(group, key=lambda r: (
            1 if str(r.get("origin") or "") == "clause" else 0,
            fact_score(r, sig), len(r.get("sources") or []), r["rid"]))
        base_text = str(winner.get("text") or "").rstrip("。")
        added: list[str] = []
        for rec in group:
            if rec is winner:
                continue
            facts = _all(fact_patterns, str(rec.get("text") or ""))
            for fact in facts:
                if fact not in base_text and fact not in added:
                    added.append(fact)
        if added:
            winner["text"] = base_text + "（补充：" + "；".join(added) + "）。"
            stats["facts_added"] += len(added)
        winner["sources"] = sorted({k for r in group for k in (r.get("sources") or [])})
        winner["source_index_all"] = sorted(
            {k for r in group for k in (r.get("source_index_all") or r.get("sources") or [])})
        winner["merged_from"] = [r["rid"] for r in group if r is not winner]
        winner["event_signature"] = sig
        stats["merged_groups"] += 1
        stats["merged_records"] += len(group) - 1
        evidence.append({
            "stage": "event_merge", "signature": sig, "kept": winner["rid"],
            "dropped": winner["merged_from"], "reason": "同作品同事件同对象同批次同日期",
            "facts_added": added, "sources": winner["source_index_all"],
            "winner_basis": "信息完整度（日期/时刻/批次/条件/来源），非最新或最长",
        })
        kept.append(winner)
    kept.extend(r for r in records if r["rid"] not in consumed)
    kept.sort(key=lambda r: r["rid"])
    return kept, evidence, stats


def strip_mixed_birthday(text: str, cfg: dict) -> tuple[str, str]:
    """生日祝贺 + 作品事实时只去掉生日前缀，不碰作品事实。"""
    if not cfg.get("enabled", True):
        return text, ""
    for pattern in _compile(cfg.get("birthday_prefix") or []):
        match = pattern.search(text)
        if match:
            return (text[match.end():].lstrip("，, "), match.group(0))
    return text, ""


def purity_check(rec: dict, titles: set[str], cfg: dict) -> dict:
    """作品条目纯度标记：跨作品、生日混写；只标记和有限拆分，不猜事实。"""
    if not cfg.get("enabled", True):
        return {}
    text = str(rec.get("text") or "")
    work = str(rec.get("work_canonical") or "")
    removed = ""
    if rec.get("birthday") and rec.get("substantive"):
        text, removed = strip_mixed_birthday(text, cfg)
        if removed:
            rec["text"] = text
    others = []
    for opener, raw in re.findall(r"([『《])([^』》]{1,80})[』》]", str(rec.get("text") or "")):
        if raw and raw != work and raw in titles:
            others.append(raw)
    return {
        "rid": rec.get("rid") or "",
        "removed_birthday_clause": removed,
        "cross_work_titles": list(dict.fromkeys(others)),
        "needs_review": bool(others),
    }


def temporal_check(text: str, refs: dict, keys: list[str], today: date, cfg: dict) -> dict:
    """时效分类：长期价值保留、过期预告改过去时、无价值提示留 review。"""
    if not cfg.get("enabled", True):
        return {}
    ann = _first(_compile(cfg.get("anniversary") or []), text)
    if ann:
        return {"temporal_class": "history", "editorial_action": "keep",
                "rewrite": "", "reason": "周年回顾按历史信息保留"}
    notice = _first(_compile(cfg.get("notice") or []), text)
    if notice and ("曾" + notice) in text:
        return {"temporal_class": "stale_notice", "editorial_action": "rewrite_keep",
                "rewrite": "", "reason": "已改为过去时态，保持不推断已举行"}
    if notice:
        days = source_days(refs, keys, today)
        day = event_date(text, days)
        past = bool(day) and date(today.year, int(day[:2]), int(day[3:])) < today
        if past:
            held = _first(_compile(cfg.get("held_evidence") or []), text)
            if held:
                return {"temporal_class": "held", "editorial_action": "review",
                        "rewrite": "", "reason": "预告已过但已有举行证据，需人工确认语态"}
            if _first(_compile(cfg.get("long_value") or []), text):
                return {"temporal_class": "stale_notice", "editorial_action": "rewrite_keep",
                        "rewrite": text.replace(notice, "曾" + notice, 1),
                        "reason": "预告已过；有长期价值内容，改过去时，不写成已举行"}
            return {"temporal_class": "stale_notice", "editorial_action": "review",
                    "rewrite": "", "reason": "预告已过且长期价值不明，留人工"}
    return {"temporal_class": "current", "editorial_action": "keep",
            "rewrite": "", "reason": ""}
