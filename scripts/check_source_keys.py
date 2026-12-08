#!/usr/bin/env python3
"""CI 等价的 source key 完整性检查：只认版本化切片，不读本地 out/ 兜底。

用法：
    python scripts/check_source_keys.py
    python scripts/check_source_keys.py --json out/source-key-check.json
    python scripts/check_source_keys.py --issues 261207 261207-g

退出码：0 = unresolved 0；1 = 有 unresolved；2 = 没有切片（拒绝把「无数据」当通过）。
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import daily_clauses as dc  # noqa: E402


def check(root: Path = dc.ROOT, issues: list[str] | None = None) -> dict:
    root = Path(root)
    xreader = dc.paths_for(root)["xreader"]
    slice_files = sorted(xreader.glob("*/*.jsonl")) if xreader.is_dir() else []
    if not slice_files:
        return {
            "ok": False,
            "slice_files": 0,
            "keys": 0,
            "unresolved": [],
            "by_issue": {},
            "error": "no versioned slices; refusing to pass",
        }
    selected = issues if issues is not None else dc.list_issues(root)
    mapping = dc.collect_keys(selected, root)
    resolver = dc.SourceResolver(mapping.keys(), root=root, include_generate=False)
    unresolved = [key for key in mapping if not resolver.get(key)["url"]]
    by_issue = Counter(issue for key in unresolved for issue in mapping[key])
    return {
        "ok": not unresolved,
        "slice_files": len(slice_files),
        "keys": len(mapping),
        "unresolved": sorted(unresolved),
        "by_issue": dict(sorted(by_issue.items())),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="严格检查日报引用的 source key（无 out 兜底）")
    ap.add_argument("--root", type=Path, default=dc.ROOT)
    ap.add_argument("--issues", nargs="*", default=None)
    ap.add_argument("--json", type=Path, default=None, help="把完整结果写成 JSON")
    args = ap.parse_args(argv)

    result = check(args.root, args.issues)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    print(
        f"source keys: {result['keys']} / slices: {result['slice_files']} / "
        f"unresolved: {len(result['unresolved'])}"
    )
    if result["by_issue"]:
        print("by issue: " + ", ".join(f"{k} {v}" for k, v in result["by_issue"].items()))
    if result.get("error"):
        print(result["error"], file=sys.stderr)
    elif result["unresolved"]:
        print("first 20 unresolved: " + ", ".join(result["unresolved"][:20]), file=sys.stderr)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
