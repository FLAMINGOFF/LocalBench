"""Regression checks for Lab report evidence and safe standalone HTML."""

import unittest
from html.parser import HTMLParser

from localbench import lab_metrics, lab_report


def measured(model, suite, samples, workload="same"):
    row = {
        "model": model,
        "suite": suite,
        "samples": samples,
        "workload": workload,
        "variant": {"context": 8192, "concurrency": 1},
        "status": "complete",
    }
    return lab_metrics.summarize(row)


def page(*rows, **kwargs):
    prior = []
    for row in rows:
        lab_metrics.compare(prior, row)
        prior.append(row)
    return lab_report.render(dict(run="smoke", rows=prior, **kwargs))


class Audit(HTMLParser):
    def __init__(self):
        super().__init__()
        self.unsafe = []
        self.policy = None

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "link", "img", "svg", "iframe", "object", "base", "form"}:
            self.unsafe.append(tag)
        for key, value in attrs:
            if (
                key.startswith("on")
                or key == "src"
                or (key == "href" and not value.startswith("#"))
            ):
                self.unsafe.append(key)
        if tag == "meta" and dict(attrs).get("http-equiv") == "Content-Security-Policy":
            self.policy = dict(attrs)["content"]


class LabReportTests(unittest.TestCase):
    def test_workload_mismatch_suppresses_deltas(self):
        def speed(model, tps, workload):
            samples = [
                {
                    "repeat": i,
                    "status": "ok",
                    "calls": [
                        {
                            "generation_tps": tps + i,
                            "generation_source": "estimated",
                            "prompt_tokens": 64,
                            "completion_tokens": 32,
                        }
                    ],
                }
                for i in range(3)
            ]
            return measured(model, "performance", samples, workload)

        first = speed("first", 49, "match")
        second = speed("other", 59, "match")
        output = page(first, second, synthetic=True)
        self.assertEqual(output, page(first, second, synthetic=True))
        for expected in (
            "合成回放",
            "+10.00 token/s",
            "+20.0%",
            "n=3",
            "95%",
            "含客户端估算",
        ):
            self.assertIn(expected, output)
        other = page(first, speed("other", 59, "different"))
        self.assertIn("任务不一致或未核实", other)
        self.assertNotIn("+10.00 token/s", other)
        self.assertNotIn("合成回放", other)

    def test_stress_percentiles_use_requests_not_waves(self):
        row = measured(
            "A",
            "stress",
            [
                {"repeat": 1, "status": "ok", "calls": [{"total_s": n}]}
                for n in (1, 2, 3, 10)
            ],
        )
        row["waves"] = [{"repeat": 1, "throughput_tps": 123.45, "requests_s": 2}]
        output = page(lab_metrics.summarize(row))
        for expected in ("请求 P95", "10.000", "n=4", "123.45", "区间未测", "n=1"):
            self.assertIn(expected, output)

    def test_unverified_and_error_excluded_from_accuracy(self):
        def quality(model, statuses):
            return measured(
                model,
                "math",
                [
                    {
                        "repeat": 1,
                        "status": status,
                        "id": f"q{i}",
                        "reason": status,
                        "calls": [],
                    }
                    for i, status in enumerate(statuses)
                ],
            )

        first = quality("first", ("pass", "fail"))
        output = page(first, quality("other", ("pass", "pass")))
        self.assertIn("+50.0 个百分点", output)
        output = page(first, quality("other", ("pass", "unverified")))
        self.assertIn("判定不全", output)
        self.assertNotIn("+50.0 个百分点", output)
        mixed = page(quality("partial", ("pass", "fail", "unverified", "error")))
        for expected in ("部分完成", "1 / 2", "50.0%", "未验证", "运行错误"):
            self.assertIn(expected, mixed)

    def test_static_markup_and_allowlisted_metadata(self):
        attack = '</td><img src="https://example.invalid/"><script>bad()</script>'
        row = measured(
            attack,
            "custom",
            [
                {
                    "repeat": 1,
                    "id": attack,
                    "status": "error",
                    "calls": [],
                    "reason": attack,
                    "prompt": "PRIVATE",
                }
            ],
        )
        row["identity"] = {
            "engine": attack,
            "token": "PRIVATE",
            "path": "/Users/PRIVATE",
        }
        output = page(row, reason=attack, created=attack, device={"chip": attack})
        self.assertIn("&lt;script&gt;", output)
        self.assertNotIn("PRIVATE", output)
        audit = Audit()
        audit.feed(output)
        audit.close()
        self.assertFalse(audit.unsafe)
        self.assertIn("default-src 'none'", audit.policy)

    def test_failed_setup_and_missing_rows(self):
        row = lab_metrics.summarize(
            {"model": "A", "suite": "performance", "samples": [], "status": "failed"}
        )
        output = page(row, suites=["performance", "long"], status="stopped")
        self.assertIn("无样本", output)
        self.assertIn("已停止", output)
        self.assertIn("本轮未收到", output)
        self.assertNotIn("1 / 0", output)

    def test_sweeps_english_safe_labels_and_language_isolation(self):
        data = {
            "run": "模型",
            "synthetic": True,
            "rows": [],
            "curves": [
                {
                    "model": "</summary><script>",
                    "suite": "stress",
                    "kind": "concurrency",
                    "metric": "throughput_tps",
                    "knee": 2,
                    "points": [
                        {"x": 1, "y": 20, "label": "1"},
                        {"x": 2, "y": 40, "label": "2"},
                        {"x": 3, "y": None, "label": "<script>", "error_rate": 0.5},
                    ],
                }
            ],
        }
        english = lab_report.render(data, language="en")
        for token in (
            "Benchmark Lab",
            'lang="en"',
            "模型",
            "Suggested concurrency 2",
            "40.000",
            "50.0%",
            "Synthetic replay",
        ):
            self.assertIn(token, english)
        self.assertNotIn("<script>", english)
        self.assertIn("建议并发 2", lab_report.render(data))

    def test_telemetry_missing_sources_and_soak_repetitions(self):
        row = measured("A", "soak", [])
        row["telemetry"] = {
            "sources": {"cpu_pct": "sensor", "power_w": "battery"},
            "limitations": ["<script>"],
            "thermal_state": "serious",
            "throttled": True,
            "energy_j": 26.5,
            "energy_coverage_pct": 71,
            "samples": [
                {"elapsed_s": i, "cpu_pct": n, "memory_used_bytes": 2**30}
                for i, n in enumerate([20, None, 50])
            ],
        }
        row["timeline"] = [
            {"repeat": i, "elapsed_s": 4, "generation_tps": 37} for i in [1, 2]
        ]
        result = lab_report.render({"run": "test", "rows": [row]}, language="en")
        for token in (
            "1.00 – 1.00 GiB",
            "26.500 J",
            "71.000 %",
            "Throttling detected",
            "sensor",
            "No readings",
            "Sustained generation · 2",
        ):
            self.assertIn(token, result)
        self.assertNotIn("<script>", result)
        self.assertIn('d="M4.00 76.00 M396.00 4.00"', result)
        self.assertNotIn('d="M4.00 76.00 L396.00 4.00"', result)

    def test_metric_tables_for_new_suites(self):
        def sample(**call):
            return [{"status": "pass", "repeat": 1, "calls": [call]}]

        rows = [
            measured("A", "embedding", sample(items_s=34, recall_at_1=0.68, mrr=0.82)),
            measured("A", "startup", sample(cold_s=4, warm_s=2, load_s=1.5)),
            measured(
                "A", "performance", sample(draft_acceptance=0.47, draft_tokens=22)
            ),
        ]
        result = lab_report.render({"run": "test", "rows": rows}, language="en")
        for token in (
            "Cold · s",
            "Warm · s",
            "Items/s",
            "Recall@1",
            "MRR",
            "68.0%",
            "Draft acceptance",
            "47.0%",
        ):
            self.assertIn(token, result)

    def test_radar_uses_observed_token_counts(self):
        def result(model, speed, first, total, output):
            return measured(
                model,
                "performance",
                [
                    {
                        "repeat": 1,
                        "status": "ok",
                        "calls": [
                            {
                                "prompt_tokens": 64,
                                "completion_tokens": output,
                                "generation_tps": speed,
                                "generation_source": "backend",
                                "ttft_s": first,
                                "total_s": total,
                            }
                        ],
                    }
                ],
            )

        a = result("A", 2, 1, 8, 32)
        b = result("B", 1, 2, 4, 32)
        output = page(a, b)
        self.assertIn('id="radar"', output)
        self.assertIn("50.0%", output)
        self.assertNotIn('id="radar"', page(a, result("B", 1, 2, 4, 31)))

    def test_lab_v5_timing_and_rubric_diagnostics(self):
        sample = {
            "repeat": 1,
            "status": "pass",
            "calls": [
                {
                    "ttft_s": 0.3,
                    "input_tps": 420,
                    "prefill_power_w": 28.2,
                    "kv_growth_tokens": 21,
                    "reasoning_fraction": 0.45,
                }
            ],
            "details": {
                "language": "en",
                "difficulty": "hard",
                "contamination_signal": True,
                "judge_score": 0.5,
                "recall_at_k": 0.85,
                "answer_passed": False,
                "private": "PRIVATE",
            },
        }
        rows = [
            measured("A", suite, [sample])
            for suite in (
                "prefill",
                "decode",
                "mixed",
                "resident",
                "rag",
                "bilingual",
                "contamination",
            )
        ]
        result = lab_report.render({"run": "v5", "rows": rows}, language="en")
        for value in (
            "P99",
            "0.300",
            "420.00",
            "Prefill power",
            "28.20",
            "45.0%",
            "hard",
            "Local judge score",
            "Recall@k",
            "0.850",
            "Contamination signal",
        ):
            self.assertIn(value, result)
        self.assertNotIn("PRIVATE", result)
