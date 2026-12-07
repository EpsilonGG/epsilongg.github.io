"""程序化新作候选提取。

基础工作可以分片，编辑判断必须全局：这里只做规则识别和结构化候选，
不写最终日报、不做编辑取舍。低置信候选进入 pending，由一次全局主编确认。
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import base_index as bi, kind_of_issue, refusal
from .config import (
    NON_WORK_TITLE_PATTERNS,
    NON_WORK_TITLES,
    WORK_EVENT_PATTERNS,
    is_sensitive,
)

_DATE_RE = re.compile(
    r"((?:20\d{2}年)?\d{1,2}月\d{1,2}日|(?:20\d{2}[/-])\d{1,2}[/-]\d{1,2})"
)


def _root(root: Path | None = None) -> Path:
    return root or Path(__file__).resolve().parents[2]


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _norm(text: str) -> str:
    return re.sub(r"[\s、。！？；：,.;:!?《》『』【】]+", "", str(text or "")).lower()


def _is_non_work(title: str) -> bool:
    t = str(title or "").strip()
    if not t or t in NON_WORK_TITLES:
        return True
    return any(re.search(p, t) for p in NON_WORK_TITLE_PATTERNS)


def _classify(text: str) -> tuple[str, str]:
    """返回 (event_type, status)。规则只给建议，主编可改。"""
    s = str(text or "")
    for status, markers in WORK_EVENT_PATTERNS:
        if any(m in s for m in markers):
            return status, status
    return "unknown", "progress"


def _date(text: str) -> str:
    m = _DATE_RE.search(str(text or ""))
    return m.group(1) if m else ""


def _excerpt(text: str, limit: int = 180) -> str:
    s = " ".join(str(text or "").split())
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _confidence(title: str, status: str, date: str, has_evidence: bool) -> str:
    if not title or _is_non_work(title):
        return "low"
    score = 0
    if status != "unknown":
        score += 1
    if date:
        score += 1
    if has_evidence:
        score += 1
    if len(title) < 3:
        score -= 1
    return "high" if score >= 3 else "medium" if score >= 2 else "low"


def build(issue: str, root: Path | None = None) -> dict:
    """从基础索引生成候选，并把候选写成 new_works 的默认结构化答案。"""
    root = _root(root)
    index = bi.load(issue, root)
    quarantined = refusal.quarantine_ids(issue, root)
    by_title: dict[str, dict] = {}
    pending: list[dict] = []
    unresolved = sorted(quarantined)

    for row in index["rows"]:
        item_id = str(row["id"])
        if item_id in quarantined:
            continue
        raw_text = str((row.get("raw") or {}).get("text") or "")
        event_type, status = _classify(raw_text)
        event_date = _date(raw_text)
        titles = [str(t).strip() for t in (row.get("works") or []) if str(t).strip()]
        if not titles:
            continue
        for title in titles:
            key = _norm(title)
            record = by_title.get(key)
            if record is None:
                record = {
                    "title": title,
                    "source_ids": [],
                    "event_type": event_type,
                    "event_date": event_date,
                    "status": status,
                    "evidence": [],
                    "confidence": "low",
                    "account": str(row.get("source_account") or ""),
                }
                by_title[key] = record
            if item_id not in record["source_ids"]:
                record["source_ids"].append(item_id)
            excerpt = _excerpt(raw_text)
            if excerpt and excerpt not in record["evidence"]:
                record["evidence"].append(excerpt[:180])
            if status != "unknown" and record["event_type"] == "unknown":
                record["event_type"] = event_type
                record["status"] = status
            if event_date and not record["event_date"]:
                record["event_date"] = event_date
            record["confidence"] = _confidence(
                record["title"],
                record["status"],
                record["event_date"],
                bool(record["evidence"]),
            )

    candidates: list[dict] = []
    withheld: list[dict] = []
    for record in by_title.values():
        # 标题或证据原文命中敏感标记时不进题面：只留 id 交人工裁决。
        # 与 preflight 同一策略——不靠改写措辞绕过过滤（2026-12-07 实测：
        # 候选标题绕过隔离会让全局主编整个单元被拒）。
        if is_sensitive(record["title"]) or any(is_sensitive(e) for e in record.get("evidence") or []):
            withheld.append(
                {
                    "source_ids": list(record.get("source_ids") or []),
                    "account": record.get("account", ""),
                    "status": record.get("status", "unknown"),
                    "reason": "sensitive_title_withheld",
                    "title_withheld": True,
                }
            )
            continue
        if record["confidence"] == "low" or _is_non_work(record["title"]):
            pending.append(
                {
                    **record,
                    "reason": "non_work_or_low_confidence" if _is_non_work(record["title"])
                    else "insufficient_evidence",
                }
            )
        else:
            candidates.append(record)

    def sort_key(item: dict) -> tuple[int, str]:
        rank = {"high": 0, "medium": 1, "low": 2}.get(item.get("confidence"), 3)
        return rank, item.get("title", "")

    candidates.sort(key=sort_key)
    pending.sort(key=sort_key)
    payload = {
        "issue": issue,
        "kind": kind_of_issue(issue),
        "format": "epsilongg.v2.work-candidates/1",
        "generated_at": _now(),
        "provenance": "program",
        "counts": {
            "candidates": len(candidates),
            "pending": len(pending),
            "unresolved": len(unresolved),
            "withheld": len(withheld),
        },
        "candidates": candidates,
        "pending": pending,
        "withheld": withheld,
        "unresolved_ids": unresolved,
    }
    path = root / "out" / issue / "v2" / "work-candidates.json"
    _write(path, payload)

    # 默认结构化答案：不是主编稿，只是候选的可装配形状。editor_confirmed=false
    # 让生产闸门拒绝把未确认的程序候选直接当正式稿。
    works = []
    for cand in candidates:
        works.append(
            {
                "title": cand["title"],
                "status": cand["status"],
                "publisher": cand.get("account", ""),
                "date": cand.get("event_date", ""),
                "people": [],
                "summary": cand["evidence"][0] if cand.get("evidence") else cand["title"],
                "item_ids": list(cand["source_ids"]),
                "source_ids": list(cand["source_ids"]),
                "evidence": list(cand.get("evidence") or []),
                "confidence": cand["confidence"],
                "event_type": cand["event_type"],
                "editor_confirmed": False,
            }
        )
    answer = {
        "provenance": "program",
        "works": works,
        "unresolved_ids": unresolved,
    }
    _write(root / "out" / issue / "v2" / "answers" / "new_works" / "GLOBAL.json", answer)
    _write(root / "out" / issue / "v2" / "answers" / "new_works-merged.json", answer)
    return payload
