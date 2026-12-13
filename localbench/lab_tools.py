"""Read-only planning, local inventory, diagnostic counters and Lab history actions."""
from __future__ import annotations

import json
import math
import platform
import sqlite3
import statistics
import struct
import sys
import threading
from collections import Counter
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

from . import __version__, adapters, capacity, endpoints, lab_metrics, lab_models, lab_plan, tasks


def model_info(args):
    """Limit output to model metadata, never echo templates, paths or environment variables."""
    backend = args.backend
    model, = lab_models.select(backend, [args.model], args.url, False)
    fields = {}
    if backend == "gguf":
        shards = endpoints._shards(Path(model))
        try:
            data, size, digest = endpoints._inspect(shards, threading.Event())
        except (KeyError, struct.error, UnicodeError):
            raise ValueError("Malformed GGUF metadata") from None
        arch = data.get("general.architecture")
        fields.update(architecture=arch, format="GGUF", shards=len(shards), sha256=digest, bytes=size)
        type_id = data.get("general.file_type")
        if type(type_id) is int and 0 <= type_id < len(endpoints._TYPES):
            fields["quantization"] = endpoints._TYPES[type_id]
        for key in ("context_length", "block_count", "attention.head_count", "attention.head_count_kv",
                    "expert_count", "expert_used_count", "embedding_length", "feed_forward_length"):
            fields[key] = data.get(f"{arch}.{key}")
    elif backend in ("mlx", "ollama"):
        info = adapters.inspect_model(model)
        for key in ("architecture", "digest", "format", "engine", "version", "bits", "weights",
                    "max_context", "sliding_window", "experts", "experts_per_token", "group_size", "quantization_family", "cache_policy"):
            fields[key] = info.get(key)
        if isinstance(info.get("quantization"), str):
            fields["quantization"] = info["quantization"]
    elif backend == "demo":
        fields.update(synthetic=True, architecture="Synthetic replay")
    else:
        fields["listed"] = model in lab_models.discover(backend, args.url)
        fields["source"] = "Local API /models"
        fields["precision_hint"] = lab_models.precision(model)
    return dict(backend=backend, model=lab_models.label(backend, model),
                fields={k: str(v) for k, v in fields.items() if v is not None})


def diagnostics(home):
    """Use a positive list. Never send a traceback, report, raw crash log or file name."""
    device = capacity.device()
    metrics = {k: device.get(k) for k in ("physical", "metal", "pressure", "available", "wired_limit")}
    packages = {}
    for name in ("mlx", "mlx-lm", "psutil", "cryptography"):
        try:
            packages[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            packages[name] = None
    states = Counter()
    db_path = home / "lab.sqlite3"
    if db_path.is_file():
        from contextlib import closing
        try:
            with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                for meta, in db.execute("SELECT meta FROM sessions"):
                    status = json.loads(meta)["status"]
                    states[status if status in {"stopped", "failed", "partial", "running",
                                                "complete"} else "unknown"] += 1
        except (sqlite3.Error, ValueError, TypeError, KeyError):
            states["unreadable"] += 1
    crashes = Counter()
    if sys.platform == "darwin":
        folder = Path.home() / "Library/Logs/DiagnosticReports"
        for path in folder.glob("LocalBench*.ips"):
            if not path.name.startswith(("LocalBenchApp-", "LocalBench-")):
                continue
            try:
                if path.is_symlink() or not path.is_file() or path.stat().st_size > 4 << 20:
                    continue
                with path.open(encoding="utf-8") as f:
                    f.readline()
                    info = json.load(f)
                kind = info.get("exception", {}).get("type")
                crashes[kind if kind in ("EXC_BAD_ACCESS", "EXC_CRASH", "EXC_BREAKPOINT",
                                         "EXC_RESOURCE", "EXC_BAD_INSTRUCTION") else "other"] += 1
            except (OSError, ValueError, AttributeError, TypeError):
                crashes["unreadable"] += 1
    return dict(schema=1, version=__version__, system=platform.system(), release=platform.release(),
                cpu=platform.machine(), python=platform.python_version(), device=metrics,
                packages=packages, lab_states=states, crash_types=crashes)


def manage(args, db):
    runs = list(dict.fromkeys(args.runs))
    if not 1 <= len(runs) <= 500 or args.action not in ("archive", "restore", "delete"):
        raise ValueError("一次可选择 1–500 条本地记录")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not all(db.execute("SELECT 1 FROM sessions WHERE id=?", (run,)).fetchone() for run in runs):
            raise ValueError("找不到所选记录，未做任何变更")
        ids = [(run,) for run in runs]
        if args.action == "archive":
            affected = db.executemany("INSERT OR IGNORE INTO archived VALUES (?)", ids).rowcount
        else:
            affected = db.executemany("DELETE FROM archived WHERE id=?", ids).rowcount
            if args.action == "delete":
                db.executemany("DELETE FROM checkpoints WHERE id=?", ids)
                affected = db.executemany("DELETE FROM sessions WHERE id=?", ids).rowcount
    if args.action == "delete":
        from .review import _RUN, _directory
        root = db.execute("PRAGMA database_list").fetchone()[2]
        if root:
            folder = _directory(Path(root).parent)
            for run in runs:
                if _RUN.fullmatch(run):
                    for suffix in (".marks", ".jsonl"):
                        (folder / (run + suffix)).unlink(missing_ok=True)
    return dict(affected=affected)


def compare(ids, loader):
    runs = list(dict.fromkeys(ids))
    if not 2 <= len(runs) <= 16:
        raise ValueError("请选择 2–16 条不同的评测记录")
    reports = [loader(run) for run in runs]
    first = reports[0]
    device = first["device"]
    rows = []
    for report in reports:
        if report["synthetic"] != first["synthetic"]:
            raise ValueError("合成回放与实测不能混合对比")
        if any(report["device"].get(k) != device.get(k) for k in ("chip", "physical")):
            raise ValueError("请在芯片与趋势页对比不同设备")
        for original in report["rows"]:
            row = dict(original, model=f"{original['model']} · {report['run'][:8]}", source_run=report["run"])
            row.pop("comparison", None)
            row.setdefault("unverified", 0)
            # Do not create a numerical delta for unrelated plans.
            def equivalent(other):
                keys = ("version", "settings")
                return all(other.get(key) == report.get(key) for key in keys)
            matches = {r["run"] for r in reports if equivalent(r)}
            eligible = [r for r in rows if r["source_run"] in matches]
            if row.get("variant"):
                lab_metrics.compare([r for r in eligible if r.get("variant")], row)
            rows.append(row)
            if len(rows) > 1024:
                raise ValueError("请选择总计 1024 行以内的记录")
    backends = {r["backend"] for r in reports}
    return dict(run="comparison", created=datetime.now(timezone.utc).isoformat(), sources=runs,
                synthetic=first["synthetic"], device=device, rows=rows, curves=[],
                status="complete" if all(r["status"] == "complete" for r in reports) else "partial",
                backend=first["backend"] if len(backends) == 1 else "mixed",
                suites=list(dict.fromkeys(r["suite"] for r in rows)),
                models=list(dict.fromkeys(r["model"] for r in rows)))


def _estimates(db, args):
    """Median duration from matching previous rows, ignoring partial measurements."""
    seconds = {}
    dev = capacity.device()
    for data, in db.execute("SELECT data FROM sessions ORDER BY created DESC LIMIT 24"):
        report = json.loads(data)
        if report["synthetic"] != (args.backend == "demo") or report["status"] != "complete":
            continue
        if any(report["device"].get(k) != dev.get(k) for k in ("chip", "physical")):
            continue
        settings = report["settings"]
        if any(settings.get(k) != getattr(args, k) for k in
               ("output_tokens", "warmup", "limit", "temperature", "top_k", "top_p", "think",
                "task_language", "difficulty", "format")):
            continue
        for row in report["rows"]:
            duration = row.get("telemetry", {}).get("duration_s")
            if duration and row["status"] == "complete":
                key = (row["model"], row["suite"], json.dumps(row.get("variant"), sort_keys=True))
                seconds.setdefault(key, []).append(duration / settings["repeat"])
    return {key: statistics.median(v) for key, v in seconds.items()}


def preview(args, db):
    jobs = lab_plan.plan(args)
    counts = {}
    if "custom" in args.suite:
        dataset = tasks.Dataset(args.dataset, args.format, args.limit, args.task_language, args.difficulty)
        if (dataset.has_images or dataset.has_audio or dataset.has_history) and any(
                j.backend not in (*lab_plan.SERVICES, "demo") for j in jobs):
            raise ValueError("媒体或多轮题集需要兼容的本机服务")
        if getattr(dataset, "has_tools", False) and any(j.backend in ("mlx", "ollama") for j in jobs):
            raise ValueError("调用工具需要支持工具的本机服务或受管 GGUF")
        counts["custom"] = len(dataset)
    estimates = _estimates(db, args)
    rows = cases = requests = soak = 0
    estimate = 0.
    unknown = False
    models = set()
    for job in jobs:
        models.add((job.backend, job.model))
        models.update((r[0], r[1]) for r in job.residents)
        for suite in job.suites:
            rows += 1
            width = job.concurrency if suite in ("stress", "mixed") else (job.batch or 1)
            if suite == "soak":
                soak += args.duration * args.repeat
                n = 1
            elif suite in ("performance", "stress", "mixed", "prefill", "decode"):
                n = width
            elif suite == "resident":
                n = len(job.residents)
            elif suite in ("prefix", "startup", "conversation"):
                n = 2
            elif suite == "embedding":
                n = math.ceil(18 / (job.batch or 6))
            elif suite == "reranker":
                n = 6
            else:
                if suite not in counts:
                    counts[suite] = tasks.case_count(suite, limit=args.limit, seed=args.seed,
                                                     task_language=args.task_language, difficulty=args.difficulty)
                n = counts[suite]
                cases += n * args.repeat
            requests += n * args.repeat
            if suite in ("performance", "stress", "mixed", "soak", "prefill", "decode"):
                requests += width * args.warmup
            if suite in ("prefix", "conversation"):
                requests += 2 * args.warmup
            if suite != "soak":
                variant = dict(job.variant(), output_tokens=1 if suite == "prefill" else job.output_tokens or args.output_tokens)
                if suite == "conversation":
                    variant["input_tokens"] = min(variant["input_tokens"], 256)
                if suite == "decode":
                    variant["input_tokens"] = min(args.input_tokens if args.input_sizes else variant["input_tokens"], 128)
                if suite == "resident":
                    variant["residents"] = [dict(backend=b,model=m) for b,m,*_ in job.residents]
                key = job.display, suite, json.dumps(variant, sort_keys=True)
                if key not in estimates or suite == "custom":
                    unknown = True
                else:
                    estimate += estimates[key] * args.repeat
    zh = args.language == "zh"
    warnings = [("请求数为含预热的最低计划量，多步任务和持续运行可能追加请求。" if zh else
                 "Requests include warm-up. Multi-step and sustained runs can issue more requests.")]
    if args.backend == "demo":
        warnings.append("合成回放使用虚拟时间。" if zh else "Synthetic replay uses virtual time.")
    elif unknown:
        warnings.append("同配置实测记录不足，无法可靠估算总耗时。" if zh else
                        "No duration estimate until matching history is available.")
    else:
        warnings.append("估时依据历史，另需加载、预检和预热时间。" if zh else
                        "History-based estimate excludes additional load, preflight and warm-up time.")
    return dict(models=len(models), rows=rows, rounds=rows * args.repeat, cases=cases,
                requests=requests, soak_seconds=soak, estimated_seconds=None if unknown or
                args.backend == "demo" else round(estimate + soak, 1), warnings=warnings)
