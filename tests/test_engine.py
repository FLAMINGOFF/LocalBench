"""Integration tests with real SQLite transactions and a virtual request clock."""

import json
import unittest
from unittest.mock import patch

from localbench import engine, planning, report, simulation
from localbench.schedule import Window, instant
from localbench.storage import Store


class Execution(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)

    def create(self, **kwargs):
        plan = planning.make_plan("demo:a", seed=72, **kwargs)
        return self.store.create(plan, plan["baseline"])

    def play(self, run, **kwargs):
        events = []
        runner = engine.Runner(self.store, run, events.append, **kwargs)
        runner.execute()
        data = self.store.data(run)
        self.assertEqual(data["events"][-len(events):], events)
        return data

    def test_workload_and_timeouts(self):
        plan = planning.make_plan("demo:a", "demo:b", preset="studio")
        load = plan["workload"]
        self.assertEqual(load["requests"], 126)
        self.assertEqual(load["long_tokens"], 4257792)
        self.assertIsNone(load["upper_seconds"])
        self.assertEqual(set(plan["deadlines"].values()), {900})
        self.assertEqual([planning.limit(v) for v in (0, None, 98.3, 5000)], [180, 900, 257, 3600])
        result = self.play(self.create(b="demo:b", preset="studio", contexts=[8192, 32768]))
        self.assertEqual(result["status"], "complete")
        updated = planning.refresh(plan, prior=self.store.calibration_history(True))
        self.assertEqual(updated["deadlines"]["131072"], 540)
        self.assertTrue(updated["workload"]["extrapolated"])
        self.assertGreater(updated["workload"]["upper_seconds"], 3600)
        self.assertEqual(updated["order"], plan["order"])
        self.assertNotEqual(updated["id"], plan["id"])

    def test_invalid_parameters(self):
        for options in (dict(b="unrelated"), dict(preset="quick", python=True),
                        dict(preset="studio", contexts=[32768, 8192]),
                        dict(preset="studio", contexts=[8192], soak_at=32768),
                        dict(thresholds={"python": 11}), dict(policy={"reserve": 4})):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.create(**options)

    def test_replay_and_explicit_review(self):
        data = self.play(self.create(b="demo:b", review=True, preset="standard", sampling="recommended"))
        self.assertEqual(data["status"], "complete")
        self.assertEqual(data["plan"]["order"], list("ABBA"))
        self.assertEqual(len(data["attempts"]), 188)
        evidence = report.build(data)
        self.assertEqual(evidence["configs"]["A"]["short"]["count"], 30)
        self.assertEqual(evidence["configs"]["A"]["zh"]["judged"], 20)
        seeds = [r["options"]["seed"] for r in data["attempts"] if r["case"] == "zh-01"]
        self.assertEqual(seeds, [72, 73, 74] * 2)
        self.assertEqual(report.build(json.loads(json.dumps(data))), evidence)

    def test_t05_truncation_prevents_soak_but_not_answer_scoring(self):
        data = self.play(self.create(preset="studio", contexts=[32768], fault="truncate"))
        result = report.build(data)["configs"]["A"]
        self.assertEqual(result["retrieval"]["32768"]["status"], "unverified")
        self.assertEqual(result["soak"]["status"], "untested")
        self.assertFalse(any(r["phase"] == "soak" for r in data["attempts"]))
        self.assertEqual(sum(r["phase"] == "retrieval" and r["status"] == "pass"
                             for r in data["attempts"]), 9)

    def test_t07_pressure_release_and_unknown_ownership(self):
        for fault, status, n in [("critical", "stopped", 1), ("leak", "locked", 7),
                                 ("over-budget", "blocked", 0)]:
            data = self.play(self.create(b="demo:b", fault=fault))
            self.assertEqual(data["status"], status, data["reason"])
            self.assertEqual(len(data["attempts"]), n)
            if fault == "critical":
                alarm = next(e for e in data["events"] if e["event"] == "resource_emergency")
                self.assertIn("released", [e["event"] for e in data["events"]])
                self.assertLessEqual(alarm["ns"], 200_000_000)
        run = self.create()
        self.store.resource(run, {"kind": "mlx", "pid": 123, "token": "old"})
        with patch.object(engine.adapters, "recover", return_value=False):
            self.assertEqual(self.play(run)["status"], "locked")
        self.assertEqual(len(self.store.outstanding()), 1)

    def test_warning_stops_new_work_only(self):
        run = self.create()
        def notify(e):
            if e["event"] == "first_text":
                runner.pressure("warning", "pressure")
        runner = engine.Runner(self.store, run, notify)
        self.assertEqual(runner.execute(), "paused")
        results = self.store.data(run)["attempts"]
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]["normal"])

    def test_t09_window_clock_and_deadline(self):
        zone = "Australia/Melbourne"
        autumn = "2026-04-05T02:30"
        self.assertEqual(instant(autumn + "+10:00", zone) - instant(autumn, zone), 3600)
        with self.assertRaises(ValueError):
            instant("2026-10-04T02:30", zone)
        w = Window.parse(zone, "2026-12-15T22:00", "2026-12-16T07:00", "test")
        self.assertEqual(w.end - w.start, 9 * 3600)
        self.assertEqual(w.timeout(w.end - 5, 900), 65)
        self.assertEqual(w.timeout(w.end - 5, 12), 12)
        self.assertTrue(self.store.claim(w.id))
        self.assertFalse(self.store.claim(w.id))
        late = self.play(self.create(), clock=simulation.Clock(w.end + 1), window=w)
        self.assertEqual(late["status"], "expired")
        self.assertFalse(late["attempts"])
        short = self.play(self.create(), clock=simulation.Clock(w.end - 10), window=w)
        self.assertEqual(short["status"], "paused")
        self.assertFalse(short["attempts"])
        ontime = self.play(self.create(), clock=simulation.Clock(w.start), window=w)
        self.assertEqual(ontime["status"], "complete")

    def test_t09_sleep_during_request_observes_wall_deadline(self):
        window = Window("UTC", 0, 1200, "id")
        clock = simulation.Clock()
        def sleep(e):
            if e["event"] == "thinking":
                clock.epoch = window.end + 61
        run = self.create()
        runner = engine.Runner(self.store, run, sleep, window=window, clock=clock)
        self.assertEqual(runner.execute(), "paused")
        self.assertEqual([a["status"] for a in self.store.data(run)["attempts"]], ["incomplete"])

    def pause_at(self, run, case, event="result"):
        def pause(e):
            if e.get("case") == case and e["event"] == event:
                runner.interrupt("paused", "模拟中断")
        runner = engine.Runner(self.store, run, pause)
        self.assertEqual(runner.execute(), "paused")

    def test_t10_short_restart_separate_session(self):
        run = self.create()
        self.pause_at(run, "short-02")
        data = self.play(run)
        self.assertEqual(data["status"], "complete", data["reason"])
        short = [r for r in data["attempts"] if r["phase"] == "short"]
        self.assertEqual([r["round"] for r in short], [1, 1] + [101] * 5)
        self.assertEqual(report.build(data)["configs"]["A"]["short"]["count"], 5)
        self.assertEqual(len({r["session"] for r in short}), 2)

    def test_t10_quality_no_resampling(self):
        run = self.create(preset="standard")
        self.pause_at(run, "zh-04", event="first_text")
        data = self.play(run)
        self.assertEqual(data["status"], "incomplete")
        rows = [r for r in data["attempts"] if r["phase"] == "zh"]
        self.assertEqual(len(rows), 20)
        self.assertEqual(report.build(data)["configs"]["A"]["zh"]["judged"], 19)

    def test_t10_soak_restart_without_splicing(self):
        run = self.create(preset="studio", contexts=[8192, 32768])
        self.pause_at(run, "soak-000003")
        data = self.play(run)
        self.assertEqual(data["status"], "complete")
        self.assertEqual(sum(r["phase"] == "soak" for r in data["attempts"]), 48)
        result = report.build(data)["configs"]["A"]["soak"]
        self.assertEqual((result["status"], result["completed"]), ("pass", 45))

    def test_drift_pauses_before_first_dispatch(self):
        with patch.object(planning, "changes", return_value=["A.engine"]):
            data = self.play(self.create())
        self.assertEqual(data["status"], "paused")
        self.assertFalse(data["attempts"])
        self.assertIn("A.engine", data["reason"])
