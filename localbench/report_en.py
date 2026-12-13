"""English classic report. Keep diagnostic evidence and any opted-in raw text unchanged."""
from collections import defaultdict

from .report import _STYLE, _ctx, _details, _gib, _json, _number, _ratio, _table, _text


def _status(value):
    kind = "good" if value in {"pass", "complete", "done"} else "bad" if value in {"fail", "failed"} else "neutral"
    return f'<span class="pill {kind}">{_text(value)}</span>'


def _score(data):
    if not data["planned"]:
        return "—"
    return (f'{data["passed"]} / {data["planned"]}<small>{data["judged"]} judged · '
            f'{data["missing"]} missing · {data["timeouts"]} timed out</small>')


def render(view):
    plan, configs = view["plan"], view["configs"]
    sides = [k for k in "AB" if k in configs]
    device = view["device"] or {}
    sections = []
    headings = ["Measure", *[f'<b>{k}</b> {_text(configs[k]["name"])}' for k in sides]]
    rows = []
    for title, value in (
        ("First visible text after launch", lambda c: _number(c["first"]["ttft_s"], " s")),
        ("Short prompts · first text", lambda c: _number(c["short"]["ttft_s"], " s")),
        ("Short prompts · end to end", lambda c: _number(c["short"]["total_s"], " s")),
        ("Chinese · first answers", lambda c: _score(c["zh"])),
        ("Python · first answers", lambda c: _score(c["python"])),
        ("Peak system memory increase", lambda c: _gib(c["memory"]["peak_delta"])),
        ("Consecutive retrieval tiers from 8K", lambda c: _ctx(c["continuous_context"])),
        ("Goal assessment", lambda c: _status(c["goals"]["status"])),
    ):
        rows.append([title, *[value(configs[k]) for k in sides]])
    summary = _table(headings, rows)
    summary += ("<p>First text excludes blank or thinking-only output. Short prompt timings use medians. "
                "A dash means evidence was unavailable. The host memory delta includes background activity.</p>")
    comparison = view["comparison"]
    if comparison:
        paired = []
        for key, title in (("ttft_s", "First text"), ("total_s", "Total time")):
            pair = comparison["short"][key]
            paired.append([title, pair["count"], _number(pair["a_s"]), _number(pair["b_s"]),
                           _number(pair["median_s"]), _text(pair["faster"] or "Inconclusive")])
        section = _table(["Seconds", "Pairs", "A", "B", "Median B − A", "Faster"], paired)
        section += "<p>Supported comparison · " + _text(comparison["attribution"]["effective"]) + "</p>"
        if comparison["attribution"]["reasons"]:
            section += "<p>Strict attribution is unavailable. These timings describe the tested configurations.</p>"
        section += _details("Matched cases and attribution evidence", _json(comparison))
        sections.append(("paired", "Paired timings", section))
    summary += _details("Original recommendations and goal evidence", _json(dict(
        recommendations=view["recommendations"], targets=plan.get("thresholds"),
        goals={k: configs[k]["goals"] for k in sides})))
    sections.insert(0, ("overview", "Overview", summary))
    if plan.get("contexts"):
        tier_rows = []
        for ctx in plan["contexts"]:
            cells = [_ctx(ctx)]
            for side in sides:
                tier = configs[side]["retrieval"][str(ctx)]
                cells.append(_status(tier["status"]) + f'<small>Length verified {tier["verified"]} / 9'
                             f' · Retrieved {_ratio(tier)}</small>' + _details("Evidence", _json(tier)))
            tier_rows.append(cells)
        long = _table(["Window", *sides], tier_rows)
        if plan.get("soak_at"):
            soak = []
            for side in sides:
                s = configs[side]["soak"]
                soak.append([side, _status(s["status"]), _number(s["elapsed_s"]), s["completed"],
                             _ratio(s), s["tail_count"], _details("Evidence", _json(s))])
            long += _table(["Sustained", "Status", "Seconds", "In window", "Correct", "Late", "Detail"], soak)
        sections.append(("long", "Retrieval and stability", long))
    rates = []
    resources = []
    for k in sides:
        for cache, stats in configs[k]["short"]["speeds"].items():
            rates.append([f"{k} · {_text(cache)}", stats["count"], *[_number(stats[key]) for key in
                         ("input_tps", "prompt_tps", "generation_tps", "client_tps")]])
        m = configs[k]["memory"]
        resources.append([k, m["count"], _gib(m["peak_delta"]), _gib(m["swap_baseline"]),
                          _gib(m["swap_growth"]), _gib(m["swap_end"]), m["gaps"]])
    diagnostics = _table(["Cache · token/s", "N", "Uncached input", "MLX prompt", "Native decode", "Client"], rates)
    diagnostics += _table(["System", "Samples", "Peak increase", "Initial swap", "Swap increase",
                           "Final swap", "Gaps"], resources)
    diagnostics += _details("Plan and preflight", _json(plan)) + _details("Run diagnostics", _json(configs))
    sections.append(("system", "Speed and resources", diagnostics))
    groups = defaultdict(list)
    for row in view["attempts"]:
        groups[row["phase"]].append([_text(row["config"]), _text(row["case"]), _ctx(row["context"]),
                                     row["round"], _details(_status(row["status"]), _json(row))])
    cases = "".join(_details(_text(phase) + f" · {len(items)} attempts",
                            _table(["Model", "Case", "Window", "Round", "Evidence"], items))
                    for phase, items in groups.items())
    cases += _details("Events", _json(view["events"])) + _details("Samples", _json(view["samples"]))
    sections.append(("cases", "Case evidence", cases))
    links = "".join(f'<a href="#{key}">{title}</a>' for key, title, value in sections)
    articles = "".join(f'<article id="{key}"><h2>{title}</h2>{value}</article>' for key, title, value in sections)
    notice = '<span class="notice">Synthetic demo · no hardware score</span>' if view["synthetic"] else ""
    privacy = "Includes retained answers" if any("raw" in r for r in view["attempts"]) else "Raw answers hidden"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LocalBench · {_text(view["run"])}</title><style>{_STYLE}</style></head>
<body><header><div class="brand"><strong><span class="mark">▂▅▇</span> LocalBench</strong>{notice}</div>
<h1>Classic benchmark · {_text(plan["preset"])}</h1>
<div class="meta">{_status(view["status"])} <span>{_text(device.get("chip"))}</span>
<span>{_text(device.get("os"))}</span><span>Seed {_text(plan.get("seed"))}</span>
<span>{privacy}</span></div><nav>{links}</nav></header><main>{articles}</main>
<footer>LocalBench · Offline report · {_text(view["run"])} · v{_text(plan.get("version"))}</footer>
</body></html>"""
