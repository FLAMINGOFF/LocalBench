"""Performance matrix, real loopback requests, privacy and bounded endurance."""
import threading
import unittest
from unittest.mock import patch

from localbench import cli, endpoints, lab, lab_metrics, telemetry
from tests.test_endpoints import API, Server


def runner(options, *, backend="demo", model="demo:a", events=None, **kwargs):
    args = cli.arguments(["lab", "--backend", backend, "--model", model, "--warmup", "0",
                          "--repeat", "1", *options])
    return lab.Runner(args, events.append if events is not None else lambda e: None, lambda r: None,
                      **kwargs)


class Performance(unittest.TestCase):
    def test_stage_and_batch_matrix(self):
        report = runner(["--suite", "decode", "--suite", "prefill", "--suite", "embedding",
                         "--suite", "mixed", "--batches", "1,3", "--concurrency", "4"]).run()
        self.assertEqual(report["status"], "complete")
        self.assertEqual(len(report["rows"]), 7)
        self.assertEqual({c["kind"] for c in report["curves"]}, {"batch"})
        for row in report["rows"]:
            if row["suite"] == "mixed":
                self.assertEqual(len({s["profile"] for s in row["samples"]}), 4)
                self.assertGreater(row["samples"][-1]["arrival_s"], 0)
            elif row["suite"] == "embedding":
                self.assertEqual(len(row["samples"][0]["calls"]), 18 // row["variant"]["batch"])
            else:
                self.assertEqual(row["count"], row["variant"]["batch"])
                self.assertEqual(row["ttft_s"]["n"], row["count"])
                if row["suite"] == "prefill":
                    self.assertEqual(row["metrics"]["completion_tokens"]["mean"], 1)
                else:
                    self.assertEqual(row["metrics"]["prompt_tokens"]["mean"], 128)

    def test_startup_checks_both_completions(self):
        with self.assertRaises(RuntimeError):
            lab._checked(dict(text="ok", prompt_tokens=63), 64)
        with self.assertRaises(RuntimeError):
            lab._checked(dict(text="ok", truncated=True))
        with self.assertRaises(RuntimeError):
            lab._checked(dict(text="", completion_tokens=0))

    def test_fail_closed_configuration_and_retry(self):
        for flag in (["--top-p", "0"], ["--temperature", "nan"], ["--top-k", "-1"], ["--batches", "17"],
                     ["--suite", "resident"]):
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                runner(["--suite", "performance", *flag])
        original = runner(["--suite", "performance", "--suite", "decode", "--suite", "prefill"])
        result = original.run()
        result["status"] = "partial"
        for row in result["rows"][1:]:
            row["status"] = "failed"
        original.args.retry_rows = "0"
        with self.assertRaises(ValueError):
            lab.Runner(original.args, lambda _: None, lambda _: None,
                       previous=result, frozen=original.checkpoint())
        original.args.retry_rows = "1"
        retry = lab.Runner(original.args, lambda _: None, lambda _: None,
                           previous=result, frozen=original.checkpoint())
        self.assertEqual(retry.total, 1)
        self.assertEqual([row["status"] for row in retry.run()["rows"]], ["complete", "complete", "failed"])

    def test_progress_and_bounded_soak(self):
        events = []
        result = runner(["--suite", "math", "--limit", "2", "--suite", "soak", "--duration", "86400"],
                        events=events).run()
        self.assertEqual(result["status"], "complete")
        case_progress = [s for s in events if s.get("phase") == "case"]
        self.assertEqual([s["case_index"] for s in case_progress], [1, 2])
        self.assertEqual(case_progress[0]["case_total"], 2)
        self.assertTrue(any(e.get("duration_s") == 86400 for e in events))
        self.assertLess(len(result["rows"][1]["timeline"]), 260)
        self.assertIn("language", result["rows"][0]["breakdown"])

    def test_reservoir_preserves_exact_tokens(self):
        active = runner(["--suite", "soak", "--duration", "86400"])
        active.client = object()
        row = dict(samples=[])
        clock = iter(range(0, 86410, 10))
        def fake(*args):
            return [dict(status="ok", calls=[dict(total_s=10, completion_tokens=17, generation_tps=1.7)])], {}
        with patch.object(lab, "_wave", fake), patch.object(lab.time, "monotonic", side_effect=clock):
            active._soak(row, active.jobs[0], active.settings, 1)
        self.assertEqual(len(row["samples"]), 8192)
        self.assertTrue(row["windows"][0]["sampled"])
        self.assertEqual(row["windows"][0]["completion_tokens"], 8640 * 17)

    def test_inference_efficiency_and_tail_latency(self):
        sample = lab_metrics.measurements(dict(reasoning_tokens=5, completion_tokens=20, total_s=3))
        self.assertEqual(sample["reasoning_fraction"], .25)
        self.assertEqual(sample["visible_tps"], 5)
        self.assertNotIn("visible_tps", lab_metrics.measurements(dict(completion_tokens=20, total_s=3)))
        row = dict(status="complete", identity=dict(experts=8, experts_per_token=2),
                   samples=[dict(repeat=1, status="ok", calls=[dict(ttft_s=i)]) for i in range(1, 101)])
        lab_metrics.summarize(row)
        self.assertEqual(row["ttft_s"], dict(n=100, p50=50.5, p90=90, p95=95, p99=99, p999=None,
                                            p99_supported=True, p999_supported=False))
        self.assertEqual(row["metrics"]["active_expert_fraction"]["mean"], .25)

    def test_phase_measurements_and_memory_trend(self):
        monitor = telemetry.Monitor()
        monitor._origin = 100
        monitor._samples = [
            dict(elapsed_s=t, power_w=t, sources=dict(power_w="meter"),
                 swap_used_bytes=3*t, memory_used_bytes=10000 + 10*t) for t in (0, 10, 20, 30, 40)]
        self.assertEqual(monitor.phase_power({"_start": 100, "_boundary": 120, "_end": 145}),
                         dict(prefill_power_w=5, decode_power_w=30))
        self.assertEqual(monitor.phase_power({"_start": 100, "_boundary": 105, "_end": 111}), {})
        self.assertEqual(monitor.phase_power({}), {})
        trend = telemetry.memory_trend(monitor._samples)
        self.assertEqual(trend["memory_slope_bytes_s"], 10)
        self.assertEqual(trend["swap_growth_bytes"], 120)
        self.assertNotIn("memory_slope_bytes_s", telemetry.memory_trend(monitor._samples[:3]))

    def test_live_preview_and_service_settings(self):
        server = Server(("127.0.0.1", 0), API)
        server.requests = []
        url = f"http://127.0.0.1:{server.server_address[1]}/v1"
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, args=(.01,), daemon=True).start()
        events = []
        active = runner(["--url", url, "--suite", "decode", "--preview", "--top-p", ".7",
                         "--top-k", "12", "--temperature", ".35", "--think"], events=events,
                        backend="openai", model="local")
        result = active.run()
        self.assertFalse(active.checkpoint()["args"]["preview"])
        self.assertIn("结果", "".join(e.get("preview", "") for e in events))
        self.assertNotIn("hidden", str(events))
        self.assertNotIn("结果", str(result))
        body = server.requests[-1][2]
        self.assertEqual((body["top_p"], body["top_k"], body["temperature"]), (.7, 12, .35))
        self.assertEqual(body["reasoning_effort"], "high")
        with endpoints.Client("openai", "audio", url=url) as client:
            audio = dict(type="input_audio", input_audio=dict(format="wav", data="YWJj"))
            client.chat([dict(role="user", content=[audio])])
            audio["input_audio"]["data"] = "https://example.invalid/file"
            with self.assertRaises(ValueError):
                client.chat([dict(role="user", content=[audio])])
        base = dict(physical=32 << 30, available=25 << 30, pressure="normal")
        with patch.object(lab.capacity, "sample", return_value=base):
            resident = runner(["--url", url, "--model", "other", "--suite", "resident"],
                              backend="openai", model="local").run()
        self.assertEqual(resident["rows"][0]["waves"][0]["successful"], 2)
        self.assertEqual(resident["rows"][0]["unverified"], 2)
