"""切片留存守卫：删除/重写前先确认历史日报的 source key 不会悬空。

根因回顾（2026-12-01/03/05/07 反复出现）：`xreader_slice.py` 按 40 天窗口
直接重写整日切片、删掉窗口外文件；已发布日报仍引用这些 key。CI 没有
`out/*.generate.json` 兜底，于是 Script tests 失败，本地却常常假通过。

这里只做两件事，不修改任何正式报告：
1. `protected_files()`：模拟删掉候选文件，找出会新增 unresolved 的文件；
2. `merge_referenced()`：重写某一天时，把仍被引用、但新库里已没有的旧行保留下来。

判定口径与 `check_source_keys.py` 一致：只认 `data/xreader/**/*.jsonl`。
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import daily_clauses as dc  # noqa: E402


def record_key(record: dict) -> str:
    """把 voice/galgame 的 identity_key 与 gplus 的 item_id 归一到报告的 `x:` 口径。"""
    raw = str(record.get("identity_key") or record.get("item_id") or "")
    if not raw:
        return ""
    return raw if raw.startswith("x:") else f"x:{raw}"


def keys_in_lines(lines: list[str]) -> set[str]:
    keys: set[str] = set()
    for line in lines:
        if not line.strip():
            continue
        try:
            key = record_key(json.loads(line))
        except json.JSONDecodeError:
            continue
        if key:
            keys.add(key)
    return keys


def read_lines(path: Path) -> list[str]:
    """按 \n 切分，不能 splitlines()——推文本身可能含 U+2028。"""
    if not path.exists():
        return []
    return [line for line in path.read_text(encoding="utf-8").split("\n") if line.strip()]


def referenced_keys(root: Path = dc.ROOT) -> set[str]:
    return set(dc.collect_keys(dc.list_issues(root), root).keys())


def _slice_files(dest_root: Path) -> list[Path]:
    return sorted(p for p in dest_root.glob("*/*.jsonl") if p.is_file())


def _available_keys(dest_root: Path, excluded: set[Path]) -> dict[str, set[Path]]:
    found: dict[str, set[Path]] = {}
    for path in _slice_files(dest_root):
        resolved = path.resolve()
        if resolved in excluded:
            continue
        for key in keys_in_lines(read_lines(path)):
            found.setdefault(key, set()).add(resolved)
    return found


def protected_files(dest_root: Path, candidates: list[Path], root: Path = dc.ROOT) -> list[Path]:
    """返回不能删的候选文件（删掉会让某个已引用 key 变成 unresolved）。

    `dest_root` 是 `data/xreader`；`root` 是仓库根，用来读 `data/daily/**/report.json`。
    已经悬空的 key 不算「新增破坏」，避免守卫被历史欠账永久卡住。
    """
    if not candidates:
        return []
    needed = referenced_keys(root)
    if not needed:
        return []
    before = _available_keys(dest_root, set())
    already_broken = {key for key in needed if not before.get(key)}
    after = _available_keys(dest_root, {p.resolve() for p in candidates})
    # 统一用 resolve 后的路径比较，避免调用方传相对路径。
    after_paths = {p.resolve() for p in _slice_files(dest_root)} - {p.resolve() for p in candidates}
    protected: list[Path] = []
    for path in candidates:
        lines = read_lines(path)
        at_risk = keys_in_lines(lines) & needed - already_broken
        if not at_risk:
            continue
        if any(not (after.get(key, set()) & after_paths) for key in at_risk):
            protected.append(path)
    return protected


def merge_referenced(
    path: Path,
    bucket: dict[str, tuple[str, str]],
    needed: set[str],
) -> dict[str, tuple[str, str]]:
    """重写 day 文件前，保留旧文件里仍被引用且新库没有的行。

    `bucket` 的 shape 与 `xreader_slice.collect()` 一致：`{key: (published_at, raw_line)}`。
    不改正式报告；只让切片少丢数据。
    """
    if not path.exists() or not needed:
        return bucket
    merged = dict(bucket)
    for line in read_lines(path):
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        key = record_key(record)
        if key not in needed or key in merged:
            continue
        at = str(record.get("published_at") or "")
        try:
            datetime.fromisoformat(at)
        except ValueError:
            at = ""
        merged[key] = (at, line)
    return merged
