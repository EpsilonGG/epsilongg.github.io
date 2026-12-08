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

import account_names  # noqa: E402  (scripts/ 在 sys.path 上；见 scripts/daily_v2.py)

from . import PROMPT_VERSION, base_index as bi, kind_of_issue, prompts

MAX_WORKS = 24
MAX_SUMMARY = 60  # generation.schema.json 的硬上限，published description 是 70
MAX_ITEM_SUMMARY = 100  # 单条素材的简要内容上限；整行不再设总上限（2026-12-07 用户裁决）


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


_CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"


def _index_label(index: int) -> str:
    return _CIRCLED[index - 1] if 1 <= index <= 20 else f"({index})"


def _combine_summaries(parts: list[str], cap: int | None = None) -> str:
    """逐条保留简要内容：每条带序号，不再压成「等 N 项」。

    2026-12-07 用户裁决：详细栏要每条都写出简要内容，前后相关（转发后又自己
    补充）由题面写在对应那条里；总字数可以多几倍，但不能用「等 N 项」把
    十几条压成零信息。单条仍按 MAX_ITEM_SUMMARY 收口，整行不设总上限。
    """
    texts: list[str] = []
    for part in parts or []:
        text = str(part or "").strip().rstrip("。；; ")
        if text:
            texts.append(_clip(text, cap or MAX_ITEM_SUMMARY))
    if not texts:
        return ""
    if len(texts) == 1:
        return texts[0] + "。"
    return "；".join(
        f"{_index_label(i)} {text}" for i, text in enumerate(texts, 1)
    ) + "。"


def merged_groups(
    groups: list[dict],
    base: dict,
    names: dict | None = None,
) -> list[dict]:
    """把 detailed groups 按最终 people 行归并：一行一个 handle，每条简要全留。

    旧装配只保留每个 handle 的第一组，同账号的其它组连同 item_ids 一起被
    静默丢弃（261206-gp 的 akibablog 16 组只留 1 组）。现在逐条保留
    summary 与来源；页面「详细」的一行会变长，但不再丢信息。
    """
    names = names or {}
    # 声优 / Galgame 名单里的 handle 有大小写（KAMiSiRO_cast），判卷按大小写
    # 精确匹配；分组仍按小写归一，输出时还原名单写法。
    canonical = {str(k).lower(): str(k) for k in names}
    by_handle: OrderedDict[str, list[dict]] = OrderedDict()
    displays: dict[str, str] = {}
    raw_handles: dict[str, str] = {}
    for group in groups or []:
        handle, display = _handle_for(group, base, names)
        handle = str(handle or "").strip()
        key = handle.lower()
        if not key:
            continue
        by_handle.setdefault(key, []).append(group)
        displays.setdefault(key, display or handle)
        raw_handles.setdefault(key, handle)
    allowed = {row["id"] for row in base.get("rows") or []}
    merged: list[dict] = []
    for group_key, members in by_handle.items():
        handle = canonical.get(group_key, raw_handles.get(group_key, group_key))
        sources: list[str] = []
        for group in members:
            for item_id in group.get("item_ids") or []:
                item_key = str(item_id)
                if item_key in allowed and item_key not in sources:
                    sources.append(item_key)
        merged.append(
            {
                "handle": handle,
                "display": displays.get(group_key, handle),
                "sources": sources,
                "summary": _combine_summaries([g.get("summary") for g in members]),
                "merged_count": len(members),
            }
        )
    return merged


def _merge_warning(merged: list[dict]) -> str | None:
    multi = [m for m in merged if m.get("merged_count", 1) > 1]
    if not multi:
        return None
    detail = ", ".join(
        f"{m['handle']}({m['merged_count']})" for m in multi[:8]
    )
    more = "" if len(multi) <= 8 else f" 等 {len(multi)} 个账号"
    return f"detailed groups merged: {sum(m['merged_count'] for m in merged)} -> {len(merged)}; {detail}{more}"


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
        hl.append({
            "text": account_names.rewrite_prose(item.get("text"), kind, root),
            "sources": sources,
        })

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
        text = account_names.rewrite_prose("".join(parts).strip(), kind, root)
        if text:
            ia.append({"text": text, "sources": sources})

    merged = merged_groups(detailed.get("groups") or [], base, names)
    people: list[dict] = []
    for row in merged:
        handle, display = row["handle"], row["display"]
        display = account_names.normalize_display_name(display) or display
        summary = account_names.rewrite_prose(row["summary"] or display, kind, root)
        person: OrderedDict[str, Any] = OrderedDict(
            [("handle", handle), ("summary", summary), ("sources", row["sources"])]
        )
        if display and display != handle:
            person["name"] = display
        people.append(dict(person))
    warning = _merge_warning(merged)
    if warning:
        warnings.append(warning)

    answer = {
        "category": "all",
        "summary": _clip(
            account_names.rewrite_prose(highlights.get("summary"), kind, root),
            MAX_SUMMARY,
        ),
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

    merged = merged_groups(detailed.get("groups") or [], base, {})
    people = []
    for row in merged:
        handle = row["handle"]
        meta = groups_meta.get(handle) or {}
        name = account_names.normalize_display_name(
            meta.get("name") or row["display"]
        ) or str(meta.get("name") or row["display"] or "")
        category = str(meta.get("group") or "creator")
        people.append(
            OrderedDict(
                [
                    ("handle", handle),
                    ("name", name),
                    ("category", category),
                    ("summary", account_names.rewrite_prose(row["summary"] or name, "gplus", root)),
                    ("via", []),
                    ("sources", row["sources"]),
                ]
            )
        )
    gplus_warnings: list[str] = []
    warning = _merge_warning(merged)
    if warning:
        gplus_warnings.append(warning)

    hl = []
    for item in highlights.get("highlights") or []:
        sources = [str(s) for s in item.get("sources") or [] if str(s) in allowed]
        if sources:
            hl.append({
                "text": account_names.rewrite_prose(item.get("text"), "gplus", root),
                "sources": sources,
            })

    # Gplus 的「总结」是跨账号洞察，不是今日看点数组；字段语义不能互换。
    insights_answer = _answer_of(issue, "insights", root)
    insights = []
    for item in insights_answer.get("insights") or []:
        sources = [str(s) for s in item.get("sources") or [] if str(s) in allowed]
        if sources:
            insights.append({
                "text": account_names.rewrite_prose(item.get("text"), "gplus", root),
                "sources": sources,
            })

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
        ia.append({
            "text": account_names.rewrite_prose(text, "gplus", root),
            "sources": sources,
        })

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
            ("description", _clip(
                account_names.rewrite_prose(highlights.get("summary"), "gplus", root),
                MAX_SUMMARY,
            )),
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
    _write(
        root / "out" / issue / "v2" / "assembled" / "warnings.json",
        {"issue": issue, "kind": "gplus", "warnings": gplus_warnings, "at": _now()},
    )
    return draft
