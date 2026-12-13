"""Deterministic, self-contained HTML for the Lab. Render committed summaries only."""

import math
from datetime import datetime
from html import escape

_SUITES = {
    "performance": "推理性能",
    "math": "数学",
    "logic": "逻辑推理",
    "code": "编程",
    "long": "长文检索",
    "vision": "视觉理解",
    "tools": "工具调用",
    "agent": "多步任务",
    "custom": "自定义题集",
    "stress": "并发压力",
}
_STATES = {
    "complete": "已完成",
    "partial": "部分完成",
    "failed": "运行失败",
    "stopped": "已停止",
    "running": "运行中",
    "pass": "通过",
    "fail": "未通过",
    "error": "运行错误",
    "unverified": "未验证",
    "ok": "正常完成",
}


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
    pct = key in ("accuracy", "error_rate")
    digits = 1 if pct else 3 if key.endswith("_s") and key != "requests_s" else 2
    mean = _num(data.get("mean"), digits, percent=pct)
    if mean == "—":
        return mean
    lo = _num(data.get("low"), digits, percent=pct)
    hi = _num(data.get("high"), digits, percent=pct)
    interval = f"{lo} – {hi}" if "—" not in (lo, hi) else "区间未测"
    source = ""
    if key == "generation_tps":
        methods = {
            call.get("generation_source")
            for sample in row.get("samples", [])
            for call in sample.get("calls", [])
            if "generation_tps" in call
        }
        if "estimated" in methods:
            source = '<small class="warn">含客户端估算</small>'
        elif None in methods:
            source = '<small class="warn">来源未核实</small>'
    return f"<strong>{mean}</strong><small>{interval} · n={_text(data.get('n'))}</small>{source}"


def _badge(status):
    color = "good" if status in ("complete", "pass", "ok") else "warn"
    return f'<span class="badge {color}">{_text(_STATES.get(status, status))}</span>'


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


def _delta(row, base, key):
    """Require the stored workload evidence, including both sides of the comparison."""
    if not base or row.get("status") != "complete":
        return "—"
    if row is base:
        return '<span class="base">基准</span>'
    comparison = row.get("comparison") or {}
    if (
        comparison.get("baseline") != base["model"]
        or comparison.get("identical_workload") is not True
        or not row.get("workload")
        or row["workload"] != base.get("workload")
    ):
        return '<span class="warn">任务不一致或未核实</span>'
    if key == "accuracy" and (row.get("unverified") or base.get("unverified")):
        return '<span class="warn">判定不全</span>'
    stats = comparison.get("metrics", {}).get(key, {})
    difference = stats.get("difference")
    if difference is None:
        return "—"
    if key == "accuracy":
        return _num(100 * difference, 1, signed=True) + " 个百分点"
    amount = _num(difference, 2, signed=True)
    relative = _num(stats.get("percent"), 1, signed=True)
    return (
        amount + " token/s" + (f"<small>{relative}%</small>" if relative != "—" else "")
    )


def _model(row):
    name = _text(row["model"])
    bits = row.get("identity", {}).get("bits")
    hint = f" · {_text(bits)} bit" if bits else ""
    return f"{name}<small>{_badge(row['status'])}{hint}</small>"


def _timings(rows, base, stress):
    key = "throughput_tps" if stress else "generation_tps"
    header = ["模型", "总吞吐 · token/s" if stress else "生成 · token/s", "相对基准"]
    header += (
        ["请求 / 秒", "请求 P50 · 秒", "请求 P95 · 秒"]
        if stress
        else ["首段正文 · 秒", "整题 · 秒", "输入 / 输出 token"]
    )
    header.append("错误 / 样本")
    body = []
    for row in rows:
        cells = [_model(row), _stat(row, key), _delta(row, base, key)]
        if stress:
            latency = row.get("latency_s", {})
            cells.extend(
                [
                    _stat(row, "requests_s"),
                    _num(latency.get("p50"), 3),
                    _num(latency.get("p95"), 3)
                    + f"<small>n={_text(latency.get('n'))}</small>",
                ]
            )
        else:
            counts = [
                _num(row["metrics"].get(k, {}).get("mean"), 1)
                for k in ("prompt_tokens", "completion_tokens")
            ]
            cells.extend(
                [_stat(row, "ttft_s"), _stat(row, "total_s"), " / ".join(counts)]
            )
        cells.append(
            f"{_text(row['errors'])} / {_text(row['count'])}"
            if row["count"]
            else "无样本"
        )
        body.append(cells)
    note = (
        "总吞吐按每批成功请求的输出 token 总数除以该批墙钟耗时。P50 和 P95 使用有计时的成功请求。"
        if stress
        else "输入与输出为后端报告的平均实际 token 数。分词器、缓存命中或提前停止均可能影响速度。"
    )
    return _table(header, body) + f"<p>{note}</p>"


def _quality(rows, base):
    header = [
        "模型",
        "通过 / 已判",
        "平均通过率",
        "相对基准",
        "未通过",
        "未验证",
        "运行错误",
    ]
    body = []
    for row in rows:
        judged, passed = row["judged"], row["passed"]
        verdict = f"{_text(passed)} / {_text(judged)}" if judged else "未判定"
        meter = (
            f'<meter min="0" max="1" value="{passed / judged:.5f}"></meter>'
            if judged
            else ""
        )
        body.append(
            [
                _model(row),
                verdict + meter,
                _stat(row, "accuracy"),
                _delta(row, base, "accuracy"),
                _text(judged - passed),
                _text(row["unverified"]),
                _text(row["errors"]),
            ]
        )
    return _table(header, body)


def _evidence(rows):
    """Keep raw text and local paths out of the view, even if additional keys exist."""
    result = []
    for row in rows:
        identity = row.get("identity", {})
        memory = identity.get("memory") or {}
        meta = [
            ("引擎", identity.get("engine")),
            ("版本", identity.get("version")),
            ("缓存策略", identity.get("cache_policy")),
            ("分组大小", identity.get("group_size")),
            ("内存峰值增量 / 字节", memory.get("peak_delta")),
            ("交换增长 / 字节", memory.get("swap_growth")),
            ("权重摘要", identity.get("digest")),
            ("任务摘要", row.get("workload")),
            ("名称中的精度提示", row.get("precision_hint")),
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
            _table(["题号 / 并发序号", "轮次", "判定", "原因"], records)
            if records
            else ""
        )
        extra = [
            ("input_tps", "输入 · token/s"),
            ("prompt_tps", "MLX 提示 · token/s"),
            ("cache_hits", "命中 token"),
            ("reasoning_tokens", "思考 token"),
            ("error_rate", "错误率"),
        ]
        if row["suite"] == "stress":
            extra += [
                ("generation_tps", "单请求生成 · token/s"),
                ("ttft_s", "首段正文 · 秒"),
            ]
        observed = [
            [name, _stat(row, key)] for key, name in extra if key in row["metrics"]
        ]
        if observed:
            table = _table(["补充指标", "均值与区间"], observed) + table
        result.append(
            f"<details><summary>{_text(row['model'])} · 运行依据</summary>"
            f"{reason}<dl>{fields}</dl>{table}</details>"
        )
    return "".join(result)


def _section(suite, rows, index):
    base = next((r for r in rows if r["status"] == "complete"), None)
    if not rows:
        body = "<p>本轮未收到该套件的结果。</p>"
    elif suite in ("performance", "stress"):
        body = _timings(rows, base, suite == "stress")
    else:
        body = _quality(rows, base)
    return (
        f'<section id="s{index}"><h2>{_text(_SUITES.get(suite, suite))}</h2>'
        f"{body}{_evidence(rows)}</section>"
    )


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
@media(max-width:700px){main{padding:12px}section,header,aside{padding:16px 12px}.grid{gap:12px}.grid b{font-size:18px}
nav a{font-size:13px;padding:5px 9px}th,td{padding:10px 7px}tbody th{min-width:104px}th:first-child{position:sticky;left:0;background:#f3f7f6}}
@media print{main{padding:0}nav{display:none}header,body{background:white;color:black}.meta,.grid small{color:black}
tr,details{break-inside:avoid}h2{break-after:avoid}.scroll{overflow:visible}td,th,td small,tbody th{min-width:0;padding:5px;white-space:normal}}
"""


def render(report: dict) -> str:
    settings, rows = report.get("settings", {}), report.get("rows", [])
    suites = list(
        dict.fromkeys([*report.get("suites", []), *(r["suite"] for r in rows)])
    )
    models = report.get("models") or {r["model"] for r in rows}
    marker = (
        '<span class="badge warn">合成回放 · 非实机测量</span>'
        if report.get("synthetic")
        else ""
    )
    links = "".join(
        f'<a href="#s{i}">{_text(_SUITES.get(s, s))}</a>' for i, s in enumerate(suites)
    )
    sections = "".join(
        _section(s, [r for r in rows if r["suite"] == s], i)
        for i, s in enumerate(suites)
    )
    settings_grid = [
        ("模型", len(models)),
        ("上下文", settings.get("context")),
        ("目标输入", settings.get("input_tokens")),
        ("输出上限", settings.get("output_tokens")),
        ("重复次数", settings.get("repeat")),
        ("预热次数", settings.get("warmup")),
    ]
    if "stress" in suites:
        settings_grid.append(("压力测试并发", settings.get("concurrency")))
    grid = "".join(
        f"<div><small>{name}</small><b>{_num(value, 0)}</b></div>"
        for name, value in settings_grid
    )
    reason = (
        f'<p class="warn">{_text(report["reason"])}</p>' if report.get("reason") else ""
    )
    hint = (
        "<p>量化版本按名称发现。只有同源、同模板、同运行时等条件均核实后，才适合将差异归因于位宽。</p>"
        if report.get("quant_sweep")
        else ""
    )
    device = report.get("device") or {}
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LocalBench · 评测实验室 · {_text(report["run"])}</title>
<style>{_STYLE}</style></head><body><main>
<header><div class="brand"><b><i>▂▅▇</i>LocalBench</b>{marker}</div>
<h1>评测实验室 · {len(suites)} 项评测</h1>
<div class="meta">{_badge(report.get("status"))}<span>{_text(report.get("backend"))}</span>
<span>客户端设备 · {_text(device.get("chip"))}</span><span>{_stamp(report.get("created"))}</span></div>
<div class="grid">{grid}</div></header>
<nav>{links}</nav>{reason}
<aside><b>如何读这份报告</b>
<p>每项以首个完成的模型为基准。任务摘要一致时，差值为当前模型均值减基准均值。摘要相同仍可能存在分词和实际输出量差异。</p>
<p>均值下方显示按重复轮次自助抽样的 95% 区间，n 为有效轮数。单轮不估计区间。小样本仅供复核，缺失值以破折号表示。</p>
<p>通过数汇总各轮已判题目。平均通过率对每轮等权，未验证与运行错误单列。运行完成不代表答案正确。</p>{hint}</aside>
{sections or "<section>尚无可显示的结果。</section>"}
<footer>LocalBench v{_text(report.get("version"))} · 种子 {_text(settings.get("seed"))} · 运行 {_text(report["run"])}</footer>
</main></body></html>"""
