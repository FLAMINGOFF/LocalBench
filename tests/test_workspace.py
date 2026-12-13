"""Plan visibility and transactional history management for the Mac app."""
import csv
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from localbench import cli, lab, lab_tools


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.enterContext(patch.dict(os.environ, LOCALBENCH_HOME=folder.name, LOCALBENCH_API_KEY="private-not-for-export"))

    def invoke(self, *words, code=0):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            result = cli.main([*map(str, words), "--json"])
        self.assertEqual(result, code, err.getvalue() or out.getvalue()[:400])
        return json.loads((out.getvalue() or err.getvalue()).splitlines()[-1])

    def demo(self, *flags):
        return self.invoke("lab", "--backend", "demo", "--model", "demo:a", "--repeat", 1, *flags)["run"]

    def test_workload_expansion_without_loading_a_model(self):
        with patch.object(lab.Runner, "_open", side_effect=AssertionError("unexpected model load")):
            plan = self.invoke("lab-preview", "--backend", "demo", "--model", "demo:a",
                               "--contexts", "1024,2048,4096,8192", "--kv-types", "f16,q8_0,q4_0",
                               "--draft", "draft.gguf")
        self.assertEqual((plan["models"], plan["rows"], plan["rounds"], plan["requests"]), (1, 24, 72, 96))
        self.assertEqual(self.invoke("lab-history"), [])
        self.assertIsNone(plan["estimated_seconds"])

    def test_case_counts_and_duration(self):
        options = ["--suite", "bilingual", "--task-language", "en", "--limit", 0, "--suite", "soak",
                   "--duration", 12, "--repeat", 2]
        plan = self.invoke("lab-preview", "--backend", "demo", "--model", "demo:a", *options)
        run = self.demo(*options)
        details = self.invoke("lab-show", run)
        self.assertEqual(plan["rounds"], 4)
        self.assertEqual(plan["soak_seconds"], 24)
        self.assertEqual(plan["cases"], 108)
        self.assertEqual(plan["cases"], details["rows"][0]["count"])

    def test_no_partial_bulk_changes_and_comparison_identifiers(self):
        a, b = self.demo(), self.demo()
        self.invoke("lab-manage", "delete", a, "not-present", code=2)
        self.assertEqual(len(self.invoke("lab-history")), 2)
        self.assertEqual(self.invoke("lab-manage", "archive", a, a), {"affected": 1})
        self.assertEqual([x["run"] for x in self.invoke("lab-history")], [b])
        self.assertEqual(sum(r["archived"] for r in self.invoke("lab-history", "--all")), 1)
        self.invoke("lab-manage", "restore", a)
        compared = self.invoke("lab-compare", a, b)
        self.assertEqual([r["source_run"] for r in compared["rows"]], [a, b])
        self.assertIn("generation_tps", compared["rows"][1]["comparison"]["metrics"])
        self.assertEqual(self.invoke("lab-manage", "delete", b, a)["affected"], 2)
        self.assertEqual(self.invoke("lab-history", "--all"), [])

    def test_incompatible_comparisons(self):
        a, b = self.demo(), self.demo("--seed", 55)
        first, second = [self.invoke("lab-show", run) for run in (a, b)]
        combined = self.invoke("lab-compare", a, b)
        self.assertNotIn("comparison", combined["rows"][1])
        second["synthetic"] = False
        with self.assertRaises(ValueError):
            lab_tools.compare([a, b], {a:first, b:second}.get)
        second["synthetic"] = True
        second["device"]["chip"] = "different"
        with self.assertRaises(ValueError):
            lab_tools.compare([a, b], {a:first, b:second}.get)

    def test_export_and_diagnostics_have_separate_boundaries(self):
        run = self.demo("--batches", "1,2")
        report = self.invoke("lab-show", run, "--out", self.root)
        with Path(report["csv"]).open(encoding="utf-8-sig") as f:
            items = list(csv.DictReader(f))
        self.assertEqual({r["batch"] for r in items}, {"1","2"})
        self.assertTrue(all(float(r["ttft_p99_s"]) > 0 for r in items))
        output = self.root / "diagnostic.json"
        self.invoke("diagnostics", "--out", output)
        log = output.read_text()
        for private in (run, str(self.root), "private-not-for-export", "demo:a"):
            self.assertNotIn(private, log)
        self.assertEqual(json.loads(log)["lab_states"]["complete"], 1)
        model = self.invoke("lab-info", "--backend", "demo", "--model", "demo:b")
        self.assertEqual(model["fields"]["synthetic"], "True")

    def test_joins_supported_catalogue_and_cli(self):
        suites = [s for s in lab.SUITES if s != "custom"]
        opts = ["--model", "demo:b", "--limit", 1, "--repeat", 1,
                *(v for s in suites for v in ["--suite", s])]
        event = self.invoke("lab", "--backend", "demo", "--model", "demo:a", *opts)
        preview = self.invoke("lab-preview", "--backend", "demo", "--model", "demo:a", *opts)
        self.assertEqual(preview["rounds"], event["total"])
        self.assertEqual(preview["models"], 2)
        self.assertEqual(preview["rows"], len(self.invoke("lab-show", event["run"])["rows"]))
