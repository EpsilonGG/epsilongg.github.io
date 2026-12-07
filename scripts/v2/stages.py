"""V2 阶段状态机：把「基础层先完成，精选层才能开始」写成代码闸门。

旧流程里今日要点和详细栏目是同一份题面同时交给模型的，经常出现要点没依据、
互动只是转发列表。V2 把依赖关系固化：

    detailed + new_works  --base_gate-->  highlights + interactions --editorial_gate--> publish

在 base_gate 通过之前，dispatch.json 里不会出现精选层的单元；即使有人手工
写了精选层答案，status()/check() 也会报「阶段依赖未满足」，apply 之前就能拦住。
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from . import (
    FORMAT_PLAN,
    FORMAT_STATE,
    PROMPT_VERSION,
    STAGE_DEPENDENCIES,
    STAGES_BASE,
    STAGES_EDITORIAL,
    kind_of_issue,
)
from . import base_index as bi
from . import prompts
from . import refusal
from .config import NON_WORK_TITLES, NON_WORK_TITLE_PATTERNS

STATUS_PENDING = "pending"
STATUS_IN_PROGRESS = "in_progress"
STATUS_DONE = "done"
STATUS_FAILED = "failed"
STATUS_BLOCKED = "blocked"


def text_similarity(left: str, right: str) -> float:
    """跨栏目重复率用的文本相似度。

    旧实现把一条 highlight 的字符集与**全部详细摘要的字符集并集**比较，
    由于并集几乎覆盖所有常见汉字，结果恒为 0.9 以上，无法区分真重复。
    这里改成逐条摘要比较取最大值：只有确实几乎复述某一行详细内容才算重复。
    """
    a = re.sub(r"\s+", "", str(left or ""))
    b = re.sub(r"\s+", "", str(right or ""))
    if not a or not b:
        return 0.0
    if a in b or b in a:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


def _norm(text: str) -> str:
    return re.sub(r"[\s、。！？；：,.;:!?《》『』【】]+", "", str(text or "")).lower()


def duplicate_rate(highlights: list[dict], summaries: list[str]) -> float:
    """要点与详细栏目的近似重复比例；summary 为空时返回 0，不误判。"""
    if not highlights or not summaries:
        return 0.0
    flagged = 0
    for item in highlights:
        text = str(item.get("text") or "")
        if text and max(text_similarity(text, s) for s in summaries) > 0.8:
            flagged += 1
    return round(flagged / len(highlights), 3)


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


def state_path(issue: str, root: Path | None = None) -> Path:
    return _root(root) / "out" / issue / "v2" / "state.json"


def reset(issue: str, root: Path | None = None) -> dict:
    """清空 V2 状态（只删 out/<期号>/v2/ 里的中间产物，不碰正本）。

    离线回放在同一期号上反复跑时必须从干净状态开始，否则上一轮的 done
    会让「精选层依赖」检查假通过。真实生产不应调用这个命令。
    """
    import shutil
    import tempfile

    root = _root(root)
    target = root / "out" / issue / "v2"
    # 调用/拒答账本必须跨回放保留：回放只是重算中间产物，不能抹掉审计记录。
    audit_names = ("calls.jsonl", "refusal-events.jsonl")
    saved: dict[str, Path] = {}
    if target.exists():
        for name in audit_names:
            path = target / name
            if path.exists():
                with tempfile.NamedTemporaryFile(delete=False) as fh:
                    saved[name] = Path(fh.name)
                shutil.copy2(path, saved[name])
        shutil.rmtree(target)
        target.mkdir(parents=True, exist_ok=True)
        for name, src in saved.items():
            shutil.copy2(src, target / name)
            src.unlink(missing_ok=True)
    return init(issue, root)


def init(issue: str, root: Path | None = None) -> dict:
    root = _root(root)
    path = state_path(issue, root)
    if path.exists():
        return _read(path)
    state = {
        "format": FORMAT_STATE,
        "schema_version": 1,
        "issue": issue,
        "kind": kind_of_issue(issue),
        "prompt_version": PROMPT_VERSION,
        "created_at": _now(),
        "stages": {
            stage: {
                "status": STATUS_PENDING,
                "units": {},
                "depends_on": list(STAGE_DEPENDENCIES[stage]),
                "completed_at": None,
            }
            for stage in STAGE_DEPENDENCIES
        },
        "publish": {
            "status": STATUS_PENDING,
            "published_at": None,
            "issue": None,
            "image": STATUS_PENDING,
        },
        "events": [],
    }
    _write(path, state)
    return state


def load(issue: str, root: Path | None = None) -> dict:
    path = state_path(issue, root)
    if not path.exists():
        return init(issue, root)
    return _read(path)


def _update(issue: str, root: Path, fn) -> dict:
    state = load(issue, root)
    fn(state)
    state["updated_at"] = _now()
    _write(state_path(issue, root), state)
    return state


def mark(
    issue: str,
    stage: str,
    unit: str,
    status: str,
    root: Path | None = None,
    **extra: Any,
) -> dict:
    """记录单个单元的状态；失败只影响该单元，不回滚其它单元。"""
    root = _root(root)
    if stage not in STAGE_DEPENDENCIES:
        raise ValueError(f"unknown stage: {stage}")

    def mutate(state: dict) -> None:
        entry = state["stages"][stage]["units"].setdefault(unit, {})
        entry["status"] = status
        entry["updated_at"] = _now()
        entry.update(extra)
        states = [u.get("status") for u in state["stages"][stage]["units"].values()]
        if status in (STATUS_FAILED,) and STATUS_FAILED in states:
            state["stages"][stage]["status"] = STATUS_FAILED
        elif states and all(s == STATUS_DONE for s in states):
            state["stages"][stage]["status"] = STATUS_DONE
            state["stages"][stage]["completed_at"] = _now()
        elif STATUS_IN_PROGRESS in states or any(s == STATUS_DONE for s in states):
            state["stages"][stage]["status"] = STATUS_IN_PROGRESS
        state["events"].append(
            {"at": _now(), "stage": stage, "unit": unit, "status": status}
        )

    return _update(issue, root, mutate)


def dependencies_met(issue: str, stage: str, root: Path | None = None) -> tuple[bool, list[str]]:
    state = load(issue, root)
    unmet = [
        dep
        for dep in STAGE_DEPENDENCIES[stage]
        if state["stages"][dep]["status"] != STATUS_DONE
    ]
    return (not unmet), unmet


def base_gate(issue: str, root: Path | None = None) -> dict:
    """基础完整性检查：两栏目都完成、覆盖全部有效素材、索引可追溯。"""
    root = _root(root)
    problems: list[str] = []
    merged = {}
    for stage in STAGES_BASE:
        path = root / "out" / issue / "v2" / "answers" / f"{stage}-merged.json"
        if not path.exists():
            problems.append(f"{stage}: merged answer missing")
            continue
        merged[stage] = _read(path)

    base = bi.load(issue, root)
    covered = set()
    for group in (merged.get("detailed") or {}).get("groups") or []:
        covered.update(str(i) for i in group.get("item_ids") or [])
    all_ids = {row["id"] for row in base["rows"]}
    unknown = covered - all_ids
    if unknown:
        problems.append(f"detailed: {len(unknown)} unknown item_ids {sorted(unknown)[:5]}")

    # 内容安全隔离行：原文不进题面，模型不得凭空归纳；必须在 unresolved_ids
    # 里显式交还，等人工裁决。既不能静默丢掉，也不能假装已覆盖。
    quarantined = refusal.quarantine_ids(issue, root)
    reused = refusal.reviewed_reuse_ids(issue, root)
    unresolved: set[str] = set()
    for stage in STAGES_BASE:
        unresolved.update(
            str(i) for i in (merged.get(stage) or {}).get("unresolved_ids") or []
        )
    leaked = sorted((quarantined & covered) - reused)
    if leaked:
        problems.append(
            f"quarantined: {len(leaked)} rows summarized without raw text {leaked[:5]}"
        )
    missing_decision = sorted(quarantined - unresolved - reused)
    if missing_decision:
        problems.append(
            f"quarantined: {len(missing_decision)} rows not in unresolved_ids "
            f"{missing_decision[:5]}"
        )

    # 「应当收录」= 未被确定性过滤为低价值、也未被隔离/ quarantined 的素材。
    required = {
        row["id"]
        for row in base["rows"]
        if "low_value" not in (row.get("flags") or [])
        and "isolated" not in (row.get("flags") or [])
        and row["id"] not in quarantined
    }
    uncovered = required - covered
    if uncovered:
        problems.append(f"detailed: {len(uncovered)} required rows uncovered {sorted(uncovered)[:5]}")
    skipped = (all_ids - covered) - uncovered
    warnings = []
    if skipped:
        warnings.append(
            f"{len(skipped)} low_value/isolated/quarantined rows not in detailed (allowed)"
        )

    new_work_ids = set()
    for work in (merged.get("new_works") or {}).get("works") or []:
        for item_id in work.get("item_ids") or []:
            new_work_ids.add(str(item_id))
    unknown_nw = new_work_ids - all_ids
    if unknown_nw:
        problems.append(f"new_works: {len(unknown_nw)} unknown item_ids")

    if not problems:
        bi.enrich(
            issue,
            detailed_answer=merged.get("detailed"),
            new_works_answer=merged.get("new_works"),
            root=root,
        )
        problems = bi.verify(issue, root, enriched=True, allow_missing=quarantined)

    result = {
        "ok": not problems,
        "problems": problems,
        "warnings": warnings,
        "covered": len(covered),
        "required": len(required),
        "quarantined": len(quarantined),
        "unresolved": len(unresolved & quarantined),
    }
    _write(root / "out" / issue / "v2" / "gates" / "base.json", result)
    if result["ok"]:
        def mutate(state: dict) -> None:
            for stage in STAGES_BASE:
                state["stages"][stage]["status"] = STATUS_DONE
                state["stages"][stage]["completed_at"] = _now()
            state["events"].append({"at": _now(), "event": "base_gate_passed"})
        _update(issue, root, mutate)
    return result


def editorial_gate(issue: str, root: Path | None = None) -> dict:
    """程序化质量闸门：结构、来源、重复、字段语义；不冒充编辑判断。"""
    root = _root(root)
    problems: list[str] = []
    base = bi.load(issue, root, enriched=True)
    allowed = {row["id"] for row in base["rows"]}
    merged: dict[str, dict] = {}
    for stage in ("new_works",) + STAGES_EDITORIAL + ("insights",):
        path = root / "out" / issue / "v2" / "answers" / f"{stage}-merged.json"
        if not path.exists():
            if stage == "insights" and kind_of_issue(issue) != "gplus":
                continue
            problems.append(f"{stage}: merged answer missing")
            continue
        merged[stage] = _read(path)

    provenances = {str(v.get("provenance") or "") for v in merged.values()}
    if "historical_reuse" in provenances:
        problems.append("provenance: historical_reuse cannot pass production gate")

    # 新作：程序候选必须经主编确认，标题/状态/来源都要站得住。
    work_answer = merged.get("new_works") or {}
    if work_answer.get("provenance") == "program":
        problems.append("works: unconfirmed program candidates")
    works = work_answer.get("works") or []
    titles: list[str] = []
    for work in works:
        title = str(work.get("title") or "").strip()
        if not title:
            problems.append("works: empty title")
            continue
        norm = _norm(title)
        if norm in titles:
            problems.append(f"works: duplicate title {title[:20]}")
        titles.append(norm)
        status = str(work.get("status") or "")
        if status not in ("announced", "released", "progress", "repromotion"):
            problems.append(f"works: invalid status {status}")
        ids = [str(i) for i in (work.get("item_ids") or work.get("source_ids") or [])]
        if not ids or any(i not in allowed for i in ids):
            problems.append(f"works: missing or invalid source for {title[:20]}")
        if title in NON_WORK_TITLES or any(re.search(p, title) for p in NON_WORK_TITLE_PATTERNS):
            problems.append(f"works: non-work entity as title {title[:20]}")
    if len(titles) >= 5 and sum(1 for t in titles if len(t) < 3) / len(titles) > 0.5:
        problems.append("works: too many generic short titles")

    # 今日要点：来源、去重、头条层级、机械候选列表。
    hl_answer = merged.get("highlights") or {}
    highlights = hl_answer.get("highlights") or []
    texts: list[str] = []
    for item in highlights:
        for key in (item.get("sources") or []) + (item.get("base_ids") or []):
            if str(key) not in allowed:
                problems.append(f"highlights: unknown source {key}")
        text = str(item.get("text") or "").strip()
        norm = _norm(text)
        if norm in texts:
            problems.append("highlights: duplicate event text")
        texts.append(norm)
    decision = str(hl_answer.get("decision") or "").strip()
    headline = str(hl_answer.get("headline") or "").strip()
    if not highlights and not decision:
        problems.append("highlights: empty selection needs a decision reason")
    if highlights and not headline and not any(k in decision for k in ("没有", "无", "未", "不设")):
        problems.append("highlights: no headline or explicit no-headline decision")
    if len(highlights) > 3 and not any(i.get("rank") for i in highlights):
        problems.append("highlights: no rank/主次标记")

    # 互动：以话题为单位，topic/participants/why 都不能在组装时丢。
    interactions = (merged.get("interactions") or {}).get("interactions") or []
    topics: list[str] = []
    repost_like = 0
    for item in interactions:
        topic = str(item.get("topic") or "").strip()
        why = str(item.get("why") or "").strip()
        if not topic or not str(item.get("text") or "").strip():
            problems.append("interactions: empty topic/text")
        if not (item.get("participants") or []):
            problems.append("interactions: no participants")
        if not why:
            problems.append("interactions: no why")
        norm = _norm(topic)
        if norm in topics:
            problems.append(f"interactions: duplicate topic {topic[:20]}")
        topics.append(norm)
        for key in item.get("sources") or []:
            if str(key) not in allowed:
                problems.append(f"interactions: unknown source {key}")
        if "转发" in str(item.get("text") or "") and not topic:
            repost_like += 1
    if interactions and repost_like / len(interactions) > 0.7:
        problems.append("interactions: mostly bare reposts")

    # Gplus：highlights 与 insights 是两个字段，不能互相顶替。
    if kind_of_issue(issue) == "gplus":
        insights = (merged.get("insights") or {}).get("insights") or []
        if not insights:
            problems.append("gplus: insights missing; highlights cannot substitute")
        insight_texts = [_norm(i.get("text")) for i in insights]
        if len(insight_texts) != len(set(insight_texts)):
            problems.append("gplus: duplicate insight text")

    # 跨栏目：同一事件不要在两个栏目完整重复。
    duplicate_events = 0
    for h in highlights:
        h_sources = frozenset(str(s) for s in (h.get("sources") or []))
        if not h_sources:
            continue
        for a in interactions:
            if frozenset(str(s) for s in (a.get("sources") or [])) != h_sources:
                continue
            if text_similarity(h.get("text"), a.get("text")) > 0.8:
                duplicate_events += 1
                break
    if duplicate_events:
        problems.append(f"cross_column: {duplicate_events} events repeated in highlights and interactions")

    detail_summaries = [str(r.get("summary") or "") for r in base["rows"] if r.get("summary")]
    dup_rate = duplicate_rate(highlights, detail_summaries)
    production_ready = not problems and not (provenances - {"", "model", "local_repair"})

    result = {
        "ok": not problems,
        "production_ready": production_ready,
        "problems": problems,
        "metrics": {
            "highlights": len(highlights),
            "works": len(works),
            "insights": len((merged.get("insights") or {}).get("insights") or []),
            "interactions": len(interactions),
            "cross_column_duplicate_rate": dup_rate,
            "duplicate_events": duplicate_events,
            "source_traceable": not any("unknown source" in p for p in problems),
            "provenances": sorted(provenances),
        },
    }
    _write(root / "out" / issue / "v2" / "gates" / "editorial.json", result)
    if result["ok"]:
        def mutate(state: dict) -> None:
            for stage in STAGES_EDITORIAL:
                state["stages"][stage]["status"] = STATUS_DONE
                state["stages"][stage]["completed_at"] = _now()
            state["events"].append({"at": _now(), "event": "editorial_gate_passed"})
        _update(issue, root, mutate)
    return result


def plan(issue: str, root: Path | None = None) -> dict:
    """生成调度清单。精选层只在基础层通过后出现，且带 depends_on。"""
    root = _root(root)
    init(issue, root)
    state = load(issue, root)
    units: list[dict] = []
    for stage in STAGES_BASE:
        stage_plan = prompts.build(issue, stage, root)
        for unit in stage_plan["units"]:
            units.append(
                {
                    **unit,
                    "depends_on": [],
                    "status": state["stages"][stage]["units"]
                    .get(unit["unit"], {})
                    .get("status", STATUS_PENDING),
                }
            )

    met, unmet = dependencies_met(issue, "highlights", root)
    editorial_blocked = not met
    if not editorial_blocked:
        for stage in STAGES_EDITORIAL:
            stage_plan = prompts.build(issue, stage, root)
            for unit in stage_plan["units"]:
                units.append(
                    {
                        **unit,
                        "depends_on": list(STAGE_DEPENDENCIES[stage]),
                        "status": state["stages"][stage]["units"]
                        .get(unit["unit"], {})
                        .get("status", STATUS_PENDING),
                    }
                )

    manifest = {
        "format": FORMAT_PLAN,
        "issue": issue,
        "kind": kind_of_issue(issue),
        "prompt_version": PROMPT_VERSION,
        "generated_at": _now(),
        "editorial_blocked": editorial_blocked,
        "blocked_by": unmet,
        "units": units,
        "counts": {
            "base_units": sum(1 for u in units if u["stage"] in STAGES_BASE),
            "editorial_units": sum(1 for u in units if u["stage"] in STAGES_EDITORIAL),
        },
    }
    _write(root / "out" / issue / "v2" / "dispatch.json", manifest)
    return manifest


def check(issue: str, root: Path | None = None) -> dict:
    """发布前的最终闸门：四个栏目全 done、两道 gate 通过。"""
    root = _root(root)
    state = load(issue, root)
    problems = []
    for stage, deps in STAGE_DEPENDENCIES.items():
        if state["stages"][stage]["status"] != STATUS_DONE:
            problems.append(f"{stage}: status={state['stages'][stage]['status']}")
        for dep in deps:
            if state["stages"][dep]["status"] != STATUS_DONE:
                problems.append(f"{stage}: dependency {dep} not done")
    for name in ("base", "editorial"):
        path = root / "out" / issue / "v2" / "gates" / f"{name}.json"
        if not path.exists():
            problems.append(f"{name} gate not passed")
            continue
        gate = _read(path)
        if not gate.get("ok"):
            problems.append(f"{name} gate not passed")
        if name == "editorial" and not gate.get("production_ready", True):
            problems.append("editorial gate not production_ready")
    return {"ok": not problems, "problems": problems, "state": state}


def status(issue: str, root: Path | None = None) -> str:
    state = load(issue, root)
    lines = [f"{issue} ({state['kind']}) prompt_version={state['prompt_version']}"]
    for stage in STAGE_DEPENDENCIES:
        info = state["stages"][stage]
        lines.append(f"  {stage:<12} {info['status']:<12} {len(info['units'])} units")
    pub = state["publish"]
    lines.append(f"  publish       {pub['status']:<12} issue={pub.get('issue')}")
    return "\n".join(lines)


def local_repair(
    issue: str,
    section: str,
    answer: dict,
    root: Path | None = None,
    *,
    provenance: str = "local_repair",
) -> dict:
    """只替换一个栏目，不 reset、不重跑其它已通过的栏目。"""
    if section not in ("new_works", "highlights", "insights", "interactions"):
        raise ValueError(f"unknown repair section: {section}")
    if provenance not in ("model", "local_repair"):
        raise ValueError(f"历史复用不能用于局部修复: {provenance}")
    root = _root(root)
    path = root / "out" / issue / "v2" / "answers" / f"{section}-merged.json"
    payload = dict(answer)
    payload["provenance"] = provenance
    _write(path, payload)
    if section in STAGES_EDITORIAL:
        _update(issue, root, lambda state: state["events"].append(
            {"at": _now(), "event": "local_repair", "section": section,
             "provenance": provenance}
        ))
    return payload


def mark_published(
    issue: str,
    published_issue: str | None = None,
    root: Path | None = None,
    **extra: Any,
) -> dict:
    """独立发布状态：声优发布成功后即使后续版别失败也不回滚这里。"""
    root = _root(root)

    def mutate(state: dict) -> None:
        state["publish"].update(
            {
                "status": STATUS_DONE,
                "published_at": _now(),
                "issue": published_issue or issue,
                **extra,
            }
        )
        state["events"].append({"at": _now(), "event": "published", "issue": published_issue})

    return _update(issue, root, mutate)
