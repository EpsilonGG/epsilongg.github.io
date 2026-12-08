"""一次全局主编：基础工作分片，编辑判断不分片。

模块只准备结构化输入、接收一次主编输出并拆回四个栏目；不自己写新闻，
也不把历史回放伪装成主编稿。所有中间产物都写进 out/<期号>/v2/。
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import base_index as bi, kind_of_issue, refusal
from .config import GLOBAL_EDITOR_OUTPUT, is_sensitive


def _root(root: Path | None = None) -> Path:
    return root or Path(__file__).resolve().parents[2]


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(payload, str):
        path.write_text(payload, encoding="utf-8", newline="\n")
    else:
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _stable_payload(payload: dict) -> dict:
    """去掉每次重算都会变的时间戳，让「同一输入」得到同一 sha。"""
    return {k: v for k, v in payload.items() if k != "generated_at"}


def _sha(payload: Any) -> str:
    value = _stable_payload(payload) if isinstance(payload, dict) else payload
    text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _input_fingerprint(base: dict, detailed: dict, candidates: dict, quarantined: set[str]) -> str:
    """主编输入只在这些来源变化时重建；两次调用之间不应反复读 530KB 文件。"""
    payload = {
        "base": bi.fingerprint(base),
        "detailed": _sha(detailed),
        "candidates": _sha(candidates),
        "quarantined": sorted(quarantined),
        "prompt_version": 2,
    }
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _norm(text: str) -> str:
    return re.sub(r"[\s、。！？；：,.;:!?《》『』【】]+", "", str(text or "")).lower()


def _existing(path: Path) -> dict:
    return _read(path) if path.exists() else {}


def _links(index: dict) -> list[dict]:
    """按作品/事件关键词和互动对象建立关联，供主编一次看全。"""
    grouped: dict[str, dict] = {}
    for row in index.get("rows") or []:
        keys = [str(k) for k in (row.get("works") or []) if str(k)]
        if not keys:
            continue
        key = "work:" + _norm(keys[0])
        link = grouped.setdefault(
            key, {"key": keys[0], "kind": "work", "item_ids": [], "accounts": []}
        )
        if row["id"] not in link["item_ids"]:
            link["item_ids"].append(row["id"])
        account = str(row.get("source_account") or "")
        if account and account not in link["accounts"]:
            link["accounts"].append(account)

    for edge in index.get("interaction_edges") or []:
        item = str(edge.get("item") or "")
        if not item:
            continue
        source = str(edge.get("from") or edge.get("source") or "")
        target = str(edge.get("to") or edge.get("target") or "")
        key = "interaction:" + _norm(f"{source}-{target}")
        link = grouped.setdefault(
            key, {"key": f"{source} ↔ {target}", "kind": "interaction",
                  "item_ids": [], "accounts": []}
        )
        if item not in link["item_ids"]:
            link["item_ids"].append(item)
        for account in (source, target):
            if account and account not in link["accounts"]:
                link["accounts"].append(account)
    return list(grouped.values())


def _without_raw(item: dict) -> dict:
    """删掉题面里的原文摘录，只留结构化事实与定位字段。

    敏感标记表不可能穷尽（例如「オナサポ」「逆NTR」不在表内），因此主编层
    不再依赖标记表挡原文：evidence / excerpt 这类自由文本一律不进题面。
    原文仍完整留在 base-index，需要核对时按 id 定点查，不改写、不绕过过滤。
    """
    safe = {
        k: v
        for k, v in item.items()
        if k not in ("evidence", "excerpt", "raw", "text", "quoted_text")
    }
    safe["raw_withheld"] = True
    return safe


def _clean(items: list[dict], *, keys: tuple[str, ...] = ("title", "summary", "excerpt", "reason")) -> list[dict]:
    """题面最后一道过滤：任何字段命中敏感标记的条目都不进模型输入。

    候选标题已在 `work_candidates` 里隔离过一次，这里再兜一层——主编输入
    包含 detailed 摘要与 ambiguous 摘录，来源不止候选一处。
    """
    kept: list[dict] = []
    for item in items:
        blob = " ".join(str(item.get(k) or "") for k in keys)
        blob += " " + " ".join(str(x) for x in item.get("evidence") or [])
        if is_sensitive(blob):
            continue
        kept.append(item)
    return kept


def _ambiguous(index: dict, candidates: dict, quarantined: set[str]) -> list[dict]:
    low = {i for c in (candidates.get("pending") or []) for i in c.get("source_ids") or []}
    items: list[dict] = []
    for row in index.get("rows") or []:
        item_id = str(row["id"])
        if item_id in quarantined or item_id not in low:
            continue
        items.append(
            {
                "id": item_id,
                "account": row.get("source_account", ""),
                "url": row.get("source_url", ""),
                "published_at": row.get("published_at", ""),
                "raw_withheld": True,
            }
        )
    return items[:80]


def build_input(issue: str, root: Path | None = None) -> dict:
    """生成主编可一次读全的结构化输入；完整原文按 source_id 可查，不重复塞进题面。"""
    root = _root(root)
    v2 = root / "out" / issue / "v2"
    base = bi.load(issue, root, enriched=True)
    detailed = _existing(v2 / "answers" / "detailed-merged.json")
    candidates_path = v2 / "work-candidates.json"
    candidates = _existing(candidates_path)
    quarantined = refusal.quarantine_ids(issue, root)
    fingerprint = _input_fingerprint(base, detailed, candidates, quarantined)

    path = v2 / "editorial-input.json"
    if path.exists():
        try:
            existing = _read(path)
        except (OSError, json.JSONDecodeError):
            existing = {}
        if existing.get("fingerprint") == fingerprint:
            # 同一批基础结果不问第二遍磁盘；editorial-input 与 editor-prompt
            # 以及 plan(highlights/interactions) 现在共用这一份产物。
            return existing

    # 共享规则文件必须真实存在：旧产物里 highlights/interactions 两条路径
    # 指向从未生成的文件，主编题面因此完全没有归属/显示名约束。
    from . import prompts

    kind = kind_of_issue(issue)
    rule_paths = {
        stage: prompts._shared_rules(issue, stage, root, kind)[0]
        for stage in ("new_works", "highlights", "interactions")
    }

    source_index = [
        {
            "id": row["id"],
            "account": row.get("source_account", ""),
            "time": row.get("published_at", ""),
            "url": row.get("source_url", ""),
            "kind": row.get("item_kind", ""),
            "flags": row.get("flags") or [],
        }
        for row in base.get("rows") or []
    ]
    groups = [
        {
            "key": g.get("key", ""),
            "type": g.get("type", ""),
            "summary": g.get("summary", ""),
            "facts": [str(f) for f in (g.get("facts") or []) if str(f)],
            "item_ids": [str(i) for i in (g.get("item_ids") or [])],
            "has_news_value": bool(g.get("has_news_value")),
        }
        for g in (detailed.get("groups") or [])
    ]
    core_facts = [
        {
            "id": row["id"],
            "account": row.get("source_account", ""),
            "summary": row.get("summary", ""),
            "facts": [str(f) for f in (row.get("core_facts") or []) if str(f)],
            "is_new_work": bool(row.get("is_new_work")),
            "has_news_value": bool(row.get("has_news_value")),
            "has_interaction_value": bool(row.get("has_interaction_value")),
        }
        for row in base.get("rows") or []
        if row["id"] not in quarantined and (row.get("summary") or row.get("core_facts"))
    ]
    payload = {
        "issue": issue,
        "kind": kind_of_issue(issue),
        "generated_at": _now(),
        "fingerprint": fingerprint,
        "provenance": "program",
        "source_index_path": f"out/{issue}/v2/base-index.json",
        "work_candidates_path": f"out/{issue}/v2/work-candidates.json",
        "counts": {
            "rows": len(source_index),
            "detailed_groups": len(groups),
            "work_candidates": len(candidates.get("candidates") or []),
            "pending_works": len(candidates.get("pending") or []),
            "quarantined": len(quarantined),
        },
        "source_index": source_index,
        "detailed_groups": groups,
        "core_facts": core_facts,
        "work_candidates": _clean([_without_raw(c) for c in (candidates.get("candidates") or [])]),
        "pending_works": _clean([_without_raw(c) for c in (candidates.get("pending") or [])]),
        "event_links": _clean(_links(base), keys=("key", "kind")),
        "ambiguous_items": _clean(_ambiguous(base, candidates, quarantined)),
        "unresolved_ids": sorted(quarantined),
        "rules": rule_paths,
    }
    _write(path, payload)
    return payload


def build_prompt(issue: str, root: Path | None = None) -> dict:
    root = _root(root)
    payload = build_input(issue, root)
    digest = {
        "counts": payload["counts"],
        "detailed_groups": payload["detailed_groups"][:60],
        "work_candidates": payload["work_candidates"][:40],
        "pending_works": payload["pending_works"][:20],
        "event_links": payload["event_links"][:80],
        "ambiguous_items": payload["ambiguous_items"][:20],
    }
    text = "\n".join(
        [
            f"# 日报 {issue} · 一次全局主编",
            "",
            "## 使用说明",
            "",
            "1. 你是唯一主编：在一次回答里完成新作最终确认、今日要点和互动归并。",
            "2. 完整结构化输入见 `out/%s/v2/editorial-input.json`（sha256 `%s`）。"
            % (issue, _sha(payload)),
            "3. 原文摘录默认不进题面：候选的 evidence、歧义行的 excerpt 已抽走（raw_withheld=true）。"
            "确需核对时按 source_ids / id 去 `out/%s/v2/base-index.json` 定点查必要字段，"
            "不要把原文整段带回回答。" % issue,
            "4. 已经充分整理的内容直接采用；歧义、冲突、重要性难判的内容才查原文。",
            "5. 先决定整体报道结构，再生成内容；四个栏目职责不同，不得互相堆砌。",
            "   Gplus 必须分别写 highlights（今日看点）与 insights（跨账号总结），不得互相顶替。",
            "6. 被隔离的原文不要猜写；其 id 只在 unresolved_ids 中保留。",
            "7. 发布硬规则（publisher 会再查一遍，不要等它拒绝）："
            "转发必须写成「A 转发了 B 的消息，内容是……」，transcript 里要有「转发」或「引用」；"
            "people 里只转发的行必须用原作者的**显示名**点名，不能写 handle；"
            "**裸 handle（英文/数字账号名）也不是显示名**：kisaragiyu 写 如月 ゆう、"
            "ac______ 写 泉彩；有中日文名时去掉后面的罗马字别名与 @状态/赶稿中 尾巴；"
            "description / 各栏目 text / people summary 一律不得出现 @handle 或裸 handle；"
            "Gplus 的 works 必须为空。规则文件见 "
            + "、".join(f"`{p}`" for p in payload.get("rules", {}).values()) + "。",
            "8. 只输出 JSON，不加代码围栏、不加解释。",
            "",
            "## 结构化输入摘要",
            "",
            json.dumps(digest, ensure_ascii=False, indent=2),
            "",
            "## 回答模板",
            "",
            "```json",
            json.dumps(GLOBAL_EDITOR_OUTPUT, ensure_ascii=False, indent=2),
            "```",
            "",
        ]
    )
    md = root / "out" / issue / "v2" / "prompts" / "editorial" / "GLOBAL.md"
    js = root / "out" / issue / "v2" / "prompts" / "editorial" / "GLOBAL.json"
    _write(md, text)
    descriptor = {
        "issue": issue,
        "stage": "editorial",
        "unit": "GLOBAL",
        "prompt": f"out/{issue}/v2/prompts/editorial/GLOBAL.md",
        "input": f"out/{issue}/v2/editorial-input.json",
        "input_sha256": _sha(payload),
        "bytes": len(text.encode("utf-8")),
        "model_calls": 1,
    }
    _write(js, descriptor)
    return descriptor


def apply_answer(
    issue: str,
    answer: dict,
    root: Path | None = None,
    *,
    provenance: str = "model",
) -> dict:
    """把一次主编输出拆回三个栏目；局部修复时只传需要更新的栏目。"""
    if provenance not in ("model", "local_repair"):
        raise ValueError(f"历史复用不能当主编稿: {provenance}")
    root = _root(root)
    v2 = root / "out" / issue / "v2"
    allowed = {row["id"] for row in bi.load(issue, root).get("rows") or []}

    def clean_sources(items: list[dict]) -> list[dict]:
        out = []
        for item in items or []:
            sources = [str(s) for s in (item.get("sources") or item.get("source_ids") or []) if str(s) in allowed]
            if not sources:
                continue
            row = dict(item)
            row["sources"] = sources
            row["base_ids"] = [str(s) for s in (row.get("base_ids") or sources) if str(s) in allowed]
            out.append(row)
        return out

    works = []
    for work in answer.get("works") or []:
        row = dict(work)
        ids = [str(s) for s in (row.get("item_ids") or row.get("source_ids") or []) if str(s) in allowed]
        if not ids or not str(row.get("title") or "").strip():
            continue
        row["item_ids"] = ids
        row["source_ids"] = ids
        row["editor_confirmed"] = True
        row["provenance"] = provenance
        works.append(row)

    highlights = clean_sources(answer.get("highlights") or [])
    insights = clean_sources(answer.get("insights") or [])
    interactions = clean_sources(answer.get("interactions") or [])
    for item in interactions:
        item["topic"] = str(item.get("topic") or "").strip()
        item["why"] = str(item.get("why") or "").strip()
        item["participants"] = [str(p) for p in (item.get("participants") or []) if str(p)]

    answers = {
        "new_works": {
            "provenance": provenance,
            "works": works,
            "unresolved_ids": [str(i) for i in (answer.get("unresolved_ids") or [])],
        },
        "highlights": {
            "provenance": provenance,
            "summary": str(answer.get("summary") or ""),
            "headline": str(answer.get("headline") or ""),
            "decision": str(answer.get("decision") or ""),
            "highlights": highlights,
        },
        "insights": {
            "provenance": provenance,
            "insights": insights,
        },
        "interactions": {
            "provenance": provenance,
            "interactions": interactions,
        },
    }
    for stage, payload in answers.items():
        _write(v2 / "answers" / stage / "GLOBAL.json", payload)
        _write(v2 / "answers" / f"{stage}-merged.json", payload)
    _write(v2 / "answers" / "editorial" / "GLOBAL.json", answer)

    meta = {
        "issue": issue,
        "at": _now(),
        "provenance": provenance,
        "answer_sha256": _sha(answer),
        "counts": {
            "works": len(works),
            "highlights": len(highlights),
            "insights": len(insights),
            "interactions": len(interactions),
        },
    }
    _write(v2 / "quality-meta.json", meta)

    # 延迟导入，避免 prompts -> global_editor -> stages -> prompts 的循环。
    from . import stages

    for stage in answers:
        if stage in stages.STAGE_DEPENDENCIES:
            stages.mark(issue, stage, "GLOBAL", "done", root)
    return meta
