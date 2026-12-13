import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from localbench import cli, lab, lab_models
from localbench.lab_metrics import describe, summarize


class LabTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home = Path(d.name)
        env = patch.dict(os.environ, LOCALBENCH_HOME=str(self.home))
        env.start()
        self.addCleanup(env.stop)

    def invoke(self, *words, code=0):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = cli.main([*map(str, words), "--json"])
        self.assertEqual(status, code, err.getvalue() + out.getvalue()[:500])
        return [json.loads(line) for line in (out.getvalue() or err.getvalue()).splitlines()]

    def test_ten_suites_and_private_custom_questions(self):
        file = self.home / "题集.jsonl"
        file.write_text('{"id":"q1","prompt":"secret-question","expected":"secret-answer","rubric":"exact"}')
        steps = self.invoke("lab", "--backend", "demo", "--model", "demo:a", "--quant-sweep", "--warmup", 2,
                            "--repeat", 3, "--dataset", file, "--concurrency", 2,
                            *[x for suite in lab.BASE_SUITES for x in ("--suite", suite)])
        self.assertEqual(steps[0]["event"], "lab_start")
        self.assertEqual(steps[-1]["event"], "session_end")
        self.assertEqual(steps[-1]["status"], "complete")
        self.assertEqual(steps[-1]["completed"], 60)
        run = steps[-1]["run"]
        self.assertEqual(self.invoke("lab-history")[0][0]["run"], run)
        report = self.invoke("lab-show", run)[0]
        self.assertTrue(report["synthetic"])
        self.assertNotIn("secret-", json.dumps(report))
        self.assertEqual(len(report["rows"]), 20)
        for i, row in enumerate(report["rows"]):
            self.assertEqual(row["model"], "demo:a" if i < 10 else "demo:b")
            if i >= 10:
                self.assertEqual(row["comparison"]["baseline"], "demo:a")
                self.assertTrue(row["comparison"]["identical_workload"])
            if row["suite"] == "stress":
                self.assertEqual(row["metrics"]["throughput_tps"]["n"], 3)
                self.assertEqual(row["latency_s"]["n"], 6)
            elif row["suite"] == "performance":
                self.assertEqual(row["count"], 3)
                self.assertIsNotNone(row["metrics"]["generation_tps"]["low"])
            else:
                self.assertEqual(row["passed"], row["count"])
        dest = self.home / "share.json"
        self.invoke("community", "export", run, "--out", dest, code=2)
        self.assertFalse(dest.exists())

    def test_validation_precedes_inference(self):
        for flags in (["--concurrency", 17], ["--suite", "custom"], ["--context", 128],
                      ["--repeat", 0], ["--warmup", 6], ["--seed", -1], ["--url", "http://127.0.0.1"],
                      ["--output-tokens", 512, "--suite", "long"]):
            with self.subTest(flags=flags):
                self.assertIn("error", self.invoke("lab", "--backend", "demo", "--model", "demo:a", *flags, code=2)[0])
        self.invoke("lab", "--backend", "mlx", "--model", "/none", "--suite", "stress", code=2)
        self.invoke("lab-show", "../../demo", code=2)
        self.assertEqual(self.invoke("lab-history"), [[]])

    def test_serial_failures_and_cancelled_queue(self):
        events = self.invoke("lab", "--backend", "gguf", "--model", self.home / "private.gguf",
                             "--model", self.home / "second.gguf", code=2)
        report = self.invoke("lab-show", events[-1]["run"])[0]
        self.assertEqual(report["status"], "failed")
        self.assertEqual([row["errors"] for row in report["rows"]], [1, 1])
        self.assertNotIn(str(self.home), json.dumps(report))
        args = cli.arguments("lab --backend demo --model demo:a --model demo:b --suite performance".split())
        runner = lab.Runner(args, lambda e: None, lambda r: None)
        runner.interrupt("stopped", "test")
        self.assertEqual(runner.run()["status"], "stopped")
        self.assertFalse(runner.report["rows"])

    def test_quantization_discovery(self):
        names = ["Foo-8B-Q4_K_M.gguf", "Foo-8B-Q8_0.gguf", "Foo-8B-f16.gguf",
                 "Foo-8B-v2-Q8_0.gguf", "Foo-32B-Q6_K.gguf", "Foo-8B-ablated-Q4_K_M.gguf"]
        for name in names:
            (self.home / name).touch()
        models = lab_models.select("gguf", [str(self.home / names[0])], None, True)
        self.assertEqual({Path(m).name for m in models}, set(names[:3]))
        with patch.object(lab_models, "discover", return_value=[
                "qwen:7b-instruct-q8_0", "qwen:7b-instruct-q4_K_M", "qwen:14b-instruct-q4_K_M"]):
            models = lab_models.select("ollama", ["qwen:7b-instruct-q4_K_M"], None, True)
        self.assertEqual(models, ["qwen:7b-instruct-q4_K_M", "qwen:7b-instruct-q8_0"])
        self.assertEqual(lab_models.family("org/Llama-3.1-8B-4bit"), "org/llama-3-1-8b")
        self.assertEqual(self.invoke("lab-models", "--backend", "demo")[0], ["demo:a", "demo:b"])

    def test_statistics_use_repeated_means(self):
        self.assertIsNone(describe([2])["low"])
        self.assertEqual(describe([5, 2, 9]), describe([9, 5, 2]))
        row = summarize(dict(status="complete", samples=[
            dict(repeat=r, status="ok", calls=[dict(total_s=t, streamed=True, generation_source="server")])
            for r, t in [(1, 1), (1, 3), (2, 8)]]))
        self.assertEqual(row["metrics"]["total_s"]["n"], 2)
        self.assertEqual(row["metrics"]["total_s"]["mean"], 5)
        self.assertEqual(row["latency_s"], dict(n=3, p50=3, p90=8, p95=8, p99=8, p999=None,
                                                 p99_supported=False, p999_supported=False))
        self.assertNotIn("streamed", row["metrics"])

    def test_performance_input_size(self):
        text, tokens = lab._prompt(256, 123, lambda text: len(text) + 23)
        self.assertTrue(248 <= tokens <= 256)
        self.assertEqual(tokens, len(text) + 23)
        self.assertEqual((text, tokens), lab._prompt(256, 123, lambda s: len(s) + 23))
        self.assertIsNone(lab._prompt(256, 123, None)[1])
