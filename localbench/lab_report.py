"""Deterministic, self-contained Lab HTML. Render committed summaries only."""

import math
from contextvars import ContextVar
from datetime import datetime
from html import escape
from itertools import groupby

_LANGUAGE = ContextVar("lab_report_language", default="zh")

_SUITES = {
    "reading": ("阅读理解", "Reading"),
    "culture": ("文化理解", "Culture"),
    "english": ("英文理解", "English"),
    "coding": ("代码生成", "Python generation"),
    "multitool": ("多步工具调用", "Tool chains"),
    "ocr": ("文字识别", "OCR"),
    "conversation": ("多轮性能", "Conversation timing"),
    "prefix": ("前缀缓存", "Prefix cache"),
    "prefill": ("提示预填充", "Prefill"),
    "decode": ("解码速度", "Decoding"),
    "mixed": ("混合负载", "Mixed load"),
    "resident": ("多模型驻留", "Model residency"),
    "bilingual": ("双语理解", "Bilingual tasks"),
    "contamination": ("污染探针", "Contamination probe"),
    "consistency": ("一致性", "Consistency"),
    "engineering": ("工程修复", "Engineering"),
    "document": ("文档理解", "Documents"),
    "table": ("表格理解", "Tables"),
    "chart": ("图表理解", "Charts"),
    "rag": ("检索增强生成", "Retrieval-augmented generation"),
    "audio": ("音频理解", "Audio"),
    "video": ("视频理解", "Video"),
    "performance": ("推理性能", "Performance"),
    "math": ("数学", "Math"),
    "logic": ("逻辑推理", "Reasoning"),
    "code": ("编程", "Coding"),
    "long": ("长文检索", "Long context"),
    "vision": ("视觉理解", "Vision"),
    "tools": ("工具调用", "Tool use"),
    "agent": ("多步任务", "Multi-step tasks"),
    "custom": ("自定义题集", "Custom tasks"),
    "stress": ("并发压力", "Concurrency"),
    "hallucination": ("幻觉检测", "Hallucination"),
    "instruction": ("指令遵循", "Instructions"),
    "structured": ("结构化输出", "Structured output"),
    "memory": ("多轮记忆", "Conversation memory"),
    "startup": ("启动延迟", "Startup"),
    "soak": ("持续运行", "Sustained generation"),
    "embedding": ("向量检索", "Embedding"),
    "reranker": ("重排序", "Reranking"),
}
_STATES = {
    "complete": ("已完成", "Complete"),
    "partial": ("部分完成", "Partial"),
    "failed": ("运行失败", "Failed"),
    "stopped": ("已停止", "Stopped"),
    "running": ("运行中", "Running"),
    "pass": ("通过", "Pass"),
    "fail": ("未通过", "Fail"),
    "error": ("运行错误", "Error"),
    "unverified": ("未验证", "Unverified"),
    "ok": ("正常完成", "OK"),
}
_ADDITIONAL = {
    "stream_jitter_s": ("分片间隔标准差 · 秒", "Chunk gap SD · s"),
    "stream_gap_count": ("流式间隔数", "Chunk gaps"),
    "stream_gap_mean_s": ("平均分片间隔 · 秒", "Mean chunk gap · s"),
    "stream_gap_max_s": ("最长分片间隔 · 秒", "Longest chunk gap · s"),
    "stream_gap_p95_s": ("分片间隔 P95 · 秒", "Chunk gap P95 · s"),
    "stream_gap_p99_s": ("分片间隔 P99 · 秒", "Chunk gap P99 · s"),
    "stream_gap_p999_s": ("分片间隔 P99.9 · 秒", "Chunk gap P99.9 · s"),
    "first_turn_ttft_s": ("首轮首字 · 秒", "Initial TTFT · s"),
    "continued_turn_ttft_s": ("续聊首字 · 秒", "Follow-up TTFT · s"),
    "first_turn_total_s": ("首轮总时长 · 秒", "Initial latency · s"),
    "continued_turn_total_s": ("续聊总时长 · 秒", "Follow-up latency · s"),
    "first_turn_generation_tps": ("首轮生成 · token/s", "Initial generation · token/s"),
    "continued_turn_generation_tps": ("续聊生成 · token/s", "Follow-up generation · token/s"),
    "reclaimed_bytes": ("卸载后内存回收 · 字节", "Memory recovered · bytes"),
    "post_unload_delta_bytes": ("卸载后内存净变化 · 字节", "Net memory change · bytes"),
    "moe_active_experts": ("实测每 token 专家数", "Observed experts per token"),
    "moe_peak_share": ("最繁忙专家占比", "Busiest expert share"),
    "moe_used_fraction": ("专家覆盖率", "Expert coverage"),
    "external_power_w": ("外部仪表 · W", "External meter · W"),
    "agreement": ("全体裁判一致率", "Unanimous ratings"),
    "pairwise_agreement": ("裁判两两一致率", "Pairwise agreement"),
    "fleiss_kappa": ("Fleiss κ", "Fleiss κ"),
    "grading_coverage": ("判题覆盖率", "Grading coverage"),
    "pass_at_k": ("Pass@k", "Pass@k"),
    "prefix_hit_fraction": ("重放缓存命中率", "Replay cache hit rate"),
    "prefix_first_s": ("首次首段正文 · 秒", "First request TTFT · s"),
    "prefix_replay_s": ("重放首段正文 · 秒", "Replay TTFT · s"),
    "reference_match_rate": ("参考补丁匹配率", "Reference patch matches"),
    "load_disk_read_bytes": ("加载读取 · 字节", "Load reads · bytes"),
    "load_disk_write_bytes": ("加载写入 · 字节", "Load writes · bytes"),
    "load_disk_read_mbps": ("加载读取速度 · MB/s", "Load reads · MB/s"),
    "battery_pct": ("电池电量 · %", "Battery level · %"),
    "estimated_tflops": ("稠密计算估算 · TFLOPS", "Dense estimate · TFLOPS"),
    "compute_peak_pct": ("理论算力占比估算 · %", "Estimated compute / peak · %"),
    "weight_rate_gbps": ("权重读取估算 · GB/s", "Estimated weight rate · GB/s"),
    "weight_peak_pct": ("理论带宽占比估算 · %", "Estimated weight rate / peak · %"),
    "weights_loss_pp": ("权重量化通过率损失 · 百分点", "Weight pass-rate loss · pp"),
    "kv_loss_pp": ("KV 通过率损失 · 百分点", "KV pass-rate loss · pp"),
    "wer": ("词错误率", "WER"),
    "cer": ("字符错误率", "CER"),
    "anls": ("ANLS", "ANLS"),
    "prefill_power_w": ("预填充功耗 · W", "Prefill power · W"),
    "decode_power_w": ("解码功耗 · W", "Decode power · W"),
    "kv_tokens": ("KV 缓存 token", "KV tokens"),
    "kv_occupancy_pct": ("KV 占用 · %", "KV occupancy · %"),
    "kv_growth_tokens": ("KV 增量 · token", "KV growth · tokens"),
    "reasoning_fraction": ("思考 token 占比", "Reasoning share"),
    "visible_tps": ("可见输出 · token/s", "Visible output · token/s"),
    "active_expert_fraction": ("激活专家占比", "Active experts"),
    "swap_growth_bytes": ("交换增长 · 字节", "Swap growth · bytes"),
    "memory_slope_bytes_s": ("内存趋势 · 字节/秒", "Memory slope · bytes/s"),
    "judge_score": ("本地评审分", "Local judge score"),
    "spearman": ("Spearman 相关系数", "Spearman correlation"),
    "recall_at_10": ("Recall@10", "Recall@10"),
    "ndcg_at_10": ("nDCG@10", "nDCG@10"),
}
_METRICS = {
    **_ADDITIONAL,
    "input_tps": ("输入 · token/s", "Input · token/s"),
    "prompt_tps": ("MLX 提示 · token/s", "MLX prompt · token/s"),
    "cache_hits": ("命中 token", "Cached tokens"),
    "reasoning_tokens": ("思考 token", "Reasoning tokens"),
    "draft_tokens": ("草稿 token", "Draft tokens"),
    "accepted_tokens": ("采纳 token", "Accepted tokens"),
    "draft_acceptance": ("草稿采纳率", "Draft acceptance"),
    "error_rate": ("错误率", "Error rate"),
    "hallucination_rate": ("幻觉率", "Hallucination rate"),
    "generation_tps": ("生成 · token/s", "Generation · token/s"),
    "throughput_tps": ("总吞吐 · token/s", "Throughput · token/s"),
    "ttft_s": ("首段正文 · 秒", "First text · s"),
    "total_s": ("整题 · 秒", "Completion · s"),
    "cold_s": ("冷启动 · 秒", "Cold · s"),
    "warm_s": ("热启动 · 秒", "Warm · s"),
    "cold_ttft_s": ("冷首段 · 秒", "Cold first text · s"),
    "warm_ttft_s": ("热首段 · 秒", "Warm first text · s"),
    "load_s": ("加载 · 秒", "Load · s"),
    "decline_pct": ("降速 · %", "Slowdown · %"),
    "accuracy": ("平均通过率", "Mean pass rate"),
    "items_s": ("条目 / 秒", "Items/s"),
    "recall_at_1": ("Recall@1", "Recall@1"),
    "mrr": ("MRR", "MRR"),
    "bandwidth_pct": ("带宽占用 · %", "Bandwidth used · %"),
}
_RATIOS = {
    "agreement", "pairwise_agreement", "moe_peak_share", "moe_used_fraction",
    "grading_coverage", "pass_at_k", "prefix_hit_fraction", "reference_match_rate", "wer", "cer",
    "active_expert_fraction",
    "reasoning_fraction",
    "recall_at_10",
    "accuracy",
    "recall_at_1",
    "draft_acceptance",
    "error_rate",
    "hallucination_rate",
}
_AXES = {
    "input": ("目标输入", "Target input"),
    "output": ("输出上限", "Output limit"),
    "batch": ("批大小", "Batch size"),
    "context": ("上下文", "Context"),
    "concurrency": ("并发", "Concurrency"),
    "kv": ("KV 缓存", "KV cache"),
    "runtime": ("运行时", "Runtime"),
    "speculative": ("推测解码", "Speculative decoding"),
}


def _t(zh, en):
    language = _LANGUAGE.get()
    if language in ("ja", "ko"):
        from .lab_translations import LABELS
        return LABELS.get(en, (en, en))[int(language == "ko")]
    return en if language == "en" else zh


def _label(key, catalog=_METRICS):
    return _text(_t(*catalog[key]) if key in catalog else key)


def _text(value):
    return "—" if value is None else escape(str(value), quote=True)


def _stamp(value):
    try:
        return datetime.fromisoformat(value).isoformat(sep=" ", timespec="seconds")
    except (TypeError, ValueError):
        return _text(value)


def _num(value, digits=2, *, signed=False, percent=False):
    if type(value) not in (int, float) or not math.isfinite(value):
        return "—"
    if percent:
        value *= 100
    return format(value, f"{'+' if signed else ''},.{digits}f") + (
        "%" if percent else ""
    )


def _stat(row, key):
    data = row.get("metrics", {}).get(key, {})
    pct = key in _RATIOS
    digits = 1 if pct else 3 if key.endswith("_s") and key != "requests_s" else 2
    mean = _num(data.get("mean"), digits, percent=pct)
    if mean == "—":
        return mean
    lo = _num(data.get("low"), digits, percent=pct)
    hi = _num(data.get("high"), digits, percent=pct)
    interval = f"{lo} – {hi}" if "—" not in (lo, hi) else _t("区间未测", "No interval")
    source = ""
    if key == "generation_tps":
        methods = {
            call.get("generation_source")
            for sample in row.get("samples", [])
            for call in sample.get("calls", [])
            if "generation_tps" in call
        }
        if "estimated" in methods:
            source = f'<small class="warn">{_t("含客户端估算", "Includes estimates")}</small>'
        elif None in methods:
            source = (
                f'<small class="warn">{_t("来源未核实", "Unverified source")}</small>'
            )
    return f"<strong>{mean}</strong><small>{interval} · n={_text(data.get('n'))}</small>{source}"


def _badge(status):
    color = "good" if status in ("complete", "pass", "ok") else "warn"
    return f'<span class="badge {color}">{_label(status, _STATES)}</span>'


def _table(headings, body):
    head = "".join(f'<th scope="col">{label}</th>' for label in headings)
    rows = "".join(
        f'<tr><th scope="row">{name}</th>'
        + "".join(f"<td>{cell}</td>" for cell in cells)
        + "</tr>"
        for name, *cells in body
    )
    return (
        f'<div class="scroll" tabindex="0"><table><thead><tr>{head}</tr></thead>'
        f"<tbody>{rows}</tbody></table></div>"
    )


def _delta(row, complete, key):
    """Require the stored evidence for this comparison pair."""
    if not complete or row["status"] != "complete":
        return "—"
    if row is next(iter(complete.values())):
        return f'<span class="base">{_t("基准", "Baseline")}</span>'
    comparison = row.get("comparison") or {}
    base = complete.get(comparison.get("baseline"))
    if (
        not base
        or comparison.get("identical_workload") is not True
        or not row.get("workload")
        or row["workload"] != base.get("workload")
        or any(
            (row.get("variant") or {}).get(k) != (base.get("variant") or {}).get(k)
            for k in ("context", "concurrency", "batch")
        )
    ):
        return f'<span class="warn">{_t("任务不一致或未核实", "Different or unverified task")}</span>'
    if row.get("unverified") or base.get("unverified"):
        return f'<span class="warn">{_t("判定不全", "Incomplete grading")}</span>'
    stats = comparison.get("metrics", {}).get(key, {})
    difference = stats.get("difference")
    if difference is None:
        return "—"
    if key in _RATIOS:
        amount = _num(100 * difference, 1, signed=True) + _t(" 个百分点", " pp")
    else:
        unit = " s" if key.endswith("_s") else " token/s"
        amount = _num(difference, 3 if unit == " s" else 2, signed=True) + unit
        relative = _num(stats.get("percent"), 1, signed=True)
        if relative != "—":
            amount += f"<small>{relative}%</small>"
    return amount + f"<small>vs {_text(base['model'])}</small>"


def _model(row):
    name = _text(row["model"])
    bits = row.get("identity", {}).get("bits")
    hint = f" · {_text(bits)} bit" if bits else ""
    return f"{name}<small>{_badge(row['status'])}{hint}</small>"


def _timings(rows, complete, suite):
    parallel = suite in ("stress", "mixed", "resident")
    main = (
        "throughput_tps"
        if parallel
        else "cold_s"
        if suite == "startup"
        else "generation_tps"
    )
    if suite == "conversation":
        main = "continued_turn_ttft_s"
    if suite == "prefix":
        main = "prefix_hit_fraction"
    if suite == "prefill":
        main = (
            "input_tps"
            if any("input_tps" in row["metrics"] for row in rows)
            else "ttft_s"
        )
    header = [_t("模型", "Model"), _label(main), _t("相对基准", "Difference")]
    if parallel:
        header.extend(
            [
                _t("请求 / 秒", "Requests/s"),
                _t("请求 P50 · 秒", "P50 · s"),
                _t("请求 P95 · 秒", "P95 · s"),
            ]
        )
        note = _t(
            "总吞吐按每批成功请求的输出 token 总数除以该批墙钟耗时。P50 和 P95 使用有计时的成功请求。",
            "Throughput divides successful output tokens by elapsed time per batch. P50 and P95 cover timed successful requests.",
        )
        if suite == "resident":
            header.append(_t("未验证", "Unverified"))
            note += _t(
                " 未验证的请求无法证明模型同时驻留。",
                " Unverified requests do not establish simultaneous residency.",
            )
    elif suite == "startup":
        keys = ["warm_s", "load_s", "cold_ttft_s", "warm_ttft_s"]
        header.extend(map(_label, keys))
        note = _t(
            "冷启动耗时包含加载与首次请求。热启动耗时使用紧接着的第二次请求。",
            "Cold time includes loading and the first request. Warm time covers the next request.",
        )
    else:
        secondary = "input_tps" if main == "ttft_s" else "ttft_s"
        if suite == "conversation":
            secondary = "first_turn_ttft_s"
        header.extend(
            [
                _label(secondary),
                _label("total_s"),
                _t("输入 / 输出 token", "Tokens in / out"),
            ]
        )
        note = _t(
            "输入与输出为后端报告的平均实际 token 数。分词器、缓存命中或提前停止均可能影响速度。",
            "Token counts are actual backend means. Tokenization, cache hits and early stops may affect speed.",
        )
        if suite == "soak":
            header.append(_label("decline_pct"))
            note = _t(
                "比较每轮开头和结尾各约 20% 的生成速度，至少需要五个有效样本。正值表示减速。仅凭速度无法判定降频。",
                "Slowdown compares the first and last fifths of each run with at least five readings. Positive values mean slower generation. This alone cannot identify throttling.",
            )
    header.append(_t("错误 / 样本", "Errors / samples"))
    body = []
    for row in rows:
        cells = [_model(row), _stat(row, main), _delta(row, complete, main)]
        if parallel:
            latency = row.get("latency_s", {})
            cells.extend(
                [
                    _stat(row, "requests_s"),
                    _num(latency.get("p50"), 3),
                    _num(latency.get("p95"), 3)
                    + f"<small>n={_text(latency.get('n'))}</small>",
                ]
            )
            if suite == "resident":
                cells.append(_text(row.get("unverified")))
        elif suite == "startup":
            cells.extend(_stat(row, k) for k in keys)
        else:
            counts = [
                _num(row["metrics"].get(k, {}).get("mean"), 1)
                for k in ("prompt_tokens", "completion_tokens")
            ]
            cells.extend(
                [_stat(row, secondary), _stat(row, "total_s"), " / ".join(counts)]
            )
            if suite == "soak":
                cells.append(_stat(row, "decline_pct"))
        cells.append(
            f"{_text(row['errors'])} / {_text(row['count'])}"
            if row["count"]
            else _t("无样本", "No samples")
        )
        body.append(cells)
    return _table(header, body) + f"<p>{note}</p>"


def _quality(rows, complete, suite):
    extra = (
        ["items_s", "recall_at_1", "mrr"] if suite in ("embedding", "reranker") else []
    )
    for key in ("grading_coverage", "pass_at_k", "reference_match_rate", "kv_loss_pp", "weights_loss_pp"):
        if any(key in row["metrics"] for row in rows):
            extra.append(key)
    if any("judge_score" in row["metrics"] for row in rows):
        extra.append("judge_score")
    if suite == "hallucination":
        extra.append("hallucination_rate")
    header = [
        _t("模型", "Model"),
        _t("通过 / 已判", "Pass / graded"),
        _label("accuracy"),
        _t("相对基准", "Difference"),
        *map(_label, extra),
        _t("未通过", "Failed"),
        _t("未验证", "Unverified"),
        _t("运行错误", "Errors"),
    ]
    body = []
    for row in rows:
        judged, passed = row["judged"], row["passed"]
        verdict = (
            f"{_text(passed)} / {_text(judged)}" if judged else _t("未判定", "Ungraded")
        )
        if judged:
            verdict += f'<meter min="0" max="1" value="{passed / judged:.5f}"></meter>'
        body.append(
            [
                _model(row),
                verdict,
                _stat(row, "accuracy"),
                _delta(row, complete, "accuracy"),
                *(_stat(row, k) for k in extra),
                _text(judged - passed),
                _text(row["unverified"]),
                _text(row["errors"]),
            ]
        )
    return _table(header, body)


def _valid(x):
    return type(x) in (int, float) and math.isfinite(x)


def _trace(points, *, marks=False):
    """Build SVG from numeric coordinates only. Break paths at missing samples."""
    valid = [y for x, y in points if _valid(x) and _valid(y)]
    xs = [x for x, _ in points if _valid(x)]
    if not valid:
        return "<p>—</p>"
    low, high = min(valid), max(valid)
    left, right = min(xs), max(xs)
    commands, dots = [], []
    pen = False
    for x, y in points:
        if not _valid(x) or not _valid(y):
            pen = False
            continue
        u = 4 + 392 * (x - left) / (right - left) if right > left else 200
        v = 76 - 72 * (y - low) / (high - low) if high > low else 40
        commands.append(f"{'L' if pen else 'M'}{u:.2f} {v:.2f}")
        if marks or not pen:
            dots.append(f'<circle cx="{u:.2f}" cy="{v:.2f}" r="3"/>')
        pen = True
    return (
        f'<svg aria-hidden="true" viewBox="0 0 400 80"><path d="M4 4H396 M4 40H396 M4 76H396" stroke="#d7e5e3"/>'
        f'<path d="{" ".join(commands)}" stroke="currentColor" stroke-width="2.6" fill="none"/>{"".join(dots)}</svg>'
    )


def _tile(title, points, unit, source=None):
    data = [y for _, y in points if _valid(y)]
    hint = f"<small>{_text(source)}</small>" if source else ""
    if data:
        text = f"{_num(min(data))} – {_num(max(data))} {unit} · n={len(data)}"
    else:
        text = _t("暂无读数", "No readings")
    return (
        f"<article><b>{title}</b>{_trace(points)}<small>{text}</small>{hint}</article>"
    )


def _monitor(row):
    telem = row.get("telemetry") or {}
    samples = telem.get("samples") or []
    traces = []
    for rep, run in groupby(row.get("timeline", []), key=lambda p: p.get("repeat")):
        points = [(p.get("elapsed_s"), p.get("generation_tps")) for p in run]
        title = _t("持续运行", "Sustained generation") + " · " + _text(rep)
        traces.append(_tile(title, points, "token/s", _num(points[-1][0]) + " s"))
    if not samples and not traces:
        return ""
    info = []
    if samples:
        sensors = {
            "cpu_pct": ("CPU", "%"),
            "gpu_pct": ("GPU", "%"),
            "memory_used_bytes": (_t("已用内存", "Memory used"), "GiB"),
            "power_w": (_t("功耗", "Power"), "W"),
            "temperature_c": (_t("温度", "Temperature"), "°C"),
            "bandwidth_gbps": (_t("内存带宽", "Memory bandwidth"), "GB/s"),
        }
        for key, (title, unit) in sensors.items():
            scale = 2**30 if key == "memory_used_bytes" else 1
            points = [
                (s.get("elapsed_s"), s[key] / scale if _valid(s.get(key)) else None)
                for s in samples
            ]
            traces.append(_tile(title, points, unit, telem.get("sources", {}).get(key)))
        fields = [
            (_t("监测时长", "Duration"), "duration_s", "s"),
            (_t("能耗", "Energy"), "energy_j", "J"),
            (_t("每 token 能耗", "Per token"), "joules_per_token", "J/token"),
            (_t("功耗覆盖率", "Power coverage"), "energy_coverage_pct", "%"),
        ]
        values = [
            f"{label} {_num(telem.get(key), 3)} {unit}"
            if _valid(telem.get(key))
            else f"{label} —"
            for label, key, unit in fields
        ]
        if telem.get("thermal_state"):
            values.append(_t("热状态 ", "Thermal ") + _text(telem["thermal_state"]))
        if telem.get("throttled") is True:
            values.append(_t("检测到降频", "Throttling detected"))
        info.append(" · ".join(values))
        info.append(
            _t(
                "整机内存与功耗可能包含其他进程。",
                "Power and memory readings may include other processes.",
            )
        )
        info.extend(map(_text, telem.get("limitations", [])))
    note = _t(
        "横轴为经过时间。各图按自身范围缩放，缺失数据留空。",
        "Each trace uses its observed range over elapsed time. Gaps indicate missing readings.",
    )
    title = _text(row["model"]) + " · " + _t("设备与运行曲线", "Device and run traces")
    return (
        f'<details><summary>{title}</summary><p>{note}</p><div class="tiles">{"".join(traces)}</div>'
        + "".join(f"<p>{line}</p>" for line in info)
        + "</details>"
    )


def _radar(rows, suites):
    """Use only axes where all models have a measured, matched comparison."""
    palette = ("#008575", "#5954be", "#c66b00", "#ba3778", "#2365be", "#893da6")
    models = list(dict.fromkeys(row["model"] for row in rows))
    if not 2 <= len(models) <= len(palette):
        return ""
    axes = []
    for suite in suites:
        members = {
            row["model"]: row
            for row in rows
            if row["suite"] == suite
            and row["status"] == "complete"
            and not row.get("unverified")
            and not row.get("errors")
        }
        if len(members) != len(models):
            continue
        base = next(iter(members.values()))
        if not base.get("workload") or any(
            (r.get("comparison") or {}).get("baseline") != base["model"]
            or (r.get("comparison") or {}).get("identical_workload") is not True
            or r.get("workload") != base["workload"]
            for r in members.values()
            if r is not base
        ):
            continue
        keys = {
            "performance": ["generation_tps", "ttft_s", "total_s"],
            "stress": ["throughput_tps"],
        }.get(suite, ["accuracy"])
        for key in keys:
            if any(
                key not in r["comparison"]["metrics"]
                for r in members.values()
                if r is not base
            ):
                continue
            values = [members[m]["metrics"].get(key, {}).get("mean") for m in models]
            if not all(_valid(v) and v >= 0 for v in values):
                continue
            if key == "accuracy":
                label = _label(suite, _SUITES)
                if max(values) > 1:
                    continue
            elif key.endswith("_s"):
                if min(values) <= 0:
                    continue
                label = _label(key)
                values = [min(values) / v for v in values]
            else:
                if not max(values):
                    continue
                label = _label(key)
                values = [v / max(values) for v in values]
            axes.append((label, values))
    if len(axes) < 3:
        return ""

    def point(i, factor):
        angle = math.tau * i / len(axes) - math.pi / 2
        return (
            160 + 130 * factor * math.cos(angle),
            160 + 130 * factor * math.sin(angle),
        )

    def polygon(values, color, fill="none"):
        coords = " ".join(
            "{:.2f},{:.2f}".format(*point(i, v)) for i, v in enumerate(values)
        )
        return f'<polygon points="{coords}" stroke="{color}" stroke-width="2" fill="{fill}" fill-opacity=".1"/>'

    plot = [polygon([f] * len(axes), "#d6e8e5") for f in (0.25, 0.5, 0.75, 1)]
    for i in range(len(axes)):
        x, y = point(i, 1.13)
        plot.append(
            f'<text x="{x:.2f}" y="{y:.2f}" text-anchor="middle" dominant-baseline="middle">{i + 1}</text>'
        )
    legend = []
    for j, model in enumerate(models):
        color = palette[j]
        plot.append(polygon([vs[j] for _, vs in axes], color, color))
        legend.append(f'<span style="color:{color}">●</span> {_text(model)}')
    table = _table(
        [_t("相对值", "Normalized"), *legend],
        [
            [f"{i + 1} · {name}", *(_num(v, 1, percent=True) for v in values)]
            for i, (name, values) in enumerate(axes)
        ],
    )
    note = _t(
        "仅展示每个模型均完成并且匹配的指标。外圈表示通过率 100% 或本组最佳性能。耗时按最短耗时与当前耗时之比表示。",
        "Only matched, complete results appear. The outer ring marks 100% accuracy or the best observed performance. Latencies use the fastest time divided by each time.",
    )
    return (
        f'<section id="radar"><h2>{_t("多模型雷达图", "Model radar")}</h2><div class="sweep">'
        f'<svg aria-hidden="true" viewBox="0 0 320 320">{"".join(plot)}</svg>{table}</div><p>{note}</p></section>'
    )


def _curves(curves):
    if not curves:
        return ""
    title = _t("参数曲线", "Parameter sweeps")
    note = _t(
        "每条曲线按表格顺序等距绘制。缺少有效结果的点留空。建议并发为无错误档位中，吞吐达到最高值 90% 的最小并发数。",
        "Points follow the table order with equal spacing. Invalid results leave gaps. Suggested concurrency is the lowest error-free setting reaching 90% of the best error-free throughput.",
    )
    result = [f'<section id="curves"><h2>{title}</h2><p>{note}</p>']
    for i, curve in enumerate(curves):
        axis = _label(curve["kind"], _AXES)
        summary = " · ".join(
            [axis, _label(curve["suite"], _SUITES), _text(curve["model"])]
        )
        if curve.get("knee") is not None:
            summary += (
                " · " + _t("建议并发 ", "Suggested concurrency ") + _text(curve["knee"])
            )
        if curve.get("optimal") is not None:
            summary += " · " + _t("最高吞吐并发", "Peak throughput concurrency") + " " + _text(curve["optimal"])
        points = curve["points"]
        trace = _trace([(j, p.get("y")) for j, p in enumerate(points)], marks=True)
        key = curve["metric"]
        values = [
            [
                _text(p["label"]),
                _num(p.get("y"), 3, percent=key in _RATIOS),
                _num(p.get("ttft_s"), 3),
                _num(p.get("p95_s"), 3),
                _num(p.get("error_rate"), 1, percent=True),
            ]
            for p in points
        ]
        table = _table(
            [axis, _label(key), _label("ttft_s"), "P95 · s", _label("error_rate")],
            values,
        )
        result.append(
            f'<details{" open" if i == 0 else ""}><summary>{summary}</summary><div class="sweep">{trace}{table}</div></details>'
        )
    return "".join(result) + "</section>"


def _diagnostics(row):
    tables = []
    for name, title in (("ttft_s", _t("首段正文 · 秒", "First text · s")),
                        ("latency_s", _t("请求耗时 · 秒", "Request latency · s"))):
        stats = row.get(name)
        if stats:
            n = stats["n"]
            tables.append(_table([title, "P50", "P90", "P95", "P99", "P99.9"],
                                [["n=" + _text(n), *(_num(stats.get(k), 4) for k in ("p50", "p90", "p95")),
                                  _num(stats.get("p99") if n >= 100 else None, 4),
                                  _num(stats.get("p999") if n >= 1000 else None, 4)]]))
    if row.get("paused"):
        tables.append("<p>" + _t("已暂停，计时不宜横向比较。", "Paused during measurement. Avoid timing comparisons.") + "</p>")
    if power := row.get("power_comparison"):
        tables.append(_table([_t("电池相对接电 · %", "Battery vs AC · %"), "Δ %"],
                             [[_label(k), _num(v, 2)] for k, v in power.items()]))
    if onset := row.get("telemetry", {}).get("pressure_onset"):
        tables.append("<p>" + _t("首次内存压力或交换增长 · 秒", "First pressure or swap event · s") +
                      " " + _num(onset["elapsed_s"], 2) + "</p>")
    if gate := row.get("endurance"):
        state = _t("已核实", "Verified") if gate["verified"] else _t("未验证", "Unverified")
        tables.append("<p>" + _t("耐久验证", "Endurance evidence") + " " + _text(gate["hours"]) +
                      " h · " + state + " " + _text(", ".join(gate["reasons"])) + "</p>")
    for key, name in (
        ("language", _t("语言", "Language")),
        ("difficulty", _t("难度", "Difficulty")),
    ):
        values = (row.get("breakdown") or {}).get(key)
        if values:
            tables.append(
                _table(
                    [
                        name,
                        _t("通过 / 已判", "Pass / graded"),
                        _t("通过率", "Pass rate"),
                    ],
                    [
                        [
                            _text(label),
                            f"{_text(m['passed'])} / {_text(m['judged'])}",
                            _num(m["accuracy"], 1, percent=True),
                        ]
                        for label, m in sorted(values.items())
                    ],
                )
            )
    keys = {
        "consistent": _t("回答一致", "Identical answers"),
        "contamination_signal": _t("污染信号", "Contamination signal"),
        "judge_score": _t("评审分", "Judge score"),
        "judge_status": _t("评审结果", "Judge verdict"),
        "k": "k",
        "recall_at_k": "Recall@k",
        "mrr": "MRR",
        "ndcg": "nDCG",
        "answer_passed": _t("回答通过", "Answer passed"),
        "citations_passed": _t("引文通过", "Citations passed"),
    }
    samples = row.get("samples", [])
    selected = [
        key for key in keys if any(key in s.get("details", {}) for s in samples)
    ]
    if selected:

        def display(value):
            if type(value) is bool:
                return _t("是", "Yes") if value else _t("否", "No")
            return _num(value, 3) if type(value) is float else _text(value)

        tables.append(
            _table(
                [_t("题号", "Case"), _t("轮次", "Round"), *(keys[k] for k in selected)],
                [
                    [
                        _text(s.get("id")),
                        _text(s.get("repeat")),
                        *(display(s.get("details", {}).get(k)) for k in selected),
                    ]
                    for s in samples
                ],
            )
        )
        if "contamination_signal" in selected:
            tables.append(
                "<p>"
                + _t(
                    "探针信号仅供复核，无法证明训练数据来源。",
                    "Probe signals require review and cannot establish the training source.",
                )
                + "</p>"
            )
    if not tables:
        return ""
    return f"<details><summary>{_text(row['model'])} · {_t('分项统计', 'Detailed statistics')}</summary>{''.join(tables)}</details>"


def _evidence(rows):
    """Keep raw text and local paths out of the view, even when present in JSON."""
    result = []
    for row in rows:
        identity = row.get("identity", {})
        memory = identity.get("memory") or {}
        variant = row.get("variant") or {}
        meta = [
            (_t("电源", "Power source"), row.get("telemetry", {}).get("power_source")),
            (_t("目标输入", "Target input"), variant.get("input_tokens")),
            (_t("输出上限", "Output limit"), variant.get("output_tokens")),
            ("Pass@k", row.get("pass_at_k", {}).get("k")),
            (_t("引擎", "Engine"), identity.get("engine")),
            (_t("版本", "Version"), identity.get("version")),
            (_t("缓存策略", "Cache policy"), identity.get("cache_policy")),
            (_t("分组大小", "Group size"), identity.get("group_size")),
            (_t("上下文", "Context"), variant.get("context")),
            (_t("批大小", "Batch size"), variant.get("batch")),
            (_t("并发", "Concurrency"), variant.get("concurrency")),
            (_t("KV 缓存", "KV cache"), variant.get("kv_type")),
            (
                _t("内存峰值增量 / 字节", "Peak memory delta / bytes"),
                memory.get("peak_delta"),
            ),
            (_t("交换增长 / 字节", "Swap growth / bytes"), memory.get("swap_growth")),
            (_t("权重摘要", "Weight digest"), identity.get("digest")),
            (_t("任务摘要", "Task digest"), row.get("workload")),
            (
                _t("名称中的精度提示", "Precision hinted by name"),
                row.get("precision_hint"),
            ),
        ]
        fields = "".join(
            f"<dt>{k}</dt><dd>{_text(v)}</dd>" for k, v in meta if v is not None
        )
        reason = (
            f'<p class="warn">{_text(row["reason"])}</p>' if row.get("reason") else ""
        )
        records = []
        for item in row.get("samples", []):
            if item.get("status") == "ok":
                continue
            records.append(
                [
                    _text(item.get("id", item.get("slot"))),
                    _text(item.get("repeat")),
                    _badge(item["status"]),
                    _text(item.get("reason")),
                ]
            )
        table = (
            _table(
                [
                    _t("题号 / 并发序号", "Task / slot"),
                    _t("轮次", "Round"),
                    _t("判定", "Verdict"),
                    _t("原因", "Reason"),
                ],
                records,
            )
            if records
            else ""
        )
        extra = [
            "input_tps",
            "prompt_tps",
            "cache_hits",
            "reasoning_tokens",
            "draft_tokens",
            "accepted_tokens",
            "draft_acceptance",
            "error_rate",
            "bandwidth_pct",
            "throughput_tps",
            *_ADDITIONAL,
        ]
        if row["suite"] in ("stress", "mixed", "resident"):
            extra.extend(["generation_tps", "ttft_s"])
        observed = [
            [_label(key), _stat(row, key)] for key in extra if key in row["metrics"]
        ]
        if observed:
            table = (
                _table(
                    [
                        _t("补充指标", "More metrics"),
                        _t("均值与区间", "Mean and interval"),
                    ],
                    observed,
                )
                + table
            )
        result.append(_diagnostics(row))
        result.append(_monitor(row))
        result.append(
            f"<details><summary>{_text(row['model'])} · {_t('运行依据', 'Run evidence')}</summary>"
            f"{reason}<dl>{fields}</dl>{table}</details>"
        )
    return "".join(result)


def _section(suite, rows, index):
    complete = {r["model"]: r for r in rows if r["status"] == "complete"}
    if not rows:
        body = _t(
            "<p>本轮未收到该套件的结果。</p>", "<p>No results for this suite.</p>"
        )
    elif suite in (
        "performance",
        "stress",
        "startup",
        "soak",
        "mixed",
        "resident",
        "prefill",
        "decode",
        "prefix",
        "conversation",
    ):
        body = _timings(rows, complete, suite)
    else:
        body = _quality(rows, complete, suite)
    return f'<section id="s{index}"><h2>{_label(suite, _SUITES)}</h2>{body}{_evidence(rows)}</section>'


_STYLE = """
:root{color-scheme:light;--ink:#143b39;--sub:#536868;--line:#dae5e4;--accent:#006f65}
*{box-sizing:border-box}
body{margin:0;color:var(--ink);background:#f1f5f5;font:15px/1.6 -apple-system,BlinkMacSystemFont,"PingFang SC","Noto Sans CJK SC",sans-serif;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
main{max-width:1220px;padding:30px 28px;margin:auto}
header,section,aside{border-radius:17px;padding:24px 28px;background:white;border:1px solid var(--line)}
header{color:#fff;background:#123e3e;border:0}
.brand,nav,.grid,.meta{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.brand{justify-content:space-between}.brand b{letter-spacing:.02em;font-size:19px}.brand i{font-style:normal;color:#71ebd2;margin-right:9px}
h1{font-size:clamp(24px,3vw,36px);letter-spacing:-.035em;margin:24px 0 0}
.meta{color:#c4e5de;font-size:13px}.grid{padding-top:20px;border-top:1px solid #386160;margin-top:22px;gap:18px}
.grid div{flex:1 0 105px}.grid small{color:#bbdcd6}.grid b{font-size:21px;font-weight:550}
nav{margin:18px 0;gap:8px}
a{color:var(--accent);background:#fff;border-radius:7px;padding:6px 12px;text-decoration:none;border:1px solid var(--line)}
a:hover,summary:hover{background:#e4f4f1}
section,aside{margin:16px 0}
h2{font-size:20px;margin:0 0 16px}aside{background:#e4f0ec}
aside p,p,footer,small{font-size:13px;color:var(--sub)}
aside p{margin:5px 0}small{display:block;margin-top:4px;font-weight:400}
.badge,.base{font-weight:550;font-size:12px;display:inline-block;border-radius:5px;padding:2px 8px}
.good{background:#dbf3eb;color:#055849}.base{background:#e9edff;color:#334892}
.warn{color:#8a4704}.badge.warn{background:#fff0cc}
.scroll{overflow-x:auto;margin:10px 0 18px}
table{border-collapse:collapse;text-align:left;width:100%;font-size:14px}
thead{background:#eff5f4}th,td{padding:13px 10px;border-bottom:1px solid var(--line);vertical-align:top}
thead th{font-size:13px;white-space:nowrap}tbody th{min-width:132px;max-width:250px}
td{min-width:88px}strong{font-size:18px;color:var(--accent)}td small{min-width:108px;font-size:12px}
meter{display:block;max-width:100%;width:98px;height:11px;margin-top:6px}meter::-webkit-meter-optimum-value{background:#119988}
details{border-top:1px solid var(--line)}summary{cursor:pointer;padding:9px 0;color:var(--accent);font-size:14px}
dl{display:grid;grid-template-columns:minmax(6em,auto) 1fr;gap:6px 14px;font-size:13px}dd{margin:0;color:var(--sub)}
footer{padding:12px}
.tiles,.sweep{display:grid;align-items:center;grid-template-columns:repeat(auto-fit,minmax(min(100%,280px),1fr));gap:12px}
article{padding:14px;border-radius:11px;background:#f4f9f7}
svg{display:block;width:100%;margin:10px auto;color:#08786c;fill:currentColor}
article:nth-child(2n) svg{color:#5162ba}
.sweep{grid-template-columns:minmax(0,2fr) minmax(0,3fr)}
@media(max-width:850px){.sweep{grid-template-columns:minmax(0,1fr)}}
@media(max-width:700px){main{padding:12px}section,header,aside{padding:16px 12px}.grid{gap:12px}.grid b{font-size:18px}
nav a{font-size:13px;padding:5px 9px}th,td{padding:10px 7px}tbody th{min-width:104px}th:first-child{position:sticky;left:0;background:#f3f7f6}}
@media print{main{padding:0}nav{display:none}header,body{background:white;color:black}.meta,.grid small{color:black}
tr,details{break-inside:avoid}h2{break-after:avoid}.scroll{overflow:visible}td,th,td small,tbody th{min-width:0;padding:5px;white-space:normal}}
"""


def render(report: dict, language: str = "zh") -> str:
    """Select only UI labels. Model names, identifiers and recorded reasons stay intact."""
    token = _LANGUAGE.set(language)
    try:
        return _render(report)
    finally:
        _LANGUAGE.reset(token)


def _render(report):
    settings, rows = report.get("settings", {}), report.get("rows", [])
    suites = list(
        dict.fromkeys([*report.get("suites", []), *(r["suite"] for r in rows)])
    )
    models = report.get("models") or {r["model"] for r in rows}
    marker = (
        f'<span class="badge warn">{_t("合成回放 · 非实机测量", "Synthetic replay · simulated data")}</span>'
        if report.get("synthetic")
        else ""
    )
    links = "".join(
        f'<a href="#s{i}">{_label(s, _SUITES)}</a>' for i, s in enumerate(suites)
    )
    sections = "".join(
        _section(s, [r for r in rows if r["suite"] == s], i)
        for i, s in enumerate(suites)
    )
    radar = _radar(rows, suites)
    if radar:
        links += f'<a href="#radar">{_t("多模型雷达图", "Model radar")}</a>'
        sections = radar + sections
    if report.get("curves"):
        links += f'<a href="#curves">{_t("参数曲线", "Parameter sweeps")}</a>'
        sections += _curves(report["curves"])
    if not sections:
        sections = _t(
            "<section>尚无可显示的结果。</section>",
            "<section>No results available.</section>",
        )
    settings_grid = [
        (_t("模型 / 配置", "Configurations"), len(models)),
        (_t("上下文", "Context"), settings.get("contexts") or settings.get("context")),
        (_t("目标输入", "Target input"), settings.get("input_sizes") or settings.get("input_tokens")),
        (_t("输出上限", "Output limit"), settings.get("output_sizes") or settings.get("output_tokens")),
        (_t("重复次数", "Repetitions"), settings.get("repeat")),
        (_t("预热次数", "Warmups"), settings.get("warmup")),
    ]
    if "stress" in suites:
        settings_grid.append(
            (
                _t("压力测试并发", "Concurrency"),
                settings.get("concurrencies") or settings.get("concurrency"),
            )
        )
    grid = "".join(
        f"<div><small>{name}</small><b>{_text(value) if isinstance(value, str) else _num(value, 0)}</b></div>"
        for name, value in settings_grid
    )
    reason = (
        f'<p class="warn">{_text(report["reason"])}</p>' if report.get("reason") else ""
    )
    notes = [
        _t(
            "差值为当前均值减去首个匹配基准的均值。仅比较任务、上下文、并发和有效轮数匹配的结果。实际分词与输出量仍可能不同。",
            "Differences subtract the first matching baseline mean. Tasks, context, concurrency and valid round counts must match. Tokenization and output lengths may still differ.",
        ),
        _t(
            "均值下方显示按重复轮次自助抽样的 95% 区间，n 为有效轮数。单轮不估计区间。小样本仅供复核，缺失值以破折号表示。",
            "Means include 95% bootstrap intervals across n rounds when n ≥ 2. Treat small samples cautiously. Dashes mark missing values.",
        ),
        _t(
            "通过数汇总各轮已判题目。平均通过率对每轮等权，未验证与运行错误单列。运行完成不代表答案正确。",
            "Pass counts pool graded tasks. The mean pass rate weights rounds equally. Unverified tasks and errors are separate. Completed runs can include wrong answers.",
        ),
    ]
    notes.append(_t("尾延迟至少需要 100 次和 1,000 次观测。", "P99 and P99.9 require 100 and 1,000 observations."))
    if pair := report.get("power_pair"):
        notes.append(_t("电源对照匹配行数", "Matched power comparisons") + " " + _text(pair["matched"]) +
                     " · " + _text(pair["run"]))
    if settings.get("format") == "swe-bench-verified":
        notes.append(_t("参考补丁匹配不代表通过官方测试。", "Matching the reference patch does not establish a harness pass."))
    if settings.get("pass_k"):
        notes.append(f'Pass@k · k={_text(settings.get("pass_k"))}')
    if report.get("quant_sweep"):
        notes.append(
            _t(
                "量化版本按名称发现。只有同源、同模板、同运行时等条件均核实后，才适合将差异归因于位宽。",
                "Quantized variants were detected by name. Verify model origin, template and runtime before attributing differences to bit width.",
            )
        )
    if settings.get("cross_runtime"):
        notes.append(
            _t(
                "跨运行时比较需要另行核实权重、量化与提示模板。",
                "Verify weights, quantization and prompt templates when comparing runtimes.",
            )
        )
    device = report.get("device") or {}
    title = _t("评测实验室", "Benchmark Lab")
    count = _t(
        f"{len(suites)} 项评测",
        "1 suite" if len(suites) == 1 else f"{len(suites)} suites",
    )
    if _LANGUAGE.get() in ("ja", "ko"):
        count = str(len(suites)) + _t("", " suites")
    return f"""<!doctype html>
<html lang="{_t("zh-CN", "en")}"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LocalBench · {title} · {_text(report["run"])}</title>
<style>{_STYLE}</style></head><body><main>
<header><div class="brand"><b><i>▂▅▇</i>LocalBench</b>{marker}</div>
<h1>{title} · {count}</h1>
<div class="meta">{_badge(report.get("status"))}<span>{_text(report.get("backend"))}</span>
<span>{_t("客户端设备", "Client")} · {_text(device.get("chip"))}</span><span>{_stamp(report.get("created"))}</span></div>
<div class="grid">{grid}</div></header>
<nav>{links}</nav>{reason}
<aside><b>{_t("如何读这份报告", "Reading the report")}</b>
{"".join(f"<p>{note}</p>" for note in notes)}</aside>
{sections}
<footer>LocalBench v{_text(report.get("version"))} · {_t("种子", "Seed")} {_text(settings.get("seed"))} · {_t("运行", "Run")} {_text(report["run"])}</footer>
</main></body></html>"""
