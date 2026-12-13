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
    fields = ("kv_tokens", "kv_occupancy_pct", "kv_growth_tokens", "prefill_power_w", "decode_power_w",
              "reasoning_fraction", "visible_tps", "ttft_s", "generation_tps", "total_s", "prompt_tokens", "completion_tokens",
              "prompt_tps", "input_tps", "peak_memory", "reasoning_tokens", "cache_hits",
              "draft_tokens", "accepted_tokens", "draft_acceptance", "items", "items_s", "mrr",
              "recall_at_1", "load_s", "cold_s", "warm_s", "cold_ttft_s", "warm_ttft_s")
    result = {key: call[key] for key in fields if type(call.get(key)) in (int, float)
            and math.isfinite(call[key]) and call[key] >= 0}
    tokens, thought = result.get("completion_tokens"), result.get("reasoning_tokens")
    if tokens and thought is not None and thought <= tokens:
        result["reasoning_fraction"] = thought / tokens
        if result.get("total_s"):
            result["visible_tps"] = (tokens - thought) / result["total_s"]
    return result


def _breakdown(samples):
    result = {}
    for key in ("language", "difficulty"):
        groups = defaultdict(list)
        for sample in samples:
            label = sample.get("details", {}).get(key)
            if label and sample["status"] in ("pass", "fail"):
                groups[label].append(sample["status"] == "pass")
        if groups:
            result[key] = {label: dict(judged=len(values), passed=sum(values), accuracy=fmean(values))
                           for label, values in groups.items()}
    return result


def _ranks(values):
    ordered = sorted(range(len(values)), key=values.__getitem__)
    ranks = [0] * len(values)
    i = 0
    while i < len(values):
        j = i + 1
        while j < len(values) and values[ordered[i]] == values[ordered[j]]:
            j += 1
        for index in ordered[i:j]:
            ranks[index] = (i + j + 1) / 2
        i = j
    return ranks


def summarize(row):
    samples = row["samples"]
    times, firsts = [], []
    pairs = defaultdict(list)
    groups = defaultdict(lambda: defaultdict(list))
    for entry in samples:
        repeat = entry["repeat"]
        status = entry["status"]
        groups["error_rate"][repeat].append(int(status == "error"))
        if status in ("pass", "fail"):
            groups["accuracy"][repeat].append(int(status == "pass"))
            if type(entry.get("details", {}).get("hallucinated")) is bool:
                groups["hallucination_rate"][repeat].append(int(entry["details"]["hallucinated"]))
        if status == "error":
            continue
        details = entry.get("details", {})
        for metric in ("judge_score", "ndcg_at_10", "recall_at_10", "wer", "cer", "anls"):
            if type(details.get(metric)) in (int, float) and math.isfinite(details[metric]):
                groups[metric][repeat].append(details[metric])
        if all(type(details.get(k)) in (int, float) for k in ("expected_similarity", "predicted_similarity")):
            pairs[repeat].append((details["expected_similarity"], details["predicted_similarity"]))
        if "items_s" in details:
            groups["items_s"][repeat].append(entry["details"]["items_s"])
        for measurement in entry["calls"]:
            for name, value in measurement.items():
                if name == "items_s" and "items_s" in entry.get("details", {}):
                    continue
                if type(value) in (float, int):
                    groups[name][repeat].append(value)
            if "ttft_s" in measurement:
                firsts.append(measurement["ttft_s"])
            if "total_s" in measurement:
                times.append(measurement["total_s"])
    for wave in row.get("waves", []):
        for key in ("throughput_tps", "requests_s", "wall_s"):
            if wave.get(key) is not None:
                groups[key][wave["repeat"]].append(wave[key])
    if pairs:
        from statistics import correlation
        for repeat, values in pairs.items():
            expected, observed = zip(*values, strict=True)
            if len(set(expected)) > 1 and len(set(observed)) > 1:
                groups["spearman"][repeat].append(correlation(_ranks(expected), _ranks(observed)))
    row["metrics"] = {k: describe([fmean(v) for v in rounds.values()]) for k, rounds in groups.items()}
    if firsts:
        firsts.sort()
        row["ttft_s"] = dict(n=len(firsts), p50=median(firsts))
        for pct in (90, 95, 99):
            row["ttft_s"][f"p{pct}"] = firsts[math.ceil(len(firsts) * pct / 100) - 1]
    if breakdown := _breakdown(samples):
        row["breakdown"] = breakdown
    identity = row.get("identity", {})
    if identity.get("experts") and identity.get("experts_per_token"):
        row["metrics"]["active_expert_fraction"] = describe([identity["experts_per_token"] / identity["experts"]])
    for key, val in row.get("telemetry", {}).get("trend", {}).items():
        row["metrics"][key] = describe([val])
    if times:
        times.sort()
        row["latency_s"] = dict(n=len(times), p50=median(times), p95=times[math.ceil(len(times) * .95) - 1])
    row.update(count=len(samples),
               passed=sum(x["status"] == "pass" for x in samples),
               judged=sum(x["status"] in ("pass", "fail") for x in samples),
               unverified=sum(x["status"] == "unverified" for x in samples),
               errors=sum(x["status"] == "error" for x in samples))
    if row["errors"] and row["status"] != "stopped":
        row["reason"] = next(x["reason"] for x in samples if x["status"] == "error")
        row["status"] = "failed" if row["errors"] == row["count"] else "partial"
    if row["status"] == "failed" and not row["errors"]:
        row["errors"] = 1
    for key in ("cpu_pct", "gpu_pct", "power_w", "temperature_c", "bandwidth_gbps", "bandwidth_pct"):
        stat = row.get("telemetry", {}).get("stats", {}).get(key, {})
        if stat.get("mean") is not None:
            row["metrics"][key] = describe([stat["mean"]])
    for key in ("energy_j", "joules_per_token"):
        value = row.get("telemetry", {}).get(key)
        if value is not None:
            row["metrics"][key] = describe([value])
    peak = row.get("telemetry", {}).get("stats", {}).get("memory_used_bytes", {}).get("max")
    if peak is not None:
        row["metrics"]["peak_memory_bytes"] = describe([peak])
    declines = [r["decline_pct"] for r in row.get("windows", []) if r["decline_pct"] is not None]
    if declines:
        row["metrics"]["decline_pct"] = describe(declines)
    return row


def compare(rows, row):
    """Within-suite deltas against the first successfully completed model."""
    if row["status"] != "complete":
        return
    eligible = [r for r in rows if r["suite"] == row["suite"] and r["status"] == "complete"]
    if not eligible:
        return
    variant = row.get("variant", {})

    def matches(r):
        return (r.get("workload") and r["workload"] == row.get("workload")
                and all(r.get("variant", {}).get(k) == variant.get(k) for k in ("context", "concurrency", "batch")))

    base = next((r for r in eligible if matches(r)), eligible[0])
    same = bool(matches(base))
    deltas = {}
    if same and row["suite"] in ("performance", "stress", "startup", "prefill", "decode", "mixed", "resident"):
        def observed(record):
            return [(c.get("prompt_tokens"), c.get("completion_tokens"), c.get("cache_hits"))
                    for s in record["samples"] for c in s["calls"]]
        left, right = observed(base), observed(row)
        same = left == right and all(a is not None and b is not None for a, b, _ in left)
    if same and not (row["unverified"] or base["unverified"]):
        for key in ("generation_tps", "ttft_s", "total_s", "throughput_tps", "accuracy",
                    "cold_s", "warm_s", "items_s", "mrr", "recall_at_1"):
            a, b = base["metrics"].get(key, {}), row["metrics"].get(key, {})
            if not a or not b or a["n"] != b["n"]:
                continue
            if key == "generation_tps" and _sources(base) != _sources(row):
                continue
            first, current = a["mean"], b["mean"]
            deltas[key] = dict(difference=current - first,
                               percent=(current / first - 1) * 100 if first else None)
    row["comparison"] = dict(baseline=base["model"], metrics=deltas, identical_workload=same)


def _sources(row):
    return {c.get("generation_source") for item in row["samples"] for c in item["calls"]
            if "generation_tps" in c}


def soak_window(samples, elapsed, repeat):
    """Compare first and last fifths; do not infer a thermal cause from timing alone."""
    speeds = [call["generation_tps"] for s in samples for call in s["calls"] if "generation_tps" in call]
    first = last = change = None
    if len(speeds) >= 5:
        span = max(1, len(speeds) // 5)
        first, last = fmean(speeds[:span]), fmean(speeds[-span:])
        if first > 0:
            change = (1 - last / first) * 100
    return dict(repeat=repeat, elapsed_s=elapsed, count=len(speeds), initial_tps=first, final_tps=last,
                decline_pct=change)


def curves(report):
    """Vary one axis at a time, leaving failures visible as gaps."""
    settings = report["settings"]
    results = []
    axes = {"context": "context", "concurrency": "concurrency", "kv": "kv_type",
            "runtime": "backend", "speculative": "draft", "batch": "batch"}
    for kind, field in axes.items():
        groups = defaultdict(list)
        for row in report["rows"]:
            v, suite = row["variant"], row["suite"]
            if kind == "concurrency" and suite not in ("stress", "mixed"):
                continue
            if kind == "runtime" and not settings.get("cross_runtime"):
                continue
            if kind == "runtime" and suite in ("soak", "long"):
                # Different generated document budgets are not necessarily the same input.
                continue
            if kind == "batch" and suite not in ("performance", "prefill", "decode", "embedding"):
                continue
            dimensions = ("backend", "model", "context", "concurrency", "kv_type", "draft", "batch")
            key = tuple(v.get(k) for k in dimensions if k != field and not (kind == "runtime" and k == "model"))
            groups[suite, key].append(row)
        for (suite, _), rows in groups.items():
            if len({r["variant"].get(field) for r in rows}) < 2:
                continue
            if kind in ("context", "concurrency", "batch"):
                rows.sort(key=lambda r: r["variant"][field])
            metric = {"prefill": "input_tps", "decode": "generation_tps", "mixed": "throughput_tps",
                      "resident": "throughput_tps", "stress": "throughput_tps", "startup": "cold_s", "embedding": "items_s",
                      "reranker": "items_s", "performance": "generation_tps",
                      "soak": "generation_tps"}.get(suite, "accuracy")
            if kind == "batch" and suite in ("performance", "decode"):
                metric = "throughput_tps"
            if metric == "input_tps" and not any(metric in r["metrics"] for r in rows):
                metric = "ttft_s"
            if metric == "generation_tps" and not any(metric in r["metrics"] for r in rows):
                metric = "total_s"
            points = []
            for i, row in enumerate(rows):
                v = row["variant"]
                raw = v[field]
                name = str(raw or "baseline")
                if kind == "runtime":
                    name = f"{v['backend']} · {v['model']}"
                valid = row["status"] == "complete" and not row["unverified"]
                m = row["metrics"]
                points.append(dict(x=raw if isinstance(raw, int) else i + 1, label=name,
                                   y=m.get(metric, {}).get("mean") if valid else None,
                                   ttft_s=m.get("ttft_s", {}).get("mean"),
                                   p95_s=row.get("latency_s", {}).get("p95"),
                                   error_rate=m.get("error_rate", {}).get("mean")))
            knee = None
            if kind == "concurrency":
                valid = [p for p in points if p["y"] and p["error_rate"] == 0]
                # Smallest tested width reaching 90% of the best sustained, error-free throughput.
                if len(valid) >= 2:
                    peak = max(p["y"] for p in valid)
                    knee = next(p["x"] for p in valid if p["y"] >= .9 * peak)
            variant = rows[0]["variant"]
            tags = [str(variant[k]) for k in dimensions if k != field and variant.get(k) is not None
                    and not (kind == "runtime" and k == "model")]
            results.append(dict(kind=kind, model=" · ".join(tags), suite=suite, points=points,
                                metric=metric, knee=knee))
    return results
