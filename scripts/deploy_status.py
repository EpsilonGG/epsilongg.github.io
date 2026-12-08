#!/usr/bin/env python3
"""按 push 的 commit SHA 查询站点 Actions 部署状态，替代固定时长等待。

本机没有 gh，PAT 从 `.workbuddy-ai/secrets/github_pat.txt` 读取。
只查询，不触发、不取消任何 workflow；`--wait` 时按状态驱动轮询，有硬上限。

用法：
    python scripts/deploy_status.py --sha fcf4ead
    python scripts/deploy_status.py --sha fcf4ead --wait --timeout 600 --json
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "EpsilonGG/epsilongg.github.io"
API = f"https://api.github.com/repos/{REPO}"
TOKEN_FILE = ROOT / ".workbuddy-ai" / "secrets" / "github_pat.txt"


def load_token() -> str:
    if not TOKEN_FILE.exists():
        raise RuntimeError(f"missing PAT: {TOKEN_FILE}")
    return TOKEN_FILE.read_text(encoding="utf-8").strip()


def resolve_sha(sha: str) -> str:
    """GitHub 的 `head_sha` 过滤只接受完整 40 位 SHA；短 SHA 先在本地解析。

    解析失败（不在 git 仓库、传入的是分支名等）就原样交给 API，不猜。
    """
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--verify", f"{sha}^{{commit}}"],
            cwd=str(ROOT), capture_output=True, text=True, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return sha
    value = result.stdout.strip().lower()
    if result.returncode == 0 and len(value) == 40 and all(c in "0123456789abcdef" for c in value):
        return value
    return sha


def _opener(proxy: str | None) -> urllib.request.OpenerDirector:
    # 显式给 ProxyHandler({}) 才会屏蔽会话注入的内部代理；urlopen 只认环境变量。
    handler = urllib.request.ProxyHandler(
        {"https": proxy, "http": proxy} if proxy else {}
    )
    return urllib.request.build_opener(handler)


def api_get(url: str, token: str, proxy: str | None = None) -> dict:
    request = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "User-Agent": "epsilongg-deploy-status"},
    )
    try:
        with _opener(proxy).open(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError:
        raise  # 401/403 等业务错误不换路由重试
    except urllib.error.URLError:
        if not proxy:
            raise
        with _opener(None).open(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))


def runs_url(sha: str) -> str:
    return f"{API}/actions/runs?head_sha={sha}&per_page=5"


def select_run(payload: dict) -> dict | None:
    runs = payload.get("workflow_runs") or []
    return runs[0] if runs else None


def status_of(run: dict | None) -> dict:
    if run is None:
        return {"status": "not_found", "conclusion": None, "id": None}
    return {
        "id": run.get("id"),
        "status": run.get("status"),
        "conclusion": run.get("conclusion"),
        "html_url": run.get("html_url"),
        "created_at": run.get("created_at"),
        "updated_at": run.get("updated_at"),
    }


def wait_for(sha: str, token: str, *, proxy: str | None = None,
             timeout: int = 600, interval: int = 20) -> dict:
    deadline = time.monotonic() + max(0, timeout)
    last = status_of(None)
    while True:
        last = status_of(select_run(api_get(runs_url(sha), token, proxy=proxy)))
        if last["status"] == "completed" or last["status"] == "not_found" and time.monotonic() >= deadline:
            return last
        if time.monotonic() >= deadline:
            return dict(last, timed_out=True)
        time.sleep(max(1, interval))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="查询 GitHub Actions 部署状态")
    ap.add_argument("--sha", required=True, help="push 的 commit SHA（可短 SHA）")
    ap.add_argument("--wait", action="store_true")
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--interval", type=int, default=20)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    try:
        token = load_token()
        proxy = os.environ.get("DAILY_PROXY")
        sha = resolve_sha(args.sha)
        result = (
            wait_for(sha, token, proxy=proxy, timeout=args.timeout, interval=args.interval)
            if args.wait else status_of(select_run(api_get(runs_url(sha), token, proxy=proxy)))
        )
    except (OSError, RuntimeError, urllib.error.URLError, json.JSONDecodeError) as exc:
        print(f"deploy status error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"{args.sha}: {result['status']} / {result['conclusion']} (id={result['id']})")
    return 0 if result.get("status") == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
