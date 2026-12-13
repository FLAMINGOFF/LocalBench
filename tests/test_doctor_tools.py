"""No hardware discovery, downloads or external inference needed for these checks."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from localbench import advisor, advisor_tuning, cli, community, doctor_tools
from tests.test_advisor import measured
from tests.test_insights import run as hardware_run


class DoctorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.enterContext(
            patch(
                "localbench.capacity.device",
                return_value={"chip": "Apple M4", "physical": 32 << 30},
            )
        )

    def query(self, *args):
        request = cli.arguments([*args, "--json"])
        data = doctor_tools.handle(request, self.home)
        return json.loads(json.dumps(data, allow_nan=False))

    def test_doctor_requires_real_data_and_marks_risks(self):
        self.assertEqual(self.query("performance-doctor")["findings"], [])
        report = measured()
        row = report["rows"][0]
        report["rows"][1]["telemetry"] = {}
        row["telemetry"].update(
            count=4,
            throttled=True,
            pressure_onset={"elapsed_s": 4.3},
            stats={"bandwidth_pct": {"n": 4, "mean": 93}},
        )
        row["metrics"].update(decline_pct={"mean": 13}, stream_gap_p95_s={"mean": 0.67})
        row["latency_s"] = {"p50": 2, "p95": 5, "n": 25}
        report["curves"] = [
            {"kind": "concurrency", "knee": 4, "model": "test"},
            {
                "kind": "context",
                "metric": "generation_tps",
                "model": "test",
                "points": [
                    {"x": 2048, "y": 23, "error_rate": 0},
                    {"x": 8192, "y": 12, "error_rate": 0},
                ],
            },
        ]
        row["raw"] = "private-answer"
        with patch.object(advisor, "_history", return_value=[report]):
            result = self.query("performance-doctor", "--language", "en")
            self.assertEqual(result["monitored"], 1)
            self.assertEqual(
                {x["code"] for x in result["findings"]},
                {
                    "noise",
                    "pressure",
                    "bandwidth",
                    "thermal",
                    "decline",
                    "stream",
                    "knee",
                    "context",
                },
            )
            self.assertNotIn("private-", str(result))
            report["synthetic"] = True
            with self.assertRaises(ValueError):
                self.query("performance-doctor")

    def test_projected_weights_and_kv_have_auditable_inputs(self):
        example = self.query(
            "simulate", "--memory", "64", "--size", "8", "--bits", "8"
        )["projection"]
        self.assertEqual(example["cache_gib"], 1)
        self.assertAlmostEqual(example["weights_gib"], 8e9 / (1 << 30))
        self.assertAlmostEqual(
            example["future_margin_gib"],
            example["margin_gib"] - 0.25 * example["weights_gib"],
        )
        edited = self.query(
            "simulate", "--weights-gib", "11", "--kv", "q4_0", "--slots", "2"
        )["projection"]
        self.assertEqual(edited["weights_gib"], 11)
        self.assertAlmostEqual(edited["cache_gib"], 2 * 18 / 64)
        for field, bad in (
            ("growth", "nan"),
            ("workspace", "-1"),
            ("memory", "1"),
            ("slots", "17"),
            ("size", "0"),
        ):
            with self.assertRaises(ValueError):
                self.query("simulate", "--" + field, bad)

    def test_matrix_keeps_measured_configurations_separate(self):
        with patch.object(advisor, "_history", return_value=[measured()]):
            result = self.query("compatibility", "--contexts", "8192,2048")
            self.assertEqual(result["contexts"], [2048, 8192])
            self.assertEqual(len(result["matrix"]), 20)
            self.assertEqual(len(result["support"]), 4)
            self.assertEqual(result["matrix"][0]["cells"][0]["color"], "green")
            self.assertEqual(result["matrix"][-1]["cells"][-1]["color"], "red")
            self.assertEqual(result["observed"][0]["run"], "r1")
            self.assertNotIn("tps", json.dumps(result["matrix"]))
            self.assertFalse(self.query("compatibility", "--memory", "48")["observed"])
            self.assertFalse(
                self.query("compatibility", "--runtime", "mlx")["observed"]
            )

    def test_shopping_compares_same_evidence_and_checks_budget(self):
        flags = [
            "shopping",
            "--offer",
            "M4 Max,64,3000",
            "--offer",
            "M4 Pro,48,1800",
            "--runtime",
            "mlx",
            "--need",
            "coding",
            "--model",
            "qwen3-32b-4bit",
            "--budget",
            "3500",
        ]
        a, b = hardware_run(1, 60), hardware_run(2, 45, "Apple M4 Pro")
        b["device"]["physical"] = 48 << 30
        with patch.object(advisor, "_history", return_value=[a, b]):
            result = self.query(*flags)
            self.assertEqual(result["price_source"], "user")
            self.assertEqual(result["offers"][1]["margin_delta_gib"], -12)
            self.assertTrue(result["offers"][1]["recommended"])
            self.assertEqual(len(result["comparisons"]), 2)
            self.assertEqual(result["comparisons"][1]["speed_pct"], -25)
            self.assertTrue(result["comparisons"][1]["best_value"])
            b["rows"][0]["identity"]["digest"] = "b" * 64
            self.assertFalse(self.query(*flags)["comparisons"])
        result = self.query(*flags[:-1], "1500", "--watts", "40", "--tps", "20")
        self.assertFalse(any(o["recommended"] for o in result["offers"]))
        self.assertGreater(result["offers"][0]["scenario_break_even_days"], 1)
        with self.assertRaises(ValueError):
            self.query(*flags, "--offer", "M1,48,inf")

    def test_tuning_goals_require_evidence_and_validate_repeats(self):
        report = measured()
        second = measured(context=8192, score=0.5)
        report["rows"].extend(second["rows"])
        self.assertEqual(
            advisor.analyze([report], goal="context")["recommendations"][0]["context"],
            8192,
        )
        self.assertEqual(
            advisor.analyze([report], goal="quality", need="coding")["recommendations"][
                0
            ]["score"],
            1,
        )

        def experiment(speed, digest="a", run=2):
            return measured(run, speed, digest=digest)

        for speed, digest, run, reason in [
            (49, "a", 2, "stable"),
            (39, "a", 2, "degraded"),
            (49, "b", 2, "incompatible"),
            (49, "a", 1, "incompatible"),
        ]:
            with patch(
                "localbench.lab_cli.dispatch",
                return_value=experiment(speed, digest, run),
            ):
                check = advisor_tuning.retest(
                    report, 0, self.home, "Qwen3-8B-Q8_0.gguf", None, "balanced"
                )
                self.assertEqual(check["reason"], reason)
                self.assertEqual(check["verified"], reason == "stable")

    def test_real_duplicate_configuration_is_not_a_sweep(self):
        report = measured()
        report["rows"].extend(report["rows"].copy())
        self.assertFalse(advisor.analyze([report])["recommendations"])

    def test_peer_diagnostics_require_distinct_matching_evidence(self):
        report = hardware_run(1, 20)
        peers = [community.measurement(hardware_run(i, 40 + i), 0) for i in (2, 3, 4)]

        def check(entries):
            with (
                patch.object(advisor, "_history", return_value=[report]),
                patch(
                    "localbench.insights._reviewed",
                    return_value=[{"entry": e} for e in entries],
                ),
            ):
                return self.query("performance-doctor")

        self.assertFalse(check([peers[0]] * 4)["findings"])
        self.assertFalse(check(peers[:2])["findings"])
        result = check(peers)
        self.assertEqual(result["peer_matches"], 1)
        self.assertEqual(result["findings"][0]["code"], "peers")
        self.assertEqual(result["findings"][0]["source"], "reviewed")

    def test_power_tuning_requires_full_single_source_coverage(self):
        from copy import deepcopy

        report = measured()
        row = deepcopy(report["rows"][0])
        row["variant"]["batch"] = 2
        for sample in row["samples"].copy():
            row["samples"].append(dict(sample, slot=1))
        row["count"] *= 2
        row["telemetry"]["joules_per_token"] = 0.25
        report["rows"].append(row)
        winner = advisor.analyze([report], goal="efficiency")["recommendations"][0]
        self.assertEqual((winner["score"], winner["width"]), (4, 2))
        row["telemetry"]["energy_coverage_pct"] = 98
        self.assertFalse(
            advisor.analyze([report], goal="efficiency")["recommendations"]
        )
        row["telemetry"]["energy_coverage_pct"] = 100
        row["telemetry"]["sources"]["power_w"] = "different meter"
        self.assertFalse(
            advisor.analyze([report], goal="efficiency")["recommendations"]
        )

    def test_demo_cli_retest_and_four_templates(self):
        request = cli.arguments(
            ["optimize", "--backend", "demo", "--model", "demo:a", "--verify"]
        )
        report = advisor.handle(request, self.home)
        check = report["verification"]
        run_id = report["runs"][0]
        self.assertNotEqual(check["run"], run_id)
        self.assertFalse(check["verified"])
        flags = [run_id, "--row", str(report["recommendations"][0]["row"])]
        for goal in advisor.GOALS:
            results = advisor.handle(
                cli.arguments(["advisor", "--runs", run_id, "--goal", goal]), self.home
            )
            self.assertEqual(bool(results["recommendations"]), goal != "efficiency")
        for runtime in doctor_tools.RUNTIMES:
            path = self.home / (runtime + ".json")
            result = self.query(
                "parameters", *flags, "--runtime", runtime, "--out", str(path)
            )
            self.assertEqual(json.loads(path.read_text()), json.loads(result["text"]))
            self.assertNotIn("demo:a", result["text"])
            self.assertTrue(result["synthetic"])
        self.assertEqual(self.query("retest", *flags, "--dry-run")["status"], "preview")
        with self.assertRaises(ValueError):
            self.query("retest", run_id, "--row", "-1")
