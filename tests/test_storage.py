import copy
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from localbench.storage import Store


PLAN = {
    "configs": {"A": {"name": "demo:a", "digest": "weight-1"}},
    "catalog": [{"suite": "zh", "version": "1", "id": "zh-01",
                 "digest": "digest-1", "license": "example", "grader": "v1"}],
    "seed": 81, "preset": "standard", "synthetic": True,
}
ATTEMPT = dict(config="A", session="s1", case="zh-01", phase="zh", context=8192, round=1)
START = dict(event="dispatch", session="s1", ns=10)
END = dict(event="end", session="s1", ns=20)


class StorageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "private" / "localbench.db"
        self.store = Store(self.path)
        self.addCleanup(self.store.close)
        self.run_id = self.store.create(PLAN, {"chip": "synthetic"})

    def test_wal_and_snapshot_integrity(self):
        db = self.store.db
        for key, expected in (("journal_mode", "wal"), ("fullfsync", 1), ("synchronous", 2)):
            self.assertEqual(db.execute(f"PRAGMA {key}").fetchone()[0], expected)
        self.assertEqual(self.path.stat().st_mode & 0o077, 0)
        plan = copy.deepcopy(PLAN)
        plan["catalog"][0]["digest"] = "changed"
        other = self.store.create(plan, {}, parent=self.run_id, schedule={"zone": "UTC"})
        plan["configs"]["A"]["name"] = "other"
        self.assertEqual(self.store.data(self.run_id)["plan"], PLAN)
        self.assertEqual(self.store.data(other)["plan"]["configs"], PLAN["configs"])
        self.assertEqual(self.store.data(other)["schedule"], {"zone": "UTC"})
        self.assertEqual(db.execute("SELECT COUNT(*) FROM suites").fetchone()[0], 2)
        self.store.status(other, "paused", "manual")
        latest = self.store.history()[0]
        self.assertEqual(latest["parent"], self.run_id)
        self.assertEqual(latest["reason"], "manual")
        db.execute("UPDATE runs SET plan='{}' WHERE run=?", (other,))
        with self.assertRaises(ValueError):
            self.store.data(other)

    def test_event_order_and_no_rescoring(self):
        run = self.run_id
        attempt = ATTEMPT.copy()
        opened = self.store.dispatch(run, attempt, START)
        self.assertEqual(opened["attempt_id"], attempt["id"])
        self.assertEqual(attempt["status"], "dispatched")
        # Even a different session cannot resample the first answer.
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.dispatch(run, dict(ATTEMPT, session="s2"), START)
        with self.assertRaises(ValueError):
            self.store.finish(run, dict(attempt, case="zh-02", status="pass"), END)
        streamed = self.store.event(run, dict(START, event="first_text", ns=15, seq=40, v=1))
        closed = self.store.finish(run, dict(ATTEMPT, status="fail"), END)
        with self.assertRaises(ValueError):
            self.store.finish(run, dict(attempt, status="pass"), END)
        self.store.sample(run, {"ns": 10, "available": 2**38})
        data = self.store.data(run)
        self.assertEqual(data["events"], [opened, streamed, closed])
        self.assertEqual([e["seq"] for e in data["events"]], [1, 2, 3])
        self.assertTrue(all(e["run"] == run and e["v"] == 2 for e in data["events"]))
        self.assertEqual(data["attempts"][0]["status"], "fail")
        self.assertEqual(data["samples"][0]["available"], 2**38)

    def test_calibration_only_reads_complete_matching_runs_and_no_raw(self):
        self.store.status(self.run_id, "complete")
        for i, (synthetic, status) in enumerate([(True, "complete"), (False, "complete"),
                                                  (True, "paused"), (True, "incomplete")]):
            run = self.store.create(dict(PLAN, retain_raw=True, synthetic=synthetic, seed=i), {})
            item = ATTEMPT.copy()
            self.store.dispatch(run, item, START)
            self.store.finish(run, dict(item, status="pass", end_ns=20, raw="private"), END)
            self.store.status(run, status)
        queries = []
        self.store.db.set_trace_callback(queries.append)
        results = list(self.store.calibration_history(True, limit=1))
        self.assertEqual([r["plan"]["seed"] for r in results], [0])
        self.assertEqual(results[0]["attempts"][0]["end_ns"], 20)
        self.assertNotIn("private", str(results))
        self.assertEqual([r["plan"]["seed"] for r in self.store.calibration_history(False)], [1])
        self.assertFalse(any("samples" in q or "events" in q for q in queries))

    def test_pending_grading_and_recovery(self):
        run = self.run_id
        for i in (1, 2):
            item = dict(ATTEMPT, phase="python", case=f"python-{i:02}")
            self.store.dispatch(run, item, START)
            self.store.finish(run, dict(item, status="pending", end_ns=20), END)
            if i == 1:
                self.store.finish(run, dict(id=item["id"], status="pass"), {"event": "graded"})
        self.store.interrupt(run)
        data = self.store.data(run)
        self.assertEqual([a["status"] for a in data["attempts"]], ["pass", "incomplete"])
        self.assertEqual(data["attempts"][0]["end_ns"], 20)
        self.assertEqual(data["attempts"][1]["reason"], "pending_code_lost")
        self.store.interrupt(run)
        self.assertEqual(data, self.store.data(run))

    def test_t10_process_death_before_and_after_score_commit(self):
        # Kill the writer between the score UPDATE and the INSERT of its end
        # event. SQLite must roll both back. Repeat after commit for contrast.
        program = """
import os, sys
from localbench.storage import Store
store = Store(sys.argv[1])
run, when = sys.argv[2:]
attempt = dict(config="A", session="s1", case="zh-01", phase="zh", context=8192, round=1)
store.dispatch(run, attempt, dict(event="dispatch", ns=10, session="s1"))
if when == "before":
    store._event = lambda *args: os._exit(75)
store.finish(run, dict(attempt, status="pass"), dict(event="end", ns=20, session="s1"))
os._exit(76)
"""
        for when, expected, code in (("before", "interrupted", 75), ("after", "pass", 76)):
            run = self.store.create(PLAN, {})
            result = subprocess.run([sys.executable, "-c", program, str(self.path), run, when],
                                    cwd=Path(__file__).resolve().parents[1], timeout=10)
            self.assertEqual(result.returncode, code)
            self.store.interrupt(run)
            data = self.store.data(run)
            self.assertEqual([a["status"] for a in data["attempts"]], [expected])
            self.assertEqual([e["event"] for e in data["events"]],
                             ["dispatch", "recovery" if when == "before" else "end"])
            with self.assertRaises(sqlite3.IntegrityError):
                self.store.dispatch(run, dict(ATTEMPT, session="s2"), START)

    def test_claim_and_resource_identity_across_process_lifetimes(self):
        self.assertTrue(self.store.claim("melbourne/one-window"))
        res = dict(kind="ollama", token="owner", pid=os.getpid(), create_time=1234.56, port=4058)
        first = self.store.resource(self.run_id, res)
        second = self.store.resource(self.run_id, {"kind": "docker", "id": "docker-abc"})
        reader = Store(self.path)
        self.addCleanup(reader.close)
        self.assertFalse(reader.claim("melbourne/one-window"))
        self.assertEqual(reader.outstanding()[0], dict(res, id=first, run=self.run_id, released=False))
        self.assertEqual(reader.outstanding()[1]["container_id"], "docker-abc")
        reader.release(first)
        self.assertEqual([r["id"] for r in self.store.outstanding()], [second])
        self.assertTrue(self.store.data(self.run_id)["resources"][0]["released"])

    def test_t12_private_data_never_written_to_database_or_wal(self):
        run = self.run_id
        secret = "DO-NOT-STORE-84-39-20"
        attempt = dict(ATTEMPT, prompt=secret, raw=secret)
        self.store.dispatch(run, attempt, dict(START, text=secret))
        event = self.store.finish(run, dict(attempt, status="fail"),
                                  dict(END, counters={"answer": secret}))
        self.assertNotIn(secret, str(event))
        self.assertNotIn(secret, str(self.store.data(run)))
        for file in self.path.parent.iterdir():
            self.assertNotIn(secret.encode(), file.read_bytes())
        run = self.store.create(dict(PLAN, retain_raw=True), {})
        item = ATTEMPT.copy()
        self.store.dispatch(run, item, START)
        self.store.finish(run, dict(item, status="pending", raw=secret), END)
        self.assertNotIn(secret, str(self.store.data(run)))
        event = self.store.finish(run, dict(item, status="pass", raw=secret), dict(END, raw=secret))
        self.assertNotIn(secret, str(event))
        self.assertEqual(self.store.data(run)["attempts"][0]["raw"], secret)
