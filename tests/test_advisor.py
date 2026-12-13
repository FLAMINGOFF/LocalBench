"""Local evidence fixtures, with no model or external network dependencies."""

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from localbench import advisor, advisor_stats, cli


def measured(
    day=1,
    tps=50,
    *,
    os_version="macOS-15",
    engine="1.1",
    digest="a",
    quant="Q8_0",
    kv=None,
    seed=42,
    score=1,
    count=12,
    context=4096,
):
    model = f"Qwen3-8B-{quant}.gguf"
    identity = {
        "digest": digest * 64,
        "engine": "llama.cpp",
        "version": engine,
        "quantization": quant,
        "kv_active": kv,
        "kv_estimate_bytes": (2 if kv == "f16" else 1) << 30,
        "weights": (8 if quant == "Q8_0" else 4) << 30,
    }
    variant = {
        "backend": "gguf",
        "model": model,
        "input_tokens": 256,
        "context": context,
        "concurrency": 1,
        "output_tokens": 100,
        "kv_type": kv,
        "batch": 1,
    }
    samples, cases = [], []
    for i in range(1, count + 1):
        sample = {
            "repeat": i,
            "status": "ok",
            "digest": f"{i:064x}",
            "slot": 0,
            "calls": [
                {
                    "prompt_tokens": 256,
                    "completion_tokens": 100,
                    "cache_hits": 0,
                    "generation_source": "server",
                    "generation_tps": tps,
                    "ttft_s": 0.5,
                    "total_s": 100 / tps + 0.5,
                }
            ],
        }
        samples.append(sample)
        for j in range(count):
            cases.append(
                {
                    "repeat": i,
                    "digest": f"{j:064x}",
                    "calls": [],
                    "status": "pass" if j < count * score else "fail",
                }
            )
    row = {
        "model": model,
        "status": "complete",
        "suite": "performance",
        "errors": 0,
        "identity": identity,
        "variant": variant,
        "count": count,
        "samples": samples,
        "latency_s": {"p95": 100 / tps + 0.5},
        "metrics": {"throughput_tps": {"n": count, "mean": 100 / (100 / tps + 0.5)}},
        "telemetry": {
            "joules_per_token": 0.5,
            "sources": {"power_w": "system"},
            "energy_coverage_pct": 100,
        },
    }
    return {
        "run": "r" + str(day),
        "created": f"2026-12-{day:02d}T00:00:00Z",
        "version": "0.6.0",
        "backend": "gguf",
        "synthetic": False,
        "status": "complete",
        "device": {"chip": "Apple M4", "physical": 32 << 30, "os": os_version},
        "settings": {"repeat": count, "context": context, "seed": seed, "warmup": 1},
        "rows": [
            row,
            dict(row, samples=cases, count=len(cases), metrics={}, suite="code"),
        ],
    }


class AdvisorTests(unittest.TestCase):
    def test_sign_test_ignores_ties_and_corrects_multiplicity(self):
        result = advisor_stats.paired({1: 2, 2: 3, 3: 4}, {3: 3, 2: 2, 1: 2})
        self.assertAlmostEqual(result["p"], 0.5)
        self.assertEqual((result["ties"], result["negative"]), (1, 2))
        self.assertIsNone(advisor_stats.paired({1: 2}, {3: 3}))
        self.assertIsNone(advisor_stats._sign_p(1, 0))
        self.assertAlmostEqual(advisor_stats._sign_p(6, 0), 2 / 64)
        self.assertAlmostEqual(advisor_stats._sign_p(5000, 5000), 1.0)
        rows = [
            {
                "metric": "generation_tps",
                "delta_pct": -20,
                "positive": 0,
                "negative": 6,
                "p": p,
            }
            for p in (0.03125, 0.8)
        ]
        advisor_stats.adjust(rows)
        self.assertEqual(rows[0]["adjusted_p"], 0.0625)
        self.assertTrue(rows[0]["watch"])
        self.assertFalse(rows[0]["regression"])

    def test_time_machine_changes_one_axis_only(self):
        base = measured()
        for axis, kwargs in (
            ("framework", {"engine": "1.2"}),
            ("os", {"os_version": "macOS-26"}),
            ("model", {"digest": "b"}),
        ):
            other = measured(2, 40, score=0.25, **kwargs)
            result = advisor.analyze([other, base])
            fall = {r["metric"]: r for r in result["timeline"]}
            self.assertEqual({r["axis"] for r in result["timeline"]}, {axis})
            self.assertEqual(
                fall["accuracy"]["pairs"], 12
            )  # 144 samples, only 12 independent cases
            self.assertTrue(fall["accuracy"]["regression"])
            self.assertTrue(fall["generation_tps"]["regression"])
            self.assertAlmostEqual(fall["generation_tps"]["delta_pct"], -20)
            self.assertEqual(fall["generation_tps"]["from_run"], "r1")
            self.assertFalse(fall["ttft_s"]["regression"])
        for other in (
            measured(2, 40, os_version="macOS-26", engine="1.2"),
            measured(2, 40, engine="1.2", context=8192),
            measured(2, 40, engine="1.2", seed=1),
        ):
            self.assertEqual(advisor.analyze([base, other])["timeline"], [])

    def test_timing_requires_matching_lengths_sources_prompts_and_hardware(self):
        for field, value in (
            ("completion_tokens", 10),
            ("cache_hits", 32),
            ("generation_source", "estimated"),
            ("prompt_tokens", None),
            ("truncated", True),
        ):
            other = measured(2, 10, engine="1.2")
            other["rows"][0]["samples"][0]["calls"][0][field] = value
            self.assertEqual(
                {r["metric"] for r in advisor.analyze([measured(), other])["timeline"]},
                {"accuracy"},
            )
        for key, value in (("physical", 16 << 30), ("chip", "Apple M5")):
            other = measured(2, 10, engine="1.2")
            other["device"][key] = value
            self.assertFalse(advisor.analyze([measured(), other])["timeline"])
        other = measured(2, 10, engine="1.2")
        other["rows"][0]["samples"][0]["digest"] = "c" * 64
        self.assertEqual(
            {r["metric"] for r in advisor.analyze([measured(), other])["timeline"]},
            {"accuracy"},
        )

    def test_usage_only_backend_drives_sweep_without_decode_claims(self):
        first = measured(context=2048)
        second = measured(context=4096)
        first["rows"].extend(second["rows"])
        for row in first["rows"][::2]:
            for sample in row["samples"]:
                sample["calls"][0]["generation_source"] = "estimated"
            signature, metrics = advisor_stats.units(row, 12)
            self.assertTrue(signature)
            self.assertFalse(metrics)
        self.assertEqual(advisor.analyze([first])["choices"][0]["value"], 4096)
        for sample in first["rows"][0]["samples"]:
            sample["calls"][0]["generation_source"] = "synthetic"
        self.assertFalse(advisor.analyze([first])["choices"])

    def test_quantization_and_kv_use_matching_rows(self):
        for axis, base, target in (
            (
                "quantization",
                measured(),
                measured(2, 70, score=0.5, quant="Q4_K_M", digest="b"),
            ),
            ("kv", measured(kv="f16"), measured(2, 70, score=0.5, kv="q8_0")),
        ):
            base["rows"] += target["rows"]
            result = advisor.analyze([base], need="coding")
            tests = {r["metric"]: r for r in result["tradeoffs"]}
            self.assertEqual({r["axis"] for r in result["tradeoffs"]}, {axis})
            self.assertEqual(tests["accuracy"]["difference"], -0.5)
            self.assertAlmostEqual(tests["generation_tps"]["delta_pct"], 40)
            self.assertGreater(tests["generation_tps"]["saved_gib"], 0)
            self.assertEqual(
                [item["recommended"] for item in result["models"]], [True, False]
            )
            self.assertFalse(advisor.analyze([base], need="chat")["models"])
            self.assertFalse(result["timeline"])
        bad = measured(kv="f16")
        other = measured(2, kv="q8_0")
        other["rows"][0]["identity"]["kv_active"] = "f16"
        bad["rows"] += other["rows"]
        self.assertFalse(advisor.analyze([bad])["tradeoffs"])

    def test_costs_measured_and_scenario(self):
        baseline = measured()
        cost = advisor.analyze(
            [baseline], tokens_per_day=1e6, purchase=365, electricity=0.36
        )["costs"]
        self.assertAlmostEqual(cost["local"]["per_million"], 0.025)
        self.assertAlmostEqual(cost["api"]["per_million"], 5)
        self.assertAlmostEqual(cost["local"]["monthly"] * 12, cost["local"]["annual"])
        self.assertAlmostEqual(cost["break_even_days"], 365 / 4.975)
        self.assertEqual(cost["tokens_per_joule"], 2)
        baseline["rows"][0]["telemetry"]["energy_coverage_pct"] = 99
        self.assertIsNone(advisor.analyze([baseline])["costs"]["local"])
        self.assertIsNone(
            advisor.analyze([], watts=40, tps=50, api_output=0, api_input=0)["costs"][
                "break_even_days"
            ]
        )
        scenario = advisor.analyze([], tokens_per_day=1e8, watts=60, tps=20)["costs"]
        self.assertFalse(scenario["feasible"])
        self.assertEqual(scenario["source"], "scenario")
        self.assertIsNone(scenario["break_even_days"])
        for kwargs in (
            {"watts": 60},
            {"tps": 30},
            {"input_share": 1},
            {"purchase": -1},
            {"electricity": float("nan")},
        ):
            with self.assertRaises(ValueError):
                advisor.analyze([], **kwargs)

    def test_no_synthetic_leakage_or_partial_samples(self):
        bad = measured()
        bad["rows"][0]["status"] = "failed"
        bad["rows"][1]["unverified"] = 1
        summary = advisor.analyze([bad], need="coding")
        self.assertEqual(summary["skipped"], 2)
        self.assertFalse(summary["models"])
        self.assertIsNone(summary["costs"]["local"])
        with self.assertRaises(ValueError):
            advisor.analyze([bad, dict(measured(2), synthetic=True)])
        fixture = measured()
        for row in fixture["rows"]:
            row["raw"] = "private-answer"
            row["identity"]["template"] = "private-template"
        self.assertNotIn("private-", json.dumps(advisor.analyze([fixture])))

    def test_demo_matrix_uses_lab_history_and_latency_limit(self):
        with (
            tempfile.TemporaryDirectory() as path,
            patch.dict(os.environ, LOCALBENCH_HOME=path),
        ):

            def command(*args):
                with contextlib.redirect_stdout(io.StringIO()) as buffer:
                    self.assertEqual(cli.main([*args, "--json"]), 0)
                return json.loads(buffer.getvalue())

            args = (
                "optimize",
                "--backend",
                "demo",
                "--model",
                "demo:a",
                "--repeat",
                "1",
            )
            preview = command(*args, "--dry-run")
            self.assertEqual(preview["plan"]["rows"], 21)
            self.assertFalse((Path(path) / "lab.sqlite3").exists())
            report = command(*args)
            self.assertTrue(report["synthetic"])
            self.assertFalse(command("advisor")["runs"])
            self.assertIsNone(report["costs"]["local"])
            self.assertEqual(
                {r["axis"] for r in report["choices"]},
                {"batch", "context", "concurrency"},
            )
            self.assertTrue(
                all(
                    r["value"] == 8192
                    for r in report["choices"]
                    if r["axis"] == "context"
                )
            )
            recovered = command(
                "advisor", "--runs", report["runs"][0], "--max-p95", "5"
            )
            self.assertTrue(recovered["choices"])
            self.assertTrue(all(r["p95_s"] <= 5 for r in recovered["choices"]))
            self.assertEqual(len(command("lab-history")), 1)

    def test_weak_dataset_or_mutated_prompt_cannot_rank_models(self):
        different = measured(2, digest="b", quant="Q4_K_M")
        different["rows"][1]["samples"][0]["digest"] = "b" * 64
        result = advisor.analyze([measured(), different], need="coding")
        self.assertFalse(any(row["recommended"] for row in result["models"]))
