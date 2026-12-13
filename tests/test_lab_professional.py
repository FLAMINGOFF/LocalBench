"""Lab protocol boundaries using synthetic runs and in-process service doubles."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from localbench import cli, endpoints, lab, lab_metrics, lab_report, telemetry


class Protocol(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.events = []

    def runner(self, *flags, real=False, emit=None, case=None):
        options = [
            "lab",
            "--backend",
            "openai" if real else "demo",
            "--model",
            "local" if real else "demo:a",
        ]
        if case:
            dataset = self.home / "private.jsonl"
            dataset.write_text(json.dumps(case))
            options.extend(["--suite", "custom", "--dataset", str(dataset)])
        args = cli.arguments([*options, *flags])
        return lab.Runner(
            args, emit or self.events.append, lambda report: None, home=self.home
        )

    def test_independent_sweeps_and_unrelated_controls(self):
        result = self.runner(
            "--suite",
            "performance",
            "--suite",
            "prefill",
            "--suite",
            "decode",
            "--suite",
            "logic",
            "--limit",
            "1",
            "--repeat",
            "1",
            "--input-sizes",
            "256,512",
            "--output-sizes",
            "32,64",
            "--output-tokens",
            "111",
        ).run()
        self.assertEqual(len(result["rows"]), 9)
        values = {}
        for row in result["rows"]:
            v = row["variant"]
            values.setdefault(row["suite"], []).append(
                (v["input_tokens"], v["output_tokens"])
            )
        self.assertEqual(values["prefill"], [(256, 1), (512, 1)])
        self.assertEqual(values["decode"], [(128, 32), (128, 64)])
        self.assertEqual(
            values["performance"], [(256, 32), (256, 64), (512, 32), (512, 64)]
        )
        self.assertEqual(values["logic"][0][1], 111)
        with self.assertRaises(ValueError):
            self.runner(
                "--suite", "prefill", "--context", "1024", "--input-sizes", "1024,4096"
            )
        for lang in ("ja", "ko"):
            self.assertIn(f'<html lang="{lang}">', lab_report.render(result, lang))

    def test_prefix_counters_and_kv_control(self):
        rows = self.runner(
            "--suite",
            "prefix",
            "--suite",
            "math",
            "--kv-types",
            "f16,q4_0",
            "--repeat",
            "1",
            "--limit",
            "1",
        ).run()["rows"]
        self.assertGreater(rows[0]["metrics"]["prefix_hit_fraction"]["mean"], 0.5)
        self.assertIn("prefix_replay_s", rows[0]["metrics"])
        self.assertEqual(
            rows[3]["quality_controls"]["kv"]["baseline"], rows[1]["model"]
        )
        with patch.object(
            endpoints.Client,
            "chat",
            return_value={"text": "abc", "prompt_tokens": 32, "ttft_s": 0.01},
        ):
            row = self.runner("--suite", "prefix", "--repeat", "1", real=True).run()[
                "rows"
            ][0]
        self.assertNotIn("prefix_hit_fraction", row["metrics"])
        self.assertEqual(row["unverified"], 1)

    def test_pass_at_k_seeds_and_private_capture(self):
        def answer(messages, **kwargs):
            return {
                "text": "yes-private" if kwargs["seed"] == 42 else "no-private",
                "total_s": 0.3,
            }

        case = {"id": "c", "prompt": "private-prompt", "expected": "yes-private"}
        runner = self.runner(
            "--pass-k", "2", "--repeat", "3", "--retain-cases", real=True, case=case
        )
        with patch.object(endpoints.Client, "chat", side_effect=answer) as chat:
            report = runner.run()
        self.assertEqual([c.kwargs["seed"] for c in chat.call_args_list], [42, 43, 44])
        self.assertAlmostEqual(report["rows"][0]["metrics"]["pass_at_k"]["mean"], 2 / 3)
        path = self.home / "reviews" / f"{report['run']}.jsonl"
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        entries = [json.loads(line) for line in path.read_text().splitlines()]
        self.assertEqual([r["repeat"] for r in entries], [1, 2, 3])
        self.assertEqual(entries[0]["row"], 0)
        self.assertEqual(entries[0]["prompt"], "private-prompt")
        self.assertEqual(entries[2]["response"], "no-private")
        self.assertFalse(runner.checkpoint()["args"]["retain_cases"])
        for raw in ("private-prompt", "yes-private", "no-private"):
            self.assertNotIn(
                raw, json.dumps([report, runner.checkpoint(), self.events])
            )

    def test_swe_reference_match_never_establishes_accuracy(self):
        case = {
            "instance_id": "repo__issue-1",
            "patch": "one-line-patch",
            "problem_statement": "Fix the issue",
        }
        runner = self.runner(
            "--format",
            "swe-bench-verified",
            "--repeat",
            "1",
            "--pass-k",
            "1",
            case=case,
            real=True,
        )
        with patch.object(
            endpoints.Client, "chat", return_value={"text": case["patch"]}
        ):
            row = runner.run()["rows"][0]
        self.assertEqual(row["unverified"], 1)
        self.assertEqual(row["metrics"]["reference_match_rate"]["mean"], 1)
        self.assertEqual(row["metrics"]["grading_coverage"]["mean"], 0)
        self.assertNotIn("accuracy", row["metrics"])
        self.assertNotIn("pass_at_k", row["metrics"])
        self.assertFalse((self.home / "reviews").exists())

    def test_judge_consensus_requires_majority_of_all_configured(self):
        replies = {
            "local": "answer",
            "first": '{"score":1}',
            "second": '{"score":0}',
            "third": '{"score":1}',
        }

        def chat(client, messages, **kwargs):
            return {"text": replies[client.model]}

        case = {
            "id": "c",
            "prompt": "Check",
            "expected": "phrase",
            "rubric": "local_judge",
        }
        voters = [
            "--judge-model",
            "first",
            "--judge-peer",
            "second",
            "--judge-peer-url",
            "http://localhost:8001",
        ]
        with patch.object(endpoints.Client, "chat", chat):
            row = self.runner("--repeat", "1", *voters, case=case, real=True).run()[
                "rows"
            ][0]
            self.assertEqual(row["unverified"], 1)
            voters.extend(
                ["--judge-peer", "third", "--judge-peer-url", "http://localhost:8002"]
            )
            row = self.runner("--repeat", "1", *voters, case=case, real=True).run()[
                "rows"
            ][0]
        self.assertEqual(row["passed"], 1)
        self.assertEqual(row["samples"][0]["details"]["judge_responded"], 3)

    def test_pause_then_skip_consumes_only_one_case(self):
        command = self.home / "control"
        command.write_text("pause")

        def handle(event):
            self.events.append(event)
            if event.get("phase") == "paused":
                command.write_text("skip")

        row = self.runner(
            "--suite",
            "logic",
            "--limit",
            "2",
            "--control-file",
            str(command),
            "--repeat",
            "2",
            "--pass-k",
            "1",
            emit=handle,
        ).run()["rows"][0]
        self.assertEqual(row["samples"][0]["reason"], "user_skipped")
        self.assertEqual(row["judged"], 3)
        self.assertNotIn("pass_at_k", row["metrics"])
        self.assertEqual(row["metrics"]["grading_coverage"]["mean"], 0.75)
        self.assertEqual(sum(e.get("phase") == "skipped" for e in self.events), 1)

    def test_power_and_dense_efficiency(self):
        with patch.object(
            telemetry.psutil,
            "sensors_battery",
            return_value=SimpleNamespace(power_plugged=False, percent=60),
        ):
            self.assertEqual(telemetry.power_source(), "battery")
            row = self.runner(
                "--suite", "decode", "--power-source", "ac", real=True
            ).run()["rows"][0]
        self.assertEqual(row["status"], "failed")
        probe = {
            "suite": "decode",
            "metrics": {"generation_tps": {"mean": 10}},
            "identity": {
                "architecture": "llama",
                "weights": 2_000_000_000,
                "parameters": 4_000_000_000,
            },
        }
        lab_metrics._dense_estimates(probe, {"peak_gbps": 100, "peak_tflops": 2})
        self.assertEqual(probe["metrics"]["weight_peak_pct"]["mean"], 20)
        self.assertEqual(probe["metrics"]["compute_peak_pct"]["mean"], 4)
