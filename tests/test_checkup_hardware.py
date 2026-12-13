"""Protocol, portability and target checks. No test fixture is published as a device record."""
import copy
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from localbench import checkup, cli, tasks
from localbench import checkup_hardware as hw
from localbench import checkup_protocol as spec
from scripts import verify_mac


def example():
    windows = {}
    for phase in ("cpu", "gpu", "attention", "copy", "sustained"):
        count = 60 if phase == "sustained" else 3
        windows[phase] = [dict(operations=2500, elapsed_ns=1_000_000_000) for _ in range(count)]
    hardware = hw.score(dict(protocol=hw.protocol("standard"), status="completed", physical=24 << 30,
                             power=dict(source="fixture", coverage_pct=100, samples=61, energy_j=900),
                             windows=windows))
    return dict(chip="Apple M4", synthetic=False, source="local", physical=24 << 30,
                status="completed", hardware=hardware)


class Hardware(unittest.TestCase):
    def test_complete_hardware_coverage(self):
        data = example()["hardware"]
        self.assertIsNotNone(data["overall"])
        self.assertEqual(data["measured"]["cpu"], 160000)
        self.assertEqual(data["measured"]["retained_pct"], 100)
        self.assertAlmostEqual(data["measured"]["joules_per_row"], 900 / (60 * 160000))
        self.assertEqual(sum(i["weight"] for i in data["scores"]), 100)
        for key in ("cpu", "gpu", "copy", "sustained", "attention"):
            partial = copy.deepcopy(data)
            del partial["windows"][key]
            self.assertIsNone(hw.score(partial)["overall"])
        data["power"]["coverage_pct"] = 99
        self.assertIsNone(hw.score(data)["overall"])

    def test_power_source_and_protocol_must_match(self):
        data = example()
        other = example()
        other["hardware"]["power"]["source"] = "unrelated"
        other["hardware"]["windows"]["gpu"][1]["operations"] = 1000
        other["hardware"]["windows"]["gpu"][2]["operations"] = 1000
        result = hw.compare(data, other)
        self.assertEqual(result["source"], "external_unverified")
        changes = {row["metric"]: row["change"] for row in result["changes"]}
        self.assertEqual(changes["gpu"], 150.0)
        self.assertNotIn("joules_per_row", changes)
        other["hardware"]["protocol"]["mode"] = "quick"
        self.assertEqual(hw.compare(data, other)["changes"], [])
        other["synthetic"] = True
        with self.assertRaises(ValueError):
            hw.compare(data, other)

    def test_bad_or_incomplete_timers(self):
        data = example()["hardware"]
        for n in (0, -1, True, float("nan"), 99_999_999_999):
            data["windows"]["cpu"][0]["elapsed_ns"] = n
            with self.assertRaises(ValueError):
                hw.score(data)

    def test_memory_guard_precedes_all_work(self):
        with patch.object(hw, "_copy") as copy_work:
            result = hw.run(dict(physical=16 << 30, available=2 << 30), "quick", lambda: None, None)
        self.assertIn("memory_guard", result["issues"])
        self.assertIsNone(result["overall"])
        copy_work.assert_not_called()

    def test_no_gpu_estimation_or_model_access(self):
        with (patch.object(checkup.capacity, "device", return_value={
                "chip": "test", "physical": 16 << 30, "available": 8 << 30, "os": "test"}),
              patch.object(checkup, "_inventory") as discover, patch.object(hw, "_tool", return_value=None),
              patch.object(hw, "_copy", return_value=[dict(operations=2, elapsed_ns=1_000_000_000)]),
              patch.object(hw.capacity, "Monitor"), patch.object(hw.telemetry, "Monitor")):
            data = checkup.Runner().run(cli.arguments(["checkup", "--mode", "quick", "--hardware-only"]))
        discover.assert_not_called()
        self.assertNotIn("gpu", data["hardware"]["measured"])
        self.assertIsNone(data["hardware_score"])
        self.assertEqual(data["status"], "completed")

    def test_m1_to_m5_only_complete_evidence_counts(self):
        evidence = {"schema": 2, "passed": True, "T08": {"pairs": [{}] * 30, "passed": True},
                    "checks": {"target": True, "completed": True, "hardware": True, "sampling_overhead": True},
                    "checkup": example()}
        with tempfile.TemporaryDirectory() as folder:
            paths = []
            for i in range(1, 6):
                evidence["checkup"]["chip"] = f"Apple M{i} Pro"
                file = Path(folder) / f"m{i}.json"
                file.write_text(json.dumps(evidence))
                paths.append(file)
            self.assertTrue(verify_mac.matrix(paths)["passed"])
            self.assertEqual(verify_mac.matrix(paths[:-1])["missing"], ["M5"])
            evidence["checkup"]["hardware"]["windows"]["gpu"] = []
            paths[-1].write_text(json.dumps(evidence))
            self.assertFalse(verify_mac.matrix(paths)["passed"])


class Portability(unittest.TestCase):
    def test_portable_calls_graded_with_real_rubric(self):
        for example in spec.cases("agent"):
            responses = [json.dumps({"name": s[0], "arguments": s[1]}) for s in example["steps"]]
            responses.append(str(example["expected"]))
            prompts = []

            def chat(messages, **kwargs):
                self.assertEqual(len(messages), 1)
                prompts.append(messages[0]["content"])
                return {"text": responses.pop(0)}

            result = tasks.evaluate(example, spec.portable(chat))
            self.assertEqual(result["status"], "pass")
            if len(prompts) > 1:
                self.assertIn('"role":"tool"', prompts[1])
        broken = spec.portable(lambda *_a, **_k: {"text": '{"name":"x","name":"y","arguments":{}}'})
        self.assertEqual(tasks.evaluate(spec.cases("agent")[0], broken)["status"], "fail")

    def test_discovery_does_not_hash_every_gguf(self):
        with (tempfile.TemporaryDirectory() as folder, patch.object(checkup.adapters, "discover", return_value=[]),
              patch.object(checkup.endpoints, "_llama_server"), patch.object(checkup.endpoints, "_gguf_metadata"),
              patch.object(checkup.endpoints, "_inspect") as full_read):
            paths = [Path(folder) / f"test{i}.gguf" for i in (10, 2)]
            for size, path in zip((10, 2), paths):
                path.write_bytes(b"0" * size)
            with patch.object(checkup.lab_models, "discover", return_value=[str(p) for p in paths]):
                model, _, _ = checkup._inventory(cli.arguments(["checkup"]), threading.Event())
            self.assertEqual(model["weights"], 2)
            self.assertIsNone(model["digest"])
            with (patch.object(checkup.lab_models, "discover", return_value=[str(p) for p in paths]),
                  patch.object(checkup.endpoints, "_gguf_metadata", side_effect=[
                      {"general.architecture": "qwen2", "qwen2.context_length": limit}
                      for limit in (32768, 2048)])):
                picked, _, skipped = checkup._inventory(cli.arguments(["checkup"]), threading.Event())
            self.assertEqual(picked["weights"], 10)
            self.assertEqual(skipped, 1)
            full_read.assert_not_called()
