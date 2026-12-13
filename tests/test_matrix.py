"""Acceptance checks for planned sweeps, recovery, evidence and exports."""

import csv
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from localbench import cli, lab, lab_cli, lab_metrics, lab_plan


class MatrixTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home = Path(d.name)
        env = patch.dict(os.environ, LOCALBENCH_HOME=str(self.home))
        env.start()
        self.addCleanup(env.stop)

    def invoke(self, *args, status=0):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main([*map(str, args), "--json"])
        self.assertEqual(code, status, err.getvalue() + out.getvalue()[:500])
        return [json.loads(line) for line in (out.getvalue() or err.getvalue()).splitlines()]

    def demo(self, *args, **kwargs):
        return self.invoke("lab", "--backend", "demo", "--model", "demo:a", "--repeat", 1, *args, **kwargs)

    def test_frozen_sweep_and_knee(self):
        end = self.demo("--suite", "performance", "--suite", "stress", "--contexts", "2048,1024,2048",
                        "--concurrencies", "4,1,2", "--kv-types", "f16,q4_0", "--draft", "draft.gguf")[-1]
        self.assertEqual(end["total"], 32)
        report = self.invoke("lab-show", end["run"])[0]
        self.assertEqual({c["kind"] for c in report["curves"]}, {"context", "kv", "speculative", "concurrency"})
        self.assertEqual(sum(r["suite"] == "performance" for r in report["rows"]), 8)
        for row in report["rows"]:
            v = row["variant"]
            self.assertEqual(v["context"] - 32 - 128, v["input_tokens"])
            self.assertNotIn("telemetry", row)
        for c in report["curves"]:
            if c["kind"] == "concurrency":
                self.assertEqual([p["x"] for p in c["points"]], [1, 2, 4])
                self.assertEqual(c["knee"], 4)
        for row in report["rows"]:
            if row["variant"]["concurrency"] == 4:
                row["status"] = "failed"
        for c in lab_metrics.curves(report):
            if c["kind"] == "concurrency":
                self.assertEqual(c["knee"], 2)
                self.assertIsNone(c["points"][-1]["y"])

    def test_resume_skips_completed_rows_and_checks_dataset(self):
        source = self.home / "data.jsonl"
        original = '{"id":"one","prompt":"sum","expected":"4","rubric":"exact"}'
        source.write_text(original)
        measure = lab.Runner._measure

        def stop(runner, row, job):
            if row["suite"] == "custom":
                runner.interrupt(None, None)
            else:
                measure(runner, row, job)

        with patch.object(lab.Runner, "_measure", stop):
            end = self.demo("--suite", "performance", "--suite", "custom", "--dataset", source, status=130)[-1]
        run = end["run"]
        self.assertTrue(self.invoke("lab-history")[0][0]["resumable"])
        first = self.invoke("lab-show", run)[0]["rows"][0]
        source.write_text(original.replace("4", "5"))
        self.invoke("lab-resume", run, status=2)
        source.write_text(original)
        events = self.invoke("lab-resume", run)
        self.assertEqual(events[0]["completed"], 1)
        self.assertEqual(events[-1]["status"], "complete")
        self.assertEqual([e["suite"] for e in events if e.get("suite") and e.get("status") == "running"], ["custom"])
        self.assertFalse(self.invoke("lab-history")[0][0]["resumable"])
        self.assertEqual(self.invoke("lab-show", run)[0]["rows"][0], first)
        self.invoke("lab-resume", run, status=2)

    def test_compare_requires_identical_observed_tokens(self):
        end = self.demo("--quant-sweep")[-1]
        first, second = self.invoke("lab-show", end["run"])[0]["rows"]
        self.assertTrue(second["comparison"]["metrics"])
        second["samples"][0]["calls"][0]["completion_tokens"] += 1
        lab_metrics.compare([first], second)
        self.assertEqual(second["comparison"]["metrics"], {})
        self.assertFalse(second["comparison"]["identical_workload"])

    def test_full_catalog_and_export(self):
        end = self.demo("--dataset", Path(__file__).resolve().parents[1] / "examples/sample.jsonl",
                        *(x for suite in lab.SUITES[:18] for x in ("--suite", suite)))[-1]
        self.assertEqual(end["total"], 18)
        report = self.invoke("lab-show", end["run"], "--language", "en", "--out", self.home)[0]
        rows = {r["suite"]: r for r in report["rows"]}
        self.assertEqual(len(rows), 18)
        self.assertIn("decline_pct", rows["soak"]["metrics"])
        self.assertIn("hallucination_rate", rows["hallucination"]["metrics"])
        self.assertGreater(rows["startup"]["metrics"]["cold_s"]["mean"], rows["startup"]["metrics"]["warm_s"]["mean"])
        self.assertIn('<html lang="en">', Path(report["html"]).read_text())
        self.assertTrue(Path(report["csv"]).read_bytes().startswith(b"\xef\xbb\xbf"))
        rows["stress"]["model"] = " =1+1"
        data = list(csv.DictReader(io.StringIO(lab_cli._csv(report).lstrip("\ufeff"))))
        self.assertTrue(any(r["model"] == "' =1+1" for r in data))

    def test_auto_match_uses_anonymous_local_discovery(self):
        from types import SimpleNamespace
        cfg = SimpleNamespace(backend="lmstudio", model=["family-8b-q8_0"], peer=[], peer_url=[],
                              auto_runtime=True, quant_sweep=False, url=None)
        entries = [dict(backend="omlx", url="http://127.0.0.1:8010/v1", models=["family-8b-q4_0", "family-7b"])]
        with patch.object(lab_plan, "discovery", return_value=entries):
            targets = lab_plan._targets(cfg)
        self.assertEqual(len(targets), 2)
        self.assertEqual(targets[1], ("omlx", "family-8b-q4_0", entries[0]["url"], True))

    def test_invalid_configuration(self):
        for args in (("--contexts", "1000"), ("--concurrencies", "2"), ("--peer", "mlx=abc"),
                     ("--kv-types", "q2"), ("--contexts", "1024", "--output-tokens", 1024)):
            with self.subTest(args=args):
                self.demo(*args, status=2)
