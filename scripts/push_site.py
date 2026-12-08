#!/usr/bin/env python3
"""提交并推送站点仓库，专治本机 `git push` 被 SIGTERM 掉的问题。

背景：这台机器上直接 `git push`（连 `--dry-run`）都会在走到
`git-credential-manager.exe` 时被进程树杀掉；GCM 有时既没缓存凭据、又不能交互
登录（沙箱会拦）。可行的路径是：

    1. 从 workspace 内的 .workbuddy-ai/secrets/github_pat.txt 读到 PAT
       （也接受 GH_TOKEN / GITHUB_TOKEN / GITHUB_TOKEN_FILE 环境变量覆盖）
    2. 把 token 写进一个临时 askpass 脚本
    3. `GIT_ASKPASS=<临时脚本> git -c credential.helper= push`
    4. 立刻删掉临时脚本

第 2 步的临时文件是本脚本唯一的风险面：它写在系统临时目录、只用于一次 push、
无论成功失败都在 finally 里删除。token 本身不写日志；PAT 文件在 .gitignore
已忽略的 .workbuddy-ai/ 下，永不进仓库。

直连 HTTPS 在这台机器上会 schannel 握手失败，所以走本地代理；
`--proxy` 不给就试 127.0.0.1:7897（Clash 默认端口），连不上再退回直连。

用法：

    python scripts/push_site.py -m "daily: 261025" --path data/daily/
    python scripts/push_site.py -m "..." --no-push     # 只提交
    python scripts/push_site.py -m "..." --proxy http://127.0.0.1:7897

**默认不带 `--path` 时是 `git add -A`**，工作区里任何未提交的改动都会被卷进同一个
commit。2026-10-26 就这么把一篇新写的访谈（`gamespark-nicolith-interview.md`，496 行）
卷进了「docs: 抓取侧改成每天两跑」——提交信息与实际内容对不上，事后很难查。
日报自动化只该发布 `src/content/daily/` 下的新一期，所以务必带上 `--path`。

推送前会先 `git fetch` 一次：远端有新提交（例如 `Sync README recent posts` 这个
两周一次的定时任务改了 `README.md`）时自动 `rebase --autostash` 再推。
否则本地会一直落后一个提交，每次推送都 non-fast-forward 失败。
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PROXY = "http://127.0.0.1:7897"
# 本仓库推送用的 PAT；.workbuddy-ai/ 已在 .gitignore 中，不会被提交。
DEFAULT_TOKEN_FILE = REPO_ROOT / ".workbuddy-ai" / "secrets" / "github_pat.txt"


def run(cmd: list[str], *, env: dict[str, str] | None = None, check: bool = True) -> subprocess.CompletedProcess:
    result = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, env=env)
    if check and result.returncode != 0:
        print((result.stderr or result.stdout).strip(), file=sys.stderr)
        raise SystemExit(f"命令失败：{' '.join(cmd)}")
    return result


def git_credentials() -> tuple[str, str]:
    """向 GCM 要 GitHub 的账号与 token（不落盘）。

    本机 GCM 有时既没有缓存凭据、又不能交互登录（沙箱会拦），此时改用
    GH_TOKEN / GITHUB_TOKEN / GITHUB_TOKEN_FILE 指定的 token，同样不落盘。
    """
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    token_file = os.environ.get("GITHUB_TOKEN_FILE")
    if token_file:
        token = Path(token_file).read_text(encoding="utf-8").strip()
    elif not token and DEFAULT_TOKEN_FILE.is_file():
        token = DEFAULT_TOKEN_FILE.read_text(encoding="utf-8").strip()
    if token:
        return "x-access-token", token
    result = subprocess.run(
        ["git-credential-manager", "get"],
        input="protocol=https\nhost=github.com\n\n",
        capture_output=True, text=True,
        env={**os.environ, "GCM_INTERACTIVE": "never"},
    )
    fields = dict(
        line.split("=", 1) for line in result.stdout.splitlines() if "=" in line
    )
    username = fields.get("username", "")
    password = fields.get("password", "")
    if not username or not password:
        raise SystemExit("拿不到 GitHub 凭据：先在本机执行一次 `git credential-manager login`")
    return username, password


def write_askpass(username: str, password: str) -> Path:
    """一个只在这次 push 期间存在的 askpass 脚本。"""
    handle, path = tempfile.mkstemp(suffix=".cmd", prefix="push_askpass_")
    os.close(handle)
    script = Path(path)
    # cmd 的 `echo %~1 | findstr` 判据：git 问 username 时回账号，问 password 时回 token。
    script.write_text(
        "@echo off\r\n"
        'echo %~1 | findstr /i "username" >nul && '
        f"(echo {username}) || (echo {password})\r\n",
        encoding="ascii",
    )
    return script


def _git(env: dict[str, str], *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-c", "credential.helper=", *args],
        cwd=str(REPO_ROOT), capture_output=True, text=True, env=env,
    )


def rebase_onto_remote(env: dict[str, str]) -> None:
    """远端有新提交时先 rebase，避免每次推送都 non-fast-forward。

    服务端会出现本地不知道的提交：`Sync README recent posts` 这个两周一次的
    定时任务会改 `README.md`。本地不 fetch 的话，之后每次推送都被拒——
    包括 23:15 的日报自动化。

    工作区里常有一批未提交的改动，所以用 `--autostash`：先收起来，rebase 完放回。
    冲突时中止并报错，不猜。
    """
    fetch = _git(env, "fetch", "--quiet", "origin", "main")
    if fetch.returncode != 0:
        print(
            "git fetch 失败，跳过 rebase 直接推送：\n" + (fetch.stderr or fetch.stdout).strip(),
            file=sys.stderr,
        )
        return

    behind = _git(env, "rev-list", "--count", "HEAD..origin/main")
    count = behind.stdout.strip() if behind.returncode == 0 else ""
    if not count.isdigit() or int(count) == 0:
        return

    print(f"远端多 {count} 个提交，先 rebase 到 origin/main")
    rebase = _git(env, "rebase", "--autostash", "origin/main")
    if rebase.returncode != 0:
        subprocess.run(
            ["git", "rebase", "--abort"], cwd=str(REPO_ROOT), capture_output=True, text=True,
        )
        print((rebase.stderr or rebase.stdout).strip(), file=sys.stderr)
        raise SystemExit("rebase 失败：先手动处理冲突，再重新提交推送")


class PushTransportError(RuntimeError):
    """连接层失败（代理 502、握手失败、连接重置），值得换路由重试。"""


TRANSPORT_MARKERS = (
    "could not resolve host", "connect tunnel failed", "couldn't connect",
    "could not connect", "timed out", "connection was reset", "recv failure",
    "schannel", "ssl", "unexpected eof", "fetch-pack: invalid index-pack output",
    "early eof", "http/2 stream", "broken pipe",
)


def is_transport_error(text: str) -> bool:
    low = (text or "").lower()
    return any(marker in low for marker in TRANSPORT_MARKERS)


def push_attempts(proxy: str | None) -> list[str | None]:
    """文档一直写着「代理不通退回直连」，以前代码没做；现在按顺序试。"""
    return [proxy, None] if proxy else [None]


def _push_once(proxy: str | None) -> None:
    username, password = git_credentials()
    askpass = write_askpass(username, password)
    try:
        env = {**os.environ, "GIT_ASKPASS": str(askpass), "GIT_TERMINAL_PROMPT": "0"}
        if proxy:
            env["https_proxy"] = proxy
            env["http_proxy"] = proxy
        rebase_onto_remote(env)
        result = subprocess.run(
            ["git", "-c", "credential.helper=", "push", "origin", "HEAD"],
            cwd=str(REPO_ROOT), capture_output=True, text=True, env=env,
        )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            print(detail, file=sys.stderr)
            if is_transport_error(detail):
                raise PushTransportError(detail)
            raise SystemExit("推送失败")
        print(detail.splitlines()[-1] if (detail := (result.stderr or result.stdout).strip()) else "已推送")
    finally:
        askpass.unlink(missing_ok=True)


def push(proxy: str | None) -> None:
    last: Exception | None = None
    for candidate in push_attempts(proxy):
        label = candidate or "直连"
        try:
            _push_once(candidate)
            return
        except PushTransportError as exc:
            last = exc
            print(f"{label} 推送遇到连接层问题，换下一条路由", file=sys.stderr)
    raise SystemExit(f"推送失败：{last}")


def _under_any(path: str, prefixes: list[str]) -> bool:
    """`git status` 报出来的路径是否落在某个 --path 之下（或正好等于它）。"""
    path = path.replace("\\", "/").rstrip("/")
    for prefix in prefixes:
        root = prefix.replace("\\", "/").rstrip("/")
        if path == root or path.startswith(root + "/"):
            return True
    return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="提交并推送站点仓库")
    parser.add_argument("-m", "--message", required=True, help="提交信息")
    parser.add_argument("--path", action="append", default=None, metavar="PATH",
                        help="只提交这些路径（可重复），不给则 git add -A")
    parser.add_argument("--no-push", action="store_true", help="只提交，不推送")
    parser.add_argument("--proxy", default=None, help=f"推送用的 HTTP 代理，默认 {DEFAULT_PROXY}")
    args = parser.parse_args(argv)
    paths = args.path or []

    if paths:
        run(["git", "add", "--", *paths])
        staged = run(["git", "diff", "--cached", "--name-only", "--", *paths]).stdout.strip()
    else:
        run(["git", "add", "-A"])
        staged = run(["git", "diff", "--cached", "--name-only"]).stdout.strip()
    if not staged:
        print("没有需要提交的改动")
        return 0

    print("改动：\n" + staged)

    if paths:
        # 被 --path 挡在外面的改动留在工作区，不提交、不推送，只提示一句。
        leftovers = [
            line for line in run(["git", "status", "--porcelain"]).stdout.splitlines()
            if line.strip() and not _under_any(line[3:].strip().strip('"'), paths)
        ]
        if leftovers:
            print(f"另有 {len(leftovers)} 处改动不在本次提交范围（保持未提交）：")
            for line in leftovers[:10]:
                print("  " + line)
            if len(leftovers) > 10:
                print(f"  ……还有 {len(leftovers) - 10} 处")

    commit = ["git", "-c", "user.name=EpsilonGG", "-c", "user.email=epsilongg@users.noreply.github.com",
              "commit", "-q", "-m", args.message]
    if paths:
        commit += ["--", *paths]
    run(commit)

    if args.no_push:
        print("已提交（未推送）")
        return 0

    proxy = args.proxy or os.environ.get("DAILY_PROXY") or DEFAULT_PROXY
    push(proxy)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
