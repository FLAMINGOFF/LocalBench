"""v2 protocol checks. No model service, external dataset or generated-code execution."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from localbench import judge, tasks


class ExpansionTests(unittest.TestCase):
    def test_paired_coverage_and_invariants(self):
        self.assertEqual(sum(tasks.BANK_SIZES.values()), 14868)
        for name in (
            "math",
            "logic",
            "reading",
            "culture",
            "chart",
            "ocr",
            "coding",
            "instruction",
            "hallucination",
        ):
            self.assertGreaterEqual(tasks.case_count(name, task_language="zh", limit=0), 500)
        self.assertEqual(tasks.case_count("english", limit=0), 1080)
        for name in ("culture", "agent", "coding", "long", "reading", "ocr", "vision"):
            cases = tasks.build(name, context=1024, limit=8, seed=91)
            self.assertEqual(len(cases), 8)
            for a, b in zip(cases[::2], cases[1::2]):
                self.assertEqual((a["language"], b["language"]), ("zh", "en"))
                self.assertEqual((a["expected"], a["pair"]), (b["expected"], b["pair"]))
                self.assertEqual(a.get("images"), b.get("images"))
                self.assertEqual(a["version"], "2")
                self.assertEqual(a["source_type"], "generated")
        for level in ("easy", "medium", "hard"):
            filtered = tasks.build("long", language="zh", context=1024, difficulty=level, limit=0)
            self.assertEqual(
                len(filtered), tasks.case_count("long", task_language="zh", difficulty=level, limit=0)
            )
            self.assertEqual(
                filtered[0]["digest"],
                next(
                    v["digest"]
                    for v in tasks.iter_cases("long", context=1024, limit=0)
                    if v["difficulty"] == level and v["language"] == "zh"
                ),
            )

    def test_coding_uses_isolation(self):
        case = tasks.build("coding", limit=1)[0]
        self.assertEqual(case["entry"], "shift")
        self.assertEqual(len(case["inputs"]), 15)
        self.assertEqual(tasks.demo(case)["status"], "unverified")
        with patch.object(
            judge,
            "grade_examples",
            return_value=dict(status="incomplete", reason="unavailable", released=True),
        ) as check:
            self.assertEqual(tasks.judge_code(case, "arbitrary text", "pinned", None)["status"], "unverified")
            check.assert_called_once_with(case, "arbitrary text", "pinned", None)

    def test_agent_recovery(self):
        case = tasks.build("agent", limit=1)[0]
        result = tasks.demo(case)
        steps = case["steps"]
        self.assertEqual([x[0] for x in steps[:4]], ["resolve", "reserve", "alternative", "reserve"])
        self.assertEqual(steps[2][1]["token"], steps[1][2]["token"])
        self.assertEqual(steps[3][1]["route"], steps[2][2]["route"])
        self.assertEqual(result["details"]["matched_tools"], 8)
        self.assertTrue(all(3 <= len(q["steps"]) <= 5 for q in tasks.build("multitool", limit=10)))

    def test_calibration_excludes_unverified_and_weights_models(self):
        digest = "f" * 64

        def report(name, statuses):
            return dict(
                synthetic=False,
                backend="openai",
                status="complete",
                rows=[
                    dict(
                        status="complete",
                        model=name,
                        suite="math",
                        samples=[dict(status=status, digest=digest, details={}) for status in statuses],
                    )
                ],
            )

        runs = [report("one", ["pass"] * 8), report("two", ["fail"]), report("three", ["fail", "unverified"])]
        stats = tasks.calibrate(runs)["cases"][0]
        self.assertEqual((stats["difficulty"], stats["pass_rate"], stats["trials"]), ("hard", 1 / 3, 10))
        self.assertEqual(tasks.calibrate(runs[:2])["cases"][0]["difficulty"], "insufficient_models")
        with self.assertRaises(ValueError):
            tasks.calibrate([runs[0] | {"synthetic": True}])

    def test_audit_does_not_repeat_user_content(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "bank.jsonl"
            path.write_text('{"prompt":"Secret  item","answer":"A"}\n{"prompt":"secret item","answer":"B"}')
            audit = tasks.audit("custom", dataset=path)
            self.assertEqual(audit["duplicates"], 1)
            self.assertEqual(audit["duplicate_conflicts"], 1)
            self.assertNotIn("secret", json.dumps(audit).lower())

    def test_unscored_transcript(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "q.jsonl"
            history = [dict(role="user", content="hi"), dict(role="assistant", content="hello")]
            row = dict(prompt="Question", history=history, rubric="unscored")
            f.write_text(json.dumps(row))
            cases = tasks.Dataset(f)
            self.assertTrue(cases.has_history)
            case = next(iter(cases))

            def chat(messages, **_kw):
                self.assertEqual(messages[:-1], history)
                return dict(text="OK", finish_reason="length")

            result = tasks.evaluate(case, chat)
            self.assertEqual((result["status"], result["reason"]), ("unverified", "workload_only"))
            for invalid in (history * 9, history[::-1], history[:1]):
                f.write_text(json.dumps(row | dict(history=invalid)))
                with self.assertRaises(ValueError):
                    tasks.Dataset(f)

    def test_local_rag_comparisons_and_integrity(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            f = folder / "q.jsonl"
            corpus = folder / "corpus.jsonl"
            corpus.write_text(
                '{"id":"M","text":"May issue: blue sails."}\n{"id":"F","text":"February issue: red flags."}'
            )
            row = dict(query="May issue sails", answer="blue", sources=["M"], corpus="corpus.jsonl", k=1)
            for method in ("bm25", "ngram", "hybrid"):
                f.write_text(json.dumps(row | dict(retriever=method)))
                data = tasks.Dataset(f, format="rag")
                case = next(iter(data))
                self.assertEqual(case["retrieved"], ["M"])
                self.assertNotIn("February", case["prompt"])
                self.assertEqual(len(case["retrieval"]["retrievers"]), 3)
                self.assertTrue(tasks.demo(case)["passed"])
            corpus.write_text(corpus.read_text().replace("red", "orange"))
            with self.assertRaisesRegex(ValueError, "changed"):
                list(data)
            f.write_text(json.dumps(row | {"corpus": "../corpus.jsonl"}))
            with self.assertRaises(ValueError):
                tasks.Dataset(f, format="rag")
