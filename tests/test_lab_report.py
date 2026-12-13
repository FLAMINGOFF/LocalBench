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
                        {"generation_tps": tps + i, "generation_source": "estimated"}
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
