"""Foreground clients exercise real admission and monitoring with fake workers."""

import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from localbench import adapters, capacity, lab_local, planning
from localbench.capacity import GIB


def machine(physical=16, **changes):
    return dict(dict(physical=physical * GIB, available=(physical - 4) * GIB, swap=0,
                     metal=(physical - 4) * GIB, pressure="normal", stable=True), **changes)


def config(backend="mlx", **changes):
    return dict(dict(
        backend=backend, name="/private/model" if backend == "mlx" else "llm:latest",
        managed=True, weights=2 * GIB, digest="abc", format="safetensors" if backend == "mlx" else "gguf",
        kv={"layout": "unknown", "verified": False}, max_context=32768, errors=[],
        quantization={"bits": 4} if backend == "mlx" else "Q4_K_M",
    ), **changes)


class AdaptivePolicy(unittest.TestCase):
    def test_first_run_keeps_measured_headroom_and_requires_supervision(self):
        for physical, expected in ((16, 4), (24, 6), (32, 8), (48, 12), (64, 16), (96, 24), (512, 32)):
            with self.subTest(physical=physical), patch.object(capacity, "baseline", return_value=machine(physical)), \
                    patch.object(adapters, "inspect_model", return_value=config()):
                plan = planning.make_plan("/private/model")
                policy = plan["policy"]
                check = plan["preflight"]["A"]["8192"]
                self.assertEqual(policy["reserve"], expected * GIB)
                self.assertGreaterEqual(policy["reserve"], policy["warning"])
                self.assertGreater(policy["warning"], policy["emergency"])
                self.assertEqual(check["budget"], (physical - 4 - expected) * GIB)
                self.assertIsNone(check["peak"])
                self.assertEqual(check["level"], "high")
                self.assertTrue(check["calibration_allowed"])
                self.assertEqual(check, capacity.preflight(config(), 8192, machine(physical), {}))
        original = dict(reserve=32 * GIB, warning=16 * GIB, emergency=8 * GIB, swap_growth=8 * GIB)
        self.assertEqual(capacity.default_policy(512 * GIB), original)
        self.assertEqual(capacity.default_policy(None), original)

    def test_user_overrides_still_apply_and_cannot_invert_thresholds(self):
        with patch.object(capacity, "baseline", return_value=machine()), \
                patch.object(adapters, "inspect_model", return_value=config()):
            plan = planning.make_plan("/private/model", policy={"reserve": 11 * GIB})
            self.assertEqual(plan["policy"]["reserve"], 11 * GIB)
            self.assertEqual(plan["preflight"]["A"]["8192"]["level"], "blocked")
            with self.assertRaises(ValueError):
                planning.make_plan("/private/model", policy={"reserve": GIB})

    def test_swap_and_critical_protections_are_not_relaxed_for_small_hosts(self):
        events = []
        monitor = capacity.Monitor({}, machine(), lambda level, _: events.append(level), lambda _: None)
        for t in range(26):
            monitor.observe(dict(available=6 * GIB, swap=GIB), now=t / 5)
        self.assertEqual(events, ["warning"])
        monitor.observe(dict(available=GIB), now=5.2)
        self.assertEqual(events, ["warning", "emergency"])


class ManagedClients(unittest.TestCase):
    def setUp(self):
        self.cfg = config()
        self.base = machine()
        self.worker = Mock()
        self.worker.start.return_value = {"startup_ns": 1, "resident_before": False}
        self.worker.close.return_value = True
        self.worker.count.return_value = 12
        self.worker.generate.return_value = iter([
            dict(type="progress", processed=12), dict(type="thinking", text="hidden"),
            dict(type="text", text=" "), dict(type="text", text="answer"),
            dict(type="stream_end"),
            dict(type="done", eval_duration=2_000_000_000, eval_count=80,
                 prompt_eval_count=12, done_reason="stop", cache_hits=0, engine="mlx"),
        ])
        self.inspect = self.patched(adapters, "inspect_model", return_value=self.cfg)
        self.opener = self.patched(adapters, "open_backend", return_value=self.worker)
        self.patched(capacity, "baseline", return_value=self.base)
        self.patched(capacity, "sample", side_effect=lambda: self.base.copy())

    def patched(self, *args, **kwargs):
        ctx = patch.object(*args, **kwargs)
        self.addCleanup(ctx.stop)
        return ctx.start()

    def client(self, **kwargs):
        return lab_local.Client("mlx", "/private/model", **kwargs)

    def test_plain_stream_and_native_counters(self):
        with self.client() as client:
            self.assertEqual(client.count("hi"), 12)
            times = (0, 10, 100, 200, 800, 2800, 3200)
            with patch.object(lab_local.time, "monotonic_ns", side_effect=[t * 10**6 for t in times]):
                result = client.chat([dict(role="user", content="hi")], seed=5, max_tokens=120)
            self.assertEqual(result["ttft_s"], 0.8)
            self.assertEqual(result["total_s"], 2.8)
            self.assertEqual(result["text"], " answer")
            self.assertEqual(result["generation_tps"], 40)
            self.assertEqual(result["prompt_tokens"], 12)
            self.assertEqual(result["completion_tokens"], 80)
            self.assertEqual(result["finish_reason"], "stop")
            self.assertEqual(result["tool_calls"], [])
            self.assertNotIn("/private", json.dumps(client.identity))
            self.assertEqual(client.identity["digest"], "abc")
            self.assertTrue(client.identity["foreground_only"])
            self.assertEqual(client.identity["preflight"]["level"], "high")
            prompt, options = self.worker.generate.call_args.args
            self.assertEqual(prompt, "hi")
            self.assertEqual((options["seed"], options["max_tokens"], options["context"]), (5, 120, 8192))
            self.assertFalse(options["think"])
        self.worker.close.assert_called_once()

    def test_ollama_unknown_count_does_not_break_text(self):
        self.inspect.return_value = config("ollama")
        self.worker.count.side_effect = NotImplementedError
        with lab_local.Client("ollama", "llm") as client:
            self.assertEqual(client.identity["bits"], 4)
            with self.assertRaises(NotImplementedError):
                client.count("hi")
            self.assertTrue(client.chat([dict(role="user", content="hi")])["streamed"])
        self.worker.cancel.assert_not_called()

    def test_reject_bad_backends_and_concurrency_before_inspection(self):
        for backend, model in (("mlx", "missing"), ("ollama", "/bad"), ("ollama", "llm:cloud"), ("bad", "x")):
            with self.assertRaises(ValueError):
                lab_local.Client(backend, model)
        for kwargs in ({"url": "https://example.com"}, {"concurrency": 2}, {"timeout": 0}):
            with self.assertRaises(ValueError):
                self.client(**kwargs)
        self.inspect.assert_not_called()

    def test_reject_multimodal_and_tools_without_invoking_worker(self):
        with self.client() as client:
            with self.assertRaises(NotImplementedError):
                client.chat([dict(role="user", content=[dict(type="image_url")])])
            with self.assertRaises(NotImplementedError):
                client.chat([dict(role="user", content="hello")], tools=[{}])
            with self.assertRaises(NotImplementedError):
                client.chat([dict(role="system", content="hello")])
            self.worker.generate.assert_not_called()

    def test_no_worker_for_known_risks_or_unsupervised_escalation(self):
        for base, cfg, context in [
            (machine(), config(weights=9 * GIB), 8192),
            (machine(pressure="warning"), config(), 8192),
            (machine(stable=False), config(), 8192),
            (machine(), config(errors=["缺分片"]), 8192),
            (machine(), config(), 32768),
        ]:
            with self.subTest(ctx=context, base=base), patch.object(capacity, "baseline", return_value=base):
                self.inspect.return_value = cfg
                with self.assertRaises(RuntimeError), self.client(context=context):
                    self.fail("an unsafe load passed")
        self.opener.assert_not_called()

    def test_memory_alarm_cancels_in_flight_and_prevents_more_requests(self):
        with self.client() as client:
            def generate(*_):
                client._monitor.observe({"available": GIB})
                raise ConnectionError
            self.worker.generate.side_effect = generate
            with self.assertRaisesRegex(RuntimeError, "可用内存"):
                client.chat([dict(role="user", content="hi")])
            with self.assertRaises(RuntimeError):
                client.count("hi")
        self.worker.cancel.assert_called_once()
        self.worker.close.assert_called_once()

    def test_timeout_actively_cancels_worker(self):
        cancelled = threading.Event()
        self.worker.cancel.side_effect = cancelled.set
        def stall(*_):
            self.assertTrue(cancelled.wait(timeout=2))
            raise ConnectionError
        self.worker.generate.side_effect = stall
        with self.client(timeout=.05) as client:
            with self.assertRaises(TimeoutError):
                client.chat([dict(role="user", content="hi")])
        self.worker.close.assert_called_once()

    def test_user_cancellation_is_terminal_and_serial_gate_is_enforced(self):
        with self.client() as client:
            def generate(*_):
                with self.assertRaisesRegex(RuntimeError, "一个请求"):
                    client.count("second")
                client.cancel()
                raise ConnectionError
            self.worker.generate.side_effect = generate
            with self.assertRaises(InterruptedError):
                client.chat([dict(role="user", content="first")])
            client.cancel()
            with self.assertRaises(InterruptedError):
                client.count("second")
        self.worker.cancel.assert_called_once()
        self.worker.close.assert_called_once()

    def test_missing_end_event_does_not_return_partial_result(self):
        self.worker.generate.return_value = iter([dict(type="text", text="partial")])
        with self.client() as client, self.assertRaises(ConnectionError):
            client.chat([dict(role="user", content="first")])
        self.worker.cancel.assert_called_once()
        self.worker.close.assert_called_once()

    def test_failed_load_releases_monitor_and_worker(self):
        self.worker.start.side_effect = RuntimeError("load")
        client = self.client()
        with self.assertRaisesRegex(RuntimeError, "load"), client:
            self.fail("failed startup ignored")
        self.worker.close.assert_called_once()
        self.assertIsNone(client._monitor)

    def test_unverified_release_is_fatal(self):
        self.worker.close.return_value = False
        with self.assertRaisesRegex(RuntimeError, "释放"), self.client():
            pass


class GGUFAdmission(unittest.TestCase):
    def test_shard_total_and_concurrency(self):
        meta = {"general.architecture": "llama", "llama.block_count": 32,
                "llama.embedding_length": 4096, "llama.attention.head_count": 32,
                "llama.attention.head_count_kv": 8, "llama.context_length": 8192}
        with tempfile.TemporaryDirectory() as tmp, patch.object(capacity, "baseline", return_value=machine()):
            path = Path(tmp) / "model-00001-of-00002.gguf"
            path.write_bytes(b"GGUF")
            with self.assertRaises(ValueError):
                lab_local.gguf_preflight(path, 8192)
            other = path.with_name("model-00002-of-00002.gguf")
            other.write_bytes(b"GGUF")
            with self.assertRaises(ValueError):
                lab_local.gguf_preflight(path, 8192, weights=4)
            _, policy, check = lab_local.gguf_preflight(path, 8192, concurrency=2, metadata=meta)
            self.assertEqual(policy["reserve"], 4 * GIB)
            self.assertEqual(check["weights"], 8)
            self.assertEqual(check["kv_bytes"], 2 * GIB)
            self.assertFalse(check["kv_verified"])
            for options in (dict(concurrency=8, metadata=meta), dict(concurrency=2),
                            dict(weights=10 * GIB), dict(metadata={**meta, "llama.context_length": 4096})):
                with self.assertRaises(RuntimeError):
                    lab_local.gguf_preflight(path, 8192, **options)


if __name__ == "__main__":
    unittest.main()
