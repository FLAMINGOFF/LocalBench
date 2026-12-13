"""Local-only private answer review, annotations and replay preparation."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import tempfile
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from . import tasks, vault

_RUN = re.compile("[a-f0-9]{32}")
_VERDICTS = ("pass", "fail", "uncertain", "clear")
# Deliberately conservative. A preview is required before sharing any output.
_PATTERNS = (
    (r"(?i)\b(?:bearer|basic)\s+[A-Za-z0-9._~+/\-=]{6,}", "[CREDENTIAL]"),
    (r"(?i)\b(?:sk-|gh[pors]_|github_pat_)[a-z0-9_-]{10,}", "[KEY]"),
    (r"(?i)\b(?:password|token|secret|api[_ -]?key)\s*[:=]\s*\S+", "[SECRET]"),
    (r"[\w.+-]+@[\w.-]+\.\w+", "[EMAIL]"),
    (r"https?://[^\s<>]+", "[URL]"),
    (r"(?:/Users/|/home/|[A-Za-z]:\\Users\\)[^ \t\n]+", "[PATH]"),
    (r"(?<!\w)\+?\d(?:[ ()-]?\d){9,14}(?!\w)", "[NUMBER]"),
)


def register(command):
    command("review-list", "列出已主动留存答案的本地运行")
    review = command("review", "按题查看本地答案，或添加人工复核意见")
    review.add_argument("runs", nargs="+")
    review.add_argument("--offset", type=int, default=0)
    review.add_argument("--limit", type=int, default=10)
    review.add_argument("--filter", default="", help="按题号、状态、模型或测试类型筛选")
    review.add_argument("--mark", help="单个答卷的复核标识")
    review.add_argument("--verdict", choices=_VERDICTS)
    review.add_argument("--note", default="")
    review.add_argument("--out", type=Path, help="导出包含原文的本地 JSONL")
    replay = command("workload", "从本地提示词或对话 JSONL 制作可复测题库")
    replay.add_argument("source", type=Path)
    replay.add_argument("--out", type=Path, help="省略时仅检查和预览，不写入题库")
    backup = command("backup", "将本机数据库和主动留存的内容备份到新文件")
    backup.add_argument("--out", required=True, type=Path)
    restore = command("restore", "校验并恢复到新建的本地数据目录")
    restore.add_argument("archive", type=Path)
    restore.add_argument("--into", type=Path, required=True)
    audit = command("lab-audit", "检查题库版本、重复题、语言与难度")
    audit.add_argument("--suite", required=True, choices=tasks.SUITES)
    audit.add_argument("--dataset", type=Path)
    audit.add_argument("--format", choices=tasks.FORMATS)
    audit.add_argument("--seed", type=int, default=42)
    audit.add_argument("--context", type=int, default=8192)
    audit.add_argument("--limit", type=int, default=0)
    calibrate = command("lab-calibrate", "用真实历史估计题目难度")
    calibrate.add_argument("runs", nargs="+")
    calibrate.add_argument("--out", type=Path)


def _new_file(path, chunks):
    path = path.expanduser().absolute()
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        staging = Path(folder) / "private"
        with staging.open("x", encoding="utf-8") as out:
            for part in chunks:
                out.write(part)
        staging.chmod(0o600)
        os.link(staging, path)
    return str(path)


def _directory(home):
    folder = home / "reviews"
    if folder.is_symlink():
        raise ValueError("Use a local private review folder")
    return folder


def _runs(runs, maximum=16):
    ids = list(dict.fromkeys(runs))
    if not 1 <= len(ids) <= maximum or not all(_RUN.fullmatch(run) for run in ids):
        raise ValueError("Invalid run selection")
    return ids


def _db(home, name):
    return closing(sqlite3.connect((home / name).resolve().as_uri() + "?mode=ro", uri=True))


def inventory(home):
    rows = []
    if (home / "lab.sqlite3").is_file():
        with _db(home, "lab.sqlite3") as db:
            for run, created, meta in db.execute("SELECT id, created, meta FROM sessions"):
                if not _RUN.fullmatch(run):
                    continue
                path = _directory(home) / (run + ".jsonl")
                if path.is_file() and not path.is_symlink() and path.stat().st_size:
                    item = json.loads(meta)
                    rows.append(dict(run=run, created=created, kind="lab", models=item["models"],
                                     synthetic=bool(item["synthetic"])))
    if (home / "history.sqlite3").is_file():
        with _db(home, "history.sqlite3") as db:
            for run, created, synthetic, preset in db.execute(
                    "SELECT run,created,synthetic,preset FROM runs WHERE retain_raw=1"):
                rows.append(dict(run=run, created=created, kind="classic", models=[preset or "classic"],
                                 synthetic=bool(synthetic)))
    return sorted(rows, key=lambda x: x["created"], reverse=True)


def _classic(home, run):
    with _db(home, "history.sqlite3") as db:
        for (text,) in db.execute("SELECT payload FROM attempts WHERE run=? ORDER BY id", (run,)):
            a = json.loads(text)
            if "raw" not in a:
                continue
            yield dict(run=run, id=a["case"], suite=a["phase"], repeat=a["round"], model=a["config"],
                       response=a["raw"], status=a["status"], reason=a.get("reason"),
                       digest=f"{a['case']}:{a.get('context')}:{a.get('digest','')}")


def _sidecar(folder, run):
    path = folder / (run + ".jsonl")
    if not path.is_file() or path.is_symlink():
        raise ValueError("Private review is unavailable")
    with path.open(encoding="utf8") as f:
        for line in f:
            if not line.endswith("\n"):
                break  # interrupted final write
            obj = json.loads(line)
            if not isinstance(obj, dict) or obj.get("run") != run:
                raise ValueError("Unexpected review record")
            yield obj


def _text(value):
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _digest(parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _entries(home, runs):
    available = {r["run"]: r for r in inventory(home)}
    folder = _directory(home)
    for run in runs:
        if run not in available:
            raise ValueError("No retained answers for this run")
        marks = folder / (run + ".marks")
        if marks.is_symlink():
            raise ValueError("Invalid annotation file")
        annotations = json.loads(marks.read_text(encoding="utf8")) if marks.exists() else {}
        item = available[run]
        source = _classic(home, run) if item["kind"] == "classic" else _sidecar(folder, run)
        for index, row in enumerate(source):
            key = _digest([run, index, row])
            match = _digest([item["kind"], item["synthetic"], row.get("suite"), row["id"],
                             row.get("digest"), row.get("prompt"), row.get("reference"), row.get("repeat")])
            manual = annotations.get(key, {})
            yield dict(key=key, group=match, run=run, synthetic=item["synthetic"],
                       case=_text(row["id"]), suite=_text(row["suite"]), model=_text(row.get("model")),
                       variant=row.get("row"), repeat=row.get("repeat"), prompt=_text(row.get("prompt")),
                       reference=_text(row.get("reference")), response=_text(row.get("response")),
                       status=_text(row.get("status")), reason=_text(row.get("reason")),
                       rubric=_text(row.get("rubric")), details=_text(row.get("details")),
                       verdict=manual.get("verdict", ""), note=manual.get("note", ""))


def review(args, home):
    from .cli import encode, save

    runs = _runs(args.runs)
    if args.offset < 0 or not 1 <= args.limit <= 50:
        raise ValueError("Review pages contain 1–50 groups")
    if args.mark or args.verdict or args.note:
        if not args.mark or not args.verdict or len(args.note) > 2000 or args.out:
            raise ValueError("Choose one answer and a verdict. Notes are limited to 2,000 characters.")
        for entry in _entries(home, runs):
            if entry["key"] != args.mark:
                continue
            folder = _directory(home)
            folder.mkdir(mode=0o700, exist_ok=True)
            path = folder / (entry["run"] + ".marks")
            values = json.loads(path.read_text(encoding="utf8")) if path.exists() else {}
            if args.verdict == "clear":
                values.pop(args.mark, None)
            else:
                values[args.mark] = dict(verdict=args.verdict, note=args.note)
            save(path, encode(values, True))
            return dict(saved=True, key=args.mark)
        raise ValueError("Unknown answer")
    if args.out:
        return dict(path=_new_file(args.out, (encode(r, True) + "\n" for r in _entries(home, runs))))
    # Keep only group identifiers in memory for large datasets. Load texts for the visible page.
    groups = {}
    query = args.filter.strip().casefold()
    for r in _entries(home, runs):
        if not query or query in " ".join(r[k] for k in ("suite", "case", "model", "status", "verdict", "reason")).casefold():
            groups[r["group"]] = True
    page = list(groups)[args.offset:args.offset + args.limit]
    visible = {g: [] for g in page}
    for r in _entries(home, runs):
        if r["group"] in visible:
            visible[r["group"]].append(r)
    return dict(count=len(groups), offset=args.offset, groups=[dict(key=k, answers=v) for k, v in visible.items()])


def workload(source, out):
    """Sanitize complete local transcripts. Never take API roles or tool data as instructions."""
    from .cli import encode

    redactions = defaultdict(int)

    def clean(text):
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Expected nonempty text")
        for pattern, label in _PATTERNS:
            text, n = re.subn(pattern, label, text)
            if n:
                redactions[label] += n
        return text

    rows, seen = [], set()
    duplicates = 0
    for line, raw in enumerate(tasks._read(source.expanduser(), 4 << 20).splitlines(), 1):
        if not raw.strip():
            continue
        if len(raw) > 65536 or len(rows) >= 256:
            raise ValueError("Use up to 256 prompts and 64 KiB per line")
        try:
            obj = tasks._parse(raw.decode("utf8"))
            if not isinstance(obj, dict):
                raise ValueError
            if "messages" in obj:
                messages = obj["messages"]
                if ("prompt" in obj or not isinstance(messages, list) or not 1 <= len(messages) <= 18
                        or any(not isinstance(m, dict) or m.get("role") != ("assistant" if i % 2 else "user")
                               for i, m in enumerate(messages))):
                    raise ValueError
                # A past assistant answer is not a verified reference.
                if len(messages) % 2 == 0:
                    messages = messages[:-1]
                history = [dict(role=m["role"], content=clean(m["content"])) for m in messages[:-1]]
                prompt = clean(messages[-1]["content"])
            else:
                history = []
                prompt = clean(obj["prompt"])
            case = dict(prompt=prompt, rubric="unscored")
            if history:
                case["history"] = history
            if obj.get("expected") is not None:
                if obj.get("rubric", "exact") not in ("exact", "contains", "local_judge"):
                    raise ValueError
                case.update(expected=clean(obj["expected"]), rubric=obj.get("rubric", "exact"))
            key = _digest([history, prompt])
            if key in seen:
                duplicates += 1
                continue
            seen.add(key)
            case["id"] = "work-" + key[:20]
            rows.append(case)
        except (TypeError, KeyError, ValueError, RecursionError):
            raise ValueError(f"Invalid workload line {line}. Use prompt or alternating user/assistant text.") from None
    if not rows:
        raise ValueError("No local tasks")
    result = dict(count=len(rows), duplicates=duplicates, redactions=dict(redactions),
                  labelled=sum("expected" in r for r in rows), preview=rows[:3])
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory) / "workload.jsonl"
        temp.write_text("".join(encode(r, True) + "\n" for r in rows), encoding="utf8")
        tasks._custom(temp)
        result["digest"] = hashlib.sha256(temp.read_bytes()).hexdigest()
        if out:
            if out.suffix.lower() != ".jsonl":
                raise ValueError("Save as .jsonl")
            result["path"] = _new_file(out, [temp.read_text(encoding="utf8")])
    return result


COMMANDS = ("backup", "restore", "review", "review-list", "workload", "lab-audit", "lab-calibrate")


def handle(args, home):
    from .cli import exclusive, encode
    if args.command == "lab-audit":
        return tasks.audit(args.suite, context=args.context, seed=args.seed, limit=args.limit,
                           dataset=args.dataset, format=args.format)
    if args.command == "workload":
        return workload(args.source, args.out)
    if args.command == "restore":
        return vault.restore(args.archive, args.into)
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    with exclusive(home):
        if args.command == "backup":
            return vault.backup(home, args.out)
        if args.command == "review-list":
            return inventory(home)
        if args.command == "lab-calibrate":
            from .lab_cli import _load
            with _db(home, "lab.sqlite3") as db:
                output = tasks.calibrate([_load(db, run) for run in _runs(args.runs, 64)])
            if args.out:
                _new_file(args.out, [encode(output) + "\n"])
            return output
        return review(args, home)
