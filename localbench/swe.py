"""Data-only bridge for SWE-bench Verified. Never run a patch or the harness."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path

_LIMIT = 128 << 20
_ID = re.compile(r"[a-zA-Z0-9][\w.-]*__[\w.-]+-[0-9]+", re.ASCII)
_ALIAS = re.compile(r"localbench-([a-f0-9]{32})")


def _ids(values):
    if (
        not isinstance(values, list)
        or not all(isinstance(v, str) and len(v) <= 255 and _ID.fullmatch(v) for v in values)
        or len(set(values)) != len(values)
    ):
        raise ValueError("Expected unique SWE-bench instance IDs")
    return set(values)


def _patch(text):
    """Extract a unified diff. Keep malformed answers in the denominator."""
    if not isinstance(text, str):
        return ""
    lines = text.splitlines()
    start = next(
        (i for i, line in enumerate(lines) if line.startswith(("diff --git ", "--- a/", "--- /dev/null"))),
        None,
    )
    if start is None:
        return ""
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("```")), len(lines))
    return "\n".join(lines[start:end]) + "\n"


class Predictions:
    """One prediction per selected instance. Publish a private file only on success."""

    def __init__(self, path, run, dataset):
        self.path = Path(path).expanduser().absolute()
        if self.path.suffix.lower() != ".jsonl" or self.path.exists() or self.path.is_symlink():
            raise ValueError("--swe-predictions requires a new .jsonl file")
        self.alias = "localbench-" + run
        self.selected = _ids([case.get("instance_id") for case in dataset])

    @contextmanager
    def write(self, row, cancelled):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        emitted = set()
        digest = hashlib.sha256()
        with tempfile.NamedTemporaryFile(dir=self.path.parent, prefix=".localbench-swe-") as file:

            def emit(case, reply):
                ident = case["instance_id"]
                if ident not in self.selected or ident in emitted:
                    raise ValueError("SWE-bench selection changed")
                prediction = {
                    "instance_id": ident,
                    "model_name_or_path": self.alias,
                    "model_patch": _patch(reply.get("text")),
                }
                data = (json.dumps(prediction, ensure_ascii=False) + "\n").encode()
                if file.tell() + len(data) > _LIMIT:
                    raise ValueError("SWE-bench predictions exceed 128 MiB")
                file.write(data)
                digest.update(data)
                emitted.add(ident)

            yield emit
            if cancelled.is_set():
                return
            if emitted != self.selected:
                raise RuntimeError("Incomplete SWE-bench run. No predictions exported")
            file.flush()
            os.fsync(file.fileno())
            # A link exposes the fully written inode without replacing a file
            # that another process created after preflight.
            os.link(file.name, self.path)
            row["swe_predictions"] = {
                "submitted": len(emitted),
                "sha256": digest.hexdigest(),
                "model_name_or_path": self.alias,
            }


@contextmanager
def _read(path, limit):
    descriptor = os.open(Path(path).expanduser(), os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(descriptor, "rb") as file:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= limit:
            raise ValueError("Expected a bounded, nonempty, regular local file")
        yield file


def _object(data):
    def unique(pairs):
        value = dict(pairs)
        if len(value) != len(pairs):
            raise ValueError("Duplicate field")
        return value

    try:
        result = json.loads(data, object_pairs_hook=unique)
        if isinstance(result, dict):
            return result
    except (ValueError, RecursionError):
        pass
    raise ValueError("Invalid SWE-bench JSON object")


def summary(report_path, predictions_path):
    """Cross-check the local selection against make_run_report, without trusting totals."""
    selected, empty, aliases = [], set(), set()
    digest = hashlib.sha256()
    with _read(predictions_path, _LIMIT) as file:
        for raw in file:
            if file.tell() > _LIMIT:
                raise ValueError("Oversized prediction file")
            digest.update(raw)
            obj = _object(raw)
            ident, model, patch = (obj.get(k) for k in ("instance_id", "model_name_or_path", "model_patch"))
            if not isinstance(patch, str) or not isinstance(model, str) or not _ALIAS.fullmatch(model):
                raise ValueError("Expected LocalBench SWE-bench predictions")
            if not isinstance(ident, str):
                raise ValueError("Missing instance_id")
            selected.append(ident)
            aliases.add(model)
            if not patch:
                empty.add(ident)
    submitted = _ids(selected)
    if not submitted or len(aliases) != 1:
        raise ValueError("Expected predictions from exactly one run")
    alias = aliases.pop()
    with _read(report_path, 8 << 20) as file:
        report = _object(file.read((8 << 20) + 1))
    if report.get("model_name_or_path", alias) != alias:
        raise ValueError("Report and predictions belong to different models")
    groups = {}
    for key in ("submitted", "completed", "resolved", "unresolved", "error", "incomplete", "empty_patch"):
        ids = _ids(report.get(key + "_ids"))
        count = report.get(key + "_instances", len(ids))
        if type(count) is not int or count != len(ids):
            raise ValueError("Inconsistent SWE-bench report counts")
        groups[key] = ids
    successes, failures = groups["resolved"], groups["unresolved"]
    errors, incomplete = groups["error"], groups["incomplete"]
    completed = groups["completed"]
    # In the official harness, a present yet invalid report may count as
    # completed AND errored. Missing predictions belong to incomplete_ids.
    total = report.get("total_instances")
    if (
        groups["submitted"] != submitted
        or groups["empty_patch"] != empty
        or submitted & incomplete
        or type(total) is not int
        or total != len(submitted | incomplete)
        or successes | failures | errors | empty != submitted
        or sum(map(len, (successes, failures, errors, empty))) != len(submitted)
        or not successes | failures <= completed <= submitted - empty
    ):
        raise ValueError("Harness report does not match the selected SWE-bench instances")
    return {
        "run": alias.removeprefix("localbench-"),
        "selection_verified": True,
        "predictions_sha256": digest.hexdigest(),
        "submitted": len(submitted),
        "completed": len(completed),
        "resolved": len(successes),
        "unresolved": len(failures),
        "errors": len(errors),
        "empty_patch": len(empty),
        "incomplete": len(incomplete),
        "total_instances": total,
        "resolve_rate": len(successes) / len(submitted),
    }
