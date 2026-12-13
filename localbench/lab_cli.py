"""Commands and transactional local history for Lab sessions."""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from . import community, lab, lab_models
from .cli import encode, exclusive, save, signals


def register(command):
    run = command("lab", "性能、专项评测、批测、量化对比与并发压力")
    models = command("lab-models", "列出本机实验室模型")
    for parser in (run, models):
        parser.add_argument("--backend", required=True, choices=lab_models.BACKENDS)
        parser.add_argument("--url", help="仅限本机 HTTP 兼容服务")
    run.add_argument("--model", action="append", required=True, help="可重复指定，依次运行")
    run.add_argument("--suite", action="append", choices=lab.SUITES, help="可重复指定，默认 performance")
    run.add_argument("--quant-sweep", action="store_true", help="按模型名查找同系列量化版本")
    run.add_argument("--dataset", type=Path, help="本机 JSONL 题集")
    run.add_argument("--out", type=Path, help="额外导出 HTML 和 JSON 的目录")
    for name, default in dict(repeat=3, seed=42, input_tokens=512, output_tokens=128,
                              context=8192, concurrency=4, warmup=1, timeout=120).items():
        lo, hi = lab.LIMITS[name]
        run.add_argument("--" + name.replace("_", "-"), type=int, default=default,
                         help=f"{lo}–{hi}，默认 {default}" + ("，仅压力测试" if name == "concurrency" else ""))
    command("lab-history", "查看实验室历史")
    show = command("lab-show", "读取或导出实验室报告")
    show.add_argument("run_id")
    show.add_argument("--out", type=Path)
    board = command("community", "查看或导出自愿分享的社区性能成绩")
    board.add_argument("action", choices=("list", "export"))
    board.add_argument("run_id", nargs="?")
    board.add_argument("--row", type=int, help="报告行号，从 0 开始")
    board.add_argument("--out", type=Path)
    board.add_argument("--import", dest="source", type=Path)
    board.add_argument("--sync", action="store_true", help="主动读取公开的 GitHub 成绩")


def _persist(db, report):
    meta = {k: report[k] for k in ("run", "created", "backend", "synthetic", "status", "models", "suites")}
    with db:
        db.execute("INSERT OR REPLACE INTO sessions VALUES (?, ?, ?, ?)",
                   (report["run"], report["created"], encode(meta, True), encode(report, True)))


def _load(db, run):
    row = db.execute("SELECT data FROM sessions WHERE id=?", (run,)).fetchone()
    if not row:
        raise ValueError("找不到该实验室运行")
    return json.loads(row[0])


def _export(report, out):
    if out:
        from .lab_report import render
        stem = out.expanduser().absolute() / ("LocalBench-" + report["run"])
        html, data = stem.with_suffix(".html"), stem.with_suffix(".json")
        save(html, render(report))
        save(data, encode(report))
        return dict(report, html=str(html), json=str(data))
    return report


def dispatch(args, home):
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    if args.command == "lab-models":
        print(encode(lab_models.discover(args.backend, args.url), args.json))
        return 0
    if args.command == "community" and args.action == "list":
        if args.run_id or args.out or args.row is not None:
            raise ValueError("community list 只接受 --import 和 --sync")
        print(encode(community.board(home, source=args.source, sync=args.sync), args.json))
        return 0
    with closing(sqlite3.connect(home / "lab.sqlite3")) as db:
        db.execute("CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, created TEXT, meta TEXT, data TEXT)")
        if args.command == "lab-history":
            result = [json.loads(r[0]) for r in db.execute("SELECT meta FROM sessions ORDER BY created DESC")]
        elif args.command == "lab-show":
            result = _export(_load(db, args.run_id), args.out)
        elif args.command == "community":
            if not args.run_id or not args.out or args.sync or args.source:
                raise ValueError("community export RUN_ID [--row N] --out FILE")
            result = community.export(_load(db, args.run_id), args.out.expanduser(), row=args.row or 0)
        else:
            def emit(e):
                if args.json:
                    print(encode(e, True), flush=True)
                elif e.get("status") and e.get("model"):
                    print(f"[{e['completed']}/{e['total']}] {e['model']} · {e['suite']} · {e['status']} "
                          f"{e.get('reason') or ''}", flush=True)

            with exclusive(home):
                args.suite = args.suite or ["performance"]
                runner = lab.Runner(args, emit, lambda report: _persist(db, report))
                with signals(runner):
                    result = _export(runner.run(), args.out)
            if not args.json:
                summary = dict(result, rows=[{k: v for k, v in row.items() if k not in ("samples", "waves", "identity")}
                                             for row in result["rows"]])
                print(encode(summary))
            return 0 if result["status"] == "complete" else 130 if result["status"] == "stopped" else 2
    print(encode(result, args.json))
    return 0
