"""Hardware evidence is joined offline. Synthetic fixtures exercise real report schemas."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from localbench import community, insights
from tests.test_community import fixture


def run(day=1, speed=40, chip="Apple M4 Max", **options):
    report = fixture(speed, **options)
    report.update(run=f"r-{day}", created=f"2026-12-{day:02d}T00:00:00+00:00")
    report["device"].update(chip=chip, physical=64 << 30)
    report["rows"][0]["identity"].update(weights=18 << 30, digest="a" * 64)
    return report


class InsightsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.device = dict(chip="Apple M4 Max", physical=64 << 30, available=55 << 30, pressure="normal")
        self.enterContext(patch.dict(insights.os.environ, LOCALBENCH_REVIEWED_SHA256=""))
        self.enterContext(patch.object(community.http.client, "HTTPSConnection",
                                      side_effect=AssertionError("unexpected network")))

    def overview(self, *reports, **device):
        data = insights.overview(self.home, iter(reports), device=self.device | device)
        return json.loads(json.dumps(data, allow_nan=False))

    def test_empty_history_returns_size_estimates_only_and_accepts_future_chips(self):
        result = self.overview(chip="Apple M7 Pro")
        self.assertEqual(result["families"], ["M1", "M2", "M3", "M4", "M5", "M7"])
        self.assertEqual(result["records"], [])
        self.assertEqual(result["trends"], [])
        self.assertEqual(result["comparisons"], [])
        self.assertEqual((result["budget_gib"], result["reserve_gib"]), (39, 16))
        sizes = {(r["model"], r["quantization"]): r for r in result["recommendations"]}
        self.assertTrue(all(r["generation_tps"] is None and r["source"] == "estimate" for r in sizes.values()))
        self.assertAlmostEqual(sizes["8B", "Q8"]["weights_gib"], 8e9 / (1 << 30), places=3)
        self.assertIn("日常对话", sizes["8B", "Q8"]["reason"])
        self.assertIn("编程", sizes["32B", "Q4"]["reason"])
        self.assertIn("复杂推理", sizes["70B", "Q4"]["reason"])
        self.assertEqual(sizes["120B", "Q4"]["fit"], "blocked")
        small = self.overview(physical=16 << 30, available=14 << 30)
        self.assertEqual(small["budget_gib"], 10)
        self.assertFalse(any(r["fit"] == "candidate" and r["model"] == "32B" for r in small["recommendations"]))

    def test_pressure_and_missing_evidence(self):
        danger = self.overview(run(), pressure="critical")
        self.assertTrue(all(r["fit"] == "blocked" for r in danger["recommendations"]))
        unknown = self.overview(available=None, physical=None)
        self.assertIsNone(unknown["budget_gib"])
        self.assertTrue(all(r["fit"] == "unknown" for r in unknown["recommendations"]))
        self.assertEqual(self.overview(run(), available=20 << 30)["recommendations"][0]["fit"], "blocked")

    def test_ordered_trends_and_model_identity_boundaries(self):
        early, later = run(1, 40), run(2, 50)
        changed = run(3, 100)
        changed["rows"][0]["identity"]["digest"] = "b" * 64
        summary = self.overview(later, changed, early, early, run(4, 80, seed=3))
        self.assertEqual(len(summary["records"]), 4)
        trend, = summary["trends"]
        self.assertEqual([p["run"] for p in trend["points"]], ["r-1", "r-2"])
        self.assertEqual(trend["change_pct"], 25)
        self.assertEqual(summary["comparisons"], [])
        observed = summary["recommendations"][0]
        self.assertEqual(observed["fit"], "observed")
        self.assertEqual(observed["weights_gib"], 18)
        self.assertEqual(observed["source"], "local")
        self.assertNotIn("private-", json.dumps(summary))

    def test_english_and_private_tuning_variants(self):
        first, tuned = run(), run(2)
        tuned["rows"][0]["variant"] = dict(model="qwen3:8b", backend="gguf", context=4096, input_tokens=300,
                                           concurrency=2, kv_type="q8_0", draft="private-draft.gguf")
        data = insights.overview(self.home, [first, tuned], device=self.device, language="en")
        self.assertIn("Local history", data["recommendations"][0]["reason"])
        self.assertIn("Daily chat", str(data["recommendations"]))
        self.assertNotIn("private-", json.dumps(data))
        self.assertEqual(data["trends"], [])
        record = data["records"][0]
        self.assertEqual((record["backend"], record["context"], record["input_tokens"]), ("gguf", 4096, 300))
        self.assertIn("KV q8_0", record["model"])

    def test_chips_require_like_for_like_evidence(self):
        early, later = run(1, 40), run(2, 50)
        other = run(3, 70, chip="Apple M5 Max")
        result = self.overview(other, early, later)
        comparison, = result["comparisons"]
        self.assertEqual(comparison["source"], "local")
        by_chip = {row["chip"]: row for row in comparison["points"]}
        self.assertEqual(by_chip["Apple M4 Max"]["generation_tps"], 45)
        self.assertEqual(by_chip["Apple M4 Max"]["count"], 2)
        other["rows"][0]["identity"]["bits"] = 8
        self.assertEqual(self.overview(other, early)["comparisons"], [])
        other["rows"][0]["identity"]["bits"] = 4
        other["rows"][0]["samples"][0]["calls"][0]["prompt_tokens"] -= 1
        self.assertEqual(self.overview(other, early)["comparisons"], [])

    def test_no_synthetic_partial_or_failed_scores_and_no_client_as_server(self):
        missing = run(3)
        missing["rows"][0]["metrics"]["generation_tps"]["n"] = 2
        report = self.overview(dict(run(), synthetic=True), dict(run(2), status="partial"),
                               dict(run(4), status="failed"), missing)
        self.assertFalse(report["records"])
        api = self.overview(dict(run(), backend="openai"))
        row, = api["records"]
        self.assertEqual((row["chip"], row["memory_gib"]), ("Unknown", 0))
        self.assertTrue(all(r["source"] == "estimate" for r in api["recommendations"]))

    def test_untrusted_cache_and_explicitly_pinned_review_bundle(self):
        path = self.home / "entry.json"
        entry = community.export(run(), path)["entry"]
        community.board(self.home, source=path)
        report = self.overview(run(2, 70, "Apple M5 Max"))
        self.assertEqual([r["source"] for r in report["records"]], ["local", "self_reported"])
        self.assertEqual(report["comparisons"], [])
        pack = self.home / "reviewed-v1.json"
        item = dict(issue=13, entry=entry, evidence_sha256="2" * 64, reviewed_on="2026-12-10")
        pack.write_text(json.dumps({"v": 1, "records": [item]}))
        unpinned = self.overview()
        self.assertEqual(unpinned["records"][0]["source"], "self_reported")
        self.assertTrue(unpinned["warnings"])
        digest = hashlib.sha256(pack.read_bytes()).hexdigest()
        with patch.dict(insights.os.environ, LOCALBENCH_REVIEWED_SHA256=digest):
            reviewed = self.overview()
            self.assertEqual(reviewed["warnings"], [])
            row, = reviewed["records"]
            self.assertEqual((row["source"], row["issue"], row["bundle_sha256"]), ("verified", 13, digest))
            pack.write_text(pack.read_text() + "\n")
            self.assertEqual(self.overview()["records"][0]["source"], "self_reported")
        item["entry"]["generation_tps"] = 999
        pack.write_text(json.dumps({"v": 1, "records": [item]}))
        with patch.dict(insights.os.environ, LOCALBENCH_REVIEWED_SHA256=hashlib.sha256(pack.read_bytes()).hexdigest()):
            self.assertEqual(self.overview()["records"][0]["source"], "self_reported")

    def test_private_names_keep_local_trends_without_public_disclosure(self):
        reports = [run(1), run(2), run(3)]
        for r in reports:
            r["rows"][0]["model"] = "/Users/private-account/Qwen3-30B-A3B-Instruct-2507-Q4_K_M.gguf"
            r["backend"] = "gguf"
        reports[-1]["rows"][0]["identity"]["digest"] = "d" * 64
        result = self.overview(*reports)
        self.assertNotIn("private-", str(result))
        self.assertEqual(len(result["trends"]), 1)
        self.assertEqual(len(result["trends"][0]["points"]), 2)
        self.assertEqual(len([r for r in result["recommendations"] if r["source"] == "local"]), 2)
        self.assertEqual(community.export(reports[0], self.home / "private.json")["entry"]["model"], "other")

    def test_use_cases_context_budget_and_evidence(self):
        early = run(1)
        row = early["rows"][0]
        early["rows"].append(dict(row, suite="code", judged=8, passed=7))
        coded = insights.overview(self.home, [early], device=self.device, need="coding")
        observed = coded["recommendations"][0]
        self.assertEqual(observed["evidence_count"], 8)
        self.assertIn("7/8", observed["reason"])
        self.assertEqual(coded["recommendations"][1]["model"], "32B")
        self.assertEqual(len(coded["needs"]), 8)
        for need in coded["needs"]:
            result = insights.overview(self.home, [early], device=self.device, need=need, context=131072)
            self.assertTrue(all(r["source"] == "estimate" for r in result["recommendations"]))
            big = next(r for r in result["recommendations"] if r["model"] == "32B")
            self.assertEqual(big["fit"], "blocked")
        self.assertEqual(insights.assess_fit(weights=8 << 30, context=2048, device=self.device)["fit"], "unknown")
        self.assertEqual(insights.assess_fit(weights=8 << 30, context=8192, device=self.device,
                                             kv_bytes_per_token=1 << 18, slots=2)["required_gib"], 12)
        for kwargs in ({"upgrade_cost": float("nan")}, {"need": "x"}, {"context": 0}):
            with self.assertRaises(ValueError):
                insights.overview(self.home, [], device=self.device, **kwargs)

    def test_upgrade_requires_a_matching_pair_and_same_energy_meter(self):
        left, right = run(1, 40), run(2, 60, chip="Apple M5 Max")
        right["device"]["physical"] = 96 << 30
        for r, energy in [(left, .5), (right, .4)]:
            r["rows"][0]["telemetry"] = dict(joules_per_token=energy, energy_coverage_pct=100,
                                               sources={"power_w": "macmon system_power"})

        def compare():
            return insights.overview(self.home, [left, right], device=self.device, upgrade_cost=1200)["upgrades"]

        upgrade, = compare()
        self.assertEqual((upgrade["speed_pct"], upgrade["efficiency_pct"], upgrade["memory_gib_delta"],
                          upgrade["cost_per_tps"]), (50, 25, 32, 60))
        right["rows"][0]["telemetry"]["sources"]["power_w"] = "chip"
        self.assertIsNone(compare()[0]["efficiency_pct"])
        right["rows"][0]["identity"]["version"] = "0.34"
        self.assertEqual(compare(), [])
        right["rows"][0]["identity"]["version"] = left["rows"][0]["identity"]["version"]
        right["settings"]["context"] = 4096
        self.assertEqual(compare(), [])

    def test_localized_advice(self):
        for language, text, local in (("ja", "長文検索", "ローカル履歴"), ("ko", "긴 문서 검색", "로컬 기록")):
            result = insights.overview(self.home, [run()], device=self.device, language=language, need="long")
            self.assertIn(local, result["recommendations"][0]["reason"])
            self.assertIn(text, result["recommendations"][1]["reason"])
