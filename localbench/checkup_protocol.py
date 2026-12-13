"""Versioned, offline checkup protocol. Only measurements from a managed session can score."""
from __future__ import annotations

import hashlib
import json
import math
import re
import statistics

from . import suites, tasks

WEIGHTS = {"inference": 25, "quality": 25, "long_context": 15, "efficiency": 15,
           "stability": 10, "agent": 10}
BACKENDS = ("gguf", "mlx", "ollama")
WINDOW = 8192
SEED = 42
INPUT = 512
OUTPUT = 128
REPEATS = 10
LONG = ("retrieval-01", "retrieval-04", "retrieval-07")
BANKS = {"quality": ("math", "logic", "code"), "agent": ("tools", "agent")}
CASES = 2
MODES = {"quick": (3, 1), "standard": (REPEATS, CASES), "pro": (20, 4)}
MODEL_WEIGHTS = {"quality": 50, "long_context": 30, "agent": 20}
PORTABLE = (
    'Use only the listed functions. For one call output exactly a JSON object '
    '{"name":"function_name","arguments":{}}. No prose or markdown around a call. '
    'After receiving all required results, output only the requested final answer. '
    'The following JSON includes the function schemas and conversation so far.\n'
)


def fingerprint(value):
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def digest(value):
    if isinstance(value, str):
        value = value.removeprefix("sha256:").lower()
        if re.fullmatch("[0-9a-f]{64}", value):
            return value
    return None


def cases(axis, mode="standard"):
    if axis == "agent" and mode == "quick":
        return []
    count = CASES if axis == "agent" else MODES[mode][1]
    return [item for bank in BANKS[axis] for item in tasks.iter_cases(bank, seed=SEED, limit=count)]


def portable(chat):
    """Evaluate function selection via text. Never execute returned calls."""
    def ask(messages, *, tools, **options):
        prompt = PORTABLE + tasks._json({"tools": tools, "messages": messages})
        result = chat([{"role": "user", "content": prompt}], **options)
        try:
            value = tasks._parse(result.get("text"))
        except (ValueError, TypeError, OverflowError, RecursionError):
            return result
        if (not isinstance(value, dict) or set(value) != {"name", "arguments"}
                or type(value["name"]) is not str or not isinstance(value["arguments"], dict)):
            return result
        return {**result, "text": "", "tool_calls": [{"type": "function", "function": value}]}
    return ask


def protocol(mode="standard", agent_mode="native"):
    retrieval = list(LONG) if mode == "standard" else (
        [f"retrieval-{i:02}" for i in range(1, 10)] if mode == "pro" else [])
    if agent_mode not in ("native", "portable"):
        raise ValueError("Unknown tool protocol")
    config = {
        "mode": mode, "agent_mode": agent_mode,
        "portable_prompt": fingerprint(PORTABLE) if agent_mode == "portable" else None,
        "model_weights_pct": dict(MODEL_WEIGHTS),
        "id": "LocalBench-Checkup-2", "artifact": "managed local, SHA-256 pinned per cohort",
        "context": WINDOW, "concurrency": 1, "warmups": 1, "input_tokens": INPUT,
        "output_tokens": OUTPUT, "repeats": MODES[mode][0], "seed": SEED, "temperature": 0, "top_k": 0, "top_p": 1.0, "think": False,
        "cache": "managed default, fresh prompts", "prompt_generator": "story-v1",
        "retrieval": retrieval, "retrieval_version": suites.VERSION,
        "task_version": tasks.VERSION,
        "cases": {k: [i["digest"] for i in cases(k, mode)] for k in BANKS},
        "weights_pct": dict(WEIGHTS), "targets": {"generation_tps": 100, "ttft_s": 0.5,
                                           "joules_per_token": 0.25, "stability_cv": 0.30},
    }
    return {**config, "fingerprint": fingerprint(config)}


def positive(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def _fraction(rows, count):
    if len(rows) == count and all(r["status"] in ("pass", "fail") for r in rows):
        return sum(r["status"] == "pass" for r in rows) * 100 / count
    return None


def _scores(data):
    result = dict.fromkeys(WEIGHTS)
    identity = data.get("identity", {})
    profile = data.get("protocol") or {}
    mode = profile.get("mode")
    agent_mode = profile.get("agent_mode")
    if mode not in MODES or agent_mode not in ("native", "portable"):
        return result
    if (data.get("source") != "local" or data.get("synthetic") is not False
            or identity.get("managed") is not True or profile != protocol(mode, agent_mode)
            or identity.get("digest") != data.get("reference")
            or identity.get("context") != WINDOW or identity.get("concurrency") != 1
            or identity.get("backend") not in BACKENDS or not digest(identity.get("digest"))
            or not data.get("released") or data.get("status") != "completed"):
        return result
    for axis in BANKS:
        rows = data[axis]
        expected = profile["cases"][axis]
        if axis == "agent" and (not rows or any(r.get("method") != agent_mode for r in rows)):
            continue
        if expected and [r["digest"] for r in rows] == expected:
            result[axis] = _fraction(rows, len(expected))
    rows = data["contexts"][0]["cases"] if data["contexts"] else []
    if (rows and [r["id"] for r in rows] == profile["retrieval"] and data["contexts"][0]["context"] == WINDOW
            and all(r["length"] == "verified" for r in rows)):
        result["long_context"] = _fraction(rows, len(profile["retrieval"]))
    samples = data["samples"]
    if len(samples) != profile["repeats"] or not all(
        s["prompt_tokens"] == s["expected"] == INPUT and s["completion_tokens"] == OUTPUT
        and s["visible"] and s["truncated"] is False and s["context"] == WINDOW and s["cache_hits"] in (0, None)
        for s in samples
    ):
        return result
    target = data["protocol"]["targets"]
    tps = [s["generation_tps"] for s in samples]
    ttft = [s["ttft_s"] for s in samples]
    if all(map(positive, tps)) and all(s["generation_source"] in ("server", "native") for s in samples):
        if all(map(positive, ttft)):
            result["inference"] = (70 * min(1, statistics.median(tps) / target["generation_tps"])
                                   + 30 * min(1, target["ttft_s"] / statistics.median(ttft)))
        memory = data["memory"]
        if mode != "quick" and memory.get("samples", 0) > 0 and memory.get("swap_growth") is not None:
            cv = statistics.pstdev(tps) / statistics.mean(tps)
            result["stability"] = 100 * max(0, 1 - cv / target["stability_cv"])
            if memory.get("pressure_stop") or memory["swap_growth"] > 0:
                result["stability"] = 0
    energy = data["telemetry"]
    jpt = energy.get("joules_per_token")
    if (positive(jpt) and energy.get("sources", {}).get("power_w")
            and energy.get("energy_coverage_pct", 0) >= 99.999):
        result["efficiency"] = 100 * min(1, target["joules_per_token"] / jpt)
    return result


def _missing(data, axis):
    profile = data["protocol"]
    if data.get("hardware_only"):
        return "hardware_only"
    if data["status"] != "completed":
        return data["status"]
    if profile.get("mode") == "quick" and axis in ("stability", "agent", "long_context"):
        return "quick_excluded"
    if axis == "agent":
        return "tools_unsupported"
    if axis == "quality":
        return "unknown_case"
    if axis == "long_context":
        return "unverified_length"
    samples = data["samples"]
    if any(r.get("expected") is None for r in samples):
        return "no_tokenizer"
    if any(r.get("prompt_tokens") != INPUT or r.get("context") != WINDOW or
           r.get("truncated") is not False for r in samples):
        return "unverified_length"
    if any(r.get("cache_hits") for r in samples):
        return "cache_hit"
    if any(r.get("completion_tokens") != OUTPUT or not r.get("visible") for r in samples):
        return "short_output"
    if axis == "efficiency":
        return "power_incomplete"
    if axis == "stability" and data["memory"].get("swap_growth") is None:
        return "memory_unverified"
    return "native_timing_missing"


def evaluate(data):
    scores = _scores(data)
    data["scores"] = [{"axis": k, "weight": WEIGHTS[k], "value": round(v, 2) if v is not None else None}
                      for k, v in scores.items()]
    data["missing_reasons"] = {k: _missing(data, k) for k, v in scores.items() if v is None}
    data["missing"] = list(data["missing_reasons"])
    data["model_score"] = None
    if all(scores[k] is not None for k in MODEL_WEIGHTS):
        data["model_score"] = round(sum(scores[k] * w for k, w in MODEL_WEIGHTS.items()) / 100, 2)
    data["overall"] = data["grade"] = None
    if all(v is not None for v in scores.values()):
        data["overall"] = round(sum(scores[k] * w for k, w in WEIGHTS.items()) / 100, 2)
        data["grade"] = next(band for cutoff, band in [(90, "S"), (80, "A"), (65, "B"), (50, "C"), (0, "D")]
                             if data["overall"] >= cutoff)
    parts = [data["protocol"]["fingerprint"], data["identity"],
             [s["digest"] for s in data["samples"]], [r["digest"] for r in data["contexts"][0]["cases"]]
             if data["contexts"] else []]
    data["fingerprint"] = fingerprint(parts)
    data["cohort"] = fingerprint([data["fingerprint"], data["chip"], data["physical"]])
    for name in ("generation_tps", "ttft_s"):
        values = [s[name] for s in data["samples"] if positive(s[name])]
        data[name] = statistics.median(values) if values else None


def regressions(current, previous):
    """Changes are alerts for re-testing, never attributed to a specific cause."""
    if (not previous or current["cohort"] != previous["cohort"]
            or any(item["source"] != "local" or item["status"] != "completed" or not item["released"]
                   for item in [previous, current])):
        return []
    now, before = ({r["axis"]: r["value"] for r in item["scores"]} for item in [current, previous])
    alerts = []
    if now["inference"] is not None and before["inference"] is not None:
        for key, sign in [("generation_tps", -1), ("ttft_s", 1)]:
            a, b = previous[key], current[key]
            if positive(a) and positive(b) and sign * (b / a - 1) >= 0.1 - 1e-10:
                alerts.append(dict(metric=key, before=a, after=b, change=round((b/a - 1) * 100, 2), unit="%"))
    for k in WEIGHTS:
        if k == "efficiency" and (current["telemetry"].get("sources", {}).get("power_w")
                                  != previous["telemetry"].get("sources", {}).get("power_w")):
            continue
        if now[k] is not None and before[k] is not None and before[k] - now[k] >= 5:
            alerts.append(dict(metric=k, before=before[k], after=now[k],
                               change=round(now[k] - before[k], 2), unit="pt"))
    return alerts
