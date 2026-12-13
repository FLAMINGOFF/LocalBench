"""De-identified bank audits and observed difficulty from completed real Lab runs."""

import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from statistics import fmean


def _digest(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).digest()


def _normalize(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def inspect_cases(cases):
    counts = {key: Counter() for key in ("language", "difficulty", "protocol", "source_type")}
    families = set()
    pairs = defaultdict(dict)
    seen = {}
    repeated = 0
    incompatible = 0
    patterns = Counter()
    fingerprint = hashlib.sha256()
    total = 0
    for case in cases:
        total += 1
        fingerprint.update(bytes.fromhex(case["digest"]))
        for key, tally in counts.items():
            tally[case[key]] += 1
        families.add(case["family"])
        target = _digest({key: case.get(key) for key in ("expected", "steps", "outputs", "rubric")})
        key = case.get("pair")
        if key:
            group = pairs[key]
            lang = case["language"]
            if lang in group:
                incompatible += 1
            group[lang] = target
        text = _normalize(case["prompt"])
        # Include actual media and history before concluding that two prompts repeat.
        actual = _digest([text, *[case.get(k) for k in ("audio", "images", "tools", "history", "turns")]])
        if actual in seen:
            repeated += 1
            incompatible += int(seen[actual] != target)
        seen[actual] = target
        patterns[_digest(re.sub(r"\d+", "<n>", text))] += 1
    paired = sum(len(group) == 2 and len(set(group.values())) == 1 for group in pairs.values())
    mismatched = sum(len(group) == 2 and len(set(group.values())) > 1 for group in pairs.values())
    return dict(
        count=total,
        complete_pairs=paired,
        unpaired_groups=len(pairs) - paired - mismatched,
        mismatched_pairs=mismatched,
        distinct_families=len(families),
        duplicates=repeated,
        duplicate_conflicts=incompatible,
        reused_numeric_patterns=sum(n > 1 for n in patterns.values()),
        digest=fingerprint.hexdigest(),
        **{key: dict(v) for key, v in counts.items()},
    )


def calibrate(reports):
    """Estimate per-item difficulty, weighting each distinct model once, independent of repeat count."""
    scores = defaultdict(lambda: defaultdict(list))
    rows = {}
    runs = 0
    for report in reports:
        if report.get("synthetic") is not False or report.get("backend") == "demo":
            raise ValueError("difficulty calibration requires real Lab measurements")
        if report.get("status") != "complete":
            raise ValueError("use completed Lab reports for calibration")
        runs += 1
        for row in report["rows"]:
            if row.get("status") != "complete" or row.get("identity", {}).get("backend") == "demo":
                continue
            model = row.get("identity", {}).get("model") or row.get("model")
            if not model:
                continue
            for sample in row.get("samples", []):
                key = sample.get("digest")
                if (
                    sample.get("status") not in ("pass", "fail")
                    or not isinstance(key, str)
                    or not re.fullmatch("[a-f0-9]{64}", key)
                ):
                    continue
                details = sample.get("details", {})
                if details.get("rubric") in ("unscored", "local_judge"):
                    continue
                scores[key][model].append(sample["status"] == "pass")
                rows[key] = dict(
                    suite=row["suite"],
                    digest=key,
                    protocol=details.get("protocol"),
                    language=details.get("language"),
                    design=details.get("difficulty"),
                )
    if not scores:
        raise ValueError("no graded cases in these runs")
    for key, models in scores.items():
        rate = fmean(fmean(results) for results in models.values())
        level = "easy" if rate >= 0.8 else "hard" if rate < 0.4 else "medium"
        rows[key].update(
            models=len(models),
            trials=sum(map(len, models.values())),
            pass_rate=rate,
            difficulty=level if len(models) >= 3 else "insufficient_models",
        )
    return dict(
        version=1,
        runs=runs,
        count=len(rows),
        min_models=3,
        thresholds=dict(easy=0.8, medium=0.4),
        cases=[rows[key] for key in sorted(rows)],
    )
