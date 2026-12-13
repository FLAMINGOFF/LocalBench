"""Built-in quality tasks, token counts, prefix isolation and T05 evidence."""

import hashlib
import json
import unittest
from collections import Counter

from localbench import suites


class CatalogTests(unittest.TestCase):
    def test_manifest_is_replayable_and_contains_no_answers(self):
        catalog = suites.catalog()
        self.assertEqual(catalog, suites.catalog())
        self.assertEqual(Counter(x["suite"] for x in catalog),
                         dict(zh=20, python=10, short=5, first=1, warmup=1, retrieval=9, document=3, soak=1))
        self.assertEqual(len({x["digest"] for x in catalog}), len(catalog))
        for case in catalog:
            self.assertTrue(case["license"] and case["version"] and case["grader"])
            self.assertNotIn("expected", case)
            self.assertNotIn("prompt", case)
            if case["suite"] == "soak":
                continue
            q = suites.question(case["id"], 82)
            self.assertEqual(q["digest"], hashlib.sha256(q["prompt"].encode()).hexdigest())
            if case["suite"] == "python":
                signature, tests = suites.python_cases(case["id"])
                self.assertIn(signature, q["prompt"])
                self.assertGreaterEqual(len(tests), 3)
                with self.assertRaises(ValueError):
                    suites.grade(q, "pass")
            else:
                self.assertEqual(suites.grade(q, q["expected"])["status"], "pass")
                self.assertEqual(suites.grade(q, "")["status"], "fail")

    def test_t05_common_input_independent_of_tokenizer(self):
        a = suites.question("document-01", 5, 32768, len)
        b = suites.question("document-01", 5, 32768, lambda text: len(text.encode()) + 6)
        self.assertEqual(a["digest"], b["digest"])
        self.assertNotEqual(a["input_tokens"], b["input_tokens"])
        for q in (a, b):
            counters = dict(prompt_eval_count=q["input_tokens"], context=32768, truncated=False)
            self.assertEqual(suites.verify_length(q, counters, 32768), "verified")
            counters["truncated"] = True
            self.assertEqual(suites.verify_length(q, counters, 32768), "unverified")

    def test_only_predefined_questions(self):
        for unknown in ["../file", "zh-00", "python-11", "retrieval-10", "soak-000000"]:
            with self.assertRaises(ValueError):
                suites.question(unknown, 138)
        with self.assertRaises(ValueError):
            suites.python_cases("zh-01")

    def test_structured_output_strict_types_and_private_errors(self):
        q = suites.question("zh-01", 5)
        valid = '{"room":"B2","hour":9,"day":"周三"}'
        self.assertEqual(suites.grade(q, valid)["status"], "pass")
        for wrong in [
            valid[:-1] + ',"hour":9}',
            valid[:-1] + ',"unique-user-text":9}',
            valid.replace("9", "9.0"),
            valid.replace("9", "NaN"),
            valid.replace('"B2"', "null"),
            valid.replace('"day"', '"Day"'),
            "json\n" + valid, valid + valid, "[]",
        ]:
            result = suites.grade(q, wrong)
            self.assertEqual(result["status"], "fail", wrong)
            self.assertNotIn("unique-user-text", json.dumps(result))
        q = suites.question("zh-08", 5)
        self.assertEqual(suites.grade(q, '{"allow":0}')["fields"], ["allow"])
        q = suites.question("zh-04", 5)
        self.assertEqual(suites.grade(q, "C.")["status"], "fail")

    def test_t04_seed_case_and_context_separate_the_prefixes(self):
        prompts = [suites.question(case, seed, ctx, len)["prompt"] for case, seed, ctx in (
            ("retrieval-01", 4, 8192), ("retrieval-01", 4, 32768),
            ("retrieval-01", 5, 8192), ("retrieval-02", 4, 8192), ("soak-000001", 4, 8192))]
        self.assertEqual(len({p[:12] for p in prompts}), len(prompts))
        self.assertEqual(prompts[0], suites.question("retrieval-01", 4, 8192, len)["prompt"])

    def test_t05_verify_template_counts_and_target_positions(self):
        def count(s):
            return len(s.encode()) // 2 + 47  # Synthetic template overhead.
        for ctx in (8192, 32768, 65536, 131072):
            for i in range(1, 10):
                q = suites.question(f"retrieval-{i:02}", 42, ctx, count)
                prompt = q["prompt"]
                self.assertEqual(prompt.count(q["expected"]), 1)
                fraction = prompt.index(q["expected"]) / len(prompt)
                self.assertAlmostEqual(fraction, [0.1, 0.5, 0.9][(i - 1) // 3], delta=.02)
                self.assertEqual(q["input_tokens"], count(prompt))
                evidence = dict(context=ctx, prompt_eval_count=count(prompt), truncated=False)
                self.assertEqual(suites.verify_length(q, evidence, ctx), "verified")
                self.assertLessEqual(q["input_tokens"], ctx - 256)
                self.assertGreaterEqual(q["input_tokens"], .98 * (ctx - 256))

    def test_t05_right_answer_does_not_prove_input_integrity(self):
        q = suites.question("retrieval-04", 20, 131072, len)
        self.assertEqual(suites.grade(q, q["expected"])["status"], "pass")
        final = dict(context=131072, prompt_eval_count=q["input_tokens"], truncated=False)
        for changes in [dict(context=None), dict(truncated=True), dict(truncated=None),
                        dict(prompt_eval_count=q["input_tokens"] - 1), dict(prompt_eval_count=None)]:
            self.assertEqual(suites.verify_length(q, final | changes, 131072), "unverified")
        self.assertEqual(suites.verify_length(q, final | {"max_context": 128000}, 131072), "na")
        uncounted = suites.question("retrieval-04", 20, 131072)
        self.assertIsNone(uncounted["input_tokens"])
        self.assertEqual(suites.verify_length(uncounted, final, 131072), "unverified")
