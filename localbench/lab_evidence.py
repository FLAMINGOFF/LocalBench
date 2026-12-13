"""Evidence gates shared by Lab measurements and reports.

Chunk times stay in-process. A numeric summary only crosses the report boundary.
"""

from __future__ import annotations

from itertools import pairwise
from statistics import fmean, median, pstdev


def percentiles(values):
    ordered = sorted(values)
    n = len(ordered)
    result = dict(
        n=n, p50=median(ordered), p99_supported=n >= 100, p999_supported=n >= 1000
    )
    for pct in (90, 95, 99):
        result[f"p{pct}"] = ordered[(n * pct - 1) // 100]
    # Keep the historical empirical p99; never promote the maximum of
    # a handful of successes into a displayed 99.9th percentile.
    result["p999"] = ordered[(n * 999 - 1) // 1000] if n >= 1000 else None
    return result


def stream_gaps(times):
    """Times are arrival seconds for nonblank visible text, not token timestamps."""
    if len(times) < 2:
        return {}
    gaps = [b - a for a, b in pairwise(times)]
    if min(gaps) < 0:
        return {}
    stats = percentiles(gaps)
    result = dict(
        stream_gap_count=len(gaps),
        stream_gap_mean_s=fmean(gaps),
        stream_gap_max_s=max(gaps),
    )
    if len(gaps) >= 2:
        result["stream_jitter_s"] = pstdev(gaps)
    if len(gaps) >= 20:
        result["stream_gap_p95_s"] = stats["p95"]
    if stats["p99_supported"]:
        result["stream_gap_p99_s"] = stats["p99"]
    if stats["p999_supported"]:
        result["stream_gap_p999_s"] = stats["p999"]
    return result


def endurance(row, settings):
    duration = settings.get("duration", 0)
    tier = 24 if duration >= 86400 else 8 if duration >= 28800 else None
    if not tier:
        return
    windows = row.get("windows", [])
    telemetry = row.get("telemetry", {})
    samples = telemetry.get("samples", [])
    stamps = [s["elapsed_s"] for s in samples]
    interval = telemetry.get("interval_s", 1)
    gaps = [b - a for a, b in pairwise([0, *stamps, telemetry.get("duration_s", 0)])]
    failures = []
    if row["variant"]["backend"] == "demo":
        failures.append("synthetic")
    if (
        row["status"] != "complete"
        or row.get("errors")
        or row.get("unverified")
        or row.get("paused")
    ):
        failures.append("interrupted")
    if len(windows) != settings["repeat"] or any(
        w["elapsed_s"] < duration
        or w["requests"] < 2
        or (w.get("completion_tokens") or 0) <= 0
        for w in windows
    ):
        failures.append("insufficient_work")
    if (
        not stamps
        or max(gaps) > 2 * interval
        or min(gaps) < 0
        or telemetry.get("duration_s", 0) < duration * settings["repeat"]
        or interval > 60
        or abs(telemetry.get("clock_drift_s", 0)) > 5
    ):
        failures.append("monitor_gap")
    if telemetry.get("pressure_onset") or telemetry.get("thermal_state") == "critical":
        failures.append("pressure")
    row["endurance"] = dict(
        hours=tier,
        verified=not failures,
        reasons=failures,
        longest_gap_s=max(gaps),
        requests=sum(w["requests"] for w in windows),
    )


def _fingerprint(row):
    if (
        row.get("status") != "complete"
        or row.get("unverified")
        or row.get("errors")
        or row.get("paused")
    ):
        return None
    identity = row.get("identity", {})
    if not identity.get("digest") or not row.get("workload"):
        return None
    counts = []
    for sample in row["samples"]:
        for call in sample["calls"]:
            if None in (call.get("prompt_tokens"), call.get("completion_tokens")):
                return None
            counts.append(
                tuple(
                    call.get(k)
                    for k in (
                        "prompt_tokens",
                        "completion_tokens",
                        "cache_hits",
                        "generation_source",
                    )
                )
            )
    if not counts:
        return None
    keys = (
        "digest",
        "manifest_digest",
        "draft_digest",
        "binary_digest",
        "version",
        "template",
        "tokenizer",
        "kv_active",
        "engine",
    )
    return (
        row["suite"],
        row["variant"],
        row["workload"],
        tuple(identity.get(k) for k in keys),
        counts,
    )


def pair_power(current, baseline):
    """Compare the exact observed workload, direction always battery relative to AC."""
    for row in current["rows"]:
        row.pop("power_comparison", None)
    match = 0
    keys = (
        "seed",
        "repeat",
        "warmup",
        "temperature",
        "top_p",
        "top_k",
        "think",
        "duration",
    )
    if (
        not current["synthetic"]
        and not baseline["synthetic"]
        and current["version"] == baseline["version"]
        and current["device"] == baseline["device"]
        and all(current["settings"].get(k) == baseline["settings"].get(k) for k in keys)
    ):
        other = {(r["suite"], r["model"]): r for r in baseline["rows"]}
        for row in current["rows"]:
            ref = other.get((row["suite"], row["model"]))
            source = row.get("telemetry", {}).get("power_source")
            if not ref or {source, ref.get("telemetry", {}).get("power_source")} != {
                "ac",
                "battery",
            }:
                continue
            key = _fingerprint(row)
            if not key or _fingerprint(ref) != key:
                continue
            ac, battery = (row, ref) if source == "ac" else (ref, row)
            deltas = {}
            for metric in (
                "generation_tps",
                "ttft_s",
                "total_s",
                "throughput_tps",
                "joules_per_token",
            ):
                if metric == "joules_per_token":
                    scope = ac["telemetry"].get("sources", {}).get("power_w")
                    if not scope or scope != battery["telemetry"].get(
                        "sources", {}
                    ).get("power_w"):
                        continue
                a = ac["metrics"].get(metric, {})
                b = battery["metrics"].get(metric, {})
                if a.get("mean") and b.get("mean") is not None and a["n"] == b["n"]:
                    deltas[metric] = (b["mean"] / a["mean"] - 1) * 100
            if deltas:
                row["power_comparison"] = deltas
                match += 1
    current["power_pair"] = dict(run=baseline["run"], matched=match)
