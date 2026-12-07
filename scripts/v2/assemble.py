"""把 V2 四个栏目的结果装配成现有闸门认识的正式答案。

这是 V2 与旧系统的接缝：装配产物仍然走 `daily apply / confirm / publish`
或 `gplus_publish.py`，不动任何落正本的代码。这样历史格式、字节级出口、
发布可靠性全部沿用已验证的实现。

安全约束在这里一并落实：
* works 最多 24 条（Zod 的硬上限只在 astro build 才报，publish 不拦）；
* Gplus 的 people 字段顺序必须是 handle, name, category, summary, via, sources；
* 所有 sources / base_ids 只能是基础索引里真实存在的 key。
"""
from __future__ import annotations

import json
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import PROMPT_VERSION, base_index as bi, kind_of_issue, prompts

MAX_WORKS = 24
MAX_SUMMARY = 60  # generation.schema.json 的硬上限，published description 是 70
MAX_PERSON_SUMMARY = 100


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


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _clip(text: str, limit: int) -> str:
    text = str(text or "").strip()
    if len(text) <= limit:
        return text
    for sep in ("。", "！", "？", "；", "，", "、", "）", "」", "：", " "):
        pos = text.rfind(sep, 0, limit)
        if pos >= limit // 2:
            return text[: pos + 1].rstrip(" ：")
    # 找不到可断处时宁可少一个字也要带省略号——页面按固定字数裁行，
    # 硬切会留下「…デッキー役／勝」这种断在词中间的句子。
    return text[: limit - 1].rstrip() + "…"


def _work_text(work: dict) -> str:
    title = str(work.get("title") or "").strip().strip("《》")
    status = str(work.get("status") or "progress")
    summary = _clip(work.get("summary") or "", 40)
    label = {
        "announced": "公布新作",
        "released": "正式发售/配信",
        "progress": "新进展",
        "repromotion": "既有作品再宣传",
    }.get(status, "新消息")
    if not title:
        return summary or "作品动态待补充"
    return f"《{title}》{label}" + (f"：{summary}" if summary else "")


def _answer_of(issue: str, stage: str, root: Path) -> dict:
    return _read(root / "out" / issue / "v2" / "answers" / f"{stage}-merged.json")


def _handle_for(group: dict, base: dict, names: dict) -> tuple[str, str]:
    key = str(group.get("key") or "").strip()
    if key in names:
        return key, names[key]
    ids = [str(i) for i in group.get("item_ids") or []]
    by_id = {r["id"]: r for r in base["rows"]}
    for item_id in ids:
        row = by_id.get(item_id)
        if row and row.get("source_account"):
            handle = row["source_account"]
            return handle, names.get(handle, str(group.get("key") or handle))
    return key, key


def assemble_daily(
    issue: str,
    root: Path | None = None,
    *,
    target: Path | None = None,
    provenance: str | None = None,
) -> dict:
    """装配声优 / Galgame 的 answer/all.json（generation schema 形状）。"""
    root = _root(root)
    kind = kind_of_issue(issue)
    base = bi.load(issue, root, enriched=True)
    detailed = _answer_of(issue, "detailed", root)
    new_works = _answer_of(issue, "new_works", root)
    highlights = _answer_of(issue, "highlights", root)
    interactions = _answer_of(issue, "interactions", root)

    names = {}
    all_json = root / "out" / issue / "prompt" / "all.json"
    if all_json.exists():
        names = _read(all_json).get("account_names") or {}

    allowed = {row["id"] for row in base["rows"]}
    warnings: list[str] = []

    works: list[str] = []
    seen_titles: set[str] = set()
    status_rank = {"announced": 4, "released": 3, "progress": 2, "repromotion": 1}
    ranked = sorted(
        new_works.get("works") or [],
        key=lambda w: (
            -status_rank.get(str(w.get("status") or ""), 0),
            -len(w.get("item_ids") or []),
            str(w.get("title") or ""),
        ),
    )
    for work in ranked:
        title = str(work.get("title") or "").strip()
        if title and title in seen_titles:
            continue
        if title:
            seen_titles.add(title)
        works.append(_work_text(work))
    if len(works) > MAX_WORKS:
        warnings.append(f"works {len(works)} > {MAX_WORKS}, truncated")
        works = works[:MAX_WORKS]

    hl = []
    for item in highlights.get("highlights") or []:
        sources = [str(s) for s in item.get("sources") or [] if str(s) in allowed]
        if not sources:
            continue
        hl.append({"text": str(item.get("text") or ""), "sources": sources})

    ia = []
    for item in interactions.get("interactions") or []:
        sources = [str(s) for s in item.get("sources") or [] if str(s) in allowed]
        if not sources:
            continue
        parts = [str(item.get("text") or "")]
        if item.get("topic"):
            parts.insert(0, f"【{item['topic']}】")
        if item.get("why"):
            parts.append(f"（值得关注：{item['why']}）")
        text = "".join(parts).strip()
        if text:
            ia.append({"text": text, "sources": sources})

    people: list[dict] = []
    seen_handles: set[str] = set()
    by_id = {row["id"]: row for row in base["rows"]}
    for group in detailed.get("groups") or []:
        handle, display = _handle_for(group, base, names)
        if not handle or handle in seen_handles:
            continue
        seen_handles.add(handle)
        sources = []
        for item_id in group.get("item_ids") or []:
            key = str(item_id)
            if key in allowed and key not in sources:
                sources.append(key)
        summary = _clip(group.get("summary") or display, MAX_PERSON_SUMMARY)
        person: OrderedDict[str, Any] = OrderedDict(
            [("handle", handle), ("summary", summary), ("sources", sources)]
        )
        if display and display != handle:
            person["name"] = display
        people.append(dict(person))

    answer = {
        "category": "all",
        "summary": _clip(highlights.get("summary") or "", MAX_SUMMARY),
        "works": works,
        "highlights": hl,
        "interactions": ia,
        "people": people,
    }
    if provenance:
        answer["provenance"] = provenance
    _write(root / "out" / issue / "v2" / "assembled" / "answer.json", answer)
    final_target = target or (root / "out" / issue / "answer" / "all.json")
    _write(final_target, answer)
    _write(
        root / "out" / issue / "v2" / "assembled" / "warnings.json",
        {"issue": issue, "kind": kind, "warnings": warnings, "at": _now()},
    )
    return answer


def assemble_gplus(
    issue: str,
    draft_id: str,
    root: Path | None = None,
    *,
    target: Path | None = None,
    provenance: str | None = None,
) -> dict:
    """装配 Gplus 草稿。draft_id 形如 Gplus_021。"""
    root = _root(root)
    base = bi.load(issue, root, enriched=True)
    detailed = _answer_of(issue, "detailed", root)
    highlights = _answer_of(issue, "highlights", root)
    interactions = _answer_of(issue, "interactions", root)

    allowed = {row["id"] for row in base["rows"]}
    roster_path = root / "src" / "config" / "gplus-roster.json"
    roster = _read(roster_path)
    groups_meta = {
        str(g.get("handle", "")).lower(): g for g in (roster.get("groups") or roster.get("accounts") or [])
    }
    names = {str(g.get("handle", "")).lower(): g.get("name", "") for g in
             (roster.get("groups") or roster.get("accounts") or [])}

    people = []
    seen: set[tuple[str, str]] = set()
    for group in detailed.get("groups") or []:
        handle, display = _handle_for(group, base, {})
        handle = str(handle).lower()
        meta = groups_meta.get(handle) or {}
        name = str(meta.get("name") or display or "")
        category = str(meta.get("group") or "creator")
        key = (handle, name)
        if key in seen:
            continue
        seen.add(key)
        sources = [
            str(i) for i in group.get("item_ids") or [] if str(i) in allowed
        ]
        people.append(
            OrderedDict(
                [
                    ("handle", handle),
                    ("name", name),
                    ("category", category),
                    ("summary", _clip(group.get("summary") or name, MAX_PERSON_SUMMARY)),
                    ("via", []),
                    ("sources", sources),
                ]
            )
        )

    hl = []
    for item in highlights.get("highlights") or []:
        sources = [str(s) for s in item.get("sources") or [] if str(s) in allowed]
        if sources:
            hl.append({"text": str(item.get("text") or ""), "sources": sources})

    # Gplus 的「总结」是跨账号洞察，不是今日看点数组；字段语义不能互换。
    insights_answer = _answer_of(issue, "insights", root)
    insights = []
    for item in insights_answer.get("insights") or []:
        sources = [str(s) for s in item.get("sources") or [] if str(s) in allowed]
        if sources:
            insights.append({"text": str(item.get("text") or ""), "sources": sources})

    ia = []
    for item in interactions.get("interactions") or []:
        sources = [str(s) for s in item.get("sources") or [] if str(s) in allowed]
        if not sources:
            continue
        text = str(item.get("text") or "")
        if item.get("topic"):
            text = f"【{item['topic']}】{text}"
        if item.get("why"):
            text += f"（值得关注：{item['why']}）"
        ia.append({"text": text, "sources": sources})

    generate = root / "out" / f"{issue}.generate.json"
    start = None
    if generate.exists():
        start = ((_read(generate).get("issue") or {}).get("window") or {}).get("start")
    if not start:
        base_path = root / "out" / issue / "v2" / "base-index.json"
        if base_path.exists():
            start = ((_read(base_path).get("source") or {}).get("window") or {}).get("start")
    if not start:
        raise ValueError(f"{issue}: cannot determine window.start for Gplus draft")
    from datetime import date, timedelta
    next_day = (date.fromisoformat(start[:10]) + timedelta(days=1)).isoformat()

    draft = OrderedDict(
        [
            ("schema_version", 1),
            (
                "issue",
                OrderedDict(
                    [
                        ("id", draft_id),
                        # 站点约定 issue.published_at 存 JST，页面按 JST 显示；
                        # 不能用 UTC now，否则页面时间与另外两版口径不一致。
                        ("published_at", next_day + "T01:00:00+09:00"),
                        (
                            "window",
                            OrderedDict(
                                [("start", start), ("end", next_day + "T00:00:00+09:00")]
                            ),
                        ),
                        ("status", "confirmed"),
                        ("confirmed_at", _now()),
                    ]
                ),
            ),
            (
                "counts",
                OrderedDict(
                    [
                        ("items", len(base["rows"])),
                        ("accounts", len({r["source_account"] for r in base["rows"]})),
                        ("late", 0),
                        ("skipped_duplicate", 0),
                    ]
                ),
            ),
            ("description", _clip(highlights.get("summary") or "", MAX_SUMMARY)),
            ("highlights", hl),
            ("insights", insights),
            ("interactions", ia),
            ("works", []),
            (
                "accounts",
                sorted({r["source_account"] for r in base["rows"] if r["source_account"]}),
            ),
            ("people", people),
            (
                "provenance",
                OrderedDict(
                    [
                        ("generator", "gplus/1"),
                        ("prompt_version", 3),
                        ("cache_key", f"v2:{issue}"),
                        ("generated_at", _now()),
                        ("mode", provenance or "production"),
                        (
                            "versions",
                            OrderedDict(
                                [
                                    ("generator", "v2/2.0.0"),
                                    ("prompt_version", PROMPT_VERSION),
                                ]
                            ),
                        ),
                    ]
                ),
            ),
        ]
    )
    final_target = target or (root / "out" / "gplus" / "reports" / f"{draft_id}.json")
    _write(final_target, draft)
    return draft
