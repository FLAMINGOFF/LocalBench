"""SWE-bench interoperability without external model, Docker or code execution."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from localbench import cli, endpoints, lab, swe

PATCH = "--- a/fixture.py\n+++ b/fixture.py\n@@ -1 +1 @@\n-before\n+generated-private\n"
ID = "example__fixture-123"


class SWEPredictions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.path = root / "predictions.jsonl"
        self.dataset = root / "dataset.jsonl"
        self.report = root / "results.json"
        self.case = {"instance_id": ID, "patch": "reference-private", "problem_statement": "Fix this"}
        self.dataset.write_text(json.dumps(self.case))
        mock = patch.object(
            endpoints.Client,
            "chat",
            return_value={"text": "```diff\n" + PATCH + "```", "finish_reason": "stop", "total_s": 0.2},
        )
        self.answer = mock.start()
        self.addCleanup(mock.stop)

    def runner(self, export=True, backend="openai", repeat=1):
        args = cli.arguments(
            [
                "lab",
                "--model",
                "demo:a" if backend == "demo" else "local",
                "--backend",
                backend,
                "--suite",
                "custom",
                "--format",
                "swe-bench-verified",
                "--dataset",
                str(self.dataset),
                "--repeat",
                str(repeat),
                *(["--swe-predictions", str(self.path)] if export else []),
            ]
        )
        return lab.Runner(args, lambda e: None, lambda r: None)

    def test_opt_in_only_no_raw_patch_in_report_or_checkpoint(self):
        private = self.runner(False).run()
        self.assertFalse(self.path.exists())
        self.assertNotIn("generated-private", json.dumps(private))
        runner = self.runner()
        result = runner.run()
        self.assertEqual(result["status"], "complete")
        self.assertNotIn("generated-private", json.dumps(result))
        self.assertNotIn("reference-private", json.dumps(result))
        self.assertNotIn(str(self.path), json.dumps(runner.checkpoint()))
        line = json.loads(self.path.read_text())
        self.assertEqual(
            line,
            {"model_name_or_path": "localbench-" + result["run"], "instance_id": ID, "model_patch": PATCH},
        )
        self.assertEqual(self.path.stat().st_mode & 0o077, 0)
        with self.assertRaises(ValueError):
            self.runner()

    def test_reject_synthetic_repeat_and_bad_ids_before_inference(self):
        with self.assertRaises(ValueError):
            self.runner(backend="demo")
        with self.assertRaises(ValueError):
            self.runner(repeat=2)
        for rows in (
            [self.case, self.case],
            [dict(self.case, instance_id=None)],
            [dict(self.case, instance_id="../name")],
        ):
            self.dataset.write_text("\n".join(map(json.dumps, rows)))
            with self.assertRaises(ValueError):
                self.runner()
        self.answer.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_interrupted_export_never_publishes_partial_results(self):
        self.answer.side_effect = ConnectionError("offline")
        result = self.runner().run()
        self.assertEqual(result["status"], "failed")
        self.assertFalse(self.path.exists())
        self.assertFalse(list(self.path.parent.glob(".localbench-swe-*")))

    def test_report_requires_selection_and_consistent_outcomes(self):
        local = self.runner().run()
        raw = dict(
            total_instances=2,
            submitted_instances=1,
            completed_instances=1,
            submitted_ids=[ID],
            resolved_ids=[ID],
            unresolved_ids=[],
            empty_patch_ids=[],
            error_ids=[],
            completed_ids=[ID],
            incomplete_ids=["example__fixture-124"],
            schema_version=2,
        )
        self.report.write_text(json.dumps(raw))
        result = swe.summary(self.report, self.path)
        self.assertEqual(result["run"], local["run"])
        self.assertEqual(result["predictions_sha256"], local["rows"][0]["swe_predictions"]["sha256"])
        self.assertEqual(result["resolve_rate"], 1)
        self.assertEqual(result["incomplete"], 1)
        output = io.StringIO()
        with redirect_stdout(output):
            status = cli.main(["swe-summary", str(self.report), "--predictions", str(self.path), "--json"])
        self.assertEqual(status, 0)
        self.assertEqual(json.loads(output.getvalue()), result)
        for change in (
            dict(completed_ids=[]),
            dict(error_ids=[ID]),
            dict(submitted_ids=["other__test-10"]),
            dict(resolved_instances=0),
            dict(resolved_ids=[ID, ID]),
            dict(model_name_or_path="other"),
        ):
            self.report.write_text(json.dumps(dict(raw, **change)))
            with self.assertRaises(ValueError):
                swe.summary(self.report, self.path)
