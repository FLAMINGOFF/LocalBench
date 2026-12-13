"""Compile a sealed plan. This module never loads weights or runs a prompt."""
from __future__ import annotations

import hashlib
import json
import math
import random
import secrets
from collections import defaultdict
from typing import NamedTuple

from . import __version__, adapters, capacity, simulation, suites

CONTEXTS = (8192, 32768, 65536, 131072)
GIB = 1 << 30


def fingerprint(value):
    blob = json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()


def seal(plan):
    return dict(plan, id=fingerprint({k: v for k, v in plan.items() if k != "id"}))


def load_plan(path):
    with open(path, encoding="utf8") as f:
        plan = json.load(f)
    if not isinstance(plan, dict) or plan.get("v") != 2 or seal(plan) != plan:
        raise ValueError("计划版本或摘要不符，请重新生成")
    if plan["synthetic"] != all(c["name"] in simulation.NAMES for c in plan["configs"].values()):
        raise ValueError("合成标记与模型不符")
    return plan


class Group(NamedTuple):
    config: str
    phase: str
    context: int
    round: int
    cases: tuple[str, ...]


def groups(plan):
    """Keep each A/B leg serial. Quality repetitions never replace the first attempt."""
    order = plan["order"]
    for leg, label in enumerate(order):
        revisit = leg >= len(plan["configs"])
        for phase in ("first", "warmup"):
            yield Group(label, phase, 8192, 2 if revisit else 1, (phase,))
        for rep in range(3 if plan["review"] else 1):
            yield Group(label, "short", 8192, rep + (4 if revisit else 1),
                        tuple(f"short-{i:02}" for i in range(1, 6)))
        if revisit or plan["preset"] == "quick":
            continue
        for phase, n in (("zh", 20), ("python", 10)):
            if phase == "python" and not plan["python"]:
                continue
            for rep in range(3 if plan["sampling"] == "recommended" else 1):
                yield Group(label, phase, 8192, 1 + rep,
                            tuple(f"{phase}-{i:02}" for i in range(1, n + 1)))
        for ctx in plan["contexts"]:
            yield Group(label, "retrieval", ctx, 1,
                        tuple(f"retrieval-{i:02}" for i in range(1, 10)))
            if plan.get("same_document"):
                yield Group(label, "document", ctx, 1, ("document-01", "document-02", "document-03"))
        if plan["soak_at"]:
            yield Group(label, "soak", plan["soak_at"], 1, ())


def limit(seconds):
    return 900 if seconds is None else max(180, min(3600, math.ceil(2 * seconds + 60)))


def estimates(plan, prior):
    """Use completed observations from identical local configurations only."""
    spans = defaultdict(list)
    rates = defaultdict(list)
    for run in prior:
        old = run["plan"]
        if old["catalog"] != plan["catalog"] or any(
            old["baseline"].get(k) != plan["baseline"].get(k) for k in ("os", "chip", "physical")
        ):
            continue
        if (old["options"], old["sampling"], old["synthetic"]) != (
                plan["options"], plan["sampling"], plan["synthetic"]):
            continue
        for row in run["attempts"]:
            if not row.get("normal") or row.get("end_ns") is None:
                continue
            for label, c in plan["configs"].items():
                if c != old["configs"][row["config"]]:
                    continue
                elapsed = (row["end_ns"] - row["start_ns"]) / 1e9
                if elapsed <= 0:
                    continue
                phase, ctx = row["phase"], row["context"]
                if phase in ("retrieval", "soak"):
                    if row.get("length") != "verified" or row["counters"].get("cache_hits") != 0:
                        continue
                    rates[label].append((ctx, elapsed))
                    phase = "retrieval"
                spans[label, phase, ctx].append(elapsed)
    bounds = {}
    long = defaultdict(list)
    for g in groups(plan):
        phase = "retrieval" if g.phase == "soak" else g.phase
        key = f"{g.config}/{phase}/{g.context}"
        obs = spans[g.config, phase, g.context]
        extrapolated = False
        if not obs and phase == "retrieval":
            obs = [t * max(1, g.context / n) for n, t in rates[g.config] if n in (8192, 32768)]
            extrapolated = bool(obs)
        bounds[key] = dict(low=min(obs, default=None), high=max(obs, default=None),
                           extrapolated=extrapolated)
        if phase == "retrieval" and obs:
            long[g.context].append(max(obs))
    deadlines = {}
    for ctx in plan["contexts"]:
        complete = all(bounds[f"{label}/retrieval/{ctx}"]["high"] for label in plan["configs"])
        deadlines[str(ctx)] = limit(max(long[ctx]) if complete else None)
    return bounds, deadlines


def cost(plan, group, bound="high", fallback=False):
    if group.phase == "soak":
        return plan["soak_seconds"]
    value = plan["estimates"][f"{group.config}/{group.phase}/{group.context}"][bound]
    if value is None and fallback:
        value = timeout(plan, group)
    return None if value is None else value * len(group.cases)


def timeout(plan, group):
    if group.phase in ("retrieval", "soak", "document"):
        return plan["deadlines"][str(group.context)]
    return 900 if group.phase == "first" else 180


def workload(plan):
    jobs = list(groups(plan))
    result = dict(requests=sum(len(g.cases) for g in jobs),
                  long_tokens=sum(len(g.cases) * (g.context - 256) for g in jobs if g.phase in ("retrieval", "document")),
                  soak_rounds=sum(g.phase == "soak" for g in jobs))
    for name, key in (("lower_seconds", "low"), ("upper_seconds", "high")):
        values = [cost(plan, g, key) for g in jobs]
        result[name] = None if None in values else sum(values)
    result["extrapolated"] = any(b["extrapolated"] for b in plan["estimates"].values())
    result["input_examples_s"] = {str(t): result["long_tokens"] / t for t in (100, 200, 500)}
    return result


def snapshot(names, fault):
    synth = [name in simulation.NAMES for name in names]
    if any(synth) and not all(synth):
        raise ValueError("模拟和实测必须分开执行")
    if fault and not all(synth):
        raise ValueError("故障回放仅限模拟配置")
    configs = {key: (simulation.config(name, fault) if all(synth) else adapters.inspect_model(name))
               for key, name in zip("AB", names)}
    return configs, all(synth)


def make_plan(a, b=None, *, preset="quick", contexts=None, soak_at=None,
              soak_seconds=1800, seed=None, python=False, image=None, mode="experience",
              sampling="fixed", review=False, thresholds=None, retain_raw=False,
              policy=None, fault=None, prior=(), options=None, profile=None, same_document=False):
    if same_document and (not b or preset != "studio"):
        raise ValueError("同文档对照需要两套模型与 studio 预设")
    if preset not in ("quick", "standard", "studio"):
        raise ValueError("未知预设")
    if preset != "studio" and (contexts is not None or soak_at):
        raise ValueError("长文和持续测试需要 studio 预设")
    if preset == "studio":
        contexts = list(CONTEXTS if contexts is None else contexts)
        if not contexts or contexts != sorted(set(contexts)) or any(n not in CONTEXTS for n in contexts):
            raise ValueError("档位应从 8192,32768,65536,131072 中按升序选择")
        if soak_at is None and 32768 in contexts:
            soak_at = 32768
        if soak_at and soak_at not in contexts:
            raise ValueError("持续测试档必须包含在检索档中")
    if preset == "quick" and python:
        raise ValueError("Python 题需要 standard 或 studio 预设")
    if not 1 <= soak_seconds <= 86400:
        raise ValueError("持续时间需在 1 至 86400 秒之间")
    if seed is None:
        seed = secrets.randbits(31)
    if not 0 <= seed < 2**31:
        raise ValueError("种子超出范围")
    thresholds = thresholds or {}
    for key, maximum in (("zh", 20), ("python", 10), ("ttft", 900)):
        if key in thresholds and not 0 <= thresholds[key] <= maximum:
            raise ValueError(f"{key} 门槛超出范围")
    limits = dict(reserve=32 * GIB, warning=16 * GIB, emergency=8 * GIB, swap_growth=8 * GIB)
    limits.update(policy or {})
    if not limits["reserve"] >= limits["warning"] > limits["emergency"] > 0 or limits["swap_growth"] <= 0:
        raise ValueError("预留容量应 ≥ 预警线 > 紧急线 > 0，交换增长阈值需为正")
    configs, synthetic = snapshot([a, b] if b else [a], fault)
    if python and not synthetic and not image:
        raise ValueError("Python 判题需用 --image 指定已安装的镜像摘要")
    order = list(configs)
    if review:
        order += order[::-1]
    else:
        random.Random(seed).shuffle(order)
    base = simulation.machine() if synthetic else capacity.baseline()
    plan = dict(v=2, version=__version__, synthetic=synthetic, configs=configs,
                preset=preset, same_document=same_document, contexts=contexts or [], soak_at=soak_at or None,
                soak_seconds=soak_seconds, seed=seed, order=order, mode=mode,
                python=python, image=image, review=review, sampling=sampling, fault=fault,
                thresholds=thresholds, retain_raw=retain_raw, policy=limits,
                catalog=suites.catalog(), baseline=base,
                options=options or dict(temperature=0.0 if sampling == "fixed" else 0.7,
                                        top_p=1.0 if sampling == "fixed" else 0.9,
                                        top_k=0 if sampling == "fixed" else 40,
                                        prefill_step_size=2048, think=False))
    if profile is not None:
        from . import evidence
        plan["evidence"] = evidence.validate(plan, profile)
    plan["preflight"] = {
        label: {str(ctx): preflight(plan, label, ctx, base, limits)
                for ctx in sorted({8192, *plan["contexts"]})}
        for label in configs}
    plan["estimates"], plan["deadlines"] = estimates(plan, prior)
    plan["workload"] = workload(plan)
    return seal(plan)


def preflight(plan, label, ctx, base, policy):
    config = plan["configs"][label]
    if plan.get("evidence") is not None:
        from . import evidence
        config = evidence.apply(plan, label, ctx, base)
    return capacity.preflight(config, ctx, base, policy)


def refresh(plan, seed=None, prior=(), *, drift=False):
    """Rebuild for explicit retests or a changed identity. Never edit a stored run."""
    names = [c["name"] for c in plan["configs"].values()]
    keys = ("preset", "soak_seconds", "python", "image", "mode", "sampling", "review",
            "thresholds", "retain_raw", "policy", "fault", "options")
    return make_plan(*names, **{k: plan[k] for k in keys},
                     contexts=plan["contexts"] or None, soak_at=plan["soak_at"] or 0,
                     seed=plan["seed"] if seed is None else seed, prior=prior,
                     profile=None if drift else plan.get("evidence"), same_document=plan.get("same_document", False))


def changes(plan):
    now, synthetic = snapshot([c["name"] for c in plan["configs"].values()], plan["fault"])
    fields = [f"{label}.{k}" for label, c in plan["configs"].items()
              for k in sorted(set(c) | set(now[label])) if c.get(k) != now[label].get(k)]
    if synthetic != plan["synthetic"] or plan["catalog"] != suites.catalog():
        fields.append("catalog")
    if not synthetic:
        device = capacity.device()
        fields.extend("device." + k for k in ("chip", "os", "physical")
                      if device.get(k) != plan["baseline"].get(k))
    if plan["version"] != __version__:
        fields.append("version")
    return fields
