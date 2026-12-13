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
from .model_advice import NEEDS, assess_fit, budget_for, estimates, upgrades

__all__ = ["NEEDS", "assess_fit", "overview"]

# Release-reviewed bundles may be pinned here once real measurements exist.
# Neither an entry hash nor a GitHub login can confer this status.
_REVIEW_DIGESTS: frozenset[str] = frozenset()
_CHIP = re.compile(r"Apple M([1-9][0-9]?)(?: Pro| Max| Ultra)?")
_GIB = 1 << 30
_CAVEAT = {
    "zh": ("仅使用本机实测、已固定摘要的复核包及社区自报，三种来源分别统计。"
           "速度不能证明回答质量。容量示例按理想权重和假设的 F16 KV 计算，未计工作区或转换副本，运行前仍须预检。"),
    "ja": ("ローカル測定、承認済みの検証記録、自己申告を分けて集計します。速度だけでは品質を判断できません。"
           "容量例には理想的な重みと仮の F16 KV を使い、作業領域と一時コピーは含みません。事前確認を行ってください。"),
    "ko": ("로컬 측정, 검토 자료, 자가 보고를 별도로 집계합니다. 속도만으로 응답 품질을 판단할 수 없습니다. "
           "용량 예시는 이상적인 가중치와 가상의 F16 KV를 사용하고 작업 공간과 임시 복사본은 제외합니다. 사전 검사를 실행하세요."),
    "en": ("Local runs, pinned reviews and self-reports are separate. Speed cannot establish quality. "
           "Size examples assume ideal weights and illustrative F16 KV. Workspaces and copies are excluded. Run preflight first."),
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
        power_source=entry.get("power_source"), joules_per_token=entry.get("joules_per_token"),
        evidence_count=0, evidence_passed=0, required_gib=None,
    )
    return record


def _local(report, index, need):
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
    record["comparable"] = community.comparable(entry, local=True)
    if entry["model"] == "other" and entry["model_digest"]:
        record["model"] = "local-" + entry["model_digest"][:12]
    for other in report["rows"]:
        if (other.get("model") == row.get("model") and other.get("variant") == row.get("variant")
                and other.get("status") == "complete" and other.get("suite") in NEEDS[need][3]
                and (other.get("identity") or {}).get("digest") == identity.get("digest")
                and community._integer(other.get("judged"), 1, 10**8)
                and community._integer(other.get("passed"), 0, other["judged"])):
            record["evidence_count"] += other["judged"]
            record["evidence_passed"] += other["passed"]
    weights = identity.get("weights")
    if community._integer(weights, 1, 2**46):
        record["weights_gib"] = _gib(weights)
        kv = identity.get("kv_estimate_bytes")
        if community._integer(kv, 1, 2**46) and not variant.get("draft"):
            record["required_gib"] = _gib(weights + kv)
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


def _recommend(records, device, chip, memory, context, need, language):
    """Prefer tested configurations. A performance row alone cannot show task quality."""
    _, _, _, _, ceiling, pressure = budget_for(device)
    result, seen = [], set()
    lang = ("zh", "en", "ja", "ko").index(language)
    sources = {"local": ("本机历史", "Local history", "ローカル履歴", "로컬 기록"), "verified": ("已复核记录", "Pinned review", "検証済み", "검토된 자료"),
               "self_reported": ("未核实的社区自报", "Unverified self-report", "未確認の自己申告", "미확인 자가 보고")}
    for row in sorted(records, key=lambda r: (list(sources).index(r["source"]), not r["evidence_count"])):
        if not (_known_hardware(row) and row["chip"] == chip and row["memory_gib"] == memory
                and row["comparable"] and row["context"] == context):
            continue
        key = (row["model"], row["backend"], row["quantization"])
        if key in seen or len(seen) >= 6:
            continue
        seen.add(key)
        who = sources[row["source"]][lang]
        fit = "observed" if row["source"] == "local" else "unknown"
        tests = ", ".join(NEEDS[need][3])
        evidence = f'{row["evidence_passed"]}/{row["evidence_count"]}' if row["evidence_count"] else None
        known = row["required_gib"] or row["weights_gib"]
        if pressure or ceiling == 0 or (known is not None and ceiling is not None and known * _GIB > ceiling):
            fit = "blocked"
            reason = ("请核对内存压力与预算", "Check memory pressure and budget",
                      "メモリ圧迫と予算を確認してください", "메모리 압박과 예산을 확인하세요")[lang]
        elif evidence:
            reason = ("相关专项通过", "Relevant test results", "関連テストの合格数", "관련 테스트 통과")[lang] + f" {evidence}"
        else:
            reason = ("只有速度记录，需先验证能力", "Speed only. Test capability first",
                      "速度のみ測定済み。能力を確認してください", "속도만 측정됨. 성능을 먼저 확인하세요")[lang]
        result.append(dict(id=row["id"], model=row["model"], quantization=row["quantization"],
                           backend=row["backend"], source=row["source"], weights_gib=row["weights_gib"],
                           generation_tps=row["generation_tps"], fit=fit, need=need, context=context,
                           evidence_count=row["evidence_count"], required_gib=row["required_gib"],
                           reason=f"{who} · {context} · {reason} · {tests}"))
    return result + estimates(device, need, context, language)


def overview(home: Path, reports, *, device=None, language="zh", need="chat",
             context=8192, upgrade_cost=None) -> dict:
    """Join offline evidence only. Do not discover models, sync, load or benchmark."""
    home = Path(home)
    if language not in _CAVEAT:
        raise ValueError("Only en and zh are supported")
    device = capacity.device() if device is None else device
    if need not in NEEDS or not community._integer(context, 1024, 131072):
        raise ValueError("不支持的用途或上下文长度")
    if upgrade_cost is not None and (type(upgrade_cost) not in (int, float) or not 0 < upgrade_cost <= 1e12):
        raise ValueError("升级成本应为正数且不超过 10¹²")
    physical, available, reserve, budget, _, _ = budget_for(device)
    memory = round(physical / _GIB) if physical is not None else 0
    chip = device.get("chip") or "Unknown"
    records, warnings = {}, []
    for report in reports:
        if not isinstance(report, dict) or report.get("synthetic") is not False:
            continue
        for index, row in enumerate(report.get("rows") or []):
            if not isinstance(row, dict) or row.get("suite") != "performance":
                continue
            try:
                record = _local(report, index, need)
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
        warnings.append({"en": "The review bundle is unpinned or invalid. It was ignored.",
                         "ja": "検証データが未承認または無効なので除外しました。",
                         "ko": "검토 파일이 신뢰되지 않거나 유효하지 않아 제외했습니다.",
                         "zh": "复核包缺少可信摘要或未通过校验，已忽略。"}[language])
    if (home / "community-v1.json").exists():
        try:
            for entry in community.board(home)["entries"]:
                if entry["id"] not in public:
                    public[entry["id"]] = _record(entry, "self_reported", issue=entry["issue"])
        except (ValueError, OSError):
            warnings.append({"en": "Invalid community cache ignored.",
                             "ja": "無効なコミュニティキャッシュを除外しました。",
                             "ko": "잘못된 커뮤니티 캐시를 제외했습니다.",
                             "zh": "社区缓存未通过校验，已忽略。"}[language])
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
                need=need, context=context, needs=list(NEEDS),
                recommendations=_recommend(rows, device, chip, memory, context, need, language),
                upgrades=upgrades(rows, chip, memory, context, upgrade_cost),
                trends=trends, comparisons=comparisons, warnings=warnings,
                caveat=" ".join([_CAVEAT[language], *warnings]))
