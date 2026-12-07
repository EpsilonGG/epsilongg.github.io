"""声优最高优先级与独立发布机制。

强制规则（用户 2026-12-07 裁决）：
    抓取完成 -> 声优完整生产 -> 声优立即发布 -> Galgame/Gplus -> 汇总

这里把规则写成可检查的清单，而不是只写在 Prompt 里：
* 每个版别独立记录 内容生产 / 校验 / 定稿 / 长图 / 发布 / 发布结果 六个状态；
* 声优的 publish 门在 Galgame 的第一个生产门之前；
* 声优发布成功后，后续版别失败不得回滚或重发声优；
* 声优发布失败时只恢复发布环节，已经完成的四个栏目不重新生成。
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import kind_of_issue

PHASE_KEYS = (
    "content",      # 四个栏目生产完成
    "validation",   # base_gate + editorial_gate + check
    "finalize",     # assemble + apply + confirm
    "image",        # 长图
    "publish",      # 落正本 + 推送
    "result",       # 发布结果与时间
)

RECOVERY = {
    "voice": (
        "发布失败只重跑 finalize/image/publish，四个栏目不重新生成；"
        "发布成功后无论如何都不再重发。"
    ),
    "galgame": "独立于声优；失败只影响本版别，不回滚声优。",
    "gplus": "独立于声优；失败只影响本版别，不回滚声优或 Galgame。",
}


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


def build(
    date: str,
    issues: dict[str, str],
    root: Path | None = None,
) -> dict:
    """issues: {"voice": "261206", "galgame": "261206-g", "gplus": "Gplus_020"}"""
    root = _root(root)
    order = ["voice", "galgame", "gplus"]
    phases = []
    for index, kind in enumerate(order):
        issue = issues.get(kind)
        if not issue:
            continue
        phases.append(
            {
                "order": index,
                "kind": kind,
                "issue": issue,
                "detected_kind": kind_of_issue(issue),
                "gates": [
                    {"key": key, "status": "pending", "at": None} for key in PHASE_KEYS
                ],
                "may_start_after": (
                    [{"kind": "voice", "gate": "publish", "status": "done"}]
                    if kind != "voice"
                    else []
                ),
                "recovery": RECOVERY[kind],
            }
        )
    manifest = {
        "format": "epsilongg.v2.priority/1",
        "date": date,
        "created_at": _now(),
        "rule": "fetch -> voice(full+publish) -> galgame/gplus -> summary",
        "phases": phases,
        "notes": [
            "声优不得等待 Galgame 或 Gplus 的任何模型调用。",
            "不影响声优的准备工作可并行，但不得占用声优关键模型调用资源。",
            "三个版别独立记录状态；已发布版别不因其它版别失败而重发。",
        ],
    }
    path = root / "out" / f"v2-run-{date}" / "priority.json"
    _write(path, manifest)
    return manifest


def check(manifest: dict) -> list[str]:
    """检查调度清单是否真的遵守声优优先。"""
    problems: list[str] = []
    phases = sorted(manifest.get("phases") or [], key=lambda p: p["order"])
    if not phases:
        return ["no phases"]
    first = phases[0]
    if first.get("kind") != "voice":
        problems.append("first phase is not voice")
    for phase in phases[1:]:
        blockers = phase.get("may_start_after") or []
        if not any(b.get("kind") == "voice" and b.get("gate") == "publish" for b in blockers):
            problems.append(f"{phase.get('kind')}: missing voice publish blocker")
    for phase in phases:
        keys = [g["key"] for g in phase.get("gates") or []]
        if keys != list(PHASE_KEYS):
            problems.append(f"{phase.get('kind')}: gate keys {keys} != {list(PHASE_KEYS)}")
    return problems


def mark_gate(
    date: str,
    kind: str,
    gate: str,
    status: str = "done",
    root: Path | None = None,
) -> dict:
    root = _root(root)
    path = root / "out" / f"v2-run-{date}" / "priority.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    for phase in manifest["phases"]:
        if phase["kind"] != kind:
            continue
        for item in phase["gates"]:
            if item["key"] == gate:
                item["status"] = status
                item["at"] = _now()
        # 只有声优自己的 publish 门完成，才能解锁后续版别；声优的 content
        # 等门完成不应提前解锁。
        if kind == "voice" and gate == "publish":
            for other in manifest["phases"]:
                if other["kind"] == "voice":
                    continue
                for blocker in other.get("may_start_after") or []:
                    if blocker.get("kind") == "voice" and blocker.get("gate") == "publish":
                        blocker["status"] = "done"
    manifest["updated_at"] = _now()
    _write(path, manifest)
    return manifest


def can_start(manifest: dict, kind: str) -> tuple[bool, list[str]]:
    phase = next((p for p in manifest["phases"] if p["kind"] == kind), None)
    if phase is None:
        return False, [f"{kind}: not in manifest"]
    blockers = []
    for item in phase.get("may_start_after") or []:
        source = next(
            (p for p in manifest["phases"] if p["kind"] == item["kind"]), None
        )
        if source is None:
            blockers.append(f"{item['kind']}: phase missing")
            continue
        gate = next((g for g in source["gates"] if g["key"] == item["gate"]), None)
        if not gate or gate["status"] != "done":
            blockers.append(f"{item['kind']}.{item['gate']}={gate['status'] if gate else 'missing'}")
    return (not blockers), blockers


def automation_excerpt() -> str:
    """给自动化 Prompt 用的优先级段落，可原样复制。"""
    return """\
优先级（强制）：第 0 步抓取完成 -> 声优日报完整生产（详细 -> 新作 -> 要点 -> 互动
-> 统一校验 -> 定稿 -> 长图 -> 发布推送）-> 声优发布成功后才启动 Galgame 与 Gplus。
声优不得等待其它版别；其它版别不得占用声优关键模型调用资源。
三版别各自独立记录内容/校验/定稿/长图/发布/结果六个状态。
声优发布成功后，Galgame 或 Gplus 失败也不得重发声优；
声优发布失败仅恢复发布环节，四个栏目不重新生成。
"""
