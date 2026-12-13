"""Observation-level gates, strict comparisons and lossless privacy boundaries."""

import copy
import json
import unittest
from unittest.mock import patch

from localbench import endpoints, lab_evidence, lab_report, telemetry
from tests.test_lab_performance import runner


class LabEvidence(unittest.TestCase):
    def test_stream_chunk_timing_excludes_metadata_and_hidden_reasoning(self):
        chunks = ["A", " ", "B", "C"]
        stream = [
            (True, {"choices": [{"delta": {"content": text}}]}) for text in chunks
        ]
        stream += [(True, {"usage": {"completion_tokens": 12345}}), (True, None)]
        with (
            patch.object(endpoints, "_events", return_value=stream),
            patch.object(
                endpoints.time, "monotonic", side_effect=[1.0, 1.0, 2.0, 5.0, 9.0]
            ),
        ):
            result = endpoints._chat_result(None, 0)
        self.assertEqual(result["stream_gap_count"], 2)
        self.assertEqual(result["stream_jitter_s"], 1)
        self.assertEqual(result["stream_gap_mean_s"], 2)
        self.assertNotIn("stream_gap_p95_s", result)
        self.assertEqual(lab_evidence.stream_gaps([0.1]), {})
        stream[0] = (True, {"choices": [{"delta": {"content": "<think>"}}]})
        with patch.object(endpoints, "_events", return_value=stream):
            result = endpoints._chat_result(None, 0)
        self.assertNotIn("stream_jitter_s", result)

    def test_tail_sample_floors(self):
        tiny = lab_evidence.percentiles(range(1, 100))
        self.assertFalse(tiny["p99_supported"])
        self.assertIsNone(tiny["p999"])
        stats = lab_evidence.percentiles(range(1, 1001))
        self.assertEqual(stats["p99"], 990)
        self.assertTrue(stats["p999_supported"])
        self.assertEqual(stats["p999"], 999)

    def test_conversation_uses_live_prior_response_without_storing_it(self):
        replies = [
            dict(text="private first reply", ttft_s=0.1, total_s=0.7),
            dict(text="private continuation", ttft_s=0.3, total_s=0.9),
        ]
        with patch.object(endpoints.Client, "chat", side_effect=replies) as chat:
            report = runner(
                ["--suite", "conversation"], backend="openai", model="local"
            ).run()
        self.assertEqual(chat.call_count, 2)
        history = chat.call_args_list[-1].args[0]
        self.assertEqual([m["role"] for m in history], ["user", "assistant", "user"])
        self.assertEqual(history[1]["content"], "private first reply")
        self.assertNotIn("private first reply", json.dumps(report))
        self.assertNotIn("private continuation", json.dumps(report))
        metrics = report["rows"][0]["metrics"]
        self.assertEqual(metrics["first_turn_ttft_s"]["mean"], 0.1)
        self.assertEqual(metrics["continued_turn_ttft_s"]["mean"], 0.3)
        self.assertIn("P99.9", lab_report.render(report, "en"))

    def test_auto_sweep_uses_bounded_widths(self):
        report = runner(
            ["--suite", "stress", "--auto-concurrency", "--concurrency", "5"]
        ).run()
        curve = report["curves"][0]
        self.assertEqual([p["x"] for p in curve["points"]], [1, 2, 4, 5])
        self.assertEqual(curve["optimal"], 5)
        self.assertIn(curve["knee"], [4, 5])
        with self.assertRaises(ValueError):
            runner(
                ["--suite", "stress", "--auto-concurrency", "--concurrencies", "1,2"]
            )

    def test_observed_unload_records_negative_movement_too(self):
        fake = runner(["--suite", "startup"], backend="gguf", model="/tmp/fixture.gguf")

        class Session:
            identity = {}

            def count(self, text):
                raise NotImplementedError

            def chat(self, *a, **k):
                return dict(
                    text="ok", prompt_tokens=6, completion_tokens=2, total_s=0.2
                )

        def start(job):
            fake.client = Session()

        with (
            patch.object(fake, "_open", side_effect=start),
            patch.object(fake, "_close"),
            patch.object(telemetry, "host_memory", side_effect=[10, 30, 34]),
        ):
            row = fake.run()["rows"][0]
        self.assertEqual(row["metrics"]["reclaimed_bytes"]["mean"], -4)
        self.assertEqual(row["metrics"]["post_unload_delta_bytes"]["mean"], 24)

    def test_calibration_and_router_counters_require_fresh_evidence(self):
        reading = dict(
            external_meter=dict(
                watts=20,
                gain=1.1,
                offset_w=-1,
                uncertainty_pct=0.1,
                scope="wall",
                calibrated_at=900,
            ),
            moe=dict(tokens=4, dispatches=[4, 3, 1, 0]),
        )
        row = dict(sources={}, limitations=[])
        telemetry._external(row, reading, 1000)
        self.assertEqual(row["external_power_w"], 21)
        self.assertEqual(row["moe_active_experts"], 2)
        self.assertEqual(row["moe_peak_share"], 0.5)
        self.assertEqual(row["moe_used_fraction"], 0.75)
        reading["moe"]["dispatches"] = [5, 1]
        row = dict(sources={}, limitations=[])
        telemetry._external(row, reading, 1000 + 366 * 86400)
        self.assertNotIn("external_power_w", row)
        self.assertNotIn("moe_active_experts", row)

    def test_pressure_event_and_endurance_evidence(self):
        points = [dict(elapsed_s=i, swap_used_bytes=0) for i in range(0, 28801, 30)]
        row = dict(
            status="complete",
            variant={"backend": "gguf"},
            windows=[dict(elapsed_s=28800, requests=3000, completion_tokens=5000)],
            telemetry=telemetry.summarize(points, interval=30),
        )
        settings = dict(duration=28800, repeat=1)
        lab_evidence.endurance(row, settings)
        self.assertTrue(row["endurance"]["verified"])
        row["telemetry"]["clock_drift_s"] = 500
        lab_evidence.endurance(row, settings)
        self.assertIn("monitor_gap", row["endurance"]["reasons"])
        points[10]["swap_used_bytes"] = 64 * 1024**2
        row["telemetry"] = telemetry.summarize(points, interval=30)
        self.assertEqual(row["telemetry"]["pressure_onset"]["elapsed_s"], 300)
        lab_evidence.endurance(row, settings)
        self.assertIn("pressure", row["endurance"]["reasons"])
        result = runner(["--suite", "soak", "--duration", "86400"]).run()
        self.assertFalse(result["rows"][0]["endurance"]["verified"])

    def test_power_pair_demands_matching_observed_tokens_and_weights(self):
        ac = runner(["--suite", "performance"]).run()
        ac["synthetic"] = False
        row = ac["rows"][0]
        row["telemetry"] = {"power_source": "ac"}
        row["identity"] = {"digest": "sha"}
        row["metrics"]["generation_tps"]["mean"] = 10
        battery = copy.deepcopy(ac)
        test = battery["rows"][0]
        test["telemetry"]["power_source"] = "battery"
        test["metrics"]["generation_tps"]["mean"] = 8
        lab_evidence.pair_power(battery, ac)
        self.assertAlmostEqual(test["power_comparison"]["generation_tps"], -20)
        test["samples"][0]["calls"][0]["prompt_tokens"] += 1
        lab_evidence.pair_power(battery, ac)
        self.assertEqual(battery["power_pair"]["matched"], 0)
        self.assertNotIn("power_comparison", test)
