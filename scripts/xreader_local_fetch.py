#!/usr/bin/env python3
r"""抓取失败后的本机 X-Reader 兜底（不依赖 GitHub Actions dispatch）。

背景：2026-12-01/02 dispatch 拿 403、12-07 23:12 连接中断，手工兜底是
`out/xreader-local/repo` + venv，账号表拆 8 片并行 `main.py --json --no-rss
--no-youtube`，再把 `runs/*/items/x.jsonl` 去重并进 `.xreader/data*/items/`。
那次手工流程成功出完三期，但一直没脚本化；本模块把它变成一条可测命令。

只在远端抓取**明确失败后**调用；成功抓取不重复跑。正式 `data/daily/**`、
`data/xreader/**` 与任何 report.json 都不碰，只写 `.xreader/data*/items/x.jsonl`
（抓取侧的原始条目库，和远端 workflow 写的是同一处）。

用法：
    python scripts/xreader_local_fetch.py --kind both
    python scripts/xreader_local_fetch.py --kind voice --shards 8 --dry-run
    python scripts/xreader_local_fetch.py --kind both --skip-sync --account-limit 2

退出码：0 成功并写出新条目；1 抓取或合并失败；2 本地环境缺失。
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REPO = ROOT / "out" / "xreader-local" / "repo"
DEFAULT_XREADER = ROOT / ".xreader"
DEFAULT_PROXY = "http://127.0.0.1:7897"

KINDS = {
    "voice": {
        "accounts": "accounts.yaml",
        "config": "config/config.yaml",
        "data": "data",
    },
    "galgame": {
        "accounts": "accounts.galgame.yaml",
        "config": "config/config.galgame.yaml",
        "data": "data-galgame",
    },
}


def venv_python(repo: Path) -> Path:
    venv = repo.parent / "venv"
    return venv / "Scripts" / "python.exe" if os.name == "nt" else venv / "bin" / "python"


def read_accounts(path: Path) -> list[str]:
    """读生成的 accounts*.yaml；只认 `- username: xxx` 这种行。"""
    text = path.read_text(encoding="utf-8")
    return re.findall(r"^\s*-\s*username:\s*([^\s#]+)", text, re.M)


def split_shards(handles: list[str], count: int) -> list[list[str]]:
    count = max(1, count)
    buckets: list[list[str]] = [[] for _ in range(count)]
    for i, handle in enumerate(handles):
        buckets[i % count].append(handle)
    return [bucket for bucket in buckets if bucket]


def item_key(line: str) -> str:
    """已有条目按 identity_key 去重；坏行按内容 hash，绝不丢。"""
    try:
        payload = json.loads(line)
        key = payload.get("identity_key") or payload.get("canonical_url")
        if key:
            return str(key)
    except (json.JSONDecodeError, AttributeError):
        pass
    return "line:" + hashlib.sha256(line.encode("utf-8")).hexdigest()


def merge_items(dest: Path, sources: list[Path]) -> int:
    """把各分片条目并入正本；先读已有行，新增只追加，原子替换。"""
    lines: list[str] = []
    seen: set[str] = set()
    if dest.is_file():
        for line in dest.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            key = item_key(line)
            if key in seen:
                continue
            seen.add(key)
            lines.append(line)
    added = 0
    for source in sources:
        if not source.is_file():
            continue
        for line in source.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            key = item_key(line)
            if key in seen:
                continue
            seen.add(key)
            lines.append(line)
            added += 1
    if added:
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".tmp")
        with tmp.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(lines) + "\n")
        os.replace(tmp, dest)
    return added


def run_shard(
    python: Path,
    repo: Path,
    cfg: dict,
    handles: list[str],
    workdir: Path,
    proxy: str | None,
    timeout: int,
    limit: int,
) -> dict:
    """跑一片账号；每片写到自己的 --data-dir，互不覆盖。"""
    workdir.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(python), "main.py",
        "--config", cfg["config"],
        "--accounts", cfg["accounts"],
        "--data-dir", str(workdir),
        "--no-rss", "--no-youtube", "--json", "--limit", str(limit),
    ]
    for handle in handles:
        cmd += ["--account", handle]
    env = dict(os.environ)
    if proxy:
        env["https_proxy"] = proxy
        env["http_proxy"] = proxy
        env["HTTPS_PROXY"] = proxy
        env["HTTP_PROXY"] = proxy
    result: dict = {"handles": len(handles), "rc": -1, "error": ""}
    try:
        proc = subprocess.run(
            cmd, cwd=str(repo), env=env, capture_output=True, text=True, timeout=timeout,
        )
        result["rc"] = proc.returncode
        (workdir / "report.json").write_text(proc.stdout or "{}", encoding="utf-8")
        if proc.returncode != 0:
            result["error"] = (proc.stderr or proc.stdout).strip()[-500:]
    except subprocess.TimeoutExpired:
        result["error"] = f"shard timeout after {timeout}s"
    return result


def fetch_kind(
    kind: str,
    repo: Path,
    xreader: Path,
    python: Path,
    *,
    shards: int,
    parallel: int,
    proxy: str | None,
    timeout: int,
    limit: int,
    account_limit: int | None,
    run_root: Path,
    dry_run: bool,
) -> dict:
    cfg = KINDS[kind]
    accounts_path = repo / cfg["accounts"]
    handles = read_accounts(accounts_path)
    if account_limit is not None:
        handles = handles[:account_limit]
    groups = split_shards(handles, shards)
    summary: dict = {"kind": kind, "accounts": len(handles), "shards": len(groups), "new_items": 0,
                     "failed_shards": 0, "run_dir": str(run_root)}
    if dry_run:
        summary["plan"] = [g for g in groups]
        return summary
    stamp = run_root / kind
    futures = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(parallel, len(groups) or 1)) as pool:
        for i, group in enumerate(groups):
            futures.append((i, group, pool.submit(
                run_shard, python, repo, cfg, group, stamp / f"shard-{i:02d}",
                proxy, timeout, limit,
            )))
    sources = []
    for i, group, future in futures:
        outcome = future.result()
        if outcome["rc"] != 0:
            summary["failed_shards"] += 1
            print(f"  {kind} shard-{i:02d} 失败：{outcome['error']}", file=sys.stderr)
        sources.append(stamp / f"shard-{i:02d}" / "items" / "x.jsonl")
    dest = xreader / cfg["data"] / "items" / "x.jsonl"
    summary["new_items"] = merge_items(dest, sources)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="远端抓取失败后，用本机 X-Reader 补抓")
    parser.add_argument("--kind", choices=["both", "voice", "galgame"], default="both")
    parser.add_argument("--repo", type=Path, default=DEFAULT_REPO)
    parser.add_argument("--xreader", type=Path, default=DEFAULT_XREADER)
    parser.add_argument("--shards", type=int, default=8, help="每版拆几片（默认 8）")
    parser.add_argument("--parallel", type=int, default=8, help="同时跑几片（默认 8）")
    parser.add_argument("--proxy", default=None, help=f"代理 URL，默认 DAILY_PROXY 或 {DEFAULT_PROXY}；none 为不用代理")
    parser.add_argument("--timeout", type=int, default=900, help="单片超时秒数")
    parser.add_argument("--limit", type=int, default=20, help="每账号最多保留条数")
    parser.add_argument("--account-limit", type=int, default=None, help="只抓前 N 个账号（冒烟测试用）")
    parser.add_argument("--skip-sync", action="store_true", help="不重新生成 accounts*.yaml")
    parser.add_argument("--dry-run", action="store_true", help="只打印分组，不抓、不合并")
    args = parser.parse_args(argv)

    repo = args.repo.resolve()
    python = venv_python(repo)
    kinds = ["voice", "galgame"] if args.kind == "both" else [args.kind]
    for kind in kinds:
        cfg = KINDS[kind]
        for path in (python, repo / cfg["accounts"], repo / cfg["config"]):
            if not path.is_file():
                print(f"本机兜底环境缺文件：{path}", file=sys.stderr)
                return 2

    if not args.skip_sync and not args.dry_run:
        sync = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "sync_xreader_accounts.py"),
             "--out", str(repo / "accounts.yaml"),
             "--galgame-out", str(repo / "accounts.galgame.yaml")],
            cwd=str(ROOT), capture_output=True, text=True,
        )
        if sync.returncode != 0:
            print("同步账号表失败：" + (sync.stderr or sync.stdout), file=sys.stderr)
            return 2

    proxy = args.proxy
    if proxy is None:
        proxy = os.environ.get("DAILY_PROXY") or DEFAULT_PROXY
    if proxy.lower() == "none":
        proxy = None

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_root = ROOT / "out" / "xreader-local" / "runs" / stamp
    if not args.dry_run:
        run_root.mkdir(parents=True, exist_ok=True)

    summaries = []
    for kind in kinds:
        summary = fetch_kind(
            kind, repo, args.xreader, python,
            shards=args.shards, parallel=args.parallel, proxy=proxy,
            timeout=args.timeout, limit=args.limit, account_limit=args.account_limit,
            run_root=run_root, dry_run=args.dry_run,
        )
        summaries.append(summary)
        print(f"{kind}: 账号 {summary['accounts']} / 分片 {summary['shards']} / "
              f"新增条目 {summary['new_items']} / 失败分片 {summary['failed_shards']}")
    ok = args.dry_run or all(s["new_items"] > 0 and s["failed_shards"] == 0 for s in summaries)
    print(json.dumps({"run_root": str(run_root), "summaries": summaries, "ok": ok},
                     ensure_ascii=False))
    if args.dry_run:
        return 0
    if any(s["new_items"] == 0 or s["failed_shards"] for s in summaries):
        print("本机兜底未拿到完整数据；照实报告，不要出残稿", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
