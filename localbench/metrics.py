"""Pure calculations over committed attempts. Durations are seconds unless suffixed _ns."""

from collections import defaultdict
from statistics import median

from .capacity import summarize

NS = 1_000_000_000
JUDGED = {"pass", "fail"}
CACHE = ("zero", "hit", "unknown")
RESOURCE = {"resource_warning", "resource_emergency", "resource_gap", "release_failed"}


def middle(values):
    known = [v for v in values if v is not None]
    return median(known) if known else None


def _seconds(start, end):
    if start is not None and end is not None and end >= start:
        return (end - start) / NS


def _speed(n, ns):
    if n is not None and n > 0 and ns and ns > 0:
        return n * NS / ns


def measure(row):
    """Never derive token counts from chunks, or subtract across clock domains."""
    c = row.get("counters") or {}
    prompt, hits, tokens = map(c.get, ("prompt_eval_count", "cache_hits", "eval_count"))
    cache = "unknown"
    input_tps = None
    if hits is not None and hits >= 0 and (prompt is None or hits <= prompt):
        cache = "zero" if hits == 0 else "hit"
        if prompt is not None:
            input_tps = _speed(prompt - hits, c.get("prompt_eval_duration"))
    prompt_tps = c.get("prompt_tps")
    generation = c.get("generation_tps") or _speed(tokens, c.get("eval_duration"))
    first, end, start = map(row.get, ("first_ns", "end_ns", "start_ns"))
    ttft = _seconds(start, first) if end is None or first is None or first <= end else None
    total = _seconds(start, end) if row.get("normal") else None
    client = None
    if c.get("token_aligned") is True and tokens and tokens >= 2:
        first_tok, last_tok = c.get("first_token_ns"), c.get("last_token_ns")
        if first_tok is not None and last_tok is not None:
            client = _speed(tokens - 1, last_tok - first_tok)
    result = {
        "ttft_s": ttft,
        "total_s": total,
        "cache": cache,
        "input_tps": input_tps,
        "prompt_tps": prompt_tps if prompt_tps and prompt_tps > 0 else None,
        "generation_tps": generation if generation and generation > 0 else None,
        "client_tps": client,
    }
    missing = {
        "ttft_s": "缺少可分离的非空正文时间",
        "total_s": "未正常结束或缺少有效起止时间",
        "input_tps": "缺少有效输入、命中计数或未命中耗时",
        "prompt_tps": "未提供有效原生提示速度",
        "generation_tps": "缺少原生生成计数、耗时或速度",
        "client_tps": "缺少至少两个对齐的 token 及有效时间间隔",
    }
    result["missing"] = {key: why for key, why in missing.items() if result[key] is None}
    return result


def speeds(rows):
    """Aggregate by known cache state. MLX prompt_tps has distinct semantics."""
    result = {}
    for cache in CACHE:
        group = [r["metrics"] for r in rows if r.get("normal") and r["metrics"]["cache"] == cache]
        stats = {"count": len(group)}
        for key in ("input_tps", "prompt_tps", "generation_tps", "client_tps"):
            values = [m[key] for m in group if m[key] is not None]
            stats[key] = middle(values)
            stats[key + "_n"] = len(values)
        result[cache] = stats
    return result


def short_round(rows):
    """Interrupted short rounds are archived. Do not pool across recovery sessions."""
    group = [r for r in rows if r["phase"] == "short"]
    if not group:
        return []
    epoch = max(r["round"] // 100 for r in group)
    return [r for r in group if r["round"] // 100 == epoch]


def _per_case(rows, metric):
    groups = defaultdict(list)
    for r in rows:
        value = r["metrics"][metric]
        if r.get("normal") and value is not None:
            groups[r["case"]].append(value)
    return {case: {"value": median(v), "spread": max(v) - min(v), "n": len(v)}
            for case, v in groups.items()}


def short(rows):
    data = {"speeds": speeds(rows), "count": sum(bool(r.get("normal")) for r in rows)}
    for key in ("ttft_s", "total_s"):
        cases = _per_case(rows, key)
        data[key] = middle(c["value"] for c in cases.values())
        data[key + "_n"] = len(cases)
    return data


def paired(a, b, metric):
    left, right = _per_case(a, metric), _per_case(b, metric)
    deltas, spreads = {}, []
    for case in sorted(left.keys() & right.keys()):
        # Repeats with different inputs are not evidence about timing variation.
        if not same_question(a, b, case):
            continue
        x, y = left[case], right[case]
        deltas[case] = round(y["value"] - x["value"], 9)
        if max(x["n"], y["n"]) > 1:
            spreads.append(max(x["spread"], y["spread"]))
    delta, noise = middle(deltas.values()), middle(spreads)
    winner, reason = None, None
    if len(deltas) < 3:
        reason = "有效同题配对不足 3 组"
    elif abs(delta) <= (noise or 0):
        reason = "差值为零或落在重复波动范围内"
    else:
        winner = "B" if delta < 0 else "A"
    return {
        "count": len(deltas), "deltas_s": deltas, "median_s": delta,
        "a_s": middle(left[k]["value"] for k in deltas),
        "b_s": middle(right[k]["value"] for k in deltas),
        "min_s": min(deltas.values(), default=None), "max_s": max(deltas.values(), default=None),
        "b_slower": sum(d > 0 for d in deltas.values()), "spread_s": noise,
        "faster": winner, "reason": reason,
    }


def same_question(a, b, case):
    work = {(r.get("prompt_digest"), r.get("context"), r.get("options", {}).get("max_tokens"),
             r.get("options", {}).get("timeout"))
            for rows in (a, b) for r in rows if r["case"] == case}
    return len(work) == 1 and bool(next(iter(work))[0])


def first_answers(rows):
    first = {}
    for row in sorted(rows, key=lambda r: r["round"]):
        first.setdefault(row["case"], row)
    return first


def score(rows, planned):
    graded = [r for r in rows if r["status"] in JUDGED]
    status = ("untested" if not planned else
              "complete" if planned == len(graded) else "incomplete")
    return {
        "passed": sum(r["status"] == "pass" for r in graded), "judged": len(graded),
        "planned": planned, "missing": max(planned - len(graded), 0), "status": status,
        "timeouts": sum("timeout" in str(r.get("reason", "")) for r in rows),
        "segmented": len({r["session"] for r in rows}) > 1,
    }


def quality(rows, planned):
    result = score(list(first_answers(rows).values()), planned)
    rounds = sorted({r["round"] for r in rows})
    if len(rounds) > 1:
        result["rounds"] = {str(i): score([r for r in rows if r["round"] == i], planned)
                            for i in rounds}
    return result


def agreement(a, b):
    left, right = first_answers(a), first_answers(b)
    result = {"both": [], "a_only": [], "b_only": [], "neither": [], "unpaired": []}
    for case in sorted(left.keys() | right.keys()):
        x, y = left.get(case, {}).get("status"), right.get(case, {}).get("status")
        if x not in JUDGED or y not in JUDGED or not same_question([left[case]], [right[case]], case):
            result["unpaired"].append(case)
        elif x == y:
            result["both" if x == "pass" else "neither"].append(case)
        else:
            result["a_only" if x == "pass" else "b_only"].append(case)
    result["critical"] = abs(len(result["b_only"]) - len(result["a_only"])) == 1
    return result


def retrieval(rows, context, maximum):
    tasks = list(first_answers([r for r in rows if r["context"] == context]).values())
    verified = [r for r in tasks if r.get("length") == "verified"
                and (r.get("counters") or {}).get("truncated") is not True]
    result = score(verified, 9)
    if (maximum and maximum < context) or any(r["status"] == "na" for r in tasks):
        status = "na"
    elif result["judged"] < 9 or len(verified) != 9:
        status = "unverified"
    else:
        status = "pass" if result["passed"] == 9 else "fail"
    result.update(status=status, verified=len(verified), speeds=speeds(verified),
                  reasons=sorted({r["reason"] for r in tasks if r.get("reason")}))
    return result


def contiguous(tiers):
    highest = None
    for context in (8192, 32768, 65536, 131072):
        if tiers.get(str(context), {}).get("status") != "pass":
            break
        highest = context
    return highest


def _drift(rows, metric):
    values = [r["metrics"][metric] for r in rows if r["metrics"][metric] is not None]
    result = {"count": len(values)}
    if len(values) >= 10:
        first, last = median(values[:5]), median(values[-5:])
        result.update(first=first, last=last, decline=round(1 - last / first, 9))
    return result


def soak(rows, events, samples, context, planned_s):
    """Assess the last uninterrupted window only. Wrong answers do not imply instability."""
    starts = [e for e in events if e["event"] == "soak_start" and e.get("context") == context]
    group = [r for r in rows if r["phase"] == "soak" and r["context"] == context]
    anchor = starts[-1] if starts else group[-1] if group else {}
    session, number = anchor.get("session"), anchor.get("round")
    active = [r for r in group if (r["session"], r["round"]) == (session, number)]
    active.sort(key=lambda r: r["start_ns"])
    end = next((e for e in reversed(events) if e["event"] == "soak_end"
                and (e.get("session"), e.get("round")) == (session, number)), {})
    stats = score(active, len(active))
    complete = [r for r in active if r.get("normal")]
    stats.update(
        status="untested", reasons=[], elapsed_s=end.get("elapsed_s"), tail_s=end.get("tail_s"),
        completed=sum(r.get("in_window") is True for r in complete),
        tail_count=sum(r.get("in_window") is False for r in complete),
        failed=sum(r["status"] == "fail" for r in active), incomplete=stats["missing"],
        speeds=speeds(complete), drift={}, context=context, planned_s=planned_s,
    )
    if not anchor:
        stats["reasons"] = ["目标档未通过或未执行"] if context else ["未安排持续测试"]
        return stats
    start_ns = anchor.get("ns", anchor.get("start_ns", 0))

    def inside(r):
        return r.get("session") == session and start_ns <= r["ns"] <= end.get("ns", float("inf"))

    window = [s for s in samples if s["phase"] == "soak" and inside(s)]
    summary = summarize(window)
    failure, missing = [], []
    if summary["pressure_events"] or any(e["event"] in RESOURCE and inside(e) for e in events):
        failure.append("持续测试期间触发资源保护")
    if any(not r.get("normal") and r.get("reason") in
           {"timeout", "disconnect", "stream_error", "stream_interrupted", "crash"} for r in active):
        failure.append("请求超时或断流")
    if end.get("status") != "complete" or (stats["elapsed_s"] or 0) < planned_s:
        missing.append("未完整运行指定时间窗口")
    if len(active) != len(complete) or stats["incomplete"]:
        missing.append("存在未正常结束或未判定的请求")
    if any(r.get("length") != "verified" or r["counters"].get("truncated") is True for r in active):
        missing.append("输入长度未验证")
    if any(r.get("in_window") is None for r in complete):
        missing.append("缺少请求结束与窗口截止的相对时间")
    stats["sustained_growth"] = summary["sustained_growth"]
    if summary["sustained_growth"]:
        failure.append("交换空间持续增长")
    elif summary["sustained_growth"] is None:
        missing.append("缺少足够的交换空间记录")
    verified = False
    for cache in ("zero", "hit"):
        cohort = [r for r in complete if r["metrics"]["cache"] == cache
                  and r.get("length") == "verified"]
        drift = {key: _drift(cohort, key) for key in ("input_tps", "prompt_tps")}
        # A one-token retrieval answer cannot establish a decode throughput trend.
        drift["generation_tps"] = _drift(
            [r for r in cohort if ((r.get("counters") or {}).get("eval_count") or 0) >= 2],
            "generation_tps")
        stats["drift"][cache] = drift
        for key in ("input_tps", "prompt_tps"):
            if "decline" in drift[key]:
                verified = True
                if drift[key]["decline"] > 0.20:
                    failure.append("同缓存状态的末五次输入速度下降超过 20%")
    if not verified:
        missing.append("同档、同一已知缓存状态的有效输入速度样本不足 10 次")
    stats.update(status="fail" if failure else "unverified" if missing else "pass",
                 reasons=list(dict.fromkeys(failure + missing)))
    return stats


def goals(config, limits, events):
    failures, missing = [], []
    if any(e["event"] in RESOURCE for e in events):
        failures.append("已触发资源保护或释放未确认")
    if any(e["event"] == "crash_reproduced" for e in events):
        failures.append("同配置崩溃已复现")
    if any(e["event"] == "preflight" and e.get("level") == "blocked" for e in events):
        failures.append("预检已阻止该配置或档位")
    for key, target in limits.items():
        if target is None:
            continue
        if key == "ttft":
            short_test = config["short"]
            if short_test["ttft_s_n"] < 5:
                missing.append("首段正文计时不完整")
            elif short_test["ttft_s"] > target:
                failures.append(f"首段正文超过 {target:g} 秒")
        elif key in ("zh", "python"):
            suite = config[key]
            label = "中文" if key == "zh" else "Python"
            if suite["status"] != "complete":
                missing.append(f"{label}题未全部判定")
            elif suite["passed"] < target:
                failures.append(f"{label}通过数不足 {target} 题")
        else:
            missing.append(f"未识别的目标 {key}")
    status = "fail" if failures else "unverified" if missing else "pass" if limits else "unset"
    return {"status": status, "reasons": failures + missing}


def attribution(plan, groups):
    """Downgrade on missing provenance as well as on observed mismatches."""
    requested = plan.get("mode", "experience")
    result = {"requested": requested, "effective": "experience", "reasons": []}
    if requested == "experience":
        return result
    reasons = result["reasons"]
    a, b = (plan["configs"][k] for k in "AB")
    keys = ["kv", "cache_policy", "template", "tokenizer", "format"]
    if not a.get("managed") or not b.get("managed"):
        reasons.append("共享服务无法严格对照")
    if requested == "quantization":
        keys += ["revision", "backend", "engine", "version"]
        if "mlx" in (a.get("engine"), b.get("engine")):
            keys.append("mlx_version")
        qa, qb = (c.get("quantization") for c in (a, b))
        if not (isinstance(qa, dict) and isinstance(qb, dict)
                and qa.get("mode") and qa.get("group_size")
                and qa.get("bits") and qb.get("bits") and qa["bits"] != qb["bits"]
                and {**qa, "bits": qb["bits"]} == qb):
            reasons.append("无法确认量化算法、组大小相同且仅位宽变化")
        if not a.get("digest") or not b.get("digest") or a["digest"] == b["digest"]:
            reasons.append("缺少两份不同的权重摘要")
        if a.get("source_digest") and b.get("source_digest"):
            keys.append("source_digest")
    elif requested == "runtime":
        keys += ["digest", "quantization", "compute_path"]
        runtime = ("backend", "engine", "version")
        if (not all(c.get(k) for k in runtime for c in (a, b))
                or all(a[k] == b[k] for k in runtime)):
            reasons.append("缺少可区分的运行时证据")
    else:
        reasons.append("模式未知")
    for k in keys:
        if not a.get(k) or a[k] in ("unknown", "未知") or a[k] != b.get(k):
            reasons.append(f"{k} 缺失或不一致")
    if (a.get("kv") or {}).get("verified") is not True:
        reasons.append("缓存布局未经核实")

    def evidence(rows, cfg):
        output = {}
        for r in rows:
            if r["phase"] == "soak" or not r.get("normal"):
                continue
            key = (r["case"], r["context"], r["round"] % 100)
            c = r["counters"]
            if c.get("engine") != cfg.get("engine") or c.get("context") != r["context"]:
                reasons.append("实测引擎或上下文与计划不符")
            if c.get("truncated") is not False:
                reasons.append("无法确认完整输入")
            output[key] = (r.get("prompt_digest"), c.get("prompt_eval_count"),
                           c.get("think"), c.get("cache_hits"), r.get("options"))
        return output

    left, right = evidence(groups["A"], a), evidence(groups["B"], b)
    if not left or left != right or any(None in v for v in left.values()):
        reasons.append("实测输入、生成选项、思考开关或缓存命中缺失或不一致")
    result["reasons"] = list(dict.fromkeys(reasons))
    if not reasons:
        result["effective"] = requested
    if requested == "quantization":
        result["grade"] = "C" if reasons else "A" if "source_digest" in keys else "B"
    return result


def comparison(plan, groups):
    if len(groups) != 2:
        return {}
    a, b = (short_round(groups[k]) for k in "AB")
    result = {
        "attribution": attribution(plan, groups),
        "short": {key: paired(a, b, key) for key in ("total_s", "ttft_s")},
    }
    if plan.get("same_document"):
        result["document"] = {}
        for context in plan["contexts"]:
            a, b = ([r for r in groups[k] if r["phase"] == "document"
                     and r["context"] == context and r.get("normal")
                     and r.get("length") == "verified"
                     and r["counters"].get("truncated") is not True] for k in "AB")
            result["document"][str(context)] = {
                key: paired(a, b, key) for key in ("total_s", "ttft_s")
            }
    for phase in ("zh", "python"):
        a, b = ([r for r in groups[k] if r["phase"] == phase] for k in "AB")
        result[phase] = agreement(a, b)
        result[phase]["time"] = paired(list(first_answers(a).values()),
                                       list(first_answers(b).values()), "total_s")
    return result


def recommendations(plan, configs, compare):
    notes = []
    labels = {"pass": "达到本次全部目标", "fail": "未达到要求",
              "unverified": "证据不足", "unset": "未设硬指标"}
    for k, c in configs.items():
        goal = c["goals"]
        if goal["status"] != "unset" or len(configs) == 1:
            notes.append(" · ".join([k, labels[goal["status"]], *goal["reasons"]]))
    if not compare:
        return notes
    if compare["attribution"]["reasons"]:
        notes.append("严格对照条件不完整，仅比较本次配置的使用体验。")
    if any(c["goals"]["status"] in ("fail", "unverified") for c in configs.values()):
        if not any(c["goals"]["status"] == "pass" for c in configs.values()):
            notes.append("本轮没有确认符合全部要求的配置。")
        return notes
    t = compare["short"]["total_s"]
    w = compare["short"]["ttft_s"]
    if all(c["short"]["total_s_n"] == 5 for c in configs.values()) and t["faster"]:
        if t["faster"] == w["faster"]:
            notes.append(f"交互 · {t['faster']} 在本轮同题短测中更早返回正文，也更快完成整题。")
        else:
            notes.append(f"交互 · {t['faster']} 在本轮同题短测中更快完成整题。"
                         + (f"{w['faster']} 更早返回正文。" if w["faster"] else ""))
    else:
        notes.append("交互 · 整题计时不完整或差距不足，暂不排序。")
    if plan["preset"] == "quick":
        return notes + ["快速检查只评估运行和响应，尚未验证答案质量。"]
    for phase, label in (("zh", "中文"), ("python", "编程")):
        a, b = (configs[k][phase] for k in "AB")
        pair = compare[phase]
        if not a["planned"]:
            continue
        if pair["unpaired"] or a["status"] != "complete" or b["status"] != "complete":
            notes.append(f"{label} · 同题判定不完整，暂不排序。")
            continue
        delta = b["passed"] - a["passed"]
        if delta:
            lead = "A" if delta < 0 else "B"
            caution = "结论临界，建议复核有分歧的题目。" if abs(delta) == 1 else ""
            notes.append(f"{label} · {lead} 在固定题集多通过 {abs(delta)} 题。" + caution)
        elif pair["time"]["faster"]:
            notes.append(f"{label} · 通过数相同，{pair['time']['faster']} 整题耗时更短。")
        else:
            notes.append(f"{label} · 通过数相同，无法确认稳定的耗时差异。")
    target = plan.get("soak_at")
    if target:
        passed = [k for k, c in configs.items() if c["soak"]["status"] == "pass"
                  and c["retrieval"].get(str(target), {}).get("status") == "pass"]
        if len(passed) == 2:
            delta = configs["B"]["soak"]["completed"] - configs["A"]["soak"]["completed"]
            notes.append("长文 · 目标档检索与稳定性均通过。"
                         + (f"{'B' if delta > 0 else 'A'} 在窗口内多完成 {abs(delta)} 次。"
                            if delta else " 窗口内完成量相同。"))
        elif passed:
            notes.append(f"长文 · 只有 {passed[0]} 同时通过目标档检索与稳定性验证。")
        else:
            notes.append("长文 · 尚无配置同时通过目标档检索与稳定性验证。")
    return notes
