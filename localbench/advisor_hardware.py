"""What-if model arithmetic. Performance numbers always come from matched observations."""

from __future__ import annotations

import re
from collections import defaultdict
from statistics import median

from . import advisor, capacity, insights, lab_plan, model_advice
from .model_advice import GIB

RUNTIME = {
    "gguf": "llama.cpp",
    "mlx": "mlx",
    "ollama": "ollama",
    "lmstudio": "lmstudio",
}
BITS = (4, 6, 8, 16)
SIZES = (8, 14, 32, 70, 120)


def screen(a, memory, size, bits, context):
    """Approximate GQA cache including 2-byte scales on 32-element blocks."""
    layers = a.layers or next((l for n, _, l in model_advice.SIZES if n >= size), 96)
    spec = {
        "layout": "gqa",
        "layers": layers,
        "heads": a.kv_heads,
        "head_dim": a.head_dim,
        "batch": a.slots,
        "bytes": 2,
    }
    if a.kv != "f16":
        spec.update(group_size=32, bits=8 if a.kv == "q8_0" else 4, scale_bytes=2)
    per_token = capacity.kv_bytes(spec, 1)
    if not per_token:
        raise ValueError("KV layout is not block-aligned")
    reserve = capacity.default_policy(memory * GIB)["reserve"] / GIB
    cache = per_token * context / GIB
    weights = a.weights_gib or (size * 1e9 * bits / 8 / GIB)
    required = weights + cache + a.workspace
    margin = memory - reserve - required
    future = margin - weights * a.growth / 100
    limit = int(max(0, memory - reserve - weights - a.workspace) * GIB / per_token)
    return {
        "size": size,
        "bits": bits,
        "context": context,
        "memory": memory,
        "layers": layers,
        "slots": a.slots,
        "runtime": a.runtime,
        "kv": a.kv,
        "weights_gib": weights,
        "cache_gib": cache,
        "reserve_gib": reserve,
        "workspace_gib": a.workspace,
        "required_gib": required,
        "margin_gib": margin,
        "growth_pct": a.growth,
        "future_margin_gib": future,
        "context_ceiling": min(limit, 131072),
        "weight_source": "user" if a.weights_gib else "ideal",
        "color": "red"
        if margin < 0
        else "amber"
        if margin < (memory - reserve) * 0.1
        else "green",
    }


def _bits(quant):
    if quant in ("F16", "FP16", "BF16", "Q16"):
        return 16
    match = re.match(r"I?Q(\d+)", quant)
    return int(match[1]) if match else None


def _observed(home, a, device, memory):
    results = []
    if round((device.get("physical") or 0) / GIB) != memory:
        return results
    for report in advisor._history(home, a.runs):
        if (
            report.get("device", {}).get("chip") != device.get("chip")
            or report["synthetic"]
        ):
            continue
        if round((report["device"].get("physical") or 0) / GIB) != memory:
            continue
        records, _, _, _ = advisor._collect([report])
        for r in records:
            if not (
                r.verified
                and r.sweep_ok
                and r.suite == "performance"
                and r.width == a.slots
            ):
                continue
            if RUNTIME[r.backend] != a.runtime or (a.model and r.label != a.model):
                continue
            results.append(
                {
                    "id": r.id,
                    "model": r.label,
                    "quantization": r.quant,
                    "context": r.context,
                    "runtime": RUNTIME[r.backend],
                    "kv": r.kv or r.identity.get("kv_active") or "unknown",
                    "throughput_tps": r.speed,
                    "run": r.run,
                    "source": "local",
                    "memory": memory,
                }
            )
    return results


def _offers(a):
    if not (
        0 < a.budget <= 1e12
        and 0 <= a.trade_in <= 1e12
        and re.fullmatch("[A-Z]{3}", a.currency)
    ):
        raise ValueError("Use a positive budget and a three-letter currency code")
    if len(a.offer) > 64:
        raise ValueError("Too many offers")
    offers = []
    for raw in a.offer:
        fields = [v.strip() for v in raw.split(",")]
        if len(fields) != 3:
            raise ValueError("Use --offer 'M4 Pro,48,2399'")
        chip = fields[0].removeprefix("Apple ")
        ram, price = int(fields[1]), float(fields[2])
        if (
            not insights._CHIP.fullmatch("Apple " + chip)
            or not 8 <= ram <= 4096
            or not 0 < price <= 1e12
        ):
            raise ValueError("Check the chip name, memory and price")
        offers.append(("Apple " + chip, ram, price))
    return list(dict.fromkeys(offers))


def _shopping(home, a, size, bits, device):
    offers = _offers(a)
    prices = {k: getattr(a, k) for k in advisor._DEFAULTS if hasattr(a, k)}
    advisor._prices(prices)
    rows = []
    for i, (chip, memory, price) in enumerate(offers):
        scenario = screen(a, memory, size, bits, a.context)
        net = max(0, price - a.trade_in)
        within = net <= a.budget
        estimate = advisor.costs(dict(prices, purchase=net))
        rows.append(
            {
                "id": str(i),
                "chip": chip,
                "memory": memory,
                "price": price,
                "net": net,
                "price_source": "user",
                "within_budget": within,
                "candidate": within and scenario["color"] == "green",
                "projection": scenario,
                "scenario_break_even_days": estimate["break_even_days"],
                "recommended": False,
            }
        )
    base = rows[0]
    for item in rows:
        item["net_delta"] = item["net"] - base["net"]
        item["margin_delta_gib"] = (
            item["projection"]["margin_gib"] - base["projection"]["margin_gib"]
        )
        if a.runtime in ("mlx", "ollama") and a.slots > 1:
            item["candidate"] = False
    choices = [r for r in rows if r["candidate"]]
    if choices:
        # Ranking is by price subject to headroom. Show both cheapest and future-proof scenarios.
        best = min(
            choices,
            key=lambda r: (
                r["projection"]["future_margin_gib"] < 0,
                r["net"],
                -r["memory"],
            ),
        )
        best["recommended"] = True
    database = insights.overview(
        home,
        advisor._history(home, a.runs),
        device=device,
        need=a.need,
        context=a.context,
        language=a.language,
    )
    groups = defaultdict(lambda: defaultdict(list))
    for r in database["records"]:
        backend = RUNTIME.get(r["backend"])
        if not (
            r["comparable"]
            and backend == a.runtime
            and r["context"] == a.context
            and a.model
            and r["model"] == a.model
            and a.model != "other"
            and _bits(r["quantization"]) == bits
        ):
            continue
        # v3 public data has no selectable KV policy. Never label it as a custom cache measurement.
        if a.kv != "f16" or a.slots != 1:
            continue
        groups[r["source"], r["cohort"]][r["chip"], r["memory_gib"]].append(r)
    comparisons = []
    for (source, cohort), hardware in groups.items():
        group = []
        for item in rows:
            samples = hardware.get((item["chip"], item["memory"]))
            if not samples:
                continue
            speed = median(r["generation_tps"] for r in samples)
            group.append(
                {
                    "id": cohort + "-" + source + "-" + item["id"],
                    "chip": item["chip"],
                    "memory": item["memory"],
                    "cohort": cohort,
                    "source": source,
                    "model": a.model,
                    "count": len(samples),
                    "tps": speed,
                    "cost_per_tps": item["price"] / speed,
                    "in_budget": item["within_budget"],
                    "best_value": False,
                    "price": item["price"],
                }
            )
        if len({(x["chip"], x["memory"]) for x in group}) < 2:
            continue
        baseline = group[0]
        eligible = [x for x in group if x["in_budget"]]
        for x in group:
            x.update(
                speed_pct=100 * (x["tps"] / baseline["tps"] - 1),
                upgrade_cost=x["price"] - baseline["price"],
            )
            x["best_value"] = (
                x in eligible
                and len(eligible) > 1
                and x["cost_per_tps"] == min(y["cost_per_tps"] for y in eligible)
            )
        comparisons.extend(group)
    return {
        "offers": rows,
        "comparisons": comparisons,
        "price_source": "user",
        "currency": a.currency,
        "budget": a.budget,
        "warnings": database["warnings"],
        "scenario_costs": advisor.costs(prices),
    }


def calculate(home, a):
    device = capacity.device()
    size = a.size if a.size is not None else model_advice.NEEDS[a.need][2]
    bits = a.bits or next((b for n, b, _ in model_advice.SIZES if n == size), 4)
    memory = (
        a.memory if a.memory is not None else round((device.get("physical") or 0) / GIB)
    )
    if a.command == "shopping":
        memory = _offers(a)[0][1]
    if not (
        8 <= memory <= 4096
        and 1 <= size <= 2048
        and 1024 <= a.context <= 131072
        and 1 <= a.slots <= 16
        and 0 <= a.workspace <= 4096
        and 0 <= a.growth <= 1000
        and 1 <= a.kv_heads <= 1024
        and 1 <= a.head_dim <= 4096
        and (a.layers is None or 1 <= a.layers <= 1024)
        and (a.weights_gib is None or 0 < a.weights_gib <= 4096)
    ):
        raise ValueError(
            "Check memory (8–4096 GiB), model, context, KV layout and growth assumptions"
        )
    explanation = (
        "容量为假设估算，未验证框架支持、实际可用内存或模型上限。选购优先未来余量非负且预算内的最低净价。"
        if a.language == "zh"
        else "Projected capacity only. Check runtime support, free memory and model limits. Shopping favors nonnegative future margin, then lowest net price."
    )
    result = {
        "projection": screen(a, memory, size, bits, a.context),
        "caveat": explanation,
        "need": a.need,
    }
    if a.command == "shopping":
        result.update(_shopping(home, a, size, bits, device))
    elif a.command == "compatibility":
        contexts = lab_plan._values(a.contexts, "context", a.context)
        if a.weights_gib or a.layers:
            raise ValueError("Use simulate for single-model overrides")
        matrix = []
        for n in SIZES:
            for b in BITS:
                cells = [screen(a, memory, n, b, c) for c in contexts]
                matrix.append(
                    {"id": f"{n}B " + ("FP16" if b == 16 else f"Q{b}"), "cells": cells}
                )
        # These flags describe LocalBench execution paths, independent of memory fit.
        support = []
        for name in RUNTIME.values():
            support.append(
                {
                    "runtime": name,
                    "managed": name != "lmstudio",
                    "parallel": name in ("llama.cpp", "lmstudio"),
                    "explicit_kv": name == "llama.cpp",
                    "slots_supported": a.slots == 1
                    or name in ("llama.cpp", "lmstudio"),
                    "source": "lab_capabilities",
                }
            )
        result.update(
            support=support,
            contexts=contexts,
            matrix=matrix,
            observed=_observed(home, a, device, memory),
            programmable_kv=a.runtime == "llama.cpp",
        )
    return result
