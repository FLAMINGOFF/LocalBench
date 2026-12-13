"""Offline acceptance fixtures for deterministic metrics, confidence and export."""

import copy
import json
import unittest
from html.parser import HTMLParser

from localbench import engine, metrics, planning, report, simulation, storage


def replay(**options):
    plan = planning.make_plan("demo:a", "demo:b", seed=42, **options)
    store = storage.Store(":memory:")
    try:
        run = store.create(plan, simulation.machine())
        engine.Runner(store, run, lambda _: None).execute()
        return store.data(run)
    finally:
        store.close()


class SnapshotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = replay(preset="studio", python=True, mode="quantization")
        cls.view = report.build(cls.snapshot)

    def test_t04_cache_and_retest(self):
        first = report.build(replay(fault="cache"))
        second = report.build(replay(fault="cache"))
        self.assertEqual([r["prompt_digest"] for r in first["attempts"]],
                         [r["prompt_digest"] for r in second["attempts"]])
        speeds = first["configs"]["A"]["short"]["speeds"]
        self.assertEqual([speeds[state]["count"] for state in metrics.CACHE], [2, 1, 2])
        self.assertEqual(speeds["zero"]["input_tps_n"], 2)
        self.assertIsNone(speeds["unknown"]["input_tps"])
        self.assertIsNotNone(speeds["hit"]["input_tps"])

    def test_t05_length_and_hidden_truncation(self):
        options = dict(preset="studio", contexts=[131072])
        ceiling = report.build(replay(fault="ceiling", **options))
        partial = report.build(replay(fault="truncate", **options))
        for side in "AB":
            self.assertEqual(ceiling["configs"][side]["retrieval"]["131072"]["status"], "na")
            tier = partial["configs"][side]["retrieval"]["131072"]
            self.assertEqual(tier["status"], "unverified")
            self.assertEqual(tier["verified"], 0)
        rows = [r for r in partial["attempts"] if r["phase"] == "retrieval"]
        self.assertTrue(any(r["status"] == "pass" for r in rows))
        self.assertEqual({r["options"]["timeout"] for r in rows}, {900})

    def test_document_pairs_are_verified_per_tier(self):
        self.assertNotIn("document", self.view["comparison"])
        self.assertNotIn("同文档测速", report.html(self.view))
        data = replay(preset="studio", same_document=True)
        for doc in data["attempts"]:
            if doc["config"] == "A" and doc["case"] == "document-01":
                if doc["context"] == 8192:
                    doc["prompt_digest"] = "different"
                elif doc["context"] == 32768:
                    doc["length"] = "unverified"
                elif doc["context"] == 65536:
                    doc["normal"] = False
                else:
                    doc["status"] = "fail"  # Wrong but fully processed.
        view = report.build(data)
        self.assertIn("同文档测速", report.html(view))
        tiers = view["comparison"]["document"]
        for metric in ("ttft_s", "total_s"):
            for context in ("8192", "32768", "65536"):
                self.assertEqual(tiers[context][metric]["count"], 2)
                self.assertIsNone(tiers[context][metric]["faster"])
            self.assertEqual(tiers["131072"][metric]["count"], 3)
            self.assertEqual(tiers["131072"][metric]["faster"], "A")

    def test_t06_stability_does_not_reward_accuracy(self):
        a, b = (self.view["configs"][side]["soak"] for side in "AB")
        self.assertEqual((a["passed"], a["judged"], a["completed"]), (44, 45, 45))
        self.assertEqual((b["passed"], b["judged"], b["completed"]), (30, 30, 30))
        self.assertEqual((a["status"], b["status"]), ("pass", "pass"))
        short = report.build(replay(preset="studio", contexts=[32768], soak_seconds=240))
        for c in short["configs"].values():
            self.assertLess(c["soak"]["completed"], 10)
            self.assertEqual(c["soak"]["status"], "unverified")

    def test_t06_decline_and_tail(self):
        data = copy.deepcopy(self.snapshot)
        rows = [r for r in data["attempts"] if r["phase"] == "soak" and r["config"] == "A"]
        rows[-1]["in_window"] = False
        for row in rows[-5:]:
            row["counters"]["prompt_eval_duration"] *= 2
        result = report.build(data)["configs"]["A"]["soak"]
        self.assertEqual((result["completed"], result["tail_count"]), (44, 1))
        self.assertEqual(result["status"], "fail")
        for row in rows:
            row["counters"]["cache_hits"] = None
        self.assertEqual(report.build(data)["configs"]["A"]["soak"]["status"], "unverified")

    def test_t06_swapping_and_resource_stop(self):
        data = copy.deepcopy(self.snapshot)
        samples = [s for s in data["samples"] if s["config"] == "A" and s["phase"] == "soak"]
        for i, sample in enumerate(samples):
            sample["swap"] = (i // 3) * (1 << 30)
        marker = next(e for e in data["events"] if e["event"] == "soak_start" and e["config"] == "B")
        data["events"].append(dict(marker, event="resource_emergency"))
        configs = report.build(data)["configs"]
        self.assertEqual(configs["A"]["soak"]["status"], "fail")
        self.assertEqual(configs["B"]["soak"]["status"], "fail")
        self.assertEqual(configs["B"]["goals"]["status"], "fail")

    def test_t08_clock_and_native_counters(self):
        first = self.view["configs"]["A"]["first"]
        self.assertEqual((first["ttft_s"], first["total_s"]), (0.8, 2.8))
        self.assertTrue(first["cold"])
        counter = {"eval_count": 80, "eval_duration": 2 * metrics.NS}
        self.assertEqual(metrics.measure({"counters": counter})["generation_tps"], 40)
        counter.update({"first_token_ns": 100, "last_token_ns": metrics.NS + 100})
        self.assertIsNone(metrics.measure({"counters": counter})["client_tps"])
        counter["token_aligned"] = True
        self.assertEqual(metrics.measure({"counters": counter})["client_tps"], 79)
        counter["eval_count"] = 1
        self.assertIsNone(metrics.measure({"counters": counter})["client_tps"])

    def test_deterministic_report_and_attribution(self):
        self.assertEqual(report.build(self.snapshot), self.view)
        self.assertEqual(report.html(report.build(self.snapshot)), report.html(self.view))
        self.assertEqual(self.view["comparison"]["attribution"]["grade"], "A")
        self.assertEqual(self.view["comparison"]["zh"]["b_only"], ["zh-16"])
        self.assertTrue(self.view["comparison"]["python"]["critical"])
        for field in ("engine", "template", "revision", "tokenizer", "cache_policy"):
            data = copy.deepcopy(self.snapshot)
            data["plan"]["configs"]["B"][field] = "other"
            result = report.build(data)["comparison"]["attribution"]
            self.assertEqual(result["effective"], "experience")
            self.assertTrue(any(field in reason for reason in result["reasons"]))

    def test_thresholds_and_first_answer(self):
        view = report.build(replay(preset="standard", python=True,
                                   thresholds={"ttft": 1, "python": 9}))
        self.assertTrue(all(c["goals"]["status"] == "fail" for c in view["configs"].values()))
        self.assertTrue(any("没有确认" in s for s in view["recommendations"]))
        rows = [dict(case="zh-01", session="s", status="fail", round=1),
                dict(case="zh-01", session="s", status="pass", round=2)]
        suite = metrics.quality(rows, 1)
        self.assertEqual(suite["passed"], 0)
        self.assertEqual(suite["rounds"]["2"]["passed"], 1)

    def test_paired_deltas_and_variation(self):
        def rows(times):
            return [dict(case=i, normal=True, prompt_digest=str(i), metrics={"total_s": seconds})
                    for i, seconds in enumerate(times)]

        a, b = rows([3, 20, 40]), rows([10, 1, 42])
        pair = metrics.paired(a, b, "total_s")
        self.assertEqual((pair["median_s"], pair["b_slower"]), (2, 2))
        self.assertEqual(pair["faster"], "A")
        self.assertIsNone(metrics.paired(a + rows([5, 22, 42]), b, "total_s")["faster"])
        a[0]["prompt_digest"] = None
        self.assertIsNone(metrics.paired(a, b, "total_s")["faster"])


class OfflineHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.policy = None
        self.unsafe = []

    def handle_starttag(self, tag, attrs):
        if tag in {"img", "video", "script", "link", "object", "svg", "iframe", "form", "base"}:
            self.unsafe.append(tag)
        for name, value in attrs:
            if name.startswith("on") or name == "src" or (name == "href" and not value.startswith("#")):
                self.unsafe.append(name)
        if tag == "meta" and dict(attrs).get("http-equiv") == "Content-Security-Policy":
            self.policy = dict(attrs).get("content")


class PrivacyTests(unittest.TestCase):
    def test_t12_raw_is_opt_in_and_html_escaped(self):
        data = replay(retain_raw=True)
        attack = '</pre><script src="https://example.invalid"></script><img onerror=alert(1)>'
        data["plan"]["configs"]["A"]["name"] = attack
        data["plan"]["configs"]["B"]["name"] = "/Users/private-account/models/model-B"
        data["attempts"][0]["raw"] = "UNIQUE_RAW_VALUE" + attack
        data["resources"] = [{"token": "SECRET_OWNERSHIP"}]
        data["events"][0]["raw"] = "PRIVATE_EVENT"
        for export in (False, True):
            view = report.build(data, include_raw=export)
            document = report.html(view)
            for rendered in (json.dumps(view), document):
                self.assertEqual("UNIQUE_RAW_VALUE" in rendered, export)
                for marker in ("SECRET_OWNERSHIP", "PRIVATE_EVENT", "private-account"):
                    self.assertNotIn(marker, rendered)
            parser = OfflineHTML()
            parser.feed(document)
            parser.close()
            self.assertFalse(parser.unsafe)
            self.assertIn("default-src 'none'", parser.policy)
            self.assertIn("合成数据", document)
        data["plan"]["retain_raw"] = False
        self.assertNotIn("UNIQUE_RAW_VALUE", json.dumps(report.build(data, include_raw=True)))
