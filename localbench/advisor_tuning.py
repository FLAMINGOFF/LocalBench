"""Within-run recommendations and an independent check of the selected setting."""

from __future__ import annotations

import json
import math
from collections import defaultdict
from statistics import fmean

from . import advisor, lab_models

TASKS = {s[0] for s in advisor.NEEDS.values()}


def recommend(records, goal, need, bound):
    groups = defaultdict(list)
    for r in records:
        if r.identity.get("draft_digest"):
            continue
        if (bound and (not r.p95 or r.p95 > bound)) or r.repeats < 2:
            continue
        if goal == "quality":
            if (
                r.suite not in advisor.NEEDS[need]
                or r.suite not in TASKS
                or not r.observations.get("accuracy")
            ):
                continue
            key = (r.run, r.workload, r.signature, r.width)
        elif r.sweep_ok:
            if goal == "efficiency" and not r.energy:
                continue
            key = (r.run, r.workload, r.named, r.revision, r.kv, r.engine)
            if goal == "context":
                key += (r.width,)
            else:
                key += (r.context, r.input_tokens)
            if goal == "efficiency":
                key += (r.meter,)
        else:
            continue
        groups[key].append(r)
    result = []
    for rows in groups.values():
        variants = {(r.context, r.named, r.revision, r.kv, r.width) for r in rows}
        if len(rows) < 2 or len(variants) != len(rows):
            continue

        def score(r, goal=goal, rows=rows):
            if goal == "quality":
                return fmean(r.observations["accuracy"].values())
            if goal == "context":
                return r.context
            if goal == "efficiency":
                return 1 / r.energy
            if goal == "latency":
                return -r.p95
            if goal == "throughput":
                return r.speed
            return math.sqrt(
                (r.speed / max(o.speed for o in rows))
                * (min(o.p95 for o in rows) / r.p95)
            )

        winner = max(rows, key=lambda r: (score(r), -r.width))
        result.append(
            {
                "id": winner.id,
                "run": winner.run,
                "row": winner.index,
                "model": winner.label,
                "backend": winner.backend,
                "context": winner.context,
                "kv": winner.kv,
                "width": winner.width,
                "suite": winner.suite,
                "score": abs(score(winner)),
                "max_p95": bound,
                "candidates": len(rows),
                "throughput_tps": winner.speed,
                "p95_s": winner.p95,
                "quantization": winner.quant,
                "support": winner.repeats,
                "goal": goal,
                "status": "candidate",
            }
        )
    return result[::-1]


def _row(report, index):
    if not 0 <= index < len(report["rows"]):
        raise ValueError("Invalid zero-based row")
    row = report["rows"][index]
    if (
        report["status"] != "complete"
        or row["status"] != "complete"
        or row.get("errors")
        or row.get("unverified")
    ):
        raise ValueError("Select a complete row")
    v = row["variant"]
    if (
        row["suite"] not in TASKS | {"performance", "stress"}
        or v.get("draft")
        or report["settings"].get("judge_model")
    ):
        raise ValueError(
            "Only standalone tuning rows without drafts or judges are supported"
        )
    return row, v, report["settings"]


def parameters(report, index, runtime, out=None):
    """Copyable, shell-free parameter templates. Never embed user model strings."""
    row, v, s = _row(report, index)
    n = v["context"]
    limit = v["output_tokens"]
    temp, p, k, seed = [
        s.get(key, default)
        for key, default in (
            ("temperature", 0),
            ("top_p", 1),
            ("top_k", 0),
            ("seed", 42),
        )
    ]
    width = v["concurrency"] if row["suite"] == "stress" else v.get("batch") or 1
    kv = v.get("kv_type")
    common = {"temperature": temp, "top_p": p, "top_k": k, "seed": seed}
    if runtime == "ollama":
        content = {
            "model": "MODEL",
            "prompt": "PROMPT",
            "stream": True,
            "options": dict(num_ctx=n, num_predict=limit, **common),
        }
        form = "POST /api/generate"
    elif runtime == "llama.cpp":
        content = [
            "llama-server",
            "--model",
            "MODEL",
            "--ctx-size",
            str(n * width),
            "--parallel",
            str(width),
            "--temp",
            str(temp),
            "--top-p",
            str(p),
            "--top-k",
            str(k),
            "--seed",
            str(seed),
            "--predict",
            str(limit),
        ]
        if kv:
            content += [
                "--flash-attn",
                "on",
                "--cache-type-k",
                kv,
                "--cache-type-v",
                kv,
            ]
        form = "argv"
    elif runtime == "mlx":
        content = [
            "mlx_lm.generate",
            "--model",
            "MODEL",
            "--prompt",
            "PROMPT",
            "--max-tokens",
            str(limit),
            "--temp",
            str(temp),
            "--top-p",
            str(p),
            "--top-k",
            str(k),
            "--seed",
            str(seed),
        ]
        form = "argv"
    elif runtime == "lmstudio":
        content = {
            "model": "MODEL",
            "messages": [{"role": "user", "content": "PROMPT"}],
            "max_tokens": limit,
            "temperature": temp,
            "top_p": p,
            "stream": True,
        }
        form = "POST /v1/chat/completions"
    else:
        raise ValueError("Unknown template")
    text = json.dumps(content, indent=2, allow_nan=False)
    if out:
        from .cli import save

        save(out.expanduser(), text + "\n")
    manual = []
    if runtime != "llama.cpp":
        if kv:
            manual.append("KV " + kv)
        if width > 1:
            manual.append("load clients ×" + str(width))
    if runtime in ("mlx", "lmstudio"):
        manual.append("context " + str(n))
    if runtime == "lmstudio":
        manual.extend(["top_k " + str(k), "seed " + str(seed)])
    if s.get("think"):
        manual.append("thinking")
    return {
        "runtime": runtime,
        "form": form,
        "text": text,
        "manual": manual,
        "synthetic": report["synthetic"],
        "same_runtime": runtime
        == {"gguf": "llama.cpp", "ollama-api": "ollama"}.get(
            v["backend"], v["backend"]
        ),
    }


def retest(report, index, home, model, url, goal, dry_run=False, *, bound=None):
    from . import cli, lab_cli

    row, v, s = _row(report, index)
    backend = v["backend"]
    if backend in ("mlx", "gguf") and not model:
        raise ValueError("Reselect the original local model path with --model")
    model = model or v["model"]
    if lab_models.label(backend, model) != v["model"]:
        raise ValueError("Model label changed")
    args = ["lab", "--model", model, "--backend", backend, "--suite", row["suite"]]
    if url:
        args += ["--url", url]
    for k in (
        "repeat",
        "seed",
        "warmup",
        "temperature",
        "top_p",
        "top_k",
        "timeout",
        "task_language",
        "difficulty",
        "limit",
        "power_source",
    ):
        if s.get(k) is not None:
            args += ["--" + k.replace("_", "-"), str(s[k])]
    if s.get("think"):
        args.append("--think")
    args += [
        "--context",
        str(v["context"]),
        "--concurrency",
        str(v["concurrency"]),
        "--input-tokens",
        str(v["input_tokens"]),
        "--output-tokens",
        str(v["output_tokens"]),
    ]
    if s.get("contexts"):
        args += ["--contexts", str(v["context"])]
    if v.get("kv_type"):
        args += ["--kv-types", v["kv_type"]]
    if v.get("batch") and row["suite"] == "performance":
        args += ["--batches", str(v["batch"])]
    request = cli.arguments(args)
    if dry_run:
        return {
            "status": "preview",
            "backend": backend,
            "suite": row["suite"],
            "context": v["context"],
            "repeat": s["repeat"],
        }
    request._advisor = True
    new = lab_cli.dispatch(request, home)
    result = {
        "status": new["status"],
        "run": new["run"],
        "synthetic": new["synthetic"],
        "verified": False,
        "reason": "incompatible",
    }
    if new["status"] != "complete":
        return result
    a = advisor.Record(report, row, index)
    b = advisor.Record(new, new["rows"][0], 0)
    if not ((a.verified and b.verified) or (report["synthetic"] and new["synthetic"])):
        return result

    def key(r):
        return (
            r.named,
            r.revision,
            r.backend,
            r.signature,
            r.context,
            r.precision,
            r.os,
            r.engine,
            r.version,
            r.kv,
            r.width,
            r.common,
            r.input_tokens,
        )

    if (
        report["run"] == new["run"]
        or not a.signature
        or key(a) != key(b)
        or min(a.repeats, b.repeats) < 2
    ):
        return result
    if bound and (not b.p95 or b.p95 > bound):
        return dict(result, reason="latency_limit")
    if goal == "quality":
        if not b.observations.get("accuracy"):
            return result
        before, after = (fmean(r.observations["accuracy"].values()) for r in (a, b))
        stable = after >= before - 0.05
    else:
        if not a.sweep_ok or not b.sweep_ok:
            return result
        before, after = a.speed, b.speed
        stable = b.speed >= a.speed * 0.90
        if goal == "efficiency":
            if not a.energy or not b.energy or a.meter != b.meter:
                return result
            before, after = 1 / a.energy, 1 / b.energy
            stable = after >= before * 0.9
        if goal in ("latency", "balanced"):
            before, after = a.p95, b.p95
            stable = (stable or goal == "latency") and after <= before * 1.1
    return dict(
        result,
        before=before,
        after=after,
        verified=stable and not new["synthetic"],
        reason="synthetic" if new["synthetic"] else "stable" if stable else "degraded",
    )
