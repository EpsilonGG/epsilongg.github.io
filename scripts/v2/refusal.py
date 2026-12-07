"""拒答分类、素材隔离与单单元重试。

2026-12-06 实测：声优 9 片里 4 片被提供方内容过滤（同人音声素材），
重试耗掉约 25 分钟。根因不是题面太大——分片已经很小——而是素材本身触发过滤。

V2 的处理原则：
1. 区分原因：内容过滤 / 上下文超限 / 格式错误 / 判卷拒绝 / 超时 / 未知。
2. 只重试失败的那一个单元，不整批重跑，不动已经通过的单元。
3. 触发内容过滤的素材标记为 isolated，交给人工裁决；**不改写措辞去绕过安全机制**。
4. 每次调用都记账：耗时、输入/输出规模、失败原因、重试次数。
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import REFUSAL_KINDS  # noqa: F401  (导出给调用方)

_PATTERNS = [
    (
        # 2026-12-07 子代理的实际返回：没有任何原因，只有一句模板拒答。
        # 单独归类，避免把它误记成有明确证据的 content_filter。
        "agent_refusal",
        re.compile(
            r"sorry[,，]?\s*i (?:can.?t|cannot|am unable to) (?:respond|answer|help)|"
            r"抱歉[，,]?\s*我无法(?:回答|协助)|很抱歉[，,]?\s*我不能",
            re.I,
        ),
    ),
    (
        "content_filter",
        re.compile(
            r"content.?filter|outside (?:the scope|of my)|can.?t (?:respond|help)|"
            r"无法(?:回答|协助)|不能(?:回答|协助)|不(?:便|能)提供|安全策略|内容(?:审核|过滤)",
            re.I,
        ),
    ),
    (
        "context_overflow",
        re.compile(r"context length|too (?:long|large)|token limit|maximum context|超出.{0,6}(?:长度|上下文)", re.I),
    ),
    (
        "format_error",
        re.compile(r"json decode|expecting (?:value|property)|not valid json|invalid json|格式.{0,6}(?:错误|不对)", re.I),
    ),
    (
        "validation_reject",
        re.compile(r"validationerror|validate.?answer|source key|sources.{0,20}invalid", re.I),
    ),
    ("timeout", re.compile(r"timeout|timed out|超时", re.I)),
]


def classify(message: str) -> str:
    """从错误信息/拒答文本判断原因。判断不了就 unknown，绝不猜成安全原因。"""
    text = str(message or "")
    for kind, pattern in _PATTERNS:
        if pattern.search(text):
            return kind
    return "unknown"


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


def calls_path(issue: str, root: Path | None = None) -> Path:
    return _root(root) / "out" / issue / "v2" / "calls.jsonl"


def events_path(issue: str, root: Path | None = None) -> Path:
    return _root(root) / "out" / issue / "v2" / "refusal-events.jsonl"


def quarantine_path(issue: str, root: Path | None = None) -> Path:
    return _root(root) / "out" / issue / "v2" / "quarantine.json"


def preflight(issue: str, root: Path | None = None) -> dict:
    """出题前的隔离清单：含敏感标记的素材不把原文送进模型题面。

    这是**数据最小化**，不是改写措辞绕过安全机制：原文仍完整留在 base-index
    （可追溯），只是不再进入模型输入；这些行必须声明为 unresolved，交人工裁决。
    """
    root = _root(root)
    index = json.loads((root / "out" / issue / "v2" / "base-index.json").read_text(encoding="utf-8"))
    entries = []
    for row in index["rows"]:
        if "sensitive" not in (row.get("flags") or []):
            continue
        entries.append(
            {
                "id": row["id"],
                "account": row.get("source_account", ""),
                "url": row.get("source_url", ""),
                "detailed_unit": row.get("detailed_unit"),
                "new_work_unit": row.get("new_work_unit"),
                "reason": "sensitive_raw_withheld",
            }
        )
    payload = {
        "issue": issue,
        "policy": "原文不进入模型题面；行 id 进 unresolved_ids，人工裁决；不改写内容规避过滤",
        "count": len(entries),
        "entries": entries,
    }
    _write(quarantine_path(issue, root), payload)
    return payload


def reviewed_reuse_path(issue: str, root: Path | None = None) -> Path:
    return _root(root) / "out" / issue / "v2" / "reviewed-reuse.json"


def reviewed_reuse_ids(issue: str, root: Path | None = None) -> set[str]:
    """已被人工审核过的归纳可复用，不必把隔离原文再送进模型。"""
    path = reviewed_reuse_path(issue, root)
    if not path.exists():
        return set()
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {str(e["id"]) for e in payload.get("entries") or [] if e.get("id")}


def quarantine_ids(issue: str, root: Path | None = None) -> set[str]:
    path = quarantine_path(issue, root)
    if not path.exists():
        return set()
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {str(e["id"]) for e in payload.get("entries") or []}


def quarantine_for_unit(issue: str, stage: str, unit: str, root: Path | None = None) -> set[str]:
    path = quarantine_path(issue, root)
    if not path.exists():
        return set()
    field = "detailed_unit" if stage == "detailed" else "new_work_unit"
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {
        str(e["id"])
        for e in payload.get("entries") or []
        if e.get(field) == unit
    }


def record_call(
    issue: str,
    stage: str,
    unit: str,
    *,
    attempt: int = 1,
    input_bytes: int = 0,
    output_bytes: int = 0,
    duration_s: float = 0.0,
    status: str = "ok",
    failure_kind: str | None = None,
    reason: str = "",
    agent_id: str = "",
    suspected_cause: str = "",
    at: str | None = None,
    root: Path | None = None,
) -> dict:
    """追加一条调用记录。JSONL append，不受并行单元互相覆盖影响。"""
    path = calls_path(issue, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "at": at or _now(),
        "issue": issue,
        "kind": "voice" if "-" not in issue and not issue.startswith("Gplus_") else "other",
        "stage": stage,
        "unit": unit,
        "attempt": attempt,
        "input_bytes": input_bytes,
        "output_bytes": output_bytes,
        "duration_s": round(duration_s, 2),
        "status": status,
        "failure_kind": failure_kind,
        "agent_id": agent_id,
        "suspected_cause": suspected_cause,
        "reason": reason[:300],
    }
    with path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def record_refusal(
    issue: str,
    stage: str,
    unit: str,
    reason: str,
    *,
    agent_id: str = "",
    attempt: int = 1,
    input_bytes: int = 0,
    output_bytes: int = 0,
    duration_s: float = 0.0,
    isolate_ids: list[str] | None = None,
    suspected_cause: str | None = None,
    at: str | None = None,
    root: Path | None = None,
) -> dict:
    """记录一次真实拒答：分类 + 原始返回 + 疑似根因 + 可选的素材隔离。

    泛化拒答（agent_refusal）本身不含原因，必须结合该单元的隔离清单推断；
    推断结果写进 `suspected_cause`，不伪装成已证实的 content_filter。
    """
    kind = classify(reason)
    quarantined = quarantine_for_unit(issue, stage, unit, root)
    suspected = suspected_cause or ("content_filter" if quarantined else "unknown")
    entry = record_call(
        issue,
        stage,
        unit,
        attempt=attempt,
        input_bytes=input_bytes,
        output_bytes=output_bytes,
        duration_s=duration_s,
        status="refused",
        failure_kind=kind,
        reason=reason,
        agent_id=agent_id,
        suspected_cause=suspected,
        at=at,
        root=root,
    )
    event = {
        **entry,
        "quarantined_rows": sorted(quarantined),
        "policy": "不改写内容绕过过滤；隔离行交人工裁决，只重试本单元",
    }
    path = events_path(issue, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(event, ensure_ascii=False) + "\n")
    if isolate_ids:
        isolate(issue, stage, unit, isolate_ids, reason, root=root)
    return event


def call_report(issue: str, root: Path | None = None) -> dict:
    path = calls_path(issue, root)
    if not path.exists():
        return {"calls": 0}
    entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    by_stage: dict[str, dict] = {}
    for entry in entries:
        slot = by_stage.setdefault(
            entry["stage"],
            {"calls": 0, "failures": 0, "retry_calls": 0, "input_bytes": 0, "duration_s": 0.0},
        )
        slot["calls"] += 1
        slot["input_bytes"] += entry.get("input_bytes") or 0
        slot["duration_s"] += entry.get("duration_s") or 0.0
        if entry.get("status") != "ok":
            slot["failures"] += 1
            slot.setdefault("failure_kinds", {})
            kind = entry.get("failure_kind") or "unknown"
            slot["failure_kinds"][kind] = slot["failure_kinds"].get(kind, 0) + 1
        if (entry.get("attempt") or 1) > 1:
            slot["retry_calls"] += 1
    report = {
        "calls": len(entries),
        "stages": by_stage,
        "total_input_bytes": sum(e.get("input_bytes") or 0 for e in entries),
        "total_duration_s": round(sum(e.get("duration_s") or 0 for e in entries), 2),
        "retry_calls": sum(1 for e in entries if (e.get("attempt") or 1) > 1),
    }
    event_path = events_path(issue, root)
    if event_path.exists():
        events = [
            json.loads(line)
            for line in event_path.read_text(encoding="utf-8").splitlines()
            if line
        ]
        report["refusal_events"] = len(events)
        causes: dict[str, int] = {}
        for event in events:
            cause = event.get("suspected_cause") or "unknown"
            causes[cause] = causes.get(cause, 0) + 1
        report["suspected_causes"] = causes
    return report


def isolate(
    issue: str,
    stage: str,
    unit: str,
    item_ids: list[str],
    reason: str,
    root: Path | None = None,
) -> dict:
    """把触发过滤的素材标记为 isolated，返回可以重试的剩余单元。

    注意：这里删除的是**本次调用的输入行**，不是原始素材。原素材仍在 base-index
    的 raw 里，且被显式标记，等待人工裁决。绝不通过改写成人内容措辞来规避过滤。
    """
    root = _root(root)
    index_path = root / "out" / issue / "v2" / "base-index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    field = "detailed_unit" if stage == "detailed" else "new_work_unit"
    ids = {str(i) for i in item_ids}
    isolated = []
    for row in index["rows"]:
        if row.get(field) == unit and row["id"] in ids:
            if "isolated" not in row["flags"]:
                row["flags"].append("isolated")
            row["isolated_reason"] = classify(reason)
            isolated.append(row["id"])
    _write(index_path, index)

    plan_path = root / "out" / issue / "v2" / "prompts" / f"{stage}-plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    descriptor = next((u for u in plan["units"] if u["unit"] == unit), None)
    if descriptor is None:
        raise KeyError(f"{issue}/{stage}/{unit} not in plan")
    retry_rows = [
        r
        for r in json.loads((root / descriptor["payload"]).read_text(encoding="utf-8"))["rows"]
        if r["id"] not in ids
    ]
    retry_dir = root / "out" / issue / "v2" / "retries"
    prior = len(list(retry_dir.glob(f"{stage}-{unit}-r*.json"))) if retry_dir.exists() else 0
    retry_id = f"{unit}-r{prior + 1}"
    retry = {
        "issue": issue,
        "stage": stage,
        "original_unit": unit,
        "retry_unit": retry_id,
        "failure_kind": classify(reason),
        "reason": reason[:300],
        "isolated_ids": sorted(isolated),
        "remaining_rows": retry_rows,
        "policy": "只重试本单元；isolated 素材交人工裁决，不改写内容绕过过滤",
    }
    _write(retry_dir / f"{stage}-{unit}-r{prior + 1}.json", retry)
    return retry


def retry_units(issue: str, root: Path | None = None) -> list[dict]:
    d = _root(root) / "out" / issue / "v2" / "retries"
    if not d.exists():
        return []
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(d.glob("*.json"))]
