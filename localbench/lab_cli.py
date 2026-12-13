"""Commands and transactional local history for Lab sessions."""
from __future__ import annotations

import argparse
import csv
import io
import json
import threading
import sqlite3
from contextlib import closing
from pathlib import Path

from . import community, insights, lab, lab_models, lab_plan, tasks
from .cli import encode, exclusive, save, signals


def register(command):
    run = command("lab", "性能、专项评测、批测、量化对比与并发压力")
    models = command("lab-models", "列出本机实验室模型")
    command("lab-discover", "探测默认回环服务和本机模型，不携带 API 密钥")
    command("insights", "根据本机容量和实测历史推荐模型，查看硬件库").add_argument(
        "--language", choices=("en", "zh"), default="zh")
    command("telemetry", "读取设备可用的实时计数器")
    resume = command("lab-resume", "跳过已完成的测试行，重试未完成的行")
    resume.add_argument("run_id")
    resume.add_argument("--out", type=Path)
    for parser in (run, models):
        parser.add_argument("--backend", required=True, choices=lab_models.BACKENDS)
        parser.add_argument("--url", help="仅限本机 HTTP 兼容服务")
    run.add_argument("--model", action="append", required=True, help="可重复指定，依次运行")
    run.add_argument("--suite", action="append", choices=lab.SUITES, help="可重复指定，默认 performance")
    run.add_argument("--quant-sweep", action="store_true", help="按模型名查找同系列量化版本")
    run.add_argument("--dataset", type=Path, help="本机 JSONL 题集")
    run.add_argument("--out", type=Path, help="额外导出 HTML、CSV 和 JSON 的目录")
    run.add_argument("--auto-runtime", action="store_true", help="在本机服务和已知模型目录中按家族名寻找对照")
    run.add_argument("--peer", action="append", default=[], help="其他运行框架，BACKEND=MODEL，可重复")
    run.add_argument("--peer-url", action="append", default=[], help="对照兼容服务地址 BACKEND=URL")
    run.add_argument("--contexts", help="输入窗口扫描，如 2048,4096,8192")
    run.add_argument("--concurrencies", help="并发扫描，如 1,2,4,8")
    run.add_argument("--kv-types", help="受管 GGUF 缓存格式列表，如 f16,q8_0,q4_0")
    run.add_argument("--draft", help="受管 GGUF 草稿模型路径，同时测试无草稿基线")
    run.add_argument("--limit", type=int, help="每套件题量，省略为快速测试，0 为完整题库")
    run.add_argument("--format", choices=tasks.FORMATS, help="本地题库的格式")
    run.add_argument("--judge-image", help="HumanEval / MBPP 判题用已安装的 Docker 镜像摘要")
    for name, default in dict(repeat=3, seed=42, input_tokens=512, output_tokens=128,
                              context=8192, concurrency=4, warmup=1, timeout=120, duration=60).items():
        lo, hi = lab.LIMITS[name]
        run.add_argument("--" + name.replace("_", "-"), type=int, default=default,
                         help=f"{lo}–{hi}，默认 {default}" + ("，仅压力测试" if name == "concurrency" else ""))
    command("lab-history", "查看实验室历史")
    show = command("lab-show", "读取或导出实验室报告")
    show.add_argument("run_id")
    show.add_argument("--out", type=Path)
    for parser in (run, resume, show):
        parser.add_argument("--language", choices=("en", "zh"), default="zh", help="HTML 报告语言")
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


def _csv(report):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)

    def safe(v):
        # Model IDs and file names can originate in a local service.
        if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + v
        return v

    keys = ("run", "created", "synthetic", "chip", "backend", "model", "suite", "status", "context",
            "concurrency", "kv_type", "draft", "passed", "judged", "unverified", "errors", "count")
    writer.writerow((*keys, "metric", "mean", "ci95_low", "ci95_high", "n", "p50_s", "p95_s"))
    for row in report["rows"]:
        meta = dict(report, chip=report["device"].get("chip"))
        meta.update(row.get("variant", {}))
        meta.update(row)
        latency = row.get("latency_s", {})
        for metric, value in sorted(row["metrics"].items()) or [("", {})]:
            writer.writerow([safe(meta.get(key)) for key in keys] + [
                metric, value.get("mean"), value.get("low"), value.get("high"), value.get("n"),
                latency.get("p50"), latency.get("p95")])
    return "\ufeff" + stream.getvalue()


def _export(report, out, language):
    if out:
        from .lab_report import render
        stem = out.expanduser().absolute() / ("LocalBench-" + report["run"])
        html, data, csv_file = (stem.with_suffix(s) for s in (".html", ".json", ".csv"))
        save(html, render(report, language=language))
        save(data, encode(report))
        save(csv_file, _csv(report))
        return dict(report, html=str(html), json=str(data), csv=str(csv_file))
    return report


def _run(args, home, db):
    lock = threading.RLock()

    def emit(e):
        with lock:
            if args.json:
                print(encode(e, True), flush=True)
            elif e.get("status") and e.get("model"):
                print(f"[{e['completed']}/{e['total']}] {e['model']} · {e['suite']} · {e['status']} "
                      f"{e.get('reason') or ''}", flush=True)

    def register(resource):
        with db:
            db.execute("DELETE FROM judge_resources")
            if resource:
                db.execute("INSERT INTO judge_resources VALUES (?)", (encode(resource, True),))

    with exclusive(home):
        from . import judge
        db.execute("CREATE TABLE IF NOT EXISTS judge_resources (data TEXT)")
        remaining = db.execute("SELECT data FROM judge_resources").fetchone()
        if remaining:
            if not judge.recover(json.loads(remaining[0])):
                raise RuntimeError("上次判题资源未释放，请检查本机容器")
            register(None)
        frozen = previous = None
        if args.command == "lab-resume":
            previous = _load(db, args.run_id)
            if previous["status"] == "complete":
                raise ValueError("该评测已经完成")
            data = db.execute("SELECT plan FROM checkpoints WHERE id=?", (args.run_id,)).fetchone()
            if not data:
                raise ValueError("没有找到该版本的恢复记录")
            frozen = json.loads(data[0])
            plan_args = argparse.Namespace(**frozen["args"])
        else:
            args.suite = args.suite or ["performance"]
            plan_args = args
        runner = lab.Runner(plan_args, emit, lambda report: _persist(db, report), previous=previous,
                            frozen=frozen, register=register)
        run = runner.report["run"]
        if not frozen:
            with db:
                db.execute("INSERT INTO checkpoints VALUES (?,?)", (run, encode(runner.checkpoint(), True)))
        with signals(runner):
            result = runner.run()
        if result["status"] == "complete":
            with db:
                db.execute("DELETE FROM checkpoints WHERE id=?", (run,))
        result = _export(result, args.out, args.language)
    if not args.json:
        summary = dict(result, rows=[{k: v for k, v in row.items()
                                      if k not in ("samples", "waves", "identity", "telemetry", "timeline")}
                                     for row in result["rows"]])
        print(encode(summary))
    return 0 if result["status"] == "complete" else 130 if result["status"] == "stopped" else 2


def dispatch(args, home):
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    if args.command == "lab-models":
        result = lab_models.discover(args.backend, args.url)
    elif args.command == "telemetry":
        from . import telemetry
        result = telemetry.snapshot()
    elif args.command == "lab-discover":
        with exclusive(home):
            result = lab_plan.discovery()
    elif args.command == "community" and args.action == "list":
        if args.run_id or args.out or args.row is not None:
            raise ValueError("community list 只接受 --import 和 --sync")
        result = community.board(home, source=args.source, sync=args.sync)
    else:
        with closing(sqlite3.connect(home / "lab.sqlite3")) as db:
            db.execute("CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, created TEXT, meta TEXT, data TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS checkpoints (id TEXT PRIMARY KEY, plan TEXT)")
            if args.command == "insights":
                records = db.execute("SELECT data FROM sessions ORDER BY created DESC")
                result = insights.overview(home, (json.loads(r[0]) for r in records), language=args.language)
            elif args.command == "lab-history":
                rows = db.execute("SELECT meta,id IN (SELECT id FROM checkpoints) FROM sessions ORDER BY created DESC")
                result = [dict(json.loads(row[0]), resumable=bool(row[1])) for row in rows]
            elif args.command == "lab-show":
                result = _export(_load(db, args.run_id), args.out, args.language)
            elif args.command == "community":
                if not args.run_id or not args.out or args.sync or args.source:
                    raise ValueError("community export RUN_ID [--row N] --out FILE")
                result = community.export(_load(db, args.run_id), args.out.expanduser(), row=args.row or 0)
            else:
                return _run(args, home, db)
    print(encode(result, args.json))
    return 0
