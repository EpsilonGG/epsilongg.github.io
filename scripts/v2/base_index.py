"""统一基础素材索引：V2 的单一证据面。

旧流程有三份彼此不等价的「原始材料」视图：generate.json（确定性构建结果）、
prompt/all.md（给人看的题面，缺 5 个字段）、prompt/all.json（出题载荷）。
Phase 1 审计已经证明 all.md 不能当无损基线。V2 只认一个证据面：
out/<期号>/prompt/all.json（缺它时回退 generate.json），逐条保留 raw，
并为每个条目预先分配账号单元与作品单元，让后续阶段不必重复解析原始素材。

索引是**只读增量**：build 生成骨架，enrich 填入基础层归纳结果，两者都不改 raw。
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import account_names  # noqa: E402  (scripts/ 在 sys.path 上；见 scripts/daily_v2.py)

from . import FORMAT_BASE, SCHEMA_VERSION, kind_of_issue
from .config import DEFAULT_BUDGET, TITLE_RE, is_sensitive

TITLE_PATTERN = re.compile(TITLE_RE)


def _root(root: Path | None = None) -> Path:
    return root or Path(__file__).resolve().parents[2]


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _titles(text: str) -> list[str]:
    out: list[str] = []
    for m in TITLE_PATTERN.finditer(text or ""):
        t = m.group(1).strip()
        if t and t not in out:
            out.append(t)
    return out


def _sensitive(text: str) -> bool:
    return is_sensitive(text)


def _source_items(root: Path, issue: str) -> tuple[list[dict], dict]:
    """返回 (items, meta)。优先 all.json（字段最全）。"""
    all_json = root / "out" / issue / "prompt" / "all.json"
    generate = root / "out" / f"{issue}.generate.json"
    if all_json.exists():
        payload = _read_json(all_json)
        items = list(payload.get("items") or [])
        meta = {
            "source": f"out/{issue}/prompt/all.json",
            "issue": payload.get("issue", issue),
            "handles": list(payload.get("handles") or []),
            "account_names": payload.get("account_names") or {},
            "previous_issues": payload.get("previous_issues") or [],
            "prompt_version": payload.get("prompt_version"),
            "input_hash": payload.get("input_hash"),
        }
        return items, meta
    if generate.exists():
        payload = _read_json(generate)
        items: list[dict] = []
        for cat in payload.get("categories") or []:
            for item in cat.get("items") or []:
                items.append(item)
        meta = {
            "source": f"out/{issue}.generate.json",
            "issue": (payload.get("issue") or {}).get("id", issue),
            "handles": [],
            "account_names": {},
            "previous_issues": [],
            "prompt_version": None,
            "input_hash": None,
            "window": (payload.get("issue") or {}).get("window"),
        }
        return items, meta

    # Gplus 没有 daily 的 all.json/generate.json：证据面是已提交的当日 JSONL。
    if str(issue).endswith("-gp"):
        stem = str(issue)[:-3]
        day = f"20{stem[:2]}-{stem[2:4]}-{stem[4:6]}"
        path = root / "data" / "xreader" / "gplus" / f"{day}.jsonl"
        if path.exists():
            items = []
            names: dict[str, str] = {}
            handles: set[str] = set()
            for line in path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                raw = json.loads(line)
                md = raw.get("metadata") or {}
                account = str(md.get("account") or raw.get("publisher") or "")
                handles.add(account)
                # 2026-12-08：旧代码把 metadata.author_name（图片 alt 里的**原作者**
                # 名字）挂到 account（时间线账号）上，题面显示名表整张是错的，例如
                # kisaragiyu -> あまみね🐈3日目西1ふ12b。显示名只能从名单 / 缓存查，
                # 绝不能拿 author_name 顶替；原作者另按 publisher 单独查。
                label = account_names.display_for(account, "gplus", root)
                if label:
                    names[account] = label
                for original in (
                    str(raw.get("publisher") or ""),
                    str(md.get("quoted_author") or ""),
                ):
                    if not original:
                        continue
                    original_label = account_names.display_for(original, "gplus", root)
                    if original_label:
                        names[original] = original_label
                items.append(
                    {
                        "key": str(raw.get("identity_key") or raw.get("item_id") or ""),
                        "account": account,
                        "category": "gplus",
                        "published_at": str(raw.get("published_at") or ""),
                        "kind": "repost" if md.get("is_retweet") else (
                            "reply" if md.get("is_reply") else "post"
                        ),
                        "text": str(raw.get("content") or ""),
                        "url": str(raw.get("canonical_url") or ""),
                        "amplifiers": [a for a in (account, str(raw.get("publisher") or "")) if a],
                        "low_value": False,
                        "low_value_reason": "",
                        "repost_of": md.get("retweeted_by") if md.get("is_retweet") else None,
                        "quoted_author": md.get("quoted_author"),
                        "quoted_text": md.get("quoted_text"),
                        # Gplus 没有 generate.json 的 interaction edges：
                        # 回复/转发/引用本身就是互动候选。
                        "interaction_seed": bool(
                            md.get("is_reply")
                            or md.get("is_retweet")
                            or md.get("quoted_tweet_id")
                        ),
                    }
                )
            meta = {
                "source": f"data/xreader/gplus/{day}.jsonl",
                "issue": issue,
                "handles": sorted(handles),
                "account_names": names,
                "previous_issues": [],
                "prompt_version": None,
                "input_hash": None,
                "window": {"start": f"{day}T00:00:00+09:00"},
            }
            return items, meta
    raise FileNotFoundError(f"no evidence source for {issue}: {all_json} / {generate}")


def _interaction_edges(root: Path, issue: str) -> list[dict]:
    generate = root / "out" / f"{issue}.generate.json"
    if not generate.exists():
        return []
    return list((_read_json(generate).get("interactions") or []))


def _pack_units(
    rows: list[dict], key_field: str, prefix: str, budget: Any = DEFAULT_BUDGET
) -> dict[str, str]:
    """按内容单元分组并贪心打包，返回 {row_id: unit_id}。

    不再按「第 N 片」硬切：组按账号/作品归并，片数由字节与组数预算决定。
    一组超过预算时单独成片（不拆散同一作品/账号的相关消息）。
    """
    groups: dict[str, list[dict]] = {}
    for row in rows:
        keys = row.get(key_field) or ["__unknown__"]
        group_key = keys[0] if isinstance(keys, list) else str(keys)
        groups.setdefault(group_key, []).append(row)

    assignment: dict[str, str] = {}
    unit_rows: list[dict] = []
    unit_size = 0
    group_count = 0
    index = 0

    def assign(rows: list[dict], unit_id: str) -> None:
        for row in rows:
            assignment[row["id"]] = unit_id

    def flush() -> None:
        nonlocal index, unit_rows, unit_size, group_count
        if not unit_rows:
            return
        index += 1
        assign(unit_rows, f"{prefix}-{index:02d}")
        unit_rows = []
        unit_size = 0
        group_count = 0

    for group_key in sorted(groups):
        members = groups[group_key]
        size = len(json.dumps(members, ensure_ascii=False).encode("utf-8"))
        if size > budget.max_bytes or len(members) > budget.max_rows:
            # 同一作品/账号的信息量超过一次调用预算时，必须拆开。否则 146KB 的
            # 单片题面又会把「上下文过大」伪装成拒答重跑。拆出的分片仍带同一
            # group_key 语义，装配阶段按作品名/账号合并，不会丢失归并关系。
            flush()
            part: list[dict] = []
            part_size = 0
            part_index = 0
            for row in members:
                row_size = len(json.dumps([row], ensure_ascii=False).encode("utf-8"))
                if part and (
                    part_size + row_size > budget.max_bytes
                    or len(part) >= budget.max_rows
                ):
                    index += 1
                    suffix = chr(ord("a") + part_index) if part_index else ""
                    assign(part, f"{prefix}-{index:02d}{suffix}")
                    part, part_size = [], 0
                    part_index += 1
                part.append(row)
                part_size += row_size
            if part:
                index += 1
                suffix = chr(ord("a") + part_index) if part_index else ""
                assign(part, f"{prefix}-{index:02d}{suffix}")
            continue
        if unit_rows and (
            unit_size + size > budget.max_bytes
            or len(unit_rows) + len(members) > budget.max_rows
            or group_count >= budget.max_groups
        ):
            flush()
        unit_rows.extend(members)
        unit_size += size
        group_count += 1
    flush()
    return assignment


def build(issue: str, kind: str | None = None, root: Path | None = None) -> dict:
    """构建基础索引。不改任何已有文件，只写 out/<期号>/v2/base-index.json。"""
    root = _root(root)
    kind = kind or kind_of_issue(issue)
    items, meta = _source_items(root, issue)
    edges = _interaction_edges(root, issue)

    rows: list[dict] = []
    seen: set[str] = set()
    for item in items:
        key = str(item.get("key") or "")
        if not key or key in seen:
            continue
        seen.add(key)
        text = str(item.get("text") or "")
        account = str(item.get("account") or "")
        amplifiers = [str(a) for a in (item.get("amplifiers") or [])]
        people = [account] + [a for a in amplifiers if a and a != account]
        works = _titles(text)
        # 题名本身也可能是露骨内容：只查正文会漏掉 『実演オナニー』这类
        # 被书名号包住、正文只是一句「ランキング情報」的行。
        sensitive = _sensitive(text) or any(_sensitive(title) for title in works)
        raw = dict(item)
        rows.append(
            {
                "id": key,
                "source_account": account,
                "source_url": str(item.get("url") or ""),
                "category": str(item.get("category") or ""),
                "item_kind": str(item.get("kind") or ""),
                "published_at": str(item.get("published_at") or ""),
                "people": people,
                "works": works,
                # 基础层填写的五个字段：骨架阶段留空/未知。
                "core_facts": [],
                "summary": "",
                "is_new_work": None,
                "has_news_value": None,
                "has_interaction_value": None,
                "interaction_seed": bool(raw.get("interaction_seed")),
                "flags": (["sensitive"] if sensitive else [])
                + (["low_value"] if item.get("low_value") else []),
                "raw": raw,
            }
        )

    detail_units = _pack_units(rows, "people", "d")
    work_units = _pack_units(rows, "works", "w")
    for row in rows:
        row["detailed_unit"] = detail_units.get(row["id"], "d-01")
        row["new_work_unit"] = work_units.get(row["id"], "w-01")

    edge_ids = {str(e.get("item") or "") for e in edges}
    index = {
        "schema_version": SCHEMA_VERSION,
        "format": FORMAT_BASE,
        "issue": issue,
        "kind": kind,
        "generated_at": _now(),
        "source": meta,
        "counts": {
            "rows": len(rows),
            "accounts": len({r["source_account"] for r in rows if r["source_account"]}),
            "detailed_units": len(set(detail_units.values())),
            "new_work_units": len(set(work_units.values())),
            "sensitive_rows": sum(1 for r in rows if "sensitive" in r["flags"]),
        },
        "interaction_edges": edges,
        "interaction_row_ids": sorted(edge_ids),
        "rows": rows,
    }
    path = root / "out" / issue / "v2" / "base-index.json"
    _write_json(path, index)
    return index


def load(issue: str, root: Path | None = None, enriched: bool = False) -> dict:
    root = _root(root)
    name = "enriched-index.json" if enriched else "base-index.json"
    path = root / "out" / issue / "v2" / name
    return _read_json(path)


def enrich(
    issue: str,
    detailed_answer: dict | None = None,
    new_works_answer: dict | None = None,
    root: Path | None = None,
) -> dict:
    """把基础层的归纳结果回填进索引，作为编辑精选层的唯一输入。

    detailed_answer: {"groups":[{"unit","type","key","summary","facts",
                                 "item_ids","has_news_value"}]}
    new_works_answer: {"works":[{"title","status","publisher","date","people",
                                 "item_ids","summary"}]}
    """
    root = _root(root)
    index = load(issue, root)
    by_id = {row["id"]: row for row in index["rows"]}
    detailed_answer = detailed_answer or {}
    new_works_answer = new_works_answer or {}

    for group in detailed_answer.get("groups") or []:
        summary = str(group.get("summary") or "")
        facts = [str(f) for f in (group.get("facts") or []) if str(f).strip()]
        for item_id in group.get("item_ids") or []:
            row = by_id.get(str(item_id))
            if row is None:
                continue
            row["summary"] = summary or row["summary"]
            for fact in facts:
                if fact not in row["core_facts"]:
                    row["core_facts"].append(fact)
            if "has_news_value" in group:
                row["has_news_value"] = bool(group["has_news_value"])
            else:
                row["has_news_value"] = True

    # 没有挂到任何新作条目的素材，判定为「不涉及新作」而不是「未判定」。
    # 未判定会让基础完整性检查无法通过，也让精选层无法可靠筛选。
    for row in index["rows"]:
        if row.get("is_new_work") is None:
            row["is_new_work"] = False

    for work in new_works_answer.get("works") or []:
        title = str(work.get("title") or "").strip()
        status = str(work.get("status") or "progress")
        summary = str(work.get("summary") or "")
        for item_id in work.get("item_ids") or []:
            row = by_id.get(str(item_id))
            if row is None:
                continue
            row["is_new_work"] = status != "repromotion"
            row["has_news_value"] = True
            if title and title not in row["works"]:
                row["works"].append(title)
            if summary and summary not in row["core_facts"]:
                row["core_facts"].append(summary)
            row["new_work_status"] = status

    edge_ids = set(index.get("interaction_row_ids") or [])
    for row in index["rows"]:
        if row["has_interaction_value"] is None:
            row["has_interaction_value"] = row["id"] in edge_ids or bool(
                row.get("interaction_seed")
            )

    index["enriched_at"] = _now()
    index["enrichment"] = {
        "detailed_groups": len(detailed_answer.get("groups") or []),
        "new_works": len(new_works_answer.get("works") or []),
        "rows_with_summary": sum(1 for r in index["rows"] if r["summary"]),
        "rows_with_new_work": sum(1 for r in index["rows"] if r["is_new_work"]),
        "rows_with_interaction": sum(1 for r in index["rows"] if r["has_interaction_value"]),
    }
    path = root / "out" / issue / "v2" / "enriched-index.json"
    _write_json(path, index)
    return index


def verify(
    issue: str,
    root: Path | None = None,
    enriched: bool = False,
    allow_missing: set[str] | None = None,
) -> list[str]:
    """完整性检查。返回问题列表，空列表表示通过。"""
    root = _root(root)
    index = load(issue, root, enriched=enriched)
    problems: list[str] = []
    ids = [row["id"] for row in index["rows"]]
    if len(ids) != len(set(ids)):
        problems.append("duplicate row ids")
    for row in index["rows"]:
        if not row.get("source_account"):
            problems.append(f"{row['id']}: missing source_account")
        if not row.get("source_url"):
            problems.append(f"{row['id']}: missing source_url")
        if not row.get("raw"):
            problems.append(f"{row['id']}: missing raw trace")
    if enriched:
        missing = [
            r["id"]
            for r in index["rows"]
            if not r.get("summary") and r["id"] not in (allow_missing or set())
        ]
        if missing:
            problems.append(f"{len(missing)} rows missing summary: {missing[:5]}")
        unknown = [r["id"] for r in index["rows"] if r.get("is_new_work") is None]
        if unknown:
            problems.append(f"{len(unknown)} rows with undetermined is_new_work")
    return problems


def fingerprint(index: dict) -> str:
    """索引指纹：只取结构化字段，不含 generated_at，保证可重放。"""
    payload = {
        "issue": index.get("issue"),
        "kind": index.get("kind"),
        "rows": [
            {
                "id": r.get("id"),
                "source_account": r.get("source_account"),
                "source_url": r.get("source_url"),
                "summary": r.get("summary"),
                "core_facts": r.get("core_facts"),
                "is_new_work": r.get("is_new_work"),
            }
            for r in index.get("rows") or []
        ],
    }
    blob = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return "sha256:" + hashlib.sha256(blob).hexdigest()
