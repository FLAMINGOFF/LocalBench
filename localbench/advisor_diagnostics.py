"""Thresholds flag symptoms. A flag never establishes a cause or a safe operating limit."""

from __future__ import annotations

from collections import defaultdict
from statistics import median

from . import advisor, community, insights

_ACTION = {
    "thermal": (
        "有热压力或降频记录。冷却后以相同电源和并发复测。",
        "Thermal pressure or throttling. Let the machine cool and repeat at the same power setting and load.",
    ),
    "pressure": (
        "观察到内存压力。先缩短上下文或减少并发，再复测。",
        "Memory pressure. Try a shorter context or fewer simultaneous requests and retest.",
    ),
    "bandwidth": (
        "实测接近带宽参考值。核实峰值来源，单独减少权重量化位数复测。",
        "Near the bandwidth reference. Verify its source, then retest with smaller weights.",
    ),
    "noise": (
        "长尾延迟偏高。关闭非必要后台任务并重复测试，核对生成长度差异。",
        "High tail latency. Close unrelated apps, repeat and compare output lengths.",
    ),
    "stream": (
        "流式输出存在长间隔。请检查分块策略并对比本机运行框架。",
        "Large stream gaps. Check chunking and compare with a local runtime.",
    ),
    "quality": (
        "配对题目正确率下降。核对失败样本，单独恢复较高精度或较早版本后复测。",
        "Matched quality declined. Inspect failures and retest at higher precision or on the earlier version.",
    ),
    "decline": (
        "持续运行时速度下降。请对照温度、供电与换页时间线。",
        "Speed declined under sustained load. Check temperature, power and swap over time.",
    ),
    "context": (
        "较长输入与窗口下生成变慢。固定输出长度，降低上下文后复测。",
        "Decode slowed with longer input and context. Keep output length fixed and retest a smaller window.",
    ),
    "knee": (
        "此并发数达到测试峰值的九成。用独立测试复核吞吐与长尾延迟。",
        "Smallest width reaching 90% of peak throughput. Retest throughput and latency tails independently.",
    ),
    "peers": (
        "低于同硬件同负载的对照中位数。先排除电源策略和后台负载差异。",
        "Below the matched hardware and workload median. Check power mode and background load.",
    ),
    "failed": (
        "此行没有完成。请检查原始报告与预检，单独重试。",
        "This row did not complete. Check its report and preflight, then retry separately.",
    ),
}


def _peers(home):
    buckets = defaultdict(dict)

    def collect(entry, source):
        if community.comparable(entry):
            key = (entry["cohort"], entry["chip"], entry["memory_gib"], source)
            buckets[key][entry["evidence_digest"]] = entry["generation_tps"]

    try:
        for item in insights._reviewed(home):
            collect(item["entry"], "reviewed")
    except (ValueError, OSError):
        pass
    if (home / "community-v1.json").exists():
        try:
            for entry in community.board(home)["entries"]:
                collect(entry, "self_reported")
        except (ValueError, OSError):
            pass
    return buckets


def diagnose(home, runs=None, language="zh"):
    findings = []
    peers = _peers(home)
    checked = monitored = matches = 0
    selected = []

    def note(
        code, evidence, index=None, model="", source="local", level="warning", run=None
    ):
        findings.append(
            {
                "code": code,
                "level": level,
                "run": run or selected[-1],
                "row": index,
                "model": model,
                "source": source,
                "evidence": evidence,
                "action": _ACTION[code][language != "zh"],
            }
        )

    for report in advisor._history(home, runs):
        if report["synthetic"]:
            raise ValueError("Performance Doctor requires real Lab runs")
        selected.append(report["run"])
        for i, row in enumerate(report["rows"]):
            if (
                row.get("status") != "complete"
                or row.get("errors")
                or row.get("unverified")
            ):
                note("failed", row.get("suite", "unknown"), i)
                continue
            checked += 1
            t = row.get("telemetry") or {}
            m = row.get("metrics") or {}

            def metric(k, m=m):
                return m.get(k, {}).get("mean") or 0

            name = (
                row.get("variant", {}).get("model", row["model"]).split("/")[-1][:120]
            )
            if t.get("count", 0) >= 2:
                monitored += 1
            if t.get("throttled") or t.get("thermal_state") in ("serious", "critical"):
                note(
                    "thermal",
                    f"thermal={t.get('thermal_state')} · throttled={t.get('throttled')}",
                    i,
                    name,
                    level="high",
                )
            growth = t.get("trend", {}).get("swap_growth_bytes", 0) / 2**20
            onset = t.get("pressure_onset")
            if onset or growth >= 256:
                note(
                    "pressure",
                    f"Swap +{growth:.1f} MiB"
                    + (f" · {onset['elapsed_s']:.1f} s" if onset else ""),
                    i,
                    name,
                    level="high",
                )
            bw = t.get("stats", {}).get("bandwidth_pct", {})
            if bw.get("n", 0) >= 3 and (bw.get("mean") or 0) >= 80:
                note("bandwidth", f"{bw['mean']:.1f}% · n={bw['n']}", i, name)
            tail = row.get("latency_s", {})
            if (
                tail.get("n", 0) >= 20
                and tail.get("p50")
                and tail.get("p95", 0) >= 2 * tail["p50"]
            ):
                note(
                    "noise",
                    f"P50 {tail['p50']:.2f} s · P95 {tail['p95']:.2f} s · n={tail['n']}",
                    i,
                    name,
                )
            if metric("decline_pct") >= 10:
                note("decline", f"{metric('decline_pct'):.1f}%", i, name)
            if metric("stream_gap_p95_s") >= 0.5:
                note("stream", f"P95 {metric('stream_gap_p95_s'):.2f} s", i, name)
            if not peers or row["suite"] != "performance":
                continue
            try:
                entry = community.measurement(report, i, publishing=True)
            except (ValueError, KeyError, TypeError):
                continue
            if not community.comparable(entry):
                continue
            for source in ("reviewed", "self_reported"):
                key = (entry["cohort"], entry["chip"], entry["memory_gib"], source)
                other = [
                    v
                    for k, v in peers.get(key, {}).items()
                    if k != entry["evidence_digest"]
                ]
                if len(other) < 3:
                    continue
                matches += 1
                rate = entry["generation_tps"]
                if rate < 0.8 * median(other):
                    note(
                        "peers",
                        f"{rate:.1f} vs {median(other):.1f} token/s · n={len(other)}",
                        i,
                        name,
                        source,
                    )
        for c in report.get("curves", []):
            if c["kind"] == "concurrency" and c.get("knee"):
                note("knee", "×" + str(c["knee"]), model=c["model"], level="info")
            if c["kind"] == "context" and c["metric"] == "generation_tps":
                points = [p for p in c["points"] if p["y"] and p["error_rate"] == 0]
                if len(points) >= 2 and points[-1]["y"] < 0.8 * points[0]["y"]:
                    note(
                        "context",
                        " → ".join(
                            f"{p['x']} ctx · {p['y']:.1f} token/s"
                            for p in (points[0], points[-1])
                        ),
                        model=c["model"],
                    )
    if selected:
        analysis = advisor.analyze(advisor._history(home, ",".join(selected)))
        for pair in analysis["timeline"] + analysis["tradeoffs"]:
            if pair["metric"] == "accuracy" and (pair["regression"] or pair["watch"]):
                note(
                    "quality",
                    f"{pair['axis']} · {pair['difference'] * 100:.1f} pp · n={pair['pairs']}",
                    model=pair["model"],
                    run=pair["to_run"],
                    level="high" if pair["regression"] else "warning",
                )
    findings.sort(key=lambda f: ("high", "warning", "info").index(f["level"]))
    return {
        "checked": checked,
        "monitored": monitored,
        "peer_matches": matches,
        "runs": selected,
        "findings": [dict(f, id=str(i)) for i, f in enumerate(findings)],
        "caveat": "仅提示可复测的现象。缺少传感器或对照不代表设备健康。"
        if language == "zh"
        else "Symptoms to retest. Missing sensors or peers cannot establish a clean bill of health.",
    }
