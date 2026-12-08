r"""Publish Gplus drafts (out/gplus/reports/Gplus_XXX.json) into data/daily/ as YYMMDD-gp.

Checks before writing:
  * issue.id matches the directory name
  * status is confirmed
  * every source key resolves to a real fetched tweet in data/xreader/gplus/
  * every people[].handle is in the list 1-1 roster
  * people rows whose sources are retweets of somebody else say 「转发了某人…」
    (retweet-only accounts stay in people, but the original author must be named)
  * claims whose sources include a repost say 「转发」/「引用」
  * no @handle appears inside narrative text

Usage:
    python scripts/gplus_publish.py --issue Gplus_001
    python scripts/gplus_publish.py --all
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import account_names  # noqa: E402  (scripts/ 在 sys.path 上)

ROOT = Path(__file__).resolve().parents[1]
DRAFTS = ROOT / "out" / "gplus" / "reports"
DEST = ROOT / "data" / "daily"
AUTHOR_NAMES = ROOT / "data" / "gplus-author-names.json"


def load_author_names() -> dict[str, str]:
    if not AUTHOR_NAMES.exists():
        return {}
    try:
        data = json.loads(AUTHOR_NAMES.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return {str(k).lower(): str(v).strip() for k, v in data.items() if v}


def load_sources() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for f in (ROOT / "data" / "xreader" / "gplus").glob("*.jsonl"):
        for line in f.open(encoding="utf-8"):
            try:
                item = json.loads(line)
            except Exception:
                continue
            key = f"x:{item.get('item_id')}"
            out[key] = item
    return out


def author_of(item: dict) -> str:
    """真正写这条推文的人，不是抓到它的时间线主人。"""
    return str(item.get("publisher") or "").lower()


def check(report: dict, sources: dict[str, dict], roster: set[str], names: dict[str, str] | None = None) -> list[str]:
    errors: list[str] = []
    names = names or {}
    issue_id = str(((report.get("issue") or {}).get("id")) or "")
    if not re.fullmatch(r"Gplus_\d{3,}", issue_id):
        errors.append(f"bad draft issue.id {issue_id!r}")
    start = str(((report.get("issue") or {}).get("window") or {}).get("start") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T00:00:00\+09:00", start):
        errors.append(f"bad window.start {start!r}; need JST midnight")
    if (report.get("issue") or {}).get("status") != "confirmed":
        errors.append("status must be confirmed")
    claims = report.get("highlights", []) + report.get("insights", []) + report.get("interactions", [])
    for claim in claims:
        attached = []
        for key in claim.get("sources", []):
            if key not in sources:
                errors.append(f"unresolved source {key} in claim")
                continue
            attached.append(sources[key])
        # 261127-gp 的浅生詠：三条来源全是别人写的转发，稿子却写成她本人出演/促销。
        # 自己转自己的推（author == account）不算错配，不要求改措辞。
        amplified = any(
            (s.get("metadata") or {}).get("is_retweet")
            and author_of(s) != str((s.get("metadata") or {}).get("account") or "").lower()
            for s in attached
        )
        if amplified:
            text = str(claim.get("text") or "")
            if not re.search(r"转发|引用", text):
                errors.append(f"repost source needs 转发/引用 wording: {text[:48]}")
    for person in report.get("people", []):
        h = str(person.get("handle", "")).lower()
        if h not in roster:
            errors.append(f"handle not in roster: {h}")
        attached = []
        for key in person.get("sources", []):
            if key not in sources:
                errors.append(f"unresolved source {key} in {h}")
                continue
            attached.append(sources[key])
        # 只有转发的账号也要留在 people 里，但不能把原作者的话写成自己的。
        # 这类行的 summary 必须写「转发了<原作者显示名>的<内容>」，并挂转发 [id]。
        forwarded = [
            item for item in attached
            if (item.get("metadata") or {}).get("is_retweet") and author_of(item) != h
        ]
        if forwarded:
            summary = str(person.get("summary") or "")
            if not re.search(r"转发|引用", summary):
                errors.append(f"{h}: repost sources need 转发/引用 wording in people summary: {summary[:48]}")
            # 2026-12-08：旧代码只在「整行都是转发」时查点名，261207-gp 的
            # people[54] 混了 1 条本人原创 + 9 条转发，于是整行跳过检查，
            # summary 里 9 次裸 handle 全部漏过。有转发就必须点原作者。
            labels: set[str] = set()
            for item in forwarded:
                author = author_of(item)
                raw = (
                    names.get(author, "")
                    or str((item.get("metadata") or {}).get("author_name") or "").strip()
                )
                label = account_names.normalize_display_name(raw) or raw or author
                if not label:
                    continue
                labels.add(label)
                if label != author:
                    # fxtwitter 的名字常带「＠接稿中」「 配信版」等尾巴；短名也算点名。
                    labels.add(re.split(r"[\s＠@]", label)[0])
            labels.discard("")
            # 只有确实拿不到显示名时才允许裸 handle 兜底（名单外作者尚未缓存）。
            if labels and not any(label and label in summary for label in labels):
                errors.append(f"{h}: repost sources must name the original author by display name: {sorted(labels)}")

    narrative = [report.get("description", "")]
    for claim in report.get("highlights", []) + report.get("insights", []) + report.get("interactions", []):
        narrative.append(claim.get("text", ""))
    narrative.extend(p.get("summary", "") for p in report.get("people", []))
    for text in narrative:
        if re.search(r"@[A-Za-z0-9_]+", text or ""):
            errors.append(f"@handle in narrative: {(text or '')[:60]}")

    # 裸 handle 检查：只看本期实际挂到来源上的 handle，不拿全库 1443 个名字
    # 去正文里瞎匹配；@handle 已由上面的规则拦下，这里只管「kisaragiyu」这种。
    # 只有在确实查得到**不同**的显示名时才报错；名单外且没有缓存名字的账号
    # 无法自动点名，不把这种客观缺数据的情况算成稿件违规。
    known_names = account_names.load_author_names(ROOT)
    known_names.update(account_names.load_roster_names("gplus", ROOT))
    known_names.update(names)
    used_keys = set()
    for claim in report.get("highlights", []) + report.get("insights", []) + report.get("interactions", []):
        used_keys.update(str(k) for k in claim.get("sources", []))
    for person in report.get("people", []):
        used_keys.update(str(k) for k in person.get("sources", []))
    used_handles: set[str] = set()
    for key in used_keys:
        item = sources.get(key) or {}
        md = item.get("metadata") or {}
        for value in (item.get("publisher"), md.get("account"), md.get("quoted_author")):
            if value:
                used_handles.add(str(value).lower().lstrip("@"))
    for handle in sorted(used_handles, key=len, reverse=True):
        if not re.fullmatch(r"[A-Za-z0-9_]{4,20}", handle) or handle.isdigit():
            continue
        label = account_names.normalize_display_name(known_names.get(handle, ""))
        if not label or label.lower() == handle.lower():
            continue  # 没有比 handle 更好的显示名，不算违规
        pattern = re.compile(
            r"(?<![A-Za-z0-9_@/])" + re.escape(handle) + r"(?![A-Za-z0-9_])", re.I
        )
        for text in narrative:
            if pattern.search(text or ""):
                errors.append(f"bare handle in narrative ({handle}): {(text or '')[:60]}")
                break
    if report.get("works"):
        errors.append("works must be empty for Gplus")
    return errors


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Publish Gplus drafts")
    ap.add_argument("--issue", default=None)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--check-only", action="store_true")
    args = ap.parse_args(argv)

    roster = {a["handle"].lower() for a in json.loads((ROOT / "src/config/gplus-roster.json").read_text(encoding="utf-8"))["accounts"]}
    names = load_author_names()
    sources = load_sources()
    files = sorted(DRAFTS.glob("Gplus_*.json")) if args.all else [DRAFTS / f"{args.issue}.json"]
    failed = False
    for f in files:
        if not f.exists():
            print(f"missing draft: {f}")
            failed = True
            continue
        report = json.loads(f.read_text(encoding="utf-8"))
        errors = check(report, sources, roster, names)
        issue_id = report["issue"]["id"]
        if errors:
            failed = True
            # 2026-12-07 三轮返工的直接原因：这里只印前 12 条，23+16 条错误
            # 被迫分批发现。publisher 检查能力不变，但一次列全。
            print(f"{issue_id}: FAIL ({len(errors)} errors)")
            for e in errors:
                print(f"  - {e}")
            continue
        print(f"{issue_id}: OK  highlights={len(report['highlights'])} people={len(report['people'])} sources={len(sources)}")
        if not args.check_only:
            from datetime import date
            start = report["issue"]["window"]["start"]
            # 期号按 JST 覆盖日：window.start 的日期就是那一天
            d = date.fromisoformat(start[:10])
            daily_id = d.strftime("%y%m%d") + "-gp"
            published = dict(report["issue"])
            published["id"] = daily_id
            # Zod 的 dailyReports schema 会给这两个字段填默认值；出口必须与正本
            # 逐字节相同（`check:daily` 盯着），所以发布时就写进正本，不留缺省。
            counts = dict(report["counts"])
            counts.setdefault("late", 0)
            counts.setdefault("skipped_duplicate", 0)
            # 字段顺序必须与 Zod 出口一致（`categories` 在 `works` 之后、`accounts` 之前），
            # 否则 `check:daily` 判「出口与正本不是逐字节相同」。
            payload = {}
            for key, value in report.items():
                payload[key] = value
                if key == "works":
                    payload["categories"] = report.get("categories") or []
            payload.setdefault("categories", [])
            payload["issue"] = published
            payload["counts"] = counts
            target = DEST / daily_id / "report.json"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
            print(f"  wrote {target.relative_to(ROOT)}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
