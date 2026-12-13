"""Offline reports. All calculations read the committed snapshot, never the host clock."""

import json
from collections import defaultdict
from html import escape
from pathlib import PurePath

from . import capacity, metrics


_PRIVATE = {
    "raw", "raw_text", "prompt", "answer", "candidate", "source_code", "code",
    "output_text", "response", "text", "thinking", "api_key", "environment", "env",
    "path", "token", "resources", "socket", "ownership_token", "stat",
}


def _public(value):
    """Strip retained text, paths and process capabilities before computing any view."""
    if isinstance(value, dict):
        return {k: _public(v) for k, v in value.items() if k not in _PRIVATE}
    if isinstance(value, list):
        return [_public(v) for v in value]
    if isinstance(value, str) and value.startswith("/"):
        return PurePath(value).name
    return value


def _summary(plan, side, rows, samples, events):
    config = plan["configs"][side]
    phases = defaultdict(list)
    for row in rows:
        phases[row["phase"]].append(row)
    first = next(iter(phases["first"]), {})
    resident = (first.get("startup") or {}).get("resident_before")
    tiers = {
        str(ctx): metrics.retrieval(phases["retrieval"], ctx, config.get("max_context"))
        for ctx in plan.get("contexts", [])
    }
    report = {
        "name": config["name"],
        "first": {**metrics.measure(first), "cold": None if resident is None else not resident},
        "short": metrics.short(metrics.short_round(rows)),
        "zh": metrics.quality(phases["zh"], 0 if plan["preset"] == "quick" else 20),
        "python": metrics.quality(phases["python"], 10 if plan.get("python") else 0),
        "retrieval": tiers, "continuous_context": metrics.contiguous(tiers),
        "soak": metrics.soak(rows, events, samples, plan.get("soak_at"), plan.get("soak_seconds", 1800)),
        "memory": capacity.summarize(samples),
    }
    report["goals"] = metrics.goals(report, plan.get("thresholds", {}), events)
    return report


def build(data: dict, include_raw=False) -> dict:
    """JSON-ready full report, including the numeric evidence to reproduce each metric."""
    metadata = ("run", "status", "created", "reason", "parent", "device", "schedule", "plan")
    report = {key: _public(data.get(key)) for key in metadata}
    plan = report["plan"]
    synthetic = plan["synthetic"]
    rows = _public(data["attempts"])
    for row, original in zip(rows, data["attempts"]):
        if include_raw and plan.get("retain_raw") and "raw" in original:
            row["raw"] = original["raw"]
        row["metrics"] = metrics.measure(row)
        phase = "retrieval" if row["phase"] == "soak" else row["phase"]
        estimate = plan.get("estimates", {}).get(f'{row["config"]}/{phase}/{row["context"]}', {})
        duration = row["metrics"]["total_s"]
        if duration is not None and estimate.get("high") is not None:
            row["metrics"]["estimate_upper_error_s"] = duration - estimate["high"]
    samples = _public(data.get("samples", []))
    events = _public(data.get("events", []))
    groups = {side: [r for r in rows if r["config"] == side] for side in plan["configs"]}
    configs = {
        side: _summary(plan, side, group,
                       [s for s in samples if s.get("config") == side],
                       [e for e in events if e.get("config") in (side, None)])
        for side, group in groups.items()
    }
    comparison = metrics.comparison(plan, groups)
    return {
        **report, "v": 2, "synthetic": synthetic, "configs": configs,
        "comparison": comparison, "recommendations": metrics.recommendations(plan, configs, comparison),
        "attempts": rows, "events": events, "samples": samples,
    }


_LABEL = {
    "pass": "通过", "fail": "未通过", "unverified": "未验证", "na": "不适用",
    "untested": "未测", "complete": "已完成", "completed": "已完成", "incomplete": "未完成",
    "interrupted": "中断", "pending": "待判", "skipped": "跳过", "done": "正常结束",
    "quick": "快速检查", "standard": "日常对比", "studio": "大模型验证",
    "quantization": "量化对照", "runtime": "运行时对照", "experience": "使用体验",
    "ok": "可尝试", "near": "接近上限", "high": "高风险", "blocked": "阻止",
    "first": "首跑", "warmup": "预热", "short": "短测", "zh": "中文", "python": "Python",
    "retrieval": "长文检索", "document": "同文档测速", "soak": "持续测试", "zero": "零命中", "hit": "有命中",
    "unknown": "未知", "verified": "已验证", "fixed": "固定采样", "recommended": "推荐采样",
    "unset": "未设目标", "failed": "失败", "paused": "暂停", "stopped": "停止",
}


def _text(value):
    return escape(str(value), quote=True) if value is not None else "—"


def _label(key):
    return _text(_LABEL.get(key, key))


def _badge(key):
    color = ("good" if key in ("pass", "ok", "complete", "completed", "verified", "done")
             else "bad" if key in ("fail", "blocked", "high", "failed", "interrupted")
             else "neutral")
    return f'<span class="pill {color}">{_label(key)}</span>'


def _number(n, suffix=""):
    return f"{n:,.3f}".rstrip("0").rstrip(".") + suffix if n is not None else "—"


def _gib(n):
    return _number(n / (1 << 30), " GiB") if n is not None else "—"


def _ctx(n):
    return f"{n // 1024}K" if n else "—"


def _json(value):
    return "<pre>" + _text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)) + "</pre>"


def _details(label, value):
    return f"<details><summary>{label}</summary>{value}</details>"


def _table(headers, rows):
    head = "".join(f'<th scope="col">{v}</th>' for v in headers)
    body = "".join(
        f'<tr><th scope="row">{label}</th>' + "".join(f"<td>{v}</td>" for v in values) + "</tr>"
        for label, *values in rows)
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def _scores(s):
    if s["status"] == "untested":
        return "未测"
    extra = ""
    if s["missing"]:
        extra += f'<small>已判 {s["judged"]} · 缺 {s["missing"]}</small>'
    if s["timeouts"]:
        extra += f'<small>超时 {s["timeouts"]}</small>'
    if s["segmented"]:
        extra += "<small>跨会话</small>"
    if s.get("rounds"):
        extra += _details("各轮结果", _json(s["rounds"]))
    return f'{s["passed"]} / {s["planned"]}' + extra


def _ratio(s):
    return f'{s["passed"]} / {s["judged"]}' if s["judged"] else "—"


def _overview(view, sides):
    plan = view["plan"]
    summaries = [view["configs"][k] for k in sides]
    rows = []
    for title, fn in (
        ("启动至首段正文", lambda c: _number(c["first"]["ttft_s"], " 秒")
         + "<small>" + {None: "驻留未知", True: "冷启动", False: "已驻留"}[c["first"]["cold"]] + "</small>"),
        ("短题首段正文", lambda c: _number(c["short"]["ttft_s"], " 秒")),
        ("短题整题耗时", lambda c: _number(c["short"]["total_s"], " 秒")),
        ("中文 · 首次作答", lambda c: _scores(c["zh"])),
        ("Python · 首次作答", lambda c: _scores(c["python"])),
        ("整机内存峰值增量", lambda c: _gib(c["memory"]["peak_delta"])),
        ("目标判定", lambda c: _badge(c["goals"]["status"])),
    ):
        rows.append([title, *[fn(c) for c in summaries]])
    if plan.get("contexts"):
        rows.insert(-1, ["从 8K 起连续通过", *[_ctx(c["continuous_context"]) for c in summaries]])
    if plan.get("soak_at"):
        for title, fn in (
            ("运行稳定性", lambda s: _badge(s["status"])),
            ("持续正确率", _ratio),
            ("窗口内完成量", lambda s: _number(s["completed"], " 次") if s["status"] != "untested" else "—"),
        ):
            rows.insert(-1, [title, *[fn(c["soak"]) for c in summaries]])
    headings = ["观察项"] + [f'<b>{k}</b> {_text(c["name"])}' for k, c in zip(sides, summaries)]
    targets = {"ttft": "首段正文 ≤ {} 秒", "zh": "中文 ≥ {} 题", "python": "Python ≥ {} 题"}
    limits = [targets[k].format(_text(v)) for k, v in plan.get("thresholds", {}).items() if k in targets]
    return _table(headings, rows) + ("<p>本次目标 · " + " ｜ ".join(limits) + "</p>" if limits else "")


def _paired(view):
    compare = view["comparison"]
    if not compare:
        return ""
    mode = compare["attribution"]
    content = f'<p>对照结论适用于{_label(mode["effective"])}'
    if "grade" in mode:
        content += f' · 证据等级 {_text(mode["grade"])}'
    content += "</p>"
    if mode["reasons"]:
        content += "<p>" + " ｜ ".join(map(_text, mode["reasons"])) + "</p>"
    rows = []
    for key, title in (("total_s", "整题耗时"), ("ttft_s", "首段正文")):
        pair = compare["short"][key]
        delta = _number(pair["median_s"])
        span = f'{_number(pair["min_s"])} 至 {_number(pair["max_s"])}'
        rows.append([title, _number(pair["count"]), _number(pair["a_s"]), _number(pair["b_s"]),
                     delta, span, _number(pair["b_slower"])])
    content += _table(["短测 / 秒", "配对", "A", "B", "B − A", "差值范围", "B 更慢"], rows)
    content += "<p>每题先取重复中位数，再按题号计算 B 减 A 的中位数。少于三对或差距落在重复波动内时不排序。</p>"
    content += _details("查看各题计时差值与波动", _json(compare["short"]))
    for phase in ("zh", "python"):
        pair = compare[phase]
        if not view["configs"]["A"][phase]["planned"]:
            continue
        rows = []
        for key, label in (("both", "都通过"), ("a_only", "仅 A"), ("b_only", "仅 B"),
                           ("neither", "都未通过"), ("unpaired", "不可配对")):
            rows.append([label, _number(len(pair[key])), " · ".join(map(_text, pair[key])) or "—"])
        content += f"<h3>{_label(phase)} · 同题判定</h3>"
        content += _table(["结果", "题数", "题号"], rows)
    return content


def _tiers(view, sides):
    plan, configs = view["plan"], view["configs"]
    rows = []
    for n in plan.get("contexts", []):
        row = [_ctx(n)]
        for k in sides:
            s = configs[k]["retrieval"][str(n)]
            value = _badge(s["status"])
            if s["status"] != "na":
                value += f'<small>长度已验证 {s["verified"]} / 9 · 检索 {_ratio(s)}</small>'
            if s["reasons"]:
                value += "<small>" + " · ".join(map(_text, s["reasons"])) + "</small>"
            row.append(value)
        rows.append(row)
    out = _table(["检索档位", *sides], rows)
    out += "<p>每档在 10%、50%、90% 处各放置三次目标。只统计长度已验证的请求，9 题全部找回才通过。检索结果无法衡量全文推理能力。</p>"
    if view["comparison"].get("document"):
        rows = []
        for context, pair in view["comparison"]["document"].items():
            for key, label in (("total_s", "整题"), ("ttft_s", "首段正文")):
                stats = pair[key]
                rows.append([_ctx(int(context)) + " · " + label, _number(stats["count"]),
                             _number(stats["a_s"]), _number(stats["b_s"]),
                             _number(stats["median_s"]), _text(stats["faster"] or "并列或证据不足")])
        out += "<h3>同文档测速</h3>"
        out += _table(["档位 / 秒", "配对", "A", "B", "B − A", "本轮更快"], rows)
        out += "<p>仅配对摘要相同、双方完整读入并正常结束的文档。每档三题，按题计算耗时差的中位数。答案另行判定。</p>"
    if plan.get("soak_at"):
        out += f'<h3>{_ctx(plan["soak_at"])} 持续测试 · {_number(plan["soak_seconds"] / 60)} 分钟</h3>'
        rows = []
        for title, fn in (
            ("稳定性", lambda s: _badge(s["status"]) + "<small>" + " · ".join(map(_text, s["reasons"])) + "</small>"),
            ("实际时长", lambda s: _number(s["elapsed_s"], " 秒")),
            ("尾部等待", lambda s: _number(s["tail_s"], " 秒")),
            ("窗口外完成", lambda s: _number(s["tail_count"], " 次")),
            ("未通过 / 未完成", lambda s: f'{s["failed"]} / {s["incomplete"]}'),
            ("速度、交换与判定依据", lambda s: _details("展开持续证据", _json(s))),
        ):
            rows.append([title, *[fn(configs[k]["soak"]) for k in sides]])
        out += _table(["持续证据", *sides], rows)
        out += "<p>持续正确率采用已判题量，模型速度不同会改变题数。同档同缓存至少十次有效输入，末五次相对首五次降速不得超过 20%。答错独立计分。</p>"
    return out


def _diagnostics(view, sides):
    plan, configs = view["plan"], view["configs"]
    rows = []
    for k in sides:
        for state, s in configs[k]["short"]["speeds"].items():
            rows.append([k + " · " + _label(state), _number(s["count"]),
                         *[_number(s[key]) for key in ("input_tps", "prompt_tps", "generation_tps", "client_tps")]])
    out = _table(["短测 / token·s⁻¹", "次数", "未命中输入", "MLX 提示", "原生生成", "客户端解码"], rows)
    out += "<p>未命中输入按输入减命中计数计算。MLX 提示速度可能计入首个 token。原生生成可能包含思考。仅逐 token 对齐时计算客户端解码速度。</p>"
    rows = []
    for k in sides:
        m = configs[k]["memory"]
        rows.append([k, _number(m["count"]), _gib(m["peak_delta"]), _gib(m["swap_baseline"]),
                     _gib(m["swap_growth"]), _gib(m["swap_end"]), _number(m["gaps"])])
    out += _table(["整机", "采样数", "峰值增量", "交换基线", "交换增量", "交换末值", "空窗"], rows)
    out += "<p>整机增量相对于加载前基线，包含后台噪声，采样可能漏峰。MLX 峰值与 Ollama 驻留快照独立保留。</p>"
    if view["synthetic"]:
        out += "<p>合成回放每 20 秒记录一次模拟状态，空窗按模拟采样周期计算。此处无法验证实机采样性能或安全余量。</p>"
    for k in sides:
        cfg, summary = plan["configs"][k], configs[k]
        risks = plan.get("preflight", {}).get(k, {})
        rows = [[_ctx(int(ctx)), _badge(r["level"]), _gib(r.get("peak")), _gib(r.get("margin")),
                 " · ".join(map(_text, r["reasons"])) or "—"] for ctx, r in risks.items()]
        out += _details(f'{k} · {_text(cfg.get("backend"))} / {_text(cfg.get("engine") or "引擎未知")} · 预检与配置',
                        _table(["档位", "风险", "预计峰值", "余量", "依据"], rows) + _json(cfg))
        out += _details(k + " · 分阶段内存、压力事件与采样缺口", _json(summary["memory"]))
    out += _details("运行顺序、生成设置与每档截止时间", _json(
        {key: plan.get(key) for key in ("order", "options", "deadlines", "policy", "thresholds", "estimates")}))
    return out


def _evidence(view, sides):
    groups = defaultdict(lambda: defaultdict(dict))
    for row in view["attempts"]:
        key = (row["context"], row["case"], row["round"])
        groups[row["phase"]][key][row["config"]] = row
    out = ""
    for phase, pairs in groups.items():
        rows = []
        for (ctx, case, number), evidence in pairs.items():
            label = f'{_text(case)}<small>{_ctx(ctx)} · 第 {_text(number)} 轮</small>'
            row = [label]
            for k in sides:
                item = evidence.get(k)
                if not item:
                    row.append("—")
                    continue
                details = _badge(item["status"])
                if item.get("length"):
                    details += " " + _label(item["length"])
                if item.get("reason") and item["reason"] != "ok":
                    details += " " + _text(item["reason"])
                row.append(_details(details, _json(item)))
            rows.append(row)
        out += _details(f"{_label(phase)} · {len(rows)} 组", _table(["题号与轮次", *sides], rows))
    events = [e for e in view["events"] if e["event"] in metrics.RESOURCE
              or e["event"] in {"paused", "stopped", "interrupted", "configuration_changed", "recovery"}]
    if events:
        out += _details("中断与保护事件", _json(events))
    return out


_STYLE = """
:root{color-scheme:light;--ink:#163531;--muted:#536b68;--line:#d9e4e0;--a:#00725e;--b:#4855ab}
*{box-sizing:border-box}
body{margin:0;background:#f2f6f4;color:var(--ink);font:15px/1.65 -apple-system,BlinkMacSystemFont,"PingFang SC","Noto Sans CJK SC",sans-serif;font-variant-numeric:tabular-nums}
main,header,footer{max-width:1000px;margin:auto;padding:0 24px}
header{padding-top:34px}footer{padding-bottom:36px}article{margin:22px 0;background:white;border:1px solid var(--line);border-radius:16px;padding:24px 28px}
nav,.brand,.meta{display:flex;flex-wrap:wrap;gap:10px 22px;align-items:center}
nav{border-top:1px solid var(--line);padding-top:12px}a{color:var(--a);text-decoration-thickness:1px;text-underline-offset:4px}
.brand{justify-content:space-between}.brand strong{font-size:19px;letter-spacing:-.4px}.mark{color:var(--a);letter-spacing:1px}
h1{font-size:clamp(25px,4vw,40px);line-height:1.28;margin:22px 0 8px;letter-spacing:-.04em}
h2{font-size:21px;margin:0 0 18px}h3{font-size:17px;margin:22px 0 12px}
p,.meta,small,footer{color:var(--muted);font-size:13px}p{margin:10px 0 18px}.meta{margin-bottom:18px}
small{display:block;font-weight:400}.notice{background:#fff0c8;color:#744a07;font-weight:600;border-radius:6px;padding:5px 10px}
.scroll{overflow-x:auto;margin:8px 0}table{border-collapse:collapse;text-align:left;width:100%;font-size:14px}
th,td{padding:10px 12px;vertical-align:top;border-bottom:1px solid var(--line);overflow-wrap:anywhere}
tbody th{font-weight:500;color:var(--muted)}thead{background:#f0f5f3}thead th{white-space:nowrap}
#overview table{table-layout:fixed}#overview thead th{white-space:normal}#overview td{font-size:17px;font-weight:600}
#overview td:nth-child(2),#overview th:nth-child(2){color:var(--a)}#overview td:nth-child(3),#overview th:nth-child(3){color:var(--b)}
ul{list-style:none;margin:10px 0 0;padding:0}li{padding:5px 0}li:before{content:"•";color:var(--a);padding-right:10px}
.pill{display:inline-block;border-radius:5px;padding:1px 8px;font-size:13px;font-weight:600}
.good{background:#d9f4e9;color:#07614b}.bad{background:#fce8e0;color:#95351c}.neutral{background:#eef1f2;color:#475660}
summary{cursor:pointer;color:var(--a);padding:8px 0;font-size:14px;font-weight:500}
details{border-top:1px solid var(--line)}td details{border:0}td summary{padding:0}
pre{max-width:100%;max-height:32rem;overflow:auto;overflow-wrap:anywhere;white-space:pre-wrap;background:#f3f6f5;font:12px/1.6 ui-monospace,monospace;padding:14px}
@media(max-width:650px){body{font-size:14px}main,header,footer{padding-left:12px;padding-right:12px}article{padding:16px 12px}th,td{padding:7px 5px;min-width:72px}#overview td{font-size:15px}.meta,nav{gap:6px 14px}}
@media print{body{background:white}article{padding:10px;border:0}nav{display:none}tr,li{break-inside:avoid}h2{break-after:avoid}}
"""


def html(report: dict, language="zh") -> str:
    """Self-contained static HTML. Only literal identifiers are used as attributes."""
    if language in ("en", "ja", "ko"):
        from .report_en import render
        return render(report, language)
    plan = report["plan"]
    sides = [k for k in ("A", "B") if k in report["configs"]]
    device = report.get("device") or {}
    notice = '<span class="notice">合成数据 · 非实机测量</span>' if report["synthetic"] else ""
    raw = any(r.get("raw") for r in report["attempts"])
    sections = [
        ("overview", "结果概览", _overview(report, sides)
         + "<p>短测显示逐题中位数。首段正文跳过思考与空白。首跑包含启动等待，驻留未知时不标记冷启动。破折号表示缺少测量证据。</p>"
         + "<h3>选择建议</h3><ul>" + "".join("<li>" + _text(s) + "</li>" for s in report["recommendations"]) + "</ul>"),
        ("pairs", "同题对照", _paired(report)),
        ("long", "长文与稳定性", _tiers(report, sides) if plan.get("contexts") else ""),
        ("system", "速度与资源", _diagnostics(report, sides)),
        ("cases", "逐题证据", _evidence(report, sides)),
    ]
    links = "".join(f'<a href="#{key}">{title}</a>' for key, title, value in sections if value)
    articles = "".join(f'<article id="{key}"><h2>{title}</h2>{value}</article>'
                       for key, title, value in sections if value)
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LocalBench · {_text(report["run"])}</title><style>{_STYLE}</style></head>
<body><header>
<div class="brand"><strong><span class="mark">▂▅▇</span> LocalBench</strong>{notice}</div>
<h1>{_label(plan["preset"])} · {"双模型评测" if len(sides) > 1 else "单模型评测"}</h1>
<div class="meta">{_badge(report["status"])} <span>{_text(report.get("reason") or "")}</span>
<span>{_text(device.get("chip"))}</span><span>{_text(device.get("os"))}</span>
<span>{_label(plan.get("sampling", "fixed"))} · 种子 {_text(plan.get("seed"))}</span>
<span>{"含已留存的原文" if raw else "已隐藏原文"}</span></div>
<nav>{links}</nav></header><main>{articles}</main>
<footer>LocalBench · 离线报告 · 运行 {_text(report["run"])} · 版本 {_text(plan.get("version"))}</footer>
</body></html>"""
