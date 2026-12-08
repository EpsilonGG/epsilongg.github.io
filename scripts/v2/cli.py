"""V2 命令行。所有子命令都是确定性的文件操作，不调模型。

典型用法（声优，抓取完成后）：
    python -m v2 base 261206
    python -m v2 plan 261206                 # 只出基础层两个栏目的题
    ... 模型按 dispatch.json 的单元写 answers/ ...
    python -m v2 gate 261206 base            # 通过后自动 enrich
    python -m v2 plan 261206                 # 现在才出精选层两个栏目的题
    ... 模型写精选层 answers/ ...
    python -m v2 gate 261206 editorial
    python -m v2 assemble 261206
    python -m v2 check 261206
    python -m v2 publish-state 261206 --published-issue 261206
    python scripts/daily_digest.py apply --issue 261206 --answer out/261206/answer/all.json
    ... ja -> confirm -> publish -> push（沿用旧闸门）
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import (
    STAGES, assemble, base_index, batching, global_editor, kind_of_issue, priority,
    prompts, refusal, replay, stages, work_candidates,
)


def _print(payload: object) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="v2", description="日报生产系统 V2 流水线")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("base", help="构建统一基础素材索引")
    p.add_argument("issue")
    p.add_argument("--kind", choices=("voice", "galgame", "gplus"))

    p = sub.add_parser("plan", help="生成调度清单（精选层在基础层通过前被拦住）")
    p.add_argument("issue")

    p = sub.add_parser("batch", help="生成受控并发的单元批次清单（默认 3，不调模型）")
    p.add_argument("issue")
    p.add_argument("--max-concurrency", type=int, default=batching.DEFAULT_MAX_CONCURRENCY)

    p = sub.add_parser("prompt", help="为某一栏目出题")
    p.add_argument("issue")
    p.add_argument("stage", choices=STAGES)

    p = sub.add_parser("work-candidates", help="规则化提取新作候选（不写最终稿）")
    p.add_argument("issue")

    p = sub.add_parser("editorial-input", help="生成一次全局主编的结构化输入")
    p.add_argument("issue")

    p = sub.add_parser("editor-prompt", help="生成一次全局主编的题面")
    p.add_argument("issue")

    p = sub.add_parser("editor-apply", help="应用一次全局主编答案，拆分回四个栏目")
    p.add_argument("issue")
    p.add_argument("--answer", required=True, help="主编答案 JSON 文件路径")
    p.add_argument("--provenance", choices=("model", "local_repair"), default="model")

    p = sub.add_parser("repair", help="只修复一个栏目，不重置其它中间结果")
    p.add_argument("issue")
    p.add_argument("section", choices=("new_works", "highlights", "insights", "interactions"))
    p.add_argument("--answer", required=True, help="单栏目答案 JSON 文件路径")
    p.add_argument("--provenance", choices=("model", "local_repair"), default="local_repair")

    p = sub.add_parser("preflight", help="生成内容安全隔离清单（原文不进模型题面）")
    p.add_argument("issue")

    p = sub.add_parser("call", help="记录一次成功调用（与拒答同一本账）")
    p.add_argument("issue")
    p.add_argument("stage", choices=STAGES)
    p.add_argument("unit")
    p.add_argument("--agent-id", default="")
    p.add_argument("--attempt", type=int, default=1)
    p.add_argument("--input-bytes", type=int, default=0)
    p.add_argument("--output-bytes", type=int, default=0)
    p.add_argument("--duration", type=float, default=0.0)
    p.add_argument("--note", default="")
    p.add_argument("--at", help="原始发生时间 ISO-8601；补录历史调用时用")

    p = sub.add_parser("refuse", help="记录一次真实拒答（原因、疑似根因、隔离）")
    p.add_argument("issue")
    p.add_argument("stage", choices=STAGES)
    p.add_argument("unit")
    p.add_argument("reason")
    p.add_argument("--reason-file", help="从文件读取原始拒答文本（优先于位置参数）")
    p.add_argument("--agent-id", default="")
    p.add_argument("--attempt", type=int, default=1)
    p.add_argument("--input-bytes", type=int, default=0)
    p.add_argument("--duration", type=float, default=0.0)
    p.add_argument("--isolate-ids", nargs="*", default=[])
    p.add_argument("--suspected-cause", choices=("content_filter", "unknown"), default=None)
    p.add_argument("--at", help="原始发生时间 ISO-8601；补录历史拒答时用")

    p = sub.add_parser("merge", help="合并某一栏目所有单元答案（缺单元会报错）")
    p.add_argument("issue")
    p.add_argument("stage", choices=STAGES)

    p = sub.add_parser("gate", help="运行基础层/精选层闸门")
    p.add_argument("issue")
    p.add_argument("which", choices=("base", "editorial"))

    p = sub.add_parser("mark", help="记录单个调用单元状态")
    p.add_argument("issue")
    p.add_argument("stage", choices=STAGES)
    p.add_argument("unit")
    p.add_argument("status", choices=("pending", "in_progress", "done", "failed"))

    p = sub.add_parser("assemble", help="装配成正式答案 / Gplus 草稿")
    p.add_argument("issue")
    p.add_argument("--gplus-id", help="Gplus 草稿期号，如 Gplus_021")

    p = sub.add_parser("check", help="发布前总检查")
    p.add_argument("issue")

    p = sub.add_parser("status", help="查看四栏目与发布状态")
    p.add_argument("issue")

    p = sub.add_parser("publish-state", help="单独记录发布状态")
    p.add_argument("issue")
    p.add_argument("--published-issue")

    p = sub.add_parser("refusals", help="调用与拒答统计")
    p.add_argument("issue")

    p = sub.add_parser("priority", help="生成声优优先调度清单")
    p.add_argument("date")
    p.add_argument("--voice")
    p.add_argument("--galgame")
    p.add_argument("--gplus")

    p = sub.add_parser("priority-check", help="校验声优优先规则")
    p.add_argument("date")

    p = sub.add_parser("priority-mark", help="记录某版别某个阶段门的状态")
    p.add_argument("date")
    p.add_argument("kind", choices=("voice", "galgame", "gplus"))
    p.add_argument("gate", choices=("content", "validation", "finalize", "image", "publish", "result"))
    p.add_argument("--status", default="done", choices=("pending", "in_progress", "done", "failed"))

    p = sub.add_parser("priority-can", help="检查某版别是否可以启动")
    p.add_argument("date")
    p.add_argument("kind", choices=("voice", "galgame", "gplus"))

    p = sub.add_parser("replay", help="历史数据离线回放（不调模型）")
    p.add_argument("issue")

    args = parser.parse_args(argv)

    if args.cmd == "base":
        index = base_index.build(args.issue, args.kind)
        problems = base_index.verify(args.issue)
        _print({"issue": args.issue, "counts": index["counts"], "problems": problems})
        return 1 if problems else 0

    if args.cmd == "plan":
        manifest = stages.plan(args.issue)
        _print(
            {
                "issue": args.issue,
                "editorial_blocked": manifest["editorial_blocked"],
                "blocked_by": manifest["blocked_by"],
                "counts": manifest["counts"],
            }
        )
        return 0

    if args.cmd == "batch":
        payload = batching.build(args.issue, max_concurrency=args.max_concurrency)
        _print({
            "issue": args.issue,
            "max_concurrency": payload["max_concurrency"],
            "total_units": payload["total_units"],
            "batch_count": len(payload["batches"]),
            "skipped_done": len(payload["skipped_done"]),
            "path": f"out/{args.issue}/v2/batches.json",
        })
        return 0

    if args.cmd == "prompt":
        plan = prompts.build(args.issue, args.stage)
        _print(
            {
                "issue": args.issue,
                "stage": args.stage,
                "units": plan["unit_count"],
                "input_bytes": plan["input_bytes"],
            }
        )
        return 0

    if args.cmd == "work-candidates":
        payload = work_candidates.build(args.issue)
        _print({"issue": args.issue, "counts": payload["counts"]})
        return 0

    if args.cmd == "editorial-input":
        payload = global_editor.build_input(args.issue)
        _print({"issue": args.issue, "counts": payload["counts"],
                "path": f"out/{args.issue}/v2/editorial-input.json"})
        return 0

    if args.cmd == "editor-prompt":
        payload = global_editor.build_prompt(args.issue)
        _print(payload)
        return 0

    if args.cmd == "editor-apply":
        answer = json.loads(Path(args.answer).read_text(encoding="utf-8"))
        payload = global_editor.apply_answer(
            args.issue, answer, provenance=args.provenance
        )
        _print(payload)
        return 0

    if args.cmd == "repair":
        answer = json.loads(Path(args.answer).read_text(encoding="utf-8"))
        payload = stages.local_repair(
            args.issue, args.section, answer, provenance=args.provenance
        )
        _print({"issue": args.issue, "section": args.section,
                "provenance": payload.get("provenance")})
        return 0

    if args.cmd == "preflight":
        payload = refusal.preflight(args.issue)
        _print({"issue": args.issue, "count": payload["count"], "policy": payload["policy"]})
        return 0

    if args.cmd == "call":
        entry = refusal.record_call(
            args.issue,
            args.stage,
            args.unit,
            attempt=args.attempt,
            input_bytes=args.input_bytes,
            output_bytes=args.output_bytes,
            duration_s=args.duration,
            status="ok",
            reason=args.note,
            agent_id=args.agent_id,
            at=args.at,
        )
        _print(entry)
        return 0

    if args.cmd == "refuse":
        reason = (
            Path(args.reason_file).read_text(encoding="utf-8")
            if args.reason_file
            else args.reason
        )
        event = refusal.record_refusal(
            args.issue,
            args.stage,
            args.unit,
            reason,
            agent_id=args.agent_id,
            attempt=args.attempt,
            input_bytes=args.input_bytes,
            duration_s=args.duration,
            isolate_ids=args.isolate_ids,
            suspected_cause=args.suspected_cause,
            at=args.at,
        )
        _print(event)
        return 0

    if args.cmd == "merge":
        merged = prompts.merge_answers(args.issue, args.stage)
        _print(
            {
                "issue": args.issue,
                "stage": args.stage,
                "count": len(merged.get("groups") or merged.get("works")
                            or merged.get("highlights") or merged.get("interactions") or []),
            }
        )
        return 0

    if args.cmd == "gate":
        result = (
            stages.base_gate(args.issue)
            if args.which == "base"
            else stages.editorial_gate(args.issue)
        )
        _print(result)
        return 0 if result["ok"] else 1

    if args.cmd == "mark":
        stages.mark(args.issue, args.stage, args.unit, args.status)
        print(stages.status(args.issue))
        return 0

    if args.cmd == "assemble":
        kind = kind_of_issue(args.issue)
        if kind == "gplus":
            if not args.gplus_id:
                print("gplus needs --gplus-id", file=__import__("sys").stderr)
                return 2
            result = assemble.assemble_gplus(args.issue, args.gplus_id)
            print(f"wrote out/gplus/reports/{args.gplus_id}.json")
        else:
            result = assemble.assemble_daily(args.issue)
            print(f"wrote out/{args.issue}/answer/all.json ({len(result['people'])} people)")
        return 0

    if args.cmd == "check":
        result = stages.check(args.issue)
        _print(result)
        return 0 if result["ok"] else 1

    if args.cmd == "status":
        print(stages.status(args.issue))
        return 0

    if args.cmd == "publish-state":
        stages.mark_published(args.issue, args.published_issue)
        print(stages.status(args.issue))
        return 0

    if args.cmd == "refusals":
        _print(refusal.call_report(args.issue))
        return 0

    if args.cmd == "priority":
        issues = {k: v for k, v in (
            ("voice", args.voice), ("galgame", args.galgame), ("gplus", args.gplus)
        ) if v}
        manifest = priority.build(args.date, issues)
        problems = priority.check(manifest)
        _print({"date": args.date, "phases": [p["kind"] for p in manifest["phases"]], "problems": problems})
        return 1 if problems else 0

    if args.cmd == "priority-check":
        path = Path("out") / f"v2-run-{args.date}" / "priority.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        problems = priority.check(manifest)
        _print({"problems": problems})
        return 1 if problems else 0

    if args.cmd == "priority-mark":
        priority.mark_gate(args.date, args.kind, args.gate, args.status)
        _print({"date": args.date, "kind": args.kind, "gate": args.gate, "status": args.status})
        return 0

    if args.cmd == "priority-can":
        path = Path("out") / f"v2-run-{args.date}" / "priority.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        ok, blockers = priority.can_start(manifest, args.kind)
        _print({"kind": args.kind, "can_start": ok, "blockers": blockers})
        return 0 if ok else 1

    if args.cmd == "replay":
        _print(replay.replay(args.issue))
        return 0

    return 2
