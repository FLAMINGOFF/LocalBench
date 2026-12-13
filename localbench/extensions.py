"""Data-only benchmark plug-ins, read-only recovery and opt-in aggregate error reports."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import tempfile
import urllib.parse
import urllib.request
from contextlib import closing
from pathlib import Path

from . import __version__, tasks

COMMANDS = {"plugin", "recovery", "error-summary"}
NAME = r"[a-z][a-z0-9-]{0,39}"
VERSION = r"\d{1,6}\.\d{1,6}\.\d{1,6}"


def register(command):
    plugin = command("plugin", "检查、安装和使用只含数据的本地评测插件")
    plugin.add_argument("action", choices=("inspect", "install", "list", "preview", "run"))
    plugin.add_argument("source", nargs="?", help="path for inspect/install, id@version for run/preview")
    plugin.add_argument("--backend")
    plugin.add_argument("--url")
    plugin.add_argument("--model", action="append")
    plugin.add_argument("--repeat", type=int, default=1)
    plugin.add_argument("--sha256", help="expected manifest digest")
    command("recovery", "检查中断、待恢复的测试及未释放资源，不载入模型")
    report = command("error-summary", "预览匿名化故障计数，默认只在本机显示")
    report.add_argument("--out", type=Path)
    report.add_argument("--send-to", help="explicit HTTPS collector URL")
    report.add_argument("--confirm", help="confirm the exact digest of the preview")


def inspect(path: Path):
    raw = tasks._read(path, 4 << 20)
    try:
        spec = json.loads(raw.decode("utf8"), object_pairs_hook=_unique)
        if set(spec) != {"schema", "id", "version", "license", "cases"} or spec["schema"] != "localbench.tasks/1":
            raise ValueError
        if not re.fullmatch(NAME, spec["id"]) or not re.fullmatch(VERSION, spec["version"]):
            raise ValueError
        if not re.fullmatch(r"[-A-Za-z0-9. +()]{1,80}", spec["license"]):
            raise ValueError
        rows = spec["cases"]
        # No executable rubrics, external paths, model defaults, secrets or network settings.
        if not isinstance(rows, list) or not 1 <= len(rows) <= 256:
            raise ValueError
        for row in rows:
            if not isinstance(row, dict) or not set(row) <= {
                "id", "prompt", "expected", "rubric", "tolerance", "history", "language",
                "difficulty", "family", "pair"
            } or row.get("rubric", "exact") not in {"exact", "contains", "number", "json", "any_of", "unscored"}:
                raise ValueError
        data = "".join(tasks._json(row) + "\n" for row in rows)
        with tempfile.TemporaryDirectory() as scratch:
            draft = Path(scratch) / "validated.jsonl"
            draft.write_text(data, encoding="utf8")
            tasks._custom(draft)
    except (KeyError, ValueError, RecursionError, TypeError, OverflowError) as exc:
        raise ValueError("Invalid localbench.tasks/1 plug-in or unsupported rubric") from exc
    meta = {k: spec[k] for k in ("id", "version", "license")}
    return dict(meta, name=spec["id"] + "@" + spec["version"], count=len(rows),
                sha256=hashlib.sha256(raw).hexdigest()), data


def _unique(pairs):
    if len(pairs) != len(dict(pairs)):
        raise ValueError("Duplicate field")
    return dict(pairs)


def _plugin(args, home):
    directory = home / "plugins"
    directory.mkdir(mode=0o700, exist_ok=True)
    if directory.is_symlink():
        raise ValueError("Linked plug-in directory")
    if args.action == "list":
        return [_installed(p) for p in sorted(directory.iterdir()) if re.fullmatch(NAME + "@" + VERSION, p.name)]
    if not args.source:
        raise ValueError("Specify a manifest or id@version")
    if args.action in ("install", "inspect"):
        meta, data = inspect(Path(args.source).expanduser())
        if args.sha256 and args.sha256 != meta["sha256"]:
            raise ValueError("Manifest digest mismatch")
        meta["dataset_sha256"] = hashlib.sha256(data.encode()).hexdigest()
        if args.action == "install":
            manifest = dict(meta)
            # Save exactly the validated rows, plus the digest of the original manifest.
            with tempfile.TemporaryDirectory(dir=directory) as tmp:
                folder = Path(tmp)
                (folder / "cases.jsonl").write_text(data, encoding="utf8")
                (folder / "receipt.json").write_text(tasks._json(meta), encoding="utf8")
                destination = directory / meta["name"]
                if destination.exists() or destination.is_symlink():
                    raise ValueError("Already installed. Install a new version to change cases.")
                folder.rename(destination)
                manifest["path"] = str(destination / "cases.jsonl")
            return manifest
        return meta
    if not re.fullmatch(NAME + "@" + VERSION, args.source) or not args.model or not args.backend:
        raise ValueError("Use id@version --backend BACKEND --model MODEL")
    meta = _installed(directory / args.source)
    if args.sha256 and meta["sha256"] != args.sha256:
        raise ValueError("Manifest digest mismatch")
    from .sdk import LocalBench
    return LocalBench(home).run(args.backend, args.model, ["custom"], dataset=meta["path"],
                                repeat=args.repeat, limit=0, url=args.url, preview=args.action == "preview")


def _installed(folder):
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("Unknown plug-in")
    meta = tasks._parse(tasks._read(folder / "receipt.json", 4096).decode())
    path = folder / "cases.jsonl"
    if meta["name"] != folder.name or meta["dataset_sha256"] != hashlib.sha256(tasks._read(path, 4 << 20)).hexdigest():
        raise ValueError("Installed plug-in was modified")
    return dict(meta, path=str(path))


def _recover(home):
    rows, errors = [], []
    queries = {
        "lab.sqlite3": """SELECT id, json_extract(meta, '$.status'), 0 FROM sessions
                          WHERE id IN (SELECT id FROM checkpoints) ORDER BY created DESC""",
        "history.sqlite3": """SELECT run, status, (SELECT COUNT(*) FROM resources r
                            WHERE r.run = runs.run AND released=0) AS owned FROM runs
                            WHERE status IN ('running','paused','scheduled','interrupted','stopped') OR owned > 0
                            ORDER BY created DESC"""
    }
    for name, sql in queries.items():
        path = home / name
        if not path.exists():
            continue
        try:
            if not path.is_file() or path.is_symlink():
                raise ValueError
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                db.execute("PRAGMA trusted_schema=OFF")
                if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise ValueError
                for run, status, pending in db.execute(sql):
                    if not re.fullmatch("[a-f0-9]{32}", run):
                        raise ValueError
                    action = "lab-resume" if name.startswith("lab") else "resume"
                    rows.append(dict(run=run, status=status, unresolved=pending, action=action))
        except (sqlite3.Error, TypeError, ValueError):
            errors.append(name)
    return {"sessions": rows, "unreadable": errors}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("The diagnostics endpoint must not redirect")


def _summary(args, home):
    from .lab_tools import diagnostics
    from .review import _new_file
    raw = diagnostics(home)
    # Exclude hardware, paths, dates, models, addresses, logs and run identifiers.
    info = dict(schema=1, version=__version__, crash_types=dict(raw["crash_types"]),
                lab_states=dict(raw["lab_states"]))
    body = tasks._json(info).encode()
    digest = hashlib.sha256(body).hexdigest()
    result = dict(summary=info, sha256=digest, sent=False)
    if args.out:
        result["path"] = _new_file(args.out, [body.decode() + "\n"])
    if args.send_to or args.confirm:
        uri = urllib.parse.urlsplit(args.send_to or "")
        if (args.confirm != digest or uri.scheme != "https" or not uri.hostname or
                uri.username is not None or uri.query or uri.fragment):
            raise ValueError("Preview first. Specify the exact --confirm digest and --send-to HTTPS endpoint")
        request = urllib.request.Request(args.send_to, body, {"Content-Type": "application/json"})
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=10) as response:
            if not 200 <= response.status < 300:
                raise ValueError("Collector did not accept report")
        result["sent"] = True
    return result


def handle(args, home):
    from .cli import exclusive
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    if args.command == "error-summary":
        return _summary(args, home)
    if args.command == "recovery":
        with exclusive(home):
            return _recover(home)
    return _plugin(args, home)
