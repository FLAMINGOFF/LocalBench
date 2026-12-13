"""Durable LocalBench journal. Only the orchestrator thread owns a Store."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import uuid
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run TEXT PRIMARY KEY, parent TEXT REFERENCES runs, created TEXT NOT NULL,
    status TEXT NOT NULL, reason TEXT NOT NULL, preset TEXT, synthetic INTEGER NOT NULL,
    retain_raw INTEGER NOT NULL, plan TEXT NOT NULL, plan_digest TEXT NOT NULL,
    device TEXT NOT NULL, schedule TEXT
);
CREATE INDEX IF NOT EXISTS runs_calibration ON runs(synthetic, status, created);
CREATE TABLE IF NOT EXISTS configs (
    run TEXT REFERENCES runs, config TEXT NOT NULL, payload TEXT NOT NULL,
    PRIMARY KEY (run, config)
);
CREATE TABLE IF NOT EXISTS suites (
    digest TEXT PRIMARY KEY, suite TEXT NOT NULL, version TEXT, license TEXT, grader TEXT
);
CREATE TABLE IF NOT EXISTS cases (
    suite_digest TEXT REFERENCES suites, case_id TEXT NOT NULL, digest TEXT NOT NULL,
    payload TEXT NOT NULL, PRIMARY KEY (suite_digest, case_id)
);
CREATE TABLE IF NOT EXISTS run_suites (
    run TEXT REFERENCES runs, suite_digest TEXT REFERENCES suites, seed TEXT,
    PRIMARY KEY (run, suite_digest)
);
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY, run TEXT NOT NULL, config TEXT NOT NULL,
    phase TEXT NOT NULL, context INTEGER NOT NULL, case_id TEXT NOT NULL,
    round INTEGER NOT NULL, session TEXT NOT NULL, status TEXT NOT NULL, payload TEXT NOT NULL,
    FOREIGN KEY (run, config) REFERENCES configs,
    UNIQUE (run, config, phase, context, case_id, round)
);
CREATE TABLE IF NOT EXISTS events (
    run TEXT REFERENCES runs, seq INTEGER NOT NULL, session TEXT, ns INTEGER,
    event TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY (run, seq)
);
CREATE TABLE IF NOT EXISTS samples (
    id INTEGER PRIMARY KEY, run TEXT REFERENCES runs, payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS samples_run ON samples(run);
CREATE TABLE IF NOT EXISTS resources (
    id INTEGER PRIMARY KEY, run TEXT REFERENCES runs, released INTEGER NOT NULL DEFAULT 0,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS claims (
    schedule_id TEXT PRIMARY KEY, claimed TEXT NOT NULL
);
PRAGMA user_version = 1;
"""

_IDENTITY = ("config", "phase", "context", "case", "round")
# Free-form model data is restricted to attempt.raw, after explicit opt-in.
# In particular, events are safe to forward to a JSONL consumer as returned.
_PRIVATE = frozenset({
    "raw", "raw_text", "prompt", "answer", "candidate", "source_code", "code",
    "output_text", "response", "text", "thinking", "api_key", "environment", "env",
    "expected", "candidate_code", "completion", "messages", "input_text",
})


def _metadata(value):
    if isinstance(value, dict):
        return {k: _metadata(v) for k, v in value.items() if k not in _PRIVATE}
    if isinstance(value, (tuple, list)):
        return [_metadata(v) for v in value]
    return value


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _now():
    return datetime.now(timezone.utc).isoformat()


class Store:
    """Serialize writes before dispatch and make the final score and event indivisible."""

    def __init__(self, path: Path):
        path = Path(path).expanduser()
        memory = str(path) == ":memory:"
        if not memory:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            # Set permissions before SQLite creates the WAL and shared memory files.
            os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))
        self.db = sqlite3.connect(path, isolation_level=None, timeout=10)
        self.db.row_factory = sqlite3.Row
        try:
            self._configure(memory)
        except BaseException:
            self.close()
            raise

    def _configure(self, memory):
        if self.db.execute("PRAGMA user_version").fetchone()[0] not in (0, 1):
            raise RuntimeError("LocalBench 数据库版本不受支持")
        self.db.execute("PRAGMA trusted_schema=OFF")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("PRAGMA fullfsync=ON")
        # fullfsync requests F_FULLFSYNC on macOS. Other systems accept the
        # pragma but only provide their platform's normal synchronous writes.
        required = dict(journal_mode="memory" if memory else "wal",
                        synchronous=2, fullfsync=1, foreign_keys=1)
        for key, value in required.items():
            if self.db.execute(f"PRAGMA {key}").fetchone()[0] != value:
                raise RuntimeError(f"SQLite 持久化设置未生效：{key}")
        self.db.executescript("BEGIN IMMEDIATE;\n" + _SCHEMA + "COMMIT;")

    def close(self):
        self.db.close()

    @contextmanager
    def _transaction(self, *, write=True):
        # Take the writer lock before checking attempt state or allocating a
        # sequence number. Readers get a consistent snapshot across tables.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield

    def create(self, plan: dict, device: dict, parent=None, schedule=None) -> str:
        run = uuid.uuid4().hex
        snapshot = _json(_metadata(plan))
        with self._transaction():
            self.db.execute(
                """INSERT INTO runs (run, parent, created, status, reason, preset, synthetic,
                   retain_raw, plan, plan_digest, device, schedule)
                   VALUES (?, ?, ?, 'created', '', ?, ?, ?, ?, ?, ?, ?)""",
                (run, parent, _now(), plan.get("preset"), bool(plan.get("synthetic")),
                 plan.get("retain_raw") is True, snapshot, _digest(snapshot),
                 _json(_metadata(device)), _json(_metadata(schedule))),
            )
            for name, config in plan.get("configs", {}).items():
                self.db.execute("INSERT INTO configs VALUES (?, ?, ?)",
                                (run, name, _json(_metadata(config))))
            groups = defaultdict(list)
            for case in _metadata(plan.get("catalog", [])):
                groups[case["suite"]].append(case)
            # Content addressing protects historical case definitions even
            # when an author forgets to increment a human-readable version.
            for suite, cases in groups.items():
                digest = _digest(json.dumps(cases, sort_keys=True))
                meta = cases[0]
                inserted = self.db.execute(
                    "INSERT INTO suites VALUES (?, ?, ?, ?, ?) ON CONFLICT(digest) DO NOTHING",
                    (digest, suite, meta.get("version"), meta.get("license"), meta.get("grader")),
                )
                if inserted.rowcount:
                    self.db.executemany(
                        "INSERT INTO cases VALUES (?, ?, ?, ?)",
                        [(digest, c["id"], c["digest"], _json(c)) for c in cases],
                    )
                self.db.execute("INSERT INTO run_suites VALUES (?, ?, ?)",
                                (run, digest, _json(plan.get("seed"))))
        return run

    def history(self) -> list[dict]:
        rows = self.db.execute(
            """SELECT run, parent, created, status, reason, preset, synthetic
               FROM runs ORDER BY created DESC, rowid DESC"""
        )
        return [dict(row, synthetic=bool(row["synthetic"])) for row in rows]

    @staticmethod
    def _plan(row):
        if _digest(row["plan"]) != row["plan_digest"]:
            raise ValueError("计划快照摘要不匹配")
        return json.loads(row["plan"])

    def calibration_history(self, synthetic: bool, limit: int = 10):
        """Read comparable completed runs without loading logs or memory samples."""
        if limit < 0:
            raise ValueError("历史记录数量不能为负数")
        runs = self.db.execute(
            """SELECT run, plan, plan_digest FROM runs WHERE synthetic=? AND status='complete'
               ORDER BY created DESC, rowid DESC LIMIT ?""", (synthetic, limit),
        ).fetchall()
        for run in runs:
            rows = self.db.execute("SELECT * FROM attempts WHERE run=? ORDER BY id", (run["run"],))
            attempts = []
            for row in rows:
                attempt = self._attempt(row)
                attempt.pop("raw", None)
                attempts.append(attempt)
            yield {"plan": self._plan(run), "attempts": attempts}

    def status(self, run, status, reason=""):
        changed = self.db.execute("UPDATE runs SET status=?, reason=? WHERE run=?",
                                  (status, reason, run))
        if not changed.rowcount:
            raise KeyError(run)

    def data(self, run) -> dict:
        with self._transaction(write=False):
            row = self.db.execute("SELECT * FROM runs WHERE run=?", (run,)).fetchone()
            if not row:
                raise KeyError(run)
            result = {key: row[key] for key in ("run", "parent", "created", "status", "reason")}
            result["plan"] = self._plan(row)
            for key in ("device", "schedule"):
                result[key] = json.loads(row[key])
            for table, order in (("attempts", "id"), ("events", "seq"), ("samples", "id")):
                rows = self.db.execute(f"SELECT * FROM {table} WHERE run=? ORDER BY {order}", (run,))
                result[table] = [self._attempt(item) if table == "attempts"
                                 else json.loads(item["payload"]) for item in rows]
            result["resources"] = self._resources("WHERE run=?", (run,))
            return result

    def _event(self, run, event):
        seq = self.db.execute("SELECT COALESCE(MAX(seq), 0)+1 FROM events WHERE run=?",
                              (run,)).fetchone()[0]
        value = dict(_metadata(event), run=run, seq=seq, v=2)
        self.db.execute("INSERT INTO events VALUES (?, ?, ?, ?, ?, ?)",
                        (run, seq, value.get("session"), value.get("ns"),
                         value["event"], _json(value)))
        return value

    def event(self, run, event: dict) -> dict:
        with self._transaction():
            return self._event(run, event)

    @staticmethod
    def _attempt(row):
        return dict(json.loads(row["payload"]), id=row["id"], status=row["status"])

    def _payload(self, run, attempt):
        payload = _metadata(attempt)
        payload.pop("id", None)
        if "raw" in attempt and attempt.get("status") not in (None, "pending", "dispatched"):
            row = self.db.execute("SELECT retain_raw FROM runs WHERE run=?", (run,)).fetchone()
            if row and row["retain_raw"]:
                payload["raw"] = attempt["raw"]
        return _json(payload)

    def dispatch(self, run, attempt: dict, event: dict) -> dict:
        key = tuple(attempt[k] for k in _IDENTITY)
        with self._transaction():
            row = self.db.execute(
                """INSERT INTO attempts (run, config, phase, context, case_id, round,
                   session, status, payload) VALUES (?, ?, ?, ?, ?, ?, ?, 'dispatched', ?)""",
                (run, *key, attempt["session"], self._payload(run, attempt)),
            )
            result = self._event(run, dict(event, attempt_id=row.lastrowid))
        attempt.update(id=row.lastrowid, status="dispatched")
        return result

    def finish(self, run, attempt: dict, event: dict) -> dict:
        """Commit one generation result, or the grading of a pending result."""
        with self._transaction():
            if "id" in attempt:
                row = self.db.execute("SELECT * FROM attempts WHERE run=? AND id=?",
                                      (run, attempt["id"])).fetchone()
            else:
                row = self.db.execute(
                    """SELECT * FROM attempts WHERE run=? AND config=? AND phase=? AND
                       context=? AND case_id=? AND round=?""",
                    (run, *(attempt[k] for k in _IDENTITY)),
                ).fetchone()
            if not row:
                raise KeyError("未派发的题目")
            before = self._attempt(row)
            if any(attempt[k] != before[k] for k in (*_IDENTITY, "session") if k in attempt):
                raise ValueError("派发后不能改变题号、配置、轮次或会话")
            old, new = before["status"], attempt["status"]
            if old not in ("dispatched", "pending") or new in ("dispatched", old, ""):
                raise ValueError(f"不能重复计分：{old} → {new}")
            self.db.execute("UPDATE attempts SET status=?, payload=? WHERE id=?",
                            (new, self._payload(run, before | attempt), row["id"]))
            return self._event(run, dict(event, attempt_id=row["id"]))

    def interrupt(self, run):
        """Seal ambiguous attempts. A crash never gives an answer a second chance."""
        session = f"recovery-{uuid.uuid4().hex}"
        with self._transaction():
            rows = self.db.execute(
                """SELECT * FROM attempts WHERE run=? AND status IN ('dispatched', 'pending')
                   ORDER BY id""", (run,),
            ).fetchall()
            for row in rows:
                attempt = self._attempt(row)
                if row["status"] == "pending":
                    status, reason = "incomplete", "pending_code_lost"
                else:
                    status, reason = "interrupted", "dispatched_without_commit"
                attempt.update(status=status, reason=reason)
                self.db.execute("UPDATE attempts SET status=?, payload=? WHERE id=?",
                                (status, self._payload(run, attempt), row["id"]))
                self._event(run, dict(event="recovery", session=session, ns=0,
                                      attempt_id=row["id"], status=status, reason=reason,
                                      **{k: attempt[k] for k in _IDENTITY}))

    def sample(self, run, row: dict):
        self.db.execute("INSERT INTO samples (run, payload) VALUES (?, ?)",
                        (run, _json(_metadata(row))))

    def resource(self, run, row: dict) -> int:
        payload = _metadata(row)
        if "id" in payload:
            payload.setdefault("container_id", payload.pop("id"))
        return self.db.execute("INSERT INTO resources (run, payload) VALUES (?, ?)",
                               (run, _json(payload))).lastrowid

    def _resources(self, where, args=()):
        rows = self.db.execute(f"SELECT * FROM resources {where} ORDER BY id", args)
        return [dict(json.loads(r["payload"]), run=r["run"], id=r["id"],
                     released=bool(r["released"])) for r in rows]

    def outstanding(self) -> list[dict]:
        return self._resources("WHERE released=0")

    def release(self, id: int):
        if not self.db.execute("UPDATE resources SET released=1 WHERE id=?", (id,)).rowcount:
            raise KeyError(id)

    def claim(self, schedule_id: str) -> bool:
        if not schedule_id:
            raise ValueError("缺少排程编号")
        row = self.db.execute(
            "INSERT INTO claims VALUES (?, ?) ON CONFLICT(schedule_id) DO NOTHING",
            (schedule_id, _now()),
        )
        return bool(row.rowcount)
