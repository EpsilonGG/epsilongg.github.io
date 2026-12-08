"""受控并发批次清单（不调模型、不改答案）。

V2 CLI 本身是确定性的文件操作；真正的模型调用由自动化里的 Agent 完成。
这个模块把 `dispatch.json` 里相互独立的单元切成批次，默认每批 3 个：
- 已成功且答案文件仍在的单元不再重复派发；
- 每批内的单元无依赖，可并行；批次之间串行；
- `merge` 必须在所有必需单元完成后执行（现有 `prompts.merge_answers` 已保证）。

并发数不是越大越好：12-07 开场出现过 429，且敏感题面需要单元级拒答恢复。
"""
from __future__ import annotations

import json
from pathlib import Path

from . import prompts, stages

DEFAULT_MAX_CONCURRENCY = 3
FORMAT = "epsilongg.v2.batches/1"


def _root(root: Path | None = None) -> Path:
    return root or Path(__file__).resolve().parents[2]


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8", newline="\n",
    )


def build(issue: str, root: Path | None = None, *, max_concurrency: int = DEFAULT_MAX_CONCURRENCY) -> dict:
    root = _root(root)
    max_concurrency = max(1, int(max_concurrency))
    v2 = root / "out" / issue / "v2"
    dispatch_path = v2 / "dispatch.json"
    if not dispatch_path.exists():
        raise FileNotFoundError(dispatch_path)
    dispatch = json.loads(dispatch_path.read_text(encoding="utf-8"))
    state = stages.load(issue, root)

    base_units: list[dict] = []
    skipped: list[dict] = []
    for unit in dispatch.get("units") or []:
        stage, name = unit.get("stage"), unit.get("unit")
        if not stage or not name:
            continue
        answer = prompts.answer_path(issue, stage, name, root)
        done = (
            state["stages"][stage]["units"].get(name, {}).get("status") == stages.STATUS_DONE
            and answer.is_file()
        )
        record = {
            "stage": stage,
            "unit": name,
            "prompt": unit.get("prompt", ""),
            "payload": unit.get("payload", ""),
            "answer": str(answer.relative_to(root)).replace("\\", "/"),
            "depends_on": unit.get("depends_on") or [],
            "bytes": unit.get("bytes", 0),
        }
        (skipped if done else base_units).append(record)

    # 基础层先跑；主编单元只有在 base gate 之后才由新的 plan 写入 dispatch。
    order = {"detailed": 0, "new_works": 1, "highlights": 2, "insights": 2, "interactions": 2}
    base_units.sort(key=lambda u: (order.get(u["stage"], 9), u["unit"]))
    chunks = [
        base_units[i:i + max_concurrency]
        for i in range(0, len(base_units), max_concurrency)
    ]
    batches = [
        {
            "index": i + 1,
            "units": chunk,
            "max_concurrency": max_concurrency,
            "unit_timeout_s": 900,
            "retry_limit": 1,
        }
        for i, chunk in enumerate(chunks)
    ]
    payload = {
        "format": FORMAT,
        "issue": issue,
        "max_concurrency": max_concurrency,
        "total_units": len(base_units),
        "skipped_done": skipped,
        "batches": batches,
        "merge_after": {
            stage: f"python scripts/daily_v2.py merge {issue} {stage}"
            for stage in sorted({u["stage"] for u in base_units})
        },
        "notes": [
            "同一批次可并行派发；批次之间必须串行等待。",
            "每个单元完成后调用 v2 call 记录真实耗时，失败单元调用 v2 refuse/mark 单独恢复。",
            "merge 必须等该 stage 所有必需单元完成；已成功单元不得重跑。",
        ],
    }
    path = v2 / "batches.json"
    _write(path, payload)
    return payload
