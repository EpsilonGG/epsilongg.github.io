"""每期日报的阶段级性能记录与跨期对比（performance.json）。

模型服务耗时无法从 V2 CLI 内部获得，记录源分为两类：
- `instrumented`：自动化在每步显式上报；
- `observed_timeline`：从会话/提交时间线回填（如 2026-12-07 基准）。
字段缺失一律写 null，不用 0 冒充「已测量」。
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _duration(start: str, end: str) -> int:
    fmt = "%Y-%m-%dT%H:%M:%S%z"
    return int((datetime.strptime(end, fmt) - datetime.strptime(start, fmt)).total_seconds())


def build_record(
    issue_id: str,
    *,
    start_time: str,
    end_time: str,
    stage_durations: dict[str, int],
    model_calls: int | None = None,
    token_usage: dict | None = None,
    concurrency: int | None = None,
    retry_count: int = 0,
    failure_count: int = 0,
    validation_duration: int | None = None,
    publish_duration: int | None = None,
    deployment_duration: int | None = None,
    image_render_duration: int | None = None,
    source: str = "observed_timeline",
    notes: list[str] | None = None,
) -> dict:
    total = _duration(start_time, end_time)
    return {
        "issue_id": issue_id,
        "start_time": start_time,
        "end_time": end_time,
        "total_duration_s": total,
        "stage_durations_s": dict(sorted(stage_durations.items())),
        "stage_sum_s": sum(stage_durations.values()),
        "model_calls": model_calls,
        "token_usage": token_usage,
        "concurrency": concurrency,
        "retry_count": retry_count,
        "failure_count": failure_count,
        "validation_duration_s": validation_duration,
        "publish_duration_s": publish_duration,
        "deployment_duration_s": deployment_duration,
        "image_render_duration_s": image_render_duration,
        "source": source,
        "notes": notes or [],
    }


def summarize(records: list[dict]) -> dict:
    by_kind: dict[str, list[int]] = {}
    for record in records:
        if record["issue_id"].startswith("run-"):
            continue
        kind = "gplus" if record["issue_id"].endswith("-gp") else (
            "galgame" if record["issue_id"].endswith("-g") else "voice")
        by_kind.setdefault(kind, []).append(record["total_duration_s"])
    return {
        "runs": sum(len(v) for v in by_kind.values()),
        "total_duration_s": sum(r["total_duration_s"] for r in records),
        "by_kind": {k: {"runs": len(v), "avg_duration_s": round(sum(v) / len(v))}
                    for k, v in sorted(by_kind.items())},
    }


def write(payload: dict, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8", newline="\n",
    )
    return path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="读取 performance.json 并打印摘要")
    ap.add_argument("path", type=Path, nargs="?", default=ROOT / "performance.json")
    args = ap.parse_args(argv)
    payload = json.loads(args.path.read_text(encoding="utf-8"))
    records = payload["records"] if isinstance(payload, dict) and "records" in payload else [payload]
    summary = summarize(records)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
