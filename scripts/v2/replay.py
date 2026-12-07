"""离线回放：用历史数据验证 V2 的确定性链路并做新旧对比。

注意边界：这里**不调用模型**。基础层与精选层的答案由历史正本 + 原始素材
机械合成，用来验证「索引 -> 闸门 -> 装配 -> 正式答案」这条链路是否守恒、
覆盖是否丢失、重复率是否可度量。它证明的是流程正确性，不是模型写作质量。
"""
from __future__ import annotations

import json
import time
from collections import Counter
from pathlib import Path
from typing import Any

from . import assemble, base_index as bi, kind_of_issue, prompts, refusal, stages


def _root(root: Path | None = None) -> Path:
    return root or Path(__file__).resolve().parents[2]


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _answer_dir(issue: str, root: Path) -> Path:
    return root / "out" / issue / "v2" / "answers"


def _published_highlights(report: dict) -> list[dict]:
    """旧期号可能把看点放在 categories[].highlights（map 形态），不能只读顶层。"""
    items = report.get("highlights") or []
    if not items:
        for category in report.get("categories") or []:
            items = items + (category.get("highlights") or [])
    return items


def synthesize_base_answers(issue: str, root: Path) -> None:
    """从基础索引 + 已发布正本合成基础层答案（回放专用）。"""
    base = bi.load(issue, root)
    published_path = root / "data" / "daily" / issue / "report.json"
    published = _read(published_path) if published_path.exists() else {}
    people = {str(p.get("handle", "")).lower(): p for p in published.get("people") or []}

    by_account: dict[str, list[dict]] = {}
    for row in base["rows"]:
        account = row.get("source_account") or "__unknown__"
        by_account.setdefault(account, []).append(row)

    groups = []
    for account, rows in sorted(by_account.items()):
        info = people.get(account.lower()) or {}
        summary = str(info.get("summary") or "")
        if not summary:
            # 正本没写这个账号时，机械生成中文占位，保证覆盖不丢且不把日文原文
            # 直接搬进 summary（会触发 daily validate 的语言闸门）。
            summary = f"{account} 当日有 {len(rows)} 条动态（回放合成）"
        ids = [r["id"] for r in rows]
        groups.append(
            {
                "unit": rows[0].get("detailed_unit", "d-01"),
                "type": "account",
                "key": account,
                "summary": summary[:60],
                "facts": [f"{account} 当日 {len(rows)} 条动态"],
                "item_ids": ids,
                "has_news_value": True,
            }
        )

    works = []
    for i, text in enumerate(published.get("works") or []):
        name = str(text).strip("《》")
        works.append(
            {
                "title": name,
                "status": "progress",
                "publisher": "",
                "date": "",
                "people": [],
                "summary": str(text),
                "item_ids": [],
            }
        )
    if not works:
        works = [
            {
                "title": r["works"][0],
                "status": "announced",
                "publisher": r["source_account"],
                "date": "",
                "people": [],
                "summary": r["works"][0],
                "item_ids": [r["id"]],
            }
            for r in base["rows"]
            if r.get("works")
        ][:24]

    # 回放只复用历史正本里已经人工审核过的归纳；隔离行的原文不参与合成，
    # 通过 reviewed-reuse 声明来源，避免把成人向原文重新塞回任何题面。
    quarantined = refusal.quarantine_ids(issue, root)
    _write(
        refusal.reviewed_reuse_path(issue, root),
        {
            "issue": issue,
            "policy": "仅复用已发布正本中人工审核过的归纳；不重发隔离原文",
            "entries": [
                {
                    "id": item_id,
                    "source": f"data/daily/{issue}/report.json",
                    "reviewed": True,
                }
                for item_id in sorted(quarantined)
            ],
        },
    )

    out = _answer_dir(issue, root)
    historical = {"provenance": "historical_reuse"}
    _write(out / "detailed" / "GLOBAL.json", {"groups": groups, **historical})
    _write(out / "new_works" / "GLOBAL.json", {"works": works, **historical})
    _write(out / "detailed-merged.json", {"groups": groups, **historical})
    _write(out / "new_works-merged.json", {"works": works, **historical})


def synthesize_editorial_answers(issue: str, root: Path) -> None:
    """从已发布正本合成精选层答案。"""
    published_path = root / "data" / "daily" / issue / "report.json"
    published = _read(published_path) if published_path.exists() else {}
    base = bi.load(issue, root, enriched=True)
    accounts = {row["id"]: row.get("source_account", "") for row in base["rows"]}
    hl = [
        {"text": h.get("text", ""), "sources": h.get("sources") or [], "base_ids": h.get("sources") or []}
        for h in _published_highlights(published)
    ]
    ia = []
    for i in published.get("interactions") or []:
        sources = i.get("sources") or []
        participants = sorted({accounts[s] for s in sources if accounts.get(s)})
        ia.append(
            {
                "topic": "",
                "participants": participants,
                "text": i.get("text", ""),
                "why": "",
                "sources": sources,
                "base_ids": sources,
            }
        )
    decision = "回放：沿用历史正本已完成的编辑选择，不是当天主编稿"
    historical = {"provenance": "historical_reuse"}
    insight_items = [
        {"text": i.get("text", ""), "sources": i.get("sources") or [], "base_ids": i.get("sources") or []}
        for i in published.get("insights") or []
    ]
    out = _answer_dir(issue, root)
    hl_payload = {"summary": published.get("description", ""), "headline": "",
                  "decision": decision, "highlights": hl, **historical}
    ia_payload = {"interactions": ia, **historical}
    ins_payload = {"insights": insight_items, **historical}
    _write(out / "highlights" / "GLOBAL.json", hl_payload)
    _write(out / "interactions" / "GLOBAL.json", ia_payload)
    _write(out / "insights" / "GLOBAL.json", ins_payload)
    _write(out / "highlights-merged.json", hl_payload)
    _write(out / "interactions-merged.json", ia_payload)
    _write(out / "insights-merged.json", ins_payload)


def _claims(report: dict) -> set[str]:
    keys = set()
    for item in _published_highlights(report):
        keys.update(item.get("sources") or [])
    for field in ("interactions", "insights"):
        for item in report.get(field) or []:
            keys.update(item.get("sources") or [])
    for person in report.get("people") or []:
        keys.update(person.get("sources") or [])
    return keys


def _duplicate_rate(highlights: list[dict], people: list[dict]) -> float:
    """与统一闸门完全同口径，保证新旧对比不是两套算法。"""
    summaries = [str(p.get("summary") or "") for p in people]
    return stages.duplicate_rate(highlights, summaries)


def replay(issue: str, root: Path | None = None) -> dict:
    root = _root(root)
    started = time.time()
    timings: dict[str, float] = {}
    stages.reset(issue, root)

    t = time.time()
    base = bi.build(issue, root=root)
    timings["base_index_s"] = round(time.time() - t, 3)
    timings["base_rows"] = base["counts"]["rows"]
    timings["detailed_units"] = base["counts"]["detailed_units"]
    timings["new_work_units"] = base["counts"]["new_work_units"]

    t = time.time()
    plan1 = stages.plan(issue, root)
    timings["plan_base_s"] = round(time.time() - t, 3)
    editorial_blocked_before = plan1["editorial_blocked"]

    synthesize_base_answers(issue, root)
    t = time.time()
    base_gate = stages.base_gate(issue, root)
    timings["base_gate_s"] = round(time.time() - t, 3)

    t = time.time()
    plan2 = stages.plan(issue, root)
    timings["plan_editorial_s"] = round(time.time() - t, 3)

    synthesize_editorial_answers(issue, root)
    t = time.time()
    editorial_gate = stages.editorial_gate(issue, root)
    timings["editorial_gate_s"] = round(time.time() - t, 3)

    t = time.time()
    historical_target = root / "out" / issue / "v2" / "assembled" / "historical-answer.json"
    if kind_of_issue(issue) == "gplus":
        answer = assemble.assemble_gplus(
            issue, "Gplus_900", root, target=historical_target,
            provenance="historical_reuse",
        )
    else:
        answer = assemble.assemble_daily(
            issue, root, target=historical_target, provenance="historical_reuse",
        )
    timings["assemble_s"] = round(time.time() - t, 3)
    final_check = stages.check(issue, root)

    published_path = root / "data" / "daily" / issue / "report.json"
    published = _read(published_path) if published_path.exists() else {}
    old_claims = _claims(published)
    new_claims = set()
    for key in ("highlights", "insights", "interactions"):
        for item in answer.get(key) or []:
            new_claims.update(item.get("sources") or [])
    for person in answer.get("people") or []:
        new_claims.update(person.get("sources") or [])

    old_hl = _published_highlights(published) or published.get("insights") or []
    new_hl = answer.get("highlights") or answer.get("insights") or []

    result = {
        "issue": issue,
        "kind": kind_of_issue(issue),
        "mode": "historical_reuse",
        "production_ready": False,
        "model_calls": 0,
        "total_deterministic_s": round(time.time() - started, 3),
        "timings": timings,
        "dependency_enforced": editorial_blocked_before and not plan2["editorial_blocked"],
        "base_gate": {"ok": base_gate["ok"], "problems": base_gate["problems"][:5]},
        "editorial_gate": editorial_gate,
        "final_check": final_check["ok"],
        "quality": {
            "published_claim_keys": len(old_claims),
            "assembled_claim_keys": len(new_claims),
            "claim_coverage": round(len(new_claims & old_claims) / max(1, len(old_claims)), 3),
            "old_highlights": len(old_hl),
            "new_highlights": len(new_hl),
            "old_interactions": len(published.get("interactions") or []),
            "new_interactions": len(answer.get("interactions") or []),
            "old_people": len(published.get("people") or []),
            "new_people": len(answer.get("people") or []),
            "old_works": len(published.get("works") or []),
            "new_works": len(answer.get("works") or []),
            "old_duplicate_rate": _duplicate_rate(old_hl, published.get("people") or []),
            "new_duplicate_rate": _duplicate_rate(new_hl, answer.get("people") or []),
            "all_sources_traceable": bool(
                not [k for k in new_claims if k not in {r["id"] for r in base["rows"]}]
            ),
        },
    }
    out = root / "out" / issue / "v2" / "replay.json"
    _write(out, result)
    return result
