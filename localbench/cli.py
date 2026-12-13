"""LocalBench commands and the line-delimited v2 event stream used by SwiftUI."""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import os
import signal
import sqlite3
import sys
import tempfile
import time
from pathlib import Path
from zoneinfo import ZoneInfoNotFoundError

from . import __version__, adapters, capacity, engine, planning, report, simulation, review, advisor, community_api
from . import extensions, certificate, doctor_tools, standards
from .schedule import Window

_PLUGINS = (review, extensions, certificate, doctor_tools, standards)
from .storage import Store


def arguments(argv):
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="输出 JSON，运行过程为 JSONL")
    root = argparse.ArgumentParser(prog="localbench", description="本地模型评测与证据回放")
    root.add_argument("--version", action="version", version=__version__)
    commands = root.add_subparsers(dest="command", required=True)

    def command(name, help, *, like=None):
        if like:
            return commands.add_parser(name, help=help, parents=[like], add_help=False)
        return commands.add_parser(name, help=help, parents=[common])

    command("doctor", "检查设备和依赖")
    media = command("media", "从本机 PDF 或视频制作多模态题目")
    media.add_argument("source", type=Path)
    media.add_argument("--out", required=True, type=Path)
    media.add_argument("--prompt", required=True)
    media.add_argument("--expected", required=True)
    media.add_argument("--frames", type=int, default=4, choices=(2,3,4))
    media.add_argument("--page", type=int, default=1)
    summary = command("swe-summary", "核对外部 SWE-bench 执行报告与选定预测")
    summary.add_argument("report", type=Path)
    summary.add_argument("--predictions", required=True, type=Path)
    command("models", "列出本地模型").add_argument("action", choices=["list"])
    command("history", "列出历史运行")
    sheet = command("profile", "生成供实测补充的容量证据模板")
    sheet.add_argument("plan")
    sheet.add_argument("--out", type=Path, required=True)
    plan = command("plan", "生成计划和预检结果，不加载模型")
    plan.add_argument("--a", required=True, help="Ollama 标签、MLX 绝对目录或 demo:a")
    plan.add_argument("--b", help="第二套配置，可省略")
    plan.add_argument("--preset", choices=["quick", "standard", "studio"], default="quick")
    plan.add_argument("--mode", choices=["experience", "quantization", "runtime"], default="experience")
    plan.add_argument("--contexts", help="逗号分隔的长文窗口，如 8192,32768")
    plan.add_argument("--same-document", action="store_true", help="另用三份完全相同的文档按档测速")
    plan.add_argument("--soak-at", type=int, help="持续测试档，0 表示禁用")
    plan.add_argument("--soak-seconds", type=int, default=1800)
    plan.add_argument("--seed", type=int)
    plan.add_argument("--review", action="store_true", help="ABBA 顺序，每轮短题重复三次")
    plan.add_argument("--sampling", choices=["fixed", "recommended"], default="fixed")
    plan.add_argument("--temperature", type=float, help="推荐采样温度")
    plan.add_argument("--top-p", type=float)
    plan.add_argument("--top-k", type=int)
    plan.add_argument("--prefill-step-size", type=int, default=2048)
    plan.add_argument("--max-ttft", type=float, help="首段正文等待上限（秒）")
    plan.add_argument("--min-zh", type=int)
    plan.add_argument("--min-python", type=int)
    plan.add_argument("--python", action="store_true", help="启用可选 Python 题")
    plan.add_argument("--image", help="本机已安装的 Python 镜像摘要")
    plan.add_argument("--retain-raw", action="store_true", help="在本机保留回答原文")
    for flag in ("reserve", "warning", "emergency", "swap-growth"):
        plan.add_argument("--" + flag + "-gib", type=float)
    plan.add_argument("--fault", choices=simulation.FAULTS, help="仅用于合成故障回放")
    plan.add_argument("--evidence", type=Path, help="加载与设备和模型绑定的实测容量证据")
    plan.add_argument("--out", type=Path, default=Path("plan.json"))
    for name, desc in (("run", "运行计划"), ("resume", "继续已中断的运行"), ("repeat", "创建关联复测")):
        parser = command(name, desc)
        parser.add_argument("plan" if name == "run" else "run_id")
        parser.add_argument("--calibrate", action="store_true", help="有安全余量时允许逐档前台校准")
        if name == "repeat":
            parser.add_argument("--seed", type=int)
    schedule = command("schedule", "前台等待并执行一次夜间窗口")
    schedule.add_argument("plan")
    for flag in ("zone", "start", "end"):
        schedule.add_argument("--" + flag, required=True)
    export = command("report", "根据已保存事件生成离线报告")
    export.add_argument("run_id")
    export.add_argument("--formats", default="html,json")
    export.add_argument("--language", choices=("zh", "en", "ja", "ko"), default="zh")
    export.add_argument("--out", type=Path, default=Path("reports"))
    export.add_argument("--include-raw", action="store_true", help="导出主动保留的回答原文")
    from . import lab_cli
    lab_cli.register(command)
    from . import checkup
    checkup.register(command)
    for module in _PLUGINS:
        module.register(command)
    complete = command("completion", "生成 Bash、Zsh 或 Fish 补全脚本")
    complete.add_argument("shell", choices=("bash", "zsh", "fish"))
    advisor.register(command)
    community_api.register(command)
    args = root.parse_args(argv)
    if args.command == "completion":
        from .completion import generate
        args.script = generate(args.shell, commands.choices)
    return args


def encode(obj, compact=False):
    return json.dumps(obj, ensure_ascii=False, indent=None if compact else 2, allow_nan=False)


def save(path, content):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf8", delete=False) as f:
        try:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
            os.replace(f.name, path)
        except BaseException:
            Path(f.name).unlink(missing_ok=True)
            raise


def compile_plan(args, prior):
    fields = ("a", "b", "same_document", "preset", "python", "image", "soak_at", "soak_seconds", "mode",
              "seed", "sampling", "retain_raw", "review", "fault")
    rules = {"ttft": args.max_ttft, "zh": args.min_zh, "python": args.min_python}
    policy = {k[:-4]: round(v * planning.GIB) for k, v in vars(args).items()
              if k.endswith("_gib") and v is not None}
    sampling = {k: getattr(args, k) for k in ("temperature", "top_p", "top_k")
                if getattr(args, k) is not None}
    if args.sampling == "fixed" and sampling:
        raise ValueError("固定测试不接受采样覆盖，请选择 --sampling recommended")
    defaults = dict(temperature=0.0, top_p=1.0, top_k=0)
    if args.sampling == "recommended":
        defaults.update(temperature=0.7, top_p=0.9, top_k=40)
    options = dict(defaults, **sampling, prefill_step_size=args.prefill_step_size, think=False)
    if not (0 <= options["temperature"] <= 5 and 0 < options["top_p"] <= 1
            and options["top_k"] >= 0 and 1 <= options["prefill_step_size"] <= 131072):
        raise ValueError("采样或分块参数超出范围")
    profile = None
    if args.evidence:
        from . import evidence
        profile = evidence.load(args.evidence)
    return planning.make_plan(profile=profile, **{k: getattr(args, k) for k in fields},
                              contexts=[int(n) for n in args.contexts.split(",")] if args.contexts else None,
                              prior=prior, policy=policy, options=options,
                              thresholds={k: v for k, v in rules.items() if v is not None})


def export(store, args):
    formats = args.formats.split(",")
    if not set(formats) <= {"html", "json"}:
        raise ValueError("仅支持 html,json")
    data = store.data(args.run_id)
    if args.include_raw and not data["plan"]["retain_raw"]:
        raise ValueError("本轮未启用原文留存")
    snapshot = report.build(data, include_raw=args.include_raw)
    paths = {}
    for fmt in formats:
        path = args.out.absolute() / f"{args.run_id}{'-raw' if args.include_raw else ''}.{fmt}"
        save(path, report.html(snapshot, language=args.language) if fmt == "html" else encode(snapshot))
        paths[fmt] = str(path)
    return paths


@contextlib.contextmanager
def exclusive(home):
    with (home / "execution.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("已有运行占用本地队列") from None
        yield


@contextlib.contextmanager
def signals(runner):
    old = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}
    try:
        signal.signal(signal.SIGINT, lambda *_: runner.interrupt("paused", "用户暂停"))
        signal.signal(signal.SIGTERM, lambda *_: runner.interrupt("stopped", "用户停止"))
        yield
    finally:
        for sig, handler in old.items():
            signal.signal(sig, handler)


def progress(event, compact):
    if compact:
        print(encode(event, True), flush=True)
    elif event["event"] in ("session_start", "session_end", "result", "preflight",
                            "soak_start", "soak_end", "soak_skipped", "scheduled",
                            "configuration_changed", "not_applicable", "release_failed"):
        print("  ".join(str(event[k]) for k in ("run", "config", "phase", "case", "event",
                                               "level", "status", "reason") if event.get(k)), flush=True)


def execute(args, store, home):
    window = parent = run = None
    cmd = args.command
    if cmd in ("run", "schedule"):
        plan = planning.load_plan(args.plan)
    else:
        old = store.data(args.run_id)
        parent = args.run_id
        plan = old["plan"]
        if cmd == "resume":
            run = args.run_id
    if cmd == "schedule":
        window = Window.parse(args.zone, args.start, args.end, plan["id"])
        if not store.claim(window.id):
            raise ValueError("此计划窗口已登记，不重复执行")
        run = store.create(plan, plan["baseline"], schedule=window.snapshot())
        store.status(run, "scheduled")
        progress(store.event(run, dict(event="scheduled", ns=0, session=window.id, **window.snapshot())), args.json)
        previous = signal.signal(signal.SIGTERM, signal.default_int_handler)
        try:
            while (delay := window.start - time.time()) > 0:
                time.sleep(min(5.0, delay))
        except KeyboardInterrupt:
            store.status(run, "stopped", "已取消排程")
            progress(store.event(run, dict(event="session_end", status="stopped", reason="已取消排程",
                                           ns=0, session=window.id)), args.json)
            raise
        finally:
            signal.signal(signal.SIGTERM, previous)
    with exclusive(home):
        if cmd in ("resume", "repeat"):
            old = store.data(parent)
            if cmd == "resume":
                if old["status"] in ("complete", "expired", "stopped", "scheduled"):
                    raise ValueError("无法续跑已结束或等待排程的计划")
                if old["schedule"]:
                    window = Window(**old["schedule"])
            engine.recover(store)
            store.interrupt(parent)
            changed = planning.changes(plan)
            if changed:
                # Preserve the old score. A linked review must be explicitly resumed.
                updated = planning.refresh(plan, getattr(args, "seed", None), drift=True)
                child = store.create(updated, updated["baseline"], parent=parent)
                reason = "配置变化，请复核关联计划 · " + ", ".join(changed)
                store.status(child, "paused", reason)
                progress(store.event(child, dict(event="configuration_changed", ns=0,
                         session=child, parent=parent, fields=changed, status="paused", reason=reason)), args.json)
                return 2
            if cmd == "repeat":
                plan = planning.refresh(plan, args.seed, store.calibration_history(plan["synthetic"]))
        if run is None:
            device = simulation.machine() if plan["synthetic"] else capacity.device()
            run = store.create(plan, device, parent=parent)
        runner = engine.Runner(store, run, lambda e: progress(e, args.json),
                               calibrate=getattr(args, "calibrate", False), window=window)
        with signals(runner):
            status = runner.execute()
    return 0 if status == "complete" else 2


def main(argv=None):
    args = arguments(argv)
    try:
        home = Path(os.environ.get("LOCALBENCH_HOME", "~/.localbench")).expanduser()
        if args.command.startswith("checkup"):
            from . import checkup
            return checkup.dispatch(args, home)
        module = next((m for m in _PLUGINS if args.command in m.COMMANDS), None)
        if module:
            data = module.handle(args, home)
        elif args.command == "completion":
            print(encode({"script": args.script}, True) if args.json else args.script)
            return 0
        elif args.command in ("advisor", "optimize"):
            data = advisor.handle(args, home)
        elif args.command == "board-serve":
            return community_api.serve(args)
        elif args.command.startswith("lab") or args.command in ("community", "insights", "telemetry", "diagnostics"):
            from . import lab_cli
            return lab_cli.dispatch(args, home)
        elif args.command == "swe-summary":
            from . import swe
            data = swe.summary(args.report.expanduser(), args.predictions.expanduser())
        elif args.command == "media":
            from . import tasks
            data = dict(dataset=str(tasks.convert_media(args.source.expanduser(), out=args.out.expanduser(),
                                                       prompt=args.prompt, expected=args.expected,
                                                       frames=args.frames, page=args.page)))
        elif args.command == "doctor":
            from importlib import metadata
            from shutil import which
            from . import endpoints
            data = dict(capacity.device(), version=__version__, sqlite=sqlite3.sqlite_version,
                        ollama=bool(which("ollama")), docker=bool(which("docker")), mlx_lm=None, llama_server=False)
            with contextlib.suppress(ValueError, OSError):
                data["llama_server"] = bool(endpoints._llama_server())
            with contextlib.suppress(metadata.PackageNotFoundError):
                data["mlx_lm"] = metadata.version("mlx-lm")
        elif args.command == "profile":
            from . import evidence
            data = evidence.template(planning.load_plan(args.plan))
            save(args.out, encode(data))
        elif args.command == "models":
            data = adapters.discover()
        else:
            with contextlib.closing(Store(home / "history.sqlite3")) as store:
                if args.command == "plan":
                    data = compile_plan(args, store.calibration_history(args.a in simulation.NAMES))
                    save(args.out, encode(data))
                    if not args.json:
                        data = {k: data[k] for k in ("synthetic", "workload", "preflight", "deadlines")}
                        data["plan"] = str(args.out)
                elif args.command == "history":
                    data = store.history()
                elif args.command == "report":
                    data = export(store, args)
                else:
                    return execute(args, store, home)
        print(encode(data, args.json))
        if args.command in ("optimize", "retest") and data.get("status") not in ("complete", "preview"):
            return 130 if data.get("status") == "stopped" else 2
        return 0
    except KeyboardInterrupt:
        return 130
    except (ValueError, RuntimeError, OSError, KeyError, TypeError, OverflowError, engine.Halt,
            sqlite3.Error, ZoneInfoNotFoundError) as exc:
        message = str(exc) if not isinstance(exc, KeyError) else "找不到运行、计划字段或时区"
        print(encode(dict(error=message), True) if args.json else message, file=sys.stderr)
        return 2
