"""Replays for T01, T02, T07 and §08. No allocations at the fixture sizes."""

import json
import threading
import unittest
from unittest.mock import patch

from localbench import capacity
from localbench.capacity import GIB, Monitor, kv_bytes, preflight, summarize


def machine():
    return dict(physical=512 * GIB, available=470 * GIB, stable=True, pressure="normal",
                wired_limit=384 * GIB, metal=384 * GIB, swap=0)


def model(**changes):
    d = dict(weights=400 * GIB,
             kv=dict(layout="gqa", layers=32, heads=8, head_dim=128, bytes=2, verified=True),
             read_buffer=GIB, conversion=0, workspace_prefill=15 * GIB,
             workspace_decode=4 * GIB, overhead=GIB, gpu=420 * GIB, wired_required=False)
    d.update(changes)
    return d


class Planning(unittest.TestCase):
    def test_t01_independent_limits(self):
        risk = preflight(model(), 32768, machine(), {})
        self.assertEqual(risk["budget"], 438 * GIB)
        self.assertEqual(risk["peak"], 420 * GIB)
        self.assertEqual(risk["level"], "high")
        self.assertFalse(risk["calibration_allowed"])
        self.assertEqual(risk["margin"], 18 * GIB)
        self.assertIn("Metal", risk["reasons"][0])
        required = model(wired_required=True, wired=420 * GIB)
        block = preflight(required, 32768, machine(), {})
        self.assertEqual(block["level"], "blocked")
        self.assertIn("36.00 GiB", block["reasons"][0])
        hypothetical = model(weights=round(465.7 * GIB), kv={}, workspace_prefill=None,
                             workspace_decode=None, overhead=None, read_buffer=None)
        known = preflight(hypothetical, 8192, machine(), {})
        self.assertEqual(known["level"], "blocked")
        self.assertIn("27.70 GiB", known["reasons"][0])
        self.assertIsNone(known["peak"])

    def test_phase_max_and_optional_wiring(self):
        config = model(weights=200 * GIB, conversion=180 * GIB, gpu=250 * GIB,
                       wired=410 * GIB, wired_required=False)
        result = preflight(config, 8192, machine(), {})
        self.assertEqual(result["level"], "ok")
        self.assertEqual(result["peak"], 381 * GIB)
        self.assertEqual(result["phases"]["decode"], 206 * GIB)
        config["gpu"] = 350 * GIB
        self.assertEqual(preflight(config, 8192, machine(), {})["level"], "near")
        config.update(wired_required=True, wired=300 * GIB, mlx_wired_limit=250 * GIB)
        self.assertEqual(preflight(config, 8192, machine(), {})["level"], "blocked")

    def test_t02_layout_evidence_matters(self):
        kv = dict(layout="mla", layers=47, kv_lora_rank=512, qk_rope_head_dim=64,
                  bytes=2, verified=True)
        self.assertAlmostEqual(kv_bytes(kv, 32768) / GIB, 1.65, places=2)
        self.assertEqual(kv_bytes({**kv, "layers": 61}, 1), 70272)
        self.assertEqual(kv_bytes(model()["kv"], 131072), 16 * GIB)
        config = model(name="GLM", weights=120 * GIB, gpu=200 * GIB, kv=kv)
        self.assertEqual(preflight(config, 131072, machine(), {})["level"], "ok")
        kv["layout"] = "unknown"
        result = preflight(config, 131072, machine(), {})
        self.assertEqual(result["level"], "high")
        self.assertIsNone(result["kv_bytes"])
        self.assertFalse(result["calibration_allowed"])
        small = preflight(config, 8192, machine(), {})
        self.assertTrue(small["calibration_allowed"])
        next_tier = preflight(config, 32768, machine(), {"calibrated_context": 8192})
        self.assertTrue(next_tier["calibration_allowed"])

    def test_mixed_window_and_group_scales(self):
        fp = dict(layout="mha", heads=1, head_dim=32, layers=2, bytes=2, window=100)
        q = dict(layout="gqa", heads=2, head_dim=32, layers=1, bits=4, group_size=32, scale_bytes=4)
        self.assertEqual(kv_bytes({"parts": [fp, q]}, 1000), 25600 + 80000)
        self.assertIsNone(kv_bytes({"parts": [fp, {}]}, 1000))

    def test_unknowns_and_hard_failures(self):
        missing = model(weights=50 * GIB, gpu=None, overhead=None)
        result = preflight(missing, 8192, machine(), {})
        self.assertEqual(result["level"], "high")
        self.assertIsNone(result["margin"])
        self.assertTrue(result["calibration_allowed"])
        pressure = {**machine(), "pressure": "warning"}
        self.assertFalse(preflight(missing, 8192, pressure, {})["calibration_allowed"])
        self.assertEqual(preflight({**missing, "errors": ["缺分片"]}, 8192, machine(), {})["level"], "blocked")
        limited = preflight({**missing, "max_context": 128000}, 131072, machine(), {})
        self.assertFalse(limited["applicable"])
        self.assertEqual(limited["level"], "blocked")

    def test_decimal_cutoff(self):
        m = {**machine(), "metal": 100 * GIB}
        self.assertEqual(preflight(model(weights=GIB, gpu=90 * GIB), 8192, m, {})["level"], "near")
        self.assertEqual(preflight(model(weights=GIB, gpu=90 * GIB - 1), 8192, m, {})["level"], "ok")

    def test_device_baseline(self):
        snapshot = capacity.baseline(0)
        self.assertGreater(snapshot["physical"], 0)
        self.assertGreater(snapshot["disk_free"], 0)
        self.assertFalse(snapshot["stable"])
        json.dumps(snapshot)


class Protection(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.monitor = Monitor({}, machine(), lambda level, reason: self.events.append(level),
                               lambda row: self.events.append("logged"))

    def test_t07_first_low_reading_cancels_before_logging(self):
        self.monitor.observe({"available": 100 * GIB}, 0)
        self.monitor.observe({"available": 6 * GIB}, .2)
        self.assertEqual(self.events, ["logged", "emergency", "logged"])
        self.monitor.observe({"available": 5 * GIB}, .4)
        self.assertEqual(self.events.count("emergency"), 1)

    def test_t07_pressure_callback(self):
        self.monitor._pressure("warning")
        self.monitor._pressure("critical")
        self.assertEqual(self.events, ["warning", "logged", "emergency", "logged"])

    def test_warning_requires_continuous_low_value(self):
        for i in range(26):
            self.monitor.observe({"available": (17 if i == 4 else 9) * GIB}, i / 5)
        self.assertNotIn("warning", self.events)
        self.monitor.observe({"available": 9 * GIB}, 6)
        self.assertIn("warning", self.events)

    def test_swap_warning_and_gap(self):
        for i in range(26):
            self.monitor.observe({"available": 200 * GIB, "swap": 8 * GIB}, i / 5)
        self.assertIn("warning", self.events)
        self.monitor.observe({}, 10)
        self.assertNotIn("gap", self.events)
        self.monitor.observe({}, 10.2)
        self.assertIn("gap", self.events)

    def test_background_thread_stops_cleanly(self):
        stop = threading.Event()
        monitor = Monitor({}, machine(), lambda *args: stop.set(), lambda row: None)
        with patch.object(capacity, "sample", return_value={"pressure": "critical"}):
            monitor.start()
            try:
                self.assertTrue(stop.wait(2))
            finally:
                monitor.stop()
        self.assertFalse(any(t.is_alive() for t in monitor._threads))


class Evidence(unittest.TestCase):
    def test_virtual_sampling_period_is_explicit(self):
        rows = [dict(ns=t * 10**9, phase="soak", available=42, period_s=20) for t in (0, 20, 60)]
        summary = summarize(rows)
        self.assertEqual(summary["gaps"], 1)
        self.assertEqual(summary["max_gap_s"], 40)
        self.assertEqual(summary["sessions"][0]["period_s"], 20)

    def test_each_tier_uses_its_own_baseline(self):
        rows = []
        for n, available, peak in ((8192, 470, 100), (32768, 420, 112)):
            rows.extend([
                dict(phase="baseline", ns=n, session="same", physical=512 * GIB, available=available * GIB),
                dict(phase="retrieval", ns=n + 1, session="same", context=n,
                     physical=512 * GIB, available=(available - peak) * GIB),
            ])
        summary = summarize(rows)
        self.assertEqual(summary["peak_delta"], 112 * GIB)
        growth = summary["memory_growth"][0]
        self.assertEqual(growth["bytes_per_token"], 524288)
        self.assertEqual(growth["projected_peak"]["131072"], 160 * GIB)
        small = model(weights=GIB, gpu=GIB)
        policy = {"observed_peaks": growth["by_context"]}
        limited = {**machine(), "available": 178 * GIB}
        self.assertEqual(preflight(small, 131072, limited, policy)["level"], "high")
        self.assertEqual(preflight(small, 65536, limited, policy)["level"], "ok")
        small["kv"]["layout"] = "unknown"
        self.assertEqual(preflight(small, 65536, limited, policy)["level"], "high")

    def test_phase_delta_growth_and_recovery(self):
        rows = [dict(phase="baseline", ns=0, **machine())]
        for i in range(4):
            rows.append(dict(session=None, phase="soak", ns=(1 + i * 60) * 10**9,
                             physical=512 * GIB, available=(400 - i) * GIB,
                             swap=i * GIB // 2, pressure="warning" if i == 2 else "normal"))
        for r in rows:
            r["session"] = "a"
        stats = summarize(rows)
        self.assertEqual(stats["phase_deltas"]["soak"], 73 * GIB)
        self.assertEqual(stats["swap_growth"], int(1.5 * GIB))
        self.assertTrue(stats["sustained_growth"])
        self.assertEqual(stats["gaps"], 3)
        self.assertEqual(stats["missing"]["wired"], 4)
        self.assertEqual([r["pressure"] for r in stats["pressure_events"]], ["warning", "normal"])
        self.assertIsNone(summarize(rows[:-1])["sustained_growth"])
        rows[2]["swap"] = 0
        self.assertFalse(summarize(rows)["sustained_growth"])

    def test_session_clocks_do_not_mix(self):
        rows = [
            dict(phase="baseline", ns=0, session="a", physical=100, available=70),
            dict(phase="load", ns=10, session="a", physical=100, available=60),
            dict(phase="baseline", ns=0, session="b", physical=100, available=40),
            dict(phase="load", ns=10, session="b", physical=100, available=20),
        ]
        self.assertEqual(summarize(rows)["peak_delta"], 20)
        self.assertIsNone(summarize([])["peak_delta"])
        self.assertIsNone(summarize(rows[1:2])["peak_delta"])
        self.assertIsNone(summarize([])["sustained_growth"])


if __name__ == "__main__":
    unittest.main()
