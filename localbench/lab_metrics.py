"""Lab measurements. Independent experimental units are repetitions, not tokens."""
from __future__ import annotations

import math
import random
from collections import defaultdict
from statistics import fmean, median

from . import lab_evidence, task_quality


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
    fields = ("stream_gap_count", "stream_gap_mean_s", "stream_gap_max_s", "stream_jitter_s",
              "stream_gap_p95_s", "stream_gap_p99_s", "stream_gap_p999_s",
              "prefix_first_s", "prefix_replay_s", "prefix_hit_fraction",
              "load_disk_read_bytes", "load_disk_write_bytes", "load_disk_read_mbps", "kv_tokens", "kv_occupancy_pct", "kv_growth_tokens", "prefill_power_w", "decode_power_w",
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


def _pass_at_k(row, k, expected):
    """Estimate P(at least one pass), keeping every case equally weighted."""
    trials = defaultdict(list)
    for sample in row["samples"]:
        if sample.get("id") and sample.get("digest"):
            trials[(sample["id"], sample["digest"])].append(sample)
    if not trials:
        return
    results = []
    for draws in trials.values():
        valid = [d for d in draws if d["status"] in ("pass", "fail") and type(d.get("seed")) is int]
        if len({d["seed"] for d in valid}) != expected or len(valid) != expected:
            continue
        failures = sum(d["status"] == "fail" for d in valid)
        results.append(1 - math.comb(failures, k) / math.comb(expected, k))
    row["pass_at_k"] = dict(k=k, n=expected, cases=len(trials), eligible=len(results))
    if results and len(results) == len(trials) and row["status"] == "complete":
        # One statistic for the selected task bank. Never bootstrap the same
        # underlying draws as if they were independent repetitions of Pass@k.
        row["metrics"]["pass_at_k"] = describe([fmean(results)])


def _dense_estimates(row, settings):
    identity = row.get("identity") or {}
    variant = row.get("variant") or {}
    if (row.get("suite") not in ("performance", "decode") or variant.get("draft")
            or (variant.get("batch") or 1) != 1 or identity.get("experts")
            or identity.get("architecture") not in ("llama", "qwen2", "qwen3", "gemma", "mistral")):
        return
    rate = row["metrics"].get("generation_tps", {}).get("mean")
    if not rate:
        return
    peak = settings.get("peak_gbps")
    if peak and identity.get("weights"):
        gbps = identity["weights"] * rate / 1e9
        row["metrics"]["weight_rate_gbps"] = describe([gbps])
        row["metrics"]["weight_peak_pct"] = describe([gbps / peak * 100])
    if settings.get("peak_tflops") and identity.get("parameters"):
        tflops = 2 * identity["parameters"] * rate / 1e12
        row["metrics"]["estimated_tflops"] = describe([tflops])
        row["metrics"]["compute_peak_pct"] = describe([tflops / settings["peak_tflops"] * 100])


def quality_controls(report):
    """Compare identical complete case sets on one axis only."""
    rows = [r for r in report["rows"] if r["status"] == "complete" and r["judged"]
            and r["count"] == r["judged"] and r.get("workload") and "accuracy" in r["metrics"]]
    for row in rows:
        v = row["variant"]
        for axis in ("kv", "weights"):
            if axis == "kv" and v.get("kv_type") in (None, "f16"):
                continue
            if axis == "weights" and not report.get("quant_sweep"):
                continue
            for other in rows:
                u = other["variant"]
                if (row["suite"] != other["suite"] or row["workload"] != other["workload"]
                        or any(u.get(k) != v.get(k) for k in ("backend", "context", "batch", "draft",
                                                              "input_tokens", "output_tokens", "concurrency"))):
                    continue
                if axis == "kv":
                    if (u.get("kv_type") != "f16" or u["model"] != v["model"] or
                            not report["synthetic"] and (
                                other["identity"].get("kv_active") != "f16" or
                                row["identity"].get("kv_active") != v["kv_type"] or
                                not row["identity"].get("digest") or
                                row["identity"]["digest"] != other["identity"].get("digest"))):
                        continue
                elif u.get("kv_type") != v.get("kv_type"):
                    continue
                if row is other:
                    break
                loss = 100 * (other["metrics"]["accuracy"]["mean"] - row["metrics"]["accuracy"]["mean"])
                row.setdefault("quality_controls", {})[axis] = dict(baseline=other["model"], loss_pp=loss)
                row["metrics"][f"{axis}_loss_pp"] = describe([loss])
                break


def summarize(row, settings=None):
    settings = settings or {}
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
    if agreement := task_quality.agreement(row):
        row["agreement"] = agreement
        for metric in ("agreement", "pairwise_agreement", "fleiss_kappa"):
            if agreement[metric] is not None:
                row["metrics"][metric] = describe([agreement[metric]])
    if firsts:
        row["ttft_s"] = lab_evidence.percentiles(firsts)
    if breakdown := _breakdown(samples):
        row["breakdown"] = breakdown
    identity = row.get("identity", {})
    if identity.get("experts") and identity.get("experts_per_token"):
        row["metrics"]["active_expert_fraction"] = describe([identity["experts_per_token"] / identity["experts"]])
    for key, val in row.get("telemetry", {}).get("trend", {}).items():
        row["metrics"][key] = describe([val])
    if times:
        row["latency_s"] = lab_evidence.percentiles(times)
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
    if samples and any(s.get("id") for s in samples):
        row["metrics"]["grading_coverage"] = describe([row["judged"] / len(samples)])
    if settings.get("pass_k"):
        _pass_at_k(row, settings["pass_k"], settings["repeat"])
    if settings.get("format") == "swe-bench-verified" and row.get("suite") == "custom":
        matches = sum(s.get("details", {}).get("patch_reference_match") is True for s in samples)
        row["reference_matches"] = matches
        if samples:
            row["metrics"]["reference_match_rate"] = describe([matches / len(samples)])
    _dense_estimates(row, settings)
    if row.get("suite") == "soak":
        lab_evidence.endurance(row, settings)
    for key in ("external_power_w", "moe_active_experts", "moe_peak_share", "moe_used_fraction", "battery_pct", "cpu_pct", "gpu_pct", "power_w", "temperature_c", "bandwidth_gbps", "bandwidth_pct"):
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
                and r.get("telemetry", {}).get("power_source") == row.get("telemetry", {}).get("power_source")
                and all(r.get("variant", {}).get(k) == variant.get(k) for k in ("context", "concurrency", "batch", "input_tokens", "output_tokens")))

    base = next((r for r in eligible if matches(r)), eligible[0])
    same = bool(matches(base))
    deltas = {}
    if same and row["suite"] in ("prefix", "performance", "stress", "startup", "prefill", "decode", "mixed", "resident"):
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
    if settings.get("input_sizes"):
        axes["input"] = "input_tokens"
    if settings.get("output_sizes"):
        axes["output"] = "output_tokens"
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
            if settings.get("input_sizes"):
                dimensions += ("input_tokens",)
            if settings.get("output_sizes"):
                dimensions += ("output_tokens",)
            key = tuple(v.get(k) for k in dimensions if k != field and not (kind == "runtime" and k == "model"))
            groups[suite, key].append(row)
        for (suite, _), rows in groups.items():
            if len({r["variant"].get(field) for r in rows}) < 2:
                continue
            if kind in ("context", "concurrency", "batch", "input", "output"):
                rows.sort(key=lambda r: r["variant"][field])
            metric = {"conversation": "continued_turn_ttft_s", "prefix": "prefix_hit_fraction", "prefill": "input_tps", "decode": "generation_tps", "mixed": "throughput_tps",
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
                valid = (row["status"] == "complete" and not row["unverified"] and not row.get("paused")
                         and not row.get("telemetry", {}).get("pressure_onset"))
                m = row["metrics"]
                points.append(dict(x=raw if isinstance(raw, int) else i + 1, label=name,
                                   y=m.get(metric, {}).get("mean") if valid else None,
                                   ttft_s=m.get("ttft_s", {}).get("mean"),
                                   p95_s=row.get("latency_s", {}).get("p95"),
                                   error_rate=m.get("error_rate", {}).get("mean")))
            knee = optimal = None
            if kind == "concurrency":
                valid = [p for p in points if p["y"] and p["error_rate"] == 0]
                # Smallest tested width reaching 90% of the best sustained, error-free throughput.
                if len(valid) >= 2:
                    peak = max(p["y"] for p in valid)
                    knee = next(p["x"] for p in valid if p["y"] >= .9 * peak)
                    optimal = next(p["x"] for p in valid if p["y"] == peak)
            variant = rows[0]["variant"]
            tags = [str(variant[k]) for k in dimensions if k != field and variant.get(k) is not None
                    and not (kind == "runtime" and k == "model")]
            results.append(dict(kind=kind, model=" · ".join(tags), suite=suite, points=points,
                                metric=metric, knee=knee, optimal=optimal))
    return results
