"""The fake client here is only a fixture. The checkup command has no simulated backend."""
from __future__ import annotations

import copy
import io
import json
import re
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from localbench import checkup as module
from localbench import checkup_protocol as spec
from localbench import cli
from scripts import verify_mac

HOST = {"chip": "Apple M4 Pro", "physical": 24 << 30, "os": "test OS"}
MODEL = {"backend": "gguf", "model": "/secret/test.gguf", "weights": 200, "digest": "a" * 64}


class Client:
    active = 0
    opened = []
    fail_at = None
    unverified_at = None
    stop_at = None
    drift = False

    def __init__(self, backend, model, *, context, **kwargs):
        self.context = context
        self.identity = dict(backend=backend, managed=True, context=context, concurrency=1,
                             digest="a" * 64 if model == MODEL["model"] else "b" * 64,
                             weights=200 if model == MODEL["model"] else 400, bits=4,
                             max_context=65536, engine="llama.cpp", binary_digest="d" * 64,
                             memory=dict(samples=5, swap_growth=0, peak_delta=555))
        if Client.drift:
            self.identity["digest"] = "f" * 64

    def __enter__(self):
        assert Client.active == 0
        Client.active += 1
        Client.opened.append((self.context, self.verified_context))
        return self

    def __exit__(self, *args):
        Client.active -= 1
        if self.fail_at == self.context:
            raise RuntimeError("release /secret/test.gguf failed")

    def count(self, text):
        return len(text.split()) + 4

    def chat(self, messages, **options):
        prompt = messages[0]["content"]
        if self.stop_at == self.context:
            self.identity["memory"]["pressure_stop"] = "warning"
        match = re.search(r"请仅输出货号 (\w+) ", prompt)
        text = "private response"
        if match:
            text = re.search(r"货号 " + match[1] + r" 校验码 (\w+)", prompt)[1]
        return dict(text=text, prompt_tokens=self.count(prompt), completion_tokens=128, cache_hits=0,
                    generation_tps=100.0, generation_source="server", ttft_s=0.25,
                    truncated=None if self.context == self.unverified_at else False, context=self.context)


class Checkup(unittest.TestCase):
    def setUp(self):
        Client.active, Client.opened = 0, []
        Client.fail_at = Client.unverified_at = Client.stop_at = None
        Client.drift = False
        self.args = cli.arguments(["checkup", "--probe-context", "--context", "32768"])
        self.enterContext(patch.object(module.capacity, "device", return_value=HOST))
        self.inventory = self.enterContext(patch.object(module, "_inventory", return_value=(MODEL, [MODEL], 0)))
        self.enterContext(patch.object(module.endpoints, "Client", Client))
        self.enterContext(patch.object(module.telemetry, "snapshot", return_value={}))
        meter = self.enterContext(patch.object(module.telemetry, "Monitor"))
        meter.return_value.__enter__.return_value.summary.side_effect = lambda n: dict(
            joules_per_token=0.5, sources={"power_w": "meter"}, energy_coverage_pct=100)
        self.enterContext(patch.object(module.tasks, "evaluate", return_value={"status": "pass", "reason": "ok"}))

    def run_check(self):
        return module.Runner().run(self.args)

    def test_weighted_probes_and_privacy(self):
        data = self.run_check()
        self.assertEqual(data["status"], "completed", data.get("failure"))
        self.assertEqual(Client.opened, [(8192, 0), (16384, 8192), (32768, 16384)])
        self.assertEqual(data["verified_context"], 32768)
        self.assertEqual(data["overall"], 92.5)
        self.assertEqual(data["grade"], "S")
        self.assertEqual(data["recommendation"]["quantization"], "4-bit")
        self.assertEqual(sum(x["weight"] for x in data["scores"]), 100)
        for secret in ("/secret", "private response", "库存清单"):
            self.assertNotIn(secret, json.dumps(data, ensure_ascii=False))

    def test_unverified_lengths_and_release_halt(self):
        Client.unverified_at = 16384
        data = self.run_check()
        self.assertEqual(data["verified_context"], 8192)
        self.assertEqual(len(Client.opened), 2)
        Client.unverified_at = None
        Client.fail_at = 8192
        data = self.run_check()
        self.assertIsNone(data["overall"])
        self.assertIsNone(data["verified_context"])
        self.assertFalse(data["released"])
        self.assertNotIn("secret", json.dumps(data))

    def test_inventory_pressure_and_drift(self):
        Client.stop_at = 8192
        data = self.run_check()
        self.assertIsNone(data["overall"])
        self.assertEqual(Client.active, 0)
        Client.stop_at = None
        Client.drift = True
        self.assertEqual(self.run_check()["samples"], [])
        self.assertEqual(Client.active, 0)
        self.inventory.return_value = None, [], 0
        self.assertEqual(self.run_check()["status"], "no_models")

    def test_no_partial_or_synthetic_overall(self):
        baseline = self.run_check()
        for path, value, key in [
            (("samples", 1, "generation_source"), "estimated", "inference"),
            (("synthetic",), True, "quality"), (("reference",), "d" * 64, "quality"),
            (("protocol", "seed"), 56, "efficiency"),
            (("source",), "demo", "quality"), (("identity", "digest"), None, "agent"),
            (("agent",), [], "agent"), (("quality",), [], "quality"),
            (("telemetry", "energy_coverage_pct"), 90, "efficiency"),
            (("contexts", 0, "cases", 0, "length"), "unverified", "long_context"),
        ]:
            data = copy.deepcopy(baseline)
            obj = data
            for k in path[:-1]:
                obj = obj[k]
            obj[path[-1]] = value
            spec.evaluate(data)
            self.assertIsNone(data["overall"])
            self.assertIsNone(next(x["value"] for x in data["scores"] if x["axis"] == key))

    def test_model_scale_probes(self):
        self.args.probe_models = True
        other = dict(MODEL, digest="b"*64, model="/secret/second.gguf", weights=400)
        self.inventory.return_value = MODEL, [MODEL, other], 0
        data = self.run_check()
        self.assertEqual(data["largest_model"]["model"], "second.gguf")
        self.assertEqual(Client.opened[-1], (8192, 0))

    def test_matching_regression_only(self):
        data = self.run_check()
        old = copy.deepcopy(data)
        old["run"] = "previous"
        old["generation_tps"] = 130
        old["ttft_s"] = 0.15
        with tempfile.TemporaryDirectory() as folder, closing(module._db(Path(folder))) as db:
            module.record(db, old)
            module.record(db, data)
        self.assertEqual(data["previous"], "previous")
        self.assertEqual(len(data["regressions"]), 2)
        old["identity"]["binary_digest"] = "c" * 64
        spec.evaluate(old)
        self.assertEqual(spec.regressions(data, old), [])

    def test_json_history(self):
        with tempfile.TemporaryDirectory() as folder:
            def query(*args):
                with redirect_stdout(io.StringIO()) as stdout:
                    module.dispatch(cli.arguments([*args, "--json"]), Path(folder))
                return json.loads(stdout.getvalue())
            data = query("checkup")
            self.assertEqual(query("checkup-history")[0]["run"], data["run"])
            self.assertEqual(query("checkup-show", data["run"]), data)

    def test_machine_verification_scope(self):
        self.args.memory_gib = 24
        self.args.chip = HOST["chip"]
        self.args.reference = MODEL["digest"]
        self.args.require_score = True
        with (tempfile.TemporaryDirectory() as folder, patch.dict("os.environ", LOCALBENCH_HOME=folder),
              patch("platform.system", return_value="Darwin"), patch("platform.machine", return_value="arm64"),
              patch.object(verify_mac.sampling_overhead, "benchmark",
                           return_value={"pairs": [{}] * 30, "passed": True})):
            result = verify_mac.verify(self.args)
            self.assertTrue(result["passed"])
            self.assertIn("T09", result["manual_evidence_required"])
            self.args.memory_gib = 32
            with self.assertRaisesRegex(ValueError, "mismatch"):
                verify_mac.verify(self.args)

    def test_live_target_requires_actual_host(self):
        with patch("platform.system", return_value="Linux"):
            with self.assertRaises(RuntimeError):
                verify_mac.verify(self.args)
        self.assertEqual(Client.opened, [])


class Inventory(unittest.TestCase):
    def test_reference_mismatch_and_no_endpoint(self):
        with (patch.object(module.endpoints, "_llama_server", return_value="server"),
              patch.object(module.endpoints, "_shards", return_value=[]),
              patch.object(module.endpoints, "_inspect", return_value=({}, 200, "a" * 64))):
            args = cli.arguments(["checkup", "--backend", "gguf", "--model", "local.gguf",
                                  "--reference", "b" * 64])
            with self.assertRaisesRegex(ValueError, "reference"):
                module._inventory(args, module.threading.Event())
        self.assertFalse(set(spec.BACKENDS) & {"demo", "openai", "lmstudio"})
