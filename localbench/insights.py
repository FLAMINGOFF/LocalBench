"""Local hardware evidence, comparable run histories and model size estimates."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timezone
import hashlib
import os
from pathlib import Path
import re
from statistics import median

from . import capacity, community

# Release-reviewed bundles may be pinned here once real measurements exist.
# Neither an entry hash nor a GitHub login can confer this status.
_REVIEW_DIGESTS: frozenset[str] = frozenset()
_CHIP = re.compile(r"Apple M([1-9][0-9]?)(?: Pro| Max| Ultra)?")
_GIB = 1 << 30
_CANDIDATES = (
    (8, 8, "日常对话与摘要", "Daily chat and summaries"),
    (32, 4, "编程与代码复核", "Programming and code review"),
    (70, 4, "复杂推理", "Complex reasoning"),
    (14, 6, "中等规模的文档问答", "Document questions"),
    (3, 4, "轻量改写与分类", "Short rewrites and classification"),
    (1.5, 4, "低内存设备上的短文提取", "Short extraction tasks on low-memory Macs"),
    (120, 4, "大容量设备上的复杂任务试验", "Experiments on high-memory Macs"),
)
_CAVEAT = {
    "zh": ("仅使用本机实测、已固定摘要的复核包及社区自报，三种来源分别统计。"
           "速度不能证明回答质量。容量示例只算理想权重，未计缓存、工作区或转换副本，运行前仍须预检。"),
    "en": ("Local runs, pinned reviews and self-reports are separate. Speed cannot establish quality. "
           "Ideal weight estimates exclude caches, workspaces and temporary copies. Run preflight first."),
}


def _gib(value):
    return round(value / _GIB, 3) if value is not None else None


def _reviewed(home):
    """Read a bounded offline review bundle only after checking its trust anchor."""
    path = home / "reviewed-v1.json"
    if not path.exists():
        return []
    raw = community._read_bytes(path)
    digest = hashlib.sha256(raw).hexdigest()
    if digest not in _REVIEW_DIGESTS and digest != os.getenv("LOCALBENCH_REVIEWED_SHA256"):
        raise ValueError("复核包未固定可信摘要，已忽略")
    bundle = community._parse(raw)
    if not (isinstance(bundle, dict) and bundle.keys() == {"v", "records"}
            and community._integer(bundle["v"], 1, 1) and isinstance(bundle["records"], list)
            and 1 <= len(bundle["records"]) <= 4096):
        raise ValueError("复核包格式不符")
    result = {}
    for item in bundle["records"]:
        if not (isinstance(item, dict)
                and item.keys() == {"entry", "evidence_sha256", "issue", "reviewed_on"}
                and community._sha(item["evidence_sha256"])
                and community._integer(item["issue"], 1, 2**31)
                and isinstance(item["reviewed_on"], str)
                and date.fromisoformat(item["reviewed_on"]).isoformat() == item["reviewed_on"]
                and community._valid(item["entry"]) and community.comparable(item["entry"])):
            raise ValueError("复核包条目校验失败")
        entry = item["entry"]
        if entry["id"] in result or not _known_hardware(entry):
            raise ValueError("复核包条目重复或硬件未知")
        result[entry["id"]] = dict(item, bundle_sha256=digest)
    return list(result.values())


def _record(entry, source, *, run=None, created=None, issue=None):
    record = {key: entry[key] for key in (
        "chip", "memory_gib", "backend", "model", "cohort", "context", "input_tokens",
        "output_tokens", "generation_tps", "ttft_s", "total_s", "version")}
    record.update(
        id=entry["id"], count=entry.get("sample_count", 0), source=source,
        comparable=community.comparable(entry), run=run, created=created, issue=issue,
        quantization=entry.get("quantization", "unknown"), weights_gib=None,
        generation_source=entry.get("generation_source", "unknown"),
        actual_input_tokens=entry.get("actual_input_tokens"),
        actual_output_tokens=entry.get("actual_output_tokens"),
    )
    return record


def _local(report, index):
    """Retain separate local histories across configuration or runtime changes."""
    row = report["rows"][index]
    identity = row.get("identity") or {}
    variant = row.get("variant") or {}
    entry = community.measurement(report, index)
    created = datetime.fromisoformat(report["created"])
    if not created.tzinfo or not isinstance(report["run"], str) or not report["run"]:
        raise ValueError("缺少运行标识或时区")
    record = _record(entry, "local", run=report["run"],
                     created=created.astimezone(timezone.utc).isoformat())
    record["id"] = community._digest([report["run"], index, entry["id"]])
    weights = identity.get("weights")
    if community._integer(weights, 1, 2**46):
        record["weights_gib"] = _gib(weights)
    # No device- or path-specific data enters the public cohort. Local comparisons
    # additionally distinguish revisions, engines, templates and cache strategies.
    fields = ("digest", "manifest_digest", "version", "engine", "mlx_version", "group_size",
              "revision", "template", "tokenizer", "cache_policy", "quantization_family", "draft_digest")
    tuning = (variant.get("kv_type"), variant.get("draft"))
    if tuning[0]:
        record["model"] += " · KV " + tuning[0]
    if tuning[1]:
        record["model"] += " · draft"
    record["cohort"] = community._digest([entry["cohort"], tuning, *[identity.get(k) for k in fields]])[:16]
    return record


def _known_hardware(row):
    return bool(_CHIP.fullmatch(row["chip"]) and row["memory_gib"] > 0
                and row["backend"] in ("mlx", "ollama", "gguf"))


def _describe(row):
    return {key: row[key] for key in ("model", "quantization", "backend", "cohort", "source")}


def _series(records):
    """Only compare the same workload and provenance. Dates require a local run."""
    grouped = defaultdict(lambda: defaultdict(list))
    for row in records:
        if row["comparable"] and _known_hardware(row):
            grouped[row["source"], row["cohort"]][row["chip"], row["memory_gib"]].append(row)
    trends, comparisons = [], []
    for series, hardware in grouped.items():
        chips = []
        for (chip, memory), rows in sorted(hardware.items()):
            info = _describe(rows[0])
            chips.append(dict(chip=chip, memory_gib=memory, count=len(rows),
                              generation_tps=median(r["generation_tps"] for r in rows),
                              ttft_s=median(r["ttft_s"] for r in rows)))
            if series[0] != "local":
                continue
            unique = {r["run"]: r for r in rows}
            if len(unique) < 2:
                continue
            ordered = sorted(unique.values(), key=lambda r: (r["created"], r["run"]))
            points = [{k: r[k] for k in ("run", "created", "generation_tps", "ttft_s")} for r in ordered]
            change = 100 * (points[-1]["generation_tps"] / points[0]["generation_tps"] - 1)
            trends.append(dict(**info, chip=chip, memory_gib=memory, points=points,
                               id=community._digest([series, chip, memory]), change_pct=round(change, 3)))
        if len({c["chip"] for c in chips}) > 1:
            comparisons.append(dict(**info, id=community._digest(series), points=chips))
    trends.sort(key=lambda t: t["points"][-1]["created"], reverse=True)
    return trends, comparisons


def _recommend(records, chip, memory, budget, ceiling, pressure, language):
    """Give retest suggestions, never cross-workload winners or predicted rates."""
    result = []
    seen = set()
    english = language == "en"
    for row in records:
        if not (_known_hardware(row) and row["chip"] == chip and row["memory_gib"] == memory
                and row["comparable"]):
            continue
        key = (row["model"], row["backend"], row["quantization"])
        if key in seen or len(seen) >= 6:
            continue
        seen.add(key)
        who = {"local": "本机历史", "verified": "已复核记录", "self_reported": "未核实的社区自报"}[row["source"]]
        if english:
            who = {"local": "Local history", "verified": "Pinned review",
                   "self_reported": "Unverified self-report"}[row["source"]]
            reason = f"{who}, matching chip and memory. Retest at {row['context']} tokens."
        else:
            reason = f"{who}，同芯片和内存，{row['context']} 上下文。可用相同设置复测。"
        fit = "observed" if row["source"] == "local" else "candidate"
        if pressure or (row["weights_gib"] is not None and ceiling is not None
                        and row["weights_gib"] * _GIB > ceiling):
            fit = "blocked"
            reason = (f"{who}. Wait for memory pressure to ease or check the weight budget."
                      if english else f"{who}。当前内存压力异常或权重超过预算，请暂缓。")
        result.append(dict(id=row["id"], model=row["model"], quantization=row["quantization"],
                           backend=row["backend"], source=row["source"], weights_gib=row["weights_gib"],
                           generation_tps=row["generation_tps"], fit=fit, reason=reason))
    estimates = []
    for params, bits, use, use_en in _CANDIDATES:
        weight = int(params * 1_000_000_000 * bits / 8)
        if pressure:
            fit, reason = "blocked", "Wait for memory pressure to ease" if english else "系统内存压力异常，请暂缓"
        elif ceiling is not None and weight > ceiling:
            fit, reason = "blocked", "Ideal weights exceed the budget" if english else "仅理想权重就已超过预算"
        elif budget is None or weight * 10 >= budget * 9:
            fit = "unknown"
            reason = ("Check actual shards and overhead. Headroom is low or unknown"
                      if english else "可用余量不足或未知，先核实实际分片和运行开销")
        else:
            fit = "candidate"
            reason = ("Ideal weights use less than 90% of the budget. Run preflight"
                      if english else "理想权重低于预算的 90%，可先做本机预检")
        estimates.append(dict(id=f"size-{params}-q{bits}", model=f"{params}B", quantization=f"Q{bits}",
                              backend="any", source="estimate", weights_gib=_gib(weight),
                              generation_tps=None, reason=f"{use_en}. {reason}." if english else f"{use}。{reason}。",
                              fit=fit))
    return result + sorted(estimates, key=lambda r: ("candidate", "unknown", "blocked").index(r["fit"]))


def overview(home: Path, reports, *, device=None, language="zh") -> dict:
    """Join offline evidence only. Do not discover models, sync, load or benchmark."""
    home = Path(home)
    if language not in _CAVEAT:
        raise ValueError("Only en and zh are supported")
    device = capacity.device() if device is None else device
    physical = device.get("physical")
    if not community._integer(physical, 1, 2**46):
        physical = None
    available = device.get("available")
    if not community._integer(available, 0, physical or 2**46):
        available = None
    memory = round(physical / _GIB) if physical is not None else 0
    chip = device.get("chip") or "Unknown"
    reserve = capacity.default_policy(physical)["reserve"] if physical is not None else None
    budget = max(0, available - reserve) if None not in (available, reserve) else None
    ceiling = budget if budget is not None else max(0, physical - reserve) if physical else None
    pressure = device.get("pressure") in ("warning", "critical")
    records, warnings = {}, []
    for report in reports:
        if not isinstance(report, dict) or report.get("synthetic") is not False:
            continue
        for index, row in enumerate(report.get("rows") or []):
            if not isinstance(row, dict) or row.get("suite") != "performance":
                continue
            try:
                record = _local(report, index)
            except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
                continue
            records[record["id"]] = record
    local = sorted(records.values(), key=lambda r: r["created"], reverse=True)
    public = {}
    try:
        for item in _reviewed(home):
            entry = item["entry"]
            verified = _record(entry, "verified", issue=item["issue"])
            verified.update({k: item[k] for k in ("evidence_sha256", "reviewed_on", "bundle_sha256")})
            public[entry["id"]] = verified
    except (ValueError, OSError):
        warnings.append("The review bundle is unpinned or invalid. It was ignored."
                        if language == "en" else "复核包缺少可信摘要或未通过校验，已忽略。")
    if (home / "community-v1.json").exists():
        try:
            for entry in community.board(home)["entries"]:
                if entry["id"] not in public:
                    public[entry["id"]] = _record(entry, "self_reported", issue=entry["issue"])
        except (ValueError, OSError):
            warnings.append("Invalid community cache ignored."
                            if language == "en" else "社区缓存未通过校验，已忽略。")
    rows = local + list(public.values())
    families = {1, 2, 3, 4, 5}
    for label in [chip, *(r["chip"] for r in rows)]:
        match = _CHIP.fullmatch(label)
        if match:
            families.add(int(match[1]))
    trends, comparisons = _series(rows)
    return dict(chip=chip, memory_gib=memory, available_gib=_gib(available),
                budget_gib=_gib(budget), reserve_gib=_gib(reserve),
                families=[f"M{n}" for n in sorted(families)], records=rows,
                recommendations=_recommend(rows, chip, memory, budget, ceiling, pressure, language),
                trends=trends, comparisons=comparisons, warnings=warnings,
                caveat=" ".join([_CAVEAT[language], *warnings]))
