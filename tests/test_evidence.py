"""Capacity profiles never furnish model, runtime or cache identity."""

import contextlib
import copy
import hashlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from localbench import capacity, cli, evidence, planning
from localbench.capacity import GIB


def plan():
    machine = dict(chip="Test fixture", os="test", physical=512 * GIB, available=470 * GIB,
                   wired_limit=384 * GIB, metal=384 * GIB, pressure="normal", stable=True, swap=0)
    cfg = dict(name="/fixture", backend="mlx", engine="mlx", managed=True, version="0.32.2",
               mlx_version="test", digest=hashlib.sha256(b"test weights").hexdigest(), errors=[],
               template="test", weights=50 * GIB, wired_required=False, wired=0,
               cache_policy="fresh-per-request", max_context=32768,
               kv=dict(layout="gqa", layers=32, heads=8, head_dim=128, bytes=2, verified=True))
    with patch("localbench.planning.adapters.inspect_model", return_value=cfg), \
            patch("localbench.planning.capacity.baseline", return_value=machine):
        return planning.make_plan("/fixture", preset="studio", seed=5)


def measured(p):
    doc = evidence.template(p)
    row = doc["profiles"]["A"]["8192"]
    row.update(source_sha256=hashlib.sha256(b"measurement fixture").hexdigest(),
               resident=52 * GIB, read_buffer=3 * GIB, conversion=0,
               overhead=2 * GIB, workspace_prefill=4 * GIB, workspace_decode=GIB, gpu=64 * GIB)
    del doc["profiles"]["A"]["32768"]
    return doc


class CapacityEvidence(unittest.TestCase):
    def setUp(self):
        self.plan = plan()
        self.base = self.plan["baseline"]
        self.doc = measured(self.plan)

    def test_template_does_not_leak_configuration_or_invent_measurements(self):
        draft = evidence.template(self.plan)
        self.assertEqual(set(draft["profiles"]["A"]), {"8192", "32768"})
        self.assertNotIn("/fixture", json.dumps(draft))
        self.assertIsNone(draft["profiles"]["A"]["8192"]["workspace_prefill"])
        with self.assertRaises(ValueError):
            evidence.validate(self.plan, draft)

    def test_apply_measures_only_exact_tier_and_preserves_adapter_snapshot(self):
        self.plan["evidence"] = evidence.validate(self.plan, self.doc)
        before = copy.deepcopy(self.plan)
        config = evidence.apply(self.plan, "A", 8192, self.base)
        self.assertEqual(capacity.preflight(config, 8192, self.base, {})["level"], "ok")
        self.assertEqual(capacity.preflight(config, 8192, self.base, {})["peak"], 59 * GIB)
        self.assertNotIn("source_sha256", config)
        config["kv"]["bytes"] = 1
        self.assertEqual(self.plan, before)
        unknown = evidence.apply(self.plan, "A", 32768, self.base)
        self.assertEqual(capacity.preflight(unknown, 32768, self.base, {})["level"], "high")
        limited = evidence.apply(self.plan, "A", 65536, self.base)
        self.assertEqual(capacity.preflight(limited, 65536, self.base, {})["level"], "blocked")

    def test_live_pressure_and_budget_remain_authoritative(self):
        self.plan["evidence"] = self.doc
        base = {**self.base, "pressure": "warning"}
        cfg = evidence.apply(self.plan, "A", 8192, base)
        self.assertEqual(capacity.preflight(cfg, 8192, base, {})["level"], "high")
        base.update(pressure="normal", available=60 * GIB)
        cfg = evidence.apply(self.plan, "A", 8192, base)
        self.assertEqual(capacity.preflight(cfg, 8192, base, {})["level"], "blocked")

    def test_device_and_binding_drift(self):
        self.plan["evidence"] = self.doc
        for key in ("chip", "os", "physical", "metal", "wired_limit"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                evidence.apply(self.plan, "A", 8192, {**self.base, key: None})
        paths = (("options", "prefill_step_size"), ("configs", "A", "version"),
                 ("configs", "A", "digest"), ("configs", "A", "template"),
                 ("configs", "A", "cache_policy"), ("configs", "A", "kv", "heads"))
        for path in paths:
            changed = copy.deepcopy(self.plan)
            target = changed
            for part in path[:-1]:
                target = target[part]
            target[path[-1]] = 4
            with self.subTest(path=path), self.assertRaises(ValueError):
                evidence.apply(changed, "A", 8192, self.base)
        rows = self.doc["profiles"]["A"]
        rows["32768"] = rows.pop("8192")
        with self.assertRaises(ValueError):
            evidence.validate(self.plan, self.doc)

    def test_no_unknown_runtime_or_kv_substitution(self):
        for change in ({"version": None}, {"engine": None}, {"kv": {"layout": "unknown"}},
                       {"managed": False}, {"errors": ["缺权重"]}, {"max_context": None}):
            changed = copy.deepcopy(self.plan)
            changed["configs"]["A"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                evidence.template(changed)
        with self.assertRaises(ValueError):
            evidence.template({**self.plan, "synthetic": True})

    def test_reject_invalid_types_conflicts_and_untrusted_metadata(self):
        for key, value in (("resident", GIB), ("gpu", 0), ("gpu", True), ("workspace_prefill", 3.0),
                           ("read_buffer", -1), ("conversion", 1 << 64), ("overhead", None),
                           ("wired", 12), ("wired_required", 0), ("source_sha256", "not a digest"),
                           ("source_sha256", "0" * 64), ("extra", "sensitive"), ("weights", GIB)):
            doc = copy.deepcopy(self.doc)
            doc["profiles"]["A"]["8192"][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                evidence.validate(self.plan, doc)
        for document in ([], {}, {"v": 1, "profiles": {}}, {**self.doc, "v": True},
                         {**self.doc, "metadata": "sensitive"}):
            with self.assertRaises(ValueError):
                evidence.validate(self.plan, document)

    def test_limits_never_come_from_profile(self):
        cfg = self.plan["configs"]["A"]
        cfg.update(wired=None, wired_required=None)
        doc = measured(self.plan)
        row = doc["profiles"]["A"]["8192"]
        row.update(wired_required=True, wired=400 * GIB)
        self.plan["evidence"] = evidence.validate(self.plan, doc)
        filled = evidence.apply(self.plan, "A", 8192, self.base)
        self.assertEqual(capacity.preflight(filled, 8192, self.base, {})["level"], "blocked")
        row["wired_limit"] = 512 * GIB
        with self.assertRaises(ValueError):
            evidence.validate(self.plan, doc)

    def test_duplicate_json_fields_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "profile.json"
            for value in ('{"profiles":{"A":{"8192":1,"8192":2}}}', "null", "[]", "{}"):
                path.write_text(value, encoding="utf-8")
                with self.assertRaises(ValueError):
                    evidence.load(path)

    def test_cli_profile_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"LOCALBENCH_HOME": tmp}), \
                patch("localbench.planning.adapters.inspect_model", return_value=self.plan["configs"]["A"]), \
                patch("localbench.planning.capacity.baseline", return_value=self.base), \
                contextlib.redirect_stdout(io.StringIO()):
            initial, sheet, final = [Path(tmp) / name for name in ("initial.json", "sheet.json", "final.json")]
            initial.write_text(json.dumps(self.plan), encoding="utf-8")
            self.assertEqual(cli.main(["profile", str(initial), "--out", str(sheet)]), 0)
            self.assertEqual(evidence.load(sheet), evidence.template(self.plan))
            sheet.write_text(json.dumps(self.doc), encoding="utf-8")
            self.assertEqual(cli.main(["plan", "--a", "/fixture", "--preset", "studio", "--seed", "5",
                                       "--out", str(final), "--evidence", str(sheet)]), 0)
            result = planning.load_plan(final)
        self.assertEqual(result["preflight"]["A"]["8192"]["level"], "ok")
        self.assertEqual(result["preflight"]["A"]["32768"]["level"], "high")
        self.assertEqual(result["evidence"], self.doc)
        self.assertEqual(result["configs"], self.plan["configs"])


if __name__ == "__main__":
    unittest.main()
