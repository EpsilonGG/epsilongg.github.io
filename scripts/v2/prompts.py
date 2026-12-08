"""V2 出题：四个栏目各自一份题面，共享规则只读一次。

旧流程把整份规则+术语+显示名重复写进每个分片（Phase 0 实测声优 +53% 字节），
主代理合并时又通读全量题面 7 次。V2 的做法：

* 规则写到 prompts/shared/，每个单元只带 path + sha256 引用；
* 基础层单元只带本单元的索引行，不带全量素材；
* 编辑精选层只读 enriched-index 的归纳结果，不读原始素材。

脚本仍然不调模型：只写题面文件和出题清单，模型读文件写文件。
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from . import PROMPT_VERSION, STAGES, kind_of_issue
from . import base_index as bi
from . import refusal
from .config import EDITORIAL_BUDGET, RULES_BY_STAGE, KIND_RULES, QUARANTINE_RULES

OUTPUT_SCHEMA = {
    "detailed": {
        "groups": [
            {
                "unit": "d-01",
                "type": "account|person|work|theme",
                "key": "账号或主题名",
                "summary": "本组归纳，中文转述",
                "facts": ["保留的重要事实（时间/人物/作品/状态）"],
                "item_ids": ["x:…"],
                "has_news_value": True,
            }
        ],
        "unresolved_ids": ["x:…（quarantined 行，交人工裁决）"],
    },
    "new_works": {
        "works": [
            {
                "title": "作品全名（照抄书名号内字符）",
                "status": "announced|released|progress|repromotion",
                "publisher": "发布主体",
                "date": "发布/发售日期，没有就留空",
                "people": ["参与人员"],
                "summary": "新作情况说明",
                "item_ids": ["x:…"],
            }
        ],
        "unresolved_ids": ["x:…（quarantined 行，交人工裁决）"],
    },
    "highlights": {
        "summary": "≤70 字，页面副标题",
        "decision": "选择说明；若 highlights 为空，必须在这里写明为什么当天没有够格条目",
        "highlights": [{"text": "新闻摘要", "sources": ["x:…"], "base_ids": ["x:…"]}],
    },
    "interactions": {
        "interactions": [
            {
                "topic": "互动主题",
                "participants": ["参与账号或人物"],
                "text": "交流的核心内容",
                "why": "值得关注的原因",
                "sources": ["x:…"],
                "base_ids": ["x:…"],
            }
        ]
    },
}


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


def _sha(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _shared_rules(issue: str, stage: str, root: Path, kind: str) -> tuple[str, str]:
    """规则只写一次，返回 (相对路径, sha256)。术语/显示名同批共享。"""
    root = _root(root)
    lines = [f"# V2 {stage} 共享规则（{KIND_RULES[kind]['label']}）", "", RULES_BY_STAGE[stage]]
    if stage in ("detailed", "new_works"):
        lines.append(QUARANTINE_RULES)
    names: dict[str, str] = {}
    previous: list[dict] = []
    all_json = root / "out" / issue / "prompt" / "all.json"
    if all_json.exists():
        payload = json.loads(all_json.read_text(encoding="utf-8"))
        names = payload.get("account_names") or {}
        previous = payload.get("previous_issues") or []
    else:
        base_path = root / "out" / issue / "v2" / "base-index.json"
        if base_path.exists():
            source = json.loads(base_path.read_text(encoding="utf-8")).get("source") or {}
            names = source.get("account_names") or {}
            previous = source.get("previous_issues") or []
    if names:
        # 2026-12-08：右列必须是叙述可用的显示名，不能是原始 RT @… 串或句柄。
        # 本表由 base-index 的 account_names 生成，那里已按名单/缓存重建；这里
        # 再归一化一次并丢弃无效值，避免历史产物把脏名字带进题面。
        import account_names  # noqa: E402  (scripts/ 在 sys.path 上)

        clean = {}
        for handle, value in names.items():
            key = str(handle).lower().lstrip("@")
            # 优先按名单/缓存重新解析：历史 base-index.json 里的 account_names
            # 可能是错配的（kisaragiyu -> あまみね🐈3日目西1ふ12b），单纯归一化
            # 只会把脏名字截短，仍然是错的人。
            label = account_names.display_for(key, kind, root)
            if not label:
                label = account_names.normalize_display_name(value)
            if label and label.lower() != key:
                clean[str(handle)] = label
        if clean:
            lines += ["", "## 账号显示名（叙述写右列，句柄只进 handle 字段）", ""]
            lines += [f"- {handle}: {name}" for handle, name in sorted(clean.items())]
    if previous:
        lines += ["", "## 上两期头条与看点（今天一律降级）", ""]
        for item in previous:
            lines.append(f"- {item.get('id')}: {item.get('description', '')}")
    text = "\n".join(lines) + "\n"
    rel = f"out/{issue}/v2/prompts/shared/{stage}-rules.md"
    _write(root / rel, text)
    return rel, _sha(text)


def _compact_row(row: dict, editorial: bool = False, quarantined: set[str] | None = None) -> dict:
    """写进题面的行。基础层带 raw 的关键字段，精选层只带归纳结果。

    quarantined 行只保留 id/账号/链接/时间等定位信息，不带原文、作品名或引用文本；
    这是 2026-12-07 拒答后加的输入隔离，不是对原文的改写。
    """
    if quarantined and row["id"] in quarantined:
        return {
            "id": row["id"],
            "account": row.get("source_account", ""),
            "url": row.get("source_url", ""),
            "time": row.get("published_at", ""),
            "kind": row.get("item_kind", ""),
            "flags": sorted(set(row.get("flags") or []) | {"quarantined"}),
            "quarantined": True,
            "note": "原文已因内容安全隔离；不要归纳内容，放入 unresolved_ids",
        }
    base = {
        "id": row["id"],
        "account": row.get("source_account", ""),
        "url": row.get("source_url", ""),
        "works": row.get("works") or [],
        "flags": row.get("flags") or [],
    }
    if editorial:
        # 精选层只读归纳结果，不读原始素材；facts 常常是很长的复述，
        # 这里不整段带上，避免又造出 150KB 的巨型题面。
        summary = str(row.get("summary") or "")
        if len(summary) > 80:
            summary = summary[:79] + "…"
        base.update(
            {
                "summary": summary,
                "new_work": row.get("is_new_work"),
                "news_value": row.get("has_news_value"),
                "interaction_value": row.get("has_interaction_value"),
            }
        )
    else:
        raw = row.get("raw") or {}
        base.update(
            {
                "time": row.get("published_at", ""),
                "kind": row.get("item_kind", ""),
                "text": raw.get("text", ""),
                "amplifiers": raw.get("amplifiers") or [],
                "repost_of": raw.get("repost_of"),
                "quoted_author": raw.get("quoted_author"),
                "quoted_text": raw.get("quoted_text"),
            }
        )
    return {k: v for k, v in base.items() if v not in (None, "", [], {})}


def _unit_prompt(
    issue: str,
    stage: str,
    unit: str,
    rows: list[dict],
    rules_path: str,
    rules_sha: str,
    root: Path,
    kind: str,
    editorial: bool = False,
    quarantined: set[str] | None = None,
) -> dict:
    quarantined = quarantined or set()
    header = [
        f"# 日报 {issue} · {stage} · {unit}",
        "",
        f"版别：{KIND_RULES[kind]['label']}",
        "",
        "## 使用说明",
        "",
        f"1. 先读共享规则：`{rules_path}`（sha256 `{rules_sha}`）。本单元不重复规则全文。",
        "2. 只回答本单元列出的素材/索引行，sources 与 base_ids 只能用本单元出现的 key。",
        "3. 只输出 JSON，不加代码围栏、不加解释。",
        "",
        "## 素材" if not editorial else "## 基础信息索引（已完成的基础层归纳）",
        "",
    ]
    if quarantined:
        header += [
            f"> 本单元 {len(quarantined)} 行的原文已隔离（quarantined: true）。"
            + (
                "不要猜写、不要写进任何栏目；交人工裁决。"
                if editorial
                else "不要猜写这些内容；把它们的 id 写进 unresolved_ids。"
            ),
            "",
        ]
    compact = [
        _compact_row(r, editorial=editorial, quarantined=quarantined) for r in rows
    ]
    body = "\n".join(json.dumps(r, ensure_ascii=False) for r in compact)
    out_schema = OUTPUT_SCHEMA[stage]
    footer = [
        "",
        "",
        "## 回答模板",
        "",
        "```json",
        json.dumps(out_schema, ensure_ascii=False, indent=2),
        "```",
        "",
    ]
    rel_md = f"out/{issue}/v2/prompts/{stage}/{unit}.md"
    rel_json = f"out/{issue}/v2/prompts/{stage}/{unit}.json"
    _write(root / rel_md, "\n".join(header) + body + "\n".join(footer))
    payload = {
        "issue": issue,
        "kind": kind,
        "stage": stage,
        "unit": unit,
        "prompt_version": PROMPT_VERSION,
        "rules_path": rules_path,
        "rules_sha256": rules_sha,
        "rows": compact,
        "row_ids": [r["id"] for r in compact],
        "output_schema": out_schema,
        "md_path": rel_md,
    }
    _write(root / rel_json, payload)
    return {
        "stage": stage,
        "unit": unit,
        "prompt": rel_md,
        "payload": rel_json,
        "rows": len(compact),
        "quarantined_rows": len(quarantined),
        "bytes": len((root / rel_md).read_bytes()),
    }


def build(issue: str, stage: str, root: Path | None = None) -> dict:
    """为某一栏目出题，返回出题清单（含每个单元的输入规模）。"""
    if stage not in STAGES:
        raise ValueError(f"unknown stage: {stage}")
    root = _root(root)
    kind = kind_of_issue(issue)
    rules_path, rules_sha = _shared_rules(issue, stage, root, kind)
    editorial = stage in ("highlights", "interactions")

    # 新作候选先由程序提取，只有一次全局主编输入，不再按作品标签切多片。
    if stage == "new_works":
        from . import work_candidates

        candidates = work_candidates.build(issue, root)
        body = [
            f"# 日报 {issue} · new_works · GLOBAL",
            "",
            f"版别：{KIND_RULES[kind]['label']}",
            "",
            "## 使用说明",
            "",
            f"1. 先读共享规则：`{rules_path}`（sha256 `{rules_sha}`）。",
            f"2. 程序候选见 `out/{issue}/v2/work-candidates.json`；其中 "
            f"{candidates['counts']['candidates']} 条候选、"
            f"{candidates['counts']['pending']} 条待核实。",
            "3. 你只做候选确认：合并同一作品、剔除误识别、确认状态与事件日期。",
            "4. 本阶段不写最终日报文案；最终新作条目由一次全局主编统一生成。",
            "5. 只输出 JSON，不加代码围栏、不加解释。",
            "",
            "## 回答模板",
            "",
            "```json",
            json.dumps({"works": OUTPUT_SCHEMA["new_works"]["works"],
                        "unresolved_ids": OUTPUT_SCHEMA["new_works"]["unresolved_ids"]},
                       ensure_ascii=False, indent=2),
            "```",
            "",
        ]
        md = root / "out" / issue / "v2" / "prompts" / "new_works" / "GLOBAL.md"
        js = root / "out" / issue / "v2" / "prompts" / "new_works" / "GLOBAL.json"
        _write(md, "\n".join(body))
        descriptor = {
            "stage": stage,
            "unit": "GLOBAL",
            "prompt": f"out/{issue}/v2/prompts/new_works/GLOBAL.md",
            "payload": f"out/{issue}/v2/prompts/new_works/GLOBAL.json",
            "rows": candidates["counts"]["candidates"],
            "quarantined_rows": candidates["counts"]["unresolved"],
            "bytes": len("\n".join(body).encode("utf-8")),
        }
        _write(js, {"issue": issue, "stage": stage, "unit": "GLOBAL",
                    "candidates": f"out/{issue}/v2/work-candidates.json",
                    "output_schema": OUTPUT_SCHEMA["new_works"]})
        plan = {
            "issue": issue, "kind": kind, "stage": stage, "editorial": False,
            "prompt_version": PROMPT_VERSION, "rules_path": rules_path,
            "rules_sha256": rules_sha, "units": [descriptor], "unit_count": 1,
            "quarantined_rows": descriptor["quarantined_rows"],
            "input_bytes": descriptor["bytes"], "index_fingerprint": bi.fingerprint(bi.load(issue, root)),
        }
        _write(root / "out" / issue / "v2" / "prompts" / f"{stage}-plan.json", plan)
        return plan

    # 今日要点与互动合并为一次全局主编；不再按字节切成 G01/G02/G03。
    if editorial:
        from . import global_editor

        descriptor = global_editor.build_prompt(issue, root)
        rows = len((bi.load(issue, root, enriched=True).get("rows") or []))
        unit = {
            "stage": stage,
            "unit": "GLOBAL",
            "prompt": descriptor["prompt"],
            "payload": f"out/{issue}/v2/prompts/editorial/GLOBAL.json",
            "rows": rows,
            "quarantined_rows": 0,
            "bytes": descriptor["bytes"],
        }
        plan = {
            "issue": issue, "kind": kind, "stage": stage, "editorial": True,
            "prompt_version": PROMPT_VERSION, "rules_path": rules_path,
            "rules_sha256": rules_sha, "units": [unit], "unit_count": 1,
            "quarantined_rows": 0, "input_bytes": descriptor["bytes"],
            "index_fingerprint": bi.fingerprint(bi.load(issue, root, enriched=True)),
        }
        _write(root / "out" / issue / "v2" / "prompts" / f"{stage}-plan.json", plan)
        return plan

    index = bi.load(issue, root, enriched=editorial)
    # 基础层在出题前先生成隔离清单。精选层也不得带隔离行：即使归纳结果里
    # 混进了敏感表述，这里只留定位字段，不再把任何原文/摘要送进题面。
    quarantine: set[str] = set()
    if not editorial:
        refusal.preflight(issue, root)
    quarantine = refusal.quarantine_ids(issue, root)

    if editorial:
        rows = list(index.get("rows") or [])
        if stage == "interactions":
            ids = set(index.get("interaction_row_ids") or [])
            rows = [r for r in rows if r["id"] in ids or r.get("has_interaction_value")]
        if stage == "highlights":
            rows = [
                r
                for r in rows
                if r.get("has_news_value") or r.get("is_new_work") or r.get("has_interaction_value")
            ]
        # 编辑判断仍是「全局」的：所有候选都进入同一个阶段；但按字节预算拆成
        # 多个单元，避免 150KB+ 的单份题面再次触发拦截/截断。
        units = {}
        chunk: list[dict] = []
        size = 0
        unit_no = 0
        for row in rows:
            payload = len(json.dumps(_compact_row(row, editorial=True), ensure_ascii=False).encode("utf-8"))
            if chunk and (size + payload > EDITORIAL_BUDGET.max_bytes or len(chunk) >= EDITORIAL_BUDGET.max_rows):
                unit_no += 1
                units[f"G{unit_no:02d}"] = chunk
                chunk, size = [], 0
            chunk.append(row)
            size += payload
        if chunk:
            unit_no += 1
            units[f"G{unit_no:02d}"] = chunk
        if not units:
            units = {"G01": []}
    else:
        field = "detailed_unit" if stage == "detailed" else "new_work_unit"
        grouped: dict[str, list[dict]] = {}
        for row in index["rows"]:
            key = row.get(field) or "d-01"
            grouped.setdefault(key, []).append(row)
        units = grouped

    descriptors = []
    for unit, rows in sorted(units.items()):
        unit_quarantine = {r for r in quarantine if r in {row["id"] for row in rows}}
        descriptors.append(
            _unit_prompt(
                issue,
                stage,
                unit,
                rows,
                rules_path,
                rules_sha,
                root,
                kind,
                editorial=editorial,
                quarantined=unit_quarantine,
            )
        )
    plan = {
        "issue": issue,
        "kind": kind,
        "stage": stage,
        "editorial": editorial,
        "prompt_version": PROMPT_VERSION,
        "rules_path": rules_path,
        "rules_sha256": rules_sha,
        "units": descriptors,
        "unit_count": len(descriptors),
        "quarantined_rows": sum(u.get("quarantined_rows", 0) for u in descriptors),
        "input_bytes": sum(u["bytes"] for u in descriptors),
        "index_fingerprint": bi.fingerprint(index),
    }
    _write(root / "out" / issue / "v2" / "prompts" / f"{stage}-plan.json", plan)
    return plan


def answer_path(issue: str, stage: str, unit: str, root: Path | None = None) -> Path:
    root = _root(root)
    return root / "out" / issue / "v2" / "answers" / stage / f"{unit}.json"


def load_answer(issue: str, stage: str, unit: str, root: Path | None = None) -> dict:
    path = answer_path(issue, stage, unit, root)
    return json.loads(path.read_text(encoding="utf-8"))


def _norm(text: str) -> str:
    return re.sub(r"[\s、。！？；：,.;:!?《》『』【】]+", "", str(text or "")).lower()


def _union(target: dict, source: dict, *fields: str) -> None:
    for field in fields:
        seen = {str(v) for v in target.get(field) or []}
        target[field] = list(target.get(field) or []) + [
            v for v in (source.get(field) or []) if str(v) not in seen
        ]


def merge_answers(issue: str, stage: str, root: Path | None = None) -> dict:
    """把同一栏目所有单元的回答合成一份。

    不是简单拼接：跨单元按作品/主题归并，同一事件只留一条，并保留 highlights
    的 decision（空选栏目的理由）。缺失单元会报错，不静默跳过。
    """
    root = _root(root)
    plan_path = root / "out" / issue / "v2" / "prompts" / f"{stage}-plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    merged: dict[str, Any] = {}
    missing = []
    for unit in plan["units"]:
        name = unit["unit"]
        try:
            answer = load_answer(issue, stage, name, root)
        except FileNotFoundError:
            missing.append(name)
            continue
        if stage in ("detailed", "new_works"):
            _union(merged, answer, "unresolved_ids")
        if stage == "detailed":
            merged.setdefault("groups", []).extend(answer.get("groups") or [])
        elif stage == "new_works":
            if answer.get("provenance"):
                merged["provenance"] = answer["provenance"]
            by_title = {_norm(w.get("title")): w for w in merged.setdefault("works", [])}
            rank = {"announced": 4, "released": 3, "progress": 2, "repromotion": 1}
            extra = ("publisher", "date", "evidence", "confidence", "event_type",
                     "editor_confirmed", "source_ids", "provenance")
            for work in answer.get("works") or []:
                key = _norm(work.get("title"))
                if key in by_title:
                    prior = by_title[key]
                    _union(prior, work, "item_ids", "people", "source_ids", "evidence")
                    for field in extra:
                        if work.get(field) and not prior.get(field):
                            prior[field] = work[field]
                    if rank.get(str(work.get("status")), 0) > rank.get(str(prior.get("status")), 0):
                        prior["status"] = work["status"]
                    if len(str(work.get("summary") or "")) > len(str(prior.get("summary") or "")):
                        prior["summary"] = work["summary"]
                else:
                    by_title[key] = dict(work)
                    merged["works"].append(by_title[key])
        elif stage == "highlights":
            if answer.get("provenance"):
                merged["provenance"] = answer["provenance"]
            if answer.get("headline") and not merged.get("headline"):
                merged["headline"] = answer["headline"]
            by_text = {_norm(h.get("text")): h for h in merged.setdefault("highlights", [])}
            for item in answer.get("highlights") or []:
                key = _norm(item.get("text"))
                if key in by_text:
                    _union(by_text[key], item, "sources", "base_ids")
                else:
                    by_text[key] = dict(item)
                    merged["highlights"].append(by_text[key])
            if answer.get("summary") and not merged.get("summary"):
                merged["summary"] = answer["summary"]
            decision = str(answer.get("decision") or "").strip()
            if decision and decision not in str(merged.get("decision") or ""):
                merged["decision"] = (str(merged.get("decision") or "") + "；" + decision).strip("；")
        elif stage == "interactions":
            if answer.get("provenance"):
                merged["provenance"] = answer["provenance"]
            by_topic = {_norm(i.get("topic") or i.get("text")): i for i in merged.setdefault("interactions", [])}
            for item in answer.get("interactions") or []:
                key = _norm(item.get("topic") or item.get("text"))
                if key in by_topic:
                    _union(by_topic[key], item, "participants", "sources", "base_ids")
                else:
                    by_topic[key] = dict(item)
                    merged["interactions"].append(by_topic[key])
    if missing:
        raise FileNotFoundError(f"{issue}/{stage} missing answers: {missing}")
    merged["stage"] = stage
    merged["issue"] = issue
    _write(root / "out" / issue / "v2" / "answers" / f"{stage}-merged.json", merged)
    return merged
