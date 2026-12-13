"""Paired tests for repeatable Lab prompts. Each question contributes one vote."""

from __future__ import annotations

import math
from collections import defaultdict
from statistics import fmean, median

from . import community


def _sign_p(positive, negative):
    """Exact two-sided sign test, omitting zero differences.

    Evaluate the smaller binomial tail from its largest term downwards to avoid
    both floating point overflow and huge integer factorials for imported banks.
    """
    n = positive + negative
    k = min(positive, negative)
    if n < 2:
        return None
    term = math.exp(
        math.lgamma(n + 1)
        - math.lgamma(n - k + 1)
        - math.lgamma(k + 1)
        - n * math.log(2)
    )
    tail = term
    while k and term > tail * 1e-16:
        term *= k / (n - k + 1)
        tail += term
        k -= 1
    return min(1.0, 2 * tail)


def paired(left, right):
    """Align by unique prompt digest. Never count repeated copies as fresh questions."""
    if not left or left.keys() != right.keys():
        return None
    delta = [right[k] - left[k] for k in left]
    a, b = fmean(left.values()), fmean(right.values())
    up, down = sum(d > 0 for d in delta), sum(d < 0 for d in delta)
    return {
        "before": a,
        "after": b,
        "difference": b - a,
        "median_difference": median(delta),
        "delta_pct": (b / a - 1) * 100 if a else None,
        "pairs": len(delta),
        "positive": up,
        "negative": down,
        "ties": len(delta) - up - down,
        "p": _sign_p(up, down),
        "adjusted_p": None,
    }


def adjust(tests):
    """Holm correction across every test in this report, before any display filters."""
    eligible = sorted((r for r in tests if r["p"] is not None), key=lambda r: r["p"])
    upper = 0.0
    for i, test in enumerate(eligible):
        upper = max(upper, test["p"] * (len(eligible) - i))
        test["adjusted_p"] = min(1.0, upper)
    for test in tests:
        sign = 1 if test["metric"] == "ttft_s" else -1
        size = (
            test["difference"] * 100
            if test["metric"] == "accuracy"
            else test["delta_pct"]
        )
        threshold = 5 if test["metric"] == "accuracy" else 10
        drop = size is not None and sign * size >= threshold - 1e-9
        significant = test["adjusted_p"] is not None and test["adjusted_p"] <= 0.05
        direction = sign * (test["positive"] - test["negative"])
        test.update(
            significant=significant,
            regression=bool(drop and significant and direction > 0),
            watch=bool(drop and not (significant and direction > 0)),
        )


def units(row, repeats, *, synthetic=False):
    """Return a pairing signature and keyed observations for one completed row.

    Timing requires exact request counts and token lengths, a uniform timing
    method, and a complete set of wave slots. Accuracy is paired on task digest
    and averaged within each task across repetitions.
    """
    if not 1 <= repeats <= 100 or not row.get("samples"):
        return None, {}
    groups = defaultdict(list)
    values = defaultdict(lambda: defaultdict(list))
    timing = row["suite"] in ("performance", "stress", "decode", "prefill")
    seen = set()
    for sample in row["samples"]:
        digest, n = sample.get("digest"), sample.get("repeat")
        if not community._sha(digest) or not community._integer(n, 1, repeats):
            return None, {}
        if timing:
            if sample["status"] != "ok" or len(sample["calls"]) != 1:
                return None, {}
            slot = sample.get("slot", 0)
            if not community._integer(slot, 0, 15) or (n, slot) in seen:
                return None, {}
            seen.add((n, slot))
            call = sample["calls"][0]
            tokens = [call.get(k) for k in ("prompt_tokens", "completion_tokens")]
            if not all(community._integer(t, 1, 2**24) for t in tokens) or call.get(
                "truncated"
            ):
                return None, {}
            source = call.get("generation_source")
            groups[n].append((slot, digest, *tokens, call.get("cache_hits"), source))
            for name in ("generation_tps", "ttft_s"):
                value = call.get(name)
                if type(value) in (float, int) and 0 < value <= 1e9:
                    values[name][n].append(value)
        elif sample.get("status") in ("pass", "fail"):
            if (n, digest) in seen:
                return None, {}
            seen.add((n, digest))
            groups[n].append(digest)
            values["accuracy"][digest].append(float(sample["status"] == "pass"))
        else:
            return None, {}
    if len(groups) != repeats:
        return None, {}
    if not timing:
        if any(len(v) != repeats for v in values["accuracy"].values()):
            return None, {}
        return community._digest(sorted(values["accuracy"])), {
            "accuracy": {k: fmean(v) for k, v in values["accuracy"].items()}
        }
    signatures = []
    width = len(groups[1])
    for n in range(1, repeats + 1):
        wave = sorted(groups[n])
        if [c[0] for c in wave] != list(range(width)):
            return None, {}
        signatures.append(wave)
    source = {item[-1] for wave in signatures for item in wave}
    allowed = {"synthetic"} if synthetic else {"native", "server", "estimated", None}
    if len(source) != 1 or not source.issubset(allowed):
        return None, {}
    if source & {"estimated", None}:
        # A backend can supply exact usage without a decode clock. This still
        # supports the observed wave throughput, but no paired decode claims.
        return community._digest(signatures), {}
    compact = {}
    for name, rounds in values.items():
        if len(rounds) != repeats or any(len(v) != width for v in rounds.values()):
            continue
        # A repeated wave does not increase the effective sample size.
        keyed = defaultdict(list)
        for n, wave in enumerate(signatures, 1):
            keyed[tuple(c[1] for c in wave)].append(fmean(rounds[n]))
        compact[name] = {k: fmean(v) for k, v in keyed.items()}
    return community._digest(signatures), compact


def contrast(a, b, axis):
    """Return comparable measurements only, with an audit trail of both run IDs."""
    if not a.signature or a.signature != b.signature:
        return []
    results = []
    for metric, left in a.observations.items():
        test = paired(left, b.observations.get(metric, {}))
        if test is None:
            continue
        saved = None
        key = "kv_estimate_bytes" if axis == "kv" else "weights"
        large, small = a.identity.get(key), b.identity.get(key)
        if all(community._integer(n, 1, 2**46) for n in (large, small)):
            saved = (large - small) / (1 << 30)
        results.append(
            dict(
                **test,
                axis=axis,
                metric=metric,
                model=b.label,
                backend=b.backend,
                suite=b.suite,
                context=b.context,
                from_run=a.run,
                to_run=b.run,
                from_date=a.date,
                to_date=b.date,
                from_version=a.version_label(axis),
                to_version=b.version_label(axis),
                saved_gib=saved,
                id=community._digest([a.id, b.id, axis, metric]),
            )
        )
    return results
