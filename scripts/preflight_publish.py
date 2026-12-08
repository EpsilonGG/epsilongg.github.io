#!/usr/bin/env python3
"""发布前只读预检：一次列出全部硬性规则错误，不写正式报告、不绕过 publisher。

Gplus 直接复用 `gplus_publish.check()` 的同一套谓词，避免规则漂移；
声优/Galgame 复用 publisher 已有的必需字段规则，并前置两处原本只在提示词里的
约束（转发归因、叙述不写 @handle）。publisher 仍是最终权威。

用法：
    python scripts/preflight_publish.py 261207
    python scripts/preflight_publish.py 261207-gp --gplus-id Gplus_021
    python scripts/preflight_publish.py 261207-gp --gplus-id Gplus_021 --json out/preflight.json

退出码：0 = 无错误；1 = 有错误（全部列出）；2 = 候选文件缺失。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import daily_clauses as dc  # noqa: E402
import gplus_publish  # noqa: E402

ROOT = gplus_publish.ROOT
HANDLE_RE = re.compile(r"@[A-Za-z0-9_]+")
FORWARD_RE = re.compile(r"转发|引用")


def candidate_path(issue: str, gplus_id: str | None) -> Path:
    if gplus_id:
        return gplus_publish.DRAFTS / f"{gplus_id}.json"
    # V2 answer/all.json 还没有 issue/status；判卷后的 out/<issue>/report.json
    # 才是 publisher 真正要写的候选，优先检查它。
    draft = ROOT / "out" / issue / "report.json"
    return draft if draft.exists() else ROOT / "out" / issue / "answer" / "all.json"


def check_gplus(report: dict) -> list[str]:
    roster = {
        str(a["handle"]).lower()
        for a in json.loads((ROOT / "src/config/gplus-roster.json").read_text(encoding="utf-8"))["accounts"]
    }
    return gplus_publish.check(
        report, gplus_publish.load_sources(), roster, gplus_publish.load_author_names()
    )


def check_generic(report: dict, root: Path = ROOT) -> list[str]:
    """声优/Galgame 的通用硬规则 + 生成阶段应前置的两条约束。"""
    errors: list[str] = []
    issue = report.get("issue") or {}
    if not issue.get("id"):
        errors.append("missing issue.id")
    if issue.get("status") != "confirmed":
        errors.append(f"status must be confirmed (got {issue.get('status')!r})")
    claims = [
        (f"highlights[{i}]", c)
        for i, c in enumerate(report.get("highlights") or [])
    ] + [
        (f"interactions[{i}]", c)
        for i, c in enumerate(report.get("interactions") or [])
    ]
    for where, claim in claims:
        if not str(claim.get("text") or "").strip():
            errors.append(f"{where}: empty text")
        if not claim.get("sources"):
            errors.append(f"{where}: no sources")
    for i, person in enumerate(report.get("people") or []):
        if not str(person.get("handle") or "").strip():
            errors.append(f"people[{i}]: empty handle")
        if not str(person.get("summary") or "").strip():
            errors.append(f"people[{i}]: empty summary")

    source_keys = {
        key
        for _where, claim in claims
        for key in (claim.get("sources") or [])
        if isinstance(key, str)
    } | {
        key
        for person in report.get("people") or []
        for key in (person.get("sources") or [])
        if isinstance(key, str)
    }
    resolver = dc.SourceResolver(source_keys, root=root, include_generate=False)

    def amplified(key: str) -> bool:
        rec = resolver.get(key)
        return bool(rec.get("is_retweet")) and str(rec.get("author_username") or "").lower() != str(
            rec.get("account") or ""
        ).lower()

    for where, claim in claims:
        keys = [k for k in (claim.get("sources") or []) if isinstance(k, str)]
        for key in keys:
            if not resolver.get(key)["url"]:
                errors.append(f"{where}: unresolved source {key}")
        if any(amplified(k) for k in keys) and not FORWARD_RE.search(str(claim.get("text") or "")):
            errors.append(f"{where}: repost source needs 转发/引用 wording")

    for i, person in enumerate(report.get("people") or []):
        keys = [k for k in (person.get("sources") or []) if isinstance(k, str)]
        for key in keys:
            if not resolver.get(key)["url"]:
                errors.append(f"people[{i}]: unresolved source {key}")
        if any(amplified(k) for k in keys) and not FORWARD_RE.search(str(person.get("summary") or "")):
            errors.append(f"people[{i}]: repost source needs 转发/引用 wording in summary")

    narrative = [str(report.get("description") or "")]
    narrative += [str(c.get("text") or "") for _w, c in claims]
    narrative += [str(c.get("text") or "") for c in report.get("insights") or []]
    narrative += [str(p.get("summary") or "") for p in report.get("people") or []]
    for text in narrative:
        if HANDLE_RE.search(text):
            errors.append(f"@handle in narrative: {text[:60]}")
    return errors


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="发布前一次性列出全部硬性规则错误")
    ap.add_argument("issue")
    ap.add_argument("--gplus-id", default=None)
    ap.add_argument("--json", type=Path, default=None)
    args = ap.parse_args(argv)

    path = candidate_path(args.issue, args.gplus_id)
    if not path.exists():
        print(f"missing candidate: {path}", file=sys.stderr)
        return 2
    report = json.loads(path.read_text(encoding="utf-8"))
    errors = check_gplus(report) if args.gplus_id else check_generic(report)
    result = {
        "issue": args.issue,
        "candidate": str(path.relative_to(ROOT)),
        "ok": not errors,
        "errors": errors,
    }
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8", newline="\n",
        )
    print(f"{path.relative_to(ROOT)}: {'OK' if not errors else f'FAIL ({len(errors)} errors)'}")
    for error in errors:
        print(f"  - {error}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
