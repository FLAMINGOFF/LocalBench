"""Observe local Lab history or run a bounded, supervised optimization matrix."""

from __future__ import annotations

import json
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from statistics import fmean

from . import advisor_stats, community, lab_models

GOALS = ("throughput", "quality", "efficiency", "context", "balanced", "latency")
NEEDS = {
    "chat": ("instruction", "memory", "culture"),
    "writing": ("bilingual", "instruction", "structured", "english"),
    "coding": ("code", "engineering", "coding"),
    "reasoning": ("logic", "math"),
    "long": ("long", "document", "reading"),
    "vision": ("vision", "chart", "video", "ocr"),
    "rag": ("rag", "hallucination"),
    "agent": ("agent", "tools", "multitool"),
}
_LANGUAGES = ("zh", "en", "ja", "ko")
_NOTES = (
    "仅比较可配对记录。配对符号检验按本次全部检验作 Holm 校正。版本或量化差异不能单独证明因果。上下文取满足延迟要求的最大实测档。",
    "Matched observations only. Paired sign tests use Holm correction. Version and precision changes do not establish cause. Context is the largest tested tier within the latency limit.",
    "対応する観測のみ。符号検定には Holm 補正を使用します。バージョンや精度の違いだけでは原因を特定できません。コンテキストは遅延制限内の最大実測値です。",
    "대응 관측값만 사용합니다. 부호 검정에 Holm 보정을 적용합니다. 버전이나 정밀도 차이만으로 원인을 알 수 없습니다. 지연 제한을 만족한 최대 컨텍스트를 표시합니다.",
)
_DEFAULTS = {
    "tokens_per_day": 100000,
    "input_share": 0.5,
    "electricity": 0.30,
    "api_input": 2.0,
    "api_output": 8.0,
    "purchase": 0.0,
    "watts": None,
    "tps": None,
    "max_p95": None,
}


def register(command):
    history = command("advisor", "从本地记录分析调优、版本回退和成本")
    history.add_argument(
        "--runs",
        help="Comma-separated Lab IDs. Defaults to the 64 most recent real runs",
    )
    sweep = command("optimize", "使用实验室执行有界参数扫描")
    sweep.add_argument("--backend", required=True, choices=lab_models.BACKENDS)
    sweep.add_argument("--model", required=True, action="append")
    sweep.add_argument("--url")
    sweep.add_argument("--contexts", default="2048,4096,8192")
    sweep.add_argument("--concurrencies")
    sweep.add_argument("--batches")
    sweep.add_argument("--repeat", type=int, default=3)
    sweep.add_argument("--kv-types")
    sweep.add_argument(
        "--verify",
        action="store_true",
        help="Retest the first recommendation in an independent Lab session",
    )
    sweep.add_argument("--quant-sweep", action="store_true")
    sweep.add_argument(
        "--dry-run", action="store_true", help="Preview without loading weights"
    )
    for parser in (history, sweep):
        parser.add_argument("--goal", choices=GOALS, default="balanced")
        parser.add_argument("--language", choices=_LANGUAGES, default="zh")
        parser.add_argument("--need", choices=tuple(NEEDS), default="chat")
        for key, default in _DEFAULTS.items():
            parser.add_argument(
                "--" + key.replace("_", "-"), type=float, default=default
            )


def _prices(values):
    options = _DEFAULTS | values
    for k, v in options.items():
        if v is None and k in ("watts", "tps", "max_p95"):
            continue
        if type(v) not in (int, float) or not 0 <= v <= 1e12:
            raise ValueError(f"Invalid {k}")
        if k == "input_share" and v >= 1:
            raise ValueError("Input share must be in [0,1)")
        if k in ("tokens_per_day", "tps", "watts", "max_p95") and v < 1e-6:
            raise ValueError(f"Positive {k} required")
    if (options["watts"] is None) != (options["tps"] is None):
        raise ValueError("Provide watts and end-to-end output tokens/s together")
    return options


def costs(
    options, joules_per_token=None, *, source=None, run=None, model=None, rate=None
):
    """Daily traffic is combined input + output. Metered energy is per output token."""
    opts = _prices(options)
    if opts["watts"] is not None:
        rate = opts["tps"]
        joules_per_token = opts["watts"] / rate
        source, run, model = "scenario", None, None
    share = opts["input_share"]
    daily = opts["tokens_per_day"]
    api = share * opts["api_input"] + (1 - share) * opts["api_output"]
    local = None
    if joules_per_token is not None:
        if not 0 < joules_per_token <= 1e18:
            raise ValueError("Invalid energy")
        local = (1 - share) * joules_per_token * opts["electricity"] / 3.6

    def totals(price):
        if price is None:
            return None
        daily_cost = price * daily / 1e6
        return {
            "per_million": price,
            "daily": daily_cost,
            "monthly": daily_cost * 365 / 12,
            "annual": daily_cost * 365,
        }

    saving = (api - local) * daily / 1e6 if local is not None else None
    hours = daily * (1 - share) / rate / 3600 if rate else None
    feasible = hours is not None and hours <= 24
    return {
        "api": totals(api),
        "local": totals(local),
        "source": source,
        "run": run,
        "model": model,
        "tokens_per_joule": 1 / joules_per_token if joules_per_token else None,
        "hours_per_day": hours,
        "feasible": feasible,
        "annual_savings": saving * 365 if feasible else None,
        "break_even_days": opts["purchase"] / saving
        if feasible and saving > 0
        else None,
    }


def _metric(row, key, n):
    stat = row["metrics"].get(key, {})
    value = stat.get("mean")
    if stat.get("n") == n and type(value) in (int, float) and 0 < value <= 1e9:
        return value
    return None


class Record:
    """Retain only numeric observations, safe display labels and matching keys."""

    def __init__(self, report, row, index):
        identity = self.identity = row.get("identity") or {}
        variant = row.get("variant") or {}
        settings = report["settings"]
        self.run = report["run"]
        self.index = index
        self.id = f"{self.run}-{index}"
        created = datetime.fromisoformat(report["created"])
        if not created.tzinfo:
            raise ValueError
        self.date = created.astimezone(UTC).isoformat()
        self.backend = variant.get("backend", report["backend"])
        name = variant.get("model", row["model"])
        self.label = lab_models.label(self.backend, name).split("/")[-1][:120]
        self.family = lab_models.family(name)
        self.named = community._digest(name)
        self.revision = community._digest(
            [identity.get(k) for k in ("digest", "manifest_digest", "revision")]
        )
        self.suite = row["suite"]
        self.quant = community._quantization(row)
        self.kv = variant.get("kv_type")
        if self.kv and identity.get("kv_active") != self.kv and not report["synthetic"]:
            raise ValueError("KV precision unverified")
        self.context = variant.get("context", settings["context"])
        self.batch = variant.get("batch") or 1
        self.width = (
            variant.get("concurrency", 1) if self.suite == "stress" else self.batch
        )
        self.repeats = settings["repeat"]
        self.signature, self.observations = advisor_stats.units(
            row, self.repeats, synthetic=report["synthetic"]
        )
        self.digest = identity.get("digest")
        engine = identity.get("engine")
        self.engine = (
            engine,
            identity.get("version"),
            identity.get("mlx_version"),
            identity.get("binary_digest"),
        )
        device = report["device"]
        self.os = device.get("os")
        self.version = report["version"]
        self.verified = bool(
            self.backend in ("gguf", "mlx", "ollama")
            and community._sha(self.digest)
            and self.os
            and device.get("chip")
            and device.get("physical")
            and engine
            and engine != "unknown"
            and (
                self.engine[1] not in (None, "", "unknown")
                or community._sha(self.engine[3])
            )
            and not report["synthetic"]
            and self.signature
            and self.quant != "unknown"
            and not settings.get("judge_model")
            and (
                not variant.get("draft") or community._sha(identity.get("draft_digest"))
            )
        )
        if self.suite in ("performance", "stress", "decode", "prefill") and (
            row.get("count") != self.repeats * self.width
            or len(row["samples"]) != row.get("count")
        ):
            raise ValueError("Incomplete timing row")
        self.input_tokens = variant.get("input_tokens", settings.get("input_tokens"))
        self.output_tokens = variant.get("output_tokens", settings.get("output_tokens"))
        self.workload = community._digest(
            [
                device.get("chip"),
                device.get("physical"),
                self.backend,
                self.suite,
                self.repeats,
                self.output_tokens,
                *[
                    settings.get(k)
                    for k in (
                        "seed",
                        "warmup",
                        "temperature",
                        "top_p",
                        "top_k",
                        "think",
                        "difficulty",
                        "task_language",
                        "format",
                        "pass_k",
                        "judge_model",
                        "judge_peers",
                    )
                ],
                row.get("telemetry", {}).get("power_source")
                or settings.get("power_source")
                or "auto",
            ]
        )
        self.common = community._digest(
            [
                self.workload,
                *[
                    identity.get(k)
                    for k in (
                        "architecture",
                        "tokenizer",
                        "template",
                        "cache_policy",
                        "draft_digest",
                    )
                ],
            ]
        )
        self.fixed = (
            self.common,
            self.context,
            self.input_tokens,
            self.batch,
            variant.get("concurrency", 1),
            self.signature,
        )
        self.precision = (
            self.quant,
            identity.get("group_size"),
            identity.get("quantization_family"),
        )
        self.speed = _metric(row, "throughput_tps", self.repeats)
        self.p95 = (row.get("latency_s") or {}).get("p95")
        self.sweep_ok = bool(
            self.signature
            and self.speed
            and type(self.p95) in (float, int)
            and 0 < self.p95 <= 1e8
            and row.get("count") == self.repeats * self.width
            and self.suite in ("performance", "stress")
        )
        self.energy, self.meter = community._energy(row)
        if self.energy is not None:
            self.meter = row["telemetry"]["sources"]["power_w"]

    def version_label(self, axis):
        if axis == "framework":
            return " ".join(str(v)[:16] for v in self.engine if v)
        if axis == "model":
            return self.label + " · " + self.revision[:12]
        return {
            "os": self.os,
            "quantization": self.quant,
            "kv": self.kv,
            "localbench": self.version,
        }[axis]


def _collect(reports):
    records, skipped, runs = [], 0, []
    synthetic = set()
    for report in reports:
        if report["run"] in runs:
            continue
        runs.append(report["run"])
        synthetic.add(report.get("synthetic"))
        if len(synthetic) > 1 or type(report["synthetic"]) is not bool:
            raise ValueError("Synthetic and real records require separate reports")
        if report.get("status") != "complete":
            skipped += len(report.get("rows", []))
            continue
        for index, row in enumerate(report["rows"]):
            if (
                row.get("status") != "complete"
                or row.get("errors")
                or row.get("unverified")
                or row.get("suite") in ("soak", "resident", "mixed", "startup")
            ):
                skipped += 1
                continue
            try:
                records.append(Record(report, row, index))
            except (KeyError, TypeError, AttributeError, ValueError, OverflowError):
                skipped += 1
    return (
        sorted(records, key=lambda r: (r.date, r.id)),
        skipped,
        runs,
        True in synthetic,
    )


def _comparisons(records):
    """Compare adjacent releases on the same hardware and precision sweeps within a run."""
    previous, precision = {}, defaultdict(list)
    timeline, tradeoffs = [], []
    for r in records:
        if not r.verified:
            continue
        family = (r.fixed, r.family, r.engine, r.version, r.os, r.run)
        if r.kv:
            precision["kv", family, r.revision, r.precision].append(r)
        precision["quantization", family, r.kv].append(r)
        base = (r.fixed, r.precision, r.kv, r.named)
        versions = {
            "os": r.os,
            "framework": r.engine,
            "model": r.revision,
            "localbench": r.version,
        }
        for axis in versions:
            key = (base, axis, tuple(v for k, v in versions.items() if k != axis))
            old = previous.get(key)
            if (
                old
                and old.run != r.run
                and old.date < r.date
                and old.version_label(axis) != r.version_label(axis)
            ):
                timeline.extend(advisor_stats.contrast(old, r, axis))
            previous[key] = r
    for key, group in precision.items():
        axis = key[0]

        def bits(r, axis=axis):
            value = r.version_label(axis).upper()
            if value in {"F16", "BF16", "F32"}:
                return int(value[-2:])
            match = re.match(r"I?Q(\d+)", value)
            return int(match[1]) if match else 0

        largest = max(group, key=bits)
        for other in group:
            if axis == "quantization" and other.digest == largest.digest:
                continue
            if 0 < bits(other) < bits(largest):
                tradeoffs.extend(advisor_stats.contrast(largest, other, axis))
    advisor_stats.adjust(timeline + tradeoffs)
    return timeline[::-1], tradeoffs


def _choices(records, bound):
    grouped = defaultdict(list)
    for row in records:
        if not row.sweep_ok:
            continue
        key = (
            row.run,
            row.common,
            row.named,
            row.revision,
            row.precision,
            row.kv,
            row.engine,
        )
        if row.suite == "performance":
            grouped[key, "batch", row.context, row.input_tokens].append(row)
            grouped[key, "context", row.batch].append(row)
        else:
            grouped[key, "concurrency", row.context, row.input_tokens].append(row)
    choices = []
    for key, rows in grouped.items():
        axis = key[1]
        if len(rows) < 2:
            continue
        allowed = [row for row in rows if not bound or row.p95 <= bound]
        if not allowed:
            continue

        def point(row, axis=axis):
            return row.context if axis == "context" else row.width

        winner = max(
            allowed,
            key=lambda row: (row.context if axis == "context" else row.speed, -row.p95),
        )
        points = [
            {
                "value": point(r),
                "throughput_tps": r.speed,
                "p95_s": r.p95,
                "eligible": r in allowed,
            }
            for r in sorted(rows, key=point)
        ]
        if len({p["value"] for p in points}) != len(rows):
            continue
        choices.append(
            {
                "id": community._digest(key),
                "model": winner.label,
                "run": winner.run,
                "axis": axis,
                "backend": winner.backend,
                "suite": winner.suite,
                "value": point(winner),
                "context": winner.context,
                "batch": winner.batch,
                "quantization": winner.quant,
                "kv": winner.kv,
                "points": points,
                "p95_s": winner.p95,
                "throughput_tps": winner.speed,
            }
        )
    return choices[::-1]


def _models(records, need):
    """Score a use case only on the exact same questions and settings."""
    cohorts = defaultdict(dict)
    for r in records:
        scores = r.observations.get("accuracy")
        if not scores or r.suite not in NEEDS[need]:
            continue
        key = community._digest([r.workload, r.fixed[1:], r.os, r.version, r.engine])
        cohorts[key][r.named, r.revision, r.kv, r.precision] = {
            "model": r.label,
            "backend": r.backend,
            "context": r.context,
            "suite": r.suite,
            "run": r.run,
            "id": r.id,
            "cohort": key[:16],
            "cases": len(scores),
            "accuracy": fmean(scores.values()),
            "kv": r.kv,
            "quantization": r.quant,
        }
    results = []
    for variants in cohorts.values():
        top = max(v["accuracy"] for v in variants.values())
        for item in sorted(variants.values(), key=lambda v: -v["accuracy"]):
            item["recommended"] = len(variants) > 1 and item["accuracy"] == top
            results.append(item)
    return results


def analyze(reports, *, need="chat", language="zh", goal="balanced", **options):
    from .advisor_tuning import recommend

    if goal not in GOALS:
        raise ValueError("Invalid tuning goal")
    prices = _prices(options)
    if need not in NEEDS or language not in _LANGUAGES:
        raise ValueError("Invalid need or language")
    records, skipped, runs, synthetic = _collect(reports)
    timeline, tradeoffs = _comparisons(records)
    cost = costs(prices)
    if prices["watts"] is None and not synthetic:
        for r in reversed(records):
            if (
                r.verified
                and r.sweep_ok
                and r.suite == "performance"
                and r.batch == 1
                and r.energy
            ):
                cost = costs(
                    prices,
                    r.energy,
                    source=r.meter,
                    run=r.run,
                    model=r.label,
                    rate=r.speed,
                )
                break
    return {
        "status": "complete",
        "runs": runs,
        "synthetic": synthetic,
        "skipped": skipped,
        "need": need,
        "settings": prices,
        "goal": goal,
        "recommendations": recommend(records, goal, need, prices["max_p95"]),
        "choices": _choices(records, prices["max_p95"]),
        "costs": cost,
        "models": _models(records, need),
        "timeline": timeline,
        "tradeoffs": tradeoffs,
        "caveat": _NOTES[_LANGUAGES.index(language)],
    }


def _history(home, chosen):
    path = Path(home) / "lab.sqlite3"
    ids = (
        list(dict.fromkeys(s.strip() for s in chosen.split(",")))
        if chosen is not None
        else []
    )
    if ids and (not all(ids) or len(ids) > 64):
        raise ValueError("Select 1–64 runs")
    if not path.exists():
        if ids:
            raise ValueError("No Lab history")
        return
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if ids:
            for run in ids:
                row = db.execute(
                    "SELECT data FROM sessions WHERE id=?", (run,)
                ).fetchone()
                if not row:
                    raise ValueError("Unknown Lab run")
                yield json.loads(row[0])
        else:
            query = """SELECT data FROM sessions WHERE json_extract(meta,'$.synthetic')=0
                       AND json_extract(meta,'$.status')='complete' ORDER BY created DESC LIMIT 64"""
            for (data,) in db.execute(query):
                yield json.loads(data)


def _sweep(args, home):
    from . import cli, lab_cli

    parallel = args.backend not in ("mlx", "ollama")
    if not parallel and (args.concurrencies or args.batches):
        raise ValueError("Managed MLX and Ollama support serial text only")
    suites = ["performance"]
    if parallel:
        suites.append("stress")
    task = NEEDS[args.need][0]
    if args.need == "vision" and args.backend in ("gguf", "mlx", "ollama"):
        raise ValueError("Vision requires a compatible local service")
    if args.need == "agent" and not parallel:
        raise ValueError("A tool-capable backend is required")
    suites.append(task)
    options = [
        "lab-preview" if args.dry_run else "lab",
        "--backend",
        args.backend,
        "--contexts",
        args.contexts,
        "--repeat",
        str(args.repeat),
        "--language",
        args.language,
    ]
    for model in args.model:
        options += ["--model", model]
    for suite in suites:
        options += ["--suite", suite]
    if args.url:
        options += ["--url", args.url]
    if args.kv_types:
        options += ["--kv-types", args.kv_types]
    if args.quant_sweep:
        options.append("--quant-sweep")
    if parallel:
        options += [
            "--concurrencies",
            args.concurrencies or "1,2,4",
            "--batches",
            args.batches or "1,2,4",
        ]
    request = cli.arguments(options)
    if args.dry_run:
        from . import lab_tools

        # No lasting files are created by a preview.
        path = Path(home) / "lab.sqlite3"
        with closing(
            sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
            if path.exists()
            else sqlite3.connect(":memory:")
        ) as db:
            if not path.exists():
                db.execute("CREATE TABLE sessions (data TEXT, created TEXT)")
            return {
                "status": "preview",
                "suites": suites,
                "plan": lab_tools.preview(request, db),
            }
    request._advisor = True
    report = lab_cli.dispatch(request, home)
    result = analyze(
        [report],
        need=args.need,
        language=args.language,
        goal=args.goal,
        **_options(args),
    )
    if args.verify and result["recommendations"]:
        from .advisor_tuning import retest

        index = result["recommendations"][0]["row"]
        label = report["rows"][index]["variant"]["model"]
        names = lab_models.select(args.backend, args.model, args.url, args.quant_sweep)
        target = next(
            (m for m in names if lab_models.label(args.backend, m) == label), None
        )
        result["verification"] = retest(
            report, index, home, target, args.url, args.goal, False, bound=args.max_p95
        )
    return dict(result, status=report["status"], suites=suites)


def _options(args):
    return {key: getattr(args, key) for key in _DEFAULTS}


def handle(args, home):
    _prices(_options(args))
    if args.command == "optimize":
        return _sweep(args, home)
    return analyze(
        _history(home, args.runs),
        need=args.need,
        language=args.language,
        goal=args.goal,
        **_options(args),
    )
