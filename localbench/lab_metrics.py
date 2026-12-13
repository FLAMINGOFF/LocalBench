"""Lab measurements. Independent experimental units are repetitions, not tokens."""
from __future__ import annotations

import math
import random
from collections import defaultdict
from statistics import fmean, median


def describe(values):
    """95% percentile bootstrap of the mean. Never invent an interval for n=1."""
    values = sorted(values)
    n = len(values)
    stat = dict(n=n, mean=None, low=None, high=None, median=None, p95=None)
    if n:
        stat.update(mean=fmean(values), median=median(values), p95=values[math.ceil(n * .95) - 1])
    if n >= 2:
        if values[0] == values[-1]:
            stat.update(low=values[0], high=values[0])
        else:
            rng = random.Random(42)
            means = sorted(fmean(rng.choices(values, k=n)) for _ in range(2000))
            stat.update(low=means[49], high=means[1949])
    return stat


def measurements(call):
    fields = ("ttft_s", "generation_tps", "total_s", "prompt_tokens", "completion_tokens",
              "prompt_tps", "input_tps", "peak_memory", "reasoning_tokens", "cache_hits")
    return {key: call[key] for key in fields if type(call.get(key)) in (int, float)
            and math.isfinite(call[key]) and call[key] >= 0}


def summarize(row):
    samples = row["samples"]
    times = []
    groups = defaultdict(lambda: defaultdict(list))
    for entry in samples:
        repeat = entry["repeat"]
        status = entry["status"]
        groups["error_rate"][repeat].append(int(status == "error"))
        if status in ("pass", "fail"):
            groups["accuracy"][repeat].append(int(status == "pass"))
        if status == "error":
            continue
        for measurement in entry["calls"]:
            for name, value in measurement.items():
                if type(value) in (float, int):
                    groups[name][repeat].append(value)
            if "total_s" in measurement:
                times.append(measurement["total_s"])
    for wave in row.get("waves", []):
        for key in ("throughput_tps", "requests_s", "wall_s"):
            if wave.get(key) is not None:
                groups[key][wave["repeat"]].append(wave[key])
    row["metrics"] = {k: describe([fmean(v) for v in rounds.values()]) for k, rounds in groups.items()}
    if times:
        times.sort()
        row["latency_s"] = dict(n=len(times), p50=median(times), p95=times[math.ceil(len(times) * .95) - 1])
    row.update(count=len(samples),
               passed=sum(x["status"] == "pass" for x in samples),
               judged=sum(x["status"] in ("pass", "fail") for x in samples),
               unverified=sum(x["status"] == "unverified" for x in samples),
               errors=sum(x["status"] == "error" for x in samples))
    if row["errors"]:
        row["reason"] = next(x["reason"] for x in samples if x["status"] == "error")
        row["status"] = "failed" if row["errors"] == row["count"] else "partial"
    if row["status"] == "failed" and not row["errors"]:
        row["errors"] = 1
    return row


def compare(rows, row):
    """Within-suite deltas against the first successfully completed model."""
    if row["status"] != "complete":
        return
    base = next((r for r in rows if r["suite"] == row["suite"] and r["status"] == "complete"), None)
    if base is None:
        return
    deltas = {}
    for key in ("generation_tps", "ttft_s", "total_s", "throughput_tps", "accuracy"):
        first = base["metrics"].get(key, {}).get("mean")
        current = row["metrics"].get(key, {}).get("mean")
        if first is not None and current is not None:
            deltas[key] = dict(difference=current - first,
                               percent=(current / first - 1) * 100 if first else None)
    row["comparison"] = dict(baseline=base["model"], metrics=deltas,
                             identical_workload=row.get("workload") == base.get("workload"))
