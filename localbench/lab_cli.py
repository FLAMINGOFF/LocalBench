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
    hints = command("insights", "根据本机容量和实测历史推荐模型，查看硬件库")
    hints.add_argument("--need", choices=("chat", "writing", "coding", "reasoning", "long", "vision", "rag", "agent"), default="chat")
    hints.add_argument("--context", type=int, default=8192)
    hints.add_argument("--upgrade-cost", type=float)
    hints.add_argument(
        "--language", choices=("en", "zh", "ja", "ko"), default="zh")
    command("telemetry", "读取设备可用的实时计数器")
    resume = command("lab-resume", "跳过已完成的测试行，重试未完成的行")
    resume.add_argument("run_id")
    resume.add_argument("--out", type=Path)
    resume.add_argument("--retry-rows", help="仅重试指定的未完成行，序号从 0 开始，逗号分隔")
    info = command("lab-info", "查看本地模型信息")
    info.add_argument("--model", required=True)
    command("diagnostics", "生成不含路径、提示词和网络地址的诊断信息").add_argument("--out", required=True, type=Path)
    manage = command("lab-manage", "批量归档、恢复或永久删除指定实验室运行")
    manage.add_argument("action", choices=("archive", "restore", "delete"))
    manage.add_argument("runs", nargs="+")
    command("lab-compare", "对比多个本地历史运行").add_argument("runs", nargs="+")
    for parser in (run, models, info):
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
    run.add_argument("--auto-concurrency", action="store_true", help="自动扫描 1 至 --concurrency 设置的并发上限")
    run.add_argument("--power-pair", help="对照另一供电状态下完全匹配的本机运行 ID")
    run.add_argument("--contexts", help="输入窗口扫描，如 2048,4096,8192")
    run.add_argument("--concurrencies", help="并发扫描，如 1,2,4,8")
    run.add_argument("--kv-types", help="受管 GGUF 缓存格式列表，如 f16,q8_0,q4_0")
    run.add_argument("--draft", help="受管 GGUF 草稿模型路径，同时测试无草稿基线")
    run.add_argument("--limit", type=int, help="每套件题量，省略为快速测试，0 为完整题库")
    run.add_argument("--format", choices=tasks.FORMATS, help="本地题库的格式")
    run.add_argument("--judge-image", help="HumanEval / MBPP 判题用已安装的 Docker 镜像摘要")
    run.add_argument("--input-sizes", help="分开扫描输入 token 数，逗号分隔")
    run.add_argument("--output-sizes", help="分开扫描输出上限，逗号分隔")
    run.add_argument("--pass-k", type=int, help="每题独立重复采样的 Pass@k；k 不超过重复数")
    run.add_argument("--judge-peer", action="append", default=[], help="额外裁判模型 ID")
    run.add_argument("--judge-peer-url", action="append", default=[], help="额外本机裁判回环地址，与模型顺序对应")
    run.add_argument("--power-source", choices=("auto", "ac", "battery"), default="auto")
    run.add_argument("--peak-tflops", type=float, help="理论稠密计算峰值 TFLOPS")
    run.add_argument("--peak-gbps", type=float, help="输入设备的理论内存带宽，十进制 GB/s")
    run.add_argument("--retain-cases", action="store_true", help="在本机保存逐题文本、参考答案和回答，可能包含敏感信息")
    for parser in (run, resume):
        parser.add_argument("--control-file", type=Path, help="仅在任务边界读取 pause、resume 或 skip")
    run.add_argument("--batches", help="批大小，逗号分隔")
    run.add_argument("--temperature", type=float, default=0.)
    run.add_argument("--top-p", type=float, default=1.)
    run.add_argument("--top-k", type=int, default=0)
    run.add_argument("--think", action="store_true")
    run.add_argument("--preview", action="store_true", help="实时显示模型回复，可能包含敏感信息")
    run.add_argument("--task-language", choices=("all","en","zh","ja","ko"), default="all")
    run.add_argument("--difficulty", choices=("all","easy","medium","hard"), default="all")
    run.add_argument("--swe-predictions", type=Path, help="另存供官方工具评估的代码补丁 JSONL，含模型原文")
    run.add_argument("--judge-model", help="本机裁判模型 ID")
    run.add_argument("--judge-url", help="本机裁判服务的回环地址")
    for name, default in dict(repeat=3, seed=42, input_tokens=512, output_tokens=128,
                              context=8192, concurrency=4, warmup=1, timeout=120, duration=60).items():
        lo, hi = lab.LIMITS[name]
        run.add_argument("--" + name.replace("_", "-"), type=int, default=default,
                         help=f"{lo}–{hi}，默认 {default}" + ("，仅压力测试" if name == "concurrency" else ""))
    command("lab-history", "查看实验室历史").add_argument("--all", action="store_true")
    show = command("lab-show", "读取或导出实验室报告")
    show.add_argument("run_id")
    show.add_argument("--out", type=Path)
    for parser in (run, resume, show):
        parser.add_argument("--language", choices=("en", "zh", "ja", "ko"), default="zh", help="HTML 报告语言")
    command("lab-preview", "在加载权重前查看预计评测工作量", like=run)
    board = command("community", "查看或导出自愿分享的社区性能成绩")
    board.add_argument("action", choices=("list", "export", "submit"))
    board.add_argument("--relay", help="自建审核队列 HTTPS 地址，仅适用于 submit")
    board.add_argument("--acknowledge-public-account", action="store_true", help="确认使用公开账号主动提交成绩")
    board.add_argument("run_id", nargs="?")
    board.add_argument("--row", type=int, help="报告行号，从 0 开始")
    board.add_argument("--out", type=Path)
    board.add_argument("--import", dest="source", type=Path)
    board.add_argument("--sign-key", type=Path, help="本机 Ed25519 私钥，仅用于主动签名导出")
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
            "concurrency", "batch", "kv_type", "draft", "passed", "judged", "unverified", "errors", "count",
            "input_tokens", "output_tokens", "power_source", "pass_k", "peak_gbps", "peak_tflops")
    writer.writerow((*keys, "metric", "mean", "ci95_low", "ci95_high", "n", "p50_s", "p95_s",
                     "ttft_p50_s", "ttft_p90_s", "ttft_p95_s", "ttft_p99_s",
                     "ttft_p999_s", "ttft_p99_supported", "ttft_p999_supported", "ttft_n",
                     "p90_s", "p99_s", "p999_s", "p99_supported", "p999_supported", "latency_n"))
    for row in report["rows"]:
        meta = dict(report, chip=report["device"].get("chip"))
        meta.update(row.get("variant", {}))
        meta.update(row)
        meta["power_source"] = row.get("telemetry", {}).get("power_source")
        for key in ("pass_k", "peak_gbps", "peak_tflops"):
            meta[key] = report.get("settings", {}).get(key)
        latency = row.get("latency_s", {})
        ttft = row.get("ttft_s", {})
        for metric, value in sorted(row["metrics"].items()) or [("", {})]:
            writer.writerow([safe(meta.get(key)) for key in keys] + [
                metric, value.get("mean"), value.get("low"), value.get("high"), value.get("n"),
                latency.get("p50"), latency.get("p95"), *(ttft.get("p"+str(p)) for p in (50,90,95,99,999)),
                ttft.get("p99_supported"), ttft.get("p999_supported"), ttft.get("n"),
                latency.get("p90"), latency.get("p99"), latency.get("p999"),
                latency.get("p99_supported"), latency.get("p999_supported"), latency.get("n")])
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
        if getattr(args, "_advisor", False):
            return
        with lock:
            if args.json:
                print(encode(e, True), flush=True)
            elif e.get("phase") == "preview" and e.get("preview"):
                # A local model can still output terminal control characters.
                print("".join(c for c in e["preview"] if c.isprintable() or c in "\n\t"), end="", flush=True)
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
            plan_args.retry_rows = args.retry_rows
            plan_args.retain_cases = False
            plan_args.control_file = args.control_file
            # A new foreground process requires fresh consent to show raw text.
            plan_args.preview = False
        else:
            args.suite = args.suite or ["performance"]
            plan_args = args
        runner = lab.Runner(plan_args, emit, lambda report: _persist(db, report), previous=previous,
                            frozen=frozen, register=register, home=home)
        if plan_args.power_pair:
            runner.power_baseline = _load(db, plan_args.power_pair)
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
    if getattr(args, "_advisor", False):
        return result
    if not args.json:
        summary = dict(result, rows=[{k: v for k, v in row.items()
                                      if k not in ("samples", "waves", "identity", "telemetry", "timeline")}
                                     for row in result["rows"]])
        print(encode(summary))
    return 0 if result["status"] == "complete" else 130 if result["status"] == "stopped" else 2


def dispatch(args, home):
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    from . import lab_tools
    if args.command == "community" and args.action != "submit" and args.relay:
        raise ValueError("--relay requires community submit")
    if args.command == "diagnostics":
        path = args.out.expanduser().absolute()
        save(path, encode(lab_tools.diagnostics(home)))
        result = dict(path=str(path))
    elif args.command == "lab-info":
        with exclusive(home):
            result = lab_tools.model_info(args)
    elif args.command == "lab-models":
        result = lab_models.discover(args.backend, args.url)
    elif args.command == "telemetry":
        from . import telemetry
        result = telemetry.snapshot()
    elif args.command == "lab-discover":
        with exclusive(home):
            result = lab_plan.discovery()
    elif args.command == "community" and args.action == "submit":
        if not args.run_id or args.out or args.sync or args.source or args.row is not None or args.sign_key:
            raise ValueError("community submit FILE --acknowledge-public-account")
        result = community.submit(Path(args.run_id).expanduser(),
                                  acknowledge_public_account=args.acknowledge_public_account, relay=args.relay)
    elif args.command == "community" and args.action == "list":
        if args.run_id or args.out or args.row is not None or args.sign_key:
            raise ValueError("community list 只接受 --import 和 --sync")
        result = community.board(home, source=args.source, sync=args.sync)
    else:
        with closing(sqlite3.connect(home / "lab.sqlite3")) as db:
            db.execute("CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, created TEXT, meta TEXT, data TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS checkpoints (id TEXT PRIMARY KEY, plan TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS archived (id TEXT PRIMARY KEY)")
            if args.command == "lab-manage":
                with exclusive(home):
                    result = lab_tools.manage(args, db)
            elif args.command == "lab-preview":
                args.suite = args.suite or ["performance"]
                with exclusive(home):
                    result = lab_tools.preview(args, db)
            elif args.command == "lab-compare":
                result = lab_tools.compare(args.runs, lambda run: _load(db, run))
            elif args.command == "insights":
                records = db.execute("SELECT data FROM sessions ORDER BY created DESC")
                result = insights.overview(home, (json.loads(r[0]) for r in records), language=args.language,
                                           need=args.need, context=args.context, upgrade_cost=args.upgrade_cost)
            elif args.command == "lab-history":
                rows = db.execute("""SELECT meta, id IN (SELECT id FROM checkpoints), id IN (SELECT id FROM archived)
                                     FROM sessions WHERE ? OR id NOT IN (SELECT id FROM archived)
                                     ORDER BY created DESC""", (args.all,))
                result = [dict(json.loads(row[0]), resumable=bool(row[1]), archived=bool(row[2])) for row in rows]
            elif args.command == "lab-show":
                result = _export(_load(db, args.run_id), args.out, args.language)
            elif args.command == "community":
                if not args.run_id or not args.out or args.sync or args.source:
                    raise ValueError("community export RUN_ID [--row N] --out FILE")
                result = community.export(_load(db, args.run_id), args.out.expanduser(), row=args.row or 0,
                                          sign_key=args.sign_key)
            else:
                return _run(args, home, db)
    print(encode(result, args.json))
    return 0
